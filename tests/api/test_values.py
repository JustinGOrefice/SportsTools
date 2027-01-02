from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from sportstools import cli
from sportstools.api.app import MOST_LISTED
from sportstools.cli import main
from sportstools.projections.nflverse import ATTRIBUTION
from sportstools.values.report import NOTES, THIS_SEASON_NOTE, later_note
from tests.api.builders import NOW, Recorder, make_client, make_engine, make_settings
from tests.fakes import LEAGUE_ID, OTHER_LEAGUE_ID, USER_ID
from tests.waivers.builders import waiver_dataset, waiver_sleeper

VALUES = f"/api/leagues/{LEAGUE_ID}/values"

FIGURES = ["Points", "Value", "Plays"]
LATER = ["Seasons", "Later", "Total"]


def dynasty(recorder: Recorder) -> None:
    """Make the made-up league a dynasty league, with a young receiver and an older one."""
    sleeper = recorder.sleeper
    sleeper.routes[f"/user/{USER_ID}/leagues/nfl/2026"][0]["settings"] |= {"type": 2}
    players = sleeper.routes["/players/nfl"]
    players["201"]["age"] = 22
    players["204"]["age"] = 31


def test_the_tab_lists_your_players_and_the_league_s_best(client: TestClient) -> None:
    body = client.get(VALUES, params={"top": 4}).json()

    assert (body["season"], body["week"], body["weeks"], body["top"]) == (2026, 15, [15, 16, 17], 4)
    assert body["league"]["team_name"] == "Synthetic Squad"
    values = body["values"]
    assert values["lead"] == [
        "Values for weeks 15 to 17, with 2 teams.",
        (
            "Replacement level: QB 0.0 (the 3rd best); RB 0.0 (the 3rd best); "
            "TE 0.0 (the 3rd best); WR 10.3 (the 5th best)."
        ),
    ]
    assert values["yours_title"] == "Your players"
    assert values["yours"] == {
        "header": ["Player", *FIGURES],
        "rows": [
            ["Quinn Backer (QB, KC)", "54.5", "+54.5", "3 wk"],
            ["Sam Signal (QB, BUF)", "45.0", "+45.0", "3 wk"],
            ["Wade Receiver (WR, MIA)", "52.4", "+42.0", "3 wk"],
            ["Tad Ender (TE, DET)", "19.3", "+19.3", "2 wk"],
            ["Rush Carrier (RB, DAL)", "14.9", "+14.9", "3 wk"],
            ["Flex Option (WR, GB) [Questionable]", "20.7", "+10.4", "2 wk"],
            ["Last Man (WR, DAL)", "10.3", "+0.0", "3 wk"],
        ],
    }
    assert values["unvalued"] == "Not valued: 2 with no projection or no slot to start in."
    assert values["best_title"] == "The 4 most valuable in the league"
    assert values["best"] == {
        "header": ["", "Player", *FIGURES, "Roster"],
        "rows": [
            ["1", "Quinn Backer (QB, KC)", "54.5", "+54.5", "3 wk", "yours"],
            ["2", "Sam Signal (QB, BUF)", "45.0", "+45.0", "3 wk", "yours"],
            ["3", "Wade Receiver (WR, MIA)", "52.4", "+42.0", "3 wk", "yours"],
            ["4", "Sore Catcher (WR, BUF) [Out]", "45.8", "+38.9", "2 wk", "free agent"],
        ],
    }
    assert values["valued"] > 4


