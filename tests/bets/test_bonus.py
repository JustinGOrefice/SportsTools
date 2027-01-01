from datetime import timedelta
from typing import Any

import pytest

from sportstools.bets.bonus import BonusTally, Share, bonus_tally, worth
from sportstools.bets.models import Bet
from tests.bets.builders import KICKOFF, bet, settled

SEEN = KICKOFF - timedelta(minutes=20)
COWBOYS = {"market": "h2h", "selection": "Dallas Cowboys", "point": None}


def closed(**changes: Any) -> dict[str, Any]:
    return {"closing_odds": -110, "closing_point": -6.5, "closing_seen": SEEN} | changes


def bonus(result: str, **overrides: Any) -> Bet:
    return settled(result, bonus_bet=True, **overrides)


def leg(event_id: str, selection: str, **changes: Any) -> dict[str, Any]:
    """A made-up leg on a game of its own, with its close read."""
    values = {
        "event": "A made-up game",
        "event_id": event_id,
        "kickoff": KICKOFF,
        "market": "h2h",
        "selection": selection,
        "closing_odds": -150,
        "closing_fair": 0.58,
        "closing_seen": SEEN,
    }
    return values | changes


def parlay(*legs: dict[str, Any], **overrides: Any) -> Bet:
    values = {"market": "parlay", "selection": "Two legs", "point": None, "event_id": None}
    return bonus("lost", odds=250, stake=10, leg_count=2, legs=list(legs), **values | overrides)


def test_a_bonus_bet_is_worth_what_a_win_pays_times_its_chance() -> None:
    # +200 pays $20 on $10, and a 50% boost makes it $30. The stake is not returned.
    assert worth(bet(odds=200, stake=10, bonus_bet=True), 0.3) == pytest.approx(6.0)
    assert worth(bet(odds=200, stake=10, boost=50, bonus_bet=True), 0.3) == pytest.approx(9.0)


def test_the_bonus_bets_that_ended_are_measured_two_ways() -> None:
    bets = [
        bonus(
            "won", id=1, odds=400, stake=25, **COWBOYS, **closed(closing_odds=380, closing_fair=0.2)
        ),
        bonus(
            "lost",
            id=2,
            odds=300,
            stake=10,
            **COWBOYS,
            **closed(closing_odds=280, closing_fair=0.25),
        ),
        bonus("cash_out", id=3, payout=12, stake=15, event_id=None),
        # Back as a bonus bet, so left out: it would be counted again when played.
        bonus("push", id=4),
        bonus("void", id=5),
        # Neither an open bonus bet nor a cash bet is counted.
        bet(id=6, bonus_bet=True),
        settled("won", id=7, **closed(closing_fair=0.5)),
    ]

    total = bonus_tally(bets)

    assert (total.won, total.lost, total.cashed_out, total.returned_stake) == (1, 1, 1, 2)
    assert total.bets == 3
    # $100 from the +400 win, nothing from the loss and $12 for the cash-out, on $50.
    returned = total.returned
    assert returned is not None
    assert (returned.bets, returned.face, returned.amount) == (3, 50, 112)
    assert returned.share == pytest.approx(2.24)
    # Each bet's return swings by what a win pays, at its closing fair chance or, for the
    # cash-out with no close, at the chance its own price of -110 implies.
    assert returned.margin == pytest.approx(1.6701, abs=0.0001)
    # At the close: $20 for the +400 at 20% and $7.50 for the +300 at 25%, on $35.
    at_close = total.at_close
    assert at_close is not None
    assert (at_close.bets, at_close.face, at_close.amount) == (2, 35, pytest.approx(27.5))
    assert at_close.share == pytest.approx(0.7857, abs=0.0001)
    assert at_close.margin == pytest.approx(0.04)
    assert (total.unmatched, total.without_close) == (1, 1)


def test_one_bet_at_the_close_has_no_spread_to_give_a_margin() -> None:
    total = bonus_tally([bonus("lost", odds=150, **COWBOYS, **closed(closing_fair=0.4))])

    assert total.at_close == Share(1, 20, pytest.approx(12.0), None)
    assert total.returned is not None
    assert total.returned.margin is not None


