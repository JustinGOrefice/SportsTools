"""Judging a price typed in by the other books' prices. Every game and price here is made up."""

from collections.abc import Sequence
from dataclasses import replace
from datetime import datetime, timedelta

import pytest

from sportstools.bets.models import BetsError
from sportstools.odds.consensus import family_chances, one_sided_chance
from sportstools.odds.maths import fair_probabilities
from sportstools.odds.models import BookOdds, Event, Market, Outcome
from sportstools.odds.pa_markets import PaMarkets
from sportstools.odds.the_odds_api import NFL
from sportstools.promos.plays import smart_play
from sportstools.promos.report import at_least
from sportstools.smart_bets.finder import SmartBet
from sportstools.smart_bets.typed_price import (
    OPTIONS,
    Judged,
    Typed,
    TypedBet,
    TypedPriceError,
    Unjudged,
    Why,
    judge,
    needs_more_lines,
    typed_bet,
    worth_at,
)
from tests.markets import EVERYTHING
from tests.promos.builders import (
    KICKOFF,
    NOW,
    UPDATED,
    KnownPushes,
    alternate_spreads,
    alternate_totals,
    at_two,
    book,
    event,
    moneyline,
    points,
    price,
    spread,
    total,
    with_draw,
)
from tests.smart_bets.builders import OTHER_BOOKS, market_books

NOTHING = PaMarkets(frozenset())


def typed(market: str = "spreads", **values: str | None) -> Typed:
    given: dict[str, str | None] = {"game": "home", "odds": "-110", "point": "-3.5"} | values
    return Typed("fanatics", market, **given)


def read(given: Typed, games: Sequence[Event] | None = None, now: datetime = NOW) -> TypedBet:
    listed = [event()] if games is None else games
    return typed_bet(given, OPTIONS, lambda _: listed, now)


def bet_on(market: str = "spreads", odds: float = -110, **values: object) -> TypedBet:
    """A bet on the home team at -3.5, or as given."""
    fields: dict[str, object] = {"name": "Home Team", "point": -3.5} | values
    return TypedBet(event(), "fanatics", market, odds=odds, **fields)


def passer(name: str = "Over", odds: float = -110, **values: object) -> TypedBet:
    fields: dict[str, object] = {"point": 24.5, "player": "Star Scorer"} | values
    return bet_on("player_points", odds, name=name, **fields)


def judged(game: Event, bet: TypedBet, offered: PaMarkets = EVERYTHING) -> Judged:
    return judge(game, bet, offered, NOW)


def the_bet(found: Judged) -> SmartBet:
    assert found.bet is not None
    return found.bet


def each_of(books: Sequence[str], *markets: Market) -> list[BookOdds]:
    return [book(key, *markets) for key in books]


# What is typed in, before a price is read.


def test_a_price_typed_in_is_on_its_game_and_its_side() -> None:
    later = event(event_id="game-2", kickoff=KICKOFF + timedelta(days=7))

    found = read(typed(odds="+102"), [later, event()])

    assert found.event.event_id == "game-1"
    assert (found.market, found.name, found.point, found.odds) == (
        "spreads",
        "Home Team",
        -3.5,
        102,
    )
    assert found.price == pytest.approx(2.02)


def test_the_side_can_be_the_other_team_in_the_game_named() -> None:
    assert read(typed(pick="away", point="+3.5")).name == "Away Team"


def test_the_day_picks_a_later_game_of_the_team() -> None:
    later = event(event_id="game-2", kickoff=KICKOFF + timedelta(days=7))

    found = read(typed(kickoff="2026-12-20"), [event(), later])

    assert found.event.event_id == "game-2"
    assert found.other_kickoff is None


def test_of_two_games_on_one_day_it_is_the_first_still_to_start() -> None:
    evening = event(event_id="game-2", kickoff=KICKOFF + timedelta(hours=6))
    another_team = event(event_id="game-3", home_team="Home City", kickoff=KICKOFF)
    both = [evening, event(), another_team]
    day = typed(game="home team", kickoff="2026-12-13")

    timed = read(typed(game="home team", kickoff="2026-12-13T19:00"), both)
    before = read(day, both)
    after = read(day, both, KICKOFF + timedelta(hours=1))

    assert (timed.event.event_id, timed.other_kickoff) == ("game-2", KICKOFF)
    assert (before.event.event_id, before.other_kickoff) == ("game-1", evening.kickoff)
    assert (after.event.event_id, after.other_kickoff) == ("game-2", KICKOFF)
    with pytest.raises(TypedPriceError, match="For the team's game on 2026-12-13, give that day"):
        read(typed(game="home team"), both, KICKOFF + timedelta(hours=1))


