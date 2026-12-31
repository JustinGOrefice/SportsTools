"""The notification that a backup or a watch needs a look, sent through the real notifier to
stand-in push services, from lines on made-up services."""

import json
from collections.abc import Sequence
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from sportstools.promos.models import PENNSYLVANIA
from sportstools.push.digest_watch import owed_tag, waited_tag
from sportstools.push.notify import NO_DEVICES, NOT_SENT, Notifier
from sportstools.push.overdue import APART, DOWN, ServiceCheck, down_tag
from sportstools.push.watch import LINEUP, WAITS, device_name, wait_tag
from sportstools.services import (
    ALERTS,
    BACKUP,
    CLOSES,
    DIGEST,
    OFFSITE,
    PLAYERS,
    SERVICES,
    ServiceLine,
)
from sportstools.store import FILE_NAME, Store, StoreError
from tests.push.test_notify import LAPTOP, PHONE, PushServices, notifier
from tests.push.test_webpush import decrypt

# 1:00 PM Eastern on a Thursday.
NOON = datetime(2026, 12, 31, 13, 0, tzinfo=PENNSYLVANIA)


@pytest.fixture
def store(tmp_path: Path) -> Store:
    found = Store(tmp_path / FILE_NAME)
    found.save_device(PHONE, NOON)
    return found


class Beside:
    """The services beside a watch, and the check that the watch makes of them."""

    def __init__(self, me: str, found: Notifier | None, now: datetime = NOON) -> None:
        self.now = now
        self.said: list[str] = []
        # Which services are flagged, and which have a record at all.
        self.down: set[str] = set()
        self.stopped: set[str] = set()
        self.recorded = set(SERVICES)
        self.failure: BaseException | None = None
        self.check = ServiceCheck(me, self.lines, found, clock=self.clock, say=self.said.append)

    def clock(self) -> datetime:
        return self.now

    def lines(self, _now: datetime) -> Sequence[ServiceLine]:
        if self.failure is not None:
            raise self.failure
        return [
            ServiceLine(
                service,
                service.title(),
                f"The {service} is `down`." if service in self.down else "Last looked.",
                flagged=service in self.down,
                running=service not in self.stopped,
            )
            for service in SERVICES
            if service in self.recorded
        ]

    def looks(self, count: int = 1, apart: timedelta = APART) -> None:
        """Look now, and again each time `apart` has passed since."""
        for _ in range(count):
            self.check()
            self.now += apart


def sent(services: PushServices) -> list[dict[str, str]]:
    return [json.loads(decrypt(request.content)) for request in services.requests]


def bodies(services: PushServices) -> list[str]:
    return [message["body"] for message in sent(services)]


def test_a_service_seen_flagged_twice_is_reported_once(store: Store) -> None:
    services = PushServices()
    beside = Beside(ALERTS, notifier(store, services))
    beside.down = {BACKUP}

    beside.looks(5)

    messages = sent(services)
    assert messages == [
        {
            "title": "A service needs a look",
            "body": "The backup is down.",
            "url": "/#/settings",
            "tag": "services-backup",
        }
    ]
    assert beside.said == [
        (
            "A service needs a look, at Thu Dec 31, 1:10 PM EST:\nThe backup is down.\nSent to "
            "1 device."
        )
    ]
    assert services.requests[0].headers["TTL"] == "86400"
    kept = store.sent_tags(DOWN)
    assert kept == ["service-down-backup"]


def test_looks_close_together_do_not_report_it(store: Store) -> None:
    services = PushServices()
    beside = Beside(ALERTS, notifier(store, services))
    beside.down = {CLOSES}

    # As after a deploy, with every record old for a moment: ten looks in nine minutes.
    beside.looks(10, timedelta(minutes=1))
    early = len(services.requests)
    beside.looks()

    reported = bodies(services)
    assert early == 0
    assert reported == ["The close-watch is down."]


