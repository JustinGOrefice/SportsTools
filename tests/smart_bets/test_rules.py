"""The stake limits the bankroll rules allow, worked out from made-up rules and bets."""

import random
from collections import Counter
from dataclasses import replace

import pytest

from sportstools.bets.bankroll import BankrollRules, Standing, standing
from sportstools.bets.models import Bet
from sportstools.smart_bets.finder import Stake, StakeLimits, size_stakes
from sportstools.smart_bets.rules import (
    LOSS_LIMIT_REACHED,
    NO_BUDGET,
    OPEN_BETS_AT_LIMIT,
    StakePlan,
    plan_for_budget,
    plan_from_rules,
)
from tests.bets.builders import NOW, bet, parlay, settled
from tests.odds.fakes import EVENT_ID, OTHER_EVENT_ID
from tests.smart_bets.builders import bet as smart_bet

RULES = BankrollRules(budget=500, max_stake=25, loss_limit=100)
# A week of its own, to tell a spent budget from a loss limit that is reached.
SMALL = BankrollRules(budget=50, max_stake=25, loss_limit=50, loss_period="week")
LAST_MONTH = NOW.replace(month=11)
# With $30 open on a game, $20 is left in the bankroll and $10 of the game's maximum.
TIGHT = BankrollRules(budget=50, max_stake=40, loss_limit=50)
THIRD_EVENT_ID = "a third game"
GAMES = (EVENT_ID, OTHER_EVENT_ID, THIRD_EVENT_ID)
# A stake is rounded down to the cent, so a limit it is held to can have under a cent left.
CENT = 0.010001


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


def test_without_rules_every_open_bet_counts_on_its_games_as_with_them() -> None:
    bets = [
        bet(id=1, stake=10),
        parlay(EVENT_ID, OTHER_EVENT_ID, id=2, stake=4),
        # Named as not counted, or not on each of its games.
        bet(id=3, stake=5, event="Cowboys at Chiefs", event_id=None),
        parlay(OTHER_EVENT_ID, id=4, stake=3, leg_count=2),
        parlay(id=5, stake=2, leg_count=2),
        # None of the owner's money is riding on these.
        bet(id=6, stake=50, bonus_bet=True),
        settled("won", id=7, stake=12),
    ]

    plan = plan_for_budget(200.0, 8.0, bets)
    by_default = plan_for_budget(200.0, None, bets)

    on_games = {EVENT_ID: 14.0, OTHER_EVENT_ID: 7.0}
    # The budget is what the owner says he has now, so the $24 on open bets is not taken off it.
    assert plan.limits == StakeLimits(200.0, 8.0, None, on_games)
    assert by_default.limits == StakeLimits(200.0, 4.0, None, on_games)
    assert not plan.from_rules
    assert ([each.id for each in plan.unmatched], [each.id for each in plan.part_matched]) == (
        [3, 5],
        [4],
    )
    with_rules = plan_from_rules(standing(RULES, bets, NOW))
    assert with_rules.limits is not None
    assert with_rules.limits.on_games == on_games
    assert (with_rules.unmatched, with_rules.part_matched) == (plan.unmatched, plan.part_matched)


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


def test_money_on_a_game_comes_off_its_room_once_when_little_is_left_in_the_bankroll() -> None:
    plan = plan_from_rules(standing_with(bet(stake=30), rules=TIGHT))

    assert plan.limits == StakeLimits(20.0, 40.0, 20.0, {EVENT_ID: 30.0})
    (small,) = size_stakes([smart_bet(+106, 0.53, EVENT_ID)], plan.limits)
    assert small.stake == Stake(0.43, pytest.approx(0.433, abs=0.001))
    (large,) = size_stakes([smart_bet(+100, 0.90, EVENT_ID)], plan.limits, fraction=1.0)
    assert large.stake == Stake(10.0, pytest.approx(16.0), "game")


