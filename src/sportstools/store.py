"""What the tool keeps between runs, in one SQLite file in the user's data directory.

So far that is the results of the backtests that were run, so the web app can show the
latest without running one, the web app's login sessions, the devices that turned its
notifications on, and which weekly digests and lineup alerts were sent, which devices
were sent a week's lineup alerts with no game, which digests and lineup notifications a
device's push service could not take, since when one has refused them, when the last device
was dropped because its push service said that they had ended there, or because nothing could
be sent to it, which backups and watches were reported as needing a look, so that a watch
started again sends none twice and forgets no device it owes one, and which forms logged a
bet, so that one sent again logs no second bet.
The backtests are totals built from nflverse's public results. A run with `--league` names
that league in its scoring line, which is why the file lives outside the repository, like the
cache, and is never committed. A session is kept as a hash of its token, which cannot be
turned back into the token, so the file never holds what would let someone in. A device's
subscription is no use without the service's key, which is kept in `.env` and not here.
A form is kept as a hash too, with its bet's number in the log and a hash of the bet, and the
hashes tell nothing of the bet.

The store is optional. A file that cannot be opened or written is a warning and not a
failure, so a broken store never fails a command.
"""

import logging
import sqlite3
from collections.abc import Collection, Iterator
from contextlib import closing, contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

from sportstools.clock import EASTERN
from sportstools.config import Settings
from sportstools.push.webpush import Subscription, device_name

logger = logging.getLogger(__name__)

FILE_NAME = "sportstools.sqlite3"

# The layout of the file. A file with a later one was written by a newer version of the
# tool, and is left alone. Version 2 added the sessions, 3 the devices, and 4 the
# notifications sent once.
SCHEMA_VERSION = 4

# How many backtest runs are kept. Older ones are dropped as new ones are saved.
KEPT_RUNS = 20

# How long a form that logged a bet is kept at least, and how many are. A form is sent again
# within moments by a browser, or by its owner once the service is back. Those past either
# are dropped as the next one is saved.
FORMS_KEPT_FOR = timedelta(days=1)
KEPT_FORMS = 100

# How long a call waits for another process to be done with the file, in seconds, before it
# fails: the default of Python's sqlite3.
PATIENCE = 5.0

# What the tag begins with that a device is kept by while its push service refuses what it
# is sent, as in `push-refused-3f2a9c41d07e5b68`. No other prefix read here matches it: the
# waits' tags begin with `push-wait-`, the lineup alerts' with `lineup-`, the digest's with
# `digest-` and an outage's with `service-down-`.
REFUSED = "push-refused-"

# The tag that keeps when the last device with notifications on was dropped, once its push
# service said that its subscription had ended. It is one tag, read in full, and none of the
# prefixes named above begins it.
DROPPED = "push-last-dropped"
# The tag that keeps it in place of that one when the device was dropped since the address or a
# key kept for it could not be used.
UNUSABLE = "push-last-unusable"

# Each statement makes a table only where it is missing, so a file of an earlier version
# gains the tables it lacks and keeps what it holds.
_SCHEMA = (
    """
    CREATE TABLE IF NOT EXISTS backtest_runs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        generated TEXT NOT NULL,
        source TEXT NOT NULL,
        payload TEXT NOT NULL
    )
    """,
    # `token` is a hash of the session's token, `salt` is the salt of the password's hash it
    # was opened with, and `expires` is when it runs out, in seconds since 1970 (UTC).
    """
    CREATE TABLE IF NOT EXISTS sessions (
        token TEXT PRIMARY KEY,
        salt TEXT NOT NULL,
        expires INTEGER NOT NULL
    )
    """,
    # A device that turned notifications on: where its browser's push service takes them,
    # and the keys they are encrypted to, in base64url. `added` is when, in seconds since
    # 1970 (UTC).
    """
    CREATE TABLE IF NOT EXISTS push_devices (
        endpoint TEXT PRIMARY KEY,
        p256dh TEXT NOT NULL,
        auth TEXT NOT NULL,
        added INTEGER NOT NULL
    )
    """,
    # A notification a watch sends once, such as a week's digest, a lineup alert or a round
    # of them, by its tag, and when it was sent, in seconds since 1970 (UTC). A tag names
    # what was sent and its week, and a lineup alert's its league's Sleeper id, its slot, its
    # player's Sleeper id and its problem too, as `push/watch.py` makes them. A device that
    # was sent a week's lineup alerts with no game is kept by a digest of its endpoint, never
    # the endpoint, which is a capability URL, and so is one owed a notification or a digest
    # its push service could not take, whose tag is taken out once it has it, and one whose
    # push service asked to be sent nothing before a time, with the time, the latest alone:
    # that tag names no week, so the wait holds into the next, and both watches keep to it,
    # as `digest --send` and the web app's test do, which keep theirs there too.
    # The alerts each lineup notification held are kept by its tag and each alert's, so one
    # sent anew under that tag holds them too. A backup or a watch reported as needing a look
    # is kept by a tag that names it alone, until it is well again (`push/overdue.py`). A
    # device whose push service refused the last notification it was asked to take is kept by
    # its digest too, with when that began, until one goes through or the device is taken out.
    # When the last device was dropped, as its push service said that its subscription had
    # ended, or as its address or a key could not be used, is kept by a tag for each reason,
    # which names no device, until one is turned on, or off in the app.
    """
    CREATE TABLE IF NOT EXISTS push_sent (
        tag TEXT PRIMARY KEY,
        sent INTEGER NOT NULL
    )
    """,
)

