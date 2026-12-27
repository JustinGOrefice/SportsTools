from collections.abc import Callable
from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path

import httpx
import pytest

from sportstools.api import engine as engine_module
from sportstools.api.engine import Engine, NotConfiguredError, NotFoundError, current_time
from sportstools.projections.history import PastSeasons
from sportstools.projections.models import Dataset, Schedule
from sportstools.projections.nflverse import DATASET_MAX_AGE, DUE_MAX_AGE
from sportstools.sleeper import SleeperClient
from sportstools.smart_bets.pushes import PushChances
from tests.api.builders import NOW, Recorder, ReviewRecorder, make_engine, make_settings
from tests.fakes import LEAGUE_ID, OTHER_LEAGUE_ID, standard_dataset
from tests.review.builders import without_game
from tests.waivers.builders import waiver_dataset, waiver_sleeper


def test_overview_covers_every_league(engine: Engine) -> None:
    found = engine.overview()

    assert found.user.name == "Test Manager"
    assert found.report.week == 15
    assert found.report.generated == NOW
    assert [team.entry.league.league_id for team in found.report.teams] == [
        LEAGUE_ID,
        OTHER_LEAGUE_ID,
    ]


def test_lineup_and_waivers_cover_one_league(recorder: Recorder, engine: Engine) -> None:
    # Week 16 is in the playoffs, whose next round Sleeper has not paired yet.
    recorder.sleeper.routes[f"/league/{LEAGUE_ID}/matchups/16"] = []

    lineup = engine.lineup(LEAGUE_ID, 16)
    waivers = engine.waivers(LEAGUE_ID)

    assert [team.entry.league.league_id for team in lineup.report.teams] == [LEAGUE_ID]
    assert lineup.report.week == 16
    assert [team.entry.league.league_id for team in waivers.report.teams] == [LEAGUE_ID]
    assert waivers.report.teams[0].advice is not None


def test_an_unknown_league_and_a_week_without_games_are_not_found(engine: Engine) -> None:
    with pytest.raises(NotFoundError, match="no league with that id"):
        engine.waivers("123")
    with pytest.raises(NotFoundError, match="no regular-season games in week 18"):
        engine.lineup(LEAGUE_ID, 18)


def test_no_username_reads_nothing(recorder: Recorder, tmp_path: Path) -> None:
    engine = make_engine(recorder, make_settings(tmp_path, username=None))

    with pytest.raises(NotConfiguredError):
        engine.overview()

    assert recorder.sleeper.requests == []
    assert recorder.seasons == []


def test_the_projections_are_kept_between_requests(recorder: Recorder, engine: Engine) -> None:
    engine.overview()
    engine.lineup(LEAGUE_ID)
    recorder.now += timedelta(seconds=DATASET_MAX_AGE - 1)
    engine.waivers(LEAGUE_ID)

    # Two seasons of results, loaded once.
    assert recorder.seasons == [[2025, 2026]]


def test_the_projections_are_built_again_once_the_results_are_due(
    recorder: Recorder, engine: Engine
) -> None:
    engine.overview()
    recorder.now += timedelta(seconds=DATASET_MAX_AGE)
    engine.overview(15)

    assert recorder.seasons == [[2025, 2026], [2025, 2026]]


def test_a_dataset_already_hours_old_is_kept_only_until_it_is_due(tmp_path: Path) -> None:
    # Built five hours before the engine reads it, as a dataset kept in the cache may be.
    built = NOW - timedelta(hours=5)
    recorder = ReviewRecorder(waiver_sleeper(), replace(waiver_dataset(), fetched_at=built))
    engine = make_engine(recorder, make_settings(tmp_path))

    engine.overview()
    recorder.now = built + timedelta(seconds=DATASET_MAX_AGE - 1)
    engine.overview()
    recorder.now += timedelta(seconds=1)
    engine.overview()

    # Six hours from when it was built, not from when it was read.
    assert recorder.seasons == [[2025, 2026], [2025, 2026]]


def test_a_dataset_due_when_it_is_read_is_still_shared_by_pages_opened_together(
    tmp_path: Path,
) -> None:
    built = NOW - timedelta(seconds=DATASET_MAX_AGE + 60)
    recorder = ReviewRecorder(waiver_sleeper(), replace(waiver_dataset(), fetched_at=built))
    engine = make_engine(recorder, make_settings(tmp_path))

    engine.overview()
    recorder.now += timedelta(seconds=DUE_MAX_AGE - 1)
    engine.lineup(LEAGUE_ID)
    recorder.now += timedelta(seconds=1)
    engine.overview()

    assert recorder.seasons == [[2025, 2026], [2025, 2026]]


class SlowRecorder(ReviewRecorder):
    """Takes six minutes to hand the engine its dataset, as a slow download may."""

    def datasets(self, seasons: list[int]) -> Dataset:
        self.now += timedelta(minutes=6)
        return super().datasets(seasons)


