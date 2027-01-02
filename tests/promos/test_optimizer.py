import math
from dataclasses import replace
from datetime import timedelta
from itertools import combinations, product
from typing import Any

import pytest

from sportstools.odds.consensus import FairChance, fair_chances, selection
from sportstools.odds.maths import fair_probabilities
from sportstools.odds.models import OWNER_BOOKS, Event, Market, Outcome
from sportstools.odds.pa_markets import PaMarkets
from sportstools.odds.the_odds_api import NBA, NCAAB, NCAAF, NFL, NHL
from sportstools.promos import early_win, optimizer, same_game, valuation
from sportstools.promos.legs import Leg
from sportstools.promos.models import AnyPromotion
from sportstools.promos.optimizer import (
    PARLAY_POOL,
    Recommendation,
    loggable,
    position,
    recommend,
)
from tests.promos.builders import (
    KICKOFF,
    NOW,
    UPDATED,
    at_two,
    book,
    event,
    moneyline,
    points,
    price,
    promotion,
    spread,
    total,
    with_draw,
)


def slate() -> list[Event]:
    """Three games. FanDuel and DraftKings price them all, and a third book the first."""
    return [
        event(
            book("fanduel", moneyline(-250, 205), spread(-110, -110), total(-105, -115)),
            book("draftkings", moneyline(-245, 200), spread(-112, -108), total(-110, -110)),
            book("pinnacle", moneyline(-240, 215)),
        ),
        event(
            book("fanduel", moneyline(130, -155)),
            book("draftkings", moneyline(135, -160)),
            event_id="game-2",
            kickoff=KICKOFF + timedelta(hours=3),
        ),
        event(
            book("fanduel", moneyline(-400, 310)),
            book("draftkings", moneyline(-380, 300)),
            event_id="game-3",
        ),
    ]


def one(entry: AnyPromotion, games: list[Event] | None = None) -> Recommendation:
    (recommendation,) = recommend([entry], {NFL: slate() if games is None else games}, NOW)
    return recommendation


def only_leg(recommendation: Recommendation) -> Leg:
    assert recommendation.unhedged is not None
    (leg,) = recommendation.unhedged.legs
    return leg


def fair(prices: list[tuple[float, float]], side: int) -> float:
    """The consensus chance of one side, from each book's two American prices."""
    chances = [
        fair_probabilities([price(first), price(second)], "power")[side] for first, second in prices
    ]
    return sum(chances) / len(chances)


def test_a_bonus_bet_goes_on_the_longest_price() -> None:
    recommendation = one(promotion("bonus_bet", amount=25))

    leg = only_leg(recommendation)
    assert (leg.event.event_id, leg.market, leg.outcome.name) == ("game-3", "h2h", "Away Team")
    assert leg.book == "fanduel"
    assert leg.price == price(310)
    assert leg.updated == UPDATED
    assert leg.chance.books == 2
    assert leg.probability == pytest.approx(fair([(-400, 310), (-380, 300)], 1))
    assert leg.fair_return == pytest.approx(leg.probability * leg.price)
    unhedged = recommendation.unhedged
    assert unhedged is not None
    assert unhedged.stake == 25.0
    assert unhedged.expected_value == pytest.approx(25.0 * 3.1 * leg.probability)
    assert unhedged.hedge is None
    assert unhedged.hedge_leg is None
    assert recommendation.worth_using


def test_a_bonus_bet_is_hedged_at_the_other_book() -> None:
    hedged = one(promotion("bonus_bet", amount=25)).hedged

    assert hedged is not None
    assert hedged.hedge is not None
    assert hedged.hedge_leg is not None
    (leg,) = hedged.legs
    assert (leg.event.event_id, leg.outcome.name) == ("game-3", "Away Team")
    assert hedged.stake == 25.0
    # The other side of the same game, at the book the promotion is not at.
    assert hedged.hedge_leg.book == "draftkings"
    assert hedged.hedge_leg.outcome.name == "Home Team"
    assert hedged.hedge_leg.price == price(-380)
    assert hedged.hedge_leg.probability == pytest.approx(1.0 - leg.probability)
    assert hedged.hedge == valuation.bonus_bet(25.0, price(310)).hedge(price(-380))
    assert hedged.hedge.stake == 61.35
    assert hedged.hedge.guaranteed == pytest.approx(16.14, abs=0.005)
    assert hedged.expected_value == pytest.approx(hedged.hedge.guaranteed, abs=0.01)


def test_a_promotion_at_draftkings_is_hedged_at_fanduel() -> None:
    hedged = one(promotion("bonus_bet", amount=25, book="draftkings")).hedged

    assert hedged is not None
    assert hedged.hedge_leg is not None
    assert hedged.legs[0].book == "draftkings"
    assert hedged.legs[0].price == price(300)
    assert hedged.hedge_leg.book == "fanduel"
    assert hedged.hedge_leg.price == price(-400)


def three_books() -> Event:
    """One game at each of the owner's books, with BetMGM's price the longest on both sides."""
    return event(
        book("fanduel", moneyline(-400, 310)),
        book("draftkings", moneyline(-380, 300)),
        book("betmgm", moneyline(-360, 320)),
    )


@pytest.mark.parametrize(
    ("kind", "settings"),
    [
        ("bonus_bet", {"amount": 25}),
        ("profit_boost", {"boost": 50, "max_stake": 25}),
        ("no_sweat", {"max_stake": 25}),
        ("early_win", {"margin": 10, "max_stake": 25}),
    ],
)
def test_a_promotion_at_betmgm_has_a_play_and_no_hedge(kind: str, settings: dict[str, Any]) -> None:
    entry = promotion(kind, book="betmgm", **settings)
    games = [replace(three_books(), sport=NBA)]

    (found,) = recommend([entry], {NBA: games, NFL: [three_books()]}, NOW)

    assert only_leg(found).book == "betmgm"
    assert found.hedged is None
    # The list has every market at every book, so it is not the list that leaves none.
    (listed_too,) = recommend(
        [entry],
        {NBA: games, NFL: [three_books()]},
        NOW,
        offered=listed(*((key, sport, "h2h") for key in OWNER_BOOKS for sport in (NBA, NFL))),
    )
    assert (listed_too.hedged, listed_too.no_hedge) == (None, None)


def test_no_hedge_is_sent_to_betmgm() -> None:
    # Its price for the other side is the longest, and the hedge goes to the other two's.
    for at, to in (("fanduel", "draftkings"), ("draftkings", "fanduel")):
        hedged = one(promotion("bonus_bet", amount=25, book=at), [three_books()]).hedged
        assert hedged is not None
        assert hedged.hedge_leg is not None
        assert hedged.hedge_leg.book == to

    # With no price at the other of the two, there is none.
    alone = event(book("fanduel", moneyline(-400, 310)), book("betmgm", moneyline(-360, 300)))
    assert one(promotion("bonus_bet", amount=25), [alone]).hedged is None


LONG_SHOT = {"kind": "bonus_bet", "amount": 25, "name": "Bonus bet"}
FAVOURITE = {
    "kind": "bet_and_get",
    "stake": 10,
    "bonus": 50,
    "requires_win": True,
    "name": "Bet and get",
}


def both_sides(book_key: str, *settings: dict[str, Any], games: list[Event]) -> list[list[str]]:
    """What each promotion's play is told of another's on the other side of its game."""
    entries = [promotion(**each, book=book_key) for each in settings]
    found = recommend(entries, {NFL: games}, NOW)
    assert all(each.unhedged for each in found)
    return [[line for line in each.remarks if "on the other side" in line] for each in found]


def test_two_betmgm_plays_on_both_sides_of_a_game_say_not_to_place_both() -> None:
    said = both_sides("betmgm", LONG_SHOT, FAVOURITE, games=[three_books()])

    assert said == [
        [
            (
                f"The play for {other} is on the other side of Away Team at Home Team, and at "
                "BetMGM too. BetMGM's terms count betting on both sides of an event with bonus "
                "funds as abuse, so do not place both."
            )
        ]
        for other in ("Bet and get", "Bonus bet")
    ]


def test_plays_that_are_not_both_sides_at_betmgm_say_nothing_of_each_other() -> None:
    # Two on the same side, two on different games, and the same two plays where hedges go.
    same = both_sides("betmgm", LONG_SHOT, LONG_SHOT | {"name": "Another"}, games=[three_books()])
    apart = both_sides(
        "betmgm",
        LONG_SHOT,
        FAVOURITE | {"games": ["Hosts"]},
        games=[three_books(), replace(three_books(), event_id="game-2", home_team="Hosts")],
    )
    elsewhere = both_sides("fanduel", LONG_SHOT, FAVOURITE, games=[three_books()])

    assert same == [[], []]
    assert elsewhere == [[], []]
    assert apart == [[], []]


@pytest.mark.parametrize(
    ("one_bet", "other_bet", "opposed"),
    [
        (("h2h", "Home Team", None, None), ("h2h", "Away Team", None, None), True),
        (("h2h", "Home Team", None, None), ("spreads", "Away Team", 3.5, None), True),
        (("spreads", "Home Team", -3.5, None), ("alternate_spreads", "Away Team", 7.5, None), True),
        (("h2h", "Home Team", None, None), ("spreads", "Home Team", -3.5, None), False),
        (("totals", "Over", 44.5, None), ("alternate_totals", "Under", 50.5, None), True),
        (("h2h", "Home Team", None, None), ("totals", "Under", 44.5, None), False),
        (
            ("player_points", "Over", 9.5, "A"),
            ("player_points_alternate", "Under", 12.5, "A"),
            True,
        ),
        (("player_points", "Over", 9.5, "A"), ("player_points", "Under", 9.5, "B"), False),
        (("player_points", "Over", 9.5, "A"), ("player_assists", "Under", 9.5, "A"), False),
        # A title's field has many outcomes, so two of them are not its two sides.
        (("outrights", "Alpha", None, None), ("outrights", "Bravo", None, None), False),
    ],
)
def test_which_bets_on_a_game_are_its_two_sides(
    one_bet: tuple[str, str, float | None, str | None],
    other_bet: tuple[str, str, float | None, str | None],
    opposed: bool,
) -> None:
    first, second = (
        Leg(event(), "betmgm", key, Outcome(name, 1.9, point, player), UPDATED, FairChance(0.5, 4))
        for key, name, point, player in (one_bet, other_bet)
    )

    assert optimizer._against(first, second) is opposed
    assert optimizer._against(second, first) is opposed


def test_odds_limits_are_kept() -> None:
    capped = only_leg(one(promotion("bonus_bet", amount=25, max_odds=250)))
    floored = only_leg(one(promotion("deposit_match", amount=50, wagering=500, min_odds=250)))

    assert (capped.event.event_id, capped.outcome.name) == ("game-1", "Away Team")
    assert capped.price == price(205)
    assert (floored.event.event_id, floored.outcome.name) == ("game-3", "Away Team")


def test_markets_are_kept() -> None:
    leg = only_leg(one(promotion("bonus_bet", amount=25, markets=["spreads", "totals"])))

    # Only the first game has spreads and totals, and the over is its longest price there.
    assert (leg.event.event_id, leg.market) == ("game-1", "totals")
    assert (leg.outcome.name, leg.outcome.point) == ("Over", 44.5)


def test_only_games_inside_the_kickoff_window_count() -> None:
    # The second game kicks off three hours after the others.
    early = promotion("bonus_bet", amount=25, kickoff_to=KICKOFF + timedelta(hours=1))
    late = promotion("bonus_bet", amount=25, kickoff_from=KICKOFF + timedelta(hours=1))
    never = promotion("bonus_bet", amount=25, kickoff_to=KICKOFF - timedelta(days=1))

    assert only_leg(one(early)).event.event_id == "game-3"
    assert only_leg(one(late)).event.event_id == "game-2"
    assert one(never).unhedged is None


def test_a_parlay_takes_no_leg_from_a_game_outside_the_window() -> None:
    boost = promotion("parlay_boost", boost=30, legs=2, max_stake=10)
    windowed = promotion(
        "parlay_boost", boost=30, legs=2, max_stake=10, kickoff_to=KICKOFF + timedelta(hours=1)
    )

    anywhere = one(boost).unhedged
    inside = one(windowed).unhedged
    assert anywhere is not None
    assert inside is not None
    assert {leg.event.event_id for leg in inside.legs} == {"game-1", "game-3"}
    # With only one game left in the window there is no parlay of two to make.
    alone = promotion(
        "parlay_boost", boost=30, legs=2, max_stake=10, kickoff_from=KICKOFF + timedelta(hours=1)
    )
    assert one(alone).unhedged is None


def test_a_promotion_for_two_sports_takes_its_legs_from_both() -> None:
    fights = [
        event(
            book("fanduel", moneyline(-150, 125)),
            book("draftkings", moneyline(-145, 120)),
            event_id="fight-1",
            sport="mma_mixed_martial_arts",
        )
    ]
    bouts = [
        event(
            book("fanduel", moneyline(-120, 100)),
            book("draftkings", moneyline(-118, 102)),
            event_id="bout-1",
            sport="boxing_boxing",
        )
    ]
    both = promotion(
        "parlay_boost",
        boost=30,
        legs=2,
        max_stake=10,
        sport=["mma_mixed_martial_arts", "boxing_boxing"],
    )
    events = {"mma_mixed_martial_arts": fights, "boxing_boxing": bouts, NFL: slate()}

    (recommendation,) = recommend([both], events, NOW)

    assert recommendation.unhedged is not None
    assert {leg.event.event_id for leg in recommendation.unhedged.legs} == {"fight-1", "bout-1"}


def test_games_are_kept() -> None:
    games = slate()
    games[1] = event(
        book("fanduel", moneyline(130, -155)),
        book("draftkings", moneyline(135, -160)),
        event_id="game-2",
        home_team="Other Side",
        away_team=None,
    )

    leg = only_leg(one(promotion("bonus_bet", amount=25, games=["other"]), games))

    assert leg.event.event_id == "game-2"
    assert leg.outcome.name == "Home Team"


NOBODY = "No listed game has a team called Nobody. Check the name and the sport."
HOME_LATER = "No listed game with a team called Home is still to kick off in the days it is for."
# Days that are not over yet, with none of the games in them.
TOO_EARLY = {"kickoff_to": KICKOFF - timedelta(days=1)}


@pytest.mark.parametrize(
    ("kind", "settings"),
    [
        ("bonus_bet", {"amount": 25}),
        ("no_sweat", {"max_stake": 25}),
        ("deposit_match", {"amount": 50, "playthrough": 5}),
        ("bet_and_get", {"stake": 5, "bonus": 50}),
        ("profit_boost", {"boost": 50, "max_stake": 25}),
        ("profit_boost", {"boost": 50, "max_stake": 25, "parlays": True}),
        ("parlay_boost", {"boost": 50, "legs": 2, "max_stake": 25}),
        ("parlay_boost", {"boost": 50, "legs": 2, "max_stake": 25, "parlay_type": "same_game"}),
        ("parlay_boost", {"boost": 50, "legs": 2, "max_stake": 25, "sport": [NFL, NHL]}),
        ("parlay_insurance", {"legs": 4, "max_stake": 25}),
        ("early_win", {"margin": 17, "max_stake": 25, "sport": NBA}),
    ],
)
def test_a_team_in_no_listed_game_is_named_whatever_the_kind(
    kind: str, settings: dict[str, Any]
) -> None:
    events = {NFL: slate(), NHL: slate(), NBA: slate()}

    (found,) = recommend([promotion(kind, **settings, games=["Nobody"])], events, NOW)

    # It is not told that no market fits its limits, as it is when the odds keep every bet out.
    assert found.remarks == (NOBODY,)
    assert (found.unhedged, found.hedged, found.same_game) == (None, None, ())


