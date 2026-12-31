"""What each kind of promotion is worth, as arithmetic on prices and chances.

A price is decimal odds, as in `sportstools.odds.maths`. Every function is pure: none
knows about a sportsbook, a game or where a price came from. ROADMAP.md, Phase 5, has the
table these valuations follow.

A promotion played with one bet comes down to a `Position`: the profit if the bet wins
and the profit if it loses, with the promotion's own value counted in. Its expected value
and its hedge follow from those two figures, whatever the promotion.

A bet on a whole-number line can also push. Its fair chance is then the chance it wins if
it is not a push, so a value worked out from that chance holds for the rest of the time,
and a push has a worth of its own, which `Position.with_push` counts. Where a push can come
is not known here: the chance of one is given.
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass
from itertools import combinations

from sportstools.odds.maths import Hedge

CENTS = 2


@dataclass(frozen=True)
class Position:
    """A promotion's bet: what is staked, and the profit either way before any hedge."""

    # The cash staked, or the face value of a bonus bet.
    stake: float
    profit_if_wins: float
    profit_if_loses: float
    # The profit if it is a push: 0 when the stake comes back and the promotion is used up.
    # None when a push is not counted at all and the bet is made again.
    profit_if_pushes: float | None = 0.0

    def expected_value(self, probability: float, push: float = 0.0) -> float:
        """The expected profit, given the bet's fair chance of winning if it is not a push,
        and the chance it is one."""
        _check_probability(probability)
        value = probability * self.profit_if_wins + (1.0 - probability) * self.profit_if_loses
        return self.with_push(value, push)

    def with_push(self, value: float, push: float) -> float:
        """What `value`, a figure for when the bet is not a push, comes to with the chance of
        one counted. A hedge at the same number pushes with the bet and returns its own stake,
        so this holds for a hedged bet too."""
        _check_probability(push)
        if self.profit_if_pushes is None:
            return value
        return (1.0 - push) * value + push * self.profit_if_pushes

    def hedge(self, hedge_price: float) -> Hedge:
        """The cash bet on the other side that leaves the same profit either way.

        Sportsbooks take stakes in cents, so the stake is rounded and the two profits can
        differ by a few cents.
        """
        _check_price(hedge_price)
        stake = round((self.profit_if_wins - self.profit_if_loses) / hedge_price, CENTS)
        return Hedge(
            stake=stake,
            profit_if_bet_wins=self.profit_if_wins - stake,
            profit_if_hedge_wins=self.profit_if_loses + stake * (hedge_price - 1.0),
        )


def bonus_bet(amount: float, price: float, returned_value: float = 0.0) -> Position:
    """A bonus bet: it costs nothing, and a win pays the profit without the stake.

    Its expected value is the share of the face value it converts to cash, which rises
    with the price. A push gives it back as a bonus bet, and `returned_value` is what one is
    worth for each dollar of its face value.
    """
    _check_amount(amount)
    _check_price(price)
    _check_share(returned_value, "a returned bonus bet's value")
    return Position(amount, amount * (price - 1.0), 0.0, amount * returned_value)


def boosted_price(price: float, boost: float) -> float:
    """The price once a boost is added to the profit: 0.3 is a 30% profit boost."""
    _check_price(price)
    _check_share(boost, "a boost")
    return 1.0 + (price - 1.0) * (1.0 + boost)


def largest_boosted_stake(
    price: float, boost: float, max_stake: float, max_extra: float | None = None
) -> float:
    """The largest stake a boost is worth using on.

    A boost often caps the extra winnings. Past the stake that reaches the cap, every
    further dollar is an ordinary bet at the book's price. The stake is in whole cents.
    """
    _check_amount(max_stake)
    if max_extra is None:
        return max_stake
    _check_amount(max_extra)
    extra_per_dollar = boosted_price(price, boost) - price
    if extra_per_dollar <= 0.0:
        return max_stake
    return min(max_stake, round(max_extra / extra_per_dollar, CENTS))


