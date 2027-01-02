"""The digest watch, with a clock the tests move on in place of sleeping, a store in the
test's own folder, and stand-ins for Sleeper, nflverse and the devices: where a test says,
the real notifier and web push, sending to stand-ins for the push services. Every league and
device here is made up."""

from collections.abc import Callable, Sequence
from datetime import datetime, timedelta
from pathlib import Path

import httpx
import pytest

from sportstools.api.notifications import TEST, TEST_LIFE
from sportstools.projections.models import Game, Schedule
from sportstools.projections.nflverse import NflverseError
from sportstools.push.at_once import send_at_once
from sportstools.push.digest import DIGEST_PAGE, tag
from sportstools.push.digest_watch import DEFAULT_LEAD, DigestWatch, owed_tag, span, waited_tag
from sportstools.push.notify import Notification, Notifier, Sent
from sportstools.push.watch import (
    WAITS,
    WeekGames,
    expires,
    wait_prefix,
    wait_tag,
    week_tag,
)
from sportstools.push.webpush import PushKey, Subscription, device_name
from sportstools.sleeper import SleeperError
from sportstools.store import FILE_NAME, Store, StoreError
from sportstools.weekly import PastWeek
from tests.push.test_lineup import MONDAY, SCHEDULE, THURSDAY, eastern
from tests.push.test_watch import REFUSALS, SLOW_DOWN
from tests.push.test_webpush import RFC_RECEIVER, RFC_SECRET

WATCHING = (
    "Watching for the weekly digest. Each week's is sent 3 hours before its first kickoff to "
    "each device with notifications turned on. Stop with Ctrl+C."
)
SENT = Sent("Sent to 1 device.", reached=1)
# Three hours before Thursday night's kickoff, the first of week 15.
DUE = THURSDAY - DEFAULT_LEAD
HEADING = (
    "The week 15 digest at Thu Dec 17, 5:15 PM EST, before the first kickoff at Thu Dec 17, "
    "8:15 PM EST"
)
WAITING = "The week is read again every 30 minutes."
CHRISTMAS = eastern(25, 13)


# How many looks at the week in a row with no wait between them fail a test: a send is
# followed by one, never by dozens.
AT_ONCE = 50


class Harness:
    """The watch's stand-ins: a clock that sleeping moves on, a week, the digest and the
    devices. Sleeping past `until` stops the watch, as Ctrl+C would."""

    def __init__(self, start: datetime, until: datetime, store: Store | None) -> None:
        self.now = start
        self.until = until
        self.store = store
        self.lines: list[str] = []
        self.sleeps: list[float] = []
        self.built: list[datetime] = []
        self.sent: list[tuple[Notification, datetime]] = []
        # The endpoints each digest was sent to, or None when the watch left that to the
        # notifier, to every device.
        self.sent_to: list[tuple[str, ...] | None] = []
        # The week it is at a time: week 15 unless a test says otherwise.
        self.week_at: Callable[[datetime], WeekGames | PastWeek | None] = lambda _: WeekGames(
            2026, 15, SCHEDULE
        )
        # Whether there is a digest to send, and what the next reads and sends fail with,
        # or answer, in turn.
        self.anything = True
        self.week_failures: list[Exception] = []
        self.build_failures: list[Exception] = []
        # Whether Sleeper does not give what a league's chances rest on.
        self.chances_missing = False
        self.answers: list[Sent | Exception] = []
        # Where a test says, what is sent goes through the real notifier and web push to
        # these stand-ins for the push services, once `answers` has none left.
        self.services: PushServices | None = None
        # Whether the first look went well, and each time that changed.
        self.turns: list[tuple[datetime, bool]] = []
        # What else happens at a time, in order, at the watch's first look at the week from
        # then: as a device turning notifications off in the app, or a store failing.
        self.events: list[tuple[datetime, Callable[[], object]]] = []
        # What happens at a time while the watch sleeps, in order, with the clock at that
        # time: as the web app's Send a test between the watch's tries.
        self.asleep: list[tuple[datetime, Callable[[], object]]] = []

    def clock(self) -> datetime:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        # A watch that looks again at once, time after time, would never get to `until`.
        if self.sleeps[-AT_ONCE:] == [0] * AT_ONCE:
            pytest.fail(f"The watch looked again at once {AT_ONCE} times in a row.")
        moment = self.now + timedelta(seconds=seconds)
        while self.asleep and self.asleep[0][0] <= min(moment, self.until):
            at, happen = self.asleep.pop(0)
            self.now = max(self.now, at)
            happen()
        if moment > self.until:
            raise KeyboardInterrupt
        self.now = moment

    def read_week(self) -> WeekGames | PastWeek | None:
        while self.events and self.events[0][0] <= self.now:
            self.events.pop(0)[1]()
        if self.week_failures:
            raise self.week_failures.pop(0)
        return self.week_at(self.now)

    def build(self, games: WeekGames, now: datetime, every_chance: bool) -> Notification | None:
        if self.build_failures:
            raise self.build_failures.pop(0)
        if self.chances_missing and every_chance:
            raise SleeperError("no matchups")
        self.built.append(now)
        if not self.anything:
            return None
        return Notification(
            f"Week {games.week}: no changes to make",
            "Main League: No changes to make.",
            DIGEST_PAGE,
            tag(games.season, games.week),
        )

    def send(
        self,
        notification: Notification,
        kickoff: datetime,
        *,
        to: Sequence[Subscription] | None = None,
    ) -> Sent:
        self.sent.append((notification, kickoff))
        self.sent_to.append(None if to is None else tuple(device.endpoint for device in to))
        if self.answers:
            answer = self.answers.pop(0)
        elif self.services is not None:
            notifier = Notifier(
                PushKey.generate(), None, self.store, http=self.services.client, clock=self.seconds
            )
            answer = notifier.send(notification, expires(kickoff, self.now), to=to)
        else:
            answer = SENT
        if isinstance(answer, Exception):
            raise answer
        return answer

    def seconds(self) -> float:
        """The time now, in seconds since 1970, as the notifier takes it."""
        return self.now.timestamp()

    def looked(self, wait: timedelta, well: bool) -> timedelta:
        """Keep whether a look went well, where that is not as the look before's was."""
        if not self.turns or self.turns[-1][1] != well:
            self.turns.append((self.now, well))
        return wait

    def run(self, lead: timedelta = DEFAULT_LEAD) -> list[str]:
        watch = DigestWatch(
            self.read_week,
            self.build,
            self.send,
            self.store,
            lead=lead,
            clock=self.clock,
            sleep=self.sleep,
            say=self.lines.append,
            after=self.looked,
        )
        with pytest.raises(KeyboardInterrupt):
            watch.run()
        return self.lines


class PushServices:
    """Stand-ins for the devices' push services, which the real notifier and web push send
    to: each answers a device with the next of the answers it has for it, and with 201 once
    none is left, and keeps each request, with when it came. Each request takes `slow` to be
    answered, which moves the harness's clock on. What `during` holds for a device happens
    before its next request is answered, as the alerts watch keeping a wait."""

    def __init__(self, harness: Harness) -> None:
        self.harness = harness
        self.answers: dict[str, list[httpx.Response]] = {}
        self.requests: list[tuple[httpx.Request, datetime]] = []
        self.slow = timedelta(0)
        self.during: dict[str, Callable[[], object]] = {}

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append((request, self.harness.now))
        self.harness.now += self.slow
        if (meanwhile := self.during.pop(str(request.url), None)) is not None:
            meanwhile()
        answers = self.answers.get(str(request.url), [])
        return answers.pop(0) if answers else httpx.Response(201)

    def client(self) -> httpx.Client:
        return httpx.Client(transport=httpx.MockTransport(self.handler))

    def times(self, device: Subscription) -> list[datetime]:
        """When each request to a device came."""
        return [moment for request, moment in self.requests if str(request.url) == device.endpoint]

    def ttls(self, device: Subscription) -> list[str]:
        """How long each request to a device asked its push service to hold it, in seconds."""
        return [
            request.headers["TTL"]
            for request, _ in self.requests
            if str(request.url) == device.endpoint
        ]


# Made-up devices, at the push services' own hosts, with RFC 8291's example keys.
PHONE = Subscription("https://fcm.googleapis.com/fcm/send/made-up-phone", RFC_RECEIVER, RFC_SECRET)
LAPTOP = Subscription(
    "https://wns2-by3p.notify.windows.com/w/?token=made-up-laptop", RFC_RECEIVER, RFC_SECRET
)
TABLET = Subscription(
    "https://updates.push.services.mozilla.com/wpush/v2/made-up-tablet", RFC_RECEIVER, RFC_SECRET
)


def pushed(start: datetime, until: datetime, store: Store) -> tuple[Harness, PushServices]:
    """A harness from `start` to `until`, keeping what it sent in `store`, with the phone and
    the laptop turned on before the week, whose digests go through the real notifier to
    stand-ins for the push services."""
    store.save_device(PHONE, THURSDAY - timedelta(days=3))
    store.save_device(LAPTOP, THURSDAY - timedelta(days=3))
    harness = Harness(start, until, store)
    services = PushServices(harness)
    harness.services = services
    return harness, services


def owed_rows(store: Store) -> list[str]:
    """What the store keeps that devices are owed of week 15's digest."""
    return store.sent_tags("digest-2026-15-owed-")


