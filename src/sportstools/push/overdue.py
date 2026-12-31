"""A notification when a backup or a watch has stopped working, as the owner decided on
2026-12-31 (#369).

What is flagged is `services.py`'s to say, for the web app's Settings page and for this, so
the two never disagree. The rest is Claude's choice.

The lineup alerts' watch sends it: it looks at least every 30 minutes, and has the key and the
store. It checks every service but itself. The weekly digest's watch checks the lineup
alerts' watch, and the rest too only while that one has stopped looking or has no record. One
that runs and has a problem goes on checking the rest itself, so each service is checked by
one of the two at a time, and they never both send the same thing. Only while the disk is full
can they: neither can then keep a record, so each takes the other for stopped. When both have
stopped, or the whole server has, nothing can be sent.

The check runs after a look and beside it (`services.after_look`), so a look that failed does
not stop it, and whatever goes wrong in it is one line in the log and never stops the watch.

After a restart, a deploy or a computer's sleep every record is old for a moment. So a
service is reported only once this process has seen it flagged at two looks at least 10
minutes apart. It is reported once for each outage: the store keeps that it was, under a tag
of its own, until the service is well again, and while the store cannot be used this process
remembers it. One that reached no device is not kept as reported, and is tried again at the
next look. Those flagged together go in one notification, and nothing is sent when one is well
again, which the page shows.

It goes out between 9 AM and 9 PM Eastern alone. A service found flagged at night waits for
the morning, and is dropped if it is well by then. It keeps to the waits push services have
asked for, as a send of its own does (`at_once.py`). It holds the sentences the page shows,
and names no league, player or bet.
"""

import contextlib
from collections.abc import Callable, Collection, Mapping, Sequence
from datetime import UTC, datetime, timedelta

from sportstools.clock import EASTERN
from sportstools.promos.report import when
from sportstools.push.at_once import send_at_once
from sportstools.push.notify import NOT_SENT, Notification, Notifier
from sportstools.push.watch import Write, flush, why
from sportstools.services import ALERTS, DIGEST, SERVICES, ServiceLine
from sportstools.store import StoreError

# How far apart two looks that find a service flagged are, at least, before it is reported.
APART = timedelta(minutes=10)
# The hours of the day, Eastern, a notification goes out from and until.
MORNING = 9
NIGHT = 21
# How long a push service may hold it for a phone that is switched off.
LIFE = timedelta(days=1)
# The page a tap opens, which shows every service.
PAGE = "/#/settings"

# What the tag begins with that a service is kept by in the store once its outage was
# reported, as in `service-down-backup`. No other prefix read there matches it: the lineup
# alerts' tags begin with `lineup-`, the digest's with `digest-` and the waits' with
# `push-wait-`.
DOWN = "service-down-"


def down_tag(service: str) -> str:
    """The tag a service's outage is kept as reported by, until the service is well again."""
    return f"{DOWN}{service}"


def in_charge_of(me: str, lines: Mapping[str, ServiceLine]) -> list[str]:
    """The services that the watch `me` checks, given each one's line: for the digest's watch,
    the lineup alerts' alone, unless that has stopped looking or has no record."""
    others = [service for service in SERVICES if service != me]
    alerts = lines.get(ALERTS)
    if me == DIGEST and alerts is not None and alerts.running:
        return [ALERTS]
    return others


def by_day(moment: datetime) -> bool:
    """Whether a notification may go out now."""
    return MORNING <= moment.astimezone(EASTERN).hour < NIGHT


