"""The Add a bet form sent again: its bet is logged once, over made-up games and bets.

A browser sends a form again by itself when its connection closes without an answer, and the
owner can press the button again once an answer was lost. No test reads a real file or calls
The Odds API: the log and the store are in the test's own folder, and the games come from a
stand-in.
"""

import logging
import sqlite3
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path
from threading import Barrier
from typing import Any

import pytest
from fastapi.testclient import TestClient

from sportstools.api.engine import Engine
from sportstools.api.logged_forms import LoggedForms
from sportstools.api.reports import BetIn
from sportstools.bets.log import read_log, write_log
from sportstools.config import Settings
from sportstools.promos.models import PENNSYLVANIA
from sportstools.sleeper.cache import MemoryCache
from sportstools.store import FILE_NAME, KEPT_FORMS, LoggedForm, Store
from tests.api.builders import FROM_APP, Recorder, make_client, make_engine, make_settings
from tests.odds.fakes import API_KEY, EVENTS_PATH, FakeOddsApi, standard_odds_api

# The Thursday before the fake games, which kick off on Sunday at 1:00 PM Eastern.
THURSDAY = datetime(2026, 12, 10, 16, 0, tzinfo=PENNSYLVANIA)
SUNDAY_EVENING = datetime(2026, 12, 13, 16, 20, tzinfo=PENNSYLVANIA)

BETS = "/api/bets"
# Made-up ids, as the page makes them.
FORM = "3f8a1c52-6d0e-4b7a-9c21-5e0d7f4b8a16"
OTHER_FORM = "b1d4e7f0-2a5c-4836-8e9b-0c3f6a9d2e57"
THIRD_FORM = "7c9e2b64-1f3d-4a58-b0c7-8d6e4f2a1b93"
MONEYLINE: dict[str, Any] = {
    "book": "fanduel",
    "game": "chiefs",
    "market": "h2h",
    "pick": "cowboys",
    "odds": 180,
    "stake": 10,
}
OWN_WORDS = MONEYLINE | {"event": "Cowboys at Chiefs", "game": None}


@pytest.fixture
def odds_api() -> FakeOddsApi:
    fake = standard_odds_api()
    fake.now = THURSDAY.timestamp()
    return fake


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return make_settings(tmp_path, odds_api_key=API_KEY, data_dir=tmp_path / "data")


@pytest.fixture
def start(
    recorder: Recorder, settings: Settings, odds_api: FakeOddsApi
) -> Callable[..., TestClient]:
    """Starts the service, as it is when it was stopped and started again: the files are the
    same ones, and nothing else is left of the run before."""
    recorder.now = THURSDAY

    def run(chosen: Settings = settings) -> TestClient:
        prices = MemoryCache(clock=odds_api.clock)
        return make_client(
            make_engine(
                recorder, chosen, prices=prices, odds=lambda cache: odds_api.client(cache=cache)
            )
        )

    return run


@pytest.fixture
def client(start: Callable[..., TestClient]) -> TestClient:
    return start()


def send(client: TestClient, bet: dict[str, Any], form_id: str | None = FORM) -> Any:
    return client.post(BETS, json=bet | {"form_id": form_id}, headers=FROM_APP)


def logged(client: TestClient, bet: dict[str, Any], form_id: str | None = FORM) -> Any:
    """What the service says of a form that it takes."""
    response = send(client, bet, form_id)
    assert response.status_code == 200
    return response.json()


def change(client: TestClient, what: str, **values: Any) -> None:
    """Settles, corrects or removes bet #1, as the Bets page does."""
    (bet, *_) = client.get(BETS).json()["bets"]
    act(client, what, version=bet["version"], **values)


def act(client: TestClient, what: str, **values: Any) -> None:
    """Does `what` to bet #1, as a form under it on the Bets page does."""
    response = client.post(f"{BETS}/1/{what}", json=values, headers=FROM_APP)
    assert response.status_code == 200


def numbers(settings: Settings) -> list[int]:
    return [bet.id for bet in read_log(settings.bets_file)]


