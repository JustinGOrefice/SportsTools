"""The bet log, kept as one CSV file.

CSV opens in any spreadsheet, which matters for a record that may be handed to a tax
preparer, and it is the format bets are imported in. `bets.example.csv` shows the columns.

The log holds the owner's real bets, so it stays out of the repository: `bets.csv` is
ignored by git. The file is rewritten whole and swapped into place, so a failed write
leaves the old log as it was. A bet taken out of the log, or matched to its game, given its
player, corrected or given another result in it, keeps its row as it was in the log's
history beside it (`bets/history.py`), which is read and written as the log is.
"""

import contextlib
import csv
import hashlib
import io
import json
import tempfile
from collections import deque
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import TypeVar

from pydantic import ValidationError

from sportstools.bets.models import Bet, BetsError, entered
from sportstools.promos.models import PENNSYLVANIA

# The columns of the log, in the order they are written.
COLUMNS = tuple(Bet.model_fields)
# What an imported file must carry. Every other column has a default.
REQUIRED = ("placed", "book", "event", "market", "selection", "odds", "stake")

_YES_NO = {True: "yes", False: "no"}
_MONEY = frozenset({"stake", "payout", "boost_cap"})
# How many hex digits of a bet's hash are kept, as its version and by `known_by`: enough that
# another bet, or a change to this one, all but never gives the same.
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
    used is refused at once, naming the file as `what` does, and so is text that is not CSV.
    Empty rows are left out.

    `build` reads one row from its filled cells, by column, and how many rows were read
    before it, or raises the checks' error for a row that cannot be used.
    """
    reader = csv.DictReader(io.StringIO(text.removeprefix("\ufeff")))
    try:
        header = [_column(name) for name in reader.fieldnames or ()]
        problems = _header_problems(header, importing, extra)
        if problems:
            raise BetLogError(report(what, problems))
        rows = [(f"line {reader.line_num}", raw) for raw in reader]
    except csv.Error as error:
        # As when a quote mark left open takes the rest of a long file into one cell. The line
        # number is that of the last row read, so the row with the cell starts after it.
        problem = f"line {reader.line_num + 1}: {error}. A quote mark there may not be closed"
        raise BetLogError(report(what, [problem])) from None
    read: list[T] = []
    for where, raw in rows:
        values = [raw.get(name) or "" for name in reader.fieldnames or ()]
        if not any(value.strip() for value in values):
            continue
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
    ids it carries, and the caller renumbers the ones it keeps. Their odds and closing odds
    are held to the limit past which odds typed in are taken to be a typo. The log's own rows
    are not.
    """
    context = entered("odds", "closing_odds") if number else None

    def read_bet(values: dict[str, str], before: int) -> Bet:
        return Bet.model_validate(
            values | ({"id": str(before + 1)} if number else {}), context=context
        )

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


def known_by(bet: Bet, salt: str) -> str:
    """A short hash of what an import knows a bet by (`_identity`), to tell later whether a
    bet with its number is still the same one. Whatever the tool changes in a bet, the log or
    its history keeps a row that gives this. To anyone without `salt` it tells nothing of the
    bet."""
    told = json.dumps([salt, *_identity(bet)], default=str)
    return hashlib.sha256(told.encode("utf-8")).hexdigest()[:_VERSION_DIGITS]


def merge(
    log: Sequence[Bet],
    incoming: Sequence[Bet],
    retired: Iterable[int] = (),
    removed: Iterable[Bet] = (),
    earlier: Iterable[Bet] = (),
) -> Imported:
    """Add imported bets to the log, leaving out any bet the log already holds, or held
    before it was changed or removed.

    Two bets are the same when they were placed at the same moment at the same book, on
    the same side at the same odds for the same stake. Each bet in the log accounts for
    one such row, so importing a file twice adds nothing the second time, and two rows
    alike in one file are both kept: they can be two bets placed on the same day. Each bet
    in `removed`, those taken out of the log as its history keeps them, accounts for one
    too, so a bet removed as logged by mistake is not brought back by importing a file that
    has it; one put back in the log by hand counts once.

    A bet accounts for its row as it is now, or as any of `earlier`, the rows the history
    keeps of it from before a change. So importing the file a bet came from, after its stake
    was corrected, does not add it again with the wrong one, nor in the owner's own words
    after it was matched to its game. The rows are shared out among the bets so that as many
    as can be are left out, and each bet's own first row always is (`_accounted`).

    Each bet added is numbered after the log's and `retired`, the numbers of bets taken out.
    """
    taken = list(retired)
    numbers = {bet.id for bet in log}
    out = [bet for bet in removed if bet.id not in numbers]
    accounted = _accounted(incoming, [*log, *out], earlier)
    bets = list(log)
    added: list[Bet] = []
    duplicates = 0
    left_out = 0
    for place, bet in enumerate(incoming):
        if place not in accounted:
            new = bet.model_copy(update={"id": next_id(bets, taken)})
            bets.append(new)
            added.append(new)
        elif accounted[place] in numbers:
            duplicates += 1
        else:
            left_out += 1
    return Imported(bets, added, duplicates, left_out)