class ServiceCheck:
    """Checks the services beside the watch `me`, and sends which of them need a look.

    `read` gives a line on each service at a time (`services.service_lines`). `notifier` sends
    to the devices, and with None, as with no key set, what would be sent is only printed.
    `clock` and `say` are the time now and where its lines go, as the watch's own.
    """

    def __init__(
        self,
        me: str,
        read: Callable[[datetime], Sequence[ServiceLine]],
        notifier: Notifier | None,
        *,
        clock: Callable[[], datetime],
        say: Callable[[str], None],
    ) -> None:
        self._me = me
        self._read = read
        self._notifier = notifier
        self._store = None if notifier is None else notifier.store
        self._clock = clock
        self._say = say
        # When this process first saw each service flagged that it has seen flagged since.
        self._since: dict[str, datetime] = {}
        # The services reported and not seen well since, as the store last said, and what the
        # store could not keep of it yet, in order.
        self._reported: set[str] = set()
        self._unkept: list[Write] = []
        # What was said last, so that what comes of trying again is said once.
        self._said: str | None = None

    def __call__(self) -> None:
        """Check once. Whatever goes wrong is said, and nothing is raised."""
        try:
            # In UTC, where the time between two looks is as long as it was.
            self._check(self._clock().astimezone(UTC))
        except Exception as error:  # noqa: BLE001 - the watch goes on, whatever fails in here
            line = f"The other services cannot be checked now ({type(error).__name__})."
            self._tell(line, line)

    def _check(self, now: datetime) -> None:
        lines = {line.service: line for line in self._read(now)}
        charge = in_charge_of(self._me, lines)
        flagged = {
            service: lines[service]
            for service in charge
            if service in lines and lines[service].flagged
        }
        self._since = {service: self._since.get(service, now) for service in flagged}
        self._recall(charge)
        for service in self._reported - flagged.keys():
            self._keep(service, None)
        due = [
            line
            for service, line in flagged.items()
            if service not in self._reported and now - self._since[service] >= APART
        ]
        if not due:
            self._said = None
        elif by_day(now) and self._send(due, now):
            for line in due:
                self._keep(line.service, now)

    def _recall(self, charge: Collection[str]) -> None:
        """Know which of the services in `charge` were reported and not seen well since: as
        the store says, which the other watch may have changed, once it has what it could not
        keep before; or, while it cannot be used, as this process last knew."""
        if self._store is not None and flush(self._store, self._unkept) is None:
            with contextlib.suppress(StoreError):
                tags = self._store.sent_tags(DOWN)
                self._reported = {tag.removeprefix(DOWN) for tag in tags}
        self._reported.intersection_update(charge)

    def _keep(self, service: str, reported: datetime | None) -> None:
        """Keep that a service was reported, or, with None, that it is well again."""
        if reported is None:
            self._reported.discard(service)
        else:
            self._reported.add(service)
        if self._store is not None:
            self._unkept.append(Write(down_tag(service), reported))
            # What cannot be kept now is at the next look.
            flush(self._store, self._unkept)

    def _send(self, due: Sequence[ServiceLine], now: datetime) -> bool:
        """Send which services need a look, in one notification, or say why not. Whether it is
        done with: it reached a device, or there is no key to send it with."""
        count = len(due)
        built = Notification(
            title="A service needs a look" if count == 1 else f"{count} services need a look",
            # The page's words, whose backticks a phone would show as they are.
            body="\n".join(line.text.replace("`", "") for line in due),
            url=PAGE,
            # One about other services stays beside it on the phone.
            tag="-".join(["services", *(line.service for line in due)]),
        )
        done = True
        if self._notifier is None:
            said = NOT_SENT
        else:
            try:
                sent = send_at_once(self._notifier, built, LIFE, clock=self._clock)
                said, done = sent.text, sent.reached > 0
            except StoreError as error:
                said, done = f"Not sent: the devices cannot be read now ({why(error)}).", False
        shown = f"{built.body}\n{said}"
        self._tell(f"{built.title}, at {when(now, EASTERN)}:\n{shown}", shown)
        return done

    def _tell(self, line: str, what: str) -> None:
        """Say a line, unless the last one said the same, `what` it says but for the time."""
        if what != self._said:
            self._say(line)
        self._said = what