def test_a_parlay_is_worth_its_legs_chances_at_the_close() -> None:
    two = parlay(
        leg("a" * 32, "Kansas City Chiefs"), leg("b" * 32, "Detroit Lions", closing_fair=0.55)
    )

    total = bonus_tally([two])

    # +250 pays $25 on $10, at a chance of 58% times 55%.
    assert total.at_close is not None
    assert total.at_close.amount == pytest.approx(0.58 * 0.55 * 25)


def test_each_bonus_bet_without_a_worth_at_the_close_is_counted_by_why() -> None:
    one_game = "a" * 32
    bets = [
        bonus("lost", id=1, event_id=None),
        # A parlay whose legs are not all matched to a game.
        parlay(leg(one_game, "Kansas City Chiefs"), id=2),
        bonus("lost", id=3),
        # A same-game parlay gets no closing price from its legs.
        parlay(
            leg(one_game, "Kansas City Chiefs"),
            leg(one_game, "Over", market="totals", point=44.5),
            id=4,
        ),
        bonus("lost", id=5, **closed(closing_point=-7.5)),
        bonus("lost", id=6, **closed()),
    ]

    total = bonus_tally(bets)

    assert (total.unmatched, total.no_close, total.line_moved, total.no_fair) == (2, 2, 1, 1)
    assert total.without_close == 6
    assert total.at_close is None


def test_a_bonus_bet_on_its_game_can_still_be_logged_without_what_a_close_takes() -> None:
    bets = [
        # A first-half moneyline gets no closing price.
        bonus("lost", id=1, market="h2h_h1", selection="Dallas Cowboys", point=None),
        # Nor does a player's over before the player is named, or a spread without its line.
        bonus("lost", id=2, market="player_pass_yds", selection="Over", point=249.5),
        bonus("lost", id=3, point=None),
    ]

    total = bonus_tally(bets)

    # Not one waiting for a close that was never read: none could have been.
    assert (total.unmatched, total.no_close) == (3, 0)


def test_a_bonus_bet_where_no_prices_are_read_has_no_closing_price_however_it_is_logged() -> None:
    unread = {"closing_odds": None, "closing_fair": None, "closing_seen": None}
    bets = [
        bonus("lost", id=1, book="fanatics"),
        bonus("lost", id=2, book="fanatics", event_id=None),
        parlay(leg("a" * 32, "Kansas City Chiefs", **unread), id=3, book="fanatics"),
    ]

    total = bonus_tally(bets)

    # Matching one to its game would not give it a price, so none is counted as unmatched.
    assert (total.unmatched, total.no_close) == (0, 3)
    # One imported with its closing price is counted by what that price says.
    imported = bonus_tally([bonus("lost", book="fanatics", **closed(closing_point=-7.5))])
    assert (imported.no_close, imported.line_moved) == (0, 1)


def test_a_parlay_whose_leg_moved_is_counted_as_moved() -> None:
    moved = parlay(
        leg("a" * 32, "Kansas City Chiefs"),
        leg("b" * 32, "Detroit Lions", market="spreads", point=-3.5, closing_point=-4.5),
        id=1,
    )
    # Two legs on one game give it no closing price, whatever their lines did.
    same_game = parlay(
        leg("a" * 32, "Kansas City Chiefs"),
        leg("a" * 32, "Over", market="totals", point=44.5, closing_point=45.5),
        id=2,
    )
    # Every leg matched, with one's close never read.
    unread = parlay(
        leg("a" * 32, "Kansas City Chiefs"),
        leg("b" * 32, "Detroit Lions", closing_odds=None, closing_fair=None, closing_seen=None),
        id=3,
    )

    total = bonus_tally([moved, same_game, unread])

    assert (total.unmatched, total.no_close, total.line_moved) == (0, 2, 1)


def test_until_a_bonus_bet_ends_there_is_nothing_to_measure() -> None:
    assert bonus_tally([]) == BonusTally()
    assert bonus_tally([bonus("push"), bet(bonus_bet=True)]) == BonusTally(returned_stake=1)
