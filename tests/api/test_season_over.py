"""The weekly pages once the regular season is over, and before the next one begins. Nothing
here is real league data, and nothing calls an outside service."""

from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from sportstools.projections.models import Dataset, Schedule
from sportstools.projections.nflverse import NflverseError
from sportstools.promos.models import PENNSYLVANIA
from tests.api.builders import (
    Recorder,
    leagues_path,
    make_client,
    make_engine,
    make_settings,
)
from tests.fakes import LEAGUE_ID, game, league_json
from tests.waivers.builders import waiver_dataset, waiver_sleeper

LEAGUE_PAGES = ("lineup", "waivers", "values", "trade", "matchup", "playoffs")
PAGES = [
    "/api/overview",
    "/api/alerts",
    "/api/digest",
    "/api/exposure",
    *(f"/api/leagues/{LEAGUE_ID}/{page}" for page in LEAGUE_PAGES),
]
REVIEW_2026 = {"season": 2026, "week": None, "text": "Review the lineups you set in 2026"}

OVER = "The 2026 regular season is over, so there is no week left to look at."
UNTIL_2027 = (
    "The 2026 regular season is over, and there is no week to look at until the 2027 schedule "
    "is out."
)


@pytest.fixture
def recorder() -> Recorder:
    """The made-up league with free agents, not renewed for 2027 yet."""
    found = Recorder(waiver_sleeper())
    found.sleeper.routes[leagues_path(2027)] = []
    return found


@pytest.fixture
def client(recorder: Recorder, tmp_path: Path) -> TestClient:
    """The service with no statistics to read, as nflverse has none for a season not yet
    played: a page that got as far as them would say so with a 502."""

    def fail(seasons: list[int]) -> Dataset:
        raise NflverseError(f"Could not load the nflverse data: 404 for {seasons[-1]}")

    recorder.datasets = fail  # type: ignore[method-assign]
    return make_client(make_engine(recorder, make_settings(tmp_path)))


def says(recorder: Recorder, **fields: Any) -> None:
    recorder.sleeper.routes["/state/nfl"] |= fields


@pytest.mark.parametrize("path", PAGES)
@pytest.mark.parametrize(
    ("season_type", "week"), [("post", 1), ("post", 19), ("post", 0), ("off", 0), ("regular", 19)]
)
def test_every_weekly_page_says_the_season_is_over_and_links_to_its_review(
    recorder: Recorder, client: TestClient, season_type: str, week: int, path: str
) -> None:
    says(recorder, season_type=season_type, week=week)

    response = client.get(path)

    assert response.status_code == 404
    assert response.json() == {"detail": OVER, "review": REVIEW_2026}


@pytest.mark.parametrize("path", [page for page in PAGES if not page.endswith("playoffs")])
@pytest.mark.parametrize("week", [1, 18])
def test_no_week_of_the_season_over_is_shown_as_ahead(
    recorder: Recorder, client: TestClient, week: int, path: str
) -> None:
    says(recorder, season_type="post", week=1)

    response = client.get(path, params={"week": week})

    assert response.status_code == 404
    assert response.json() == {"detail": OVER, "review": REVIEW_2026}


@pytest.mark.parametrize("path", PAGES)
def test_the_last_season_is_named_once_the_leagues_are_the_next_one_s(
    recorder: Recorder, client: TestClient, path: str
) -> None:
    """With no league of 2027 yet, and a page of a league of 2026 kept open or bookmarked."""
    says(recorder, season_type="off", week=0, league_season="2027")

    response = client.get(path)

    assert response.status_code == 404
    assert response.json() == {"detail": UNTIL_2027, "review": REVIEW_2026}
    assert recorder.schedule_reads == [2027]


def out_2027(recorder: Recorder) -> Dataset:
    """2027's schedule, whose week 1 is on Thursday 9 September, after 2026's games."""
    first = datetime(2027, 9, 9, 20, 20, tzinfo=PENNSYLVANIA)
    games = [
        game(week, "KC", "DAL", season=2027, kickoff=first + timedelta(weeks=week - 1))
        for week in range(1, 19)
    ]
    dataset = waiver_dataset()
    recorder.schedule = Schedule([*dataset.schedule.games, *games])
    recorder.now = first - timedelta(days=30)
    return replace(dataset, schedule=recorder.schedule)


@pytest.mark.parametrize("path", PAGES)
def test_before_a_season_with_no_league_of_yours_the_last_one_is_named(
    recorder: Recorder, client: TestClient, path: str
) -> None:
    out_2027(recorder)
    recorder.sleeper.routes[leagues_path(2027)] = []
    says(recorder, season_type="pre", week=2, season="2027", league_season="2027")

    response = client.get(path)

    assert response.status_code == 404
    assert response.json() == {
        "detail": "The 2026 season is over, and Test Manager has no NFL leagues in 2027 yet.",
        "review": REVIEW_2026,
    }


def test_before_a_season_begins_its_weeks_are_offered_from_week_1(
    recorder: Recorder, tmp_path: Path
) -> None:
    dataset = out_2027(recorder)
    loaded: list[list[int]] = []

    def load(seasons: list[int]) -> Dataset:
        loaded.append(seasons)
        return dataset

    recorder.datasets = load  # type: ignore[method-assign]
    client = make_client(make_engine(recorder, make_settings(tmp_path)))
    recorder.sleeper.routes[leagues_path(2027)] = [league_json(season="2027")]
    says(recorder, season_type="pre", week=2, season="2027", league_season="2027")

    # Sleeper answers an empty list for a week whose matchups are not set yet.
    recorder.sleeper.routes[f"/league/{LEAGUE_ID}/matchups/1"] = []

    body = client.get("/api/alerts").json()

    assert (body["week"], body["current_week"]) == (1, 1)
    assert body["weeks"] == list(range(1, 19))
    assert loaded == [[2026, 2027]]


@pytest.mark.parametrize("leagues", ["2026", "2027"])
@pytest.mark.parametrize("week", [15, 17])
def test_in_the_regular_season_no_schedule_is_read_apart(
    recorder: Recorder, tmp_path: Path, week: int, leagues: str
) -> None:
    """The pages show 2026's leagues to its last week, also when Sleeper's are 2027's by then."""
    recorder.sleeper.routes[f"/league/{LEAGUE_ID}/matchups/17"] = []
    says(recorder, week=week, league_season=leagues)
    client = make_client(make_engine(recorder, make_settings(tmp_path)))

    body = client.get("/api/alerts").json()

    assert (body["season"], body["week"]) == (2026, week)
    assert recorder.schedule_reads == []
