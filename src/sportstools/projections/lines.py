"""Week-1 projections from betting lines, for the players the projections leave out (#75).

In week 1 of a season, a player the projections have no game of from this season or last,
such as a rookie, has no projection. Where books price him for his first game, this turns
his lines into an expected stat line in Sleeper's stat names, which each league then scores
under its own weights. `line_source.py` decides who gets one and when; this only converts.

- Each book is read on its own. A line with both sides priced has the margin taken off by
  the power method, at the book's point nearest even. A book that prices one side alone is
  skipped, apart from a Yes alone on an anytime touchdown, which is read with an exponent
  fitted for that book (`yes_only_exponents`). The player's figure is the median over the
  books, so with three books or more one cannot move it alone.
- A yards line is read as the middle of his outcomes, moved by its price, and his mean is
  that middle plus the usual gap between a player's mean and median. A receiver's or tight
  end's rushing line has no shape measured, so it is his middle whatever its price.
- Catches and passing touchdowns are read as Poisson counts. Rushing and receiving
  touchdowns come from the chance of an anytime touchdown.
- A kicker's line is read as his middle outcome, moved by its price, with an offset that
  falls as the line rises.
- Every other statistic is his position's average game, scaled to the volume his lines give
  him, so each league's own scoring finds every statistic it scores.

The owner approved projecting these players, and no others, from the lines on their week-1
game in these seven markets. Scaling a kicker's line to each league's scoring is Claude's
method, given with the question on adding kickers, which the owner answered "A"; it said
past seasons, and last season, the one a week-1 dataset holds, is what it uses. How each
line is read is Claude's choice too. The shapes are how a player's games spread around his
own season, measured on nflverse's results by `scripts/week_one_lines.py`, not how a book's
line for one game turns out, and none of this has been checked on how such players went on
to score, because past player lines are sold only on paid plans. The prices are to be The
Odds API's, read one game at a time by a command still to come, kept in the data directory
outside the repository and never passed on.
"""

import math
import statistics
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from itertools import pairwise

from sportstools.odds.maths import fair_probabilities
from sportstools.projections.base import LineBasis, TouchdownsFrom
from sportstools.projections.nflverse import POSITION_NAMES

# The Odds API's player markets that are read, in this order.
PASSING_YARDS = "player_pass_yds"
PASSING_TDS = "player_pass_tds"
RUSHING_YARDS = "player_rush_yds"
RECEPTIONS = "player_receptions"
RECEIVING_YARDS = "player_reception_yds"
ANYTIME_TD = "player_anytime_td"
KICKING_POINTS = "player_kicking_points"
MARKETS = (
    PASSING_YARDS,
    PASSING_TDS,
    RUSHING_YARDS,
    RECEPTIONS,
    RECEIVING_YARDS,
    ANYTIME_TD,
    KICKING_POINTS,
)

QB, RB, WR, TE, K = "QB", "RB", "WR", "TE", "K"
SKILL_POSITIONS = frozenset({QB, RB, WR, TE})

# The positions each market's lines are about. A line on another position is not read.
MARKET_POSITIONS: Mapping[str, frozenset[str]] = {
    PASSING_YARDS: frozenset({QB}),
    PASSING_TDS: frozenset({QB}),
    RUSHING_YARDS: SKILL_POSITIONS,
    RECEPTIONS: frozenset({RB, WR, TE}),
    RECEIVING_YARDS: frozenset({RB, WR, TE}),
    ANYTIME_TD: SKILL_POSITIONS,
    KICKING_POINTS: frozenset({K}),
}

# The Sleeper statistic each market prices, for the ones that price one.
MARKET_STATS: Mapping[str, str] = {
    PASSING_YARDS: "pass_yd",
    PASSING_TDS: "pass_td",
    RUSHING_YARDS: "rush_yd",
    RECEPTIONS: "rec",
    RECEIVING_YARDS: "rec_yd",
}
YARDS_MARKETS = (PASSING_YARDS, RUSHING_YARDS, RECEIVING_YARDS)

# The outcomes' names, compared without case.
OVER, UNDER, YES, NO = "over", "under", "yes", "no"

# The percentiles of a player's games the yards shapes are measured at.
QUANTILES = (0.40, 0.45, 0.50, 0.55, 0.60)