def profit_boost(
    stake: float, price: float, boost: float, max_extra: float | None = None
) -> Position:
    """A cash bet whose winnings are raised by `boost`, up to `max_extra` dollars more."""
    _check_amount(stake)
    extra = stake * (boosted_price(price, boost) - price)
    if max_extra is not None:
        _check_amount(max_extra)
        extra = min(extra, max_extra)
    return Position(stake, stake * (price - 1.0) + extra, -stake)


def no_sweat(stake: float, price: float, refund_value: float) -> Position:
    """A cash bet that is refunded if it loses.

    `refund_value` is what the refund is worth for each dollar staked: 1 for a full
    refund in cash, and less for a refund in bonus bets, which convert to cash at a
    discount.
    """
    _check_amount(stake)
    _check_price(price)
    _check_share(refund_value, "a refund's value")
    return Position(stake, stake * (price - 1.0), stake * (refund_value - 1.0))


def bet_and_get(
    stake: float, price: float, bonus_value: float, *, requires_win: bool = False
) -> Position:
    """A qualifying cash bet that earns a reward worth `bonus_value` dollars.

    The reward is bonus bets at their share of face value, or something else at the
    owner's own value for it. Most pay it whatever the result. `requires_win` is the kind
    that pays it only if the qualifying bet wins. A stake the terms let be wagered over
    several bets is treated as one bet at `price`, as a deposit match's wagering is.

    A push returns the stake and is counted as earning no reward, of either kind: the terms
    differ, and this is the careful reading.
    """
    _check_amount(stake)
    _check_amount(bonus_value)
    _check_price(price)
    return Position(
        stake,
        stake * (price - 1.0) + bonus_value,
        -stake + (0.0 if requires_win else bonus_value),
    )


def deposit_match(bonus: float, wagering: float, price: float) -> Position:
    """A bonus that is released once `wagering` dollars have been bet.

    The wagering is treated as one bet at `price`. Spread over several bets at prices
    like it, the expected cost is the same and the swings are smaller. A bet that pushes is
    counted as not wagered, so it is made again and a push changes nothing in the value.
    """
    _check_amount(bonus)
    _check_amount(wagering)
    _check_price(price)
    return Position(wagering, wagering * (price - 1.0) + bonus, bonus - wagering, None)


def early_win(stake: float, price: float) -> Position:
    """A cash moneyline that is paid as a win once its team leads by a margin.

    The bet is an ordinary one. What the promotion changes is how often it is paid: the
    team's chance of winning and its chance of leading by the margin and losing, added, as
    `paid_chance` gives it.
    """
    _check_amount(stake)
    _check_price(price)
    return Position(stake, stake * (price - 1.0), -stake)


def paid_chance(probability: float, lead_and_lose: float) -> float:
    """How often an Early Win bet is paid: the team wins, or it leads by the margin and loses."""
    _check_probability(probability)
    _check_probability(lead_and_lose)
    if probability + lead_and_lose > 1.0:
        raise ValueError("a team that wins cannot also lead and lose")
    return probability + lead_and_lose


def early_win_hedged(
    hedge: Hedge, hedge_price: float, probability: float, lead_and_lose: float
) -> float:
    """The expected profit of an Early Win bet with the other team's moneyline as a hedge.

    `hedge` evens out the team winning and the team losing without the lead. When the team
    leads by the margin and loses, both bets are paid: the first as a win, and the hedge as
    the winner it is, for the stake times its price more than the first bet winning alone.
    """
    paid_chance(probability, lead_and_lose)
    both = both_paid(hedge, hedge_price)
    neither_lead = 1.0 - probability - lead_and_lose
    return (
        probability * hedge.profit_if_bet_wins
        + lead_and_lose * both
        + neither_lead * hedge.profit_if_hedge_wins
    )


def both_paid(hedge: Hedge, hedge_price: float) -> float:
    """The profit when an Early Win bet and its hedge are both paid: the team led by the
    margin and lost."""
    _check_price(hedge_price)
    return hedge.profit_if_bet_wins + hedge.stake * hedge_price


