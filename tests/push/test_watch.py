"""The alerts watch, with a clock the tests move on in place of sleeping, stand-ins for
Sleeper, nflverse and the devices, and, where a test needs one, a store in the test's own
folder. Every league, team and player here is made up."""

from collections.abc import Callable, Sequence
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest

from sportstools.api.notifications import TEST, TEST_LIFE
from sportstools.config import Settings
from sportstools.lineup.alerts import AlertReport, GameWeek, Problem, TeamAlerts, find_alerts
from sportstools.projections.models import Game, Schedule
from sportstools.projections.nflverse import NflverseError
from sportstools.promos.models import PENNSYLVANIA
from sportstools.push.at_once import send_at_once
from sportstools.push.notify import NO_DEVICES, Notification, Notifier, Sent
from sportstools.push.watch import (
    WAITS,
    AlertWatch,
    Owed,
    WeekGames,
    Write,
    alert_tag,
    device_tag,
    expires,
    flush,
    in_tag,
    known_waits,
    owed_tag,
    read_kept,
    read_waits,
    ready_after,
    round_tag,
    wait_end,
    wait_prefix,
    wait_tag,
    week_tag,
    weeks_waits,
)
from sportstools.push.webpush import PushKey, Subscription, device_name
from sportstools.services import ALERTS, Recorder, ServiceLine, service_lines
from sportstools.sleeper import SleeperError
from sportstools.sleeper.lineup import LeagueLineup, TeamLineup
from sportstools.store import FILE_NAME, Store, StoreError
from sportstools.weekly import PastWeek
from tests.fakes import LEAGUE_ID
from tests.lineup.builders import player, team_lineup
from tests.lineup.test_alerts import league
from tests.push.test_lineup import (
    EARLY_LATE,
    FIRST,
    LEAD,
    MONDAY,
    SCHEDULE,
    SUNDAY,
    SUNDAY_NIGHT,
    THURSDAY,
    eastern,
)
from tests.push.test_webpush import RFC_RECEIVER, RFC_SECRET

WATCHING = (
    "Watching the lineups. Each round of kickoffs is checked 60 minutes before it, and what "
    "needs fixing is sent to each device with notifications turned on. Stop with Ctrl+C."
)
SENT = Sent("Sent to 1 device.", reached=1)
# What a check before Thursday's game says first, with alerts of both kinds to send.
ON_THEIR_OWN = (
    "Checked at Thu Dec 17, 7:15 PM EST, before the kickoff at Thu Dec 17, 8:15 PM EST: the "
    "alerts with no game make a notification of their own, of use until the week's last "
    "kickoff at Mon Dec 21, 8:15 PM EST.\n"
)
# FIRST's starter ruled out, as a notification before Thursday's game says it.
RULED_OUT = "Hurt Passer is listed Out. His game kicks off Sun 1:00 PM EST."
# FIRST's alerts with a game, before Thursday's.
WITH_A_GAME = (
    "2 lineup alerts before Thu 8:15 PM EST\n"
    f"Main League, QB: {RULED_OUT}\n"
    "Main League, WR: Maybe Wideout is listed Questionable. His game kicks off Sun 8:20 PM "
    "EST.\n"
)


# What a push service that cannot take a notification now makes of it.
FAILED = Sent("Not sent: its push service answered HTTP 503.", again=True)
# FIRST, once its WR slot is empty too.
EMPTIER = team_lineup(
    [
        ("QB", player("Hurt Passer", "QB", 20.0, team="KC", injury_status="Out")),
        ("RB", None),
        ("WR", None),
    ]
)
# What a store that cannot be used says.
UNUSABLE = "the store at /data could not be used (OperationalError)."

# Made-up devices, at the push services' own hosts, with RFC 8291's example keys, so what is
# sent to them can go through the real notifier where a test says. The watch keeps each by a
# digest of its endpoint, never the endpoint.
PHONE = Subscription("https://fcm.googleapis.com/fcm/send/made-up-phone", RFC_RECEIVER, RFC_SECRET)
LAPTOP = Subscription(
    "https://wns2-by3p.notify.windows.com/w/?token=made-up-laptop", RFC_RECEIVER, RFC_SECRET
)
TABLET = Subscription(
    "https://updates.push.services.mozilla.com/wpush/v2/made-up-tablet", RFC_RECEIVER, RFC_SECRET
)


def counted(count: int) -> str:
    return f"{count} device{'' if count == 1 else 's'}"


# Why a push service that cannot take a notification now did not, as the notifier says it.
BUSY = "its push service answered HTTP 503"


def outcome(
    reached: Sequence[Subscription],
    failed: Sequence[Subscription] = (),
    gone: Sequence[Subscription] = (),
) -> Sent:
    """What sending to some devices comes to, as the notifier says it: the push services of
    those `reached` took it, those of the `failed` could not, and the `gone` had turned
    notifications off."""
    total = len(reached) + len(failed) + len(gone)
    reasons = "; ".join([BUSY] * len(failed))
    if not failed:
        lines = [f"Sent to {counted(len(reached))}." if reached else "Not sent to any device."]
    elif not reached:
        lines = [f"Not sent: {reasons}."]
    else:
        sent = f"Sent to {len(reached)} of {counted(total)}."
        lines = [f"{sent} Not sent to {len(failed)}: {reasons}."]
    if gone:
        lines.append(
            f"{counted(len(gone))} had turned notifications off, so "
            f"{'it is' if len(gone) == 1 else 'they are'} no longer sent to."
        )
    return Sent(
        " ".join(lines),
        again=not reached and bool(failed),
        reached=len(reached),
        endpoints=tuple(device.endpoint for device in reached),
        failed=tuple(device.endpoint for device in failed),
        gone=tuple(device.endpoint for device in gone),
    )


def delivered(devices: Sequence[Subscription]) -> Sent:
    """What sending to these devices comes to when each push service takes it, as the
    notifier says it. With none, as when a test keeps no device, the one device of SENT."""
    return outcome(devices) if devices else SENT


def to(*devices: Subscription) -> tuple[str, ...]:
    """Who a notification went to, as the harness keeps it: the devices' endpoints."""
    return tuple(device.endpoint for device in devices)


class Harness:
    """The watch's stand-ins: a clock that sleeping moves on, a week, the lineups and the
    devices. Sleeping past `until` stops the watch, as Ctrl+C would."""

    def __init__(self, start: datetime, until: datetime) -> None:
        self.now = start
        self.until = until
        self.lines: list[str] = []
        # When each line was said.
        self.said_at: list[datetime] = []
        self.sleeps: list[float] = []
        self.sent: list[tuple[Notification, datetime]] = []
        # The endpoints each notification was sent to, or None when the watch left that to
        # the notifier, as with no store.
        self.sent_to: list[tuple[str, ...] | None] = []
        # The week it is at a time: week 15 unless a test says otherwise.
        self.week_at: Callable[[datetime], WeekGames | PastWeek | None] = lambda _: WeekGames(
            2026, 15, SCHEDULE
        )
        self.lineups: list[tuple[str, TeamLineup]] = [("Main League", FIRST)]
        # The lineups at a time: `lineups` unless a test says otherwise.
        self.lineups_at: Callable[[datetime], list[tuple[str, TeamLineup]]] = lambda _: self.lineups
        # What the next reads and sends fail with, or answer, in turn.
        self.week_failures: list[Exception] = []
        self.check_failures: list[Exception] = []
        self.answers: list[Sent | Exception] = []
        # What the watch keeps it sent in: none, to keep it in memory alone, unless a test
        # says otherwise.
        self.store: Store | None = None
        # Devices that turn notifications on at a time, in order: each is kept in the store
        # at the watch's first look at the week from then.
        self.turned_on: list[tuple[datetime, Subscription]] = []
        # Once no answer is left, each device's push service takes what is sent to it, unless
        # it is down until a later time, by endpoint, or the device turned notifications off,
        # which takes it out of the store.
        self.down: dict[str, datetime] = {}
        self.gone: set[str] = set()
        # What else happens at a time, in order, at the watch's first look at the week from
        # then: as a device turning notifications off in the app, or a store failing.
        self.events: list[tuple[datetime, Callable[[], object]]] = []
        # What happens at a time while the watch sleeps, in order, with the clock at that
        # time: as the web app's Send a test between the watch's tries.
        self.asleep: list[tuple[datetime, Callable[[], object]]] = []
        # Where a test says, what is sent goes through the real notifier and web push to
        # these stand-ins for the push services, in place of `answers`, `down` and `gone`.
        self.services: PushServices | None = None
        # Whether the first look went well, and each time that changed; and where a test says,
        # what keeps the watch's record.
        self.turns: list[tuple[datetime, bool]] = []
        self.record: Recorder | None = None

    def clock(self) -> datetime:
        return self.now

    def seconds(self) -> float:
        """The time now, in seconds since 1970, as the notifier takes it."""
        return self.now.timestamp()

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        moment = self.now + timedelta(seconds=seconds)
        while self.asleep and self.asleep[0][0] <= min(moment, self.until):
            at, happen = self.asleep.pop(0)
            self.now = max(self.now, at)
            happen()
        if moment > self.until:
            raise KeyboardInterrupt
        self.now = moment

    def read_week(self) -> WeekGames | PastWeek | None:
        while self.turned_on and self.turned_on[0][0] <= self.now:
            at, device = self.turned_on.pop(0)
            assert self.store is not None, "a device is kept in the store"
            self.store.save_device(device, at)
        while self.events and self.events[0][0] <= self.now:
            self.events.pop(0)[1]()
        if self.week_failures:
            raise self.week_failures.pop(0)
        return self.week_at(self.now)

    def check(self, games: WeekGames, now: datetime) -> AlertReport:
        if self.check_failures:
            raise self.check_failures.pop(0)
        week = GameWeek(games.schedule, games.season, games.week, now)
        teams = [
            TeamAlerts(
                LeagueLineup(league().model_copy(update={"name": name}), lineup),
                find_alerts(lineup, week),
            )
            for name, lineup in self.lineups_at(now)
        ]
        return AlertReport(week, teams, None)

    def send(
        self,
        notification: Notification,
        kickoff: datetime,
        *,
        to: Sequence[Subscription] | None = None,
    ) -> Sent:
        self.sent.append((notification, kickoff))
        self.sent_to.append(None if to is None else tuple(device.endpoint for device in to))
        if self.services is not None:
            notifier = Notifier(
                PushKey.generate(), None, self.store, http=self.services.client, clock=self.seconds
            )
            return notifier.send(notification, expires(kickoff, self.now), to=to)
        if self.answers:
            answer = self.answers.pop(0)
        elif to is not None:
            answer = self.deliver(to)
        else:
            answer = self.deliver([] if self.store is None else self.store.devices())
        if isinstance(answer, Exception):
            raise answer
        return answer

    def deliver(self, devices: Sequence[Subscription]) -> Sent:
        """What sending to these devices comes to now, each as `down` and `gone` say. With
        none, as when a test keeps no device, the one device of SENT."""
        if not devices:
            return SENT
        gone = [device for device in devices if device.endpoint in self.gone]
        failed = [
            device
            for device in devices
            if device not in gone and self.now < self.down.get(device.endpoint, self.now)
        ]
        for device in gone:
            assert self.store is not None, "a device that is gone is taken out of the store"
            self.store.drop_device(device.endpoint, self.now)
        reached = [device for device in devices if device not in gone and device not in failed]
        return outcome(reached, failed, gone)

    def went(self) -> list[tuple[str, datetime, tuple[str, ...] | None]]:
        """Each notification sent, by its title, when it is of no more use, and who it went
        to, or None when the watch left that to the notifier."""
        return [
            (note.title, until, devices)
            for (note, until), devices in zip(self.sent, self.sent_to, strict=True)
        ]

    def tagged(self) -> list[tuple[str, tuple[str, ...] | None]]:
        """Each notification sent, by its tag, and who it went to."""
        return [
            (note.tag, devices) for (note, _), devices in zip(self.sent, self.sent_to, strict=True)
        ]

    def say(self, line: str) -> None:
        self.lines.append(line)
        self.said_at.append(self.now)

    def looked(self, wait: timedelta, well: bool) -> timedelta:
        """Keep whether a look went well, where that is not as the look before's was."""
        if not self.turns or self.turns[-1][1] != well:
            self.turns.append((self.now, well))
        if self.record is not None:
            self.record.looked(wait, well=well)
        return wait

    def run(self, lead: timedelta = LEAD) -> list[str]:
        watch = AlertWatch(
            self.read_week,
            self.check,
            self.send,
            self.store,
            lead=lead,
            clock=self.clock,
            sleep=self.sleep,
            say=self.say,
            after=self.looked,
            record=self.record,
        )
        with pytest.raises(KeyboardInterrupt):
            watch.run()
        return self.lines


class PushServices:
    """Stand-ins for the devices' push services, which the real notifier and web push send
    to: each answers a device with the next of the answers it has for it, and with 201 once
    none is left, and keeps when each request came, by endpoint. Each request takes `slow`
    to be answered, which moves the harness's clock on. What `during` holds for a device
    happens before its next request is answered, as the digest watch keeping a wait."""

    def __init__(self, harness: Harness) -> None:
        self.harness = harness
        self.answers: dict[str, list[httpx.Response]] = {}
        self.requests: list[tuple[str, datetime]] = []
        self.slow = timedelta(0)
        self.during: dict[str, Callable[[], object]] = {}

    def handler(self, request: httpx.Request) -> httpx.Response:
        endpoint = str(request.url)
        self.requests.append((endpoint, self.harness.now))
        self.harness.now += self.slow
        if (meanwhile := self.during.pop(endpoint, None)) is not None:
            meanwhile()
        answers = self.answers.get(endpoint, [])
        return answers.pop(0) if answers else httpx.Response(201)

    def client(self) -> httpx.Client:
        return httpx.Client(transport=httpx.MockTransport(self.handler))

    def times(self, device: Subscription) -> list[datetime]:
        """When each request to a device came."""
        return [moment for endpoint, moment in self.requests if endpoint == device.endpoint]


def pushed(start: datetime, until: datetime, store: Store) -> tuple[Harness, PushServices]:
    """A harness from `start` to `until`, keeping what it sent in `store`, whose
    notifications go through the real notifier to stand-ins for the push services."""
    harness = Harness(start, until)
    harness.store = store
    services = PushServices(harness)
    harness.services = services
    return harness, services


def busy(retry_after: str | None = None) -> httpx.Response:
    """A push service's answer while it takes no more notifications for a device, with how
    long to wait, if it says."""
    return httpx.Response(429, headers={} if retry_after is None else {"Retry-After": retry_after})


# What the line says of a push service that takes no more for now.
SLOW_DOWN = "its push service answered HTTP 429, which is taking no more notifications for now"


def sent_a_test(
    harness: Harness, services: PushServices, device: Subscription, said: list[str]
) -> Callable[[], None]:
    """The web app's Send a test to a device, as it sends one, keeping to the waits the
    watches keep, through the real notifier to the stand-ins for the push services, at the
    harness's time when it is made. What it says is added to `said`."""

    def send() -> None:
        assert harness.store is not None, "the test reads the waits from the store"
        notifier = Notifier(
            PushKey.generate(), None, harness.store, http=services.client, clock=harness.seconds
        )
        sent = send_at_once(notifier, TEST, TEST_LIFE, to=[device], clock=harness.clock)
        said.append(sent.text)

    return send


def test_each_round_is_checked_an_hour_before_and_only_what_is_due_is_sent() -> None:
    harness = Harness(eastern(17, 12), MONDAY + timedelta(hours=1))

    assert harness.run() == [
        WATCHING,
        "Next check at Thu Dec 17, 7:15 PM EST, before the kickoff at Thu Dec 17, 8:15 PM EST.",
        (
            f"{ON_THEIR_OWN}"
            "1 lineup alert for week 15\n"
            "Main League, RB: Nobody starts here.\n"
            "Sent to 1 device.\n"
            f"{WITH_A_GAME}"
            "Sent to 1 device."
        ),
        "Next check at Sun Dec 20, 12:00 PM EST, before the kickoff at Sun Dec 20, 1:00 PM EST.",
        (
            "Checked at Sun Dec 20, 12:00 PM EST, before the kickoff at Sun Dec 20, 1:00 PM EST: "
            "1 lineup alert before Sun 1:00 PM EST\n"
            "Main League, QB: Hurt Passer is listed Out.\n"
            "Sent to 1 device."
        ),
        "Next check at Sun Dec 20, 3:05 PM EST, before the kickoff at Sun Dec 20, 4:05 PM EST.",
        (
            "Checked at Sun Dec 20, 3:05 PM EST, before the kickoff at Sun Dec 20, 4:05 PM EST: "
            "nothing to send."
        ),
        "Next check at Sun Dec 20, 7:20 PM EST, before the kickoff at Sun Dec 20, 8:20 PM EST.",
        (
            "Checked at Sun Dec 20, 7:20 PM EST, before the kickoff at Sun Dec 20, 8:20 PM EST: "
            "1 lineup alert before Sun 8:20 PM EST\n"
            "Main League, WR: Maybe Wideout is listed Questionable.\n"
            "Sent to 1 device."
        ),
        "Next check at Mon Dec 21, 7:15 PM EST, before the kickoff at Mon Dec 21, 8:15 PM EST.",
        (
            "Checked at Mon Dec 21, 7:15 PM EST, before the kickoff at Mon Dec 21, 8:15 PM EST: "
            "nothing to send."
        ),
        # Checked an hour before it kicks off, so the week's last round is not yet under way.
        "No round of week 15 is left to check. The week is read again every 30 minutes.",
        "Every game of week 15 has kicked off. The week is read again every 30 minutes.",
    ]
    # The empty slot is of use until the week's last kickoff, and the alerts with a game only
    # until their round's first.
    assert [(note.title, until) for note, until in harness.sent] == [
        ("1 lineup alert for week 15", MONDAY),
        ("2 lineup alerts before Thu 8:15 PM EST", THURSDAY),
        ("1 lineup alert before Sun 1:00 PM EST", SUNDAY),
        ("1 lineup alert before Sun 8:20 PM EST", SUNDAY_NIGHT),
    ]
    # It is still sent once a week.
    assert [note.body.count("Nobody starts here.") for note, _ in harness.sent] == [1, 0, 0, 0]
    # It wakes at least every half hour while it waits, and no more often.
    assert max(harness.sleeps) == 30 * 60
    assert harness.sleeps.count(0) == 5


def test_a_watch_started_after_a_check_was_due_checks_at_once() -> None:
    harness = Harness(SUNDAY - timedelta(minutes=10), SUNDAY)

    lines = harness.run()

    assert lines[1].startswith(
        "Checked at Sun Dec 20, 12:50 PM EST, before the kickoff at Sun Dec 20, 1:00 PM EST: "
        "the alerts with no game make a notification of their own"
    )
    assert harness.sleeps[0] == 0


def test_a_lineup_with_nothing_to_fix_sends_nothing() -> None:
    harness = Harness(THURSDAY - LEAD, THURSDAY)
    harness.lineups = []

    harness.run()

    assert harness.sent == []
    assert harness.lines[1] == (
        "Checked at Thu Dec 17, 7:15 PM EST, before the kickoff at Thu Dec 17, 8:15 PM EST: "
        "nothing to send."
    )


def test_lineups_that_cannot_be_read_are_tried_again_while_there_is_time() -> None:
    harness = Harness(THURSDAY - LEAD, THURSDAY)
    harness.check_failures = [SleeperError("Sleeper answered 503"), NflverseError("no schedule")]

    lines = harness.run()

    assert lines[1:4] == [
        (
            "Checked at Thu Dec 17, 7:15 PM EST, before the kickoff at Thu Dec 17, 8:15 PM EST: "
            "the lineups cannot be read now (Sleeper answered 503). Tried again in 5 minutes."
        ),
        "Next check at Thu Dec 17, 7:20 PM EST, before the kickoff at Thu Dec 17, 8:15 PM EST.",
        (
            "Checked at Thu Dec 17, 7:20 PM EST, before the kickoff at Thu Dec 17, 8:15 PM EST: "
            "the lineups cannot be read now (no schedule). Tried again in 5 minutes."
        ),
    ]
    assert lines[5].startswith("Checked at Thu Dec 17, 7:25 PM EST")
    # The round's two notifications, the alerts with no game on their own.
    assert len(harness.sent) == 2


def test_a_round_is_tried_every_5_minutes_until_its_kickoff() -> None:
    # Sleeper cannot be read at any of the round's 12 tries, from 7:15 to 8:10.
    harness = Harness(THURSDAY - LEAD, THURSDAY)
    harness.check_failures = [SleeperError("down")] * 12

    lines = harness.run()

    checked = [line for line in lines if line.startswith("Checked")]
    ends = [line.rsplit(". ", 1)[-1] for line in checked]
    assert ends == [*["Tried again in 5 minutes."] * 11, "Not tried again before this kickoff."]
    assert checked[-1] == (
        "Checked at Thu Dec 17, 8:10 PM EST, before the kickoff at Thu Dec 17, 8:15 PM EST: "
        "the lineups cannot be read now (down). Not tried again before this kickoff."
    )
    assert harness.sent == []
    # Started too near the kickoff for a second try, its first is its last.
    late = Harness(THURSDAY - timedelta(minutes=4), THURSDAY)
    late.check_failures = [SleeperError("down")]
    first = late.run()[1]
    assert first.endswith("Not tried again before this kickoff.")


def test_any_try_that_reads_the_lineups_before_the_kickoff_sends_the_rounds_alerts() -> None:
    # Sleeper cannot be read at 7:15, 7:20 or 7:25, so the fourth try sends what the first
    # would have, as the owner chose on 2026-12-22.
    harness = Harness(THURSDAY - LEAD, THURSDAY)
    harness.check_failures = [SleeperError("down")] * 3

    lines = harness.run()

    checked = [line for line in lines if line.startswith("Checked")]
    assert len(checked) == 4
    assert checked[3] == (
        "Checked at Thu Dec 17, 7:30 PM EST, before the kickoff at Thu Dec 17, 8:15 PM EST: the "
        "alerts with no game make a notification of their own, of use until the week's last "
        "kickoff at Mon Dec 21, 8:15 PM EST.\n"
        "1 lineup alert for week 15\n"
        "Main League, RB: Nobody starts here.\n"
        "Sent to 1 device.\n"
        f"{WITH_A_GAME}"
        "Sent to 1 device."
    )
    assert [(note.title, until) for note, until in harness.sent] == [
        ("1 lineup alert for week 15", MONDAY),
        ("2 lineup alerts before Thu 8:15 PM EST", THURSDAY),
    ]


def test_a_notification_no_device_got_is_sent_again_and_counted_as_new() -> None:
    harness = Harness(THURSDAY - LEAD, SUNDAY - LEAD)
    # The empty slot reaches no device at any of the round's 12 tries.
    harness.answers = [
        Sent("Not sent: its push service answered HTTP 503.", again=True),
        StoreError("the store at /data could not be used (OperationalError)."),
        *[Sent("Not sent: its push service answered HTTP 503.", again=True)] * 10,
    ]

    lines = harness.run()

    checked = [line for line in lines if line.startswith("Checked")]
    assert checked[0] == (
        f"{ON_THEIR_OWN}"
        "1 lineup alert for week 15\n"
        "Main League, RB: Nobody starts here.\n"
        "Not sent: its push service answered HTTP 503.\n"
        f"{WITH_A_GAME}"
        "Not sent, since the notification before it was not.\n"
        "Tried again in 5 minutes."
    )
    assert [line.splitlines()[3] for line in checked[1:3]] == [
        (
            "Not sent: the devices cannot be read (the store at /data could not be used "
            "(OperationalError))."
        ),
        "Not sent: its push service answered HTTP 503.",
    ]
    assert checked[2].endswith(
        "Not sent, since the notification before it was not.\nTried again in 5 minutes."
    )
    # The try at 8:10 is the round's last, so the alerts with a game go anyway.
    assert checked[11].endswith(
        "Not sent: its push service answered HTTP 503.\n"
        f"{WITH_A_GAME}"
        "Sent to 1 device.\n"
        "Not tried again before this kickoff. The alerts with no game are tried again before "
        "the next round."
    )
    # The tries before it sent only the first of the two. The empty slot reached no device on
    # Thursday, so Sunday's check sends it again, with the round's own starter.
    assert [note.title for note, _ in harness.sent] == [
        *["1 lineup alert for week 15"] * 12,
        "2 lineup alerts before Thu 8:15 PM EST",
        "1 lineup alert for week 15",
        "1 lineup alert before Sun 1:00 PM EST",
    ]
    assert checked[12].endswith("Sent to 1 device.")


def test_on_a_rounds_last_try_the_alerts_with_a_game_go_after_a_failed_first() -> None:
    # Started 3 minutes before the kickoff, too near it for a second try.
    harness = Harness(SUNDAY - timedelta(minutes=3), SUNDAY)
    out = player("Sunday Back", "RB", 20.0, team="KC", injury_status="Out")
    harness.lineups = [("Main League", team_lineup([("RB", out), ("WR", None)]))]
    harness.answers = [
        Sent("Not sent: its push service answered HTTP 503.", again=True),
        StoreError("the store at /data could not be used (OperationalError)."),
    ]

    lines = harness.run()

    assert lines[1] == (
        "Checked at Sun Dec 20, 12:57 PM EST, before the kickoff at Sun Dec 20, 1:00 PM EST: the "
        "alerts with no game make a notification of their own, of use until the week's last "
        "kickoff at Mon Dec 21, 8:15 PM EST.\n"
        "1 lineup alert for week 15\n"
        "Main League, WR: Nobody starts here.\n"
        "Not sent: its push service answered HTTP 503.\n"
        "1 lineup alert before Sun 1:00 PM EST\n"
        "Main League, RB: Sunday Back is listed Out.\n"
        "Not sent: the devices cannot be read (the store at /data could not be used "
        "(OperationalError)).\n"
        "Not tried again before this kickoff. The alerts with no game are tried again before "
        "the next round."
    )
    # Both were tried, each with its own expiry.
    assert [(note.title, until) for note, until in harness.sent] == [
        ("1 lineup alert for week 15", MONDAY),
        ("1 lineup alert before Sun 1:00 PM EST", SUNDAY),
    ]


def test_a_last_try_whose_alerts_with_no_game_went_says_nothing_of_them() -> None:
    # Too near the kickoff for a second try. The empty slot reaches the phone, and only the
    # round's own notification does not.
    harness = Harness(SUNDAY - timedelta(minutes=3), SUNDAY)
    out = player("Sunday Back", "RB", 20.0, team="KC", injury_status="Out")
    harness.lineups = [("Main League", team_lineup([("RB", out), ("WR", None)]))]
    harness.answers = [SENT, FAILED]

    lines = harness.run()

    assert lines[1].endswith(
        "1 lineup alert for week 15\n"
        "Main League, WR: Nobody starts here.\n"
        "Sent to 1 device.\n"
        "1 lineup alert before Sun 1:00 PM EST\n"
        "Main League, RB: Sunday Back is listed Out.\n"
        "Not sent: its push service answered HTTP 503.\n"
        "Not tried again before this kickoff."
    )
    # Nor when the round has no alerts with no game at all.
    alone = Harness(SUNDAY - timedelta(minutes=3), SUNDAY)
    alone.lineups = [("Main League", team_lineup([("RB", out)]))]
    alone.answers = [FAILED]
    assert alone.run()[1].endswith(
        "Not sent: its push service answered HTTP 503. Not tried again before this kickoff."
    )


def test_when_only_the_second_notification_fails_only_it_is_sent_again() -> None:
    harness = Harness(THURSDAY - LEAD, THURSDAY)
    harness.answers = [SENT, Sent("Not sent: its push service answered HTTP 503.", again=True)]

    lines = harness.run()

    assert lines[1] == (
        f"{ON_THEIR_OWN}"
        "1 lineup alert for week 15\n"
        "Main League, RB: Nobody starts here.\n"
        "Sent to 1 device.\n"
        f"{WITH_A_GAME}"
        "Not sent: its push service answered HTTP 503.\n"
        "Tried again in 5 minutes."
    )
    # The empty slot reached the phone, so the next try sends the rest alone.
    assert lines[3] == (
        "Checked at Thu Dec 17, 7:20 PM EST, before the kickoff at Thu Dec 17, 8:15 PM EST: "
        f"{WITH_A_GAME}"
        "Sent to 1 device."
    )
    assert [(note.title, until) for note, until in harness.sent] == [
        ("1 lineup alert for week 15", MONDAY),
        ("2 lineup alerts before Thu 8:15 PM EST", THURSDAY),
        ("2 lineup alerts before Thu 8:15 PM EST", THURSDAY),
    ]


def test_a_later_try_sends_new_alerts_with_no_game_beside_those_already_sent() -> None:
    harness = Harness(THURSDAY - LEAD, THURSDAY)
    # The empty RB slot reaches the phone and the alerts with a game do not. By the next try
    # the WR slot is empty too.
    harness.answers = [SENT, FAILED]
    harness.lineups_at = lambda now: [("Main League", FIRST if now == THURSDAY - LEAD else EMPTIER)]

    lines = harness.run()

    assert lines[3] == (
        f"{ON_THEIR_OWN}"
        "1 lineup alert for week 15\n"
        "Main League, WR: Nobody starts here.\n"
        "Sent to 1 device.\n"
        "1 lineup alert before Thu 8:15 PM EST\n"
        f"Main League, QB: {RULED_OUT}\n"
        "Sent to 1 device."
    ).replace("Thu Dec 17, 7:15 PM", "Thu Dec 17, 7:20 PM")
    # The second try's alert with no game has a tag of its own, with the time of its check,
    # so on the phone it does not take the place of the first's, whose empty RB slot is not
    # sent again.
    tag = f"lineup-2026-15-{int(THURSDAY.timestamp())}"
    first, second = THURSDAY - LEAD, THURSDAY - LEAD + timedelta(minutes=5)
    assert [(note.tag, note.body.splitlines()[0]) for note, _ in harness.sent] == [
        (f"{tag}-week-{int(first.timestamp())}", "Main League, RB: Nobody starts here."),
        (tag, f"Main League, QB: {RULED_OUT}"),
        (f"{tag}-week-{int(second.timestamp())}", "Main League, WR: Nobody starts here."),
        (tag, f"Main League, QB: {RULED_OUT}"),
    ]


def test_an_alert_with_no_game_alone_lasts_until_the_weeks_last_kickoff() -> None:
    harness = Harness(THURSDAY - LEAD, MONDAY + timedelta(hours=1))
    harness.lineups = [("Main League", team_lineup([("RB", None)]))]

    lines = harness.run()

    assert lines[1] == (
        "Checked at Thu Dec 17, 7:15 PM EST, before the kickoff at Thu Dec 17, 8:15 PM EST: "
        "1 lineup alert for week 15\n"
        "Main League, RB: Nobody starts here.\n"
        "Sent to 1 device."
    )
    # Sent once, before Thursday's game, and held until Monday night's.
    assert [(note.title, until) for note, until in harness.sent] == [
        ("1 lineup alert for week 15", MONDAY)
    ]
    assert (
        lines.count(
            "Checked at Sun Dec 20, 12:00 PM EST, before the kickoff at Sun Dec 20, 1:00 PM EST: "
            "nothing to send."
        )
        == 1
    )