@pytest.mark.parametrize(
    ("settings", "later", "remarks"),
    [
        pytest.param(
            {"games": ["Nobody", "Nowhere"]},
            timedelta(0),
            ("No listed game has a team called Nobody or Nowhere. Check the names and the sport.",),
            id="two teams not listed",
        ),
        pytest.param(
            {"games": ["Nobody"], "kickoff_from": NOW},
            timedelta(0),
            (NOBODY,),
            id="a team not listed, and days with other teams' games",
        ),
        pytest.param(
            {"games": ["Home"]} | TOO_EARLY,
            timedelta(0),
            (HOME_LATER,),
            id="a team with no game in the days",
        ),
        pytest.param(
            {"games": ["Home"]},
            timedelta(days=4),
            ("No listed game with a team called Home is still to kick off.",),
            id="a team whose games have begun",
        ),
        pytest.param(
            {"games": ["Nobody", "Home"]} | TOO_EARLY,
            timedelta(0),
            (NOBODY, HOME_LATER),
            id="one of each",
        ),
        pytest.param(
            {"kickoff_from": KICKOFF + timedelta(days=1)},
            timedelta(0),
            ("No listed game is still to kick off in the days it is for.",),
            id="days with no game",
        ),
        # What the report says "No current market fits this promotion's limits." for.
        pytest.param({"games": ["Home"], "min_odds": 5000}, timedelta(0), (), id="the odds"),
        pytest.param({}, timedelta(days=4), (), id="neither a team nor a day"),
    ],
)
def test_a_promotion_with_no_game_says_whether_the_team_or_the_days_are_why(
    settings: dict[str, Any], later: timedelta, remarks: tuple[str, ...]
) -> None:
    entry = promotion("bonus_bet", amount=25, **settings)

    (found,) = recommend([entry], {NFL: slate()}, NOW + later)

    assert found.unhedged is None
    assert found.remarks == remarks


def test_a_promotion_that_names_no_team_and_no_days_keeps_its_own_words() -> None:
    boost = {"boost": 50, "legs": 2, "max_stake": 25, "parlay_type": "same_game"}

    # Every game has begun.
    (found,) = recommend(
        [promotion("parlay_boost", **boost)], {NFL: slate()}, NOW + timedelta(days=4)
    )

    assert found.remarks == (optimizer.NO_SAME_GAME,)


def test_a_team_in_no_listed_game_is_named_beside_the_play_on_another() -> None:
    bonus, both = (
        one(promotion("bonus_bet", amount=25, games=games))
        for games in (["Home"], ["Nobody", "Home"])
    )

    assert both.unhedged == bonus.unhedged
    assert both.unhedged is not None
    assert (*bonus.remarks, NOBODY) == both.remarks
    # With no play, the odds are still the reason.
    unfit = one(promotion("bonus_bet", amount=25, games=["Nobody", "Home"], min_odds=5000))
    assert unfit.remarks == (optimizer.NO_FIT, NOBODY)


def test_a_boosted_price_names_a_team_in_no_listed_game_beside_its_bet() -> None:
    game = event(book("draftkings", points("Star Scorer", 29.5, -120, -106)))

    alone = one(boosted(), [game])
    both = one(boosted(games=["Home", "Nobody"]), [game])

    assert alone.unhedged is not None
    assert both.unhedged == alone.unhedged
    assert both.remarks == (*alone.remarks, NOBODY)


@pytest.mark.parametrize(
    "events",
    [
        pytest.param({NFL: slate()}, id="a sport that was not read"),
        pytest.param({NFL: [], NBA: []}, id="no game listed at all"),
    ],
)
def test_no_team_is_called_unknown_unless_its_games_were_listed(
    events: dict[str, list[Event]],
) -> None:
    entry = promotion("early_win", margin=17, max_stake=25, sport=[NFL, NBA], games=["Nobody"])

    (found,) = recommend([entry], events, NOW)

    assert not any("listed game" in remark for remark in found.remarks)


def test_a_listed_game_still_to_come_is_not_denied_for_want_of_a_price() -> None:
    entry = promotion("bonus_bet", amount=25, games=["Home"])

    # The game is on the free list of games alone: the read of every game at once did not have it.
    (found,) = recommend([entry], {NFL: []}, NOW, listed={NFL: slate()})

    assert found.remarks == ()


def test_a_market_off_the_list_is_the_reason_before_the_team() -> None:
    entry = promotion("bonus_bet", amount=25, games=["Nobody"])

    found = checked(entry, listed(("draftkings", NFL, "h2h")))

    (remark,) = found.remarks
    assert remark.startswith("None of its markets is on your Pennsylvania markets list")


def test_a_game_that_has_kicked_off_is_left_out() -> None:
    games = slate()
    games[2] = event(
        book("fanduel", moneyline(-400, 310)),
        book("draftkings", moneyline(-380, 300)),
        event_id="game-3",
        kickoff=NOW - timedelta(minutes=5),
    )

    leg = only_leg(one(promotion("bonus_bet", amount=25), games))

    assert (leg.event.event_id, leg.outcome.name) == ("game-1", "Away Team")


def test_an_expired_promotion_gets_no_recommendation() -> None:
    lapsed = promotion("bonus_bet", amount=25, expires=NOW - timedelta(hours=1))
    current = promotion("bonus_bet", amount=10, expires=NOW + timedelta(hours=1))

    recommendations = recommend([lapsed, current], {NFL: slate()}, NOW)

    assert [recommendation.promotion for recommendation in recommendations] == [current]


def test_nothing_fits() -> None:
    no_prices = one(promotion("bonus_bet", amount=25), [])
    no_sport = recommend([promotion("bonus_bet", amount=25, sport="icehockey_nhl")], {}, NOW)
    too_long = one(promotion("bonus_bet", amount=25, min_odds=5000))
    not_at_book = one(promotion("bonus_bet", amount=25), [event(book("draftkings"))])

    for recommendation in (no_prices, *no_sport, too_long, not_at_book):
        assert recommendation.unhedged is None
        assert recommendation.hedged is None
        assert not recommendation.worth_using


def test_a_price_with_no_fair_chance_is_never_recommended() -> None:
    # Only one side is shown, so the book's margin can't be taken out of it.
    one_sided = Market("h2h", UPDATED, (Outcome("Home Team", price(900)),))

    recommendation = one(promotion("bonus_bet", amount=25), [event(book("fanduel", one_sided))])

    assert recommendation.unhedged is None


def test_no_hedge_when_the_other_book_has_no_matching_line() -> None:
    games = [
        event(
            book("fanduel", moneyline(-250, 205), spread(-110, -110, -3.5)),
            # DraftKings has no moneyline, and its spread is on another line.
            book("draftkings", spread(-110, -110, -4.0)),
        )
    ]

    recommendation = one(promotion("bonus_bet", amount=25), games)

    assert recommendation.unhedged is not None
    assert recommendation.hedged is None


def test_no_hedge_when_the_other_book_is_missing_or_the_line_has_three_sides() -> None:
    alone = one(promotion("bonus_bet", amount=25), [event(book("fanduel", moneyline(-250, 205)))])

    def three_way(home: float, away: float, draw: float) -> Market:
        return Market(
            "h2h",
            UPDATED,
            (Outcome("Home Team", home), Outcome("Away Team", away), Outcome("Draw", draw)),
        )

    drawn = one(
        promotion("bonus_bet", amount=25),
        [
            event(
                book("fanduel", three_way(2.1, 3.6, 3.3)),
                book("draftkings", three_way(2.0, 3.8, 3.4)),
            )
        ],
    )

    assert alone.unhedged is not None
    assert alone.hedged is None
    assert only_leg(drawn).outcome.name == "Away Team"
    assert drawn.hedged is None


# One fight, priced with a draw at one book and without one at the other.
NO_DRAW = moneyline(-180, 150)
DRAW = with_draw(-170, 160, 1600)


@pytest.mark.parametrize(
    ("at_fanduel", "at_draftkings"), [(NO_DRAW, DRAW), (DRAW, NO_DRAW), (DRAW, DRAW)]
)
@pytest.mark.parametrize(
    ("kind", "settings"),
    [
        ("bonus_bet", {"amount": 100}),
        ("profit_boost", {"boost": 50, "max_stake": 25}),
        ("no_sweat", {"max_stake": 25}),
        ("deposit_match", {"amount": 100, "playthrough": 5}),
        ("bet_and_get", {"stake": 10, "bonus": 50}),
        ("early_win", {"margin": 10, "max_stake": 25}),
    ],
)
def test_no_hedge_when_either_book_prices_the_draw(
    kind: str, settings: dict[str, Any], at_fanduel: Market, at_draftkings: Market
) -> None:
    fight = event(book("fanduel", at_fanduel), book("draftkings", at_draftkings), sport=NBA)

    for at in ("fanduel", "draftkings"):
        entry = promotion(kind, book=at, sport=NBA, **settings)
        (found,) = recommend([entry], {NBA: [fight]}, NOW)

        # The bet itself is still a play. On a draw its hedge would lose or come back.
        assert only_leg(found).book == at
        assert (found.hedged, found.no_hedge) == (None, optimizer.DRAW_NO_HEDGE)


def test_a_draw_is_the_reason_given_before_the_list_and_never_at_betmgm() -> None:
    fight = event(*(book(key, DRAW) for key in OWNER_BOOKS))
    # DraftKings has no moneylines on the list. With them on it there would be no hedge either.
    offered = listed(("fanduel", NFL, "h2h"), ("betmgm", NFL, "h2h"))

    for at, why in (("fanduel", optimizer.DRAW_NO_HEDGE), ("betmgm", None)):
        entry = promotion("bonus_bet", book=at, amount=100, markets=["h2h"])
        (found,) = recommend([entry], {NFL: [fight]}, NOW, offered=offered)
        assert only_leg(found).book == at
        assert (found.hedged, found.no_hedge) == (None, why)


def test_a_draw_is_no_reason_for_a_play_it_has_nothing_to_do_with() -> None:
    boost = promotion("profit_boost", boost=50, max_stake=25, max_odds=130)
    # The draw is priced at both books, and the play is a total they have at other numbers.
    match = event(
        book("fanduel", with_draw(150, 180, 240), total(115, -145, 2.5)),
        book("draftkings", with_draw(145, 185, 240), total(-110, -110, 3.0)),
    )
    # The play is a spread in one game, and the draw is on another.
    game = event(
        book("fanduel", spread(110, -130)), book("draftkings", spread(105, -125)), event_id="game-2"
    )
    fight = event(book("fanduel", DRAW), book("draftkings", DRAW))
    offered = listed(
        ("fanduel", NFL, "spreads"), ("fanduel", NFL, "h2h"), ("draftkings", NFL, "h2h")
    )

    on_a_total = one(boost, [match])
    (on_a_spread,) = recommend([boost], {NFL: [game, fight]}, NOW, offered=offered)

    assert only_leg(on_a_total).market == "totals"
    # The report then says that the other book does not price the other side.
    assert (on_a_total.hedged, on_a_total.no_hedge) == (None, None)
    assert only_leg(on_a_spread).market == "spreads"
    assert on_a_spread.hedged is None
    assert on_a_spread.no_hedge is not None
    assert "Pennsylvania markets list" in on_a_spread.no_hedge


def test_a_draw_s_reason_gives_way_to_a_hedge_on_another_bet() -> None:
    drawn = event(book("fanduel", NO_DRAW), book("draftkings", DRAW))
    other = event(
        book("fanduel", moneyline(-150, 125)),
        book("draftkings", moneyline(-145, 120)),
        event_id="game-2",
    )

    found = one(promotion("bonus_bet", amount=100), [drawn, other])

    assert only_leg(found).event is drawn
    assert found.hedged is not None
    assert found.hedged.legs[0].event.event_id == "game-2"
    assert found.no_hedge is None


@pytest.mark.parametrize(
    ("both", "one_side"),
    [
        (spread(-110, -110), replace(spread(-110, -110), outcomes=spread(-110, -110).outcomes[:1])),
        (total(-110, -110), replace(total(-110, -110), outcomes=total(-110, -110).outcomes[:1])),
        (points("Star Scorer", 20.5, -110, -110), points("Star Scorer", 20.5, -110)),
    ],
)
def test_a_hedge_at_a_book_that_shows_only_its_side_is_kept(both: Market, one_side: Market) -> None:
    game = event(book("fanduel", both), book("draftkings", one_side))
    entry = promotion("profit_boost", boost=50, max_stake=25, markets=[both.key])

    hedged = one(entry, [game]).hedged

    assert hedged is not None
    assert hedged.hedge_leg is not None
    assert hedged.hedge_leg.outcome == one_side.outcomes[0]


def test_a_moneyline_with_one_side_is_hedged_unless_some_book_prices_the_draw() -> None:
    home_alone = replace(NO_DRAW, outcomes=NO_DRAW.outcomes[:1])
    shown = (book("fanduel", NO_DRAW), book("draftkings", home_alone))
    entry = promotion("bonus_bet", amount=100)

    agreed = one(entry, [event(*shown, book("pinnacle", NO_DRAW))])
    # DraftKings does not show whether its own line has the draw that Pinnacle's has.
    unsure = one(entry, [event(*shown, book("pinnacle", DRAW))])

    assert agreed.hedged is not None
    assert agreed.hedged.legs[0].outcome.name == "Away Team"
    assert unsure.hedged is None
    assert unsure.no_hedge == (
        "No hedge: some books price a draw on this moneyline, and DraftKings does not show whether "
        "its line does, so a bet on the other side there may not cover it."
    )


@pytest.mark.parametrize("sides", [("Home Team", "Draw"), ("Away Team", "Draw")])
def test_a_line_with_a_draw_and_one_team_is_no_hedge(sides: tuple[str, str]) -> None:
    part = replace(DRAW, outcomes=tuple(each for each in DRAW.outcomes if each.name in sides))

    for first, second in ((NO_DRAW, part), (part, NO_DRAW), (part, part)):
        game = event(book("fanduel", first), book("draftkings", second))
        assert one(promotion("bonus_bet", amount=100), [game]).hedged is None
        assert one(on_the_home_team(book="fanduel"), [game]).hedged is None


def test_a_bet_s_chance_is_from_the_books_that_price_the_draw_as_its_own_does() -> None:
    two_way = [(-180, 150), (-175, 145)]
    fight = event(
        book("fanduel", NO_DRAW),
        book("betmgm", moneyline(-175, 145)),
        book("draftkings", DRAW),
        book("pinnacle", with_draw(-165, 155, 1500)),
    )
    three_way = [(-170, 160, 1600), (-165, 155, 1500)]
    drawn = [fair_probabilities([price(each) for each in line], "power")[1] for line in three_way]

    without = only_leg(one(promotion("bonus_bet", amount=100), [fight]))
    including = only_leg(one(promotion("bonus_bet", amount=100, book="draftkings"), [fight]))

    assert without.chance.books == including.chance.books == 2
    assert without.outcome.name == "Away Team"
    assert without.probability == pytest.approx(fair(two_way, 1))
    # A draw is the longest price where there is one, so the bet there is on the draw.
    assert including.outcome.name == "Draw"
    away_only = promotion("bonus_bet", amount=100, book="draftkings", max_odds=200)
    away = only_leg(one(away_only, [fight]))
    assert away.outcome.name == "Away Team"
    assert away.probability == pytest.approx(sum(drawn) / 2)
    assert away.probability < without.probability


def test_the_best_hedged_bet_can_differ_from_the_best_unhedged_one() -> None:
    games = [
        # The longest price, but the other book does not price this game.
        event(book("fanduel", moneyline(-400, 320))),
        event(
            book("fanduel", moneyline(-300, 250)),
            book("draftkings", moneyline(-290, 240)),
            event_id="game-2",
        ),
    ]

    recommendation = one(promotion("bonus_bet", amount=100), games)

    assert only_leg(recommendation).event.event_id == "game-1"
    assert recommendation.hedged is not None
    assert recommendation.hedged.legs[0].event.event_id == "game-2"
    assert recommendation.hedged.hedge == valuation.bonus_bet(100.0, price(250)).hedge(price(-290))


def test_a_profit_boost_is_staked_up_to_where_the_cap_is_reached() -> None:
    entry = promotion("profit_boost", boost=50, max_stake=50, max_extra=20)
    games = [event(book("fanduel", moneyline(-400, 310)), book("draftkings", moneyline(-380, 300)))]

    long_shot = one(entry.model_copy(update={"min_odds": 100}), games)
    anything = one(entry, games)

    leg = only_leg(long_shot)
    assert leg.outcome.name == "Away Team"
    unhedged = long_shot.unhedged
    assert unhedged is not None
    # At +310 the boost adds 1.55 for each dollar, so 20 extra is reached at 12.90.
    assert unhedged.stake == 12.9
    assert unhedged.expected_value == pytest.approx(
        leg.probability * (12.9 * 3.1 + 12.9 * 1.55) - (1 - leg.probability) * 12.9
    )
    # A capped boost is worth more on the favourite, where the extra is won more often.
    favourite = only_leg(anything)
    assert favourite.outcome.name == "Home Team"
    assert anything.unhedged is not None
    assert anything.unhedged.stake == 50.0
    assert anything.unhedged.expected_value > unhedged.expected_value


def test_a_profit_boost_without_a_cap_uses_the_whole_stake() -> None:
    entry = promotion("profit_boost", boost=30, max_stake=50, book="draftkings")

    recommendation = one(entry)

    leg = only_leg(recommendation)
    assert recommendation.unhedged is not None
    assert recommendation.unhedged.stake == 50.0
    assert recommendation.unhedged.expected_value == pytest.approx(
        50.0 * (leg.probability * valuation.boosted_price(leg.price, 0.3) - 1.0)
    )
    assert recommendation.hedged is not None
    assert recommendation.hedged.hedge_leg is not None
    assert recommendation.hedged.hedge_leg.book == "fanduel"


