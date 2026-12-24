# ruff: noqa: T201 - a script whose output is what it prints
"""Measure the shapes `src/sportstools/projections/lines.py` reads betting lines with (#75).

In week 1 a player the projections have no game of, such as a rookie, is projected from the
betting lines on his game, and `lines.py` turns each line into an expected figure with the
constants this measures. Past player lines are sold only on paid plans, so none of them is
checked here against a book's line: what is measured is how a player's games spread around
his own season, on nflverse's regular seasons.

    uv run python scripts/week_one_lines.py
    uv run python scripts/week_one_lines.py --first 2013 --last 2026 --kickers-from 2023

A player's role in a game is set before it: his rank at his position on his team, by share
of the offensive snaps, in his team's game before that season. Only games he took a snap
in count, as a prop on a player who does not play is void.

- Yards: for each role, the quantiles of a game's yards over the median of the player's
  season, in the seasons of 8 games or more he had in it, and the mean less the median in
  each half of a season of 12 or more, split by alternate games.
- Catches: a Poisson read of the line just above and the one just below each player-season's
  median, against his actual mean.
- Touchdowns: a Poisson read from the chance of 1 or more and of 2 or more, in groups of
  games by the player's mean in his other games that season, against the group's mean, and
  for passing touchdowns from the chance of 3 or more too.
- A receiver's rushing: the mean less the median in the halves of a season whose median
  rushing game is above 0, the receivers a book would price on rushing.
- Kickers: the share of games on each whole number of plain kicking points (3 for a field
  goal, 1 for an extra point), the offset a kicking line read at its price needs, by line,
  and kickers' points under Sleeper's default scoring over plain kicking points.

It reads nflverse's statistics, snap counts and schedules (CC BY 4.0) through the tool's own
loader, into the tool's cache directory, reads no fantasy league and prints only totals,
never a player.
"""

import argparse
import math
import statistics
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from itertools import pairwise
from pathlib import Path

from sportstools.backtest.command import SEASON_START_MONTH, standard_scoring
from sportstools.config import load_settings
from sportstools.projections.lines import (
    KICK_CENTRE,
    KICK_DENSITY,
    KICK_OFFSET,
    KICK_OFFSET_SLOPE,
    PASSING_TDS_MANY,
    PASSING_TDS_ONE,
    PASSING_TDS_SEVERAL,
    QUANTILES,
    YARD_OFFSETS,
    YARD_SHAPES,
    poisson_mean,
)
from sportstools.projections.models import Dataset, GameLog
from sportstools.projections.nflverse import load_dataset
from sportstools.sleeper.cache import FileCache
from sportstools.sleeper.models import ScoringSettings

FIRST = 2013
# The kickers' seasons the offset is fitted on: the share of long field goals has risen.
KICKERS_FROM = 2023
SKILL = frozenset({"QB", "RB", "WR", "TE"})

# The fewest games in a role a player-season needs for the quantiles and the Poisson reads,
# and for the halves of the mean less the median.
SEASON_GAMES = 8
HALVES_GAMES = 12
# The fewest other games in a role a game needs for its group in the touchdown reads.
OTHER_GAMES = 6
# The kicking lines the offset is fitted at, and the share of a kicker-season's games over
# a line that counts as near even, as a book would price it.
KICK_LINES = (4.5, 5.5, 6.5, 7.5, 8.5, 9.5, 10.5)
NEAR_EVEN = (0.40, 0.60)
KICK_POINTS = (5, 6, 7, 8, 9)


@dataclass(frozen=True)
class Role:
    """The players a shape is measured on: a position, and their ranks in the game before."""

    name: str
    position: str
    ranks: frozenset[int]