def test_a_service_well_again_by_the_second_look_is_not_reported(store: Store) -> None:
    services = PushServices()
    beside = Beside(ALERTS, notifier(store, services))
    beside.down = {CLOSES}
    beside.looks()
    beside.down = set()
    beside.looks()
    # Flagged anew, it is counted from now.
    beside.down = {CLOSES}
    beside.looks()

    assert services.requests == []


def test_the_next_outage_is_reported_too(store: Store) -> None:
    services = PushServices()
    beside = Beside(ALERTS, notifier(store, services))
    beside.down = {PLAYERS}
    beside.looks(3)
    beside.down = set()
    beside.looks()
    between = store.sent_tags(DOWN)
    beside.down = {PLAYERS}
    beside.looks(3)

    reported = bodies(services)
    # Nothing is sent when it is well again.
    assert reported == ["The refresh-watch is down."] * 2
    assert between == []


def test_those_flagged_together_go_in_one_notification(store: Store) -> None:
    services = PushServices()
    beside = Beside(ALERTS, notifier(store, services))
    beside.down = {PLAYERS, BACKUP, OFFSITE}

    beside.looks(3)

    messages = sent(services)
    assert messages == [
        {
            "title": "3 services need a look",
            # In the page's order.
            "body": (
                "The backup is down.\nThe backup-offsite is down.\nThe refresh-watch is down."
            ),
            "url": "/#/settings",
            "tag": "services-backup-backup-offsite-refresh-watch",
        }
    ]
    kept = store.sent_tags(DOWN)
    assert kept == [down_tag(service) for service in (BACKUP, OFFSITE, PLAYERS)]


def test_a_watch_started_again_does_not_report_it_again(store: Store) -> None:
    services = PushServices()
    first = Beside(ALERTS, notifier(store, services))
    first.down = {BACKUP}
    first.looks(2)

    again = Beside(ALERTS, notifier(store, services), first.now)
    again.down = {BACKUP}
    again.looks(3)

    assert len(services.requests) == 1


@pytest.mark.parametrize(
    ("found", "sends"),
    [
        # At 2 AM, as when the nightly backup fails, it waits for the morning.
        (datetime(2026, 12, 31, 2, 0, tzinfo=PENNSYLVANIA), "Thu Dec 31, 9:00 AM EST"),
        (datetime(2026, 12, 31, 20, 40, tzinfo=PENNSYLVANIA), "Thu Dec 31, 8:50 PM EST"),
        # Seen for the second time at 9 PM, it waits for the next day.
        (datetime(2026, 12, 30, 20, 50, tzinfo=PENNSYLVANIA), "Thu Dec 31, 9:00 AM EST"),
    ],
)
def test_nothing_is_sent_at_night(store: Store, found: datetime, sends: str) -> None:
    services = PushServices()
    beside = Beside(ALERTS, notifier(store, services), found)
    beside.down = {BACKUP}

    beside.looks(6 * 14)

    assert len(services.requests) == 1
    assert beside.said[0].startswith(f"A service needs a look, at {sends}:\n")


def test_one_well_by_the_morning_is_dropped(store: Store) -> None:
    services = PushServices()
    beside = Beside(
        ALERTS, notifier(store, services), datetime(2026, 12, 31, 2, 0, tzinfo=PENNSYLVANIA)
    )
    beside.down = {BACKUP}
    beside.looks(6 * 6)
    beside.down = set()
    beside.looks(6 * 6)

    assert services.requests == []
    assert beside.said == []


def test_one_that_reached_no_device_is_tried_at_each_look_and_said_once(store: Store) -> None:
    services = PushServices(phone=500)
    beside = Beside(ALERTS, notifier(store, services))
    beside.down = {BACKUP}

    beside.looks(4)
    tried = len(services.requests)
    kept = store.sent_tags(DOWN)
    services.statuses[PHONE.endpoint] = 201
    beside.looks(2)

    assert tried == 3
    assert kept == []
    assert len(services.requests) == 4
    assert [line.splitlines()[-1] for line in beside.said] == [
        "Not sent: its push service answered HTTP 500.",
        "Sent to 1 device.",
    ]


