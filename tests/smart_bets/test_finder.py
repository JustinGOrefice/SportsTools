"""Finding the prices that beat the fair price, and the stake for each."""

from dataclasses import replace
from datetime import timedelta

import pytest

from sportstools.odds.maths import fair_probabilities
from sportstools.odds.models import BookOdds, Event, Market, Outcome
from sportstools.odds.pa_markets import PaMarkets
from sportstools.odds.the_odds_api import NFL
from sportstools.smart_bets.finder import (
    DEFAULT_KELLY_FRACTION,
    SmartBet,
    Stake,
    StakeLimits,
    find_bets,
    size_stakes,
)
from sportstools.smart_bets.pushes import PushChance
from tests.markets import EVERYTHING
from tests.promos.builders import (
    KICKOFF,
    NOW,
    UPDATED,
    alternate_spreads,
    alternate_totals,
    book,
    event,
    moneyline,
    points,
    price,
    spread,
    total,
    with_draw,
)
from tests.smart_bets.builders import OTHER_BOOKS, bet, game_with, market_books


def fanduel_home_chance(home: float, away: float) -> float:
    """The consensus chance of the home team: four even books and FanDuel's own line."""
    own, _ = fair_probabilities([price(home), price(away)], "power")
    return (4 * 0.5 + own) / 5


def test_a_price_above_the_fair_price_is_listed_with_its_edge() -> None:
    game = game_with(book("fanduel", moneyline(+108, -128)))

    (found,) = find_bets([game], NOW)

    chance = fanduel_home_chance(+108, -128)
    assert found.leg.book == "fanduel"
    assert found.leg.outcome.name == "Home Team"
    assert found.leg.price == pytest.approx(2.08)
    assert found.leg.chance.books == 5
    assert found.leg.probability == pytest.approx(chance)
    assert found.edge == pytest.approx(chance * 2.08 - 1.0)
    assert found.edge == pytest.approx(0.0229, abs=0.0001)
    assert found.fair_price == pytest.approx(1.0 / chance)
    assert found.kelly == pytest.approx(found.edge / 1.08)
    assert found.others == ()
    assert found.stake is None
    assert not found.suspect


def test_prices_in_line_with_the_market_are_not_listed() -> None:
    game = game_with(
        book("fanduel", moneyline(-110, -110)), book("draftkings", moneyline(-112, -108))
    )

    assert find_bets([game], NOW) == []


def test_only_the_owners_books_are_listed() -> None:
    # A book read for its prices has the best price of all, and is still not a bet.
    game = event(*market_books(), book("circasports", moneyline(+130, -150)))

    assert find_bets([game], NOW) == []


def test_a_line_that_too_few_books_price_is_not_listed() -> None:
    game = event(
        book("betmgm", moneyline(-110, -110)),
        book("pinnacle", moneyline(-110, -110)),
        book("fanduel", moneyline(+108, -128)),
    )

    assert find_bets([game], NOW) == []
    assert len(find_bets([game], NOW, min_books=3)) == 1


def test_a_line_only_the_owners_book_shows_is_not_listed() -> None:
    # Everyone else has the spread at 3.5. FanDuel alone shows 2.5, at a generous price.
    others = [
        book(key, spread(-110, -110)) for key in ("betonlineag", "betrivers", "pinnacle", "lowvig")
    ]
    game = event(*others, book("fanduel", spread(+120, -140, point=-2.5)))

    assert find_bets([game], NOW, min_books=1) == []
    assert find_bets([game], NOW) == []


def test_spreads_and_totals_are_found_on_their_own_lines() -> None:
    others = [book(key, spread(-110, -110), total(-110, -110)) for key in OTHER_BOOKS]
    game = event(
        *others,
        book("fanduel", spread(-110, -110), total(+105, -125)),
        book("draftkings", spread(-125, +105), total(-110, -110)),
    )

    found = find_bets([game], NOW)

    assert [(item.leg.book, item.leg.market, item.leg.outcome.name) for item in found] == [
        ("draftkings", "spreads", "Away Team"),
        ("fanduel", "totals", "Over"),
    ]
    assert found[0].leg.outcome.point == 3.5
    assert found[1].leg.outcome.point == 44.5


