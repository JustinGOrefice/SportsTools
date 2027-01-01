"""Sending a notification to every device in the store, through a stand-in push service."""

import json
import logging
from collections.abc import Collection
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest

from sportstools.push.notify import NO_DEVICES, NO_STORE, Notification, Notifier, Sent
from sportstools.push.webpush import MOST_OCTETS, PushError, PushKey, Subscription
from sportstools.store import FILE_NAME, REFUSED, Reach, Store, StoreError, refused_tag
from tests.push.test_webpush import RFC_RECEIVER, RFC_SECRET, decrypt

NOW = datetime(2026, 12, 20, 16, 0, tzinfo=UTC)

# Made-up devices, with RFC 8291's example keys, so a test can read what each was sent.
PHONE = Subscription("https://fcm.googleapis.com/fcm/send/made-up-phone", RFC_RECEIVER, RFC_SECRET)
LAPTOP = Subscription(
    "https://wns2-by3p.notify.windows.com/w/?token=made-up", RFC_RECEIVER, RFC_SECRET
)

# One whose address holds a tab, and one whose key was cut short, as in a damaged store.
TABBED = Subscription("https://web.push.apple.com/made\tup-tablet", RFC_RECEIVER, RFC_SECRET)
CUT_SHORT = Subscription("https://web.push.apple.com/made-up-watch", RFC_RECEIVER[:-4], RFC_SECRET)

# What the phone is kept by while its push service refuses what it is sent.
PHONE_REFUSED = refused_tag(PHONE.endpoint)

NOTE = Notification("2 lineup alerts", "First line\nSecond line", "/#/alerts", "lineup")


class PushServices:
    """Stands in for every push service: answers each address with its status, 201 unless
    told otherwise, and its headers, none unless told otherwise, and keeps each request."""

    def __init__(self, **statuses: int) -> None:
        self.statuses = {PHONE.endpoint: statuses.get("phone", 201)} | {
            LAPTOP.endpoint: statuses.get("laptop", 201)
        }
        self.headers: dict[str, dict[str, str]] = {}
        self.requests: list[httpx.Request] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        endpoint = str(request.url)
        return httpx.Response(self.statuses[endpoint], headers=self.headers.get(endpoint, {}))

    def client(self) -> httpx.Client:
        return httpx.Client(transport=httpx.MockTransport(self.handler))


@pytest.fixture
def store(tmp_path: Path) -> Store:
    return Store(tmp_path / FILE_NAME)


def notifier(store: Store | None, services: PushServices) -> Notifier:
    return Notifier(
        PushKey.generate(),
        "mailto:owner@example.com",
        store,
        http=services.client,
        clock=NOW.timestamp,
    )


def test_a_notification_goes_to_every_device_in_the_store(store: Store) -> None:
    store.save_device(PHONE, NOW)
    store.save_device(LAPTOP, NOW + timedelta(minutes=1))
    services = PushServices()

    sent = notifier(store, services).send(NOTE, timedelta(minutes=45))

    assert sent == Sent(
        "Sent to 2 devices.", reached=2, endpoints=(PHONE.endpoint, LAPTOP.endpoint)
    )
    # An endpoint is a capability URL, so what it reached is left out of the repr.
    shown = repr(sent)
    assert "made-up" not in shown
    assert [str(request.url) for request in services.requests] == [
        PHONE.endpoint,
        LAPTOP.endpoint,
    ]
    first = services.requests[0]
    assert first.headers["TTL"] == "2700"
    assert first.headers["Urgency"] == "normal"
    assert json.loads(decrypt(first.content)) == {
        "title": "2 lineup alerts",
        "body": "First line\nSecond line",
        "url": "/#/alerts",
        "tag": "lineup",
    }


def test_a_notification_can_go_to_one_device_alone(store: Store) -> None:
    store.save_device(PHONE, NOW)
    store.save_device(LAPTOP, NOW)
    services = PushServices()

    sent = notifier(store, services).send(NOTE, timedelta(hours=1), to=[LAPTOP])

    assert sent == Sent("Sent to 1 device.", reached=1, endpoints=(LAPTOP.endpoint,))
    (request,) = services.requests
    assert str(request.url) == LAPTOP.endpoint


