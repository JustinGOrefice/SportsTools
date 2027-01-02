"""Checking a price typed in on the Check a price page, and logging the bet.

Every game, player and price is made up, and no bet here was ever placed. Nothing here reads a
real file or calls The Odds API: the log is in the test's own folder, and the prices come from
a stand-in that counts each request it gets.
"""

import re
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from sportstools import cli
from sportstools.api import price_check
from sportstools.api.app import NOT_FROM_APP
from sportstools.api.engine import CHECKED_GAME_GONE, Engine
from sportstools.api.price_check import COST, FORM, NO_STAKE, STEPS, WHAT
from sportstools.api.reports import NO_KEY
from sportstools.bets.history import history_path
from sportstools.bets.log import read_log, write_log
from sportstools.bets.models import Bet
from sportstools.cli import main
from sportstools.config import Settings
from sportstools.odds.maths import decimal_from_american
from sportstools.odds.the_odds_api import API_KEY_SETTING
from sportstools.promos.plays import RECORDS_ONLY
from sportstools.sleeper.cache import MemoryCache
from sportstools.smart_bets.pushes import PastGame, PushChances
from sportstools.smart_bets.report import BY_HAND_NOTE, HELPLINE
from tests.api.builders import (
    FROM_APP,
    Recorder,
    make_client,
    make_engine,
    make_settings,
    network_client,
)
from tests.bets.builders import KICKOFF, parlay
from tests.bets.builders import bet as logged_bet
from tests.markets import entry, write_markets
from tests.odds.fakes import (
    API_KEY,
    EVENT_ID,
    EVENT_ODDS_PATH,
    EVENTS_PATH,
    ODDS_PATH,
    FakeOddsApi,
    book_json,
    event_json,
    market_json,
    standard_odds_api,
)

PAGE = "/api/check-price"
LOG = "/api/check-price/log"
EASTERN = ZoneInfo("America/New_York")
# Three days before the made-up game.
NOW = datetime(2026, 12, 10, 21, 0, tzinfo=UTC)
OTHERS = ("betonlineag", "betrivers", "lowvig", "pinnacle")
NFL = "americanfootball_nfl"
CHIEFS = "Kansas City Chiefs"
RULES = "budget = 200\nmax_stake = 5\nloss_limit = 50\n"
# A tenth of these made-up games ended with the favourite winning by 3.
PUSHES = PushChances(
    PastGame(2024, 3.0, 3 if number % 10 == 0 else 7, 44.0, 41) for number in range(500)
)

SPREAD: dict[str, Any] = {
    "book": "fanatics",
    "sport": NFL,
    "market": "spreads",
    "game": "chiefs",
    "point": "-3",
    "odds": "+104",
}
YARDS: dict[str, Any] = {
    "book": "fanatics",
    "sport": NFL,
    "market": "player_pass_yds",
    "game": "chiefs",
    "pick": "Over",
    "player": "backer",
    "point": "250.5",
    "odds": "+104",
}


def spread(point: float, home: float = -110) -> dict[str, Any]:
    return market_json(
        "spreads",
        [
            {"name": CHIEFS, "price": decimal_from_american(home), "point": point},
            {"name": "Dallas Cowboys", "price": decimal_from_american(-110), "point": -point},
        ],
    )


def yards(line: float, *players: str) -> dict[str, Any]:
    price = decimal_from_american(-110)
    return market_json(
        "player_pass_yds",
        [
            {"name": side, "description": player, "price": price, "point": line}
            for player in players or ("Quinn Backer",)
            for side in ("Over", "Under")
        ],
    )


def books_with(*markets: dict[str, Any], keys: tuple[str, ...] = OTHERS) -> list[dict[str, Any]]:
    return [book_json(key, key.title(), list(markets)) for key in keys]


@pytest.fixture
def odds_api() -> FakeOddsApi:
    """Four books with the favourite giving 3, and with a passer's yards at 250.5."""
    fake = standard_odds_api()
    fake.only_asked = True
    fake.now = NOW.timestamp()
    books = books_with(spread(-3.0), yards(250.5))
    fake.routes[ODDS_PATH] = [event_json(bookmakers=books)]
    fake.routes[EVENT_ODDS_PATH] = event_json(bookmakers=books)
    return fake


