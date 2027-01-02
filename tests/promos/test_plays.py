"""The bets a promotion's report recommends, as the bet log takes them. Every game, player and
price here is made up."""

from collections.abc import Callable
from dataclasses import replace
from datetime import timedelta
from typing import Any

import pytest

from sportstools.bets.closing import Target, capture
from sportstools.bets.models import PARLAY, Bet
from sportstools.odds.consensus import alternates
from sportstools.odds.maths import decimal_from_american
from sportstools.odds.models import BookOdds, Event, Market
from sportstools.odds.the_odds_api import NFL
from sportstools.promos.early_win import NBA
from sportstools.promos.models import AnyPromotion
from sportstools.promos.optimizer import Recommendation, recommend
from sportstools.promos.plays import MANY_BETS, RECORDS_ONLY, Play, not_logged, plays
from sportstools.promos.report import PromoReport, render_text
from tests.promos.builders import (
    FINAL,
    KICKOFF,
    NOW,
    SUPER_BOWL,
    alternate_spreads,
    alternate_totals,
    book,
    competition,
    event,
    moneyline,
    outrights,
    points,
    promotion,
    spread,
    total,
)

GAME = "Away Team at Home Team"
NBA_KICKOFF = KICKOFF + timedelta(hours=6)


def sides(home_team: str, away_team: str, home: float, away: float) -> Market:
    """A moneyline on two teams other than the builders' own."""
    market = moneyline(home, away)
    favourite, underdog = market.outcomes
    return replace(
        market, outcomes=(replace(favourite, name=home_team), replace(underdog, name=away_team))
    )


def slate() -> list[Event]:
    """Two games that both books price: a close one, then one with a long underdog."""
    return [
        event(
            book("fanduel", moneyline(120, -140), spread(-105, -115)),
            book("draftkings", moneyline(115, -135), spread(-110, -110)),
        ),
        event(
            book("fanduel", sides("Third Team", "Fourth Team", -400, 310)),
            book("draftkings", sides("Third Team", "Fourth Team", -380, 300)),
            event_id="game-2",
            home_team="Third Team",
            away_team="Fourth Team",
            kickoff=KICKOFF + timedelta(hours=3),
        ),
    ]


def nba_game() -> Event:
    return event(
        book("fanduel", sides("Fifth Team", "Sixth Team", 150, -175)),
        book("draftkings", sides("Fifth Team", "Sixth Team", 145, -170)),
        event_id="nba-1",
        sport=NBA,
        home_team="Fifth Team",
        away_team="Sixth Team",
        kickoff=NBA_KICKOFF,
    )


def found(entry: AnyPromotion, games: list[Event] | None = None) -> Recommendation:
    events: dict[str, list[Event]] = {}
    for game in slate() if games is None else games:
        events.setdefault(game.sport, []).append(game)
    (recommendation,) = recommend([entry], events, NOW)
    return recommendation


def logged(play: Play) -> Bet:
    """The bet the log makes of a play, which holds it to every rule the log has."""
    values: dict[str, Any] = {"id": 1, "placed": NOW, **play.logged_as()}
    return Bet.model_validate(values)


def test_a_bonus_bet_is_logged_as_one_and_its_hedge_as_an_ordinary_bet() -> None:
    entry = promotion("bonus_bet", name="Sunday bonus", amount=25)

    play, hedge = plays(found(entry))

    assert (play.kind, play.name) == ("play", "Fourth Team moneyline at FanDuel")
    bet = logged(play)
    assert (bet.book, bet.event, bet.event_id) == ("fanduel", "Fourth Team at Third Team", "game-2")
    assert (bet.kickoff, bet.market, bet.selection) == (
        KICKOFF + timedelta(hours=3),
        "h2h",
        "Fourth Team",
    )
    assert (bet.odds, bet.stake, bet.bonus_bet, bet.boost) == (310, 25, True, None)
    assert bet.notes == "Sunday bonus"
    assert (hedge.kind, hedge.name) == ("hedge", "Third Team moneyline at DraftKings")
    other = logged(hedge)
    assert (other.book, other.event_id, other.selection) == ("draftkings", "game-2", "Third Team")
    assert (other.odds, other.bonus_bet, other.boost) == (-380, False, None)
    assert other.notes == "hedge for Sunday bonus"