# A form that logged a bet: a hash of the form, its bet's number in the log, a hash the bet is
# known by, as the number can become another bet's, and when it was logged, in seconds since
# 1970 (UTC). The table came after version 4 and is made where it is used, with no version of
# its own: an older version of the tool, as after a rollback, leaves a table it does not know
# alone, and would refuse the whole file, logins included, for a version it does not know.
_LOGGED_FORMS = """
    CREATE TABLE IF NOT EXISTS logged_forms (
        form TEXT PRIMARY KEY,
        bet INTEGER NOT NULL,
        known_by TEXT NOT NULL,
        logged INTEGER NOT NULL
    )
"""


class StoreError(Exception):
    """The store could not be read or written."""


def refused_tag(endpoint: str) -> str:
    """The tag a device is kept by while its push service refuses what it is sent."""
    return f"{REFUSED}{device_name(endpoint)}"


@dataclass(frozen=True)
class Reach:
    """Whether a notification can reach the owner, as the store keeps it."""

    # How many devices have notifications on.
    devices: int = 0
    # Since when the push service of every one of them has refused what it was sent, which is
    # when the last of them began to. None while one of them has not, with no device, and while
    # the time kept for one is damaged, which its next refusal puts right.
    refused_since: datetime | None = None
    # When the last device was dropped, as its push service said that its subscription had
    # ended, or as it was `unusable`. None while a device has them on, when none ever had or
    # the last was turned off in the app, and when the time is damaged.
    dropped_at: datetime | None = None
    # Whether that was because the address or a key kept for it could not be used.
    unusable: bool = False


@dataclass(frozen=True)
class LoggedForm:
    """What is kept of a form that logged a bet: the bet's number, the hash it is known by
    (`BetIn.bet_known_by` in `api/reports.py`), and when it was logged."""

    bet_id: int
    known_by: str
    logged: datetime


