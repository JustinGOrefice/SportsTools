"""The Waivers, Values and Trade tabs for a made-up league that cuts the lowest score each week,
where each week after the next cut's counts at the chance a team is still in then. Nothing here
is real league data."""

from pathlib import Path

from fastapi.testclient import TestClient

from tests.api.builders import ReviewRecorder, make_client, make_engine, make_settings
from tests.fakes import LEAGUE_ID, standard_sleeper
from tests.test_cli_last_team import last_team_dataset
from tests.test_cli_survival import cutting_league
from tests.test_cli_weights import WEIGHTS_LINE, spare_dataset, with_spare_runner

COUNTED = "At the 7% chance your team is still in then, it counts"


def weights_client(tmp_path: Path, *, spare: bool = False) -> TestClient:
    """The service over the made-up league of `test_cli_weights`, with its spare running back
    where `spare` is set."""
    sleeper = cutting_league(standard_sleeper())
    dataset = last_team_dataset()
    if spare:
        sleeper, dataset = with_spare_runner(sleeper), spare_dataset()
    return make_client(make_engine(ReviewRecorder(sleeper, dataset), make_settings(tmp_path)))


def test_the_waivers_tab_says_how_the_weeks_after_the_next_cut_count(tmp_path: Path) -> None:
    waivers = weights_client(tmp_path, spare=True).get(f"/api/leagues/{LEAGUE_ID}/waivers").json()

    found = waivers["waivers"]
    assert found["keeper_note"] == WEIGHTS_LINE
    (target,) = found["targets"]
    assert target["verdict"] == "+0.6 points, 82% to add points"
    assert [reason for reason in target["reasons"] if COUNTED in reason] == [
        (
            f"Week {week}: starts at RB for a projected 5.4 points, and Rush Carrier leaves your "
            f"lineup (+0.4). {COUNTED} +0.0."
        )
        for week in (16, 17)
    ]


def test_the_values_tab_says_each_player_counts_at_your_team_s_chance(tmp_path: Path) -> None:
    values = weights_client(tmp_path).get(f"/api/leagues/{LEAGUE_ID}/values").json()

    assert values["values"]["lead"][-1] == (
        f"{WEIGHTS_LINE} Every player counts at your team's chance, so a value is what he is "
        "worth to you."
    )


def test_the_trade_tab_says_each_team_s_weeks_count_at_its_own_chance(tmp_path: Path) -> None:
    params = {"give": "102", "get": "202"}

    trade = weights_client(tmp_path).get(f"/api/leagues/{LEAGUE_ID}/trade", params=params).json()

    found = trade["trade"]
    assert found["lead"][-1] == (
        "Each week after week 15 counts at each team's chance to still be in then: yours 7% in "
        "weeks 16 and 17, Rival Manager's from 98% to 62%. A trade's own effect on either team's "
        "chance to survive is not counted."
    )
    assert found["yours"]["lines"][1].endswith(f"{COUNTED} -0.1.")
    assert found["theirs"]["lines"][2].endswith(
        "At the 62% chance their team is still in then, it counts +0.8."
    )
