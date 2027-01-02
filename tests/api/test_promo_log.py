"""Logging a bet the promotions page recommends: a play, or its hedge. Every game, player and
price is made up, and no bet here was ever placed."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from threading import Barrier
from typing import Any

import pytest
from fastapi.testclient import TestClient

from sportstools.api.engine import (
    PLAY_CHANGED,
    PLAY_NOT_KEPT,
    PROMOTION_GONE,
    Engine,
)
from sportstools.api.login import NOT_LOGGED_IN
from sportstools.api.reports import PlayLogIn
from sportstools.bets.closing import capturable, complete
from sportstools.bets.log import BetLogError, read_log, write_log
from sportstools.bets.models import Bet
from sportstools.config import Settings
from sportstools.projections.nflverse import NflverseError
from sportstools.promos.optimizer import TOO_LONG_TO_LOG
from sportstools.promos.plays import MANY_BETS, RECORDS_ONLY
from sportstools.sleeper.cache import MemoryCache
from sportstools.smart_bets.pushes import PastGame, PushChances
from tests.api.builders import (
    FROM_APP,
    Recorder,
    make_client,
    make_engine,
    make_settings,
    network_client,
)
from tests.bets.builders import bet as logged_bet
from tests.markets import BOOKS, MARKETS, SPORTS, write_markets
from tests.markets import entry as entry_listed
from tests.odds.fakes import (
    API_KEY,
    EVENT_ID,
    EVENT_ODDS_PATH,
    EVENTS_PATH,
    FUTURES,
    FUTURES_PATH,
    ODDS_PATH,
    OTHER_EVENT_ID,
    FakeOddsApi,
    book_json,
    event_json,
    futures_json,
    market_json,
    sports_json,
    whole_spread_json,
)

NOW = datetime(2026, 12, 10, 21, 0, tzinfo=UTC)
LOG = "/api/promos/log"
NBA_EVENTS = "/sports/basketball_nba/events"
NBA_ODDS = "/sports/basketball_nba/odds"
FUTURES_LISTED = entry_listed(BOOKS, FUTURES, ("outrights",))

BONUS_BET = """
[[promotion]]
name = "Sunday bonus bet"
book = "fanduel"
kind = "bonus_bet"
amount = 25
expires = 2026-12-20
"""


def entry(kind: str, *settings: str, name: str = "Made-up promotion") -> str:
    """One promotion at FanDuel, as the file has it."""
    lines = [f'name = "{name}"', 'book = "fanduel"', f'kind = "{kind}"', "expires = 2026-12-20"]
    return "\n".join(["", "[[promotion]]", *lines, *settings, ""])


BOOST = entry("profit_boost", "boost = 50", "max_stake = 10", "max_extra = 8", name="Any boost")
PARLAY_BOOST = entry("parlay_boost", "boost = 40", "legs = 2", "max_stake = 25", name="Two legs")
# Its best bet loses money on average: the odds it takes are all worse than fair.
POOR_BOOST = entry("profit_boost", "boost = 1", "max_stake = 10", name="Poor boost")


def moneyline(home: str, away: str, prices: tuple[float, float]) -> dict[str, Any]:
    sides = [{"name": home, "price": prices[0]}, {"name": away, "price": prices[1]}]
    return market_json("h2h", sides)


def first_game(cowboys: float = 2.7) -> dict[str, Any]:
    teams = ("Kansas City Chiefs", "Dallas Cowboys")
    return event_json(
        bookmakers=[
            book_json("fanduel", "FanDuel", [moneyline(*teams, (1.5, cowboys))]),
            book_json("draftkings", "DraftKings", [moneyline(*teams, (1.52, 2.6))]),
        ]
    )


def second_game() -> dict[str, Any]:
    teams = ("Detroit Lions", "Green Bay Packers")
    return event_json(
        OTHER_EVENT_ID,
        home_team=teams[0],
        away_team=teams[1],
        commence_time="2026-12-13T21:25:00Z",
        bookmakers=[
            book_json("fanduel", "FanDuel", [moneyline(*teams, (1.83, 2.0))]),
            book_json("draftkings", "DraftKings", [moneyline(*teams, (1.85, 1.98))]),
        ],
    )


def nba_game() -> dict[str, Any]:
    teams = ("Made-up Hoops", "Sample City")
    return event_json(
        "nba-game",
        sport_key="basketball_nba",
        home_team=teams[0],
        away_team=teams[1],
        commence_time="2026-12-14T00:00:00Z",
        bookmakers=[
            book_json("fanduel", "FanDuel", [moneyline(*teams, (1.6, 2.4))]),
            book_json("draftkings", "DraftKings", [moneyline(*teams, (1.62, 2.35))]),
        ],
    )


def listed(*games: dict[str, Any]) -> list[dict[str, Any]]:
    """The games as the free list has them, with no prices."""
    return [{key: value for key, value in game.items() if key != "bookmakers"} for game in games]


@pytest.fixture
def odds_api() -> FakeOddsApi:
    fake = FakeOddsApi()
    fake.now = NOW.timestamp()
    games = (first_game(), second_game())
    fake.routes = {
        EVENTS_PATH: listed(*games),
        ODDS_PATH: list(games),
        EVENT_ODDS_PATH: first_game(),
        NBA_EVENTS: listed(nba_game()),
        NBA_ODDS: [nba_game()],
        "/sports": sports_json(),
        FUTURES_PATH: futures_json(),
    }
    return fake


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    found = make_settings(tmp_path, odds_api_key=API_KEY)
    offered = "\n".join(
        [*(entry_listed(BOOKS, sport, MARKETS) for sport in SPORTS), FUTURES_LISTED]
    )
    write_markets(found.markets_file, offered)
    found.promos_file.write_text(BONUS_BET, encoding="utf-8")
    return found


@pytest.fixture
def engine(recorder: Recorder, settings: Settings, odds_api: FakeOddsApi) -> Engine:
    recorder.now = NOW
    prices = MemoryCache(clock=odds_api.clock)
    return make_engine(
        recorder, settings, prices=prices, odds=lambda cache: odds_api.client(cache=cache)
    )


@pytest.fixture
def client(engine: Engine) -> TestClient:
    return make_client(engine)


def flat(items: list[dict[str, Any]]) -> list[str]:
    """Every line of an outline, top to bottom."""
    return [line for item in items for line in (item["text"], *flat(item["items"]))]


def read_page(client: TestClient) -> dict[str, Any]:
    """Press the page's button that reads prices, and give the page it answers with."""
    response = client.post("/api/promos/prices", headers=FROM_APP)
    assert response.status_code == 200
    page: dict[str, Any] = response.json()
    return page


