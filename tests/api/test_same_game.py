"""Checking a same-game parlay's price from the promotions page. Every game and price is
made up, and the answers are checked against the command line's own, line for line."""

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from sportstools import cli
from sportstools.api.app import BETTING_OFF
from sportstools.api.engine import PAIRS_CHANGED, PRICES_NOT_KEPT, Engine
from sportstools.cli import main
from sportstools.config import Settings
from sportstools.sleeper.cache import MemoryCache
from tests.api.builders import FROM_APP, Recorder, make_client, make_engine, make_settings
from tests.odds.fakes import (
    API_KEY,
    EVENT_ODDS_PATH,
    EVENTS_PATH,
    ODDS_PATH,
    FakeOddsApi,
    book_json,
    event_json,
    market_json,
)

EASTERN = ZoneInfo("America/New_York")
NOW = datetime(2026, 12, 10, 21, 0, tzinfo=UTC)
CHECK = "/api/promos/same-game"
PAIR = "Kansas City Chiefs -6.5 + Under 47.5"

BOOST = """
[[promotion]]
name = "Two-leg boost"
book = "fanduel"
kind = "parlay_boost"
boost = 50
legs = 2
max_stake = 25
max_extra = 10
expires = 2026-12-20
"""

BONUS_BET = """
[[promotion]]
name = "Sunday bonus bet"
book = "fanduel"
kind = "bonus_bet"
amount = 25
expires = 2026-12-20
"""


def spreads(home: float, away: float) -> dict[str, Any]:
    return market_json(
        "spreads",
        [
            {"name": "Kansas City Chiefs", "price": home, "point": -6.5},
            {"name": "Dallas Cowboys", "price": away, "point": 6.5},
        ],
    )


def totals(over: float, under: float) -> dict[str, Any]:
    return market_json(
        "totals",
        [
            {"name": "Over", "price": over, "point": 47.5},
            {"name": "Under", "price": under, "point": 47.5},
        ],
    )


def game(under: float = 2.0) -> dict[str, Any]:
    return event_json(
        bookmakers=[
            book_json("fanduel", "FanDuel", [spreads(1.95, 1.87), totals(1.91, under)]),
            book_json("draftkings", "DraftKings", [spreads(1.91, 1.91), totals(1.91, 1.91)]),
        ]
    )


@pytest.fixture
def odds_api() -> FakeOddsApi:
    fake = FakeOddsApi()
    fake.now = NOW.timestamp()
    fake.routes = {EVENTS_PATH: [event_json()], ODDS_PATH: [game()]}
    return fake


@pytest.fixture
def prices(odds_api: FakeOddsApi) -> MemoryCache:
    """Where the stand-in's answers are kept. The engine and the command line share it."""
    return MemoryCache(clock=odds_api.clock)


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    found = make_settings(tmp_path, odds_api_key=API_KEY)
    found.promos_file.write_text(BOOST + BONUS_BET, encoding="utf-8")
    return found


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

    def run(*argv: str) -> list[str]:
        capsys.readouterr()
        assert main(list(argv), settings=settings, odds=odds_api.client(cache=prices)) == 0
        return [line.strip() for line in capsys.readouterr().out.splitlines() if line.strip()]

    return run


def flat(items: list[dict[str, Any]]) -> list[str]:
    """Every line of an outline, top to bottom."""
    return [line for item in items for line in (item["text"], *flat(item["items"]))]


def read_prices(client: TestClient) -> dict[str, Any]:
    response = client.post("/api/promos/prices", headers=FROM_APP)
    assert response.status_code == 200
    page: dict[str, Any] = response.json()
    return page


def check(client: TestClient, **params: Any) -> Any:
    asked = {"promotion": "Two-leg boost", "number": 1, "price": "+300", **params}
    return client.get(CHECK, params=asked)


def test_the_page_lists_each_pair_with_its_promotion(client: TestClient) -> None:
    page = read_prices(client)

    assert page["same_game"] == [
        {"section": 0, "promotion": "Two-leg boost", "number": 1, "pair": PAIR}
    ]
    # The section is the promotion's own card on the page, which names the pair.
    assert page["promotions"][0]["text"].startswith("Two-leg boost: ")
    assert f"1. {PAIR}" in flat(page["promotions"][:1])


def test_before_prices_are_read_the_page_lists_no_pairs(client: TestClient) -> None:
    assert client.get("/api/promos").json()["same_game"] == []


def test_a_price_worth_taking_says_what_the_command_line_says_and_how_to_log_it(
    client: TestClient, odds_api: FakeOddsApi, command_line: Any
) -> None:
    read_prices(client)
    requests = len(odds_api.requests)

    response = check(client, pair=PAIR)

    assert response.status_code == 200
    found = response.json()
    # A check reads no prices, so it costs no credits.
    assert len(odds_api.requests) == requests
    printed = command_line(
        "promos", "--promotion", "Two-leg boost", "--same-game", "1", "--price", "+300"
    )
    assert found["worth_taking"] is True
    assert flat(found["lines"]) == printed[:-2]
    assert [found["log"]["text"], found["log"]["command"]] == printed[-2:]
    assert found["log"]["command"].startswith("uv run sportstools bets add --book fanduel")


