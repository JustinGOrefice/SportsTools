"""Whether the backups and the watches that run beside the web app still work: what each last
did, kept in a small file of its own, and one line on each, for the web app's Settings page
and the notification that says one needs a look (`push/overdue.py`).

On the server each is a service of its own (deploy/compose.yaml), whose failures went only to
its log, so a lineup alerts' watch that had stopped looked the same as one with nothing to
say. Now each keeps three times after every look: when it looked, when it will look again,
and when a look last went without a problem, or when it first looked if none has yet. The
nightly backup keeps too when the newest archive in its folder was made. The files are in the
data folder, `services/close-watch.json` and so on, and not a table in the store: a new
version of the store's layout would make an older image refuse the whole store, logins
included, after a rollback. They hold times and flags alone, and name no league, player or
bet.

A record never fails or slows what keeps it. One that cannot be written is a warning, and
grows old, which is then what the page says. Ctrl+C takes the record out, since the owner
stopped the watch on purpose. A watch that was killed or crashed leaves it, which is the point.

A watch can run and still fail every time, so each says whether its look went `well`
(`Watching`). A problem in a try, such as a lineup check that could not read the leagues,
stands until a try goes well or the week has none left, so the looks that only wait for the
next try do not hide it. One in a read of closing prices stands until a read goes well, but
for a price that a short outage lost, which is no problem once The Odds API answers again.

Lineups are checked and closing prices read only until a kickoff, so a watch that dies at
every such try would look well again after each. Those two keep that a try is on
(`Recorder.trying`). A watch started again that finds one still on `died` in it, and counts
that as a problem in a try.

Time in which a service did not run at all, as on a server that was off or a computer that
slept, is no problem of the service's: how long it has gone without a good look is counted
from its first look after.

The off-server copier is rclone's own image, with no Python in it. Its loop in
deploy/compose.yaml writes a line to a file on a volume of its own, which the setting
SPORTSTOOLS_OFFSITE_FILE names: `copied` and a time once a copy went through, `started` and a
time before the first has, or `not set up`. A copy that failed writes nothing, and once one
has gone through, neither does a copier with no bucket set, whose settings may be lost.

The two watches that send notifications can look well while no device gets any, in two ways.
The push service of every device may refuse what it is sent, as once the key they are signed
with was replaced. Or the last device may have been dropped, as its push service said that
its subscription had ended, which is most likely how the owner's phone got nothing for a week
from 2026-12-24 with nobody noticing, or as the address or a key kept for it could not be
used. The store keeps since when it is so (`push/notify.py`), and meanwhile both watches are
flagged, as the owner chose for each on 2026-12-31, but for the last reason, which is Claude's
choice. Turning the last device off in the app flags neither, which the owner chose too. The
rest is Claude's choice. One device of two that is refused or dropped flags neither. Nor does
having no device when none ever had them on, or no key, when nothing can be sent at all and the
page says so, or a store that cannot be read. A watch with a problem of its own says that one,
which comes first. No notification can tell of either, so the line says that it `reaches_none`, and
`push/overdue.py` sends none.

`service_lines` alone decides what is flagged, and the page and the notification both take it
from there, so they never disagree. The limits are Claude's choices.
"""

import contextlib
import json
import logging
import tempfile
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import NoReturn, Protocol

from sportstools.clock import EASTERN
from sportstools.config import Settings
from sportstools.promos.report import when
from sportstools.store import StoreError, open_store

logger = logging.getLogger(__name__)

# The folder in the data folder that holds a file for each service.
FOLDER = "services"

# The services, by their names in deploy/compose.yaml, which the logs go by.
BACKUP = "backup"
OFFSITE = "backup-offsite"
CLOSES = "close-watch"
ALERTS = "alerts-watch"
DIGEST = "digest-watch"
PLAYERS = "refresh-watch"
# Those that send what they find to the devices with notifications on.
SENDERS = (ALERTS, DIGEST)

