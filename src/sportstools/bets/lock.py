"""One change to the bet log at a time, across processes.

On the server the web service and `bets close --watch` run in two containers and both
change the log, as a command and the watch do on a computer. Each change reads the log and
writes it back whole, so two at once could each write over the other's: a bet logged on the
page could vanish as the watch kept a closing price. So each change holds a lock on a file
beside the log, `bets.csv.lock`, from its read to its write. Reading alone needs no lock,
since the log is swapped into place whole.

Within one process threads take turns first, and a change that makes another holds the
lock once, as the operating system's lock would otherwise wait on itself.
"""

import errno
import sys
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from functools import wraps
from pathlib import Path
from typing import IO, Concatenate, ParamSpec, TypeVar

from sportstools.bets.log import BetLogError

if sys.platform == "win32":
    import msvcrt
else:
    import fcntl

# How long a change waits for another to finish before saying the log is busy, and how often
# it looks in the meantime. No change holds the log while it asks the odds provider anything,
# so a wait is for a read and a write of the file.
LOCK_WAIT = 10.0
LOCK_POLL = 0.05

# Not `def changes_log[**P, R]`: CodeQL reads those type parameters as unset local names.
P = ParamSpec("P")
R = TypeVar("R")

_registry = threading.Lock()
_turns: dict[Path, threading.RLock] = {}
_holds: dict[Path, int] = {}


def lock_path(log: Path) -> Path:
    """The file whose lock stands for the log's."""
    return log.with_name(f"{log.name}.lock")


@contextmanager
def log_lock(log: Path) -> Iterator[None]:
    """Hold the log for one change: no other process or thread changes it meanwhile.

    A change waits up to LOCK_WAIT in all, for a thread here and a process elsewhere.
    """
    deadline = time.monotonic() + LOCK_WAIT
    key = log.absolute()
    with _registry:
        turn = _turns.setdefault(key, threading.RLock())
    if not turn.acquire(timeout=LOCK_WAIT):
        raise BetLogError(_busy())
    try:
        if key in _holds:
            _holds[key] += 1
            try:
                yield
            finally:
                _holds[key] -= 1
            return
        with _held(lock_path(log), deadline):
            _holds[key] = 1
            try:
                yield
            finally:
                del _holds[key]
    finally:
        turn.release()


def changes_log(  # noqa: UP047 - CodeQL misreads PEP 695 type parameters
    change: Callable[Concatenate[Path, P], R],
) -> Callable[Concatenate[Path, P], R]:
    """Hold the log for the whole of `change`, whose first argument is the log's path."""

    @wraps(change)
    def held(log: Path, /, *args: P.args, **kwargs: P.kwargs) -> R:
        with log_lock(log):
            return change(log, *args, **kwargs)

    return held


def _busy() -> str:
    return (
        f"the bet log is being changed elsewhere, and was still busy after {LOCK_WAIT:g} "
        "seconds. Nothing was changed: try again."
    )


@contextmanager
def _held(path: Path, deadline: float) -> Iterator[None]:
    """Lock `path`, made if it isn't there, waiting until `deadline` for another holder."""
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        file = path.open("a+b")
    except OSError as error:
        message = f"could not open {path} to change the bet log: {error.strerror}"
        raise BetLogError(message) from None
    with file:
        while not _try_lock(file):
            if time.monotonic() >= deadline:
                raise BetLogError(_busy())
            time.sleep(LOCK_POLL)
        try:
            yield
        finally:
            _unlock(file)


if sys.platform == "win32":
    # Windows locks a byte range from the file's position: the first byte, which the
    # empty file need not have.
    _BUSY = (errno.EACCES, errno.EDEADLOCK)

    def _try_lock(file: IO[bytes]) -> bool:
        file.seek(0)
        try:
            msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError as error:
            if error.errno in _BUSY:
                return False
            raise BetLogError(f"could not lock {file.name}: {error.strerror}") from None
        return True

    def _unlock(file: IO[bytes]) -> None:
        file.seek(0)
        msvcrt.locking(file.fileno(), msvcrt.LK_UNLCK, 1)

else:

    def _try_lock(file: IO[bytes]) -> bool:
        try:
            fcntl.flock(file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return False
        except OSError as error:
            raise BetLogError(f"could not lock {file.name}: {error.strerror}") from None
        return True

    def _unlock(file: IO[bytes]) -> None:
        fcntl.flock(file.fileno(), fcntl.LOCK_UN)
