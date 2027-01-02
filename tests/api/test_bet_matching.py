"""Matching a bet in the log to its game from the web app, over made-up games and bets.

Each answer is checked against what `sportstools bets link` or `bets leg` prints at the
same moment, because the web app must say what the terminal says. A refusal that asks for
a field is the one difference: the page names the box of the form under the bet where the
terminal names its option. No test reads a real file or calls The Odds API: the log is in
the test's own folder, and the games come from a stand-in that counts each request it gets.
"""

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
from sportstools.api.reports import LEG_FORM, LINK_FORM
from sportstools.bets.bankroll import BankrollRules, standing
from sportstools.bets.history import history_path, read_history
from sportstools.bets.log import read_log, version
from sportstools.cli import main
from sportstools.config import Settings
from sportstools.promos.models import PENNSYLVANIA
from sportstools.sleeper.cache import MemoryCache
from sportstools.smart_bets.rules import plan_from_rules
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
    OTHER_EVENT_ID,
    FakeOddsApi,
    event_json,
    standard_odds_api,
)

# The Thursday before the fake games, which kick off on Sunday at 1:00 PM Eastern, and that
# Sunday's evening, once they have kicked off.
THURSDAY = datetime(2026, 12, 10, 16, 0, tzinfo=PENNSYLVANIA)
SUNDAY_EVENING = datetime(2026, 12, 13, 16, 20, tzinfo=PENNSYLVANIA)

BETS = "/api/bets"
# A bet logged in the owner's own words, which looks nothing up.
OWN_WORDS = {
    "book": "fanduel",
    "event": "Sunday's early game",
    "kickoff": "2026-12-13T13:00",
    "odds": -110,
    "stake": 10,
}
SPREAD = OWN_WORDS | {"market": "spreads", "pick": "KC", "point": -6.5}
PROP = OWN_WORDS | {"market": "player_pass_yds", "pick": "over"}
PARLAY = {
    "book": "fanduel",
    "event": "Two-leg parlay",
    "market": "parlay",
    "pick": "Chiefs and Lions",
    "odds": 264,
    "stake": 5,
}
CHIEFS = {"game": "chiefs", "market": "h2h", "pick": "chiefs"}
LIONS = {"game": "lions", "market": "h2h", "pick": "lions"}
RULES = BankrollRules(budget=500, max_stake=25, loss_limit=100)

# What the page says matching a bet, or a parlay's first leg, asks for.
A_BET = {
    **{"kind": "bet", "line": False, "player": False},
    **{"leg": None, "legs": None, "sport": None},
}
A_LEG = A_BET | {"kind": "leg", "leg": 1, "sport": "americanfootball_nfl"}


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
    response = client.post(BETS, json=values, headers=FROM_APP)
    assert response.status_code == 200
    return response


def link(client: TestClient, bet_id: int, **values: Any) -> Any:
    return client.post(f"{BETS}/{bet_id}/link", json=values, headers=FROM_APP)


def leg(client: TestClient, bet_id: int, **values: Any) -> Any:
    return client.post(f"{BETS}/{bet_id}/leg", json=values, headers=FROM_APP)


def matches(client: TestClient) -> dict[int, Any]:
    """What the page says matching each bet asks for, by the bet's number."""
    page = client.get(BETS).json()
    return {bet["id"]: bet["match"] for bet in page["bets"]}


def test_a_bet_in_your_own_words_is_matched_as_the_command_line_matches_it(
    client: TestClient,
    settings: Settings,
    odds_api: FakeOddsApi,
    command_line: Callable[..., list[str]],
) -> None:
    add(client, **SPREAD)
    add(client, **SPREAD)
    assert matches(client) == {1: A_BET, 2: A_BET}

    refused = link(client, 1, game="chiefs")
    response = link(client, 1, game="chiefs", pick="kansas")

    assert refused.status_code == 409
    assert response.status_code == 200
    lines = flat(response.json()["lines"])
    assert lines == [
        "Matched bet #1 to its game: Kansas City Chiefs -6.5 -110 at FanDuel, $10.00",
        "    Dallas Cowboys at Kansas City Chiefs, Sun Dec 13, 1:00 PM EST",
        "Press Read closing prices within an hour of kickoff to read its closing price.",
        f"Its earlier row is kept in {history_path(settings.bets_file)}, with when it was changed.",
    ]
    printed = command_line("link", "2", "--game", "chiefs", "--pick", "kansas")
    assert [on_the_page(line) for line in printed] == [line.replace("#1", "#2") for line in lines]
    first, _ = read_log(settings.bets_file)
    assert (first.event_id, first.selection) == (EVENT_ID, "Kansas City Chiefs")
    # Matched, the bets ask for nothing more, and each is kept as it was.
    assert matches(client) == {1: None, 2: None}
    kept = [
        (each.change, each.bet.id, each.bet.selection) for each in read_history(settings.bets_file)
    ]
    assert kept == [("matched", 1, "KC"), ("matched", 2, "KC")]
    # Matching is free: only the list of games was read.
    assert odds_api.used == 0