def test_a_form_sent_again_logs_nothing_and_is_answered_as_it_was(
    client: TestClient, settings: Settings, odds_api: FakeOddsApi
) -> None:
    first = logged(client, MONEYLINE)

    again = [logged(client, MONEYLINE) for _ in range(3)]

    assert first["lines"][0]["text"] == (
        "Logged bet #1: Dallas Cowboys moneyline +180 at FanDuel, $10.00"
    )
    assert again == [first, first, first]
    assert numbers(settings) == [1]
    # The game was looked up for the first alone.
    assert [request.partition("?")[0] for request in odds_api.requests] == [EVENTS_PATH]


def test_copies_of_a_form_that_arrive_together_log_one_bet(
    recorder: Recorder, settings: Settings, odds_api: FakeOddsApi
) -> None:
    recorder.now = THURSDAY
    engine: Engine = make_engine(
        recorder,
        settings,
        prices=MemoryCache(clock=odds_api.clock),
        odds=lambda cache: odds_api.client(cache=cache),
    )
    form = BetIn(**MONEYLINE, form_id=FORM)
    together = Barrier(5)

    def arrive() -> object:
        together.wait(timeout=10)
        return engine.log_bet(form)

    with ThreadPoolExecutor(5) as copies:
        answers = [copy.result() for copy in [copies.submit(arrive) for _ in range(5)]]

    assert answers == [answers[0]] * 5
    assert numbers(settings) == [1]


PARLAY: dict[str, Any] = {
    "book": "draftkings",
    "event": "Three-leg parlay",
    "market": "parlay",
    "pick": "Three legs",
    "legs": 3,
    "odds": 595,
    "stake": 5,
}


@pytest.mark.parametrize(
    "bet",
    [
        pytest.param(MONEYLINE, id="on a game"),
        pytest.param(OWN_WORDS, id="in your own words"),
        pytest.param(PARLAY, id="a parlay"),
        pytest.param(
            MONEYLINE | {"market": "player_pass_yds", "pick": "over", "point": 250.5},
            id="a prop without its player",
        ),
        pytest.param(MONEYLINE | {"boost": 50, "boost_cap": 5, "bonus_bet": True}, id="boosted"),
    ],
)
def test_a_form_sent_again_after_a_restart_is_answered_as_it_was(
    start: Callable[..., TestClient],
    recorder: Recorder,
    settings: Settings,
    odds_api: FakeOddsApi,
    bet: dict[str, Any],
) -> None:
    first = logged(start(), bet)
    odds_api.requests.clear()
    # The games have kicked off since, which the first answer did not say.
    recorder.now = SUNDAY_EVENING

    again = logged(start(), bet)

    assert again == first
    assert numbers(settings) == [1]
    assert odds_api.requests == []


def test_a_parlay_on_a_game_that_had_kicked_off_is_told_so_again(
    start: Callable[..., TestClient], recorder: Recorder
) -> None:
    recorder.now = SUNDAY_EVENING
    # Looked up by a team, so its kickoff is the game's, and not when its first leg starts.
    bet = PARLAY | {
        "event": None,
        "game": "chiefs",
        "placed": "2026-12-13T12:00",
        "kickoff": "2026-12-13",
    }

    first = logged(start(), bet)
    again = logged(start(), bet)

    assert first["lines"][1]["text"] == "It will not get a closing price: the game has kicked off."
    assert again == first


def test_a_stake_is_held_to_the_rules_as_it_was_before_the_bets_logged_since(
    start: Callable[..., TestClient], settings: Settings
) -> None:
    # The second bet is over the budget, as the first one's stake is out of it.
    rules = "budget = 15\nmax_stake = 10\nloss_limit = 15\n"
    settings.bankroll_file.write_text(rules, encoding="utf-8")
    first = logged(start(), MONEYLINE)
    later = logged(start(), OWN_WORDS, OTHER_FORM)

    again = [logged(start(), MONEYLINE), logged(start(), OWN_WORDS, OTHER_FORM)]

    assert "over your bankroll rules" not in first["lines"][-1]["text"]
    assert "over your bankroll rules" in later["lines"][-1]["text"]
    assert again == [first, later]