class FlakyStore(Store):
    """A store whose reads or writes of what was sent fail, as a full disk or a broken file
    would make them."""

    def __init__(self, path: Path, *, reads: int = 0, writes: int = 0, failing: str = "") -> None:
        super().__init__(path)
        # How many reads of what was sent, and writes of it, fail in turn before the rest
        # work.
        self.reads = reads
        self.writes = writes
        # What the tags whose writes fail begin with: any, unless a test says.
        self.failing = failing
        self.device_reads = 0
        # How many reads of the waits push services asked for fail in turn.
        self.wait_reads = 0

    def devices(self) -> list[Subscription]:
        if self.device_reads:
            self.device_reads -= 1
            raise StoreError("the store at /data could not be used (OperationalError).")
        return super().devices()

    def sent_times(self, prefix: str) -> dict[str, datetime]:
        if self.wait_reads and prefix == WAITS:
            self.wait_reads -= 1
            raise StoreError("the store at /data could not be used (OperationalError).")
        return super().sent_times(prefix)

    def sent_at(self, tag: str) -> datetime | None:
        if self.reads:
            self.reads -= 1
            raise StoreError("the store at /data could not be used (OperationalError).")
        return super().sent_at(tag)

    def save_sent(self, tag: str, now: datetime, *, replacing: str | None = None) -> None:
        if self.writes and tag.startswith(self.failing):
            self.writes -= 1
            raise StoreError("the store at /data could not be used (OperationalError).")
        super().save_sent(tag, now, replacing=replacing)


@pytest.fixture
def store(tmp_path: Path) -> Store:
    return Store(tmp_path / FILE_NAME)


def test_the_digest_is_sent_once_three_hours_before_the_week_s_first_kickoff(
    store: Store,
) -> None:
    harness = Harness(eastern(17, 12), MONDAY, store)

    assert harness.run() == [
        WATCHING,
        (
            "Next digest at Thu Dec 17, 5:15 PM EST, before the week's first kickoff at Thu Dec "
            "17, 8:15 PM EST."
        ),
        (
            f"{HEADING}:\n"
            "Week 15: no changes to make\n"
            "Main League: No changes to make.\n"
            "Sent to 1 device."
        ),
        f"The week 15 digest was sent at Thu Dec 17, 5:15 PM EST. {WAITING}",
    ]
    # It is of use until the week's last kickoff, on Monday night.
    assert [(sent.tag, kickoff) for sent, kickoff in harness.sent] == [("digest-2026-15", MONDAY)]
    assert harness.built == [DUE]
    assert store.sent_at("digest-2026-15") == DUE
    # It wakes at least every half hour while it waits.
    assert max(harness.sleeps) == 30 * 60


def test_the_watch_started_again_does_not_send_it_twice(store: Store) -> None:
    store.save_sent("digest-2026-15", DUE)
    harness = Harness(DUE + timedelta(minutes=5), THURSDAY, store)

    assert harness.run() == [
        WATCHING,
        f"The week 15 digest was sent at Thu Dec 17, 5:15 PM EST. {WAITING}",
    ]
    assert harness.built == []


def test_a_watch_started_inside_the_lead_sends_at_once(store: Store) -> None:
    harness = Harness(THURSDAY - timedelta(minutes=40), THURSDAY, store)

    lines = harness.run(lead=timedelta(minutes=90))

    assert lines[0].startswith("Watching for the weekly digest. Each week's is sent 90 minutes ")
    assert lines[1].startswith("The week 15 digest at Thu Dec 17, 7:35 PM EST, before the first ")
    assert harness.sleeps[0] == 0


def test_a_watch_started_after_the_first_kickoff_leaves_the_week_out(store: Store) -> None:
    harness = Harness(THURSDAY + timedelta(minutes=1), THURSDAY + timedelta(hours=2), store)

    assert harness.run() == [
        WATCHING,
        f"The first game of week 15 has kicked off, so its digest is left out. {WAITING}",
    ]
    assert harness.sent == []


def test_leagues_that_cannot_be_read_are_tried_again_while_there_is_time(store: Store) -> None:
    harness = Harness(DUE, THURSDAY, store)
    harness.build_failures = [SleeperError("Sleeper answered 503"), NflverseError("no data")]

    lines = harness.run()

    assert lines[1:4] == [
        (
            f"{HEADING}: the leagues cannot be read now (Sleeper answered 503). Tried again in "
            "5 minutes."
        ),
        (
            "Next digest at Thu Dec 17, 5:20 PM EST, before the week's first kickoff at Thu Dec "
            "17, 8:15 PM EST."
        ),
        (
            "The week 15 digest at Thu Dec 17, 5:20 PM EST, before the first kickoff at Thu Dec "
            "17, 8:15 PM EST: the leagues cannot be read now (no data). Tried again in 5 minutes."
        ),
    ]
    assert lines[5].endswith("Sent to 1 device.")
    assert harness.built == [DUE + timedelta(minutes=10)]


def test_a_digest_that_cannot_be_built_is_tried_until_the_first_kickoff(store: Store) -> None:
    harness = Harness(DUE, THURSDAY, store)
    harness.build_failures = [SleeperError("down")] * 40

    lines = harness.run()

    # Every 5 minutes from 5:15 to 8:10, as a round of lineup alerts is tried until its
    # kickoff: not three times, since the owner's decision of 2026-12-22.
    ends = [line.rsplit(". ", 1)[-1] for line in lines if line.startswith(HEADING[:22])]
    assert ends == [*["Tried again in 5 minutes."] * 35, "Not tried again this week."]
    assert lines[-1] == f"Nothing more is sent for week 15. {WAITING}"
    assert harness.sent == []
    # Not sent, so not kept as sent: the watch started again tries once more.
    assert store.sent_at("digest-2026-15") is None

    late = Harness(THURSDAY - timedelta(minutes=4), THURSDAY, store)
    late.build_failures = [SleeperError("down")]
    assert late.run()[1].endswith("Not tried again this week.")


@pytest.mark.parametrize(
    ("start", "lead", "sent"),
    [
        pytest.param(DUE, DEFAULT_LEAD, DUE + timedelta(minutes=30), id="for half an hour"),
        pytest.param(
            DUE + timedelta(minutes=50), DEFAULT_LEAD, DUE + timedelta(minutes=50), id="not later"
        ),
        pytest.param(
            THURSDAY - timedelta(minutes=10),
            timedelta(minutes=10),
            THURSDAY - timedelta(minutes=5),
            id="not past the last try",
        ),
    ],
)
def test_it_waits_a_while_for_a_league_s_chances_then_goes_without(
    store: Store, start: datetime, lead: timedelta, sent: datetime
) -> None:
    harness = Harness(start, THURSDAY, store)
    harness.chances_missing = True

    lines = harness.run(lead)

    waited = [line for line in lines if "the leagues cannot be read now (no matchups)" in line]
    assert len(waited) == (sent - start) // timedelta(minutes=5)
    assert harness.built == [sent]
    assert store.sent_at("digest-2026-15") == sent


def test_a_digest_no_device_got_is_sent_again(store: Store) -> None:
    harness = Harness(DUE, THURSDAY, store)
    harness.answers = [
        Sent("Not sent: its push service answered HTTP 503.", again=True),
        StoreError("the store at /data could not be used (OperationalError)."),
    ]

    lines = harness.run()

    assert [line.splitlines()[-1] for line in lines if line.startswith(HEADING[:22])] == [
        "Not sent: its push service answered HTTP 503. Tried again in 5 minutes.",
        (
            "Not sent: the devices cannot be read (the store at /data could not be used "
            "(OperationalError)). Tried again in 5 minutes."
        ),
        "Sent to 1 device.",
    ]
    assert len(harness.sent) == 3
    assert store.sent_at("digest-2026-15") == DUE + timedelta(minutes=10)


def test_a_digest_without_a_device_to_go_to_is_not_kept_as_sent(store: Store) -> None:
    harness = Harness(DUE, THURSDAY, store)
    harness.answers = [Sent("Not sent: no key for notifications is set.")]

    lines = harness.run()

    assert lines[1].endswith("Not sent: no key for notifications is set.")
    assert lines[2] == f"Nothing more is sent for week 15. {WAITING}"
    assert len(harness.sent) == 1
    assert store.sent_at("digest-2026-15") is None


def test_with_no_lineup_that_decides_anything_there_is_nothing_to_send(store: Store) -> None:
    harness = Harness(DUE, THURSDAY, store)
    harness.anything = False

    assert harness.run()[1:] == [
        f"{HEADING}: you have no team whose lineup decides anything this week, so there is "
        "nothing to send.",
        f"Nothing more is sent for week 15. {WAITING}",
    ]
    assert harness.sent == []


def test_without_a_store_what_was_sent_is_kept_in_memory() -> None:
    harness = Harness(DUE, THURSDAY, None)

    lines = harness.run()

    assert lines[1].endswith("Sent to 1 device.")
    assert lines[2] == f"Nothing more is sent for week 15. {WAITING}"
    assert len(harness.sent) == 1


def test_a_store_that_cannot_be_read_is_read_again_shortly(tmp_path: Path) -> None:
    harness = Harness(DUE, THURSDAY, FlakyStore(tmp_path / FILE_NAME, reads=1))

    lines = harness.run()

    assert lines[1] == (
        "What was sent cannot be read now (the store at /data could not be used "
        "(OperationalError)), so it is read again in 5 minutes."
    )
    assert harness.sleeps[0] == 5 * 60
    assert lines[2].startswith("The week 15 digest at Thu Dec 17, 5:20 PM EST")


