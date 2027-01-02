"""`sportstools alerts --watch`: the lineup alerts, sent to the owner's devices before each
round of kickoffs.

The watch keeps running. It reads the week it is and its games, sleeps until a little
before the next round of kickoffs, checks every lineup as `sportstools alerts` does, and
sends what needs fixing to each device that turned them on in the web app: as one
notification, or as two when the alerts with no game are held longer than the rest. Which
alerts go before which round, and how long each is held, is `push/lineup.py`'s to say. A
round with nothing to fix sends nothing. Once the regular season is over it says so in one
line, and reads the week on until there is a week 1 of the next season to watch.

Each check reads the leagues from Sleeper afresh, so a lineup changed a minute before is
seen as it is now. The injury statuses come from Sleeper's player list, which is fetched at
most once a day, as Sleeper asks, so a status can be up to a day old, as on the Alerts page.
With `refresh --watch` running (`sleeper/refresh.py`), it is fetched at 11:40 AM Eastern
each day, 20 minutes before the check for the 1 PM games.
When Sleeper, nflverse or the devices cannot be read, the check is tried again 5 minutes
later, and every 5 minutes after while the round has yet to kick off, as the owner chose on
2026-12-22: any try that reads the lineups and the devices sends the round's alerts, as the
first would have. Of a round's two notifications, the second waits for the next try when
the first could not be sent, unless no try of the round is left, when it is sent anyway.
Alerts with no game that no try could send are due again before the next round. A league whose
matchups alone Sleeper does not give puts no check off: its alerts are found without them, and
in its playoffs the notification says that it is not known whether your team has a game.

A device whose push service cannot take a notification is owed it, whether or not the push
services of the others took it, as the owner chose on 2026-12-22. At the next try, 5
minutes later, or sooner when a round's check or another device's wait comes first, the
watch reads the lineups again and sends that device the notification again, alone, or with
the devices owed the same, built from those of its alerts still found, with the same tag
and held until the same time. It does so at every try after until the device has it: for a
notification of alerts with a game, until the round's first kickoff, and for one with no
game, which is of use all week, the catch-up among them, until the week's last kickoff. So
between rounds too, while a device is owed one, there is a try every 5 minutes, which reads
the lineups and sends what devices are owed, but none of a round's own notifications, which
wait for its check, and no catch-up to a device that was not sent it before. A try after a
round's check and before its kickoff is of that round, and names its kickoff, until which
its alerts with a game are of use. One with no alert left, or whose device turned
notifications off, is owed no more, and the devices that had it get nothing more. A device
found at a try to have turned notifications off is sent nothing more at that try. A
notification that reaches a device, or that its push service could not take, settles what
the device was owed of which it holds every alert still found. The line for each try says
what went to how many devices, why some did not get it, and when they are tried again, or
that they are not.

What sending again cannot change is not sent again, as the owner chose on 2026-12-22: a push
service that refuses a notification for good, with HTTP 400, 401, 403 or 413, leaves its
device owed nothing, and the line says once why. One that asks the watch to wait, with HTTP
429, or 503 with a Retry-After, leaves its device owed it, and the device is sent nothing
before the time the Retry-After asked for, counted from the answer, or before the next try
when a 429 asked for none: no notification of a round, no catch-up and no copy, nor the
digest from the digest watch. The owner chose on 2026-12-23 that it be sent nothing, in
place of their choice of 2026-12-22 that only the copies of what it was owed wait. Each it
would have been sent is owed to it, and it is tried at the first try once the wait ends,
even when a round's check comes first, while the wait is on, and sends it none, with what is
still of use then; what is not, the line says it does not get, since its push service asked
to wait past the kickoff it was of use until. Nothing more goes to it at the try its push
service asked at, even for a wait of no time, as a Retry-After of 0 asks. A round's check
once the wait is over sends to it as to any device. The store keeps the time the wait ends,
to the second, as the push service gave it, and not the try, as Claude chose on 2026-12-25
(#295): so the digest watch, `digest --send` and the web app's test hold the device back no
longer than its push service asked, where before they kept to the try, up to 5 minutes
later. So does a 406 with a Retry-After, which Microsoft's push service answers a sender
past its throttle limit, as its page on the answers, written for Windows apps, says, with
the Retry-After to send again after. The other devices are sent to as before. With nothing
sent to a device while it waits, a push service is asked again only once its wait is over,
unless two sends go to the device at once. Then the wait kept last holds, shorter or longer,
as the latest does by the owner's choice of 2026-12-22: the store keeps it alone, and each
watch takes the store's in place of its own as it reads it, this one at each try that reads
the devices; and a 429 that asks for none leaves a later one kept as it is, as the owner
kept on 2026-12-23. So a shorter one the digest watch kept since holds from this watch's
next try, which, for a device that waits, is the try it picked once the wait it knew ends,
unless a round's check or another device's try comes first. For a wait it picked no try for,
as one another sender kept, or its own read back by a watch started again, it tries the
device when the wait ends, rounded up to a whole minute, the time its line names, so no line
names a time before a wait ends, as Claude chose. One that ends in the last minute before
the kickoff it tries as the wait ends, so the device still gets it, and its line names the
minute the wait ends in. Each wait is kept for every week, not by week, and the digest watch
keeps its waits the same way and reads this one's, so a wait either watch was asked for
holds back both, into the next week too. `digest --send` and the web app's Send a test keep
to the waits too, as the owner chose on 2026-12-24 (`push/at_once.py`): they send nothing to
a device while it waits, and keep each wait they are asked for where the watches read
theirs.
HTTP 404 and 410 say that the device's notifications have ended, as when it turned them off.
Any other answer, a 503 or 406 with no Retry-After among them, or none, is tried again. A
device whose address or a key, as the store holds it, cannot be used is taken out of the
store, as one whose notifications have ended is, and the line says so (`push/notify.py`).

The store keeps the alerts that reached a device or are owed to one, the rounds done with
once something of theirs did, what each device is owed until it has it, and, for each
notification that reached a device or is owed to one, the alerts it held, by its tag. So
the watch started again, as every deploy does, sends no device an alert with no game it was
kept as sent, and no round's notification twice, and forgets no device that is owed one,
unless what was sent could not be kept. A round's notification sent anew under the same tag,
as by a watch started again after the store could not keep that the round was done with,
holds every alert the first held that is still found, as the owner chose on 2026-12-22, so
on a phone that had the first it takes no line away. What could not be kept is kept at the
next check that can. The alerts a notification held are kept before what a device is owed
of it, and that before the round and the devices, so a store that fails between them leaves
the watch started again to send a notification twice, not to lose it or a line of it. The
store keeps too how long a device's push service last asked to be sent nothing, so the watch
started again sends it nothing sooner. Both watches read too, once, the waits this watch kept
by week before they were kept for every week, of any week, so either deployed during one
keeps to it. A watch started between a round's tries checks it at once, and one started
while a device is owed something tries at once, between rounds too.
While the store cannot be read, a round due is checked and printed but not sent, since what
was sent before cannot be known, and tried again as when the devices cannot be read.

A device that turns notifications on after the week's alerts with no game went out gets
those still found at the next check, or at the next try of a round while a device is owed
something, to it alone, as the owner chose on 2026-12-22. A try between rounds does not send
them to it. So the store keeps, for the week, each device that was sent the week's alerts
with no game, by a digest of its endpoint: every device that a check's notification of new
ones went to, and each that a catch-up went to. Any other device has not had them, whenever
it was added, and one that turns notifications off and on again has a new endpoint, so it is
another device. One whose push service could not take them, or asked the watch to wait, is
owed them, as above, so a device gets each of the week's alerts with no game once. One added
after the week's last check and its tries gets nothing more that week. An alert with no game
that reached no device, as when none had notifications on, is kept once a device gets it
this way.
"""

