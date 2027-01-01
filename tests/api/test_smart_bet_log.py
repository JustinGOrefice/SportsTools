"""Choosing the sport on the Smart bets page, and logging a bet it lists. Every game, team and
price is made up, and no bet here was ever placed.

Nothing here reads a real file or calls The Odds API: the log is in the test's own folder, and
the prices come from a stand-in that counts each request it gets.
"""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from threading import Barrier
from typing import Any

import pytest
from fastapi.testclient import TestClient

from sportstools.api.engine import PLAY_NOT_KEPT, SMART_BET_CHANGED, Engine
from sportstools.api.reports import NO_STAKE, NOT_READ, REUSED, SmartBetLogIn
from sportstools.bets.history import history_path
from sportstools.bets.log import BetLogError, read_log, write_log
from sportstools.bets.models import Bet
from sportstools.config import Settings
from sportstools.exposure.report import OTHER_BETS
from sportstools.odds.pa_markets import load_pa_markets
from sportstools.projections.nflverse import NflverseError
from sportstools.promos.plays import RECORDS_ONLY
from sportstools.sleeper.cache import MemoryCache
from sportstools.smart_bets.pushes import PastGame, PushChances
from sportstools.smart_bets.report import HELPLINE
from tests.api.builders import (
    FROM_APP,
    Recorder,
    make_client,
    make_engine,
    make_settings,
)
from tests.bets.builders import bet as logged_bet
from tests.markets import BOOKS, entry, write_markets
from tests.odds.fakes import API_KEY, FakeOddsApi, book_json, event_json, market_json

PAGE = "/api/smart-bets"
PRICES = "/api/smart-bets/prices"
LOG = "/api/smart-bets/log"

NFL = "americanfootball_nfl"
NBA = "basketball_nba"
NHL = "icehockey_nhl"
NCAAF = "americanfootball_ncaaf"
NCAAB = "basketball_ncaab"
SPORTS = (NFL, NBA, NHL, NCAAF, NCAAB)
MAIN = ("h2h", "spreads", "totals")

# The Thursday before the games, which are on the Sunday of the made-up week 15.
NOW = datetime(2026, 12, 17, 12, 0, tzinfo=UTC)
SUNDAY = datetime(2026, 12, 20, 18, 0, tzinfo=UTC)
TUESDAY = datetime(2026, 12, 22, 18, 0, tzinfo=UTC)

# Made-up bankroll rules.
RULES = "budget = 2000\nmax_stake = 10\nloss_limit = 500\n"

OTHER_BOOKS = ("betonlineag", "betrivers", "pinnacle", "lowvig")
EVEN = 1.91
# What FanDuel pays on the first side of a market it prices better than the rest: +106.
BETTER = 2.06


@dataclass(frozen=True)
class Listed:
    """A made-up game with one bet on it that beats the fair price, at FanDuel."""

    sport: str
    event_id: str
    home: str
    away: str
    market: str
    # The side FanDuel pays more on, and its line.
    side: str
    point: float | None
    # The bet as the page names it in the form that logs it.
    named: str
    # How its card starts, before its price.
    card: str

    def sides(self, price: float) -> list[dict[str, Any]]:
        """Both sides of the bet's market, with the bet's own at `price`."""
        if self.market == "totals":
            names = {"Over": self.point, "Under": self.point}
        else:
            other = self.away if self.side == self.home else self.home
            line = self.point
            names = {self.side: line, other: None if line is None else -line}
        return [
            {"name": name, "price": price if name == self.side else EVEN}
            | ({} if point is None else {"point": point})
            for name, point in names.items()
        ]

    def json(
        self, price: float = BETTER, event_id: str | None = None, starts: datetime = SUNDAY
    ) -> dict[str, Any]:
        """The game with its prices, as the provider gives it."""
        books = [(key, key.title(), EVEN) for key in (*OTHER_BOOKS, "draftkings")]
        return event_json(
            event_id or self.event_id,
            sport_key=self.sport,
            home_team=self.home,
            away_team=self.away,
            commence_time=f"{starts:%Y-%m-%dT%H:%M:%SZ}",
            bookmakers=[
                book_json(key, title, [market_json(self.market, self.sides(paid))])
                for key, title, paid in (*books, ("fanduel", "FanDuel", price))
            ],
        )


