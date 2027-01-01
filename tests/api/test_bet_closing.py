"""Reading closing prices and naming a prop's player from the web app, over made-up games
and bets.

Each answer is checked against what `sportstools bets close` or `bets player` prints at the
same moment, because the web app must say what the terminal says. The steps it names are
the one difference: the page names its own buttons and forms where the terminal names its
commands. No test reads a real file or calls The Odds API: the log is in the test's own
folder, and the prices come from a stand-in that counts the credits each request costs.
"""

from collections.abc import Callable
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from sportstools import cli
from sportstools.api.engine import Engine, sentence
from sportstools.api.login import NOT_LOGGED_IN
from sportstools.api.reports import BETS_PAGE, MAIN_REUSED, NO_KEY, REUSED
from sportstools.bets.history import history_path, read_history
from sportstools.bets.log import read_log, write_log
from sportstools.bets.models import Bet
from sportstools.cli import main
from sportstools.config import Settings
from sportstools.promos.models import PENNSYLVANIA
from sportstools.sleeper.cache import MemoryCache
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
from tests.bets.builders import bet, settled
from tests.odds.fakes import (
    API_KEY,
    EVENT_ODDS_PATH,
    ODDS_PATH,
    FakeOddsApi,
    event_json,
    market_json,
    passing_yards_json,
    standard_odds_api,
)

# The Thursday before the fake games, and half an hour before they kick off on Sunday at
# 1:00 PM Eastern.
THURSDAY = datetime(2026, 12, 10, 16, 0, tzinfo=PENNSYLVANIA)
SUNDAY = datetime(2026, 12, 13, 12, 30, tzinfo=PENNSYLVANIA)

BETS = "/api/bets"
CLOSE = "/api/bets/close"
MONEYLINE = {"book": "fanduel", "game": "chiefs", "market": "h2h", "pick": "cowboys"}
SPREAD = {"book": "draftkings", "game": "kansas", "market": "spreads", "pick": "chiefs"}
# A prop on the fake game's quarterback, whose passing yards the fake provider prices.
PROP = {"book": "fanduel", "game": "chiefs", "market": "player_pass_yds", "pick": "over"}
PASSER = "Quinn Backer"

# What the next game is, on the Thursday before it.
NEXT = "The next is bet #1, Dallas Cowboys at Kansas City Chiefs, Sun Dec 13, 1:00 PM EST."


@pytest.fixture
def odds_api() -> FakeOddsApi:
    return standard_odds_api()


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return make_settings(tmp_path, odds_api_key=API_KEY)


@pytest.fixture
def at(recorder: Recorder, odds_api: FakeOddsApi) -> Callable[[datetime], None]:
    """Moves the engine, the command line and the fake provider to one moment."""

    def move(moment: datetime) -> None:
        recorder.now = moment
        odds_api.now = moment.timestamp()

    move(THURSDAY)
    return move


@pytest.fixture
def engine(
    recorder: Recorder,
    settings: Settings,
    odds_api: FakeOddsApi,
    at: Callable[[datetime], None],
) -> Engine:
    prices = MemoryCache(clock=odds_api.clock)
    return make_engine(
        recorder, settings, prices=prices, odds=lambda cache: odds_api.client(cache=cache)
    )


@pytest.fixture
def client(engine: Engine) -> TestClient:
    return make_client(engine)


@pytest.fixture
def bets_command(
    monkeypatch: pytest.MonkeyPatch,
    recorder: Recorder,
    settings: Settings,
    odds_api: FakeOddsApi,
    capsys: pytest.CaptureFixture[str],
) -> Callable[..., tuple[int, str, str]]:
    """Runs `sportstools bets` at the engine's moment, on the same log and the same games,
    and gives its exit code, what it printed and what it said was wrong."""
    monkeypatch.setattr(cli, "current_time", lambda: recorder.now)

    def run(*argv: str) -> tuple[int, str, str]:
        capsys.readouterr()
        code = main(["bets", *argv], settings=settings, odds=odds_api.client())
        out, err = capsys.readouterr()
        return code, out, err

    return run