def test_a_hedge_s_stake_is_the_one_the_report_gives() -> None:
    recommendation = found(promotion("bonus_bet", amount=25))
    _, hedge = plays(recommendation)

    text = render_text(PromoReport(NOW, [recommendation]))

    assert f"Hedge: ${logged(hedge).stake:.2f} on Third Team moneyline -380 at DraftKings." in text


def test_a_profit_boost_is_logged_beside_the_odds_before_it_with_its_cap() -> None:
    entry = promotion("profit_boost", boost=30, max_stake=20, max_extra=15)

    play, hedge = plays(found(entry))

    bet = logged(play)
    assert (bet.boost, bet.boost_cap, bet.bonus_bet) == (30, 15, False)
    assert bet.odds == play.odds
    assert bet.stake == 20
    assert (hedge.boost, hedge.boost_cap) == (None, None)


def test_a_profit_boost_with_no_cap_is_logged_with_none() -> None:
    play = plays(found(promotion("profit_boost", boost=30, max_stake=20)))[0]

    assert logged(play).boost_cap is None


def test_a_boosted_player_prop_is_logged_with_its_player() -> None:
    yards = "player_pass_yds"
    entry = promotion("profit_boost", boost=30, max_stake=20, markets=[yards])
    game = event(
        book("fanduel", points("Made-up Passer", 251.5, -105, -115, yards)),
        book("draftkings", points("Made-up Passer", 251.5, -110, -110, yards)),
    )

    play, hedge = plays(found(entry, [game]))

    bet = logged(play)
    assert (bet.market, bet.player) == (yards, "Made-up Passer")
    assert (bet.selection, bet.point) == ("Over", 251.5)
    assert play.name == "Made-up Passer passing yards: Over 251.5 at FanDuel"
    assert (logged(hedge).player, logged(hedge).selection) == ("Made-up Passer", "Under")


def test_a_hedge_its_book_spells_otherwise_still_gets_its_closing_price() -> None:
    boost = promotion("profit_boost", boost=30, max_stake=25, markets=["player_points"])
    game = event(
        book("fanduel", points("Pat Shooter Jr.", 24.5, 120, -140)),
        book("draftkings", points("Pat Shooter Jr", 24.5, 110, -130)),
    )

    _, hedge = plays(found(boost, [game]))
    bet = logged(hedge)
    (target,) = capture([bet], [Target(bet)], [game], NOW).captured

    # It is logged by the name the page showed, which is FanDuel's.
    assert (bet.book, bet.player, bet.selection) == ("draftkings", "Pat Shooter Jr.", "Under")
    assert target.bet.closing_odds == bet.odds == -130
    assert target.bet.closing_fair is not None


def test_a_bet_gives_the_names_its_game_has_for_its_player_and_any_namesake() -> None:
    boost = promotion("profit_boost", boost=30, max_stake=25, markets=["player_points"])
    son = [
        book("fanduel", points("Pat Shooter Jr.", 24.5, 120, -140)),
        book("draftkings", points("Pat Shooter Jr", 24.5, 110, -130)),
    ]
    # One book lists his father, among its alternate lines. Nobody else shares their name.
    beside = book(
        "pinnacle",
        points("Pat Shooter", 8.5, -110, -110, key="player_points_alternate"),
        points("Pat Shooter Jr", 24.5, 105, -125),
        points("Sam Passer", 24.5, -110, -110),
    )

    play, hedge = plays(found(boost, [event(*son, beside)]))

    both = {("game-1", "player_points"): ["Pat Shooter", "Pat Shooter Jr."]}
    assert play.namesakes == hedge.namesakes == both


