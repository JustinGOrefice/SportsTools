"""How far projections have missed, which gives each new projection its spread.

A projection source is run against past weeks, using only what was known before each one,
and its projected points are compared with what the players scored. The spread for a new projection
is the typical miss for the same position and a similar projection size.

This is version 1 of the confidence figures in ROADMAP.md. The Phase 7 backtest checks its
calibration, and each source's spread setting holds what that check found for it.
"""

import bisect
import math
from collections import defaultdict
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from itertools import pairwise

from sportstools.projections.base import ProjectionSource, SpreadShape
from sportstools.projections.models import (
    DEFENDER_POSITIONS,
    PLAYER_POSITIONS,
    TEAM_DEFENCE,
    Dataset,
    Schedule,
)
from sportstools.sleeper.models import ScoringSettings

# The upper edges of the projection-size groups, in fantasy points. The last group is open.
BUCKET_EDGES = (5.0, 10.0, 15.0, 20.0)

# The fewest past projections a group needs before its own spread is used.
MIN_SAMPLES = 30

# The spread when there is too little history to measure one, in fantasy points.
DEFAULT_SPREAD = 6.0

# The edges of `SpreadShape.FINER`'s groups, half as wide as the steps.
FINER_EDGES = (2.5, 5.0, 7.5, 10.0, 12.5, 15.0, 17.5, 20.0)

# For the straight line. A past projection weighs one over its size, since the squared misses
# of the bigger ones vary more, and one of less than this many points weighs as one of it.
LINE_LEAST_SIZE = 1.0
# The least spread the line gives, in fantasy points, so that it never reaches zero.
LINE_LEAST_SPREAD = 1.0

# The first week of a season to test against, so every projection has some games behind it.
#
# Weeks 1 to 3 are not tested against, yet their spreads come from the weeks that are, and
# they need no setting of their own. Week 1's projections rest on last season's games alone,
# and they missed about as far, for the spread shown, as those of week 4 and later:
# `scripts/week_one_spread.py`, run on 2026-12-24 on nflverse's 2014 to 2026 seasons, 13 of
# each week before week 4 and 185 later weeks, for both sources under no points, half a
# point and a full point for each reception, with nflverse's own ids standing in for
# DynastyProcess's table. The seasons start in 2014 so that every week 1 has last season's
# snap counts behind it, which the usage model reads. The start/sit calls of week 1, 21,840
# a run, fitted best with spreads 0.88 to 0.97 times those shown, and were right a little
# more often than they stated. Each range reached 1.00 but the baseline's with a full point
# for each reception, 0.79 to 0.99. Its 2,322 to 3,047 players projected for 5 points or
# more missed, for their spread, 0.98 to 1.03 times as far as the later weeks', each range
# holding 1. Weeks 2 and 3 held 1 too, but for one measure: with a full point for each
# reception, the players of week 3 missed 1.05 and 1.06 times as far with the model and the
# baseline (1.01 to 1.09 and 1.02 to 1.09), where the calls still fitted 1. That run left
# out the Rams', Chargers' and Raiders' players before they moved; ROADMAP.md, Phase 7, says
# what counting them moves.
FIRST_TEST_WEEK = 4

# How much wider every spread is than the typical miss it is measured from, for each
# projection source. A source's misses have their own shape, so each has its own setting.
#
# The baseline's. The start/sit calls of the 2025 and 2026 seasons fitted best with every
# spread 6% wider than the typical miss: `sportstools backtest`, run on 2026-12-10.
#
# The fit rests on the weeks replayed, not on the number of calls. Those two seasons are
# 31 finished weeks, which cannot tell a setting near 0.98 from one near 1.17. The same
# measure over the 2016 to 2026 seasons, 188 weeks, came out between 1.07 and 1.08, with
# 1.02 to 1.12 fitting about as well: measured with the backtest's code on 2026-12-11. So
# 1.06 stands. The backtest reports the setting that fits best and the range around it,
# and a later run should move this figure only when it falls outside that range.
#
# It holds under other scoring. Over the 2013 to 2026 seasons, 240 weeks, the baseline's
# calls fitted best at 1.09 with no points for a reception, 1.07 with half a point and 1.08
# with a full point, and each range that fitted about as well held 1.06: measured with the
# backtest's code on 2026-12-17, as was the model's below. Run again over 241 weeks with
# the Rams', Chargers' and Raiders' players counted before they moved ("Teams that have
# moved", ROADMAP.md, Phase 7), a full point fitted best at 1.08 (1.05 to 1.12), which
# still holds 1.06, so the baseline keeps one setting for every scoring.
BASELINE_SPREAD_SCALE = 1.06

