"""The bets commands, run against a stand-in for The Odds API with made-up games and bets."""

import io
import json
import os
import shlex
import sys
import threading
from collections.abc import Callable, Iterator, Sequence
from contextlib import AbstractContextManager, contextmanager, redirect_stderr, redirect_stdout
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, TextIO

import httpx
import pytest

from sportstools import cli
from sportstools.bets import commands, history, lock
from sportstools.bets import watch as watch_module
from sportstools.bets.bankroll import HELPLINE
from sportstools.bets.closing import TWO_ON_ONE_GAME, closing_value, moved, targets
from sportstools.bets.history import history_path, read_history
from sportstools.bets.log import BetLogError, read_log, write_log
from sportstools.bets.models import Bet, BetsError
from sportstools.bets.watch import LOOK_BACK, RECHECK, Watch, keep_kickoffs
from sportstools.cli import main
from sportstools.config import Settings
from sportstools.exposure.tally import game_of, games_spanned
from sportstools.odds.consensus import CONSENSUS_BOOKS
from sportstools.odds.models import Event, OddsSource, Usage
from sportstools.projections.models import Game
from sportstools.promos.models import PENNSYLVANIA
from sportstools.services import CLOSES, FOLDER, Recorder
from tests.bets.builders import bet as open_bet
from tests.bets.builders import settled as settled_bet
from tests.bets.holder import held_elsewhere
from tests.odds.fakes import (
    API_KEY,
    EVENT_ID,
    EVENT_ODDS_PATH,
    EVENTS_PATH,
    ODDS_PATH,
    OTHER_EVENT_ID,
    FakeOddsApi,
    book_json,
    error_json,
    event_json,
    market_json,
    odds_json,
    passing_yards_json,
    standard_odds_api,
)

# The Thursday before the fake games, and half an hour before they kick off on Sunday.
THURSDAY = datetime(2026, 12, 10, 16, 0, tzinfo=PENNSYLVANIA)
SUNDAY = datetime(2026, 12, 13, 12, 30, tzinfo=PENNSYLVANIA)

RULES = "budget = 100\nmax_stake = 15\nloss_limit = 50\n"

# A made-up game a week after the fake ones.
NEXT_EVENT_ID = "00112233445566778899aabbccddeeff"

MONEYLINE = ("--book", "fanduel", "--game", "chiefs", "--market", "h2h", "--pick", "cowboys")
SPREAD = ("--book", "draftkings", "--game", "kansas", "--market", "spreads", "--pick", "chiefs")
PASSING_OVER = ("--market", "player_pass_yds", "--pick", "over", "--point", "250.5")
POINTS_OVER = ("--market", "player_points", "--pick", "over", "--point", "25.5")


class Bets:
    """Runs `sportstools bets` at a time the test sets, against the fake odds provider."""

    def __init__(self, settings: Settings, odds_api: FakeOddsApi) -> None:
        self.settings = settings
        self.odds_api = odds_api
        self.now = THURSDAY

    def at(self, now: datetime) -> None:
        self.now = now
        self.odds_api.now = now.timestamp()

    def __call__(self, *arguments: str) -> int:
        return main(["bets", *arguments], settings=self.settings, odds=self.odds_api.client())


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(
        sleeper_username=None,
        cache_dir=tmp_path / "cache",
        odds_api_key=API_KEY,
        bets_file=tmp_path / "bets.csv",
        bankroll_file=tmp_path / "bankroll.toml",
    )