@pytest.fixture
def prices(odds_api: FakeOddsApi) -> MemoryCache:
    return MemoryCache(clock=odds_api.clock)


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    found = make_settings(tmp_path, odds_api_key=API_KEY)
    write_markets(found.markets_file)
    found.bankroll_file.write_text(RULES, encoding="utf-8")
    return found


@pytest.fixture
def engine(
    recorder: Recorder, settings: Settings, odds_api: FakeOddsApi, prices: MemoryCache
) -> Engine:
    recorder.now = NOW
    return make_engine(
        recorder,
        settings,
        prices=prices,
        odds=lambda cache: odds_api.client(cache=cache),
        pushes=lambda _today: PUSHES,
    )


@pytest.fixture
def client(engine: Engine) -> TestClient:
    return make_client(engine)


def advance(recorder: Recorder, odds_api: FakeOddsApi, by: timedelta) -> None:
    recorder.now += by
    odds_api.now += by.total_seconds()


def paths_asked(odds_api: FakeOddsApi) -> list[str]:
    return [request.partition("?")[0] for request in odds_api.requests]


def check(client: TestClient, **changes: Any) -> dict[str, Any]:
    """What the page is told of the spread, with `changes` to what was typed."""
    response = client.post(PAGE, json=SPREAD | changes, headers=FROM_APP)
    assert response.status_code == 200, response.text
    found: dict[str, Any] = response.json()
    return found


def lines(checked: dict[str, Any]) -> list[str]:
    return [item["text"] for item in checked["answer"]["items"]]


# The form


def test_the_form_opens_without_reading_anything(client: TestClient, odds_api: FakeOddsApi) -> None:
    page = client.get(PAGE)

    assert page.status_code == 200
    found = page.json()
    assert found["heading"] == "Check a price"
    assert found["lines"] == [WHAT, COST]
    assert found["can_check"] is True
    assert found["notes"] == [BY_HAND_NOTE, HELPLINE]
    assert odds_api.requests == []


def test_the_form_has_each_sports_markets_and_what_a_check_in_each_can_cost(
    client: TestClient, settings: Settings
) -> None:
    """The props are those on the Pennsylvania markets list, whichever book has them there."""
    props = ("player_pass_yds", "player_anytime_td")
    write_markets(
        settings.markets_file,
        "\n".join([entry(("fanduel",), NFL, ("h2h",)), entry(("betmgm",), NFL, props)]),
    )

    sports = {sport["name"]: sport for sport in client.get(PAGE).json()["sports"]}

    assert list(sports) == [
        "NFL",
        "College football",
        "NBA",
        "College basketball",
        "NHL",
        "MLB",
    ]
    nfl = {market["name"]: market for market in sports["NFL"]["markets"]}
    assert list(nfl) == [
        "Moneyline",
        "Spread",
        "Total",
        "Passing yards",
        "Anytime touchdown",
        "Another player prop",
    ]
    assert nfl["Moneyline"] == {
        "key": "h2h",
        "name": "Moneyline",
        "picks": [],
        "line": False,
        "player": False,
        "credits": 1,
    }
    assert nfl["Spread"] == {
        "key": "spreads",
        "name": "Spread",
        "picks": [],
        "line": True,
        "player": False,
        "credits": 2,
    }
    assert nfl["Total"]["picks"] == ["Over", "Under"]
    assert nfl["Passing yards"] == {
        "key": "player_pass_yds",
        "name": "Passing yards",
        "picks": ["Over", "Under"],
        "line": True,
        "player": True,
        "credits": 2,
    }
    # A yes or no has no line, so its other numbers are never read.
    assert nfl["Anytime touchdown"] == {
        "key": "player_anytime_td",
        "name": "Anytime touchdown",
        "picks": ["Yes", "No"],
        "line": False,
        "player": True,
        "credits": 1,
    }
    other = [sport["markets"][-1] for sport in sports.values()]
    assert {market["name"] for market in other} == {"Another player prop"}
    assert {market["key"] for market in other} == {""}
    assert other[0]["picks"] == ["Over", "Under", "Yes", "No"]
    # A sport with no prop on the list still has the main markets, and any prop by its name.
    assert [market["name"] for market in sports["MLB"]["markets"]] == [
        "Moneyline",
        "Spread",
        "Total",
        "Another player prop",
    ]