# The usage model's. Its calls fitted best with every spread about 1% narrower than the
# typical miss: measured with the backtest's code on 2026-12-17, on nflverse's results
# for the 2013 to 2026 seasons under half-point scoring. Those are 240 weeks, and the fit
# came out at 0.99 with 20 made-up leagues a week and 1.00 with 60, with 0.96 to 1.03
# fitting about as well either way. That range leaves out the baseline's 1.06. The 2020
# to 2026 seasons, which the model's own settings were not fitted on, gave 0.98 and 0.99.
# With no points for a reception the same 240 weeks fitted best at 0.98 (0.95 to 1.02),
# and with a full point at 1.02 (0.99 to 1.06), each range holding 0.99. Run again over
# 241 weeks with the moved teams' players counted, half a point fitted best at 1.01 (0.98
# to 1.04) and none at 0.98 (0.95 to 1.02), which still hold 0.99, but a full point at
# 1.03 (0.995 to 1.064), which leaves it out. So this setting is for a player whose catch
# scores half a point or less, and the one below for a full point. As with the baseline's,
# move a setting only when a run over many seasons puts it outside the range the backtest
# gives.
MODEL_SPREAD_SCALE = 0.99

# The usage model's for a player whose catch scores a full point: the best fit of that run
# with a full point for each reception, 1.029, measured with the backtest's code and its
# default lineup, 12 teams, 20 made-up leagues a week and seed 1. The owner chose on
# 2026-12-24 to give full-point scoring a setting of its own.
#
# Those seasons hold the ones that would test it. Fitted on 2013 to 2019 alone, a replay of
# the same kind fitted best at 1.039 (0.988 to 1.093), and on 2020 to 2026, which that fit
# did not see, neither 1.04 nor 1.03 had a log loss lower than 0.99's by more than its margin:
# `scripts/full_point_spread.py`, run on 2026-12-25 with the same lineup, teams, leagues and
# seed. The owner chose on 2026-12-25 to keep 1.03 (ROADMAP.md, Phase 7).
MODEL_FULL_POINT_SPREAD_SCALE = 1.03

# A team defence's, whichever source projects the players: both hand team defences to the
# same model (`defence.py`). Its misses fitted best with every spread 0.997 times the typical
# miss (0.966 to 1.029) over the 2013 to 2019 seasons, which its settings were fitted on, and
# 0.987 (0.959 to 1.017) over 2020 to 2026, under Sleeper's default team-defence scoring:
# `scripts/defence_check.py`, run on 2026-12-26. Both ranges hold 1, so a defence's spread is
# its typical miss.
DEFENCE_SPREAD_SCALE = 1.0

# An individual defender's, whichever source projects the players: both hand defenders to the
# same model (`defenders.py`). Their misses fitted best with every spread 0.993 times the
# typical miss (0.982 to 1.003) over the 2013 to 2019 seasons, which its settings were fitted
# on, and 0.994 (0.985 to 1.004) over 2020 to 2026, under a common scoring for defenders
# (`DEFENDER_WEIGHTS`): `scripts/defender_check.py`, run on 2026-12-26. Each position's range
# over 2020 to 2026 held 1 as well, so a defender's spread is his typical miss.
DEFENDER_SPREAD_SCALE = 1.0

# What a catch scores at each end: a player whose catch scores half a point or less has
# his source's own setting, one whose catch scores a full point or more its full-point
# setting, and one in between a setting in proportion between the two. Neither the
# points in between nor those above a full point were measured.
HALF_POINT = 0.5
FULL_POINT = 1.0