# Each yards statistic's shape at each position: a game's yards over the median of the
# player's season, at each of `QUANTILES`. A line priced at a fair 55% over sits at the 45th
# percentile of his games, so his median is the line over the shape there. Measured on
# nflverse's 2013 to 2026 regular seasons, in the seasons of 8 games or more a player had
# in the role, which is his rank by share of his team's snaps in its game before: the main
# quarterback, the main running back, the three main receivers and the main tight end. The
# main back's shape serves every back, though a second back's games spread more. Measured by
# `scripts/week_one_lines.py` on 2026-12-24, which prints each as "shape" under "Yards".
YARD_SHAPES: Mapping[tuple[str, str], tuple[float, ...]] = {
    ("pass_yd", QB): (0.95, 0.98, 1.00, 1.02, 1.05),
    ("rush_yd", QB): (0.79, 0.93, 1.00, 1.05, 1.19),
    ("rush_yd", RB): (0.90, 0.97, 1.00, 1.03, 1.10),
    ("rec_yd", WR): (0.87, 0.96, 1.00, 1.04, 1.12),
    ("rec_yd", TE): (0.86, 0.95, 1.00, 1.04, 1.13),
    ("rec_yd", RB): (0.82, 0.94, 1.00, 1.06, 1.18),
}

# What a player's mean yards a game run above his median, in yards, in the same roles and
# seasons: measured in each half of a season of 12 games or more, by alternate games. A
# fixed gap fits better than a ratio, since a receiver's runs about the same whatever his
# median. Measured by `scripts/week_one_lines.py` on 2026-12-24, which prints each as "mean
# less median" under "Yards".
YARD_OFFSETS: Mapping[tuple[str, str], float] = {
    ("pass_yd", QB): 1.5,
    ("rush_yd", QB): 2.2,
    ("rush_yd", RB): 3.4,
    ("rec_yd", WR): 4.3,
    ("rec_yd", TE): 3.3,
    ("rec_yd", RB): 3.1,
    # A main receiver's rushing, in the halves whose median rushing game was above 0: the
    # receivers a book would price on rushing. It has no shape measured, so the line is
    # taken as his median. No main tight end's half had a median above 0, so a tight end's
    # rushing line is read as his median with no gap.
    ("rush_yd", WR): 2.9,
}

# The fair chances a yards line is read at, held to the percentiles the shapes cover.
YARD_CHANCES = (0.40, 0.60)
# The fair chances a count is read at, so a lopsided price cannot ask for an extreme mean.
# A plain Poisson read of a catches line gives back a player's mean: 1.002 of it for the
# main receivers, 1.003 for main tight ends and 0.991 for main backs, over lines just above
# and just below the median of each of their seasons. A Poisson read of the chance of 1
# touchdown or more gave 0.97 to 1.04 of the mean for every role. Both are printed by
# `scripts/week_one_lines.py`, run on 2026-12-24, under "Catches" and "Rushing and receiving
# touchdowns", so neither is corrected.
COUNT_CHANCES = (0.05, 0.95)

# A Poisson read of passing touchdowns is divided by these, for a line of 0.5, one of 1.5,
# and one of 2.5 or more. A starting quarterback's touchdowns spread less than a Poisson
# count's, so read from his chance of 1 or more a Poisson gave 1.081 of his mean, and from
# his chance of 2 or more 1.049. From his chance of 3 or more it gave 0.975 over every
# quarterback, and 1.005 over those whose other games averaged 1.75 or more, the ones a line
# of 2.5 is for, so that line is read as it is. Printed by `scripts/week_one_lines.py`, run
# on 2026-12-24, under "Passing touchdowns".
PASSING_TDS_ONE = 1.08
PASSING_TDS_SEVERAL = 1.05
PASSING_TDS_MANY = 1.0

# The highest chance of an anytime touchdown read, so that a price near certain cannot give
# an expected count without limit: Claude's choice.
TOUCHDOWN_CAP = 0.95

# How a book's Yes-only touchdown prices are read: its chance is the implied chance raised
# to an exponent fitted for the book on the players another book prices both ways. The
# fit needs this many such players, and an exponent from 1 (no margin taken) to 1.5, or
# the book's Yes-only prices are not used. Claude's choices: in the 2026-12-23 test read,
# each of five such books' margins grew as its price lengthened, and exponents of 1.11 to
# 1.19 missed the fair chance by less than one ratio a book.
YES_ONLY_FEWEST = 5
YES_ONLY_EXPONENTS = (1.0, 1.5)

