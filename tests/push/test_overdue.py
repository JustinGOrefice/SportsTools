"""The notification that a backup or a watch needs a look, sent through the real notifier to
stand-in push services, from lines on made-up services."""

import json
from collections.abc import Sequence
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from sportstools.backup import archive
from sportstools.bets import watch as closes
from sportstools.config import Settings
from sportstools.promos.models import PENNSYLVANIA
from sportstools.push import watch as alerts_watch
from sportstools.push.digest_watch import owed_tag, waited_tag
from sportstools.push.notify import NO_DEVICES, NOT_SENT, Notifier
from sportstools.push.overdue import APART, DOWN, ServiceCheck, down_tag
from sportstools.push.watch import LINEUP, WAITS, wait_tag
from sportstools.push.webpush import device_name
from sportstools.services import (
    ALERTS,
    BACKUP,
    CLOSES,
    DIGEST,
    OFFSITE,
    PLAYERS,
    SENDERS,
    SERVICES,
    Recorder,
    ServiceLine,
    service_lines,
)
from sportstools.sleeper import refresh
from sportstools.store import (
    DROPPED,
    FILE_NAME,
    REFUSED,
    UNUSABLE,
    Store,
    StoreError,
    refused_tag,
)
from tests.push.test_notify import LAPTOP, NOTE, PHONE, PushServices, notifier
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
        # Whether no device gets what the watches send, as every push service refuses it.
        self.refusing = False
        # Whether the watch could keep its own record, as it cannot while the disk is full.
        self.recording = True
        self.failure: BaseException | None = None
        self.check = ServiceCheck(
            me,
            self.lines,
            found,
            kept=lambda: self.recording,
            clock=self.clock,
            say=self.said.append,
        )

    def clock(self) -> datetime:
        return self.now

    def lines(self, _now: datetime) -> Sequence[ServiceLine]:
        if self.failure is not None:
            raise self.failure
        lines = [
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
        if not self.refusing:
            return lines
        return [
            replace(line, text="Refused.", flagged=True, reaches_none=True)
            if line.service in SENDERS and not line.flagged
            else line
            for line in lines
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
            "A service needs a look, at Thu Dec 31, 1:30 PM EST:\nThe backup is down.\nSent to "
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

    # As after a deploy, with every record old for a moment: 30 looks in 29 minutes.
    beside.looks(30, timedelta(minutes=1))
    early = len(services.requests)
    beside.looks()

    reported = bodies(services)
    assert early == 0
    assert reported == ["The close-watch is down."]


def test_the_two_looks_are_as_far_apart_as_any_watch_waits() -> None:
    # So that, on a computer that slept, every watch still running has looked by the second.
    waits = (
        archive.CHECK_EVERY,
        closes.RECHECK,
        alerts_watch.RECHECK,
        refresh.RECHECK,
    )

    longest = max(waits)

    assert longest <= APART


def test_a_watch_still_waiting_after_the_computer_slept_is_not_reported(store: Store) -> None:
    services = PushServices()
    beside = Beside(ALERTS, notifier(store, services))
    # The computer wakes. The alerts' watch looks, and again 15 minutes later for a round's
    # check, and the digest's watch, which had 20 minutes of its wait left, only after that.
    beside.down = {DIGEST}
    beside.looks(2, timedelta(minutes=15))
    beside.down = set()
    beside.looks(2)

    assert services.requests == []


def test_a_computer_that_slept_between_two_looks_starts_the_count_again(store: Store) -> None:
    services = PushServices()
    beside = Beside(ALERTS, notifier(store, services))
    # Awake a moment, long enough for the alerts' watch to look and no other, then asleep.
    beside.down = {DIGEST}
    beside.looks(1, timedelta(hours=4))
    # The others looked as it fell asleep, so their records are old again, and new by the next.
    beside.looks(1)
    after_waking = len(services.requests)
    beside.down = {CLOSES}
    beside.looks(3)

    reported = bodies(services)
    assert after_waking == 0
    # One that has stopped is reported all the same.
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
        (datetime(2026, 12, 31, 20, 20, tzinfo=PENNSYLVANIA), "Thu Dec 31, 8:50 PM EST"),
        # Seen for the second time at 9 PM, it waits for the next day.
        (datetime(2026, 12, 30, 20, 30, tzinfo=PENNSYLVANIA), "Thu Dec 31, 9:00 AM EST"),
    ],
)
def test_nothing_is_sent_at_night(store: Store, found: datetime, sends: str) -> None:
    services = PushServices()
    beside = Beside(ALERTS, notifier(store, services), found)
    beside.down = {BACKUP}

    beside.looks(2 * 14)

    assert len(services.requests) == 1
    assert beside.said[0].startswith(f"A service needs a look, at {sends}:\n")


