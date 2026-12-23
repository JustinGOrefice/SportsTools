# ruff: noqa: T201 - a script whose output is what it prints
"""Measure what a rookie draft pick is worth, from past NFL rookie classes (issue #1).

It fits the rows that `src/sportstools/values/rookies.py` holds, which says what each row
means, and prints them. First it checks them on classes the fit did not see: it fits on
the seasons before --split alone, puts each later class in order as it stood on draft day,
and sets what each pick was said to be worth against what the player taken there did add in
his first five seasons. It does the same with every trade of a pick for a player, valued with
the later-value code `sportstools values` uses as the season before the draft ended. Then it
fits on every season, and prints each pick's worth with a 90% range from drawing the classes and
seasons again.

    uv run python scripts/rookie_picks.py
    uv run python scripts/rookie_picks.py --split 2015 --resamples 50

It reads nflverse's public player statistics and player table (CC BY 4.0), which
`sportstools age-curves` downloads too, into the tool's cache directory. It reads no
fantasy league, and prints only totals, never a player.

The classes are the quarterbacks, running backs, receivers and tight ends in the player
table with a draft year and a pick, whether or not they ever played: one with no statistics
added nothing. What a player adds in a season is his points a team game over the
replacement player's points a game, for every game, or nothing, as in `backtest_stash.py`.
The replacement player is the one ranked just past the starters at his position that
season by points a game, among those with at least 6 games. A class that has not finished
its careers counts for the share of a career's worth that rookies at the position have
added by then.

To put a pick on the scale of a player's later value, every player near the starters is
valued as each season ends with the later-value code `sportstools values` uses, from his
points a game that season blended with the season before, worth four games. The players
are put in groups by that value, and each group has what its players went on to add.
"""

import argparse
import math
import random
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from sportstools.config import load_settings
from sportstools.projections.nflverse import STAT_FRAME_COLUMNS, Row
from sportstools.values.ages import (
    MIN_GAMES,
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
    pick_worth,
)
from sportstools.values.worth import Later, Replacement, later_value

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
# The groups of later values the scale is measured over: nothing, then up to each of these,
# then above the last.
SCALE_EDGES = (0.0, 25.0, 75.0, 150.0, 300.0)
# The groups of trades, by how far the pick is ahead of the player in later value: 17 points
# is the stash margin.
EDGES = (-50.0, -17.0, 17.0, 50.0)
EDGE_NAMES = (
    "player by 50 or more",
    "player by 17 to 50",
    "within 17",
    "pick by 17 to 50",
    "pick by 50 or more",
)
# A pair with less later value than this on both sides says nothing about the scale.
LEAST_WORTH = 10.0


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
    """The prospects drafted from `first` to `last`, by draft."""
    found: dict[int, list[Rookie]] = {year: [] for year in range(first, last + 1)}
    for row in player_rows:
        player_id, position = row.get("gsis_id"), str(row.get("position"))
        year, nfl_pick = row.get("draft_year"), row.get("draft_pick")
        if (
            isinstance(player_id, str)
            and position in PROSPECTS
            and isinstance(year, int)
            and isinstance(nfl_pick, int)
            and year in found
        ):
            found[year].append(Rookie(player_id, position, nfl_pick))
    return [RookieClass(year, tuple(rookies)) for year, rookies in found.items()]


def load(first: int, last: int, cache_dir: Path) -> tuple[History, list[RookieClass]]:
    """Every player's regular seasons and every rookie class, from nflverse."""
    import nflreadpy  # noqa: PLC0415 - slow to load
    from nflreadpy.config import update_config  # noqa: PLC0415

    update_config(cache_mode="filesystem", cache_dir=cache_dir)
    columns = ("gsis_id", "birth_date", "position", "draft_year", "draft_pick")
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
    """A player valued as a season ended, and how many start at his position."""

    season: int
    position: str
    player_id: str
    starters: int
    later: float


def value_players(
    history: History,
    seasons: Iterable[int],
    starters: Mapping[str, int],
    found: Mapping[str, AgeCurve],
    ahead: int | None,
) -> list[Valued]:
    """The players near the starters of a league as each season ended, with the later value
    the code `sportstools values` uses gives them from `History.rate`."""
    valued = []
    for season in seasons:
        later = Later(season, {}, found, cap=ahead)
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
                valued.append(Valued(season, position, line.player_id, count, worth.points))
    return valued


def fit_scale(
    history: History, valued: Sequence[Valued], span: Span
) -> tuple[tuple[float, float], ...]:
    """Later values and what the players given them went on to add, by groups of the first.

    Each season after the one they were valued in is averaged over the players who have
    reached it, and the averages added up.
    """
    groups: defaultdict[int, list[Valued]] = defaultdict(list)
    for item in valued:
        groups[sum(item.later > edge for edge in SCALE_EDGES)].append(item)
    scale: list[tuple[float, float]] = []
    for _, group in sorted(groups.items()):
        by_season: defaultdict[int, list[float]] = defaultdict(list)
        for item in group:
            for season in span.seasons(item.season + 1):
                by_season[season - item.season].append(
                    history.added(item.player_id, season, item.position, item.starters)
                )
        added = sum(sum(found) / len(found) for found in by_season.values())
        # The scale has to rise to be read backwards.
        if by_season and (not scale or added > scale[-1][1]):
            scale.append((sum(item.later for item in group) / len(group), added))
    return tuple(scale)


