"""The login a service on a network asks for: the hash, the throttle and the sessions.

Every password here is made up, and every hash but one is made at the least cost read, so
the tests run fast.
"""

import logging
import re
import sqlite3
import unicodedata
from collections.abc import Callable, Collection, Iterator
from contextlib import closing, contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from sportstools.api import login as logins
from sportstools.api.app import NOT_FROM_APP, OPEN_PATHS, create_app
from sportstools.api.engine import Engine
from sportstools.api.login import (
    COOKIE,
    COST,
    FREE_TRIES,
    LEAST_COST,
    LOGGED_OUT,
    LOGGED_OUT_NOT_DELETED,
    LONGEST_WAIT,
    NOT_LOGGED_IN,
    NOT_LOGGED_IN_ON_SERVER,
    NOT_SAVED,
    RETRY_AFTER,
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
from sportstools.store import FILE_NAME, Store, StoreError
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


@pytest.fixture
def hasty(store: Store) -> Store:
    """The same store for a service that does not wait for another process with it."""
    return Store(store.path, patience=0)


@contextmanager
def busy(store: Store, lock: str = "IMMEDIATE") -> Iterator[None]:
    """While another process writes to the store, which can then be read but not changed.
    With an EXCLUSIVE lock it cannot be read either."""
    with closing(sqlite3.connect(store.path)) as connection:
        connection.execute(f"BEGIN {lock}")
        yield


def rows(store: Store) -> int:
    """How many sessions the store holds."""
    with closing(sqlite3.connect(store.path)) as connection:
        return int(connection.execute("SELECT COUNT(*) FROM sessions").fetchone()[0])


class NoDeletes(Store):
    """A store whose deletes fail until it is mended, and which notes how many sessions each
    was to delete."""

    def __init__(self, path: Path) -> None:
        super().__init__(path)
        self.tries: list[int] = []
        self.mended = False

    def end_sessions(self, tokens: Collection[str]) -> None:
        self.tries.append(len(tokens))
        if not self.mended:
            raise StoreError("made-up failure")
        super().end_sessions(tokens)


class SlowDeletes(Store):
    """A store that does something else while a delete waits."""

    def __init__(self, path: Path, meanwhile: Callable[[], None]) -> None:
        super().__init__(path)
        self._meanwhile = meanwhile

    def end_sessions(self, tokens: Collection[str]) -> None:
        self._meanwhile()
        super().end_sessions(tokens)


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
    token, expires = login.log_in(PASSWORD)

    said = login.until(token, expires)

    assert said == (
        "Logged in on this device until Sat Jan 16 2027, 7:00 AM EST. A login lasts 30 days."
    )


def test_a_login_lasts_thirty_days_across_a_clock_change(clock: Clock, store: Store) -> None:
    # The clocks go back on 1 November 2026, so the end is an hour earlier by the clock.
    clock.now = datetime(2026, 10, 20, 16, tzinfo=UTC)
    login = login_at(clock, store)

    token, expires = login.log_in(PASSWORD)
    said = login.until(token, expires)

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

    said = login.log_out(token)

    assert said == LOGGED_OUT
    assert login.session(token) is None
    assert login_at(clock, store).session(token) is None


def test_a_session_whose_row_cannot_be_deleted_is_over_and_deleted_later(
    clock: Clock, hasty: Store, caplog: pytest.LogCaptureFixture
) -> None:
    login = login_at(clock, hasty)
    token, _ = login.log_in(PASSWORD)

    with busy(hasty), caplog.at_level(logging.WARNING):
        said = login.log_out(token)
        while_busy = login.session(token)
    at_once = login.session(token)
    left = rows(hasty)
    clock.now += RETRY_AFTER
    later = login.session(token)

    assert said == LOGGED_OUT_NOT_DELETED
    assert (while_busy, at_once, later) == (None, None, None)
    assert (left, rows(hasty)) == (1, 0)
    logged = [record.getMessage() for record in caplog.records]
    assert len(logged) == 1
    assert logged[0].startswith("Ended sessions could not be deleted")
    assert token not in logged[0]


def test_a_request_of_another_device_tries_the_delete_again(clock: Clock, hasty: Store) -> None:
    login = login_at(clock, hasty)
    phone, _ = login.log_in(PASSWORD)
    laptop, expires = login.log_in(PASSWORD)
    with busy(hasty):
        login.log_out(phone)

    clock.now += RETRY_AFTER
    open_still = login.session(laptop)

    assert open_still == expires
    # The phone's row is gone, so its session is over for the next run of the service too.
    after = login_at(clock, hasty)
    found = [after.session(phone), after.session(laptop)]
    assert found == [None, expires]


def test_the_browser_that_logged_out_tries_the_delete_again(
    engine: Engine, clock: Clock, hasty: Store
) -> None:
    client = network_client(engine, login_at(clock, hasty))
    log_in(client)
    with busy(hasty):
        client.post("/api/logout", headers=FROM_APP)
    left = rows(hasty)

    clock.now += RETRY_AFTER
    response = client.get("/api/overview")

    # It sent no cookie, which it dropped when it logged out.
    assert (response.status_code, response.json()) == (401, {"detail": NOT_LOGGED_IN})
    assert (left, rows(hasty)) == (1, 0)


def test_a_service_that_stops_tries_the_delete_again(
    engine: Engine, clock: Clock, hasty: Store
) -> None:
    login = login_at(clock, hasty)
    phone, _ = login.log_in(PASSWORD)
    laptop, expires = login.log_in(PASSWORD)

    with network_client(engine, login):
        with busy(hasty):
            login.log_out(phone)
        left = rows(hasty)

    assert (left, rows(hasty)) == (2, 1)
    after = login_at(clock, hasty)
    found = [after.session(phone), after.session(laptop)]
    assert found == [None, expires]


def test_the_next_login_tries_the_delete_again_at_once(clock: Clock, hasty: Store) -> None:
    login = login_at(clock, hasty)
    old, _ = login.log_in(PASSWORD)
    with busy(hasty):
        login.log_out(old)

    new, expires = login.log_in(PASSWORD)

    after = login_at(clock, hasty)
    found = [after.session(old), after.session(new)]
    assert found == [None, expires]


def test_a_service_stopped_before_the_delete_works_takes_the_session_again(
    clock: Clock, hasty: Store
) -> None:
    login = login_at(clock, hasty)
    token, expires = login.log_in(PASSWORD)
    with busy(hasty):
        said = login.log_out(token)
        login.stop()

    again = login_at(clock, hasty).session(token)
    other = login_at(clock, hasty, hash_password(OTHER_PASSWORD, cost=LEAST_COST))
    with_a_new_password = other.session(token)

    # This is what the answer warns of, and a new password is the way out it names.
    assert "once it starts" in said
    assert "set a new password with `sportstools password`" in said
    assert (again, with_a_new_password) == (expires, None)


def test_a_request_while_the_delete_waits_does_not_open_the_session_again(
    clock: Clock, store: Store
) -> None:
    seen: list[datetime | None] = []
    slow = SlowDeletes(store.path, lambda: seen.append(login.session(token)))
    login = login_at(clock, slow)
    token, _ = login.log_in(PASSWORD)

    said = login.log_out(token)
    seen.append(login.session(token))

    assert said == LOGGED_OUT
    assert seen == [None, None]


@pytest.mark.parametrize("deleted", [False, True])
def test_a_session_that_ends_while_its_row_is_read_stays_over(
    clock: Clock, store: Store, monkeypatch: pytest.MonkeyPatch, deleted: bool
) -> None:
    token, _ = login_at(clock, store).log_in(PASSWORD)
    # A later run of the service, which has to read the row.
    later = NoDeletes(store.path)
    later.mended = deleted
    login = login_at(clock, later)
    read = later.find_session

    def find_session(hashed: str, salt: str, now: datetime) -> datetime | None:
        expires = read(hashed, salt, now)
        login.log_out(token)
        return expires

    monkeypatch.setattr(later, "find_session", find_session)

    found = [login.session(token), login.session(token)]
    monkeypatch.undo()
    # The next try forgets the session if its row is gone, and there is then no other.
    for _ in range(2):
        clock.now += RETRY_AFTER
        found.append(login.session(token))

    assert found == [None] * 4
    assert later.tries == ([1, 1] if deleted else [1, 1, 1])
    assert rows(store) == (0 if deleted else 1)


def test_a_session_that_ended_is_refused_without_reading_its_row(
    clock: Clock, store: Store, monkeypatch: pytest.MonkeyPatch
) -> None:
    failing = NoDeletes(store.path)
    login = login_at(clock, failing)
    token, _ = login.log_in(PASSWORD)
    login.log_out(token)
    reads: list[str] = []

    def find_session(hashed: str, _salt: str, _now: datetime) -> datetime | None:
        reads.append(hashed)
        return None

    monkeypatch.setattr(failing, "find_session", find_session)

    found = login.session(token)

    assert found is None
    # So the request does not wait on a busy store.
    assert reads == []


def test_requests_do_not_wait_with_the_one_that_tries_the_delete_again(
    clock: Clock, store: Store
) -> None:
    tries: list[datetime] = []

    def another_request() -> None:
        tries.append(clock.now)
        # No more than a few, should each of them make a try of its own.
        if len(tries) < 5:
            login.session(other)
        raise StoreError("made-up failure")

    login = login_at(clock, SlowDeletes(store.path, another_request))
    ended, _ = login.log_in(PASSWORD)
    other, _ = login.log_in(PASSWORD)
    login.log_out(ended)
    logged_out = clock.now

    clock.now += RETRY_AFTER
    login.session(other)

    assert tries == [logged_out, clock.now]


def test_requests_that_come_together_make_one_try_between_them(
    clock: Clock, store: Store, monkeypatch: pytest.MonkeyPatch
) -> None:
    failing = NoDeletes(store.path)
    login = login_at(clock, failing)
    ended, _ = login.log_in(PASSWORD)
    other, expires = login.log_in(PASSWORD)
    login.log_out(ended)
    delete_ended = logins.Sessions.delete_ended
    found: list[datetime | None] = []

    def after_another_request(sessions: logins.Sessions, now: datetime, *more: str) -> bool:
        # The other request comes when this one is to make the try and has not begun it.
        if not found:
            found.append(None)
            found[0] = login.session(other)
        return delete_ended(sessions, now, *more)

    monkeypatch.setattr(logins.Sessions, "delete_ended", after_another_request)

    clock.now += RETRY_AFTER
    found.append(login.session(other))

    assert found == [expires, expires]
    # One as the session ended, and one for the two requests.
    assert len(failing.tries) == 2


def test_a_delete_that_fails_is_tried_again_once_a_minute(clock: Clock, store: Store) -> None:
    failing = NoDeletes(store.path)
    login = login_at(clock, failing)
    ended, _ = login.log_in(PASSWORD)
    other, _ = login.log_in(PASSWORD)
    login.log_out(ended)
    tries = [len(failing.tries)]

    for wait in (timedelta(0), RETRY_AFTER, timedelta(0), RETRY_AFTER):
        clock.now += wait
        login.session(other)
        tries.append(len(failing.tries))

    assert tries == [1, 1, 2, 2, 3]


def test_a_session_is_forgotten_once_its_row_is_deleted(clock: Clock, store: Store) -> None:
    failing = NoDeletes(store.path)
    login = login_at(clock, failing)
    tokens = [login.log_in(PASSWORD)[0] for _ in range(3)]
    said = [login.log_out(tokens[0])]
    failing.mended = True

    # The second logout deletes the first one's row too, and the third only its own.
    said += [login.log_out(token) for token in tokens[1:]]

    assert said == [LOGGED_OUT_NOT_DELETED, LOGGED_OUT, LOGGED_OUT]
    assert failing.tries == [1, 2, 1]
    assert rows(store) == 0


def test_made_up_cookies_do_not_fill_the_memory(
    clock: Clock, store: Store, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(logins, "MOST_UNSEEN", 3)
    failing = NoDeletes(store.path)
    login = login_at(clock, failing)
    token, _ = login.log_in(PASSWORD)

    for number in range(10):
        login.log_out(f"made-up-token-{number}")
    login.log_out(token)
    found = login.session(token)

    # Each try has the one just ended too. The real session is remembered all the same.
    assert failing.tries == [1, 2, 3, 4, 4, 4, 4, 4, 4, 4, 4]
    assert found is None


def test_a_session_only_the_store_knows_is_over_among_many_made_up_cookies(
    clock: Clock, store: Store, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(logins, "MOST_UNSEEN", 3)
    token, _ = login_at(clock, store).log_in(PASSWORD)
    # A later run of the service, which has not seen the session when it ends.
    login = login_at(clock, NoDeletes(store.path))
    for number in range(3):
        login.log_out(f"made-up-token-{number}")

    said = login.log_out(token)
    found = login.session(token)

    assert said == LOGGED_OUT_NOT_DELETED
    assert found is None


def test_a_session_the_store_did_not_take_says_when_it_ends(clock: Clock, hasty: Store) -> None:
    login = login_at(clock, hasty)
    kept, expires = login.log_in(PASSWORD)
    with busy(hasty):
        unsaved, _ = login.log_in(PASSWORD)
        said = login.until(unsaved, expires)
        # It has no row, so there is nothing to delete and nothing to warn of.
        after = login_at(clock, hasty).session(unsaved)
        logged_out = login.log_out(unsaved)
        found = login.session(unsaved)
    said_of_kept = login.until(kept, expires)

    assert said == f"{said_of_kept} {NOT_SAVED}"
    assert logged_out == LOGGED_OUT
    assert (after, found) == (None, None)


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


def test_logging_out_says_so_when_the_session_could_not_be_deleted(
    engine: Engine, clock: Clock, hasty: Store
) -> None:
    client = network_client(engine, login_at(clock, hasty))
    assert log_in(client).is_success
    token = client.cookies[COOKIE]

    with busy(hasty):
        response = client.post("/api/logout", headers=FROM_APP)

    assert (response.status_code, response.json()) == (200, {"text": LOGGED_OUT_NOT_DELETED})
    # The browser drops the cookie all the same, and a copy of it is refused.
    assert response.headers["set-cookie"].startswith(f'{COOKIE}="";')
    copy = TestClient(client.app, base_url=ON_NETWORK, cookies={COOKIE: token})
    response = copy.get("/api/overview")
    assert (response.status_code, response.json()) == (401, {"detail": RUN_OUT})


def test_a_login_the_service_cannot_look_up_is_not_said_to_be_over(
    engine: Engine, clock: Clock, hasty: Store
) -> None:
    token, _ = login_at(clock, hasty).log_in(PASSWORD)
    client = network_client(engine, login_at(clock, hasty))
    client.cookies.set(COOKIE, token)

    with busy(hasty, "EXCLUSIVE"):
        refused = client.get("/api/overview")
    after = client.get("/api/overview")

    assert refused.status_code == 401
    assert "or the service could not look it up" in refused.json()["detail"]
    assert after.is_success


def test_the_settings_page_says_when_the_login_could_not_be_saved(
    engine: Engine, clock: Clock, hasty: Store
) -> None:
    client = network_client(engine, login_at(clock, hasty))
    assert log_in(client).is_success
    with busy(hasty):
        response = log_in(client)

    said = response.json()["text"]
    assert response.is_success
    assert said.endswith(NOT_SAVED)
    settings = client.get("/api/settings").json()
    assert settings["login"] == said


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
