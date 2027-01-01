"""A notification when a backup or a watch has stopped working, as the owner decided on
2026-12-31 (#369).

What is flagged is `services.py`'s to say, for the web app's Settings page and for this, so
the two never disagree. The rest is Claude's choice.

The lineup alerts' watch sends it: it looks at least every 30 minutes, and has the key and the
store. It checks every service but itself. The weekly digest's watch checks the lineup
alerts' watch, and the rest too only while that one has stopped looking or has no record. One
that runs and has a problem goes on checking the rest itself, so each service is checked by
one of the two at a time, and they never both send the same thing. When both have stopped, or
the whole server has, nothing can be sent.

While the disk is full no service can keep a record, so every one looks stopped, each at its
own time. A watch that cannot keep its own knows that the others' say nothing then. So the
digest's does not take the alerts' watch for stopped, and that one sends one notification on
every service flagged by the time the first is reported, and no more until it can keep its
record again.

A watch flagged only because no device gets what it sends (`reaches_none`), as every
device's push service refuses it or the last device was dropped, is taken here as one that is
well: a notification of it would reach no device either, at every look for as long as that
lasts. The page alone says it. One that stops, or has a problem of its own, meanwhile is
reported as any is.

The check runs after a look and beside it (`services.after_look`), so a look that failed does
not stop it, and whatever goes wrong in it is one line in the log and never stops the watch.

After a restart, a deploy or a computer's sleep every record is old for a moment: on a computer
that slept, until each watch has waited out what was left of its wait, 30 minutes at most. So
a service is reported only once this process has seen it flagged at two looks at least that
far apart, with no sleep between them. It is reported once for each outage: the store keeps
that it was, under a tag of its own, until either watch sees the service well again, and while
the store cannot be used this process remembers it. One that reached no device is not kept as
reported, and is tried again at the next look. Those flagged together go in one notification,
and nothing is sent when one is well again, which the page shows.

It goes out between 9 AM and 9 PM Eastern alone. A service found flagged at night waits for
the morning, and is dropped if it is well by then. It keeps to the waits push services have
asked for, as a send of its own does (`at_once.py`). It holds the sentences the page shows,
and names no league, player or bet.
"""

import contextlib
from collections.abc import Callable, Sequence
from datetime import UTC, datetime, timedelta

from sportstools.clock import EASTERN
from sportstools.promos.report import when
from sportstools.push.at_once import send_at_once
from sportstools.push.notify import NOT_SENT, Notification, Notifier
from sportstools.push.watch import Write, flush, why
from sportstools.services import ALERTS, DIGEST, LATE, SERVICES, ServiceLine
from sportstools.store import StoreError

# How far apart two looks that find a service flagged are, at least, before it is reported: as
# long as any watch waits between its looks, so that each still running has looked by then.
APART = timedelta(minutes=30)
# This watch waits no longer than that either, so one that looks this long after its last look
# slept long enough in between for the records to be old for that alone.
SLEPT = APART + LATE
# The hours of the day, Eastern, a notification goes out from and until.
MORNING = 9
NIGHT = 21
# How long a push service may hold it for a phone that is switched off.
LIFE = timedelta(days=1)
# The page a tap opens, which shows every service.
PAGE = "/#/settings"

# What the tag begins with that a service is kept by in the store once its outage was
# reported, as in `service-down-backup`. No other prefix read there matches it: the lineup
# alerts' tags begin with `lineup-`, the digest's with `digest-`, the waits' with
# `push-wait-` and those of the devices refused with `push-refused-`, and that the last
# device was dropped is kept as `push-last-dropped` or `push-last-unusable`.
DOWN = "service-down-"


def down_tag(service: str) -> str:
    """The tag a service's outage is kept as reported by, until the service is well again."""
    return f"{DOWN}{service}"


def to_report(line: ServiceLine) -> bool:
    """Whether a service has a problem that a notification can tell of."""
    return line.flagged and not line.reaches_none


def by_day(moment: datetime) -> bool:
    """Whether a notification may go out now."""
    return MORNING <= moment.astimezone(EASTERN).hour < NIGHT


class ServiceCheck:
    """Checks the services beside the watch `me`, and sends which of them need a look.

    `read` gives a line on each service at a time (`services.service_lines`). `notifier` sends
    to the devices, and with None, as with no key set, what would be sent is only printed.
    `kept` says whether the watch could keep its own record at this look (`Recorder.kept`).
    `clock` and `say` are the time now and where its lines go, as the watch's own.
    """

    def __init__(  # noqa: PLR0913 - what the check is given, each named
        self,
        me: str,
        read: Callable[[datetime], Sequence[ServiceLine]],
        notifier: Notifier | None,
        *,
        kept: Callable[[], bool],
        clock: Callable[[], datetime],
        say: Callable[[str], None],
    ) -> None:
        self._me = me
        self._read = read
        self._notifier = notifier
        self._store = None if notifier is None else notifier.store
        self._kept = kept
        self._clock = clock
        self._say = say
        # When this process last checked, and when it first saw each service flagged that it
        # has seen flagged since.
        self._checked: datetime | None = None
        self._since: dict[str, datetime] = {}
        self._others = [service for service in SERVICES if service != me]
        # Whether this watch checks every other service, and not the lineup alerts' alone, and
        # whether it could keep its own record, as of its last look; and whether it has sent
        # anything since it could not.
        self._checks_all = me != DIGEST
        self._recording = True
        self._told = False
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
        recording = self._kept()
        slept = self._checked is not None and now - self._checked >= SLEPT
        if slept or (recording and not self._recording):
            # The records are old for a moment, so what is flagged is counted from now.
            self._since = {}
        self._checked, self._recording = now, recording
        if recording:
            self._told = False
            alerts = lines.get(ALERTS)
            self._checks_all = self._me != DIGEST or alerts is None or not alerts.running
        self._recall()
        # Well again, whichever watch reported it, and this one too: the other may have stopped
        # before it could see that.
        for service in sorted(self._reported):
            if service not in lines or not to_report(lines[service]):
                self._keep(service, None)
        flagged = {
            service: lines[service]
            for service in (self._others if self._checks_all else [ALERTS])
            if service in lines and to_report(lines[service])
        }
        self._since = {service: self._since.get(service, now) for service in flagged}
        news = [line for service, line in flagged.items() if service not in self._reported]
        due = [line for line in news if now - self._since[line.service] >= APART]
        if due and not recording:
            # One cause has made every record old, so one notification says it.
            due = news if self._checks_all and not self._told else []
        if not due:
            self._said = None
        elif by_day(now) and self._send(due, now):
            self._told = not recording
            for line in due:
                self._keep(line.service, now)

    def _recall(self) -> None:
        """Know which services were reported and not seen well since: as the store says, which
        the other watch may have changed, once it has what this one could not keep before; or,
        while it cannot be used, as this process last knew."""
        if self._store is not None and flush(self._store, self._unkept) is None:
            with contextlib.suppress(StoreError):
                tags = self._store.sent_tags(DOWN)
                self._reported = {tag.removeprefix(DOWN) for tag in tags}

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
