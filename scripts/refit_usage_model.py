# ruff: noqa: T201 - a script whose output is what it prints
"""Fit the usage model's settings again on 2013 to 2019, and test them on 2020 on (#319, #75).

The settings in `ModelConfig` (`src/sportstools/projections/model.py`) were fitted on 2013
to 2019 with half a point for each reception, but the script that fitted them was not kept.
The owner chose on 2026-12-24 to fit them again with a script kept in the repository,
fitted on 2013 to 2019 and tested on 2020 to 2026, changing a setting only if it does better
on the seasons it was not fitted on (ROADMAP.md, "Decisions"). This is that script. It
changes no setting itself: it prints what it finds.

Every week of each season is projected from only what was known before it, as
`sportstools backtest` replays it: the data cut to the season and the one before, and each
player placed on the team he played for. The usage model is graded on the players today's
settings project for --min-points or more, the same players for every candidate, by the
typical miss (the root of the average squared miss) under the scoring asked.

- **Fit.** Each setting in turn, in `ModelConfig`'s order, is tried at each of its steps
  with the others held, and keeps the step with the smallest typical miss on the fitted
  seasons, or the one nearest the value held when steps tie. When the best step is the
  first or last tried, the next one beyond it is tried too, as far as the setting's bounds
  allow, so the best value is not left outside the steps. --passes goes round the
  settings again with the values found so far, and stops early once a pass changes
  nothing.
- **Test.** On the tested seasons, today's settings are graded against each setting moved
  alone to its fitted value, against those that do better alone moved together, and against
  every fitted value together: the average squared miss with the change less without it,
  with a 95% margin that counts each week as one unit. A change does better when it is
  below zero by more than the margin, the owner's test for making it. Those that do better
  alone were picked on the tested seasons, so together they look a little better there than
  they are. Two of them can put right the same thing, so each is also graded on top of the
  others: with all of them against all but that one.

    uv run python scripts/refit_usage_model.py
    uv run python scripts/refit_usage_model.py --settings snap_weight,yards_prior --passes 1

A pass replays the fitted seasons once for each step tried, about 4 seconds a season, with
--workers of them side by side. A full pass over 2013 to 2019 takes about 10 minutes.
--settings fits only those named. It reads nflverse's
public statistics (CC BY 4.0) into the tool's cache directory, as the weekly commands do.
It reads no fantasy league, and prints only totals, never a player. The 2026 season is best
tested once its regular season is over, after week 18.
"""

import argparse
import math
from collections import defaultdict
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from concurrent.futures import ProcessPoolExecutor
from contextlib import contextmanager
from dataclasses import dataclass, fields, replace
from datetime import UTC, datetime
from pathlib import Path

from sportstools.backtest.command import default_seasons, seasons_to_load, standard_scoring
from sportstools.backtest.replay import graded_weeks, season_window
from sportstools.config import load_settings
from sportstools.projections.model import FITTED_SEASONS, ModelConfig, UsageModel
from sportstools.projections.models import PLAYER_POSITIONS, Dataset
from sportstools.projections.nflverse import load_dataset
from sportstools.sleeper.cache import FileCache
from sportstools.sleeper.models import ScoringSettings

FIT_FIRST, FIT_LAST = FITTED_SEASONS
MIN_POINTS = 5.0
PPR = 0.5
PASSES = 1
WORKERS = 8
# The 95% margin, in standard errors, and the units a margin needs.
MARGIN = 1.96
MIN_UNITS = 2

# How much less each game counts than the one after it, which each position has its own of.
USAGE_DECAYS = ("qb_usage_decay", "rb_usage_decay", "wr_usage_decay", "te_usage_decay")