# A kicker's line is read as plain kicking points: 3 for a field goal and 1 for an extra
# point, which is what the market is taken to count. About this share of kickers' games
# fall on each whole point from 5 to 9: 0.081 to 0.106 of them from 2023 to 2026. So a fair
# chance 10 points from even moves the middle by a point. Printed by
# `scripts/week_one_lines.py`, run on 2026-12-24, under "Kickers".
KICK_DENSITY = 0.10
# What the line read so needs added to give a kicker's mean, which falls as the line rises:
# this much at a line of 7.5, and this much more for each point above it. Fitted on every
# kicker's season of 8 games or more from 2023 to 2026, read at each line from 4.5 to 10.5
# priced between 40% and 60% over at his own games. It leaves at most 0.13 at any line from
# 5.5 to 9.5, where one fixed offset left up to half a point. On 2013 to 2026 the slope was
# -0.23 and the level 0.04 lower. Printed by `scripts/week_one_lines.py`, run on 2026-12-24,
# under "Kickers" as "Offset".
KICK_OFFSET = 0.11
KICK_OFFSET_SLOPE = -0.21
KICK_CENTRE = 7.5
# The lines the offset holds for. A line beyond them takes the offset at the end: the
# measures at 4.5 and 10.5 rest on 15 and 10 kicker-seasons. When the median kicking line
# of a whole record falls outside them, the market is taken not to count what is assumed,
# and no kicker is projected.
KICK_LINES = (5.5, 9.5)
KICK_CHANCES = (0.40, 0.60)

# Each kicking statistic, which a kicker's line scales together.
KICKING_STATS = (
    "fgm",
    "fga",
    "fgmiss",
    "fgm_0_19",
    "fgm_20_29",
    "fgm_30_39",
    "fgm_40_49",
    "fgm_50_59",
    "fgm_60p",
    "fgm_50p",
    "fgm_yds",
    "xpm",
    "xpa",
    "xpmiss",
)


@dataclass(frozen=True)
class Family:
    """One way a player earns statistics, scaled together."""

    name: str
    # The statistic its line prices, which the others are scaled by.
    yards: str
    # Its touchdowns, which the anytime-touchdown chance shares out.
    touchdowns: str
    # Its other statistics.
    others: tuple[str, ...]


PASSING = Family(
    "passing",
    "pass_yd",
    "pass_td",
    ("pass_att", "pass_cmp", "pass_int", "pass_sack", "pass_fd", "pass_2pt"),
)
RUSHING = Family("rushing", "rush_yd", "rush_td", ("rush_att", "rush_fd", "rush_2pt"))
RECEIVING = Family("receiving", "rec_yd", "rec_td", ("rec_tgt", "rec", "rec_fd", "rec_2pt"))
FAMILIES = (PASSING, RUSHING, RECEIVING)
# Fumbles, which come with every touch, so they scale with all of a player's volume.
FUMBLES = ("fum", "fum_lost")


@dataclass(frozen=True)
class Side:
    """One side of a player's line at one book."""

    # "Over", "Under", "Yes" or "No".
    name: str
    # Decimal odds.
    price: float
    # The line, for an over or an under.
    point: float | None = None


@dataclass(frozen=True)
class BookLine:
    """One book's prices for one player in one market."""

    book: str
    sides: tuple[Side, ...]
    # When the book last changed them. None when not known.
    updated: datetime | None = None


@dataclass(frozen=True)
class MarketLines:
    """A player's prices in one market, from the latest read that returned the market."""

    read_at: datetime
    books: tuple[BookLine, ...]
    # Whether that read found him listed questionable.
    questionable: bool = False


@dataclass(frozen=True)
class PlayerLines:
    """Every price there is for one player's game."""

    player_id: str
    # His position at Sleeper when he was matched.
    position: str
    markets: Mapping[str, MarketLines]


@dataclass(frozen=True)
class Converted:
    """A player's expected stat line from his lines, and what it rests on."""

    stats: Mapping[str, float]
    basis: LineBasis


@dataclass(frozen=True)
class NotConverted:
    """Why a player's lines give no projection."""

    reason: str


@dataclass(frozen=True)
class TouchdownExponent:
    """How one book's Yes-only anytime-touchdown prices are read: see `yes_only_exponents`."""

    # The players the book priced Yes alone whom another book priced both ways.
    shared: int
    # The exponent fitted on them. None with no such player.
    exponent: float | None

    @property
    def usable(self) -> bool:
        low, high = YES_ONLY_EXPONENTS
        return (
            self.shared >= YES_ONLY_FEWEST
            and self.exponent is not None
            and low <= self.exponent <= high
        )


