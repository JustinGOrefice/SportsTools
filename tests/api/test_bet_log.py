"""Adding and settling bets from the web app, over made-up games and bets.

Each answer is checked against what `sportstools bets add` or `bets settle` prints at the
same moment, because the web app must say what the terminal says. No test reads a real
file or calls The Odds API: the log is in the test's own folder, and the games come from
a stand-in that counts each request it gets.
"""

import re
import shlex
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from sportstools import cli
from sportstools.api.engine import Engine
from sportstools.api.login import NOT_LOGGED_IN
from sportstools.bets.log import read_log
from sportstools.cli import main
from sportstools.config import Settings
from sportstools.promos.models import PENNSYLVANIA
from sportstools.sleeper.cache import MemoryCache
from tests.api.builders import (
    FROM_APP,
    Recorder,
    log_in,
    make_client,
    make_engine,
    make_settings,
    network_client,
)
from tests.odds.fakes import (
    API_KEY,
    EVENT_ID,
    EVENTS_PATH,
    OTHER_EVENT_ID,
    FakeOddsApi,
    event_json,
    standard_odds_api,
)

# The Thursday before the fake games, which kick off on Sunday at 1:00 PM Eastern.
THURSDAY = datetime(2026, 12, 10, 16, 0, tzinfo=PENNSYLVANIA)
SUNDAY_EVENING = datetime(2026, 12, 13, 16, 20, tzinfo=PENNSYLVANIA)

BETS = "/api/bets"
MONEYLINE = {"book": "fanduel", "game": "chiefs", "market": "h2h", "pick": "cowboys"}
SPREAD = {"book": "draftkings", "game": "kansas", "market": "spreads", "pick": "chiefs"}
RULES = "budget = 100\nmax_stake = 15\nloss_limit = 50\n"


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
def client(engine: Engine) -> TestClient:
    return make_client(engine)


@pytest.fixture
def command_line(
    monkeypatch: pytest.MonkeyPatch,
    recorder: Recorder,
    settings: Settings,
    odds_api: FakeOddsApi,
    capsys: pytest.CaptureFixture[str],
) -> Callable[..., list[str]]:
    """Runs `sportstools bets` at the engine's moment, on the same log and the same games."""
    monkeypatch.setattr(cli, "current_time", lambda: recorder.now)

    def run(*argv: str) -> list[str]:
        capsys.readouterr()
        assert main(["bets", *argv], settings=settings, odds=odds_api.client()) == 0
        return capsys.readouterr().out.splitlines()

    return run


def flat(items: list[dict[str, Any]], depth: int = 0) -> list[str]:
    """Every line of an outline, indented as the command line prints it."""
    return [
        line
        for item in items
        for line in ("    " * depth + item["text"], *flat(item["items"], depth + 1))
    ]


def add(client: TestClient, **values: Any) -> Any:
    return client.post(BETS, json=values, headers=FROM_APP)


def settle(client: TestClient, bet_id: int, **values: Any) -> Any:
    return client.post(f"{BETS}/{bet_id}/settle", json=values, headers=FROM_APP)


def test_a_bet_on_a_game_is_logged_as_the_command_line_logs_it(
    client: TestClient,
    settings: Settings,
    odds_api: FakeOddsApi,
    command_line: Callable[..., list[str]],
) -> None:
    response = add(client, **MONEYLINE, odds=180, stake=10)

    assert response.status_code == 200
    lines = flat(response.json()["lines"])
    assert lines == [
        "Logged bet #1: Dallas Cowboys moneyline +180 at FanDuel, $10.00",
        "    Dallas Cowboys at Kansas City Chiefs, Sun Dec 13, 1:00 PM EST",
        "Run `sportstools bets close` within an hour of kickoff to read its closing price.",
    ]
    # The list of games is free, and no prices were read.
    assert odds_api.used == 0
    assert [request.partition("?")[0] for request in odds_api.requests] == [EVENTS_PATH]
    (logged,) = read_log(settings.bets_file)
    assert (logged.event_id, logged.selection, logged.placed) == (
        EVENT_ID,
        "Dallas Cowboys",
        THURSDAY,
    )

    settings.bets_file.unlink()
    printed = command_line(
        "add", *("--book", "fanduel", "--game", "chiefs", "--market", "h2h"),
        *("--pick", "cowboys", "--odds", "+180", "--stake", "10"),
    )  # fmt: skip
    assert printed == lines
    assert read_log(settings.bets_file) == [logged]


COLLEGE = "americanfootball_ncaaf"
COLLEGE_EVENTS = f"/sports/{COLLEGE}/events"