import json
import math
import re
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from typing import NamedTuple, Protocol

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
    held_too,
    missed_tag,
    notification,
    notifications,
    resent,
    slates,
    still_found,
)
from sportstools.push.notify import Notification, Sent
from sportstools.push.webpush import Subscription, device_name
from sportstools.services import After, Recorder, keep_looking
from sportstools.sleeper import SleeperError
from sportstools.store import Store, StoreError
from sportstools.weekly import PastWeek

# How long before a round's first kickoff its lineups are checked: time to read the news,
# and to make a change in Sleeper.
DEFAULT_LEAD = timedelta(minutes=60)
# How often the week is read again while there is nothing to check, so a game moved, or a
# new week, is seen.
RECHECK = timedelta(minutes=30)
# How long after a check that failed it is tried again, as every try is while the round has
# yet to kick off.
RETRY = timedelta(minutes=5)
# The seconds in a minute, which a line names a time to.
MINUTE = 60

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


# The week it is and its games. The season that is over while there is no week to watch, and
# None in a week with no games.
ReadWeek = Callable[[], WeekGames | PastWeek | None]
# Every lineup checked, as `sportstools alerts` checks them, for a week at a time.
Check = Callable[[WeekGames, datetime], AlertReport]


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


def nothing_on(over: PastWeek | None) -> str:
    """The line while there is no week to watch: the season that is over, or None in a week
    with no games. It is said once, and the week is read on until there is one."""
    reason = "There are no NFL games this week."
    if over is not None:
        reason = over.reason[:1].upper() + over.reason[1:]
    return f"{reason} The week is read again every {minutes(RECHECK)}."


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
IN = "in"
# A wait, as this watch kept it by week before each was kept for every week (`WAITS`): still
# read, of any week, so either watch started on this version keeps to one asked of the
# version before (`weeks_waits`).
WAIT = "wait"
# What every tag this watch keeps by week begins with, whatever the week.
LINEUP = "lineup-"
# What the tag of each wait a watch keeps begins with, for every week and both watches.
WAITS = "push-wait-"

# A device's name in a tag, as `device_name` makes it.
_DEVICE_NAME = re.compile(r"[0-9a-f]{16}")
# A wait kept by week, as in `lineup-2026-15-wait-3f2a9c41d07e5b68-1797557400`, with what
# follows the kind.
_WEEKS_WAIT = re.compile(rf"{LINEUP}\d+-\d+-{WAIT}-(.*)")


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


def in_tag(season: int, week: int, tag: str, key: Key) -> str:
    """The tag an alert of the week is kept by as one a notification held, once that reached
    a device or is owed to one: a JSON list of the notification's tag and the alert's key, as
    in `lineup-2026-15-in-["lineup-2026-15-1797556500",["1","QB","101","out"]]`. So one sent
    anew under that tag holds it too, if it is still found."""
    return f"{week_tag(season, week)}{IN}-{_json([tag, list(key)])}"


def wait_prefix(name: str) -> str:
    """What the tag of each wait kept for a device begins with, so that a wait is kept in
    place of the one before."""
    return f"{WAITS}{name}-"


def wait_tag(name: str, until: datetime) -> str:
    """The tag a device is kept by once its push service asked a watch to send it nothing
    before a time: its name, then that time, in seconds since 1970, rounded up, as in
    `push-wait-3f2a9c41d07e5b68-1797557400`. It names no week, so it holds into the next, and
    no watch, so the alerts and digest watches each keep to the other's, as `digest --send`
    and the web app's test keep to both's and keep theirs the same way (`push/at_once.py`).
    The store keeps the latest alone."""
    return f"{wait_prefix(name)}{math.ceil(until.timestamp())}"


def read_waits(tags: Iterable[str]) -> dict[str, datetime]:
    """The time before which each device's push service asked to be sent nothing, by the
    device's name, from the tags `wait_tag` makes. A tag that reads as none is left out."""
    waits: dict[str, datetime] = {}
    for tag in tags:
        waiting = device_and_time(tag.removeprefix(WAITS))
        if tag.startswith(WAITS) and waiting is not None:
            waits[waiting[0]] = waiting[1]
    return waits


def weeks_waits(tags: Iterable[str]) -> dict[str, datetime]:
    """The time before which each device's push service asked to be sent nothing, by the
    device's name, as this watch kept it by week before each wait was kept for every week, of
    any week, from tags that begin with `LINEUP`: of two for a device, the later, so that
    nothing goes to it before either ends. No version keeps them now, so a watch reads them
    once. A tag that reads as none is left out."""
    waits: dict[str, datetime] = {}
    for tag in tags:
        matched = _WEEKS_WAIT.fullmatch(tag)
        waiting = None if matched is None else device_and_time(matched[1])
        if waiting is not None:
            name, until = waiting
            waits[name] = max(until, waits.get(name, until))
    return waits


def _kickoff(text: str) -> datetime | None:
    """A time, such as a kickoff, from its tag's seconds since 1970, or None for text that is
    not one."""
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


def _held(text: str) -> tuple[str, Key] | None:
    """A notification's tag and an alert it held, from a tag's JSON after the kind, or None
    for text that is not that."""
    try:
        tag, key = json.loads(text)
    except ValueError, TypeError:
        return None
    found = _key(key)
    if not isinstance(tag, str) or found is None:
        return None
    return tag, found


def device_and_time(text: str) -> tuple[str, datetime] | None:
    """A device, by its name, and a time, as the end of a tag gives them, `<name>-<seconds
    since 1970>`: for a wait, the time before which its push service asked to be sent
    nothing. None for text that is not that."""
    device, _, seconds = text.partition("-")
    until = _kickoff(seconds)
    if not _DEVICE_NAME.fullmatch(device) or until is None:
        return None
    return device, until


@dataclass
class Kept:
    """What the store kept for a week: the kickoffs whose rounds are done with, the alerts
    sent, the devices, by name, that were sent the week's alerts with no game, what devices
    are owed, and the alerts each notification held, by its tag."""

    done: set[datetime] = field(default_factory=set)
    sent: set[Key] = field(default_factory=set)
    had: set[str] = field(default_factory=set)
    owed: list[Owed] = field(default_factory=list)
    held: dict[str, set[Key]] = field(default_factory=dict)


def read_kept(tags: Iterable[str], prefix: str) -> Kept:
    """What the store kept for a week, from its tags, which begin with `prefix`. A tag that
    reads as none of them is left out, as a wait kept by week is: `weeks_waits` reads those,
    of any week."""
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
        elif kind == IN and (held := _held(text)) is not None:
            kept.held.setdefault(held[0], set()).add(held[1])
    return kept


