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
When Sleeper or nflverse cannot be read, or no device could be reached, the check is tried
again a few minutes later, while the round has yet to kick off. Of a round's two
notifications, the second waits for that try when the first reached no device, unless no
try of the round is left, when it is sent anyway. Alerts with no game that no try got to a
device are due again before the next round.

The store keeps the alerts that reached a device, and the rounds done with once something
of theirs did, so the watch started again, as every deploy does, sends no device an alert
with no game it was kept as having had, and no round's notification twice, unless what was
sent could not be kept. What could not be kept is kept at the next check that can. A watch
started between a round's tries checks it at once, with its tries afresh. While the store
cannot be read, a round due is checked and printed but not sent, since what was sent
before cannot be known, and tried again as when no device could be reached.

A device that turns notifications on after the week's alerts with no game went out gets
those still found at the next check, to it alone, as the owner chose on 2026-12-22. So the
store keeps, for the week, each device that has had every alert with no game that a check
had found, by a digest of its endpoint, and a device with none kept has not had them,
whenever it was added. One kept gets nothing more: an alert with no game found later goes
to every device, as before, and one whose push service alone could not take it does not
get it again. One that did not get them, as when its push service failed, gets them at the
next check too, and so does one turned on while the devices cannot be read. A new device
that a check's new alert with no game reached, but not the earlier ones, or the other way
round, as when that new alert reached no device and waits for the round's next try, gets
them all at the next check, so it may be shown one of them twice. An alert with no game
that reached no device, as when none had notifications on, is kept once a device gets it
this way. A device added after the week's last check gets nothing more that week.
"""

import hashlib
import json
import re
from collections.abc import Callable, Collection, Iterable, Sequence
from dataclasses import dataclass, field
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
    notifications,
    slates,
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

# A device's name in a tag, as `device_name` makes it.
_DEVICE_NAME = re.compile(r"[0-9a-f]{16}")


def week_tag(season: int, week: int) -> str:
    """What every tag the watch keeps for a week begins with."""
    return f"lineup-{season}-{week}-"


def round_tag(season: int, week: int, kickoff: datetime) -> str:
    """The tag each kickoff of a round of the week is kept by once the round is done with:
    the kickoff, in seconds since 1970, as in `lineup-2026-15-round-1797556500`."""
    return f"{week_tag(season, week)}{ROUND}-{int(kickoff.timestamp())}"


def alert_tag(season: int, week: int, key: Key) -> str:
    """The tag an alert of the week is kept by once it reached a device: its key as a JSON
    list of the league, the slot, the player or null, and the problem, as in
    `lineup-2026-15-alert-["1","RB",null,"empty"]`."""
    return f"{week_tag(season, week)}{ALERT}-{json.dumps(list(key), separators=(',', ':'))}"


def device_name(endpoint: str) -> str:
    """A device as the watch keeps it: the first 16 hex digits of its endpoint's SHA-256.
    An endpoint is a capability URL, so it is kept out of the tags and of what the watch
    prints."""
    return hashlib.sha256(endpoint.encode()).hexdigest()[:16]


def device_tag(season: int, week: int, name: str) -> str:
    """The tag a device is kept by once it has had every alert with no game of the week that
    a check found: its name, as in `lineup-2026-15-device-3f2a9c41d07e5b68`."""
    return f"{week_tag(season, week)}{DEVICE}-{name}"


def _kickoff(text: str) -> datetime | None:
    """A kickoff from its tag's seconds, or None for text that is not one."""
    try:
        return datetime.fromtimestamp(int(text), UTC)
    except ValueError, OverflowError, OSError:
        return None


def _key(text: str) -> Key | None:
    """An alert's key from its tag's JSON, or None for text that is not one."""
    try:
        league, slot, player, problem = json.loads(text)
        key: Key = (
            str(league),
            str(slot),
            None if player is None else str(player),
            Problem(problem),
        )
    except ValueError, TypeError:
        return None
    return key


