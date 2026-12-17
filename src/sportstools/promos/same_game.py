"""Same-game parlays to check at the book, for a parlay boost.

A book sets its own price for several outcomes of one game in one bet, and no provider
the tool reads shows it. So the tool cannot pick the best same-game parlay. What it can do
is work out the fair chance that outcomes from one game all win, and from that the
shortest price the book could offer that is still worth taking with the boost. The owner
looks the parlays up in the book's app, and `check` says whether the price he is offered
clears that mark.

Two legs are a game's side (its moneyline or its spread) with its total, or a team's
moneyline with a half-point spread. Three are its moneyline, a half-point spread and its
total. Only the NFL is covered, where each was checked against what happened, and props
are not read for a parlay. ROADMAP.md, Phase 5, has the measurements.

Every leg is won on one of two numbers from the game: the margin between the teams, for
a moneyline or a spread, or the points scored, for a total. Legs on the margin are
decided by one number, so a team's moneyline with its own spread wins as the spread does,
and a favourite's moneyline with the underdog's spread wins only when the favourite wins
by less than the points. The margin and the points are linked by `SIDE_TOTAL_LINK`.
`copula.rectangle` puts the two together.
"""

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from itertools import product

from sportstools.odds.models import MONEYLINE, SPREADS, TOTALS, Event
from sportstools.odds.the_odds_api import NFL
from sportstools.promos import copula, valuation
from sportstools.promos.legs import Leg
from sportstools.promos.models import ParlayBoost

# How a game's margin, from the favourite's side, and its total points go together: their
# correlation once each is put on the normal scale (a Gaussian copula), counted from
# whether the legs on each won or lost. Measured on nflverse's NFL schedules. For a side
# with the total, 1999 to 2025: the correlation of the two counted as won or lost is
# 0.004 ± 0.012 for the favourite covering with the over, across 6,947 games, and 0.006 ±
# 0.012 for the favourite winning with the over, across 7,125, which neither band of
# spreads nor third of those seasons moves from 0. For the moneyline, the spread and the
# total together, 2006 to 2025, fitted on 2006 to 2015 and checked on 2016 to 2025: see
# ROADMAP.md. Both count the two as unlinked, so the legs on the margin and the legs on
# the points multiply. `scripts/same_game_link.py` and `scripts/same_game_three_legs.py`
# measure it again.
SIDE_TOTAL_LINK = 0.0

# The sports the parlays were checked in. A promotion for any other gets none.
MEASURED_SPORTS = frozenset({NFL})

# How many parlays of each size to show, each from a different game, so that a game the
# book will not combine leaves others to try.
SHOWN = 3

SIDES = frozenset({MONEYLINE, SPREADS})

# The markets a same-game parlay of each size is built from, one leg from each: two legs
# of one market on one game either cannot both win or repeat each other. So three is the
# most these markets give.
BUILDS: dict[int, tuple[tuple[str, ...], ...]] = {
    2: ((MONEYLINE, TOTALS), (SPREADS, TOTALS), (MONEYLINE, SPREADS)),
    3: ((MONEYLINE, SPREADS, TOTALS),),
}


@dataclass(frozen=True)
class SameGameParlay:
    """Legs from one game, to look up at the book as one parlay."""

    # The moneyline, then the spread, then the total, as many as it has.
    legs: tuple[Leg, ...]
    # The fair chance that all of them win.
    probability: float
    # What the legs' prices multiply to. The book's price for the parlay is its own, and
    # usually shorter.
    separate_price: float
    # The fair price for the parlay cut by what each leg's price keeps for the book: what
    # the legs would make together if the book priced the parlay as it prices the legs.
    # For unlinked legs it is `separate_price`. For a moneyline with a spread, which a
    # book prices as one, it is where the book's price is likelier to be.
    likely_price: float
    # The shortest price worth taking with the boost: below it, the parlay loses money on
    # average, or the price is shorter than the promotion allows and gets no boost.
    break_even: float
    # The expected profit if the book paid `likely_price`, or the longest price the
    # promotion allows when that is shorter, which ranks the parlays.
    expected_value: float

    @property
    def event(self) -> Event:
        return self.legs[0].event

    @property
    def linked(self) -> bool:
        """Whether a moneyline and a spread are among the legs, which the margin links."""
        return {MONEYLINE, SPREADS} <= {leg.market for leg in self.legs}


@dataclass(frozen=True)
class SameGameCheck:
    """What a price the owner was offered for a parlay is worth with the boost."""

    parlay: SameGameParlay
    # The price offered, in decimal odds.
    price: float
    stake: float
    expected_value: float
    # Whether the price is inside the promotion's odds limits.
    qualifies: bool

    @property
    def worth_taking(self) -> bool:
        return self.qualifies and self.expected_value > 0.0