class Write(NamedTuple):
    """A tag to keep in the store, with when it was sent (for a wait, when the push service
    asked for it), or to take out, with None; and, for one to keep, what the tags it is kept
    in place of begin with, if any, and, for a wait, whether a later one kept for the device
    is left as it is, in its place."""

    tag: str
    sent: datetime | None
    instead: str | None = None
    unless_later: bool = False


def flush(store: Store, unkept: list[Write]) -> StoreError | None:
    """Make each write in `unkept` in turn, taking it out of the list once it is made. Why the
    first that could not be made could not, which leaves it and those after it for later, or
    None."""
    while unkept:
        write = unkept[0]
        tag, sent, instead = write.tag, write.sent, write.instead
        try:
            if sent is None:
                store.forget_sent(tag)
            elif not _stays(store, write):
                store.save_sent(tag, sent, replacing=instead)
        except StoreError as error:
            return error
        unkept.pop(0)
    return None


def _stays(store: Store, write: Write) -> bool:
    """Whether the store keeps a wait for the device of the wait `write` keeps that is to
    stay in its place: one its push service asked for after this one, since the latest
    holds, whichever is kept first; or, for a 429 that asks for no time (`unless_later`),
    one that ends later. Read as the write is made, since a watch, `digest --send` or the
    web app's test may have kept one since this one was asked for, and this write may have
    waited for a store that could not keep it. Raises StoreError."""
    asked = read_waits([write.tag])
    if not asked or write.sent is None:
        return False
    kept = {
        tag: at
        for tag, at in store.sent_times(write.instead or write.tag).items()
        if read_waits([tag])
    }
    if _asked_after(kept, asked, write.sent):
        return True
    waits = read_waits(kept)
    return write.unless_later and any(
        waits.get(name, until) > until for name, until in asked.items()
    )


def _asked_after(
    kept: Mapping[str, datetime], asked: Mapping[str, datetime], sent: datetime
) -> bool:
    """Whether a wait in `kept`, by its tag with when its push service asked for it, is for a
    device in `asked` and was asked for after `sent`, to the second, as the store keeps it."""
    second = int(sent.timestamp())
    return any(
        name in asked and int(at.timestamp()) > second
        for tag, at in kept.items()
        for name in read_waits([tag])
    )


def known_waits(
    by_week: Mapping[str, datetime], tags: Mapping[str, datetime], unkept: Iterable[Write]
) -> dict[str, datetime]:
    """The time before which each device's push service asked either watch, `digest --send`
    or the web app's test to send it nothing, by the device's name, as a watch knows it: the
    wait the store keeps for the device, from `tags`, by its tag with when it was asked for,
    which is the one asked for last, shorter or longer, with each wait in `unkept`, which
    this watch has yet to keep, as the store will keep it (`flush`): in place of that one,
    unless that one was asked for later, or this one leaves a later one as it is. Of that and
    one kept by week before (`by_week`), the later holds. So both watches know the waits the
    store keeps, as a watch started again does."""
    kept = read_waits(tags)
    for write in unkept:
        asked = read_waits([write.tag]) if write.sent is not None else {}
        if write.sent is not None and _asked_after(tags, asked, write.sent):
            continue
        for name, until in asked.items():
            kept[name] = max(until, kept.get(name, until)) if write.unless_later else until
    waits = dict(by_week)
    for name, until in kept.items():
        waits[name] = max(until, waits.get(name, until))
    return waits


def whole(moment: datetime) -> datetime:
    """A time rounded up to a whole second, as the store keeps it. Each time a watch keeps
    for a device, and each try it counts from one, is whole, so the time it keeps in memory
    is the one it reads back from the store: with the clock's parts of a second, a device
    would be held back again at the try its wait ends, until a second later."""
    return datetime.fromtimestamp(math.ceil(moment.timestamp()), moment.tzinfo)


def ready_after(now: datetime, late: timedelta, wait: timedelta | None) -> datetime:
    """When a device whose push service asked the watch to wait at a try at `now` may be sent
    a copy: at the first try, RETRY apart from `now`, that is no sooner than `wait`, counted
    from `late` after `now`, when the send was over, and at the next try when it asked for no
    time. Rounded up to a whole second (`whole`), as the next try is. Counted in UTC, as
    `wait_end` is."""
    tries = max(math.ceil((late + (wait or timedelta(0))) / RETRY), 1)
    return whole(now.astimezone(UTC) + tries * RETRY)