def test_a_price_too_short_is_not_worth_taking_and_has_no_command(
    client: TestClient, command_line: Any
) -> None:
    read_prices(client)

    found = check(client, price="-110").json()

    assert found["worth_taking"] is False
    assert found["log"] is None
    printed = command_line(
        "promos", "--promotion", "two-leg boost", "--same-game", "1", "--price", "-110"
    )
    assert flat(found["lines"]) == printed
    assert any(line.startswith("Not worth taking") for line in printed)


def test_without_prices_read_the_check_says_to_read_them_first(
    client: TestClient, odds_api: FakeOddsApi
) -> None:
    response = check(client)

    assert response.status_code == 409
    assert response.json() == {"detail": PRICES_NOT_KEPT}
    assert odds_api.requests == []


def test_a_pair_that_has_changed_since_the_page_was_loaded_is_not_checked(
    client: TestClient, odds_api: FakeOddsApi, recorder: Recorder
) -> None:
    read_prices(client)
    # Ten minutes on, the under has shortened and the over is now the better pair.
    recorder.now += timedelta(minutes=11)
    odds_api.now += 11 * 60
    odds_api.routes[ODDS_PATH] = [game(under=1.7)]
    read_prices(client)

    response = check(client, pair=PAIR)

    assert response.status_code == 409
    assert response.json() == {"detail": PAIRS_CHANGED}


@pytest.mark.parametrize(
    ("params", "problem"),
    [
        ({"promotion": "No such boost"}, "No active promotion is named 'No such boost'"),
        ({"promotion": "Sunday bonus bet"}, "Sunday bonus bet is not a parlay boost"),
        ({"number": 2}, "Two-leg boost has only 1 same-game parlay to check at these prices"),
    ],
)
def test_a_parlay_that_cannot_be_checked_says_why(
    client: TestClient, params: dict[str, Any], problem: str
) -> None:
    read_prices(client)

    response = check(client, **params)

    assert response.status_code == 409
    assert response.json() == {"detail": problem}


@pytest.mark.parametrize("price", ["+50", "two fifty", "nan"])
def test_a_price_that_is_not_american_odds_is_refused(client: TestClient, price: str) -> None:
    read_prices(client)

    response = check(client, price=price)

    assert response.status_code == 422
    assert response.json() == {"detail": f"{price!r} is not American odds, such as +250 or -120."}


@pytest.mark.parametrize("params", [{"number": 0}, {"price": ""}, {"promotion": ""}])
def test_a_check_with_a_value_missing_is_refused(
    client: TestClient, params: dict[str, Any]
) -> None:
    assert check(client, **params).status_code == 422


def test_without_a_promotions_file_there_is_nothing_to_check(
    client: TestClient, settings: Settings
) -> None:
    settings.promos_file.unlink()

    response = check(client)

    assert response.status_code == 409
    assert "There is no promotions file" in response.json()["detail"]


def test_the_check_is_off_with_the_betting_pages(engine: Engine) -> None:
    response = make_client(engine, betting=False).get(
        CHECK, params={"promotion": "Two-leg boost", "number": 1, "price": "+300"}
    )

    assert response.status_code == 403
    assert response.json() == {"detail": BETTING_OFF}


PROP_BOOST = BOOST.replace(
    "max_stake = 25", 'max_stake = 25\nmarkets = ["totals", "player_pass_yds"]'
)


def passing_yards(over: float, under: float) -> dict[str, Any]:
    return market_json(
        "player_pass_yds",
        [
            {"name": "Over", "description": "Quinn Backer", "price": over, "point": 251.5},
            {"name": "Under", "description": "Quinn Backer", "price": under, "point": 251.5},
        ],
    )


def test_a_prop_pair_on_the_page_is_the_one_checked(
    client: TestClient, settings: Settings, odds_api: FakeOddsApi, recorder: Recorder
) -> None:
    settings.promos_file.write_text(PROP_BOOST, encoding="utf-8")
    odds_api.routes[EVENT_ODDS_PATH] = event_json(
        bookmakers=[
            book_json("fanduel", "FanDuel", [passing_yards(2.3, 1.6)]),
            book_json("draftkings", "DraftKings", [passing_yards(1.91, 1.91)]),
        ]
    )
    page = read_prices(client)
    (listed,) = page["same_game"]
    assert "Quinn Backer passing yards" in listed["pair"]

    response = check(client, pair=listed["pair"])

    # The check pairs the props as the page did, with each player's team from Sleeper.
    assert response.status_code == 200
    assert "/players/nfl" in recorder.sleeper.requests
