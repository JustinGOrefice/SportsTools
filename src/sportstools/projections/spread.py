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
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from sportstools.projections.base import ProjectionSource
from sportstools.projections.models import Dataset, Schedule
from sportstools.sleeper.models import ScoringSettings

# The upper edges of the projection-size groups, in fantasy points. The last group is open.
BUCKET_EDGES = (5.0, 10.0, 15.0, 20.0)

# The fewest past projections a group needs before its own spread is used.
MIN_SAMPLES = 30

# The spread when there is too little history to measure one, in fantasy points.
DEFAULT_SPREAD = 6.0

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
# baseline (1.01 to 1.09 and 1.02 to 1.09), where the calls still fitted 1.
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
# Both settings hold under other scoring. Over the 2013 to 2026 seasons, 240 weeks, the
# baseline's calls fitted best at 1.09 with no points for a reception, 1.07 with half a
# point and 1.08 with a full point, and each range that fitted about as well held 1.06:
# measured with the backtest's code on 2026-12-17, as was the model's below.
BASELINE_SPREAD_SCALE = 1.06

# The usage model's. Its calls fitted best with every spread about 1% narrower than the
# typical miss: measured with the backtest's code on 2026-12-17, on nflverse's results
# for the 2013 to 2026 seasons under half-point scoring. Those are 240 weeks, and the fit
# came out at 0.99 with 20 made-up leagues a week and 1.00 with 60, with 0.96 to 1.03
# fitting about as well either way. That range leaves out the baseline's 1.06. The 2020
# to 2026 seasons, which the model's own settings were not fitted on, gave 0.98 and 0.99.
# With no points for a reception the same 240 weeks fitted best at 0.98 (0.95 to 1.02),
# and with a full point at 1.02 (0.99 to 1.06). Each range holds 0.99, so one setting
# serves every scoring. As with the baseline's, move it only when a run over many seasons
# puts it outside the range the backtest gives.
MODEL_SPREAD_SCALE = 0.99


@dataclass(frozen=True)
class Sample:
    """One past projection and what the player then scored."""

    position: str
    projected: float
    actual: float


def _typical_miss(misses: Sequence[float]) -> float:
    return math.sqrt(sum(miss * miss for miss in misses) / len(misses))


class SpreadModel:
    """The typical miss (root mean square) by position and projection size.

    A spread is that typical miss times `scale`: the spread setting of the source the
    samples came from. The projector passes it, and without one a spread is the typical
    miss itself.
    """

    def __init__(self, samples: Iterable[Sample], scale: float = 1.0) -> None:
        self.scale = scale
        by_group: dict[tuple[str, int], list[float]] = defaultdict(list)
        by_position: dict[str, list[float]] = defaultdict(list)
        everything: list[float] = []
        for sample in samples:
            miss = sample.actual - sample.projected
            by_group[(sample.position, self._bucket(sample.projected))].append(miss)
            by_position[sample.position].append(miss)
            everything.append(miss)
        self.samples = len(everything)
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
        return self.scale * self.typical_miss(position, projected)

    def typical_miss(self, position: str, projected: float) -> float:
        """How far projections like this one have missed, before `scale` widens it.

        A size group with too little history borrows from the nearest group of the same
        position that has enough, then from the whole position, then from every position.
        """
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
