# ruff: noqa: T201 - a script whose output is what it prints
"""Measure how honest the spreads shown in weeks 1 to 3 are, against later weeks (#247, #75).

Each projection's spread is the typical miss of its source's past projections in weeks 4
and later, this season and last (`FIRST_TEST_WEEK` in `src/sportstools/projections/
spread.py`). Week 1's projections rest on last season's games alone, at half weight, and
weeks 2 and 3 on one or two of this season's, so their misses may be wider than the spread
says. This replays every season from --first to --last with `sportstools backtest`'s code,
each week projected from only what was known before it, for each source and scoring, and
prints two measures for weeks 1, 2, 3 and 4 and later:

- The start/sit calls in made-up leagues: the confidence they stated, how often they were
  right, and the multiple of every spread shown that fits them best, with the range that
  chance allows it, as `sportstools backtest` reports them. A multiple near 1 means the
  spreads are honest.
- The players projected for --min-points or more: the typical miss over the spread shown,
  near 1 when the spread is honest, and that figure over weeks 4 and later's, with a 95%
  range from drawing the seasons again. A week's spreads would need widening by about that
  ratio to be as honest as the later weeks'. The ratio and its range count only seasons
  with later weeks played, and a season without them, such as one in its first weeks, is
  named as left out.

    uv run python scripts/week_one_spread.py
    uv run python scripts/week_one_spread.py --first 2020 --sources model --ppr 0.5

It reads nflverse's public statistics (CC BY 4.0) into the tool's cache directory, as the
weekly commands do. It reads no fantasy league, and prints only totals, never a player.
Only players who went on to play are counted, as in the backtest, and a player with no
past games, such as a rookie in week 1, has no projection to count.
"""

import argparse
import math
import random
from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from sportstools.backtest.command import default_seasons, seasons_to_load, standard_scoring
from sportstools.backtest.leagues import DEFAULT_LEAGUES, DEFAULT_SEED, grade
from sportstools.backtest.models import GradedCall, GradedPlayer
from sportstools.backtest.replay import replay
from sportstools.backtest.scores import fit_spread_scale, summarize
from sportstools.config import load_settings
from sportstools.projections.models import Dataset
from sportstools.projections.nflverse import SNAP_FIRST_SEASON, load_dataset
from sportstools.projections.sources import SOURCES, source_factory
from sportstools.projections.spread import FIRST_TEST_WEEK
from sportstools.sleeper.cache import FileCache

# Week 1 rests on last season's games, and the usage model reads their snap counts, which
# nflverse has from 2013. So the replays start the season after, as the usage model's do in
# `scripts/backtest_stash.py`, and every week 1 has last season's snap counts behind it.
FIRST_SEASON = SNAP_FIRST_SEASON + 1
LATER = f"{FIRST_TEST_WEEK}+"
GROUPS = (*(str(week) for week in range(1, FIRST_TEST_WEEK)), LATER)
MIN_POINTS = 5.0
RESAMPLES = 1000
PPRS = (0.0, 0.5, 1.0)


def week_group(week: int) -> str:
    """The group a week is reported in: its own number before `FIRST_TEST_WEEK`, the later
    weeks together."""
    return str(week) if week < FIRST_TEST_WEEK else LATER


@dataclass(frozen=True)
class CallRow:
    group: str
    calls: int
    weeks: int
    stated: float
    right: float
    # The 95% margin of error on right less stated, by week. None with too few weeks.
    margin: float | None
    scale: float
    low: float | None
    high: float | None


def call_rows(calls: Iterable[GradedCall]) -> list[CallRow]:
    """The calls of each group that has any, with the spread multiple that fits them."""
    grouped: dict[str, list[GradedCall]] = defaultdict(list)
    for call in calls:
        grouped[week_group(call.week)].append(call)
    rows = []
    for group in GROUPS:
        found = grouped.get(group, [])
        band = summarize(found)
        fit = fit_spread_scale(found)
        if band is None or fit is None:
            continue
        rows.append(
            CallRow(
                group,
                band.calls,
                fit.weeks,
                band.stated,
                band.right,
                band.margin,
                fit.scale,
                fit.low,
                fit.high,
            )
        )
    return rows