@pytest.mark.parametrize("restarted", [False, True])
def test_two_bets_alike_from_two_forms_are_both_logged(
    start: Callable[..., TestClient], settings: Settings, restarted: bool
) -> None:
    client = start()
    logged(client, MONEYLINE)

    second = logged(start() if restarted else client, MONEYLINE, OTHER_FORM)

    assert second["lines"][0]["text"].startswith("Logged bet #2: ")
    assert numbers(settings) == [1, 2]


def test_a_form_without_an_id_is_logged_each_time_it_is_sent(
    client: TestClient, settings: Settings
) -> None:
    # As a page from before the forms had one sends it.
    sent = [client.post(BETS, json=MONEYLINE, headers=FROM_APP).status_code for _ in range(2)]

    logged(client, MONEYLINE, None)

    assert sent == [200, 200]
    assert numbers(settings) == [1, 2, 3]


@pytest.mark.parametrize("ends", ["\r\n", "\r", "\n"])
def test_a_bet_with_a_line_s_end_in_its_words_is_known_again(
    client: TestClient, settings: Settings, ends: str
) -> None:
    # A program can send one, where the page's boxes take it out. The log reads each kind back
    # as the same one.
    bet = OWN_WORDS | {"event": f"Cowboys{ends}at Chiefs", "pick": f"cow{ends}boys"}

    first = logged(client, bet)
    again = logged(client, bet)

    assert again == first
    assert numbers(settings) == [1]


@pytest.mark.parametrize("restarted", [False, True])
def test_an_id_with_anything_else_filled_in_is_another_bet(
    start: Callable[..., TestClient], settings: Settings, restarted: bool
) -> None:
    client = start()
    first = logged(client, MONEYLINE)
    if restarted:
        client = start()

    for number, changed in enumerate(({"stake": 20}, {"note": "Made up"}, {"boost": 50}), 2):
        other = logged(client, MONEYLINE | changed)
        assert other["lines"][0]["text"].startswith(f"Logged bet #{number}: ")
    again = logged(client, MONEYLINE)

    assert again == first
    assert numbers(settings) == [1, 2, 3, 4]


@pytest.mark.parametrize("restarted", [False, True])
def test_a_bet_removed_since_is_logged_again_from_the_same_form(
    start: Callable[..., TestClient], settings: Settings, restarted: bool
) -> None:
    client = start()
    logged(client, MONEYLINE)
    change(client, "remove", reason="logged by mistake")
    if restarted:
        client = start()

    second = logged(client, MONEYLINE)
    # It is the new bet that the form is known by from then on.
    again = [logged(client, MONEYLINE), logged(start(), MONEYLINE)]

    assert second["lines"][0]["text"].startswith("Logged bet #2: ")
    assert again == [second, second]
    assert numbers(settings) == [2]


@pytest.mark.parametrize("restarted", [False, True])
def test_a_bet_settled_since_is_still_known(
    start: Callable[..., TestClient], recorder: Recorder, settings: Settings, restarted: bool
) -> None:
    client = start()
    first = logged(client, MONEYLINE)
    recorder.now = SUNDAY_EVENING
    change(client, "settle", result="won")

    again = logged(start() if restarted else client, MONEYLINE)

    assert again == first
    (bet,) = read_log(settings.bets_file)
    assert bet.result == "won"


def test_a_bet_corrected_since_is_still_known_and_given_as_it_is_now(
    client: TestClient, settings: Settings
) -> None:
    logged(client, MONEYLINE)
    change(client, "edit", stake=12.5)

    again = logged(client, MONEYLINE)

    assert again["lines"][0]["text"] == (
        "Logged bet #1: Dallas Cowboys moneyline +180 at FanDuel, $12.50"
    )
    assert numbers(settings) == [1]


@pytest.mark.parametrize("restarted", [False, True])
def test_a_bet_with_every_detail_corrected_since_is_still_known(
    start: Callable[..., TestClient], settings: Settings, restarted: bool
) -> None:
    client = start()
    logged(client, MONEYLINE)
    change(client, "edit", book="draftkings", pick="chiefs", odds=-120, stake=12.5)
    change(client, "edit", boost=50, bonus_bet=True, placed="2026-12-09", note="Made up")

    again = logged(start() if restarted else client, MONEYLINE)

    assert again["lines"][0]["text"] == (
        "Logged bet #1: Kansas City Chiefs moneyline -120 with a 50% profit boost at DraftKings, "
        "$12.50 bonus bet to win $15.63"
    )
    assert numbers(settings) == [1]


