"""Reading the prices that judge one typed in, against a stand-in for The Odds API.

Every game and price here is made up.
"""

from collections.abc import Iterator
from dataclasses import replace
from datetime import datetime, timedelta
from typing import Any

import httpx
import pytest

from sportstools.bets.commands import LoggedBets, smart_bet_in
from sportstools.bets.models import Bet
from sportstools.betting import MORE_LINES_GONE, check_typed, typed_cost
from sportstools.odds.consensus import CONSENSUS_BOOKS
from sportstools.odds.maths import decimal_from_american
from sportstools.odds.metered import MeteredSource
from sportstools.odds.models import OddsNotFoundError
from sportstools.odds.pa_markets import PaMarkets
from sportstools.odds.the_odds_api import ODDS_MAX_AGE, TheOddsApiClient
from sportstools.sleeper.cache import MemoryCache
from sportstools.smart_bets.finder import SmartBet, StakeLimits
from sportstools.smart_bets.rules import StakePlan, plan_for_budget
from sportstools.smart_bets.typed_price import (
    OPTIONS,
    Typed,
    TypedBet,
    TypedPriceError,
    Why,
    typed_bet,
)
from sportstools.smart_bets.typed_report import TypedCheck, Verdict, verdict
from tests.bets.builders import bet as logged_bet
from tests.bets.builders import parlay, settled
from tests.markets import EVERYTHING
from tests.odds.fakes import (
    EVENT_ID,
    EVENT_ODDS_PATH,
    EVENTS_PATH,
    KICKOFF,
    ODDS_PATH,
    OTHER_EVENT_ID,
    SPORT,
    FakeOddsApi,
    book_json,
    error_json,
    event_json,
    market_json,
    moneyline_json,
    standard_odds_api,
)
from tests.promos.builders import NOW

OTHERS = ("betonlineag", "betrivers", "lowvig", "pinnacle")
CHIEFS, COWBOYS = "Kansas City Chiefs", "Dallas Cowboys"
PASSER = "Quinn Backer"
HOLD = StakePlan(StakeLimits(200.0, 5.0))


def sides(key: str, *outcomes: tuple[str, float, float], who: str | None = None) -> dict[str, Any]:
    """A market of outcomes, each a side, its American price and its line."""
    player = {} if who is None else {"description": who}
    return market_json(
        key,
        [
            {"name": name, "price": decimal_from_american(odds), "point": point} | player
            for name, odds, point in outcomes
        ],
    )


def spread(point: float, home: float = -110, away: float = -110) -> dict[str, Any]:
    return sides("spreads", (CHIEFS, home, point), (COWBOYS, away, -point))


def other_spread(point: float, home: float = -110, away: float = -110) -> dict[str, Any]:
    return sides("alternate_spreads", (CHIEFS, home, point), (COWBOYS, away, -point))


def yards(line: float, over: float = -110, under: float = -110) -> dict[str, Any]:
    return sides("player_pass_yds", ("Over", over, line), ("Under", under, line), who=PASSER)


def more_yards(line: float, over: float) -> dict[str, Any]:
    return sides("player_pass_yds_alternate", ("Over", over, line), who=PASSER)


@pytest.fixture
def api() -> FakeOddsApi:
    """Four books with the spread at 6.5, and with a passer's yards at 250.5. Only the markets
    asked for are in an answer, as in The Odds API's."""
    fake = standard_odds_api()
    fake.only_asked = True
    fake.now = NOW.timestamp()
    books = [
        book_json(key, key.title(), [moneyline_json(), spread(-6.5), yards(250.5)])
        for key in OTHERS
    ]
    fake.routes[ODDS_PATH] = [event_json(bookmakers=books)]
    fake.routes[EVENT_ODDS_PATH] = event_json(bookmakers=books)
    return fake


@pytest.fixture
def client(api: FakeOddsApi) -> Iterator[TheOddsApiClient]:
    with api.client(cache=MemoryCache(clock=api.clock)) as source:
        yield source


