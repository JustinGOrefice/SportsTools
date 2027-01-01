# ruff: noqa: T201 - a script whose output is what it prints
"""How far quarterbacks' later-season values miss, why, and what each correction would do (#403).

It values the players near the starters as `backtest_stash.py` does, at a week of a season from
their points a game so far, with the tool's own later-value code and age curves fitted on past
seasons alone. It sets what each was said to add in the five seasons after against what he went
on to add, in a league of 12 teams with one quarterback slot and one of 8 teams with two. The
curves are fitted once on the seasons to 2015 and tried on 2016 to 2020, and for the figures on
record they are fitted again before each season of 2010 to 2020, as `backtest_stash.py` does.
Neither sees the seasons it is tried on. Last come the curves in use, which were fitted to 2025
and so have seen them.

What a player added is his points over a replacement player in the games he played, and nothing in
a season below him. For quarterbacks it matters which replacement player, so there are three:

- fixed: the one of the week he was valued, which is how `backtest_stash.py` counts;
- own: each later season's own, read at the same week of it, so that the two are alike;
- end: each later season's own over the whole of it, ranked just past the starters by points a
  game among those with 6 games or more, as `rookie_picks.py` and `draft_forecast.py` count.

The gap between said and added over the fixed one is split into parts that add up to it:

- level: how far the replacement player had moved by then, which is fixed less own;
- playing: whether he played in the season at all;
- games: how many games he played if so, which takes in injuries and lost jobs;
- rate: how far his lead over the replacement player was from the one carried there, on average;
- spread: how widely the leads were spread around that average.

The last four are each what changes when one thing the value assumes is put as it turned out,
averaged over every order of doing so (the Shapley value), within each group by rank and season
ahead. Rate and spread hang together: the tool fits the spread as the whole miss, so a carried
rate that is too low makes it wider.

The ranges are 90%, from drawing whole players again, whole seasons again, and both at once. The
seasons valued share most of the seasons after them, so even the last are a little too narrow.

    uv run python scripts/quarterback_later.py                 # the gap, its parts, the ranges
    uv run python scripts/quarterback_later.py --rate usage    # from the rate the tool starts from
    uv run python scripts/quarterback_later.py --corrections   # what each correction would do
    uv run python scripts/quarterback_later.py --draft-board   # beside the draft board's figures

Each takes up to a minute, the second and last on four processes. --rate goes with --corrections
too, which then leaves out the longer run, since that model's rates start in 2016. It was fitted
on 2013 to 2019, so with its rate only the age curves are held out. Kickers are left out: their
spread is another measure (`kicker_spread.py`).

Nothing here reads a fantasy league or changes a value the tool uses. It reads nflverse's public
statistics (CC BY 4.0), and for the draft board DynastyProcess's player ids, into the tool's
cache directory, and prints only totals, never a player.
"""

import argparse
import math
import random
from collections import defaultdict
from collections.abc import Callable, Iterable, Mapping, Sequence
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, field, replace
from itertools import combinations, permutations
from pathlib import Path

import draft_forecast
import rookie_picks
from backtest_stash import Past, Rates, load_games, season_rates, usage_rates

from sportstools.config import load_settings
from sportstools.projections.nflverse import POSITION_NAMES, STAT_FRAME_COLUMNS, stat_line
from sportstools.values.ages import (
    HALF_PPR,
    MIN_GAMES,
    MIN_RATE,
    AgeCurve,
    SeasonLine,
    birth_dates,
    curves,
    fit,
    fit_spreads,
    season_games,
    season_lines,
)
from sportstools.values.curves import fitted_curves
from sportstools.values.fit import FIRST_SEASON
from sportstools.values.rookies import FITTED_SCALES, RookieFit, fitted_rookies, pick_worths
from sportstools.values.worth import Later, added_over, later_value
from sportstools.waivers.targets import STASH_MARGIN

QB = "QB"
POSITIONS = (QB, "RB", "WR", "TE")
TWELVE_TEAMS, EIGHT_TEAMS = "12 teams, one QB slot", "8 teams, two QB slots"
LEAGUES = {name: draft_forecast.LEAGUES[name][1] for name in (TWELVE_TEAMS, EIGHT_TEAMS)}
# The groups by rank, as a share of the starters, and by age.
BANDS = ((0.0, 0.5, "top half"), (0.5, 1.0, "the rest"), (1.0, 2.0, "past them"))
AGES = ((0, 24, "to 24"), (25, 28, "25-28"), (29, 32, "29-32"), (33, 99, "33 on"))
# The age the second of two factors on quarterbacks starts at.
AGEING = 29
LAST_SEASON = 2025
# The last season the held-out curves and the corrections are fitted on.
FIT_LAST = 2015
HELD_OUT = range(2016, 2021)
# Before 2010 no age of quarterbacks has the 40 player-seasons that an age curve needs. The first
# two hold the most of the gap on record.
EARLIER = range(2010, 2016)
DRAFTS = range(2014, 2021)
AHEAD = 5
RESAMPLES = 2000
# Working the parts out again takes longer, so their ranges rest on fewer draws.
PART_RESAMPLES = 200
WORKERS = 4
# The edge the tool calls a stash or a trade at.
MARGIN = STASH_MARGIN
PICKS = (1, 2, 3, 4, 8, 16)


def over(points: float, games: int, level: float) -> float:
    """What a season added over a replacement player who scores `level` a game, in the games
    played: nothing below him."""
    return max(points - level * games, 0.0)


@dataclass(frozen=True)
class Ahead:
    """One season after the one a player is valued in: what was said of it, and what came."""

    # Said: the chance that he plays, the points a game carried to it, the spread around them in
    # points a game, and the games he is expected to play if he does.
    chance: float
    carried: float
    spread: float
    expected: float
    # Came: his games and points, and that season's own replacement player's points a game, read
    # at the week and over the whole season.
    games: int
    points: float
    level: float
    end: float

    @property
    def rate(self) -> float:
        return self.points / self.games if self.games else 0.0

    def over(self, level: float) -> float:
        return over(self.points, self.games, level)


@dataclass(frozen=True)
class Case:
    """One player valued in one season."""

    season: int
    position: str
    player_id: str
    # His rank at the position as a share of the starters: 0 is the best, 1 the replacement.
    rank: float
    age: int
    # The replacement player's points a game at the week he was valued.
    level: float
    said: float
    aheads: tuple[Ahead, ...]

    @property
    def fixed(self) -> float:
        return sum(one.over(self.level) for one in self.aheads)

    @property
    def own(self) -> float:
        return sum(one.over(one.level) for one in self.aheads)

    @property
    def end(self) -> float:
        return sum(one.over(one.end) for one in self.aheads)


