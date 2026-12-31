import math
import random
from collections.abc import Iterator
from itertools import product

import pytest

from sportstools.odds.maths import equal_profit_hedge, expected_value
from sportstools.promos import valuation
from sportstools.promos.valuation import Position


def test_a_position_is_valued_by_its_two_results() -> None:
    position = Position(10.0, 15.0, -10.0)

    assert position.expected_value(0.4) == pytest.approx(0.4 * 15.0 - 0.6 * 10.0)
    assert position.expected_value(1.0) == 15.0
    with pytest.raises(ValueError, match="probability"):
        position.expected_value(1.2)


def test_a_position_is_hedged_to_the_same_profit_either_way() -> None:
    # Up 150 or down 50: 100 at even money on the other side leaves 50 either way.
    hedge = Position(50.0, 150.0, -50.0).hedge(2.0)

    assert hedge.stake == 100.0
    assert hedge.profit_if_bet_wins == 50.0
    assert hedge.profit_if_hedge_wins == 50.0
    assert hedge.guaranteed == 50.0


def test_a_hedge_stake_is_rounded_to_cents() -> None:
    hedge = Position(25.0, 70.0, 0.0).hedge(1.3)

    assert hedge.stake == 53.85
    assert hedge.profit_if_bet_wins == pytest.approx(16.15)
    assert hedge.profit_if_hedge_wins == pytest.approx(53.85 * 0.3)
    with pytest.raises(ValueError, match="price"):
        Position(25.0, 70.0, 0.0).hedge(1.0)


def test_a_bonus_bet_pays_only_the_profit() -> None:
    position = valuation.bonus_bet(25.0, 3.8)

    assert position == Position(25.0, pytest.approx(70.0), 0.0)
    # The odds library values a bonus bet the same way.
    assert position.expected_value(0.25) == pytest.approx(
        expected_value(25.0, 3.8, 0.25, stake_returned=False)
    )
    exact = equal_profit_hedge(25.0, 3.8, 1.3, stake_returned=False)
    assert position.hedge(1.3).guaranteed == pytest.approx(exact.guaranteed, abs=0.01)


def test_a_bonus_bet_converts_more_at_longer_prices() -> None:
    # At a fair price, the cash share is 1 - 1/price.
    short = valuation.bonus_bet(100.0, 1.5).expected_value(1 / 1.5)
    long = valuation.bonus_bet(100.0, 5.0).expected_value(1 / 5.0)

    assert short == pytest.approx(100.0 / 3)
    assert long == pytest.approx(80.0)


def test_a_boost_raises_the_profit() -> None:
    assert valuation.boosted_price(2.5, 0.3) == pytest.approx(2.95)
    assert valuation.boosted_price(2.5, 0.0) == 2.5
    with pytest.raises(ValueError, match="boost"):
        valuation.boosted_price(2.5, -0.1)


def test_a_profit_boost() -> None:
    position = valuation.profit_boost(50.0, 2.5, 0.3)

    assert position == Position(50.0, pytest.approx(97.5), -50.0)
    assert position.expected_value(0.4) == pytest.approx(
        expected_value(50.0, valuation.boosted_price(2.5, 0.3), 0.4)
    )


def test_a_profit_boost_with_capped_extra_winnings() -> None:
    # The boost would add 22.50, but the promotion adds 10 at most.
    assert valuation.profit_boost(50.0, 2.5, 0.3, max_extra=10.0) == Position(50.0, 85.0, -50.0)
    assert valuation.profit_boost(10.0, 2.5, 0.3, max_extra=10.0) == Position(
        10.0, pytest.approx(19.5), -10.0
    )


def test_the_largest_stake_worth_boosting() -> None:
    assert valuation.largest_boosted_stake(2.5, 0.3, 50.0) == 50.0
    # Each dollar staked earns 0.45 extra, so the cap of 9 is reached at 20.
    assert valuation.largest_boosted_stake(2.5, 0.3, 50.0, max_extra=9.0) == pytest.approx(20.0)
    assert valuation.largest_boosted_stake(2.5, 0.3, 50.0, max_extra=90.0) == 50.0
    assert valuation.largest_boosted_stake(2.5, 0.0, 50.0, max_extra=9.0) == 50.0


