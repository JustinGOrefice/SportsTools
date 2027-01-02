"""The betting pages, over made-up promotions, bets and prices.

No test here reads a real file or calls The Odds API: every file is in the test's own
folder, and the prices come from a stand-in that counts each request it gets. The pages
are checked against the command line's own output, line for line, because the web app
must say what the terminal says.
"""

from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import httpx
import pytest
from fastapi.testclient import TestClient

from sportstools import cli
from sportstools.api.app import NOT_FROM_APP
from sportstools.api.engine import NO_BET_LOG, NOT_WORTH_LOGGING, Engine
from sportstools.api.login import NOT_LOGGED_IN
from sportstools.api.reports import (
    BETS_PAGE,
    NO_KEY,
    NO_MARKET_TO_READ,
    NOT_READ,
    NOTHING_TO_READ,
    REUSED,
)
from sportstools.bets.bankroll import HELPLINE as BANKROLL_HELPLINE
from sportstools.bets.log import read_log, write_log
from sportstools.cli import main
from sportstools.config import Settings
from sportstools.projections.nflverse import NflverseError
from sportstools.promos import prune
from sportstools.promos.optimizer import NO_DAY
from sportstools.sleeper.cache import MemoryCache
from sportstools.smart_bets.pushes import PastGame, PushChances
from sportstools.smart_bets.report import HELPLINE
from tests.api.builders import (
    FROM_APP,
    Recorder,
    log_in,
    make_client,
    make_engine,
    make_settings,
    network_client,
    on_the_page,
)
from tests.bets.builders import bet, parlay, settled
from tests.markets import entry, write_markets
from tests.odds.fakes import (
    API_KEY,
    EVENT_ID,
    EVENT_ODDS_PATH,
    EVENTS_PATH,
    ODDS_PATH,
    OTHER_EVENT_ID,
    FakeOddsApi,
    book_json,
    error_json,
    event_json,
    market_json,
    moneyline_json,
    spreads_json,
    standard_odds_api,
    whole_spread_json,
)

EASTERN = ZoneInfo("America/New_York")
# Three days before the fake games kick off, and six hours after their prices were seen.
NOW = datetime(2026, 12, 10, 21, 0, tzinfo=UTC)

OTHER_BOOKS = ("betonlineag", "betrivers", "pinnacle", "lowvig")

PROMOS = """
[[promotion]]
name = "Sunday bonus bet"
book = "fanduel"
kind = "bonus_bet"
amount = 25
expires = 2026-12-20
terms = "One bet."

[[promotion]]
name = "Last week's boost"
book = "draftkings"
kind = "profit_boost"
boost = 30
max_stake = 50
expires = 2026-12-06
"""

ONE_TEAM = """
[[promotion]]
name = "Made-up boost"
book = "fanduel"
kind = "profit_boost"
boost = 50
max_stake = 25
games = ["Nobody"]
"""

EXPIRED_ONLY = PROMOS.split("[[promotion]]")[2]

# Made-up bankroll rules.
RULES = "budget = 2000\nmax_stake = 40\nloss_limit = 500\n"

GETS = (
    "/api/promos",
    "/api/smart-bets",
    "/api/check-price",
    "/api/bets",
    "/api/bets/bankroll",
    "/api/bets/summary",
)
POSTS = (
    "/api/promos/prices",
    "/api/smart-bets/prices",
    "/api/smart-bets/log",
    "/api/check-price",
    "/api/check-price/log",
)


@pytest.fixture
def odds_api() -> FakeOddsApi:
    """One game where FanDuel pays more than the market on the underdog, and one without prices."""
    fake = standard_odds_api()
    fake.now = NOW.timestamp()
    others = [
        book_json(key, key.title(), [moneyline_json(), spreads_json()]) for key in OTHER_BOOKS
    ]
    fake.routes[ODDS_PATH] = [
        event_json(
            bookmakers=[
                *others,
                book_json("fanduel", "FanDuel", [moneyline_json(1.45, 2.95), spreads_json()]),
                book_json("draftkings", "DraftKings", [moneyline_json(1.48, 2.8)]),
            ]
        ),
        event_json(
            OTHER_EVENT_ID,
            home_team="Detroit Lions",
            away_team="Green Bay Packers",
            bookmakers=[],
        ),
    ]
    return fake


@pytest.fixture
def prices(odds_api: FakeOddsApi) -> MemoryCache:
    """Where the stand-in's answers are kept. The engine and the command line share it."""
    return MemoryCache(clock=odds_api.clock)


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return make_settings(tmp_path, odds_api_key=API_KEY)


@pytest.fixture
def engine(
    recorder: Recorder, settings: Settings, odds_api: FakeOddsApi, prices: MemoryCache
) -> Engine:
    recorder.now = NOW
    return make_engine(
        recorder, settings, prices=prices, odds=lambda cache: odds_api.client(cache=cache)
    )


@pytest.fixture
def client(engine: Engine) -> TestClient:
    return make_client(engine)


@pytest.fixture
def command_line(
    monkeypatch: pytest.MonkeyPatch,
    settings: Settings,
    odds_api: FakeOddsApi,
    prices: MemoryCache,
    capsys: pytest.CaptureFixture[str],
) -> Iterator[Any]:
    """Runs the command line at the same moment, on the same files and the same prices."""
    monkeypatch.setattr(cli, "current_time", lambda: NOW.astimezone(EASTERN))

    def run(*argv: str, pushes: PushChances | None = None) -> list[str]:
        capsys.readouterr()
        odds = odds_api.client(cache=prices)
        status = main(list(argv), settings=settings, odds=odds, pushes=pushes)
        assert status == 0
        return said(capsys.readouterr().out.splitlines())

    return run


def without_spent(lines: list[str]) -> list[str]:
    """Lines without the one that says what the run's own read used."""
    return [line for line in lines if not line.startswith("This read used ")]


def said(lines: list[str]) -> list[str]:
    """Lines as they are compared: without their indent, and without the blank ones."""
    return [line.strip() for line in lines if line.strip()]


def query(request: str) -> dict[str, str]:
    _, _, text = request.partition("?")
    return dict(part.split("=", 1) for part in text.split("&"))


def flat(items: list[dict[str, Any]]) -> list[str]:
    """Every line of an outline, top to bottom."""
    return [line for item in items for line in (item["text"], *flat(item["items"]))]


def advance(recorder: Recorder, odds_api: FakeOddsApi, by: timedelta) -> None:
    recorder.now += by
    odds_api.now += by.total_seconds()