GAMES = {
    NFL: Listed(
        NFL,
        "nfl-game",
        "Kansas City Chiefs",
        "Dallas Cowboys",
        "h2h",
        "Dallas Cowboys",
        None,
        "Dallas Cowboys moneyline at FanDuel "
        "(Dallas Cowboys at Kansas City Chiefs, Sun Dec 20, 1:00 PM EST)",
        "1. Dallas Cowboys moneyline",
    ),
    NBA: Listed(
        NBA,
        "nba-game",
        "Made-up Hoops",
        "Sample City Dunkers",
        "spreads",
        "Made-up Hoops",
        -4.5,
        "Made-up Hoops -4.5 at FanDuel "
        "(Sample City Dunkers at Made-up Hoops, Sun Dec 20, 1:00 PM EST)",
        "1. Made-up Hoops -4.5",
    ),
    # A hockey team with the nickname of the NFL team that plays at the same time.
    NHL: Listed(
        NHL,
        "nhl-game",
        "Sample City Chiefs",
        "Made-up Town Skaters",
        "totals",
        "Over",
        6.0,
        "Over 6 at FanDuel (Made-up Town Skaters at Sample City Chiefs, Sun Dec 20, 1:00 PM EST)",
        "1. Over 6",
    ),
    NCAAF: Listed(
        NCAAF,
        "ncaaf-game",
        "San José Tech Spartans",
        "Sample A&M Farmers",
        "spreads",
        "Sample A&M Farmers",
        7.5,
        "Sample A&M Farmers +7.5 at FanDuel "
        "(Sample A&M Farmers at San José Tech Spartans, Sun Dec 20, 1:00 PM EST)",
        "1. Sample A&M Farmers +7.5",
    ),
    NCAAB: Listed(
        NCAAB,
        "ncaab-game",
        "Saint Sample's (PA) Gulls",
        "Hawai'i Made-up Warriors",
        "h2h",
        "Hawai'i Made-up Warriors",
        None,
        "Hawai'i Made-up Warriors moneyline at FanDuel "
        "(Hawai'i Made-up Warriors at Saint Sample's (PA) Gulls, Sun Dec 20, 1:00 PM EST)",
        "1. Hawai'i Made-up Warriors moneyline",
    ),
}


def odds_path(sport: str) -> str:
    return f"/sports/{sport}/odds"


@pytest.fixture
def odds_api() -> FakeOddsApi:
    fake = FakeOddsApi()
    fake.now = NOW.timestamp()
    fake.only_asked = True
    fake.routes = {odds_path(sport): [game.json()] for sport, game in GAMES.items()}
    return fake


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    found = make_settings(tmp_path, odds_api_key=API_KEY)
    write_markets(found.markets_file, "\n".join(entry(BOOKS, sport, MAIN) for sport in SPORTS))
    found.bankroll_file.write_text(RULES, encoding="utf-8")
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


def move(recorder: Recorder, odds_api: FakeOddsApi, moment: datetime) -> None:
    recorder.now = moment
    odds_api.now = moment.timestamp()


def page_of(client: TestClient, sport: str) -> dict[str, Any]:
    response = client.get(PAGE, params={"sport": sport})
    assert response.status_code == 200, response.text
    page: dict[str, Any] = response.json()
    return page


def read_page(client: TestClient, sport: str) -> dict[str, Any]:
    """Press the button that reads a sport's prices, and give the page it answers with."""
    response = client.post(PRICES, params={"sport": sport}, headers=FROM_APP)
    assert response.status_code == 200, response.text
    page: dict[str, Any] = response.json()
    return page


def press(client: TestClient, sport: str, form: dict[str, Any], **changed: object) -> Any:
    """Press Log it under a bet, with the boxes as the report filled them unless changed."""
    body = {"sport": sport} | {key: form[key] for key in ("version", "odds", "stake")}
    return client.post(LOG, json=body | changed, headers=FROM_APP)


# The sports to choose from


def test_the_page_offers_the_sports_with_a_main_market_on_the_pennsylvania_list(
    client: TestClient, settings: Settings, odds_api: FakeOddsApi
) -> None:
    every = page_of(client, NFL)["sports"]
    # Props alone are not read on the page, and it does not read baseball.
    some = [
        entry(("draftkings",), NHL, ("totals",)),
        entry(BOOKS, NBA, ("player_points",)),
        entry(BOOKS, NFL, MAIN),
        entry(BOOKS, "baseball_mlb", MAIN),
    ]
    write_markets(settings.markets_file, "\n".join(some))
    fewer = client.get(PAGE).json()["sports"]

    assert every == [
        {"key": NFL, "name": "NFL"},
        {"key": NBA, "name": "NBA"},
        {"key": NHL, "name": "NHL"},
        {"key": NCAAF, "name": "College football"},
        {"key": NCAAB, "name": "College basketball"},
    ]
    assert [sport["key"] for sport in fewer] == [NFL, NHL]
    assert odds_api.requests == []


def test_every_sport_the_page_reads_is_on_the_list_in_the_repository() -> None:
    offered = load_pa_markets(Path(__file__).parents[2] / "pa-markets.toml")

    missing = [
        (sport, market)
        for sport in SPORTS
        for market in MAIN
        if not any(offered.offers(book, sport, market) for book in BOOKS)
    ]

    assert missing == []


def test_the_page_opens_on_the_nfl(client: TestClient) -> None:
    page, football = client.get(PAGE).json(), page_of(client, NFL)

    assert page == football
    assert page["sport"] == NFL
    assert page["heading"] == "Smart bets for the NFL at Thu Dec 17, 7:00 AM EST"
    # The chance of a push is counted for the NFL, so nothing is said of it.
    assert page["summary"] == []


