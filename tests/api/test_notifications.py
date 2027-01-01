"""The web app's notifications: turning them on and off on a device, and a test, against a
stand-in push service. The devices are made up."""

import json
import logging
import sqlite3
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from sportstools import services
from sportstools.api.notifications import Devices
from sportstools.config import Settings
from sportstools.push.watch import WAITS, read_waits, wait_tag
from sportstools.push.webpush import PushKey, Subscription, device_name
from sportstools.services import ALERTS, DIGEST
from sportstools.services import Recorder as Watching
from sportstools.store import FILE_NAME, PATIENCE, Store, StoreError
from tests.api.builders import (
    FROM_APP,
    Recorder,
    log_in,
    make_client,
    make_engine,
    make_settings,
    network_client,
)
from tests.push.test_webpush import RFC_RECEIVER, RFC_SECRET, decrypt

ENDPOINT = "https://fcm.googleapis.com/fcm/send/made-up-phone"
DEVICE = {"endpoint": ENDPOINT, "keys": {"p256dh": RFC_RECEIVER, "auth": RFC_SECRET}}
SENT_BY_THE_WATCH = (
    "Each device that turns notifications on here gets the lineup alerts before each round of "
    "kickoffs while `sportstools alerts --watch` runs, and each league's week in one digest "
    "before the week's first game while `sportstools digest --watch` runs, as the "
    "alerts-watch and digest-watch services do on the server. Those two also send one when a "
    "backup or a watch needs a look."
)
# What an address the service will not send to is refused with.
ELSEWHERE = (
    "This browser's push service is not one the app sends to: those of Chrome, Firefox, Safari "
    "and Edge."
)


class PushService:
    """Stands in for the push service: answers `status`, with `headers`, and keeps each
    request."""

    def __init__(self) -> None:
        self.status = 201
        self.headers: dict[str, str] = {}
        self.requests: list[httpx.Request] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        return httpx.Response(self.status, headers=self.headers)

    def client(self) -> httpx.Client:
        return httpx.Client(transport=httpx.MockTransport(self.handler))


KEY = PushKey.generate()
NOW = datetime(2026, 12, 20, tzinfo=UTC)


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return make_settings(tmp_path, data_dir=tmp_path / "data", push_key=KEY.setting())


@pytest.fixture
def push_service() -> PushService:
    return PushService()


@pytest.fixture
def client(recorder: Recorder, settings: Settings, push_service: PushService) -> TestClient:
    devices = Devices(settings, http=push_service.client)
    return make_client(make_engine(recorder, settings), devices=devices)


def store(settings: Settings) -> Store:
    assert settings.data_dir is not None
    return Store(settings.data_dir / FILE_NAME)


def test_the_settings_give_the_key_a_browser_subscribes_with(client: TestClient) -> None:
    notifications = client.get("/api/settings").json()["notifications"]

    assert notifications == {
        "key": KEY.public,
        "text": f"{SENT_BY_THE_WATCH} No device has them on.",
        "devices": 0,
    }
    assert KEY.setting() not in client.get("/api/settings").text


def test_a_device_turns_notifications_on_and_off(client: TestClient, settings: Settings) -> None:
    turned_on = client.post("/api/push/devices", json=DEVICE, headers=FROM_APP)

    assert turned_on.status_code == 200
    assert turned_on.json() == {
        "text": "Notifications are on for this device. Send a test to see one.",
        "on": True,
        "notifications": {
            "key": KEY.public,
            "text": f"{SENT_BY_THE_WATCH} 1 device has them on.",
            "devices": 1,
        },
    }
    assert store(settings).devices() == [Subscription(ENDPOINT, RFC_RECEIVER, RFC_SECRET)]
    second = DEVICE | {"endpoint": "https://web.push.apple.com/made-up-iphone"}
    assert (
        client.post("/api/push/devices", json=second, headers=FROM_APP)
        .json()["notifications"]["text"]
        .endswith(" 2 devices have them on.")
    )

    turned_off = client.post(
        "/api/push/devices/remove", json={"endpoint": ENDPOINT}, headers=FROM_APP
    )

    off = turned_off.json()
    assert (off["text"], off["on"]) == ("Notifications are off for this device.", False)
    assert off["notifications"]["devices"] == 1
    assert [device.endpoint for device in store(settings).devices()] == [second["endpoint"]]
    # A device that was not on is off already.
    again = client.post("/api/push/devices/remove", json={"endpoint": ENDPOINT}, headers=FROM_APP)
    assert again.status_code == 200