def test_a_no_sweat_bet_gets_part_of_a_losing_stake_back() -> None:
    position = valuation.no_sweat(100.0, 3.0, 0.7)

    assert position == Position(100.0, 200.0, pytest.approx(-30.0))
    # The normal expected value, plus the refund's value times the chance of losing.
    assert position.expected_value(0.3) == pytest.approx(
        expected_value(100.0, 3.0, 0.3) + 0.7 * 70.0
    )
    assert valuation.no_sweat(100.0, 3.0, 1.0).profit_if_loses == 0.0
    with pytest.raises(ValueError, match="refund"):
        valuation.no_sweat(100.0, 3.0, -0.5)


def test_a_bet_and_get_adds_the_bonus_either_way() -> None:
    position = valuation.bet_and_get(5.0, 1.5, 105.0)

    assert position == Position(5.0, 107.5, 100.0)
    # The bonus, minus the expected loss on the qualifying bet.
    assert position.expected_value(0.6) == pytest.approx(105.0 + expected_value(5.0, 1.5, 0.6))


def test_a_bet_and_get_that_needs_a_win() -> None:
    position = valuation.bet_and_get(5.0, 1.5, 105.0, requires_win=True)

    assert position == Position(5.0, 107.5, -5.0)
    assert position.expected_value(0.6) == pytest.approx(0.6 * 107.5 - 0.4 * 5.0)


def test_a_deposit_match_costs_the_margin_on_its_wagering() -> None:
    position = valuation.deposit_match(100.0, 1000.0, 1.9)

    # A push is not counted as wagered, so it has no worth of its own.
    made_again = Position(1000.0, pytest.approx(1000.0), -900.0, None)
    assert position == made_again
    # The bonus, minus the expected cost of the wagering: 5% of 1,000 here.
    assert position.expected_value(0.5) == pytest.approx(100.0 - 50.0)
    assert position.expected_value(1 / 1.9) == pytest.approx(100.0)


def test_an_early_win_is_an_ordinary_bet_paid_more_often() -> None:
    position = valuation.early_win(25.0, 2.5)

    assert position == Position(25.0, pytest.approx(37.5), -25.0)
    # Paid as a win when the team wins, 40%, or leads by the margin and loses, 15%.
    paid = valuation.paid_chance(0.4, 0.15)
    assert paid == pytest.approx(0.55)
    assert position.expected_value(paid) == pytest.approx(0.55 * 37.5 - 0.45 * 25.0)


def test_a_team_cannot_win_and_lead_and_lose_more_than_every_time() -> None:
    with pytest.raises(ValueError, match="cannot also lead and lose"):
        valuation.paid_chance(0.9, 0.2)
    with pytest.raises(ValueError, match="probability"):
        valuation.paid_chance(0.5, -0.1)
    with pytest.raises(ValueError, match="probability"):
        valuation.paid_chance(1.5, 0.0)


def test_an_early_win_with_a_hedge_is_paid_twice_when_its_team_leads_and_loses() -> None:
    position = valuation.early_win(25.0, 2.5)
    hedge = position.hedge(1.6)

    # The hedge evens out the team winning and losing without the lead.
    assert hedge.stake == pytest.approx(39.06)
    assert hedge.profit_if_bet_wins == pytest.approx(37.5 - 39.06)
    assert hedge.profit_if_hedge_wins == pytest.approx(-25.0 + 39.06 * 0.6)
    # Leading and losing pays the bet as a win and the hedge as the winner it is.
    both = valuation.both_paid(hedge, 1.6)
    assert both == pytest.approx(37.5 + 39.06 * 0.6)
    assert valuation.early_win_hedged(hedge, 1.6, 0.4, 0.15) == pytest.approx(
        0.4 * hedge.profit_if_bet_wins + 0.15 * both + 0.45 * hedge.profit_if_hedge_wins
    )
    # With no chance of leading and losing, it is an ordinary hedged bet.
    assert valuation.early_win_hedged(hedge, 1.6, 0.4, 0.0) == pytest.approx(
        0.4 * hedge.profit_if_bet_wins + 0.6 * hedge.profit_if_hedge_wins
    )
    with pytest.raises(ValueError, match="cannot also lead and lose"):
        valuation.early_win_hedged(hedge, 1.6, 0.9, 0.2)


