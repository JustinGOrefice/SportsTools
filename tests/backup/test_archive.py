import sys
import tarfile
from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from sportstools.backup.archive import (
    CHECK_EVERY,
    Backup,
    BackupError,
    Nightly,
    Pruned,
    archive_name,
    archive_time,
    back_up,
    describe,
    either,
    prune,
)

NOW = datetime(2026, 12, 21, 3, 30, tzinfo=UTC)
NEW_YORK = ZoneInfo("America/New_York")


class StoppedError(Exception):
    """Stands in for Ctrl+C, to end a loop that runs until it is stopped."""


def owner_files(folder: Path) -> list[Path]:
    return [folder / "bets.csv", folder / "promos.toml", folder / "bankroll.toml"]


def write_files(folder: Path) -> list[Path]:
    """The owner's three files, of which only the bet log and the promotions exist."""
    files = owner_files(folder)
    files[0].write_bytes(b"a made-up bet log\n")
    files[1].write_bytes(b"# made-up promotions\n")
    return files


def make_archive(folder: Path, made: datetime) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / archive_name(made)
    path.write_bytes(b"an older archive")
    return path


def contents(archive: Path) -> dict[str, bytes]:
    found = {}
    with tarfile.open(archive) as tar:
        for member in tar.getmembers():
            file = tar.extractfile(member)
            assert file is not None
            found[member.name] = file.read()
    return found


def test_an_archive_is_named_for_the_minute_it_was_made_in_utc() -> None:
    evening = datetime(2026, 12, 20, 22, 30, tzinfo=NEW_YORK)

    name = archive_name(evening)

    assert name == "sportstools-20261221-0330.tar.gz"
    assert archive_time(name) == NOW


@pytest.mark.parametrize(
    "name",
    ["sportstools-latest.tar.gz", "nonews-20261221-0330.db", "sportstools-20261221-0330.zip"],
)
def test_a_name_of_another_form_is_no_archive(name: str) -> None:
    assert archive_time(name) is None


def test_a_backup_holds_the_files_that_exist(tmp_path: Path) -> None:
    files = write_files(tmp_path)
    folder = tmp_path / "backups"

    backup = back_up(files, folder, 7, NOW)

    assert backup == Backup(
        folder / "sportstools-20261221-0330.tar.gz", ("bets.csv", "promos.toml"), Pruned()
    )
    assert backup.archive is not None
    assert contents(backup.archive) == {
        "bets.csv": b"a made-up bet log\n",
        "promos.toml": b"# made-up promotions\n",
    }
    assert sorted(folder.iterdir()) == [backup.archive]


def test_with_none_of_the_files_there_is_nothing_to_back_up(tmp_path: Path) -> None:
    files = owner_files(tmp_path)

    backup = back_up(files, tmp_path / "backups", 7, NOW)

    assert backup == Backup(None, (), Pruned())
    assert not (tmp_path / "backups").exists()
    assert describe(backup, files, 7) == (
        "Nothing to back up: there is no bets.csv, promos.toml or bankroll.toml yet."
    )


@pytest.mark.skipif(sys.platform == "win32", reason="Windows keeps no Unix permissions")
def test_only_the_owner_can_read_an_archive(tmp_path: Path) -> None:
    backup = back_up(write_files(tmp_path), tmp_path / "backups", 7, NOW)

    assert backup.archive is not None
    assert backup.archive.stat().st_mode & 0o777 == 0o600


def test_an_archive_is_never_written_over(tmp_path: Path) -> None:
    folder = tmp_path / "backups"
    earlier = make_archive(folder, NOW)

    with pytest.raises(BackupError, match=r"is already there\. Try again in a minute"):
        back_up(write_files(tmp_path), folder, 7, NOW)

    assert earlier.read_bytes() == b"an older archive"


