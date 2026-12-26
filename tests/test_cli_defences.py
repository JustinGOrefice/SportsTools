"""The weekly commands in a league that starts a team defence."""

from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

import pytest

from sportstools import cli
from sportstools.cli import main
from sportstools.config import Settings
from sportstools.projections.defence import allowed
from sportstools.projections.models import Dataset
from tests.fakes import LEAGUE_ID, USER_ID, FakeSleeper, with_defences
from tests.waivers.builders import waiver_dataset, waiver_sleeper

SLOTS = ["QB", "RB", "WR", "FLEX", "SUPER_FLEX", "DEF", "BN", "BN", "BN", "BN"]
# Sleeper's default scoring for a defence, which the league adds to its players'.
DEFENCE_SCORING = {
    "sack": 1.0,
    "int": 2.0,
    "def_td": 6.0,
    "pts_allow_0": 10.0,
    "pts_allow_1_6": 7.0,
    "pts_allow_7_13": 4.0,
    "pts_allow_14_20": 1.0,
    "pts_allow_28_34": -1.0,
    "pts_allow_35p": -4.0,
}
DEFENCES = {
    "KC": ("Kansas City", "Chiefs"),
    "MIA": ("Miami", "Dolphins"),
    "DAL": ("Dallas", "Cowboys"),
    "BUF": ("Buffalo", "Bills"),
    "GB": ("Green Bay", "Packers"),
}


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(sleeper_username="test_manager", cache_dir=tmp_path / "cache")


@pytest.fixture(autouse=True)
def friday(monkeypatch: pytest.MonkeyPatch) -> None:
    # Before week 15's games, which kick off on Sunday 20 December.
    monkeypatch.setattr(cli, "current_time", lambda: datetime(2026, 12, 18, 12, tzinfo=UTC))


def defence_sleeper() -> FakeSleeper:
    """The waiver tests' league with a DEF slot: the owner starts Detroit's defence and has
    Miami's on the bench, the rival has Kansas City's, and the rest are free agents."""
    fake = waiver_sleeper()
    for league in (
        fake.routes[f"/league/{LEAGUE_ID}"],
        fake.routes[f"/user/{USER_ID}/leagues/nfl/2026"][0],
    ):
        league["roster_positions"] = SLOTS
        league["scoring_settings"] |= DEFENCE_SCORING
    mine, rival = fake.routes[f"/league/{LEAGUE_ID}/rosters"]
    mine["starters"] = [*mine["starters"], "DET"]
    mine["players"] = [*mine["players"], "DET", "MIA"]
    rival["starters"] = rival["players"] = ["KC", "204"]
    players = fake.routes["/players/nfl"]
    for team, (place, name) in DEFENCES.items():
        players[team] = {
            "player_id": team,
            "first_name": place,
            "last_name": name,
            "position": "DEF",
            "fantasy_positions": ["DEF"],
            "team": team,
        }
    players["DET"]["team"] = "DET"
    # Week 15 as Sleeper has it: the rival starts a receiver and Kansas City's defence.
    week = fake.routes[f"/league/{LEAGUE_ID}/matchups/15"]
    week[0] |= {"starters": mine["starters"], "players": mine["players"]}
    week[1] |= {"starters": ["0", "0", "204", "0", "0", "KC"], "players": ["KC", "204"]}
    return fake


def dataset() -> Dataset:
    """The waiver tests' dataset with a defence for each team, whose games differ from week
    to week, so that its projections miss and have a spread."""
    found = with_defences(waiver_dataset())
    logs = dict(found.logs)
    for team in DEFENCES.keys() | {"DET"}:
        logs[team] = [
            replace(log, stats=allowed(7.0 * (log.week % 5), 300.0) | {"sack": log.week % 4})
            for log in found.logs[team]
        ]
    return replace(found, logs=logs)


def run(settings: Settings, *argv: str) -> int:
    return main(list(argv), settings=settings, client=defence_sleeper().client(), dataset=dataset())


def test_a_team_defence_is_projected_and_started(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(settings, "projections") == 0
    projected = capsys.readouterr().out
    assert "  DEF         Detroit Lions (DEF, DET)                    GB  " in projected
    assert "  BN          Miami Dolphins (DEF, MIA)                   BUF " in projected

    assert run(settings, "start-sit") == 0
    calls = capsys.readouterr().out
    assert "    DEF         Detroit Lions (DEF, DET)" in calls


def test_a_team_defence_is_valued_and_traded(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(settings, "values", "--top", "20") == 0
    values = capsys.readouterr().out
    assert "Replacement level: DEF " in values
    assert "Kansas City Chiefs (DEF, KC)" in values

    assert (
        run(settings, "trade", "--league", "Synthetic", "--give", "Lions", "--get", "Chiefs") == 0
    )
    trade = capsys.readouterr().out
    assert (
        "  You give Detroit Lions (DEF, DET).\n  You get Kansas City Chiefs (DEF, KC).\n" in trade
    )
    # Detroit has a bye in week 16, which costs the rival its defence that week.
    assert "    - Week 16: -" in trade


def test_the_chance_to_win_counts_a_team_defence(
    settings: Settings, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    assert run(settings, "matchups") == 0
    linked = capsys.readouterr().out
    monkeypatch.setattr("sportstools.lineup.confidence.DEFENCE_LINKS", {})
    assert run(settings, "matchups") == 0
    unlinked = capsys.readouterr().out

    assert "Detroit Lions (DEF, DET)" in linked
    assert "Kansas City Chiefs (DEF, KC)" in linked
    assert "A team defence has links of its own to the players in its game" in linked
    # Detroit's defence faces the owner's receiver from Green Bay, and moves against him,
    # which narrows the spread of the owner's score.
    assert "  Projected score: 17.0 ± 25.6 against 3.9 ± 4.1.\n" in linked
    assert "  Projected score: 17.0 ± 25.9 against 3.9 ± 4.1.\n" in unlinked