@pytest.fixture
def bets(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> Bets:
    runner = Bets(settings, standard_odds_api())
    runner.at(THURSDAY)
    monkeypatch.setattr(cli, "current_time", lambda: runner.now)
    return runner


@pytest.fixture
def two_bets(bets: Bets, capsys: pytest.CaptureFixture[str]) -> Bets:
    """A log with a moneyline at FanDuel and a spread at DraftKings on the first fake game."""
    assert bets("add", *MONEYLINE, "--odds", "+180", "--stake", "10") == 0
    assert bets("add", *SPREAD, "--point", "-6.5", "--odds", "-105", "--stake", "20") == 0
    capsys.readouterr()
    return bets


class Terminal(io.StringIO):
    """An input typed at a terminal, which shows each answer and its Enter as it is typed."""

    def isatty(self) -> bool:
        return True


class Piped(io.StringIO):
    """An input that is not a terminal: a pipe or a file, as with `echo y |` or
    `< /dev/null`, or what `docker compose exec -T` and `ssh` without `-t` pass on."""

    def isatty(self) -> bool:
        return False


def answering(
    monkeypatch: pytest.MonkeyPatch,
    *answers: str | type[BaseException] | Callable[[], str],
    stdin: type[io.StringIO] = Terminal,
) -> list[str | type[BaseException]]:
    """Answer each question a command asks with the next of `answers`, each the line read:
    `"y\\n"` for y then Enter, `""` for Ctrl+D and `"y"` for y then Ctrl+D. They are typed at
    a terminal unless `stdin` says otherwise, and a terminal shows each as it is typed. The
    terminal is one elsewhere than Windows, where Ctrl+D ends no line. An exception is raised
    in place of an answer, as Ctrl+C or a closed input does, and a function is called for
    its answer. Keep what is read or raised. A question with no answer left fails."""
    read: list[str | type[BaseException]] = []
    left = list(answers)
    typed_at = stdin()

    def read_line() -> str:
        answer = left.pop(0)
        if isinstance(answer, type):
            read.append(answer)
            raise answer
        line = answer if isinstance(answer, str) else answer()
        read.append(line)
        if typed_at.isatty():
            sys.stdout.write(line)
        return line

    monkeypatch.setattr(sys, "stdin", typed_at)
    monkeypatch.setattr(cli, "read_line", read_line)
    monkeypatch.setattr(cli, "END_TYPED_WITH_ENTER", False)
    return read


def test_a_bet_on_a_game_is_matched_to_the_providers_game_for_free(
    bets: Bets, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    assert bets("add", *MONEYLINE, "--odds", "+180", "--stake", "10") == 0

    assert capsys.readouterr().out.splitlines() == [
        "Logged bet #1: Dallas Cowboys moneyline +180 at FanDuel, $10.00",
        "    Dallas Cowboys at Kansas City Chiefs, Sun Dec 13, 1:00 PM EST",
        "Run `sportstools bets close` within an hour of kickoff to read its closing price.",
    ]
    (bet,) = read_log(settings.bets_file)
    assert (bet.event_id, bet.selection, bet.placed) == (EVENT_ID, "Dallas Cowboys", THURSDAY)
    assert bet.kickoff == datetime(2026, 12, 13, 13, 0, tzinfo=PENNSYLVANIA)
    # The list of games is free, and no prices were read.
    assert bets.odds_api.used == 0
    assert [request.partition("?")[0] for request in bets.odds_api.requests] == [EVENTS_PATH]


def test_a_bet_in_your_own_words_needs_no_lookup_and_gets_no_closing_price(
    bets: Bets, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    code = bets(
        "add",
        *("--book", "fanduel", "--event", "Three-leg parlay", "--kickoff", "2026-12-13T16:25"),
        *("--market", "parlay", "--pick", "Three legs", "--odds", "+595", "--stake", "5"),
        *("--bonus-bet", "--note", "Made up", "--placed", "2026-12-09T20:15"),
    )

    assert code == 0
    assert capsys.readouterr().out.splitlines() == [
        "Logged bet #1: Three legs (parlay) +595 at FanDuel, $5.00 bonus bet",
        "    Three-leg parlay, Sun Dec 13, 4:25 PM EST",
        (
            "It can get a closing price once each leg is matched to its game with "
            f"`sportstools bets leg 1`. {TWO_ON_ONE_GAME}"
        ),
    ]
    (bet,) = read_log(settings.bets_file)
    assert (bet.event_id, bet.bonus_bet, bet.notes) == (None, True, "Made up")
    assert bet.placed == datetime(2026, 12, 9, 20, 15, tzinfo=PENNSYLVANIA)
    assert bets.odds_api.requests == []


NO_PRICES = "It will not get a closing price: no prices are read at Fanatics."


def test_a_bet_at_a_book_whose_prices_are_not_read_is_logged_and_never_read_for(
    bets: Bets, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    at_fanatics = ("--book", "fanatics", *MONEYLINE[2:])

    codes = [bets("add", *at_fanatics, "--odds", "+180", "--stake", "10")]
    said = capsys.readouterr().out.splitlines()
    bets.at(SUNDAY)
    codes.append(bets("close", "--props"))

    assert set(codes) == {0}
    assert said == [
        "Logged bet #1: Dallas Cowboys moneyline +180 at Fanatics, $10.00",
        "    Dallas Cowboys at Kansas City Chiefs, Sun Dec 13, 1:00 PM EST",
        NO_PRICES,
    ]
    # Its game is half an hour off, and it is not one a price could be read for.
    assert capsys.readouterr().out.strip() == (
        "No open bet that can get a closing price kicks off in the next 60 minutes, so no price "
        "was read."
    )
    (bet,) = read_log(settings.bets_file)
    assert (bet.book, bet.event_id) == ("fanatics", EVENT_ID)
    assert bets.odds_api.used == 0


@pytest.mark.parametrize(
    ("logged", "asks", "answers"),
    [
        (
            (*("--event", "Cowboys at Chiefs"), *MONEYLINE[4:]),
            " Match it to its game all the same, so exposure and your stake limits count it "
            "there: `sportstools bets link 1 --game TEAM`.",
            [("link", "1", "--game", "chiefs")],
        ),
        # The stake limits are on the owner's own money, and a bonus bet has none of it.
        (
            (*("--event", "Cowboys at Chiefs"), *MONEYLINE[4:], "--bonus-bet"),
            " Match it to its game all the same, so exposure counts it there: "
            "`sportstools bets link 1 --game TEAM`.",
            [("link", "1", "--game", "chiefs")],
        ),
        (
            (*("--event", "Cowboys at Chiefs"), *PASSING_OVER),
            " Match it to its game all the same, so exposure and your stake limits count it "
            "there: `sportstools bets link 1 --game TEAM --player NAME`.",
            [("link", "1", "--game", "chiefs", "--player", "Made-up Passer")],
        ),
        (
            (*("--game", "chiefs"), *PASSING_OVER),
            " Name its player all the same, so exposure counts it on the player: "
            "`sportstools bets player 1 NAME`, with the player's full name.",
            [("player", "1", "Made-up Passer")],
        ),
        (
            (*("--event", "Two legs", "--market", "parlay", "--legs", "2", "--pick", "Two"),),
            " Match each leg to its game all the same with `sportstools bets leg 1`, so exposure "
            "and your stake limits count all its games.",
            [
                ("leg", "1", "--game", "chiefs", "--market", "h2h", "--pick", "chiefs"),
                ("leg", "1", "--game", "lions", "--market", "h2h", "--pick", "lions"),
            ],
        ),
        # `bets link` can match a first-half line, and the log asks for it at no book.
        (("--event", "First half", "--market", "h2h_h1", "--pick", "Cowboys"), "", []),
    ],
    ids=[
        "a bet",
        "a bonus bet",
        "a prop on no game",
        "a prop with no player",
        "a parlay",
        "a first half",
    ],
)
def test_a_bet_at_a_book_whose_prices_are_not_read_is_still_matched_to_its_game(  # noqa: PLR0913, PLR0917 - three are the case's
    bets: Bets,
    settings: Settings,
    capsys: pytest.CaptureFixture[str],
    logged: tuple[str, ...],
    asks: str,
    answers: list[tuple[str, ...]],
) -> None:
    code = bets("add", "--book", "fanatics", *logged, "--odds", "+150", "--stake", "5")
    added = capsys.readouterr().out.splitlines()
    codes = [bets(*answer) for answer in answers]
    out = capsys.readouterr().out.splitlines()

    assert (code, added[2]) == (0, NO_PRICES + asks)
    assert codes == [0] * len(answers)
    # Once what was asked for is given, nothing more is.
    assert (NO_PRICES in out) == bool(answers)
    (bet,) = read_log(settings.bets_file)
    on_a_game = bet.event_id is not None or len(bet.legs) == 2
    assert on_a_game == bool(answers)
    assert bets.odds_api.used == 0


@pytest.mark.parametrize(
    ("logged", "asks"),
    [
        (
            ("--event", "Lakers at Celtics", "--market", "h2h", "--pick", "Lakers"),
            " Match it to its game all the same, so your stake limits count it there: "
            "`sportstools bets link 1 --game TEAM`.",
        ),
        # Nothing would count these for being matched, or for naming the player.
        (
            ("--event", "Lakers at Celtics", "--market", "h2h", "--pick", "Lakers", "--bonus-bet"),
            "",
        ),
        (("--game", "lakers", *POINTS_OVER), ""),
    ],
    ids=["a bet", "a bonus bet", "a prop with no player"],
)
def test_a_bet_in_another_sport_is_matched_for_what_would_count_it_there(
    bets: Bets, capsys: pytest.CaptureFixture[str], logged: tuple[str, ...], asks: str
) -> None:
    # Exposure covers the NFL's games alone.
    bets.odds_api.routes["/sports/basketball_nba/events"] = [
        event_json(
            NEXT_EVENT_ID,
            commence_time="2026-12-11T00:30:00Z",
            home_team="Boston Celtics",
            away_team="Los Angeles Lakers",
        )
    ]
    in_the_nba = ("--book", "fanatics", "--sport", "basketball_nba", *logged)

    code = bets("add", *in_the_nba, "--odds", "+150", "--stake", "5")

    assert (code, capsys.readouterr().out.splitlines()[2]) == (0, NO_PRICES + asks)


def test_a_leg_in_another_market_is_refused_with_no_promise_of_a_closing_price(
    bets: Bets, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    assert bets("add", "--book", "fanatics", *PARLAY[2:], "--legs", "2") == 0
    capsys.readouterr()

    code = bets("leg", "1", "--game", "chiefs", "--market", "h2h_h1", "--pick", "chiefs")

    assert (code, read_log(settings.bets_file)[0].legs) == (1, ())
    assert capsys.readouterr().err.strip() == (
        "error: --market for a leg is h2h, spreads, totals, alternate_spreads, alternate_totals "
        "or a player prop with --player, the markets that can get a closing price, and h2h_h1 is "
        "none of them"
    )


def test_a_bet_imported_with_a_closing_price_keeps_it_where_no_prices_are_read(
    bets: Bets, settings: Settings, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    mine = tmp_path / "mine.csv"
    mine.write_text(
        "placed,book,event,kickoff,market,selection,odds,stake,closing_odds,closing_seen\n"
        "2026-12-10T16:00,fanatics,Cowboys at Chiefs,2026-12-13T13:00,h2h,Cowboys,180,10,170,"
        "2026-12-10T15:00\n",
        encoding="utf-8",
    )
    codes = [bets("import", str(mine))]
    capsys.readouterr()

    codes.append(bets("link", "1", "--game", "chiefs"))
    linked = capsys.readouterr().out.splitlines()
    codes.append(bets("report"))
    report = capsys.readouterr().out

    assert codes == [0, 0, 0]
    assert (
        linked[2] == "It keeps the closing price it came with, and no prices are read at Fanatics."
    )
    assert read_log(settings.bets_file)[0].closing_odds == 170
    # It has a closing price, so it is not among the bets without one.
    assert "1 bet with a closing price" in report
    assert "Left out: " not in report


def test_a_parlay_moved_from_fanatics_once_a_leg_s_game_started_gets_no_closing_price(
    bets: Bets, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    legs = two_legs(SUNDAY + timedelta(minutes=30), SUNDAY + timedelta(hours=4))
    write_log(settings.bets_file, [open_bet(**legs, book="fanatics")])

    bets.at(SUNDAY)
    codes = [bets("edit", "1", "--book", "fanduel"), bets("edit", "1", "--book", "fanatics")]
    before = capsys.readouterr().out.splitlines()
    bets.at(SUNDAY + timedelta(hours=1))
    codes.append(bets("edit", "1", "--book", "fanduel"))

    assert codes == [0, 0, 0]
    assert before[2] == (
        "Run `sportstools bets close` within an hour of each leg's kickoff to read its closing "
        "price."
    )
    assert capsys.readouterr().out.splitlines()[2] == (
        "Leg 1 has no closing price and its game has started, so the parlay gets none."
    )


def test_a_bet_still_to_be_matched_is_told_what_a_move_to_or_from_fanatics_changes(
    bets: Bets, capsys: pytest.CaptureFixture[str]
) -> None:
    own_words = ("--event", "Cowboys at Chiefs", *MONEYLINE[4:])
    codes = [bets("add", "--book", "fanduel", *own_words, "--odds", "+180", "--stake", "10")]
    capsys.readouterr()

    codes.append(bets("edit", "1", "--book", "fanatics"))
    there = capsys.readouterr().out.splitlines()
    codes.append(bets("edit", "1", "--book", "draftkings"))
    back = capsys.readouterr().out.splitlines()
    # Another book whose prices are read changes nothing of it.
    codes.append(bets("edit", "1", "--book", "betmgm"))

    assert codes == [0] * 4
    assert there[2] == (
        f"{NO_PRICES} Match it to its game all the same, so exposure and your stake limits count "
        "it there: `sportstools bets link 1 --game TEAM`."
    )
    assert back[2] == (
        "It will not get a closing price until it is matched to its game: `sportstools bets link "
        "1 --game TEAM`."
    )
    assert "closing price" not in capsys.readouterr().out


def test_a_bet_moved_to_a_book_whose_prices_are_not_read_loses_its_closing_price(
    two_bets: Bets, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    two_bets.at(SUNDAY)
    codes = [two_bets("close")]
    priced = read_log(settings.bets_file)[0]
    capsys.readouterr()

    codes.append(two_bets("edit", "1", "--book", "fanatics"))
    said = capsys.readouterr().out.splitlines()
    moved_there = read_log(settings.bets_file)[0]
    codes.append(two_bets("edit", "1", "--book", "fanduel"))

    assert set(codes) == {0}
    assert priced.closing_odds is not None
    assert said[:3] == [
        "Corrected bet #1: Dallas Cowboys moneyline +180 at Fanatics, $10.00",
        "    Book: Fanatics, in place of FanDuel.",
        (
            "Its closing price was cleared, since it was read for the bet as it was. None can be "
            "read again: no prices are read at Fanatics."
        ),
    ]
    assert (moved_there.book, moved_there.closing_odds) == ("fanatics", None)
    # Back at a book whose prices are read, it can get one again.
    assert (
        "Run `sportstools bets close` within an hour of kickoff to read its closing price."
    ) in capsys.readouterr().out.splitlines()


def test_a_prop_on_a_looked_up_game_keeps_your_own_words(
    bets: Bets, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    code = bets(
        "add",
        *("--book", "fanduel", "--game", "chiefs", "--market", "player_pass_yds"),
        *("--pick", "Made-up Passer Over 249.5", "--odds", "-115", "--stake", "5"),
    )

    assert code == 0
    assert capsys.readouterr().out.splitlines()[2] == (
        "It will not get a closing price until its player is named: "
        "`sportstools bets player 1 NAME`, with the player's full name. If its pick, "
        "Made-up Passer Over 249.5, is not the side as the book names it, such as over or "
        "under, correct it with `sportstools bets edit`, and give an over or under its line."
    )
    (bet,) = read_log(settings.bets_file)
    assert (bet.selection, bet.event_id) == ("Made-up Passer Over 249.5", EVENT_ID)
    assert bet.event == "Dallas Cowboys at Kansas City Chiefs"


def test_a_prop_logged_without_its_player_is_told_the_command_that_names_it(
    bets: Bets, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    code = bets(
        "add",
        *("--book", "fanduel", "--game", "chiefs", "--market", "player_pass_yds"),
        *("--pick", "over", "--point", "250.5", "--odds", "-115", "--stake", "5"),
    )

    assert code == 0
    # An over has a side the book names, so only the player is asked for.
    assert capsys.readouterr().out.splitlines()[2] == (
        "It will not get a closing price until its player is named: "
        "`sportstools bets player 1 NAME`, with the player's full name."
    )
    assert bets("close") == 0
    assert "The next is" not in capsys.readouterr().out

    assert bets("player", "1", "Made-up Passer") == 0
    assert bets("close") == 0
    assert capsys.readouterr().out.splitlines()[-1].startswith("The next is bet #1, ")


def test_a_prop_with_another_side_is_asked_about_the_side_but_not_its_line(
    bets: Bets, capsys: pytest.CaptureFixture[str]
) -> None:
    code = bets(
        "add",
        *("--book", "fanduel", "--game", "chiefs", "--market", "player_pass_yds"),
        *("--pick", "Passer over", "--point", "250.5", "--odds", "-115", "--stake", "5"),
    )

    assert code == 0
    closing = capsys.readouterr().out.splitlines()[2]
    assert closing.endswith(
        "with the player's full name. If its pick, Passer over, is not the side as the book "
        "names it, such as over or under, correct it with `sportstools bets edit`."
    )


def test_a_prop_names_its_player(
    bets: Bets, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    code = bets(
        "add",
        *("--book", "draftkings", "--game", "chiefs", "--market", "player_pass_yds"),
        *("--pick", "Over", "--point", "250.5", "--player", "Made-up Passer"),
        *("--odds", "-115", "--stake", "5"),
    )

    assert code == 0
    assert capsys.readouterr().out.splitlines()[0] == (
        "Logged bet #1: Made-up Passer Over 250.5 (player_pass_yds) -115 at DraftKings, $5.00"
    )
    (bet,) = read_log(settings.bets_file)
    assert (bet.player, bet.selection, bet.point) == ("Made-up Passer", "Over", 250.5)


def test_an_older_prop_is_given_its_player(
    bets: Bets, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    # A prop logged with the player only in the owner's words, as before the column.
    assert (
        bets(
            "add",
            *("--book", "fanduel", "--game", "chiefs", "--market", "player_pass_yds"),
            *("--pick", "Over", "--point", "249.5", "--odds", "-115", "--stake", "5"),
            *("--note", "Made-up Passer"),
        )
        == 0
    )
    capsys.readouterr()
    (before,) = read_log(settings.bets_file)

    assert bets("player", "1", "Made-up Passer") == 0
    # Named, the open prop says how it gets its closing price, as one logged with it does.
    assert capsys.readouterr().out.splitlines() == [
        (
            "Bet #1 is now on Made-up Passer: Made-up Passer Over 249.5 (player_pass_yds) "
            "-115 at FanDuel, $5.00"
        ),
        (
            "Run `sportstools bets close --props` within an hour of kickoff to read its "
            "closing price. A prop is read one game at a time, at up to a credit for each "
            "prop market on the game."
        ),
        kept_row(settings),
    ]
    (bet,) = read_log(settings.bets_file)
    assert (bet.player, bet.selection, bet.notes) == ("Made-up Passer", "Over", "Made-up Passer")
    assert corrections(settings) == [("named", "", before)]

    assert bets("player", "1", "Made-up Passer") == 0
    assert capsys.readouterr().out.startswith("Bet #1 is already on Made-up Passer: ")
    assert bets("player", "1", "Other Passer") == 0
    said = capsys.readouterr().out.splitlines()
    assert said[0].startswith(
        "Bet #1 is now on Other Passer in place of Made-up Passer: Other Passer Over 249.5"
    )
    # Its closing price is still to be read, for this player now.
    assert said[1].startswith("Run `sportstools bets close --props` within an hour of kickoff")
    assert said[2:] == [kept_row(settings)]

    settled = bets("settle", "1", "won")
    (won,) = read_log(settings.bets_file)
    capsys.readouterr()
    unexplained = bets("player", "1", "Made-up Passer")
    refusal = capsys.readouterr().err.strip()
    blank = bets("player", "1", "Made-up Passer", "--reason", " ")
    blank_refusal = capsys.readouterr().err.strip()
    unchanged = read_log(settings.bets_file)
    renamed = bets("player", "1", "Made-up Passer", "--reason", "named the wrong one")
    # Another player on a settled bet corrects it, so it needs the reason, as `bets edit`
    # does. A settled bet gets no closing price, so the answer says only what changed.
    assert (settled, unexplained, blank, renamed) == (0, 1, 1, 0)
    assert refusal == (
        "error: bet #1 has settled already, as won. To correct it, run the command again with "
        '--reason, saying why, such as "typed it wrong". Its earlier row is kept in the log\'s '
        "history with the reason."
    )
    assert blank_refusal == (
        "error: give the reason bet #1 is corrected, such as typed it wrong. It is kept with "
        "the bet's earlier row."
    )
    assert unchanged == [won]
    assert capsys.readouterr().out.splitlines() == [
        (
            "Bet #1 is now on Made-up Passer in place of Other Passer: Made-up Passer Over "
            "249.5 (player_pass_yds) -115 at FanDuel, $5.00"
        ),
        kept_row(settings, "named the wrong one"),
    ]
    assert corrections(settings)[-1] == ("corrected", "named the wrong one", won)


def test_a_reason_given_with_a_player_is_kept_with_the_earlier_row(
    bets: Bets, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    prop = {"market": "player_pass_yds", "selection": "Over", "point": 250.5}
    write_log(settings.bets_file, [open_bet(**prop), open_bet(id=2, **prop, player="A Backer")])
    before = read_log(settings.bets_file)
    log = settings.bets_file.read_bytes()
    bets.at(THURSDAY)

    unwritable = bets("player", "2", "Other Backer", "--reason", "typed \udcff")
    refusal = capsys.readouterr().err.strip()
    unchanged = settings.bets_file.read_bytes()
    codes = [
        bets("player", "1", "Quinn Backer", "--reason", "left it out"),
        bets("player", "2", "Other Backer", "--reason", "named the wrong one"),
    ]

    assert (unwritable, codes) == (1, [0, 0])
    assert refusal == (
        "error: the reason given for bet #2 has a character that cannot be written to the log's "
        "history, so the bet was left as it was. Type the reason again."
    )
    assert unchanged == log
    # An open bet needs none, but one given is kept, as with `bets edit`.
    assert capsys.readouterr().out.splitlines()[-1] == kept_row(settings, "named the wrong one")
    assert corrections(settings) == [
        ("named", "left it out", before[0]),
        ("corrected", "named the wrong one", before[1]),
    ]


def test_only_a_prop_in_the_log_is_given_a_player(
    two_bets: Bets, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    assert two_bets("player", "1", "Made-up Passer") == 1
    assert "A moneyline, a spread or a total is on a team" in capsys.readouterr().err
    assert two_bets("player", "9", "Made-up Passer") == 1
    assert capsys.readouterr().err.strip() == "error: the log has no bet 9"
    assert [bet.player for bet in read_log(settings.bets_file)] == [None, None]


def test_a_bet_on_a_team_names_no_player(
    bets: Bets, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    code = bets("add", *MONEYLINE, "--player", "Made-up Passer", "--odds", "+180", "--stake", "5")

    assert code == 1
    assert capsys.readouterr().err.strip() == (
        "error: the bet cannot be saved:\n"
        "  A moneyline, a spread or a total is on a team: a player is for a prop."
    )
    assert not settings.bets_file.exists()


@pytest.mark.parametrize(
    ("market", "pick"),
    [
        ("spreads", "chiefs"),
        ("totals", "over"),
        ("alternate_spreads", "chiefs"),
        ("alternate_totals", "over"),
        # A prop's over, before its player is named.
        ("player_pass_yds", "over"),
    ],
)
def test_a_spread_or_a_total_on_a_game_needs_its_line(
    bets: Bets, settings: Settings, capsys: pytest.CaptureFixture[str], market: str, pick: str
) -> None:
    code = bets(
        "add",
        *("--book", "fanduel", "--game", "chiefs", "--market", market, "--pick", pick),
        *("--odds", "-110", "--stake", "10"),
    )

    assert code == 1
    assert capsys.readouterr().err.strip() == (
        "error: a spread, a total or an over or under on a player needs its line. Add "
        "--point, such as --point -6.5."
    )
    assert not settings.bets_file.exists()
    assert bets.odds_api.requests == []


def test_a_total_is_logged_as_over_or_under(bets: Bets, settings: Settings) -> None:
    code = bets(
        "add",
        *("--book", "fanduel", "--game", "lions", "--market", "totals", "--pick", "over"),
        *("--point", "44.5", "--odds", "-110", "--stake", "10"),
    )

    assert code == 0
    (bet,) = read_log(settings.bets_file)
    assert (bet.selection, bet.point, bet.event_id) == ("Over", 44.5, OTHER_EVENT_ID)
    assert bet.event == "Green Bay Packers at Detroit Lions"


@pytest.mark.parametrize(
    ("arguments", "error"),
    [
        (
            ("--game", "s", "--pick", "x", "--odds", "150"),
            "error: s fits more than one team: Dallas Cowboys, Detroit Lions, "
            "Green Bay Packers, Kansas City Chiefs. Say which.",
        ),
        (
            ("--game", "eagles", "--pick", "x", "--odds", "150"),
            "error: no listed game has a team called eagles. Check the name, or log the "
            "bet with --event instead.",
        ),
        (
            ("--game", "chiefs", "--pick", "s", "--odds", "150"),
            "error: s does not pick one side of Dallas Cowboys at Kansas City Chiefs. "
            "Name one of the teams.",
        ),
        (
            ("--game", "chiefs", "--pick", "chiefs", "--odds", "50"),
            "error: the bet cannot be saved:\n"
            "  American odds are at least +100 or at most -100, not 50.0.",
        ),
        (
            ("--game", "chiefs", "--pick", "chiefs", "--odds", "-1100000"),
            "error: the bet cannot be saved:\n"
            "  Odds of -1,100,000 are past the limit of -100,000 or +100,000, so they are "
            "taken to be a typo.",
        ),
        (
            ("--event", "A game", "--pick", "chiefs", "--odds", "+100001", "--stake", "0"),
            "error: the bet cannot be saved:\n"
            "  Odds of +100,001 are past the limit of -100,000 or +100,000, so they are "
            "taken to be a typo.\n"
            "  The stake is a number of dollars, more than 0.",
        ),
        (
            ("--event", "A game", "--kickoff", "soon", "--pick", "chiefs", "--odds", "150"),
            "error: --kickoff: soon is not a date or a time, such as 2026-12-13T13:00",
        ),
        (
            ("--event", "A game", "--pick", "chiefs", "--odds", "150", "--boost-cap", "25"),
            "error: the bet cannot be saved:\n  A boost cap needs a profit boost.",
        ),
        (
            ("--event", "A game", "--pick", "chiefs", "--odds", "150", "--boost", "0"),
            "error: the bet cannot be saved:\n"
            "  A profit boost is a percentage, more than 0 and at most 1000.",
        ),
        (
            ("--event", "A game", "--pick", "chiefs", "--odds", "150", "--boost", "1500"),
            "error: the bet cannot be saved:\n"
            "  A profit boost is a percentage, more than 0 and at most 1000.",
        ),
        (
            ("--event", "A game", "--pick", "chiefs", "--odds", "150", "--boost", "nan"),
            "error: the bet cannot be saved:\n"
            "  A profit boost is a percentage, more than 0 and at most 1000.",
        ),
        (
            ("--event", "A game", "--pick", " ", "--odds", "150", "--stake", "0"),
            "error: the bet cannot be saved:\n"
            "  The bet needs its pick.\n"
            "  The stake is a number of dollars, more than 0.",
        ),
        (
            ("--event", " ", "--pick", "chiefs", "--odds", "150"),
            "error: the bet cannot be saved:\n  The bet needs its game.",
        ),
        (
            (
                *("--event", "A game", "--pick", "x", "--odds", "150"),
                *("--boost", "25", "--boost-cap", "0"),
            ),
            "error: the bet cannot be saved:\n  A boost cap is a number of dollars, more than 0.",
        ),
        (
            (
                *("--event", "A game", "--market", "parlay", "--legs", "1"),
                *("--pick", "x", "--odds", "400"),
            ),
            "error: the bet cannot be saved:\n  A parlay has a whole number of legs, 2 or more.",
        ),
    ],
)
def test_a_bet_that_cannot_be_logged_says_why_and_is_not_saved(
    bets: Bets,
    settings: Settings,
    capsys: pytest.CaptureFixture[str],
    arguments: tuple[str, ...],
    error: str,
) -> None:
    code = bets("add", "--book", "fanduel", "--market", "h2h", "--stake", "10", *arguments)

    assert code == 1
    assert capsys.readouterr().err.strip() == error
    assert not settings.bets_file.exists()


def in_play_then_next_week(bets: Bets) -> None:
    """The provider lists the Chiefs game in play, and their game a week later."""
    bets.odds_api.routes[EVENTS_PATH] = [
        event_json(),
        event_json(
            NEXT_EVENT_ID,
            commence_time="2026-12-20T18:00:00Z",
            home_team="Las Vegas Raiders",
            away_team="Kansas City Chiefs",
        ),
    ]
    bets.at(SUNDAY.replace(hour=13, minute=5))


def test_a_bet_placed_after_kickoff_is_not_matched_to_the_teams_next_game(
    bets: Bets, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    in_play_then_next_week(bets)

    assert bets("add", *MONEYLINE, "--odds", "+180", "--stake", "10") == 1
    assert capsys.readouterr().err.strip() == (
        "error: Dallas Cowboys at Kansas City Chiefs had kicked off when the bet was placed, "
        "so it is not matched to a game. Log it with --event instead. If it was placed "
        "before kickoff, give that time with --placed and the day of the game with --kickoff."
    )
    assert not settings.bets_file.exists()


def test_a_bet_logged_after_kickoff_is_on_the_game_it_was_placed_on(
    bets: Bets, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    in_play_then_next_week(bets)
    late = ("--odds", "+180", "--stake", "10", "--placed", "2026-12-10")

    assert bets("add", *MONEYLINE, *late, "--kickoff", "2026-12-13") == 0

    assert capsys.readouterr().out.splitlines()[1:] == [
        "    Dallas Cowboys at Kansas City Chiefs, Sun Dec 13, 1:00 PM EST",
        "It will not get a closing price: the game has kicked off.",
    ]
    (bet,) = read_log(settings.bets_file)
    assert (bet.event_id, bet.kickoff) == (EVENT_ID, SUNDAY.replace(hour=13, minute=0))


def test_a_bet_logged_late_is_matched_only_when_the_day_of_its_game_is_given(
    bets: Bets, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    # On Monday the Chiefs' Sunday game has ended, and only next week's is listed.
    bets.odds_api.routes[EVENTS_PATH] = [
        event_json(
            NEXT_EVENT_ID,
            commence_time="2026-12-20T18:00:00Z",
            home_team="Las Vegas Raiders",
            away_team="Kansas City Chiefs",
        )
    ]
    bets.at(SUNDAY.replace(day=14))
    late = ("--pick", "chiefs", "--odds", "-150", "--stake", "10", "--placed", "2026-12-13T12:00")
    chiefs = ("--book", "fanduel", "--game", "chiefs", "--market", "h2h")

    assert bets("add", *chiefs, *late) == 1
    assert capsys.readouterr().err.strip() == (
        "error: the bet was placed a while ago, and a game that has ended is no longer "
        "listed. If it is on Kansas City Chiefs at Las Vegas Raiders, add --kickoff "
        "2026-12-20 to confirm it. If not, log it with --event instead."
    )

    assert bets("add", *chiefs, *late, "--kickoff", "2026-12-13") == 1
    assert capsys.readouterr().err.strip() == (
        "error: no listed game with a team called chiefs kicks off on 2026-12-13. A game "
        "that has ended is no longer listed: log the bet with --event instead."
    )
    assert not settings.bets_file.exists()

    assert bets("add", *chiefs, *late, "--kickoff", "2026-12-20") == 0
    (bet,) = read_log(settings.bets_file)
    assert bet.event_id == NEXT_EVENT_ID


def test_the_day_of_the_game_picks_it_among_a_teams_listed_games(
    bets: Bets, settings: Settings
) -> None:
    in_play_then_next_week(bets)
    bets.at(THURSDAY)
    chiefs = ("--book", "fanduel", "--game", "chiefs", "--market", "h2h", "--pick", "raiders")

    assert bets("add", *chiefs, "--odds", "+240", "--stake", "5", "--kickoff", "2026-12-20") == 0

    (bet,) = read_log(settings.bets_file)
    assert (bet.event_id, bet.selection) == (NEXT_EVENT_ID, "Las Vegas Raiders")
    assert bet.event == "Kansas City Chiefs at Las Vegas Raiders"


@pytest.fixture
def two_games(bets: Bets) -> Bets:
    """The same two teams at 1:00 PM and at 7:00 PM on Sunday, as baseball's can play."""
    bets.odds_api.routes[EVENTS_PATH] = [
        event_json(NEXT_EVENT_ID, commence_time="2026-12-14T00:00:00Z"),
        event_json(commence_time="2026-12-13T18:00:00Z"),
    ]
    return bets


def test_on_a_day_with_two_games_the_time_picks_one(two_games: Bets, settings: Settings) -> None:
    add = ("add", *MONEYLINE, "--odds", "+110", "--stake", "5", "--kickoff")

    for kickoff in ("2026-12-13", "2026-12-13T13:00", "2026-12-13T19:00"):
        assert two_games(*add, kickoff) == 0

    logged = [bet.event_id for bet in read_log(settings.bets_file)]
    assert logged == [EVENT_ID, EVENT_ID, NEXT_EVENT_ID]


def test_a_bet_is_never_moved_to_the_days_other_game(
    two_games: Bets, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    """Logged or matched once the first of the two has started, it may be a bet on that one."""
    two_games.at(SUNDAY.replace(hour=13, minute=5))
    add = ("add", *MONEYLINE, "--odds", "+110", "--stake", "5", "--kickoff")

    for kickoff in ("2026-12-13", "2026-12-13T13:00"):
        assert two_games(*add, kickoff) == 1
        assert "had kicked off when the bet was placed" in capsys.readouterr().err
    assert two_games(*add, "2026-12-13T19:00") == 0

    own_words = ("--event", "Cowboys at Chiefs", "--kickoff", "2026-12-13T13:00")
    typed = ("--book", "fanduel", "--market", "h2h", "--pick", "chiefs", "--odds", "+110")
    assert two_games("add", *own_words, *typed, "--stake", "5") == 0
    assert two_games("link", "2", "--game", "chiefs") == 1
    assert "had kicked off when the bet was placed" in capsys.readouterr().err
    assert [bet.event_id for bet in read_log(settings.bets_file)] == [NEXT_EVENT_ID, None]


def test_a_stake_over_the_bankroll_rules_is_logged_with_a_warning(
    bets: Bets, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    settings.bankroll_file.write_text(RULES, encoding="utf-8")

    assert bets("add", *MONEYLINE, "--odds", "+180", "--stake", "25") == 0
    over = capsys.readouterr().out
    assert bets("add", *SPREAD, "--point", "-6.5", "--odds", "-105", "--stake", "15") == 0
    within = capsys.readouterr().out
    assert bets("add", *MONEYLINE, "--odds", "+180", "--stake", "40", "--bonus-bet") == 0
    bonus = capsys.readouterr().out

    assert over.splitlines()[-1] == (
        "This stake is over your bankroll rules: the maximum stake allowed $15.00. "
        "It is logged all the same, because the log holds every bet."
    )
    assert "bankroll rules" not in within
    # A bonus bet's stake is not the owner's money, so the rules do not apply to it.
    assert "bankroll rules" not in bonus
    assert len(read_log(settings.bets_file)) == 3


def test_the_bankroll_command_shows_the_rules_and_the_most_they_allow(
    two_bets: Bets, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    settings.bankroll_file.write_text(RULES, encoding="utf-8")

    assert two_bets("bankroll") == 0

    assert capsys.readouterr().out.splitlines() == [
        "Bankroll rules",
        "  Budget: $100.00",
        "  Maximum stake: $15.00",
        "  Loss limit: $50.00 a month",
        "  Counting every bet in the log",
        "",
        "Where it stands at Thu Dec 10, 4:00 PM EST",
        "  Settled bets: $0.00",
        "  On open bets: $30.00 of your own money",
        "  Bankroll now: $70.00",
        (
            "  Lost this month, since Tue Dec 1, 12:00 AM EST: $0.00, which leaves $20.00 "
            "before the loss limit, with the open bets counted as lost"
        ),
        "  The most the rules allow on a new bet now: $15.00, the maximum stake.",
        "",
        (
            "`smart-bets` never suggests a stake beyond these rules, and `promos` marks a "
            "stake or a hedge that is over them. " + HELPLINE
        ),
    ]


def test_the_bankroll_command_works_before_any_bet_and_needs_its_rules(
    bets: Bets, settings: Settings, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert bets("bankroll") == 1
    assert capsys.readouterr().err.strip() == (
        f"error: there are no bankroll rules at {settings.bankroll_file}. Copy "
        "bankroll.example.toml to bankroll.toml and set your own budget, maximum stake "
        "and loss limit."
    )

    other = tmp_path / "other.toml"
    other.write_text(RULES, encoding="utf-8")

    assert bets("bankroll", "--rules", str(other)) == 0
    assert "  Bankroll now: $100.00" in capsys.readouterr().out


def test_the_list_shows_the_log_and_can_leave_out_settled_bets(
    two_bets: Bets, capsys: pytest.CaptureFixture[str]
) -> None:
    assert two_bets("settle", "1", "lost") == 0
    capsys.readouterr()

    assert two_bets("list") == 0
    everything = capsys.readouterr().out
    assert two_bets("list", "--open") == 0
    still_open = capsys.readouterr().out

    assert everything.splitlines() == [
        "#2 open: Kansas City Chiefs -6.5 -105 at DraftKings, $20.00",
        (
            "    Dallas Cowboys at Kansas City Chiefs, Sun Dec 13, 1:00 PM EST. "
            "Placed Thu Dec 10, 4:00 PM EST."
        ),
        "#1 lost -$10.00: Dallas Cowboys moneyline +180 at FanDuel, $10.00",
        (
            "    Dallas Cowboys at Kansas City Chiefs, Sun Dec 13, 1:00 PM EST. "
            "Placed Thu Dec 10, 4:00 PM EST."
        ),
    ]
    assert still_open.splitlines() == everything.splitlines()[:2]


def test_a_command_that_reads_the_log_says_so_when_there_is_none(
    bets: Bets, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    for command in (["list"], ["report"], ["summary"], ["close"], ["settle", "1", "won"]):
        assert bets(*command) == 1
        assert capsys.readouterr().err.strip() == (
            f"error: there is no bet log at {settings.bets_file} yet. Add a bet with "
            "`sportstools bets add`, import a file with `sportstools bets import`, or "
            "pass --file."
        )


def test_settling_a_bet_records_how_it_ended(
    two_bets: Bets, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    two_bets.at(SUNDAY.replace(hour=16, minute=20))

    assert two_bets("settle", "1", "won") == 0
    won = capsys.readouterr().out
    assert (
        two_bets("settle", "2", "cash_out", "--payout", "12.50", "--on", "12/13/2026 2:45 PM") == 0
    )
    cashed_out = capsys.readouterr().out

    assert won.splitlines() == [
        "Settled bet #1 as won: Dallas Cowboys moneyline +180 at FanDuel, $10.00",
        "    It won $18.00.",
        "    It counts from Sun Dec 13, 4:20 PM EST, in 2026's summary.",
    ]
    assert cashed_out.splitlines()[-2:] == [
        "    It lost $7.50.",
        "    It counts from Sun Dec 13, 2:45 PM EST, in 2026's summary.",
    ]
    first, second = read_log(settings.bets_file)
    assert (first.result, first.settled) == ("won", two_bets.now)
    assert (second.result, second.payout) == ("cash_out", 12.5)
    assert second.settled == datetime(2026, 12, 13, 14, 45, tzinfo=PENNSYLVANIA)


# A made-up game that kicks off on New Year's Eve, and the morning after it.
NEW_YEARS_EVE = datetime(2026, 12, 31, 20, 15, tzinfo=PENNSYLVANIA)
NEW_YEARS_DAY = datetime(2027, 1, 1, 9, 0, tzinfo=PENNSYLVANIA)


def test_a_bet_settled_the_morning_after_says_its_year_and_the_command_that_moves_it(
    bets: Bets, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    # Placed at noon on the day of the game, after the start of the day it is moved to.
    placed = NEW_YEARS_EVE.replace(hour=12, minute=0)
    write_log(settings.bets_file, [open_bet(stake=50, placed=placed, kickoff=NEW_YEARS_EVE)])
    bets.at(NEW_YEARS_DAY)

    assert bets("settle", "1", "cash_out", "--payout", "30") == 0
    said = capsys.readouterr().out.splitlines()

    assert said[1:] == [
        "    It lost $20.00.",
        "    It counts from Fri Jan 1, 9:00 AM EST, in 2027's summary.",
        (
            "    Its game started in 2026. If the book settled the bet that year too, move it "
            "there with `sportstools bets settle 1 cash_out --on 2026-12-31 --reason "
            '"settled in 2026"`.'
        ),
    ]
    # The command works as it is written, and keeps what the bet was paid.
    command = shlex.split(said[-1].split("`")[1])
    assert command[:2] == ["sportstools", "bets"]
    assert bets(*command[2:]) == 0
    assert capsys.readouterr().out.splitlines()[1:3] == [
        "    It lost $20.00. Before, it lost $20.00.",
        (
            "    It counts from Thu Dec 31 2026, 12:00 AM EST, in place of Fri Jan 1, 9:00 AM "
            "EST, so in 2026's summary, not 2027's."
        ),
    ]
    (moved_bet,) = read_log(settings.bets_file)
    assert (moved_bet.result, moved_bet.payout) == ("cash_out", 30)
    assert moved_bet.settled == datetime(2026, 12, 31, tzinfo=PENNSYLVANIA)


def leg_on(kickoff: datetime) -> dict[str, object]:
    return {
        "event": "A made-up game",
        "event_id": f"{kickoff:%Y%m%d}",
        "kickoff": kickoff,
        "market": "h2h",
        "selection": "Made-up Team",
    }


@pytest.mark.parametrize(
    ("values", "on", "said"),
    [
        pytest.param(
            {"kickoff": NEW_YEARS_EVE},
            ("--on", "2026-12-31"),
            ["    It counts from Thu Dec 31 2026, 12:00 AM EST, in 2026's summary."],
            id="dated in the game's year",
        ),
        pytest.param(
            {"kickoff": NEW_YEARS_EVE},
            ("--on", "2027-01-01T01:00"),
            ["    It counts from Fri Jan 1, 1:00 AM EST, in 2027's summary."],
            id="dated after the game's year, as meant",
        ),
        pytest.param(
            {"kickoff": None, "event_id": None},
            (),
            ["    It counts from Fri Jan 1, 9:00 AM EST, in 2027's summary."],
            id="no start known for its game",
        ),
        pytest.param(
            # 12:30 AM on January 1 in London is still December 31 in Pennsylvania.
            {"kickoff": datetime(2027, 1, 1, 0, 30, tzinfo=UTC)},
            (),
            [
                "    It counts from Fri Jan 1, 9:00 AM EST, in 2027's summary.",
                (
                    "    Its game started in 2026. If the book settled the bet that year too, "
                    "move it there with `sportstools bets settle 1 lost --on 2026-12-31 "
                    '--reason "settled in 2026"`.'
                ),
            ],
            id="the game's day is in Eastern time",
        ),
        pytest.param(
            {"legs": [leg_on(SUNDAY), leg_on(NEW_YEARS_EVE)], "kickoff": SUNDAY},
            (),
            [
                "    It counts from Fri Jan 1, 9:00 AM EST, in 2027's summary.",
                (
                    "    The last of its games in the log started in 2026. If the book settled "
                    "the bet that year too, move it there with `sportstools bets settle 1 lost "
                    '--on 2026-12-31 --reason "settled in 2026"`.'
                ),
            ],
            id="a parlay goes by its last game",
        ),
        pytest.param(
            {
                "legs": [leg_on(NEW_YEARS_EVE), leg_on(NEW_YEARS_DAY.replace(hour=1))],
                "kickoff": NEW_YEARS_EVE,
            },
            (),
            ["    It counts from Fri Jan 1, 9:00 AM EST, in 2027's summary."],
            id="a parlay whose last game is in the new year",
        ),
    ],
)
def test_settling_says_when_a_bet_counts_and_offers_the_move_only_when_it_may_be_wrong(  # noqa: PLR0913, PLR0917 - three are the case's
    bets: Bets,
    settings: Settings,
    capsys: pytest.CaptureFixture[str],
    values: dict[str, Any],
    on: tuple[str, ...],
    said: list[str],
) -> None:
    parlay = {"market": "parlay", "selection": "Two teams", "point": None, "event_id": None}
    extra = parlay | {"leg_count": 2} if "legs" in values else {}
    write_log(settings.bets_file, [open_bet(**extra | values)])
    bets.at(NEW_YEARS_DAY)

    assert bets("settle", "1", "lost", *on) == 0

    assert capsys.readouterr().out.splitlines()[2:] == said


def test_a_boosted_bet_shows_its_boosted_to_win_and_settles_without_a_payout(
    bets: Bets, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    code = bets(
        "add", *MONEYLINE, "--odds", "+180", "--stake", "10", "--boost", "50", "--boost-cap", "5"
    )

    assert code == 0
    # +180 wins $18.00 on $10.00. Half again is $9.00, and the cap holds it to $5.00.
    assert capsys.readouterr().out.splitlines()[0] == (
        "Logged bet #1: Dallas Cowboys moneyline +180 with a 50% profit boost "
        "(at most $5.00 extra) at FanDuel, $10.00 to win $23.00"
    )
    (logged,) = read_log(settings.bets_file)
    assert (logged.odds, logged.boost, logged.boost_cap) == (180, 50, 5)

    bets.at(SUNDAY)
    assert bets("close") == 0
    assert capsys.readouterr().out.splitlines()[3] == (
        "    Closing price: +180, seen 30 min before kickoff. Your price before the boost "
        "was the same, an edge of -3.8% at the closing fair chance. The boost pays 17.9% "
        "more on top, an edge of +13.4% with it."
    )

    bets.at(SUNDAY.replace(hour=16, minute=20))
    assert bets("settle", "1", "won") == 0
    assert capsys.readouterr().out.splitlines()[1] == "    It won $23.00."
    (won,) = read_log(settings.bets_file)
    assert (won.payout, won.returned) == (None, 33)

    assert bets("report") == 0
    report = capsys.readouterr().out
    assert "Overall: profit +$23.00, a return of +230.0%" in report
    assert "Ahead of the close: 0. Level: 1. Behind: 0." in report
    assert "1 bet had a profit boost, compared above at the price before it." in report


def test_a_push_breaks_even_and_a_wrong_settlement_changes_nothing(
    two_bets: Bets, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    assert two_bets("settle", "2", "push") == 0
    assert capsys.readouterr().out.splitlines()[1] == "    It broke even."

    assert two_bets("settle", "1", "cash_out") == 1
    assert capsys.readouterr().err.strip() == (
        "error: the bet cannot be saved:\n  A cashed-out bet needs its payout."
    )
    assert two_bets("settle", "1", "cash_out", "--payout", "-5") == 1
    assert capsys.readouterr().err.strip() == (
        "error: the bet cannot be saved:\n"
        "  What the book paid back is a number of dollars, 0 or more."
    )
    assert two_bets("settle", "9", "won") == 1
    assert capsys.readouterr().err.strip() == "error: the log has no bet 9"
    assert two_bets("settle", "1", "won", "--on", "later") == 1
    assert "--on: later is not a date or a time" in capsys.readouterr().err
    assert [bet.result for bet in read_log(settings.bets_file)] == ["open", "push"]


def test_a_settled_bet_s_result_is_changed_with_a_reason_and_its_earlier_row_kept(
    two_bets: Bets, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    evening = SUNDAY.replace(hour=16, minute=20)
    two_bets.at(evening)
    assert two_bets("settle", "1", "lost") == 0
    log = settings.bets_file.read_bytes()
    (lost, _) = read_log(settings.bets_file)
    capsys.readouterr()
    two_bets.at(evening + timedelta(days=1))

    refused = two_bets("settle", "1", "won")
    refusal = capsys.readouterr().err.strip()
    unchanged = settings.bets_file.read_bytes()
    changed = two_bets("settle", "1", "won", "--reason", "picked the wrong result")

    assert (refused, changed) == (1, 0)
    assert refusal == (
        "error: bet #1 has settled already, as lost. To change its result, run the command "
        'again with --reason, saying why, such as "picked the wrong result". Its earlier row '
        "is kept in the log's history with the reason."
    )
    assert unchanged == log
    history = settings.bets_file.with_name("bets.history.csv")
    assert capsys.readouterr().out.splitlines() == [
        (
            "Settled bet #1 again as won, in place of lost: Dallas Cowboys moneyline +180 at "
            "FanDuel, $10.00"
        ),
        "    It won $18.00. Before, it lost $10.00.",
        (
            f"Its earlier row is kept in {history}, with when it was changed and why: "
            '"picked the wrong result".'
        ),
    ]
    (won, _) = read_log(settings.bets_file)
    # It still counts from when it settled, so in the same year as the result it replaced.
    assert (won.result, won.settled) == ("won", evening)
    assert [
        (change.changed, change.change, change.reason, change.bet)
        for change in read_history(settings.bets_file)
    ] == [(two_bets.now, "resettled", "picked the wrong result", lost)]


def test_each_result_a_bet_had_is_kept_and_on_can_move_when_it_settled(
    two_bets: Bets, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    two_bets.at(SUNDAY.replace(hour=16, minute=20))
    first = two_bets("settle", "2", "cash_out", "--payout", "12.50")
    second = two_bets("settle", "2", "cash_out", "--payout", "15", "--reason", "typed it wrong")
    capsys.readouterr()

    third = two_bets("settle", "2", "void", "--reason", "game called off", "--on", "2026-12-14")

    assert (first, second, third) == (0, 0, 0)
    assert capsys.readouterr().out.splitlines()[:3] == [
        (
            "Settled bet #2 again as void, in place of cash_out: Kansas City Chiefs -6.5 -105 "
            "at DraftKings, $20.00"
        ),
        "    It broke even. Before, it lost $5.00.",
        "    It counts from Mon Dec 14, 12:00 AM EST, in place of Sun Dec 13, 4:20 PM EST.",
    ]
    (_, void) = read_log(settings.bets_file)
    assert (void.result, void.payout) == ("void", None)
    assert void.settled == datetime(2026, 12, 14, tzinfo=PENNSYLVANIA)
    assert [
        (change.change, change.reason, change.bet.result, change.bet.payout)
        for change in read_history(settings.bets_file)
    ] == [
        ("resettled", "typed it wrong", "cash_out", 12.5),
        ("resettled", "game called off", "cash_out", 15),
    ]


def test_a_bet_left_with_its_result_keeps_its_payout_and_says_when_it_moved_year(
    two_bets: Bets, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    sunday_evening = SUNDAY.replace(hour=16, minute=20)
    two_bets.at(sunday_evening)
    # A dead heat paid back half of what +180 on $10.00 pays: $19.00 in place of $28.00.
    first = two_bets("settle", "1", "won", "--payout", "19")
    log = settings.bets_file.read_bytes()
    capsys.readouterr()
    two_bets.at(datetime(2027, 1, 4, 9, 0, tzinfo=PENNSYLVANIA))
    january = ("--on", "2027-01-02T12:00")

    same = two_bets("settle", "1", "won")
    said = capsys.readouterr().out.strip()
    refused = two_bets("settle", "1", "won", *january)
    refusal = capsys.readouterr().err.strip()
    unchanged = settings.bets_file.read_bytes()
    moved = two_bets("settle", "1", "won", *january, "--reason", "it settled in January")

    assert (first, same, refused, moved) == (0, 0, 1, 0)
    assert said == (
        "Bet #1 has settled as won already: Dallas Cowboys moneyline +180 at FanDuel, $10.00"
    )
    assert refusal == (
        "error: bet #1 has settled already, as won. To change its settle date, run the "
        'command again with --reason, saying why, such as "typed it wrong". Its earlier row '
        "is kept in the log's history with the reason."
    )
    assert unchanged == log
    assert capsys.readouterr().out.splitlines()[:3] == [
        "Settled bet #1 again as won: Dallas Cowboys moneyline +180 at FanDuel, $10.00",
        "    It won $9.00. Before, it won $9.00.",
        (
            "    It counts from Sat Jan 2, 12:00 PM EST, in place of Sun Dec 13 2026, 4:20 PM "
            "EST, so in 2027's summary, not 2026's."
        ),
    ]
    (won, _) = read_log(settings.bets_file)
    assert (won.payout, won.settled) == (19, datetime(2027, 1, 2, 12, 0, tzinfo=PENNSYLVANIA))
    history = read_history(settings.bets_file)
    assert [(change.bet.payout, change.bet.settled) for change in history] == [(19, sunday_evening)]


def test_a_bet_settled_again_as_it_was_or_open_with_a_reason_changes_nothing(
    two_bets: Bets, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    two_bets.at(SUNDAY.replace(hour=16, minute=20))
    assert two_bets("settle", "1", "lost") == 0
    log = settings.bets_file.read_bytes()
    capsys.readouterr()

    again = two_bets("settle", "1", "lost")
    out = capsys.readouterr().out
    reasoned = two_bets("settle", "2", "won", "--reason", "it won")
    err = capsys.readouterr().err

    assert (again, reasoned) == (0, 1)
    assert out.splitlines() == [
        "Bet #1 has settled as lost already: Dallas Cowboys moneyline +180 at FanDuel, $10.00"
    ]
    assert err.strip() == (
        "error: bet #2 is still open, so it has no result to change: settle it without a reason."
    )
    assert settings.bets_file.read_bytes() == log
    assert not settings.bets_file.with_name("bets.history.csv").exists()


def test_a_bet_logged_settled_without_its_date_keeps_none_when_its_result_changes(
    bets: Bets, settings: Settings
) -> None:
    write_log(settings.bets_file, [settled_bet("lost", settled=None)])

    code = bets("settle", "1", "push", "--reason", "it was a push")

    assert code == 0
    assert [(bet.result, bet.settled) for bet in read_log(settings.bets_file)] == [("push", None)]


LOST_MONEYLINE = [
    "#1 lost -$10.00: Dallas Cowboys moneyline +180 at FanDuel, $10.00",
    (
        "    Dallas Cowboys at Kansas City Chiefs, Sun Dec 13, 1:00 PM EST. "
        "Placed Thu Dec 10, 4:00 PM EST."
    ),
]


@pytest.mark.parametrize("answer", ["y", "yes", " YES "])
def test_a_bet_removed_from_the_log_is_kept_in_full_in_its_history(
    two_bets: Bets,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    answer: str,
) -> None:
    two_bets.at(SUNDAY.replace(hour=16, minute=20))
    settled = two_bets("settle", "1", "lost")
    (logged, _) = read_log(settings.bets_file)
    capsys.readouterr()
    asked = answering(monkeypatch, f"{answer}\n")

    code = two_bets("remove", "1", "--reason", "  logged   twice ")

    printed = capsys.readouterr()
    assert (settled, code, len(asked), printed.err) == (0, 0, 1, "")
    # The bet is shown, and removed only once the question is answered yes.
    history = settings.bets_file.with_name("bets.history.csv")
    assert printed.out.splitlines() == [
        "This bet would be removed from the log:",
        *LOST_MONEYLINE,
        f'Remove bet #1, because "logged twice"? [y/N] {answer}',
        "Removed bet #1 from the log:",
        *LOST_MONEYLINE,
        "It no longer counts in the report or in 2026's summary.",
        f'Its whole row is kept in {history}, with when it was removed and why: "logged twice".',
    ]
    assert [bet.id for bet in read_log(settings.bets_file)] == [2]
    (change,) = read_history(settings.bets_file)
    assert (change.changed, change.change, change.reason) == (
        two_bets.now,
        "removed",
        "logged twice",
    )
    assert change.bet == logged


def test_the_summary_and_the_list_leave_out_a_bet_removed(
    two_bets: Bets, capsys: pytest.CaptureFixture[str]
) -> None:
    two_bets.at(SUNDAY.replace(hour=16, minute=20))
    settled = [two_bets("settle", "1", "won"), two_bets("settle", "2", "lost")]
    removed = two_bets("remove", "1", "--reason", "logged by mistake", "--yes")
    capsys.readouterr()

    shown = [two_bets("summary", "--year", "2026"), two_bets("list")]

    out = capsys.readouterr().out
    assert (settled, removed, shown) == ([0, 0], 0, [0, 0])
    assert "All bets: 1 settled" in out
    assert "  Winning bets: 0, winnings of $0.00" in out
    assert "FanDuel" not in out
    assert "#1 " not in out


def test_an_open_bet_is_removed_without_the_steps_it_had_left(
    bets: Bets, capsys: pytest.CaptureFixture[str]
) -> None:
    logged = bets(
        "add",
        *("--book", "fanduel", "--event", "Two-leg parlay", "--market", "parlay"),
        *("--pick", "Chiefs and Lions", "--legs", "2", "--odds", "+264", "--stake", "5"),
    )
    matched = bets("leg", "1", "--game", "chiefs", "--market", "h2h", "--pick", "chiefs")
    capsys.readouterr()

    code = bets("remove", "1", "--reason", "the wrong book", "--yes")

    out = capsys.readouterr().out.splitlines()
    assert (logged, matched, code) == (0, 0, 0)
    assert out[:2] == [
        "Removed bet #1 from the log:",
        "#1 open: Chiefs and Lions (parlay) +264 at FanDuel, $5.00",
    ]
    # An open bet counted in no year's summary, and has no step left once it is removed.
    assert not any("summary" in line or "legs are matched" in line for line in out)
    assert out[-1].endswith('with when it was removed and why: "the wrong book".')


def test_a_removed_bet_s_number_is_never_given_to_another(
    two_bets: Bets, settings: Settings, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source = tmp_path / "from-a-spreadsheet.csv"
    source.write_text(
        "Placed,Book,Event,Market,Selection,Odds,Stake\n"
        "12/9/2026,draftkings,Made-up game,h2h,Home Team,+150,5\n",
        encoding="utf-8",
    )
    codes = [two_bets("remove", "2", "--reason", "logged twice", "--yes")]

    codes.append(two_bets("add", *MONEYLINE, "--odds", "+175", "--stake", "10"))
    added = capsys.readouterr().out.splitlines()[-3]
    codes += [
        two_bets("remove", "3", "--reason", "logged twice", "--yes"),
        two_bets("import", str(source)),
    ]

    assert codes == [0, 0, 0, 0]
    assert added == "Logged bet #3: Dallas Cowboys moneyline +175 at FanDuel, $10.00"
    assert [bet.id for bet in read_log(settings.bets_file)] == [1, 4]
    assert [change.bet.id for change in read_history(settings.bets_file)] == [2, 3]


def test_a_removal_needs_its_reason_and_its_bet(
    two_bets: Bets,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    log = settings.bets_file.read_bytes()
    asked = answering(monkeypatch)

    codes = [two_bets("remove", "1", "--reason", "  "), two_bets("remove", "9", "--reason", "x")]
    refused = capsys.readouterr().err.splitlines()
    with pytest.raises(SystemExit) as stopped:
        two_bets("remove", "1")

    # Each is refused before the bet is shown and the question asked.
    assert (codes, asked) == ([1, 1], [])
    assert refused == [
        (
            "error: give the reason bet #1 is removed, such as logged twice. It is kept with "
            "the bet's row."
        ),
        "error: the log has no bet 9",
    ]
    assert stopped.value.code == 2
    assert "the following arguments are required: --reason" in capsys.readouterr().err
    assert settings.bets_file.read_bytes() == log
    assert not settings.bets_file.with_name("bets.history.csv").exists()


# Enter alone and any answer but yes, typed with its Enter, mean no. So do Ctrl+C and the
# end of the input at a terminal, Ctrl+D, which answer nothing, and y or yes ended with
# Ctrl+D rather than Enter.
NOT_YES = ["\n", "n\n", "no\n", "yess\n", KeyboardInterrupt, "", "y", "yes"]


@pytest.mark.parametrize("answer", NOT_YES)
def test_any_answer_but_yes_removes_nothing(
    two_bets: Bets,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    answer: str | type[BaseException],
) -> None:
    log = settings.bets_file.read_bytes()
    asked = answering(monkeypatch, answer, stdin=Terminal)

    code = two_bets("remove", "2", "--reason", "logged twice")

    printed = capsys.readouterr()
    typed = answer.removesuffix("\n") if isinstance(answer, str) else ""
    assert (code, len(asked), printed.err) == (0, 1, "")
    assert printed.out.splitlines()[-2:] == [
        f'Remove bet #2, because "logged twice"? [y/N] {typed}',
        "Nothing was removed: bet #2 is still in the log.",
    ]
    assert settings.bets_file.read_bytes() == log
    assert not settings.bets_file.with_name("bets.history.csv").exists()


def ctrl_d() -> str:
    """The input's end typed at a terminal elsewhere than Windows, which shows nothing."""
    return ""


def ctrl_z_then_enter() -> str:
    """The input's end typed at Windows' console, which shows ^Z and the Enter."""
    sys.stdout.write("^Z\n")
    return ""


# How the input's end is typed at a terminal, whether its Enter ends the question's line,
# and what is shown after the question.
TYPED_ENDS = [(ctrl_d, False, ""), (ctrl_z_then_enter, True, "^Z")]


@pytest.mark.parametrize("typed", TYPED_ENDS)
def test_the_input_s_end_at_a_terminal_ends_the_question_s_line_once_and_removes_nothing(
    two_bets: Bets,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    typed: tuple[Callable[[], str], bool, str],
) -> None:
    """Ctrl+D ends the input with no Enter, so the question's line is ended here, and what
    is printed next starts a line of its own. The Enter after Ctrl+Z on Windows has ended
    it already, so no empty line follows. The log and its history are left as they were,
    and it is no error."""
    (end, with_enter, shown) = typed
    removed = two_bets("remove", "1", "--reason", "logged twice", "--yes")
    history = settings.bets_file.with_name("bets.history.csv")
    kept = (settings.bets_file.read_bytes(), history.read_bytes())
    capsys.readouterr()
    answering(monkeypatch, end)
    monkeypatch.setattr(cli, "END_TYPED_WITH_ENTER", with_enter)

    code = two_bets("remove", "2", "--reason", "logged twice")

    printed = capsys.readouterr()
    lines = printed.out.splitlines()
    left = (settings.bets_file.read_bytes(), history.read_bytes())
    assert (removed, code, printed.err) == (0, 0, "")
    assert lines[-2:] == [
        f'Remove bet #2, because "logged twice"? [y/N] {shown}',
        "Nothing was removed: bet #2 is still in the log.",
    ]
    assert left == kept


def test_a_removal_keeps_when_the_answer_came_not_when_the_question_was_asked(
    two_bets: Bets,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    answered = THURSDAY + timedelta(hours=3)

    def hours_later() -> str:
        """The question waits three hours for its answer."""
        two_bets.at(answered)
        return "y\n"

    answering(monkeypatch, hours_later)

    code = two_bets("remove", "1", "--reason", "logged twice")
    capsys.readouterr()
    refused = two_bets("settle", "1", "won")

    assert (code, refused) == (0, 1)
    assert [change.changed for change in read_history(settings.bets_file)] == [answered]
    assert capsys.readouterr().err.startswith(
        "error: bet #1 was removed from the log on Thu Dec 10, 7:00 PM EST"
    )


# The question `bets remove 2 --reason "logged twice"` asks, and what it says when the bet is
# left in the log.
QUESTION = 'Remove bet #2, because "logged twice"? [y/N] '
NOT_REMOVED = "Nothing was removed: bet #2 is still in the log."

# The warning when the input ends with no answer, where it is not a terminal.
ENDED = (
    "warning: the input ended with no answer. Add --yes to remove bet #2 without the question.\n"
)

# The error when the input cannot be read at all.
UNREADABLE = (
    "error: the input cannot be read, so bet #2 was not removed. Add --yes to remove it "
    "without the question.\n"
)


@pytest.fixture
def one_removed(two_bets: Bets, capsys: pytest.CaptureFixture[str]) -> Bets:
    """Two bets logged and the first removed, so the log has a history to keep as it is."""
    code = two_bets("remove", "1", "--reason", "logged twice", "--yes")
    capsys.readouterr()
    assert code == 0
    return two_bets


def on_disk(settings: Settings) -> tuple[bytes, bytes]:
    """The log and its history, byte for byte."""
    history = settings.bets_file.with_name("bets.history.csv")
    return (settings.bets_file.read_bytes(), history.read_bytes())


def test_the_input_s_end_with_no_answer_off_a_terminal_warns_and_removes_nothing(
    one_removed: Bets,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """`< /dev/null`, `ssh -n` and an empty pipe end the input with nothing before it, and
    Ctrl+D typed through `docker compose exec -T` or `ssh` without `-t` arrives just as they
    do. The command was not run as it should be, so a warning says how to remove the bet
    without the question, though it is no error. Only stdout says the bet is still in the
    log."""
    kept = on_disk(settings)
    asked = answering(monkeypatch, "", stdin=Piped)

    code = one_removed("remove", "2", "--reason", "logged twice")

    printed = capsys.readouterr()
    out = printed.out.splitlines()
    after = out[out.index(QUESTION) + 1 :]
    left = on_disk(settings)
    assert (code, asked, printed.err, after) == (0, [""], ENDED, [NOT_REMOVED])
    assert left == kept


class Held(io.StringIO):
    """stdout sent to a pipe or a file, where Python holds what is printed until it is
    flushed. Then it reaches `pipe`, which stderr reaches at once."""

    def __init__(self, pipe: list[str]) -> None:
        super().__init__()
        self.pipe = pipe

    def flush(self) -> None:
        self.pipe.append(self.getvalue())
        self.seek(0)
        self.truncate()


class Unheld(io.StringIO):
    """stderr sent to the same pipe or file as stdout, which it reaches as it is written."""

    def __init__(self, pipe: list[str]) -> None:
        super().__init__()
        self.pipe = pipe

    def write(self, text: str) -> int:
        self.pipe.append(text)
        return len(text)


def test_the_warning_follows_what_the_command_says_in_one_pipe_with_it(
    one_removed: Bets, monkeypatch: pytest.MonkeyPatch
) -> None:
    """With stdout and stderr sent to one pipe or file, as with `2>&1 | tee`, the warning
    still comes after the line that says the bet is still in the log."""
    pipe: list[str] = []
    answering(monkeypatch, "", stdin=Piped)

    with redirect_stdout(Held(pipe)), redirect_stderr(Unheld(pipe)):
        code = one_removed("remove", "2", "--reason", "logged twice")
        sys.stdout.flush()  # as Python does when the command exits

    last = "".join(pipe).splitlines(keepends=True)[-3:]
    assert (code, last) == (0, [f"{QUESTION}\n", f"{NOT_REMOVED}\n", ENDED])


# Inputs that cannot be read at all, by what reading them raises and the input it is read
# from: one opened only for writing, as nohup leaves it, or one whose file was closed since
# the command started, which raise OSError, as a terminal that cannot be read does; and one
# Python has closed, which raises ValueError.
UNREADABLE_INPUTS = [(OSError, Piped), (OSError, Terminal), (ValueError, Piped)]


@pytest.mark.parametrize("unreadable", UNREADABLE_INPUTS)
def test_an_input_that_cannot_be_read_is_an_error_and_removes_nothing(
    one_removed: Bets,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    unreadable: tuple[type[BaseException], type[io.StringIO]],
) -> None:
    """The question is shown before its answer is read, so its line is ended before the
    error, and nothing on stdout follows it."""
    (raised, stdin) = unreadable
    kept = on_disk(settings)
    asked = answering(monkeypatch, raised, stdin=stdin)

    code = one_removed("remove", "2", "--reason", "logged twice")

    printed = capsys.readouterr()
    ended_line = printed.out.endswith(f"{QUESTION}\n")
    left = on_disk(settings)
    assert (code, asked, printed.err, ended_line) == (1, [raised], UNREADABLE, True)
    assert left == kept


def test_with_no_input_at_all_the_question_is_not_shown_and_it_is_an_error(
    one_removed: Bets,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """`<&-` starts the command with its input closed, and Python then has none. Nothing
    could answer the question, so neither it nor the bet above it is shown: the error alone
    says that the bet was not removed."""
    kept = on_disk(settings)
    monkeypatch.setattr(sys, "stdin", None)

    code = one_removed("remove", "2", "--reason", "logged twice")

    printed = capsys.readouterr()
    left = on_disk(settings)
    assert (code, printed.out, printed.err) == (1, "", UNREADABLE)
    assert left == kept


@contextmanager
def null_device(folder: Path) -> Iterator[TextIO]:
    """`< /dev/null`, or `< NUL` on Windows, whose null device says it is a terminal."""
    with Path(os.devnull).open(encoding="utf-8") as stdin:
        yield stdin


@contextmanager
def empty_pipe(folder: Path) -> Iterator[TextIO]:
    """A pipe closed with nothing written to it."""
    (read_end, write_end) = os.pipe()
    os.close(write_end)
    with os.fdopen(read_end, encoding="utf-8") as stdin:
        yield stdin


@contextmanager
def byte_order_mark(folder: Path) -> Iterator[TextIO]:
    """What Windows PowerShell's `@() |` sends when its $OutputEncoding is UTF-8 with a byte
    order mark: the mark alone, which is no answer."""
    answers = folder / "answers"
    answers.write_bytes(b"\xef\xbb\xbf")
    with answers.open(encoding="utf-8") as stdin:
        yield stdin


@contextmanager
def not_text(folder: Path) -> Iterator[TextIO]:
    """An answer read that is not text in the input's encoding, as from `printf '\\xff\\n' |`."""
    answers = folder / "answers"
    answers.write_bytes(b"\xff\n")
    with answers.open(encoding="utf-8") as stdin:
        yield stdin


@contextmanager
def write_only(folder: Path) -> Iterator[TextIO]:
    """An input opened only for writing, as nohup opens the null device in its place."""
    descriptor = os.open(os.devnull, os.O_WRONLY)
    with os.fdopen(descriptor, encoding="utf-8") as stdin:
        yield stdin


@contextmanager
def closed_descriptor(folder: Path) -> Iterator[TextIO]:
    """An input whose file was closed since the command started."""
    descriptor = os.open(os.devnull, os.O_RDONLY)
    with os.fdopen(descriptor, encoding="utf-8", closefd=False) as stdin:
        os.close(descriptor)
        yield stdin


@contextmanager
def closed_file(folder: Path) -> Iterator[TextIO]:
    """An input Python has closed since the command started."""
    with Path(os.devnull).open(encoding="utf-8") as stdin:
        stdin.close()
        yield stdin


# Real inputs with no answer that is yes, and what each gives: the exit code, what stderr
# says, and the lines printed after the question.
REAL_INPUTS: list[tuple[Callable[[Path], AbstractContextManager[TextIO]], int, str, list[str]]] = [
    (null_device, 0, ENDED, [NOT_REMOVED]),
    (empty_pipe, 0, ENDED, [NOT_REMOVED]),
    (byte_order_mark, 0, ENDED, [NOT_REMOVED]),
    (not_text, 0, "", [NOT_REMOVED]),
    (write_only, 1, UNREADABLE, []),
    (closed_descriptor, 1, UNREADABLE, []),
    (closed_file, 1, UNREADABLE, []),
]


@pytest.mark.parametrize("real", REAL_INPUTS)
def test_a_real_input_with_no_yes_to_read_removes_nothing(
    one_removed: Bets,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    real: tuple[Callable[[Path], AbstractContextManager[TextIO]], int, str, list[str]],
) -> None:
    """Read from a real file or pipe, not a stand-in, as the command reads it. The input's
    end with nothing before it warns, as does a byte order mark alone. Windows says its null
    device is a terminal, yet `< NUL` gives no answer there, as `< /dev/null` does elsewhere.
    What is read but is not text is no, as any answer but yes is. An input that cannot be
    read at all is an error. The log and its history are left as they were."""
    (opened, exit_code, said, after) = real
    kept = on_disk(settings)
    with opened(settings.bets_file.parent) as stdin:
        monkeypatch.setattr(sys, "stdin", stdin)
        code = one_removed("remove", "2", "--reason", "logged twice")

    printed = capsys.readouterr()
    out = printed.out.splitlines()
    then = out[out.index(QUESTION) + 1 :]
    left = on_disk(settings)
    assert (code, printed.err, then) == (exit_code, said, after)
    assert left == kept


# What is typed at a real terminal, the bets left in the log, and whether the command ends
# the question's line itself, as it does when no Enter typed has: y then Ctrl+D; y, Ctrl+D,
# then Enter; Ctrl+D alone; n then Enter; y then Enter; yes then Enter.
AT_A_TERMINAL = [
    (b"y\x04", [1, 2], True),
    (b"y\x04\n", [1, 2], True),
    (b"\x04", [1, 2], True),
    (b"n\n", [1, 2], False),
    (b"y\n", [1], False),
    (b"yes\n", [1], False),
]

# How long a read may wait for an Enter that is not typed before one is: should the command
# wait on after Ctrl+D, the test then fails rather than hangs.
ENTER_LATER = 5.0


@pytest.mark.parametrize("typed", AT_A_TERMINAL)
def test_only_y_or_yes_then_enter_removes_at_a_real_terminal(
    two_bets: Bets,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    typed: tuple[bytes, list[int], bool],
) -> None:
    """A pseudo-terminal, as `docker compose exec` and `ssh -t` give. Ctrl+D after y passes
    y on with no line end, and that is no at once, though an Enter follows. The terminal
    shows what is typed, its Enter included, so the command ends the question's line only
    when no Enter has. Windows has none."""
    (keys, left, line_ended) = typed
    pty = pytest.importorskip("pty")
    (keyboard, terminal) = pty.openpty()
    os.write(keyboard, keys)
    enter = threading.Timer(ENTER_LATER, os.write, (keyboard, b"\n"))
    enter.start()
    try:
        with os.fdopen(terminal, encoding="utf-8") as stdin:
            monkeypatch.setattr(sys, "stdin", stdin)
            code = two_bets("remove", "2", "--reason", "logged twice")
    finally:
        enter.cancel()
        enter.join()
        os.close(keyboard)

    printed = capsys.readouterr()
    after = printed.out.partition(QUESTION)[2]
    kept = [bet.id for bet in read_log(settings.bets_file)]
    ended_here = after.startswith("\n")
    assert (code, kept, ended_here, printed.err) == (0, left, line_ended, "")


def test_an_input_that_cannot_say_whether_it_is_a_terminal_is_not_one(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    closed = io.StringIO()
    closed.close()
    monkeypatch.setattr(sys, "stdin", closed)

    assert not cli.at_terminal()


# What is read in answer, the line printed after the question, and what stderr says. An
# answer that the input's end rather than a line end ends is no. An input at its end with
# nothing before it, which a pipe or a file cannot tell from Ctrl+D, is no with a warning.
READ_ANSWERS = [
    ("y\n", "Removed bet #2 from the log:", ""),
    ("y", NOT_REMOVED, ""),
    ("n\n", NOT_REMOVED, ""),
    ("", NOT_REMOVED, ENDED),
]


@pytest.mark.parametrize("read", READ_ANSWERS)
def test_the_question_s_line_is_ended_when_its_answer_is_not_typed_at_a_terminal(
    two_bets: Bets,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    read: tuple[str, str, str],
) -> None:
    """An answer read from a pipe or a file, as with `echo y |`, shows nowhere, so what is
    printed next starts a line of its own rather than running on from the question."""
    (typed, then, said) = read
    monkeypatch.setattr(sys, "stdin", Piped(typed))

    code = two_bets("remove", "2", "--reason", "logged twice")

    printed = capsys.readouterr()
    out = printed.out.splitlines()
    asked = out.index(QUESTION)
    assert (code, printed.err) == (0, said)
    assert out[asked + 1 : asked + 2] == [then]


# What a file or a pipe holds in answer, and the bets left in the log: y or yes with no line
# end after it, as `printf y |` gives and as y then Ctrl+D twice arrives through
# `docker compose exec -T` or `ssh` without `-t`; y or yes with one, as `echo y |` gives;
# and y with one after a byte order mark, as Windows PowerShell's `'y' |` gives when its
# $OutputEncoding is UTF-8 with one.
READ_TO_THE_END = [
    (b"y", [1, 2]),
    (b"yes", [1, 2]),
    (b"y\n", [1]),
    (b"yes\r\n", [1]),
    (b"\xef\xbb\xbfy\r\n", [1]),
]


@pytest.mark.parametrize("read", READ_TO_THE_END)
def test_only_y_or_yes_then_a_line_end_removes_when_read_from_a_file_or_a_pipe(
    two_bets: Bets,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    read: tuple[bytes, list[int]],
) -> None:
    """Read from a real file, as the command reads it. Only y or yes then Enter removes the
    bet, wherever the answer is read from: the input's end after y is no, as Ctrl+D after it
    is at a terminal. Through `exec -T`, the first Ctrl+D after y passes it on, and the
    second ends the input."""
    (held, left) = read
    answers = settings.bets_file.with_name("answers")
    answers.write_bytes(held)
    with answers.open(encoding="utf-8") as stdin:
        monkeypatch.setattr(sys, "stdin", stdin)
        code = two_bets("remove", "2", "--reason", "logged twice")

    printed = capsys.readouterr()
    out = printed.out.splitlines()
    asked = out.index('Remove bet #2, because "logged twice"? [y/N] ')
    kept = [bet.id for bet in read_log(settings.bets_file)]
    assert (code, printed.err, kept) == (0, "", left)
    if left == [1, 2]:
        assert out[asked + 1 :] == ["Nothing was removed: bet #2 is still in the log."]
        assert not settings.bets_file.with_name("bets.history.csv").exists()


def test_a_history_that_cannot_be_read_is_said_before_the_question(
    two_bets: Bets,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    history = settings.bets_file.with_name("bets.history.csv")
    history.write_text("not a history\n", encoding="utf-8")
    log = settings.bets_file.read_bytes()
    asked = answering(monkeypatch)

    code = two_bets("remove", "2", "--reason", "logged twice")

    assert (code, asked) == (1, [])
    assert capsys.readouterr().err.startswith(
        f"error: the bet log's history at {history} has problems:"
    )
    assert settings.bets_file.read_bytes() == log


def test_yes_removes_without_showing_the_bet_or_asking(
    two_bets: Bets,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    asked = answering(monkeypatch)

    code = two_bets("remove", "2", "--reason", "logged twice", "--yes")

    assert (code, asked) == (0, [])
    assert capsys.readouterr().out.startswith("Removed bet #2 from the log:\n")
    assert [bet.id for bet in read_log(settings.bets_file)] == [1]


def test_a_bet_changed_while_the_question_waited_is_not_removed(
    two_bets: Bets,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    two_bets.at(SUNDAY.replace(hour=16, minute=20))

    def settled_elsewhere() -> str:
        """The bet is settled, as from another window or the web app, before the answer."""
        assert two_bets("settle", "1", "won") == 0
        return "y\n"

    answering(monkeypatch, settled_elsewhere)

    code = two_bets("remove", "1", "--reason", "logged twice")

    assert code == 1
    assert capsys.readouterr().err.strip() == (
        "error: bet #1 changed while the question waited for an answer, so it was not "
        "removed. Run bets remove again to see it as it is now."
    )
    assert [(bet.id, bet.result) for bet in read_log(settings.bets_file)] == [
        (1, "won"),
        (2, "open"),
    ]
    assert not settings.bets_file.with_name("bets.history.csv").exists()


# Answers that do not remove the bet: n then Enter and Ctrl+D at a terminal, and the
# input's end off one, which would otherwise warn.
NOT_REMOVING = [("n\n", Terminal), ("", Terminal), ("", Piped)]


@pytest.mark.parametrize(("answer", "stdin"), NOT_REMOVING)
def test_a_bet_removed_elsewhere_while_the_question_waited_is_said_to_be(
    two_bets: Bets,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    answer: str,
    stdin: type[io.StringIO],
) -> None:
    """A bet removed elsewhere, as from the web app, while the question waited for an answer
    that does not remove it is not said to be still in the log, and no warning says to add
    --yes, which would now be refused."""

    def removed_elsewhere() -> str:
        assert two_bets("remove", "2", "--reason", "from the web app", "--yes") == 0
        return answer

    answering(monkeypatch, removed_elsewhere, stdin=stdin)

    code = two_bets("remove", "2", "--reason", "logged twice")

    printed = capsys.readouterr()
    said = printed.out.splitlines()[-1]
    assert (code, printed.err) == (0, "")
    assert said == (
        "Nothing was removed here: bet #2 was removed from the log while the question waited, "
        'on Thu Dec 10, 4:00 PM EST: "from the web app".'
    )


def test_a_bet_gone_from_the_log_with_no_history_of_it_is_said_to_have_left(
    two_bets: Bets,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A bet taken out of the log by hand while the question waited has no removal in the
    history to tell of, so only that it left the log is said."""

    def edited_by_hand() -> str:
        write_log(settings.bets_file, read_log(settings.bets_file)[:1])
        return ""

    answering(monkeypatch, edited_by_hand, stdin=Piped)

    code = two_bets("remove", "2", "--reason", "logged twice")

    printed = capsys.readouterr()
    said = printed.out.splitlines()[-1]
    assert (code, printed.err) == (0, "")
    assert said == "Nothing was removed here: bet #2 left the log while the question waited."


def test_the_log_is_not_held_while_the_question_waits(
    two_bets: Bets, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    def changed_elsewhere() -> str:
        """The web service or a watch, in another process, takes the log before the answer,
        as it could not if `bets remove` held it while asking."""
        with held_elsewhere(settings.bets_file):
            pass
        return "y\n"

    answering(monkeypatch, changed_elsewhere)

    code = two_bets("remove", "1", "--reason", "logged twice")

    assert code == 0
    assert [bet.id for bet in read_log(settings.bets_file)] == [2]


def test_a_removal_the_log_cannot_take_keeps_nothing_in_the_history(
    two_bets: Bets,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    first = two_bets("remove", "1", "--reason", "logged twice", "--yes")
    log = settings.bets_file.read_bytes()
    history = settings.bets_file.with_name("bets.history.csv")
    kept = history.read_bytes()
    capsys.readouterr()

    def fail(path: Path, bets: Sequence[Bet]) -> None:
        raise BetLogError(f"the bet log at {path} could not be written (PermissionError)")

    monkeypatch.setattr(commands, "write_log", fail)
    code = two_bets("remove", "2", "--reason", "logged twice", "--yes")

    assert (first, code) == (0, 1)
    assert "could not be written (PermissionError)" in capsys.readouterr().err
    assert settings.bets_file.read_bytes() == log
    assert history.read_bytes() == kept


def test_a_removal_whose_history_cannot_be_written_leaves_the_log_as_it_was(
    two_bets: Bets,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    log = settings.bets_file.read_bytes()

    def fail(path: Path, text: str, *, what: str) -> None:
        raise BetLogError(f"{what} could not be written (PermissionError)")

    monkeypatch.setattr(history, "write_file", fail)
    code = two_bets("remove", "1", "--reason", "logged twice", "--yes")

    # The history is written first, so the log never loses a bet the history does not keep.
    assert code == 1
    assert "history at" in capsys.readouterr().err
    assert settings.bets_file.read_bytes() == log
    assert not settings.bets_file.with_name("bets.history.csv").exists()


def test_a_bet_removed_is_not_brought_back_by_importing_it_again(
    bets: Bets, settings: Settings, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source = tmp_path / "from-a-spreadsheet.csv"
    source.write_text(
        "Placed,Book,Event,Market,Selection,Point,Odds,Stake\n"
        "12/9/2026 8:15 PM,FanDuel,Made-up game,totals,Over,44.5,-108,15\n"
        "12/9/2026,draftkings,Made-up game,h2h,Home Team,,+150,5\n",
        encoding="utf-8",
    )
    codes = [
        bets("import", str(source)),
        bets("remove", "2", "--reason", "logged by mistake", "--yes"),
    ]
    capsys.readouterr()

    codes.append(bets("import", str(source)))

    history = settings.bets_file.with_name("bets.history.csv")
    assert codes == [0, 0, 0]
    assert capsys.readouterr().out.strip() == (
        f"Added 0 bets from {source} to {settings.bets_file}. Left out 1 bet already in the "
        f"log. Left out 1 bet removed from the log before, kept in {history}."
    )
    assert [bet.id for bet in read_log(settings.bets_file)] == [1]


@pytest.mark.parametrize("closing", ["", '"the last, and least"'])
def test_a_quote_mark_left_open_stops_an_import_and_a_change_to_the_log(
    two_bets: Bets,
    settings: Settings,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    closing: str,
) -> None:
    source = tmp_path / "from-a-spreadsheet.csv"
    row = "12/9/2026,draftkings,Made-up game,h2h,Home Team,+150,5,"
    source.write_text(
        "Placed,Book,Event,Market,Selection,Odds,Stake,Notes\n"
        f'{row}"left open\n{row}\n{row}{closing}\n',
        encoding="utf-8",
    )
    log = settings.bets_file.read_bytes()

    codes = [two_bets("import", str(source))]
    untouched = settings.bets_file.read_bytes() == log
    opened = log.replace(b"\n2,", b'"left open\n2,', 1)
    settings.bets_file.write_bytes(opened)
    codes += [two_bets("list"), two_bets("add", *MONEYLINE, "--odds", "+175", "--stake", "10")]

    said = [line for line in capsys.readouterr().err.splitlines() if "quote mark" in line]
    assert codes == [1, 1, 1]
    assert untouched
    assert [line.partition(" the quote")[0] for line in said] == ["  line 2: notes:"] * 3
    assert settings.bets_file.read_bytes() == opened


def corrections(settings: Settings) -> list[tuple[str, str, Bet]]:
    """Each change the log's history keeps, with its reason and the bet as it was."""
    changes = read_history(settings.bets_file)
    return [(change.change, change.reason, change.bet) for change in changes]


def kept_row(settings: Settings, reason: str = "") -> str:
    """The last line of an answer about a bet changed: where its earlier row is kept."""
    history = settings.bets_file.with_name("bets.history.csv")
    why = f' and why: "{reason}"' if reason else ""
    return f"Its earlier row is kept in {history}, with when it was changed{why}."


def test_an_open_bet_s_details_are_corrected_and_its_earlier_row_kept(
    two_bets: Bets, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    before, other = read_log(settings.bets_file)
    two_bets.at(THURSDAY + timedelta(hours=1))

    code = two_bets("edit", "1", "--odds", "+150", "--stake", "25", "--note", "Typed it wrong")

    assert code == 0
    assert capsys.readouterr().out.splitlines() == [
        "Corrected bet #1: Dallas Cowboys moneyline +150 at FanDuel, $25.00",
        "    Odds: +150, in place of +180.",
        "    Stake: $25.00, in place of $10.00.",
        "    Note: Typed it wrong, in place of none.",
        kept_row(settings),
    ]
    changed = before.model_copy(update={"odds": 150, "stake": 25, "notes": "Typed it wrong"})
    assert read_log(settings.bets_file) == [changed, other]
    # The reason is optional for an open bet, and the earlier row is kept without one.
    assert corrections(settings) == [("corrected", "", before)]
    assert read_history(settings.bets_file)[0].changed == two_bets.now


def test_every_detail_of_a_bet_can_be_corrected_and_the_optional_ones_taken_out(
    bets: Bets, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    logged = bets("add", *PROP)
    (before,) = read_log(settings.bets_file)
    capsys.readouterr()

    changed = bets(
        "edit",
        *("1", "--book", "draftkings", "--pick", "under", "--player", "Other Backer"),
        *("--point", "245.5", "--odds", "+105", "--stake", "7.50", "--bonus-bet"),
        *("--boost", "50", "--boost-cap", "10", "--placed", "2026-12-09T20:15"),
        *("--note", "Made up", "--reason", "  the   other slip "),
    )

    assert (logged, changed) == (0, 0)
    assert capsys.readouterr().out.splitlines() == [
        (
            "Corrected bet #1: Other Backer under 245.5 (player_pass_yds) +105 with a 50% "
            "profit boost (at most $10.00 extra) at DraftKings, $7.50 bonus bet to win $11.81"
        ),
        "    Book: DraftKings, in place of FanDuel.",
        "    Pick: under, in place of over.",
        "    Player: Other Backer, in place of Quinn Backer.",
        "    Line: 245.5, in place of 250.5.",
        "    Odds: +105, in place of -115.",
        "    Stake: $7.50, in place of $5.00.",
        "    Bonus bet: yes, in place of no.",
        "    Profit boost: 50%, in place of none.",
        "    Boost cap: $10.00, in place of none.",
        "    Placed: Wed Dec 9, 8:15 PM EST, in place of Thu Dec 10, 4:00 PM EST.",
        "    Note: Made up, in place of none.",
        kept_row(settings, "the other slip"),
    ]
    (bet,) = read_log(settings.bets_file)
    assert (bet.id, bet.event, bet.market) == (1, before.event, before.market)

    cleared = bets(
        "edit",
        *("1", "--clear", "boost", "--clear", "note", "--clear", "player", "--no-bonus-bet"),
    )

    assert cleared == 0
    assert capsys.readouterr().out.splitlines()[1:] == [
        "    Player: none, in place of Other Backer.",
        "    Bonus bet: no, in place of yes.",
        # The cap goes with the boost it capped.
        "    Profit boost: none, in place of 50%.",
        "    Boost cap: none, in place of $10.00.",
        "    Note: none, in place of Made up.",
        (
            "It will not get a closing price until its player is named: `sportstools bets "
            "player 1 NAME`, with the player's full name."
        ),
        kept_row(settings),
    ]
    assert [(kind, why) for kind, why, _ in corrections(settings)] == [
        ("corrected", "the other slip"),
        ("corrected", ""),
    ]


def test_a_settled_bet_is_corrected_with_a_reason_and_its_profit_worked_out_again(
    two_bets: Bets, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    two_bets.at(SUNDAY.replace(hour=16, minute=20))
    won = two_bets("settle", "1", "won")
    log = settings.bets_file.read_bytes()
    (before, _) = read_log(settings.bets_file)
    capsys.readouterr()

    unexplained = two_bets("edit", "1", "--stake", "20")
    refusal = capsys.readouterr().err.strip()
    blank = two_bets("edit", "1", "--stake", "20", "--reason", "  ")
    blank_refusal = capsys.readouterr().err.strip()
    unchanged = settings.bets_file.read_bytes()
    corrected = two_bets("edit", "1", "--stake", "20", "--reason", "typed it wrong")

    assert (won, unexplained, blank, corrected) == (0, 1, 1, 0)
    assert refusal == (
        "error: bet #1 has settled already, as won. To correct it, run the command again with "
        '--reason, saying why, such as "typed it wrong". Its earlier row is kept in the log\'s '
        "history with the reason."
    )
    assert blank_refusal == (
        "error: give the reason bet #1 is corrected, such as typed it wrong. It is kept with "
        "the bet's earlier row."
    )
    assert unchanged == log
    assert capsys.readouterr().out.splitlines() == [
        "Corrected bet #1: Dallas Cowboys moneyline +180 at FanDuel, $20.00",
        "    Stake: $20.00, in place of $10.00.",
        "    It won $36.00. Before, it won $18.00.",
        kept_row(settings, "typed it wrong"),
    ]
    (after, _) = read_log(settings.bets_file)
    assert (after.result, after.settled, after.profit) == ("won", before.settled, 36)
    assert corrections(settings) == [("corrected", "typed it wrong", before)]

    noted = two_bets("edit", "1", "--note", "Made up", "--reason", "for later")
    # A note changes nothing about what the bet won, so nothing is said of it.
    assert noted == 0
    assert capsys.readouterr().out.splitlines()[1:] == [
        "    Note: Made up, in place of none.",
        kept_row(settings, "for later"),
    ]


def test_a_payout_given_for_a_bet_stays_when_its_stake_is_corrected(
    two_bets: Bets, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    two_bets.at(SUNDAY.replace(hour=16, minute=20))
    cashed = two_bets("settle", "2", "cash_out", "--payout", "12.50")
    capsys.readouterr()

    code = two_bets("edit", "2", "--stake", "10", "--reason", "typed it wrong")

    assert (cashed, code) == (0, 0)
    assert capsys.readouterr().out.splitlines()[1:4] == [
        "    Stake: $10.00, in place of $20.00.",
        "    It won $2.50. Before, it lost $7.50.",
        (
            "    The $12.50 the book paid back was given rather than worked out, so it stays. "
            "Settle the bet again to change it."
        ),
    ]
    (_, bet) = read_log(settings.bets_file)
    assert (bet.payout, bet.profit) == (12.5, 2.5)

    again = two_bets("edit", "2", "--note", "Made up", "--reason", "for later")
    # What the payout would be worked out from is as it was, so it is not brought up.
    assert again == 0
    assert "paid back" not in capsys.readouterr().out


@pytest.mark.parametrize(
    ("option", "value"), [("--boost", "50"), ("--boost-cap", "4"), ("--odds", "+150")]
)
def test_a_payout_given_is_named_whatever_it_would_be_worked_out_from_changes(
    bets: Bets,
    settings: Settings,
    capsys: pytest.CaptureFixture[str],
    option: str,
    value: str,
) -> None:
    dead_heat = settled_bet("won", payout=19, boost=25, boost_cap=5)
    write_log(settings.bets_file, [dead_heat])

    code = bets("edit", "1", option, value, "--reason", "typed it wrong")

    assert code == 0
    assert "The $19.00 the book paid back was given" in capsys.readouterr().out


def test_a_payout_of_nothing_given_for_a_bet_stays_too(
    bets: Bets, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    # A bonus bet that pushed came back as nothing, and turns out to have been cash.
    push = settled_bet("push", payout=0, stake=10, bonus_bet=True)
    lost = settled_bet("lost", id=2, payout=0)
    write_log(settings.bets_file, [push, lost])

    codes = [bets("edit", "1", "--no-bonus-bet", "--reason", "it was cash")]
    said = capsys.readouterr().out.splitlines()
    codes.append(bets("edit", "2", "--stake", "5", "--reason", "typed it wrong"))

    assert codes == [0, 0]
    assert said[2:4] == [
        "    It lost $10.00. Before, it broke even.",
        (
            "    The $0.00 the book paid back was given rather than worked out, so it stays. "
            "Settle the bet again to change it."
        ),
    ]
    # A lost bet pays nothing either way, so there is nothing to say of it.
    assert "paid back" not in capsys.readouterr().out


def test_a_bet_settled_without_a_date_counts_from_when_it_was_placed_once_corrected(
    bets: Bets, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    undated = {"settled": None, "event_id": None, "kickoff": None}
    write_log(settings.bets_file, [settled_bet("lost", **undated)])
    bets.at(datetime(2027, 1, 4, 9, 0, tzinfo=PENNSYLVANIA))

    code = bets("edit", "1", "--placed", "2027-01-02T12:00", "--reason", "the wrong day")

    assert code == 0
    assert capsys.readouterr().out.splitlines()[1:3] == [
        "    Placed: Sat Jan 2, 12:00 PM EST, in place of Thu Dec 10 2026, 4:00 PM EST.",
        (
            "    It counts from Sat Jan 2, 12:00 PM EST, in place of Thu Dec 10 2026, 4:00 PM "
            "EST, so in 2027's summary, not 2026's."
        ),
    ]


CLEARED = "Its closing price was cleared, since it was read for the bet as it was."
KEPT = (
    "Its closing price is kept, since the book lists one closing line for each side of a main "
    "spread or total: the line as corrected is compared with it."
)
LINELESS = (
    "Its closing price is kept, since the book lists one closing line for each side of a main "
    "spread or total, but the bet has no closing-line value until it has its line again."
)
PRICE_ONLY = (
    "Its closing price is kept, since the book lists one closing line for each side of a main "
    "spread or total, but it has no closing line to compare the line with, so only the prices "
    "are compared."
)


def test_a_closing_price_stays_unless_the_bet_moves_to_another_side(
    two_bets: Bets, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    two_bets.at(SUNDAY)
    closed = two_bets("close")
    read = read_log(settings.bets_file)
    capsys.readouterr()

    repriced = two_bets("edit", "2", "--odds", "-110", "--stake", "22")
    kept = read_log(settings.bets_file)[1]
    said = capsys.readouterr().out
    moved_line = two_bets("edit", "2", "--point", "-3.5")
    line_said = capsys.readouterr().out.splitlines()[1:]
    relined = read_log(settings.bets_file)[1]
    # Read again at the new line: a fresh read gives the same bet.
    read_again = two_bets("close")
    again = read_log(settings.bets_file)[1]
    capsys.readouterr()
    moved_side = two_bets("edit", "2", "--pick", "Dallas Cowboys")

    assert (closed, repriced, moved_line, read_again, moved_side) == (0, 0, 0, 0, 0)
    assert read[1].closing_odds is not None
    assert (kept.closing_odds, kept.closing_seen) == (read[1].closing_odds, read[1].closing_seen)
    assert "closing price" not in said
    # A main spread's price is the book's one line for the side, whatever the bet's line, so
    # it stays, and a read at the new line gives the same.
    assert line_said == ["    Line: -3.5, in place of -6.5.", KEPT, kept_row(settings)]
    assert relined == kept.model_copy(update={"point": -3.5})
    assert again == relined
    assert closing_value(relined) == closing_value(again)
    assert closing_value(relined) != closing_value(kept)
    # Another side was never this bet.
    assert capsys.readouterr().out.splitlines()[1:] == [
        "    Pick: Dallas Cowboys, in place of Kansas City Chiefs.",
        (
            f"{CLEARED} Run `sportstools bets close` within an hour of kickoff to read its "
            "closing price."
        ),
        kept_row(settings),
    ]
    first, second = read_log(settings.bets_file)
    assert first == read[0]
    assert (second.closing_odds, second.closing_point) == (None, None)
    assert (second.closing_fair, second.closing_seen) == (None, None)
    # The history keeps the price with the bet it was read for.
    assert corrections(settings)[-1][2] == relined


@pytest.mark.parametrize(
    ("logged", "line"),
    [
        ({"market": "alternate_spreads", "selection": "Kansas City Chiefs", "point": -9}, "-9.5"),
        (
            {"market": "player_pass_yds", "selection": "Over", "point": 250.5, "player": "A Name"},
            "249.5",
        ),
    ],
    ids=["alternate spread", "prop"],
)
def test_a_line_corrected_clears_the_closing_price_read_at_the_bet_s_own_line(
    bets: Bets,
    settings: Settings,
    capsys: pytest.CaptureFixture[str],
    logged: dict[str, Any],
    line: str,
) -> None:
    close = {"closing_odds": -120, "closing_point": logged["point"], "closing_seen": THURSDAY}
    write_log(settings.bets_file, [open_bet(**logged, **close)])
    bets.at(THURSDAY)

    code = bets("edit", "1", "--point", line)

    assert code == 0
    assert (
        capsys.readouterr()
        .out.splitlines()[2]
        .startswith(f"{CLEARED} Run `sportstools bets close --props` within an hour of kickoff")
    )
    (after,) = read_log(settings.bets_file)
    assert (after.point, after.closing_odds, after.closing_seen) == (float(line), None, None)


def test_a_main_spread_whose_line_is_taken_out_keeps_its_closing_price_for_the_line_again(
    bets: Bets, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    # Imported with its close, in the owner's own words, so it can go without its line.
    close = {"closing_odds": -115, "closing_point": -6.5, "closing_seen": THURSDAY}
    write_log(settings.bets_file, [open_bet(event="Cowboys at Chiefs", event_id=None, **close)])

    codes = [bets("edit", "1", "--clear", "point")]
    said = capsys.readouterr().out.splitlines()[1:]
    (lineless,) = read_log(settings.bets_file)
    codes.append(bets("edit", "1", "--point", "-3"))
    said_again = capsys.readouterr().out.splitlines()[1:]
    (relined,) = read_log(settings.bets_file)

    assert codes == [0, 0]
    assert said == ["    Line: none, in place of -6.5.", LINELESS, kept_row(settings)]
    assert (lineless.point, lineless.closing_odds, lineless.closing_point) == (None, -115, -6.5)
    # Without its line the bet is not compared with the close, until it has one again.
    assert closing_value(lineless) is None
    assert said_again == ["    Line: -3, in place of none.", KEPT, kept_row(settings)]
    value = closing_value(relined)
    assert value is not None
    assert value.line_gain == 3.5


def test_a_main_spread_imported_without_its_closing_line_keeps_its_price_compared_alone(
    bets: Bets, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    # Imported with a closing price but not the line it closed at.
    close = {"closing_odds": -115, "closing_seen": THURSDAY}
    logged = open_bet(event="Cowboys at Chiefs", event_id=None, **close)
    write_log(settings.bets_file, [logged])

    codes = [bets("edit", "1", "--point", "-3")]
    said = capsys.readouterr().out.splitlines()[1:]
    (relined,) = read_log(settings.bets_file)
    codes.append(bets("edit", "1", "--clear", "point"))
    said_lineless = capsys.readouterr().out.splitlines()[1:]
    (lineless,) = read_log(settings.bets_file)
    codes.append(bets("edit", "1", "--point", "-3"))
    said_again = capsys.readouterr().out.splitlines()[1:]
    (lined_again,) = read_log(settings.bets_file)

    assert codes == [0, 0, 0]
    assert said == ["    Line: -3, in place of -6.5.", PRICE_ONLY, kept_row(settings)]
    assert (relined.closing_odds, relined.closing_point) == (-115, None)
    # There is no closing line to set either line against, so the prices alone are
    # compared, as before the correction.
    value = closing_value(relined)
    assert value is not None
    assert value.line_gain == 0.0
    assert value == closing_value(logged)
    # Without its line, the bet has none to compare whatever the close has.
    assert said_lineless[1] == LINELESS
    assert closing_value(lineless) is None
    # Given its line again, its prices are compared, where before they were not.
    assert said_again == ["    Line: -3, in place of none.", PRICE_ONLY, kept_row(settings)]
    assert closing_value(lined_again) == value


@pytest.mark.parametrize(
    ("settle", "why_not"),
    [
        (False, "It will not get a closing price: the game has kicked off."),
        (True, "It cannot be read again: the bet has settled."),
    ],
)
def test_a_closing_price_cleared_after_kickoff_is_not_read_again(
    two_bets: Bets,
    settings: Settings,
    capsys: pytest.CaptureFixture[str],
    settle: bool,
    why_not: str,
) -> None:
    two_bets.at(SUNDAY)
    codes = [two_bets("close")]
    two_bets.at(SUNDAY.replace(hour=16, minute=20))
    if settle:
        codes.append(two_bets("settle", "1", "lost"))
    capsys.readouterr()

    codes.append(two_bets("edit", "1", "--pick", "chiefs", "--reason", "the other team"))

    assert set(codes) == {0}
    assert capsys.readouterr().out.splitlines()[1:3] == [
        "    Pick: Kansas City Chiefs, in place of Dallas Cowboys.",
        f"{CLEARED} {why_not}",
    ]
    assert read_log(settings.bets_file)[0].closing_odds is None


def test_a_parlay_moved_to_the_other_book_loses_its_legs_closing_prices(
    bets: Bets, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    codes = a_parlay_on_both_games(bets)
    bets.at(SUNDAY)
    codes.append(bets("close"))
    (before,) = read_log(settings.bets_file)
    capsys.readouterr()

    codes.append(bets("edit", "1", "--pick", "The Chiefs and the Lions"))
    (renamed,) = read_log(settings.bets_file)
    said = capsys.readouterr().out
    codes.append(bets("edit", "1", "--book", "draftkings"))

    assert set(codes) == {0}
    assert before.legs[0].closing_odds is not None
    # A parlay's pick is a name for its legs, each on a side of its own.
    assert renamed.legs == before.legs
    assert "closing price" not in said
    assert capsys.readouterr().out.splitlines()[1:] == [
        "    Book: DraftKings, in place of FanDuel.",
        (
            "Its legs' closing prices were cleared, since they were read at another book. Run "
            "`sportstools bets close` within an hour of each leg's kickoff to read its closing "
            "price."
        ),
        kept_row(settings),
    ]
    (bet,) = read_log(settings.bets_file)
    assert [leg.closing_odds for leg in bet.legs] == [None, None]
    assert [leg.event_id for leg in bet.legs] == [leg.event_id for leg in before.legs]

    codes.append(bets("close"))
    bets.at(SUNDAY.replace(hour=13, minute=30))
    capsys.readouterr()
    codes.append(bets("edit", "1", "--book", "fanduel"))
    assert set(codes) == {0}
    assert capsys.readouterr().out.splitlines()[2] == (
        "Its legs' closing prices were cleared, since they were read at another book. The "
        "parlay gets no closing price: a leg's game has kicked off since."
    )


@pytest.mark.parametrize(
    ("settle", "again"),
    [
        (
            False,
            "Run `sportstools bets close --props` within an hour of each leg's kickoff to read its "
            "closing price.",
        ),
        (True, "They cannot be read again: the bet has settled."),
    ],
    ids=["open", "settled"],
)
def test_a_parlay_on_a_prop_says_how_its_legs_are_read_again(
    bets: Bets, settings: Settings, capsys: pytest.CaptureFixture[str], settle: bool, again: str
) -> None:
    prop = {"market": "player_pass_yds", "selection": "Over", "point": 250.5, "player": "A Name"}
    close = {"closing_odds": -120, "closing_point": 250.5, "closing_seen": THURSDAY}
    values = two_legs(SUNDAY + timedelta(hours=1), SUNDAY + timedelta(hours=8), **prop, **close)
    write_log(settings.bets_file, [settled_bet("won", **values) if settle else open_bet(**values)])

    code = bets("edit", "1", "--book", "draftkings", "--reason", "the other book")

    assert code == 0
    assert capsys.readouterr().out.splitlines()[-2] == (
        f"Its legs' closing prices were cleared, since they were read at another book. {again}"
    )


@pytest.mark.parametrize("parlay", [False, True], ids=["a bet", "a parlay"])
def test_a_matched_bet_is_not_corrected_to_a_time_after_its_kickoff(
    bets: Bets, settings: Settings, capsys: pytest.CaptureFixture[str], parlay: bool
) -> None:
    if parlay:
        codes = a_parlay_on_both_games(bets)
    else:
        codes = [bets("add", *MONEYLINE, "--odds", "+180", "--stake", "10")]
    log = settings.bets_file.read_bytes()
    bets.at(SUNDAY.replace(hour=16, minute=20))
    capsys.readouterr()

    late = bets("edit", "1", "--placed", "2026-12-13T13:00")
    refusal = capsys.readouterr().err.strip()
    unchanged = settings.bets_file.read_bytes()
    before_kickoff = bets("edit", "1", "--placed", "2026-12-13T12:59")

    assert (set(codes), late, before_kickoff) == ({0}, 1, 0)
    assert refusal == (
        "error: Dallas Cowboys at Kansas City Chiefs kicked off Sun Dec 13, 1:00 PM EST, and a "
        "bet matched to its game is placed before then, so bet #1 was left as it was. If it was "
        "placed in play, remove it and add it again with the game in your own words."
    )
    assert unchanged == log
    (bet,) = read_log(settings.bets_file)
    assert bet.placed == datetime(2026, 12, 13, 12, 59, tzinfo=PENNSYLVANIA)


def test_a_bet_in_your_own_words_can_be_corrected_to_a_time_in_play(
    bets: Bets, settings: Settings
) -> None:
    write_log(settings.bets_file, [settled_bet("won", event_id=None)])
    bets.at(SUNDAY.replace(hour=16, minute=20))

    code = bets("edit", "1", "--placed", "2026-12-13T14:10", "--reason", "placed in play")

    assert code == 0
    (bet,) = read_log(settings.bets_file)
    assert bet.placed == datetime(2026, 12, 13, 14, 10, tzinfo=PENNSYLVANIA)


def test_a_correction_s_pick_is_one_of_its_game_s_teams(
    two_bets: Bets, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    log = settings.bets_file.read_bytes()

    neither = two_bets("edit", "1", "--pick", "eagles")
    refusal = capsys.readouterr().err.strip()
    unchanged = settings.bets_file.read_bytes()
    same = two_bets("edit", "1", "--pick", "dallas")

    assert (neither, same) == (1, 0)
    assert refusal == (
        "error: eagles does not pick one side of Dallas Cowboys at Kansas City Chiefs. Name one "
        "of the teams."
    )
    assert unchanged == log
    # The team is the one the bet has, by another part of its name.
    assert capsys.readouterr().out.strip() == (
        "Bet #1 reads that way already, so nothing was changed: Dallas Cowboys moneyline +180 "
        "at FanDuel, $10.00"
    )
    assert settings.bets_file.read_bytes() == log
    assert not settings.bets_file.with_name("bets.history.csv").exists()


def test_a_matched_bet_keeps_the_line_it_needs(
    bets: Bets, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    # A prop named in the owner's own words has no line, and one on a side needs it.
    words = {"market": "player_pass_yds", "selection": "Backer over", "player": "Quinn Backer"}
    lineless = open_bet(id=2, **words, point=None)
    write_log(settings.bets_file, [open_bet(), lineless, open_bet(id=3, point=None)])
    log = settings.bets_file.read_bytes()
    needs = (
        "error: a spread, a total or an over or under on a player needs its line. Add --point, "
        "such as --point -6.5."
    )

    cleared = bets("edit", "1", "--clear", "point")
    refusals = [capsys.readouterr().err.strip()]
    sided = bets("edit", "2", "--pick", "over")
    refusals.append(capsys.readouterr().err.strip())
    unchanged = settings.bets_file.read_bytes()
    with_line = bets("edit", "2", "--pick", "over", "--point", "250.5")
    said = capsys.readouterr().out.splitlines()
    # A bet logged without its line is not held to it when something else is corrected.
    repriced = bets("edit", "3", "--odds", "-105")

    assert (cleared, sided, with_line, repriced) == (1, 1, 0, 0)
    assert refusals == [needs, needs]
    assert unchanged == log
    # The line is what it lacked to get a closing price.
    assert said[1:3] == [
        "    Pick: over, in place of Backer over.",
        "    Line: 250.5, in place of none.",
    ]
    assert read_log(settings.bets_file)[2].odds == -105


@pytest.mark.parametrize(
    ("options", "refusal"),
    [
        ((), "give what to correct, such as --odds +150 or --stake 25"),
        (("--reason", "typed it wrong"), "give what to correct, such as --odds +150 or --stake 25"),
        (("--boost", "50", "--clear", "boost"), "give --boost or --clear boost, not both"),
        (("--note", "", "--clear", "note"), "give --note or --clear note, not both"),
        (
            ("--boost-cap", "10", "--clear", "boost"),
            "the bet cannot be saved:\n  A boost cap needs a profit boost.",
        ),
        (("--odds", "50"), "the bet cannot be saved:\n  American odds are at least +100 or "),
        (
            ("--odds", "+1500000"),
            "the bet cannot be saved:\n  Odds of +1,500,000 are past the limit of -100,000 or "
            "+100,000, so they are taken to be a typo.",
        ),
        (("--stake", "0"), "the bet cannot be saved:\n  The stake is a number of dollars, more "),
        (("--pick", " "), "the bet cannot be saved:\n  The bet needs its pick."),
        (("--placed", "later"), "--placed: later is not a date or a time, such as "),
        (("--placed", ""), "fill in --placed: a bet has the time it was placed"),
        (
            ("--player", "Quinn Backer"),
            "the bet cannot be saved:\n  A moneyline, a spread or a total is on a team: ",
        ),
        (
            ("--odds", "+150", "--reason", "typed \udcff"),
            "the reason bet #1 is corrected has a character that cannot be written to ",
        ),
    ],
)
def test_a_correction_that_cannot_be_made_says_why_and_changes_nothing(
    two_bets: Bets,
    settings: Settings,
    capsys: pytest.CaptureFixture[str],
    options: tuple[str, ...],
    refusal: str,
) -> None:
    log = settings.bets_file.read_bytes()

    code = two_bets("edit", "1", *options)

    assert code == 1
    assert capsys.readouterr().err.startswith(f"error: {refusal}")
    assert settings.bets_file.read_bytes() == log
    assert not settings.bets_file.with_name("bets.history.csv").exists()


def test_odds_at_the_limit_are_logged_and_corrected(
    bets: Bets, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    logged = bets("add", *MONEYLINE, "--odds", "-100000", "--stake", "10")
    corrected = bets("edit", "1", "--odds", "+100000")
    capsys.readouterr()

    assert (logged, corrected) == (0, 0)
    assert read_log(settings.bets_file)[0].odds == 100_000


def test_a_bet_in_the_log_past_the_odds_limit_still_reads_and_keeps_them_unless_corrected(
    bets: Bets, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    # Logged before odds past the limit were refused, as a slip for -110.
    write_log(settings.bets_file, [open_bet(odds=-1_100_000)])

    listed = bets("list")
    shown = capsys.readouterr().out
    restaked = bets("edit", "1", "--stake", "25")
    # The same odds typed again are not a change to them.
    retyped = bets("edit", "1", "--odds", "-1100000", "--stake", "30")
    capsys.readouterr()
    kept = read_log(settings.bets_file)[0]
    moved = bets("edit", "1", "--odds", "-1200000")
    refused = capsys.readouterr().err.strip()
    fixed = bets("edit", "1", "--odds", "-110")
    said = capsys.readouterr().out.splitlines()

    assert (listed, restaked, retyped, moved, fixed) == (0, 0, 0, 1, 0)
    assert "#1 open: Kansas City Chiefs -6.5 -1.1e+06 at FanDuel, $20.00" in shown
    assert (kept.odds, kept.stake) == (-1_100_000, 30)
    assert refused == (
        "error: the bet cannot be saved:\n"
        "  Odds of -1,200,000 are past the limit of -100,000 or +100,000, so they are taken "
        "to be a typo."
    )
    assert "    Odds: -110, in place of -1.1e+06." in said
    assert read_log(settings.bets_file)[0].odds == -110


def test_a_correction_that_cannot_be_written_leaves_the_log_and_its_history_as_they_were(
    two_bets: Bets,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    first = two_bets("edit", "1", "--stake", "12")
    before = (settings.bets_file.read_bytes(), history_path(settings.bets_file).read_bytes())
    capsys.readouterr()

    def fail(path: Path, bets: Sequence[Bet]) -> None:
        raise BetLogError(f"the bet log at {path} could not be written (PermissionError)")

    monkeypatch.setattr(commands, "write_log", fail)
    code = two_bets("edit", "1", "--stake", "15")

    assert (first, code) == (0, 1)
    assert "could not be written (PermissionError)" in capsys.readouterr().err
    after = (settings.bets_file.read_bytes(), history_path(settings.bets_file).read_bytes())
    assert after == before


def two_legs(first: datetime, second: datetime, **closes: Any) -> dict[str, Any]:
    """What makes a bet a parlay on two made-up games, kicking off at the times given."""
    leg = {"market": "h2h", "selection": "Home Team"} | closes
    legs = [
        leg | {"event": "The first game", "event_id": "one", "kickoff": first},
        leg | {"event": "The second game", "event_id": "two", "kickoff": second},
    ]
    values = {"market": "parlay", "selection": "Two teams", "point": None, "event_id": None}
    return values | {"kickoff": None, "leg_count": 2, "legs": legs}


@pytest.mark.parametrize("swapped", [False, True])
def test_a_parlay_is_placed_before_the_first_of_its_legs_games_wherever_it_is(
    bets: Bets, settings: Settings, capsys: pytest.CaptureFixture[str], swapped: bool
) -> None:
    kickoffs = [SUNDAY.replace(hour=13, minute=0), SUNDAY.replace(hour=20)]
    first, second = kickoffs[::-1] if swapped else kickoffs
    write_log(settings.bets_file, [settled_bet("won", **two_legs(first, second))])
    bets.at(SUNDAY + timedelta(days=1))

    code = bets("edit", "1", "--placed", "2026-12-13T15:00", "--reason", "the wrong time")

    assert code == 1
    early = "The second game" if swapped else "The first game"
    assert capsys.readouterr().err.startswith(f"error: {early} kicked off Sun Dec 13, 1:00 PM EST")


@pytest.mark.parametrize("matched", [False, True])
def test_a_bet_is_not_corrected_to_a_time_still_to_come(
    bets: Bets, settings: Settings, capsys: pytest.CaptureFixture[str], matched: bool
) -> None:
    write_log(settings.bets_file, [open_bet(event_id=EVENT_ID if matched else None)])
    log = settings.bets_file.read_bytes()

    # The game a matched bet is on is still to come too, so it was not placed in play.
    codes = [
        bets("edit", "1", "--placed", placed) for placed in ("2026-12-10T16:01", "2026-12-19T16:00")
    ]
    refusals = capsys.readouterr().err.splitlines()
    unchanged = settings.bets_file.read_bytes()
    codes.append(bets("edit", "1", "--placed", "2026-12-10T15:59"))

    assert codes == [1, 1, 0]
    assert (
        refusals
        == [
            "error: bet #1 cannot have been placed at a time still to come, so it was left as it "
            "was. Correct --placed."
        ]
        * 2
    )
    assert unchanged == log


@pytest.mark.parametrize("parlay", [False, True])
def test_a_line_is_not_given_in_a_market_that_has_none(
    bets: Bets, settings: Settings, capsys: pytest.CaptureFixture[str], parlay: bool
) -> None:
    values = two_legs(SUNDAY, SUNDAY) if parlay else {"market": "h2h", "point": None}
    write_log(settings.bets_file, [open_bet(**values)])
    log = settings.bets_file.read_bytes()

    code = bets("edit", "1", "--point", "3")

    assert code == 1
    assert capsys.readouterr().err.strip() == (
        f"error: bet #1 is {'a parlay' if parlay else 'a moneyline'}, which has no line of its own"
    )
    assert settings.bets_file.read_bytes() == log


def test_a_parlay_with_a_price_but_no_legs_says_how_it_can_get_one_again(
    bets: Bets, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    # As a file to import can have it.
    parlay = {"market": "parlay", "point": None, "event_id": None}
    write_log(settings.bets_file, [open_bet(**parlay, closing_odds=250, closing_seen=THURSDAY)])

    code = bets("edit", "1", "--book", "draftkings")

    assert code == 0
    assert capsys.readouterr().out.splitlines()[2] == (
        f"{CLEARED} It can get a closing price once each leg is matched to its game with "
        f"`sportstools bets leg 1`. {TWO_ON_ONE_GAME}"
    )


def test_a_cap_taken_out_leaves_its_boost(bets: Bets, settings: Settings) -> None:
    write_log(settings.bets_file, [settled_bet("won", odds=150, boost=50, boost_cap=5)])

    code = bets("edit", "1", "--clear", "boost-cap", "--reason", "it had none")

    assert code == 0
    (after,) = read_log(settings.bets_file)
    # $20 at +150 wins $30, and half as much again.
    assert (after.boost, after.boost_cap, after.profit) == (50, None, 45)


def test_a_bet_in_your_own_words_keeps_its_pick_as_typed_and_can_go_without_its_line(
    bets: Bets, settings: Settings
) -> None:
    write_log(settings.bets_file, [open_bet(event="Cowboys at Chiefs", event_id=None)])

    code = bets("edit", "1", "--pick", "Dallas", "--clear", "point")

    assert code == 0
    (after,) = read_log(settings.bets_file)
    assert (after.selection, after.point) == ("Dallas", None)


@pytest.mark.parametrize(
    "odd",
    [
        # Placed in play, as an imported bet or one whose game moved earlier can be.
        {"placed": SUNDAY.replace(hour=13, minute=5)},
        {"market": "h2h", "point": 0},
        {"kickoff": None},
    ],
    ids=["placed in play", "a moneyline with a line", "no kickoff"],
)
def test_what_a_bet_could_not_be_corrected_to_does_not_stop_it_being_corrected(
    bets: Bets, settings: Settings, odd: dict[str, Any]
) -> None:
    write_log(settings.bets_file, [settled_bet("won", **odd)])
    bets.at(SUNDAY + timedelta(days=1))
    placed = ("--placed", "2026-12-10T15:00") if "kickoff" in odd else ()

    code = bets("edit", "1", "--stake", "25", *placed, "--reason", "typed it wrong")

    assert code == 0
    assert read_log(settings.bets_file)[0].stake == 25


def test_an_imported_bet_s_pick_stays_as_typed_when_its_game_names_no_two_teams(
    bets: Bets, settings: Settings
) -> None:
    write_log(settings.bets_file, [open_bet(event="Cowboys vs Chiefs")])

    code = bets("edit", "1", "--pick", "Dallas Cowboys", "--point", "6.5")

    assert code == 0
    assert [(bet.selection, bet.point) for bet in read_log(settings.bets_file)] == [
        ("Dallas Cowboys", 6.5)
    ]


@pytest.mark.parametrize(
    "correction",
    [
        ("--boost", "33.33333333333"),
        ("--odds", "-110.00000000001"),
        ("--point", "-6.50000000001"),
        # The bet's own time, in the hour the clocks go back over, and with part of a second.
        ("--placed", "2026-11-01T01:30"),
        ("--placed", "2026-11-01T01:30:00.5"),
    ],
)
def test_what_the_log_writes_no_differently_is_no_change(
    bets: Bets,
    settings: Settings,
    capsys: pytest.CaptureFixture[str],
    correction: tuple[str, str],
) -> None:
    placed = datetime(2026, 11, 1, 1, 30, tzinfo=PENNSYLVANIA)
    write_log(settings.bets_file, [open_bet(placed=placed, boost=33.33333333)])
    log = settings.bets_file.read_bytes()

    code = bets("edit", "1", *correction)

    assert code == 0
    assert capsys.readouterr().out.startswith("Bet #1 reads that way already")
    assert settings.bets_file.read_bytes() == log
    assert not history_path(settings.bets_file).exists()


def test_a_settled_bet_moved_by_seconds_is_not_said_to_count_from_another_time(
    bets: Bets, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    undated = {"settled": None, "event_id": None, "kickoff": None}
    write_log(settings.bets_file, [settled_bet("lost", **undated)])
    bets.at(SUNDAY)

    code = bets("edit", "1", "--placed", "2026-12-10T16:00:30", "--reason", "to the second")

    assert code == 0
    assert capsys.readouterr().out.splitlines()[1:] == [
        "    Placed: Thu Dec 10, 4:00 PM EST (16:00:30), in place of Thu Dec 10, 4:00 PM EST.",
        kept_row(settings, "to the second"),
    ]


def test_a_note_of_more_than_one_line_is_said_on_one(
    bets: Bets, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    write_log(settings.bets_file, [open_bet(notes="First line\nsecond line")])

    code = bets("edit", "1", "--note", "First line\nand another")

    assert code == 0
    assert capsys.readouterr().out.splitlines()[1:] == [
        "    Note: First line / and another, in place of First line / second line.",
        kept_row(settings),
    ]
    assert read_log(settings.bets_file)[0].notes == "First line\nand another"


def test_an_amount_too_small_for_the_log_to_write_is_refused(
    two_bets: Bets, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    log = settings.bets_file.read_bytes()

    codes = [
        two_bets("edit", "1", "--stake", "0.004"),
        two_bets("add", *MONEYLINE, "--odds", "+180", "--stake", "0.004"),
    ]
    refusals = capsys.readouterr().err.splitlines()
    # A part of a cent is not in the log, so it is no change.
    same = two_bets("edit", "1", "--stake", "10.004")

    assert (codes, same) == ([1, 1], 0)
    assert refusals.count("  The stake is a number of dollars, more than 0.") == 2
    assert "reads that way already" in capsys.readouterr().out
    assert settings.bets_file.read_bytes() == log


def test_a_stake_corrected_past_the_bankroll_rules_says_so(
    two_bets: Bets, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    settings.bankroll_file.write_text(RULES, encoding="utf-8")

    over = two_bets("edit", "1", "--stake", "25")
    said = capsys.readouterr().out.splitlines()
    lowered = two_bets("edit", "1", "--stake", "20")

    assert (over, lowered) == (0, 0)
    assert said[2].startswith("This stake is over your bankroll rules: ")
    assert said[2].endswith("It is logged all the same, because the log holds every bet.")
    # A stake made smaller puts no more at risk, so nothing is said of it.
    assert "bankroll" not in capsys.readouterr().out


def test_a_correction_is_held_against_the_rules_without_the_stake_it_replaces(
    bets: Bets, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    settings.bankroll_file.write_text(
        "budget = 100\nmax_stake = 60\nloss_limit = 60\n", encoding="utf-8"
    )
    codes = [
        bets("add", *MONEYLINE, "--odds", "+180", "--stake", "50"),
        bets("add", *MONEYLINE, "--odds", "+150", "--stake", "30", "--bonus-bet"),
    ]
    capsys.readouterr()

    codes.append(bets("edit", "1", "--stake", "55"))
    within = capsys.readouterr().out
    codes.append(bets("edit", "2", "--no-bonus-bet"))

    assert codes == [0] * 4
    # Counted beside the 50 it replaces, 55 would be past the loss limit of 60.
    assert "bankroll" not in within
    # The same stake is now the owner's own money, past what the limit leaves.
    assert "This stake is over your bankroll rules: " in capsys.readouterr().out


@pytest.mark.parametrize(
    ("logged", "correction"),
    [
        (open_bet(stake=50), ("--note", "Made up")),
        (settled_bet("won", stake=5), ("--stake", "50", "--reason", "typed it wrong")),
    ],
    ids=["the stake it had", "a settled bet"],
)
def test_a_correction_that_puts_nothing_more_at_risk_is_not_held_against_the_rules(
    bets: Bets,
    settings: Settings,
    capsys: pytest.CaptureFixture[str],
    logged: Bet,
    correction: tuple[str, ...],
) -> None:
    settings.bankroll_file.write_text(
        "budget = 100\nmax_stake = 10\nloss_limit = 20\n", encoding="utf-8"
    )
    write_log(settings.bets_file, [logged])
    bets.at(SUNDAY + timedelta(days=1))

    code = bets("edit", "1", *correction)

    assert code == 0
    assert "bankroll" not in capsys.readouterr().out


def test_a_bet_corrected_is_not_added_again_by_importing_the_file_it_came_from(
    bets: Bets, settings: Settings, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source = tmp_path / "from-a-spreadsheet.csv"
    source.write_text(
        "Placed,Book,Event,Market,Selection,Point,Odds,Stake\n"
        "12/9/2026 8:15 PM,FanDuel,Made-up game,totals,Over,44.5,-108,15\n",
        encoding="utf-8",
    )
    codes = [bets("import", str(source)), bets("edit", "1", "--stake", "51")]
    capsys.readouterr()

    codes.append(bets("import", str(source)))

    assert codes == [0, 0, 0]
    assert capsys.readouterr().out.strip() == (
        f"Added 0 bets from {source} to {settings.bets_file}. Left out 1 bet already in the log."
    )
    assert [(bet.id, bet.stake) for bet in read_log(settings.bets_file)] == [(1, 51)]


@dataclass(frozen=True)
class Imported:
    """A bet imported in the owner's own words, by its market, side and line in the file, the
    commands then run on it, and the changes its history keeps."""

    side: str
    commands: tuple[tuple[str, ...], ...]
    kinds: tuple[str, ...]


# Matching a bet placed a while ago takes the day of its game.
TO_CHIEFS = ("link", "1", "--game", "chiefs", "--kickoff", "2026-12-13")
NAMED = ("player", "1", "Quinn Backer")
PASSING = ("--market", "player_pass_yds", "--pick", "over", "--point", "250.5")


@pytest.mark.parametrize(
    "case",
    [
        pytest.param(
            Imported("h2h,KC,", ((*TO_CHIEFS, "--pick", "kansas"),), ("matched",)), id="matched"
        ),
        pytest.param(Imported("player_pass_yds,Over,250.5", (NAMED,), ("named",)), id="named"),
        pytest.param(
            Imported(
                "player_pass_yds,Over,250.5",
                (NAMED, TO_CHIEFS, ("edit", "1", "--stake", "25")),
                ("named", "matched", "corrected"),
            ),
            id="named, matched and corrected",
        ),
        pytest.param(
            Imported(
                "player_pass_yds,Over,250.5",
                (
                    (*TO_CHIEFS, "--player", "Quinn Backer"),
                    ("remove", "1", "--reason", "logged twice", "--yes"),
                ),
                ("matched", "removed"),
            ),
            id="matched and removed",
        ),
    ],
)
def test_a_bet_matched_or_named_is_not_added_again_by_importing_the_file_it_came_from(
    bets: Bets, settings: Settings, capsys: pytest.CaptureFixture[str], case: Imported
) -> None:
    source = settings.bets_file.with_name("from-a-spreadsheet.csv")
    source.write_text(
        "Placed,Book,Event,Market,Selection,Point,Odds,Stake\n"
        f"12/9/2026 8:15 PM,FanDuel,Sunday's early game,{case.side},-108,15\n",
        encoding="utf-8",
    )
    codes = [bets("import", str(source)), *(bets(*command) for command in case.commands)]
    log = settings.bets_file.read_bytes()
    capsys.readouterr()

    codes.append(bets("import", str(source)))

    assert set(codes) == {0}
    assert capsys.readouterr().out.startswith(
        f"Added 0 bets from {source} to {settings.bets_file}. Left out 1 bet "
    )
    assert settings.bets_file.read_bytes() == log
    changes = read_history(settings.bets_file)
    assert tuple(change.change for change in changes) == case.kinds
    # Each says when the bet was changed, not when it was placed.
    assert {change.changed for change in changes} == {bets.now}


def test_a_settled_prop_given_its_missing_player_keeps_its_earlier_row_too(
    bets: Bets, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    source = settings.bets_file.with_name("from-a-spreadsheet.csv")
    source.write_text(
        "Placed,Book,Event,Market,Selection,Point,Odds,Stake\n"
        "12/9/2026 8:15 PM,FanDuel,Sunday's early game,player_pass_yds,Over,250.5,-108,15\n",
        encoding="utf-8",
    )
    codes = [bets("import", str(source)), bets("settle", "1", "won")]
    (before,) = read_log(settings.bets_file)
    capsys.readouterr()

    codes.append(bets(*NAMED))

    # Settled, it has no closing price to come, so nothing is said of one.
    assert capsys.readouterr().out.splitlines() == [
        (
            "Bet #1 is now on Quinn Backer: Quinn Backer Over 250.5 (player_pass_yds) -108 at "
            "FanDuel, $15.00"
        ),
        kept_row(settings),
    ]
    assert corrections(settings) == [("named", "", before)]
    codes.append(bets("import", str(source)))
    assert capsys.readouterr().out.startswith("Added 0 bets ")
    assert set(codes) == {0}


@pytest.mark.parametrize(
    "changes",
    [
        pytest.param(((*TO_CHIEFS, "--player", "Quinn Backer"),), id="matched"),
        pytest.param((NAMED,), id="named"),
        pytest.param((("player", "1", "Other Backer"), NAMED), id="another player"),
        pytest.param((NAMED, TO_CHIEFS), id="named, then matched"),
    ],
)
def test_a_match_or_a_player_that_cannot_be_written_leaves_the_log_and_its_history_as_they_were(
    bets: Bets,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    changes: tuple[tuple[str, ...], ...],
) -> None:
    *written, unwritten = changes
    codes = [bets("add", *OWN_WORDS, *PASSING), *(bets(*command) for command in written)]
    history = history_path(settings.bets_file)
    before = (settings.bets_file.read_bytes(), history.read_bytes() if written else None)
    capsys.readouterr()

    def fail(path: Path, bets: Sequence[Bet]) -> None:
        raise BetLogError(f"the bet log at {path} could not be written (PermissionError)")

    monkeypatch.setattr(commands, "write_log", fail)
    code = bets(*unwritten)

    assert (set(codes), code) == ({0}, 1)
    assert "could not be written (PermissionError)" in capsys.readouterr().err
    after = (settings.bets_file.read_bytes(), history.read_bytes() if history.exists() else None)
    assert after == before


def test_a_match_keeps_the_earlier_row_only_while_it_holds_the_log(
    bets: Bets,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    added = bets("add", *OWN_WORDS, *PASSING)
    log = settings.bets_file.read_bytes()
    capsys.readouterr()
    written: list[Path] = []
    monkeypatch.setattr(history, "write_file", lambda path, text, *, what: written.append(path))
    monkeypatch.setattr(lock, "LOCK_WAIT", 0.3)

    with held_elsewhere(settings.bets_file):
        code = bets(*TO_CHIEFS, "--player", "Quinn Backer")

    assert (added, code) == (0, 1)
    assert "the bet log is being changed elsewhere" in capsys.readouterr().err
    assert settings.bets_file.read_bytes() == log
    assert written == []


@pytest.mark.parametrize("command", [TO_CHIEFS, NAMED])
def test_a_bet_is_not_matched_or_named_when_its_earlier_row_cannot_be_kept(
    bets: Bets,
    settings: Settings,
    capsys: pytest.CaptureFixture[str],
    command: tuple[str, ...],
) -> None:
    added = bets("add", *OWN_WORDS, *PASSING)
    history = history_path(settings.bets_file)
    history.write_text("not a history\n", encoding="utf-8")
    log = settings.bets_file.read_bytes()
    capsys.readouterr()

    code = bets(*command, *(("--player", "Quinn Backer") if command == TO_CHIEFS else ()))

    assert (added, code) == (0, 1)
    assert f"error: the bet log's history at {history} has problems:" in capsys.readouterr().err
    assert settings.bets_file.read_bytes() == log
    assert history.read_text(encoding="utf-8") == "not a history\n"


def test_a_prop_given_another_player_loses_the_closing_price_read_for_the_first(
    bets: Bets, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    codes = [bets("add", *PROP)]
    bets.at(SUNDAY)
    codes.append(bets("close", "--props"))
    (before,) = read_log(settings.bets_file)
    capsys.readouterr()

    codes.append(bets("player", "1", "Other Backer"))

    assert set(codes) == {0}
    assert before.closing_odds is not None
    said = capsys.readouterr().out.splitlines()
    assert said[0].startswith("Bet #1 is now on Other Backer in place of Quinn Backer: ")
    assert said[1].startswith(
        f"{CLEARED} Run `sportstools bets close --props` within an hour of kickoff"
    )
    assert said[2:] == [kept_row(settings)]
    (after,) = read_log(settings.bets_file)
    assert (after.player, after.closing_odds, after.closing_seen) == ("Other Backer", None, None)
    assert corrections(settings) == [("corrected", "", before)]


def test_a_removed_bet_s_number_says_when_and_why_it_was_removed(
    two_bets: Bets,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    removed = two_bets("remove", "1", "--reason", "logged twice", "--yes")
    history = settings.bets_file.with_name("bets.history.csv")
    kept = history.read_bytes()
    capsys.readouterr()
    asked = answering(monkeypatch)

    codes = [
        two_bets("remove", "1", "--reason", "logged by mistake"),
        two_bets("settle", "1", "won"),
        two_bets("settle", "1", "won", "--reason", "picked the wrong result"),
        two_bets("player", "1", "Made-up Player"),
        two_bets("link", "1", "--game", "chiefs"),
    ]

    said = (
        'error: bet #1 was removed from the log on Thu Dec 10, 4:00 PM EST: "logged twice". '
        f"Its whole row is kept in {history}."
    )
    assert (removed, codes, asked) == (0, [1] * 5, [])
    assert capsys.readouterr().err.splitlines() == [said] * 5
    assert history.read_bytes() == kept
    assert [bet.id for bet in read_log(settings.bets_file)] == [2]


def test_a_number_not_in_the_log_is_refused_plainly_when_its_history_cannot_be_read(
    two_bets: Bets, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    settings.bets_file.with_name("bets.history.csv").write_text("not a history\n", encoding="utf-8")

    code = two_bets("settle", "9", "won")

    assert code == 1
    assert capsys.readouterr().err.strip() == "error: the log has no bet 9"


def test_closing_prices_are_not_read_until_a_game_is_about_to_kick_off(
    two_bets: Bets, capsys: pytest.CaptureFixture[str]
) -> None:
    assert two_bets("close") == 0

    assert capsys.readouterr().out.splitlines() == [
        (
            "No open bet that can get a closing price kicks off in the next 60 minutes, so no "
            "price was read."
        ),
        "The next is bet #1, Dallas Cowboys at Kansas City Chiefs, Sun Dec 13, 1:00 PM EST.",
    ]
    # Nothing was asked of the provider beyond the two free lookups that logged the bets.
    assert two_bets.odds_api.used == 0
    assert len(two_bets.odds_api.requests) == 2


def test_close_reads_the_closing_price_of_each_open_bet_at_its_own_book(
    two_bets: Bets, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    two_bets.at(SUNDAY)

    assert two_bets("close") == 0

    assert capsys.readouterr().out.splitlines() == [
        "Closing prices at Sun Dec 13, 12:30 PM EST",
        "#1 Dallas Cowboys moneyline +180 at FanDuel, $10.00",
        "    Dallas Cowboys at Kansas City Chiefs",
        (
            "    Closing price: +180, seen 30 min before kickoff. You took the same price, "
            "an edge of -3.8% at the closing fair chance."
        ),
        "#2 Kansas City Chiefs -6.5 -105 at DraftKings, $20.00",
        "    Dallas Cowboys at Kansas City Chiefs",
        (
            "    Closing line: -6.5 at -110, seen 30 min before kickoff. Your price pays "
            "2.3% more, an edge of -2.4% at the closing fair chance."
        ),
        "",
        (
            "Prices come from The Odds API, which reported 498 credits left this month at "
            "Sun Dec 13, 12:30 PM EST."
        ),
    ]
    # One call for the two markets the open bets are on, across the consensus books.
    request = two_bets.odds_api.requests[-1]
    assert request.startswith(f"{ODDS_PATH}?markets=h2h%2Cspreads&")
    assert f"bookmakers={'%2C'.join(sorted(CONSENSUS_BOOKS))}" in request
    assert two_bets.odds_api.used == 2
    moneyline, spread = read_log(settings.bets_file)
    assert (moneyline.closing_odds, moneyline.closing_point) == (180, None)
    assert (spread.closing_odds, spread.closing_point, spread.closing_fair) == (-110, -6.5, 0.5)
    assert moneyline.closing_seen == spread.closing_seen == SUNDAY


def test_close_says_which_bets_it_found_no_price_for(
    bets: Bets, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    # The fake provider has no prices for the second game, and no totals at all.
    total = ("--market", "totals", "--pick", "under", "--point", "44.5", "--odds", "-110")
    assert bets("add", "--book", "fanduel", "--game", "lions", *total, "--stake", "10") == 0
    capsys.readouterr()
    bets.at(SUNDAY)

    assert bets("close", "--within", "45") == 0

    out = capsys.readouterr().out
    assert out.splitlines()[1:3] == [
        "#1 Under 44.5 -110 at FanDuel, $10.00",
        "    No closing price: your book shows no price for this market now.",
    ]
    assert read_log(settings.bets_file)[0].closing_odds is None


def test_a_later_look_at_two_prices_leaves_the_close_read_before(
    two_bets: Bets, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    two_bets.at(SUNDAY)
    assert two_bets("close") == 0
    first = read_log(settings.bets_file)
    games = odds_json()
    for book in games[0]["bookmakers"]:
        for market in book["markets"]:
            market["outcomes"] += [
                {**side, "price": side["price"] + 0.5} for side in market["outcomes"]
            ]
    two_bets.odds_api.routes[ODDS_PATH] = games
    two_bets.at(SUNDAY.replace(minute=50))
    capsys.readouterr()

    assert two_bets("close") == 0

    assert capsys.readouterr().out.splitlines()[1:5] == [
        "#1 Dallas Cowboys moneyline +180 at FanDuel, $10.00",
        (
            "    No closing price: your book shows this side at two prices now, and nothing says "
            "which is right."
        ),
        "#2 Kansas City Chiefs -6.5 -105 at DraftKings, $20.00",
        (
            "    No closing price: your book shows this side at two prices now, and nothing says "
            "which is right."
        ),
    ]
    assert first[0].closing_odds == 180
    assert read_log(settings.bets_file) == first


def test_close_wants_a_window_and_a_settled_bet_is_left_alone(
    two_bets: Bets, capsys: pytest.CaptureFixture[str]
) -> None:
    two_bets.at(SUNDAY)
    assert two_bets("settle", "1", "void") == 0
    assert two_bets("settle", "2", "void") == 0
    capsys.readouterr()

    assert two_bets("close", "--within", "0") == 1
    assert capsys.readouterr().err.strip() == "error: --within is a number of minutes above zero"
    assert two_bets("close") == 0
    assert capsys.readouterr().out.strip() == (
        "No open bet that can get a closing price kicks off in the next 60 minutes, so no price "
        "was read."
    )
    assert two_bets.odds_api.used == 0


def test_a_failure_at_the_odds_provider_is_reported_and_the_log_is_kept(
    two_bets: Bets, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    before = settings.bets_file.read_text(encoding="utf-8")
    two_bets.at(SUNDAY)
    del two_bets.odds_api.routes[ODDS_PATH]

    assert two_bets("close") == 1
    assert capsys.readouterr().err.startswith("error: ")
    assert settings.bets_file.read_text(encoding="utf-8") == before


def test_the_report_and_the_summary_cover_the_whole_log(
    two_bets: Bets, capsys: pytest.CaptureFixture[str]
) -> None:
    two_bets.at(SUNDAY)
    assert two_bets("close") == 0
    two_bets.at(SUNDAY.replace(hour=16, minute=20))
    assert two_bets("settle", "1", "won") == 0
    assert two_bets("settle", "2", "lost") == 0
    capsys.readouterr()

    assert two_bets("report") == 0
    report = capsys.readouterr().out
    assert two_bets("summary") == 0
    summary = capsys.readouterr().out
    assert two_bets("summary", "--year", "2025") == 0
    last_year = capsys.readouterr().out

    assert report.splitlines()[:13] == [
        "Bet log at Sun Dec 13, 4:20 PM EST: 2 bets, 2 settled and 0 open",
        "",
        "Results",
        "  Record: 1 won, 1 lost",
        "  Staked: $30.00 of your own money. Returned: $28.00.",
        "  Overall: profit -$2.00, a return of -6.7%",
        "  FanDuel: 1 bet, $10.00 staked, profit +$18.00, a return of +180.0%",
        "  DraftKings: 1 bet, $20.00 staked, profit -$20.00, a return of -100.0%",
        "",
        "Closing-line value",
        "  2 bets with a closing price, seen 30 min before kickoff on average.",
        "  Ahead of the close: 1. Level: 1. Behind: 0.",
        (
            "  Where the line did not move (2 bets), your price paid +1.1% against the "
            "closing price on average."
        ),
    ]
    assert report.splitlines()[-1] == HELPLINE
    assert summary.splitlines()[:8] == [
        "Betting record for 2026: bets settled from Jan 1 to Dec 31, Eastern time",
        "The year is not over, so these totals are not final.",
        "",
        "All bets: 2 settled",
        "  Winning bets: 1, winnings of $18.00",
        "  Losing bets: 1, losses of $20.00",
        "  Bets that broke even: 0",
        "  Net: -$2.00",
    ]
    assert "not a tax calculation" in summary
    assert "The log has no bet that settled in 2025." in last_year


def test_the_report_says_what_the_bonus_bets_returned_and_were_worth_at_the_close(
    bets: Bets, capsys: pytest.CaptureFixture[str]
) -> None:
    looked_up = bets("add", *MONEYLINE, "--odds", "+180", "--stake", "10", "--bonus-bet")
    own_words = bets(
        "add",
        *("--book", "fanduel", "--event", "A made-up game", "--market", "h2h"),
        *("--pick", "Made-up Team", "--odds", "+250", "--stake", "5", "--bonus-bet"),
    )
    capsys.readouterr()
    bets.at(SUNDAY)
    closed = bets("close")
    read = capsys.readouterr().out.splitlines()
    bets.at(SUNDAY.replace(hour=16, minute=20))
    won = bets("settle", "1", "won")
    lost = bets("settle", "2", "lost")
    capsys.readouterr()
    listed = bets("list")
    listing = capsys.readouterr().out.splitlines()
    reported = bets("report")
    report = capsys.readouterr().out

    assert (looked_up, own_words, closed, won, lost, listed, reported) == (0,) * 7
    # The bet's own line gives its worth too, where a cash bet's gives its edge.
    line = (
        "    Closing price: +180, seen 30 min before kickoff. You took the same price. The "
        "bonus bet was worth 62% of face value at the closing fair chance."
    )
    assert line in read
    assert line in listing
    sections = report.split("\n\n")
    # The cash edge at the close misstates a bonus bet, so it is left out, and with no cash
    # bet at the closing fair chance there is no edge to give.
    assert sections[2].splitlines()[-1] == (
        "  No average edge at the closing fair chance: every bet with one is a bonus bet "
        "(1 bet), and a bonus bet's stake is not your money."
    )
    assert sections[3].splitlines() == [
        "Bonus bets",
        "  2 bonus bets, $15.00 face value: 1 won, 1 lost.",
        "  Returned: $18.00 in cash, 120% ± 134% of face value (2 bets).",
        # +180 at FanDuel had an edge of -3.8% at the close, a fair chance of 34%: a $10
        # bonus bet was worth 34% of the $18 a win pays.
        "  Worth at the closing fair chance: 62% of face value (1 bet).",
        "  No worth at the close for 1 bet: 1 logged without what a closing price takes.",
        (
            "  A bonus bet is valued at the close from its closing price, which takes a "
            "moneyline, a spread, a total, an alternate line or a player prop matched to its "
            "game, with --game or `sportstools bets link`, or a parlay whose legs are matched "
            "with `sportstools bets leg`."
        ),
        (
            "  The promotions count a bonus bet at 70% of face value unless a promotion sets "
            "its own, and these figures do not change that."
        ),
    ]


def test_a_csv_file_is_imported_once(
    two_bets: Bets, settings: Settings, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source = tmp_path / "from-a-spreadsheet.csv"
    source.write_text(
        "Placed,Book,Event,Market,Selection,Point,Odds,Stake\n"
        "12/9/2026 8:15 PM,FanDuel,Made-up game,totals,Over,44.5,-108,15\n"
        "12/9/2026,draftkings,Made-up game,h2h,Home Team,,+150,5\n",
        encoding="utf-8",
    )

    assert two_bets("import", str(source)) == 0
    first = capsys.readouterr().out.strip()
    assert two_bets("import", str(source)) == 0
    second = capsys.readouterr().out.strip()

    assert first == f"Added 2 bets from {source} to {settings.bets_file}."
    assert second == (
        f"Added 0 bets from {source} to {settings.bets_file}. Left out 2 bets already in the log."
    )
    log = read_log(settings.bets_file)
    assert [bet.id for bet in log] == [1, 2, 3, 4]
    assert log[2].placed == datetime(2026, 12, 9, 20, 15, tzinfo=PENNSYLVANIA)


def test_an_import_with_a_mistake_names_the_line_and_adds_nothing(
    bets: Bets, settings: Settings, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source = tmp_path / "wrong.csv"
    source.write_text(
        "placed,book,event,market,selection,odds,stake\n"
        "2026-12-09,fanduel,Made-up game,h2h,Home Team,+150,5\n"
        "2026-12-09,another book,Made-up game,h2h,Home Team,+150,5\n",
        encoding="utf-8",
    )

    assert bets("import", str(source)) == 1
    error = capsys.readouterr().err
    assert "line 3" in error
    assert "book" in error
    assert bets("import", str(tmp_path / "absent.csv")) == 1
    assert "could not be read" in capsys.readouterr().err
    assert not settings.bets_file.exists()


def test_an_import_with_odds_past_the_limit_names_the_line_and_adds_nothing(
    bets: Bets, settings: Settings, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source = tmp_path / "slip.csv"
    source.write_text(
        "placed,book,event,market,selection,odds,stake\n"
        "2026-12-09,fanduel,Made-up game,h2h,Home Team,+150,5\n"
        "2026-12-09,fanduel,Made-up game,h2h,Away Team,-1100000,5\n",
        encoding="utf-8",
    )

    code = bets("import", str(source))
    error = capsys.readouterr().err.strip()

    assert code == 1
    assert error == (
        f"error: {source} has problems:\n"
        "  line 3: odds: odds of -1,100,000 are past the limit of -100,000 or +100,000, so "
        "they are taken to be a typo"
    )
    assert not settings.bets_file.exists()


def test_the_log_can_be_another_file(
    bets: Bets, settings: Settings, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    other = tmp_path / "elsewhere" / "log.csv"
    other.parent.mkdir()

    assert bets("add", *MONEYLINE, "--odds", "+180", "--stake", "10", "--file", str(other)) == 0
    assert bets("list", "--file", str(other)) == 0

    assert "#1 open: Dallas Cowboys moneyline +180" in capsys.readouterr().out
    assert not settings.bets_file.exists()


def test_without_a_key_the_commands_that_read_no_prices_still_work(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(cli, "current_time", lambda: THURSDAY)
    settings = Settings(
        None,
        tmp_path / "cache",
        None,
        bets_file=tmp_path / "bets.csv",
        bankroll_file=tmp_path / "bankroll.toml",
    )
    in_words = ("--book", "fanduel", "--event", "A made-up game", "--market", "h2h")

    assert (
        main(
            ["bets", "add", *in_words, "--pick", "Home", "--odds", "-120", "--stake", "12"],
            settings=settings,
        )
        == 0
    )
    assert main(["bets", "report"], settings=settings) == 0
    assert "1 bet, 0 settled and 1 open" in capsys.readouterr().out

    # Looking a game up needs the key, and says so.
    assert (
        main(["bets", "add", *MONEYLINE, "--odds", "+180", "--stake", "10"], settings=settings) == 1
    )
    assert "ODDS_API_KEY" in capsys.readouterr().err


# Matching a bet logged in the owner's own words, and a parlay's legs, to their games.

OWN_WORDS = (
    *("--book", "fanduel", "--event", "Sunday's early game", "--kickoff", "2026-12-13T13:00"),
    *("--odds", "-110", "--stake", "10"),
)
PARLAY = (
    *("--book", "fanduel", "--event", "Two-leg parlay", "--market", "parlay"),
    *("--pick", "Chiefs and Lions", "--odds", "+264", "--stake", "5"),
)


def test_a_bet_in_your_own_words_is_linked_to_its_game_later(
    bets: Bets, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    assert bets("add", *OWN_WORDS, "--market", "spreads", "--pick", "KC", "--point", "-6.5") == 0
    assert capsys.readouterr().out.splitlines()[-1] == (
        "It will not get a closing price until it is matched to its game: "
        "`sportstools bets link 1 --game TEAM`."
    )
    (before,) = read_log(settings.bets_file)

    assert bets("link", "1", "--game", "chiefs", "--point", "-7") == 1
    assert capsys.readouterr().err.strip() == "error: bet #1 has its line already: -6.5"
    assert bets("link", "1", "--game", "chiefs") == 1
    assert capsys.readouterr().err.strip() == (
        "error: KC does not pick one side of Dallas Cowboys at Kansas City Chiefs. Name one "
        "of the teams with --pick."
    )
    # Refused, the bet is as it was, so its history has nothing to keep.
    assert not history_path(settings.bets_file).exists()
    assert bets("link", "1", "--game", "chiefs", "--pick", "kansas") == 0

    assert capsys.readouterr().out.splitlines() == [
        "Matched bet #1 to its game: Kansas City Chiefs -6.5 -110 at FanDuel, $10.00",
        "    Dallas Cowboys at Kansas City Chiefs, Sun Dec 13, 1:00 PM EST",
        "Run `sportstools bets close` within an hour of kickoff to read its closing price.",
        kept_row(settings),
    ]
    (linked,) = read_log(settings.bets_file)
    assert (linked.event_id, linked.event, linked.selection) == (
        EVENT_ID,
        "Dallas Cowboys at Kansas City Chiefs",
        "Kansas City Chiefs",
    )
    assert corrections(settings) == [("matched", "", before)]
    assert bets("link", "1", "--game", "chiefs") == 1
    assert capsys.readouterr().err.strip() == (
        "error: bet #1 is matched to its game already: Dallas Cowboys at Kansas City Chiefs"
    )
    # Matching is free: only the list of games was read.
    assert bets.odds_api.used == 0


def test_a_link_can_add_the_line_and_the_player_a_prop_needs(
    bets: Bets, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    prop = ("--market", "player_pass_yds", "--pick", "over")
    assert bets("add", *OWN_WORDS, *prop) == 0
    assert capsys.readouterr().out.splitlines()[-1] == (
        "It will not get a closing price until it is matched to its game: "
        "`sportstools bets link 1 --game TEAM --player NAME`."
    )

    assert bets("link", "1", "--game", "chiefs", "--player", "Quinn Backer") == 1
    assert "needs its line" in capsys.readouterr().err
    code = bets("link", "1", "--game", "chiefs", "--player", "Quinn Backer", "--point", "250.5")

    assert code == 0
    assert (
        capsys.readouterr()
        .out.splitlines()[-2]
        .startswith("Run `sportstools bets close --props` within an hour of kickoff")
    )
    (linked,) = read_log(settings.bets_file)
    assert (linked.player, linked.point, linked.selection) == ("Quinn Backer", 250.5, "over")
    assert bets("settle", "1", "void") == 0
    assert bets("add", *OWN_WORDS, *prop, "--player", "Quinn Backer", "--point", "250.5") == 0
    capsys.readouterr()
    assert bets("link", "2", "--game", "chiefs", "--player", "Another Name") == 1
    assert capsys.readouterr().err.strip() == (
        "error: bet #2 names its player already: Quinn Backer"
    )


def test_a_settled_bet_or_a_parlay_is_not_linked(
    bets: Bets, capsys: pytest.CaptureFixture[str]
) -> None:
    assert bets("add", *OWN_WORDS, "--market", "h2h", "--pick", "Chiefs") == 0
    assert bets("add", *PARLAY) == 0
    assert bets("settle", "1", "won") == 0
    capsys.readouterr()

    assert bets("link", "1", "--game", "chiefs") == 1
    assert bets("link", "2", "--game", "chiefs") == 1
    errors = capsys.readouterr().err.splitlines()

    assert errors[1] == (
        "error: bet #2 is a parlay. Match each of its legs to its game with "
        "`sportstools bets leg 2`."
    )
    assert bets("leg", "1", "--game", "chiefs", "--market", "h2h", "--pick", "chiefs") == 1
    assert "bet #1" in capsys.readouterr().err


# A moneyline in the owner's own words, and a two-leg parlay, each waiting to be matched.
LINKABLE = (
    *("--book", "fanduel", "--event", "Sunday's early game", "--market", "h2h"),
    *("--pick", "chiefs", "--odds", "-110", "--stake", "10"),
)
TWO_LEGS = (*PARLAY, "--legs", "2")
CHIEFS_LEG = ("--game", "chiefs", "--market", "h2h", "--pick", "chiefs")
# Half an hour into the Chiefs' game, which kicks off on Sunday at 1:00 PM.
LIVE = ("--placed", "2026-12-13T13:30")
SUNDAY_EVENING = SUNDAY.replace(hour=16, minute=20)
# Four hours before Thursday's moment: a while ago, but before any game.
EARLY = ("--placed", "2026-12-10T12:00")
STAYS = "the bet stays in your own words, without a closing price"
UNMATCHED = "the leg goes unmatched, and the parlay gets no closing price"


@dataclass(frozen=True)
class Unmatched:
    """A bet logged at `now`, and the `bets link` or `bets leg` that no listed game fits,
    with what it says."""

    logged: tuple[str, ...]
    now: datetime
    matching: tuple[str, ...]
    error: str


@pytest.mark.parametrize(
    "case",
    [
        pytest.param(
            Unmatched(
                LINKABLE,
                THURSDAY,
                ("link", "1", "--game", "eagles"),
                f"no listed game has a team called eagles. Check the name, or {STAYS}.",
            ),
            id="link: no such team",
        ),
        pytest.param(
            Unmatched(
                (*LINKABLE, "--kickoff", "2026-12-13T13:00"),
                THURSDAY,
                ("link", "1", "--game", "chiefs", "--kickoff", "2026-12-20"),
                "no listed game with a team called chiefs kicks off on 2026-12-20. A game that "
                f"has ended is no longer listed: {STAYS}.",
            ),
            id="link: no game that day",
        ),
        pytest.param(
            Unmatched(
                (*LINKABLE, *LIVE),
                SUNDAY_EVENING,
                ("link", "1", "--game", "chiefs"),
                "Dallas Cowboys at Kansas City Chiefs had kicked off when the bet was placed, so "
                "it is not matched to a game. It stays in your own words, without a closing "
                "price. If it was placed before kickoff, correct its time with "
                "`sportstools bets edit` and link it again.",
            ),
            id="link: placed after kickoff",
        ),
        pytest.param(
            Unmatched(
                (*LINKABLE, *EARLY),
                THURSDAY,
                ("link", "1", "--game", "chiefs"),
                "the bet was placed a while ago, and a game that has ended is no longer listed. "
                "If it is on Dallas Cowboys at Kansas City Chiefs, add --kickoff 2026-12-13 to "
                "confirm it. If not, it stays in your own words, without a closing price.",
            ),
            id="link: placed a while ago",
        ),
        pytest.param(
            Unmatched(
                TWO_LEGS,
                THURSDAY,
                ("leg", "1", "--game", "eagles", "--market", "h2h", "--pick", "eagles"),
                "no listed game has a team called eagles. Check the name and --sport, or "
                f"{UNMATCHED}.",
            ),
            id="leg: no such team",
        ),
        pytest.param(
            Unmatched(
                (*TWO_LEGS, *LIVE),
                SUNDAY_EVENING,
                ("leg", "1", *CHIEFS_LEG),
                "Dallas Cowboys at Kansas City Chiefs had kicked off when the bet was placed, so "
                "it is not matched to a game. The leg goes unmatched, and the parlay gets no "
                "closing price. If the parlay was placed before kickoff, correct its time with "
                "`sportstools bets edit` and match the leg again.",
            ),
            id="leg: placed after kickoff",
        ),
        pytest.param(
            Unmatched(
                (*TWO_LEGS, *EARLY),
                THURSDAY,
                ("leg", "1", *CHIEFS_LEG),
                "the bet was placed a while ago, and a game that has ended is no longer listed. "
                "If it is on Dallas Cowboys at Kansas City Chiefs, add --kickoff 2026-12-13 to "
                f"confirm it. If not, {UNMATCHED}.",
            ),
            id="leg: placed a while ago",
        ),
    ],
)
def test_a_bet_in_the_log_no_game_fits_is_told_what_becomes_of_it(
    bets: Bets, settings: Settings, capsys: pytest.CaptureFixture[str], case: Unmatched
) -> None:
    bets.at(case.now)
    assert bets("add", *case.logged) == 0
    before = read_log(settings.bets_file)
    capsys.readouterr()

    assert bets(*case.matching) == 1

    # It points to no option of `bets add` that the command doesn't take, such as --event.
    assert capsys.readouterr().err.strip() == f"error: {case.error}"
    assert read_log(settings.bets_file) == before


@pytest.mark.parametrize(
    ("logged", "matching"),
    [(LINKABLE, ("link", "1")), (TWO_LEGS, ("leg", "1", "--market", "h2h", "--pick", "chiefs"))],
)
def test_the_day_a_refusal_gives_matches_a_bet_placed_a_while_ago(
    bets: Bets, settings: Settings, logged: tuple[str, ...], matching: tuple[str, ...]
) -> None:
    assert bets("add", *logged, *EARLY) == 0
    assert bets(*matching, "--game", "chiefs") == 1

    assert bets(*matching, "--game", "chiefs", "--kickoff", "2026-12-13") == 0

    (bet,) = read_log(settings.bets_file)
    assert EVENT_ID in (bet.event_id, *(leg.event_id for leg in bet.legs))


def test_a_parlay_is_given_no_player_of_its_own(
    bets: Bets, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    refused = (
        "error: the bet cannot be saved:\n"
        "  A parlay has no player of its own: each leg names its player as it is matched."
    )

    with_player = bets("add", *TWO_LEGS, "--player", "Made-up Passer")
    said_to_add = capsys.readouterr().err.strip()
    without = bets("add", *TWO_LEGS)
    capsys.readouterr()
    named = bets("player", "1", "Made-up Passer")
    said_to_name = capsys.readouterr().err.strip()

    assert (with_player, without, named) == (1, 0, 1)
    assert (said_to_add, said_to_name) == (refused, refused)
    assert [bet.player for bet in read_log(settings.bets_file)] == [None]


def test_a_parlay_s_legs_are_matched_one_at_a_time(
    bets: Bets, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    chiefs = ("--game", "chiefs", "--market", "h2h", "--pick", "chiefs")
    lions = ("--game", "lions", "--market", "h2h", "--pick", "lions")
    assert bets("add", *PARLAY) == 0
    assert capsys.readouterr().out.splitlines()[-1] == (
        "It can get a closing price once each leg is matched to its game with "
        f"`sportstools bets leg 1`. {TWO_ON_ONE_GAME}"
    )

    assert bets("leg", "1", *chiefs) == 1
    assert capsys.readouterr().err.strip() == (
        "error: say how many legs bet #1 has with --legs, so it is known when all are in"
    )
    assert bets("leg", "1", *chiefs, "--legs", "2") == 0
    assert capsys.readouterr().out.splitlines() == [
        "Matched leg 1 of 2 of bet #1: Kansas City Chiefs moneyline",
        "    Dallas Cowboys at Kansas City Chiefs, Sun Dec 13, 1:00 PM EST",
        (
            "Run `sportstools bets close` within an hour of each leg's kickoff to read its "
            "closing price. 1 more leg to match before the parlay can get one. A parlay with two "
            "legs on one game gets none, but its legs still say which games it counts on."
        ),
    ]
    assert bets("leg", "1", *lions, "--legs", "3") == 1
    assert capsys.readouterr().err.strip() == "error: bet #1 was logged with 2 legs"
    assert bets("leg", "1", *lions) == 0
    assert bets("leg", "1", *lions) == 1
    assert capsys.readouterr().err.strip() == "error: all 2 legs of bet #1 are matched already"

    (parlay,) = read_log(settings.bets_file)
    assert parlay.leg_count == 2
    assert [(leg.event_id, leg.selection) for leg in parlay.legs] == [
        (EVENT_ID, "Kansas City Chiefs"),
        (OTHER_EVENT_ID, "Detroit Lions"),
    ]
    # A leg only adds to the parlay: an import still knows it by its own words.
    assert not history_path(settings.bets_file).exists()
    assert bets("list") == 0
    assert capsys.readouterr().out.splitlines()[2:5] == [
        (
            "    Leg 1: Kansas City Chiefs moneyline, Dallas Cowboys at Kansas City Chiefs, "
            "Sun Dec 13, 1:00 PM EST"
        ),
        (
            "    Leg 2: Detroit Lions moneyline, Green Bay Packers at Detroit Lions, "
            "Sun Dec 13, 1:00 PM EST"
        ),
        (
            "    Closing prices read for 0 of its 2 legs. Each is read within an hour of its "
            "own game's kickoff."
        ),
    ]


def test_a_parlay_logged_with_its_count_reads_each_leg_s_close(
    bets: Bets, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    assert bets("add", *PARLAY, "--legs", "2") == 0
    assert bets("leg", "1", "--game", "chiefs", "--market", "h2h", "--pick", "chiefs") == 0
    assert bets("leg", "1", "--game", "lions", "--market", "h2h", "--pick", "lions") == 0
    capsys.readouterr()
    bets.at(SUNDAY)

    assert bets("close") == 0

    # The fake provider has no prices on the second game yet.
    assert capsys.readouterr().out.splitlines()[1:7] == [
        "#1 leg 1 of 2: Kansas City Chiefs moneyline at FanDuel",
        "    Dallas Cowboys at Kansas City Chiefs",
        "    Closing price: -208, seen 30 min before kickoff",
        (
            "    The parlay: Closing prices read for 1 of its 2 legs. Each is read within an "
            "hour of its own game's kickoff."
        ),
        "#1 leg 2 of 2: Detroit Lions moneyline at FanDuel",
        "    No closing price: your book shows no price for this market now.",
    ]
    (parlay,) = read_log(settings.bets_file)
    assert parlay.legs[0].closing_odds == -208
    assert parlay.legs[1].closing_odds is None
    assert bets.odds_api.used == 1
    # Once the second game has started, its close can no longer be read.
    bets.at(SUNDAY.replace(hour=13, minute=5))
    assert bets("list") == 0
    assert capsys.readouterr().out.splitlines()[-1] == (
        "    Leg 2 has no closing price and its game has started, so the parlay gets none."
    )


def test_a_prop_s_close_is_read_only_when_asked_and_its_cost_is_said_first(
    bets: Bets, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    prop = ("--market", "player_pass_yds", "--player", "Quinn Backer", "--pick", "over")
    assert (
        bets(
            "add",
            "--book",
            "fanduel",
            "--game",
            "chiefs",
            *prop,
            "--point",
            "250.5",
            "--odds",
            "-115",
            "--stake",
            "5",
        )
        == 0
    )
    assert capsys.readouterr().out.splitlines()[-1] == (
        "Run `sportstools bets close --props` within an hour of kickoff to read its closing "
        "price. A prop is read one game at a time, at up to a credit for each prop market on "
        "the game."
    )
    bets.at(SUNDAY)

    assert bets("close") == 0
    assert capsys.readouterr().out.strip() == (
        "Not read: 1 player prop on 1 game. Props are read one game at a time, and these could "
        "cost up to 1 credit. Run `sportstools bets close --props` to read them."
    )
    assert bets.odds_api.used == 0

    assert bets("close", "--props") == 0
    assert capsys.readouterr().out.splitlines()[1:5] == [
        "#1 Quinn Backer over 250.5 (player_pass_yds) -115 at FanDuel, $5.00",
        "    Dallas Cowboys at Kansas City Chiefs",
        (
            "    Closing line: 251.5 at -115, seen 30 min before kickoff. Your line is 1 point "
            "better than the close."
        ),
        "",
    ]
    assert bets.odds_api.requests[-1].startswith(f"{EVENT_ODDS_PATH}?markets=player_pass_yds&")
    assert bets.odds_api.used == 1
    assert bets("close", "--props", "--refresh") == 0
    assert capsys.readouterr().out.splitlines()[-3] == (
        "Reading the props on 1 game could cost up to 1 credit. --refresh reads every game again."
    )
    (closed,) = read_log(settings.bets_file)
    assert (closed.closing_odds, closed.closing_point) == (-115, 251.5)


def test_a_same_game_parlay_or_a_leg_already_kicked_off_is_told_it_gets_no_close(
    bets: Bets, capsys: pytest.CaptureFixture[str]
) -> None:
    assert bets("add", *PARLAY, "--legs", "2") == 0
    assert bets("add", *PARLAY, "--legs", "2") == 0
    assert bets("leg", "1", "--game", "chiefs", "--market", "h2h", "--pick", "chiefs") == 0
    capsys.readouterr()

    total = ("--market", "totals", "--pick", "over", "--point", "44.5")
    assert bets("leg", "1", "--game", "chiefs", *total) == 0
    assert capsys.readouterr().out.splitlines()[-1] == (
        "Two of its legs are on one game. A book prices a same-game parlay as a whole, so "
        "the closes of its legs do not make its closing price."
    )
    bets.at(SUNDAY.replace(hour=13, minute=30))
    leg = ("--game", "lions", "--kickoff", "2026-12-13", "--market", "h2h", "--pick", "lions")
    assert bets("leg", "2", *leg) == 0
    assert capsys.readouterr().out.splitlines()[-1] == (
        "Leg 1 has no closing price and its game has started, so the parlay gets none. 1 of its "
        "2 legs is still to be matched to a game. Add the rest with "
        "`sportstools bets leg` so exposure and your stake limits count all its games."
    )


# A made-up game in the NBA on the evening of the fake NFL games.
NBA = "basketball_nba"
NBA_EVENT_ID = "ffeeddccbbaa99887766554433221100"
NBA_GAME = event_json(
    NBA_EVENT_ID,
    sport_key=NBA,
    sport_title="NBA",
    commence_time="2026-12-14T00:00:00Z",
    home_team="Boston Celtics",
    away_team="New York Knicks",
)
# The two fake NFL games, as the season's schedule has them.
NFL_GAMES = [
    Game(2026, 15, home, away, kickoff=SUNDAY.replace(hour=13, minute=0))
    for home, away in (("KC", "DAL"), ("DET", "GB"))
]


def test_every_leg_of_a_typed_sgp_plus_is_matched(
    bets: Bets, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    assert bets("add", *PARLAY, "--legs", "3") == 0
    assert bets("leg", "1", *CHIEFS_LEG) == 0
    capsys.readouterr()

    total = ("--market", "totals", "--pick", "over", "--point", "44.5")
    assert bets("leg", "1", "--game", "chiefs", *total) == 0
    why = (
        "Two of its legs are on one game. A book prices a same-game parlay as a whole, so "
        "the closes of its legs do not make its closing price."
    )
    left = (
        "1 of its 3 legs is still to be matched to a game. Add the rest with `sportstools bets "
        "leg` so exposure and your stake limits count all its games."
    )
    assert capsys.readouterr().out.splitlines()[-1] == f"{why} {left}"
    assert bets("list") == 0
    assert capsys.readouterr().out.splitlines()[-1] == f"    {why} {left}"

    assert bets("leg", "1", "--game", "lions", "--market", "h2h", "--pick", "lions") == 0
    assert capsys.readouterr().out.splitlines()[-1] == why
    (sgp_plus,) = read_log(settings.bets_file)
    assert [leg.event_id for leg in sgp_plus.legs] == [EVENT_ID, EVENT_ID, OTHER_EVENT_ID]
    assert games_spanned(sgp_plus, NFL_GAMES) == tuple(NFL_GAMES)
    # No closing price is read for any of its legs, which would cost credits for nothing.
    assert targets(sgp_plus) == []
    bets.at(SUNDAY)
    assert bets("close") == 0
    assert bets.odds_api.used == 0


CHIEFS_MONEYLINE = ("--market", "h2h", "--pick", "chiefs")
CHIEFS_SPREAD = ("--market", "spreads", "--pick", "chiefs", "--point", "-6.5")
PASSER = ("--market", "player_pass_yds", "--player", "Quinn Backer", "--pick", "over")
PROP_ON = ("--market", "player_pass_yds", "--pick", "over", "--point", "250.5", "--player")


@pytest.mark.parametrize(
    ("first", "again", "said"),
    [
        (CHIEFS_MONEYLINE, CHIEFS_MONEYLINE, "Kansas City Chiefs moneyline"),
        # The whole name picks the same side.
        (
            CHIEFS_MONEYLINE,
            ("--market", "h2h", "--pick", "Kansas City Chiefs"),
            "Kansas City Chiefs moneyline",
        ),
        # A line moves between the main market and the alternate one.
        (
            CHIEFS_SPREAD,
            ("--market", "alternate_spreads", "--pick", "chiefs", "--point", "-6.5"),
            "Kansas City Chiefs -6.5",
        ),
        # A prop keeps the side and the player as they were typed.
        (
            (*PASSER, "--point", "250.5"),
            (
                *("--market", "player_pass_yds", "--player", "QUINN BACKER"),
                *("--pick", "Over", "--point", "250.5"),
            ),
            "Quinn Backer over 250.5 (player_pass_yds)",
        ),
        (
            (*PROP_ON, "D.J. Sample-Smith Jr."),
            (*PROP_ON, "dj sámple smith, JR"),
            "D.J. Sample-Smith Jr. over 250.5 (player_pass_yds)",
        ),
    ],
    ids=["the same words", "the whole name", "the alternate market", "another case", "stops"],
)
def test_a_leg_the_parlay_has_already_is_refused(
    bets: Bets,
    capsys: pytest.CaptureFixture[str],
    first: tuple[str, ...],
    again: tuple[str, ...],
    said: str,
) -> None:
    assert bets("add", *PARLAY, "--legs", "3") == 0
    assert bets("leg", "1", "--game", "lions", "--market", "h2h", "--pick", "lions") == 0
    assert bets("leg", "1", "--game", "chiefs", *first) == 0
    logged = bets.settings.bets_file.read_bytes()
    capsys.readouterr()

    assert bets("leg", "1", "--game", "chiefs", *again) == 1

    assert capsys.readouterr().err.strip() == (
        f"error: bet #1 has that leg already, as leg 2: {said}, Dallas Cowboys at Kansas City "
        "Chiefs. No leg was added."
    )
    assert bets.settings.bets_file.read_bytes() == logged


@pytest.mark.parametrize(
    ("first", "other"),
    [
        (CHIEFS_MONEYLINE, CHIEFS_SPREAD),
        (CHIEFS_SPREAD, (*CHIEFS_SPREAD[:-1], "-3.5")),
        (
            ("--market", "totals", "--pick", "over", "--point", "44.5"),
            ("--market", "totals", "--pick", "under", "--point", "44.5"),
        ),
        (
            (*PASSER, "--point", "250.5"),
            (
                *("--market", "player_pass_yds", "--player", "Another Passer"),
                *("--pick", "over", "--point", "250.5"),
            ),
        ),
        (
            (*PASSER, "--point", "250.5"),
            (
                *("--market", "player_rush_yds", "--player", "Quinn Backer"),
                *("--pick", "over", "--point", "250.5"),
            ),
        ),
        ((*PROP_ON, "Pat Shooter"), (*PROP_ON, "Pat Shooter Jr.")),
        ((*PROP_ON, "Pat Shooter Jr."), (*PROP_ON, "Pat Shooter")),
    ],
    ids=["market", "line", "side", "player", "statistic", "his son", "his father"],
)
def test_another_leg_on_the_same_game_is_kept(
    bets: Bets, settings: Settings, first: tuple[str, ...], other: tuple[str, ...]
) -> None:
    assert bets("add", *PARLAY, "--legs", "3") == 0
    assert bets("leg", "1", "--game", "chiefs", *first) == 0

    assert bets("leg", "1", "--game", "chiefs", *other) == 0

    (parlay,) = read_log(settings.bets_file)
    assert [leg.event_id for leg in parlay.legs] == [EVENT_ID, EVENT_ID]


def test_a_leg_in_another_sport_is_matched_by_naming_it(
    bets: Bets, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    bets.odds_api.routes[f"/sports/{NBA}/events"] = [NBA_GAME]
    celtics = ("--game", "celtics", "--market", "h2h", "--pick", "celtics")
    assert bets("add", *PARLAY, "--legs", "3") == 0
    assert bets("leg", "1", *CHIEFS_LEG) == 0
    capsys.readouterr()

    # Looked for among the parlay's own sport, no game has the team.
    assert bets("leg", "1", *celtics) == 1
    assert capsys.readouterr().err.strip() == (
        "error: no listed game has a team called celtics. Check the name and --sport, or "
        f"{UNMATCHED}."
    )
    assert bets("leg", "1", *celtics, "--sport", NBA) == 0
    assert capsys.readouterr().out.splitlines()[:2] == [
        "Matched leg 2 of 3 of bet #1: Boston Celtics moneyline",
        "    New York Knicks at Boston Celtics, Sun Dec 13, 7:00 PM EST",
    ]
    lions = ("--game", "lions", "--market", "h2h", "--pick", "lions")
    # The parlay's own sport can be named too, and is not kept on the leg.
    assert bets("leg", "1", *lions, "--sport", "americanfootball_nfl") == 0

    (mixed,) = read_log(settings.bets_file)
    assert [(leg.event_id, leg.sport) for leg in mixed.legs] == [
        (EVENT_ID, None),
        (NBA_EVENT_ID, NBA),
        (OTHER_EVENT_ID, None),
    ]
    assert games_spanned(mixed, NFL_GAMES) == tuple(NFL_GAMES)
    # Each on a game of its own, so its legs' closes are read, each in its own sport.
    assert [target.sport for target in targets(mixed)] == [mixed.sport, NBA, mixed.sport]


def test_an_nfl_leg_of_a_parlay_in_another_sport_is_on_its_nfl_game(
    bets: Bets, settings: Settings
) -> None:
    bets.odds_api.routes[f"/sports/{NBA}/events"] = [NBA_GAME]
    assert bets("add", *PARLAY, "--legs", "2", "--sport", NBA) == 0

    # The parlay's sport is the one its legs are looked up in unless they name another.
    assert bets("leg", "1", "--game", "celtics", "--market", "h2h", "--pick", "celtics") == 0
    assert bets("leg", "1", *CHIEFS_LEG, "--sport", "americanfootball_nfl") == 0

    (mixed,) = read_log(settings.bets_file)
    assert [leg.sport for leg in mixed.legs] == [None, "americanfootball_nfl"]
    assert games_spanned(mixed, NFL_GAMES) == (NFL_GAMES[0],)


@pytest.mark.parametrize(
    ("market", "problem"),
    [
        (
            ("--market", "player_pass_yds", "--pick", "over", "--point", "250.5"),
            "a player prop leg needs its player. Add --player with the player's full name.",
        ),
        (
            ("--market", "Passing Yards", "--player", "Quinn Backer", "--pick", "over"),
            "a player prop's --market is the odds provider's name for it, in lower case "
            "with underscores, such as player_pass_yds",
        ),
        (
            ("--market", "moneyline", "--pick", "chiefs"),
            "--market for a leg is h2h, spreads, totals, alternate_spreads, alternate_totals "
            "or a player prop with --player, the markets that can get a closing price, and "
            "moneyline is none of them",
        ),
    ],
)
def test_a_leg_that_could_never_get_a_close_is_not_kept(
    bets: Bets,
    settings: Settings,
    capsys: pytest.CaptureFixture[str],
    market: tuple[str, ...],
    problem: str,
) -> None:
    assert bets("add", *PARLAY, "--legs", "2") == 0
    capsys.readouterr()

    assert bets("leg", "1", "--game", "chiefs", *market) == 1

    assert capsys.readouterr().err.strip() == f"error: {problem}"
    assert read_log(settings.bets_file)[0].legs == ()
    # Refused before the game was looked up.
    assert bets.odds_api.requests == []


def test_close_reads_nothing_for_a_parlay_whose_leg_started_unread(
    bets: Bets, capsys: pytest.CaptureFixture[str]
) -> None:
    # A made-up late game, three hours after the first.
    late = event_json(
        NEXT_EVENT_ID,
        commence_time="2026-12-13T21:00:00Z",
        home_team="Miami Dolphins",
        away_team="Buffalo Bills",
    )
    bets.odds_api.routes[EVENTS_PATH] = [*bets.odds_api.routes[EVENTS_PATH], late]
    assert bets("add", *PARLAY, "--legs", "2") == 0
    assert bets("leg", "1", "--game", "chiefs", "--market", "h2h", "--pick", "chiefs") == 0
    assert bets("leg", "1", "--game", "bills", "--market", "h2h", "--pick", "bills") == 0
    capsys.readouterr()
    # Nobody ran `bets close` before the first game, and the late game is half an hour off.
    bets.at(SUNDAY.replace(hour=15, minute=30))

    assert bets("close") == 0

    assert capsys.readouterr().out.strip() == (
        "No open bet that can get a closing price kicks off in the next 60 minutes, so no price "
        "was read."
    )
    assert bets.odds_api.used == 0


def test_a_prop_market_the_provider_refuses_leaves_the_other_closes_standing(
    two_bets: Bets, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    # A misspelled market, written as a key, which the provider refuses to read.
    prop = ("--market", "player_pass_yard", "--player", "Quinn Backer", "--pick", "over")
    stake = ("--point", "250.5", "--odds", "-115", "--stake", "5")
    assert two_bets("add", "--book", "fanduel", "--game", "chiefs", *prop, *stake) == 0
    capsys.readouterr()
    answer = two_bets.odds_api.handler

    def refuse_the_misspelling(request: httpx.Request) -> httpx.Response:
        if request.url.params.get("markets") == "player_pass_yard":
            two_bets.odds_api.requests.append(request.url.raw_path.decode())
            return httpx.Response(422, json=error_json("INVALID_MARKET"))
        return answer(request)

    two_bets.odds_api.handler = refuse_the_misspelling  # type: ignore[method-assign]
    two_bets.at(SUNDAY)

    assert two_bets("close", "--props") == 0

    out = capsys.readouterr().out.splitlines()
    assert out[1] == "#1 Dallas Cowboys moneyline +180 at FanDuel, $10.00"
    (refused,) = (line for line in out if "No closing price" in line)
    assert refused.startswith(
        "    No closing price: the props on this game (player_pass_yard) could not be read: "
        "The Odds API answered HTTP 422"
    )
    moneyline, spread, unread = read_log(settings.bets_file)
    assert (moneyline.closing_odds, spread.closing_odds) == (180, -110)
    assert unread.closing_odds is None


def test_a_prop_whose_market_is_not_the_provider_s_key_is_told_it_gets_no_close(
    bets: Bets, capsys: pytest.CaptureFixture[str]
) -> None:
    prop = ("--market", "Passing Yards", "--player", "Quinn Backer", "--pick", "over")
    stake = ("--point", "250.5", "--odds", "-115", "--stake", "5")
    assert bets("add", "--book", "fanduel", "--game", "chiefs", *prop, *stake) == 0
    assert capsys.readouterr().out.splitlines()[-1] == (
        "It will not get a closing price: a player prop's --market is the odds provider's "
        "name for it, in lower case with underscores, such as player_pass_yds."
    )
    bets.at(SUNDAY)

    assert bets("close", "--props") == 0
    assert bets.odds_api.used == 0


# `bets close --watch`, with a clock the tests move on in place of sleeping.

# Half an hour after the fake games kick off.
AFTER_KICKOFF = datetime(2026, 12, 13, 13, 30, tzinfo=PENNSYLVANIA)
PROP = (
    "--book",
    "fanduel",
    "--game",
    "chiefs",
    "--market",
    "player_pass_yds",
    "--player",
    "Quinn Backer",
    "--pick",
    "over",
    "--point",
    "250.5",
    "--odds",
    "-115",
    "--stake",
    "5",
)


class Pauses:
    """Stands in for sleeping: moves the test's clock on, and stops the watch, as Ctrl+C
    would, once the clock passes `until`."""

    def __init__(self, runner: Bets, until: datetime) -> None:
        self.runner = runner
        self.until = until
        self.seconds: list[float] = []
        # Moments to jump to when the clock reaches them, as a computer that slept would.
        self.jumps: dict[datetime, datetime] = {}

    def __call__(self, seconds: float) -> None:
        self.seconds.append(seconds)
        moment = self.runner.now + timedelta(seconds=seconds)
        moment = self.jumps.pop(moment, moment)
        if moment > self.until:
            raise KeyboardInterrupt
        self.runner.at(moment)


def watch_closes(
    runner: Bets, monkeypatch: pytest.MonkeyPatch, until: datetime, *arguments: str
) -> Pauses:
    pauses = Pauses(runner, until)
    monkeypatch.setattr(cli, "pause", pauses)
    assert runner("close", "--watch", *arguments) == 0
    return pauses


def test_the_watch_reads_each_game_once_shortly_before_kickoff(
    two_bets: Bets,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    pauses = watch_closes(two_bets, monkeypatch, AFTER_KICKOFF)

    assert capsys.readouterr().out.splitlines() == [
        (
            f"Watching {settings.bets_file}. Each open bet's closing price is read 10 minutes "
            "before its game kicks off, and up to twice more if your book shows none that can be "
            "kept. Player props and alternate lines are left out: --props reads them too. Stop "
            "with Ctrl+C."
        ),
        (
            "Next read at Sun Dec 13, 12:50 PM EST, for bet #1 and bet #2, Dallas Cowboys at "
            "Kansas City Chiefs."
        ),
        "Closing prices at Sun Dec 13, 12:50 PM EST",
        "#1 Dallas Cowboys moneyline +180 at FanDuel, $10.00",
        "    Dallas Cowboys at Kansas City Chiefs",
        (
            "    Closing price: +180, seen 10 min before kickoff. You took the same price, "
            "an edge of -3.8% at the closing fair chance."
        ),
        "#2 Kansas City Chiefs -6.5 -105 at DraftKings, $20.00",
        "    Dallas Cowboys at Kansas City Chiefs",
        (
            "    Closing line: -6.5 at -110, seen 10 min before kickoff. Your price pays "
            "2.3% more, an edge of -2.4% at the closing fair chance."
        ),
        "",
        (
            "Prices come from The Odds API, which reported 498 credits left this month at "
            "Sun Dec 13, 12:50 PM EST."
        ),
        "No open bet is waiting for a closing price. The log is read again every 5 minutes.",
        "Stopped watching.",
    ]
    # One call, for the two markets the bets are on, and nothing after it.
    assert two_bets.odds_api.used == 2
    assert two_bets.odds_api.requests[-1].startswith(f"{ODDS_PATH}?markets=h2h%2Cspreads&")
    moneyline, spread = read_log(settings.bets_file)
    read_at = SUNDAY.replace(minute=50)
    assert moneyline.closing_seen == spread.closing_seen == read_at
    # It looked at the log every five minutes at most, and woke exactly at the read.
    assert max(pauses.seconds) == 300
    assert any(
        two_bets.now - timedelta(seconds=sum(pauses.seconds[index:])) == read_at
        for index in range(len(pauses.seconds))
    )


def test_a_price_read_by_hand_an_hour_out_is_read_again_nearer_kickoff(
    two_bets: Bets,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    two_bets.at(SUNDAY)
    assert two_bets("close") == 0
    two_bets.at(SUNDAY.replace(minute=45))
    capsys.readouterr()

    watch_closes(two_bets, monkeypatch, AFTER_KICKOFF, "--lead", "5")

    out = capsys.readouterr().out
    assert "Next read at Sun Dec 13, 12:55 PM EST, for bet #1 and bet #2" in out
    assert "seen 5 min before kickoff" in out
    assert two_bets.odds_api.used == 4
    assert {bet.closing_seen for bet in read_log(settings.bets_file)} == {SUNDAY.replace(minute=55)}


def test_a_bet_whose_price_is_already_read_near_kickoff_is_not_read_again(
    two_bets: Bets, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    two_bets.at(SUNDAY.replace(minute=55))
    assert two_bets("close") == 0
    capsys.readouterr()

    watch_closes(two_bets, monkeypatch, AFTER_KICKOFF)

    assert "No open bet is waiting for a closing price." in capsys.readouterr().out
    assert two_bets.odds_api.used == 2


def test_a_prop_is_read_only_when_the_watch_is_told_to(
    bets: Bets,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert bets("add", *PROP) == 0
    capsys.readouterr()

    watch_closes(bets, monkeypatch, AFTER_KICKOFF)

    assert capsys.readouterr().out.splitlines()[2:5] == [
        "Closing prices at Sun Dec 13, 12:50 PM EST",
        "",
        (
            "Not read: 1 player prop, which could cost up to 1 credit. Watch with --props to "
            "read them."
        ),
    ]
    assert bets.odds_api.used == 0
    assert read_log(settings.bets_file)[0].closing_odds is None

    bets.at(SUNDAY)
    watch_closes(bets, monkeypatch, AFTER_KICKOFF, "--props")

    lines = capsys.readouterr().out.splitlines()
    assert (
        "Player props and alternate lines are read too, one game at a time, at up to a credit "
        "for each market read on a game." in lines[0]
    )
    assert lines[3:6] == [
        "#1 Quinn Backer over 250.5 (player_pass_yds) -115 at FanDuel, $5.00",
        "    Dallas Cowboys at Kansas City Chiefs",
        (
            "    Closing line: 251.5 at -115, seen 10 min before kickoff. Your line is 1 point "
            "better than the close."
        ),
    ]
    assert bets.odds_api.used == 1


def test_a_failed_read_is_tried_once_more_a_minute_later(
    two_bets: Bets,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    two_bets.at(SUNDAY)
    # The client tries a call four times before it gives up.
    two_bets.odds_api.failing[ODDS_PATH] = [httpx.ConnectError("down")] * 4

    watch_closes(two_bets, monkeypatch, AFTER_KICKOFF)

    out = capsys.readouterr().out
    assert (
        "Closing prices at Sun Dec 13, 12:50 PM EST: The Odds API could not be read "
        "(The Odds API did not answer /sports/americanfootball_nfl/odds after 4 attempts "
        "(ConnectError)). Tried again in 1 minute: bet #1 and bet #2."
    ) in out
    assert "Next read at Sun Dec 13, 12:51 PM EST, for bet #1 and bet #2" in out
    assert "Closing prices at Sun Dec 13, 12:51 PM EST\n#1 Dallas Cowboys" in out
    assert all(bet.closing_odds is not None for bet in read_log(settings.bets_file))


def test_a_read_that_fails_twice_or_a_used_up_quota_is_not_tried_again(
    two_bets: Bets, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    two_bets.at(SUNDAY)
    two_bets.odds_api.failing[ODDS_PATH] = [httpx.ConnectError("down")] * 8

    watch_closes(two_bets, monkeypatch, AFTER_KICKOFF)

    out = capsys.readouterr().out
    assert "after 4 attempts (ConnectError)). Not tried again: bet #1 and bet #2." in out
    assert out.count("could not be read") == 2

    two_bets.at(SUNDAY)
    quota = httpx.Response(401, json=error_json("OUT_OF_USAGE_CREDITS"))
    two_bets.odds_api.failing[ODDS_PATH] = [quota]

    watch_closes(two_bets, monkeypatch, AFTER_KICKOFF)

    out = capsys.readouterr().out
    assert (
        "could not be read (The Odds API quota for this month is used up). Not tried again: "
        "bet #1 and bet #2."
    ) in out
    assert out.count("could not be read") == 1
    assert two_bets.odds_api.used == 0


def test_a_game_read_again_for_its_price_is_read_afresh(
    bets: Bets, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    added = bets("add", *MONEYLINE, "--odds", "+180", "--stake", "10")
    bets.at(SUNDAY)
    bets.odds_api.routes[ODDS_PATH] = [event_json(bookmakers=[])]
    pauses = Pauses(bets, AFTER_KICKOFF)

    def pause(seconds: float) -> None:
        pauses(seconds)
        if bets.now > SUNDAY.replace(minute=50):
            bets.odds_api.routes[ODDS_PATH] = odds_json()

    def client(key: str, **options: Any) -> OddsSource:
        assert key == API_KEY
        return bets.odds_api.client(**options)

    monkeypatch.setattr(cli, "pause", pause)
    # As the command opens it, with the prices of the last ten minutes on disk.
    monkeypatch.setattr(cli, "TheOddsApiClient", client)

    code = main(["bets", "close", "--watch"], settings=settings)

    assert (added, code) == (0, 0)
    (kept,) = read_log(settings.bets_file)
    assert (kept.closing_odds, kept.closing_seen) == (180, SUNDAY.replace(minute=55))
    assert bets.odds_api.used == 2


def test_a_computer_that_slept_through_kickoff_reads_nothing_late(
    two_bets: Bets, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    two_bets.at(SUNDAY)
    pauses = Pauses(two_bets, AFTER_KICKOFF)
    pauses.jumps[SUNDAY.replace(minute=35)] = SUNDAY.replace(hour=13, minute=5)
    monkeypatch.setattr(cli, "pause", pauses)

    assert two_bets("close", "--watch") == 0

    assert "Closing prices" not in capsys.readouterr().out
    assert two_bets.odds_api.used == 0


def test_the_watch_waits_for_a_log_and_says_when_it_cannot_read_one(
    bets: Bets,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    bets.at(SUNDAY)
    watch_closes(bets, monkeypatch, SUNDAY.replace(minute=45))
    assert capsys.readouterr().out.splitlines()[1] == (
        "No open bet is waiting for a closing price. The log is read again every 5 minutes."
    )

    settings.bets_file.write_text("not,a,bet,log\n1,2,3,4\n", encoding="utf-8")
    watch_closes(bets, monkeypatch, SUNDAY.replace(minute=59))
    out = capsys.readouterr().out
    assert out.splitlines()[1].startswith(
        "The bet log cannot be read now, so it is read again shortly. the bet log at "
    )
    # Said once, not on every look.
    assert out.count("cannot be read now") == 1
    assert out.splitlines()[-1] == "Stopped watching."

    assert bets("close", "--watch", "--lead", "0") == 1
    assert capsys.readouterr().err.strip() == "error: --lead is a number of minutes above zero"


class AddsABet(OddsSource):
    """Passes calls on, and logs a bet of its own while the prices are being read, as the
    owner might while the watch runs."""

    def __init__(self, source: OddsSource, runner: Bets) -> None:
        self.source = source
        self.runner = runner
        self.added = False

    def events(self, sport: str) -> list[Event]:
        return self.source.events(sport)

    def odds(self, sport: str, markets: Sequence[str], books: Sequence[str]) -> list[Event]:
        if not self.added:
            self.added = True
            added = self.runner(
                "add", *SPREAD, "--point", "-6.5", "--odds", "-105", "--stake", "20"
            )
            assert added == 0
        return self.source.odds(sport, markets, books)

    def event_odds(
        self, sport: str, event_id: str, markets: Sequence[str], books: Sequence[str]
    ) -> Event:
        return self.source.event_odds(sport, event_id, markets, books)

    def usage(self) -> Usage | None:
        return self.source.usage()


def test_a_bet_logged_during_a_read_is_kept(bets: Bets, settings: Settings) -> None:
    assert bets("add", *MONEYLINE, "--odds", "+180", "--stake", "10") == 0
    bets.at(SUNDAY.replace(minute=50))
    source = AddsABet(bets.odds_api.client(), bets)

    @contextmanager
    def odds() -> Iterator[OddsSource]:
        yield source

    said: list[str] = []
    watcher = Watch(
        settings.bets_file, odds, clock=lambda: bets.now, sleep=lambda _: None, say=said.append
    )

    assert watcher.step() == timedelta(0)

    moneyline, spread = read_log(settings.bets_file)
    assert moneyline.closing_odds == 180
    # The new bet is kept. Its price was not asked for in this read, so the next look reads it.
    assert (spread.id, spread.closing_odds) == (2, None)
    assert watcher.step() == timedelta(0)
    assert read_log(settings.bets_file)[1].closing_odds == -110
    assert said[0].startswith("Closing prices at Sun Dec 13, 12:50 PM EST")


def a_watch(  # noqa: PLR0913 - the keywords say what this watch does
    runner: Bets,
    settings: Settings,
    source: OddsSource,
    said: list[str],
    *,
    props: bool = False,
    record: Recorder | None = None,
) -> Watch:
    @contextmanager
    def odds() -> Iterator[OddsSource]:
        yield source

    return Watch(
        settings.bets_file,
        odds,
        props=props,
        clock=lambda: runner.now,
        sleep=lambda _: None,
        say=said.append,
        record=record,
    )


def test_a_bet_added_after_a_failed_read_gets_its_own_second_try(
    bets: Bets, settings: Settings
) -> None:
    assert bets("add", *MONEYLINE, "--odds", "+180", "--stake", "10") == 0
    bets.at(SUNDAY.replace(minute=50))
    said: list[str] = []
    watcher = a_watch(bets, settings, bets.odds_api.client(), said)
    bets.odds_api.failing[ODDS_PATH] = [httpx.ConnectError("down")] * 4
    assert watcher.step() == timedelta(0)
    assert said[-1].endswith("Tried again in 1 minute: bet #1.")

    assert bets("add", *SPREAD, "--point", "-6.5", "--odds", "-105", "--stake", "20") == 0
    bets.at(SUNDAY.replace(minute=51))
    bets.odds_api.failing[ODDS_PATH] = [httpx.ConnectError("down")] * 4
    assert watcher.step() == timedelta(0)

    assert said[-1].endswith("Not tried again: bet #1. Tried again in 1 minute: bet #2.")


def test_the_watch_reads_a_bet_given_the_number_of_one_it_has_read(
    two_bets: Bets, settings: Settings
) -> None:
    two_bets.at(SUNDAY.replace(minute=50))
    said: list[str] = []
    watcher = a_watch(two_bets, settings, two_bets.odds_api.client(), said)
    first = watcher.step()
    # The tool never gives a number twice, but a log edited by hand can: bet #1 is taken
    # out, and another bet on the game is given its number.
    moneyline, spread = read_log(settings.bets_file)
    no_close = {"closing_odds": None, "closing_fair": None, "closing_seen": None}
    another = Bet.model_validate(
        moneyline.model_dump() | no_close | {"placed": SUNDAY.replace(minute=45), "odds": 175}
    )
    write_log(settings.bets_file, [another, spread])
    two_bets.at(SUNDAY.replace(minute=51))

    second = watcher.step()

    assert (first, second) == (timedelta(0), timedelta(0))
    read, _ = read_log(settings.bets_file)
    assert (read.odds, read.closing_seen) == (175, SUNDAY.replace(minute=51))
    assert said[-1].startswith("Closing prices at Sun Dec 13, 12:51 PM EST")


UNLISTED = {"market": "player_pass_yds", "selection": "Over", "point": 250.5}


@pytest.mark.parametrize(
    ("logged", "correction"),
    [
        (UNLISTED | {"book": "draftkings", "player": "Quinn Backer"}, ("--book", "fanduel")),
        (UNLISTED | {"player": "Other Backer"}, ("--player", "Quinn Backer")),
        ({"market": "h2h", "selection": "Nobody", "point": None}, ("--pick", "chiefs")),
        ({"market": "alternate_totals", "selection": "Over", "point": 25.5}, ("--point", "52.5")),
    ],
    ids=["book", "player", "pick", "line"],
)
def test_the_watch_reads_a_bet_corrected_to_what_the_book_lists(
    bets: Bets, settings: Settings, logged: dict[str, Any], correction: tuple[str, str]
) -> None:
    write_log(settings.bets_file, [open_bet(**logged)])
    bets.at(SUNDAY.replace(minute=50))
    if logged["market"] == "alternate_totals":
        bets.odds_api.routes[EVENT_ODDS_PATH] = alternate_totals_json((52.5, 3.3, 1.33))
    watcher = a_watch(bets, settings, bets.odds_api.client(), [], props=True)

    # The book has no price for it as it was typed, so the watch is done with it.
    missed = watcher.step()
    (before,) = read_log(settings.bets_file)
    over = watcher.step()
    code = bets("edit", "1", *correction)
    found = watcher.step()

    assert (code, missed, found) == (0, timedelta(0), timedelta(0))
    assert over > timedelta(0)
    assert before.closing_odds is None
    (after,) = read_log(settings.bets_file)
    assert after.closing_odds is not None


def test_the_watch_does_not_read_again_a_main_line_corrected_once_it_is_done_with_it(
    bets: Bets, settings: Settings
) -> None:
    write_log(settings.bets_file, [open_bet(market="spreads", selection="Nobody", point=-6.5)])
    bets.at(SUNDAY.replace(minute=50))
    watcher = a_watch(bets, settings, bets.odds_api.client(refresh=True), [])

    # The book has no side called that, so the watch is done with it.
    missed = watcher.step()
    used = bets.odds_api.used
    code = bets("edit", "1", "--point", "-7")
    after = watcher.step()

    # Its price is read whatever its line, so a read now would find what the last one did.
    assert (missed, code) == (timedelta(0), 0)
    assert after > timedelta(0)
    assert bets.odds_api.used == used


def test_the_watch_reads_again_once_a_bet_is_corrected_to_another_side_and_back(
    two_bets: Bets, settings: Settings
) -> None:
    two_bets.at(SUNDAY.replace(minute=50))
    watcher = a_watch(two_bets, settings, two_bets.odds_api.client(), [])
    steps = [watcher.step()]
    first = read_log(settings.bets_file)

    codes = [two_bets("edit", "1", "--pick", pick) for pick in ("chiefs", "cowboys")]
    cleared = read_log(settings.bets_file)[0]
    steps.append(watcher.step())
    last = read_log(settings.bets_file)
    # Then it is done with it, as with any other.
    steps.append(watcher.step())

    assert codes == [0, 0]
    assert steps[:2] == [timedelta(0)] * 2
    assert steps[2] > timedelta(0)
    assert cleared.closing_odds is None
    # Prices read a minute ago are used again, so it has the price it had.
    assert last == first


def test_the_watch_reads_again_a_bet_put_back_to_a_side_the_book_lists_by_then(
    bets: Bets, settings: Settings
) -> None:
    write_log(
        settings.bets_file, [open_bet(market="alternate_totals", selection="Over", point=52.5)]
    )
    bets.odds_api.routes[EVENT_ODDS_PATH] = alternate_totals_json((40.5, 1.4, 2.9))
    bets.at(SUNDAY.replace(minute=50))
    watcher = a_watch(bets, settings, bets.odds_api.client(refresh=True), [], props=True)

    # The book lists neither line, so the watch is done with each in turn.
    steps = [watcher.step()]
    codes = [bets("edit", "1", "--point", "53.5")]
    steps.append(watcher.step())
    done = watcher.step()
    bets.odds_api.routes[EVENT_ODDS_PATH] = alternate_totals_json((52.5, 3.3, 1.33))
    codes.append(bets("edit", "1", "--point", "52.5"))
    steps.append(watcher.step())

    assert (codes, steps) == ([0, 0], [timedelta(0)] * 3)
    assert done > timedelta(0)
    (after,) = read_log(settings.bets_file)
    assert (after.point, after.closing_odds) == (52.5, 230)


class Meantime(AddsABet):
    """Passes calls on, and makes a change of its own to the log once, as the list of games
    or the prices are being read."""

    def __init__(
        self, source: OddsSource, runner: Bets, change: Callable[[], object], *, listing: bool
    ) -> None:
        super().__init__(source, runner)
        self.change = change
        self.listing = listing

    def _change(self) -> None:
        if not self.added:
            self.added = True
            self.change()

    def events(self, sport: str) -> list[Event]:
        if self.listing:
            self._change()
        return self.source.events(sport)

    def odds(self, sport: str, markets: Sequence[str], books: Sequence[str]) -> list[Event]:
        self._change()
        return self.source.odds(sport, markets, books)


def test_the_watch_does_not_read_a_parlay_s_leg_again_when_only_the_parlay_is_renamed(
    bets: Bets, settings: Settings
) -> None:
    legs = two_legs(SUNDAY + timedelta(minutes=30), SUNDAY + timedelta(hours=8))
    write_log(settings.bets_file, [open_bet(**legs)])
    bets.at(SUNDAY.replace(minute=50))
    watcher = a_watch(bets, settings, bets.odds_api.client(refresh=True), [])

    # The provider lists neither made-up game, so the watch is done with the leg due.
    missed = watcher.step()
    used = bets.odds_api.used
    code = bets("edit", "1", "--pick", "The two of them")
    after = watcher.step()

    assert (missed, code) == (timedelta(0), 0)
    assert after > timedelta(0)
    assert bets.odds_api.used == used


@pytest.mark.parametrize("listing", [True, False], ids=["the games", "the prices"])
def test_the_watch_reads_again_a_bet_corrected_as_it_was_read_and_then_back(
    bets: Bets, settings: Settings, listing: bool
) -> None:
    codes = [bets("add", *MONEYLINE, "--odds", "+180", "--stake", "10")]
    bets.at(SUNDAY.replace(minute=50))

    def to_the_other_team() -> None:
        codes.append(bets("edit", "1", "--pick", "chiefs"))

    source = Meantime(bets.odds_api.client(), bets, to_the_other_team, listing=listing)
    watcher = a_watch(bets, settings, source, [])

    first = watcher.step()
    (corrected,) = read_log(settings.bets_file)
    codes.append(bets("edit", "1", "--pick", "cowboys"))
    (cleared,) = read_log(settings.bets_file)
    second = watcher.step()
    third = watcher.step()

    assert (codes, first, second) == ([0, 0, 0], timedelta(0), timedelta(0))
    # The price kept was for the side the bet was on by then, and it went with it.
    assert (corrected.selection, cleared.selection) == ("Kansas City Chiefs", "Dallas Cowboys")
    assert corrected.closing_odds is not None
    assert cleared.closing_odds is None
    (after,) = read_log(settings.bets_file)
    assert after.closing_odds == 180
    # Then the watch is done with it, as with any other.
    assert third > timedelta(0)


def test_a_bet_moved_as_it_is_read_to_a_side_not_listed_is_not_read_twice(
    bets: Bets, settings: Settings
) -> None:
    logged = open_bet(market="h2h", selection="Kansas City Chiefs", point=None)
    unlisted = logged.model_copy(update={"selection": "Nobody"})
    write_log(settings.bets_file, [logged])
    bets.at(SUNDAY.replace(minute=50))
    said: list[str] = []
    source = Meantime(
        bets.odds_api.client(refresh=True),
        bets,
        lambda: write_log(settings.bets_file, [unlisted]),
        listing=False,
    )
    watcher = a_watch(bets, settings, source, said)

    first = watcher.step()
    second = watcher.step()

    assert first == timedelta(0)
    assert second > timedelta(0)
    assert bets.odds_api.used == 1
    assert "No closing price" in said[0]


def test_a_bet_read_again_after_a_correction_gets_both_its_tries(
    bets: Bets, settings: Settings
) -> None:
    codes = [bets("add", *MONEYLINE, "--odds", "+180", "--stake", "10")]
    said: list[str] = []
    watcher = a_watch(bets, settings, bets.odds_api.client(refresh=True), said)

    def step(minute: int, *, down: bool) -> timedelta:
        bets.at(SUNDAY.replace(minute=minute))
        errors: list[Exception] = [httpx.ConnectError("down")] * 4
        bets.odds_api.failing[ODDS_PATH] = errors if down else []
        return watcher.step()

    # A read fails, and its second try finds the price.
    steps = [step(50, down=True), step(51, down=False)]
    (found,) = read_log(settings.bets_file)
    codes += [bets("edit", "1", "--pick", pick) for pick in ("chiefs", "cowboys")]
    # So does the read once the bet is corrected to another side and back.
    steps.append(step(52, down=True))
    failed = said[-1]
    steps.append(step(53, down=False))

    assert (codes, steps) == ([0, 0, 0], [timedelta(0)] * 4)
    assert found.closing_seen == SUNDAY.replace(minute=51)
    assert failed.endswith(" Tried again in 1 minute: bet #1.")
    (after,) = read_log(settings.bets_file)
    assert after.closing_seen == SUNDAY.replace(minute=53)


def test_the_watch_reads_again_a_bet_it_gave_up_on_once_a_price_read_by_hand_is_cleared(
    bets: Bets, settings: Settings
) -> None:
    codes = [bets("add", *MONEYLINE, "--odds", "+180", "--stake", "10")]
    watcher = a_watch(bets, settings, bets.odds_api.client(), [])
    bets.odds_api.failing[ODDS_PATH] = [httpx.ConnectError("down")] * 8
    steps = []
    for minute in (50, 51):
        bets.at(SUNDAY.replace(minute=minute))
        steps.append(watcher.step())
    bets.odds_api.failing[ODDS_PATH] = []
    codes.append(bets("close"))
    (found,) = read_log(settings.bets_file)
    given_up = watcher.step()

    codes += [bets("edit", "1", "--pick", pick) for pick in ("chiefs", "cowboys")]
    steps.append(watcher.step())

    assert (codes, steps) == ([0] * 4, [timedelta(0)] * 3)
    assert given_up > timedelta(0)
    (after,) = read_log(settings.bets_file)
    assert (found.closing_odds, after.closing_odds) == (180, 180)


def test_the_watch_does_not_go_round_on_a_price_the_book_took_down(
    two_bets: Bets, settings: Settings
) -> None:
    two_bets.at(SUNDAY.replace(minute=50))
    watcher = a_watch(two_bets, settings, two_bets.odds_api.client(refresh=True), [])
    steps = [watcher.step()]
    codes = [two_bets("edit", "1", "--pick", pick) for pick in ("chiefs", "cowboys")]
    two_bets.odds_api.routes[ODDS_PATH] = []

    steps += [watcher.step(), watcher.step()]

    assert codes == [0, 0]
    assert steps[:2] == [timedelta(0)] * 2
    # One more read, which found no price, and no other.
    assert steps[2] > timedelta(0)
    assert read_log(settings.bets_file)[0].closing_odds is None


def test_the_watch_reads_the_price_again_of_a_bet_corrected_to_another_side(
    two_bets: Bets, settings: Settings
) -> None:
    two_bets.at(SUNDAY.replace(minute=50))
    said: list[str] = []
    watcher = a_watch(two_bets, settings, two_bets.odds_api.client(), said)
    steps = [watcher.step()]
    repriced = two_bets("edit", "1", "--odds", "+175")
    relined = two_bets("edit", "2", "--point", "-3.5")
    steps.append(watcher.step())
    reads = two_bets.odds_api.used

    corrected = two_bets("edit", "2", "--pick", "Dallas Cowboys")
    two_bets.at(SUNDAY.replace(minute=51))
    steps.append(watcher.step())

    # New odds keep the price read, and so does a main spread's line, so nothing was due.
    # Another side cleared it.
    assert (repriced, relined, corrected, reads) == (0, 0, 0, 2)
    assert steps[0] == steps[2] == timedelta(0)
    assert steps[1] > timedelta(0)
    first, second = read_log(settings.bets_file)
    assert first.closing_seen == SUNDAY.replace(minute=50)
    assert second.closing_seen == SUNDAY.replace(minute=51)


def test_prices_read_while_the_log_cannot_be_written_are_read_again_a_minute_later(
    bets: Bets, settings: Settings
) -> None:
    assert bets("add", *MONEYLINE, "--odds", "+180", "--stake", "10") == 0
    log = settings.bets_file.read_text(encoding="utf-8")
    bets.at(SUNDAY.replace(minute=50))

    def clock() -> float:  # the runner's time as it moves, not the time now
        return bets.now.timestamp()

    client = bets.odds_api.client(clock=clock, refresh=True)

    class SpoilsTheLog(AddsABet):
        def odds(self, sport: str, markets: Sequence[str], books: Sequence[str]) -> list[Event]:
            if not self.added:
                self.added = True
                settings.bets_file.write_text("not,a,bet,log\n1,2,3,4\n", encoding="utf-8")
            return self.source.odds(sport, markets, books)

    said: list[str] = []
    watcher = a_watch(bets, settings, SpoilsTheLog(client, bets), said)

    assert watcher.step() == timedelta(0)

    assert said[-1].startswith(
        "Closing prices at Sun Dec 13, 12:50 PM EST: read, but not kept, because the bet log "
        "cannot be read or written now. "
    )
    assert said[-1].endswith(" Tried again in 1 minute: bet #1.")
    # The owner finishes editing the log, and the game is read again a minute later.
    settings.bets_file.write_text(log, encoding="utf-8")
    assert watcher.step() == timedelta(minutes=1)
    bets.at(SUNDAY.replace(minute=51))
    assert watcher.step() == timedelta(0)
    assert said[-1].startswith("Closing prices at Sun Dec 13, 12:51 PM EST\n#1 Dallas Cowboys")
    (bet,) = read_log(settings.bets_file)
    assert (bet.closing_odds, bet.closing_seen) == (180, SUNDAY.replace(minute=51))
    assert bets.odds_api.used == 2


def test_a_game_whose_props_fail_to_read_gets_a_second_try(
    bets: Bets,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert bets("add", *PROP) == 0
    assert bets("add", *MONEYLINE, "--odds", "+180", "--stake", "10") == 0
    capsys.readouterr()
    bets.at(SUNDAY)
    # The moneyline's read answers; the props' read fails, after the client's own tries.
    calls = {"count": 0}
    handler = bets.odds_api.handler

    def props_fail_at_first(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith(f"/events/{EVENT_ID}/odds") and calls["count"] < 4:
            calls["count"] += 1
            raise httpx.ConnectError("down")
        return handler(request)

    monkeypatch.setattr(bets.odds_api, "handler", props_fail_at_first)

    watch_closes(bets, monkeypatch, AFTER_KICKOFF, "--props")

    out = capsys.readouterr().out
    assert (
        "    No closing price: the props on this game (player_pass_yds) could not be read: The "
        "Odds API did not answer /sports/americanfootball_nfl/events/"
        f"{EVENT_ID}/odds after 4 attempts (ConnectError). It is tried again in 1 minute."
    ) in out
    assert "Next read at Sun Dec 13, 12:51 PM EST, for bet #1, Dallas Cowboys at" in out
    prop, moneyline = read_log(settings.bets_file)
    assert (prop.closing_odds, prop.closing_point) == (-115, 251.5)
    assert prop.closing_seen == SUNDAY.replace(minute=51)
    assert moneyline.closing_seen == SUNDAY.replace(minute=50)


def test_a_used_up_quota_on_a_game_s_props_is_not_tried_again(
    bets: Bets,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert bets("add", *PROP) == 0
    capsys.readouterr()
    bets.at(SUNDAY)
    quota = httpx.Response(401, json=error_json("OUT_OF_USAGE_CREDITS"))
    bets.odds_api.failing[EVENT_ODDS_PATH] = [quota]

    watch_closes(bets, monkeypatch, AFTER_KICKOFF, "--props")

    out = capsys.readouterr().out
    assert (
        "    No closing price: the props on this game (player_pass_yds) could not be read: The "
        "Odds API quota for this month is used up."
    ) in out
    assert out.count("could not be read") == 1
    assert read_log(settings.bets_file)[0].closing_odds is None


def test_a_watch_keeps_nothing_while_the_log_is_changed_elsewhere(
    bets: Bets, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    code = bets("add", *MONEYLINE, "--odds", "+180", "--stake", "10")
    assert code == 0
    bets.at(SUNDAY.replace(minute=50))
    said: list[str] = []
    watcher = a_watch(bets, settings, bets.odds_api.client(), said)
    monkeypatch.setattr(lock, "LOCK_WAIT", 0.3)

    with held_elsewhere(settings.bets_file):
        watcher.step()

    assert "read, but not kept, because the bet log cannot be read or written now. " in said[0]
    assert "the bet log is being changed elsewhere, and was still busy after 0.3" in said[0]
    (moneyline,) = read_log(settings.bets_file)
    assert moneyline.closing_odds is None


# Games moved to another time after their bets were matched to them, as the NFL moves
# late-season games. The new times are made up.

LOGGED_KICKOFF = SUNDAY.replace(hour=13, minute=0)
MOVED_LATER = SUNDAY.replace(hour=16, minute=25)
MOVED_EARLIER = SUNDAY.replace(minute=40)
STARTED = SUNDAY.replace(hour=12, minute=0)
WAS = "Dallas Cowboys at Kansas City Chiefs moved from Sun Dec 13, 1:00 PM EST to "


def move_game(runner: Bets, kickoff: datetime, event_id: str = EVENT_ID) -> None:
    """List a fake game at another kickoff, in the free list of games and with its prices."""
    routes = runner.odds_api.routes
    for event in [*routes[EVENTS_PATH], *routes[ODDS_PATH]]:
        if event["id"] == event_id:
            event["commence_time"] = kickoff.isoformat()


def test_a_game_moved_later_is_read_before_its_new_kickoff_and_the_log_keeps_it(
    two_bets: Bets,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    two_bets.at(SUNDAY)
    move_game(two_bets, MOVED_LATER)

    watch_closes(two_bets, monkeypatch, MOVED_LATER)

    out = capsys.readouterr().out
    assert out.splitlines()[1:5] == [
        f"{WAS}Sun Dec 13, 4:25 PM EST. Read before the new kickoff: bet #1 and bet #2.",
        "The log now has the new kickoff.",
        (
            "Next read at Sun Dec 13, 4:15 PM EST, for bet #1 and bet #2, Dallas Cowboys at "
            "Kansas City Chiefs."
        ),
        "Closing prices at Sun Dec 13, 4:15 PM EST",
    ]
    assert out.count("seen 10 min before kickoff") == 2
    # One read, at the new time, and none at the old one.
    assert two_bets.odds_api.used == 2
    read_at = MOVED_LATER - timedelta(minutes=10)
    kept = {(bet.kickoff, bet.closing_seen) for bet in read_log(settings.bets_file)}
    assert kept == {(MOVED_LATER, read_at)}


def test_a_game_moved_to_a_time_already_past_is_not_read(
    two_bets: Bets,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    two_bets.at(SUNDAY)
    move_game(two_bets, STARTED)

    watch_closes(two_bets, monkeypatch, AFTER_KICKOFF)

    assert capsys.readouterr().out.splitlines()[1:4] == [
        f"{WAS}Sun Dec 13, 12:00 PM EST, and has kicked off. Not read: bet #1 and bet #2.",
        "The log now has the new kickoff.",
        "No open bet is waiting for a closing price. The log is read again every 5 minutes.",
    ]
    assert not any(request.startswith(ODDS_PATH) for request in two_bets.odds_api.requests)
    kept = {(bet.kickoff, bet.closing_odds) for bet in read_log(settings.bets_file)}
    assert kept == {(STARTED, None)}


def test_each_leg_of_a_parlay_is_read_before_its_own_game_s_new_kickoff(
    bets: Bets,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    codes = [
        bets("add", *PARLAY, "--legs", "2"),
        bets("leg", "1", *CHIEFS_LEG),
        bets("leg", "1", "--game", "lions", "--market", "h2h", "--pick", "lions"),
    ]
    capsys.readouterr()
    bets.at(SUNDAY)
    move_game(bets, MOVED_EARLIER)
    move_game(bets, MOVED_LATER, OTHER_EVENT_ID)

    watch_closes(bets, monkeypatch, AFTER_KICKOFF)

    lines = capsys.readouterr().out.splitlines()
    assert codes == [0, 0, 0]
    # The first game now kicks off ten minutes from the start, so it is read at once.
    assert lines[1:5] == [
        f"{WAS}Sun Dec 13, 12:40 PM EST. Read before the new kickoff: leg 1 of bet #1.",
        (
            "Green Bay Packers at Detroit Lions moved from Sun Dec 13, 1:00 PM EST to Sun Dec 13, "
            "4:25 PM EST. Read before the new kickoff: leg 2 of bet #1."
        ),
        "The log now has the new kickoffs.",
        "Closing prices at Sun Dec 13, 12:30 PM EST",
    ]
    assert lines[-2] == (
        "Next read at Sun Dec 13, 4:15 PM EST, for leg 2 of bet #1, Green Bay Packers at "
        "Detroit Lions."
    )
    (parlay,) = read_log(settings.bets_file)
    assert [(leg.kickoff, leg.closing_seen) for leg in parlay.legs] == [
        (MOVED_EARLIER, SUNDAY),
        (MOVED_LATER, None),
    ]


def test_a_watch_that_cannot_read_the_list_of_games_says_so_once_and_reads_as_logged(
    two_bets: Bets, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    two_bets.at(SUNDAY)
    # Two looks at the list fail, after the client's own tries, and the third answers.
    two_bets.odds_api.failing[EVENTS_PATH] = [httpx.ConnectError("down")] * 8

    watch_closes(two_bets, monkeypatch, AFTER_KICKOFF)

    out = capsys.readouterr().out
    assert out.splitlines()[1:4] == [
        (
            "The kickoffs in the log could not be checked against The Odds API's list of games "
            "(The Odds API did not answer /sports/americanfootball_nfl/events after 4 attempts "
            "(ConnectError)), so each game is read at the kickoff in the log."
        ),
        (
            "Next read at Sun Dec 13, 12:50 PM EST, for bet #1 and bet #2, Dallas Cowboys at "
            "Kansas City Chiefs."
        ),
        "Closing prices at Sun Dec 13, 12:50 PM EST",
    ]
    assert out.count("could not be checked") == 1
    assert two_bets.odds_api.failing[EVENTS_PATH] == []


def test_a_moved_kickoff_the_log_cannot_take_yet_is_read_by_and_written_at_the_next_look(
    bets: Bets, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    code = bets("add", *MONEYLINE, "--odds", "+180", "--stake", "10")
    bets.at(SUNDAY)
    move_game(bets, MOVED_LATER)
    said: list[str] = []
    watcher = a_watch(bets, settings, bets.odds_api.client(), said)
    monkeypatch.setattr(lock, "LOCK_WAIT", 0.3)

    with held_elsewhere(settings.bets_file):
        waits = [watcher.step(), watcher.step()]
    held = read_log(settings.bets_file)[0].kickoff
    waits.append(watcher.step())
    kept = read_log(settings.bets_file)[0].kickoff

    assert code == 0
    # Each look waits for the new time, and the move is said once.
    assert waits == [timedelta(minutes=5)] * 3
    assert said[0].startswith(
        f"{WAS}Sun Dec 13, 4:25 PM EST. Read before the new kickoff: bet #1.\nThe bet log "
        "cannot be changed now, so the new kickoff is written to it at the next look. the bet "
        "log is being changed elsewhere, and was still busy after 0.3"
    )
    assert said[1:] == [
        "Next read at Sun Dec 13, 4:15 PM EST, for bet #1, Dallas Cowboys at Kansas City Chiefs."
    ]
    assert (held, kept) == (LOGGED_KICKOFF, MOVED_LATER)


def test_a_move_is_written_only_on_a_bet_still_waiting_on_its_game(
    two_bets: Bets, settings: Settings
) -> None:
    logged = read_log(settings.bets_file)
    found = moved([target for bet in logged for target in targets(bet)], {EVENT_ID: MOVED_LATER})
    code = two_bets("settle", "2", "won")

    made = keep_kickoffs(settings.bets_file, found)
    again = keep_kickoffs(settings.bets_file, found)

    moneyline, spread = read_log(settings.bets_file)
    assert code == 0
    # The spread settled after the move was found, so only the moneyline moves, and once.
    assert (made, again) == ([found[0]], [])
    assert (moneyline.kickoff, spread.kickoff) == (MOVED_LATER, LOGGED_KICKOFF)


def test_a_game_moved_later_while_the_watch_was_not_looking_is_read_at_its_new_kickoff(
    two_bets: Bets,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # The watch starts after the kickoff in the log, which the game no longer has.
    two_bets.at(LOGGED_KICKOFF + timedelta(minutes=5))
    move_game(two_bets, MOVED_LATER)

    watch_closes(two_bets, monkeypatch, MOVED_LATER)

    out = capsys.readouterr().out
    assert out.splitlines()[1:3] == [
        f"{WAS}Sun Dec 13, 4:25 PM EST. Read before the new kickoff: bet #1 and bet #2.",
        "The log now has the new kickoff.",
    ]
    assert out.count("seen 10 min before kickoff") == 2
    kept = {(bet.kickoff, bet.closing_seen) for bet in read_log(settings.bets_file)}
    assert kept == {(MOVED_LATER, MOVED_LATER - timedelta(minutes=10))}


def test_the_watch_follows_a_game_s_move_for_a_bet_it_reads_no_price_for(
    bets: Bets,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    write_log(settings.bets_file, [open_bet(book="fanatics")])
    bets.at(LOGGED_KICKOFF - timedelta(hours=1))
    move_game(bets, MOVED_LATER)

    watch_closes(bets, monkeypatch, MOVED_LATER + timedelta(minutes=5), "--props")

    out = capsys.readouterr().out
    assert f"{WAS}Sun Dec 13, 4:25 PM EST." in out
    assert "No open bet is waiting for a closing price." in out
    assert "Next read" not in out
    (bet,) = read_log(settings.bets_file)
    assert (bet.kickoff, bet.closing_odds) == (MOVED_LATER, None)
    assert bets.odds_api.used == 0


def test_a_game_that_kicked_off_as_logged_is_left_and_a_day_on_is_not_looked_for(
    two_bets: Bets, settings: Settings
) -> None:
    two_bets.at(LOGGED_KICKOFF + timedelta(minutes=5))
    said: list[str] = []
    watcher = a_watch(two_bets, settings, two_bets.odds_api.client(), said)
    asked = len(two_bets.odds_api.requests)
    waits = [watcher.step()]
    looked = two_bets.odds_api.requests[asked:]
    # A day after the kickoff in the log the game is no longer looked for, even if moved.
    two_bets.at(LOGGED_KICKOFF + LOOK_BACK)
    move_game(two_bets, LOGGED_KICKOFF + LOOK_BACK + timedelta(hours=1))
    asked = len(two_bets.odds_api.requests)
    waits.append(watcher.step())

    assert waits == [RECHECK, RECHECK]
    assert [request.partition("?")[0] for request in looked] == [EVENTS_PATH]
    assert two_bets.odds_api.requests[asked:] == []
    assert said == [
        "No open bet is waiting for a closing price. The log is read again every 5 minutes."
    ]
    assert {bet.kickoff for bet in read_log(settings.bets_file)} == {LOGGED_KICKOFF}


def a_parlay_on_both_games(runner: Bets) -> list[int]:
    """A two-leg parlay: the Chiefs on the first fake game, and the Lions on the second."""
    return [
        runner("add", *PARLAY, "--legs", "2"),
        runner("leg", "1", *CHIEFS_LEG),
        runner("leg", "1", "--game", "lions", "--market", "h2h", "--pick", "lions"),
    ]


def test_a_parlay_whose_games_moved_later_unseen_is_read_at_their_new_kickoffs(
    bets: Bets,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    codes = a_parlay_on_both_games(bets)
    capsys.readouterr()
    bets.at(LOGGED_KICKOFF + timedelta(minutes=5))
    move_game(bets, MOVED_LATER)
    move_game(bets, MOVED_LATER, OTHER_EVENT_ID)

    watch_closes(bets, monkeypatch, LOGGED_KICKOFF + timedelta(minutes=5))

    lines = capsys.readouterr().out.splitlines()
    assert codes == [0, 0, 0]
    assert lines[1:5] == [
        f"{WAS}Sun Dec 13, 4:25 PM EST. Read before the new kickoff: leg 1 of bet #1.",
        (
            "Green Bay Packers at Detroit Lions moved from Sun Dec 13, 1:00 PM EST to Sun Dec 13, "
            "4:25 PM EST. Read before the new kickoff: leg 2 of bet #1."
        ),
        "The log now has the new kickoffs.",
        "Next read at Sun Dec 13, 4:15 PM EST, for leg 1 of bet #1 and leg 2 of bet #1.",
    ]
    (parlay,) = read_log(settings.bets_file)
    assert [leg.kickoff for leg in parlay.legs] == [MOVED_LATER, MOVED_LATER]


def test_a_parlay_across_two_sports_gets_a_close_from_each(
    bets: Bets,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    codes = a_parlay_on_both_games(bets)
    # The second leg is on a made-up NBA game, as one logged from the promotions page can be.
    (parlay,) = read_log(settings.bets_file)
    first, second = parlay.legs
    elsewhere = second.model_copy(update={"sport": "basketball_nba", "event_id": "nba-game"})
    write_log(settings.bets_file, [parlay.model_copy(update={"legs": (first, elsewhere)})])
    nba = event_json(
        "nba-game",
        sport_key="basketball_nba",
        home_team="Detroit Lions",
        away_team="Green Bay Packers",
        # Listed 20 minutes later than the log has it.
        commence_time="2026-12-13T18:20:00Z",
    )
    sides = [{"name": "Detroit Lions", "price": 1.5}, {"name": "Green Bay Packers", "price": 2.7}]
    books = [book_json("fanduel", "FanDuel", [market_json("h2h", sides)])]
    bets.odds_api.routes["/sports/basketball_nba/events"] = [nba]
    bets.odds_api.routes["/sports/basketball_nba/odds"] = [nba | {"bookmakers": books}]
    bets.at(SUNDAY)
    capsys.readouterr()

    watch_closes(bets, monkeypatch, AFTER_KICKOFF)

    out = capsys.readouterr().out
    assert codes == [0, 0, 0]
    (read,) = read_log(settings.bets_file)
    assert [leg.closing_seen is not None for leg in read.legs] == [True, True]
    # Each leg's kickoff is looked up in its own sport too.
    assert [leg.kickoff for leg in read.legs] == [
        LOGGED_KICKOFF,
        SUNDAY.replace(hour=13, minute=20),
    ]
    assert "The parlay: Closing price from its 2 legs: " in out


def test_a_parlay_leg_moved_later_unseen_is_not_read_once_another_kicked_off_without_a_close(
    bets: Bets,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    codes = a_parlay_on_both_games(bets)
    capsys.readouterr()
    bets.at(LOGGED_KICKOFF + timedelta(minutes=5))
    move_game(bets, MOVED_LATER)

    watch_closes(bets, monkeypatch, LOGGED_KICKOFF + timedelta(minutes=5))

    lines = capsys.readouterr().out.splitlines()
    assert codes == [0, 0, 0]
    # The Lions' game kicked off with no close read, so the parlay gets no closing price. The
    # log still says when the Chiefs play.
    assert lines[1:] == [
        f"{WAS}Sun Dec 13, 4:25 PM EST. No closing price is read for leg 1 of bet #1.",
        "The log now has the new kickoff.",
        "No open bet is waiting for a closing price. The log is read again every 5 minutes.",
        "Stopped watching.",
    ]
    (parlay,) = read_log(settings.bets_file)
    assert [leg.kickoff for leg in parlay.legs] == [MOVED_LATER, LOGGED_KICKOFF]


NEXT_DAY = LOGGED_KICKOFF + timedelta(days=1)


def a_parlay_on_one_game(runner: Bets) -> list[int]:
    """A same-game parlay on the first fake game: the Chiefs and the over."""
    total = ("--game", "chiefs", "--market", "totals", "--pick", "over", "--point", "47.5")
    return [
        runner("add", *PARLAY, "--legs", "2"),
        runner("leg", "1", *CHIEFS_LEG),
        runner("leg", "1", *total),
    ]


def test_a_same_game_parlay_follows_its_game_to_another_day_though_no_close_is_read(
    bets: Bets, settings: Settings
) -> None:
    codes = [
        *a_parlay_on_one_game(bets),
        bets("add", *MONEYLINE, "--odds", "+180", "--stake", "10"),
    ]
    bets.at(SUNDAY)
    move_game(bets, NEXT_DAY)
    said: list[str] = []
    watcher = a_watch(bets, settings, bets.odds_api.client(), said)

    waits = [watcher.step(), watcher.step()]

    assert codes == [0, 0, 0, 0]
    assert waits == [RECHECK, RECHECK]
    # It is said once, with which of the bets on the game a price is read for.
    assert said == [
        (
            f"{WAS}Mon Dec 14, 1:00 PM EST. Read before the new kickoff: bet #2. No closing "
            "price is read for leg 1 of bet #1 and leg 2 of bet #1.\n"
            "The log now has the new kickoff."
        ),
        (
            "Next read at Mon Dec 14, 12:50 PM EST, for bet #2, Dallas Cowboys at Kansas City "
            "Chiefs."
        ),
    ]
    parlay, single = read_log(settings.bets_file)
    assert {leg.kickoff for leg in parlay.legs} == {single.kickoff} == {NEXT_DAY}
    # So the exposure view finds its game on the day it is now played.
    game = Game(2026, 15, "KC", "DAL", kickoff=NEXT_DAY)
    assert game_of(parlay, [game]) == game


def test_a_game_only_a_same_game_parlay_is_on_is_followed_at_no_cost(
    bets: Bets, settings: Settings
) -> None:
    codes = a_parlay_on_one_game(bets)
    bets.at(SUNDAY)
    said: list[str] = []
    watcher = a_watch(bets, settings, bets.odds_api.client(refresh=True), said)
    asked = len(bets.odds_api.requests)
    used = bets.odds_api.used
    watcher.step()
    still = {leg.kickoff for leg in read_log(settings.bets_file)[0].legs}
    # Moved earlier, to a time already past, as the log has it still to start.
    move_game(bets, STARTED)
    watcher.step()

    (parlay,) = read_log(settings.bets_file)
    assert codes == [0, 0, 0]
    assert still == {LOGGED_KICKOFF}
    assert {leg.kickoff for leg in parlay.legs} == {STARTED}
    looked = {request.partition("?")[0] for request in bets.odds_api.requests[asked:]}
    assert looked == {EVENTS_PATH}
    assert bets.odds_api.used == used


def test_a_same_game_parlay_past_its_kickoff_moves_only_to_a_time_still_to_come(
    bets: Bets, settings: Settings
) -> None:
    codes = a_parlay_on_one_game(bets)
    now = LOGGED_KICKOFF + timedelta(minutes=30)
    bets.at(now)
    watcher = a_watch(bets, settings, bets.odds_api.client(refresh=True), [])

    def kickoffs_once_listed_at(listed: datetime) -> set[datetime]:
        move_game(bets, listed)
        watcher.step()
        return {leg.kickoff for leg in read_log(settings.bets_file)[0].legs}

    # A game under way can be listed a few minutes after the time it was set for.
    under_way = kickoffs_once_listed_at(LOGGED_KICKOFF + timedelta(minutes=4))
    put_off = kickoffs_once_listed_at(NEXT_DAY)

    assert codes == [0, 0, 0]
    assert (under_way, put_off) == ({LOGGED_KICKOFF}, {NEXT_DAY})


def test_a_futures_bet_has_no_game_to_follow(bets: Bets, settings: Settings) -> None:
    competition = "americanfootball_nfl_super_bowl_winner"
    write_log(
        settings.bets_file,
        [open_bet(sport=competition, market="outrights", event_id="futures", point=None)],
    )
    bets.at(SUNDAY)
    asked = len(bets.odds_api.requests)
    watcher = a_watch(bets, settings, bets.odds_api.client(), [])

    watcher.step()

    assert watcher.well
    assert bets.odds_api.requests[asked:] == []


@pytest.mark.parametrize(
    ("arguments", "read"),
    [
        ((), "Read before the new kickoff: bet #1. Not read without --props: bet #2."),
        (("--props",), "Read before the new kickoff: bet #1 and bet #2."),
    ],
)
def test_a_moved_game_s_player_prop_is_said_to_be_read_only_with_props(
    bets: Bets,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    arguments: tuple[str, ...],
    read: str,
) -> None:
    codes = [bets("add", *MONEYLINE, "--odds", "+180", "--stake", "10"), bets("add", *PROP)]
    capsys.readouterr()
    bets.at(SUNDAY)
    move_game(bets, MOVED_LATER)

    watch_closes(bets, monkeypatch, SUNDAY, *arguments)

    assert codes == [0, 0]
    assert capsys.readouterr().out.splitlines()[1] == f"{WAS}Sun Dec 13, 4:25 PM EST. {read}"


class Meanwhile(OddsSource):
    """Passes calls on, and the first time it is asked anything runs a command of the
    owner's in another thread, waiting for it: as a change in the web app might come
    while the command line asks the provider."""

    def __init__(self, source: OddsSource, runner: Bets, *command: str) -> None:
        self.source = source
        self.runner = runner
        self.command = command
        self.started = False
        self.codes: list[int] = []

    def _meanwhile(self) -> None:
        if not self.started:
            self.started = True
            thread = threading.Thread(target=lambda: self.codes.append(self.runner(*self.command)))
            thread.start()
            thread.join()

    def events(self, sport: str) -> list[Event]:
        self._meanwhile()
        return self.source.events(sport)

    def odds(self, sport: str, markets: Sequence[str], books: Sequence[str]) -> list[Event]:
        self._meanwhile()
        return self.source.odds(sport, markets, books)

    def event_odds(
        self, sport: str, event_id: str, markets: Sequence[str], books: Sequence[str]
    ) -> Event:
        self._meanwhile()
        return self.source.event_odds(sport, event_id, markets, books)

    def usage(self) -> Usage | None:
        return self.source.usage()


CHANGED = (
    "error: bet #1 changed in the log while its game was looked up. Nothing was changed: try again."
)


def test_close_reads_prices_with_the_log_let_go_and_keeps_a_bet_logged_meanwhile(
    bets: Bets, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert bets("add", *MONEYLINE, "--odds", "+180", "--stake", "10") == 0
    bets.at(SUNDAY.replace(minute=50))
    monkeypatch.setattr(lock, "LOCK_WAIT", 0.3)
    spread = ("add", *SPREAD, "--point", "-6.5", "--odds", "-105", "--stake", "20")
    source = Meanwhile(bets.odds_api.client(), bets, *spread)

    code = main(["bets", "close"], settings=settings, odds=source)

    # The bet was logged while the price was read, not held up until it was read.
    assert (code, source.codes) == (0, [0])
    moneyline, logged = read_log(settings.bets_file)
    assert moneyline.closing_odds == 180
    assert (logged.id, logged.closing_odds) == (2, None)


def test_a_link_is_refused_if_the_bet_changed_while_its_game_was_looked_up(
    bets: Bets,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert bets("add", *OWN_WORDS, "--market", "spreads", "--pick", "KC", "--point", "-6.5") == 0
    monkeypatch.setattr(lock, "LOCK_WAIT", 0.3)
    source = Meanwhile(bets.odds_api.client(), bets, "settle", "1", "won")
    capsys.readouterr()

    link = ["bets", "link", "1", "--game", "chiefs", "--pick", "kansas"]
    code = main(link, settings=settings, odds=source)

    assert (code, source.codes) == (1, [0])
    assert capsys.readouterr().err.strip() == CHANGED
    (settled,) = read_log(settings.bets_file)
    assert (settled.result, settled.event_id) == ("won", None)
    assert not history_path(settings.bets_file).exists()


def test_two_legs_matched_at_once_are_both_kept_or_one_is_refused(
    bets: Bets,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    chiefs = ("--game", "chiefs", "--market", "h2h", "--pick", "chiefs", "--legs", "2")
    lions = ("--game", "lions", "--market", "h2h", "--pick", "lions", "--legs", "2")
    assert bets("add", *PARLAY) == 0
    monkeypatch.setattr(lock, "LOCK_WAIT", 0.3)
    source = Meanwhile(bets.odds_api.client(), bets, "leg", "1", *lions)
    capsys.readouterr()

    code = main(["bets", "leg", "1", *chiefs], settings=settings, odds=source)

    # The leg matched meanwhile is kept, and this one is refused rather than written over it.
    assert (code, source.codes) == (1, [0])
    assert capsys.readouterr().err.strip() == CHANGED
    (parlay,) = read_log(settings.bets_file)
    assert [leg.selection for leg in parlay.legs] == ["Detroit Lions"]
    assert bets("leg", "1", *chiefs) == 0
    assert [leg.selection for leg in read_log(settings.bets_file)[0].legs] == [
        "Detroit Lions",
        "Kansas City Chiefs",
    ]


# Alternate spreads and totals: a game's lines at other numbers than the main one, read one
# game at a time with the props. The lines and prices are made up.

ALTERNATE = (
    *("--book", "fanduel", "--game", "chiefs", "--market", "alternate_totals", "--pick", "over"),
    *("--point", "52.5", "--odds", "+250", "--stake", "5"),
)


def total_json(key: str, *lines: tuple[float, float, float]) -> dict[str, Any]:
    """A totals market at each line: its number, then the over's and the under's price."""
    outcomes = []
    for point, over, under in lines:
        outcomes += [
            {"name": "Over", "price": over, "point": point},
            {"name": "Under", "price": under, "point": point},
        ]
    return market_json(key, outcomes)


def alternate_totals_json(*lines: tuple[float, float, float]) -> dict[str, Any]:
    """The first fake game's alternate totals at FanDuel, as a read of one game answers."""
    markets = [total_json("alternate_totals", *lines), total_json("totals", (44.5, 1.91, 1.91))]
    return event_json(bookmakers=[{"key": "fanduel", "title": "FanDuel", "markets": markets}])


def test_an_alternate_line_is_logged_by_its_market_and_read_with_the_props(
    bets: Bets, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    added = bets("add", *ALTERNATE)

    assert added == 0
    out = capsys.readouterr().out.splitlines()
    assert out[0] == "Logged bet #1: Over 52.5 (alternate total) +250 at FanDuel, $5.00"
    assert out[-1] == (
        "Run `sportstools bets close --props` within an hour of kickoff to read its closing "
        "price. An alternate line is read one game at a time, with the game's main line, at up "
        "to 2 credits for the game."
    )
    bets.at(SUNDAY)
    bets.odds_api.routes[EVENT_ODDS_PATH] = alternate_totals_json(
        (51.5, 2.9, 1.4), (52.5, 3.3, 1.33)
    )

    plain = bets("close")

    assert plain == 0
    assert capsys.readouterr().out.strip() == (
        "Not read: 1 alternate line on 1 game. Alternate lines are read one game at a time, "
        "and these could cost up to 2 credits. Run `sportstools bets close --props` to read "
        "them."
    )
    assert bets.odds_api.used == 0

    read = bets("close", "--props")

    assert read == 0
    out = capsys.readouterr().out.splitlines()
    assert out[1:4] == [
        "#1 Over 52.5 (alternate total) +250 at FanDuel, $5.00",
        "    Dallas Cowboys at Kansas City Chiefs",
        (
            "    Closing line: 52.5 at +230, seen 30 min before kickoff. Your price pays 6.1% "
            "more, an edge of -5.8% at the closing fair chance."
        ),
    ]
    assert out[5] == (
        "Reading the alternate lines on 1 game could cost up to 2 credits. A game read in the "
        "last ten minutes costs none."
    )
    # One read of the game, for its alternate totals and its main total.
    assert bets.odds_api.requests[-1].startswith(
        f"{EVENT_ODDS_PATH}?markets=alternate_totals%2Ctotals&"
    )
    assert bets.odds_api.used == 2
    (closed,) = read_log(settings.bets_file)
    assert (closed.closing_odds, closed.closing_point) == (230, 52.5)


def test_an_alternate_line_closes_at_a_main_line_read_with_every_game(
    bets: Bets, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    main_total = (
        *("--book", "draftkings", "--game", "chiefs", "--market", "totals", "--pick", "over"),
        *("--point", "44.5", "--odds", "-110", "--stake", "10"),
    )
    first = bets("add", *main_total)
    second = bets("add", *ALTERNATE)
    capsys.readouterr()
    # By kickoff FanDuel's main total has moved to the alternate's number, and its
    # alternate lines no longer show it.
    bets.odds_api.routes[ODDS_PATH] = [
        event_json(
            bookmakers=[
                book_json("draftkings", "DraftKings", [total_json("totals", (45.5, 1.91, 1.91))]),
                book_json("fanduel", "FanDuel", [total_json("totals", (52.5, 1.95, 1.87))]),
            ]
        )
    ]
    bets.odds_api.routes[EVENT_ODDS_PATH] = alternate_totals_json(
        (51.5, 1.8, 2.0), (53.5, 2.1, 1.72)
    )
    bets.at(SUNDAY)

    read = bets("close", "--props")

    assert (first, second, read) == (0, 0, 0)
    # The main total is read with every game, so the game's own read leaves it out.
    assert [request.split("&")[0] for request in bets.odds_api.requests[-2:]] == [
        f"{ODDS_PATH}?markets=totals",
        f"{EVENT_ODDS_PATH}?markets=alternate_totals",
    ]
    assert bets.odds_api.used == 2
    main, alternate = read_log(settings.bets_file)
    assert (main.closing_odds, main.closing_point) == (-110, 45.5)
    assert (alternate.closing_odds, alternate.closing_point) == (-105, 52.5)
    assert "Closing line: 52.5 at -105" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("market", "pick", "side"),
    [
        ("alternate_spreads", "chiefs", "Kansas City Chiefs"),
        ("alternate_totals", "under", "Under"),
    ],
)
def test_an_alternate_line_takes_the_side_as_the_book_names_it(
    bets: Bets, settings: Settings, market: str, pick: str, side: str
) -> None:
    code = bets(
        "add",
        *("--book", "fanduel", "--game", "chiefs", "--market", market, "--pick", pick),
        *("--point", "-10.5", "--odds", "+200", "--stake", "5"),
    )

    assert code == 0
    (logged,) = read_log(settings.bets_file)
    assert (logged.market, logged.selection, logged.point) == (market, side, -10.5)


def test_a_parlay_leg_on_an_alternate_line_is_matched_by_its_market(
    bets: Bets, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    added = bets("add", *PARLAY, "--legs", "2")
    alternate_spread = ("--market", "alternate_spreads", "--pick", "chiefs", "--point", "-10.5")
    capsys.readouterr()

    matched = bets("leg", "1", "--game", "chiefs", *alternate_spread)

    assert (added, matched) == (0, 0)
    assert capsys.readouterr().out.splitlines()[0] == (
        "Matched leg 1 of 2 of bet #1: Kansas City Chiefs -10.5 (alternate spread)"
    )
    (parlay,) = read_log(settings.bets_file)
    first = parlay.legs[0]
    assert (first.market, first.selection, first.point) == (
        "alternate_spreads",
        "Kansas City Chiefs",
        -10.5,
    )


def test_the_watch_reads_an_alternate_line_only_with_the_props(
    bets: Bets,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    added = bets("add", *ALTERNATE)
    capsys.readouterr()
    bets.odds_api.routes[EVENT_ODDS_PATH] = alternate_totals_json((52.5, 3.3, 1.33))

    watch_closes(bets, monkeypatch, AFTER_KICKOFF)

    assert added == 0
    assert capsys.readouterr().out.splitlines()[2:5] == [
        "Closing prices at Sun Dec 13, 12:50 PM EST",
        "",
        (
            "Not read: 1 alternate line, which could cost up to 2 credits. Watch with --props "
            "to read them."
        ),
    ]
    assert bets.odds_api.used == 0

    bets.at(SUNDAY)
    watch_closes(bets, monkeypatch, AFTER_KICKOFF, "--props")

    assert capsys.readouterr().out.splitlines()[3:6] == [
        "#1 Over 52.5 (alternate total) +250 at FanDuel, $5.00",
        "    Dallas Cowboys at Kansas City Chiefs",
        (
            "    Closing line: 52.5 at +230, seen 10 min before kickoff. Your price pays 6.1% "
            "more, an edge of -5.8% at the closing fair chance."
        ),
    ]
    assert bets.odds_api.used == 2
    assert read_log(settings.bets_file)[0].closing_odds == 230


# A made-up passer's over well past his main line, which the book shows with the over alone.
FAR_OVER = (
    *("--book", "fanduel", "--game", "chiefs", "--market", "player_pass_yds_alternate"),
    *("--player", "Quinn Backer", "--pick", "over", "--point", "274.5", "--odds", "+190"),
    *("--stake", "10", "--bonus-bet"),
)


def far_over_json() -> dict[str, Any]:
    """The first fake game's passing yards at FanDuel, main line and alternate, as a read of
    one game answers."""
    over = {"name": "Over", "description": "Quinn Backer", "price": 2.75, "point": 274.5}
    markets = [passing_yards_json(), market_json("player_pass_yds_alternate", [over])]
    return event_json(bookmakers=[book_json("fanduel", "FanDuel", markets)])


def test_a_prop_on_an_alternate_line_is_read_with_its_main_market_for_a_fair_chance(
    bets: Bets, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    bets.odds_api.routes[EVENT_ODDS_PATH] = far_over_json()

    added = bets("add", *FAR_OVER)
    hint = capsys.readouterr().out.splitlines()[-1]

    assert added == 0
    assert hint == (
        "Run `sportstools bets close --props` within an hour of kickoff to read its closing "
        "price. An alternate line is read one game at a time, with the player's main line, at "
        "up to 2 credits for the game."
    )
    bets.at(SUNDAY)

    plain = bets("close")
    left = capsys.readouterr().out.strip()

    assert plain == 0
    assert left == (
        "Not read: 1 player prop on 1 game. Props are read one game at a time, and these could "
        "cost up to 2 credits. Run `sportstools bets close --props` to read them."
    )
    assert bets.odds_api.used == 0

    read = bets("close", "--props")
    out = capsys.readouterr().out.splitlines()

    assert read == 0
    assert out[1:4] == [
        (
            "#1 Quinn Backer over 274.5 (player_pass_yds_alternate) +190 at FanDuel, $10.00 "
            "bonus bet"
        ),
        "    Dallas Cowboys at Kansas City Chiefs",
        (
            "    Closing line: 274.5 at +175, seen 30 min before kickoff. Your price pays 5.5% "
            "more. The bonus bet was worth 64% of face value at the closing fair chance."
        ),
    ]
    assert out[5] == (
        "Reading the props on 1 game could cost up to 2 credits. A game read in the last ten "
        "minutes costs none."
    )
    # One read of the game, for the passer's alternate lines and his main one.
    asked = bets.odds_api.requests[-1].split("&")[0]
    assert asked == f"{EVENT_ODDS_PATH}?markets=player_pass_yds%2Cplayer_pass_yds_alternate"
    assert bets.odds_api.used == 2
    (closed,) = read_log(settings.bets_file)
    assert (closed.closing_odds, closed.closing_point) == (175, 274.5)


def test_the_watch_says_and_spends_what_a_prop_on_an_alternate_line_costs(
    bets: Bets,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    bets.odds_api.routes[EVENT_ODDS_PATH] = far_over_json()
    added = bets("add", *FAR_OVER)
    capsys.readouterr()

    watch_closes(bets, monkeypatch, AFTER_KICKOFF)
    left = capsys.readouterr().out.splitlines()[4]

    assert added == 0
    assert left == (
        "Not read: 1 player prop, which could cost up to 2 credits. Watch with --props to read "
        "them."
    )
    assert bets.odds_api.used == 0

    bets.at(SUNDAY)
    watch_closes(bets, monkeypatch, AFTER_KICKOFF, "--props")

    assert bets.odds_api.used == 2
    (closed,) = read_log(settings.bets_file)
    assert closed.closing_odds == 175
    assert closed.closing_fair is not None


# Whether each look went well, which the watch's record tells the Settings page.


def test_a_read_that_fails_is_a_problem_until_one_goes_well(bets: Bets, settings: Settings) -> None:
    added = bets("add", *MONEYLINE, "--odds", "+180", "--stake", "10")
    bets.at(SUNDAY.replace(minute=50))
    watcher = a_watch(bets, settings, bets.odds_api.client(), [])
    bets.odds_api.failing[ODDS_PATH] = [httpx.ConnectError("down")] * 4

    watcher.step()
    failed = watcher.well
    watcher.step()
    waiting = watcher.well
    bets.at(SUNDAY.replace(minute=51))
    watcher.step()
    read = watcher.well

    assert added == 0
    assert (failed, waiting, read) == (False, False, True)


def test_a_price_refused_for_credits_is_a_problem_until_one_is_read(
    bets: Bets, settings: Settings
) -> None:
    # One bet a week, so once this week's is given up on, none waits for a price.
    write_log(settings.bets_file, [open_bet()])
    said: list[str] = []
    bets.at(SUNDAY.replace(minute=50))
    watcher = a_watch(bets, settings, bets.odds_api.client(refresh=True), said)
    # The month's credits are used up, though the list of games, which is free, answers.
    quota = httpx.Response(401, json=error_json("OUT_OF_USAGE_CREDITS"))
    bets.odds_api.failing[ODDS_PATH] = [quota]
    looks = []
    for moment in (
        SUNDAY.replace(minute=50),
        SUNDAY.replace(minute=51),
        SUNDAY.replace(minute=52),
        AFTER_KICKOFF,
        SUNDAY + timedelta(days=2),
    ):
        bets.at(moment)
        watcher.step()
        looks.append(watcher.well)
    # Next week's bet is logged, and its price is read.
    next_week = SUNDAY + timedelta(days=7)
    kickoff = next_week.replace(hour=13, minute=0)
    write_log(
        settings.bets_file, [open_bet(), open_bet(id=2, event_id=NEXT_EVENT_ID, kickoff=kickoff)]
    )
    bets.odds_api.routes[ODDS_PATH] = [
        event_json(NEXT_EVENT_ID, commence_time="2026-12-20T18:00:00Z")
    ]
    bets.at(next_week.replace(minute=50))
    watcher.step()

    given_up = [line for line in said if "Not tried again: bet #1." in line]
    assert len(given_up) == 1
    assert looks == [False] * 5
    assert watcher.well is True


# A prop as the log has it.
PROP_BET = {
    "market": "player_pass_yds",
    "selection": "Over",
    "point": 250.5,
    "player": "Made-up Passer",
}


def test_a_prop_left_out_does_not_say_that_prices_are_read_again(
    bets: Bets, settings: Settings
) -> None:
    write_log(settings.bets_file, [open_bet()])
    bets.at(SUNDAY.replace(minute=50))
    watcher = a_watch(bets, settings, bets.odds_api.client(refresh=True), [])
    quota = httpx.Response(401, json=error_json("OUT_OF_USAGE_CREDITS"))
    bets.odds_api.failing[ODDS_PATH] = [quota]
    watcher.step()
    failed = watcher.well
    # A prop is logged, which this watch leaves out, so it asks for no price at all.
    prop = open_bet(id=2, **PROP_BET)
    write_log(settings.bets_file, [open_bet(), prop])
    asked = len(bets.odds_api.requests)
    watcher.step()
    prices = [one for one in bets.odds_api.requests[asked:] if not one.startswith(EVENTS_PATH)]

    assert prices == []
    assert (failed, watcher.well) == (False, False)


def test_props_that_no_game_answers_for_are_a_problem(bets: Bets, settings: Settings) -> None:
    prop = open_bet(**PROP_BET)
    write_log(settings.bets_file, [prop])
    bets.at(SUNDAY.replace(minute=50))
    watcher = a_watch(bets, settings, bets.odds_api.client(refresh=True), [], props=True)
    quota = httpx.Response(401, json=error_json("OUT_OF_USAGE_CREDITS"))
    bets.odds_api.failing[EVENT_ODDS_PATH] = [quota]
    before = watcher.well
    watcher.step()

    assert (before, watcher.well) == (True, False)


def refuse_the_log(path: Path, _bets: Sequence[Bet]) -> None:
    raise BetsError(f"could not write {path.name}: No space left on device")


def test_prices_read_that_the_log_cannot_keep_are_a_problem(
    bets: Bets, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    moneyline = {"market": "h2h", "selection": "Dallas Cowboys", "point": None, "odds": 180}
    write_log(settings.bets_file, [open_bet(**moneyline)])
    bets.at(SUNDAY.replace(minute=50))
    said: list[str] = []
    watcher = a_watch(bets, settings, bets.odds_api.client(refresh=True), said)
    with monkeypatch.context() as full:
        full.setattr(commands, "write_log", refuse_the_log)
        watcher.step()
    unkept = watcher.well
    bets.at(SUNDAY.replace(minute=51))
    watcher.step()

    assert "read, but not kept" in said[0]
    assert (unkept, watcher.well) == (False, True)


def test_a_moved_kickoff_that_the_log_cannot_keep_is_a_problem(
    bets: Bets, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The list of games has it an hour later than the log.
    write_log(settings.bets_file, [open_bet(kickoff=SUNDAY.replace(minute=0))])
    bets.at(SUNDAY - timedelta(hours=3))
    said: list[str] = []
    watcher = a_watch(bets, settings, bets.odds_api.client(refresh=True), said)
    with monkeypatch.context() as full:
        full.setattr(watch_module, "write_log", refuse_the_log)
        watcher.step()
    unkept = watcher.well
    watcher.step()

    assert "The bet log cannot be changed now" in said[0]
    assert (unkept, watcher.well) == (False, True)


def test_a_watch_that_died_as_it_read_prices_says_so_until_one_is_read(
    bets: Bets, settings: Settings, tmp_path: Path
) -> None:
    # The process is killed in the read, and Docker starts it again once the game is on.
    write_log(settings.bets_file, [open_bet()])
    bets.at(SUNDAY.replace(minute=50))
    record = Recorder(tmp_path / "data", CLOSES, lambda: bets.now)
    watcher = a_watch(bets, settings, bets.odds_api.client(refresh=True), [], record=record)
    bets.odds_api.failing[ODDS_PATH] = [MemoryError()]
    with pytest.raises(MemoryError):
        watcher.step()
    bets.at(AFTER_KICKOFF)
    again = Recorder(tmp_path / "data", CLOSES, lambda: bets.now)
    watcher = a_watch(bets, settings, bets.odds_api.client(refresh=True), [], record=again)

    watcher.step()

    assert again.died
    assert watcher.well is False


# Both tries at a game's price fail, after the client's own, and so does a look at the list.
BOTH_TRIES = 8
ONE_LOOK = 4


def weekly_bets(weeks: int) -> list[Bet]:
    """One open bet a week, on games that kick off at 1:00 on Sundays."""
    kickoff = SUNDAY.replace(hour=13, minute=0)
    return [
        open_bet(id=week + 1, event_id=f"{week:032x}", kickoff=kickoff + timedelta(weeks=week))
        for week in range(weeks)
    ]


def lose_a_price(bets: Bets, watcher: Watch, week: int) -> bool:
    """Fail both tries at that week's price, and say whether the watch was well after it."""
    bets.odds_api.failing[ODDS_PATH] = [httpx.ConnectError("down")] * BOTH_TRIES
    for minute in (50, 51):
        bets.at(SUNDAY.replace(minute=minute) + timedelta(weeks=week))
        watcher.step()
    assert bets.odds_api.failing[ODDS_PATH] == []
    return watcher.well


def test_a_price_lost_to_an_outage_is_no_problem_once_it_has_passed(
    bets: Bets, settings: Settings
) -> None:
    # No other bet waits, so the look reads the list of games for this alone.
    write_log(settings.bets_file, weekly_bets(1))
    watcher = a_watch(bets, settings, bets.odds_api.client(refresh=True), [])
    lost = lose_a_price(bets, watcher, 0)
    bets.odds_api.failing[EVENTS_PATH] = [httpx.ConnectError("down")] * ONE_LOOK
    bets.at(AFTER_KICKOFF)
    watcher.step()
    still_down = watcher.well
    bets.at(AFTER_KICKOFF + RECHECK)
    watcher.step()
    passed = watcher.well
    asked = len(bets.odds_api.requests)
    bets.at(AFTER_KICKOFF + 2 * RECHECK + timedelta(days=2))
    watcher.step()

    assert (lost, still_down, passed, watcher.well) == (False, False, True, True)
    # It is asked for no longer than it has to be.
    assert len(bets.odds_api.requests) == asked
    assert bets.odds_api.used == 0


def test_a_second_outage_in_a_row_that_loses_a_price_is_a_problem_until_one_is_read(
    bets: Bets, settings: Settings
) -> None:
    # The list of games answers every week, and the prices never do.
    log = weekly_bets(4)
    write_log(settings.bets_file, log)
    watcher = a_watch(bets, settings, bets.odds_api.client(refresh=True), [])
    looks = []
    for week in (0, 1):
        lose_a_price(bets, watcher, week)
        bets.at(AFTER_KICKOFF + timedelta(weeks=week))
        watcher.step()
        looks.append(watcher.well)
    # The third week's is read, which starts the count again.
    kickoff = "2026-12-27T18:00:00Z"
    bets.odds_api.routes[ODDS_PATH] = [event_json(log[2].event_id, commence_time=kickoff)]
    bets.at(SUNDAY.replace(minute=50) + timedelta(weeks=2))
    watcher.step()
    read = watcher.well
    lose_a_price(bets, watcher, 3)
    bets.at(AFTER_KICKOFF + timedelta(weeks=3))
    watcher.step()

    assert looks == [True, False]
    assert (read, watcher.well) == (True, True)


def test_one_outage_that_loses_two_prices_passes_as_one(bets: Bets, settings: Settings) -> None:
    write_log(settings.bets_file, weekly_bets(2))
    watcher = a_watch(bets, settings, bets.odds_api.client(refresh=True), [])
    lose_a_price(bets, watcher, 0)
    # The list of games cannot be read at either look for the second price.
    bets.odds_api.failing[EVENTS_PATH] = [httpx.ConnectError("down")] * 2 * ONE_LOOK
    lose_a_price(bets, watcher, 1)
    down = watcher.well
    bets.at(AFTER_KICKOFF + timedelta(weeks=1))
    watcher.step()

    assert (down, watcher.well) == (False, True)


def test_a_price_the_log_never_kept_is_a_problem_until_one_is_read(
    bets: Bets, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    moneyline = {"market": "h2h", "selection": "Dallas Cowboys", "point": None, "odds": 180}
    write_log(settings.bets_file, [open_bet(**moneyline)])
    said: list[str] = []
    watcher = a_watch(bets, settings, bets.odds_api.client(refresh=True), said)
    with monkeypatch.context() as full:
        full.setattr(commands, "write_log", refuse_the_log)
        for minute in (50, 51):
            bets.at(SUNDAY.replace(minute=minute))
            watcher.step()
    bets.at(AFTER_KICKOFF)
    watcher.step()

    # The Odds API answered throughout, so its list of games says nothing of this.
    assert any("read, but not kept" in line and "Not tried again" in line for line in said)
    assert watcher.well is False


def test_a_log_that_cannot_be_read_is_a_problem_until_it_can(
    bets: Bets, settings: Settings
) -> None:
    watcher = a_watch(bets, settings, bets.odds_api.client(), [])
    settings.bets_file.write_text("not,a,bet,log\n1,2,3,4\n", encoding="utf-8")
    watcher.step()
    spoiled = watcher.well
    # With no log at all there is nothing to read a price for, which is no problem.
    settings.bets_file.unlink()
    watcher.step()

    assert (spoiled, watcher.well) == (False, True)


def test_a_list_of_games_that_cannot_be_read_is_a_problem_at_that_look_alone(
    bets: Bets, settings: Settings
) -> None:
    added = bets("add", *MONEYLINE, "--odds", "+180", "--stake", "10")
    bets.at(SUNDAY)
    watcher = a_watch(bets, settings, bets.odds_api.client(), [])
    bets.odds_api.failing[EVENTS_PATH] = [httpx.ConnectError("down")] * 4
    watcher.step()
    unlisted = watcher.well
    bets.at(SUNDAY + RECHECK)
    watcher.step()

    assert added == 0
    assert (unlisted, watcher.well) == (False, True)


def test_a_watch_killed_in_a_read_leaves_that_in_its_record(
    bets: Bets, settings: Settings, tmp_path: Path
) -> None:
    write_log(settings.bets_file, [open_bet()])
    bets.settings = replace(settings, data_dir=tmp_path / "data")
    bets.at(SUNDAY.replace(minute=50))
    bets.odds_api.failing[ODDS_PATH] = [MemoryError()]

    with pytest.raises(MemoryError):
        bets("close", "--watch")

    kept = json.loads((tmp_path / "data" / FOLDER / f"{CLOSES}.json").read_text(encoding="utf-8"))
    assert kept["trying"] is True


def test_the_watch_keeps_a_record_until_it_is_stopped(
    bets: Bets, settings: Settings, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    bets.settings = replace(settings, data_dir=tmp_path / "data")
    record = tmp_path / "data" / FOLDER / f"{CLOSES}.json"
    bets.at(SUNDAY)
    kept: list[dict[str, str]] = []

    def pause(_seconds: float) -> None:
        kept.append(json.loads(record.read_text(encoding="utf-8")))
        raise KeyboardInterrupt

    monkeypatch.setattr(cli, "pause", pause)
    code = bets("close", "--watch")
    left = record.exists()

    assert code == 0
    assert kept == [
        {
            "looked": "2026-12-13T17:30:00+00:00",
            "due": "2026-12-13T17:35:00+00:00",
            "well": "2026-12-13T17:30:00+00:00",
        }
    ]
    assert left is False