QB1 = Role("QB1", "QB", frozenset({1}))
RB1 = Role("RB1", "RB", frozenset({1}))
RB2 = Role("RB2", "RB", frozenset({2}))
RB3 = Role("RB3", "RB", frozenset({3}))
WR1_3 = Role("WR1-3", "WR", frozenset({1, 2, 3}))
WR4_5 = Role("WR4-5", "WR", frozenset({4, 5}))
TE1 = Role("TE1", "TE", frozenset({1}))
TE2 = Role("TE2", "TE", frozenset({2}))

# Each yards shape `lines.py` holds, with the role it is measured on and its name here.
YARDS = (
    ("passing yards", "pass_yd", QB1),
    ("rushing yards", "rush_yd", QB1),
    ("rushing yards", "rush_yd", RB1),
    ("receiving yards", "rec_yd", WR1_3),
    ("receiving yards", "rec_yd", TE1),
    ("receiving yards", "rec_yd", RB1),
)
CATCHES = (WR1_3, TE1, RB1)
TOUCHDOWN_ROLES = (QB1, RB1, RB2, RB3, WR1_3, WR4_5, TE1, TE2)
# The groups of games by the player's mean in his other games, by their upper edges.
TOUCHDOWN_EDGES = (0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.8, 1.0)
PASSING_EDGES = (1.0, 1.25, 1.5, 1.75, 2.0, 2.5)
# The quarterbacks a line of 2.5 passing touchdowns is for, Claude's choice: those whose
# other games averaged this many or more.
HIGH_PASSING = 1.75


@dataclass(frozen=True)
class RoleGame:
    """One game of a player's, with his role set before it."""

    player_id: str
    season: int
    week: int
    position: str
    # His rank at his position on his team by share of the snaps in the team's game before.
    rank: int
    stats: Mapping[str, float]


@dataclass(frozen=True)
class KickerGame:
    player_id: str
    season: int
    week: int
    stats: Mapping[str, float]

    @property
    def plain(self) -> float:
        """Plain kicking points: 3 for each field goal and 1 for each extra point."""
        return 3.0 * self.stats.get("fgm", 0.0) + self.stats.get("xpm", 0.0)


# A player's game, by season, week, team and his Sleeper id.
GameKey = tuple[int, int, str, str]


def _played(dataset: Dataset, first: int, last: int) -> list[tuple[str, str, GameLog]]:
    """Each game from `first` to `last` a quarterback, back, receiver or tight end took a
    snap in, with his Sleeper id and position."""
    return [
        (player_id, dataset.positions[player_id], log)
        for player_id, logs in dataset.logs.items()
        if dataset.positions[player_id] in SKILL
        for log in logs
        if first <= log.season <= last and log.snap_share
    ]


def _ranks(played: Iterable[tuple[str, str, GameLog]]) -> dict[GameKey, int]:
    """Each player's rank at his position on his team in each game, by share of the snaps."""
    shares: dict[tuple[int, int, str, str], list[tuple[float, str]]] = defaultdict(list)
    for player_id, position, log in played:
        shares[(log.season, log.week, log.team, position)].append(
            (log.snap_share or 0.0, player_id)
        )
    return {
        (season, week, team, player_id): rank
        for (season, week, team, _), found in shares.items()
        for rank, (_, player_id) in enumerate(sorted(found, key=lambda one: (-one[0], one[1])), 1)
    }


def _weeks_before(played: Iterable[tuple[str, str, GameLog]]) -> dict[tuple[int, str, int], int]:
    """The week of each team's game before each of its games that season."""
    weeks: dict[tuple[int, str], set[int]] = defaultdict(set)
    for _, _, log in played:
        weeks[(log.season, log.team)].add(log.week)
    return {
        (season, team, week): earlier
        for (season, team), found in weeks.items()
        for earlier, week in pairwise(sorted(found))
    }


