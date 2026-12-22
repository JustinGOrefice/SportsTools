"""The bet log's history: the rows of bets taken out of the log, kept in full beside it.

The log is the record a tax return may rest on, since losses offset winnings only when they
can be substantiated. So a bet taken out of it, such as one logged by mistake, is not lost:
its whole row moves to the history, a CSV file beside the log (`bets.history.csv` beside
`bets.csv`), with when it was taken out and the reason given. Together the log and its
history keep every bet in full, the nightly backup takes both, and a bet's number is never
given to another bet (`log.next_id`).

Each row of the history is one change to the log: the bet's row as it was before the
change, after `changed`, `change` and `reason`, which say when, what and why. A bet taken
out is `removed`. A change that replaces a bet's row, such as correcting it, can keep the
row it replaces the same way, under a `change` of its own, so the same bet can have more
than one row.

The history is only added to. It is changed under the log's lock (`bets/lock.py`), with the
log, and written whole and swapped into place as the log is, so a failed write leaves it as
it was.
"""

import contextlib
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict

from sportstools.bets.log import (
    COLUMNS,
    BetLogError,
    cells,
    moment_text,
    read_rows,
    render_rows,
    report,
    write_file,
)
from sportstools.bets.models import Bet, BetsError, Moment

# The history's own columns, before the bet's: when the change was made, what it was, and
# why, in the owner's words.
OWN_COLUMNS = ("changed", "change", "reason")
HISTORY_COLUMNS = (*OWN_COLUMNS, *COLUMNS)

# What became of the bet whose row is kept. `removed` is a bet taken out of the log.
ChangeKind = Literal["removed"]


class Change(BaseModel):
    """One change to the log, with the bet's whole row as it was before it."""

    model_config = ConfigDict(extra="forbid", frozen=True, str_strip_whitespace=True)

    changed: Moment
    change: ChangeKind
    reason: str = ""
    bet: Bet


def history_path(log: Path) -> Path:
    """Where the history of the log at `log` is kept: beside it, as `bets.history.csv` is
    beside `bets.csv`."""
    return log.with_name(f"{log.stem}.history{log.suffix}")


def parse_history(text: str, *, what: str) -> list[Change]:
    """The changes in the text of a history, oldest first. `what` names the file in a
    refusal, which names each problem's line and column."""
    changes, problems = read_rows(text, what, _change, extra=OWN_COLUMNS)
    if problems:
        raise BetLogError(report(what, problems))
    return changes


def read_history(log: Path) -> list[Change]:
    """The changes kept beside the log at `log`, oldest first: none before the first."""
    path = history_path(log)
    text = _text(path)
    return [] if text is None else parse_history(text, what=_name(path))


def history_ids(log: Path) -> set[int]:
    """The numbers of the bets the history beside the log at `log` keeps a row of, which no
    new bet is given."""
    return {change.bet.id for change in read_history(log)}


def render_history(changes: Sequence[Change]) -> str:
    """The changes as the text of the history."""
    return render_rows(
        HISTORY_COLUMNS,
        (
            {
                "changed": moment_text(change.changed),
                "change": change.change,
                "reason": change.reason,
                **cells(change.bet),
            }
            for change in changes
        ),
    )


@contextmanager
def kept(log: Path, change: Change) -> Iterator[None]:
    """Keep `change` in the history beside the log at `log` for the change to the log made
    within, and take it out again if that fails, so the history holds only changes the log
    took. The caller holds the log's lock.
    """
    path = history_path(log)
    before = _text(path)
    changes = [] if before is None else parse_history(before, what=_name(path))
    write_file(path, render_history([*changes, change]), what=_name(path))
    try:
        yield
    except BetsError:
        # The history goes back to as it was. Should that fail too, it keeps a row for a
        # bet still in the log, which loses nothing.
        with contextlib.suppress(BetsError, OSError):
            if before is None:
                path.unlink()
            else:
                write_file(path, before, what=_name(path))
        raise


def removal(bet: Bet, reason: str, now: datetime) -> Change:
    """The change that takes `bet` out of the log now, for `reason`."""
    return Change(changed=now.replace(microsecond=0), change="removed", reason=reason, bet=bet)


def _change(values: dict[str, str], _before: int) -> Change:
    """A row of the history as the change it records: the bet's own cells are checked
    first, and then the change's."""
    own = {name: values.pop(name) for name in OWN_COLUMNS if name in values}
    return Change.model_validate(own | {"bet": Bet.model_validate(values)})


def _name(path: Path) -> str:
    return f"the bet log's history at {path}"


def _text(path: Path) -> str | None:
    """The history's text, or None when there is none yet."""
    try:
        return path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return None
    except (OSError, UnicodeDecodeError) as error:
        raise BetLogError(f"{_name(path)} could not be read ({type(error).__name__})") from None
