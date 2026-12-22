"""A notification, and sending it to each device that turned notifications on in the web app.

The devices are kept in the store, so the web service, which adds and removes them, and
the watch, which sends to them, can run apart, as they do on the server. A device whose
push service says its subscription has ended is taken out of the store.
"""

import json
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import timedelta

import httpx

from sportstools.push.webpush import (
    MOST_OCTETS,
    Outcome,
    PushError,
    PushKey,
    Subscription,
    send,
)
from sportstools.store import Store

# How long a push service is given to answer.
TIMEOUT = 10.0

NO_DEVICES = (
    "Not sent: no device has notifications turned on. Turn them on under Settings in the web "
    "app, on each device."
)
NO_STORE = "Not sent: no data directory is set, so no device can be kept to send to."


@dataclass(frozen=True)
class Notification:
    """What a device shows: a title, a few lines, and the page of the app a tap opens."""

    title: str
    body: str
    # The address in the app a tap opens, such as "/#/alerts".
    url: str
    # A device shows a new notification in place of an earlier one with the same tag.
    tag: str

    def _encoded(self, body: str) -> bytes:
        fields = {"title": self.title, "body": body, "url": self.url, "tag": self.tag}
        return json.dumps(fields, ensure_ascii=False).encode("utf-8")

    def payload(self) -> bytes:
        """The notification as the service worker reads it (web/public/sw.js): JSON.

        A body too long for one message keeps as many of its lines as fit, and says how
        many more there are.
        """
        lines = self.body.split("\n")
        for kept in range(len(lines), 0, -1):
            left = len(lines) - kept
            more = [f"And {left} more in the app."] if left else []
            encoded = self._encoded("\n".join([*lines[:kept], *more]))
            if len(encoded) <= MOST_OCTETS:
                return encoded
        encoded = self._encoded("")
        if len(encoded) > MOST_OCTETS:
            raise PushError("A notification's title is too long to send.")
        return encoded


@dataclass(frozen=True)
class Sent:
    """What came of sending a notification."""

    text: str
    # Whether trying again later may do better: no device got it, for a reason that may pass.
    again: bool = False
    # How many devices it was sent to.
    reached: int = 0


def _devices(count: int) -> str:
    return f"{count} device{'' if count == 1 else 's'}"


def _sent_text(total: int, sent: int, failures: Sequence[str], gone: int) -> str:
    """What sending to `total` devices came to, in a sentence or three."""
    reasons = "; ".join(failures)
    if not failures:
        lines = [f"Sent to {_devices(sent)}." if sent else "Not sent to any device."]
    elif not sent:
        lines = [f"Not sent: {reasons}."]
    else:
        lines = [f"Sent to {sent} of {_devices(total)}. Not sent to {len(failures)}: {reasons}."]
    if gone:
        lines.append(
            f"{_devices(gone)} had turned notifications off, so "
            f"{'it is' if gone == 1 else 'they are'} no longer sent to."
        )
    return " ".join(lines)


def open_http() -> httpx.Client:
    """The client the requests to the push services go through. Tests put a stand-in here."""
    return httpx.Client(timeout=TIMEOUT)


class Notifier:
    """Sends notifications, signed with the service's key, to the devices in the store.

    `http` opens the client the requests go through, and `clock` is the time now in
    seconds since 1970: tests pass stand-ins for both.
    """

    def __init__(
        self,
        key: PushKey,
        contact: str | None,
        store: Store | None,
        *,
        http: Callable[[], httpx.Client] | None = None,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.key = key
        self._contact = contact
        self._store = store
        self._http = http or open_http
        self._clock = clock

    def devices(self) -> list[Subscription]:
        """The devices with notifications turned on. Raises StoreError."""
        return [] if self._store is None else self._store.devices()

    def send(
        self,
        notification: Notification,
        ttl: timedelta,
        *,
        to: Sequence[Subscription] | None = None,
        urgency: str = "high",
    ) -> Sent:
        """Send to every device in the store, or to those in `to`. Raises StoreError.

        `ttl` is how long a push service may hold it for a device that is switched off.
        """
        if self._store is None:
            return Sent(NO_STORE)
        devices = self.devices() if to is None else list(to)
        if not devices:
            return Sent(NO_DEVICES)
        message = notification.payload()
        sent, gone = 0, 0
        failures: list[str] = []
        with self._http() as http:
            for device in devices:
                delivery = send(
                    http,
                    device,
                    message,
                    self.key,
                    contact=self._contact,
                    ttl=ttl,
                    urgency=urgency,
                    now=self._clock(),
                )
                if delivery.outcome is Outcome.SENT:
                    sent += 1
                elif delivery.outcome is Outcome.GONE:
                    gone += 1
                    self._store.remove_device(device.endpoint)
                else:
                    failures.append(delivery.reason)
        text = _sent_text(len(devices), sent, failures, gone)
        return Sent(text, again=sent == 0 and bool(failures), reached=sent)