def test_a_device_that_turned_notifications_off_is_taken_out(store: Store) -> None:
    store.save_device(PHONE, NOW)
    store.save_device(LAPTOP, NOW)

    sent = notifier(store, PushServices(phone=410)).send(NOTE, timedelta(hours=1))

    assert sent == Sent(
        "Sent to 1 device. 1 device had turned notifications off, so it is no longer sent to.",
        reached=1,
        endpoints=(LAPTOP.endpoint,),
        # Named, so the alerts watch sends it nothing more at the same try.
        gone=(PHONE.endpoint,),
    )
    assert store.devices() == [LAPTOP]


def test_with_every_device_gone_nothing_was_sent(store: Store) -> None:
    store.save_device(PHONE, NOW)
    store.save_device(LAPTOP, NOW)

    sent = notifier(store, PushServices(phone=404, laptop=410)).send(NOTE, timedelta(hours=1))

    assert sent == Sent(
        "Not sent to any device. 2 devices had turned notifications off, so they are no "
        "longer sent to.",
        gone=(PHONE.endpoint, LAPTOP.endpoint),
    )
    assert store.devices() == []


def test_a_device_that_cannot_be_sent_to_is_taken_out_and_the_others_get_it(
    store: Store,
) -> None:
    for minute, device in enumerate([PHONE, TABBED, CUT_SHORT, LAPTOP]):
        store.save_device(device, NOW + timedelta(minutes=minute))
    services = PushServices()

    sent = notifier(store, services).send(NOTE, timedelta(hours=1))

    # Named as what it is, and not as its push service's word or the owner's doing.
    assert sent == Sent(
        "Sent to 2 devices. 2 devices had an address or a key that could not be used, so they "
        "are no longer sent to.",
        reached=2,
        endpoints=(PHONE.endpoint, LAPTOP.endpoint),
        gone=(TABBED.endpoint, CUT_SHORT.endpoint),
        unusable=(TABBED.endpoint, CUT_SHORT.endpoint),
    )
    assert "made" not in repr(sent)
    assert [str(request.url) for request in services.requests] == [PHONE.endpoint, LAPTOP.endpoint]
    assert store.devices() == [PHONE, LAPTOP]
    reach = store.reach()
    assert reach == Reach(devices=2)


def test_one_gone_and_one_that_cannot_be_sent_to_are_told_apart(store: Store) -> None:
    store.save_device(PHONE, NOW)
    store.save_device(TABBED, NOW)

    sent = notifier(store, PushServices(phone=410)).send(NOTE, timedelta(hours=1))

    assert sent == Sent(
        "Not sent to any device. 1 device had turned notifications off, so it is no longer "
        "sent to. 1 device had an address or a key that could not be used, so it is no longer "
        "sent to.",
        gone=(PHONE.endpoint, TABBED.endpoint),
        unusable=(TABBED.endpoint,),
    )


def test_the_store_keeps_why_a_send_dropped_the_last_device(store: Store) -> None:
    store.save_device(CUT_SHORT, NOW)

    notifier(store, PushServices()).send(NOTE, timedelta(hours=1))

    reach = store.reach()
    assert reach == Reach(dropped_at=NOW, unusable=True)


class Unwritable(Store):
    """A store whose devices can be read but not taken out, as on a full disk."""

    def drop_device(self, endpoint: str, now: datetime, *, unusable: bool = False) -> bool:
        raise StoreError("the store at /data could not be used (OperationalError).")