@pytest.mark.parametrize(
    "others",
    [
        [],
        # One book writes him both ways, each in a market of its own.
        [
            book(
                "pinnacle",
                points("Pat Shooter", 8.5, -110, -110, key="player_assists"),
                points("Pat Shooter Jr", 24.5, 105, -125),
            )
        ],
        # So do two books in the bet's market, beside one that writes him both ways elsewhere.
        [
            book("pinnacle", points("Pat Shooter", 24.5, 105, -125)),
            book(
                "lowvig",
                points("Pat Shooter", 8.5, -110, -110, key="player_assists"),
                points("Pat Shooter Jr", 6.5, -110, -110, key="player_rebounds"),
            ),
        ],
    ],
    ids=["two spellings", "another market", "two books"],
)
def test_one_player_written_two_ways_has_no_namesake(others: list[BookOdds]) -> None:
    boost = promotion("profit_boost", boost=30, max_stake=25, markets=["player_points"])
    game = event(
        book("fanduel", points("Pat Shooter Jr.", 24.5, 120, -140)),
        book("draftkings", points("Pat Shooter Jr", 24.5, 110, -130)),
        *others,
    )

    assert [play.namesakes for play in plays(found(boost, [game]))] == [{}, {}]


def test_a_bet_on_a_team_has_no_namesakes() -> None:
    assert [play.namesakes for play in plays(found(promotion("bonus_bet", amount=25)))] == [{}, {}]


def test_a_boosted_alternate_line_is_logged_in_its_own_market() -> None:
    entry = promotion("profit_boost", boost=50, max_stake=20, markets=["alternate_spreads"])
    game = event(
        book("fanduel", spread(-110, -110), alternate_spreads((-10.5, 260, -330))),
        book("draftkings", spread(-110, -110), alternate_spreads((-10.5, 250, -320))),
    )

    play = plays(found(entry, [game]))[0]

    bet = logged(play)
    assert (bet.market, bet.selection, bet.point) == ("alternate_spreads", "Home Team", -10.5)
    assert bet.player is None


@pytest.mark.parametrize(
    ("entry", "says"),
    [
        (
            promotion("no_sweat", max_stake=50),
            "It is logged as an ordinary bet: the log does not hold the refund.",
        ),
        (
            promotion("bet_and_get", stake=50, bonus=25),
            "It is logged as an ordinary bet: the log does not hold the reward.",
        ),
    ],
)
def test_a_refund_or_a_reward_is_said_not_to_be_logged(entry: AnyPromotion, says: str) -> None:
    play, hedge = plays(found(entry))

    bet = logged(play)
    assert (bet.boost, bet.bonus_bet, bet.stake) == (None, False, 50)
    assert play.says() == [RECORDS_ONLY, says]
    assert hedge.says() == [
        RECORDS_ONLY,
        "It is logged as an ordinary bet of your own money: a hedge has no promotion.",
    ]


@pytest.mark.parametrize(
    "entry",
    [
        promotion("bonus_bet", amount=25),
        promotion("profit_boost", boost=100, max_stake=10, parlays=True),
        promotion("no_sweat", max_stake=50),
        promotion("parlay_insurance", legs=2, max_stake=25),
    ],
)
def test_every_form_says_first_that_it_places_no_bet(entry: AnyPromotion) -> None:
    said = [play.says()[0] for play in plays(found(entry))]

    assert said
    assert all(line.startswith("Place the bet yourself in the sportsbook's app") for line in said)
    assert all("it places no bet and reaches no sportsbook." in line for line in said)


def test_an_early_win_says_how_to_settle_one_paid_early() -> None:
    entry = promotion("early_win", margin=10, max_stake=25)

    play, _ = plays(found(entry, [nba_game()]))

    assert (logged(play).sport, logged(play).market) == (NBA, "h2h")
    assert play.says()[1] == (
        "If its team goes up by 10 and still loses, the book pays it as a win, so settle it as won."
    )


def boosted(**settings: Any) -> AnyPromotion:
    values: dict[str, Any] = {
        "odds": 130,
        "max_stake": 20,
        "games": ["Home"],
        "market": "player_points",
        "player": "Scorer",
        "pick": "Over",
        "point": 29.5,
        "kickoff_to": NOW + timedelta(days=3),
    }
    given = {key: value for key, value in (values | settings).items() if value is not None}
    return promotion("boosted_price", **given)