def test_a_game_in_another_sport_is_looked_up_in_that_sport_as_with_sport(
    client: TestClient,
    settings: Settings,
    odds_api: FakeOddsApi,
    command_line: Callable[..., list[str]],
) -> None:
    # A made-up college game, listed under its own sport and not among the NFL's.
    odds_api.routes[COLLEGE_EVENTS] = [
        event_json(
            OTHER_EVENT_ID,
            sport_key=COLLEGE,
            sport_title="NCAAF",
            home_team="Synthetic State Owls",
            away_team="Made-up Tech Hawks",
        )
    ]
    bet = {"book": "fanduel", "game": "hawks", "market": "h2h", "pick": "hawks"}
    # The NFL is the default, as with `bets add`, and it has no such team.
    assert add(client, **bet, odds=-120, stake=10).status_code == 409
    odds_api.requests.clear()

    response = add(client, **bet, sport=COLLEGE, odds=-120, stake=10)

    assert response.status_code == 200
    lines = flat(response.json()["lines"])
    assert lines[:2] == [
        "Logged bet #1: Made-up Tech Hawks moneyline -120 at FanDuel, $10.00",
        "    Made-up Tech Hawks at Synthetic State Owls, Sun Dec 13, 1:00 PM EST",
    ]
    assert [request.partition("?")[0] for request in odds_api.requests] == [COLLEGE_EVENTS]
    (logged,) = read_log(settings.bets_file)
    assert (logged.sport, logged.event_id) == (COLLEGE, OTHER_EVENT_ID)

    settings.bets_file.unlink()
    printed = command_line(
        "add", *("--book", "fanduel", "--sport", COLLEGE, "--game", "hawks"),
        *("--market", "h2h", "--pick", "hawks", "--odds", "-120", "--stake", "10"),
    )  # fmt: skip
    assert printed == lines
    assert read_log(settings.bets_file) == [logged]


def test_a_bet_in_your_own_words_reads_nothing_and_keeps_every_field(
    client: TestClient, settings: Settings, odds_api: FakeOddsApi
) -> None:
    response = add(
        client,
        book="fanduel",
        event="Three-leg parlay",
        kickoff="2026-12-13T16:25",
        market="parlay",
        pick="Three legs",
        legs=3,
        odds=595,
        stake=5,
        bonus_bet=True,
        placed="2026-12-09T20:15",
        note="Made up",
    )

    assert response.status_code == 200
    assert flat(response.json()["lines"]) == [
        "Logged bet #1: Three legs (parlay) +595 at FanDuel, $5.00 bonus bet",
        "    Three-leg parlay, Sun Dec 13, 4:25 PM EST",
        (
            "It can get a closing price once each leg is matched to its game with "
            "`sportstools bets leg 1`."
        ),
    ]
    assert odds_api.requests == []
    (bet,) = read_log(settings.bets_file)
    assert (bet.event_id, bet.bonus_bet, bet.notes, bet.leg_count) == (None, True, "Made up", 3)
    assert bet.placed == datetime(2026, 12, 9, 20, 15, tzinfo=PENNSYLVANIA)


def test_each_bet_takes_the_next_number(client: TestClient, settings: Settings) -> None:
    add(client, **MONEYLINE, odds=180, stake=10)

    second = add(client, **SPREAD, point=-6.5, odds=-105, stake=20).json()

    assert flat(second["lines"])[0] == (
        "Logged bet #2: Kansas City Chiefs -6.5 -105 at DraftKings, $20.00"
    )
    assert [bet.id for bet in read_log(settings.bets_file)] == [1, 2]


def test_a_boosted_bet_keeps_its_boost_and_cap(client: TestClient) -> None:
    response = add(client, **MONEYLINE, odds=180, stake=10, boost=50, boost_cap=5)

    assert flat(response.json()["lines"])[0] == (
        "Logged bet #1: Dallas Cowboys moneyline +180 with a 50% profit boost "
        "(at most $5.00 extra) at FanDuel, $10.00 to win $23.00"
    )


def test_a_stake_over_the_bankroll_rules_is_logged_with_the_command_line_s_warning(
    client: TestClient, settings: Settings
) -> None:
    settings.bankroll_file.write_text(RULES, encoding="utf-8")

    response = add(client, **MONEYLINE, odds=180, stake=25)

    assert response.status_code == 200
    assert flat(response.json()["lines"])[-1] == (
        "This stake is over your bankroll rules: the maximum stake allowed $15.00. "
        "It is logged all the same, because the log holds every bet."
    )
    assert len(read_log(settings.bets_file)) == 1