# A week whose last round is two Monday games 45 minutes apart.
MONDAY_EARLY = MONDAY - timedelta(minutes=45)
DOUBLEHEADER = WeekGames(
    2026, 15, Schedule([*SCHEDULE.games, Game(2026, 15, "CHI", "MIN", kickoff=MONDAY_EARLY)])
)


def test_the_weeks_last_kickoff_is_the_last_of_its_last_round() -> None:
    harness = Harness(THURSDAY - LEAD, THURSDAY)
    harness.week_at = lambda _: DOUBLEHEADER
    harness.lineups = [("Main League", team_lineup([("RB", None)]))]

    harness.run()

    # The empty slot is of use until the later Monday game, not the round's first.
    assert [(note.title, until) for note, until in harness.sent] == [
        ("1 lineup alert for week 15", MONDAY)
    ]


def test_a_week_has_kicked_off_only_once_its_last_game_has() -> None:
    # The last round is checked at 7:27, then the week is read at 7:57, between the two
    # Monday games, and at 8:27, after the second.
    harness = Harness(MONDAY_EARLY - timedelta(minutes=3), MONDAY + timedelta(minutes=15))
    harness.week_at = lambda _: DOUBLEHEADER

    lines = harness.run()

    said = zip(harness.said_at, lines, strict=True)
    assert [(at, line) for at, line in said if line.startswith(("No round", "Every"))] == [
        (
            MONDAY_EARLY - timedelta(minutes=3),
            "No round of week 15 is left to check. The week is read again every 30 minutes.",
        ),
        (
            MONDAY + timedelta(minutes=12),
            "Every game of week 15 has kicked off. The week is read again every 30 minutes.",
        ),
    ]


def test_a_watch_started_after_the_last_rounds_first_kickoff_checks_nothing() -> None:
    # Started at 7:35, between the two Monday games, so no round is left to check, though
    # none was checked by this watch.
    harness = Harness(MONDAY_EARLY + timedelta(minutes=5), MONDAY + timedelta(minutes=30))
    harness.week_at = lambda _: DOUBLEHEADER

    lines = harness.run()

    assert lines[1:] == [
        "No round of week 15 is left to check. The week is read again every 30 minutes.",
        "Every game of week 15 has kicked off. The week is read again every 30 minutes.",
    ]
    assert harness.sent == []


def test_with_no_round_after_it_a_last_try_says_nothing_of_a_next_one() -> None:
    # Too near the round's kickoff for a second try.
    harness = Harness(MONDAY_EARLY - timedelta(minutes=3), MONDAY_EARLY)
    harness.week_at = lambda _: DOUBLEHEADER
    night = player("Night Wideout", "WR", 9.0, team="ARI", injury_status="Out")
    harness.lineups = [("Main League", team_lineup([("RB", None), ("WR", night)]))]
    harness.answers = [Sent("Not sent: its push service answered HTTP 503.", again=True)]

    lines = harness.run()

    assert lines[1] == (
        "Checked at Mon Dec 21, 7:27 PM EST, before the kickoff at Mon Dec 21, 7:30 PM EST: the "
        "alerts with no game make a notification of their own, of use until the week's last "
        "kickoff at Mon Dec 21, 8:15 PM EST.\n"
        "1 lineup alert for week 15\n"
        "Main League, RB: Nobody starts here.\n"
        "Not sent: its push service answered HTTP 503.\n"
        "1 lineup alert before Mon 7:30 PM EST\n"
        "Main League, WR: Night Wideout is listed Out.\n"
        "Sent to 1 device.\n"
        "Not tried again before this kickoff."
    )


def test_an_alert_with_a_game_alone_lasts_until_its_rounds_first_kickoff() -> None:
    harness = Harness(THURSDAY - LEAD, SUNDAY)
    out = player("Hurt Passer", "QB", 20.0, team="KC", injury_status="Out")
    harness.lineups = [("Main League", team_lineup([("QB", out)]))]

    harness.run()

    assert [(note.title, until) for note, until in harness.sent] == [
        ("1 lineup alert before Thu 8:15 PM EST", THURSDAY),
        ("1 lineup alert before Sun 1:00 PM EST", SUNDAY),
    ]


def test_a_week_that_cannot_be_read_is_read_again_shortly() -> None:
    harness = Harness(THURSDAY - LEAD - timedelta(minutes=3), THURSDAY - LEAD)
    harness.week_failures = [SleeperError("Sleeper answered 502")]

    lines = harness.run()

    assert lines[1] == (
        "The week's games cannot be read now (Sleeper answered 502), so they are read again "
        "in 5 minutes."
    )
    assert harness.sleeps[0] == 5 * 60


def test_without_games_it_waits_and_says_so_once() -> None:
    harness = Harness(eastern(17, 12), eastern(17, 14))
    harness.week_at = lambda _: None

    assert harness.run() == [
        WATCHING,
        "There are no NFL games this week. The week is read again every 30 minutes.",
    ]
    assert harness.sleeps == [30 * 60] * 5


def test_once_the_season_is_over_it_waits_and_says_so_once() -> None:
    harness = Harness(eastern(17, 12), eastern(17, 14))
    harness.week_at = lambda _: PastWeek(2026, None, "the 2026 regular season is over.")

    assert harness.run() == [
        WATCHING,
        "The 2026 regular season is over. The week is read again every 30 minutes.",
    ]
    assert harness.sleeps == [30 * 60] * 5
    assert harness.sent == []


def test_a_week_whose_games_have_no_kickoff_time_yet_says_so() -> None:
    harness = Harness(eastern(16, 12), eastern(16, 13))
    untimed = Schedule([Game(2026, 15, "NYJ", "NE", kickoff=None)])
    harness.week_at = lambda _: WeekGames(2026, 15, untimed)

    # Not that every game has kicked off, as the digest watch says too.
    assert harness.run()[1:] == [
        "No game of week 15 has a kickoff time yet. The week is read again every 30 minutes."
    ]


def test_a_new_week_starts_afresh() -> None:
    harness = Harness(MONDAY - LEAD, eastern(24, 13))
    next_week = WeekGames(
        2026, 16, Schedule([*SCHEDULE.games, Game(2026, 16, "NYG", "SEA", kickoff=eastern(24, 13))])
    )

    this_week = WeekGames(2026, 15, SCHEDULE)
    # Sleeper starts week 16 on the Tuesday.
    harness.week_at = lambda now: this_week if now < eastern(22, 12) else next_week

    lines = harness.run()

    # Monday night's game is the week's last kickoff, so the empty slot lasts as long as the
    # round's own alerts, and goes with them.
    assert lines[1].endswith(
        "1 lineup alert before Mon 8:15 PM EST\n"
        "Main League, RB: Nobody starts here.\n"
        "Sent to 1 device."
    )
    assert (
        "Next check at Thu Dec 24, 12:00 PM EST, before the kickoff at Thu Dec 24, 1:00 PM EST."
        in lines
    )
    # Week 16's first round sends every alert as new, the empty slot sent in week 15 too,
    # and holds it until week 16's last kickoff, on Christmas Day.
    assert [(note.title, until) for note, until in harness.sent] == [
        ("1 lineup alert before Mon 8:15 PM EST", MONDAY),
        ("1 lineup alert for week 16", eastern(25, 13)),
        ("2 lineup alerts before Thu 1:00 PM EST", eastern(24, 13)),
    ]


class FlakyStore(Store):
    """A store whose reads or writes of what was sent, or reads of the devices, fail, as a
    full disk or a broken file would make them."""

    def __init__(
        self, path: Path, *, reads: int = 0, writes: int = 0, device_reads: int = 0
    ) -> None:
        super().__init__(path)
        # How many reads, and writes, of what was sent, and reads of the devices, fail in
        # turn before the rest work.
        self.reads = reads
        self.writes = writes
        self.device_reads = device_reads

    def sent_tags(self, prefix: str) -> list[str]:
        if self.reads:
            self.reads -= 1
            raise StoreError(UNUSABLE)
        return super().sent_tags(prefix)

    def sent_times(self, prefix: str) -> dict[str, datetime]:
        if self.reads:
            self.reads -= 1
            raise StoreError(UNUSABLE)
        return super().sent_times(prefix)

    def save_sent(self, tag: str, now: datetime, *, replacing: str | None = None) -> None:
        if self.writes:
            self.writes -= 1
            raise StoreError(UNUSABLE)
        super().save_sent(tag, now, replacing=replacing)

    def devices(self) -> list[Subscription]:
        if self.device_reads:
            self.device_reads -= 1
            raise StoreError(UNUSABLE)
        return super().devices()


@pytest.fixture
def store(tmp_path: Path) -> Store:
    return Store(tmp_path / FILE_NAME)


def watched(start: datetime, until: datetime, store: Store | None) -> Harness:
    """A watch run from `start` until it is stopped at `until`, keeping what it sent in
    `store`, as on a server a deploy stops it."""
    harness = Harness(start, until)
    harness.store = store
    harness.run()
    return harness


THURSDAY_TAG = f"lineup-2026-15-{int(THURSDAY.timestamp())}"
# FIRST's alerts, as the watch keeps them.
QB = (LEAGUE_ID, "QB", "Hurt Passer", Problem.OUT)
EMPTY_RB = (LEAGUE_ID, "RB", None, Problem.EMPTY)
WR = (LEAGUE_ID, "WR", "Maybe Wideout", Problem.QUESTIONABLE)


def test_what_reached_a_device_is_kept_by_its_round_and_its_alerts(store: Store) -> None:
    watched(THURSDAY - LEAD, THURSDAY, store)

    kept = store.sent_tags("lineup-2026-15-")
    times = {store.sent_at(tag) for tag in kept}

    # Every alert sent, those with a game in a later round too, which that round sends only
    # if it is their own; the alerts each notification held, by its tag; and the round.
    week = f"{THURSDAY_TAG}-week-{int((THURSDAY - LEAD).timestamp())}"
    assert kept == [
        f'lineup-2026-15-alert-["{LEAGUE_ID}","QB","Hurt Passer","out"]',
        f'lineup-2026-15-alert-["{LEAGUE_ID}","RB",null,"empty"]',
        f'lineup-2026-15-alert-["{LEAGUE_ID}","WR","Maybe Wideout","questionable"]',
        f'lineup-2026-15-in-["{THURSDAY_TAG}",["{LEAGUE_ID}","QB","Hurt Passer","out"]]',
        f'lineup-2026-15-in-["{THURSDAY_TAG}",["{LEAGUE_ID}","WR","Maybe Wideout","questionable"]]',
        f'lineup-2026-15-in-["{week}",["{LEAGUE_ID}","RB",null,"empty"]]',
        "lineup-2026-15-round-1797556500",
    ]
    assert times == {THURSDAY - LEAD}


def test_a_watch_started_again_sends_no_alert_twice_that_week(store: Store) -> None:
    # Stopped after Thursday's check, and started again on Friday.
    watched(THURSDAY - LEAD, THURSDAY, store)

    again = watched(eastern(18, 12), MONDAY + timedelta(hours=1), store)

    # Each later round sends its own starter alone, as a watch that kept running would: the
    # empty slot, and the starter whose game is Sunday night, were sent on Thursday.
    assert [(note.title, until) for note, until in again.sent] == [
        ("1 lineup alert before Sun 1:00 PM EST", SUNDAY),
        ("1 lineup alert before Sun 8:20 PM EST", SUNDAY_NIGHT),
    ]
    shown = "\n".join(note.body for note, _ in again.sent)
    assert "Nobody starts here." not in shown


def test_a_round_sent_then_a_restart_before_its_kickoff_is_not_sent_again(store: Store) -> None:
    watched(SUNDAY - LEAD, SUNDAY - LEAD + timedelta(minutes=10), store)

    again = watched(SUNDAY - timedelta(minutes=30), SUNDAY, store)

    assert again.lines[1:] == [
        "Next check at Sun Dec 20, 3:05 PM EST, before the kickoff at Sun Dec 20, 4:05 PM EST."
    ]
    assert again.sent == []


def test_a_watch_started_again_between_tries_sends_only_what_no_device_got(store: Store) -> None:
    # The empty RB slot reaches the phone and the alerts with a game do not. The watch is
    # stopped before the next try, and by the time it is started again the WR slot is empty
    # too.
    first = Harness(THURSDAY - LEAD, THURSDAY - LEAD + timedelta(minutes=2))
    first.store = store
    first.answers = [SENT, FAILED]
    first.run()
    restarted = THURSDAY - LEAD + timedelta(minutes=3)
    again = Harness(restarted, THURSDAY)
    again.store = store
    again.lineups = [("Main League", EMPTIER)]

    lines = again.run()

    # Checked at once, with its tries afresh. The empty RB slot is not sent again, and the
    # new alert with no game has a tag of its own, with the time of its check, so on the
    # phone it does not take the place of the first watch's.
    assert lines[1].startswith("Checked at Thu Dec 17, 7:18 PM EST")
    assert lines[1].endswith("Sent to 1 device.")
    sent = [(note.tag, note.body.splitlines()[0]) for note, _ in first.sent + again.sent]
    assert sent == [
        (
            f"{THURSDAY_TAG}-week-{int((THURSDAY - LEAD).timestamp())}",
            "Main League, RB: Nobody starts here.",
        ),
        (THURSDAY_TAG, f"Main League, QB: {RULED_OUT}"),
        (
            f"{THURSDAY_TAG}-week-{int(restarted.timestamp())}",
            "Main League, WR: Nobody starts here.",
        ),
        (THURSDAY_TAG, f"Main League, QB: {RULED_OUT}"),
    ]
    done = store.sent_at(round_tag(2026, 15, THURSDAY))
    assert done == restarted


def test_a_watch_started_again_with_a_longer_lead_checks_a_round_that_grew(
    store: Store,
) -> None:
    # Checked 30 minutes before each, the two Monday games are rounds of their own, and the
    # first is checked at 7:00 and kept.
    first = Harness(MONDAY_EARLY - timedelta(minutes=30), MONDAY_EARLY - timedelta(minutes=10))
    first.week_at = lambda _: DOUBLEHEADER
    first.store = store
    healthy = player("Night Wideout", "WR", 9.0, team="ARI")
    first.lineups = [("Main League", team_lineup([("RB", None), ("WR", healthy)]))]
    first.run(lead=timedelta(minutes=30))
    # Started again at 7:05 with an hour's lead, the later game, whose starter has since
    # been ruled out, joins the first's round.
    again = Harness(MONDAY_EARLY - timedelta(minutes=25), MONDAY_EARLY)
    again.week_at = lambda _: DOUBLEHEADER
    again.store = store
    out = player("Night Wideout", "WR", 9.0, team="ARI", injury_status="Out")
    again.lineups = [("Main League", team_lineup([("RB", None), ("WR", out)]))]

    again.run()

    # So the round is checked again, for the later game: the empty slot is not sent twice.
    assert [note.title for note, _ in first.sent + again.sent] == [
        "1 lineup alert for week 15",
        "1 lineup alert before Mon 7:30 PM EST",
    ]
    assert again.sent[0][0].body.startswith("Main League, WR: Night Wideout is listed Out.")
    kept = store.sent_tags(week_tag(2026, 15))
    assert round_tag(2026, 15, MONDAY_EARLY) in kept
    assert round_tag(2026, 15, MONDAY) in kept


def test_a_restart_in_a_new_week_sends_that_weeks_alerts(store: Store) -> None:
    watched(THURSDAY - LEAD, THURSDAY, store)
    harness = Harness(eastern(24, 11), eastern(24, 13))
    harness.store = store
    harness.week_at = lambda _: WeekGames(
        2026, 16, Schedule([*SCHEDULE.games, Game(2026, 16, "NYG", "SEA", kickoff=eastern(24, 13))])
    )

    harness.run()

    # What was sent in week 15 holds nothing back in week 16: the empty slot goes again.
    assert [(note.title, until) for note, until in harness.sent] == [
        ("1 lineup alert for week 16", eastern(25, 13)),
        ("2 lineup alerts before Thu 1:00 PM EST", eastern(24, 13)),
    ]


def test_what_reached_no_device_is_not_kept(store: Store) -> None:
    harness = Harness(THURSDAY - LEAD, THURSDAY)
    harness.store = store
    harness.answers = [Sent("Not sent: no key for notifications is set.")] * 2

    harness.run()

    # So a watch started again sends it again, as the digest watch does.
    assert not store.path.exists()
    assert len(harness.sent) == 2


def test_a_round_given_up_on_is_kept_when_its_last_try_reached_a_device(store: Store) -> None:
    # Started at 12:45, the round has three tries left, and the empty slot reaches no device
    # at any of them. At the last, the round's own notification goes anyway, and reaches one.
    first = Harness(SUNDAY - timedelta(minutes=15), SUNDAY - timedelta(minutes=4))
    first.store = store
    first.answers = [FAILED, FAILED, FAILED, SENT]
    first.run()

    again = watched(SUNDAY - timedelta(minutes=3), SUNDAY, store)

    # So the watch started again does not check the round again and send it twice.
    checked = [line for line in first.lines if line.startswith("Checked")]
    assert checked[-1].endswith(
        "Sent to 1 device.\nNot tried again before this kickoff. The alerts with no game are "
        "tried again before the next round."
    )
    done = store.sent_at(round_tag(2026, 15, SUNDAY))
    assert done == SUNDAY - timedelta(minutes=5)
    assert again.sent == []


UNKEPT = (
    "What was sent cannot be kept (the store at /data could not be used "
    "(OperationalError)), so the watch started again may send it again."
)


def test_what_cannot_be_kept_as_sent_is_said_and_the_watch_goes_on(tmp_path: Path) -> None:
    harness = Harness(THURSDAY - LEAD, SUNDAY)
    harness.store = FlakyStore(tmp_path / FILE_NAME, writes=99)
    harness.answers = [SENT, FAILED]

    lines = harness.run()

    checked = [line for line in lines if line.startswith("Checked")]
    assert checked[0].endswith(
        f"Not sent: its push service answered HTTP 503.\nTried again in 5 minutes. {UNKEPT}"
    )
    assert checked[1].endswith(f"Sent to 1 device. {UNKEPT}")
    # This run still knows what it sent, so the empty slot is not sent again on Sunday.
    assert [note.title for note, _ in harness.sent] == [
        "1 lineup alert for week 15",
        "2 lineup alerts before Thu 8:15 PM EST",
        "2 lineup alerts before Thu 8:15 PM EST",
        "1 lineup alert before Sun 1:00 PM EST",
    ]


def test_what_could_not_be_kept_is_kept_at_the_next_check_that_can(tmp_path: Path) -> None:
    store = FlakyStore(tmp_path / FILE_NAME, writes=1)
    harness = Harness(THURSDAY - LEAD, SUNDAY)
    harness.store = store

    lines = harness.run()

    # After two notifications, on a line of its own, as it is about both.
    assert lines[1].endswith(f"Sent to 1 device.\n{UNKEPT}")
    # Sunday's check keeps Thursday's, as they were sent, with its own.
    kept = store.sent_tags(week_tag(2026, 15))
    times = {tag: store.sent_at(tag) for tag in kept}
    week = f"{THURSDAY_TAG}-week-{int((THURSDAY - LEAD).timestamp())}"
    assert times == {
        f'lineup-2026-15-alert-["{LEAGUE_ID}","QB","Hurt Passer","out"]': SUNDAY - LEAD,
        f'lineup-2026-15-alert-["{LEAGUE_ID}","RB",null,"empty"]': THURSDAY - LEAD,
        f'lineup-2026-15-alert-["{LEAGUE_ID}","WR","Maybe Wideout","questionable"]': (
            THURSDAY - LEAD
        ),
        in_tag(2026, 15, THURSDAY_TAG, QB): THURSDAY - LEAD,
        in_tag(2026, 15, THURSDAY_TAG, WR): THURSDAY - LEAD,
        in_tag(2026, 15, week, EMPTY_RB): THURSDAY - LEAD,
        in_tag(2026, 15, SUNDAY_TAG, QB): SUNDAY - LEAD,
        round_tag(2026, 15, THURSDAY): THURSDAY - LEAD,
        round_tag(2026, 15, SUNDAY): SUNDAY - LEAD,
    }
    # So a watch started again does not send the empty slot again.
    again = watched(SUNDAY + timedelta(hours=2), SUNDAY_NIGHT, store)
    assert [note.title for note, _ in again.sent] == ["1 lineup alert before Sun 8:20 PM EST"]


def test_a_check_with_nothing_to_send_keeps_what_could_not_be_kept(tmp_path: Path) -> None:
    store = FlakyStore(tmp_path / FILE_NAME, writes=1)
    harness = Harness(THURSDAY - LEAD, SUNDAY)
    harness.store = store
    harness.lineups = [("Main League", team_lineup([("RB", None)]))]

    lines = harness.run()

    assert lines[1].endswith(f"Sent to 1 device. {UNKEPT}")
    checked = [line for line in lines if line.startswith("Checked")]
    assert checked[-1] == (
        "Checked at Sun Dec 20, 12:00 PM EST, before the kickoff at Sun Dec 20, 1:00 PM EST: "
        "nothing to send."
    )
    kept = store.sent_tags(week_tag(2026, 15))
    week = f"{THURSDAY_TAG}-week-{int((THURSDAY - LEAD).timestamp())}"
    assert kept == [
        f'lineup-2026-15-alert-["{LEAGUE_ID}","RB",null,"empty"]',
        in_tag(2026, 15, week, EMPTY_RB),
        round_tag(2026, 15, THURSDAY),
    ]


def test_a_check_that_sent_nothing_says_what_cannot_be_kept_is_earlier_checks(
    tmp_path: Path,
) -> None:
    harness = Harness(THURSDAY - LEAD, SUNDAY)
    harness.store = FlakyStore(tmp_path / FILE_NAME, writes=99)
    harness.lineups = [("Main League", team_lineup([("RB", None)]))]

    lines = harness.run()

    # Sunday's check sends nothing, so what it cannot keep is Thursday's.
    checked = [line for line in lines if line.startswith("Checked")]
    assert checked[-1] == (
        "Checked at Sun Dec 20, 12:00 PM EST, before the kickoff at Sun Dec 20, 1:00 PM EST: "
        "nothing to send. What earlier checks sent cannot be kept (the store at /data could "
        "not be used (OperationalError)), so the watch started again may send it again."
    )


def test_a_store_that_cannot_be_read_is_read_again_shortly(tmp_path: Path) -> None:
    harness = Harness(THURSDAY - LEAD - timedelta(minutes=3), THURSDAY)
    harness.store = FlakyStore(tmp_path / FILE_NAME, reads=1)

    lines = harness.run()

    # By the check, which is sooner than 5 minutes.
    assert lines[1] == (
        "What was sent cannot be read now (the store at /data could not be used "
        "(OperationalError)), so it is read again at the check at Thu Dec 17, 7:15 PM EST."
    )
    assert harness.sleeps[0] == 3 * 60
    assert lines[2].startswith("Checked at Thu Dec 17, 7:15 PM EST")
    assert len(harness.sent) == 2


def test_a_round_due_while_the_store_cannot_be_read_is_checked_but_not_sent(
    tmp_path: Path,
) -> None:
    harness = Harness(THURSDAY - LEAD, THURSDAY)
    harness.store = FlakyStore(tmp_path / FILE_NAME, reads=2)

    lines = harness.run()

    # What was sent before cannot be known, so nothing is sent until it can, as when no
    # device can be reached.
    assert lines[1:3] == [
        (
            f"{ON_THEIR_OWN}"
            "1 lineup alert for week 15\n"
            "Main League, RB: Nobody starts here.\n"
            "Not sent: what was sent before cannot be read now (the store at /data could not be "
            "used (OperationalError)).\n"
            f"{WITH_A_GAME}"
            "Not sent, since the notification before it was not.\n"
            "Tried again in 5 minutes."
        ),
        (
            "What was sent cannot be read now (the store at /data could not be used "
            "(OperationalError)), so it is read again in 5 minutes."
        ),
    ]
    assert lines[3].startswith("Checked at Thu Dec 17, 7:20 PM EST")
    assert [note.title for note, _ in harness.sent] == [
        "1 lineup alert for week 15",
        "2 lineup alerts before Thu 8:15 PM EST",
    ]


def test_a_round_due_while_the_store_cannot_be_read_is_sent_at_the_first_try_that_can(
    tmp_path: Path,
) -> None:
    # The store cannot be read at 7:15, 7:20 or 7:25, nor at the look at the week after each,
    # so the fourth try sends what the first would have, as the owner chose on 2026-12-22.
    harness = Harness(THURSDAY - LEAD, THURSDAY)
    store = FlakyStore(tmp_path / FILE_NAME, reads=6)
    harness.store = store

    lines = harness.run()

    assert store.reads == 0
    checked = [line for line in lines if line.startswith("Checked")]
    assert [line.splitlines()[-1] for line in checked] == [
        *["Tried again in 5 minutes."] * 3,
        "Sent to 1 device.",
    ]
    assert checked[3].startswith("Checked at Thu Dec 17, 7:30 PM EST")
    assert [note.title for note, _ in harness.sent] == [
        "1 lineup alert for week 15",
        "2 lineup alerts before Thu 8:15 PM EST",
    ]
    assert store.sent_at(round_tag(2026, 15, THURSDAY)) == THURSDAY - timedelta(minutes=45)


def test_with_no_round_left_a_store_that_cannot_be_read_does_not_hide_the_week_s_line(
    tmp_path: Path,
) -> None:
    # Nothing the store says could change what is left to check, so the watch says that.
    harness = Harness(MONDAY_EARLY + timedelta(minutes=5), MONDAY + timedelta(minutes=30))
    harness.week_at = lambda _: DOUBLEHEADER
    harness.store = FlakyStore(tmp_path / FILE_NAME, reads=100)

    lines = harness.run()

    assert lines[1:] == [
        "No round of week 15 is left to check. The week is read again every 30 minutes.",
        "Every game of week 15 has kicked off. The week is read again every 30 minutes.",
    ]
    # It waits as for the week, not to read the store again in 5 minutes.
    assert set(harness.sleeps) == {30 * 60}


def test_without_a_store_a_watch_started_again_sends_its_alerts_again() -> None:
    watched(THURSDAY - LEAD, THURSDAY, None)

    again = watched(SUNDAY - LEAD, SUNDAY, None)

    assert [note.title for note, _ in again.sent] == [
        "1 lineup alert for week 15",
        "2 lineup alerts before Sun 1:00 PM EST",
    ]


# Friday at noon, after Thursday's check and before Sunday's.
FRIDAY = eastern(18, 12)
# The empty slot as a notification shows it, and as the line for a check says it went to a
# device that had not had it.
EMPTY_SLOT = "1 lineup alert for week 15\nMain League, RB: Nobody starts here."
FOR_ONE = (
    "alerts with no game found earlier this week, for 1 device not known to have had them, "
    "such as one that turned notifications on since:"
)
# As it follows the round's own notifications.
SINCE = f"The {FOR_ONE}"


def kept_devices(store: Store, week: int = 15) -> dict[str, datetime | None]:
    """The devices kept as having had the week's alerts with no game, and when."""
    tags = [tag for tag in store.sent_tags(week_tag(2026, week)) if "-device-" in tag]
    return {tag: store.sent_at(tag) for tag in tags}


def test_a_device_turned_on_mid_week_gets_the_alerts_with_no_game_sent_before(
    store: Store,
) -> None:
    store.save_device(PHONE, THURSDAY - timedelta(days=1))
    harness = Harness(THURSDAY - LEAD, MONDAY + timedelta(hours=1))
    harness.store = store
    # The laptop turns notifications on on Friday, after Thursday's check sent the phone the
    # empty slot.
    harness.turned_on = [(FRIDAY, LAPTOP)]

    lines = harness.run()

    checked = [line for line in lines if line.startswith("Checked")]
    assert checked[1] == (
        "Checked at Sun Dec 20, 12:00 PM EST, before the kickoff at Sun Dec 20, 1:00 PM EST: "
        "1 lineup alert before Sun 1:00 PM EST\n"
        "Main League, QB: Hurt Passer is listed Out.\n"
        "Sent to 2 devices.\n"
        f"{SINCE}\n"
        f"{EMPTY_SLOT}\n"
        "Sent to 1 device."
    )
    # To the laptop alone, once, and held until the week's last kickoff, as the phone's was.
    # The phone, which had it on Thursday, gets nothing more, and the later rounds send each
    # device only their own starters.
    assert harness.went() == [
        ("1 lineup alert for week 15", MONDAY, to(PHONE)),
        ("2 lineup alerts before Thu 8:15 PM EST", THURSDAY, to(PHONE)),
        ("1 lineup alert before Sun 1:00 PM EST", SUNDAY, to(PHONE, LAPTOP)),
        ("1 lineup alert for week 15", MONDAY, to(LAPTOP)),
        ("1 lineup alert before Sun 8:20 PM EST", SUNDAY_NIGHT, to(PHONE, LAPTOP)),
    ]
    caught_up = harness.sent[3][0]
    assert caught_up.body == "Main League, RB: Nobody starts here."
    # A tag for the week, so on the laptop it takes the place of none of the week's others.
    assert caught_up.tag == "lineup-2026-15-missed"
    # Each device is kept, by a digest of its endpoint, from when it had them, and the
    # alerts the catch-up held, by its tag, so one sent anew holds them too.
    assert kept_devices(store) == {
        device_tag(2026, 15, device_name(PHONE.endpoint)): THURSDAY - LEAD,
        device_tag(2026, 15, device_name(LAPTOP.endpoint)): SUNDAY - LEAD,
    }
    held = store.sent_tags(f"{week_tag(2026, 15)}in-")
    assert in_tag(2026, 15, caught_up.tag, EMPTY_RB) in held
    assert not any("made-up" in line for line in lines)


def test_a_watch_started_again_sends_no_device_the_alerts_with_no_game_twice(
    store: Store,
) -> None:
    store.save_device(PHONE, THURSDAY - timedelta(days=1))
    watched(THURSDAY - LEAD, THURSDAY, store)
    store.save_device(LAPTOP, FRIDAY)

    # Started again on Saturday, and again on Sunday afternoon, as deploys would.
    sunday = watched(eastern(19, 12), SUNDAY, store)
    later = watched(SUNDAY + timedelta(hours=1), MONDAY + timedelta(hours=1), store)

    # The phone, kept as having had the empty slot on Thursday, gets it from neither. The
    # laptop gets it once, at Sunday's check.
    assert sunday.went() == [
        ("1 lineup alert before Sun 1:00 PM EST", SUNDAY, to(PHONE, LAPTOP)),
        ("1 lineup alert for week 15", MONDAY, to(LAPTOP)),
    ]
    assert later.went() == [
        ("1 lineup alert before Sun 8:20 PM EST", SUNDAY_NIGHT, to(PHONE, LAPTOP))
    ]


