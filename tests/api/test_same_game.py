"""Checking a same-game parlay's price from the promotions page. Every game and price is
made up, and the answers are checked against the command line's own, line for line."""

import json
import shlex
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from sportstools import cli
from sportstools.api.engine import (
    IF_PLACED,
    NOT_WORTH_LOGGING,
    PAIRS_CHANGED,
    PRICES_NOT_KEPT,
    Engine,
)
from sportstools.api.login import NOT_LOGGED_IN
from sportstools.bets.closing import same_game
from sportstools.bets.log import read_log, write_log
from sportstools.cli import main
from sportstools.config import Settings
from sportstools.promos.plays import RECORDS_ONLY
from sportstools.sleeper.cache import MemoryCache
from tests.api.builders import (
    FROM_APP,
    Recorder,
    make_client,
    make_engine,
    make_settings,
    network_client,
)
from tests.markets import BOOKS, entry, write_markets
from tests.odds.fakes import (
    API_KEY,
    EVENT_ID,
    EVENT_ODDS_PATH,
    EVENTS_PATH,
    KICKOFF,
    LAST_UPDATE,
    ODDS_PATH,
    OTHER_EVENT_ID,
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


# Its game is on the list, and the stand-in has no prices for it by itself.
GONE = """
[[promotion]]
name = "Passing boost"
book = "draftkings"
kind = "boosted_price"
odds = 120
max_stake = 20
games = ["Chiefs"]
market = "player_pass_yds"
player = "backer"
pick = "over"
point = 251.5
kickoff_to = 2026-12-13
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

    (listed,) = page["same_game"]
    assert listed == {
        "section": 0,
        "promotion": "Two-leg boost",
        "number": 1,
        "pair": PAIR,
        "games": [EVENT_ID],
        "version": listed["version"],
        "logged": None,
    }
    # The section is the promotion's own card on the page, which names the pair.
    assert page["promotions"][0]["text"].startswith("Two-leg boost: ")
    assert f"1. {PAIR}" in flat(page["promotions"][:1])


def test_a_pair_and_its_check_say_when_the_prices_they_go_by_are_others(
    client: TestClient, odds_api: FakeOddsApi, recorder: Recorder
) -> None:
    def later(under: float, kickoff: str = KICKOFF) -> None:
        """The same game's prices read anew, more than ten minutes on, and just seen."""
        recorder.now += timedelta(minutes=11)
        odds_api.now += 11 * 60
        seen = recorder.now.strftime("%Y-%m-%dT%H:%M:%SZ")
        read = json.dumps(game(under=under) | {"commence_time": kickoff})
        odds_api.routes[ODDS_PATH] = [json.loads(read.replace(LAST_UPDATE, seen))]
        read_prices(client)

    def versions() -> tuple[str, str]:
        (listed,) = client.get("/api/promos").json()["same_game"]
        assert listed["pair"] == PAIR
        return listed["version"], check(client, pair=PAIR).json()["version"]

    read_prices(client)
    first, checked = versions()
    assert checked == first
    # It is not of the price typed, the bets logged or the time.
    assert check(client, price="+150").json()["version"] == first
    log(client)
    recorder.now += timedelta(minutes=5)
    assert versions() == (first, first)

    later(under=2.0)
    assert versions() == (first, first)

    later(under=1.97)
    second, checked = versions()
    assert second != first
    assert checked == second

    # The command that logs it gives the kickoff, so a game that moved counts too.
    later(under=1.97, kickoff="2026-12-12T21:30:00Z")
    third, checked = versions()
    assert third != second
    assert checked == third


def test_a_pair_and_its_check_say_when_their_promotion_s_terms_are_others(
    client: TestClient, settings: Settings
) -> None:
    """As when it is taken out and added again under its name, with the same prices."""

    def versions() -> tuple[str, str]:
        (listed,) = client.get("/api/promos").json()["same_game"]
        assert listed["pair"] == PAIR
        return listed["version"], check(client, pair=PAIR).json()["version"]

    read_prices(client)
    first, checked = versions()
    assert checked == first

    other = BOOST.replace("max_stake = 25", "max_stake = 5")
    settings.promos_file.write_text(other + BONUS_BET, encoding="utf-8")
    second, checked = versions()
    assert second != first
    assert checked == second

    # Another promotion's terms have no part in it.
    settings.promos_file.write_text(BOOST, encoding="utf-8")
    assert versions() == (first, first)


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
    # What the page's form starts from is the price checked and the check's stake.
    assert (found["log"]["odds"], found["log"]["stake"]) == ("+300", "6.67")
    assert found["log"]["says"] == [
        RECORDS_ONLY,
        (
            "It is logged with its 50% profit boost (at most $10.00 extra), so give the odds as "
            "they are before the boost."
        ),
    ]
    assert found["logged"] is None


def test_a_price_is_checked_though_another_promotion_s_game_is_gone(
    client: TestClient, settings: Settings, odds_api: FakeOddsApi, command_line: Any
) -> None:
    settings.promos_file.write_text(BOOST + GONE, encoding="utf-8")
    page = read_prices(client)
    assert any("no longer has" in line for line in flat(page["promotions"]))
    requests = len(odds_api.requests)

    found = check(client, pair=PAIR).json()

    # The command reuses what the page read as well, the answer that the game is gone included.
    printed = command_line(
        "promos", "--promotion", "Two-leg boost", "--same-game", "1", "--price", "+300"
    )
    assert flat(found["lines"]) == printed[:-2]
    assert len(odds_api.requests) == requests


def test_a_stake_over_the_bankroll_rules_is_marked_as_the_command_line_marks_it(
    client: TestClient, settings: Settings, command_line: Any
) -> None:
    settings.bankroll_file.write_text(
        "budget = 500\nmax_stake = 5\nloss_limit = 100\n", encoding="utf-8"
    )
    read_prices(client)

    found = check(client, pair=PAIR).json()

    printed = command_line(
        "promos", "--promotion", "Two-leg boost", "--same-game", "1", "--price", "+300"
    )
    lines = flat(found["lines"])
    assert lines == printed[:-2]
    assert "This stake is over your bankroll rules: the maximum stake allows $5.00." in lines
    # It is marked, not hidden or cut down: the form still offers the whole stake.
    assert found["worth_taking"] is True
    assert found["log"]["stake"] == "6.67"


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
        ({"promotion": "Sunday bonus bet"}, "Sunday bonus bet takes no parlays"),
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


def test_the_check_needs_a_login_on_a_network(engine: Engine) -> None:
    response = network_client(engine).get(
        CHECK, params={"promotion": "Two-leg boost", "number": 1, "price": "+300"}
    )

    assert response.status_code == 401
    assert response.json() == {"detail": NOT_LOGGED_IN}


LOG = "/api/promos/same-game/log"
SAME_GAME_CLOSE = (
    "It will not get a closing price. Two of its legs are on one game. A book prices a "
    "same-game parlay as a whole, so the closes of its legs do not make its closing price."
)


PLACED = {"promotion": "Two-leg boost", "number": 1, "pair": PAIR, "odds": 300, "stake": 6.67}


def log(client: TestClient, **values: Any) -> Any:
    return client.post(LOG, json=PLACED | values, headers=FROM_APP)


def test_logging_a_price_worth_taking_adds_the_bet_the_command_would_with_its_legs(
    client: TestClient, settings: Settings, odds_api: FakeOddsApi, command_line: Any
) -> None:
    read_prices(client)
    requests = len(odds_api.requests)
    command = check(client, pair=PAIR).json()["log"]["command"]

    response = log(client)

    assert response.status_code == 200
    lines = flat(response.json()["lines"])
    assert lines[0] == (
        f"Logged bet #1: {PAIR} (parlay) +300 with a 50% profit boost (at most $10.00 extra) "
        "at FanDuel, $6.67 to win $30.01"
    )
    assert lines[1:] == [
        "Dallas Cowboys at Kansas City Chiefs, Sun Dec 13, 1:00 PM EST",
        SAME_GAME_CLOSE,
    ]
    # Logging reads no prices either.
    assert len(odds_api.requests) == requests
    (logged,) = read_log(settings.bets_file)
    assert same_game(logged)
    assert [(leg.market, leg.selection, leg.point) for leg in logged.legs] == [
        ("spreads", "Kansas City Chiefs", -6.5),
        ("totals", "Under", 47.5),
    ]
    assert {leg.event_id for leg in logged.legs} == {event_json()["id"]}

    # The command the check prints logs the same bet, but for the legs it leaves to `bets leg`.
    settings.bets_file.unlink()
    command_line(*shlex.split(command)[3:])
    (typed,) = read_log(settings.bets_file)
    assert typed.legs == ()
    assert logged.model_dump(exclude={"legs"}) == typed.model_dump(exclude={"legs"})


LOGGED = "This bet is in your log, as bet #1."


def test_a_parlay_logged_is_known_when_the_page_is_loaded_or_the_price_checked_again(
    client: TestClient,
) -> None:
    read_prices(client)
    log(client, odds=310, stake=5)

    page = client.get("/api/promos").json()
    again = check(client, pair=PAIR).json()

    assert [listed["logged"] for listed in page["same_game"]] == [LOGGED]
    # The price can still be checked, but there is nothing left to log.
    assert again["worth_taking"] is True
    assert again["logged"] == LOGGED
    assert again["log"] is None


SGP_PLUS = """
[[promotion]]
name = "SGP+ boost"
book = "fanduel"
kind = "parlay_boost"
boost = 30
legs = 3
max_stake = 25
parlay_type = "same_game"
sgp_plus = true
expires = 2026-12-20
"""


def test_an_sgp_plus_is_listed_checked_and_logged_with_its_legs_by_game(
    client: TestClient, settings: Settings, odds_api: FakeOddsApi, command_line: Any
) -> None:
    settings.promos_file.write_text(SGP_PLUS, encoding="utf-8")
    text = json.dumps(game()).replace("Kansas City Chiefs", "Miami Dolphins")
    other = json.loads(text.replace("Dallas Cowboys", "Buffalo Bills")) | {"id": "another-game"}
    odds_api.routes[EVENTS_PATH] = [event_json(), event_json("another-game")]
    odds_api.routes[ODDS_PATH] = [game(), other]

    first = read_prices(client)["same_game"][0]
    asked = {"promotion": "SGP+ boost", "pair": first["pair"], "games": first["games"]}
    checked = check(client, price="+650", **asked).json()
    response = log(client, odds=650, stake=25, **asked)

    assert first["pair"].count(" + ") == 2
    assert checked["worth_taking"] is True
    assert checked["version"] == first["version"]
    assert response.status_code == 200
    (logged,) = read_log(settings.bets_file)
    assert logged.leg_count == 3
    ids = [leg.event_id for leg in logged.legs]
    # Two legs on one game and one on the other, so it gets no closing price.
    assert sorted(ids.count(each) for each in set(ids)) == [1, 2]
    # The page has both games, the one with the two legs first.
    assert first["games"] == [ids[0], ids[2]]
    assert same_game(logged)
    assert SAME_GAME_CLOSE in flat(response.json()["lines"])
    # It is known when the page is loaded again.
    assert client.get("/api/promos").json()["same_game"][0]["logged"] == LOGGED

    # And the command the check prints logs the same bet.
    settings.bets_file.unlink()
    command_line(*shlex.split(checked["log"]["command"])[3:])
    (typed,) = read_log(settings.bets_file)
    assert logged.model_dump(exclude={"legs"}) == typed.model_dump(exclude={"legs"})


def test_only_the_parlay_logged_is_said_to_be_in_the_log(
    client: TestClient, odds_api: FakeOddsApi
) -> None:
    text = json.dumps(game()).replace("Kansas City Chiefs", "Miami Dolphins")
    other = json.loads(text.replace("Dallas Cowboys", "Buffalo Bills")) | {"id": "another-game"}
    odds_api.routes[EVENTS_PATH] = [event_json(), event_json("another-game")]
    odds_api.routes[ODDS_PATH] = [game(), other]
    _, second = read_prices(client)["same_game"]

    placed = log(client, number=2, pair=second["pair"])

    assert placed.status_code == 200
    listed = client.get("/api/promos").json()["same_game"]
    assert [each["logged"] for each in listed] == [None, LOGGED]


@pytest.fixture
def rematch(odds_api: FakeOddsApi) -> Callable[..., None]:
    """Gives the stand-in two games between the same teams, four days apart, which list a
    parlay of one name each. The longer price for the under ranks its game's first."""

    def serve(first: float = 2.02, second: float = 2.0, seen: str = LAST_UPDATE) -> None:
        later = game(second) | {"id": OTHER_EVENT_ID, "commence_time": REMATCH}
        read = json.dumps([game(first), later]).replace(LAST_UPDATE, seen)
        odds_api.routes[ODDS_PATH] = json.loads(read)
        odds_api.routes[EVENTS_PATH] = [
            event_json(),
            event_json(OTHER_EVENT_ID, commence_time=REMATCH),
        ]

    serve()
    return serve


REMATCH = "2026-12-17T18:00:00Z"
FIRST = {"number": 1, "pair": PAIR, "games": [EVENT_ID]}
SECOND = {"number": 2, "pair": PAIR, "games": [OTHER_EVENT_ID]}


@pytest.mark.usefixtures("rematch")
def test_two_parlays_of_one_name_are_told_apart_by_their_games(
    client: TestClient, settings: Settings
) -> None:
    """As when two teams meet twice, and both games have the same side and total."""
    listed = read_prices(client)["same_game"]
    assert [{name: each[name] for name in FIRST} for each in listed] == [FIRST, SECOND]

    checks = [check(client, **asked).json() for asked in (FIRST, SECOND)]
    assert [each["version"] for each in checks] == [each["version"] for each in listed]

    placed = log(client, **SECOND)

    assert placed.status_code == 200
    (bet,) = read_log(settings.bets_file)
    assert {leg.event_id for leg in bet.legs} == {OTHER_EVENT_ID}
    after = client.get("/api/promos").json()["same_game"]
    assert [each["logged"] for each in after] == [None, LOGGED]


def test_a_parlay_of_the_same_name_on_another_game_is_neither_checked_nor_logged(
    client: TestClient,
    settings: Settings,
    odds_api: FakeOddsApi,
    recorder: Recorder,
    rematch: Callable[..., None],
) -> None:
    read_prices(client)
    # Ten minutes on, the prices rank the two the other way round.
    recorder.now += timedelta(minutes=11)
    odds_api.now += 11 * 60
    rematch(2.0, 2.02, recorder.now.strftime("%Y-%m-%dT%H:%M:%SZ"))
    (first, second) = read_prices(client)["same_game"]
    assert (first["games"], second["games"]) == ([OTHER_EVENT_ID], [EVENT_ID])
    assert first["pair"] == second["pair"] == PAIR

    checked = check(client, **FIRST)
    placed = log(client, **FIRST)

    assert (checked.status_code, placed.status_code) == (409, 409)
    assert checked.json() == {"detail": PAIRS_CHANGED}
    assert placed.json() == {"detail": f"{PAIRS_CHANGED} {IF_PLACED}"}
    assert not settings.bets_file.exists()
    # Under the number it has now, it is the one the page named.
    now = FIRST | {"number": 2}
    checked, placed = check(client, **now), log(client, **now)
    assert (checked.status_code, placed.status_code) == (200, 200)


@pytest.mark.usefixtures("rematch")
def test_once_the_first_game_has_started_its_parlay_is_not_logged_on_the_second(
    client: TestClient, settings: Settings, recorder: Recorder
) -> None:
    recorder.now = datetime.fromisoformat(KICKOFF) - timedelta(minutes=5)
    read_prices(client)
    recorder.now += timedelta(minutes=6)
    (left,) = client.get("/api/promos").json()["same_game"]
    assert left["games"] == [OTHER_EVENT_ID]

    started = log(client, **FIRST)

    assert started.status_code == 409
    assert started.json() == {"detail": f"{PAIRS_CHANGED} {IF_PLACED}"}
    assert not settings.bets_file.exists()
    # A page opened before the service gave the games sends none, and is answered as before.
    old = {name: value for name, value in FIRST.items() if name != "games"}
    checked, placed = check(client, **old), log(client, **old)
    assert (checked.status_code, placed.status_code) == (200, 200)
    (bet,) = read_log(settings.bets_file)
    assert {leg.event_id for leg in bet.legs} == {OTHER_EVENT_ID}


@pytest.mark.usefixtures("rematch")
def test_a_parlay_of_the_same_name_in_the_log_is_not_said_to_be_the_one_on_another_game(
    client: TestClient, recorder: Recorder
) -> None:
    recorder.now = datetime.fromisoformat(KICKOFF) - timedelta(minutes=5)
    read_prices(client)
    log(client, **FIRST)
    recorder.now += timedelta(minutes=6)

    # Neither is at its old number any more. Only the first is in the log.
    first, second = log(client, **FIRST), log(client, **SECOND)

    wanted = f"This bet is in your log already, as bet #1, so it was not logged again: {PAIR} "
    assert first.json()["detail"].startswith(wanted)
    assert second.json()["detail"].endswith(IF_PLACED)


@pytest.mark.usefixtures("rematch")
def test_two_sgp_plus_of_one_name_on_the_same_two_games_are_told_apart(
    client: TestClient, settings: Settings
) -> None:
    """Two legs on the first game and one on the second, and the other way round."""
    settings.promos_file.write_text(SGP_PLUS, encoding="utf-8")
    first, second = read_prices(client)["same_game"]
    assert first["pair"] == second["pair"]
    assert first["games"] == second["games"][::-1] == [EVENT_ID, OTHER_EVENT_ID]
    asked = {"promotion": "SGP+ boost", "pair": first["pair"], "stake": 25}

    swapped = log(client, **asked, number=1, games=second["games"], odds=650)
    placed = log(client, **asked, number=1, games=first["games"], odds=650)
    # Neither can be logged at this price, and only the first is in the log.
    again = log(client, **asked, number=1, games=first["games"], odds=100)
    other = log(client, **asked, number=2, games=second["games"], odds=100)

    assert swapped.json() == {"detail": f"{PAIRS_CHANGED} {IF_PLACED}"}
    assert placed.status_code == 200
    assert again.json()["detail"].startswith("This bet is in your log already, as bet #1, ")
    assert other.json() == {"detail": NOT_WORTH_LOGGING}
    assert [bet.id for bet in read_log(settings.bets_file)] == [1]


def test_an_sgp_plus_whose_other_leg_is_on_another_game_is_not_the_one_named(
    client: TestClient, settings: Settings, odds_api: FakeOddsApi
) -> None:
    settings.promos_file.write_text(SGP_PLUS, encoding="utf-8")
    text = json.dumps(game()).replace("Kansas City Chiefs", "Miami Dolphins")
    other = json.loads(text.replace("Dallas Cowboys", "Buffalo Bills")) | {"id": "another-game"}
    odds_api.routes[EVENTS_PATH] = [event_json(), event_json("another-game")]
    odds_api.routes[ODDS_PATH] = [game(), other]
    listed = read_prices(client)["same_game"][0]
    own, second = listed["games"]
    asked = {"promotion": "SGP+ boost", "pair": listed["pair"], "price": "+650"}

    same = check(client, **asked, games=[own, second])
    others = [check(client, **asked, games=games) for games in ([own, "a-third-game"], [own])]

    assert same.status_code == 200
    assert [each.status_code for each in others] == [409, 409]
    assert [each.json() for each in others] == [{"detail": PAIRS_CHANGED}] * 2


def test_a_parlay_in_the_log_is_not_logged_again(client: TestClient, settings: Settings) -> None:
    read_prices(client)
    log(client)

    # A page loaded before it was logged still has the form, and may have other odds typed.
    second = log(client, odds=320, stake=10)

    assert second.status_code == 409
    assert second.json()["detail"] == (
        f"This bet is in your log already, as bet #1, so it was not logged again: {PAIR} "
        "(parlay) +300 with a 50% profit boost (at most $10.00 extra) at FanDuel, $6.67 to win "
        "$30.01. If you placed it twice, log the second with Add a bet, on the Bets page."
    )
    assert [bet.id for bet in read_log(settings.bets_file)] == [1]


def test_a_parlay_in_the_log_that_cannot_be_checked_now_is_not_said_to_need_logging(
    client: TestClient, settings: Settings, recorder: Recorder
) -> None:
    kickoff = datetime.fromisoformat(event_json()["commence_time"])
    recorder.now = kickoff - timedelta(minutes=5)
    read_prices(client)
    log(client)
    wanted = f"This bet is in your log already, as bet #1, so it was not logged again: {PAIR} "

    # A page left open from before it was logged, with a price typed that is not worth taking.
    short = log(client, odds=-110)
    # The same page once the game has started, when the parlay is not listed.
    recorder.now = kickoff + timedelta(minutes=1)
    started = log(client)
    another = log(client, pair="Dallas Cowboys +6.5 + Over 47.5")

    assert (short.status_code, started.status_code) == (409, 409)
    assert short.json()["detail"].startswith(wanted)
    assert started.json()["detail"].startswith(wanted)
    assert another.json()["detail"].endswith(IF_PLACED)
    # Once it is settled, the same words can be another game's.
    (bet,) = read_log(settings.bets_file)
    write_log(settings.bets_file, [bet.model_copy(update={"result": "lost"})])
    settled = log(client)
    assert settled.json()["detail"].endswith(IF_PLACED)


MAY_BE_IN_IT = (
    "Your bet log could not be read, so this parlay may be in it already. The reason: the bet "
    "log has problems: it has no placed column, and 11 more problems."
)


@pytest.mark.parametrize("price", ["+300", "-110"])
def test_a_check_made_without_the_log_says_that_the_parlay_may_be_in_it(
    client: TestClient, settings: Settings, price: str
) -> None:
    read_prices(client)
    before = check(client, price=price, pair=PAIR).json()
    log(client)
    settings.bets_file.write_text("not,a,bet,log\n1,2,3,4\n", encoding="utf-8")

    page = client.get("/api/promos").json()
    found = check(client, price=price, pair=PAIR).json()

    assert flat(found["lines"]) == [*flat(before["lines"]), MAY_BE_IN_IT]
    # It stands apart from the promotion's own card.
    assert found["lines"][-1] == {"text": MAY_BE_IN_IT, "items": []}
    assert found["logged"] is None
    assert [listed["logged"] for listed in page["same_game"]] == [None]
    assert page["log_unread"].startswith("Your bet log could not be read, so no bet on this page")


def test_a_page_with_no_bet_but_a_parlay_says_that_the_log_could_not_be_read(
    client: TestClient, settings: Settings
) -> None:
    settings.promos_file.write_text(BOOST, encoding="utf-8")
    read = read_prices(client)
    settings.bets_file.write_text("not,a,bet,log\n1,2,3,4\n", encoding="utf-8")

    page = client.get("/api/promos").json()

    assert read["log_unread"] is None
    assert (page["plays"], [listed["pair"] for listed in page["same_game"]]) == ([], [PAIR])
    assert page["log_unread"].startswith("Your bet log could not be read, so no bet on this page")


def test_a_parlay_not_logged_from_the_page_says_that_it_may_be_in_a_log_not_read(
    client: TestClient, settings: Settings, recorder: Recorder
) -> None:
    read_prices(client)
    log(client)
    settings.bets_file.write_text("not,a,bet,log\n1,2,3,4\n", encoding="utf-8")

    short = log(client, odds=-110)
    recorder.now = datetime.fromisoformat(event_json()["commence_time"]) + timedelta(minutes=1)
    started = log(client)

    assert (short.status_code, started.status_code) == (409, 409)
    assert short.json()["detail"] == f"{NOT_WORTH_LOGGING} {MAY_BE_IN_IT}"
    assert started.json()["detail"].endswith(f"{IF_PLACED} {MAY_BE_IN_IT}")


def test_a_parlay_logged_with_the_printed_command_is_known_too(
    client: TestClient, settings: Settings, command_line: Any
) -> None:
    read_prices(client)
    command = check(client).json()["log"]["command"]

    command_line(*shlex.split(command)[3:])

    # The command leaves its legs to `bets leg`, so it is known by its words.
    (typed,) = read_log(settings.bets_file)
    assert typed.legs == ()
    assert client.get("/api/promos").json()["same_game"][0]["logged"] == LOGGED
    second = log(client)
    assert second.status_code == 409
    assert len(read_log(settings.bets_file)) == 1


def test_the_same_parlay_for_another_promotion_is_another_bet(
    client: TestClient, settings: Settings
) -> None:
    other = BOOST.replace("Two-leg boost", "Smaller boost").replace("boost = 50", "boost = 40")
    settings.promos_file.write_text(BOOST + other, encoding="utf-8")
    page = read_prices(client)
    assert [listed["pair"] for listed in page["same_game"]] == [PAIR, PAIR]
    log(client)

    listed = client.get("/api/promos").json()["same_game"]
    second = log(client, promotion="Smaller boost")

    assert [each["logged"] for each in listed] == [LOGGED, None]
    assert second.status_code == 200
    assert [(bet.boost, bet.notes) for bet in read_log(settings.bets_file)] == [
        (50, "same-game parlay for Two-leg boost"),
        (40, "same-game parlay for Smaller boost"),
    ]


def test_a_parlay_removed_from_the_log_can_be_logged_again(
    client: TestClient, settings: Settings
) -> None:
    read_prices(client)
    log(client)
    settings.bets_file.unlink()

    assert client.get("/api/promos").json()["same_game"][0]["logged"] is None
    again = log(client)
    assert again.status_code == 200


def test_the_odds_and_the_stake_logged_are_those_the_owner_placed(
    client: TestClient, settings: Settings
) -> None:
    read_prices(client)

    response = log(client, odds=285, stake=12.5)

    lines = flat(response.json()["lines"])
    # $12.50 at +285 wins $35.62, and the boost adds its most, $10.
    assert lines[0].endswith("at FanDuel, $12.50 to win $45.62")
    assert lines[-1] == SAME_GAME_CLOSE
    (logged,) = read_log(settings.bets_file)
    assert (logged.odds, logged.stake) == (285, 12.5)


def test_a_stake_over_the_promotion_s_is_logged_with_what_to_check(
    client: TestClient, settings: Settings
) -> None:
    read_prices(client)

    lines = flat(log(client, stake=30).json()["lines"])

    assert lines[-1] == (
        "Its stake is over the $25.00 the promotion takes. Check that the app has applied the "
        "boost. If it has not, correct the bet with Correct bet, on the Bets page."
    )
    assert len(read_log(settings.bets_file)) == 1


def test_once_its_game_has_started_a_parlay_not_logged_says_where_to_log_it(
    client: TestClient, settings: Settings, recorder: Recorder
) -> None:
    kickoff = datetime.fromisoformat(event_json()["commence_time"])
    recorder.now = kickoff - timedelta(minutes=5)
    read_prices(client)
    recorder.now = kickoff + timedelta(minutes=1)

    response = log(client)

    assert response.status_code == 409
    assert response.json()["detail"] == (
        f"Two-leg boost has no same-game parlays to check at these prices. {IF_PLACED}"
    )
    assert not settings.bets_file.exists()


def test_odds_that_are_not_american_are_not_logged(client: TestClient, settings: Settings) -> None:
    read_prices(client)

    response = log(client, odds=50)

    assert response.status_code == 422
    assert response.json() == {"detail": "'+50' is not American odds, such as +250 or -120."}
    assert not settings.bets_file.exists()


def test_odds_past_the_limit_are_not_logged(client: TestClient, settings: Settings) -> None:
    read_prices(client)

    response = log(client, odds=300_000)

    assert response.status_code == 409
    assert response.json() == {
        "detail": "The bet cannot be saved:\n  Odds of +300,000 are past the limit of -100,000 "
        "or +100,000, so they are taken to be a typo."
    }
    assert not settings.bets_file.exists()


@pytest.mark.parametrize(
    ("values", "says"),
    [
        ({"stake": None}, "The bet needs its stake."),
        ({"odds": None}, "The bet needs its odds."),
    ],
)
def test_an_empty_box_is_refused_in_the_words_of_the_other_forms(
    client: TestClient, settings: Settings, values: dict[str, Any], says: str
) -> None:
    read_prices(client)

    response = log(client, **values)

    assert response.status_code == 422
    assert says in response.json()["detail"]
    assert not settings.bets_file.exists()


def test_a_price_not_worth_taking_is_not_logged(client: TestClient, settings: Settings) -> None:
    read_prices(client)

    response = log(client, odds=-110)

    assert response.status_code == 409
    assert response.json() == {"detail": NOT_WORTH_LOGGING}
    assert not settings.bets_file.exists()


def test_a_pair_that_has_changed_is_not_logged(
    client: TestClient, settings: Settings, odds_api: FakeOddsApi, recorder: Recorder
) -> None:
    read_prices(client)
    recorder.now += timedelta(minutes=11)
    odds_api.now += 11 * 60
    odds_api.routes[ODDS_PATH] = [game(under=1.7)]
    read_prices(client)

    response = log(client)

    assert response.status_code == 409
    # The owner may have placed it before the list changed.
    assert response.json() == {"detail": f"{PAIRS_CHANGED} {IF_PLACED}"}
    assert not settings.bets_file.exists()


@pytest.mark.parametrize("values", [{"pair": ""}, {"number": 0}, {"price": "+300"}])
def test_a_log_with_a_value_missing_or_extra_is_refused(
    client: TestClient, settings: Settings, values: dict[str, Any]
) -> None:
    read_prices(client)

    assert log(client, **values).status_code == 422
    assert not settings.bets_file.exists()


def test_a_stake_of_nothing_is_not_logged(client: TestClient, settings: Settings) -> None:
    read_prices(client)

    response = log(client, stake=0)

    assert response.status_code == 409
    assert "stake" in response.json()["detail"]
    assert not settings.bets_file.exists()


def test_a_log_without_its_pair_is_refused(client: TestClient) -> None:
    read_prices(client)
    body = {name: value for name, value in PLACED.items() if name != "pair"}

    assert client.post(LOG, json=body, headers=FROM_APP).status_code == 422


def test_only_the_web_app_can_log_a_bet(client: TestClient, settings: Settings) -> None:
    read_prices(client)

    assert client.post(LOG, json=PLACED).status_code == 403
    assert not settings.bets_file.exists()


def test_logging_needs_a_login_on_a_network(engine: Engine, settings: Settings) -> None:
    response = network_client(engine).post(LOG, json=PLACED, headers=FROM_APP)

    assert response.status_code == 401
    assert response.json() == {"detail": NOT_LOGGED_IN}
    assert not settings.bets_file.exists()


THREE_LEG_BOOST = """
[[promotion]]
name = "Three-leg boost"
book = "fanduel"
kind = "parlay_boost"
boost = 50
legs = 3
max_stake = 25
expires = 2026-12-20
"""
THREE_LEGS = "Kansas City Chiefs moneyline + Dallas Cowboys +6.5 + Under 47.5"


def test_a_three_leg_parlay_is_logged_with_its_three_legs(
    client: TestClient, settings: Settings, odds_api: FakeOddsApi, command_line: Any
) -> None:
    settings.promos_file.write_text(THREE_LEG_BOOST, encoding="utf-8")
    moneylines = market_json(
        "h2h",
        [{"name": "Kansas City Chiefs", "price": 1.4}, {"name": "Dallas Cowboys", "price": 3.1}],
    )
    game_json = event_json(
        bookmakers=[
            book_json("fanduel", "FanDuel", [moneylines, spreads(1.95, 1.87), totals(1.91, 2.0)]),
            book_json("draftkings", "DraftKings", [spreads(1.91, 1.91), totals(1.91, 1.91)]),
        ]
    )
    odds_api.routes = {EVENTS_PATH: [event_json()], ODDS_PATH: [game_json]}
    read_prices(client)
    asked = {"promotion": "Three-leg boost", "pair": THREE_LEGS}
    offered = check(client, price="+2000", **asked).json()["log"]

    response = log(client, odds=2000, stake=float(offered["stake"]), **asked)

    assert response.status_code == 200
    assert flat(response.json()["lines"])[-1] == SAME_GAME_CLOSE
    (logged,) = read_log(settings.bets_file)
    assert logged.leg_count == 3
    assert logged.boost == 50
    assert [(leg.market, leg.selection, leg.point) for leg in logged.legs] == [
        ("h2h", "Kansas City Chiefs", None),
        ("spreads", "Dallas Cowboys", 6.5),
        ("totals", "Under", 47.5),
    ]
    # The command the check prints logs the same bet, but for its legs.
    command = offered["command"]
    settings.bets_file.unlink()
    command_line(*shlex.split(command)[3:])
    (typed,) = read_log(settings.bets_file)
    assert logged.model_dump(exclude={"legs"}) == typed.model_dump(exclude={"legs"})


NARROW_BOOST = BOOST.replace("Two-leg boost", "Narrow boost").replace(
    "max_stake = 25", 'max_stake = 25\nmarkets = ["spreads", "totals"]'
)


def test_a_promotion_naming_fewer_markets_than_the_page_read_is_checked_on_its_prices(
    client: TestClient, settings: Settings, odds_api: FakeOddsApi
) -> None:
    # The page reads each sport's markets for every promotion at once. A check made of this
    # promotion's markets alone would look for prices that were never read.
    settings.promos_file.write_text(NARROW_BOOST + BONUS_BET, encoding="utf-8")
    page = read_prices(client)
    (listed,) = page["same_game"]
    assert (listed["promotion"], listed["number"], listed["pair"]) == ("Narrow boost", 1, PAIR)
    requests = len(odds_api.requests)

    response = check(client, promotion="Narrow boost", pair=PAIR)

    assert response.status_code == 200
    assert response.json()["worth_taking"] is True
    assert response.json()["version"] == listed["version"]
    assert len(odds_api.requests) == requests
    placed = log(client, promotion="Narrow boost")
    assert placed.status_code == 200
    (logged,) = read_log(settings.bets_file)
    assert logged.selection == PAIR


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
    assert response.json()["version"] == listed["version"]
    assert "/players/nfl" in recorder.sleeper.requests


def test_a_prop_pair_is_logged_with_the_player_on_its_leg(
    client: TestClient, settings: Settings, odds_api: FakeOddsApi
) -> None:
    settings.promos_file.write_text(PROP_BOOST, encoding="utf-8")
    odds_api.routes[EVENT_ODDS_PATH] = event_json(
        bookmakers=[
            book_json("fanduel", "FanDuel", [passing_yards(2.3, 1.6)]),
            book_json("draftkings", "DraftKings", [passing_yards(1.91, 1.91)]),
        ]
    )
    (listed,) = read_prices(client)["same_game"]
    price = check(client, pair=listed["pair"]).json()
    assert price["worth_taking"] is True

    response = log(client, pair=listed["pair"])

    assert response.status_code == 200
    (logged,) = read_log(settings.bets_file)
    assert logged.selection == listed["pair"]
    assert same_game(logged)
    props = [leg for leg in logged.legs if leg.player is not None]
    assert [(leg.market, leg.player, leg.point) for leg in props] == [
        ("player_pass_yds", "Quinn Backer", 251.5)
    ]


def test_a_prop_pair_on_a_son_is_not_the_one_in_the_log_on_his_father(
    client: TestClient, settings: Settings, odds_api: FakeOddsApi, recorder: Recorder
) -> None:
    settings.promos_file.write_text(PROP_BOOST, encoding="utf-8")
    players = recorder.sleeper.routes["/players/nfl"]
    players["301"] = players["101"] | {"player_id": "301", "full_name": "Quinn Backer Jr."}

    def prices(son: tuple[float, float], father: tuple[float, float]) -> dict[str, Any]:
        both = [
            side | {"description": name}
            for name, paid in (("Quinn Backer Jr.", son), ("Quinn Backer", father))
            for side in passing_yards(*paid)["outcomes"]
        ]
        return market_json("player_pass_yds", both)

    odds_api.routes[EVENT_ODDS_PATH] = event_json(
        bookmakers=[
            book_json("fanduel", "FanDuel", [prices((2.3, 1.6), (1.8, 1.8))]),
            book_json("draftkings", "DraftKings", [prices((1.91, 1.91), (1.91, 1.91))]),
        ]
    )
    (listed,) = read_prices(client)["same_game"]
    assert "Quinn Backer Jr. passing yards" in listed["pair"]
    assert log(client, pair=listed["pair"]).status_code == 200
    # The bet in the log is put on his father.
    (logged,) = read_log(settings.bets_file)
    legs = tuple(
        leg.model_copy(update={"player": leg.player and "Quinn Backer"}) for leg in logged.legs
    )
    pair = logged.selection.replace(" Jr.", "")
    write_log(settings.bets_file, [logged.model_copy(update={"legs": legs, "selection": pair})])

    (shown,) = client.get("/api/promos").json()["same_game"]
    checked = check(client, pair=listed["pair"]).json()
    son = log(client, pair=listed["pair"])
    again = log(client, pair=listed["pair"])

    assert (shown["logged"], checked["logged"], checked["log"] is None) == (None, None, False)
    assert son.status_code == 200, son.text
    assert again.status_code == 409
    assert "in your log already, as bet #2" in again.json()["detail"]


COLLEGE = "basketball_ncaab"
COLLEGE_BOOST = f"""
[[promotion]]
name = "College boost"
book = "fanduel"
kind = "parlay_boost"
boost = 50
legs = 2
max_stake = 25
max_extra = 10
sport = "{COLLEGE}"
expires = 2026-12-20
"""


def test_a_college_parlay_logged_from_the_page_is_logged_under_its_sport(
    client: TestClient, settings: Settings, odds_api: FakeOddsApi, command_line: Any
) -> None:
    settings.promos_file.write_text(COLLEGE_BOOST, encoding="utf-8")
    write_markets(settings.markets_file, entry(BOOKS, COLLEGE, ("h2h", "spreads", "totals")))
    teams = {"sport_key": COLLEGE, "sport_title": "NCAAB"}
    played = game() | teams
    odds_api.routes = {
        f"/sports/{COLLEGE}/events": [event_json(**teams)],
        f"/sports/{COLLEGE}/odds": [played],
    }
    page = read_prices(client)
    (listed,) = page["same_game"]
    assert (listed["promotion"], listed["number"], listed["pair"]) == ("College boost", 1, PAIR)

    checked = check(client, promotion="College boost", pair=PAIR).json()
    response = log(client, promotion="College boost")

    assert response.status_code == 200
    (logged,) = read_log(settings.bets_file)
    assert logged.sport == COLLEGE
    assert same_game(logged)
    # The command the check prints logs the same bet, under the same sport, and the check
    # says where the chance was measured.
    assert any(
        line.endswith("Data provided by CollegeBasketballData.com.")
        for line in flat(checked["lines"])
    )
    command = checked["log"]["command"]
    assert f"--sport {COLLEGE}" in command
    settings.bets_file.unlink()
    command_line(*shlex.split(command)[3:])
    (typed,) = read_log(settings.bets_file)
    assert logged.model_dump(exclude={"legs"}) == typed.model_dump(exclude={"legs"})
