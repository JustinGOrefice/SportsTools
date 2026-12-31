"""`sportstools refresh`: Sleeper's player list, fetched again once a day has passed, and with
`--watch` each day at a set time.

Sleeper asks that its player list, which carries the injury statuses, is fetched at most once
a day. Every command fetches it when it needs it and the cache's copy is a day old, so the
time of day it is fetched drifts with whatever needed it first, and the lineup alerts' check
before Sunday's 1 PM games could read statuses from the afternoon before.

`refresh --watch` keeps running and fetches it each day at a set time, 11:40 AM Eastern
unless it is told otherwise: after the inactives for the 1 PM games are out, at 11:30, and
before the alerts' check at noon. Every command after it finds a copy under a day old, and
reads that. It never fetches the list within 24 hours of the last fetch, whoever made it.

A fetch later in the day than the set time, by the watch trying again after a failure or by
another command while the watch was stopped, is followed by one 24 hours after it, so that a
day of games almost always has a list under a day old. On a Tuesday or a Wednesday, which
have no games most weeks, the watch waits for the set time the next day instead: one gap
longer than 24 hours moves the fetch back to its time. While Sleeper says it is the
offseason, the watch fetches nothing.

The watch keeps the time of its next fetch in the cache (`plan_players_fetch`). Until then
every other command reads the cache's copy, even when it is over a day old, as it is in that
longer gap, rather than fetch the list itself and move the time of day the watch keeps. When
the watch is stopped, its plan runs out, and they fetch the list as they did before.

The list is kept in the cache as Sleeper sent it, checked as JSON but not read into players,
so the watch takes little memory.
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta, tzinfo
from typing import Literal, Protocol

from sportstools.promos.report import when
from sportstools.services import After, keep_looking
from sportstools.sleeper.client import Refreshed, SleeperError
from sportstools.sleeper.models import NflState

# The owner's choice on 2026-12-21: after the inactives for the 1 PM games, at 11:30, and
# before the lineup alerts' check for those games at noon.
DEFAULT_AT = time(11, 40)
DAY = timedelta(hours=24)
# A fetch this little after the set time still counts as at it: the watch wakes a moment
# after the time it slept until.
ON_TIME = timedelta(minutes=1)
# The days a fetch later than the set time is moved back on, Monday being 0: Tuesday and
# Wednesday, which have no games most weeks.
MOVE_BACK_DAYS = frozenset({1, 2})
# How often the cache is read again while the watch waits, so a fetch by another command,
# or a clock that jumped, is seen.
RECHECK = timedelta(minutes=30)
# How long after a fetch that failed it is tried again, for the first tries in a row. After
# them it is tried every RECHECK. At the default time the last of them is at 11:55, so after
# a short outage that day's fetch, and so the next day's, is still before the alerts' check.
RETRY = timedelta(minutes=5)
TRIES = 4
# Sleeper's season type between seasons, when there are no NFL games, as it is assumed to be:
# its documentation lists only "pre", "regular" and "post".
OFFSEASON = "off"

NOON = 12

Clock = Callable[[], datetime]
Sleep = Callable[[float], None]
Say = Callable[[str], None]


class PlayerList(Protocol):
    """What the watch reads from Sleeper: a SleeperClient, or a stand-in in tests."""

    def state(self) -> NflState:
        """Where the NFL calendar stands."""

    def players_fetched_at(self) -> datetime | None:
        """When the player list in the cache was fetched, however long ago."""

    def refresh_players(self) -> Refreshed:
        """Fetch the player list again once the cache's copy is a day old."""

    def plan_players_fetch(self, at: datetime) -> None:
        """Say when the list is fetched next, so other commands wait for it."""


@dataclass(frozen=True)
class NextFetch:
    """When the player list is fetched next, in UTC, and why then."""

    at: datetime
    # "set": at the set time, or a moment after it. "late": 24 hours after a fetch that was
    # later than the set time. "back": at the set time a day after that, to move it back.
    kind: Literal["set", "late", "back"]


def next_fetch(last: datetime, at: time, zone: tzinfo) -> NextFetch:
    """When to fetch the list again after a fetch at `last`: never within 24 hours of it.

    `at` is the set time of day in `zone`. Times are compared in UTC, so a change to or from
    daylight saving time counts the hours as they pass.
    """
    earliest = last.astimezone(UTC) + DAY
    day = earliest.astimezone(zone).date()
    set_time = _on(day, at, zone)
    if set_time >= earliest:
        return NextFetch(set_time, "set")
    if earliest - set_time <= ON_TIME:
        return NextFetch(earliest, "set")
    if day.weekday() in MOVE_BACK_DAYS:
        return NextFetch(_on(day + timedelta(days=1), at, zone), "back")
    return NextFetch(earliest, "late")


def _on(day: date, at: time, zone: tzinfo) -> datetime:
    """The time `at` in `zone` on a day, in UTC."""
    return datetime.combine(day, at, tzinfo=zone).astimezone(UTC)


def time_of_day(at: time) -> str:
    """A time of day as the reports show one: 11:40 AM."""
    half = "AM" if at.hour < NOON else "PM"
    return f"{at.hour % NOON or NOON}:{at.minute:02d} {half}"


