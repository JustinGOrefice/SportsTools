"""Same-game parlays to check at the book, for a parlay boost.

A book sets its own price for several outcomes of one game in one bet, and no provider
the tool reads shows it. So the tool cannot pick the best same-game parlay. What it can do
is work out the fair chance that a pair of outcomes from one game both win, and from that
the shortest price the book could offer that is still worth taking with the boost. The
owner looks the pairs up in the book's app, and `check` says whether the price he is
offered clears that mark.

Only the NFL is paired, where how far two outcomes of a game move together was measured.
A game's side (its moneyline or its spread) is paired with its total, and a player prop,
for a parlay boost that names prop markets, with its game's total or a side. Two sides of
one game, such as a team's moneyline and its spread, move almost as one, which was not
measured, and nor were two props of one game. ROADMAP.md, Phase 5, has the measurements.
"""

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from statistics import NormalDist

from sportstools.odds.consensus import family
from sportstools.odds.models import FEATURED_MARKETS, MONEYLINE, SPREADS, TOTALS, Event
from sportstools.odds.the_odds_api import NFL
from sportstools.promos import valuation
from sportstools.promos.legs import Leg
from sportstools.promos.models import ParlayBoost
from sportstools.promos.players import Players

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

# How each player prop goes with its game, as the latent link `latent_joint` takes: with
# the over, and with the player's own team covering the spread or winning outright, each
# from the prop's over (or, for an anytime touchdown, its "Yes"). Measured on nflverse's
# player stats and schedules for 2006 to 2025 by `scripts/prop_link.py`, against the line
# a book would most likely set, the middle of the player's other games that season. Each
# link held on the seasons from 2018 on when fitted on the ones before. One within two
# standard errors of nothing, or that the held-out seasons agreed with less than with no
# link, is 0. ROADMAP.md, Phase 5, has the figures.
PROP_LINKS: Mapping[str, Mapping[str, float]] = {
    "player_pass_yds": {TOTALS: 0.336, SPREADS: 0.0, MONEYLINE: 0.0},
    "player_pass_attempts": {TOTALS: 0.093, SPREADS: -0.307, MONEYLINE: -0.324},
    "player_pass_completions": {TOTALS: 0.172, SPREADS: -0.127, MONEYLINE: -0.136},
    "player_pass_tds": {TOTALS: 0.468, SPREADS: 0.263, MONEYLINE: 0.214},
    "player_rush_yds": {TOTALS: 0.060, SPREADS: 0.323, MONEYLINE: 0.329},
    "player_rush_attempts": {TOTALS: 0.0, SPREADS: 0.406, MONEYLINE: 0.421},
    "player_reception_yds": {TOTALS: 0.154, SPREADS: 0.022, MONEYLINE: 0.027},
    "player_receptions": {TOTALS: 0.096, SPREADS: -0.060, MONEYLINE: -0.053},
    "player_anytime_td": {TOTALS: 0.253, SPREADS: 0.201, MONEYLINE: 0.222},
}

# The positions each prop's link was measured for. A quarterback's rushing yards, say,
# were not, so their rushing props are not paired.
_PASSER = frozenset({"QB"})
_CATCHERS = frozenset({"WR", "TE", "RB"})
PROP_POSITIONS: Mapping[str, frozenset[str]] = {
    "player_pass_yds": _PASSER,
    "player_pass_attempts": _PASSER,
    "player_pass_completions": _PASSER,
    "player_pass_tds": _PASSER,
    "player_rush_yds": frozenset({"RB"}),
    "player_rush_attempts": frozenset({"RB"}),
    "player_reception_yds": _CATCHERS,
    "player_receptions": _CATCHERS,
    "player_anytime_td": _CATCHERS,
}

# The outcomes of a prop that count as its over.
_OVERS = frozenset({"over", "yes"})


@dataclass(frozen=True)
class SameGameParlay:
    """Two outcomes of one game, to look up at the book: a side with the total, or a
    player prop with the total or a side. The game's own leg comes first."""

    legs: tuple[Leg, Leg]
    # The fair chance that both win.
    probability: float
    # What the two legs' prices multiply to. The book's price for the pair is its own,
    # and usually shorter.
    separate_price: float
    # What a book that counts the link between the legs as measured would likely offer:
    # the legs multiplied, shortened by as much as the link raises the chance of both. A
    # link that lowers it is not counted as lengthening the price, since a book need not
    # pay more than the legs multiplied. For unlinked legs it is `separate_price`.
    linked_price: float
    # The shortest price worth taking with the boost: below it, the parlay loses money on
    # average, or the price is shorter than the promotion allows and gets no boost.
    break_even: float
    # The expected profit if the book paid `linked_price`, or the longest price the
    # promotion allows when that is shorter, which ranks the pairs.
    expected_value: float

    @property
    def event(self) -> Event:
        return self.legs[0].event

    @property
    def has_prop(self) -> bool:
        """Whether one of the legs is a player prop."""
        return any(leg.market not in FEATURED_MARKETS for leg in self.legs)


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


# The steps the latent link is integrated in. Each is a smooth curve, so this many give the
# chance of both to well within a hundredth of a percentage point.
_STEPS = 64