@pytest.mark.parametrize("sport", ["baseball_mlb", "curling", "", "../events"])
def test_a_sport_the_page_does_not_read_is_refused_in_plain_words(
    client: TestClient, settings: Settings, odds_api: FakeOddsApi, sport: str
) -> None:
    body = {"sport": sport or " ", "version": "made-up", "odds": 106, "stake": 5}

    answers = [
        client.get(PAGE, params={"sport": sport}),
        client.post(PRICES, params={"sport": sport}, headers=FROM_APP),
        client.post(LOG, json=body, headers=FROM_APP),
    ]

    for answer in answers:
        assert answer.status_code == 404
        assert answer.json() == {
            "detail": (
                "The Smart bets page does not read that sport. It reads the NFL, the NBA, the "
                "NHL, college football and college basketball. `sportstools smart-bets --sport` "
                "reads any other."
            )
        }
    assert odds_api.requests == []
    assert not settings.bets_file.exists()


def test_a_sport_taken_off_the_list_says_so_and_reads_nothing(
    client: TestClient, settings: Settings, odds_api: FakeOddsApi
) -> None:
    write_markets(settings.markets_file, entry(BOOKS, NFL, MAIN))

    page = page_of(client, NHL)
    read = read_page(client, NHL)
    football = page_of(client, NFL)

    assert read == page
    assert odds_api.requests == []
    # It is on the list to choose from while it is the one shown, so the page names it.
    assert [sport["name"] for sport in page["sports"]] == ["NFL", "NHL"]
    assert page["summary"][0].startswith(
        "None of the markets asked for is on your Pennsylvania markets list for the NHL at "
    )
    assert (page["prices"]["can_read"], page["prices"]["credits"]) == (False, 0)
    assert [sport["name"] for sport in football["sports"]] == ["NFL"]


# Each sport's own prices


def test_choosing_a_sport_reads_nothing_and_shows_its_own_cost(
    client: TestClient, settings: Settings, odds_api: FakeOddsApi
) -> None:
    some = [entry(BOOKS, NFL, MAIN), entry(("fanduel",), NHL, ("h2h",))]
    write_markets(settings.markets_file, "\n".join(some))

    football, hockey = page_of(client, NFL)["prices"], page_of(client, NHL)["prices"]

    assert odds_api.requests == []
    assert (football["credits"], football["lines"]) == (
        3,
        [NOT_READ, "A new read costs 3 credits of The Odds API."],
    )
    assert (hockey["credits"], hockey["lines"]) == (
        1,
        [NOT_READ, "A new read costs 1 credit of The Odds API."],
    )


def test_a_read_spends_credits_on_the_sport_shown_alone(
    client: TestClient, recorder: Recorder, odds_api: FakeOddsApi
) -> None:
    cost = page_of(client, NBA)["prices"]["credits"]

    read = read_page(client, NBA)

    assert [request.partition("?")[0] for request in odds_api.requests] == [odds_path(NBA)]
    assert odds_api.used == cost == 3
    assert (read["sport"], read["prices"]["read"], read["prices"]["credits"]) == (NBA, True, 0)
    assert read["prices"]["lines"][1] == REUSED
    # Another sport's page is as it was, with a cost of its own.
    football = page_of(client, NFL)
    assert (football["prices"]["read"], football["prices"]["credits"]) == (False, 3)
    assert football["bets"] == []

    move(recorder, odds_api, NOW + timedelta(minutes=20))
    football = read_page(client, NFL)
    basketball = page_of(client, NBA)

    # Each says how old its own prices are, and lists its own bets.
    assert football["prices"]["lines"][0].startswith("Prices read under a minute ago, ")
    assert basketball["prices"]["lines"][0].startswith("Prices read 20 min ago, ")
    assert (football["prices"]["credits"], basketball["prices"]["credits"]) == (0, 3)
    assert football["bets"][0]["text"].startswith(GAMES[NFL].card)
    assert basketball["bets"][0]["text"].startswith(GAMES[NBA].card)


def test_a_sport_between_seasons_says_there_are_no_games(
    client: TestClient, odds_api: FakeOddsApi
) -> None:
    odds_api.routes[odds_path(NCAAF)] = []

    page = read_page(client, NCAAF)

    assert page["heading"] == "Smart bets for college football at Thu Dec 17, 7:00 AM EST"
    assert page["summary"] == [
        (
            "The odds provider shows no upcoming games with prices for college football. That is "
            "usual between seasons."
        )
    ]
    assert (page["bets"], page["to_log"]) == ([], [])
    assert page["notes"][0] == HELPLINE


def test_prices_whose_games_have_all_started_do_not_say_the_season_is_over(
    client: TestClient, recorder: Recorder, odds_api: FakeOddsApi
) -> None:
    move(recorder, odds_api, SUNDAY - timedelta(hours=3))
    read_page(client, NHL)
    move(recorder, odds_api, SUNDAY + timedelta(minutes=5))

    page = page_of(client, NHL)

    assert page["prices"]["lines"][0].startswith("Prices read 3 h 5 min ago, ")
    assert page["summary"] == [
        (
            "Every game in the prices last read for the NHL has started. A new read shows "
            "whether others have prices now."
        )
    ]


