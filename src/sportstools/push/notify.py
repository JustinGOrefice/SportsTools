"""A notification, and sending it to each device that turned notifications on in the web app.

The devices are kept in the store, so the web service, which adds and removes them, and
the watch, which sends to them, can run apart, as they do on the server. A device whose
push service says its subscription has ended is taken out of the store, or, while the store
cannot be written, at a later send that can. What came of a send names the devices it
reached, those whose push service could not take it, so the alerts and digest watches can
send those it again, alone, those whose push service refused it for good, which they do not,
and those that had turned notifications off, which they send nothing more. Of those whose
push service could not take it, it names apart those whose push service asked the watch to
wait, with how long, when it said. A send can count too the devices it was held back from,
as `push/at_once.py` holds back one whose push service asked to wait, with why, so what it
says counts every device.

The store keeps too since when each device's push service has refused what it is sent, so
the Settings page can say when no device gets anything (`services.py`). Every notification
goes out from `Notifier.send`, so it is kept there, whoever sends: from the first refusal
until one goes through or the device is taken out. A push service that is busy or cannot be
reached says nothing of the next one, so it changes nothing. What cannot be kept is a line in
the log and no failure of the send.

When the device taken out here was the last with notifications on, the store keeps when
(`Store.drop_device`), for the page to say the same: the owner did not turn it off in the
app, and may not know. A push service does not say why a subscription ended, so one that ended
since the owner blocked the notifications in the browser or the phone counts too.

A device whose address or a key, as the store holds it, cannot be used is taken out the same
way, as Claude chose, and not kept and passed over. No later send could reach it, and nothing
in the app could take it out, so each send would say so for good and the page would count it
as on. Taken out, it shows as off on the device itself, where turning notifications on again
puts it right. What a send says, and the page, give that as the reason.
"""

import json
import logging
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

import httpx

from sportstools.push.webpush import (
    MOST_OCTETS,
    Outcome,
    PushError,
    PushKey,
    Subscription,
    send,
)
from sportstools.store import Store, StoreError

logger = logging.getLogger(__name__)

# How long a push service is given to answer.
TIMEOUT = 10.0

NO_DEVICES = (
    "Not sent: no device has notifications turned on. Turn them on under Settings in the web "
    "app, on each device."
)
NO_STORE = "Not sent: no data directory is set, so no device can be kept to send to."
NOT_SENT = "Not sent: no key for notifications is set."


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
    # Whether trying again later may do better: no device got it, and at least one could not
    # for a reason that may pass.
    again: bool = False
    # How many devices it was sent to.
    reached: int = 0
    # The endpoints of the devices it was sent to, so the alerts watch can keep which devices
    # had a notification. An endpoint is a capability URL, so they are left out of the repr,
    # and the watch keeps each only as a digest.
    endpoints: tuple[str, ...] = field(default=(), repr=False)
    # The endpoints of the devices whose push services could not take it, as when one
    # answered HTTP 500 or 429, so the watches can send it to them again. A device that
    # had turned notifications off is not one of them, nor one whose push service refused it
    # for good. Left out of the repr, as above.
    failed: tuple[str, ...] = field(default=(), repr=False)
    # Of those, the devices whose push services asked to be left for now (HTTP 429, or 503 or
    # 406 with a Retry-After), each with how long, when its Retry-After said, so the watches
    # send them nothing before then. Left out of the repr, as above.
    busy: tuple[tuple[str, timedelta | None], ...] = field(default=(), repr=False)
    # The endpoints of the devices whose push services refused it for good (HTTP 400, 401,
    # 403 or 413), as sending it again would get the same answer, so the watches do not.
    # Left out of the repr, as above.
    refused: tuple[str, ...] = field(default=(), repr=False)
    # The endpoints of the devices that had turned notifications off, or that cannot be sent
    # to, whether or not they could be taken out of the store, so the watches send them
    # nothing more at the same try. Left out of the repr, as above.
    gone: tuple[str, ...] = field(default=(), repr=False)
    # Of those, the devices whose address or a key cannot be used, so what is said of one
    # does not give its push service's word as the reason. Left out of the repr, as above.
    unusable: tuple[str, ...] = field(default=(), repr=False)


def _devices(count: int) -> str:
    return f"{count} device{'' if count == 1 else 's'}"


@dataclass
class _Gone:
    """The devices whose subscription had ended, or, apart from them, those whose address or a
    key was `unusable`: how many were taken out of the store, and how many could not be, with
    why."""

    unusable: bool = False
    removed: int = 0
    left: int = 0
    why: str = ""

    def text(self) -> list[str]:
        what = (
            "had an address or a key that could not be used"
            if self.unusable
            else "had turned notifications off"
        )
        lines: list[str] = []
        if self.removed:
            lines.append(
                f"{_devices(self.removed)} {what}, so "
                f"{'it is' if self.removed == 1 else 'they are'} no longer sent to."
            )
        if self.left:
            lines.append(
                f"{_devices(self.left)} {what}, but "
                f"{'it' if self.left == 1 else 'they'} cannot be taken out now ({self.why}), "
                f"so the next notification tries to take {'it' if self.left == 1 else 'them'} "
                "out again."
            )
        return lines


