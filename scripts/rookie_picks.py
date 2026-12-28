# ruff: noqa: T201 - a script whose output is what it prints
"""Measure what a rookie draft pick is worth, from past NFL rookie classes (issue #1).

It fits the rows that `src/sportstools/values/rookies.py` holds, which says what each row
means, and prints them. First it checks them on classes the fit did not see: it fits on
the seasons before --split alone, puts each later class in order as it stood on draft day,
and sets what each pick was said to be worth against what the player taken there did add in
his first five seasons. It does the same with the players a pick could be traded for, valued
with the later-value code `sportstools values` uses as the season before the draft ended, and
with every trade of a pick for one of them. Then it fits on every season, and prints each
pick's worth with a 90% range from drawing the classes and seasons again.

    uv run python scripts/rookie_picks.py
    uv run python scripts/rookie_picks.py --split 2016 --resamples 100

It reads nflverse's public player statistics and player table (CC BY 4.0), which
`sportstools age-curves` downloads too, into the tool's cache directory. It reads no
fantasy league, and prints only totals, never a player.

The classes are the quarterbacks, running backs, receivers and tight ends in the player
table with a draft year and a pick, whether or not they ever played: one with no statistics
added nothing. A supplemental pick of 2002 to 2007, which the table gives pick 1 of the
round it was taken in, is left out, as players not drafted are; `rookie_classes` says how
the table lists the others. What a player adds in a season is his points a team game over
the replacement player's points a game, for every game, or nothing, as in `backtest_stash.py`.
The replacement player is the one ranked just past the starters at his position that season
by points a game, among those with at least 6 games. A class that has not finished its
careers counts for the share of a career's worth that rookies at the position have added by
then.

To put a pick on the scale of a player's later value, every player near the starters is
valued as each season ends with the later-value code `sportstools values` uses, from his
points a game that season blended with the season before, worth four games. The players
are put in groups by that value, and each group has what its players went on to add. Each
league has groups of its own. One with fewer than 40 player-seasons, or whose players added
no more than the group's below, is joined to that one.
"""

import argparse
import bisect
import math
import random
from collections import defaultdict
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from itertools import zip_longest
from pathlib import Path

from sportstools.config import load_settings
from sportstools.projections.nflverse import STAT_FRAME_COLUMNS, Row
from sportstools.values.ages import (
    MIN_GAMES,
    MIN_PLAYERS,
    AgeCurve,
    SeasonLine,
    birth_dates,
    curves,
    fit,
    season_games,
    season_lines,
)
from sportstools.values.fit import FIRST_SEASON, last_finished_season
from sportstools.values.rookies import (
    NFL_PICKS,
    PROSPECTS,
    PickWorth,
    RookieFit,
    RookiePosition,
    pick_worths,
)
from sportstools.values.worth import Later, Replacement, later_value
from sportstools.waivers.targets import STASH_MARGIN

# Where nflverse's player table says a player was drafted: the year, the round and the pick.
DRAFT_COLUMNS = ("draft_year", "draft_round", "draft_pick")
# The numbers of starters at each position the rows are fitted for.
GRID = {
    "QB": (8, 12, 16, 24, 32),
    "RB": (16, 24, 32, 40, 48),
    "WR": (16, 24, 32, 40, 48, 60),
    "TE": (8, 12, 16, 24),
}
# The leagues shown and checked, by how many players at each position they start. Flex slots
# go to the best running backs, receivers and tight ends left, as the values fill them.
LEAGUES = {
    "8 teams, two QB slots": {"QB": 16, "RB": 24, "WR": 24, "TE": 8},
    "12 teams, one QB slot": {"QB": 12, "RB": 30, "WR": 42, "TE": 12},
    "12 teams, SUPER_FLEX": {"QB": 24, "RB": 30, "WR": 42, "TE": 12},
}
PICKS_SHOWN = (1, 2, 3, 4, 5, 6, 8, 10, 12, 16, 20, 24, 32)
# The picks checked, and the groups their worth is averaged over.
PICK_GROUPS = ((1, 2), (3, 4), (5, 8), (9, 16), (17, 32))
# The seasons counted in the check, so that the classes checked have played them all.
CHECK_AHEAD = 5
# The fewest seasons before the first draft held out, so the fit has age curves and classes.
FEWEST_SEASONS = 8
# Last season's rate counts as this many games of this season's, as in backtest_stash.py.
PRIOR_GAMES = 4.0
# The groups of later values the scale is measured over: up to each of these, then above the
# last.
SCALE_EDGES = (10.0, 25.0, 50.0, 100.0, 200.0)
# The groups of trades, by how far the pick is ahead of the player in later value: within the
# stash margin, then up to twice it.
CLOSE = STASH_MARGIN
EDGES = (-2 * CLOSE, -CLOSE, CLOSE, 2 * CLOSE)
WITHIN = f"within {CLOSE:.0f}"
EDGE_NAMES = (
    f"player by {2 * CLOSE:.0f} or more",
    f"player by {CLOSE:.0f} to {2 * CLOSE:.0f}",
    WITHIN,
    f"pick by {CLOSE:.0f} to {2 * CLOSE:.0f}",
    f"pick by {2 * CLOSE:.0f} or more",
)
# The picks the close trades are split by, because early and late ones can lean opposite ways.
TRADED_PICKS = ((1, 4), (5, 12), (13, 32))
# A pair with less later value than this on both sides says nothing about the scale.
LEAST_WORTH = 10.0