PROP = MONEYLINE | {"market": "player_pass_yds", "pick": "over", "point": 250.5}


@pytest.mark.parametrize(
    ("bet", "what", "given"),
    [
        pytest.param(OWN_WORDS, "link", {"game": "chiefs"}, id="matched to its game"),
        pytest.param(PROP, "player", {"player": "Made Up"}, id="given its player"),
        pytest.param(
            PARLAY,
            "leg",
            {"game": "chiefs", "market": "h2h", "pick": "cowboys"},
            id="given a leg",
        ),
    ],
)
def test_a_bet_matched_since_is_still_known(
    start: Callable[..., TestClient],
    settings: Settings,
    bet: dict[str, Any],
    what: str,
    given: dict[str, Any],
) -> None:
    client = start()
    logged(client, bet)
    act(client, what, **given)

    again = [logged(client, bet), logged(start(), bet)]

    assert [answer["lines"][0]["text"][:15] for answer in again] == ["Logged bet #1: "] * 2
    assert numbers(settings) == [1]


@pytest.mark.parametrize("restarted", [False, True])
@pytest.mark.parametrize(
    "other",
    [
        pytest.param({"pick": "chiefs"}, id="the other side"),
        pytest.param({"stake": 20}, id="another stake"),
        pytest.param({"placed": "2026-12-09"}, id="placed on another day"),
    ],
)
def test_a_number_that_became_another_bet_s_is_not_taken_for_the_form_s(
    start: Callable[..., TestClient], settings: Settings, other: dict[str, Any], restarted: bool
) -> None:
    # A day alone is the start of that day, so many bets can be placed at one moment.
    bet = OWN_WORDS | {"placed": "2026-12-10"}
    client = start()
    logged(client, bet)
    # The log is restored from a backup made before the bet, and another is logged in its place.
    settings.bets_file.unlink()
    logged(client, bet | other, OTHER_FORM)
    if restarted:
        client = start()

    second = logged(client, bet)
    # It is the new bet that the form is known by from then on.
    again = [logged(client, bet), logged(start(), bet)]

    assert second["lines"][0]["text"] == "Logged bet #2: cowboys moneyline +180 at FanDuel, $10.00"
    assert again == [second, second]
    assert numbers(settings) == [1, 2]


def test_an_earlier_row_of_another_bet_is_not_taken_for_the_form_s(
    client: TestClient, settings: Settings
) -> None:
    # Two bets alike. The first is corrected, so the log's history has its row, which reads as
    # the second's.
    logged(client, MONEYLINE)
    change(client, "edit", stake=20)
    logged(client, MONEYLINE, OTHER_FORM)
    # The log is restored from a backup that ends at the first, and another bet is logged.
    write_log(settings.bets_file, read_log(settings.bets_file)[:1])
    logged(client, MONEYLINE | {"pick": "chiefs"}, THIRD_FORM)

    again = logged(client, MONEYLINE, OTHER_FORM)

    assert again["lines"][0]["text"] == (
        "Logged bet #3: Dallas Cowboys moneyline +180 at FanDuel, $10.00"
    )
    assert numbers(settings) == [1, 2, 3]


def test_a_refused_form_is_not_remembered(client: TestClient, settings: Settings) -> None:
    settings.bets_file.write_text("not a bet log\n", encoding="utf-8")
    refused = send(client, MONEYLINE)

    # The log is put right, and another bet takes the number this one would have had.
    settings.bets_file.unlink()
    logged(client, OWN_WORDS, OTHER_FORM)
    taken = logged(client, MONEYLINE)

    assert refused.status_code == 409
    assert taken["lines"][0]["text"].startswith("Logged bet #2: ")
    assert numbers(settings) == [1, 2]


