"""`sportstools digest --watch`: each week's digest, sent to the owner's devices once, a while
before the week's first kickoff.

The watch keeps running. It reads the week it is and its games, as the alerts watch does,
sleeps until a set time before the week's first kickoff, builds the digest as `sportstools
digest` does, projections and all, and sends it to each device that turned notifications on
in the web app. Sent before the first game, it leaves every call of the week to act on, a
Thursday or a Christmas Day game included. News after that reaches the phone through the
lineup alerts before each round of kickoffs.

When the leagues or the devices cannot be read, it tries again 5 minutes later, and every 5
minutes after while the week's first game has yet to kick off. Once it went to the devices,
each device is dealt with as the lineup alerts deal with one, as the owner chose on
2026-12-22. A device whose push service could not take it is owed it, and is sent it again,
alone, or with the others owed it, at those tries until it has it: the same notification the
devices were first sent, held until the week's last kickoff. One whose push service refused
it for good (HTTP 400, 401, 403 or 413) is not sent it again, and one whose push service
asked the watch to wait (HTTP 429, or 503 or 406 with a Retry-After) is sent it no sooner than
asked, rounded up to a try, or, when that is not before the first kickoff, not at all, and
the line says so. A device that turned notifications off (HTTP 404 or 410) is taken out of
the store, and the devices that had it get nothing more.

It is tried until the first kickoff, as a round of lineup alerts is until its own, not three
times, as before. The digest goes once a week, to be read before the first game, and three
tries over ten minutes lost the week's to a push service, or Sleeper, down for a quarter of
an hour. The time left is the lead, 3 hours by default, and a try costs a request to each
device owed it, or, while it cannot be built, a read of the leagues, and while the devices
cannot be read, a build of the digest: a copy is not built again, unless the watch was
started again since.

The store keeps which weeks' digests reached a device, and each device the week's is owed
to, by a digest of its endpoint, with when it may be sent it next, until it has it. So the
watch started again, as every deploy does, never sends one twice, and sends a device it owes
the digest to it alone, built anew, no sooner than its push service asked. What a device is
owed is kept before the digest, so a store that fails between them leaves the watch started
again to send it twice, not to lose it. A digest that reached no device and is owed to none,
as one every push service refused, is not kept, so a watch started again before the first
kickoff sends it again; but one that a device's push service asked to wait past the first
kickoff is, under a tag of its own, so that device is not sent it sooner, and the line says
nothing more is sent for the week, not that it was sent. A watch started after a week's first
kickoff leaves that week's digest out. With no key, the command line gives the watch no
store, so it only prints the digest and leaves what was kept as it is.
"""

import math
from collections.abc import Callable, Collection, Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta

from sportstools.promos.report import when
from sportstools.push.digest import kickoffs, tag
from sportstools.push.notify import Notification, Sent
from sportstools.push.watch import (
    FAILURES,
    RECHECK,
    RETRY,
    Clock,
    ReadWeek,
    Say,
    SendTo,
    Sleep,
    WeekGames,
    Write,
    again_for,
    device_and_time,
    device_name,
    fate,
    flush,
    minutes,
    nothing_on,
    ready_after,
    refusal,
    why,
)
from sportstools.store import Store, StoreError
from sportstools.weekly import PastWeek

# How long before the week's first kickoff the digest is sent: time to read it and act on
# it before the first game.
DEFAULT_LEAD = timedelta(hours=3)

# The week's digest, built at the time given. None when there is nothing to send.
Build = Callable[[WeekGames, datetime], Notification | None]

# What the tags of the devices a digest is owed to say they are, after the digest's own, and
# what the tag of one that reached no device, while a device's push service asked to wait past
# the first kickoff, says it is.
OWED = "owed"
WAITED = "waited"