# For each group and season, the sum of each squared miss over its spread, and the count.
Sums = dict[str, dict[int, tuple[float, int]]]


def squared_misses(players: Iterable[GradedPlayer], min_points: float) -> Sums:
    """Each squared miss over its spread, summed by group and season."""
    sums: dict[str, dict[int, list[float]]] = defaultdict(lambda: defaultdict(lambda: [0.0, 0]))
    for player in players:
        if player.projected < min_points or player.spread <= 0.0:
            continue
        total = sums[week_group(player.week)][player.season]
        total[0] += (player.miss / player.spread) ** 2
        total[1] += 1
    return {
        group: {season: (total[0], int(total[1])) for season, total in by_season.items()}
        for group, by_season in sums.items()
    }


def _honesty(by_season: dict[int, tuple[float, int]], seasons: Sequence[int]) -> float | None:
    """The typical miss over the spread, over the seasons given, each as often as given."""
    total = sum(by_season.get(season, (0.0, 0))[0] for season in seasons)
    count = sum(by_season.get(season, (0.0, 0))[1] for season in seasons)
    return math.sqrt(total / count) if count else None


@dataclass(frozen=True)
class PlayerRow:
    group: str
    players: int
    # The typical miss over the spread shown: 1 when the spreads are honest.
    honesty: float
    # `honesty` over the later weeks', with its 95% range. None for the later weeks.
    ratio: float | None = None
    low: float | None = None
    high: float | None = None
    # The seasons with players in this group but none in the later weeks, which the ratio
    # and its range leave out. Empty for the later weeks themselves.
    left_out: tuple[int, ...] = ()


def player_rows(sums: Sums, resamples: int, rng: random.Random) -> list[PlayerRow]:
    """Each group's honesty, and how it compares with the later weeks', drawing the seasons
    again with replacement for the range, since a season's weeks share its players.

    The ratio and its range are taken over the same seasons: those with players in both the
    group and the later weeks. A season whose later weeks are not played yet counts in the
    group's honesty and is named as left out of its ratio.
    """
    later = sums.get(LATER, {})
    rows = []
    for group in GROUPS:
        by_season = sums.get(group, {})
        honesty = _honesty(by_season, sorted(by_season))
        if honesty is None:
            continue
        count = sum(count for _, count in by_season.values())
        paired = sorted(season for season in by_season if season in later)
        if group == LATER or not paired:
            left_out = () if group == LATER else tuple(sorted(by_season))
            rows.append(PlayerRow(group, count, honesty, left_out=left_out))
            continue
        top, bottom = _honesty(by_season, paired), _honesty(later, paired)
        ratio = top / bottom if top is not None and bottom else None
        drawn = []
        for _ in range(resamples):
            picked = [rng.choice(paired) for _ in paired]
            top, bottom = _honesty(by_season, picked), _honesty(later, picked)
            if top is not None and bottom:
                drawn.append(top / bottom)
        drawn.sort()
        low = drawn[int(0.025 * len(drawn))] if drawn else None
        high = drawn[min(len(drawn) - 1, int(0.975 * len(drawn)))] if drawn else None
        left_out = tuple(season for season in sorted(by_season) if season not in later)
        rows.append(PlayerRow(group, count, honesty, ratio, low, high, left_out))
    return rows


def _week_name(group: str) -> str:
    return f"weeks {group[:-1]} and later" if group == LATER else f"week {group}"


def _range(low: float | None, high: float | None) -> str:
    return "no range" if low is None or high is None else f"{low:.2f} to {high:.2f}"


