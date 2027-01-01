"""What the backups and the watches keep of what they last did, and the lines on them. Every
time here is made up."""

import json
import logging
import os
import re
import shutil
import sqlite3
import subprocess
from contextlib import closing
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from sportstools import services
from sportstools.config import Settings
from sportstools.push.webpush import Subscription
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
from sportstools.store import FILE_NAME, Reach, Store

NEW_YORK = ZoneInfo("America/New_York")
# 1:00 PM Eastern on a Thursday.
NOW = datetime(2026, 12, 31, 18, 0, tzinfo=UTC)
HALF_HOUR = timedelta(minutes=30)

COMPOSE = Path(__file__).parents[1] / "deploy" / "compose.yaml"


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
    # It fails at every start, half an hour apart.
    for _ in range(4):
        clock.now += HALF_HOUR
        Recorder(settings.data_dir, CLOSES, clock).looked(HALF_HOUR, well=False)

    found = line(settings, clock.now)
    assert found.flagged
    assert found.running
    assert found.text == (
        "The closing-price watch runs, but has had a problem since Thu Dec 31, 1:00 PM EST. "
        "On the server, `docker compose logs close-watch` shows why."
    )


@pytest.mark.parametrize("again", [True, False], ids=["a server that was off", "a computer asleep"])
def test_time_in_which_it_did_not_run_is_no_problem_of_the_service_s(
    settings: Settings, clock: Clock, again: bool
) -> None:
    record = Recorder(settings.data_dir, PLAYERS, clock)
    record.looked(HALF_HOUR, well=True)
    clock.now += timedelta(hours=5)
    if again:
        record = Recorder(settings.data_dir, PLAYERS, clock)
    # The network is not up yet at its first looks.
    record.looked(timedelta(minutes=5), well=False)
    clock.now += timedelta(minutes=5)
    record.looked(HALF_HOUR, well=False)
    first = line(settings, clock.now)
    # Two hours after the first of them it is a problem all the same.
    for _ in range(4):
        clock.now += HALF_HOUR
        record.looked(HALF_HOUR, well=False)

    later = line(settings, clock.now)

    assert not first.flagged
    assert later.flagged
    assert "has had a problem since Thu Dec 31, 6:00 PM EST." in later.text


def test_a_service_that_died_in_a_try_knows_it_when_started_again(
    settings: Settings, clock: Clock
) -> None:
    first = Recorder(settings.data_dir, ALERTS, clock)
    first.looked(HALF_HOUR, well=True)
    clock.now += HALF_HOUR
    first.trying()
    in_a_try = json.loads(record_file(settings, ALERTS).read_text(encoding="utf-8"))
    # Started again and again, it dies in each try for the hour before a kickoff.
    clock.now += timedelta(hours=1)
    again = Recorder(settings.data_dir, ALERTS, clock)
    while_dying = line(settings, clock.now)
    # Past the kickoff there is nothing to try, and the watch says that it is not well.
    again.looked(HALF_HOUR, well=False)
    clock.now += HALF_HOUR
    again.looked(HALF_HOUR, well=False)
    after = line(settings, clock.now)
    last = Recorder(settings.data_dir, ALERTS, clock)

    assert in_a_try == {
        "looked": "2026-12-31T18:00:00+00:00",
        "due": "2026-12-31T18:30:00+00:00",
        "well": "2026-12-31T18:00:00+00:00",
        "trying": True,
    }
    assert (first.died, again.died, last.died) == (False, True, False)
    assert "seems to have stopped" in while_dying.text
    # That is no time in which it did not run, so it counts from its last good look.
    assert after.flagged
    assert "runs, but has had a problem since Thu Dec 31, 1:00 PM EST." in after.text


def test_a_try_that_fails_once_a_service_is_started_again_counts_from_then(
    settings: Settings, clock: Clock
) -> None:
    Recorder(settings.data_dir, CLOSES, clock).looked(HALF_HOUR, well=True)
    # Stopped for three days, and a price is due as soon as it is started.
    clock.now += timedelta(days=3)
    record = Recorder(settings.data_dir, CLOSES, clock)
    record.trying()
    record.looked(HALF_HOUR, well=False)
    first = line(settings, clock.now)
    for _ in range(4):
        clock.now += HALF_HOUR
        record.trying()
        record.looked(HALF_HOUR, well=False)
    later = line(settings, clock.now)

    assert not first.flagged
    assert later.flagged
    assert "has had a problem since Sun Jan 3, 1:00 PM EST." in later.text