@pytest.mark.parametrize(
    ("sport", "named"),
    [
        (NBA, "the NBA"),
        (NHL, "the NHL"),
        (NCAAF, "college football"),
        (NCAAB, "college basketball"),
    ],
)
def test_a_sport_but_the_nfl_says_its_pushes_are_not_counted(
    client: TestClient, sport: str, named: str
) -> None:
    says = (
        "The chance of a push, when the result lands exactly on the line and the stake comes "
        "back, has been measured for the NFL only. An edge on a whole-number spread or total "
        f"for {named} does not count it, and is a little high."
    )

    unread, read = page_of(client, sport), read_page(client, sport)

    # Before a credit is spent, and then only with a list that has a whole-number line on it, as
    # the made-up hockey game's is.
    assert unread["summary"] == [says]
    assert (says in read["summary"]) == (sport == NHL)
    assert named in read["heading"]


def test_a_sport_read_for_its_moneylines_alone_says_nothing_of_pushes(
    client: TestClient, settings: Settings
) -> None:
    write_markets(settings.markets_file, entry(BOOKS, NHL, ("h2h",)))

    page = page_of(client, NHL)

    assert (page["prices"]["credits"], page["summary"]) == (1, [])


def test_a_hockey_total_is_in_goals(client: TestClient) -> None:
    page = read_page(client, NHL)

    assert (
        "The two teams can score exactly 6 goals, which is a push, and the chance of that is "
        "not counted, so the edge is a little high."
    ) in flat(page["bets"])


# Logging a bet the page lists


@pytest.mark.parametrize("sport", SPORTS)
def test_a_bet_listed_has_a_form_that_starts_at_its_price_and_capped_stake(
    client: TestClient, sport: str
) -> None:
    page = read_page(client, sport)

    (card,), (form,) = page["bets"], page["to_log"]
    assert card["text"] == f"{GAMES[sport].card} +106 at FanDuel"
    assert form["bet"] == GAMES[sport].named
    assert (form["odds"], form["stake"], form["logged"]) == ("+106", "10.00", None)
    assert any(line.startswith("Stake: $10.00, held to your maximum") for line in flat([card]))
    assert form["says"] == [RECORDS_ONLY, "It is logged as an ordinary bet of your own money."]


@pytest.mark.parametrize("sport", SPORTS)
def test_a_bet_is_logged_on_its_game_at_what_the_app_gave(
    client: TestClient, settings: Settings, odds_api: FakeOddsApi, sport: str
) -> None:
    (form,) = read_page(client, sport)["to_log"]
    game = GAMES[sport]
    requests = len(odds_api.requests)

    response = press(client, sport, form, odds=104, stake=7.5)

    assert response.status_code == 200, response.text
    lines = flat(response.json()["lines"])
    assert lines[0].startswith(f"Logged bet #1: {game.card.removeprefix('1. ')}")
    assert lines[0].endswith(" +104 at FanDuel, $7.50")
    assert lines[1] == f"{game.away} at {game.home}, Sun Dec 20, 1:00 PM EST"
    assert lines[2] == (
        "Press Read closing prices on the Bets page within an hour of kickoff to read its "
        "closing price."
    )
    # The log as it is read again from its file.
    assert read_log(settings.bets_file) == [
        Bet(
            id=1,
            placed=NOW,
            book="fanduel",
            sport=sport,
            event=f"{game.away} at {game.home}",
            event_id=game.event_id,
            kickoff=SUNDAY,
            market=game.market,
            selection=game.side,
            point=game.point,
            odds=104,
            stake=7.5,
        )
    ]
    assert len(odds_api.requests) == requests


def two_bets(event_id: str = "nba-game", home: float = 2.1, over: float = 2.09) -> dict[str, Any]:
    """A made-up game on which FanDuel pays more than the rest on the home team and the over."""

    def markets(home: float, over: float) -> list[dict[str, Any]]:
        sides = [{"name": "Made-up Hoops", "price": home}, {"name": "Dunkers", "price": EVEN}]
        total = [{"name": name, "price": EVEN, "point": 220.5} for name in ("Over", "Under")]
        total[0]["price"] = over
        return [market_json("h2h", sides), market_json("totals", total)]

    books = [book_json(key, key.title(), markets(EVEN, EVEN)) for key in OTHER_BOOKS]
    return event_json(
        event_id,
        sport_key=NBA,
        home_team="Made-up Hoops",
        away_team="Dunkers",
        commence_time=f"{SUNDAY:%Y-%m-%dT%H:%M:%SZ}",
        bookmakers=[*books, book_json("fanduel", "FanDuel", markets(home, over))],
    )


def stakes(page: dict[str, Any]) -> list[str]:
    """What each bet listed says of its stake, up to its first comma or stop."""
    lines = [line for line in flat(page["bets"]) if line.startswith("Stake: ")]
    return [line.removeprefix("Stake: ").partition(",")[0].rstrip(".") for line in lines]