def test_a_digest_that_cannot_be_kept_as_sent_says_so(tmp_path: Path) -> None:
    harness = Harness(DUE, THURSDAY, FlakyStore(tmp_path / FILE_NAME, writes=1))

    lines = harness.run()

    assert lines[1].endswith(
        "Sent to 1 device. It cannot be kept as sent (the store at /data could not be used "
        "(OperationalError)), so the watch started again may send it again."
    )
    # This run still knows it sent it.
    assert lines[2] == f"Nothing more is sent for week 15. {WAITING}"
    assert len(harness.sent) == 1


def test_a_week_that_cannot_be_read_is_read_again_shortly(store: Store) -> None:
    harness = Harness(DUE - timedelta(minutes=3), DUE, store)
    harness.week_failures = [SleeperError("Sleeper answered 502")]

    lines = harness.run()

    assert lines[1] == (
        "The week's games cannot be read now (Sleeper answered 502), so they are read again "
        "in 5 minutes."
    )
    assert harness.sleeps[0] == 5 * 60


def test_without_games_or_kickoff_times_it_waits_and_says_so_once(store: Store) -> None:
    harness = Harness(eastern(17, 12), eastern(17, 14), store)
    harness.week_at = lambda _: None

    assert harness.run() == [
        WATCHING,
        f"There are no NFL games this week. {WAITING}",
    ]
    assert harness.sleeps == [30 * 60] * 5

    untimed = Harness(eastern(17, 12), eastern(17, 13), store)
    untimed.week_at = lambda _: WeekGames(2026, 15, Schedule([Game(2026, 15, "NYJ", "NE")]))
    assert untimed.run()[1] == f"No game of week 15 has a kickoff time yet. {WAITING}"


def test_once_the_season_is_over_it_waits_and_says_so_once(store: Store) -> None:
    harness = Harness(eastern(17, 12), eastern(17, 14), store)
    harness.week_at = lambda _: PastWeek(2026, None, "the 2026 regular season is over.")

    assert harness.run() == [WATCHING, f"The 2026 regular season is over. {WAITING}"]
    assert harness.sleeps == [30 * 60] * 5
    assert (harness.built, harness.sent) == ([], [])


def test_a_new_week_starts_its_tries_afresh(store: Store) -> None:
    harness = Harness(DUE, CHRISTMAS, store)
    # Week 15 is given up on after its 36 tries, and week 16's first fails too.
    harness.build_failures = [SleeperError("down")] * 37
    next_week = WeekGames(2026, 16, Schedule([*SCHEDULE.games]))
    this_week = WeekGames(2026, 15, SCHEDULE)
    # Sleeper starts week 16 on the Tuesday.
    harness.week_at = lambda now: this_week if now < eastern(22, 12) else next_week

    lines = harness.run()

    assert "Next digest at Fri Dec 25, 10:00 AM EST, before the week's first kickoff at Fri " in (
        "\n".join(lines)
    )
    assert (
        "The week 16 digest at Fri Dec 25, 10:00 AM EST, before the first kickoff at Fri Dec 25, "
        "1:00 PM EST: the leagues cannot be read now (down). Tried again in 5 minutes."
    ) in lines
    assert lines[-1].startswith("The week 16 digest was sent at Fri Dec 25, 10:05 AM EST.")
    assert [sent.tag for sent, _ in harness.sent] == ["digest-2026-16"]
    # Week 16's one game is both its first kickoff and its last.
    assert harness.sent[0][1] == CHRISTMAS


# The digest as the harness builds it, and as a line shows it.
DIGEST = "Week 15: no changes to make\nMain League: No changes to make."
# What the line says first of a copy at 5:20, for one device.
AGAIN = (
    "The week 15 digest at Thu Dec 17, 5:20 PM EST, before the first kickoff at Thu Dec 17, "
    "8:15 PM EST, again, for 1 device whose push service could not take it:"
)
# While a device is owed it, what comes next is a copy for it alone.
NEXT_COPY = "Next copy of the digest, for 1 device whose push service could not take it, at"
NEXT_AT_5_20 = (
    f"{NEXT_COPY} Thu Dec 17, 5:20 PM EST, before the week's first kickoff at Thu Dec 17, 8:15 "
    "PM EST."
)
SENT_AT_5_15 = f"The week 15 digest was sent at Thu Dec 17, 5:15 PM EST. {WAITING}"
NOTHING_MORE = f"Nothing more is sent for week 15. {WAITING}"


def test_a_device_whose_push_service_could_not_take_it_gets_it_again_alone(store: Store) -> None:
    harness, services = pushed(DUE, THURSDAY, store)
    services.answers = {LAPTOP.endpoint: [httpx.Response(500)]}

    lines = harness.run()

    # As the owner chose on 2026-12-22, the laptop alone gets the same digest 5 minutes on,
    # and the phone, which had it, nothing more.
    assert lines[1:] == [
        (
            f"{HEADING}:\n{DIGEST}\n"
            "Sent to 1 of 2 devices. Not sent to 1: its push service answered HTTP 500. Tried "
            "again for 1 device in 5 minutes."
        ),
        NEXT_AT_5_20,
        f"{AGAIN}\n{DIGEST}\nSent to 1 device.",
        SENT_AT_5_15,
    ]
    assert harness.sent_to == [None, (LAPTOP.endpoint,)]
    assert services.times(PHONE) == [DUE]
    assert services.times(LAPTOP) == [DUE, DUE + timedelta(minutes=5)]
    # It is not built again, and the copy is held until the week's last kickoff too.
    assert harness.built == [DUE]
    assert harness.sent[1] == harness.sent[0]
    week = MONDAY - DUE
    assert services.ttls(LAPTOP) == [
        str(int(week.total_seconds())),
        str(int((week - timedelta(minutes=5)).total_seconds())),
    ]
    assert store.sent_at("digest-2026-15") == DUE
    assert owed_rows(store) == []


@pytest.mark.parametrize(("status", "why"), REFUSALS)
def test_a_device_whose_push_service_refused_it_is_not_sent_it_again(
    store: Store, status: int, why: str
) -> None:
    harness, services = pushed(DUE, THURSDAY, store)
    # The phone's push service refuses it for good, and the laptop's cannot take it now.
    services.answers = {
        PHONE.endpoint: [httpx.Response(status)],
        LAPTOP.endpoint: [httpx.Response(500)],
    }

    lines = harness.run()

    assert lines[1:] == [
        (
            f"{HEADING}:\n{DIGEST}\n"
            f"Not sent: its push service answered HTTP {status}, {why}; its push service answered "
            "HTTP 500. Tried again for 1 device in 5 minutes. Not tried again for 1 device, since "
            "its push service refused it."
        ),
        NEXT_AT_5_20,
        f"{AGAIN}\n{DIGEST}\nSent to 1 device.",
        f"The week 15 digest was sent at Thu Dec 17, 5:20 PM EST. {WAITING}",
    ]
    # The phone is sent it once, where the digest's three tries to every device sent it
    # three times before.
    assert services.times(PHONE) == [DUE]
    assert services.times(LAPTOP) == [DUE, DUE + timedelta(minutes=5)]
    assert store.sent_at("digest-2026-15") == DUE + timedelta(minutes=5)


@pytest.mark.parametrize(
    ("status", "why"),
    [
        (429, "its push service answered HTTP 429, which is taking no more notifications for now"),
        # As a 429, as the owner chose on 2026-12-22.
        (503, "its push service answered HTTP 503"),
    ],
)
def test_a_device_whose_push_service_asks_to_wait_is_sent_it_no_sooner(
    store: Store, status: int, why: str
) -> None:
    harness, services = pushed(DUE, THURSDAY, store)
    services.answers = {LAPTOP.endpoint: [httpx.Response(status, headers={"Retry-After": "900"})]}

    lines = harness.run()

    assert lines[1:4] == [
        (
            f"{HEADING}:\n{DIGEST}\n"
            f"Sent to 1 of 2 devices. Not sent to 1: {why}. Tried again for 1 device at Thu Dec "
            "17, 5:30 PM EST, as its push service asked."
        ),
        (
            f"{NEXT_COPY} Thu Dec 17, 5:30 PM EST, before the week's first kickoff at Thu "
            "Dec 17, 8:15 PM EST."
        ),
        (
            "The week 15 digest at Thu Dec 17, 5:30 PM EST, before the first kickoff at Thu Dec "
            "17, 8:15 PM EST, again, for 1 device whose push service could not take it:\n"
            f"{DIGEST}\nSent to 1 device."
        ),
    ]
    assert services.times(LAPTOP) == [DUE, DUE + timedelta(minutes=15)]
    # For every week, so the alerts watch keeps to it too.
    assert store.sent_tags(WAITS) == [
        wait_tag(device_name(LAPTOP.endpoint), DUE + timedelta(minutes=15))
    ]


def test_a_429_that_asks_for_no_time_is_kept_as_a_wait_until_the_next_try(store: Store) -> None:
    harness, services = pushed(DUE, THURSDAY, store)
    services.answers = {LAPTOP.endpoint: [httpx.Response(429)]}

    lines = harness.run()

    assert lines[1].endswith("Tried again for 1 device in 5 minutes.")
    assert services.times(LAPTOP) == [DUE, DUE + timedelta(minutes=5)]
    assert store.sent_tags(WAITS) == [
        wait_tag(device_name(LAPTOP.endpoint), DUE + timedelta(minutes=5))
    ]