@pytest.mark.parametrize(
    ("market", "pick", "point", "player"),
    [
        ("alternate_spreads", None, "-3.5", None),
        ("totals", "OVER", "44.5", None),
        ("alternate_totals", "under", "+44.5", None),
        ("h2h", None, None, None),
        ("player_points", "over", "24.5", "Star Scorer"),
        ("player_points_alternate", "over", "24.5", "Star Scorer"),
        ("player_anytime_td", "yes", None, "Star Scorer"),
        ("spreads", None, "0", None),
    ],
)
def test_a_line_is_asked_for_in_its_main_market(
    market: str, pick: str | None, point: str | None, player: str | None
) -> None:
    found = read(typed(market, pick=pick, point=point, player=player))

    main = {"alternate_spreads": "spreads", "alternate_totals": "totals"}
    assert found.market == main.get(market, market.removesuffix("_alternate"))
    assert found.point == (None if point is None else float(point))


def test_a_minus_sign_copied_from_an_app_is_one() -> None:
    found = read(typed(odds="\N{MINUS SIGN}115", point="\N{MINUS SIGN}3.5"))

    assert (found.odds, found.point) == (-115, -3.5)


@pytest.mark.parametrize(
    ("given", "why"),
    [
        (typed(odds="105"), "--odds needs its sign, as the app shows it: +105 or -105"),
        (typed(odds="evens"), "--odds is American odds, such as -110 or +150, not evens"),
        (typed(odds=" "), "--odds is American odds, such as -110 or +150, not nothing"),
        (typed(odds="nan"), "--odds is American odds, such as -110 or +150, not nan"),
        (typed(odds="+50"), "--odds is +100 or longer, or -100 or shorter"),
        (typed(odds="+100001"), "at most 100,000 either way, not +100001"),
        (typed(point=None), "a spread needs its line: add --point, such as -6.5"),
        (typed(point="3.5"), "a spread's line needs its sign, as the app shows it: +3.5 or -3.5"),
        (typed(point="three"), "--point is a number, such as -6.5, not three"),
        (typed("totals", pick="over", point=None), "a total needs its line: add --point"),
        (typed("totals", pick="over", point="-44.5"), "the line of a total is above 0, not -44.5"),
        (typed("totals"), "a total is over or under: name its side with --pick"),
        (typed("h2h"), "a moneyline has no line, so leave --point out"),
        (
            typed("player_points", pick="home", player="Star Scorer"),
            "a player prop is over or under, or yes or no: name its side with --pick",
        ),
        (
            typed("player_points", pick="over", point=None, player="Star Scorer"),
            "an over or under on a player needs its line: add --point, such as 24.5",
        ),
        (
            typed("player_points", pick="over", point="24.5"),
            "a player prop needs its player: name them with --player",
        ),
        (
            typed("player_points", pick="over", point="24.5", player="..."),
            "a player prop needs its player",
        ),
        (
            typed("player_anytime_td", pick="yes", player="Star Scorer"),
            "a yes or no has no line, so leave --point out",
        ),
        (typed(player="Star Scorer"), "a moneyline, a spread or a total is on no player"),
        (typed("passing yards"), "passing yards is none of them"),
        (typed("parlay"), "this checks one bet on one game"),
        (typed("outrights"), "outrights is none of them"),
        (typed("player_pass-yds"), "player_pass-yds is none of them"),
        (typed("player_"), "player_ is none of them"),
        (typed(" "), "None was given"),
        (typed(kickoff="Sunday"), "--kickoff is a day, such as 2026-12-13, not Sunday"),
        (typed(game=" "), "name the game by one of its teams, with --game"),
    ],
)
def test_what_is_missing_or_wrong_is_said_before_the_games_are_listed(
    given: Typed, why: str
) -> None:
    def games(_: str) -> Sequence[Event]:
        raise AssertionError("the games were listed")

    with pytest.raises(TypedPriceError) as refused:
        typed_bet(given, OPTIONS, games, NOW)

    assert why in str(refused.value)