def only_play(page: dict[str, Any], kind: str = "play") -> dict[str, Any]:
    (found,) = [play for play in page["plays"] if play["kind"] == kind]
    play: dict[str, Any] = found
    return play


def press(client: TestClient, play: dict[str, Any], **changed: str) -> Any:
    """Press Log it under a bet, with the boxes as the report filled them unless changed."""
    body = {key: play[key] for key in ("promotion", "version", "odds", "stake")}
    return client.post(LOG, json=body | changed, headers=FROM_APP)


def logged(client: TestClient, play: dict[str, Any], settings: Settings, **changed: str) -> Bet:
    """The one bet in the log once Log it is pressed."""
    response = press(client, play, **changed)
    assert response.status_code == 200, response.text
    (bet,) = read_log(settings.bets_file)
    return bet


def test_each_bet_recommended_has_a_form_that_starts_at_the_report_s_price_and_stake(
    client: TestClient,
) -> None:
    page = read_page(client)

    play, hedge = page["plays"]
    card = page["promotions"][0]
    assert (play["promotion"], play["kind"], play["section"]) == ("Sunday bonus bet", "play", 0)
    assert play["bet"] == "Dallas Cowboys moneyline at FanDuel"
    assert (play["odds"], play["stake"], play["logged"]) == ("+170", "25.00", None)
    assert play["says"][0] == RECORDS_ONLY
    # Each form goes under the lines of its own bet, which give the price it starts at.
    under = card["items"][play["line"]]
    assert under["text"] == "Best play:"
    assert "Dallas Cowboys moneyline +170 at FanDuel" in flat(under["items"])
    assert (hedge["kind"], hedge["bet"]) == ("hedge", "Kansas City Chiefs moneyline at DraftKings")
    beneath = flat(card["items"][hedge["line"]]["items"])
    assert any(
        line.startswith(f"Hedge: ${hedge['stake']} on Kansas City Chiefs moneyline {hedge['odds']}")
        for line in beneath
    )


def test_before_prices_are_read_there_is_nothing_to_log(client: TestClient) -> None:
    page = client.get("/api/promos").json()

    assert (page["plays"], page["not_logged"]) == ([], [])


def test_without_a_promotions_file_there_is_nothing_to_log(
    client: TestClient, settings: Settings
) -> None:
    settings.promos_file.unlink()

    page = client.get("/api/promos").json()

    assert (page["plays"], page["not_logged"]) == ([], [])


def test_a_bonus_bet_s_play_is_logged_on_its_game_and_marked_as_one(
    client: TestClient, settings: Settings, odds_api: FakeOddsApi
) -> None:
    play = only_play(read_page(client))
    requests = len(odds_api.requests)

    response = press(client, play)

    assert response.status_code == 200
    assert flat(response.json()["lines"]) == [
        "Logged bet #1: Dallas Cowboys moneyline +170 at FanDuel, $25.00 bonus bet",
        "Dallas Cowboys at Kansas City Chiefs, Sun Dec 13, 1:00 PM EST",
        (
            "Press Read closing prices on the Bets page within an hour of kickoff to read its "
            "closing price."
        ),
    ]
    # It is worked out again from the prices kept, so it costs no credits.
    assert len(odds_api.requests) == requests
    (bet,) = read_log(settings.bets_file)
    assert (bet.event_id, bet.bonus_bet, bet.boost) == (EVENT_ID, True, None)
    assert bet.placed == NOW
    assert bet.notes == "Sunday bonus bet"
    assert capturable(bet)


def test_the_odds_and_the_stake_logged_are_the_owner_s(
    client: TestClient, settings: Settings
) -> None:
    play = only_play(read_page(client))

    bet = logged(client, play, settings, odds="165", stake="12.5")

    assert (bet.odds, bet.stake) == (165, 12.5)


def test_a_hedge_is_logged_as_an_ordinary_bet_at_the_other_book(
    client: TestClient, settings: Settings
) -> None:
    hedge = only_play(read_page(client), "hedge")

    bet = logged(client, hedge, settings)

    assert (bet.book, bet.selection, bet.event_id) == (
        "draftkings",
        "Kansas City Chiefs",
        EVENT_ID,
    )
    assert (bet.bonus_bet, bet.boost) == (False, None)
    assert bet.notes == "hedge for Sunday bonus bet"
    assert bet.stake == float(hedge["stake"])


