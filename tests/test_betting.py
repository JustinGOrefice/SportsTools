"""What the command line and the web service share for the promotions' prices."""

from collections.abc import Sequence
from dataclasses import replace
from datetime import timedelta

import pytest

from sportstools.bets.models import Bet
from sportstools.betting import (
    GameRead,
    SmartBetChoices,
    game_reads,
    page_sports,
    pairs_props,
    players_from,
    promo_markets,
    promo_report,
    read_cost,
    read_promo_prices,
    smart_bet_report,
    smart_prop_reads,
    smart_read_cost,
    with_game,
)
from sportstools.odds.consensus import CONSENSUS_BOOKS, fair_chances
from sportstools.odds.models import Event, Market, OddsSource, Outcome, Usage
from sportstools.odds.pa_markets import PaMarkets
from sportstools.odds.teams import NFL_TEAMS
from sportstools.odds.the_odds_api import NCAAB, NCAAF, NFL, credit_cost
from sportstools.projections.nflverse import NflverseError
from sportstools.promos.models import AnyPromotion
from sportstools.smart_bets.finder import SmartBet, StakeLimits
from sportstools.smart_bets.pushes import LazyPushes, PastGame, PushChances
from sportstools.smart_bets.report import SmartBetReport
from sportstools.smart_bets.rules import StakePlan
from tests.bets.builders import bet as logged_bet
from tests.bets.builders import settled
from tests.fakes import standard_sleeper
from tests.markets import EVERYTHING
from tests.promos.builders import (
    NOW,
    UPDATED,
    book,
    event,
    moneyline,
    price,
    promotion,
    spread,
    total,
)


def passing_yards(line: float, over: float, under: float) -> Market:
    sides = (
        Outcome("Over", price(over), line, "Quinn Backer"),
        Outcome("Under", price(under), line, "Quinn Backer"),
    )
    return Market("player_pass_yds", UPDATED, sides)


def points(player: str, line: float, over: float, under: float) -> Market:
    sides = (
        Outcome("Over", price(over), line, player),
        Outcome("Under", price(under), line, player),
    )
    return Market("player_points", UPDATED, sides)


def test_one_game_s_further_markets_are_added_to_the_game_and_not_beside_it() -> None:
    sport_wide = [
        event(book("fanduel", moneyline(-150, 125)), book("draftkings", moneyline(-145, 120))),
        event(book("fanduel", moneyline(130, -155)), event_id="game-2"),
    ]
    props = points("Star Scorer", 29.5, -120, -106)
    one_game = event(
        # A market the game already has from this book is not taken a second time.
        book("fanduel", moneyline(-150, 125), props),
        book("betmgm", props),
    )

    merged = with_game(sport_wide, one_game)

    assert [game.event_id for game in merged] == ["game-1", "game-2"]
    first = merged[0]
    assert [found.book for found in first.books] == ["fanduel", "draftkings", "betmgm"]
    assert [market.key for market in first.books[0].markets] == ["h2h", "player_points"]
    assert [market.key for market in first.books[1].markets] == ["h2h"]
    assert merged[1] is sport_wide[1]
    # Each book's line counts once, whichever read brought it.
    chances = fair_chances(merged)
    assert {chance.books for key, chance in chances.items() if key.market == "h2h"} == {1, 2}
    assert {chance.books for key, chance in chances.items() if key.market != "h2h"} == {2}


def test_a_game_the_sport_wide_read_did_not_bring_is_added() -> None:
    sport_wide = [event(book("fanduel", moneyline(-150, 125)))]
    other = event(book("fanduel", points("Star Scorer", 29.5, -120, -106)), event_id="game-9")

    assert with_game(sport_wide, other) == [*sport_wide, other]
    assert with_game([], other) == [other]


class Games(OddsSource):
    """A made-up list of games, with no prices: all a cost or a plan of reads needs."""

    def __init__(self, *games: Event) -> None:
        self.games = list(games)

    def events(self, sport: str) -> list[Event]:
        return [game for game in self.games if game.sport == sport]

    def odds(self, sport: str, markets: Sequence[str], books: Sequence[str]) -> list[Event]:
        raise AssertionError("a plan of reads reads no prices")

    def event_odds(
        self, sport: str, event_id: str, markets: Sequence[str], books: Sequence[str]
    ) -> Event:
        raise AssertionError("a plan of reads reads no prices")

    def usage(self) -> Usage | None:
        return None


