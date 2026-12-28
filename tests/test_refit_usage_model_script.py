"""`scripts/refit_usage_model.py`: the fit of the usage model's settings on some seasons and
its test on others. Every player, game and season here is made up; no data is read, and the
replays in most tests are stand-ins whose projections follow one setting."""

import importlib.util
import math
import pickle
import sys
from collections.abc import Callable, Sequence
from concurrent.futures import Future
from dataclasses import fields
from pathlib import Path
from types import ModuleType
from typing import Any, ClassVar

import pytest

from sportstools.backtest.command import standard_scoring
from sportstools.projections.model import FITTED_SEASONS, ModelConfig
from sportstools.projections.models import Dataset, Game, GameLog, Schedule
from tests.backtest.builders import season_dataset

SCRIPT = Path(__file__).parents[1] / "scripts" / "refit_usage_model.py"

Key = tuple[int, int, str]


@pytest.fixture(scope="module")
def script() -> ModuleType:
    spec = importlib.util.spec_from_file_location("refit_usage_model_script", SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    # A dataclass looks its module up by name.
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


KEYS: list[Key] = [
    (season, week, player) for season in (2014, 2015) for week in (1, 2) for player in "ab"
]


def following(name: str, scale: float, actual: float) -> Any:
    """A stand-in replay that projects every player `scale` times the setting `name`, and
    in which each scores `actual`. It counts the replays it is asked for."""

    def replay(seasons: Sequence[int], config: ModelConfig) -> dict[Key, tuple[float, float]]:
        replay.calls += 1  # type: ignore[attr-defined]
        projected = scale * getattr(config, name)
        return {key: (projected, actual) for key in KEYS if key[0] in seasons}

    replay.calls = 0  # type: ignore[attr-defined]
    return replay


def test_every_setting_has_steps_that_hold_todays_value(script: ModuleType) -> None:
    names = [item.name for item in fields(ModelConfig)]
    assert list(script.setting_names()) == names
    assert set(script.STEPS) == set(names)
    for name in names:
        assert getattr(ModelConfig(), name) in script.STEPS[name], name
    assert set(names) >= script.FRACTIONS
    assert (script.FIT_FIRST, script.FIT_LAST) == FITTED_SEASONS


def test_the_typical_miss_is_the_root_of_the_average_squared_miss(script: ModuleType) -> None:
    points = {KEYS[0]: (10.0, 13.0), KEYS[1]: (10.0, 6.0), KEYS[2]: (1.0, 9.0)}
    assert script.typical_miss(points, KEYS[:2]) == pytest.approx(math.sqrt(12.5))
    assert script.typical_miss(points, []) is None
    assert script.graded_keys(points, 5.0) == {KEYS[0], KEYS[1]}


def test_a_setting_keeps_the_step_with_the_smallest_miss(script: ModuleType) -> None:
    # Projected 20 x snap_weight against 12 scored: 0.6 fits exactly.
    replay = following("snap_weight", 20.0, 12.0)
    found = script.fit_setting("snap_weight", ModelConfig(), replay, [2014, 2015], frozenset(KEYS))
    assert found.today == 0.5
    assert found.value == 0.6
    assert [value for value, _ in found.tried] == list(script.STEPS["snap_weight"])
    assert replay.calls == len(script.STEPS["snap_weight"])


def test_a_best_step_at_the_end_is_followed_beyond_it(script: ModuleType) -> None:
    # Projected 2 x yards_prior against 16 scored: 8 fits, past the last step, 4.
    replay = following("yards_prior", 2.0, 16.0)
    found = script.fit_setting("yards_prior", ModelConfig(), replay, [2014], frozenset(KEYS))
    assert found.value == 8.0
    assert [value for value, _ in found.tried][-4:] == [5.0, 6.0, 7.0, 8.0]


def test_a_fraction_goes_no_further_than_one(script: ModuleType) -> None:
    # 20 x snap_weight against 30 scored would fit 1.5, but a share stops at 1.
    found = script.fit_setting(
        "snap_weight", ModelConfig(), following("snap_weight", 20.0, 30.0), [2014], frozenset(KEYS)
    )
    assert found.value == 1.0
    assert max(value for value, _ in found.tried) == 1.0


def test_a_prior_goes_no_lower_than_zero(script: ModuleType) -> None:
    # Projected 10 + share_prior against nothing scored: 0 fits best, and nothing below it.
    def replay(seasons: Sequence[int], config: ModelConfig) -> dict[Key, tuple[float, float]]:
        return {key: (10.0 + config.share_prior, 0.0) for key in KEYS}

    found = script.fit_setting("share_prior", ModelConfig(), replay, [2014], frozenset(KEYS))
    assert found.value == 0.0
    assert min(value for value, _ in found.tried) == 0.0


def test_the_next_step_beyond_follows_the_gap_at_that_end(script: ModuleType) -> None:
    assert script._beyond("yards_prior", [1.0, 2.0, 4.0], upward=True) == 6.0
    assert script._beyond("yards_prior", [1.0, 2.0, 4.0], upward=False) == 0.0
    assert script._beyond("yards_prior", [0.0, 1.0], upward=False) is None
    for share in ("handoff", *script.USAGE_DECAYS):
        assert script._beyond(share, [0.8, 1.0], upward=True) is None
    assert script._beyond("team_prior", [3.0], upward=True) == 6.0


def test_a_fit_goes_round_until_a_pass_changes_nothing(script: ModuleType) -> None:
    logged: list[str] = []
    replay = following("snap_weight", 20.0, 12.0)
    config, found = script.fit(
        ["snap_weight", "limit"],
        replay,
        [2014],
        frozenset(KEYS),
        passes=3,
        log=logged.append,
    )
    assert config == ModelConfig(snap_weight=0.6)
    assert [item.name for item in found] == ["snap_weight", "limit"]
    # The second pass moves nothing, so there is no third.
    assert logged == [
        "  pass 1, snap_weight: 0.6 (today 0.5)",
        "  pass 1, limit: 0.2 (today 0.2)",
        "  pass 2, snap_weight: 0.6 (today 0.5)",
        "  pass 2, limit: 0.2 (today 0.2)",
    ]


def test_a_fit_replays_no_set_of_settings_twice(script: ModuleType) -> None:
    replay = following("snap_weight", 20.0, 12.0)
    known = {ModelConfig(): 2.0}
    script.fit(
        ["snap_weight", "limit"],
        replay,
        [2014],
        frozenset(KEYS),
        passes=2,
        log=lambda _: None,
        known=known,
    )
    # Each step tried once, less the ones already known: today's snap_weight, given, and
    # limit's 0.2 with snap_weight at 0.6, snap_weight's winning step. The second pass
    # replays nothing.
    steps = len(script.STEPS["snap_weight"]) + len(script.STEPS["limit"])
    assert replay.calls == steps - 2
    assert known == {ModelConfig(): 2.0}


def test_a_change_that_cuts_every_miss_does_better(script: ModuleType) -> None:
    today = {key: (10.0, 12.0 + index % 3) for index, key in enumerate(KEYS)}
    changed = {key: (12.0, 12.0 + index % 3) for index, key in enumerate(KEYS)}
    result = script.compare("snap_weight 0.5 to 0.6", today, changed, KEYS)
    assert result.players == len(KEYS)
    assert result.weeks == 4
    assert result.after < result.before
    assert result.change < 0
    assert result.better


def test_a_change_inside_its_margin_is_not_better(script: ModuleType) -> None:
    scored = [18.0, 2.0, 15.0, 5.0, 11.0, 9.0, 16.0, 4.0]
    today = {key: (10.0, actual) for key, actual in zip(KEYS, scored, strict=True)}
    changed = {key: (10.5, actual) for key, actual in zip(KEYS, scored, strict=True)}
    result = script.compare("x", today, changed, KEYS)
    assert not result.better
    assert script.compare("x", today, {}, KEYS) is None


def test_one_week_gives_no_margin(script: ModuleType) -> None:
    today = {KEYS[0]: (10.0, 12.0), KEYS[1]: (10.0, 12.0)}
    changed = {KEYS[0]: (12.0, 12.0), KEYS[1]: (12.0, 12.0)}
    result = script.compare("x", today, changed, KEYS[:2])
    assert result.margin is None
    assert not result.better


def test_the_test_grades_each_moved_setting_alone_then_together(script: ModuleType) -> None:
    def replay(seasons: Sequence[int], config: ModelConfig) -> dict[Key, tuple[float, float]]:
        projected = 20.0 * config.snap_weight + 10.0 * (config.limit - 0.2)
        return {key: (projected, 13.0 + key[1] % 2) for key in KEYS if key[0] in seasons}

    found = [
        script.Fitted("snap_weight", 0.5, 0.6, ((0.6, 1.0),)),
        script.Fitted("limit", 0.2, 0.3, ((0.3, 1.0),)),
        script.Fitted("handoff", 0.4, 0.4, ((0.4, 1.0),)),
    ]
    fitted = ModelConfig(snap_weight=0.6, limit=0.3)
    results = script.test(found, fitted, replay, [2015], 5.0)
    assert [result.label for result in results] == [
        "snap_weight 0.5 to 0.6",
        "limit 0.2 to 0.3",
        "snap_weight on top of limit",
        "limit on top of snap_weight",
        "every fitted value",
    ]
    assert all(result.players == 4 for result in results)
    assert script.test(found[2:], ModelConfig(), replay, [2015], 5.0) == []


def test_the_changes_that_do_better_alone_are_tried_together(script: ModuleType) -> None:
    # Against 14 scored, today's settings project 10. The first two each bring that nearer,
    # and the third takes it further away.
    def replay(seasons: Sequence[int], config: ModelConfig) -> dict[Key, tuple[float, float]]:
        projected = 20.0 * config.snap_weight + 5.0 * (config.handoff - 0.4)
        projected -= 10.0 * (config.limit - 0.2)
        return {key: (projected, 14.0) for key in KEYS if key[0] in seasons}

    found = [
        script.Fitted("snap_weight", 0.5, 0.6, ()),
        script.Fitted("limit", 0.2, 0.3, ()),
        script.Fitted("handoff", 0.4, 0.6, ()),
    ]
    fitted = ModelConfig(snap_weight=0.6, limit=0.3, handoff=0.6)
    results = script.test(found, fitted, replay, [2014, 2015], 5.0)

    assert [(result.label, result.better) for result in results] == [
        ("snap_weight 0.5 to 0.6", True),
        ("limit 0.2 to 0.3", False),
        ("handoff 0.4 to 0.6", True),
        ("those 2 that do better alone, together", True),
        ("snap_weight on top of handoff", True),
        ("handoff on top of snap_weight", True),
        ("every fitted value", True),
    ]
    # Together they project 13, and the limit takes 1 off again.
    assert [(result.before, result.after) for result in results[3:]] == [
        pytest.approx(pair) for pair in ((4.0, 1.0), (3.0, 1.0), (2.0, 1.0), (4.0, 2.0))
    ]
    # With nothing left out, they are every fitted value, which is tested once.
    both = [found[0], found[2]]
    config = ModelConfig(snap_weight=0.6, handoff=0.6)
    labels = [one.label for one in script.test(both, config, replay, [2014, 2015], 5.0)]
    assert labels[2:] == [
        "snap_weight on top of handoff",
        "handoff on top of snap_weight",
        "every fitted value",
    ]


def test_the_report_names_each_setting_and_each_verdict(script: ModuleType) -> None:
    found = [script.Fitted("snap_weight", 0.5, 0.6, ((0.6, 6.4), (0.5, 6.5)))]
    results = [
        script.Test("snap_weight 0.5 to 0.6", 100, 10, 6.5, 6.4, -1.2, 0.5),
        script.Test("every fitted value", 100, 1, 6.5, 6.45, -0.6, None),
    ]
    lines = script.report(found, results, [2013, 2019], [2020, 2026], 0.5)
    alone = (
        "  snap_weight 0.5 to 0.6: typical miss 6.5000 to 6.4000, squared miss -1.2000 "
        "± 0.5000 over 100 players in 10 weeks, better"
    )
    together = (
        "  every fitted value: typical miss 6.5000 to 6.4500, squared miss -0.6000 "
        "no margin over 100 players in 1 weeks, not better by more than the margin"
    )
    assert lines == [
        "Usage model, 0.5 points a reception, fitted on 2013 to 2019:",
        "  snap_weight: today 0.5, fitted 0.6 (0.5 6.5000, 0.6 6.4000)",
        (
            "Tested on 2020 to 2026, against today's settings, or against those named after "
            "'on top of':"
        ),
        alone,
        together,
    ]
    assert script.report([], [], [2013], [2014], 0)[-1] == "  no setting moved, so nothing to test"


def log(season: int, week: int, team: str, opponent: str, **stats: float) -> GameLog:
    return GameLog(season, week, team, opponent, stats)


def test_replay_points_projects_each_finished_week_from_the_weeks_before(
    script: ModuleType,
) -> None:
    games = [
        Game(season, week, "BUF", "MIA", played=(season, week) != (2026, 3))
        for season in (2025, 2026)
        for week in (1, 2, 3)
    ]
    weeks = [(2025, 1), (2025, 2), (2025, 3), (2026, 1), (2026, 2)]
    logs = {
        "1": [log(s, w, "BUF", "MIA", rec=5.0, rec_yd=60.0) for s, w in weeks],
        "2": [log(2026, 2, "MIA", "BUF", rush_yd=50.0)],
        # A team defence, which the usage model's settings do not move.
        "BUF": [log(s, w, "BUF", "MIA", sack=2.0, pts_allow=20.0) for s, w in weeks],
    }
    dataset = Dataset(logs, {"1": "WR", "2": "RB", "BUF": "DEF"}, Schedule(games))
    points = script.replay_points(dataset, [2026], ModelConfig(), standard_scoring(0.5))
    # Week 3 is not played, the running back has no game before week 2 to go on, and the
    # defence is left out.
    assert sorted(points) == [(2026, 1, "1"), (2026, 2, "1")]
    projected, scored = points[(2026, 2, "1")]
    assert scored == pytest.approx(2.5 + 6.0)
    assert projected > 0


def _sent(what: Any) -> Any:
    """What another process would be handed."""
    return pickle.loads(pickle.dumps(what))  # noqa: S301 - this test's own data


class InlinePool:
    """Runs each job where it is submitted, in place of one other process that holds what its
    initializer gave it. What another process would be sent goes through pickle, as there."""

    started: ClassVar[list[InlinePool]] = []

    def __init__(self, workers: int, initializer: Callable[..., None], initargs: Any) -> None:
        assert workers == 1
        self.start = (initializer, initargs)
        self.closed = False
        self.jobs: list[int] = []
        self.started.append(self)

    def submit(self, job: Callable[..., Any], season: int, *args: Any) -> Future[Any]:
        self.jobs.append(season)
        initializer, initargs = _sent(self.start)
        initializer(*initargs)
        job, season, args = _sent((job, season, args))
        done: Future[Any] = Future()
        done.set_result(job(season, *args))
        return done

    def shutdown(self, *, cancel_futures: bool) -> None:
        self.closed = cancel_futures


def test_seasons_replayed_side_by_side_give_what_one_process_gives(
    script: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(script, "ProcessPoolExecutor", InlinePool)
    monkeypatch.setattr(InlinePool, "started", [])
    monkeypatch.setattr(script, "_held", {})
    dataset = season_dataset((2023, 2024, 2025, 2026))
    seasons = [2024, 2025, 2026]
    scoring = standard_scoring(0.5)
    config = ModelConfig(baseline_weight=0.9)

    with script.replayer(dataset, seasons, scoring, 1) as replay:
        alone = replay(seasons, config)
    assert InlinePool.started == []
    with script.replayer(dataset, seasons, scoring, 2) as replay:
        together = replay(seasons, config)
        replay([2026], config)

    assert len(alone) > 0
    assert list(together.items()) == list(alone.items())
    assert alone == script.replay_points(dataset, seasons, config, scoring)
    # The settings tried are what makes the difference, so they have to reach every worker.
    assert alone != script.replay_points(dataset, seasons, ModelConfig(), scoring)
    # Each season stays with one worker, and no worker is left running.
    assert [pool.jobs for pool in InlinePool.started] == [[2024, 2026, 2026], [2025]]
    assert all(pool.closed for pool in InlinePool.started)


def test_no_more_workers_start_than_there_are_seasons(
    script: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(script, "ProcessPoolExecutor", InlinePool)
    monkeypatch.setattr(InlinePool, "started", [])
    with script.replayer(season_dataset(), [2026], standard_scoring(0.5), 8):
        started = len(InlinePool.started)
    assert started == 1


def test_main_fits_and_tests_the_settings_asked(
    script: ModuleType,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    loaded: list[list[int]] = []
    replayed: list[tuple[tuple[int, ...], float]] = []

    def load_dataset(seasons: list[int], *_: Any) -> Dataset:
        loaded.append(seasons)
        return Dataset({}, {}, Schedule([]))

    def replay_points(
        dataset: Dataset, seasons: Sequence[int], config: ModelConfig, scoring: Any
    ) -> dict[Key, tuple[float, float]]:
        replayed.append((tuple(seasons), scoring.weights["rec"]))
        return {(season, 1, "a"): (20.0 * config.snap_weight, 12.0) for season in seasons}

    monkeypatch.setattr(script, "load_dataset", load_dataset)
    monkeypatch.setattr(script, "replay_points", replay_points)
    script.main(
        [
            *("--fit-first", "2014", "--fit-last", "2015", "--last", "2017"),
            *("--settings", "limit, snap_weight", "--ppr", "1", "--cache-dir", str(tmp_path)),
            *("--workers", "1"),
        ]
    )
    assert loaded == [[2013, 2014, 2015, 2016, 2017]]
    assert {ppr for _, ppr in replayed} == {1.0}
    assert {seasons for seasons, _ in replayed} == {(2014, 2015), (2016, 2017)}
    out = capsys.readouterr().out
    assert "Fitting on 2014 to 2015:\n  pass 1, snap_weight: 0.6 (today 0.5)\n" in out
    assert "  snap_weight: today 0.5, fitted 0.6" in out
    assert "  limit: today 0.2, fitted 0.2" in out
    assert "Tested on 2016 to 2017, against today's settings, or against those named" in out
    assert "  snap_weight 0.5 to 0.6: typical miss 2.0000 to 0.0000" in out
    assert out.endswith("nflverse (CC BY 4.0).\n")


@pytest.mark.parametrize(
    ("argv", "error"),
    [
        (["--fit-last", "2020", "--last", "2020"], "the fitted seasons must come before"),
        (["--fit-first", "2016", "--fit-last", "2015"], "the fitted seasons must come before"),
        (["--settings", "snap_weight,guess"], "unknown setting guess"),
        (["--passes", "0"], "--passes must be at least 1"),
        (["--workers", "0"], "--workers must be at least 1"),
    ],
)
def test_main_refuses_choices_it_cannot_run(
    script: ModuleType, capsys: pytest.CaptureFixture[str], argv: list[str], error: str
) -> None:
    with pytest.raises(SystemExit):
        script.main([*argv, "--last", "2026"] if "--last" not in argv else argv)
    assert error in capsys.readouterr().err