class Store:
    """The SQLite file. Each call opens it, does one thing and closes it, and waits up to
    `patience` seconds for another process to be done with it."""

    def __init__(self, path: Path, *, patience: float = PATIENCE) -> None:
        self.path = path
        self._patience = patience

    def save_backtest(self, generated: datetime, source: str, payload: str) -> None:
        """Keep a backtest's results, as JSON, and drop the oldest past `KEPT_RUNS`."""
        with self._open() as connection:
            connection.execute(
                "INSERT INTO backtest_runs (generated, source, payload) VALUES (?, ?, ?)",
                (generated.isoformat(), source, payload),
            )
            connection.execute(
                "DELETE FROM backtest_runs WHERE id NOT IN "
                "(SELECT id FROM backtest_runs ORDER BY id DESC LIMIT ?)",
                (KEPT_RUNS,),
            )

    def latest_backtest(self) -> str | None:
        """The results of the last backtest kept, as JSON. None when there is none."""
        if not self.path.exists():
            return None
        with self._open() as connection:
            row = connection.execute(
                "SELECT payload FROM backtest_runs ORDER BY id DESC LIMIT 1"
            ).fetchone()
        return None if row is None else str(row[0])

    def save_session(self, token: str, salt: str, expires: datetime, now: datetime) -> None:
        """Keep a session that runs out at `expires`, and drop those that ran out by `now`.

        `token` is a hash of the session's token and `salt` the salt of the password's hash
        it was opened with, as `api/login.py` gives them.
        """
        with self._open() as connection:
            connection.execute("DELETE FROM sessions WHERE expires <= ?", (_seconds(now),))
            connection.execute(
                "INSERT OR REPLACE INTO sessions (token, salt, expires) VALUES (?, ?, ?)",
                (token, salt, _seconds(expires)),
            )

    def find_session(self, token: str, salt: str, now: datetime) -> datetime | None:
        """When a session opened with this salt runs out, or None if there is none by now."""
        if not self.path.exists():
            return None
        with self._open() as connection:
            row = connection.execute(
                "SELECT expires FROM sessions WHERE token = ? AND salt = ? AND expires > ?",
                (token, salt, _seconds(now)),
            ).fetchone()
        return None if row is None else datetime.fromtimestamp(int(row[0]), UTC)

    def end_sessions(self, tokens: Collection[str]) -> None:
        """Drop the sessions with these hashes, so their tokens let no one in again."""
        if not self.path.exists():
            return
        with self._open() as connection:
            connection.executemany(
                "DELETE FROM sessions WHERE token = ?", [(token,) for token in tokens]
            )

    def save_device(self, device: Subscription, now: datetime) -> None:
        """Keep a device that turned notifications on. One that turns them on again with
        new keys keeps the new ones, and starts anew, with no refusal kept. That the last
        device was dropped is over."""
        with self._open() as connection:
            connection.execute(
                "INSERT OR REPLACE INTO push_devices (endpoint, p256dh, auth, added) "
                "VALUES (?, ?, ?, ?)",
                (device.endpoint, device.p256dh, device.auth, _seconds(now)),
            )
            _forget(connection, refused_tag(device.endpoint))
            _forget_dropped(connection)

    def devices(self) -> list[Subscription]:
        """Every device that has notifications turned on, the first to turn them on first."""
        if not self.path.exists():
            return []
        with self._open() as connection:
            rows = connection.execute(
                "SELECT endpoint, p256dh, auth FROM push_devices ORDER BY added, endpoint"
            ).fetchall()
        return [Subscription(str(endpoint), str(key), str(auth)) for endpoint, key, auth in rows]

    def turn_off_device(self, endpoint: str) -> bool:
        """Stop sending to a device that was turned off in the app. Whether it was there to
        take out.

        The owner knows of it, so it is not kept as dropped, and that the last device was
        dropped before is over too.
        """
        if not self.path.exists():
            return False
        with self._open() as connection:
            removed = _take_out(connection, endpoint)
            _forget_dropped(connection)
        return removed

    def drop_device(self, endpoint: str, now: datetime, *, unusable: bool = False) -> bool:
        """Stop sending to a device whose push service said that its subscription has ended,
        or, when it is `unusable`, whose address or a key cannot be used. Whether it was there
        to take out.

        When that leaves no device with notifications on, when is kept in the same write, by
        which of the two it was, as the owner may not know of it. One turned off in the app
        while it was sent to was not there, so nothing is kept of it.
        """
        if not self.path.exists():
            return False
        with self._open() as connection:
            removed = _take_out(connection, endpoint)
            if removed and not _endpoints(connection):
                _forget_dropped(connection)
                connection.execute(
                    "INSERT INTO push_sent (tag, sent) VALUES (?, ?)",
                    (UNUSABLE if unusable else DROPPED, _seconds(now)),
                )
        return removed

    def save_refusals(
        self, refused: Collection[str], reached: Collection[str], now: datetime
    ) -> None:
        """Keep since when the push services of the devices with the endpoints in `refused`
        have refused what they are sent: now, or since a refusal kept before. For those in
        `reached`, which one took, that is over.

        It writes only when something changes, and nothing for a device that was taken out
        while it was sent to.
        """
        if not self.path.exists():
            return
        with self._open() as connection:
            kept = _refusals(connection)
            on = set(_endpoints(connection))
            for endpoint in refused:
                tag = refused_tag(endpoint)
                if endpoint in on and kept.get(tag) is None:
                    if tag in kept:
                        # Its time is damaged, so it counts from this refusal.
                        _forget(connection, tag)
                    connection.execute(
                        # Of two sends at once that are refused, the first to be kept stays.
                        "INSERT OR IGNORE INTO push_sent (tag, sent) VALUES (?, ?)",
                        (tag, _seconds(now)),
                    )
            for endpoint in reached:
                if refused_tag(endpoint) in kept:
                    _forget(connection, refused_tag(endpoint))

    def reach(self) -> Reach:
        """How many devices have notifications on, and why none can be reached, if so."""
        if not self.path.exists():
            return Reach()
        with self._open() as connection:
            kept = _refusals(connection)
            found = [kept.get(refused_tag(endpoint)) for endpoint in _endpoints(connection)]
            row = connection.execute(
                # One tag at most, but for an older version's, which knows nothing of the
                # second and so can leave it beside one of its own: then the later holds.
                "SELECT sent, tag FROM push_sent WHERE tag IN (?, ?) ORDER BY sent DESC",
                (DROPPED, UNUSABLE),
            ).fetchone()
        since = [began for began in found if began is not None]
        dropped_at = None if found or row is None else _moment(row[0])
        return Reach(
            devices=len(found),
            refused_since=max(since) if since and len(since) == len(found) else None,
            # An older version of the tool, as after a rollback, turns a device on and leaves
            # the tag. One it then turns off too leaves no trace here, so the last is said to be
            # dropped still, until a device is turned on, or off, with this version.
            dropped_at=dropped_at,
            unusable=dropped_at is not None and row[1] == UNUSABLE,
        )

    def save_sent(self, tag: str, now: datetime, *, replacing: str | None = None) -> None:
        """Keep that the notification with this tag was sent, so it is not sent again.

        With `replacing`, every other tag kept that begins with it is taken out in the same
        write, so of those this one alone is kept, as a watch keeps the latest wait a
        device's push service asked for.
        """
        with self._open() as connection:
            if replacing is not None:
                connection.execute(
                    # A prefix, letter for letter, as in `sent_tags`.
                    "DELETE FROM push_sent WHERE substr(tag, 1, ?) = ? AND tag != ?",
                    (len(replacing), replacing, tag),
                )
            connection.execute(
                "INSERT OR REPLACE INTO push_sent (tag, sent) VALUES (?, ?)", (tag, _seconds(now))
            )

    def forget_sent(self, tag: str) -> None:
        """Take the notification with this tag out of those kept, as a watch does with what
        it owed a device once the device has it."""
        if not self.path.exists():
            return
        with self._open() as connection:
            _forget(connection, tag)

    def sent_at(self, tag: str) -> datetime | None:
        """When the notification with this tag was sent, or None if it has not been."""
        if not self.path.exists():
            return None
        with self._open() as connection:
            row = connection.execute("SELECT sent FROM push_sent WHERE tag = ?", (tag,)).fetchone()
        return None if row is None else datetime.fromtimestamp(int(row[0]), UTC)

    def sent_tags(self, prefix: str) -> list[str]:
        """The tags of the notifications kept as sent that begin with `prefix`, in order,
        such as every one a watch kept for a week."""
        if not self.path.exists():
            return []
        with self._open() as connection:
            rows = connection.execute(
                # A prefix, letter for letter: LIKE would read its `_` and `%` as wildcards.
                "SELECT tag FROM push_sent WHERE substr(tag, 1, ?) = ? ORDER BY tag",
                (len(prefix), prefix),
            ).fetchall()
        return [str(row[0]) for row in rows]

    def sent_times(self, prefix: str) -> dict[str, datetime]:
        """When each notification kept as sent whose tag begins with `prefix` was sent, by
        its tag: for a wait, when the push service asked for it."""
        if not self.path.exists():
            return {}
        with self._open() as connection:
            rows = connection.execute(
                # A prefix, letter for letter, as in `sent_tags`.
                "SELECT tag, sent FROM push_sent WHERE substr(tag, 1, ?) = ? ORDER BY tag",
                (len(prefix), prefix),
            ).fetchall()
        return {str(tag): datetime.fromtimestamp(int(sent), UTC) for tag, sent in rows}

    def save_logged_form(self, form: str, kept: LoggedForm) -> None:
        """Keep that a form logged a bet, and drop those logged `FORMS_KEPT_FOR` before it and
        the oldest past `KEPT_FORMS`. `form` is a hash of the form, as `BetIn.form` gives it."""
        with self._open() as connection:
            connection.execute(_LOGGED_FORMS)
            connection.execute(
                "DELETE FROM logged_forms WHERE logged <= ?",
                (_seconds(kept.logged - FORMS_KEPT_FOR),),
            )
            connection.execute(
                "INSERT OR REPLACE INTO logged_forms (form, bet, known_by, logged) "
                "VALUES (?, ?, ?, ?)",
                (form, kept.bet_id, kept.known_by, _seconds(kept.logged)),
            )
            connection.execute(
                "DELETE FROM logged_forms WHERE form NOT IN "
                "(SELECT form FROM logged_forms ORDER BY logged DESC, rowid DESC LIMIT ?)",
                (KEPT_FORMS,),
            )

    def find_logged_form(self, form: str) -> LoggedForm | None:
        """What is kept of the form with this hash. None when it logged no bet, or is no longer
        kept."""
        if not self.path.exists():
            return None
        with self._open() as connection:
            connection.execute(_LOGGED_FORMS)
            row = connection.execute(
                # A bet's number that is damaged names no bet, so the form is as good as gone.
                "SELECT bet, known_by, logged FROM logged_forms "
                "WHERE form = ? AND typeof(bet) = 'integer'",
                (form,),
            ).fetchone()
        logged = None if row is None else _moment(row[2])
        return None if logged is None else LoggedForm(int(row[0]), str(row[1]), logged)

    @contextmanager
    def _open(self) -> Iterator[sqlite3.Connection]:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            opened = sqlite3.connect(self.path, timeout=self._patience)
            with closing(opened) as connection, connection:
                version = int(connection.execute("PRAGMA user_version").fetchone()[0])
                if version > SCHEMA_VERSION:
                    raise StoreError(f"{self.path} was written by a newer version of sportstools.")
                if version < SCHEMA_VERSION:
                    for statement in _SCHEMA:
                        connection.execute(statement)
                    connection.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
                yield connection
        except (OSError, sqlite3.Error, UnicodeDecodeError) as error:
            # The last is sqlite3 failing to say which table of a damaged file it cannot read.
            raise StoreError(
                f"the store at {self.path} could not be used ({type(error).__name__})."
            ) from error