def test_two_bets_on_a_game_share_its_room_and_the_list_shares_the_bankroll() -> None:
    plan = plan_from_rules(standing_with(bet(stake=30), rules=TIGHT))
    games = (EVENT_ID, EVENT_ID, OTHER_EVENT_ID, THIRD_EVENT_ID)

    assert plan.limits is not None
    sized = size_stakes([smart_bet(+100, 0.90, game) for game in games], plan.limits, fraction=0.5)

    assert [item.stake for item in sized] == [
        Stake(8.0, pytest.approx(8.0)),
        Stake(2.0, pytest.approx(8.0), "game"),
        Stake(8.0, pytest.approx(8.0)),
        Stake(2.0, pytest.approx(8.0), "budget"),
    ]


def test_a_game_with_more_than_the_maximum_stake_on_it_gets_nothing() -> None:
    now = standing_with(bet(stake=45), rules=BankrollRules(budget=60, max_stake=40, loss_limit=60))

    plan = plan_from_rules(now)

    assert plan.limits == StakeLimits(15.0, 40.0, 15.0, {EVENT_ID: 45.0})
    (sized,) = size_stakes([smart_bet(+100, 0.90, EVENT_ID)], plan.limits)
    assert sized.stake == Stake(0.0, pytest.approx(3.0), "game")


@pytest.mark.parametrize(
    ("elsewhere", "left", "wanted"),
    [(30, 40.0, 16.0), (10, 60.0, 24.0)],
    ids=["at the maximum stake", "above it"],
)
def test_a_bankroll_left_at_or_above_the_maximum_stake_sets_the_stakes_it_always_did(
    elsewhere: int, left: float, wanted: float
) -> None:
    rules = BankrollRules(budget=100, max_stake=40, loss_limit=100)
    now = standing_with(bet(stake=30), bet(stake=elsewhere, event_id=OTHER_EVENT_ID), rules=rules)

    plan = plan_from_rules(now)

    on_games = {EVENT_ID: 30.0, OTHER_EVENT_ID: float(elsewhere)}
    assert plan.limits == StakeLimits(left, 40.0, left, on_games)
    listed = [smart_bet(+100, 0.90, game) for game in (EVENT_ID, THIRD_EVENT_ID)]
    sized = size_stakes(listed, plan.limits, fraction=0.5)
    assert [item.stake for item in sized] == [
        Stake(10.0, pytest.approx(wanted), "game"),
        Stake(wanted, pytest.approx(wanted)),
    ]


def test_a_maximum_stake_for_one_run_lowers_a_game_s_maximum_and_a_budget_does_not() -> None:
    now = standing_with(bet(stake=30), rules=TIGHT)
    wager = smart_bet(+100, 0.90, EVENT_ID)

    lower = plan_from_rules(now, max_stake=35.0)
    less = plan_from_rules(now, budget=6.0)

    assert lower.limits == StakeLimits(20.0, 35.0, 20.0, {EVENT_ID: 30.0})
    (sized,) = size_stakes([wager], lower.limits, fraction=1.0)
    assert sized.stake == Stake(5.0, pytest.approx(16.0), "game")
    # The $6 holds the list. The game still has $10 of its $40.
    assert less.limits == StakeLimits(6.0, 40.0, 20.0, {EVENT_ID: 30.0})
    first, second = size_stakes([wager, wager], less.limits, fraction=1.0)
    assert first.stake == Stake(4.8, pytest.approx(4.8))
    assert second.stake == Stake(1.2, pytest.approx(4.8), "budget")


def made_up_bets(rng: random.Random) -> tuple[list[Bet], Counter[str], int]:
    """Up to four open bets, with the owner's own money on each game and in all."""
    bets: list[Bet] = []
    on_game: Counter[str] = Counter()
    at_risk = 0
    for _ in range(rng.randint(0, 4)):
        games = rng.sample(GAMES, rng.choice((1, 1, 2)))
        amount, bonus = rng.randint(1, 50), rng.random() < 0.2
        if len(games) == 1:
            bets.append(bet(stake=amount, bonus_bet=bonus, event_id=games[0]))
        else:
            bets.append(parlay(*games, stake=amount, bonus_bet=bonus))
        if not bonus:
            at_risk += amount
            on_game.update(dict.fromkeys(games, amount))
    return bets, on_game, at_risk


