"""What the backups and the watches keep of what they last did, and the lines on them. Every
time here is made up."""

import json
import logging
import re
from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from sportstools.config import Settings
from sportstools.services import (
    ALERTS,
    BACKUP,
    CLOSES,
    COPIED,
    DIGEST,
    FOLDER,
    NOT_SET_UP,
    OFFSITE,
    PLAYERS,
    SERVICES,
    STARTED,
    Recorder,
    ServiceLine,
    after_look,
    keep_looking,
    service_lines,
)

NEW_YORK = ZoneInfo("America/New_York")
# 1:00 PM Eastern on a Thursday.
NOW = datetime(2026, 12, 31, 18, 0, tzinfo=UTC)
HALF_HOUR = timedelta(minutes=30)


class Clock:
    """A clock the tests move, which can move as it is read."""

    def __init__(self, now: datetime = NOW) -> None:
        self.now = now

    def __call__(self) -> datetime:
        return self.now


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(
        sleeper_username=None,
        cache_dir=tmp_path / "cache",
        data_dir=tmp_path / "data",
        offsite_file=tmp_path / "offsite" / "last-copy",
    )


def record_file(settings: Settings, service: str) -> Path:
    assert settings.data_dir is not None
    return settings.data_dir / FOLDER / f"{service}.json"


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def line(settings: Settings, now: datetime) -> ServiceLine:
    """The one line there is."""
    lines = service_lines(settings, now)
    assert len(lines) == 1
    return lines[0]


def test_a_look_is_kept_with_the_next_and_the_last_that_went_well(
    settings: Settings, clock: Clock
) -> None:
    record = Recorder(settings.data_dir, CLOSES, clock)

    record.looked(HALF_HOUR, well=True)
    clock.now += HALF_HOUR
    record.looked(timedelta(minutes=5), well=False)

    kept = json.loads(record_file(settings, CLOSES).read_text(encoding="utf-8"))
    assert kept == {
        "looked": "2026-12-31T18:30:00+00:00",
        "due": "2026-12-31T18:35:00+00:00",
        "well": "2026-12-31T18:00:00+00:00",
    }
    # Written beside its name and renamed, so nothing else is left there.
    left = [path.name for path in record_file(settings, CLOSES).parent.iterdir()]
    assert left == ["close-watch.json"]


def test_a_wait_over_a_clock_change_is_as_long_as_it_is(settings: Settings) -> None:
    # Half an hour before the clocks go back, at 2 AM on November 1.
    clock = Clock(datetime(2026, 11, 1, 1, 30, tzinfo=NEW_YORK))

    Recorder(settings.data_dir, CLOSES, clock).looked(timedelta(hours=1), well=True)

    kept = json.loads(record_file(settings, CLOSES).read_text(encoding="utf-8"))
    assert (kept["looked"], kept["due"]) == (
        "2026-11-01T05:30:00+00:00",
        "2026-11-01T06:30:00+00:00",
    )


def test_a_service_started_again_goes_on_from_when_a_look_last_went_well(
    settings: Settings, clock: Clock
) -> None:
    Recorder(settings.data_dir, CLOSES, clock).looked(HALF_HOUR, well=True)
    clock.now += timedelta(hours=3)

    Recorder(settings.data_dir, CLOSES, clock).looked(HALF_HOUR, well=False)

    found = line(settings, clock.now)
    assert found.flagged
    assert found.running
    assert found.text == (
        "The closing-price watch runs, but has had a problem since Thu Dec 31, 1:00 PM EST. "
        "On the server, `docker compose logs close-watch` shows why."
    )


def test_with_no_data_folder_nothing_is_kept(clock: Clock, tmp_path: Path) -> None:
    settings = Settings(sleeper_username=None, cache_dir=tmp_path / "cache")
    record = Recorder(None, CLOSES, clock)

    record.looked(HALF_HOUR, well=True)
    record.forget()

    lines = service_lines(settings, NOW)
    left = list(tmp_path.iterdir())
    assert lines == []
    assert left == []


def test_a_record_that_cannot_be_written_is_one_warning(
    tmp_path: Path, clock: Clock, caplog: pytest.LogCaptureFixture
) -> None:
    # A file is where the data folder would be.
    in_the_way = tmp_path / "data"
    in_the_way.write_text("in the way", encoding="utf-8")
    record = Recorder(in_the_way, CLOSES, clock)

    with caplog.at_level(logging.WARNING):
        record.looked(HALF_HOUR, well=True)
        record.looked(HALF_HOUR, well=True)

    messages = [entry.getMessage() for entry in caplog.records]
    assert len(messages) == 1
    assert "could not be kept" in messages[0]
    in_the_way.unlink()
    record.looked(HALF_HOUR, well=True)
    kept = (in_the_way / FOLDER / "close-watch.json").is_file()
    assert kept


