"""The login a service on a network asks for: the hash, the throttle and the sessions.

Every password here is made up, and every hash but one is made at the least cost read, so
the tests run fast.
"""

import logging
import re
import sqlite3
import unicodedata
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from sportstools.api.app import NOT_FROM_APP, OPEN_PATHS, create_app
from sportstools.api.engine import Engine
from sportstools.api.login import (
    COOKIE,
    COST,
    FREE_TRIES,
    LEAST_COST,
    LOGGED_OUT,
    LONGEST_WAIT,
    NOT_LOGGED_IN,
    NOT_LOGGED_IN_ON_SERVER,
    RUN_OUT,
    SESSION_LENGTH,
    WRONG,
    Login,
    LoginError,
    PasswordHash,
    Throttle,
    TooManyTriesError,
    WrongPasswordError,
    hash_password,
    parse_hash,
)
from sportstools.store import FILE_NAME, Store
from tests.api.builders import (
    FROM_APP,
    NOW,
    ON_NETWORK,
    PASSWORD,
    PASSWORD_HASH,
    log_in,
    make_login,
    network_client,
)

OTHER_PASSWORD = "another made-up passphrase"  # noqa: S105 - made up for the tests


class Clock:
    """A time the test moves on by hand."""

    def __init__(self) -> None:
        self.now = NOW


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def store(tmp_path: Path) -> Store:
    return Store(tmp_path / "data" / FILE_NAME)


def login_at(clock: Clock, store: Store | None = None, password_hash: str = PASSWORD_HASH) -> Login:
    """A login for a password, which reads the time from `clock`."""
    return Login(parse_hash(password_hash), store, clock=lambda: clock.now)


# The hash


def test_a_hash_holds_its_costs_and_matches_only_its_password() -> None:
    # The one hash made at the full cost, which takes about half a second.
    text = hash_password(PASSWORD)

    assert text.startswith(f"scrypt:{COST}:8:1:")
    assert PASSWORD not in text
    stored = parse_hash(text)
    assert stored.matches(PASSWORD)
    assert not stored.matches(PASSWORD.upper())
    assert str(stored) == text


def test_each_hash_has_a_salt_of_its_own() -> None:
    first, second = (hash_password(PASSWORD, cost=LEAST_COST) for _ in range(2))

    assert first != second
    assert parse_hash(first).matches(PASSWORD)
    assert parse_hash(second).matches(PASSWORD)


def test_a_letter_typed_two_ways_is_the_same_password() -> None:
    composed = "made-up café passphrase"
    decomposed = unicodedata.normalize("NFD", composed)
    assert composed != decomposed

    assert parse_hash(hash_password(composed, cost=LEAST_COST)).matches(decomposed)


def test_a_hash_has_only_characters_an_env_file_keeps_as_they_are() -> None:
    assert re.fullmatch(r"[A-Za-z0-9:_-]+", PASSWORD_HASH)


@pytest.mark.parametrize(
    "text",
    [
        "",
        "hunter2",
        PASSWORD_HASH.replace("scrypt", "bcrypt", 1),
        PASSWORD_HASH + ":extra",
        PASSWORD_HASH.replace(f"scrypt:{LEAST_COST}:", "scrypt:ten:", 1),
        PASSWORD_HASH.replace(f"scrypt:{LEAST_COST}:", "scrypt:9:", 1),
        PASSWORD_HASH.replace(f"scrypt:{LEAST_COST}:", "scrypt:19:", 1),
        PASSWORD_HASH.replace(f"scrypt:{LEAST_COST}:8:", f"scrypt:{LEAST_COST}:9:", 1),
        PASSWORD_HASH.replace(f"scrypt:{LEAST_COST}:8:1:", f"scrypt:{LEAST_COST}:8:5:", 1),
        PASSWORD_HASH.rsplit(":", 1)[0] + ":c2hvcnQ",
        PASSWORD_HASH.rsplit(":", 1)[0] + ":not base64!",
        ":".join([*PASSWORD_HASH.split(":")[:4], "c2FsdA", PASSWORD_HASH.split(":")[5]]),
    ],
)
def test_a_text_that_is_not_a_hash_is_refused(text: str) -> None:
    with pytest.raises(LoginError, match="is not a hash `sportstools password` wrote"):
        parse_hash(text)


# The throttle