def role_games(dataset: Dataset, first: int, last: int) -> list[RoleGame]:
    """Every game a quarterback, back, receiver or tight end took a snap in, from `first` to
    `last`, with his rank in his team's game before that season. A game with no game of his
    team's before it, or none of his in it, has no role and is left out."""
    played = _played(dataset, first, last)
    ranks = _ranks(played)
    before = _weeks_before(played)
    games = []
    for player_id, position, log in played:
        earlier = before.get((log.season, log.team, log.week))
        rank = ranks.get((log.season, earlier, log.team, player_id)) if earlier else None
        if rank is not None:
            games.append(RoleGame(player_id, log.season, log.week, position, rank, log.stats))
    return games


def seasons_of(games: Iterable[RoleGame], role: Role, stats: Sequence[str]) -> list[list[float]]:
    """Each player-season's games in the role, in order, as the sum of `stats`."""
    found: dict[tuple[str, int], list[tuple[int, float]]] = defaultdict(list)
    for game in games:
        if game.position == role.position and game.rank in role.ranks:
            value = sum(game.stats.get(stat, 0.0) for stat in stats)
            found[(game.player_id, game.season)].append((game.week, value))
    return [[value for _, value in sorted(weeks)] for weeks in found.values()]


def quantile(ordered: Sequence[float], share: float) -> float:
    """The quantile of sorted values, between the two nearest in a straight line."""
    where = (len(ordered) - 1) * share
    low = math.floor(where)
    high = min(low + 1, len(ordered) - 1)
    return ordered[low] + (ordered[high] - ordered[low]) * (where - low)


@dataclass(frozen=True)
class Shape:
    seasons: int
    games: int
    quantiles: tuple[float, ...]


def yard_shape(seasons: Iterable[Sequence[float]]) -> Shape:
    """The quantiles of a game over the median of its player-season, at `QUANTILES`."""
    ratios: list[float] = []
    counted = 0
    for values in seasons:
        if len(values) < SEASON_GAMES:
            continue
        middle = statistics.median(values)
        if middle > 0:
            counted += 1
            ratios.extend(value / middle for value in values)
    ordered = sorted(ratios)
    found = tuple(quantile(ordered, share) for share in QUANTILES) if ordered else ()
    return Shape(counted, len(ratios), found)


def yard_offset(seasons: Iterable[Sequence[float]]) -> tuple[int, float]:
    """The halves counted and the mean less the median over them, in yards: each season of
    `HALVES_GAMES` or more split into alternate games, each half with a median above 0."""
    halves = 0
    gap = 0.0
    for values in seasons:
        if len(values) < HALVES_GAMES:
            continue
        for half in (values[0::2], values[1::2]):
            middle = statistics.median(half)
            if middle > 0:
                halves += 1
                gap += statistics.mean(half) - middle
    return halves, gap / halves if halves else 0.0


def catches_read(seasons: Iterable[Sequence[float]]) -> tuple[int, float]:
    """The player-seasons read and how a Poisson read of a half-point line just above, and
    one just below, each player-season's median catches recovers his mean: the sum of the
    means read over the sum of the actual ones."""
    read = actual = 0.0
    counted = 0
    for values in seasons:
        if len(values) < SEASON_GAMES:
            continue
        counted += 1
        mean = statistics.mean(values)
        base = math.floor(statistics.median(values))
        for count in (base + 1, base):
            if count < 1:
                continue
            chance = sum(value >= count for value in values) / len(values)
            if 0 < chance < 1:
                read += poisson_mean(count, chance)
                actual += mean
    return counted, read / actual if actual else math.nan


def _group(value: float, edges: Sequence[float]) -> int:
    return next((index for index, edge in enumerate(edges) if value < edge), len(edges))


@dataclass(frozen=True)
class TouchdownRead:
    games: int
    # A Poisson mean read from each group's chance of 1 or more, and of 2 or more, over the
    # groups' actual means, weighted by their games.
    from_one: float
    from_two: float
    # From the chance of 3 or more, over every group, and over the groups whose other games
    # averaged `high` or more.
    from_three: float
    from_three_high: float