def test_a_record_that_fails_half_way_leaves_the_last_one(
    settings: Settings, clock: Clock, monkeypatch: pytest.MonkeyPatch
) -> None:
    record = Recorder(settings.data_dir, CLOSES, clock)
    record.looked(HALF_HOUR, well=True)
    before = record_file(settings, CLOSES).read_bytes()

    def full(_self: Path, _target: Path) -> Path:
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(Path, "replace", full)
    clock.now += HALF_HOUR
    record.looked(HALF_HOUR, well=True)

    left = [path.name for path in record_file(settings, CLOSES).parent.iterdir()]
    after = record_file(settings, CLOSES).read_bytes()
    assert left == ["close-watch.json"]
    assert after == before


def test_forgetting_takes_the_record_out(settings: Settings, clock: Clock) -> None:
    record = Recorder(settings.data_dir, CLOSES, clock)
    record.looked(HALF_HOUR, well=True)

    record.forget()
    # One that is out already is no problem.
    record.forget()

    lines = service_lines(settings, NOW)
    assert lines == []


def test_a_record_that_cannot_be_taken_out_is_a_warning(
    settings: Settings,
    clock: Clock,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    record = Recorder(settings.data_dir, CLOSES, clock)
    record.looked(HALF_HOUR, well=True)

    def refuse(_self: Path, *, missing_ok: bool = False) -> None:
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(Path, "unlink", refuse)
    with caplog.at_level(logging.WARNING):
        record.forget()

    assert "could not be taken out (PermissionError)" in caplog.text


class Steps:
    """A watch that waits as told, then is stopped."""

    def __init__(self, *waits: timedelta) -> None:
        self.waits = list(waits)
        self.well = True

    def step(self) -> timedelta:
        if not self.waits:
            raise KeyboardInterrupt
        return self.waits.pop(0)


def test_the_loop_sleeps_what_each_look_leaves() -> None:
    slept: list[float] = []

    with pytest.raises(KeyboardInterrupt):
        keep_looking(Steps(HALF_HOUR, timedelta(0)), slept.append, None)

    assert slept == [1800, 0]


def test_what_the_check_takes_comes_off_the_wait(settings: Settings, clock: Clock) -> None:
    slept: list[float] = []
    checked: list[datetime] = []

    def check() -> None:
        checked.append(clock.now)
        clock.now += timedelta(seconds=40)

    after = after_look(Recorder(settings.data_dir, ALERTS, clock), clock, check)
    # No check with under a minute to wait: it could make the watch's next look late.
    waits = Steps(HALF_HOUR, timedelta(seconds=59), timedelta(0), timedelta(minutes=1))
    with pytest.raises(KeyboardInterrupt):
        keep_looking(waits, slept.append, after)

    assert slept == [1760, 59, 0, 20]
    assert len(checked) == 2


def test_a_check_longer_than_the_wait_leaves_none(settings: Settings, clock: Clock) -> None:
    def check() -> None:
        clock.now += timedelta(minutes=5)

    after = after_look(Recorder(settings.data_dir, ALERTS, clock), clock, check)
    left = after(timedelta(minutes=2), True)

    assert left == timedelta(0)


def test_only_services_with_a_record_have_a_line_in_the_page_s_order(
    settings: Settings, clock: Clock
) -> None:
    none = service_lines(settings, NOW)
    for service in (PLAYERS, DIGEST, ALERTS, CLOSES, BACKUP):
        Recorder(settings.data_dir, service, clock).looked(HALF_HOUR, well=True)
    assert settings.offsite_file is not None
    write(settings.offsite_file, "copied 2026-12-31T17:20:00Z\n")

    lines = service_lines(settings, NOW)

    assert none == []
    assert [found.service for found in lines] == list(SERVICES)
    assert [found.name for found in lines] == [
        "Backup",
        "Off-server copy",
        "Closing prices",
        "Lineup alerts",
        "Weekly digest",
        "Player list",
    ]
    assert [found.flagged for found in lines] == [False] * len(SERVICES)
    assert [found.text for found in lines][2:] == ["Last looked at Thu Dec 31, 1:00 PM EST."] * 4


def test_a_watch_is_flagged_30_minutes_after_it_should_have_looked_again(
    settings: Settings, clock: Clock
) -> None:
    Recorder(settings.data_dir, PLAYERS, clock).looked(HALF_HOUR, well=True)

    just_before = line(settings, NOW + timedelta(minutes=59))
    late = line(settings, NOW + timedelta(hours=1))

    assert just_before == ServiceLine(
        PLAYERS, "Player list", "Last looked at Thu Dec 31, 1:00 PM EST."
    )
    assert late.flagged
    assert not late.running
    assert late.text == (
        "The player list's watch seems to have stopped: it last looked at Thu Dec 31, 1:00 PM "
        "EST, and should have looked again by Thu Dec 31, 1:30 PM EST. On the server, `docker "
        "compose logs refresh-watch` shows why."
    )


def test_a_watch_that_runs_is_flagged_after_two_hours_with_no_look_that_went_well(
    settings: Settings, clock: Clock
) -> None:
    record = Recorder(settings.data_dir, DIGEST, clock)
    # None has yet, so it counts from the first.
    record.looked(HALF_HOUR, well=False)
    clock.now += timedelta(minutes=119)
    record.looked(HALF_HOUR, well=False)
    before = line(settings, clock.now)
    clock.now += timedelta(minutes=1)
    record.looked(HALF_HOUR, well=False)

    after = line(settings, clock.now)

    assert before.text == "Last looked at Thu Dec 31, 2:59 PM EST."
    assert not before.flagged
    assert after.flagged
    assert after.running
    assert after.text.startswith(
        "The weekly digest's watch runs, but has had a problem since Thu Dec 31, 1:00 PM EST."
    )


# The archive the loop makes after 03:00 UTC, by when it was made.
MADE = datetime(2026, 12, 31, 3, 10, tzinfo=UTC)


def nightly_look(
    settings: Settings, now: datetime, *, archive: datetime | None = None, nothing: bool = False
) -> None:
    Recorder(settings.data_dir, BACKUP, Clock(now)).looked(
        timedelta(minutes=10), well=True, archive=archive, nothing=nothing
    )


@pytest.mark.parametrize(
    ("archive", "nothing", "text"),
    [
        (MADE, False, "The last backup was made at Wed Dec 30, 10:10 PM EST."),
        (
            None,
            True,
            "There was nothing to back up yet when it last looked, at Thu Dec 31, 1:00 PM EST.",
        ),
        (
            None,
            False,
            "No backup had been made yet when it last looked, at Thu Dec 31, 1:00 PM EST.",
        ),
    ],
)
def test_the_backup_says_when_the_last_was_made(
    settings: Settings, archive: datetime | None, nothing: bool, text: str
) -> None:
    nightly_look(settings, NOW, archive=archive, nothing=nothing)

    found = line(settings, NOW)

    assert found == ServiceLine(BACKUP, "Backup", text)


def test_a_backup_over_28_hours_old_is_flagged(settings: Settings) -> None:
    # Made by hand just after midnight UTC, and the next is 27 hours later: no false alarm.
    by_hand = datetime(2026, 12, 31, 0, 5, tzinfo=UTC)
    due = datetime(2027, 1, 1, 3, 9, tzinfo=UTC)
    nightly_look(settings, due, archive=by_hand)
    before = line(settings, due)
    late = by_hand + timedelta(hours=28, minutes=1)
    nightly_look(settings, late, archive=by_hand)

    found = line(settings, late)

    assert not before.flagged
    assert found.flagged
    assert found.running
    assert found.text == (
        "The last backup was made at Wed Dec 30, 7:05 PM EST, over 28 hours ago. On the "
        "server, `docker compose logs backup` shows why."
    )


def test_an_old_backup_says_when_the_files_are_gone(settings: Settings) -> None:
    now = MADE + timedelta(days=2)
    nightly_look(settings, now, archive=MADE, nothing=True)

    found = line(settings, now)

    assert found.flagged
    assert "over 28 hours ago, and there was nothing to back up at the last try." in found.text


def test_a_backup_loop_that_stopped_says_so_and_when_the_last_was_made(settings: Settings) -> None:
    nightly_look(settings, NOW, archive=MADE)

    found = line(settings, NOW + timedelta(minutes=40))

    assert found.flagged
    assert not found.running
    assert found.text == (
        "The nightly backup seems to have stopped: it last looked at Thu Dec 31, 1:00 PM EST, "
        "and should have looked again by Thu Dec 31, 1:10 PM EST. The last backup was made at "
        "Wed Dec 30, 10:10 PM EST. On the server, `docker compose logs backup` shows why."
    )


@pytest.mark.parametrize(
    ("kept", "flagged", "text"),
    [
        (
            "copied 2026-12-31T15:00:00Z\n",
            False,
            "The last copy off the server went through at Thu Dec 31, 10:00 AM EST.",
        ),
        (
            "copied 2026-12-31T14:59:59Z\n",
            True,
            (
                "The last copy off the server went through at Thu Dec 31, 9:59 AM EST, over 3 "
                "hours ago. On the server, `docker compose logs backup-offsite` shows why."
            ),
        ),
        (
            "started 2026-12-31T17:59:00Z\n",
            False,
            (
                "The off-server copier started at Thu Dec 31, 12:59 PM EST, and no copy has "
                "gone through yet."
            ),
        ),
        (
            "started 2026-12-31T14:00:00Z\n",
            True,
            (
                "The off-server copier started at Thu Dec 31, 9:00 AM EST, and no copy has "
                "gone through yet, over 3 hours on. On the server, `docker compose logs "
                "backup-offsite` shows why."
            ),
        ),
        ("not set up\n", False, "Not set up, so the backups stay on this server only."),
    ],
)
def test_the_off_server_copy_says_when_the_last_went_through(
    settings: Settings, kept: str, flagged: bool, text: str
) -> None:
    assert settings.offsite_file is not None
    write(settings.offsite_file, kept)

    found = line(settings, NOW)

    assert (found.service, found.name) == (OFFSITE, "Off-server copy")
    assert (found.flagged, found.text) == (flagged, text)


TIMES = '"looked": "2026-12-31T18:00:00+00:00", "due": "2026-12-31T18:30:00+00:00"'


@pytest.mark.parametrize(
    "text",
    [
        "",
        "half a rec",
        "[]",
        "{}",
        f"{{{TIMES}}}",
        f'{{{TIMES}, "well": 5}}',
        f'{{{TIMES}, "well": "yesterday"}}',
        # With no zone, which time it is cannot be known.
        f'{{{TIMES}, "well": "2026-12-31T18:00:00"}}',
        # Too far off to show in Eastern time.
        f'{{{TIMES}, "well": "0001-01-01T00:00:00+00:00"}}',
    ],
)
def test_a_record_that_cannot_be_read_says_so(settings: Settings, text: str) -> None:
    write(record_file(settings, ALERTS), text)
    write(record_file(settings, PLAYERS), f'{{{TIMES}, "well": "2026-12-31T18:00:00+00:00"}}')

    alerts, players = service_lines(settings, NOW)

    assert alerts.flagged
    assert not alerts.running
    assert alerts.text == (
        "The lineup alerts' watch keeps a record of what it did, which cannot be read now (it "
        "holds no record). On the server, `docker compose logs alerts-watch` shows whether it "
        "still works."
    )
    # The others are said as before.
    assert not players.flagged


@pytest.mark.parametrize("text", ["", "copied", "copied yesterday", "moved 2026-12-31T18:00:00Z"])
def test_a_copier_s_file_that_cannot_be_read_says_so(settings: Settings, text: str) -> None:
    assert settings.offsite_file is not None
    write(settings.offsite_file, text)

    found = line(settings, NOW)

    assert found.flagged
    assert "cannot be read now (it holds no record)" in found.text


def test_a_file_that_is_not_text_says_so(settings: Settings) -> None:
    path = record_file(settings, CLOSES)
    path.parent.mkdir(parents=True)
    path.write_bytes(b"\xff\xfe\x00")

    found = line(settings, NOW)

    assert found.flagged


def test_a_file_that_may_not_be_read_names_why(
    settings: Settings, clock: Clock, monkeypatch: pytest.MonkeyPatch
) -> None:
    Recorder(settings.data_dir, CLOSES, clock).looked(HALF_HOUR, well=True)

    def refuse(_self: Path, **_: object) -> str:
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(Path, "read_text", refuse)
    lines = service_lines(settings, NOW)

    # The rest have a record none can tell of either, so each is said.
    assert [found.service for found in lines] == list(SERVICES)
    unsaid = [found.name for found in lines if "now (PermissionError)" not in found.text]
    assert unsaid == []


def test_the_copier_s_words_and_the_services_names_are_the_compose_file_s() -> None:
    compose = (Path(__file__).parents[1] / "deploy" / "compose.yaml").read_text(encoding="utf-8")

    named = re.findall(r"^  ([a-z-]+):$", compose, flags=re.MULTILINE)
    said = re.findall(r"""keep "([a-z ]+?) ?(?:\$\$\(now\))?\"""", compose)

    assert set(SERVICES) <= set(named)
    assert set(said) == {COPIED, STARTED, NOT_SET_UP}