def catch_scale(scale: float, full_point_scale: float, catch_points: float) -> float:
    """The spread setting for a player whose catch scores `catch_points`: `scale`, a
    source's own setting, at half a point or less, `full_point_scale` at a full point or
    more, and in proportion between the two in between."""
    share = min(max((catch_points - HALF_POINT) / (FULL_POINT - HALF_POINT), 0.0), 1.0)
    return scale + share * (full_point_scale - scale)


def spread_settings(source: ProjectionSource, scoring: ScoringSettings) -> dict[str, float]:
    """The spread setting for each position with `source` under `scoring`: for a player on
    offence or a kicker, by what a catch scores him, and for a team defence and an individual
    defender their own."""
    settings = {
        position: catch_scale(
            source.spread_scale, source.full_point_spread_scale, scoring.catch_points(position)
        )
        for position in PLAYER_POSITIONS
    }
    settings[TEAM_DEFENCE] = DEFENCE_SPREAD_SCALE
    settings.update(dict.fromkeys(DEFENDER_POSITIONS, DEFENDER_SPREAD_SCALE))
    return settings


@dataclass(frozen=True)
class Sample:
    """One past projection and what the player then scored."""

    position: str
    projected: float
    actual: float


def _typical_miss(misses: Sequence[float]) -> float:
    return math.sqrt(sum(miss * miss for miss in misses) / len(misses))


# What a projection of a size has missed by at one position, squared.
Curve = Callable[[float], float]


def _between(samples: Iterable[Sample], edges: Sequence[float]) -> Curve | None:
    """The mean squared miss of each group between `edges`, put at the group's average
    projection, with a straight line from each to the next and flat past either end. A group
    with too little history is left out. None when every one is."""
    groups: dict[int, list[Sample]] = defaultdict(list)
    for sample in samples:
        groups[bisect.bisect_right(edges, sample.projected)].append(sample)
    points = [
        (
            sum(sample.projected for sample in group) / len(group),
            sum((sample.actual - sample.projected) ** 2 for sample in group) / len(group),
        )
        for _, group in sorted(groups.items())
        if len(group) >= MIN_SAMPLES
    ]
    if not points:
        return None

    def curve(projected: float) -> float:
        if projected <= points[0][0]:
            return points[0][1]
        for (low, at_low), (high, at_high) in pairwise(points):
            if projected <= high:
                return at_low + (projected - low) / (high - low) * (at_high - at_low)
        return points[-1][1]

    return curve


def _line(samples: Sequence[Sample]) -> Curve | None:
    """The straight line that fits the squared misses best by least squares, for their
    projections. It is read no further than the smallest and the biggest of them, and no lower
    than `LINE_LEAST_SPREAD` squared. None with too little history."""
    if len(samples) < MIN_SAMPLES:
        return None
    rows = [
        (
            1.0 / max(sample.projected, LINE_LEAST_SIZE),
            sample.projected,
            (sample.actual - sample.projected) ** 2,
        )
        for sample in samples
    ]
    total = sum(weight for weight, _, _ in rows)
    middle = sum(weight * size for weight, size, _ in rows) / total
    typical = sum(weight * square for weight, _, square in rows) / total
    across = sum(weight * (size - middle) ** 2 for weight, size, _ in rows)
    along = sum(weight * (size - middle) * (square - typical) for weight, size, square in rows)
    steep = along / across if across else 0.0
    smallest = min(size for _, size, _ in rows)
    biggest = max(size for _, size, _ in rows)

    def curve(projected: float) -> float:
        size = min(max(projected, smallest), biggest)
        return max(typical + steep * (size - middle), LINE_LEAST_SPREAD**2)

    return curve


def _curve(shape: SpreadShape, samples: Sequence[Sample]) -> Curve | None:
    """How the squared miss at one position follows the projection, under a shape other than
    the steps. None with too little history."""
    if shape is SpreadShape.LINE:
        return _line(samples)
    return _between(samples, FINER_EDGES if shape is SpreadShape.FINER else BUCKET_EDGES)