def _poisson_ratio(groups: Iterable[Sequence[float]], count: int) -> float:
    """A Poisson read from each group's chance of `count` or more, over the groups' actual
    means, weighted by their games. A group that always or never gets there is left out."""
    read = actual = 0.0
    for values in groups:
        chance = sum(value >= count for value in values) / len(values)
        if 0 < chance < 1:
            read += len(values) * poisson_mean(count, chance)
            actual += len(values) * statistics.mean(values)
    return read / actual if actual else math.nan


def touchdown_read(
    seasons: Iterable[Sequence[float]], edges: Sequence[float], high: float = math.inf
) -> TouchdownRead:
    """How a Poisson read of the chance of scoring recovers the mean, in groups of games by
    the player's mean in his other games that season. `high` is one of `edges`, or above
    them all."""
    groups: dict[int, list[float]] = defaultdict(list)
    for values in seasons:
        if len(values) <= OTHER_GAMES:
            continue
        total = sum(values)
        for value in values:
            groups[_group((total - value) / (len(values) - 1), edges)].append(value)
    games = sum(len(values) for values in groups.values())
    one = [0.0, 0.0]
    for values in groups.values():
        count = len(values)
        at_least_one = sum(value >= 1 for value in values) / count
        if at_least_one < 1:
            one[0] += count * -math.log(1.0 - at_least_one)
            one[1] += count * statistics.mean(values)
    # The groups at or above `high`: each group's index is the number of edges below it.
    above = [values for index, values in groups.items() if index and edges[index - 1] >= high]
    return TouchdownRead(
        games,
        one[0] / one[1] if one[1] else math.nan,
        _poisson_ratio(groups.values(), 2),
        _poisson_ratio(groups.values(), 3),
        _poisson_ratio(above, 3),
    )


def kicker_games(dataset: Dataset, first: int, last: int) -> list[KickerGame]:
    """The games of each team's place kicker: a kicker who tried a field goal or an extra
    point, or the team's only kicker that week. A kickoff specialist beside him is left out."""
    by_team: dict[tuple[int, int, str], list[KickerGame]] = defaultdict(list)
    for player_id, logs in dataset.logs.items():
        if dataset.positions[player_id] != "K":
            continue
        for log in logs:
            if first <= log.season <= last:
                game = KickerGame(player_id, log.season, log.week, log.stats)
                by_team[(log.season, log.week, log.team)].append(game)
    return [
        game
        for found in by_team.values()
        for game in found
        if len(found) == 1 or game.stats.get("fga", 0.0) + game.stats.get("xpa", 0.0) > 0
    ]


def kicking_shares(games: Sequence[KickerGame]) -> dict[int, float]:
    """The share of kickers' games on each of `KICK_POINTS` plain kicking points."""
    return {
        points: sum(game.plain == points for game in games) / len(games) if games else 0.0
        for points in KICK_POINTS
    }


@dataclass(frozen=True)
class KickingFit:
    rows: int
    # The offset at a line of `KICK_CENTRE`, and its change for each point above it.
    level: float
    slope: float
    # At each line: the kicker-seasons near even there, their mean offset, and what the
    # straight line leaves of it.
    lines: tuple[tuple[float, int, float, float], ...]