def test_one_well_by_the_morning_is_dropped(store: Store) -> None:
    services = PushServices()
    beside = Beside(
        ALERTS, notifier(store, services), datetime(2026, 12, 31, 2, 0, tzinfo=PENNSYLVANIA)
    )
    beside.down = {BACKUP}
    beside.looks(2 * 6)
    beside.down = set()
    beside.looks(2 * 6)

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
        f"A service needs a look, at Thu Dec 31, 1:30 PM EST:\nThe backup is down.\n{NOT_SENT}"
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


def test_a_full_disk_sends_one_notification(store: Store) -> None:
    full = FullDisk(store.path)
    services = PushServices()
    alerts = Beside(ALERTS, notifier(full, services))
    digest = Beside(DIGEST, notifier(full, services))
    alerts.recording = digest.recording = False
    # No service can keep a record, so each looks stopped in turn, the two watches to each
    # other as well, and the copier last.
    stages = [
        {CLOSES, BACKUP},
        {CLOSES, BACKUP, ALERTS, DIGEST, PLAYERS},
        {CLOSES, BACKUP, ALERTS, DIGEST, PLAYERS},
        set(SERVICES),
        set(SERVICES),
        set(SERVICES),
    ]
    for down in stages:
        for watch in (alerts, digest):
            watch.down = watch.stopped = down
            watch.looks()
    during = [message["tag"] for message in sent(services)]
    # There is room again. Every record is still old at the alerts' watch's next look, and
    # new by the one after. The off-server copy, which was never reported, is well then too.
    full.full = False
    for down in (set(SERVICES) - {ALERTS}, set(), set()):
        for watch in (alerts, digest):
            watch.recording = True
            watch.down = watch.stopped = down
            watch.looks()
    after = len(services.requests)
    # The next outage is reported as any is.
    alerts.down = {CLOSES}
    alerts.looks(3)

    kept = full.sent_tags(DOWN)
    assert during == ["services-backup-close-watch-digest-watch-refresh-watch"]
    assert after == 1
    assert len(services.requests) == 2
    assert kept == [down_tag(CLOSES)]


def test_a_disk_that_fills_after_an_outage_was_reported_is_reported_too(store: Store) -> None:
    services = PushServices()
    beside = Beside(ALERTS, notifier(store, services))
    beside.down = {CLOSES}
    beside.looks(2)
    beside.recording = False
    beside.down = {CLOSES, BACKUP, PLAYERS}
    beside.looks(4)

    reported = bodies(services)
    assert reported == [
        "The close-watch is down.",
        "The backup is down.\nThe refresh-watch is down.",
    ]


def test_the_digest_s_watch_goes_on_for_an_alerts_watch_that_had_stopped_before_the_disk_filled(
    store: Store,
) -> None:
    services = PushServices()
    digest = Beside(DIGEST, notifier(store, services))
    digest.down = digest.stopped = {ALERTS}
    digest.looks(2)
    digest.recording = False
    digest.down = digest.stopped = {ALERTS, BACKUP, CLOSES}
    digest.looks(4)

    reported = bodies(services)
    assert reported == [
        "The alerts-watch is down.",
        "The backup is down.\nThe close-watch is down.",
    ]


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


def test_a_watch_that_looks_takes_out_that_it_had_stopped(store: Store) -> None:
    services = PushServices()
    alerts = Beside(ALERTS, notifier(store, services))
    alerts.down = {DIGEST}
    alerts.looks(2)
    # The alerts' watch stops, and only then is the digest's well for a time.
    digest = Beside(DIGEST, notifier(store, services), alerts.now)
    digest.down = digest.stopped = {ALERTS}
    digest.looks(3)
    between = store.sent_tags(DOWN)
    # It has stopped anew by the time the alerts' watch is back.
    again = Beside(ALERTS, notifier(store, services), digest.now)
    again.down = {DIGEST}
    again.looks(3)

    reported = bodies(services)
    kept = store.sent_tags(DOWN)
    assert reported == [
        "The digest-watch is down.",
        "The alerts-watch is down.",
        "The digest-watch is down.",
    ]
    assert between == [down_tag(ALERTS)]
    assert kept == [down_tag(DIGEST)]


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


