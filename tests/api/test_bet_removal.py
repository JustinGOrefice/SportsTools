"""Removing a bet logged by mistake from the web app, over made-up games and bets.

The answer is checked against what `sportstools bets remove` prints for the same bet at the
same moment, because the web app must say what the terminal says. No test reads a real file
or calls The Odds API: the log and its history are in the test's own folder, and the games
come from a stand-in that counts each request it gets.
"""

from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from sportstools import cli
from sportstools.api.engine import Engine
from sportstools.api.login import NOT_LOGGED_IN
from sportstools.bets.history import history_path, read_history
from sportstools.bets.log import read_log, version, write_log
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
)
from tests.odds.fakes import API_KEY, FakeOddsApi, standard_odds_api

# The Thursday before the fake games, which kick off on Sunday at 1:00 PM Eastern, half an
# hour before they kick off, and that Sunday's evening, once they have ended.
THURSDAY = datetime(2026, 12, 10, 16, 0, tzinfo=PENNSYLVANIA)
SUNDAY = datetime(2026, 12, 13, 12, 30, tzinfo=PENNSYLVANIA)
SUNDAY_EVENING = datetime(2026, 12, 13, 16, 20, tzinfo=PENNSYLVANIA)

BETS = "/api/bets"
MONEYLINE = {"book": "fanduel", "game": "chiefs", "market": "h2h", "pick": "cowboys"}
SPREAD = {"book": "draftkings", "game": "kansas", "market": "spreads", "pick": "chiefs"}


@pytest.fixture
def odds_api() -> FakeOddsApi:
    fake = standard_odds_api()
    fake.now = THURSDAY.timestamp()
    return fake


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return make_settings(tmp_path, odds_api_key=API_KEY)


@pytest.fixture
def engine(recorder: Recorder, settings: Settings, odds_api: FakeOddsApi) -> Engine:
    recorder.now = THURSDAY
    prices = MemoryCache(clock=odds_api.clock)
    return make_engine(
        recorder, settings, prices=prices, odds=lambda cache: odds_api.client(cache=cache)
    )


@pytest.fixture
def at(recorder: Recorder, odds_api: FakeOddsApi) -> Callable[[datetime], None]:
    """Moves the engine, the command line and the stand-in for The Odds API to a moment."""

    def move(moment: datetime) -> None:
        recorder.now = moment
        odds_api.now = moment.timestamp()

    return move


@pytest.fixture
def command_line(
    monkeypatch: pytest.MonkeyPatch,
    recorder: Recorder,
    settings: Settings,
    odds_api: FakeOddsApi,
    capsys: pytest.CaptureFixture[str],
) -> Callable[..., tuple[int, list[str]]]:
    """Runs `sportstools bets` at the engine's moment, on the same log and the same games,
    and gives its exit code and what it printed, line by line, or what it said was wrong."""
    monkeypatch.setattr(cli, "current_time", lambda: recorder.now)

    def run(*argv: str) -> tuple[int, list[str]]:
        capsys.readouterr()
        code = main(["bets", *argv], settings=settings, odds=odds_api.client())
        out, err = capsys.readouterr()
        return code, (out or err).splitlines()

    return run


@pytest.fixture
def client(engine: Engine) -> TestClient:
    """The service, with a moneyline at FanDuel and a spread at DraftKings on the first
    fake game in its log."""
    client = make_client(engine)
    for bet in (MONEYLINE | {"odds": 180, "stake": 10}, SPREAD | {"point": -6.5, "odds": -105}):
        added = client.post(BETS, json={"stake": 20} | bet, headers=FROM_APP)
        assert added.status_code == 200
    return client


def flat(items: list[dict[str, Any]], depth: int = 0) -> list[str]:
    """Every line of an outline, indented as the command line prints it."""
    return [
        line
        for item in items
        for line in ("    " * depth + item["text"], *flat(item["items"], depth + 1))
    ]


def shown(client: TestClient) -> dict[int, str]:
    """Each bet on the Bets page by its number, with the version the page shows."""
    page = client.get(BETS).json()
    return {item["id"]: item["version"] for item in page["bets"]}


def removal(client: TestClient, bet_id: int, **values: Any) -> Any:
    return client.post(f"{BETS}/{bet_id}/remove", json=values, headers=FROM_APP)


