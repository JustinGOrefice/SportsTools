import json
import logging
import os
from datetime import timedelta
from pathlib import Path

import pytest
from pydantic import ValidationError

from sportstools.projections.line_record import (
    BookMarket,
    LinesReader,
    LinesRecord,
    Outcome,
    Read,
    load_record,
    record_path,
)
from sportstools.projections.lines import ANYTIME_TD, RECEIVING_YARDS, RECEPTIONS
from tests.projections.line_records import (
    KICKOFF,
    LATER,
    READ,
    SEASON,
    game,
    match,
    over_under,
    priced,
    read,
    record,
    write,
    yes,
)

# An hour into the made-up game.
IN_PLAY = KICKOFF + timedelta(hours=1)


def yards(point: float, book: str = "fanduel") -> BookMarket:
    return priced(book, RECEIVING_YARDS, over_under("Rookie Wideout", point))


def test_the_record_is_kept_one_file_a_season_in_the_data_directory(tmp_path: Path) -> None:
    assert record_path(tmp_path, 2027) == tmp_path / "week-one-lines-2027.json"


def test_a_written_record_reads_back_as_it_was(tmp_path: Path) -> None:
    kept = record(
        game(
            "KC",
            "DAL",
            read(yards(54.5), statuses={"301": "Questionable", "302": None}),
            matches={"Rookie Wideout": match("301", "WR", "KC")},
        )
    )

    assert load_record(write(tmp_path, kept)) == kept


def test_each_market_uses_its_latest_read_that_returned_it() -> None:
    first = read(yards(54.5), priced("fanduel", RECEPTIONS, over_under("Rookie Wideout", 4.5)))
    # A later read that found only the yards line keeps the catches from the first.
    second = read(yards(60.5), at=LATER)
    found = game("KC", "DAL", first, second)

    used = found.prices_used()

    assert used[RECEIVING_YARDS][0] is second
    assert used[RECEPTIONS][0] is first
    assert used[RECEIVING_YARDS][1][0].outcomes[0].point == pytest.approx(60.5)
    assert found.latest(ANYTIME_TD) is None


def test_a_read_at_or_after_kickoff_is_never_used_but_its_credits_count() -> None:
    before = read(yards(54.5), priced("fanduel", RECEPTIONS, over_under("Rookie Wideout", 4.5)))
    # A read once the game is on may hold prices made during it.
    at_kickoff = read(yards(80.5), at=KICKOFF, credits=2)
    during = read(priced("fanduel", RECEPTIONS, over_under("Rookie Wideout", 7.5)), at=IN_PLAY)
    found = game("KC", "DAL", before, at_kickoff, during)

    used = found.prices_used()

    assert found.before_kickoff() == (before,)
    assert used[RECEIVING_YARDS][0] is before
    assert used[RECEPTIONS][0] is before
    assert found.latest(RECEIVING_YARDS) is before
    assert game("KC", "DAL", during).prices_used() == {}
    assert record(found).credits().spent == 2 + 2 + 1


def test_of_two_reads_at_the_same_time_the_later_kept_is_used() -> None:
    first, second = read(yards(54.5)), read(yards(57.5))

    assert game("KC", "DAL", first, second).latest(RECEIVING_YARDS) is second


def test_a_read_that_found_nothing_posted_gives_no_prices() -> None:
    empty = read(credits=0)
    found = game("KC", "DAL", empty)

    assert empty.nothing_posted
    assert found.prices_used() == {}
    assert not read(yards(54.5)).nothing_posted
    unlisted = Read(at=READ, asked=(RECEIVING_YARDS,), credits=0, exact=True, not_listed=True)
    assert not unlisted.nothing_posted


def test_the_credits_are_added_up_from_the_reads() -> None:
    kept = record(
        game("KC", "DAL", read(yards(54.5), credits=3), read(credits=0)),
        game("MIA", "BUF", read(yards(40.5), credits=4), event_id="e2"),
    )

    assert kept.credits().spent == 7
    assert kept.credits().exact


def test_the_credits_are_not_exact_when_a_read_gave_only_the_most_it_could_cost() -> None:
    kept = record(game("KC", "DAL", read(yards(54.5), credits=7, exact=False)))

    assert kept.credits().spent == 7
    assert not kept.credits().exact


def test_a_read_holds_only_what_it_asked_for_and_returned() -> None:
    with pytest.raises(ValidationError, match="did not ask for"):
        Read(at=READ, asked=(RECEPTIONS,), returned=(RECEIVING_YARDS,), credits=1, exact=True)
    with pytest.raises(ValidationError, match="did not return"):
        Read(
            at=READ,
            asked=(RECEIVING_YARDS, RECEPTIONS),
            returned=(RECEPTIONS,),
            books=("fanduel",),
            credits=1,
            exact=True,
            prices=(yards(54.5),),
        )
    with pytest.raises(ValidationError, match="did not answer"):
        Read(
            at=READ,
            asked=(RECEIVING_YARDS,),
            returned=(RECEIVING_YARDS,),
            books=("draftkings",),
            credits=1,
            exact=True,
            prices=(yards(54.5),),
        )