def fit_rookies(
    history: History,
    classes: Sequence[RookieClass],
    scale: tuple[tuple[float, float], ...],
    span: Span,
    grid: Mapping[str, Iterable[int]],
) -> RookieFit:
    """The rows of `rookies.py`, from the classes and a scale, for the numbers of starters in
    `grid`."""
    positions = {}
    for position in PROSPECTS:
        found = [
            (one.year, rookie)
            for one in classes
            for rookie in one.rookies
            if rookie.position == position
        ]
        worth = {}
        for starters in grid[position]:
            careers = [
                (
                    rookie.nfl_pick,
                    [
                        history.added(rookie.player_id, season, position, starters)
                        for season in span.seasons(year)
                    ],
                )
                for year, rookie in found
            ]
            worth[starters] = fit_worth(careers)
        drafted = [
            sum(rookie.nfl_pick <= nfl_pick for _, rookie in found) / len(classes)
            for nfl_pick in NFL_PICKS
        ]
        positions[position] = RookiePosition(worth, drafted)
    return RookieFit(positions, scale)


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
    """What a pick was said to be worth, or how far ahead of a player, and what followed."""

    year: int
    said: float
    actual: float


def mean(values: Sequence[float]) -> float:
    return sum(values) / len(values)


def drawn_range(results: Sequence[Result], resamples: int) -> str:
    """A 90% range for the average of what followed, from drawing whole years again."""
    by_year: defaultdict[int, list[float]] = defaultdict(list)
    for result in results:
        by_year[result.year].append(result.actual)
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
    # Each pick against each player, in later value, and the pick's points less his.
    trades: Sequence[Result]
    # The same with each pick at what it adds, not put on the scale of a later value.
    unscaled: Sequence[Result]


def check_league(
    history: History,
    held_out: Sequence[RookieClass],
    starters: Mapping[str, int],
    fitted: RookieFit,
    found: Mapping[str, AgeCurve],
) -> Checked:
    league = replacements(starters)
    last_pick = PICK_GROUPS[-1][1]
    worth = {pick: pick_worth(pick, league, fitted) for pick in range(1, last_pick + 1)}
    picks: defaultdict[int, list[Result]] = defaultdict(list)
    trades: list[Result] = []
    unscaled: list[Result] = []

    def added(player_id: str, year: int, position: str, count: int) -> float:
        seasons = range(year, year + CHECK_AHEAD)
        return sum(history.added(player_id, season, position, count) for season in seasons)

    for one in held_out:
        valued = value_players(history, [one.year - 1], starters, found, CHECK_AHEAD)
        players = [
            (item.later, added(item.player_id, one.year, item.position, item.starters))
            for item in valued
        ]
        ordered = in_order(one, fitted, starters)[:last_pick]
        for pick, (rookie, count) in enumerate(ordered, start=1):
            actual = added(rookie.player_id, one.year, rookie.position, count)
            picks[pick].append(Result(one.year, worth[pick].added, actual))
            for later, scored in players:
                for said, into in ((worth[pick].later, trades), (worth[pick].added, unscaled)):
                    if max(said, later) >= LEAST_WORTH:
                        into.append(Result(one.year, said - later, actual - scored))
    return Checked(picks, trades, unscaled)


def report_trades(title: str, trades: Sequence[Result], resamples: int) -> None:
    print(f"  {title}")
    print(
        "    Worth more                Pairs  Pick added more  Player did  Pick - player  90% range"
    )
    groups: defaultdict[int, list[Result]] = defaultdict(list)
    for trade in trades:
        groups[sum(trade.said >= edge for edge in EDGES)].append(trade)
    for group, kept in sorted(groups.items()):
        ahead = mean([trade.actual > 0 for trade in kept])
        behind = mean([trade.actual < 0 for trade in kept])
        print(
            f"    {EDGE_NAMES[group]:22}  {len(kept):7}  {ahead:15.0%}  {behind:10.0%}"
            f"  {mean([trade.actual for trade in kept]):+13.1f}  {drawn_range(kept, resamples)}"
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
            f"  {mean([one.actual for one in kept]):5.1f}  {drawn_range(kept, resamples)}"
        )
    report_trades("A pick against a player, both in later value:", checked.trades, resamples)
    report_trades(
        "The same with each pick at the points it adds, off that scale:",
        checked.unscaled,
        resamples,
    )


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


