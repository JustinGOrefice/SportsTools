import json
import tarfile
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from sportstools.backup.archive import archive_name
from sportstools.backup.command import HOUR_ALONE, NO_FOLDER, back_up_command
from sportstools.cli import build_parser, main
from sportstools.config import Settings
from sportstools.services import BACKUP, FOLDER

NOW = datetime(2026, 12, 21, 5, 0, tzinfo=UTC)


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    bets = tmp_path / "bets.csv"
    bets.write_text("a made-up bet log\n", encoding="utf-8")
    return Settings(
        sleeper_username=None,
        cache_dir=tmp_path / "cache",
        bets_file=bets,
        promos_file=tmp_path / "promos.toml",
        bankroll_file=tmp_path / "bankroll.toml",
        data_dir=tmp_path / "data",
    )


def stop(_seconds: float) -> None:
    raise KeyboardInterrupt


def test_a_backup_goes_in_the_data_folder(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    code = main(["backup"], settings=settings)

    assert code == 0

    assert settings.data_dir is not None
    made = list((settings.data_dir / "backups").iterdir())
    assert len(made) == 1
    assert capsys.readouterr().out == f"Backed up bets.csv to {made[0]}.\n"


def test_a_backup_goes_where_it_is_told(
    settings: Settings, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    args = build_parser().parse_args(["backup", "--to", str(tmp_path / "elsewhere")])

    code = back_up_command(args, settings, clock=lambda: NOW, sleep=stop)

    assert code == 0

    archive = tmp_path / "elsewhere" / archive_name(NOW)
    assert archive.is_file()
    assert capsys.readouterr().out == f"Backed up bets.csv to {archive}.\n"


def test_the_bet_log_s_history_is_backed_up_beside_it(
    settings: Settings, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    history = settings.bets_file.with_name("bets.history.csv")
    history.write_bytes(b"a made-up bet removed from the log\n")
    args = build_parser().parse_args(["backup", "--to", str(tmp_path / "backups")])

    code = back_up_command(args, settings, clock=lambda: NOW, sleep=stop)

    assert code == 0

    archive = tmp_path / "backups" / archive_name(NOW)
    assert capsys.readouterr().out == f"Backed up bets.csv and bets.history.csv to {archive}.\n"
    with tarfile.open(archive) as tar:
        names = tar.getnames()
        kept = tar.extractfile("bets.history.csv")
        assert kept is not None
        held = kept.read()

    assert names == ["bets.csv", "bets.history.csv"]
    assert held == b"a made-up bet removed from the log\n"


def test_with_no_data_folder_it_asks_where(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    settings = Settings(
        sleeper_username=None, cache_dir=settings.cache_dir, bets_file=settings.bets_file
    )

    code = main(["backup"], settings=settings)

    assert code == 2

    assert capsys.readouterr().err == f"{NO_FOLDER}\n"


def test_an_hour_goes_with_nightly(settings: Settings, capsys: pytest.CaptureFixture[str]) -> None:
    code = main(["backup", "--hour", "4"], settings=settings)

    assert code == 2

    assert capsys.readouterr().err == f"{HOUR_ALONE}\n"
    assert settings.data_dir is not None
    assert not (settings.data_dir / "backups").exists()


@pytest.mark.parametrize(
    ("argv", "expected"),
    [
        (["backup", "--keep", "0"], "expected a whole number of days, 1 or more: '0'"),
        (["backup", "--keep", "a week"], "expected a whole number of days, 1 or more: 'a week'"),
        (["backup", "--nightly", "--hour", "24"], "expected an hour from 0 to 23: '24'"),
        (["backup", "--nightly", "--hour", "noon"], "expected an hour from 0 to 23: 'noon'"),
    ],
)
def test_days_and_hours_are_checked(
    argv: list[str], expected: str, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit) as stopped:
        main(argv, settings=settings)

    assert stopped.value.code == 2
    assert expected in capsys.readouterr().err


def test_an_old_archive_that_cannot_be_deleted_is_a_warning(
    settings: Settings,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    folder = tmp_path / "backups"
    folder.mkdir()
    stuck = folder / archive_name(NOW - timedelta(days=9))
    stuck.write_bytes(b"made nine days ago")

    def refuse(self: Path, missing_ok: bool = False) -> None:
        raise PermissionError(13, "Permission denied", str(self))

    monkeypatch.setattr(Path, "unlink", refuse)
    args = build_parser().parse_args(["backup", "--to", str(folder)])

    code = back_up_command(args, settings, clock=lambda: NOW, sleep=stop)

    assert code == 0

    said = capsys.readouterr()
    assert said.out == f"Backed up bets.csv to {folder / archive_name(NOW)}.\n"
    assert said.err == f"warning: could not delete {stuck}: Permission denied.\n"


def test_a_backup_that_fails_says_why(
    settings: Settings, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = tmp_path / "backups"
    folder.mkdir()
    (folder / archive_name(NOW)).write_bytes(b"made a moment ago")
    args = build_parser().parse_args(["backup", "--to", str(folder)])

    code = back_up_command(args, settings, clock=lambda: NOW, sleep=stop)

    assert code == 1

    assert capsys.readouterr().err == (
        f"error: {folder / archive_name(NOW)} is already there. Try again in a minute.\n"
    )


def test_nightly_backs_up_until_it_is_stopped(
    settings: Settings, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = tmp_path / "backups"
    args = build_parser().parse_args(
        ["backup", "--nightly", "--hour", "5", "--keep", "3", "--to", str(folder)]
    )

    code = back_up_command(args, settings, clock=lambda: NOW, sleep=stop)

    assert code == 0

    archive = folder / archive_name(NOW)
    assert archive.is_file()
    assert capsys.readouterr().out.splitlines() == [
        f"Backing up bets.csv, bets.history.csv, promos.toml and bankroll.toml to {folder} "
        "each day after 05:00 UTC, and keeping 3 days of backups. Stop with Ctrl+C.",
        f"Backed up bets.csv to {archive}.",
        "Stopped backing up.",
    ]


def test_nightly_starts_at_three_unless_told(
    settings: Settings, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    args = build_parser().parse_args(["backup", "--nightly", "--to", str(tmp_path / "b")])

    code = back_up_command(args, settings, clock=lambda: NOW, sleep=stop)

    assert code == 0

    assert "each day after 03:00 UTC, and keeping 7 days" in capsys.readouterr().out


def test_nightly_without_its_folder_stops(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    under_a_file = settings.bets_file / "backups"
    args = build_parser().parse_args(["backup", "--nightly", "--to", str(under_a_file)])

    code = back_up_command(args, settings, clock=lambda: NOW, sleep=stop)

    assert code == 1

    assert capsys.readouterr().err.startswith(f"error: could not make {under_a_file}: ")


def nightly_records(settings: Settings, folder: Path, now: datetime) -> list[dict[str, object]]:
    """What the nightly loop keeps after its first look at `now`, before Ctrl+C, and that
    after it nothing is left."""
    assert settings.data_dir is not None
    record = settings.data_dir / FOLDER / f"{BACKUP}.json"
    kept: list[dict[str, object]] = []

    def pause(_seconds: float) -> None:
        kept.append(json.loads(record.read_text(encoding="utf-8")))
        raise KeyboardInterrupt

    args = build_parser().parse_args(["backup", "--nightly", "--to", str(folder)])
    code = back_up_command(args, settings, clock=lambda: now, sleep=pause)
    left = record.exists()
    assert (code, left) == (0, False)
    return kept


def test_nightly_keeps_when_the_newest_archive_was_made(settings: Settings, tmp_path: Path) -> None:
    folder = tmp_path / "backups"
    by_hand = build_parser().parse_args(["backup", "--to", str(folder)])

    made = nightly_records(settings, folder, NOW)
    # One made by hand the same day, by another command, counts too.
    later = NOW + timedelta(hours=4)
    code = back_up_command(by_hand, settings, clock=lambda: later, sleep=stop)
    after = nightly_records(settings, folder, NOW + timedelta(hours=5))

    assert code == 0
    assert made == [
        {
            "looked": "2026-12-21T05:00:00+00:00",
            "due": "2026-12-21T05:10:00+00:00",
            "well": "2026-12-21T05:00:00+00:00",
            "archive": "2026-12-21T05:00:00+00:00",
            "nothing": False,
            "hour": 3,
        }
    ]
    assert after[0]["archive"] == "2026-12-21T09:00:00+00:00"


def test_nightly_keeps_that_there_was_nothing_to_back_up(
    settings: Settings, tmp_path: Path
) -> None:
    settings.bets_file.unlink()

    kept = nightly_records(settings, tmp_path / "backups", NOW)

    assert [(one["archive"], one["nothing"]) for one in kept] == [(None, True)]


def test_nightly_keeps_a_backup_that_failed_as_no_good_look(
    settings: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = tmp_path / "backups"
    assert settings.data_dir is not None
    record = settings.data_dir / FOLDER / f"{BACKUP}.json"
    record.parent.mkdir(parents=True)
    before = "2026-12-21T04:50:00+00:00"
    record.write_text(
        json.dumps({"looked": before, "due": before, "well": before}), encoding="utf-8"
    )

    def refuse(_self: Path) -> bytes:
        raise PermissionError(13, "Permission denied", "bets.csv")

    monkeypatch.setattr(Path, "read_bytes", refuse)
    kept = nightly_records(settings, folder, NOW)

    assert [(one["looked"], one["well"]) for one in kept] == [("2026-12-21T05:00:00+00:00", before)]
