"""A second process that holds the bet log, as the web service or the watch does while it
changes the log."""

import subprocess
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

HOLDER = """
import sys
from pathlib import Path
from sportstools.bets.lock import log_lock
with log_lock(Path(sys.argv[1])):
    print("held", flush=True)
    sys.stdin.readline()
"""


class Holder:
    """Holds the log at `log` from another process, from `take` until `let_go`."""

    def __init__(self, log: Path) -> None:
        self.log = log
        self.process: subprocess.Popen[str] | None = None

    def take(self) -> None:
        self.process = subprocess.Popen(  # noqa: S603 - this Python, on a log the test made
            [sys.executable, "-c", HOLDER, str(self.log)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
        )
        assert self.process.stdout is not None
        line = self.process.stdout.readline()
        assert line == "held\n", f"the other process did not take the log: {line!r}"

    def let_go(self) -> None:
        if self.process is not None:
            self.process.communicate("let go\n", timeout=60)
            self.process = None


@contextmanager
def held_elsewhere(log: Path) -> Iterator[Holder]:
    """The log held by another process for the length of the block."""
    holder = Holder(log)
    holder.take()
    try:
        yield holder
    finally:
        holder.let_go()