def test_removing_a_bet_says_what_the_command_line_says_and_keeps_it(
    client: TestClient,
    settings: Settings,
    at: Callable[[datetime], None],
    command_line: Callable[..., tuple[int, list[str]]],
) -> None:
    at(SUNDAY_EVENING)
    body = {"version": shown(client)[1], "result": "won"}
    settled = client.post(f"{BETS}/1/settle", json=body, headers=FROM_APP)
    logged = read_log(settings.bets_file)
    versions = shown(client)

    response = removal(client, 1, version=versions[1], reason="logged twice")

    assert (settled.status_code, response.status_code) == (200, 200)
    lines = flat(response.json()["lines"])
    history = history_path(settings.bets_file)
    assert lines == [
        "Removed bet #1 from the log:",
        "#1 won +$18.00: Dallas Cowboys moneyline +180 at FanDuel, $10.00",
        (
            "    Dallas Cowboys at Kansas City Chiefs, Sun Dec 13, 1:00 PM EST. "
            "Placed Thu Dec 10, 4:00 PM EST."
        ),
        "It no longer counts in the report or in 2026's summary.",
        f'Its whole row is kept in {history}, with when it was removed and why: "logged twice".',
    ]
    left, changes, page = (
        read_log(settings.bets_file),
        read_history(settings.bets_file),
        shown(client),
    )
    assert left == logged[1:]
    assert [(change.bet, change.changed, change.reason) for change in changes] == [
        (logged[0], SUNDAY_EVENING, "logged twice")
    ]
    assert list(page) == [2]

    # The command line says the same of the same bet, removed from the same log.
    history.unlink()
    write_log(settings.bets_file, logged)
    printed = command_line("remove", "1", "--reason", "logged twice", "--yes")
    assert printed == (0, lines)


def test_every_bet_on_the_page_has_a_version_that_changes_only_with_it(
    client: TestClient, settings: Settings, at: Callable[[datetime], None]
) -> None:
    logged = {bet.id: version(bet) for bet in read_log(settings.bets_file)}
    before = shown(client)
    at(SUNDAY_EVENING)
    body = {"version": before[2], "result": "lost"}
    settled = client.post(f"{BETS}/2/settle", json=body, headers=FROM_APP)

    after = shown(client)

    assert settled.status_code == 200
    assert before == logged
    assert after[1] == before[1]
    assert after[2] != before[2]


# What changes a bet behind a page that showed it: settling it from the command line, or
# keeping the closing price read for it, as `bets close --watch` does on the server.
BEHIND_THE_PAGE = {
    "settled": (SUNDAY_EVENING, ("settle", "1", "lost")),
    "closing price kept": (SUNDAY, ("close",)),
}


@pytest.mark.parametrize("change", list(BEHIND_THE_PAGE))
def test_a_bet_changed_after_the_page_loaded_is_not_removed(
    client: TestClient,
    settings: Settings,
    at: Callable[[datetime], None],
    command_line: Callable[..., tuple[int, list[str]]],
    change: str,
) -> None:
    versions = shown(client)
    moment, argv = BEHIND_THE_PAGE[change]
    at(moment)
    changed, _ = command_line(*argv)
    log = settings.bets_file.read_bytes()

    response = removal(client, 1, version=versions[1], reason="logged twice")

    assert (changed, response.status_code) == (0, 409)
    assert response.json() == {
        "detail": (
            "Bet #1 changed after the page showed it, so it was not removed. It now shows as "
            "it is: remove it again if it should still go."
        )
    }
    assert settings.bets_file.read_bytes() == log
    assert not history_path(settings.bets_file).exists()
    # The page loaded again shows the bet as it is, and removes it.
    again = removal(client, 1, version=shown(client)[1], reason="logged twice")
    left = read_log(settings.bets_file)
    assert again.status_code == 200
    assert [bet.id for bet in left] == [2]


def test_a_bet_removed_already_is_not_removed_again(client: TestClient, settings: Settings) -> None:
    versions = shown(client)
    first = removal(client, 1, version=versions[1], reason="logged twice")
    kept = history_path(settings.bets_file).read_bytes()

    second = removal(client, 1, version=versions[1], reason="placed at the other book")

    # Removed elsewhere, such as from the command line, the page is told when and why.
    assert (first.status_code, second.status_code) == (200, 409)
    assert second.json() == {
        "detail": (
            'Bet #1 was removed from the log on Thu Dec 10, 4:00 PM EST: "logged twice". '
            f"Its whole row is kept in {history_path(settings.bets_file)}."
        )
    }
    assert history_path(settings.bets_file).read_bytes() == kept