def test_one_that_cannot_be_sent_to_while_the_store_cannot_be_written_hides_no_send(
    tmp_path: Path,
) -> None:
    store = Unwritable(tmp_path / FILE_NAME)
    store.save_device(TABBED, NOW)
    store.save_device(PHONE, NOW + timedelta(minutes=1))

    sent = notifier(store, PushServices()).send(NOTE, timedelta(hours=1))

    assert sent == Sent(
        "Sent to 1 device. 1 device had an address or a key that could not be used, but it "
        "cannot be taken out now (the store at /data could not be used (OperationalError)), so "
        "the next notification tries to take it out again.",
        reached=1,
        endpoints=(PHONE.endpoint,),
        gone=(TABBED.endpoint,),
        unusable=(TABBED.endpoint,),
    )
    assert store.devices() == [TABBED, PHONE]


def test_a_device_gone_while_the_store_cannot_be_written_hides_no_send(tmp_path: Path) -> None:
    store = Unwritable(tmp_path / FILE_NAME)
    store.save_device(PHONE, NOW)
    store.save_device(LAPTOP, NOW)

    sent = notifier(store, PushServices(laptop=410)).send(NOTE, timedelta(hours=1))

    # The phone got it, so a caller is told so, not that nothing went, and does not send it
    # again. The laptop stays, to be taken out at a later send.
    assert sent == Sent(
        "Sent to 1 device. 1 device had turned notifications off, but it cannot be taken out "
        "now (the store at /data could not be used (OperationalError)), so the next "
        "notification tries to take it out again.",
        reached=1,
        endpoints=(PHONE.endpoint,),
        # Named all the same: its subscription has ended, taken out or not.
        gone=(LAPTOP.endpoint,),
    )
    assert store.devices() == [PHONE, LAPTOP]


def test_devices_gone_that_cannot_be_taken_out_are_not_tried_again(tmp_path: Path) -> None:
    store = Unwritable(tmp_path / FILE_NAME)
    store.save_device(PHONE, NOW)
    store.save_device(LAPTOP, NOW)

    sent = notifier(store, PushServices(phone=404, laptop=410)).send(NOTE, timedelta(hours=1))

    # No device got it, and none will at a later try, so it is not one to try again.
    assert sent == Sent(
        "Not sent to any device. 2 devices had turned notifications off, but they cannot be "
        "taken out now (the store at /data could not be used (OperationalError)), so the next "
        "notification tries to take them out again.",
        gone=(PHONE.endpoint, LAPTOP.endpoint),
    )


def test_a_device_that_could_not_be_reached_is_named_and_kept(store: Store) -> None:
    store.save_device(PHONE, NOW)
    store.save_device(LAPTOP, NOW)

    sent = notifier(store, PushServices(laptop=500)).send(NOTE, timedelta(hours=1))

    assert sent == Sent(
        "Sent to 1 of 2 devices. Not sent to 1: its push service answered HTTP 500.",
        reached=1,
        endpoints=(PHONE.endpoint,),
        # Named apart from a device that had turned notifications off, so the alerts watch
        # can send it to the laptop again, alone.
        failed=(LAPTOP.endpoint,),
    )
    assert store.devices() == [PHONE, LAPTOP]
    # Like the devices it reached, those it did not are left out of the repr.
    shown = repr(sent)
    assert "made-up" not in shown


def test_each_device_is_named_by_what_came_of_it(store: Store) -> None:
    store.save_device(PHONE, NOW)
    store.save_device(LAPTOP, NOW)

    # The phone has turned notifications off, and the laptop's push service cannot be
    # reached.
    def handler(request: httpx.Request) -> httpx.Response:
        if str(request.url) == LAPTOP.endpoint:
            raise httpx.ConnectError("refused", request=request)
        return httpx.Response(410)

    def client() -> httpx.Client:
        return httpx.Client(transport=httpx.MockTransport(handler))

    sent = Notifier(PushKey.generate(), None, store, http=client, clock=NOW.timestamp).send(
        NOTE, timedelta(hours=1)
    )

    # The laptop alone is one to send it to again: the phone is gone, and not named.
    assert sent == Sent(
        "Not sent: its push service could not be reached (ConnectError). 1 device had turned "
        "notifications off, so it is no longer sent to.",
        again=True,
        failed=(LAPTOP.endpoint,),
        gone=(PHONE.endpoint,),
    )
    assert store.devices() == [LAPTOP]
    # Those gone are left out of the repr too.
    assert "made-up" not in repr(sent)