def test_a_test_goes_to_this_device_alone(
    client: TestClient, settings: Settings, push_service: PushService
) -> None:
    client.post("/api/push/devices", json=DEVICE, headers=FROM_APP)
    other = Subscription("https://web.push.apple.com/made-up-iphone", RFC_RECEIVER, RFC_SECRET)
    store(settings).save_device(other, NOW)

    answer = client.post("/api/push/test", json={"endpoint": ENDPOINT}, headers=FROM_APP)

    assert answer.json()["text"] == "Sent to 1 device."
    (request,) = push_service.requests
    assert str(request.url) == ENDPOINT
    assert request.headers["Urgency"] == "normal"
    assert request.headers["TTL"] == "3600"
    assert json.loads(decrypt(request.content)) == {
        "title": "SportsTools",
        "body": (
            "Notifications work on this device. The lineup alerts come like this, before each "
            "round of kickoffs, and the weekly digest before each week's first game."
        ),
        "url": "/#/settings",
        "tag": "test",
    }


def test_a_test_that_fails_says_why_and_one_gone_is_taken_out(
    recorder: Recorder, settings: Settings, push_service: PushService
) -> None:
    devices = Devices(settings, http=push_service.client, clock=NOW.timestamp)
    client = make_client(make_engine(recorder, settings), devices=devices)
    client.post("/api/push/devices", json=DEVICE, headers=FROM_APP)
    push_service.status = 500
    answer = client.post("/api/push/test", json={"endpoint": ENDPOINT}, headers=FROM_APP)
    failed = answer.json()
    assert failed["text"] == "Not sent: its push service answered HTTP 500."
    # A later one may go through, so the device still has them on.
    assert failed["on"] is True

    push_service.status = 410
    gone = client.post("/api/push/test", json={"endpoint": ENDPOINT}, headers=FROM_APP)

    assert gone.json() == {
        "text": (
            "Not sent: this device's push service said that its notifications have ended. Turn "
            "them on again, then send a test."
        ),
        "on": False,
        "notifications": {
            "key": KEY.public,
            "text": (
                f"{SENT_BY_THE_WATCH} No device has them on: the last was dropped at Sat Dec 19, "
                "7:00 PM EST, as its push service said that they had ended there."
            ),
            "devices": 0,
        },
    }
    assert store(settings).devices() == []


def test_a_test_to_a_device_that_cannot_be_sent_to_says_so_and_takes_it_out(
    recorder: Recorder, settings: Settings, push_service: PushService
) -> None:
    devices = Devices(settings, http=push_service.client, clock=NOW.timestamp)
    client = make_client(make_engine(recorder, settings), devices=devices)
    # As in a damaged store: its key was cut short.
    store(settings).save_device(Subscription(ENDPOINT, RFC_RECEIVER[:-4], RFC_SECRET), NOW)

    answer = client.post("/api/push/test", json={"endpoint": ENDPOINT}, headers=FROM_APP)

    assert answer.json() == {
        "text": (
            "Not sent: the address or a key kept for this device could not be used. Turn "
            "notifications on again, then send a test."
        ),
        "on": False,
        "notifications": {
            "key": KEY.public,
            "text": (
                f"{SENT_BY_THE_WATCH} No device has them on: the last was dropped at Sat Dec 19, "
                "7:00 PM EST, as the address or a key kept for it could not be used."
            ),
            "devices": 0,
        },
    }
    assert push_service.requests == []
    assert store(settings).devices() == []