def _sent_text(total: int, sent: int, failures: Sequence[str], gone: Sequence[_Gone]) -> str:
    """What sending to `total` devices came to, in a few sentences."""
    reasons = "; ".join(failures)
    if not failures:
        lines = [f"Sent to {_devices(sent)}." if sent else "Not sent to any device."]
    elif not sent:
        lines = [f"Not sent: {reasons}."]
    else:
        lines = [f"Sent to {sent} of {_devices(total)}. Not sent to {len(failures)}: {reasons}."]
    return " ".join([*lines, *(line for devices in gone for line in devices.text())])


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

    @property
    def store(self) -> Store | None:
        """The store the devices are kept in, with what the watches keep, the waits among
        them. None with no data directory."""
        return self._store

    def devices(self) -> list[Subscription]:
        """The devices with notifications turned on. Raises StoreError."""
        return [] if self._store is None else self._store.devices()

    def send(
        self,
        notification: Notification,
        ttl: timedelta,
        *,
        to: Sequence[Subscription] | None = None,
        held_back: Sequence[str] = (),
    ) -> Sent:
        """Send to every device in the store, or to those in `to`. Raises StoreError when
        the devices cannot be read, before anything is sent.

        `ttl` is how long a push service may hold it for a device that is switched off.
        `held_back` says why each device left out of `to` was not sent it, as the end of a
        sentence, as a failure's reason is, so what the send says counts it with the rest.
        """
        if self._store is None:
            return Sent(NO_STORE)
        devices = self.devices() if to is None else list(to)
        if not devices and not held_back:
            return Sent(NO_DEVICES)
        message = notification.payload()
        reached: list[str] = []
        gone, unusable = _Gone(), _Gone(unusable=True)
        failures: list[str] = []
        failed: list[str] = []
        busy: list[tuple[str, timedelta | None]] = []
        refused: list[str] = []
        ended: list[str] = []
        malformed: list[str] = []
        with self._http() as http:
            for device in devices:
                delivery = send(
                    http,
                    device,
                    message,
                    self.key,
                    contact=self._contact,
                    ttl=ttl,
                    now=self._clock(),
                )
                if delivery.outcome is Outcome.SENT:
                    reached.append(device.endpoint)
                elif delivery.outcome is Outcome.GONE:
                    ended.append(device.endpoint)
                    self._drop(self._store, device.endpoint, gone)
                elif delivery.outcome is Outcome.UNUSABLE:
                    malformed.append(device.endpoint)
                    self._drop(self._store, device.endpoint, unusable)
                elif delivery.outcome is Outcome.REFUSED:
                    failures.append(delivery.reason)
                    refused.append(device.endpoint)
                else:
                    failures.append(delivery.reason)
                    failed.append(device.endpoint)
                    if delivery.outcome is Outcome.BUSY:
                        busy.append((device.endpoint, delivery.wait))
        self._keep_refusals(self._store, refused, reached)
        sent = len(reached)
        total = len(devices) + len(held_back)
        text = _sent_text(total, sent, [*failures, *held_back], [gone, unusable])
        return Sent(
            text,
            # A refusal for good is not one that may pass.
            again=sent == 0 and bool(failed),
            reached=sent,
            endpoints=tuple(reached),
            failed=tuple(failed),
            busy=tuple(busy),
            refused=tuple(refused),
            gone=(*ended, *malformed),
            unusable=tuple(malformed),
        )

    def _drop(self, store: Store, endpoint: str, gone: _Gone) -> None:
        """Take a device out of the store, and count it in `gone`, which says why."""
        try:
            store.drop_device(endpoint, self._now(), unusable=gone.unusable)
        except StoreError as error:
            # Not raised: the devices before it may have got the notification, and a caller
            # told it went nowhere would send it again.
            gone.left += 1
            gone.why = str(error).rstrip(".")
        else:
            gone.removed += 1

    def _keep_refusals(self, store: Store, refused: Sequence[str], reached: Sequence[str]) -> None:
        """Keep which of the devices' push services refused a notification, and which took it
        (`Store.save_refusals`). A store that cannot keep it now is a warning, which names no
        device, and the next send keeps what it finds."""
        if not refused and not reached:
            return
        try:
            store.save_refusals(refused, reached, self._now())
        except StoreError as error:
            logger.warning("Which push services refuse notifications cannot be kept: %s", error)

    def _now(self) -> datetime:
        return datetime.fromtimestamp(self._clock(), UTC)