def test_a_game_that_is_not_listed_or_has_started_is_refused() -> None:
    wrong_day = typed(kickoff="2026-12-14")
    started = KICKOFF + timedelta(hours=1)
    one = [event()]
    two = [*one, event(event_id="game-2", kickoff=KICKOFF + timedelta(days=7))]
    refusals = []
    for given, games, now in (
        (typed(game="Nowhere"), one, NOW),
        (typed(game="team"), one, NOW),
        (wrong_day, two, NOW),
        (typed(), two, started),
        (typed(), one, started),
        (typed(kickoff="2026-12-13"), two, started),
        (typed(pick="Nowhere"), one, NOW),
    ):
        with pytest.raises(BetsError) as refused:
            read(given, games, now)
        refusals.append(str(refused.value))

    assert refusals == [
        "no listed game has a team called Nowhere. Check the name and --sport.",
        "team fits more than one team: Away Team, Home Team. Say which.",
        (
            "no listed game with a team called home kicks off on 2026-12-14. Check --kickoff, or "
            "leave it out for the next game."
        ),
        (
            "Away Team at Home Team has kicked off, and the other books' prices on it are in-play "
            "prices now, so none can be checked. For the team's game on 2026-12-20, give that day "
            "with --kickoff."
        ),
        (
            "Away Team at Home Team has kicked off, and the other books' prices on it are in-play "
            "prices now, so none can be checked."
        ),
        (
            "Away Team at Home Team has kicked off, and the other books' prices on it are in-play "
            "prices now, so none can be checked."
        ),
        "Nowhere does not pick one side of Away Team at Home Team. Name one of the teams.",
    ]


# What it is worth.


def test_the_fair_chance_is_the_other_books_alone() -> None:
    own = book("fanatics", spread(+200, -300))
    game = event(*each_of(OTHER_BOOKS, spread(-110, -110)), own)

    found = the_bet(judged(game, bet_on(odds=+105)))

    assert found.leg.chance.books == 4
    assert found.leg.probability == pytest.approx(0.5)
    assert found.leg.price == pytest.approx(2.05)
    assert found.edge == pytest.approx(0.025)


@pytest.mark.parametrize(("books", "enough"), [(3, False), (4, True)])
def test_a_stake_needs_four_books_beside_its_own(books: int, enough: bool) -> None:
    own = book("fanduel", spread(-110, -110))
    game = event(*each_of(OTHER_BOOKS[:books], spread(-110, -110)), own)

    found = judged(game, replace(bet_on(odds=+110), book="fanduel"))

    assert the_bet(found).leg.chance.books == books
    assert found.enough_books is enough
    assert found.worth_a_stake is enough


@pytest.mark.parametrize(("odds", "worth"), [(+101, False), (+102, True), (+103, True)])
def test_an_edge_of_one_percent_is_worth_a_stake(odds: float, worth: bool) -> None:
    game = event(*each_of(OTHER_BOOKS, spread(-110, -110)))

    found = judged(game, bet_on(odds=odds))

    assert found.worth_a_stake is worth
    assert at_least(worth_at(the_bet(found))) == "+102"


def test_only_the_number_typed_in_counts() -> None:
    game = event(
        *each_of(OTHER_BOOKS, spread(-110, -110, -6.5)),
        book("fanduel", alternate_spreads((-3.0, -160, 140), (-10.5, 150, -175))),
    )

    found = judged(game, bet_on(point=-5.5))

    assert found.bet is None
    assert found.unjudged == Unjudged(Why.NO_LINE, points=(-6.5, -3.0))


def test_the_nearest_numbers_of_a_spread_are_of_the_same_side() -> None:
    game = event(*each_of(OTHER_BOOKS, spread(-110, -110, -6.5)))

    found = judged(game, bet_on(name="Away Team", point=7.5))

    assert found.unjudged == Unjudged(Why.NO_LINE, points=(6.5,))


def test_an_under_too_few_books_price_is_judged_by_the_over() -> None:
    """Three books price the line with both sides, and two more show its over alone."""
    main = points("Star Scorer", 24.5, -110, -110)
    lower = points("Star Scorer", 22.5, -130, +106)
    alone = points("Star Scorer", 24.5, +105, key="player_points_alternate")
    game = event(*each_of(OTHER_BOOKS[:3], main), *each_of(("fanduel", "betmgm"), lower, alone))
    estimate = one_sided_chance(book("fanduel", lower, alone), alone, alone.outcomes[0])

    found = judged(game, passer("Under"))

    assert estimate is not None
    chance = the_bet(found).leg.chance
    assert found.from_over
    assert (chance.books, chance.estimated) == (5, 2)
    assert chance.probability == pytest.approx(1 - (3 * 0.5 + 2 * estimate) / 5)


def test_an_under_enough_books_price_is_judged_by_its_own_prices() -> None:
    main = points("Star Scorer", 24.5, -110, -110)
    alone = points("Star Scorer", 24.5, +105, key="player_points_alternate")
    lower = points("Star Scorer", 22.5, -130, +106)
    game = event(*each_of(OTHER_BOOKS, main), book("fanduel", lower, alone))

    found = judged(game, passer("Under"))

    assert not found.from_over
    assert the_bet(found).leg.chance.books == 4