class SpreadModel:
    """The typical miss (root mean square) by position and projection size.

    A spread is that typical miss times `scale`: the spread setting of the source the
    samples came from. `scales` gives a position its own setting in its place, which follows
    what a catch scores a player there (`spread_settings`). The projector passes both, and
    without them a spread is the typical miss itself.

    `shape` is how the typical miss follows the size at the players' positions, the source's
    `spread_shape`. A position with too little history for it has the steps.

    A position with too little history of its own borrows the typical miss of every player
    together. Team defences and individual defenders are left out of that, so they do not move
    the spreads of the players on offence and the kickers.
    """

    def __init__(
        self,
        samples: Iterable[Sample],
        scale: float = 1.0,
        scales: Mapping[str, float] | None = None,
        shape: SpreadShape = SpreadShape.STEPS,
    ) -> None:
        self.scale = scale
        self.scales = dict(scales or {})
        kept: dict[str, list[Sample]] = defaultdict(list)
        by_group: dict[tuple[str, int], list[float]] = defaultdict(list)
        by_position: dict[str, list[float]] = defaultdict(list)
        everything: list[float] = []
        for sample in samples:
            miss = sample.actual - sample.projected
            by_group[(sample.position, self._bucket(sample.projected))].append(miss)
            by_position[sample.position].append(miss)
            if sample.position in PLAYER_POSITIONS:
                everything.append(miss)
                if shape is not SpreadShape.STEPS:
                    kept[sample.position].append(sample)
        self._curves = {position: _curve(shape, group) for position, group in kept.items()}
        self.samples = sum(len(misses) for misses in by_position.values())
        self._by_group = {
            key: _typical_miss(misses)
            for key, misses in by_group.items()
            if len(misses) >= MIN_SAMPLES
        }
        self._by_position = {
            key: _typical_miss(misses)
            for key, misses in by_position.items()
            if len(misses) >= MIN_SAMPLES
        }
        self._overall = (
            _typical_miss(everything) if len(everything) >= MIN_SAMPLES else DEFAULT_SPREAD
        )

    @staticmethod
    def _bucket(projected: float) -> int:
        return bisect.bisect_right(BUCKET_EDGES, projected)

    def spread(self, position: str, projected: float) -> float:
        """One standard deviation around a projection, in fantasy points."""
        return self.scales.get(position, self.scale) * self.typical_miss(position, projected)

    def typical_miss(self, position: str, projected: float) -> float:
        """How far projections like this one have missed, before `scale` widens it.

        A size group with too little history borrows from the nearest group of the same
        position that has enough, then from the whole position, then from every player.
        Under a shape other than the steps, a position with a curve is read off it.
        """
        curve = self._curves.get(position)
        if curve is not None:
            return math.sqrt(curve(projected))
        bucket = self._bucket(projected)
        nearest_first = sorted(
            range(len(BUCKET_EDGES) + 1), key=lambda other: (abs(other - bucket), other)
        )
        for other in nearest_first:
            group = self._by_group.get((position, other))
            if group is not None:
                return group
        return self._by_position.get(position, self._overall)


def backtest_weeks(schedule: Schedule, season: int, week: int) -> list[tuple[int, int]]:
    """The finished weeks before this one, this season and last, that can be tested."""
    weeks = {
        (game.season, game.week)
        for game in schedule.games
        if game.played
        and game.season >= season - 1
        and game.week >= FIRST_TEST_WEEK
        and (game.season, game.week) < (season, week)
    }
    return sorted(weeks)


def backtest(
    source: ProjectionSource,
    results: Dataset,
    scoring: ScoringSettings,
    weeks: Iterable[tuple[int, int]],
) -> list[Sample]:
    """Project each past week with `source`, and pair it with the result in `results`.

    The source must project each week from only what was known before it. Only players
    who then played are counted, because a projection assumes the player plays.
    """
    samples = []
    for season, week in weeks:
        for player_id, projection in source.project_week(season, week).items():
            played = next(
                (log for log in results.logs.get(player_id, ()) if log.when == (season, week)),
                None,
            )
            if played is not None:
                samples.append(
                    Sample(
                        projection.position,
                        scoring.points(projection.stats),
                        scoring.points(played.stats),
                    )
                )
    return samples
