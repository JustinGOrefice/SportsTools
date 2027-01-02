"""Making the archives, deleting old ones, and the nightly loop."""

import contextlib
import io
import tarfile
import tempfile
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from sportstools.backtest.report import join
from sportstools.services import After, keep_looking

PREFIX = "sportstools-"
SUFFIX = ".tar.gz"
PATTERN = f"{PREFIX}*{SUFFIX}"
STAMP = "%Y%m%d-%H%M"
DEFAULT_KEEP_DAYS = 7
# The hour, in UTC, after which each night's backup is made: NoNews's backups start then too.
DEFAULT_HOUR = 3
# How often the nightly loop looks at the clock.
CHECK_EVERY = timedelta(minutes=10)


Clock = Callable[[], datetime]
Sleep = Callable[[float], None]
Say = Callable[[str], None]


class BackupError(Exception):
    """A backup that could not be made, with what went wrong."""


@dataclass(frozen=True)
class Pruned:
    """What became of the archives too old to keep: those deleted, and why each of the others
    could not be."""

    deleted: tuple[Path, ...] = ()
    problems: tuple[str, ...] = ()


@dataclass(frozen=True)
class Backup:
    """What one backup did: the archive it wrote, if there was anything to put in one, the
    names of the files in it, and what became of the old archives."""

    archive: Path | None
    files: tuple[str, ...]
    pruned: Pruned


def archive_name(moment: datetime) -> str:
    """The name of the archive made at `moment`, which is in UTC."""
    return f"{PREFIX}{moment.astimezone(UTC):{STAMP}}{SUFFIX}"


def archive_time(name: str) -> datetime | None:
    """When the archive with this name was made, or None for a name of another form."""
    if not (name.startswith(PREFIX) and name.endswith(SUFFIX)):
        return None
    try:
        return datetime.strptime(name.removeprefix(PREFIX).removesuffix(SUFFIX), STAMP).replace(
            tzinfo=UTC
        )
    except ValueError:
        return None


def archives(folder: Path) -> list[tuple[datetime, Path]]:
    """The archives in `folder` with when each was made, oldest first."""
    dated = []
    for path in folder.glob(PATTERN):
        made = archive_time(path.name)
        if made is not None:
            dated.append((made, path))
    return sorted(dated)


def back_up(files: Sequence[Path], folder: Path, keep_days: int, now: datetime) -> Backup:
    """Put those of `files` that exist in one archive in `folder`, then delete the archives
    made more than `keep_days` before `now`, keeping the newest. The backup is made whether or
    not they can be deleted."""
    try:
        contents = [(path.name, path.read_bytes()) for path in files if path.is_file()]
    except OSError as error:
        raise BackupError(f"could not read {error.filename}: {error.strerror}") from error
    archive = None
    if contents:
        archive = folder / archive_name(now)
        if archive.exists():
            raise BackupError(f"{archive} is already there. Try again in a minute.")
        _write(archive, contents, now)
    return Backup(archive, tuple(name for name, _ in contents), prune(folder, keep_days, now))


def _write(archive: Path, contents: Sequence[tuple[str, bytes]], now: datetime) -> None:
    """Write the archive beside its name and rename it, so it is never seen half written.
    Only the owner can read it, as the files in it are the owner's."""
    partial: Path | None = None
    try:
        archive.parent.mkdir(parents=True, exist_ok=True)
        # The leading dot keeps a half-written archive out of PATTERN, and so out of the copier's.
        with tempfile.NamedTemporaryFile(
            dir=archive.parent, prefix=f".{archive.name}.", suffix=".tmp", delete=False
        ) as file:
            partial = Path(file.name)
            with tarfile.open(fileobj=file, mode="w:gz") as tar:
                for name, data in contents:
                    info = tarfile.TarInfo(name)
                    info.size = len(data)
                    info.mtime = int(now.timestamp())
                    info.mode = 0o600
                    tar.addfile(info, io.BytesIO(data))
        partial.replace(archive)
    except OSError as error:
        if partial is not None:
            with contextlib.suppress(OSError):
                partial.unlink(missing_ok=True)
        raise BackupError(f"could not write {archive}: {error.strerror or error}") from error


def prune(folder: Path, keep_days: int, now: datetime) -> Pruned:
    """Delete the archives made more than `keep_days` before `now`, except the newest. One that
    cannot be deleted does not keep the others."""
    cutoff = now - timedelta(days=keep_days)
    deleted = []
    problems = []
    for made, path in archives(folder)[:-1]:
        if made >= cutoff:
            continue
        try:
            path.unlink(missing_ok=True)
        except OSError as error:
            problems.append(f"could not delete {path}: {error.strerror}.")
        else:
            deleted.append(path)
    return Pruned(tuple(deleted), tuple(problems))