def test_a_prop_is_matched_with_the_player_and_line_it_was_logged_without(
    client: TestClient, settings: Settings
) -> None:
    add(client, **PROP)
    assert matches(client) == {1: A_BET | {"line": True, "player": True}}

    response = link(client, 1, game="chiefs", player="Quinn Backer", point=250.5)

    assert response.status_code == 200
    assert flat(response.json()["lines"])[-2].startswith(
        "Press Read all closing prices within an hour of kickoff"
    )
    (linked,) = read_log(settings.bets_file)
    assert (linked.event_id, linked.player, linked.point) == (EVENT_ID, "Quinn Backer", 250.5)


def test_a_bet_logged_once_its_game_kicked_off_is_not_told_to_match_it(
    client: TestClient, recorder: Recorder, command_line: Callable[..., list[str]]
) -> None:
    recorder.now = SUNDAY_EVENING

    response = add(client, **SPREAD)

    # No form would appear under it, and the command line's `bets link` would refuse it.
    assert flat(response.json()["lines"])[-1] == (
        "It will not get a closing price: the game has kicked off."
    )
    assert matches(client) == {1: None}
    options = ("--book", "fanduel", "--event", "Sunday's early game", "--market", "spreads")
    options += ("--kickoff", "2026-12-13T13:00", "--pick", "KC", "--point", "-6.5")
    printed = command_line("add", *options, "--odds", "-110", "--stake", "10")
    assert printed[-1] == "It will not get a closing price: the game has kicked off."


def test_a_parlay_s_legs_are_matched_one_at_a_time_as_on_the_command_line(
    client: TestClient, settings: Settings, command_line: Callable[..., list[str]]
) -> None:
    add(client, **PARLAY)
    add(client, **PARLAY)
    assert matches(client) == {1: A_LEG, 2: A_LEG}

    first = leg(client, 1, **CHIEFS, legs=2)

    assert first.status_code == 200
    lines = flat(first.json()["lines"])
    assert lines == [
        "Matched leg 1 of 2 of bet #1: Kansas City Chiefs moneyline",
        "    Dallas Cowboys at Kansas City Chiefs, Sun Dec 13, 1:00 PM EST",
        (
            "Press Read closing prices within an hour of each leg's kickoff to read its "
            "closing price. 1 more leg to match before the parlay can get one. A parlay with two "
            "legs on one game gets none, but its legs still say which games it counts on."
        ),
    ]
    options = ("--game", "chiefs", "--market", "h2h", "--pick", "chiefs", "--legs", "2")
    printed = [on_the_page(line) for line in command_line("leg", "2", *options)]
    assert printed == [line.replace("#1", "#2") for line in lines]
    assert matches(client) == {1: A_LEG | {"leg": 2, "legs": 2}, 2: A_LEG | {"leg": 2, "legs": 2}}

    second = leg(client, 1, **LIONS)

    assert second.status_code == 200
    assert flat(second.json()["lines"])[0] == (
        "Matched leg 2 of 2 of bet #1: Detroit Lions moneyline"
    )
    parlay, _ = read_log(settings.bets_file)
    assert [each.event_id for each in parlay.legs] == [EVENT_ID, OTHER_EVENT_ID]
    assert matches(client)[1] is None