# Later values, each with what the players given it went on to add, both rising.
Scale = tuple[tuple[float, float], ...]
# Each rookie's NFL pick and what he added in each season so far, by his position and how many
# start at it, then by the year of his class.
Careers = Mapping[tuple[str, int], Mapping[int, Sequence[tuple[int, Sequence[float]]]]]


@dataclass(frozen=True)
class Rookie:
    player_id: str
    position: str
    nfl_pick: int


@dataclass(frozen=True)
class RookieClass:
    """The prospects of one NFL draft."""

    year: int
    rookies: tuple[Rookie, ...]


@dataclass(frozen=True)
class Span:
    """The seasons a fit may read, and how many of a career it counts."""

    # The last season whose results are known.
    last: int
    # The seasons counted, from a rookie's first or after the one a player is valued in.
    # None: every season.
    ahead: int | None = None

    def seasons(self, first: int) -> range:
        """The seasons counted from `first` on that are known."""
        end = self.last if self.ahead is None else min(self.last, first + self.ahead - 1)
        return range(first, end + 1)


class History:
    """Every player's regular seasons, and what he added in each over a replacement player."""

    def __init__(self, lines: Sequence[SeasonLine]) -> None:
        self.lines = lines
        self.by_season: defaultdict[tuple[int, str], list[SeasonLine]] = defaultdict(list)
        self._by_player = {(line.player_id, line.season): line for line in lines}
        self._ranked: dict[tuple[int, str], list[float]] = {}
        for line in lines:
            self.by_season[(line.season, line.position)].append(line)
        for key, found in self.by_season.items():
            rates = [line.rate for line in found if line.games >= MIN_GAMES]
            self._ranked[key] = sorted(rates, reverse=True)

    def replacement(self, season: int, position: str, starters: int) -> float:
        """The replacement player's points a game, or 0 when everyone starts."""
        ranked = self._ranked.get((season, position), [])
        return ranked[starters] if starters < len(ranked) else 0.0

    def added(self, player_id: str, season: int, position: str, starters: int) -> float:
        line = self._by_player.get((player_id, season))
        if line is None:
            return 0.0
        needed = self.replacement(season, position, starters) * season_games(season)
        return max(line.points - needed, 0.0)

    def rate(self, line: SeasonLine) -> float:
        """His points a game as the season ends, blended with the season before."""
        before = self._by_player.get((line.player_id, line.season - 1))
        prior = (PRIOR_GAMES * before.rate, PRIOR_GAMES) if before else (0.0, 0.0)
        return (line.points + prior[0]) / (line.games + prior[1])