class PlayersWatch:
    """Fetches Sleeper's player list once a day at a set time, until it is stopped.

    `clock`, `sleep` and `say` are the time now, a pause of some seconds, and where its lines
    go: the command line passes the real ones, and tests their stand-ins. The clock's time
    zone is the set time's. `after` is done after each look, as keeping when it was
    (`services.py`).
    """

    def __init__(  # noqa: PLR0913 - every argument after `at` is a named stand-in for tests
        self,
        sleeper: PlayerList,
        *,
        at: time = DEFAULT_AT,
        clock: Clock,
        sleep: Sleep,
        say: Say,
        after: After | None = None,
    ) -> None:
        self._sleeper = sleeper
        self._at = at
        self._clock = clock
        self._sleep = sleep
        self._say = say
        self._after = after
        # When this watch last fetched the list. It counts even when the cache could not
        # keep the list, so a broken cache never makes the watch fetch it twice in a day.
        self._fetched: datetime | None = None
        # No fetch before this, after one that failed or while it is the offseason.
        self._not_before: datetime | None = None
        self._failures = 0
        self._announced: str | None = None
        # The next fetch other commands were told of last.
        self._planned: datetime | None = None

    def run(self) -> None:
        """Watch until stopped, which Ctrl+C or stopping the container does."""
        now = self._clock()
        self._say(
            f"Fetching Sleeper's player list once a day at {time_of_day(self._at)} "
            f"{now:%Z}, never within 24 hours of the last fetch, while Sleeper says there are "
            "NFL games. Stop with Ctrl+C."
        )
        keep_looking(self, self._sleep, self._after)

    @property
    def well(self) -> bool:
        """Whether the last look went without a problem: no try to fetch the list has failed
        since one went well or the list was not due, and the cache, where every other command
        reads it, holds the one this watch fetched last."""
        kept = self._sleeper.players_fetched_at()
        lost = self._fetched is not None and (kept is None or kept < self._fetched)
        return self._failures == 0 and not lost

    def step(self) -> timedelta:
        """Fetch the list if it is due now, and say how long to wait before looking again."""
        local = self._clock()
        zone = local.tzinfo or UTC
        # Times are compared in UTC: in one zone, Python compares the clock's hands alone.
        now = local.astimezone(UTC)
        if self._not_before is not None and self._not_before > now:
            return min(self._not_before - now, RECHECK)
        last = self._last()
        if last is not None:
            planned = next_fetch(last, self._at, zone)
            if planned.at > now:
                # Whatever failed before, the list is not due now.
                self._failures = 0
                self._plan(planned.at)
                self._tell(self._waiting(last, planned, zone))
                return min(planned.at - now, RECHECK)
        return self._fetch(now, zone)

    def _last(self) -> datetime | None:
        """When the list was last fetched, by this watch or as the cache says."""
        known = [self._sleeper.players_fetched_at(), self._fetched]
        return max((moment for moment in known if moment is not None), default=None)

    def _fetch(self, now: datetime, zone: tzinfo) -> timedelta:
        try:
            in_season = self._sleeper.state().season_type != OFFSEASON
            refreshed = self._sleeper.refresh_players() if in_season else None
        except SleeperError as error:
            return self._failed(error, now, zone)
        self._failures = 0
        if refreshed is None:
            return self._offseason(now, zone)
        self._not_before = None
        if refreshed.fetched:
            self._fetched = refreshed.at
            self._say(f"Fetched Sleeper's player list at {when(refreshed.at, zone)}.")
            self._announced = None
        # Otherwise another command fetched it a moment ago, and the next step reads when.
        return timedelta(0)

    def _offseason(self, now: datetime, zone: tzinfo) -> timedelta:
        """Ask Sleeper again at the next set time, however old the list is by then."""
        self._not_before = _next_set_time(now, self._at, zone)
        self._tell(
            "Sleeper says it is the offseason, so the player list is not fetched. Sleeper is "
            f"asked again each day at {time_of_day(self._at)}."
        )
        return min(self._not_before - now, RECHECK)

    def _failed(self, error: SleeperError, now: datetime, zone: tzinfo) -> timedelta:
        """Count a failed try, and say when the list is tried again."""
        self._failures += 1
        wait = RETRY if self._failures < TRIES else RECHECK
        self._not_before = now + wait
        # The error's words, within the sentence.
        reason = str(error).rstrip(".")
        self._say(
            f"Sleeper's player list cannot be fetched now ({reason}), so it is tried again at "
            f"{when(self._not_before, zone)}."
        )
        self._announced = None
        return wait

    def _waiting(self, last: datetime, planned: NextFetch, zone: tzinfo) -> str:
        line = (
            f"Sleeper's player list was fetched at {when(last, zone)}. Next fetch at "
            f"{when(planned.at, zone)}"
        )
        set_time = time_of_day(self._at)
        if planned.kind == "late":
            return (
                f"{line}, 24 hours after the last, which was later than {set_time}. It moves "
                f"back to {set_time} on the next Tuesday or Wednesday."
            )
        if planned.kind == "back":
            return (
                f"{line}, more than 24 hours after the last, which was later than "
                f"{set_time}, to move it back to {set_time}."
            )
        return f"{line}."

    def _plan(self, at: datetime) -> None:
        """Tell other commands when the list is fetched next, once for each new time."""
        if at != self._planned:
            self._sleeper.plan_players_fetch(at)
            self._planned = at

    def _tell(self, line: str) -> None:
        """Say a waiting line once, not on every look at the cache."""
        if line != self._announced:
            self._say(line)
            self._announced = line


def _next_set_time(now: datetime, at: time, zone: tzinfo) -> datetime:
    """The first time `at` in `zone` after `now`, in UTC."""
    today = now.astimezone(zone).date()
    found = _on(today, at, zone)
    return found if found > now else _on(today + timedelta(days=1), at, zone)
