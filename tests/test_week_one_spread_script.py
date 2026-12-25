"""`scripts/week_one_spread.py`: how the misses of weeks 1 to 3 are set against the later
weeks'. Every player, call and season here is made up; no data is read."""

import importlib.util
import random
import sys
from collections.abc import Sequence
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from sportstools.backtest.models import GradedCall, GradedPlayer, WeekReplay
from sportstools.projections.models import Dataset, Schedule
from sportstools.projections.nflverse import SNAP_FIRST_SEASON

SCRIPT = Path(__file__).parents[1] / "scripts" / "week_one_spread.py"


@pytest.fixture(scope="module")
def script() -> ModuleType:
    spec = importlib.util.spec_from_file_location("week_one_spread_script", SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    # A dataclass looks its module up by name.
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def player(season: int, week: int, miss: float, **changes: Any) -> GradedPlayer:
    """A receiver projected for 10 points with a spread of 5, who missed by `miss`."""
    fields: dict[str, Any] = {
        "season": season,
        "week": week,
        "player_id": "1",
        "position": "WR",
        "team": "BUF",
        "opponent": "MIA",
        "projected": 10.0,
        "spread": 5.0,
        "actual": 10.0 + miss,
    }
    return GradedPlayer(**(fields | changes))


def draws(seed: int) -> random.Random:
    # Not for security: the seed only makes the ranges repeatable.
    return random.Random(seed)  # noqa: S311


def call(season: int, week: int, outcome: float, confidence: float = 0.6) -> GradedCall:
    return GradedCall(season, week, "WR", "WR", confidence, 2.0, 5.0, outcome)


def test_weeks_before_the_first_tested_are_reported_alone(script: ModuleType) -> None:
    assert [script.week_group(week) for week in (1, 2, 3, 4, 17)] == ["1", "2", "3"] + ["4+"] * 2
    assert script.GROUPS == ("1", "2", "3", "4+")


def test_squared_misses_skip_small_projections_and_no_spread(script: ModuleType) -> None:
    players = [
        player(2020, 1, 10.0),
        player(2020, 1, 5.0),
        player(2021, 1, 0.0),
        player(2020, 6, 5.0),
        player(2020, 1, 30.0, projected=4.0, actual=34.0),
        player(2020, 1, 30.0, spread=0.0),
    ]
    assert script.squared_misses(players, 5.0) == {
        "1": {2020: (5.0, 2), 2021: (0.0, 1)},
        "4+": {2020: (1.0, 1)},
    }


def test_a_week_that_misses_twice_as_far_needs_twice_the_spread(script: ModuleType) -> None:
    players = [player(season, 1, 10.0) for season in (2020, 2021, 2022)] + [
        player(season, week, 5.0) for season in (2020, 2021, 2022) for week in (4, 9)
    ]
    rows = script.player_rows(script.squared_misses(players, 5.0), 50, draws(1))
    assert [(row.group, row.players) for row in rows] == [("1", 3), ("4+", 6)]
    week_one, later = rows
    assert week_one.honesty == pytest.approx(2.0)
    assert week_one.ratio == pytest.approx(2.0)
    # Every season misses alike, so drawing them again changes nothing.
    assert week_one.low == pytest.approx(2.0)
    assert week_one.high == pytest.approx(2.0)
    assert later.honesty == pytest.approx(1.0)
    assert later.ratio is None


def test_the_range_comes_from_drawing_the_seasons_again(script: ModuleType) -> None:
    players = [player(2020, 2, 5.0), player(2021, 2, 10.0)] + [
        player(season, 5, 5.0) for season in (2020, 2021)
    ]
    (week_two, _) = script.player_rows(script.squared_misses(players, 5.0), 400, draws(3))
    assert week_two.low == pytest.approx(1.0)
    assert week_two.high == pytest.approx(2.0)
    assert week_two.low < week_two.ratio < week_two.high


def test_without_later_weeks_there_is_nothing_to_compare_with(script: ModuleType) -> None:
    sums = script.squared_misses([player(2020, 1, 5.0)], 5.0)
    (row,) = script.player_rows(sums, 10, draws(1))
    assert (row.group, row.honesty, row.ratio, row.left_out) == ("1", 1.0, None, (2020,))


def test_a_season_without_later_weeks_is_left_out_of_the_ratio_and_range(
    script: ModuleType,
) -> None:
    # 2022's week 1 is played, and none of its later weeks: it would push the ratio to 2.
    players = [
        *(player(season, 1, 5.0) for season in (2020, 2021)),
        *(player(season, 6, 5.0) for season in (2020, 2021)),
        *(player(2022, 1, 20.0) for _ in range(5)),
    ]
    week_one, later = script.player_rows(script.squared_misses(players, 5.0), 50, draws(2))
    assert week_one.honesty > 2.0
    assert week_one.ratio == pytest.approx(1.0)
    assert week_one.low == pytest.approx(1.0)
    assert week_one.high == pytest.approx(1.0)
    assert week_one.left_out == (2022,)
    assert later.left_out == ()


def test_calls_are_grouped_by_week_with_their_fit(script: ModuleType) -> None:
    calls = [
        call(season, week, outcome)
        for season in (2020, 2021, 2022)
        for week in (1, 5, 6)
        for outcome in (1.0, 1.0, 0.0)
    ]
    rows = script.call_rows(calls)
    assert [(row.group, row.calls, row.weeks) for row in rows] == [("1", 9, 3), ("4+", 18, 6)]
    week_one = rows[0]
    assert week_one.stated == pytest.approx(0.6)
    assert week_one.right == pytest.approx(2 / 3)
    assert week_one.scale > 0.0


def test_the_report_names_each_week_and_its_range(script: ModuleType) -> None:
    calls = [
        script.CallRow("1", 1200, 14, 0.61, 0.62, 0.013, 0.94, 0.85, 1.03),
        script.CallRow("4+", 9, 1, 0.6, 0.6, None, 1.0, None, None),
    ]
    players = [
        script.PlayerRow("1", 2943, 1.034, 1.024, 0.981, 1.066, (2027,)),
        script.PlayerRow("4+", 40489, 1.01),
    ]
    lines = script.report("model, 0.5 points a reception, 2013 to 2026:", calls, players)
    assert lines[0] == "model, 0.5 points a reception, 2013 to 2026:"
    assert "week 1" in lines[2]
    assert "1,200 calls,  14 weeks: 61.0% stated, 62.0% right ± 1.3%; fits 0.94" in lines[2]
    assert "(0.85 to 1.03)" in lines[2]
    assert "weeks 4 and later" in lines[3]
    assert "±" not in lines[3]
    assert "(no range)" in lines[3]
    assert "2,943 players: 1.034, 1.024 of the later weeks' (0.98 to 1.07)" in lines[5]
    assert lines[6] == "      2027 left out of that: no later weeks played yet"
    assert lines[7].endswith("40,489 players: 1.010")
    assert len(lines) == 8


def _weeks() -> list[WeekReplay]:
    return [
        WeekReplay(
            season,
            week,
            (player(season, week, 5.0, player_id="1"), player(season, week, -5.0, player_id="2")),
        )
        for season in (2020, 2021)
        for week in (1, 5)
    ]


def test_measure_replays_with_the_source_and_scoring_asked(
    script: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked: list[tuple[Sequence[int], float, str]] = []

    def replay(dataset: Dataset, seasons: Sequence[int], scoring: Any, **kwargs: Any) -> Any:
        asked.append((seasons, scoring.weights["rec"], kwargs["source"]))
        return _weeks()

    monkeypatch.setattr(script, "replay", replay)
    monkeypatch.setattr(script, "source_factory", lambda name: f"factory:{name}")
    lines = script.measure(Dataset({}, {}, Schedule([])), [2020, 2021], "model", 0.5, leagues=1)
    assert asked == [([2020, 2021], 0.5, "factory:model")]
    assert lines[0] == "model, 0.5 points a reception, 2020 to 2021:"
    assert any("week 1" in line and "players: 1.000" in line for line in lines)


def test_main_loads_the_seasons_and_reports_each_choice(
    script: ModuleType,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    loaded: list[list[int]] = []
    measured: list[tuple[str, float]] = []

    def load_dataset(seasons: list[int], *_: Any) -> Dataset:
        loaded.append(seasons)
        return Dataset({}, {}, Schedule([]))

    def measure(dataset: Dataset, seasons: Sequence[int], source: str, ppr: float, **_: Any) -> Any:
        measured.append((source, ppr))
        return [f"{source} {ppr:g}"]

    monkeypatch.setattr(script, "load_dataset", load_dataset)
    monkeypatch.setattr(script, "measure", measure)
    script.main(
        [
            *("--first", "2020", "--last", "2021", "--sources", "model, baseline"),
            *("--ppr", "0,1", "--cache-dir", str(tmp_path)),
        ]
    )
    assert loaded == [[2019, 2020, 2021]]
    assert measured == [("model", 0.0), ("model", 1.0), ("baseline", 0.0), ("baseline", 1.0)]
    out = capsys.readouterr().out
    assert "model 0\n\nmodel 1\n\nbaseline 0\n\nbaseline 1\n\n" in out
    assert out.endswith("nflverse (CC BY 4.0).\n")


def test_the_replays_start_with_snap_counts_from_the_season_before(
    script: ModuleType, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    # Week 1 rests on the season before, whose snap counts the usage model reads, so the
    # first season replayed is the one after the first with snap counts.
    loaded: list[list[int]] = []
    replayed: list[Sequence[int]] = []

    def load_dataset(seasons: list[int], *_: Any) -> Dataset:
        loaded.append(seasons)
        return Dataset({}, {}, Schedule([]))

    def measure(dataset: Dataset, seasons: Sequence[int], *_: Any, **__: Any) -> list[str]:
        replayed.append(seasons)
        return []

    monkeypatch.setattr(script, "load_dataset", load_dataset)
    monkeypatch.setattr(script, "measure", measure)
    last = SNAP_FIRST_SEASON + 3
    argv = ["--last", str(last), "--sources", "model", "--ppr", "0.5"]
    script.main([*argv, "--cache-dir", str(tmp_path)])

    assert loaded == [list(range(SNAP_FIRST_SEASON, last + 1))]
    assert replayed == [list(range(SNAP_FIRST_SEASON + 1, last + 1))]


@pytest.mark.parametrize(
    ("argv", "error"),
    [
        (["--first", "2022", "--last", "2021"], "--first must not be after --last"),
        (["--sources", "model,guess"], "unknown source guess"),
        (["--ppr", "half"], "--ppr takes numbers"),
        (["--leagues", "0"], "must be at least 1"),
    ],
)
def test_main_refuses_choices_it_cannot_run(
    script: ModuleType, capsys: pytest.CaptureFixture[str], argv: list[str], error: str
) -> None:
    with pytest.raises(SystemExit):
        script.main(argv)
    assert error in capsys.readouterr().err