def span(lead: timedelta) -> str:
    """A lead in hours when it is a whole number of them, and in minutes otherwise."""
    count = int(lead.total_seconds() // 60)
    if count % 60:
        return minutes(lead)
    hours = count // 60
    return f"{hours} hour{'' if hours == 1 else 's'}"


def owed_prefix(name: str, device: str) -> str:
    """What the tag of a device that the digest named `name` is owed to begins with, so that
    it is kept in place of the one before."""
    return f"{name}-{OWED}-{device}-"


def owed_tag(name: str, device: str, ready: datetime) -> str:
    """The tag a device the digest is owed to is kept by until it has it: the digest's tag,
    then the device's name and when it may be sent it next, in seconds since 1970, rounded
    up, as in `digest-2026-15-owed-3f2a9c41d07e5b68-1797546000`."""
    return f"{owed_prefix(name, device)}{math.ceil(ready.timestamp())}"


def waited_tag(name: str) -> str:
    """The tag the digest named `name` is kept by when it reached no device but a device's
    push service asked to wait past the first kickoff, as in `digest-2026-15-waited`: so a
    watch started again sends it to no device again, and does not say it was sent."""
    return f"{name}-{WAITED}"


@dataclass(frozen=True)
class Kept:
    """What the store keeps of a week's digest: when it reached a device, if it did, and
    whether it is kept as one that reached none while a device's push service asked to wait
    past the first kickoff."""

    sent: datetime | None = None
    waited: bool = False


def _reached(write: Write) -> bool:
    """Whether a write keeps that a digest reached a device: its own tag, not one of what a
    device is owed nor `waited_tag`'s."""
    tag = write.tag
    return write.sent is not None and f"-{OWED}-" not in tag and not tag.endswith(f"-{WAITED}")


def _joined(*parts: str) -> str:
    """Sentences on one line, leaving out those that are empty."""
    return " ".join(part for part in parts if part)


def _copy_for(devices: int) -> str:
    """What the waiting line calls a copy of the digest for `devices` devices owed it."""
    if devices == 1:
        return "copy of the digest, for 1 device whose push service could not take it,"
    return f"copy of the digest, for {devices} devices whose push services could not take it,"


def _off(devices: int) -> str:
    """What the line says of the devices owed the digest that turned notifications off."""
    return f"{'it has' if devices == 1 else 'they have'} turned notifications off since"


class DigestWatch:
    """Sends each week's digest once, before the week's first kickoff.

    `store` keeps which digests were sent, and None keeps them in memory alone. `clock`,
    `sleep` and `say` are the time now, a pause of some seconds, and where its lines go:
    the command line passes the real ones, and tests their stand-ins.
    """

    def __init__(  # noqa: PLR0913 - every argument after `store` is a named stand-in for tests
        self,
        read_week: ReadWeek,
        build: Build,
        send: SendTo,
        store: Store | None,
        *,
        lead: timedelta = DEFAULT_LEAD,
        clock: Clock,
        sleep: Sleep,
        say: Say,
    ) -> None:
        self._read_week = read_week
        self._build = build
        self._send = send
        self._store = store
        self._lead = lead
        self._clock = clock
        self._sleep = sleep
        self._say = say
        # The week watched, the digests done with in this run, sent or not, and when this
        # week's is tried next, after a try that could not send it to the devices.
        self._week: tuple[int, int] | None = None
        self._done: set[str] = set()
        self._retry_at: datetime | None = None
        self._announced: str | None = None
        # The devices, by name, that this week's digest is owed to, each with when it may be
        # sent it next; whether the store's are still to be read; the digest as it went to
        # the devices, which a copy is; and what could not be kept yet, in order.
        self._owed: dict[str, datetime] = {}
        self._unread = False
        self._built: Notification | None = None
        self._unkept: list[Write] = []

    def run(self) -> None:
        """Watch until stopped, which Ctrl+C does."""
        self._say(
            f"Watching for the weekly digest. Each week's is sent {span(self._lead)} before "
            "its first kickoff to each device with notifications turned on. Stop with Ctrl+C."
        )
        while True:
            self._sleep(self.step().total_seconds())

    def step(self) -> timedelta:  # noqa: PLR0911 - one return for each thing the week can be
        """Send the digest if it is due now, or a copy to the devices it is owed to, and say
        how long to wait before looking again."""
        now = self._clock()
        try:
            games = self._read_week()
        except FAILURES as error:
            self._tell(
                f"The week's games cannot be read now ({why(error)}), so they are read again "
                f"in {minutes(RETRY)}."
            )
            return RETRY
        if games is None or isinstance(games, PastWeek):
            self._tell(nothing_on(games))
            return RECHECK
        self._start(games)
        times = kickoffs(games.schedule, games.season, games.week)
        if not times:
            return self._wait(f"No game of week {games.week} has a kickoff time yet.")
        name = tag(games.season, games.week)
        zone = now.tzinfo
        try:
            kept = self._read(name)
        except StoreError as error:
            self._tell(
                f"What was sent cannot be read now ({why(error)}), so it is read again in "
                f"{minutes(RETRY)}."
            )
            return RETRY
        first = times[0]
        over = None if self._owed and first > now else self._over(games, kept, first, now)
        if over is not None:
            return self._wait(over)
        start = first - self._lead
        moment = min(self._owed.values()) if self._owed else max(start, self._retry_at or start)
        if moment <= now:
            if self._owed:
                self._send_again(games, first, times[-1], now, kept=kept)
            else:
                self._send_digest(games, first, times[-1], now)
            self._announced = None
            return timedelta(0)
        # While it is owed to devices, what comes next is a copy for them alone.
        due = sum(1 for ready in self._owed.values() if ready <= moment)
        self._tell(
            f"Next {_copy_for(due) if due else 'digest'} at {when(moment, zone)}, before the "
            f"week's first kickoff at {when(first, zone)}."
        )
        return min(moment - now, RECHECK)

    def _over(self, games: WeekGames, kept: Kept, first: datetime, now: datetime) -> str | None:
        """Why nothing more is sent of the week's digest, with no device owed it before the
        first kickoff, or None while it is still to be sent. It was sent only if it reached a
        device: one kept as reached by none, as when one device's push service refused it
        and another's asked to wait past the first kickoff, was not."""
        if kept.sent is not None:
            return f"The week {games.week} digest was sent at {when(kept.sent, now.tzinfo)}."
        if kept.waited or tag(games.season, games.week) in self._done:
            return f"Nothing more is sent for week {games.week}."
        if first <= now:
            return f"The first game of week {games.week} has kicked off, so its digest is left out."
        return None

    def _start(self, games: WeekGames) -> None:
        """Start the tries afresh once Sleeper says a new week has begun."""
        week = (games.season, games.week)
        if week != self._week:
            self._week = week
            self._retry_at = None
            self._owed = {}
            self._unread = self._store is not None
            self._built = None
            self._unkept.clear()

    def _wait(self, line: str) -> timedelta:
        self._tell(f"{line} The week is read again every {minutes(RECHECK)}.")
        return RECHECK

    def _tell(self, line: str) -> None:
        """Say a waiting line once, not on every look at the week."""
        if line != self._announced:
            self._say(line)
            self._announced = line

    def _read(self, name: str) -> Kept:
        """What the store keeps of the digest, after adding the devices it is owed to, once a
        week. Raises StoreError."""
        if self._store is None:
            return Kept()
        if self._unread:
            prefix = f"{name}-{OWED}-"
            for kept in self._store.sent_tags(prefix):
                found = device_and_time(kept.removeprefix(prefix))
                if found is not None:
                    self._owed[found[0]] = found[1]
            self._unread = False
        sent = self._store.sent_at(name)
        if sent is not None:
            return Kept(sent)
        return Kept(waited=self._store.sent_at(waited_tag(name)) is not None)

    def _heading(self, games: WeekGames, first: datetime, now: datetime) -> str:
        zone = now.tzinfo
        return (
            f"The week {games.week} digest at {when(now, zone)}, before the first kickoff at "
            f"{when(first, zone)}"
        )

    def _send_digest(
        self, games: WeekGames, first: datetime, last: datetime, now: datetime
    ) -> None:
        """Build the digest and send it to every device, or say why not."""
        name = tag(games.season, games.week)
        heading = self._heading(games, first, now)
        try:
            built = self._build(games, now)
        except FAILURES as error:
            later = self._later(name, first, now)
            self._say(f"{heading}: the leagues cannot be read now ({why(error)}). {later}")
            return
        if built is None:
            self._done.add(name)
            self._say(
                f"{heading}: you have no team whose lineup decides anything this week, so "
                "there is nothing to send."
            )
            return
        try:
            # It is of use until the week's last kickoff, to a phone that was off till then.
            sent = self._send(built, last)
        except FAILURES as error:
            sent = Sent(f"Not sent: the devices cannot be read ({why(error)}).", again=True)
        said = f"{heading}:\n{built.title}\n{built.body}\n{sent.text}"
        failed = self._named(sent.failed)
        if sent.again and not failed:
            # It went to no device, as when the devices cannot be read, or, with no store,
            # none can be named to send it to alone: it is tried again as a whole.
            self._say(f"{said} {self._later(name, first, now)}")
            return
        self._built = built
        self._say(_joined(said, self._settle(name, first, now, sent, failed, kept=Kept())))

    def _send_again(
        self, games: WeekGames, first: datetime, last: datetime, now: datetime, *, kept: Kept
    ) -> None:
        """Send the digest again to the devices it is owed to that may be sent it now, to
        them alone, or say why not. `kept` is what the store keeps of it."""
        name = tag(games.season, games.week)
        due = [device for device, ready in self._owed.items() if ready <= now]
        heading = self._heading(games, first, now)
        try:
            devices = [] if self._store is None else self._store.devices()
        except StoreError as error:
            settled = self._settle(name, first, now, Sent(""), due, kept=kept)
            lead = f"{heading}, {again_for(len(due), first=True)}"
            self._say(_joined(f"{lead} the devices cannot be read now ({why(error)}).", settled))
            return
        to = [device for device in devices if device_name(device.endpoint) in due]
        here = [device_name(device.endpoint) for device in to]
        # A device taken out of the store since, as by turning notifications off in the app,
        # is owed it no more.
        off = [device for device in due if device not in here]
        for device in off:
            self._pay(name, device)
        if not to:
            self._end(name)
            lead = f"{heading}, {again_for(len(off), first=True)}"
            self._say(_joined(f"{lead} {_off(len(off))}, so nothing is sent.", self._keep([])))
            return
        lead = f"{heading}, {again_for(len(to), first=True)}"
        built = self._built or self._rebuild(games, first, now, lead, here, kept=kept)
        if built is None:
            return
        try:
            sent = self._send(built, last, to=to)
        except FAILURES as error:
            sent = Sent(f"Not sent: the devices cannot be read ({why(error)}).", again=True)
        failed = self._named(sent.failed)
        if sent.again and not failed:
            failed = here
        # Every other device it went to is owed it no more: one it reached, one whose push
        # service refused it or that turned notifications off, and one the send names none
        # of, which a later try would not send either. The command line gives a watch with no
        # key, whose sends name no device, no store, so what a device is owed stays kept for
        # a watch started with the key.
        for device in here:
            if device not in failed:
                self._pay(name, device)
        settled = self._settle(name, first, now, sent, failed, kept=kept)
        self._say(_joined(f"{lead}\n{built.title}\n{built.body}\n{sent.text}", settled))

    def _rebuild(  # noqa: PLR0913 - what the line and the devices owed it need, each named
        self,
        games: WeekGames,
        first: datetime,
        now: datetime,
        lead: str,
        here: Sequence[str],
        *,
        kept: Kept,
    ) -> Notification | None:
        """The digest built anew for the devices in `here`, which it is owed to, as by a watch
        started again since it went, or None, having said why it is not sent them now."""
        name = tag(games.season, games.week)
        try:
            built = self._build(games, now)
        except FAILURES as error:
            settled = self._settle(name, first, now, Sent(""), here, kept=kept)
            self._say(_joined(f"{lead} the leagues cannot be read now ({why(error)}).", settled))
            return None
        if built is None:
            for device in here:
                self._pay(name, device)
            self._end(name)
            said = (
                f"{lead} you have no team whose lineup decides anything this week now, so there "
                "is nothing to send."
            )
            self._say(_joined(said, self._keep([])))
            return None
        self._built = built
        return built

    def _named(self, endpoints: Iterable[str]) -> list[str]:
        """The devices with these endpoints, by name. None with no store, which keeps no
        device to send the digest to alone."""
        return [] if self._store is None else [device_name(endpoint) for endpoint in endpoints]

    def _settle(  # noqa: PLR0913 - a send, and what is owed of it, each named
        self,
        name: str,
        first: datetime,
        now: datetime,
        sent: Sent,
        failed: Collection[str],
        *,
        kept: Kept,
    ) -> str:
        """After the digest went to devices, or could not go to those in `failed`: owe it to
        each device in `failed` until the first try no sooner than its push service asked,
        if that is before the first kickoff, and pay each that is not. A copy's other devices
        are paid by `_send_again`, and the first send owes no device anything before it. Keep
        that, and that it was sent once it reached a device, unless the store keeps that
        already (`kept`). One that reached none while a device's push service asked to wait
        past the first kickoff is kept too, under a tag of its own (`waited_tag`), so the
        line after says it was not sent: kept as owed to none, the digest would go again to
        that device, sooner than asked, from a watch started again. What to say of it after
        the send's own words."""
        late = self._clock() - now
        waits = {device_name(endpoint): wait for endpoint, wait in sent.busy}
        ways: dict[tuple[bool, str], int] = {}
        waited = False
        for device in failed:
            ready = ready_after(now, late, waits[device]) if device in waits else now + RETRY
            way = self._way(ready, first, now)
            ways[way] = ways.get(way, 0) + 1
            if ready < first:
                self._owed[device] = ready
                self._hold(Write(owed_tag(name, device, ready), now, owed_prefix(name, device)))
            else:
                self._pay(name, device)
                waited = waited or device in waits
        # Kept after what devices are owed, so a store that fails between them leaves the
        # digest to go twice, not to be lost to a device.
        held = {write.tag for write in self._unkept}
        writes = []
        if sent.reached:
            if kept.sent is None and name not in held:
                writes = [Write(name, now)]
        elif waited and not (kept.sent or kept.waited or {name, waited_tag(name)} & held):
            writes = [Write(waited_tag(name), now)]
        self._end(name)
        fates = " ".join(fate(way, count) for way, count in ways.items())
        return _joined(fates, refusal(len(sent.refused)), self._keep(writes))

    def _way(self, ready: datetime, first: datetime, now: datetime) -> tuple[bool, str]:
        """What comes of the digest for a device that did not get it now, and may be sent it
        at `ready`: whether it is tried again, and when or why not, as the end of a sentence
        with `{its}` for whose push service, as `fate` takes it."""
        asked = ready > now + RETRY
        if ready < first:
            if asked:
                return True, f" at {when(ready, now.tzinfo)}, as {{its}} asked"
            return True, f" in {minutes(RETRY)}"
        if asked:
            return False, ", since {its} asked to wait past the first kickoff"
        return False, " before the first kickoff"

    def _pay(self, name: str, device: str) -> None:
        """A device is owed the digest no more: it has it, or it is of no more use."""
        ready = self._owed.pop(device, None)
        if ready is not None:
            self._hold(Write(owed_tag(name, device, ready), None))

    def _end(self, name: str) -> None:
        """Once no device is owed the digest, nothing more is sent of it this week."""
        if not self._owed:
            self._done.add(name)

    def _hold(self, write: Write) -> None:
        """Hold a write until the next keeping. A watch with no store holds none, since it
        names no device to owe the digest to."""
        self._unkept.append(write)

    def _keep(self, writes: list[Write]) -> str:
        """Keep what is held, then `writes`. What to add to the line when it could not be."""
        if self._store is None:
            return ""
        self._unkept += writes
        error = flush(self._store, self._unkept)
        if error is None:
            return ""
        if any(_reached(write) for write in self._unkept):
            return (
                f"It cannot be kept as sent ({why(error)}), so the watch started again may send "
                "it again."
            )
        # None of what is held is the digest's own row, so what cannot be kept is what a device
        # is owed: that it is owed it, that it has it, a later wait, or, for one that reached
        # no device, that a push service asked to wait past the first kickoff.
        return (
            f"What the devices are owed cannot be kept ({why(error)}), so the watch started "
            "again may send a device the digest again, or sooner than its push service asked."
        )

    def _later(self, name: str, first: datetime, now: datetime) -> str:
        """Say whether the digest, which went to no device, is tried again, as it is while
        another try fits before the first kickoff, or given up on."""
        again = now + RETRY
        if again < first:
            self._retry_at = again
            return f"Tried again in {minutes(RETRY)}."
        self._done.add(name)
        return "Not tried again this week."