def test_wrong_passwords_wait_twice_as_long_each_time_after_the_free_tries() -> None:
    throttle = Throttle()

    waits = []
    for _ in range(FREE_TRIES + 14):
        throttle.failed(NOW)
        waits.append(throttle.wait(NOW))

    assert waits[:FREE_TRIES] == [None] * FREE_TRIES
    seconds = [wait.total_seconds() if wait else None for wait in waits[FREE_TRIES:]]
    assert seconds == [1, 2, 4, 8, 16, 32, 64, 128, 256, 512, 900, 900, 900, 900]
    assert throttle.wait(NOW + LONGEST_WAIT) is None


def test_the_right_password_ends_the_wait_and_the_count() -> None:
    throttle = Throttle()
    for _ in range(FREE_TRIES + 1):
        throttle.failed(NOW)

    throttle.succeeded()

    assert throttle.wait(NOW) is None
    throttle.failed(NOW)
    assert throttle.wait(NOW) is None


@pytest.mark.parametrize(
    ("wait", "said"),
    [
        (timedelta(milliseconds=10), "1 second"),
        (timedelta(seconds=1), "1 second"),
        (timedelta(seconds=1, milliseconds=1), "2 seconds"),
        (timedelta(minutes=15), "900 seconds"),
    ],
)
def test_a_wait_is_said_in_whole_seconds_rounded_up(wait: timedelta, said: str) -> None:
    error = TooManyTriesError(wait)

    assert str(error) == f"Too many wrong passwords in a row. Try again in {said}."
    assert error.retry_after == int(said.split(maxsplit=1)[0])


# Logging in


def test_logging_in_gives_a_session_for_thirty_days(clock: Clock) -> None:
    login = login_at(clock)

    token, expires = login.log_in(PASSWORD)

    assert expires == NOW + SESSION_LENGTH
    assert login.session(token) == expires
    clock.now = expires - timedelta(seconds=1)
    assert login.session(token) == expires
    clock.now = expires
    assert login.session(token) is None


def test_a_wrong_password_gives_no_session(clock: Clock) -> None:
    login = login_at(clock)

    with pytest.raises(WrongPasswordError, match=WRONG):
        login.log_in(OTHER_PASSWORD)


def test_no_token_or_an_unknown_one_is_no_session(clock: Clock) -> None:
    login = login_at(clock)

    assert login.session(None) is None
    assert login.session("") is None
    assert login.session("made-up-token") is None
    login.log_out(None)


def test_a_try_during_the_wait_is_not_checked(clock: Clock) -> None:
    login = login_at(clock)
    for _ in range(FREE_TRIES + 1):
        with pytest.raises(WrongPasswordError):
            login.log_in(OTHER_PASSWORD)

    # Even the right password waits its turn.
    with pytest.raises(TooManyTriesError) as error:
        login.log_in(PASSWORD)
    assert error.value.retry_after == 1

    clock.now += timedelta(seconds=1)
    token, _ = login.log_in(PASSWORD)
    assert login.session(token) is not None


def test_the_wait_runs_from_the_end_of_the_check(
    clock: Clock, monkeypatch: pytest.MonkeyPatch
) -> None:
    checking = PasswordHash.matches

    def slow(stored: PasswordHash, password: str) -> bool:
        # A check at the full cost takes about half a second.
        clock.now += timedelta(seconds=0.5)
        return checking(stored, password)

    monkeypatch.setattr(PasswordHash, "matches", slow)
    login = login_at(clock)
    for _ in range(FREE_TRIES + 1):
        with pytest.raises(WrongPasswordError):
            login.log_in(OTHER_PASSWORD)

    # A second has passed since the sixth check began, but not since it ended.
    clock.now += timedelta(seconds=0.6)
    with pytest.raises(TooManyTriesError):
        login.log_in(PASSWORD)


def test_the_settings_page_says_until_when(clock: Clock) -> None:
    login = login_at(clock)

    assert login.until(NOW + SESSION_LENGTH) == (
        "Logged in on this device until Sat Jan 16 2027, 7:00 AM EST. A login lasts 30 days."
    )


def test_a_login_lasts_thirty_days_across_a_clock_change(clock: Clock, store: Store) -> None:
    # The clocks go back on 1 November 2026, so the end is an hour earlier by the clock.
    clock.now = datetime(2026, 10, 20, 16, tzinfo=UTC)
    login = login_at(clock, store)

    token, expires = login.log_in(PASSWORD)
    said = login.until(expires)

    assert expires - clock.now == SESSION_LENGTH
    assert said == "Logged in on this device until Thu Nov 19, 11:00 AM EST. A login lasts 30 days."
    clock.now = datetime(2026, 11, 19, 15, 59, 59, tzinfo=UTC)
    # Another run of the service reads the end from the store.
    kept = login_at(clock, store).session(token)
    assert kept == expires
    clock.now += timedelta(seconds=1)
    over = login_at(clock, store).session(token)
    assert over is None