def test_a_device_gone_that_cannot_be_taken_out_is_off_too(
    client: TestClient, push_service: PushService, monkeypatch: pytest.MonkeyPatch
) -> None:
    client.post("/api/push/devices", json=DEVICE, headers=FROM_APP)
    push_service.status = 410

    def unwritable(*_: object, **__: object) -> bool:
        raise StoreError("the store could not be used (OperationalError).")

    monkeypatch.setattr(Store, "drop_device", unwritable)
    answer = client.post("/api/push/test", json={"endpoint": ENDPOINT}, headers=FROM_APP).json()

    # Its subscription has ended all the same, so the page offers to turn it on again.
    assert answer["on"] is False
    assert answer["notifications"]["devices"] == 1


def test_the_service_says_whether_it_has_a_device_and_names_none(
    client: TestClient, settings: Settings, push_service: PushService
) -> None:
    def check(endpoint: str) -> str:
        return client.post(
            "/api/push/devices/check", json={"endpoint": endpoint}, headers=FROM_APP
        ).text

    no_store = check(ENDPOINT)
    made = store(settings).path.exists()
    client.post("/api/push/devices", json=DEVICE, headers=FROM_APP)
    on = check(ENDPOINT)
    another = check(f"{ENDPOINT}-again")
    push_service.status = 410
    client.post("/api/push/test", json={"endpoint": ENDPOINT}, headers=FROM_APP)
    dropped = check(ENDPOINT)

    # Nothing but yes or no, and asking changes nothing.
    assert no_store == '{"on":false}'
    assert not made
    assert on == '{"on":true}'
    assert another == '{"on":false}'
    assert dropped == '{"on":false}'


def test_a_test_keeps_to_a_push_service_s_wait_and_keeps_one_it_is_given(
    recorder: Recorder, settings: Settings, push_service: PushService
) -> None:
    devices = Devices(settings, http=push_service.client, clock=NOW.timestamp)
    client = make_client(make_engine(recorder, settings), devices=devices)
    client.post("/api/push/devices", json=DEVICE, headers=FROM_APP)
    push_service.status = 429
    push_service.headers = {"Retry-After": "600"}

    asked = client.post("/api/push/test", json={"endpoint": ENDPOINT}, headers=FROM_APP)

    assert asked.json()["text"] == (
        "Not sent: its push service answered HTTP 429, which is taking no more notifications "
        "for now. Nothing more is sent to 1 device until Sat Dec 19, 7:10 PM EST, as its push "
        "service asked."
    )
    # Kept where the watches read their waits, so they keep to it.
    until = NOW + timedelta(minutes=10)
    assert read_waits(store(settings).sent_tags(WAITS)) == {device_name(ENDPOINT): until}
    # A test during the wait sends nothing, and says when it ends.
    push_service.status = 201
    held = client.post("/api/push/test", json={"endpoint": ENDPOINT}, headers=FROM_APP)
    assert held.json()["text"] == (
        "Not sent: its push service asked to wait, and the wait ends at Sat Dec 19, 7:10 PM EST."
    )
    assert len(push_service.requests) == 1


def test_a_test_keeps_to_a_wait_a_watch_kept(
    recorder: Recorder, settings: Settings, push_service: PushService
) -> None:
    devices = Devices(settings, http=push_service.client, clock=NOW.timestamp)
    client = make_client(make_engine(recorder, settings), devices=devices)
    client.post("/api/push/devices", json=DEVICE, headers=FROM_APP)
    store(settings).save_sent(wait_tag(device_name(ENDPOINT), NOW + timedelta(hours=2)), NOW)

    held = client.post("/api/push/test", json={"endpoint": ENDPOINT}, headers=FROM_APP)

    assert held.status_code == 200
    assert held.json()["text"] == (
        "Not sent: its push service asked to wait, and the wait ends at Sat Dec 19, 9:00 PM EST."
    )
    assert push_service.requests == []
    # Once it ends, the test goes.
    later = Devices(settings, http=push_service.client, clock=lambda: NOW.timestamp() + 7200)
    sent = later.test(ENDPOINT)
    assert sent.text == "Sent to 1 device."


