"""Rookie picks on the Values and Trade tabs of a made-up dynasty league. Nothing here is real
league data, and nothing calls an outside service."""

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from sportstools import cli
from sportstools.api.engine import ONE_SIDED
from sportstools.cli import main
from sportstools.values.pick_report import TABLE_NOTES, TRADE_NOTES
from sportstools.values.picks import NO_ROUNDS
from tests.api.builders import ReviewRecorder, make_client, make_engine, make_settings
from tests.fakes import LEAGUE_ID, FakeSleeper, roster_json
from tests.offseason import (
    LEAGUES_2026,
    WEEK_17,
    dynasty_sleeper,
    pick_json,
    season_dataset,
    trade_picks,
)

NOW = datetime(2026, 12, 24, 12, tzinfo=UTC)
VALUES = f"/api/leagues/{LEAGUE_ID}/values"
TRADE = f"/api/leagues/{LEAGUE_ID}/trade"

# The owner has the rival's 2027 first, and the rival his 2027 second.
MOVES = (pick_json(2027, 1, 2, 1, before=2), pick_json(2027, 2, 1, 2))


@pytest.fixture
def sleeper() -> FakeSleeper:
    fake = dynasty_sleeper(WEEK_17)
    trade_picks(fake, *MOVES)
    return fake


@pytest.fixture
def client(sleeper: FakeSleeper, tmp_path: Path) -> TestClient:
    recorder = ReviewRecorder(sleeper, season_dataset(16))
    recorder.now = NOW
    return make_client(make_engine(recorder, make_settings(tmp_path)))


def printed(
    sleeper: FakeSleeper,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    *argv: str,
) -> list[str]:
    """The lines a command prints, without their indents and bullets."""
    monkeypatch.setattr(cli, "current_time", lambda: NOW)
    code = main(
        [*argv, "--league", "Everlasting"],
        settings=make_settings(tmp_path / "cli"),
        client=sleeper.client(),
        dataset=season_dataset(16),
    )
    assert code == 0
    return [line.strip().removeprefix("- ") for line in capsys.readouterr().out.splitlines()]