def test_parlay_price_and_chance() -> None:
    assert valuation.parlay_price([2.0, 1.5, 3.0]) == pytest.approx(9.0)
    assert valuation.parlay_probability([0.5, 0.6, 0.3]) == pytest.approx(0.09)
    with pytest.raises(ValueError, match="at least one leg"):
        valuation.parlay_price([])
    with pytest.raises(ValueError, match="at least one leg"):
        valuation.parlay_probability([])
    with pytest.raises(ValueError, match="price"):
        valuation.parlay_price([2.0, 1.0])
    with pytest.raises(ValueError, match="probability"):
        valuation.parlay_probability([0.5, 1.5])


def test_a_parlay_boost_has_to_beat_every_leg_s_margin() -> None:
    # Three legs at 1.9 that each win half the time: the parlay holds back 14%.
    prices, chances = [1.9, 1.9, 1.9], [0.5, 0.5, 0.5]
    price = 1.9**3

    small = valuation.parlay_boost(10.0, prices, chances, 0.1)
    large = valuation.parlay_boost(10.0, prices, chances, 0.25)
    capped = valuation.parlay_boost(10.0, prices, chances, 0.25, max_extra=5.0)

    assert small == pytest.approx(10.0 * (0.125 * (1 + (price - 1) * 1.1) - 1))
    assert small < 0 < large
    assert capped == pytest.approx(0.125 * (10.0 * (price - 1) + 5.0) - 0.875 * 10.0)
    with pytest.raises(ValueError, match="each leg"):
        valuation.parlay_boost(10.0, prices, [0.5, 0.5], 0.1)


def test_the_chance_that_exactly_one_leg_loses() -> None:
    assert valuation.one_leg_loses([0.5, 0.5]) == pytest.approx(0.5)
    assert valuation.one_leg_loses([0.9, 0.8, 0.5]) == pytest.approx(
        0.1 * 0.8 * 0.5 + 0.9 * 0.2 * 0.5 + 0.9 * 0.8 * 0.5
    )
    with pytest.raises(ValueError, match="probability"):
        valuation.one_leg_loses([0.9, -0.1])


def test_parlay_insurance_refunds_when_one_leg_loses() -> None:
    prices, chances = [2.0, 2.0], [0.48, 0.48]

    value = valuation.parlay_insurance(25.0, prices, chances, 0.7)

    wins = 0.48 * 0.48
    one_loses = 2 * 0.48 * 0.52
    assert value == pytest.approx(25.0 * (wins * 4.0 - 1.0) + one_loses * 0.7 * 25.0)
    assert valuation.parlay_insurance(25.0, prices, chances, 0.0) == pytest.approx(
        25.0 * (wins * 4.0 - 1.0)
    )


@pytest.mark.parametrize("amount", [-1.0, float("nan"), float("inf")])
def test_amounts_of_money_are_checked(amount: float) -> None:
    with pytest.raises(ValueError, match="amount of money"):
        valuation.bonus_bet(amount, 2.0)
    with pytest.raises(ValueError, match="amount of money"):
        valuation.profit_boost(amount, 2.0, 0.3)
    with pytest.raises(ValueError, match="amount of money"):
        valuation.profit_boost(10.0, 2.0, 0.3, max_extra=amount)
    with pytest.raises(ValueError, match="amount of money"):
        valuation.largest_boosted_stake(2.0, 0.3, 10.0, max_extra=amount)
    with pytest.raises(ValueError, match="amount of money"):
        valuation.deposit_match(amount, 100.0, 2.0)
    with pytest.raises(ValueError, match="amount of money"):
        valuation.bet_and_get(5.0, 2.0, amount)
    with pytest.raises(ValueError, match="amount of money"):
        valuation.parlay_insurance(amount, [2.0], [0.5], 0.7)
    with pytest.raises(ValueError, match="amount of money"):
        valuation.early_win(amount, 2.0)