@pytest.mark.parametrize(
    ("kind", "extra", "expected"),
    [
        ("bonus_bet", ("amount = 25",), {"bonus_bet": True}),
        (
            "profit_boost",
            ("boost = 50", "max_stake = 10", "max_extra = 8"),
            {"boost": 50, "boost_cap": 8},
        ),
        ("profit_boost", ("boost = 50", "max_stake = 10"), {"boost": 50, "boost_cap": None}),
        ("no_sweat", ("max_stake = 50",), {"stake": 50}),
        ("bet_and_get", ("stake = 30", "bonus = 20"), {"stake": 30}),
        ("early_win", ("margin = 10", "max_stake = 25"), {"sport": "basketball_nba"}),
        (
            "boosted_price",
            (
                'games = ["Cowboys"]',
                'market = "h2h"',
                'pick = "Dallas Cowboys"',
                "odds = 210",
                "max_stake = 20",
                "kickoff_to = 2026-12-13",
            ),
            {"odds": 210, "boost": None},
        ),
        (
            "bonus_bet",
            (
                "amount = 25",
                'sport = "americanfootball_nfl_super_bowl_winner"',
                'markets = ["outrights"]',
            ),
            {"market": "outrights", "event": "NFL Super Bowl Winner", "bonus_bet": True},
        ),
        (
            "parlay_boost",
            ("boost = 40", "legs = 2", "max_stake = 25", "max_extra = 9"),
            {"market": "parlay", "boost": 40, "boost_cap": 9, "leg_count": 2},
        ),
        (
            "parlay_insurance",
            ("legs = 2", "max_stake = 25"),
            {"market": "parlay", "boost": None, "leg_count": 2},
        ),
    ],
)
def test_every_kind_with_one_bet_to_place_can_be_logged(
    client: TestClient,
    settings: Settings,
    kind: str,
    extra: tuple[str, ...],
    expected: dict[str, object],
) -> None:
    settings.promos_file.write_text(entry(kind, *extra), encoding="utf-8")
    page = read_page(client)
    play = only_play(page)

    bet = logged(client, play, settings)

    assert {name: getattr(bet, name) for name in expected} == expected
    assert bet.notes == "Made-up promotion"
    assert f"{bet.stake:.2f}" == play["stake"]
    assert page["not_logged"] == []


@pytest.mark.parametrize(
    ("kind", "extra"),
    [
        ("deposit_match", ("amount = 100", "playthrough = 1")),
        ("bet_and_get", ("stake = 30", "bonus = 20", "over_several_bets = true")),
    ],
)
def test_wagering_over_many_bets_says_why_it_has_no_form(
    client: TestClient, settings: Settings, kind: str, extra: tuple[str, ...]
) -> None:
    settings.promos_file.write_text(BONUS_BET + entry(kind, *extra), encoding="utf-8")

    page = read_page(client)

    assert {play["section"] for play in page["plays"]} == {0}
    (why,) = page["not_logged"]
    assert (why["section"], why["text"]) == (1, MANY_BETS)
    assert page["promotions"][1]["items"][why["line"]]["text"] == "Best play:"


def test_a_hedge_on_another_bet_has_that_bet_s_form_above_its_own(
    client: TestClient, settings: Settings
) -> None:
    boost = entry("profit_boost", "boost = 100", "max_stake = 10", "parlays = true")
    settings.promos_file.write_text(boost, encoding="utf-8")
    page = read_page(client)
    lines = page["promotions"][0]["items"]

    answers = [press(client, play).status_code for play in page["plays"]]

    # The best play is a parlay, which has no hedge, so the hedged use starts with a single.
    assert [play["kind"] for play in page["plays"]] == ["play", "first", "hedge"]
    assert [lines[play["line"]]["text"] for play in page["plays"]] == [
        "Best parlay, one leg from each game:",
        "With a hedge, on a different bet:",
        "With a hedge, on a different bet:",
    ]
    assert answers == [200, 200, 200]
    assert [bet.boost for bet in read_log(settings.bets_file)] == [100, 100, None]


def test_a_parlay_across_games_keeps_every_leg_on_its_game_and_can_get_a_close(
    client: TestClient, settings: Settings
) -> None:
    settings.promos_file.write_text(PARLAY_BOOST, encoding="utf-8")
    play = only_play(read_page(client))

    response = press(client, play)

    assert flat(response.json()["lines"])[-1] == (
        "Press Read closing prices on the Bets page within an hour of each leg's kickoff to read "
        "its closing price."
    )
    (bet,) = read_log(settings.bets_file)
    assert [leg.event_id for leg in bet.legs] == [EVENT_ID, OTHER_EVENT_ID]
    assert complete(bet)
    assert capturable(bet)


def test_a_parlay_across_two_sports_keeps_each_leg_s_own(
    client: TestClient, settings: Settings, odds_api: FakeOddsApi
) -> None:
    sports = 'sport = ["americanfootball_nfl", "basketball_nba"]'
    settings.promos_file.write_text(
        entry("parlay_boost", "boost = 40", "legs = 2", "max_stake = 25", sports),
        encoding="utf-8",
    )
    odds_api.routes[ODDS_PATH] = [second_game()]
    odds_api.routes[EVENTS_PATH] = listed(second_game())

    bet = logged(client, only_play(read_page(client)), settings)

    assert [(leg.event_id, leg.sport) for leg in bet.legs] == [
        (OTHER_EVENT_ID, None),
        ("nba-game", "basketball_nba"),
    ]


def test_a_futures_bet_says_it_gets_no_closing_price(
    client: TestClient, settings: Settings
) -> None:
    futures = ('sport = "americanfootball_nfl_super_bowl_winner"', 'markets = ["outrights"]')
    settings.promos_file.write_text(entry("bonus_bet", "amount = 25", *futures), encoding="utf-8")
    page = read_page(client)

    response = press(client, only_play(page))

    lines = flat(response.json()["lines"])
    assert [play["kind"] for play in page["plays"]] == ["play"]
    assert lines[0].startswith("Logged bet #1: ")
    assert lines[-1].startswith("It will not get a closing price: ")


