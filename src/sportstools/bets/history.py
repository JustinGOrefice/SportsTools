"""The bet log's history: the rows of bets taken out of the log, and of results and details
changed in it, kept in full beside it.

The log is the record a tax return may rest on, since losses offset winnings only when they
can be substantiated. So a bet taken out of it, such as one logged by mistake, is not lost:
its whole row moves to the history, a CSV file beside the log (`bets.history.csv` beside
`bets.csv`), with when it was taken out and the reason given. Nor is a settled bet's result
when it is changed, nor a detail typed wrong, such as the stake, when it is corrected, nor
the owner's own words for a bet when it is matched to its game or given its player: the
bet's row as it was goes there the same way. Together the log and its history keep every bet
and every result in full, the nightly backup takes both, and a bet's number is never given
to another bet (`log.next_id`).

Each row of the history is one change to the log: the bet's row as it was before the
change, after `changed`, `change` and `reason`, which say when, what and why. A bet taken
out is `removed`, a settled bet settled again, such as with another result, is `resettled`,
and a bet with another of its details corrected is `corrected`. A bet matched to its game is
`matched`, and a prop given its missing player with `bets player` is `named`. The same bet
can have more than one row.

An import reads those rows too (`log.merge`), so a file is known to hold a bet as it was
before any of these. Settling an open bet, keeping its closing price and matching a parlay's
leg keep no row: none of them changes anything an import knows the bet by.

The history is only added to. It is changed under the log's lock (`bets/lock.py`), with the
log, and written whole and swapped into place as the log is, so a failed write leaves it as
it was. It is written before the log (`kept`), so a change stopped between the two keeps the
bet in the history rather than losing it, and the nightly backup, which reads the log before
its history without the lock, never misses a bet removed meanwhile.
"""

import contextlib
from collections.abc import Iterable, Iterator, Sequence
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
    read_log,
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

# What became of the bet whose row is kept. `removed` is a bet taken out of the log,
# `resettled` a settled bet settled again, which the log keeps with its new result,
# `corrected` a bet, open or settled, that the log keeps with a detail changed, `matched` one
# in the owner's own words matched to its game, and `named` a prop given its missing player.
ChangeKind = Literal["removed", "resettled", "corrected", "matched", "named"]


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


def removed_bets(changes: Iterable[Change]) -> list[Bet]:
    """The bets the changes took out of the log, each once, as it was when last taken out."""
    last = {change.bet.id: change.bet for change in changes if change.change == "removed"}
    return list(last.values())


def earlier_rows(changes: Iterable[Change]) -> list[Bet]:
    """Every row the history keeps of a bet as it was before a change, oldest first: the same
    bet can have more than one."""
    return [change.bet for change in changes]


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
    within, and take it out again if the log did not take that, so the history holds only
    changes the log took. The caller holds the log's lock.

    The history is written first: should the change stop between the two writes, the
    bet's row is kept, never lost.
    """
    path = history_path(log)
    before = _text(path)
    changes = [] if before is None else parse_history(before, what=_name(path))
    write_file(path, render_history([*changes, change]), what=_name(path))
    try:
        yield
    except BaseException as error:
        # The log refused the change, or still holds the bet as it was, as when Ctrl+C stops
        # the change before the log is written: the history goes back to as it was. Stopped
        # after, the log no longer holds the bet as it was, and its row stays. Should taking
        # it out fail, the history keeps a row for a bet still in the log, which loses
        # nothing.
        if isinstance(error, BetsError) or _holds(log, change.bet):
            with contextlib.suppress(BetsError, OSError):
                if before is None:
                    path.unlink()
                else:
                    write_file(path, before, what=_name(path))
        raise


def removal(bet: Bet, reason: str, now: datetime) -> Change:
    """The change that takes `bet` out of the log now, for `reason`."""
    return Change(changed=now.replace(microsecond=0), change="removed", reason=reason, bet=bet)


def resettlement(bet: Bet, reason: str, now: datetime) -> Change:
    """The change that settles `bet`, settled already, again now, such as with another
    result, for `reason`: `bet` is its row as it was."""
    return Change(changed=now.replace(microsecond=0), change="resettled", reason=reason, bet=bet)


def correction(bet: Bet, reason: str, now: datetime) -> Change:
    """The change that corrects a detail of `bet` now, such as its stake, for `reason`, which
    can be blank for an open bet: `bet` is its row as it was."""
    return Change(changed=now.replace(microsecond=0), change="corrected", reason=reason, bet=bet)


def matching(bet: Bet, now: datetime) -> Change:
    """The change that matches `bet`, logged in the owner's own words, to its game now: `bet`
    is its row as it was."""
    return Change(changed=now.replace(microsecond=0), change="matched", bet=bet)


def naming(bet: Bet, now: datetime, reason: str = "") -> Change:
    """The change that names the player of `bet`, a prop logged without one, now, for
    `reason`, which can be blank: `bet` is its row as it was."""
    return Change(changed=now.replace(microsecond=0), change="named", reason=reason, bet=bet)


def _change(values: dict[str, str], _before: int) -> Change:
    """A row of the history as the change it records: the bet's own cells are checked
    first, and then the change's."""
    own = {name: values.pop(name) for name in OWN_COLUMNS if name in values}
    return Change.model_validate(own | {"bet": Bet.model_validate(values)})


def _holds(log: Path, bet: Bet) -> bool:
    """Whether the log at `log` still holds `bet` exactly as it was: not when it cannot
    be read."""
    try:
        return bet in read_log(log)
    except BetsError:
        return False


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