def test_with_no_device_it_waits_for_one(tmp_path: Path) -> None:
    services = PushServices()
    store = Store(tmp_path / FILE_NAME)
    beside = Beside(ALERTS, notifier(store, services))
    beside.down = {BACKUP}
    beside.looks(3)
    store.save_device(PHONE, NOON)
    beside.looks()

    assert [line.splitlines()[-1] for line in beside.said] == [NO_DEVICES, "Sent to 1 device."]


def test_it_keeps_to_a_wait_a_push_service_asked_for(store: Store) -> None:
    store.save_device(LAPTOP, NOON)
    until = NOON + timedelta(hours=2)
    store.save_sent(wait_tag(device_name(PHONE.endpoint), until), NOON)
    services = PushServices()
    beside = Beside(ALERTS, notifier(store, services))
    beside.down = {BACKUP}

    beside.looks(2)

    assert [str(request.url) for request in services.requests] == [LAPTOP.endpoint]
    assert "its push service asked to wait" in beside.said[0]


def test_with_no_key_it_is_only_printed_once() -> None:
    beside = Beside(ALERTS, None)
    beside.down = {BACKUP}

    beside.looks(4)

    assert beside.said == [
        f"A service needs a look, at Thu Dec 31, 1:10 PM EST:\nThe backup is down.\n{NOT_SENT}"
    ]


class FullDisk(Store):
    """A store that can be read and not written, while `full`."""

    full = True

    def save_sent(self, tag: str, now: datetime, *, replacing: str | None = None) -> None:
        if self.full:
            raise StoreError("the store could not be used (OperationalError).")
        super().save_sent(tag, now, replacing=replacing)

    def forget_sent(self, tag: str) -> None:
        if self.full:
            raise StoreError("the store could not be used (OperationalError).")
        super().forget_sent(tag)


def test_while_the_store_cannot_be_written_memory_keeps_what_was_reported(store: Store) -> None:
    full = FullDisk(store.path)
    services = PushServices()
    beside = Beside(ALERTS, notifier(full, services))
    beside.down = {BACKUP}
    beside.looks(4)
    during = full.sent_tags(DOWN)
    # Kept once it can be.
    full.full = False
    beside.looks()
    after = full.sent_tags(DOWN)

    assert len(services.requests) == 1
    assert during == []
    assert after == [down_tag(BACKUP)]


def test_an_outage_after_one_the_store_could_not_take_out_is_reported(store: Store) -> None:
    full = FullDisk(store.path)
    full.full = False
    services = PushServices()
    beside = Beside(ALERTS, notifier(full, services))
    beside.down = {BACKUP}
    beside.looks(2)
    full.full = True
    beside.down = set()
    beside.looks()
    beside.down = {BACKUP}
    beside.looks(2)

    assert len(services.requests) == 2


def test_a_store_that_cannot_be_read_sends_nothing_and_is_tried_again(
    store: Store, monkeypatch: pytest.MonkeyPatch
) -> None:
    services = PushServices()
    beside = Beside(ALERTS, notifier(store, services))
    beside.down = {BACKUP}

    def refuse(_self: Store, *_: object) -> list[str]:
        raise StoreError("the store could not be used (DatabaseError).")

    with monkeypatch.context() as broken:
        broken.setattr(Store, "sent_tags", refuse)
        broken.setattr(Store, "devices", refuse)
        beside.looks(3)
    said = list(beside.said)
    beside.looks()

    assert [line.splitlines()[-1] for line in said] == [
        ("Not sent: the devices cannot be read now (the store could not be used (DatabaseError)).")
    ]
    assert len(services.requests) == 1