def test_when_no_device_got_it_a_later_try_may_do_better(store: Store) -> None:
    store.save_device(PHONE, NOW)

    sent = notifier(store, PushServices(phone=503)).send(NOTE, timedelta(hours=1))

    assert sent == Sent(
        "Not sent: its push service answered HTTP 503.", again=True, failed=(PHONE.endpoint,)
    )


def test_a_device_whose_push_service_refuses_it_for_good_is_named_apart(store: Store) -> None:
    store.save_device(PHONE, NOW)
    store.save_device(LAPTOP, NOW)

    sent = notifier(store, PushServices(laptop=403)).send(NOTE, timedelta(hours=1))

    # Not among those to send it to again, since it would get the same answer.
    assert sent == Sent(
        "Sent to 1 of 2 devices. Not sent to 1: its push service answered HTTP 403, which "
        "refused the service's key: if the key was replaced, turn notifications off and on "
        "again on that device.",
        reached=1,
        endpoints=(PHONE.endpoint,),
        refused=(LAPTOP.endpoint,),
    )
    assert store.devices() == [PHONE, LAPTOP]
    assert "made-up" not in repr(sent)


def test_when_every_device_refused_it_for_good_a_later_try_would_do_no_better(
    store: Store,
) -> None:
    store.save_device(PHONE, NOW)

    sent = notifier(store, PushServices(phone=413)).send(NOTE, timedelta(hours=1))

    assert sent == Sent(
        "Not sent: its push service answered HTTP 413, which found the notification too long.",
        refused=(PHONE.endpoint,),
    )


def test_a_device_whose_push_service_takes_no_more_for_now_says_how_long_to_wait(
    store: Store,
) -> None:
    store.save_device(PHONE, NOW)
    store.save_device(LAPTOP, NOW)
    services = PushServices(phone=429, laptop=429)
    services.headers = {LAPTOP.endpoint: {"Retry-After": "120"}}

    sent = notifier(store, services).send(NOTE, timedelta(hours=1))

    # Both are to send it to again, the laptop no sooner than 2 minutes on.
    busy = "its push service answered HTTP 429, which is taking no more notifications for now"
    assert sent == Sent(
        f"Not sent: {busy}; {busy}.",
        again=True,
        failed=(PHONE.endpoint, LAPTOP.endpoint),
        busy=((PHONE.endpoint, None), (LAPTOP.endpoint, timedelta(minutes=2))),
    )
    assert "made-up" not in repr(sent)


@pytest.mark.parametrize("status", [503, 406])
def test_a_503_or_a_406_asks_the_watch_to_wait_only_with_a_retry_after(
    store: Store, status: int
) -> None:
    store.save_device(PHONE, NOW)
    store.save_device(LAPTOP, NOW)
    services = PushServices(phone=status, laptop=status)
    services.headers = {LAPTOP.endpoint: {"Retry-After": "120"}}

    sent = notifier(store, services).send(NOTE, timedelta(hours=1))

    # Both are to send it to again, and the laptop alone no sooner than 2 minutes on, as
    # with a 429: for a 503 as the owner chose on 2026-12-22, and for a 406 as Microsoft's
    # page on its push service's answers says.
    unavailable = f"its push service answered HTTP {status}"
    assert sent == Sent(
        f"Not sent: {unavailable}; {unavailable}.",
        again=True,
        failed=(PHONE.endpoint, LAPTOP.endpoint),
        busy=((LAPTOP.endpoint, timedelta(minutes=2)),),
    )


def test_a_401_is_a_refusal_for_good(store: Store) -> None:
    store.save_device(PHONE, NOW)

    sent = notifier(store, PushServices(phone=401)).send(NOTE, timedelta(hours=1))

    assert sent == Sent(
        "Not sent: its push service answered HTTP 401, which refused the service's signature: "
        "if the key was replaced, turn notifications off and on again on that device.",
        refused=(PHONE.endpoint,),
    )