def test_a_refusal_marks_the_watches_until_the_device_is_on_anew(
    recorder: Recorder, settings: Settings, push_service: PushService
) -> None:
    devices = Devices(settings, http=push_service.client, clock=recorder.now.timestamp)
    client = make_client(make_engine(recorder, settings), devices=devices)
    for service in (ALERTS, DIGEST):
        watch = Watching(settings.data_dir, service, recorder.clock)
        watch.looked(timedelta(minutes=30), well=True)
    client.post("/api/push/devices", json=DEVICE, headers=FROM_APP)
    push_service.status = 403

    def marked() -> list[bool]:
        """Whether each watch's line is flagged on the Settings page."""
        return [line["flagged"] for line in client.get("/api/settings").json()["services"]]

    before = marked()
    client.post("/api/push/test", json={"endpoint": ENDPOINT}, headers=FROM_APP)
    refused = marked()
    text = client.get("/api/settings").json()["services"][0]["text"]
    client.post("/api/push/devices/remove", json={"endpoint": ENDPOINT}, headers=FROM_APP)
    turned_off = marked()
    # Its browser gives it another address when it is turned on again.
    again = DEVICE | {"endpoint": f"{ENDPOINT}-again"}
    client.post("/api/push/devices", json=again, headers=FROM_APP)
    turned_on = marked()

    assert before == [False, False]
    assert refused == [True, True]
    assert "has refused them since Thu Dec 17, 7:00 AM EST." in text
    assert "made-up" not in text
    assert turned_off == [False, False]
    assert turned_on == [False, False]


def test_a_phone_dropped_is_said_until_it_is_on_anew(
    recorder: Recorder,
    settings: Settings,
    push_service: PushService,
    caplog: pytest.LogCaptureFixture,
) -> None:
    devices = Devices(settings, http=push_service.client, clock=recorder.now.timestamp)
    client = make_client(make_engine(recorder, settings), devices=devices)
    for service in (ALERTS, DIGEST):
        watch = Watching(settings.data_dir, service, recorder.clock)
        watch.looked(timedelta(minutes=30), well=True)
    phone = Subscription(ENDPOINT, RFC_RECEIVER, RFC_SECRET)
    kept = store(settings)

    def said() -> tuple[list[bool], bool]:
        """Whether each watch's line is flagged, and whether the part on the notifications says
        that the last device was dropped."""
        page = client.get("/api/settings").json()
        flagged = [line["flagged"] for line in page["services"]]
        return flagged, "the last was dropped at" in page["notifications"]["text"]

    with caplog.at_level(logging.DEBUG):
        kept.save_device(phone, NOW)
        kept.drop_device(ENDPOINT, NOW)
        dropped = said()
        page = client.get("/api/settings").text
        client.post("/api/push/devices/check", json={"endpoint": ENDPOINT}, headers=FROM_APP)
        # Its browser gives it another address when it is turned on again.
        again = DEVICE | {"endpoint": f"{ENDPOINT}-again"}
        client.post("/api/push/devices", json=again, headers=FROM_APP)
        turned_on = said()
        client.post(
            "/api/push/devices/remove", json={"endpoint": f"{ENDPOINT}-again"}, headers=FROM_APP
        )
        turned_off = said()

    named = [entry for entry in caplog.records if "made-up" in entry.getMessage()]
    assert dropped == ([True, True], True)
    assert turned_on == ([False, False], False)
    assert turned_off == ([False, False], False)
    # No device's address is in the page or a log.
    assert "made-up" not in page
    assert named == []


def test_reading_the_settings_opens_the_store_once_for_each_part(
    recorder: Recorder, settings: Settings, client: TestClient, store_waits: list[float]
) -> None:
    watch = Watching(settings.data_dir, ALERTS, recorder.clock)
    watch.looked(timedelta(minutes=30), well=True)
    store(settings).save_device(Subscription(ENDPOINT, RFC_RECEIVER, RFC_SECRET), NOW)
    store(settings).drop_device(ENDPOINT, NOW)
    store_waits.clear()

    client.get("/api/settings")

    # For the notifications, and for the lines on the watches, which wait less for it.
    assert store_waits == [PATIENCE, services.PATIENCE]