def kicking_offsets(games: Iterable[KickerGame], density: float = KICK_DENSITY) -> KickingFit:
    """The offset a kicking line read at its price needs, as a straight line in the line.

    Each kicker-season of `SEASON_GAMES` or more is read at each of `KICK_LINES` where a
    book would price it near even: the share of his games over it is within `NEAR_EVEN`.
    The offset is his mean less the line moved by that chance at `density`.
    """
    seasons: dict[tuple[str, int], list[float]] = defaultdict(list)
    for game in games:
        seasons[(game.player_id, game.season)].append(game.plain)
    rows = []
    for values in seasons.values():
        if len(values) < SEASON_GAMES:
            continue
        mean = statistics.mean(values)
        for line in KICK_LINES:
            over = sum(value > line for value in values) / len(values)
            if NEAR_EVEN[0] <= over <= NEAR_EVEN[1]:
                rows.append((line, mean - line - (over - 0.5) / density))
    if len(rows) <= 1:
        return KickingFit(len(rows), math.nan, math.nan, ())
    centre = statistics.mean(line for line, _ in rows)
    average = statistics.mean(offset for _, offset in rows)
    spread = sum((line - centre) ** 2 for line, _ in rows)
    slope = (
        sum((line - centre) * (offset - average) for line, offset in rows) / spread
        if spread
        else 0.0
    )
    level = average + slope * (KICK_CENTRE - centre)
    by_line = []
    for line in KICK_LINES:
        offsets = [offset for at, offset in rows if at == line]
        if offsets:
            mean = statistics.mean(offsets)
            left = mean - (level + slope * (line - KICK_CENTRE))
            by_line.append((line, len(offsets), mean, left))
    return KickingFit(len(rows), level, slope, tuple(by_line))


def kicking_ratios(games: Iterable[KickerGame], scoring: ScoringSettings) -> dict[int, float]:
    """Kickers' points under `scoring` over their plain kicking points, by season."""
    totals: dict[int, list[float]] = defaultdict(lambda: [0.0, 0.0])
    for game in games:
        totals[game.season][0] += scoring.points(game.stats)
        totals[game.season][1] += game.plain
    return {season: scored / plain for season, (scored, plain) in sorted(totals.items()) if plain}


def _figures(values: Iterable[float]) -> str:
    return " / ".join(f"{value:.2f}" for value in values)


def report_yards(games: Sequence[RoleGame]) -> None:
    print(
        f"\nYards: a game over the median of the player's season at the {_figures(QUANTILES)} "
        f"quantiles, in seasons of {SEASON_GAMES} or more games in the role, and the mean less "
        f"the median in halves of seasons of {HALVES_GAMES} or more."
    )
    for name, stat, role in YARDS:
        seasons = seasons_of(games, role, (stat,))
        shape = yard_shape(seasons)
        halves, gap = yard_offset(seasons)
        held = YARD_SHAPES.get((stat, role.position), ())
        print(
            f"  {name}, {role.name}: {shape.seasons} player-seasons, {shape.games} games; "
            f"shape {_figures(shape.quantiles)}; mean less median {gap:+.1f} "
            f"({halves} halves). lines.py holds {_figures(held)} and "
            f"{YARD_OFFSETS.get((stat, role.position), 0.0):+.1f}."
        )
    for role in (WR1_3, TE1):
        halves, gap = yard_offset(seasons_of(games, role, ("rush_yd",)))
        print(
            f"  rushing yards, {role.name}: mean less median {gap:+.1f} in the {halves} halves "
            "with a median above 0. lines.py holds "
            f"{YARD_OFFSETS.get(('rush_yd', role.position), 0.0):+.1f}."
        )


