"""`sportstools refresh`: fetch Sleeper's player list once a day has passed since the last
fetch, and with `--watch`, each day at a set time (`sleeper/refresh.py`)."""

import argparse
import re
import sys
from datetime import time, tzinfo

from sportstools.config import Settings
from sportstools.promos.report import when
from sportstools.services import PLAYERS, Recorder, after_look
from sportstools.sleeper.cache import FileCache
from sportstools.sleeper.client import SleeperClient, SleeperError
from sportstools.sleeper.refresh import DAY, DEFAULT_AT, Clock, PlayersWatch, Sleep

AT_ALONE = "error: --at is the time of each day's fetch, so it goes with --watch."

TIME_OF_DAY = re.compile(r"([0-9]{1,2}):([0-9]{2})")
HOURS_IN_DAY = 24
MINUTES_IN_HOUR = 60


def time_argument(text: str) -> time:
    """A time of day as HH:MM, on the 24-hour clock, on the command line."""
    found = TIME_OF_DAY.fullmatch(text)
    hour, minute = (int(found[1]), int(found[2])) if found else (-1, -1)
    if not (0 <= hour < HOURS_IN_DAY and 0 <= minute < MINUTES_IN_HOUR):
        raise argparse.ArgumentTypeError(
            f"expected a time of day as HH:MM, on the 24-hour clock, such as 11:40: {text!r}"
        )
    return time(hour, minute)


def add_refresh_command(commands: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    refresh = commands.add_parser(
        "refresh",
        help="fetch Sleeper's player list, with its injury statuses, once a day has passed "
        "since the last fetch, as Sleeper asks",
    )
    refresh.add_argument(
        "--watch",
        action="store_true",
        help="keep running, and fetch it each day at --at, never within 24 hours of the last "
        "fetch, while Sleeper says there are NFL games. Stop with Ctrl+C",
    )
    refresh.add_argument(
        "--at",
        type=time_argument,
        metavar="HH:MM",
        help="with --watch: the time of each day's fetch, Eastern time "
        f"(default: {DEFAULT_AT:%H:%M}, before the lineup alerts' check for the 1 PM games)",
    )


def run_refresh(
    args: argparse.Namespace,
    settings: Settings,
    *,
    client: SleeperClient | None,
    clock: Clock,
    sleep: Sleep,
) -> int:
    """`sportstools refresh`. `client` stands in for Sleeper in tests."""
    if args.at is not None and not args.watch:
        print(AT_ALONE, file=sys.stderr)
        return 2
    owns_client = client is None
    if client is None:
        client = SleeperClient(cache=FileCache(settings.cache_dir))
    try:
        if args.watch:
            record = Recorder(settings.data_dir, PLAYERS, clock)
            return _keep_watching(client, args.at or DEFAULT_AT, clock, sleep, record)
        return _refresh_now(client, clock().tzinfo)
    finally:
        if owns_client:
            client.close()


def _say(line: str) -> None:
    """A watch's line, printed at once, so a service's log shows it as it happens."""
    print(line, flush=True)


def _keep_watching(
    client: SleeperClient, at: time, clock: Clock, sleep: Sleep, record: Recorder
) -> int:
    after = after_look(record, clock)
    watch = PlayersWatch(client, at=at, clock=clock, sleep=sleep, say=_say, after=after)
    try:
        watch.run()
    except KeyboardInterrupt:
        record.forget()
        _say("Stopped watching.")
    return 0


def _refresh_now(client: SleeperClient, zone: tzinfo | None) -> int:
    try:
        refreshed = client.refresh_players()
    except SleeperError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    if refreshed.fetched:
        print(f"Fetched Sleeper's player list at {when(refreshed.at, zone)}.")
        return 0
    print(
        f"Sleeper's player list was fetched at {when(refreshed.at, zone)}, under a day ago. "
        "Sleeper asks for it at most once a day, so it can be fetched again from "
        f"{when(refreshed.at + DAY, zone)}."
    )
    return 0
