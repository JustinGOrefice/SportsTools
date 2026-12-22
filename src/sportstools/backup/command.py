"""`sportstools backup`: back up the owner's files now, or once a night until stopped.

It backs up four files: the promotions, the bankroll rules, and the bet log with its
history (`bets/history.py`), the two of which together keep every bet.
"""

import argparse
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

from sportstools.backup.archive import (
    DEFAULT_HOUR,
    DEFAULT_KEEP_DAYS,
    BackupError,
    Clock,
    Nightly,
    Sleep,
    back_up,
    describe,
)
from sportstools.bets.history import history_path
from sportstools.config import Settings

HOURS_IN_DAY = 24
NO_FOLDER = "error: there is no data folder to keep backups in. Pass --to DIR."
HOUR_ALONE = "error: --hour is the hour each day's backup is made, so it goes with --nightly."


def days(text: str) -> int:
    """A number of days of one or more on the command line."""
    try:
        value = int(text)
    except ValueError:
        value = 0
    if value < 1:
        raise argparse.ArgumentTypeError(f"expected a whole number of days, 1 or more: {text!r}")
    return value


def hour_of_day(text: str) -> int:
    """An hour of the day, 0 to 23, on the command line."""
    try:
        value = int(text)
    except ValueError:
        value = -1
    if not 0 <= value < HOURS_IN_DAY:
        raise argparse.ArgumentTypeError(f"expected an hour from 0 to 23: {text!r}")
    return value


def add_backup_command(commands: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    backup = commands.add_parser(
        "backup",
        help="put the bet log and its history, the promotions and the bankroll rules in one "
        "dated archive, and delete the archives older than --keep days",
    )
    backup.add_argument(
        "--to",
        type=Path,
        metavar="DIR",
        help="the folder the archives go in (default: backups in the data folder, "
        "SPORTSTOOLS_DATA_DIR)",
    )
    backup.add_argument(
        "--keep",
        type=days,
        default=DEFAULT_KEEP_DAYS,
        metavar="DAYS",
        help="how many days of archives to keep. The newest is always kept (default: %(default)s)",
    )
    backup.add_argument(
        "--nightly",
        action="store_true",
        help="keep running, and back up once a day, after --hour. Stop it with Ctrl+C",
    )
    backup.add_argument(
        "--hour",
        type=hour_of_day,
        metavar="HOUR",
        help=f"with --nightly, the hour in UTC after which each day's backup is made "
        f"(default: {DEFAULT_HOUR})",
    )


def run_backup(args: argparse.Namespace, settings: Settings) -> int:
    """`sportstools backup`: back up now, or with --nightly, once a day until stopped."""
    return back_up_command(args, settings, clock=lambda: datetime.now(UTC), sleep=time.sleep)


def back_up_command(
    args: argparse.Namespace, settings: Settings, *, clock: Clock, sleep: Sleep
) -> int:
    """`sportstools backup`, with the clock and the pause as tests choose."""
    if args.hour is not None and not args.nightly:
        print(HOUR_ALONE, file=sys.stderr)
        return 2
    folder = args.to or (settings.data_dir / "backups" if settings.data_dir else None)
    if folder is None:
        print(NO_FOLDER, file=sys.stderr)
        return 2
    # The log is read before its history, and a removal writes the history before the log,
    # so a bet removed while the backup reads them is in one or the other.
    files = [
        settings.bets_file,
        history_path(settings.bets_file),
        settings.promos_file,
        settings.bankroll_file,
    ]
    if args.nightly:
        nightly = Nightly(
            files,
            folder,
            keep_days=args.keep,
            hour=DEFAULT_HOUR if args.hour is None else args.hour,
            clock=clock,
            sleep=sleep,
            say=lambda line: print(line, flush=True),
        )
        try:
            nightly.run()
        except BackupError as error:
            print(f"error: {error}", file=sys.stderr)
            return 1
        except KeyboardInterrupt:
            print("Stopped backing up.", flush=True)
        return 0
    try:
        backup = back_up(files, folder, args.keep, clock())
    except BackupError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    print(describe(backup, files, args.keep))
    return 0
