"""Adding and settling bets from the web app, over made-up games and bets.

Each answer is checked against what `sportstools bets add` or `bets settle` prints at the
same moment, because the web app must say what the terminal says. A refusal that asks for
a field is the one difference: the page names the form's box where the terminal names its
option. No test reads a real file or calls The Odds API: the log is in the test's own
folder, and the games come from a stand-in that counts each request it gets.
"""

import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from sportstools import cli
from sportstools.api.engine import Engine, sentence
from sportstools.api.login import NOT_LOGGED_IN
from sportstools.api.reports import BET_FORM
from sportstools.bets.log import read_log
from sportstools.cli import main
from sportstools.config import Settings
from sportstools.odds.models import BOOK_NAMES, LOG_BOOKS, OWNER_BOOKS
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
    on_the_page,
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
def bets_command(
    monkeypatch: pytest.MonkeyPatch,
    recorder: Recorder,
    settings: Settings,
    odds_api: FakeOddsApi,
    capsys: pytest.CaptureFixture[str],
) -> Callable[..., tuple[int, str, str]]:
    """Runs `sportstools bets` at the engine's moment, on the same log and the same games,
    and gives its exit code, what it printed and what it said was wrong."""
    monkeypatch.setattr(cli, "current_time", lambda: recorder.now)

    def run(*argv: str) -> tuple[int, str, str]:
        capsys.readouterr()
        code = main(["bets", *argv], settings=settings, odds=odds_api.client())
        out, err = capsys.readouterr()
        return code, out, err

    return run


@pytest.fixture
def command_line(bets_command: Callable[..., tuple[int, str, str]]) -> Callable[..., list[str]]:
    """What `sportstools bets` prints for a command that works, line by line."""

    def run(*argv: str) -> list[str]:
        code, out, _ = bets_command(*argv)
        assert code == 0
        return out.splitlines()

    return run


@pytest.fixture
def command_line_refusal(bets_command: Callable[..., tuple[int, str, str]]) -> Callable[..., str]:
    """Why `sportstools bets` refused a command, with the capital a page starts it with."""

    def run(*argv: str) -> str:
        code, _, err = bets_command(*argv)
        assert code == 1
        return sentence(err.strip().removeprefix("error: "))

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
    """Settles a bet as the Bets page shows it now, sending the version it shows."""
    page = client.get(BETS).json()
    shown = {bet["id"]: bet["version"] for bet in page["bets"]}
    body = {"version": shown.get(bet_id, "0")} | values
    return client.post(f"{BETS}/{bet_id}/settle", json=body, headers=FROM_APP)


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
        "Press Read closing prices within an hour of kickoff to read its closing price.",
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
    assert [on_the_page(line) for line in printed] == lines
    assert printed[-1] == (
        "Run `sportstools bets close` within an hour of kickoff to read its closing price."
    )
    assert read_log(settings.bets_file) == [logged]


PROP = {"book": "fanduel", "game": "chiefs", "market": "player_pass_yds", "pick": "over"}
PROP_OPTIONS = (
    "add", "--book", "fanduel", "--game", "chiefs", "--market", "player_pass_yds",
    "--pick", "over", "--point", "250.5", "--odds", "-115", "--stake", "5",
)  # fmt: skip


def test_a_prop_logged_without_its_player_is_told_where_to_name_it(
    client: TestClient, settings: Settings, command_line: Callable[..., list[str]]
) -> None:
    response = add(client, **PROP, point=250.5, odds=-115, stake=5)

    lines = flat(response.json()["lines"])
    # The page names the player in the form under the bet, where the command line has a
    # command for it.
    assert lines[-1] == (
        "It will not get a closing price until its player is named. Name the player under "
        "the bet, in the list below."
    )
    settings.bets_file.unlink()
    printed = command_line(*PROP_OPTIONS)
    assert printed[:-1] == lines[:-1]
    assert printed[-1] == (
        "It will not get a closing price until its player is named: "
        "`sportstools bets player 1 NAME`, with the player's full name."
    )


