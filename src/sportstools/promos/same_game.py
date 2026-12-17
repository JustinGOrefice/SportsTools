"""Same-game parlays to check at the book, for a parlay boost.

A book sets its own price for several outcomes of one game in one bet, and no provider
the tool reads shows it. So the tool cannot pick the best same-game parlay. What it can do
is work out the fair chance that a pair of outcomes from one game both win, and from that
the shortest price the book could offer that is still worth taking with the boost. The
owner looks the pairs up in the book's app, and `check` says whether the price he is
offered clears that mark.

Two kinds of pair are listed, only in the NFL, where each was checked against what
happened. A game's side (its moneyline or its spread) with its total: the two were measured
as unlinked, so the fair chance is the legs' chances multiplied. A team's moneyline with a
half-point spread from the same game: the final margin settles both, so the fair chance
follows from the legs' chances with nothing to measure. Props are not read for a parlay.
ROADMAP.md, Phase 5, has the measurements.
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass

from sportstools.odds.models import MONEYLINE, SPREADS, TOTALS
from sportstools.odds.the_odds_api import NFL
from sportstools.promos import valuation
from sportstools.promos.legs import Leg
from sportstools.promos.models import ParlayBoost

# The correlation between a game's side winning and its total going over, each counted as
# won or lost, from the favourite's side. Measured on nflverse's NFL schedules for 1999 to
# 2025 against each game's spread and total lines: 0.004 ± 0.012 for the favourite
# covering with the over, across 6,947 games, and 0.006 ± 0.012 for the favourite winning
# with the over, across 7,125. Neither differs from 0 in any band of spreads or any third
# of those seasons, so the two count as unlinked and the fair chance is the product of the
# legs' chances. `scripts/same_game_link.py` measures it again.
SIDE_TOTAL_LINK = 0.0

# The sports the pairs were checked in. A promotion for any other gets no pairs.
MEASURED_SPORTS = frozenset({NFL})

# How many pairs to show, each from a different game, so that a game the book will not
# combine leaves others to try.
SHOWN = 3

SIDES = frozenset({MONEYLINE, SPREADS})


@dataclass(frozen=True)
class SameGameParlay:
    """Two legs from one game to look up at the book: a side with the total, or a
    moneyline with a spread."""

    first: Leg
    second: Leg
    # The fair chance that both win.
    probability: float
    # What the two legs' prices multiply to. The book's price for the pair is its own,
    # and usually shorter.
    separate_price: float
    # The fair price for the pair cut by what each leg's price keeps for the book: what
    # the legs would make together if the book priced the pair as it prices the legs.
    # For unlinked legs it is `separate_price`. For linked legs, which a book prices as
    # one, it is where the book's price is likelier to be.
    likely_price: float
    # The shortest price worth taking with the boost: below it, the parlay loses money on
    # average, or the price is shorter than the promotion allows and gets no boost.
    break_even: float
    # The expected profit if the book paid `likely_price`, or the longest price the
    # promotion allows when that is shorter, which ranks the pairs.
    expected_value: float

    @property
    def legs(self) -> tuple[Leg, Leg]:
        return (self.first, self.second)

    @property
    def linked(self) -> bool:
        """Whether the two legs are a moneyline and a spread, which the margin links."""
        return self.second.market in SIDES


@dataclass(frozen=True)
class SameGameCheck:
    """What a price the owner was offered for a pair is worth with the boost."""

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
    """The fair chance that a game's side and its total both win.

    `link` is the correlation between the favourite winning and the over, so it counts
    against an underdog with the over and for an underdog with the under. The answer is
    kept between the least and the most two outcomes can share.
    """
    p, q = side.probability, total.probability
    sign = 1.0 if _favourite(side) == (total.outcome.name.casefold() == "over") else -1.0
    joint = p * q + sign * link * math.sqrt(p * (1.0 - p) * q * (1.0 - q))
    return min(max(joint, 0.0, p + q - 1.0), p, q)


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
    point = spread.outcome.point
    if point is None or point == math.floor(point):
        return None
    p, q = moneyline.probability, spread.probability
    if moneyline.outcome.name == spread.outcome.name:
        return min(p, q)
    if point < 0.0:
        return None
    joint = p + q - 1.0
    return joint if joint > 0.0 else None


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
    """Up to `SHOWN` pairs to look up, each the best of its game, best first.

    None when the promotion gives no boost for two legs, or covers no sport the pairs were
    checked in. A leg shorter than the promotion's shortest leg is left out, and so is a
    pair whose likely price is shorter than its shortest, since the book's own price is
    usually shorter still, or one that would need a price longer than its longest to be
    worth taking. A pair whose likely price is past its longest is kept: the book's own
    price may fall inside.
    """
    boost = promotion.boost_for(2)
    if boost is None or not MEASURED_SPORTS & set(promotion.sports):
        return ()
    floor = promotion.min_leg_price
    usable = [
        leg
        for leg in legs
        if leg.event.sport in MEASURED_SPORTS and (floor is None or leg.price >= floor)
    ]
    best: dict[str, SameGameParlay] = {}
    for first in usable:
        if first.market not in SIDES:
            continue
        for second in usable:
            probability = _chance(first, second)
            if probability is None:
                continue
            pair = _pair(promotion, first, second, probability, boost / 100.0)
            if pair is None:
                continue
            held = best.get(first.event.event_id)
            if held is None or pair.expected_value > held.expected_value:
                best[first.event.event_id] = pair
    ranked = sorted(best.values(), key=lambda pair: -pair.expected_value)
    return tuple(ranked[:SHOWN])


def _chance(first: Leg, second: Leg) -> float | None:
    """The fair chance that a pair from one game both win, or None if it is not one listed:
    a side with the total, or a moneyline with a spread."""
    if second.event.event_id != first.event.event_id:
        return None
    if second.market == TOTALS:
        return joint_chance(first, second)
    if first.market == MONEYLINE and second.market == SPREADS:
        return sides_chance(first, second)
    return None


def _pair(
    promotion: ParlayBoost, first: Leg, second: Leg, probability: float, boost: float
) -> SameGameParlay | None:
    """The pair with its prices and value. `probability`, the chance both win, is above 0:
    each leg's fair chance is, and `sides_chance` gives None for a pair that cannot win."""
    price = valuation.parlay_price([first.price, second.price])
    likely = first.fair_return * second.fair_return / probability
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
    # The likely price may be past the longest price allowed, where the boost would not
    # apply, while the book's own, shorter price falls inside. The pair is ranked at the
    # longest price it could be offered and boosted at.
    best = likely if high is None else min(likely, high)
    stake = valuation.largest_boosted_stake(best, boost, promotion.max_stake, promotion.max_extra)
    value = valuation.profit_boost(stake, best, boost, promotion.max_extra).expected_value(
        probability
    )
    return SameGameParlay(first, second, probability, price, likely, needed, value)


def check(promotion: ParlayBoost, parlay: SameGameParlay, price: float) -> SameGameCheck:
    """What `price`, the book's own price for the pair, is worth with the boost."""
    boost = (promotion.boost_for(2) or 0.0) / 100.0
    stake = valuation.largest_boosted_stake(price, boost, promotion.max_stake, promotion.max_extra)
    value = valuation.profit_boost(stake, price, boost, promotion.max_extra).expected_value(
        parlay.probability
    )
    return SameGameCheck(parlay, price, stake, value, promotion.accepts(price))