def test_a_game_that_has_kicked_off_is_left_out() -> None:
    game = game_with(book("fanduel", moneyline(+108, -128)))

    assert find_bets([game], KICKOFF) == []
    assert len(find_bets([game], KICKOFF - timedelta(seconds=1))) == 1


def test_a_bet_at_both_books_is_listed_once_at_the_better_price() -> None:
    game = game_with(
        book("fanduel", moneyline(+106, -126)), book("draftkings", moneyline(+110, -130))
    )

    (found,) = find_bets([game], NOW)

    assert found.leg.book == "draftkings"
    assert found.leg.price == pytest.approx(2.10)
    assert [leg.book for leg in found.others] == ["fanduel"]
    assert found.others[0].price == pytest.approx(2.06)


def test_one_fight_priced_with_a_draw_and_without_is_two_bets() -> None:
    drawn = with_draw(-104, -104, 1600)
    two_way = [*market_books(), book("fanduel", moneyline(+112, -132))]
    three_way = [book(key, drawn) for key in ("williamhill_us", "circasports", "fanatics")]
    fight = event(*two_way, *three_way, book("draftkings", with_draw(+125, -135, 1600)))

    at_fanduel, at_draftkings = sorted(
        find_bets([fight], NOW, min_edge=0.0), key=lambda found: found.leg.price
    )

    assert (at_fanduel.leg.book, at_fanduel.leg.chance.books) == ("fanduel", 5)
    assert at_fanduel.leg.probability == pytest.approx(fanduel_home_chance(+112, -132))
    lines = [(-104, -104, 1600)] * 3 + [(+125, -135, 1600)]
    homes = [fair_probabilities([price(each) for each in line], "power")[0] for line in lines]
    assert (at_draftkings.leg.book, at_draftkings.leg.chance.books) == ("draftkings", 4)
    assert at_draftkings.leg.probability == pytest.approx(sum(homes) / 4)
    # A draw loses one and not the other, so neither is named as the same bet as the other.
    assert at_fanduel.others == at_draftkings.others == ()


def test_a_moneyline_with_one_side_is_left_out_when_the_books_differ_on_the_draw() -> None:
    home_alone = replace(moneyline(+150, -180), outcomes=moneyline(+150, -180).outcomes[:1])
    shown = book("fanduel", home_alone)
    drawn = book("circasports", with_draw(-104, -104, 1600))

    (agreed,) = find_bets([event(*market_books(), shown)], NOW)
    unsure = find_bets([event(*market_books(), shown, drawn)], NOW)

    assert agreed.leg.probability == pytest.approx(0.5)
    assert unsure == []


def test_the_same_price_at_both_books_lists_fanduel_first() -> None:
    game = game_with(
        book("draftkings", moneyline(+108, -128)), book("fanduel", moneyline(+108, -128))
    )

    (found,) = find_bets([game], NOW)

    assert found.leg.book == "fanduel"
    assert [leg.book for leg in found.others] == ["draftkings"]


def test_a_bet_at_three_books_names_the_other_two_best_price_first() -> None:
    game = game_with(
        book("fanduel", moneyline(+104, -124)),
        book("draftkings", moneyline(+106, -126)),
        book("betmgm", moneyline(+112, -132)),
    )

    (found,) = find_bets([game], NOW)

    assert found.leg.book == "betmgm"
    assert [leg.book for leg in found.others] == ["draftkings", "fanduel"]


def test_bets_come_largest_edge_first() -> None:
    small = game_with(book("fanduel", moneyline(+106, -126)), event_id="game-1")
    large = game_with(book("draftkings", moneyline(-135, +115)), event_id="game-2")

    found = find_bets([small, large], NOW)

    assert [item.leg.event.event_id for item in found] == ["game-2", "game-1"]
    assert found[0].edge > found[1].edge


def test_equal_edges_come_in_a_fixed_order() -> None:
    games = [
        game_with(book("fanduel", moneyline(+108, -128)), event_id=event_id)
        for event_id in ("game-b", "game-a")
    ]

    assert [item.leg.event.event_id for item in find_bets(games, NOW)] == ["game-a", "game-b"]


