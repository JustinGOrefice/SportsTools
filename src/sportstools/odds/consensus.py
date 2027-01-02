"""A fair chance for each outcome, as the consensus of the books that price it.

Each book's margin is removed from its own prices first, which needs every side of a line
at that book. The fair chances are then averaged across the books that show exactly the
same line. The result is an estimate of what the market believes, and no better than the
prices it is worked out from.

A moneyline that prices the draw and one that does not are two lines: a draw loses a bet on
either team at the first, and returns its stake at the second. See `has_draw`.
"""

import math
from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass, replace
from statistics import median

from sportstools.odds.maths import MIN_OUTCOMES, MarginMethod, fair_probabilities
from sportstools.odds.models import (
    ALTERNATE_SPREADS,
    ALTERNATE_TOTALS,
    OUTRIGHTS,
    OWNER_BOOKS,
    SPREADS,
    TOTALS,
    BookOdds,
    Event,
    Market,
    Outcome,
)

# A fair chance from fewer books than this is thin: the owner's own books alone say little
# about the market. The smart bets leave such a line out, and the promotions report warns
# about it.
TRUSTED_BOOKS = 4

# The books a fair chance is averaged over: the owner's three, and seven more that are read
# only for their prices. The keys are The Odds API's, from its bookmaker list. Ten is the
# most that costs the same as one region, and Pinnacle joins without paying for a second.
CONSENSUS_BOOKS = (
    *OWNER_BOOKS,
    "betonlineag",
    "betrivers",
    "circasports",
    "fanatics",
    "lowvig",
    "pinnacle",
    "williamhill_us",
)

# The two sides of a total or a player prop. Both carry the same threshold, whereas the
# two sides of a spread carry opposite handicaps.
_TOTAL_SIDES = frozenset({"Over", "Under"})

# The names of the two sides of a line on a player. One with other names can have more sides than
# a book shows of it, such as how he makes the game's first basket.
_PLAYER_SIDES = (_TOTAL_SIDES, frozenset({"Yes", "No"}))

# The Odds API's name for a draw, as one of a moneyline's sides.
_DRAW = "Draw"


@dataclass(frozen=True)
class Selection:
    """One outcome of one market on one game, named the same way at every book."""

    event_id: str
    market: str
    name: str
    point: float | None = None
    description: str | None = None
    # Whether its line prices the draw, as `has_draw` finds it. None finds no fair chance.
    draw: bool | None = False


@dataclass(frozen=True)
class FairChance:
    """An outcome's chance with the margin removed, and how many books it is averaged over."""

    probability: float
    books: int
    # How many of those books show the line with one side only, or with a side twice at one
    # price, so that what they add is an estimate: see `one_sided_chance`.
    estimated: int = 0


@dataclass(frozen=True)
class BookChance:
    """One book's fair chance for an outcome, and whether it had to be estimated."""

    probability: float
    estimated: bool = False


# A book's alternate lines are in a market of their own, named after the market they are
# alternatives to: "player_points_alternate" beside "player_points".
ALTERNATE = "_alternate"

# A game's own alternate lines are named the other way round, with the word in front.
_MAIN_ALTERNATES = {ALTERNATE_SPREADS: SPREADS, ALTERNATE_TOTALS: TOTALS}

# How far an estimate for a line with one side was from the answer, in percentage points,
# on average. Measured on 2026-12-11 with `one_sided_chance` on one game's player points:
# 21 lines that one book showed with the over alone and another book priced on both
# sides. One book's estimate missed the other books' fair chance by 2.8 points on average
# and ran 1.0 high. The estimates of the books averaged, as a consensus takes them, missed
# by 2.6 and ran 0.7 high, on 12 lines. Taking nothing out of the price missed by 4.3,
# all of it high. Books that price both sides of a line differ from their own consensus by
# 0.9, so the estimate is some three times rougher than a full line. One game is a small
# sample, and all but one of those lines were a point from the book's main line: an
# estimate further from it is less sure than this figure says. Measured again on
# 2026-12-17 with `sportstools check-estimate`: 132 lines from 20 games on two receiving
# markets missed by 2.7 on average and ran 0.8 high, so 2.8 stays.
TYPICAL_ESTIMATE_MISS = 2.8

