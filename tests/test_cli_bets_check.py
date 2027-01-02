"""The bets check command, run against a stand-in for The Odds API with made-up prices."""

import shlex
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from sportstools import cli
from sportstools.bets.history import history_path
from sportstools.bets.log import read_log, write_log
from sportstools.cli import main
from sportstools.config import Settings
from sportstools.odds.maths import decimal_from_american
from sportstools.odds.the_odds_api import NBA
from sportstools.sleeper.cache import MemoryCache
from sportstools.smart_bets.pushes import PastGame, PushChances
from tests.bets.builders import KICKOFF, bet
from tests.markets import write_markets
from tests.odds.fakes import (
    API_KEY,
    EVENT_ID,
    EVENT_ODDS_PATH,
    EVENTS_PATH,
    ODDS_PATH,
    SPORT,
    FakeOddsApi,
    book_json,
    event_json,
    market_json,
    standard_odds_api,
)

EASTERN = ZoneInfo("America/New_York")
NOW = datetime(2026, 12, 10, 21, 0, tzinfo=UTC).astimezone(EASTERN)
OTHERS = ("betonlineag", "betrivers", "lowvig", "pinnacle")
RULES = "budget = 200\nmax_stake = 5\nloss_limit = 50\n"

SPREAD = ("--book", "fanatics", "--game", "chiefs", "--market", "spreads", "--point", "-3")
PROP = (
    *("--book", "fanatics", "--game", "chiefs", "--market", "player_pass_yds"),
    *("--pick", "over", "--player", "backer", "--point", "250.5"),
)


def spread(point: float) -> dict[str, Any]:
    price = decimal_from_american(-110)
    return market_json(
        "spreads",
        [
            {"name": "Kansas City Chiefs", "price": price, "point": point},
            {"name": "Dallas Cowboys", "price": price, "point": -point},
        ],
    )


def yards(line: float) -> dict[str, Any]:
    price = decimal_from_american(-110)
    return market_json(
        "player_pass_yds",
        [
            {"name": side, "description": "Quinn Backer", "price": price, "point": line}
            for side in ("Over", "Under")
        ],
    )


@pytest.fixture(autouse=True)
def thursday(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cli, "current_time", lambda: NOW)


@pytest.fixture
def odds_api() -> FakeOddsApi:
    """Four books with the favourite giving 3, and with a passer's yards at 250.5."""
    fake = standard_odds_api()
    fake.only_asked = True
    fake.now = NOW.timestamp()
    books = [book_json(key, key.title(), [spread(-3.0), yards(250.5)]) for key in OTHERS]
    fake.routes[ODDS_PATH] = [event_json(bookmakers=books)]
    fake.routes[EVENT_ODDS_PATH] = event_json(bookmakers=books)
    return fake


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(
        sleeper_username=None,
        cache_dir=tmp_path / "cache",
        odds_api_key=API_KEY,
        bets_file=tmp_path / "bets.csv",
        bankroll_file=tmp_path / "bankroll.toml",
        markets_file=write_markets(tmp_path / "pa-markets.toml"),
    )


@pytest.fixture
def rules(settings: Settings) -> None:
    settings.bankroll_file.write_text(RULES, encoding="utf-8")


# A tenth of these made-up games ended with the favourite winning by 3.
PUSHES = PushChances(
    PastGame(2024, 3.0, 3 if number % 10 == 0 else 7, 44.0, 41) for number in range(500)
)


def check(api: FakeOddsApi, settings: Settings, *options: str, **more: Any) -> int:
    return main(
        ["bets", "check", *options], settings=settings, odds=api.client(**more), pushes=PUSHES
    )