def test_the_tab_says_what_the_command_says(
    recorder: Recorder,
    client: TestClient,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    dynasty(recorder)
    values = client.get(VALUES, params={"top": 5}).json()["values"]
    monkeypatch.setattr(cli, "current_time", lambda: NOW)
    code = main(
        ["values", "--league", "Synthetic", "--top", "5"],
        settings=make_settings(tmp_path / "cli"),
        client=recorder.sleeper.client(),
        dataset=waiver_dataset(),
    )
    printed = [" ".join(line.split()) for line in capsys.readouterr().out.splitlines()]

    assert code == 0
    for line in [*values["lead"], values["unvalued"]]:
        assert line in printed
    # Each row is a line the command prints, the rank and who has the player aside.
    assert values["yours"]["header"][1:] == [*FIGURES, *LATER]
    for row in values["yours"]["rows"]:
        assert " ".join(row) in printed
    assert f"{values['best_title']} {' '.join(values['best']['header'][2:-1])}" in printed
    for rank, *row in values["best"]["rows"]:
        assert f"{rank}. {' '.join(row)}" in printed
    assert values["best"]["rows"][1] == [
        "2",
        "Wire Wonder (WR, DET)",
        "37.0",
        "+26.7",
        "2 wk",
        "10.2",
        "+993.8",
        "+1020.4",
        "free agent",
    ]


def test_the_notes_name_the_backtest_page_where_the_command_names_the_command(
    client: TestClient,
) -> None:
    notes = client.get(VALUES).json()["notes"]

    assert notes == [
        *NOTES[:2],
        THIS_SEASON_NOTE,
        (
            "These figures are estimates from the projections, which the Backtest page checks "
            "against past seasons."
        ),
        ATTRIBUTION,
    ]


def test_a_dynasty_league_counts_every_season_each_player_is_projected_to_play(
    recorder: Recorder, client: TestClient
) -> None:
    dynasty(recorder)

    body = client.get(VALUES).json()

    assert body["values"]["lead"][0] == (
        "Values for weeks 15 to 17 and the seasons after this one, with 2 teams."
    )
    assert later_note(None) in body["notes"]
    assert "for a kicker by how far past kickers' projections moved" in later_note(None)
    assert THIS_SEASON_NOTE not in body["notes"]


def test_a_later_week_counts_from_that_week(client: TestClient) -> None:
    body = client.get(VALUES, params={"week": 16}).json()

    assert body["week"] == 16
    assert body["values"]["lead"][0] == "Values for weeks 16 to 17, with 2 teams."


def test_twenty_are_listed_unless_more_or_fewer_are_asked_for(client: TestClient) -> None:
    listed = client.get(VALUES).json()
    every = client.get(VALUES, params={"top": MOST_LISTED}).json()

    valued = listed["values"]["valued"]
    assert listed["top"] == 20
    assert len(listed["values"]["best"]["rows"]) == min(20, valued)
    # Asked for more than the league values, the title counts the players listed.
    assert every["top"] == MOST_LISTED
    assert len(every["values"]["best"]["rows"]) == valued
    assert every["values"]["best_title"] == f"The {valued} most valuable in the league"


@pytest.mark.parametrize("top", [0, MOST_LISTED + 1])
def test_a_number_to_list_out_of_range_is_refused(client: TestClient, top: int) -> None:
    response = client.get(VALUES, params={"top": top})

    assert response.status_code == 422


def test_a_player_on_another_team_is_marked_as_on_it(
    recorder: Recorder, client: TestClient
) -> None:
    rosters = recorder.sleeper.routes[f"/league/{LEAGUE_ID}/rosters"]
    rosters[1] |= {"players": ["201"], "starters": []}

    rows = client.get(VALUES, params={"top": 5}).json()["values"]["best"]["rows"]

    assert rows[4][1] == "Wire Wonder (WR, DET)"
    assert rows[4][-1] == "on another team"


def test_a_team_whose_every_player_has_a_value_has_no_line_on_those_without(
    recorder: Recorder, client: TestClient
) -> None:
    rosters = recorder.sleeper.routes[f"/league/{LEAGUE_ID}/rosters"]
    rosters[0] |= {"starters": ["101", "102"], "players": ["101", "102"], "reserve": None}

    values = client.get(VALUES).json()["values"]

    assert [row[0] for row in values["yours"]["rows"]] == [
        "Quinn Backer (QB, KC)",
        "Rush Carrier (RB, DAL)",
    ]
    assert values["unvalued"] is None


def test_a_league_without_your_team_shows_no_values(tmp_path: Path) -> None:
    client = make_client(make_engine(Recorder(waiver_sleeper()), make_settings(tmp_path)))

    response = client.get(f"/api/leagues/{OTHER_LEAGUE_ID}/values")
    body = response.json()

    assert response.status_code == 200
    assert body["league"]["team_name"] is None
    assert (body["values"], body["notes"]) == (None, [])


def test_values_in_a_league_that_is_not_yours_are_not_found(client: TestClient) -> None:
    response = client.get("/api/leagues/123/values")

    assert response.status_code == 404