NOTHING_MORE = "Stake: nothing more, because this bet is in your log already."


@pytest.mark.parametrize("sport", SPORTS)
def test_a_bet_logged_is_said_to_be_and_is_given_no_new_stake(
    client: TestClient, sport: str
) -> None:
    (form,) = read_page(client, sport)["to_log"]
    press(client, sport, form, stake=7.5)

    page = page_of(client, sport)

    (after,) = page["to_log"]
    assert after["logged"] == "This bet is in your log, as bet #1."
    assert after["version"] == form["version"]
    assert after["stake"] == ""
    assert NOTHING_MORE in flat(page["bets"])
    assert page["summary"][1].endswith("Together they come to $0.00.")


def test_what_a_logged_bet_leaves_of_its_game_s_stake_goes_to_the_other_bet_on_it(
    client: TestClient, settings: Settings, odds_api: FakeOddsApi
) -> None:
    settings.bankroll_file.write_text(
        "budget = 2000\nmax_stake = 20\nloss_limit = 500\n", encoding="utf-8"
    )
    odds_api.routes[odds_path(NBA)] = [two_bets()]
    before = read_page(client, NBA)
    first, second = before["to_log"]

    press(client, NBA, first)
    after = page_of(client, NBA)

    # The first bet's stake leaves the same for the second, whether it is listed or logged.
    left = 20 - float(first["stake"])
    assert 0 < left < float(first["stake"])
    assert second["stake"] == after["to_log"][1]["stake"] == f"{left:.2f}"
    assert [form["logged"] is None for form in after["to_log"]] == [False, True]
    assert stakes(before) == [f"${first['stake']}", f"${left:.2f}"]
    assert stakes(after) == ["nothing more", f"${left:.2f}"]
    assert after["summary"][1].endswith(f"Together they come to ${left:.2f}.")


def test_what_a_logged_bet_leaves_before_the_loss_limit_goes_to_another_game_s(
    client: TestClient, settings: Settings, odds_api: FakeOddsApi
) -> None:
    settings.bankroll_file.write_text(
        "budget = 1000\nmax_stake = 40\nloss_limit = 15\n", encoding="utf-8"
    )
    games = [two_bets("one", over=EVEN), two_bets("two", home=2.09, over=EVEN)]
    odds_api.routes[odds_path(NBA)] = games
    first, second = read_page(client, NBA)["to_log"]

    press(client, NBA, first)
    after = page_of(client, NBA)

    left = 15 - float(first["stake"])
    assert 0 < left < float(first["stake"])
    assert second["stake"] == after["to_log"][1]["stake"] == f"{left:.2f}"
    assert stakes(after) == ["nothing more", f"${left:.2f}"]


def test_a_bet_that_used_up_its_game_s_stake_is_still_known_as_logged(
    client: TestClient, settings: Settings
) -> None:
    (form,) = read_page(client, NHL)["to_log"]
    press(client, NHL, form)

    (after,) = page_of(client, NHL)["to_log"]
    again = press(client, NHL, after, stake=10)

    # Nothing is left for the game, which leaves the form with no stake to start from.
    assert (after["stake"], after["logged"]) == ("", "This bet is in your log, as bet #1.")
    assert again.status_code == 409
    assert again.json()["detail"].startswith(
        "This bet is in your log already, as bet #1, so it was not logged again: Over 6 "
    )
    log = read_log(settings.bets_file)
    assert len(log) == 1


def test_a_bet_typed_in_under_add_a_bet_is_known_as_the_same(
    client: TestClient, settings: Settings
) -> None:
    (form,) = read_page(client, NBA)["to_log"]
    game = GAMES[NBA]
    typed = logged_bet(
        id=4,
        sport=NBA,
        event=f"{game.away} at {game.home}",
        event_id=game.event_id,
        kickoff=SUNDAY,
        selection="made-up hoops",
        point=-4.5,
        odds=-110,
    )
    write_log(settings.bets_file, [typed])

    (after,) = page_of(client, NBA)["to_log"]
    response = press(client, NBA, form)

    assert after["logged"] == "This bet is in your log, as bet #4."
    assert response.status_code == 409
    log = read_log(settings.bets_file)
    assert log == [typed]


def test_a_note_added_to_a_bet_logged_here_does_not_offer_it_again(
    client: TestClient, settings: Settings
) -> None:
    (form,) = read_page(client, NBA)["to_log"]
    press(client, NBA, form)
    (kept,) = client.get("/api/bets").json()["bets"]
    change = {"version": kept["version"], "note": "price moved late"}

    corrected = client.post("/api/bets/1/edit", json=change, headers=FROM_APP)
    (after,) = page_of(client, NBA)["to_log"]
    again = press(client, NBA, form)

    assert corrected.status_code == 200, corrected.text
    assert (after["logged"], after["stake"]) == ("This bet is in your log, as bet #1.", "")
    assert again.status_code == 409
    notes = [bet.notes for bet in read_log(settings.bets_file)]
    assert notes == ["price moved late"]