def test_a_price_is_decimal_odds_and_a_time_says_its_zone() -> None:
    with pytest.raises(ValidationError):
        Outcome(name="Over", description="Rookie Wideout", price=1.0, point=54.5)
    with pytest.raises(ValidationError):
        Outcome(name="Over", description="Rookie Wideout", price=float("nan"))
    with pytest.raises(ValidationError):
        BookMarket.model_validate(
            {"book": "fanduel", "market": RECEIVING_YARDS, "last_update": "2027-09-08T14:00:00"}
        )


def test_a_record_holds_nothing_it_does_not_name_such_as_a_key() -> None:
    data = json.loads(record().model_dump_json())
    data["api_key"] = "not-a-real-key"

    with pytest.raises(ValidationError, match="api_key"):
        LinesRecord.model_validate(data)
    assert "key" not in json.dumps(LinesRecord.model_json_schema()).casefold()


def test_a_missing_record_is_no_lines_without_a_warning(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.WARNING):
        assert load_record(tmp_path / "week-one-lines-2027.json") is None

    assert caplog.records == []


@pytest.mark.parametrize(
    ("text", "said"),
    [
        ("{not json", "are not JSON"),
        ("[1, 2]", "version"),
        ('{"version": 2, "season": 2027}', "version"),
        ('{"version": 1, "season": 2027}', "not a record"),
        ('{"version": 1, "season": 2027, "markets": [], "books": [], "games": [{}]}', "games.0"),
    ],
)
def test_a_record_that_cannot_be_used_is_no_lines_and_one_warning(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, text: str, said: str
) -> None:
    path = tmp_path / "week-one-lines-2027.json"
    path.write_text(text, encoding="utf-8")

    with caplog.at_level(logging.WARNING):
        assert load_record(path) is None

    assert len(caplog.records) == 1
    assert said in caplog.records[0].getMessage()


def test_the_warning_names_what_is_wrong_but_not_the_values(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    data = json.loads(record(game("KC", "DAL", read(yards(54.5)))).model_dump_json())
    data["games"][0]["reads"][0]["prices"][0]["outcomes"][0]["price"] = 0.5
    data["games"][0]["reads"][0]["prices"][0]["outcomes"][0]["description"] = "Secret Name"
    path = tmp_path / "week-one-lines-2027.json"
    path.write_text(json.dumps(data), encoding="utf-8")

    with caplog.at_level(logging.WARNING):
        assert load_record(path) is None

    message = caplog.records[0].getMessage().replace(str(path), "")
    assert "outcomes.0.price" in message
    assert "Secret Name" not in message
    assert "0.5" not in message


def test_a_file_that_is_not_text_is_no_lines_and_a_warning(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    path = tmp_path / "week-one-lines-2027.json"
    path.write_bytes(b"\xff\xfe\x00")

    with caplog.at_level(logging.WARNING):
        assert load_record(path) is None

    assert len(caplog.records) == 1
    assert "Could not read" in caplog.records[0].getMessage()


def test_the_reader_has_nothing_without_a_file(tmp_path: Path) -> None:
    assert LinesReader(record_path(tmp_path, SEASON)).read() == (None, None)


def test_the_reader_keeps_the_record_while_the_file_is_unchanged(tmp_path: Path) -> None:
    path = write(tmp_path, record(game("KC", "DAL", read(yards(54.5)))))
    reader = LinesReader(path)

    stamp, first = reader.read()
    again, second = reader.read()

    assert first is not None
    assert stamp is not None
    assert again == stamp
    assert second is first


def test_the_reader_sees_a_file_put_in_place_with_the_same_size_and_time(tmp_path: Path) -> None:
    # Windows can give a file written again the same time of change, and these two records
    # are the same size, so only the new file's id says it changed.
    path = write(tmp_path, record(game("KC", "DAL", read(yards(54.5)))))
    reader = LinesReader(path)
    _, first = reader.read()
    before = path.stat()
    newer = tmp_path / "newer.json"
    newer.write_text(
        record(game("KC", "DAL", read(yards(57.5)))).model_dump_json(indent=2), encoding="utf-8"
    )
    newer.replace(path)
    os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
    after = path.stat()
    assert (after.st_size, after.st_mtime_ns) == (before.st_size, before.st_mtime_ns)

    _, second = reader.read()

    assert first is not None
    assert second is not None
    assert second is not first
    lines = second.games[0].prices_used()[RECEIVING_YARDS][1]
    assert lines[0].outcomes[0].point == pytest.approx(57.5)


def test_the_reader_sees_a_file_removed_and_one_that_cannot_be_used(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    path = write(tmp_path, record())
    reader = LinesReader(path)
    assert reader.read()[1] is not None

    path.unlink()
    assert reader.read() == (None, None)

    path.write_text("{not json", encoding="utf-8")
    with caplog.at_level(logging.WARNING):
        stamp, found = reader.read()
        assert reader.read() == (stamp, None)

    assert stamp is not None
    assert found is None
    # The file is read once while it is unchanged, so it warns once.
    assert len(caplog.records) == 1


def test_a_yes_only_line_is_kept_with_no_point() -> None:
    kept = read(priced("fanduel", ANYTIME_TD, yes("Rookie Wideout", 3.5)))

    assert kept.prices[0].outcomes[0].point is None
