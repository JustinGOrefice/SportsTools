"""A notification sent once, now, as `digest --send` and the web app's test send one, keeping
to the waits push services asked for, against stand-in push services. The devices are made
up."""

from datetime import UTC, datetime, timedelta
from email.utils import format_datetime
from pathlib import Path

import httpx
import pytest

from sportstools.promos.models import PENNSYLVANIA
from sportstools.push.at_once import kept_waits, send_at_once
from sportstools.push.notify import NO_STORE, Sent
from sportstools.push.watch import WAITS, known_waits, read_waits, wait_tag
from sportstools.push.webpush import device_name
from sportstools.store import FILE_NAME, Store, StoreError
from tests.push.test_notify import LAPTOP, NOTE, NOW, PHONE, PushServices, notifier

# The time now, in Pennsylvania, as the lines say it: Sun Dec 20, 11:00 AM EST.
HERE = NOW.astimezone(PENNSYLVANIA)
PHONE_NAME = device_name(PHONE.endpoint)
LAPTOP_NAME = device_name(LAPTOP.endpoint)
TTL = timedelta(hours=2)


class KeptMeanwhile(PushServices):
    """The push services, while the other watch keeps a wait for the phone, until `until`,
    as each request is on its way."""

    def __init__(self, store: Store, until: datetime, **statuses: int) -> None:
        super().__init__(**statuses)
        self.store = store
        self.until = until

    def handler(self, request: httpx.Request) -> httpx.Response:
        keep_wait(self.store, PHONE_NAME, self.until)
        return super().handler(request)


class Clock:
    """The time now, as each call reads it: each of `times` in turn, then the last."""

    def __init__(self, *times: datetime) -> None:
        self.times = list(times)

    def __call__(self) -> datetime:
        return self.times.pop(0) if len(self.times) > 1 else self.times[0]


@pytest.fixture
def store(tmp_path: Path) -> Store:
    found = Store(tmp_path / FILE_NAME)
    found.save_device(PHONE, NOW)
    found.save_device(LAPTOP, NOW + timedelta(minutes=1))
    return found


def keep_wait(store: Store, name: str, until: datetime) -> None:
    """A wait as either watch keeps it."""
    store.save_sent(wait_tag(name, until), NOW - timedelta(minutes=5))


def test_a_device_whose_push_service_asked_to_wait_is_sent_nothing_and_told_when(
    store: Store,
) -> None:
    keep_wait(store, PHONE_NAME, NOW + timedelta(minutes=15))
    services = PushServices()

    sent = send_at_once(notifier(store, services), NOTE, TTL, clock=Clock(HERE))

    assert sent == Sent(
        "Sent to 1 of 2 devices. Not sent to 1: its push service asked to wait, and the wait "
        "ends at Sun Dec 20, 11:15 AM EST.",
        reached=1,
        endpoints=(LAPTOP.endpoint,),
    )
    assert [str(request.url) for request in services.requests] == [LAPTOP.endpoint]
    # The wait is the watch's, kept as it was.
    assert store.sent_tags(WAITS) == [wait_tag(PHONE_NAME, NOW + timedelta(minutes=15))]


def test_with_every_device_waiting_nothing_is_sent(store: Store) -> None:
    keep_wait(store, PHONE_NAME, NOW + timedelta(minutes=15))
    # A wait in another year says its year.
    keep_wait(store, LAPTOP_NAME, NOW + timedelta(days=30))
    services = PushServices()

    sent = send_at_once(notifier(store, services), NOTE, TTL, clock=Clock(HERE))

    assert sent == Sent(
        "Not sent: its push service asked to wait, and the wait ends at Sun Dec 20, 11:15 AM "
        "EST; its push service asked to wait, and the wait ends at Tue Jan 19 2027, 11:00 AM "
        "EST."
    )
    assert services.requests == []


def test_to_one_device_alone_a_wait_of_another_holds_nothing_back(store: Store) -> None:
    keep_wait(store, LAPTOP_NAME, NOW + timedelta(minutes=15))
    services = PushServices()

    sent = send_at_once(notifier(store, services), NOTE, TTL, to=[PHONE], clock=Clock(HERE))

    assert sent.text == "Sent to 1 device."
    assert [str(request.url) for request in services.requests] == [PHONE.endpoint]