def test_push_services_that_refuse_are_no_outage_to_report(store: Store) -> None:
    services = PushServices()
    watches = [Beside(me, notifier(store, services)) for me in (ALERTS, DIGEST)]

    for watch in watches:
        watch.refusing = True
        # For three days.
        watch.looks(2 * 24 * 3)

    kept = store.sent_tags(DOWN)
    assert services.requests == []
    assert [watch.said for watch in watches] == [[], []]
    assert kept == []


def test_a_watch_well_again_but_for_the_push_services_is_no_longer_reported(store: Store) -> None:
    services = PushServices()
    beside = Beside(ALERTS, notifier(store, services))
    beside.down = {DIGEST}
    beside.looks(2)
    during = store.sent_tags(DOWN)
    beside.down = set()
    beside.refusing = True
    beside.looks()
    between = store.sent_tags(DOWN)
    # So when it stops again while they refuse, that is an outage of its own.
    beside.down = {DIGEST}
    beside.looks(2)

    reported = bodies(services)
    assert during == ["service-down-digest-watch"]
    assert between == []
    assert reported == ["The digest-watch is down."] * 2


@pytest.mark.parametrize(("status", "asked_again"), [(403, True), (410, False)])
def test_a_phone_out_of_reach_flags_the_page_and_sends_nothing_until_a_watch_stops(
    store: Store, status: int, *, asked_again: bool
) -> None:
    services = PushServices(phone=status)
    sender = notifier(store, services)
    settings = Settings(
        sleeper_username=None,
        cache_dir=store.path.parent / "cache",
        data_dir=store.path.parent,
        push_key=sender.key.setting(),
    )
    beside = Beside(ALERTS, sender)
    check = ServiceCheck(
        ALERTS,
        lambda now: service_lines(settings, now),
        sender,
        kept=lambda: True,
        clock=beside.clock,
        say=beside.said.append,
    )
    alerts = Recorder(settings.data_dir, ALERTS, beside.clock)
    digest = Recorder(settings.data_dir, DIGEST, beside.clock)

    def look(count: int, *running: Recorder) -> list[bool]:
        """Look half an hour apart, with a record of each watch still running, and say which
        lines were flagged only since no device gets anything by the last."""
        for _ in range(count):
            beside.now += APART
            for record in running:
                record.looked(APART, well=True)
            check()
        return [line.reaches_none for line in service_lines(settings, beside.now)]

    # A round's alerts are refused, or find that the phone's subscription has ended, and it
    # is the one notification the phone was sent.
    sender.send(NOTE, timedelta(hours=1))
    while_both_run = look(48, alerts, digest)
    asked = len(services.requests)
    # The digest's watch stops at noon the next day, which is reported as ever, to the phone
    # while the store has it, and in the log.
    while_one_does = look(4, alerts)
    after = len(services.requests)

    assert while_both_run == [True, True]
    assert asked == 1
    assert while_one_does == [True, False]
    assert (after > asked) == asked_again
    assert "The weekly digest's watch seems to have stopped" in beside.said[0]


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
    refusal = refused_tag(PHONE.endpoint)

    clashes = [
        (one, other)
        for one in [*mine, refusal]
        for other in others
        if one.startswith(other) or other.startswith((DOWN, REFUSED))
    ]
    # Nor is either of these two taken for the other.
    taken = [tag for tag in mine if tag.startswith(REFUSED)]
    taken += [tag for tag in [refusal] if tag.startswith(DOWN)]

    assert clashes == []
    assert taken == []


@pytest.mark.parametrize("dropped", [DROPPED, UNUSABLE])
def test_that_the_last_device_was_dropped_is_taken_for_no_other_tag(dropped: str) -> None:
    prefixes = [LINEUP, WAITS, "digest-", DOWN, REFUSED]

    clashes = [
        prefix for prefix in prefixes if dropped.startswith(prefix) or prefix.startswith(dropped)
    ]

    assert clashes == []
