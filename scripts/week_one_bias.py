# ruff: noqa: T201 - a script whose output is what it prints
"""Measure whether week 1's projections lean high or low for three groups, and test a fix
on seasons it was not fitted on (#318, #75).

Week 1 rests on last season's games alone. Three groups may be described badly by them, as
the owner chose on 2026-12-23 to measure: a player on a team other than the one he last
played for, whose share is last season's on another team, and tight ends and running backs
who stayed. Quarterbacks and receivers who stayed are reported beside them as a check, and
get no multiple. Kickers are left out: the usage model gives them the baseline's projection.

This replays week 1 of every season from --first to --last with `sportstools backtest`'s
code, each projected from only what was known before it, for each source, and for each
group and the players projected for --min-points or more prints:

- How far the projections leant, on the fitted seasons and on the tested ones: the average
  miss (what he scored less what he was projected) and the points scored over the points
  projected.
- The multiple of the projected points that fits the fitted seasons best (least squares),
  kept to two places as the settings are.
- On the tested seasons, the average squared miss with that multiple less without it, with
  a 95% margin that counts each team's game in a season as one unit, since its players
  share the game. Below zero by more than the margin means the multiple does better on
  seasons it was not fitted on, the owner's test for using it. Otherwise nothing changes.

    uv run python scripts/week_one_bias.py
    uv run python scripts/week_one_bias.py --sources model --ppr 0.5,1

It reads nflverse's public statistics (CC BY 4.0) into the tool's cache directory, as the
weekly commands do. It reads no fantasy league, and prints only totals, never a player.
Only players who went on to play are counted, as in the backtest, and a player with no
past games, such as a rookie, has no projection to count.
"""

import argparse
import math
from collections import defaultdict
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from pathlib import Path

from sportstools.backtest.command import default_seasons, seasons_to_load, standard_scoring
from sportstools.backtest.models import GradedPlayer
from sportstools.backtest.replay import replay
from sportstools.config import load_settings
from sportstools.projections.models import Dataset, Schedule
from sportstools.projections.nflverse import SNAP_FIRST_SEASON, load_dataset
from sportstools.projections.sources import SOURCES, source_factory
from sportstools.sleeper.cache import FileCache

# Week 1 rests on last season's games, and the usage model reads their snap counts, which
# nflverse has from 2013, so the first week 1 replayed is 2014's, as in
# `scripts/week_one_spread.py`. The tested seasons start in 2020, as the owner's rule for
# fitting the usage model's settings again has them (ROADMAP.md, "Decisions").
FIRST_SEASON = SNAP_FIRST_SEASON + 1
FIRST_TESTED = 2020
MIN_POINTS = 5.0
PPRS = (0.5,)
# The 95% margin, in standard errors.
MARGIN = 1.96
# A margin needs two units or more to spread over.
MIN_UNITS = 2

NEW_TEAM = "on a new team"
TIGHT_ENDS = "tight ends who stayed"
RUNNING_BACKS = "running backs who stayed"
OTHERS = "quarterbacks and receivers who stayed"
GROUPS = (NEW_TEAM, TIGHT_ENDS, RUNNING_BACKS, OTHERS)
# The groups a multiple is fitted for. The others are a check on the measure.
ADJUSTED = (NEW_TEAM, TIGHT_ENDS, RUNNING_BACKS)
# Values by season and team: one team's game in one season.
Units = dict[tuple[int, str], list[float]]
STAYED = {"TE": TIGHT_ENDS, "RB": RUNNING_BACKS, "QB": OTHERS, "WR": OTHERS}


def week_one_only(dataset: Dataset, season: int) -> Dataset:
    """The dataset with `season`'s schedule cut after its week 1, so a replay of the season
    grades week 1 alone.

    The seasons before keep every game, since week 1 is projected from them and the usage
    model reads their betting lines. No statistic is dropped: a projection reads only the
    games before its week.
    """
    games = [
        game
        for game in dataset.schedule.games
        if game.season < season or (game.season == season and game.week == 1)
    ]
    return replace(dataset, schedule=Schedule(games))


