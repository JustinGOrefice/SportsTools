"""Promotions on a game's alternate spreads and totals.

Every price here is made up.
"""

from datetime import timedelta

import pytest

from sportstools.odds.maths import fair_probabilities
from sportstools.odds.models import Event, Market, Outcome
from sportstools.odds.pa_markets import PaMarkets
from sportstools.odds.the_odds_api import NFL
from sportstools.promos import optimizer
from sportstools.promos.legs import Leg
from sportstools.promos.models import AnyPromotion, BonusBet, NoSweat, ProfitBoost
from sportstools.promos.optimizer import Recommendation, position, recommend
from tests.markets import EVERYTHING
from tests.promos.builders import (
    KICKOFF,
    NOW,
    UPDATED,
    alternate_spreads,
    alternate_totals,
    book,
    event,
    points,
    price,
    promotion,
    spread,
    total,
)

NHL = "icehockey_nhl"
ALTERNATES = ["alternate_spreads", "alternate_totals"]


def boost(**settings: object) -> AnyPromotion:
    values: dict[str, object] = {
        "boost": 50,
        "max_stake": 25,
        "markets": ["totals", "alternate_totals"],
    }
    return promotion("profit_boost", **(values | settings))


def one(
    entry: AnyPromotion, games: list[Event], offered: PaMarkets | None = None
) -> Recommendation:
    (found,) = recommend([entry], {entry.sports[0]: games}, NOW, offered=offered)
    return found


def only_leg(found: Recommendation) -> Leg:
    assert found.unhedged is not None
    (leg,) = found.unhedged.legs
    return leg


def hedge_leg(found: Recommendation) -> Leg:
    assert found.hedged is not None
    assert found.hedged.hedge_leg is not None
    return found.hedged.hedge_leg


def power(over: float, under: float) -> tuple[float, float]:
    """One book's fair chances of a line's two sides, from American prices."""
    first, second = fair_probabilities([price(over), price(under)], "power")
    return first, second


# Each book's totals: the number, the over and the under, in American odds. The first line
# of each book is its main total, and the rest are its alternates.
LINES: dict[str, list[tuple[float, float, float]]] = {
    "fanduel": [(44.5, -110, -110), (40.5, -250, 195), (48.5, 155, -185), (52.5, 300, -400)],
    "draftkings": [(44.5, -108, -112), (40.5, -245, 190), (48.5, 150, -180), (52.5, 290, -390)],
    # Pinnacle's main total is FanDuel's alternate at 48.5.
    "pinnacle": [(48.5, 145, -165), (44.5, -105, -115), (52.5, 280, -370)],
}


def slate_of_totals() -> Event:
    books = []
    for key, lines in LINES.items():
        (point, over, under), *rest = lines
        books.append(book(key, total(over, under, point), alternate_totals(*rest)))
    return event(*books)


def consensus(point: float, side: int) -> tuple[float, int]:
    """The fair chance of one side of a total at `point`, averaged over every book that
    shows the line in either market, and how many do."""
    each = [
        power(over, under)[side]
        for lines in LINES.values()
        for number, over, under in lines
        if number == point
    ]
    return sum(each) / len(each), len(each)


def test_a_profit_boost_weighs_every_alternate_total_against_the_main_line() -> None:
    entry = boost()
    assert isinstance(entry, ProfitBoost)

    found = one(entry, [slate_of_totals()])

    # The oracle: each of FanDuel's outcomes, valued at the consensus of its line.
    values = {}
    for point, over, under in LINES["fanduel"]:
        for side, american in enumerate((over, under)):
            chance, _ = consensus(point, side)
            values[(point, side)] = position(entry, price(american)).expected_value(chance)
    best_point, best_side = max(values, key=values.__getitem__)
    leg = only_leg(found)
    assert (leg.outcome.point, leg.outcome.name) == (best_point, ("Over", "Under")[best_side])
    # The over at 48.5 is one of FanDuel's alternates, and Pinnacle's main total: its line is
    # counted at all three books, each by the market it shows the line in.
    assert (leg.market, leg.outcome.name, leg.outcome.point) == ("alternate_totals", "Over", 48.5)
    chance, books = consensus(48.5, 0)
    assert (leg.probability, leg.chance.books, leg.chance.estimated) == (
        pytest.approx(chance),
        3,
        0,
    )
    assert books == 3
    assert found.unhedged is not None
    assert found.unhedged.expected_value == pytest.approx(values[(48.5, 0)])
    # The longest price, the over at 52.5, was weighed and gives the book more.
    assert values[(52.5, 0)] < values[(48.5, 0)]