SCHEDULE = Games(
    event(event_id="game-1"),
    event(event_id="game-2", home_team="Other Home", away_team="Other Away"),
    # This one has kicked off, so its props can no longer be bet.
    event(
        event_id="game-3",
        home_team="Early Home",
        away_team="Early Away",
        kickoff=NOW - timedelta(minutes=5),
    ),
)
PROPS = ["player_pass_yds", "player_pass_yds_alternate"]


def prop_boost(**settings: object) -> AnyPromotion:
    return promotion("profit_boost", boost=50, max_stake=25, **settings)


def test_a_boost_on_props_reads_each_game_it_covers_that_has_not_kicked_off() -> None:
    boost = prop_boost(markets=["h2h", *PROPS])

    reads = game_reads([boost], SCHEDULE, NOW, EVERYTHING)

    assert reads == [
        GameRead(NFL, "game-1", tuple(PROPS)),
        GameRead(NFL, "game-2", tuple(PROPS)),
    ]
    # Two markets at nine books, read at a credit a market for each ten books, in two games.
    cost = read_cost([boost], SCHEDULE, NOW, EVERYTHING)
    assert cost.sport_wide == credit_cost(["h2h"], CONSENSUS_BOOKS)
    assert cost.one_game == 2 * credit_cost(PROPS, CONSENSUS_BOOKS)
    assert cost.total == cost.sport_wide + cost.one_game


def test_a_boost_on_props_reads_only_the_games_it_names() -> None:
    boost = prop_boost(markets=PROPS, games=["Other Home"])

    assert game_reads([boost], SCHEDULE, NOW, EVERYTHING) == [GameRead(NFL, "game-2", tuple(PROPS))]
    # Nothing is read for every game at once, as it names no main market.
    assert read_cost([boost], SCHEDULE, NOW, EVERYTHING).sport_wide == 0


ALTERNATES = ("alternate_spreads", "alternate_totals")


def test_a_boost_on_alternate_lines_reads_every_game_it_covers_unless_it_names_them() -> None:
    every = prop_boost(markets=["spreads", "totals", *ALTERNATES])
    named = prop_boost(markets=["spreads", "totals", *ALTERNATES], games=["Other Away"])

    # The main lines are read for every game at once, and the alternates a game at a time:
    # in every game still to kick off, or in the games a promotion names.
    assert game_reads([every], SCHEDULE, NOW, EVERYTHING) == [
        GameRead(NFL, "game-1", ALTERNATES),
        GameRead(NFL, "game-2", ALTERNATES),
    ]
    assert game_reads([named], SCHEDULE, NOW, EVERYTHING) == [GameRead(NFL, "game-2", ALTERNATES)]
    assert read_cost([every], SCHEDULE, NOW, EVERYTHING).one_game == 2 * credit_cost(
        ALTERNATES, CONSENSUS_BOOKS
    )
    assert read_cost([named], SCHEDULE, NOW, EVERYTHING).one_game == credit_cost(
        ALTERNATES, CONSENSUS_BOOKS
    )
    # A parlay boost on alternate lines has no player to place, so Sleeper is not asked.
    parlay = promotion(
        "parlay_boost", boost=50, legs=2, max_stake=25, markets=["totals", *ALTERNATES]
    )
    assert not pairs_props([parlay], EVERYTHING)
    with_props = promotion(
        "parlay_boost", boost=50, legs=2, max_stake=25, markets=[*ALTERNATES, *PROPS]
    )
    assert pairs_props([with_props], EVERYTHING)