def test_an_over_is_never_judged_by_the_under() -> None:
    game = event(*each_of(OTHER_BOOKS[:2], points("Star Scorer", 24.5, -110, -110)))

    found = judged(game, passer("Over"))

    assert not found.from_over
    assert the_bet(found).leg.chance.books == 2


def yes(american: float) -> Market:
    return Market(
        "player_anytime_td", UPDATED, (Outcome("Yes", price(american), None, "Star Scorer"),)
    )


def test_a_market_with_one_side_gives_only_what_its_prices_imply() -> None:
    game = event(book("fanduel", yes(+120)), book("betmgm", yes(+100)))
    typed_in = bet_on("player_anytime_td", +130, name="Yes", point=None, player="Star Scorer")

    found = judged(game, typed_in)

    assert found.unjudged is not None
    assert found.unjudged.why is Why.ONE_SIDE
    assert found.unjudged.implied == pytest.approx((1 / 2.2, 0.5))


def test_a_line_too_far_out_to_estimate_gives_only_what_its_prices_imply() -> None:
    main = points("Star Scorer", 24.5, -110, -110)
    far = points("Star Scorer", 39.5, +900, key="player_points_alternate")
    game = event(*each_of(OTHER_BOOKS, main, far))

    over = judged(game, passer(odds=+1000, point=39.5))
    under = judged(game, passer("Under", odds=-900, point=39.5))

    assert over.unjudged is not None
    assert (over.unjudged.why, over.unjudged.implied) == (Why.ONE_SIDE, pytest.approx((0.1,)))
    # The books show its over alone, so they imply nothing of the under itself.
    assert under.unjudged == Unjudged(Why.ONE_SIDE)


NO_DRAW = moneyline(-110, -110)
DRAW = with_draw(-104, -104, 1600)


def on_the_moneyline(odds: float = +110, book_key: str = "fanatics") -> TypedBet:
    return replace(bet_on("h2h", odds, point=None), book=book_key)


@pytest.mark.parametrize(("own", "books"), [(NO_DRAW, 4), (DRAW, 3)])
def test_a_moneyline_is_judged_by_the_books_that_price_the_draw_as_its_own_does(
    own: Market, books: int
) -> None:
    game = event(
        *each_of(OTHER_BOOKS, NO_DRAW),
        *each_of(("circasports", "williamhill_us", "draftkings"), DRAW),
        book("fanduel", own),
    )

    found = judged(game, on_the_moneyline(book_key="fanduel"))

    chance = fair_probabilities([each.price for each in own.outcomes], "power")[0]
    assert the_bet(found).leg.chance.books == books
    assert the_bet(found).leg.probability == pytest.approx(chance)


def test_a_moneyline_at_a_book_not_read_is_judged_when_the_others_agree_on_the_draw() -> None:
    drawn = each_of(("circasports", "williamhill_us"), DRAW)

    without = judged(event(*each_of(OTHER_BOOKS, NO_DRAW)), on_the_moneyline())
    including = judged(event(*drawn), on_the_moneyline())
    unsure = judged(event(*each_of(OTHER_BOOKS, NO_DRAW), *drawn), on_the_moneyline())

    assert the_bet(without).leg.probability == pytest.approx(0.5)
    assert the_bet(including).leg.probability < 0.5
    assert the_bet(including).leg.chance.books == 2
    assert unsure.bet is None
    assert unsure.unjudged == Unjudged(Why.DRAW)


def test_a_moneyline_no_other_book_prices_as_its_own_does_cannot_be_judged() -> None:
    game = event(*each_of(OTHER_BOOKS, DRAW), book("fanduel", NO_DRAW))

    found = judged(game, on_the_moneyline(book_key="fanduel"))

    assert found.unjudged == Unjudged(Why.DRAW)


def test_a_price_with_a_draw_is_not_the_same_bet_paying_more() -> None:
    game = event(
        *each_of(OTHER_BOOKS, NO_DRAW),
        book("fanduel", NO_DRAW),
        book("draftkings", with_draw(+130, -150, 1600)),
        book("betmgm", moneyline(+120, -140)),
    )

    longer = judged(game, on_the_moneyline(book_key="fanduel")).longer

    assert longer is not None
    assert (longer.book, longer.price) == ("betmgm", price(120))


def test_a_market_no_other_book_has_cannot_be_judged() -> None:
    game = event(book("fanatics", spread(-110, -110)), book("fanduel", moneyline(-150, 130)))

    assert judged(game, bet_on()).unjudged == Unjudged(Why.NO_MARKET)


