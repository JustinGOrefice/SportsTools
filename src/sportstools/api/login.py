"""The login the service asks for when it listens beyond this computer.

There is one user, the owner, with one password. Only a slow hash of it is kept, in
`.env`, where `sportstools password` writes it. The password itself is never stored,
logged or sent back.

Logging in gives the device a session: a random token in a cookie that the page's
scripts cannot read, sent only over https and only with the app's own requests. The
service keeps a hash of each token, with when it runs out, in the store. That way the
installed app stays logged in when the service starts again. Changing the password ends
every session, since each one is kept with the salt of the password it was opened with.

When the store cannot be used, the service says what that changes: a login it could not
keep ends when the service stops, and one it could not delete at logout is refused until
the delete works or the service stops.

Wrong passwords are slowed down. After a few in a row, each one makes the next try wait
twice as long, up to a limit, so a device on the network cannot guess quickly. Tries are
checked one at a time, so it cannot guess many at once either.
"""

import base64
import binascii
import hashlib
import hmac
import logging
import math
import secrets
import threading
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta

from sportstools.clock import current_time
from sportstools.config import PASSWORD_HASH
from sportstools.promos.models import PENNSYLVANIA
from sportstools.promos.report import when
from sportstools.store import Store, StoreError

logger = logging.getLogger(__name__)

# The cookie that carries the session. The __Host- prefix makes the browser keep it only
# when it was set over https, for the whole site and for this host alone.
COOKIE = "__Host-sportstools-session"

# How long a login lasts on a device.
SESSION_LENGTH = timedelta(days=30)

# The fewest and the most characters a password may have. `sportstools password` takes
# no other, and the login checks nothing longer.
FEWEST_CHARACTERS = 12
MOST_CHARACTERS = 1024

# How the hash is made: scrypt with N = 2**17, r = 8 and p = 1, which OWASP's password
# storage advice gives as the least for scrypt. A check takes about half a second and
# 128 MiB on the computer this was written on.
SCHEME = "scrypt"
COST = 17
BLOCK_SIZE = 8
PARALLEL = 1
SALT_BYTES = 16
KEY_BYTES = 32

# The bounds of a hash this file reads. They keep a hash edited by hand from asking for
# more memory than a check should take: 2**18 with r = 8 is 256 MiB.
LEAST_COST, MOST_COST = 10, 18
MOST_BLOCK_SIZE = 8
MOST_PARALLEL = 4

# Wrong passwords that cost nothing, for typing mistakes. Each one after them makes the
# next try wait twice as long as the one before, from a second up to a quarter of an hour.
FREE_TRIES = 5
FIRST_WAIT = timedelta(seconds=1)
LONGEST_WAIT = timedelta(minutes=15)

# How long after a delete that failed the next request tries it again, whether or not it has
# a session. A try can wait some seconds on a busy store, so not every request makes one.
RETRY_AFTER = timedelta(minutes=1)

# With this many ended sessions remembered, one that this run of the service never saw open
# is added only if the store has it. Logging out needs no session, so this keeps the memory
# small whatever cookies come while the store cannot be changed.
MOST_UNSEEN = 1000

NOT_LOGGED_IN = (
    "This service is on your network, so it asks for a password. Log in with the one set "
    "with `sportstools password` on the computer it runs on."
)
# The same behind a proxy, where the service is on a server and not on the owner's network.
NOT_LOGGED_IN_ON_SERVER = (
    "This service is on a server, so it asks for a password. Log in with the one set with "
    "`sportstools password`, whose hash is in the server's settings."
)
RUN_OUT = (
    "Your login on this device has run out or was ended, or the service could not look it "
    "up. Log in again."
)
WRONG = "That is not the password set for this service."
LOGGED_OUT = "Logged out on this device."
# The same when the session's row could not be deleted from the store.
LOGGED_OUT_NOT_DELETED = (
    f"{LOGGED_OUT} The service could not delete this login from its file, though. It "
    "refuses the login while it runs and tries the delete again, but if it stops before "
    "that works, a copy of the login's cookie works again once it starts. If someone else "
    "may have a copy, set a new password with `sportstools password` and start the service "
    "again, which ends every login."
)
# What the settings page adds about a session the store did not take.
NOT_SAVED = (
    "The service could not save this one in its file, though, so it also ends when the "
    "service stops."
)
NO_LOGIN = "The service listens on this computer only, so it asks for no password."

