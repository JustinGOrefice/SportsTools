import math
from itertools import pairwise

import pytest

from sportstools.projections.base import SpreadShape
from sportstools.projections.baseline import Baseline, BaselineConfig
from sportstools.projections.model import UsageModel
from sportstools.projections.models import Dataset, Schedule
from sportstools.projections.spread import (
    BASELINE_SPREAD_SCALE,
    BUCKET_EDGES,
    DEFAULT_SPREAD,
    DEFENCE_SPREAD_SCALE,
    DEFENDER_SPREAD_SCALE,
    FINER_EDGES,
    LINE_LEAST_SPREAD,
    MIN_SAMPLES,
    MODEL_FULL_POINT_SPREAD_SCALE,
    MODEL_SPREAD_SCALE,
    Sample,
    SpreadModel,
    backtest,
    backtest_weeks,
    catch_scale,
    spread_settings,
)
from sportstools.sleeper.models import ScoringSettings
from tests.fakes import game, log


def samples(position: str, projected: float, miss: float, count: int = MIN_SAMPLES) -> list[Sample]:
    """Past projections that all missed by the same amount, half of them each way."""
    return [
        Sample(position, projected, projected + (miss if index % 2 else -miss))
        for index in range(count)
    ]


def test_the_spread_is_the_root_mean_square_miss() -> None:
    history = [Sample("WR", 8.0, 8.0 + miss) for miss in (3.0, -4.0)] * (MIN_SAMPLES // 2)

    model = SpreadModel(history)

    assert model.samples == MIN_SAMPLES
    assert model.typical_miss("WR", 8.0) == pytest.approx(math.sqrt((9 + 16) / 2))


def test_the_spread_depends_on_position_and_projection_size() -> None:
    model = SpreadModel(
        [
            *samples("WR", 3.0, 2.0),
            *samples("WR", 12.0, 6.0),
            *samples("QB", 12.0, 9.0),
        ]
    )

    assert model.typical_miss("WR", 4.9) == pytest.approx(2.0)
    assert model.typical_miss("WR", 10.0) == pytest.approx(6.0)
    assert model.typical_miss("QB", 14.9) == pytest.approx(9.0)


def test_a_thin_group_borrows_from_the_nearest_group_of_its_position() -> None:
    model = SpreadModel(
        [
            *samples("WR", 3.0, 2.0),
            *samples("WR", 17.0, 8.0),
            *samples("WR", 25.0, 30.0, count=MIN_SAMPLES - 1),
        ]
    )

    # 25 points is nearest the 15 to 20 group, and 12 is as near the small group as the large.
    assert model.typical_miss("WR", 25.0) == pytest.approx(8.0)
    assert model.typical_miss("WR", 8.0) == pytest.approx(2.0)
    assert model.typical_miss("WR", 12.0) == pytest.approx(8.0)


def test_a_thin_position_uses_its_own_history_then_everyone_s() -> None:
    spread_out = [
        sample for projected in (3.0, 8.0, 12.0) for sample in samples("TE", projected, 5.0, 10)
    ]
    model = SpreadModel([*spread_out, *samples("WR", 8.0, 3.0)])

    # No tight-end group has enough history, but the position as a whole does.
    assert model.typical_miss("TE", 8.0) == pytest.approx(5.0)
    # Kickers have no history at all, so they get the typical miss across every position.
    assert model.typical_miss("K", 8.0) == pytest.approx(math.sqrt((30 * 25 + 30 * 9) / 60))


def test_team_defences_are_left_out_of_everyone_s_typical_miss() -> None:
    model = SpreadModel([*samples("DEF", 8.0, 9.0), *samples("WR", 8.0, 3.0)])

    assert model.typical_miss("DEF", 8.0) == pytest.approx(9.0)
    # Kickers have no history, so they get the players' typical miss.
    assert model.typical_miss("K", 8.0) == pytest.approx(3.0)


def test_the_default_spread_when_there_is_too_little_history() -> None:
    assert SpreadModel([]).typical_miss("WR", 10.0) == DEFAULT_SPREAD
    assert SpreadModel(samples("WR", 10.0, 2.0, count=5)).typical_miss("QB", 10.0) == DEFAULT_SPREAD


def test_every_source_uses_the_steps() -> None:
    # Another shape goes into use only by the owner's decision, on figures from
    # `scripts/matchup_lean.py`.
    assert Baseline.spread_shape is SpreadShape.STEPS
    assert UsageModel.spread_shape is SpreadShape.STEPS


def test_a_spread_between_the_steps_runs_straight_from_one_to_the_next() -> None:
    past = samples("WR", 8.0, 4.0) + samples("WR", 12.0, 6.0)
    model = SpreadModel(past, shape=SpreadShape.BETWEEN)

    assert model.typical_miss("WR", 8.0) == pytest.approx(4.0)
    assert model.typical_miss("WR", 12.0) == pytest.approx(6.0)
    # Halfway, the mean squared miss is halfway between 16 and 36.
    assert model.typical_miss("WR", 10.0) == pytest.approx(math.sqrt(26.0))
    # Flat past either end.
    assert model.typical_miss("WR", 1.0) == pytest.approx(4.0)
    assert model.typical_miss("WR", 30.0) == pytest.approx(6.0)


@pytest.mark.parametrize("shape", [SpreadShape.BETWEEN, SpreadShape.FINER])
def test_a_line_between_groups_takes_them_by_size_and_leaves_thin_ones_out(
    shape: SpreadShape,
) -> None:
    # The bigger group comes first, the smaller one's average is off its middle, and the
    # biggest has too few projections to count.
    past = [
        *samples("WR", 12.4, 6.0),
        *samples("WR", 8.0, 4.0, 40),
        *samples("WR", 9.5, 4.0, 20),
        *samples("WR", 17.0, 20.0, 4),
    ]
    model = SpreadModel(past, shape=shape)

    assert model.typical_miss("WR", 8.5) == pytest.approx(4.0)
    assert model.typical_miss("WR", (8.5 + 12.4) / 2.0) == pytest.approx(math.sqrt(26.0))
    assert model.typical_miss("WR", 17.0) == pytest.approx(6.0)


def test_the_finer_steps_are_the_steps_in_use_cut_in_half() -> None:
    middles = [(low + high) / 2.0 for low, high in pairwise((0.0, *BUCKET_EDGES))]
    assert list(FINER_EDGES) == sorted([*BUCKET_EDGES, *middles])


def test_half_steps_tell_apart_what_one_step_puts_together() -> None:
    past = samples("WR", 6.0, 4.0) + samples("WR", 9.0, 6.0)

    # Both sizes are in the 5 to 10 step, whose typical miss is the root of 26.
    for shape in (SpreadShape.STEPS, SpreadShape.BETWEEN):
        assert SpreadModel(past, shape=shape).typical_miss("WR", 9.0) == pytest.approx(
            math.sqrt(26.0)
        )
    finer = SpreadModel(past, shape=SpreadShape.FINER)
    assert finer.typical_miss("WR", 6.0) == pytest.approx(4.0)
    assert finer.typical_miss("WR", 9.0) == pytest.approx(6.0)
    assert finer.typical_miss("WR", 7.5) == pytest.approx(math.sqrt(26.0))


def test_a_straight_line_runs_through_every_squared_miss() -> None:
    # Squared misses of 1 + 4 x the projection, which the line finds from any three sizes.
    past = [
        sample
        for projected in (2.0, 6.0, 12.0)
        for sample in samples("RB", projected, math.sqrt(1.0 + 4.0 * projected), 10)
    ]
    model = SpreadModel(past, shape=SpreadShape.LINE)

    for projected in (2.0, 4.0, 9.9, 10.0, 12.0):
        assert model.typical_miss("RB", projected) == pytest.approx(math.sqrt(1 + 4 * projected))
    # It is read no further than the sizes it rests on.
    assert model.typical_miss("RB", 0.5) == pytest.approx(3.0)
    assert model.typical_miss("RB", 30.0) == pytest.approx(7.0)


def test_a_smaller_projection_weighs_more_in_the_straight_line() -> None:
    def at_the_bottom(sizes: tuple[float, float, float]) -> float:
        small, middle, big = sizes
        past = samples("RB", small, 2.0, 10) + samples("RB", middle, 6.0, 10)
        model = SpreadModel(past + samples("RB", big, 2.0, 10), shape=SpreadShape.LINE)
        return model.typical_miss("RB", small)

    # Weights of 1, 1/5 and 1/10: the weighted average size is 3 / 1.3 and square miss 11.6 / 1.3.
    sizes, squares, weights = (1.0, 5.0, 10.0), (4.0, 36.0, 4.0), (1.0, 0.2, 0.1)
    total = sum(weights)
    middle = sum(w * s for w, s in zip(weights, sizes, strict=True)) / total
    typical = sum(w * q for w, q in zip(weights, squares, strict=True)) / total
    rows = list(zip(weights, sizes, squares, strict=True))
    steep = sum(w * (s - middle) * (q - typical) for w, s, q in rows) / sum(
        w * (s - middle) ** 2 for w, s, _ in rows
    )
    assert at_the_bottom(sizes) == pytest.approx(math.sqrt(typical + steep * (1.0 - middle)))


def test_a_projection_under_a_point_weighs_as_one_of_a_point() -> None:
    past = samples("RB", 0.25, 2.0, 10) + samples("RB", 1.0, 6.0, 10) + samples("RB", 2.0, 2.0, 10)
    model = SpreadModel(past, shape=SpreadShape.LINE)

    # Weights of 1, 1 and 1/2, so the average size is 0.9 and the average squared miss 16.8.
    above = 1.0 * -0.65 * -12.8 + 1.0 * 0.1 * 19.2 + 0.5 * 1.1 * -12.8
    steep = above / (0.65**2 + 0.1**2 + 0.5 * 1.1**2)
    for projected in (0.25, 1.0, 2.0):
        assert model.typical_miss("RB", projected) == pytest.approx(
            math.sqrt(16.8 + steep * (projected - 0.9))
        )


def test_a_straight_line_never_reaches_zero() -> None:
    past = samples("TE", 2.0, 0.1) + samples("TE", 10.0, 6.0) + samples("TE", 6.0, 0.1)
    model = SpreadModel(past, shape=SpreadShape.LINE)

    assert model.typical_miss("TE", 2.0) == LINE_LEAST_SPREAD
    assert model.typical_miss("TE", 10.0) > LINE_LEAST_SPREAD


def test_a_straight_line_from_projections_of_one_size_is_flat() -> None:
    model = SpreadModel(samples("K", 8.1, 4.0), shape=SpreadShape.LINE)
    for projected in (0.0, 8.1, 25.0):
        assert model.typical_miss("K", projected) == pytest.approx(4.0)


@pytest.mark.parametrize("shape", list(SpreadShape))
def test_a_shape_with_too_little_history_borrows_as_the_steps_do(shape: SpreadShape) -> None:
    thin = samples("TE", 6.0, 3.0, 4)
    past = samples("WR", 8.0, 4.0) + thin
    model = SpreadModel(past, 2.0, {"WR": 3.0}, shape)

    assert model.samples == MIN_SAMPLES + 4
    assert model.typical_miss("TE", 6.0) == SpreadModel(past).typical_miss("TE", 6.0)
    assert model.typical_miss("QB", 6.0) == SpreadModel(past).typical_miss("QB", 6.0)
    # The spread settings widen every shape alike.
    assert model.spread("WR", 8.0) == pytest.approx(3.0 * 4.0)
    assert SpreadModel([], shape=shape).typical_miss("WR", 10.0) == DEFAULT_SPREAD


@pytest.mark.parametrize("shape", list(SpreadShape))
def test_defences_and_defenders_keep_the_steps(shape: SpreadShape) -> None:
    past = [
        sample
        for position in ("DEF", "LB")
        for projected, miss in ((6.0, 4.0), (9.0, 6.0))
        for sample in samples(position, projected, miss)
    ]
    model = SpreadModel(past, shape=shape)
    for position in ("DEF", "LB"):
        assert model.typical_miss(position, 9.0) == pytest.approx(math.sqrt(26.0))


def test_each_source_has_its_own_spread_setting() -> None:
    # The backtest fitted the baseline's calls best with every spread 6% wider, and the
    # usage model's with every spread 1% narrower, each over many seasons.
    assert BASELINE_SPREAD_SCALE == 1.06
    assert MODEL_SPREAD_SCALE == 0.99
    assert Baseline.spread_scale == BASELINE_SPREAD_SCALE
    assert UsageModel.spread_scale == MODEL_SPREAD_SCALE


def test_the_usage_model_has_a_setting_of_its_own_for_a_full_point_a_catch() -> None:
    # With a full point for each reception the model's calls fitted best at 1.03, with a
    # range that leaves out 0.99. The baseline's range held its 1.06.
    assert MODEL_FULL_POINT_SPREAD_SCALE == 1.03
    assert UsageModel.full_point_spread_scale == MODEL_FULL_POINT_SPREAD_SCALE
    assert Baseline.full_point_spread_scale == BASELINE_SPREAD_SCALE


@pytest.mark.parametrize(
    ("catch", "scale"),
    [(0.0, 0.99), (0.25, 0.99), (0.5, 0.99), (0.75, 1.01), (0.9, 1.022), (1.0, 1.03), (1.5, 1.03)],
)
def test_the_setting_moves_in_proportion_between_half_a_point_a_catch_and_a_full_one(
    catch: float, scale: float
) -> None:
    assert catch_scale(0.99, 1.03, catch) == pytest.approx(scale)


def empty_dataset() -> Dataset:
    return Dataset({}, {}, Schedule([]))


@pytest.mark.parametrize(
    ("weights", "scales"),
    [
        # Half a point a catch, and no points.
        ({"rec": 0.5}, {"QB": 0.99, "RB": 0.99, "WR": 0.99, "TE": 0.99, "K": 0.99}),
        ({}, {"QB": 0.99, "RB": 0.99, "WR": 0.99, "TE": 0.99, "K": 0.99}),
        # A full point a catch for everyone.
        ({"rec": 1.0}, {"QB": 1.03, "RB": 1.03, "WR": 1.03, "TE": 1.03, "K": 1.03}),
        # Half a point, and half a point more for a tight end's catches.
        (
            {"rec": 0.5, "bonus_rec_te": 0.5},
            {"QB": 0.99, "RB": 0.99, "WR": 0.99, "TE": 1.03, "K": 0.99},
        ),
        # A quarter of a point more for a running back's.
        (
            {"rec": 0.5, "bonus_rec_rb": 0.25},
            {"QB": 0.99, "RB": 1.01, "WR": 0.99, "TE": 0.99, "K": 0.99},
        ),
    ],
)
def test_the_usage_model_s_setting_follows_what_a_catch_scores_at_each_position(
    weights: dict[str, float], scales: dict[str, float]
) -> None:
    found = spread_settings(UsageModel(empty_dataset()), ScoringSettings(weights))

    # A team defence and the defenders keep their own, whatever a catch scores.
    defenders = dict.fromkeys(("DL", "LB", "DB"), DEFENDER_SPREAD_SCALE)
    assert found == pytest.approx(scales | {"DEF": DEFENCE_SPREAD_SCALE} | defenders)


def test_the_baseline_has_one_setting_whatever_a_catch_scores() -> None:
    baseline = Baseline(empty_dataset())

    for weights in ({"rec": 0.5}, {"rec": 1.0}, {"rec": 0.5, "bonus_rec_te": 0.5}):
        found = spread_settings(baseline, ScoringSettings(weights))
        defence = found.pop("DEF")
        assert defence == DEFENCE_SPREAD_SCALE
        defenders = [found.pop(position) for position in ("DL", "LB", "DB")]
        assert defenders == [DEFENDER_SPREAD_SCALE] * 3
        assert set(found.values()) == {1.06}


def test_a_position_s_own_setting_takes_the_place_of_the_source_s() -> None:
    model = SpreadModel([*samples("WR", 3.0, 2.0), *samples("TE", 3.0, 2.0)], 0.99, {"TE": 1.03})

    assert model.spread("WR", 3.0) == pytest.approx(2.0 * 0.99)
    assert model.spread("TE", 3.0) == pytest.approx(2.0 * 1.03)


def test_every_spread_is_the_typical_miss_widened_by_the_setting() -> None:
    model = SpreadModel([*samples("WR", 3.0, 2.0), *samples("QB", 12.0, 9.0)], 1.06)

    assert model.scale == 1.06
    assert model.spread("WR", 3.0) == pytest.approx(2.0 * 1.06)
    assert model.spread("QB", 12.0) == pytest.approx(9.0 * 1.06)
    # A position with no history of its own, and a model with none at all, are widened too.
    assert model.spread("K", 8.0) == pytest.approx(1.06 * model.typical_miss("K", 8.0))
    assert SpreadModel([], 1.06).spread("WR", 10.0) == pytest.approx(1.06 * DEFAULT_SPREAD)


def test_without_a_setting_a_spread_is_the_typical_miss() -> None:
    assert SpreadModel(samples("WR", 8.0, 3.0)).spread("WR", 8.0) == pytest.approx(3.0)


def test_a_spread_model_can_be_given_another_scale() -> None:
    history = samples("WR", 8.0, 3.0)

    assert SpreadModel(history, scale=1.0).spread("WR", 8.0) == pytest.approx(3.0)
    assert SpreadModel(history, scale=1.5).spread("WR", 8.0) == pytest.approx(4.5)
    assert SpreadModel(history, scale=1.5).typical_miss("WR", 8.0) == pytest.approx(3.0)


def test_backtest_weeks_are_finished_weeks_before_this_one() -> None:
    schedule = Schedule(
        [
            game(2, "KC", "DAL", season=2024, played=True),
            game(3, "KC", "DAL", season=2025, played=True),
            game(4, "KC", "DAL", season=2025, played=True),
            game(4, "SEA", "NYJ", season=2025, played=True),
            game(17, "KC", "DAL", season=2025, played=True),
            game(4, "KC", "DAL", played=True),
            game(5, "KC", "DAL", played=True),
            game(6, "KC", "DAL", played=False),
            game(7, "KC", "DAL", played=True),
        ]
    )

    assert backtest_weeks(schedule, 2026, 6) == [(2025, 4), (2025, 17), (2026, 4), (2026, 5)]


def test_backtest_pairs_each_projection_with_what_the_player_scored() -> None:
    logs = {
        "steady": [log(week, "KC", "DAL", rec_yd=50.0) for week in (1, 2, 3)],
        "improving": [log(week, "KC", "DAL", rec_yd=10.0 * week) for week in (1, 2, 3)],
        "missed week 3": [log(week, "DAL", "KC", rec_yd=80.0) for week in (1, 2)],
    }
    schedule = Schedule([game(week, "KC", "DAL", played=True) for week in (1, 2, 3)])
    data = Dataset(logs, dict.fromkeys(logs, "WR"), schedule)
    baseline = Baseline(data, BaselineConfig(decay=1.0, last_season=1.0, prior_games=0.0))
    scoring = ScoringSettings({"rec_yd": 0.1})

    result = backtest(baseline, data, scoring, [(2026, 3)])

    assert sorted(result, key=lambda sample: sample.actual) == [
        Sample("WR", pytest.approx(1.5), pytest.approx(3.0)),
        Sample("WR", pytest.approx(5.0), pytest.approx(5.0)),
    ]
