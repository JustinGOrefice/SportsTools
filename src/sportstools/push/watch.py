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
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta

from sportstools.lineup.alerts import AlertReport
from sportstools.projections.models import Schedule
from sportstools.projections.nflverse import NflverseError
from sportstools.promos.report import when
from sportstools.push.lineup import Batch, Key, Slate, due, notifications, slates
from sportstools.push.notify import Notification, Sent
from sportstools.sleeper import SleeperError
from sportstools.store import StoreError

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


class AlertWatch:
    """Checks the lineups before each round of kickoffs, and sends what needs fixing.

    `clock`, `sleep` and `say` are the time now, a pause of some seconds, and where its
    lines go: the command line passes the real ones, and tests their stand-ins.
    """

    def __init__(  # noqa: PLR0913 - every argument after `send` is a named stand-in for tests
        self,
        read_week: ReadWeek,
        check: Check,
        send: Send,
        *,
        lead: timedelta = DEFAULT_LEAD,
        clock: Clock,
        sleep: Sleep,
        say: Say,
    ) -> None:
        self._read_week = read_week
        self._check_lineups = check
        self._send = send
        self._lead = lead
        self._clock = clock
        self._sleep = sleep
        self._say = say
        # The week watched, the rounds of it done with, sent or not, and the alerts sent.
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
        self._start(games)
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
        """Forget the last week once Sleeper says a new one has begun."""
        week = (games.season, games.week)
        if week != self._week:
            self._week = week
            self._done.clear()
            self._sent.clear()
            self._tries.clear()
            self._retry_at.clear()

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
        batches = notifications(report, slate, last, found, self._attempt(slate))
        if len(batches) > 1:
            heading += (
                ": the alerts with no game make a notification of their own, of use until the "
                f"week's last kickoff at {when(last, zone)}.\n"
            )
        else:
            heading += ": "
        last_try = self._last_try(slate, now)
        said, unsent = self._send_each(batches, last_try=last_try)
        if not unsent:
            self._done.add(slate.first)
            self._say(f"{heading}{said}")
            return
        later = self._later(slate, now)
        # On the round's last try, the alerts with no game that went nowhere are due again
        # before the next round, if the week has one.
        if last_try and slate.last < last and any(batch.until > slate.first for batch in unsent):
            later += " The alerts with no game are tried again before the next round."
        # After two notifications, on a line of its own: it is about the round, not the last.
        apart = "\n" if len(batches) > 1 else " "
        self._say(f"{heading}{said}{apart}{later}")

    def _send_each(self, batches: Sequence[Batch], *, last_try: bool) -> tuple[str, list[Batch]]:
        """Send the notifications in turn, and keep the alerts of each that went as sent.
        After one that no device got, the rest wait for the next try, so that what is sent
        at every try is not sent twice; on the round's last try, with no next one, they go
        anyway. What to print, and the notifications that did not go."""
        blocks = []
        unsent: list[Batch] = []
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
            else:
                self._sent.update(item.key for item in batch.alerts)
        return "\n".join(blocks), unsent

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