type Did = Callable[[Case], float]


def fixed(case: Case) -> float:
    return case.fixed


def end(case: Case) -> float:
    return case.end


# The ways of counting that the other scripts use, which the ranges and corrections go by.
YARDSTICKS: dict[str, Did] = {"fixed": fixed, "end": end}


@dataclass(frozen=True)
class Model:
    """A way of valuing later seasons: the age curves, and a factor on quarterbacks' values."""

    name: str
    curves: Mapping[str, AgeCurve]
    # By the youngest age each goes for.
    factor: Mapping[int, float] = field(default_factory=dict)

    def scale(self, position: str, age: int) -> float:
        starts = [start for start in self.factor if position == QB and age >= start]
        return self.factor[max(starts)] if starts else 1.0

    def worth(  # noqa: PLR0913, PLR0917 - what `later_value` needs
        self, position: str, rate: float, age: int, level: float, season: int, cap: int | None
    ) -> float:
        """What a player is said to add in the seasons after `season`, by the tool's own code."""
        later = Later(season, {}, {}, cap)
        points = later_value(rate, age, self.curves[position], level, later).points
        return self.scale(position, age) * points


def mean(values: Iterable[float]) -> float:
    found = list(values)
    return sum(found) / len(found) if found else math.nan


# ---------------------------------------------------------------- reading


type Key = tuple[str, int]


@dataclass(frozen=True)
class History:
    """Every season of the players valued, and their points a game at the week of each."""

    past: Past
    by_player: Mapping[Key, SeasonLine]
    by_season: Mapping[Key, Sequence[SeasonLine]]
    # The points a game over each season of those with 6 games or more, the highest first.
    ranked: Mapping[Key, Sequence[float]]
    # Each player's points a game at the week, by season, and the same by position and season
    # with who he is and his age, the highest first.
    rates: Mapping[int, Rates]
    pools: Mapping[Key, Sequence[tuple[float, str, int]]]

    def level(self, position: str, season: int, starters: int) -> float:
        """The replacement player's points a game as of the week."""
        pool = self.pools.get((position, season), ())
        return pool[starters][0] if starters < len(pool) else 0.0

    def end(self, position: str, season: int, starters: int) -> float:
        """The replacement player's points a game over a whole season."""
        ranked = self.ranked.get((position, season), ())
        return ranked[starters] if starters < len(ranked) else 0.0

    def with_rates(self, rates: Mapping[int, Rates]) -> History:
        """The same with other points a game at the week, in the seasons `rates` has."""
        pools = {
            (position, season): sorted(
                (
                    (rates[season][line.player_id], line.player_id, line.age)
                    for line in lines
                    if line.player_id in rates[season]
                ),
                reverse=True,
            )
            for (position, season), lines in self.by_season.items()
            if season in rates
        }
        return replace(self, rates={**self.rates, **rates}, pools={**self.pools, **pools})


def history_of(past: Past, week: int) -> History:
    lines = [line for line in past.lines if line.position in POSITIONS]
    past = Past(lines, past.weekly)
    by_season: defaultdict[Key, list[SeasonLine]] = defaultdict(list)
    for line in lines:
        by_season[(line.position, line.season)].append(line)
    ranked = {
        key: sorted((line.rate for line in found if line.games >= MIN_GAMES), reverse=True)
        for key, found in by_season.items()
    }
    by_player = {(line.player_id, line.season): line for line in lines}
    seasons = sorted({line.season for line in lines})[1:]
    rates = {season: season_rates(season, week, past) for season in seasons}
    return History(past, by_player, dict(by_season), ranked, {}, {}).with_rates(rates)


def load(cache_dir: Path, week: int) -> History:
    """Every quarterback's, running back's, receiver's and tight end's regular seasons."""
    import nflreadpy  # noqa: PLC0415 - slow to load
    import polars as pl  # noqa: PLC0415
    from nflreadpy.config import update_config  # noqa: PLC0415

    update_config(cache_mode="filesystem", cache_dir=cache_dir)
    births = birth_dates(
        nflreadpy.load_players().select("gsis_id", "birth_date").iter_rows(named=True)
    )
    frame = nflreadpy.load_player_stats(list(range(FIRST_SEASON, LAST_SEASON + 1)))
    frame = frame.select(STAT_FRAME_COLUMNS).filter(pl.col("season_type") == "REG")
    # Everyone who was ever listed at one of the positions, with all of his games, so that each
    # is put at the position he was listed at most, as the tool puts him.
    ever = frame.filter(pl.col("position").is_in([*POSITIONS, *POSITION_NAMES]))["player_id"]
    frame = frame.filter(pl.col("player_id").is_in(ever.unique().to_list()))
    rows = list(frame.iter_rows(named=True))
    weekly: defaultdict[Key, dict[int, float]] = defaultdict(dict)
    for row in rows:
        position = POSITION_NAMES.get(str(row["position"]), str(row["position"]))
        key = (str(row["player_id"]), int(row["season"]))
        weekly[key][int(row["week"])] = HALF_PPR.points(stat_line(row, position))
    return history_of(Past(season_lines(rows, births), dict(weekly)), week)


def _usage_rates(season: int, week: int, cache_dir: Path) -> Rates:
    return usage_rates(season, week, load_games(season, cache_dir))


def from_usage(history: History, week: int, cache_dir: Path) -> History:
    """The same with the usage model's rates from the first season held out on, which
    `sportstools values` starts from, for the players who have a season-long rate."""
    seasons = range(HELD_OUT[0], LAST_SEASON + 1)
    with ProcessPoolExecutor(WORKERS) as pool:
        count = len(seasons)
        found = list(pool.map(_usage_rates, seasons, [week] * count, [cache_dir] * count))
    return history.with_rates(
        {
            season: {key: rate for key, rate in rates.items() if key in history.rates[season]}
            for season, rates in zip(seasons, found, strict=True)
        }
    )


# ---------------------------------------------------------------- valuing


