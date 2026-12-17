"""What the command line and the web service share for the promotions' prices."""

from collections.abc import Sequence
from datetime import timedelta

from sportstools.betting import (
    GameRead,
    game_reads,
    pairs_props,
    players_from,
    read_cost,
    with_game,
)
from sportstools.odds.consensus import CONSENSUS_BOOKS, fair_chances
from sportstools.odds.models import Event, Market, OddsSource, Outcome, Usage
from sportstools.odds.pa_markets import PaMarkets
from sportstools.odds.teams import NFL_TEAMS
from sportstools.odds.the_odds_api import NFL, credit_cost
from sportstools.promos.models import AnyPromotion
from tests.fakes import standard_sleeper
from tests.markets import EVERYTHING
from tests.promos.builders import NOW, UPDATED, book, event, moneyline, price, promotion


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
        expires=NOW + timedelta(days=7),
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