@pytest.mark.parametrize(
    ("bet", "asks"),
    [
        (
            {"event": "Cowboys at Chiefs", "market": "h2h", "pick": "cowboys"},
            "Match it to its game all the same under the bet, in the list below, so exposure and "
            "your stake limits count it there.",
        ),
        (
            {"event": "Cowboys at Chiefs", "market": "h2h", "pick": "cowboys", "bonus_bet": True},
            "Match it to its game all the same under the bet, in the list below, so exposure "
            "counts it there.",
        ),
        (
            {"event": "Two legs", "market": "parlay", "legs": 2, "pick": "Two"},
            "Match each leg to its game all the same, one at a time under the bet, in the list "
            "below, so exposure and your stake limits count all its games.",
        ),
        (
            {"game": "chiefs", "market": "player_pass_yds", "pick": "over", "point": 250.5},
            "Name its player all the same under the bet, in the list below, so exposure counts "
            "it on the player.",
        ),
    ],
    ids=["a bet", "a bonus bet", "a parlay", "a prop"],
)
def test_a_bet_where_no_prices_are_read_is_told_which_form_matches_it_all_the_same(
    client: TestClient, bet: dict[str, Any], asks: str
) -> None:
    response = add(client, book="fanatics", **bet, odds=150, stake=5)

    assert flat(response.json()["lines"])[-1] == (
        f"It will not get a closing price: no prices are read at Fanatics. {asks}"
    )
    # The form it names is there.
    (shown,) = client.get(BETS).json()["bets"]
    assert shown["name_player"] or shown["match"] is not None


def test_a_prop_whose_market_is_not_the_provider_s_key_is_told_so_by_the_form_s_box(
    client: TestClient, command_line: Callable[..., list[str]]
) -> None:
    prop = PROP | {"market": "Passing Yards", "player": "Made-up Passer"}

    response = add(client, **prop, point=250.5, odds=-115, stake=5)

    assert flat(response.json()["lines"])[-1] == (
        "It will not get a closing price: a player prop's Market name is the odds provider's "
        "name for it, in lower case with underscores, such as player_pass_yds."
    )
    printed = command_line(*PROP_OPTIONS, "--market", "Passing Yards", "--player", "Made-up Passer")
    assert printed[-1] == (
        "It will not get a closing price: a player prop's --market is the odds provider's "
        "name for it, in lower case with underscores, such as player_pass_yds."
    )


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
    assert [on_the_page(line) for line in printed] == lines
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
        # The page's own form matches the legs, where the command line names `bets leg`.
        (
            "It can get a closing price once each leg is matched to its game. Match them one "
            "at a time under the bet, in the list below. A parlay with two legs on one game gets "
            "none, but its legs still say which games it counts on."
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
# A bet the tests below change one way or another until it is refused, as the page sends it
# and as `bets add` takes it.
REFUSED = {"book": "fanduel", "market": "h2h", "pick": "chiefs", "odds": 150, "stake": 10}
REFUSED_OPTIONS = (
    "add", "--book", "fanduel", "--market", "h2h", "--pick", "chiefs",
    "--odds", "150", "--stake", "10",
)  # fmt: skip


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
            {"game": "chiefs", "odds": 50},
            "The bet cannot be saved:\n"
            "  American odds are at least +100 or at most -100, not 50.0.",
        ),
        (
            {"event": "A game", "odds": -1_100_000},
            "The bet cannot be saved:\n"
            "  Odds of -1,100,000 are past the limit of -100,000 or +100,000, so they are "
            "taken to be a typo.",
        ),
        (
            {"event": "A game", "boost_cap": 25},
            "The bet cannot be saved:\n  A boost cap needs a profit boost.",
        ),
        (
            {"event": "A game", "boost": 0, "stake": 0},
            "The bet cannot be saved:\n"
            "  A profit boost is a percentage, more than 0 and at most 1000.\n"
            "  The stake is a number of dollars, more than 0.",
        ),
    ],
)
def test_a_bet_that_cannot_be_logged_says_why_in_the_command_line_s_words(
    client: TestClient, settings: Settings, values: dict[str, Any], problem: str
) -> None:
    response = add(client, **(REFUSED | values))

    assert response.status_code == 409
    assert response.json() == {"detail": problem}
    assert not settings.bets_file.exists()


