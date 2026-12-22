"""Changing a settled bet's result from the web app, over made-up games and bets.

The answer is checked against what `sportstools bets settle --reason` prints for the same
bet at the same moment, because the web app must say what the terminal says. No test reads
a real file or calls The Odds API: the log and its history are in the test's own folder,
and the games come from a stand-in that counts each request it gets.
"""

from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from sportstools import cli
from sportstools.api.engine import Engine
from sportstools.bets.history import history_path, read_history
from sportstools.bets.log import read_log, write_log
from sportstools.cli import main
from sportstools.config import Settings
from sportstools.promos.models import PENNSYLVANIA
from sportstools.sleeper.cache import MemoryCache
from tests.api.builders import FROM_APP, Recorder, make_client, make_engine, make_settings
from tests.odds.fakes import API_KEY, FakeOddsApi, standard_odds_api

# The Thursday before the fake games, which kick off on Sunday at 1:00 PM Eastern, half an
# hour before they kick off, that Sunday's evening, once they have ended, and the Monday
# morning after, when a result picked wrong is noticed.
THURSDAY = datetime(2026, 12, 10, 16, 0, tzinfo=PENNSYLVANIA)
SUNDAY = datetime(2026, 12, 13, 12, 30, tzinfo=PENNSYLVANIA)
SUNDAY_EVENING = datetime(2026, 12, 13, 16, 20, tzinfo=PENNSYLVANIA)
MONDAY = datetime(2026, 12, 14, 9, 15, tzinfo=PENNSYLVANIA)

BETS = "/api/bets"
MONEYLINE = {"book": "fanduel", "game": "chiefs", "market": "h2h", "pick": "cowboys"}
SPREAD = {"book": "draftkings", "game": "kansas", "market": "spreads", "pick": "chiefs"}
WHY = "picked the wrong result"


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


def settle(client: TestClient, bet_id: int, **values: Any) -> Any:
    """Settles a bet, or changes its result, as the Bets page shows it now."""
    body = {"version": shown(client)[bet_id]} | values
    return client.post(f"{BETS}/{bet_id}/settle", json=body, headers=FROM_APP)


def test_changing_a_result_says_what_the_command_line_says_and_keeps_the_earlier_row(
    client: TestClient,
    settings: Settings,
    at: Callable[[datetime], None],
    command_line: Callable[..., tuple[int, list[str]]],
) -> None:
    at(SUNDAY_EVENING)
    lost = settle(client, 1, result="lost")
    logged = read_log(settings.bets_file)
    at(MONDAY)

    response = settle(client, 1, result="won", reason="  picked the   wrong result ")

    assert (lost.status_code, response.status_code) == (200, 200)
    lines = flat(response.json()["lines"])
    history = history_path(settings.bets_file)
    assert lines == [
        (
            "Settled bet #1 again as won, in place of lost: Dallas Cowboys moneyline +180 at "
            "FanDuel, $10.00"
        ),
        "    It won $18.00. Before, it lost $10.00.",
        f'Its earlier row is kept in {history}, with when it was changed and why: "{WHY}".',
    ]
    first, second = read_log(settings.bets_file)
    # It still counts from when it settled, not from when its result was changed.
    assert (first.result, first.settled) == ("won", SUNDAY_EVENING)
    assert second == logged[1]
    assert [
        (change.changed, change.change, change.reason, change.bet)
        for change in read_history(settings.bets_file)
    ] == [(MONDAY, "resettled", WHY, logged[0])]
    page = client.get(BETS).json()["bets"]
    assert [bet["settled"] for bet in page] == [None, {"result": "won", "payout": None}]

    # The command line says the same of the same bet, changed in the same log.
    history.unlink()
    write_log(settings.bets_file, logged)
    printed = command_line("settle", "1", "won", "--reason", WHY)
    assert printed == (0, lines)


def test_a_cash_out_paid_back_differently_is_settled_again_as_a_cash_out(
    client: TestClient, settings: Settings, at: Callable[[datetime], None]
) -> None:
    at(SUNDAY_EVENING)
    settle(client, 2, result="cash_out", payout=12.5)

    response = settle(client, 2, result="cash_out", payout=15, reason="typed the payout wrong")

    assert flat(response.json()["lines"])[:2] == [
        "Settled bet #2 again as cash_out: Kansas City Chiefs -6.5 -105 at DraftKings, $20.00",
        "    It lost $5.00. Before, it lost $7.50.",
    ]
    earlier = [change.bet.payout for change in read_history(settings.bets_file)]
    assert (earlier, read_log(settings.bets_file)[1].payout) == ([12.5], 15)


def test_a_bet_settled_again_just_as_it_was_is_left_as_it_is(
    client: TestClient, settings: Settings, at: Callable[[datetime], None]
) -> None:
    at(SUNDAY_EVENING)
    settle(client, 1, result="lost")
    log = settings.bets_file.read_bytes()
    at(MONDAY)

    response = settle(client, 1, result="lost", reason=WHY)

    assert response.status_code == 200
    assert flat(response.json()["lines"]) == [
        "Bet #1 has settled as lost already: Dallas Cowboys moneyline +180 at FanDuel, $10.00"
    ]
    assert settings.bets_file.read_bytes() == log
    assert not history_path(settings.bets_file).exists()