# How far out a line with one side may be and still get an estimate: the most its price's
# implied chance may differ from that of the same side of the line the book prices in
# full, which its margin is taken from, in percentage points. Set from
# `sportstools check-estimate` on 2026-12-17: 132 lines from 20 games on two receiving
# markets. Lines 10 to 20 points out missed by 2.1 on average (31 lines), no worse than
# those under 5 (2.0, 72 lines); lines 20 or more out missed by 4.0 (19 lines), near the
# 4.2 that taking nothing out of the price missed by across all lines. The 10 lines 5 to
# 10 points out missed by 6.5, too few to read much into. Run the check again on other
# markets before moving it.
MAX_ESTIMATE_GAP = 20.0

# How far from even, as a chance, the most even of a game's alternate spreads may be and still
# stand in for the game's own spread. At 60% a side is about 3 points from it: in nflverse's
# results since 2015, a team given 3 points more than the closing spread covered about 61% of
# the time. Further out, the lines read say too little about where it is.
MOST_UNEVEN = 0.1


def selection(event: Event, market: Market, outcome: Outcome) -> Selection:
    return Selection(
        event.event_id,
        market.key,
        outcome.name,
        outcome.point,
        outcome.description,
        has_draw(event, market, outcome),
    )


def has_draw(event: Event, market: Market, outcome: Outcome) -> bool | None:
    """Whether the line `outcome` belongs to in a book's `market` prices the draw.

    A moneyline is the line that can, and for one fight a book can price it where another does
    not. A book that shows only one side of it does not say which its line is. It is taken to
    be as it is at the books that show both teams, and None means that those differ.

    It is never so for a line with a number or a player, nor for a futures market, whose field
    is `futures_field`'s to say.
    """
    if market.key == OUTRIGHTS or outcome.point is not None or outcome.description is not None:
        return False
    own = _prices_draw(market)
    if own is not None:
        return own
    found = {
        shown
        for book in event.books
        if (other := book.market(market.key)) is not None
        and (shown := _prices_draw(other)) is not None
    }
    return None if len(found) > 1 else True in found


def _prices_draw(market: Market) -> bool | None:
    """Whether one book's moneyline prices the draw. None when it shows one team alone."""
    names = {
        each.name for each in market.outcomes if each.point is None and each.description is None
    }
    if _DRAW in names or len(names) > MIN_OUTCOMES:
        return True
    return False if len(names) == MIN_OUTCOMES else None


def on_line(market: Market, outcome: Outcome) -> list[Outcome]:
    """Every price a book has on the line `outcome` belongs to, its own included, in the book's
    order."""
    same = [other for other in market.outcomes if other.description == outcome.description]
    if outcome.point is None:
        return [other for other in same if other.point is None]
    partner_point = outcome.point if outcome.name in _TOTAL_SIDES else -outcome.point
    return [
        other
        for other in same
        if other.point == (outcome.point if other.name == outcome.name else partner_point)
    ]


def _two_prices(market: Market, outcome: Outcome) -> bool:
    """Whether a side of the line `outcome` belongs to is at two prices in the book's market.
    Nothing says which of them is right, so the book counts for no side of the line."""
    prices = set(on_line(market, outcome))
    return len({side.name for side in prices}) != len(prices)


def at_two_prices(market: Market, outcome: Outcome) -> bool:
    """Whether a book's market has `outcome` at another price too. Nothing says which of them is
    right, so neither is one to bet or hedge at, or to keep as a close.

    Two markets of a book, such as the main one and its alternate lines, can each have the line
    at a price of its own, and both are real.
    """
    return any(
        other.name == outcome.name and other.price != outcome.price
        for other in on_line(market, outcome)
    )


def line(market: Market, outcome: Outcome) -> tuple[Outcome, ...] | None:
    """Every side of the line `outcome` belongs to, itself included, in the book's order.

    Between them the sides cover every result, so their implied chances hold the book's
    whole margin. None means the book does not show the line in full, or has a side of it
    more than once, and no fair price can be worked out from it.
    """
    sides = on_line(market, outcome)
    names = {side.name for side in sides}
    if len(sides) < MIN_OUTCOMES or len(names) != len(sides):
        return None
    if _DRAW in names and len(sides) == MIN_OUTCOMES:
        # One team and the draw, without the other team.
        return None
    return tuple(sides)