def test_every_leg_of_a_typed_sgp_plus_is_offered_and_matched_as_on_the_command_line(
    client: TestClient, settings: Settings, command_line: Callable[..., list[str]]
) -> None:
    add(client, **PARLAY, legs=3)
    add(client, **PARLAY, legs=3)
    first = ("--game", "chiefs", "--market", "h2h", "--pick", "chiefs")
    total = ("--game", "chiefs", "--market", "totals", "--pick", "over", "--point", "44.5")
    last = ("--game", "lions", "--market", "h2h", "--pick", "lions")

    leg(client, 1, **CHIEFS)
    same = leg(client, 1, game="chiefs", market="totals", pick="over", point=44.5)

    lines = flat(same.json()["lines"])
    assert lines[-1].endswith(
        "1 of its 3 legs is still to be matched to a game. Match the rest under the bet so "
        "exposure and your stake limits count all its games."
    )
    command_line("leg", "2", *first)
    printed = [on_the_page(line) for line in command_line("leg", "2", *total)]
    assert printed == [line.replace("#1", "#2") for line in lines]
    # Two legs on one game leave the parlay no closing price, and its last leg is asked for.
    third = A_LEG | {"leg": 3, "legs": 3}
    assert matches(client) == {1: third, 2: third}

    assert leg(client, 1, **LIONS).status_code == 200
    command_line("leg", "2", *last)
    assert matches(client) == {1: None, 2: None}
    page, terminal = read_log(settings.bets_file)
    assert page.legs == terminal.legs
    assert [each.event_id for each in page.legs] == [EVENT_ID, EVENT_ID, OTHER_EVENT_ID]
    # The stake limits of the smart bets count it once on each of its games.
    held = plan_from_rules(standing(RULES, [page], THURSDAY))
    assert held.limits is not None
    assert held.limits.on_games == {EVENT_ID: 5.0, OTHER_EVENT_ID: 5.0}
    assert held.part_matched == ()


def test_a_leg_sent_again_is_refused_and_the_next_one_still_asked_for(
    client: TestClient, settings: Settings
) -> None:
    add(client, **PARLAY, legs=3)
    leg(client, 1, **CHIEFS)
    logged = read_log(settings.bets_file)

    # As when the answer to the first was lost on its way to the page.
    again = leg(client, 1, **CHIEFS)

    assert again.status_code == 409
    assert again.json()["detail"] == (
        "Bet #1 has that leg already, as leg 1: Kansas City Chiefs moneyline, Dallas Cowboys at "
        "Kansas City Chiefs. No leg was added."
    )
    assert read_log(settings.bets_file) == logged
    assert matches(client) == {1: A_LEG | {"leg": 2, "legs": 3}}


def test_a_leg_on_a_father_and_one_on_his_son_are_each_matched_once(
    client: TestClient, settings: Settings
) -> None:
    add(client, **PARLAY, legs=3)
    yards = {"game": "chiefs", "market": "player_pass_yds", "pick": "over", "point": 250.5}
    on_father, on_son = yards | {"player": "Pat Shooter"}, yards | {"player": "Pat Shooter Jr."}

    assert leg(client, 1, **on_father).status_code == 200
    assert leg(client, 1, **on_son).status_code == 200
    again = [leg(client, 1, **each) for each in (on_father, on_son)]

    assert [each.status_code for each in again] == [409, 409]
    assert [each.json()["detail"].partition(" over")[0] for each in again] == [
        "Bet #1 has that leg already, as leg 1: Pat Shooter",
        "Bet #1 has that leg already, as leg 2: Pat Shooter Jr.",
    ]
    (parlay,) = read_log(settings.bets_file)
    assert [each.player for each in parlay.legs] == ["Pat Shooter", "Pat Shooter Jr."]