def read_kept(tags: Iterable[str], prefix: str) -> tuple[set[datetime], set[Key], set[str]]:
    """The kickoffs whose rounds are done with, the alerts sent, and the devices, by name,
    that had the week's alerts with no game, from the tags kept for a week, which begin with
    `prefix`. A tag that reads as none of them is left out."""
    done: set[datetime] = set()
    sent: set[Key] = set()
    had: set[str] = set()
    for tag in tags:
        kind, _, text = tag.removeprefix(prefix).partition("-")
        if kind == ROUND and (kickoff := _kickoff(text)) is not None:
            done.add(kickoff)
        elif kind == ALERT and (key := _key(text)) is not None:
            sent.add(key)
        elif kind == DEVICE and _DEVICE_NAME.fullmatch(text):
            had.add(text)
    return done, sent, had


@dataclass
class _Sends:
    """What a check's notifications came to: what to print of each, those of the round that
    did not go, the alerts of those that reached a device, what came of the alerts with no
    game, and whether the devices could not be read for one of the round's."""

    shown: list[str] = field(default_factory=list)
    unsent: list[Batch] = field(default_factory=list)
    reached: list[Key] = field(default_factory=list)
    # Whether the round has new alerts with no game, gone or waiting for the next try, and
    # the devices, by name, their notification reached: none while it waits.
    new: bool = False
    devices: set[str] = field(default_factory=set)
    # The devices, by name, that the catch-up of the alerts with no game found earlier this
    # week reached, and those of its alerts that no device had got before.
    caught: set[str] = field(default_factory=set)
    first: list[Key] = field(default_factory=list)
    # Whether a notification of the round was not sent since the devices cannot be read.
    unreadable: bool = False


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
        # The week watched, the kickoffs of its rounds done with, sent or not, and the
        # alerts sent: of those, the store keeps only what reached a device.
        self._week: tuple[int, int] | None = None
        self._done: set[datetime] = set()
        self._sent: set[Key] = set()
        # The devices, by name, that have had every alert with no game of the week that a
        # check found. Any other gets those sent before at the next check.
        self._had: set[str] = set()
        # The alerts with no game sent that reached no device, as when none had notifications
        # on, which the store does not keep: one that the catch-up gets to a device is kept
        # then.
        self._unreached: set[Key] = set()
        # Whether what the store kept of the week is still to be read, and the tags that
        # reached a device but could not be kept yet, with when they were sent.
        self._unread = False
        self._unkept: list[tuple[str, datetime]] = []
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
        pending = [slate for slate in rounds if slate.first > now and not self._finished(slate)]
        moment = self._check_at(pending[0]) if pending else None
        if moment is not None and moment <= now:
            # The week's last kickoff, until which an alert with no game is of use.
            self._check(games, pending[0], rounds[-1].last, now, unread)
            self._announced = None
            return timedelta(0)
        if unread is not None and moment is not None:
            # With no round left to check, what was sent is of no use, so the week's line
            # below is said instead, and the store read again with the week.
            if moment - now < RETRY:
                later = f"at the check at {when(moment, now.tzinfo)}"
            else:
                later = f"in {minutes(RETRY)}"
            self._tell(
                f"What was sent cannot be read now ({why(unread)}), so it is read again {later}."
            )
            return min(moment - now, RETRY)
        if moment is None:
            self._tell(
                f"{_left(games, rounds, now)} The week is read again every {minutes(RECHECK)}."
            )
            return RECHECK
        zone = now.tzinfo
        self._tell(
            f"Next check at {when(moment, zone)}, before the kickoff at "
            f"{when(pending[0].first, zone)}."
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
            done, sent, had = read_kept(self._store.sent_tags(prefix), prefix)
        except StoreError as error:
            return error
        self._done |= done
        self._sent |= sent
        self._had |= had
        self._unread = False
        return None

    def _keep(
        self,
        games: WeekGames,
        slate: Slate,
        sends: _Sends,
        devices: Collection[str],
        now: datetime,
    ) -> str:
        """Keep the alerts that the round's notifications got to a device, the round once it
        is done with and something of it reached one, the alerts that the catch-up got to a
        device first, and `devices`, those that had the week's alerts with no game by this
        check, after what could not be kept before. The sentence to add to the line when
        they cannot be kept, or ""."""
        if self._store is None:
            return ""
        season, week = games.season, games.week
        reached = sends.reached
        if reached:
            self._unkept += [(alert_tag(season, week, key), now) for key in reached]
            if self._finished(slate):
                self._unkept += [
                    (round_tag(season, week, kickoff), now) for kickoff in slate.kickoffs
                ]
        # Before the devices, so that a store that fails between them leaves a device to be
        # caught up again, under the same tag, not these alerts to go to every device again
        # after a restart.
        self._unkept += [(alert_tag(season, week, key), now) for key in sends.first]
        self._unkept += [(device_tag(season, week, name), now) for name in sorted(devices)]
        while self._unkept:
            tag, sent = self._unkept[0]
            try:
                self._store.save_sent(tag, sent)
            except StoreError as error:
                # With nothing of this check's reached, what is held is all an earlier's.
                anything = reached or sends.first or devices
                what = "What was sent" if anything else "What earlier checks sent"
                return (
                    f"{what} cannot be kept ({why(error)}), so the watch started again may "
                    "send it again."
                )
            self._unkept.pop(0)
        return ""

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

    def _check(
        self,
        games: WeekGames,
        slate: Slate,
        last: datetime,
        now: datetime,
        unread: StoreError | None,
    ) -> None:
        zone = now.tzinfo
        heading = f"Checked at {when(now, zone)}, before the kickoff at {when(slate.first, zone)}"
        try:
            report = self._check_lineups(games, now)
        except FAILURES as error:
            later = self._later(slate, now)
            self._say(f"{heading}: the lineups cannot be read now ({why(error)}). {later}")
            return
        # Before the round's notifications go: the alerts with no game found earlier this
        # week, for a device that has not had them.
        missed = earlier(report, self._sent)
        batches = notifications(report, slate, last, due(report, slate, self._sent))
        last_try = self._last_try(slate, now)
        sends = self._send_each(batches, last_try=last_try, unread=unread)
        later = self._tried(slate, last, now, sends.unsent, last_try=last_try)
        # While the store cannot be read, nothing goes.
        unseen = "" if unread is not None else self._catch_up(sends, report, missed, slate, last)
        fresh = self._had_all(sends, missed)
        self._had |= fresh
        # Kept after `_tried`, which on the last try makes the round done with.
        kept = self._keep(games, slate, sends, fresh, now)
        shown = sends.shown or ["nothing to send."]
        if len(batches) > 1:
            shown = [
                "the alerts with no game make a notification of their own, of use until the "
                f"week's last kickoff at {when(last, zone)}.",
                *shown,
            ]
        said = f"{heading}: " + "\n".join(shown)
        after = _joined(later, unseen, kept)
        if not after:
            self._say(said)
            return
        # After two notifications, on a line of its own: it is about the round, not the last.
        apart = "\n" if len(sends.shown) > 1 else " "
        self._say(f"{said}{apart}{after}")

    def _tried(
        self,
        slate: Slate,
        last: datetime,
        now: datetime,
        unsent: Sequence[Batch],
        *,
        last_try: bool,
    ) -> str:
        """Make the round done with once each of its notifications went, or count the try.
        What to say of the next, or ""."""
        if not unsent:
            self._done.update(slate.kickoffs)
            return ""
        later = self._later(slate, now)
        # On the round's last try, the alerts with no game that went nowhere are due again
        # before the next round, if the week has one.
        if last_try and slate.last < last and any(batch.until > slate.first for batch in unsent):
            later += " The alerts with no game are tried again before the next round."
        return later

    def _send_each(
        self, batches: Sequence[Batch], *, last_try: bool, unread: StoreError | None
    ) -> _Sends:
        """Send the notifications in turn, and keep the alerts of each that went as sent.
        After one that no device got, the rest wait for the next try, so that what is sent
        at every try is not sent twice; on the round's last try, with no next one, they go
        anyway. While the store cannot be read none goes, as it may have been sent before."""
        sends = _Sends()
        for batch in batches:
            shown = f"{batch.notification.title}\n{batch.notification.body}"
            # Set before it goes: one that waits for the next try reached no device, so no
            # device has had every alert with no game of the check.
            gameless = [item.key for item in batch.alerts if item.kickoff is None]
            sends.new = sends.new or bool(gameless)
            if sends.unsent and not last_try:
                sends.shown.append(f"{shown}\nNot sent, since the notification before it was not.")
                sends.unsent.append(batch)
                continue
            sent = self._deliver(batch, unread, sends)
            sends.shown.append(f"{shown}\n{sent.text}")
            if sent.again:
                sends.unsent.append(batch)
                continue
            keys = [item.key for item in batch.alerts]
            self._sent.update(keys)
            if sent.reached:
                sends.reached.extend(keys)
            else:
                # Sent once, an alert with no game is not sent again by a round that week,
                # so it stays here until a catch-up gets it to a device.
                self._unreached.update(gameless)
            if gameless:
                sends.devices.update(device_name(endpoint) for endpoint in sent.endpoints)
        return sends

    def _catch_up(
        self,
        sends: _Sends,
        report: AlertReport,
        missed: Sequence[Due],
        slate: Slate,
        last: datetime,
    ) -> str:
        """Send the alerts with no game found earlier this week to the devices that have not
        had them, such as one that turned notifications on since, and to them alone, adding
        what to print of it, the devices it reached and the alerts it got to a device first
        to `sends`. A device that has had them gets nothing more. The sentence to add to the
        line when the devices cannot be read, or ""."""
        if not missed or self._store is None:
            return ""
        try:
            devices = self._store.devices()
        except StoreError as error:
            waits = self._then(slate, last, f"a device that has not had {FOUND_EARLIER}")
            if sends.unreadable:
                # The round's notification has said why.
                return waits[0].upper() + waits[1:]
            return f"The devices cannot be read now ({why(error)}), so {waits}"
        new = [device for device in devices if device_name(device.endpoint) not in self._had]
        if not new:
            return ""
        batch = catch_up(report, missed, last)
        sent = self._deliver(batch, None, sends, to=new)
        text = sent.text
        if sent.again or sent.failed:
            text += " " + self._then(slate, last, "A device whose push service could not take them")
        note = batch.notification
        lead = _for_whom(len(new), first=not sends.shown)
        sends.shown.append(f"{lead}\n{note.title}\n{note.body}\n{text}")
        sends.caught.update(device_name(endpoint) for endpoint in sent.endpoints)
        if sent.reached:
            first = [item.key for item in missed if item.key in self._unreached]
            sends.first.extend(first)
            self._unreached.difference_update(first)
        return ""

    def _had_all(self, sends: _Sends, missed: Sequence[Due]) -> set[str]:
        """The devices, by name, that have had by this check every alert with no game of the
        week that it still finds, and had not before. One that the round's new alert with no
        game reached has had those found earlier only if the catch-up reached it too, and
        one that the catch-up reached has had the new one only if the round's reached it
        too, which it did not while that waits for the next try: one that missed either gets
        them all at the next check."""
        names = sends.devices | sends.caught
        if missed:
            names &= sends.caught
        if sends.new:
            names &= sends.devices
        return names - self._had

    def _then(self, slate: Slate, last: datetime, device: str) -> str:
        """A sentence on when `device`, which has not had the alerts with no game found
        earlier this week, gets them: at the next check, a try of the round or a later
        round's, or, with no check left this week, not at all. `last` is the week's last
        kickoff."""
        if not self._finished(slate) or slate.last < last:
            return f"{device} gets them at the next check."
        return f"{device} does not get them, since no check is left this week."

    def _deliver(
        self,
        batch: Batch,
        unread: StoreError | None,
        sends: _Sends,
        to: Sequence[Subscription] | None = None,
    ) -> Sent:
        """Send a notification, to every device or to those in `to`, or say why it was not,
        noting in `sends` when the devices cannot be read."""
        if unread is not None:
            return Sent(
                f"Not sent: what was sent before cannot be read now ({why(unread)}).",
                again=True,
            )
        try:
            return self._send(batch.notification, batch.until, to=to)
        except FAILURES as error:
            sends.unreadable = True
            return Sent(f"Not sent: the devices cannot be read ({why(error)}).", again=True)

    def _attempt(self, slate: Slate) -> int:
        """Which try of the round a check of it now is, from 1."""
        return self._tries.get(slate.first, 0) + 1

    def _last_try(self, slate: Slate, now: datetime) -> bool:
        """Whether a try of the round now is its last: the last of its TRIES, or too near
        its kickoff for another."""
        return self._attempt(slate) >= TRIES or now + RETRY >= slate.first

    def _later(self, slate: Slate, now: datetime) -> str:
        """Count a failed try, and say whether the round is tried again or given up on."""
        last_try = self._last_try(slate, now)
        self._tries[slate.first] = self._attempt(slate)
        if not last_try:
            self._retry_at[slate.first] = now + RETRY
            return f"Tried again in {minutes(RETRY)}."
        self._done.update(slate.kickoffs)
        return "Not tried again before this kickoff."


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