def value(  # noqa: PLR0913, PLR0917 - the last two only shorten what is counted
    history: History,
    season: int,
    model: Model,
    starters: Mapping[str, int],
    ahead: int = AHEAD,
    until: int = LAST_SEASON,
) -> list[Case]:
    """The players near the starters at the week of a season, as `backtest_stash.py` picks them,
    with what was said of the seasons after it to `until` and what came."""
    cases = []
    later = range(season + 1, min(season + ahead, until) + 1)
    for position, count in starters.items():
        pool = history.pools.get((position, season), ())
        if position not in model.curves or len(pool) <= 2 * count:
            continue
        level, curve = pool[count][0], model.curves[position]
        for rank, (rate, player_id, age) in enumerate(pool[: 2 * count]):
            chance, carried, aheads = 1.0, rate, []
            for number, year in enumerate(later, start=1):
                survival, growth, availability = curve.step(age + number - 1)
                # Past the oldest age counted, nothing is said of him.
                chance *= survival if age + number <= curve.oldest else 0.0
                carried *= growth
                line = history.by_player.get((player_id, year))
                aheads.append(
                    Ahead(
                        chance,
                        carried,
                        curve.spread(number) * level,
                        availability * season_games(year),
                        line.games if line else 0,
                        line.points if line else 0.0,
                        history.level(position, year, count),
                        history.end(position, year, count),
                    )
                )
            said = model.worth(position, rate, age, level, season, len(later))
            cases.append(
                Case(season, position, player_id, rank / count, age, level, said, tuple(aheads))
            )
    return cases


def held_out(history: History, model: Model, starters: Mapping[str, int]) -> list[Case]:
    return [case for season in HELD_OUT for case in value(history, season, model, starters)]


def band(cases: Iterable[Case], number: int, position: str = QB) -> list[Case]:
    low, high, _ = BANDS[number]
    return [case for case in cases if case.position == position and low <= case.rank < high]


# ---------------------------------------------------------------- the parts of the gap

SWAPPED = ("playing", "games", "rate", "spread")
PARTS = ("level", *SWAPPED)


def parts(cases: Sequence[Case]) -> dict[str, float]:
    """What each part adds to what was said on the way to what was added over the fixed
    replacement player, a player on average. They sum to the whole gap."""
    cells: defaultdict[tuple[bool, bool, int], list[tuple[Case, Ahead]]] = defaultdict(list)
    for case in cases:
        for number, one in enumerate(case.aheads):
            cells[(case.rank < BANDS[0][1], case.rank < 1, number)].append((case, one))
    totals = dict.fromkeys(PARTS, 0.0)
    totals["level"] = mean(case.fixed - case.own for case in cases)
    for cell in cells.values():
        for name, amount in _cell_parts(cell).items():
            totals[name] += amount / len(cases)
    return totals


def _cell_parts(cell: Sequence[tuple[Case, Ahead]]) -> dict[str, float]:
    """The parts that are swapped one at a time, in points over every player of the cell."""
    played = [(case, one) for case, one in cell if one.games]
    games = sum(one.games for _, one in played)
    usual_games = games / len(played) if played else 0.0

    def missed(case: Case, one: Ahead) -> float:
        """How far his lead over that season's replacement player was from the one carried."""
        return (one.rate - one.level) - (one.carried - case.level)

    bias = sum(one.games * missed(case, one) for case, one in played) / games if games else 0.0
    known: dict[frozenset[str], float] = {}

    def total(came: frozenset[str]) -> float:
        if came in known:
            return known[came]

        def lead_worth(case: Case, one: Ahead) -> float:
            lead = one.carried - case.level + (bias if "rate" in came else 0.0)
            if "spread" in came:
                return max(lead + missed(case, one) - bias, 0.0)
            return added_over(lead, one.spread, 0.0)

        # A player who did not play has no miss of his own, so he takes the others'.
        usual = 0.0
        if games:
            usual = sum(one.games * lead_worth(case, one) for case, one in played) / games
        result = 0.0
        for case, one in cell:
            chance = float(one.games > 0) if "playing" in came else one.chance
            count = (one.games or usual_games) if "games" in came else one.expected
            worth = usual if "spread" in came and not one.games else lead_worth(case, one)
            result += chance * count * worth
        known[came] = result
        return result

    shares = dict.fromkeys(SWAPPED, 0.0)
    orders = list(permutations(SWAPPED))
    for order in orders:
        came: frozenset[str] = frozenset()
        for name in order:
            after = came | {name}
            shares[name] += (total(after) - total(came)) / len(orders)
            came = after
    return shares


# ---------------------------------------------------------------- ranges

# Figures summed for one player in one season.
type Groups = Mapping[Key, tuple[float, ...]]
DRAWS = {"players": (True, False), "seasons": (False, True), "both": (True, True)}


def drawn(groups: Groups, how: str, count: int = RESAMPLES) -> list[list[float]]:
    """The sums of each figure, and how many there are last, over draws of whole players, whole
    seasons or both."""
    players, seasons = DRAWS[how]
    rng = random.Random(0)  # noqa: S311 - resampling, not security
    who = sorted({player for player, _ in groups})
    when = sorted({season for _, season in groups})
    found = []
    for _ in range(count):
        times: defaultdict[str | int, int] = defaultdict(int)
        for player in rng.choices(who, k=len(who)) if players else who:
            times[player] += 1
        for season in rng.choices(when, k=len(when)) if seasons else when:
            times[season] += 1
        weights = [times[player] * times[season] for player, season in groups]
        if any(weights):
            columns = zip(*groups.values(), strict=True)
            found.append([*(math.sumprod(weights, column) for column in columns), sum(weights)])
    return found


def middle(values: Iterable[float]) -> tuple[float, float]:
    """The middle 90% of the values."""
    ordered = sorted(values)
    return ordered[int(0.05 * len(ordered))], ordered[int(0.95 * len(ordered))]


def shown(groups: Groups, figure: Callable[[Sequence[float]], float]) -> str:
    """The range of a figure of the sums, for each way of drawing."""
    ranges = []
    for how in DRAWS:
        low, high = middle(figure(sums) for sums in drawn(groups, how))
        ranges.append(f"{how} {low:+.0f} to {high:+.0f}")
    return ", ".join(ranges)


def _average(sums: Sequence[float]) -> float:
    return sums[0] / sums[-1]


def gaps(cases: Iterable[Case], did: Did) -> Groups:
    return {(case.player_id, case.season): (did(case) - case.said,) for case in cases}


