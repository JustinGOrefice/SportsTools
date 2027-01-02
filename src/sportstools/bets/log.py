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
import re
import tempfile
from collections import deque
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import TypeVar

from pydantic import ValidationError

from sportstools.bets.models import Bet, BetsError, entered, parse_moment
from sportstools.odds.names import plain_name
from sportstools.promos.models import PENNSYLVANIA

# The columns of the log, in the order they are written.
COLUMNS = tuple(Bet.model_fields)
# What an imported file must carry. Every other column has a default.
REQUIRED = ("placed", "book", "event", "market", "selection", "odds", "stake")
# Three of them that tell a bet from a line of a note, as words cannot fill them.
_TELLING = frozenset({"placed", "book", "odds"})
# A cell in quote marks as it stands in a file, and what follows it up to the next comma or the
# end of its line: nothing, where the file is written as CSV is.
_QUOTED = re.compile(r'"(?:[^"]++|"")*+"([^,\n]*)')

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


@dataclass(frozen=True)
class _Row:
    """A row of a CSV file as it stands there: the number of its first line, its lines, more
    than one when a cell has a line break, and its cells. It is `unclosed` when the file ends
    inside its last cell, whose quote mark is never closed."""

    line: int
    lines: list[str]
    cells: list[str]
    unclosed: bool


def read_rows(  # noqa: UP047 - CodeQL misreads PEP 695 type parameters
    text: str,
    what: str,
    build: Callable[[dict[str, str], int], T],
    *,
    importing: bool = False,
    extra: Sequence[str] = (),
) -> tuple[list[T], list[str]]:
    """What each row of the text of a CSV file of bets is read as, in order, and what is
    wrong with the rows, each problem named by the line its row starts on.

    The columns are the log's, headed as a spreadsheet may head them: `Closing Odds` is
    `closing_odds`. A file to import needs no `id`. `extra` are columns of the file's own
    beside the bet's, which it must have, such as the history's. A header that cannot be
    used is refused at once, naming the file as `what` does, and so is text that is not CSV.
    Empty rows are left out. A quote mark left open is named by the line it opens on, and no
    row after it is read, as they may be part of its cell.

    `build` reads one row from its filled cells, by column, and how many rows were read
    before it, or raises the checks' error for a row that cannot be used.
    """
    laid_out = _laid_out(text)
    try:
        first = next(laid_out)
        header = [_column(name) for name in first.cells]
        problems = _header_problems(header, importing, extra)
        if problems and len(first.lines) > 1:
            runs_on = f"line 1: the header runs on to line {len(first.lines)}"
            problems.insert(0, f"{runs_on}. A quote mark there may not be closed")
        if problems:
            raise BetLogError(report(what, problems))
        rows = [first, *laid_out]
    except csv.Error as error:
        # As when a quote mark left open takes the rest of a long file into one cell.
        problem = f"{error}. A quote mark there may not be closed"
        raise BetLogError(report(what, [problem])) from None
    read: list[T] = []
    for row in rows:
        at = _left_open(header, row)
        if at is not None:
            problems.append(_quote_problem(header, row, at))
            break
        filled = _filled(header, row.cells)
        if row is first or not filled:
            continue
        where = f"line {row.line}"
        if len(row.cells) > len(header):
            problems.append(f"{where}: it has more cells than the header has columns")
            continue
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
    """Rows of cells as the text of a CSV file, under a header of `columns`.

    Two kinds of cell are refused here, as the file would no longer be read once they were
    written: one longer than the reader takes, and a note with a whole row of the file on a line
    of its own, which could not be told from a quote mark left open.
    """
    out = io.StringIO()
    writer = csv.DictWriter(out, columns, lineterminator="\n")
    writer.writeheader()
    for cells_of in rows:
        _check_length(cells_of)
        writer.writerow(cells_of)
    text = out.getvalue()
    for row in _laid_out(text):
        at = _left_open(columns, row)
        if at is not None:
            raise BetLogError(
                f"bet #{row.cells[columns.index('id')]}: a line of its {columns[at]} reads "
                "as a bet of its own, so the file could not be read again. Take that line "
                "out"
            )
    return text


def _check_length(row: Mapping[str, str]) -> None:
    """Refuse a row with a cell longer than the reader takes."""
    most = csv.field_size_limit()
    for column, cell in row.items():
        # A line's end is read back as one character, whatever it was.
        length = len(_as_read(cell))
        if length > most:
            raise BetLogError(
                f"bet #{row['id']}: its {column} cannot have {length:,} characters, as the file "
                f"could not be read again. Make that {most:,} or fewer."
            )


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
    """A short hash of what tells a bet from another (`_as_written`), to know later whether a
    bet with its number is still the same one. Whatever the tool changes in a bet, the log or
    its history keeps a row that gives this. To anyone without `salt` it tells nothing of the
    bet."""
    told = json.dumps([salt, *_as_written(bet)], default=str)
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
    the same side at the same odds for the same stake. A prop's player counts as `plain_name`
    has him: an accent, a stop or a dash makes no difference, and a suffix does, as it can be
    all that tells a father from a son. Each bet in the log accounts for one such row, so
    importing a file twice adds nothing the second time, and two rows alike in one file are
    both kept: they can be two bets placed on the same day. Each bet in `removed`, those taken
    out of the log as its history keeps them, accounts for one too, so a bet removed as logged
    by mistake is not brought back by importing a file that has it; one put back in the log by
    hand counts once.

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
    """What an import knows a bet by: the bet `_as_written`, but for its player's name, which is
    as `plain_name` has it. A name with no letter that `plain_name` keeps is known by itself."""
    player = plain_name(bet.player or "") or bet.player
    return _as_written(bet.model_copy(update={"player": player}))


