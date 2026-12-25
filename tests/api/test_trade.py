from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from sportstools import cli
from sportstools.api.engine import ONE_SIDED
from sportstools.cli import main
from sportstools.projections.nflverse import ATTRIBUTION
from sportstools.trades.report import NOTES
from tests.api.builders import NOW, Recorder, make_client, make_engine, make_settings
from tests.fakes import LEAGUE_ID, OTHER_LEAGUE_ID, roster_json
from tests.test_cli_trade import trading_sleeper
from tests.waivers.builders import waiver_dataset

TRADE = f"/api/leagues/{LEAGUE_ID}/trade"

# Rush Carrier, the owner's running back, for Wire Wonder, the rival's receiver.
RUSH_FOR_WIRE = {"give": "102", "get": "201"}


@pytest.fixture
def recorder() -> Recorder:
    """The waiver league, with a rival who has three of its free agents."""
    return Recorder(trading_sleeper())


def texts(players: list[dict[str, str]]) -> list[str]:
    return [player["text"] for player in players]


def test_the_tab_lists_your_players_and_each_other_team_s(client: TestClient) -> None:
    body = client.get(TRADE).json()

    assert (body["season"], body["week"], body["weeks"]) == (2026, 15, [15, 16, 17])
    assert body["league"]["team_name"] == "Synthetic Squad"
    yours = texts(body["yours"])
    # Every player on the team, the reserve list included, named as the reports name him.
    assert yours == [
        "Quinn Backer (QB, KC)",
        "Rush Carrier (RB, DAL)",
        "Wade Receiver (WR, MIA)",
        "Flex Option (WR, GB) [Questionable]",
        "Sam Signal (QB, BUF)",
        "Tad Ender (TE, DET)",
        "Last Man (WR, DAL)",
        "Unknown player 999",
        "Hurt Runner (RB, SEA) [IR]",
    ]
    (rival,) = body["teams"]
    assert (rival["roster_id"], rival["name"]) == (2, "Rival Manager")
    assert [player["player_id"] for player in rival["players"]] == ["202", "201", "203"]
    # Nothing is asked about yet, so nothing is looked at.
    assert (body["give"], body["get"]) == ([], [])
    assert (body["trade"], body["refused"], body["notes"]) == (None, None, [])


def test_a_trade_says_what_the_command_says(
    recorder: Recorder,
    client: TestClient,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    body = client.get(TRADE, params=RUSH_FOR_WIRE).json()
    monkeypatch.setattr(cli, "current_time", lambda: NOW)
    code = main(
        ["trade", "--league", "Synthetic", "--give", "102", "--get", "201"],
        settings=make_settings(tmp_path / "cli"),
        client=recorder.sleeper.client(),
        dataset=waiver_dataset(),
    )
    printed = [line.strip().removeprefix("- ") for line in capsys.readouterr().out.splitlines()]

    assert code == 0
    assert (body["give"], body["get"]) == (["102"], ["201"])
    assert body["refused"] is None
    trade = body["trade"]
    assert trade["lead"] == [
        "A trade with Rival Manager, counted over weeks 15 to 17.",
        "You give Rush Carrier (RB, DAL).",
        "You get Wire Wonder (WR, DET).",
    ]
    assert trade["verdict"] == "Worth making: it clearly adds points to your lineups."
    assert trade["yours"]["heading"] == "For you: +2.1 points, 66% to add points."
    assert trade["theirs"]["heading"].endswith("By these projections it costs them.")
    assert trade["values_title"] == "Value above a replacement player"
    assert trade["values"] == {
        "header": ["", "Player", "Value"],
        "rows": [
            ["Give", "Rush Carrier (RB, DAL)", "+14.9"],
            ["Get", "Wire Wonder (WR, DET)", "+26.7"],
        ],
    }
    # Every line of the page is a line the command prints.
    lines = [*trade["lead"], trade["verdict"], trade["values_lines"][0]]
    for side in (trade["yours"], trade["theirs"]):
        lines += [side["heading"], *side["lines"]]
    for line in lines:
        assert line in printed


def test_the_notes_name_the_backtest_page_where_the_command_names_the_command(
    client: TestClient,
) -> None:
    notes = client.get(TRADE, params=RUSH_FOR_WIRE).json()["notes"]

    assert notes == [
        *NOTES[:-1],
        (
            "These figures are estimates. The Backtest page checks the projections behind them "
            "against past seasons, but not the trade percentages."
        ),
        ATTRIBUTION,
    ]


def test_a_later_week_counts_from_that_week(client: TestClient) -> None:
    body = client.get(TRADE, params={**RUSH_FOR_WIRE, "week": 16}).json()

    assert body["week"] == 16
    assert body["trade"]["lead"][0] == "A trade with Rival Manager, counted over weeks 16 to 17."


@pytest.mark.parametrize(
    ("params", "refused"),
    [
        ({"give": "102"}, ONE_SIDED),
        ({"get": "201"}, ONE_SIDED),
        # A page loaded before a player changed teams asks for one who is not there now.
        ({"give": "201", "get": "202"}, "No player on your team matches '201'."),
        ({"give": ["102", "102"], "get": "201"}, "Rush Carrier is named more than once."),
    ],
    ids=["nothing to get", "nothing to give", "not yours", "named twice"],
)
def test_a_trade_that_cannot_be_looked_at_says_why_beside_the_rosters(
    client: TestClient, params: dict[str, str | list[str]], refused: str
) -> None:
    response = client.get(TRADE, params=params)
    body = response.json()

    assert response.status_code == 200
    assert (body["trade"], body["refused"], body["notes"]) == (None, refused, [])
    # The rosters are still there to pick the trade again from.
    assert len(body["yours"]) == 9
    assert len(body["teams"]) == 1


def test_a_league_without_your_team_has_no_one_to_trade_with(tmp_path: Path) -> None:
    client = make_client(make_engine(Recorder(trading_sleeper()), make_settings(tmp_path)))

    response = client.get(f"/api/leagues/{OTHER_LEAGUE_ID}/trade", params=RUSH_FOR_WIRE)
    body = response.json()

    assert response.status_code == 200
    assert (body["yours"], body["teams"], body["trade"]) == (None, [], None)
    assert body["refused"] == "You have no team in Commissioner Only."


def test_a_trade_in_a_league_that_is_not_yours_is_not_found(client: TestClient) -> None:
    response = client.get("/api/leagues/123/trade")

    assert response.status_code == 404


def test_a_team_without_players_and_without_an_owner_is_named_by_its_number(
    recorder: Recorder, client: TestClient
) -> None:
    rosters = recorder.sleeper.routes[f"/league/{LEAGUE_ID}/rosters"]
    rosters += [
        roster_json(roster_id=3, owner_id=None, starters=[], players=[], reserve=None),
        roster_json(roster_id=4, owner_id=None, starters=["204"], players=["204"], reserve=None),
    ]

    body = client.get(TRADE).json()

    # The empty team has no one to trade, so it is not offered.
    assert [(team["roster_id"], team["name"]) for team in body["teams"]] == [
        (2, "Rival Manager"),
        (4, "Team 4"),
    ]