# The lineup on Sunday: the WR slot is filled since Thursday, and the TE slot is empty.
REFILLED = team_lineup(
    [
        ("QB", player("Hurt Passer", "QB", 20.0, team="KC", injury_status="Out")),
        ("RB", None),
        ("WR", player("Fit Wideout", "WR", 9.0, team="NYG")),
        ("TE", None),
    ]
)


def test_a_new_device_gets_only_those_still_found_and_a_new_one_goes_to_every_device(
    store: Store,
) -> None:
    store.save_device(PHONE, THURSDAY - timedelta(days=1))
    harness = Harness(THURSDAY - LEAD, SUNDAY)
    harness.store = store
    harness.turned_on = [(FRIDAY, LAPTOP)]
    # On Thursday the RB and WR slots are empty.
    harness.lineups_at = lambda now: [("Main League", EMPTIER if now < FRIDAY else REFILLED)]

    lines = harness.run()

    checked = [line for line in lines if line.startswith("Checked")]
    # The WR slot, filled since, is not sent to the laptop. The empty TE slot is new, so it
    # goes to every device, the laptop too, as its own notification.
    assert checked[1] == (
        "Checked at Sun Dec 20, 12:00 PM EST, before the kickoff at Sun Dec 20, 1:00 PM EST: the "
        "alerts with no game make a notification of their own, of use until the week's last "
        "kickoff at Mon Dec 21, 8:15 PM EST.\n"
        "1 lineup alert for week 15\n"
        "Main League, TE: Nobody starts here.\n"
        "Sent to 2 devices.\n"
        "1 lineup alert before Sun 1:00 PM EST\n"
        "Main League, QB: Hurt Passer is listed Out.\n"
        "Sent to 2 devices.\n"
        f"{SINCE}\n"
        f"{EMPTY_SLOT}\n"
        "Sent to 1 device."
    )
    sunday = SUNDAY - LEAD
    # The two for the week have tags of their own, so on the laptop neither takes the place
    # of the other.
    assert harness.tagged()[2:] == [
        (
            f"lineup-2026-15-{int(SUNDAY.timestamp())}-week-{int(sunday.timestamp())}",
            to(PHONE, LAPTOP),
        ),
        (f"lineup-2026-15-{int(SUNDAY.timestamp())}", to(PHONE, LAPTOP)),
        ("lineup-2026-15-missed", to(LAPTOP)),
    ]


def test_a_device_turned_on_between_a_rounds_tries_gets_them_at_the_next(store: Store) -> None:
    store.save_device(PHONE, THURSDAY - timedelta(days=1))
    harness = Harness(THURSDAY - LEAD, SUNDAY)
    harness.store = store
    # The empty slot reaches the phone at 7:15, and the phone's push service cannot take the
    # round's own notification. The laptop turns notifications on at 7:17, before the next
    # try.
    harness.answers = [delivered([PHONE])]
    harness.down = {PHONE.endpoint: THURSDAY - LEAD + timedelta(minutes=1)}
    harness.turned_on = [(THURSDAY - LEAD + timedelta(minutes=2), LAPTOP)]

    lines = harness.run()

    checked = [line for line in lines if line.startswith("Checked")]
    assert checked[0].endswith(
        f"{WITH_A_GAME}Not sent: {BUSY}. Tried again for 1 device in 5 minutes."
    )
    # At 7:20 the laptop gets the empty slot, and the phone the round's own notification,
    # each alone. The laptop was not on when the round's own went, so it is not sent that.
    assert checked[1] == (
        "Checked at Thu Dec 17, 7:20 PM EST, before the kickoff at Thu Dec 17, 8:15 PM EST: "
        f"the {FOR_ONE}\n"
        f"{EMPTY_SLOT}\n"
        "Sent to 1 device.\n"
        "Again, for 1 device whose push service could not take it:\n"
        f"{WITH_A_GAME}"
        "Sent to 1 device."
    )
    # Sunday's check sends neither device the empty slot again.
    assert harness.went()[2:] == [
        ("1 lineup alert for week 15", MONDAY, to(LAPTOP)),
        ("2 lineup alerts before Thu 8:15 PM EST", THURSDAY, to(PHONE)),
        ("1 lineup alert before Sun 1:00 PM EST", SUNDAY, to(PHONE, LAPTOP)),
    ]
    # The copy keeps the round's own tag, so on the phone it takes the place of no other.
    assert harness.sent[3][0].tag == THURSDAY_TAG


def test_after_the_weeks_last_check_a_new_device_waits_for_the_next_week(
    store: Store,
) -> None:
    store.save_device(PHONE, THURSDAY - timedelta(days=1))
    harness = Harness(MONDAY - LEAD, eastern(24, 13))
    harness.store = store
    this_week = WeekGames(2026, 15, SCHEDULE)
    next_week = WeekGames(
        2026, 16, Schedule([*SCHEDULE.games, Game(2026, 16, "NYG", "SEA", kickoff=eastern(24, 13))])
    )
    harness.week_at = lambda now: this_week if now < eastern(22, 12) else next_week
    # The laptop turns notifications on half an hour after the week's last check, so that
    # week has no check left to send it the empty slot.
    harness.turned_on = [(MONDAY - LEAD + timedelta(minutes=30), LAPTOP)]

    lines = harness.run()

    # In week 16 it is a device like the phone: the week's first check sends both of them
    # every alert, and nothing goes to the laptop alone.
    assert harness.went() == [
        ("1 lineup alert before Mon 8:15 PM EST", MONDAY, to(PHONE)),
        ("1 lineup alert for week 16", eastern(25, 13), to(PHONE, LAPTOP)),
        ("2 lineup alerts before Thu 1:00 PM EST", eastern(24, 13), to(PHONE, LAPTOP)),
    ]
    firsts = [line for line in lines if line.startswith("Checked at Thu Dec 24")]
    assert len(firsts) == 1
    assert firsts[0].count("Sent to 2 devices.") == 2
    assert list(kept_devices(store, week=16)) == [
        device_tag(2026, 16, name)
        for name in sorted(device_name(device.endpoint) for device in (PHONE, LAPTOP))
    ]


def test_what_a_device_is_owed_is_not_sent_in_the_next_week(store: Store) -> None:
    store.save_device(PHONE, THURSDAY - timedelta(days=1))
    watched(THURSDAY - LEAD, THURSDAY, store)
    store.save_device(LAPTOP, SUNDAY_NIGHT)
    harness = Harness(MONDAY - LEAD, eastern(24, 13))
    harness.store = store
    this_week = WeekGames(2026, 15, SCHEDULE)
    next_week = WeekGames(
        2026, 16, Schedule([*SCHEDULE.games, Game(2026, 16, "NYG", "SEA", kickoff=eastern(24, 13))])
    )
    harness.week_at = lambda now: this_week if now < eastern(22, 12) else next_week
    # At Monday's check the laptop cannot take its catch-up, and from then the week cannot
    # be read until the kickoff, so no try of the round is left to give it up.
    harness.down = {LAPTOP.endpoint: eastern(22, 12)}

    def unreadable() -> None:
        harness.week_failures += [SleeperError("Sleeper answered 503")] * 11

    harness.events = [(MONDAY - LEAD + timedelta(minutes=1), unreadable)]

    harness.run()

    # In week 16 the laptop is sent that week's alerts with the phone, and nothing of week
    # 15's. What it was owed is left in the store, which no later week reads.
    tagged = harness.tagged()
    assert [tag for tag, _ in tagged if not tag.startswith("lineup-2026-16-")] == [
        "lineup-2026-15-missed"
    ]
    assert [devices for tag, devices in tagged if tag.startswith("lineup-2026-16-")] == [
        to(PHONE, LAPTOP)
    ] * 2
    assert len(owed_rows(store)) == 1
    assert owed_rows(store, week=16) == []


def test_while_the_store_cannot_be_read_a_new_device_gets_nothing_either(
    tmp_path: Path,
) -> None:
    path = tmp_path / FILE_NAME
    Store(path).save_device(PHONE, THURSDAY - timedelta(days=1))
    watched(THURSDAY - LEAD, THURSDAY, Store(path))
    Store(path).save_device(LAPTOP, FRIDAY)
    # Started again at Sunday's check, while the store cannot be read.
    harness = Harness(SUNDAY - LEAD, SUNDAY)
    harness.store = FlakyStore(path, reads=1)

    lines = harness.run()

    # Nothing goes at 12:00, since what was sent, and who had it, cannot be known.
    assert lines[1].startswith("Checked at Sun Dec 20, 12:00 PM EST")
    assert "Not sent: what was sent before cannot be read now" in lines[1]
    assert "to have had them" not in lines[1]
    # At 12:05 it can be read: the laptop alone gets the empty slot.
    assert harness.went() == [
        ("1 lineup alert before Sun 1:00 PM EST", SUNDAY, to(PHONE, LAPTOP)),
        ("1 lineup alert for week 15", MONDAY, to(LAPTOP)),
    ]


def test_a_device_that_could_not_be_kept_is_kept_at_the_next_check_that_can(
    tmp_path: Path,
) -> None:
    path = tmp_path / FILE_NAME
    Store(path).save_device(PHONE, THURSDAY - timedelta(days=1))
    watched(THURSDAY - LEAD, THURSDAY, Store(path))
    Store(path).save_device(LAPTOP, FRIDAY)
    store = FlakyStore(path, writes=1)
    harness = Harness(eastern(19, 12), SUNDAY + timedelta(hours=3))
    harness.store = store

    lines = harness.run()

    checked = [line for line in lines if line.startswith("Checked")]
    # After two notifications, on a line of its own.
    assert checked[0].endswith(f"{SINCE}\n{EMPTY_SLOT}\nSent to 1 device.\n{UNKEPT}")
    # The late games' check, with nothing to send, keeps it, as it was sent.
    assert checked[1] == (
        "Checked at Sun Dec 20, 3:05 PM EST, before the kickoff at Sun Dec 20, 4:05 PM EST: "
        "nothing to send."
    )
    assert kept_devices(store)[device_tag(2026, 15, device_name(LAPTOP.endpoint))] == (
        SUNDAY - LEAD
    )
    # This run did not send it twice, nor does a watch started again.
    again = watched(SUNDAY + timedelta(hours=4), MONDAY + timedelta(hours=1), store)
    assert [devices for tag, devices in harness.tagged() + again.tagged() if "missed" in tag] == [
        to(LAPTOP)
    ]


# A lineup whose one alert is an empty slot.
EMPTY_ONLY = team_lineup([("RB", None)])


def test_while_the_devices_cannot_be_read_a_new_device_waits_for_the_next_check(
    tmp_path: Path,
) -> None:
    path = tmp_path / FILE_NAME
    Store(path).save_device(PHONE, THURSDAY - timedelta(days=1))
    first = Harness(THURSDAY - LEAD, THURSDAY)
    first.store = Store(path)
    first.lineups = [("Main League", EMPTY_ONLY)]
    first.run()
    Store(path).save_device(LAPTOP, FRIDAY)
    harness = Harness(eastern(19, 12), SUNDAY + timedelta(hours=3))
    harness.store = FlakyStore(path, device_reads=1)
    harness.lineups = [("Main League", EMPTY_ONLY)]

    lines = harness.run()

    # Sunday's round has nothing of its own to send, so it is done with, and the laptop gets
    # the empty slot at the late games' check.
    checked = [line for line in lines if line.startswith("Checked")]
    assert checked == [
        (
            "Checked at Sun Dec 20, 12:00 PM EST, before the kickoff at Sun Dec 20, 1:00 PM EST: "
            "nothing to send. The devices cannot be read now (the store at /data could not be "
            "used (OperationalError)), so a device that has not had the alerts with no game "
            "found earlier this week gets them at the next check."
        ),
        (
            "Checked at Sun Dec 20, 3:05 PM EST, before the kickoff at Sun Dec 20, 4:05 PM EST: "
            f"the {FOR_ONE}\n"
            f"{EMPTY_SLOT}\n"
            "Sent to 1 device."
        ),
    ]


def test_two_devices_turned_on_since_get_them_together_and_one_that_failed_later(
    store: Store,
) -> None:
    store.save_device(PHONE, THURSDAY - timedelta(days=1))
    watched(THURSDAY - LEAD, THURSDAY, store)
    store.save_device(LAPTOP, FRIDAY)
    store.save_device(TABLET, FRIDAY + timedelta(hours=1))
    harness = Harness(eastern(19, 12), SUNDAY + timedelta(hours=3))
    harness.store = store
    # The round's own notification reaches all three. Then the tablet's push service cannot
    # take the empty slot, until a minute later.
    harness.answers = [delivered([PHONE, LAPTOP, TABLET])]
    harness.down = {TABLET.endpoint: SUNDAY - LEAD + timedelta(minutes=1)}

    lines = harness.run()

    checked = [line for line in lines if line.startswith("Checked")]
    assert checked[0].endswith(
        "Sent to 3 devices.\n"
        "The alerts with no game found earlier this week, for 2 devices not known to have had "
        "them, such as ones that turned notifications on since:\n"
        f"{EMPTY_SLOT}\n"
        f"Sent to 1 of 2 devices. Not sent to 1: {BUSY}. Tried again for 1 device in 5 minutes."
    )
    # The tablet gets them at the next try, 5 minutes later, alone, under the same tag.
    assert checked[1] == (
        "Checked at Sun Dec 20, 12:05 PM EST, before the kickoff at Sun Dec 20, 1:00 PM EST: "
        "again, for 1 device whose push service could not take it:\n"
        f"{EMPTY_SLOT}\n"
        "Sent to 1 device."
    )
    assert [devices for tag, devices in harness.tagged() if tag.endswith("-missed")] == [
        to(LAPTOP, TABLET),
        to(TABLET),
    ]
    # Each is kept from noon, when it was sent them, and nothing is owed any more.
    assert kept_devices(store) == {
        device_tag(2026, 15, device_name(device.endpoint)): at
        for device, at in [
            (PHONE, THURSDAY - LEAD),
            (LAPTOP, SUNDAY - LEAD),
            (TABLET, SUNDAY - LEAD),
        ]
    }
    assert owed_rows(store) == []


def owed_rows(store: Store, week: int = 15) -> list[str]:
    """What the store keeps that devices are owed."""
    return [tag for tag in store.sent_tags(week_tag(2026, week)) if "-owed-" in tag]


# Thursday's two notifications, which reach the phone.
THURSDAYS: list[Sent | Exception] = [delivered([PHONE]), delivered([PHONE])]
# On Sunday the TE slot is new: its notification's tag, with the time of the check at noon.
TE_TAG = f"lineup-2026-15-{int(SUNDAY.timestamp())}-week-{int((SUNDAY - LEAD).timestamp())}"
TE_SLOT = "1 lineup alert for week 15\nMain League, TE: Nobody starts here."


@pytest.mark.parametrize(
    ("answers", "at_noon", "again", "tag"),
    [
        pytest.param(
            [*THURSDAYS, delivered([PHONE, LAPTOP]), delivered([PHONE, LAPTOP]), FAILED],
            f"{SINCE}\n{EMPTY_SLOT}\nNot sent: {BUSY}. Tried again for 1 device in 5 minutes.",
            EMPTY_SLOT,
            "lineup-2026-15-missed",
            id="its push service could not take the earlier ones",
        ),
        pytest.param(
            [
                *THURSDAYS,
                outcome([PHONE], [LAPTOP]),
                delivered([PHONE, LAPTOP]),
                delivered([LAPTOP]),
            ],
            f"{SINCE}\n{EMPTY_SLOT}\nSent to 1 device.",
            TE_SLOT,
            TE_TAG,
            id="its push service could not take the new one",
        ),
    ],
)
def test_a_new_device_that_missed_part_of_a_check_gets_only_what_it_missed(
    store: Store, answers: list[Sent | Exception], at_noon: str, again: str, tag: str
) -> None:
    store.save_device(PHONE, THURSDAY - timedelta(days=1))
    harness = Harness(THURSDAY - LEAD, SUNDAY + timedelta(hours=3))
    harness.store = store
    harness.turned_on = [(FRIDAY, LAPTOP)]
    # The RB and WR slots are empty on Thursday, and the RB and TE slots from Friday, so
    # Sunday's check finds the TE slot new, which goes to both devices, and the RB slot
    # earlier, which the laptop has not had.
    harness.lineups_at = lambda now: [("Main League", EMPTIER if now < FRIDAY else REFILLED)]
    harness.answers = list(answers)

    lines = harness.run()

    checked = [line for line in lines if line.startswith("Checked")]
    assert checked[1].endswith(at_noon)
    # At 12:05 the laptop gets what it missed, alone and under the same tag, and not what it
    # had: so no alert shows on it twice. The late games' check sends it nothing more.
    assert checked[2] == (
        "Checked at Sun Dec 20, 12:05 PM EST, before the kickoff at Sun Dec 20, 1:00 PM EST: "
        f"again, for 1 device whose push service could not take it:\n{again}\nSent to 1 device."
    )
    assert checked[3].endswith("nothing to send.")
    assert harness.tagged()[-1] == (tag, to(LAPTOP))
    assert kept_devices(store)[device_tag(2026, 15, device_name(LAPTOP.endpoint))] == (
        SUNDAY - LEAD
    )


def test_a_notification_no_push_service_could_take_is_owed_to_each_device(store: Store) -> None:
    store.save_device(PHONE, THURSDAY - timedelta(days=1))
    harness = Harness(THURSDAY - LEAD, SUNDAY + timedelta(hours=3))
    harness.store = store
    harness.turned_on = [(FRIDAY, LAPTOP)]
    harness.lineups_at = lambda now: [("Main League", EMPTIER if now < FRIDAY else REFILLED)]
    # At noon no push service can take the new TE slot, while the round's own notification
    # and the catch-up go. At 12:05 the TE slot reaches the phone alone, and at 12:10 the
    # laptop.
    harness.answers = [
        *THURSDAYS,
        outcome([], [PHONE, LAPTOP]),
        delivered([PHONE, LAPTOP]),
        delivered([LAPTOP]),
        outcome([PHONE], [LAPTOP]),
    ]

    lines = harness.run()

    checked = [line for line in lines if line.startswith("Checked")]
    # The round's own notification does not wait for the TE slot: each device is owed that
    # alone.
    assert checked[1] == (
        "Checked at Sun Dec 20, 12:00 PM EST, before the kickoff at Sun Dec 20, 1:00 PM EST: the "
        "alerts with no game make a notification of their own, of use until the week's last "
        "kickoff at Mon Dec 21, 8:15 PM EST.\n"
        f"{TE_SLOT}\n"
        f"Not sent: {BUSY}; {BUSY}. Tried again for 2 devices in 5 minutes.\n"
        "1 lineup alert before Sun 1:00 PM EST\n"
        "Main League, QB: Hurt Passer is listed Out.\n"
        "Sent to 2 devices.\n"
        f"{SINCE}\n"
        f"{EMPTY_SLOT}\n"
        "Sent to 1 device."
    )
    assert checked[2:4] == [
        (
            "Checked at Sun Dec 20, 12:05 PM EST, before the kickoff at Sun Dec 20, 1:00 PM EST: "
            "again, for 2 devices whose push services could not take it:\n"
            f"{TE_SLOT}\n"
            f"Sent to 1 of 2 devices. Not sent to 1: {BUSY}. Tried again for 1 device in 5 "
            "minutes."
        ),
        (
            "Checked at Sun Dec 20, 12:10 PM EST, before the kickoff at Sun Dec 20, 1:00 PM EST: "
            "again, for 1 device whose push service could not take it:\n"
            f"{TE_SLOT}\n"
            "Sent to 1 device."
        ),
    ]
    assert checked[4].endswith("nothing to send.")
    # Every copy keeps the first's tag, and the TE slot is kept as sent from noon, when the
    # devices were owed it, so a watch started again sends it as new to no device.
    assert [devices for tag, devices in harness.tagged() if tag == TE_TAG] == [
        to(PHONE, LAPTOP),
        to(PHONE, LAPTOP),
        to(LAPTOP),
    ]
    te = alert_tag(2026, 15, (LEAGUE_ID, "TE", None, Problem.EMPTY))
    assert store.sent_at(te) == SUNDAY - LEAD
    assert owed_rows(store) == []


def test_a_device_whose_push_service_could_not_take_them_gets_them_at_the_next_try(
    store: Store,
) -> None:
    store.save_device(PHONE, THURSDAY - timedelta(days=1))
    store.save_device(LAPTOP, THURSDAY - timedelta(days=1))
    harness = Harness(THURSDAY - LEAD, SUNDAY + timedelta(hours=3))
    harness.store = store
    # At Thursday's check the laptop's push service cannot take the empty slot.
    harness.answers = [outcome([PHONE], [LAPTOP])]

    lines = harness.run()

    # It is sent to the laptop alone at 7:20, under the same tag, not left for Sunday.
    assert lines[3] == (
        "Checked at Thu Dec 17, 7:20 PM EST, before the kickoff at Thu Dec 17, 8:15 PM EST: "
        "again, for 1 device whose push service could not take it:\n"
        f"{EMPTY_SLOT}\n"
        "Sent to 1 device."
    )
    assert harness.went()[2:] == [
        ("1 lineup alert for week 15", MONDAY, to(LAPTOP)),
        ("1 lineup alert before Sun 1:00 PM EST", SUNDAY, to(PHONE, LAPTOP)),
    ]
    first, again = harness.sent[0][0], harness.sent[2][0]
    assert again == first
    # Both devices were sent it at Thursday's check, so neither is caught up later.
    assert kept_devices(store) == {
        device_tag(2026, 15, device_name(PHONE.endpoint)): THURSDAY - LEAD,
        device_tag(2026, 15, device_name(LAPTOP.endpoint)): THURSDAY - LEAD,
    }


def test_alerts_with_no_game_that_reached_no_device_are_kept_once_a_new_one_gets_them(
    store: Store,
) -> None:
    harness = Harness(THURSDAY - LEAD, SUNDAY)
    harness.store = store
    # No device has notifications on at Thursday's check, and the phone turns them on on
    # Friday.
    harness.answers = [Sent(NO_DEVICES), Sent(NO_DEVICES)]
    harness.turned_on = [(FRIDAY, PHONE)]

    harness.run()

    assert harness.went()[2:] == [
        ("1 lineup alert before Sun 1:00 PM EST", SUNDAY, to(PHONE)),
        ("1 lineup alert for week 15", MONDAY, to(PHONE)),
    ]
    # The empty slot is kept from when the phone got it, so a watch started again, as a
    # deploy would, sends it to no device again.
    empty = alert_tag(2026, 15, (LEAGUE_ID, "RB", None, Problem.EMPTY))
    assert store.sent_at(empty) == SUNDAY - LEAD
    again = watched(SUNDAY + timedelta(minutes=5), MONDAY + timedelta(hours=1), store)
    shown = "\n".join(note.body for note, _ in again.sent)
    assert "Nobody starts here." not in shown
    # The starter whose game is Sunday night reached no device on Thursday either, so it is
    # not kept and goes before the next round, as what no device has got does after a
    # restart.
    assert again.went() == [
        ("1 lineup alert before Sun 4:05 PM EST", EARLY_LATE, to(PHONE)),
        ("1 lineup alert before Sun 8:20 PM EST", SUNDAY_NIGHT, to(PHONE)),
    ]


def test_an_alert_that_reached_no_device_is_kept_once_a_catch_up_goes_to_a_device(
    store: Store,
) -> None:
    harness = Harness(THURSDAY - LEAD, SUNDAY_NIGHT)
    harness.store = store
    # No device has notifications on at Thursday's check. The phone turns them on on Friday,
    # the laptop after Sunday's 1 PM kickoff and the tablet after the late games'. At noon on
    # Sunday the phone's push service cannot take the empty slot, until a minute later.
    harness.answers = [Sent(NO_DEVICES), Sent(NO_DEVICES), delivered([PHONE])]
    harness.down = {PHONE.endpoint: SUNDAY - LEAD + timedelta(minutes=1)}
    harness.turned_on = [
        (FRIDAY, PHONE),
        (SUNDAY + timedelta(minutes=30), LAPTOP),
        (EARLY_LATE + timedelta(hours=1), TABLET),
    ]

    harness.run()

    # The phone is owed it from noon and has it at 12:05; the laptop and the tablet each get
    # it at the next check after they turned notifications on.
    assert [devices for tag, devices in harness.tagged() if tag.endswith("-missed")] == [
        to(PHONE),
        to(PHONE),
        to(LAPTOP),
        to(TABLET),
    ]
    # It is kept from noon, when the phone was owed it, so a watch started again would not
    # send it to every device as new, and not again later; and as the catch-up held it from
    # then, not again at each catch-up after.
    assert store.sent_at(alert_tag(2026, 15, EMPTY_RB)) == SUNDAY - LEAD
    assert store.sent_at(in_tag(2026, 15, "lineup-2026-15-missed", EMPTY_RB)) == SUNDAY - LEAD


class DevicesUnkept(Store):
    """A store that keeps alerts and rounds but cannot keep a device, as one that fails
    after the first of what a check keeps would."""

    def save_sent(self, tag: str, now: datetime, *, replacing: str | None = None) -> None:
        if "-device-" in tag:
            raise StoreError(UNUSABLE)
        super().save_sent(tag, now, replacing=replacing)


def test_a_store_that_cannot_keep_the_device_keeps_the_alert_it_got_first(
    tmp_path: Path,
) -> None:
    path = tmp_path / FILE_NAME
    harness = Harness(THURSDAY - LEAD, SUNDAY)
    harness.store = DevicesUnkept(path)
    # No device has notifications on at Thursday's check, and the phone turns them on on
    # Friday.
    harness.answers = [Sent(NO_DEVICES), Sent(NO_DEVICES)]
    harness.turned_on = [(FRIDAY, PHONE)]

    lines = harness.run()

    checked = [line for line in lines if line.startswith("Checked")]
    assert checked[1].endswith(f"{SINCE}\n{EMPTY_SLOT}\nSent to 1 device.\n{UNKEPT}")
    # The empty slot was kept as it reached the phone at noon, the phone was not. So the
    # watch started again sends it to the phone alone, as a device that has not had it, not
    # to every device as new. The starter whose game is Sunday night, which no device got
    # on Thursday, goes to every device, as what reached no device does after a restart.
    again = watched(SUNDAY, MONDAY + timedelta(hours=1), Store(path))
    assert again.went() == [
        ("1 lineup alert before Sun 4:05 PM EST", EARLY_LATE, to(PHONE)),
        ("1 lineup alert for week 15", MONDAY, to(PHONE)),
        ("1 lineup alert before Sun 8:20 PM EST", SUNDAY_NIGHT, to(PHONE)),
    ]


def test_a_catch_up_after_a_restart_settles_what_it_holds_and_what_was_fixed(
    tmp_path: Path,
) -> None:
    path = tmp_path / FILE_NAME
    Store(path).save_device(PHONE, THURSDAY - timedelta(days=1))
    Store(path).save_device(LAPTOP, THURSDAY - timedelta(days=1))
    # On Thursday the RB and WR slots are empty, and the laptop cannot take either
    # notification at 7:15. The store keeps all but the devices, and the watch is stopped at
    # 7:17. By then the WR slot is filled.
    first = Harness(THURSDAY - LEAD, THURSDAY - LEAD + timedelta(minutes=2))
    first.store = DevicesUnkept(path)
    first.lineups = [("Main League", EMPTIER)]
    first.down = {LAPTOP.endpoint: THURSDAY - LEAD + timedelta(minutes=1)}
    first.run()
    harness = Harness(THURSDAY - LEAD + timedelta(minutes=2), THURSDAY)
    harness.store = Store(path)
    harness.lineups = [("Main League", RB_FILLED_ONLY_WR)]

    harness.run()

    # Neither device is kept as having had the empty slots, so both are caught up with the
    # one still found. That settles what the laptop was owed of them, the fixed WR with it,
    # so it gets no older copy, and the laptop is sent the round's alert with a game alone.
    assert harness.tagged() == [
        ("lineup-2026-15-missed", to(PHONE, LAPTOP)),
        (THURSDAY_TAG, to(LAPTOP)),
    ]
    assert owed_rows(Store(path)) == []


# FIRST's QB and RB slots, with its WR fit.
RB_FILLED_ONLY_WR = team_lineup(
    [
        ("QB", player("Hurt Passer", "QB", 20.0, team="KC", injury_status="Out")),
        ("RB", None),
        ("WR", player("Fit Wideout", "WR", 9.0, team="NYG")),
    ]
)


def test_a_new_week_forgets_the_alerts_that_reached_no_device(store: Store) -> None:
    harness = Harness(MONDAY - LEAD, eastern(25, 13))
    harness.store = store
    next_week = WeekGames(
        2026, 16, Schedule([*SCHEDULE.games, Game(2026, 16, "NYG", "SEA", kickoff=eastern(24, 13))])
    )
    this_week = WeekGames(2026, 15, SCHEDULE)
    harness.week_at = lambda now: this_week if now < eastern(22, 12) else next_week
    # Week 15's empty slot reaches no device. In week 16 it reaches the phone at the first
    # check, and the laptop, turned on after it, at the second.
    harness.answers = [Sent(NO_DEVICES)]
    harness.turned_on = [(eastern(23, 12), PHONE), (eastern(24, 14), LAPTOP)]

    harness.run()

    assert harness.went()[-1] == ("1 lineup alert for week 16", eastern(25, 13), (LAPTOP.endpoint,))
    # Kept from when it first reached a device in week 16, not again at the catch-up, as an
    # alert that reached no device that week would be.
    assert store.sent_at(alert_tag(2026, 16, EMPTY_RB)) == eastern(24, 12)


def test_what_a_device_is_owed_at_the_weeks_last_check_is_tried_until_its_kickoff(
    store: Store,
) -> None:
    store.save_device(PHONE, THURSDAY - timedelta(days=1))
    watched(THURSDAY - LEAD, THURSDAY, store)
    # The laptop turns notifications on after Sunday night's check, and its push service
    # cannot take a notification all evening.
    store.save_device(LAPTOP, SUNDAY_NIGHT)
    harness = Harness(MONDAY - timedelta(hours=2), MONDAY + timedelta(hours=1))
    harness.store = store
    harness.down = {LAPTOP.endpoint: MONDAY + timedelta(days=1)}

    lines = harness.run()

    checked = [line for line in lines if line.startswith("Checked")]
    assert checked[0] == (
        "Checked at Mon Dec 21, 7:15 PM EST, before the kickoff at Mon Dec 21, 8:15 PM EST: "
        f"the {FOR_ONE}\n"
        f"{EMPTY_SLOT}\n"
        f"Not sent: {BUSY}. Tried again for 1 device in 5 minutes."
    )
    # Every 5 minutes until the kickoff, the last try at 8:10 saying it is not sent.
    assert len(checked) == 12
    assert checked[-1] == (
        "Checked at Mon Dec 21, 8:10 PM EST, before the kickoff at Mon Dec 21, 8:15 PM EST: "
        "again, for 1 device whose push service could not take it:\n"
        f"{EMPTY_SLOT}\n"
        f"Not sent: {BUSY}. Not sent to 1 device before this kickoff."
    )
    assert lines[-1].startswith("Every game of week 15 has kicked off.")
    # Nothing is owed once no try is left.
    assert owed_rows(store) == []


