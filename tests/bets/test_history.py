"""The bet log's history, over made-up bets in the test's own folder."""

from pathlib import Path

import pytest

from sportstools.bets.history import (
    HISTORY_COLUMNS,
    correction,
    earlier_rows,
    history_ids,
    history_path,
    kept,
    matching,
    naming,
    parse_history,
    read_history,
    removal,
    removed_bets,
    render_history,
    resettlement,
)
from sportstools.bets.log import COLUMNS, BetLogError, read_log, render_csv, write_log
from tests.bets.builders import NOW, bet, settled


def refuse() -> None:
    """What a log that refuses a change does. Raised from here, not in a `with` block, as
    CodeQL would read the lines after the block as never run."""
    raise BetLogError("made-up failure")


def interrupt() -> None:
    """Ctrl+C, pressed while a change is made."""
    raise KeyboardInterrupt


def test_the_history_is_beside_the_log_and_named_for_it(tmp_path: Path) -> None:
    named = [
        history_path(tmp_path / "bets.csv"),
        history_path(tmp_path / "data" / "my-bets.csv"),
        history_path(tmp_path / "bets"),
    ]

    assert named == [
        tmp_path / "bets.history.csv",
        tmp_path / "data" / "my-bets.history.csv",
        tmp_path / "bets.history",
    ]


def test_a_bet_s_whole_row_is_kept_and_read_back_unchanged(tmp_path: Path) -> None:
    log = tmp_path / "bets.csv"
    parlay = bet(
        id=2,
        event="Two-leg parlay",
        event_id=None,
        kickoff=None,
        market="parlay",
        selection="Chiefs and Lions",
        point=None,
        odds=264,
        leg_count=2,
        notes='Said "two legs", then logged it twice',
    )
    cashed_out = settled("cash_out", payout=14.5, bonus_bet=True)
    changes = [
        removal(cashed_out, "logged twice", NOW),
        removal(parlay, "the wrong book", NOW.replace(microsecond=250)),
    ]

    with kept(log, changes[0]):
        pass
    with kept(log, changes[1]):
        pass

    read = read_history(log)
    lines = history_path(log).read_text(encoding="utf-8").splitlines()
    row = render_csv([cashed_out]).splitlines()[1]
    assert read == changes
    assert [change.changed for change in read] == [NOW, NOW]
    assert lines[0] == ",".join(HISTORY_COLUMNS)
    # The bet's own cells are written as the log writes them, after when, what and why.
    assert lines[1] == f"2026-12-13T12:30:00-05:00,removed,logged twice,{row}"
    assert HISTORY_COLUMNS[3:] == COLUMNS


def test_a_changed_bet_s_earlier_row_is_kept_beside_its_removal(tmp_path: Path) -> None:
    log = tmp_path / "bets.csv"
    lost = settled("lost")
    changes = [
        resettlement(lost, "picked the wrong result", NOW),
        correction(settled("won", stake=2), "", NOW),
        removal(settled("won"), "logged twice", NOW),
        matching(bet(event_id=None), NOW),
        naming(bet(market="player_pass_yds", selection="Over"), NOW),
    ]

    for change in changes:
        with kept(log, change):
            pass

    lines = history_path(log).read_text(encoding="utf-8").splitlines()
    row = render_csv([lost]).splitlines()[1]
    assert read_history(log) == changes
    assert lines[1] == f"2026-12-13T12:30:00-05:00,resettled,picked the wrong result,{row}"
    # An open bet can be corrected without a reason.
    assert lines[2].startswith("2026-12-13T12:30:00-05:00,corrected,,1,")
    # Matching a bet to its game and naming its player ask for none.
    assert lines[4].startswith("2026-12-13T12:30:00-05:00,matched,,1,")
    assert lines[5].startswith("2026-12-13T12:30:00-05:00,named,,1,")
    assert earlier_rows(changes) == [change.bet for change in changes]
    # The same bet has a row for each change, and its number is taken once.
    assert history_ids(log) == {1}


def test_there_is_no_history_before_the_first_bet_is_removed(tmp_path: Path) -> None:
    log = tmp_path / "bets.csv"

    found = (read_history(log), history_ids(log))

    assert found == ([], set())
    assert not history_path(log).exists()