@pytest.mark.parametrize(
    ("values", "options"),
    [
        ({"game": "s"}, ("--game", "s")),
        ({"game": "chiefs", "pick": "s"}, ("--game", "chiefs", "--pick", "s")),
        # The bet's own checks say which value is wrong in words that fit the form and the
        # command line alike.
        ({"game": "chiefs", "odds": 50}, ("--game", "chiefs", "--odds", "50")),
        ({"game": "chiefs", "odds": 150_000}, ("--game", "chiefs", "--odds", "150000")),
        ({"event": "A game", "boost_cap": 25}, ("--event", "A game", "--boost-cap", "25")),
        (
            {"event": "A game", "boost": 0, "stake": 0},
            ("--event", "A game", "--boost", "0", "--stake", "0"),
        ),
    ],
)
def test_a_refusal_that_names_no_field_is_the_command_line_s(
    client: TestClient,
    command_line_refusal: Callable[..., str],
    values: dict[str, Any],
    options: tuple[str, ...],
) -> None:
    response = add(client, **(REFUSED | values))

    assert response.status_code == 409
    assert response.json()["detail"] == command_line_refusal(*REFUSED_OPTIONS, *options)


@dataclass(frozen=True)
class Refusal:
    """A bet refused for a field, as the page sends it and as `bets add` takes it, and what
    each says: the page names the Add a bet form's boxes, and the command line its options."""

    values: dict[str, Any]
    options: tuple[str, ...]
    page: str
    command_line: str


@pytest.mark.parametrize(
    "refusal",
    [
        pytest.param(
            Refusal(
                {"game": "chiefs", "market": "spreads"},
                ("--game", "chiefs", "--market", "spreads"),
                "A spread, a total or an over or under on a player needs its line. Fill in "
                "Line, such as -6.5.",
                "A spread, a total or an over or under on a player needs its line. Add "
                "--point, such as --point -6.5.",
            ),
            id="a line left empty",
        ),
        pytest.param(
            Refusal(
                {"game": "chiefs", "market": "player_pass_yds", "pick": "over"},
                ("--game", "chiefs", "--market", "player_pass_yds", "--pick", "over"),
                "A spread, a total or an over or under on a player needs its line. Fill in "
                "Line, such as -6.5.",
                "A spread, a total or an over or under on a player needs its line. Add "
                "--point, such as --point -6.5.",
            ),
            id="a prop's over with no line, before its player is named",
        ),
        pytest.param(
            Refusal(
                {"event": "A game", "placed": "20:15"},
                ("--event", "A game", "--placed", "20:15"),
                "Time placed needs its day: fill in Day placed too.",
                "--placed: 20:15 is not a date or a time, such as 2026-12-13T13:00",
            ),
            id="a time placed with no day",
        ),
        pytest.param(
            Refusal(
                {"event": "A game", "kickoff": "13:00"},
                ("--event", "A game", "--kickoff", "13:00"),
                "Kickoff time needs its day: fill in Day of the game too.",
                "--kickoff: 13:00 is not a date or a time, such as 2026-12-13T13:00",
            ),
            id="a kickoff time with no day",
        ),
        pytest.param(
            Refusal(
                {"event": "A game", "kickoff": "soon"},
                ("--event", "A game", "--kickoff", "soon"),
                "Day of the game: soon is not a date or a time, such as 2026-12-13T13:00",
                "--kickoff: soon is not a date or a time, such as 2026-12-13T13:00",
            ),
            id="a day of the game that is no day",
        ),
        pytest.param(
            Refusal(
                {"game": "eagles"},
                ("--game", "eagles"),
                "No listed game has a team called eagles. Check the name, or pick In my own "
                "words for the game instead.",
                "No listed game has a team called eagles. Check the name, or log the bet with "
                "--event instead.",
            ),
            id="no such team",
        ),
        pytest.param(
            Refusal(
                {"game": "chiefs", "placed": "2026-12-13T13:30"},
                ("--game", "chiefs", "--placed", "2026-12-13T13:30"),
                "Dallas Cowboys at Kansas City Chiefs had kicked off when the bet was placed, "
                "so it is not matched to a game. Pick In my own words for the game instead. "
                "If it was placed before kickoff, fill in Day placed, Time placed and Day of "
                "the game.",
                "Dallas Cowboys at Kansas City Chiefs had kicked off when the bet was placed, "
                "so it is not matched to a game. Log it with --event instead. If it was "
                "placed before kickoff, give that time with --placed and the day of the game "
                "with --kickoff.",
            ),
            id="placed after kickoff",
        ),
        pytest.param(
            Refusal(
                {"game": "chiefs", "placed": "2026-12-13T12:00"},
                ("--game", "chiefs", "--placed", "2026-12-13T12:00"),
                "The bet was placed a while ago, and a game that has ended is no longer "
                "listed. If it is on Dallas Cowboys at Kansas City Chiefs, fill in Day of the "
                "game with 2026-12-13 to confirm it. If not, pick In my own words for the "
                "game instead.",
                "The bet was placed a while ago, and a game that has ended is no longer "
                "listed. If it is on Dallas Cowboys at Kansas City Chiefs, add --kickoff "
                "2026-12-13 to confirm it. If not, log it with --event instead.",
            ),
            id="logged a while after it was placed",
        ),
        pytest.param(
            Refusal(
                {"game": "chiefs", "kickoff": "2026-12-20"},
                ("--game", "chiefs", "--kickoff", "2026-12-20"),
                "No listed game with a team called chiefs kicks off on 2026-12-20. A game "
                "that has ended is no longer listed: pick In my own words for the game "
                "instead.",
                "No listed game with a team called chiefs kicks off on 2026-12-20. A game "
                "that has ended is no longer listed: log the bet with --event instead.",
            ),
            id="no game that day",
        ),
    ],
)
def test_a_refusal_names_the_form_s_boxes_where_the_command_line_names_its_options(
    client: TestClient,
    recorder: Recorder,
    settings: Settings,
    command_line_refusal: Callable[..., str],
    refusal: Refusal,
) -> None:
    # Sunday evening: the first game kicked off at 1:00 PM, and a bet placed before noon
    # was placed a while ago.
    recorder.now = SUNDAY_EVENING

    response = add(client, **(REFUSED | refusal.values))

    assert response.status_code == 409
    assert response.json() == {"detail": refusal.page}
    assert command_line_refusal(*REFUSED_OPTIONS, *refusal.options) == refusal.command_line
    assert not settings.bets_file.exists()