def opposite(market: Market, outcome: Outcome) -> list[Outcome]:
    """Every price a book's market has for the other side of a two-sided line, which is the bet
    that hedges `outcome`. There is none where the line has a draw or any third side.

    The market need not have `outcome` itself. Its other side can be at two prices, which
    `at_two_prices` tells.
    """
    others = [other for other in on_line(market, outcome) if other.name != outcome.name]
    sides = {outcome.name, *(other.name for other in others)}
    if len(sides) != MIN_OUTCOMES or _DRAW in sides:
        return []
    return others if outcome.description is None or sides in _PLAYER_SIDES else []


def family(market_key: str) -> str:
    """The market an alternate market's lines are alternatives to, or the market itself:
    "player_points" for "player_points_alternate", and "totals" for "alternate_totals"."""
    return _MAIN_ALTERNATES.get(market_key) or market_key.removesuffix(ALTERNATE)


def alternates(market_family: str) -> str:
    """The market of a family's lines at other numbers than the main one: "alternate_totals"
    for "totals", and "player_points_alternate" for "player_points". `family` undoes it."""
    named = {main: alternate for alternate, main in _MAIN_ALTERNATES.items()}
    return named.get(market_family, market_family + ALTERNATE)


def alternate_line(market_key: str) -> bool:
    """Whether a market is a game's alternate spreads or totals, and not a player's."""
    return market_key in _MAIN_ALTERNATES


@dataclass(frozen=True)
class OneSidedEstimate:
    """An estimate for a line a book shows one side of, and how far out it reaches."""

    probability: float
    # How far the price's implied chance is from that of the same side of the line its
    # margin was taken from, in percentage points. Both still hold the book's margin.
    gap: float


# One line a book prices in full, as an estimate for a line with one side starts from:
# its threshold, the implied chance of the side with the margin in, and its fair chance.
type _FullLine = tuple[float, float, float]


def _full_lines(
    book: BookOdds, market_family: str, method: MarginMethod
) -> dict[tuple[str, str | None], list[_FullLine]]:
    """Every line the book prices in full in a market family, by side and player."""
    found: dict[tuple[str, str | None], list[_FullLine]] = {}
    for other in book.markets:
        if family(other.key) != market_family:
            continue
        for side in other.outcomes:
            sides = line(other, side)
            if side.point is None or sides is None:
                continue
            fair = fair_probabilities([each.price for each in sides], method)[sides.index(side)]
            found.setdefault((side.name, side.description), []).append(
                (side.point, 1.0 / side.price, fair)
            )
    return found


def _estimate(
    full: Iterable[_FullLine], point: float, price: float, method: MarginMethod
) -> OneSidedEstimate | None:
    """The estimate for a price at `point` from the nearest of the book's full lines for
    its side."""
    nearest = min(
        ((abs(other - point), implied, fair) for other, implied, fair in full), default=None
    )
    if nearest is None:
        return None
    _, implied, fair = nearest
    quoted = 1.0 / price
    gap = abs(quoted - implied) * 100.0
    if method == "power":
        # The power method raises every implied chance to one exponent. This is his.
        return OneSidedEstimate(float(quoted ** (math.log(fair) / math.log(implied))), gap)
    return OneSidedEstimate(quoted * fair / implied, gap)


def one_sided_estimate(
    book: BookOdds, market: Market, outcome: Outcome, method: MarginMethod = "power"
) -> OneSidedEstimate | None:
    """An estimate of the fair chance of an outcome whose line a book shows one side of.

    Books show a player's main line with an over and an under, and his other lines, such
    as "25 points or more", with the over alone. A margin cannot be taken out of one
    price. It can be taken out of the same side of the nearest line the book does show in
    full, for the same player or team, in any market of the family. The same share of
    the margin is then taken out of this price: with the power method the same exponent,
    and otherwise the same proportion.

    However far the line is from that one, an estimate is made: `one_sided_chance` is the
    one that keeps to `MAX_ESTIMATE_GAP`. None when the book shows no such line in full,
    the outcome has no line at all, or a side of its line is at two prices.
    """
    if outcome.point is None or _two_prices(market, outcome):
        return None
    full = _full_lines(book, family(market.key), method)
    sides = full.get((outcome.name, outcome.description), ())
    return _estimate(sides, outcome.point, outcome.price, method)