def test_a_reason_that_cannot_be_written_is_refused_and_changes_nothing(
    client: TestClient, settings: Settings
) -> None:
    versions = shown(client)
    log = settings.bets_file.read_bytes()
    # Half of a pair of characters, which only a request made by hand can send.
    body = f'{{"version": "{versions[1]}", "reason": "logged \\ud800 twice"}}'

    response = client.post(
        f"{BETS}/1/remove",
        content=body,
        headers=FROM_APP | {"Content-Type": "application/json"},
    )

    assert response.status_code == 409
    assert response.json() == {
        "detail": (
            "The reason bet #1 is removed has a character that cannot be written to the log's "
            "history, so it was not removed. Type the reason again."
        )
    }
    assert settings.bets_file.read_bytes() == log
    assert not history_path(settings.bets_file).exists()


def test_a_reason_too_long_to_read_back_is_refused_and_changes_nothing(
    client: TestClient, settings: Settings
) -> None:
    log = settings.bets_file.read_bytes()

    response = removal(client, 1, version=shown(client)[1], reason="x" * 131_073)

    assert response.status_code == 409
    assert response.json() == {
        "detail": (
            "Bet #1: its reason cannot have 131,073 characters, as the file could not be read "
            "again. Make that 131,072 or fewer."
        )
    }
    assert settings.bets_file.read_bytes() == log
    assert not history_path(settings.bets_file).exists()


def test_a_removal_with_a_blank_reason_says_to_give_one_and_changes_nothing(
    client: TestClient, settings: Settings
) -> None:
    versions = shown(client)
    log = settings.bets_file.read_bytes()

    response = removal(client, 1, version=versions[1], reason="   ")

    assert response.status_code == 409
    assert response.json() == {
        "detail": (
            "Give the reason bet #1 is removed, such as logged twice. It is kept with the "
            "bet's row."
        )
    }
    assert settings.bets_file.read_bytes() == log
    assert not history_path(settings.bets_file).exists()


def test_the_openapi_description_says_a_removal_needs_its_version_and_reason(
    client: TestClient,
) -> None:
    schemas = client.get("/api/openapi.json").json()["components"]["schemas"]

    assert schemas["RemoveIn"]["required"] == ["version", "reason"]


@pytest.mark.parametrize(
    ("bet_id", "values", "problem"),
    [
        (1, {"reason": "logged twice"}, "  version: Field required"),
        (1, {"version": "0"}, "  reason: Field required"),
        (1, {"version": "0", "reason": "x", "stake": 5}, "  stake: Extra inputs are not permitted"),
        (
            0,
            {"version": "0", "reason": "x"},
            "  bet_id: Input should be greater than or equal to 1",
        ),
    ],
)
def test_a_removal_with_a_value_missing_or_extra_is_refused(
    client: TestClient, settings: Settings, bet_id: int, values: dict[str, Any], problem: str
) -> None:
    log = settings.bets_file.read_bytes()

    response = removal(client, bet_id, **values)

    assert response.status_code == 422
    assert response.json()["detail"].splitlines() == ["The request cannot be used:", problem]
    assert settings.bets_file.read_bytes() == log


def test_removing_without_a_log_says_there_is_none(engine: Engine, settings: Settings) -> None:
    response = removal(make_client(engine), 1, version="0", reason="logged twice")

    assert response.status_code == 409
    assert response.json()["detail"].startswith(f"There is no bet log at {settings.bets_file} yet.")


def test_only_the_web_app_can_remove_a_bet(client: TestClient, settings: Settings) -> None:
    body = {"version": shown(client)[1], "reason": "logged twice"}

    response = client.post(f"{BETS}/1/remove", json=body)

    left = read_log(settings.bets_file)
    assert response.status_code == 403
    assert len(left) == 2


def test_removing_a_bet_needs_a_login_on_a_network(
    client: TestClient, engine: Engine, settings: Settings
) -> None:
    body = {"version": shown(client)[1], "reason": "logged twice"}
    device = network_client(engine)

    refused = device.post(f"{BETS}/1/remove", json=body, headers=FROM_APP)
    log_in(device)
    removed = device.post(f"{BETS}/1/remove", json=body, headers=FROM_APP)

    left = read_log(settings.bets_file)
    assert refused.status_code == 401
    assert refused.json() == {"detail": NOT_LOGGED_IN}
    assert removed.status_code == 200
    assert [bet.id for bet in left] == [2]