def test_the_smallest_edge_to_list_can_be_set() -> None:
    game = game_with(book("fanduel", moneyline(+108, -128)))

    assert find_bets([game], NOW, min_edge=0.03) == []
    assert len(find_bets([game], NOW, min_edge=0.02)) == 1
    # With no floor, the other side is still left out: its edge is below zero.
    assert len(find_bets([game], NOW, min_edge=0.0)) == 1


@pytest.mark.parametrize("min_edge", [-0.01, float("nan"), float("inf")])
def test_the_smallest_edge_is_zero_or_more(min_edge: float) -> None:
    with pytest.raises(ValueError, match="smallest edge"):
        find_bets([], NOW, min_edge=min_edge)


def test_a_large_edge_is_marked_as_suspect() -> None:
    game = game_with(book("fanduel", moneyline(+125, -145)))

    (found,) = find_bets([game], NOW)

    assert found.edge > 0.05
    assert found.suspect


def test_a_stake_is_a_fraction_of_the_kelly_amount() -> None:
    # Even money with a 52% chance: an edge of 4%, and full Kelly stakes 4% of the bankroll.
    wager = bet(+100, 0.52)

    (sized,) = size_stakes([wager], StakeLimits(budget=1000.0, max_stake=50.0))

    assert DEFAULT_KELLY_FRACTION == 0.25
    assert sized.stake == Stake(amount=10.0, wanted=pytest.approx(10.0))
    assert sized.leg == wager.leg

    (halved,) = size_stakes([wager], StakeLimits(1000.0, 50.0), fraction=0.5)

    assert halved.stake == Stake(amount=20.0, wanted=pytest.approx(20.0))


def test_a_stake_is_rounded_down_to_the_cent() -> None:
    (sized,) = size_stakes([bet(+150, 0.41)], StakeLimits(budget=333.0, max_stake=50.0))

    assert sized.stake is not None
    assert sized.stake.wanted == pytest.approx(1.3875)
    assert sized.stake.amount == 1.38
    assert sized.stake.held_by is None


def test_a_stake_of_whole_cents_is_not_rounded_down_a_cent() -> None:
    # 0.29 is stored a hair under 29 cents, and is still 29 cents.
    (sized,) = size_stakes([bet(+100, 0.52)], StakeLimits(budget=29.0, max_stake=50.0))

    assert sized.stake is not None
    assert sized.stake.amount == 0.29


def test_a_stake_never_passes_the_maximum_stake() -> None:
    (sized,) = size_stakes([bet(+100, 0.60)], StakeLimits(budget=1000.0, max_stake=20.0))

    assert sized.stake == Stake(amount=20.0, wanted=pytest.approx(50.0), held_by="max_stake")


def test_bets_on_one_game_share_one_maximum_stake() -> None:
    bets = [
        bet(+100, 0.56, "game-1", "Home Team"),
        bet(+100, 0.54, "game-1", "Over"),
        bet(+100, 0.53, "game-1", "Under"),
        bet(+100, 0.52, "game-2"),
    ]

    sized = size_stakes(bets, StakeLimits(budget=1000.0, max_stake=40.0))

    stakes = [item.stake for item in sized]
    assert stakes == [
        Stake(30.0, pytest.approx(30.0)),
        Stake(10.0, pytest.approx(20.0), "game"),
        Stake(0.0, pytest.approx(15.0), "game"),
        Stake(10.0, pytest.approx(10.0)),
    ]


def test_open_bets_on_a_game_count_toward_its_maximum_stake() -> None:
    bets = [
        bet(+100, 0.56, "game-1"),
        bet(+100, 0.52, "game-2"),
        bet(+100, 0.56, "game-3"),
    ]
    # $25 is already on the first game, and more than the maximum on the third.
    limits = StakeLimits(1000.0, 40.0, on_games={"game-1": 25.0, "game-3": 50.0})

    sized = size_stakes(bets, limits)

    assert [item.stake for item in sized] == [
        Stake(15.0, pytest.approx(30.0), "game"),
        Stake(10.0, pytest.approx(10.0)),
        Stake(0.0, pytest.approx(30.0), "game"),
    ]