# The steps tried for each setting, around today's value, and the bounds a step beyond the
# last may not pass. A weight or a share runs from 0 to 1; a prior or a strength from 0 up.
STEPS: Mapping[str, tuple[float, ...]] = {
    **dict.fromkeys(USAGE_DECAYS, (0.4, 0.5, 0.6, 0.7, 0.8)),
    "last_season": (0.3, 0.4, 0.5, 0.6, 0.7),
    "share_prior": (0.05, 0.1, 0.2, 0.4),
    "snap_prior": (0.1, 0.25, 0.5, 1.0),
    "snap_weight": (0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9),
    "count_prior": (2.0, 3.0, 4.0, 6.0, 8.0),
    "yards_prior": (0.5, 1.0, 1.5, 2.0, 3.0, 4.0),
    "score_prior": (20.0, 30.0, 40.0, 60.0, 80.0),
    "team_decay": (0.85, 0.9, 0.95, 1.0),
    "team_prior": (2.0, 4.0, 8.0),
    "defence_prior": (4.0, 8.0, 16.0),
    "yards_total": (0.0, 0.25, 0.5),
    "score_total": (0.5, 1.0, 1.5),
    "limit": (0.1, 0.2, 0.3),
    "baseline_weight": (0.0, 0.1, 0.2, 0.3, 0.4),
    "handoff": (0.2, 0.3, 0.4, 0.5, 0.6),
}
FRACTIONS = frozenset(
    {*USAGE_DECAYS, "last_season", "snap_weight", "team_decay", "baseline_weight", "handoff"}
)
# How many steps beyond the last tried a fit may go, each way.
MAX_BEYOND = 4

# A player in a week: the season, the week and his id.
Key = tuple[int, int, str]
# His projected points and the points he scored.
Points = dict[Key, tuple[float, float]]
# Builds what one candidate projected: the seasons and the settings.
Replay = Callable[[Sequence[int], ModelConfig], Points]


def setting_names() -> tuple[str, ...]:
    """`ModelConfig`'s settings, in its order."""
    return tuple(item.name for item in fields(ModelConfig))


def replay_points(
    dataset: Dataset, seasons: Iterable[int], config: ModelConfig, scoring: ScoringSettings
) -> Points:
    """What the usage model with `config` projected for each player in each finished week of
    the seasons, and what he scored, as `sportstools backtest` replays them.

    Team defences are left out: they have a model of their own, which `config` does not move.
    """
    players = {key for key, position in dataset.positions.items() if position in PLAYER_POSITIONS}
    dataset = replace(
        dataset,
        logs={key: logs for key, logs in dataset.logs.items() if key in players},
        positions={key: dataset.positions[key] for key in players},
    )
    found: Points = {}
    for season in sorted(set(seasons)):
        window = season_window(dataset, season)
        model = UsageModel(window, config)
        played: dict[int, dict[str, str]] = defaultdict(dict)
        scored: dict[tuple[int, str], float] = {}
        for player_id, logs in window.logs.items():
            for log in logs:
                if log.season == season:
                    played[log.week][player_id] = log.team
                    scored[(log.week, player_id)] = scoring.points(log.stats)
        for week in graded_weeks(window, season):
            teams: dict[str, str | None] = dict(played.get(week, {}))
            projections = model.project_week(season, week, teams)
            for player_id in sorted(teams):
                projection = projections.get(player_id)
                if projection is None:
                    continue  # nothing to go on, such as a player's first game in two seasons
                found[(season, week, player_id)] = (
                    scoring.points(projection.stats),
                    scored[(week, player_id)],
                )
    return found


# The seasons a worker process replays, each with the one before it.
_held: dict[int, Dataset] = {}


def _hold(windows: Mapping[int, Dataset]) -> None:
    """Gives a worker process its seasons as it starts, so they are handed over once."""
    _held.update(windows)


def _replay_held(season: int, config: ModelConfig, scoring: ScoringSettings) -> Points:
    return replay_points(_held[season], [season], config, scoring)


