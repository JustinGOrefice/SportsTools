import csv
import io
import re
from collections.abc import Sequence
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from sportstools.bets import log
from sportstools.bets.log import (
    COLUMNS,
    BetLogError,
    find,
    known_by,
    merge,
    next_id,
    parse_bets,
    read_import,
    read_log,
    render_csv,
    replace,
    version,
    write_log,
)
from sportstools.bets.models import Bet
from sportstools.promos.models import PENNSYLVANIA
from tests.bets.builders import GAME, NOW, bet, settled
from tests.odds.fakes import EVENT_ID

EXAMPLE = Path(__file__).parents[2] / "bets.example.csv"

# The columns of a log written before a boost could be logged.
OLD_COLUMNS = [
    "id",
    "placed",
    "book",
    "sport",
    "event",
    "kickoff",
    "market",
    "selection",
    "player",
    "point",
    "odds",
    "stake",
    "bonus_bet",
    "result",
    "payout",
    "settled",
    "event_id",
    "closing_odds",
    "closing_point",
    "closing_fair",
    "closing_seen",
    "notes",
]

IMPORT = """\
Placed,Book,Event,Market,Selection,Point,Odds,Stake,Bonus Bet,Result
2026-12-10 16:00,fanduel,Cowboys at Chiefs,spreads,Kansas City Chiefs,-6.5,-110,20,no,
12/11/2026 9:30 AM,draftkings,Green Bay Packers at Detroit Lions,h2h,Detroit Lions,,150,40,yes,won
,,,,,,,,,
"""

# The most characters a cell can have and still be read back.
LONGEST = 131_072
# A log of four bets, each with a note that needs no quote marks.
FOUR = render_csv([bet(id=number, notes=f"note {number}") for number in range(1, 5)])
CLOSE_IT = "Close it at the end of the cell, or take it out"

# Where the notes can stand among the columns of a file to import: last, as in the log, first,
# or with some of what tells a bet from a note before them and the rest after them.
LAYOUTS = [
    "placed,book,event,market,selection,odds,stake,notes",
    "notes,placed,book,event,market,selection,odds,stake",
    "placed,book,event,market,selection,notes,odds,stake",
    "placed,event,market,notes,book,selection,odds,stake",
    "book,event,market,selection,notes,placed,odds,stake",
    "odds,stake,event,market,selection,notes,placed,book",
]

# Notes as a spreadsheet can hold them, all in quote marks once they are written. None of
# their lines is a bet, though some have commas, numbers, a date or a book where a bet does.
SEVERAL_LINES = [
    "took the points, then hedged\nhalf of it, at the half",
    'he said "take it",\n\n"or leave it"\n',
    "\n, a, b, c, d, e, f, g, h\n",
    "quarters, 7, 140, 3\n7, 3, 10, 7, 0, 140, 3, 21\n7, 140, 3",
    "1,2,140,20\n2,140,20",
    "hedged, 2026-12-10\nhedged, fanduel\nhedged, 2026-12-10",
    "2026-12-10, fanduel, A game, h2h\n2026-12-11, fanduel, A game, h2h",
    # The end of a bet, under the columns after the notes.
    "hedged at FanDuel, 12/10/2026, +120, 50\nthen let it ride",
    "hedged, FanDuel, +120, 50\nhedged, FanDuel, Home Team, +120, 50",
]


def text_of(notes: Sequence[str], columns: str, **dialect: Any) -> str:
    """A file with a bet for each note and these columns, as a spreadsheet writes it."""
    out = io.StringIO()
    writer = csv.DictWriter(out, columns.split(","), extrasaction="ignore", **dialect)
    writer.writeheader()
    writer.writerows(log.cells(bet()) | {"notes": note} for note in notes)
    return out.getvalue()


def refusal(text: str, *, number: bool = False) -> list[str]:
    """What is said of a file that is refused, a line for each problem."""
    with pytest.raises(BetLogError) as refused:
        parse_bets(text, number=number)
    return str(refused.value).splitlines()


def test_the_example_file_is_a_log_that_shows_every_result() -> None:
    bets = read_log(EXAMPLE)

    assert {bet.result for bet in bets} == {"open", "won", "lost", "push", "cash_out"}
    assert any(bet.bonus_bet for bet in bets)
    assert any(bet.closing_odds is not None for bet in bets)
    assert any(bet.boost is not None and bet.boost_cap is not None for bet in bets)
    # The examples are made up, and are dated in a year no real bet is in.
    assert {bet.placed.year for bet in bets} == {2030}
    assert EXAMPLE.read_text(encoding="utf-8") == render_csv(bets)


def test_the_log_is_written_and_read_back_unchanged(tmp_path: Path) -> None:
    path = tmp_path / "logs" / "bets.csv"
    bets = [
        bet(notes='Said "take the points", then did'),
        settled("cash_out", id=2, payout=14.5, odds=152.5, bonus_bet=True, kickoff=None),
        bet(
            id=3,
            closing_odds=-105,
            closing_point=-7.5,
            closing_fair=0.4875,
            closing_seen=NOW,
            market="totals",
            selection="Over",
            point=47,
            event_id=None,
        ),
    ]

    write_log(path, bets)

    assert read_log(path) == bets
    lines = path.read_text(encoding="utf-8").splitlines()
    assert lines[0] == ",".join(COLUMNS)
    assert lines[2].startswith("2,2026-12-10T16:00:00-05:00,fanduel,americanfootball_nfl,")
    assert ",+152.5,,,20.00,yes,cash_out,14.50,2026-12-13T16:00:00-05:00," in lines[2]
    assert [path.name for path in path.parent.iterdir()] == ["bets.csv"]