@pytest.fixture
def command_line(bets_command: Callable[..., tuple[int, str, str]]) -> Callable[..., list[str]]:
    """What `sportstools bets` prints for a command that works, line by line, as the page
    says it: with the page's steps where the command line names its commands, and without
    the blank lines, which the page's outline leaves out."""

    def run(*argv: str) -> list[str]:
        code, out, _ = bets_command(*argv)
        assert code == 0
        return [on_the_page(line) for line in out.splitlines() if line]

    return run


def flat(items: list[dict[str, Any]], depth: int = 0) -> list[str]:
    """Every line of an outline, indented as the command line prints it."""
    return [
        line
        for item in items
        for line in ("    " * depth + item["text"], *flat(item["items"], depth + 1))
    ]


def add(client: TestClient, **values: Any) -> None:
    response = client.post(BETS, json=values, headers=FROM_APP)
    assert response.status_code == 200


def closing(client: TestClient) -> Any:
    """Where the page says the closing prices stand."""
    return client.get(BETS).json()["closing"]


def read(client: TestClient, **values: Any) -> Any:
    return client.post(CLOSE, json=values, headers=FROM_APP)


def name(client: TestClient, bet_id: int, **values: Any) -> Any:
    return client.post(f"{BETS}/{bet_id}/player", json=values, headers=FROM_APP)


def two_bets(client: TestClient) -> None:
    add(client, **MONEYLINE, odds=180, stake=10)
    add(client, **SPREAD, point=-6.5, odds=-105, stake=20)


def test_the_page_says_when_closing_prices_are_due_and_what_reading_them_costs(
    client: TestClient, odds_api: FakeOddsApi, at: Callable[[datetime], None]
) -> None:
    # A bet in the owner's own words can get no closing price, so there is nothing to say.
    add(client, book="fanduel", event="Our game", market="h2h", pick="us", odds=100, stake=5)
    nothing = closing(client)
    two_bets(client)

    before = closing(client)
    at(SUNDAY)
    due = closing(client)

    assert nothing is None
    assert before["lines"][0] == (
        "No open bet that can get a closing price kicks off in the next 60 minutes. The next is "
        "bet #2, Dallas Cowboys at Kansas City Chiefs, Sun Dec 13, 1:00 PM EST."
    )
    assert (before["can_read"], before["main"], before["props"]) == (False, False, False)
    assert due["lines"][0] == "Kicking off in the next 60 minutes: bet #2 and bet #3."
    # A credit for each of the two markets, read for every game at once.
    assert (due["can_read"], due["main"], due["credits"]) == (True, True, 2)
    assert (due["props"], due["prop_credits"]) == (False, 0)
    # Opening the page read no prices, only the list of games the bets were looked up in.
    assert odds_api.used == 0


def test_reading_closing_prices_says_what_bets_close_says(
    client: TestClient,
    settings: Settings,
    odds_api: FakeOddsApi,
    command_line: Callable[..., list[str]],
    at: Callable[[datetime], None],
) -> None:
    two_bets(client)
    at(SUNDAY)
    before = settings.bets_file.read_bytes()

    response = read(client)

    assert response.status_code == 200
    lines = flat(response.json()["lines"])
    assert lines[:2] == [
        "Closing prices at Sun Dec 13, 12:30 PM EST",
        "#1 Dallas Cowboys moneyline +180 at FanDuel, $10.00",
    ]
    assert odds_api.used == 2
    moneyline, spread = read_log(settings.bets_file)
    assert (moneyline.closing_odds, spread.closing_odds) == (180, -110)
    # Read again within ten minutes, the same prices are reused for nothing.
    again = closing(client)
    assert (again["credits"], again["lines"][1]) == (0, REUSED)
    assert again["lines"][-1].startswith("Prices come from The Odds API, which reported 498")

    settings.bets_file.write_bytes(before)
    odds_api.remaining, odds_api.used = 500, 0
    printed = command_line("close")
    assert printed == lines