@pytest.mark.parametrize("price", [1.0, 0.5, float("nan")])
def test_prices_are_checked(price: float) -> None:
    with pytest.raises(ValueError, match="price"):
        valuation.bonus_bet(25.0, price)
    with pytest.raises(ValueError, match="price"):
        valuation.no_sweat(25.0, price, 0.7)
    with pytest.raises(ValueError, match="price"):
        valuation.bet_and_get(5.0, price, 100.0)
    with pytest.raises(ValueError, match="price"):
        valuation.deposit_match(100.0, 1000.0, price)
    with pytest.raises(ValueError, match="price"):
        valuation.early_win(25.0, price)
    with pytest.raises(ValueError, match="price"):
        valuation.both_paid(valuation.early_win(25.0, 2.0).hedge(2.0), price)


def test_a_push_scales_a_value_and_adds_its_own_worth() -> None:
    # Half the time a push, which returns the stake and is worth nothing.
    boost = valuation.profit_boost(50.0, 2.0, 0.3)
    # Half the time a push, which gives back a bonus bet counted at 70%.
    bonus = valuation.bonus_bet(100.0, 3.0, 0.7)
    # A pushed bet is made again, so the value is the same with it.
    match = valuation.deposit_match(100.0, 500.0, 2.0)

    without, boosted = boost.expected_value(0.5), boost.expected_value(0.5, 0.5)
    returned = bonus.expected_value(0.4, 0.5)
    once, again = match.expected_value(0.48), match.expected_value(0.48, 0.5)

    assert boosted == pytest.approx(0.5 * without)
    assert returned == pytest.approx(0.5 * 80.0 + 0.5 * 70.0)
    assert again == once
    with pytest.raises(ValueError, match="between 0 and 1"):
        boost.expected_value(0.5, 1.5)
    with pytest.raises(ValueError, match="bonus bet's value"):
        valuation.bonus_bet(100.0, 3.0, -0.1)


Ways = Iterator[tuple[float, list[str]]]


def every_way(probabilities: list[float], pushes: list[float]) -> Ways:
    """Every way a parlay's legs can end, each with its chance: "win", "lose" or "push"."""
    for ends in product(("win", "lose", "push"), repeat=len(pushes)):
        chance = 1.0
        for end, probability, push in zip(ends, probabilities, pushes, strict=True):
            chance *= {
                "win": probability * (1.0 - push),
                "lose": (1.0 - probability) * (1.0 - push),
                "push": push,
            }[end]
        yield chance, list(ends)


def left_price(prices: list[float], ends: list[str]) -> float:
    """What the legs that won multiply to: 1 when every leg pushed."""
    return math.prod(price for price, end in zip(prices, ends, strict=True) if end == "win")


def boosted_every_way(
    stake: float,
    legs: tuple[list[float], list[float], list[float]],
    boosts: list[float],
    max_extra: float | None,
) -> float:
    """A boosted parlay's expected profit, by trying every outcome of every leg."""
    prices, probabilities, pushes = legs
    total = 0.0
    for chance, ends in every_way(probabilities, pushes):
        if "lose" in ends:
            total -= chance * stake
            continue
        profit = stake * (left_price(prices, ends) - 1.0)
        extra = profit * boosts[ends.count("win")]
        total += chance * (profit + (extra if max_extra is None else min(extra, max_extra)))
    return total


def insured_every_way(
    stake: float, legs: tuple[list[float], list[float], list[float]], refund_value: float
) -> float:
    prices, probabilities, pushes = legs
    total = 0.0
    for chance, ends in every_way(probabilities, pushes):
        if "lose" not in ends:
            total += chance * stake * (left_price(prices, ends) - 1.0)
        elif ends.count("lose") == 1 and "push" not in ends:
            total += chance * stake * (refund_value - 1.0)
        else:
            total -= chance * stake
    return total


def made_up_legs(seed: int, count: int) -> tuple[list[float], list[float], list[float]]:
    """Prices, fair chances and push chances for a made-up parlay. About a third of the legs
    cannot push."""
    pick = random.Random(seed)  # noqa: S311 - made-up figures for a test
    prices = [round(pick.uniform(1.05, 4.5), 3) for _ in range(count)]
    chances = [min(0.97, pick.uniform(0.9, 1.0) / price) for price in prices]
    pushes = [pick.choice([0.0, 0.03, 0.1, 0.35]) for _ in range(count)]
    return prices, chances, pushes