# The web app's Send a test to the laptop while the wait its push service asked for at 5:15
# is on, and at 5:17, once it is over, before the watch's next try.
@pytest.mark.parametrize(
    ("at", "said", "times"),
    [
        (
            DUE + timedelta(seconds=30),
            "Not sent: its push service asked to wait, and the wait ends at Thu Dec 17, 5:16 PM "
            "EST.",
            [DUE, DUE + timedelta(minutes=5)],
        ),
        (
            DUE + timedelta(minutes=2),
            "Sent to 1 device.",
            [DUE, DUE + timedelta(minutes=2), DUE + timedelta(minutes=5)],
        ),
    ],
)
def test_a_test_sent_once_the_wait_its_push_service_asked_the_watch_for_ends_goes(
    store: Store, at: datetime, said: str, times: list[datetime]
) -> None:
    harness, services = pushed(DUE, THURSDAY, store)
    # The digest goes at 5:15, and the laptop's push service asks to wait a minute.
    services.answers = {LAPTOP.endpoint: [httpx.Response(429, headers={"Retry-After": "60"})]}
    tests: list[str] = []
    harness.asleep = [(at, sent_a_test(harness, services, LAPTOP, tests))]

    lines = harness.run()

    # The watch keeps the wait the push service asked for, to 5:16, so the test keeps to it
    # alone, and names its end: once it is over, the test goes. The watch's own copy waits
    # for its next try at 5:20 all the same, as the owner chose on 2026-12-22.
    assert lines[1].endswith(f"Not sent to 1: {SLOW_DOWN}. Tried again for 1 device in 5 minutes.")
    assert [line for line in lines if "again, for" in line] == [
        f"{AGAIN}\n{DIGEST}\nSent to 1 device."
    ]
    assert tests == [said]
    assert services.times(LAPTOP) == times
    laptop = device_name(LAPTOP.endpoint)
    assert store.sent_tags(WAITS) == [wait_tag(laptop, DUE + timedelta(minutes=1))]


def sent_a_test(
    harness: Harness, services: PushServices, device: Subscription, said: list[str]
) -> Callable[[], None]:
    """The web app's Send a test to a device, as it sends one, keeping to the waits the
    watches keep, through the real notifier to the stand-ins for the push services, at the
    harness's time when it is made. What it says is added to `said`."""

    def send() -> None:
        notifier = Notifier(
            PushKey.generate(), None, harness.store, http=services.client, clock=harness.seconds
        )
        sent = send_at_once(notifier, TEST, TEST_LIFE, to=[device], clock=harness.clock)
        said.append(sent.text)

    return send


# With no Retry-After too, whose wait ends at the next try.
@pytest.mark.parametrize(
    ("retry_after", "said", "minutes"),
    [
        ("900", "at Thu Dec 17, 5:30 PM EST, as its push service asked.", 15),
        (None, "in 5 minutes.", 5),
    ],
)
def test_with_a_clock_that_reads_parts_of_a_second_a_wait_ends_at_the_try_it_names(
    store: Store, retry_after: str | None, said: str, minutes: int
) -> None:
    # As the real clock does: the digest goes a quarter of a second past 5:15.
    start = DUE + timedelta(milliseconds=250)
    harness, services = pushed(start, THURSDAY, store)
    headers = {} if retry_after is None else {"Retry-After": retry_after}
    services.answers = {LAPTOP.endpoint: [httpx.Response(429, headers=headers)]}

    lines = harness.run()

    # The wait ends on a whole second, as the store keeps it, so the copy goes then, and is
    # not held back again at a try a second before it.
    until = DUE + timedelta(minutes=minutes, seconds=1)
    assert lines[1].endswith(f"Tried again for 1 device {said}")
    assert [line for line in lines if "again, for" in line] == [
        (
            f"The week 15 digest at Thu Dec 17, 5:{15 + minutes} PM EST, before the first "
            "kickoff at Thu Dec 17, 8:15 PM EST, again, for 1 device whose push service could "
            f"not take it:\n{DIGEST}\nSent to 1 device."
        ),
    ]
    assert services.times(LAPTOP) == [start, until]
    assert store.sent_tags(WAITS) == [wait_tag(device_name(LAPTOP.endpoint), until)]


def test_with_a_clock_that_reads_parts_of_a_second_a_device_that_failed_is_tried_with_one_waiting(
    store: Store,
) -> None:
    start = DUE + timedelta(milliseconds=250)
    harness, services = pushed(start, THURSDAY, store)
    # The phone's push service fails, and the laptop's asks to wait, for no time.
    services.answers = {
        PHONE.endpoint: [httpx.Response(500)],
        LAPTOP.endpoint: [httpx.Response(429)],
    }

    lines = harness.run()

    # The phone is tried at the next try, on a whole second, as the laptop's wait ends: with
    # one copy for both, not two a second apart.
    again = DUE + timedelta(minutes=5, seconds=1)
    assert lines[1].endswith(
        "Not sent: its push service answered HTTP 500; its push service answered HTTP 429, "
        "which is taking no more notifications for now. Tried again for 2 devices in 5 minutes."
    )
    assert [line for line in lines if "again, for" in line] == [
        (
            "The week 15 digest at Thu Dec 17, 5:20 PM EST, before the first kickoff at Thu Dec "
            "17, 8:15 PM EST, again, for 2 devices whose push services could not take it:\n"
            f"{DIGEST}\nSent to 2 devices."
        ),
    ]
    assert services.times(PHONE) == services.times(LAPTOP) == [start, again]


def test_a_429_that_asks_for_no_time_leaves_a_later_wait_the_alerts_watch_kept_as_it_is(
    store: Store,
) -> None:
    harness, services = pushed(DUE, THURSDAY, store)
    # While the laptop's push service has the digest, which it answers with a 429 that asks
    # for no time, the alerts watch, sending at about the same time, is asked to wait until
    # 5:40, and keeps it.
    services.answers = {LAPTOP.endpoint: [httpx.Response(429)]}
    services.during = {LAPTOP.endpoint: lambda: asked_to_wait(store, LAPTOP, AT_5_40, at=DUE)}

    lines = harness.run()

    # So the store keeps 5:40, as the owner kept on 2026-12-23, and the laptop is sent
    # nothing sooner.
    assert lines[1].endswith("Tried again for 1 device in 5 minutes.")
    assert lines[3] == (
        f"{AGAIN} nothing is sent now. Held back from 1 device until Thu Dec 17, 5:40 PM EST, as "
        "its push service asked."
    )
    assert services.times(LAPTOP) == [DUE, AT_5_40]
    assert store.sent_tags(WAITS) == [wait_tag(device_name(LAPTOP.endpoint), AT_5_40)]


def test_a_copy_is_tried_no_sooner_than_asked_though_a_shorter_wait_was_kept_since(
    store: Store,
) -> None:
    harness, services = pushed(DUE, THURSDAY, store)
    # At 5:15 the laptop's push service asks to wait 30 minutes, and then the alerts watch,
    # whose request to the laptop was on its way, keeps that it asked to wait until 5:25.
    services.answers = {LAPTOP.endpoint: [httpx.Response(429, headers={"Retry-After": "1800"})]}
    at, shorter = DUE + timedelta(minutes=5), DUE + timedelta(minutes=10)
    harness.events = [(at, lambda: asked_to_wait(store, LAPTOP, shorter, at=at))]

    lines = harness.run()

    # The store keeps the shorter one, kept last, but the copy waits for the time this
    # watch's own push service asked.
    assert lines[1].endswith(
        "Tried again for 1 device at Thu Dec 17, 5:45 PM EST, as its push service asked."
    )
    assert services.times(LAPTOP) == [DUE, DUE + timedelta(minutes=30)]
    assert store.sent_tags(WAITS) == [wait_tag(device_name(LAPTOP.endpoint), shorter)]


def test_each_device_owed_it_is_sent_it_when_it_may_be(store: Store) -> None:
    harness, services = pushed(DUE, THURSDAY, store)
    # The phone's push service cannot take it now, and the laptop's asks to wait 15 minutes.
    services.answers = {
        PHONE.endpoint: [httpx.Response(500)],
        LAPTOP.endpoint: [httpx.Response(429, headers={"Retry-After": "900"})],
    }

    lines = harness.run()

    copies = [line for line in lines if "again, for" in line]
    assert lines[1].endswith(
        "Tried again for 1 device in 5 minutes. Tried again for 1 device at Thu Dec 17, 5:30 PM "
        "EST, as its push service asked."
    )
    assert copies == [
        f"{AGAIN}\n{DIGEST}\nSent to 1 device.",
        (
            "The week 15 digest at Thu Dec 17, 5:30 PM EST, before the first kickoff at Thu Dec "
            "17, 8:15 PM EST, again, for 1 device whose push service could not take it:\n"
            f"{DIGEST}\nSent to 1 device."
        ),
    ]
    assert harness.sent_to == [None, (PHONE.endpoint,), (LAPTOP.endpoint,)]
    assert store.sent_at("digest-2026-15") == DUE + timedelta(minutes=5)


def test_a_device_whose_push_service_asks_to_wait_past_the_first_kickoff_is_not_sent_it(
    store: Store,
) -> None:
    harness, services = pushed(DUE, THURSDAY, store)
    # Three hours, until the first kickoff.
    services.answers = {LAPTOP.endpoint: [httpx.Response(429, headers={"Retry-After": "10800"})]}

    lines = harness.run()

    assert lines[1:] == [
        (
            f"{HEADING}:\n{DIGEST}\n"
            "Sent to 1 of 2 devices. Not sent to 1: its push service answered HTTP 429, which is "
            "taking no more notifications for now. Not sent to 1 device, since its push service "
            "asked to wait past the first kickoff."
        ),
        SENT_AT_5_15,
    ]
    assert services.times(LAPTOP) == [DUE]
    assert owed_rows(store) == []