@pytest.mark.parametrize(
    ("kind", "size"), [("bonus_bet", {"amount": 25}), ("no_sweat", {"max_stake": 25})]
)
def test_a_bonus_bet_or_a_no_sweat_bet_reads_alternate_lines_as_a_boost_does(
    kind: str, size: dict[str, int]
) -> None:
    every = promotion(kind, **size, markets=["h2h", *ALTERNATES])
    named = promotion(kind, **size, markets=["h2h", *ALTERNATES], games=["Other Away"])
    plain = promotion(kind, **size)

    assert promo_markets([every], EVERYTHING) == {NFL: ["h2h"]}
    assert game_reads([every], SCHEDULE, NOW, EVERYTHING) == [
        GameRead(NFL, "game-1", ALTERNATES),
        GameRead(NFL, "game-2", ALTERNATES),
    ]
    assert game_reads([named], SCHEDULE, NOW, EVERYTHING) == [GameRead(NFL, "game-2", ALTERNATES)]
    # One that does not name them costs what it always did.
    assert read_cost([plain], SCHEDULE, NOW, EVERYTHING).one_game == 0


def test_a_prop_market_off_the_pennsylvania_list_is_not_read() -> None:
    boost = prop_boost(markets=["player_receptions", "player_pass_yds"])

    assert game_reads([boost], SCHEDULE, NOW, EVERYTHING) == [
        GameRead(NFL, "game-1", ("player_pass_yds",)),
        GameRead(NFL, "game-2", ("player_pass_yds",)),
    ]
    # With none of its markets on the list, it reads nothing and costs nothing.
    unlisted = PaMarkets(frozenset())
    assert game_reads([boost], SCHEDULE, NOW, unlisted) == []
    assert read_cost([boost], SCHEDULE, NOW, unlisted).total == 0


def test_a_game_two_promotions_need_is_read_once_for_both() -> None:
    boost = prop_boost(markets=["player_pass_yds"], games=["Home Team"])
    boosted = promotion(
        "boosted_price",
        odds=150,
        max_stake=25,
        games=["Home Team"],
        market="player_rush_yds",
        player="Runner",
        pick="Over",
        point=59.5,
        kickoff_to=NOW + timedelta(days=7),
    )

    reads = game_reads([boost, boosted], SCHEDULE, NOW, EVERYTHING)

    assert reads == [GameRead(NFL, "game-1", ("player_pass_yds", "player_rush_yds"))]
    assert read_cost([boost, boosted], SCHEDULE, NOW, EVERYTHING).one_game == credit_cost(
        ["player_pass_yds", "player_rush_yds"], CONSENSUS_BOOKS
    )


def test_a_parlay_boost_on_props_reads_each_game_it_covers() -> None:
    boost = promotion("parlay_boost", boost=50, legs=2, max_stake=25, markets=["totals", *PROPS])

    assert game_reads([boost], SCHEDULE, NOW, EVERYTHING) == [
        GameRead(NFL, "game-1", tuple(PROPS)),
        GameRead(NFL, "game-2", tuple(PROPS)),
    ]
    assert pairs_props([boost], EVERYTHING)


def test_only_a_parlay_boost_on_listed_props_pairs_them() -> None:
    plain = promotion("parlay_boost", boost=50, legs=2, max_stake=25)
    unlisted = promotion(
        "parlay_boost", boost=50, legs=2, max_stake=25, markets=["totals", "player_receptions"]
    )

    assert not pairs_props([plain, unlisted, prop_boost(markets=PROPS)], EVERYTHING)


def test_each_players_team_comes_from_sleepers_player_list() -> None:
    with standard_sleeper().client() as client:
        players = players_from(client)

    assert players is not None
    game = event(home_team=NFL_TEAMS["KC"], away_team=NFL_TEAMS["DAL"])
    found = players.find("Quinn Backer", game)
    assert found is not None
    assert (found.team, found.position) == (NFL_TEAMS["KC"], "QB")


def test_without_sleepers_player_list_no_player_is_placed() -> None:
    sleeper = standard_sleeper()
    del sleeper.routes["/players/nfl"]

    with sleeper.client() as client:
        assert players_from(client) is None


SMART_PROPS = SmartBetChoices(markets=("h2h",), props=tuple(PROPS))