def either(items: Sequence[str]) -> str:
    """A list of alternatives as it is written in a sentence: "a", "a or b", "a, b or c"."""
    if len(items) <= 1:
        return "".join(items)
    return f"{', '.join(items[:-1])} or {items[-1]}"


def describe(backup: Backup, files: Sequence[Path], keep_days: int) -> str:
    """What a backup did, in a sentence or two."""
    if backup.archive is None:
        line = f"Nothing to back up: there is no {either([path.name for path in files])} yet."
    else:
        line = f"Backed up {join(list(backup.files))} to {backup.archive}."
    if backup.pruned.deleted:
        line += f" {describe_deleted(backup.pruned, keep_days)}"
    return line


def describe_deleted(pruned: Pruned, keep_days: int) -> str:
    """How many old archives were deleted, as a sentence."""
    count = len(pruned.deleted)
    return f"Deleted {count} {'backup' if count == 1 else 'backups'} older than {keep_days} days."


class Nightly:
    """Backs up once a day, after `hour` o'clock UTC, until it is stopped.

    A day whose hour passed while it wasn't running is backed up as soon as it starts, and
    a day already backed up, by the archives in the folder, is not backed up again. An old
    archive that cannot be deleted is tried again at each look, and is a problem until it is
    gone, but the day's backup is made all the same.
    `clock`, `sleep` and `say` are the time now, a pause of some seconds, and where its
    lines go: the command line passes the real ones, and tests their stand-ins. `after` is
    done after each look at the clock, as keeping when it was (`services.py`).
    """

    def __init__(  # noqa: PLR0913 - every argument after `hour` is a stand-in for tests
        self,
        files: Sequence[Path],
        folder: Path,
        *,
        keep_days: int,
        hour: int,
        clock: Clock,
        sleep: Sleep,
        say: Say,
        after: After | None = None,
    ) -> None:
        self._files = files
        self._folder = folder
        self._keep_days = keep_days
        self._hour = hour
        self._clock = clock
        self._sleep = sleep
        self._say = say
        self._after = after
        # Whether the last try to back up found nothing to, and whether it failed.
        self.nothing = False
        self._failed = False
        # Why each archive too old to keep could not be deleted. None before the first look,
        # which finds those left from before this started.
        self._undeleted: tuple[str, ...] | None = None
        found = archives(folder)
        self._last: date | None = found[-1][0].date() if found else None

    @property
    def well(self) -> bool:
        """Whether the last try to back up went well and left no archive too old to keep."""
        return not self._failed and not self._undeleted

    def run(self) -> None:
        """Back up each night until stopped, which Ctrl+C or stopping the container does.

        The folder is made first, so that the copier finds it before the first backup.
        """
        try:
            self._folder.mkdir(parents=True, exist_ok=True)
        except OSError as error:
            raise BackupError(f"could not make {self._folder}: {error.strerror}") from error
        names = join([path.name for path in self._files])
        self._say(
            f"Backing up {names} to {self._folder} each day after {self._hour:02d}:00 UTC, "
            f"and keeping {self._keep_days} days of backups. Stop with Ctrl+C."
        )
        keep_looking(self, self._sleep, self._after)

    def step(self) -> timedelta:
        """Back up if today's backup is due and not yet made, or else delete what was left too
        old to keep, and say how long to wait."""
        now = self._clock().astimezone(UTC)
        if now.hour >= self._hour and self._last != now.date():
            self._back_up(now)
        elif self._undeleted != ():
            pruned = prune(self._folder, self._keep_days, now)
            if pruned.deleted:
                self._say(describe_deleted(pruned, self._keep_days))
            self._left(pruned.problems)
        return CHECK_EVERY

    def _back_up(self, now: datetime) -> None:
        try:
            backup = back_up(self._files, self._folder, self._keep_days, now)
        except BackupError as error:
            self._failed = True
            self._say(f"error: {error} Trying again in {_minutes()} minutes.")
            return
        self._failed = False
        self.nothing = backup.archive is None
        self._last = now.date()
        self._say(describe(backup, self._files, self._keep_days))
        self._left(backup.pruned.problems)

    def _left(self, problems: tuple[str, ...]) -> None:
        """Keep why old archives could not be deleted, and say what was not said at the last
        look."""
        for problem in problems:
            if problem not in (self._undeleted or ()):
                self._say(f"error: {problem} Trying again every {_minutes()} minutes.")
        self._undeleted = problems


def _minutes() -> int:
    return int(CHECK_EVERY.total_seconds() // 60)
