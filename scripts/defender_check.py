# ruff: noqa: T201 - a script whose output is what it prints
"""Measure the individual defenders' projections against past seasons (part of #1).

Defenders (DL, LB and DB) are projected by `src/sportstools/projections/defenders.py`, whose
settings were fitted on the 2013 to 2019 seasons. This replays every week of the seasons from
--first to --last with `sportstools backtest`'s code, each week projected from only what was
known before it, scores the defenders with the backtest's standard scoring, and prints for
each position:

- The typical miss (root mean square) and the average miss, in fantasy points, beside two
  simpler forecasts: the position's average, and the defender's own recent average weighted
  as the baseline weighs a player's games, from only the games he has statistics for.
- How honest the spreads are: the share of results within one spread and two, near 68% and
  95% for honest spreads, and the multiple of every spread that fits the misses best (the
  root mean square of each miss over its spread), with a 95% range from drawing the weeks
  again. `DEFENDER_SPREAD_SCALE` in `src/sportstools/projections/spread.py` holds the figure.

    uv run python scripts/defender_check.py
    uv run python scripts/defender_check.py --first 2020 --last 2026

It reads nflverse's public player statistics, snap counts, player table and schedules (CC BY
4.0) into the tool's cache directory, as the weekly commands do. nflverse's own player ids
stand in for DynastyProcess's table of Sleeper ids, so that defenders without a Sleeper id
are counted too. It reads no fantasy league, and prints only totals.
"""

import argparse
import math
import random
from collections import defaultdict
from collections.abc import Sequence

from sportstools.backtest.command import seasons_to_load, standard_scoring
from sportstools.backtest.models import GradedPlayer
from sportstools.backtest.replay import replay
from sportstools.backtest.scores import ALL_POSITIONS, accuracy
from sportstools.config import load_settings
from sportstools.projections.models import DEFENDER_POSITIONS, Dataset, GameLog
from sportstools.projections.nflverse import (
    PLAYER_COLUMNS,
    SCHEDULE_COLUMNS,
    SNAP_COLUMNS,
    SNAP_FIRST_SEASON,
    STAT_FRAME_COLUMNS,
    build_dataset,
    defensive_games,
)
from sportstools.projections.spread import FIRST_TEST_WEEK
from sportstools.sleeper.models import ScoringSettings

RESAMPLES = 1000
# How the baseline weighs a player's games, for the defender's own recent average.
DECAY, LAST_SEASON, PRIOR_GAMES, MAX_GAMES = 0.9, 0.5, 1.0, 16


def load(first: int, last: int) -> Dataset:
    """The defenders' games and the schedule, for the seasons asked and the one before."""
    import nflreadpy  # noqa: PLC0415 - slow to load
    import polars as pl  # noqa: PLC0415 - slow to load
    from nflreadpy.config import update_config  # noqa: PLC0415

    update_config(cache_mode="filesystem", cache_dir=load_settings().cache_dir / "nflverse")
    seasons = seasons_to_load(range(first, last + 1))
    stats = (
        nflreadpy.load_player_stats(seasons)
        .select(STAT_FRAME_COLUMNS)
        .filter(pl.col("position_group").is_in(DEFENDER_POSITIONS))
    )
    schedules = nflreadpy.load_schedules(seasons).select(SCHEDULE_COLUMNS)
    snaps = nflreadpy.load_snap_counts(
        [season for season in seasons if season >= SNAP_FIRST_SEASON]
    ).select(SNAP_COLUMNS)
    players = list(nflreadpy.load_players().select(PLAYER_COLUMNS).iter_rows(named=True))
    ids = [
        {"gsis_id": gsis_id, "sleeper_id": number}
        for number, gsis_id in enumerate(sorted(set(stats["player_id"].to_list())))
    ]
    return build_dataset(
        stats.iter_rows(named=True),
        schedules.iter_rows(named=True),
        ids,
        defended=defensive_games(snaps.iter_rows(named=True), players),
    )


def _before(dataset: Dataset, season: int, week: int) -> list[tuple[str, GameLog]]:
    """Every defender's games before the week, this season and last, latest first."""
    found = [
        (player_id, log)
        for player_id, logs in dataset.logs.items()
        for log in logs
        if log.when < (season, week) and log.season >= season - 1
    ]
    return sorted(found, key=lambda item: item[1].when, reverse=True)