def test_a_history_that_cannot_be_read_does_not_hide_the_bets_in_the_log(
    client: TestClient, settings: Settings
) -> None:
    (form,) = read_page(client, NBA)["to_log"]
    press(client, NBA, form)
    history_path(settings.bets_file).write_text("not a history", encoding="utf-8")

    (after,) = page_of(client, NBA)["to_log"]

    assert after["logged"] == "This bet is in your log, as bet #1."


@pytest.mark.parametrize(
    "before",
    [
        [],
        # The form names the first bet on the same side alone, which is then not the one listed.
        [{"notes": "Sunday bonus", "bonus_bet": True}],
    ],
)
def test_the_page_says_that_a_bet_noted_later_can_be_listed_as_new_without_the_history(
    client: TestClient, settings: Settings, before: list[dict[str, object]]
) -> None:
    (form,) = read_page(client, NBA)["to_log"]
    press(client, NBA, form)
    (placed,) = read_log(settings.bets_file)
    number = len(before) + 1
    earlier = [placed.model_copy(update=changed) for changed in before]
    write_log(settings.bets_file, [*earlier, placed.model_copy(update={"id": number})])
    kept = client.get("/api/bets").json()["bets"]
    (version,) = [bet["version"] for bet in kept if bet["id"] == number]
    change = {"version": version, "note": "price moved late"}
    edited = client.post(f"/api/bets/{number}/edit", json=change, headers=FROM_APP)
    known = page_of(client, NBA)
    history_path(settings.bets_file).write_text("not a history", encoding="utf-8")

    page = page_of(client, NBA)
    again = press(client, NBA, form)

    assert edited.status_code == 200
    (listed,) = known["to_log"]
    assert listed["logged"] == f"This bet is in your log, as bet #{number}."
    assert "history" not in str(known)
    (listed,) = page["to_log"]
    assert listed["logged"] is None
    assert listed["says"][-1].startswith("Bet #1 in your log is on the same side and line ")
    # The reason does not say where the history is on the server.
    says = (
        "Your bet log's history could not be read, so a bet you have logged already, and added "
        "a note to later, can be listed here as new. The reason: the bet log's history has "
        "problems: "
    )
    assert [line.startswith(says) for line in page["summary"]].count(True) == 1
    assert str(settings.bets_file.parent) not in str(page)
    assert again.status_code == 409
    assert again.json()["detail"].startswith("The bet log's history at ")
    assert len(read_log(settings.bets_file)) == number


NOT_A_LOG = "not,a,bet,log\n1,2,3,4\n"


def test_without_rules_a_log_that_cannot_be_read_stops_no_list_and_the_page_says_so(
    client: TestClient, settings: Settings
) -> None:
    settings.bankroll_file.unlink()
    (form,) = read_page(client, NFL)["to_log"]
    press(client, NFL, form, stake=5)
    known = page_of(client, NFL)
    settings.bets_file.write_text(NOT_A_LOG, encoding="utf-8")

    page = page_of(client, NFL)
    again = press(client, NFL, form, stake=5)

    # The reason does not say where the log is on the server.
    says = (
        "Your bet log could not be read, so no bet listed here is looked for in it, and one you "
        "have logged already can be listed with a new stake. The reason: the bet log has "
        "problems: it has no placed column, and 11 more problems."
    )
    assert page["summary"] == [*known["summary"], says]
    assert (known["to_log"][0]["logged"], page["to_log"][0]["logged"]) == (
        "This bet is in your log, as bet #1.",
        None,
    )
    assert str(settings.bets_file) not in str(page)
    # Nothing is logged either until the log can be read, and the refusal says why.
    assert again.status_code == 409
    assert settings.bets_file.read_text(encoding="utf-8") == NOT_A_LOG


def test_with_rules_a_log_that_cannot_be_read_stops_the_page_with_the_reason_once(
    client: TestClient, settings: Settings
) -> None:
    read_page(client, NFL)
    settings.bets_file.write_text(NOT_A_LOG, encoding="utf-8")

    response = client.get(PAGE)

    assert response.status_code == 409
    why = response.json()["detail"]
    assert why.startswith("The bet log at ")
    assert "could not be read" not in why


@pytest.mark.parametrize(
    ("placed", "how", "left"),
    [
        ({"notes": "Sunday bonus", "bonus_bet": True}, 'with the note "Sunday bonus"', "10.00"),
        ({"notes": "hedge for it"}, 'with the note "hedge for it"', "6.00"),
        ({"notes": "typed by hand"}, 'with the note "typed by hand"', "6.00"),
        ({"bonus_bet": True}, "as a bonus bet", "10.00"),
        ({"boost": 50.0}, "with a profit boost", "6.00"),
    ],
)
def test_a_bet_on_the_same_side_for_something_else_is_named_for_the_owner_to_decide(
    client: TestClient, settings: Settings, placed: dict[str, Any], how: str, left: str
) -> None:
    (form,) = read_page(client, NFL)["to_log"]
    game = GAMES[NFL]
    noted = logged_bet(
        id=4,
        event_id=game.event_id,
        market=game.market,
        selection=game.side,
        point=None,
        stake=4,
        **placed,
    )
    write_log(settings.bets_file, [noted])

    (after,) = page_of(client, NFL)["to_log"]
    response = press(client, NFL, form)

    # It is another bet, whose money counts on the game as any open bet's does.
    assert (after["logged"], after["stake"]) == (None, left)
    assert after["says"][-1] == (
        f"Bet #4 in your log is on the same side and line at the same book, {how}. "
        "If it is this bet, do not log it again."
    )
    assert response.status_code == 200, response.text
    assert all("in your log" not in line for line in form["says"])


