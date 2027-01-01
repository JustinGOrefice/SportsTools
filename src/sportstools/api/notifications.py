"""The web app's notifications: turning them on and off on a device, and sending a test.

Each device that turns them on is kept in the store, and the watches send to it: the alerts
watch the lineup alerts (`push/watch.py`), the digest watch each week's digest
(`push/digest_watch.py`), and the two between them that a backup or a watch needs a look
(`push/overdue.py`). So the service itself only adds, takes out and tests a device.
A test keeps to a push service's wait, as the watches do (`push/at_once.py`): a device whose
push service asked to be sent nothing before a time still to come is not sent it, and the
answer says when the wait ends; a wait a test is asked for is kept for the watches. Like
every path under /api, these need the login when the service asks for one, so only the
owner's own devices can be added.

A browser can hold a subscription that has ended, whose device the service has dropped, so
the page also asks whether the service has this device. The answer is yes or no: a device's
address is a capability URL, so no answer and no log names one.
"""

import time
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

import httpx

from sportstools.api import schemas
from sportstools.api.engine import CannotError, EngineError
from sportstools.config import Settings
from sportstools.promos.models import PENNSYLVANIA
from sportstools.promos.report import when
from sportstools.push.at_once import send_at_once
from sportstools.push.notify import Notification, Notifier
from sportstools.push.webpush import PushError, PushKey, Subscription, subscription
from sportstools.store import Reach, Store, StoreError, open_store

NO_KEY = (
    "This service has no key to sign notifications with, so they cannot be turned on. "
    "`sportstools push-key` makes one; see the Fantasy Football guide's Lineup alerts section."
)
NO_STORE = "No data directory is set, so no device can be kept to send notifications to."
SENT_BY_THE_WATCH = (
    "Each device that turns notifications on here gets the lineup alerts before each round of "
    "kickoffs while `sportstools alerts --watch` runs, and each league's week in one digest "
    "before the week's first game while `sportstools digest --watch` runs, as the "
    "alerts-watch and digest-watch services do on the server. Those two also send one when a "
    "backup or a watch needs a look."
)
TURNED_ON = "Notifications are on for this device. Send a test to see one."
TURNED_OFF = "Notifications are off for this device."
NOT_ON = "This device does not have notifications turned on here. Turn them on first."
# What a test says once its push service says so, in place of the watches' words, which are
# for a log and count devices: here it is this device, whose owner may have turned nothing off.
ENDED = (
    "Not sent: this device's push service said that its notifications have ended. Turn them on "
    "again, then send a test."
)
# And once the address or a key kept for the device turned out not to be one to send with.
UNUSABLE = (
    "Not sent: the address or a key kept for this device could not be used. Turn notifications "
    "on again, then send a test."
)

# The test, which says what the notifications will look like. A tap opens the settings.
TEST = Notification(
    title="SportsTools",
    body=(
        "Notifications work on this device. The lineup alerts come like this, before each "
        "round of kickoffs, and the weekly digest before each week's first game."
    ),
    url="/#/settings",
    tag="test",
)
# A test that has not arrived within the hour is no use.
TEST_LIFE = timedelta(hours=1)


class StoreDownError(EngineError):
    """The store the devices are kept in cannot be used now."""

    status = 503


def _count(reach: Reach, now: datetime) -> str:
    """How many devices have them on. With none, when the last was dropped, if it was. Whether
    one ever had them on is not known, so it is not said."""
    if reach.dropped_at is not None:
        dropped = when(reach.dropped_at, now.tzinfo, now)
        why = (
            "the address or a key kept for it could not be used"
            if reach.unusable
            else "its push service said that they had ended there"
        )
        return f"No device has them on: the last was dropped at {dropped}, as {why}."
    if reach.devices == 0:
        return "No device has them on."
    return f"{reach.devices} device{' has' if reach.devices == 1 else 's have'} them on."


def _find(store: Store, endpoint: str) -> Subscription | None:
    """The device with this address, or None when the service does not have it. Raises
    StoreError."""
    return next((kept for kept in store.devices() if kept.endpoint == endpoint), None)


def _unreadable(error: StoreError) -> StoreDownError:
    return StoreDownError(f"The devices cannot be read now: {error}")