def test_while_the_devices_cannot_be_read_the_line_says_why_once(tmp_path: Path) -> None:
    path = tmp_path / FILE_NAME
    Store(path).save_device(PHONE, THURSDAY - timedelta(days=1))
    watched(THURSDAY - LEAD, THURSDAY, Store(path))
    Store(path).save_device(LAPTOP, FRIDAY)
    harness = Harness(eastern(19, 12), SUNDAY)
    # At noon the devices cannot be read, once for every notification of the check.
    harness.store = FlakyStore(path, device_reads=1)

    lines = harness.run()

    checked = [line for line in lines if line.startswith("Checked")]
    assert checked[0] == (
        "Checked at Sun Dec 20, 12:00 PM EST, before the kickoff at Sun Dec 20, 1:00 PM EST: "
        "1 lineup alert before Sun 1:00 PM EST\n"
        "Main League, QB: Hurt Passer is listed Out.\n"
        "Not sent: the devices cannot be read (the store at /data could not be used "
        "(OperationalError)). Tried again in 5 minutes. A device that has not had the alerts "
        "with no game found earlier this week gets them at the next check."
    )
    # At 12:05 both go.
    assert checked[1].endswith(f"Sent to 2 devices.\n{SINCE}\n{EMPTY_SLOT}\nSent to 1 device.")


def test_without_a_store_no_device_is_sent_them_alone() -> None:
    # As with no key, when the command passes the watch no store: the devices cannot be
    # read, and nothing can be kept.
    harness = Harness(THURSDAY - LEAD, SUNDAY)

    harness.run()

    assert harness.sent_to == [None] * 3


def both_watched(store: Store) -> None:
    """The phone and the laptop, with notifications on since before the week, sent what
    Thursday's check found."""
    store.save_device(PHONE, THURSDAY - timedelta(days=1))
    store.save_device(LAPTOP, THURSDAY - timedelta(days=1))
    watched(THURSDAY - LEAD, THURSDAY, store)


NOON = SUNDAY - LEAD
# The notification before Sunday's 1 PM games, and its tag.
QB_SLOT = "1 lineup alert before Sun 1:00 PM EST\nMain League, QB: Hurt Passer is listed Out."
SUNDAY_TAG = f"lineup-2026-15-{int(SUNDAY.timestamp())}"
# What the line says of a notification sent again to one device.
AGAIN = "again, for 1 device whose push service could not take it:"


def test_a_notification_a_device_never_gets_is_tried_until_its_kickoff(store: Store) -> None:
    both_watched(store)
    harness = Harness(NOON, SUNDAY + timedelta(minutes=30))
    harness.store = store
    harness.down = {LAPTOP.endpoint: SUNDAY_NIGHT}

    lines = harness.run()

    checked = [line for line in lines if line.startswith("Checked")]
    assert checked[0] == (
        "Checked at Sun Dec 20, 12:00 PM EST, before the kickoff at Sun Dec 20, 1:00 PM EST: "
        f"{QB_SLOT}\n"
        f"Sent to 1 of 2 devices. Not sent to 1: {BUSY}. Tried again for 1 device in 5 minutes."
    )
    # At every try to 12:55, to the laptop alone, under the same tag, and held as long.
    assert len(checked) == 12
    assert checked[-1] == (
        "Checked at Sun Dec 20, 12:55 PM EST, before the kickoff at Sun Dec 20, 1:00 PM EST: "
        f"{AGAIN}\n"
        f"{QB_SLOT}\n"
        f"Not sent: {BUSY}. Not sent to 1 device before this kickoff."
    )
    assert harness.tagged()[1:] == [(SUNDAY_TAG, to(LAPTOP))] * 11
    assert {until for _, until, _ in harness.went()} == {SUNDAY}
    assert owed_rows(store) == []


def test_a_device_that_turned_notifications_off_is_owed_nothing(store: Store) -> None:
    both_watched(store)
    harness = Harness(NOON, SUNDAY)
    harness.store = store
    # At noon the phone's push service cannot take it, and the laptop has turned
    # notifications off; by 12:05 the phone has too.
    harness.down = {PHONE.endpoint: SUNDAY}
    harness.gone = {LAPTOP.endpoint}
    harness.events = [(NOON + timedelta(minutes=1), lambda: harness.gone.add(PHONE.endpoint))]

    lines = harness.run()

    off = "1 device had turned notifications off, so it is no longer sent to."
    checked = [line for line in lines if line.startswith("Checked")]
    assert checked == [
        (
            "Checked at Sun Dec 20, 12:00 PM EST, before the kickoff at Sun Dec 20, 1:00 PM EST: "
            f"{QB_SLOT}\n"
            f"Not sent: {BUSY}. {off} Tried again for 1 device in 5 minutes."
        ),
        (
            "Checked at Sun Dec 20, 12:05 PM EST, before the kickoff at Sun Dec 20, 1:00 PM EST: "
            f"{AGAIN}\n"
            f"{QB_SLOT}\n"
            f"Not sent to any device. {off}"
        ),
    ]
    assert harness.tagged() == [(SUNDAY_TAG, to(PHONE, LAPTOP)), (SUNDAY_TAG, to(PHONE))]
    assert store.devices() == []
    assert owed_rows(store) == []


def test_a_device_found_to_have_turned_notifications_off_is_sent_nothing_more_that_try(
    store: Store,
) -> None:
    store.save_device(PHONE, THURSDAY - timedelta(days=1))
    store.save_device(LAPTOP, THURSDAY - timedelta(days=1))
    harness = Harness(THURSDAY - LEAD, THURSDAY)
    harness.store = store
    harness.gone = {LAPTOP.endpoint}

    lines = harness.run()

    # The first of Thursday's two notifications finds that the laptop turned notifications
    # off, so the second goes to the phone alone, and the line says so once.
    week = f"{THURSDAY_TAG}-week-{int((THURSDAY - LEAD).timestamp())}"
    assert harness.tagged() == [(week, to(PHONE, LAPTOP)), (THURSDAY_TAG, to(PHONE))]
    assert lines[1].count("turned notifications off") == 1
    assert store.devices() == [PHONE]


def test_a_device_found_to_have_turned_notifications_off_is_sent_no_more_copies(
    store: Store,
) -> None:
    store.save_device(PHONE, THURSDAY - timedelta(days=1))
    watched(THURSDAY - LEAD, THURSDAY, store)
    store.save_device(LAPTOP, FRIDAY)
    harness = Harness(NOON, SUNDAY)
    harness.store = store
    # At noon the laptop cannot take the round's notification or the catch-up, and by 12:05
    # it has turned notifications off.
    harness.down = {LAPTOP.endpoint: NOON + timedelta(minutes=1)}
    harness.events = [(NOON + timedelta(minutes=1), lambda: harness.gone.add(LAPTOP.endpoint))]

    lines = harness.run()

    # The copy of the round's finds it so, and the catch-up's is not sent.
    checked = [line for line in lines if line.startswith("Checked")]
    assert checked[1] == (
        "Checked at Sun Dec 20, 12:05 PM EST, before the kickoff at Sun Dec 20, 1:00 PM EST: "
        f"{AGAIN}\n"
        f"{QB_SLOT}\n"
        "Not sent to any device. 1 device had turned notifications off, so it is no longer "
        "sent to."
    )
    assert harness.tagged() == [
        (SUNDAY_TAG, to(PHONE, LAPTOP)),
        ("lineup-2026-15-missed", to(LAPTOP)),
        (SUNDAY_TAG, to(LAPTOP)),
    ]
    assert owed_rows(store) == []


def test_a_new_device_the_rounds_notification_found_gone_is_not_caught_up(store: Store) -> None:
    store.save_device(PHONE, THURSDAY - timedelta(days=1))
    watched(THURSDAY - LEAD, THURSDAY, store)
    # The laptop turns notifications on on Friday, and off again before Sunday's check.
    store.save_device(LAPTOP, FRIDAY)
    harness = Harness(NOON, SUNDAY)
    harness.store = store
    harness.gone = {LAPTOP.endpoint}

    lines = harness.run()

    # The round's notification finds it so, and the catch-up is not sent to it.
    assert lines[1] == (
        "Checked at Sun Dec 20, 12:00 PM EST, before the kickoff at Sun Dec 20, 1:00 PM EST: "
        f"{QB_SLOT}\n"
        "Sent to 1 device. 1 device had turned notifications off, so it is no longer sent to."
    )
    assert harness.tagged() == [(SUNDAY_TAG, to(PHONE, LAPTOP))]
    assert store.devices() == [PHONE]


def test_a_new_device_that_turned_notifications_off_is_owed_nothing(store: Store) -> None:
    store.save_device(PHONE, THURSDAY - timedelta(days=1))
    watched(THURSDAY - LEAD, THURSDAY, store)
    # The laptop turns notifications on after the 1 PM kickoff, and off again before the
    # late games' check.
    store.save_device(LAPTOP, SUNDAY + timedelta(minutes=30))
    harness = Harness(EARLY_LATE - LEAD, EARLY_LATE)
    harness.store = store
    harness.gone = {LAPTOP.endpoint}

    lines = harness.run()

    assert lines[1] == (
        "Checked at Sun Dec 20, 3:05 PM EST, before the kickoff at Sun Dec 20, 4:05 PM EST: "
        f"the {FOR_ONE}\n"
        f"{EMPTY_SLOT}\n"
        "Not sent to any device. 1 device had turned notifications off, so it is no longer "
        "sent to."
    )
    assert store.devices() == [PHONE]
    assert owed_rows(store) == []
    assert kept_devices(store) == {
        device_tag(2026, 15, device_name(PHONE.endpoint)): THURSDAY - LEAD
    }


def test_a_device_taken_out_of_the_store_before_its_next_try_is_owed_nothing(
    store: Store,
) -> None:
    both_watched(store)
    harness = Harness(NOON, SUNDAY)
    harness.store = store
    harness.down = {LAPTOP.endpoint: SUNDAY}
    # Between the tries, the laptop turns notifications off in the app.
    harness.events = [(NOON + timedelta(minutes=1), lambda: store.turn_off_device(LAPTOP.endpoint))]

    lines = harness.run()

    checked = [line for line in lines if line.startswith("Checked")]
    assert checked[1:] == [
        (
            "Checked at Sun Dec 20, 12:05 PM EST, before the kickoff at Sun Dec 20, 1:00 PM EST: "
            "nothing to send."
        )
    ]
    assert harness.tagged() == [(SUNDAY_TAG, to(PHONE, LAPTOP))]
    assert owed_rows(store) == []


# FIRST, once its RB slot is filled from the bench, and once its WR is fit.
RB_FILLED = team_lineup(
    [
        ("QB", player("Hurt Passer", "QB", 20.0, team="KC", injury_status="Out")),
        ("RB", player("Spare Back", "RB", 6.0, team="DAL")),
        ("WR", player("Fit Wideout", "WR", 9.0, team="NYG")),
    ]
)


def test_what_is_fixed_before_the_next_try_is_not_sent_again(store: Store) -> None:
    store.save_device(PHONE, THURSDAY - timedelta(days=1))
    store.save_device(LAPTOP, THURSDAY - timedelta(days=1))
    harness = Harness(THURSDAY - LEAD, THURSDAY)
    harness.store = store
    # The laptop cannot take either of Thursday's notifications at first, and by 7:20 the RB
    # slot is filled and the WR fit.
    harness.down = {LAPTOP.endpoint: THURSDAY - LEAD + timedelta(minutes=1)}
    harness.lineups_at = lambda now: [
        ("Main League", FIRST if now == THURSDAY - LEAD else RB_FILLED)
    ]

    lines = harness.run()

    # Of the alerts with no game, nothing is left to send; of those with a game, the QB.
    assert lines[3] == (
        "Checked at Thu Dec 17, 7:20 PM EST, before the kickoff at Thu Dec 17, 8:15 PM EST: "
        f"{AGAIN}\n"
        "1 lineup alert before Thu 8:15 PM EST\n"
        f"Main League, QB: {RULED_OUT}\n"
        "Sent to 1 device."
    )
    assert harness.tagged()[2:] == [(THURSDAY_TAG, to(LAPTOP))]
    assert owed_rows(store) == []


def test_what_a_device_could_not_take_before_a_round_is_tried_every_5_minutes_after_it(
    store: Store,
) -> None:
    store.save_device(PHONE, THURSDAY - timedelta(days=1))
    store.save_device(LAPTOP, THURSDAY - timedelta(days=1))
    harness = Harness(THURSDAY - LEAD, SUNDAY)
    harness.store = store
    # The laptop's push service cannot take a notification until 9 PM on Thursday.
    harness.down = {LAPTOP.endpoint: THURSDAY + timedelta(minutes=45)}

    lines = harness.run()

    checked = [line for line in lines if line.startswith("Checked")]
    # Thursday from 7:15 to 8:10, from the kickoff to 9:00, and Sunday at noon.
    assert len(checked) == 12 + 10 + 1
    # At Thursday's last try, the empty slot is of use until Monday, so it is tried again in
    # 5 minutes all the same, and the alerts with a game are of no more use.
    assert checked[11] == (
        "Checked at Thu Dec 17, 8:10 PM EST, before the kickoff at Thu Dec 17, 8:15 PM EST: "
        f"{AGAIN}\n"
        f"{EMPTY_SLOT}\n"
        f"Not sent: {BUSY}. Tried again for 1 device in 5 minutes.\n"
        f"A{AGAIN[1:]}\n"
        f"{WITH_A_GAME}"
        f"Not sent: {BUSY}. Not sent to 1 device before this kickoff."
    )
    # After the kickoff, a try for it alone, before the next kickoff, every 5 minutes.
    assert checked[12] == (
        "Checked at Thu Dec 17, 8:15 PM EST, before the kickoff at Sun Dec 20, 1:00 PM EST: "
        f"{AGAIN}\n"
        f"{EMPTY_SLOT}\n"
        f"Not sent: {BUSY}. Tried again for 1 device in 5 minutes."
    )
    assert checked[21] == (
        "Checked at Thu Dec 17, 9:00 PM EST, before the kickoff at Sun Dec 20, 1:00 PM EST: "
        f"{AGAIN}\n"
        f"{EMPTY_SLOT}\n"
        "Sent to 1 device."
    )
    # A try for what is owed alone sends none of a round's own, which waits for its check.
    assert checked[22] == (
        "Checked at Sun Dec 20, 12:00 PM EST, before the kickoff at Sun Dec 20, 1:00 PM EST: "
        f"{QB_SLOT}\n"
        "Sent to 2 devices."
    )
    # Under the tag it had on Thursday, and held until Monday's kickoff as then.
    thursday = f"{THURSDAY_TAG}-week-{int((THURSDAY - LEAD).timestamp())}"
    assert harness.went()[-2] == ("1 lineup alert for week 15", MONDAY, to(LAPTOP))
    assert harness.tagged()[-2] == (thursday, to(LAPTOP))
    assert owed_rows(store) == []


def test_a_catch_up_a_device_could_not_take_is_tried_between_rounds_and_a_new_one_waits(
    store: Store,
) -> None:
    store.save_device(PHONE, THURSDAY - timedelta(days=1))
    watched(THURSDAY - LEAD, THURSDAY, store)
    store.save_device(LAPTOP, FRIDAY)
    harness = Harness(NOON, SUNDAY + timedelta(hours=3))
    harness.store = store
    # The laptop's push service cannot take a notification until 2 PM on Sunday, and the
    # tablet turns notifications on at 1:30.
    harness.down = {LAPTOP.endpoint: SUNDAY + timedelta(hours=1)}
    harness.turned_on = [(SUNDAY + timedelta(minutes=30), TABLET)]

    lines = harness.run()

    checked = [line for line in lines if line.startswith("Checked")]
    # At the last try before the kickoff, the laptop's catch-up is tried again in 5 minutes,
    # and the round's alert with a game is of no more use.
    assert checked[11].endswith(
        f"{AGAIN}\n{QB_SLOT}\nNot sent: {BUSY}. Not sent to 1 device before this kickoff.\n"
        f"A{AGAIN[1:]}\n{EMPTY_SLOT}\nNot sent: {BUSY}. Tried again for 1 device in 5 minutes."
    )
    # Between rounds the laptop is tried every 5 minutes, and has it at 2:00. The tablet,
    # turned on at 1:30, is not caught up at a try between rounds, but at the late games'
    # check, as it would be with no device owed anything.
    assert checked[18:] == [
        *[
            (
                f"Checked at Sun Dec 20, 1:{minute} PM EST, before the kickoff at Sun Dec 20, "
                f"4:05 PM EST: {AGAIN}\n{EMPTY_SLOT}\nNot sent: {BUSY}. Tried again for 1 "
                "device in 5 minutes."
            )
            for minute in range(30, 60, 5)
        ],
        (
            "Checked at Sun Dec 20, 2:00 PM EST, before the kickoff at Sun Dec 20, 4:05 PM EST: "
            f"{AGAIN}\n"
            f"{EMPTY_SLOT}\n"
            "Sent to 1 device."
        ),
        (
            "Checked at Sun Dec 20, 3:05 PM EST, before the kickoff at Sun Dec 20, 4:05 PM EST: "
            f"the {FOR_ONE}\n"
            f"{EMPTY_SLOT}\n"
            "Sent to 1 device."
        ),
    ]
    missed = [devices for tag, devices in harness.tagged() if tag.endswith("-missed")]
    # At noon, at the 11 tries to 12:55, and at the 13 from 1:00 to 2:00.
    assert missed.count(to(LAPTOP)) == 1 + 11 + 13
    assert missed.count(to(TABLET)) == 1
    assert owed_rows(store) == []


def test_what_a_device_is_owed_in_the_weeks_last_round_is_tried_until_its_last_kickoff(
    store: Store,
) -> None:
    store.save_device(PHONE, THURSDAY - timedelta(days=1))
    watched(THURSDAY - LEAD, THURSDAY, store)
    # The laptop turns notifications on after Sunday night's check, and its push service
    # cannot take a notification on Monday. The week ends with two Monday games.
    store.save_device(LAPTOP, SUNDAY_NIGHT)
    harness = Harness(MONDAY_EARLY - LEAD, MONDAY)
    harness.store = store
    harness.week_at = lambda _: DOUBLEHEADER
    harness.down = {LAPTOP.endpoint: MONDAY + timedelta(days=1)}

    lines = harness.run()

    checked = [line for line in lines if line.startswith("Checked")]
    # The empty slot is of use until the later game, so it is tried after the round's first
    # kickoff too, every 5 minutes until the later one: from 6:30 to 7:25, and 7:30 to 8:10.
    assert len(checked) == 12 + 9
    assert checked[11].endswith(f"Not sent: {BUSY}. Tried again for 1 device in 5 minutes.")
    assert checked[12].startswith(
        "Checked at Mon Dec 21, 7:30 PM EST, before the kickoff at Mon Dec 21, 8:15 PM EST: "
    )
    assert checked[-1] == (
        "Checked at Mon Dec 21, 8:10 PM EST, before the kickoff at Mon Dec 21, 8:15 PM EST: "
        f"{AGAIN}\n"
        f"{EMPTY_SLOT}\n"
        f"Not sent: {BUSY}. Not sent to 1 device before this kickoff."
    )
    assert owed_rows(store) == []


def test_with_no_try_left_before_the_weeks_last_kickoff_the_line_names_it(store: Store) -> None:
    laptop_owed_thursdays(store)
    # A watch started again at 8:11 PM on Monday, whose last round has a game at 8:13 too,
    # and the laptop's push service cannot take the empty slot it is owed.
    harness = Harness(MONDAY - timedelta(minutes=4), MONDAY + timedelta(minutes=30))
    harness.store = store
    harness.week_at = lambda _: WeekGames(
        2026,
        15,
        Schedule(
            [*SCHEDULE.games, Game(2026, 15, "CHI", "MIN", kickoff=MONDAY - timedelta(minutes=2))]
        ),
    )
    harness.down = {LAPTOP.endpoint: MONDAY + timedelta(days=1)}

    lines = harness.run()

    # The next try would come after the week's last kickoff, which the line does not name.
    checked = [line for line in lines if line.startswith("Checked")]
    assert checked == [
        (
            "Checked at Mon Dec 21, 8:11 PM EST, before the kickoff at Mon Dec 21, 8:13 PM EST: "
            f"{AGAIN}\n"
            f"{EMPTY_SLOT}\n"
            f"Not sent: {BUSY}. Not sent to 1 device before the week's last kickoff."
        )
    ]
    assert owed_rows(store) == []


def test_a_device_that_could_take_neither_the_rounds_nor_the_catch_up_gets_both_next(
    store: Store,
) -> None:
    store.save_device(PHONE, THURSDAY - timedelta(days=1))
    watched(THURSDAY - LEAD, THURSDAY, store)
    store.save_device(LAPTOP, FRIDAY)
    harness = Harness(NOON, SUNDAY)
    harness.store = store
    harness.down = {LAPTOP.endpoint: NOON + timedelta(minutes=1)}

    lines = harness.run()

    checked = [line for line in lines if line.startswith("Checked")]
    assert checked == [
        (
            "Checked at Sun Dec 20, 12:00 PM EST, before the kickoff at Sun Dec 20, 1:00 PM EST: "
            f"{QB_SLOT}\n"
            f"Sent to 1 of 2 devices. Not sent to 1: {BUSY}. Tried again for 1 device in 5 "
            "minutes.\n"
            f"{SINCE}\n"
            f"{EMPTY_SLOT}\n"
            f"Not sent: {BUSY}. Tried again for 1 device in 5 minutes."
        ),
        (
            "Checked at Sun Dec 20, 12:05 PM EST, before the kickoff at Sun Dec 20, 1:00 PM EST: "
            f"{AGAIN}\n"
            f"{QB_SLOT}\n"
            "Sent to 1 device.\n"
            f"A{AGAIN[1:]}\n"
            f"{EMPTY_SLOT}\n"
            "Sent to 1 device."
        ),
    ]
    assert harness.tagged() == [
        (SUNDAY_TAG, to(PHONE, LAPTOP)),
        ("lineup-2026-15-missed", to(LAPTOP)),
        (SUNDAY_TAG, to(LAPTOP)),
        ("lineup-2026-15-missed", to(LAPTOP)),
    ]
    assert kept_devices(store)[device_tag(2026, 15, device_name(LAPTOP.endpoint))] == NOON
    assert owed_rows(store) == []


def stopped_after_noon(store: Store) -> None:
    """A watch that finds at noon that the laptop's push service cannot take the round's
    notification, and is stopped at 12:02, as a deploy would stop it."""
    both_watched(store)
    first = Harness(NOON, NOON + timedelta(minutes=2))
    first.store = store
    first.down = {LAPTOP.endpoint: NOON + timedelta(minutes=1)}
    first.run()


def test_a_watch_started_again_sends_what_a_device_is_owed_to_it_alone(store: Store) -> None:
    stopped_after_noon(store)
    assert len(owed_rows(store)) == 1
    harness = Harness(NOON + timedelta(minutes=2), SUNDAY)
    harness.store = store

    lines = harness.run()

    assert lines[1] == (
        "Checked at Sun Dec 20, 12:02 PM EST, before the kickoff at Sun Dec 20, 1:00 PM EST: "
        f"{AGAIN}\n"
        f"{QB_SLOT}\n"
        "Sent to 1 device."
    )
    assert harness.tagged() == [(SUNDAY_TAG, to(LAPTOP))]
    assert owed_rows(store) == []


def test_a_watch_started_again_that_cannot_read_the_store_sends_what_is_owed_once_it_can(
    tmp_path: Path,
) -> None:
    path = tmp_path / FILE_NAME
    stopped_after_noon(Store(path))
    harness = Harness(NOON + timedelta(minutes=2), SUNDAY)
    harness.store = FlakyStore(path, reads=1)

    lines = harness.run()

    checked = [line for line in lines if line.startswith("Checked")]
    unread = f"Not sent: what was sent before cannot be read now ({UNUSABLE[:-1]})."
    # Until the store can be read, nothing goes, and every alert found waits.
    assert checked == [
        (
            "Checked at Sun Dec 20, 12:02 PM EST, before the kickoff at Sun Dec 20, 1:00 PM EST: "
            "the alerts with no game make a notification of their own, of use until the week's "
            "last kickoff at Mon Dec 21, 8:15 PM EST.\n"
            f"{EMPTY_SLOT}\n"
            f"{unread}\n"
            "2 lineup alerts before Sun 1:00 PM EST\n"
            "Main League, QB: Hurt Passer is listed Out.\n"
            "Main League, WR: Maybe Wideout is listed Questionable. His game kicks off Sun 8:20 PM "
            "EST.\n"
            "Not sent, since the notification before it was not.\n"
            "Tried again in 5 minutes."
        ),
        # Then what the laptop is owed goes to it alone, and nothing else, all of it sent.
        (
            "Checked at Sun Dec 20, 12:07 PM EST, before the kickoff at Sun Dec 20, 1:00 PM EST: "
            f"{AGAIN}\n"
            f"{QB_SLOT}\n"
            "Sent to 1 device."
        ),
    ]
    assert harness.tagged() == [(SUNDAY_TAG, to(LAPTOP))]


class AlertsUnkept(Store):
    """A store that keeps what devices are owed but cannot keep an alert, as one that fails
    after the first of what a check keeps would."""

    def save_sent(self, tag: str, now: datetime, *, replacing: str | None = None) -> None:
        if "-alert-" in tag:
            raise StoreError(UNUSABLE)
        super().save_sent(tag, now, replacing=replacing)


class OwedUnkept(Store):
    """A store that cannot keep what a device is owed, but would keep the rest."""

    def save_sent(self, tag: str, now: datetime, *, replacing: str | None = None) -> None:
        if "-owed-" in tag:
            raise StoreError(UNUSABLE)
        super().save_sent(tag, now, replacing=replacing)


@pytest.mark.parametrize(
    ("unkept", "down", "again"),
    [
        # The laptop takes it at 12:02, so the round's notification is all it gets.
        (AlertsUnkept, NOON + timedelta(minutes=1), []),
        # The laptop cannot take it at 12:02 either: owed it once, it gets it at 12:07.
        (AlertsUnkept, NOON + timedelta(minutes=3), [(SUNDAY_TAG, to(LAPTOP))]),
        # What the laptop is owed is kept before the alert, so with neither kept, the round
        # goes again, and is not lost to the laptop.
        (OwedUnkept, NOON + timedelta(minutes=1), []),
    ],
)
def test_a_watch_started_again_after_the_store_failed_sends_no_device_an_older_copy(
    tmp_path: Path, unkept: type[Store], down: datetime, again: list[tuple[str, tuple[str, ...]]]
) -> None:
    path = tmp_path / FILE_NAME
    both_watched(Store(path))
    first = Harness(NOON, NOON + timedelta(minutes=2))
    first.store = unkept(path)
    first.down = {LAPTOP.endpoint: NOON + timedelta(minutes=1)}
    noon = first.run()[1]
    assert noon.endswith(
        f"What was sent cannot be kept ({UNUSABLE[:-1]}), so the watch started again may send "
        "it again."
    )
    harness = Harness(NOON + timedelta(minutes=2), SUNDAY)
    harness.store = Store(path)
    harness.down = {LAPTOP.endpoint: down}

    harness.run()

    # What the store could not keep goes to every device again, as the line said, and the
    # laptop is sent nothing more of it than any device.
    assert harness.tagged() == [(SUNDAY_TAG, to(PHONE, LAPTOP)), *again]
    assert owed_rows(Store(path)) == []


class RoundsUnkept(Store):
    """A store that keeps the alerts and what devices are owed, but cannot keep a round, as
    one that fails after the alerts would."""

    def save_sent(self, tag: str, now: datetime, *, replacing: str | None = None) -> None:
        if "-round-" in tag:
            raise StoreError(UNUSABLE)
        super().save_sent(tag, now, replacing=replacing)


# Sunday's alerts with a game, at a check before which no round sent the WR's.
QB_AND_WR = (
    "2 lineup alerts before Sun 1:00 PM EST\n"
    "Main League, QB: Hurt Passer is listed Out.\n"
    "Main League, WR: Maybe Wideout is listed Questionable. His game kicks off Sun 8:20 PM "
    "EST."
)