def test_a_boosted_price_is_logged_at_the_boosted_odds_with_no_boost() -> None:
    game = event(
        book("fanduel", points("Made-up Scorer", 29.5, -118, -108)),
        book("draftkings", points("Made-up Scorer", 29.5, -120, -106)),
    )

    play, hedge = plays(found(boosted(), [game]))

    bet = logged(play)
    assert (bet.odds, bet.boost, bet.stake, bet.player) == (130, None, 20, "Made-up Scorer")
    assert "at the boosted odds" in play.says()[1]
    assert (hedge.book, logged(hedge).odds) == ("draftkings", -106)


def test_a_boosted_price_is_logged_in_the_market_its_own_book_shows_it_in() -> None:
    alternate = "player_points_alternate"
    # The other book prices the line in full, in the other market, so the bet is valued there.
    game = event(
        book(
            "fanduel",
            points("Made-up Scorer", 24.5, -118, -108),
            points("Made-up Scorer", 29.5, 105, key=alternate),
        ),
        book("draftkings", points("Made-up Scorer", 29.5, -120, -106)),
    )
    recommendation = found(boosted(market=["player_points", alternate]), [game])
    assert recommendation.unhedged is not None
    assert recommendation.unhedged.legs[0].market == "player_points"

    play, hedge = plays(recommendation)

    assert logged(play).market == alternate
    assert logged(hedge).market == "player_points"


def also_at(market: Market, *odds: float) -> Market:
    """The market with its first side at these prices too, in American odds."""
    first = market.outcomes[0]
    more = (replace(first, price=decimal_from_american(each)) for each in odds)
    return replace(market, outcomes=(*market.outcomes, *more))


@pytest.mark.parametrize(
    ("named", "main", "alternate"),
    [
        ({}, points("Made-up Scorer", 29.5, -110, -110), points("Made-up Scorer", 29.5, 105)),
        (
            {"player": None, "pick": "Home", "point": -3.5},
            spread(-110, -110),
            alternate_spreads((-3.5, 105, None)),
        ),
        (
            {"player": None, "point": 44.5},
            total(-110, -110),
            alternate_totals((44.5, 105, None)),
        ),
    ],
    ids=["player", "spread", "total"],
)
def test_a_boosted_price_at_two_prices_in_the_main_market_is_logged_where_it_has_one(
    named: dict[str, Any], main: Market, alternate: Market
) -> None:
    alternate = replace(alternate, key=alternates(main.key))
    both = [main.key, alternate.key]

    def logged_in(*own: Market, markets: list[str] = both) -> str:
        game = event(book("fanduel", *own), book("draftkings", main))
        play, hedge = plays(found(boosted(**named, market=markets), [game]))
        # The hedge is the other book's own.
        assert logged(hedge).market == main.key
        return logged(play).market

    unclear, unclear_alternate = also_at(main, 150), also_at(alternate, 150)

    assert logged_in(unclear, alternate) == alternate.key
    assert logged_in(unclear, alternate, markets=both[::-1]) == alternate.key
    # Anywhere else it stays in the market it was logged in.
    assert logged_in(main, alternate) == main.key
    assert logged_in(also_at(main, -110), alternate) == main.key
    assert logged_in(main, unclear_alternate) == main.key
    assert logged_in(unclear, unclear_alternate) == main.key
    assert logged_in(unclear) == main.key
    assert logged_in(unclear_alternate) == alternate.key
    # A market that the promotion does not name is none of its own.
    assert logged_in(unclear, alternate, markets=[main.key]) == main.key


def test_a_boosted_price_valued_among_the_alternate_lines_is_logged_there() -> None:
    """Its close is read at its own number in both markets, so the clear price is found."""
    main = points("Made-up Scorer", 29.5, -118, -108)
    alternate = points("Made-up Scorer", 29.5, -120, -106, key="player_points_alternate")
    game = event(book("draftkings", alternate), book("fanduel", main, also_at(alternate, 150)))

    play = plays(found(boosted(market=[main.key, alternate.key]), [game]))[0]

    bet = logged(play)
    (target,) = capture([bet], [Target(bet)], [game], NOW).captured
    assert (bet.market, target.bet.closing_odds) == (alternate.key, -118)