def _accounted(
    incoming: Sequence[Bet], bets: Iterable[Bet], earlier: Iterable[Bet]
) -> dict[int, int]:
    """The imported rows that are one of `bets`, by their places in the file, each with the
    number of the bet it is. A bet is one row at most: as it is now, or as it was in one of
    `earlier`, which can have rows of other bets too.

    Each bet first takes the row it was first logged as, the one a file it came from has:
    that is never added again, whatever became of the bet since. Then it takes one it reads
    as now, and the rows left are shared out so that as many as can be are taken
    (`_share`). A row once taken stays taken.
    """
    keys = [_identity(bet) for bet in incoming]
    places: dict[_Identity, deque[int]] = {}
    for place, identity in enumerate(keys):
        places.setdefault(identity, deque()).append(place)
    now = {bet.id: _identity(bet) for bet in bets}
    first: dict[int, _Identity] = {}
    reads_as: dict[_Identity, list[int]] = {}
    for number, identity in now.items():
        reads_as.setdefault(identity, []).append(number)
    for bet in earlier:
        if bet.id in now:
            first.setdefault(bet.id, _identity(bet))
            reads_as.setdefault(_identity(bet), []).append(bet.id)
    row_of: dict[int, int] = {}
    bet_of: dict[int, int] = {}
    for reading in (now | first, now):
        for number, identity in reading.items():
            if number not in row_of and places.get(identity):
                place = places[identity].popleft()
                bet_of[place], row_of[number] = number, place
    for place in range(len(keys)):
        if place not in bet_of:
            _share(place, keys, reads_as, row_of, bet_of)
    return bet_of


def _share(
    place: int,
    keys: Sequence[_Identity],
    reads_as: Mapping[_Identity, Sequence[int]],
    row_of: dict[int, int],
    bet_of: dict[int, int],
) -> None:
    """Find a bet for the row at `place`, if the rows can be shared out among the bets so
    that it has one and none loses its own.

    Two bets can come to read alike once one is changed, so each bet's first match could
    leave a row over that another choice would not: a stake of 10 corrected to 20 beside
    another bet of 20. So a row with no bet left asks the bets it could be whether their rows
    can move to another, and theirs in turn: one row's step of a maximum matching.
    """
    reached: dict[int, int] = {}
    rows = deque([place])
    while rows:
        row = rows.popleft()
        choices = [number for number in reads_as.get(keys[row], ()) if number not in reached]
        reached.update(dict.fromkeys(choices, row))
        free = next((number for number in choices if number not in row_of), None)
        if free is None:
            rows.extend(row_of[number] for number in choices)
            continue
        # Give the free bet to the row that reached it, and that row's own to the next.
        number: int | None = free
        while number is not None:
            row = reached[number]
            previous = bet_of.get(row)
            bet_of[row], row_of[number] = number, row
            number = previous
        return


def find(bets: Sequence[Bet], bet_id: int) -> Bet:
    for bet in bets:
        if bet.id == bet_id:
            return bet
    raise BetLogError(f"the log has no bet {bet_id}")


def replace(bets: Sequence[Bet], changed: Bet) -> list[Bet]:
    """The log with one bet swapped for its new version."""
    return [changed if bet.id == changed.id else bet for bet in bets]


def _identity(bet: Bet) -> _Identity:
    """What an import knows a bet by, as the log keeps it: a time to the second, a figure to
    the digits it is written with and a line's end of one kind, so a file with more of any is
    known again. The time is in UTC, since one in the hour the clocks go back over is otherwise
    equal to none in another zone."""
    return (
        bet.placed.astimezone(UTC).replace(microsecond=0),
        bet.book,
        _as_read(bet.event).casefold(),
        _as_read(bet.market),
        _as_read(bet.selection).casefold(),
        _as_read(bet.player or "").casefold(),
        _as_kept(bet.point),
        _as_kept(bet.odds),
        _as_kept(bet.boost),
        bet.stake,
        bet.bonus_bet,
    )


def _as_read(text: str) -> str:
    """Words as the log reads them back, which takes any line's end as a plain one."""
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _as_kept(value: float | None) -> float | None:
    """A line, odds or a boost to the digits `_number` writes it with."""
    return None if value is None else float(f"{value:.10g}")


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