def latent_joint(first: float, second: float, link: float) -> float:
    """The chance that two outcomes both win, from their chances and a latent link.

    Each outcome is counted as a normal variable falling below the point that gives its
    chance, and `link` is the correlation of the two variables. Unlike a correlation of
    the outcomes themselves, it carries from one line to another: a line far from the
    middle of a player's range is linked by less, counted as won or lost.
    """
    if first <= 0.0 or second <= 0.0:
        return 0.0
    if first >= 1.0 or second >= 1.0:
        return min(first, second)
    normal = NormalDist()
    h, k = normal.inv_cdf(first), normal.inv_cdf(second)

    def density(r: float) -> float:
        rest = 1.0 - r * r
        return math.exp(-(h * h - 2.0 * h * k * r + k * k) / (2.0 * rest)) / math.sqrt(rest)

    # Simpson's rule over the link, from no link to `link`: the chance of both grows from
    # the product of the two by the joint density at each step.
    width = link / _STEPS
    total = density(0.0) + density(link)
    total += sum((4.0 if step % 2 else 2.0) * density(step * width) for step in range(1, _STEPS))
    joint = first * second + total * width / 3.0 / (2.0 * math.pi)
    return min(max(joint, 0.0, first + second - 1.0), first, second)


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


def candidates(
    promotion: ParlayBoost, legs: Sequence[Leg], players: Players | None = None
) -> tuple[SameGameParlay, ...]:
    """Up to `SHOWN` pairs to look up, each the best of its game, best first.

    None when the promotion gives no boost for two legs, or covers no sport the links were
    measured in. A leg shorter than the promotion's shortest leg is left out, and so is a
    pair the book would likely price shorter than its shortest, or one that would need a
    price longer than its longest to be worth taking. A pair whose likely price is past
    its longest is kept: the book's own price may fall inside.

    A player prop is paired only with `players`, where its player is found on one of the
    game's two teams at a position its link was measured for.
    """
    boost = promotion.boost_for(2)
    if boost is None or not MEASURED_SPORTS & set(promotion.sports):
        return ()
    floor = promotion.min_leg_price
    by_game: dict[str, list[Leg]] = {}
    for leg in legs:
        if leg.event.sport in MEASURED_SPORTS and (floor is None or leg.price >= floor):
            by_game.setdefault(leg.event.event_id, []).append(leg)
    best: list[SameGameParlay] = []
    for game in by_game.values():
        pairs = [
            pair
            for first, second, probability in _pairs(game, players)
            if (pair := _pair(promotion, first, second, probability, boost / 100.0)) is not None
        ]
        if pairs:
            best.append(max(pairs, key=lambda pair: pair.expected_value))
    ranked = sorted(best, key=lambda pair: -pair.expected_value)
    return tuple(ranked[:SHOWN])


def _pairs(game: Sequence[Leg], players: Players | None) -> list[tuple[Leg, Leg, float]]:
    """Every pair of one game's legs whose link was measured, with its fair chance."""
    sides = [leg for leg in game if leg.market in SIDES]
    totals = [leg for leg in game if leg.market == TOTALS]
    found = [(side, total, joint_chance(side, total)) for side in sides for total in totals]
    if players is None:
        return found
    for prop in game:
        links = PROP_LINKS.get(family(prop.market))
        placed = _placed(prop, players)
        if links is None or placed is None:
            continue
        over = prop.outcome.name.casefold() in _OVERS
        for total in totals:
            with_over = total.outcome.name.casefold() == "over"
            link = links[TOTALS] * (1.0 if over == with_over else -1.0)
            found.append((total, prop, latent_joint(total.probability, prop.probability, link)))
        for side in sides:
            # A side is the player's team's or the other team's.
            own_team = side.outcome.name == placed
            link = links[side.market] * (1.0 if over == own_team else -1.0)
            found.append((side, prop, latent_joint(side.probability, prop.probability, link)))
    return found


def _placed(prop: Leg, players: Players) -> str | None:
    """The team of the prop's player, where their position's link was measured."""
    name = prop.outcome.description
    positions = PROP_POSITIONS.get(family(prop.market), frozenset())
    found = players.find(name, prop.event) if name else None
    return found.team if found is not None and found.position in positions else None


def _pair(
    promotion: ParlayBoost, first: Leg, second: Leg, probability: float, boost: float
) -> SameGameParlay | None:
    # Each leg's chance is above 0, and so, with a link short of a full one, is the pair's.
    price = valuation.parlay_price([first.price, second.price])
    apart = first.probability * second.probability
    likely = price if probability <= apart else price * apart / probability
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
    return SameGameParlay((first, second), probability, price, likely, needed, value)


def check(promotion: ParlayBoost, parlay: SameGameParlay, price: float) -> SameGameCheck:
    """What `price`, the book's own price for the pair, is worth with the boost."""
    boost = (promotion.boost_for(2) or 0.0) / 100.0
    stake = valuation.largest_boosted_stake(price, boost, promotion.max_stake, promotion.max_extra)
    value = valuation.profit_boost(stake, price, boost, promotion.max_extra).expected_value(
        parlay.probability
    )
    return SameGameCheck(parlay, price, stake, value, promotion.accepts(price))