def test_smart_bets_read_props_in_every_game_that_has_not_kicked_off() -> None:
    reads = smart_prop_reads(SMART_PROPS, SCHEDULE, NOW, EVERYTHING)

    assert reads == [GameRead(NFL, "game-1", tuple(PROPS)), GameRead(NFL, "game-2", tuple(PROPS))]
    cost = smart_read_cost(SMART_PROPS, SCHEDULE, NOW, EVERYTHING)
    assert cost.sport_wide == credit_cost(["h2h"], CONSENSUS_BOOKS)
    assert cost.one_game == 2 * credit_cost(PROPS, CONSENSUS_BOOKS)


def test_smart_bets_read_props_only_in_the_games_the_teams_named_play() -> None:
    choices = replace(SMART_PROPS, markets=(), teams=("other HOME", "Nobody"))

    assert smart_prop_reads(choices, SCHEDULE, NOW, EVERYTHING) == [
        GameRead(NFL, "game-2", tuple(PROPS))
    ]
    assert smart_read_cost(choices, SCHEDULE, NOW, EVERYTHING).sport_wide == 0


def test_smart_bets_read_no_prop_off_the_pennsylvania_list() -> None:
    choices = replace(SMART_PROPS, props=("player_receptions", "player_pass_yds"))
    unlisted = PaMarkets(frozenset())

    assert smart_prop_reads(choices, SCHEDULE, NOW, EVERYTHING) == [
        GameRead(NFL, "game-1", ("player_pass_yds",)),
        GameRead(NFL, "game-2", ("player_pass_yds",)),
    ]
    assert smart_prop_reads(choices, SCHEDULE, NOW, unlisted) == []
    assert smart_read_cost(choices, SCHEDULE, NOW, unlisted).total == 0
    # Without props, nothing is read one game at a time and the list of games is not read.
    assert smart_prop_reads(SmartBetChoices(), SCHEDULE, NOW, EVERYTHING) == []


class Prices(Games):
    """The made-up games, with one game's props read at the books that price them."""

    def __init__(self, props: Event, *games: Event) -> None:
        super().__init__(*games)
        self.props = props
        self.reads: list[tuple[str, tuple[str, ...]]] = []

    def odds(self, sport: str, markets: Sequence[str], books: Sequence[str]) -> list[Event]:
        return []

    def event_odds(
        self, sport: str, event_id: str, markets: Sequence[str], books: Sequence[str]
    ) -> Event:
        self.reads.append((event_id, tuple(markets)))
        return replace(self.props, event_id=event_id)


def test_the_smart_bets_list_a_prop_read_one_game_at_a_time() -> None:
    sides = [
        book(key, passing_yards(250.5, -110, -110))
        for key in ("betonlineag", "betrivers", "pinnacle", "lowvig")
    ]
    props = event(*sides, book("fanduel", passing_yards(250.5, +115, -140)))
    source = Prices(props, event(event_id="game-1"))
    choices = SmartBetChoices(markets=(), props=("player_pass_yds",))

    report = smart_bet_report(choices, StakePlan(), source, NOW, EVERYTHING)

    assert source.reads == [("game-1", ("player_pass_yds",))]
    (found,) = report.bets
    assert found.leg.market == "player_pass_yds"
    assert found.leg.outcome.description == "Quinn Backer"
    assert report.read
    assert report.props == ("player_pass_yds",)
    assert report.prop_games == 1
    assert report.games == 1
    assert report.push_error is None


def test_a_smart_bet_in_the_log_leaves_the_room_under_the_limits_to_the_others() -> None:
    def better(event_id: str) -> Event:
        sides = [book(key, moneyline(-110, -110)) for key in ("betonlineag", "pinnacle", "lowvig")]
        fanduel = book("fanduel", moneyline(+115, -140))
        return event(*sides, book("betrivers", moneyline(-110, -110)), fanduel, event_id=event_id)

    games = [better("game-1"), better("game-2")]
    source = Games(*games)
    source.odds = lambda sport, markets, books: games  # type: ignore[method-assign]
    plan = StakePlan(StakeLimits(budget=1000.0, max_stake=5.0, loss_room=5.0))
    choices = SmartBetChoices(markets=("h2h",))

    def known(bet: SmartBet) -> list[Bet]:
        return [logged_bet(id=7)] if bet.leg.event.event_id == "game-1" else []

    looked = smart_bet_report(choices, plan, source, NOW, EVERYTHING, in_log=known)
    not_looked = smart_bet_report(choices, plan, source, NOW, EVERYTHING)

    def stakes(report: SmartBetReport) -> list[tuple[int | None, float | None]]:
        return [(bet.logged, bet.stake.amount if bet.stake else None) for bet in report.bets]

    assert stakes(looked) == [(7, None), (None, 5.0)]
    assert stakes(not_looked) == [(None, 5.0), (None, 0.0)]