def rookie_classes(player_rows: Iterable[Row], first: int, last: int) -> list[RookieClass]:
    """The prospects drafted from `first` to `last`, by draft.

    nflverse numbers the picks through the whole draft. A supplemental draft pick has no such
    number: nflverse gives the six of 2002 to 2007 pick 1 of the round they were taken in, and
    the others it lists, from 1999 to 2019, no draft year, as if not drafted. One of the six is
    a running back. A pick numbered no later than one of an earlier round of the same draft
    cannot be its number through the draft, so the player is left out, as the players not
    drafted are.
    """
    rows = list(player_rows)
    # The latest pick numbered in each round of each draft.
    latest: defaultdict[int, dict[int, int]] = defaultdict(dict)
    for row in rows:
        year, number, nfl_pick = (row.get(column) for column in DRAFT_COLUMNS)
        if isinstance(year, int) and isinstance(number, int) and isinstance(nfl_pick, int):
            latest[year][number] = max(latest[year].get(number, 0), nfl_pick)
    found: dict[int, list[Rookie]] = {year: [] for year in range(first, last + 1)}
    for row in rows:
        player_id, position = row.get("gsis_id"), str(row.get("position"))
        year, number, nfl_pick = (row.get(column) for column in DRAFT_COLUMNS)
        if not (
            isinstance(player_id, str)
            and position in PROSPECTS
            and isinstance(year, int)
            and isinstance(nfl_pick, int)
            and year in found
        ):
            continue
        if isinstance(number, int) and any(
            nfl_pick <= pick for earlier, pick in latest[year].items() if earlier < number
        ):
            continue
        found[year].append(Rookie(player_id, position, nfl_pick))
    return [RookieClass(year, tuple(rookies)) for year, rookies in found.items()]


def load(first: int, last: int, cache_dir: Path) -> tuple[History, list[RookieClass]]:
    """Every player's regular seasons and every rookie class, from nflverse."""
    import nflreadpy  # noqa: PLC0415 - slow to load
    from nflreadpy.config import update_config  # noqa: PLC0415

    update_config(cache_mode="filesystem", cache_dir=cache_dir)
    columns = ("gsis_id", "birth_date", "position", *DRAFT_COLUMNS)
    players = list(nflreadpy.load_players().select(columns).iter_rows(named=True))
    stats = nflreadpy.load_player_stats(list(range(first, last + 1))).select(STAT_FRAME_COLUMNS)
    lines = season_lines(stats.iter_rows(named=True), birth_dates(players))
    return History(lines), rookie_classes(players, first, last)


def career_shares(careers: Sequence[Sequence[float]]) -> list[float]:
    """The share of what rookies add that they have added by the end of each season since the
    draft, from what each added in the seasons so far.

    Each season since the draft is averaged over the rookies who have reached it.
    """
    totals: list[float] = []
    for number in range(max(map(len, careers), default=0)):
        reached = [career[number] for career in careers if len(career) > number]
        before = totals[-1] if totals else 0.0
        totals.append(before + sum(reached) / len(reached))
    return [total / totals[-1] for total in totals] if totals and totals[-1] else []


def fit_worth(rookies: Sequence[tuple[int, Sequence[float]]]) -> tuple[float, float]:
    """The scale and fall of worth = scale * exp(-fall * sqrt(NFL pick)), from each rookie's
    NFL pick and what he added in each season so far.

    It takes the curve that makes what the rookies added, in all and weighted by the square
    root of their picks, come out as it did: a Poisson fit, which counts nobody out for
    adding nothing. A rookie whose career is not over is expected to have added the share
    that rookies have by then.
    """
    shares = career_shares([career for _, career in rookies])
    if not shares:
        return 0.0, 0.0
    points = [
        (math.sqrt(nfl_pick), shares[len(career) - 1], sum(career))
        for nfl_pick, career in rookies
        if career
    ]
    level = math.log(sum(added for *_, added in points) / sum(share for _, share, _ in points))
    slope = 0.0
    for _ in range(100):
        expected = [share * math.exp(level + slope * root) for root, share, _ in points]
        short = [added - mean for (*_, added), mean in zip(points, expected, strict=True)]
        roots = [root for root, *_ in points]
        gap = sum(short)
        tilt = sum(root * miss for root, miss in zip(roots, short, strict=True))
        total = sum(expected)
        first = sum(root * mean for root, mean in zip(roots, expected, strict=True))
        second = sum(root * root * mean for root, mean in zip(roots, expected, strict=True))
        spread = total * second - first * first
        if spread <= 0:
            break  # every rookie went with the same pick
        steps = (second * gap - first * tilt) / spread, (total * tilt - first * gap) / spread
        level += max(-1.0, min(1.0, steps[0]))
        slope += max(-0.2, min(0.2, steps[1]))
        if max(map(abs, steps)) < 1e-9:  # noqa: PLR2004 - as good as still
            break
    return math.exp(level), -slope