def last_teams(dataset: Dataset) -> dict[tuple[int, str], str]:
    """The team each player last played for before each season's week 1, by season and id."""
    found: dict[tuple[int, str], str] = {}
    for player_id, logs in dataset.logs.items():
        for log in logs:
            # Logs are oldest first, so the latest of a season wins.
            found[(log.season + 1, player_id)] = log.team
    return found


def group_of(player: GradedPlayer, teams: Mapping[tuple[int, str], str]) -> str | None:
    """The group a week-1 player is reported in. None for a kicker, and for a player whose
    last team is not known."""
    last = teams.get((player.season, player.player_id))
    if last is None or player.position not in STAYED:
        return None
    return NEW_TEAM if last != player.team else STAYED[player.position]


@dataclass(frozen=True)
class Lean:
    players: int
    # What they scored less what they were projected, on average, and its 95% margin.
    miss: float
    margin: float | None
    # The points they scored over the points they were projected.
    ratio: float


def _unit_margin(units: Mapping[tuple[int, str], Sequence[float]], mean: float) -> float | None:
    """The 95% margin of an average over every value in `units`, each unit's values taken
    together, since players in one team's game share it. None with a single unit."""
    if len(units) < MIN_UNITS:
        return None
    count = sum(len(values) for values in units.values())
    # Each unit's residual is its sum less its count times the average.
    residuals = [sum(values) - mean * len(values) for values in units.values()]
    variance = sum(value**2 for value in residuals) * len(units) / (len(units) - 1)
    return MARGIN * math.sqrt(variance) / count


def _by_game(players: Iterable[GradedPlayer], value: Callable[[GradedPlayer], float]) -> Units:
    units: Units = defaultdict(list)
    for player in players:
        units[(player.season, player.team)].append(value(player))
    return units


def lean(players: Sequence[GradedPlayer]) -> Lean | None:
    projected = sum(player.projected for player in players)
    if not players or not projected:
        return None
    actual = sum(player.actual for player in players)
    miss = (actual - projected) / len(players)
    margin = _unit_margin(_by_game(players, lambda player: player.miss), miss)
    return Lean(len(players), miss, margin, actual / projected)


def fit_multiple(players: Iterable[GradedPlayer]) -> float | None:
    """The multiple of the projected points with the least squared miss, to two places."""
    top = bottom = 0.0
    for player in players:
        top += player.projected * player.actual
        bottom += player.projected**2
    return round(top / bottom, 2) if bottom else None


@dataclass(frozen=True)
class Test:
    players: int
    units: int
    # The average squared miss with the multiple less without it, and its 95% margin.
    change: float
    margin: float | None

    @property
    def better(self) -> bool:
        """Whether the multiple does better by more than the margin."""
        return self.margin is not None and self.change < -self.margin


def test_multiple(players: Sequence[GradedPlayer], multiple: float) -> Test | None:
    """How the multiple does on `players` against no multiple, each team's game a unit."""
    if not players:
        return None

    def change(player: GradedPlayer) -> float:
        with_it = (player.actual - multiple * player.projected) ** 2
        return with_it - (player.actual - player.projected) ** 2

    units = _by_game(players, change)
    mean = sum(sum(values) for values in units.values()) / len(players)
    return Test(len(players), len(units), mean, _unit_margin(units, mean))


@dataclass(frozen=True)
class Row:
    group: str
    fitted: Lean | None
    tested: Lean | None
    multiple: float | None
    test: Test | None