# How long past the time it should have looked again a service is flagged.
LATE = timedelta(minutes=30)
# How long one that runs may go without a look that went well before it is flagged.
TROUBLED = timedelta(hours=2)
# How old the newest archive may be for a loop that makes each UTC day's after midnight. One
# that makes it after a later hour gets as many hours more: 28 hours in all after 03:00, as
# on the server, since an archive made by hand just after midnight is that day's, and is
# followed by one up to about 27 hours later.
BACKUP_HOURS = 25
# How old the last copy off the server may be. The copier runs every hour.
COPY_HOURS = 3

HOURS_IN_DAY = 24

# How long the page waits for the store while another process is writing to it, in seconds.
# A write takes far less, and a store that is locked for longer flags nothing.
PATIENCE = 1.0

# The least a watch must have left to wait for the other services to be checked meanwhile, so
# that a push service slow to answer does not make its own next look late.
ROOM = timedelta(minutes=1)

# What the copier's file says, before a time but for the last (deploy/compose.yaml).
COPIED = "copied"
STARTED = "started"
NOT_SET_UP = "not set up"

Clock = Callable[[], datetime]
Sleep = Callable[[float], None]
# What is done after each look, given how long the watch is to wait and whether the look went
# well: how long is left of the wait.
After = Callable[[timedelta, bool], timedelta]


class Watching(Protocol):
    """A watch, or the nightly backup, as `keep_looking` runs it."""

    @property
    def well(self) -> bool:
        """Whether the last look went without a problem, with none left from a try before."""

    def step(self) -> timedelta:
        """Look once, and say how long to wait before looking again."""


def keep_looking(watch: Watching, sleep: Sleep, after: After | None) -> NoReturn:
    """Look again and again until stopped, with `after` done after each look, if given."""
    while True:
        wait = watch.step()
        if after is not None:
            wait = after(wait, watch.well)
        sleep(wait.total_seconds())


@dataclass(frozen=True)
class Record:
    """What a service last did, in UTC."""

    looked: datetime
    # When it will look again.
    due: datetime
    # When a look last went without a problem, or, before one has, when it first looked.
    well: datetime
    # For the backup: when the newest archive in its folder was made, whether there was
    # nothing to back up at its last try, and the hour in UTC after which it makes each day's.
    archive: datetime | None = None
    nothing: bool = False
    hour: int | None = None
    # Whether it was in a try when this was kept. The look the try is part of takes that out,
    # so one that a watch started again finds is of a try the watch died in.
    trying: bool = False

    def text(self) -> str:
        """The record as its file holds it."""
        kept: dict[str, str | int | None] = {
            "looked": _said(self.looked),
            "due": _said(self.due),
            "well": _said(self.well),
        }
        if (self.archive, self.nothing, self.hour) != (None, False, None):
            kept["archive"] = None if self.archive is None else _said(self.archive)
            kept["nothing"] = self.nothing
            kept["hour"] = self.hour
        if self.trying:
            kept["trying"] = True
        return json.dumps(kept) + "\n"


def _said(moment: datetime) -> str:
    return moment.isoformat(timespec="seconds")


class _NoRecordError(Exception):
    """A file that holds no record."""


def _moment(value: object) -> datetime:
    """A time from a record, which names its zone. Raises _NoRecordError for anything else."""
    try:
        found = datetime.fromisoformat(value) if isinstance(value, str) else None
        if found is None or found.tzinfo is None:
            raise _NoRecordError
        # By way of the zone the lines show it in, so a time too far off to show is refused.
        return found.astimezone(EASTERN).astimezone(UTC)
    except (ValueError, OverflowError) as error:
        raise _NoRecordError from error


def _hour(value: object) -> int | None:
    """An hour of the day from a record, if it has one. Raises _NoRecordError for anything
    else."""
    if value is None or (isinstance(value, int) and 0 <= value < HOURS_IN_DAY):
        return value
    raise _NoRecordError


def _read_record(path: Path) -> Record | None:
    """The record in a file, or None when there is no such file. Raises OSError, or
    _NoRecordError for a file that holds none."""
    text = _read(path)
    if text is None:
        return None
    try:
        kept = json.loads(text)
    except ValueError as error:
        raise _NoRecordError from error
    if not isinstance(kept, dict):
        raise _NoRecordError
    archive = kept.get("archive")
    return Record(
        looked=_moment(kept.get("looked")),
        due=_moment(kept.get("due")),
        well=_moment(kept.get("well")),
        archive=None if archive is None else _moment(archive),
        nothing=kept.get("nothing") is True,
        hour=_hour(kept.get("hour")),
        trying=kept.get("trying") is True,
    )


