"""The bet log, kept as one CSV file.

CSV opens in any spreadsheet, which matters for a record that may be handed to a tax
preparer, and it is the format bets are imported in. `bets.example.csv` shows the columns.

The log holds the owner's real bets, so it stays out of the repository: `bets.csv` is
ignored by git. The file is rewritten whole and swapped into place, so a failed write
leaves the old log as it was. A bet taken out of the log, or corrected in it, keeps its row
as it was in the log's history beside it (`bets/history.py`), which is read and written as
the log is.
"""

import contextlib
import csv
import hashlib
import io
import json
import tempfile
from collections import Counter
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import TypeVar

from pydantic import ValidationError

from sportstools.bets.models import Bet, BetsError
from sportstools.promos.models import PENNSYLVANIA

# The columns of the log, in the order they are written.
COLUMNS = tuple(Bet.model_fields)
# What an imported file must carry. Every other column has a default.
REQUIRED = ("placed", "book", "event", "market", "selection", "odds", "stake")

_YES_NO = {True: "yes", False: "no"}
_MONEY = frozenset({"stake", "payout", "boost_cap"})
# How many hex digits of a bet's hash its version keeps: enough that a change to the bet
# all but never leaves it the same.
_VERSION_DIGITS = 16

# What tells one bet from another in an import.
_Identity = tuple[object, ...]

# What a row of a CSV file of bets is read as: a bet, or a change in the log's history.
# Not `def read_rows[T]`: CodeQL reads those type parameters as unset local names.
T = TypeVar("T")


class BetLogError(BetsError):
    """The bet log is missing, or something in it cannot be used."""


@dataclass(frozen=True)
class Imported:
    """The log after an import, with what was added, what was already there, and what was
    removed from it before."""

    bets: list[Bet]
    added: list[Bet]
    duplicates: int
    removed: int = 0


def read_rows(  # noqa: UP047 - CodeQL misreads PEP 695 type parameters
    text: str,
    what: str,
    build: Callable[[dict[str, str], int], T],
    *,
    importing: bool = False,
    extra: Sequence[str] = (),
) -> tuple[list[T], list[str]]:
    """What each row of the text of a CSV file of bets is read as, in order, and what is
    wrong with the rows, each problem named by its line.

    The columns are the log's, headed as a spreadsheet may head them: `Closing Odds` is
    `closing_odds`. A file to import needs no `id`. `extra` are columns of the file's own
    beside the bet's, which it must have, such as the history's. A header that cannot be
    used is refused at once, naming the file as `what` does. Empty rows are left out.

    `build` reads one row from its filled cells, by column, and how many rows were read
    before it, or raises the checks' error for a row that cannot be used.
    """
    reader = csv.DictReader(io.StringIO(text.removeprefix("\ufeff")))
    header = [_column(name) for name in reader.fieldnames or ()]
    problems = _header_problems(header, importing, extra)
    if problems:
        raise BetLogError(report(what, problems))
    read: list[T] = []
    for raw in reader:
        values = [raw.get(name) or "" for name in reader.fieldnames or ()]
        if not any(value.strip() for value in values):
            continue
        where = f"line {reader.line_num}"
        if None in raw:
            problems.append(f"{where}: it has more cells than the header has columns")
            continue
        filled = {name: value for name, value in zip(header, values, strict=True) if value.strip()}
        try:
            read.append(build(filled, len(read)))
        except ValidationError as error:
            problems += [f"{where}: {problem}" for problem in row_problems(error)]
    return read, problems


def parse_bets(text: str, *, what: str = "the bet log", number: bool = False) -> list[Bet]:
    """The bets in the text of a CSV file.

    `number=True` is for a file being imported: its rows are numbered from 1, whatever
    ids it carries, and the caller renumbers the ones it keeps.
    """

    def read_bet(values: dict[str, str], before: int) -> Bet:
        return Bet.model_validate(values | ({"id": str(before + 1)} if number else {}))

    bets, problems = read_rows(text, what, read_bet, importing=number)
    seen: set[int] = set()
    for bet in bets:
        if bet.id in seen:
            problems.append(f"bet {bet.id} is in the file more than once")
        seen.add(bet.id)
    if problems:
        raise BetLogError(report(what, problems))
    return bets


def read_log(path: Path, *, missing_ok: bool = False) -> list[Bet]:
    """The bets in the log. A missing log is empty only when `missing_ok` says so."""
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        if missing_ok:
            return []
        raise BetLogError(
            f"there is no bet log at {path} yet. Add a bet with `sportstools bets add`, "
            "import a file with `sportstools bets import`, or pass --file."
        ) from None
    except (OSError, UnicodeDecodeError) as error:
        raise BetLogError(
            f"the bet log at {path} could not be read ({type(error).__name__})"
        ) from None
    return parse_bets(text, what=f"the bet log at {path}")