def _forget(connection: sqlite3.Connection, tag: str) -> None:
    connection.execute("DELETE FROM push_sent WHERE tag = ?", (tag,))


def _forget_dropped(connection: sqlite3.Connection) -> None:
    """Keep no more that the last device was dropped, for either reason."""
    _forget(connection, DROPPED)
    _forget(connection, UNUSABLE)


def _take_out(connection: sqlite3.Connection, endpoint: str) -> bool:
    """Take a device out, with that its push service refused what it was sent, if it did.
    Whether it was there."""
    cursor = connection.execute("DELETE FROM push_devices WHERE endpoint = ?", (endpoint,))
    _forget(connection, refused_tag(endpoint))
    return cursor.rowcount > 0


def _refusals(connection: sqlite3.Connection) -> dict[str, datetime | None]:
    """Since when each device kept by a `refused_tag` has been refused, by that tag. None for
    a time that is damaged."""
    rows = connection.execute(
        # A prefix, letter for letter, as in `Store.sent_tags`.
        "SELECT tag, sent FROM push_sent WHERE substr(tag, 1, ?) = ?",
        (len(REFUSED), REFUSED),
    ).fetchall()
    return {str(tag): _moment(sent) for tag, sent in rows}


def _moment(sent: float | str | bytes) -> datetime | None:
    """A time as `_seconds` keeps it, or None for what a damaged file holds in its place."""
    try:
        # By way of the zone it is shown in, so a time too far off to show is none.
        return datetime.fromtimestamp(int(sent), EASTERN).astimezone(UTC)
    except ValueError, OverflowError, OSError:
        return None


def _endpoints(connection: sqlite3.Connection) -> list[str]:
    """The endpoints of the devices with notifications on."""
    rows = connection.execute("SELECT endpoint FROM push_devices").fetchall()
    return [str(row[0]) for row in rows]


def _seconds(moment: datetime) -> int:
    """A time as whole seconds since 1970, which is how the sessions and the sends keep it."""
    return int(moment.timestamp())


def open_store(settings: Settings, *, patience: float = PATIENCE) -> Store | None:
    """The store the settings name. None when they name no data directory."""
    if settings.data_dir is None:
        return None
    return Store(settings.data_dir / FILE_NAME, patience=patience)