def most_by_three(cases: Iterable[Case], did: Did) -> float:
    """The share of all that was added which the three who added the most did."""
    added: defaultdict[str, float] = defaultdict(float)
    for case in cases:
        added[case.player_id] += did(case)
    return sum(sorted(added.values(), reverse=True)[:3]) / sum(added.values())


def share_of_gap(cases: Iterable[Case], did: Did, seasons: Iterable[int]) -> float:
    """The share of all that was added and not said which the players of some seasons hold."""
    missed: defaultdict[int, float] = defaultdict(float)
    for case in cases:
        missed[case.season] += did(case) - case.said
    return sum(missed[season] for season in seasons) / sum(missed.values())


def part_ranges(cases: Sequence[Case]) -> str:
    """The range of each part of the gap, drawing players and seasons again."""
    rng = random.Random(0)  # noqa: S311 - resampling, not security
    there = {(case.player_id, case.season): case for case in cases}
    who = sorted({player for player, _ in there})
    when = sorted({season for _, season in there})
    found: list[dict[str, float]] = []
    while len(found) < PART_RESAMPLES:
        seasons = rng.choices(when, k=len(when))
        again = [
            there[(player, season)]
            for player in rng.choices(who, k=len(who))
            for season in seasons
            if (player, season) in there
        ]
        if again:
            found.append(parts(again))
    ranges = {part: middle(one[part] for one in found) for part in PARTS}
    return ", ".join(f"{part} {low:+.0f} to {high:+.0f}" for part, (low, high) in ranges.items())


# ---------------------------------------------------------------- corrections


def fitted(history: History, last: int) -> dict[str, AgeCurve]:
    """The age curves as the tool fits them, on the seasons to `last`."""
    return curves(fit([line for line in history.past.lines if line.season <= last]))


def on_one_level(history: History, last: int) -> dict[str, AgeCurve]:
    """The age curves fitted on each season's points over that season's replacement player, so
    that a change in what the whole position scores is no part of the growth or the spread."""
    lines = []
    for position, starters in LEAGUES[TWELVE_TEAMS].items():
        levels = {
            season: history.end(position, season, starters)
            for season in range(FIRST_SEASON, last + 1)
        }
        usual = mean(levels.values())
        lines += [
            replace(line, points=line.points * usual / levels[line.season])
            for line in history.past.lines
            if line.season <= last and line.position == position
        ]
    return curves(fit(lines))


def yearly_step(
    history: History, last: int, position: str, ages: tuple[int, int] = (0, 99)
) -> tuple[float, float, float]:
    """Next season's points a game over this season's, among those who played in both: with every
    player counting alike, as the tool fits it, and by the fewer of his games in the two. Then
    the share of their teams' games they played in the next."""
    now = then = by_now = by_then = played = teams = 0.0
    for line in history.past.lines:
        after = history.by_player.get((line.player_id, line.season + 1))
        if (
            line.position != position
            or not ages[0] <= line.age <= ages[1]
            or line.games < MIN_GAMES
            or line.rate < MIN_RATE
            or after is None
            or after.season > last
        ):
            continue
        weight = min(line.games, after.games)
        now, then = now + line.rate, then + after.rate
        by_now, by_then = by_now + weight * line.rate, by_then + weight * after.rate
        played, teams = played + after.games, teams + season_games(after.season)
    if not teams:
        return 0.0, 0.0, 0.0
    return then / now, by_then / by_now, played / teams


def by_games(history: History, last: int, *, growth_only: bool = False) -> dict[str, AgeCurve]:
    """The age curves with each player's growth counted by the games he played, so that a few games
    in relief weigh no more than they are, and the spread fitted again around them.

    The tool's availability counts a player by the points a game he scored then. Times its growth
    it gives the points that were kept, so beside a higher growth it says more than that. Unless
    `growth_only`, it gives way to the share of the games those who played on played, each alike,
    which is the lower of the two."""
    lines = [line for line in history.past.lines if line.season <= last]
    found = fit(lines)
    again = {}
    for position, curve in curves(found).items():
        older = found.older.get(position)
        steps = {}
        for age, (survival, _, as_fitted) in curve.steps.items():
            # Each age takes in the ages either side, and the row of every older age all of them.
            pooled = older is not None and age == older.age
            ages = (age, 99) if pooled else (age - 1, age + 1)
            _, growth, share = yearly_step(history, last, position, ages)
            steps[age] = (survival, growth, as_fitted if growth_only else share)
        again[position] = replace(curve, steps=steps)
    spreads = fit_spreads(lines, again)
    return {at: replace(curve, spreads=spreads.get(at, ())) for at, curve in again.items()}


def starting(history: History, model: Model, last: int, starters: Mapping[str, int]) -> list[Case]:
    """The starting quarterbacks of every season before `last`, with the seasons to it alone."""
    return [
        case
        for season in range(FIRST_SEASON + 1, last)
        for case in value(history, season, model, {QB: starters[QB]}, until=last)
        if case.rank < 1
    ]


def with_factor(
    cases: Sequence[Case], model: Model, did: Did, edges: Sequence[int] = (0,)
) -> Model:
    """A model with what it says of the starting quarterbacks in `cases` put right in total,
    apart for those from each age in `edges` on."""
    found = {}
    for edge, top in zip(edges, (*edges[1:], 99), strict=True):
        group = [case for case in cases if edge <= case.age < top]
        found[edge] = sum(map(did, group)) / sum(case.said for case in group)
    return replace(model, factor=found)


def with_spread(history: History, model: Model, last: int, starters: Mapping[str, int]) -> Model:
    """Quarterbacks' spread made wider or narrower by one share, so that the starters' total over
    each season's own replacement player comes out right on the seasons to `last`."""
    low, high, curve = 0.2, 3.0, model.curves[QB]
    tried = model
    for _ in range(20):
        share = (low + high) / 2
        wider = replace(curve, spreads=tuple(share * one for one in curve.spreads))
        tried = replace(model, curves={**model.curves, QB: wider})
        cases = starting(history, tried, last, starters)
        short = sum(case.said for case in cases) < sum(case.end for case in cases)
        low, high = (share, high) if short else (low, share)
    return tried