def books_of(api: FakeOddsApi) -> list[dict[str, Any]]:
    """The books on the game, one list for the two routes that give its prices."""
    books: list[dict[str, Any]] = api.routes[EVENT_ODDS_PATH]["bookmakers"]
    return books


def add(api: FakeOddsApi, key: str, *markets: dict[str, Any]) -> None:
    """Add markets to a book on the game, or add the book with them."""
    books = books_of(api)
    held = next((book for book in books if book["key"] == key), None)
    if held is None:
        books.append(book_json(key, key.title(), list(markets)))
    else:
        held["markets"] = [*held["markets"], *markets]


def typed(source: TheOddsApiClient, market: str = "spreads", **values: str) -> TypedBet:
    given = {"odds": "+105", "point": "-6.5"} | values
    if market == "h2h":
        del given["point"]
    asked = Typed("fanatics", market, "chiefs", **given)
    return typed_bet(asked, OPTIONS, source.events, NOW)


def passer(source: TheOddsApiClient, **values: str) -> TypedBet:
    given = {"pick": "over", "player": PASSER, "point": "250.5"} | values
    return typed(source, "player_pass_yds", **given)


def check(
    source: TheOddsApiClient, bet: TypedBet, plan: StakePlan = HOLD, **more: Any
) -> tuple[TypedCheck, int]:
    """What is said of a price, and the credits it took, at most as many as were foretold."""
    foretold = typed_cost(bet, source.kept())
    metered = MeteredSource(source)
    found = check_typed(bet, plan, metered, NOW, EVERYTHING, kept=source.kept(), **more)
    assert metered.spent.exact
    assert metered.spent.credits <= foretold <= 2
    return found, metered.spent.credits


def judged(found: TypedCheck) -> SmartBet:
    assert found.judged.bet is not None
    return found.judged.bet


def test_a_spread_every_book_has_costs_one_credit(
    api: FakeOddsApi, client: TheOddsApiClient
) -> None:
    found, spent = check(client, typed(client))

    assert spent == 1
    assert verdict(found) is Verdict.WORTH
    assert judged(found).leg.chance.books == 4
    assert found.stake == pytest.approx(1.19)
    # Every book the smart bets ask for, so that one answer serves them both.
    assert all(key in api.requests[-1] for key in CONSENSUS_BOOKS)


def test_a_moneyline_costs_one_credit(client: TheOddsApiClient) -> None:
    found, spent = check(client, typed(client, "h2h", odds="-200"))

    assert spent == typed_cost(typed(client, "h2h", odds="-200"), None) == 1
    assert judged(found).leg.chance.books == 4


def test_only_the_games_own_prices_judge_it(api: FakeOddsApi, client: TheOddsApiClient) -> None:
    """An answer for the whole sport has the other games' totals at the same number."""

    def total(over: float, under: float) -> list[dict[str, Any]]:
        market = sides("totals", ("Over", over, 44.5), ("Under", under, 44.5))
        return [book_json(key, key.title(), [market]) for key in OTHERS]

    api.routes[ODDS_PATH] = [
        event_json(OTHER_EVENT_ID, home_team="Detroit Lions", bookmakers=total(-200, +170)),
        event_json(bookmakers=total(-110, -110)),
    ]

    found, _ = check(client, typed(client, "totals", pick="over", point="44.5"))

    assert judged(found).leg.chance.probability == pytest.approx(0.5)


def test_books_split_between_two_numbers_are_all_counted_for_a_second_credit(
    api: FakeOddsApi, client: TheOddsApiClient
) -> None:
    add(api, "fanduel", spread(-7.0), other_spread(-6.5, -125, +104))

    found, spent = check(client, typed(client))

    assert spent == 2
    assert judged(found).leg.chance.books == 5