def test_the_values_tab_lists_your_picks_as_the_command_does(
    sleeper: FakeSleeper,
    client: TestClient,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    body = client.get(VALUES).json()
    lines = printed(sleeper, tmp_path, monkeypatch, capsys, "values")

    picks = body["values"]["picks"]
    assert picks["title"] == "Your rookie picks"
    assert picks["table"]["header"] == ["Pick", "Later", "Lowest", "Highest"]
    rows = picks["table"]["rows"]
    assert rows[:3] == [
        ["2027 1st", "+110.8", "+80.3", "+152.4"],
        ["2027 1st from Rival Manager", "+110.8", "+80.3", "+152.4"],
        ["2028 1st", "+110.8", "+80.3", "+152.4"],
    ]
    assert picks["lines"] == ["Your 6 picks are worth +574.9 in all."]
    shown = [line.split() for line in lines]
    for row in rows:
        assert " ".join(row).split() in shown
    assert picks["lines"][0] in lines
    for note in TABLE_NOTES:
        assert note in body["notes"]
        assert note in lines


def test_the_trade_tab_lists_every_team_s_picks_after_its_players(client: TestClient) -> None:
    body = client.get(TRADE).json()

    assert body["your_picks"][:3] == [
        {"pick_id": "pick-2027-1-1", "text": "2027 1st"},
        {"pick_id": "pick-2027-1-2", "text": "2027 1st from Rival Manager"},
        {"pick_id": "pick-2028-1-1", "text": "2028 1st"},
    ]
    rival, third = body["teams"]
    assert [pick["text"] for pick in rival["picks"][:3]] == [
        "2027 2nd",
        "2027 2nd from Synthetic Squad",
        "2028 1st",
    ]
    assert third["picks"][0] == {"pick_id": "pick-2027-1-3", "text": "2027 1st"}
    assert body["missing_picks"] == []
    # No player's id looks like a pick's.
    players = [player["player_id"] for team in body["teams"] for player in team["players"]]
    assert not [player for player in players if player.startswith("pick-")]


def test_a_trade_asked_about_by_the_ids_listed_says_what_the_command_says(
    sleeper: FakeSleeper,
    client: TestClient,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    give, get = ["107", "pick-2027-1-2"], ["201", "pick-2027-2-1"]
    body = client.get(TRADE, params={"give": give, "get": get}).json()
    argv = ["--give", "107", "--give", "2027 1st from Rival", "--get", "201"]
    lines = printed(
        sleeper, tmp_path, monkeypatch, capsys, "trade", *argv, "--get", "2027 2nd from Synth"
    )

    # What was asked about comes back as it was, for the page to tick again.
    assert (body["give"], body["get"], body["refused"]) == (give, get, None)
    trade = body["trade"]
    assert trade["lead"][1:] == [
        "You give Hurt Runner (RB, SEA) [IR] and the 2027 1st from Rival Manager.",
        "You get Wire Wonder (WR, DET) and the 2027 2nd from Synthetic Squad.",
    ]
    assert trade["values"]["header"] == ["", "Player or pick", "Value", "Later", "Total"]
    assert trade["values"]["rows"][1] == [
        "Give",
        "2027 1st from Rival Manager",
        "-",
        "+110.8",
        "+110.8",
    ]
    assert len(trade["values_lines"]) == 3
    for line in [*trade["lead"], trade["verdict"], *trade["values_lines"]]:
        assert line in lines
    for note in TRADE_NOTES:
        assert note in body["notes"]


def test_a_trade_of_picks_alone(client: TestClient) -> None:
    params = {"give": "pick-2028-2-1", "get": "pick-2027-1-3"}

    trade = client.get(TRADE, params=params).json()["trade"]

    assert trade["lead"][1:] == ["You give the 2028 2nd.", "You get the 2027 1st."]
    assert trade["theirs"]["heading"].startswith("For Team 3: ")


@pytest.mark.parametrize(
    ("params", "refused"),
    [
        ({"give": "pick-2027-1-2"}, ONE_SIDED),
        # A page loaded before the pick was traded, or before its draft was held.
        (
            {"give": "pick-2027-2-1", "get": "201"},
            "No pick of yours matches 'pick-2027-2-1'. Rival Manager has the 2027 2nd from "
            "Synthetic Squad. Your picks: 2027 1st; 2027 1st from Rival Manager; 2028 1st; 2028 "
            "2nd; 2029 1st; 2029 2nd.",
        ),
        (
            {"give": "102", "get": "pick-2026-1-2"},
            "No pick on another team in Everlasting League matches 'pick-2026-1-2'.",
        ),
    ],
)
def test_a_pick_that_cannot_be_traded_says_why_beside_the_boxes(
    client: TestClient, params: dict[str, str], refused: str
) -> None:
    body = client.get(TRADE, params=params).json()

    assert (body["trade"], body["refused"]) == (None, refused)
    assert len(body["your_picks"]) == 6
    assert len(body["teams"]) == 2


def test_a_team_with_picks_and_no_players_can_be_traded_with(
    sleeper: FakeSleeper, client: TestClient
) -> None:
    empty: dict[str, Any] = {"owner_id": None, "starters": [], "players": [], "reserve": None}
    sleeper.routes[f"/league/{LEAGUE_ID}/rosters"].append(roster_json(roster_id=4, **empty))

    team = client.get(TRADE).json()["teams"][-1]

    assert (team["name"], team["players"], len(team["picks"])) == ("Team 4", [], 6)


def test_a_league_whose_rounds_are_not_known_says_so_on_both_tabs(
    sleeper: FakeSleeper, client: TestClient
) -> None:
    sleeper.routes[LEAGUES_2026][0]["settings"]["draft_rounds"] = None

    values = client.get(VALUES).json()["values"]["picks"]
    trade = client.get(TRADE).json()

    assert (values["table"], values["lines"]) == (None, [NO_ROUNDS])
    assert (trade["your_picks"], trade["missing_picks"]) == ([], [NO_ROUNDS])


def test_another_kind_of_league_has_no_picks(sleeper: FakeSleeper, client: TestClient) -> None:
    sleeper.routes[LEAGUES_2026][0]["settings"]["type"] = 0

    values = client.get(VALUES).json()["values"]
    trade = client.get(TRADE).json()

    assert values["picks"] is None
    assert (trade["your_picks"], trade["missing_picks"]) == ([], [])
    assert [team["picks"] for team in trade["teams"]] == [[], []]
    assert not [path for path in sleeper.requests if "traded_picks" in path]


@pytest.mark.parametrize("path", [VALUES, TRADE])
def test_picks_that_cannot_be_read_fail_as_the_rosters_do(
    sleeper: FakeSleeper, client: TestClient, path: str
) -> None:
    rosters = sleeper.routes.pop(f"/league/{LEAGUE_ID}/rosters")
    without_rosters = client.get(path)
    sleeper.routes[f"/league/{LEAGUE_ID}/rosters"] = rosters
    del sleeper.routes[f"/league/{LEAGUE_ID}/traded_picks"]

    without_picks = client.get(path)

    assert without_picks.status_code == without_rosters.status_code
    assert without_picks.status_code >= 400