def corrections(history: History, last: int, starters: Mapping[str, int]) -> list[Model]:
    """Each way of correcting quarterbacks' later values, fitted on the seasons to `last`, and
    the way in use first."""
    now = fitted(history, last)
    as_is = Model("As it is", now)
    cases = starting(history, as_is, last, starters)

    def quarterbacks(name: str, found: Mapping[str, AgeCurve]) -> Model:
        return Model(name, {**now, QB: found[QB]})

    return [
        as_is,
        replace(with_factor(cases, as_is, fixed), name="One factor, by fixed"),
        replace(with_factor(cases, as_is, end), name="One factor, by end"),
        replace(with_factor(cases, as_is, end, (0, AGEING)), name=f"Two, from {AGEING} on apart"),
        replace(with_spread(history, as_is, last, starters), name="Wider spread"),
        quarterbacks("Growth by games played", by_games(history, last, growth_only=True)),
        quarterbacks("Growth and games by games", by_games(history, last)),
        quarterbacks("Curve on one level", on_one_level(history, last)),
    ]


def before_each(history: History, starters: Mapping[str, int]) -> dict[str, list[Case]]:
    """Everyone valued in 2010 to 2020 by the corrections that the owner is asked about, each
    fitted before the season it values, and by the way in use first."""
    found: defaultdict[str, list[Case]] = defaultdict(list)
    for season in (*EARLIER, *HELD_OUT):
        as_is = Model("As it is", fitted(history, season - 1))
        factor = with_factor(starting(history, as_is, season - 1, starters), as_is, end)
        again = by_games(history, season - 1)
        for model in (
            as_is,
            replace(factor, name="One factor, by end"),
            Model("Growth and games by games", {**as_is.curves, QB: again[QB]}),
            Model("The same, every position", again),
        ):
            found[model.name] += value(history, season, model, starters)
    return found


# ---------------------------------------------------------------- what a model is judged by


def order(cases: Sequence[Case], did: Did) -> float:
    """Of two players at one position in one season who did not add the same, how often the one
    said to add more did. Two said to add the same count half."""
    pools: defaultdict[tuple[int, str], list[Case]] = defaultdict(list)
    for case in cases:
        pools[(case.season, case.position)].append(case)
    right = count = 0.0
    for pool in pools.values():
        for first, second in combinations(pool, 2):
            came = did(first) - did(second)
            if came:
                edge = (first.said - second.said) * came
                right += 1.0 if edge > 0 else 0.5 if edge == 0 else 0.0
                count += 1
    return right / count


def root_miss(cases: Sequence[Case], did: Did) -> float:
    """The root of the mean square miss, which does not favour saying little as the average
    does."""
    return math.sqrt(mean((case.said - did(case)) ** 2 for case in cases))


def more_missed(cases: Sequence[Case], base: Sequence[Case], did: Did) -> tuple[float, float]:
    """The range of how much larger the root miss is than `base`'s on the same players, drawing
    players and seasons again."""
    squares = {
        (case.player_id, case.season): ((case.said - did(case)) ** 2, (was.said - did(was)) ** 2)
        for case, was in zip(cases, base, strict=True)
    }
    return middle(
        math.sqrt(new / count) - math.sqrt(old / count)
        for new, old, count in drawn(squares, "both")
    )


@dataclass(frozen=True)
class Call:
    """One player said to add more than another of the same season."""

    edge: float
    came: float
    first: Case
    second: Case


def stash_calls(cases: Sequence[Case], did: Did) -> list[Call]:
    """The pairs `backtest_stash.py` counts: a free agent from the second half of the starters
    against anyone from there to twice the starters, at one position."""
    pools: defaultdict[tuple[int, str], list[Case]] = defaultdict(list)
    for case in cases:
        if case.rank >= BANDS[1][0]:
            pools[(case.season, case.position)].append(case)
    return [
        Call(target.said - drop.said, did(target) - did(drop), target, drop)
        for pool in pools.values()
        for target in pool
        for drop in pool
        if target.rank < 1 and target is not drop and target.said > drop.said
    ]


def trade_calls(cases: Sequence[Case], did: Did) -> list[Call]:
    """Every starting quarterback against every starter at another position that season, the one
    said to add more first."""
    seasons: defaultdict[int, list[Case]] = defaultdict(list)
    for case in cases:
        if case.rank < 1:
            seasons[case.season].append(case)
    calls = []
    for pool in seasons.values():
        for quarterback in (case for case in pool if case.position == QB):
            for other in (case for case in pool if case.position != QB):
                swap = quarterback.said < other.said
                first, second = (other, quarterback) if swap else (quarterback, other)
                edge, came = first.said - second.said, did(first) - did(second)
                calls.append(Call(edge, came, first, second))
    return calls


CALLS = {"stashes": stash_calls, "trades": trade_calls}


def paid(calls: Sequence[Call], count: int) -> tuple[float, float]:
    """Of the `count` calls with the largest edges, the share that paid off and the share with a
    quarterback first."""
    best = sorted(calls, key=lambda call: -call.edge)[:count]
    return mean(call.came > 0 for call in best), mean(call.first.position == QB for call in best)


def even_trades(cases: Sequence[Case], did: Did) -> Groups:
    """What each starting quarterback added less what the starters at other positions said to
    add within the tool's margin of him did, summed, and how many they are."""
    found: defaultdict[Key, tuple[float, float]] = defaultdict(lambda: (0.0, 0.0))
    for call in trade_calls(cases, did):
        if call.edge < MARGIN:
            ahead = call.first.position == QB
            quarterback = call.first if ahead else call.second
            key = (quarterback.player_id, quarterback.season)
            total, count = found[key]
            found[key] = (total + (call.came if ahead else -call.came), count + 1)
    return found


def pick_scale(
    lines: rookie_picks.History, model: Model, starters: Mapping[str, int]
) -> rookie_picks.Scale:
    """The scale a rookie pick's worth is read off, as `rookie_picks.py` fits it on every season,
    with the players' later values from `model`."""
    valued = []
    for season in range(FIRST_SEASON + 1, LAST_SEASON):
        for position, count in starters.items():
            pool = sorted(
                ((lines.rate(line), line) for line in lines.by_season[(season, position)]),
                key=lambda item: (-item[0], item[1].player_id),
            )
            for rate, line in pool[: 2 * count]:
                worth = model.worth(position, rate, line.age, pool[count][0], season, None)
                added = tuple(
                    lines.added(line.player_id, after, position, count)
                    for after in range(season + 1, LAST_SEASON + 1)
                )
                valued.append(rookie_picks.Valued(season, position, worth, added))
    return rookie_picks.fit_scale(valued)