def simple_misses(
    dataset: Dataset, players: Sequence[GradedPlayer], scoring: ScoringSettings
) -> tuple[list[float], list[float]]:
    """The misses of the position's average and of each defender's own recent average, from
    the games he has statistics for."""
    position_misses, own_misses = [], []
    by_week: dict[tuple[int, int], dict[str, list[tuple[str, float, GameLog]]]] = {}
    for player in players:
        when = (player.season, player.week)
        if when not in by_week:
            grouped: dict[str, list[tuple[str, float, GameLog]]] = defaultdict(list)
            for player_id, log in _before(dataset, *when):
                grouped[dataset.positions[player_id]].append(
                    (player_id, scoring.points(log.stats), log)
                )
            by_week[when] = grouped
        past = by_week[when][player.position]
        average = sum(points for _, points, _ in past) / len(past)
        own = [
            (points, log) for found, points, log in past if found == player.player_id and log.stats
        ][:MAX_GAMES]
        weights = [
            DECAY**age * (LAST_SEASON if log.season < player.season else 1.0)
            for age, (_, log) in enumerate(own)
        ]
        recent = sum(w * points for w, (points, _) in zip(weights, own, strict=True))
        own_average = (recent + PRIOR_GAMES * average) / (sum(weights) + PRIOR_GAMES)
        position_misses.append(player.actual - average)
        own_misses.append(player.actual - own_average)
    return position_misses, own_misses


def _rms(values: Sequence[float]) -> float:
    return math.sqrt(sum(value * value for value in values) / len(values))


def spread_fit(players: Sequence[GradedPlayer], seed: int = 1) -> tuple[float, float, float]:
    """The multiple of every spread that fits the misses best, and a 95% range for it from
    drawing the weeks again."""
    by_week: dict[tuple[int, int], list[float]] = defaultdict(list)
    for player in players:
        by_week[(player.season, player.week)].append(player.miss / player.spread)
    weeks = list(by_week.values())
    # Not for security: the seed only makes the range repeatable.
    rng = random.Random(seed)  # noqa: S311
    draws = sorted(
        _rms([z for week in rng.choices(weeks, k=len(weeks)) for z in week])
        for _ in range(RESAMPLES)
    )
    fit = _rms([z for week in weeks for z in week])
    return fit, draws[int(0.025 * RESAMPLES)], draws[int(0.975 * RESAMPLES) - 1]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--first", type=int, default=2013)
    parser.add_argument("--last", type=int, default=2019)
    args = parser.parse_args()
    scoring = standard_scoring(0.5)
    dataset = load(args.first, args.last)
    weeks = replay(
        dataset, range(args.first, args.last + 1), scoring, positions=set(DEFENDER_POSITIONS)
    )
    everyone = [player for week in weeks for player in week.players]
    print(f"Seasons {args.first} to {args.last}: {len(weeks)} weeks, {len(everyone)} defenders")
    for position in (*DEFENDER_POSITIONS, ALL_POSITIONS):
        players = [p for p in everyone if position in {ALL_POSITIONS, p.position}]
        position_misses, own_misses = simple_misses(dataset, players, scoring)
        scored = sum(player.actual for player in players) / len(players)
        print(f"{position}: {len(players)} games, average {scored:.3f} points")
        for name, misses in (
            ("Model", [player.miss for player in players]),
            ("Position average", position_misses),
            ("Own recent average", own_misses),
        ):
            average = sum(abs(miss) for miss in misses) / len(misses)
            print(f"  {name:19s} typical miss {_rms(misses):.3f}, average miss {average:.3f}")
        for label, group in (
            ("every week", players),
            (f"weeks {FIRST_TEST_WEEK}+", [p for p in players if p.week >= FIRST_TEST_WEEK]),
        ):
            (row,) = (row for row in accuracy(group) if row.position == position)
            fit, low, high = spread_fit(group)
            print(
                f"  Spreads, {label}: within one {row.within_one:.1%}, within two "
                f"{row.within_two:.1%}, best multiple {fit:.3f} ({low:.3f} to {high:.3f}), "
                f"bias {row.bias:+.2f}"
            )


if __name__ == "__main__":
    main()