def test_a_watch_started_again_sends_no_device_asked_to_wait_past_the_first_kickoff_a_copy(
    store: Store,
) -> None:
    first, services = pushed(DUE, DUE + timedelta(minutes=2), store)
    # The phone's push service refuses it, and the laptop's asks to wait 4 hours, past the
    # first kickoff: it reaches no device.
    services.answers = {
        PHONE.endpoint: [httpx.Response(403)],
        LAPTOP.endpoint: [httpx.Response(429, headers={"Retry-After": "14400"})],
    }
    lines = first.run()

    # It is kept all the same, under a tag of its own, and neither line says it was sent.
    assert lines[-1] == NOTHING_MORE
    assert store.sent_at("digest-2026-15") is None
    assert store.sent_at(waited_tag("digest-2026-15")) == DUE
    harness, again = pushed(DUE + timedelta(minutes=10), THURSDAY, store)

    lines = harness.run()

    # So a watch started again, as a deploy does, sends neither device it before the
    # kickoff: not the laptop sooner than its push service asked, nor the phone again.
    assert lines[1:] == [NOTHING_MORE]
    assert again.requests == []


def test_a_digest_kept_as_reaching_no_device_is_kept_as_sent_once_a_copy_reaches_one(
    store: Store,
) -> None:
    harness, services = pushed(DUE, THURSDAY, store)
    # The laptop's push service asks to wait 4 hours, past the first kickoff, and the
    # phone's cannot take it now: it reaches no device at 5:15, and the phone at 5:20.
    services.answers = {
        PHONE.endpoint: [httpx.Response(500)],
        LAPTOP.endpoint: [httpx.Response(429, headers={"Retry-After": "14400"})],
    }

    lines = harness.run()

    assert store.sent_at(waited_tag("digest-2026-15")) == DUE
    assert store.sent_at("digest-2026-15") == DUE + timedelta(minutes=5)
    assert lines[-1] == f"The week 15 digest was sent at Thu Dec 17, 5:20 PM EST. {WAITING}"


def test_a_digest_kept_as_reaching_no_device_that_cannot_be_kept_says_what_may_come_of_it(
    tmp_path: Path,
) -> None:
    flaky = FlakyStore(tmp_path / FILE_NAME, writes=1, failing=waited_tag("digest-2026-15"))
    harness, services = pushed(DUE, DUE + timedelta(minutes=2), flaky)
    services.answers = {
        PHONE.endpoint: [httpx.Response(403)],
        LAPTOP.endpoint: [httpx.Response(429, headers={"Retry-After": "14400"})],
    }

    lines = harness.run()

    # It reached no device, so the line does not say it cannot be kept as sent.
    assert lines[1].endswith(
        "What the devices are owed cannot be kept (the store at /data could not be used "
        "(OperationalError)), so the watch started again may send a device the digest again, "
        "or sooner than its push service asked."
    )
    assert flaky.sent_at(waited_tag("digest-2026-15")) is None


def asked_to_wait(
    store: Store, device: Subscription, until: datetime, at: datetime = DUE - timedelta(minutes=15)
) -> None:
    """Keep that a device's push service asked the alerts watch at `at`, 5 PM unless a test
    says, to be sent nothing before `until`, as that watch keeps it."""
    name = device_name(device.endpoint)
    store.save_sent(wait_tag(name, until), at, replacing=wait_prefix(name))


AT_5_40 = DUE + timedelta(minutes=25)
COPY_AT_5_40 = (
    "The week 15 digest at Thu Dec 17, 5:40 PM EST, before the first kickoff at Thu Dec 17, "
    "8:15 PM EST, again, for 1 device whose push service could not take it:"
)


# The laptop's wait until 5:40, as the alerts watch kept it by week before each wait was kept
# for every week, this week or the one before.
WEEKS_WAIT = f"{week_tag(2026, 15)}wait-{device_name(LAPTOP.endpoint)}-{int(AT_5_40.timestamp())}"
LAST_WEEKS_WAIT = WEEKS_WAIT.replace(week_tag(2026, 15), week_tag(2026, 14))


@pytest.mark.parametrize(
    "row",
    [
        wait_tag(device_name(LAPTOP.endpoint), AT_5_40),
        # As the version before this one kept it, so a watch deployed during it keeps to it.
        WEEKS_WAIT,
        LAST_WEEKS_WAIT,
    ],
)
def test_a_device_whose_push_service_asked_the_alerts_watch_to_wait_is_not_sent_it_sooner(
    store: Store, row: str
) -> None:
    harness, services = pushed(DUE, THURSDAY, store)
    store.save_sent(row, DUE - timedelta(minutes=15))

    lines = harness.run()

    # As the owner chose on 2026-12-23, it is sent nothing before then, the digest included,
    # and the phone is sent it at 5:15 as ever.
    assert lines[1:] == [
        (
            f"{HEADING}:\n{DIGEST}\n"
            "Sent to 1 device. Held back from 1 device until Thu Dec 17, 5:40 PM EST, as its "
            "push service asked."
        ),
        (
            f"{NEXT_COPY} Thu Dec 17, 5:40 PM EST, before the week's first kickoff at Thu "
            "Dec 17, 8:15 PM EST."
        ),
        f"{COPY_AT_5_40}\n{DIGEST}\nSent to 1 device.",
        SENT_AT_5_15,
    ]
    assert harness.sent_to == [(PHONE.endpoint,), (LAPTOP.endpoint,)]
    assert services.times(PHONE) == [DUE]
    assert services.times(LAPTOP) == [AT_5_40]
    assert harness.built == [DUE]
    assert owed_rows(store) == []


@pytest.mark.parametrize(
    ("start", "said", "tried"),
    [
        (
            DUE,
            "Held back from 1 device until Thu Dec 17, 5:20 PM EST.",
            [DUE + timedelta(minutes=5)],
        ),
        # A quarter of a second past 5:15, as the real clock reads, in the same second as the
        # alerts watch's try: the wait ends a second after 5:20, as the store keeps it, so the
        # digest goes at the minute after, the time the line names, as `digest --send` and
        # the web app's test name it too.
        (
            DUE + timedelta(milliseconds=250),
            "Held back from 1 device until Thu Dec 17, 5:21 PM EST.",
            [DUE + timedelta(minutes=6)],
        ),
        # Three minutes before the first kickoff, with the wait ending at it.
        (THURSDAY - timedelta(minutes=3), "Not sent to 1 device before the first kickoff.", []),
    ],
)
def test_a_wait_that_ends_by_the_next_try_is_not_said_to_be_asked_for(
    store: Store, start: datetime, said: str, tried: list[datetime]
) -> None:
    harness, services = pushed(start, THURSDAY, store)
    # The laptop's push service answered the alerts watch a 429 that asks for no time, which
    # it keeps as a wait until its next try, 5 minutes on.
    asked_to_wait(store, LAPTOP, start + timedelta(minutes=5), at=start)

    lines = harness.run()

    # So the line names the time, or the kickoff, alone.
    assert lines[1].endswith(f"Sent to 1 device. {said}")
    assert services.times(LAPTOP) == tried


def test_a_wait_the_alerts_watch_kept_that_ends_within_a_minute_is_kept_to_the_minute_after(
    store: Store,
) -> None:
    harness, services = pushed(DUE, THURSDAY, store)
    # The laptop's push service asked the alerts watch to wait until 5:37:30, which it keeps
    # to the second, as the push service asked.
    asked_to_wait(store, LAPTOP, DUE + timedelta(minutes=22, seconds=30))

    lines = harness.run()

    # The lines name the end rounded up to the minute, as `digest --send` and the web app's
    # test name it, so none names a time before the wait ends, and the copy goes then.
    then = DUE + timedelta(minutes=23)
    assert lines[1:3] == [
        (
            f"{HEADING}:\n{DIGEST}\n"
            "Sent to 1 device. Held back from 1 device until Thu Dec 17, 5:38 PM EST, as its "
            "push service asked."
        ),
        (
            f"{NEXT_COPY} Thu Dec 17, 5:38 PM EST, before the week's first kickoff at Thu "
            "Dec 17, 8:15 PM EST."
        ),
    ]
    assert lines[3].startswith("The week 15 digest at Thu Dec 17, 5:38 PM EST,")
    assert services.times(LAPTOP) == [then]


def test_a_wait_the_alerts_watch_kept_that_ends_in_the_last_minute_before_the_kickoff_is_kept_to_it(
    store: Store,
) -> None:
    harness, services = pushed(DUE, THURSDAY, store)
    # The laptop's push service asked the alerts watch to wait until 8:14:30, half a minute
    # before the first kickoff.
    ends = THURSDAY - timedelta(seconds=30)
    asked_to_wait(store, LAPTOP, ends)

    lines = harness.run()

    # The minute after the wait ends is the first kickoff, so the copy goes as the wait ends,
    # and the line names the minute it ends in: it is not said to have asked to wait past the
    # first kickoff, which it did not.
    assert lines[1].endswith(
        "Sent to 1 device. Held back from 1 device until Thu Dec 17, 8:14 PM EST, as its push "
        "service asked."
    )
    assert [line for line in lines if "again, for" in line] == [
        (
            "The week 15 digest at Thu Dec 17, 8:14 PM EST, before the first kickoff at Thu Dec "
            f"17, 8:15 PM EST, again, for 1 device whose push service could not take it:\n"
            f"{DIGEST}\nSent to 1 device."
        )
    ]
    assert services.times(LAPTOP) == [ends]


