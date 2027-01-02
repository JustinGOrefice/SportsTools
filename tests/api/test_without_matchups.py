"""What the web app's pages say when Sleeper does not give a league's matchups of the week, in the
league's playoffs (#599). Every league, team and player here is made up."""

from fastapi.testclient import TestClient

from sportstools.exposure.report import LEFT_OUT
from sportstools.lineup.alerts import GAME_UNREAD
from sportstools.lineup.matchup_report import UNREAD
from tests.api.builders import Recorder
from tests.fakes import LEAGUE_ID

MATCHUPS = f"/league/{LEAGUE_ID}/matchups/15"
LINEUP = f"/api/leagues/{LEAGUE_ID}/lineup"


def test_the_lineup_pages_go_on_and_say_that_a_game_is_not_known(
    recorder: Recorder, client: TestClient
) -> None:
    sides = recorder.sleeper.routes.pop(MATCHUPS)

    team = client.get("/api/overview").json()["teams"][0]
    alerted = client.get("/api/alerts").json()["teams"][0]
    lineup = client.get(LINEUP).json()["lineup"]

    assert team["alerts"] == len(alerted["alerts"]) == 1
    assert alerted["remark"] == GAME_UNREAD
    assert team["summary"] == lineup["summary"]
    assert lineup["summary"].endswith(f" No changes to make. {GAME_UNREAD}")

    # Once Sleeper gives them again, so does the next page.
    recorder.sleeper.routes[MATCHUPS] = sides
    alerts_back = client.get("/api/alerts").json()["teams"][0]
    lineup_back = client.get(LINEUP).json()["lineup"]
    assert alerts_back == alerted | {"remark": None}
    assert f"{lineup_back['summary']} {GAME_UNREAD}" == lineup["summary"]


def test_exposure_gives_the_reason_a_league_is_left_out(
    recorder: Recorder, client: TestClient
) -> None:
    del recorder.sleeper.routes[MATCHUPS]

    body = client.get("/api/exposure").json()

    (left_out,) = body["sections"]
    assert left_out["title"] == LEFT_OUT
    assert left_out["items"][0] == {"text": f"Synthetic League: {UNREAD}", "items": []}


def test_the_matchup_page_still_says_that_sleeper_did_not_give_them(
    recorder: Recorder, client: TestClient
) -> None:
    del recorder.sleeper.routes[MATCHUPS]

    answer = client.get(f"/api/leagues/{LEAGUE_ID}/matchup")

    assert answer.status_code == 502
    assert MATCHUPS in answer.text