@pytest.mark.parametrize(
    ("kind", "size"), [("bonus_bet", {"amount": 50}), ("no_sweat", {"max_stake": 50})]
)
def test_a_bet_worth_most_at_long_odds_finds_them_among_the_alternate_lines(
    kind: str, size: dict[str, int]
) -> None:
    entry = promotion(kind, **size, markets=["totals", "alternate_totals"])
    main_only = promotion(kind, **size, markets=["totals"])
    assert isinstance(entry, BonusBet | NoSweat)

    found = one(entry, [slate_of_totals()])
    before = one(main_only, [slate_of_totals()])

    # The oracle: each of FanDuel's outcomes, valued at the consensus of its line.
    values = {
        (point, side): position(entry, price(american)).expected_value(consensus(point, side)[0])
        for point, over, under in LINES["fanduel"]
        for side, american in enumerate((over, under))
    }
    leg = only_leg(found)
    assert (leg.market, leg.outcome.name, leg.outcome.point) == ("alternate_totals", "Over", 52.5)
    assert max(values, key=values.__getitem__) == (52.5, 0)
    assert found.unhedged is not None
    assert before.unhedged is not None
    assert found.unhedged.expected_value == pytest.approx(values[(52.5, 0)])
    assert found.unhedged.expected_value > before.unhedged.expected_value
    # It is hedged on the other side of the same line, and the report says what was read.
    assert found.hedged is not None
    assert before.hedged is not None
    (hedged,) = found.hedged.legs
    hedge = hedge_leg(found)
    assert (hedge.book, hedge.outcome.point) == ("draftkings", hedged.outcome.point)
    assert hedge.outcome.name != hedged.outcome.name
    assert found.hedged.hedge is not None
    assert before.hedged.hedge is not None
    assert found.hedged.hedge.guaranteed > before.hedged.hedge.guaranteed
    assert found.remarks == (
        "Its alternate lines (alternate_totals) were priced in 1 of 1 game it covers.",
    )
    # Left unnamed, they are not used though another promotion's read brought them.
    assert only_leg(before).market == "totals"
    assert before.remarks == ()


def test_the_main_line_keeps_its_own_consensus_beside_the_alternates() -> None:
    # Only the main total fits these odds, and Pinnacle has its number among the alternates.
    found = one(boost(min_odds=-115, max_odds=-105), [slate_of_totals()])

    leg = only_leg(found)
    assert (leg.market, leg.outcome.point) == ("totals", 44.5)
    chance, books = consensus(44.5, ("Over", "Under").index(leg.outcome.name))
    assert (leg.probability, leg.chance.books) == (pytest.approx(chance), books)
    assert books == 3


def test_an_alternate_line_is_hedged_on_the_other_book_s_main_line() -> None:
    game = event(
        book("fanduel", total(-110, -110, 44.5), alternate_totals((47.5, 120, -145))),
        # DraftKings's main total is the number FanDuel has as an alternate.
        book("draftkings", total(-105, -115, 47.5)),
    )

    found = one(boost(markets=["alternate_totals"]), [game])

    assert found.hedged is not None
    (leg,) = found.hedged.legs
    assert (leg.market, leg.outcome.point) == ("alternate_totals", 47.5)
    hedge = hedge_leg(found)
    assert (hedge.book, hedge.market, hedge.outcome.point) == ("draftkings", "totals", 47.5)
    assert hedge.outcome.name == ("Under" if leg.outcome.name == "Over" else "Over")
    assert hedge.probability == pytest.approx(1 - leg.probability)