def test_two_presses_at_once_log_one_bet(engine: Engine, settings: Settings) -> None:
    (form,) = engine.read_smart_bet_prices(NBA).to_log
    placed = SmartBetLogIn(sport=NBA, version=form.version, odds=106, stake=10)
    together = Barrier(2)

    def log(_: int) -> bool:
        together.wait()
        try:
            engine.log_smart_bet(placed)
        except BetLogError:
            return False
        return True

    with ThreadPoolExecutor(2) as pool:
        done = sorted(pool.map(log, range(2)))

    assert done == [False, True]
    log_now = read_log(settings.bets_file)
    assert len(log_now) == 1


def test_a_stake_over_the_rules_is_logged_and_said_to_be(
    client: TestClient, settings: Settings
) -> None:
    (form,) = read_page(client, NCAAB)["to_log"]

    lines = flat(press(client, NCAAB, form, stake=25).json()["lines"])

    assert lines[-1].startswith("This stake is over your bankroll rules: ")
    (kept,) = read_log(settings.bets_file)
    assert kept.stake == 25


def test_without_a_stake_to_give_the_form_asks_for_it(
    client: TestClient, settings: Settings
) -> None:
    settings.bankroll_file.unlink()
    page = read_page(client, NFL)
    (form,) = page["to_log"]

    refused = press(client, NFL, form, stake=None)
    typed = press(client, NFL, form, stake=5)

    assert (form["odds"], form["stake"]) == ("+106", "")
    # The card gives a share of a bankroll, so the form does not say there is no stake at all.
    assert any("of your bankroll, which is 25%" in line for line in flat(page["bets"]))
    assert form["says"][-1] == NO_STAKE
    assert NO_STAKE.startswith("The list gives no stake in dollars for this bet")
    assert refused.status_code == 422
    assert refused.json()["detail"].startswith("The bet cannot be saved")
    assert "stake" in refused.json()["detail"]
    assert typed.status_code == 200


# A page that is out of date


def refused_as(client: TestClient, settings: Settings, sport: str, form: dict[str, Any]) -> str:
    """Why a press is refused, with the log left as it was."""
    before = logged_bet(id=1, sport=sport, event_id="another-game", kickoff=SUNDAY)
    write_log(settings.bets_file, [before])
    kept = settings.bets_file.read_bytes()

    response = press(client, sport, form)

    assert response.status_code == 409
    assert settings.bets_file.read_bytes() == kept
    why: str = response.json()["detail"]
    return why


@pytest.mark.parametrize("sport", SPORTS)
def test_a_bet_no_longer_listed_is_not_logged(
    client: TestClient, settings: Settings, recorder: Recorder, odds_api: FakeOddsApi, sport: str
) -> None:
    (form,) = read_page(client, sport)["to_log"]
    move(recorder, odds_api, NOW + timedelta(minutes=11))
    odds_api.routes[odds_path(sport)] = [GAMES[sport].json(price=EVEN)]
    after = read_page(client, sport)

    why = refused_as(client, settings, sport, form)

    assert after["to_log"] == []
    assert why == SMART_BET_CHANGED


def test_a_bet_on_a_game_that_has_started_is_not_logged(
    client: TestClient, settings: Settings, recorder: Recorder, odds_api: FakeOddsApi
) -> None:
    move(recorder, odds_api, SUNDAY - timedelta(minutes=5))
    (form,) = read_page(client, NHL)["to_log"]
    move(recorder, odds_api, SUNDAY)

    why = refused_as(client, settings, NHL, form)

    assert why == SMART_BET_CHANGED


def test_a_bet_in_a_market_taken_off_the_list_is_not_logged(
    client: TestClient, settings: Settings
) -> None:
    (form,) = read_page(client, NHL)["to_log"]
    write_markets(settings.markets_file, entry(BOOKS, NHL, ("h2h",)))

    why = refused_as(client, settings, NHL, form)

    # The prices kept are for another set of markets now, so the page has none to show.
    assert why == PLAY_NOT_KEPT


def test_a_bet_whose_prices_are_a_day_old_is_not_logged(
    client: TestClient, settings: Settings, recorder: Recorder, odds_api: FakeOddsApi
) -> None:
    (form,) = read_page(client, NBA)["to_log"]
    move(recorder, odds_api, NOW + timedelta(hours=25))

    why = refused_as(client, settings, NBA, form)

    assert why == PLAY_NOT_KEPT