def joint_chance(side: Leg, total: Leg, link: float = SIDE_TOTAL_LINK) -> float:
    """The fair chance that a game's side and its total both win."""
    return chance((side, total), link)


def chance(legs: Sequence[Leg], link: float = SIDE_TOTAL_LINK) -> float:
    """The fair chance that legs from one game, each a side or a total, all win.

    The legs on the margin win together where all of their lines are cleared, and so do
    the legs on the points. Legs whose lines cannot all be cleared, such as one team's
    moneyline with the other's points given, never win together. `link` is the
    correlation of the favourite's margin with the points, so it counts for the favourite
    with the over and for the underdog with the under.
    """
    margin = [leg for leg in legs if leg.market in SIDES]
    points = [leg for leg in legs if leg.market == TOTALS]
    if len(margin) + len(points) != len(legs):
        raise ValueError("a same-game parlay here has only sides and totals")
    # The margin is counted from the side of the team the first leg on it names, so the
    # legs alone say which way it runs.
    team = margin[0].outcome.name.casefold() if margin else ""

    def ours(leg: Leg) -> bool:
        return leg.outcome.name.casefold() == team

    first = _range(margin, ours)
    second = _range(points, _over)
    if first is None or second is None:
        return 0.0
    # The link is counted from the favourite's side, so it turns over when that team is
    # the underdog.
    if margin and not _favoured(margin, ours):
        link = -link
    return copula.rectangle(first, second, link)


def sides_chance(moneyline: Leg, spread: Leg) -> float | None:
    """The fair chance that a team's moneyline and a spread from the same game both win.

    The final margin settles both, so no link has to be measured. For one team, covering a
    spread it gives means it has won, and winning means it has covered a spread it gets,
    so both win at the smaller chance. A favourite's moneyline with the underdog's spread
    wins only when the favourite wins by less than the points, and since one of the two
    always wins, that is the two chances added less 1. None when the pair can never win:
    the underdog's moneyline with the favourite's spread, or two chances too small to
    overlap. Also None for a spread on a whole number, where a push on the spread changes
    what the parlay pays. A tie, which each book settles a moneyline on by its own rules,
    is left out: it is rare, and `scripts/same_game_sides.py` checks these chances on past
    games without it.
    """
    if _pushes((moneyline, spread)):
        return None
    joint = chance((moneyline, spread))
    return joint if joint > 0.0 else None


def _pushes(legs: Sequence[Leg]) -> bool:
    """Whether legs that include a moneyline have a spread on a whole number, which can
    push and change what the parlay pays."""
    if not any(leg.market == MONEYLINE for leg in legs):
        return False
    return any(
        leg.market == SPREADS and (leg.outcome.point is None or leg.outcome.point.is_integer())
        for leg in legs
    )


def _range(legs: Sequence[Leg], high: Callable[[Leg], bool]) -> tuple[float, float] | None:
    """Where legs on one number all win, on the scale of chances, or None for nowhere.

    A leg won above its line wins on the top part of the scale as long as its chance, and
    one won below it on the bottom part. Legs whose lines leave no number that clears
    them all never win together, whatever their chances.
    """
    low, top = 0.0, 1.0
    floor, ceiling = -math.inf, math.inf
    for leg in legs:
        above = high(leg)
        line = _line(leg, above)
        if above:
            low = max(low, 1.0 - leg.probability)
            floor = max(floor, line)
        else:
            top = min(top, leg.probability)
            ceiling = min(ceiling, line)
    if floor >= ceiling or low >= top:
        return None
    return (low, top)


def _line(leg: Leg, above: bool) -> float:
    """The number a leg is won above or below: one team's margin, or the points. `above`
    says whether the leg is won above it, which for a side means it is that team's."""
    point = leg.outcome.point or 0.0
    if leg.market == TOTALS:
        return point
    if leg.market == MONEYLINE:
        return 0.0
    # The team giving 3.5 points covers when it wins by more than 3.5, and the other team
    # getting 3.5 covers when the first wins by less than 3.5.
    return -point if above else point


def _over(leg: Leg) -> bool:
    return leg.outcome.name.casefold() == "over"


def _favoured(margin: Sequence[Leg], ours: Callable[[Leg], bool]) -> bool:
    """Whether the team the margin is counted for is the favourite, read from a spread
    when there is one."""
    spreads = [leg for leg in margin if leg.market == SPREADS]
    leg = (spreads or list(margin))[0]
    return _favourite(leg) == ours(leg)


def _favourite(leg: Leg) -> bool:
    """Whether a side is the favourite's: giving points, or likelier than not to win."""
    point = leg.outcome.point
    if leg.market == SPREADS and point is not None and point != 0.0:
        return point < 0.0
    return leg.probability > 0.5  # noqa: PLR2004 - an even chance splits the two sides