def _read(path: Path) -> str | None:
    """The text of a file, or None when there is no such file. Raises OSError, or
    _NoRecordError for one that is not text."""
    try:
        return path.read_text(encoding="utf-8")
    except FileNotFoundError, NotADirectoryError:
        return None
    except UnicodeDecodeError as error:
        raise _NoRecordError from error


def _write(path: Path, text: str) -> None:
    """Write a file beside its name and rename it, so it is never read half written. Raises
    OSError."""
    path.parent.mkdir(parents=True, exist_ok=True)
    partial: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            "w",
            encoding="utf-8",
            newline="",
            dir=path.parent,
            prefix=f".{path.name}.",
            suffix=".tmp",
            delete=False,
        ) as file:
            partial = Path(file.name)
            file.write(text)
        partial.replace(path)
    except OSError:
        if partial is not None:
            with contextlib.suppress(OSError):
                partial.unlink(missing_ok=True)
        raise


class Recorder:
    """Keeps what one service last did, in a file of its own in the data folder.

    With no data folder it keeps nothing. A record that cannot be written is a warning, said
    once until one can, and never a failure.
    """

    def __init__(self, data_dir: Path | None, service: str, clock: Clock) -> None:
        self._path = None if data_dir is None else data_dir / FOLDER / f"{service}.json"
        self._clock = clock
        # What the service last did, which one started again goes on from, so one that fails
        # at every start is known by it too.
        self._last: Record | None = None
        if self._path is not None:
            with contextlib.suppress(OSError, _NoRecordError):
                self._last = _read_record(self._path)
        # Whether the service last died in a try, as one killed for the memory it took.
        self.died = self._last is not None and self._last.trying
        # Whether the last record could be written, as it cannot while the disk is full.
        self.kept = True
        self._warned = False

    def trying(self) -> None:
        """Keep that a try begins, as a lineup check, until the look it is part of is kept."""
        now = self._clock().astimezone(UTC)
        last = self._last or Record(looked=now, due=now, well=now)
        # Counted here, as the look that follows cannot tell this try from one it died in.
        self._keep(replace(last, well=_unwell_since(last, now), trying=True))

    def looked(
        self,
        wait: timedelta,
        *,
        well: bool,
        archive: datetime | None = None,
        nothing: bool = False,
        hour: int | None = None,
    ) -> None:
        """Keep that the service looked now, and looks again after `wait`. For the backup,
        with when the newest archive was made, whether there was nothing to back up, and the
        hour after which it makes each day's."""
        # In UTC, where a wait over a clock change is as long as it is.
        now = self._clock().astimezone(UTC)
        last = self._last
        since = now if well or last is None else _unwell_since(last, now)
        self._keep(Record(now, now + wait, since, archive, nothing, hour))

    def _keep(self, record: Record) -> None:
        self._last = record
        if self._path is None:
            return
        try:
            _write(self._path, record.text())
        except OSError as error:
            self.kept = False
            self._warn("kept", error)
        else:
            self.kept, self._warned = True, False

    def forget(self) -> None:
        """Take the record out, once the owner has stopped the service."""
        if self._path is None:
            return
        try:
            self._path.unlink(missing_ok=True)
        except OSError as error:
            self._warn("taken out", error)

    def _warn(self, what: str, error: OSError) -> None:
        if not self._warned:
            logger.warning(
                "The record of when this last looked, %s, could not be %s (%s)",
                self._path,
                what,
                type(error).__name__,
            )
        self._warned = True


def _unwell_since(last: Record, now: datetime) -> datetime:
    """From when a look or a try that has a problem now counts its time without a good one:
    the last good one, or now if the service did not run for a while. It is that late for no
    other reason, unless it died in a try."""
    away = not last.trying and now - last.due >= LATE
    return now if away else last.well


