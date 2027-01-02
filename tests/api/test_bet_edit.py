"""Correcting a bet's details from the web app, over made-up games and bets.

The answer is checked against what `sportstools bets edit` prints for the same bet at the
same moment, because the web app must say what the terminal says. No test reads a real file
or calls The Odds API: the log and its history are in the test's own folder, and the games
come from a stand-in that counts each request it gets.
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from sportstools import cli
from sportstools.api.engine import Engine
from sportstools.api.reports import EDIT_FORM, EditIn
from sportstools.bets.commands import OPTIONS
from sportstools.bets.history import history_path, read_history
from sportstools.bets.log import read_log, write_log
from sportstools.bets.steps import COMMANDS
from sportstools.cli import main
from sportstools.config import Settings
from sportstools.promos.models import PENNSYLVANIA
from sportstools.sleeper.cache import MemoryCache
from tests.api.builders import FROM_APP, Recorder, make_client, make_engine, make_settings
from tests.bets.builders import bet, settled
from tests.odds.fakes import API_KEY, FakeOddsApi, standard_odds_api

# The Thursday before the fake games, which kick off on Sunday at 1:00 PM Eastern, half an
# hour before they kick off, that Sunday's evening, once they have ended, and the Monday
# morning after, when a result picked wrong is noticed.
THURSDAY = datetime(2026, 12, 10, 16, 0, tzinfo=PENNSYLVANIA)
SUNDAY = datetime(2026, 12, 13, 12, 30, tzinfo=PENNSYLVANIA)
SUNDAY_EVENING = datetime(2026, 12, 13, 16, 20, tzinfo=PENNSYLVANIA)
MONDAY = datetime(2026, 12, 14, 9, 15, tzinfo=PENNSYLVANIA)

BETS = "/api/bets"
MONEYLINE = {"book": "fanduel", "game": "chiefs", "market": "h2h", "pick": "cowboys"}
SPREAD = {"book": "draftkings", "game": "kansas", "market": "spreads", "pick": "chiefs"}
WHY = "typed it wrong"
PROP = {"market": "player_pass_yds", "selection": "Over", "point": 250.5, "player": "A Name"}


@pytest.fixture
def odds_api() -> FakeOddsApi:
    fake = standard_odds_api()
    fake.now = THURSDAY.timestamp()
    return fake


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return make_settings(tmp_path, odds_api_key=API_KEY)


@pytest.fixture
def engine(recorder: Recorder, settings: Settings, odds_api: FakeOddsApi) -> Engine:
    recorder.now = THURSDAY
    prices = MemoryCache(clock=odds_api.clock)
    return make_engine(
        recorder, settings, prices=prices, odds=lambda cache: odds_api.client(cache=cache)
    )


@pytest.fixture
def at(recorder: Recorder, odds_api: FakeOddsApi) -> Callable[[datetime], None]:
    """Moves the engine, the command line and the stand-in for The Odds API to a moment."""

    def move(moment: datetime) -> None:
        recorder.now = moment
        odds_api.now = moment.timestamp()

    return move


@pytest.fixture
def command_line(
    monkeypatch: pytest.MonkeyPatch,
    recorder: Recorder,
    settings: Settings,
    odds_api: FakeOddsApi,
    capsys: pytest.CaptureFixture[str],
) -> Callable[..., tuple[int, list[str]]]:
    """Runs `sportstools bets` at the engine's moment, on the same log and the same games,
    and gives its exit code and what it printed, line by line, or what it said was wrong."""
    monkeypatch.setattr(cli, "current_time", lambda: recorder.now)

    def run(*argv: str) -> tuple[int, list[str]]:
        capsys.readouterr()
        code = main(["bets", *argv], settings=settings, odds=odds_api.client())
        out, err = capsys.readouterr()
        return code, (out or err).splitlines()

    return run


@pytest.fixture
def client(engine: Engine) -> TestClient:
    """The service, with a moneyline at FanDuel and a spread at DraftKings on the first
    fake game in its log."""
    client = make_client(engine)
    spread = SPREAD | {"point": -6.5, "odds": -105, "stake": 20}
    for placed in (MONEYLINE | {"odds": 180, "stake": 10}, spread):
        added = client.post(BETS, json=placed, headers=FROM_APP)
        assert added.status_code == 200
    return client


def flat(items: list[dict[str, Any]], depth: int = 0) -> list[str]:
    """Every line of an outline, indented as the command line prints it."""
    return [
        line
        for item in items
        for line in ("    " * depth + item["text"], *flat(item["items"], depth + 1))
    ]


def shown(client: TestClient) -> dict[int, str]:
    """Each bet on the Bets page by its number, with the version the page shows."""
    page = client.get(BETS).json()
    return {item["id"]: item["version"] for item in page["bets"]}


def details(client: TestClient) -> dict[int, dict[str, Any]]:
    """What the page's form for each bet starts from, by the bet's number."""
    return {item["id"]: item["details"] for item in client.get(BETS).json()["bets"]}


def edit(client: TestClient, bet_id: int, **values: Any) -> Any:
    """Corrects a bet as the Bets page shows it now."""
    body = {"version": shown(client)[bet_id]} | values
    return client.post(f"{BETS}/{bet_id}/edit", json=body, headers=FROM_APP)


def test_a_bet_is_corrected_in_the_command_line_s_words_and_its_earlier_row_kept(
    client: TestClient,
    settings: Settings,
    at: Callable[[datetime], None],
    command_line: Callable[..., tuple[int, list[str]]],
) -> None:
    logged = read_log(settings.bets_file)
    at(SUNDAY)

    response = edit(client, 1, odds=150, stake=25, note=" Made up ", reason="  typed it   wrong ")

    assert response.status_code == 200
    lines = flat(response.json()["lines"])
    history = history_path(settings.bets_file)
    assert lines == [
        "Corrected bet #1: Dallas Cowboys moneyline +150 at FanDuel, $25.00",
        "    Odds: +150, in place of +180.",
        "    Stake: $25.00, in place of $10.00.",
        "    Note: Made up, in place of none.",
        f'Its earlier row is kept in {history}, with when it was changed and why: "{WHY}".',
    ]
    first, second = read_log(settings.bets_file)
    assert (first.odds, first.stake, first.notes, first.placed) == (150, 25, "Made up", THURSDAY)
    assert second == logged[1]
    assert [
        (change.changed, change.change, change.reason, change.bet)
        for change in read_history(settings.bets_file)
    ] == [(SUNDAY, "corrected", WHY, logged[0])]

    # The command line says the same of the same bet, corrected in the same log.
    history.unlink()
    write_log(settings.bets_file, logged)
    printed = command_line(
        *("edit", "1", "--odds", "150", "--stake", "25", "--note", "Made up", "--reason", WHY)
    )
    assert printed == (0, lines)


def test_a_bet_at_betmgm_is_logged_corrected_settled_and_counted_as_at_any_other_book(
    client: TestClient,
    settings: Settings,
    at: Callable[[datetime], None],
    command_line: Callable[..., tuple[int, list[str]]],
) -> None:
    at_betmgm = MONEYLINE | {"book": "betmgm", "odds": 185, "stake": 10}
    terms = ("--game", "chiefs", "--market", "h2h", "--pick", "cowboys")

    added = client.post(BETS, json=at_betmgm, headers=FROM_APP)
    printed, _ = command_line("add", "--book", "betmgm", *terms, "--odds", "190", "--stake", "5")
    page = client.get(BETS).json()

    assert (added.status_code, printed) == (200, 0)
    assert [each.book for each in read_log(settings.bets_file)[2:]] == ["betmgm", "betmgm"]
    shown = next(each for each in page["bets"] if each["id"] == 3)
    assert shown["details"]["book"] == "betmgm"

    # Away and back again, in the web app and on the command line.
    for book in ("draftkings", "betmgm"):
        changed = edit(client, 3, book=book)
        assert changed.status_code == 200
        assert read_log(settings.bets_file)[2].book == book
    for book in ("fanduel", "betmgm"):
        code, _ = command_line("edit", "3", "--book", book)
        assert code == 0
        assert read_log(settings.bets_file)[2].book == book

    at(SUNDAY_EVENING)
    settled_code, _ = command_line("settle", "3", "lost")
    _, results = command_line("report")
    _, year = command_line("summary", "--year", "2026")
    assert settled_code == 0
    assert any(line.startswith("  BetMGM: 1 bet, $10.00 staked") for line in results)
    assert any(line.startswith("BetMGM: 1 settled") for line in year)


def test_a_bet_at_fanatics_is_logged_corrected_settled_and_counted_with_no_closing_price(
    client: TestClient,
    settings: Settings,
    at: Callable[[datetime], None],
    command_line: Callable[..., tuple[int, list[str]]],
) -> None:
    never = "It will not get a closing price: no prices are read at Fanatics."
    at_fanatics = MONEYLINE | {"book": "fanatics", "odds": 185, "stake": 10}

    added = client.post(BETS, json=at_fanatics, headers=FROM_APP)
    page = client.get(BETS).json()

    assert added.status_code == 200
    assert flat(added.json()["lines"])[-1] == never
    shown = next(each for each in page["bets"] if each["id"] == 3)
    assert shown["details"]["book"] == "fanatics"

    # Away and back again, in the web app and on the command line.
    for book in ("draftkings", "fanatics"):
        changed = edit(client, 3, book=book)
        assert changed.status_code == 200
        assert read_log(settings.bets_file)[2].book == book
    for book in ("betmgm", "fanatics"):
        code, _ = command_line("edit", "3", "--book", book)
        assert code == 0
        assert read_log(settings.bets_file)[2].book == book

    # The other two are due, and it is not.
    at(SUNDAY)
    due = client.get(BETS).json()["closing"]["lines"][0]
    assert due == "Kicking off in the next 60 minutes: bet #1 and bet #2."

    at(SUNDAY_EVENING)
    settled_code, _ = command_line("settle", "3", "won")
    _, results = command_line("report")
    _, year = command_line("summary", "--year", "2026")
    assert settled_code == 0
    assert "  Fanatics: 1 bet, $10.00 staked, profit +$18.50, a return of +185.0%" in results
    assert "  Left out: 1 bet at Fanatics, where no prices are read." in results
    assert any(line.startswith("Fanatics: 1 settled") for line in year)


def test_the_form_starts_from_each_bet_s_details_as_the_log_writes_them(
    client: TestClient, settings: Settings
) -> None:
    prop = {
        "market": "player_pass_yds",
        "selection": "Over",
        "point": 250.5,
        "player": "Quinn Backer",
        "boost": 50,
        "boost_cap": 10,
        "stake": 1000,
        "bonus_bet": True,
        "notes": "Made up",
        # The evening in Eastern time, and the next day in UTC.
        "placed": "2026-12-11T01:05:42+00:00",
    }
    parlay = {"market": "parlay", "selection": "Two teams", "point": None, "leg_count": 2}
    write_log(
        settings.bets_file,
        [
            bet(id=1, **prop),
            bet(id=2, market="h2h", point=None, odds=150),
            bet(id=3, **parlay, event_id=None),
            bet(id=4, book="draftkings"),
        ],
    )

    shown_as = details(client)

    assert shown_as[1] == {
        "book": "fanduel",
        "pick": "Over",
        "player": "Quinn Backer",
        "point": "250.5",
        "odds": "-110",
        "stake": "1000.00",
        "boost": "50",
        "boost_cap": "10.00",
        "bonus_bet": True,
        "placed_day": "2026-12-10",
        "placed_time": "20:05",
        "note": "Made up",
        "takes_player": True,
        "takes_line": True,
        "closing": None,
    }
    assert {key: shown_as[2][key] for key in ("player", "point", "odds", "boost", "note")} == {
        "player": "",
        "point": "",
        "odds": "+150",
        "boost": "",
        "note": "",
    }
    # A moneyline has no line, a bet on a team no player, and a parlay neither of its own.
    assert {
        number: (each["takes_player"], each["takes_line"]) for number, each in shown_as.items()
    } == {1: (True, True), 2: (False, False), 3: (False, False), 4: (False, True)}


def test_the_form_starts_from_the_book_and_the_eastern_time_a_bet_was_placed(
    client: TestClient, settings: Settings
) -> None:
    write_log(settings.bets_file, [bet(book="draftkings")])
    # As a log edited by hand can have it: 9 PM on the 10th in UTC is 4 PM in Eastern time.
    log = settings.bets_file.read_text(encoding="utf-8")
    in_utc = log.replace("2026-12-10T16:00:00-05:00", "2026-12-10T21:00:00+00:00")
    settings.bets_file.write_text(in_utc, encoding="utf-8")

    shown_as = details(client)[1]

    assert in_utc != log
    assert shown_as["book"] == "draftkings"
    assert (shown_as["placed_day"], shown_as["placed_time"]) == ("2026-12-10", "16:00")


@pytest.mark.parametrize(
    ("logged", "hint"),
    [
        (
            {"event_id": None, "kickoff": None},
            "It will not get a closing price until it is matched to its game. Match it below.",
        ),
        (
            {"event_id": None, "kickoff": None, "market": "parlay", "point": None},
            "It can get a closing price once each leg is matched to its game. Match them one at a "
            "time below. A parlay with two legs on one game gets none, but its legs still say "
            "which games it counts on.",
        ),
    ],
    ids=["a bet", "a parlay"],
)
def test_a_price_cleared_names_the_forms_below_that_let_the_bet_get_one(
    client: TestClient, settings: Settings, logged: dict[str, Any], hint: str
) -> None:
    write_log(settings.bets_file, [bet(**logged, closing_odds=-115, closing_seen=THURSDAY)])

    response = edit(client, 1, book="draftkings")

    assert response.status_code == 200
    assert flat(response.json()["lines"])[-2].endswith(hint)


def test_only_the_details_given_change_and_one_given_as_null_is_taken_out(
    client: TestClient, settings: Settings
) -> None:
    prop = {"market": "player_pass_yds", "selection": "Over", "point": 250.5}
    write_log(
        settings.bets_file,
        [bet(**prop, player="Quinn Backer", boost=50, boost_cap=10, notes="Made up")],
    )
    (before,) = read_log(settings.bets_file)

    cleared = edit(client, 1, boost=None, boost_cap=None, player=None, note=None)
    (after,) = read_log(settings.bets_file)
    named = edit(client, 1, player="Quinn Backer", bonus_bet=True, placed="2026-12-09T20:15")

    assert (cleared.status_code, named.status_code) == (200, 200)
    left = {"boost": None, "boost_cap": None, "player": None, "notes": ""}
    assert after == before.model_copy(update=left)
    # The answer names the page's own form for the player it now lacks.
    assert flat(cleared.json()["lines"])[-2] == (
        "It will not get a closing price until its player is named. Name it below."
    )
    (last,) = read_log(settings.bets_file)
    assert (last.player, last.bonus_bet, last.point) == ("Quinn Backer", True, 250.5)
    assert last.placed == datetime(2026, 12, 9, 20, 15, tzinfo=PENNSYLVANIA)


def test_a_boost_taken_out_takes_its_cap_with_it_as_on_the_command_line(
    client: TestClient, settings: Settings, command_line: Callable[..., tuple[int, list[str]]]
) -> None:
    boosted = [bet(boost=50, boost_cap=10)]
    write_log(settings.bets_file, boosted)

    # The page sends only the box emptied.
    with_a_cap = edit(client, 1, boost=None, boost_cap=5)
    response = edit(client, 1, boost=None)
    (after,) = read_log(settings.bets_file)
    write_log(settings.bets_file, boosted)
    code, printed = command_line("edit", "1", "--clear", "boost")

    assert (with_a_cap.status_code, response.status_code, code) == (409, 200, 0)
    assert with_a_cap.json()["detail"].endswith("A boost cap needs a profit boost.")
    assert (after.boost, after.boost_cap) == (None, None)
    assert flat(response.json()["lines"]) == printed


def test_a_correction_with_nothing_changed_leaves_the_log_as_it_is(
    client: TestClient, settings: Settings
) -> None:
    log = settings.bets_file.read_bytes()

    responses = [edit(client, 1), edit(client, 1, odds=180, stake=10)]

    said = (
        "Bet #1 reads that way already, so nothing was changed: Dallas Cowboys moneyline +180 "
        "at FanDuel, $10.00"
    )
    assert [flat(response.json()["lines"]) for response in responses] == [[said]] * 2
    assert settings.bets_file.read_bytes() == log
    assert not history_path(settings.bets_file).exists()


# A reason left out of the request is blank, as the page's box is when nothing is typed in it.
@pytest.mark.parametrize("reason", [{}, {"reason": "   "}])
def test_a_settled_bet_is_not_corrected_without_a_reason(
    client: TestClient,
    settings: Settings,
    reason: dict[str, str],
) -> None:
    write_log(settings.bets_file, [settled("won")])
    log = settings.bets_file.read_bytes()

    refused = edit(client, 1, stake=30, **reason)
    unchanged = settings.bets_file.read_bytes()
    corrected = edit(client, 1, stake=30, reason=WHY)

    assert (refused.status_code, corrected.status_code) == (409, 200)
    assert refused.json() == {
        "detail": (
            "Give the reason bet #1 is corrected, such as typed it wrong. It is kept with the "
            "bet's earlier row."
        )
    }
    assert unchanged == log
    assert flat(corrected.json()["lines"])[2] == "    It won $27.27. Before, it won $18.18."


CHANGES = "Changing the book or pick clears its closing price, which "
# What a main spread's or total's ends with, and a prop's starts with.
KEEPS = (
    " Correcting the line keeps it, since the book lists one closing line for each side of a "
    "main spread or total."
)
PROP_CHANGES = (
    "Changing the book, pick or line, or naming another player, clears its closing price, which "
)
# Said while a price could be read again, of the book where none is.
UNREAD = " A bet moved to Fanatics gets none: no prices are read there."


def test_the_page_says_what_a_correction_does_to_a_closing_price_before_it_is_made(
    client: TestClient, settings: Settings, at: Callable[[datetime], None]
) -> None:
    close = {"closing_odds": -115, "closing_point": -6.5, "closing_seen": SUNDAY}
    leg = {
        "event": "A game",
        "event_id": "one",
        "kickoff": "2026-12-13T13:00",
        "market": "h2h",
        "selection": "Chiefs",
        "closing_odds": -120,
        "closing_seen": SUNDAY,
    }
    late = leg | {"event_id": "two", "kickoff": "2026-12-13T20:20", "closing_odds": 150}
    parlay = {"market": "parlay", "point": None, "event_id": None, "leg_count": 2}
    write_log(
        settings.bets_file,
        [
            bet(id=1),
            bet(id=2, **close),
            settled("won", id=3, **close),
            bet(id=4, **parlay, legs=[leg, late]),
            # A price no read could give again: one imported for a bet not matched to its
            # game, and a leg's on a same-game parlay.
            bet(id=5, **(close | {"event_id": None})),
            bet(id=6, **parlay, legs=[leg, leg]),
            # An imported parlay's own, with no leg that has one.
            bet(id=7, **parlay, closing_odds=250, closing_seen=THURSDAY),
            # A prop's is read at the line nearest its own, so its line counts.
            bet(id=8, **PROP, **(close | {"closing_point": 250.5})),
        ],
    )
    at(SUNDAY)
    before = details(client)
    at(SUNDAY_EVENING)
    after = details(client)

    assert {number: each["closing"] for number, each in before.items()} == {
        1: None,
        2: f"{CHANGES}can be read again until the game kicks off.{UNREAD}{KEEPS}",
        3: f"{CHANGES}cannot be read again: the bet has settled.{KEEPS}",
        4: (
            "Changing the book clears its legs' closing prices, which can be read again until "
            f"a leg's game kicks off.{UNREAD}"
        ),
        5: f"{CHANGES}cannot be read again as the bet is logged.{KEEPS}",
        6: (
            "Changing the book clears its legs' closing prices, which cannot be read again as "
            "the bet is logged."
        ),
        7: (
            "Changing the book clears its closing price, which cannot be read again as the bet is "
            "logged."
        ),
        8: f"{PROP_CHANGES}can be read again until the game kicks off.{UNREAD}",
    }
    assert {number: each["closing"] for number, each in after.items()} == {
        1: None,
        2: f"{CHANGES}cannot be read again: the game has kicked off.{KEEPS}",
        3: before[3]["closing"],
        4: (
            "Changing the book clears its legs' closing prices, which cannot be read again: a "
            "leg's game has kicked off."
        ),
        5: f"{CHANGES}cannot be read again: the game has kicked off.{KEEPS}",
        6: after[4]["closing"],
        7: before[7]["closing"],
        8: f"{PROP_CHANGES}cannot be read again: the game has kicked off.",
    }


def test_a_closing_price_cleared_names_the_page_s_button_to_read_it_again(
    client: TestClient, settings: Settings, command_line: Callable[..., tuple[int, list[str]]]
) -> None:
    close = {"closing_odds": -115, "closing_point": -6.5, "closing_seen": THURSDAY}
    write_log(settings.bets_file, [bet(**close)])

    response = edit(client, 1, pick="Dallas Cowboys")

    (_, pick, closing, _) = flat(response.json()["lines"])
    assert pick == "    Pick: Dallas Cowboys, in place of Kansas City Chiefs."
    assert closing == (
        "Its closing price was cleared, since it was read for the bet as it was. Press Read "
        "closing prices within an hour of kickoff to read its closing price."
    )
    write_log(settings.bets_file, [bet(**close)])
    _, printed = command_line("edit", "1", "--pick", "Dallas Cowboys")
    assert printed[2] == closing.replace(EDIT_FORM.steps.close, COMMANDS.close)


TWO_LEGS = {"market": "parlay", "point": None, "event_id": None, "leg_count": 2}


@pytest.mark.parametrize(
    ("logged", "asks"),
    [
        (
            {"event_id": None},
            "Match it to its game all the same below, so exposure and your stake limits count it "
            "there.",
        ),
        (
            TWO_LEGS,
            "Match each leg to its game all the same, one at a time below, so exposure and your "
            "stake limits count all its games.",
        ),
        (
            PROP | {"player": None},
            "Name its player all the same below, so exposure counts it on the player.",
        ),
    ],
    ids=["a bet", "a parlay", "a prop"],
)
def test_a_bet_moved_to_fanatics_is_told_which_form_below_matches_it_all_the_same(
    client: TestClient, settings: Settings, logged: dict[str, Any], asks: str
) -> None:
    write_log(settings.bets_file, [bet(**logged)])

    response = edit(client, 1, book="fanatics")

    assert (f"It will not get a closing price: no prices are read at Fanatics. {asks}") in flat(
        response.json()["lines"]
    )


def test_the_page_says_that_an_imported_closing_price_at_fanatics_is_not_read_again_there(
    client: TestClient, settings: Settings, at: Callable[[datetime], None]
) -> None:
    close = {"closing_odds": -115, "closing_point": -6.5, "closing_seen": THURSDAY}
    write_log(settings.bets_file, [bet(**close, book="fanatics")])

    before = details(client)[1]["closing"]
    moved = flat(edit(client, 1, book="fanduel").json()["lines"])

    assert before == f"{CHANGES}cannot be read again while the bet is at Fanatics.{KEEPS}"
    # At FanDuel one can be read.
    assert moved[2] == (
        "Its closing price was cleared, since it was read for the bet as it was. Press Read "
        "closing prices within an hour of kickoff to read its closing price."
    )


@pytest.mark.parametrize(
    ("logged", "line"),
    [
        ({}, -3.5),
        ({"market": "totals", "selection": "Over", "point": 4.5}, 44.5),
        ({"market": "alternate_spreads", "point": -9.5}, -10.5),
        (PROP, 249.5),
    ],
    ids=["main spread", "main total", "alternate spread", "prop"],
)
def test_a_line_corrected_keeps_a_main_line_s_closing_price_alone(
    client: TestClient,
    settings: Settings,
    command_line: Callable[..., tuple[int, list[str]]],
    logged: dict[str, Any],
    line: float,
) -> None:
    close = {"closing_odds": -115, "closing_point": logged.get("point", -6.5)}
    logged_bet = bet(**logged, **close, closing_seen=THURSDAY)
    write_log(settings.bets_file, [logged_bet])

    response = edit(client, 1, point=line)
    (after,) = read_log(settings.bets_file)

    said = flat(response.json()["lines"])[2]
    # The book lists one line for each side of a main spread or total, read whatever the
    # bet's, but an alternate line's price is read at its own, and a prop's at the nearest.
    if logged_bet.market in {"spreads", "totals"}:
        assert said == (
            "Its closing price is kept, since the book lists one closing line for each side of a "
            "main spread or total: the line as corrected is compared with it."
        )
        assert after == logged_bet.model_copy(update={"point": line})
    else:
        assert said.startswith("Its closing price was cleared, since it was read for the bet ")
        assert (after.point, after.closing_odds, after.closing_seen) == (line, None, None)
    write_log(settings.bets_file, [logged_bet])
    _, printed = command_line("edit", "1", "--point", f"{line:g}")
    assert printed[2] == said.replace(EDIT_FORM.steps.close_props, COMMANDS.close_props)


def test_a_main_spread_s_line_emptied_keeps_its_closing_price_and_says_so(
    client: TestClient, settings: Settings, command_line: Callable[..., tuple[int, list[str]]]
) -> None:
    # Imported with its close, and not matched to its game, so it can go without its line.
    close = {"closing_odds": -115, "closing_point": -6.5, "closing_seen": THURSDAY}
    unmatched = {"event_id": None, "kickoff": None, **close}
    write_log(settings.bets_file, [bet(**unmatched)])

    response = edit(client, 1, point=None)
    (after,) = read_log(settings.bets_file)

    (_, line, closing, _) = flat(response.json()["lines"])
    assert line == "    Line: none, in place of -6.5."
    assert closing == (
        "Its closing price is kept, since the book lists one closing line for each side of a main "
        "spread or total, but the bet has no closing-line value until it has its line again."
    )
    assert (after.point, after.closing_odds, after.closing_point) == (None, -115, -6.5)
    write_log(settings.bets_file, [bet(**unmatched)])
    _, printed = command_line("edit", "1", "--clear", "point")
    assert printed[2] == closing


@dataclass(frozen=True)
class Refusal:
    """A correction of bet #2, and how what is said against it ends, on the page and at the
    command line."""

    values: dict[str, Any]
    page: str
    options: tuple[str, ...]
    printed: str


@pytest.mark.parametrize(
    "refusal",
    [
        Refusal(
            {"point": None},
            "Fill in Line, such as -6.5.",
            ("--clear", "point"),
            "Add --point, such as --point -6.5.",
        ),
        Refusal(
            {"placed": None},
            "Fill in Day placed: a bet has the time it was placed",
            ("--placed", ""),
            "fill in --placed: a bet has the time it was placed",
        ),
        Refusal(
            {"placed": "19:42"},
            "Time placed needs its day: fill in Day placed too.",
            ("--placed", "19:42"),
            "--placed: 19:42 is not a date or a time, such as 2026-12-13T13:00",
        ),
        Refusal(
            {"placed": "2026-12-13T13:30"},
            "at a time still to come, so it was left as it was. Correct Day placed.",
            ("--placed", "2026-12-13T13:30"),
            "at a time still to come, so it was left as it was. Correct --placed.",
        ),
        Refusal(
            {"odds": None}, "The bet needs its odds.", ("--odds", "50"), "at most -100, not 50.0."
        ),
        Refusal(
            {"boost_cap": 5},
            "A boost cap needs a profit boost.",
            ("--boost-cap", "5"),
            "A boost cap needs a profit boost.",
        ),
    ],
    ids=["line", "no day placed", "a time alone", "a time to come", "odds", "cap"],
)
def test_a_refusal_names_the_form_s_boxes_where_the_command_line_names_its_options(
    client: TestClient,
    settings: Settings,
    command_line: Callable[..., tuple[int, list[str]]],
    refusal: Refusal,
) -> None:
    log = settings.bets_file.read_bytes()

    response = edit(client, 2, **refusal.values)
    code, said = command_line("edit", "2", *refusal.options)

    assert (response.status_code, code) == (409, 1)
    assert response.json()["detail"].endswith(refusal.page)
    assert said[-1].endswith(refusal.printed)
    assert settings.bets_file.read_bytes() == log
    assert not history_path(settings.bets_file).exists()


@pytest.mark.parametrize(
    ("values", "problem"),
    [
        ({"odds": "twenty"}, "The odds are a number, such as -110 or +150."),
        ({"stake": "ten"}, "The stake is a number of dollars, more than 0."),
        ({"book": "betrivers"}, "The book is FanDuel, DraftKings, BetMGM or Fanatics."),
        ({"pick": "  "}, "The bet needs its pick."),
        # What a correction cannot change: the bet is removed and added again.
        ({"market": "totals"}, "market: Extra inputs are not permitted"),
        ({"event": "Another game"}, "event: Extra inputs are not permitted"),
        ({"result": "won"}, "result: Extra inputs are not permitted"),
    ],
)
def test_a_correction_with_a_value_wrong_or_extra_is_refused_in_plain_words(
    client: TestClient, settings: Settings, values: dict[str, Any], problem: str
) -> None:
    log = settings.bets_file.read_bytes()

    response = edit(client, 1, **values)

    assert response.status_code == 422
    assert response.json() == {"detail": f"The bet cannot be saved:\n  {problem}"}
    assert settings.bets_file.read_bytes() == log


TYPO = (
    "Odds of +1,500,000 are past the limit of -100,000 or +100,000, so they are taken to be a typo."
)


def test_odds_corrected_past_the_limit_are_refused_in_the_command_line_s_words(
    client: TestClient, settings: Settings, command_line: Callable[..., tuple[int, list[str]]]
) -> None:
    log = settings.bets_file.read_bytes()

    response = edit(client, 1, odds=1_500_000)
    code, said = command_line("edit", "1", "--odds", "+1500000")

    assert (response.status_code, code) == (409, 1)
    assert response.json() == {"detail": f"The bet cannot be saved:\n  {TYPO}"}
    assert said == ["error: the bet cannot be saved:", f"  {TYPO}"]
    assert settings.bets_file.read_bytes() == log
    assert not history_path(settings.bets_file).exists()


def test_a_bet_in_the_log_past_the_odds_limit_is_shown_and_keeps_them_through_a_correction(
    client: TestClient, settings: Settings
) -> None:
    # Logged before odds past the limit were refused, as a slip for +150.
    write_log(settings.bets_file, [bet(market="h2h", point=None, odds=1_500_000)])

    odds = details(client)[1]["odds"]
    restaked = edit(client, 1, stake=25)
    moved = edit(client, 1, odds=1_600_000)
    fixed = edit(client, 1, odds=150)

    assert odds == "+1500000"
    assert (restaked.status_code, moved.status_code, fixed.status_code) == (200, 409, 200)
    assert flat(restaked.json()["lines"])[1] == "    Stake: $25.00, in place of $20.00."
    assert "Odds of +1,600,000 are past the limit" in moved.json()["detail"]
    assert flat(fixed.json()["lines"])[1] == "    Odds: +150, in place of +1.5e+06."
    # The earlier rows kept, before the stake and then the odds were corrected.
    earlier = [change.bet for change in read_history(settings.bets_file)]
    assert [(row.odds, row.stake) for row in earlier] == [(1_500_000, 20), (1_500_000, 25)]
    assert read_log(settings.bets_file)[0].odds == 150


# What changes a bet behind a page that showed it: settling it, keeping the closing price
# read for it, as `bets close --watch` does on the server, or correcting it.
BEHIND_THE_PAGE: dict[str, tuple[datetime, tuple[str, ...]]] = {
    "settled": (SUNDAY_EVENING, ("settle", "1", "lost")),
    "closing price kept": (SUNDAY, ("close",)),
    "corrected": (SUNDAY, ("edit", "1", "--stake", "12")),
}


@pytest.mark.parametrize("change", list(BEHIND_THE_PAGE))
def test_a_bet_changed_after_the_page_loaded_is_not_corrected(
    client: TestClient,
    settings: Settings,
    at: Callable[[datetime], None],
    command_line: Callable[..., tuple[int, list[str]]],
    change: str,
) -> None:
    versions = shown(client)
    moment, argv = BEHIND_THE_PAGE[change]
    at(moment)
    changed, _ = command_line(*argv)
    log = settings.bets_file.read_bytes()
    body = {"version": versions[1], "odds": 150, "reason": WHY}

    response = client.post(f"{BETS}/1/edit", json=body, headers=FROM_APP)

    assert (changed, response.status_code) == (0, 409)
    assert response.json() == {
        "detail": (
            "Bet #1 changed after the page showed it, so it was not corrected. It now shows as "
            "it is: correct it again if it still needs it."
        )
    }
    assert settings.bets_file.read_bytes() == log
    # The page loaded again shows the bet as it is, and corrects it.
    again = edit(client, 1, odds=150, reason=WHY)
    assert again.status_code == 200
    assert read_log(settings.bets_file)[0].odds == 150


def test_only_the_web_app_can_correct_a_bet(client: TestClient, settings: Settings) -> None:
    log = settings.bets_file.read_bytes()
    body = {"version": shown(client)[1], "stake": 25}

    response = client.post(f"{BETS}/1/edit", json=body)

    assert response.status_code == 403
    assert settings.bets_file.read_bytes() == log


# The Correct bet form, whose boxes the page's refusals name.
FORM = Path(__file__).parents[2] / "web" / "src" / "CorrectBet.tsx"


def test_the_boxes_a_refusal_names_are_on_the_correct_bet_form() -> None:
    form = FORM.read_text(encoding="utf-8")

    for box in ("Line", EDIT_FORM.placed.name, EDIT_FORM.placed.time):
        assert f'label="{box}"' in form
    # The page's steps and hints call the form by its button's name.
    assert "Correct bet {betId}" in form
    assert EDIT_FORM.steps.correct.startswith("Correct bet")
    # The form sends no field the service does not take, and each it takes is an option's.
    taken = set(EditIn.model_fields) - {"version", "reason"}
    assert taken == {
        *("book", "pick", "player", "point", "odds", "stake", "boost", "boost_cap"),
        *("bonus_bet", "placed", "note"),
    }
    assert [name for name in sorted(taken) if f"    {name}:" not in form] == []
    assert OPTIONS.steps.correct == "`sportstools bets edit`"