@dataclass(frozen=True)
class Valued:
    """A player valued as a season ended, and what he went on to add."""

    season: int
    position: str
    later: float
    # What he added in each season after it that is counted.
    added: tuple[float, ...]


def value_players(
    history: History,
    seasons: Iterable[int],
    starters: Mapping[str, int],
    found: Mapping[str, AgeCurve],
    span: Span,
) -> list[Valued]:
    """The players near the starters of a league as each season ended, with the later value
    the code `sportstools values` uses gives them from `History.rate`."""
    valued = []
    for season in seasons:
        later = Later(season, {}, found, cap=span.ahead)
        for position, count in starters.items():
            pool = sorted(
                ((history.rate(line), line) for line in history.by_season[(season, position)]),
                key=lambda item: (-item[0], item[1].player_id),
            )
            if position not in found or len(pool) <= count:
                continue
            replacement = pool[count][0]
            for rate, line in pool[: 2 * count]:
                worth = later_value(rate, line.age, found[position], replacement, later)
                added = tuple(
                    history.added(line.player_id, after, position, count)
                    for after in span.seasons(season + 1)
                )
                valued.append(Valued(season, position, worth.points, added))
    return valued


def scale_group(later: float) -> int:
    """Which group of later values `later` falls in, from 0 for the lowest."""
    return bisect.bisect_left(SCALE_EDGES, later)


def went_on_to_add(group: Sequence[Valued]) -> float:
    """What players went on to add on average.

    Each season after the one they were valued in is averaged over the players who have
    reached it, and the averages added up.
    """
    seasons = zip_longest(*(item.added for item in group))
    reached = ([points for points in season if points is not None] for season in seasons)
    return sum(sum(found) / len(found) for found in reached)


def scale_groups(valued: Iterable[Valued]) -> list[tuple[list[Valued], float]]:
    """The players by later value, in groups big enough to go by, each with what its players
    went on to add: more than the group below's."""
    by_value: defaultdict[int, list[Valued]] = defaultdict(list)
    for item in valued:
        by_value[scale_group(item.later)].append(item)
    groups = [group for _, group in sorted(by_value.items())]
    for number in range(len(groups) - 1, 0, -1):
        if len(groups[number]) < MIN_PLAYERS:
            groups[number - 1] += groups.pop(number)
    rising: list[tuple[list[Valued], float]] = []
    for group in groups:
        joined, added = group, went_on_to_add(group)
        while rising and added <= rising[-1][1]:
            joined = rising.pop()[0] + joined
            added = went_on_to_add(joined)
        rising.append((joined, added))
    return rising


def fit_scale(valued: Iterable[Valued]) -> Scale:
    """Later values and what the players given them went on to add, by groups of the first."""
    return tuple(
        (mean([item.later for item in group]), added) for group, added in scale_groups(valued)
    )


def read_scale(scale: Scale, later: float) -> float:
    """What a scale says players given `later` go on to add."""
    values, added = zip(*scale, strict=True)
    above = bisect.bisect_left(values, later)
    if above in (0, len(values)):
        return float(added[min(above, len(values) - 1)])
    share = (later - values[above - 1]) / (values[above] - values[above - 1])
    return float(added[above - 1] + share * (added[above] - added[above - 1]))


def rookie_careers(
    history: History, classes: Sequence[RookieClass], span: Span, grid: Mapping[str, Iterable[int]]
) -> Careers:
    """What each rookie has added in each season so far, for the numbers of starters in
    `grid`."""
    return {
        (position, starters): {
            one.year: [
                (
                    rookie.nfl_pick,
                    [
                        history.added(rookie.player_id, season, position, starters)
                        for season in span.seasons(one.year)
                    ],
                )
                for rookie in one.rookies
                if rookie.position == position
            ]
            for one in classes
        }
        for position in PROSPECTS
        for starters in grid[position]
    }


def fit_rookies(careers: Careers, years: Sequence[int], scales: Mapping[int, Scale]) -> RookieFit:
    """The rows of `rookies.py`, from the classes of `years` and the leagues' scales."""
    worth: defaultdict[str, dict[int, tuple[float, float]]] = defaultdict(dict)
    drafted: dict[str, list[float]] = {}
    for (position, starters), by_year in careers.items():
        found = [rookie for year in years for rookie in by_year[year]]
        worth[position][starters] = fit_worth(found)
        drafted[position] = [
            sum(taken <= nfl_pick for taken, _ in found) / len(years) for nfl_pick in NFL_PICKS
        ]
    return RookieFit(
        {position: RookiePosition(rows, drafted[position]) for position, rows in worth.items()},
        scales,
    )