def read_import(path: Path) -> list[Bet]:
    """The bets in a CSV file to import, numbered from 1."""
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as error:
        raise BetLogError(f"{path} could not be read ({type(error).__name__})") from None
    return parse_bets(text, what=str(path), number=True)


def render_rows(columns: Sequence[str], rows: Iterable[Mapping[str, str]]) -> str:
    """Rows of cells as the text of a CSV file, under a header of `columns`."""
    out = io.StringIO()
    writer = csv.DictWriter(out, columns, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return out.getvalue()


def render_csv(bets: Iterable[Bet]) -> str:
    """The bets as the text of the log."""
    return render_rows(COLUMNS, (cells(bet) for bet in bets))


def write_log(path: Path, bets: Iterable[Bet]) -> None:
    """Replace the log with these bets. The old log stays if the write fails."""
    write_file(path, render_csv(bets), what=f"the bet log at {path}")


def write_file(path: Path, text: str, *, what: str) -> None:
    """Replace the file at `path` with `text`, as the log and its history are written. The
    old file stays if the write fails, and the refusal names the file as `what` does."""
    partial: Path | None = None
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        # Write beside the file and rename, so it is never left half written.
        with tempfile.NamedTemporaryFile(
            "w",
            encoding="utf-8",
            newline="",
            dir=path.parent,
            prefix=f"{path.name}.",
            suffix=".tmp",
            delete=False,
        ) as file:
            partial = Path(file.name)
            file.write(text)
        partial.replace(path)
    except OSError as error:
        if partial is not None:
            with contextlib.suppress(OSError):
                partial.unlink(missing_ok=True)
        raise BetLogError(f"{what} could not be written ({type(error).__name__})") from None


def next_id(bets: Sequence[Bet], retired: Iterable[int] = ()) -> int:
    """The number of the next bet: one past the highest of the log's and of `retired`, the
    numbers of bets taken out of it. A number is never given to a second bet."""
    return max((*(bet.id for bet in bets), *retired), default=0) + 1


def version(bet: Bet) -> str:
    """A short hash of the bet's row as the log writes it, which any change to the bet
    changes: a page sends it back, so a bet changed since the page showed it is not
    changed again from there."""
    out = io.StringIO()
    csv.writer(out, lineterminator="\n").writerow(cells(bet).values())
    return hashlib.sha256(out.getvalue().encode("utf-8")).hexdigest()[:_VERSION_DIGITS]


def merge(
    log: Sequence[Bet],
    incoming: Sequence[Bet],
    retired: Iterable[int] = (),
    removed: Iterable[Bet] = (),
    earlier: Iterable[Bet] = (),
) -> Imported:
    """Add imported bets to the log, leaving out any bet the log already holds, or held
    before it was corrected or removed.

    Two bets are the same when they were placed at the same moment at the same book, on
    the same side at the same odds for the same stake. Each bet in the log accounts for
    one such row, so importing a file twice adds nothing the second time, and two rows
    alike in one file are both kept: they can be two bets placed on the same day. Each bet
    in `removed`, those taken out of the log as its history keeps them, accounts for one
    too, so a bet removed as logged by mistake is not brought back by importing a file that
    has it; one put back in the log by hand counts once.

    A bet also accounts for its row as any of `earlier`, the rows the history keeps of it
    from before a change, in place of its row as it is now. So importing the file a bet came
    from, after its stake was corrected, does not add it again with the wrong one. Rows that
    are a bet as it is now are matched first, so each bet still accounts for one row alone.

    Each bet added is numbered after the log's and `retired`, the numbers of bets taken out.
    """
    taken = list(retired)
    numbers = {bet.id for bet in log}
    out = [bet for bet in removed if bet.id not in numbers]
    held, gone = _Rows(log), _Rows(out)
    for bet in earlier:
        (held if bet.id in numbers else gone).add_earlier(bet)
    keys = [_identity(bet) for bet in incoming]
    as_now = {place for place, key in enumerate(keys) if held.take(key)}
    bets = list(log)
    added: list[Bet] = []
    duplicates = 0
    left_out = 0
    for place, (key, bet) in enumerate(zip(keys, incoming, strict=True)):
        if place in as_now or held.take_earlier(key):
            duplicates += 1
        elif gone.take(key) or gone.take_earlier(key):
            left_out += 1
        else:
            new = bet.model_copy(update={"id": next_id(bets, taken)})
            bets.append(new)
            added.append(new)
    return Imported(bets, added, duplicates, left_out)


class _Rows:
    """The rows an import may hold of some bets, each of which accounts for one: as it is,
    or as it was before a change."""

    def __init__(self, bets: Iterable[Bet]) -> None:
        self._now: dict[_Identity, list[int]] = {}
        self._earlier: dict[_Identity, list[int]] = {}
        self._left: Counter[int] = Counter()
        for bet in bets:
            self._now.setdefault(_identity(bet), []).append(bet.id)
            self._left[bet.id] += 1

    def add_earlier(self, bet: Bet) -> None:
        """A row of one of the bets from before a change. Any other bet's is no matter."""
        self._earlier.setdefault(_identity(bet), []).append(bet.id)

    def take(self, key: _Identity) -> bool:
        """Whether a bet not accounted for yet reads as `key` now. It then is."""
        return self._take(self._now, key)

    def take_earlier(self, key: _Identity) -> bool:
        """Whether a bet not accounted for yet read as `key` before a change. It then is."""
        return self._take(self._earlier, key)

    def _take(self, rows: Mapping[_Identity, list[int]], key: _Identity) -> bool:
        for bet_id in rows.get(key, ()):
            if self._left[bet_id] > 0:
                self._left[bet_id] -= 1
                return True
        return False


def find(bets: Sequence[Bet], bet_id: int) -> Bet:
    for bet in bets:
        if bet.id == bet_id:
            return bet
    raise BetLogError(f"the log has no bet {bet_id}")


def replace(bets: Sequence[Bet], changed: Bet) -> list[Bet]:
    """The log with one bet swapped for its new version."""
    return [changed if bet.id == changed.id else bet for bet in bets]


def _identity(bet: Bet) -> _Identity:
    return (
        bet.placed,
        bet.book,
        bet.event.casefold(),
        bet.market,
        bet.selection.casefold(),
        (bet.player or "").casefold(),
        bet.point,
        bet.odds,
        bet.boost,
        bet.stake,
        bet.bonus_bet,
    )


def _column(name: str) -> str:
    """A column heading as the log names it: `Closing Odds` is `closing_odds`."""
    return "_".join(name.strip().lower().replace("-", " ").split())


def _header_problems(header: Sequence[str], importing: bool, extra: Sequence[str]) -> list[str]:
    if not header:
        return ["it is empty: the first line must name the columns"]
    needed = (*extra, *REQUIRED)
    problems = [f"it has no {name} column" for name in needed if name not in header]
    if not importing and "id" not in header:
        problems.append("it has no id column")
    known = (*extra, *COLUMNS)
    problems += [f"{name} is not a column of the bet log" for name in header if name not in known]
    problems += [
        f"the {name} column is there more than once"
        for name in dict.fromkeys(header)
        if header.count(name) > 1
    ]
    return problems


def row_problems(error: ValidationError) -> list[str]:
    """What the checks found wrong with one row, each named by its column."""
    problems = []
    for issue in error.errors():
        column = ".".join(str(part) for part in issue["loc"])
        message = issue["msg"].removeprefix("Value error, ")
        problems.append(f"{column + ': ' if column else ''}{message}")
    return problems


def report(what: str, problems: Sequence[str]) -> str:
    """The problems found in a file, one to a line, after what the file is."""
    return f"{what} has problems:\n  " + "\n  ".join(problems)


def cells(bet: Bet) -> dict[str, str]:
    """The bet's row as the log writes it, by column."""
    values: Mapping[str, object] = bet.model_dump()
    return {name: _cell(name, values[name]) for name in COLUMNS}


def moment_text(moment: datetime) -> str:
    """A time as the log writes it: in Eastern time, to the second."""
    return moment.astimezone(PENNSYLVANIA).isoformat(timespec="seconds")


def _cell(name: str, value: object) -> str:
    if name == "legs" and isinstance(value, list | tuple):
        return _legs(value)
    if value is None:
        return ""
    if isinstance(value, bool):
        return _YES_NO[value]
    if isinstance(value, datetime):
        return moment_text(value)
    return _number(name, value) if isinstance(value, float) else str(value)


def _legs(legs: Sequence[object]) -> str:
    """A parlay's legs as one cell: a JSON list, with times in Eastern time like the rest."""
    if not legs:
        return ""
    rows = [
        {key: _leg_value(value) for key, value in leg.items() if value is not None}
        for leg in legs
        if isinstance(leg, Mapping)
    ]
    return json.dumps(rows, ensure_ascii=False)


def _leg_value(value: object) -> object:
    """A time in Eastern time, and a whole number, such as odds of -170, without a decimal."""
    if isinstance(value, datetime):
        return moment_text(value)
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return value


def _number(name: str, value: float) -> str:
    if name in _MONEY:
        return f"{value:.2f}"
    if name.endswith("odds"):
        return f"{value:+.10g}"
    return f"{value:.4f}" if name == "closing_fair" else f"{value:.10g}"