def test_a_leg_in_another_sport_is_matched_from_the_form_as_on_the_command_line(
    client: TestClient,
    settings: Settings,
    odds_api: FakeOddsApi,
    command_line: Callable[..., list[str]],
) -> None:
    nba = "basketball_nba"
    hoops = event_json("hoops", home_team="Boston Celtics", away_team="New York Knicks")
    odds_api.routes[f"/sports/{nba}/events"] = [hoops | {"sport_key": nba}]
    add(client, **PARLAY, legs=2)
    add(client, **PARLAY, legs=2)
    celtics = {"game": "celtics", "market": "h2h", "pick": "celtics"}

    refused = leg(client, 1, **celtics)
    matched = leg(client, 1, **celtics, sport=nba)

    assert refused.status_code == 409
    assert refused.json()["detail"] == (
        "No listed game has a team called celtics. Check the name and Sport, or the leg goes "
        "unmatched, and the parlay gets no closing price."
    )
    lines = flat(matched.json()["lines"])
    assert lines[:2] == [
        "Matched leg 1 of 2 of bet #1: Boston Celtics moneyline",
        "    New York Knicks at Boston Celtics, Sun Dec 13, 1:00 PM EST",
    ]
    options = ("--game", "celtics", "--market", "h2h", "--pick", "celtics", "--sport", nba)
    printed = [on_the_page(line) for line in command_line("leg", "2", *options)]
    assert printed == [line.replace("#1", "#2") for line in lines]
    # The next leg is in the parlay's sport again unless it is given one.
    assert matches(client)[1] == A_LEG | {"leg": 2, "legs": 2}
    assert leg(client, 1, **CHIEFS).status_code == 200
    mixed, _ = read_log(settings.bets_file)
    assert [(each.event_id, each.sport) for each in mixed.legs] == [
        ("hoops", nba),
        (EVENT_ID, None),
    ]
    # Matching is free: only the lists of games were read.
    assert odds_api.used == 0


@dataclass(frozen=True)
class Refusal:
    """A match refused for a field, as the page sends it and as `bets link` or `bets leg`
    takes it, and what each says: the page names the form's boxes, and the command line its
    options. `bet` is the bet in the log, as the page logged it."""

    bet: dict[str, Any]
    action: str
    values: dict[str, Any]
    options: tuple[str, ...]
    page: str
    command_line: str


# Each bet is placed on Sunday before the games kick off, unless the case says otherwise,
# and matched that evening, once they have.
BEFORE = {"placed": "2026-12-13T12:00"}
LEGS = PARLAY | BEFORE | {"legs": 2}