def replacements(starters: Mapping[str, int]) -> dict[str, Replacement]:
    """A league's replacement players, of which a pick's worth reads only the starters."""
    return {position: Replacement(position, count, 0.0) for position, count in starters.items()}


def in_order(
    one: RookieClass, fitted: RookieFit, starters: Mapping[str, int]
) -> list[tuple[Rookie, int]]:
    """A class from the best prospect down, as known on draft day, each with the starters at
    his position."""

    def expected(rookie: Rookie) -> float:
        found = fitted.positions[rookie.position]
        return found.added(starters[rookie.position], rookie.nfl_pick)

    ordered = sorted(one.rookies, key=lambda rookie: (-expected(rookie), rookie.nfl_pick))
    return [(rookie, starters[rookie.position]) for rookie in ordered]


@dataclass(frozen=True)
class Result:
    """What was said to be added, and what was."""

    year: int
    said: float
    actual: float


@dataclass(frozen=True)
class Trade:
    """A pick against a player, and how many more points the rookie taken with it added."""

    year: int
    pick: int
    worth: PickWorth
    # The player's later value, and what the scale says such players go on to add.
    later: float
    expected: float
    actual: float

    @property
    def ahead(self) -> float:
        """How far the pick is ahead in later value."""
        return self.worth.later - self.later

    @property
    def points_ahead(self) -> float:
        """How many more points the pick was said to add."""
        return self.worth.added - self.expected

    @property
    def off_scale(self) -> float:
        """How far the points the pick was said to add are ahead of the player's later value."""
        return self.worth.added - self.later


def mean(values: Sequence[float]) -> float:
    return sum(values) / len(values)


def drawn_range(results: Iterable[tuple[int, float]], resamples: int) -> str:
    """A 90% range for the average of what followed, each with its year, from drawing whole
    years again."""
    by_year: defaultdict[int, list[float]] = defaultdict(list)
    for year, actual in results:
        by_year[year].append(actual)
    years = sorted(by_year)
    rng = random.Random(0)  # noqa: S311 - resampling, not security
    averages = []
    for _ in range(resamples):
        drawn = [actual for year in rng.choices(years, k=len(years)) for actual in by_year[year]]
        averages.append(mean(drawn))
    return shown_range(averages)


def shown_range(figures: Iterable[float]) -> str:
    """The middle 90% of the figures."""
    ordered = sorted(figures)
    low, high = ordered[int(0.05 * len(ordered))], ordered[int(0.95 * len(ordered))]
    return f"{low:.0f} to {high:.0f}"


@dataclass(frozen=True)
class Checked:
    """How a fit did on classes it did not see, in one league."""

    # Each pick's worth against what the rookie taken there added, by pick.
    picks: Mapping[int, Sequence[Result]]
    # The players as the season before each draft ended, and the scale they are set against.
    players: Sequence[Valued]
    scale: Scale
    trades: Sequence[Trade]


def check_league(
    history: History,
    held_out: Sequence[RookieClass],
    starters: Mapping[str, int],
    fitted: RookieFit,
    found: Mapping[str, AgeCurve],
) -> Checked:
    league = replacements(starters)
    scale = tuple(fitted.scales[sum(starters.values())])
    span = Span(held_out[-1].year + CHECK_AHEAD - 1, CHECK_AHEAD)
    last_pick = PICK_GROUPS[-1][1]
    worth = pick_worths(range(1, last_pick + 1), league, fitted)
    picks: defaultdict[int, list[Result]] = defaultdict(list)
    players = value_players(history, [one.year - 1 for one in held_out], starters, found, span)
    trades: list[Trade] = []
    for one in held_out:
        against = [
            (item.later, read_scale(scale, item.later), sum(item.added))
            for item in players
            if item.season == one.year - 1
        ]
        ordered = in_order(one, fitted, starters)[:last_pick]
        for pick, (rookie, count) in enumerate(ordered, start=1):
            actual = sum(
                history.added(rookie.player_id, season, rookie.position, count)
                for season in span.seasons(one.year)
            )
            picks[pick].append(Result(one.year, worth[pick].added, actual))
            trades.extend(
                Trade(one.year, pick, worth[pick], later, expected, actual - scored)
                for later, expected, scored in against
            )
    return Checked(picks, players, scale, trades)


