"""Same-game parlays to check at the book, for a parlay boost.

A book sets its own price for several outcomes of one game in one bet, and no provider
the tool reads shows it. So the tool cannot pick the best same-game parlay. What it can do
is work out the fair chance that a pair of outcomes from one game both win, and from that
the shortest price the book could offer that is still worth taking with the boost. The
owner looks the pairs up in the book's app, and `check` says whether the price he is
offered clears that mark.

Only a game's side (its moneyline or its spread) with its total is paired, and only in
the NFL, where how far the two move together was measured. Two sides of one game, such as
a team's moneyline and its spread, move almost as one, which was not measured, and props
are not read for a parlay. ROADMAP.md, Phase 5, has the measurement.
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

# The sports the link was measured in. A promotion for any other gets no pairs.
MEASURED_SPORTS = frozenset({NFL})

# How many pairs to show, each from a different game, so that a game the book will not
# combine leaves others to try.
SHOWN = 3

SIDES = frozenset({MONEYLINE, SPREADS})


@dataclass(frozen=True)
class SameGameParlay:
    """A game's side with its total, to look up at the book."""

    side: Leg
    total: Leg
    # The fair chance that both win.
    probability: float
    # What the two legs' prices multiply to. The book's price for the pair is its own,
    # and usually shorter.
    separate_price: float
    # The shortest price worth taking with the boost: below it, the parlay loses money on
    # average, or the price is shorter than the promotion allows and gets no boost.
    break_even: float
    # The expected profit if the book paid `separate_price`, or the longest price the
    # promotion allows when that is shorter, which ranks the pairs.
    expected_value: float

    @property
    def legs(self) -> tuple[Leg, Leg]:
        return (self.side, self.total)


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

    None when the promotion gives no boost for two legs, or covers no sport the link was
    measured in. A leg shorter than the promotion's shortest leg is left out, and so is a
    pair whose legs multiply to a price shorter than its shortest, since the book's own
    price is usually shorter still, or one that would need a price longer than its longest
    to be worth taking. A pair whose legs multiply past its longest price is kept: the
    book's own price may fall inside.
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
    for side in usable:
        if side.market not in SIDES:
            continue
        for total in usable:
            if total.market != TOTALS or total.event.event_id != side.event.event_id:
                continue
            pair = _pair(promotion, side, total, boost / 100.0)
            if pair is None:
                continue
            held = best.get(side.event.event_id)
            if held is None or pair.expected_value > held.expected_value:
                best[side.event.event_id] = pair
    ranked = sorted(best.values(), key=lambda pair: -pair.expected_value)
    return tuple(ranked[:SHOWN])


def _pair(promotion: ParlayBoost, side: Leg, total: Leg, boost: float) -> SameGameParlay | None:
    price = valuation.parlay_price([side.price, total.price])
    low, high = promotion.min_price, promotion.max_price
    if low is not None and price < low:
        # The book's own price is usually shorter still, so it would not qualify either.
        return None
    # Each leg's fair chance is above 0, and so, with the legs unlinked, is the pair's.
    probability = joint_chance(side, total)
    # A price shorter than the promotion's shortest gets no boost, so it is not worth
    # taking however long the break-even price is.
    needed = max(break_even(probability, boost), low or 1.0)
    if high is not None and needed > high:
        # No price inside the limits is worth taking.
        return None
    # The legs may multiply past the longest price allowed, where the boost would not
    # apply, while the book's own, shorter price falls inside. The pair is ranked at the
    # longest price it could be offered and boosted at.
    best = price if high is None else min(price, high)
    stake = valuation.largest_boosted_stake(best, boost, promotion.max_stake, promotion.max_extra)
    value = valuation.profit_boost(stake, best, boost, promotion.max_extra).expected_value(
        probability
    )
    return SameGameParlay(side, total, probability, price, needed, value)


def check(promotion: ParlayBoost, parlay: SameGameParlay, price: float) -> SameGameCheck:
    """What `price`, the book's own price for the pair, is worth with the boost."""
    boost = (promotion.boost_for(2) or 0.0) / 100.0
    stake = valuation.largest_boosted_stake(price, boost, promotion.max_stake, promotion.max_extra)
    value = valuation.profit_boost(stake, price, boost, promotion.max_extra).expected_value(
        parlay.probability
    )
    return SameGameCheck(parlay, price, stake, value, promotion.accepts(price))