def test_without_a_key_the_form_says_that_no_price_can_be_checked(
    recorder: Recorder, tmp_path: Path, odds_api: FakeOddsApi, prices: MemoryCache
) -> None:
    settings = make_settings(tmp_path, odds_api_key=None)
    write_markets(settings.markets_file)
    client = make_client(make_engine(recorder, settings, prices=prices))

    page = client.get(PAGE).json()

    assert page["can_check"] is False
    assert page["lines"] == [WHAT, COST, NO_KEY]
    refused = client.post(PAGE, json=SPREAD, headers=FROM_APP)
    assert refused.status_code == 503
    assert API_KEY_SETTING in refused.json()["detail"]
    assert odds_api.requests == []


def test_the_form_says_what_credits_are_left_once_a_read_has_said(client: TestClient) -> None:
    check(client)

    said = client.get(PAGE).json()["lines"]

    assert len(said) == 3
    assert "credits" in said[2]


def test_the_labels_a_refusal_names_are_the_forms_own() -> None:
    page = Path(__file__).parents[2] / "web" / "src" / "CheckPricePage.tsx"
    text = page.read_text(encoding="utf-8")

    labels = set(re.findall(r'label="([^"]+)"', text))

    for label in (FORM.team, FORM.market, FORM.pick, FORM.player, FORM.line, FORM.price, FORM.day):
        assert label in labels
    assert "Sport" in labels
    assert FORM.check == "Check the name and Sport."


# The check


def test_a_price_is_checked_only_when_the_web_app_asks(
    client: TestClient, odds_api: FakeOddsApi, settings: Settings
) -> None:
    """A form on another website can post here, but it cannot add the header."""
    for path, body in ((PAGE, SPREAD), (LOG, {})):
        response = client.post(path, json=body)
        assert response.status_code == 403
        assert response.json() == {"detail": NOT_FROM_APP}
    assert odds_api.requests == []
    assert not settings.bets_file.exists()


