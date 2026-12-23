"""The stake limits the bankroll rules allow, worked out from made-up rules and bets."""

import pytest

from sportstools.bets.bankroll import BankrollRules, Standing, standing
from sportstools.bets.models import Bet
from sportstools.smart_bets.finder import Stake, StakeLimits, size_stakes
from sportstools.smart_bets.rules import (
    LOSS_LIMIT_REACHED,
    NO_BUDGET,
    OPEN_BETS_AT_LIMIT,
    StakePlan,
    plan_from_rules,
)
from tests.bets.builders import NOW, bet, parlay, settled
from tests.odds.fakes import EVENT_ID, OTHER_EVENT_ID
from tests.smart_bets.builders import bet as smart_bet

RULES = BankrollRules(budget=500, max_stake=25, loss_limit=100)
# A week of its own, to tell a spent budget from a loss limit that is reached.
SMALL = BankrollRules(budget=50, max_stake=25, loss_limit=50, loss_period="week")
LAST_MONTH = NOW.replace(month=11)


def standing_with(*bets: Bet, rules: BankrollRules = RULES) -> Standing:
    numbered = [item.model_copy(update={"id": number}) for number, item in enumerate(bets, 1)]
    return standing(rules, numbered, NOW)


def test_before_any_bet_the_limits_are_the_rules_themselves() -> None:
    plan = plan_from_rules(standing_with())

    assert plan == StakePlan(StakeLimits(500.0, 25.0, 100.0), from_rules=True)


def test_results_and_open_bets_move_the_limits() -> None:
    # $40 lost this month, and $20 still on an open bet.
    now = standing_with(settled("lost", stake=40), bet(stake=20))

    plan = plan_from_rules(now)

    assert plan.limits == StakeLimits(
        budget=440.0, max_stake=25.0, loss_room=40.0, on_games={EVENT_ID: 20.0}
    )
    assert plan.withheld is None


def test_open_bets_count_toward_the_maximum_stake_on_their_own_game() -> None:
    now = standing_with(
        bet(stake=10),
        bet(stake=5, selection="Dallas Cowboys", point=6.5),
        bet(stake=8, event_id=OTHER_EVENT_ID),
        # None of the owner's money is on a bonus bet, so it takes no room on its game.
        bet(stake=50, bonus_bet=True),
        # A settled bet is no longer riding on anything.
        settled("won", stake=12),
    )

    plan = plan_from_rules(now)

    assert plan.limits is not None
    assert plan.limits.on_games == {EVENT_ID: 15.0, OTHER_EVENT_ID: 8.0}
    assert plan.limits.on_game(EVENT_ID) == 15.0
    assert plan.limits.on_game("a game with no bets") == 0.0
    assert plan.unmatched == ()


def test_an_open_bet_in_the_owners_words_names_no_game() -> None:
    words = {"event": "Cowboys at Chiefs", "event_id": None}
    now = standing_with(bet(stake=10, **words), bet(stake=10, bonus_bet=True, **words))

    plan = plan_from_rules(now)

    assert plan.limits is not None
    assert plan.limits.on_games == {}
    assert [item.id for item in plan.unmatched] == [1]


def test_an_open_parlay_counts_whole_and_once_on_each_game_of_its_legs() -> None:
    now = standing_with(
        # Three legs on two games, as a same-game parlay with a leg on another game.
        parlay(EVENT_ID, EVENT_ID, OTHER_EVENT_ID, stake=10),
        # The first of those games, reached by a bet of its own and a same-game parlay too.
        bet(stake=5),
        parlay(EVENT_ID, EVENT_ID, stake=2),
    )

    plan = plan_from_rules(now)

    assert plan.limits is not None
    assert plan.limits.on_games == {EVENT_ID: 17.0, OTHER_EVENT_ID: 10.0}
    assert (plan.unmatched, plan.part_matched) == ((), ())
    # The parlay's $10 is at risk once, whatever number of games it is on.
    assert (plan.limits.budget, plan.limits.loss_room) == (483.0, 83.0)


