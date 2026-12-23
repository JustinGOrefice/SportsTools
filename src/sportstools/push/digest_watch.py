"""`sportstools digest --watch`: each week's digest, sent to the owner's devices once, a while
before the week's first kickoff.

The watch keeps running. It reads the week it is and its games, as the alerts watch does,
sleeps until a set time before the week's first kickoff, builds the digest as `sportstools
digest` does, projections and all, and sends it to each device that turned notifications on
in the web app. Sent before the first game, it leaves every call of the week to act on, a
Thursday or a Christmas Day game included. News after that reaches the phone through the
lineup alerts before each round of kickoffs.

The store keeps which weeks' digests reached a device, so the watch started again, as every
deploy does, never sends one twice. When the leagues or the devices cannot be read, or no
device could be reached for a reason that may pass, it tries again a few minutes later, while
the first game has yet to kick off: not when every push service refused it for good (HTTP
400, 403 or 413), since sending it again would get the same answer. A watch started after a
week's first kickoff leaves that week's digest out.
"""

from collections.abc import Callable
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
    Send,
    Sleep,
    WeekGames,
    minutes,
    why,
)
from sportstools.store import Store, StoreError

# How long before the week's first kickoff the digest is sent: time to read it and act on
# it before the first game.
DEFAULT_LEAD = timedelta(hours=3)
# How many tries the week's digest gets, RETRY apart, before it is given up on.
TRIES = 3

# The week's digest, built at the time given. None when there is nothing to send.
Build = Callable[[WeekGames, datetime], Notification | None]


def span(lead: timedelta) -> str:
    """A lead in hours when it is a whole number of them, and in minutes otherwise."""
    count = int(lead.total_seconds() // 60)
    if count % 60:
        return minutes(lead)
    hours = count // 60
    return f"{hours} hour{'' if hours == 1 else 's'}"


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
        send: Send,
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
        # The week watched, the digests done with in this run, sent or not, and the tries
        # at this week's.
        self._week: tuple[int, int] | None = None
        self._done: set[str] = set()
        self._tries = 0
        self._retry_at: datetime | None = None
        self._announced: str | None = None

    def run(self) -> None:
        """Watch until stopped, which Ctrl+C does."""
        self._say(
            f"Watching for the weekly digest. Each week's is sent {span(self._lead)} before "
            "its first kickoff to each device with notifications turned on. Stop with Ctrl+C."
        )
        while True:
            self._sleep(self.step().total_seconds())

    def step(self) -> timedelta:  # noqa: PLR0911 - one return for each thing the week can be
        """Send the digest if it is due now, and say how long to wait before looking again."""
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
        times = kickoffs(games.schedule, games.season, games.week)
        if not times:
            return self._wait(f"No game of week {games.week} has a kickoff time yet.")
        name = tag(games.season, games.week)
        zone = now.tzinfo
        try:
            sent = self._sent_at(name)
        except StoreError as error:
            self._tell(
                f"What was sent cannot be read now ({why(error)}), so it is read again in "
                f"{minutes(RETRY)}."
            )
            return RETRY
        if sent is not None:
            return self._wait(f"The week {games.week} digest was sent at {when(sent, zone)}.")
        if name in self._done:
            return self._wait(f"Nothing more is sent for week {games.week}.")
        first = times[0]
        if first <= now:
            return self._wait(
                f"The first game of week {games.week} has kicked off, so its digest is left out."
            )
        start = first - self._lead
        moment = max(start, self._retry_at or start)
        if moment <= now:
            self._send_digest(games, first, times[-1], now)
            self._announced = None
            return timedelta(0)
        self._tell(
            f"Next digest at {when(moment, zone)}, before the week's first kickoff at "
            f"{when(first, zone)}."
        )
        return min(moment - now, RECHECK)

    def _start(self, games: WeekGames) -> None:
        """Start the tries afresh once Sleeper says a new week has begun."""
        week = (games.season, games.week)
        if week != self._week:
            self._week = week
            self._tries = 0
            self._retry_at = None

    def _wait(self, line: str) -> timedelta:
        self._tell(f"{line} The week is read again every {minutes(RECHECK)}.")
        return RECHECK

    def _tell(self, line: str) -> None:
        """Say a waiting line once, not on every look at the week."""
        if line != self._announced:
            self._say(line)
            self._announced = line

    def _sent_at(self, name: str) -> datetime | None:
        """When the digest was sent, as the store keeps it. Raises StoreError."""
        return None if self._store is None else self._store.sent_at(name)

    def _send_digest(
        self, games: WeekGames, first: datetime, last: datetime, now: datetime
    ) -> None:
        zone = now.tzinfo
        name = tag(games.season, games.week)
        heading = (
            f"The week {games.week} digest at {when(now, zone)}, before the first kickoff at "
            f"{when(first, zone)}"
        )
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
        if sent.again:
            self._say(f"{said} {self._later(name, first, now)}")
            return
        self._done.add(name)
        if sent.reached:
            said += self._keep(name, now)
        self._say(said)

    def _keep(self, name: str, now: datetime) -> str:
        """Keep that the digest was sent. What to add to the line when it could not be."""
        if self._store is None:
            return ""
        try:
            self._store.save_sent(name, now)
        except StoreError as error:
            return (
                f" It cannot be kept as sent ({why(error)}), so the watch started again may "
                "send it again."
            )
        return ""

    def _later(self, name: str, first: datetime, now: datetime) -> str:
        """Count a failed try, and say whether the digest is tried again or given up on."""
        self._tries += 1
        again = now + RETRY
        if self._tries < TRIES and again < first:
            self._retry_at = again
            return f"Tried again in {minutes(RETRY)}."
        self._done.add(name)
        return "Not tried again this week."