def parlay_price(prices: Sequence[float]) -> float:
    """The price of a parlay: the product of its legs' prices."""
    if not prices:
        raise ValueError("a parlay has at least one leg")
    for price in prices:
        _check_price(price)
    return math.prod(prices)


def parlay_probability(probabilities: Sequence[float]) -> float:
    """The chance that every leg wins, treating the legs as independent.

    Legs from different games are close to independent. Legs from the same game are not,
    so this does not price a same-game parlay.
    """
    if not probabilities:
        raise ValueError("a parlay has at least one leg")
    for probability in probabilities:
        _check_probability(probability)
    return math.prod(probabilities)


def parlay_boost(
    stake: float,
    prices: Sequence[float],
    probabilities: Sequence[float],
    boost: float,
    max_extra: float | None = None,
) -> float:
    """The expected profit of a boosted parlay.

    A parlay carries every leg's margin, so the boost has to be larger than the margins
    together before the bet is worth making. Often it is not.
    """
    _check_legs(prices, probabilities)
    position = profit_boost(stake, parlay_price(prices), boost, max_extra)
    return position.expected_value(parlay_probability(probabilities))


def parlay_boost_with_pushes(  # noqa: PLR0913, PLR0917 - a leg's three figures, and the boost's
    stake: float,
    prices: Sequence[float],
    probabilities: Sequence[float],
    pushes: Sequence[float],
    boosts: Sequence[float],
    max_extra: float | None = None,
) -> float:
    """The expected profit of a boosted parlay whose legs can push, over every way they can.

    `pushes` is each leg's chance of a push, and `probabilities` its chance to win if it is
    not one. A leg that pushes comes out, and the rest are paid at the product of their own
    prices, at `boosts[n]` for the `n` legs left, so `boosts` runs from no leg to every one.
    With every leg out the stake comes back.

    Without the boost, a dollar comes back on average as the product, over the legs, of what
    each returns: its price when it wins, and 1 when it pushes. The boost adds its share of
    the profit, which depends on how many legs are left and not on which, so the ways are
    summed by their number (`_by_pushes`) and not one by one. Only a cap on the extra depends
    on which. The stake is the most that keeps the whole parlay inside its cap, and a
    shortened parlay has a shorter price, so the cap can bind on one only where fewer legs
    get a larger boost, or by the half cent the stake is rounded to. Those are summed one by
    one (`_capped_extra`).
    """
    _check_legs(prices, probabilities)
    _check_legs(prices, pushes)
    if len(boosts) != len(prices) + 1:
        raise ValueError("a parlay needs a boost for each number of legs left, from none to all")
    _check_amount(stake)
    price = parlay_price(prices)
    for chance in (*probabilities, *pushes):
        _check_probability(chance)
    wins = [chance * (1.0 - push) for chance, push in zip(probabilities, pushes, strict=True)]
    returns = [win * each for win, each in zip(wins, prices, strict=True)]
    value = stake * (
        math.prod(paid + push for paid, push in zip(returns, pushes, strict=True)) - 1.0
    )
    can_push = [index for index, push in enumerate(pushes) if push > 0.0]
    # The most legs that can push with a boost still given for the rest.
    most = max((out for out in range(len(can_push) + 1) if boosts[-1 - out] > 0.0), default=-1)
    paid_by, chance_by = _by_pushes(returns, pushes, most), _by_pushes(wins, pushes, most)
    for out in range(most + 1):
        extra = stake * boosts[-1 - out]
        if max_extra is not None:
            # No parlay with a leg out pays more than the one its shortest leg came out of.
            longest = price / min(prices[index] for index in can_push) if out else price
            if extra * (longest - 1.0) > max_extra:
                value += _capped_extra(extra, prices, wins, pushes, out, max_extra)
                continue
        value += extra * (paid_by[out] - chance_by[out])
    return value