def test_a_no_sweat_bet_goes_long_because_the_refund_covers_a_loss() -> None:
    recommendation = one(promotion("no_sweat", max_stake=100))

    leg = only_leg(recommendation)
    assert (leg.event.event_id, leg.outcome.name) == ("game-3", "Away Team")
    assert recommendation.unhedged is not None
    assert recommendation.unhedged.stake == 100.0
    assert recommendation.unhedged.expected_value == pytest.approx(
        leg.probability * 310.0 - (1 - leg.probability) * 30.0
    )
    assert recommendation.hedged is not None
    assert recommendation.hedged.hedge is not None
    # A loss still leaves 70 of value, so less has to be hedged than the full payout.
    assert recommendation.hedged.hedge.stake == round((310.0 + 30.0) / price(-380), 2)


def test_a_deposit_match_is_wagered_where_the_margin_is_smallest() -> None:
    recommendation = one(promotion("deposit_match", amount=100, playthrough=10))

    leg = only_leg(recommendation)
    unhedged = recommendation.unhedged
    assert unhedged is not None
    assert unhedged.stake == 1000.0
    assert unhedged.expected_value == pytest.approx(100.0 - 1000.0 * (1.0 - leg.fair_return))
    # No other bet at the book gives less away.
    best = max(
        chance * decimal
        for chance, decimal in [
            (fair([(-250, 205), (-245, 200), (-240, 215)], 0), price(-250)),
            (fair([(-250, 205), (-245, 200), (-240, 215)], 1), price(205)),
            (fair([(130, -155), (135, -160)], 0), price(130)),
            (fair([(130, -155), (135, -160)], 1), price(-155)),
            (fair([(-400, 310), (-380, 300)], 0), price(-400)),
            (fair([(-400, 310), (-380, 300)], 1), price(310)),
            (fair([(-110, -110), (-112, -108)], 0), price(-110)),
            (fair([(-110, -110), (-112, -108)], 1), price(-110)),
            (fair([(-105, -115), (-110, -110)], 0), price(-105)),
            (fair([(-105, -115), (-110, -110)], 1), price(-115)),
        ]
    )
    assert leg.fair_return == pytest.approx(best)


def test_a_bet_and_get_that_needs_a_win_goes_on_a_favourite() -> None:
    either = one(promotion("bet_and_get", stake=5, bonus=150))
    must_win = one(promotion("bet_and_get", stake=5, bonus=150, requires_win=True))

    leg = only_leg(must_win)
    assert (leg.event.event_id, leg.outcome.name) == ("game-3", "Home Team")
    assert must_win.unhedged is not None
    assert either.unhedged is not None
    assert must_win.unhedged.stake == either.unhedged.stake == 5.0
    assert must_win.unhedged.expected_value == pytest.approx(
        leg.probability * (5.0 * (leg.price - 1.0) + 105.0) - (1 - leg.probability) * 5.0
    )
    # Paid either way, the bonus is worth its whole value less a few cents of margin.
    assert either.unhedged.expected_value == pytest.approx(105.0, abs=0.25)
    assert either.unhedged.expected_value > must_win.unhedged.expected_value


def test_a_reward_that_is_not_a_bonus_bet_counts_at_its_whole_value() -> None:
    reward = one(promotion("bet_and_get", stake=5, reward="a subscription", reward_value=105))
    bonus = one(promotion("bet_and_get", stake=5, bonus=150))

    # $150 of bonus bets at 70% and a reward the owner puts at $105 are worth the same.
    assert reward.unhedged is not None
    assert bonus.unhedged is not None
    assert reward.unhedged.legs == bonus.unhedged.legs
    assert reward.unhedged.expected_value == pytest.approx(bonus.unhedged.expected_value)


def test_a_bet_and_get_over_several_bets_is_valued_as_bets_priced_alike() -> None:
    spread = promotion("bet_and_get", stake=100, bonus=25, over_several_bets=True)
    single = promotion("bet_and_get", stake=100, bonus=25)

    assert position(spread, 2.5) == position(single, 2.5)  # type: ignore[arg-type]
    assert position(spread, 2.5) == valuation.bet_and_get(100.0, 2.5, 17.5)  # type: ignore[arg-type]


def test_position_matches_each_kind_to_its_valuation() -> None:
    bonus = promotion("bonus_bet", amount=25)
    boost = promotion("profit_boost", boost=30, max_stake=50, max_extra=9)
    no_sweat = promotion("no_sweat", max_stake=100, refund_as="cash")
    match = promotion("deposit_match", amount=100, wagering=400)
    get = promotion("bet_and_get", stake=5, bonus=100, bonus_bet_value=60, requires_win=True)

    # One that a push gives back counts at the 70% a bonus bet counts at elsewhere.
    assert position(bonus, 2.5) == valuation.bonus_bet(25.0, 2.5, 0.7)  # type: ignore[arg-type]
    assert position(boost, 2.5) == valuation.profit_boost(20.0, 2.5, 0.3, 9.0)  # type: ignore[arg-type]
    assert position(no_sweat, 2.5) == valuation.no_sweat(100.0, 2.5, 1.0)  # type: ignore[arg-type]
    assert position(match, 2.5) == valuation.deposit_match(100.0, 400.0, 2.5)  # type: ignore[arg-type]
    assert position(get, 2.5) == valuation.bet_and_get(5.0, 2.5, 60.0, requires_win=True)  # type: ignore[arg-type]


def every_parlay(games: list[Event], book_key: str, legs: int) -> list[tuple[Leg, ...]]:
    """Every parlay of `legs` legs at a book with one leg from each game, by brute force."""
    chances = fair_chances(games)
    by_game = []
    for game in games:
        offered = game.book(book_key)
        assert offered is not None
        by_game.append(
            [
                Leg(
                    game,
                    book_key,
                    market.key,
                    outcome,
                    market.updated,
                    chances[selection(game, market, outcome)],
                )
                for market in offered.markets
                for outcome in market.outcomes
            ]
        )
    return [parlay for chosen in combinations(by_game, legs) for parlay in product(*chosen)]


def best_boost_by_brute_force(games: list[Event], book_key: str, legs: int, boost: float) -> float:
    return max(
        valuation.parlay_boost(
            25.0, [leg.price for leg in parlay], [leg.probability for leg in parlay], boost
        )
        for parlay in every_parlay(games, book_key, legs)
    )


def test_a_small_parlay_boost_takes_the_legs_that_give_least_away() -> None:
    entry = promotion("parlay_boost", boost=5, legs=3, max_stake=25, book="draftkings")

    recommendation = one(entry)

    unhedged = recommendation.unhedged
    assert unhedged is not None
    # One leg from each game, in the order the games kick off.
    assert [leg.event.event_id for leg in unhedged.legs] == ["game-1", "game-3", "game-2"]
    assert all(leg.book == "draftkings" for leg in unhedged.legs)
    prices = [leg.price for leg in unhedged.legs]
    chances = [leg.probability for leg in unhedged.legs]
    assert unhedged.stake == 25.0
    assert unhedged.expected_value == pytest.approx(
        valuation.parlay_boost(25.0, prices, chances, 0.05)
    )
    assert unhedged.expected_value == pytest.approx(
        best_boost_by_brute_force(slate(), "draftkings", 3, 0.05)
    )
    # A parlay is never hedged.
    assert recommendation.hedged is None


def test_a_large_parlay_boost_moves_to_longer_legs() -> None:
    entry = promotion("parlay_boost", boost=50, legs=2, max_stake=25)

    unhedged = one(entry).unhedged

    assert unhedged is not None
    # The legs that give least away are not the best here: a boost multiplies the
    # profit, and there is more profit to multiply on the long shots.
    assert [(leg.event.event_id, leg.outcome.name) for leg in unhedged.legs] == [
        ("game-1", "Away Team"),
        ("game-2", "Away Team"),
    ]
    assert unhedged.expected_value == pytest.approx(
        best_boost_by_brute_force(slate(), "fanduel", 2, 0.5)
    )


def test_a_boost_that_grows_with_the_legs_takes_the_number_worth_the_most() -> None:
    # A big step up at three legs pays for the third leg's margin.
    entry = promotion("parlay_boost", boost_by_legs={2: 5, 3: 60}, max_stake=25)

    recommendation = one(entry)

    by_brute_force = {
        legs: best_boost_by_brute_force(slate(), "fanduel", legs, boost)
        for legs, boost in ((2, 0.05), (3, 0.6))
    }
    assert [legs for legs, _ in recommendation.by_legs] == [2, 3]
    for legs, value in recommendation.by_legs:
        assert value == pytest.approx(by_brute_force[legs])
    unhedged = recommendation.unhedged
    assert unhedged is not None
    assert len(unhedged.legs) == 3
    assert unhedged.expected_value == pytest.approx(max(by_brute_force.values()))
    prices = [leg.price for leg in unhedged.legs]
    chances = [leg.probability for leg in unhedged.legs]
    assert unhedged.expected_value == pytest.approx(
        valuation.parlay_boost(25.0, prices, chances, 0.6)
    )
    assert recommendation.hedged is None


def test_a_boost_that_barely_grows_stays_at_fewer_legs() -> None:
    # One more point of boost does not pay for another leg's margin.
    entry = promotion("parlay_boost", boost_by_legs={2: 5, 3: 6}, max_stake=25)

    recommendation = one(entry)

    two, three = (value for _, value in recommendation.by_legs)
    assert two is not None
    assert three is not None
    assert two > three
    assert recommendation.unhedged is not None
    assert len(recommendation.unhedged.legs) == 2
    assert recommendation.unhedged.expected_value == pytest.approx(
        best_boost_by_brute_force(slate(), "fanduel", 2, 0.05)
    )


def test_a_number_of_legs_with_too_few_games_is_tried_and_skipped() -> None:
    # The slate has three games, so a parlay of four cannot be made.
    entry = promotion("parlay_boost", boost_by_legs={2: 5, 4: 200}, max_stake=25)

    recommendation = one(entry)

    assert recommendation.by_legs[1] == (4, None)
    assert recommendation.unhedged is not None
    assert len(recommendation.unhedged.legs) == 2


def test_a_growing_boost_with_no_number_of_legs_that_fits_has_no_play() -> None:
    entry = promotion("parlay_boost", boost_by_legs={4: 20, 5: 30}, max_stake=25)

    recommendation = one(entry)

    assert recommendation.unhedged is None
    assert recommendation.by_legs == ()
    assert not recommendation.worth_using


def test_a_boost_for_one_number_of_legs_lists_no_numbers() -> None:
    recommendation = one(promotion("parlay_boost", boost=25, legs=2, max_stake=25))

    assert recommendation.by_legs == ()


def test_a_growing_boost_searches_each_number_of_legs(monkeypatch: pytest.MonkeyPatch) -> None:
    # With too many parlays to try, each number of legs is searched with its own boost.
    monkeypatch.setattr(optimizer, "MAX_PARLAYS_TRIED", 1)
    entry = promotion("parlay_boost", boost_by_legs={2: 5, 3: 60}, max_stake=25)

    searched = one(entry)

    assert [legs for legs, _ in searched.by_legs] == [2, 3]
    assert searched.unhedged is not None
    assert len(searched.unhedged.legs) == 3
    assert searched.unhedged.expected_value == pytest.approx(
        best_boost_by_brute_force(slate(), "fanduel", 3, 0.6)
    )


def test_parlay_insurance_is_tried_on_every_parlay() -> None:
    unhedged = one(promotion("parlay_insurance", legs=2, max_stake=25)).unhedged

    assert unhedged is not None
    assert unhedged.stake == 25.0
    assert unhedged.expected_value == pytest.approx(
        max(
            valuation.parlay_insurance(
                25.0, [leg.price for leg in parlay], [leg.probability for leg in parlay], 0.7
            )
            for parlay in every_parlay(slate(), "fanduel", 2)
        )
    )