def test_without_devices_or_a_store_nothing_is_sent(store: Store) -> None:
    services = PushServices()

    assert notifier(store, services).send(NOTE, timedelta(hours=1)) == Sent(NO_DEVICES)
    assert notifier(None, services).send(NOTE, timedelta(hours=1)) == Sent(NO_STORE)
    assert notifier(None, services).devices() == []
    assert services.requests == []


def test_the_devices_a_send_was_held_back_from_are_counted_with_the_rest(store: Store) -> None:
    store.save_device(PHONE, NOW)
    store.save_device(LAPTOP, NOW)
    services = PushServices(laptop=500)
    held = "its push service asked to wait, and the wait ends at Sun Dec 20, 11:15 AM EST"

    sent = notifier(store, services).send(NOTE, timedelta(hours=1), to=[LAPTOP], held_back=[held])

    assert sent == Sent(
        f"Not sent: its push service answered HTTP 500; {held}.",
        again=True,
        failed=(LAPTOP.endpoint,),
    )
    services.statuses[LAPTOP.endpoint] = 201
    sent = notifier(store, services).send(NOTE, timedelta(hours=1), to=[LAPTOP], held_back=[held])
    assert sent.text == f"Sent to 1 of 2 devices. Not sent to 1: {held}."
    # Held back from every device, it is not sent, and says why, not that none has them on.
    services.requests.clear()
    alone = notifier(store, services).send(NOTE, timedelta(hours=1), to=[], held_back=[held])
    assert alone == Sent(f"Not sent: {held}.")
    assert services.requests == []


def test_a_notifier_names_its_store(store: Store) -> None:
    assert notifier(store, PushServices()).store is store
    assert notifier(None, PushServices()).store is None


def test_a_body_too_long_for_one_message_keeps_the_lines_that_fit() -> None:
    lines = [f"League {number}, FLEX: Somebody is listed Out. {'x' * 80}" for number in range(60)]
    note = Notification("60 lineup alerts", "\n".join(lines), "/#/alerts", "lineup")

    payload = note.payload()

    assert len(payload) <= MOST_OCTETS
    body = json.loads(payload)["body"].split("\n")
    kept = len(body) - 1
    assert body[:kept] == lines[:kept]
    assert body[-1] == f"And {60 - kept} more in the app."
    # One more line would not have fitted.
    longer = "\n".join([*lines[: kept + 1], f"And {60 - kept - 1} more in the app."])
    assert len(json.dumps({**json.loads(payload), "body": longer}).encode()) > MOST_OCTETS


def test_a_short_body_is_sent_whole_and_a_title_too_long_is_refused() -> None:
    assert json.loads(NOTE.payload())["body"] == NOTE.body
    one_long_line = Notification("Title", "x" * 5000, "/", "tag")
    assert json.loads(one_long_line.payload())["body"] == ""
    with pytest.raises(PushError, match="title is too long"):
        Notification("x" * 5000, "", "/", "tag").payload()


def at(store: Store, services: PushServices, now: datetime) -> Notifier:
    """A notifier at a time of the test's own."""
    return Notifier(PushKey.generate(), None, store, http=services.client, clock=now.timestamp)


def test_a_device_refused_is_kept_as_such_until_a_send_goes_through(store: Store) -> None:
    store.save_device(PHONE, NOW)
    store.save_device(LAPTOP, NOW)
    services = PushServices(phone=403)
    kept: list[dict[str, datetime]] = []

    # Refused twice, then not known to be: a push service that is busy, fails or asks to wait
    # says nothing of the next one. Then the phone gets one.
    for days, status in enumerate([403, 401, 500, 429, 201]):
        services.statuses[PHONE.endpoint] = status
        at(store, services, NOW + timedelta(days=days)).send(NOTE, timedelta(hours=1))
        kept.append(store.sent_times(REFUSED))

    assert kept == [{PHONE_REFUSED: NOW}] * 4 + [{}]