def _clamp(value: float, limits: tuple[float, float]) -> float:
    return min(max(value, limits[0]), limits[1])


def poisson_at_least(mean: float, count: int) -> float:
    """The chance a Poisson count with this mean is `count` or more."""
    term = math.exp(-mean)
    below = 0.0
    for number in range(count):
        below += term
        term *= mean / (number + 1)
    return max(1.0 - below, 0.0)


def poisson_mean(count: int, chance: float) -> float:
    """The Poisson mean that gives `chance` of a count of `count` or more, which is 1 or more."""
    low, high = 0.0, max(2.0 * count, 1.0)
    while poisson_at_least(high, count) < chance:
        low, high = high, 2.0 * high
    for _ in range(100):
        middle = (low + high) / 2.0
        if poisson_at_least(middle, count) < chance:
            low = middle
        else:
            high = middle
    return (low + high) / 2.0


def _sides(book: BookLine) -> dict[float | None, dict[str, float]]:
    """The book's prices by point and by side, the first of each."""
    found: dict[float | None, dict[str, float]] = {}
    for side in book.sides:
        found.setdefault(side.point, {}).setdefault(side.name.casefold(), side.price)
    return found


def two_sided(book: BookLine, first: str, second: str) -> tuple[float | None, float] | None:
    """The book's fair chance of `first`, by the power method, and its point. Of two points
    with both sides priced, the one nearer even. None when no point has both sides."""
    found = [
        (point, fair_probabilities([prices[first], prices[second]], "power")[0])
        for point, prices in _sides(book).items()
        if first in prices and second in prices
    ]
    return min(found, key=lambda each: abs(each[1] - 0.5), default=None)


def yes_alone(book: BookLine) -> float | None:
    """The price of a Yes the book offers with no No beside it. None otherwise."""
    names = {side.name.casefold() for side in book.sides}
    if YES not in names or NO in names:
        return None
    return next(side.price for side in book.sides if side.name.casefold() == YES)


def yes_only_exponents(players: Iterable[Sequence[BookLine]]) -> dict[str, TouchdownExponent]:
    """The exponent each book's Yes-only anytime-touchdown prices are read with, by book.

    Each item is one player's anytime-touchdown prices, a book each. A book that prices a
    player Yes alone, where another prices him both ways, gives a pair: its implied chance
    i and the median f of the other books' fair chances. Its exponent k makes i ** k come
    nearest f over all its pairs, by least squares on their logs: the sum of ln f ln i
    over the sum of (ln i) squared. A power takes more of the margin off a long price than
    off a short one, as such books put it there.
    """
    pairs: dict[str, list[tuple[float, float]]] = {}
    for books in players:
        both = [read[1] for line in books if (read := two_sided(line, YES, NO)) is not None]
        if not both:
            continue
        fair = statistics.median(both)
        for line in books:
            price = yes_alone(line)
            if price is not None and price > 1.0 and 0.0 < fair < 1.0:
                pairs.setdefault(line.book, []).append((fair, 1.0 / price))
    exponents = {}
    for book, shared in pairs.items():
        squares = sum(math.log(implied) ** 2 for _, implied in shared)
        exponent = (
            sum(math.log(fair) * math.log(implied) for fair, implied in shared) / squares
            if squares > 0
            else None
        )
        exponents[book] = TouchdownExponent(len(shared), exponent)
    return exponents


def usable_exponents(found: Mapping[str, TouchdownExponent]) -> dict[str, float]:
    """The exponents that can be used, by book."""
    return {
        book: exponent.exponent
        for book, exponent in found.items()
        if exponent.usable and exponent.exponent is not None
    }


def _shape_at(shape: Sequence[float], quantile: float) -> float:
    """A shape between the percentiles it was measured at, in a straight line."""
    quantile = _clamp(quantile, (QUANTILES[0], QUANTILES[-1]))
    for (low, below), (high, above) in pairwise(zip(QUANTILES, shape, strict=True)):
        if quantile <= high:
            return below + (above - below) * (quantile - low) / (high - low)
    return shape[-1]


