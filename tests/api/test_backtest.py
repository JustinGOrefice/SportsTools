"""The backtest page, run on made-up seasons. Nothing here reads nflverse or a real league."""

from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from sportstools.api import engine as engine_module
from sportstools.api.app import NOT_FROM_APP
from sportstools.api.engine import Engine
from sportstools.api.reports import BACKTEST_HOW
from sportstools.backtest.command import standard_rules
from sportstools.backtest.page import FROM_APP as RUN_FROM_APP
from sportstools.backtest.report import ACCURACY_NOTE, CHART_NOTE, NO_CALLS, TITLE
from sportstools.projections.models import Dataset
from sportstools.projections.nflverse import ATTRIBUTION
from sportstools.store import FILE_NAME
from tests.api.builders import FROM_APP, Recorder, make_client, make_engine, make_settings
from tests.backtest.builders import season_dataset

NOW = datetime(2026, 12, 10, 23, 30, tzinfo=UTC)

RUN = "/api/backtest/run"


class Seasons(Recorder):
    """Hands the engine three made-up seasons, and can do something while it loads them."""

    during: Callable[[], None] | None = None

    def datasets(self, seasons: list[int]) -> Dataset:
        self.seasons.append(seasons)
        if self.during is not None:
            self.during()
        return season_dataset((2024, 2025, 2026))


@pytest.fixture
def recorder(recorder: Recorder) -> Seasons:
    seasons = Seasons(recorder.sleeper)
    seasons.now = NOW
    return seasons


@pytest.fixture(autouse=True)
def two_teams(monkeypatch: pytest.MonkeyPatch) -> None:
    """The made-up seasons have four teams' worth of players, enough for leagues of two."""
    monkeypatch.setattr(engine_module, "standard_rules", lambda: standard_rules(teams=2))


def test_before_any_run_the_page_says_what_a_backtest_is(client: TestClient) -> None:
    assert client.get("/api/backtest").json() == {
        "run": None,
        "running": False,
        "how": list(BACKTEST_HOW),
    }


def test_a_run_is_refused_unless_the_web_app_asks(client: TestClient, recorder: Seasons) -> None:
    response = client.post(RUN)

    assert response.status_code == 403
    assert response.json() == {"detail": NOT_FROM_APP}
    assert recorder.seasons == []


def test_a_run_shows_the_tables_the_command_line_prints(
    client: TestClient, recorder: Seasons
) -> None:
    response = client.post(RUN, headers=FROM_APP)

    assert response.status_code == 200
    page = response.json()
    run = page["run"]
    assert page["running"] is False
    # The latest season, the one before it and the one their projections rest on.
    assert recorder.seasons == [[2024, 2025, 2026]]
    assert (run["title"], run["source"]) == (TITLE, RUN_FROM_APP)
    assert datetime.fromisoformat(run["generated"]) == NOW
    assert run["setup"][:3] == [
        "Seasons 2025 and 2026: 12 finished weeks replayed, 336 projections graded.",
        "Scoring: standard, with 0.5 points for each reception.",
        "Projections: the baseline, an average of each player's recent games.",
    ]
    assert run["calls_title"].startswith("Start/sit calls: ")
    bands = run["bands"]
    assert bands["header"] == [
        "Stated",
        "Calls",
        "Average stated",
        "Right",
        "Difference",
        "Verdict",
    ]
    assert bands["rows"][-1][0] == "All calls"
    assert all(len(row) == len(bands["header"]) for row in bands["rows"])
    # A point for each band of the table, as numbers the page can draw.
    assert [point["label"] for point in run["chart"]] == [row[0] for row in bands["rows"][:-1]]
    assert all(0.0 <= point["right"] <= 1.0 for point in run["chart"])
    assert run["chart_note"] == CHART_NOTE
    assert any(line.startswith("Brier score: ") for line in run["scores"])
    assert any(line.startswith("Best-fitting spread: ") for line in run["scores"])
    assert run["accuracy_title"] == (
        "Projections against results, for players projected for 5 points or more"
    )
    assert run["accuracy"]["header"][0] == "Position"
    assert run["accuracy"]["rows"]
    assert run["accuracy_note"] == ACCURACY_NOTE
    assert run["notes"][-1] == ATTRIBUTION

    # The page keeps showing the run, though these settings name no store to keep it in.
    assert client.get("/api/backtest").json() == page


def test_a_run_goes_by_the_day_in_eastern_time(client: TestClient, recorder: Seasons) -> None:
    # 10 PM Eastern on 31 August, which is September, when a season starts, on a clock in UTC.
    recorder.now = datetime(2026, 9, 1, 2, tzinfo=UTC)

    run = client.post(RUN, headers=FROM_APP).json()["run"]

    assert recorder.seasons == [[2023, 2024, 2025]]
    assert "Seasons 2024 and 2025: " in run["setup"][0]
    assert run["generated"] == "2026-08-31T22:00:00-04:00"


def test_a_run_replays_the_projection_source_in_the_settings(
    recorder: Seasons, tmp_path: Path
) -> None:
    settings = make_settings(tmp_path, projection_source="model")

    page = make_client(make_engine(recorder, settings)).post(RUN, headers=FROM_APP).json()

    assert page["run"]["setup"][2] == (
        "Projections: the usage model, built from snaps, targets, carries, the matchup and "
        "team totals."
    )


def test_a_run_is_kept_in_the_store_for_the_next_start(recorder: Seasons, tmp_path: Path) -> None:
    settings = make_settings(tmp_path, data_dir=tmp_path / "data")

    run = make_client(make_engine(recorder, settings)).post(RUN, headers=FROM_APP).json()["run"]
    later = make_client(make_engine(recorder, settings)).get("/api/backtest").json()

    assert (tmp_path / "data" / FILE_NAME).is_file()
    assert later["run"] == run


def test_only_one_backtest_runs_at_a_time(client: TestClient, recorder: Seasons) -> None:
    seen: list[tuple[int, object]] = []

    def meanwhile() -> None:
        recorder.during = None
        second = client.post(RUN, headers=FROM_APP)
        seen.append((second.status_code, second.json()["detail"]))
        seen.append((200, client.get("/api/backtest").json()["running"]))

    recorder.during = meanwhile

    assert client.post(RUN, headers=FROM_APP).status_code == 200
    assert seen == [
        (409, "A backtest is already running. This page shows it once it is done."),
        (200, True),
    ]
    assert client.get("/api/backtest").json()["running"] is False


def test_seasons_with_no_finished_week_cannot_be_replayed(
    engine: Engine, recorder: Seasons
) -> None:
    recorder.now = datetime(2031, 12, 10, tzinfo=UTC)

    response = make_client(engine).post(RUN, headers=FROM_APP)

    assert response.status_code == 409
    assert response.json() == {"detail": "Nflverse has no finished week to replay in 2030 or 2031."}
    # The engine is free to run another afterwards.
    assert make_client(engine).get("/api/backtest").json()["running"] is False


def test_leagues_too_large_for_the_players_grade_no_call(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(engine_module, "standard_rules", lambda: standard_rules(teams=40))

    run = client.post(RUN, headers=FROM_APP).json()["run"]

    assert run["calls_title"] == NO_CALLS
    assert (run["bands"], run["chart"], run["scores"]) == (None, [], [])