def test_a_line_the_bet_s_book_shows_one_side_of_is_hedged_where_the_other_shows_it_in_full() -> (
    None
):
    game = event(
        # FanDuel shows the over at 52.5 alone, beside its main line.
        book("fanduel", total(-110, -110, 44.5), alternate_totals((52.5, 310, None))),
        book("draftkings", total(-108, -112, 44.5), alternate_totals((52.5, 290, -390))),
    )

    found = one(boost(markets=["alternate_totals"]), [game])

    leg = only_leg(found)
    assert (leg.outcome.name, leg.outcome.point, leg.price) == ("Over", 52.5, price(310))
    # FanDuel's own price is too far from its one full line, at 44.5, to take that line's
    # margin out of it, so only DraftKings's line in full counts.
    assert (leg.chance.books, leg.chance.estimated) == (1, 0)
    assert leg.probability == pytest.approx(power(290, -390)[0])
    hedge = hedge_leg(found)
    assert (hedge.market, hedge.outcome.name, hedge.price) == (
        "alternate_totals",
        "Under",
        price(-390),
    )


def test_a_hedge_takes_the_other_book_s_longer_price_for_the_line() -> None:
    game = event(
        book("fanduel", alternate_totals((47.5, 120, -145))),
        # DraftKings shows 47.5 in both of its markets, the under longer among the alternates.
        book("draftkings", total(-110, -110, 47.5), alternate_totals((47.5, -115, -105))),
    )
    entry = boost(markets=["alternate_totals"], min_odds=100)

    found = one(entry, [game])

    hedge = hedge_leg(found)
    assert (hedge.market, hedge.outcome.name, hedge.price) == (
        "alternate_totals",
        "Under",
        price(-105),
    )
    # A market off the list at the other book is not hedged in.
    no_alternates = PaMarkets(
        frozenset(
            {
                ("fanduel", NFL, "alternate_totals"),
                ("draftkings", NFL, "totals"),
            }
        )
    )
    hedge = hedge_leg(one(entry, [game], no_alternates))
    assert (hedge.market, hedge.price) == ("totals", price(-110))


def test_an_alternate_spread_is_valued_and_hedged_team_by_team() -> None:
    game = event(
        book(
            "fanduel",
            spread(-110, -110, -3.5),
            alternate_spreads((-7.5, 165, -200), (-10.5, 250, -320)),
        ),
        book(
            "draftkings",
            spread(-108, -112, -3.5),
            alternate_spreads((-7.5, 155, -190), (-10.5, 240, -310)),
        ),
    )
    entry = boost(markets=["spreads", "alternate_spreads"])

    found = one(entry, [game])

    leg = only_leg(found)
    assert (leg.market, leg.outcome.name, leg.outcome.point) == (
        "alternate_spreads",
        "Home Team",
        -7.5,
    )
    # The home team's -7.5 is paired with the away team's +7.5 at each book.
    chance = (power(165, -200)[0] + power(155, -190)[0]) / 2
    assert (leg.probability, leg.chance.books) == (pytest.approx(chance), 2)
    hedge = hedge_leg(found)
    assert (hedge.book, hedge.outcome.name, hedge.outcome.point) == (
        "draftkings",
        "Away Team",
        7.5,
    )
    assert hedge.price == price(-190)


def test_a_boost_on_alternate_lines_says_what_was_read_for_them() -> None:
    priced = one(boost(), [slate_of_totals()])
    unpriced = one(boost(markets=["h2h", *ALTERNATES]), [event(book("fanduel", total(-110, -110)))])
    both = one(boost(markets=["totals", "alternate_totals", "player_points"]), [slate_of_totals()])

    assert priced.remarks[0] == (
        "Its alternate lines (alternate_totals) were priced in 1 of 1 game it covers."
    )
    assert unpriced.remarks[-1] == (
        "No book read prices its alternate lines (alternate_spreads, alternate_totals) in the "
        "games it covers."
    )
    assert both.remarks[0] == (
        "Its player props and alternate lines (alternate_totals, player_points) were priced in "
        "1 of 1 game it covers."
    )