# Or to the first kickoff, when the digest is of no more use.
@pytest.mark.parametrize("until", [THURSDAY + timedelta(hours=1), THURSDAY])
def test_a_device_whose_push_service_asked_the_alerts_watch_to_wait_past_the_first_kickoff(
    store: Store, until: datetime
) -> None:
    harness, services = pushed(DUE, THURSDAY, store)
    asked_to_wait(store, LAPTOP, until)

    lines = harness.run()

    assert lines[1:] == [
        (
            f"{HEADING}:\n{DIGEST}\n"
            "Sent to 1 device. Not sent to 1 device, since its push service asked to wait past "
            "the first kickoff."
        ),
        SENT_AT_5_15,
    ]
    assert services.times(LAPTOP) == []
    assert owed_rows(store) == []


def test_a_digest_held_back_from_every_device_past_the_first_kickoff_is_not_sent(
    store: Store,
) -> None:
    harness, services = pushed(DUE, THURSDAY, store)
    asked_to_wait(store, PHONE, THURSDAY + timedelta(hours=1))
    asked_to_wait(store, LAPTOP, THURSDAY + timedelta(hours=1))

    lines = harness.run()

    # It reached no device, so it is kept under a tag of its own, and not said to be sent.
    assert lines[1:] == [
        (
            f"{HEADING}:\n{DIGEST}\n"
            "Not sent to 2 devices, since their push services asked to wait past the first "
            "kickoff."
        ),
        NOTHING_MORE,
    ]
    assert services.requests == []
    assert store.sent_at("digest-2026-15") is None
    assert store.sent_at(waited_tag("digest-2026-15")) == DUE


def test_a_watch_started_again_sends_a_digest_held_back_from_every_device_when_it_may(
    store: Store,
) -> None:
    first, services = pushed(DUE, DUE + timedelta(minutes=2), store)
    asked_to_wait(store, PHONE, AT_5_40)
    asked_to_wait(store, LAPTOP, AT_5_40)

    lines = first.run()

    assert lines[1] == (
        f"{HEADING}:\n{DIGEST}\n"
        "Held back from 2 devices until Thu Dec 17, 5:40 PM EST, as their push services asked."
    )
    assert services.requests == []
    # Owed to both, and not kept as sent.
    assert store.sent_at("digest-2026-15") is None
    assert len(owed_rows(store)) == 2
    harness, again = pushed(DUE + timedelta(minutes=10), THURSDAY, store)

    lines = harness.run()

    assert lines[1:] == [
        (
            "Next copy of the digest, for 2 devices whose push services could not take it, at "
            "Thu Dec 17, 5:40 PM EST, before the week's first kickoff at Thu Dec 17, 8:15 PM EST."
        ),
        (
            "The week 15 digest at Thu Dec 17, 5:40 PM EST, before the first kickoff at Thu Dec "
            "17, 8:15 PM EST, again, for 2 devices whose push services could not take it:\n"
            f"{DIGEST}\nSent to 2 devices."
        ),
        f"The week 15 digest was sent at Thu Dec 17, 5:40 PM EST. {WAITING}",
    ]
    assert again.times(PHONE) == [AT_5_40]
    assert again.times(LAPTOP) == [AT_5_40]
    assert harness.built == [AT_5_40]
    assert owed_rows(store) == []


def test_a_copy_is_held_back_from_a_device_whose_push_service_asked_to_wait_since(
    store: Store,
) -> None:
    harness, services = pushed(DUE, THURSDAY, store)
    services.answers = {LAPTOP.endpoint: [httpx.Response(500)]}
    # At 5:18, before the laptop's copy, its push service asks the alerts watch to wait
    # until 5:45.
    later = DUE + timedelta(minutes=30)
    harness.events = [
        (DUE + timedelta(minutes=3), lambda: asked_to_wait(store, LAPTOP, later, at=DUE))
    ]

    lines = harness.run()

    assert lines[1:] == [
        (
            f"{HEADING}:\n{DIGEST}\n"
            "Sent to 1 of 2 devices. Not sent to 1: its push service answered HTTP 500. Tried "
            "again for 1 device in 5 minutes."
        ),
        NEXT_AT_5_20,
        (
            f"{AGAIN} nothing is sent now. Held back from 1 device until Thu Dec 17, 5:45 PM "
            "EST, as its push service asked."
        ),
        (
            f"{NEXT_COPY} Thu Dec 17, 5:45 PM EST, before the week's first kickoff at Thu "
            "Dec 17, 8:15 PM EST."
        ),
        (
            "The week 15 digest at Thu Dec 17, 5:45 PM EST, before the first kickoff at Thu Dec "
            "17, 8:15 PM EST, again, for 1 device whose push service could not take it:\n"
            f"{DIGEST}\nSent to 1 device."
        ),
        SENT_AT_5_15,
    ]
    assert services.times(LAPTOP) == [DUE, later]
    assert owed_rows(store) == []


def test_while_the_waits_cannot_be_read_the_digest_is_tried_again(tmp_path: Path) -> None:
    flaky = FlakyStore(tmp_path / FILE_NAME)
    flaky.wait_reads = 1
    harness, services = pushed(DUE, THURSDAY, flaky)

    lines = harness.run()

    # Without them, what each device may be sent cannot be known, so none is sent it.
    assert lines[1] == (
        f"{HEADING}:\n{DIGEST}\n"
        "Not sent: the devices cannot be read (the store at /data could not be used "
        "(OperationalError)). Tried again in 5 minutes."
    )
    assert services.times(PHONE) == [DUE + timedelta(minutes=5)]
    assert services.times(LAPTOP) == [DUE + timedelta(minutes=5)]


def test_a_wait_counts_from_when_the_push_service_answered(store: Store) -> None:
    harness, services = pushed(DUE, THURSDAY, store)
    # Each push service takes 30 seconds to answer, so the send is over at 5:16, and the
    # laptop's asks to wait 5 minutes from then.
    services.slow = timedelta(seconds=30)
    services.answers = {LAPTOP.endpoint: [httpx.Response(429, headers={"Retry-After": "300"})]}

    lines = harness.run()

    # So the try at 5:20 is too soon, and the laptop's copy waits for 5:25. The wait is kept
    # as it ends, 5 minutes from the answer, so the alerts watch, `digest --send` and the web
    # app's test hold the laptop back no longer.
    assert lines[1].endswith(
        "Tried again for 1 device at Thu Dec 17, 5:25 PM EST, as its push service asked."
    )
    assert services.times(LAPTOP)[1:] == [DUE + timedelta(minutes=10)]
    laptop = device_name(LAPTOP.endpoint)
    assert store.sent_tags(WAITS) == [wait_tag(laptop, DUE + timedelta(minutes=6))]


def test_a_wait_that_could_not_be_kept_is_kept_in_the_next_week(tmp_path: Path) -> None:
    # The store cannot keep the laptop's wait, a week long, nor what comes after it.
    flaky = FlakyStore(tmp_path / FILE_NAME, writes=1, failing=WAITS)
    harness, services = pushed(DUE, CHRISTMAS, flaky)
    this_week, next_week = WeekGames(2026, 15, SCHEDULE), WeekGames(2026, 16, SCHEDULE)
    harness.week_at = lambda now: this_week if now < eastern(22, 12) else next_week
    services.answers = {LAPTOP.endpoint: [httpx.Response(429, headers={"Retry-After": "604800"})]}

    lines = harness.run()

    assert lines[1].endswith("so the watch started again may send it again.")
    # What week 15 could not keep is of no use in week 16, but for the wait, which holds into
    # it, and is kept when week 16's digest goes, at 10 AM on Christmas Day, after it ended.
    assert services.times(LAPTOP) == [DUE, eastern(25, 10)]
    until = DUE + timedelta(days=7)
    assert flaky.sent_tags(WAITS) == [wait_tag(device_name(LAPTOP.endpoint), until)]


def test_the_line_before_a_copy_says_how_many_devices_it_is_for(store: Store) -> None:
    harness, services = pushed(DUE, THURSDAY, store)
    services.answers = {
        PHONE.endpoint: [httpx.Response(500)],
        LAPTOP.endpoint: [httpx.Response(500)],
    }

    lines = harness.run()

    assert lines[2] == (
        "Next copy of the digest, for 2 devices whose push services could not take it, at Thu "
        "Dec 17, 5:20 PM EST, before the week's first kickoff at Thu Dec 17, 8:15 PM EST."
    )
    assert harness.sent_to == [None, (PHONE.endpoint, LAPTOP.endpoint)]


def test_a_device_that_never_takes_it_is_tried_until_the_first_kickoff(store: Store) -> None:
    harness, services = pushed(DUE, THURSDAY, store)
    services.answers = {LAPTOP.endpoint: [httpx.Response(500)] * 40}

    lines = harness.run()

    # Every 5 minutes from 5:20 to 8:10, and the last says it is not tried again.
    copies = [line.rsplit(". ", 1)[-1] for line in lines if "again, for" in line]
    assert copies == [
        *["Tried again for 1 device in 5 minutes."] * 34,
        "Not sent to 1 device before the first kickoff.",
    ]
    assert len(services.times(LAPTOP)) == 36
    assert services.times(PHONE) == [DUE]
    assert lines[-1] == SENT_AT_5_15
    assert owed_rows(store) == []