def test_the_settings_open_with_a_store_that_is_damaged(
    recorder: Recorder, settings: Settings, client: TestClient
) -> None:
    watch = Watching(settings.data_dir, ALERTS, recorder.clock)
    watch.looked(timedelta(minutes=30), well=True)
    store(settings).path.write_text("not a database", encoding="utf-8")

    answer = client.get("/api/settings")

    body = answer.json()
    assert answer.status_code == 200
    # The part on the notifications says that the devices cannot be read, and the watch's line
    # what its record does.
    assert "The devices cannot be read now" in body["notifications"]["text"]
    assert body["services"] == [
        {
            "name": "Lineup alerts",
            "text": "Last looked at Thu Dec 17, 7:00 AM EST.",
            "flagged": False,
        }
    ]


def test_the_settings_open_with_a_refusal_whose_time_is_damaged(
    recorder: Recorder, settings: Settings, client: TestClient
) -> None:
    watch = Watching(settings.data_dir, ALERTS, recorder.clock)
    watch.looked(timedelta(minutes=30), well=True)
    client.post("/api/push/devices", json=DEVICE, headers=FROM_APP)
    kept = store(settings)
    kept.save_refusals([ENDPOINT], [], NOW)
    with closing(sqlite3.connect(kept.path)) as connection, connection:
        connection.execute("UPDATE push_sent SET sent = ?", (2**60,))

    answer = client.get("/api/settings")

    body = answer.json()
    assert answer.status_code == 200
    assert "1 device has them on." in body["notifications"]["text"]
    assert [line["flagged"] for line in body["services"]] == [False]


def test_the_settings_open_with_a_drop_whose_time_is_damaged(
    recorder: Recorder, settings: Settings, client: TestClient
) -> None:
    watch = Watching(settings.data_dir, ALERTS, recorder.clock)
    watch.looked(timedelta(minutes=30), well=True)
    kept = store(settings)
    kept.save_device(Subscription(ENDPOINT, RFC_RECEIVER, RFC_SECRET), NOW)
    kept.drop_device(ENDPOINT, NOW)
    with closing(sqlite3.connect(kept.path)) as connection, connection:
        connection.execute("UPDATE push_sent SET sent = ?", (2**60,))

    answer = client.get("/api/settings")

    body = answer.json()
    assert answer.status_code == 200
    assert body["notifications"]["text"] == f"{SENT_BY_THE_WATCH} No device has them on."
    assert [line["flagged"] for line in body["services"]] == [False]


def test_a_test_needs_notifications_turned_on(
    client: TestClient, push_service: PushService
) -> None:
    answer = client.post("/api/push/test", json={"endpoint": ENDPOINT}, headers=FROM_APP)

    assert answer.status_code == 409
    assert answer.json() == {
        "detail": "This device does not have notifications turned on here. Turn them on first."
    }
    assert push_service.requests == []


@pytest.mark.parametrize(
    ("device", "detail"),
    [
        (DEVICE | {"endpoint": "https://127.0.0.1:8000/api/bets"}, ELSEWHERE),
        # No browser gives an address with one of these in it, and nothing can be sent there.
        (DEVICE | {"endpoint": "https://fcm.googleapis.com/fcm/send/made\tup"}, ELSEWHERE),
        (DEVICE | {"endpoint": "https://fcm.googleapis.com/fcm/send/made\x01up"}, ELSEWHERE),
        (DEVICE | {"endpoint": "https://fcm.googleapis.com/fcm/send/made up"}, ELSEWHERE),
        (
            DEVICE | {"keys": {"p256dh": "made-up", "auth": RFC_SECRET}},
            "The keys this browser gave for its notifications cannot be used.",
        ),
    ],
)
def test_a_subscription_the_service_will_not_send_to_is_refused(
    client: TestClient, settings: Settings, device: dict[str, object], detail: str
) -> None:
    answer = client.post("/api/push/devices", json=device, headers=FROM_APP)

    assert answer.status_code == 422
    assert answer.json() == {"detail": detail}
    assert store(settings).devices() == []