def test_exactly_what_open_bets_leave_is_not_held_and_a_cent_more_is() -> None:
    """Every whole-cent amount already on a game, under a maximum stake of $25."""
    sure = bet(+100, 1.0)  # Full Kelly stakes the whole budget on it.
    wrong = []
    for on_game in range(1, 2500):
        left, more = (2500 - on_game) / 100, (2501 - on_game) / 100
        for budget, stake in ((left, Stake(left, left)), (more, Stake(left, more, "game"))):
            limits = StakeLimits(budget, 25.0, on_games={"game-1": on_game / 100})
            (sized,) = size_stakes([sure], limits, fraction=1.0)
            if sized.stake != stake:
                wrong.append((on_game, sized.stake))

    assert wrong == []


@pytest.mark.parametrize(
    ("limits", "games"),
    [
        (StakeLimits(budget=3.3, max_stake=3.0), ("game-1", "game-2", "game-3")),
        (StakeLimits(budget=3.3, max_stake=3.3), ("game-1", "game-1", "game-1")),
        (StakeLimits(budget=3.309, max_stake=3.0, loss_room=3.3), ("game-1", "game-2", "game-3")),
    ],
    ids=["budget", "game", "loss limit"],
)
def test_stakes_that_come_to_exactly_a_limit_are_not_held_by_it(
    limits: StakeLimits, games: tuple[str, ...]
) -> None:
    # A third of the budget each. As floats, $3.30 less $1.10 twice is a hair under $1.10.
    sized = size_stakes([bet(+100, 2 / 3, game) for game in games], limits, fraction=1.0)

    assert [item.stake for item in sized] == [Stake(1.1, pytest.approx(1.1, abs=0.01))] * 3


def test_a_part_of_a_cent_in_a_limit_allows_nothing_more() -> None:
    bets = [bet(+100, 1.0, f"game-{number}") for number in range(3)]

    most = size_stakes(bets, StakeLimits(50.0, 10.009), fraction=1.0)
    budget = size_stakes(bets, StakeLimits(20.009, 10.0), fraction=1.0)
    room = size_stakes(bets, StakeLimits(50.0, 10.0, loss_room=20.009), fraction=1.0)

    held = Stake(10.0, 50.0, "max_stake")
    assert [item.stake for item in most] == [held] * 3
    assert [item.stake for item in budget] == [
        Stake(10.0, 20.009, "max_stake"),
        Stake(10.0, 20.009, "max_stake"),
        Stake(0.0, 20.009, "budget"),
    ]
    assert [item.stake for item in room] == [held, held, Stake(0.0, 50.0, "loss_limit")]


def test_a_bet_in_the_log_takes_no_room_from_the_bets_still_to_place() -> None:
    logged = replace(bet(+100, 0.56, "game-1", "Home Team"), logged=7)
    bets = [logged, bet(+100, 0.54, "game-1", "Over"), bet(+100, 0.54, "game-2")]
    # The $30 on the logged bet is on its game already, and out of the room that is left.
    limits = StakeLimits(1000.0, 40.0, loss_room=25.0, on_games={"game-1": 30.0})

    sized = size_stakes(bets, limits)

    assert sized[0] == logged
    assert [item.stake for item in sized] == [
        None,
        Stake(10.0, pytest.approx(20.0), "game"),
        Stake(15.0, pytest.approx(20.0), "loss_limit"),
    ]


def test_the_stakes_together_never_pass_the_budget() -> None:
    bets = [bet(+100, 0.90, f"game-{number}") for number in range(4)]

    sized = size_stakes(bets, StakeLimits(budget=100.0, max_stake=40.0), fraction=1.0)

    assert [item.stake for item in sized] == [
        Stake(40.0, pytest.approx(80.0), "max_stake"),
        Stake(40.0, pytest.approx(80.0), "max_stake"),
        Stake(20.0, pytest.approx(80.0), "budget"),
        Stake(0.0, pytest.approx(80.0), "budget"),
    ]
    assert sum(item.stake.amount for item in sized if item.stake) == 100.0