def after_look(record: Recorder, clock: Clock, check: Callable[[], None] | None = None) -> After:
    """What a watch does after each look: keep its record, then `check` the other services, if
    given, while it has a minute or more to wait. What that took comes off the wait, so the
    watch's own next look is not late."""

    def after(wait: timedelta, well: bool) -> timedelta:
        record.looked(wait, well=well)
        if check is None or wait < ROOM:
            return wait
        began = clock().astimezone(UTC)
        check()
        return max(wait - (clock().astimezone(UTC) - began), timedelta(0))

    return after


@dataclass(frozen=True)
class ServiceLine:
    """What the Settings page says of one service, and the notification of a flagged one."""

    # The service, as `docker compose logs` takes it, and as the page names it.
    service: str
    name: str
    text: str
    flagged: bool = False
    # Whether it still looks, as far as its record says. One that does can be flagged too, as
    # when every look has a problem.
    running: bool = True
    # Whether it is flagged only because no device gets what it sends, as every push service
    # refuses it or the last device was dropped, of which no notification can tell.
    reaches_none: bool = False


# Each service as the page names it, and as a sentence does, in the page's order: the last
# backup first, then the copy off the server, then the watches.
_SERVICES = {
    BACKUP: ("Backup", "The nightly backup"),
    OFFSITE: ("Off-server copy", "The off-server copier"),
    CLOSES: ("Closing prices", "The closing-price watch"),
    ALERTS: ("Lineup alerts", "The lineup alerts' watch"),
    DIGEST: ("Weekly digest", "The weekly digest's watch"),
    PLAYERS: ("Player list", "The player list's watch"),
}
SERVICES = tuple(_SERVICES)


def service_lines(settings: Settings, now: datetime) -> list[ServiceLine]:
    """A line on each service that has a record, in the page's order. One with none is left
    out, so a computer that never ran a watch has no lines. A record that cannot be read is
    flagged and says so. Times are Eastern."""
    # Counted in UTC, where no clock change puts a length of time an hour out.
    now = now.astimezone(UTC)
    found = [_line(settings, service, now) for service in SERVICES]
    lines = [line for line in found if line is not None]
    # The store is read, once, only when there is a line that it could change.
    why = _unreached(settings, now) if any(_sends(line) for line in lines) else None
    if why is None:
        return lines
    return [_unreached_line(line, why) if _sends(line) else line for line in lines]


def _sends(line: ServiceLine) -> bool:
    """Whether a line is on a watch that sends notifications and has no problem of its own."""
    return line.service in SENDERS and not line.flagged


# How a line that no device gets anything ends what to do about it.
_TEST = (
    "then press Send a test, which says whether it went through. This line changes only once "
    "the page is opened again."
)


def _unreached(settings: Settings, now: datetime) -> str | None:
    """Why no device gets what the watches send, and what to do, as the end of a line on one.
    None while one may, with no key to send with, with no device when none was dropped, or
    when the store cannot be read."""
    store = open_store(settings, patience=PATIENCE) if settings.push_key else None
    if store is None:
        return None
    try:
        reach = store.reach()
    except StoreError:
        # The page's part on the notifications says so.
        return None
    if reach.dropped_at is not None:
        why = (
            "the address or a key kept for it could not be used"
            if reach.unusable
            else "its push service said that they had ended there"
        )
        return (
            "no device gets its notifications: the last one that had them on was dropped at "
            f"{_when(reach.dropped_at, now)}, as {why}. On each device, under Notifications on "
            f"this page, turn them on again, {_TEST}"
        )
    if reach.refused_since is not None:
        # Either watch's log may have what a push service answered, as may Send a test.
        return (
            "its notifications reach no device: the push service of every device that has them "
            f"on has refused them since {_when(reach.refused_since, now)}. On each device, under "
            "Notifications on this page, turn them off and on again, or only on where they are "
            f"off, {_TEST} On the server, `docker compose logs {' '.join(SENDERS)}` shows more."
        )
    return None


def _unreached_line(line: ServiceLine, why: str) -> ServiceLine:
    """The line on a watch that works, while no device gets what it sends."""
    _, subject = _SERVICES[line.service]
    return replace(line, text=f"{subject} runs, but {why}", flagged=True, reaches_none=True)