@pytest.mark.usefixtures("rules")
def test_a_good_price_gets_a_stake_by_the_rules_and_the_line_that_logs_it(
    odds_api: FakeOddsApi, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    assert check(odds_api, settings, *SPREAD, "--odds", "+104") == 0

    said = capsys.readouterr().out
    lines = said.splitlines()
    assert lines[0] == "Worth a stake: Kansas City Chiefs -3 +104 at Fanatics"
    assert lines[1] == "  Stake: $0.96, which is 25% of the Kelly amount."
    assert lines[2].endswith("from a chance of 50.0% across 4 other books, if it is not a push.")
    assert "  Estimated edge: 1.8%, or $1.80 for each $100 staked." in lines
    assert "This read used 1 credit of The Odds API." in lines
    assert not settings.bets_file.exists()

    command = next(line.strip() for line in lines if "sportstools bets add" in line)
    words = shlex.split(command)[3:]
    assert main(words, settings=settings, odds=odds_api.client()) == 0

    (logged,) = read_log(settings.bets_file)
    assert (logged.book, logged.event_id, logged.market) == ("fanatics", EVENT_ID, "spreads")
    assert (logged.selection, logged.point, logged.odds, logged.stake) == (
        "Kansas City Chiefs",
        -3.0,
        104,
        0.96,
    )

    capsys.readouterr()
    check(odds_api, settings, *SPREAD, "--odds", "+104")
    again = capsys.readouterr().out
    assert again.startswith("In your log already: ")
    assert "1 open bet on this game in your log: #1 Kansas City Chiefs -3 +104 at Fanatics" in again


def priced(key: str, *sides: tuple[str, float, float], player: str | None = None) -> dict[str, Any]:
    """A market of these sides, each with its American price and its line."""
    who = {} if player is None else {"description": player}
    return market_json(
        key,
        [
            {"name": name, "price": decimal_from_american(odds), "point": point} | who
            for name, odds, point in sides
        ],
    )


CHIEFS, COWBOYS = "Kansas City Chiefs", "Dallas Cowboys"


@pytest.mark.parametrize(
    ("asked", "named", "own", "elsewhere"),
    [
        (
            PROP[4:],
            "Quinn Backer Over 250.5 (player_pass_yds_alternate)",
            [
                priced(
                    "player_pass_yds",
                    *(("Over", -110, 250.5), ("Over", +150, 250.5), ("Under", -110, 250.5)),
                    player="Quinn Backer",
                ),
                priced("player_pass_yds_alternate", ("Over", +115, 250.5), player="Quinn Backer"),
            ],
            [yards(252.5), yards(250.5) | {"key": "player_pass_yds_alternate"}],
        ),
        (
            SPREAD[4:],
            "Kansas City Chiefs -3 (alternate spread)",
            [
                priced("spreads", (CHIEFS, -110, -3), (CHIEFS, +150, -3), (COWBOYS, -110, 3)),
                priced("alternate_spreads", (CHIEFS, +115, -3), (COWBOYS, -140, 3)),
            ],
            [spread(-4.0), spread(-3.0) | {"key": "alternate_spreads"}],
        ),
    ],
    ids=["player", "spread"],
)
@pytest.mark.usefixtures("rules")
def test_a_price_clear_among_the_alternate_lines_alone_is_logged_there_and_gets_its_close(  # noqa: PLR0913, PLR0917 - the fixtures and the case
    odds_api: FakeOddsApi,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    asked: tuple[str, ...],
    named: str,
    own: list[dict[str, Any]],
    elsewhere: list[dict[str, Any]],
) -> None:
    books = odds_api.routes[EVENT_ODDS_PATH]["bookmakers"]
    # One other book has the number among its alternate lines alone, so those are read.
    books[0]["markets"] = elsewhere
    books.append(book_json("fanduel", "FanDuel", own))
    options = ("--book", "fanduel", "--game", "chiefs", *asked, "--odds", "+115")
    assert check(odds_api, settings, *options) == 0
    said = capsys.readouterr().out
    assert said.startswith(f"Check this first: {named} +115 at FanDuel")
    assert "two prices" not in said

    command = next(line.strip() for line in said.splitlines() if "sportstools bets add" in line)
    words = shlex.split(command)[3:]
    assert main(words, settings=settings, odds=odds_api.client()) == 0
    soon = KICKOFF - timedelta(minutes=30)
    monkeypatch.setattr(cli, "current_time", lambda: soon)
    odds_api.now = soon.timestamp()
    assert main(["bets", "close", "--props"], settings=settings, odds=odds_api.client()) == 0

    (logged,) = read_log(settings.bets_file)
    assert logged.market == own[1]["key"]
    assert (logged.odds, logged.closing_odds) == (115, 115)
    assert logged.closing_fair is not None


def test_a_bad_price_is_to_be_left(
    odds_api: FakeOddsApi, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    assert check(odds_api, settings, *PROP, "--odds", "-120") == 0

    said = capsys.readouterr().out
    assert said.startswith("Leave it: Quinn Backer Over 250.5 (player_pass_yds) -120 at Fanatics")
    assert "bets add" not in said


def test_a_price_that_cannot_be_judged_says_why(
    odds_api: FakeOddsApi, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    assert check(odds_api, settings, *SPREAD[:-1], "-4.5", "--odds", "+104") == 0

    said = capsys.readouterr().out
    assert said.startswith("Cannot judge: Kansas City Chiefs -4.5 +104 at Fanatics")
    assert "No other book shows this line. The nearest is -3." in said
    assert "This read used 2 credits" in said


def test_the_other_team_can_be_picked(
    odds_api: FakeOddsApi, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    options = (*SPREAD[:-1], "+3", "--pick", "cowboys", "--odds", "+104")

    assert check(odds_api, settings, *options, "--bankroll", "400", "--max-stake", "1") == 0

    lines = capsys.readouterr().out.splitlines()
    assert lines[0] == "Worth a stake: Dallas Cowboys +3 +104 at Fanatics"
    assert lines[1].startswith("  Stake: $1.00, held to your maximum stake.")


def test_without_rules_or_a_bankroll_the_stake_is_a_share(
    odds_api: FakeOddsApi, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    assert check(odds_api, settings, *SPREAD, "--odds", "+104") == 0

    said = capsys.readouterr().out
    assert "Stake: 0.48% of your bankroll" in said
    assert "Pass --bankroll for dollars" in said
    assert "bets add" not in said


def test_the_cost_is_shown_before_any_is_spent(
    odds_api: FakeOddsApi, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    options = (*SPREAD, "--odds", "+104", "--cost")
    cache = MemoryCache(clock=odds_api.clock)

    assert check(odds_api, settings, *options, cache=cache) == 0
    assert "at most 2 credits" in capsys.readouterr().out
    assert odds_api.used == 0

    check(odds_api, settings, *options[:-1], cache=cache)
    capsys.readouterr()
    assert check(odds_api, settings, *options, cache=cache) == 0
    assert "costs no credits" in capsys.readouterr().out
    assert odds_api.used == 1


@pytest.mark.usefixtures("rules")
def test_the_stake_goes_by_the_log_named(
    odds_api: FakeOddsApi, settings: Settings, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The log named has an open bet on the game, and the settings' own one has another bet."""
    other = tmp_path / "another log.csv"
    open_bet = bet(id=1, market="h2h", point=None, stake=4.5, event_id=EVENT_ID, kickoff=KICKOFF)
    write_log(other, [open_bet])
    write_log(settings.bets_file, [bet(id=1, stake=5, event_id="another-game")])

    assert check(odds_api, settings, *SPREAD, "--odds", "+108", "--file", str(other)) == 0

    said = capsys.readouterr().out
    assert "Stake: $0.50, because bets on one game share one maximum stake" in said
    assert "1 open bet on this game in your log: #1 " in said
    command = next(line.strip() for line in said.splitlines() if "bets add" in line)
    assert shlex.split(command)[-2:] == ["--file", str(other)]
    assert main(shlex.split(command)[3:], settings=settings, odds=odds_api.client()) == 0
    assert [len(read_log(each)) for each in (other, settings.bets_file)] == [2, 1]


def test_a_bankroll_given_counts_the_open_bets_on_the_game(
    odds_api: FakeOddsApi, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    """Without bankroll rules, which read the log themselves."""
    open_bet = bet(id=1, market="h2h", point=None, stake=4.5, event_id=EVENT_ID, kickoff=KICKOFF)
    write_log(settings.bets_file, [open_bet])
    options = (*SPREAD, "--odds", "+108", "--bankroll", "200", "--max-stake", "5")

    assert check(odds_api, settings, *options) == 0

    assert "Stake: $0.50, because bets on one game share" in capsys.readouterr().out


def test_the_day_given_picks_the_game_checked(
    odds_api: FakeOddsApi, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    def game(event_id: str, kickoff: str, line: float) -> dict[str, Any]:
        books = [book_json(key, key.title(), [spread(line)]) for key in OTHERS]
        return event_json(event_id, commence_time=kickoff, bookmakers=books)

    both = [
        game(EVENT_ID, "2026-12-13T18:00:00Z", -3.0),
        game("a-later-game", "2026-12-20T18:00:00Z", -4.0),
    ]
    odds_api.routes[EVENTS_PATH] = odds_api.routes[ODDS_PATH] = both
    options = (*SPREAD[:-1], "-4", "--odds", "+104", "--kickoff", "2026-12-20")

    assert check(odds_api, settings, *options) == 0

    said = capsys.readouterr().out
    assert said.startswith("Worth a stake: Kansas City Chiefs -4 +104")
    assert "Dallas Cowboys at Kansas City Chiefs, Sun Dec 20, 1:00 PM EST." in said


def test_the_sport_given_is_the_one_read(
    odds_api: FakeOddsApi, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    games = [game | {"sport_key": NBA} for game in odds_api.routes[ODDS_PATH]]
    for path in (EVENTS_PATH, ODDS_PATH):
        odds_api.routes[path.replace(SPORT, NBA)] = games

    assert check(odds_api, settings, *SPREAD, "--odds", "+104", "--sport", NBA) == 0

    assert "Worth a stake: Kansas City Chiefs -3 +104" in capsys.readouterr().out
    assert all(NBA in request for request in odds_api.requests)


@pytest.mark.parametrize("refresh", [False, True])
def test_refresh_reads_the_prices_again(
    odds_api: FakeOddsApi, settings: Settings, monkeypatch: pytest.MonkeyPatch, refresh: bool
) -> None:
    asked: list[bool] = []

    def client(_key: str, **options: Any) -> Any:
        asked.append(options["refresh"])
        return odds_api.client()

    monkeypatch.setattr(cli, "TheOddsApiClient", client)
    options = ["bets", "check", *SPREAD, "--odds", "+104", *(["--refresh"] if refresh else [])]

    assert main(options, settings=settings, pushes=PUSHES) == 0
    assert asked == [refresh]


def test_a_log_that_cannot_be_read_stops_no_check_without_rules(
    odds_api: FakeOddsApi, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    settings.bets_file.write_text("not a bet log\n", encoding="utf-8")

    assert check(odds_api, settings, *SPREAD, "--odds", "+104") == 0

    assert "Your bet log could not be read, so neither this bet" in capsys.readouterr().out


def test_a_history_that_cannot_be_read_is_said_of_a_bet_it_may_be(
    odds_api: FakeOddsApi, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    noted = bet(id=1, book="fanatics", point=-3, event_id=EVENT_ID, notes="a made-up note")
    write_log(settings.bets_file, [noted])
    history_path(settings.bets_file).write_text("not a history\n", encoding="utf-8")

    assert check(odds_api, settings, *SPREAD, "--odds", "+104") == 0

    assert "Your bet log's history could not be read" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("options", "why"),
    [
        ((*SPREAD, "--odds", "105"), "--odds needs its sign, as the app shows it: +105 or -105"),
        ((*SPREAD[:-1], "3", "--odds", "-110"), "a spread's line needs its sign"),
        ((*SPREAD, "--odds", "-110", "--bankroll", "0"), "--bankroll is a number of dollars"),
        ((*SPREAD, "--odds", "-110", "--bankroll", "nan"), "--bankroll is a number of dollars"),
        ((*SPREAD, "--odds", "-110", "--max-stake", "5"), "--max-stake needs --bankroll"),
        ((*SPREAD, "--odds", "-110", "--game", "nobody"), "no listed game has a team called"),
    ],
)
def test_what_cannot_be_checked_is_refused_for_free(
    odds_api: FakeOddsApi,
    settings: Settings,
    capsys: pytest.CaptureFixture[str],
    options: tuple[str, ...],
    why: str,
) -> None:
    assert check(odds_api, settings, *options) == 1

    said = capsys.readouterr()
    assert said.err.startswith("error: ")
    assert why in said.err
    assert said.out == ""
    assert odds_api.used == 0


def test_a_check_needs_a_key(settings: Settings, capsys: pytest.CaptureFixture[str]) -> None:
    keyless = replace(settings, odds_api_key=None)

    assert main(["bets", "check", *SPREAD, "--odds", "+104"], settings=keyless) == 1

    assert "no API key for The Odds API" in capsys.readouterr().err