def test_a_watch_started_again_sends_what_a_device_is_owed_to_it_alone(store: Store) -> None:
    first, services = pushed(DUE, DUE + timedelta(minutes=2), store)
    services.answers = {LAPTOP.endpoint: [httpx.Response(429, headers={"Retry-After": "900"})]}
    first.run()
    laptop = device_name(LAPTOP.endpoint)
    assert owed_rows(store) == [owed_tag("digest-2026-15", laptop, DUE + timedelta(minutes=15))]
    harness, again = pushed(DUE + timedelta(minutes=3), THURSDAY, store)

    lines = harness.run()

    # No sooner than its push service asked, built anew, since the watch started again
    # holds no digest, and to the laptop alone.
    assert lines[1:] == [
        (
            f"{NEXT_COPY} Thu Dec 17, 5:30 PM EST, before the week's first kickoff at Thu "
            "Dec 17, 8:15 PM EST."
        ),
        (
            "The week 15 digest at Thu Dec 17, 5:30 PM EST, before the first kickoff at Thu Dec "
            "17, 8:15 PM EST, again, for 1 device whose push service could not take it:\n"
            f"{DIGEST}\nSent to 1 device."
        ),
        SENT_AT_5_15,
    ]
    assert harness.built == [DUE + timedelta(minutes=15)]
    assert harness.sent_to == [(LAPTOP.endpoint,)]
    assert again.times(PHONE) == []
    assert owed_rows(store) == []


def test_a_kept_row_that_names_no_device_and_time_is_passed_over(store: Store) -> None:
    # Rows of what devices are owed that the watch cannot read, as one edited by hand.
    unreadable = ["digest-2026-15-owed-made-up", "digest-2026-15-owed-0123456789abcdef-soon"]
    for row in unreadable:
        store.save_sent(row, DUE - timedelta(hours=1))
    harness, services = pushed(DUE, THURSDAY, store)

    lines = harness.run()

    # No device is owed it, so the digest goes to every device, once, as ever.
    assert lines[-2] == f"{HEADING}:\n{DIGEST}\nSent to 2 devices."
    assert harness.sent_to == [None]
    assert services.times(PHONE) == [DUE]
    assert services.times(LAPTOP) == [DUE]
    assert owed_rows(store) == sorted(unreadable)


def test_a_digest_no_device_could_take_goes_again_to_those_owed_it_alone(store: Store) -> None:
    # The phone's push service refuses it, and the laptop's cannot take it now.
    first, services = pushed(DUE, DUE + timedelta(minutes=2), store)
    services.answers = {
        PHONE.endpoint: [httpx.Response(403)],
        LAPTOP.endpoint: [httpx.Response(503)],
    }
    first.run()
    # Reached by no device, it is not kept as sent, but the laptop is kept as owed it.
    assert store.sent_at("digest-2026-15") is None
    assert len(owed_rows(store)) == 1
    # A watch started again, with the tablet turned on since.
    store.save_device(TABLET, DUE + timedelta(minutes=1))
    harness, again = pushed(DUE + timedelta(minutes=3), THURSDAY, store)

    lines = harness.run()

    # The laptop alone gets it: not the phone, which refused it, nor the tablet, which it
    # never went to.
    assert lines[2] == f"{AGAIN}\n{DIGEST}\nSent to 1 device."
    assert harness.sent_to == [(LAPTOP.endpoint,)]
    assert again.times(PHONE) == []
    assert again.times(TABLET) == []
    assert store.sent_at("digest-2026-15") == DUE + timedelta(minutes=5)


def test_while_the_devices_cannot_be_read_what_a_device_is_owed_waits(tmp_path: Path) -> None:
    flaky = FlakyStore(tmp_path / FILE_NAME)
    harness, services = pushed(DUE, THURSDAY, flaky)
    services.answers = {LAPTOP.endpoint: [httpx.Response(500)]}

    # After the digest went, the devices cannot be read at 5:20.
    def unreadable() -> None:
        flaky.device_reads = 1

    harness.events = [(DUE + timedelta(minutes=1), unreadable)]

    lines = harness.run()

    assert lines[3:5] == [
        (
            f"{AGAIN} the devices cannot be read now (the store at /data could not be used "
            "(OperationalError)). Tried again for 1 device in 5 minutes."
        ),
        (
            f"{NEXT_COPY} Thu Dec 17, 5:25 PM EST, before the week's first kickoff at Thu "
            "Dec 17, 8:15 PM EST."
        ),
    ]
    assert lines[5].endswith(f"could not take it:\n{DIGEST}\nSent to 1 device.")
    assert services.times(LAPTOP) == [DUE, DUE + timedelta(minutes=10)]


def test_while_the_leagues_cannot_be_read_a_watch_started_again_waits_to_send_a_copy(
    store: Store,
) -> None:
    first, services = pushed(DUE, DUE + timedelta(minutes=2), store)
    services.answers = {LAPTOP.endpoint: [httpx.Response(500)]}
    first.run()
    harness, again = pushed(DUE + timedelta(minutes=3), THURSDAY, store)
    harness.build_failures = [SleeperError("Sleeper answered 503")]

    lines = harness.run()

    # Started again, it builds the digest anew for the laptop, and tries again once it can.
    assert lines[2] == (
        f"{AGAIN} the leagues cannot be read now (Sleeper answered 503). Tried again for 1 "
        "device in 5 minutes."
    )
    assert lines[4].endswith(f"could not take it:\n{DIGEST}\nSent to 1 device.")
    assert again.times(LAPTOP) == [DUE + timedelta(minutes=10)]


def test_a_copy_built_anew_waits_as_long_for_a_league_s_chances(store: Store) -> None:
    first, services = pushed(DUE, DUE + timedelta(minutes=2), store)
    services.answers = {LAPTOP.endpoint: [httpx.Response(500)]}
    first.run()
    harness, again = pushed(DUE + timedelta(minutes=3), THURSDAY, store)
    harness.chances_missing = True

    lines = harness.run()

    assert lines[2] == (
        f"{AGAIN} the leagues cannot be read now (no matchups). Tried again for 1 device in 5 "
        "minutes."
    )
    assert again.times(LAPTOP) == [DUE + timedelta(minutes=30)]


def test_a_watch_started_again_with_nothing_to_send_owes_nothing(store: Store) -> None:
    first, services = pushed(DUE, DUE + timedelta(minutes=2), store)
    services.answers = {LAPTOP.endpoint: [httpx.Response(500)]}
    first.run()
    harness, again = pushed(DUE + timedelta(minutes=3), THURSDAY, store)
    # Since, no lineup decides anything this week.
    harness.anything = False

    lines = harness.run()

    assert lines[2:] == [
        (
            f"{AGAIN} you have no team whose lineup decides anything this week now, so there is "
            "nothing to send."
        ),
        SENT_AT_5_15,
    ]
    assert again.requests == []
    assert owed_rows(store) == []


def test_a_device_owed_it_that_turned_notifications_off_is_owed_nothing(store: Store) -> None:
    harness, services = pushed(DUE, THURSDAY, store)
    # The laptop's push service cannot take it now, and at 5:20 says it has turned them off.
    services.answers = {LAPTOP.endpoint: [httpx.Response(500), httpx.Response(410)]}

    lines = harness.run()

    assert lines[3:] == [
        (
            f"{AGAIN}\n{DIGEST}\nNot sent to any device. 1 device had turned notifications off, "
            "so it is no longer sent to."
        ),
        SENT_AT_5_15,
    ]
    assert store.devices() == [PHONE]
    assert owed_rows(store) == []


def test_a_device_owed_it_taken_out_of_the_store_since_is_sent_nothing(store: Store) -> None:
    harness, services = pushed(DUE, THURSDAY, store)
    services.answers = {LAPTOP.endpoint: [httpx.Response(500)]}
    # The laptop turns notifications off in the app before its next try.
    harness.events = [(DUE + timedelta(minutes=1), lambda: store.turn_off_device(LAPTOP.endpoint))]

    lines = harness.run()

    assert lines[3:] == [
        f"{AGAIN} it has turned notifications off since, so nothing is sent.",
        SENT_AT_5_15,
    ]
    assert services.times(LAPTOP) == [DUE]
    assert owed_rows(store) == []


def test_a_copy_whose_devices_cannot_be_read_is_tried_again(store: Store) -> None:
    store.save_device(PHONE, THURSDAY - timedelta(days=3))
    store.save_device(LAPTOP, THURSDAY - timedelta(days=3))
    harness = Harness(DUE, THURSDAY, store)
    # The laptop's push service cannot take it, and the sender cannot read the devices at the
    # copy, as a store that broke since would make it.
    harness.answers = [
        Sent(
            "Sent to 1 of 2 devices. Not sent to 1: its push service answered HTTP 500.",
            reached=1,
            endpoints=(PHONE.endpoint,),
            failed=(LAPTOP.endpoint,),
        ),
        StoreError("the store at /data could not be used (OperationalError)."),
    ]

    lines = harness.run()

    assert lines[3] == (
        f"{AGAIN}\n{DIGEST}\nNot sent: the devices cannot be read (the store at /data could not "
        "be used (OperationalError)). Tried again for 1 device in 5 minutes."
    )
    assert harness.sent_to == [None, (LAPTOP.endpoint,), (LAPTOP.endpoint,)]


def test_a_copy_the_sender_names_no_device_of_is_owed_no_more(store: Store) -> None:
    first, services = pushed(DUE, DUE + timedelta(minutes=2), store)
    services.answers = {LAPTOP.endpoint: [httpx.Response(500)]}
    first.run()
    # Started again with no key, the sender sends nothing, and names no device.
    harness = Harness(DUE + timedelta(minutes=3), THURSDAY, store)
    harness.answers = [Sent("Not sent: no key for notifications is set.")]

    lines = harness.run()

    # So the laptop is owed it no more, rather than tried again at once, without end.
    assert lines[2:] == [
        f"{AGAIN}\n{DIGEST}\nNot sent: no key for notifications is set.",
        SENT_AT_5_15,
    ]
    assert len(harness.sent) == 1
    assert owed_rows(store) == []