# The boost with each number of legs left, from none to five.
BOOSTS = {
    "for five legs alone": [0.0, 0.0, 0.0, 0.0, 0.0, 0.5],
    "for three or more": [0.0, 0.0, 0.0, 0.3, 0.3, 0.3],
    "that grows": [0.0, 0.0, 0.05, 0.1, 0.2, 0.4],
    "a single keeps": [0.0, 0.25, 0.25, 0.25, 0.25, 0.25],
    "with a gap": [0.0, 0.0, 0.6, 0.0, 0.1, 0.2],
    "larger for fewer legs": [0.0, 0.0, 1.5, 0.9, 0.4, 0.1],
    "none": [0.0] * 6,
}


@pytest.mark.parametrize("max_extra", [None, 5.0, 40.0, 1000.0])
@pytest.mark.parametrize("schedule", BOOSTS.values(), ids=BOOSTS)
def test_a_boosted_parlay_with_pushes_matches_every_outcome_tried(
    schedule: list[float], max_extra: float | None
) -> None:
    for seed in range(12):
        count = 2 + seed % 4
        legs = made_up_legs(seed, count)
        # The boosts for the legs left, up to every leg of this parlay.
        boosts = schedule[-count - 1 :] if schedule[-1] > schedule[1] else schedule[: count + 1]
        # Once at the stake a cap allows the whole parlay, which can still bind on a shorter
        # one with a larger boost, and once at a stake past it.
        price = math.prod(legs[0])
        for stake in (
            valuation.largest_boosted_stake(price, boosts[-1], 25.0, max_extra),
            25.0,
        ):
            expected = boosted_every_way(stake, legs, boosts, max_extra)

            found = valuation.parlay_boost_with_pushes(stake, *legs, boosts, max_extra)

            assert found == pytest.approx(expected, abs=1e-9)


def test_an_insured_parlay_with_pushes_matches_every_outcome_tried() -> None:
    for seed in range(24):
        legs = made_up_legs(seed, 2 + seed % 4)
        expected = insured_every_way(25.0, legs, 0.7)

        found = valuation.parlay_insurance_with_pushes(25.0, *legs, 0.7)

        assert found == pytest.approx(expected, abs=1e-9)


def test_a_parlay_whose_legs_cannot_push_is_worth_what_it_was() -> None:
    prices, chances, _ = made_up_legs(3, 3)
    never = [0.0, 0.0, 0.0]

    boosted = valuation.parlay_boost_with_pushes(
        25.0, prices, chances, never, [0.0, 0.3, 0.3, 0.3], 9.0
    )
    insured = valuation.parlay_insurance_with_pushes(25.0, prices, chances, never, 0.7)

    usual_boost = valuation.parlay_boost(25.0, prices, chances, 0.3, 9.0)
    usual_insurance = valuation.parlay_insurance(25.0, prices, chances, 0.7)
    assert boosted == pytest.approx(usual_boost)
    assert insured == pytest.approx(usual_insurance)


def test_a_parlay_whose_every_leg_pushes_returns_the_stake() -> None:
    always = [1.0, 1.0]

    boosted = valuation.parlay_boost_with_pushes(
        25.0, [2.0, 3.0], [0.5, 0.3], always, [0.0, 0.5, 0.5]
    )
    insured = valuation.parlay_insurance_with_pushes(25.0, [2.0, 3.0], [0.5, 0.3], always, 0.7)

    assert (boosted, insured) == (0.0, 0.0)


def test_a_parlay_with_pushes_needs_a_figure_for_each_leg() -> None:
    with pytest.raises(ValueError, match="one chance for each leg"):
        valuation.parlay_boost_with_pushes(10.0, [2.0, 2.0], [0.5, 0.5], [0.1], [0.0, 0.0, 0.1])
    with pytest.raises(ValueError, match="each number of legs left"):
        valuation.parlay_boost_with_pushes(10.0, [2.0, 2.0], [0.5, 0.5], [0.1, 0.0], [0.1])
    with pytest.raises(ValueError, match="between 0 and 1"):
        valuation.parlay_insurance_with_pushes(10.0, [2.0, 2.0], [0.5, 0.5], [0.1, 1.2], 0.7)