def test_a_device_that_was_never_refused_is_not_kept_when_a_send_fails(store: Store) -> None:
    store.save_device(PHONE, NOW)

    kept: list[list[str]] = []

    # Read after each, as the last, which goes through, would take a tag out.
    for status in (500, 429, 201):
        notifier(store, PushServices(phone=status)).send(NOTE, timedelta(hours=1))
        kept.append(store.sent_tags(REFUSED))

    assert kept == [[], [], []]


def test_a_device_refused_and_then_gone_leaves_nothing_behind(store: Store) -> None:
    store.save_device(PHONE, NOW)
    services = PushServices(phone=400)
    notifier(store, services).send(NOTE, timedelta(hours=1))
    before = store.sent_tags(REFUSED)
    services.statuses[PHONE.endpoint] = 410
    notifier(store, services).send(NOTE, timedelta(hours=1))
    after = store.sent_tags(REFUSED)

    assert before == [PHONE_REFUSED]
    assert after == []


@pytest.mark.parametrize("status", [404, 410])
def test_the_store_keeps_when_a_send_dropped_the_last_device(store: Store, status: int) -> None:
    store.save_device(PHONE, NOW)
    store.save_device(LAPTOP, NOW)
    services = PushServices(phone=status)
    day = timedelta(days=1)

    at(store, services, NOW + day).send(NOTE, timedelta(hours=1))
    one_left = store.reach()
    services.statuses[LAPTOP.endpoint] = status
    at(store, services, NOW + 2 * day).send(NOTE, timedelta(hours=1))
    none_left = store.reach()
    # With no device there is nothing to send to, and the time stays.
    at(store, services, NOW + 3 * day).send(NOTE, timedelta(hours=1))
    later = store.reach()

    assert one_left == Reach(devices=1)
    assert none_left == Reach(dropped_at=NOW + 2 * day)
    assert later == none_left


def test_devices_dropped_by_one_send_are_kept_as_the_last(store: Store) -> None:
    store.save_device(PHONE, NOW)
    store.save_device(LAPTOP, NOW)

    notifier(store, PushServices(phone=410, laptop=404)).send(NOTE, timedelta(hours=1))

    reach = store.reach()
    assert reach == Reach(dropped_at=NOW)


def test_a_device_turned_off_while_it_is_sent_to_is_not_kept_as_dropped(store: Store) -> None:
    store.save_device(PHONE, NOW)

    def handler(_: httpx.Request) -> httpx.Response:
        store.turn_off_device(PHONE.endpoint)
        return httpx.Response(410)

    def client() -> httpx.Client:
        return httpx.Client(transport=httpx.MockTransport(handler))

    Notifier(PushKey.generate(), None, store, http=client, clock=NOW.timestamp).send(
        NOTE, timedelta(hours=1)
    )

    reach = store.reach()
    assert reach == Reach()


class KeepsNoRefusal(Store):
    """A store whose devices can be read, and which can keep nothing, as on a full disk."""

    def save_refusals(
        self, refused: Collection[str], reached: Collection[str], now: datetime
    ) -> None:
        raise StoreError("the store at /data could not be used (OperationalError).")


def test_a_refusal_that_cannot_be_kept_changes_nothing_of_the_send(
    store: Store, caplog: pytest.LogCaptureFixture
) -> None:
    store.save_device(PHONE, NOW)
    store.save_device(LAPTOP, NOW)
    full = KeepsNoRefusal(store.path)

    with caplog.at_level(logging.WARNING, logger="sportstools"):
        sent = notifier(full, PushServices(laptop=403)).send(NOTE, timedelta(hours=1))
    as_ever = notifier(store, PushServices(laptop=403)).send(NOTE, timedelta(hours=1))

    messages = [entry.getMessage() for entry in caplog.records]
    assert sent == as_ever
    assert messages == [
        "Which push services refuse notifications cannot be kept: the store at /data could not "
        "be used (OperationalError)."
    ]
