"""Caches for API responses.

The file cache lives outside the repository, in the user's cache directory, because the
responses hold real league data that must never be committed.
"""

import contextlib
import hashlib
import json
import logging
import re
import tempfile
import time
from collections.abc import Callable
from pathlib import Path
from typing import IO, Protocol

logger = logging.getLogger(__name__)

# A cache file begins with its key and when it was stored, ahead of the value, so this much
# of it says when it was stored. That matters for a value of several megabytes.
HEAD_BYTES = 4096
_HEAD = re.compile(rb'\{"key": ("(?:[^"\\]|\\.)*"), "stored_at": ([-+.0-9eE]+), "value": ')

# On Windows a file that another program has open cannot be replaced. Reading the largest entry
# takes a few milliseconds, so the rename is tried for up to half a second.
RENAME_TRIES = 25
RENAME_WAIT = 0.02


class Cache(Protocol):
    def get(self, key: str, max_age: float) -> object | None:
        """The value stored under `key`, or None if there is none newer than `max_age`."""

    def entry(self, key: str, max_age: float) -> tuple[float, object] | None:
        """When the value under `key` was stored, by the cache's clock, and the value."""

    def set(self, key: str, value: object) -> None:
        """Store a JSON-serializable value under `key`."""

    def stored_at(self, key: str) -> float | None:
        """When the value under `key` was stored, by the cache's clock, however long ago.

        None when there is none. It does not read the value, which may be large.
        """

    def set_json(self, key: str, text: str, stored_at: float) -> None:
        """Store under `key` a value given as JSON text, as it is, stored at `stored_at`.

        The caller checks that the text is JSON. It is not read into values, which for a
        large value would take many times the memory of the text.
        """


class MemoryCache:
    """A cache that lasts as long as the process."""

    def __init__(self, *, clock: Callable[[], float] = time.time) -> None:
        self._clock = clock
        self._entries: dict[str, tuple[float, object]] = {}

    def get(self, key: str, max_age: float) -> object | None:
        found = self.entry(key, max_age)
        return None if found is None else found[1]

    def entry(self, key: str, max_age: float) -> tuple[float, object] | None:
        found = self._entries.get(key)
        if found is None:
            return None
        return found if self._clock() - found[0] < max_age else None

    def set(self, key: str, value: object) -> None:
        self._entries[key] = (self._clock(), value)

    def stored_at(self, key: str) -> float | None:
        found = self._entries.get(key)
        return None if found is None else found[0]

    def set_json(self, key: str, text: str, stored_at: float) -> None:
        self._entries[key] = (stored_at, json.loads(text))


class FileCache:
    """A cache of one JSON file per key, shared between runs.

    The cache is optional. A file that cannot be read is a miss, and a value that cannot be
    written is skipped with a warning, so a broken cache never raises here. Sleeper's player
    list is the one thing its client does not fetch without a cache that can be written.
    """

    def __init__(
        self,
        directory: Path,
        *,
        clock: Callable[[], float] = time.time,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._directory = directory
        self._clock = clock
        self._sleep = sleep

    def get(self, key: str, max_age: float) -> object | None:
        found = self.entry(key, max_age)
        return None if found is None else found[1]

    def entry(self, key: str, max_age: float) -> tuple[float, object] | None:
        try:
            entry = json.loads(self._path(key).read_text(encoding="utf-8"))
        except OSError, ValueError:
            return None
        if not isinstance(entry, dict) or entry.get("key") != key:
            return None
        stored_at = entry.get("stored_at")
        if not isinstance(stored_at, int | float) or self._clock() - stored_at >= max_age:
            return None
        value: object = entry.get("value")
        # A value stored as null is a miss, as `get` has always treated it.
        return None if value is None else (float(stored_at), value)

    def set(self, key: str, value: object) -> None:
        self._write(key, self._clock(), lambda file: json.dump(value, file))

    def stored_at(self, key: str) -> float | None:
        try:
            with self._path(key).open("rb") as file:
                head = file.read(HEAD_BYTES)
        except OSError:
            return None
        found = _HEAD.match(head)
        if found is None:
            return None
        try:
            stored_key: object = json.loads(found[1])
            stored_at = float(found[2])
        except ValueError:
            return None
        return stored_at if stored_key == key else None

    def set_json(self, key: str, text: str, stored_at: float) -> None:
        self._write(key, stored_at, lambda file: file.write(text))

    def _write(self, key: str, stored_at: float, value: Callable[[IO[str]], object]) -> None:
        """Write an entry: its key and when it was stored, then what `value` writes."""
        partial: Path | None = None
        try:
            self._directory.mkdir(parents=True, exist_ok=True)
            # Write beside the target and rename, so a reader never sees half a file. The
            # name is unique, so two runs storing the same key never share a file.
            with tempfile.NamedTemporaryFile(
                "w",
                encoding="utf-8",
                newline="",
                dir=self._directory,
                suffix=".tmp",
                delete=False,
            ) as file:
                partial = Path(file.name)
                # What json.dump writes for the whole entry, in the order `stored_at` reads it.
                file.write(f'{{"key": {json.dumps(key)}, "stored_at": {json.dumps(stored_at)}, ')
                file.write('"value": ')
                value(file)
                file.write("}")
            self._rename(partial, self._path(key))
        except OSError as error:
            logger.warning(
                "Could not write to the cache in %s (%s)", self._directory, type(error).__name__
            )
            if partial is not None:
                with contextlib.suppress(OSError):
                    partial.unlink(missing_ok=True)

    def _rename(self, partial: Path, target: Path) -> None:
        for _ in range(RENAME_TRIES - 1):
            try:
                partial.replace(target)
            except PermissionError:
                self._sleep(RENAME_WAIT)
            else:
                return
        partial.replace(target)

    def _path(self, key: str) -> Path:
        return self._directory / f"{hashlib.sha256(key.encode()).hexdigest()[:32]}.json"