# Keeping sessions


def test_a_session_outlasts_the_service_that_opened_it(clock: Clock, store: Store) -> None:
    token, expires = login_at(clock, store).log_in(PASSWORD)

    assert login_at(clock, store).session(token) == expires


def test_the_store_keeps_a_hash_of_the_token_and_only_the_salt_of_the_password(
    clock: Clock, store: Store
) -> None:
    token, _ = login_at(clock, store).log_in(PASSWORD)

    with closing(sqlite3.connect(store.path)) as connection:
        rows = connection.execute("SELECT token, salt FROM sessions").fetchall()
    assert len(rows) == 1
    kept_token, kept_salt = rows[0]
    assert token not in kept_token
    *_, salt, key = PASSWORD_HASH.split(":")
    # The salt ties the session to this password. The key, which checks a guess, stays out.
    assert kept_salt == salt
    assert key not in kept_salt


def test_a_new_password_ends_every_session(clock: Clock, store: Store) -> None:
    token, _ = login_at(clock, store).log_in(PASSWORD)

    other = login_at(clock, store, hash_password(OTHER_PASSWORD, cost=LEAST_COST))

    assert other.session(token) is None


def test_logging_out_ends_the_session_for_every_run_of_the_service(
    clock: Clock, store: Store
) -> None:
    login = login_at(clock, store)
    token, _ = login.log_in(PASSWORD)

    login.log_out(token)

    assert login.session(token) is None
    assert login_at(clock, store).session(token) is None