def report_players(checked: Checked, resamples: int) -> None:
    """How the scale did on the players themselves, by later value and by position."""
    print("  Players, by the later value they were given:")
    print("    Later value         Players  Said to add  Added  Added - said  90% range")
    edges = [f"{edge:.0f}" for edge in SCALE_EDGES]
    names = [*(f"up to {edge}" for edge in edges), f"over {edges[-1]}"]
    rows = [
        (name, [item for item in checked.players if scale_group(item.later) == number])
        for number, name in enumerate(names)
    ]
    rows += [
        (f"{position}, over {LEAST_WORTH:.0f}", kept)
        for position in PROSPECTS
        if (
            kept := [
                item
                for item in checked.players
                if item.position == position and item.later > LEAST_WORTH
            ]
        )
    ]
    for name, kept in rows:
        if not kept:
            continue
        results = [
            Result(item.season, read_scale(checked.scale, item.later), sum(item.added))
            for item in kept
        ]
        missed = [(one.year, one.actual - one.said) for one in results]
        print(
            f"    {name:18}  {len(kept):7}  {mean([one.said for one in results]):11.1f}"
            f"  {mean([one.actual for one in results]):5.1f}"
            f"  {mean([miss for _, miss in missed]):+12.1f}  {drawn_range(missed, resamples)}"
        )


def by_picks(name: str, trades: Sequence[Trade]) -> list[tuple[str, Sequence[Trade]]]:
    """Some trades, and then the same split by how early the pick is."""
    split = [
        (f"  picks {first} to {last}", [trade for trade in trades if first <= trade.pick <= last])
        for first, last in TRADED_PICKS
    ]
    return [(name, trades), *split]


def show_trades(
    title: str,
    rows: Iterable[tuple[str, Sequence[Trade]]],
    ahead: Callable[[Trade], float],
    resamples: int,
) -> None:
    print(f"  {title}")
    print(
        "    Worth more                Pairs  Pick ahead by  Pick added more  Player did"
        "  Pick - player  90% range"
    )
    for name, kept in rows:
        if kept:
            followed = [trade.actual for trade in kept]
            print(
                f"    {name:22}  {len(kept):7}  {mean([ahead(trade) for trade in kept]):+13.1f}"
                f"  {mean([more > 0 for more in followed]):15.0%}"
                f"  {mean([more < 0 for more in followed]):10.0%}  {mean(followed):+13.1f}"
                f"  {drawn_range(((trade.year, trade.actual) for trade in kept), resamples)}"
            )


def report_trades(trades: Sequence[Trade], resamples: int) -> None:
    groups: defaultdict[int, list[Trade]] = defaultdict(list)
    for trade in trades:
        if max(trade.worth.later, trade.later) >= LEAST_WORTH:
            groups[bisect.bisect_right(EDGES, trade.ahead)].append(trade)
    rows: list[tuple[str, Sequence[Trade]]] = []
    for group, name in enumerate(EDGE_NAMES):
        kept = groups[group]
        rows += by_picks(name, kept) if group == EDGES.index(CLOSE) else [(name, kept)]
    show_trades(
        "A pick against a player, both in later value:", rows, lambda trade: trade.ahead, resamples
    )
    valued = [trade for trade in trades if trade.later > 0]
    show_trades(
        "A pick against a player with a later value, by the points each was said to add:",
        by_picks(WITHIN, [trade for trade in valued if abs(trade.points_ahead) < CLOSE]),
        lambda trade: trade.points_ahead,
        resamples,
    )
    show_trades(
        "The points a pick was said to add against a player's later value, off the scale:",
        [(WITHIN, [trade for trade in valued if abs(trade.off_scale) < CLOSE])],
        lambda trade: trade.off_scale,
        resamples,
    )


def report_check(name: str, checked: Checked, resamples: int) -> None:
    print(f"\n{name}")
    print("  Pick       Rookies  Said to add  Added  90% range")
    for first, last in PICK_GROUPS:
        kept = [result for pick in range(first, last + 1) for result in checked.picks[pick]]
        if not kept:
            continue
        print(
            f"  {first:2} to {last:<2}  {len(kept):9}  {mean([one.said for one in kept]):11.1f}"
            f"  {mean([one.actual for one in kept]):5.1f}"
            f"  {drawn_range(((one.year, one.actual) for one in kept), resamples)}"
        )
    report_players(checked, resamples)
    report_trades(checked.trades, resamples)