@pytest.mark.parametrize(("at_250", "credits_used", "counted"), [(4, 1, 4), (3, 2, 4)])
def test_a_players_other_lines_are_read_only_when_too_few_books_have_the_number(
    api: FakeOddsApi,
    client: TheOddsApiClient,
    at_250: int,
    credits_used: int,
    counted: int,
) -> None:
    for book in books_of(api)[at_250:]:
        book["markets"] = [yards(252.5, -105, -115), more_yards(250.5, -112)]

    found, spent = check(client, passer(client))

    assert spent == credits_used
    assert judged(found).leg.chance.books == counted


def test_a_part_of_a_players_name_costs_no_more(client: TheOddsApiClient) -> None:
    found, spent = check(client, passer(client, player="backer"))

    assert spent == 1
    assert judged(found).leg.outcome.description == PASSER


def test_a_name_no_book_has_costs_one_credit(client: TheOddsApiClient) -> None:
    found, spent = check(client, passer(client, player="Someone Else", point="270.5"))

    assert spent == 1
    assert found.judged.unjudged is not None
    assert found.judged.unjudged.why is Why.NO_PLAYER


@pytest.mark.parametrize(
    "markets",
    [("h2h", "spreads", "totals"), ("spreads", "totals"), ("h2h", "spreads"), ("spreads",)],
)
def test_prices_read_for_the_whole_sport_in_the_last_ten_minutes_are_reused(
    api: FakeOddsApi, client: TheOddsApiClient, markets: tuple[str, ...]
) -> None:
    bet = typed(client)
    client.odds(SPORT, markets, CONSENSUS_BOOKS)
    before = api.used
    api.now += ODDS_MAX_AGE - 1

    found, spent = check(client, bet)

    assert (spent, api.used) == (0, before)
    assert judged(found).leg.chance.books == 4


def test_prices_without_the_market_or_too_old_are_not_reused(
    api: FakeOddsApi, client: TheOddsApiClient
) -> None:
    bet = typed(client)
    client.odds(SPORT, ("h2h", "totals"), CONSENSUS_BOOKS)
    client.odds(SPORT, ("h2h", "spreads", "totals"), CONSENSUS_BOOKS)
    api.now += ODDS_MAX_AGE + 1

    _, spent = check(client, bet)

    assert spent == 1


def test_the_prices_read_last_are_the_ones_reused(api: FakeOddsApi) -> None:
    """A check told to read again reads its one market. The next goes by that answer, and not by
    an older one with more markets in it."""
    cache = MemoryCache(clock=api.clock)
    with api.client(cache=cache) as client, api.client(cache=cache, refresh=True) as again:
        bets = (typed(client), passer(client))
        client.odds(SPORT, ("h2h", "spreads", "totals"), CONSENSUS_BOOKS)
        pair = ("player_pass_yds", "player_pass_yds_alternate")
        client.event_odds(SPORT, EVENT_ID, pair, CONSENSUS_BOOKS)
        for book in books_of(api):
            book["markets"] = [spread(-6.5, +105, -125), yards(250.5, +105, -125)]
        api.now += 300
        for bet in bets:
            check(again, bet)
        api.now += 60

        answers = [check(client, bet) for bet in bets]

    assert [spent for _, spent in answers] == [0, 0]
    assert all(judged(found).leg.chance.probability < 0.48 for found, _ in answers)


def test_the_cost_with_the_main_lines_kept_is_the_second_read_alone(
    api: FakeOddsApi, client: TheOddsApiClient
) -> None:
    add(api, "fanduel", spread(-7.0), other_spread(-6.5, -125, +104))
    client.odds(SPORT, ("h2h", "spreads", "totals"), CONSENSUS_BOOKS)

    assert typed_cost(typed(client), client.kept()) == 1
    assert check(client, typed(client))[1] == 1


def test_a_players_prices_too_old_are_read_again(
    api: FakeOddsApi, client: TheOddsApiClient
) -> None:
    check(client, passer(client))
    api.now += ODDS_MAX_AGE + 1

    assert typed_cost(passer(client), client.kept()) == 2
    assert check(client, passer(client))[1] == 1


