"""The Playoffs tab for a made-up league that cuts the lowest score each week, where the chance
to be the last team left takes the place of the chance at the title. Nothing here is real
league data."""

from pathlib import Path

from fastapi.testclient import TestClient

from sportstools.lineup import playoffs_report
from sportstools.lineup.guillotine import CUT
from tests.api.builders import Recorder, ReviewRecorder, make_client, make_engine, make_settings
from tests.fakes import LEAGUE_ID, set_week, standard_sleeper
from tests.test_cli_guillotine import cutting
from tests.test_cli_last_team import last_team_dataset
from tests.test_cli_survival import cutting_league

PLAYOFFS = f"/api/leagues/{LEAGUE_ID}/playoffs"


def test_the_playoffs_tab_gives_the_chance_to_be_the_last_team_left(tmp_path: Path) -> None:
    sleeper = cutting_league(standard_sleeper())
    engine = make_engine(ReviewRecorder(sleeper, last_team_dataset()), make_settings(tmp_path))

    body = make_client(engine).get(PLAYOFFS).json()

    assert (body["playoffs"], body["skipped"], body["race_skipped"]) == (None, None, None)
    assert body["race"] == {
        "headline": [
            "Chance to be the last team left: <1%.",
            (
                "Chance to survive week 15's cut: 7%. 4 teams are left and one is cut each week, "
                "so the last two play in week 17."
            ),
        ],
        "table_lead": (
            "Each team left, with its points so far and its chance to survive week 15's cut and "
            "to be the last team left:"
        ),
        "table": {
            "header": ["Team", "Points", "Week 15", "Last left"],
            "rows": [
                ["Fourth Manager", "1450.62", ">99%", ">99%"],
                ["Rival Manager", "1450.62", "98%", "<1%"],
                ["Third Manager", "1450.62", "95%", "<1%"],
                ["Synthetic Squad (you)", "1450.62", "7%", "<1%"],
            ],
        },
    }
    assert playoffs_report.LAST_TEAM_HOW in body["notes"]
    assert not any(note.startswith("The chance to win the title") for note in body["notes"])
    assert body["league"]["record"] is None


def test_the_cautions_follow_the_headline(recorder: Recorder, client: TestClient) -> None:
    """One team cut in week 14, the league's first, leaves fifteen for week 15, who would play
    past week 17."""
    cutting(recorder.sleeper, 15, start_week=14, last_chopped_leg=14)

    race = client.get(PLAYOFFS).json()["race"]

    assert race["headline"] == [
        "Chance to survive week 15's cut: >99%. 15 teams are left and one is cut each week.",
        (
            "At one cut a week the 15 teams left would play after week 17, and no week after week "
            "17 counts in a league without playoffs, so the chance to be the last team left is "
            "left out."
        ),
    ]
    assert race["table"]["header"] == ["Team", "Points", "Week 15"]


def test_while_sleeper_has_yet_to_make_a_cut_the_tab_says_the_teams_left_are_not_known(
    recorder: Recorder, client: TestClient
) -> None:
    """One team cut in week 4 leaves the next cut for week 5, and Sleeper's week is 16."""
    set_week(cutting(recorder.sleeper, 15, last_chopped_leg=4), 16)

    body = client.get(PLAYOFFS).json()

    assert (body["race"], body["playoffs"]) == (None, None)
    assert body["skipped"] == playoffs_report.cut_to_make(16, 5)


def test_once_one_team_is_left_the_tab_says_who_has_won(
    recorder: Recorder, client: TestClient
) -> None:
    cutting(recorder.sleeper, 1, last_chopped_leg=15)

    body = client.get(PLAYOFFS).json()

    assert (body["race"], body["playoffs"]) == (None, None)
    assert body["skipped"] == playoffs_report.YOU_LAST


def test_a_cut_team_is_told_so_and_who_has_won(recorder: Recorder, client: TestClient) -> None:
    cutting(recorder.sleeper, 1, last_chopped_leg=15, mine_cut=True)

    body = client.get(PLAYOFFS).json()

    assert body["race"] is None
    assert body["skipped"] == f"{CUT} Rival Manager is the last team left: it has won the league."