def nothing_added(
    history: History, classes: Sequence[RookieClass], starters: Mapping[str, int], fitted: RookieFit
) -> dict[int, float]:
    """The share of rookies who added nothing in their first five seasons, for each pick shown
    and the ones either side of it."""
    ordered = [(one.year, in_order(one, fitted, starters)) for one in classes]
    shares = {}
    for pick in PICKS_SHOWN:
        blanks = [
            not any(
                history.added(rookie.player_id, year + number, rookie.position, count)
                for number in range(CHECK_AHEAD)
            )
            for year, order in ordered
            for rookie, count in order[max(pick - 2, 0) : pick + 1]
        ]
        shares[pick] = mean(blanks) if blanks else 1.0
    return shares


def report_fit(
    fitted: RookieFit, valued: Mapping[int, Sequence[Valued]], first: int, last: int
) -> None:
    """The rows `rookies.py` holds, ready to be copied there."""
    print(f"\nFitted on the classes and seasons from {first} to {last}.")
    print("Position, starters, scale, fall:")
    for position, found in fitted.positions.items():
        for starters, (scale, fall) in found.worth.items():
            print(f'    ("{position}", {starters}, {scale:.1f}, {fall:.4f}),')
    print("Players at each position taken by each of NFL_PICKS in an average class:")
    for position, found in fitted.positions.items():
        print(f'    "{position}": ({", ".join(f"{count:.2f}" for count in found.drafted)}),')
    print("Starters in all, then each later value and what the players given it went on to add:")
    for starters, steps in fitted.scales.items():
        points = ", ".join(f"({later:.1f}, {added:.1f})" for later, added in steps)
        best, _ = scale_groups(valued[starters])[-1]
        print(f"    {starters}: ({points}),  # the last on {len(best)} player-seasons")


def every_league(
    history: History, seasons: Iterable[int], found: Mapping[str, AgeCurve], span: Span
) -> dict[int, list[Valued]]:
    """The players valued as each season ended, in each of `LEAGUES`, by the starters in all."""
    seasons = list(seasons)
    return {
        sum(starters.values()): value_players(history, seasons, starters, found, span)
        for starters in LEAGUES.values()
    }


def fit_before(
    history: History, classes: Sequence[RookieClass], split: int
) -> tuple[RookieFit, dict[str, AgeCurve]]:
    """The fit on what was known before the draft of `split`, and the age curves behind it."""
    known = Span(split - 1, CHECK_AHEAD)
    found = curves(fit([line for line in history.lines if line.season < split]))
    # The last season valued needs one after it that was known.
    valued = every_league(history, range(FIRST_SEASON + 1, split - 1), found, known)
    before = [one for one in classes if one.year < split]
    fitted = fit_rookies(
        rookie_careers(history, before, known, GRID),
        [one.year for one in before],
        {starters: fit_scale(players) for starters, players in valued.items()},
    )
    return fitted, found


def league_grid() -> dict[str, list[int]]:
    """The numbers of starters `LEAGUES` have at each position."""
    return {
        position: sorted({starters[position] for starters in LEAGUES.values()})
        for position in PROSPECTS
    }


def drawn_worths(
    careers: Careers, valued: Mapping[int, Sequence[Valued]], count: int
) -> dict[str, dict[int, list[PickWorth]]]:
    """Each pick's worth in each league, fitted again on classes and seasons drawn at random."""
    years = sorted(next(iter(careers.values())))
    by_season: dict[int, defaultdict[int, list[Valued]]] = {}
    for starters_in_all, players in valued.items():
        by_season[starters_in_all] = defaultdict(list)
        for item in players:
            by_season[starters_in_all][item.season].append(item)
    seasons = sorted({season for found in by_season.values() for season in found})
    rng = random.Random(0)  # noqa: S311 - resampling, not security
    worths: dict[str, dict[int, list[PickWorth]]] = {
        name: {pick: [] for pick in PICKS_SHOWN} for name in LEAGUES
    }
    for _ in range(count):
        drawn = rng.choices(seasons, k=len(seasons))
        scales = {
            starters_in_all: fit_scale([item for season in drawn for item in found[season]])
            for starters_in_all, found in by_season.items()
        }
        again = fit_rookies(careers, rng.choices(years, k=len(years)), scales)
        for name, starters in LEAGUES.items():
            for pick, worth in pick_worths(PICKS_SHOWN, replacements(starters), again).items():
                worths[name][pick].append(worth)
    return worths