def test_a_boosted_price_s_hedge_is_logged_in_the_market_its_price_is_from() -> None:
    alternate = "player_points_alternate"
    clear = points("Made-up Scorer", 29.5, -110, -110)
    longer = replace(
        points("Made-up Scorer", 29.5, -140, 115, alternate), updated=NOW - timedelta(minutes=47)
    )
    game = event(book("fanduel", clear), book("draftkings", clear, longer))
    recommendation = found(boosted(market=["player_points", alternate]), [game])

    play, hedge = plays(recommendation)

    assert (play.book, logged(play).market) == ("fanduel", "player_points")
    bet = logged(hedge)
    assert (bet.book, bet.market, bet.selection) == ("draftkings", alternate, "Under")
    assert (bet.player, bet.point, bet.odds) == ("Made-up Scorer", 29.5, 115)
    # The price's age is that market's too.
    text = render_text(PromoReport(NOW, [recommendation]))
    (line,) = (each for each in text.splitlines() if "Hedge:" in each)
    assert line.endswith("+115 at DraftKings. Price seen 47 min ago.")


def test_a_boosted_price_its_own_book_does_not_show_is_logged_where_it_was_valued() -> None:
    game = event(book("draftkings", points("Made-up Scorer", 29.5, -120, -106)))

    play = plays(found(boosted(), [game]))[0]

    assert (play.book, logged(play).market) == ("fanduel", "player_points")


def test_a_futures_bet_is_logged_on_its_competition() -> None:
    field = (("Alpha", 250), ("Bravo", 400), ("Charlie", 600), ("Delta", 1200))
    futures = competition(book("fanduel", outrights(*field)), book("draftkings", outrights(*field)))
    entry = promotion("bonus_bet", amount=25, sport=SUPER_BOWL, markets=["outrights"])

    (play,) = plays(found(entry, [futures]))

    bet = logged(play)
    assert (bet.sport, bet.market, bet.event_id) == (SUPER_BOWL, "outrights", "futures-1")
    assert (bet.event, bet.kickoff, bet.player) == ("Made-up Bowl Winner", FINAL, None)
    assert bet.selection == play.name.removesuffix(" to win at FanDuel")


@pytest.mark.parametrize(
    ("kind", "settings", "boost"),
    [
        ("parlay_boost", {"boost": 40, "max_extra": 10}, 40),
        ("parlay_insurance", {}, None),
    ],
)
def test_a_parlay_across_games_is_logged_with_every_leg_on_its_game(
    kind: str, settings: dict[str, Any], boost: float | None
) -> None:
    entry = promotion(kind, legs=2, max_stake=25, **settings)

    (play,) = plays(found(entry))

    bet = logged(play)
    assert (bet.market, bet.leg_count, bet.boost) == (PARLAY, 2, boost)
    assert bet.boost_cap == settings.get("max_extra")
    assert [leg.event_id for leg in bet.legs] == ["game-1", "game-2"]
    assert [leg.kickoff for leg in bet.legs] == [KICKOFF, KICKOFF + timedelta(hours=3)]
    # It is on no one game, so it carries no game's id, and every leg is in its own sport.
    assert (bet.event_id, bet.event) == (None, f"{GAME} + Fourth Team at Third Team")
    assert bet.kickoff == KICKOFF
    assert [leg.sport for leg in bet.legs] == [None, None]
    assert play.name == f"{bet.selection} at FanDuel"


def test_a_growing_boost_is_logged_at_the_boost_its_legs_earn() -> None:
    entry = promotion("parlay_boost", boost_by_legs={2: 60, 3: 70}, max_stake=25)

    (play,) = plays(found(entry))

    assert (len(play.legs), logged(play).boost) == (2, 60)


def test_a_parlay_s_leg_in_another_sport_than_the_first_says_which() -> None:
    entry = promotion("parlay_boost", boost=40, legs=2, max_stake=25, sport=[NFL, NBA])

    (play,) = plays(found(entry, [slate()[0], nba_game()]))

    bet = logged(play)
    assert bet.sport == NFL
    assert [(leg.event_id, leg.sport) for leg in bet.legs] == [("game-1", None), ("nba-1", NBA)]