def write_promos(settings: Settings, text: str = PROMOS) -> None:
    settings.promos_file.write_text(text, encoding="utf-8")


def made_up_log(settings: Settings) -> None:
    """Three made-up bets: a winner and a loser from last Sunday, and one still open."""
    sunday = datetime(2026, 12, 6, 13, 0, tzinfo=EASTERN)
    ended = sunday.replace(hour=16)
    write_log(
        settings.bets_file,
        [
            settled("won", id=1, placed=sunday, kickoff=sunday, settled=ended, payout=38.18),
            settled("lost", id=2, placed=sunday, kickoff=sunday, settled=ended, book="draftkings"),
            bet(id=3, stake=15),
        ],
    )


# Promotions


def test_opening_the_promotions_page_reads_no_prices(
    client: TestClient, settings: Settings, odds_api: FakeOddsApi
) -> None:
    write_promos(settings)

    response = client.get("/api/promos")

    assert response.status_code == 200
    assert odds_api.requests == []
    page = response.json()
    assert page["heading"] == "Promotions at Thu Dec 10, 4:00 PM EST"
    # The promotion as it was entered, with nothing recommended yet.
    assert flat(page["promotions"]) == [
        "Sunday bonus bet: FanDuel bonus bet of $25.00",
        "Expires Sun Dec 20, 11:59 PM EST",
        "Terms: One bet.",
    ]
    assert page["remarks"] == ["Expired and left out: Last week's boost"]
    assert page["notes"] == []
    assert page["prices"] == {
        "read": False,
        "lines": [NOT_READ, "A new read costs 3 credits of The Odds API."],
        "can_read": True,
        "credits": 3,
        "per_game": 0,
    }


def test_opening_the_promotions_page_leaves_the_file_as_it_is(
    client: TestClient, settings: Settings
) -> None:
    write_promos(settings)
    before = sorted(settings.promos_file.parent.iterdir())

    first, second = [client.get("/api/promos").json() for _ in range(2)]

    assert settings.promos_file.read_text(encoding="utf-8") == PROMOS
    assert sorted(settings.promos_file.parent.iterdir()) == before
    # The one that is over is still in the file, so each opening says that it is left out.
    assert first == second
    assert first["entered"] == ["Sunday bonus bet"]


GROWING_BOOST = """
[[promotion]]
name = "Growing parlay boost"
book = "fanduel"
kind = "parlay_boost"
boost_by_legs = { 2 = 5, 3 = 10, 4 = 20 }
max_stake = 10
"""


def test_the_promotions_page_shows_a_boost_that_grows_with_the_legs(
    client: TestClient, settings: Settings, command_line: Any
) -> None:
    write_promos(settings, GROWING_BOOST)

    page = client.get("/api/promos").json()

    shown = flat(page["promotions"])
    assert shown == [
        (
            "Growing parlay boost: FanDuel parlay boost that grows with the legs: 5% on 2 "
            "legs, 10% on 3, 20% on 4 or more, stake up to $10.00"
        ),
        "No expiry",
    ]
    # The command line lists it in the same words.
    assert command_line("promos", "--list") == shown


def test_reading_prices_is_refused_unless_the_web_app_asks(
    client: TestClient, settings: Settings, odds_api: FakeOddsApi
) -> None:
    """A form on another website can post here, but it cannot add the header."""
    write_promos(settings)

    for path in POSTS:
        response = client.post(path)

        assert response.status_code == 403
        assert response.json() == {"detail": NOT_FROM_APP}
        assert client.post(path, headers={"X-SportsTools": "yes"}).status_code == 403
    assert odds_api.requests == []
    assert settings.promos_file.read_text(encoding="utf-8") == PROMOS


def test_the_button_reads_prices_and_the_page_says_what_the_command_line_says(
    client: TestClient, settings: Settings, odds_api: FakeOddsApi, command_line: Any
) -> None:
    write_promos(settings)

    response = client.post("/api/promos/prices", headers=FROM_APP)

    assert response.status_code == 200
    assert len(odds_api.requests) == 1
    page = response.json()
    lines = [page["heading"], *flat(page["promotions"]), *page["remarks"], *page["notes"]]
    assert "Expired and removed from the promotions file: Last week's boost" in lines
    assert "Last week's boost" not in settings.promos_file.read_text(encoding="utf-8")
    # Once it is gone there is nothing to say about it.
    later = client.get("/api/promos").json()
    assert later["remarks"] == []
    # The button took the expired promotion out of the file. Put back, the command line
    # takes it out too, and says so in the same words.
    write_promos(settings)
    # Each run says what its own read used, and the second reused the first one's prices.
    assert without_spent(lines) == without_spent(command_line("promos"))
    # The command line reused the prices the page read: no second request was made.
    assert len(odds_api.requests) == 1
    assert "Expected value: $" in "\n".join(lines)
    assert "Price seen 6 h 0 min ago." in "\n".join(lines)
    prices = page["prices"]
    assert prices["read"] is True
    assert prices["credits"] == 0
    assert prices["lines"] == [
        "Prices read under a minute ago, at Thu Dec 10, 4:00 PM EST. Each price below says "
        "how long ago it was seen at its book.",
        REUSED,
    ]