def test_a_prop_s_closing_price_is_read_only_with_the_props(
    client: TestClient,
    settings: Settings,
    odds_api: FakeOddsApi,
    command_line: Callable[..., list[str]],
    at: Callable[[datetime], None],
) -> None:
    add(client, **PROP, player=PASSER, point=250.5, odds=-115, stake=5)
    at(SUNDAY)

    due = closing(client)
    without = read(client)

    assert due["lines"][:2] == [
        "Kicking off in the next 60 minutes: bet #1.",
        (
            "Of those, bet #1 is a player prop, read one game at a time at up to a credit for "
            "each market read on the game."
        ),
    ]
    assert (due["main"], due["credits"], due["props"], due["prop_credits"]) == (False, 0, True, 1)
    lines = flat(without.json()["lines"])
    assert lines == [
        (
            "Not read: 1 player prop on 1 game. Props are read one game at a time, and these "
            "could cost up to 1 credit. Press Read all closing prices to read them."
        )
    ]
    printed = command_line("close")
    assert printed == lines
    assert odds_api.used == 0

    with_props = read(client, props=True)

    assert with_props.status_code == 200
    assert flat(with_props.json()["lines"])[1:3] == [
        "#1 Quinn Backer over 250.5 (player_pass_yds) -115 at FanDuel, $5.00",
        "    Dallas Cowboys at Kansas City Chiefs",
    ]
    assert odds_api.requests[-1].startswith(f"{EVENT_ODDS_PATH}?markets=player_pass_yds&")
    assert odds_api.used == 1
    (prop,) = read_log(settings.bets_file)
    assert (prop.closing_odds, prop.closing_point) == (-115, 251.5)


# An alternate total on the fake game, well over its main total.
ALTERNATE = {"book": "fanduel", "game": "chiefs", "market": "alternate_totals", "pick": "over"}


def alternate_answer() -> dict[str, Any]:
    """The fake game's alternate totals, main total and passing yards at FanDuel, as a read
    of one game answers. The lines and prices are made up."""
    alternates = [
        {"name": "Over", "price": 3.3, "point": 52.5},
        {"name": "Under", "price": 1.33, "point": 52.5},
    ]
    main = [
        {"name": "Over", "price": 1.91, "point": 44.5},
        {"name": "Under", "price": 1.91, "point": 44.5},
    ]
    markets = [
        market_json("alternate_totals", alternates),
        market_json("totals", main),
        passing_yards_json(),
    ]
    return event_json(bookmakers=[{"key": "fanduel", "title": "FanDuel", "markets": markets}])


def test_an_alternate_line_is_read_with_the_props_and_its_cost_counts_its_main_line(
    client: TestClient,
    settings: Settings,
    odds_api: FakeOddsApi,
    command_line: Callable[..., list[str]],
    at: Callable[[datetime], None],
) -> None:
    logged = client.post(
        BETS, json={**ALTERNATE, "point": 52.5, "odds": 250, "stake": 5}, headers=FROM_APP
    )
    odds_api.routes[EVENT_ODDS_PATH] = alternate_answer()
    at(SUNDAY)

    due = closing(client)
    without = read(client)
    with_props = read(client, props=True)

    assert logged.status_code == 200
    assert flat(logged.json()["lines"])[-1] == (
        "Press Read all closing prices within an hour of kickoff to read its closing price. An "
        "alternate line is read one game at a time, with the game's main line, at up to 2 "
        "credits for the game."
    )
    assert due["lines"][:2] == [
        "Kicking off in the next 60 minutes: bet #1.",
        (
            "Of those, bet #1 is an alternate line, read one game at a time at up to a credit "
            "for each market read on the game."
        ),
    ]
    assert (due["main"], due["credits"], due["props"], due["prop_credits"]) == (False, 0, True, 2)
    lines = flat(without.json()["lines"])
    assert lines == [
        (
            "Not read: 1 alternate line on 1 game. Alternate lines are read one game at a time, "
            "and these could cost up to 2 credits. Press Read all closing prices to read them."
        )
    ]
    printed = command_line("close")
    assert printed == lines
    assert with_props.status_code == 200
    assert flat(with_props.json()["lines"])[1:3] == [
        "#1 Over 52.5 (alternate total) +250 at FanDuel, $5.00",
        "    Dallas Cowboys at Kansas City Chiefs",
    ]
    assert odds_api.requests[-1].startswith(f"{EVENT_ODDS_PATH}?markets=alternate_totals%2Ctotals&")
    assert odds_api.used == 2
    (closed,) = read_log(settings.bets_file)
    assert (closed.closing_odds, closed.closing_point) == (230, 52.5)