def test_prices_read_after_the_kickoff_cannot_judge_it() -> None:
    """A read that was slow or had to wait, for a check that began before the kickoff."""
    game = event(*market_books(), fetched_at=KICKOFF + timedelta(seconds=30))

    assert judged(game, bet_on()).unjudged == Unjudged(Why.STARTED)


def test_a_game_that_kicked_off_as_it_was_read_cannot_be_judged() -> None:
    game = event(*each_of(OTHER_BOOKS, spread(-110, -110)), kickoff=NOW - timedelta(minutes=1))

    assert judged(game, bet_on()).unjudged == Unjudged(Why.STARTED)


@pytest.mark.parametrize("name", ["star scorer", "Star Scorer Jr.", "Scorer", "STAR"])
def test_a_player_is_found_however_the_name_is_written(name: str) -> None:
    """Two of the books write his suffix, and they are four books of one player."""
    game = event(
        *each_of(OTHER_BOOKS[:2], points("Star Scorer", 24.5, -110, -110)),
        *each_of(OTHER_BOOKS[2:], points("Star Scorer Jr", 24.5, -110, -110)),
    )

    found = judged(game, passer(player=name))

    assert the_bet(found).leg.chance.books == 4
    assert found.typed.player == "Star Scorer"


def test_the_books_own_spelling_is_the_one_logged() -> None:
    game = event(
        *each_of(OTHER_BOOKS, points("Star Scorer", 24.5, -110, -110)),
        book("draftkings", points("Star Scorer Jr.", 24.5, -110, -110)),
    )

    found = judged(game, replace(passer(), book="draftkings"))

    assert the_bet(found).leg.outcome.description == "Star Scorer Jr."


def test_a_name_that_fits_two_players_or_none_says_which_there_are() -> None:
    game = event(
        book("fanduel", points("Star Scorer", 24.5, -110, -110)),
        book("betmgm", points("Second Scorer", 14.5, -110, -110)),
    )
    both = ("Second Scorer", "Star Scorer")

    two = judged(game, passer(player="scorer")).unjudged
    nobody = judged(game, passer(player="Someone Else")).unjudged

    assert two == Unjudged(Why.TWO_PLAYERS, names=both)
    assert nobody == Unjudged(Why.NO_PLAYER, names=both)


def test_a_father_and_a_son_are_told_apart_by_the_whole_name() -> None:
    game = event(
        book(
            "fanduel",
            Market(
                "player_points",
                UPDATED,
                tuple(
                    outcome
                    for name, line in (("Star Scorer", 24.5), ("Star Scorer Jr", 9.5))
                    for outcome in points(name, line, -110, -110).outcomes
                ),
            ),
        )
    )

    assert the_bet(judged(game, passer(player="star scorer"))).leg.outcome.point == 24.5
    # The stop is not all that the son's name can be known by.
    son = judged(game, passer(player="Star Scorer Jr.", point=9.5))
    assert the_bet(son).leg.outcome.description == "Star Scorer Jr"
    assert judged(game, passer(player="Scorer")).unjudged is not None


def test_a_push_makes_the_price_worth_taking_longer() -> None:
    game = event(*each_of(OTHER_BOOKS, spread(-110, -110, -3.0)))
    pushes = KnownPushes({("spreads", 3.0): 0.1})
    bet = bet_on(odds=+104, point=-3.0)

    counted = judge(game, bet, EVERYTHING, NOW, pushes)

    found = the_bet(counted)
    assert found.push_chance == 0.1
    assert found.edge == pytest.approx(0.02 * 0.9)
    assert worth_at(found) == pytest.approx((1 + 0.01 / 0.9) / 0.5)
    # By the game's own spread, as the smart bets ask for it.
    assert pushes.asked == [(NFL, "spreads", -3.0, -3.0)]


@pytest.mark.parametrize("odds", [-104, +100, +104, +117])
@pytest.mark.parametrize("push", [0.0, 0.05, 0.1])
def test_the_price_worth_taking_is_the_shortest_that_gets_a_stake(odds: float, push: float) -> None:
    """Just there, and one shorter is not."""
    game = event(*each_of(OTHER_BOOKS, spread(-112, -104, -3.0)))
    pushes = KnownPushes({("spreads", 3.0): push})
    bet = bet_on(odds=odds, point=-3.0)
    least = float(at_least(worth_at(the_bet(judge(game, bet, EVERYTHING, NOW, pushes)))))

    there = judge(game, replace(bet, odds=least), EVERYTHING, NOW, pushes)
    short = judge(game, replace(bet, odds=least - 1), EVERYTHING, NOW, pushes)

    assert there.worth_a_stake
    assert not short.worth_a_stake