def pick_values(scale: rookie_picks.Scale, starters: Mapping[str, int]) -> list[float]:
    """What `PICKS` are worth as a later value, on a scale."""
    found = RookieFit(fitted_rookies().positions, {sum(starters.values()): scale})
    worths = pick_worths(PICKS, rookie_picks.replacements(starters), found)
    return [worths[pick].later for pick in PICKS]


# ---------------------------------------------------------------- the report

HEADER = f"  {'':24} {'n':>4} {'men':>4}  {'Said':>6}  {'Fixed':>6}  {'Own':>6}  {'End':>6}"


def row(name: str, cases: Sequence[Case]) -> str:
    return (
        f"  {name:24} {len(cases):4} {len({case.player_id for case in cases}):4}"
        f"  {mean(case.said for case in cases):6.1f}  {mean(case.fixed for case in cases):6.1f}"
        f"  {mean(case.own for case in cases):6.1f}  {mean(case.end for case in cases):6.1f}"
    )


def report_parts(name: str, cases: Sequence[Case], *, ranges: bool = True) -> None:
    told = "  ".join(f"{part} {amount:+.1f}" for part, amount in parts(cases).items())
    print(
        f"  {name}, the parts: said {mean(case.said for case in cases):.1f}  {told}"
        f"  = fixed {mean(case.fixed for case in cases):.1f}"
    )
    if ranges:
        print(f"    their ranges, both: {part_ranges(cases)}")


def report_ranges(name: str, cases: Sequence[Case]) -> None:
    for yardstick, did in YARDSTICKS.items():
        found = gaps(cases, did)
        print(
            f"  {name}, {yardstick} less said {mean(gap for (gap,) in found.values()):+.1f}"
            f" ({shown(found, _average)}); three men added {most_by_three(cases, did):.0%}"
        )


def report_recorded(history: History) -> None:
    """The top half of the starters over every season `backtest_stash.py` values quarterbacks in.
    The figure on record is the first row, in the league of 12 teams."""
    before = {season: Model("", fitted(history, season - 1)) for season in (*EARLIER, *HELD_OUT)}
    for name, starters in LEAGUES.items():
        print(f"\nQB top half, curves fitted before each season: {name}\n{HEADER}")
        cases = [
            case
            for season in before
            for case in band(value(history, season, before[season], starters), 0)
        ]
        earlier = [case for case in cases if case.season in EARLIER]
        for title, group in (
            ("2010-2020", cases),
            ("2010-2015", earlier),
            ("2016-2020", [case for case in cases if case.season in HELD_OUT]),
        ):
            print(row(title, group))
        for title, group in (("2010-2020", cases), ("2010-2015", earlier)):
            report_ranges(title, group)
            report_parts(title, group)
        by_season = {
            season: mean(case.fixed - case.said for case in cases if case.season == season)
            for season in before
        }
        told = ", ".join(f"{season} {gap:+.0f}" for season, gap in by_season.items())
        print(f"  Fixed less said, by season valued: {told}")
        first = EARLIER[:2]
        shares = [
            f"{yardstick} {share_of_gap(cases, did, first):.0%}"
            for yardstick, did in YARDSTICKS.items()
        ]
        print(f"  Of the gap, {first[0]} and {first[-1]} hold: {', '.join(shares)}")
        report_ranges("The seasons after", [case for case in cases if case.season not in first])


def report_levels(history: History) -> None:
    """The replacement player's points a game, and how far a season's scoring carries over."""
    spans = ((2006, 2010), (2011, 2015), (2016, 2020), (2021, 2025))
    heads = "".join(f"{f'{first}-{last}':>15}" for first, last in spans)
    print(f"\nThe replacement player's points a game, 12 teams: own, then end\n  {'':2}{heads}")
    for position, starters in LEAGUES[TWELVE_TEAMS].items():
        cells = []
        for first, last in spans:
            seasons = range(first, last + 1)
            own = mean(history.level(position, season, starters) for season in seasons)
            over = mean(history.end(position, season, starters) for season in seasons)
            cells.append(f"{f'{own:.1f} {over:.1f}':>15}")
        print(f"  {position}{''.join(cells)}")
    print(
        f"\nNext season's points a game over this season's, to {FIT_LAST}: with every player alike"
        " as the tool\nhas it, then by the games he played in both"
    )
    for position in POSITIONS:
        alike, weighted, _ = yearly_step(history, FIT_LAST, position)
        print(f"  {position}  {alike:.3f}  {weighted:.3f}")


def report_gap(name: str, cases: Sequence[Case]) -> None:
    """What was said and added by rank and by age, with the parts, the ranges and the trades
    behind the quarterbacks' gap."""
    print(f"\n{name}, 2016-2020 held out, curves fitted to {FIT_LAST}\n{HEADER}")
    for position in POSITIONS:
        for number, (_, _, title) in enumerate(BANDS):
            print(row(f"{position} {title}", band(cases, number, position)))
        for youngest, oldest, title in AGES:
            group = [
                case
                for case in cases
                if case.position == position and case.rank < 1 and youngest <= case.age <= oldest
            ]
            if group:
                print(row(f"{position} starters {title}", group))
    for position in POSITIONS:
        report_parts(f"{position} top half", band(cases, 0, position), ranges=position == QB)
    report_main_ranges(cases)


def report_main_ranges(cases: Sequence[Case]) -> None:
    """The ranges of the top half at each position, then of the other quarterbacks who start and
    of the trades for one."""
    for position in POSITIONS:
        report_ranges(f"{position} top half", band(cases, 0, position))
    report_ranges("QB the rest", band(cases, 1))
    old = [case for case in cases if case.position == QB and case.rank < 1 and case.age >= AGEING]
    report_ranges(f"QB starters {AGEING} on", old)
    for yardstick, did in YARDSTICKS.items():
        groups = even_trades(cases, did)
        total, count = (sum(column) for column in zip(*groups.values(), strict=True))
        print(
            f"  A starting QB less a starter elsewhere said to add within {MARGIN:.0f} of him, "
            f"{yardstick}: {total / count:+.1f} over {count:.0f} pairs"
            f" ({shown(groups, lambda sums: sums[0] / sums[1])})"
        )


def report_window(history: History, model: Model, starters: Mapping[str, int]) -> None:
    """The top half at each position over three seasons, which lets two more be valued."""
    ahead, last = 3, LAST_SEASON - 3
    cases = [
        case
        for season in range(HELD_OUT[0], last + 1)
        for case in value(history, season, model, starters, ahead)
    ]
    print(f"  Over {ahead} seasons, valued 2016-{last}")
    for position in POSITIONS:
        print(row(f"{position} top half", band(cases, 0, position)))
    report_ranges("QB top half", band(cases, 0))


