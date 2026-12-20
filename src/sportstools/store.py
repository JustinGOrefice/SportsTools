"""What the tool keeps between runs, in one SQLite file in the user's data directory.

So far that is the results of the backtests that were run, so the web app can show the
latest without running one, and the web app's login sessions. The backtests are totals
built from nflverse's public results. A run with `--league` names that league in its
scoring line, which is why the file lives outside the repository, like the cache, and is
never committed. A session is kept as a hash of its token, which cannot be turned back
into the token, so the file never holds what would let someone in.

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

logger = logging.getLogger(__name__)

FILE_NAME = "sportstools.sqlite3"

# The layout of the file. A file with a later one was written by a newer version of the
# tool, and is left alone. Version 2 added the sessions.
SCHEMA_VERSION = 2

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
    # `token` is a hash of the session's token, `password` stands for the password it was
    # opened with, and `expires` is when it runs out, in seconds since 1970 (UTC).
    """
    CREATE TABLE IF NOT EXISTS sessions (
        token TEXT PRIMARY KEY,
        password TEXT NOT NULL,
        expires INTEGER NOT NULL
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

    def save_session(self, token: str, password: str, expires: datetime, now: datetime) -> None:
        """Keep a session that runs out at `expires`, and drop those that ran out by `now`.

        `token` is a hash of the session's token and `password` stands for the password
        it was opened with, as `api/login.py` makes them.
        """
        with self._open() as connection:
            connection.execute("DELETE FROM sessions WHERE expires <= ?", (_seconds(now),))
            connection.execute(
                "INSERT OR REPLACE INTO sessions (token, password, expires) VALUES (?, ?, ?)",
                (token, password, _seconds(expires)),
            )

    def find_session(self, token: str, password: str, now: datetime) -> datetime | None:
        """When a session kept for this password runs out, or None if there is none by now."""
        if not self.path.exists():
            return None
        with self._open() as connection:
            row = connection.execute(
                "SELECT expires FROM sessions WHERE token = ? AND password = ? AND expires > ?",
                (token, password, _seconds(now)),
            ).fetchone()
        return None if row is None else datetime.fromtimestamp(int(row[0]), UTC)

    def end_session(self, token: str) -> None:
        """Drop a session, so its token lets no one in again."""
        if not self.path.exists():
            return
        with self._open() as connection:
            connection.execute("DELETE FROM sessions WHERE token = ?", (token,))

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
    """A time as whole seconds since 1970, which is how the sessions keep it."""
    return int(moment.timestamp())


def open_store(settings: Settings) -> Store | None:
    """The store the settings name. None when they name no data directory."""
    return None if settings.data_dir is None else Store(settings.data_dir / FILE_NAME)