def test_the_age_is_that_of_the_oldest_price_counted() -> None:
    old, older = UPDATED - timedelta(minutes=5), UPDATED - timedelta(hours=1)
    counted = replace(spread(-110, -110), updated=old)
    another_line = replace(spread(-110, -110, -7.5), updated=older)
    game = event(
        *each_of(OTHER_BOOKS, spread(-110, -110)),
        book("fanduel", counted),
        book("betmgm", another_line),
        book("fanatics", replace(spread(-110, -110), updated=older)),
    )

    assert the_bet(judged(game, bet_on())).leg.updated == old


def test_a_books_market_without_the_number_says_nothing_of_the_age() -> None:
    """Main lines read minutes ago count for nothing when the number is in the other lines."""
    old = UPDATED - timedelta(minutes=9)
    main = replace(spread(-110, -110, -6.5), updated=old)
    others = alternate_spreads((-3.5, -110, -110))
    games = [
        event(*each_of(OTHER_BOOKS, main, others)),
        # A book that shows the number in both counts by its main line.
        event(*each_of(OTHER_BOOKS, spread(-110, -110), replace(others, updated=old))),
    ]

    assert [the_bet(judged(game, bet_on())).leg.updated for game in games] == [UPDATED, UPDATED]


def test_an_estimate_is_as_old_as_the_full_line_it_leans_on() -> None:
    old = UPDATED - timedelta(minutes=9)
    main = replace(points("Star Scorer", 24.5, -110, -110), updated=old)
    more = points("Star Scorer", 25.5, +105, key="player_points_alternate")
    game = event(*each_of(OTHER_BOOKS, main, more))

    found = the_bet(judged(game, passer(point=25.5)))

    assert found.leg.chance.estimated == len(OTHER_BOOKS)
    assert found.leg.updated == old


# Where it is logged, and who pays more.


@pytest.mark.parametrize(
    ("own", "market"),
    [
        ((), "spreads"),
        ((spread(-110, -110),), "spreads"),
        ((spread(-110, -110, -7.0),), "alternate_spreads"),
        ((spread(-110, -110, -7.0), alternate_spreads((-3.5, -180, 150))), "alternate_spreads"),
        ((moneyline(-150, 130),), "spreads"),
    ],
)
def test_a_line_is_logged_in_the_market_its_own_book_has_it_in(
    own: tuple[Market, ...], market: str
) -> None:
    game = event(*each_of(OTHER_BOOKS, spread(-110, -110)), book("draftkings", *own))

    found = the_bet(judged(game, replace(bet_on(), book="draftkings")))

    assert found.leg.market == market
    assert smart_play(found).logged_as()["market"] == market


def also_at(market: Market, *odds: float) -> Market:
    """The market with its first side at these prices too, in American odds."""
    first = market.outcomes[0]
    more = (replace(first, price=price(each)) for each in odds)
    return replace(market, outcomes=(*market.outcomes, *more))


SCORER_ALTERNATE = points("Star Scorer", 24.5, +115, key="player_points_alternate")


@pytest.mark.parametrize(
    ("bet", "main", "alternate"),
    [
        (bet_on(), spread(-110, -110), alternate_spreads((-3.5, +115, -140))),
        (
            bet_on("totals", name="Over", point=44.5),
            total(-110, -110),
            alternate_totals((44.5, +115, -140)),
        ),
        (passer(), points("Star Scorer", 24.5, -110, -110), SCORER_ALTERNATE),
    ],
    ids=["spread", "total", "player"],
)
def test_a_line_at_two_prices_in_the_main_market_is_logged_where_it_has_one(
    bet: TypedBet, main: Market, alternate: Market
) -> None:
    def logged_in(*own: Market) -> tuple[str, bool]:
        game = event(*each_of(OTHER_BOOKS, main), book("fanduel", *own))
        found = judged(game, replace(bet, book="fanduel"))
        market = the_bet(found).leg.market
        assert smart_play(the_bet(found)).logged_as()["market"] == market
        return market, found.two_prices

    unclear, unclear_alternate = also_at(main, +150), also_at(alternate, +150)

    assert logged_in(unclear, alternate) == (alternate.key, False)
    assert logged_in(alternate, unclear) == (alternate.key, False)
    # Anywhere else it stays in the main market.
    assert logged_in(main, alternate) == (main.key, False)
    assert logged_in(alternate, main) == (main.key, False)
    assert logged_in(main, unclear_alternate) == (main.key, False)
    assert logged_in(also_at(main, -110), alternate) == (main.key, False)
    # No market of its book has it at one price, or none that was read.
    assert logged_in(unclear, unclear_alternate) == (main.key, True)
    assert logged_in(unclear) == (main.key, True)
    assert logged_in(unclear_alternate) == (alternate.key, True)


