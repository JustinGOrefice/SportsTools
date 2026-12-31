"""What the tool keeps between runs, in one SQLite file in the user's data directory.

So far that is the results of the backtests that were run, so the web app can show the
latest without running one, the web app's login sessions, the devices that turned its
notifications on, and which weekly digests and lineup alerts were sent, which devices
were sent a week's lineup alerts with no game, which digests and lineup notifications a
device's push service could not take, and which backups and watches were reported as needing
a look, so that a watch started again sends none twice and forgets no device it owes one.
The backtests are totals built from nflverse's public results. A run with `--league` names
that league in its scoring line, which is why the file lives outside the repository, like the
cache, and is never committed. A session is kept as a hash of its token, which cannot be
turned back into the token, so the file never holds what would let someone in. A device's
subscription is no use without the service's key, which is kept in `.env` and not here.

The store is optional. A file that cannot be opened or written is a warning and not a
failure, so a broken store never fails a command.
"""

import logging
import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from datetime import UTC, datetime
from pathlib import Path

from sportstools.config import Settings
from sportstools.push.webpush import Subscription

logger = logging.getLogger(__name__)

FILE_NAME = "sportstools.sqlite3"

# The layout of the file. A file with a later one was written by a newer version of the
# tool, and is left alone. Version 2 added the sessions, 3 the devices, and 4 the
# notifications sent once.
SCHEMA_VERSION = 4

# How many backtest runs are kept. Older ones are dropped as new ones are saved.
KEPT_RUNS = 20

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
    # is kept by a tag that names it alone, until it is well again (`push/overdue.py`).
    """
    CREATE TABLE IF NOT EXISTS push_sent (
        tag TEXT PRIMARY KEY,
        sent INTEGER NOT NULL
    )
    """,
)


class StoreError(Exception):
    """The store could not be read or written."""


class Store:
    """The SQLite file. Each call opens it, does one thing and closes it."""

    def __init__(self, path: Path) -> None:
        self.path = path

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

    def end_session(self, token: str) -> None:
        """Drop a session, so its token lets no one in again."""
        if not self.path.exists():
            return
        with self._open() as connection:
            connection.execute("DELETE FROM sessions WHERE token = ?", (token,))

    def save_device(self, device: Subscription, now: datetime) -> None:
        """Keep a device that turned notifications on. One that turns them on again with
        new keys keeps the new ones."""
        with self._open() as connection:
            connection.execute(
                "INSERT OR REPLACE INTO push_devices (endpoint, p256dh, auth, added) "
                "VALUES (?, ?, ?, ?)",
                (device.endpoint, device.p256dh, device.auth, _seconds(now)),
            )

    def devices(self) -> list[Subscription]:
        """Every device that has notifications turned on, the first to turn them on first."""
        if not self.path.exists():
            return []
        with self._open() as connection:
            rows = connection.execute(
                "SELECT endpoint, p256dh, auth FROM push_devices ORDER BY added, endpoint"
            ).fetchall()
        return [Subscription(str(endpoint), str(key), str(auth)) for endpoint, key, auth in rows]

    def remove_device(self, endpoint: str) -> bool:
        """Stop sending to a device. Whether it was there to remove."""
        if not self.path.exists():
            return False
        with self._open() as connection:
            cursor = connection.execute("DELETE FROM push_devices WHERE endpoint = ?", (endpoint,))
        return cursor.rowcount > 0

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
            connection.execute("DELETE FROM push_sent WHERE tag = ?", (tag,))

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

    @contextmanager
    def _open(self) -> Iterator[sqlite3.Connection]:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with closing(sqlite3.connect(self.path)) as connection, connection:
                version = int(connection.execute("PRAGMA user_version").fetchone()[0])
                if version > SCHEMA_VERSION:
                    raise StoreError(f"{self.path} was written by a newer version of sportstools.")
                if version < SCHEMA_VERSION:
                    for statement in _SCHEMA:
                        connection.execute(statement)
                    connection.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
                yield connection
        except (OSError, sqlite3.Error) as error:
            raise StoreError(
                f"the store at {self.path} could not be used ({type(error).__name__})."
            ) from error


def _seconds(moment: datetime) -> int:
    """A time as whole seconds since 1970, which is how the sessions and the sends keep it."""
    return int(moment.timestamp())


def open_store(settings: Settings) -> Store | None:
    """The store the settings name. None when they name no data directory."""
    return None if settings.data_dir is None else Store(settings.data_dir / FILE_NAME)