def report_in_use(name: str, history: History, starters: Mapping[str, int]) -> None:
    """The same of the curves the tool uses, which is what leaving them alone costs."""
    model = Model("", fitted_curves())
    cases = held_out(history, model, starters)
    print(f"\n{name}, 2016-2020, the curves in use, which have seen those seasons\n{HEADER}")
    for position in POSITIONS:
        print(row(f"{position} top half", band(cases, 0, position)))
    report_main_ranges(cases)
    report_window(history, model, starters)


def report_corrections(history: History, tried_on: History, starters: Mapping[str, int]) -> None:
    """What each correction does to the quarterbacks, the calls and the rookie picks."""
    models = corrections(history, FIT_LAST, starters)
    for model in models:
        if model.factor:
            told = ", ".join(f"{share:.2f} from {age}" for age, share in model.factor.items())
            print(f"  {model.name}: {told}")
    report_tried({model.name: held_out(tried_on, model, starters) for model in models})
    report_picks(history, models, starters)
    report_elsewhere(history, tried_on, starters)


def report_tried(found: Mapping[str, Sequence[Case]]) -> None:
    """What each way of valuing does to the quarterbacks and the calls, beside the first."""
    tried = list(found.values())
    there = [[case for case in cases if case.position == QB] for cases in tried]
    for number, (_, _, title) in enumerate(BANDS):
        group = band(there[0], number)
        added = ", ".join(f"{name} {mean(map(did, group)):.0f}" for name, did in YARDSTICKS.items())
        print(f"  Added, {title}: {added}")
    counts = {
        kind: sum(call.edge >= MARGIN for call in calls(tried[0], fixed))
        for kind, calls in CALLS.items()
    }
    for yardstick, did in YARDSTICKS.items():
        print(
            f"\n  By {yardstick}. Said: by rank. Root: the root of the mean square miss, and how"
            f"\n  much more it is, both drawn. Calls: of the {counts['stashes']} stashes and"
            f" {counts['trades']} trades with the\n  largest edges, those that paid off, and the"
            " trades with a quarterback first"
        )
        for name, cases, quarterbacks in zip(found, tried, there, strict=True):
            said = [mean(case.said for case in band(quarterbacks, number)) for number in range(3)]
            low, high = more_missed(quarterbacks, there[0], did)
            stashes, _ = paid(stash_calls(cases, did), counts["stashes"])
            trades, first = paid(trade_calls(cases, did), counts["trades"])
            print(
                f"  {name:25} said {said[0]:4.0f} {said[1]:4.0f} {said[2]:4.0f}  root "
                f"{root_miss(quarterbacks, did):5.1f} ({low:+.0f} to {high:+.0f})  order "
                f"{order(quarterbacks, did):.1%}  stashes {stashes:.1%}  trades {trades:.1%}"
                f" ({first:.0%})"
            )


def report_picks(history: History, models: Sequence[Model], starters: Mapping[str, int]) -> None:
    lines = rookie_picks.History(history.past.lines)
    print(f"\n  A rookie pick as a later value, picks {', '.join(map(str, PICKS))}")
    now = pick_scale(lines, Model("", fitted(history, LAST_SEASON)), starters)
    same = [tuple(round(one, 1) for one in point) for point in now] == [
        tuple(point) for point in FITTED_SCALES[sum(starters.values())]
    ]
    scales = {model.name: pick_scale(lines, model, starters) for model in models}
    for name, scale in {"In use, fitted to 2025": now, **scales}.items():
        told = " ".join(f"{one:4.0f}" for one in pick_values(scale, starters))
        print(f"  {name:25} {told}")
    print(f"  The first is the scale in `rookies.py`: {'yes' if same else 'no'}")


def report_elsewhere(history: History, tried_on: History, starters: Mapping[str, int]) -> None:
    """What the changes to the curves would do if every position had them."""
    now = fitted(history, FIT_LAST)
    models = (
        Model("As it is", now),
        Model("Growth by games played", by_games(history, FIT_LAST, growth_only=True)),
        Model("Growth and games by games", by_games(history, FIT_LAST)),
        Model("Curve on one level", on_one_level(history, FIT_LAST)),
    )
    tried = [held_out(tried_on, model, starters) for model in models]
    print("\n  The changes to the curves at every position: said by rank, (fixed), root, order")
    for model, cases in zip(models, tried, strict=True):
        for position in POSITIONS:
            there = [case for case in cases if case.position == position]
            bands = [band(there, number, position) for number in range(len(BANDS))]
            base = [case for case in tried[0] if case.position == position]
            low, high = more_missed(there, base, fixed)
            print(
                f"  {model.name:25} {position}  "
                + " ".join(f"{mean(case.said for case in group):4.0f}" for group in bands)
                + f"  ({', '.join(f'{mean(map(fixed, group)):.0f}' for group in bands)})"
                f"  {root_miss(there, fixed):5.1f} ({low:+.1f} to {high:+.1f})"
                f"  {order(there, fixed):.1%}"
            )
        told = []
        for kind, calls in CALLS.items():
            count = sum(call.edge >= MARGIN for call in calls(tried[0], fixed))
            told.append(f"{kind} {paid(calls(cases, fixed), count)[0]:.1%} of {count}")
        print(f"  {model.name:25} paid off: {', '.join(told)}")


# ---------------------------------------------------------------- the draft board


class InGames(draft_forecast.Seasons):
    """The same seasons, with what a player added counted in the games he played."""

    def added(self, player_id: str, season: int, position: str, starters: int) -> float:
        did = self.of(player_id, season)
        if did is None:
            return 0.0
        return over(did.points, did.games, self.replacement(season, position, starters))


@dataclass(frozen=True)
class Drafted:
    """A quarterback before a season, as the draft board and the values have him."""

    player_id: str
    season: int
    # Whether he is among the players with the most later value on the board, as many as five
    # rounds pick, and whether he is in the top half of the starters by last season's rate.
    picked: bool
    top_half: bool
    # What the board says he adds in the five seasons after this one, and the values.
    board: float
    values: float
    # What the board would say with its later seasons fitted in the games played.
    refit: float
    # What he added over each season's own replacement player, by the board's count, which has
    # nothing for a missed game, and in the games he played, and over the fixed one in those.
    did: float
    own: float
    fixed: float