def kicking_offset(line: float) -> float:
    """What a kicking line read at its price needs added to give the kicker's mean."""
    return KICK_OFFSET + KICK_OFFSET_SLOPE * (_clamp(line, KICK_LINES) - KICK_CENTRE)


# A market's figure, and the books it was read from.
Reading = tuple[float, tuple[BookLine, ...]]


def _over_unders(lines: MarketLines) -> list[tuple[BookLine, float, float]]:
    """Each book that priced both sides of a line, with its point and its fair chance of the
    over."""
    found = []
    for book in lines.books:
        read = two_sided(book, OVER, UNDER)
        if read is not None and read[0] is not None and math.isfinite(read[0]) and read[0] >= 0:
            found.append((book, read[0], read[1]))
    return found


def _median(values: Sequence[tuple[BookLine, float]]) -> Reading | None:
    if not values:
        return None
    return statistics.median(value for _, value in values), tuple(book for book, _ in values)


def read_yards(lines: MarketLines, stat: str, position: str) -> Reading | None:
    """His mean yards: the median over books of each line moved by its price, plus the gap
    between a mean and a median. A line whose statistic and position have no shape in
    `YARD_SHAPES` is not moved by its price."""
    shape = YARD_SHAPES.get((stat, position))
    middles = [
        (book, point / _shape_at(shape, 1.0 - _clamp(chance, YARD_CHANCES)) if shape else point)
        for book, point, chance in _over_unders(lines)
    ]
    found = _median(middles)
    if found is None:
        return None
    return max(found[0] + YARD_OFFSETS.get((stat, position), 0.0), 0.0), found[1]


def read_count(lines: MarketLines, *, passing_touchdowns: bool = False) -> Reading | None:
    """His mean count, such as catches: the median over books of the Poisson mean that gives
    each line's chance of going over."""
    means = []
    for book, point, chance in _over_unders(lines):
        count = math.floor(point) + 1
        mean = poisson_mean(count, _clamp(chance, COUNT_CHANCES))
        if passing_touchdowns:
            mean /= {1: PASSING_TDS_ONE, 2: PASSING_TDS_SEVERAL}.get(count, PASSING_TDS_MANY)
        means.append((book, mean))
    return _median(means)


def read_touchdowns(lines: MarketLines, exponents: Mapping[str, float]) -> Reading | None:
    """His expected rushing and receiving touchdowns, from the median over books of the
    chance he scores one, held to `TOUCHDOWN_CAP`."""
    chances = []
    for book in lines.books:
        both = two_sided(book, YES, NO)
        if both is not None:
            chances.append((book, both[1]))
            continue
        price = yes_alone(book)
        if price is not None and book.book in exponents:
            chances.append((book, (1.0 / price) ** exponents[book.book]))
    found = _median(chances)
    if found is None:
        return None
    return -math.log(1.0 - min(found[0], TOUCHDOWN_CAP)), found[1]


def read_kicking(lines: MarketLines) -> Reading | None:
    """A kicker's expected plain kicking points: the median over books of each line moved by
    its price, plus the offset for the line."""
    plain = [
        (book, point + (_clamp(chance, KICK_CHANCES) - 0.5) / KICK_DENSITY + kicking_offset(point))
        for book, point, chance in _over_unders(lines)
    ]
    return _median(plain)


def kicking_lines(players: Iterable[PlayerLines]) -> list[float]:
    """Every book's kicking line, at its point nearest even, over the players given."""
    return [
        point
        for player in players
        if KICKING_POINTS in player.markets
        for _, point, _ in _over_unders(player.markets[KICKING_POINTS])
    ]


def kickers_readable(players: Iterable[PlayerLines]) -> bool:
    """Whether the kicking lines can be read as plain kicking points: their median is within
    `KICK_LINES`, or there are none."""
    found = kicking_lines(players)
    return not found or KICK_LINES[0] <= statistics.median(found) <= KICK_LINES[1]


def _usable(stats: Mapping[str, float]) -> bool:
    return all(math.isfinite(amount) and amount >= 0 for amount in stats.values())


def _basis(
    lines: PlayerLines,
    used: Mapping[str, tuple[BookLine, ...]],
    *,
    filled: tuple[str, ...] = (),
    touchdowns: TouchdownsFrom | None = None,
) -> LineBasis:
    markets = [lines.markets[market] for market in used]
    updated = [book.updated for books in used.values() for book in books if book.updated]
    return LineBasis(
        read_at=tuple(sorted({market.read_at for market in markets})),
        oldest_line=min(updated, default=None),
        books=tuple(
            (market, tuple(book.book for book in used[market]))
            for market in MARKETS
            if market in used
        ),
        filled=filled,
        touchdowns=touchdowns,
        questionable=all(market.questionable for market in markets),
    )