def test_a_player_prop_is_logged_with_its_player_and_can_get_a_close(
    client: TestClient, settings: Settings, odds_api: FakeOddsApi
) -> None:
    def passing(over: float, under: float) -> dict[str, Any]:
        player = {"description": "Quinn Backer", "point": 251.5}
        sides = [
            {"name": "Over", "price": over} | player,
            {"name": "Under", "price": under} | player,
        ]
        return market_json("player_pass_yds", sides)

    settings.promos_file.write_text(
        entry("profit_boost", "boost = 50", "max_stake = 10", 'markets = ["player_pass_yds"]'),
        encoding="utf-8",
    )
    odds_api.routes[EVENTS_PATH] = listed(first_game())
    odds_api.routes[EVENT_ODDS_PATH] = event_json(
        bookmakers=[
            book_json("fanduel", "FanDuel", [passing(1.95, 1.87)]),
            book_json("draftkings", "DraftKings", [passing(1.91, 1.91)]),
        ]
    )

    bet = logged(client, only_play(read_page(client)), settings)

    assert (bet.market, bet.player, bet.selection, bet.point) == (
        "player_pass_yds",
        "Quinn Backer",
        "Over",
        251.5,
    )
    assert capturable(bet)


def passing(player: str, over: float = 1.91, under: float = 1.91) -> dict[str, Any]:
    on_him = {"description": player, "point": 251.5}
    sides = [{"name": "Over", "price": over} | on_him, {"name": "Under", "price": under} | on_him]
    return market_json("player_pass_yds", sides)


def both(*markets: dict[str, Any]) -> dict[str, Any]:
    """One market of a book with the players of each of these."""
    return market_json("player_pass_yds", [side for each in markets for side in each["outcomes"]])


@pytest.mark.parametrize(
    ("books", "two"),
    [
        # Each book lists both, so the father's bet is not the son's.
        ((("Quinn Backer",), ("Quinn Backer",)), True),
        # One book that does is enough, and the other writes the son's name without a stop.
        ((("Quinn Backer",), ()), True),
        # No book lists two, so the name in the log was only typed without its "Jr.".
        (((), ()), False),
    ],
    ids=["at both books", "at one book", "no father"],
)
def test_a_bet_on_a_son_is_not_the_one_in_the_log_on_his_father(
    client: TestClient,
    settings: Settings,
    odds_api: FakeOddsApi,
    books: tuple[tuple[str, ...], tuple[str, ...]],
    two: bool,
) -> None:
    settings.promos_file.write_text(
        entry("profit_boost", "boost = 50", "max_stake = 10", 'markets = ["player_pass_yds"]'),
        encoding="utf-8",
    )
    fanduel, draftkings = ([passing(name) for name in names] for names in books)
    odds_api.routes[EVENTS_PATH] = listed(first_game())
    odds_api.routes[EVENT_ODDS_PATH] = event_json(
        bookmakers=[
            book_json(
                "fanduel", "FanDuel", [both(passing("Quinn Backer Jr.", 2.3, 1.62), *fanduel)]
            ),
            book_json("draftkings", "DraftKings", [both(passing("Quinn Backer Jr"), *draftkings)]),
        ]
    )
    father = logged_bet(
        market="player_pass_yds",
        selection="Over",
        player="Quinn Backer",
        point=251.5,
        boost=50,
        notes="Made-up promotion",
    )
    write_log(settings.bets_file, [father])

    play = only_play(read_page(client))
    response = press(client, play)
    again = press(client, play)

    assert play["bet"] == "Quinn Backer Jr. passing yards: Over 251.5 at FanDuel"
    numbered = "This bet is in your log{}, as bet #{}"
    if two:
        assert play["logged"] is None
        assert response.status_code == 200, response.text
        assert [bet.player for bet in read_log(settings.bets_file)] == [
            "Quinn Backer",
            "Quinn Backer Jr.",
        ]
        assert numbered.format(" already", 2) in again.json()["detail"]
        known = only_play(client.get("/api/promos").json())
        assert known["logged"] == f"{numbered.format('', 2)}."
    else:
        assert play["logged"] == f"{numbered.format('', 1)}."
        assert numbered.format(" already", 1) in response.json()["detail"]
    assert again.status_code == 409


def test_a_play_that_loses_money_on_average_can_be_logged_and_the_page_still_says_so(
    client: TestClient, settings: Settings
) -> None:
    settings.promos_file.write_text(POOR_BOOST, encoding="utf-8")
    page = read_page(client)
    play = only_play(page)

    bet = logged(client, play, settings)

    assert "Not worth using at these prices: even the best bet loses money on average." in flat(
        page["promotions"]
    )
    assert bet.boost == 1


@pytest.mark.parametrize(
    ("changed", "says"),
    [
        ({"stake": "15"}, "Its stake is over the $10.00 the promotion takes."),
        ({}, None),
    ],
)
def test_a_boosted_bet_over_its_most_stake_is_logged_with_a_line_to_check(
    client: TestClient, settings: Settings, changed: dict[str, str], says: str | None
) -> None:
    settings.promos_file.write_text(BOOST, encoding="utf-8")
    play = only_play(read_page(client))

    response = press(client, play, **changed)

    lines = flat(response.json()["lines"])
    assert response.status_code == 200
    assert len(read_log(settings.bets_file)) == 1
    assert any("Check that the app has applied the boost." in line for line in lines) == (
        says is not None
    )
    if says is not None:
        assert lines[-1].startswith(says)


# A bet that is not logged


def test_a_double_press_logs_the_bet_once(client: TestClient, settings: Settings) -> None:
    play = only_play(read_page(client))
    first = press(client, play)

    # The second press gives the odds another way, as a page loaded again and corrected might.
    second = press(client, play, odds="+168")

    assert first.status_code == 200
    assert second.status_code == 409
    assert second.json() == {
        "detail": (
            "This bet is in your log already, as bet #1, so it was not logged again: Dallas "
            "Cowboys moneyline +170 at FanDuel, $25.00 bonus bet. If you placed it twice, log the "
            "second with Add a bet, on the Bets page."
        )
    }
    assert len(read_log(settings.bets_file)) == 1