def test_a_service_that_dies_in_its_first_try_leaves_a_record(
    settings: Settings, clock: Clock
) -> None:
    Recorder(settings.data_dir, ALERTS, clock).trying()

    again = Recorder(settings.data_dir, ALERTS, clock)
    found = line(settings, NOW + HALF_HOUR)

    assert again.died
    assert found.flagged


def test_with_no_data_folder_nothing_is_kept(clock: Clock, tmp_path: Path) -> None:
    settings = Settings(sleeper_username=None, cache_dir=tmp_path / "cache")
    record = Recorder(None, CLOSES, clock)

    record.trying()
    record.looked(HALF_HOUR, well=True)
    record.forget()

    lines = service_lines(settings, NOW)
    left = list(tmp_path.iterdir())
    assert lines == []
    assert left == []
    # Nothing went wrong, so the checks beside the watch go on as ever.
    assert record.kept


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
    could = record.kept
    assert len(messages) == 1
    assert "could not be kept" in messages[0]
    assert could is False
    in_the_way.unlink()
    record.looked(HALF_HOUR, well=True)
    kept = (in_the_way / FOLDER / "close-watch.json").is_file()
    can = record.kept
    assert kept
    assert can is True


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
    for wait in (30, 30, 30, 29):
        clock.now += timedelta(minutes=wait)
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
    settings: Settings,
    now: datetime,
    *,
    archive: datetime | None = None,
    nothing: bool = False,
    hour: int = 3,
) -> None:
    Recorder(settings.data_dir, BACKUP, Clock(now)).looked(
        timedelta(minutes=10), well=True, archive=archive, nothing=nothing, hour=hour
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


def test_a_loop_that_backs_up_at_a_later_hour_gets_as_many_hours_more(settings: Settings) -> None:
    # With --hour 23, one made by hand just after midnight is that day's, and the next is due
    # at 11 PM the day after, 47 hours later: no false alarm.
    by_hand = datetime(2026, 12, 29, 0, 5, tzinfo=UTC)
    due = datetime(2026, 12, 30, 23, 9, tzinfo=UTC)
    nightly_look(settings, due, archive=by_hand, hour=23)
    before = line(settings, due)
    late = by_hand + timedelta(hours=48, minutes=1)
    nightly_look(settings, late, archive=by_hand, hour=23)

    found = line(settings, late)

    assert not before.flagged
    assert found.flagged
    assert "over 48 hours ago." in found.text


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
        # No hour of the day.
        f'{{{TIMES}, "well": "2026-12-31T18:00:00+00:00", "hour": 24}}',
    ],
)
def test_a_record_that_cannot_be_read_says_so(settings: Settings, text: str) -> None:
    write(record_file(settings, ALERTS), text)
    write(record_file(settings, PLAYERS), f'{{{TIMES}, "well": "2026-12-31T18:00:00+00:00"}}')

    alerts, players = service_lines(settings, NOW)

    assert alerts.flagged
    assert not alerts.running
    assert alerts.text == (
        "The lineup alerts' watch keeps a file that says what it last did, and that file is "
        "empty or damaged. On the server, `docker compose logs alerts-watch` shows whether it "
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
    assert "that file is empty or damaged." in found.text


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
    why = "that file cannot be read now (PermissionError)."
    unsaid = [found.name for found in lines if why not in found.text]
    assert unsaid == []


PHONE = Subscription("https://fcm.googleapis.com/fcm/send/made-up-phone", "a key", "a secret")
LAPTOP = Subscription("https://fcm.googleapis.com/fcm/send/made-up-laptop", "a key", "a secret")
# When the phone's push service first refused a notification, and the laptop's: 10 and 11 AM.
PHONE_REFUSED = NOW - timedelta(hours=3)
LAPTOP_REFUSED = NOW - timedelta(hours=2)


@pytest.fixture
def refused(settings: Settings, clock: Clock) -> Settings:
    """The settings of a server whose watches work, while the push service of each of its two
    devices refuses what it is sent."""
    for service in (CLOSES, ALERTS, DIGEST):
        Recorder(settings.data_dir, service, clock).looked(HALF_HOUR, well=True)
    kept = store(settings)
    for device in (PHONE, LAPTOP):
        kept.save_device(device, NOW - timedelta(days=1))
    kept.save_refusals([PHONE.endpoint], [], PHONE_REFUSED)
    kept.save_refusals([LAPTOP.endpoint], [], LAPTOP_REFUSED)
    return replace(settings, push_key="a made-up key")


def store(settings: Settings) -> Store:
    assert settings.data_dir is not None
    return Store(settings.data_dir / FILE_NAME)


def flagged(settings: Settings, now: datetime = NOW) -> list[str]:
    """The services whose lines are flagged."""
    return [found.service for found in service_lines(settings, now) if found.flagged]


def test_the_watches_that_send_are_flagged_while_every_push_service_refuses(
    refused: Settings,
) -> None:
    closes, alerts, digest = service_lines(refused, NOW)

    # Since the last of the two was refused, as the laptop got them until then.
    said = (
        "runs, but its notifications reach no device: the push service of every device that has "
        "them on has refused them since Thu Dec 31, 11:00 AM EST. On each device, under "
        "Notifications on this page, turn them off and on again, or only on where they are off, "
        "then press Send a test, which says whether it went through. This line changes only "
        "once the page is opened again. On the server, `docker compose logs alerts-watch "
        "digest-watch` shows more."
    )
    assert (alerts.name, digest.name) == ("Lineup alerts", "Weekly digest")
    assert alerts.text == f"The lineup alerts' watch {said}"
    assert digest.text == f"The weekly digest's watch {said}"
    # Both still look, and it is the push services alone that they are flagged for.
    both = [(line.flagged, line.running, line.reaches_none) for line in (alerts, digest)]
    assert both == [(True, True, True)] * 2
    # The rest send nothing of their own.
    assert (closes.flagged, closes.reaches_none) == (False, False)
    assert closes.text == "Last looked at Thu Dec 31, 1:00 PM EST."


def test_one_device_that_can_be_sent_to_is_enough(refused: Settings) -> None:
    kept = store(refused)
    # The phone gets one again, and then it alone is refused, with the laptop taken out.
    kept.save_refusals([], [PHONE.endpoint], NOW)
    one_of_two = flagged(refused)
    kept.save_refusals([PHONE.endpoint], [], NOW)
    kept.turn_off_device(LAPTOP.endpoint)
    the_only_one = flagged(refused)
    # Turned off and on again, it has a new address at its push service.
    kept.turn_off_device(PHONE.endpoint)
    no_device = flagged(refused)
    kept.save_device(replace(PHONE, endpoint=f"{PHONE.endpoint}-again"), NOW)
    on_again = flagged(refused)

    assert one_of_two == []
    assert the_only_one == [ALERTS, DIGEST]
    assert no_device == []
    assert on_again == []


def test_a_watch_s_own_problem_comes_before_the_push_services(
    refused: Settings, clock: Clock
) -> None:
    # The alerts' watch has had a problem for 2 hours, and the digest's has stopped.
    alerts = Recorder(refused.data_dir, ALERTS, clock)
    for _ in range(4):
        clock.now += HALF_HOUR
        alerts.looked(HALF_HOUR, well=False)

    _, troubled, stopped = service_lines(refused, clock.now)

    assert "runs, but has had a problem since" in troubled.text
    assert "seems to have stopped" in stopped.text
    assert [troubled.flagged, stopped.flagged] == [True, True]
    assert [troubled.reaches_none, stopped.reaches_none] == [False, False]


def test_with_no_key_nothing_is_sent_so_no_push_service_refuses(refused: Settings) -> None:
    # The page says itself that the service has no key.
    found = flagged(replace(refused, push_key=None))

    assert found == []


def test_only_a_watch_with_a_record_has_a_line_while_they_refuse(
    refused: Settings, clock: Clock
) -> None:
    Recorder(refused.data_dir, ALERTS, clock).forget()

    found = service_lines(refused, NOW)

    assert [line.service for line in found] == [CLOSES, DIGEST]
    assert found[1].reaches_none


def test_a_store_that_is_locked_or_damaged_flags_nothing(
    refused: Settings, monkeypatch: pytest.MonkeyPatch, store_waits: list[float]
) -> None:
    monkeypatch.setattr(services, "PATIENCE", 0)
    path = store(refused).path
    with closing(sqlite3.connect(path)) as other:
        other.execute("BEGIN EXCLUSIVE")
        store_waits.clear()
        locked = flagged(refused)
        # As long as the page waits, and not the 5 seconds that other callers do.
        waited = list(store_waits)
    path.write_text("not a database", encoding="utf-8")
    damaged = flagged(refused)
    path.unlink()
    none = flagged(refused)
    made = path.exists()

    assert (locked, damaged, none) == ([], [], [])
    assert waited == [0]
    assert not made


def test_the_store_is_left_alone_where_no_line_could_change(
    refused: Settings, monkeypatch: pytest.MonkeyPatch, clock: Clock
) -> None:
    read: list[Path] = []

    def reach(self: Store) -> Reach:
        read.append(self.path)
        return Reach()

    monkeypatch.setattr(Store, "reach", reach)
    service_lines(refused, NOW)
    once = len(read)
    # Hours later both have stopped, and once they are stopped on purpose they have no line.
    service_lines(refused, NOW + timedelta(hours=5))
    for service in (ALERTS, DIGEST):
        Recorder(refused.data_dir, service, clock).forget()
    service_lines(refused, NOW)

    assert once == 1
    assert len(read) == once


# When the push service of the last device with notifications on said that they had ended.
DROPPED_AT = datetime(2026, 12, 25, 0, 15, 5, tzinfo=UTC)


@pytest.fixture
def dropped(refused: Settings) -> Settings:
    """The settings of a server whose watches work, and whose two devices were dropped, the
    laptop a day before the phone."""
    kept = store(refused)
    kept.drop_device(LAPTOP.endpoint, DROPPED_AT - timedelta(days=1))
    kept.drop_device(PHONE.endpoint, DROPPED_AT)
    return refused


def test_the_watches_that_send_are_flagged_once_the_last_device_was_dropped(
    dropped: Settings,
) -> None:
    closes, alerts, digest = service_lines(dropped, NOW)

    said = (
        "runs, but no device gets its notifications: the last one that had them on was dropped "
        "at Thu Dec 24, 7:15 PM EST, as its push service said that they had ended there. On "
        "each device, under Notifications on this page, turn them on again, then press Send a "
        "test, which says whether it went through. This line changes only once the page is "
        "opened again."
    )
    assert alerts.text == f"The lineup alerts' watch {said}"
    assert digest.text == f"The weekly digest's watch {said}"
    both = [(line.flagged, line.running, line.reaches_none) for line in (alerts, digest)]
    assert both == [(True, True, True)] * 2
    assert not closes.flagged


def test_a_last_device_that_could_not_be_sent_to_is_given_that_reason(
    refused: Settings,
) -> None:
    kept = store(refused)
    kept.turn_off_device(LAPTOP.endpoint)
    kept.drop_device(PHONE.endpoint, DROPPED_AT, unusable=True)

    _, alerts, digest = service_lines(refused, NOW)

    said = (
        "runs, but no device gets its notifications: the last one that had them on was dropped "
        "at Thu Dec 24, 7:15 PM EST, as the address or a key kept for it could not be used. On "
        "each device, under Notifications on this page, turn them on again, then press Send a "
        "test, which says whether it went through. This line changes only once the page is "
        "opened again."
    )
    assert alerts.text == f"The lineup alerts' watch {said}"
    assert digest.text == f"The weekly digest's watch {said}"
    both = [(line.flagged, line.running, line.reaches_none) for line in (alerts, digest)]
    assert both == [(True, True, True)] * 2


def test_a_device_on_or_turned_off_in_the_app_ends_that_the_last_was_dropped(
    refused: Settings,
) -> None:
    kept = store(refused)
    # The phone is dropped while the laptop is on, whose push service took one since.
    kept.save_refusals([], [LAPTOP.endpoint], NOW)
    kept.drop_device(PHONE.endpoint, DROPPED_AT)
    one_on = flagged(refused)
    kept.turn_off_device(LAPTOP.endpoint)
    turned_off = flagged(refused)
    kept.save_device(PHONE, NOW)
    kept.drop_device(PHONE.endpoint, DROPPED_AT)
    none_on = flagged(refused)
    kept.save_device(PHONE, NOW)
    on_again = flagged(refused)

    assert (one_on, turned_off, on_again) == ([], [], [])
    assert none_on == [ALERTS, DIGEST]


def test_a_watch_s_own_problem_comes_before_that_the_last_device_was_dropped(
    dropped: Settings, clock: Clock
) -> None:
    clock.now += timedelta(hours=2)
    Recorder(dropped.data_dir, ALERTS, clock).looked(HALF_HOUR, well=True)

    _, alerts, digest = service_lines(dropped, clock.now)

    assert "no device gets its notifications" in alerts.text
    assert "seems to have stopped" in digest.text
    assert [alerts.reaches_none, digest.reaches_none] == [True, False]


def test_a_dropped_device_is_not_said_where_nothing_can_be_sent_or_read(
    dropped: Settings,
) -> None:
    no_key = flagged(replace(dropped, push_key=None))
    path = store(dropped).path
    with closing(sqlite3.connect(path)) as connection, connection:
        connection.execute("UPDATE push_sent SET sent = 'not a time'")
    no_time = flagged(dropped)
    path.write_text("not a database", encoding="utf-8")
    no_store = flagged(dropped)

    assert (no_key, no_time, no_store) == ([], [], [])


def test_the_store_is_opened_once_for_both_lines(
    dropped: Settings, store_waits: list[float]
) -> None:
    store_waits.clear()

    service_lines(dropped, NOW)

    assert store_waits == [services.PATIENCE]


def test_the_copier_s_words_and_the_services_names_are_the_compose_file_s() -> None:
    compose = COMPOSE.read_text(encoding="utf-8")

    named = re.findall(r"^  ([a-z-]+):$", compose, flags=re.MULTILINE)
    said = re.findall(r"""keep "([a-z ]+?) ?(?:\$\$\(now\))?\"""", compose)

    assert set(SERVICES) <= set(named)
    assert set(said) == {COPIED, STARTED, NOT_SET_UP}


def copier_loop() -> str:
    """The off-server copier's loop from the compose file, as its shell gets it, with its
    folders in the one it is run in."""
    compose = COMPOSE.read_text(encoding="utf-8")
    after = compose.split('entrypoint: ["/bin/sh", "-c"]\n    command:\n      - |\n')[1]
    lines = after.split("    volumes:\n")[0].splitlines()
    script = "\n".join(line.removeprefix(" " * 8) for line in lines) + "\n"
    return script.replace("$$", "$").replace("/status/", "status/").replace("/data/", "data/")


def stand_in(folder: Path, name: str, script: str) -> None:
    """A command of the loop's that does as `script` says."""
    path = folder / name
    path.write_text(f"#!/bin/sh\n{script}\n", encoding="utf-8", newline="\n")
    path.chmod(0o755)


# What the copier's file says, with every time in it left out.
@pytest.mark.parametrize(
    ("before", "bucket", "copies", "after"),
    [
        (None, True, True, "copied TIME"),
        (None, True, False, "started TIME"),
        # A copy that failed writes nothing, so the last one's time grows old.
        ("copied 2026-12-31T15:00:00Z", True, False, "copied 2026-12-31T15:00:00Z"),
        ("started 2026-12-31T15:00:00Z", True, False, "started 2026-12-31T15:00:00Z"),
        ("started 2026-12-31T15:00:00Z", True, True, "copied TIME"),
        ("not set up", True, False, "started TIME"),
        (None, False, True, "not set up"),
        ("started 2026-12-31T15:00:00Z", False, True, "not set up"),
        # As when offsite.env is lost, once copies had gone through.
        ("copied 2026-12-31T15:00:00Z", False, True, "copied 2026-12-31T15:00:00Z"),
    ],
)
def test_the_copier_s_loop_says_when_a_copy_went_through(
    tmp_path: Path, before: str | None, bucket: bool, copies: bool, after: str
) -> None:
    shell = shutil.which("sh")
    if shell is None:
        pytest.skip("the loop runs in a Linux container, and this computer has no sh to run it")
    for folder in ("status", "data/backups", "bin"):
        (tmp_path / folder).mkdir(parents=True)
    kept = tmp_path / "status" / "last-copy"
    if before is not None:
        kept.write_text(f"{before}\n", encoding="utf-8")
    stand_in(tmp_path / "bin", "rclone", "exit 0" if copies else "exit 1")
    # The loop is stopped where it would wait, by the shell's -e.
    stand_in(tmp_path / "bin", "sleep", "exit 1")
    environ = {
        **os.environ,
        "PATH": f"{tmp_path / 'bin'}{os.pathsep}{os.environ['PATH']}",
        "OFFSITE_BUCKET": "made-up-bucket" if bucket else "",
        "OFFSITE_ACCESS_KEY_ID": "made-up",
        "OFFSITE_SECRET_ACCESS_KEY": "made-up",
    }

    # S603: the loop is the repository's own, and what it runs is a stand-in.
    subprocess.run(  # noqa: S603
        [shell, "-e", "-c", copier_loop()], cwd=tmp_path, env=environ, check=False, timeout=60
    )

    said = kept.read_text(encoding="utf-8").strip()
    if said != before:
        said = re.sub(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", "TIME", said)
    left = [path.name for path in kept.parent.iterdir()]
    assert said == after
    assert left == ["last-copy"]