def test_the_stakes_together_never_pass_the_room_before_a_loss_limit() -> None:
    bets = [bet(+100, 0.90, f"game-{number}") for number in range(3)]
    limits = StakeLimits(budget=500.0, max_stake=40.0, loss_room=50.0)

    sized = size_stakes(bets, limits, fraction=0.1)

    assert [item.stake for item in sized] == [
        Stake(40.0, pytest.approx(40.0)),
        Stake(10.0, pytest.approx(40.0), "loss_limit"),
        Stake(0.0, pytest.approx(40.0), "loss_limit"),
    ]


def test_without_a_loss_limit_only_the_budget_holds_the_total() -> None:
    bets = [bet(+100, 0.90, f"game-{number}") for number in range(3)]

    sized = size_stakes(bets, StakeLimits(budget=500.0, max_stake=40.0), fraction=0.1)

    assert [item.stake for item in sized] == [Stake(40.0, pytest.approx(40.0))] * 3


def test_a_maximum_stake_above_the_budget_is_held_to_the_budget() -> None:
    (sized,) = size_stakes([bet(+100, 0.99)], StakeLimits(budget=50.0, max_stake=80.0), 1.0)

    assert sized.stake == Stake(49.0, pytest.approx(49.0))

    (sure,) = size_stakes([bet(+100, 1.0)], StakeLimits(budget=50.0, max_stake=80.0), 1.0)

    assert sure.stake == Stake(50.0, pytest.approx(50.0))


def test_a_bet_without_an_edge_is_staked_nothing() -> None:
    (sized,) = size_stakes([bet(-110, 0.50)], StakeLimits(budget=1000.0, max_stake=20.0))

    assert sized.stake == Stake(0.0, 0.0)


@pytest.mark.parametrize("fraction", [0.0, -0.25, 1.5])
def test_the_kelly_fraction_is_above_zero_and_at_most_one(fraction: float) -> None:
    with pytest.raises(ValueError, match="Kelly fraction"):
        size_stakes([bet(+100, 0.52)], StakeLimits(1000.0, 20.0), fraction)


def test_no_bets_need_no_stakes() -> None:
    assert size_stakes([], StakeLimits(1000.0, 20.0)) == []