def report_worths(
    history: History,
    classes: Sequence[RookieClass],
    fitted: RookieFit,
    drawn: Mapping[str, Mapping[int, Sequence[PickWorth]]],
) -> None:
    print(
        "\nAdds: points over a replacement player in a career, on average. The ranges are for the"
        "\naverage, not for one rookie. Added nothing: the share of the rookies taken there, or a"
        f"\npick either side, who added nothing in their first {CHECK_AHEAD} seasons."
        "\n+: the top of the scale, for rookies who add as much as the best players do, or more."
    )
    finished = [one for one in classes if one.year + CHECK_AHEAD - 1 <= classes[-1].year]
    for name, starters in LEAGUES.items():
        print(f"\nWhat each pick is worth: {name}")
        print("  Pick  Adds  90% range    As a later value  90% range    Added nothing")
        blanks = nothing_added(history, finished, starters, fitted)
        for pick, worth in pick_worths(PICKS_SHOWN, replacements(starters), fitted).items():
            ranges = [
                shown_range(figures)
                for figures in (
                    [one.added for one in drawn[name][pick]],
                    [one.later for one in drawn[name][pick]],
                )
            ]
            top = "+" if worth.later >= fitted.scales[sum(starters.values())][-1][0] else " "
            print(
                f"  {pick:4}  {worth.added:4.0f}  {ranges[0]:11}  {worth.later:15.0f}{top}"
                f"  {ranges[1]:11}  {blanks[pick]:.0%}"
            )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--split", type=int, default=2014, help="the first draft held out")
    parser.add_argument("--last", type=int, help="the last season read (default: the last played)")
    parser.add_argument("--resamples", type=int, default=1000, help="draws behind each range")
    parser.add_argument("--cache-dir", type=Path, help="where nflverse's files are kept")
    args = parser.parse_args()
    finished = last_finished_season(datetime.now(UTC).astimezone().date())
    last = finished if args.last is None else args.last
    earliest, latest = FIRST_SEASON + FEWEST_SEASONS, last - CHECK_AHEAD
    if not earliest + CHECK_AHEAD <= last <= finished:
        parser.error(
            f"--last must be from {earliest + CHECK_AHEAD} to {finished}, the last season played "
            "in full"
        )
    if not earliest <= args.split <= latest:
        parser.error(
            f"--split must be from {earliest} to {latest}, so there are {FEWEST_SEASONS} seasons "
            f"to fit on and two classes with {CHECK_AHEAD} seasons to check"
        )
    if args.resamples < 1:
        parser.error("--resamples must be at least 1")
    history, classes = load(
        FIRST_SEASON, last, args.cache_dir or load_settings().cache_dir / "nflverse"
    )
    fitted, found = fit_before(history, classes, args.split)
    held_out = [one for one in classes if args.split <= one.year <= last - CHECK_AHEAD + 1]
    print(
        f"Fitted on the seasons from {FIRST_SEASON} to {args.split - 1}, and checked on the "
        f"drafts of {held_out[0].year} to {held_out[-1].year},\n{CHECK_AHEAD} seasons each. "
        "Points over a replacement player, half a point a catch."
    )
    if missing := [position for position in PROSPECTS if position not in found]:
        print(
            f"No player at {' or '.join(missing)} is valued: the seasons before {args.split} are "
            "too few for an age curve there."
        )
    for name, starters in LEAGUES.items():
        report_check(name, check_league(history, held_out, starters, fitted, found), args.resamples)

    span = Span(last)
    found = curves(fit(history.lines))
    valued = every_league(history, range(FIRST_SEASON + 1, last), found, span)
    fitted = fit_rookies(
        rookie_careers(history, classes, span, GRID),
        [one.year for one in classes],
        {starters: fit_scale(players) for starters, players in valued.items()},
    )
    report_fit(fitted, valued, FIRST_SEASON, last)
    careers = rookie_careers(history, classes, span, league_grid())
    report_worths(history, classes, fitted, drawn_worths(careers, valued, args.resamples))
    print("\nPlayer statistics and draft picks: nflverse (CC BY 4.0).")


if __name__ == "__main__":
    main()
