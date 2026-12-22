"""The digest watch, with a clock the tests move on in place of sleeping, a store in the
test's own folder, and stand-ins for Sleeper, nflverse and the devices. Every league here is
made up."""

from collections.abc import Callable
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from sportstools.projections.models import Game, Schedule
from sportstools.projections.nflverse import NflverseError
from sportstools.push.digest import LEAGUES_PAGE, tag
from sportstools.push.digest_watch import DEFAULT_LEAD, DigestWatch, span
from sportstools.push.notify import Notification, Sent
from sportstools.push.watch import WeekGames
from sportstools.sleeper import SleeperError
from sportstools.store import FILE_NAME, Store, StoreError
from tests.push.test_lineup import MONDAY, SCHEDULE, THURSDAY, eastern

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
        # The week it is at a time: week 15 unless a test says otherwise.
        self.week_at: Callable[[datetime], WeekGames | None] = lambda _: WeekGames(
            2026, 15, SCHEDULE
        )
        # Whether there is a digest to send, and what the next reads and sends fail with,
        # or answer, in turn.
        self.anything = True
        self.week_failures: list[Exception] = []
        self.build_failures: list[Exception] = []
        self.answers: list[Sent | Exception] = []

    def clock(self) -> datetime:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        moment = self.now + timedelta(seconds=seconds)
        if moment > self.until:
            raise KeyboardInterrupt
        self.now = moment

    def read_week(self) -> WeekGames | None:
        if self.week_failures:
            raise self.week_failures.pop(0)
        return self.week_at(self.now)

    def build(self, games: WeekGames, now: datetime) -> Notification | None:
        if self.build_failures:
            raise self.build_failures.pop(0)
        self.built.append(now)
        if not self.anything:
            return None
        return Notification(
            f"Week {games.week}: no changes to make",
            "Main League: No changes to make.",
            LEAGUES_PAGE,
            tag(games.season, games.week),
        )

    def send(self, notification: Notification, kickoff: datetime) -> Sent:
        self.sent.append((notification, kickoff))
        answer = self.answers.pop(0) if self.answers else SENT
        if isinstance(answer, Exception):
            raise answer
        return answer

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
        )
        with pytest.raises(KeyboardInterrupt):
            watch.run()
        return self.lines


class FlakyStore(Store):
    """A store whose reads or writes of what was sent fail, as a full disk or a broken file
    would make them."""

    def __init__(self, path: Path, *, reads: int = 0, writes: bool = False) -> None:
        super().__init__(path)
        self.reads = reads
        self.writes = writes

    def sent_at(self, tag: str) -> datetime | None:
        if self.reads:
            self.reads -= 1
            raise StoreError("the store at /data could not be used (OperationalError).")
        return super().sent_at(tag)

    def save_sent(self, tag: str, now: datetime) -> None:
        if self.writes:
            raise StoreError("the store at /data could not be used (OperationalError).")
        super().save_sent(tag, now)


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


def test_the_digest_is_given_up_on_after_three_tries_or_near_the_kickoff(store: Store) -> None:
    harness = Harness(DUE, THURSDAY, store)
    harness.build_failures = [SleeperError("down")] * 3

    lines = harness.run()

    assert [line.rsplit(". ", 1)[-1] for line in lines if line.startswith(HEADING[:22])] == [
        "Tried again in 5 minutes.",
        "Tried again in 5 minutes.",
        "Not tried again this week.",
    ]
    assert lines[-1] == f"Nothing more is sent for week 15. {WAITING}"
    assert harness.sent == []
    # Not sent, so not kept as sent: the watch started again tries once more.
    assert store.sent_at("digest-2026-15") is None

    late = Harness(THURSDAY - timedelta(minutes=4), THURSDAY, store)
    late.build_failures = [SleeperError("down")]
    assert late.run()[1].endswith("Not tried again this week.")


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
    harness = Harness(DUE, THURSDAY, FlakyStore(tmp_path / FILE_NAME, writes=True))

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


def test_a_new_week_starts_its_tries_afresh(store: Store) -> None:
    harness = Harness(DUE, CHRISTMAS, store)
    # Week 15 is given up on after three tries, and week 16's first fails too.
    harness.build_failures = [SleeperError("down")] * 4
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


def test_a_lead_reads_in_hours_when_it_is_whole_hours() -> None:
    assert span(timedelta(hours=3)) == "3 hours"
    assert span(timedelta(hours=1)) == "1 hour"
    assert span(timedelta(minutes=90)) == "90 minutes"