def test_a_wait_the_alerts_watch_kept_by_week_before_holds_too(store: Store) -> None:
    until = int((NOW + timedelta(minutes=20)).timestamp())
    store.save_sent(f"lineup-2026-15-wait-{PHONE_NAME}-{until}", NOW)
    services = PushServices()

    sent = send_at_once(notifier(store, services), NOTE, TTL, to=[PHONE], clock=Clock(HERE))

    assert sent.text == (
        "Not sent: its push service asked to wait, and the wait ends at Sun Dec 20, 11:20 AM EST."
    )
    assert services.requests == []
    assert kept_waits(store) == {PHONE_NAME: NOW + timedelta(minutes=20)}


@pytest.mark.parametrize("ended", [timedelta(0), timedelta(minutes=10)])
def test_a_wait_that_has_ended_holds_nothing_back(store: Store, ended: timedelta) -> None:
    keep_wait(store, PHONE_NAME, NOW - ended)
    services = PushServices()

    sent = send_at_once(notifier(store, services), NOTE, TTL, clock=Clock(HERE))

    assert sent.text == "Sent to 2 devices."
    assert len(services.requests) == 2


@pytest.mark.parametrize(
    ("status", "retry_after", "reason"),
    [
        (429, "600", "its push service answered HTTP 429, which is taking no more notifications "),
        (503, "600", "its push service answered HTTP 503"),
        # As a date, the wait is counted from the send to it, and the 3 seconds added.
        (406, format_datetime(NOW + timedelta(minutes=10), usegmt=True), "its push service "),
    ],
)
def test_a_wait_a_push_service_asks_for_is_kept_where_the_watches_read_it(
    store: Store, status: int, retry_after: str, reason: str
) -> None:
    services = PushServices(phone=status)
    services.headers[PHONE.endpoint] = {"Retry-After": retry_after}
    # The push service answers 3 seconds on, and its wait is counted from then, to 11:10:03,
    # and kept to the minute after.
    answered = NOW + timedelta(seconds=3)
    until = NOW + timedelta(minutes=11)

    sent = send_at_once(
        notifier(store, services), NOTE, TTL, clock=Clock(HERE, answered.astimezone(PENNSYLVANIA))
    )

    assert sent.text.startswith(f"Sent to 1 of 2 devices. Not sent to 1: {reason}")
    assert sent.text.endswith(
        " Nothing more is sent to 1 device until Sun Dec 20, 11:11 AM EST, as its push service "
        "asked."
    )
    assert store.sent_tags(WAITS) == [wait_tag(PHONE_NAME, until)]
    # The watches read it as they read their own.
    assert known_waits({}, store.sent_times(WAITS), []) == {PHONE_NAME: until}
    # The next send keeps to it, until it ends.
    services.requests.clear()
    services.statuses[PHONE.endpoint] = 201
    held = send_at_once(
        notifier(store, services), NOTE, TTL, clock=Clock(until - timedelta(seconds=1))
    )
    assert held.reached == 1
    assert [str(request.url) for request in services.requests] == [LAPTOP.endpoint]
    after = send_at_once(notifier(store, services), NOTE, TTL, clock=Clock(until))
    assert after.reached == 2


@pytest.mark.parametrize(
    ("sent_at", "until", "named"),
    [
        # The clocks go back in the 12 hours, so they end at 8:00 AM and not at 9:00 AM.
        (
            datetime(2026, 10, 31, 21, tzinfo=PENNSYLVANIA),
            datetime(2026, 11, 1, 13, tzinfo=UTC),
            "Sun Nov 1, 8:00 AM EST",
        ),
        # They go forward, so it is 10:00 AM: at 9:00 AM an hour is left of the wait.
        (
            datetime(2027, 3, 13, 21, tzinfo=PENNSYLVANIA),
            datetime(2027, 3, 14, 14, tzinfo=UTC),
            "Sun Mar 14, 10:00 AM EDT",
        ),
    ],
)
def test_a_wait_over_a_clock_change_is_kept_as_long_as_the_push_service_asked(
    store: Store, sent_at: datetime, until: datetime, named: str
) -> None:
    services = PushServices(phone=429)
    services.headers[PHONE.endpoint] = {"Retry-After": str(12 * 60 * 60)}

    sent = send_at_once(notifier(store, services), NOTE, TTL, to=[PHONE], clock=Clock(sent_at))

    tags = store.sent_tags(WAITS)
    tag = wait_tag(PHONE_NAME, until)
    assert f"Nothing more is sent to 1 device until {named}, as its push service" in sent.text
    assert tags == [tag]