def test_a_store_that_cannot_be_used_keeps_the_sessions_until_the_service_stops(
    clock: Clock, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    # A folder where the file should be: SQLite cannot open it.
    broken = Store(tmp_path)
    login = login_at(clock, broken)

    with caplog.at_level(logging.WARNING):
        token, expires = login.log_in(PASSWORD)
        assert login.session(token) == expires
        assert login_at(clock, broken).session("made-up-token") is None
        login.log_out(token)

    assert login.session(token) is None
    said = [record.getMessage() for record in caplog.records]
    assert any(line.startswith("The sessions could not be kept") for line in said)
    assert any(line.startswith("The sessions could not be read") for line in said)
    assert all(PASSWORD not in line and token not in line for line in said)


# The service on a network


def test_every_answer_under_api_needs_a_session(engine: Engine) -> None:
    app = create_app(engine, allowed_hosts=["*"], login=make_login())
    client = TestClient(app, base_url=ON_NETWORK)
    paths = {
        (method, re.sub(r"\{[^}]+\}", "made-up", route.path))
        for route in app.routes
        if isinstance(route, APIRoute)
        for method in route.methods
        if route.path.startswith("/api/") and route.path not in OPEN_PATHS
    }
    # The description of the service, and an address that is not one, are covered too.
    paths |= {("GET", "/api/openapi.json"), ("GET", "/api/made-up"), ("DELETE", "/api/bets")}
    assert ("GET", "/api/bets") in paths
    # What the backups and the watches last did is on this one.
    assert ("GET", "/api/settings") in paths
    assert ("POST", "/api/promos/prices") in paths

    for method, path in sorted(paths):
        response = client.request(method, path, headers=FROM_APP)
        assert (path, response.status_code) == (path, 401)
        assert response.json() == {"detail": NOT_LOGGED_IN}
        assert response.headers["Cache-Control"] == "no-store"


def test_a_service_on_a_server_does_not_say_it_is_on_your_network(engine: Engine) -> None:
    login = Login(parse_hash(PASSWORD_HASH), None, behind_proxy=True, clock=lambda: NOW)
    client = network_client(engine, login)

    refused = client.get("/api/bets")

    assert (refused.status_code, refused.json()) == (401, {"detail": NOT_LOGGED_IN_ON_SERVER})
    assert "on a server" in NOT_LOGGED_IN_ON_SERVER
    assert "network" not in NOT_LOGGED_IN_ON_SERVER
    assert "computer" not in NOT_LOGGED_IN_ON_SERVER
    # A login that has run out is said the same way wherever the service is.
    client.cookies.set(COOKIE, "made-up-token")
    run_out = client.get("/api/bets")
    assert run_out.json() == {"detail": RUN_OUT}


def test_the_notice_and_the_app_itself_load_without_a_session(
    engine: Engine, tmp_path: Path
) -> None:
    web_dir = tmp_path / "dist"
    web_dir.mkdir()
    (web_dir / "index.html").write_text("<!doctype html><title>Made-up app</title>")
    client = network_client(engine, web_dir=web_dir)

    assert client.get("/api/notice").is_success
    assert "Made-up app" in client.get("/").text


def test_logging_in_sets_a_cookie_only_the_app_sends_over_https(engine: Engine) -> None:
    client = network_client(engine)

    response = log_in(client)

    assert response.status_code == 200
    assert response.json() == {
        "text": (
            "Logged in on this device until Sat Jan 16 2027, 7:00 AM EST. A login lasts 30 days."
        )
    }
    cookie = response.headers["set-cookie"]
    assert cookie.startswith(f"{COOKIE}=")
    for part in ("HttpOnly", "Max-Age=2592000", "Path=/", "SameSite=strict", "Secure"):
        assert part in cookie
    assert "Domain" not in cookie
    assert PASSWORD not in response.text
    # The pages answer now.
    assert client.get("/api/overview").is_success
    settings = client.get("/api/settings").json()
    assert settings["login_required"] is True
    assert settings["login"] == response.json()["text"]


def test_a_wrong_password_sets_no_cookie(engine: Engine) -> None:
    client = network_client(engine)

    response = log_in(client, OTHER_PASSWORD)

    assert (response.status_code, response.json()) == (401, {"detail": WRONG})
    assert "set-cookie" not in response.headers
    assert client.get("/api/overview").status_code == 401


def test_a_login_from_outside_the_app_is_refused_unchecked(engine: Engine, clock: Clock) -> None:
    client = network_client(engine, login_at(clock))

    for _ in range(FREE_TRIES + 1):
        response = client.post("/api/login", json={"password": OTHER_PASSWORD})
        assert (response.status_code, response.json()) == (403, {"detail": NOT_FROM_APP})

    # None of those counted as a wrong password, so no wait has begun.
    assert log_in(client).is_success


def test_a_password_too_long_to_be_one_is_refused(engine: Engine) -> None:
    client = network_client(engine)

    assert log_in(client, "x" * 1025).status_code == 422


def test_too_many_wrong_passwords_make_the_next_try_wait(engine: Engine, clock: Clock) -> None:
    client = network_client(engine, login_at(clock))
    for _ in range(FREE_TRIES + 1):
        assert log_in(client, OTHER_PASSWORD).status_code == 401

    response = log_in(client)

    assert response.status_code == 429
    assert response.headers["Retry-After"] == "1"
    assert response.json() == {
        "detail": "Too many wrong passwords in a row. Try again in 1 second."
    }
    clock.now += timedelta(seconds=1)
    assert log_in(client).is_success


def test_a_session_that_has_run_out_logs_in_again(engine: Engine, clock: Clock) -> None:
    client = network_client(engine, login_at(clock))
    assert log_in(client).is_success

    clock.now += SESSION_LENGTH

    response = client.get("/api/overview")
    assert (response.status_code, response.json()) == (401, {"detail": RUN_OUT})


def test_logging_out_ends_the_session_even_for_a_copy_of_its_cookie(engine: Engine) -> None:
    client = network_client(engine)
    assert log_in(client).is_success
    token = client.cookies[COOKIE]

    response = client.post("/api/logout", headers=FROM_APP)

    assert (response.status_code, response.json()) == (200, {"text": LOGGED_OUT})
    assert response.headers["set-cookie"].startswith(f'{COOKIE}="";')
    copy = TestClient(client.app, base_url=ON_NETWORK, cookies={COOKIE: token})
    response = copy.get("/api/overview")
    assert (response.status_code, response.json()) == (401, {"detail": RUN_OUT})


def test_logging_out_from_outside_the_app_is_refused(engine: Engine) -> None:
    client = network_client(engine)
    assert log_in(client).is_success

    response = client.post("/api/logout")

    assert (response.status_code, response.json()) == (403, {"detail": NOT_FROM_APP})
    assert client.get("/api/overview").is_success


def test_a_service_on_this_machine_takes_no_login(engine: Engine) -> None:
    client = TestClient(create_app(engine), base_url="http://localhost")

    assert client.get("/api/overview").is_success
    assert log_in(client).status_code == 404