@contextmanager
def replayer(
    dataset: Dataset, seasons: Sequence[int], scoring: ScoringSettings, workers: int
) -> Iterator[Replay]:
    """`replay_points` over any of `seasons`, with up to `workers` of them side by side.

    Each season stays with one worker process, so none holds more of the data than it needs.
    With one worker the seasons are replayed in this process.
    """
    if workers == 1:
        yield lambda asked, config: replay_points(dataset, asked, config, scoring)
        return
    shares: list[dict[int, Dataset]] = [{} for _ in range(min(workers, len(seasons)))]
    for at, season in enumerate(seasons):
        shares[at % len(shares)][season] = season_window(dataset, season)
    pools = [ProcessPoolExecutor(1, initializer=_hold, initargs=(share,)) for share in shares]
    pool_of = {season: pool for share, pool in zip(shares, pools, strict=True) for season in share}

    def replay(asked: Sequence[int], config: ModelConfig) -> Points:
        jobs = [
            pool_of[season].submit(_replay_held, season, config, scoring)
            for season in sorted(set(asked))
        ]
        return {key: points for job in jobs for key, points in job.result().items()}

    try:
        yield replay
    finally:
        for pool in pools:
            pool.shutdown(cancel_futures=True)


def graded_keys(points: Points, min_points: float) -> frozenset[Key]:
    """The players in each week whose projection is `min_points` or more."""
    return frozenset(key for key, (projected, _) in points.items() if projected >= min_points)


def typical_miss(points: Points, keys: Iterable[Key]) -> float | None:
    """The root of the average squared miss over `keys`. None when none is projected."""
    misses = [(points[key][1] - points[key][0]) ** 2 for key in keys if key in points]
    return math.sqrt(sum(misses) / len(misses)) if misses else None


def _beyond(name: str, steps: Sequence[float], upward: bool) -> float | None:
    """The next step past the last tried, one way, or None at the setting's bound."""
    ordered = sorted(steps)
    if len(ordered) < MIN_UNITS:
        gap = abs(ordered[0]) or 1.0
    else:
        gap = ordered[-1] - ordered[-2] if upward else ordered[1] - ordered[0]
    value = round(ordered[-1] + gap if upward else ordered[0] - gap, 6)
    if value < 0.0 or (name in FRACTIONS and value > 1.0):
        return None
    return value


@dataclass(frozen=True)
class Fitted:
    name: str
    today: float
    value: float
    # Each step tried and its typical miss on the fitted seasons, in the order tried.
    tried: tuple[tuple[float, float], ...]


def fit_setting(  # noqa: PLR0913 - the misses kept between calls are named
    name: str,
    config: ModelConfig,
    replay: Replay,
    seasons: Sequence[int],
    keys: frozenset[Key],
    *,
    misses: dict[ModelConfig, float] | None = None,
) -> Fitted:
    """The step of one setting with the smallest typical miss, the others held.

    `misses` holds the typical miss of each set of settings already replayed, and gains
    those replayed here, so that no set is replayed twice.
    """
    misses = {} if misses is None else misses
    tried: dict[float, float] = {}

    def grade(value: float) -> None:
        candidate = replace(config, **{name: value})
        if candidate not in misses:
            miss = typical_miss(replay(seasons, candidate), keys)
            misses[candidate] = math.inf if miss is None else miss
        tried[value] = misses[candidate]

    held = getattr(config, name)

    def best() -> float:
        # A tie goes to the value nearest the one held, so a setting that changes nothing
        # stays as it is.
        return min(tried, key=lambda value: (tried[value], abs(value - held), value))

    for value in sorted({*STEPS[name], held}):
        grade(value)
    for _ in range(MAX_BEYOND):
        found = best()
        ordered = sorted(tried)
        if found not in (ordered[0], ordered[-1]):
            break
        beyond = _beyond(name, ordered, upward=found == ordered[-1])
        if beyond is None or beyond in tried:
            break
        grade(beyond)
    return Fitted(name, getattr(ModelConfig(), name), best(), tuple(tried.items()))