def test_a_parlay_that_takes_none_of_the_owners_money_or_has_ended_counts_on_no_game() -> None:
    now = standing_with(
        parlay(EVENT_ID, OTHER_EVENT_ID, stake=10, bonus_bet=True),
        parlay(EVENT_ID, stake=10, bonus_bet=True, leg_count=2),
        parlay(EVENT_ID, stake=10, leg_count=2, result="won", settled=NOW),
    )

    plan = plan_from_rules(now)

    assert plan.limits is not None
    assert plan.limits.on_games == {}
    assert (plan.unmatched, plan.part_matched) == ((), ())


def test_a_parlay_with_a_leg_not_matched_counts_on_its_matched_legs_and_is_kept_apart() -> None:
    now = standing_with(
        parlay(EVENT_ID, OTHER_EVENT_ID, stake=10, leg_count=3),
        # None of its legs is matched, so it names no game at all.
        parlay(stake=5, leg_count=2),
        # Logged with --game, so it names one, though how many legs it has is not known.
        parlay(stake=4, leg_count=None, event_id=EVENT_ID),
    )

    plan = plan_from_rules(now)

    assert plan.limits is not None
    assert plan.limits.on_games == {EVENT_ID: 14.0, OTHER_EVENT_ID: 10.0}
    assert [item.id for item in plan.part_matched] == [1, 3]
    assert [item.id for item in plan.unmatched] == [2]


def test_a_parlay_logged_with_its_game_counts_there_once_with_its_legs() -> None:
    plan = plan_from_rules(standing_with(parlay(EVENT_ID, EVENT_ID, stake=6, event_id=EVENT_ID)))

    assert plan.limits is not None
    assert plan.limits.on_games == {EVENT_ID: 6.0}
    assert plan.part_matched == ()


def test_room_before_the_loss_limit_below_the_maximum_stake_holds_each_stake() -> None:
    plan = plan_from_rules(standing_with(settled("lost", stake=90)))

    assert plan.limits == StakeLimits(budget=410.0, max_stake=25.0, loss_room=10.0)
    (sized,) = size_stakes([smart_bet(+100, 0.90)], plan.limits, fraction=0.1)
    assert sized.stake == Stake(10.0, pytest.approx(32.8), "loss_limit")


def test_the_figures_for_one_run_can_lower_the_rules() -> None:
    plan = plan_from_rules(standing_with(), budget=200.0, max_stake=5.0)

    assert plan.limits == StakeLimits(budget=200.0, max_stake=5.0, loss_room=100.0)


def test_the_figures_for_one_run_never_raise_the_rules() -> None:
    plan = plan_from_rules(standing_with(), budget=5000.0, max_stake=400.0)

    assert plan.limits == StakeLimits(budget=500.0, max_stake=25.0, loss_room=100.0)


def test_a_budget_for_one_run_below_the_maximum_stake_holds_it_too() -> None:
    assert plan_from_rules(standing_with(), budget=10.0).limits == StakeLimits(10.0, 10.0, 100.0)


@pytest.mark.parametrize(
    ("rules", "bets", "reason"),
    [
        (RULES, [settled("lost", stake=100)], LOSS_LIMIT_REACHED),
        (RULES, [settled("lost", stake=60), bet(stake=40)], OPEN_BETS_AT_LIMIT),
        # Lost before this week began, so the week's loss limit is untouched.
        (SMALL, [settled("lost", stake=50, kickoff=LAST_MONTH, settled=LAST_MONTH)], NO_BUDGET),
    ],
)
def test_when_the_rules_allow_nothing_no_stake_is_set_and_the_reason_is_given(
    rules: BankrollRules, bets: list[Bet], reason: str
) -> None:
    plan = plan_from_rules(standing_with(*bets, rules=rules), budget=1000.0, max_stake=50.0)

    assert plan == StakePlan(limits=None, withheld=reason, from_rules=True)