def rows(
    players: Iterable[GradedPlayer],
    teams: Mapping[tuple[int, str], str],
    first_tested: int,
    min_points: float,
) -> list[Row]:
    """Each group's lean on the fitted and tested seasons, its multiple and its test."""
    fitted: dict[str, list[GradedPlayer]] = defaultdict(list)
    tested: dict[str, list[GradedPlayer]] = defaultdict(list)
    for player in players:
        group = group_of(player, teams)
        if group is None or player.projected < min_points:
            continue
        (tested if player.season >= first_tested else fitted)[group].append(player)
    found = []
    for group in GROUPS:
        multiple = fit_multiple(fitted[group]) if group in ADJUSTED else None
        test = test_multiple(tested[group], multiple) if multiple is not None else None
        found.append(Row(group, lean(fitted[group]), lean(tested[group]), multiple, test))
    return found


def _lean_text(name: str, found: Lean | None) -> str:
    if found is None:
        return f"{name} none"
    margin = "" if found.margin is None else f" ± {found.margin:.2f}"
    return (
        f"{name} {found.players:,} players, miss {found.miss:+.2f}{margin}, "
        f"scored {found.ratio:.3f} of the points projected"
    )


def report(title: str, found: Sequence[Row], first_tested: int) -> list[str]:
    """The lines printed for one source under one scoring."""
    lines = [title]
    for row in found:
        lines.append(f"  {row.group}:")
        lines.append(f"    {_lean_text('fitted:', row.fitted)}")
        lines.append(f"    {_lean_text('tested:', row.tested)}")
        if row.multiple is None:
            continue
        if row.test is None:
            lines.append(f"    multiple {row.multiple:.2f}, no tested players")
            continue
        margin = "no margin" if row.test.margin is None else f"± {row.test.margin:.3f}"
        verdict = (
            "better on the tested seasons"
            if row.test.better
            else "not better by more than the margin"
        )
        lines.append(
            f"    multiple {row.multiple:.2f}: squared miss {row.test.change:+.3f} {margin} "
            f"over {row.test.units:,} team games from {first_tested}, {verdict}"
        )
    return lines


def measure(  # noqa: PLR0913 - each is a choice on the command line
    dataset: Dataset,
    seasons: Sequence[int],
    source: str,
    ppr: float,
    *,
    first_tested: int = FIRST_TESTED,
    min_points: float = MIN_POINTS,
) -> list[str]:
    """Replay each season's week 1 with one source under standard scoring and report."""
    scoring, factory = standard_scoring(ppr), source_factory(source)
    players = [
        player
        for season in seasons
        for week in replay(week_one_only(dataset, season), [season], scoring, source=factory)
        for player in week.players
    ]
    title = (
        f"{source}, {ppr:g} points a reception, week 1 of {seasons[0]} to {seasons[-1]}, "
        f"fitted before {first_tested} and tested from it:"
    )
    return report(title, rows(players, last_teams(dataset), first_tested, min_points), first_tested)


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
        "--first-tested", type=int, default=FIRST_TESTED, help="the first season tested"
    )
    parser.add_argument(
        "--sources", default=",".join(SOURCES), help="the sources, separated by commas"
    )
    parser.add_argument(
        "--ppr", type=_numbers, default=list(PPRS), help="points a reception, separated by commas"
    )
    parser.add_argument("--min-points", type=float, default=MIN_POINTS, help="smallest projection")
    parser.add_argument("--cache-dir", type=Path, help="where nflverse's files are kept")
    args = parser.parse_args(argv)
    if not args.first < args.first_tested <= args.last:
        parser.error("--first-tested must be after --first and no later than --last")
    sources = [name.strip() for name in args.sources.split(",") if name.strip()]
    if unknown := [name for name in sources if name not in SOURCES]:
        parser.error(f"unknown source {', '.join(unknown)}: use {' or '.join(SOURCES)}")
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
                first_tested=args.first_tested,
                min_points=args.min_points,
            )
            print("\n".join(lines), end="\n\n")
    print("Player statistics and schedules: nflverse (CC BY 4.0).")


if __name__ == "__main__":
    main()