def test_the_history_holds_the_numbers_of_the_bets_it_keeps(tmp_path: Path) -> None:
    log = tmp_path / "bets.csv"
    for number in (3, 1, 3):
        with kept(log, removal(bet(id=number), "made up", NOW)):
            pass

    numbers = history_ids(log)

    assert numbers == {1, 3}


@pytest.mark.parametrize("before", [None, "an earlier version"])
def test_a_change_the_log_did_not_take_leaves_the_history_as_it_was(
    tmp_path: Path, before: str | None
) -> None:
    log = tmp_path / "bets.csv"
    if before is not None:
        with kept(log, removal(bet(id=1, notes=before), "logged twice", NOW)):
            pass
    was = history_path(log).read_bytes() if before is not None else None

    with (
        pytest.raises(BetLogError, match="made-up failure"),
        kept(log, removal(bet(id=2), "logged twice", NOW)),
    ):
        refuse()

    now = history_path(log).read_bytes() if history_path(log).exists() else None
    assert now == was


def test_a_change_stopped_before_the_log_is_written_leaves_the_history_as_it_was(
    tmp_path: Path,
) -> None:
    log = tmp_path / "bets.csv"
    write_log(log, [bet(id=1), bet(id=2)])
    with kept(log, removal(bet(id=1), "logged twice", NOW)):
        write_log(log, [bet(id=2)])
    was = history_path(log).read_bytes()

    with (
        pytest.raises(KeyboardInterrupt),
        kept(log, removal(bet(id=2), "logged twice", NOW)),
    ):
        interrupt()

    assert history_path(log).read_bytes() == was
    assert read_log(log) == [bet(id=2)]


def test_a_change_stopped_after_the_log_is_written_keeps_its_row(tmp_path: Path) -> None:
    log = tmp_path / "bets.csv"
    write_log(log, [bet(id=1), bet(id=2)])

    def written_then_stopped() -> None:
        write_log(log, [bet(id=1)])
        interrupt()

    with (
        pytest.raises(KeyboardInterrupt),
        kept(log, removal(bet(id=2), "logged twice", NOW)),
    ):
        written_then_stopped()

    # The bet is out of the log, so the history is all that keeps it.
    assert read_log(log) == [bet(id=1)]
    assert [change.bet for change in read_history(log)] == [bet(id=2)]


def test_a_change_stopped_when_the_log_cannot_be_read_keeps_its_row(tmp_path: Path) -> None:
    log = tmp_path / "bets.csv"

    with (
        pytest.raises(KeyboardInterrupt),
        kept(log, removal(bet(id=2), "logged twice", NOW)),
    ):
        interrupt()

    # With no log to say the change was not made, the row stays, which loses nothing.
    assert [change.bet for change in read_history(log)] == [bet(id=2)]


def test_the_bets_removed_are_each_named_once_as_last_removed(tmp_path: Path) -> None:
    log = tmp_path / "bets.csv"
    for removed in (bet(id=3), bet(id=1), bet(id=3, notes="put back by hand, then removed")):
        with kept(log, removal(removed, "logged twice", NOW)):
            pass

    found = removed_bets(read_history(log))

    assert found == [bet(id=3, notes="put back by hand, then removed"), bet(id=1)]


