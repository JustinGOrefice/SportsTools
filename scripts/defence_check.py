# ruff: noqa: T201 - a script whose output is what it prints
"""Measure the team-defence projections against past seasons (part of #1).

Team defences are projected by `src/sportstools/projections/defence.py`, whose settings were
fitted on the 2013 to 2019 seasons. This replays every week of the seasons from --first to
--last with `sportstools backtest`'s code, each week projected from only what was known
before it, scores the defences with Sleeper's default team-defence settings (the backtest's
standard scoring), and prints:

- The typical miss (root mean square) and the average miss, in fantasy points, beside two
  simpler forecasts: the league's average for a defence, and the defence's own recent
  average, weighted as the baseline weighs a player's games.
- The log loss of the chances given to each range of points allowed and of yards allowed,
  beside the share of the past games that landed in each range. Lower is better.
- How honest the spreads are: the share of results within one spread and two, near 68% and
  95% for honest spreads, and the multiple of every spread that fits the misses best (the
  root mean square of each miss over its spread), with a 95% range from drawing the weeks
  again. `DEFENCE_SPREAD_SCALE` in `src/sportstools/projections/spread.py` holds the figure.

    uv run python scripts/defence_check.py
    uv run python scripts/defence_check.py --first 2020 --last 2026

It reads nflverse's public team statistics and schedules (CC BY 4.0) into the tool's cache
directory, as the weekly commands do. It reads no fantasy league, and prints only totals.
"""

import argparse
import math
import random
from collections import defaultdict
from collections.abc import Sequence
from typing import Any

from sportstools.backtest.command import seasons_to_load, standard_scoring
from sportstools.backtest.models import GradedPlayer
from sportstools.backtest.replay import replay, season_window
from sportstools.backtest.scores import accuracy
from sportstools.config import load_settings
from sportstools.projections.defence import (
    POINTS_ALLOWED_RANGES,
    YARDS_ALLOWED_RANGES,
    DefenceModel,
    Ranges,
)
from sportstools.projections.models import TEAM_DEFENCE, Dataset, GameLog
from sportstools.projections.nflverse import (
    SCHEDULE_COLUMNS,
    TEAM_COLUMNS,
    build_dataset,
)
from sportstools.projections.spread import FIRST_TEST_WEEK
from sportstools.sleeper.models import ScoringSettings

RESAMPLES = 1000
# How the baseline weighs a player's games, for the defence's own recent average.
DECAY, LAST_SEASON, PRIOR_GAMES, MAX_GAMES = 0.9, 0.5, 1.0, 16
# The least chance a range is given, so a range given none costs a finite loss.
FLOOR = 1e-6


def load(first: int, last: int) -> Dataset:
    """Team defences' games and the schedule, for the seasons asked and the one before."""
    import nflreadpy  # noqa: PLC0415 - slow to load
    from nflreadpy.config import update_config  # noqa: PLC0415

    update_config(cache_mode="filesystem", cache_dir=load_settings().cache_dir / "nflverse")
    seasons = seasons_to_load(range(first, last + 1))
    teams = nflreadpy.load_team_stats(seasons).select(TEAM_COLUMNS)
    schedules = nflreadpy.load_schedules(seasons).select(SCHEDULE_COLUMNS)
    return build_dataset(
        (), schedules.iter_rows(named=True), (), team_rows=teams.iter_rows(named=True)
    )


def _before(dataset: Dataset, season: int, week: int) -> list[tuple[str, GameLog]]:
    """Every defence's games before the week, this season and last, latest first."""
    found = [
        (team, log)
        for team, logs in dataset.logs.items()
        for log in logs
        if log.when < (season, week) and log.season >= season - 1
    ]
    return sorted(found, key=lambda item: item[1].when, reverse=True)


