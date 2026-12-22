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
of theirs did, so the watch started again, as every deploy does, sends neither again that
week. A watch started between a round's tries checks it at once, with its tries afresh,
and sends only what no device has got.
"""

import json
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sportstools.lineup.alerts import AlertReport, Problem
from sportstools.projections.models import Schedule
from sportstools.projections.nflverse import NflverseError
from sportstools.promos.report import when
from sportstools.push.lineup import Batch, Key, Slate, due, notifications, slates
from sportstools.push.notify import Notification, Sent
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


def why(error: Exception) -> str:
    """An error's words, to go in brackets within a sentence."""
    return str(error).rstrip(".")


def minutes(span: timedelta) -> str:
    count = int(span.total_seconds() // 60)
    return f"{count} minute{'' if count == 1 else 's'}"


# What the tags the watch keeps in the store say they are, after the week.
ROUND = "round"
ALERT = "alert"


def week_tag(season: int, week: int) -> str:
    """What every tag the watch keeps for a week begins with."""
    return f"lineup-{season}-{week}-"


def round_tag(season: int, week: int, first: datetime) -> str:
    """The tag a round of the week is kept by once it is done with: its first kickoff, in
    seconds since 1970, as in `lineup-2026-15-round-1797556500`."""
    return f"{week_tag(season, week)}{ROUND}-{int(first.timestamp())}"


def alert_tag(season: int, week: int, key: Key) -> str:
    """The tag an alert of the week is kept by once it reached a device: its key as a JSON
    list of the league, the slot, the player or null, and the problem, as in
    `lineup-2026-15-alert-["1","RB",null,"empty"]`."""
    return f"{week_tag(season, week)}{ALERT}-{json.dumps(list(key), separators=(',', ':'))}"


def _first(text: str) -> datetime | None:
    """A round's first kickoff from its tag's seconds, or None for text that is not one."""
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


def read_kept(tags: Iterable[str], prefix: str) -> tuple[set[datetime], set[Key]]:
    """The rounds done with and the alerts sent, from the tags kept for a week, which begin
    with `prefix`. A tag that reads as neither is left out."""
    done: set[datetime] = set()
    sent: set[Key] = set()
    for tag in tags:
        kind, _, text = tag.removeprefix(prefix).partition("-")
        if kind == ROUND and (first := _first(text)) is not None:
            done.add(first)
        elif kind == ALERT and (key := _key(text)) is not None:
            sent.add(key)
    return done, sent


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
        send: Send,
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
        # The week watched, the rounds of it done with, sent or not, and the alerts sent: of
        # those, the store keeps only what reached a device.
        self._week: tuple[int, int] | None = None
        self._done: set[datetime] = set()
        self._sent: set[Key] = set()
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
        try:
            self._start(games)
        except StoreError as error:
            self._tell(
                f"What was sent cannot be read now ({why(error)}), so it is read again in "
                f"{minutes(RETRY)}."
            )
            return RETRY
        rounds = slates(games.schedule, games.season, games.week, self._lead)
        pending = [slate for slate in rounds if slate.first > now and slate.first not in self._done]
        if not pending:
            # A round is done once checked, which is before it kicks off, and its games
            # have all kicked off only after its last kickoff.
            if any(slate.last > now for slate in rounds):
                done = f"Every round of week {games.week} has been checked."
            else:
                done = f"Every game of week {games.week} has kicked off."
            self._tell(f"{done} The week is read again every {minutes(RECHECK)}.")
            return RECHECK
        slate = pending[0]
        moment = self._check_at(slate)
        if moment <= now:
            # The week's last kickoff, until which an alert with no game is of use.
            self._check(games, slate, rounds[-1].last, now)
            self._announced = None
            return timedelta(0)
        zone = now.tzinfo
        self._tell(
            f"Next check at {when(moment, zone)}, before the kickoff at {when(slate.first, zone)}."
        )
        return min(moment - now, RECHECK)

    def _start(self, games: WeekGames) -> None:
        """Forget the last week once Sleeper says a new one has begun, and start from what
        the store kept of the new one, so a watch started again does not send it twice.
        Raises StoreError, and then starts nothing, so the week is read again."""
        week = (games.season, games.week)
        if week != self._week:
            done, sent = self._kept(games)
            self._week = week
            self._done = done
            self._sent = sent
            self._tries.clear()
            self._retry_at.clear()

    def _kept(self, games: WeekGames) -> tuple[set[datetime], set[Key]]:
        """The rounds of the week done with and the alerts sent, as the store keeps them.
        Raises StoreError."""
        if self._store is None:
            return set(), set()
        prefix = week_tag(games.season, games.week)
        return read_kept(self._store.sent_tags(prefix), prefix)

    def _keep(self, games: WeekGames, slate: Slate, reached: Sequence[Key], now: datetime) -> str:
        """Keep the alerts that reached a device, and the round once it is done with and
        something of it reached one. What to add to the line when they cannot be kept."""
        if self._store is None or not reached:
            return ""
        tags = [alert_tag(games.season, games.week, key) for key in reached]
        if slate.first in self._done:
            tags.append(round_tag(games.season, games.week, slate.first))
        try:
            for tag in tags:
                self._store.save_sent(tag, now)
        except StoreError as error:
            return (
                f" What was sent cannot be kept ({why(error)}), so the watch started again may "
                "send it again."
            )
        return ""

    def _check_at(self, slate: Slate) -> datetime:
        start = slate.first - self._lead
        return max(start, self._retry_at.get(slate.first, start))

    def _tell(self, line: str) -> None:
        """Say a waiting line once, not on every look at the week."""
        if line != self._announced:
            self._say(line)
            self._announced = line

    def _check(self, games: WeekGames, slate: Slate, last: datetime, now: datetime) -> None:
        zone = now.tzinfo
        heading = f"Checked at {when(now, zone)}, before the kickoff at {when(slate.first, zone)}"
        try:
            report = self._check_lineups(games, now)
        except FAILURES as error:
            later = self._later(slate, now)
            self._say(f"{heading}: the lineups cannot be read now ({why(error)}). {later}")
            return
        found = due(report, slate, self._sent)
        if not found:
            self._done.add(slate.first)
            self._say(f"{heading}: nothing to send.")
            return
        batches = notifications(report, slate, last, found)
        if len(batches) > 1:
            heading += (
                ": the alerts with no game make a notification of their own, of use until the "
                f"week's last kickoff at {when(last, zone)}.\n"
            )
        else:
            heading += ": "
        last_try = self._last_try(slate, now)
        said, unsent, reached = self._send_each(batches, last_try=last_try)
        if not unsent:
            self._done.add(slate.first)
            self._say(f"{heading}{said}{self._keep(games, slate, reached, now)}")
            return
        later = self._later(slate, now)
        # On the round's last try, the alerts with no game that went nowhere are due again
        # before the next round, if the week has one.
        if last_try and slate.last < last and any(batch.until > slate.first for batch in unsent):
            later += " The alerts with no game are tried again before the next round."
        # After two notifications, on a line of its own: it is about the round, not the last.
        apart = "\n" if len(batches) > 1 else " "
        kept = self._keep(games, slate, reached, now)
        self._say(f"{heading}{said}{apart}{later}{kept}")

    def _send_each(
        self, batches: Sequence[Batch], *, last_try: bool
    ) -> tuple[str, list[Batch], list[Key]]:
        """Send the notifications in turn, and keep the alerts of each that went as sent.
        After one that no device got, the rest wait for the next try, so that what is sent
        at every try is not sent twice; on the round's last try, with no next one, they go
        anyway. What to print, the notifications that did not go, and the alerts of those
        that reached a device, for the store."""
        blocks = []
        unsent: list[Batch] = []
        reached: list[Key] = []
        for batch in batches:
            shown = f"{batch.notification.title}\n{batch.notification.body}"
            if unsent and not last_try:
                blocks.append(f"{shown}\nNot sent, since the notification before it was not.")
                unsent.append(batch)
                continue
            try:
                sent = self._send(batch.notification, batch.until)
            except FAILURES as error:
                sent = Sent(f"Not sent: the devices cannot be read ({why(error)}).", again=True)
            blocks.append(f"{shown}\n{sent.text}")
            if sent.again:
                unsent.append(batch)
                continue
            keys = [item.key for item in batch.alerts]
            self._sent.update(keys)
            if sent.reached:
                reached.extend(keys)
        return "\n".join(blocks), unsent, reached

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
        self._tries[slate.first] = self._tries.get(slate.first, 0) + 1
        if not last_try:
            self._retry_at[slate.first] = now + RETRY
            return f"Tried again in {minutes(RETRY)}."
        self._done.add(slate.first)
        return "Not tried again before this kickoff."


def expires(until: datetime, now: datetime) -> timedelta:
    """How long a push service may hold a notification: until the kickoff after which it is
    of no use."""
    return max(until - now, timedelta(0))