def test_a_second_check_of_the_same_prices_is_free(
    api: FakeOddsApi, client: TheOddsApiClient
) -> None:
    add(api, "fanduel", spread(-7.0), other_spread(-6.5, -125, +104))
    for bet in (typed(client), passer(client, point="260.5")):
        _, first = check(client, bet)
        _, again = check(client, replace(bet, odds=+120))

        assert (first, again) == (2, 0)
        assert typed_cost(bet, client.kept()) == 0


def test_a_players_lines_kept_together_are_reused(
    api: FakeOddsApi, client: TheOddsApiClient
) -> None:
    """As a boosted price reads them: the main market and the other lines in one answer."""
    bet = passer(client, point="260.5")
    add(api, "pinnacle", more_yards(260.5, +125))
    client.event_odds(
        SPORT, EVENT_ID, ("player_pass_yds", "player_pass_yds_alternate"), CONSENSUS_BOOKS
    )

    found, spent = check(client, bet)

    assert spent == 0
    assert judged(found).leg.chance.books == 1


def test_prices_that_turn_old_between_the_look_and_the_read_start_no_dearer_read(
    api: FakeOddsApi, client: TheOddsApiClient
) -> None:
    bet = typed(client)
    client.odds(SPORT, ("h2h", "spreads", "totals"), CONSENSUS_BOOKS)
    before = api.used
    kept = client.kept()
    assert kept is not None
    odds_read = kept.odds_read

    def then_old(*asked: Any) -> datetime | None:
        read = odds_read(*asked)
        api.now += ODDS_MAX_AGE
        return read

    kept.odds_read = then_old

    found = check_typed(bet, HOLD, client, NOW, EVERYTHING, kept=kept)

    assert api.used == before
    assert judged(found).leg.chance.books == 4


def test_a_client_told_to_read_again_reuses_nothing(api: FakeOddsApi) -> None:
    with api.client(cache=MemoryCache(clock=api.clock), refresh=True) as source:
        bet = typed(source)

        assert check(source, bet)[1] == 1
        assert check(source, bet)[1] == 1


def test_lines_that_cannot_be_read_leave_the_answer_from_the_first_read(
    api: FakeOddsApi, client: TheOddsApiClient
) -> None:
    add(api, "fanduel", spread(-7.0))
    api.failing[EVENT_ODDS_PATH] = [httpx.Response(422, json=error_json("INVALID_MARKET"))]

    found, spent = check(client, typed(client))

    assert spent == 1
    assert found.missed is not None
    assert "INVALID_MARKET" in found.missed
    assert judged(found).leg.chance.books == 4


def test_a_game_the_odds_provider_no_longer_has_is_named(
    api: FakeOddsApi, client: TheOddsApiClient
) -> None:
    add(api, "fanduel", spread(-7.0))
    bets = typed(client), passer(client)
    del api.routes[EVENT_ODDS_PATH]

    found, spent = check(client, bets[0])
    assert typed_cost(bets[1], client.kept()) == 2
    with pytest.raises(OddsNotFoundError) as refused:
        check(client, bets[1])

    # The answer is kept, so a second check asks nothing.
    assert typed_cost(bets[1], client.kept()) == 0
    asked = len(api.requests)
    with pytest.raises(OddsNotFoundError):
        check(client, bets[1])
    assert len(api.requests) == asked

    # The main lines came with the whole sport's, and judge the spread. The game's own read says
    # that it may be off.
    assert spent == 1
    assert judged(found).leg.chance.books == 4
    assert found.missed == MORE_LINES_GONE
    assert str(refused.value) == (
        "The odds provider no longer has Dallas Cowboys at Kansas City Chiefs, which may have been "
        "postponed or moved, so this price cannot be checked. The list of games is kept for an "
        "hour: to look again, read the prices after that, or with --refresh on the command line."
    )