def test_the_page_says_what_the_command_line_says(
    client: TestClient,
    settings: Settings,
    odds_api: FakeOddsApi,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    checked = check(client)

    monkeypatch.setattr(cli, "current_time", lambda: NOW.astimezone(EASTERN))
    options = ["--book", "fanatics", "--game", "chiefs", "--market", "spreads"]
    argv = ["bets", "check", *options, "--point", "-3", "--odds", "+104"]
    # It reads the prices again from a cache of its own, as the page did.
    odds = odds_api.client(cache=MemoryCache(clock=odds_api.clock))
    assert main(argv, settings=settings, odds=odds, pushes=PUSHES) == 0
    printed = capsys.readouterr().out.splitlines()

    assert checked["answer"]["text"] == printed[0]
    assert checked["answer"]["text"] == "Worth a stake: Kansas City Chiefs -3 +104 at Fanatics"
    told = lines(checked)
    assert [f"  {line}" for line in told] == printed[1 : 1 + len(told)]
    assert "Stake: $0.96, which is 25% of the Kelly amount." in told
    # The notes are the command's too, but for the one that names the Bankroll tab, and the
    # credits left, which the command's own read took one more of.
    rules = "`sportstools bets bankroll` shows the rules."
    said = [
        note.replace(STEPS.rules, rules).replace("499 credits left", "498 credits left")
        for note in checked["notes"]
    ]
    assert said == printed[-len(said) :]
    assert any(note.endswith(STEPS.rules) for note in checked["notes"])
    assert HELPLINE in checked["notes"]


def test_one_press_reads_one_market_and_a_second_within_ten_minutes_reads_nothing(
    client: TestClient, odds_api: FakeOddsApi
) -> None:
    first = check(client)
    assert paths_asked(odds_api) == [EVENTS_PATH, ODDS_PATH]
    assert "This read used 1 credit of The Odds API." in first["notes"]

    second = check(client)

    assert ODDS_PATH not in paths_asked(odds_api)[2:]
    assert lines(second) == lines(first)


def test_a_line_the_books_are_split_on_costs_two_credits_at_most(
    client: TestClient, odds_api: FakeOddsApi
) -> None:
    books = [*books_with(spread(-3.0)), *books_with(spread(-3.5), keys=("bovada",))]
    odds_api.routes[ODDS_PATH] = [event_json(bookmakers=books)]
    odds_api.routes[EVENT_ODDS_PATH] = event_json(bookmakers=[])

    checked = check(client)

    assert paths_asked(odds_api) == [EVENTS_PATH, ODDS_PATH, EVENT_ODDS_PATH]
    assert checked["answer"]["text"].startswith("Worth a stake: ")


@pytest.mark.parametrize(
    ("changes", "detail"),
    [
        ({"odds": "104"}, "Price needs its sign, as the app shows it: +104 or -104"),
        ({"odds": ""}, "Price is American odds, such as -110 or +150, not nothing"),
        ({"point": "3"}, "A spread's line needs its sign, as the app shows it: +3 or -3"),
        ({"point": None}, "A spread needs its line: add Line, such as -6.5"),
        ({"game": ""}, "Name the game by one of its teams, with Team"),
        (
            {"game": "jets"},
            "No listed game has a team called jets. Check the name and Sport.",
        ),
        (
            {"kickoff": "2026-12-25"},
            "No listed game with a team called chiefs kicks off on 2026-12-25. Check Day of the "
            "game, or leave it out for the next game.",
        ),
        (
            {"market": "totals", "point": "44.5"},
            "A total is over or under: name its side with Pick",
        ),
        (
            {"market": "player_pass_yds", "pick": "Over", "point": "250.5"},
            "A player prop needs its player: name them with Player",
        ),
    ],
)
def test_a_price_that_cannot_be_checked_is_refused_by_the_forms_boxes_for_no_credits(
    client: TestClient, odds_api: FakeOddsApi, changes: dict[str, Any], detail: str
) -> None:
    response = client.post(PAGE, json=SPREAD | changes, headers=FROM_APP)

    assert response.status_code == 409
    assert response.json() == {"detail": detail}
    # At most the free list of games was read.
    assert set(paths_asked(odds_api)) <= {EVENTS_PATH}


def test_a_market_name_left_empty_is_asked_for(client: TestClient, odds_api: FakeOddsApi) -> None:
    typed = YARDS | {"market": ""}

    response = client.post(PAGE, json=typed, headers=FROM_APP)

    assert response.status_code == 409
    assert response.json()["detail"] == (
        "This checks one bet on one game, so Market name is h2h (moneyline), spreads, totals or "
        "a player prop by the odds provider's name for it, such as player_pass_yds. None was "
        "given."
    )
    assert odds_api.requests == []


def test_a_started_game_is_refused_for_no_credits(
    client: TestClient, recorder: Recorder, odds_api: FakeOddsApi
) -> None:
    advance(recorder, odds_api, KICKOFF + timedelta(minutes=5) - NOW)

    response = client.post(PAGE, json=SPREAD, headers=FROM_APP)

    assert response.status_code == 409
    assert "has kicked off" in response.json()["detail"]
    assert paths_asked(odds_api) == [EVENTS_PATH]


def test_a_price_no_book_can_judge_has_no_form_to_log_it(
    client: TestClient, odds_api: FakeOddsApi
) -> None:
    checked = check(client, **(YARDS | {"player": "somebody else"}))

    assert checked["answer"]["text"].startswith("Cannot judge: ")
    assert checked["to_log"] is None
    assert HELPLINE in checked["notes"]


def test_the_notes_name_the_pages_where_the_command_names_its_commands(
    client: TestClient, settings: Settings
) -> None:
    """An open parlay with no leg matched could be on this game, which its note says."""
    loose = parlay(id=1, stake=2, legs=(), leg_count=2, event="Sunday parlay", event_id=None)
    write_log(settings.bets_file, [loose])
    held = "\n".join(check(client)["notes"])
    settings.bankroll_file.unlink()

    free = "\n".join(check(client)["notes"])

    assert STEPS.match in held
    assert STEPS.rules in held
    assert STEPS.no_bankroll in free
    for said in (held, free):
        assert "`sportstools" not in said
        assert "--bankroll" not in said


# Logging the bet


def form_of(checked: dict[str, Any]) -> dict[str, Any]:
    found: dict[str, Any] = checked["to_log"]
    return found


def log(client: TestClient, checked: dict[str, Any], **changes: Any) -> Any:
    body = {"bet": form_of(checked)["takes"], "odds": 104, "stake": 0.96} | changes
    return client.post(LOG, json=body, headers=FROM_APP)


def test_a_bet_checked_is_logged_on_its_game_as_the_command_logs_it(
    client: TestClient, settings: Settings, odds_api: FakeOddsApi
) -> None:
    form = form_of(checked := check(client))
    assert form["bet"] == (
        "Kansas City Chiefs -3 at Fanatics (Dallas Cowboys at Kansas City Chiefs, "
        "Sun Dec 13, 1:00 PM EST)"
    )
    assert (form["odds"], form["stake"], form["logged"]) == ("+104", "0.96", None)
    assert form["says"][0] == RECORDS_ONLY
    assert NO_STAKE not in form["says"]

    logged = log(client, checked, odds=102, stake=1)

    assert logged.status_code == 200
    text = logged.json()["lines"][0]["text"]
    assert text == "Logged bet #1: Kansas City Chiefs -3 +102 at Fanatics, $1.00"
    (kept,) = read_log(settings.bets_file)
    assert (kept.book, kept.sport, kept.event_id, kept.market) == (
        "fanatics",
        NFL,
        EVENT_ID,
        "spreads",
    )
    assert (kept.event, kept.kickoff) == ("Dallas Cowboys at Kansas City Chiefs", KICKOFF)
    assert (kept.selection, kept.point, kept.player) == (CHIEFS, -3.0, None)
    assert (kept.odds, kept.stake, kept.notes, kept.placed) == (102, 1, "", NOW)
    # The list of games was kept from the check, and no price was read for the log.
    assert paths_asked(odds_api).count(ODDS_PATH) == 1


def test_a_prop_is_logged_on_the_player_the_books_name(
    client: TestClient, settings: Settings
) -> None:
    checked = check(client, **YARDS)

    assert log(client, checked).status_code == 200

    (kept,) = read_log(settings.bets_file)
    assert (kept.market, kept.player) == ("player_pass_yds", "Quinn Backer")
    assert (kept.selection, kept.point) == ("Over", 250.5)


def test_a_side_at_two_prices_in_the_main_market_is_logged_where_it_has_one(
    client: TestClient, settings: Settings, odds_api: FakeOddsApi
) -> None:
    """The page logs the bet in the market that its answer names, where a close is read."""
    main, alternate = spread(-3.0), spread(-3.0, +104) | {"key": "alternate_spreads"}
    main["outcomes"].append(main["outcomes"][0] | {"price": decimal_from_american(150)})
    books = odds_api.routes[EVENT_ODDS_PATH]["bookmakers"]
    books += books_with(spread(-4.0), keys=("betmgm",))
    books += books_with(main, alternate, keys=("fanduel",))

    checked = check(client, book="fanduel")
    assert log(client, checked).status_code == 200

    assert checked["answer"]["text"] == (
        "Worth a stake: Kansas City Chiefs -3 (alternate spread) +104 at FanDuel"
    )
    (kept,) = read_log(settings.bets_file)
    assert kept.market == form_of(checked)["takes"]["market"] == "alternate_spreads"
    assert check(client, book="fanduel")["answer"]["text"].startswith("In your log already: ")


def test_a_bet_in_the_log_already_is_not_logged_again(
    client: TestClient, settings: Settings
) -> None:
    checked = check(client)
    assert log(client, checked).status_code == 200

    again = log(client, checked)

    assert again.status_code == 409
    assert "in your log already, as bet #1" in again.json()["detail"]
    assert len(read_log(settings.bets_file)) == 1
    later = check(client)
    assert later["answer"]["text"].startswith("In your log already: ")
    assert form_of(later)["logged"] == "This bet is in your log, as bet #1."


@pytest.fixture
def father(odds_api: FakeOddsApi, settings: Settings) -> Bet:
    """A bet in the log on a father, in a game where one of the books lists his son as well."""
    books = [
        *books_with(yards(250.5, "Quinn Backer", "Quinn Backer Jr."), keys=OTHERS[:1]),
        *books_with(yards(250.5, "Quinn Backer Jr."), keys=OTHERS[1:]),
    ]
    odds_api.routes[EVENT_ODDS_PATH] = event_json(bookmakers=books)
    there = logged_bet(
        id=1,
        book="fanatics",
        market="player_pass_yds",
        selection="Over",
        player="Quinn Backer",
        point=250.5,
        stake=1,
    )
    write_log(settings.bets_file, [there])
    return there


SON = YARDS | {"player": "Quinn Backer Jr"}


def test_a_bet_checked_on_a_son_is_not_the_one_in_the_log_on_his_father(
    client: TestClient,
    settings: Settings,
    recorder: Recorder,
    odds_api: FakeOddsApi,
    father: Bet,
) -> None:
    checked = check(client, **SON)

    form = form_of(checked)
    assert (form["logged"], form["stake"] != "") == (None, True)
    # Nor is the father's named as one that may be the same.
    assert not any("in your log" in line for line in form["says"])
    # It can be logged once the prices that told the two apart are no longer kept.
    advance(recorder, odds_api, timedelta(days=2))
    assert log(client, checked).status_code == 200
    again = log(client, checked)
    assert again.status_code == 409
    assert "in your log already, as bet #2" in again.json()["detail"]
    assert [bet.player for bet in read_log(settings.bets_file)] == [
        father.player,
        "Quinn Backer Jr.",
    ]


def test_a_bet_on_a_son_whose_game_is_gone_is_not_said_to_be_his_father_s(
    client: TestClient,
    recorder: Recorder,
    odds_api: FakeOddsApi,
    father: Bet,
) -> None:
    checked = check(client, **SON)
    on_father = check(client, **(YARDS | {"player": father.player}))
    odds_api.routes[EVENTS_PATH] = []
    advance(recorder, odds_api, timedelta(days=4))

    response = log(client, checked)
    his_father_s = log(client, on_father)

    assert response.json() == {"detail": CHECKED_GAME_GONE}
    assert "in your log already, as bet #1" in his_father_s.json()["detail"]


def test_a_form_opened_before_it_told_two_names_apart_still_logs_no_bet_twice(
    client: TestClient, settings: Settings, father: Bet
) -> None:
    """A page left open sends the bet as its own version of the service gave it."""
    checked = check(client, **SON)
    del form_of(checked)["takes"]["namesakes"]

    response = log(client, checked)

    assert response.status_code == 409
    assert "in your log already, as bet #1" in response.json()["detail"]
    assert read_log(settings.bets_file) == [father]


def test_a_price_to_leave_opens_the_form_with_no_stake(client: TestClient) -> None:
    """The log holds every bet placed, whatever the check made of it."""
    checked = check(client, odds="-130")

    assert checked["answer"]["text"].startswith("Leave it: ")
    form = form_of(checked)
    assert (form["odds"], form["stake"]) == ("-130", "")
    assert form["says"][-1] == NO_STAKE


def test_a_bonus_bet_on_the_same_side_is_named_in_the_form(
    client: TestClient, settings: Settings
) -> None:
    bonus = logged_bet(
        id=4,
        book="fanatics",
        market="spreads",
        selection=CHIEFS,
        point=-3,
        event_id=EVENT_ID,
        kickoff=KICKOFF,
        bonus_bet=True,
    )
    write_log(settings.bets_file, [bonus])

    form = form_of(check(client))

    assert form["logged"] is None
    assert form["says"][-1].startswith("Bet #4 in your log is on the same side and line")


def test_a_bet_logged_after_kickoff_was_placed_when_it_was_checked(
    client: TestClient, settings: Settings, recorder: Recorder, odds_api: FakeOddsApi
) -> None:
    advance(recorder, odds_api, KICKOFF - timedelta(minutes=10) - NOW)
    checked = check(client)
    advance(recorder, odds_api, timedelta(minutes=30))

    logged = log(client, checked)

    assert logged.status_code == 200
    (kept,) = read_log(settings.bets_file)
    assert kept.placed == KICKOFF - timedelta(minutes=10)
    said = logged.json()["lines"]
    assert said[-1]["text"] == (
        "The game has started, so the bet is logged as placed when you checked its price, at "
        "Sun Dec 13, 12:50 PM EST. Correct bet, under it on the Bets page, changes that."
    )


def test_a_check_dated_later_than_now_does_not_place_the_bet_in_the_future(
    client: TestClient, settings: Settings, recorder: Recorder, odds_api: FakeOddsApi
) -> None:
    checked = check(client)
    form_of(checked)["takes"]["checked"] = "2027-02-01T12:00:00+00:00"
    advance(recorder, odds_api, KICKOFF + timedelta(minutes=20) - NOW)

    assert log(client, checked).status_code == 200

    (kept,) = read_log(settings.bets_file)
    assert kept.placed == KICKOFF + timedelta(minutes=20)


def test_a_bet_whose_game_is_no_longer_listed_is_not_logged(
    client: TestClient, settings: Settings, recorder: Recorder, odds_api: FakeOddsApi
) -> None:
    checked = check(client)
    odds_api.routes[EVENTS_PATH] = []
    advance(recorder, odds_api, timedelta(days=4))

    response = log(client, checked)

    assert response.status_code == 409
    assert response.json() == {"detail": CHECKED_GAME_GONE}
    assert not settings.bets_file.exists()

    settings.bets_file.write_text("not a bet log\n", encoding="utf-8")
    unread = log(client, checked).json()["detail"]
    assert unread.startswith(f"{CHECKED_GAME_GONE} Your bet log could not be read, so it may be")
    assert str(settings.bets_file) not in unread


@pytest.mark.parametrize("changes", [SPREAD, YARDS])
def test_a_bet_in_the_log_is_known_once_its_game_is_gone(
    client: TestClient,
    settings: Settings,
    recorder: Recorder,
    odds_api: FakeOddsApi,
    changes: dict[str, Any],
) -> None:
    """A form whose answer was lost, sent again days later: adding it by hand would be twice."""
    checked = check(client, **changes)
    log(client, checked)
    odds_api.routes[EVENTS_PATH] = []
    advance(recorder, odds_api, timedelta(days=4))

    response = log(client, checked, stake=2)

    assert response.status_code == 409
    assert response.json()["detail"].startswith("This bet is in your log already, as bet #1, so")
    assert len(read_log(settings.bets_file)) == 1


@pytest.mark.parametrize(
    ("changes", "detail"),
    [
        ({"stake": None}, "The bet needs its stake."),
        ({"odds": None}, "The bet needs its odds."),
        ({"stake": "ten"}, "The stake is a number of dollars, more than 0."),
        ({"stake": 0}, "The stake is a number of dollars, more than 0."),
    ],
)
def test_odds_or_a_stake_that_cannot_be_used_are_refused_in_plain_words(
    client: TestClient, settings: Settings, changes: dict[str, Any], detail: str
) -> None:
    response = log(client, check(client), **changes)

    assert response.status_code in {409, 422}
    assert detail in response.json()["detail"]
    assert not settings.bets_file.exists()


def test_a_log_that_cannot_be_read_is_said_without_where_it_is(
    client: TestClient, settings: Settings
) -> None:
    """With no bankroll rules there is still an answer, and its stake needs no log."""
    settings.bankroll_file.unlink()
    settings.bets_file.write_text("not,a,bet,log\n1,2,3,4\n", encoding="utf-8")

    notes = check(client)["notes"]

    said = next(note for note in notes if "bet log" in note and "could not be read" in note)
    assert str(settings.bets_file) not in said
    assert str(history_path(settings.bets_file)) not in "\n".join(notes)


def test_the_page_is_closed_to_a_device_that_has_not_logged_in(engine: Engine) -> None:
    client = network_client(engine)

    answers = [
        client.get(PAGE),
        client.post(PAGE, json=SPREAD, headers=FROM_APP),
        client.post(LOG, json={}, headers=FROM_APP),
    ]

    assert [answer.status_code for answer in answers] == [401, 401, 401]


def test_the_sports_are_those_a_bet_can_be_logged_in() -> None:
    """The same as the Add a bet form's, in the same order."""
    forms = Path(__file__).parents[2] / "web" / "src" / "forms.tsx"
    text = forms.read_text(encoding="utf-8")
    listed = text[text.index("export const SPORTS") :].split("];", 1)[0]

    assert tuple(re.findall(r'\["(\w+)", "', listed)) == price_check.SPORTS