def test_two_presses_at_once_log_the_bet_once(
    client: TestClient, engine: Engine, settings: Settings
) -> None:
    play = only_play(read_page(client))
    placed = PlayLogIn(promotion=play["promotion"], version=play["version"], odds=170.0, stake=25.0)
    start = Barrier(2)

    def log_it() -> bool:
        start.wait(timeout=10)
        try:
            engine.log_play(placed)
        except BetLogError:
            return False
        return True

    with ThreadPoolExecutor(2) as presses:
        answers = [press.result() for press in [presses.submit(log_it) for _ in range(2)]]

    assert sorted(answers) == [False, True]
    assert len(read_log(settings.bets_file)) == 1


def test_the_page_says_which_bets_are_in_the_log(client: TestClient) -> None:
    play = only_play(read_page(client))
    press(client, play)

    page = client.get("/api/promos").json()

    assert only_play(page)["logged"] == "This bet is in your log, as bet #1."
    assert only_play(page, "hedge")["logged"] is None


def test_a_parlay_in_the_log_is_known_after_a_game_moves_past_its_other_leg_s(
    client: TestClient, settings: Settings, odds_api: FakeOddsApi, recorder: Recorder
) -> None:
    settings.promos_file.write_text(PARLAY_BOOST, encoding="utf-8")
    press(client, only_play(read_page(client)))
    recorder.now += timedelta(minutes=11)
    odds_api.now += 11 * 60
    moved = first_game() | {"commence_time": "2026-12-14T01:20:00Z"}
    odds_api.routes[ODDS_PATH] = [moved, second_game()]

    play = only_play(read_page(client))
    response = press(client, play)

    assert play["bet"].startswith("Green Bay Packers moneyline + ")
    assert play["logged"] == "This bet is in your log, as bet #1."
    assert response.status_code == 409
    assert len(read_log(settings.bets_file)) == 1


def test_a_bet_removed_from_the_log_can_be_logged_again(
    client: TestClient, settings: Settings
) -> None:
    play = only_play(read_page(client))
    press(client, play)
    settings.bets_file.unlink()

    response = press(client, play)

    assert response.status_code == 200


def test_two_promotions_on_the_same_bet_are_each_logged(
    client: TestClient, settings: Settings
) -> None:
    second = BONUS_BET.replace("Sunday bonus bet", "Another bonus bet")
    settings.promos_file.write_text(BONUS_BET + second, encoding="utf-8")
    page = read_page(client)
    both = [play for play in page["plays"] if play["kind"] == "play"]

    answers = [press(client, play).status_code for play in both]

    assert both[0]["bet"] == both[1]["bet"]
    assert answers == [200, 200]
    assert [bet.notes for bet in read_log(settings.bets_file)] == [
        "Sunday bonus bet",
        "Another bonus bet",
    ]


def test_a_note_changed_to_another_promotion_s_leaves_the_first_one_s_bet_to_log(
    client: TestClient, settings: Settings
) -> None:
    like_it = BONUS_BET.replace("Sunday bonus bet", "Another bonus bet")
    settings.promos_file.write_text(BONUS_BET + like_it, encoding="utf-8")
    page = read_page(client)
    first = next(play for play in page["plays"] if play["promotion"] == "Sunday bonus bet")
    press(client, first)
    (kept,) = client.get("/api/bets").json()["bets"]
    change = {"version": kept["version"], "note": "Another bonus bet"}

    corrected = client.post("/api/bets/1/edit", json=change, headers=FROM_APP)
    after = client.get("/api/promos").json()["plays"]
    again = press(client, first)

    assert corrected.status_code == 200, corrected.text
    said = {play["promotion"]: play["logged"] for play in after if play["kind"] == "play"}
    assert said == {
        "Sunday bonus bet": None,
        "Another bonus bet": "This bet is in your log, as bet #1.",
    }
    assert again.status_code == 200, again.text
    notes = [bet.notes for bet in read_log(settings.bets_file)]
    assert notes == ["Another bonus bet", "Sunday bonus bet"]


def test_a_promotion_on_fewer_markets_than_the_others_is_logged_from_the_same_prices(
    client: TestClient, settings: Settings
) -> None:
    # The prices were read for every promotion at once: this one takes moneylines alone.
    settings.promos_file.write_text(
        BONUS_BET + entry("no_sweat", "max_stake = 20", 'markets = ["h2h"]', name="Moneylines"),
        encoding="utf-8",
    )
    (play,) = [
        each
        for each in read_page(client)["plays"]
        if (each["promotion"], each["kind"]) == ("Moneylines", "play")
    ]

    bet = logged(client, play, settings)

    assert bet.notes == "Moneylines"


def test_a_bet_no_longer_recommended_is_not_logged(
    client: TestClient, settings: Settings, odds_api: FakeOddsApi, recorder: Recorder
) -> None:
    play = only_play(read_page(client))
    # Eleven minutes on, another underdog is the longest price.
    recorder.now += timedelta(minutes=11)
    odds_api.now += 11 * 60
    odds_api.routes[ODDS_PATH] = [first_game(cowboys=1.4), second_game()]
    read_page(client)

    response = press(client, play)

    assert response.status_code == 409
    assert response.json() == {"detail": PLAY_CHANGED}
    assert not settings.bets_file.exists()


def test_a_bet_still_recommended_at_another_price_is_logged_at_the_owner_s(
    client: TestClient, settings: Settings, odds_api: FakeOddsApi, recorder: Recorder
) -> None:
    play = only_play(read_page(client))
    recorder.now += timedelta(minutes=11)
    odds_api.now += 11 * 60
    odds_api.routes[ODDS_PATH] = [first_game(cowboys=2.65), second_game()]
    read_page(client)

    bet = logged(client, play, settings)

    assert bet.odds == 170