FREE = logged_bet(event_id="game-1", stake=18.5, bonus_bet=True)
CASHED_OUT = settled("cash_out", event_id="game-1", stake=18.5, payout=12)
AGAIN = logged_bet(id=9, event_id="game-1", stake=8)


@pytest.mark.parametrize(
    ("placed", "left"),
    [
        ([logged_bet(event_id="game-1", stake=18.5)], 1.5),
        # None of the owner's money is on the game: a bonus bet, and a bet cashed out.
        ([FREE], 20.0),
        ([CASHED_OUT], 20.0),
        # The bet was placed again, so all that is still on the game counts.
        ([FREE, CASHED_OUT, AGAIN], 12.0),
        ([logged_bet(event_id="game-1", stake=10), AGAIN], 2.0),
    ],
)
def test_with_no_rules_a_smart_bet_in_the_log_still_counts_on_its_game(
    placed: list[Bet], left: float
) -> None:
    def better(home: float, over: float) -> tuple[Market, Market]:
        return moneyline(home, -110), total(over, -110)

    sides = [
        book(key, *better(-110, -110)) for key in ("betonlineag", "betrivers", "pinnacle", "lowvig")
    ]
    game = event(*sides, book("fanduel", *better(+115, +114)))
    source = Games(game)
    source.odds = lambda sport, markets, books: [game]  # type: ignore[method-assign]
    plan = StakePlan(StakeLimits.for_budget(5000.0, 20.0))

    def known(bet: SmartBet) -> list[Bet]:
        return placed if bet.leg.market == "h2h" else []

    report = smart_bet_report(SmartBetChoices(), plan, source, NOW, EVERYTHING, in_log=known)

    logged, other = report.bets
    assert (logged.logged, logged.stake) == (placed[0].id, None)
    assert other.stake is not None
    assert other.stake.amount == left
    # The limits given are not changed for another list.
    assert plan.limits is not None
    assert plan.limits.on_games == {}


def test_the_smart_bets_say_how_many_of_the_games_read_have_started() -> None:
    games = [
        event(event_id="game-1", kickoff=NOW - timedelta(hours=1)),
        event(event_id="game-2"),
    ]
    source = Games(*games)
    source.odds = lambda sport, markets, books: games  # type: ignore[method-assign]

    report = smart_bet_report(SmartBetChoices(), StakePlan(), source, NOW, EVERYTHING)

    assert (report.held, report.started, report.games) == (2, 1, 0)


def test_the_smart_bets_count_a_push_and_say_when_its_chance_could_not_be_read() -> None:
    sides = [
        book(key, spread(-110, -110, point=-3.0))
        for key in ("betonlineag", "betrivers", "pinnacle", "lowvig")
    ]
    game = event(*sides, book("fanduel", spread(+115, -135, point=-3.0)))
    source = Games(game)
    source.odds = lambda sport, markets, books: [game]  # type: ignore[method-assign]

    def offline() -> PushChances:
        raise NflverseError("Could not load nflverse's results: offline")

    def known() -> PushChances:
        return PushChances([PastGame(2020, 3.0, 3, None, 40)], min_games=1)

    choices = SmartBetChoices(markets=("spreads",))
    failed = smart_bet_report(
        choices, StakePlan(), source, NOW, EVERYTHING, pushes=LazyPushes(offline)
    )
    read = smart_bet_report(choices, StakePlan(), source, NOW, EVERYTHING, pushes=LazyPushes(known))

    (unknown,) = failed.bets
    assert unknown.can_push
    assert unknown.push is None
    assert failed.push_error == "Could not load nflverse's results: offline"
    # Every past game near the line landed on it, so the bet always pushes and has no edge.
    assert read.bets == []
    assert read.push_error is None