def test_a_dataset_slow_to_build_is_shared_for_five_minutes_from_when_it_is_ready(
    tmp_path: Path,
) -> None:
    built = NOW - timedelta(seconds=DATASET_MAX_AGE + 60)
    recorder = SlowRecorder(waiver_sleeper(), replace(waiver_dataset(), fetched_at=built))
    engine = make_engine(recorder, make_settings(tmp_path))

    engine.overview()
    engine.lineup(LEAGUE_ID)
    recorder.now += timedelta(seconds=DUE_MAX_AGE - 1)
    engine.overview()
    recorder.now += timedelta(seconds=1)
    engine.overview()

    # Five minutes from when the first build was done, not from when it began.
    assert recorder.seasons == [[2025, 2026], [2025, 2026]]


def test_each_request_reads_sleeper_through_a_new_client(
    recorder: Recorder, engine: Engine
) -> None:
    engine.overview()
    engine.overview(refresh=True)

    assert recorder.refreshes == [False, True]


def test_a_failed_request_does_not_block_the_next(recorder: Recorder, engine: Engine) -> None:
    with pytest.raises(NotFoundError):
        engine.lineup("123")

    assert engine.overview().report.teams


def test_the_engine_reads_sleeper_and_nflverse_itself(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Without the test doubles: the client and the loader are the real ones, pointed at
    the cache directory. Neither is allowed to reach the network here."""
    made: list[SleeperClient] = []
    loaded: list[tuple[list[int], Path]] = []

    class OfflineClient(SleeperClient):
        def __init__(self, **kwargs: object) -> None:
            def refuse(request: httpx.Request) -> httpx.Response:
                return httpx.Response(503)

            http = httpx.Client(transport=httpx.MockTransport(refuse), base_url="https://x.test")
            super().__init__(http=http, max_retries=0, **kwargs)  # type: ignore[arg-type]
            self.kwargs = kwargs
            made.append(self)

    def load(
        seasons: list[int], cache_dir: Path, cache: object, *, clock: Callable[[], float]
    ) -> Dataset:
        loaded.append((seasons, cache_dir))
        # The age of the statistics goes by the same clock as everything else the engine does.
        assert clock() == NOW.timestamp()
        return standard_dataset()

    monkeypatch.setattr(engine_module, "SleeperClient", OfflineClient)

    def load_games(season: int, cache_dir: Path, cache: object) -> Schedule:
        loaded.append(([season], cache_dir))
        return standard_dataset().schedule

    monkeypatch.setattr(engine_module, "load_dataset", load)
    monkeypatch.setattr(engine_module, "load_schedule", load_games)
    engine = Engine(make_settings(tmp_path), clock=lambda: NOW)

    with engine._open_client(True) as first, engine._open_client(False) as second:
        assert first.kwargs["refresh"] is True
        assert second.kwargs["refresh"] is False
        # Every client waits on the same limiter, so requests share Sleeper's allowance.
        assert first.kwargs["limiter"] is second.kwargs["limiter"]
    assert engine._load_dataset([2025, 2026]).logs
    assert engine._load_schedule(2026).has_games(2026, 15)
    nflverse = tmp_path / "cache" / "nflverse"
    assert loaded == [([2025, 2026], nflverse), ([2026], nflverse)]
    assert len(made) == 2


def test_the_clock_has_a_time_zone() -> None:
    assert current_time().tzinfo is not None


def test_the_engine_reads_past_results_for_pushes_from_nflverse_itself(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    loaded: list[tuple[Path, date]] = []

    def load(cache_dir: Path, cache: object, today: date) -> PushChances:
        loaded.append((cache_dir, today))
        return PushChances([], min_games=1)

    monkeypatch.setattr(engine_module, "load_push_chances", load)
    engine = Engine(make_settings(tmp_path))

    assert engine._load_pushes(date(2026, 12, 10)).spread(3.0) is None
    assert loaded == [(tmp_path / "cache" / "nflverse", date(2026, 12, 10))]


def test_the_engine_reads_the_seasons_before_a_draft_from_nflverse_itself(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    loaded: list[tuple[int, Path]] = []

    def load(season: int, cache_dir: Path, cache: object) -> PastSeasons:
        loaded.append((season, cache_dir))
        return PastSeasons(season)

    monkeypatch.setattr(engine_module, "load_past_seasons", load)
    engine = Engine(make_settings(tmp_path))

    # What each week's `history` is, where nothing else is given.
    assert engine._past(2027) == PastSeasons(2027)
    assert loaded == [(2027, tmp_path / "cache" / "nflverse")]


def test_a_dataset_that_waits_for_a_game_s_statistics_is_read_again_in_five_minutes(
    tmp_path: Path,
) -> None:
    # Eight hours after the last game of week 14 kicked off.
    waiting = without_game(waiver_dataset(), 14, "KC", after=timedelta(hours=8))
    recorder = ReviewRecorder(waiver_sleeper(), waiting)
    assert waiting.fetched_at is not None
    recorder.now = waiting.fetched_at
    engine = make_engine(recorder, make_settings(tmp_path))

    engine.overview()
    recorder.now += timedelta(seconds=DUE_MAX_AGE - 1)
    engine.overview()
    assert len(recorder.seasons) == 1
    recorder.now += timedelta(seconds=1)
    engine.overview()

    assert len(recorder.seasons) == 2