def test_a_failed_write_leaves_the_old_log(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "bets.csv"
    write_log(path, [bet()])

    def fail(self: Path, target: Path) -> Path:
        raise PermissionError("in use")

    monkeypatch.setattr(Path, "replace", fail)

    with pytest.raises(BetLogError, match=r"could not be written \(PermissionError\)"):
        write_log(path, [bet(), bet(id=2)])

    assert read_log(path) == [bet()]
    assert [path.name for path in tmp_path.iterdir()] == ["bets.csv"]


def test_a_missing_log_is_an_error_unless_it_may_be_empty(tmp_path: Path) -> None:
    path = tmp_path / "bets.csv"

    assert read_log(path, missing_ok=True) == []
    with pytest.raises(BetLogError, match=r"there is no bet log at .*bets\.csv yet"):
        read_log(path)


def test_a_log_that_cannot_be_read_is_reported(tmp_path: Path) -> None:
    (tmp_path / "bets.csv").write_bytes(b"\xff\xfe\x00")

    with pytest.raises(BetLogError, match=r"could not be read \(UnicodeDecodeError\)"):
        read_log(tmp_path / "bets.csv")
    with pytest.raises(BetLogError, match=r"could not be read \(UnicodeDecodeError\)"):
        read_import(tmp_path / "bets.csv")
    with pytest.raises(BetLogError, match=r"absent.csv could not be read \(FileNotFoundError\)"):
        read_import(tmp_path / "absent.csv")


def test_an_import_takes_a_spreadsheet_s_headings_and_dates(tmp_path: Path) -> None:
    path = tmp_path / "from-a-spreadsheet.csv"
    path.write_text("﻿" + IMPORT, encoding="utf-8")

    first, second = read_import(path)

    assert first == bet(event_id=None, kickoff=None, event="Cowboys at Chiefs")
    assert (second.id, second.odds, second.bonus_bet, second.result) == (2, 150, True, "won")
    assert second.placed.isoformat() == "2026-12-11T09:30:00-05:00"


def test_an_import_ignores_the_ids_in_the_file() -> None:
    text = "id," + IMPORT.splitlines()[0] + "\n" + "7," + IMPORT.splitlines()[1] + "\n"

    assert [bet.id for bet in parse_bets(text, number=True)] == [1]


def test_every_problem_in_a_file_is_reported_with_its_line() -> None:
    text = (
        "id,placed,book,event,market,selection,odds,stake,result\n"
        "1,2026-12-10,fanduel,A game,h2h,Home Team,-110,20,\n"
        "1,2026-12-10,betrivers,A game,h2h,Home Team,50,20,\n"
        "3,2026-12-10,fanduel,A game,h2h,Home Team,-110,20,cash_out\n"
        "4,2026-12-10,fanduel,A game,h2h,Home Team,-110,20,won,extra\n"
    )

    with pytest.raises(BetLogError) as caught:
        parse_bets(text)

    assert str(caught.value).splitlines() == [
        "the bet log has problems:",
        "  line 3: book: Input should be 'fanduel', 'draftkings', 'betmgm' or 'fanatics'",
        ("  line 3: odds: American odds are at least +100 or at most -100, not 50.0"),
        "  line 4: a cashed-out bet needs its payout",
        "  line 5: it has more cells than the header has columns",
    ]


def test_an_import_refuses_odds_past_the_limit_that_the_log_reads() -> None:
    leg = (
        '"[{""event"": ""A game"", ""event_id"": ""e1"", ""kickoff"": ""2026-12-13"", '
        '""market"": ""h2h"", ""selection"": ""Home Team"", ""closing_odds"": -250000, '
        '""closing_seen"": ""2026-12-13""}]"'
    )
    text = (
        "id,placed,book,event,market,selection,odds,stake,closing_odds,closing_seen,"
        "leg_count,legs\n"
        "1,2026-12-10,fanduel,A game,h2h,Home Team,-1000000,20,,,,\n"
        "2,2026-12-10,fanduel,A game,h2h,Home Team,-110,20,+100001,2026-12-13,,\n"
        f"3,2026-12-10,fanduel,Two games,parlay,Both teams,+100000,5,,,2,{leg}\n"
        "4,2026-12-10,fanduel,A game,h2h,Home Team,-100000,20,,,,\n"
    )
    typo = "are past the limit of -100,000 or +100,000, so they are taken to be a typo"

    with pytest.raises(BetLogError) as caught:
        parse_bets(text, what="bets.csv", number=True)
    # A log that has them, from before they were refused, still reads.
    logged = parse_bets(text)

    assert str(caught.value).splitlines() == [
        "bets.csv has problems:",
        f"  line 2: odds: odds of -1,000,000 {typo}",
        f"  line 3: closing_odds: odds of +100,001 {typo}",
        f"  line 4: legs.0.closing_odds: odds of -250,000 {typo}",
    ]
    assert [bet.odds for bet in logged] == [-1_000_000, -110, 100_000, -100_000]


def test_the_same_id_twice_is_a_problem() -> None:
    row = "1,2026-12-10,fanduel,A game,h2h,Home Team,-110,20\n"

    with pytest.raises(BetLogError, match="bet 1 is in the file more than once"):
        parse_bets("id,placed,book,event,market,selection,odds,stake\n" + row + row)


@pytest.mark.parametrize(
    ("header", "problem"),
    [
        ("", "it is empty: the first line must name the columns"),
        ("placed,book,event,market,selection,odds", "it has no stake column"),
        ("placed,book,event,market,selection,odds,stake", "it has no id column"),
        ("id,placed,book,event,market,selection,odds,stake,profit", "profit is not a column"),
        ("id,placed,book,event,market,selection,odds,stake,Stake", "the stake column is there"),
    ],
)
def test_a_header_that_cannot_be_used_is_reported(header: str, problem: str) -> None:
    with pytest.raises(BetLogError, match=problem):
        parse_bets(header + "\n")


@pytest.mark.parametrize(("before", "line"), [("", 1), (render_csv([bet()]), 3)])
def test_a_cell_too_long_to_read_is_reported_with_the_line_its_row_starts_on(
    before: str, line: int
) -> None:
    # A quote mark left open takes the rest of the file into one cell.
    text = before + '"' + "x,\n" * 50_000

    with pytest.raises(BetLogError) as caught:
        parse_bets(text)

    assert str(caught.value).splitlines() == [
        "the bet log has problems:",
        (
            f"  line {line}: field larger than field limit (131072). A quote mark there may "
            "not be closed"
        ),
    ]


@pytest.mark.parametrize("ends", ["\n", "\r\n"])
@pytest.mark.parametrize("start", ["", "\ufeff"])
@pytest.mark.parametrize("after", ["", "\n\n", ",,,\n"])
def test_a_quote_mark_left_open_is_refused_by_the_line_it_opens_on(
    tmp_path: Path, start: str, after: str, ends: str
) -> None:
    path = tmp_path / "bets.csv"
    text = start + FOUR.replace("note 2", '"note 2') + after
    path.write_bytes(text.replace("\n", ends).encode())
    problem = f"  line 3: notes: the quote mark that opens here is not closed. {CLOSE_IT}"

    with pytest.raises(BetLogError) as read:
        read_log(path)
    with pytest.raises(BetLogError) as imported:
        read_import(path)

    assert str(read.value).splitlines() == [f"the bet log at {path} has problems:", problem]
    assert str(imported.value).splitlines() == [f"{path} has problems:", problem]


@pytest.mark.parametrize(
    ("text", "where"),
    [
        (FOUR.replace(f",{EVENT_ID},", f',"{EVENT_ID},', 1), "line 2: event_id: "),
        (FOUR.replace("\n3,", "\n\n\n3,").replace("note 3", '"note 3'), "line 6: notes: "),
        # The row's event is on two lines, and the quote mark opens on the second.
        (FOUR.replace(GAME, '"one\ntwo"', 1).replace("note 1", '"note 1'), "line 3: notes: "),
        # In a cell past the last column, which has no name.
        (FOUR.replace("note 2", 'note 2,"more'), "line 3: "),
        # In the last row, where it takes in nothing: the file may have been cut short.
        (FOUR.replace("note 4\n", '"note 4'), "line 5: notes: "),
        # In the header of a log with no bets.
        (render_csv([]).replace("notes", '"notes'), "line 1: notes: "),
    ],
)
def test_a_quote_mark_left_open_is_found_wherever_it_is(text: str, where: str) -> None:
    found = refusal(text)

    assert found == [
        "the bet log has problems:",
        f"  {where}the quote mark that opens here is not closed. {CLOSE_IT}",
    ]


@pytest.mark.parametrize("closed_on", [4, 5])
@pytest.mark.parametrize(
    ("column", "typed"),
    [
        ("notes", '"tailed a friend, then hedged"'),
        ("notes", '"all of it"'),
        ("notes", "on a receiver of 6' 2\""),
        ("notes", 'said "yes", then no'),
        ("event", '"Cowboys, Chiefs"'),
    ],
)
def test_a_quote_mark_that_a_later_one_closes_is_refused_too(
    column: str, typed: str, closed_on: int
) -> None:
    lines = FOUR.replace("note 2", '"note 2, and more').splitlines(keepends=True)
    cell = GAME if column == "event" else f"note {closed_on - 1}"
    lines[closed_on - 1] = lines[closed_on - 1].replace(cell, typed)

    found = refusal("".join(lines))

    assert found == [
        "the bet log has problems:",
        (
            "  line 3: notes: the quote mark that opens here is not closed until line "
            f"{closed_on}. {CLOSE_IT}"
        ),
    ]


@pytest.mark.parametrize("closed_on", [3, 4])
@pytest.mark.parametrize("columns", LAYOUTS)
def test_a_bet_in_a_note_is_found_wherever_the_notes_are(columns: str, closed_on: int) -> None:
    notes = ["note 1", "note 2", "note 3"]
    plain = text_of(notes, columns)
    # The quote mark opens before the first note and closes at one further down.
    text = plain.replace("note 1", '"note 1, and more').replace(
        f"note {closed_on - 1}", f'"note {closed_on - 1}"'
    )

    found = refusal(text, number=True)

    assert [each.notes for each in parse_bets(plain, number=True)] == notes
    assert found == [
        "the bet log has problems:",
        (
            "  line 2: notes: the quote mark that opens here is not closed until line "
            f"{closed_on}. {CLOSE_IT}"
        ),
    ]


@pytest.mark.parametrize(
    ("text", "opens", "closes"),
    [
        # The event of the bet with the note is on two lines too.
        (
            FOUR.replace(GAME, '"one\ntwo"', 1)
            .replace("note 1", '"note 1')
            .replace("note 2", '"note 2"'),
            3,
            4,
        ),
        # The row it closes on has a problem of its own, and the one between them has none.
        (
            FOUR.replace("note 2", '"note 2')
            .replace("4,2026", "4,never")
            .replace("note 4", '"note 4"'),
            3,
            5,
        ),
        # The quote mark taken out is the one that closed a note of two lines, and what tells
        # its bet from a note comes after the notes, on the second.
        (text_of(["one\ntwo", '"three"'], f"id,{LAYOUTS[5]}").replace('two"', "two"), 2, 4),
        # The event of the bet it closes on is on two lines, and comes after the notes.
        (
            text_of(["note 1", "note 2"], "id,placed,book,notes,event,market,selection,odds,stake")
            .replace("note 1", '"note 1')
            .replace(f"note 2,{GAME}", '"note 2","one\ntwo"'),
            2,
            3,
        ),
    ],
)
def test_a_bet_in_a_note_is_found_when_cells_are_on_two_lines(
    text: str, opens: int, closes: int
) -> None:
    found = refusal(text)

    assert found == [
        "the bet log has problems:",
        (
            f"  line {opens}: notes: the quote mark that opens here is not closed until line "
            f"{closes}. {CLOSE_IT}"
        ),
    ]


@pytest.mark.parametrize(
    "text",
    [
        # A quote mark on a line of its own after the note, and a later note in quote marks.
        """odds,stake,notes,placed,book,event,market,selection
-110,20,"half now
"",12/9/2026,fanduel,Game one,h2h,Home
+150,50,"he said ""yes""\",12/10/2026,draftkings,Game two,h2h,Away
""",
        # Empty cells written as two quote marks, as some programs do.
        """odds,stake,notes,player,placed,book,event,market,selection
-110,20,"half now,"",12/9/2026,fanduel,Game one,h2h,Home
+150,50,"all of it","",12/10/2026,draftkings,Game two,h2h,Away
""",
    ],
)
def test_a_bet_is_not_lost_where_doubled_quote_marks_hide_the_open_one(text: str) -> None:
    found = refusal(text, number=True)

    line = 3 if "player" in text else 4
    assert found[1:] == [
        f"  line 2: notes: the quote mark that opens here is not closed until line {line}. "
        f"{CLOSE_IT}"
    ]


def test_text_after_a_note_of_several_lines_is_refused() -> None:
    """It looks the same as a quote mark that opens a later note and closes this one."""
    found = refusal(FOUR.replace("note 2", '"yes,\nthen no" he said'))

    assert found[1:] == [
        f"  line 3: notes: the quote mark that opens here is not closed until line 4. {CLOSE_IT}"
    ]


@pytest.mark.parametrize("after", ["", "\nand more"])
def test_a_note_with_a_row_of_the_file_on_one_of_its_lines_is_refused(after: str) -> None:
    row = FOUR.splitlines()[3]

    found = refusal(FOUR.replace("note 2", f'"as it was:\n{row}{after}"'))

    closes = 5 if after else 4
    assert found[1:] == [
        f"  line 3: notes: the quote mark that opens here is not closed until line {closes}. "
        f"{CLOSE_IT}"
    ]


def test_the_first_of_two_quote_marks_left_open_is_the_one_named() -> None:
    lines = FOUR.splitlines(keepends=True)
    lines[2] = lines[2].replace(EVENT_ID, f'"{EVENT_ID}')
    lines[3] = lines[3].replace(EVENT_ID, '"x"').replace("note 3", '"note 3')

    found = refusal("".join(lines))

    assert found[1:] == [
        (
            "  line 3: event_id: the quote mark that opens here is not closed until line 4. "
            f"{CLOSE_IT}"
        )
    ]


def test_the_rows_after_a_quote_mark_left_open_are_not_reported() -> None:
    text = (
        FOUR.replace("fanduel", "betrivers", 1)
        .replace("note 2", '"note 2')
        .replace("note 3", '"note 3"')
        .replace("note 4", "note 4, and more")
    )

    found = refusal(text)

    assert [problem.partition(": ")[0] for problem in found[1:]] == ["  line 2", "  line 3"]


@pytest.mark.parametrize("columns", LAYOUTS)
@pytest.mark.parametrize("quoting", [csv.QUOTE_MINIMAL, csv.QUOTE_ALL])
@pytest.mark.parametrize("ends", ["\n", "\r\n"])
def test_a_note_of_several_lines_is_read_as_a_spreadsheet_writes_it(
    tmp_path: Path, columns: str, quoting: int, ends: str
) -> None:
    path = tmp_path / "from-a-spreadsheet.csv"
    text = text_of(SEVERAL_LINES, columns, quoting=quoting, lineterminator=ends)
    path.write_bytes(f"\ufeff{text}".encode())

    read = read_import(path)

    assert [each.notes for each in read] == [note.strip() for note in SEVERAL_LINES]
    assert {each.event for each in read} == {GAME}


def test_the_log_reads_back_a_note_of_several_lines(tmp_path: Path) -> None:
    path = tmp_path / "bets.csv"
    bets = [bet(id=number, notes=note) for number, note in enumerate(SEVERAL_LINES, 1)]

    write_log(path, bets)

    assert read_log(path) == bets


@pytest.mark.parametrize(
    ("typed", "read"),
    [
        ("on a receiver of 6' 2\"", "on a receiver of 6' 2\""),
        ('said "yes" to it', 'said "yes" to it'),
        (' "yes"', '"yes"'),
        ('"yes" he said', "yes he said"),
        ('"yes, then no" ', "yes, then no"),
        # A blank after the quote mark that closes a note of several lines.
        ('"yes,\nthen no" ', "yes,\nthen no"),
    ],
)
def test_a_quote_mark_typed_by_hand_is_read_as_before(typed: str, read: str) -> None:
    found = parse_bets(FOUR.replace("note 2", typed))

    assert [each.notes for each in found] == ["note 1", read, "note 3", "note 4"]


def test_a_cell_typed_by_hand_is_read_beside_a_note_of_several_lines() -> None:
    text = FOUR.replace("note 1", '"one\ntwo"').replace(GAME, '"Chiefs" at home', 1)

    found = parse_bets(text)

    assert (found[0].event, found[0].notes) == ("Chiefs at home", "one\ntwo")


def test_a_note_before_cells_too_long_to_read_as_one_is_read() -> None:
    # The note's last line is its closing quote mark alone. Read by itself that opens a cell,
    # which the rest of the row then makes longer than the reader takes.
    words = "x" * 70_000
    row = f'"one\n",2026-12-10,fanduel,{words},h2h,{words},-110,20\n'

    (only,) = parse_bets(f"{LAYOUTS[1]}\n{row}", number=True)

    assert (only.notes, only.event, only.selection) == ("one", words, words)


def test_a_problem_is_named_by_the_line_its_row_starts_on() -> None:
    text = FOUR.replace("note 2", '"one\ntwo"').replace("2,2026", "2,never")

    found = refusal(text)

    assert [problem.partition(": ")[0] for problem in found[1:]] == ["  line 3"]


def test_a_header_that_runs_on_says_a_quote_mark_may_be_open() -> None:
    header, rest = FOUR.split("\n", 1)
    runs_on = f'{header[: -len("notes")]}"notes\n{rest}'.replace("note 2", '"note 2"')

    found = refusal(runs_on)

    assert (
        found[1] == "  line 1: the header runs on to line 3. A quote mark there may not be closed"
    )
    assert found[2].endswith("is not a column of the bet log")
    # A heading with a line break in it is read as before.
    headed = parse_bets(FOUR.replace("closing_odds", '"Closing\nOdds"', 1))
    assert len(headed) == 4


@pytest.mark.parametrize("ends", ["\n", "\r\n", "\r"])
def test_a_note_with_a_row_of_the_log_in_it_is_not_written(tmp_path: Path, ends: str) -> None:
    path = tmp_path / "bets.csv"
    write_log(path, [bet(), bet(id=2)])
    before = path.read_bytes()
    row = render_csv([bet(id=3)]).splitlines()[1]

    with pytest.raises(BetLogError) as refused:
        write_log(path, [bet(), bet(id=2, notes=f"as it was:{ends}{row}")])

    assert str(refused.value) == (
        "bet #2: a line of its notes reads as a bet of its own, so the file could not be read "
        "again. Take that line out"
    )
    assert path.read_bytes() == before
    # On the note's first line it is a note like any other.
    write_log(path, [bet(), bet(id=2, notes=row)])
    assert read_log(path)[1].notes == row


@pytest.mark.parametrize("words", ["x", '"', "x\n", "x\r\n"])
def test_a_note_too_long_to_read_back_is_not_written(tmp_path: Path, words: str) -> None:
    path = tmp_path / "bets.csv"
    read = words.replace("\r\n", "\n")
    longest = words * (LONGEST // len(read) - 1) + "x" * len(read)
    write_log(path, [bet(), bet(id=2, notes=longest)])
    before = path.read_bytes()

    with pytest.raises(BetLogError) as refused:
        write_log(path, [bet(), bet(id=2, notes=longest + "x")])

    assert str(refused.value) == (
        "bet #2: its notes cannot have 131,073 characters, as the file could not be read again. "
        "Make that 131,072 or fewer."
    )
    assert path.read_bytes() == before
    assert read_log(path)[1].notes == longest.replace("\r\n", "\n")


def test_any_cell_too_long_to_read_back_is_named(tmp_path: Path) -> None:
    path = tmp_path / "bets.csv"

    with pytest.raises(BetLogError, match="bet #1: its selection cannot have 131,073 characters"):
        write_log(path, [bet(market="futures", point=None, selection="x" * (LONGEST + 1))])

    assert not path.exists()


def test_an_import_needs_no_id_column() -> None:
    assert parse_bets("placed,book,event,market,selection,odds,stake\n", number=True) == []


def test_importing_adds_what_is_new_and_numbers_it_after_the_log() -> None:
    held = [bet(id=4)]
    new = bet(id=1, selection="Dallas Cowboys", point=6.5)

    result = merge(held, [bet(id=2), new])

    assert result.added == [new.model_copy(update={"id": 5})]
    assert result.bets == [*held, *result.added]
    assert result.duplicates == 1


def test_an_import_numbers_its_bets_after_those_removed_from_the_log() -> None:
    held = [bet(id=4)]
    new = bet(id=1, selection="Dallas Cowboys", point=6.5)

    result = merge(held, [new, bet(id=2, point=7.5)], retired=[3, 6])

    assert [added.id for added in result.added] == [7, 8]


def test_two_rows_alike_in_one_file_are_two_bets() -> None:
    # A spreadsheet that holds only the date gives two bets of one day the same moment.
    twice = [bet(id=1), bet(id=2)]

    first = merge([], twice)
    again = merge(first.bets, twice)
    third = merge(first.bets, [*twice, bet(id=3)])

    assert [added.id for added in first.added] == [1, 2]
    assert first.duplicates == 0
    assert (again.added, again.duplicates) == ([], 2)
    # A third row alike is one more bet than the log holds.
    assert ([added.id for added in third.added], third.duplicates) == ([3], 2)


def test_an_import_leaves_out_a_bet_removed_from_the_log() -> None:
    held = [bet(id=1)]
    removed = bet(id=2, selection="Dallas Cowboys", point=6.5)
    imported = [bet(id=1), removed.model_copy(update={"id": 2}), bet(id=3, point=7.5)]

    result = merge(held, imported, retired=[2], removed=[removed])

    assert [(added.id, added.point) for added in result.added] == [(3, 7.5)]
    assert (result.duplicates, result.removed) == (1, 1)


def test_a_removed_bet_put_back_in_the_log_by_hand_counts_once() -> None:
    # Two rows alike are two bets of one day. One was removed and put back by hand.
    twice = [bet(id=1), bet(id=2)]

    result = merge([bet(id=1)], twice, retired=[1], removed=[bet(id=1)])

    assert [added.id for added in result.added] == [2]
    assert (result.duplicates, result.removed) == (1, 0)


def test_two_rows_alike_one_of_them_removed_are_left_out_once_each() -> None:
    twice = [bet(id=1), bet(id=2)]

    result = merge([bet(id=1)], [*twice, bet(id=3)], retired=[2], removed=[bet(id=2)])

    assert [added.id for added in result.added] == [3]
    assert (result.duplicates, result.removed) == (1, 1)


def test_an_import_knows_a_bet_corrected_since_by_its_earlier_rows() -> None:
    # Bet 1 was logged at a stake of 20, then corrected to 25 and to 30.
    now = bet(id=1, stake=30)
    earlier = [bet(id=1, stake=20), bet(id=1, stake=25)]

    results = [merge([now], [row], earlier=earlier) for row in (now, *earlier)]
    file = [bet(id=1, stake=30), bet(id=2, stake=20)]
    both = [merge([now], rows, earlier=earlier) for rows in (file, file[::-1])]

    assert [(result.added, result.duplicates) for result in results] == [([], 1)] * 3
    # One bet accounts for one row. The row it was corrected from is its own, whichever comes
    # first in the file, so the other is a second bet: a wrong stake never comes back.
    assert [[(added.id, added.stake) for added in result.added] for result in both] == [
        [(2, 30)],
        [(2, 30)],
    ]
    assert [result.duplicates for result in both] == [1, 1]


def test_an_import_knows_two_bets_alike_apart_once_one_is_corrected() -> None:
    log = [bet(id=1), bet(id=2, stake=25)]

    result = merge(log, [bet(id=1), bet(id=2)], earlier=[bet(id=2)])

    assert (result.added, result.duplicates) == ([], 2)


def test_two_bets_that_came_to_read_alike_still_account_for_a_row_each() -> None:
    # The file has a stake of 10 and one of 20. The 10 was wrong, so both are 20 now.
    file = [bet(id=1, stake=10), bet(id=2, stake=20)]
    first, second = bet(id=1, stake=20), bet(id=2, stake=20)
    was = bet(id=1, stake=10)

    for rows in (file, file[::-1]):
        both = merge([first, second], rows, earlier=[was])
        # Or the second was the same bet logged twice, and was removed.
        one = merge([first], rows, [1, 2], [second], [was, second])

        assert (both.added, both.duplicates, both.removed) == ([], 2, 0)
        assert (one.added, one.duplicates, one.removed) == ([], 1, 1)


def test_rows_are_shared_out_among_bets_corrected_into_one_another() -> None:
    # Each bet was corrected to what the next one was, so only one way of sharing the rows
    # out leaves none over, and each step of it moves the one before.
    stakes = [10, 20, 30, 40]
    file = [bet(id=number, stake=stake) for number, stake in enumerate(stakes, 1)]
    log = [bet(id=number, stake=stake + 10) for number, stake in enumerate(stakes, 1)]

    results = [merge(log, rows, earlier=file) for rows in (file, file[::-1])]
    more = merge(log, [*file, bet(id=5, stake=50), bet(id=6, stake=30)], earlier=file)

    assert [(result.added, result.duplicates) for result in results] == [([], 4)] * 2
    assert (len(more.added), more.duplicates) == (2, 4)


def test_a_row_that_either_of_two_bets_could_make_room_for_is_given_one_of_them() -> None:
    # Bets 1 and 3 are at 10 now and were logged as the 40 and the 20 in the file, which bets
    # 2 and 4 are too. So either could leave its own row to another, and have the 10.
    log = [bet(id=number, stake=stake) for number, stake in enumerate([10, 40, 10, 20], 1)]
    file = [bet(id=number, stake=stake) for number, stake in enumerate([10, 40, 20], 1)]

    result = merge(log, file, earlier=[bet(id=1, stake=40), bet(id=3, stake=20)])

    assert (result.added, result.duplicates) == ([], 3)


@pytest.mark.parametrize(
    ("stakes", "last"),
    [
        # Corrected from 10 to 20, and changed again since in a way no import looks at.
        ([10, 20], 20),
        # Put back as it was, and corrected again.
        ([10, 20], 10),
        ([10, 20], 30),
    ],
)
def test_a_row_a_bet_was_first_logged_as_is_its_own_whatever_it_became(
    stakes: list[float], last: float
) -> None:
    log = [bet(id=1, stake=last)]
    earlier = [bet(id=1, stake=stake) for stake in stakes]
    # Another bet joins the file, alike but for the stake the first was once corrected to.
    file = [bet(id=1, stake=10), bet(id=2, stake=20)]

    kept = [merge(log, rows, earlier=earlier) for rows in (file, file[::-1])]
    gone = [merge([], rows, [1], log, [*earlier, *log]) for rows in (file, file[::-1])]

    assert [[added.stake for added in result.added] for result in (*kept, *gone)] == [[20]] * 4
    assert [(result.duplicates, result.removed) for result in (*kept, *gone)] == [
        (1, 0),
        (1, 0),
        (0, 1),
        (0, 1),
    ]


def test_a_row_moves_as_few_bets_as_it_needs_and_leaves_none_over() -> None:
    # The row of 10 can be bet 1's or bet 2's, which the file has as they are now, and either
    # could be moved on: only one of them has to be.
    log = [bet(id=number, stake=stake) for number, stake in enumerate((20, 30, 40, 50), 1)]
    earlier = [bet(id=number, stake=stake) for number, stake in enumerate((5, 6, 20, 30), 1)]
    earlier += [bet(id=1, stake=10), bet(id=2, stake=10)]
    file = [bet(id=number, stake=stake) for number, stake in enumerate((20, 30, 10), 1)]

    results = [merge(log, rows, earlier=earlier) for rows in (file, file[::-1])]

    assert [(result.added, result.duplicates) for result in results] == [([], 3)] * 2


def test_each_bet_keeps_its_own_first_row_when_another_came_to_read_like_it() -> None:
    log = [bet(id=1, stake=20), bet(id=2, stake=30)]
    earlier = [bet(id=1, stake=10), bet(id=2, stake=20)]

    for stakes in ([10, 20, 20], [20, 10, 20], [20, 20, 10]):
        file = [bet(id=number, stake=stake) for number, stake in enumerate(stakes, 1)]
        result = merge(log, file, earlier=earlier)

        assert ([added.stake for added in result.added], result.duplicates) == ([20], 2)


def test_an_import_knows_a_bet_as_the_log_writes_it() -> None:
    # The hour the clocks go back over: the log has the time at its offset, and a file typed in
    # Eastern time in the zone, which are equal to none of each other's.
    placed = datetime(2026, 11, 1, 1, 30, tzinfo=PENNSYLVANIA)
    logged = bet(placed=placed.isoformat(), boost=33.33333333)
    typed = bet(placed=placed.replace(microsecond=500000), boost=33.33333333333)

    result = merge([logged], [typed])

    assert logged.placed != typed.placed
    assert (result.added, result.duplicates) == ([], 1)


def test_an_import_leaves_out_a_bet_corrected_and_then_removed() -> None:
    corrected, removed = bet(id=1, stake=20), bet(id=1, stake=25)

    result = merge([], [bet(id=1)], [1], [removed], [corrected, removed])
    twice = merge([], [bet(id=1), bet(id=2)], [1], [removed], [corrected, removed])

    assert (result.added, result.duplicates, result.removed) == ([], 0, 1)
    assert ([added.id for added in twice.added], twice.removed) == ([2], 1)


def test_an_earlier_row_of_a_bet_no_longer_anywhere_accounts_for_none() -> None:
    # A bet taken out of the log by hand, not by `bets remove`, was never recorded as gone.
    result = merge([bet(id=2, stake=5)], [bet(id=1)], [1], earlier=[bet(id=1)])

    assert [added.id for added in result.added] == [3]


def test_an_amount_is_kept_to_the_cent_as_the_log_writes_it() -> None:
    logged = settled("cash_out", stake=20.004, payout=12.345, boost=50, boost_cap=9.999)

    assert (logged.stake, logged.payout, logged.boost_cap) == (20, 12.35, 10)
    assert parse_bets(render_csv([logged])) == [logged]


@pytest.mark.parametrize("amount", ["stake", "boost_cap"])
def test_an_amount_the_log_would_write_as_nothing_is_refused(amount: str) -> None:
    with pytest.raises(ValidationError) as caught:
        bet(**({"boost": 50} | {amount: 0.004}))

    assert [error["type"] for error in caught.value.errors()] == ["greater_than"]


def test_a_bet_is_the_same_whatever_case_it_was_typed_in() -> None:
    result = merge([bet()], [bet(selection="kansas city chiefs", event=bet().event.upper())])

    assert (result.added, result.duplicates) == ([], 1)


def prop(player: str, **overrides: Any) -> Bet:
    return bet(market="player_pass_yds", selection="Over", point=250.5, player=player, **overrides)


def test_props_on_two_players_are_two_bets() -> None:
    result = merge([prop("Quinn Backer")], [prop("QUINN BACKER"), prop("Other Passer")])

    assert [added.player for added in result.added] == ["Other Passer"]
    assert result.duplicates == 1


@pytest.mark.parametrize(
    "spelled", ["Pat Passer Jr", "pat passer, jr.", "Pat Pässer Jr.", "Pat-Passer Jr."]
)
def test_an_import_knows_a_player_spelled_another_way(spelled: str) -> None:
    logged = prop("Pat Passer Jr.")

    known = merge([logged], [prop(spelled)])
    removed = merge([], [prop(spelled)], retired=[1], removed=[logged])
    corrected = merge([prop("Pat Passer Jr.", stake=30)], [prop(spelled)], earlier=[logged])
    # Two rows alike are two bets, in one spelling or in two.
    twice = merge([logged], [prop(spelled), logged])

    assert (known.bets, known.duplicates) == ([logged], 1)
    assert (removed.added, removed.removed) == ([], 1)
    assert (corrected.added, corrected.duplicates) == ([], 1)
    assert (len(twice.added), twice.duplicates) == (1, 1)


@pytest.mark.parametrize(
    ("logged", "imported"),
    [
        ("Pat Passer", "Pat Passer Jr."),
        ("Pat Passer Jr.", "Pat Passer"),
        ("Pat Passer Jr.", "Pat Passer Sr."),
        # Names with no letter to go by.
        ("?", "-"),
    ],
)
def test_an_import_takes_no_bet_for_one_on_another_player(logged: str, imported: str) -> None:
    result = merge([prop(logged)], [prop(imported)])
    again = merge(result.bets, [prop(imported), prop(logged)])

    assert [each.player for each in result.bets] == [logged, imported]
    assert (again.added, again.duplicates) == ([], 2)


def test_what_a_form_s_bet_is_known_by_stays_the_same_when_the_service_is_updated() -> None:
    """A form kept by the version before would otherwise log its bet again when it comes back."""
    assert known_by(prop("Pat Pässer Jr."), "a made-up form") == "a1065a8206e9a72c"


def test_a_log_from_before_the_player_column_still_reads() -> None:
    header = ",".join(name for name in OLD_COLUMNS if name != "player")
    row = "1,2026-12-10T16:00:00-05:00,fanduel,americanfootball_nfl,Cowboys at Chiefs,,h2h,"
    row += "Kansas City Chiefs,,-110,20.00,no,open,,,,,,,,"

    (only,) = parse_bets(f"{header}\n{row}\n")

    assert only.player is None
    assert "player" in render_csv([only]).splitlines()[0].split(",")


def test_a_parlay_with_a_player_of_its_own_stops_the_log_at_its_line() -> None:
    parlay = bet(market="parlay", selection="Chiefs and Lions", point=None, leg_count=2)
    header, row = render_csv([parlay]).splitlines()
    cells = row.split(",")
    cells[header.split(",").index("player")] = "Quinn Backer"
    text = f"{header}\n{','.join(cells)}\n"

    # As with any row the bet's checks refuse, the log reads again once the cell is cleared.
    with pytest.raises(BetLogError) as refused:
        parse_bets(text)

    assert str(refused.value) == (
        "the bet log has problems:\n"
        "  line 2: a parlay has no player of its own: each leg names its player as it is matched"
    )


def test_a_log_from_before_the_boost_columns_still_reads() -> None:
    header = ",".join(OLD_COLUMNS)
    row = "1,2026-12-10T16:00:00-05:00,fanduel,americanfootball_nfl,Cowboys at Chiefs,,h2h,"
    row += "Kansas City Chiefs,,,+150,20.00,no,won,,2026-12-13T16:00:00-05:00,,,,,,"

    (only,) = parse_bets(f"{header}\n{row}\n")

    assert only.boost is None
    assert only.boost_cap is None
    assert only.returned == 50.0
    header_written = render_csv([only]).splitlines()[0].split(",")
    assert header_written.index("boost") == header_written.index("odds") + 1
    assert header_written.index("boost_cap") == header_written.index("boost") + 1


def test_an_imported_file_takes_a_boost_and_its_cap() -> None:
    text = (
        "Placed,Book,Event,Market,Selection,Odds,Boost,Boost Cap,Stake,Result\n"
        "2026-12-10 16:00,fanduel,Cowboys at Chiefs,h2h,Kansas City Chiefs,+150,50%,25,20,\n"
        "2026-12-10 16:05,fanduel,Cowboys at Chiefs,h2h,Dallas Cowboys,-110,,,20,\n"
    )

    boosted, plain = parse_bets(text, number=True)

    assert (boosted.boost, boosted.boost_cap) == (50.0, 25.0)
    assert boosted.to_win == pytest.approx(45.0)
    assert (plain.boost, plain.boost_cap) == (None, None)
    written = render_csv([boosted]).splitlines()[1]
    assert ",+150,50,25.00,20.00," in written


def test_the_same_bet_with_and_without_a_boost_is_two_bets() -> None:
    log_bets = [bet()]

    result = merge(log_bets, [bet(boost=25)])

    assert result.duplicates == 0
    assert [added.boost for added in result.added] == [25]


def test_bets_are_found_numbered_and_replaced_by_id() -> None:
    bets = [bet(), bet(id=3)]
    changed = settled("won", id=3)

    assert next_id([]) == 1
    assert next_id(bets) == 4
    # A number a bet removed from the log had is not given again.
    after_removed = [next_id(bets, [5]), next_id([], [2]), next_id(bets, [2])]
    assert after_removed == [6, 3, 4]
    assert find(bets, 3) == bets[1]
    assert replace(bets, changed) == [bets[0], changed]
    with pytest.raises(BetLogError, match="the log has no bet 2"):
        find(bets, 2)


def test_a_bet_s_version_changes_with_any_cell_of_its_row() -> None:
    first, again = version(bet()), version(bet())
    changed = [
        bet(id=2),
        bet(stake=20.5),
        bet(notes="Made up"),
        settled("won"),
        bet(closing_odds=-115, closing_seen=NOW),
        bet(placed=NOW),
    ]
    versions = {version(each) for each in changed}
    short_hex = re.fullmatch("[0-9a-f]{16}", first)

    assert first == again
    assert short_hex is not None
    assert first not in versions
    assert len(versions) == len(changed)


def test_the_log_s_columns_are_the_bet_s_fields() -> None:
    assert set(log.REQUIRED) < set(COLUMNS)
    assert COLUMNS[0] == "id"


def a_parlay() -> Bet:
    """A made-up two-leg parlay with a close on its first leg."""
    return bet(
        event="Two-leg parlay",
        event_id=None,
        kickoff=None,
        market="parlay",
        selection="Chiefs and Lions",
        point=None,
        odds=264,
        leg_count=2,
        legs=[
            {
                "event": "Dallas Cowboys at Kansas City Chiefs",
                "event_id": "0123456789abcdef0123456789abcdef",
                "kickoff": NOW,
                "market": "h2h",
                "selection": "Kansas City Chiefs",
                "closing_odds": -170,
                "closing_fair": 0.615,
                "closing_seen": NOW,
            },
            {
                "event": "Green Bay Packers at Detroit Lions",
                "event_id": "fedcba9876543210fedcba9876543210",
                "kickoff": NOW,
                "market": "spreads",
                "selection": "Detroit Lions",
                "point": -3.5,
            },
        ],
    )


def test_a_parlay_s_legs_are_written_in_one_cell_and_read_back(tmp_path: Path) -> None:
    path = tmp_path / "bets.csv"
    parlay = a_parlay()

    write_log(path, [parlay])
    text = path.read_text(encoding="utf-8")

    assert read_log(path) == [parlay]
    # Empty fields are left out of the cell, and times are written in Eastern time.
    assert '""closing_point""' not in text
    assert "2026-12-13T12:30:00-05:00" in text
    assert render_csv([bet()]).splitlines()[1].endswith(",,")


def test_a_leg_in_another_sport_keeps_it_in_the_cell(tmp_path: Path) -> None:
    path = tmp_path / "bets.csv"
    first, second = a_parlay().legs
    elsewhere = second.model_copy(update={"sport": "basketball_nba"})
    parlay = a_parlay().model_copy(update={"legs": (first, elsewhere)})

    write_log(path, [parlay])

    assert read_log(path) == [parlay]
    # A leg in the parlay's own sport names none, as every leg logged before this did.
    assert path.read_text(encoding="utf-8").count('""sport""') == 1


def test_a_legs_cell_that_is_not_a_list_is_reported_with_its_line() -> None:
    header = ",".join(COLUMNS)
    row = render_csv([a_parlay()]).splitlines()[1].replace('[{""', '{""', 1)

    with pytest.raises(BetLogError, match=r"line 2.*legs is a JSON list"):
        parse_bets(f"{header}\n{row}\n")