def test_the_promotions_count_a_push_and_say_when_its_chance_could_not_be_read() -> None:
    game = event(
        book("fanduel", spread(-105, -115, point=-3.0)),
        book("draftkings", spread(-105, -115, point=-3.0)),
    )
    source = Games(game)
    source.odds = lambda sport, markets, books: [game]  # type: ignore[method-assign]
    entry = promotion("profit_boost", boost=30, max_stake=50, markets=["spreads"])

    def offline() -> PushChances:
        raise NflverseError("Could not load nflverse's results: offline")

    def known() -> PushChances:
        return PushChances([PastGame(2020, 3.0, 3, None, 40)], min_games=1)

    failed, read, without = (
        promo_report([entry], [], source, NOW, EVERYTHING, pushes=pushes)
        for pushes in (LazyPushes(offline), LazyPushes(known), None)
    )

    assert failed.push_error == "Could not load nflverse's results: offline"
    assert failed.recommendations == without.recommendations
    assert (read.push_error, without.push_error) == (None, None)
    # The one past game near the line landed on it, so the bet always pushes.
    (recommendation,) = read.recommendations
    assert recommendation.unhedged is not None
    assert recommendation.unhedged.expected_value == 0.0


def test_only_props_in_a_sport_whose_same_game_parlays_pair_them_ask_for_the_players() -> None:
    # Props are paired with their games in the NFL alone, so an NBA boost on them reads
    # them for its legs but has no player to place.
    nba = promotion(
        "parlay_boost", boost=50, legs=2, max_stake=25, sport="basketball_nba", markets=PROPS
    )
    both = promotion(
        "parlay_boost",
        boost=50,
        legs=2,
        max_stake=25,
        sport=["basketball_nba", NFL],
        markets=PROPS,
    )

    assert not pairs_props([nba], EVERYTHING)
    assert pairs_props([both], EVERYTHING)


def test_a_profit_boost_that_takes_parlays_pairs_its_props() -> None:
    either = promotion(
        "profit_boost", boost=25, max_stake=10, parlays=True, markets=["totals", *PROPS]
    )

    assert pairs_props([either], EVERYTHING)
    assert not pairs_props([prop_boost(markets=["totals", *PROPS])], EVERYTHING)


def test_an_early_win_reads_only_the_sports_it_is_valued_in() -> None:
    nba = promotion("early_win", margin=10, max_stake=25)
    football = promotion("early_win", margin=10, max_stake=25, sport=NFL)
    both = promotion("early_win", margin=10, max_stake=25, sport=[NFL, "basketball_nba"])

    # The NBA's moneylines alone: the NFL's would cost a credit and be valued nowhere.
    assert promo_markets([nba], EVERYTHING) == {"basketball_nba": ["h2h"]}
    assert promo_markets([football], EVERYTHING) == {}
    assert promo_markets([both], EVERYTHING) == {"basketball_nba": ["h2h"]}
    # And nothing one game at a time.
    assert game_reads([nba, football], SCHEDULE, NOW, EVERYTHING) == []


def test_a_king_of_the_court_reads_its_night_a_game_at_a_time() -> None:
    nba = "basketball_nba"
    market = "player_points_rebounds_assists"
    offered = PaMarkets(frozenset({("fanduel", nba, market)}))
    tonight = NOW + timedelta(hours=3)
    priced = event(event_id="game-1", sport=nba, kickoff=tonight)
    source = Prices(
        priced,
        priced,
        event(event_id="game-2", sport=nba, kickoff=NOW - timedelta(hours=1)),
        event(event_id="game-3", sport=nba, kickoff=tonight + timedelta(days=1)),
    )
    king = promotion(
        "king_of_the_court",
        stake=5,
        pool=1_000_000,
        kickoff_from=NOW - timedelta(hours=10),
        kickoff_to=NOW + timedelta(hours=10),
    )

    # A credit for the one game of the night still to start, and nothing for every game at once.
    assert promo_markets([king], offered) == {}
    assert read_cost([king], source, NOW, offered).total == 1

    prices = read_promo_prices([king], source, NOW, offered)

    assert source.reads == [("game-1", (market,))]
    # The game under way is kept, without prices, so that the report can say it is not counted.
    assert [game.event_id for game in prices[nba]] == ["game-1", "game-2"]
    # Another promotion on the same games keeps none that it does not read.
    boost = prop_boost(sport=nba, markets=[market])
    kept = read_promo_prices([boost], source, NOW, offered)[nba]
    assert "game-2" not in [game.event_id for game in kept]


