"""The lineup alerts' commands: `sportstools alerts`, whose `--watch` sends them before each
round of kickoffs, and `sportstools push-key`, which makes the key they are signed with."""

import argparse
import os
import sys
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta

from sportstools.api.command import ENV_FILE, SHADOWED, write_env
from sportstools.config import Settings
from sportstools.lineup.alerts import AlertReport, GameWeek
from sportstools.projections.models import Dataset
from sportstools.projections.nflverse import load_schedule
from sportstools.push.notify import Notification, Notifier, Sent
from sportstools.push.watch import DEFAULT_LEAD, AlertWatch, Send, Sleep, WeekGames, expires
from sportstools.push.webpush import PUSH_KEY, PushError, PushKey
from sportstools.sleeper import SleeperClient
from sportstools.sleeper.cache import FileCache
from sportstools.sleeper.lineup import fetch_leagues, fetch_lineups, select_leagues
from sportstools.store import open_store
from sportstools.weekly import lineup_alerts

KEY_SAVED = (
    "Saved a new key for notifications in {file}. Start the service and the alerts watch "
    "again for it to take effect, then turn notifications on under Settings on each device."
)

KEY_SET = (
    "error: a key for notifications is set already. With a new one, each device has to turn "
    "notifications on again. Pass --replace to make one anyway, or --print to print one."
)

NO_KEY = (
    "No key for notifications is set, so nothing is sent: each check's alerts are only "
    "printed here. `sportstools push-key` makes one."
)
NOT_SENT = "Not sent: no key for notifications is set."

NO_USERNAME = "error: no Sleeper username. Pass --username or set SLEEPER_USERNAME in .env."
FOLLOWS_THE_WEEK = (
    "error: --watch follows the week it is, as Sleeper says it, so it takes no --week or --season."
)


def minutes_above_zero(text: str) -> int:
    """A number of minutes of 1 or more on the command line."""
    try:
        number = int(text)
    except ValueError:
        number = 0
    if number < 1:
        raise argparse.ArgumentTypeError(f"{text!r} is not a whole number of 1 or more")
    return number