@pytest.mark.parametrize(
    ("path", "body"),
    [
        ("/api/push/devices", DEVICE),
        ("/api/push/devices/remove", {"endpoint": ENDPOINT}),
        ("/api/push/devices/check", {"endpoint": ENDPOINT}),
        ("/api/push/test", {"endpoint": ENDPOINT}),
    ],
)
def test_each_change_must_come_from_the_web_app(
    client: TestClient, settings: Settings, path: str, body: dict[str, object]
) -> None:
    answer = client.post(path, json=body)

    assert answer.status_code == 403
    assert store(settings).devices() == []


def test_without_a_key_no_device_can_turn_them_on(recorder: Recorder, tmp_path: Path) -> None:
    settings = make_settings(tmp_path, data_dir=tmp_path / "data")
    client = make_client(make_engine(recorder, settings))
    no_key = (
        "This service has no key to sign notifications with, so they cannot be turned on. "
        "`sportstools push-key` makes one; see the Fantasy Football guide's "
        "Lineup alerts section."
    )

    assert client.get("/api/settings").json()["notifications"] == {
        "key": None,
        "text": no_key,
        "devices": 0,
    }
    answer = client.post("/api/push/devices", json=DEVICE, headers=FROM_APP)
    assert (answer.status_code, answer.json()) == (409, {"detail": no_key})
    for path in ("/api/push/test", "/api/push/devices/check"):
        refused = client.post(path, json={"endpoint": ENDPOINT}, headers=FROM_APP)
        why = refused.json()
        assert (refused.status_code, why) == (409, {"detail": no_key})


@pytest.mark.parametrize(
    ("overrides", "text"),
    [
        (
            {"push_key": "not a key"},
            "SPORTSTOOLS_PUSH_KEY is not a key that `sportstools push-key` makes. Make a new "
            "one with it.",
        ),
        (
            {"push_key": KEY.setting(), "data_dir": None},
            "No data directory is set, so no device can be kept to send notifications to.",
        ),
    ],
)
def test_a_key_or_store_that_cannot_be_used_says_why(
    recorder: Recorder, tmp_path: Path, overrides: dict[str, object], text: str
) -> None:
    settings = make_settings(tmp_path, **({"data_dir": tmp_path / "data"} | overrides))
    client = make_client(make_engine(recorder, settings))

    assert client.get("/api/settings").json()["notifications"] == {
        "key": None,
        "text": text,
        "devices": 0,
    }
    off = client.post("/api/push/devices/remove", json={"endpoint": ENDPOINT}, headers=FROM_APP)
    assert off.status_code == 200


def test_a_store_that_cannot_be_used_is_a_503(client: TestClient, settings: Settings) -> None:
    # A folder where the store's file should be, so SQLite cannot open it.
    store(settings).path.mkdir(parents=True)

    for path, body in (
        ("/api/push/devices", DEVICE),
        ("/api/push/devices/remove", {"endpoint": ENDPOINT}),
        ("/api/push/devices/check", {"endpoint": ENDPOINT}),
        ("/api/push/test", {"endpoint": ENDPOINT}),
    ):
        answer = client.post(path, json=body, headers=FROM_APP)
        assert answer.status_code == 503, path
        assert "cannot be" in answer.json()["detail"]
    # The settings page still loads, and says so.
    notifications = client.get("/api/settings").json()["notifications"]
    assert notifications["key"] == KEY.public
    assert notifications["text"].startswith(f"{SENT_BY_THE_WATCH} The devices cannot be read now (")


def test_on_a_network_the_routes_need_the_login(
    recorder: Recorder, settings: Settings, push_service: PushService
) -> None:
    devices = Devices(settings, http=push_service.client)
    client = network_client(make_engine(recorder, settings))

    refused = client.post("/api/push/devices", json=DEVICE, headers=FROM_APP)
    unsaid = client.post("/api/push/devices/check", json={"endpoint": ENDPOINT}, headers=FROM_APP)

    assert refused.status_code == 401
    assert unsaid.status_code == 401
    assert store(settings).devices() == []
    log_in(client)
    assert client.post("/api/push/devices", json=DEVICE, headers=FROM_APP).status_code == 200
    asked = client.post("/api/push/devices/check", json={"endpoint": ENDPOINT}, headers=FROM_APP)
    said = asked.json()
    assert said == {"on": True}
    assert devices.notifications().devices == 1