def break_even(probability: float, boost: float) -> float:
    """The shortest decimal price at which a boosted bet with this chance breaks even.

    `boost` is a share: 0.3 is a 30% boost on the profit. A cap on the extra winnings
    lowers the stake, not the price, so it does not move this.
    """
    return 1.0 + (1.0 / probability - 1.0) / (1.0 + boost)


def candidates(promotion: ParlayBoost, legs: Sequence[Leg]) -> tuple[SameGameParlay, ...]:
    """Parlays to look up: for each size the promotion boosts, up to `SHOWN`, each the
    best of its game, best first, the two-leg parlays before the three-leg ones.

    None when the promotion boosts neither two legs nor three, or covers no sport the
    parlays were checked in. A leg shorter than the promotion's shortest leg is left out,
    and so is a parlay whose likely price is shorter than its shortest, since the book's
    own price is usually shorter still, or one that would need a price longer than its
    longest to be worth taking. A parlay whose likely price is past its longest is kept:
    the book's own price may fall inside. A moneyline with a spread on a whole number is
    left out, since a push on the spread changes what the parlay pays.
    """
    if not MEASURED_SPORTS & set(promotion.sports):
        return ()
    games = _by_game(promotion, legs)
    found: list[SameGameParlay] = []
    for count, builds in BUILDS.items():
        boost = promotion.boost_for(count)
        if boost is not None:
            found += _best(promotion, games, builds, boost / 100.0)[:SHOWN]
    return tuple(found)


def _by_game(promotion: ParlayBoost, legs: Sequence[Leg]) -> dict[str, dict[str, list[Leg]]]:
    """The legs that can go in a same-game parlay, by game and then by market."""
    floor = promotion.min_leg_price
    games: dict[str, dict[str, list[Leg]]] = {}
    for leg in legs:
        if (
            leg.event.sport in MEASURED_SPORTS
            and (leg.market in SIDES or leg.market == TOTALS)
            and (floor is None or leg.price >= floor)
        ):
            games.setdefault(leg.event.event_id, {}).setdefault(leg.market, []).append(leg)
    return games


def _best(
    promotion: ParlayBoost,
    games: dict[str, dict[str, list[Leg]]],
    builds: tuple[tuple[str, ...], ...],
    boost: float,
) -> list[SameGameParlay]:
    """The best parlay of each game from these builds, best first."""
    best: dict[str, SameGameParlay] = {}
    for event_id, markets in games.items():
        for build in builds:
            for chosen in product(*(markets.get(market, ()) for market in build)):
                parlay = _parlay(promotion, chosen, boost)
                if parlay is None:
                    continue
                held = best.get(event_id)
                if held is None or parlay.expected_value > held.expected_value:
                    best[event_id] = parlay
    return sorted(best.values(), key=lambda parlay: -parlay.expected_value)


def _parlay(promotion: ParlayBoost, legs: Sequence[Leg], boost: float) -> SameGameParlay | None:
    if _pushes(legs):
        return None
    probability = chance(legs)
    if probability <= 0.0:
        # The legs cannot all win, or the books' chances leave no room for it.
        return None
    price = valuation.parlay_price([leg.price for leg in legs])
    likely = math.prod(leg.fair_return for leg in legs) / probability
    low, high = promotion.min_price, promotion.max_price
    if low is not None and likely < low:
        # The book's own price is usually shorter still, so it would not qualify either.
        return None
    # A price shorter than the promotion's shortest gets no boost, so it is not worth
    # taking however long the break-even price is.
    needed = max(break_even(probability, boost), low or 1.0)
    if high is not None and needed > high:
        # No price inside the limits is worth taking.
        return None
    # The legs may come to more than the longest price allowed, where the boost would not
    # apply, while the book's own, shorter price falls inside. The parlay is ranked at the
    # longest price it could be offered and boosted at.
    best = likely if high is None else min(likely, high)
    stake = valuation.largest_boosted_stake(best, boost, promotion.max_stake, promotion.max_extra)
    value = valuation.profit_boost(stake, best, boost, promotion.max_extra).expected_value(
        probability
    )
    return SameGameParlay(tuple(legs), probability, price, likely, needed, value)


def boost_for(promotion: ParlayBoost, parlay: SameGameParlay) -> float:
    """The boost the promotion gives the parlay, as a percentage."""
    return promotion.boost_for(len(parlay.legs)) or 0.0


def check(promotion: ParlayBoost, parlay: SameGameParlay, price: float) -> SameGameCheck:
    """What `price`, the book's own price for the parlay, is worth with the boost."""
    boost = boost_for(promotion, parlay) / 100.0
    stake = valuation.largest_boosted_stake(price, boost, promotion.max_stake, promotion.max_extra)
    value = valuation.profit_boost(stake, price, boost, promotion.max_extra).expected_value(
        parlay.probability
    )
    return SameGameCheck(parlay, price, stake, value, promotion.accepts(price))