@pytest.mark.parametrize(
    ("down", "copies"),
    [
        # The laptop takes the round at 12:02, which is all it was owed of it.
        (NOON + timedelta(minutes=1), []),
        # The laptop cannot take it at 12:02 either, and at 12:07 it gets all it is owed.
        (
            NOON + timedelta(minutes=3),
            [(SUNDAY_TAG, to(LAPTOP)), ("lineup-2026-15-missed", to(LAPTOP))],
        ),
    ],
)
def test_a_round_sent_anew_under_its_tag_holds_every_alert_the_first_held_still_found(
    tmp_path: Path, down: datetime, copies: list[tuple[str, tuple[str, ...]]]
) -> None:
    path = tmp_path / FILE_NAME
    Store(path).save_device(PHONE, THURSDAY - timedelta(days=1))
    Store(path).save_device(LAPTOP, THURSDAY - timedelta(days=1))
    # The week's first check is Sunday's. The laptop cannot take either of its
    # notifications, the round cannot be kept, and the watch is stopped at 12:02.
    first = Harness(NOON, NOON + timedelta(minutes=2))
    first.store = RoundsUnkept(path)
    first.down = {LAPTOP.endpoint: NOON + timedelta(minutes=1)}
    first.run()
    harness = Harness(NOON + timedelta(minutes=2), SUNDAY)
    harness.store = Store(path)
    harness.down = {LAPTOP.endpoint: down}

    harness.run()

    # Started again, it sends the round anew under the same tag, so on the phone it takes
    # the place of the first. The WR is kept as sent, so it would not be due again before
    # Sunday night, but the first held it, so this one holds it too, as the owner chose on
    # 2026-12-22, and the phone loses no line. The laptop is sent it once more only if it
    # could not take it. The empty slot goes once, in the catch-up that the store's failure
    # sends every device again.
    assert harness.tagged() == [
        (SUNDAY_TAG, to(PHONE, LAPTOP)),
        ("lineup-2026-15-missed", to(PHONE, LAPTOP)),
        *copies,
    ]
    shown = [f"{note.title}\n{note.body}" for note, _ in harness.sent if note.tag == SUNDAY_TAG]
    assert shown == [QB_AND_WR] * (1 + len(copies) // 2)
    assert owed_rows(Store(path)) == []


def test_a_round_that_starts_at_the_weeks_last_kickoff_sent_anew_holds_those_with_no_game(
    tmp_path: Path,
) -> None:
    path = tmp_path / FILE_NAME
    Store(path).save_device(PHONE, THURSDAY - timedelta(days=1))
    # The week's first check is Monday night's, where both kinds go together. The round
    # cannot be kept, and the watch is stopped at 7:17.
    out = player("Night End", "TE", 8.0, team="ARI", injury_status="Out")
    lineups = [("Main League", team_lineup([("RB", None), ("TE", out)]))]
    first = Harness(MONDAY - LEAD, MONDAY - LEAD + timedelta(minutes=2))
    first.store = RoundsUnkept(path)
    first.lineups = lineups
    first.run()
    harness = Harness(MONDAY - LEAD + timedelta(minutes=2), MONDAY)
    harness.store = Store(path)
    harness.lineups = lineups

    harness.run()

    # The empty slot is kept as sent, so it is not due again, but the first held it, so the
    # round sent anew under the same tag holds it too, and on the phone takes no line away.
    # The catch-up is the one the store's failure sends a device again.
    both = (
        "2 lineup alerts before Mon 8:15 PM EST\n"
        "Main League, RB: Nobody starts here.\n"
        "Main League, TE: Night End is listed Out."
    )
    monday = f"lineup-2026-15-{int(MONDAY.timestamp())}"
    shown = [(note.tag, f"{note.title}\n{note.body}") for note, _ in first.sent + harness.sent]
    assert shown == [(monday, both), (monday, both), ("lineup-2026-15-missed", EMPTY_SLOT)]


def test_a_catch_up_sent_anew_holds_every_alert_the_first_held_still_found(
    store: Store,
) -> None:
    store.save_device(PHONE, THURSDAY - timedelta(days=1))
    watched(THURSDAY - LEAD, THURSDAY, store)
    store.save_device(LAPTOP, FRIDAY)
    # As a watch leaves it whose store failed at noon after it kept the round, and before it
    # kept the empty TE slot as sent, or the laptop as having had the week's alerts with no
    # game: the TE slot had reached no device before the laptop's catch-up got it there, and
    # the phone is owed the round's notification.
    phone = device_name(PHONE.endpoint)
    te = (LEAGUE_ID, "TE", None, Problem.EMPTY)
    missed = "lineup-2026-15-missed"
    for tag in [
        in_tag(2026, 15, missed, EMPTY_RB),
        in_tag(2026, 15, missed, te),
        owed_tag(2026, 15, Owed(phone, SUNDAY_TAG, SUNDAY, SUNDAY, (QB,))),
        round_tag(2026, 15, SUNDAY),
    ]:
        store.save_sent(tag, NOON)
    harness = Harness(NOON + timedelta(minutes=2), SUNDAY)
    harness.store = store
    harness.lineups = [("Main League", REFILLED)]

    lines = harness.run()

    # The round is done with, so the TE slot is not sent as new before the late games. The
    # laptop's catch-up, sent anew under its tag, holds it still, so the laptop loses no line.
    assert lines[1] == (
        "Checked at Sun Dec 20, 12:02 PM EST, before the kickoff at Sun Dec 20, 1:00 PM EST: "
        f"the {FOR_ONE}\n"
        "2 lineup alerts for week 15\n"
        "Main League, RB: Nobody starts here.\n"
        "Main League, TE: Nobody starts here.\n"
        "Sent to 1 device.\n"
        f"A{AGAIN[1:]}\n"
        f"{QB_SLOT}\n"
        "Sent to 1 device."
    )
    assert harness.tagged() == [(missed, to(LAPTOP)), (SUNDAY_TAG, to(PHONE))]


def test_a_watch_started_again_sends_no_device_an_older_copy_of_the_alerts_with_no_game(
    tmp_path: Path,
) -> None:
    path = tmp_path / FILE_NAME
    Store(path).save_device(PHONE, THURSDAY - timedelta(days=1))
    Store(path).save_device(LAPTOP, THURSDAY - timedelta(days=1))
    # At Thursday's check the laptop cannot take either notification, no alert can be kept,
    # and the watch is stopped at 7:17.
    first = Harness(THURSDAY - LEAD, THURSDAY - LEAD + timedelta(minutes=2))
    first.store = AlertsUnkept(path)
    first.down = {LAPTOP.endpoint: THURSDAY - LEAD + timedelta(minutes=1)}
    first.run()
    harness = Harness(THURSDAY - LEAD + timedelta(minutes=2), THURSDAY)
    harness.store = Store(path)

    harness.run()

    # Started again, it sends both anew to every device, the empty slot under a tag of the
    # check at 7:17. The laptop has every alert it was owed, so it is not sent 7:15's copy.
    week = f"{THURSDAY_TAG}-week-{int((THURSDAY - LEAD + timedelta(minutes=2)).timestamp())}"
    assert harness.tagged() == [(week, to(PHONE, LAPTOP)), (THURSDAY_TAG, to(PHONE, LAPTOP))]
    assert owed_rows(Store(path)) == []


def test_a_watch_started_again_after_a_kickoff_sends_only_what_is_still_of_use(
    store: Store,
) -> None:
    store.save_device(PHONE, THURSDAY - timedelta(days=1))
    store.save_device(LAPTOP, THURSDAY - timedelta(days=1))
    # The laptop cannot take either of Thursday's notifications, and the watch is stopped
    # at 7:17, until Sunday morning.
    first = Harness(THURSDAY - LEAD, THURSDAY - LEAD + timedelta(minutes=2))
    first.store = store
    first.down = {LAPTOP.endpoint: THURSDAY}
    first.run()
    assert len(owed_rows(store)) == 2
    harness = Harness(NOON - timedelta(minutes=1), SUNDAY)
    harness.store = store

    lines = harness.run()

    # The empty slot is of use until Monday, so the laptop is sent it at once, alone, before
    # the round's check. Thursday's alerts with a game, though their players' games are still
    # to come, are of no more use as Thursday's, and are taken out.
    checked = [line for line in lines if line.startswith("Checked")]
    assert checked == [
        (
            "Checked at Sun Dec 20, 11:59 AM EST, before the kickoff at Sun Dec 20, 1:00 PM EST: "
            f"{AGAIN}\n"
            f"{EMPTY_SLOT}\n"
            "Sent to 1 device."
        ),
        (
            "Checked at Sun Dec 20, 12:00 PM EST, before the kickoff at Sun Dec 20, 1:00 PM EST: "
            f"{QB_SLOT}\n"
            "Sent to 2 devices."
        ),
    ]
    thursday = f"{THURSDAY_TAG}-week-{int((THURSDAY - LEAD).timestamp())}"
    assert harness.tagged() == [(thursday, to(LAPTOP)), (SUNDAY_TAG, to(PHONE, LAPTOP))]
    assert owed_rows(store) == []


def test_while_the_devices_cannot_be_read_what_a_device_is_owed_waits_for_the_next_try(
    tmp_path: Path,
) -> None:
    path = tmp_path / FILE_NAME
    both_watched(Store(path))
    flaky = FlakyStore(path)

    def unreadable() -> None:
        flaky.device_reads = 1

    harness = Harness(NOON, SUNDAY)
    harness.store = flaky
    # With the empty slot filled, no device can have missed an alert with no game.
    harness.lineups = [("Main League", RB_FILLED)]
    harness.down = {LAPTOP.endpoint: NOON + timedelta(minutes=1)}
    harness.events = [(NOON + timedelta(minutes=1), unreadable)]

    lines = harness.run()

    checked = [line for line in lines if line.startswith("Checked")]
    # What the laptop is owed is shown, as the round's own notifications are when the devices
    # cannot be read for them.
    assert checked[1:] == [
        (
            "Checked at Sun Dec 20, 12:05 PM EST, before the kickoff at Sun Dec 20, 1:00 PM EST: "
            f"{AGAIN}\n"
            f"{QB_SLOT}\n"
            f"Not sent: the devices cannot be read ({UNUSABLE[:-1]}). Tried again for 1 device in "
            "5 minutes."
        ),
        (
            "Checked at Sun Dec 20, 12:10 PM EST, before the kickoff at Sun Dec 20, 1:00 PM EST: "
            f"{AGAIN}\n"
            f"{QB_SLOT}\n"
            "Sent to 1 device."
        ),
    ]


def test_while_the_lineups_cannot_be_read_what_a_device_is_owed_waits_for_the_next_try(
    store: Store,
) -> None:
    both_watched(store)
    harness = Harness(NOON, SUNDAY)
    harness.store = store
    harness.down = {LAPTOP.endpoint: SUNDAY}

    def lineups(now: datetime) -> list[tuple[str, TeamLineup]]:
        if now in (NOON + timedelta(minutes=5), SUNDAY - timedelta(minutes=5)):
            raise SleeperError("Sleeper answered 503")
        return [("Main League", FIRST)]

    harness.lineups_at = lineups

    lines = harness.run()

    checked = [line for line in lines if line.startswith("Checked")]
    assert checked[1] == (
        "Checked at Sun Dec 20, 12:05 PM EST, before the kickoff at Sun Dec 20, 1:00 PM EST: "
        "the lineups cannot be read now (Sleeper answered 503). What 1 device is owed is tried "
        "again in 5 minutes."
    )
    assert checked[-1] == (
        "Checked at Sun Dec 20, 12:55 PM EST, before the kickoff at Sun Dec 20, 1:00 PM EST: "
        "the lineups cannot be read now (Sleeper answered 503). What 1 device is owed is not "
        "sent before this kickoff."
    )
    assert owed_rows(store) == []


def failing_at(moment: datetime) -> Callable[[datetime], list[tuple[str, TeamLineup]]]:
    """The lineups, which cannot be read at `moment`."""

    def lineups(now: datetime) -> list[tuple[str, TeamLineup]]:
        if now == moment:
            raise SleeperError("Sleeper answered 503")
        return [("Main League", FIRST)]

    return lineups


def test_while_the_lineups_cannot_be_read_at_a_last_try_the_line_says_what_is_owed_later(
    store: Store,
) -> None:
    store.save_device(PHONE, THURSDAY - timedelta(days=1))
    store.save_device(LAPTOP, THURSDAY - timedelta(days=1))
    harness = Harness(THURSDAY - LEAD, THURSDAY)
    harness.store = store
    harness.down = {LAPTOP.endpoint: SUNDAY}
    harness.lineups_at = failing_at(THURSDAY - timedelta(minutes=5))

    lines = harness.run()

    # The empty slot is tried again in 5 minutes, after the kickoff, and the alerts with a
    # game are of no more use, in one sentence, as both are the laptop's.
    checked = [line for line in lines if line.startswith("Checked")]
    assert checked[-2] == (
        "Checked at Thu Dec 17, 8:10 PM EST, before the kickoff at Thu Dec 17, 8:15 PM EST: "
        "the lineups cannot be read now (Sleeper answered 503). Of what 1 device is owed, part "
        "is tried again in 5 minutes, and part is not sent before this kickoff."
    )
    assert checked[-1].startswith(
        "Checked at Thu Dec 17, 8:15 PM EST, before the kickoff at Sun Dec 20, 1:00 PM EST: "
        f"{AGAIN}\n{EMPTY_SLOT}\n"
    )
    assert len(owed_rows(store)) == 1


def test_while_the_lineups_cannot_be_read_at_the_last_rounds_last_try_what_is_owed_waits(
    store: Store,
) -> None:
    store.save_device(PHONE, THURSDAY - timedelta(days=1))
    watched(THURSDAY - LEAD, THURSDAY, store)
    store.save_device(LAPTOP, SUNDAY_NIGHT)
    harness = Harness(MONDAY_EARLY - LEAD, MONDAY)
    harness.store = store
    harness.week_at = lambda _: DOUBLEHEADER
    harness.down = {LAPTOP.endpoint: MONDAY + timedelta(days=1)}
    harness.lineups_at = failing_at(MONDAY_EARLY - timedelta(minutes=5))

    lines = harness.run()

    # What the laptop is owed is of use until the later game, so it is tried after the
    # round's first kickoff, until the later one.
    checked = [line for line in lines if line.startswith("Checked")]
    assert checked[11] == (
        "Checked at Mon Dec 21, 7:25 PM EST, before the kickoff at Mon Dec 21, 7:30 PM EST: "
        "the lineups cannot be read now (Sleeper answered 503). What 1 device is owed is tried "
        "again in 5 minutes."
    )
    assert checked[-1] == (
        "Checked at Mon Dec 21, 8:10 PM EST, before the kickoff at Mon Dec 21, 8:15 PM EST: "
        f"{AGAIN}\n"
        f"{EMPTY_SLOT}\n"
        f"Not sent: {BUSY}. Not sent to 1 device before this kickoff."
    )
    assert owed_rows(store) == []


def laptop_owed_thursdays(store: Store) -> None:
    """The phone and the laptop, with notifications on since before the week, and a watch
    on Thursday, stopped after the kickoff's try, whose notifications the laptop's push
    service cannot take, so on Sunday the laptop is owed the empty slot."""
    store.save_device(PHONE, THURSDAY - timedelta(days=1))
    store.save_device(LAPTOP, THURSDAY - timedelta(days=1))
    first = Harness(THURSDAY - LEAD, THURSDAY)
    first.store = store
    first.down = {LAPTOP.endpoint: SUNDAY}
    first.run()


def test_a_round_whose_lineups_cannot_be_read_is_tried_with_what_a_device_is_owed(
    store: Store,
) -> None:
    laptop_owed_thursdays(store)
    harness = Harness(NOON, SUNDAY)
    harness.store = store
    harness.check_failures = [SleeperError("Sleeper answered 503")] * 3

    lines = harness.run()

    checked = [line for line in lines if line.startswith("Checked")]
    # What the laptop is owed is tried with the round, so the line says the round alone is.
    assert checked[:3] == [
        (
            f"Checked at Sun Dec 20, 12:{minute:02} PM EST, before the kickoff at Sun Dec 20, "
            "1:00 PM EST: the lineups cannot be read now (Sleeper answered 503). Tried again in "
            "5 minutes."
        )
        for minute in (0, 5, 10)
    ]
    # The fourth try sends the round's alerts, as the first would have, and the laptop's.
    assert checked[3] == (
        "Checked at Sun Dec 20, 12:15 PM EST, before the kickoff at Sun Dec 20, 1:00 PM EST: "
        f"{QB_SLOT}\n"
        "Sent to 2 devices.\n"
        f"A{AGAIN[1:]}\n"
        f"{EMPTY_SLOT}\n"
        "Sent to 1 device."
    )


def test_a_round_whose_devices_cannot_be_read_shows_what_is_owed_and_goes_once_they_can(
    tmp_path: Path,
) -> None:
    path = tmp_path / FILE_NAME
    laptop_owed_thursdays(Store(path))
    harness = Harness(NOON, SUNDAY)
    harness.store = FlakyStore(path, device_reads=3)

    lines = harness.run()

    checked = [line for line in lines if line.startswith("Checked")]
    unread = f"Not sent: the devices cannot be read ({UNUSABLE[:-1]})."
    assert checked[2] == (
        "Checked at Sun Dec 20, 12:10 PM EST, before the kickoff at Sun Dec 20, 1:00 PM EST: "
        f"{QB_SLOT}\n"
        f"{unread}\n"
        f"A{AGAIN[1:]}\n"
        f"{EMPTY_SLOT}\n"
        f"{unread} Tried again for 1 device in 5 minutes.\n"
        "Tried again in 5 minutes. A device that has not had the alerts with no game found "
        "earlier this week gets them at the next check."
    )
    # The fourth try reads them, and sends the round's alerts, as the first would have.
    assert checked[3] == (
        "Checked at Sun Dec 20, 12:15 PM EST, before the kickoff at Sun Dec 20, 1:00 PM EST: "
        f"{QB_SLOT}\n"
        "Sent to 2 devices.\n"
        f"A{AGAIN[1:]}\n"
        f"{EMPTY_SLOT}\n"
        "Sent to 1 device."
    )


def test_a_try_between_rounds_whose_devices_cannot_be_read_says_nothing_of_a_new_one(
    tmp_path: Path,
) -> None:
    path = tmp_path / FILE_NAME
    laptop_owed_thursdays(Store(path))
    # A watch started again on Friday, between rounds, cannot read the devices at first.
    harness = Harness(FRIDAY, FRIDAY + timedelta(minutes=10))
    harness.store = FlakyStore(path, device_reads=1)

    lines = harness.run()

    # A device turned on since would not be caught up at such a try, so the line says only
    # what comes of the laptop's copy.
    checked = [line for line in lines if line.startswith("Checked")]
    assert checked == [
        (
            "Checked at Fri Dec 18, 12:00 PM EST, before the kickoff at Sun Dec 20, 1:00 PM EST: "
            f"{AGAIN}\n"
            f"{EMPTY_SLOT}\n"
            f"Not sent: the devices cannot be read ({UNUSABLE[:-1]}). Tried again for 1 device "
            "in 5 minutes."
        ),
        (
            "Checked at Fri Dec 18, 12:05 PM EST, before the kickoff at Sun Dec 20, 1:00 PM EST: "
            f"{AGAIN}\n"
            f"{EMPTY_SLOT}\n"
            "Sent to 1 device."
        ),
    ]


@pytest.mark.parametrize(
    ("start", "lead", "times"),
    [
        # At 9 AM on Sunday, hours before the 1 PM round's check at noon.
        (eastern(20, 9), LEAD, ("9:00 AM", "in 5 minutes", "12:00 PM")),
        # With a lead of 2 minutes, at 12:56, so a try 5 minutes on would come after the 1 PM
        # kickoff, and the round's check, at 12:58, tries the laptop's copy first.
        (
            SUNDAY - timedelta(minutes=4),
            timedelta(minutes=2),
            ("12:56 PM", "at Sun Dec 20, 12:58 PM EST", "12:58 PM"),
        ),
    ],
)
def test_a_try_between_rounds_whose_lineups_cannot_be_read_says_nothing_of_the_round(
    store: Store, start: datetime, lead: timedelta, times: tuple[str, str, str]
) -> None:
    laptop_owed_thursdays(store)
    # A watch started again while the laptop is owed Thursday's empty slot, which cannot
    # read the lineups at first.
    harness = Harness(start, SUNDAY)
    harness.store = store
    harness.check_failures = [SleeperError("Sleeper answered 503")]

    lines = harness.run(lead)

    # The try is for the laptop's copy alone, so the line says nothing of the round, which
    # is not checked yet, and the round's check still comes.
    started, later, check = times
    checked = [line for line in lines if line.startswith("Checked")]
    assert checked[0] == (
        f"Checked at Sun Dec 20, {started} EST, before the kickoff at Sun Dec 20, 1:00 "
        "PM EST: the lineups cannot be read now (Sleeper answered 503). What 1 device is owed "
        f"is tried again {later}."
    )
    assert checked[-1].startswith(
        f"Checked at Sun Dec 20, {check} EST, before the kickoff at Sun Dec 20, 1:00 PM EST: "
        f"{QB_SLOT}\nSent to 2 devices."
    )
    assert owed_rows(store) == []


def test_while_a_device_is_owed_one_turned_on_gets_them_at_the_next_try_in_the_last_round(
    tmp_path: Path,
) -> None:
    path = tmp_path / FILE_NAME
    Store(path).save_device(PHONE, THURSDAY - timedelta(days=1))
    watched(THURSDAY - LEAD, THURSDAY, Store(path))
    Store(path).save_device(LAPTOP, SUNDAY_NIGHT)
    flaky = FlakyStore(path)

    def unreadable() -> None:
        flaky.device_reads = 1

    harness = Harness(MONDAY - LEAD, MONDAY)
    harness.store = flaky
    # At 7:15 the laptop cannot take its catch-up. The tablet turns notifications on at
    # 7:17, and at 7:20 the devices cannot be read.
    harness.down = {LAPTOP.endpoint: MONDAY - LEAD + timedelta(minutes=6)}
    harness.turned_on = [(MONDAY - LEAD + timedelta(minutes=2), TABLET)]
    harness.events = [(MONDAY - LEAD + timedelta(minutes=2), unreadable)]

    lines = harness.run()

    checked = [line for line in lines if line.startswith("Checked")]
    # So the round, done with, is tried again for the laptop, and with it the tablet.
    assert checked[1:] == [
        (
            "Checked at Mon Dec 21, 7:20 PM EST, before the kickoff at Mon Dec 21, 8:15 PM EST: "
            f"{AGAIN}\n"
            f"{EMPTY_SLOT}\n"
            f"Not sent: the devices cannot be read ({UNUSABLE[:-1]}). Tried again for 1 device in "
            "5 minutes. A device that has not had the alerts with no game found earlier this "
            "week gets them at the next check."
        ),
        (
            "Checked at Mon Dec 21, 7:25 PM EST, before the kickoff at Mon Dec 21, 8:15 PM EST: "
            f"the {FOR_ONE}\n"
            f"{EMPTY_SLOT}\n"
            "Sent to 1 device.\n"
            f"A{AGAIN[1:]}\n"
            f"{EMPTY_SLOT}\n"
            "Sent to 1 device."
        ),
    ]
    assert harness.tagged()[1:] == [
        ("lineup-2026-15-missed", to(TABLET)),
        ("lineup-2026-15-missed", to(LAPTOP)),
    ]


def test_while_the_devices_cannot_be_read_at_the_weeks_last_check_a_new_device_gets_nothing(
    tmp_path: Path,
) -> None:
    path = tmp_path / FILE_NAME
    Store(path).save_device(PHONE, THURSDAY - timedelta(days=1))
    watched(THURSDAY - LEAD, THURSDAY, Store(path))
    Store(path).save_device(LAPTOP, SUNDAY_NIGHT)
    harness = Harness(MONDAY - LEAD, MONDAY)
    harness.store = FlakyStore(path, device_reads=1)

    lines = harness.run()

    assert lines[1] == (
        "Checked at Mon Dec 21, 7:15 PM EST, before the kickoff at Mon Dec 21, 8:15 PM EST: "
        f"nothing to send. The devices cannot be read now ({UNUSABLE[:-1]}), so a device that "
        "has not had the alerts with no game found earlier this week does not get them, since "
        "no check is left this week."
    )


def test_while_the_devices_cannot_be_read_with_only_a_try_between_rounds_left_a_new_one_waits(
    tmp_path: Path,
) -> None:
    path = tmp_path / FILE_NAME
    laptop_owed_thursdays(Store(path))
    Store(path).save_device(TABLET, SUNDAY_NIGHT)
    # A watch started again at 7:26 PM on Monday, at the last try before the 7:30 kickoff
    # of the week's last round, cannot read the devices at first.
    harness = Harness(MONDAY_EARLY - timedelta(minutes=4), MONDAY + timedelta(minutes=30))
    harness.store = FlakyStore(path, device_reads=1)
    harness.week_at = lambda _: DOUBLEHEADER

    lines = harness.run()

    # The next try, for the laptop's copy, comes after the round's first kickoff, so it is a
    # try between rounds, which catches up no device turned on since, such as the tablet.
    checked = [line for line in lines if line.startswith("Checked")]
    assert checked == [
        (
            "Checked at Mon Dec 21, 7:26 PM EST, before the kickoff at Mon Dec 21, 7:30 PM EST: "
            f"{AGAIN}\n"
            f"{EMPTY_SLOT}\n"
            f"Not sent: the devices cannot be read ({UNUSABLE[:-1]}). Tried again for 1 device in "
            "5 minutes. A device that has not had the alerts with no game found earlier this "
            "week does not get them, since no check is left this week."
        ),
        (
            "Checked at Mon Dec 21, 7:31 PM EST, before the kickoff at Mon Dec 21, 8:15 PM EST: "
            f"{AGAIN}\n"
            f"{EMPTY_SLOT}\n"
            "Sent to 1 device."
        ),
    ]
    week = f"{THURSDAY_TAG}-week-{int((THURSDAY - LEAD).timestamp())}"
    assert harness.tagged() == [(week, to(LAPTOP))]


# Why each push service refuses a notification for good, as the line says it.
REFUSALS = [
    (400, "which could not read the request"),
    # This sender signs every request, so a 401 is a signature the push service would not
    # take, as the owner chose on 2026-12-22.
    (
        401,
        (
            "which refused the service's signature: if the key was replaced, turn notifications "
            "off and on again on that device"
        ),
    ),
    (
        403,
        (
            "which refused the service's key: if the key was replaced, turn notifications off "
            "and on again on that device"
        ),
    ),
    (413, "which found the notification too long"),
]
# What the line says of a device whose push service refused a notification for good.
REFUSED = "Not tried again for 1 device, since its push service refused it."


@pytest.mark.parametrize(("status", "why"), REFUSALS)
def test_a_device_whose_push_service_refuses_it_for_good_is_not_sent_it_again(
    store: Store, status: int, why: str
) -> None:
    both_watched(store)
    harness, services = pushed(NOON, SUNDAY, store)
    services.answers = {LAPTOP.endpoint: [httpx.Response(status)]}

    lines = harness.run()

    # Sending it again would get the same answer, so, as the owner chose on 2026-12-22, the
    # line says once why, and the laptop is owed nothing.
    checked = [line for line in lines if line.startswith("Checked")]
    assert checked == [
        (
            "Checked at Sun Dec 20, 12:00 PM EST, before the kickoff at Sun Dec 20, 1:00 PM EST: "
            f"{QB_SLOT}\n"
            f"Sent to 1 of 2 devices. Not sent to 1: its push service answered HTTP {status}, "
            f"{why}. {REFUSED}"
        )
    ]
    assert services.times(LAPTOP) == [NOON]
    assert owed_rows(store) == []


def test_a_device_whose_push_service_refused_the_alerts_with_no_game_is_not_caught_up(
    store: Store,
) -> None:
    store.save_device(PHONE, THURSDAY - timedelta(days=1))
    store.save_device(LAPTOP, THURSDAY - timedelta(days=1))
    harness, services = pushed(THURSDAY - LEAD, SUNDAY, store)
    # The laptop's push service refuses Thursday's empty slot, and takes the rest.
    services.answers = {LAPTOP.endpoint: [httpx.Response(400)]}

    lines = harness.run()

    checked = [line for line in lines if line.startswith("Checked")]
    assert checked[0] == (
        f"{ON_THEIR_OWN}"
        f"{EMPTY_SLOT}\n"
        "Sent to 1 of 2 devices. Not sent to 1: its push service answered HTTP 400, which could "
        f"not read the request. {REFUSED}\n"
        f"{WITH_A_GAME}"
        "Sent to 2 devices."
    )
    # A catch-up would get the same answer, so the laptop is kept as having had them, and
    # Sunday's check sends it the round's own alone.
    assert checked[1] == (
        "Checked at Sun Dec 20, 12:00 PM EST, before the kickoff at Sun Dec 20, 1:00 PM EST: "
        f"{QB_SLOT}\n"
        "Sent to 2 devices."
    )
    assert services.times(LAPTOP) == [THURSDAY - LEAD, THURSDAY - LEAD, NOON]
    assert kept_devices(store) == {
        device_tag(2026, 15, device_name(PHONE.endpoint)): THURSDAY - LEAD,
        device_tag(2026, 15, device_name(LAPTOP.endpoint)): THURSDAY - LEAD,
    }


@pytest.mark.parametrize(
    ("retry_after", "minutes", "ends"),
    [
        # In seconds: 15 minutes, which is a try's.
        ("900", 15, NOON + timedelta(minutes=15)),
        # A date 7 minutes and a half on, so not before the try at 12:10.
        ("Sun, 20 Dec 2026 17:07:30 GMT", 10, NOON + timedelta(minutes=7, seconds=30)),
    ],
)
def test_a_device_whose_push_service_asks_to_wait_is_sent_it_no_sooner(
    store: Store, retry_after: str, minutes: int, ends: datetime
) -> None:
    both_watched(store)
    harness, services = pushed(NOON, SUNDAY, store)
    services.answers = {LAPTOP.endpoint: [busy(retry_after)]}

    lines = harness.run()

    # As the owner chose on 2026-12-22: the laptop is owed it, and its next try waits.
    then = f"Sun Dec 20, 12:{minutes} PM EST"
    checked = [line for line in lines if line.startswith("Checked")]
    assert checked == [
        (
            "Checked at Sun Dec 20, 12:00 PM EST, before the kickoff at Sun Dec 20, 1:00 PM EST: "
            f"{QB_SLOT}\n"
            f"Sent to 1 of 2 devices. Not sent to 1: {SLOW_DOWN}. Tried again for 1 device at "
            f"{then}, as its push service asked."
        ),
        (
            f"Checked at {then}, before the kickoff at Sun Dec 20, 1:00 PM EST: {AGAIN}\n"
            f"{QB_SLOT}\n"
            "Sent to 1 device."
        ),
    ]
    assert f"Next check at {then}, before the kickoff at Sun Dec 20, 1:00 PM EST." in lines
    until = NOON + timedelta(minutes=minutes)
    assert services.times(LAPTOP) == [NOON, until]
    # Kept as the push service asked, to the second, not as the try the copy goes at: so a
    # watch started again sends it nothing sooner, and `digest --send` and the web app's test
    # hold it back no longer.
    laptop = device_name(LAPTOP.endpoint)
    assert store.sent_tags(WAITS) == [wait_tag(laptop, ends)]


# With no Retry-After, as RFC 8030 lets a push service answer, or with one of no time: the
# wait kept for the first is until the next try, and for the second, as asked, ends at once.
@pytest.mark.parametrize(
    ("retry_after", "ends"), [(None, NOON + timedelta(minutes=5)), ("0", NOON)]
)
def test_a_device_whose_push_service_takes_no_more_for_now_is_tried_at_the_next_try(
    store: Store, retry_after: str | None, ends: datetime
) -> None:
    both_watched(store)
    harness, services = pushed(NOON, SUNDAY, store)
    services.answers = {LAPTOP.endpoint: [busy(retry_after)]}

    lines = harness.run()

    checked = [line for line in lines if line.startswith("Checked")]
    assert checked[0].endswith(
        f"Not sent to 1: {SLOW_DOWN}. Tried again for 1 device in 5 minutes."
    )
    assert checked[1] == (
        "Checked at Sun Dec 20, 12:05 PM EST, before the kickoff at Sun Dec 20, 1:00 PM EST: "
        f"{AGAIN}\n"
        f"{QB_SLOT}\n"
        "Sent to 1 device."
    )
    assert services.times(LAPTOP) == [NOON, NOON + timedelta(minutes=5)]
    # With no Retry-After, the wait kept is until the next try, which a watch started again
    # before it keeps to too. One of no time ends as the push service answered, but the copy
    # waits for the next try all the same.
    laptop = device_name(LAPTOP.endpoint)
    assert store.sent_tags(WAITS) == [wait_tag(laptop, ends)]


# The web app's Send a test to the laptop while the wait its push service asked for at noon
# is on, and once it is over, before the watch's next try.
@pytest.mark.parametrize(
    ("at", "said", "times"),
    [
        (
            NOON + timedelta(seconds=30),
            "Not sent: its push service asked to wait, and the wait ends at Sun Dec 20, 12:01 PM "
            "EST.",
            [NOON, NOON + timedelta(minutes=5)],
        ),
        (
            NOON + timedelta(minutes=2),
            "Sent to 1 device.",
            [NOON, NOON + timedelta(minutes=2), NOON + timedelta(minutes=5)],
        ),
    ],
)
def test_a_test_sent_once_the_wait_its_push_service_asked_the_watch_for_ends_goes(
    store: Store, at: datetime, said: str, times: list[datetime]
) -> None:
    both_watched(store)
    harness, services = pushed(NOON, SUNDAY, store)
    # At noon the laptop's push service asks to wait a minute.
    services.answers = {LAPTOP.endpoint: [busy("60")]}
    tests: list[str] = []
    harness.asleep = [(at, sent_a_test(harness, services, LAPTOP, tests))]

    lines = harness.run()

    # The watch keeps the wait the push service asked for, to 12:01, so the test keeps to it
    # alone, and names its end: once it is over, the test goes. The watch's own copy waits
    # for its next try all the same, as the owner chose on 2026-12-22.
    checked = [line for line in lines if line.startswith("Checked")]
    assert checked == [
        (
            "Checked at Sun Dec 20, 12:00 PM EST, before the kickoff at Sun Dec 20, 1:00 PM EST: "
            f"{QB_SLOT}\n"
            f"Sent to 1 of 2 devices. Not sent to 1: {SLOW_DOWN}. Tried again for 1 device in 5 "
            "minutes."
        ),
        (
            "Checked at Sun Dec 20, 12:05 PM EST, before the kickoff at Sun Dec 20, 1:00 PM EST: "
            f"{AGAIN}\n"
            f"{QB_SLOT}\n"
            "Sent to 1 device."
        ),
    ]
    assert tests == [said]
    assert services.times(LAPTOP) == times
    laptop = device_name(LAPTOP.endpoint)
    assert store.sent_tags(WAITS) == [wait_tag(laptop, NOON + timedelta(minutes=1))]


def test_a_device_whose_push_service_asks_to_wait_holds_back_no_other_device(
    store: Store,
) -> None:
    both_watched(store)
    harness, services = pushed(NOON, SUNDAY, store)
    # At noon the phone's push service answers 503, and the laptop's asks to wait 15 minutes.
    services.answers = {PHONE.endpoint: [httpx.Response(503)], LAPTOP.endpoint: [busy("900")]}

    lines = harness.run()

    later = "at Sun Dec 20, 12:15 PM EST, as its push service asked."
    checked = [line for line in lines if line.startswith("Checked")]
    assert checked == [
        (
            "Checked at Sun Dec 20, 12:00 PM EST, before the kickoff at Sun Dec 20, 1:00 PM EST: "
            f"{QB_SLOT}\n"
            f"Not sent: its push service answered HTTP 503; {SLOW_DOWN}. Tried again for 1 "
            f"device in 5 minutes. Tried again for 1 device {later}"
        ),
        # The phone's try is not held back, and the line says when the laptop's is.
        (
            "Checked at Sun Dec 20, 12:05 PM EST, before the kickoff at Sun Dec 20, 1:00 PM EST: "
            f"{AGAIN}\n"
            f"{QB_SLOT}\n"
            f"Sent to 1 device. What 1 device is owed is tried again {later}"
        ),
        (
            "Checked at Sun Dec 20, 12:15 PM EST, before the kickoff at Sun Dec 20, 1:00 PM EST: "
            f"{AGAIN}\n"
            f"{QB_SLOT}\n"
            "Sent to 1 device."
        ),
    ]
    assert services.times(PHONE) == [NOON, NOON + timedelta(minutes=5)]
    assert services.times(LAPTOP) == [NOON, NOON + timedelta(minutes=15)]


def test_a_wait_counts_from_when_the_push_service_answered(store: Store) -> None:
    both_watched(store)
    harness, services = pushed(NOON, SUNDAY, store)
    # Each push service takes 30 seconds to answer, so the laptop's asks at 12:00:30 to wait
    # 5 minutes, and the send is over at 12:01.
    services.slow = timedelta(seconds=30)
    services.answers = {LAPTOP.endpoint: [busy("300")]}

    lines = harness.run()

    # So the try at 12:05 is too soon, and the laptop's copy waits for 12:10.
    checked = [line for line in lines if line.startswith("Checked")]
    assert checked[0].endswith(
        "Tried again for 1 device at Sun Dec 20, 12:10 PM EST, as its push service asked."
    )
    assert services.times(LAPTOP) == [
        NOON + timedelta(seconds=30),
        NOON + timedelta(minutes=10),
    ]


# With no Retry-After too, whose wait ends at the next try.
@pytest.mark.parametrize(
    ("retry_after", "said", "minutes"),
    [
        ("900", "at Sun Dec 20, 12:15 PM EST, as its push service asked.", 15),
        (None, "in 5 minutes.", 5),
    ],
)
def test_with_a_clock_that_reads_parts_of_a_second_a_wait_ends_at_the_try_it_names(
    store: Store, retry_after: str | None, said: str, minutes: int
) -> None:
    both_watched(store)
    # As the real clock does: the noon check is a quarter of a second past noon.
    start = NOON + timedelta(milliseconds=250)
    harness, services = pushed(start, SUNDAY, store)
    services.answers = {LAPTOP.endpoint: [busy(retry_after)]}

    lines = harness.run()

    # The wait ends on a whole second, as the store keeps it, so the try it names comes then,
    # and the laptop is not held back again at a try a second before it.
    until = NOON + timedelta(minutes=minutes, seconds=1)
    checked = [line for line in lines if line.startswith("Checked")]
    assert checked[0].endswith(f"Not sent to 1: {SLOW_DOWN}. Tried again for 1 device {said}")
    assert checked[1:] == [
        (
            f"Checked at Sun Dec 20, 12:{minutes:02} PM EST, before the kickoff at Sun Dec 20, "
            f"1:00 PM EST: {AGAIN}\n"
            f"{QB_SLOT}\n"
            "Sent to 1 device."
        ),
    ]
    assert services.times(LAPTOP) == [start, until]
    assert store.sent_tags(WAITS) == [wait_tag(device_name(LAPTOP.endpoint), until)]


def test_with_a_clock_that_reads_parts_of_a_second_a_device_that_failed_is_tried_with_one_waiting(
    store: Store,
) -> None:
    both_watched(store)
    start = NOON + timedelta(milliseconds=250)
    harness, services = pushed(start, SUNDAY, store)
    # The phone's push service fails, and the laptop's asks to wait, for no time.
    services.answers = {PHONE.endpoint: [httpx.Response(500)], LAPTOP.endpoint: [busy()]}

    lines = harness.run()

    # The phone is tried at the next try, on a whole second, as the laptop's wait ends: at one
    # try for both, not at two a second apart.
    again = NOON + timedelta(minutes=5, seconds=1)
    checked = [line for line in lines if line.startswith("Checked")]
    assert checked[0].endswith(
        f"Not sent: its push service answered HTTP 500; {SLOW_DOWN}. Tried again for 2 devices "
        "in 5 minutes."
    )
    assert checked[1:] == [
        (
            "Checked at Sun Dec 20, 12:05 PM EST, before the kickoff at Sun Dec 20, 1:00 PM EST: "
            "again, for 2 devices whose push services could not take it:\n"
            f"{QB_SLOT}\n"
            "Sent to 2 devices."
        ),
    ]
    assert services.times(PHONE) == services.times(LAPTOP) == [start, again]


def test_a_wait_the_digest_watch_kept_that_ends_by_the_next_try_is_not_said_to_be_asked_for(
    store: Store,
) -> None:
    both_watched(store)
    # As the real clock does: the noon check is a quarter of a second past noon, in the same
    # second as the digest watch's try, whose push service for the laptop answered a 429
    # that asks for no time. It keeps a wait until its next try, a second past 12:05.
    start = NOON + timedelta(milliseconds=250)
    store.save_sent(wait_tag(device_name(LAPTOP.endpoint), NOON + timedelta(seconds=301)), start)
    harness, services = pushed(start, SUNDAY, store)

    lines = harness.run()

    # The laptop is tried at the minute after it ends, the time the line names, and the line
    # does not say its push service asked for it: the wait ends by this watch's next try.
    checked = [line for line in lines if line.startswith("Checked")]
    assert checked[0].endswith(
        "Sent to 1 device. Held back from 1 device until Sun Dec 20, 12:06 PM EST."
    )
    assert services.times(LAPTOP) == [NOON + timedelta(minutes=6)]


def test_a_device_whose_push_service_asks_to_wait_past_the_kickoff_is_not_sent_it(
    store: Store,
) -> None:
    both_watched(store)
    harness, services = pushed(NOON, SUNDAY, store)
    services.answers = {LAPTOP.endpoint: [busy("3600")]}

    lines = harness.run()

    checked = [line for line in lines if line.startswith("Checked")]
    assert checked == [
        (
            "Checked at Sun Dec 20, 12:00 PM EST, before the kickoff at Sun Dec 20, 1:00 PM EST: "
            f"{QB_SLOT}\n"
            f"Sent to 1 of 2 devices. Not sent to 1: {SLOW_DOWN}. Not sent to 1 device, since its "
            "push service asked to wait past this kickoff."
        )
    ]
    assert services.times(LAPTOP) == [NOON]
    assert owed_rows(store) == []


# What the line says of a device whose push service asked to wait past what it is owed is
# of use for.
PAST_THE_KICKOFF = "Not sent to 1 device, since its push service asked to wait past this kickoff."


# A Sunday whose 1:00 round holds a game at 1:50 too, so the round of the 2:10 game is
# checked at 1:10, before that kickoff; and a starter ruled out in the 2:10 game.
OVERLAPPING = WeekGames(
    2026,
    15,
    Schedule(
        [
            Game(2026, 15, "LAC", "LV", kickoff=SUNDAY),
            Game(2026, 15, "BUF", "MIA", kickoff=SUNDAY + timedelta(minutes=50)),
            Game(2026, 15, "KC", "DAL", kickoff=SUNDAY + timedelta(minutes=70)),
        ]
    ),
)
OUT_AT_2_10 = team_lineup(
    [("QB", player("Hurt Passer", "QB", 20.0, team="KC", injury_status="Out"))]
)


@pytest.mark.parametrize(
    ("wait", "fate", "after"),
    [
        # Past the 2:10 kickoff, so it is not sent again.
        ("3600", PAST_THE_KICKOFF, []),
        # To 1:35, before the 1:50 kickoff of the round before, when it is sent at a try of
        # its own round.
        (
            "1200",
            "Tried again for 1 device at Sun Dec 20, 1:35 PM EST, as its push service asked.",
            [
                "Checked at Sun Dec 20, 1:35 PM EST, before the kickoff at Sun Dec 20, 2:10 PM "
                f"EST: {AGAIN}\n1 lineup alert before Sun 2:10 PM EST\nMain League, QB: Hurt "
                "Passer is listed Out.\nSent to 1 device."
            ],
        ),
    ],
)
def test_what_a_round_owes_is_tried_as_its_own_while_a_round_before_has_a_kickoff_to_come(
    store: Store, wait: str, fate: str, after: list[str]
) -> None:
    store.save_device(PHONE, THURSDAY)
    store.save_device(LAPTOP, THURSDAY)
    harness, services = pushed(NOON, SUNDAY + timedelta(hours=2), store)
    harness.week_at = lambda _: OVERLAPPING
    harness.lineups = [("Main League", OUT_AT_2_10)]
    # The laptop's push service cannot take the 2:10 round's notification at its check, and
    # at the next try asks the watch to wait.
    services.answers = {LAPTOP.endpoint: [httpx.Response(201), httpx.Response(500), busy(wait)]}

    lines = harness.run()

    # Each try for it is of its round, so the line names its kickoff, not the 1:50 one to
    # come first, and says what comes of it before that kickoff.
    checked = [line for line in lines if line.startswith("Checked")]
    assert checked[2:] == [
        (
            "Checked at Sun Dec 20, 1:15 PM EST, before the kickoff at Sun Dec 20, 2:10 PM EST: "
            f"{AGAIN}\n"
            "1 lineup alert before Sun 2:10 PM EST\n"
            "Main League, QB: Hurt Passer is listed Out.\n"
            f"Not sent: {SLOW_DOWN}. {fate}"
        ),
        *after,
    ]
    assert owed_rows(store) == []


# What the line says of a device whose push service asked, at Thursday's check, to wait
# until after the round's kickoff, for the alerts with no game, tried then, between rounds,
# and the alerts with a game.
AFTER_THE_KICKOFF = (
    "Tried again for 1 device at Thu Dec 17, 9:15 PM EST, as its push service asked."
)
# When that is.
THURSDAY_9_15 = THURSDAY + timedelta(hours=1)
THURSDAY_7_30 = "Tried again for 1 device at Thu Dec 17, 7:30 PM EST, as its push service asked."


def test_a_notification_held_back_past_its_kickoff_is_not_sent(store: Store) -> None:
    store.save_device(PHONE, THURSDAY - timedelta(days=1))
    store.save_device(LAPTOP, THURSDAY - timedelta(days=1))
    harness, services = pushed(THURSDAY - LEAD, SUNDAY, store)
    # Of the empty slot the laptop's push service asks for 2 hours, past the kickoff.
    services.answers = {LAPTOP.endpoint: [busy("7200")]}

    lines = harness.run()

    # As the owner chose on 2026-12-23, the round's alerts with a game are not sent to the
    # laptop before its wait ends, after their kickoff, so it does not get them, and the line
    # says why. The empty slot goes at 9:15, between rounds, and Sunday's new alert at noon.
    checked = [line for line in lines if line.startswith("Checked")]
    assert checked[0] == (
        f"{ON_THEIR_OWN}"
        f"{EMPTY_SLOT}\n"
        f"Sent to 1 of 2 devices. Not sent to 1: {SLOW_DOWN}. {AFTER_THE_KICKOFF}\n"
        f"{WITH_A_GAME}"
        f"Sent to 1 device. {PAST_THE_KICKOFF}"
    )
    start = THURSDAY - LEAD
    assert services.times(LAPTOP) == [start, THURSDAY_9_15, NOON]
    assert services.times(PHONE) == [start, start, NOON]
    assert owed_rows(store) == []


def test_a_wait_asked_of_a_copy_is_kept_in_place_of_the_one_before(store: Store) -> None:
    store.save_device(PHONE, THURSDAY - timedelta(days=1))
    store.save_device(LAPTOP, THURSDAY - timedelta(days=1))
    harness, services = pushed(THURSDAY - LEAD, SUNDAY, store)
    # Of the empty slot the laptop's push service asks for 15 minutes, and at 7:30, of its
    # copy, for 2 hours, past the kickoff.
    services.answers = {LAPTOP.endpoint: [busy("900"), busy("7200")]}

    lines = harness.run()

    # So the copy of the alerts with a game, held back at 7:15, is held back at 7:30 too, and
    # does not reach the laptop: its push service asked to wait past the kickoff.
    checked = [line for line in lines if line.startswith("Checked")]
    assert checked[1] == (
        "Checked at Thu Dec 17, 7:30 PM EST, before the kickoff at Thu Dec 17, 8:15 PM EST: "
        f"{AGAIN}\n"
        f"{EMPTY_SLOT}\n"
        "Not sent: its push service answered HTTP 429, which is taking no more notifications for "
        "now. Tried again for 1 device at Thu Dec 17, 9:30 PM EST, as its push service asked. "
        "What 1 device is owed is not sent, since its push service asked to wait past this "
        "kickoff."
    )
    start = THURSDAY - LEAD
    later = start + timedelta(minutes=15)
    assert services.times(LAPTOP) == [start, later, later + timedelta(hours=2), NOON]
    # The store keeps the latest alone, as the owner chose on 2026-12-22, so a watch started
    # again, and the digest watch, keep to it too.
    laptop = device_name(LAPTOP.endpoint)
    assert store.sent_tags(WAITS) == [wait_tag(laptop, later + timedelta(hours=2))]


def test_a_watch_started_again_keeps_to_the_wait_and_sends_what_it_held_back(
    store: Store,
) -> None:
    store.save_device(PHONE, THURSDAY - timedelta(days=1))
    store.save_device(LAPTOP, THURSDAY - timedelta(days=1))
    start = THURSDAY - LEAD
    # Of the empty slot the laptop's push service asks for 15 minutes, so the alerts with a
    # game are held back from it, and the watch is stopped at 7:17.
    first, services = pushed(start, start + timedelta(minutes=2), store)
    services.answers = {LAPTOP.endpoint: [busy("900")]}
    first.run()
    harness, again = pushed(start + timedelta(minutes=5), THURSDAY, store)

    lines = harness.run()

    # Started again at 7:20, it keeps to 7:30, and then sends the laptop both.
    checked = [line for line in lines if line.startswith("Checked")]
    assert checked == [
        (
            "Checked at Thu Dec 17, 7:20 PM EST, before the kickoff at Thu Dec 17, 8:15 PM EST: "
            "nothing to send. What 1 device is owed is tried again at Thu Dec 17, 7:30 PM EST, as "
            "its push service asked."
        ),
        (
            "Checked at Thu Dec 17, 7:30 PM EST, before the kickoff at Thu Dec 17, 8:15 PM EST: "
            f"{AGAIN}\n"
            f"{WITH_A_GAME}"
            "Sent to 1 device.\n"
            f"A{AGAIN[1:]}\n"
            f"{EMPTY_SLOT}\n"
            "Sent to 1 device."
        ),
    ]
    assert services.times(LAPTOP) == [start]
    assert again.times(LAPTOP) == [start + timedelta(minutes=15)] * 2


@pytest.mark.parametrize(
    "retry_after",
    [
        # A thousand days, which is taken as a week, past the week's last kickoff.
        "86400000",
        # Until the week's last kickoff, after which it is of no use.
        str(int((MONDAY - THURSDAY + LEAD).total_seconds())),
    ],
)
def test_a_device_whose_push_service_asks_to_wait_past_the_week_is_sent_nothing_more(
    store: Store, retry_after: str
) -> None:
    store.save_device(PHONE, THURSDAY - timedelta(days=1))
    store.save_device(LAPTOP, THURSDAY - timedelta(days=1))
    harness, services = pushed(THURSDAY - LEAD, SUNDAY, store)
    services.answers = {LAPTOP.endpoint: [busy(retry_after)]}

    lines = harness.run()

    checked = [line for line in lines if line.startswith("Checked")]
    assert checked[0] == (
        f"{ON_THEIR_OWN}"
        f"{EMPTY_SLOT}\n"
        f"Sent to 1 of 2 devices. Not sent to 1: {SLOW_DOWN}. Not sent to 1 device, since its "
        "push service asked to wait past the week's last kickoff.\n"
        f"{WITH_A_GAME}"
        f"Sent to 1 device. {PAST_THE_KICKOFF}"
    )
    # Nothing goes to it for the rest of the week, as the owner chose on 2026-12-23: not
    # Sunday's new alert either.
    assert checked[1] == (
        "Checked at Sun Dec 20, 12:00 PM EST, before the kickoff at Sun Dec 20, 1:00 PM EST: "
        f"{QB_SLOT}\n"
        f"Sent to 1 device. {PAST_THE_KICKOFF}"
    )
    assert services.times(LAPTOP) == [THURSDAY - LEAD]
    assert owed_rows(store) == []


def test_while_the_lineups_cannot_be_read_the_line_says_when_a_device_asked_to_wait_is_tried(
    store: Store,
) -> None:
    store.save_device(PHONE, THURSDAY - timedelta(days=1))
    store.save_device(LAPTOP, THURSDAY - timedelta(days=1))
    # On Thursday the laptop's push service asks, of the empty slot, to wait 3 days, to 7:15
    # on Sunday evening.
    first, services = pushed(THURSDAY - LEAD, THURSDAY, store)
    services.answers = {LAPTOP.endpoint: [busy("259200")]}
    first.run()
    harness, again = pushed(NOON, SUNDAY_NIGHT, store)
    harness.check_failures = [SleeperError("Sleeper answered 503")]

    lines = harness.run()

    # The round is tried again in 5 minutes, and what the laptop is owed later.
    later = "at Sun Dec 20, 7:15 PM EST, as its push service asked."
    checked = [line for line in lines if line.startswith("Checked")]
    assert checked[:2] == [
        (
            "Checked at Sun Dec 20, 12:00 PM EST, before the kickoff at Sun Dec 20, 1:00 PM EST: "
            "the lineups cannot be read now (Sleeper answered 503). Tried again in 5 minutes. "
            f"What 1 device is owed is tried again {later}"
        ),
        # The round's new alert is not sent to the laptop either, since its wait ends after
        # the kickoff.
        (
            "Checked at Sun Dec 20, 12:05 PM EST, before the kickoff at Sun Dec 20, 1:00 PM EST: "
            f"{QB_SLOT}\n"
            f"Sent to 1 device. {PAST_THE_KICKOFF} What 1 device is owed is tried again {later}"
        ),
    ]
    # Then, at 7:15, a try for it alone, before the Sunday night round's check.
    assert checked[-2:] == [
        (
            "Checked at Sun Dec 20, 7:15 PM EST, before the kickoff at Sun Dec 20, 8:20 PM EST: "
            f"{AGAIN}\n"
            f"{EMPTY_SLOT}\n"
            "Sent to 1 device."
        ),
        (
            "Checked at Sun Dec 20, 7:20 PM EST, before the kickoff at Sun Dec 20, 8:20 PM EST: "
            "1 lineup alert before Sun 8:20 PM EST\n"
            "Main League, WR: Maybe Wideout is listed Questionable.\n"
            "Sent to 2 devices."
        ),
    ]
    sunday_night = SUNDAY_NIGHT - LEAD
    assert again.times(LAPTOP) == [sunday_night - timedelta(minutes=5), sunday_night]


# A watch started again at 11:52 on Sunday, off the 5-minute steps of the 1 PM round's tries,
# as a deploy may start it.
ELEVEN_52 = NOON - timedelta(minutes=8)
TWELVE_02 = NOON + timedelta(minutes=2)
# What the line says of the laptop's copy once its push service asked, at 11:52, to wait 9
# minutes, to 12:01, rounded up to the try at 12:02.
AT_12_02 = "at Sun Dec 20, 12:02 PM EST, as its push service asked."
# What a later line says of it, before 12:02 and less than a try before it: the time alone,
# as a wait that ends by the next try may be one a 429 that asked for no time asked for.
THEN_AT_12_02 = "at Sun Dec 20, 12:02 PM EST."
# The try at 11:52, for the laptop's copy alone, whose push service asks that.
ASKED_AT_11_52 = (
    "Checked at Sun Dec 20, 11:52 AM EST, before the kickoff at Sun Dec 20, 1:00 PM EST: "
    f"{AGAIN}\n"
    f"{EMPTY_SLOT}\n"
    f"Not sent: {SLOW_DOWN}. Tried again for 1 device {AT_12_02}"
)
# The try at 12:02 that sends it.
COPY_AT_12_02 = (
    "Checked at Sun Dec 20, 12:02 PM EST, before the kickoff at Sun Dec 20, 1:00 PM EST: "
    f"{AGAIN}\n"
    f"{EMPTY_SLOT}\n"
    "Sent to 1 device."
)


@pytest.mark.parametrize(
    ("readable", "after", "times"),
    [
        # The round's check at noon comes first: it sends the laptop nothing, not the round's
        # new alert either, as the owner chose on 2026-12-23, and both go at 12:02, not 5
        # minutes after the check.
        (
            True,
            [
                (
                    "Checked at Sun Dec 20, 12:00 PM EST, before the kickoff at Sun Dec 20, 1:00 "
                    f"PM EST: {QB_SLOT}\n"
                    "Sent to 1 device. Held back from 1 device until Sun Dec 20, 12:02 PM EST. "
                    f"What 1 device is owed is tried again {THEN_AT_12_02}"
                ),
                f"{COPY_AT_12_02}\nA{AGAIN[1:]}\n{QB_SLOT}\nSent to 1 device.",
            ],
            [ELEVEN_52, TWELVE_02, TWELVE_02],
        ),
        # With the lineups unread at noon, the copy goes at 12:02 all the same, and the round
        # at its try at 12:05.
        (
            False,
            [
                (
                    "Checked at Sun Dec 20, 12:00 PM EST, before the kickoff at Sun Dec 20, 1:00 "
                    "PM EST: the lineups cannot be read now (Sleeper answered 503). Tried again in "
                    f"5 minutes. What 1 device is owed is tried again {THEN_AT_12_02}"
                ),
                COPY_AT_12_02,
                (
                    "Checked at Sun Dec 20, 12:05 PM EST, before the kickoff at Sun Dec 20, 1:00 "
                    f"PM EST: {QB_SLOT}\n"
                    "Sent to 2 devices."
                ),
            ],
            [ELEVEN_52, TWELVE_02, NOON + timedelta(minutes=5)],
        ),
    ],
)
def test_a_wait_that_ends_after_a_rounds_check_is_not_put_off_by_it(
    store: Store, readable: bool, after: list[str], times: list[datetime]
) -> None:
    laptop_owed_thursdays(store)
    harness, services = pushed(ELEVEN_52, SUNDAY, store)
    services.answers = {LAPTOP.endpoint: [busy("540")]}
    if not readable:
        harness.lineups_at = failing_at(NOON)

    lines = harness.run()

    # Each line names the time the copy is tried.
    checked = [line for line in lines if line.startswith("Checked")]
    assert checked == [ASKED_AT_11_52, *after]
    assert services.times(LAPTOP) == times
    assert owed_rows(store) == []


def test_a_wait_that_ends_before_a_rounds_check_holds_back_nothing_at_it(store: Store) -> None:
    laptop_owed_thursdays(store)
    harness, services = pushed(ELEVEN_52, SUNDAY, store)
    # At 11:52 the laptop's push service asks to wait 7 minutes, to 11:59, so its copy is
    # tried at 12:02.
    services.answers = {LAPTOP.endpoint: [busy("420")]}

    lines = harness.run()

    # The wait is over by the round's check at noon, so the check sends the laptop the
    # round's alert and its copy, as the owner chose on 2026-12-23 that what a device is owed
    # goes once its wait ends, and holds back nothing to the try at 12:02.
    checked = [line for line in lines if line.startswith("Checked")]
    assert checked == [
        ASKED_AT_11_52,
        (
            "Checked at Sun Dec 20, 12:00 PM EST, before the kickoff at Sun Dec 20, 1:00 PM EST: "
            f"{QB_SLOT}\n"
            "Sent to 2 devices.\n"
            f"A{AGAIN[1:]}\n"
            f"{EMPTY_SLOT}\n"
            "Sent to 1 device."
        ),
    ]
    assert services.times(LAPTOP) == [ELEVEN_52, NOON, NOON]
    assert owed_rows(store) == []


@pytest.mark.parametrize(
    ("answers", "fated", "sent", "times"),
    [
        # The laptop's push service fails at 11:52 and 11:57, and the round's check at noon,
        # 3 minutes after the second, tries it.
        (
            {LAPTOP.endpoint: [httpx.Response(500)] * 2},
            (
                "Checked at Sun Dec 20, 11:57 AM EST, before the kickoff at Sun Dec 20, 1:00 PM "
                f"EST: {AGAIN}\n"
                f"{EMPTY_SLOT}\n"
                "Not sent: its push service answered HTTP 500. Tried again for 1 device at Sun "
                "Dec 20, 12:00 PM EST."
            ),
            (
                "Checked at Sun Dec 20, 12:00 PM EST, before the kickoff at Sun Dec 20, 1:00 PM "
                f"EST: {QB_SLOT}\n"
                "Sent to 2 devices.\n"
                f"A{AGAIN[1:]}\n"
                f"{EMPTY_SLOT}\n"
                "Sent to 1 device."
            ),
            {LAPTOP: [ELEVEN_52, NOON - timedelta(minutes=3), NOON, NOON]},
        ),
        # At noon the phone's push service fails, while the laptop's asked to wait to 12:01,
        # tried at 12:02, whose try is the phone's next too. The round's alert is held back
        # from the laptop until then, and goes to both at 12:02.
        (
            {LAPTOP.endpoint: [busy("540")], PHONE.endpoint: [httpx.Response(500)]},
            (
                "Checked at Sun Dec 20, 12:00 PM EST, before the kickoff at Sun Dec 20, 1:00 PM "
                f"EST: {QB_SLOT}\n"
                "Not sent: its push service answered HTTP 500. Tried again for 1 device at Sun "
                "Dec 20, 12:02 PM EST. Held back from 1 device until Sun Dec 20, 12:02 PM EST. "
                f"What 1 device is owed is tried again {THEN_AT_12_02}"
            ),
            (
                "Checked at Sun Dec 20, 12:02 PM EST, before the kickoff at Sun Dec 20, 1:00 PM "
                f"EST: {AGAIN}\n"
                f"{EMPTY_SLOT}\n"
                "Sent to 1 device.\n"
                "Again, for 2 devices whose push services could not take it:\n"
                f"{QB_SLOT}\n"
                "Sent to 2 devices."
            ),
            {LAPTOP: [ELEVEN_52, TWELVE_02, TWELVE_02], PHONE: [NOON, TWELVE_02]},
        ),
    ],
)
def test_a_device_not_asked_to_wait_is_said_to_be_tried_at_the_next_try_however_soon(
    store: Store,
    answers: dict[str, list[httpx.Response]],
    fated: str,
    sent: str,
    times: dict[Subscription, list[datetime]],
) -> None:
    laptop_owed_thursdays(store)
    harness, services = pushed(ELEVEN_52, SUNDAY, store)
    services.answers = answers

    lines = harness.run()

    # The line names the next try when it comes sooner than 5 minutes on, and the copy goes
    # then.
    checked = [line for line in lines if line.startswith("Checked")]
    assert checked[-2:] == [fated, sent]
    for device, moments in times.items():
        assert services.times(device) == moments
    assert owed_rows(store) == []


def test_a_wait_holds_into_the_next_week(store: Store) -> None:
    store.save_device(PHONE, THURSDAY - timedelta(days=1))
    watched(THURSDAY - LEAD, THURSDAY, store)
    store.save_device(LAPTOP, SUNDAY_NIGHT)
    harness, services = pushed(MONDAY - LEAD, eastern(24, 12, 30), store)
    this_week = WeekGames(2026, 15, SCHEDULE)
    next_week = WeekGames(
        2026, 16, Schedule([*SCHEDULE.games, Game(2026, 16, "NYG", "SEA", kickoff=eastern(24, 13))])
    )
    harness.week_at = lambda now: this_week if now < eastern(22, 12) else next_week
    # On Monday the laptop's push service asks, of its catch-up, to wait a week.
    services.answers = {LAPTOP.endpoint: [busy("604800")]}

    lines = harness.run()

    checked = [line for line in lines if line.startswith("Checked")]
    assert checked[0].endswith(f"Not sent: {SLOW_DOWN}. {PAST_THE_KICKOFF}")
    # The wait is kept for every week, so week 16's alerts are not sent to the laptop either,
    # as the owner chose on 2026-12-23, since the wait ends after the week's last kickoff.
    assert checked[-1] == (
        "Checked at Thu Dec 24, 12:00 PM EST, before the kickoff at Thu Dec 24, 1:00 PM EST: "
        "the alerts with no game make a notification of their own, of use until the week's last "
        "kickoff at Fri Dec 25, 1:00 PM EST.\n"
        "1 lineup alert for week 16\n"
        "Main League, RB: Nobody starts here.\n"
        "Sent to 1 device. Not sent to 1 device, since its push service asked to wait past the "
        "week's last kickoff.\n"
        "2 lineup alerts before Thu 1:00 PM EST\n"
        "Main League, QB: Hurt Passer is listed Out. His game kicks off Fri 1:00 PM EST.\n"
        "Main League, WR: Maybe Wideout is listed Questionable.\n"
        f"Sent to 1 device. {PAST_THE_KICKOFF}"
    )
    assert services.times(LAPTOP) == [MONDAY - LEAD]
    laptop = device_name(LAPTOP.endpoint)
    assert store.sent_tags(WAITS) == [wait_tag(laptop, MONDAY - LEAD + timedelta(days=7))]


def test_a_wait_longer_than_a_week_is_kept_as_long_as_asked(store: Store) -> None:
    both_watched(store)
    harness, services = pushed(NOON, SUNDAY, store)
    # On Sunday at noon the laptop's push service asks to wait two weeks.
    services.answers = {LAPTOP.endpoint: [busy("1209600")]}

    harness.run()

    # A device is sent nothing while it waits, in any week, so the wait is not cut to a week,
    # which would end at the next Sunday's noon check, in time for that week's alerts.
    laptop = device_name(LAPTOP.endpoint)
    assert store.sent_tags(WAITS) == [wait_tag(laptop, NOON + timedelta(days=14))]
    assert services.times(LAPTOP) == [NOON]


def test_a_wait_that_could_not_be_kept_is_kept_in_the_next_week(tmp_path: Path) -> None:
    path = tmp_path / FILE_NAME
    Store(path).save_device(PHONE, THURSDAY - timedelta(days=1))
    watched(THURSDAY - LEAD, THURSDAY, Store(path))
    Store(path).save_device(LAPTOP, SUNDAY_NIGHT)
    # On Monday the laptop's push service asks, of its catch-up, to wait a week, and the store
    # cannot keep what Monday's check sent, the wait among it.
    flaky = FlakyStore(path, writes=1)
    harness, services = pushed(MONDAY - LEAD, eastern(24, 12, 30), flaky)
    this_week = WeekGames(2026, 15, SCHEDULE)
    next_week = WeekGames(
        2026, 16, Schedule([*SCHEDULE.games, Game(2026, 16, "NYG", "SEA", kickoff=eastern(24, 13))])
    )
    harness.week_at = lambda now: this_week if now < eastern(22, 12) else next_week
    services.answers = {LAPTOP.endpoint: [busy("604800")]}

    lines = harness.run()

    checked = [line for line in lines if line.startswith("Checked")]
    assert checked[0].endswith("so the watch started again may send it again.")
    # What week 15 could not keep is of no use in week 16, but for the wait, which holds into
    # it: so week 16's alerts are not sent to the laptop, and its first check keeps the wait.
    assert services.times(LAPTOP) == [MONDAY - LEAD]
    laptop = device_name(LAPTOP.endpoint)
    assert flaky.sent_tags(WAITS) == [wait_tag(laptop, MONDAY - LEAD + timedelta(days=7))]


def test_a_new_notification_is_held_back_from_a_device_whose_push_service_asked_to_wait(
    store: Store,
) -> None:
    store.save_device(PHONE, THURSDAY - timedelta(days=1))
    store.save_device(LAPTOP, THURSDAY - timedelta(days=1))
    harness, services = pushed(THURSDAY - LEAD, THURSDAY, store)
    services.answers = {LAPTOP.endpoint: [busy("900")]}

    lines = harness.run()

    # As the owner chose on 2026-12-23, in place of their choice of 2026-12-22: the alerts
    # with a game go to the phone at once, and to the laptop at 7:30, when its push service
    # asked, with the copy of the empty slot.
    checked = [line for line in lines if line.startswith("Checked")]
    assert checked == [
        (
            f"{ON_THEIR_OWN}"
            f"{EMPTY_SLOT}\n"
            f"Sent to 1 of 2 devices. Not sent to 1: {SLOW_DOWN}. {THURSDAY_7_30}\n"
            f"{WITH_A_GAME}"
            "Sent to 1 device. Held back from 1 device until Thu Dec 17, 7:30 PM EST, as its push "
            "service asked."
        ),
        (
            "Checked at Thu Dec 17, 7:30 PM EST, before the kickoff at Thu Dec 17, 8:15 PM EST: "
            f"{AGAIN}\n"
            f"{EMPTY_SLOT}\n"
            "Sent to 1 device.\n"
            f"A{AGAIN[1:]}\n"
            f"{WITH_A_GAME}"
            "Sent to 1 device."
        ),
    ]
    start = THURSDAY - LEAD
    assert services.times(LAPTOP) == [start, *[start + timedelta(minutes=15)] * 2]
    assert services.times(PHONE) == [start, start]
    assert owed_rows(store) == []


def test_a_wait_a_429_asked_no_time_of_is_not_said_to_be_asked_for(store: Store) -> None:
    store.save_device(LAPTOP, THURSDAY - timedelta(days=1))
    start = THURSDAY - LEAD
    harness, services = pushed(start, start + timedelta(minutes=12), store)
    # The laptop's push service answers the empty slot with a 429 that asks for no time.
    services.answers = {LAPTOP.endpoint: [busy()]}

    lines = harness.run()

    # So the alerts with a game are held back from it until the next try, which the watch
    # chose, and the line names that time alone.
    checked = [line for line in lines if line.startswith("Checked")]
    assert checked[0] == (
        f"{ON_THEIR_OWN}"
        f"{EMPTY_SLOT}\n"
        f"Not sent: {SLOW_DOWN}. Tried again for 1 device in 5 minutes.\n"
        f"{WITH_A_GAME}"
        "Held back from 1 device until Thu Dec 17, 7:20 PM EST."
    )
    assert services.times(LAPTOP) == [start, *[start + timedelta(minutes=5)] * 2]


def test_a_429_that_asks_for_no_time_at_a_rounds_last_try_is_not_said_to_ask_past_it(
    store: Store,
) -> None:
    both_watched(store)
    harness, services = pushed(NOON, SUNDAY, store)
    # The laptop's push service cannot take the round's notification at any try from noon,
    # and at the last, at 12:55, answers a 429 that asks for no time.
    services.answers = {LAPTOP.endpoint: [*[httpx.Response(500)] * 11, busy()]}

    lines = harness.run()

    # The next try would be at the kickoff, so the laptop does not get it, but not because
    # its push service asked to wait past the kickoff.
    checked = [line for line in lines if line.startswith("Checked")]
    assert checked[-1] == (
        "Checked at Sun Dec 20, 12:55 PM EST, before the kickoff at Sun Dec 20, 1:00 PM EST: "
        f"{AGAIN}\n"
        f"{QB_SLOT}\n"
        f"Not sent: {SLOW_DOWN}. Not sent to 1 device before this kickoff."
    )
    assert len(services.times(LAPTOP)) == 12


# The laptop's wait until 12:15 on Sunday, as the store keeps it: for every week, as the
# digest watch keeps the waits its push service asks of it, or by week, as this watch kept
# them before, in this week or the one before.
LAPTOP_WAIT = NOON + timedelta(minutes=15)
SHARED_WAIT = wait_tag(device_name(LAPTOP.endpoint), LAPTOP_WAIT)
WEEKS_WAIT = (
    f"{week_tag(2026, 15)}wait-{device_name(LAPTOP.endpoint)}-{int(LAPTOP_WAIT.timestamp())}"
)
LAST_WEEKS_WAIT = WEEKS_WAIT.replace(week_tag(2026, 15), week_tag(2026, 14))
UNTIL_12_15 = "Held back from 1 device until Sun Dec 20, 12:15 PM EST, as its push service asked."


@pytest.mark.parametrize(
    ("row", "written"),
    [
        # Kept by the digest watch while this one runs, which reads it at the check.
        (SHARED_WAIT, NOON - timedelta(minutes=10)),
        # Kept by this watch, by week, before it was started again, as the version before
        # this one kept it: this week, or, asked of a round of the week before, then.
        (WEEKS_WAIT, NOON - timedelta(minutes=30)),
        (LAST_WEEKS_WAIT, NOON - timedelta(minutes=30)),
    ],
)
def test_a_wait_kept_in_the_store_holds_back_a_new_notification(
    store: Store, row: str, written: datetime
) -> None:
    both_watched(store)
    harness, services = pushed(NOON - timedelta(minutes=20), SUNDAY, store)
    harness.events = [(written, lambda: store.save_sent(row, written))]

    lines = harness.run()

    # So the laptop is sent nothing before 12:15, as the owner chose on 2026-12-23, whichever
    # watch its push service asked.
    checked = [line for line in lines if line.startswith("Checked")]
    assert checked == [
        (
            "Checked at Sun Dec 20, 12:00 PM EST, before the kickoff at Sun Dec 20, 1:00 PM EST: "
            f"{QB_SLOT}\n"
            f"Sent to 1 device. {UNTIL_12_15}"
        ),
        (
            "Checked at Sun Dec 20, 12:15 PM EST, before the kickoff at Sun Dec 20, 1:00 PM EST: "
            f"{AGAIN}\n"
            f"{QB_SLOT}\n"
            "Sent to 1 device."
        ),
    ]
    assert services.times(LAPTOP) == [LAPTOP_WAIT]
    assert owed_rows(store) == []


def kept_meanwhile(store: Store, until: datetime, at: datetime) -> Callable[[], None]:
    """The digest watch keeping, at `at`, that the laptop's push service asked it to send the
    laptop nothing before `until`, in place of the wait kept before, as it keeps a wait."""
    name = device_name(LAPTOP.endpoint)
    return lambda: store.save_sent(wait_tag(name, until), at, replacing=wait_prefix(name))


TWELVE_30 = NOON + timedelta(minutes=30)


def test_a_wait_kept_in_the_store_that_ends_within_a_minute_is_kept_to_the_minute_after(
    store: Store,
) -> None:
    both_watched(store)
    harness, services = pushed(NOON - timedelta(minutes=20), SUNDAY, store)
    # At 11:50 the digest watch keeps that the laptop's push service asked it to wait until
    # 12:07:30, as it keeps the end a push service asked for, to the second.
    written = NOON - timedelta(minutes=10)
    harness.events = [
        (written, kept_meanwhile(store, NOON + timedelta(minutes=7, seconds=30), written))
    ]

    lines = harness.run()

    # The line names the end rounded up to the minute, as `digest --send` and the web app's
    # test name it, so it names no time before the wait ends, and the laptop is tried then.
    then = NOON + timedelta(minutes=8)
    checked = [line for line in lines if line.startswith("Checked")]
    assert checked == [
        (
            "Checked at Sun Dec 20, 12:00 PM EST, before the kickoff at Sun Dec 20, 1:00 PM EST: "
            f"{QB_SLOT}\n"
            "Sent to 1 device. Held back from 1 device until Sun Dec 20, 12:08 PM EST, as its "
            "push service asked."
        ),
        (
            "Checked at Sun Dec 20, 12:08 PM EST, before the kickoff at Sun Dec 20, 1:00 PM EST: "
            f"{AGAIN}\n"
            f"{QB_SLOT}\n"
            "Sent to 1 device."
        ),
    ]
    assert (
        "Next check at Sun Dec 20, 12:08 PM EST, before the kickoff at Sun Dec 20, 1:00 PM EST."
        in lines
    )
    assert services.times(LAPTOP) == [then]


def test_a_wait_kept_in_the_store_that_ends_in_the_last_minute_before_the_kickoff_is_kept_to_it(
    store: Store,
) -> None:
    both_watched(store)
    start = NOON + timedelta(minutes=50)
    harness, services = pushed(start, SUNDAY, store)
    # At 12:50 the digest watch keeps that the laptop's push service asked it to wait until
    # 12:59:30, half a minute before the kickoff.
    ends = SUNDAY - timedelta(seconds=30)
    harness.events = [(start, kept_meanwhile(store, ends, start))]

    lines = harness.run()

    # The minute after the wait ends is the kickoff, past what the alert is of use for, so the
    # laptop is tried as the wait ends, and the line names the minute it ends in: it is not
    # said to have asked to wait past the kickoff, which it did not.
    checked = [line for line in lines if line.startswith("Checked")]
    assert checked == [
        (
            "Checked at Sun Dec 20, 12:50 PM EST, before the kickoff at Sun Dec 20, 1:00 PM EST: "
            f"{QB_SLOT}\n"
            "Sent to 1 device. Held back from 1 device until Sun Dec 20, 12:59 PM EST, as its "
            "push service asked."
        ),
        (
            "Checked at Sun Dec 20, 12:59 PM EST, before the kickoff at Sun Dec 20, 1:00 PM EST: "
            f"{AGAIN}\n"
            f"{QB_SLOT}\n"
            "Sent to 1 device."
        ),
    ]
    assert services.times(LAPTOP) == [ends]
    assert owed_rows(store) == []


def test_a_429_that_asks_for_no_time_leaves_a_later_wait_the_digest_watch_kept_as_it_is(
    store: Store,
) -> None:
    both_watched(store)
    harness, services = pushed(NOON, SUNDAY, store)
    # While the laptop's push service has the noon request, which it answers with a 429 that
    # asks for no time, the digest watch, sending at about the same time, is asked to wait
    # until 12:30, and keeps it. With nothing sent to a device while it waits, that is the
    # one way a second wait can come.
    services.answers = {LAPTOP.endpoint: [busy()]}
    services.during = {LAPTOP.endpoint: kept_meanwhile(store, TWELVE_30, NOON)}

    lines = harness.run()

    # So the store keeps 12:30, as the owner kept on 2026-12-23, and the laptop is sent
    # nothing sooner: the try at 12:05, the next the 429 left it, reads it.
    checked = [line for line in lines if line.startswith("Checked")]
    assert checked == [
        (
            "Checked at Sun Dec 20, 12:00 PM EST, before the kickoff at Sun Dec 20, 1:00 PM EST: "
            f"{QB_SLOT}\n"
            f"Sent to 1 of 2 devices. Not sent to 1: {SLOW_DOWN}. Tried again for 1 device in 5 "
            "minutes."
        ),
        (
            "Checked at Sun Dec 20, 12:05 PM EST, before the kickoff at Sun Dec 20, 1:00 PM EST: "
            "nothing to send. What 1 device is owed is tried again at Sun Dec 20, 12:30 PM EST, "
            "as its push service asked."
        ),
        (
            "Checked at Sun Dec 20, 12:30 PM EST, before the kickoff at Sun Dec 20, 1:00 PM EST: "
            f"{AGAIN}\n"
            f"{QB_SLOT}\n"
            "Sent to 1 device."
        ),
    ]
    assert services.times(LAPTOP) == [NOON, TWELVE_30]
    assert store.sent_tags(WAITS) == [wait_tag(device_name(LAPTOP.endpoint), TWELVE_30)]


def test_the_wait_kept_last_holds_in_both_watches_though_it_is_shorter(store: Store) -> None:
    both_watched(store)
    harness, services = pushed(NOON, SUNDAY, store)
    # At noon the phone's push service cannot take the round's notification, and the
    # laptop's asks to wait 30 minutes. Then the digest watch, whose request to the laptop
    # was on its way at noon and answered later, keeps that it asked to wait until 12:15.
    services.answers = {PHONE.endpoint: [httpx.Response(500)], LAPTOP.endpoint: [busy("1800")]}
    later = NOON + timedelta(minutes=2)
    harness.events = [(later, kept_meanwhile(store, LAPTOP_WAIT, later))]

    lines = harness.run()

    # The store keeps the later one alone, as the latest wait holds by the owner's choice of
    # 2026-12-22, and this watch keeps to it from its next try, as a watch started again
    # would.
    checked = [line for line in lines if line.startswith("Checked")]
    assert checked[1:] == [
        (
            "Checked at Sun Dec 20, 12:05 PM EST, before the kickoff at Sun Dec 20, 1:00 PM EST: "
            f"{AGAIN}\n"
            f"{QB_SLOT}\n"
            "Sent to 1 device. What 1 device is owed is tried again at Sun Dec 20, 12:15 PM EST, "
            "as its push service asked."
        ),
        (
            "Checked at Sun Dec 20, 12:15 PM EST, before the kickoff at Sun Dec 20, 1:00 PM EST: "
            f"{AGAIN}\n"
            f"{QB_SLOT}\n"
            "Sent to 1 device."
        ),
    ]
    assert services.times(LAPTOP) == [NOON, LAPTOP_WAIT]


def test_a_shorter_wait_kept_since_holds_from_this_watch_s_next_try(store: Store) -> None:
    both_watched(store)
    harness, services = pushed(NOON, SUNDAY, store)
    # As in the test before, but with no other device owed anything: at noon the laptop's
    # push service asks to wait 30 minutes, and the digest watch then keeps that it asked to
    # wait until 12:15.
    services.answers = {LAPTOP.endpoint: [busy("1800")]}
    later = NOON + timedelta(minutes=2)
    harness.events = [(later, kept_meanwhile(store, LAPTOP_WAIT, later))]

    harness.run()

    # So no try comes before 12:30, when the wait this watch knew ends, and reads the shorter
    # one.
    assert services.times(LAPTOP) == [NOON, TWELVE_30]
    assert store.sent_tags(WAITS) == [wait_tag(device_name(LAPTOP.endpoint), LAPTOP_WAIT)]


@pytest.mark.parametrize(
    ("answer", "meanwhile", "until"),
    [
        # A wait with a time, kept in place of the one before.
        (busy("900"), None, LAPTOP_WAIT),
        # And in place of a later one the digest watch kept meanwhile, so the shorter one,
        # asked last, holds, though the store does not keep it yet.
        (busy("900"), TWELVE_30, LAPTOP_WAIT),
        # A 429 that asks for no time, which leaves the later one the digest watch kept
        # meanwhile as it is.
        (busy(), TWELVE_30, TWELVE_30),
    ],
)
def test_a_wait_not_kept_yet_holds_at_the_next_try(
    tmp_path: Path, answer: httpx.Response, meanwhile: datetime | None, until: datetime
) -> None:
    path = tmp_path / FILE_NAME
    both_watched(Store(path))
    # At noon the store cannot keep what was sent, the laptop's wait among it, and the
    # phone's push service cannot take the round's notification, so there is a try at 12:05.
    flaky = FlakyStore(path, writes=1)
    harness, services = pushed(NOON, SUNDAY, flaky)
    services.answers = {PHONE.endpoint: [httpx.Response(500)], LAPTOP.endpoint: [answer]}
    if meanwhile is not None:
        # Kept by the digest watch, with a store of its own.
        services.during = {LAPTOP.endpoint: kept_meanwhile(Store(path), meanwhile, NOON)}

    lines = harness.run()

    # The try at 12:05 reads the waits the store keeps, and knows the laptop's, which it
    # keeps then, so the laptop is sent nothing before it ends.
    checked = [line for line in lines if line.startswith("Checked")]
    assert checked[0].endswith("so the watch started again may send it again.")
    assert services.times(LAPTOP) == [NOON, until]
    assert flaky.sent_tags(WAITS) == [wait_tag(device_name(LAPTOP.endpoint), until)]


@pytest.mark.parametrize(
    ("asked", "kept"),
    [
        # Asked for at noon, before the wait the digest watch kept at 12:02, which stays.
        (NOON, NOON + timedelta(hours=1, minutes=2)),
        # Asked for at 12:03, after it, so this one, though shorter, takes its place.
        (NOON + timedelta(minutes=3), LAPTOP_WAIT),
    ],
)
def test_a_wait_kept_late_takes_the_place_only_of_one_asked_for_before_it(
    store: Store, asked: datetime, kept: datetime
) -> None:
    # The alerts watch was asked to wait until 12:15, and the store could not keep it then.
    # Meanwhile, at 12:02, the digest watch was asked to wait until 1:02 and kept it.
    name = device_name(LAPTOP.endpoint)
    store.save_sent(
        wait_tag(name, NOON + timedelta(hours=1, minutes=2)),
        NOON + timedelta(minutes=2),
        replacing=wait_prefix(name),
    )
    unkept = [Write(wait_tag(name, LAPTOP_WAIT), asked, wait_prefix(name))]

    # The latest wait asked for holds, as the owner chose on 2026-12-22, in the watch's
    # memory and in the store once it can keep it, whichever watch kept its own first.
    assert known_waits({}, store.sent_times(WAITS), unkept) == {name: kept}
    assert flush(store, unkept) is None
    assert unkept == []
    assert store.sent_tags(WAITS) == [wait_tag(name, kept)]


def test_a_round_held_back_from_every_device_is_kept_as_owed(store: Store) -> None:
    store.save_device(LAPTOP, THURSDAY - timedelta(days=1))
    watched(THURSDAY - LEAD, THURSDAY, store)
    store.save_sent(SHARED_WAIT, NOON - timedelta(hours=1))
    first, services = pushed(NOON, NOON + timedelta(minutes=2), store)

    lines = first.run()

    # The laptop alone has notifications on, and it is waiting, so the round's alert goes to
    # no device.
    checked = [line for line in lines if line.startswith("Checked")]
    assert checked == [
        "Checked at Sun Dec 20, 12:00 PM EST, before the kickoff at Sun Dec 20, 1:00 PM EST: "
        f"{QB_SLOT}\n"
        f"{UNTIL_12_15}"
    ]
    assert services.requests == []
    # It is kept as owed to the laptop, and the round as done with, so a watch started again
    # neither sends it to every device as new nor sends the laptop anything sooner.
    assert round_tag(2026, 15, SUNDAY) in store.sent_tags(week_tag(2026, 15))
    assert len(owed_rows(store)) == 1
    harness, again = pushed(NOON + timedelta(minutes=3), SUNDAY, store)

    lines = harness.run()

    checked = [line for line in lines if line.startswith("Checked")]
    assert checked == [
        (
            "Checked at Sun Dec 20, 12:03 PM EST, before the kickoff at Sun Dec 20, 1:00 PM EST: "
            "nothing to send. What 1 device is owed is tried again at Sun Dec 20, 12:15 PM EST, "
            "as its push service asked."
        ),
        (
            "Checked at Sun Dec 20, 12:15 PM EST, before the kickoff at Sun Dec 20, 1:00 PM EST: "
            f"{AGAIN}\n"
            f"{QB_SLOT}\n"
            "Sent to 1 device."
        ),
    ]
    assert again.times(LAPTOP) == [LAPTOP_WAIT]
    assert owed_rows(store) == []


def test_a_device_held_back_from_the_alerts_with_no_game_is_kept_as_having_had_them(
    store: Store,
) -> None:
    store.save_device(PHONE, THURSDAY - timedelta(days=1))
    store.save_device(LAPTOP, THURSDAY - timedelta(days=1))
    # Before Thursday's check, the laptop's push service asked the digest watch to wait until
    # 7:30.
    later = THURSDAY - LEAD + timedelta(minutes=15)
    store.save_sent(wait_tag(device_name(LAPTOP.endpoint), later), THURSDAY - LEAD)
    harness, services = pushed(THURSDAY - LEAD, THURSDAY, store)

    lines = harness.run()

    # Both of Thursday's notifications are held back from it, so it is owed the empty slot,
    # and counts as having had it from 7:15: at 7:30 it gets the copies, not a catch-up.
    checked = [line for line in lines if line.startswith("Checked")]
    assert checked[1] == (
        "Checked at Thu Dec 17, 7:30 PM EST, before the kickoff at Thu Dec 17, 8:15 PM EST: "
        f"{AGAIN}\n"
        f"{EMPTY_SLOT}\n"
        "Sent to 1 device.\n"
        f"A{AGAIN[1:]}\n"
        f"{WITH_A_GAME}"
        "Sent to 1 device."
    )
    assert services.times(LAPTOP) == [later, later]
    assert kept_devices(store) == {
        device_tag(2026, 15, device_name(PHONE.endpoint)): THURSDAY - LEAD,
        device_tag(2026, 15, device_name(LAPTOP.endpoint)): THURSDAY - LEAD,
    }


def test_a_catch_up_held_back_from_every_device_it_is_for_is_kept_as_owed(store: Store) -> None:
    harness = Harness(THURSDAY - LEAD, NOON + timedelta(minutes=2))
    harness.store = store
    # No device has notifications on at Thursday's check, and the phone turns them on on
    # Friday. Before Sunday's noon check its push service asks the digest watch to wait until
    # 12:15, so the round's notification and the catch-up are held back from it, and the
    # watch is stopped at 12:02.
    harness.answers = [Sent(NO_DEVICES), Sent(NO_DEVICES)]
    harness.turned_on = [(FRIDAY, PHONE)]
    asked = NOON - timedelta(hours=1)
    waited = wait_tag(device_name(PHONE.endpoint), LAPTOP_WAIT)
    harness.events = [(asked, lambda: store.save_sent(waited, asked))]

    lines = harness.run()

    checked = [line for line in lines if line.startswith("Checked")]
    assert checked[-1] == (
        "Checked at Sun Dec 20, 12:00 PM EST, before the kickoff at Sun Dec 20, 1:00 PM EST: "
        f"{QB_SLOT}\n"
        f"{UNTIL_12_15}\n"
        f"{SINCE}\n"
        f"{EMPTY_SLOT}\n"
        f"{UNTIL_12_15}"
    )
    # The empty slot, which reached no device on Thursday, is kept from noon, when the phone
    # was owed it, as one the catch-up held.
    assert store.sent_at(alert_tag(2026, 15, EMPTY_RB)) == NOON
    assert store.sent_at(in_tag(2026, 15, "lineup-2026-15-missed", EMPTY_RB)) == NOON
    again = watched(NOON + timedelta(minutes=3), EARLY_LATE, store)

    # So the watch started again sends the phone both at 12:15, and the empty slot not again,
    # as new, before the late games, with the starter whose game is Sunday night, which
    # reached no device on Thursday and is not kept.
    assert again.went() == [
        ("1 lineup alert before Sun 1:00 PM EST", SUNDAY, to(PHONE)),
        ("1 lineup alert for week 15", MONDAY, to(PHONE)),
        ("1 lineup alert before Sun 4:05 PM EST", EARLY_LATE, to(PHONE)),
    ]
    assert [at for line, at in zip(again.lines, again.said_at, strict=True) if AGAIN in line] == [
        LAPTOP_WAIT
    ]


class WaitsUnread(Store):
    """A store whose waits can be read once, as a watch started reads them, and not the next
    time, as a store that fails would."""

    def __init__(self, path: Path) -> None:
        super().__init__(path)
        self.reads = 0

    def sent_times(self, prefix: str) -> dict[str, datetime]:
        if prefix == WAITS:
            self.reads += 1
            if self.reads == 2:
                raise StoreError(UNUSABLE)
        return super().sent_times(prefix)


def test_while_the_waits_cannot_be_read_nothing_is_sent(tmp_path: Path) -> None:
    path = tmp_path / FILE_NAME
    both_watched(Store(path))
    harness, services = pushed(NOON, SUNDAY, WaitsUnread(path))

    lines = harness.run()

    # Which devices are waiting cannot be known, so the round is tried again in 5 minutes.
    checked = [line for line in lines if line.startswith("Checked")]
    assert checked == [
        (
            "Checked at Sun Dec 20, 12:00 PM EST, before the kickoff at Sun Dec 20, 1:00 PM EST: "
            f"{QB_SLOT}\n"
            f"Not sent: the devices cannot be read ({UNUSABLE[:-1]}). Tried again in 5 minutes. A "
            "device that has not had the alerts with no game found earlier this week gets them at "
            "the next check."
        ),
        (
            "Checked at Sun Dec 20, 12:05 PM EST, before the kickoff at Sun Dec 20, 1:00 PM EST: "
            f"{QB_SLOT}\n"
            "Sent to 2 devices."
        ),
    ]
    assert services.times(PHONE) == [NOON + timedelta(minutes=5)]


def test_a_copy_whose_push_service_asks_to_wait_holds_back_the_devices_other_copies(
    store: Store,
) -> None:
    store.save_device(PHONE, THURSDAY - timedelta(days=1))
    store.save_device(LAPTOP, THURSDAY - timedelta(days=1))
    harness, services = pushed(THURSDAY - LEAD, THURSDAY, store)
    # At 7:15 the laptop's push service cannot take either of Thursday's notifications, and
    # at 7:20 it asks, of the first copy, to wait 15 minutes.
    services.answers = {
        LAPTOP.endpoint: [httpx.Response(503), httpx.Response(503), busy("900")],
    }

    lines = harness.run()

    # So the second copy waits for 7:35 too, as the owner chose on 2026-12-22.
    later = "at Thu Dec 17, 7:35 PM EST, as its push service asked."
    checked = [line for line in lines if line.startswith("Checked")]
    assert checked[1:] == [
        (
            "Checked at Thu Dec 17, 7:20 PM EST, before the kickoff at Thu Dec 17, 8:15 PM EST: "
            f"{AGAIN}\n"
            f"{EMPTY_SLOT}\n"
            f"Not sent: {SLOW_DOWN}. Tried again for 1 device {later} What 1 device is owed is "
            f"tried again {later}"
        ),
        (
            "Checked at Thu Dec 17, 7:35 PM EST, before the kickoff at Thu Dec 17, 8:15 PM EST: "
            f"{AGAIN}\n"
            f"{EMPTY_SLOT}\n"
            "Sent to 1 device.\n"
            f"A{AGAIN[1:]}\n"
            f"{WITH_A_GAME}"
            "Sent to 1 device."
        ),
    ]
    start = THURSDAY - LEAD
    then = start + timedelta(minutes=20)
    assert services.times(LAPTOP) == [start, start, start + timedelta(minutes=5), then, then]


# The answers of a push service that asks the watch to wait until the next try, or for no
# time, with what the line says of each, and whether it asked for a time.
UNTIL_THE_NEXT_TRY = [
    (busy(), SLOW_DOWN, False),
    (busy("0"), SLOW_DOWN, True),
    # A 503 that names a time, as the owner chose on 2026-12-22.
    (httpx.Response(503, headers={"Retry-After": "0"}), BUSY, True),
]


# Answered in the same second as the try, as the stand-ins answer at once, and a quarter of
# a second after it, as a real push service answers.
@pytest.mark.parametrize("slow", [timedelta(0), timedelta(milliseconds=250)])
@pytest.mark.parametrize(("answer", "said", "timed"), UNTIL_THE_NEXT_TRY)
def test_a_new_notification_whose_push_service_takes_no_more_holds_back_the_devices_copies(
    store: Store, answer: httpx.Response, said: str, timed: bool, slow: timedelta
) -> None:
    laptop_owed_thursdays(store)
    harness, services = pushed(NOON, SUNDAY, store)
    services.slow = slow
    # At noon the laptop's push service asks the watch to wait until the next try, or for no
    # time.
    services.answers = {LAPTOP.endpoint: [answer]}

    lines = harness.run()

    # So the empty slot it is owed since Thursday waits for the next try, with the round's:
    # nothing more goes to it at the try its push service asked to wait at, even for no
    # time, however soon its answer came.
    checked = [line for line in lines if line.startswith("Checked")]
    assert checked == [
        (
            "Checked at Sun Dec 20, 12:00 PM EST, before the kickoff at Sun Dec 20, 1:00 PM EST: "
            f"{QB_SLOT}\n"
            f"Sent to 1 of 2 devices. Not sent to 1: {said}. Tried again for 1 device in 5 "
            "minutes. What 1 device is owed is tried again in 5 minutes."
        ),
        (
            "Checked at Sun Dec 20, 12:05 PM EST, before the kickoff at Sun Dec 20, 1:00 PM EST: "
            f"{AGAIN}\n"
            f"{EMPTY_SLOT}\n"
            "Sent to 1 device.\n"
            f"A{AGAIN[1:]}\n"
            f"{QB_SLOT}\n"
            "Sent to 1 device."
        ),
    ]
    soon = NOON + timedelta(minutes=5)
    tried = [moment.replace(microsecond=0) for moment in services.times(LAPTOP)]
    assert tried == [NOON, soon, soon]
    # The wait kept for a 429 that asks for no time ends at the next try. One of no time
    # ends as the push service answered, to the second, rounded up, so it holds back the
    # digest watch, `digest --send` and the web app's test no longer.
    ends = (NOON + timedelta(seconds=1 if slow else 0)) if timed else soon
    assert store.sent_tags(WAITS) == [wait_tag(device_name(LAPTOP.endpoint), ends)]


def test_a_503_that_names_no_time_holds_back_none_of_the_devices_copies(store: Store) -> None:
    laptop_owed_thursdays(store)
    harness, services = pushed(NOON, SUNDAY, store)
    # At noon the laptop's push service cannot take the new notification, and says nothing of
    # when it can.
    services.answers = {LAPTOP.endpoint: [httpx.Response(503)]}

    lines = harness.run()

    # A failure like any other, as the owner chose on 2026-12-22: the empty slot it is owed
    # since Thursday goes at once, and the round's at the next try.
    checked = [line for line in lines if line.startswith("Checked")]
    assert checked == [
        (
            "Checked at Sun Dec 20, 12:00 PM EST, before the kickoff at Sun Dec 20, 1:00 PM EST: "
            f"{QB_SLOT}\n"
            f"Sent to 1 of 2 devices. Not sent to 1: {BUSY}. Tried again for 1 device in 5 "
            "minutes.\n"
            f"A{AGAIN[1:]}\n"
            f"{EMPTY_SLOT}\n"
            "Sent to 1 device."
        ),
        (
            "Checked at Sun Dec 20, 12:05 PM EST, before the kickoff at Sun Dec 20, 1:00 PM EST: "
            f"{AGAIN}\n"
            f"{QB_SLOT}\n"
            "Sent to 1 device."
        ),
    ]
    assert services.times(LAPTOP) == [NOON, NOON, NOON + timedelta(minutes=5)]
    assert store.sent_tags(WAITS) == []


def test_a_device_whose_push_service_is_unavailable_for_a_time_is_sent_it_no_sooner(
    store: Store,
) -> None:
    both_watched(store)
    harness, services = pushed(NOON, SUNDAY, store)
    services.answers = {LAPTOP.endpoint: [httpx.Response(503, headers={"Retry-After": "900"})]}

    lines = harness.run()

    # As a 429's is, as the owner chose on 2026-12-22.
    checked = [line for line in lines if line.startswith("Checked")]
    assert checked == [
        (
            "Checked at Sun Dec 20, 12:00 PM EST, before the kickoff at Sun Dec 20, 1:00 PM EST: "
            f"{QB_SLOT}\n"
            f"Sent to 1 of 2 devices. Not sent to 1: {BUSY}. Tried again for 1 device at Sun Dec "
            "20, 12:15 PM EST, as its push service asked."
        ),
        (
            "Checked at Sun Dec 20, 12:15 PM EST, before the kickoff at Sun Dec 20, 1:00 PM EST: "
            f"{AGAIN}\n"
            f"{QB_SLOT}\n"
            "Sent to 1 device."
        ),
    ]
    until = NOON + timedelta(minutes=15)
    assert services.times(LAPTOP) == [NOON, until]
    laptop = device_name(LAPTOP.endpoint)
    assert store.sent_tags(WAITS) == [wait_tag(laptop, until)]


def test_a_device_whose_push_service_asked_to_wait_is_caught_up_once_it_ends(
    store: Store,
) -> None:
    store.save_device(PHONE, THURSDAY - timedelta(days=1))
    watched(THURSDAY - LEAD, THURSDAY, store)
    store.save_device(LAPTOP, FRIDAY)
    harness, services = pushed(NOON, EARLY_LATE, store)
    # The laptop, turned on since Thursday, asks of the round's notification to wait 15
    # minutes.
    services.answers = {LAPTOP.endpoint: [busy("900")]}

    lines = harness.run()

    # So the catch-up is held back from it too, as the owner chose on 2026-12-23, in place of
    # their choice of 2026-12-22, which sent it at noon: it goes at 12:15, with the copy of
    # the round's.
    checked = [line for line in lines if line.startswith("Checked")]
    assert checked[:2] == [
        (
            "Checked at Sun Dec 20, 12:00 PM EST, before the kickoff at Sun Dec 20, 1:00 PM EST: "
            f"{QB_SLOT}\n"
            f"Sent to 1 of 2 devices. Not sent to 1: {SLOW_DOWN}. Tried again for 1 device at Sun "
            "Dec 20, 12:15 PM EST, as its push service asked.\n"
            f"{SINCE}\n"
            f"{EMPTY_SLOT}\n"
            "Held back from 1 device until Sun Dec 20, 12:15 PM EST, as its push service asked."
        ),
        (
            "Checked at Sun Dec 20, 12:15 PM EST, before the kickoff at Sun Dec 20, 1:00 PM EST: "
            f"{AGAIN}\n"
            f"{QB_SLOT}\n"
            "Sent to 1 device.\n"
            f"A{AGAIN[1:]}\n"
            f"{EMPTY_SLOT}\n"
            "Sent to 1 device."
        ),
    ]
    assert services.times(LAPTOP) == [NOON, *[NOON + timedelta(minutes=15)] * 2]
    # Owed it from noon, the laptop is kept as having had the week's alerts with no game.
    assert device_tag(2026, 15, device_name(LAPTOP.endpoint)) in kept_devices(store)


def test_a_device_asked_to_wait_that_turned_notifications_off_is_owed_nothing(
    store: Store,
) -> None:
    store.save_device(PHONE, THURSDAY - timedelta(days=1))
    store.save_device(LAPTOP, THURSDAY - timedelta(days=1))
    # On Thursday the laptop's push service asks, of the empty slot, to wait 3 days, to 7:15
    # on Sunday evening.
    first, services = pushed(THURSDAY - LEAD, THURSDAY, store)
    services.answers = {LAPTOP.endpoint: [busy("259200")]}
    first.run()
    # By Sunday noon the laptop has turned notifications off.
    harness, again = pushed(NOON, SUNDAY_NIGHT, store)
    again.answers = {LAPTOP.endpoint: [httpx.Response(410)]}

    lines = harness.run()

    # Nothing goes to it before its wait ends, so no notification finds it off until the
    # copy of the empty slot at 7:15, after which it is owed nothing.
    later = "What 1 device is owed is tried again at Sun Dec 20, 7:15 PM EST, as its push service"
    checked = [line for line in lines if line.startswith("Checked")]
    assert checked[0] == (
        "Checked at Sun Dec 20, 12:00 PM EST, before the kickoff at Sun Dec 20, 1:00 PM EST: "
        f"{QB_SLOT}\n"
        f"Sent to 1 device. {PAST_THE_KICKOFF} {later} asked."
    )
    assert checked[-2] == (
        "Checked at Sun Dec 20, 7:15 PM EST, before the kickoff at Sun Dec 20, 8:20 PM EST: "
        f"{AGAIN}\n"
        f"{EMPTY_SLOT}\n"
        "Not sent to any device. 1 device had turned notifications off, so it is no longer sent "
        "to."
    )
    assert again.times(LAPTOP) == [SUNDAY_NIGHT - LEAD - timedelta(minutes=5)]
    assert store.devices() == [PHONE]
    assert owed_rows(store) == []


def test_a_device_a_later_notification_finds_gone_is_not_said_to_be_tried_again(
    store: Store,
) -> None:
    store.save_device(PHONE, THURSDAY - timedelta(days=1))
    store.save_device(LAPTOP, THURSDAY - timedelta(days=1))
    harness, services = pushed(THURSDAY - LEAD, THURSDAY, store)
    # The laptop's push service cannot take the empty slot, and of the alerts with a game
    # after it says the laptop has turned notifications off. One that asked the watch to wait
    # would be sent no later notification at the try to find it so.
    services.answers = {LAPTOP.endpoint: [httpx.Response(500), httpx.Response(410)]}
    said = "its push service answered HTTP 500"

    lines = harness.run()

    # So it is owed nothing, and the empty slot's line does not say it is tried again.
    checked = [line for line in lines if line.startswith("Checked")]
    assert checked == [
        f"{ON_THEIR_OWN}"
        f"{EMPTY_SLOT}\n"
        f"Sent to 1 of 2 devices. Not sent to 1: {said}.\n"
        f"{WITH_A_GAME}"
        "Sent to 1 device. 1 device had turned notifications off, so it is no longer sent to."
    ]
    start = THURSDAY - LEAD
    assert services.times(LAPTOP) == [start, start]
    assert store.devices() == [PHONE]
    assert owed_rows(store) == []


@pytest.mark.parametrize(
    ("retry_after", "then"),
    [
        # 15 minutes, to 12:15, which is a try's.
        ("900", 15),
        # 11 minutes and a half, to 12:11:30: the watch started again reads the end back, and
        # tries the laptop no sooner, at the minute after, the time the line names.
        ("690", 12),
    ],
)
def test_a_watch_started_again_sends_a_device_that_was_asked_to_wait_for_nothing_sooner(
    store: Store, retry_after: str, then: int
) -> None:
    both_watched(store)
    first, services = pushed(NOON, NOON + timedelta(minutes=2), store)
    services.answers = {LAPTOP.endpoint: [busy(retry_after)]}
    first.run()
    harness, again = pushed(NOON + timedelta(minutes=3), SUNDAY, store)

    lines = harness.run()

    # Checked at once, as a watch started between tries is, but what the laptop is owed
    # waits for the end the store kept.
    checked = [line for line in lines if line.startswith("Checked")]
    assert checked == [
        (
            "Checked at Sun Dec 20, 12:03 PM EST, before the kickoff at Sun Dec 20, 1:00 PM EST: "
            f"nothing to send. What 1 device is owed is tried again at Sun Dec 20, 12:{then} PM "
            "EST, as its push service asked."
        ),
        (
            f"Checked at Sun Dec 20, 12:{then} PM EST, before the kickoff at Sun Dec 20, 1:00 PM "
            f"EST: {AGAIN}\n"
            f"{QB_SLOT}\n"
            "Sent to 1 device."
        ),
    ]
    assert again.times(LAPTOP) == [NOON + timedelta(minutes=then)]


def test_a_copy_whose_push_service_asks_to_wait_or_refuses_it_is_tried_so(store: Store) -> None:
    both_watched(store)
    harness, services = pushed(NOON, SUNDAY, store)
    # At noon both push services answer 503. At 12:05 the phone's asks to wait 15 minutes,
    # and the laptop's refuses the copy for good.
    services.answers = {
        PHONE.endpoint: [httpx.Response(503), busy("900")],
        LAPTOP.endpoint: [httpx.Response(503), httpx.Response(413)],
    }

    lines = harness.run()

    checked = [line for line in lines if line.startswith("Checked")]
    assert checked[1:] == [
        (
            "Checked at Sun Dec 20, 12:05 PM EST, before the kickoff at Sun Dec 20, 1:00 PM EST: "
            "again, for 2 devices whose push services could not take it:\n"
            f"{QB_SLOT}\n"
            f"Not sent: {SLOW_DOWN}; its push service answered HTTP 413, which found the "
            "notification too long. Tried again for 1 device at Sun Dec 20, 12:20 PM EST, as "
            f"its push service asked. {REFUSED}"
        ),
        (
            "Checked at Sun Dec 20, 12:20 PM EST, before the kickoff at Sun Dec 20, 1:00 PM EST: "
            f"{AGAIN}\n"
            f"{QB_SLOT}\n"
            "Sent to 1 device."
        ),
    ]
    assert services.times(LAPTOP) == [NOON, NOON + timedelta(minutes=5)]


@pytest.mark.parametrize(
    ("answer", "said", "times"),
    [
        (
            busy("900"),
            (
                f"Not sent: {SLOW_DOWN}. Tried again for 1 device at Sun Dec 20, 12:15 PM EST, "
                "as its push service asked."
            ),
            [NOON, NOON, NOON + timedelta(minutes=15)],
        ),
        (
            httpx.Response(403),
            (
                "Not sent: its push service answered HTTP 403, which refused the service's key: "
                "if the key was replaced, turn notifications off and on again on that device. "
                f"{REFUSED}"
            ),
            [NOON, NOON],
        ),
    ],
)
def test_a_catch_up_whose_push_service_asks_to_wait_or_refuses_it_is_tried_so(
    store: Store, answer: httpx.Response, said: str, times: list[datetime]
) -> None:
    store.save_device(PHONE, THURSDAY - timedelta(days=1))
    watched(THURSDAY - LEAD, THURSDAY, store)
    store.save_device(LAPTOP, FRIDAY)
    harness, services = pushed(NOON, EARLY_LATE, store)
    # The laptop takes the round's own notification, and not the catch-up after it.
    services.answers = {LAPTOP.endpoint: [httpx.Response(201), answer]}

    lines = harness.run()

    checked = [line for line in lines if line.startswith("Checked")]
    assert checked[0].endswith(f"{SINCE}\n{EMPTY_SLOT}\n{said}")
    # Refused, it is kept as having had them, so the late games' check sends it nothing.
    assert services.times(LAPTOP) == times


def test_a_copy_s_line_says_what_comes_of_it_once_a_later_copy_s_wait_is_known(
    store: Store,
) -> None:
    store.save_device(PHONE, THURSDAY - timedelta(days=1))
    watched(THURSDAY - LEAD, THURSDAY, store)
    store.save_device(LAPTOP, FRIDAY)
    harness, services = pushed(NOON, SUNDAY, store)
    # At noon the laptop cannot take the round's notification or the catch-up. At 12:05 it
    # cannot take the copy of the round's, and then asks of the catch-up's to wait 15
    # minutes, which holds back both.
    services.answers = {
        LAPTOP.endpoint: [*[httpx.Response(500)] * 3, busy("900")],
    }

    lines = harness.run()

    at_12_20 = "Tried again for 1 device at Sun Dec 20, 12:20 PM EST, as its push service asked."
    checked = [line for line in lines if line.startswith("Checked")]
    assert checked[1] == (
        "Checked at Sun Dec 20, 12:05 PM EST, before the kickoff at Sun Dec 20, 1:00 PM EST: "
        f"{AGAIN}\n"
        f"{QB_SLOT}\n"
        f"Not sent: its push service answered HTTP 500. {at_12_20}\n"
        f"A{AGAIN[1:]}\n"
        f"{EMPTY_SLOT}\n"
        f"Not sent: {SLOW_DOWN}. {at_12_20}"
    )
    assert services.times(LAPTOP)[4:] == [NOON + timedelta(minutes=20)] * 2


def test_a_catch_up_s_line_says_what_comes_of_it_once_a_later_copy_s_wait_is_known(
    tmp_path: Path,
) -> None:
    path = tmp_path / FILE_NAME
    Store(path).save_device(PHONE, THURSDAY - timedelta(days=1))
    watched(THURSDAY - LEAD, THURSDAY, Store(path))
    Store(path).save_device(LAPTOP, FRIDAY)
    # At noon the laptop cannot take the round's notification, and takes the catch-up, but
    # the store cannot keep that it did. The watch is stopped at 12:02.
    first, services = pushed(NOON, NOON + timedelta(minutes=2), DevicesUnkept(path))
    services.answers = {LAPTOP.endpoint: [httpx.Response(500)]}
    first.run()
    # Started again, it catches the laptop up again, which it cannot take, and then sends it
    # the copy of the round's, whose push service asks to wait 15 minutes.
    harness, again = pushed(NOON + timedelta(minutes=2), SUNDAY, Store(path))
    again.answers = {LAPTOP.endpoint: [httpx.Response(500), busy("900")]}

    lines = harness.run()

    # The wait holds for the catch-up too, and its line says so.
    at_12_17 = "Tried again for 1 device at Sun Dec 20, 12:17 PM EST, as its push service asked."
    checked = [line for line in lines if line.startswith("Checked")]
    assert checked[0] == (
        "Checked at Sun Dec 20, 12:02 PM EST, before the kickoff at Sun Dec 20, 1:00 PM EST: "
        f"the {FOR_ONE}\n"
        f"{EMPTY_SLOT}\n"
        f"Not sent: its push service answered HTTP 500. {at_12_17}\n"
        f"A{AGAIN[1:]}\n"
        f"{QB_SLOT}\n"
        f"Not sent: {SLOW_DOWN}. {at_12_17}"
    )
    assert (
        again.times(LAPTOP)
        == [NOON + timedelta(minutes=2)] * 2 + [NOON + timedelta(minutes=17)] * 2
    )


def test_a_tag_that_reads_as_nothing_kept_is_left_out() -> None:
    prefix = week_tag(2026, 15)
    key = (LEAGUE_ID, "RB", None, Problem.EMPTY)
    phone = device_name(PHONE.endpoint)
    laptop = device_name(LAPTOP.endpoint)
    owed = Owed(phone, f"{prefix}missed", THURSDAY, MONDAY, (key,))
    kept = [
        round_tag(2026, 15, THURSDAY),
        alert_tag(2026, 15, key),
        device_tag(2026, 15, phone),
        owed_tag(2026, 15, owed),
        in_tag(2026, 15, f"{prefix}missed", key),
    ]
    good = f'["{prefix}missed",{int(THURSDAY.timestamp())},{int(MONDAY.timestamp())}'
    rb = f'["{LEAGUE_ID}","RB",null,"empty"]'
    odd = [
        f"{prefix}round-soon",
        f"{prefix}round-{10**20}",
        f"{prefix}alert-not json",
        f'{prefix}alert-["{LEAGUE_ID}","RB"]',
        f'{prefix}alert-["{LEAGUE_ID}","RB",null,"late"]',
        f'{prefix}alert-["{LEAGUE_ID}","RB",null,["empty"]]',
        f"{prefix}alert-7",
        f'{prefix}alert-"abcd"',
        f"{prefix}digest",
        f"{prefix}device-{phone[:15]}",
        f"{prefix}device-{phone.upper()}",
        f"{prefix}device-{PHONE.endpoint}",
        # What a device is owed, with a device that is not one, and no alerts, an alert that
        # is not one, a time that is not one, a tag that is not text, or not JSON at all.
        f"{prefix}owed-{phone[:15]}-{good},[{rb}]]",
        f"{prefix}owed-{phone}-{good},[]]",
        f'{prefix}owed-{phone}-{good},[{rb},["{LEAGUE_ID}"]]]',
        f'{prefix}owed-{phone}-["{prefix}missed","soon",{int(MONDAY.timestamp())},[{rb}]]',
        f"{prefix}owed-{phone}-[7,{int(THURSDAY.timestamp())},{int(MONDAY.timestamp())},[{rb}]]",
        f"{prefix}owed-{phone}-{good},{rb}]",
        f"{prefix}owed-{phone}-not json",
        # What a notification held, with a tag that is not text, an alert that is not one,
        # one part, or not JSON at all.
        f"{prefix}in-[7,{rb}]",
        f'{prefix}in-["{prefix}missed",["{LEAGUE_ID}","RB"]]',
        f'{prefix}in-["{prefix}missed"]',
        f"{prefix}in-not json",
        # A wait, as the watch kept it by week before each was kept for every week, which
        # `weeks_waits` reads, of any week.
        f"{prefix}wait-{laptop}-{int(THURSDAY.timestamp())}",
    ]

    found = read_kept([*kept, *odd], prefix)

    assert kept == [
        "lineup-2026-15-round-1797556500",
        f'lineup-2026-15-alert-["{LEAGUE_ID}","RB",null,"empty"]',
        f"lineup-2026-15-device-{phone}",
        f'lineup-2026-15-owed-{phone}-["lineup-2026-15-missed",1797556500,1797902100,[{rb}]]',
        f'lineup-2026-15-in-["lineup-2026-15-missed",{rb}]',
    ]
    assert found.done == {THURSDAY}
    assert found.sent == {key}
    assert found.had == {phone}
    assert found.owed == [owed]
    assert found.held == {f"{prefix}missed": {key}}


def test_a_wait_kept_by_week_before_is_read_whatever_the_week() -> None:
    phone = device_name(PHONE.endpoint)
    laptop = device_name(LAPTOP.endpoint)
    thursday = int(THURSDAY.timestamp())
    kept = [
        f"{week_tag(2026, 15)}wait-{phone}-{thursday + 301}",
        # Of two for a device, kept in two weeks, the later holds, so nothing goes to it
        # before either ends.
        f"{week_tag(2026, 14)}wait-{laptop}-{thursday + 600}",
        f"{week_tag(2026, 15)}wait-{laptop}-{thursday + 300}",
    ]
    odd = [
        # With a device that is not one, a time that is not one, or of another kind.
        f"{week_tag(2026, 15)}wait-{phone[:15]}-{int(MONDAY.timestamp())}",
        f"{week_tag(2026, 15)}wait-{phone}-soon",
        f"{week_tag(2026, 15)}wait-{phone}-{10**20}",
        f"lineup-2026-x-wait-{phone}-{int(MONDAY.timestamp())}",
        f"{week_tag(2026, 15)}device-{phone}",
        wait_tag(phone, MONDAY),
    ]

    found = weeks_waits([*kept, *odd])

    assert kept == [
        f"lineup-2026-15-wait-{phone}-1797556801",
        f"lineup-2026-14-wait-{laptop}-1797557100",
        f"lineup-2026-15-wait-{laptop}-1797556800",
    ]
    assert found == {
        phone: THURSDAY + timedelta(seconds=301),
        laptop: THURSDAY + timedelta(minutes=10),
    }


def test_a_wait_is_kept_for_every_week_by_its_device_and_time() -> None:
    phone = device_name(PHONE.endpoint)
    laptop = device_name(LAPTOP.endpoint)
    kept = [
        # Rounded up to the second.
        wait_tag(phone, THURSDAY + timedelta(seconds=300.5)),
        # Of two for a device, which the store keeps one in place of the other, the last read
        # holds, not the longer.
        wait_tag(laptop, THURSDAY + timedelta(minutes=10)),
        wait_tag(laptop, THURSDAY + timedelta(minutes=5)),
    ]
    odd = [
        # With a device that is not one, a time that is not one, or of another kind.
        f"{WAITS}{phone[:15]}-{int(MONDAY.timestamp())}",
        f"{WAITS}{phone}-soon",
        f"{WAITS}{phone}-{10**20}",
        f"{week_tag(2026, 15)}wait-{phone}-{int(MONDAY.timestamp())}",
    ]

    found = read_waits([*kept, *odd])

    # It names no week and no watch.
    assert kept == [
        f"push-wait-{phone}-1797556801",
        f"push-wait-{laptop}-1797557100",
        f"push-wait-{laptop}-1797556800",
    ]
    assert found == {
        phone: THURSDAY + timedelta(seconds=301),
        laptop: THURSDAY + timedelta(minutes=5),
    }


def test_a_device_is_kept_by_a_short_digest_of_its_endpoint() -> None:
    phone = device_name(PHONE.endpoint)
    names = {device_name(device.endpoint) for device in (PHONE, LAPTOP, TABLET)}

    # The first 16 hex digits of the endpoint's SHA-256, which names no push service and
    # cannot be sent to.
    assert phone == "ff0667e48e48de87"
    assert len(names) == 3
    assert all(len(name) == 16 for name in names)


def test_a_notification_lasts_until_its_kickoff() -> None:
    assert expires(SUNDAY, SUNDAY - LEAD) == LEAD
    assert expires(SUNDAY, SUNDAY + LEAD) == timedelta(0)


@pytest.mark.parametrize(
    ("now", "kickoff", "left"),
    [
        # Saturday noon to Monday 8:15 PM, over the 25 hours of 1 November 2026.
        (
            datetime(2026, 10, 31, 12, tzinfo=PENNSYLVANIA),
            datetime(2026, 11, 2, 20, 15, tzinfo=PENNSYLVANIA),
            timedelta(hours=57, minutes=15),
        ),
        # The same over the 23 hours of 14 March 2027.
        (
            datetime(2027, 3, 13, 12, tzinfo=PENNSYLVANIA),
            datetime(2027, 3, 15, 20, 15, tzinfo=PENNSYLVANIA),
            timedelta(hours=55, minutes=15),
        ),
    ],
)
def test_a_notification_lasts_the_true_time_to_a_kickoff_after_a_clock_change(
    now: datetime, kickoff: datetime, left: timedelta
) -> None:
    # Both in the one zone, as a watch's clock and a schedule just downloaded give them, where
    # Python takes one from the other by the clock's hands.
    held = expires(kickoff, now)

    assert held == left


@pytest.mark.parametrize(
    ("now", "ends"),
    [
        # Thursday 5:15 PM to Sunday 4:15 PM, once the clocks have gone back.
        (
            datetime(2026, 10, 29, 17, 15, tzinfo=PENNSYLVANIA),
            datetime(2026, 11, 1, 21, 15, tzinfo=UTC),
        ),
        # The same to 6:15 PM, once they have gone forward.
        (
            datetime(2027, 3, 11, 17, 15, tzinfo=PENNSYLVANIA),
            datetime(2027, 3, 14, 22, 15, tzinfo=UTC),
        ),
    ],
)
def test_a_wait_over_a_clock_change_ends_when_the_push_service_asked(
    now: datetime, ends: datetime
) -> None:
    until = wait_end(now, timedelta(0), timedelta(days=3))
    ready = ready_after(now, timedelta(0), timedelta(days=3))

    assert until == ends
    assert ready == ends


# Whether each look went well, which the watch's record tells the Settings page.


def test_a_failed_check_is_a_problem_until_a_check_goes_well() -> None:
    harness = Harness(SUNDAY - timedelta(minutes=70), SUNDAY - timedelta(minutes=40))
    harness.check_failures = [SleeperError("Sleeper answered 503")] * 2

    harness.run()

    # The looks between the tries, which only wait, do not say that it is over.
    assert harness.turns == [
        (eastern(20, 11, 50), True),
        (eastern(20, 12), False),
        (eastern(20, 12, 10), True),
    ]


def test_a_failed_check_is_no_problem_once_no_round_is_left() -> None:
    harness = Harness(MONDAY - LEAD, MONDAY + timedelta(hours=1))
    harness.check_failures = [SleeperError("Sleeper answered 503")] * 12

    harness.run()

    # The last try is 5 minutes before the kickoff.
    assert harness.turns == [(MONDAY - LEAD, False), (MONDAY - timedelta(minutes=5), True)]


def test_a_week_that_cannot_be_read_is_a_problem_until_it_can() -> None:
    harness = Harness(eastern(18, 12), eastern(18, 13))
    harness.week_failures = [SleeperError("Sleeper answered 503")]

    harness.run()

    assert harness.turns == [(eastern(18, 12), False), (eastern(18, 12, 5), True)]


@pytest.mark.parametrize(
    "week",
    [None, PastWeek(2026, None, "the 2026 regular season is over.")],
    ids=["offseason", "season over"],
)
def test_no_games_are_no_problem(week: PastWeek | None) -> None:
    harness = Harness(eastern(18, 12), eastern(18, 14))
    harness.week_at = lambda _: week

    harness.run()

    assert harness.turns == [(eastern(18, 12), True)]


def test_a_push_service_that_takes_nothing_is_no_problem_of_the_watch_s(store: Store) -> None:
    store.save_device(PHONE, SUNDAY - LEAD)
    harness = Harness(SUNDAY - LEAD, SUNDAY)
    harness.store = store
    harness.down = {PHONE.endpoint: MONDAY}

    harness.run()

    assert harness.sent != []
    assert harness.turns == [(SUNDAY - LEAD, True)]


@pytest.mark.parametrize("broken", [{"reads": 1}, {"writes": 1}, {"device_reads": 1}])
def test_a_check_the_store_fails_is_a_problem(tmp_path: Path, broken: dict[str, int]) -> None:
    store = FlakyStore(tmp_path / FILE_NAME, **broken)
    store.save_device(PHONE, SUNDAY - LEAD)
    harness = Harness(SUNDAY - LEAD, MONDAY)
    harness.store = store

    harness.run()

    assert harness.turns[0] == (SUNDAY - LEAD, False)
    assert harness.turns[-1][1] is True


def test_what_was_sent_that_cannot_be_read_is_a_problem_before_the_check_too(
    tmp_path: Path,
) -> None:
    start = SUNDAY - timedelta(hours=3)
    harness = Harness(start, start + timedelta(minutes=30))
    harness.store = FlakyStore(tmp_path / FILE_NAME, reads=1)

    harness.run()

    assert harness.turns == [(start, False), (start + timedelta(minutes=5), True)]


def test_devices_that_cannot_be_read_as_the_alerts_go_are_a_problem() -> None:
    harness = Harness(SUNDAY - LEAD, SUNDAY)
    harness.answers = [StoreError(UNUSABLE)]

    harness.run()

    assert harness.turns == [
        (SUNDAY - LEAD, False),
        (SUNDAY - LEAD + timedelta(minutes=5), True),
    ]


def test_a_watch_that_died_in_a_check_says_so_until_one_goes_well(tmp_path: Path) -> None:
    settings = Settings(
        sleeper_username=None, cache_dir=tmp_path / "cache", data_dir=tmp_path / "data"
    )

    def alerts_watch(start: datetime, until: datetime) -> Harness:
        harness = Harness(start, until)
        harness.record = Recorder(settings.data_dir, ALERTS, harness.clock)
        return harness

    # Killed for its memory, say, in the check before the 1 PM games, and at each start
    # after, until they kick off.
    for start in (SUNDAY - LEAD - timedelta(minutes=5), SUNDAY - timedelta(minutes=1)):
        dying = alerts_watch(start, SUNDAY)
        dying.check_failures = [MemoryError()]
        with pytest.raises(MemoryError):
            dying.run()
    # Then no round is due until the 4:05 PM games' check, at 3:05 PM.
    again = alerts_watch(SUNDAY + timedelta(minutes=1), eastern(20, 16))
    between: list[ServiceLine] = []
    again.events = [
        (eastern(20, 14, 30), lambda: between.extend(service_lines(settings, again.now)))
    ]
    again.run()
    after = service_lines(settings, again.now)

    assert again.turns == [(SUNDAY + timedelta(minutes=1), False), (eastern(20, 15, 5), True)]
    assert [(line.flagged, line.running) for line in between] == [(True, True)]
    assert "has had a problem since Sun Dec 20, 11:55 AM EST." in between[0].text
    assert [line.flagged for line in after] == [False]