def test_alternate_lines_go_in_parlays_across_games_but_not_in_same_game_ones() -> None:
    first = slate_of_totals()
    second = event(
        book("fanduel", alternate_totals((50.5, 200, -250))),
        book("draftkings", alternate_totals((50.5, 190, -240))),
        event_id="game-2",
        kickoff=KICKOFF + timedelta(hours=3),
    )
    entry = promotion(
        "parlay_boost", boost=50, legs=2, max_stake=25, markets=["totals", "alternate_totals"]
    )

    found = one(entry, [first, second])

    assert found.unhedged is not None
    assert {leg.market for leg in found.unhedged.legs} == {"alternate_totals"}
    left_out = (
        "Its alternate lines are left out of same-game parlays, which are built from each "
        "game's moneyline, main spread and main total: alternate_totals."
    )
    assert left_out in found.remarks
    # Nor is anything said about players: alternate lines have none.
    assert not any("Sleeper" in remark for remark in found.remarks)
    # A boost that lists no same-game parlays has nothing to say of them.
    across = promotion(
        "parlay_boost",
        boost=50,
        legs=2,
        max_stake=25,
        markets=["totals", "alternate_totals"],
        parlay_type="across_games",
    )
    hockey = promotion(
        "parlay_boost",
        boost=50,
        legs=2,
        max_stake=25,
        markets=["totals", "alternate_totals"],
        sport=NHL,
    )
    nhl_games = [game_in(NHL, first), game_in(NHL, second)]
    assert left_out not in one(across, [first, second]).remarks
    assert left_out not in one(hockey, nhl_games).remarks
    # A profit boost that takes parlays is told it too.
    either = promotion(
        "profit_boost", boost=50, max_stake=25, parlays=True, markets=["totals", "alternate_totals"]
    )
    assert left_out in one(either, [first, second]).remarks


def game_in(sport: str, game: Event) -> Event:
    return Event(
        game.event_id,
        sport,
        game.kickoff,
        game.home_team,
        game.away_team,
        game.fetched_at,
        game.books,
    )


def whole_spread(point: float = -3.0) -> list[Event]:
    """A game whose only alternate spread is on a whole number."""
    return [
        event(
            book("fanduel", alternate_spreads((point, 120, -145))),
            book("draftkings", alternate_spreads((point, -110, -110))),
        )
    ]


def test_a_play_on_a_whole_number_says_it_can_push() -> None:
    found = one(boost(markets=["alternate_spreads"]), whole_spread())

    assert only_leg(found).outcome.point in {-3.0, 3.0}
    assert optimizer.PUSH in found.remarks
    # The hedge is at the same number, so it pushes with the bet.
    assert found.hedged is not None
    assert optimizer.HEDGE_PUSH in found.remarks
    # Half a point off, nothing is said.
    half = one(boost(markets=["alternate_spreads"]), whole_spread(-3.5))
    assert optimizer.PUSH not in half.remarks
    assert optimizer.HEDGE_PUSH not in half.remarks


def test_a_parlay_with_a_leg_on_a_whole_number_says_the_leg_can_push() -> None:
    second = event(
        book("fanduel", total(-110, -110, 41.5)),
        book("draftkings", total(-112, -108, 41.5)),
        event_id="game-2",
    )
    entry = promotion(
        "parlay_boost", boost=50, legs=2, max_stake=25, markets=["totals", "alternate_spreads"]
    )

    found = one(entry, [*whole_spread(), second])

    assert found.unhedged is not None
    assert len(found.unhedged.legs) == 2
    assert optimizer.PARLAY_PUSH in found.remarks
    assert optimizer.PUSH not in found.remarks


def test_a_boosted_price_on_a_whole_number_says_it_can_push() -> None:
    entry = promotion(
        "boosted_price",
        odds=150,
        max_stake=25,
        games=["Home Team"],
        market="alternate_spreads",
        pick="Home Team",
        point=-3,
        kickoff_to=NOW + timedelta(days=7),
    )

    found = one(entry, whole_spread())

    assert found.unhedged is not None
    assert optimizer.PUSH in found.remarks


def test_a_market_off_the_list_is_not_read_for_alternate_lines() -> None:
    listed = PaMarkets(frozenset({("fanduel", NFL, "totals"), ("draftkings", NFL, "totals")}))

    found = one(boost(), [slate_of_totals()], listed)

    assert only_leg(found).market == "totals"
    assert found.remarks[-1] == (
        "Left out, because your Pennsylvania markets list does not have them at FanDuel: "
        "alternate_totals."
    )
    assert (
        one(boost(), [slate_of_totals()], EVERYTHING).remarks[0].startswith("Its alternate lines")
    )


def test_a_player_prop_is_still_hedged_in_its_own_family_only() -> None:
    # A player's over at 24.5 is not the game's total at 24.5.
    game = event(
        book("fanduel", points("Scorer", 24.5, 120, -145)),
        book("draftkings", Market("totals", UPDATED, (Outcome("Under", price(-110), 24.5),))),
    )

    found = one(boost(markets=["player_points"]), [game])

    assert found.hedged is None