ONE_OF_THEM = (
    "Give the game, as part of a team's name to look it up, or the event in your own "
    "words: one of them"
)


@pytest.mark.parametrize(
    ("values", "problem"),
    [
        ({"game": "chiefs", "event": "A game"}, ONE_OF_THEM),
        ({}, ONE_OF_THEM),
        (
            {"game": "s"},
            "S fits more than one team: Dallas Cowboys, Detroit Lions, Green Bay Packers, "
            "Kansas City Chiefs. Say which.",
        ),
        (
            {"game": "chiefs", "market": "spreads"},
            "A spread, a total or an over or under on a player needs its line. Add --point, "
            "such as --point -6.5.",
        ),
        (
            {"game": "chiefs", "odds": 50},
            "The bet cannot be saved:\n"
            "  odds: American odds are at least +100 or at most -100, not 50.0",
        ),
        (
            {"event": "A game", "boost_cap": 25},
            "The bet cannot be saved:\n  boost_cap caps a boost: give the boost too",
        ),
        (
            {"event": "A game", "kickoff": "soon"},
            "--kickoff: soon is not a date or a time, such as 2026-12-13T13:00",
        ),
    ],
)
def test_a_bet_that_cannot_be_logged_says_why_in_the_command_line_s_words(
    client: TestClient, settings: Settings, values: dict[str, Any], problem: str
) -> None:
    bet = {"book": "fanduel", "market": "h2h", "pick": "chiefs", "odds": 150, "stake": 10}

    response = add(client, **(bet | values))

    assert response.status_code == 409
    assert response.json() == {"detail": problem}
    assert not settings.bets_file.exists()


@pytest.mark.parametrize(
    "values",
    [
        {"book": "betmgm"},
        {"sport": " "},
        {"stake": None},
        {"pick": ""},
        {"pick": "   "},
        {"legs": 1},
        {"surprise": 1},
    ],
)
def test_a_bet_with_a_value_wrong_missing_or_extra_is_refused(
    client: TestClient, settings: Settings, values: dict[str, Any]
) -> None:
    bet = {"event": "A game", "book": "fanduel", "market": "h2h", "pick": "chiefs"}

    response = add(client, **(bet | {"odds": 150, "stake": 10} | values))

    assert response.status_code == 422
    assert not settings.bets_file.exists()


def test_a_refused_value_is_named_in_words_the_page_can_show(client: TestClient) -> None:
    bet = {"event": "A game", "book": "betmgm", "market": "h2h", "pick": "chiefs"}

    response = add(client, **bet, odds="plus one fifty", stake=10)

    assert response.json() == {
        "detail": (
            "The request cannot be used:\n"
            "  book: Input should be 'fanduel' or 'draftkings'\n"
            "  odds: Input should be a valid number, unable to parse string as a number"
        )
    }


def test_only_the_web_app_can_add_a_bet(client: TestClient, settings: Settings) -> None:
    response = client.post(BETS, json=MONEYLINE | {"odds": 180, "stake": 10})

    assert response.status_code == 403
    assert not settings.bets_file.exists()


def test_adding_a_bet_needs_a_login_on_a_network(engine: Engine, settings: Settings) -> None:
    device = network_client(engine)
    bet = MONEYLINE | {"odds": 180, "stake": 10}

    refused = device.post(BETS, json=bet, headers=FROM_APP)

    assert refused.status_code == 401
    assert refused.json() == {"detail": NOT_LOGGED_IN}
    assert not settings.bets_file.exists()
    log_in(device)
    assert device.post(BETS, json=bet, headers=FROM_APP).status_code == 200
    assert len(read_log(settings.bets_file)) == 1


@pytest.fixture
def two_bets(client: TestClient, recorder: Recorder) -> TestClient:
    """A moneyline at FanDuel and a spread at DraftKings on the first fake game, on Sunday
    evening once it has ended."""
    add(client, **MONEYLINE, odds=180, stake=10)
    add(client, **SPREAD, point=-6.5, odds=-105, stake=20)
    recorder.now = SUNDAY_EVENING
    return client


def test_settling_a_bet_says_what_the_command_line_says(
    two_bets: TestClient, settings: Settings, command_line: Callable[..., list[str]]
) -> None:
    response = settle(two_bets, 1, result="won")

    assert response.status_code == 200
    lines = flat(response.json()["lines"])
    assert lines == [
        "Settled bet #1 as won: Dallas Cowboys moneyline +180 at FanDuel, $10.00",
        "    It won $18.00.",
    ]
    first, _ = read_log(settings.bets_file)
    assert (first.result, first.settled) == ("won", SUNDAY_EVENING)

    assert command_line("settle", "2", "won") == [
        "Settled bet #2 as won: Kansas City Chiefs -6.5 -105 at DraftKings, $20.00",
        "    It won $19.05.",
    ]