def test_a_prop_and_an_alternate_line_on_one_game_are_named_apart_and_read_together(
    client: TestClient, odds_api: FakeOddsApi, at: Callable[[datetime], None]
) -> None:
    add(client, **PROP, player=PASSER, point=250.5, odds=-115, stake=5)
    add(client, **ALTERNATE, point=52.5, odds=250, stake=5)
    odds_api.routes[EVENT_ODDS_PATH] = alternate_answer()
    at(SUNDAY)

    due = closing(client)
    with_props = read(client, props=True)

    assert due["lines"][1] == (
        "Of those, bet #1 is a player prop and bet #2 is an alternate line, read one game at a "
        "time at up to a credit for each market read on the game."
    )
    assert due["prop_credits"] == 3
    assert with_props.status_code == 200
    assert flat(with_props.json()["lines"])[-2] == (
        "Reading the props and alternate lines on 1 game could cost up to 3 credits. A game "
        "read in the last ten minutes costs none."
    )
    assert odds_api.requests[-1].startswith(
        f"{EVENT_ODDS_PATH}?markets=alternate_totals%2Cplayer_pass_yds%2Ctotals&"
    )
    assert odds_api.used == 3


def test_a_prop_on_an_alternate_line_costs_its_main_market_too(
    client: TestClient,
    settings: Settings,
    odds_api: FakeOddsApi,
    at: Callable[[datetime], None],
) -> None:
    alternate = {**PROP, "market": "player_pass_yds_alternate"}
    over = {"name": "Over", "description": PASSER, "price": 2.75, "point": 274.5}
    markets = [passing_yards_json(), market_json("player_pass_yds_alternate", [over])]
    odds_api.routes[EVENT_ODDS_PATH] = event_json(
        bookmakers=[{"key": "fanduel", "title": "FanDuel", "markets": markets}]
    )
    add(client, **alternate, player=PASSER, point=274.5, odds=190, stake=5)
    at(SUNDAY)

    due = closing(client)
    with_props = read(client, props=True)
    kept = closing(client)

    assert (due["main"], due["credits"], due["props"], due["prop_credits"]) == (False, 0, True, 2)
    assert with_props.status_code == 200
    assert odds_api.used == 2
    assert kept["prop_credits"] == 0
    (closed,) = read_log(settings.bets_file)
    assert (closed.closing_odds, closed.closing_point) == (175, 274.5)
    assert closed.closing_fair is not None


def test_with_only_the_moneylines_kept_the_page_says_the_props_still_cost(
    client: TestClient, odds_api: FakeOddsApi, at: Callable[[datetime], None]
) -> None:
    add(client, **MONEYLINE, odds=180, stake=10)
    add(client, **PROP, player=PASSER, point=250.5, odds=-115, stake=5)
    at(SUNDAY)
    without = read(client)

    kept = closing(client)
    with_props = read(client, props=True)
    both = closing(client)

    assert (without.status_code, with_props.status_code) == (200, 200)
    # The moneyline's prices are kept, but not the prop's game: only that read is free.
    assert (kept["credits"], kept["prop_credits"]) == (0, 1)
    assert kept["lines"][2] == MAIN_REUSED
    assert (both["credits"], both["prop_credits"]) == (0, 0)
    assert both["lines"][2] == REUSED
    assert odds_api.used == 2


def test_with_nothing_due_a_read_reads_nothing_and_says_what_is_next(
    client: TestClient, odds_api: FakeOddsApi, command_line: Callable[..., list[str]]
) -> None:
    two_bets(client)

    response = read(client)

    lines = flat(response.json()["lines"])
    assert lines == [
        (
            "No open bet that can get a closing price kicks off in the next 60 minutes, so no "
            "price was read."
        ),
        NEXT,
    ]
    printed = command_line("close")
    assert printed == lines
    assert odds_api.used == 0
    assert not any(request.startswith(ODDS_PATH) for request in odds_api.requests)