def _by_pushes(stays: Sequence[float], pushes: Sequence[float], most: int) -> list[float]:
    """For each number of legs out, from none to `most`: the sum, over every choice of that
    many legs, of the product of their chances to push and the other legs' `stays`."""
    sums = [1.0] + [0.0] * most
    for stay, push in zip(stays, pushes, strict=True):
        for out in range(most, 0, -1):
            sums[out] = sums[out] * stay + sums[out - 1] * push
        sums[0] *= stay
    return sums


def _capped_extra(  # noqa: PLR0913, PLR0917 - what each way for the legs to push is worked out from
    extra: float,
    prices: Sequence[float],
    wins: Sequence[float],
    pushes: Sequence[float],
    out: int,
    max_extra: float,
) -> float:
    """What a boost adds on average when `out` legs push and the rest win, with the most it
    adds to one win. `extra` is what it adds for each dollar of profit a dollar makes."""
    can_push = [index for index, push in enumerate(pushes) if push > 0.0]
    total = 0.0
    for gone in combinations(can_push, out):
        price = chance = 1.0
        for index, (each, win, push) in enumerate(zip(prices, wins, pushes, strict=True)):
            if index in gone:
                chance *= push
            else:
                chance *= win
                price *= each
        total += chance * min(extra * (price - 1.0), max_extra)
    return total


def one_leg_loses(probabilities: Sequence[float]) -> float:
    """The chance that exactly one leg of a parlay loses, treating the legs as independent."""
    chances = tuple(probabilities)
    for probability in chances:
        _check_probability(probability)
    return sum(
        (1.0 - probability) * math.prod(chances[:index] + chances[index + 1 :])
        for index, probability in enumerate(chances)
    )


def parlay_insurance(
    stake: float, prices: Sequence[float], probabilities: Sequence[float], refund_value: float
) -> float:
    """The expected profit of a parlay that is refunded when exactly one leg loses.

    `refund_value` is what the refund is worth for each dollar staked, as in `no_sweat`.
    """
    _check_amount(stake)
    _check_legs(prices, probabilities)
    _check_share(refund_value, "a refund's value")
    wins = parlay_probability(probabilities)
    return stake * (wins * parlay_price(prices) - 1.0 + one_leg_loses(probabilities) * refund_value)


def parlay_insurance_with_pushes(
    stake: float,
    prices: Sequence[float],
    probabilities: Sequence[float],
    pushes: Sequence[float],
    refund_value: float,
) -> float:
    """The expected profit of an insured parlay whose legs can push, over every way they can.

    The figures are as `parlay_boost_with_pushes` takes them. A leg that pushes comes out,
    and the rest are paid at the product of their own prices. No refund is counted once one
    has: the legs left are fewer than the promotion asks for.
    """
    _check_amount(stake)
    _check_legs(prices, probabilities)
    _check_legs(prices, pushes)
    _check_share(refund_value, "a refund's value")
    returned = none_pushes = 1.0
    for price, chance, push in zip(prices, probabilities, pushes, strict=True):
        _check_price(price)
        _check_probability(push)
        returned *= chance * (1.0 - push) * price + push
        none_pushes *= 1.0 - push
    refunded = none_pushes * one_leg_loses(probabilities)
    return stake * (returned - 1.0 + refunded * refund_value)


def _check_legs(prices: Sequence[float], probabilities: Sequence[float]) -> None:
    if len(prices) != len(probabilities):
        raise ValueError("a parlay needs one price and one chance for each leg")


def _check_price(price: float) -> None:
    if not math.isfinite(price) or price <= 1.0:
        raise ValueError(f"a decimal price is above 1, not {price!r}")


def _check_probability(probability: float) -> None:
    if not 0.0 <= probability <= 1.0:
        raise ValueError(f"a probability is between 0 and 1, not {probability!r}")


def _check_amount(amount: float) -> None:
    if not math.isfinite(amount) or amount < 0.0:
        raise ValueError(f"an amount of money is zero or more, not {amount!r}")


def _check_share(share: float, what: str) -> None:
    if not math.isfinite(share) or share < 0.0:
        raise ValueError(f"{what} is zero or more, not {share!r}")