def test_a_boost_that_takes_parlays_gives_each_bet_its_own_form() -> None:
    # The best play is a parlay, which has no hedge, so the hedged use starts with a single.
    entry = promotion("profit_boost", boost=100, max_stake=10, parlays=True)

    found_plays = plays(found(entry))

    assert [play.kind for play in found_plays] == ["play", "first", "hedge"]
    best, first, hedge = found_plays
    assert (len(best.legs), len(first.legs), len(hedge.legs)) == (2, 1, 1)
    assert (logged(best).boost, logged(first).boost, logged(hedge).boost) == (100, 100, None)
    assert logged(first).event_id == logged(hedge).event_id
    # The first bet is staked as the boost takes, and its hedge as the report works out.
    assert logged(first).stake == 10
    assert logged(hedge).stake != 10


@pytest.mark.parametrize(
    "entry",
    [
        promotion("deposit_match", amount=100, playthrough=1),
        promotion("bet_and_get", stake=50, bonus=25, over_several_bets=True),
    ],
)
def test_wagering_over_many_bets_has_no_one_bet_to_log(entry: AnyPromotion) -> None:
    recommendation = found(entry)

    assert recommendation.unhedged is not None
    assert plays(recommendation) == []
    assert not_logged(recommendation) == MANY_BETS


def test_a_promotion_with_no_play_has_nothing_to_log_and_nothing_to_say() -> None:
    nothing = found(promotion("bonus_bet", amount=25), [])
    wagering = found(promotion("deposit_match", amount=100, playthrough=1), [])

    assert plays(nothing) == []
    assert not_logged(nothing) is None
    assert not_logged(wagering) is None


def test_a_play_with_a_form_has_no_reason_against_it() -> None:
    assert not_logged(found(promotion("bonus_bet", amount=25))) is None


def changed(games: list[Event], **changes: Any) -> list[Event]:
    """The games with something of each changed."""
    return [replace(game, **changes) for game in games]


def test_a_bet_keeps_its_version_at_other_prices_stakes_and_kickoffs() -> None:
    entry = promotion("bonus_bet", amount=25)
    before = plays(found(entry))

    shorter = [
        event(
            book("fanduel", sides("Third Team", "Fourth Team", -390, 305)),
            book("draftkings", sides("Third Team", "Fourth Team", -375, 295)),
            event_id="game-2",
            home_team="Third Team",
            away_team="Fourth Team",
            kickoff=KICKOFF + timedelta(days=1),
        )
    ]
    after = plays(found(promotion("bonus_bet", amount=10), shorter))

    assert [play.version for play in after] == [play.version for play in before]
    assert [play.odds for play in after] != [play.odds for play in before]


def test_a_parlay_keeps_its_version_when_a_moved_game_changes_the_order_of_its_legs() -> None:
    entry = promotion("parlay_boost", boost=40, legs=2, max_stake=25)
    first, second = slate()
    (before,) = plays(found(entry, [first, second]))

    later = replace(first, kickoff=KICKOFF + timedelta(hours=7))
    (after,) = plays(found(entry, [later, second]))

    assert [leg.event.event_id for leg in before.legs] == ["game-1", "game-2"]
    assert [leg.event.event_id for leg in after.legs] == ["game-2", "game-1"]
    assert after.version == before.version


def test_a_bet_keeps_its_version_when_its_line_becomes_an_alternate_one() -> None:
    markets = ["alternate_spreads", "spreads"]
    entry = promotion("profit_boost", boost=50, max_stake=20, markets=markets)
    others = book("draftkings", spread(-110, -110))
    main = event(book("fanduel", spread(110, -140)), others)
    # The book moves its main line and keeps the old number as an alternate.
    moved = event(
        book(
            "fanduel",
            spread(-110, -110, point=-9.5),
            alternate_spreads((-3.5, 110, -140)),
        ),
        others,
    )

    before, after = plays(found(entry, [main]))[0], plays(found(entry, [moved]))[0]

    assert (logged(before).market, logged(after).market) == ("spreads", "alternate_spreads")
    assert before.name == after.name
    assert after.version == before.version