# Each game's moneyline, spread and total, at both books, in the NFL and college games.
MAIN_LISTED = PaMarkets(
    frozenset(
        (book, sport, market)
        for book in ("fanduel", "draftkings")
        for sport in (NFL, NCAAB, NCAAF)
        for market in ("h2h", "spreads", "totals")
    )
)
MONEYLINE_TOTAL = ["h2h", "totals"]


def test_a_college_moneyline_with_the_total_reads_the_spreads_that_give_its_band() -> None:
    # A college game's side goes with its total by band of the spread, which only the
    # spreads say. The NFL has one band for every spread, so it needs none.
    pair = promotion(
        "parlay_boost",
        boost=50,
        legs=2,
        max_stake=25,
        sport=[NFL, NCAAB, NCAAF],
        markets=MONEYLINE_TOTAL,
        parlay_type="same_game",
    )
    either = promotion(
        "profit_boost", boost=25, max_stake=10, parlays=True, sport=NCAAB, markets=MONEYLINE_TOTAL
    )

    assert promo_markets([pair], MAIN_LISTED) == {
        NCAAF: ["h2h", "spreads", "totals"],
        NCAAB: ["h2h", "spreads", "totals"],
        NFL: MONEYLINE_TOTAL,
    }
    assert promo_markets([either], MAIN_LISTED) == {NCAAB: ["h2h", "spreads", "totals"]}


def test_spreads_are_not_read_for_a_college_boost_that_lists_no_moneyline_with_the_total() -> None:
    def college(kind: str, **settings: object) -> AnyPromotion:
        values: dict[str, object] = {"max_stake": 25, "sport": NCAAB} | settings
        return promotion(kind, boost=50, **values)

    # Parlays across games alone, three legs or more, a single, or no total.
    across = college("parlay_boost", legs=2, markets=MONEYLINE_TOTAL, parlay_type="across_games")
    longer = college("parlay_boost", min_legs=3, markets=MONEYLINE_TOTAL)
    single = college("profit_boost", markets=MONEYLINE_TOTAL)
    moneyline_only = college("parlay_boost", legs=2, markets=["h2h"])

    for entry in (across, longer, single):
        assert promo_markets([entry], MAIN_LISTED) == {NCAAB: MONEYLINE_TOTAL}
    assert promo_markets([moneyline_only], MAIN_LISTED) == {NCAAB: ["h2h"]}


def test_the_smart_bets_page_offers_the_sports_the_list_has_a_main_market_for() -> None:
    offered = PaMarkets(
        frozenset(
            {
                ("draftkings", "basketball_ncaab", "totals"),
                ("fanduel", "americanfootball_nfl", "h2h"),
                # Props and futures are not read on the page, and nor is another sport.
                ("fanduel", "basketball_nba", "player_points"),
                ("fanduel", "americanfootball_ncaaf", "outrights"),
                ("fanduel", "soccer_epl", "h2h"),
                # A book the owner has no account at.
                ("betrivers", "icehockey_nhl", "h2h"),
            }
        )
    )

    assert page_sports(offered, NFL) == [NFL, "basketball_ncaab"]
    # The sport shown is always there, in its own place.
    assert page_sports(offered, "icehockey_nhl") == [NFL, "icehockey_nhl", "basketball_ncaab"]
    assert page_sports(PaMarkets(frozenset()), NFL) == [NFL]