def _scale(
    lined: Mapping[str, float], average: Mapping[str, float]
) -> tuple[dict[str, float], float] | None:
    """Each family's scale, the yards-weighted average of them, or None when no line has a
    position average to scale by.

    A family's scale is its line over the position's average, on yards, or on catches when
    a receiver has only a catches line. The average over families is weighted by the
    position's yards in each, so that a family the position seldom plays, such as a
    receiver's rushing, cannot scale the rest by its own large ratio. That needs the
    position's main family priced too, which `_refusal` asks for.
    """
    scales = {}
    for family in FAMILIES:
        anchor = family.yards if family.yards in lined else None
        if anchor is None and family is RECEIVING and "rec" in lined:
            anchor = "rec"
        if anchor is not None and average.get(anchor, 0.0) > 0:
            scales[family.name] = lined[anchor] / average[anchor]
    if not scales:
        return None
    weights = {family.name: average.get(family.yards, 0.0) for family in FAMILIES}
    total = sum(weights[name] for name in scales)
    overall = (
        sum(scale * weights[name] for name, scale in scales.items()) / total
        if total > 0
        else statistics.mean(scales.values())
    )
    return scales, overall


def stat_line(
    position: str,
    lined: Mapping[str, float],
    touchdowns: float | None,
    average: Mapping[str, float],
) -> tuple[dict[str, float], tuple[str, ...]] | None:
    """A quarterback's, back's, receiver's or tight end's whole stat line from his lined
    means by statistic and his expected rushing and receiving touchdowns, if a price gave
    them, with the families no line priced. None when nothing can be scaled.

    Each family is his position's average game times its scale, and a family no line
    priced takes the yards-weighted average scale. The lined means then stand in for the
    statistics they price. Touchdowns are shared between rushing and receiving as the
    position's touchdowns for his yards in each are.
    """
    found = _scale(lined, average)
    if found is None:
        return None
    scales, overall = found
    stats: dict[str, float] = {}
    for family in FAMILIES:
        scale = scales.get(family.name, overall)
        for stat in (family.yards, family.touchdowns, *family.others):
            stats[stat] = scale * average.get(stat, 0.0)
    for stat in FUMBLES:
        stats[stat] = overall * average.get(stat, 0.0)
    stats.update(lined)
    if touchdowns is not None:
        rushing = scales.get(RUSHING.name, overall) * average.get(RUSHING.touchdowns, 0.0)
        receiving = scales.get(RECEIVING.name, overall) * average.get(RECEIVING.touchdowns, 0.0)
        share = rushing / (rushing + receiving) if rushing + receiving > 0 else 1.0
        stats[RUSHING.touchdowns] = touchdowns * share
        stats[RECEIVING.touchdowns] = touchdowns - stats[RUSHING.touchdowns]
    stats["pass_inc"] = max(stats["pass_att"] - stats["pass_cmp"], 0.0)
    # Some leagues pay a bonus for each catch by one position, as `nflverse.stat_line` sets.
    stats[f"bonus_rec_{position.lower()}"] = stats["rec"]
    filled = tuple(family.name for family in FAMILIES if family.name not in scales)
    return stats, filled


def kicker_line(plain: float, average: Mapping[str, float]) -> dict[str, float] | None:
    """A kicker's stat line: his position's average game scaled to `plain` kicking points.

    So each league's kicking points come out at `plain` times its points over plain
    kicking points in last season's kickers' games, under its own weights, with nothing
    written for any one league. Under Sleeper's default
    kicker scoring that was 1.113 in 2026 and 1.049 to 1.114 a season from 2013, as
    `scripts/week_one_lines.py` prints under "Kickers". A game with no kick adds nothing to
    either. None when the average has no kicking points.
    """
    per_game = 3.0 * average.get("fgm", 0.0) + average.get("xpm", 0.0)
    if per_game <= 0:
        return None
    return {stat: plain * average.get(stat, 0.0) / per_game for stat in KICKING_STATS}


