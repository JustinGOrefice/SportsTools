"""`sportstools alerts --watch`: the lineup alerts, sent to the owner's devices before each
round of kickoffs.

The watch keeps running. It reads the week it is and its games, sleeps until a little
before the next round of kickoffs, checks every lineup as `sportstools alerts` does, and
sends what needs fixing to each device that turned them on in the web app: as one
notification, or as two when the alerts with no game are held longer than the rest. Which
alerts go before which round, and how long each is held, is `push/lineup.py`'s to say. A
round with nothing to fix sends nothing.

Each check reads the leagues from Sleeper afresh, so a lineup changed a minute before is
seen as it is now. The injury statuses come from Sleeper's player list, which is fetched at
most once a day, as Sleeper asks, so a status can be up to a day old, as on the Alerts page.
With `refresh --watch` running (`sleeper/refresh.py`), it is fetched at 11:40 AM Eastern
each day, 20 minutes before the check for the 1 PM games.
When Sleeper, nflverse or the devices cannot be read, the check is tried again 5 minutes
later, up to TRIES tries in all, while the round has yet to kick off. Of a round's two
notifications, the second waits for that try when the first could not be sent, unless no
try of the round is left, when it is sent anyway. Alerts with no game that no try could send
are due again before the next round. While a device is owed a notification, as below, the
tries go on after those for what it is owed alone, and the line says so.

A device whose push service cannot take a notification is owed it, whether or not the push
services of the others took it, as the owner chose on 2026-12-22. At the next try, 5
minutes later, the watch reads the lineups again and sends that device the notification
again, alone, or with the devices owed the same, built from those of its alerts still
found, with the same tag and held until the same time. It does so at every try after until
the device has it: for a notification of alerts with a game, until the round's first
kickoff, and for one with no game, which is of use all week, at the round's tries and then
at each later check and its tries, until the week's last kickoff. One with no alert left,
or whose device turned notifications off, is owed no more, and the devices that had it get
nothing more. A device found at a try to have turned notifications off is sent nothing more
at that try. A notification that reaches a device, or that its push service could not take,
settles what the device was owed of which it holds every alert still found, and one with the
same tag that holds fewer, which would take the place of the one owed on a phone, is
followed by a copy with the rest. The line for each try says what went to how many devices,
why some did not get it, and when they are tried again, or that they are not.

The store keeps the alerts that reached a device or are owed to one, the rounds done with
once something of theirs did, and what each device is owed until it has it, so the watch
started again, as every deploy does, sends no device an alert with no game it was kept as
sent, and no round's notification twice, and forgets no device that is owed one, unless
what was sent could not be kept. What could not be kept is kept at the next check that can.
What a device is owed is kept before the round and the devices, so a store that fails
between them leaves the watch started again to send a notification twice, not to lose it.
A watch started between a round's tries checks it at once, with its tries afresh. While the
store cannot be read, a round due is checked and printed but not sent, since what was sent
before cannot be known, and tried again as when the devices cannot be read.

A device that turns notifications on after the week's alerts with no game went out gets
those still found at the next check, or at the next try of a round while a device is owed
something, to it alone, as the owner chose on 2026-12-22. So the store keeps, for the week,
each device that was sent the week's alerts with no game, by a digest of its endpoint: every
device that a check's notification of new ones went to, and each that a catch-up went to.
Any other device has not had them, whenever it was added, and one that turns notifications
off and on again has a new endpoint, so it is another device. One whose push service could
not take them is owed them, as above, so a device gets each of the week's alerts with no
game once. One added after the week's last check gets nothing more that week. An alert with
no game that reached no device, as when none had notifications on, is kept once a device
gets it this way.
"""

import hashlib
import json
import re
from collections.abc import Callable, Collection, Iterable, Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from typing import Protocol

from sportstools.lineup.alerts import AlertReport, Problem
from sportstools.projections.models import Schedule
from sportstools.projections.nflverse import NflverseError
from sportstools.promos.report import when
from sportstools.push.lineup import (
    Batch,
    Due,
    Key,
    Slate,
    catch_up,
    due,
    earlier,
    found,
    notifications,
    resent,
    slates,
    still_found,
)
from sportstools.push.notify import Notification, Sent
from sportstools.push.webpush import Subscription
from sportstools.sleeper import SleeperError
from sportstools.store import Store, StoreError

# How long before a round's first kickoff its lineups are checked: time to read the news,
# and to make a change in Sleeper.
DEFAULT_LEAD = timedelta(minutes=60)
# How often the week is read again while there is nothing to check, so a game moved, or a
# new week, is seen.
RECHECK = timedelta(minutes=30)
# How long after a check that failed it is tried again, and how many tries a round gets.
RETRY = timedelta(minutes=5)
TRIES = 3

# What reading the week or the lineups, or the store of devices, can fail with for a while.
FAILURES = (SleeperError, NflverseError, StoreError)

Clock = Callable[[], datetime]
Sleep = Callable[[float], None]
Say = Callable[[str], None]


@dataclass(frozen=True)
class WeekGames:
    """The NFL week it is, and the season's games, which hold its kickoffs."""

    season: int
    week: int
    schedule: Schedule


