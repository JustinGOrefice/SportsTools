"""The web service's pages for a made-up league that cuts the lowest score each week. Nothing
here is real league data."""

from fastapi.testclient import TestClient

from sportstools.lineup.guillotine import CUT
from sportstools.waivers.report import guillotine_last_bid
from sportstools.waivers.targets import CUT_WAIVERS
from tests.api.builders import Recorder
from tests.fakes import LEAGUE_ID, set_week
from tests.test_cli_guillotine import budgets, cutting

LINEUP = f"/api/leagues/{LEAGUE_ID}/lineup"
WAIVERS = f"/api/leagues/{LEAGUE_ID}/waivers"
TRADE = f"/api/leagues/{LEAGUE_ID}/trade"


def test_a_cut_team_is_told_so_on_the_lineup_tab_and_the_overview(
    recorder: Recorder, client: TestClient
) -> None:
    cutting(recorder.sleeper, 3, last_chopped_leg=13, mine_cut=True)

    body = client.get(LINEUP).json()
    team = client.get("/api/overview").json()["teams"][0]
    waivers = client.get(WAIVERS).json()["waivers"]

    assert (body["lineup"], body["skipped"]) == (None, CUT)
    assert (team["summary"], team["skipped"]) == (None, CUT)
    assert waivers["no_move"] == CUT_WAIVERS


def test_a_cut_team_has_no_trade_to_look_at(recorder: Recorder, client: TestClient) -> None:
    cutting(recorder.sleeper, 3, last_chopped_leg=13, mine_cut=True)

    body = client.get(TRADE).json()
    asked = client.get(TRADE, params={"give": "Rush", "get": "wire"}).json()

    assert (body["teams"], body["refused"]) == ([], CUT)
    assert (asked["trade"], asked["refused"]) == (None, CUT)


def test_the_trade_page_counts_the_weeks_the_teams_left_play(
    recorder: Recorder, client: TestClient
) -> None:
    """One team cut in week 4 leaves fifteen, who play to week 17, so week 16 is still one of
    the league's weeks: by the settings alone it would be over after week 15."""
    set_week(cutting(recorder.sleeper, 15, last_chopped_leg=4), 16)

    body = client.get(TRADE).json()

    assert body["refused"] is None
    assert [team["name"] for team in body["teams"]][:1] == ["Rival Manager"]
    # No line says the season is over and only later seasons count.
    assert body["counted"] is None


def test_a_league_that_cuts_a_team_each_week_shows_no_record(
    recorder: Recorder, client: TestClient
) -> None:
    before = client.get(LINEUP).json()["league"]["record"]
    cutting(recorder.sleeper, 3, last_chopped_leg=13)

    league = client.get(LINEUP).json()["league"]

    assert before == "8-5-1"
    assert (league["team_name"], league["record"]) == ("Synthetic Squad", None)


def test_the_waivers_tab_says_why_the_bid_passes_half_the_budget(
    recorder: Recorder, client: TestClient
) -> None:
    """In week 15 two teams are left, with $600 of your budget left and $300 of the
    rival's."""
    budgets(cutting(recorder.sleeper, 2, last_chopped_leg=14), 600, 300)

    first = client.get(WAIVERS).json()["waivers"]["targets"][0]

    assert first["reasons"][0] == (
        f"Suggested bid: $301 of the $600 you have left. {guillotine_last_bid(15)} No other "
        "team with players and a manager has more than $300 left."
    )