def test_without_a_key_the_page_says_so_and_no_read_is_made(
    recorder: Recorder, tmp_path: Path, odds_api: FakeOddsApi
) -> None:
    settings = make_settings(tmp_path)
    write_log(settings.bets_file, [bet()])
    recorder.now = SUNDAY
    client = make_client(make_engine(recorder, settings))

    due = closing(client)
    response = read(client)

    assert NO_KEY in due["lines"]
    assert (due["can_read"], due["main"]) == (False, True)
    assert response.status_code == 503
    assert "ODDS_API_KEY" in response.json()["detail"]
    assert read_log(settings.bets_file) == [bet()]


def test_only_the_web_app_can_read_closing_prices(
    client: TestClient, odds_api: FakeOddsApi, at: Callable[[datetime], None]
) -> None:
    two_bets(client)
    at(SUNDAY)

    response = client.post(CLOSE, json={})

    assert response.status_code == 403
    assert odds_api.used == 0


def test_reading_closing_prices_needs_a_login_on_a_network(
    engine: Engine, settings: Settings, odds_api: FakeOddsApi, at: Callable[[datetime], None]
) -> None:
    write_log(settings.bets_file, [bet()])
    at(SUNDAY)
    device = network_client(engine)

    refused = device.post(CLOSE, json={}, headers=FROM_APP)
    log_in(device)
    answered = device.post(CLOSE, json={}, headers=FROM_APP)

    assert (refused.status_code, answered.status_code) == (401, 200)
    assert refused.json() == {"detail": NOT_LOGGED_IN}
    assert odds_api.used == 1


def test_a_prop_matched_without_its_player_is_given_one_as_bets_player_gives_it(
    client: TestClient, settings: Settings, command_line: Callable[..., list[str]]
) -> None:
    add(client, **PROP, point=250.5, odds=-115, stake=5)
    add(client, **PROP, point=250.5, odds=-115, stake=5)
    page = client.get(BETS).json()
    assert [(item["name_player"], item["match"]) for item in page["bets"]] == [(True, None)] * 2

    response = name(client, 1, player=PASSER)

    assert response.status_code == 200
    lines = flat(response.json()["lines"])
    assert lines == [
        (
            "Bet #1 is now on Quinn Backer: Quinn Backer over 250.5 (player_pass_yds) -115 at "
            "FanDuel, $5.00"
        ),
        (
            "Press Read all closing prices within an hour of kickoff to read its closing "
            "price. A prop is read one game at a time, at up to a credit for each prop market "
            "on the game."
        ),
        f"Its earlier row is kept in {history_path(settings.bets_file)}, with when it was changed.",
    ]
    printed = command_line("player", "2", PASSER)
    assert printed == [line.replace("#1", "#2") for line in lines]
    assert [each.player for each in read_log(settings.bets_file)] == [PASSER, PASSER]
    kept = [
        (each.change, each.bet.id, each.bet.player) for each in read_history(settings.bets_file)
    ]
    assert kept == [("named", 1, None), ("named", 2, None)]
    named = client.get(BETS).json()
    assert [item["name_player"] for item in named["bets"]] == [False, False]


@pytest.mark.parametrize(
    ("values", "status", "detail"),
    [
        ({"player": " "}, 422, "The bet cannot be saved:\n  The bet needs its player's name."),
        ({}, 422, "The bet cannot be saved:\n  The bet needs its player's name."),
        (
            {"player": PASSER, "odds": 100},
            422,
            "The bet cannot be saved:\n  odds: Extra inputs are not permitted",
        ),
    ],
)
def test_a_name_missing_or_with_more_beside_it_is_refused_in_plain_words(
    client: TestClient, settings: Settings, values: dict[str, Any], status: int, detail: str
) -> None:
    add(client, **PROP, point=250.5, odds=-115, stake=5)
    logged = read_log(settings.bets_file)

    response = name(client, 1, **values)

    assert response.status_code == status
    assert response.json() == {"detail": detail}
    assert read_log(settings.bets_file) == logged


def test_a_bet_that_takes_no_player_is_refused_as_the_command_line_refuses_it(
    client: TestClient,
    settings: Settings,
    bets_command: Callable[..., tuple[int, str, str]],
) -> None:
    add(client, **MONEYLINE, odds=180, stake=10)
    logged = read_log(settings.bets_file)

    answers = [name(client, 1, player=PASSER), name(client, 9, player=PASSER)]

    assert [answer.status_code for answer in answers] == [409, 409]
    refusals = [bets_command("player", "1", PASSER), bets_command("player", "9", PASSER)]
    said = [sentence(err.strip().removeprefix("error: ")) for _, _, err in refusals]
    assert [answer.json()["detail"] for answer in answers] == said
    assert said[1] == "The log has no bet 9"
    assert read_log(settings.bets_file) == logged


