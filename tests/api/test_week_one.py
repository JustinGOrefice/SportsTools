"""Every page of the web app in week 1 of a season nflverse has no statistics of yet: what
the service answers.

The engine loads its data as it does for the owner, through the real `nflreadpy`, with only
Sleeper and nflverse's download server stood in for. Nothing here is real league data.
"""

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
import requests
from fastapi.testclient import TestClient

from sportstools.api import engine as engine_module
from sportstools.api.engine import Engine
from sportstools.backtest.command import standard_rules
from tests.api.builders import FROM_APP, Recorder, leagues_from, make_client, make_settings
from tests.fakes import LEAGUE_ID
from tests.new_season import (
    FRIDAY,
    LAST,
    SCHEDULE,
    SEASON,
    STATS,
    NflverseServer,
    frame,
    new_season_files,
    new_season_sleeper,
    schedule_rows,
)

LEAGUE = f"/api/leagues/{LEAGUE_ID}"
GAIN = "Projected points: 55.2 now, 65.3 with these changes (+10.1)."
# Each weekly page, and the part of its answer that says it answered. The figures are the
# baseline's, from last season's games.
WEEKLY: dict[str, tuple[Callable[[Any], object], object]] = {
    "/api/overview": (lambda page: page["teams"][0]["summary"], GAIN),
    "/api/alerts": (lambda page: page["heading"], "Lineup alerts for week 1 of 2027: 1 to look at"),
    "/api/exposure": (
        lambda page: [item["text"] for item in page["sections"][0]["items"]],
        [f"{game}, Sun Sep 12, 1:00 PM EDT" for game in ("DAL at KC", "BUF at MIA", "GB at DET")],
    ),
    f"{LEAGUE}/lineup": (lambda page: page["lineup"]["summary"], GAIN),
    f"{LEAGUE}/waivers": (
        lambda page: page["waivers"]["no_move"],
        "No move this week: nobody available clearly beats your bench.",
    ),
    f"{LEAGUE}/matchup": (
        lambda page: page["matchup"]["headline"][0],
        "Chance to win: >99% with your lineup as set, >99% with the start/sit changes.",
    ),
    f"{LEAGUE}/trade?give=102&get=201": (
        lambda page: page["trade"]["verdict"],
        "Worth making: it clearly adds points to your lineups.",
    ),
    f"{LEAGUE}/values": (
        lambda page: page["values"]["yours"]["rows"][0],
        ["Quinn Backer (QB, KC)", "269.9", "+269.9", "15 wk"],
    ),
    f"{LEAGUE}/playoffs": (
        lambda page: page["playoffs"]["headline"],
        ["Chance to win the title: >99%. Chance to reach the final: >99%."],
    ),
}
REVIEWS = ["/api/review", "/api/review/draft", "/api/review/trades", "/api/review/waivers"]


@pytest.fixture
def nflverse(monkeypatch: pytest.MonkeyPatch) -> NflverseServer:
    server = NflverseServer(new_season_files())
    server.install(monkeypatch)
    return server


@pytest.fixture
def recorder() -> Recorder:
    """The league in week 1 of the new season, with none of the user's before last season."""
    recorder = Recorder(leagues_from(new_season_sleeper(), LAST))
    recorder.now = recorder.fetched = FRIDAY
    return recorder


@pytest.fixture
def client(recorder: Recorder, nflverse: NflverseServer, tmp_path: Path) -> TestClient:
    """The service with its own loader of nflverse's data, where other tests hand it some."""
    settings = make_settings(tmp_path)
    return make_client(Engine(settings, clients=recorder.clients, clock=recorder.clock))


@pytest.mark.parametrize("path", WEEKLY)
def test_each_weekly_page_answers_from_last_season_s_games(path: str, client: TestClient) -> None:
    part, expected = WEEKLY[path]

    response = client.get(path)

    assert response.status_code == 200
    page = response.json()
    assert (page["season"], page["week"]) == (SEASON, 1)
    assert part(page) == expected


@pytest.mark.parametrize("path", REVIEWS)
def test_a_review_opens_on_the_new_season_and_offers_the_one_before(
    path: str, client: TestClient
) -> None:
    page = client.get(path).json()

    assert (page["season"], page["seasons"]) == (SEASON, [SEASON, LAST])
    assert page["message"] == "No week of 2027 is finished yet, so there is nothing to review."


def test_before_the_nfl_sets_its_schedule_a_review_still_opens(
    nflverse: NflverseServer, client: TestClient
) -> None:
    # Sleeper may move on to the new season months before the NFL sets its schedule.
    rows = [row for row in schedule_rows() if row["season"] != SEASON]
    nflverse.files[SCHEDULE] = frame(rows)

    for path in REVIEWS:
        page = client.get(path).json()
        assert page["message"].startswith("No week of 2027 is finished yet")
    weekly = client.get("/api/overview")
    assert weekly.status_code == 404
    assert weekly.json() == {
        "detail": "The schedule has no regular-season games in week 1 of 2027."
    }


def test_the_backtest_page_replays_the_season_before(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The made-up league has enough players for leagues of two teams.
    monkeypatch.setattr(engine_module, "standard_rules", lambda: standard_rules(teams=2))

    response = client.post("/api/backtest/run", headers=FROM_APP)

    assert response.status_code == 200
    assert "17 finished weeks replayed" in response.text


@pytest.mark.parametrize("path", [*WEEKLY, *REVIEWS])
@pytest.mark.parametrize(
    ("failure", "played", "said"),
    [
        (requests.exceptions.ConnectionError("no network"), 0, "no network"),
        # The first game has been played, so its statistics are not still to come.
        (404, 1, "404 Client Error"),
    ],
    ids=["no network", "a game played"],
)
def test_any_other_failure_is_a_bad_gateway(  # noqa: PLR0913, PLR0917 - the fixtures and the cases' parts
    failure: int | Exception,
    played: int,
    said: str,
    path: str,
    nflverse: NflverseServer,
    client: TestClient,
) -> None:
    nflverse.failures[STATS.format(SEASON)] = failure
    nflverse.files[SCHEDULE] = frame(schedule_rows(played))

    response = client.get(path)

    assert response.status_code == 502
    detail = response.json()["detail"]
    assert detail.startswith("Could not load the nflverse data: Failed to download ")
    assert said in detail