def draft(
    past: draft_forecast.History, history: History, model: Model, season: int
) -> dict[str, list[Drafted]]:
    """The quarterbacks of one draft in each league, by fits on the seasons before it alone."""
    fits = draft_forecast.fit_all(past, season - 1)
    in_games = replace(past, seasons=InGames(past.seasons.played, past.seasons.fullbacks))
    refit = replace(fits[QB], later=draft_forecast.fit_later(in_games, QB, fits, season - 1))
    starts = draft_forecast.with_places(past.starts[season], past.charts[season], fits)
    later = range(season + 1, season + AHEAD + 1)
    found: dict[str, list[Drafted]] = {}
    for name in LEAGUES:
        teams, starters = draft_forecast.LEAGUES[name]
        count = starters[QB]
        board = {}
        for one in starts:
            at = one.candidate.position
            points = fits[at].points(one.candidate)
            added = fits[at].added_later(points, one.candidate, starters[at])
            board[one.player_id] = sum(added)
        picks = draft_forecast.STARTUP_ROUNDS * teams
        picked = sorted(board, key=lambda key: (-board[key], key))[:picks]
        quarterbacks = [one for one in starts if one.candidate.position == QB]
        rates = {one.player_id: draft_forecast.rate_now(one) for one in quarterbacks}
        level = sorted(rates.values(), reverse=True)[count]
        was = history.end(QB, season - 1, count)
        rostered = [one.player_id for one in quarterbacks if one.rostered]
        top_half = sorted(rostered, key=lambda key: -rates[key])[: count // 2]
        found[name] = []
        for one in quarterbacks:
            key = one.player_id
            lines = [line for year in later if (line := history.by_player.get((key, year)))]
            own = sum(
                over(line.points, line.games, history.end(QB, line.season, count)) for line in lines
            )
            age = int(one.candidate.age)
            found[name].append(
                Drafted(
                    key,
                    season,
                    key in picked,
                    key in top_half,
                    board[key],
                    model.worth(QB, rates[key], age, level, season, AHEAD),
                    sum(refit.added_later(refit.points(one.candidate), one.candidate, count)),
                    sum(past.seasons.added(key, year, QB, count) for year in later),
                    own,
                    sum(over(line.points, line.games, was) for line in lines),
                )
            )
    return found


def report_board(history: History, cache_dir: Path) -> None:
    """The draft board's later seasons and the values' on the same quarterbacks, both as they
    stood before the season drafted for."""
    past = draft_forecast.load(FIRST_SEASON, LAST_SEASON, cache_dir)
    models = [Model("", fitted(history, season - 1)) for season in DRAFTS]
    with ProcessPoolExecutor(WORKERS) as pool:
        count = len(DRAFTS)
        drafts = list(pool.map(draft, [past] * count, [history] * count, models, DRAFTS))
    print(
        f"\nThe draft board's five seasons and the values', drafts of {DRAFTS[0]} to {DRAFTS[-1]}."
        "\nDid, by the board: over each season's own, nothing for a missed game. In games: the same"
        "\nin the games played. Refit: the board's, fitted on that. Fixed: in those games too, over"
        "\nthe replacement player before the draft"
    )
    for name in LEAGUES:
        rows = [one for found in drafts for one in found[name]]
        print(f"{name}\n  {'':29}   n  men  Board   Did  Refit  In games  Values  Fixed")
        for title, group in (
            ("The board's first five rounds", [one for one in rows if one.picked]),
            ("Top half by last season", [one for one in rows if one.top_half]),
        ):
            figures = [
                mean(amounts)
                for amounts in zip(
                    *(
                        (one.board, one.did, one.refit, one.own, one.values, one.fixed)
                        for one in group
                    ),
                    strict=True,
                )
            ]
            print(
                f"  {title:29} {len(group):3} {len({one.player_id for one in group}):4}"
                "  {:5.0f} {:5.0f}  {:5.0f}  {:8.0f}  {:6.0f}  {:5.0f}".format(*figures)
            )
            keys = [(one.player_id, one.season) for one in group]
            for told, missed in (
                ("did less the board's figure", [one.did - one.board for one in group]),
                ("in games less the refit's", [one.own - one.refit for one in group]),
            ):
                sums = {key: (amount,) for key, amount in zip(keys, missed, strict=True)}
                print(f"    {told}: {shown(sums, _average)}")


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--week", type=int, default=8, help="the week the players are valued at")
    parser.add_argument(
        "--rate",
        choices=("season", "usage"),
        default="season",
        help="the season-long rate, or the usage model's, which the tool starts from",
    )
    only = parser.add_mutually_exclusive_group()
    only.add_argument("--corrections", action="store_true", help="what each correction would do")
    only.add_argument("--draft-board", action="store_true", help="the draft board beside it")
    parser.add_argument("--cache-dir", type=Path, help="where nflverse's files are kept")
    args = parser.parse_args(argv)
    if args.draft_board and args.rate == "usage":
        parser.error("--draft-board values from last season's rate, so it takes no --rate usage")
    cache_dir = args.cache_dir or load_settings().cache_dir / "nflverse"
    history = load(cache_dir, args.week)
    valued = from_usage(history, args.week, cache_dir) if args.rate == "usage" else history
    rate = "the usage model's rate" if args.rate == "usage" else "the season-long rate"
    print(
        f"Valued at week {args.week} from {rate}, five seasons on, half a point a catch. n:"
        " player-seasons. men: players."
    )
    if args.draft_board:
        report_board(history, cache_dir)
    elif args.corrections:
        for name, starters in LEAGUES.items():
            print(f"\nCorrections fitted on the seasons to {FIT_LAST}, tried on 2016-2020: {name}")
            report_corrections(history, valued, starters)
            if args.rate == "season":
                print(f"\nEach fitted before the season it is tried on, 2010-2020: {name}")
                report_tried(before_each(history, starters))
    else:
        if args.rate == "season":
            report_recorded(history)
            report_levels(history)
        model = Model("", fitted(history, FIT_LAST))
        for name, starters in LEAGUES.items():
            report_gap(name, held_out(valued, model, starters))
            report_window(valued, model, starters)
        for name, starters in LEAGUES.items():
            report_in_use(name, valued, starters)
    print("\nStatistics: nflverse (CC BY 4.0).")


if __name__ == "__main__":
    main()