MATCHED_PROP = {"market": "player_pass_yds", "selection": "Over", "point": 250.5}


@pytest.mark.parametrize(
    ("logged", "detail"),
    [
        (settled("won", **MATCHED_PROP), "Bet #1 has settled, so it needs no closing price"),
        # Another player on a settled bet needs the reason, which Correct bet asks for.
        (
            settled("won", **MATCHED_PROP, player="Other Passer"),
            "Bet #1 has settled, so it needs no closing price",
        ),
        (
            bet(**MATCHED_PROP, player="Other Passer"),
            (
                "Bet #1 names its player already: Other Passer. To change it, use Correct bet, "
                "under the bet."
            ),
        ),
        (
            bet(
                market="parlay",
                selection="Chiefs and Lions",
                point=None,
                event="Two games",
                event_id=None,
                kickoff=None,
                leg_count=2,
            ),
            (
                "The bet cannot be saved:\n  A parlay has no player of its own: each leg names "
                "its player as it is matched."
            ),
        ),
        (
            bet(market="team_totals", selection="Kansas City Chiefs over", point=27.5),
            "Bet #1 is not a player prop, so it has no player to name",
        ),
        (
            bet(market="alternate_spreads", selection="Kansas City Chiefs", point=-7.5),
            (
                "The bet cannot be saved:\n  A moneyline, a spread or a total is on a team: a "
                "player is for a prop."
            ),
        ),
        (
            bet(**MATCHED_PROP, event_id=None),
            "Bet #1 is not matched to its game yet. Name its player as you match it.",
        ),
        (
            bet(
                **MATCHED_PROP,
                placed=THURSDAY - timedelta(days=3),
                kickoff=THURSDAY - timedelta(hours=1),
            ),
            "Bet #1 will not get a closing price: its game has kicked off",
        ),
    ],
    ids=[
        "settled",
        "settled and named",
        "named",
        "parlay",
        "not a prop",
        "on a team",
        "not matched",
        "kicked off",
    ],
)
def test_a_bet_the_page_offers_no_form_for_keeps_its_player(
    client: TestClient, settings: Settings, logged: Bet, detail: str
) -> None:
    # A page loaded before the bet settled, or before its player was named from the command
    # line, still shows the form: a press then must not rewrite the bet.
    write_log(settings.bets_file, [logged])
    page = client.get(BETS).json()

    response = name(client, 1, player=PASSER)

    assert [item["name_player"] for item in page["bets"]] == [False]
    assert response.status_code == 409
    assert response.json() == {"detail": detail}
    assert read_log(settings.bets_file) == [logged]


def test_only_the_web_app_can_name_a_player(client: TestClient, settings: Settings) -> None:
    add(client, **PROP, point=250.5, odds=-115, stake=5)

    response = client.post(f"{BETS}/1/player", json={"player": PASSER})

    assert response.status_code == 403
    assert [each.player for each in read_log(settings.bets_file)] == [None]


def test_naming_a_player_needs_a_login_on_a_network(engine: Engine, settings: Settings) -> None:
    write_log(settings.bets_file, [bet(market="player_pass_yds", selection="Over", point=250.5)])
    device = network_client(engine)

    refused = name(device, 1, player=PASSER)
    log_in(device)
    named = name(device, 1, player=PASSER)

    assert (refused.status_code, named.status_code) == (401, 200)
    assert [each.player for each in read_log(settings.bets_file)] == [PASSER]


# The page whose buttons the page's steps name.
CLOSING_PRICES = Path(__file__).parents[2] / "web" / "src" / "ClosingPrices.tsx"


def test_the_buttons_the_page_s_steps_name_are_on_the_page() -> None:
    page = CLOSING_PRICES.read_text(encoding="utf-8")

    for step in (BETS_PAGE.close, BETS_PAGE.close_props):
        button = step.removeprefix("Press ")
        assert f'"{button}"' in page