def test_a_check_that_fails_stops_nothing_and_is_said_once(store: Store) -> None:
    services = PushServices()
    beside = Beside(ALERTS, notifier(store, services))
    beside.failure = RuntimeError("anything at all")

    beside.looks(3)
    said = list(beside.said)
    beside.failure = None
    beside.looks()
    beside.failure = RuntimeError("anything at all")
    beside.looks()

    line = "The other services cannot be checked now (RuntimeError)."
    assert said == [line]
    # After a check that went well, it is news again.
    assert beside.said == [line, line]


def test_ctrl_c_stops_the_check_too(store: Store) -> None:
    beside = Beside(ALERTS, notifier(store, PushServices()))
    # What Ctrl+C raises is no failure of the check's.
    beside.failure = KeyboardInterrupt()

    with pytest.raises(KeyboardInterrupt):
        beside.check()


@pytest.mark.parametrize(
    ("me", "stopped", "recorded", "reports"),
    [
        # The alerts' watch checks every service but itself.
        (ALERTS, set(), set(SERVICES), set(SERVICES) - {ALERTS}),
        # The digest's checks the alerts' alone, which goes on checking the rest while it has
        # a problem of its own and still runs.
        (DIGEST, set(), set(SERVICES), {ALERTS}),
        # Once that has stopped, or has no record, the digest's checks the rest too.
        (DIGEST, {ALERTS}, set(SERVICES), set(SERVICES) - {DIGEST}),
        (DIGEST, set(), set(SERVICES) - {ALERTS}, set(SERVICES) - {DIGEST, ALERTS}),
    ],
)
def test_each_service_is_one_watch_s_to_report(
    store: Store, me: str, stopped: set[str], recorded: set[str], reports: set[str]
) -> None:
    services = PushServices()
    beside = Beside(me, notifier(store, services))
    beside.down = set(SERVICES)
    beside.stopped = stopped
    beside.recorded = recorded

    beside.looks(3)

    assert len(services.requests) == 1
    kept = set(store.sent_tags(DOWN))
    assert kept == {down_tag(service) for service in reports}


def test_the_two_watches_never_send_the_same_outage_twice(store: Store) -> None:
    services = PushServices()
    alerts = Beside(ALERTS, notifier(store, services))
    digest = Beside(DIGEST, notifier(store, services))
    # The backup stops first, and the alerts' watch reports it.
    for watch in (alerts, digest):
        watch.down = {BACKUP}
        watch.looks(3)
    # Then the alerts' watch stops, and the digest's takes the rest over.
    digest.down = {BACKUP, ALERTS}
    digest.stopped = {ALERTS}
    digest.looks(3)
    # Both are well again, and the backup stops anew once the alerts' watch is back.
    digest.down, digest.stopped = set(), set()
    digest.looks()
    alerts.now = digest.now
    alerts.down = set()
    alerts.looks()
    alerts.down = {BACKUP}
    alerts.looks(3)

    reported = bodies(services)
    assert reported == [
        "The backup is down.",
        "The alerts-watch is down.",
        "The backup is down.",
    ]


def test_with_no_key_what_the_digest_s_watch_took_over_is_not_remembered_for_good() -> None:
    digest = Beside(DIGEST, None)
    digest.down, digest.stopped = {BACKUP, ALERTS}, {ALERTS}
    digest.looks(2)
    # The alerts' watch is back, and what became of the backup is its to say.
    digest.down, digest.stopped = set(), set()
    digest.looks()
    digest.down, digest.stopped = {BACKUP, ALERTS}, {ALERTS}
    digest.looks(2)

    assert len(digest.said) == 2


def test_no_other_tag_is_taken_for_a_service_s() -> None:
    device = device_name(PHONE.endpoint)
    others = [
        LINEUP,
        WAITS,
        "digest-2026-17",
        owed_tag("digest-2026-17", device, NOON),
        waited_tag("digest-2026-17"),
    ]
    mine = [down_tag(service) for service in SERVICES]

    clashes = [
        (one, other)
        for one in mine
        for other in others
        if one.startswith(other) or other.startswith(DOWN)
    ]

    assert clashes == []