def test_a_cash_out_needs_its_payout_and_can_say_when(
    two_bets: TestClient, settings: Settings
) -> None:
    refused = settle(two_bets, 2, result="cash_out")
    assert refused.status_code == 409
    assert refused.json() == {
        "detail": "The bet cannot be saved:\n  a cashed-out bet needs its payout"
    }

    response = settle(two_bets, 2, result="cash_out", payout=12.5, on="2026-12-13T14:45")

    assert flat(response.json()["lines"])[-1] == "    It lost $7.50."
    _, second = read_log(settings.bets_file)
    assert (second.result, second.payout) == ("cash_out", 12.5)
    assert second.settled == datetime(2026, 12, 13, 14, 45, tzinfo=PENNSYLVANIA)


def test_a_push_breaks_even(two_bets: TestClient) -> None:
    response = settle(two_bets, 2, result="push")

    assert flat(response.json()["lines"])[-1] == "    It broke even."


def test_a_bet_that_has_settled_is_not_settled_again_from_the_page(
    two_bets: TestClient, settings: Settings
) -> None:
    settle(two_bets, 1, result="lost")

    response = settle(two_bets, 1, result="won")

    assert response.status_code == 409
    assert response.json() == {
        "detail": (
            "Bet #1 has settled already, as lost. To change it, run "
            "`sportstools bets settle 1 RESULT`, with RESULT one of won, lost, push, void or "
            "cash_out."
        )
    }
    assert [bet.result for bet in read_log(settings.bets_file)] == ["lost", "open"]


def test_the_command_the_refusal_names_corrects_a_settled_bet(
    two_bets: TestClient, settings: Settings, command_line: Callable[..., list[str]]
) -> None:
    settle(two_bets, 1, result="lost")
    detail = settle(two_bets, 1, result="won").json()["detail"]
    named = re.search(r"`sportstools bets (.+?)`", detail)
    assert named is not None

    command_line(*shlex.split(named.group(1).replace("RESULT", "won")))

    assert [bet.result for bet in read_log(settings.bets_file)] == ["won", "open"]


@pytest.mark.parametrize(
    ("bet_id", "values", "problem"),
    [
        (9, {"result": "won"}, "The log has no bet 9"),
        (1, {"result": "won", "on": "later"}, "--on: later is not a date or a time, such as "),
    ],
)
def test_a_settlement_that_cannot_be_made_says_why_and_changes_nothing(
    two_bets: TestClient, settings: Settings, bet_id: int, values: dict[str, Any], problem: str
) -> None:
    response = settle(two_bets, bet_id, **values)

    assert response.status_code == 409
    assert response.json()["detail"].startswith(problem)
    assert [bet.result for bet in read_log(settings.bets_file)] == ["open", "open"]


def test_settling_without_a_log_says_there_is_none(client: TestClient, settings: Settings) -> None:
    response = settle(client, 1, result="won")

    assert response.status_code == 409
    assert response.json()["detail"].startswith(f"There is no bet log at {settings.bets_file} yet.")


@pytest.mark.parametrize(
    ("bet_id", "values"),
    [
        (0, {"result": "won"}),
        (1, {"result": "open"}),
        (1, {}),
        (1, {"result": "won", "stake": 5}),
    ],
)
def test_a_settlement_with_a_value_wrong_missing_or_extra_is_refused(
    two_bets: TestClient, settings: Settings, bet_id: int, values: dict[str, Any]
) -> None:
    assert settle(two_bets, bet_id, **values).status_code == 422
    assert [bet.result for bet in read_log(settings.bets_file)] == ["open", "open"]


def test_only_the_web_app_can_settle_a_bet(two_bets: TestClient, settings: Settings) -> None:
    response = two_bets.post(f"{BETS}/1/settle", json={"result": "won"})

    assert response.status_code == 403
    assert read_log(settings.bets_file)[0].is_open


def test_settling_needs_a_login_on_a_network(
    two_bets: TestClient, engine: Engine, settings: Settings
) -> None:
    response = network_client(engine).post(
        f"{BETS}/1/settle", json={"result": "won"}, headers=FROM_APP
    )

    assert response.status_code == 401
    assert read_log(settings.bets_file)[0].is_open