def report_fit(fitted: RookieFit, first: int, last: int) -> None:
    """The rows `rookies.py` holds, ready to be copied there."""
    print(f"\nFitted on the classes and seasons from {first} to {last}.")
    print("Position, starters, scale, fall:")
    for position, found in fitted.positions.items():
        for starters, (scale, fall) in found.worth.items():
            print(f'    ("{position}", {starters}, {scale:.1f}, {fall:.4f}),')
    print("Players at each position taken by each of NFL_PICKS in an average class:")
    for position, found in fitted.positions.items():
        print(f'    "{position}": ({", ".join(f"{count:.2f}" for count in found.drafted)}),')
    print("Later value, and what the players given it went on to add:")
    for later, added in fitted.scale:
        print(f"    ({later:.1f}, {added:.1f}),")


def every_league(
    history: History, seasons: Iterable[int], found: Mapping[str, AgeCurve], ahead: int | None
) -> list[Valued]:
    """The players valued as each season ended, in each of `LEAGUES`."""
    seasons = list(seasons)
    return [
        item
        for starters in LEAGUES.values()
        for item in value_players(history, seasons, starters, found, ahead)
    ]


def drawn_worths(
    history: History,
    classes: Sequence[RookieClass],
    valued: Sequence[Valued],
    span: Span,
    count: int,
) -> dict[str, dict[int, list[PickWorth]]]:
    """Each pick's worth in each league, fitted again on classes and seasons drawn at random."""
    grid = {
        position: sorted({starters[position] for starters in LEAGUES.values()})
        for position in PROSPECTS
    }
    by_season: defaultdict[int, list[Valued]] = defaultdict(list)
    for item in valued:
        by_season[item.season].append(item)
    seasons = sorted(by_season)
    rng = random.Random(0)  # noqa: S311 - resampling, not security
    worths: dict[str, dict[int, list[PickWorth]]] = {
        name: {pick: [] for pick in PICKS_SHOWN} for name in LEAGUES
    }
    for _ in range(count):
        drawn = [
            item for season in rng.choices(seasons, k=len(seasons)) for item in by_season[season]
        ]
        scale = fit_scale(history, drawn, span)
        again = fit_rookies(history, rng.choices(classes, k=len(classes)), scale, span, grid)
        for name, starters in LEAGUES.items():
            for pick in PICKS_SHOWN:
                worths[name][pick].append(pick_worth(pick, replacements(starters), again))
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
    )
    finished = [one for one in classes if one.year + CHECK_AHEAD - 1 <= classes[-1].year]
    for name, starters in LEAGUES.items():
        print(f"\nWhat each pick is worth: {name}")
        print("  Pick  Adds  90% range    As a later value  90% range    Added nothing")
        blanks = nothing_added(history, finished, starters, fitted)
        for pick in PICKS_SHOWN:
            worth = pick_worth(pick, replacements(starters), fitted)
            ranges = [
                shown_range(figures)
                for figures in (
                    [one.added for one in drawn[name][pick]],
                    [one.later for one in drawn[name][pick]],
                )
            ]
            print(
                f"  {pick:4}  {worth.added:4.0f}  {ranges[0]:11}  {worth.later:16.0f}"
                f"  {ranges[1]:11}  {blanks[pick]:.0%}"
            )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--split", type=int, default=2013, help="the first draft held out")
    parser.add_argument("--last", type=int, help="the last season read (default: the last played)")
    parser.add_argument("--resamples", type=int, default=200, help="draws behind each range")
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
    known = Span(args.split - 1, CHECK_AHEAD)
    found = curves(fit([line for line in history.lines if line.season < args.split]))
    earlier = every_league(history, range(FIRST_SEASON + 1, args.split - 1), found, CHECK_AHEAD)
    before = [one for one in classes if one.year < args.split]
    fitted = fit_rookies(history, before, fit_scale(history, earlier, known), known, GRID)
    held_out = [one for one in classes if args.split <= one.year <= last - CHECK_AHEAD + 1]
    print(
        f"Fitted on the seasons from {FIRST_SEASON} to {args.split - 1}, and checked on the "
        f"drafts of {held_out[0].year} to {held_out[-1].year},\n{CHECK_AHEAD} seasons each. "
        "Points over a replacement player, half a point a catch."
    )
    for name, starters in LEAGUES.items():
        report_check(name, check_league(history, held_out, starters, fitted, found), args.resamples)

    span = Span(last)
    found = curves(fit(history.lines))
    valued = every_league(history, range(FIRST_SEASON + 1, last), found, None)
    fitted = fit_rookies(history, classes, fit_scale(history, valued, span), span, GRID)
    report_fit(fitted, FIRST_SEASON, last)
    report_worths(
        history, classes, fitted, drawn_worths(history, classes, valued, span, args.resamples)
    )
    print("\nPlayer statistics and draft picks: nflverse (CC BY 4.0).")


if __name__ == "__main__":
    main()