def one_sided_chance(
    book: BookOdds,
    market: Market,
    outcome: Outcome,
    method: MarginMethod = "power",
    max_gap: float | None = MAX_ESTIMATE_GAP,
) -> float | None:
    """`one_sided_estimate`'s fair chance, when the line is no further out than `max_gap`.

    None also when the line's price is more than `max_gap` points of chance from the
    line its margin would come from. `max_gap=None` sets no limit.
    """
    found = one_sided_estimate(book, market, outcome, method)
    if found is None or (max_gap is not None and found.gap > max_gap):
        return None
    return found.probability


def book_chance(
    book: BookOdds,
    market: Market,
    outcome: Outcome,
    method: MarginMethod = "power",
    max_gap: float | None = MAX_ESTIMATE_GAP,
) -> BookChance | None:
    """One book's fair chance for an outcome: from the full line, or else an estimate.

    None when the book shows neither both sides of the line nor a full line to take its
    margin from, no more than `max_gap` points of chance away, or has a side of the line at
    two prices.
    """
    sides = line(market, outcome)
    if sides is not None:
        fair = fair_probabilities([side.price for side in sides], method)
        return BookChance(fair[sides.index(outcome)])
    estimate = one_sided_chance(book, market, outcome, method, max_gap)
    return None if estimate is None else BookChance(estimate, estimated=True)


def counts_with_sides_once(
    book: BookOdds, market: Market, outcome: Outcome, max_gap: float | None = MAX_ESTIMATE_GAP
) -> bool:
    """Whether a book would give `outcome` a fair chance, were each side of its line there once.
    Where the book gives none as it is, a side that is there twice is then the only reason."""
    # Of a side at two prices, `outcome` is the one that stays.
    sides = {side.name: side for side in (*on_line(market, outcome), outcome)}
    once = replace(market, outcomes=tuple(sides.values()))
    return book_chance(book, once, outcome, max_gap=max_gap) is not None


def fair_chances(
    events: Iterable[Event], method: MarginMethod = "power"
) -> dict[Selection, FairChance]:
    """The consensus fair chance of every outcome that some book prices in full.

    `power` is the default because it takes more of the margin from the longer prices,
    where bookmakers tend to put it. The other method would rate long shots too highly.

    A futures market counts only at the books that price its whole field, as
    `futures_field` finds it.
    """
    chances: dict[Selection, list[float]] = {}
    for event in events:
        field = futures_field(event)
        for book in event.books:
            for market in book.markets:
                if market.key == OUTRIGHTS and not field <= _names(market):
                    # A futures market's margin is spread over its whole field, so a book
                    # that leaves part of the field out is not counted: see `futures_field`.
                    continue
                for outcome in market.outcomes:
                    sides = line(market, outcome)
                    if sides is None:
                        continue
                    fair = fair_probabilities([side.price for side in sides], method)
                    chances.setdefault(selection(event, market, outcome), []).append(
                        fair[sides.index(outcome)]
                    )
    return {
        key: FairChance(sum(values) / len(values), len(values)) for key, values in chances.items()
    }


def own_spread(event: Event, chances: Mapping[Selection, FairChance]) -> float | None:
    """The home team's points in a game's own spread, negative when it is the favourite, from
    the prices already read.

    It is the median over the books of the main spreads market, each book once. When no book's
    main market was read, it is the alternate spread whose two sides are priced nearest to
    even, by `chances`, the consensus of `fair_chances`. None when neither can tell: no spread
    was read, or no alternate one is within `MOST_UNEVEN` of even.
    """
    mains = [
        points
        for book in event.books
        if (market := book.market(SPREADS)) is not None
        and (points := _home_points(event, market)) is not None
    ]
    if mains:
        return median(mains)
    evens = [
        (abs(chance.probability - 0.5), abs(outcome.point), outcome.point)
        for book in event.books
        if (market := book.market(ALTERNATE_SPREADS)) is not None
        for outcome in market.outcomes
        if outcome.name == event.home_team
        and outcome.point is not None
        and (chance := chances.get(selection(event, market, outcome))) is not None
    ]
    if not evens:
        return None
    # Of two as even as each other, the smaller spread, so that the same prices give the same.
    uneven, _, point = min(evens)
    return point if uneven <= MOST_UNEVEN else None