# The week it is and its games. None between seasons, or in a week with no games.
ReadWeek = Callable[[], WeekGames | None]
# Every lineup checked, as `sportstools alerts` checks them, for a week at a time.
Check = Callable[[WeekGames, datetime], AlertReport]
# Sends a notification, which is no use after the time given, and says what came of it.
Send = Callable[[Notification, datetime], Sent]


class SendTo(Protocol):
    """Sends a notification, which is no use after the time given, to every device, or to
    those in `to` alone, and says what came of it. Raises StoreError when the devices cannot
    be read."""

    def __call__(
        self,
        notification: Notification,
        until: datetime,
        /,
        *,
        to: Sequence[Subscription] | None = None,
    ) -> Sent:
        """Send it, and say what came of it."""


def why(error: Exception) -> str:
    """An error's words, to go in brackets within a sentence."""
    return str(error).rstrip(".")


def minutes(span: timedelta) -> str:
    count = int(span.total_seconds() // 60)
    return f"{count} minute{'' if count == 1 else 's'}"


# What the catch-up sends a device that has not had them, as the line names it.
FOUND_EARLIER = "the alerts with no game found earlier this week"

# What the tags the watch keeps in the store say they are, after the week.
ROUND = "round"
ALERT = "alert"
DEVICE = "device"
OWED = "owed"

# A device's name in a tag, as `device_name` makes it.
_DEVICE_NAME = re.compile(r"[0-9a-f]{16}")


@dataclass(frozen=True)
class Owed:
    """A notification that a device's push service could not take, which the device is sent
    again, alone, at the watch's next try, while it is of use."""

    # The device, by its name.
    device: str
    # The notification's tag, which the copy keeps.
    tag: str
    # The first kickoff of the round it was sent before, which its title may name, and when
    # it is of no more use.
    first: datetime
    until: datetime
    # Its alerts, in order. The copy leaves out those fixed since.
    keys: tuple[Key, ...]


def week_tag(season: int, week: int) -> str:
    """What every tag the watch keeps for a week begins with."""
    return f"lineup-{season}-{week}-"


def round_tag(season: int, week: int, kickoff: datetime) -> str:
    """The tag each kickoff of a round of the week is kept by once the round is done with:
    the kickoff, in seconds since 1970, as in `lineup-2026-15-round-1797556500`."""
    return f"{week_tag(season, week)}{ROUND}-{int(kickoff.timestamp())}"


def _json(value: object) -> str:
    return json.dumps(value, separators=(",", ":"))


def alert_tag(season: int, week: int, key: Key) -> str:
    """The tag an alert of the week is kept by once it reached a device, or is owed to one:
    its key as a JSON list of the league, the slot, the player or null, and the problem, as
    in `lineup-2026-15-alert-["1","RB",null,"empty"]`."""
    return f"{week_tag(season, week)}{ALERT}-{_json(list(key))}"


def device_name(endpoint: str) -> str:
    """A device as the watch keeps it: the first 16 hex digits of its endpoint's SHA-256.
    An endpoint is a capability URL, so it is kept out of the tags and of what the watch
    prints."""
    return hashlib.sha256(endpoint.encode()).hexdigest()[:16]


def device_tag(season: int, week: int, name: str) -> str:
    """The tag a device is kept by once it was sent the week's alerts with no game, by the
    check that found them or by a catch-up: its name, as in
    `lineup-2026-15-device-3f2a9c41d07e5b68`."""
    return f"{week_tag(season, week)}{DEVICE}-{name}"


def owed_tag(season: int, week: int, owed: Owed) -> str:
    """The tag a notification a device is owed is kept by until the device has it: the
    device's name, then a JSON list of the notification's tag, the first kickoff of its round
    and when it is of no more use, in seconds since 1970, and its alerts' keys, as in
    `lineup-2026-15-owed-3f2a9c41d07e5b68-["lineup-2026-15-1797556500",1797556500,`
    `1797556500,[["1","QB","101","out"]]]`."""
    what = [
        owed.tag,
        int(owed.first.timestamp()),
        int(owed.until.timestamp()),
        [list(key) for key in owed.keys],
    ]
    return f"{week_tag(season, week)}{OWED}-{owed.device}-{_json(what)}"


def _kickoff(text: str) -> datetime | None:
    """A kickoff from its tag's seconds, or None for text that is not one."""
    try:
        return datetime.fromtimestamp(int(text), UTC)
    except ValueError, OverflowError, OSError:
        return None


def _key(value: object) -> Key | None:
    """An alert's key from its JSON list, or None for anything else."""
    if not isinstance(value, list):
        return None
    try:
        league, slot, player, problem = value
        found = Problem(problem)
    except ValueError, TypeError:
        return None
    return (str(league), str(slot), None if player is None else str(player), found)


def _alert(text: str) -> Key | None:
    """An alert's key from its tag's JSON, or None for text that is not one."""
    try:
        return _key(json.loads(text))
    except ValueError:
        return None


def _owed(text: str) -> Owed | None:
    """What a device is owed, from its tag after the kind, or None for text that is not
    that."""
    device, _, rest = text.partition("-")
    try:
        tag, first, until, keys = json.loads(rest)
    except ValueError, TypeError:
        return None
    found = [_key(key) for key in keys] if isinstance(keys, list) else []
    alerts = tuple(key for key in found if key is not None)
    start, end = _kickoff(str(first)), _kickoff(str(until))
    if not (_DEVICE_NAME.fullmatch(device) and isinstance(tag, str) and start and end):
        return None
    if not alerts or len(alerts) != len(found):
        return None
    return Owed(device, tag, start, end, alerts)


@dataclass
class Kept:
    """What the store kept for a week: the kickoffs whose rounds are done with, the alerts
    sent, the devices, by name, that were sent the week's alerts with no game, and what
    devices are owed."""

    done: set[datetime] = field(default_factory=set)
    sent: set[Key] = field(default_factory=set)
    had: set[str] = field(default_factory=set)
    owed: list[Owed] = field(default_factory=list)


def read_kept(tags: Iterable[str], prefix: str) -> Kept:
    """What the store kept for a week, from its tags, which begin with `prefix`. A tag that
    reads as none of them is left out."""
    kept = Kept()
    for tag in tags:
        kind, _, text = tag.removeprefix(prefix).partition("-")
        if kind == ROUND and (kickoff := _kickoff(text)) is not None:
            kept.done.add(kickoff)
        elif kind == ALERT and (key := _alert(text)) is not None:
            kept.sent.add(key)
        elif kind == DEVICE and _DEVICE_NAME.fullmatch(text):
            kept.had.add(text)
        elif kind == OWED and (owed := _owed(text)) is not None:
            kept.owed.append(owed)
    return kept


@dataclass(frozen=True)
class _Try:
    """A try of a round: the round, the week's last kickoff, and the time now."""

    slate: Slate
    last: datetime
    now: datetime

    @property
    def another(self) -> bool:
        """Whether another try of the round fits before its kickoff."""
        return self.now + RETRY < self.slate.first

    def fate(self, until: datetime) -> str:
        """What comes of a notification, of use until `until`, for the devices that did not
        get it at this try, as a sentence with `{}` for how many: it is tried again at the
        next try, while the round has yet to kick off; past that, one of use after the
        round's first kickoff at the next round's check, while the week has one. Otherwise
        they do not get it."""
        if self.another:
            return f"Tried again for {{}} in {minutes(RETRY)}."
        if until <= self.slate.first:
            return "Not sent to {} before this kickoff."
        if self.slate.last < self.last:
            return "Tried again for {} at the next check."
        return "Not sent to {}, since no check is left this week."

    def waits(self, until: datetime) -> str:
        """What comes of a notification devices are owed, of use until `until`, that this
        try could not build, as when the lineups cannot be read: as `fate` says, in a
        sentence with `{}` for how many devices are owed it."""
        if self.another:
            return f"What {{}} owed is tried again in {minutes(RETRY)}."
        if until <= self.slate.first:
            return "What {} owed is not sent before this kickoff."
        if self.slate.last < self.last:
            return "What {} owed is tried again at the next check."
        return "What {} owed is not sent, since no check is left this week."


@dataclass
class _Sends:
    """What a try's notifications came to."""

    # Every alert the try's check found, by key.
    found: frozenset[Key] = frozenset()
    # What to print of each.
    shown: list[str] = field(default_factory=list)
    # The round's notifications that could not be sent and that no device is owed, as when
    # the devices cannot be read: the round tries them again.
    unsent: list[Batch] = field(default_factory=list)
    # The alerts of the round's notifications that reached a device or are owed to one, and
    # those a catch-up got to a device that no device got when they were first sent: kept.
    kept: list[Key] = field(default_factory=list)
    first: list[Key] = field(default_factory=list)
    # The devices, by name, that a notification of new alerts with no game or the catch-up
    # went to.
    targets: set[str] = field(default_factory=set)
    # What each notification says when none can be sent, why the devices cannot be read,
    # and whether a notification's line said so.
    blocked: Sent | None = None
    unreadable: StoreError | None = None
    said: bool = False
    # What devices were owed at this try, which it does not send them again, and what those
    # that a notification reached are owed still, as when it held fewer alerts than one they
    # were owed under its tag, which it sends them with what they were owed before.
    owing: list[Owed] = field(default_factory=list)
    short: list[Owed] = field(default_factory=list)
    # The endpoints of the devices that had turned notifications off, which this try sends
    # nothing more.
    gone: set[str] = field(default_factory=set)


class AlertWatch:
    """Checks the lineups before each round of kickoffs, and sends what needs fixing.

    `store` keeps what was sent, and None keeps it in memory alone. `clock`, `sleep` and
    `say` are the time now, a pause of some seconds, and where its lines go: the command
    line passes the real ones, and tests their stand-ins.
    """

    def __init__(  # noqa: PLR0913 - every argument after `store` is a named stand-in for tests
        self,
        read_week: ReadWeek,
        check: Check,
        send: SendTo,
        store: Store | None,
        *,
        lead: timedelta = DEFAULT_LEAD,
        clock: Clock,
        sleep: Sleep,
        say: Say,
    ) -> None:
        self._read_week = read_week
        self._check_lineups = check
        self._send = send
        self._store = store
        self._lead = lead
        self._clock = clock
        self._sleep = sleep
        self._say = say
        # The week watched, as its season and number, none yet; the kickoffs of its rounds
        # done with, sent or not; and the alerts sent: of those, the store keeps only what
        # reached a device or is owed to one.
        self._week = (0, 0)
        self._done: set[datetime] = set()
        self._sent: set[Key] = set()
        # The devices, by name, that were sent the week's alerts with no game. Any other gets
        # those still found at the next try.
        self._had: set[str] = set()
        # The notifications devices are owed, in the order they were.
        self._owed: list[Owed] = []
        # The alerts with no game sent that reached no device, as when none had notifications
        # on, which the store does not keep: one that the catch-up gets to a device is kept
        # then.
        self._unreached: set[Key] = set()
        # Whether what the store kept of the week is still to be read, and what could not be
        # kept yet, in order: a tag to keep, with when it was sent, or to take out, with None.
        self._unread = False
        self._unkept: list[tuple[str, datetime | None]] = []
        self._tries: dict[datetime, int] = {}
        self._retry_at: dict[datetime, datetime] = {}
        self._announced: str | None = None

    def run(self) -> None:
        """Watch until stopped, which Ctrl+C does."""
        self._say(
            f"Watching the lineups. Each round of kickoffs is checked {minutes(self._lead)} "
            "before it, and what needs fixing is sent to each device with notifications "
            "turned on. Stop with Ctrl+C."
        )
        while True:
            self._sleep(self.step().total_seconds())

    def step(self) -> timedelta:
        """Check whatever round is due now, and say how long to wait before looking again."""
        now = self._clock()
        try:
            games = self._read_week()
        except FAILURES as error:
            self._tell(
                f"The week's games cannot be read now ({why(error)}), so they are read again "
                f"in {minutes(RETRY)}."
            )
            return RETRY
        if games is None:
            self._tell(
                f"There are no NFL games this week. The week is read again every "
                f"{minutes(RECHECK)}."
            )
            return RECHECK
        unread = self._start(games)
        rounds = slates(games.schedule, games.season, games.week, self._lead)
        found = self._next_try(rounds, now)
        if found is not None and found[1] <= now:
            # The week's last kickoff, until which an alert with no game is of use.
            self._check(games, _Try(found[0], rounds[-1].last, now), unread)
            self._announced = None
            return timedelta(0)
        if unread is not None and found is not None:
            # With no round left to check, what was sent is of no use, so the week's line
            # below is said instead, and the store read again with the week.
            moment = found[1]
            if moment - now < RETRY:
                later = f"at the check at {when(moment, now.tzinfo)}"
            else:
                later = f"in {minutes(RETRY)}"
            self._tell(
                f"What was sent cannot be read now ({why(unread)}), so it is read again {later}."
            )
            return min(moment - now, RETRY)
        if found is None:
            self._tell(
                f"{_left(games, rounds, now)} The week is read again every {minutes(RECHECK)}."
            )
            return RECHECK
        slate, moment = found
        zone = now.tzinfo
        self._tell(
            f"Next check at {when(moment, zone)}, before the kickoff at {when(slate.first, zone)}."
        )
        return min(moment - now, RECHECK)

    def _start(self, games: WeekGames) -> StoreError | None:
        """Forget the last week once Sleeper says a new one has begun, and add what the
        store kept of this one once it can be read, so a watch started again does not send
        it twice. Why it cannot be read now, or None."""
        week = (games.season, games.week)
        if week != self._week:
            self._week = week
            self._done = set()
            self._sent = set()
            self._had = set()
            self._owed = []
            self._unreached = set()
            self._tries.clear()
            self._retry_at.clear()
            self._unread = self._store is not None
            # What could not be kept of the last week is of no use to a watch started again
            # in this one.
            self._unkept.clear()
        if not self._unread or self._store is None:
            return None
        prefix = week_tag(games.season, games.week)
        try:
            kept = read_kept(self._store.sent_tags(prefix), prefix)
        except StoreError as error:
            return error
        self._done |= kept.done
        self._sent |= kept.sent
        self._had |= kept.had
        # Nothing is owed before now: while the store is unread, nothing is sent.
        self._owed += kept.owed
        self._unread = False
        return None

    def _next_try(self, rounds: Sequence[Slate], now: datetime) -> tuple[Slate, datetime] | None:
        """The round to try next, and when: the first yet to kick off that is not done with,
        or, while a device is owed a notification, that is, until its tries are over. None
        when no round of the week is left to try."""
        owes = self._owes(now)
        for slate in rounds:
            if slate.first <= now or (self._finished(slate) and not owes):
                continue
            moment = self._check_at(slate)
            if moment < slate.first:
                return slate, moment
        return None

    def _keep(
        self, games: WeekGames, at: _Try, sends: _Sends, devices: Collection[str], held: int
    ) -> str:
        """Keep the alerts that the round's notifications got to a device or owe one, the
        round once it is done with and one of them did, the alerts that the catch-up got to
        a device first, and `devices`, those sent the week's alerts with no game by this
        check, after what could not be kept before, `held` of what is held now. The sentence
        to add to the line when they cannot be kept, or ""."""
        if self._store is None:
            return ""
        season, week = games.season, games.week
        if sends.kept:
            self._unkept += [(alert_tag(season, week, key), at.now) for key in sends.kept]
            if self._finished(at.slate):
                self._unkept += [
                    (round_tag(season, week, kickoff), at.now) for kickoff in at.slate.kickoffs
                ]
        # Before the devices, so that a store that fails between them leaves a device to be
        # caught up again, under the same tag, not these alerts to go to every device again
        # after a restart. What devices are owed was held as each send came back, before all
        # of these, so a store that fails before the round or a device is kept leaves a watch
        # started again to send a notification twice, not to lose it.
        self._unkept += [(alert_tag(season, week, key), at.now) for key in sends.first]
        self._unkept += [(device_tag(season, week, name), at.now) for name in sorted(devices)]
        anything = len(self._unkept) > held
        while self._unkept:
            tag, sent = self._unkept[0]
            try:
                if sent is None:
                    self._store.forget_sent(tag)
                else:
                    self._store.save_sent(tag, sent)
            except StoreError as error:
                # With nothing of this check's held, what is held is all an earlier's.
                what = "What was sent" if anything else "What earlier checks sent"
                return (
                    f"{what} cannot be kept ({why(error)}), so the watch started again may "
                    "send it again."
                )
            self._unkept.pop(0)
        return ""

    def _hold(self, tag: str, sent: datetime | None) -> None:
        """Hold a tag to keep, with when it was sent, or to take out, with None, until the
        next keeping. Only a watch with a store reads the devices, so only one owes them."""
        self._unkept.append((tag, sent))

    def _owe(
        self, sends: _Sends, batch: Batch, at: _Try, reached: Sequence[str], failed: Sequence[str]
    ) -> list[Owed]:
        """After a notification went to devices, by name, before the round now tried: those
        it `reached`, and those in `failed`, whose push services could not take it, are owed
        no more what they were owed before of which it holds every alert still found, so no
        copy brings them an alert twice, or one older than this one. One owed under its tag,
        which this one takes the place of on a phone, is owed no more either, but what of it
        this one leaves out is added to it: as when a watch started again after a store
        failed to keep a round sends it anew without the alerts kept as sent. So those in
        `failed` are owed this one with that, and those it reached are owed this one with
        that, which this try sends them. What those in `failed` are now owed, which this try
        does not send them again."""
        tag = batch.notification.tag
        keys = [item.key for item in batch.alerts]
        rest: dict[str, list[Key]] = {}
        for owed in [owed for owed in self._owed if owed.device in {*reached, *failed}]:
            left = [key for key in owed.keys if key in sends.found and key not in keys]
            if owed.tag == tag and left:
                rest[owed.device] = [*rest.get(owed.device, []), *left]
            if owed.tag == tag or not left:
                self._pay(owed)
        owing = [
            self._add(name, tag, at, batch.until, [*keys, *rest.pop(name, [])]) for name in failed
        ]
        sends.short += [
            self._add(name, tag, at, batch.until, [*keys, *left]) for name, left in rest.items()
        ]
        sends.owing += owing
        return owing

    def _add(self, device: str, tag: str, at: _Try, until: datetime, keys: Sequence[Key]) -> Owed:
        """Owe a device the notification with this tag, of use until `until`, with `keys`,
        each once, and hold it to keep."""
        owed = Owed(device, tag, at.slate.first, until, tuple(dict.fromkeys(keys)))
        self._owed.append(owed)
        self._hold(owed_tag(*self._week, owed), at.now)
        return owed

    def _pay(self, owed: Owed) -> None:
        """A device is owed a notification no more: it has it, or it is of no more use."""
        self._owed.remove(owed)
        self._hold(owed_tag(*self._week, owed), None)

    def _finished(self, slate: Slate) -> bool:
        """Whether the round is done with: each of its kickoffs is. Which kickoffs make a
        round depends on the lead, so a watch started again with a longer one may find that
        a round done with has taken in a later kickoff, and checks the round again for it."""
        return self._done.issuperset(slate.kickoffs)

    def _check_at(self, slate: Slate) -> datetime:
        start = slate.first - self._lead
        return max(start, self._retry_at.get(slate.first, start))

    def _tell(self, line: str) -> None:
        """Say a waiting line once, not on every look at the week."""
        if line != self._announced:
            self._say(line)
            self._announced = line

    def _check(self, games: WeekGames, at: _Try, unread: StoreError | None) -> None:
        zone = at.now.tzinfo
        heading = (
            f"Checked at {when(at.now, zone)}, before the kickoff at {when(at.slate.first, zone)}"
        )
        for spent in [owed for owed in self._owed if owed.until <= at.now]:
            self._pay(spent)
        # What devices were owed before this try, and how much was held to keep.
        owed = list(self._owed)
        held = len(self._unkept)
        try:
            report = self._check_lineups(games, at.now)
        except FAILURES as error:
            later = "" if self._finished(at.slate) else self._later(at)
            notes = self._wrap_up(at, owed)
            # What devices are owed no more, and what could not be kept before, is kept now.
            kept = self._keep(games, at, _Sends(), (), held)
            self._say(
                _joined(
                    f"{heading}: the lineups cannot be read now ({why(error)}).", later, notes, kept
                )
            )
            return
        sends = _Sends(found=found(report))
        # Before the round's notifications go: the alerts with no game found earlier this
        # week, for a device that has not had them.
        missed = earlier(report, self._sent)
        batches = (
            []
            if self._finished(at.slate)
            else notifications(report, at.slate, at.last, due(report, at.slate, self._sent))
        )
        devices = self._devices(unread, sends) if batches or missed or owed else None
        new = [device for device in devices or [] if device_name(device.endpoint) not in self._had]
        last_try = self._last_try(at)
        self._send_each(batches, sends, devices, at, last_try=last_try)
        later = self._tried(at, sends.unsent, last_try=last_try)
        if devices is not None:
            self._catch_up(sends, report, missed, new, at)
        # What devices were owed before this try, and what a notification of it reached them
        # without.
        self._resend(sends, report, [*owed, *sends.short], devices, at)
        unseen = self._unseen(sends, missed, at)
        notes = self._wrap_up(at, ())
        fresh = sends.targets - self._had
        self._had |= fresh
        kept = self._keep(games, at, sends, fresh, held)
        shown = sends.shown or ["nothing to send."]
        if len(batches) > 1:
            shown = [
                "the alerts with no game make a notification of their own, of use until the "
                f"week's last kickoff at {when(at.last, zone)}.",
                *shown,
            ]
        said = f"{heading}: " + "\n".join(shown)
        after = _joined(later, unseen, notes, kept)
        if not after:
            self._say(said)
            return
        # After two notifications, on a line of its own: it is about the round, not the last.
        apart = "\n" if len(sends.shown) > 1 else " "
        self._say(f"{said}{apart}{after}")

    def _devices(self, unread: StoreError | None, sends: _Sends) -> list[Subscription] | None:
        """The devices with notifications turned on, read once for the try, so that each of
        its notifications goes to the same ones. None with no store, which leaves the sender
        to say why nothing goes, or when nothing can be sent, with what each notification
        says of it in `sends`: while what was sent before cannot be read, or the devices."""
        if unread is not None:
            sends.blocked = Sent(
                f"Not sent: what was sent before cannot be read now ({why(unread)}).", again=True
            )
            return None
        if self._store is None:
            return None
        try:
            return self._store.devices()
        except StoreError as error:
            sends.unreadable = error
            sends.blocked = Sent(
                f"Not sent: the devices cannot be read ({why(error)}).", again=True
            )
            return None

    def _tried(self, at: _Try, unsent: Sequence[Batch], *, last_try: bool) -> str:
        """Make the round done with once each of its notifications went, or count the try.
        What to say of the next, or ""."""
        if not unsent:
            self._done.update(at.slate.kickoffs)
            return ""
        later = self._later(at)
        # On the round's last try, the alerts with no game that went nowhere are due again
        # before the next round, if the week has one.
        if (
            last_try
            and at.slate.last < at.last
            and any(batch.until > at.slate.first for batch in unsent)
        ):
            later += " The alerts with no game are tried again before the next round."
        return later

    def _send_each(
        self,
        batches: Sequence[Batch],
        sends: _Sends,
        devices: Sequence[Subscription] | None,
        at: _Try,
        *,
        last_try: bool,
    ) -> None:
        """Send the round's notifications in turn, to `devices`, or to every device when
        that is None, and keep the alerts of each that went as sent. A device whose push
        service could not take one is owed it. After one that could not be sent, and that
        no device is owed, as when the devices cannot be read, the rest wait for the next
        try, so that what is sent at every try is not sent twice; on the round's last try,
        with no next one, they go anyway. A device that turned notifications off is sent
        none after the one that found it so."""
        for batch in batches:
            shown = f"{batch.notification.title}\n{batch.notification.body}"
            if sends.unsent and not last_try:
                sends.shown.append(f"{shown}\nNot sent, since the notification before it was not.")
                sends.unsent.append(batch)
                continue
            on = None if devices is None else _on(devices, sends.gone)
            sent = self._deliver(batch, sends, on)
            failed = _named(sent.failed, devices)
            if sent.again and not failed:
                sends.shown.append(f"{shown}\n{sent.text}")
                sends.unsent.append(batch)
                continue
            keys = [item.key for item in batch.alerts]
            gameless = [item.key for item in batch.alerts if item.kickoff is None]
            self._sent.update(keys)
            if sent.reached or failed:
                sends.kept.extend(keys)
            else:
                # Sent once, an alert with no game is not sent again by a round that week,
                # so it stays here until a catch-up gets it to a device.
                self._unreached.update(gameless)
            reached = _named(sent.endpoints, devices)
            if gameless:
                sends.targets.update([*reached, *failed])
            owing = self._owe(sends, batch, at, reached, failed)
            sends.shown.append(_joined(f"{shown}\n{sent.text}", _fates(owing, at)))

    def _catch_up(
        self,
        sends: _Sends,
        report: AlertReport,
        missed: Sequence[Due],
        new: Sequence[Subscription],
        at: _Try,
    ) -> None:
        """Send the alerts with no game found earlier this week to the devices that have not
        had them, `new`, such as one that turned notifications on since, and to them alone,
        adding what to print of it, and the devices it went to, to `sends`. A device that
        has had them gets nothing more, nor does one that a notification of this try found to
        have turned notifications off, and one whose push service could not take them is owed
        them."""
        new = _on(new, sends.gone)
        if not missed or not new:
            return
        batch = catch_up(report, missed, at.last)
        sent = self._deliver(batch, sends, new)
        failed = _missed_by(sent, new)
        reached = _named(sent.endpoints, new)
        sends.targets.update([*reached, *failed])
        if sent.reached or failed:
            first = [item.key for item in missed if item.key in self._unreached]
            sends.first.extend(first)
            self._unreached.difference_update(first)
        text = _joined(sent.text, _fates(self._owe(sends, batch, at, reached, failed), at))
        note = batch.notification
        lead = _for_whom(len(new), first=not sends.shown)
        sends.shown.append(f"{lead}\n{note.title}\n{note.body}\n{text}")

    def _resend(
        self,
        sends: _Sends,
        report: AlertReport,
        owed: Sequence[Owed],
        devices: Sequence[Subscription] | None,
        at: _Try,
    ) -> None:
        """Send each device what it was owed before this try, alone, or with the devices
        owed the same, built from the alerts still found, adding what to print of it to
        `sends`. A device that has it is owed it no more, nor is one that has turned
        notifications off, nor one whose alerts are all fixed. While the devices cannot be
        read, `devices` is None, and each is printed as not sent, and owed still."""
        if devices is None and sends.blocked is None:
            # With no store, no device is owed anything.
            return
        reachable = {device_name(device.endpoint): device for device in devices or ()}
        alike: dict[Owed, list[Owed]] = {}
        # Leaving out what a notification with the same tag got to a device at this try, or
        # owes it anew, and each once, as one owed again just as before.
        for item in [i for i in dict.fromkeys(owed) if i in self._owed and i not in sends.owing]:
            known = devices is None or item.device in reachable
            if known and still_found(report, item.keys):
                alike.setdefault(replace(item, device=""), []).append(item)
            else:
                self._pay(item)
        for owing in alike.values():
            if devices is None:
                self._send_again(sends, report, owing, at, None)
                continue
            # Not to a device that a copy before this one found to have turned notifications
            # off.
            to = _on([reachable[item.device] for item in owing], sends.gone)
            names = {device_name(device.endpoint) for device in to}
            still = [item for item in owing if item.device in names]
            for item in owing:
                if item not in still:
                    self._pay(item)
            if still:
                self._send_again(sends, report, still, at, to)

    def _send_again(
        self,
        sends: _Sends,
        report: AlertReport,
        owing: Sequence[Owed],
        at: _Try,
        to: Sequence[Subscription] | None,
    ) -> None:
        """Send the devices in `to` what each of `owing`, one for each, is owed alike, built
        from its alerts still found, adding what to print of it to `sends`; or, while the
        devices cannot be read, with `to` None, print it as not sent. A device that has it
        is owed it no more."""
        what = owing[0]
        # A notification of alerts with a game is owed only before its own round.
        slate = at.slate if what.first == at.slate.first else Slate((what.first,))
        batch = resent(report, slate, still_found(report, what.keys), what.until, what.tag)
        # While the devices cannot be read, this says why, and sends nothing.
        sent = self._deliver(batch, sends, to or [])
        failed = [item.device for item in owing] if to is None else _missed_by(sent, to)
        unpaid = [item for item in owing if item.device in failed]
        for item in owing:
            if item not in unpaid:
                self._pay(item)
        note = batch.notification
        lead = _again_for(len(owing), first=not sends.shown)
        text = _joined(sent.text, _fates(unpaid, at))
        sends.shown.append(f"{lead}\n{note.title}\n{note.body}\n{text}")

    def _unseen(self, sends: _Sends, missed: Sequence[Due], at: _Try) -> str:
        """While the devices cannot be read and a device that has not had the alerts with no
        game found earlier this week may be sent them alone: why, unless a notification's
        line said so, and when it gets them."""
        error = sends.unreadable
        if error is None or not missed:
            return ""
        waits = self._then(at, f"a device that has not had {FOUND_EARLIER}")
        if sends.said:
            return waits[0].upper() + waits[1:]
        return f"The devices cannot be read now ({why(error)}), so {waits}"

    def _owes(self, now: datetime) -> bool:
        """Whether a device is owed a notification still of use."""
        return any(owed.until > now for owed in self._owed)

    def _wrap_up(self, at: _Try, untried: Sequence[Owed]) -> str:
        """Set when the round is tried next: in RETRY, while it is not done with or a device
        is owed a notification, if that is before its kickoff. With no try of it left, a
        device is owed no more what is of use only until then, nor anything once the week has
        no later round. What to say of `untried`, what devices were owed that this try could
        not build, as when the lineups cannot be read, unless the line says already that the
        round is tried again."""
        slate = at.slate
        again = not self._finished(slate)
        if at.another and (again or self._owes(at.now)):
            self._retry_at[slate.first] = at.now + RETRY
        else:
            self._retry_at[slate.first] = slate.first
        said = "" if at.another and again else _fates(untried, at, waiting=True)
        if not at.another:
            for owed in list(self._owed):
                if owed.until <= slate.first or slate.last >= at.last:
                    self._pay(owed)
        return said

    def _then(self, at: _Try, device: str) -> str:
        """A sentence on when `device`, which has not had the alerts with no game found
        earlier this week, gets them: at the next check, a try of the round or a later
        round's, or, with no check left this week, not at all."""
        owes = self._owes(at.now)
        if not self._finished(at.slate) or (at.another and owes) or at.slate.last < at.last:
            return f"{device} gets them at the next check."
        return f"{device} does not get them, since no check is left this week."

    def _deliver(self, batch: Batch, sends: _Sends, to: Sequence[Subscription] | None) -> Sent:
        """Send a notification to the devices in `to`, or to every device when that is None,
        or say why it was not. The devices it finds to have turned notifications off are
        added to `sends`."""
        if sends.blocked is not None:
            sends.said = True
            return sends.blocked
        try:
            sent = self._send(batch.notification, batch.until, to=to)
        except FAILURES as error:
            return Sent(f"Not sent: the devices cannot be read ({why(error)}).", again=True)
        sends.gone.update(sent.gone)
        return sent

    def _attempt(self, slate: Slate) -> int:
        """Which try of the round a check of it now is, from 1."""
        return self._tries.get(slate.first, 0) + 1

    def _last_try(self, at: _Try) -> bool:
        """Whether a try of the round now is its last: the last of its TRIES, or too near
        its kickoff for another."""
        return self._attempt(at.slate) >= TRIES or not at.another

    def _later(self, at: _Try) -> str:
        """Count a failed try, and say whether the round is tried again or given up on."""
        last_try = self._last_try(at)
        slate = at.slate
        self._tries[slate.first] = self._attempt(slate)
        if not last_try:
            self._retry_at[slate.first] = at.now + RETRY
            return f"Tried again in {minutes(RETRY)}."
        self._done.update(slate.kickoffs)
        if at.another and self._owes(at.now):
            # Its tries go on for what devices are owed, which the line says apart.
            return "The round's alerts are not tried again before this kickoff."
        return "Not tried again before this kickoff."


def _named(endpoints: Collection[str], devices: Sequence[Subscription] | None) -> list[str]:
    """The devices in `devices` whose endpoints are in `endpoints`, by name, in order. None
    for `devices`, as with no store, names none."""
    return [
        device_name(device.endpoint) for device in devices or [] if device.endpoint in endpoints
    ]


def _on(devices: Sequence[Subscription], gone: Collection[str]) -> list[Subscription]:
    """The devices in `devices` but those in `gone`, by endpoint, which had turned
    notifications off."""
    return [device for device in devices if device.endpoint not in gone]


def _missed_by(sent: Sent, devices: Sequence[Subscription]) -> list[str]:
    """The devices in `devices`, by name, that a notification sent to them alone did not
    reach for a reason that may pass: those whose push services could not take it, or each
    of them when no device was reached and trying again may do better."""
    if sent.again and not sent.failed:
        return [device_name(device.endpoint) for device in devices]
    return _named(sent.failed, devices)


def _count(devices: int) -> str:
    return f"{devices} device{'' if devices == 1 else 's'}"


def _fates(owed: Iterable[Owed], at: _Try, *, waiting: bool = False) -> str:
    """What comes of the notifications in `owed` for their devices, which did not get them
    at this try: a sentence for each way, with how many devices it is. `waiting` for those
    the line shows nothing of, as when the lineups cannot be read, which it names as what
    the devices are owed."""
    devices: dict[str, set[str]] = {}
    for item in owed:
        fate = at.waits(item.until) if waiting else at.fate(item.until)
        devices.setdefault(fate, set()).add(item.device)
    return " ".join(
        fate.format(_owing(len(names)) if waiting else _count(len(names)))
        for fate, names in devices.items()
    )


def _owing(devices: int) -> str:
    """How many devices are owed something, before "owed": "1 device is"."""
    return f"{_count(devices)} {'is' if devices == 1 else 'are'}"


def _for_whom(count: int, *, first: bool) -> str:
    """What the line says of the catch-up before its notification: how many devices it went
    to, and why. In lower case when it is `first` on the line, after the check's heading,
    and in capitals after the round's own notifications."""
    if count == 1:
        who = "1 device that has not had them, such as one"
    else:
        who = f"{count} devices that have not had them, such as ones"
    lead = f"{FOUND_EARLIER}, for {who} that turned notifications on since:"
    return lead if first else lead[0].upper() + lead[1:]


def _again_for(count: int, *, first: bool) -> str:
    """What the line says before a notification sent again: how many devices it went to,
    and why. In lower case when it is `first` on the line, and in capitals after another."""
    if count == 1:
        lead = "again, for 1 device whose push service could not take it:"
    else:
        lead = f"again, for {count} devices whose push services could not take it:"
    return lead if first else lead[0].upper() + lead[1:]


def _left(games: WeekGames, rounds: Sequence[Slate], now: datetime) -> str:
    """Why no round of the week is left to check. A round is left out once checked, which
    is before it kicks off, or once it has kicked off, checked or not, as when the watch
    started late. Its games have all kicked off only after its last kickoff."""
    if not rounds:
        return f"No game of week {games.week} has a kickoff time yet."
    if any(slate.last > now for slate in rounds):
        return f"No round of week {games.week} is left to check."
    return f"Every game of week {games.week} has kicked off."


def _joined(*parts: str) -> str:
    """Sentences on one line, leaving out those that are empty."""
    return " ".join(part for part in parts if part)


def expires(until: datetime, now: datetime) -> timedelta:
    """How long a push service may hold a notification: until the kickoff after which it is
    of no use."""
    return max(until - now, timedelta(0))
