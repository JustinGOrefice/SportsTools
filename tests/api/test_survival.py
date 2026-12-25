"""The Matchup tab for a made-up league that cuts the lowest score each week, where the chance
to survive the week's cut takes the place of the chance to win. Nothing here is real league
data."""

from pathlib import Path

from fastapi.testclient import TestClient

from sportstools.lineup import matchup_report
from tests.api.builders import ReviewRecorder, make_client, make_engine, make_settings
from tests.fakes import LEAGUE_ID, standard_sleeper
from tests.test_cli_survival import cutting_league, survival_dataset

MATCHUP = f"/api/leagues/{LEAGUE_ID}/matchup"


def guillotine_client(tmp_path: Path) -> TestClient:
    """The service over the made-up league of `test_cli_survival`, with nothing set for week
    16 yet."""
    sleeper = cutting_league(standard_sleeper())
    sleeper.routes[f"/league/{LEAGUE_ID}/matchups/16"] = []
    recorder = ReviewRecorder(sleeper, survival_dataset())
    return make_client(make_engine(recorder, make_settings(tmp_path)))


def test_the_matchup_tab_gives_the_chance_to_survive_the_week_s_cut(tmp_path: Path) -> None:
    body = guillotine_client(tmp_path).get(MATCHUP).json()

    assert (body["matchup"], body["skipped"]) == (None, None)
    survival = body["survival"]
    assert survival["headline"] == [
        (
            "Chance to survive this week's cut: 7% with your lineup as set, >99% with the "
            "start/sit changes."
        ),
        "Projected score: 55.6 ± 0.8 as set and 65.6 ± 0.9 with the changes.",
        "4 teams are left, and the lowest score this week is cut.",
    ]
    assert (survival["chance_text"], survival["recommended_chance_text"]) == ("7%", ">99%")
    assert 0.05 < survival["chance"] < survival["recommended_chance"] <= 1
    assert [change["text"] for change in survival["changes"]] == [
        "Start Tad Ender (TE, DET) at FLEX, which is empty now (+9.9)"
    ]
    assert survival["risk"] == [matchup_report.SURVIVE_BEST_ALREADY]
    assert survival["table_lead"] == matchup_report.SURVIVAL_LEAD
    assert survival["table"] == {
        "header": ["Team", "Points", "+/-", "Lowest"],
        "rows": [
            ["Synthetic Squad (you)", "55.6", "0.8", "93%"],
            ["Third Manager", "57.5", "0.9", "5%"],
            ["Rival Manager", "58.0", "0.9", "2%"],
            ["Fourth Manager", "75.7", "0.9", "<1%"],
        ],
    }
    mine = survival["mine"]
    assert mine["title"] == matchup_report.MINE_TITLE
    assert [starter["slot"] for starter in mine["starters"]] == [
        "QB",
        "RB",
        "WR",
        "FLEX",
        "SUPER_FLEX",
    ]
    assert survival["cautions"] == [
        (
            "Sleeper lists Rival Manager as your opponent this week. This league cuts the "
            "lowest score of all the teams left, so that game is left out."
        ),
        matchup_report.SURVIVAL_HOW,
    ]


def test_a_week_after_the_next_cut_says_why_it_has_no_chance(tmp_path: Path) -> None:
    body = guillotine_client(tmp_path).get(MATCHUP, params={"week": 16}).json()

    assert (body["matchup"], body["survival"]) == (None, None)
    assert body["skipped"] == matchup_report.later_cut(16, 15)