def _home_points(event: Event, market: Market) -> float | None:
    """The points a book's main spread gives the home team, from either side of it."""
    for outcome in market.outcomes:
        if outcome.point is not None and outcome.name == event.home_team:
            return outcome.point
        if outcome.point is not None and outcome.name == event.away_team:
            return -outcome.point
    return None


def futures_field(event: Event) -> frozenset[str]:
    """The field of an event's futures market: every outcome most of its books price.

    A futures market has many outcomes, and its margin is large and spread unevenly over
    them, more of it on the long shots. Taking a book's margin out of part of the field
    would hand the chances of the outcomes it leaves out to the ones it shows. So a book
    counts toward the consensus only when it prices the whole field: every outcome that
    more than half of the books pricing the market show. Books differ at the edges, such
    as a long shot one book has already taken off, which is why the field is not every
    outcome any book shows. An outcome a book shows beyond the field stays in that book's
    own margin.

    Empty when the event has no futures market.
    """
    fields = [
        _names(market) for book in event.books if (market := book.market(OUTRIGHTS)) is not None
    ]
    counts: dict[str, int] = {}
    for names in fields:
        for name in names:
            counts[name] = counts.get(name, 0) + 1
    return frozenset(name for name, count in counts.items() if count * 2 > len(fields))


def _names(market: Market) -> frozenset[str]:
    return frozenset(outcome.name for outcome in market.outcomes)


def family_chances(
    events: Iterable[Event],
    markets: Collection[str],
    method: MarginMethod = "power",
    max_gap: float | None = MAX_ESTIMATE_GAP,
) -> dict[Selection, FairChance]:
    """The consensus fair chance of every outcome in the families of `markets`: each market
    named, the market its lines are alternatives to and that market's alternates.

    It is the fair chance a player prop or an alternate line is searched with. Books show
    a player's main line in full and the rest of his lines, in the alternate market, with
    one side. A game's alternate spreads and totals are mostly shown in full, but one book's
    main line can be another's alternate. So a line is keyed by the market family, as in
    `player_points` or `totals`, and each book counts once: by the line in full where it
    shows one in any market of the family, or else by an estimate taken from the nearest
    line it prices in full, as `book_chance` does. A book with neither is left out.
    `FairChance.estimated` counts the books that were estimates.

    Every market of a family counts, named or not, so a line keyed `totals` here is the
    main total's consensus as well as the alternates', and can stand in for
    `fair_chances`'s.
    """
    families = {family(market) for market in markets}
    found: dict[Selection, dict[str, BookChance]] = {}
    for event in events:
        for book in event.books:
            full: dict[str, dict[tuple[str, str | None], list[_FullLine]]] = {}
            for market in book.markets:
                key_family = family(market.key)
                if key_family not in families:
                    continue
                for outcome in market.outcomes:
                    chance = _book_chance(book, market, outcome, method, max_gap, full)
                    if chance is None:
                        continue
                    key = Selection(
                        event.event_id,
                        key_family,
                        outcome.name,
                        outcome.point,
                        outcome.description,
                        has_draw(event, market, outcome),
                    )
                    held = found.setdefault(key, {}).get(book.book)
                    if held is None or (held.estimated and not chance.estimated):
                        found[key][book.book] = chance
    return {
        key: FairChance(
            sum(chance.probability for chance in books.values()) / len(books),
            len(books),
            sum(chance.estimated for chance in books.values()),
        )
        for key, books in found.items()
    }


def _book_chance(  # noqa: PLR0913, PLR0917 - the index of full lines is kept between calls
    book: BookOdds,
    market: Market,
    outcome: Outcome,
    method: MarginMethod,
    max_gap: float | None,
    full: dict[str, dict[tuple[str, str | None], list[_FullLine]]],
) -> BookChance | None:
    """`book_chance`, with the book's full lines worked out once for each market family."""
    sides = line(market, outcome)
    if sides is not None:
        fair = fair_probabilities([side.price for side in sides], method)
        return BookChance(fair[sides.index(outcome)])
    if outcome.point is None or _two_prices(market, outcome):
        return None
    key_family = family(market.key)
    if key_family not in full:
        full[key_family] = _full_lines(book, key_family, method)
    sides_full = full[key_family].get((outcome.name, outcome.description), ())
    found = _estimate(sides_full, outcome.point, outcome.price, method)
    if found is None or (max_gap is not None and found.gap > max_gap):
        return None
    return BookChance(found.probability, estimated=True)