def test_no_limit_is_passed_and_no_room_the_rules_leave_is_withheld() -> None:
    rng = random.Random(417)  # noqa: S311 - made-up bets, not a secret
    reasons: Counter[str | None] = Counter()
    for _ in range(300):
        budget = rng.randint(20, 200)
        most, loss_limit = rng.randint(5, budget), rng.randint(10, budget)
        rules = BankrollRules(budget=budget, max_stake=most, loss_limit=loss_limit)
        bets, on_game, at_risk = made_up_bets(rng)
        # The figures given for one run, if any.
        run_budget = rng.choice((None, rng.randint(5, 200)))
        run_most = rng.choice((None, rng.randint(1, 60)))

        plan = plan_from_rules(standing_with(*bets, rules=rules), run_budget, run_most)

        bankroll = min(budget - at_risk, run_budget or budget)
        loss_room = loss_limit - at_risk
        most = min(most, run_most or most)
        assert (plan.limits is None) == (min(bankroll, loss_room) <= 0)
        if plan.limits is None:
            continue
        listed = [
            smart_bet(+100, rng.uniform(0.52, 0.99), rng.choice(GAMES))
            for _ in range(rng.randint(1, 6))
        ]
        # The first is on the list a second time, as a bet in the log already.
        logged = replace(listed[0], logged=1)
        sized = size_stakes([logged, *listed], plan.limits, fraction=rng.choice((0.25, 1.0)))
        assert sized[0] == logged
        stakes = [(item.leg.event.event_id, item.stake) for item in sized if item.stake]
        assert len(stakes) == len(listed)
        total = sum(stake.amount for _, stake in stakes)
        new_on = {game: sum(stake.amount for on, stake in stakes if on == game) for game in GAMES}
        assert total <= min(bankroll, loss_room) + 1e-6
        for game in GAMES:
            assert new_on[game] <= max(most - on_game[game], 0) + 1e-6
        for game, stake in stakes:
            # What each limit still leaves, with the whole list placed.
            left = {
                "max_stake": most - stake.amount,
                "game": most - on_game[game] - new_on[game],
                "budget": bankroll - total,
                "loss_limit": loss_room - total,
            }
            # A bet gets what it wants, or the limit it names has nothing left.
            short = stake.wanted - stake.amount if stake.held_by is None else left[stake.held_by]
            assert short < CENT
            reasons[stake.held_by] += 1
    assert set(reasons) == {None, "max_stake", "game", "budget", "loss_limit"}


@pytest.mark.parametrize(
    ("rules", "bets", "reason"),
    [
        (RULES, [settled("lost", stake=100)], LOSS_LIMIT_REACHED),
        (RULES, [settled("lost", stake=60), bet(stake=40)], OPEN_BETS_AT_LIMIT),
        # As floats these come to a hair under $30, which would leave room for no cent.
        (
            BankrollRules(budget=500, max_stake=25, loss_limit=30),
            [settled("lost", stake=stake) for stake in (5.1, 10.95, 13.95)],
            LOSS_LIMIT_REACHED,
        ),
        # Lost before this week began, so the week's loss limit is untouched.
        (SMALL, [settled("lost", stake=50, kickoff=LAST_MONTH, settled=LAST_MONTH)], NO_BUDGET),
    ],
)
def test_when_the_rules_allow_nothing_no_stake_is_set_and_the_reason_is_given(
    rules: BankrollRules, bets: list[Bet], reason: str
) -> None:
    plan = plan_from_rules(standing_with(*bets, rules=rules), budget=1000.0, max_stake=50.0)

    assert plan == StakePlan(limits=None, withheld=reason, from_rules=True)