def test_a_game_the_prices_do_not_hold_cannot_be_judged(
    api: FakeOddsApi, client: TheOddsApiClient
) -> None:
    api.routes[ODDS_PATH] = [event_json(OTHER_EVENT_ID, home_team="Detroit Lions")]

    found, spent = check(client, typed(client))

    assert spent == 1
    assert found.judged.unjudged is not None
    assert found.judged.unjudged.why is Why.NO_MARKET


def test_a_game_that_has_started_costs_nothing(api: FakeOddsApi, client: TheOddsApiClient) -> None:
    api.routes[EVENTS_PATH] = [event_json(commence_time="2026-12-10T20:00:00Z")]

    with pytest.raises(TypedPriceError, match="has kicked off"):
        typed(client)

    assert api.used == 0


# The owner's log, rules and list.


def on_the_game(**values: Any) -> Bet:
    """An open bet on the made-up game, placed after the tests' own one."""
    return logged_bet(
        **({"event_id": EVENT_ID, "kickoff": datetime.fromisoformat(KICKOFF)} | values)
    )


def test_a_bet_in_the_log_gets_no_stake(client: TheOddsApiClient) -> None:
    there = on_the_game(id=9, book="fanatics", odds=105)
    asked: list[SmartBet] = []

    def in_log(bet: SmartBet) -> list[Bet]:
        asked.append(bet)
        return [there]

    found, _ = check(client, typed(client), log=[there], in_log=in_log)

    assert verdict(found) is Verdict.LOGGED
    assert judged(found).logged == 9
    assert judged(found).stake is None
    assert [bet.leg.market for bet in asked] == ["spreads"]


@pytest.mark.parametrize("name", ["backer", "QUINN BACKER", "Quinn Backer Jr", "Quinn Backer Jr."])
def test_a_prop_in_the_log_is_known_however_its_player_is_written(
    client: TheOddsApiClient, name: str
) -> None:
    """The log keeps the name as it was typed, and a check has it as a book writes it."""
    prop = {"book": "fanatics", "market": "player_pass_yds", "selection": "Over"}
    there = on_the_game(id=9, player=name, point=250.5, **prop)
    others = [
        on_the_game(id=2, player="Another Passer", point=250.5, **prop),
        on_the_game(id=3, player=name, point=251.5, **prop),
        on_the_game(id=4, player=name, point=250.5, **prop | {"book": "fanduel"}),
    ]

    def logged(*bets: Bet) -> int | None:
        log = LoggedBets(bets, bets)
        found, _ = check(
            client, passer(client), log=bets, in_log=lambda bet: smart_bet_in(log, bet, NOW)
        )
        return judged(found).logged

    assert logged(*others, there) == 9
    assert logged(*others) is None


def test_a_bet_logged_in_the_main_market_is_known_once_its_side_is_there_at_two_prices(
    api: FakeOddsApi, client: TheOddsApiClient
) -> None:
    twice = sides("player_pass_yds", ("Over", -110, 250.5), ("Over", +150, 250.5), who=PASSER)
    add(api, "fanduel", twice, more_yards(250.5, +115))
    # Too few other books have his number as their main one, so the lines at others are read.
    books_of(api)[0]["markets"] = [yards(252.5), more_yards(250.5, -110)]
    prop = {"book": "fanduel", "market": "player_pass_yds", "selection": "Over"}
    there = on_the_game(id=9, player=PASSER, point=250.5, **prop)
    log = LoggedBets([there], [there])
    bet = replace(passer(client, odds="+115"), book="fanduel")

    found, _ = check(client, bet, log=[there], in_log=lambda each: smart_bet_in(log, each, NOW))

    assert judged(found).leg.market == "player_pass_yds_alternate"
    assert verdict(found) is Verdict.LOGGED
    assert judged(found).logged == 9