def test_a_bet_whose_game_has_kicked_off_is_not_logged_from_the_page(
    client: TestClient, settings: Settings, odds_api: FakeOddsApi, recorder: Recorder
) -> None:
    kickoff = datetime(2026, 12, 13, 18, 0, tzinfo=UTC)
    recorder.now = kickoff - timedelta(minutes=5)
    odds_api.now = recorder.now.timestamp()
    play = only_play(read_page(client))
    recorder.now = kickoff + timedelta(minutes=5)

    response = press(client, play)

    assert response.status_code == 409
    assert response.json() == {"detail": PLAY_CHANGED}
    assert not settings.bets_file.exists()


def test_a_boost_changed_in_the_file_is_not_logged_with_the_old_one(
    client: TestClient, settings: Settings
) -> None:
    settings.promos_file.write_text(BOOST, encoding="utf-8")
    play = only_play(read_page(client))
    settings.promos_file.write_text(BOOST.replace("boost = 50", "boost = 30"), encoding="utf-8")

    response = press(client, play)

    assert response.status_code == 409
    assert response.json() == {"detail": PLAY_CHANGED}


@pytest.mark.parametrize("gone", ["taken out", "expired", "no file"])
def test_a_promotion_that_is_gone_logs_nothing(
    client: TestClient, settings: Settings, recorder: Recorder, gone: str
) -> None:
    play = only_play(read_page(client))
    if gone == "taken out":
        settings.promos_file.write_text(PARLAY_BOOST, encoding="utf-8")
    elif gone == "expired":
        settings.promos_file.write_text(
            BONUS_BET.replace("2026-12-20", "2026-12-09"), encoding="utf-8"
        )
    else:
        settings.promos_file.unlink()

    response = press(client, play)

    assert response.status_code == 409
    assert response.json() == {"detail": PROMOTION_GONE}
    assert not settings.bets_file.exists()


def test_a_bet_whose_prices_are_no_longer_kept_is_not_logged(
    client: TestClient, settings: Settings, odds_api: FakeOddsApi, recorder: Recorder
) -> None:
    play = only_play(read_page(client))
    recorder.now += timedelta(hours=25)
    odds_api.now += 25 * 3600

    response = press(client, play)

    assert response.status_code == 409
    assert response.json() == {"detail": PLAY_NOT_KEPT}
    assert not settings.bets_file.exists()


@pytest.mark.parametrize(
    ("changed", "problem"),
    [
        ({"odds": "+50"}, "American odds are at least +100 or at most -100, not 50.0."),
        (
            {"odds": "+170000"},
            "Odds of +170,000 are past the limit of -100,000 or +100,000, so they are taken "
            "to be a typo.",
        ),
        ({"odds": "evens"}, "The odds are a number, such as -110 or +150."),
        ({"odds": ""}, "The odds are a number, such as -110 or +150."),
        ({"stake": "0"}, "The stake is a number of dollars, more than 0."),
        ({"stake": "ten"}, "The stake is a number of dollars, more than 0."),
        ({"version": ""}, "version"),
    ],
)
def test_odds_or_a_stake_that_cannot_be_used_is_refused_in_plain_words(
    client: TestClient, settings: Settings, changed: dict[str, str], problem: str
) -> None:
    play = only_play(read_page(client))

    response = press(client, play, **changed)

    assert response.status_code in {409, 422}
    assert problem in str(response.json()["detail"])
    assert not settings.bets_file.exists()


def even_game(number: int) -> dict[str, Any]:
    """A made-up game with each side at -110 at both books."""
    teams = (f"Home Side {number}", f"Away Side {number}")
    return event_json(
        f"even-game-{number}",
        home_team=teams[0],
        away_team=teams[1],
        commence_time="2026-12-13T18:00:00Z",
        bookmakers=[
            book_json(key, title, [moneyline(*teams, (1.91, 1.91))])
            for key, title in (("fanduel", "FanDuel"), ("draftkings", "DraftKings"))
        ],
    )


def test_a_parlay_past_the_odds_limit_is_not_recommended(
    client: TestClient, settings: Settings, odds_api: FakeOddsApi
) -> None:
    games = [even_game(number) for number in range(11)]
    odds_api.routes[ODDS_PATH] = games
    odds_api.routes[EVENTS_PATH] = listed(*games)
    settings.promos_file.write_text(
        entry("parlay_insurance", "legs = 11", "max_stake = 25"), encoding="utf-8"
    )

    page = read_page(client)

    # Eleven legs at -110 come to about +123,315, past the +100,000 the log takes, so the
    # page recommends no bet it could not log, as the owner chose on 2026-12-25, and says why.
    assert page["plays"] == []
    assert TOO_LONG_TO_LOG.format(legs=11) in str(page)


def test_a_parlay_inside_the_odds_limit_is_recommended(
    client: TestClient, settings: Settings, odds_api: FakeOddsApi
) -> None:
    games = [even_game(number) for number in range(10)]
    odds_api.routes[ODDS_PATH] = games
    odds_api.routes[EVENTS_PATH] = listed(*games)
    settings.promos_file.write_text(
        entry("parlay_insurance", "legs = 10", "max_stake = 25"), encoding="utf-8"
    )
    play = only_play(read_page(client))

    # Ten legs at -110 come to about +64,515, inside the limit, so it is offered and logged.
    assert play["odds"] == "+64515"
    assert logged(client, play, settings).odds == 64515


def test_a_box_left_out_is_refused(client: TestClient, settings: Settings) -> None:
    play = only_play(read_page(client))
    body = {"promotion": play["promotion"], "version": play["version"], "odds": "+170"}

    response = client.post(LOG, json=body, headers=FROM_APP)

    assert response.status_code == 422
    assert "The bet needs its stake." in str(response.json()["detail"])
    assert not settings.bets_file.exists()