def test_a_history_that_cannot_be_written_stops_the_change_to_the_log(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    log = tmp_path / "bets.csv"
    write_log(log, [bet()])
    changed: list[str] = []

    def fail(self: Path, target: Path) -> Path:
        raise PermissionError("in use")

    monkeypatch.setattr(Path, "replace", fail)

    with (
        pytest.raises(BetLogError, match=r"history at .* could not be written \(PermissionError"),
        kept(log, removal(bet(), "logged twice", NOW)),
    ):
        changed.append("the log")

    assert changed == []
    assert not history_path(log).exists()


def test_every_problem_in_a_history_is_reported_with_its_line() -> None:
    header = ",".join(HISTORY_COLUMNS)
    row = render_csv([bet()]).splitlines()[1]
    text = (
        f"{header}\n"
        f"2026-12-13T12:30:00-05:00,removed,logged twice,{row}\n"
        f"later,removed,,{row}\n"
        f"2026-12-13T12:30:00-05:00,renamed,,{row}\n"
        f"2026-12-13T12:30:00-05:00,removed,,{row.replace(',fanduel,', ',betrivers,')}\n"
    )

    with pytest.raises(BetLogError) as caught:
        parse_history(text, what="the made-up history")

    assert str(caught.value).splitlines() == [
        "the made-up history has problems:",
        "  line 3: changed: Input should be a valid datetime or date, input is too short",
        (
            "  line 4: change: Input should be 'removed', 'resettled', 'corrected', 'matched' "
            "or 'named'"
        ),
        "  line 5: book: Input should be 'fanduel', 'draftkings', 'betmgm' or 'fanatics'",
    ]


@pytest.mark.parametrize(
    ("closing", "said"),
    [
        ("plain", "is not closed"),
        ('"first, then second"', "is not closed until line 4"),
    ],
)
def test_a_quote_mark_left_open_in_the_history_is_refused_and_nothing_written(
    tmp_path: Path, closing: str, said: str
) -> None:
    log = tmp_path / "bets.csv"
    write_log(log, [bet(id=4)])
    changes = [
        removal(bet(id=number, notes=f"note {number}"), "twice", NOW) for number in (1, 2, 3)
    ]
    opened = render_history(changes).replace("note 2", '"note 2').replace("note 3", closing)
    history_path(log).write_text(opened, encoding="utf-8")
    changed: list[str] = []

    with (
        pytest.raises(BetLogError) as refused,
        kept(log, removal(bet(id=4), "logged twice", NOW)),
    ):
        changed.append("the log")

    assert str(refused.value).splitlines() == [
        f"the bet log's history at {history_path(log)} has problems:",
        (
            f"  line 3: notes: the quote mark that opens here {said}. Close it at the end of the "
            "cell, or take it out"
        ),
    ]
    assert changed == []
    assert history_path(log).read_text(encoding="utf-8") == opened


def test_a_reason_or_a_note_of_several_lines_is_read_in_the_history() -> None:
    row = render_csv([bet()]).splitlines()[1]
    changes = [
        removal(bet(notes="one, two\nthree"), "logged twice,\nby hand", NOW),
        # A row of the log is not one of its history, which has more columns.
        removal(bet(id=2, notes=f"the same as:\n{row}"), "logged twice", NOW),
    ]

    read = parse_history(render_history(changes), what="the made-up history")

    assert read == changes


def test_a_bet_whose_note_has_a_row_of_the_history_in_it_is_not_kept_there(tmp_path: Path) -> None:
    log = tmp_path / "bets.csv"
    row = render_history([removal(bet(id=2), "logged twice", NOW)]).splitlines()[1]
    changed: list[str] = []

    with (
        pytest.raises(BetLogError, match="bet #1: a line of its notes reads as a bet of its own"),
        kept(log, removal(bet(notes=f"as it was:\n{row}"), "logged twice", NOW)),
    ):
        changed.append("the log")

    assert changed == []
    assert not history_path(log).exists()


def test_a_reason_too_long_to_read_back_stops_the_change_to_the_log(tmp_path: Path) -> None:
    log = tmp_path / "bets.csv"
    longest = "x" * 131_072
    with kept(log, removal(bet(), longest, NOW)):
        pass
    before = history_path(log).read_bytes()
    changed: list[str] = []

    with (
        pytest.raises(BetLogError, match="bet #2: its reason cannot have 131,073 characters"),
        kept(log, removal(bet(id=2), longest + "x", NOW)),
    ):
        changed.append("the log")

    assert changed == []
    assert history_path(log).read_bytes() == before
    assert [change.reason for change in read_history(log)] == [longest]


def test_a_history_without_its_own_columns_is_refused() -> None:
    text = render_csv([bet()])

    with pytest.raises(BetLogError) as caught:
        parse_history(text, what="the made-up history")

    assert str(caught.value).splitlines() == [
        "the made-up history has problems:",
        "  it has no changed column",
        "  it has no change column",
        "  it has no reason column",
    ]


def test_a_history_that_cannot_be_read_is_reported(tmp_path: Path) -> None:
    log = tmp_path / "bets.csv"
    history_path(log).write_bytes(b"\xff\xfe\x00")

    with pytest.raises(BetLogError, match=r"history at .* could not be read \(UnicodeDecodeError"):
        read_history(log)


def test_a_history_is_written_as_a_header_alone_with_no_change() -> None:
    text = render_history([])

    assert text == ",".join(HISTORY_COLUMNS) + "\n"