@pytest.mark.parametrize(
    "form_id", ["", "too-short", "a" * 65, "made up with spaces in it", "ünïcödé-ünïcödé-id", 1234]
)
def test_an_id_that_could_not_be_the_page_s_is_refused(
    client: TestClient, settings: Settings, form_id: Any
) -> None:
    response = send(client, MONEYLINE, form_id)

    assert response.status_code == 422
    assert response.json()["detail"].startswith("The bet cannot be saved:\n  form_id: ")
    assert not settings.bets_file.exists()


def test_a_service_updated_before_the_form_came_back_still_knows_it() -> None:
    class Updated(BetIn):
        """The form once a later version of the service takes one field more."""

        another: str | None = None

    form = BetIn(**MONEYLINE, form_id=FORM).form()

    assert form is not None
    assert Updated(**MONEYLINE, form_id=FORM).form() == form
    assert Updated(**MONEYLINE, form_id=FORM, another="Made up").form() != form


def test_what_is_kept_says_nothing_of_the_bet_but_its_number(
    client: TestClient, settings: Settings
) -> None:
    sent = [BetIn(**MONEYLINE, note="Made up", form_id=form) for form in (FORM, OTHER_FORM)]
    for form in sent:
        logged(client, MONEYLINE | {"note": "Made up"}, form.form_id)

    assert settings.data_dir is not None
    with closing(sqlite3.connect(settings.data_dir / FILE_NAME)) as connection:
        rows = connection.execute("SELECT * FROM logged_forms ORDER BY bet").fetchall()
    bets = read_log(settings.bets_file)
    assert rows == [
        (form.form(), bet.id, form.bet_known_by(bet), int(THURSDAY.timestamp()))
        for form, bet in zip(sent, bets, strict=True)
    ]
    # The bets are alike, and nothing that is kept says so, as each form's id is mixed in.
    (first, second) = rows
    assert first[0] != second[0]
    assert first[2] != second[2]
    assert [len(first[0]), len(first[2])] == [64, 16]


@pytest.fixture
def broken(tmp_path: Path, settings: Settings) -> Settings:
    """The settings with a store that cannot be used: a folder is where the file should be."""
    data = tmp_path / "broken"
    (data / FILE_NAME).mkdir(parents=True)
    return replace(settings, data_dir=data)


def test_a_store_that_cannot_be_used_is_never_in_the_way_of_a_bet(
    start: Callable[..., TestClient], broken: Settings, caplog: pytest.LogCaptureFixture
) -> None:
    client = start(broken)

    with caplog.at_level(logging.WARNING):
        first = logged(client, MONEYLINE)
        # This run of the service still knows the form.
        again = logged(client, MONEYLINE)
        other = logged(client, MONEYLINE, OTHER_FORM)

    assert again == first
    assert other["lines"][0]["text"].startswith("Logged bet #2: ")
    assert numbers(broken) == [1, 2]
    said = [record.getMessage() for record in caplog.records]
    assert any(line.startswith("The forms that logged a bet could not be read") for line in said)
    assert any(line.startswith("A form that logged a bet could not be kept") for line in said)
    assert all("Cowboys" not in line and FORM not in line for line in said)


def test_without_a_data_directory_a_form_is_known_until_the_service_stops(
    start: Callable[..., TestClient], tmp_path: Path
) -> None:
    bare = make_settings(tmp_path, odds_api_key=API_KEY)
    client = start(bare)
    first, again = [logged(client, MONEYLINE) for _ in range(2)]

    after = logged(start(bare), MONEYLINE)

    assert again == first
    assert after["lines"][0]["text"].startswith("Logged bet #2: ")
    assert numbers(bare) == [1, 2]


def test_only_the_last_forms_are_remembered(tmp_path: Path) -> None:
    for forms in (LoggedForms(None), LoggedForms(Store(tmp_path / FILE_NAME))):
        for number in range(1, KEPT_FORMS + 3):
            kept = LoggedForm(number, "made-up-bet", THURSDAY + timedelta(seconds=number))
            forms.keep(f"made-up-form-{number}", kept)

        assert forms.find("made-up-form-1") is None
        assert forms.find("made-up-form-2") is None
        first = forms.find("made-up-form-3")
        last = forms.find(f"made-up-form-{KEPT_FORMS + 2}")
        assert first is not None
        assert last is not None
        assert (first.bet_id, last.bet_id) == (3, KEPT_FORMS + 2)