def minute_up(moment: datetime) -> datetime:
    """A time rounded up to a whole minute. `when` names a time with no seconds, so a wait
    that ends at 11:10:30 would be named as 11:10, before it ends: rounded up, it is named as
    11:11, and a watch that sends to the device then sends at the time it named, as Claude
    chose."""
    minutes = -(-math.ceil(moment.timestamp()) // MINUTE)
    return datetime.fromtimestamp(minutes * MINUTE, moment.tzinfo)


def ready_at(until: datetime, before: datetime) -> datetime:
    """When a device whose push service asked to be sent nothing before `until`, a wait a
    watch picked no try for, is tried for what is of use until `before`: once the wait ends,
    rounded up to a whole minute (`minute_up`), the time a line names, as Claude chose. When
    that minute is not before `before`, though the wait ends sooner, as one that ends in the
    last minute before a kickoff, it is tried as the wait ends, so the device still gets it
    before the kickoff, and a line names the minute the wait ends in."""
    ready = minute_up(until)
    return until if until < before <= ready else ready


def wait_end(now: datetime, late: timedelta, wait: timedelta | None) -> datetime:
    """When the wait a push service asked for at a try at `now` ends, as a watch keeps it for
    the device: `wait` on from `late` after `now`, when the send was over, rounded up to a
    whole second (`whole`), as the store keeps it. So `digest --send`, the web app's test and
    the other watch keep to the wait the push service asked for, and not to the try this
    watch sends the device a copy at (`ready_after`), as Claude chose. A 429 that asks for no
    time asks for no wait of its own, and leaves one that ends at the next try, as before.
    Counted in UTC: a time in a zone moves by the clock's hands alone, so a wait over a clock
    change would end an hour out."""
    if wait is None:
        return ready_after(now, late, wait)
    return whole(now.astimezone(UTC) + late + wait)


@dataclass(frozen=True)
class _Try:
    """A try: the round it is before, the week's rounds, the time now, and whether it is a
    try for what devices are owed `alone`, between rounds, which sends none of the round's
    own notifications and catches up no device turned on since."""

    slate: Slate
    rounds: tuple[Slate, ...]
    now: datetime
    alone: bool = False

    @property
    def last(self) -> datetime:
        """The week's last kickoff, until which an alert with no game is of use."""
        return self.rounds[-1].last

    @property
    def soon(self) -> datetime:
        """When the next try is: RETRY from now, rounded up to a whole second (`whole`), as
        the wait a 429 that asks for no time leaves is."""
        return whole(self.now + RETRY)

    @property
    def another(self) -> bool:
        """Whether another try of the round fits before its kickoff."""
        return self.soon < self.slate.first


class _Next(NamedTuple):
    """The try to make next: the round it is before, when, and whether it is for what
    devices are owed alone, between rounds."""

    slate: Slate
    moment: datetime
    alone: bool = False


@dataclass(frozen=True)
class _Shown:
    """What to print of a notification of a try: what it is, and what came of sending it, or
    "" when it went to no device, since each it was for was held back; and, said once the try
    is over, when every wait its push services asked for is known, what comes of it for the
    devices that are owed it, how many devices it is not sent again, since their push
    services refused it, and what comes of it for those it was held back from, since their
    push services had asked the watch to wait."""

    text: str
    sent: str
    owing: Sequence[Owed] = ()
    refused: int = 0
    held: Sequence[Owed] = ()


@dataclass
class _Sends:
    """What a try's notifications came to."""

    # Every alert the try's check found, by key.
    found: frozenset[Key] = frozenset()
    # What to print of each.
    shown: list[_Shown] = field(default_factory=list)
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
    # What a notification of this try owed devices anew, which it does not send them again,
    # and what they were owed that it did not send, since their push services asked the
    # watch to wait.
    owing: list[Owed] = field(default_factory=list)
    waiting: list[Owed] = field(default_factory=list)
    # The endpoints of the devices that had turned notifications off, which this try sends
    # nothing more.
    gone: set[str] = field(default_factory=set)


class AlertWatch:
    """Checks the lineups before each round of kickoffs, and sends what needs fixing.

    `store` keeps what was sent, and None keeps it in memory alone. `clock`, `sleep` and
    `say` are the time now, a pause of some seconds, and where its lines go: the command
    line passes the real ones, and tests their stand-ins. `after` is done after each look, as
    keeping when it was and checking the services beside this one, and `record` keeps that the
    lineups are being checked, so that a watch started again knows it died in a check
    (`services.py`).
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
        after: After | None = None,
        record: Recorder | None = None,
    ) -> None:
        self._read_week = read_week
        self._check_lineups = check
        self._send = send
        self._store = store
        self._lead = lead
        self._clock = clock
        self._sleep = sleep
        self._say = say
        self._after = after
        self._record = record
        # Whether the last look went without a problem, and whether the last check had one:
        # the lineups or the devices could not be read, what was sent not kept, or the watch
        # died in it. That stands until a check goes well or none is left to make, so the
        # looks that only wait for the next check do not hide it. A push service that does not
        # take a notification is no problem of the watch's.
        self.well = True
        self._check_failed = record is not None and record.died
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
        # The alerts each notification that reached a device or is owed to one held, by its
        # tag, so that one sent anew under that tag holds them too.
        self._contents: dict[str, set[Key]] = {}
        # The devices, by name, whose push services asked either watch, `digest --send` or
        # the web app's test to send them nothing before a time, and that time, which a new
        # week keeps; and those this watch kept by week before, read once, since no version
        # keeps them now.
        self._waits: dict[str, datetime] = {}
        self._by_week: dict[str, datetime] | None = None
        # For each device, by name, whose push service asked this watch to wait, when that
        # wait ends and the try it is tried at (`ready_after`), counted from the try that was
        # asked: so a round's check in between, while the wait is on, does not put it off.
        self._tries: dict[str, tuple[datetime, datetime]] = {}
        # The devices, by name, whose push services asked this watch to wait at this try, so
        # nothing more goes to them at it, even for a wait of no time, which ends as the push
        # service answered: as it is kept to the second, rounded up, a real clock would hold
        # the device back the rest of the try, and one in the same second as the try would
        # not.
        self._asked_now: set[str] = set()
        # The alerts with no game sent that reached no device, as when none had notifications
        # on, which the store does not keep: one that the catch-up gets to a device is kept
        # then.
        self._unreached: set[Key] = set()
        # Whether what the store kept of the week is still to be read, and what could not be
        # kept yet, in order: a tag to keep, with when it was sent, or to take out, with None.
        self._unread = False
        self._unkept: list[Write] = []
        # When each round, by its first kickoff, is tried next, after a try of its own; and
        # when the last try was, from which what devices are owed is tried next, or None
        # before the week's first try, as in a watch started again.
        self._retry_at: dict[datetime, datetime] = {}
        self._tried_at: datetime | None = None
        self._announced: str | None = None

    def run(self) -> None:
        """Watch until stopped, which Ctrl+C does."""
        self._say(
            f"Watching the lineups. Each round of kickoffs is checked {minutes(self._lead)} "
            "before it, and what needs fixing is sent to each device with notifications "
            "turned on. Stop with Ctrl+C."
        )
        keep_looking(self, self._sleep, self._after)

    def step(self) -> timedelta:
        """Check whatever round is due now, and say how long to wait before looking again."""
        now = self._clock()
        self.well = False
        try:
            games = self._read_week()
        except FAILURES as error:
            self._tell(
                f"The week's games cannot be read now ({why(error)}), so they are read again "
                f"in {minutes(RETRY)}."
            )
            return RETRY
        if games is None or isinstance(games, PastWeek):
            self._check_failed, self.well = False, True
            self._tell(nothing_on(games))
            return RECHECK
        unread = self._start(games)
        rounds = slates(games.schedule, games.season, games.week, self._lead)
        found = self._next_try(rounds, now)
        if found is not None and found.moment <= now:
            self._check_failed = unread is not None
            if self._record is not None:
                self._record.trying()
            self._check(games, _Try(found.slate, tuple(rounds), now, found.alone), unread)
            self.well = not self._check_failed
            self._announced = None
            return timedelta(0)
        if found is None:
            self._check_failed = False
        self.well = unread is None and not self._check_failed
        if unread is not None and found is not None:
            # With no round left to check, what was sent is of no use, so the week's line
            # below is said instead, and the store read again with the week.
            moment = found.moment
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
        slate, moment, _ = found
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
            self._contents = {}
            self._unreached = set()
            self._retry_at.clear()
            self._tried_at = None
            self._unread = self._store is not None
            # What could not be kept of the last week is of no use to a watch started again
            # in this one, but for a wait, which holds into it, as `_waits` does.
            self._unkept = [write for write in self._unkept if write.tag.startswith(WAITS)]
        if not self._unread or self._store is None:
            return None
        prefix = week_tag(games.season, games.week)
        try:
            kept = read_kept(self._store.sent_tags(prefix), prefix)
            # So the line of a try that cannot read the lineups says when each is tried. Each
            # try that reads the devices reads the waits again, for the digest watch's.
            self._read_waits(self._store)
        except StoreError as error:
            return error
        self._done |= kept.done
        self._sent |= kept.sent
        self._had |= kept.had
        # Nothing is owed before now: while the store is unread, nothing is sent.
        self._owed += kept.owed
        for tag, keys in kept.held.items():
            self._contents.setdefault(tag, set()).update(keys)
        self._unread = False
        return None

    def _read_waits(self, store: Store) -> None:
        """Know the waits the store keeps, the digest watch's among them, and, once read,
        those this watch kept by week before (`weeks_waits`), with those it has yet to keep
        (`known_waits`). Raises StoreError."""
        if self._by_week is None:
            self._by_week = weeks_waits(store.sent_tags(LINEUP))
        self._waits = known_waits(self._by_week, store.sent_times(WAITS), self._unkept)

    def _next_try(self, rounds: Sequence[Slate], now: datetime) -> _Next | None:
        """The try to make next, and when: the next check of a round (`_next_check`), or,
        while a device is owed a notification still of use and that comes sooner, a try for
        it. That is a try of the round done with that has yet to kick off, as after its
        check, since what a device is owed of alerts with a game is of that round; or, with
        none, a try for what devices are owed alone, between rounds, before the kickoffs
        still to come of the next round. None when no try of the week is left."""
        owed = self._owed_next(now)
        check = self._next_check(rounds, now)
        if check is not None and (owed is None or check.moment <= owed):
            return check
        if owed is None:
            return None
        after = max(owed, now)
        for slate in rounds:
            if slate.first > after and self._finished(slate):
                return _Next(slate, owed)
        for slate in rounds:
            ahead = tuple(kickoff for kickoff in slate.kickoffs if kickoff > after)
            if ahead:
                return _Next(Slate(ahead), owed, alone=True)
        return None

    def _next_check(self, rounds: Sequence[Slate], now: datetime) -> _Next | None:
        """The first round yet to kick off that is not done with, at its check or its next
        try, while that is before its first kickoff. None when no round is left to check."""
        for slate in rounds:
            if slate.first <= now or self._finished(slate):
                continue
            moment = self._check_at(slate)
            if moment < slate.first:
                return _Next(slate, moment)
        return None

    def _owed_next(self, now: datetime) -> datetime | None:
        """When what devices are owed is tried next: at the first time one may be sent what it
        is owed while it is of use, after the last try (`_ready`), or now if that has passed;
        or, in a watch started again, which has made no try, at once, as it checks a round
        between its tries. None when no device is owed anything it may still be sent."""
        if self._tried_at is None:
            return now if any(owed.until > now for owed in self._owed) else None
        last = self._tried_at
        ready = [(max(now, self._ready(owed, last)), owed.until) for owed in self._owed]
        return min((moment for moment, until in ready if moment < until), default=None)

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
            self._unkept += [Write(alert_tag(season, week, key), at.now) for key in sends.kept]
            if self._finished(at.slate):
                self._unkept += [
                    Write(round_tag(season, week, kickoff), at.now) for kickoff in at.slate.kickoffs
                ]
        # Before the devices, so that a store that fails between them leaves a device to be
        # caught up again, under the same tag, not these alerts to go to every device again
        # after a restart. The alerts each notification held, and then what devices are owed,
        # were held as each send came back, before all of these, so a store that fails before
        # the round or a device is kept leaves a watch started again to send a notification
        # twice, with every alert it held, not to lose it or a line of it.
        self._unkept += [Write(alert_tag(season, week, key), at.now) for key in sends.first]
        self._unkept += [Write(device_tag(season, week, name), at.now) for name in sorted(devices)]
        anything = len(self._unkept) > held
        error = flush(self._store, self._unkept)
        if error is None:
            return ""
        self._check_failed = True
        # With nothing of this check's held, what is held is all an earlier's.
        what = "What was sent" if anything else "What earlier checks sent"
        return (
            f"{what} cannot be kept ({why(error)}), so the watch started again may send it again."
        )

    def _hold(
        self,
        tag: str,
        sent: datetime | None,
        instead: str | None = None,
        *,
        unless_later: bool = False,
    ) -> None:
        """Hold a tag to keep, with when it was sent, in place of those that begin with
        `instead`, if any, unless, for a wait, one of those is later, or to take out, with
        None, until the next keeping. A watch with no store keeps nothing."""
        if self._store is not None:
            self._unkept.append(Write(tag, sent, instead, unless_later))

    def _owe(  # noqa: PLR0913 - the devices of each kind, each named
        self,
        sends: _Sends,
        batch: Batch,
        at: _Try,
        reached: Sequence[str],
        *,
        failed: Sequence[str],
        held: Sequence[str],
    ) -> tuple[list[Owed], list[Owed]]:
        """After a notification went to devices, by name, before the round now tried: those
        it `reached`, those in `failed`, whose push services could not take it, and those it
        was `held` back from, since their push services had asked the watch to wait, are owed
        no more what they were owed before of which it holds every alert still found, so no
        copy brings them an alert twice, or one older than this one. One sent anew under a
        tag holds every alert still found that one before under it held (`_carry`), so it
        settles what a device was owed under that tag. Those in `failed` and `held` are owed
        this one. What each of the two are now owed, which this try does not send them."""
        keys = [item.key for item in batch.alerts]
        for owed in [owed for owed in self._owed if owed.device in {*reached, *failed, *held}]:
            if all(key in keys or key not in sends.found for key in owed.keys):
                self._pay(owed)
        tag = batch.notification.tag
        owing = [self._add(name, tag, at, batch.until, keys) for name in failed]
        waiting = [self._add(name, tag, at, batch.until, keys) for name in held]
        sends.owing += [*owing, *waiting]
        return owing, waiting

    def _contain(self, batch: Batch, at: _Try) -> None:
        """Keep the alerts of a notification that reached a device or is owed to one, by its
        tag, so that one sent anew under that tag holds them too. They are held to keep
        before what a device is owed of it, so the store keeps no alert owed under a tag that
        it does not keep the tag held."""
        tag = batch.notification.tag
        held = self._contents.setdefault(tag, set())
        for key in dict.fromkeys(item.key for item in batch.alerts):
            if key not in held:
                held.add(key)
                self._hold(in_tag(*self._week, tag, key), at.now)

    def _carry(self, report: AlertReport, at: _Try, batch: Batch) -> Batch:
        """A round's notification, with the alerts still found that one sent before under its
        tag held, as the owner chose on 2026-12-22: so on a phone that had that one, it takes
        its place with every line it had. As when a watch started again after the store could
        not keep that the round was done with sends the round anew, without the alerts kept
        as sent."""
        held: Collection[Key] = self._contents.get(batch.notification.tag, frozenset())
        alerts = held_too(report, batch.alerts, held)
        if len(alerts) == len(batch.alerts):
            return batch
        until = batch.until
        return Batch(tuple(alerts), notification(report, at.slate, alerts, until), until)

    def _note_waits(self, sent: Sent, devices: Sequence[Subscription] | None, at: _Try) -> None:
        """Note when the wait ends that the push service of each device in `devices` asked the
        watch for (`wait_end`), so that nothing more goes to it at this try, nor before the
        first try once it ends (`_ready`), and hold the wait to keep, so a watch started
        again, and the digest watch, send it nothing sooner, and `digest --send` and the web
        app's test hold it back no longer than its push service asked. The latest wait holds,
        in place of the one before, as the owner chose on 2026-12-22, but a 429 that asks for
        no time asks for no wait of its own, so it leaves a later one kept as it is, as the
        owner kept on 2026-12-23. With nothing sent to a device while it waits, the one before
        can only be one the digest watch, or `digest --send` or the web app's test, was asked
        for while this send was on its way, so the store is read for it as the wait is
        kept."""
        waits = dict(sent.busy)
        late = self._clock() - at.now
        for device in devices or ():
            if device.endpoint not in waits:
                continue
            wait = waits[device.endpoint]
            name = device_name(device.endpoint)
            until = wait_end(at.now, late, wait)
            self._tries[name] = (until, ready_after(at.now, late, wait))
            self._asked_now.add(name)
            if self._waits.get(name) == until:
                continue
            self._waits[name] = until
            # Kept as asked for once the send was over, so the store knows which wait came last.
            self._hold(
                wait_tag(name, until), at.now + late, wait_prefix(name), unless_later=wait is None
            )

    def _held_off(self, name: str, at: _Try) -> bool:
        """Whether a device's push service asked either watch, `digest --send` or the web
        app's test to send it nothing before a time still to come, or asked this watch to
        wait at this try (`_asked_now`), which sends it nothing more."""
        return name in self._asked_now or self._waits.get(name, at.now) > at.now

    def _held_back(self, devices: Sequence[Subscription] | None, at: _Try) -> list[str]:
        """The devices in `devices`, by name, in order, that a notification of this try is
        held back from, since their push services asked to be sent nothing before a time
        still to come (`_held_off`), as the owner chose on 2026-12-23. None for `devices`, as
        with no store, names none."""
        names = [device_name(device.endpoint) for device in devices or ()]
        return [name for name in names if self._held_off(name, at)]

    def _kept_back(self, held: Iterable[Owed], at: _Try) -> str:
        """What comes of a notification of this try for each device in `held`, which it was
        held back from, since its push service asked to wait: the time it is tried once its
        wait ends (`_ready`), while it is of use, or else that it does not get it, since its
        push service asked to wait past the kickoff the line names or the week's last. That
        its push service asked for the time, only when it did (`_asked`). A sentence for each
        way, with how many devices it is."""
        zone = at.now.tzinfo
        devices: dict[tuple[bool, str], set[str]] = {}
        for item in held:
            tried, end = self._next(item, at)
            if tried:
                ready = self._ready(item, at.now)
                asked = ", as {its} asked" if self._asked(item, at) else ""
                end = f" until {when(ready, zone)}{asked}"
            devices.setdefault((tried, end), set()).add(item.device)
        return " ".join(held_back(way, len(names)) for way, names in devices.items())

    def _ready(self, owed: Owed, now: datetime) -> datetime:
        """When what a device is owed may be tried next, after a try at `now`: RETRY on, as
        the next try is (`_Try.soon`), or, when its push service asked either watch, `digest
        --send` or the web app's test to wait past `now`, once the wait ends, sooner or later,
        so a round's check in between, which sends it nothing, does not put it off. For a wait
        this watch was asked for, that is at the first try no sooner than the end, counted
        from the try that was asked (`_tries`), as the owner chose on 2026-12-22 that a copy is
        tried at the next try. For one the store keeps in its place since, from the digest
        watch, `digest --send` or the web app's test, or one a watch started again reads
        back, it is at the end, rounded up to a whole minute, so the line names the time it is
        tried, never before the wait ends, or as the wait ends, when it ends in the last
        minute before `owed` is of no more use (`ready_at`), as Claude chose."""
        wait = self._waits.get(owed.device, now)
        if wait <= now:
            return whole(now + RETRY)
        noted = self._tries.get(owed.device)
        if noted is not None and noted[0] == wait:
            return noted[1]
        return ready_at(wait, owed.until)

    def _tried_next(self, owed: Owed, at: _Try) -> datetime:
        """When what a device is owed is tried next, after this try: once the wait its push
        service asked for ends (`_ready`), if that is past now, or else at the next try, which
        is RETRY on, or sooner when a round's check, or another device's try, comes first.
        After `_wrap_up` has set when the round is tried next and when this try was."""
        if self._held_off(owed.device, at):
            return self._ready(owed, at.now)
        upcoming = self._next_try(at.rounds, at.now)
        return at.soon if upcoming is None else min(upcoming.moment, at.soon)

    def _next(self, owed: Owed, at: _Try) -> tuple[bool, str]:
        """What comes of a notification a device is owed, which it did not get at this try:
        whether it is tried again, and when or why not, as the end of a sentence with `{its}`
        for whose push service. It is tried again at the next try, or, when its push service
        asked to wait past this try, once the wait ends (`_tried_next`), while it is of use:
        one of alerts with a game until its round's first kickoff, which a try of the round
        names, and one with no game, as the catch-up, until the week's last kickoff, between
        rounds too. Otherwise the device does not get it, before the kickoff the line
        names, or, when that is not the week's last, before the week's last: since its push
        service asked to wait past it, when it asked for a time (`_asked`)."""
        zone = at.now.tzinfo
        ready = self._tried_next(owed, at)
        asked = self._asked(owed, at)
        if ready == at.soon < owed.until:
            return True, f" in {minutes(RETRY)}"
        if ready < owed.until:
            return True, f" at {when(ready, zone)}{', as {its} asked' if asked else ''}"
        past = "this kickoff" if owed.until <= at.slate.first else "the week's last kickoff"
        if asked:
            return False, f", since {{its}} asked to wait past {past}"
        return False, f" before {past}"

    def _asked(self, owed: Owed, at: _Try) -> bool:
        """Whether the device's push service asked for the time it is tried next, as the line
        may say: it asked the watch to wait, and the wait ends after the next try, as it is
        kept, not as the time it is tried is rounded up. One that a 429 asked for no time of
        ends by then, at the next try after the one that got it, as the watch chose; one with
        a time may too, and its line then names the time alone."""
        return self._waits.get(owed.device, at.now) > at.soon

    def _fates(self, owed: Iterable[Owed], at: _Try, *, waiting: bool = False) -> str:
        """What comes of the notifications in `owed` for their devices, which did not get them
        at this try: a sentence for each way, with how many devices it is. `waiting` for
        those the line shows nothing of, as when the lineups cannot be read, which it names
        as what the devices are owed: in one sentence, part by part, when a device is owed
        notifications that fare differently, so that it reads as one device."""
        devices: dict[tuple[bool, str], set[str]] = {}
        for item in owed:
            devices.setdefault(self._next(item, at), set()).add(item.device)
        everyone = {name for names in devices.values() for name in names}
        if waiting and sum(len(names) for names in devices.values()) > len(everyone):
            parts = [_part(way, len(names)) for way, names in devices.items()]
            listed = ", ".join(parts[:-1])
            return f"Of what {_owing(len(everyone))} owed, {listed}, and {parts[-1]}."
        return " ".join(fate(way, len(names), waiting=waiting) for way, names in devices.items())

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

    def _done_with(self, at: _Try) -> bool:
        """Whether the round's own notifications are not sent at this try: it is one for what
        devices are owed alone, or the round is done with."""
        return at.alone or self._finished(at.slate)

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
        self._asked_now.clear()
        for spent in [owed for owed in self._owed if owed.until <= at.now]:
            self._pay(spent)
        # What devices were owed before this try, and how much was held to keep.
        owed = list(self._owed)
        held = len(self._unkept)
        try:
            report = self._check_lineups(games, at.now)
        except FAILURES as error:
            self._check_failed = True
            later = "" if self._done_with(at) else self._later(at)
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
            if self._done_with(at)
            else [
                self._carry(report, at, batch)
                for batch in notifications(
                    report, at.slate, at.last, due(report, at.slate, self._sent)
                )
            ]
        )
        devices = self._devices(unread, sends) if batches or missed or owed else None
        # Between rounds, a device that has not had the alerts with no game waits for the next
        # check, or a try of a round.
        new = [
            device
            for device in devices or []
            if not at.alone and device_name(device.endpoint) not in self._had
        ]
        last_try = not at.another
        self._send_each(batches, sends, devices, at, last_try=last_try)
        later = "" if at.alone else self._tried(at, sends.unsent, last_try=last_try)
        if devices is not None:
            self._catch_up(sends, report, missed, new, at)
        # What devices were owed before this try.
        self._resend(sends, report, owed, devices, at)
        gone = self._forget_gone(sends)
        notes = self._wrap_up(at, [item for item in sends.waiting if item.device not in gone])
        unseen = self._unseen(sends, missed, at)
        fresh = sends.targets - self._had
        self._had |= fresh
        kept = self._keep(games, at, sends, fresh, held)
        # Said now, when every wait a push service asked for at this try is known.
        shown = [
            "\n".join(
                [
                    item.text,
                    _joined(
                        item.sent,
                        self._fates([owed for owed in item.owing if owed.device not in gone], at),
                        refusal(item.refused),
                        self._kept_back(item.held, at),
                    ),
                ]
            )
            for item in sends.shown
        ] or ["nothing to send."]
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

    def _forget_gone(self, sends: _Sends) -> set[str]:
        """Pay what the devices that a notification of this try found to have turned
        notifications off are owed, as what an earlier one of the try could not get to them,
        since they get nothing more. Those devices, by name, so no line says it is tried
        again."""
        gone = {device_name(endpoint) for endpoint in sends.gone}
        for owed in [owed for owed in self._owed if owed.device in gone]:
            self._pay(owed)
        return gone

    def _devices(self, unread: StoreError | None, sends: _Sends) -> list[Subscription] | None:
        """The devices with notifications turned on, read once for the try, so that each of
        its notifications goes to the same ones, with the waits the store keeps, the digest
        watch's among them (`_read_waits`). None with no store, which leaves the sender to say
        why nothing goes, or when nothing can be sent, with what each notification says of it
        in `sends`: while what was sent before cannot be read, or the devices, or the waits,
        without which what each device may be sent cannot be known."""
        if unread is not None:
            sends.blocked = Sent(
                f"Not sent: what was sent before cannot be read now ({why(unread)}).", again=True
            )
            return None
        if self._store is None:
            return None
        try:
            devices = self._store.devices()
            self._read_waits(self._store)
        except StoreError as error:
            self._check_failed = True
            sends.unreadable = error
            sends.blocked = Sent(
                f"Not sent: the devices cannot be read ({why(error)}).", again=True
            )
            return None
        return devices

    def _tried(self, at: _Try, unsent: Sequence[Batch], *, last_try: bool) -> str:
        """Make the round done with once each of its notifications went. What to say of the
        next try, or ""."""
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
        service could not take one is owed it, and one whose push service refused it for
        good is not. One whose push service asked the watch to wait, at this try or before,
        is sent none before then, and is owed each. After one that could not be sent, and
        that no device is owed, as when the devices cannot be read, the rest wait for the
        next try, so that what is sent at every try is not sent twice; on the round's last
        try, with no next one, they go anyway. A device that turned notifications off is sent
        none after the one that found it so."""
        for batch in batches:
            shown = f"{batch.notification.title}\n{batch.notification.body}"
            if sends.unsent and not last_try:
                sends.shown.append(
                    _Shown(shown, "Not sent, since the notification before it was not.")
                )
                sends.unsent.append(batch)
                continue
            on = None if devices is None else _on(devices, sends.gone)
            held = self._held_back(on, at)
            ready = None if on is None else [d for d in on if device_name(d.endpoint) not in held]
            # Held back from every device it was for, it is sent to none.
            sent = self._deliver(batch, sends, ready) if ready or not held else Sent("")
            failed = _named(sent.failed, devices)
            if sent.again and not failed:
                sends.shown.append(_Shown(shown, sent.text))
                sends.unsent.append(batch)
                continue
            keys = [item.key for item in batch.alerts]
            gameless = [item.key for item in batch.alerts if item.kickoff is None]
            self._sent.update(keys)
            if sent.reached or failed or held:
                sends.kept.extend(keys)
                self._contain(batch, at)
            else:
                # Sent once, an alert with no game is not sent again by a round that week,
                # so it stays here until a catch-up gets it to a device.
                self._unreached.update(gameless)
            reached = _named(sent.endpoints, devices)
            refused = _named(sent.refused, devices)
            if gameless:
                sends.targets.update([*reached, *failed, *refused, *held])
            self._note_waits(sent, devices, at)
            owing, waiting = self._owe(sends, batch, at, reached, failed=failed, held=held)
            sends.shown.append(_Shown(shown, sent.text, owing, len(refused), waiting))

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
        them, as is one whose push service asked the watch to wait, which is sent nothing
        before then. Sent anew, it holds every alert still found that the one before held, so
        on a phone that had that one it takes no line away."""
        new = _on(new, sends.gone)
        if not missed or not new:
            return
        held = self._held_back(new, at)
        ready = [device for device in new if device_name(device.endpoint) not in held]
        contents: Collection[Key] = self._contents.get(missed_tag(*self._week), frozenset())
        batch = catch_up(report, held_too(report, missed, contents), at.last)
        sent = self._deliver(batch, sends, ready) if ready else Sent("")
        failed = _missed_by(sent, ready)
        reached = _named(sent.endpoints, ready)
        refused = _named(sent.refused, ready)
        sends.targets.update([*reached, *failed, *refused, *held])
        if sent.reached or failed or held:
            first = [item.key for item in missed if item.key in self._unreached]
            sends.first.extend(first)
            self._unreached.difference_update(first)
            self._contain(batch, at)
        self._note_waits(sent, ready, at)
        owing, waiting = self._owe(sends, batch, at, reached, failed=failed, held=held)
        note = batch.notification
        lead = _for_whom(len(new), first=not sends.shown)
        text = f"{lead}\n{note.title}\n{note.body}"
        sends.shown.append(_Shown(text, sent.text, owing, len(refused), waiting))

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
        notifications off, nor one whose alerts are all fixed. One whose push service asked
        either watch, `digest --send` or the web app's test to wait, or took no more for now,
        at this try or before, is sent nothing before then, and owed it still. While the
        devices cannot be read, `devices` is None, and each is printed as not sent, and owed
        still."""
        if devices is None and sends.blocked is None:
            # With no store, no device is owed anything.
            return
        reachable = {device_name(device.endpoint): device for device in devices or ()}
        alike: dict[Owed, list[Owed]] = {}
        # Leaving out what a notification of this try got to a device, or owes it anew.
        for item in [item for item in owed if item in self._owed and item not in sends.owing]:
            known = devices is None or item.device in reachable
            if not (known and still_found(report, item.keys)):
                self._pay(item)
            else:
                alike.setdefault(replace(item, device=""), []).append(item)
        for owing in alike.values():
            # Not to a device that a notification of this try, or a copy before this one,
            # found to have turned notifications off, nor yet to one whose push service asked
            # the watch to wait, as one of them may have.
            ready: list[Owed] = []
            for item in owing:
                if devices is not None and reachable[item.device].endpoint in sends.gone:
                    self._pay(item)
                elif self._held_off(item.device, at):
                    sends.waiting.append(item)
                else:
                    ready.append(item)
            if ready:
                to = None if devices is None else [reachable[item.device] for item in ready]
                self._send_again(sends, report, ready, at, to)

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
        is owed it no more, nor is one whose push service refused it for good."""
        what = owing[0]
        # The round it was first sent before, which a notification of alerts with a game,
        # owed only until its kickoff, is the try's.
        slate = next((item for item in at.rounds if item.first == what.first), Slate((what.first,)))
        batch = resent(report, slate, still_found(report, what.keys), what.until, what.tag)
        # While the devices cannot be read, this says why, and sends nothing.
        sent = self._deliver(batch, sends, to or [])
        failed = [item.device for item in owing] if to is None else _missed_by(sent, to)
        refused = _named(sent.refused, to)
        self._note_waits(sent, to, at)
        unpaid = [item for item in owing if item.device in failed]
        for item in owing:
            if item not in unpaid:
                self._pay(item)
        note = batch.notification
        lead = again_for(len(owing), first=not sends.shown)
        text = f"{lead}\n{note.title}\n{note.body}"
        sends.shown.append(_Shown(text, sent.text, unpaid, len(refused)))

    def _unseen(self, sends: _Sends, missed: Sequence[Due], at: _Try) -> str:
        """While the devices cannot be read and a device that has not had the alerts with no
        game found earlier this week may be sent them alone, at a try that is not between
        rounds: why, unless a notification's line said so, and when it gets them."""
        error = sends.unreadable
        if error is None or not missed or at.alone:
            return ""
        waits = self._then(at, f"a device that has not had {FOUND_EARLIER}")
        if sends.said:
            return waits[0].upper() + waits[1:]
        return f"The devices cannot be read now ({why(error)}), so {waits}"

    def _wrap_up(self, at: _Try, untried: Sequence[Owed]) -> str:
        """Set when the round is tried next, if before its kickoff: in RETRY, while it is not
        done with; and when this try was, from which what devices are owed is tried next
        (`_owed_next`), between rounds too. A device is owed no more what no try is left for
        while it is of use: one of alerts with a game past its round's first kickoff, and
        one with no game past the week's last. What to say of `untried`, what devices were
        owed that this try did not send, as when the lineups cannot be read, unless the line
        says already that the round, and with it what they are owed, is tried again in
        RETRY."""
        slate = at.slate
        again = not self._done_with(at) and at.another
        if not at.alone:
            self._retry_at[slate.first] = at.soon if again else slate.first
        self._tried_at = at.now
        said = self._fates(
            [item for item in untried if not (again and self._tried_next(item, at) == at.soon)],
            at,
            waiting=True,
        )
        for owed in list(self._owed):
            if self._tried_next(owed, at) >= owed.until:
                self._pay(owed)
        return said

    def _then(self, at: _Try, device: str) -> str:
        """A sentence on when `device`, which has not had the alerts with no game found
        earlier this week, gets them: at the next check, a round's or a try of the round done
        with for what devices are owed, but not one between rounds, or, with no check left
        this week, not at all. After `_wrap_up`, which sets when the round, and what devices
        are owed, are tried next."""
        upcoming = self._next_try(at.rounds, at.now)
        if self._next_check(at.rounds, at.now) is not None or (
            upcoming is not None and not upcoming.alone
        ):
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
            self._check_failed = True
            return Sent(f"Not sent: the devices cannot be read ({why(error)}).", again=True)
        sends.gone.update(sent.gone)
        return sent

    def _later(self, at: _Try) -> str:
        """Say whether a round whose try failed is tried again, as it is while another try
        fits before its kickoff, or give it up."""
        if at.another:
            return f"Tried again in {minutes(RETRY)}."
        self._done.update(at.slate.kickoffs)
        return "Not tried again before this kickoff."


def _named(endpoints: Collection[str], devices: Sequence[Subscription] | None) -> list[str]:
    """The devices in `devices` whose endpoints are in `endpoints`, by name, in order. None
    for `devices`, as with no store, names none."""
    return [
        device_name(device.endpoint) for device in devices or [] if device.endpoint in endpoints
    ]


def _on(devices: Sequence[Subscription], gone: Collection[str]) -> list[Subscription]:
    """The devices in `devices` but those in `gone`, by endpoint, which had turned
    notifications off or cannot be sent to."""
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


def fate(way: tuple[bool, str], devices: int, *, waiting: bool = False) -> str:
    """A sentence on what comes of a notification for `devices` devices that did not get it
    at this try, from `way`, as `_next` gives it: whether it is tried again, and when or why
    not, with `{its}` for whose push service. As what they are owed, when `waiting`."""
    tried, end = way
    end = end.format(its=_whose(devices))
    if waiting:
        return f"What {_owing(devices)} owed is {'tried again' if tried else 'not sent'}{end}."
    return f"{'Tried again for' if tried else 'Not sent to'} {_count(devices)}{end}."


def _part(way: tuple[bool, str], devices: int) -> str:
    """What comes of part of what devices are owed, for `devices` of them, from `way`, as
    `_next` gives it, to go in a sentence after "Of what 1 device is owed,"."""
    tried, end = way
    return f"part is {'tried again' if tried else 'not sent'}{end.format(its=_whose(devices))}"


def _whose(devices: int) -> str:
    return "its push service" if devices == 1 else "their push services"


def held_back(way: tuple[bool, str], devices: int) -> str:
    """A sentence on what comes of a notification for `devices` devices that it was held back
    from, since their push services had asked the watch to wait, from `way`: whether they
    are sent it once the wait ends, and until when, or why not, as the end of a sentence with
    `{its}` for whose push service, as `fate` takes it."""
    tried, end = way
    end = end.format(its=_whose(devices))
    return f"{'Held back from' if tried else 'Not sent to'} {_count(devices)}{end}."


def refusal(devices: int) -> str:
    """What the line says, after a send's own words on why, of the devices whose push
    services refused the notification for good: that it is not sent them again."""
    if not devices:
        return ""
    return f"Not tried again for {_count(devices)}, since {_whose(devices)} refused it."


def _owing(devices: int) -> str:
    """How many devices are owed something, before "owed": "1 device is"."""
    return f"{_count(devices)} {'is' if devices == 1 else 'are'}"


def _for_whom(count: int, *, first: bool) -> str:
    """What the line says of the catch-up before its notification: how many devices it went
    to, and why: not that they have not had them, since after a store that could not keep a
    device, one that had them is sent them again. In lower case when it is `first` on the
    line, after the check's heading, and in capitals after the round's own notifications."""
    if count == 1:
        who = "1 device not known to have had them, such as one"
    else:
        who = f"{count} devices not known to have had them, such as ones"
    lead = f"{FOUND_EARLIER}, for {who} that turned notifications on since:"
    return lead if first else lead[0].upper() + lead[1:]


def again_for(count: int, *, first: bool) -> str:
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
    of no use. Counted in UTC: of two times in one zone, Python takes the clock's hands alone,
    which are an hour out over a clock change."""
    return max(until.astimezone(UTC) - now.astimezone(UTC), timedelta(0))