# The Add a bet form, whose boxes the page's refusals name.
BET_FORMS = Path(__file__).parents[2] / "web" / "src" / "BetForms.tsx"


def test_the_boxes_a_refusal_names_are_on_the_add_a_bet_form() -> None:
    form = BET_FORMS.read_text(encoding="utf-8")
    moments = (BET_FORM.placed, BET_FORM.kickoff)

    boxes = [
        "Line",
        BET_FORM.market,
        *(name for when in moments for name in (when.name, when.time)),
    ]
    for box in boxes:
        assert f'label="{box}"' in form
    # The choice to name the game in your own words, beside looking it up by a team.
    assert "In my own words" in form


# Where the web app's forms have the books to choose from.
FORMS = Path(__file__).parents[2] / "web" / "src" / "forms.tsx"


def test_the_forms_offer_the_books_by_the_names_the_engine_has() -> None:
    form = FORMS.read_text(encoding="utf-8")
    promoted = form.split("export const BOOKS: [Book, string][] = [", 1)[1].split("];", 1)[0]
    logged = form.split("export const LOG_BOOKS: [LogBook, string][] = [", 1)[1].split("];", 1)[0]
    pair = r'\["([^"]+)", "([^"]+)"\]'

    offered = re.findall(pair, promoted)

    assert offered == [(book, BOOK_NAMES[book]) for book in OWNER_BOOKS]
    # A bet can be at any of those, and at the books that only the log takes.
    assert logged.startswith("...BOOKS, ")
    assert [*offered, *re.findall(pair, logged)] == [(book, BOOK_NAMES[book]) for book in LOG_BOOKS]