def test_what_a_device_is_owed_is_kept_before_the_digest(tmp_path: Path) -> None:
    path = tmp_path / FILE_NAME
    flaky = FlakyStore(path, writes=1, failing="digest-2026-15-owed-")
    harness, services = pushed(DUE, DUE + timedelta(minutes=2), flaky)
    services.answers = {LAPTOP.endpoint: [httpx.Response(500)]}

    lines = harness.run()

    # What the laptop is owed cannot be kept, so neither is the digest, after it: a watch
    # started again sends it again, as the line says, and loses it to no device.
    assert lines[1].endswith(
        "Tried again for 1 device in 5 minutes. It cannot be kept as sent (the store at /data "
        "could not be used (OperationalError)), so the watch started again may send it again."
    )
    assert flaky.sent_at("digest-2026-15") is None
    assert owed_rows(flaky) == []


def test_what_a_device_is_owed_that_cannot_be_kept_is_said_so(tmp_path: Path) -> None:
    flaky = FlakyStore(tmp_path / FILE_NAME, failing="digest-2026-15-owed-")
    harness, services = pushed(DUE, THURSDAY, flaky)
    # The laptop's push service asks to wait 15 minutes at 5:15, and 10 more at 5:30, when
    # the store cannot keep that.
    services.answers = {
        LAPTOP.endpoint: [
            httpx.Response(429, headers={"Retry-After": "900"}),
            httpx.Response(429, headers={"Retry-After": "600"}),
        ]
    }

    def unkept() -> None:
        flaky.writes = 1

    harness.events = [(DUE + timedelta(minutes=1), unkept)]

    lines = harness.run()

    # The store keeps the digest as sent since 5:15, so the line says what it cannot keep:
    # what the laptop is owed, which a watch started again would send it sooner than asked.
    copy = next(line for line in lines if line.startswith("The week 15 digest at Thu Dec 17, 5:30"))
    assert copy.endswith(
        "Tried again for 1 device at Thu Dec 17, 5:40 PM EST, as its push service asked. What the "
        "devices are owed cannot be kept (the store at /data could not be used "
        "(OperationalError)), so the watch started again may send a device the digest again, or "
        "sooner than its push service asked."
    )
    assert flaky.sent_at("digest-2026-15") == DUE
    assert services.times(LAPTOP) == [DUE, DUE + timedelta(minutes=15), DUE + timedelta(minutes=25)]


def test_what_could_not_be_kept_is_kept_at_the_next_try(tmp_path: Path) -> None:
    flaky = FlakyStore(tmp_path / FILE_NAME, writes=1, failing="digest-2026-15-owed-")
    harness, services = pushed(DUE, THURSDAY, flaky)
    services.answers = {LAPTOP.endpoint: [httpx.Response(500)]}

    lines = harness.run()

    assert lines[3] == f"{AGAIN}\n{DIGEST}\nSent to 1 device."
    # The watch that kept running keeps it at 5:20, with the time it was first sent.
    assert flaky.sent_at("digest-2026-15") == DUE
    assert owed_rows(flaky) == []


def test_without_a_store_a_digest_no_device_got_is_sent_again_to_every_device() -> None:
    harness = Harness(DUE, THURSDAY, None)
    # With no store, no device can be named to send it to alone.
    harness.answers = [
        Sent(
            "Not sent: its push service answered HTTP 503.",
            again=True,
            failed=(LAPTOP.endpoint,),
        ),
    ]

    lines = harness.run()

    assert lines[1].endswith(
        "Not sent: its push service answered HTTP 503. Tried again in 5 minutes."
    )
    assert lines[3].endswith("Sent to 1 device.")
    assert harness.sent_to == [None, None]


def test_a_lead_reads_in_hours_when_it_is_whole_hours() -> None:
    assert span(timedelta(hours=3)) == "3 hours"
    assert span(timedelta(hours=1)) == "1 hour"
    assert span(timedelta(minutes=90)) == "90 minutes"


# Whether each look went well, which the watch's record tells the Settings page.


def test_a_try_that_fails_is_a_problem_until_one_goes_well(store: Store) -> None:
    harness = Harness(DUE - timedelta(minutes=10), THURSDAY, store)
    harness.build_failures = [SleeperError("Sleeper answered 503")] * 2

    harness.run()

    # The looks between the tries, which only wait, do not say that it is over.
    assert harness.turns == [
        (DUE - timedelta(minutes=10), True),
        (DUE, False),
        (harness.built[-1], True),
    ]


def test_a_digest_that_never_went_is_no_problem_once_its_week_is_under_way(store: Store) -> None:
    harness = Harness(DUE, MONDAY, store)
    harness.build_failures = [SleeperError("Sleeper answered 503")] * 100

    harness.run()

    assert [well for _, well in harness.turns] == [False, True]
    # The last try is made a little before the first kickoff.
    assert THURSDAY - timedelta(minutes=30) < harness.turns[1][0] <= THURSDAY


def test_a_week_that_cannot_be_read_is_a_problem_until_it_can(store: Store) -> None:
    harness = Harness(eastern(16, 12), eastern(16, 13), store)
    harness.week_failures = [SleeperError("Sleeper answered 503")]

    harness.run()

    assert harness.turns == [(eastern(16, 12), False), (eastern(16, 12, 5), True)]


@pytest.mark.parametrize(
    "week",
    [None, PastWeek(2026, None, "the 2026 regular season is over.")],
    ids=["offseason", "season over"],
)
def test_no_games_are_no_problem(store: Store, week: PastWeek | None) -> None:
    harness = Harness(eastern(16, 12), eastern(16, 14), store)
    harness.week_at = lambda _: week

    harness.run()

    assert harness.turns == [(eastern(16, 12), True)]


def test_a_week_whose_games_have_no_time_yet_is_no_problem(store: Store) -> None:
    harness = Harness(eastern(16, 12), eastern(16, 14), store)
    unset = Schedule([Game(2026, 15, "KC", "DAL", kickoff=None)])
    harness.week_failures = [SleeperError("Sleeper answered 503")]
    harness.week_at = lambda _: WeekGames(2026, 15, unset)

    harness.run()

    assert harness.turns == [(eastern(16, 12), False), (eastern(16, 12, 5), True)]


def test_a_push_service_that_takes_nothing_is_no_problem_of_the_watch_s(store: Store) -> None:
    harness = Harness(DUE, DUE + timedelta(hours=1), store)
    harness.answers = [Sent("Not sent: its push service answered HTTP 503.", again=True)] * 20

    harness.run()

    assert harness.sent != []
    assert harness.turns == [(DUE, True)]


@pytest.mark.parametrize("answer", [SleeperError("down"), StoreError("cannot be used")])
def test_devices_that_cannot_be_read_are_a_problem(store: Store, answer: Exception) -> None:
    harness = Harness(DUE, THURSDAY, store)
    harness.answers = [answer]

    harness.run()

    assert [well for _, well in harness.turns] == [False, True]


def test_devices_that_cannot_be_read_for_a_copy_are_a_problem(tmp_path: Path) -> None:
    flaky = FlakyStore(tmp_path / FILE_NAME)
    harness, services = pushed(DUE, THURSDAY, flaky)
    services.answers = {LAPTOP.endpoint: [httpx.Response(500)]}

    def unreadable() -> None:
        flaky.device_reads = 1

    harness.events = [(DUE + timedelta(minutes=1), unreadable)]

    harness.run()

    # The laptop is owed a copy, which goes 5 minutes after the try that could not read it.
    assert harness.turns == [
        (DUE, True),
        (DUE + timedelta(minutes=5), False),
        (DUE + timedelta(minutes=10), True),
    ]


def test_a_copy_that_cannot_be_sent_is_a_problem(store: Store) -> None:
    harness, services = pushed(DUE, THURSDAY, store)
    services.answers = {LAPTOP.endpoint: [httpx.Response(500)]}

    def unreadable() -> None:
        harness.answers = [StoreError("the store could not be used (OperationalError).")]

    harness.events = [(DUE + timedelta(minutes=1), unreadable)]

    harness.run()

    assert harness.turns == [
        (DUE, True),
        (DUE + timedelta(minutes=5), False),
        (DUE + timedelta(minutes=10), True),
    ]


def test_leagues_that_cannot_be_read_for_a_copy_are_a_problem(store: Store) -> None:
    first, services = pushed(DUE, DUE + timedelta(minutes=2), store)
    services.answers = {LAPTOP.endpoint: [httpx.Response(500)]}
    first.run()
    # A watch started again builds the digest anew for the laptop.
    start = DUE + timedelta(minutes=3)
    harness, _ = pushed(start, THURSDAY, store)
    harness.build_failures = [SleeperError("Sleeper answered 503")]

    harness.run()

    assert harness.turns == [
        (start, True),
        (DUE + timedelta(minutes=5), False),
        (DUE + timedelta(minutes=10), True),
    ]


def test_a_digest_that_cannot_be_kept_as_sent_is_a_problem(tmp_path: Path) -> None:
    harness = Harness(DUE, THURSDAY, FlakyStore(tmp_path / FILE_NAME, writes=1))

    harness.run()

    # Until the week's digest is done with, which the next look finds.
    assert harness.turns[0] == (DUE, False)
    assert harness.turns[-1][1] is True