BAD_HASH = (
    f"{PASSWORD_HASH} is not a hash `sportstools password` wrote. Run `sportstools password` "
    "to set the password again."
)


class LoginError(Exception):
    """The password's hash in the settings cannot be used."""


class RefusedError(Exception):
    """A try to log in that was refused, with the HTTP status that says why."""

    status = 401
    # How many seconds to wait before trying again, when there is a wait.
    retry_after: int | None = None


class WrongPasswordError(RefusedError):
    """A try with a password that is not the one set."""


class TooManyTriesError(RefusedError):
    """A try made before the wait after too many wrong passwords is over."""

    status = 429

    def __init__(self, wait: timedelta) -> None:
        # Whole seconds, rounded up, so a try made when it says is never early.
        self.retry_after = max(1, math.ceil(wait.total_seconds()))
        unit = "second" if self.retry_after == 1 else "seconds"
        super().__init__(
            f"Too many wrong passwords in a row. Try again in {self.retry_after} {unit}."
        )


def _encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")


def _decode(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _normal(password: str) -> bytes:
    """The password as bytes, with letters a phone and a computer may type differently,
    such as an accented letter, made the same."""
    return unicodedata.normalize("NFKC", password).encode("utf-8")


def _derive(password: str, cost: int, block_size: int, parallel: int, salt: bytes) -> bytes:
    """The key scrypt makes from a password with this salt and these costs."""
    n = 1 << cost
    return hashlib.scrypt(
        _normal(password),
        salt=salt,
        n=n,
        r=block_size,
        p=parallel,
        # Twice what the costs need, so the check never fails for want of memory.
        maxmem=2 * 128 * block_size * (n + parallel),
        dklen=KEY_BYTES,
    )


@dataclass(frozen=True)
class PasswordHash:
    """A password's scrypt hash, with the salt and the costs it was made with."""

    cost: int
    block_size: int
    parallel: int
    salt: bytes
    key: bytes

    def __str__(self) -> str:
        """The hash as `.env` holds it: no character a shell or an env file treats as special."""
        parts = (SCHEME, self.cost, self.block_size, self.parallel)
        return ":".join([*map(str, parts), _encode(self.salt), _encode(self.key)])

    def matches(self, password: str) -> bool:
        """Whether a password is the one hashed, compared in constant time."""
        key = _derive(password, self.cost, self.block_size, self.parallel, self.salt)
        return hmac.compare_digest(key, self.key)


def hash_password(password: str, *, cost: int = COST) -> str:
    """A new hash of a password, with a salt of its own, as `.env` holds it."""
    salt = secrets.token_bytes(SALT_BYTES)
    key = _derive(password, cost, BLOCK_SIZE, PARALLEL, salt)
    return str(PasswordHash(cost, BLOCK_SIZE, PARALLEL, salt, key))


def parse_hash(text: str) -> PasswordHash:
    """The hash `.env` holds. A text that is not one raises LoginError."""
    parts = text.strip().split(":")
    if len(parts) != 6 or parts[0] != SCHEME:  # noqa: PLR2004 - the six parts of the hash
        raise LoginError(BAD_HASH)
    try:
        cost, block_size, parallel = (int(part) for part in parts[1:4])
        salt, key = _decode(parts[4]), _decode(parts[5])
    except (ValueError, binascii.Error) as error:
        raise LoginError(BAD_HASH) from error
    if not (
        LEAST_COST <= cost <= MOST_COST
        and 1 <= block_size <= MOST_BLOCK_SIZE
        and 1 <= parallel <= MOST_PARALLEL
        and len(salt) >= SALT_BYTES
        and len(key) == KEY_BYTES
    ):
        raise LoginError(BAD_HASH)
    return PasswordHash(cost, block_size, parallel, salt, key)


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class Throttle:
    """Counts wrong passwords in a row, and how long the next try must wait."""

    def __init__(self) -> None:
        self.wrong = 0
        self.until: datetime | None = None

    def wait(self, now: datetime) -> timedelta | None:
        """How long until a try is taken, or None if one is taken now."""
        if self.until is None or now >= self.until:
            return None
        return self.until - now

    def failed(self, now: datetime) -> None:
        self.wrong += 1
        past = self.wrong - FREE_TRIES
        if past > 0:
            # Capped before the power is taken, so a long run of tries cannot overflow it.
            doublings = min(past - 1, 20)
            self.until = now + min(FIRST_WAIT * 2**doublings, LONGEST_WAIT)

    def succeeded(self) -> None:
        self.wrong = 0
        self.until = None


class Sessions:
    """The sessions open now, kept in the store when there is one.

    Each one is known by a hash of its token. This run of the service remembers those it
    has seen, so the store is read once per session, not once per request. A store that
    cannot be used is a warning: the sessions then last until the service stops. One that
    ends while its row cannot be deleted is remembered by the same hash and refused, and
    the delete is tried again until it works, the last time as the service stops.
    """

    def __init__(self, store: Store | None, stored: PasswordHash) -> None:
        self._store = store
        # Stands for the password: every `sportstools password` makes a new salt, so a
        # session opened with another password is not found. A salt is no secret: without
        # the key, which stays in `.env`, it lets no one check a guess.
        self._salt = _encode(stored.salt)
        self._known: dict[str, datetime] = {}
        # Those open now that the store did not take, so they end when the service stops.
        self._unsaved: set[str] = set()
        # Those that ended, until their rows are gone from the store.
        self._ended: set[str] = set()
        # When retry() tries to delete those rows again. None with none left to delete.
        self._retry_at: datetime | None = None
        # Those whose rows are being read now, once for each request that reads one.
        self._reading: list[str] = []
        self._lock = threading.Lock()

    def start(self, now: datetime) -> tuple[str, datetime]:
        """A new session's token, and when it runs out."""
        token = secrets.token_urlsafe(32)
        hashed = _digest(token)
        expires = now + SESSION_LENGTH
        with self._lock:
            self._known[hashed] = expires
        if self._keep(
            lambda store: store.save_session(hashed, self._salt, expires, now),
            "The sessions could not be kept, so they last until the service stops",
        ):
            # The store works now, so there is no need to wait for the next try.
            self.delete_ended(now)
        else:
            with self._lock:
                self._unsaved.add(hashed)
        return token, expires

    def saved(self, token: str) -> bool:
        """Whether an open session outlasts this run of the service."""
        with self._lock:
            return _digest(token) not in self._unsaved

    def find(self, token: str, now: datetime) -> datetime | None:
        """When the session with this token runs out, or None if it is not open now."""
        hashed = _digest(token)
        with self._lock:
            # Its row may still be there, and reading it could wait on a busy store.
            if hashed in self._ended:
                return None
            expires = self._known.get(hashed)
        if expires is None and self._store is not None:
            expires = self._read(self._store, hashed, now)
        if expires is None or expires <= now:
            return None
        return expires

    def end(self, token: str, now: datetime) -> bool:
        """End a session. False if its row could not be deleted, so that only this run of
        the service knows that it ended."""
        hashed = _digest(token)
        with self._lock:
            full = len(self._ended) >= MOST_UNSEEN
        if full:
            # One the store has is then among those seen, so it is remembered all the same.
            self.find(token, now)
        with self._lock:
            seen = self._known.pop(hashed, None) is not None
            if hashed in self._unsaved:
                # The store never took it, so there is no row to delete.
                self._unsaved.remove(hashed)
                return True
            # Before the delete, which can wait on a busy store: a request that came
            # meanwhile would read the row and take the session as open again.
            if seen or len(self._ended) < MOST_UNSEEN:
                self._ended.add(hashed)
        return self.delete_ended(now, hashed)

    def retry(self, now: datetime) -> None:
        """Try again to delete the rows of the sessions that ended, when a try failed and the
        last one was RETRY_AFTER ago or more."""
        with self._lock:
            if self._retry_at is None or now < self._retry_at:
                return
            # Set as it is read, so that of the requests that come together only one waits
            # on the store.
            self._retry_at = now + RETRY_AFTER
        self.delete_ended(now)

    def delete_ended(self, now: datetime, *more: str) -> bool:
        """Delete the rows of the sessions that ended, and of `more`, and forget them. False
        if the store could not be used, and retry() then tries again later."""
        with self._lock:
            ended = self._ended.union(more)
            if not ended:
                return True
            # Set before the try, so that other requests do not wait on the store with it.
            self._retry_at = now + RETRY_AFTER
        if not self._keep(
            lambda store: store.end_sessions(ended),
            "Ended sessions could not be deleted, so they are refused until the service "
            "stops and the delete is tried again",
        ):
            return False
        with self._lock:
            # A request that is reading one's row may have it from before the delete, so that
            # one is refused until the next try.
            self._ended -= ended.difference(self._reading)
            if not self._ended:
                self._retry_at = None
        return True

    def _read(self, store: Store, hashed: str, now: datetime) -> datetime | None:
        """When a session runs out, from its row, and remember it as open. None if it has no
        row, if the store could not be read, or if it ended while the row was read."""
        expires = None
        with self._lock:
            self._reading.append(hashed)
        try:
            expires = store.find_session(hashed, self._salt, now)
        except StoreError as error:
            logger.warning("The sessions could not be read: %s", error)
        with self._lock:
            self._reading.remove(hashed)
            if hashed in self._ended:
                return None
            if expires is not None:
                self._known[hashed] = expires
        return expires

    def _keep(self, change: Callable[[Store], None], otherwise: str) -> bool:
        """Make a change to the store, when there is one. False if it could not be used, with
        a warning that says what holds `otherwise`."""
        if self._store is None:
            return True
        try:
            change(self._store)
        except StoreError as error:
            logger.warning("%s: %s", otherwise, error)
            return False
        return True


class Login:
    """The password check and the sessions of a service that listens on a network, or that
    answers a proxy in front of it (`behind_proxy`)."""

    def __init__(
        self,
        password: PasswordHash,
        store: Store | None,
        *,
        behind_proxy: bool = False,
        clock: Callable[[], datetime] = current_time,
    ) -> None:
        # What the login page says to a device that has not logged in.
        self.not_logged_in = NOT_LOGGED_IN_ON_SERVER if behind_proxy else NOT_LOGGED_IN
        self._password = password
        self._sessions = Sessions(store, password)
        self._throttle = Throttle()
        # One try at a time, so many sent at once wait their turn and count one by one.
        self._trying = threading.Lock()
        self._clock = clock

    def log_in(self, password: str) -> tuple[str, datetime]:
        """A new session's token and when it runs out, for the right password.

        A wrong one raises WrongPasswordError, and a try during the wait after too many
        raises TooManyTriesError without being checked.
        """
        with self._trying:
            now = self._clock()
            wait = self._throttle.wait(now)
            if wait is not None:
                raise TooManyTriesError(wait)
            if not self._password.matches(password):
                # The wait runs from the end of the check, which takes a while itself.
                self._throttle.failed(self._clock())
                raise WrongPasswordError(WRONG)
            self._throttle.succeeded()
        return self._sessions.start(now)

    def session(self, token: str | None) -> datetime | None:
        """When the session with this token runs out, or None if it is not open now."""
        now = self._clock()
        # Before the token is looked at: a browser that logged out sends none.
        self._sessions.retry(now)
        return self._sessions.find(token, now) if token else None

    def log_out(self, token: str | None) -> str:
        """End the session with this token, and what the login page then says."""
        if not token or self._sessions.end(token, self._clock()):
            return LOGGED_OUT
        return LOGGED_OUT_NOT_DELETED

    def stop(self) -> None:
        """Try once more to delete the rows of the sessions that ended, as the service stops:
        the next run does not know that they did."""
        self._sessions.delete_ended(self._clock())

    def until(self, token: str, expires: datetime) -> str:
        """What the settings page says about the session with this token, open until
        `expires`, in Eastern time."""
        last = when(expires, PENNSYLVANIA, self._clock())
        days = SESSION_LENGTH.days
        said = f"Logged in on this device until {last}. A login lasts {days} days."
        return said if self._sessions.saved(token) else f"{said} {NOT_SAVED}"