def test_a_bet_sent_under_another_sport_is_not_logged(
    client: TestClient, settings: Settings
) -> None:
    (form,) = read_page(client, NBA)["to_log"]
    read_page(client, NHL)

    why = refused_as(client, settings, NHL, form)

    assert why == SMART_BET_CHANGED


def test_a_bet_shown_while_the_past_results_could_not_be_read_is_still_logged(
    recorder: Recorder, settings: Settings, odds_api: FakeOddsApi
) -> None:
    """A spread of 3 whose edge is under the smallest listed once its push is counted."""
    offline = [True]

    def pushes(_: date) -> PushChances:
        if offline[0]:
            raise NflverseError("Could not load nflverse's results: offline")
        return PushChances([PastGame(2024, 3.0, 3 if n < 9 else 7, None, 44) for n in range(10)])

    recorder.now = NOW
    client = make_client(
        make_engine(
            recorder,
            settings,
            prices=MemoryCache(clock=odds_api.clock),
            odds=lambda cache: odds_api.client(cache=cache),
            pushes=pushes,
        )
    )
    spread = Listed(NFL, "nfl-game", "Home", "Away", "spreads", "Home", -3.0, named="", card="")
    odds_api.routes[odds_path(NFL)] = [spread.json()]
    (form,) = read_page(client, NFL)["to_log"]
    offline[0] = False

    now_listed = page_of(client, NFL)["to_log"]
    response = press(client, NFL, form)

    assert now_listed == []
    assert response.status_code == 200, response.text
    (kept,) = read_log(settings.bets_file)
    assert (kept.market, kept.selection, kept.point) == ("spreads", "Home", -3.0)


# Two games between the same teams


@pytest.mark.parametrize("sport", [NBA, NHL, NCAAB])
def test_two_games_between_the_same_teams_do_not_mix(
    client: TestClient, settings: Settings, odds_api: FakeOddsApi, sport: str
) -> None:
    game = GAMES[sport]
    odds_api.routes[odds_path(sport)] = [game.json(), game.json(event_id="again", starts=TUESDAY)]
    first, second = read_page(client, sport)["to_log"]

    response = press(client, sport, second)

    assert first["bet"] == game.named
    assert second["bet"] == game.named.replace("Sun Dec 20", "Tue Dec 22")
    assert first["version"] != second["version"]
    assert response.status_code == 200
    (kept,) = read_log(settings.bets_file)
    assert (kept.event_id, kept.kickoff) == ("again", TUESDAY)
    page = page_of(client, sport)
    # Only the game it is on has less room, and only its bet is in the log. The other is still
    # there to log.
    assert [(form["logged"], form["stake"]) for form in page["to_log"]] == [
        (None, "10.00"),
        ("This bet is in your log, as bet #1.", ""),
    ]
    other = press(client, sport, first)
    assert other.status_code == 200
    games = [bet.event_id for bet in read_log(settings.bets_file)]
    assert games == ["again", game.event_id]


# What else reads the log


def test_the_exposure_page_finds_an_nfl_bet_on_its_game_and_lists_another_sport_s_apart(
    client: TestClient,
) -> None:
    for sport in (NFL, NHL):
        (form,) = read_page(client, sport)["to_log"]
        press(client, sport, form)

    sections = client.get("/api/exposure").json()["sections"]

    games = [item for section in sections[:1] for item in section["items"]]
    (kc,) = [item for item in games if item["text"].startswith("DAL at KC, Sun Dec 20")]
    assert any(line.startswith("#1 Dallas Cowboys moneyline +106") for line in flat(kc["items"]))
    # The hockey team shares the Chiefs' name and plays at their time, and is on no NFL game.
    (other,) = [section for section in sections if section["title"] == OTHER_BETS]
    assert "Over 6 +106 at FanDuel" in other["items"][0]["text"]
    assert not any("Over 6" in line for line in flat(games))


@pytest.mark.parametrize("sport", SPORTS)
def test_a_bet_logged_gets_its_closing_price(
    client: TestClient,
    settings: Settings,
    recorder: Recorder,
    odds_api: FakeOddsApi,
    sport: str,
) -> None:
    (form,) = read_page(client, sport)["to_log"]
    press(client, sport, form)
    move(recorder, odds_api, SUNDAY - timedelta(minutes=30))
    odds_api.routes[odds_path(sport)] = [GAMES[sport].json(price=1.95)]
    odds_api.requests.clear()

    due = client.get("/api/bets").json()["closing"]
    read = client.post("/api/bets/close", json={"props": False}, headers=FROM_APP)

    assert (due["can_read"], due["main"], due["credits"]) == (True, True, 1)
    assert read.status_code == 200, read.text
    (request,) = odds_api.requests
    assert request.startswith(f"{odds_path(sport)}?")
    assert f"markets={GAMES[sport].market}" in request
    (kept,) = read_log(settings.bets_file)
    assert kept.closing_odds == -105