def test_a_wait_that_ends_partway_through_a_minute_is_kept_to_the_minute_after(
    store: Store,
) -> None:
    services = PushServices(phone=429)
    services.headers[PHONE.endpoint] = {"Retry-After": "600"}
    # The push service answers at 11:00:30, so the wait ends at 11:10:30, and is kept to 11:11.
    answered = HERE + timedelta(seconds=30)

    sent = send_at_once(
        notifier(store, services), NOTE, TTL, to=[PHONE], clock=Clock(HERE, answered)
    )

    assert sent.text.endswith(
        " Nothing more is sent to 1 device until Sun Dec 20, 11:11 AM EST, as its push service "
        "asked."
    )
    until = NOW + timedelta(minutes=11)
    assert store.sent_tags(WAITS) == [wait_tag(PHONE_NAME, until)]
    # The watches keep to the same minute.
    assert known_waits({}, store.sent_times(WAITS), []) == {PHONE_NAME: until}
    # So a send at 11:10:45 is held back, and names the minute the line gave.
    services.requests.clear()
    services.statuses[PHONE.endpoint] = 201
    held = send_at_once(
        notifier(store, services),
        NOTE,
        TTL,
        to=[PHONE],
        clock=Clock(HERE + timedelta(minutes=10, seconds=45)),
    )
    assert held.text == (
        "Not sent: its push service asked to wait, and the wait ends at Sun Dec 20, 11:11 AM EST."
    )
    assert services.requests == []
    # A send at the time it names goes.
    sent_then = send_at_once(
        notifier(store, services), NOTE, TTL, to=[PHONE], clock=Clock(HERE + timedelta(minutes=11))
    )
    assert sent_then.text == "Sent to 1 device."


def test_a_send_held_back_names_a_watch_s_wait_by_the_minute_after(store: Store) -> None:
    # A watch's try a second past the minute keeps a wait to 11:15:01.
    keep_wait(store, PHONE_NAME, NOW + timedelta(minutes=15, seconds=1))
    services = PushServices()

    held = send_at_once(
        notifier(store, services),
        NOTE,
        TTL,
        to=[PHONE],
        clock=Clock(HERE + timedelta(minutes=15)),
    )

    assert held.text == (
        "Not sent: its push service asked to wait, and the wait ends at Sun Dec 20, 11:16 AM EST."
    )
    assert services.requests == []
    sent = send_at_once(
        notifier(store, services), NOTE, TTL, to=[PHONE], clock=Clock(HERE + timedelta(minutes=16))
    )
    assert sent.text == "Sent to 1 device."


def test_a_429_that_asks_for_no_time_waits_5_minutes(store: Store) -> None:
    services = PushServices(phone=429)

    sent = send_at_once(notifier(store, services), NOTE, TTL, to=[PHONE], clock=Clock(HERE))

    # The time is not said to be asked for, since it asked for none.
    assert sent.text == (
        "Not sent: its push service answered HTTP 429, which is taking no more notifications "
        "for now. Nothing more is sent to 1 device until Sun Dec 20, 11:05 AM EST."
    )
    assert read_waits(store.sent_tags(WAITS)) == {PHONE_NAME: NOW + timedelta(minutes=5)}


def test_a_429_that_asks_for_no_time_leaves_a_later_wait_kept_since(store: Store) -> None:
    later = NOW + timedelta(hours=1)
    services = KeptMeanwhile(store, later, phone=429)

    sent = send_at_once(notifier(store, services), NOTE, TTL, to=[PHONE], clock=Clock(HERE))

    assert store.sent_tags(WAITS) == [wait_tag(PHONE_NAME, later)]
    # The line says the wait the store keeps.
    assert sent.text.endswith(" Nothing more is sent to 1 device until Sun Dec 20, 12:00 PM EST.")


def test_a_later_wait_a_watch_kept_since_is_named_as_the_watches_name_it(
    store: Store,
) -> None:
    # The watch's try a second past noon keeps a wait to 12:00:01.
    later = NOW + timedelta(hours=1, seconds=1)
    services = KeptMeanwhile(store, later, phone=429)

    sent = send_at_once(notifier(store, services), NOTE, TTL, to=[PHONE], clock=Clock(HERE))

    assert store.sent_tags(WAITS) == [wait_tag(PHONE_NAME, later)]
    # Named rounded up to the minute, as a send held back names it, so nothing goes to the
    # device before the time named.
    assert sent.text.endswith(" Nothing more is sent to 1 device until Sun Dec 20, 12:01 PM EST.")
    services.statuses[PHONE.endpoint] = 201
    held = send_at_once(
        notifier(store, services), NOTE, TTL, to=[PHONE], clock=Clock(HERE + timedelta(hours=1))
    )
    assert held.reached == 0
    assert "12:01 PM" in held.text