def report_counts(games: Sequence[RoleGame]) -> None:
    print(
        "\nCatches: a Poisson read of a half-point line just above and just below the median "
        "of each player-season, over his mean:"
    )
    for role in CATCHES:
        counted, ratio = catches_read(seasons_of(games, role, ("rec",)))
        print(f"  {role.name}: {ratio:.3f} ({counted} player-seasons)")
    passing = touchdown_read(seasons_of(games, QB1, ("pass_td",)), PASSING_EDGES, HIGH_PASSING)
    print(
        f"\nPassing touchdowns, QB1, {passing.games} games: a Poisson read from the chance of 1 "
        f"or more gives {passing.from_one:.3f} of the mean, from the chance of 2 or more "
        f"{passing.from_two:.3f}, and from the chance of 3 or more {passing.from_three:.3f}, "
        f"or {passing.from_three_high:.3f} in the games of quarterbacks whose other games "
        f"averaged {HIGH_PASSING} or more. lines.py divides by {PASSING_TDS_ONE:.2f}, "
        f"{PASSING_TDS_SEVERAL:.2f} and {PASSING_TDS_MANY:.2f}."
    )
    print(
        "\nRushing and receiving touchdowns: a Poisson read from the chance of 1 or more, over "
        "the mean:"
    )
    for role in TOUCHDOWN_ROLES:
        found = touchdown_read(seasons_of(games, role, ("rush_td", "rec_td")), TOUCHDOWN_EDGES)
        print(f"  {role.name}: {found.from_one:.3f} ({found.games} games)")
    returned = sum(game.stats.get("st_td", 0.0) for game in games)
    scored = returned + sum(
        game.stats.get("rush_td", 0.0) + game.stats.get("rec_td", 0.0) for game in games
    )
    print(f"  Return touchdowns, which are not projected: {returned:.0f} of {scored:.0f}.")


def report_kickers(
    dataset: Dataset, first: int, last: int, kickers_from: int, scoring: ScoringSettings
) -> None:
    games = kicker_games(dataset, kickers_from, last)
    print(f"\nKickers, {kickers_from} to {last}: {len(games)} games of a team's place kicker.")
    shares = kicking_shares(games)
    listed = ", ".join(f"{points}: {share:.3f}" for points, share in shares.items())
    print(
        f"  Share of games on each plain kicking points: {listed}. "
        f"lines.py uses {KICK_DENSITY:.2f}."
    )
    for label, found in (
        (f"{kickers_from} to {last}", kicking_offsets(games)),
        (f"{first} to {last}", kicking_offsets(kicker_games(dataset, first, last))),
    ):
        lines = "; ".join(
            f"{line}: n {count}, {mean:+.2f}, left {left:+.2f}"
            for line, count, mean, left in found.lines
        )
        print(
            f"  Offset on {label}: {found.level:+.2f} {found.slope:+.2f} x (line - {KICK_CENTRE}), "
            f"from {found.rows} kicker-seasons at a line; by line, the mean offset and what the "
            f"straight line leaves: {lines}."
        )
    print(f"  lines.py holds {KICK_OFFSET:+.2f} {KICK_OFFSET_SLOPE:+.2f} x (line - {KICK_CENTRE}).")
    ratios = kicking_ratios(kicker_games(dataset, first, last), scoring)
    listed = ", ".join(f"{season} {ratio:.3f}" for season, ratio in ratios.items())
    print(
        "  Points under Sleeper's default kicker scoring over plain kicking points, by season: "
        f"{listed}."
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--first", type=int, default=FIRST, help="the first season measured")
    parser.add_argument("--last", type=int, help="the last season measured (default: this one)")
    parser.add_argument(
        "--kickers-from", type=int, default=KICKERS_FROM, help="the first season of the offset"
    )
    parser.add_argument("--cache-dir", type=Path, help="the tool's cache directory")
    args = parser.parse_args()
    today = datetime.now(UTC).date()
    last = args.last or (today.year if today.month >= SEASON_START_MONTH else today.year - 1)
    if args.first > last or not args.first <= args.kickers_from <= last:
        parser.error("--first must not be after --kickers-from, nor that after --last")
    cache_dir = args.cache_dir or load_settings().cache_dir
    seasons = list(range(args.first, last + 1))
    dataset = load_dataset(seasons, cache_dir / "nflverse", FileCache(cache_dir))
    games = role_games(dataset, args.first, last)
    print(
        f"nflverse's regular seasons {args.first} to {last}: {len(games)} games of a "
        "quarterback, back, receiver or tight end with a role set in his team's game before."
    )
    report_yards(games)
    report_counts(games)
    report_kickers(dataset, args.first, last, args.kickers_from, standard_scoring(0.5))


if __name__ == "__main__":
    main()