def simple_misses(
    dataset: Dataset, players: Sequence[GradedPlayer], scoring: ScoringSettings
) -> tuple[list[float], list[float]]:
    """The misses of the league's average and of each defence's own recent average."""
    league_misses, own_misses = [], []
    by_week: dict[tuple[int, int], list[tuple[str, GameLog]]] = {}
    for player in players:
        when = (player.season, player.week)
        if when not in by_week:
            by_week[when] = _before(dataset, *when)
        past = by_week[when]
        league = sum(scoring.points(log.stats) for _, log in past) / len(past)
        own = [log for team, log in past if team == player.player_id][:MAX_GAMES]
        weights = [
            DECAY**age * (LAST_SEASON if log.season < player.season else 1.0)
            for age, log in enumerate(own)
        ]
        recent = sum(w * scoring.points(log.stats) for w, log in zip(weights, own, strict=True))
        average = (recent + PRIOR_GAMES * league) / (sum(weights) + PRIOR_GAMES)
        league_misses.append(player.actual - league)
        own_misses.append(player.actual - average)
    return league_misses, own_misses


def _landed(ranges: Ranges, stats: dict[str, float] | Any) -> int:
    return next(place for place, (name, _) in enumerate(ranges) if stats.get(name))


def range_losses(
    dataset: Dataset, players: Sequence[GradedPlayer]
) -> dict[str, tuple[float, float]]:
    """The log loss of the model's chances for each kind of range, and of the past share."""
    losses: dict[str, list[float]] = defaultdict(list)
    models: dict[int, DefenceModel] = {}
    actual = {(team, log.when): log for team, logs in dataset.logs.items() for log in logs}
    for player in players:
        if player.season not in models:
            models[player.season] = DefenceModel(season_window(dataset, player.season))
        projected = models[player.season].project_week(player.season, player.week)
        past = _before(dataset, player.season, player.week)
        result = actual[(player.player_id, (player.season, player.week))].stats
        for kind, ranges in (("points", POINTS_ALLOWED_RANGES), ("yards", YARDS_ALLOWED_RANGES)):
            place = _landed(ranges, result)
            chance = projected[player.player_id].stats.get(ranges[place][0], 0.0)
            share = sum(1 for _, log in past if _landed(ranges, log.stats) == place) / len(past)
            losses[kind].append(-math.log(max(chance, FLOOR)))
            losses[f"{kind} share"].append(-math.log(max(share, FLOOR)))
    return {
        kind: (sum(losses[kind]) / len(losses[kind]), sum(losses[f"{kind} share"]) / len(players))
        for kind in ("points", "yards")
    }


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
    weeks = replay(dataset, range(args.first, args.last + 1), scoring, positions={TEAM_DEFENCE})
    players = [player for week in weeks for player in week.players]
    print(f"Seasons {args.first} to {args.last}: {len(weeks)} weeks, {len(players)} defences")
    league_misses, own_misses = simple_misses(dataset, players, scoring)
    model_misses = [player.miss for player in players]
    for name, misses in (
        ("Model", model_misses),
        ("League average", league_misses),
        ("Own recent average", own_misses),
    ):
        average = sum(abs(miss) for miss in misses) / len(misses)
        print(f"  {name:19s} typical miss {_rms(misses):.3f}, average miss {average:.3f}")
    for kind, (model, share) in range_losses(dataset, players).items():
        print(f"  Ranges of {kind} allowed: log loss {model:.4f}, past share {share:.4f}")
    for label, group in (
        ("every week", players),
        (f"weeks {FIRST_TEST_WEEK}+", [p for p in players if p.week >= FIRST_TEST_WEEK]),
    ):
        (row,) = (row for row in accuracy(group) if row.position == "DEF")
        fit, low, high = spread_fit(group)
        print(
            f"  Spreads, {label}: within one {row.within_one:.1%}, within two "
            f"{row.within_two:.1%}, best multiple {fit:.3f} ({low:.3f} to {high:.3f}), "
            f"bias {row.bias:+.2f}"
        )


if __name__ == "__main__":
    main()