def fit(  # noqa: PLR0913 - each is a choice on the command line
    names: Sequence[str],
    replay: Replay,
    seasons: Sequence[int],
    keys: frozenset[Key],
    *,
    passes: int = PASSES,
    log: Callable[[str], None] = print,
    known: Mapping[ModelConfig, float] | None = None,
) -> tuple[ModelConfig, list[Fitted]]:
    """The settings fitted one at a time, going round `passes` times at most.

    `known` gives the typical miss of any set of settings already replayed, such as today's,
    so that it is not replayed again.
    """
    config = ModelConfig()
    misses = dict(known or {})
    found: dict[str, Fitted] = {}
    for number in range(1, passes + 1):
        changed = False
        for name in names:
            fitted = fit_setting(name, config, replay, seasons, keys, misses=misses)
            found[name] = fitted
            if fitted.value != getattr(config, name):
                config = replace(config, **{name: fitted.value})
                changed = True
            log(f"  pass {number}, {name}: {fitted.value:g} (today {fitted.today:g})")
        if not changed:
            break
    return config, [found[name] for name in names]


@dataclass(frozen=True)
class Test:
    label: str
    players: int
    weeks: int
    # The typical miss without the change and with it.
    before: float
    after: float
    # The average squared miss with the change less without it, and its 95% margin.
    change: float
    margin: float | None

    @property
    def better(self) -> bool:
        """Whether the change does better by more than the margin."""
        return self.margin is not None and self.change < -self.margin


def compare(label: str, today: Points, changed: Points, keys: Iterable[Key]) -> Test | None:
    """Today's settings against a change on `keys`, each week one unit for the margin."""
    units: dict[tuple[int, int], list[float]] = defaultdict(list)
    for key in keys:
        if key not in today or key not in changed:
            continue
        before = (today[key][1] - today[key][0]) ** 2
        after = (changed[key][1] - changed[key][0]) ** 2
        units[key[:2]].append(after - before)
    count = sum(len(values) for values in units.values())
    if not count:
        return None
    change = sum(sum(values) for values in units.values()) / count
    margin = None
    if len(units) >= MIN_UNITS:
        residuals = [sum(values) - change * len(values) for values in units.values()]
        variance = sum(value**2 for value in residuals) * len(units) / (len(units) - 1)
        margin = MARGIN * math.sqrt(variance) / count
    graded = [key for key in keys if key in today and key in changed]
    before = typical_miss(today, graded) or 0.0
    after = typical_miss(changed, graded) or 0.0
    return Test(label, count, len(units), before, after, change, margin)


def test(
    found: Sequence[Fitted],
    fitted: ModelConfig,
    replay: Replay,
    seasons: Sequence[int],
    min_points: float,
) -> list[Test]:
    """What each change does on `seasons`: each setting that moved, alone; those that do better
    alone, together, when they are some of several; each of those on top of the others; and
    every fitted value together."""
    today = replay(seasons, ModelConfig())
    keys = graded_keys(today, min_points)
    results: list[Test] = []

    def grade(label: str, before: Points, after: Points) -> bool:
        result = compare(label, before, after, keys)
        if result is None:
            return False
        results.append(result)
        return result.better

    moved = [item for item in found if item.value != item.today]
    better: dict[str, float] = {}
    for item in moved:
        alone = replay(seasons, replace(ModelConfig(), **{item.name: item.value}))
        if grade(f"{item.name} {item.today:g} to {item.value:g}", today, alone):
            better[item.name] = item.value
    if len(better) > 1:
        picked = replay(seasons, replace(ModelConfig(), **better))
        if len(better) < len(moved):
            grade(f"those {len(better)} that do better alone, together", today, picked)
        for name in better:
            others = {other: value for other, value in better.items() if other != name}
            without = replay(seasons, replace(ModelConfig(), **others))
            grade(f"{name} on top of {', '.join(others)}", without, picked)
    if len(moved) > 1:
        grade("every fitted value", today, replay(seasons, fitted))
    return results


def _range(seasons: Sequence[int]) -> str:
    return f"{seasons[0]} to {seasons[-1]}"