def test_the_form_takes_nothing_but_the_odds_and_the_stake(
    client: TestClient, settings: Settings
) -> None:
    play = only_play(read_page(client))

    response = press(client, play, book="draftkings")

    assert response.status_code == 422
    assert not settings.bets_file.exists()


NOT_A_LOG = "not,a,bet,log\n1,2,3,4\n"


def test_a_log_that_cannot_be_read_stops_no_recommendation_but_takes_no_bet(
    client: TestClient, settings: Settings
) -> None:
    settings.bets_file.write_text(NOT_A_LOG, encoding="utf-8")
    before = settings.bets_file.read_bytes()
    page = read_page(client)
    play = only_play(page)

    response = press(client, play)

    assert play["logged"] is None
    # The reason does not say where the log is on the server.
    assert page["log_unread"] == (
        "Your bet log could not be read, so no bet on this page is looked for in it, and one you "
        "have logged already is shown as if you had not. The reason: the bet log has problems: "
        "it has no placed column, and 11 more problems."
    )
    assert str(settings.bets_file) not in str(page)
    assert response.status_code == 409
    assert settings.bets_file.read_bytes() == before


def test_the_page_says_nothing_of_a_log_it_read_or_had_no_bet_to_look_for_in(
    client: TestClient, settings: Settings
) -> None:
    no_log_yet = read_page(client)
    press(client, only_play(no_log_yet))
    read = client.get("/api/promos").json()
    settings.bets_file.write_text(NOT_A_LOG, encoding="utf-8")
    many_bets = entry("deposit_match", "amount = 100", "playthrough = 1")
    settings.promos_file.write_text(many_bets, encoding="utf-8")
    no_bet = read_page(client)

    assert only_play(read)["logged"] == "This bet is in your log, as bet #1."
    assert (no_bet["plays"], no_bet["prices"]["read"]) == ([], True)
    assert [page["log_unread"] for page in (no_log_yet, read, no_bet)] == [None, None, None]


def test_with_rules_a_log_that_cannot_be_read_stops_the_page_with_the_reason(
    client: TestClient, settings: Settings
) -> None:
    settings.bankroll_file.write_text(
        "budget = 500\nmax_stake = 50\nloss_limit = 100\n", encoding="utf-8"
    )
    read_page(client)
    settings.bets_file.write_text(NOT_A_LOG, encoding="utf-8")

    response = client.get("/api/promos")

    assert response.status_code == 409
    assert response.json()["detail"].startswith("The bet log at ")


def test_only_the_web_app_can_log_a_recommended_bet(client: TestClient, settings: Settings) -> None:
    play = only_play(read_page(client))
    body = {key: play[key] for key in ("promotion", "version", "odds", "stake")}

    response = client.post(LOG, json=body)

    assert response.status_code == 403
    assert not settings.bets_file.exists()


def test_logging_a_recommended_bet_needs_a_login_on_a_network(
    engine: Engine, settings: Settings
) -> None:
    body = {"promotion": "Sunday bonus bet", "version": "0" * 16, "odds": "+170", "stake": "25"}

    response = network_client(engine).post(LOG, json=body, headers=FROM_APP)

    assert response.status_code == 401
    assert response.json() == {"detail": NOT_LOGGED_IN}
    assert not settings.bets_file.exists()


class PastResults:
    """nflverse's results, as an engine reads them: ten made-up games closed at a spread of 3,
    one of which landed on it. They cannot be read while `offline`."""

    def __init__(self) -> None:
        self.offline = False

    def __call__(self, today: date) -> PushChances:
        if self.offline:
            raise NflverseError("Could not load nflverse's results: offline")
        return PushChances([PastGame(2024, 3.0, 3 if n == 0 else 7, None, 44) for n in range(10)])


@pytest.fixture
def results() -> PastResults:
    return PastResults()


@pytest.fixture
def push_client(
    recorder: Recorder, settings: Settings, odds_api: FakeOddsApi, results: PastResults
) -> TestClient:
    """The page with a boost on a game whose spread of 3 or total of 44.5 is picked by whether
    the chance of a push is counted."""
    settings.promos_file.write_text(
        entry("profit_boost", "boost = 30", "max_stake = 50"), encoding="utf-8"
    )
    odds_api.routes[ODDS_PATH] = [whole_spread_json()]
    recorder.now = NOW
    engine = make_engine(
        recorder,
        settings,
        prices=MemoryCache(clock=odds_api.clock),
        odds=lambda cache: odds_api.client(cache=cache),
        pushes=results,
    )
    return make_client(engine)


def test_the_bet_logged_is_the_one_shown_with_the_chance_of_a_push_counted(
    push_client: TestClient, settings: Settings
) -> None:
    client = push_client
    play = only_play(read_page(client))

    bet = logged(client, play, settings)

    # Without the push the spread of 3 is worth more, and logging the total shown would be
    # refused as a bet no longer recommended.
    assert play["bet"] == "Over 44.5 at FanDuel"
    assert (bet.market, bet.selection, bet.point) == ("totals", "Over", 44.5)


