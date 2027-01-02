import math
from dataclasses import replace
from datetime import datetime, timedelta
from typing import Any

import pytest

from sportstools.bets.closing import (
    AHEAD,
    BEHIND,
    LEVEL,
    TWO_ON_ONE_GAME,
    ClosingValue,
    Move,
    PropRead,
    Target,
    by_game_kind,
    capturable,
    capture,
    closing_value,
    counted_by,
    due,
    is_prop,
    lead_time,
    line_gain,
    moved,
    next_due,
    on_games,
    parlay_close,
    parlay_waiting,
    prop_reads,
    rescheduled,
    targets,
)
from sportstools.bets.models import Bet
from sportstools.bets.steps import COMMANDS
from sportstools.odds.consensus import MAX_ESTIMATE_GAP, one_sided_estimate
from sportstools.odds.maths import fair_probabilities
from sportstools.odds.models import BookOdds, Event, Market, Outcome
from sportstools.promos.models import PENNSYLVANIA
from tests.bets.builders import KICKOFF, NOW, bet, settled
from tests.odds.fakes import EVENT_ID
from tests.promos.builders import (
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

SEEN = NOW - timedelta(minutes=2)


def game(*books: BookOdds, **overrides: Any) -> Event:
    values: dict[str, Any] = {
        "event_id": EVENT_ID,
        "kickoff": KICKOFF,
        "home_team": "Kansas City Chiefs",
        "away_team": "Dallas Cowboys",
        "fetched_at": SEEN,
    }
    return event(*books, **(values | overrides))


def wanted(bets: list[Bet]) -> list[Target]:
    return [Target(each) for each in bets]


def chiefs(market: Market) -> Market:
    """A builder's market with the fake game's teams in place of its placeholder names."""
    names = {"Home Team": "Kansas City Chiefs", "Away Team": "Dallas Cowboys", "Draw": "Draw"}
    outcomes = tuple(replace(outcome, name=names[outcome.name]) for outcome in market.outcomes)
    return replace(market, outcomes=outcomes)


def test_only_an_open_bet_on_a_looked_up_game_and_a_featured_market_can_be_captured() -> None:
    assert capturable(bet())
    assert not capturable(settled("won"))
    assert not capturable(bet(event_id=None))
    assert not capturable(bet(kickoff=None))
    assert not capturable(bet(market="player_pass_yds"))


@pytest.mark.parametrize("market", ["spreads", "totals"])
def test_a_spread_or_a_total_without_its_line_is_not_captured(market: str) -> None:
    assert not capturable(bet(market=market, point=None))
    assert capturable(bet(market="h2h", point=None))


def test_a_bet_at_a_book_whose_prices_are_not_read_is_never_read_for() -> None:
    single = bet(book="fanatics")
    legs = parlay(leg(), lions(), id=2, book="fanatics")

    for placed in (single, legs):
        assert not capturable(placed)
        assert targets(placed) == []
        assert due([placed], NOW) == []
        assert next_due([placed], NOW) is None
    assert parlay_waiting(legs, steps=COMMANDS) == (
        "It will not get a closing price: no prices are read at Fanatics."
    )
    # Their games are still followed, since the log keeps when each kicks off.
    assert [target.leg for target in [*on_games(single), *on_games(legs)]] == [None, 0, 1]


def test_a_bet_is_due_when_its_game_kicks_off_inside_the_window() -> None:
    soon, later = bet(), bet(id=2, kickoff=KICKOFF + timedelta(hours=3))

    assert due([soon, later], NOW) == [Target(soon)]
    assert due([soon, later], NOW, timedelta(hours=4)) == [Target(soon), Target(later)]
    assert due([soon], KICKOFF) == []
    assert due([soon], NOW - timedelta(hours=2)) == []


@pytest.mark.parametrize(
    ("now", "kickoff", "minutes"),
    [
        # From 11:00 PM on the night the clocks go forward to 1:30 PM, 13 and a half hours on.
        (
            datetime(2027, 3, 13, 23, tzinfo=PENNSYLVANIA),
            datetime(2027, 3, 14, 13, 30, tzinfo=PENNSYLVANIA),
            810,
        ),
        # From 11:00 PM on the night they go back to 1:00 PM, 15 hours on.
        (
            datetime(2026, 10, 31, 23, tzinfo=PENNSYLVANIA),
            datetime(2026, 11, 1, 13, tzinfo=PENNSYLVANIA),
            900,
        ),
    ],
)
def test_the_window_is_as_long_as_it_says_over_a_clock_change(
    now: datetime, kickoff: datetime, minutes: int
) -> None:
    game = bet(kickoff=kickoff)
    target = Target(game)

    inside = due([game], now, timedelta(minutes=minutes))
    outside = due([game], now, timedelta(minutes=minutes - 1))

    assert inside == [target]
    assert outside == []


def test_the_next_bet_due_is_the_one_that_kicks_off_first() -> None:
    later = bet(id=2, kickoff=KICKOFF + timedelta(hours=3))

    assert next_due([later, bet(), bet(id=3, event_id=None)], NOW) == Target(bet())
    assert next_due([bet()], KICKOFF) is None


def test_a_capture_records_the_book_s_line_the_fair_chance_and_when_it_was_seen() -> None:
    log = [bet(), bet(id=2, book="draftkings", selection="Dallas Cowboys", point=6.5)]
    events = [
        game(
            book("fanduel", chiefs(spread(-105, -115, -7.5))),
            book("draftkings", chiefs(spread(-110, -110, -6.5))),
        )
    ]

    result = capture(log, wanted(log), events, NOW)

    first, second = (target.bet for target in result.captured)
    assert result.bets == [first, second]
    assert result.missed == []
    assert (first.closing_odds, first.closing_point, first.closing_seen) == (-105, -7.5, SEEN)
    # FanDuel is the only book on its line, and its two prices are not level.
    assert first.closing_fair == pytest.approx(0.489, abs=0.001)
    assert (second.closing_odds, second.closing_point) == (-110, 6.5)
    assert second.closing_fair == pytest.approx(0.5)


def test_a_later_capture_replaces_an_earlier_one() -> None:
    earlier = bet(closing_odds=-120, closing_point=-6.5, closing_seen=NOW - timedelta(minutes=40))
    events = [game(book("fanduel", chiefs(spread(-105, -115, -6.5))))]

    (target,) = capture([earlier], [Target(earlier)], events, NOW).captured
    latest = target.bet

    assert (latest.closing_odds, latest.closing_seen) == (-105, SEEN)


def test_a_moneyline_and_a_total_are_captured_by_their_side() -> None:
    log = [
        bet(market="h2h", selection="dallas cowboys", point=None, odds=180),
        bet(id=2, market="totals", selection="Over", point=44.5),
    ]
    events = [game(book("fanduel", chiefs(moneyline(-200, 170)), total(-110, -110, 45.5)))]

    first, second = (target.bet for target in capture(log, wanted(log), events, NOW).captured)

    assert (first.closing_odds, first.closing_point) == (170, None)
    assert (second.closing_odds, second.closing_point) == (-110, 45.5)


def test_a_moneyline_closes_against_the_books_that_price_the_draw_as_its_own_does() -> None:
    log = [
        bet(market="h2h", selection="Dallas Cowboys", point=None, odds=180),
        bet(id=2, market="h2h", selection="Dallas Cowboys", point=None, book="draftkings"),
    ]
    without, including = moneyline(-180, 150), with_draw(-170, 160, 1600)
    events = [game(book("fanduel", chiefs(without)), book("draftkings", chiefs(including)))]

    first, second = (target.bet for target in capture(log, wanted(log), events, NOW).captured)

    for closed, line in ((first, without), (second, including)):
        fair = fair_probabilities([each.price for each in line.outcomes], "power")
        assert closed.closing_fair == pytest.approx(fair[1])


def test_only_the_wanted_bets_are_captured_and_the_rest_of_the_log_is_kept() -> None:
    other = bet(id=2, event_id="another-game")
    events = [game(book("fanduel", chiefs(spread(-110, -110, -6.5))))]

    result = capture([bet(), other], [Target(bet())], events, NOW)

    assert [target.bet.id for target in result.captured] == [1]
    assert result.bets[1] is other


@pytest.mark.parametrize(
    ("events", "reason"),
    [
        ([], "the odds provider no longer lists this game"),
        ([game(kickoff=NOW - timedelta(minutes=1))], "the game has kicked off"),
        (
            [game(fetched_at=KICKOFF + timedelta(minutes=1))],
            "the game has kicked off",
        ),
        ([game()], "your book shows no price for this market now"),
        (
            [game(book("draftkings", chiefs(spread(-110, -110, -6.5))))],
            "your book shows no price for this market now",
        ),
        (
            [game(book("fanduel", chiefs(moneyline(-200, 170))))],
            "your book shows no price for this market now",
        ),
        (
            [game(book("fanduel", spread(-110, -110, -6.5)))],
            "your book's market has no side called Kansas City Chiefs",
        ),
    ],
)
def test_a_bet_without_a_closing_price_says_why(events: list[Event], reason: str) -> None:
    result = capture([bet()], [Target(bet())], events, NOW)

    assert result.captured == []
    assert result.bets == [bet()]
    assert [(miss.bet, miss.reason) for miss in result.missed] == [(bet(), reason)]


@pytest.mark.parametrize(
    ("changes", "gain"),
    [
        # The favourite laid 6.5 and closed at 7.5: a point better.
        ({"point": -6.5, "closing_point": -7.5}, 1.0),
        ({"point": -6.5, "closing_point": -6.0}, -0.5),
        # The underdog took 6.5 and the close gave 7.5: a point worse.
        ({"point": 6.5, "closing_point": 7.5}, -1.0),
        ({"point": 6.5, "closing_point": 6.5}, 0.0),
        ({"market": "totals", "selection": "Over", "point": 44.5, "closing_point": 46.0}, 1.5),
        ({"market": "totals", "selection": "Under", "point": 44.5, "closing_point": 46.0}, -1.5),
        ({"market": "totals", "selection": "under", "point": 47.0, "closing_point": 46.0}, 1.0),
        ({"market": "h2h", "point": None, "closing_point": None}, 0.0),
        ({"market": "player_pass_yds", "point": 250.5, "closing_point": 240.5}, 0.0),
    ],
)
def test_a_line_is_better_when_it_is_easier_to_win(changes: dict[str, object], gain: float) -> None:
    assert line_gain(bet(closing_odds=-110, closing_seen=SEEN, **changes)) == gain


def test_a_bet_without_a_closing_price_has_no_closing_value() -> None:
    assert closing_value(bet()) is None
    assert lead_time(bet()) is None


def test_a_closing_price_is_not_compared_with_a_bet_that_has_no_line() -> None:
    # A file the owner imports can hold a closing price for a spread with no line.
    imported = bet(point=None, closing_odds=-110, closing_point=-6.5, closing_seen=NOW)

    assert closing_value(imported) is None
    assert closing_value(imported.model_copy(update={"market": "h2h"})) is not None


def test_on_the_same_line_the_price_is_compared_with_the_close() -> None:
    took_plus_100 = bet(
        odds=100, closing_odds=-110, closing_point=-6.5, closing_fair=0.51, closing_seen=SEEN
    )

    value = closing_value(took_plus_100)

    assert value is not None
    assert value.line_gain == 0
    # +100 pays 2.0 and -110 pays 1.909, so the bet pays 4.8% more than the close.
    assert value.price_gain == pytest.approx(0.0476, abs=0.0001)
    assert value.fair_edge == pytest.approx(0.02)
    assert value.fair == 0.51
    assert value.verdict == AHEAD
    assert lead_time(took_plus_100) == timedelta(minutes=32)


def test_a_worse_price_than_the_close_is_behind_and_the_same_price_is_level() -> None:
    behind = closing_value(bet(odds=-120, closing_odds=-110, closing_seen=SEEN))
    level = closing_value(bet(closing_odds=-110, closing_seen=SEEN))

    assert behind is not None
    assert level is not None
    assert (behind.verdict, level.verdict) == (BEHIND, LEVEL)
    assert behind.fair_edge is None
    assert level.price_gain == 0


def test_a_moved_line_decides_the_verdict_and_no_price_is_compared() -> None:
    better_line = bet(odds=-120, closing_odds=-105, closing_point=-7.5, closing_seen=SEEN)
    worse_line = bet(odds=100, closing_odds=-110, closing_point=-5.5, closing_seen=SEEN)

    ahead, behind = closing_value(better_line), closing_value(worse_line)

    assert ahead == ClosingValue(1.0, None, None)
    assert ahead.verdict == AHEAD
    assert behind is not None
    assert behind.verdict == BEHIND


def test_a_boosted_bet_is_compared_at_its_price_before_the_boost() -> None:
    boosted = bet(
        odds=100,
        boost=50,
        closing_odds=-110,
        closing_point=-6.5,
        closing_fair=0.51,
        closing_seen=SEEN,
    )

    value = closing_value(boosted)

    assert value is not None
    # The listed +100 is what beats the close, as it would without the boost.
    assert value.price_gain == pytest.approx(0.0476, abs=0.0001)
    assert value.fair_edge == pytest.approx(0.02)
    # The boost turns 2.0 into 2.5, a quarter more, and the edge with it is 27.5%.
    assert value.boost_gain == pytest.approx(0.25)
    assert value.boosted_edge == pytest.approx(0.275)
    assert value.verdict == AHEAD


def test_a_boost_does_not_put_a_worse_price_ahead_of_the_close() -> None:
    value = closing_value(bet(odds=-120, boost=100, closing_odds=-110, closing_seen=SEEN))

    assert value is not None
    assert value.verdict == BEHIND
    assert value.boost_gain is not None
    assert value.boost_gain > 0
    assert value.boosted_edge is None


def test_a_boosted_bet_on_a_moved_line_keeps_the_boost_apart() -> None:
    moved = bet(odds=100, boost=50, closing_odds=-105, closing_point=-7.5, closing_seen=SEEN)

    assert closing_value(moved) == ClosingValue(1.0, None, None, 0.25)


def test_a_bonus_bet_s_boost_is_a_share_of_what_a_win_pays_without_the_stake() -> None:
    # $20 at +100 pays back $40 with its stake and $20 without, and the boost adds $10.
    odds = {"odds": 100, "boost": 50, "closing_odds": -110, "closing_seen": SEEN}
    cash, bonus = (closing_value(bet(bonus_bet=bonus, **odds)) for bonus in (False, True))

    assert cash is not None
    assert bonus is not None
    assert (cash.boost_gain, bonus.boost_gain) == (0.25, 0.5)
    # The price is compared with the close the same way for both.
    assert cash.price_gain == bonus.price_gain


def test_a_boosted_bet_at_odds_that_pay_next_to_nothing_can_still_be_read() -> None:
    # So one slip in the odds of a bet in the log does not stop the whole log from being
    # listed. Odds of -1e18 come too close to a price of 1 for a float, and get the smallest
    # price above it.
    close = {"closing_odds": -110, "closing_fair": 0.5, "closing_seen": SEEN}
    cash, bonus = (bet(odds=-1e18, boost=50, bonus_bet=kind, **close) for kind in (False, True))
    cash_value, bonus_value = closing_value(cash), closing_value(bonus)

    assert cash.price > 1.0
    assert cash.to_win == pytest.approx(0.0)
    assert cash_value is not None
    assert bonus_value is not None
    # A win pays next to nothing, so the edge is minus the chance of a loss.
    assert cash_value.fair_edge == pytest.approx(-0.5)
    assert cash_value.boosted_edge == pytest.approx(-0.5)
    assert (cash_value.boost_gain, bonus_value.boost_gain) == pytest.approx((0.0, 0.5))
    assert bonus_value.fair == 0.5


def test_a_bet_without_a_boost_has_no_boost_to_show() -> None:
    value = closing_value(bet(odds=100, closing_odds=-110, closing_fair=0.51, closing_seen=SEEN))

    assert value is not None
    assert (value.boost_gain, value.boosted_edge) == (None, None)


# Player props and parlays. The players, games and prices are made up.

OTHER_GAME = "fedcba9876543210fedcba9876543210"
LATER = KICKOFF + timedelta(hours=3)


def passing(*lines: tuple[float, int, int], player: str = "Quinn Backer") -> Market:
    """A passing yards market: each line's point, then its over and under in American odds."""
    outcomes = []
    for point, over, under in lines:
        outcomes += [
            Outcome("Over", price(over), point, player),
            Outcome("Under", price(under), point, player),
        ]
    return Market("player_pass_yds", SEEN, tuple(outcomes))


def prop(**overrides: Any) -> Bet:
    """An open bet on a made-up passer's over."""
    values: dict[str, Any] = {
        "market": "player_pass_yds",
        "selection": "Over",
        "player": "Quinn Backer",
        "point": 250.5,
        "odds": -115,
    }
    return bet(**(values | overrides))


def leg(**overrides: Any) -> dict[str, Any]:
    values: dict[str, Any] = {
        "event": "Dallas Cowboys at Kansas City Chiefs",
        "event_id": EVENT_ID,
        "kickoff": KICKOFF,
        "market": "h2h",
        "selection": "Kansas City Chiefs",
    }
    return values | overrides


def lions(**overrides: Any) -> dict[str, Any]:
    """A leg on the other made-up game, which kicks off three hours later."""
    values = {
        "event": "Green Bay Packers at Detroit Lions",
        "event_id": OTHER_GAME,
        "kickoff": LATER,
        "selection": "Detroit Lions",
    }
    return leg(**(values | overrides))


def parlay(*legs: dict[str, Any], count: int = 2, **overrides: Any) -> Bet:
    values: dict[str, Any] = {
        "event": "Two-leg parlay",
        "event_id": None,
        "kickoff": None,
        "market": "parlay",
        "selection": "Chiefs and Lions",
        "point": None,
        "odds": 264,
        "leg_count": count,
        "legs": list(legs),
    }
    return bet(**(values | overrides))


def test_a_player_prop_on_a_looked_up_game_can_be_captured() -> None:
    assert capturable(prop())
    assert is_prop(prop())
    # An over or an under needs its line; a yes on a player needs none.
    assert not capturable(prop(point=None))
    assert capturable(prop(market="player_anytime_td", selection="Yes", point=None))
    # Without the player, the words are the owner's own and nothing can be matched.
    assert not capturable(prop(player=None))


def test_a_prop_is_captured_for_its_player_and_side() -> None:
    other = passing((230.5, -110, -110), player="Made-up Backup")
    events = [
        game(
            book(
                "fanduel",
                Market(other.key, SEEN, passing((250.5, -120, 100)).outcomes + other.outcomes),
            )
        )
    ]

    (target,) = capture([prop()], [Target(prop())], events, NOW).captured

    assert (target.bet.closing_odds, target.bet.closing_point) == (-120, 250.5)
    assert target.bet.closing_fair == pytest.approx(0.523, abs=0.001)
    assert closing_value(target.bet) is not None


def test_a_prop_whose_own_line_is_gone_takes_the_nearest_one_as_a_moved_line() -> None:
    events = [game(book("fanduel", passing((240.5, -105, -115), (270.5, 150, -180))))]

    (target,) = capture([prop()], [Target(prop())], events, NOW).captured

    assert target.bet.closing_point == 240.5
    # An over at 250.5 when the close is 240.5 is ten yards harder to win.
    assert line_gain(target.bet) == -10.0
    value = closing_value(target.bet)
    assert value is not None
    assert value.verdict == BEHIND


def test_a_prop_whose_player_the_book_does_not_show_says_so() -> None:
    events = [game(book("fanduel", passing((230.5, -110, -110), player="Made-up Backup")))]

    result = capture([prop()], [Target(prop())], events, NOW)

    assert [miss.reason for miss in result.missed] == [
        "your book's market has no Over for Quinn Backer"
    ]


def spelled_two_ways() -> Event:
    """Four books on one made-up passer. Two write a stop after the "Jr"."""
    return game(
        book("fanduel", passing((250.5, -120, 100), player="Pat Passer Jr")),
        book("draftkings", passing((250.5, -115, -105), player="Pat Passer Jr.")),
        book("betmgm", passing((250.5, -110, -110), player="Pat Passer Jr.")),
        book("pinnacle", passing((250.5, -108, -108), player="Pat Passer Jr")),
    )


@pytest.mark.parametrize(
    "logged", ["Pat Passer Jr", "Pat Passer Jr.", "pat passer jr", "Pat Passer"]
)
@pytest.mark.parametrize(("its_book", "close"), [("fanduel", -120), ("draftkings", -115)])
def test_a_prop_closes_on_its_player_however_the_log_and_the_books_spell_them(
    logged: str, its_book: str, close: int
) -> None:
    """A hedge is logged as the promotion's book writes the name, and not as its own does."""
    pick = prop(player=logged, book=its_book)
    pairs = [(-120, 100), (-115, -105), (-110, -110), (-108, -108)]
    fair = [fair_probabilities([price(one), price(two)], "power")[0] for one, two in pairs]

    (target,) = capture([pick], [Target(pick)], [spelled_two_ways()], NOW).captured

    assert (target.bet.closing_odds, target.bet.closing_point) == (close, 250.5)
    # Every book's price counts toward the fair chance.
    assert target.bet.closing_fair == pytest.approx(sum(fair) / 4)
    # The log keeps the name it had.
    assert target.bet.player == logged


def test_a_parlay_leg_closes_on_its_player_however_the_name_is_spelled() -> None:
    passer = {"market": "player_pass_yds", "selection": "Over", "point": 250.5}
    two = parlay(leg(**passer, player="Pat Passer Jr."), lions())
    single = prop(player="Pat Passer Jr")

    (target,) = capture([two], [Target(two, 0)], [spelled_two_ways()], NOW).captured
    (alone,) = capture([single], [Target(single)], [spelled_two_ways()], NOW).captured

    closed = target.bet.legs[0]
    assert (closed.closing_odds, closed.closing_fair) == (-120, alone.bet.closing_fair)


def test_a_prop_s_own_book_counts_toward_its_close_when_it_has_the_player_twice() -> None:
    once = spelled_two_ways()
    again = passing((250.5, -120, 100), player="Pat Passer Jr.")
    own = replace(again, outcomes=once.books[0].markets[0].outcomes + again.outcomes)
    twice = replace(once, books=(book("fanduel", own), *once.books[1:]))
    pick = prop(player="Pat Passer Jr")

    assert capture([pick], [Target(pick)], [twice], NOW) == capture(
        [pick], [Target(pick)], [once], NOW
    )


@pytest.mark.parametrize(
    ("logged", "close"),
    [
        ("Pat Passer", -120),
        ("Pat Passer Jr.", -105),
        # Written otherwise than any book has it, and still the son by his "Jr".
        ("Pat Passer Jr", -105),
        # It could be either of them, so neither's price is taken.
        ("Pat Passer Sr", None),
    ],
)
def test_a_father_s_prop_never_closes_at_his_son_s_price(logged: str, close: int | None) -> None:
    father = passing((250.5, -120, 100), player="Pat Passer")
    son = passing((250.5, -105, -115), player="Pat Passer Jr.")
    both = replace(father, outcomes=father.outcomes + son.outcomes)
    pick = prop(player=logged)

    result = capture([pick], [Target(pick)], [game(book("fanduel", both))], NOW)

    assert [target.bet.closing_odds for target in result.captured] == ([close] if close else [])
    assert [miss.reason for miss in result.missed] == (
        [] if close else ["your book's market has no Over for Pat Passer Sr"]
    )


def test_a_father_his_book_has_taken_off_does_not_close_at_his_son_s_price() -> None:
    father = passing((250.5, -120, 100), player="Pat Passer")
    son = passing((250.5, -105, -115), player="Pat Passer Jr.")
    both = replace(father, outcomes=father.outcomes + son.outcomes)
    pick = prop(player="Pat Passer")

    result = capture(
        [pick], [Target(pick)], [game(book("fanduel", son), book("betmgm", both))], NOW
    )

    assert [miss.reason for miss in result.missed] == [
        "your book's market has no Over for Pat Passer"
    ]


@pytest.mark.parametrize(
    ("side", "closing_point", "gain"),
    [("Over", 260.5, 10.0), ("Under", 260.5, -10.0), ("under", 240.5, 10.0)],
)
def test_a_player_line_is_better_when_it_is_easier_to_win(
    side: str, closing_point: float, gain: float
) -> None:
    moved = prop(selection=side, closing_odds=-110, closing_point=closing_point, closing_seen=SEEN)

    assert line_gain(moved) == gain


def test_props_are_read_one_game_at_a_time_with_every_market_on_it() -> None:
    wanted = [
        Target(prop()),
        Target(prop(id=2, market="player_rush_yds")),
        Target(prop(id=3, event_id=OTHER_GAME)),
        Target(bet(id=4)),
    ]

    assert prop_reads(wanted) == [
        PropRead("americanfootball_nfl", EVENT_ID, ("player_pass_yds", "player_rush_yds")),
        PropRead("americanfootball_nfl", OTHER_GAME, ("player_pass_yds",)),
    ]


def test_each_matched_leg_of_an_open_parlay_is_read_before_its_own_kickoff() -> None:
    two = parlay(leg(), lions())

    assert targets(two) == [Target(two, 0), Target(two, 1)]
    assert due([two], NOW) == [Target(two, 0)]
    read = parlay(leg(closing_odds=-170, closing_seen=SEEN), lions())
    assert due([read], KICKOFF + timedelta(minutes=150)) == [Target(read, 1)]
    assert next_due([read], KICKOFF) == Target(read, 1)
    # A leg is read though the rest of the parlay is not in yet.
    assert targets(parlay(leg(), count=3)) == [Target(parlay(leg(), count=3), 0)]
    assert targets(parlay(leg(), lions(), result="won", settled=LATER)) == []


def test_a_parlay_can_be_given_a_closing_price_once_every_leg_is_matched() -> None:
    assert capturable(parlay(leg(), lions()))
    assert not capturable(parlay(leg(), lions(), count=3))
    assert not capturable(parlay(leg(), lions(market="spreads")))
    assert not capturable(parlay())


def test_a_same_game_parlay_gets_no_closing_price_from_its_legs() -> None:
    same = parlay(leg(), leg(market="totals", selection="Over", point=44.5))

    assert not capturable(same)
    assert targets(same) == []
    assert parlay_waiting(same, steps=COMMANDS) == (
        "Two of its legs are on one game. A book prices a same-game parlay as a whole, so "
        "the closes of its legs do not make its closing price."
    )


@pytest.mark.parametrize(
    "dead",
    [
        # Who wins the first half, and a spread logged without its line.
        {"market": "h2h_h1"},
        {"market": "spreads", "point": None},
    ],
)
def test_a_parlay_with_a_leg_no_close_is_read_for_has_no_leg_read(dead: dict[str, Any]) -> None:
    held = parlay(leg(), lions(**dead))

    assert not capturable(held)
    # Its other leg's close would cost credits and count for nothing.
    assert targets(held) == []
    assert parlay_waiting(held, steps=COMMANDS) == (
        "No closing price is read for one of its legs: that needs a moneyline, a spread, a "
        "total, an alternate line or a player prop, with its line."
    )
    # With a leg still to match, the parlay waits for it as before.
    waiting = parlay(leg(), count=2)
    assert [target.leg for target in targets(waiting)] == [0]


def test_a_capture_of_a_leg_keeps_its_close_on_the_leg() -> None:
    two = parlay(leg(), lions())
    events = [game(book("fanduel", chiefs(moneyline(-170, 150))))]

    (target,) = capture([two], [Target(two, 0)], events, NOW).captured

    first, second = target.bet.legs
    assert (first.closing_odds, first.closing_seen) == (-170, SEEN)
    assert second.closing_odds is None
    assert target.bet.closing_odds is None
    assert parlay_close(target.bet) is None
    assert parlay_waiting(target.bet, steps=COMMANDS) == (
        "Closing prices read for 1 of its 2 legs. Each is read within an hour of its own "
        "game's kickoff."
    )


def test_a_parlay_s_close_is_its_legs_closes_multiplied() -> None:
    closed = {"closing_seen": SEEN}
    two = parlay(
        leg(closing_odds=-170, closing_fair=0.615, **closed),
        lions(closing_odds=-140, closing_fair=0.565, **closed),
    )

    close = parlay_close(two)

    assert close is not None
    # 1.588 times 1.714 is 2.723, which is +172.
    assert close.price == pytest.approx(2.7227, abs=0.0001)
    assert close.odds == 172
    assert close.fair == pytest.approx(0.615 * 0.565)
    value = closing_value(two)
    assert value is not None
    # +264 pays 3.64, a third more than the close.
    assert value.price_gain == pytest.approx(3.64 / 2.7227 - 1.0, abs=0.0001)
    assert value.fair_edge == pytest.approx(3.64 * 0.615 * 0.565 - 1.0)
    assert value.fair == pytest.approx(0.615 * 0.565)
    assert value.verdict == AHEAD
    assert lead_time(two) is None


def test_a_parlay_without_every_fair_chance_has_no_edge_at_the_close() -> None:
    closed = {"closing_seen": SEEN}
    two = parlay(leg(closing_odds=-170, **closed), lions(closing_odds=-140, **closed))

    close = parlay_close(two)
    value = closing_value(two)

    assert close is not None
    assert close.fair is None
    assert value is not None
    assert (value.fair_edge, value.fair) == (None, None)


def test_a_parlay_whose_leg_s_line_moved_has_no_closing_price() -> None:
    closed = {"closing_seen": SEEN, "closing_odds": -110}
    moved = parlay(
        leg(market="spreads", point=-6.5, closing_point=-7.5, **closed),
        lions(market="totals", selection="Over", point=44.5, closing_point=44.5, **closed),
    )

    assert parlay_close(moved) is None
    assert closing_value(moved) is None
    assert parlay_waiting(moved, steps=COMMANDS) == (
        "The line moved on leg 1, so the closes of its legs are prices for another parlay "
        "and give it no closing price."
    )


NBA = "basketball_nba"


@pytest.mark.parametrize(
    ("placed", "counted"),
    [
        (bet(), "exposure and your stake limits count"),
        (bet(bonus_bet=True), "exposure counts"),
        (bet(sport=NBA), "your stake limits count"),
        (bet(sport=NBA, bonus_bet=True), None),
        # One of its legs can be on an NFL game.
        (parlay(sport=NBA), "exposure and your stake limits count"),
        (parlay(sport=NBA, bonus_bet=True), "exposure counts"),
    ],
)
def test_a_bet_is_matched_for_what_would_count_it_on_its_game(
    placed: Bet, counted: str | None
) -> None:
    assert counted_by(placed) == counted


def test_a_parlay_still_to_be_matched_says_how_many_legs_are_in() -> None:
    assert parlay_waiting(parlay(leg(), count=3), steps=COMMANDS) == (
        "1 of its 3 legs are matched to a game. Add the rest with `sportstools bets leg` so "
        f"it can get a closing price. {TWO_ON_ONE_GAME}"
    )
    # Where the legs are matched on a page, the line names the page's step instead.
    on_a_page = replace(COMMANDS, match_rest="Match the rest under the bet")
    assert parlay_waiting(parlay(leg(), count=3), steps=on_a_page) == (
        "1 of its 3 legs are matched to a game. Match the rest under the bet so it can get a "
        f"closing price. {TWO_ON_ONE_GAME}"
    )
    assert parlay_waiting(parlay(leg_count=None), steps=COMMANDS) is None
    assert parlay_waiting(bet(), steps=COMMANDS) is None


def test_a_parlay_whose_leg_kicked_off_unread_will_get_no_close() -> None:
    closed = {"closing_seen": SEEN, "closing_odds": -170}
    three = parlay(leg(**closed), lions(), leg(event_id="a" * 32, kickoff=LATER), count=3)

    assert parlay_waiting(three, NOW, steps=COMMANDS) == (
        "Closing prices read for 1 of its 3 legs. Each is read within an hour of its own "
        "game's kickoff."
    )
    assert parlay_waiting(three, LATER, steps=COMMANDS) == (
        "The games of legs 2, 3 started before its closing price was read, so the parlay "
        "gets no closing price."
    )
    two = parlay(leg(), lions(**closed), count=2)
    assert parlay_waiting(two, KICKOFF, steps=COMMANDS) == (
        "The game of leg 1 started before its closing price was read, so the parlay gets "
        "no closing price."
    )


SPREAD_LEG: dict[str, Any] = {"market": "spreads", "point": -6.5}
MOVED: dict[str, Any] = {"closing_seen": SEEN, "closing_odds": -110, "closing_point": -7.5}


@pytest.mark.parametrize(
    ("legs", "why"),
    [
        (
            [leg(), leg(market="totals", selection="Over", point=44.5)],
            "Two of its legs are on one game. A book prices a same-game parlay as a whole, so "
            "the closes of its legs do not make its closing price.",
        ),
        (
            [leg(), lions()],
            "The game of leg 1 started before its closing price was read, so the parlay gets no "
            "closing price.",
        ),
        (
            [leg(**SPREAD_LEG, **MOVED), lions()],
            "The line moved on leg 1, so the closes of its legs are prices for another parlay "
            "and give it no closing price.",
        ),
    ],
    ids=["two legs on one game", "a leg's game started unread", "a leg closed on a moved line"],
)
def test_a_parlay_that_gets_no_close_still_says_how_many_legs_are_left(
    legs: list[dict[str, Any]], why: str
) -> None:
    whole = parlay(*legs, count=2)

    assert parlay_waiting(whole, KICKOFF, steps=COMMANDS) == why
    assert parlay_waiting(parlay(*legs, count=3), KICKOFF, steps=COMMANDS) == (
        f"{why} 1 of its 3 legs is still to be matched to a game. Add the rest with "
        "`sportstools bets leg` so exposure and your stake limits count all its games."
    )
    # Where the legs are matched on a page, the line names the page's step instead.
    on_a_page = replace(COMMANDS, match_rest="Match the rest under the bet")
    assert parlay_waiting(parlay(*legs, count=4), KICKOFF, steps=on_a_page) == (
        f"{why} 2 of its 4 legs are still to be matched to a game. Match the rest under the bet "
        "so exposure and your stake limits count all its games."
    )
    assert targets(parlay(*legs, count=3), KICKOFF) == []


def test_a_line_that_moved_before_its_game_starts_can_still_come_back() -> None:
    waiting = parlay(leg(**SPREAD_LEG, **MOVED), count=2)

    # It is read again until kickoff, so the parlay still waits for its other leg.
    assert (parlay_waiting(waiting, NOW, steps=COMMANDS) or "").startswith("1 of its 2 legs are")
    assert targets(waiting, NOW) == [Target(waiting, 0)]


def test_no_leg_is_read_for_a_parlay_that_can_no_longer_get_a_close() -> None:
    # The first leg's game started at one o'clock with no close read for it.
    three = parlay(leg(), lions(), lions(event_id="a" * 32), count=3)
    later = KICKOFF + timedelta(minutes=150)

    assert targets(three) == [Target(three, 0), Target(three, 1), Target(three, 2)]
    assert targets(three, later) == []
    assert due([three], later) == []
    assert next_due([three], later) is None
    # A leg whose close was read before its game is no reason to stop.
    read = parlay(leg(closing_odds=-170, closing_seen=SEEN), lions(), count=2)
    assert due([read], later) == [Target(read, 1)]


def test_no_leg_is_read_for_a_parlay_whose_started_leg_closed_on_a_moved_line() -> None:
    moved = {"closing_seen": SEEN, "closing_odds": -110, "closing_point": -7.5}
    two = parlay(leg(market="spreads", point=-6.5, **moved), lions())

    # Before the first game starts its line can still come back, so both legs are read.
    assert due([two], NOW) == [Target(two, 0)]
    # Once it has started, the moved line is final, and the parlay can get no close.
    assert due([two], LATER - timedelta(minutes=30)) == []
    assert next_due([two], KICKOFF) is None
    # A line that did not move is no reason to stop.
    level = parlay(leg(market="spreads", point=-6.5, **(moved | {"closing_point": -6.5})), lions())
    assert due([level], LATER - timedelta(minutes=30)) == [Target(level, 1)]


# Games moved to another time after their bets were matched, as the NFL moves late-season
# games. The times are made up.

EARLIER = KICKOFF - timedelta(days=1)


def test_a_game_listed_at_another_time_is_moved_and_one_listed_as_logged_or_not_is_not() -> None:
    chiefs_bet, lions_bet, other = bet(), bet(id=2, event_id=OTHER_GAME), bet(id=3, event_id="x")
    picks = [Target(chiefs_bet), Target(lions_bet), Target(other)]

    found = moved(picks, {EVENT_ID: LATER, OTHER_GAME: KICKOFF})

    assert found == [Move(Target(chiefs_bet), KICKOFF, LATER)]
    assert moved(picks, {}) == []


def test_a_move_changes_the_kickoff_of_its_bet_or_its_leg_and_nothing_else() -> None:
    single, two, other = bet(), parlay(leg(), lions(), id=2), bet(id=3, event_id=OTHER_GAME)
    moves = moved(targets(single) + targets(two), {EVENT_ID: EARLIER, OTHER_GAME: KICKOFF})

    changed = rescheduled([single, two, other], moves)

    assert changed == [
        single.model_copy(update={"kickoff": EARLIER}),
        parlay(leg(kickoff=EARLIER), lions(kickoff=KICKOFF), id=2),
        other,
    ]


@pytest.mark.parametrize(
    ("placed", "legs"),
    [
        (parlay(leg(), leg(market="totals", selection="Over", point=47.5)), [0, 1]),
        (parlay(leg(), leg(market="h2h_h1")), [0, 1]),
        (parlay(leg(), lions()), [0, 1]),
        (parlay(leg()), [0]),
        (parlay(), []),
        (bet(), [None]),
        (bet(market="h2h_h1", point=None), [None]),
        # A bet in the owner's own words is on no game the provider knows.
        (bet(event_id=None), []),
        (bet(market="outrights", point=None), []),
        (settled("won"), []),
    ],
    ids=[
        "a same-game parlay",
        "a leg no close is read for",
        "a parlay across games",
        "a leg still to match",
        "no leg matched",
        "a single bet",
        "a single no close is read for",
        "in the owner's own words",
        "a futures bet",
        "a settled bet",
    ],
)
def test_every_game_an_open_bet_is_on_is_known_whether_or_not_a_close_is_read(
    placed: Bet, legs: list[int | None]
) -> None:
    assert [target.leg for target in on_games(placed)] == legs


SECONDS = timedelta(seconds=30)


@pytest.mark.parametrize(
    ("listed_at", "count", "then"),
    [
        # As the promotions log it: to the minute, where a leg has its game's own seconds.
        (KICKOFF, 2, EARLIER),
        # At a time of the owner's own, or with a leg still to come, which may start first.
        (KICKOFF - timedelta(hours=1), 2, KICKOFF - timedelta(hours=1)),
        (KICKOFF, 3, KICKOFF),
        (None, 2, None),
    ],
    ids=["at its first leg's kickoff", "at another time", "a leg to match", "at no time"],
)
def test_a_parlay_listed_at_its_first_leg_s_kickoff_moves_with_it(
    listed_at: datetime | None, count: int, then: datetime | None
) -> None:
    both = (leg(kickoff=KICKOFF + SECONDS), leg(kickoff=KICKOFF + SECONDS, market="totals"))
    placed = parlay(*both, count=count, kickoff=listed_at)

    (changed,) = rescheduled([placed], moved(on_games(placed), {EVENT_ID: EARLIER}))

    assert {each.kickoff for each in changed.legs} == {EARLIER}
    assert changed.kickoff == then


def test_a_parlay_is_listed_at_the_first_of_its_games_after_one_moves_past_the_other() -> None:
    placed = parlay(leg(), lions(), kickoff=KICKOFF)
    much_later = LATER + timedelta(days=1)

    (changed,) = rescheduled([placed], moved(on_games(placed), {EVENT_ID: much_later}))

    assert changed.kickoff == LATER


# Alternate spreads and totals: a game's lines at other numbers than the main one. The
# lines and prices are made up.


def alternate(**overrides: Any) -> Bet:
    """An open bet on an alternate total, well over the game's main one."""
    values: dict[str, Any] = {
        "market": "alternate_totals",
        "selection": "Over",
        "point": 52.5,
        "odds": 250,
    }
    return bet(**(values | overrides))


def chiefs_by(point: float, chiefs_price: float, cowboys_price: float) -> Market:
    """The fake game's alternate spreads at one line: the Chiefs' handicap and prices."""
    return chiefs(alternate_spreads((point, chiefs_price, cowboys_price)))


def test_an_alternate_line_on_a_looked_up_game_can_be_captured_and_needs_its_line() -> None:
    assert capturable(alternate())
    assert capturable(alternate(market="alternate_spreads", selection="Kansas City Chiefs"))
    assert not capturable(alternate(point=None))
    assert not is_prop(alternate())
    assert Target(alternate()).by_game
    assert Target(prop()).by_game
    assert not Target(bet()).by_game


def test_an_alternate_total_closes_at_its_own_number_against_the_family_consensus() -> None:
    events = [
        game(
            book("fanduel", total(-110, -110, 44.5), alternate_totals((52.5, 230, -300))),
            # DraftKings' main total is at the bet's number, and counts in the consensus.
            book("draftkings", total(-110, -110, 52.5)),
        )
    ]

    (target,) = capture([alternate()], [Target(alternate())], events, NOW).captured
    closed = target.bet

    assert (closed.closing_odds, closed.closing_point, closed.closing_seen) == (230, 52.5, SEEN)
    fanduel = fair_probabilities([price(230), price(-300)], "power")[0]
    assert closed.closing_fair == pytest.approx((fanduel + 0.5) / 2)
    assert line_gain(closed) == 0.0
    value = closing_value(closed)
    assert value is not None
    assert value.price_gain == pytest.approx(price(250) / price(230) - 1)
    assert value.verdict == AHEAD


def test_an_alternate_line_the_book_moved_its_main_line_to_closes_there() -> None:
    events = [game(book("fanduel", total(-105, -115, 52.5), alternate_totals((51.5, -120, 100))))]

    (target,) = capture([alternate()], [Target(alternate())], events, NOW).captured

    assert (target.bet.closing_odds, target.bet.closing_point) == (-105, 52.5)


def test_an_alternate_line_shown_in_both_markets_takes_the_longer_price() -> None:
    events = [game(book("fanduel", total(-110, -110, 52.5), alternate_totals((52.5, 100, -120))))]

    (target,) = capture([alternate()], [Target(alternate())], events, NOW).captured

    assert target.bet.closing_odds == 100


def test_an_alternate_line_closes_at_no_other_number() -> None:
    spread = alternate(market="alternate_spreads", selection="Kansas City Chiefs", point=-10.5)
    log = [alternate(), spread, alternate(id=3, book="draftkings")]
    events = [
        game(
            book(
                "fanduel",
                alternate_totals((51.5, 210, -270), (53.5, 250, -330)),
                chiefs_by(-9.5, 180, -220),
            )
        )
    ]

    result = capture(log, wanted(log), events, NOW)

    assert result.captured == []
    assert [miss.reason for miss in result.missed] == [
        "your book shows no Over 52.5 now",
        "your book shows no Kansas City Chiefs -10.5 now",
        "your book shows no price for this market now",
    ]


def test_an_alternate_spread_closes_for_its_team_at_its_handicap() -> None:
    spread = alternate(market="alternate_spreads", selection="Kansas City Chiefs", point=-10.5)
    events = [game(book("fanduel", chiefs_by(-10.5, 200, -250), chiefs(spread_line(-6.5))))]

    (target,) = capture([spread], [Target(spread)], events, NOW).captured

    assert (target.bet.closing_odds, target.bet.closing_point) == (200, -10.5)
    assert target.bet.closing_fair is not None


def spread_line(point: float) -> Market:
    """The fake game's main spread, at level prices."""
    return spread(-110, -110, point)


def test_a_main_total_still_closes_at_the_book_s_main_line_when_alternates_are_read() -> None:
    main = bet(market="totals", selection="Over", point=44.5)
    events = [game(book("fanduel", total(-110, -110, 45.5), alternate_totals((44.5, -130, 110))))]

    (target,) = capture([main], [Target(main)], events, NOW).captured

    assert (target.bet.closing_odds, target.bet.closing_point) == (-110, 45.5)
    assert line_gain(target.bet) == 1.0


def test_an_alternate_spread_s_line_gain_is_a_spread_s() -> None:
    edited = alternate(
        market="alternate_spreads",
        selection="Kansas City Chiefs",
        point=-10.5,
        closing_odds=-110,
        closing_point=-9.5,
        closing_seen=SEEN,
    )

    assert line_gain(edited) == -1.0


def test_an_alternate_line_is_read_with_its_game_s_main_line_unless_that_is_read_already() -> None:
    wanted = [
        Target(alternate()),
        Target(alternate(id=2, market="alternate_spreads", selection="Kansas City Chiefs")),
        Target(prop(id=3)),
        Target(alternate(id=4, event_id=OTHER_GAME)),
    ]

    assert prop_reads(wanted) == [
        PropRead(
            "americanfootball_nfl",
            EVENT_ID,
            ("alternate_spreads", "alternate_totals", "player_pass_yds", "spreads", "totals"),
        ),
        PropRead("americanfootball_nfl", OTHER_GAME, ("alternate_totals", "totals")),
    ]
    assert prop_reads(wanted[3:], {"americanfootball_nfl": ["h2h", "totals"]}) == [
        PropRead("americanfootball_nfl", OTHER_GAME, ("alternate_totals",))
    ]


def test_a_leg_in_another_sport_is_read_in_its_own() -> None:
    scorer = {"market": "player_points", "selection": "Over", "player": "Made-up Scorer"}
    mixed = parlay(leg(), lions(**scorer, point=9.5, sport="basketball_nba"))

    found = targets(mixed)

    assert [target.sport for target in found] == ["americanfootball_nfl", "basketball_nba"]
    assert prop_reads(found) == [PropRead("basketball_nba", OTHER_GAME, ("player_points",))]


@pytest.mark.parametrize(
    ("markets", "kind"),
    [
        (["player_pass_yds"], "props"),
        (["alternate_totals", "totals"], "alternate lines"),
        (["alternate_spreads", "player_pass_yds", "spreads"], "props and alternate lines"),
    ],
)
def test_a_read_of_one_game_is_named_for_what_it_reads(markets: list[str], kind: str) -> None:
    assert by_game_kind(markets) == kind


def test_a_parlay_leg_on_an_alternate_line_gets_its_close_at_its_number() -> None:
    two = parlay(
        leg(market="alternate_spreads", point=-10.5),
        lions(market="alternate_totals", selection="Over", point=52.5),
    )
    assert capturable(two)
    events = [game(book("fanduel", chiefs_by(-10.5, 200, -250)))]

    (target,) = capture([two], [Target(two, 0)], events, NOW).captured

    closed = target.bet.legs[0]
    assert (closed.closing_odds, closed.closing_point) == (200, -10.5)
    # Its line cannot have moved, so the parlay waits only for its other leg.
    assert parlay_waiting(target.bet, NOW, steps=COMMANDS) == (
        "Closing prices read for 1 of its 2 legs. Each is read within an hour of its own "
        "game's kickoff."
    )


# Props on an alternate line: a player's lines at other numbers than his main one, which
# books mostly show with the over alone. The lines and prices are made up.

PASSER = "Quinn Backer"
PASSING_ALTERNATE = "player_pass_yds_alternate"


def far_over(**overrides: Any) -> Bet:
    """An open bet on the made-up passer's over, well past his main line."""
    return prop(**({"market": PASSING_ALTERNATE, "point": 274.5, "odds": 190} | overrides))


def overs(*lines: tuple[float, float]) -> Market:
    """The passer's alternate lines: each one's number, and the price of its over alone."""
    sides = [points(PASSER, point, over).outcomes[0] for point, over in lines]
    return Market(PASSING_ALTERNATE, SEEN, tuple(sides))


def test_a_prop_on_an_alternate_line_closes_against_the_family_consensus() -> None:
    main = passing((250.5, -110, -110))
    # DraftKings' main line is at the bet's number, and counts in full.
    events = [
        game(
            book("fanduel", main, overs((274.5, 175))),
            book("draftkings", passing((274.5, 160, -200))),
        )
    ]

    (target,) = capture([far_over()], [Target(far_over())], events, NOW).captured
    closed = target.bet

    assert (closed.closing_odds, closed.closing_point, closed.closing_seen) == (175, 274.5, SEEN)
    # FanDuel's share is an estimate, from the margin on its main line: at level prices the
    # power method's exponent takes 1 / 1.909 to a half.
    fanduel = price(175) ** (math.log(0.5) / math.log(price(-110)))
    draftkings = fair_probabilities([price(160), price(-200)], "power")[0]
    expected = pytest.approx((fanduel + draftkings) / 2)
    assert closed.closing_fair == expected
    value = closing_value(closed)
    pays_more = pytest.approx(price(190) / price(175) - 1)
    assert value is not None
    assert value.price_gain == pays_more
    assert value.fair_edge is not None


def test_a_prop_on_an_alternate_line_closes_however_the_name_is_spelled() -> None:
    main = passing((250.5, -110, -110), player="Quinn Backer Jr.")
    (far,) = overs((274.5, 175)).outcomes
    shown = replace(overs(), outcomes=(replace(far, description="Quinn Backer Jr."),))
    events = [
        game(book("fanduel", main, shown), book("draftkings", passing((274.5, 160, -200)))),
    ]

    (target,) = capture([far_over()], [Target(far_over())], events, NOW).captured

    assert (target.bet.closing_odds, target.bet.closing_point) == (175, 274.5)
    fanduel = price(175) ** (math.log(0.5) / math.log(price(-110)))
    draftkings = fair_probabilities([price(160), price(-200)], "power")[0]
    assert target.bet.closing_fair == pytest.approx((fanduel + draftkings) / 2)


def test_a_prop_on_an_alternate_line_closes_at_the_main_line_once_that_is_at_its_number() -> None:
    moved_there = [game(book("fanduel", passing((274.5, -105, -115)), overs((249.5, -150))))]
    in_both = [game(book("fanduel", passing((274.5, -110, -110)), overs((274.5, 100))))]

    (at_main,) = capture([far_over()], [Target(far_over())], moved_there, NOW).captured
    (longer,) = capture([far_over()], [Target(far_over())], in_both, NOW).captured

    assert (at_main.bet.closing_odds, at_main.bet.closing_point) == (-105, 274.5)
    assert longer.bet.closing_odds == 100


def test_a_prop_on_an_alternate_line_closes_at_no_other_number_or_player() -> None:
    backup = points("Made-up Backup", 274.5, 400, key=PASSING_ALTERNATE)
    log = [
        far_over(),
        far_over(id=2, selection="Yes", point=None),
        far_over(id=3, book="draftkings"),
    ]
    alternates = Market(PASSING_ALTERNATE, SEEN, overs((299.5, 210)).outcomes + backup.outcomes)
    events = [game(book("fanduel", passing((270.5, -110, -110)), alternates))]

    result = capture(log, wanted(log), events, NOW)

    assert result.captured == []
    assert [miss.reason for miss in result.missed] == [
        "your book shows no Quinn Backer Over 274.5 now",
        "your book shows no Quinn Backer Yes now",
        "your book shows no price for this market now",
    ]


def test_a_prop_too_far_from_its_main_line_closes_without_a_fair_chance() -> None:
    far = overs((324.5, 400))
    fanduel = book("fanduel", passing((250.5, -110, -110)), far)
    estimate = one_sided_estimate(fanduel, far, far.outcomes[0])
    long_shot = far_over(point=324.5)

    (target,) = capture([long_shot], [Target(long_shot)], [game(fanduel)], NOW).captured

    assert estimate is not None
    assert estimate.gap > MAX_ESTIMATE_GAP
    assert (target.bet.closing_odds, target.bet.closing_fair) == (400, None)


def test_a_main_prop_keeps_its_close_when_an_alternate_one_is_read_beside_it() -> None:
    log = [prop(), far_over(id=2)]
    main = passing((255.5, -120, 100))
    alone = [game(book("fanduel", main), book("draftkings", main))]
    # An alternate line at the main bet's own number is not its close, nor in its consensus.
    both = [
        game(
            book("fanduel", main, overs((250.5, -140), (274.5, 175))),
            book("draftkings", main, overs((255.5, -125))),
        )
    ]

    (before,) = capture(log[:1], wanted(log[:1]), alone, NOW).captured
    after = capture(log, wanted(log), both, NOW)

    assert (before.bet.closing_odds, before.bet.closing_point) == (-120, 255.5)
    assert before.bet.closing_fair is not None
    assert after.captured[0] == before


def test_a_prop_on_an_alternate_line_is_read_with_its_main_market() -> None:
    both = [Target(far_over()), Target(prop(id=2))]

    alone = prop_reads(both[:1])
    together = prop_reads(both)
    beside_the_games = prop_reads(both, {"americanfootball_nfl": ["totals"]})

    markets = ("player_pass_yds", PASSING_ALTERNATE)
    assert alone == [PropRead("americanfootball_nfl", EVENT_ID, markets)]
    # The main market is read once, whichever bets need it.
    assert together == alone
    assert beside_the_games == alone


def test_a_parlay_leg_on_a_player_s_alternate_line_closes_as_a_bet_does() -> None:
    passer = {"market": PASSING_ALTERNATE, "selection": "Over", "player": PASSER, "point": 274.5}
    two = parlay(leg(**passer), lions(closing_odds=-150, closing_fair=0.58, closing_seen=SEEN))
    events = [game(book("fanduel", passing((250.5, -110, -110)), overs((274.5, 175))))]

    (single,) = capture([far_over()], [Target(far_over())], events, NOW).captured
    (target,) = capture([two], [Target(two, 0)], events, NOW).captured

    closed = target.bet.legs[0]
    assert (closed.closing_odds, closed.closing_point) == (175, 274.5)
    assert closed.closing_fair is not None
    assert closed.closing_fair == single.bet.closing_fair
    close = parlay_close(target.bet)
    both_win = pytest.approx(closed.closing_fair * 0.58)
    assert close is not None
    assert close.fair == both_win


# A side that one market of a book has at two prices.

TWICE = "your book shows this side at two prices now, and nothing says which is right"


def twice(market: Market, *odds: float) -> Market:
    """The market with its first side at these prices too, in American odds."""
    first, *_ = market.outcomes
    return replace(
        market, outcomes=(*market.outcomes, *(replace(first, price=price(each)) for each in odds))
    )


@pytest.mark.parametrize(
    ("pick", "markets"),
    [
        (bet(), [twice(chiefs(spread(-110, -110, -6.5)), 120)]),
        # Its line moved, and the nearest number is the one at two prices.
        (bet(), [twice(chiefs(spread(-110, -110, -7.5)), 120)]),
        (bet(market="h2h", point=None), [twice(chiefs(moneyline(-170, 150)), -150)]),
        # The book still has his number, so the one beside it is no moved line.
        (prop(), [twice(passing((250.5, -110, -110), (260.5, 120, -140)), 130)]),
        (alternate(), [total(-110, -110), twice(alternate_totals((52.5, 230, -300)), 250)]),
        (far_over(), [passing((250.5, -110, -110)), twice(overs((274.5, 175)), 190)]),
    ],
)
def test_a_side_at_two_prices_is_no_close_and_one_kept_before_stays(
    pick: Bet, markets: list[Market]
) -> None:
    kept = {"closing_odds": -120, "closing_point": pick.point, "closing_seen": SEEN}
    log = [pick, pick.model_copy(update={"id": 2, **kept})]

    result = capture(log, wanted(log), [game(book("fanduel", *markets))], NOW)

    assert result.bets == log
    assert result.captured == []
    assert [miss.reason for miss in result.missed] == [TWICE, TWICE]


def test_a_close_is_taken_from_what_a_book_with_a_side_at_two_prices_shows_clearly() -> None:
    main = twice(total(-110, -110, 52.5), 400)
    under = alternate(id=2, selection="Under")
    log = [alternate(), under, bet(id=3, market="totals", selection="Under", point=52.5)]
    events = [game(book("fanduel", main, alternate_totals((52.5, 100, -125))))]

    closed = [target.bet.closing_odds for target in capture(log, wanted(log), events, NOW).captured]

    # The over is clear in the alternate market alone, and the under in both, where the longer
    # price stands.
    assert closed == [100, -110, -110]


def test_a_parlay_s_leg_at_two_prices_gets_no_close() -> None:
    two = parlay(leg(), lions(closing_odds=-150, closing_fair=0.58, closing_seen=SEEN))
    events = [game(book("fanduel", twice(chiefs(moneyline(-170, 150)), -150)))]

    result = capture([two], [Target(two, 0)], events, NOW)

    assert [(miss.target, miss.reason) for miss in result.missed] == [(Target(two, 0), TWICE)]
    assert result.bets == [two]