@pytest.mark.parametrize(
    "refusal",
    [
        pytest.param(
            Refusal(
                SPREAD | BEFORE,
                "link",
                {"game": "chiefs"},
                ("--game", "chiefs"),
                "KC does not pick one side of Dallas Cowboys at Kansas City Chiefs. Fill in "
                "Pick with one of the teams.",
                "KC does not pick one side of Dallas Cowboys at Kansas City Chiefs. Name one of "
                "the teams with --pick.",
            ),
            id="a pick that names no team",
        ),
        pytest.param(
            Refusal(
                PROP | BEFORE,
                "link",
                {"game": "chiefs", "player": "Quinn Backer"},
                ("--game", "chiefs", "--player", "Quinn Backer"),
                "A spread, a total or an over or under on a player needs its line. Fill in "
                "Line, such as -6.5.",
                "A spread, a total or an over or under on a player needs its line. Add "
                "--point, such as --point -6.5.",
            ),
            id="a line left empty",
        ),
        pytest.param(
            Refusal(
                {key: value for key, value in SPREAD.items() if key != "kickoff"}
                | BEFORE
                | {"pick": "chiefs"},
                "link",
                {"game": "chiefs"},
                ("--game", "chiefs"),
                "The bet was placed a while ago, and a game that has ended is no longer "
                "listed. If it is on Dallas Cowboys at Kansas City Chiefs, fill in Day of the "
                "game with 2026-12-13 to confirm it. If not, it stays in your own words, "
                "without a closing price.",
                "The bet was placed a while ago, and a game that has ended is no longer "
                "listed. If it is on Dallas Cowboys at Kansas City Chiefs, add --kickoff "
                "2026-12-13 to confirm it. If not, it stays in your own words, without a "
                "closing price.",
            ),
            id="a bet placed a while ago",
        ),
        pytest.param(
            Refusal(
                {key: value for key, value in SPREAD.items() if key != "kickoff"}
                | {"placed": "2026-12-13T13:30", "pick": "chiefs"},
                "link",
                {"game": "chiefs"},
                ("--game", "chiefs"),
                "Dallas Cowboys at Kansas City Chiefs had kicked off when the bet was placed, "
                "so it is not matched to a game. It stays in your own words, without a "
                "closing price. If it was placed before kickoff, correct its time with Correct "
                "bet and match it again.",
                "Dallas Cowboys at Kansas City Chiefs had kicked off when the bet was placed, "
                "so it is not matched to a game. It stays in your own words, without a "
                "closing price. If it was placed before kickoff, correct its time with "
                "`sportstools bets edit` and link it again.",
            ),
            id="a bet placed after kickoff",
        ),
        pytest.param(
            Refusal(
                PARLAY | BEFORE,
                "leg",
                CHIEFS,
                ("--game", "chiefs", "--market", "h2h", "--pick", "chiefs"),
                "Fill in Legs with how many legs bet #1 has, so it is known when all are in",
                "Say how many legs bet #1 has with --legs, so it is known when all are in",
            ),
            id="a parlay's count of legs",
        ),
        pytest.param(
            Refusal(
                LEGS,
                "leg",
                {"game": "chiefs", "market": "player_pass_yds", "pick": "over", "point": 250.5},
                ("--game", "chiefs", "--market", "player_pass_yds", "--pick", "over"),
                "A player prop leg needs its player. Fill in Player with the player's full name.",
                "A player prop leg needs its player. Add --player with the player's full name.",
            ),
            id="a prop leg's player",
        ),
        pytest.param(
            Refusal(
                LEGS,
                "leg",
                {"game": "chiefs", "market": "Passing Yards", "pick": "over"}
                | {"player": "Quinn Backer"},
                (
                    *("--game", "chiefs", "--market", "Passing Yards", "--pick", "over"),
                    *("--player", "Quinn Backer"),
                ),
                "A player prop's Market name is the odds provider's name for it, in lower "
                "case with underscores, such as player_pass_yds",
                "A player prop's --market is the odds provider's name for it, in lower case "
                "with underscores, such as player_pass_yds",
            ),
            id="a prop leg's market in other words",
        ),
        pytest.param(
            Refusal(
                LEGS,
                "leg",
                {"game": "chiefs", "market": "anytime_td", "pick": "yes"},
                ("--game", "chiefs", "--market", "anytime_td", "--pick", "yes"),
                "A leg is a moneyline, a spread, a total, an alternate spread or total or a "
                "player prop with its Player, the markets that can get a closing price, and "
                "anytime_td with no Player is none of them",
                "--market for a leg is h2h, spreads, totals, alternate_spreads, "
                "alternate_totals or a player prop with --player, the markets that can get a "
                "closing price, and anytime_td is none of them",
            ),
            id="a leg in a market with no close",
        ),
        pytest.param(
            Refusal(
                LEGS,
                "leg",
                CHIEFS,
                ("--game", "chiefs", "--market", "h2h", "--pick", "chiefs"),
                "The bet was placed a while ago, and a game that has ended is no longer "
                "listed. If it is on Dallas Cowboys at Kansas City Chiefs, fill in Day of the "
                "game with 2026-12-13 to confirm it. If not, the leg goes unmatched, and the "
                "parlay gets no closing price.",
                "The bet was placed a while ago, and a game that has ended is no longer "
                "listed. If it is on Dallas Cowboys at Kansas City Chiefs, add --kickoff "
                "2026-12-13 to confirm it. If not, the leg goes unmatched, and the parlay gets "
                "no closing price.",
            ),
            id="a parlay placed a while ago",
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
    recorder.now = SUNDAY_EVENING
    add(client, **refusal.bet)
    logged = read_log(settings.bets_file)
    match = link if refusal.action == "link" else leg

    response = match(client, 1, **refusal.values)

    assert response.status_code == 409
    assert response.json() == {"detail": refusal.page}
    printed = command_line_refusal(refusal.action, "1", *refusal.options)
    assert printed == refusal.command_line
    assert read_log(settings.bets_file) == logged


# The forms under a bet, whose boxes the page's refusals name.
MATCH_FORMS = Path(__file__).parents[2] / "web" / "src" / "MatchForms.tsx"


def test_the_boxes_a_refusal_names_are_on_the_forms_under_a_bet() -> None:
    form = MATCH_FORMS.read_text(encoding="utf-8")

    boxes = {"Team", "Pick", "Player", "Line", "Legs", "Market", "Sport", LINK_FORM.market}
    boxes |= {fields.kickoff.name for fields in (LINK_FORM, LEG_FORM)}
    for box in boxes:
        assert f'label="{box}"' in form
    # The days are boxes of their own, with no time of day beside them.
    assert LINK_FORM.kickoff.time is None
    assert LEG_FORM.kickoff.time is None


def test_what_has_nothing_left_to_match_says_why_and_changes_nothing(
    client: TestClient, settings: Settings
) -> None:
    add(client, **(SPREAD | {"pick": "chiefs"}))
    link(client, 1, game="chiefs")
    add(client, **PARLAY, legs=2)
    add(client, **(SPREAD | {"pick": "chiefs"}))
    third = version(read_log(settings.bets_file)[2])
    client.post(f"{BETS}/3/settle", json={"version": third, "result": "void"}, headers=FROM_APP)
    logged = read_log(settings.bets_file)

    answers = [
        link(client, 1, game="chiefs"),
        link(client, 3, game="chiefs"),
        leg(client, 1, **CHIEFS),
        link(client, 9, game="chiefs"),
    ]

    assert [answer.status_code for answer in answers] == [409] * 4
    assert [answer.json()["detail"] for answer in answers] == [
        "Bet #1 is matched to its game already: Dallas Cowboys at Kansas City Chiefs",
        "Bet #3 has settled, so it needs no closing price",
        (
            "Bet #1 is not a parlay. A bet of its own is matched to its game with "
            "`sportstools bets link 1`."
        ),
        "The log has no bet 9",
    ]
    assert read_log(settings.bets_file) == logged
    assert matches(client) == {1: None, 2: A_LEG | {"legs": 2}, 3: None}


@pytest.mark.parametrize(
    ("action", "values", "problems"),
    [
        ("link", {}, ["The bet needs its game."]),
        ("link", {"game": " "}, ["The bet needs its game."]),
        (
            "link",
            {"game": "chiefs", "point": "minus six"},
            ["The line is a number, such as -6.5 or 44.5."],
        ),
        ("leg", {"game": "chiefs", "pick": "chiefs"}, ["The bet needs its market."]),
        (
            "leg",
            CHIEFS | {"legs": 1},
            ["A parlay has a whole number of legs, 2 or more."],
        ),
        ("leg", CHIEFS | {"odds": 150}, ["odds: Extra inputs are not permitted"]),
    ],
)  # fmt: skip
def test_a_match_with_a_value_wrong_missing_or_extra_is_refused_in_plain_words(
    client: TestClient,
    settings: Settings,
    action: str,
    values: dict[str, Any],
    problems: list[str],
) -> None:
    add(client, **(SPREAD if action == "link" else PARLAY))
    logged = read_log(settings.bets_file)

    response = (link if action == "link" else leg)(client, 1, **values)

    assert response.status_code == 422
    assert response.json() == {"detail": "\n  ".join(["The bet cannot be saved:", *problems])}
    assert read_log(settings.bets_file) == logged


@pytest.mark.parametrize(
    ("action", "bet", "values"),
    [("link", SPREAD, {"game": "chiefs", "pick": "chiefs"}), ("leg", PARLAY, CHIEFS | {"legs": 2})],
)
def test_only_the_web_app_can_match_a_bet(
    client: TestClient, settings: Settings, action: str, bet: dict[str, Any], values: Any
) -> None:
    add(client, **bet)
    logged = read_log(settings.bets_file)

    response = client.post(f"{BETS}/1/{action}", json=values)

    assert response.status_code == 403
    assert read_log(settings.bets_file) == logged


def test_matching_a_bet_needs_a_login_on_a_network(engine: Engine, settings: Settings) -> None:
    device = network_client(engine)
    log_in(device)
    added = device.post(BETS, json=SPREAD | {"pick": "chiefs"}, headers=FROM_APP)
    device.post("/api/logout", headers=FROM_APP)

    refused = device.post(f"{BETS}/1/link", json={"game": "chiefs"}, headers=FROM_APP)
    log_in(device)
    matched = device.post(f"{BETS}/1/link", json={"game": "chiefs"}, headers=FROM_APP)

    assert (added.status_code, refused.status_code, matched.status_code) == (200, 401, 200)
    assert refused.json() == {"detail": NOT_LOGGED_IN}
    (bet,) = read_log(settings.bets_file)
    assert bet.event_id == EVENT_ID