def add_alerts_commands(
    commands: argparse._SubParsersAction[argparse.ArgumentParser],
    parents: Sequence[argparse.ArgumentParser],
) -> None:
    """`alerts`, with `--watch`, and `push-key`, which the watch's notifications need."""
    alerts = commands.add_parser(
        "alerts",
        parents=list(parents),
        help="flag starters on a bye, ruled out or questionable, and empty slots, before kickoff",
    )
    alerts.add_argument(
        "--week", type=int, help="week to check, this one or a later one (default: this one)"
    )
    alerts.add_argument(
        "--watch",
        action="store_true",
        help="keep running: before each round of kickoffs, check the lineups and send what "
        "needs fixing to each device with notifications turned on in the web app. Stop with "
        "Ctrl+C",
    )
    alerts.add_argument(
        "--lead",
        type=minutes_above_zero,
        default=int(DEFAULT_LEAD.total_seconds() // 60),
        metavar="MINUTES",
        help="with --watch: how long before each round of kickoffs to check (default: %(default)s)",
    )
    key = commands.add_parser(
        "push-key",
        help="make the key the web app's notifications are signed with, and keep it in "
        f"{ENV_FILE}. The lineup alerts sent by `sportstools alerts --watch` need it",
    )
    choice = key.add_mutually_exclusive_group()
    choice.add_argument(
        "--replace",
        action="store_true",
        help="replace the key that is set. Each device then has to turn notifications on again",
    )
    choice.add_argument(
        "--print",
        action="store_true",
        help="print the setting's line, for another env file such as a server's, instead of "
        f"writing {ENV_FILE}",
    )


def run_push_key(args: argparse.Namespace, settings: Settings) -> int:
    """Make a key, and keep it in the env file or print it."""
    key = PushKey.generate().setting()
    if args.print:
        print(f"{PUSH_KEY}={key}")
        return 0
    if settings.push_key and not args.replace:
        print(KEY_SET, file=sys.stderr)
        return 2
    write_env(ENV_FILE, PUSH_KEY, key)
    print(KEY_SAVED.format(file=ENV_FILE))
    if PUSH_KEY in os.environ:
        print(SHADOWED.format(name=PUSH_KEY, file=ENV_FILE), file=sys.stderr)
    return 0


def notifier(settings: Settings) -> Notifier | None:
    """What sends to the devices, or None when no key is set. Raises PushError for a key
    that cannot be used."""
    if not settings.push_key:
        return None
    key = PushKey.from_setting(settings.push_key)
    return Notifier(key, settings.push_contact, open_store(settings))


@dataclass(frozen=True)
class Leagues:
    """What the watch reads from Sleeper and nflverse: the week, and every lineup.

    `client` and `dataset` stand in for Sleeper and for nflverse's schedule in tests.
    """

    settings: Settings
    username: str
    # Only the league with this id, or with this in its name.
    league: str | None
    client: SleeperClient | None = None
    dataset: Dataset | None = None

    @contextmanager
    def _sleeper(self, refresh: bool) -> Iterator[SleeperClient]:
        if self.client is not None:
            yield self.client
            return
        opened = SleeperClient(cache=FileCache(self.settings.cache_dir), refresh=refresh)
        try:
            yield opened
        finally:
            opened.close()

    def week(self) -> WeekGames | None:
        """The week it is, as Sleeper says, and the season's games. None in a week without
        games, such as between seasons."""
        with self._sleeper(refresh=False) as client:
            state = client.state()
        season = int(state.current_league_season)
        if self.dataset is not None:
            schedule = self.dataset.schedule
        else:
            cache_dir = self.settings.cache_dir
            schedule = load_schedule(season, cache_dir / "nflverse", FileCache(cache_dir))
        if not schedule.has_games(season, state.week):
            return None
        return WeekGames(season, state.week, schedule)

    def check(self, games: WeekGames, now: datetime) -> AlertReport:
        """Every lineup's alerts, read afresh, so a change made since the last check is seen."""
        with self._sleeper(refresh=True) as client:
            user, _season, leagues = fetch_leagues(client, self.username, str(games.season))
            lineups = fetch_lineups(client, user, select_leagues(leagues, self.league))
            week = GameWeek(games.schedule, games.season, games.week, now)
            return lineup_alerts(client, user, week, lineups)


def sender(found: Notifier | None, clock: Callable[[], datetime]) -> Send:
    """Sends a notification until its kickoff, or says that no key is set to send it with."""

    def send(sent_as: Notification, kickoff: datetime) -> Sent:
        if found is None:
            return Sent(NOT_SENT)
        return found.send(sent_as, expires(kickoff, clock()))

    return send


def watch_alerts(  # noqa: PLR0913 - the arguments after `settings` are stand-ins for tests
    args: argparse.Namespace,
    settings: Settings,
    *,
    client: SleeperClient | None,
    dataset: Dataset | None,
    clock: Callable[[], datetime],
    sleep: Sleep,
) -> int:
    """`alerts --watch`: check the lineups before each round of kickoffs until stopped."""
    username = args.username or settings.sleeper_username
    if not username:
        print(NO_USERNAME, file=sys.stderr)
        return 2
    if args.week is not None or args.season is not None:
        print(FOLLOWS_THE_WEEK, file=sys.stderr)
        return 2
    try:
        found = notifier(settings)
    except PushError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    leagues = Leagues(settings, username, args.league, client, dataset)

    def say(line: str) -> None:
        print(line, flush=True)

    if found is None:
        say(NO_KEY)
    lead = timedelta(minutes=args.lead)
    watch = AlertWatch(
        leagues.week,
        leagues.check,
        sender(found, clock),
        lead=lead,
        clock=clock,
        sleep=sleep,
        say=say,
    )
    try:
        watch.run()
    except KeyboardInterrupt:
        say("Stopped watching.")
    return 0