def report(title: str, calls: Sequence[CallRow], players: Sequence[PlayerRow]) -> list[str]:
    """The lines printed for one source under one scoring."""
    lines = [title, "  Start/sit calls: stated, right, and the spread multiple that fits them"]
    for row in calls:
        margin = "" if row.margin is None else f" ± {row.margin:.1%}"
        lines.append(
            f"    {_week_name(row.group):20} {row.calls:7,} calls, {row.weeks:3} weeks: "
            f"{row.stated:.1%} stated, {row.right:.1%} right{margin}; "
            f"fits {row.scale:.2f} ({_range(row.low, row.high)})"
        )
    lines.append("  Players: typical miss over the spread shown, and over the later weeks'")
    for one in players:
        against = (
            ""
            if one.ratio is None
            else f", {one.ratio:.3f} of the later weeks' ({_range(one.low, one.high)})"
        )
        lines.append(
            f"    {_week_name(one.group):20} {one.players:7,} players: {one.honesty:.3f}{against}"
        )
        if one.left_out:
            seasons = ", ".join(str(season) for season in one.left_out)
            lines.append(f"      {seasons} left out of that: no later weeks played yet")
    return lines


def measure(  # noqa: PLR0913 - each is a choice on the command line
    dataset: Dataset,
    seasons: Sequence[int],
    source: str,
    ppr: float,
    *,
    leagues: int = DEFAULT_LEAGUES,
    seed: int = DEFAULT_SEED,
    min_points: float = MIN_POINTS,
    resamples: int = RESAMPLES,
) -> list[str]:
    """Replay the seasons with one source under standard scoring and report both measures."""
    weeks = replay(dataset, seasons, standard_scoring(ppr), source=source_factory(source))
    calls = call_rows(grade(weeks, leagues=leagues, seed=seed))
    sums = squared_misses((player for week in weeks for player in week.players), min_points)
    # Not for security: the seed only makes the ranges repeatable.
    rng = random.Random(seed)  # noqa: S311
    title = f"{source}, {ppr:g} points a reception, {seasons[0]} to {seasons[-1]}:"
    return report(title, calls, player_rows(sums, resamples, rng))


def _numbers(text: str) -> list[float]:
    """Numbers separated by commas, as --ppr takes them."""
    try:
        return [float(value) for value in text.split(",")]
    except ValueError:
        raise argparse.ArgumentTypeError("--ppr takes numbers separated by commas") from None


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    latest = default_seasons(datetime.now(UTC).astimezone().date())[1]
    parser.add_argument("--first", type=int, default=FIRST_SEASON, help="the first season")
    parser.add_argument("--last", type=int, default=latest, help="the last season")
    parser.add_argument(
        "--sources", default=",".join(SOURCES), help="the sources, separated by commas"
    )
    parser.add_argument(
        "--ppr",
        type=_numbers,
        default=list(PPRS),
        help="points a reception, separated by commas",
    )
    parser.add_argument("--leagues", type=int, default=20, help="made-up leagues a week")
    parser.add_argument("--min-points", type=float, default=MIN_POINTS, help="smallest projection")
    parser.add_argument("--resamples", type=int, default=RESAMPLES, help="draws behind a range")
    parser.add_argument("--cache-dir", type=Path, help="where nflverse's files are kept")
    args = parser.parse_args(argv)
    if not args.first <= args.last:
        parser.error("--first must not be after --last")
    sources = [name.strip() for name in args.sources.split(",") if name.strip()]
    if unknown := [name for name in sources if name not in SOURCES]:
        parser.error(f"unknown source {', '.join(unknown)}: use {' or '.join(SOURCES)}")
    if args.leagues < 1 or args.resamples < 1:
        parser.error("--leagues and --resamples must be at least 1")
    cache_dir = args.cache_dir or load_settings().cache_dir
    seasons = list(range(args.first, args.last + 1))
    dataset = load_dataset(seasons_to_load(seasons), cache_dir / "nflverse", FileCache(cache_dir))
    for source in sources:
        for ppr in args.ppr:
            lines = measure(
                dataset,
                seasons,
                source,
                ppr,
                leagues=args.leagues,
                min_points=args.min_points,
                resamples=args.resamples,
            )
            print("\n".join(lines), end="\n\n")
    print("Player statistics and schedules: nflverse (CC BY 4.0).")


if __name__ == "__main__":
    main()
