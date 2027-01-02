"""The notifications' commands: `sportstools alerts`, whose `--watch` sends the lineup alerts
before each round of kickoffs, `sportstools digest`, whose `--watch` sends each league's week
before the week's first kickoff, and `sportstools push-key`, which makes the key they are
signed with."""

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
from sportstools.projections.models import Dataset, Schedule
from sportstools.projections.nflverse import ATTRIBUTION, load_dataset, load_schedule
from sportstools.projections.outlook import Projector
from sportstools.projections.sources import build_source
from sportstools.push import digest_watch
from sportstools.push.at_once import send_at_once
from sportstools.push.digest import NOTHING, kickoffs, week_digest
from sportstools.push.digest_watch import DigestWatch
from sportstools.push.notify import NOT_SENT, Notification, Notifier, Sent
from sportstools.push.overdue import ServiceCheck
from sportstools.push.watch import DEFAULT_LEAD, AlertWatch, SendTo, Sleep, WeekGames, expires
from sportstools.push.webpush import PUSH_KEY, PushError, PushKey, Subscription
from sportstools.services import ALERTS, DIGEST, After, Recorder, after_look, service_lines
from sportstools.sleeper import SleeperClient
from sportstools.sleeper.cache import FileCache
from sportstools.sleeper.lineup import LeagueLineup, fetch_leagues, fetch_lineups, select_leagues
from sportstools.store import StoreError, open_store
from sportstools.weekly import PastWeek, Week, lineup_alerts, week_now

KEY_SAVED = (
    "Saved a new key for notifications in {file}. Start the service and the alerts and digest "
    "watches again for it to take effect, then turn notifications on under Settings on each "
    "device."
)

KEY_SET = (
    "error: a key for notifications is set already. With a new one, each device has to turn "
    "notifications on again. Pass --replace to make one anyway, or --print to print one."
)

NO_KEY = (
    "No key for notifications is set, so nothing is sent: each check's alerts are only "
    "printed here. `sportstools push-key` makes one."
)
NO_KEY_FOR_DIGEST = (
    "No key for notifications is set, so nothing is sent: each week's digest is only printed "
    "here, as it would be sent. `sportstools push-key` makes one."
)

# What `digest --send` says above the notification, which is shorter than the digest it prints.
AS_SENT = "The notification, as a phone is sent it:"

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