def test_a_failed_write_leaves_no_half_written_archive(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(_self: Path, _target: Path) -> Path:
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(Path, "replace", refuse)
    folder = tmp_path / "backups"

    with pytest.raises(BackupError, match=r"could not write .*No space left on device"):
        back_up(write_files(tmp_path), folder, 7, NOW)

    assert list(folder.iterdir()) == []


def test_a_file_that_cannot_be_read_stops_the_backup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    files = write_files(tmp_path)

    def refuse(self: Path) -> bytes:
        raise PermissionError(13, "Permission denied", str(self))

    monkeypatch.setattr(Path, "read_bytes", refuse)

    with pytest.raises(BackupError, match=r"could not read .*bets\.csv: Permission denied"):
        back_up(files, tmp_path / "backups", 7, NOW)


def test_archives_older_than_the_days_kept_are_deleted(tmp_path: Path) -> None:
    folder = tmp_path / "backups"
    week_and_a_day = make_archive(folder, NOW - timedelta(days=8))
    just_over_a_week = make_archive(folder, NOW - timedelta(days=7, minutes=1))
    six_days = make_archive(folder, NOW - timedelta(days=6))

    backup = back_up(write_files(tmp_path), folder, 7, NOW)

    assert backup.pruned == Pruned((week_and_a_day, just_over_a_week))
    assert sorted(folder.iterdir()) == [six_days, backup.archive]
    assert describe(backup, owner_files(tmp_path), 7) == (
        f"Backed up bets.csv and promos.toml to {backup.archive}. "
        "Deleted 2 backups older than 7 days."
    )


def test_the_newest_archive_is_kept_however_old(tmp_path: Path) -> None:
    folder = tmp_path / "backups"
    ten_days = make_archive(folder, NOW - timedelta(days=10))
    nine_days = make_archive(folder, NOW - timedelta(days=9))

    backup = back_up(owner_files(tmp_path), folder, 7, NOW)

    assert backup == Backup(None, (), Pruned((ten_days,)))
    assert list(folder.iterdir()) == [nine_days]
    assert describe(backup, owner_files(tmp_path), 7).endswith(
        " Deleted 1 backup older than 7 days."
    )


def test_other_files_in_the_folder_are_left_alone(tmp_path: Path) -> None:
    folder = tmp_path / "backups"
    folder.mkdir()
    others = [
        folder / "notes.txt",
        folder / "sportstools-latest.tar.gz",
        folder / ".sportstools-20261201-0300.tar.gz.abc.tmp",
    ]
    for path in others:
        path.write_text("not an archive", encoding="utf-8")
    make_archive(folder, NOW - timedelta(days=1))

    assert prune(folder, 0, NOW) == Pruned()
    assert all(path.exists() for path in others)


@pytest.mark.parametrize(
    ("items", "written"),
    [([], ""), (["a"], "a"), (["a", "b"], "a or b"), (["a", "b", "c"], "a, b or c")],
)
def test_either_lists_alternatives_as_a_sentence_does(items: list[str], written: str) -> None:
    assert either(items) == written


class Night:
    """A nightly loop over made-up files, with a clock the test moves."""

    def __init__(self, tmp_path: Path, now: datetime) -> None:
        self.files = write_files(tmp_path)
        self.folder = tmp_path / "backups"
        self.now = now
        self.said: list[str] = []
        self.slept: list[float] = []

    def loop(self, hour: int = 3) -> Nightly:
        return Nightly(
            self.files,
            self.folder,
            keep_days=7,
            hour=hour,
            clock=lambda: self.now,
            sleep=self.sleep,
            say=self.said.append,
        )

    def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        raise StoppedError

    def archives(self) -> list[str]:
        return sorted(path.name for path in self.folder.iterdir())


def test_the_nightly_loop_waits_for_the_hour(tmp_path: Path) -> None:
    night = Night(tmp_path, datetime(2026, 12, 21, 2, 50, tzinfo=UTC))

    assert night.loop().step() == CHECK_EVERY

    assert night.said == []
    assert not night.folder.exists()


def test_the_nightly_loop_backs_up_once_a_day(tmp_path: Path) -> None:
    night = Night(tmp_path, datetime(2026, 12, 21, 3, 0, tzinfo=UTC))
    loop = night.loop()

    loop.step()
    night.now += timedelta(minutes=10)
    loop.step()
    night.now += timedelta(days=1)
    loop.step()

    assert night.archives() == [
        "sportstools-20261221-0300.tar.gz",
        "sportstools-20261222-0310.tar.gz",
    ]
    assert [line.split(" to ")[0] for line in night.said] == [
        "Backed up bets.csv and promos.toml",
        "Backed up bets.csv and promos.toml",
    ]


def test_the_nightly_loop_reads_its_clock_in_utc(tmp_path: Path) -> None:
    night = Night(tmp_path, datetime(2026, 12, 20, 22, 30, tzinfo=NEW_YORK))

    night.loop().step()

    assert night.archives() == ["sportstools-20261221-0330.tar.gz"]


def test_a_night_missed_is_backed_up_when_the_loop_starts(tmp_path: Path) -> None:
    night = Night(tmp_path, datetime(2026, 12, 21, 14, 0, tzinfo=UTC))

    night.loop().step()

    assert night.archives() == ["sportstools-20261221-1400.tar.gz"]


def test_a_day_already_backed_up_is_not_backed_up_again(tmp_path: Path) -> None:
    night = Night(tmp_path, datetime(2026, 12, 21, 4, 0, tzinfo=UTC))
    make_archive(night.folder, datetime(2026, 12, 21, 3, 20, tzinfo=UTC))

    night.loop().step()

    assert night.said == []
    assert night.archives() == ["sportstools-20261221-0320.tar.gz"]


def test_a_failed_night_is_tried_again(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    night = Night(tmp_path, NOW)
    loop = night.loop()
    read_bytes = Path.read_bytes

    def refuse(self: Path) -> bytes:
        raise PermissionError(13, "Permission denied", str(self))

    monkeypatch.setattr(Path, "read_bytes", refuse)
    assert loop.step() == CHECK_EVERY
    monkeypatch.setattr(Path, "read_bytes", read_bytes)
    night.now += CHECK_EVERY
    loop.step()

    assert night.said[0].startswith("error: could not read ")
    assert night.said[0].endswith(": Permission denied Trying again in 10 minutes.")
    assert night.said[1].startswith("Backed up bets.csv and promos.toml to ")
    assert night.archives() == ["sportstools-20261221-0340.tar.gz"]


def test_the_nightly_loop_makes_its_folder_and_says_what_it_does(tmp_path: Path) -> None:
    night = Night(tmp_path, datetime(2026, 12, 21, 1, 0, tzinfo=UTC))

    with pytest.raises(StoppedError):
        night.loop(hour=5).run()

    assert night.folder.is_dir()
    assert night.said == [
        f"Backing up bets.csv, promos.toml and bankroll.toml to {night.folder} each day "
        "after 05:00 UTC, and keeping 7 days of backups. Stop with Ctrl+C."
    ]
    assert night.slept == [CHECK_EVERY.total_seconds()]


def test_a_folder_that_cannot_be_made_stops_the_nightly_loop(tmp_path: Path) -> None:
    night = Night(tmp_path, NOW)
    night.folder = tmp_path / "bets.csv" / "backups"

    with pytest.raises(BackupError, match="could not make "):
        night.loop().run()

    assert night.said == []
    assert (tmp_path / "bets.csv").is_file()


def test_a_folder_that_cannot_be_made_stops_the_backup(tmp_path: Path) -> None:
    files = write_files(tmp_path)

    with pytest.raises(BackupError, match=r"could not write .*sportstools-20261221-0330"):
        back_up(files, files[0] / "backups", 7, NOW)

    assert sorted(path.name for path in tmp_path.iterdir()) == ["bets.csv", "promos.toml"]


def hold(monkeypatch: pytest.MonkeyPatch, *held: Path) -> None:
    """Refuse to delete these files, as Windows does while another program has them open."""
    unlink = Path.unlink

    def refuse(self: Path, missing_ok: bool = False) -> None:
        if self in held:
            raise PermissionError(13, "Permission denied", str(self))
        unlink(self, missing_ok=missing_ok)

    monkeypatch.setattr(Path, "unlink", refuse)


def test_an_old_archive_that_cannot_be_deleted_keeps_neither_the_backup_nor_the_others(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = tmp_path / "backups"
    stuck = make_archive(folder, NOW - timedelta(days=9))
    old = make_archive(folder, NOW - timedelta(days=8))
    hold(monkeypatch, stuck)

    backup = back_up(write_files(tmp_path), folder, 7, NOW)

    assert backup.pruned == Pruned((old,), (f"could not delete {stuck}: Permission denied.",))
    assert sorted(folder.iterdir()) == [stuck, backup.archive]
    assert describe(backup, owner_files(tmp_path), 7) == (
        f"Backed up bets.csv and promos.toml to {backup.archive}. "
        "Deleted 1 backup older than 7 days."
    )


def test_a_night_with_an_old_archive_that_cannot_be_deleted_is_backed_up_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    night = Night(tmp_path, datetime(2026, 12, 21, 3, 0, tzinfo=UTC))
    stuck = make_archive(night.folder, night.now - timedelta(days=9))
    make_archive(night.folder, night.now - timedelta(days=1))
    loop = night.loop()
    well = []

    with monkeypatch.context() as held:
        hold(held, stuck)
        for _ in range(6):
            assert loop.step() == CHECK_EVERY
            well.append(loop.well)
            night.now += CHECK_EVERY
    made = night.folder / "sportstools-20261221-0300.tar.gz"
    left = night.archives()
    loop.step()
    well.append(loop.well)

    assert left == [stuck.name, "sportstools-20261220-0300.tar.gz", made.name]
    assert night.archives() == ["sportstools-20261220-0300.tar.gz", made.name]
    # It is a problem until the archive is gone, and said once, not at each look.
    assert well == [False] * 6 + [True]
    assert night.said == [
        f"Backed up bets.csv and promos.toml to {made}.",
        f"error: could not delete {stuck}: Permission denied. Trying again every 10 minutes.",
        "Deleted 1 backup older than 7 days.",
    ]


def test_an_old_archive_taken_away_by_hand_is_no_problem_any_more(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    night = Night(tmp_path, datetime(2026, 12, 21, 3, 0, tzinfo=UTC))
    stuck = make_archive(night.folder, night.now - timedelta(days=9))
    loop = night.loop()
    with monkeypatch.context() as held:
        hold(held, stuck)
        loop.step()
    stuck.unlink()
    night.now += CHECK_EVERY

    loop.step()

    assert loop.well
    assert len(night.said) == 2


def test_an_old_archive_left_from_before_a_start_is_still_a_problem(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    night = Night(tmp_path, datetime(2026, 12, 21, 4, 0, tzinfo=UTC))
    stuck = make_archive(night.folder, night.now - timedelta(days=9))
    made = make_archive(night.folder, night.now - timedelta(hours=1))
    loop = night.loop()

    with monkeypatch.context() as held:
        hold(held, stuck)
        loop.step()
        well = loop.well
    night.now += CHECK_EVERY
    loop.step()

    assert (well, loop.well) == (False, True)
    assert night.archives() == [made.name]
    assert night.said == [
        f"error: could not delete {stuck}: Permission denied. Trying again every 10 minutes.",
        "Deleted 1 backup older than 7 days.",
    ]


def test_the_next_night_is_backed_up_while_an_old_archive_cannot_be_deleted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    night = Night(tmp_path, datetime(2026, 12, 21, 3, 0, tzinfo=UTC))
    stuck = make_archive(night.folder, night.now - timedelta(days=9))
    hold(monkeypatch, stuck)
    loop = night.loop()

    loop.step()
    night.now += timedelta(days=1)
    loop.step()

    made = ["sportstools-20261221-0300.tar.gz", "sportstools-20261222-0300.tar.gz"]
    assert night.archives() == [stuck.name, *made]
    assert [line.split(" ")[0] for line in night.said] == ["Backed", "error:", "Backed"]
    assert not loop.well


def test_a_backup_that_failed_is_a_problem_until_one_is_made(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    night = Night(tmp_path, datetime(2026, 12, 21, 2, 50, tzinfo=UTC))
    loop = night.loop()
    loop.step()
    waiting = loop.well

    def refuse(_self: Path, _target: Path) -> Path:
        raise OSError(28, "No space left on device")

    with monkeypatch.context() as full:
        full.setattr(Path, "replace", refuse)
        night.now += timedelta(minutes=10)
        loop.step()
    failed = loop.well
    night.now += timedelta(minutes=10)
    loop.step()
    made = loop.well

    assert (waiting, failed, made) == (True, False, True)


def test_a_backup_with_nothing_to_back_up_is_no_problem(tmp_path: Path) -> None:
    night = Night(tmp_path, datetime(2026, 12, 21, 3, 10, tzinfo=UTC))
    for path in night.files:
        path.unlink(missing_ok=True)
    loop = night.loop()

    loop.step()

    assert (loop.well, loop.nothing) == (True, True)