# A reason left out of the request is blank, as the page's box is when nothing is typed in it.
@pytest.mark.parametrize("reason", [{}, {"reason": "   "}])
def test_a_result_is_not_changed_without_a_reason(
    client: TestClient,
    settings: Settings,
    at: Callable[[datetime], None],
    reason: dict[str, str],
) -> None:
    at(SUNDAY_EVENING)
    settle(client, 1, result="lost")
    log = settings.bets_file.read_bytes()

    response = settle(client, 1, result="won", **reason)

    assert response.status_code == 409
    assert response.json() == {
        "detail": (
            "Give the reason bet #1's result is changed, such as picked the wrong result. It "
            "is kept with the bet's earlier row."
        )
    }
    assert settings.bets_file.read_bytes() == log
    assert not history_path(settings.bets_file).exists()


def test_a_change_of_only_when_it_settled_and_its_payout_is_named_when_refused(
    client: TestClient, settings: Settings, at: Callable[[datetime], None]
) -> None:
    at(SUNDAY_EVENING)
    settle(client, 2, result="cash_out", payout=12.5)
    log = settings.bets_file.read_bytes()

    response = settle(client, 2, result="cash_out", payout=15, on="2026-12-14T09:00")

    assert response.status_code == 409
    assert response.json() == {
        "detail": (
            "Give the reason bet #2's settle date and payout are changed, such as typed it "
            "wrong. It is kept with the bet's earlier row."
        )
    }
    assert settings.bets_file.read_bytes() == log


def test_a_reason_that_cannot_be_written_is_refused_and_changes_nothing(
    client: TestClient, settings: Settings, at: Callable[[datetime], None]
) -> None:
    at(SUNDAY_EVENING)
    settle(client, 1, result="lost")
    log = settings.bets_file.read_bytes()
    # Half of a pair of characters, which only a request made by hand can send.
    body = f'{{"version": "{shown(client)[1]}", "result": "won", "reason": "oops \\ud800"}}'

    response = client.post(
        f"{BETS}/1/settle",
        content=body,
        headers=FROM_APP | {"Content-Type": "application/json"},
    )

    assert response.status_code == 409
    assert response.json() == {
        "detail": (
            "The reason bet #1's result is changed has a character that cannot be written to "
            "the log's history, so the bet was left as it was. Type the reason again."
        )
    }
    assert settings.bets_file.read_bytes() == log
    assert not history_path(settings.bets_file).exists()


def test_an_open_bet_is_settled_without_a_reason(
    client: TestClient, settings: Settings, at: Callable[[datetime], None]
) -> None:
    at(SUNDAY_EVENING)

    response = settle(client, 1, result="won", reason=WHY)

    assert response.status_code == 409
    assert response.json() == {
        "detail": (
            "Bet #1 is still open, so it has no result to change: settle it without a reason."
        )
    }
    assert [bet.result for bet in read_log(settings.bets_file)] == ["open", "open"]


# What changes a bet behind a page that showed it: settling it from the command line,
# keeping the closing price read for it, as `bets close --watch` does on the server, or
# changing the result of one settled already. Each is a change the page did not show.
BEHIND_THE_PAGE: dict[str, tuple[datetime, tuple[str, ...], tuple[str, ...]]] = {
    "settled": (SUNDAY_EVENING, (), ("settle", "1", "lost")),
    "closing price kept": (SUNDAY, (), ("close",)),
    "result changed": (MONDAY, ("lost",), ("settle", "1", "push", "--reason", "regraded")),
}


@pytest.mark.parametrize("change", list(BEHIND_THE_PAGE))
def test_a_bet_changed_after_the_page_loaded_is_not_settled(
    client: TestClient,
    settings: Settings,
    at: Callable[[datetime], None],
    command_line: Callable[..., tuple[int, list[str]]],
    change: str,
) -> None:
    moment, first, argv = BEHIND_THE_PAGE[change]
    at(moment)
    for result in first:
        settle(client, 1, result=result)
    versions = shown(client)
    changed, _ = command_line(*argv)
    log = settings.bets_file.read_bytes()
    history = history_path(settings.bets_file)
    kept = history.read_bytes() if history.exists() else None
    at(MONDAY)
    body = {"version": versions[1], "result": "won", "reason": WHY if first else ""}

    response = client.post(f"{BETS}/1/settle", json=body, headers=FROM_APP)

    assert (changed, response.status_code) == (0, 409)
    # A bet still open, as one whose closing price was kept, has no result to leave as it was.
    settled = not read_log(settings.bets_file)[0].is_open
    left = (
        "its result was left as it was. It now shows as it is: pick its result again if it "
        "should still change."
        if settled
        else "it was left open. It now shows as it is: pick its result again to settle it."
    )
    assert response.json() == {"detail": f"Bet #1 changed after the page showed it, so {left}"}
    assert settings.bets_file.read_bytes() == log
    assert (history.read_bytes() if history.exists() else None) == kept
    # The page loaded again shows the bet as it is, and settles it, giving the reason the
    # change of a settled bet's result needs.
    again = settle(client, 1, result="won", reason=WHY if settled else "")
    assert again.status_code == 200
    assert read_log(settings.bets_file)[0].result == "won"