def _lined(
    markets: Mapping[str, MarketLines], position: str
) -> tuple[dict[str, float], dict[str, tuple[BookLine, ...]]]:
    """His mean in each statistic a line prices, and the books each market was read from."""
    lined: dict[str, float] = {}
    used: dict[str, tuple[BookLine, ...]] = {}
    for market in (*YARDS_MARKETS, RECEPTIONS, PASSING_TDS):
        if market not in markets:
            continue
        stat = MARKET_STATS[market]
        if market in YARDS_MARKETS:
            reading = read_yards(markets[market], stat, position)
        else:
            reading = read_count(markets[market], passing_touchdowns=market == PASSING_TDS)
        if reading is not None:
            lined[stat], used[market] = reading
    return lined, used


def convert(
    lines: PlayerLines,
    averages: Mapping[str, Mapping[str, float]],
    exponents: Mapping[str, float],
    *,
    kickers: bool = True,
) -> Converted | NotConverted:
    """A player's expected stat line from his lines.

    `averages` are each position's average game last season, by position and statistic
    (`baseline.position_averages`), and `exponents` each Yes-only book's usable exponent.
    `kickers` is False when a record's kicking lines cannot be read (`kickers_readable`).
    A player needs a yards or catches line with both sides priced, a quarterback a
    passing-yards line, a back a rushing-yards line and a receiver or tight end a
    receiving-yards or catches line, so one priced only to score a touchdown gets no
    projection.
    """
    position = POSITION_NAMES.get(lines.position, lines.position)
    average = averages.get(position)
    if not average:
        return NotConverted(f"no {position} played last season to scale his lines by")
    markets = {
        market: found
        for market, found in lines.markets.items()
        if position in MARKET_POSITIONS.get(market, frozenset())
    }
    if position == K:
        return _convert_kicker(lines, markets, average, kickers=kickers)
    if position not in SKILL_POSITIONS:
        return NotConverted(f"lines do not project a {position}")
    lined, used = _lined(markets, position)
    refused = _refusal(position, lined)
    if refused is not None:
        return refused
    touchdowns = read_touchdowns(markets[ANYTIME_TD], exponents) if ANYTIME_TD in markets else None
    if touchdowns is not None:
        used[ANYTIME_TD] = touchdowns[1]
    found = stat_line(position, lined, touchdowns[0] if touchdowns else None, average)
    if found is None or not _usable(found[0]):
        return NotConverted(f"his lines and last season's {position} games give no stat line")
    stats, filled = found
    basis = _basis(
        lines, used, filled=filled, touchdowns="price" if touchdowns is not None else "yards"
    )
    return Converted(stats, basis)


def _refusal(position: str, lined: Mapping[str, float]) -> NotConverted | None:
    """Why the lines priced cannot project him, if they cannot.

    Each position needs a line on its main family, the one most of its yards come from, or
    the family it fills would be scaled by the ratio of a family it seldom plays.
    """
    if not set(lined) & {"pass_yd", "rush_yd", "rec_yd", "rec"}:
        return NotConverted("no yards or catches line with both sides priced")
    if position == QB and "pass_yd" not in lined:
        return NotConverted("no passing-yards line with both sides priced")
    # A back's receiving line alone would fill his rushing at his receiving's ratio to his
    # position's, which runs high for the backs a book prices only on catching passes.
    if position == RB and "rush_yd" not in lined:
        return NotConverted("no rushing-yards line with both sides priced")
    # A receiver's rushing line alone would scale his receiving by its ratio to his position's
    # rushing, which is large because receivers seldom run.
    if position in {WR, TE} and not set(lined) & {"rec_yd", "rec"}:
        return NotConverted("no receiving-yards or catches line with both sides priced")
    return None


def _convert_kicker(
    lines: PlayerLines,
    markets: Mapping[str, MarketLines],
    average: Mapping[str, float],
    *,
    kickers: bool,
) -> Converted | NotConverted:
    if not kickers:
        return NotConverted(
            f"the kicking lines are centred outside {KICK_LINES[0]} to {KICK_LINES[1]} points"
        )
    reading = read_kicking(markets[KICKING_POINTS]) if KICKING_POINTS in markets else None
    if reading is None:
        return NotConverted("no kicking line with both sides priced")
    stats = kicker_line(reading[0], average)
    if stats is None or not _usable(stats):
        return NotConverted("no kicker had kicking points last season to scale his line by")
    return Converted(stats, _basis(lines, {KICKING_POINTS: reading[1]}))