@pytest.mark.parametrize(
    "values",
    [
        {"book": "betrivers"},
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


def test_a_refused_value_is_said_in_words_the_page_can_show(client: TestClient) -> None:
    bet = {"event": "A game", "book": "betrivers", "market": "h2h", "pick": "chiefs"}

    response = add(client, **bet, odds="plus one fifty", stake=10)

    assert response.json() == {
        "detail": (
            "The bet cannot be saved:\n"
            "  The book is FanDuel, DraftKings, BetMGM or Fanatics.\n"
            "  The odds are a number, such as -110 or +150."
        )
    }


@pytest.mark.parametrize(
    ("values", "left_out", "problems"),
    [
        ({}, ("pick",), ["The bet needs its pick."]),
        ({}, ("odds", "stake"), ["The bet needs its odds.", "The bet needs its stake."]),
        ({"pick": " "}, (), ["The bet needs its pick."]),
        (
            {"boost": 20, "boost_cap": "twenty"},
            (),
            ["A boost cap is a number of dollars, more than 0."],
        ),
        ({"point": "minus six"}, (), ["The line is a number, such as -6.5 or 44.5."]),
        (
            {"market": "parlay", "legs": 2.5},
            (),
            ["A parlay has a whole number of legs, 2 or more."],
        ),
    ],
)
def test_a_value_the_request_refuses_is_said_as_the_bet_s_own_checks_say_it(
    client: TestClient, values: dict[str, Any], left_out: tuple[str, ...], problems: list[str]
) -> None:
    bet = {"event": "A game"} | REFUSED | values

    response = add(client, **{name: value for name, value in bet.items() if name not in left_out})

    assert response.status_code == 422
    assert response.json() == {"detail": "\n  ".join(["The bet cannot be saved:", *problems])}


@pytest.mark.parametrize(
    ("values", "options"),
    [
        ({"pick": " "}, ("--pick", " ")),
        ({"market": "parlay", "legs": 1}, ("--market", "parlay", "--legs", "1")),
    ],
)
def test_a_value_both_check_is_refused_on_the_page_as_on_the_command_line(
    client: TestClient,
    command_line_refusal: Callable[..., str],
    values: dict[str, Any],
    options: tuple[str, ...],
) -> None:
    # The page's request is checked before the bet is, and the command line checks only
    # the bet, so each refusal comes from a check of its own.
    response = add(client, **({"event": "A game"} | REFUSED | values))

    assert response.status_code == 422
    assert response.json()["detail"] == command_line_refusal(
        *REFUSED_OPTIONS, "--event", "A game", *options
    )


def test_a_path_that_takes_no_bet_names_the_value_it_refused(client: TestClient) -> None:
    response = client.get("/api/bets/summary", params={"year": "soon"})

    assert response.status_code == 422
    assert response.json() == {
        "detail": "The request cannot be used:\n"
        "  year: Input should be a valid integer, unable to parse string as an integer"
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
        "    It counts from Sun Dec 13, 4:20 PM EST, in 2026's summary.",
    ]
    first, _ = read_log(settings.bets_file)
    assert (first.result, first.settled) == ("won", SUNDAY_EVENING)

    assert command_line("settle", "2", "won") == [
        "Settled bet #2 as won: Kansas City Chiefs -6.5 -105 at DraftKings, $20.00",
        "    It won $19.05.",
        "    It counts from Sun Dec 13, 4:20 PM EST, in 2026's summary.",
    ]


def test_a_bet_settled_after_the_year_its_game_was_in_is_told_how_to_move_it(
    two_bets: TestClient, recorder: Recorder, command_line: Callable[..., list[str]]
) -> None:
    recorder.now = datetime(2027, 1, 1, 9, 0, tzinfo=PENNSYLVANIA)

    lines = flat(settle(two_bets, 1, result="won").json()["lines"])

    # The page has no box for the date, so it names the command that moves the bet.
    assert lines[2:] == [
        "    It counts from Fri Jan 1, 9:00 AM EST, in 2027's summary.",
        (
            "    Its game started in 2026. If the book settled the bet that year too, move it "
            "there with `sportstools bets settle 1 won --on 2026-12-13 --reason "
            '"settled in 2026"`.'
        ),
    ]
    assert command_line("settle", "2", "won")[2:] == [
        line.replace("settle 1", "settle 2") for line in lines[2:]
    ]


def test_a_cash_out_needs_its_payout_and_can_say_when(
    two_bets: TestClient, settings: Settings
) -> None:
    refused = settle(two_bets, 2, result="cash_out")
    assert refused.status_code == 409
    assert refused.json() == {
        "detail": "The bet cannot be saved:\n  A cashed-out bet needs its payout."
    }

    response = settle(two_bets, 2, result="cash_out", payout=12.5, on="2026-12-13T14:45")

    assert flat(response.json()["lines"])[1:] == [
        "    It lost $7.50.",
        "    It counts from Sun Dec 13, 2:45 PM EST, in 2026's summary.",
    ]
    _, second = read_log(settings.bets_file)
    assert (second.result, second.payout) == ("cash_out", 12.5)
    assert second.settled == datetime(2026, 12, 13, 14, 45, tzinfo=PENNSYLVANIA)


# A payout below 0 is refused by the bet's own checks, and one that is no number by the
# request's, in the same words.
@pytest.mark.parametrize(("payout", "status"), [(-5, 409), ("twelve", 422)])
def test_a_payout_that_cannot_be_one_is_refused_in_plain_words(
    two_bets: TestClient, settings: Settings, payout: object, status: int
) -> None:
    response = settle(two_bets, 2, result="cash_out", payout=payout)

    assert response.status_code == status
    assert response.json() == {
        "detail": "The bet cannot be saved:\n"
        "  What the book paid back is a number of dollars, 0 or more."
    }
    assert [bet.result for bet in read_log(settings.bets_file)] == ["open", "open"]


def test_a_push_breaks_even(two_bets: TestClient) -> None:
    response = settle(two_bets, 2, result="push")

    assert flat(response.json()["lines"])[1] == "    It broke even."


def test_the_page_shows_how_each_settled_bet_ended_for_the_form_that_changes_it(
    two_bets: TestClient,
) -> None:
    before = two_bets.get(BETS).json()["bets"]
    settle(two_bets, 1, result="lost")
    settle(two_bets, 2, result="cash_out", payout=12.5)

    after = two_bets.get(BETS).json()["bets"]

    assert [bet["settled"] for bet in before] == [None, None]
    assert [(bet["id"], bet["open"], bet["settled"]) for bet in after] == [
        (2, False, {"result": "cash_out", "payout": 12.5}),
        (1, False, {"result": "lost", "payout": None}),
    ]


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
        (1, {"result": "won", "reason": 5}),
    ],
)
def test_a_settlement_with_a_value_wrong_missing_or_extra_is_refused(
    two_bets: TestClient, settings: Settings, bet_id: int, values: dict[str, Any]
) -> None:
    assert settle(two_bets, bet_id, **values).status_code == 422
    assert [bet.result for bet in read_log(settings.bets_file)] == ["open", "open"]