def _line(settings: Settings, service: str, now: datetime) -> ServiceLine | None:
    try:
        if service == OFFSITE:
            text = None if settings.offsite_file is None else _read(settings.offsite_file)
            return None if text is None else _copy_line(text.strip(), now)
        if settings.data_dir is None:
            return None
        record = _read_record(settings.data_dir / FOLDER / f"{service}.json")
    except (OSError, _NoRecordError) as error:
        reason = (
            f"cannot be read now ({type(error).__name__})"
            if isinstance(error, OSError)
            else "is empty or damaged"
        )
        name, subject = _SERVICES[service]
        text = f"{subject} keeps a file that says what it last did, and that file {reason}."
        said = f"{text} {_see_log(service, 'whether it still works')}"
        return ServiceLine(service, name, said, flagged=True, running=False)
    return None if record is None else _record_line(service, record, now)


def _see_log(service: str, what: str) -> str:
    """What to do about a flagged service."""
    return f"On the server, `docker compose logs {service}` shows {what}."


def _record_line(service: str, record: Record, now: datetime) -> ServiceLine:
    """The line on a watch or the nightly backup."""
    name, subject = _SERVICES[service]
    problem = None
    running = now - record.due < LATE
    if not running:
        problem = (
            f"{subject} seems to have stopped: it last looked at {_when(record.looked, now)}, "
            f"and should have looked again by {_when(record.due, now)}."
        )
    elif now - record.well >= TROUBLED:
        problem = f"{subject} runs, but has had a problem since {_when(record.well, now)}."
    last = f"Last looked at {_when(record.looked, now)}."
    if service == BACKUP:
        hours = BACKUP_HOURS + (record.hour or 0)
        old = record.archive is not None and now - record.archive > timedelta(hours=hours)
        last = _last_backup(record, now, over=hours if old else None, stopped=not running)
        problem = f"{problem} {last}" if problem else last if old else None
    if problem is None:
        return ServiceLine(service, name, last)
    text = f"{problem} {_see_log(service, 'why')}"
    return ServiceLine(service, name, text, flagged=True, running=running)


def _last_backup(record: Record, now: datetime, *, over: int | None, stopped: bool) -> str:
    """When the newest archive was made, and how many hours ago when that is `over` as many as
    it may be; or that there was none at the last look, whose time the line on a loop that has
    stopped says already."""
    if record.archive is None:
        none = "There was nothing to back up" if record.nothing else "No backup had been made"
        looked = "" if stopped else f" when it last looked, at {_when(record.looked, now)}"
        return f"{none} yet{looked}."
    made = f"The last backup was made at {_when(record.archive, now)}"
    if over is None:
        return f"{made}."
    nothing = ", and there was nothing to back up at the last try" if record.nothing else ""
    return f"{made}, over {over} hours ago{nothing}."


def _copy_line(text: str, now: datetime) -> ServiceLine:
    """The line on the copies off the server, from what the copier's file says. Raises
    _NoRecordError for a file that says none of what the copier writes."""
    name, subject = _SERVICES[OFFSITE]
    if text == NOT_SET_UP:
        return ServiceLine(
            OFFSITE, name, "Not set up, so the backups stay on this server only.", running=False
        )
    kind, _, rest = text.partition(" ")
    at = _moment(rest)
    if kind == COPIED:
        said = f"The last copy off the server went through at {_when(at, now)}"
    elif kind == STARTED:
        said = f"{subject} started at {_when(at, now)}, and no copy has gone through yet"
    else:
        raise _NoRecordError
    if now - at <= timedelta(hours=COPY_HOURS):
        return ServiceLine(OFFSITE, name, f"{said}.")
    text = f"{said}, over {COPY_HOURS} hours {'ago' if kind == COPIED else 'on'}."
    return ServiceLine(OFFSITE, name, f"{text} {_see_log(OFFSITE, 'why')}", flagged=True)


def _when(moment: datetime, now: datetime) -> str:
    return when(moment, EASTERN, now)