def report(
    found: Sequence[Fitted],
    results: Sequence[Test],
    fitted_seasons: Sequence[int],
    tested_seasons: Sequence[int],
    ppr: float,
) -> list[str]:
    """The lines printed once the fit and the test are done."""
    lines = [
        f"Usage model, {ppr:g} points a reception, fitted on {_range(fitted_seasons)}:",
    ]
    for item in found:
        steps = ", ".join(f"{value:g} {miss:.4f}" for value, miss in sorted(item.tried))
        lines.append(f"  {item.name}: today {item.today:g}, fitted {item.value:g} ({steps})")
    lines.append(
        f"Tested on {_range(tested_seasons)}, against today's settings, or against those named "
        "after 'on top of':"
    )
    if not results:
        lines.append("  no setting moved, so nothing to test")
    for result in results:
        margin = "no margin" if result.margin is None else f"± {result.margin:.4f}"
        verdict = "better" if result.better else "not better by more than the margin"
        lines.append(
            f"  {result.label}: typical miss {result.before:.4f} to {result.after:.4f}, "
            f"squared miss {result.change:+.4f} {margin} over {result.players:,} players "
            f"in {result.weeks} weeks, {verdict}"
        )
    return lines


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    latest = default_seasons(datetime.now(UTC).astimezone().date())[1]
    parser.add_argument("--fit-first", type=int, default=FIT_FIRST, help="the first season fitted")
    parser.add_argument("--fit-last", type=int, default=FIT_LAST, help="the last season fitted")
    parser.add_argument("--last", type=int, default=latest, help="the last season tested")
    parser.add_argument(
        "--settings",
        default=",".join(setting_names()),
        help="the settings to fit, separated by commas, in ModelConfig's order",
    )
    parser.add_argument("--passes", type=int, default=PASSES, help="rounds of the settings")
    parser.add_argument("--ppr", type=float, default=PPR, help="points a reception")
    parser.add_argument("--min-points", type=float, default=MIN_POINTS, help="smallest projection")
    parser.add_argument("--workers", type=int, default=WORKERS, help="seasons replayed at a time")
    parser.add_argument("--cache-dir", type=Path, help="where nflverse's files are kept")
    args = parser.parse_args(argv)
    if not args.fit_first <= args.fit_last < args.last:
        parser.error("the fitted seasons must come before --last, first to last")
    known = setting_names()
    names = [name.strip() for name in args.settings.split(",") if name.strip()]
    if unknown := [name for name in names if name not in known]:
        parser.error(f"unknown setting {', '.join(unknown)}: use {', '.join(known)}")
    if args.passes < 1:
        parser.error("--passes must be at least 1")
    if args.workers < 1:
        parser.error("--workers must be at least 1")
    names = [name for name in known if name in names]
    cache_dir = args.cache_dir or load_settings().cache_dir
    fitted_seasons = list(range(args.fit_first, args.fit_last + 1))
    tested_seasons = list(range(args.fit_last + 1, args.last + 1))
    dataset = load_dataset(
        seasons_to_load([*fitted_seasons, *tested_seasons]),
        cache_dir / "nflverse",
        FileCache(cache_dir),
    )
    scoring = standard_scoring(args.ppr)
    with replayer(dataset, [*fitted_seasons, *tested_seasons], scoring, args.workers) as replay:
        today = replay(fitted_seasons, ModelConfig())
        keys = graded_keys(today, args.min_points)
        print(f"Fitting on {_range(fitted_seasons)}:", flush=True)
        config, found = fit(
            names,
            replay,
            fitted_seasons,
            keys,
            passes=args.passes,
            log=lambda line: print(line, flush=True),
            known={ModelConfig(): typical_miss(today, keys) or math.inf},
        )
        results = test(found, config, replay, tested_seasons, args.min_points)
    print("\n".join(report(found, results, fitted_seasons, tested_seasons, args.ppr)))
    print("\nPlayer statistics and schedules: nflverse (CC BY 4.0).")


if __name__ == "__main__":
    main()