def test_a_settlement_without_the_version_the_page_showed_is_refused(
    two_bets: TestClient, settings: Settings
) -> None:
    response = two_bets.post(f"{BETS}/1/settle", json={"result": "won"}, headers=FROM_APP)
    schemas = two_bets.get("/api/openapi.json").json()["components"]["schemas"]

    assert response.status_code == 422
    assert response.json() == {"detail": "The bet cannot be saved:\n  version: Field required"}
    assert schemas["SettleIn"]["required"] == ["version", "result"]
    assert [bet.result for bet in read_log(settings.bets_file)] == ["open", "open"]


def test_only_the_web_app_can_settle_a_bet(two_bets: TestClient, settings: Settings) -> None:
    version = two_bets.get(BETS).json()["bets"][1]["version"]

    response = two_bets.post(f"{BETS}/1/settle", json={"version": version, "result": "won"})

    assert response.status_code == 403
    assert read_log(settings.bets_file)[0].is_open


def test_settling_needs_a_login_on_a_network(
    two_bets: TestClient, engine: Engine, settings: Settings
) -> None:
    version = two_bets.get(BETS).json()["bets"][1]["version"]

    response = network_client(engine).post(
        f"{BETS}/1/settle", json={"version": version, "result": "won"}, headers=FROM_APP
    )

    assert response.status_code == 401
    assert read_log(settings.bets_file)[0].is_open