class Devices:
    """The devices with notifications turned on, as the web app changes them.

    `http` opens the client a test goes through, and `clock` is the time now in seconds
    since 1970: tests stand in for both.
    """

    def __init__(
        self,
        settings: Settings,
        *,
        http: Callable[[], httpx.Client] | None = None,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._store: Store | None = open_store(settings)
        self._clock = clock
        self._notifier: Notifier | None = None
        # Why no device can turn them on. None when one can.
        self._cannot: str | None = None
        if not settings.push_key:
            self._cannot = NO_KEY
        elif self._store is None:
            self._cannot = NO_STORE
        else:
            try:
                key = PushKey.from_setting(settings.push_key)
            except PushError as error:
                self._cannot = str(error)
            else:
                self._notifier = Notifier(
                    key, settings.push_contact, self._store, http=http, clock=clock
                )

    def notifications(self) -> schemas.NotificationsOut:
        """Whether a device can turn them on, and what the settings page says about them.

        A store that cannot be read is said in words, so the rest of the page still loads.
        """
        if self._store is None or self._notifier is None:
            return schemas.NotificationsOut(key=None, text=self._cannot or NO_KEY, devices=0)
        key = self._notifier.key.public
        try:
            reach = self._store.reach()
        except StoreError as error:
            said = f"The devices cannot be read now ({str(error).rstrip('.')})."
            return schemas.NotificationsOut(key=key, text=f"{SENT_BY_THE_WATCH} {said}", devices=0)
        text = f"{SENT_BY_THE_WATCH} {_count(reach, self._now())}"
        return schemas.NotificationsOut(key=key, text=text, devices=reach.devices)

    def _changed(self, text: str, *, on: bool) -> schemas.NotificationsChangedOut:
        return schemas.NotificationsChangedOut(text=text, on=on, notifications=self.notifications())

    def _ready(self) -> tuple[Store, Notifier]:
        """The store and the notifier, or a refusal that says why there are none."""
        if self._store is None or self._notifier is None:
            raise CannotError(self._cannot or NO_KEY)
        return self._store, self._notifier

    def add(self, device: schemas.DeviceIn) -> schemas.NotificationsChangedOut:
        """Keep a device that turned notifications on. Raises PushError for a subscription
        the service will not send to."""
        store, _ = self._ready()
        found = subscription(device.endpoint, device.keys.p256dh, device.keys.auth)
        try:
            store.save_device(found, datetime.fromtimestamp(self._clock(), UTC))
        except StoreError as error:
            raise StoreDownError(f"This device cannot be kept now: {error}") from error
        return self._changed(TURNED_ON, on=True)

    def remove(self, endpoint: str) -> schemas.NotificationsChangedOut:
        """Stop sending to a device turned off in the app. One that was not kept is off
        already."""
        if self._store is not None:
            try:
                self._store.turn_off_device(endpoint)
            except StoreError as error:
                raise StoreDownError(f"This device cannot be taken out now: {error}") from error
        return self._changed(TURNED_OFF, on=False)

    def check(self, endpoint: str) -> schemas.DeviceOut:
        """Whether the service has a device as one with notifications on."""
        store, _ = self._ready()
        try:
            return schemas.DeviceOut(on=_find(store, endpoint) is not None)
        except StoreError as error:
            raise _unreadable(error) from error

    def test(self, endpoint: str) -> schemas.NotificationsChangedOut:
        """Send the test to one device that has notifications on, unless its push service
        asked to wait, and say what came of it."""
        store, notifier = self._ready()
        try:
            device = _find(store, endpoint)
            if device is None:
                raise CannotError(NOT_ON)
            sent = send_at_once(notifier, TEST, TEST_LIFE, to=[device], clock=self._now)
        except StoreError as error:
            raise _unreadable(error) from error
        if endpoint in sent.unusable:
            return self._changed(UNUSABLE, on=False)
        if endpoint in sent.gone:
            return self._changed(ENDED, on=False)
        return self._changed(sent.text, on=True)

    def _now(self) -> datetime:
        """The time now in Eastern time, which a test's answer and what the page says of the
        last device dropped give a time in, as the watches' lines do."""
        return datetime.fromtimestamp(self._clock(), PENNSYLVANIA)