def add_digest_command(
    commands: argparse._SubParsersAction[argparse.ArgumentParser],
    parents: Sequence[argparse.ArgumentParser],
) -> argparse.ArgumentParser:
    """`digest`, with `--send` and `--watch`. The caller adds the choice of projections."""
    digest = commands.add_parser(
        "digest",
        parents=list(parents),
        help="each league's week in a line: the start/sit changes, the chance to win the "
        "matchup, or to survive the week's cut in a league that cuts the lowest score each "
        "week, the chance to win the title, and the lineup alerts",
    )
    # It looks at the week it is now, as `playoffs` does, whose title chances it gives.
    digest.set_defaults(week=None)
    choice = digest.add_mutually_exclusive_group()
    choice.add_argument(
        "--send",
        action="store_true",
        help="also send it now, as a short notification, to each device with notifications "
        "turned on in the web app, but not to one whose push service asked to wait",
    )
    choice.add_argument(
        "--watch",
        action="store_true",
        help="keep running: each week, a while before its first kickoff, send it, as a short "
        "notification, to each device with notifications turned on in the web app, once. Stop "
        "with Ctrl+C",
    )
    digest.add_argument(
        "--lead",
        type=minutes_above_zero,
        default=int(digest_watch.DEFAULT_LEAD.total_seconds() // 60),
        metavar="MINUTES",
        help="with --watch: how long before the week's first kickoff to send it "
        "(default: %(default)s)",
    )
    return digest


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
        f"{ENV_FILE}. The notifications sent by `sportstools alerts --watch` and "
        "`sportstools digest --watch` need it",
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

    `client` and `dataset` stand in for Sleeper and for nflverse's data in tests.
    """

    settings: Settings
    username: str
    # Only the league with this id, or with this in its name.
    league: str | None
    client: SleeperClient | None = None
    dataset: Dataset | None = None
    # The projections the digest uses. None for the settings' choice.
    source: str | None = None

    @contextmanager
    def _sleeper(self, refresh: bool) -> Iterator[SleeperClient]:
        if self.client is not None:
            yield self.client
            return
        with SleeperClient(cache=FileCache(self.settings.cache_dir), refresh=refresh) as opened:
            yield opened

    def _schedule(self, season: int) -> Schedule:
        if self.dataset is not None:
            return self.dataset.schedule
        cache_dir = self.settings.cache_dir
        return load_schedule(season, cache_dir / "nflverse", FileCache(cache_dir))

    def week(self) -> WeekGames | PastWeek | None:
        """The week it is, as Sleeper says, and the season's games. The season that is over
        while there is no week to watch, and None in a week without games."""
        with self._sleeper(refresh=False) as client:
            state = client.state()
        now = week_now(state, self._schedule)
        if isinstance(now, PastWeek):
            return now
        schedule = self._schedule(now.season)
        if not schedule.has_games(now.season, now.week):
            return None
        return WeekGames(now.season, now.week, schedule)

    def check(self, games: WeekGames, now: datetime) -> AlertReport:
        """Every lineup's alerts, read afresh, so a change made since the last check is seen."""
        with self._sleeper(refresh=True) as client:
            user, _season, leagues = fetch_leagues(client, self.username, str(games.season))
            lineups = fetch_lineups(client, user, select_leagues(leagues, self.league))
            week = GameWeek(games.schedule, games.season, games.week, now)
            return lineup_alerts(client, user, week, lineups)

    def digest(self, games: WeekGames, now: datetime, every_chance: bool) -> Notification | None:
        """The week's digest as it is sent, from every lineup read afresh and the projections,
        as `sportstools digest` builds it, but with `every_chance` not without a league's
        chances (`week_digest`). None when there is nothing to send."""
        with self._sleeper(refresh=True) as client:
            user, _season, leagues = fetch_leagues(client, self.username, str(games.season))
            lineups = fetch_lineups(client, user, select_leagues(leagues, self.league))
            dataset = self.dataset
            if dataset is None:
                cache_dir = self.settings.cache_dir
                seasons = [games.season - 1, games.season]
                dataset = load_dataset(seasons, cache_dir / "nflverse", FileCache(cache_dir))
            source = build_source(self.source or self.settings.projection_source, dataset)
            context = Week(
                client,
                user,
                Projector(dataset, source=source).in_week(games.season, games.week),
                client.players(),
                games.season,
                games.week,
                now,
                status_max_age=self.settings.status_max_age,
            )
            built = week_digest(context, lineups, every_chance=every_chance)
            return None if built is None else built.notification()


def sender(found: Notifier | None, clock: Callable[[], datetime]) -> SendTo:
    """Sends a notification, which a push service may hold until the time given, to every
    device or to those given, or says that no key is set to send it with."""

    def send(
        sent_as: Notification, until: datetime, *, to: Sequence[Subscription] | None = None
    ) -> Sent:
        if found is None:
            return Sent(NOT_SENT)
        return found.send(sent_as, expires(until, clock()), to=to)

    return send


def show_digest(
    args: argparse.Namespace,
    context: Week,
    lineups: Sequence[LeagueLineup],
    settings: Settings,
    *,
    clock: Callable[[], datetime],
) -> int:
    """`digest`: print the week's whole digest, and with `--send` send the short one once, now,
    to each device but those whose push services asked to wait, by a time still to come, and
    keep each wait a push service asks for now, as the watches do (`push/at_once.py`). What is
    sent is printed under the whole digest, as it goes to the phones. `clock` is the time now,
    in the zone what it says is in.

    It is of use until the week's last kickoff, to a phone that is off till then. A digest
    sent here is not kept as sent, so the watch still sends its own.
    """
    built = week_digest(context, lineups)
    if built is None:
        print(NOTHING)
        return 0
    print(f"{built.title}\n{built.body}\n\n{ATTRIBUTION}")
    if not args.send:
        return 0
    try:
        found = notifier(settings)
    except PushError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    if found is None:
        print(f"\n{NOT_SENT}")
        return 1
    # A week without kickoff times leaves it no longer than the push service takes.
    schedule = context.projector.dataset.schedule
    last = max(kickoffs(schedule, context.season, context.week), default=context.now)
    notification = built.notification()
    print(f"\n{AS_SENT}\n{notification.title}\n{notification.body}")
    try:
        sent = send_at_once(found, notification, expires(last, context.now), clock=clock)
    except StoreError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    print(f"\n{sent.text}")
    return 0 if sent.reached else 1


def say(line: str) -> None:
    """A watch's line, printed at once, so a service's log shows it as it happens."""
    print(line, flush=True)


def _watching(args: argparse.Namespace, settings: Settings) -> tuple[str, Notifier | None] | None:
    """The username a watch reads and what it sends with, or None with why not printed."""
    username = args.username or settings.sleeper_username
    if not username:
        print(NO_USERNAME, file=sys.stderr)
        return None
    if args.week is not None or args.season is not None:
        print(FOLLOWS_THE_WEEK, file=sys.stderr)
        return None
    try:
        return username, notifier(settings)
    except PushError as error:
        print(f"error: {error}", file=sys.stderr)
        return None


def _beside(
    service: str, settings: Settings, found: Notifier | None, clock: Callable[[], datetime]
) -> tuple[Recorder, After]:
    """What keeps a watch's record, and what is done after each of its looks: keeping it, then
    checking the services beside it, which sends a notification when one needs a look."""
    record = Recorder(settings.data_dir, service, clock)
    check = ServiceCheck(
        service,
        lambda now: service_lines(settings, now),
        found,
        kept=lambda: record.kept,
        clock=clock,
        say=say,
    )
    return record, after_look(record, clock, check)


def _keep_watching(watch: AlertWatch | DigestWatch, record: Recorder) -> int:
    try:
        watch.run()
    except KeyboardInterrupt:
        record.forget()
        say("Stopped watching.")
    return 0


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
    ready = _watching(args, settings)
    if ready is None:
        return 2
    username, found = ready
    leagues = Leagues(settings, username, args.league, client, dataset)
    if found is None:
        say(NO_KEY)
    record, after = _beside(ALERTS, settings, found, clock)
    watch = AlertWatch(
        leagues.week,
        leagues.check,
        sender(found, clock),
        # With no key nothing is sent, so nothing is kept, and the store is left unread: one
        # that cannot be read then holds no check's alerts back from being printed.
        None if found is None else open_store(settings),
        lead=timedelta(minutes=args.lead),
        clock=clock,
        sleep=sleep,
        say=say,
        after=after,
        record=record,
    )
    return _keep_watching(watch, record)


def watch_digest(  # noqa: PLR0913 - the arguments after `settings` are stand-ins for tests
    args: argparse.Namespace,
    settings: Settings,
    *,
    client: SleeperClient | None,
    dataset: Dataset | None,
    clock: Callable[[], datetime],
    sleep: Sleep,
) -> int:
    """`digest --watch`: send each week's digest before its first kickoff until stopped."""
    ready = _watching(args, settings)
    if ready is None:
        return 2
    username, found = ready
    leagues = Leagues(settings, username, args.league, client, dataset, args.source)
    if found is None:
        say(NO_KEY_FOR_DIGEST)
    record, after = _beside(DIGEST, settings, found, clock)
    watch = DigestWatch(
        leagues.week,
        leagues.digest,
        sender(found, clock),
        # With no key nothing is sent, so nothing is kept, and the store is left alone, as
        # the alerts watch leaves it: so what a device is owed is still there for a watch
        # started with the key, and a store that cannot be read holds no digest back from
        # being printed.
        None if found is None else open_store(settings),
        lead=timedelta(minutes=args.lead),
        clock=clock,
        sleep=sleep,
        say=say,
        after=after,
    )
    return _keep_watching(watch, record)