def test_with_too_many_parlays_to_try_a_search_swaps_legs(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(optimizer, "MAX_PARLAYS_TRIED", 0)
    small = promotion("parlay_boost", boost=5, legs=3, max_stake=25, book="draftkings")
    large = promotion("parlay_boost", boost=50, legs=2, max_stake=25)

    least_away = one(small).unhedged
    longer = one(large).unhedged

    # The search starts from the legs that give least away, which is where a small boost
    # belongs, and reaches the longer legs a large boost belongs on one swap at a time.
    assert least_away is not None
    assert least_away.expected_value == pytest.approx(
        best_boost_by_brute_force(slate(), "draftkings", 3, 0.05)
    )
    assert longer is not None
    assert [(leg.event.event_id, leg.outcome.name) for leg in longer.legs] == [
        ("game-1", "Away Team"),
        ("game-2", "Away Team"),
    ]
    assert longer.expected_value == pytest.approx(
        best_boost_by_brute_force(slate(), "fanduel", 2, 0.5)
    )


def test_a_search_keeps_the_parlay_s_limits(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(optimizer, "MAX_PARLAYS_TRIED", 0)

    possible = one(promotion("parlay_boost", boost=50, legs=2, max_stake=25, max_odds=150))
    impossible = one(promotion("parlay_boost", boost=50, legs=2, max_stake=25, max_odds=-150))

    assert possible.unhedged is not None
    assert valuation.parlay_price([leg.price for leg in possible.unhedged.legs]) <= price(150)
    assert impossible.unhedged is None


def test_a_search_moves_off_a_start_that_is_shorter_than_the_limits_allow(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Every game's best start is the favourite, and two favourites together are about
    # -178, far short of the +300 the promotion asks for.
    games = [
        event(book("fanduel", moneyline(-400, 300)), event_id=f"game-{index}") for index in range(4)
    ]
    entry = promotion("parlay_boost", boost=25, legs=2, max_stake=25, min_odds=300)
    every = one(entry, games).unhedged
    monkeypatch.setattr(optimizer, "MAX_PARLAYS_TRIED", 0)

    searched = one(entry, games).unhedged

    assert every is not None
    assert searched is not None
    assert valuation.parlay_price([leg.price for leg in searched.legs]) >= price(300)
    assert searched.expected_value == pytest.approx(every.expected_value)


def test_a_search_trades_a_longer_leg_for_a_shorter_one_at_the_edge_of_the_limits(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    lines = [(-250, 200), (-300, 240), (-500, 375), (-150, 125)]
    games = [
        event(book("fanduel", moneyline(home, away)), event_id=f"game-{index}")
        for index, (home, away) in enumerate(lines)
    ]
    entry = promotion("parlay_insurance", legs=3, max_stake=25, min_odds=400, max_odds=1500)
    every = one(entry, games).unhedged
    monkeypatch.setattr(optimizer, "MAX_PARLAYS_TRIED", 0)

    searched = one(entry, games).unhedged
    monkeypatch.setattr(optimizer, "_better_by_two_swaps", lambda *_: None)
    one_leg_at_a_time = one(entry, games).unhedged

    assert every is not None
    assert searched is not None
    assert one_leg_at_a_time is not None
    assert searched.legs == every.legs
    assert [(leg.event.event_id, leg.outcome.name) for leg in searched.legs] == [
        ("game-0", "Home Team"),
        ("game-1", "Away Team"),
        ("game-2", "Home Team"),
    ]
    # No single swap gets there: the longer leg fits only once another leg is shorter.
    assert one_leg_at_a_time.expected_value < searched.expected_value - 0.5


def test_a_search_returns_nothing_when_no_swap_reaches_the_limits(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(optimizer, "MAX_PARLAYS_TRIED", 0)
    games = [
        event(book("fanduel", moneyline(-400, 300)), event_id=f"game-{index}") for index in range(4)
    ]

    too_long = one(promotion("parlay_boost", boost=25, legs=2, max_stake=25, min_odds=5000), games)
    too_short = one(promotion("parlay_boost", boost=25, legs=2, max_stake=25, max_odds=-300), games)

    assert too_long.unhedged is None
    assert too_short.unhedged is None


def test_a_search_handles_more_legs_than_its_pool_of_games(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(optimizer, "MAX_PARLAYS_TRIED", 0)
    monkeypatch.setattr(optimizer, "PARLAY_POOL", 1)

    unhedged = one(promotion("parlay_boost", boost=50, legs=3, max_stake=25)).unhedged

    assert unhedged is not None
    assert len({leg.event.event_id for leg in unhedged.legs}) == 3
    assert unhedged.expected_value == pytest.approx(
        best_boost_by_brute_force(slate(), "fanduel", 3, 0.5)
    )


def test_parlay_limits_are_kept() -> None:
    short_legs = one(promotion("parlay_boost", boost=25, legs=2, max_stake=25, min_leg_odds=250))
    combined = one(
        promotion("parlay_boost", boost=25, legs=2, max_stake=25, max_extra=5, max_odds=250)
    )
    impossible = one(promotion("parlay_boost", boost=25, legs=2, max_stake=25, max_odds=-150))

    # Only one game has a leg at +250 or longer, and a parlay needs two.
    assert short_legs.unhedged is None
    assert combined.unhedged is not None
    price_together = valuation.parlay_price([leg.price for leg in combined.unhedged.legs])
    assert price_together <= price(250)
    assert combined.unhedged.stake == round(5 / (0.25 * (price_together - 1.0)), 2)
    assert impossible.unhedged is None


def test_a_parlay_needs_enough_games() -> None:
    recommendation = one(promotion("parlay_insurance", legs=4, max_stake=25))

    assert recommendation.unhedged is None
    assert recommendation.hedged is None


def test_a_search_starts_from_a_bounded_pool_of_games(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(optimizer, "MAX_PARLAYS_TRIED", 0)
    games = [
        event(book("fanduel", moneyline(-110 - index, -110)), event_id=f"game-{index:02}")
        for index in range(PARLAY_POOL + 3)
    ]

    unhedged = one(promotion("parlay_boost", boost=1, legs=2, max_stake=10), games).unhedged

    assert unhedged is not None
    assert len({leg.event.event_id for leg in unhedged.legs}) == 2
    best = max(
        valuation.parlay_boost(
            10.0, [leg.price for leg in parlay], [leg.probability for leg in parlay], 0.01
        )
        for parlay in every_parlay(games, "fanduel", 2)
    )
    assert unhedged.expected_value == pytest.approx(best)


def boosted(**settings: object) -> AnyPromotion:
    values: dict[str, object] = {
        "book": "draftkings",
        "odds": 130,
        "max_stake": 20,
        "games": ["Home"],
        "market": "player_points",
        "player": "Scorer",
        "pick": "Over",
        "point": 29.5,
        "kickoff_to": NOW + timedelta(days=30),
    }
    # A setting given as None is left out of the file, as a bet on a team has no player.
    entered = {key: value for key, value in (values | settings).items() if value is not None}
    return promotion("boosted_price", **entered)


def test_a_boosted_price_is_valued_at_its_own_price_against_the_books_fair_chance() -> None:
    game = event(
        book("draftkings", points("Star Scorer", 29.5, -120, -106)),
        book("betmgm", points("Star Scorer", 29.5, -125, -105)),
        book("fanduel", points("Star Scorer", 30.5, -104, -128)),
    )

    found = one(boosted(), [game])

    chance = fair([(-120, -106), (-125, -105)], 0)
    leg = only_leg(found)
    assert (leg.book, leg.market, leg.price) == ("draftkings", "player_points", price(130))
    assert (leg.outcome.name, leg.outcome.point) == ("Over", 29.5)
    assert leg.outcome.description == "Star Scorer"
    assert (leg.probability, leg.chance.books) == (pytest.approx(chance), 2)
    assert found.unhedged is not None
    assert found.unhedged.stake == 20
    assert found.unhedged.expected_value == pytest.approx(20 * (chance * 1.3 - (1 - chance)))
    # FanDuel shows another line, so it neither prices the bet nor hedges it.
    assert found.hedged is None
    assert found.remarks == (
        "Without the boost, the books read pay: Draftkings -120, Betmgm -125.",
    )


def test_a_boosted_price_is_hedged_with_the_other_side_at_the_other_book() -> None:
    game = event(
        book("draftkings", points("Star Scorer", 29.5, -120, -106)),
        book("fanduel", points("Star Scorer", 29.5, -118, -108)),
    )

    found = one(boosted(), [game])

    assert found.hedged is not None
    assert found.hedged.hedge is not None
    assert found.hedged.hedge_leg is not None
    hedge_leg, hedge = found.hedged.hedge_leg, found.hedged.hedge
    assert (hedge_leg.book, hedge_leg.outcome.name, hedge_leg.price) == (
        "fanduel",
        "Under",
        price(-108),
    )
    # $20 at +130 wins $26 or loses $20. The hedge at -108 leaves the same either way.
    assert hedge.stake == pytest.approx(46 / price(-108), abs=0.01)
    assert hedge.profit_if_bet_wins == pytest.approx(hedge.profit_if_hedge_wins, abs=0.02)
    assert hedge.guaranteed > 0


def test_a_side_its_own_book_has_at_two_prices_is_no_play() -> None:
    unclear = at_two(moneyline(-250, 205), "Away Team", 600)
    first = event(book("fanduel", unclear), book("draftkings", moneyline(-250, 205)))
    second = event(
        book("fanduel", moneyline(130, -155)),
        book("draftkings", moneyline(135, -160)),
        event_id="game-2",
    )

    bonus = one(promotion("bonus_bet", amount=25), [first])
    parlay = one(promotion("parlay_boost", boost=50, max_stake=10, legs=2), [first, second])

    assert only_leg(bonus).outcome == Outcome("Home Team", price(-250))
    # DraftKings has the other side at one price.
    assert bonus.hedged is not None
    assert bonus.hedged.hedge_leg is not None
    assert bonus.hedged.hedge_leg.price == price(205)
    assert parlay.unhedged is not None
    assert parlay.unhedged.legs[0].outcome.name == "Home Team"


def test_a_side_at_two_prices_leaves_the_hedge_on_the_other_side() -> None:
    """Such a book counts for no fair chance, but what it pays on the other side is clear."""
    clear = points("Star Scorer", 29.5, -110, -110)
    two_prices = at_two(clear, "Over", 120)
    others = (book("betrivers", clear), book("pinnacle", clear))
    # FanDuel has the over alone, so only DraftKings says what its other side is.
    over = book("fanduel", points("Star Scorer", 29.5, -110))
    at_draftkings = event(over, book("draftkings", two_prices), *others)
    at_fanduel = event(book("fanduel", two_prices), book("draftkings", clear), *others)
    boost = promotion("profit_boost", boost=50, max_stake=25, markets=["player_points"])

    for found, books in ((one(boost, [at_draftkings]), 2), (one(boosted(), [at_fanduel]), 3)):
        assert found.hedged is not None
        (leg,) = found.hedged.legs
        assert (leg.outcome.name, leg.chance.books) == ("Over", books)
        hedge = found.hedged.hedge_leg
        assert hedge is not None
        assert (hedge.outcome.name, hedge.price) == ("Under", price(-110))


def over_at(key: str, *at_the_hedge: Market, alone: bool = False) -> Event:
    """A game with a player's over at one price at the book `key`, and with these markets at the
    book it is hedged at. Two more books price both sides. `alone` leaves the under out at `key`."""
    clear = points("Star Scorer", 29.5, -110, -110)
    its_own = points("Star Scorer", 29.5, -110) if alone else at_two(clear, "Under", -105)
    other = {"fanduel": "draftkings", "draftkings": "fanduel"}[key]
    others = (book("betrivers", clear), book("pinnacle", clear))
    return event(book(key, its_own), book(other, *at_the_hedge), *others)


TWO_UNDERS = at_two(points("Star Scorer", 29.5, -110, -110), "Under", 300)


def test_a_hedge_is_never_at_one_of_two_prices() -> None:
    alternate = points("Star Scorer", 29.5, -125, 105, key="player_points_alternate")
    boost = promotion("profit_boost", boost=50, max_stake=25, markets=["player_points"])
    both = boosted(market=["player_points", "player_points_alternate"])

    for entry, key, name in ((boost, "fanduel", "DraftKings"), (both, "draftkings", "FanDuel")):
        for alone in (False, True):
            without = one(entry, [over_at(key, TWO_UNDERS, alone=alone)])
            beside = one(entry, [over_at(key, TWO_UNDERS, alternate, alone=alone)])

            assert only_leg(without).outcome.name == "Over"
            assert without.hedged is None
            assert without.no_hedge == (
                f"No hedge: {name} shows the other side of the best single bet at two prices, and "
                "nothing says which is right."
            )
            assert beside.hedged is not None
            assert beside.hedged.hedge_leg is not None
            hedge = beside.hedged.hedge_leg
            assert (hedge.market, hedge.price) == ("player_points_alternate", price(105))


def test_a_hedge_is_found_where_the_bets_own_book_has_the_other_side_twice() -> None:
    """The two prices leave no doubt about which side it is, only about what it pays there."""
    clear = points("Star Scorer", 29.5, -110, -110)
    others = (book("betrivers", clear), book("pinnacle", clear))
    over_twice = at_two(points("Star Scorer", 29.5, -110, -105), "Over", 120)
    over_alone = points("Star Scorer", 29.5, -112)
    alternate = points("Star Scorer", 29.5, -140, -105, key="player_points_alternate")
    under_alone = replace(alternate, outcomes=alternate.outcomes[1:])
    at_draftkings = event(book("fanduel", over_twice), book("draftkings", over_alone), *others)
    at_fanduel = event(
        book("draftkings", points("Star Scorer", 29.5, -110)),
        book("fanduel", TWO_UNDERS, under_alone),
        *others,
    )
    terms: dict[str, Any] = {"boost": 50, "max_stake": 25, "markets": ["player_points"]}
    first = one(promotion("profit_boost", **terms), [at_draftkings])
    second = one(promotion("profit_boost", book="draftkings", **terms), [at_fanduel])

    for found, bet, hedge in (
        (first, "Under", ("draftkings", "Over", price(-112))),
        (second, "Over", ("fanduel", "Under", price(-105))),
    ):
        assert only_leg(found).outcome.name == bet
        assert found.hedged is not None
        leg = found.hedged.hedge_leg
        assert leg is not None
        assert (leg.book, leg.outcome.name, leg.price) == hedge


def test_two_prices_are_the_reason_for_no_hedge_only_where_it_could_be() -> None:
    both = ["player_points", "player_points_alternate"]
    boost = promotion("profit_boost", boost=50, max_stake=25, markets=both)
    at_fanduel = [("fanduel", NFL, market) for market in both]
    # Its own side is there twice and the other not at all.
    over_twice = at_two(points("Star Scorer", 29.5, -110), "Over", 120)

    def why(*at_draftkings: str) -> str:
        offered = listed(*at_fanduel, *(("draftkings", NFL, market) for market in at_draftkings))
        game = over_at("fanduel", TWO_UNDERS)
        (found,) = recommend([boost], {NFL: [game]}, NOW, offered=offered)
        assert found.hedged is None
        return found.no_hedge or ""

    assert one(boost, [over_at("fanduel", over_twice)]).no_hedge is None
    # Another player's side, or this one's at another number, is no hedge at one price either.
    for elsewhere in (
        points("Sam Sample", 29.5, -110, -110),
        points("Star Scorer", 27.5, -110, -110),
    ):
        game = over_at("fanduel", at_two(elsewhere, "Under", 300))
        assert one(boost, [game]).no_hedge is None
    assert "two prices" in why("player_points")
    # The list keeps the market with the two prices out.
    assert "two prices" not in why("player_points_alternate")


def test_a_boosted_price_is_set_beside_no_book_with_it_at_two_prices() -> None:
    clear = points("Star Scorer", 29.5, -120, -106)
    unclear = at_two(clear, "Over", 250)
    alternate = points("Star Scorer", 29.5, -115, key="player_points_alternate")
    both = boosted(market=["player_points", "player_points_alternate"])

    some = one(both, [event(book("draftkings", unclear), book("betmgm", clear))])
    in_two = one(both, [event(book("draftkings", unclear, alternate), book("betmgm", clear))])
    none = one(both, [event(book("draftkings", unclear), book("fanduel", unclear))])

    left_out = "Not counted, as one market there has this bet at two prices:"
    assert some.remarks == (
        f"Without the boost, the books read pay: Betmgm -120. {left_out} Draftkings.",
    )
    assert in_two.remarks == (
        "Without the boost, the books read pay: Draftkings -115, Betmgm -120.",
    )
    assert none.unhedged is None
    assert none.remarks == (
        optimizer.SIDE_TWICE.format(books="Draftkings, Fanduel"),
        f"{left_out} Draftkings, Fanduel.",
        "The boosted price breaks even at a 43.5% chance.",
    )


def test_a_boosted_price_is_hedged_neither_from_betmgm_nor_there() -> None:
    sides = points("Star Scorer", 29.5, -118, -108)
    game = event(*(book(key, sides) for key in ("fanduel", "betmgm")))

    at_betmgm = one(boosted(book="betmgm"), [game])
    # DraftKings' own promotion is hedged at FanDuel, and not at BetMGM when FanDuel has none.
    at_draftkings = one(boosted(), [event(book("betmgm", sides))])

    assert only_leg(at_betmgm).book == "betmgm"
    assert at_betmgm.hedged is None
    assert only_leg(at_draftkings).book == "draftkings"
    assert at_draftkings.hedged is None


def on_the_home_team(**settings: object) -> AnyPromotion:
    """A boosted price on a fight, at DraftKings."""
    bet = {"market": "h2h", "pick": "Home", "player": None, "point": None, "odds": -140}
    return boosted(**(bet | settings))


@pytest.mark.parametrize(
    ("own", "other", "pays", "left_out"),
    [
        (NO_DRAW, DRAW, "Draftkings -180, Betrivers -180", "Fanduel"),
        (DRAW, NO_DRAW, "Draftkings -170", "Fanduel, Betrivers"),
    ],
)
def test_a_boosted_price_counts_the_books_that_price_the_draw_as_its_own_does(
    own: Market, other: Market, pays: str, left_out: str
) -> None:
    fight = event(book("draftkings", own), book("fanduel", other), book("betrivers", NO_DRAW))

    found = one(on_the_home_team(), [fight])

    chance = fair_probabilities([each.price for each in own.outcomes], "power")[0]
    leg = only_leg(found)
    assert leg.probability == pytest.approx(chance)
    assert leg.chance.books == (2 if own is NO_DRAW else 1)
    assert (found.hedged, found.no_hedge) == (None, optimizer.DRAW_NO_HEDGE)
    # What the others pay is for another bet: one that a draw settles another way.
    assert found.remarks == (
        f"Without the boost, the books read pay: {pays}. Left out, as a draw settles a bet on this "
        f"moneyline another way there, or may: {left_out}.",
    )


def test_a_boosted_price_is_not_valued_when_its_own_book_s_line_may_have_a_draw() -> None:
    others = (book("fanduel", NO_DRAW), book("betrivers", DRAW))
    home_alone = replace(NO_DRAW, outcomes=NO_DRAW.outcomes[:1])

    unread = one(on_the_home_team(), [event(*others)])
    one_side = one(on_the_home_team(), [event(book("draftkings", home_alone), *others)])
    agreed = one(on_the_home_team(), [event(book("draftkings", home_alone), others[0])])

    assert unread.unhedged is None
    assert unread.remarks == (
        optimizer.DRAW_AT_SOME,
        "Without the boost, the books read pay: Betrivers -170, Fanduel -180.",
    )
    assert one_side.unhedged is None
    assert one_side.remarks[0] == optimizer.DRAW_AT_SOME
    assert only_leg(agreed).chance.books == 1
    assert agreed.hedged is not None


def estimate(alternate: float, main: tuple[float, float]) -> float:
    """What a book's one price is worth once its margin on its full line is taken out."""
    over, _ = main
    fair_main = fair_probabilities([price(over), price(main[1])], "power")[0]
    exponent = math.log(fair_main) / math.log(1 / price(over))
    return float((1 / price(alternate)) ** exponent)


def test_a_line_with_one_side_is_valued_by_the_margin_on_the_book_s_full_line() -> None:
    # 24.5 has the over alone. FanDuel prices the same player on both sides at 25.5.
    # DraftKings prices nothing of his in full, so it has no margin to take out.
    game = event(
        book("draftkings", points("Star Scorer", 24.5, -125)),
        book("fanduel", points("Star Scorer", 24.5, -156), points("Star Scorer", 25.5, -130, -102)),
    )

    found = one(boosted(point=24.5), [game])

    leg = only_leg(found)
    expected = estimate(-156, (-130, -102))
    assert (leg.chance.books, leg.chance.estimated) == (1, 1)
    assert leg.probability == pytest.approx(expected)
    # The margin came out: the estimate is below what -156 implies, which is 60.9%.
    assert 0.55 < expected < 1 / price(-156)
    assert found.unhedged is not None
    assert found.unhedged.expected_value == pytest.approx(20 * (expected * 1.3 - (1 - expected)))
    assert found.hedged is None
    assert found.remarks == (
        "Without the boost, the books read pay: Draftkings -125, Fanduel -156.",
    )


def test_a_book_s_full_line_counts_before_its_estimate_and_each_book_counts_once() -> None:
    alternate = "player_points_alternate"
    game = event(
        # A full line at the number itself, and the same over again among the alternates.
        book(
            "draftkings",
            points("Star Scorer", 29.5, -120, None, alternate),
            points("Star Scorer", 29.5, -120, -106),
        ),
        # The over alone at the number, and a full line a point away.
        book(
            "fanduel",
            points("Star Scorer", 29.5, -128, None, alternate),
            points("Star Scorer", 30.5, -104, -128),
        ),
        # A full line among the alternates.
        book("pinnacle", points("Star Scorer", 29.5, -115, -105, alternate)),
        # The over alone and nothing in full: it is left out.
        book("betmgm", points("Star Scorer", 29.5, -125, None, alternate)),
    )

    leg = only_leg(one(boosted(market=["player_points", alternate]), [game]))

    chances = [
        fair([(-120, -106)], 0),
        estimate(-128, (-104, -128)),
        fair([(-115, -105)], 0),
    ]
    assert (leg.chance.books, leg.chance.estimated) == (3, 1)
    assert leg.probability == pytest.approx(sum(chances) / 3)
    # The bet is shown in the market of the first book that prices it in full.
    assert leg.market == "player_points"


def test_a_boosted_price_that_one_book_shows_implies_one_chance() -> None:
    game = event(book("fanduel", points("Star Scorer", 24.5, -150)))

    found = one(boosted(point=24.5), [game])

    assert found.remarks[1:] == (
        "Without the boost, the books read pay: Fanduel -150.",
        "The boosted price breaks even at a 43.5% chance. The prices without it imply 60.0%, "
        "with each book's margin still in them.",
    )


def test_a_line_too_far_from_the_book_s_full_line_gets_no_estimate() -> None:
    # +250 implies 28.6%, and the over at 25.5 implies 56.5%: 27.9 points of chance apart.
    game = event(
        book("fanduel", points("Star Scorer", 30.5, 250), points("Star Scorer", 25.5, -130, -102))
    )

    found = one(boosted(point=30.5), [game])

    assert found.unhedged is None
    assert found.remarks[0] == optimizer.TOO_FAR
    assert "more than 20 points of chance" in optimizer.TOO_FAR
    # Without a full line for the player at all, the reason is the other one.
    alone = one(boosted(point=30.5), [event(book("fanduel", points("Star Scorer", 30.5, 250)))])
    assert alone.remarks[0] == optimizer.ONE_SIDED


FULL = points("Star Scorer", 29.5, -110, -110)
OVER_ALONE = points("Star Scorer", 29.5, -110)
NEAR = points("Star Scorer", 28.5, -130, 105)
FAR = points("Star Scorer", 20.5, -900, 600)
AT_FANDUEL = optimizer.SIDE_TWICE.format(books="Fanduel")


@pytest.mark.parametrize(
    ("shown", "why"),
    [
        # The line with its over alone.
        ([OVER_ALONE], optimizer.ONE_SIDED),
        ([OVER_ALONE, FAR], optimizer.TOO_FAR),
        # A side there twice, where it would count with that side there once.
        ([at_two(FULL, "Over", 150)], AT_FANDUEL),
        ([at_two(FULL, "Under", 150)], AT_FANDUEL),
        ([at_two(FULL, "Over", -110)], AT_FANDUEL),
        ([at_two(FULL, "Over", -110), FAR], AT_FANDUEL),
        ([at_two(OVER_ALONE, "Over", 150), NEAR], AT_FANDUEL),
        # One of the two prices is near enough to the full line, whichever comes first.
        ([at_two(OVER_ALONE, "Over", 900), NEAR], AT_FANDUEL),
        ([at_two(points("Star Scorer", 29.5, 900), "Over", -110), NEAR], AT_FANDUEL),
        # And where it would not count then either.
        ([at_two(OVER_ALONE, "Over", 150)], optimizer.ONE_SIDED),
        ([at_two(OVER_ALONE, "Over", -110)], optimizer.ONE_SIDED),
        ([at_two(OVER_ALONE, "Over", 150), FAR], optimizer.TOO_FAR),
        ([OVER_ALONE, at_two(NEAR, "Over", 150)], optimizer.ONE_SIDED),
    ],
)
def test_a_boosted_price_with_no_fair_chance_says_why(shown: list[Market], why: str) -> None:
    alone = one(boosted(), [event(book("fanduel", *shown))])
    beside = one(boosted(), [event(book("betmgm", OVER_ALONE), book("fanduel", *shown))])

    assert alone.unhedged is None
    assert alone.remarks[0] == why
    # Another book that gives no fair chance changes nothing of it, and is not named.
    assert beside.remarks[0] == why


def test_the_reasons_for_no_fair_chance_read_as_they_should() -> None:
    assert optimizer.ONE_SIDED == (
        "No book read prices both sides of this line, or has another line for the same player "
        "with each side once to take its margin from, so there is no fair chance to set the "
        "boosted price against."
    )
    assert AT_FANDUEL == (
        "A side of this line is there twice at Fanduel, so its margin cannot be worked out there, "
        "and no other book read gives a fair chance to set the boosted price against."
    )


@pytest.mark.parametrize("second", [-110, 150])
def test_a_boosted_moneyline_says_which_books_have_a_team_twice(second: float) -> None:
    team = boosted(market="h2h", pick="Home", player=None, point=None)
    unclear = at_two(moneyline(-110, -110), "Away Team", second)
    game = event(book("fanduel", unclear), book("draftkings", unclear), book("betmgm", unclear))

    found = one(team, [game])

    assert found.remarks[0] == optimizer.SIDE_TWICE.format(books="Fanduel, Draftkings, Betmgm")


@pytest.mark.parametrize(
    "settings",
    [
        {"player": "Nobody"},
        {"point": 31.5},
        {"pick": "Under", "point": 24.5},
        {"market": "player_rebounds"},
    ],
)
def test_a_boosted_price_the_books_do_not_show_says_what_to_check(
    settings: dict[str, object],
) -> None:
    game = event(
        book(
            "draftkings", points("Star Scorer", 29.5, -120, -106), points("Star Scorer", 24.5, -300)
        )
    )

    found = one(boosted(**settings), [game])

    assert (found.unhedged, found.hedged) == (None, None)
    assert found.remarks == (optimizer.NOT_FOUND,)


def test_a_boosted_price_is_valued_on_one_game_when_its_team_has_several_to_come() -> None:
    # The same team plays again two days on, where the other book prices another line.
    tonight = event(
        book("draftkings", points("Star Scorer", 29.5, -120, -106)),
        book("betmgm", points("Star Scorer", 29.5, -125, -105)),
    )
    next_game = event(
        book("draftkings", points("Star Scorer", 29.5, -160, 130)),
        book("fanduel", points("Star Scorer", 29.5, -150, 120)),
        event_id="game-2",
        kickoff=KICKOFF + timedelta(days=2),
    )

    found = one(boosted(), [next_game, tonight])

    leg = only_leg(found)
    assert leg.event.event_id == "game-1"
    assert leg.probability == pytest.approx(fair([(-120, -106), (-125, -105)], 0))
    # FanDuel prices the other side in the later game only, which is no hedge for this one.
    assert found.hedged is None
    assert found.remarks == (
        "Without the boost, the books read pay: Draftkings -120, Betmgm -125.",
    )
    # A kickoff window chooses the later game, and its prices and its hedge with it.
    later = one(boosted(kickoff_from=KICKOFF + timedelta(days=1)), [next_game, tonight])
    assert only_leg(later).event.event_id == "game-2"
    assert later.hedged is not None
    assert later.hedged.hedge_leg is not None
    assert later.hedged.hedge_leg.event.event_id == "game-2"
    assert later.remarks == (
        "Without the boost, the books read pay: Draftkings -160, Fanduel -150.",
    )


def test_a_boosted_price_does_not_pass_to_the_next_game_once_its_own_has_kicked_off() -> None:
    tonight = event(book("draftkings", points("Star Scorer", 29.5, -120, -106)))
    next_week = event(
        book("draftkings", points("Star Scorer", 29.5, -160, 130)),
        event_id="game-2",
        kickoff=KICKOFF + timedelta(days=7),
    )
    in_play = KICKOFF + timedelta(hours=1)

    (found,) = recommend([boosted()], {NFL: [next_week, tonight]}, in_play)

    # The same player and the same line are priced for next week, and are not this bet.
    assert (found.unhedged, found.hedged) == (None, None)
    assert found.remarks == (optimizer.KICKED_OFF,)


def test_part_of_a_name_that_fits_two_players_is_not_valued() -> None:
    game = event(
        book(
            "draftkings",
            points("Jay Brown", 29.5, -120, -106),
            points("Kay Brown", 29.5, 150, -190),
        ),
        book("fanduel", points("Kay Brown", 29.5, 145, -180)),
    )

    both = one(boosted(player="Brown"), [game])
    one_of_them = one(boosted(player="jay brown"), [game])

    assert (both.unhedged, both.hedged) == (None, None)
    assert both.remarks == (
        "More than one bet fits what was entered: Jay Brown: Over, Kay Brown: Over. "
        "Give enough of the name to tell them apart.",
    )
    leg = only_leg(one_of_them)
    assert leg.outcome.description == "Jay Brown"
    assert one_of_them.remarks == ("Without the boost, the books read pay: Draftkings -120.",)
    # The other player's under at the other book is no hedge for this one.
    assert one_of_them.hedged is None


def two_spellings() -> Event:
    """Four books on one made-up player's points. Two write a stop after the "Jr"."""
    return event(
        book("fanduel", points("Pat Shooter Jr.", 24.5, -115, -105)),
        book("draftkings", points("Pat Shooter Jr", 24.5, -110, -110)),
        book("betmgm", points("Pat Shooter Jr.", 24.5, -120, 100)),
        book("pinnacle", points("Pat Shooter Jr", 24.5, -108, -108)),
    )


SPELLINGS_CHANCE = fair([(-115, -105), (-110, -110), (-120, 100), (-108, -108)], 0)


@pytest.mark.parametrize("typed", ["Pat Shooter", "Pat Shooter Jr.", "Pat Shooter Jr", "shooter"])
@pytest.mark.parametrize(
    ("its_book", "written", "other"),
    [("draftkings", "Pat Shooter Jr", "fanduel"), ("fanduel", "Pat Shooter Jr.", "draftkings")],
)
def test_a_boosted_price_counts_every_book_however_each_spells_the_player(
    its_book: str, written: str, other: str, typed: str
) -> None:
    found = one(boosted(book=its_book, player=typed, point=24.5), [two_spellings()])

    leg = only_leg(found)
    assert (leg.probability, leg.chance.books) == (pytest.approx(SPELLINGS_CHANCE), 4)
    # The promotion's own book has the say of how the name is written, the hedge's as well.
    assert leg.outcome.description == written
    assert found.hedged is not None
    assert found.hedged.hedge_leg is not None
    hedge_leg = found.hedged.hedge_leg
    assert (hedge_leg.book, hedge_leg.outcome.name) == (other, "Under")
    assert hedge_leg.outcome.description == written


def test_a_profit_boost_counts_and_hedges_a_player_however_each_book_spells_them() -> None:
    boost = promotion("profit_boost", boost=30, max_stake=25, markets=["player_points"])

    found = one(boost, [two_spellings()])

    leg = only_leg(found)
    assert leg.outcome.description == "Pat Shooter Jr."
    assert leg.chance.books == 4
    assert found.hedged is not None
    assert found.hedged.hedge_leg is not None
    assert found.hedged.hedge_leg.book == "draftkings"
    assert found.hedged.hedge_leg.outcome.name != found.hedged.legs[0].outcome.name


@pytest.mark.parametrize(
    ("typed", "books"),
    [
        ("Pat Shooter", ["Pat Shooter"]),
        ("Pat Shooter Jr.", ["Pat Shooter Jr."]),
        # No book has it just so, and the son alone has a "Jr".
        ("Pat Shooter Jr", ["Pat Shooter Jr."]),
        ("Shooter Jr", ["Pat Shooter Jr."]),
        ("Shooter", ["Pat Shooter", "Pat Shooter Jr."]),
        ("Pat Shooter Sr", ["Pat Shooter", "Pat Shooter Jr."]),
    ],
)
def test_a_boosted_price_tells_a_father_from_his_son(typed: str, books: list[str]) -> None:
    both = [points("Pat Shooter", 24.5, -115, -105), points("Pat Shooter Jr.", 24.5, 150, -190)]
    game = event(book("fanduel", *both), book("draftkings", *both))

    found = one(boosted(player=typed, point=24.5), [game])

    if len(books) == 1:
        leg = only_leg(found)
        assert [leg.outcome.description] == books
        assert leg.chance.books == 2
    else:
        assert found.unhedged is None
        assert found.remarks == (
            "More than one bet fits what was entered: Pat Shooter Jr.: Over, Pat Shooter: Over. "
            "Give enough of the name to tell them apart.",
        )


@pytest.mark.parametrize("typed", ["Pat Shooter Jr.", "Pat Shooter Jr", "Shooter Jr"])
def test_a_son_with_no_price_at_the_line_is_not_taken_for_his_father(typed: str) -> None:
    both = [points("Pat Shooter", 24.5, -115, -105), points("Pat Shooter Jr.", 9.5, -110, -110)]
    game = event(book("fanduel", *both), book("draftkings", *both))

    assert one(boosted(player=typed, point=24.5), [game]).remarks == (optimizer.NOT_FOUND,)
    # The line tells which of the two a surname is.
    father = only_leg(one(boosted(player="Shooter", point=24.5), [game]))
    assert father.outcome.description == "Pat Shooter"


def test_a_book_that_writes_a_player_two_ways_changes_nothing_for_him() -> None:
    """Its alternate line has a stop after the "Jr", and its main one has none."""
    alternate = points("Pat Shooter Jr.", 29.5, 220, key="player_points_alternate")
    shown = two_spellings()
    both_ways = replace(
        shown,
        books=tuple(
            replace(each, markets=(*each.markets, alternate)) if each.book == "pinnacle" else each
            for each in shown.books
        ),
    )
    boost = promotion("profit_boost", boost=30, max_stake=25, markets=["player_points"])

    boosted_price = one(boosted(book="draftkings", player="Pat Shooter", point=24.5), [both_ways])
    profit_boost = one(boost, [both_ways])

    for found in (boosted_price, profit_boost):
        assert only_leg(found).chance.books == 4
        assert found.hedged is not None


def test_a_boosted_price_on_a_name_without_plain_letters_is_on_nobody_else() -> None:
    """Without its accents and stops, such a name is empty, which is a part of every name."""
    game = event(book("draftkings", points("Pat Shooter", 24.5, -115, -105)))
    own = event(book("draftkings", points("李明", 24.5, -115, -105)))

    assert one(boosted(player="李明", point=24.5), [game]).remarks == (optimizer.NOT_FOUND,)
    assert only_leg(one(boosted(player="李明", point=24.5), [own])).chance.books == 1


def test_each_game_is_respelled_once_for_each_book(monkeypatch: pytest.MonkeyPatch) -> None:
    """However many promotions a book has, so a long report does not repeat the work."""
    asked: list[tuple[str, str]] = []
    as_written = optimizer.one_spelling

    def counted(game: Event, *first: str) -> Event:
        asked.append((game.event_id, *first))
        return as_written(game, *first)

    monkeypatch.setattr(optimizer, "one_spelling", counted)
    boost = {"boost": 30, "max_stake": 25}
    entries = [
        promotion("profit_boost", name=f"{its_book} {number}", book=its_book, **boost)
        for its_book in ("fanduel", "draftkings")
        for number in range(3)
    ]

    found = recommend(entries, {NFL: slate()}, NOW)

    assert len(found) == 6
    games = [each.event_id for each in slate()]
    assert sorted(asked) == sorted(product(games, ("fanduel", "draftkings")))


def test_part_of_a_name_that_fits_both_teams_is_not_valued() -> None:
    game = event(book("fanduel", moneyline(-150, 125)), book("draftkings", moneyline(-145, 120)))

    found = one(boosted(market="h2h", pick="team", point=None, player=None), [game])

    assert found.unhedged is None
    assert found.remarks == (
        "More than one bet fits what was entered: Away Team, Home Team. "
        "Give enough of the name to tell them apart.",
    )


def test_a_boosted_price_without_the_day_of_its_game_is_not_valued() -> None:
    game = event(book("draftkings", points("Star Scorer", 29.5, -120, -106)))
    expiry_alone = boosted(kickoff_to=None, expires=NOW + timedelta(days=30))

    found = one(expiry_alone, [game])
    # It asks for the day before it says that the market is off the list.
    unlisted = checked(expiry_alone, listed(("fanduel", NFL, "player_points")), [game])

    assert found.remarks == unlisted.remarks == (optimizer.NO_DAY,)
    assert (found.unhedged, found.hedged) == (None, None)


def test_a_boosted_price_with_no_game_still_to_come_says_so() -> None:
    game = event(book("draftkings", points("Star Scorer", 29.5, -120, -106)))

    elsewhere = one(boosted(games=["Elsewhere"]), [game])
    too_late = one(boosted(kickoff_to=KICKOFF - timedelta(days=1)), [game])

    assert elsewhere.remarks == (optimizer.NO_GAME,)
    assert too_late.remarks == (optimizer.NO_GAME,)
    assert (elsewhere.unhedged, elsewhere.hedged) == (None, None)


def test_a_hedge_is_in_the_market_the_other_book_prices_it_in() -> None:
    alternate = "player_points_alternate"
    game = event(
        # The first full line read is among the alternates, so the bet is shown there.
        book("pinnacle", points("Star Scorer", 29.5, -115, -105, alternate)),
        # The owner's other book prices the same line in full in the main market.
        book("fanduel", points("Star Scorer", 29.5, -118, -108)),
    )

    found = one(boosted(market=["player_points", alternate]), [game])

    assert only_leg(found).market == alternate
    assert found.hedged is not None
    assert found.hedged.hedge_leg is not None
    hedge_leg = found.hedged.hedge_leg
    assert (hedge_leg.book, hedge_leg.market) == ("fanduel", "player_points")
    assert (hedge_leg.outcome.name, hedge_leg.price) == ("Under", price(-108))


ALTERNATE_POINTS = "player_points_alternate"
BOTH_POINTS = ["player_points", ALTERNATE_POINTS]


def under_alone(line: float, odds: float, key: str = "player_points") -> Market:
    """The under of a player's points at one line, with no over beside it."""
    both = points("Star Scorer", line, -110, odds, key)
    return replace(both, outcomes=both.outcomes[1:])


def hedged_in(found: Recommendation) -> tuple[str, str, str, float]:
    """The hedge of a recommendation: its book, its market, its side and its price."""
    assert found.hedged is not None
    leg = found.hedged.hedge_leg
    assert leg is not None
    return leg.book, leg.market, leg.outcome.name, leg.price


@pytest.mark.parametrize(
    ("named", "at_the_hedge", "market"),
    [
        ("player_points", [under_alone(29.5, -108)], "player_points"),
        (
            BOTH_POINTS,
            [points("Star Scorer", 29.5, -112), under_alone(29.5, -108, ALTERNATE_POINTS)],
            ALTERNATE_POINTS,
        ),
        # Its other lines were read for another promotion.
        ("player_points", [under_alone(29.5, -108, ALTERNATE_POINTS)], ALTERNATE_POINTS),
    ],
)
@pytest.mark.parametrize(
    "its_own",
    [
        [points("Star Scorer", 29.5, -110, -110)],
        # Neither book then shows both sides in one market.
        [points("Star Scorer", 29.5, -110)],
        [],
    ],
)
def test_a_boosted_price_is_hedged_at_a_book_that_shows_the_other_side_alone(
    named: str | list[str], at_the_hedge: list[Market], market: str, its_own: list[Market]
) -> None:
    clear = points("Star Scorer", 29.5, -110, -110)
    game = event(
        book("draftkings", *its_own), book("fanduel", *at_the_hedge), book("pinnacle", clear)
    )

    found = one(boosted(market=named), [game])

    assert only_leg(found).outcome.name == "Over"
    assert hedged_in(found) == ("fanduel", market, "Under", price(-108))


def test_a_boosted_price_on_a_yes_is_hedged_with_a_no_shown_alone() -> None:
    sides = tuple(
        Outcome(name, price(odds), None, "Star Scorer")
        for name, odds in (("Yes", 120), ("No", -145))
    )
    both = Market("player_double_double", UPDATED, sides)
    game = event(book("draftkings", both), book("fanduel", replace(both, outcomes=sides[1:])))

    found = one(boosted(market=both.key, pick="Yes", point=None, odds=160), [game])

    assert hedged_in(found) == ("fanduel", both.key, "No", price(-145))


def test_a_bet_is_hedged_where_neither_book_shows_both_of_its_sides() -> None:
    """Which side is the other one does not depend on a book that shows the two together."""
    main = points("Star Scorer", 27.5, -110, -110)
    over = points("Star Scorer", 29.5, 130, key=ALTERNATE_POINTS)
    game = event(
        book("fanduel", main, over),
        book("draftkings", under_alone(29.5, -140, ALTERNATE_POINTS)),
    )

    found = one(
        promotion("profit_boost", boost=50, max_stake=25, markets=BOTH_POINTS, min_odds=110), [game]
    )

    # No book has both sides at this number, so its chance is an estimate.
    assert only_leg(found).chance.estimated == 1
    assert hedged_in(found) == ("draftkings", ALTERNATE_POINTS, "Under", price(-140))


def test_a_boosted_price_is_hedged_at_the_longest_price_in_any_order() -> None:
    main = points("Star Scorer", 29.5, -110, -110)
    alternate = points("Star Scorer", 29.5, -140, 115, ALTERNATE_POINTS)
    # The longest of all is at two prices, so neither of them is taken.
    unclear = at_two(alternate, "Under", 300)

    def hedge(*markets: Market) -> tuple[str, str, str, float]:
        clear = points("Star Scorer", 29.5, -110, -110)
        game = event(book("fanduel", *markets), book("pinnacle", clear))
        return hedged_in(one(boosted(market=BOTH_POINTS), [game]))

    for markets in ([main, alternate], [alternate, main]):
        assert hedge(*markets) == ("fanduel", ALTERNATE_POINTS, "Under", price(115))
    for markets in ([main, unclear], [unclear, main]):
        assert hedge(*markets) == ("fanduel", "player_points", "Under", price(-110))
    # The same price twice is one price.
    twice = replace(main, outcomes=(*main.outcomes, main.outcomes[1]))
    assert hedge(twice) == ("fanduel", "player_points", "Under", price(-110))


def test_a_boosted_price_is_hedged_in_any_market_it_names() -> None:
    """Some alternate lines are in a market that is not known to be one: a team's totals."""
    main = total(-110, -110, 24.5)
    alternate = replace(main, key="alternate_team_totals")
    game = event(book("pinnacle", replace(main, key="team_totals")), book("fanduel", alternate))
    bet = {"player": None, "point": 24.5}

    both = one(boosted(market=["team_totals", "alternate_team_totals"], **bet), [game])
    main_alone = one(boosted(market="team_totals", **bet), [game])

    assert only_leg(both).market == "team_totals"
    assert hedged_in(both) == ("fanduel", "alternate_team_totals", "Under", price(-110))
    assert main_alone.hedged is None


def test_a_boosted_price_is_not_hedged_in_a_market_that_prices_the_draw() -> None:
    three_way = replace(DRAW, key="h2h_3_way")
    home_alone = replace(three_way, outcomes=three_way.outcomes[:1])
    named = boosted(market=["h2h", "h2h_3_way"], pick="Away", player=None, point=None, odds=180)

    def game(*at_fanduel: Market) -> Event:
        others = (book("pinnacle", three_way), book("betrivers", NO_DRAW))
        return event(book("draftkings", NO_DRAW), book("fanduel", *at_fanduel), *others)

    # A draw would lose both the bet and the hedge.
    assert one(named, [game(home_alone)]).hedged is None
    assert hedged_in(one(named, [game(home_alone, NO_DRAW)])) == (
        "fanduel",
        "h2h",
        "Home Team",
        price(-180),
    )


def test_a_line_with_a_third_side_is_no_hedge() -> None:
    """No one bet covers what the other two sides can win on."""
    sides = tuple(
        Outcome(name, price(odds), None, "Star Scorer")
        for name, odds in (("Dunk", 150), ("Layup", 160), ("Other", 400))
    )
    method = Market("player_first_basket_method", UPDATED, sides)
    boost = promotion("profit_boost", boost=50, max_stake=25, markets=[method.key])
    pick = boosted(book="fanduel", market=method.key, pick="Dunk", point=None, odds=180)

    # DraftKings shows every side, or one other alone.
    for shown in (sides, sides[1:2]):
        game = event(book("fanduel", method), book("draftkings", replace(method, outcomes=shown)))
        for entry in (boost, pick):
            found = one(entry, [game])
            assert found.unhedged is not None
            assert found.hedged is None


def test_a_hedge_carries_how_much_of_the_bet_s_fair_chance_is_an_estimate() -> None:
    alternate = "player_points_alternate"
    game = event(
        # The over alone at the number, and a full line a point away: an estimate.
        book(
            "betmgm",
            points("Star Scorer", 29.5, -128, None, alternate),
            points("Star Scorer", 30.5, -104, -128),
        ),
        # The owner's other book prices the line in full, so it can hedge the bet.
        book("fanduel", points("Star Scorer", 29.5, -118, -108)),
    )

    found = one(boosted(market=["player_points", alternate]), [game])

    leg = only_leg(found)
    assert (leg.chance.books, leg.chance.estimated) == (2, 1)
    assert found.hedged is not None
    assert found.hedged.hedge_leg is not None
    # The hedge's chance is the rest of the bet's, so it is as rough as the bet's is.
    hedge_chance = found.hedged.hedge_leg.chance
    assert hedge_chance.probability == pytest.approx(1 - leg.probability)
    assert (hedge_chance.books, hedge_chance.estimated) == (2, 1)


def test_a_boosted_price_can_be_on_a_team() -> None:
    game = event(
        book("fanduel", moneyline(-150, 125)),
        book("draftkings", moneyline(-145, 120)),
    )

    found = one(boosted(market="h2h", pick="away", point=None, player=None, odds=160), [game])

    leg = only_leg(found)
    assert (leg.outcome.name, leg.price) == ("Away Team", price(160))
    assert leg.probability == pytest.approx(fair([(-150, 125), (-145, 120)], 1))
    assert found.hedged is not None
    assert found.hedged.hedge_leg is not None
    assert found.hedged.hedge_leg.outcome.name == "Home Team"


def test_a_side_is_spelled_out_where_a_team_is_named_by_part_of_its_name() -> None:
    # "Over" must not be found inside a team called the Rovers.
    sides = (Outcome("Rovers", price(-150)), Outcome("Wanderers", price(125)))
    rovers = event(
        book("draftkings", Market("h2h", UPDATED, sides)),
        home_team="Rovers",
        away_team="Wanderers",
    )

    over = boosted(market="h2h", pick="over", point=None, player=None, games=["Rovers"])
    team = boosted(market="h2h", pick="rover", point=None, player=None, games=["Rovers"])

    assert one(over, [rovers]).remarks == (optimizer.NOT_FOUND,)
    assert one(team, [rovers]).remarks != (optimizer.NOT_FOUND,)


def test_a_boosted_price_is_on_the_side_as_typed_before_one_that_differs_by_an_accent() -> None:
    sides = (Outcome("São Example", price(-150)), Outcome("Sao Sample", price(125)))
    game = event(
        *(book(key, Market("h2h", UPDATED, sides)) for key in ("draftkings", "fanduel")),
        home_team="São Example",
        away_team="Sao Sample",
    )

    found = one(boosted(market="h2h", pick="Sao", point=None, player=None, games=["Sao"]), [game])

    assert only_leg(found).outcome.name == "Sao Sample"


@pytest.mark.parametrize(
    ("typed", "other"), [("Example", "Example Town"), ("St. Sample", "West Sample")]
)
def test_a_boosted_price_is_on_the_side_of_that_whole_name(typed: str, other: str) -> None:
    sides = (Outcome(typed, price(-150)), Outcome(other, price(125)))
    game = event(
        *(book(key, Market("h2h", UPDATED, sides)) for key in ("draftkings", "fanduel")),
        home_team=typed,
        away_team=other,
    )
    pick = typed.replace(".", "")

    found = one(boosted(market="h2h", pick=pick, point=None, player=None, games=[other]), [game])

    assert only_leg(found).outcome.name == typed


def test_a_boosted_price_finds_a_team_named_without_its_accent() -> None:
    sides = (Outcome("São Example", price(-150)), Outcome("Other Example FC", price(125)))
    game = event(
        book("draftkings", Market("h2h", UPDATED, sides)),
        home_team="São Example",
        away_team="Other Example FC",
    )
    team = boosted(market="h2h", pick="Sao Example", point=None, player=None, games=["Other"])

    assert one(team, [game]).remarks != (optimizer.NOT_FOUND,)


def listed(*entries: tuple[str, str, str]) -> PaMarkets:
    """A Pennsylvania markets list with the given book, sport and market of each."""
    return PaMarkets(frozenset(entries))


def checked(
    entry: AnyPromotion, offered: PaMarkets, games: list[Event] | None = None
) -> Recommendation:
    (recommendation,) = recommend(
        [entry], {NFL: slate() if games is None else games}, NOW, offered=offered
    )
    return recommendation


def test_a_promotion_bets_only_in_the_markets_on_the_pennsylvania_list() -> None:
    offered = listed(("fanduel", NFL, "spreads"), ("draftkings", NFL, "spreads"))

    found = checked(promotion("profit_boost", boost=50, max_stake=25), offered)
    unchecked = one(promotion("profit_boost", boost=50, max_stake=25))

    # Without the list the boost goes on a moneyline; with it, on the spread.
    assert only_leg(unchecked).market == "h2h"
    assert only_leg(found).market == "spreads"
    assert found.hedged is not None
    assert found.hedged.hedge_leg is not None
    assert found.hedged.hedge_leg.market == "spreads"
    assert found.remarks == (
        "Left out, because your Pennsylvania markets list does not have them at FanDuel: "
        "h2h, totals.",
    )
    assert found.no_hedge is None


def test_a_promotion_with_none_of_its_markets_on_the_list_is_not_played() -> None:
    offered = listed(("draftkings", NFL, "h2h"))

    found = checked(promotion("bonus_bet", amount=25, markets=["h2h", "totals"]), offered)

    assert found.unhedged is None
    assert found.hedged is None
    assert found.remarks == (
        "None of its markets is on your Pennsylvania markets list at FanDuel for "
        "americanfootball_nfl: h2h, totals. Add one to pa-markets.toml once you have seen "
        "it offered there in Pennsylvania.",
    )


def test_a_promotion_that_fits_no_listed_market_says_both() -> None:
    offered = listed(("fanduel", NFL, "h2h"))

    found = checked(promotion("bonus_bet", amount=25, min_odds=1000), offered)

    assert found.unhedged is None
    assert found.remarks == (
        optimizer.NO_FIT,
        "Left out, because your Pennsylvania markets list does not have them at FanDuel: "
        "spreads, totals.",
    )


def test_no_hedge_when_the_list_has_none_of_the_markets_at_the_other_book() -> None:
    found = checked(promotion("bonus_bet", amount=25), listed(("fanduel", NFL, "h2h")))

    assert found.unhedged is not None
    assert found.hedged is None
    assert found.no_hedge == (
        "No hedge: your Pennsylvania markets list has none of these markets at DraftKings."
    )


def test_no_hedge_when_the_other_book_s_listed_markets_have_no_matching_line() -> None:
    games = [
        event(
            book("fanduel", moneyline(-250, 205), spread(-110, -110, -3.5)),
            book("draftkings", moneyline(-245, 200), spread(-110, -110, -4.0)),
        )
    ]
    offered = listed(
        ("fanduel", NFL, "h2h"), ("fanduel", NFL, "spreads"), ("draftkings", NFL, "spreads")
    )

    found = checked(promotion("bonus_bet", amount=25, markets=["h2h", "spreads"]), offered, games)

    assert found.hedged is None
    assert found.no_hedge == (
        "No hedge: DraftKings does not price the other side of a bet that fits, in the "
        "markets your Pennsylvania markets list has for it there."
    )
    # With every market on the list there is a hedge, on the moneyline.
    assert one(promotion("bonus_bet", amount=25, markets=["h2h", "spreads"]), games).hedged


def test_a_promotion_over_several_sports_names_the_sport_of_each_market_left_out() -> None:
    entry = promotion(
        "bonus_bet", amount=25, sport=["mma_mixed_martial_arts", "boxing_boxing"], markets=["h2h"]
    )
    offered = listed(("fanduel", "mma_mixed_martial_arts", "h2h"))

    (found,) = recommend([entry], {}, NOW, offered=offered)

    assert found.remarks == (
        optimizer.NO_FIT,
        "Left out, because your Pennsylvania markets list does not have them at FanDuel: "
        "h2h for boxing_boxing.",
    )


def test_a_parlay_takes_its_legs_from_the_listed_markets_only() -> None:
    offered = listed(("fanduel", NFL, "spreads"), ("fanduel", NFL, "totals"))
    games = [
        event(
            book("fanduel", moneyline(-110, -110), spread(-110, -110), total(-110, -110)),
            book("draftkings", moneyline(-110, -110), spread(-110, -110), total(-110, -110)),
            event_id=f"game-{number}",
        )
        for number in range(1, 4)
    ]

    found = checked(promotion("parlay_boost", boost=25, legs=3, max_stake=10), offered, games)

    assert found.unhedged is not None
    assert {leg.market for leg in found.unhedged.legs} <= {"spreads", "totals"}
    assert found.remarks == (
        "Left out, because your Pennsylvania markets list does not have them at FanDuel: h2h.",
    )


def test_a_boosted_price_whose_market_is_off_the_list_is_not_valued() -> None:
    game = event(
        book("draftkings", points("Star Scorer", 29.5, -120, -106)),
        book("fanduel", points("Star Scorer", 29.5, -118, -108)),
    )

    found = checked(boosted(), listed(("fanduel", NFL, "player_points")), [game])

    assert found.unhedged is None
    assert found.remarks == (
        "Its market is not on your Pennsylvania markets list at DraftKings for "
        "americanfootball_nfl: player_points. Add it to pa-markets.toml once you have seen "
        "it offered there in Pennsylvania.",
    )


def test_a_boosted_price_is_not_hedged_in_a_market_off_the_list() -> None:
    game = event(
        book("draftkings", points("Star Scorer", 29.5, -120, -106)),
        book("fanduel", points("Star Scorer", 29.5, -118, -108)),
    )

    found = checked(boosted(), listed(("draftkings", NFL, "player_points")), [game])
    both = checked(
        boosted(),
        listed(("draftkings", NFL, "player_points"), ("fanduel", NFL, "player_points")),
        [game],
    )

    assert found.unhedged is not None
    assert found.hedged is None
    assert found.no_hedge == (
        "No hedge: your Pennsylvania markets list has none of these markets at FanDuel."
    )
    assert both.hedged is not None
    assert both.no_hedge is None


def test_a_side_in_a_market_off_the_list_is_not_said_to_be_missing() -> None:
    """The other book prices it, as far as the prices read go, so the words keep to the list."""
    clear = points("Star Scorer", 29.5, -105, -115)
    off_the_list = at_two(under_alone(29.5, -108, ALTERNATE_POINTS), "Under", 300)
    offered = listed(("draftkings", NFL, "player_points"), ("fanduel", NFL, "player_points"))

    def why(entry: AnyPromotion, *at_fanduel: Market) -> str | None:
        books = (book("draftkings", clear), book("fanduel", *at_fanduel), book("pinnacle", clear))
        found = checked(entry, offered, [event(*books)])
        assert found.unhedged is not None
        assert found.hedged is None
        return found.no_hedge

    terms: dict[str, Any] = {"markets": ["player_points"], "min_odds": -110}
    boost = promotion("profit_boost", book="draftkings", boost=50, max_stake=25, **terms)
    for entry in (boosted(market=BOTH_POINTS), boost):
        for side in (under_alone(29.5, -108, ALTERNATE_POINTS), off_the_list):
            assert why(entry, points("Star Scorer", 29.5, -112), side) == (
                "No hedge: FanDuel does not price the other side of a bet that fits, in the "
                "markets your Pennsylvania markets list has for it there."
            )
        # The report then says that FanDuel does not price it, which is so.
        assert why(entry, points("Star Scorer", 29.5, -112)) is None


def prop_boost(**settings: object) -> AnyPromotion:
    values: dict[str, object] = {
        "boost": 50,
        "max_stake": 25,
        "markets": ["player_points", "player_points_alternate"],
    }
    return promotion("profit_boost", **(values | settings))


def test_a_profit_boost_on_props_finds_the_prop_worth_the_most_under_the_boost() -> None:
    game = event(
        book(
            "fanduel",
            points("Star Scorer", 29.5, -110, -110),
            points("Bench Scorer", 9.5, -150, 120),
        ),
        book(
            "draftkings",
            points("Star Scorer", 29.5, -115, -105),
            points("Bench Scorer", 9.5, -140, 115),
        ),
        book("betmgm", points("Star Scorer", 29.5, -112, -108)),
    )

    found = one(prop_boost(), [game])

    # Under the boost the long side's extra winnings count for most: Bench Scorer's under.
    leg = only_leg(found)
    assert (leg.book, leg.market) == ("fanduel", "player_points")
    assert (leg.outcome.description, leg.outcome.name, leg.outcome.point) == (
        "Bench Scorer",
        "Under",
        9.5,
    )
    # The book count is the books that price both sides of the line: BetMGM does not.
    chance = fair([(-150, 120), (-140, 115)], 1)
    assert (leg.probability, leg.chance.books) == (pytest.approx(chance), 2)
    assert found.unhedged is not None
    assert found.unhedged.expected_value == pytest.approx(
        25 * (chance * (price(120) - 1) * 1.5 - (1 - chance))
    )
    assert found.remarks[-1] == (
        "Its player props (player_points, player_points_alternate) were priced in 1 of 1 "
        "game it covers."
    )


def test_a_profit_boost_values_an_alternate_prop_against_the_main_line_s_consensus() -> None:
    lone = points("Star Scorer", 24.5, -200, key="player_points_alternate")
    game = event(
        book("fanduel", lone),
        book(
            "draftkings",
            points("Star Scorer", 25.5, -110, -110),
            points("Star Scorer", 24.5, -180, key="player_points_alternate"),
        ),
    )
    # Only the alternate market is named, so the main line only lends its margin.
    found = one(prop_boost(markets=["player_points_alternate"], min_odds=-250), [game])

    leg = only_leg(found)
    assert (leg.market, leg.outcome.point) == ("player_points_alternate", 24.5)
    # FanDuel has no full line to take a margin from, so DraftKings's estimate is the chance.
    assert leg.chance.books == 1
    assert leg.chance.estimated == 1


def test_a_profit_boost_on_props_says_when_no_book_priced_them() -> None:
    found = one(prop_boost(markets=["h2h", "player_points"]))

    # The slate has only main markets, so the boost goes on one of those.
    assert only_leg(found).market == "h2h"
    assert (
        "No book read prices its player props (player_points) in the games it covers."
        in found.remarks
    )


def test_a_profit_boost_with_props_off_the_list_does_not_count_the_games_they_were_read_in() -> (
    None
):
    listed = PaMarkets(frozenset({("fanduel", NFL, "h2h"), ("draftkings", NFL, "h2h")}))

    (found,) = recommend(
        [prop_boost(markets=["h2h", "player_points"])], {NFL: slate()}, NOW, offered=listed
    )

    assert only_leg(found).market == "h2h"
    assert not any("player props" in remark for remark in found.remarks)
    assert any("player_points" in remark for remark in found.remarks)


def test_a_profit_boost_on_props_with_no_play_still_says_nothing_fits() -> None:
    game = event(book("fanduel", points("Star Scorer", 29.5, -110, -110)))

    found = one(prop_boost(markets=["player_points"], min_odds=500), [game])

    assert found.unhedged is None
    assert found.remarks == (
        optimizer.NO_FIT,
        "Its player props (player_points) were priced in 1 of 1 game it covers.",
    )


def test_a_parlay_s_shortest_odds_are_its_whole_price() -> None:
    # As in "total odds +300 or longer": each leg may be short, the parlay may not.
    entry = promotion("parlay_boost", boost=25, legs=2, max_stake=25, min_odds=300)

    unhedged = one(entry).unhedged

    assert unhedged is not None
    whole = valuation.parlay_price([leg.price for leg in unhedged.legs])
    assert whole >= price(300)
    assert unhedged.expected_value == pytest.approx(
        max(
            valuation.parlay_boost(
                25.0, [leg.price for leg in parlay], [leg.probability for leg in parlay], 0.25
            )
            for parlay in every_parlay(slate(), "fanduel", 2)
            if valuation.parlay_price([leg.price for leg in parlay]) >= price(300)
        )
    )


def test_a_boost_for_legs_or_more_tries_that_many_and_more() -> None:
    entry = promotion("parlay_boost", boost=60, min_legs=2, max_stake=25)

    recommendation = one(entry)

    # Two, three and four legs are tried, and the slate's three games make no parlay of four.
    assert [legs for legs, _ in recommendation.by_legs] == [2, 3, 4]
    assert recommendation.by_legs[2] == (4, None)
    by_brute_force = {
        legs: best_boost_by_brute_force(slate(), "fanduel", legs, 0.6) for legs in (2, 3)
    }
    for legs, value in recommendation.by_legs[:2]:
        assert value == pytest.approx(by_brute_force[legs])
    assert recommendation.unhedged is not None
    assert recommendation.unhedged.expected_value == pytest.approx(max(by_brute_force.values()))


def test_a_same_game_only_boost_recommends_no_parlay_across_games() -> None:
    entry = promotion("parlay_boost", boost=50, legs=2, max_stake=25, parlay_type="same_game")
    any_parlay = one(promotion("parlay_boost", boost=50, legs=2, max_stake=25))

    recommendation = one(entry)

    assert recommendation.unhedged is None
    assert any_parlay.unhedged is not None
    # It still lists the same-game parlays to look up, as a boost for any parlay does.
    assert recommendation.same_game
    assert recommendation.same_game == any_parlay.same_game
    assert recommendation.remarks == (optimizer.SAME_GAME_ONLY,)


def test_a_same_game_only_boost_with_none_to_list_says_so() -> None:
    # Without player props, same-game parlays are two legs or three, and this boost is for
    # four.
    entry = promotion("parlay_boost", boost=50, legs=4, max_stake=25, parlay_type="same_game")

    recommendation = one(entry)

    assert recommendation.unhedged is None
    assert recommendation.same_game == ()
    assert recommendation.remarks == (optimizer.NO_SAME_GAME,)


def test_the_line_for_none_to_list_names_the_longest_same_game_parlay() -> None:
    # It said "two or three legs" for a while after five were added.
    assert same_game.MOST_LEGS == 5
    assert "or in the NFL up to five with player props" in optimizer.NO_SAME_GAME


def test_a_boost_for_parlays_across_games_lists_no_same_game_parlays() -> None:
    entry = promotion("parlay_boost", boost=50, legs=2, max_stake=25, parlay_type="across_games")

    recommendation = one(entry)

    assert recommendation.unhedged is not None
    assert len({leg.event.event_id for leg in recommendation.unhedged.legs}) == 2
    assert recommendation.same_game == ()


NBA = "basketball_nba"
NHL = "icehockey_nhl"
NOT_FOR_THE_NHL = (
    "The tool lists no same-game parlays for the NHL: the links between a same-game parlay's "
    "legs were measured only for the NFL, college football, the NBA and college basketball."
)


def in_sport(sport: str, entry: AnyPromotion) -> Recommendation:
    """The promotion's recommendation on the slate, played as games of another sport."""
    games = [replace(game, sport=sport) for game in slate()]
    (recommendation,) = recommend([entry], {sport: games}, NOW)
    return recommendation


def test_a_same_game_only_boost_in_another_sport_says_its_links_were_not_measured() -> None:
    entry = promotion(
        "parlay_boost", boost=25, min_legs=3, max_stake=25, parlay_type="same_game", sport=NHL
    )

    recommendation = in_sport(NHL, entry)

    assert recommendation.unhedged is None
    assert recommendation.same_game == ()
    # In place of the line that says none fits, which was not why. It names the sports
    # measured, so it must change with them.
    assert sorted(same_game.MEASURED_SPORTS) == sorted([NFL, NCAAF, NBA, NCAAB])
    alone = (
        "It is for same-game parlays alone, and the tool lists none for the NHL: the links "
        "between a same-game parlay's legs were measured only for the NFL, college football, "
        "the NBA and college basketball."
    )
    assert recommendation.remarks == (alone,)


def test_the_line_for_another_sport_replaces_only_the_one_that_says_none_fits() -> None:
    entry = promotion(
        "parlay_boost", boost=25, min_legs=3, max_stake=25, parlay_type="same_game", sport=NHL
    )
    # A remark beside "none fits", as a later change might add, is kept after the new line.
    found = Recommendation(entry, remarks=(optimizer.NO_SAME_GAME, "Another remark."))

    said = optimizer._with_unmeasured(found).remarks

    assert optimizer.NO_SAME_GAME not in said
    assert said[0].startswith("It is for same-game parlays alone, and the tool lists none for")
    assert said[1:] == ("Another remark.",)


def test_a_boost_for_any_parlay_in_another_sport_says_why_it_lists_no_same_game_parlays() -> None:
    entry = promotion("parlay_boost", boost=50, legs=2, max_stake=25, sport=NHL)

    recommendation = in_sport(NHL, entry)

    # The parlay across games is still recommended.
    assert recommendation.unhedged is not None
    assert recommendation.same_game == ()
    assert recommendation.remarks == (NOT_FOR_THE_NHL,)


def test_a_boost_in_another_sport_with_no_play_still_says_none_fits() -> None:
    # The slate's three games make no parlay of four.
    entry = promotion("parlay_boost", boost=50, legs=4, max_stake=25, sport=NHL)

    recommendation = in_sport(NHL, entry)

    assert recommendation.unhedged is None
    assert recommendation.remarks == (optimizer.NO_FIT, NOT_FOR_THE_NHL)


@pytest.mark.parametrize("sport", [NFL, NBA])
@pytest.mark.parametrize("legs", [{"legs": 2}, {"min_legs": 2}], ids=["fixed", "or more"])
def test_a_parlay_boost_with_one_game_says_only_its_same_game_parlays_fit(
    sport: str, legs: dict[str, int]
) -> None:
    entry = promotion("parlay_boost", boost=50, max_stake=25, sport=sport, **legs)
    game = replace(slate()[0], sport=sport)

    (found,) = recommend([entry], {sport: [game]}, NOW)

    # One game makes no parlay across games, and "no market fits" would be wrong.
    assert found.unhedged is None
    assert found.same_game
    assert found.remarks == (optimizer.ONLY_SAME_GAME,)


def test_what_else_is_said_follows_that_only_the_same_game_parlays_fit() -> None:
    entry = promotion("parlay_boost", boost=50, max_stake=25, legs=2, sport=[NFL, NHL])

    found = recommend([entry], {NFL: [slate()[0]]}, NOW)[0]

    assert found.same_game
    assert found.remarks == (optimizer.ONLY_SAME_GAME, NOT_FOR_THE_NHL)


def test_a_parlay_boost_with_no_game_says_nothing_fits() -> None:
    entry = promotion("parlay_boost", boost=50, max_stake=25, legs=2, sport=[NFL, NHL])

    found = recommend([entry], {}, NOW)[0]

    assert found.same_game == ()
    assert found.remarks == (optimizer.NO_FIT, NOT_FOR_THE_NHL)


def test_a_boost_for_parlays_across_games_in_another_sport_says_nothing_of_same_game() -> None:
    entry = promotion(
        "parlay_boost", boost=50, legs=2, max_stake=25, parlay_type="across_games", sport=NHL
    )

    recommendation = in_sport(NHL, entry)

    assert recommendation.unhedged is not None
    assert recommendation.remarks == ()


def test_a_same_game_boost_names_each_of_its_sports_not_measured() -> None:
    sports = [NFL, NHL, "baseball_mlb", "soccer_epl"]
    entry = promotion(
        "parlay_boost", boost=50, legs=2, max_stake=25, parlay_type="same_game", sport=sports
    )
    nhl = [replace(game, sport=NHL, event_id=f"nhl-{game.event_id}") for game in slate()]

    (recommendation,) = recommend([entry], {NFL: slate(), NHL: nhl}, NOW)

    # The NFL's are listed, and only theirs.
    assert recommendation.same_game
    assert {parlay.event.sport for parlay in recommendation.same_game} == {NFL}
    # A sport without a name of its own is named by its key.
    named = (
        "The tool lists no same-game parlays for the NHL, MLB and soccer_epl: the links "
        "between a same-game parlay's legs were measured only for the NFL, college football, "
        "the NBA and college basketball."
    )
    assert recommendation.remarks == (optimizer.SAME_GAME_ONLY, named)


def test_a_profit_boost_that_takes_parlays_weighs_them_against_singles() -> None:
    # A boost this large pays for a parlay's extra margin.
    entry = promotion("profit_boost", boost=100, max_stake=10, parlays=True)
    single = one(promotion("profit_boost", boost=100, max_stake=10))

    recommendation = one(entry)

    assert [legs for legs, _ in recommendation.by_legs] == [1, 2, 3, 4]
    assert single.unhedged is not None
    assert recommendation.by_legs[0] == (1, pytest.approx(single.unhedged.expected_value))
    unhedged = recommendation.unhedged
    assert unhedged is not None
    assert len(unhedged.legs) > 1
    assert unhedged.expected_value == pytest.approx(
        max(value for _, value in recommendation.by_legs if value is not None)
    )
    assert unhedged.expected_value > single.unhedged.expected_value
    # The hedge is on the best single, since a parlay gets none.
    assert recommendation.hedged == single.hedged
    assert recommendation.same_game


def test_a_profit_boost_that_takes_parlays_keeps_a_better_single() -> None:
    entry = promotion("profit_boost", boost=5, max_stake=10, parlays=True)
    single = one(promotion("profit_boost", boost=5, max_stake=10))

    recommendation = one(entry)

    assert recommendation.unhedged == single.unhedged
    assert recommendation.by_legs[0][0] == 1


def test_a_profit_boost_for_a_single_or_a_same_game_parlay_tries_no_parlay_across_games() -> None:
    entry = promotion(
        "profit_boost", boost=100, max_stake=10, parlays=True, parlay_type="same_game"
    )
    single = one(promotion("profit_boost", boost=100, max_stake=10))

    recommendation = one(entry)

    assert recommendation.unhedged == single.unhedged
    assert recommendation.by_legs == ()
    assert recommendation.same_game


@pytest.mark.parametrize("parlay_type", ["any", "same_game"])
def test_a_profit_boost_with_parlays_in_another_sport_says_why_none_is_same_game(
    parlay_type: str,
) -> None:
    entry = promotion(
        "profit_boost",
        boost=100,
        max_stake=10,
        parlays=True,
        parlay_type=parlay_type,
        sport=NHL,
    )

    recommendation = in_sport(NHL, entry)

    # It still takes a single, so it is not for same-game parlays alone.
    assert recommendation.unhedged is not None
    assert recommendation.same_game == ()
    assert recommendation.remarks[-1] == NOT_FOR_THE_NHL


def test_a_profit_boost_with_no_parlays_in_another_sport_says_nothing_of_them() -> None:
    entry = promotion("profit_boost", boost=100, max_stake=10, sport=NHL)

    recommendation = in_sport(NHL, entry)

    assert recommendation.unhedged is not None
    assert not any("same-game" in remark for remark in recommendation.remarks)


def test_a_profit_boost_with_parlays_holds_the_whole_parlay_to_its_odds() -> None:
    entry = promotion("profit_boost", boost=100, max_stake=10, parlays=True, max_odds=150)

    recommendation = one(entry)

    assert recommendation.unhedged is not None
    whole = valuation.parlay_price([leg.price for leg in recommendation.unhedged.legs])
    assert whole <= price(150)


NOT_VALUED_FOR_THE_NFL = (
    "The tool values no Early Win for the NFL: how often a team that goes up by a margin still "
    "loses was measured only for the NBA."
)


def early_win_value(leg: Leg, margin: int, stake: float) -> float:
    """What an Early Win bet on `leg` is worth, worked out here from the measured figure."""
    extra = early_win.lead_and_lose(leg.probability, margin)
    paid = leg.probability + extra
    return stake * (paid * (leg.price - 1.0) - (1.0 - paid))


def nba_legs() -> list[Leg]:
    """Every moneyline FanDuel prices on the slate, played as NBA games."""
    games = [replace(game, sport=NBA) for game in slate()]
    entry = promotion("early_win", margin=10, max_stake=25)
    return optimizer._legs(entry, games, fair_chances(games, "power"))


def test_an_early_win_goes_on_the_nba_moneyline_its_lead_is_worth_most_on() -> None:
    entry = promotion("early_win", margin=10, max_stake=25)

    recommendation = in_sport(NBA, entry)

    best = max(nba_legs(), key=lambda leg: early_win_value(leg, 10, 25.0))
    unhedged = recommendation.unhedged
    assert unhedged is not None
    (leg,) = unhedged.legs
    assert (leg.event.event_id, leg.outcome.name, leg.book) == (
        best.event.event_id,
        best.outcome.name,
        "fanduel",
    )
    assert unhedged.stake == 25.0
    assert unhedged.expected_value == pytest.approx(early_win_value(leg, 10, 25.0))
    # Leading and losing adds to the moneyline's own value.
    plain = 25.0 * (leg.probability * leg.price - 1.0)
    assert unhedged.expected_value > plain
    assert optimizer.lead_and_lose(entry, leg) == early_win.lead_and_lose(leg.probability, 10)
    assert recommendation.remarks == ()


def test_a_smaller_lead_is_worth_more() -> None:
    ten = in_sport(NBA, promotion("early_win", margin=10, max_stake=25)).unhedged
    five = in_sport(NBA, promotion("early_win", margin=5, max_stake=25)).unhedged
    twenty = in_sport(NBA, promotion("early_win", margin=20, max_stake=25)).unhedged

    assert ten is not None
    assert five is not None
    assert twenty is not None
    assert five.expected_value > ten.expected_value > twenty.expected_value


def test_an_early_win_is_hedged_on_the_other_team_at_the_other_book() -> None:
    entry = promotion("early_win", margin=10, max_stake=25)

    hedged = in_sport(NBA, entry).hedged

    assert hedged is not None
    assert hedged.hedge is not None
    assert hedged.hedge_leg is not None
    (leg,) = hedged.legs
    assert hedged.hedge_leg.book == "draftkings"
    assert hedged.hedge_leg.event.event_id == leg.event.event_id
    assert hedged.hedge_leg.outcome.name != leg.outcome.name
    assert hedged.hedge == valuation.early_win(25.0, leg.price).hedge(hedged.hedge_leg.price)
    extra = early_win.lead_and_lose(leg.probability, 10)
    assert hedged.expected_value == pytest.approx(
        valuation.early_win_hedged(hedged.hedge, hedged.hedge_leg.price, leg.probability, extra)
    )
    # Ranked by what it is worth, since every hedge locks in about the same: a little less
    # than nothing.
    others = []
    for each in nba_legs():
        hedge_leg = optimizer._hedge_leg(entry, each)
        assert hedge_leg is not None
        hedge = valuation.early_win(25.0, each.price).hedge(hedge_leg.price)
        chance = early_win.lead_and_lose(each.probability, 10)
        others.append(valuation.early_win_hedged(hedge, hedge_leg.price, each.probability, chance))
    assert hedged.expected_value == pytest.approx(max(others))


def test_an_early_win_keeps_its_odds_limits() -> None:
    entry = promotion("early_win", margin=10, max_stake=25, min_odds=-200, max_odds=150)

    leg = only_leg(in_sport(NBA, entry))

    assert price(-200) <= leg.price <= price(150)


def test_a_moneyline_outside_the_chances_measured_is_left_out() -> None:
    # A long shot's fair chance is under 6%, and the favourite's over 94%.
    lopsided = event(
        book("fanduel", moneyline(-5000, 2000)),
        book("draftkings", moneyline(-4500, 1800)),
        sport=NBA,
    )
    entry = promotion("early_win", margin=10, max_stake=25)

    (alone,) = recommend([entry], {NBA: [lopsided]}, NOW)
    games = [replace(game, sport=NBA) for game in slate()]
    (beside,) = recommend([entry], {NBA: [*games, replace(lopsided, event_id="game-4")]}, NOW)

    assert alone.unhedged is None
    assert alone.hedged is None
    assert alone.remarks == (optimizer.NO_FIT, optimizer.EARLY_WIN_OUT_OF_RANGE)
    assert "under 6% or over 94%" in optimizer.EARLY_WIN_OUT_OF_RANGE
    assert beside.unhedged is not None
    assert beside.unhedged.legs[0].event.event_id != "game-4"
    assert beside.remarks == (optimizer.EARLY_WIN_OUT_OF_RANGE,)


def test_an_early_win_on_a_long_underdog_leaves_its_warning_to_the_play() -> None:
    long_shot = event(
        book("fanduel", moneyline(-650, 480)),
        book("draftkings", moneyline(-600, 450)),
        sport=NBA,
    )
    entry = promotion("early_win", margin=10, max_stake=25, min_odds=300)

    (recommendation,) = recommend([entry], {NBA: [long_shot]}, NOW)

    # The report says beside each play on a long underdog that its figure may be high, as
    # the hedge can be on another bet than the best play: a remark would sit under the best.
    leg = only_leg(recommendation)
    assert leg.probability < early_win.LONG_UNDERDOG
    assert recommendation.remarks == ()


def test_an_early_win_in_a_sport_not_measured_says_so_and_reads_nothing() -> None:
    entry = promotion("early_win", margin=10, max_stake=25, sport=NFL)

    # Even with the NFL's prices at hand, and its markets on the list, none is valued.
    listed = PaMarkets(frozenset({("fanduel", NFL, "h2h"), ("draftkings", NFL, "h2h")}))
    (recommendation,) = recommend([entry], {NFL: slate()}, NOW, offered=listed)

    assert recommendation.unhedged is None
    assert recommendation.hedged is None
    assert recommendation.remarks == (NOT_VALUED_FOR_THE_NFL,)


def test_an_early_win_for_the_nba_and_another_sport_names_the_other() -> None:
    entry = promotion("early_win", margin=10, max_stake=25, sport=[NBA, NFL, "icehockey_nhl"])
    games = [replace(game, sport=NBA, event_id=f"nba-{game.event_id}") for game in slate()]

    (recommendation,) = recommend([entry], {NFL: slate(), NBA: games}, NOW)
    (no_games,) = recommend([entry], {NFL: slate()}, NOW)

    assert recommendation.unhedged is not None
    assert recommendation.unhedged.legs[0].event.sport == NBA
    said = (
        "The tool values no Early Win for the NFL and the NHL: how often a team that goes up "
        "by a margin still loses was measured only for the NBA."
    )
    assert recommendation.remarks == (said,)
    # With no NBA game, none fits, and the line follows.
    assert no_games.unhedged is None
    assert no_games.remarks == (optimizer.NO_FIT, said)


def test_an_early_win_whose_moneylines_are_not_on_the_list() -> None:
    nba_only = promotion("early_win", margin=10, max_stake=25)
    with_football = promotion("early_win", margin=10, max_stake=25, sport=[NBA, NFL])
    games = [replace(game, sport=NBA) for game in slate()]
    # The NFL's are listed, but they are not what it is valued on.
    listed = PaMarkets(frozenset({("fanduel", NFL, "h2h")}))

    alone, beside = recommend([nba_only, with_football], {NBA: games}, NOW, offered=listed)

    none_listed = (
        "None of its markets is on your Pennsylvania markets list at FanDuel for "
        "basketball_nba: h2h. Add one to pa-markets.toml once you have seen it offered there "
        "in Pennsylvania."
    )
    assert alone.remarks == (none_listed,)
    assert beside.remarks == (none_listed, NOT_VALUED_FOR_THE_NFL)


def test_an_early_win_with_no_hedge_on_the_list_says_why() -> None:
    entry = promotion("early_win", margin=10, max_stake=25)
    games = [replace(game, sport=NBA) for game in slate()]
    listed = PaMarkets(frozenset({("fanduel", NBA, "h2h")}))

    (recommendation,) = recommend([entry], {NBA: games}, NOW, offered=listed)

    assert recommendation.unhedged is not None
    assert recommendation.hedged is None
    assert recommendation.no_hedge is not None
    assert recommendation.no_hedge.startswith("No hedge:")


def test_why_an_early_win_has_no_hedge_counts_only_the_sports_it_is_valued_in() -> None:
    entry = promotion("early_win", margin=10, max_stake=25, sport=[NBA, NFL])
    games = [replace(game, sport=NBA) for game in slate()]
    # DraftKings has the NFL's moneylines on the list, but not the NBA's, the only ones
    # an Early Win is played on.
    listed = PaMarkets(
        frozenset({("fanduel", NBA, "h2h"), ("fanduel", NFL, "h2h"), ("draftkings", NFL, "h2h")})
    )

    (recommendation,) = recommend([entry], {NBA: games, NFL: slate()}, NOW, offered=listed)

    assert recommendation.unhedged is not None
    assert recommendation.hedged is None
    assert recommendation.no_hedge == (
        "No hedge: your Pennsylvania markets list has none of these markets at DraftKings."
    )


@pytest.mark.parametrize(
    ("decimal", "offered"),
    [
        # +100,000 and -100,000 themselves, which the bet log takes.
        (1001.0, True),
        (1.001, True),
        # Past them, which it refuses as a typo, so the optimizer offers no such bet.
        (1001.5, False),
        (1.0009, False),
        (1.91, True),
    ],
)
def test_a_bet_is_offered_only_at_odds_the_bet_log_takes(decimal: float, offered: bool) -> None:
    assert loggable(decimal) is offered


def test_a_leg_past_the_odds_the_bet_log_takes_is_not_offered() -> None:
    # The only side long enough for a bonus bet is past +100,000, and the other past -100,000.
    long_shot = event(
        book("fanduel", moneyline(-150_000, 150_000)),
        book("draftkings", moneyline(-140_000, 140_000)),
    )

    found = one(promotion("bonus_bet", amount=25), [long_shot])
    with_a_game_it_takes = one(promotion("bonus_bet", amount=25), [long_shot, *slate()])

    assert (found.unhedged, found.hedged) == (None, None)
    assert not found.worth_using
    leg = only_leg(with_a_game_it_takes)
    assert (leg.event.event_id, leg.price) == ("game-3", price(310))


def test_a_hedge_past_the_odds_the_bet_log_takes_is_not_offered() -> None:
    # The bet can only be the +900. The other book's only price for the other side is past
    # -100,000, which the bet log would refuse once the hedge was placed.
    game = event(
        book("fanduel", moneyline(-1_200, 900)),
        book("draftkings", moneyline(-150_000, 5_000)),
    )

    found = one(promotion("bonus_bet", amount=25, min_odds=500), [game])

    assert only_leg(found).price == price(900)
    assert found.hedged is None
    assert found.no_hedge == (
        "No hedge: DraftKings shows the other side of the best single bet at odds past -100,000 or "
        "+100,000, the longest the bet log takes."
    )


def test_a_boosted_price_past_the_odds_the_bet_log_takes_is_not_recommended() -> None:
    game = event(
        book("draftkings", points("Star Scorer", 29.5, -120, -106)),
        book("fanduel", points("Star Scorer", 29.5, -118, -108)),
    )

    for odds, said in ((150_000, "+150,000"), (-150_000, "-150,000")):
        found = one(boosted(odds=odds), [game])

        assert (found.unhedged, found.hedged) == (None, None)
        assert found.remarks == (optimizer.BOOST_PAST_THE_LOG.format(odds=said),)
    # At the limit itself it is still recommended.
    assert one(boosted(odds=100_000), [game]).unhedged is not None


def test_a_boosted_price_s_hedge_past_the_odds_the_bet_log_takes_is_not_offered() -> None:
    game = event(
        book("draftkings", points("Star Scorer", 29.5, -120, -106)),
        book("fanduel", points("Star Scorer", 29.5, 5_000, -150_000)),
    )

    found = one(boosted(), [game])

    assert found.unhedged is not None
    assert found.hedged is None
    assert found.no_hedge is not None
    assert "past -100,000 or +100,000" in found.no_hedge


def long_games() -> list[Event]:
    """Three games whose every side pays +5,000, so any parlay of two of them pays more than
    +100,000."""
    return [
        event(
            book("fanduel", moneyline(5_000, 5_000)),
            book("draftkings", moneyline(5_000, 5_000)),
            event_id=f"long-{number}",
        )
        for number in range(3)
    ]


def test_a_parlay_boost_whose_every_parlay_is_past_the_odds_the_bet_log_takes_says_so() -> None:
    fixed = one(promotion("parlay_boost", boost=30, legs=2, max_stake=10), long_games())
    growing = one(
        promotion("parlay_boost", boost_by_legs={2: 5, 3: 60}, max_stake=25), long_games()
    )

    assert fixed.unhedged is None
    assert fixed.remarks == (optimizer.TOO_LONG_TO_LOG.format(legs=2),)
    # A boost that grows with the legs says so of its fewest, the shortest parlay it takes.
    assert growing.unhedged is None
    assert growing.remarks == (optimizer.TOO_LONG_TO_LOG.format(legs=2),)
