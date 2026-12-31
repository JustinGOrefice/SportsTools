"""A notification sent once, now, as `sportstools digest --send`, the web app's Send a test and
the one that says a backup or a watch needs a look (`overdue.py`) are, keeping to the waits
push services asked for, as the alerts and digest watches do.

The owner chose on 2026-12-24 that the first two keep to a push service's wait too, as the
watches have since the owner's choice of 2026-12-23. So a device whose push service asked
either watch, or a send like these, to send it nothing before a time still to come is sent
nothing, and what the send says names when its wait ends. The other devices get it as before.
The waits are read where the watches keep them, as `push/watch.py` does: each device's
latest, kept for every week, and those the alerts watch kept by week before.

A push service that asks to wait now, with HTTP 429, or 503 or 406 with a Retry-After, has
its wait kept there too, so the watches, and the next send like these, keep to it. It is
counted from the push service's answer, for as long as its Retry-After asked, and rounded up
to a whole minute, as the lines name a time to the minute, so that nothing goes to the
device before the time named, from these sends or the watches. A 429 that asks for no time
is kept for 5 minutes, as long as a watch leaves before its next try. That length, counting
a wait from the answer, not rounded up to a watch's try, and rounding it up to a whole
minute are Claude's choices. As a watch's does, a wait kept here takes the place of the one
before, but for a 429 that asks for no time, which leaves a later one kept as it is.

A send held back names the time the wait ends rounded up to a whole minute, as the line
gives no seconds, so a send at the time it names is not held back: a wait a watch kept to
11:10:01 is named as 11:11. That is Claude's choice too.

The watches keep the time a push service's wait ends, to the second, as it gave it, and not
the try they send the device a copy at, as Claude chose on 2026-12-25 (#295). So these sends
are held back no longer than the push service asked: a wait of 60 seconds the digest watch
was asked for at 5:15 PM holds back a test at 5:15:30, which names 5:16, and not one at
5:17, though the watch's own copy waits for its try at 5:20. Before, a watch kept that try,
and these sends kept to it, and named it.
"""

from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import replace
from datetime import UTC, datetime, timedelta

from sportstools.promos.report import when
from sportstools.push.notify import Notification, Notifier, Sent
from sportstools.push.watch import (
    LINEUP,
    RETRY,
    WAITS,
    Write,
    device_name,
    flush,
    known_waits,
    minute_up,
    wait_prefix,
    wait_tag,
    weeks_waits,
    why,
)
from sportstools.push.webpush import Subscription
from sportstools.store import Store, StoreError


def kept_waits(store: Store) -> dict[str, datetime]:
    """The time before which each device's push service asked to be sent nothing, by the
    device's name, as the watches know it (`known_waits`): the wait the store keeps for it,
    or one the alerts watch kept by week before, whichever ends later. Raises StoreError."""
    return known_waits(weeks_waits(store.sent_tags(LINEUP)), store.sent_times(WAITS), [])


def send_at_once(
    notifier: Notifier,
    notification: Notification,
    ttl: timedelta,
    *,
    to: Sequence[Subscription] | None = None,
    clock: Callable[[], datetime],
) -> Sent:
    """Send a notification now, once, to every device in the store, or to those in `to`, but
    those whose push services asked to be sent nothing before a time still to come, and keep
    each wait a push service asks for now. `ttl` is how long a push service may hold it for a
    device that is switched off, and `clock` the time now, in the zone what it says is in.
    Raises StoreError when the devices or the waits cannot be read, before anything is sent.
    """
    store = notifier.store
    if store is None:
        return notifier.send(notification, ttl, to=to)
    now = clock()
    devices = notifier.devices() if to is None else list(to)
    waits = kept_waits(store)
    ready: list[Subscription] = []
    held: list[str] = []
    for device in devices:
        until = waits.get(device_name(device.endpoint), now)
        if until > now:
            ends = when(minute_up(until), now.tzinfo, now)
            held.append(f"its push service asked to wait, and the wait ends at {ends}")
        else:
            ready.append(device)
    sent = notifier.send(notification, ttl, to=ready, held_back=held)
    kept = _keep(store, sent, clock())
    return replace(sent, text=f"{sent.text} {kept}" if kept else sent.text)


def _keep(store: Store, sent: Sent, answered: datetime) -> str:
    """Keep each wait the push services asked for in `sent`, counted from `answered` and
    rounded up to a whole minute (`minute_up`), where the watches read them. What to say of
    it: until when each device is sent nothing, as the store keeps it once this wait is kept,
    so that a later wait a watch kept while this send was on its way, which a 429 that asks
    for no time leaves as it is, is the one said; and, when a wait cannot be kept, that the
    watches may send to the device before then."""
    writes: list[Write] = []
    asked: dict[str, tuple[datetime, bool]] = {}
    for endpoint, wait in sent.busy:
        name = device_name(endpoint)
        # Counted in UTC, as the watches' waits are (`wait_end`).
        until = minute_up(answered.astimezone(UTC) + (RETRY if wait is None else wait))
        writes.append(Write(wait_tag(name, until), answered, wait_prefix(name), wait is None))
        asked[name] = (until, wait is not None)
    if not writes:
        return ""
    error = flush(store, writes)
    kept = _read(store) if error is None else {}
    ends = Counter((kept.get(name, until), timed) for name, (until, timed) in asked.items())
    said = [
        _nothing_until(count, end, answered, asked=timed) for (end, timed), count in ends.items()
    ]
    if error is not None:
        # What could not be kept is left in `writes`.
        left = len(writes)
        which = "The wait for 1 device" if left == 1 else f"The waits for {left} devices"
        whom = "it" if left == 1 else "them"
        said.append(
            f"{which} cannot be kept ({why(error)}), so the watches may send to {whom} before then."
        )
    return " ".join(said)


def _read(store: Store) -> dict[str, datetime]:
    """The waits the store keeps (`kept_waits`), or none when they cannot be read now, which
    leaves the line to say the waits as they were asked for."""
    try:
        return kept_waits(store)
    except StoreError:
        return {}


def _nothing_until(devices: int, until: datetime, now: datetime, *, asked: bool) -> str:
    """A sentence on the devices whose push services asked to wait until `until`, which are
    sent nothing more till then, and, when they asked for the time, that they did. The time
    is named rounded up to a whole minute (`minute_up`), as a send held back names it, so
    nothing goes to the device before the time named: a wait kept here is a whole minute
    (`_keep`), and a later one a watch kept may end partway through one."""
    count = f"{devices} device{'' if devices == 1 else 's'}"
    whose = "its push service" if devices == 1 else "their push services"
    return (
        f"Nothing more is sent to {count} until {when(minute_up(until), now.tzinfo, now)}"
        f"{f', as {whose} asked' if asked else ''}."
    )