def test_a_file_that_cannot_be_written_has_the_button_leave_the_expired_one_out(
    client: TestClient, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_promos(settings)

    def refuse(*_: object, **__: object) -> None:
        raise PermissionError

    monkeypatch.setattr(prune.tempfile, "NamedTemporaryFile", refuse)
    response = client.post("/api/promos/prices", headers=FROM_APP)

    assert response.status_code == 200
    page = response.json()
    assert page["prices"]["read"] is True
    assert page["entered"] == ["Sunday bonus bet"]
    assert page["remarks"] == ["Expired and left out: Last week's boost"]
    assert settings.promos_file.read_text(encoding="utf-8") == PROMOS


@pytest.mark.parametrize(
    ("failures", "status"),
    [
        ([httpx.Response(401, json=error_json("OUT_OF_USAGE_CREDITS"))], 429),
        ([httpx.Response(401, json=error_json("INVALID_KEY"))], 503),
        ([httpx.ConnectError("made-up failure")] * 4, 502),
    ],
)
def test_a_read_that_fails_leaves_the_expired_promotion_in_the_file(
    client: TestClient,
    settings: Settings,
    odds_api: FakeOddsApi,
    failures: list[httpx.Response | Exception],
    status: int,
) -> None:
    write_promos(settings)
    odds_api.failures += failures

    response = client.post("/api/promos/prices", headers=FROM_APP)

    assert response.status_code == status
    assert settings.promos_file.read_text(encoding="utf-8") == PROMOS
    # The page still names it, and the next read that succeeds takes it out.
    opened = client.get("/api/promos").json()
    assert opened["remarks"] == ["Expired and left out: Last week's boost"]
    read = client.post("/api/promos/prices", headers=FROM_APP).json()
    assert read["remarks"] == ["Expired and removed from the promotions file: Last week's boost"]


def test_a_rules_file_that_cannot_be_read_leaves_the_expired_promotion_in_the_file(
    client: TestClient, settings: Settings, odds_api: FakeOddsApi
) -> None:
    """The prices are read, but there is no page to name the promotion on."""
    write_promos(settings)
    settings.bankroll_file.write_text("budget = ", encoding="utf-8")

    response = client.post("/api/promos/prices", headers=FROM_APP)

    assert response.status_code == 409
    assert len(odds_api.requests) == 1
    assert settings.promos_file.read_text(encoding="utf-8") == PROMOS


def test_the_page_keeps_showing_the_prices_read_and_says_how_old_they_are(
    client: TestClient, settings: Settings, odds_api: FakeOddsApi, recorder: Recorder
) -> None:
    write_promos(settings)
    read = client.post("/api/promos/prices", headers=FROM_APP).json()

    advance(recorder, odds_api, timedelta(minutes=5))
    again = client.post("/api/promos/prices", headers=FROM_APP).json()
    advance(recorder, odds_api, timedelta(hours=2))
    later = client.get("/api/promos").json()

    # Reading again within ten minutes reuses the answer, and opening the page reads nothing.
    assert len(odds_api.requests) == 1
    assert again["prices"]["credits"] == 0
    assert flat(later["promotions"])[:4] == flat(read["promotions"])[:4]
    assert later["prices"]["read"] is True
    assert later["prices"]["credits"] == 3
    assert later["prices"]["lines"][0].startswith("Prices read 2 h 5 min ago, at Thu Dec 10, 4:00")
    assert "Price seen 8 h 5 min ago." in "\n".join(flat(later["promotions"]))

    advance(recorder, odds_api, timedelta(hours=22))
    stale = client.get("/api/promos").json()

    # A day on, the prices are too old to show, and the page says they are not read.
    assert stale["prices"]["read"] is False
    assert stale["prices"]["lines"][0] == NOT_READ
    assert "credits left this month" in stale["prices"]["lines"][-1]
    assert len(odds_api.requests) == 1


def test_the_promotions_page_marks_a_hedge_over_the_bankroll_rules_as_the_command_line_does(
    client: TestClient, settings: Settings, command_line: Any
) -> None:
    write_promos(settings)
    settings.bankroll_file.write_text(
        "budget = 500\nmax_stake = 10\nloss_limit = 100\n", encoding="utf-8"
    )

    page = client.post("/api/promos/prices", headers=FROM_APP).json()

    lines = [page["heading"], *flat(page["promotions"]), *page["remarks"], *page["notes"]]
    assert "This hedge is over your bankroll rules: the maximum stake allows $10.00." in lines
    write_promos(settings)
    # Each run says what its own read used, and the second reused the first one's prices.
    assert without_spent(lines) == without_spent(command_line("promos"))


BOOSTED = """
[[promotion]]
name = "Passing boost"
book = "draftkings"
kind = "boosted_price"
odds = 120
max_stake = 20
games = ["Chiefs"]
market = ["player_pass_yds", "player_pass_yds_alternate"]
player = "backer"
pick = "over"
point = 251.5
kickoff_to = 2026-12-13
"""


def test_a_boosted_price_is_read_for_its_one_game_and_the_page_says_what_that_costs(
    client: TestClient,
    settings: Settings,
    odds_api: FakeOddsApi,
    recorder: Recorder,
    command_line: Any,
) -> None:
    write_promos(settings, BOOSTED)

    unread = client.get("/api/promos").json()

    # Opening the page reads nothing, not even the free list of games. Until that list is
    # kept, the boosted price counts as one game: a credit for each of its two markets.
    assert odds_api.requests == []
    assert unread["prices"]["credits"] == 2
    assert unread["prices"]["lines"] == [NOT_READ, "A new read costs 2 credits of The Odds API."]

    page = client.post("/api/promos/prices", headers=FROM_APP).json()

    assert [request.partition("?")[0] for request in odds_api.requests] == [
        EVENTS_PATH,
        EVENT_ODDS_PATH,
    ]
    lines = [page["heading"], *flat(page["promotions"]), *page["remarks"], *page["notes"]]
    # Each run says what its own read used, and the second reused the first one's prices.
    assert without_spent(lines) == without_spent(command_line("promos"))
    assert "The bet, at its boosted price:" in lines
    assert page["prices"]["credits"] == 0
    # The list of games holds no price, so the page gives the age of the prices alone.
    assert page["prices"]["lines"][0].startswith("Prices read under a minute ago")

    advance(recorder, odds_api, timedelta(minutes=30))
    later = client.get("/api/promos").json()

    # Half an hour on the prices are still shown, and reading the one game again costs 2.
    assert len(odds_api.requests) == 2
    assert later["prices"]["read"] is True
    assert later["prices"]["credits"] == 2
    assert later["prices"]["lines"][0].startswith("Prices read 30 min ago")


def test_the_page_names_a_game_the_provider_no_longer_has_and_shows_the_rest(
    client: TestClient,
    settings: Settings,
    odds_api: FakeOddsApi,
    recorder: Recorder,
    command_line: Any,
) -> None:
    write_promos(settings, PROMOS + BOOSTED)
    del odds_api.routes[EVENT_ODDS_PATH]

    response = client.post("/api/promos/prices", headers=FROM_APP)

    assert response.status_code == 200
    page = response.json()
    lines = [page["heading"], *flat(page["promotions"]), *page["remarks"], *page["notes"]]
    gone = (
        "The odds provider no longer has Dallas Cowboys at Kansas City Chiefs, which may have been "
        "postponed or moved, so there is nothing to set the boosted price against. The list of "
        "games is kept for an hour: to look again, read the prices after that, or with --refresh "
        "on the command line."
    )
    assert gone in lines
    assert "Best play:" in lines
    assert "This read used 3 credits of The Odds API." in lines
    # Nothing is asked again within ten minutes, so a new read costs nothing.
    assert (page["prices"]["read"], page["prices"]["credits"]) == (True, 0)
    # The read took the expired promotion out of the file. Put back, both name it.
    write_promos(settings, PROMOS + BOOSTED)
    assert without_spent(lines) == without_spent(command_line("promos"))

    # A bet for another promotion is still worked out from the same prices, and logged.
    (play,) = [each for each in page["plays"] if each["kind"] == "play"]
    body = {key: play[key] for key in ("promotion", "version", "odds", "stake")}
    assert client.post("/api/promos/log", json=body, headers=FROM_APP).status_code == 200

    # The page says it again later, without asking, and counts asking again in a new read.
    requests = len(odds_api.requests)
    advance(recorder, odds_api, timedelta(minutes=30))
    later = client.get("/api/promos").json()
    assert gone in flat(later["promotions"])
    assert later["prices"]["credits"] == 3 + 2
    assert len(odds_api.requests) == requests


def test_the_page_with_no_price_but_of_a_game_that_is_gone_says_it_was_read(
    client: TestClient, settings: Settings, odds_api: FakeOddsApi
) -> None:
    write_promos(settings, BOOSTED)
    del odds_api.routes[EVENT_ODDS_PATH]

    page = client.post("/api/promos/prices", headers=FROM_APP).json()

    assert page["prices"]["lines"][0].startswith("Prices read under a minute ago")
    assert any("no longer has" in line for line in flat(page["promotions"]))
    # It does not say that every price was reused, as there was none.
    assert "This read used no credits of The Odds API." in page["notes"]


def test_any_other_error_from_one_game_still_stops_the_read(
    client: TestClient, settings: Settings, odds_api: FakeOddsApi
) -> None:
    write_promos(settings, PROMOS + BOOSTED)
    odds_api.failing[EVENT_ODDS_PATH] = [httpx.Response(422, json=error_json("INVALID_MARKET"))]

    response = client.post("/api/promos/prices", headers=FROM_APP)

    assert response.status_code == 502
    assert "INVALID_MARKET" in response.json()["detail"]


def test_a_boosted_price_without_the_day_of_its_game_costs_nothing_and_asks_for_it(
    client: TestClient, settings: Settings, odds_api: FakeOddsApi
) -> None:
    undated = BOOSTED.replace("kickoff_to = 2026-12-13", "expires = 2026-12-27")
    write_promos(settings, PROMOS + undated)

    unread = client.get("/api/promos").json()
    page = client.post("/api/promos/prices", headers=FROM_APP).json()

    # The bonus bet has the sport read for its three markets, and the boost adds no read.
    assert unread["prices"]["credits"] == 3
    assert [request.partition("?")[0] for request in odds_api.requests] == [ODDS_PATH]
    lines = flat(page["promotions"])
    assert NO_DAY in lines
    assert "The bet, at its boosted price:" not in lines


def test_a_boosted_price_on_a_market_the_sport_is_read_for_adds_nothing_to_the_cost(
    client: TestClient, settings: Settings, odds_api: FakeOddsApi, command_line: Any
) -> None:
    moneyline = BOOSTED.replace(
        'market = ["player_pass_yds", "player_pass_yds_alternate"]', 'market = "h2h"'
    ).replace('player = "backer"\npick = "over"\npoint = 251.5', 'pick = "Cowboys"')
    assert "player" not in moneyline
    write_promos(settings, PROMOS + moneyline)

    unread = client.get("/api/promos").json()

    # The bonus bet has the sport read for its three markets, the moneyline among them.
    assert unread["prices"]["credits"] == 3
    page = client.post("/api/promos/prices", headers=FROM_APP).json()
    assert [request.partition("?")[0] for request in odds_api.requests] == [ODDS_PATH]
    lines = [page["heading"], *flat(page["promotions"]), *page["remarks"], *page["notes"]]
    # The read took the expired promotion out of the file. Put back, both name it.
    write_promos(settings, PROMOS + moneyline)
    # Each run says what its own read used, and the second reused the first one's prices.
    assert without_spent(lines) == without_spent(command_line("promos"))
    assert "Dallas Cowboys moneyline +120 at DraftKings" in lines
    assert page["prices"]["credits"] == 0


PROP_BOOST = """
[[promotion]]
name = "Prop boost"
book = "fanduel"
kind = "profit_boost"
boost = 50
max_stake = 25
markets = ["player_pass_yds"]
games = ["Chiefs"]
expires = 2026-12-27
"""


def test_a_boost_on_player_props_says_what_each_game_adds_until_the_games_are_listed(
    client: TestClient,
    settings: Settings,
    odds_api: FakeOddsApi,
    recorder: Recorder,
    command_line: Any,
) -> None:
    write_promos(settings, PROP_BOOST)

    unread = client.get("/api/promos").json()

    # The page reads nothing unasked, so the games it covers are not counted yet.
    assert odds_api.requests == []
    assert (unread["prices"]["credits"], unread["prices"]["per_game"]) == (0, 1)
    assert unread["prices"]["lines"] == [
        NOT_READ,
        "A new read costs up to 1 credit of The Odds API for each game whose player props "
        "or alternate lines are read. The games are counted once their list is read, which "
        "is free and comes with the first read.",
    ]

    page = client.post("/api/promos/prices", headers=FROM_APP).json()

    assert [request.partition("?")[0] for request in odds_api.requests] == [
        EVENTS_PATH,
        EVENT_ODDS_PATH,
    ]
    lines = [page["heading"], *flat(page["promotions"]), *page["remarks"], *page["notes"]]
    assert "This read used 1 credit of The Odds API." in lines
    assert "Its player props (player_pass_yds) were priced in 1 of 1 game it covers." in lines
    assert without_spent(lines) == without_spent(command_line("promos"))
    assert (page["prices"]["credits"], page["prices"]["per_game"]) == (0, 0)

    advance(recorder, odds_api, timedelta(minutes=30))
    later = client.get("/api/promos").json()

    # With the list of games kept, the one game it covers is counted.
    assert (later["prices"]["credits"], later["prices"]["per_game"]) == (1, 0)
    assert later["prices"]["lines"][-1] == "A new read costs 1 credit of The Odds API."


def test_with_no_active_promotion_there_is_nothing_to_read(
    client: TestClient, settings: Settings, odds_api: FakeOddsApi
) -> None:
    write_promos(settings, "[[promotion]]" + EXPIRED_ONLY)

    page = client.post("/api/promos/prices", headers=FROM_APP).json()

    assert odds_api.requests == []
    assert page["promotions"] == []
    assert page["remarks"] == [
        "No promotion in the file is active.",
        "Expired and removed from the promotions file: Last week's boost",
    ]
    assert page["prices"] == {
        "read": False,
        "lines": [NOTHING_TO_READ],
        "can_read": False,
        "credits": 0,
        "per_game": 0,
    }


@pytest.mark.parametrize("markets", ["", 'markets = ["player_pass_yds"]\n'])
def test_the_promotions_page_names_a_team_that_is_in_no_listed_game(
    client: TestClient, settings: Settings, command_line: Any, markets: str
) -> None:
    write_promos(settings, f"{ONE_TEAM}{markets}")

    page = client.post("/api/promos/prices", headers=FROM_APP).json()

    said = "No listed game has a team called Nobody. Check the name and the sport."
    assert said in flat(page["promotions"])
    assert said in command_line("promos")
    # It says the same when it is opened again, which reads nothing.
    assert said in flat(client.get("/api/promos").json()["promotions"])


def test_without_a_promotions_file_the_page_says_how_to_make_one(
    client: TestClient, settings: Settings, odds_api: FakeOddsApi
) -> None:
    how = (
        f"There is no promotions file at {settings.promos_file} yet. Add a promotion here, which "
        "makes it, or copy promos.example.toml to promos.toml and enter your own."
    )

    for response in (
        client.get("/api/promos"),
        client.post("/api/promos/prices", headers=FROM_APP),
    ):
        assert response.status_code == 200
        page = response.json()
        assert (page["promotions"], page["remarks"], page["notes"]) == ([], [how], [])
        assert page["prices"] == {
            "read": False,
            "lines": [NOTHING_TO_READ],
            "can_read": False,
            "credits": 0,
            "per_game": 0,
        }
    assert odds_api.requests == []


def test_a_promotions_file_that_cannot_be_understood_is_an_error(
    client: TestClient, settings: Settings
) -> None:
    write_promos(settings, "[[promotion]]\nname = ")

    response = client.get("/api/promos")

    assert response.status_code == 409
    assert response.json()["detail"].startswith("The promotions file is not valid TOML")


def test_without_a_key_the_page_says_so_and_the_button_cannot_read(
    recorder: Recorder, tmp_path: Path
) -> None:
    settings = make_settings(tmp_path)
    write_promos(settings)
    recorder.now = NOW
    # The engine's own way of opening the provider, which stops at the missing key.
    client = make_client(make_engine(recorder, settings, prices=MemoryCache()))

    page = client.get("/api/promos").json()
    response = client.post("/api/promos/prices", headers=FROM_APP)

    assert page["prices"]["can_read"] is False
    assert page["prices"]["lines"] == [NOT_READ, NO_KEY]
    assert response.status_code == 503
    assert response.json() == {"detail": "No API key for The Odds API. Set ODDS_API_KEY in .env."}


# Smart bets


def test_opening_the_smart_bets_page_reads_no_prices_and_shows_the_helpline(
    client: TestClient, odds_api: FakeOddsApi
) -> None:
    response = client.get("/api/smart-bets")

    assert response.status_code == 200
    assert odds_api.requests == []
    assert response.json() == {
        "heading": "Smart bets for the NFL at Thu Dec 10, 4:00 PM EST",
        "sport": "americanfootball_nfl",
        # The made-up markets list has no college sport, so none is offered.
        "sports": [
            {"key": "americanfootball_nfl", "name": "NFL"},
            {"key": "basketball_nba", "name": "NBA"},
            {"key": "icehockey_nhl", "name": "NHL"},
        ],
        "summary": [],
        "bets": [],
        "to_log": [],
        "notes": [HELPLINE],
        "prices": {
            "read": False,
            "lines": [NOT_READ, "A new read costs 3 credits of The Odds API."],
            "can_read": True,
            "credits": 3,
            "per_game": 0,
        },
    }


def test_the_smart_bets_page_says_what_the_command_line_says(
    client: TestClient, settings: Settings, odds_api: FakeOddsApi, command_line: Any
) -> None:
    settings.bankroll_file.write_text(RULES, encoding="utf-8")
    made_up_log(settings)

    response = client.post("/api/smart-bets/prices", headers=FROM_APP)

    assert response.status_code == 200
    page = response.json()
    lines = [page["heading"], *page["summary"], *flat(page["bets"]), *page["notes"]]
    assert lines == command_line("smart-bets")
    assert len(odds_api.requests) == 1
    assert page["summary"][0] == (
        "1 price at FanDuel, DraftKings and BetMGM beats the fair price by 1% or more, in 1 "
        "upcoming game."
    )
    # The stakes come from the made-up bankroll rules, with the made-up log counted in.
    assert "on a bankroll of $" in page["summary"][1]
    assert page["bets"][0]["text"] == "1. Dallas Cowboys moneyline +195 at FanDuel"
    assert HELPLINE in page["notes"]
    assert page["prices"]["read"] is True

    # Opening the page afterwards shows the same list from the prices kept.
    assert client.get("/api/smart-bets").json() == page
    assert len(odds_api.requests) == 1


def test_the_smart_bets_page_counts_open_bets_as_the_command_line_does(
    client: TestClient, settings: Settings, command_line: Any
) -> None:
    settings.bankroll_file.write_text(RULES, encoding="utf-8")
    words = {"event": "Cowboys at Chiefs", "event_id": None}
    write_log(
        settings.bets_file,
        [
            bet(id=1, stake=30),
            bet(id=2, stake=5, **words),
            parlay(EVENT_ID, id=3, stake=9, leg_count=2),
        ],
    )

    page = client.post("/api/smart-bets/prices", headers=FROM_APP).json()

    lines = [page["heading"], *page["summary"], *flat(page["bets"]), *page["notes"]]
    assert lines == command_line("smart-bets")
    assert page["summary"][2].startswith("1 open bet (number 2) was logged in your own words")
    assert page["summary"][3].startswith("1 open parlay (number 3) has one or more legs not ")
    assert (
        "Stake: $1.00, because bets on one game share one maximum stake, and you have $39.00 "
        "on this game in open bets."
    ) in flat(page["bets"])[4]


@pytest.mark.parametrize("rules", [RULES.replace("40", "20"), None])
def test_the_smart_bets_page_and_the_command_line_give_a_logged_bet_no_new_stake(
    client: TestClient,
    settings: Settings,
    odds_api: FakeOddsApi,
    command_line: Any,
    rules: str | None,
) -> None:
    def markets(home: float, over: float, other: float) -> list[dict[str, Any]]:
        total = [
            {"name": "Over", "price": over, "point": 44.5},
            {"name": "Under", "price": other, "point": 44.5},
        ]
        return [moneyline_json(home, other), market_json("totals", total)]

    others = [book_json(key, key.title(), markets(1.91, 1.91, 1.91)) for key in OTHER_BOOKS]
    fanduel = book_json("fanduel", "FanDuel", markets(2.1, 2.09, 1.85))
    odds_api.routes[ODDS_PATH] = [event_json(bookmakers=[*others, fanduel])]
    if rules is not None:
        settings.bankroll_file.write_text(rules, encoding="utf-8")

    def page_lines() -> list[str]:
        page = client.get("/api/smart-bets").json()
        return [page["heading"], *page["summary"], *flat(page["bets"]), *page["notes"]]

    first, _ = client.post("/api/smart-bets/prices", headers=FROM_APP).json()["to_log"]
    listed = {"sport": "americanfootball_nfl", "version": first["version"], "odds": 110}

    logged = client.post("/api/smart-bets/log", json=listed | {"stake": 15}, headers=FROM_APP)
    page, command = page_lines(), command_line("smart-bets")
    (kept,) = client.get("/api/bets").json()["bets"]
    note = {"version": kept["version"], "note": "price moved late"}
    noted = client.post("/api/bets/1/edit", json=note, headers=FROM_APP)
    noted_page, noted_command = page_lines(), command_line("smart-bets")

    assert (logged.status_code, noted.status_code) == (200, 200)
    assert page == command == noted_page == noted_command
    said_of_stakes = [line for line in command if line.startswith("Stake: ")]
    nothing_more, left = said_of_stakes
    assert nothing_more == "Stake: nothing more, because this bet is in your log already."
    assert left.startswith("Stake: $5.00, because " if rules else "Stake: 0.")


def test_a_list_with_nothing_on_it_still_shows_the_helpline(
    client: TestClient, odds_api: FakeOddsApi
) -> None:
    odds_api.routes[ODDS_PATH] = []

    page = client.post("/api/smart-bets/prices", headers=FROM_APP).json()

    assert page["summary"] == [
        (
            "The odds provider shows no upcoming games with prices for the NFL. That is usual "
            "between seasons."
        )
    ]
    assert page["bets"] == []
    assert page["notes"][0] == HELPLINE
    assert page["prices"]["read"] is True


def test_a_used_up_quota_is_reported_and_nothing_is_kept(
    client: TestClient, odds_api: FakeOddsApi
) -> None:
    odds_api.failures.append(httpx.Response(401, json=error_json("OUT_OF_USAGE_CREDITS")))

    response = client.post("/api/smart-bets/prices", headers=FROM_APP)

    assert response.status_code == 429
    assert response.json() == {"detail": "The Odds API quota for this month is used up"}
    assert client.get("/api/smart-bets").json()["prices"]["read"] is False


def test_a_provider_that_does_not_answer_is_a_bad_gateway(
    client: TestClient, odds_api: FakeOddsApi
) -> None:
    odds_api.failures += [httpx.ConnectError("made-up failure")] * 4

    response = client.post("/api/smart-bets/prices", headers=FROM_APP)

    assert response.status_code == 502
    assert "did not answer" in response.json()["detail"]


# The bet log


def test_before_any_bet_the_log_page_says_how_to_start_one(
    client: TestClient, settings: Settings
) -> None:
    page = client.get("/api/bets").json()

    assert page["heading"] == "Bet log"
    # The page's Add a bet form makes the log. Importing a file is the command line's alone,
    # and the service takes no --file: its log is SPORTSTOOLS_BETS_FILE.
    assert page["notice"] == (
        f"There is no bet log at {settings.bets_file} yet. Add a bet here, which makes it, or "
        "import a file of bets with `sportstools bets import`."
    )
    assert (page["sections"], page["bets"], page["open"]) == ([], [], None)
    assert page["notes"][-1] == BANKROLL_HELPLINE


# The web app's own files, whose forms and tabs the betting pages' words name.
WEB = Path(__file__).parents[2] / "web" / "src"


def test_the_forms_and_the_tab_the_betting_pages_name_are_on_the_bets_page() -> None:
    forms = (WEB / "BetForms.tsx").read_text(encoding="utf-8")
    tabs = (WEB / "BetsPage.tsx").read_text(encoding="utf-8")

    # Before a log exists, and when a parlay is no longer worth logging from Promotions,
    # the words send the owner to Add a bet.
    assert "<summary>Add a bet</summary>" in forms
    assert "Add a bet here" in NO_BET_LOG
    assert "under Add a bet on the Bets page" in NOT_WORTH_LOGGING
    # The year's record sends the owner to the form that settles each bet on the Log tab.
    assert "`Settle bet ${String(betId)}`" in forms
    assert '["log", "Log", links.bets]' in tabs
    assert BETS_PAGE.settle.startswith("Settle each one under it on the Log tab")


def test_the_log_page_says_what_the_command_line_says(
    client: TestClient, settings: Settings, command_line: Any
) -> None:
    made_up_log(settings)

    page = client.get("/api/bets").json()

    report = [page["heading"], *flat(page["sections"]), page["open"], *page["notes"]]
    printed = command_line("bets", "report")
    # The steps it names are the page's: its button reads the closing prices.
    assert report == [on_the_page(line) for line in printed]
    assert flat(page["sections"])[-1] == (
        "No bet has a closing price yet. Press Read closing prices within an hour of kickoff "
        "to read them."
    )
    assert page["heading"] == "Bet log at Thu Dec 10, 4:00 PM EST: 3 bets, 2 settled and 1 open"
    assert page["notice"] is None
    listed = [on_the_page(line) for line in command_line("bets", "list")]
    assert flat([entry["item"] for entry in page["bets"]]) == listed
    # Newest first, each with its number and whether it is still open.
    assert [(entry["id"], entry["open"]) for entry in page["bets"]] == [
        (3, True),
        (2, False),
        (1, False),
    ]
    assert page["notes"][-1] == BANKROLL_HELPLINE


def test_the_log_page_says_what_the_bonus_bets_returned_as_the_command_line_does(
    client: TestClient, settings: Settings, command_line: Any
) -> None:
    sunday = datetime(2026, 12, 6, 13, 0, tzinfo=EASTERN)
    ended = {"placed": sunday, "kickoff": sunday, "settled": sunday.replace(hour=16)}
    write_log(
        settings.bets_file,
        [
            # A made-up bonus bet in the owner's own words, which gets no closing price.
            settled("won", id=1, odds=150, stake=10, bonus_bet=True, event_id=None, **ended),
            bet(id=2, stake=15),
        ],
    )

    page = client.get("/api/bets").json()

    report = [page["heading"], *flat(page["sections"]), page["open"], *page["notes"]]
    assert report == [on_the_page(line) for line in command_line("bets", "report")]
    found = [item for item in page["sections"] if item["text"] == "Bonus bets"]
    assert len(found) == 1
    assert [item["text"] for item in found[0]["items"]] == [
        "1 bonus bet, $10.00 face value: 1 won, 0 lost.",
        "Returned: $15.00 in cash, 150% ± 144% of face value (1 bet).",
        "No worth at the close for 1 bet: 1 logged without what a closing price takes.",
        # Named by the page's own forms, where the command line names its commands.
        f"A bonus bet is valued at the close from its closing price, which takes "
        f"{BETS_PAGE.needs}.",
        (
            "The promotions count a bonus bet at 70% of face value unless a promotion sets "
            "its own, and these figures do not change that."
        ),
    ]


def test_a_log_that_cannot_be_read_is_an_error_in_the_engines_words(
    client: TestClient, settings: Settings
) -> None:
    settings.bets_file.write_text("not,a,bet,log\n1,2,3,4\n", encoding="utf-8")

    response = client.get("/api/bets")

    assert response.status_code == 409
    assert response.json()["detail"].startswith("The bet log at ")


def test_the_bankroll_page_says_what_the_command_line_says(
    client: TestClient, settings: Settings, command_line: Any
) -> None:
    settings.bankroll_file.write_text(RULES, encoding="utf-8")
    made_up_log(settings)

    page = client.get("/api/bets/bankroll").json()

    assert [*flat(page["sections"]), *page["notes"]] == command_line("bets", "bankroll")
    assert [section["text"] for section in page["sections"]] == [
        "Bankroll rules",
        "Where it stands at Thu Dec 10, 4:00 PM EST",
    ]
    assert page["sections"][0]["items"][0] == {"text": "Budget: $2,000.00", "items": []}
    assert BANKROLL_HELPLINE in page["notes"][0]


def test_without_bankroll_rules_the_page_says_how_to_set_them(
    client: TestClient, settings: Settings
) -> None:
    page = client.get("/api/bets/bankroll").json()

    assert page["sections"] == []
    assert page["notice"].startswith(f"There are no bankroll rules at {settings.bankroll_file}.")
    assert BANKROLL_HELPLINE in page["notes"][0]

    settings.bankroll_file.write_text("budget = -1\n", encoding="utf-8")
    assert client.get("/api/bets/bankroll").status_code == 409


def test_the_year_page_says_what_the_command_line_says(
    client: TestClient, settings: Settings, command_line: Any
) -> None:
    made_up_log(settings)
    last_year = datetime(2025, 11, 2, 16, 0, tzinfo=EASTERN)
    old = settled("won", id=4, placed=last_year, kickoff=last_year, settled=last_year, payout=40)
    write_log(settings.bets_file, [*read_log(settings.bets_file), old])

    page = client.get("/api/bets/summary").json()
    earlier = client.get("/api/bets/summary", params={"year": 2025}).json()

    assert (page["year"], page["years"]) == (2026, [2025, 2026])
    lines = [*page["title"], *flat(page["sections"]), *page["remarks"], *page["notes"]]
    printed = command_line("bets", "summary")
    # The bet still open is settled on the page's Log tab, where the command line names
    # `bets settle`. The rest is the command line's, word for word.
    assert lines == [on_the_page(line) for line in printed]
    still_open = "1 bet placed in 2026 or earlier is still open and not counted."
    assert page["remarks"][-1] == (
        f"{still_open} Settle each one under it on the Log tab to record how it ended."
    )
    assert f"{still_open} `sportstools bets settle` records how each one ended." in printed
    assert page["title"][1] == "The year is not over, so these totals are not final."
    assert earlier["year"] == 2025
    earlier_printed = command_line("bets", "summary", "--year", "2025")
    assert [
        *earlier["title"],
        *flat(earlier["sections"]),
        *earlier["remarks"],
        *earlier["notes"],
    ] == [on_the_page(line) for line in earlier_printed]


def test_a_year_without_a_log_is_empty_and_a_year_that_cannot_be_one_is_refused(
    client: TestClient,
) -> None:
    page = client.get("/api/bets/summary").json()

    assert page["years"] == [2026]
    assert flat(page["sections"]) == ["The log has no bet that settled in 2026."]
    assert client.get("/api/bets/summary", params={"year": "soon"}).status_code == 422
    assert client.get("/api/bets/summary", params={"year": 12}).status_code == 422


# On a network, behind the login


def test_the_betting_pages_need_a_login_on_a_network(
    engine: Engine, settings: Settings, odds_api: FakeOddsApi
) -> None:
    write_promos(settings)
    made_up_log(settings)
    client = network_client(engine)

    for path in GETS:
        response = client.get(path)
        assert (response.status_code, response.json()) == (401, {"detail": NOT_LOGGED_IN})
    for path in POSTS:
        response = client.post(path, headers=FROM_APP)
        assert (response.status_code, response.json()) == (401, {"detail": NOT_LOGGED_IN})
    # Nothing was read, so no credit was spent.
    assert odds_api.requests == []

    assert log_in(client).is_success
    for path in GETS:
        assert client.get(path).is_success


def test_the_betting_pages_are_never_kept_by_a_browser(client: TestClient) -> None:
    for path in GETS[1:]:
        assert client.get(path).headers["cache-control"] == "no-store"


# The Pennsylvania markets list


def test_the_pages_read_only_the_markets_on_the_pennsylvania_list(
    client: TestClient, settings: Settings, odds_api: FakeOddsApi, command_line: Any
) -> None:
    write_markets(settings.markets_file, entry(("fanduel",), "americanfootball_nfl", ("h2h",)))
    write_promos(settings)

    smart = client.post("/api/smart-bets/prices", headers=FROM_APP).json()
    promos = client.post("/api/promos/prices", headers=FROM_APP).json()

    assert [query(request)["markets"] for request in odds_api.requests] == ["h2h"]
    assert [smart["heading"], *smart["summary"], *flat(smart["bets"]), *smart["notes"]] == (
        command_line("smart-bets")
    )
    assert smart["summary"][1] == (
        "Left out, because your Pennsylvania markets list (pa-markets.toml) does not have "
        "them for the NFL: spreads and totals at FanDuel; h2h, spreads and totals at "
        "DraftKings; h2h, spreads and totals at BetMGM."
    )
    assert promos["prices"]["read"] is True


def test_with_no_market_on_the_list_the_smart_bets_page_has_nothing_to_read(
    client: TestClient, settings: Settings, odds_api: FakeOddsApi
) -> None:
    write_markets(settings.markets_file, entry(("fanduel",), "basketball_nba", ("h2h",)))

    page = client.get("/api/smart-bets").json()
    read = client.post("/api/smart-bets/prices", headers=FROM_APP).json()

    assert odds_api.requests == []
    # It still opens on the NFL, says why there is nothing to read and offers the sport that
    # the list has.
    assert page["prices"] == {
        "read": False,
        "lines": [NO_MARKET_TO_READ],
        "can_read": False,
        "credits": 0,
        "per_game": 0,
    }
    assert page["sport"] == "americanfootball_nfl"
    assert [sport["name"] for sport in page["sports"]] == ["NFL", "NBA"]
    assert read == page
    assert page["summary"] == [
        (
            "None of the markets asked for is on your Pennsylvania markets list for the NFL at "
            "FanDuel, DraftKings or BetMGM, so no prices were read. Add a market to "
            "pa-markets.toml once you have seen it offered there in Pennsylvania."
        )
    ]


def test_a_missing_pennsylvania_list_is_an_error(
    client: TestClient, settings: Settings, odds_api: FakeOddsApi
) -> None:
    write_promos(settings)
    settings.markets_file.unlink()

    for response in (client.get("/api/promos"), client.get("/api/smart-bets")):
        assert response.status_code == 409
        assert response.json()["detail"].startswith("There is no Pennsylvania markets list at ")
    assert odds_api.requests == []


PROP_PARLAY_BOOST = """
[[promotion]]
name = "Prop parlay boost"
book = "fanduel"
kind = "parlay_boost"
boost = 50
legs = 2
max_stake = 10
markets = ["totals", "player_pass_yds"]
"""


def test_a_parlay_boost_on_props_reads_which_team_each_player_is_on(
    client: TestClient, settings: Settings, recorder: Recorder
) -> None:
    write_promos(settings, PROMOS)
    client.get("/api/promos")
    assert "/players/nfl" not in recorder.sleeper.requests

    write_promos(settings, PROP_PARLAY_BOOST)
    response = client.get("/api/promos")

    assert response.status_code == 200
    # Sleeper's player list, for each player's team, which costs no credits.
    assert "/players/nfl" in recorder.sleeper.requests


def test_the_smart_bets_page_counts_the_chance_of_a_push(
    recorder: Recorder, settings: Settings, odds_api: FakeOddsApi, prices: MemoryCache
) -> None:
    line = [
        {"name": "Kansas City Chiefs", "price": 1.91, "point": -3.0},
        {"name": "Dallas Cowboys", "price": 1.91, "point": 3.0},
    ]
    others = [book_json(key, key.title(), [market_json("spreads", line)]) for key in OTHER_BOOKS]
    better = [{**line[0], "price": 2.15}, {**line[1], "price": 1.71}]
    fanduel = book_json("fanduel", "FanDuel", [market_json("spreads", better)])
    odds_api.routes[ODDS_PATH] = [event_json(bookmakers=[*others, fanduel])]
    asked: list[date] = []

    def pushes(today: date) -> PushChances:
        asked.append(today)
        return PushChances([PastGame(2024, 3.0, 3, None, 44)], min_games=1)

    recorder.now = NOW
    engine = make_engine(
        recorder,
        settings,
        prices=prices,
        odds=lambda cache: odds_api.client(cache=cache),
        pushes=pushes,
    )

    page = make_client(engine).post("/api/smart-bets/prices", headers=FROM_APP).json()

    # The one past game near the line landed on it, so the bet always pushes: no edge.
    assert page["bets"] == []
    assert asked == [NOW.astimezone(EASTERN).date()]


SPREAD_BOOST = """
[[promotion]]
name = "Spread boost"
book = "fanduel"
kind = "profit_boost"
boost = 30
max_stake = 50
markets = ["spreads"]
expires = 2026-12-20
"""


def test_the_promotions_page_counts_a_push_as_the_command_line_does(
    recorder: Recorder,
    settings: Settings,
    odds_api: FakeOddsApi,
    prices: MemoryCache,
    command_line: Any,
) -> None:
    write_promos(settings, SPREAD_BOOST)
    odds_api.routes[ODDS_PATH] = [whole_spread_json()]
    past = PushChances([PastGame(2024, 3.0, 3 if n == 0 else 7, None, 44) for n in range(10)])
    asked: list[date] = []

    def pushes(today: date) -> PushChances:
        asked.append(today)
        return past

    recorder.now = NOW
    engine = make_engine(
        recorder,
        settings,
        prices=prices,
        odds=lambda cache: odds_api.client(cache=cache),
        pushes=pushes,
    )

    page = make_client(engine).post("/api/promos/prices", headers=FROM_APP).json()

    lines = [page["heading"], *flat(page["promotions"]), *page["remarks"], *page["notes"]]
    assert "Expected value: $4.19" in lines
    assert "Past results for the chance of a push: nflverse (CC BY 4.0)." in lines
    today = NOW.astimezone(EASTERN).date()
    assert asked == [today]
    shown, printed = without_spent(lines), without_spent(command_line("promos", pushes=past))
    assert shown == printed


def test_the_promotions_page_says_when_the_past_results_could_not_be_read(
    recorder: Recorder, settings: Settings, odds_api: FakeOddsApi, prices: MemoryCache
) -> None:
    write_promos(settings, SPREAD_BOOST)
    odds_api.routes[ODDS_PATH] = [whole_spread_json()]

    def offline(today: date) -> PushChances:
        raise NflverseError("Could not load nflverse's results: offline")

    recorder.now = NOW
    engine = make_engine(
        recorder,
        settings,
        prices=prices,
        odds=lambda cache: odds_api.client(cache=cache),
        pushes=offline,
    )

    response = make_client(engine).post("/api/promos/prices", headers=FROM_APP)

    assert response.status_code == 200
    page = response.json()
    why = (
        "The chance of a push could not be worked out (Could not load nflverse's results: "
        "offline), so no expected value on a whole-number line counts it."
    )
    plays = flat(page["promotions"])
    assert page["remarks"] == [why]
    assert "Expected value: $4.65" in plays