def test_a_wait_with_a_time_takes_the_place_of_a_longer_one(store: Store) -> None:
    services = KeptMeanwhile(store, NOW + timedelta(hours=1), phone=429)
    services.headers[PHONE.endpoint] = {"Retry-After": "120"}

    sent = send_at_once(notifier(store, services), NOTE, TTL, to=[PHONE], clock=Clock(HERE))

    # The latest wait holds, as a watch's does.
    assert store.sent_tags(WAITS) == [wait_tag(PHONE_NAME, NOW + timedelta(minutes=2))]
    assert sent.text.endswith(
        " Nothing more is sent to 1 device until Sun Dec 20, 11:02 AM EST, as its push service "
        "asked."
    )


class Unwritable(Store):
    """A store whose devices and waits can be read, but in which nothing can be kept."""

    def save_sent(self, tag: str, now: datetime, *, replacing: str | None = None) -> None:
        raise StoreError(f"the store at {self.path.name} could not be used (OperationalError).")


def test_a_wait_that_cannot_be_kept_is_said(tmp_path: Path) -> None:
    store = Unwritable(tmp_path / FILE_NAME)
    store.save_device(PHONE, NOW)
    store.save_device(LAPTOP, NOW)
    services = PushServices(phone=429, laptop=429)
    services.headers[PHONE.endpoint] = {"Retry-After": "600"}
    services.headers[LAPTOP.endpoint] = {"Retry-After": "600"}

    sent = send_at_once(notifier(store, services), NOTE, TTL, clock=Clock(HERE))

    assert sent.text.endswith(
        ". Nothing more is sent to 2 devices until Sun Dec 20, 11:10 AM EST, as their push "
        "services asked. The waits for 2 devices cannot be kept (the store at "
        f"{FILE_NAME} could not be used (OperationalError)), so the watches may send to them "
        "before then."
    )
    assert store.sent_tags(WAITS) == []


class ReadOnce(Store):
    """A store whose waits can be read once, before the send, and not after."""

    def __init__(self, path: Path) -> None:
        super().__init__(path)
        self.reads = 0

    def sent_tags(self, prefix: str) -> list[str]:
        self.reads += 1
        # A read of the waits reads those the alerts watch kept by week here, once, and the
        # rest with `sent_times`. So the second is the read after the send.
        if self.reads > 1:
            raise StoreError("the store could not be used (OperationalError).")
        return super().sent_tags(prefix)


def test_a_wait_kept_and_not_read_back_is_said_as_asked(tmp_path: Path) -> None:
    store = ReadOnce(tmp_path / FILE_NAME)
    store.save_device(PHONE, NOW)
    services = PushServices(phone=429)
    services.headers[PHONE.endpoint] = {"Retry-After": "600"}

    sent = send_at_once(notifier(store, services), NOTE, TTL, clock=Clock(HERE))

    assert sent.text.endswith(
        " Nothing more is sent to 1 device until Sun Dec 20, 11:10 AM EST, as its push service "
        "asked."
    )
    # The read after the send was tried, and failed.
    assert store.reads == 2
    kept = Store(store.path).sent_tags(WAITS)
    assert kept == [wait_tag(PHONE_NAME, NOW + timedelta(minutes=10))]


def test_waits_that_cannot_be_read_send_nothing(
    store: Store, monkeypatch: pytest.MonkeyPatch
) -> None:
    services = PushServices()

    def unreadable(prefix: str) -> list[str]:
        raise StoreError("the store could not be used (OperationalError).")

    monkeypatch.setattr(store, "sent_tags", unreadable)

    with pytest.raises(StoreError):
        send_at_once(notifier(store, services), NOTE, TTL, clock=Clock(HERE))
    assert services.requests == []


def test_without_a_store_nothing_is_sent() -> None:
    services = PushServices()

    sent = send_at_once(notifier(None, services), NOTE, TTL, clock=Clock(HERE))

    assert sent == Sent(NO_STORE)
    assert services.requests == []