def test_a_line_whose_other_side_alone_is_at_two_prices_is_logged_as_the_main_one() -> None:
    main = spread(-110, -110)
    away = replace(main.outcomes[1], price=price(+150))
    own = replace(main, outcomes=(*main.outcomes, away))
    game = event(
        *each_of(OTHER_BOOKS, main),
        book("fanduel", own, alternate_spreads((-3.5, +115, -140))),
    )

    found = judged(game, replace(bet_on(), book="fanduel"))

    assert (the_bet(found).leg.market, found.two_prices) == ("spreads", False)


def test_another_of_the_owners_books_that_pays_more_is_named() -> None:
    game = event(
        *each_of(OTHER_BOOKS, spread(-110, -110)),
        book("fanduel", spread(+101, -125)),
        book("draftkings", alternate_spreads((-3.5, +104, -130))),
        book("betmgm", spread(-118, -104)),
        # Not one of the owner's three, so it is never named as a place to bet.
        book("betrivers", spread(+120, -145)),
    )

    longer = judged(game, bet_on(odds=-105)).longer

    assert longer is not None
    assert (longer.book, longer.market, longer.price) == (
        "draftkings",
        "alternate_spreads",
        price(104),
    )
    assert judged(game, bet_on(odds=+104)).longer is None
    assert judged(game, bet_on(odds=-105), NOTHING).longer is None


def test_the_same_odds_in_rounded_decimals_do_not_pay_more() -> None:
    """The provider gives -105 as 1.95 or 1.96, and the app's -105 pays 1.952."""
    rounded = Market(
        "spreads", UPDATED, (Outcome("Home Team", 1.9525, -3.5), Outcome("Away Team", 1.87, 3.5))
    )
    game = event(*each_of(OTHER_BOOKS, spread(-110, -110)), book("fanduel", rounded))

    assert judged(game, bet_on(odds=-105)).longer is None


def test_a_side_at_two_prices_is_neither_a_better_price_nor_an_implied_chance() -> None:
    shown = spread(+104, -130)
    twice = replace(shown, outcomes=(*shown.outcomes, replace(shown.outcomes[0], price=price(150))))
    others = each_of(OTHER_BOOKS, spread(-110, -110))
    unclear = event(*others, book("fanduel", twice))
    in_two_markets = event(*others, book("fanduel", twice, alternate_spreads((-3.5, +102, -125))))

    assert judged(unclear, bet_on(odds=-105)).longer is None
    longer = judged(in_two_markets, bet_on(odds=-105)).longer
    assert longer is not None
    assert (longer.market, longer.price) == ("alternate_spreads", price(102))

    alone = event(book("fanduel", twice), book("betmgm", alternate_spreads((-3.5, -120, None))))
    why = judged(alone, bet_on(odds=-105)).unjudged
    assert why is not None
    assert (why.why, why.names) == (Why.TWICE, ("Fanduel",))
    assert why.implied == pytest.approx((1 / price(-120),))


MAIN = points("Star Scorer", 24.5, -110, -110)
OVER_ALONE = points("Star Scorer", 24.5, -110)
NEAR = points("Star Scorer", 23.5, -130, +105)
FAR = points("Star Scorer", 15.5, -900, +600)


@pytest.mark.parametrize("name", ["Over", "Under"])
@pytest.mark.parametrize(
    ("shown", "why"),
    [
        # The line with its over alone, which an under is judged by too.
        ([OVER_ALONE], Why.ONE_SIDE),
        ([OVER_ALONE, FAR], Why.ONE_SIDE),
        # A side there twice, where the book would count with that side there once.
        ([at_two(MAIN, "Over", 150)], Why.TWICE),
        ([at_two(MAIN, "Under", 150)], Why.TWICE),
        ([at_two(MAIN, "Over", -110)], Why.TWICE),
        ([at_two(OVER_ALONE, "Over", 150), NEAR], Why.TWICE),
        # One of the two prices is near enough to the full line, whichever comes first.
        ([at_two(OVER_ALONE, "Over", 900), NEAR], Why.TWICE),
        ([at_two(points("Star Scorer", 24.5, 900), "Over", -110), NEAR], Why.TWICE),
        # And where it would not count then either.
        ([at_two(OVER_ALONE, "Over", 150)], Why.ONE_SIDE),
        ([at_two(OVER_ALONE, "Over", -110)], Why.ONE_SIDE),
        ([at_two(OVER_ALONE, "Over", 150), FAR], Why.ONE_SIDE),
        ([OVER_ALONE, at_two(NEAR, "Over", 150)], Why.ONE_SIDE),
        # Another player's side is there twice at the number.
        ([OVER_ALONE, at_two(points("Sam Sample", 24.5, -110, -110), "Over", 150)], Why.ONE_SIDE),
    ],
)
def test_a_side_there_twice_is_the_reason_only_where_the_book_would_count_without_it(
    name: str, shown: list[Market], why: Why
) -> None:
    game = event(book("betmgm", OVER_ALONE), book("fanduel", *shown))

    found = judged(game, passer(name))

    assert found.unjudged is not None
    assert found.unjudged.why is why
    assert found.unjudged.names == (("Fanduel",) if why is Why.TWICE else ())