def _as_written(bet: Bet) -> _Identity:
    """What tells a bet from another, as the log keeps it: a time to the second, a figure to
    the digits it is written with and a line's end of one kind, so a file with more of any is
    known again. The time is in UTC, since one in the hour the clocks go back over is otherwise
    equal to none in another zone.

    The store keeps a hash of it (`known_by`). Were this to change, a form logged before the
    update and sent again after it would log its bet twice.
    """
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


def _laid_out(text: str) -> Iterator[_Row]:
    """The rows of the text of a CSV file, its header and empty lines included.

    The reader is not a strict one, which would also refuse text after the quote mark that
    closes a cell, as in `"Chiefs, Lions" and Bills` or with a space there. That is read as
    it was meant, so a quote mark left open is looked for in the rows instead (`_left_open`).
    """
    # Line ends are read as a file's are, whatever they were.
    lines = io.StringIO(text.removeprefix("\ufeff"), newline=None).readlines()
    # The empty line added at the end is a row without cells, unless the last row takes it in:
    # then the quote mark of its last cell is still open.
    reader = csv.reader([*lines, ""])
    done = 0
    try:
        for cells in reader:
            unclosed = reader.line_num > len(lines)
            yield _Row(done + 1, lines[done : reader.line_num], cells, unclosed)
            done = reader.line_num
    except csv.Error as error:
        # The cell it stopped in is in the row after the last one read.
        raise csv.Error(f"line {done + 1}: {error}") from None


def _filled(header: Sequence[str], values: Iterable[str]) -> dict[str, str]:
    """The cells of a row that hold something, by column."""
    return {name: value for name, value in zip(header, values, strict=False) if value.strip()}


def _left_open(header: Sequence[str], row: _Row) -> int | None:
    """Which cell of a row, counted from 0, opens with a quote mark that is left open, or None.

    It is the last cell of a row the file ends inside. A later quote mark can also happen to
    close it, lines further down. Most often that one opens a cell of its own, so text follows
    it, where a comma or the line's end follows one that closes a cell (`_closed_late`). If not,
    as with the one in 6' 2", the cell holds a row of the file.
    """
    if len(row.lines) == 1 and not row.unclosed:
        return None
    late = _closed_late("".join(row.lines))
    above = 0
    for at, cell in enumerate(row.cells):
        if at == late or (row.unclosed and at == len(row.cells) - 1):
            return at
        below = above + cell.count("\n")
        if below > above and _holds_a_row(header, row, at, above, below):
            return at
        above = below
    return None


def _holds_a_row(header: Sequence[str], row: _Row, at: int, above: int, below: int) -> bool:
    """Whether one of the lines cell `at` of a row goes on over, after the one it opens on, is
    itself a row of the file. `above` and `below` are the first line and the last, from 0."""
    if any(_is_bet(header, _split([line])) for line in row.lines[above + 1 : below]):
        return True
    # The last line goes on with the rest of the cell's own row, which says nothing of what is
    # before it. So that part has to have two columns that tell a bet: one alone, such as a
    # date, can begin a line of a note.
    ending = _split(row.lines[below:])
    own = header[: max(len(ending) - len(row.cells) + at, 0)]
    return len(_TELLING.intersection(own)) > 1 and _is_bet(header, ending)


def _closed_late(text: str) -> int | None:
    """The first cell of a row's text that is in quote marks over several lines and goes on
    after the one that closes it, counted from 0, or None."""
    at = start = 0
    while True:
        quoted = _QUOTED.match(text, start)
        if quoted is None and text.startswith('"', start):
            return None
        if quoted is not None and "\n" in quoted[0] and quoted[1].strip():
            return at
        comma = text.find(",", start if quoted is None else quoted.end())
        if comma < 0 or "\n" in text[start if quoted is None else quoted.end() : comma]:
            return None
        at, start = at + 1, comma + 1


def _split(lines: Iterable[str]) -> list[str]:
    """The cells of the row that some lines of a file begin with, or none when one of them is
    too long to read."""
    try:
        return next(csv.reader(lines), [])
    except csv.Error:
        return []


def _is_bet(header: Sequence[str], values: Iterable[str]) -> bool:
    """Whether a row of these cells has all that a bet needs."""
    cells = {name: value for name, value in _filled(header, values).items() if name in COLUMNS}
    # A number alone would do for a time, as the seconds since 1970, and a note can hold a
    # line of numbers.
    if not isinstance(parse_moment(cells.get("placed")), datetime):
        return False
    try:
        # An import may have no ids.
        Bet.model_validate({"id": "1"} | cells)
    except ValidationError:
        return False
    return True


def _quote_problem(header: Sequence[str], row: _Row, at: int) -> str:
    """What to say of the quote mark left open in cell `at` of a row (`_left_open`)."""
    line = row.line + sum(cell.count("\n") for cell in row.cells[:at])
    column = f"{header[at]}: " if at < len(header) else ""
    ends = row.unclosed and at == len(row.cells) - 1
    until = "" if ends else f" until line {line + row.cells[at].count(chr(10))}"
    return (
        f"line {line}: {column}the quote mark that opens here is not closed{until}. "
        "Close it at the end of the cell, or take it out"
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