@pytest.mark.parametrize(
    ("budget", "max_stake", "message"),
    [
        (0.0, 10.0, "a budget is an amount above zero"),
        (-5.0, 10.0, "a budget is an amount above zero"),
        (float("inf"), 10.0, "a budget is an amount above zero"),
        (100.0, 0.0, "a maximum stake is an amount above zero"),
        (100.0, float("nan"), "a maximum stake is an amount above zero"),
    ],
)
def test_limits_are_amounts_above_zero(budget: float, max_stake: float, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        StakeLimits(budget, max_stake)


@pytest.mark.parametrize("loss_room", [0.0, -1.0, float("inf")])
def test_room_before_a_loss_limit_is_an_amount_above_zero(loss_room: float) -> None:
    with pytest.raises(ValueError, match="a room before a loss limit is an amount above zero"):
        StakeLimits(100.0, 10.0, loss_room)


@pytest.mark.parametrize("amount", [-1.0, float("nan"), float("inf")])
def test_money_on_a_game_is_an_amount_of_zero_or_more(amount: float) -> None:
    with pytest.raises(ValueError, match="the money on game game-1 is zero or more"):
        StakeLimits(100.0, 10.0, on_games={"game-1": amount})


def test_limits_for_a_budget_default_to_a_small_share_of_it() -> None:
    assert StakeLimits.for_budget(500.0) == StakeLimits(budget=500.0, max_stake=10.0)
    assert StakeLimits.for_budget(500.0, 25.0) == StakeLimits(budget=500.0, max_stake=25.0)


def test_a_bet_built_by_hand_reports_its_figures() -> None:
    wager: SmartBet = bet(+150, 0.44)

    assert wager.edge == pytest.approx(0.10)
    assert wager.fair_price == pytest.approx(1 / 0.44)
    assert wager.kelly == pytest.approx(0.10 / 1.5)
    assert wager.suspect


def test_a_price_in_a_market_off_the_pennsylvania_list_is_not_listed() -> None:
    # Both books beat the fair price, DraftKings by more. Only FanDuel has the moneyline
    # on the list.
    game = game_with(
        book("fanduel", moneyline(+110, -130)), book("draftkings", moneyline(+114, -134))
    )
    offered = PaMarkets(frozenset({("fanduel", NFL, "h2h")}))

    (found,) = find_bets([game], NOW, offered=offered)
    (unchecked,) = find_bets([game], NOW)

    assert unchecked.leg.book == "draftkings"
    assert [leg.book for leg in unchecked.others] == ["fanduel"]
    assert found.leg.book == "fanduel"
    # DraftKings is no longer named beside it, and its price is still part of the fair
    # chance: the list says where a bet can be made, not what the market thinks.
    assert found.others == ()
    assert found.leg.chance == unchecked.leg.chance


def test_a_list_without_the_market_at_either_book_leaves_nothing() -> None:
    game = game_with(book("fanduel", moneyline(+110, -130)))

    assert find_bets([game], NOW, offered=PaMarkets(frozenset({("fanduel", NFL, "spreads")}))) == []
    assert find_bets([game], NOW, offered=EVERYTHING) != []


class Pushes:
    """A made-up chance of a push for every line asked about, which records the asks."""

    def __init__(self, probability: float = 0.1) -> None:
        self.probability = probability
        self.asked: list[tuple[str, str, float | None, float | None]] = []

    def chance(
        self, sport: str, market: str, point: float | None, own: float | None = None
    ) -> PushChance | None:
        self.asked.append((sport, market, point, own))
        return PushChance(self.probability, 450, 0.0, 2015, 2026)


def whole_spread_game(fanduel_home: float = -110, fanduel_away: float = -110) -> Event:
    """Four books even on a spread of 3, and FanDuel's price for each side."""
    others = [book(key, spread(-110, -110, point=-3.0)) for key in OTHER_BOOKS]
    return event(*others, book("fanduel", spread(fanduel_home, fanduel_away, point=-3.0)))


def test_a_push_on_a_whole_number_line_takes_its_share_from_the_edge() -> None:
    game = whole_spread_game(+115, -135)
    pushes = Pushes(0.1)

    (without,) = find_bets([game], NOW)
    (found,) = find_bets([game], NOW, pushes=pushes)

    assert pushes.asked == [(NFL, "spreads", -3.0, -3.0)]
    assert without.can_push
    assert without.push is None
    assert found.push == PushChance(0.1, 450, 0.0, 2015, 2026)
    assert found.edge == pytest.approx(without.edge * 0.9)
    assert found.win_chance == pytest.approx(found.leg.probability * 0.9)
    assert found.lose_chance == pytest.approx((1.0 - found.leg.probability) * 0.9)
    assert found.win_chance + found.lose_chance == pytest.approx(0.9)
    # A push neither moves the price that breaks even nor the Kelly share.
    assert found.fair_price == without.fair_price
    assert found.kelly == without.kelly
    p, loss, profit = found.win_chance, found.lose_chance, found.leg.price - 1.0
    assert found.kelly == pytest.approx((profit * p - loss) / (profit * (p + loss)))


def test_an_alternate_line_s_push_is_asked_about_as_its_main_market_s() -> None:
    # Four books show the spread of 3 as their main line, and FanDuel among its alternates.
    others = [book(key, spread(-110, -110, point=-3.0)) for key in OTHER_BOOKS]
    fanduel = book("fanduel", alternate_spreads((-3.0, 115, -135)))
    pushes = Pushes(0.1)

    (found,) = find_bets([event(*others, fanduel)], NOW, props=["alternate_spreads"], pushes=pushes)

    assert (found.leg.market, found.leg.outcome.point) == ("alternate_spreads", -3.0)
    assert found.leg.chance.books == 5
    assert pushes.asked == [(NFL, "spreads", -3.0, -3.0)]
    assert found.push == PushChance(0.1, 450, 0.0, 2015, 2026)


def test_a_spread_s_push_is_asked_about_by_the_game_s_own_spread() -> None:
    # Most books have the home team at -2.5, and FanDuel at -3, which one other prices too.
    others = [book(key, spread(-110, -110, point=-2.5)) for key in OTHER_BOOKS[:3]]
    at_three = [book(key, spread(-110, -110, point=-3.0)) for key in OTHER_BOOKS[3:]]
    game = event(*others, *at_three, book("fanduel", spread(-135, 115, point=-3.0)))
    pushes = Pushes(0.1)

    (found,) = find_bets([game], NOW, min_books=2, pushes=pushes)

    assert (found.leg.outcome.name, found.leg.outcome.point) == ("Away Team", 3.0)
    assert pushes.asked == [(NFL, "spreads", 3.0, 2.5)]


def test_a_push_is_counted_before_the_smallest_edge_is_applied() -> None:
    game = whole_spread_game(+115, -135)
    (without,) = find_bets([game], NOW)

    floor = without.edge * 0.95

    assert len(find_bets([game], NOW, min_edge=floor)) == 1
    assert find_bets([game], NOW, min_edge=floor, pushes=Pushes(0.1)) == []


def test_a_line_that_cannot_push_is_not_asked_about() -> None:
    pushes = Pushes()
    game = game_with(book("fanduel", moneyline(+108, -128)))

    (found,) = find_bets([game], NOW, pushes=pushes)

    assert pushes.asked == []
    assert not found.can_push
    assert found.push_chance == 0.0


def player_game(*owner_books: BookOdds) -> Event:
    """Four books that price a passer's yards evenly on both sides at 250.5."""
    others = [
        book(key, points("Quinn Backer", 250.5, -110, -110, key="player_pass_yds"))
        for key in OTHER_BOOKS
    ]
    return event(*others, *owner_books)


def test_a_player_prop_is_found_against_the_books_that_price_it() -> None:
    game = player_game(
        book("fanduel", points("Quinn Backer", 250.5, +110, -135, key="player_pass_yds"))
    )

    (found,) = find_bets([game], NOW, props=["player_pass_yds"])

    assert found.leg.market == "player_pass_yds"
    assert found.leg.outcome.description == "Quinn Backer"
    assert found.leg.outcome.name == "Over"
    assert found.leg.chance.books == 5
    assert found.leg.chance.estimated == 0
    assert not found.can_push


def test_a_player_two_books_spell_differently_is_one_player() -> None:
    def scorer(key: str, name: str, over: float = -110, under: float = -110) -> BookOdds:
        return book(key, points(name, 24.5, over, under))

    game = event(
        # DraftKings is read first, and FanDuel's spelling still leads.
        scorer("draftkings", "Pat Shooter Jr", +112, -138),
        *[scorer(key, "Pat Shooter Jr") for key in OTHER_BOOKS[:2]],
        *[scorer(key, "Pat Shooter") for key in OTHER_BOOKS[2:]],
        scorer("fanduel", "Pat Shooter Jr.", +110, -135),
    )

    (found,) = find_bets([game], NOW, props=["player_points"])

    assert (found.leg.book, found.leg.price) == ("draftkings", price(112))
    assert found.leg.outcome.description == "Pat Shooter Jr."
    assert found.leg.chance.books == 6
    # The same bet at the other book is named beside it, and not listed as a bet of its own.
    assert [(leg.book, leg.price) for leg in found.others] == [("fanduel", price(110))]


def test_a_father_and_a_son_at_one_book_are_two_bets() -> None:
    family = [
        points("Pat Shooter", 24.5, -110, -110),
        points("Pat Shooter Jr.", 24.5, -110, -110),
    ]
    better = [points("Pat Shooter", 24.5, 110, -135), points("Pat Shooter Jr.", 24.5, 112, -138)]
    game = event(*[book(key, *family) for key in OTHER_BOOKS], book("fanduel", *better))

    found = find_bets([game], NOW, props=["player_points"])

    assert sorted(each.leg.outcome.description or "" for each in found) == [
        "Pat Shooter",
        "Pat Shooter Jr.",
    ]
    assert [each.leg.chance.books for each in found] == [5, 5]


def test_an_alternate_prop_line_counts_by_the_estimate_from_the_nearest_full_line() -> None:
    # Every book prices 250.5 in full and shows 260.5 with the over alone, FanDuel generously.
    def yards(key: str, alternate: float) -> BookOdds:
        return book(
            key,
            points("Quinn Backer", 250.5, -110, -110, key="player_pass_yds"),
            points("Quinn Backer", 260.5, alternate, key="player_pass_yds_alternate"),
        )

    game = event(*[yards(key, +130) for key in OTHER_BOOKS], yards("fanduel", +160))
    props = ["player_pass_yds", "player_pass_yds_alternate"]

    (found,) = find_bets([game], NOW, props=props)

    assert found.leg.market == "player_pass_yds_alternate"
    assert found.leg.outcome.point == 260.5
    # Every book shows the line with one side, so each is an estimate.
    assert found.leg.chance.books == found.leg.chance.estimated == 5


def test_a_whole_number_prop_can_push_with_its_chance_unknown() -> None:
    others = [
        book(key, points("Quinn Backer", 250.0, -110, -110, key="player_pass_yds"))
        for key in OTHER_BOOKS
    ]
    game = event(
        *others, book("fanduel", points("Quinn Backer", 250.0, +110, -135, key="player_pass_yds"))
    )
    pushes = Pushes()

    (found,) = find_bets([game], NOW, props=["player_pass_yds"], pushes=pushes)

    assert found.can_push
    assert pushes.asked == [(NFL, "player_pass_yds", 250.0, None)]


def test_a_book_that_shows_a_prop_line_in_two_markets_counts_once() -> None:
    # FanDuel shows 250.5 in the main and the alternate market; DraftKings in the main one.
    game = player_game(
        book(
            "fanduel",
            points("Quinn Backer", 250.5, +110, -135, key="player_pass_yds"),
            points("Quinn Backer", 250.5, +105, -130, key="player_pass_yds_alternate"),
        ),
        book("draftkings", points("Quinn Backer", 250.5, +100, -125, key="player_pass_yds")),
    )
    props = ["player_pass_yds", "player_pass_yds_alternate"]

    (found,) = find_bets([game], NOW, props=props)

    assert (found.leg.book, found.leg.market) == ("fanduel", "player_pass_yds")
    assert [(leg.book, leg.price) for leg in found.others] == [("draftkings", 2.0)]


def two_overs(first: float, second: float, under: float) -> Market:
    """A total whose over one market has at two prices, in decimal odds as a book lists them."""
    prices = (("Over", first), ("Over", second), ("Under", under))
    return Market("totals", UPDATED, tuple(Outcome(name, paid, 44.5) for name, paid in prices))


@pytest.mark.parametrize("overs", [(1.8, 2.6), (2.6, 1.8), (2.1, 2.6)])
def test_a_side_at_two_prices_is_not_listed_at_that_book(overs: tuple[float, float]) -> None:
    others = [book(key, total(-110, -110)) for key in OTHER_BOOKS]
    fanduel = book("fanduel", two_overs(*overs, 2.05))

    (under,) = find_bets([event(*others, fanduel)], NOW)
    found = find_bets([event(*others, fanduel, book("draftkings", total(108, -128)))], NOW)

    # Its other side is there once, so that price is clear.
    assert (under.leg.outcome.name, under.leg.price, under.leg.chance.books) == ("Under", 2.05, 4)
    books = {each.leg.outcome.name: [each.leg, *each.others] for each in found}
    assert [leg.book for leg in books["Over"]] == ["draftkings"]
    assert [leg.book for leg in books["Under"]] == ["fanduel", "draftkings"]


def test_a_book_s_clear_market_counts_beside_one_with_a_side_at_two_prices() -> None:
    others = [book(key, total(-110, -110)) for key in OTHER_BOOKS]
    alternate = alternate_totals((44.5, 110, -135))
    game = event(*others, book("fanduel", two_overs(1.8, 2.6, 1.9), alternate))

    (found,) = find_bets([game], NOW, props=["alternate_totals"])

    assert (found.leg.market, found.leg.price) == ("alternate_totals", price(110))


def test_a_player_written_two_ways_at_two_prices_is_not_listed_at_that_book() -> None:
    others = [book(key, points("Pat Shooter Jr", 24.5, -110, -110)) for key in OTHER_BOOKS]
    first = points("Pat Shooter Jr", 24.5, 110, -135)
    second = points("Pat Shooter Jr.", 24.5, 160, -135)
    both = replace(first, outcomes=(*first.outcomes, *second.outcomes))

    assert find_bets([event(*others, book("fanduel", both))], NOW, props=["player_points"]) == []