def alternate_game() -> tuple[dict[str, Any], dict[str, Any]]:
    """A game whose underdog of 7 gives 3 at +320 in an alternate line, as read for every game
    at once and on its own: its main spread, and its alternate spreads and totals."""
    teams = ("Kansas City Chiefs", "Dallas Cowboys")

    def spreads(key: str, *lines: tuple[float, float, float]) -> dict[str, Any]:
        sides = [
            {"name": name, "price": price, "point": points}
            for point, home, away in lines
            for name, price, points in zip(teams, (home, away), (point, -point), strict=True)
        ]
        return market_json(key, sides)

    def book(key: str, title: str, far: tuple[float, float], under: float) -> dict[str, Any]:
        total = [
            {"name": name, "price": price, "point": 44.0}
            for name, price in (("Over", 1.9259), ("Under", under))
        ]
        # The most even of the alternates is not the main line, which is the game's own spread.
        lines = ((-3.5, 1.8, 1.8), (3.0, *far))
        alternates = [spreads("alternate_spreads", *lines), market_json("alternate_totals", total)]
        return book_json(key, title, alternates)

    main = [
        book_json(key, title, [spreads("spreads", (-7.0, 1.91, 1.91))])
        for key, title in (("fanduel", "FanDuel"), ("draftkings", "DraftKings"))
    ]
    alone = [
        book("fanduel", "FanDuel", (1.2326, 4.2), 1.877),
        book("draftkings", "DraftKings", (1.25, 4.1), 1.8929),
    ]
    return event_json(bookmakers=main), event_json(bookmakers=alone)


def test_a_bet_shown_on_an_alternate_spread_far_from_its_game_s_own_is_the_one_logged(
    recorder: Recorder, settings: Settings, odds_api: FakeOddsApi
) -> None:
    # Either side won by 3 in a tenth of the games closed at 3, and the underdog in a twentieth
    # of those closed at 7. A tenth of them all landed on a total of 44. Only by the twentieth is
    # the spread the better bet: not with the line's number or its most even alternate in place
    # of the main spread, which only the other promotion reads, and not with no push counted.
    closed = {3.0: [3, 3, -3, -3, *[20] * 16], 7.0: [-3, *[20] * 19]}
    past = PushChances(
        [
            PastGame(2024, line, margin, 44.0, 44 if n < 2 else 50)
            for line, margins in closed.items()
            for n, margin in enumerate(margins)
        ],
        min_games=20,
    )
    sizes = ("boost = 30", "max_stake = 50")
    alternates = 'markets = ["alternate_spreads", "alternate_totals"]'
    settings.promos_file.write_text(
        entry("profit_boost", *sizes, alternates, name="Any line")
        + entry("profit_boost", *sizes, 'markets = ["spreads"]', name="Main spread"),
        encoding="utf-8",
    )
    everywhere, alone = alternate_game()
    odds_api.routes |= {
        EVENTS_PATH: listed(everywhere),
        ODDS_PATH: [everywhere],
        EVENT_ODDS_PATH: alone,
    }
    recorder.now = NOW
    engine = make_engine(
        recorder,
        settings,
        prices=MemoryCache(clock=odds_api.clock),
        odds=lambda cache: odds_api.client(cache=cache),
        pushes=lambda _: past,
    )
    client = make_client(engine)

    page = read_page(client)
    (play,) = [
        each for each in page["plays"] if (each["promotion"], each["kind"]) == ("Any line", "play")
    ]
    bet = logged(client, play, settings)

    assert play["bet"] == "Dallas Cowboys -3 at FanDuel"
    said = "\n".join(flat(page["promotions"]))
    assert (
        "5.0% of the 20 NFL games in 2024 that closed at this game's spread of 7 ended with the "
        "underdog winning by exactly 3."
    ) in said
    assert (bet.market, bet.selection, bet.point) == ("alternate_spreads", "Dallas Cowboys", -3.0)


def test_a_bonus_bet_on_an_alternate_line_is_logged_by_its_own_market(
    recorder: Recorder, settings: Settings, odds_api: FakeOddsApi
) -> None:
    settings.promos_file.write_text(
        entry(
            "bonus_bet",
            "amount = 25",
            'markets = ["spreads", "alternate_spreads"]',
            name="Bonus bet",
        ),
        encoding="utf-8",
    )
    everywhere, alone = alternate_game()
    odds_api.routes |= {
        EVENTS_PATH: listed(everywhere),
        ODDS_PATH: [everywhere],
        EVENT_ODDS_PATH: alone,
    }
    recorder.now = NOW
    engine = make_engine(
        recorder,
        settings,
        prices=MemoryCache(clock=odds_api.clock),
        odds=lambda cache: odds_api.client(cache=cache),
    )
    client = make_client(engine)

    (play,) = [each for each in read_page(client)["plays"] if each["kind"] == "play"]
    bet = logged(client, play, settings)

    # The long side of the alternate line, and not the main spread at near even odds.
    assert play["bet"] == "Dallas Cowboys -3 at FanDuel"
    assert (bet.market, bet.selection, bet.point) == ("alternate_spreads", "Dallas Cowboys", -3.0)
    assert (bet.bonus_bet, bet.stake) == (True, 25.0)


@pytest.mark.parametrize(
    ("offline_first", "shown"),
    [(True, "Kansas City Chiefs -3 at FanDuel"), (False, "Over 44.5 at FanDuel")],
    ids=["read again by the press", "failed by the press"],
)
def test_the_bet_shown_is_logged_when_only_the_past_results_came_or_went(
    push_client: TestClient,
    settings: Settings,
    results: PastResults,
    offline_first: bool,
    shown: str,
) -> None:
    results.offline = offline_first
    play = only_play(read_page(push_client))
    results.offline = not offline_first

    bet = logged(push_client, play, settings)

    # The prices, the promotion and the games are the ones the page showed.
    assert play["bet"] == shown
    assert shown.startswith(bet.selection)


@pytest.mark.parametrize("offline_first", [True, False])
def test_a_bet_the_page_never_showed_is_refused_however_a_push_is_counted(
    push_client: TestClient, settings: Settings, results: PastResults, offline_first: bool
) -> None:
    results.offline = offline_first
    play = only_play(read_page(push_client))
    results.offline = not offline_first

    response = press(push_client, play, version="0" * len(play["version"]))

    said = response.json()
    assert response.status_code == 409
    assert said == {"detail": PLAY_CHANGED}
    assert "the past results a push is counted from" in PLAY_CHANGED
    assert not settings.bets_file.exists()