def test_lines_at_other_numbers_are_not_read_to_see_where_a_bet_is_logged(
    api: FakeOddsApi, client: TheOddsApiClient
) -> None:
    """Enough other books have his number, so the second credit is not spent."""
    twice = sides("player_pass_yds", ("Over", -110, 250.5), ("Over", +150, 250.5), who=PASSER)
    add(api, "fanduel", twice, more_yards(250.5, +115))

    found, spent = check(client, replace(passer(client, odds="+115"), book="fanduel"))

    assert spent == 1
    assert judged(found).leg.market == "player_pass_yds"
    assert found.judged.no_close == {"player_pass_yds"}


def test_a_part_of_a_name_that_fits_two_players_is_neither_of_them(
    api: FakeOddsApi, client: TheOddsApiClient
) -> None:
    for book in books_of(api):
        for market in book["markets"]:
            if market["key"] == "player_pass_yds":
                other = [each | {"description": "Tom Backer"} for each in market["outcomes"]]
                market["outcomes"] = [*market["outcomes"], *other]
    prop = {"book": "fanatics", "market": "player_pass_yds", "selection": "Over"}
    there = on_the_game(id=9, player="backer", point=250.5, **prop)
    log = LoggedBets([there], [there])
    bet = passer(client, player="Tom Backer")

    found, _ = check(client, bet, log=[there], in_log=lambda each: smart_bet_in(log, each, NOW))

    assert judged(found).logged is None
    assert found.on_game == (there,)


def test_a_bet_in_the_log_on_a_name_inside_the_players_is_not_his(
    client: TheOddsApiClient,
) -> None:
    """No book lists the one logged, which does not make the two one player."""
    prop = {"book": "fanatics", "market": "player_pass_yds", "selection": "Over"}
    there = on_the_game(id=9, player="Inn Backer", point=250.5, **prop)
    log = LoggedBets([there], [there])

    found, _ = check(
        client, passer(client), log=[there], in_log=lambda bet: smart_bet_in(log, bet, NOW)
    )

    assert judged(found).logged is None
    assert found.on_game == (there,)


def test_the_open_bets_on_the_game_hold_the_stake_and_are_listed(client: TheOddsApiClient) -> None:
    here = on_the_game(id=2, market="h2h", point=None, stake=4.5)
    with_it = parlay(EVENT_ID, "another-game", id=3, stake=0.25)
    log = [
        here,
        with_it,
        on_the_game(id=4, event_id="another-game", stake=5),
        settled("won", id=5, event_id=EVENT_ID),
    ]

    found, _ = check(client, typed(client), plan_for_budget(200.0, 5.0, log), log=log)

    assert found.on_game == (here, with_it)
    assert found.stake == pytest.approx(0.25)


def test_open_bets_matched_to_no_game_are_told_of(client: TheOddsApiClient) -> None:
    log = [
        on_the_game(id=2, event_id=None),
        on_the_game(id=3, event_id=None, kickoff=NOW - timedelta(days=1)),
        on_the_game(id=4, event_id=None, sport="basketball_nba"),
        parlay("another-game", id=5, leg_count=2),
        # It is counted on this game, whatever its other leg is on.
        parlay(EVENT_ID, id=6, leg_count=2),
    ]

    found, _ = check(client, typed(client), plan_for_budget(200.0, 5.0, log), log=log)

    assert found.unmatched == (2, 5)


def test_a_market_off_the_list_is_judged_and_marked(client: TheOddsApiClient) -> None:
    nothing = PaMarkets(frozenset())
    bet = typed(client)

    def listed(book: str, offered: PaMarkets) -> bool:
        found = check_typed(replace(bet, book=book), HOLD, client, NOW, offered, kept=client.kept())
        assert verdict(found) is Verdict.WORTH
        return found.listed

    assert listed("fanduel", EVERYTHING)
    assert not listed("fanduel", nothing)
    # The list cannot hold Fanatics, and the owner has its app open.
    assert listed("fanatics", nothing)