@pytest.mark.parametrize(
    "change",
    [
        lambda: (promotion("bonus_bet", name="Another", amount=25), slate()),
        lambda: (promotion("bonus_bet", amount=25, book="draftkings"), slate()),
        lambda: (promotion("profit_boost", boost=200, max_stake=25), slate()),
        # The same bet, staked with the owner's own money.
        lambda: (promotion("no_sweat", max_stake=25, min_odds=250), slate()),
        # The same teams' next game is another bet, though it has the same name.
        lambda: (promotion("bonus_bet", amount=25), changed(slate()[1:], event_id="game-9")),
    ],
)
def test_another_bet_or_another_mark_has_another_version(
    change: Callable[[], tuple[AnyPromotion, list[Event]]],
) -> None:
    before = plays(found(promotion("bonus_bet", amount=25)))[0]

    after = plays(found(*change()))[0]

    assert after.version != before.version


def test_another_line_or_another_player_has_another_version() -> None:
    entry = promotion("profit_boost", boost=50, max_stake=20, markets=["player_points"])

    def over(player: str, line: float) -> Play:
        game = event(
            book("fanduel", points(player, line, 130, -170)),
            book("draftkings", points(player, line, 110, -140)),
        )
        return plays(found(entry, [game]))[0]

    before = over("Made-up Scorer", 29.5)

    assert before.version == over("Made-up Scorer", 29.5).version
    assert before.version != over("Made-up Scorer", 31.5).version
    assert before.version != over("Another Scorer", 29.5).version


def test_a_boost_changed_in_the_file_changes_the_version() -> None:
    first, second = (
        plays(found(promotion("profit_boost", boost=30, max_stake=20, max_extra=cap)))[0]
        for cap in (10, 15)
    )

    assert first.name == second.name
    assert first.version != second.version


def test_a_name_with_a_line_break_is_noted_on_one_line() -> None:
    entry = promotion("bonus_bet", amount=25).model_copy(update={"name": " Sunday \n bonus "})

    play, hedge = plays(found(entry))

    assert (play.note, hedge.note) == ("Sunday bonus", "hedge for Sunday bonus")


BOOST_CHECK = (
    "Check that the app has applied the boost. If it has not, correct the bet with Correct bet, "
    "on the Bets page."
)


@pytest.mark.parametrize(
    ("odds", "stake", "says"),
    [
        (110, 20, None),
        (110, 5, None),
        (110, 20.01, f"Its stake is over the $20.00 the promotion takes. {BOOST_CHECK}"),
        (-250, 20, f"Its odds are outside the promotion's limits. {BOOST_CHECK}"),
        (
            -250,
            30,
            "Its stake is over the $20.00 the promotion takes. Its odds are outside the "
            f"promotion's limits. {BOOST_CHECK}",
        ),
    ],
)
def test_a_boosted_bet_outside_the_promotion_s_limits_says_what_to_check(
    odds: float, stake: float, says: str | None
) -> None:
    entry = promotion("profit_boost", boost=30, max_stake=20, min_odds=-200)
    play, hedge = plays(found(entry))

    assert play.outside_limits(odds, stake) == says
    # The hedge has no promotion, so no limit of one.
    assert hedge.outside_limits(odds, stake) is None


def test_a_bonus_bet_over_its_amount_says_what_to_check() -> None:
    play = plays(found(promotion("bonus_bet", amount=25)))[0]

    assert play.outside_limits(300, 25) is None
    assert play.outside_limits(300, 30) == (
        "Its stake is over the $25.00 the promotion takes. Check that the app has taken it as a "
        "bonus bet. If it has not, correct the bet with Correct bet, on the Bets page."
    )


def test_a_bet_with_no_mark_in_the_log_has_no_limits_to_check() -> None:
    play = plays(found(promotion("no_sweat", max_stake=50)))[0]

    assert play.outside_limits(-1000, 500) is None


def test_the_form_says_what_a_boost_is_logged_with() -> None:
    capped = plays(found(promotion("profit_boost", boost=30, max_stake=20, max_extra=15)))[0]
    bonus = plays(found(promotion("bonus_bet", amount=25)))[0]

    assert capped.says() == [
        RECORDS_ONLY,
        (
            "It is logged with its 30% profit boost (at most $15.00 extra), so give the odds as "
            "they are before the boost."
        ),
    ]
    assert bonus.says()[1] == (
        "It is logged as a bonus bet, so none of your own money is counted on it."
    )