def test_an_over_is_not_said_to_want_for_an_under_there_twice() -> None:
    """An over is never judged by the under, so the under there once would not help it."""
    under = replace(MAIN, outcomes=MAIN.outcomes[1:])
    game = event(book("fanduel", at_two(under, "Under", 150), NEAR))

    over = judged(game, passer("Over")).unjudged

    assert over is not None
    assert over.why is Why.ONE_SIDE


def test_a_team_there_twice_is_the_reason_only_on_a_line_that_treats_a_draw_alike() -> None:
    other_bet = each_of(OTHER_BOOKS, DRAW)
    own = book("fanduel", NO_DRAW)
    alike = event(*other_bet, own, book("betmgm", at_two(NO_DRAW, "Away Team", 150)))
    drawn = book("betmgm", at_two(DRAW, "Away Team", 150))
    typed_in = on_the_moneyline(book_key="fanduel")

    found = judged(alike, typed_in).unjudged
    assert found is not None
    assert (found.why, found.names) == (Why.TWICE, ("Betmgm",))
    for not_alike in (event(*other_bet, own, drawn), event(own, drawn)):
        assert judged(not_alike, typed_in).unjudged == Unjudged(Why.DRAW)


# When the lines at other numbers are read too.


def test_other_lines_are_read_for_a_spread_unless_every_other_book_has_the_number() -> None:
    same = each_of(OTHER_BOOKS, spread(-110, -110))
    split = [*same, book("fanduel", spread(-105, -115, -4.0))]
    own = [*same, book("fanatics", spread(-105, -115, -4.0))]

    assert not needs_more_lines(event(*same), bet_on())
    assert needs_more_lines(event(*split), bet_on())
    assert not needs_more_lines(event(*own), bet_on())


def test_other_lines_are_read_for_a_total_as_for_a_spread() -> None:
    books = [*each_of(OTHER_BOOKS, total(-110, -110)), book("fanduel", total(-110, -110, 45.0))]
    over = bet_on("totals", name="Over", point=44.5)

    assert needs_more_lines(event(*books), over)
    assert not needs_more_lines(event(*books[:-1]), over)


@pytest.mark.parametrize(("books", "more"), [(3, True), (4, False)])
def test_other_lines_are_read_for_a_player_when_too_few_books_have_the_number(
    books: int, more: bool
) -> None:
    game = event(
        *each_of(OTHER_BOOKS[:books], points("Star Scorer", 24.5, -110, -110)),
        book("fanduel", points("Star Scorer", 25.5, -110, -110)),
        book("fanatics", points("Star Scorer", 24.5, -110, -110)),
    )

    assert needs_more_lines(game, passer()) is more
    assert needs_more_lines(game, passer("Under")) is more


def test_other_lines_are_not_read_where_they_would_not_help() -> None:
    props = event(*each_of(OTHER_BOOKS[:2], points("Star Scorer", 24.5, -110, -110)))

    assert not needs_more_lines(event(*market_books()), bet_on("h2h", point=None))
    assert not needs_more_lines(event(book("fanatics", spread(-110, -110))), bet_on())
    assert not needs_more_lines(props, passer(player="Someone Else"))
    assert not needs_more_lines(event(), passer())


def test_an_alternate_total_counts_with_the_main_ones() -> None:
    game = event(
        *each_of(OTHER_BOOKS[:3], total(-110, -110, 45.0)),
        *each_of(("fanduel",), total(-110, -110, 44.5), alternate_totals((45.0, +102, -124))),
    )
    over = bet_on("totals", name="Over", point=45.0)
    everyone = family_chances([game], ["totals"])

    found = the_bet(judged(game, over))

    assert found.leg.chance.books == 4
    assert found.leg.chance in everyone.values()


def test_another_players_price_at_the_number_is_not_the_same_bet() -> None:
    game = event(
        *each_of(OTHER_BOOKS, points("Star Scorer", 24.5, -110, -110)),
        book("fanduel", points("Second Scorer", 24.5, +150, -190)),
    )

    assert judged(game, passer()).longer is None
