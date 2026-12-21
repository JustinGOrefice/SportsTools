"""`sportstools bets close --watch`: closing prices read near kickoff without the owner.

The Odds API sells past prices on paid plans only, so a closing price has to be read
before the game starts. `bets close` reads it when the owner runs it. The watch keeps
running instead: it reads the log every few minutes, sleeps until a little before the
next game an open bet is on, reads that game's price and keeps it, and waits for the
next one. The log stays on the owner's computer, so this runs there and not on a hosted
service.

Each game is read once, at the lead before its kickoff, and every game kicking off then
is read in the same call, so a week costs a credit or so for each kickoff time with an
open bet on it. A price read with `bets close` an hour out is read again nearer kickoff,
and the later one stands. When the month's credits are used up, The Odds API refuses the
read at no cost, and the watch says so and does not try that game again.
"""

from collections.abc import Callable, Iterable, Sequence
from datetime import UTC, datetime, timedelta
from pathlib import Path

from sportstools.bets.closing import (
    WATCH_LEAD,
    Capture,
    Missed,
    Pick,
    Target,
    capture,
    prop_reads,
    targets,
)
from sportstools.bets.commands import OpenOdds, failure, names, read_prices
from sportstools.bets.lock import log_lock
from sportstools.bets.log import read_log, write_log
from sportstools.bets.models import Bet, BetsError
from sportstools.bets.report import count, render_capture
from sportstools.bets.steps import COMMANDS
from sportstools.odds.consensus import CONSENSUS_BOOKS
from sportstools.odds.models import Event, OddsError, OddsKeyError, OddsQuotaError
from sportstools.odds.the_odds_api import credit_cost
from sportstools.promos.report import when

# How often the log is read again, so a bet added while the watch runs is seen, and a
# computer that slept past a read catches up when it wakes.
RECHECK = timedelta(minutes=5)
# How long after a failed read it is tried again, and how many tries a game gets.
RETRY = timedelta(minutes=1)
TRIES = 2

Clock = Callable[[], datetime]
Sleep = Callable[[float], None]
Say = Callable[[str], None]

# A bet or a leg, and the kickoff it is read before. A leg moved to another game is new.
Key = tuple[int, int | None, datetime | None]


def key(target: Target) -> Key:
    return (target.bet.id, target.leg, target.pick.kickoff)


def read_near_kickoff(pick: Pick, lead: timedelta) -> bool:
    """Whether the pick's closing price was read within the lead before its kickoff."""
    return (
        pick.closing_seen is not None
        and pick.kickoff is not None
        and pick.kickoff - pick.closing_seen <= lead
    )


def waiting(bets: Iterable[Bet], now: datetime, lead: timedelta) -> list[Target]:
    """The open bets and legs whose games are still to start and have no price read within
    the lead before kickoff."""
    return [
        target
        for bet in bets
        for target in targets(bet, now)
        if (kickoff := target.pick.kickoff) is not None
        and kickoff > now
        and not read_near_kickoff(target.pick, lead)
    ]


class Watch:
    """Reads closing prices near each kickoff until it is stopped.

    `clock`, `sleep` and `say` are the time now, a pause of some seconds, and where its
    lines go: the command line passes the real ones, and tests their stand-ins.
    """

    def __init__(  # noqa: PLR0913 - every argument after `odds` is a stand-in for tests
        self,
        path: Path,
        odds: OpenOdds,
        *,
        lead: timedelta = WATCH_LEAD,
        props: bool = False,
        clock: Clock,
        sleep: Sleep,
        say: Say,
    ) -> None:
        if lead <= timedelta(0):
            raise BetsError("--lead is a number of minutes above zero")
        self._path = path
        self._odds = odds
        self._lead = lead
        self._props = props
        self._clock = clock
        self._sleep = sleep
        self._say = say
        # The bets and legs this watch is done with, read or not, and when a failed one
        # is tried again.
        self._done: set[Key] = set()
        self._tries: dict[Key, int] = {}
        self._retry_at: dict[Key, datetime] = {}
        self._announced: str | None = None

    def run(self) -> None:
        """Watch until stopped, which Ctrl+C does."""
        minutes = int(self._lead.total_seconds() // 60)
        props = (
            "Player props are read too, at up to a credit for each prop market on a game."
            if self._props
            else "Player props are left out: --props reads them too."
        )
        self._say(
            f"Watching {self._path}. Each open bet's closing price is read {minutes} minutes "
            f"before its game kicks off, once a game. {props} Stop with Ctrl+C."
        )
        while True:
            self._sleep(self.step().total_seconds())

    def step(self) -> timedelta:
        """Read whatever is due now, and say how long to wait before looking again."""
        now = self._clock()
        try:
            bets = read_log(self._path, missing_ok=True)
        except BetsError as error:
            # The owner may be part way through editing the log. Look again shortly.
            self._tell(f"The bet log cannot be read now, so it is read again shortly. {error}")
            return RECHECK
        pending = [
            target for target in waiting(bets, now, self._lead) if key(target) not in self._done
        ]
        due = [target for target in pending if self._read_at(target) <= now]
        if due:
            self._read(due, now)
            self._announced = None
            return timedelta(0)
        return self._wait(pending, now)

    def _read_at(self, target: Target) -> datetime:
        # `waiting` keeps only picks with a kickoff.
        start = (target.pick.kickoff or datetime.max.replace(tzinfo=UTC)) - self._lead
        return max(start, self._retry_at.get(key(target), start))

    def _wait(self, pending: Sequence[Target], now: datetime) -> timedelta:
        if not pending:
            self._tell(
                "No open bet is waiting for a closing price. The log is read again every "
                f"{int(RECHECK.total_seconds() // 60)} minutes."
            )
            return RECHECK
        moment = min(self._read_at(target) for target in pending)
        first = [target for target in pending if self._read_at(target) == moment]
        named = names(first)
        games = {target.pick.event for target in first}
        if len(games) == 1:
            named += f", {games.pop()}"
        self._tell(f"Next read at {when(moment, now.tzinfo)}, for {named}.")
        return min(moment - now, RECHECK)

    def _tell(self, line: str) -> None:
        """Say a waiting line once, not on every look at the log."""
        if line != self._announced:
            self._say(line)
            self._announced = line

    def _read(self, due: Sequence[Target], now: datetime) -> None:
        featured = [target for target in due if not target.is_prop]
        props = [target for target in due if target.is_prop]
        reads = prop_reads(props) if self._props else []
        unread: list[str] = []
        if props and not self._props:
            most = sum(credit_cost(read.markets, CONSENSUS_BOOKS) for read in prop_reads(props))
            unread.append(
                f"Not read: {count(len(props), 'player prop')}, which could cost up to "
                f"{count(most, 'credit')}. Watch with --props to read them."
            )
            self._done.update(key(target) for target in props)
            props = []
        reading = [*featured, *props]
        if not reading:
            self._say("\n".join([f"Closing prices at {when(now, now.tzinfo)}", "", *unread]))
            return
        try:
            with self._odds() as source:
                events, failed = read_prices(source, featured, reads)
                usage = source.usage()
        except OddsError as error:
            again, given_up = self._retry(reading, now, final=_final(error))
            self._say(
                f"Closing prices at {when(now, now.tzinfo)}: The Odds API could not be read "
                f"({str(error).rstrip('.')}). {_later(again, given_up)}"
            )
            return
        # A game whose props the provider would not answer gets its own second try.
        answered = [target for target in reading if failure(target, failed) is None]
        missed: list[Missed] = []
        for target in reading:
            if (reason := failure(target, failed)) is not None:
                again, _ = self._retry([target], now, final=_final(reason.error))
                minutes = int(RETRY.total_seconds() // 60)
                later = f". It is tried again in {minutes} minute" if again else ""
                missed.append(Missed(target, reason.message + later))
        try:
            result = self._keep(answered, missed, events, now)
        except BetsError as error:
            # The owner may be part way through editing the log. A read a minute later
            # costs the same credits again, and still beats no closing price.
            again, given_up = self._retry(answered, now, final=False)
            self._say(
                f"Closing prices at {when(now, now.tzinfo)}: read, but not kept, because the "
                f"bet log cannot be read or written now. {error} {_later(again, given_up)}"
            )
            return
        self._done.update(key(target) for target in answered)
        self._say(render_capture(result, now, usage, unread, steps=COMMANDS))

    def _keep(
        self,
        answered: Sequence[Target],
        missed: Sequence[Missed],
        events: list[Event],
        now: datetime,
    ) -> Capture:
        """Keep the prices read in the log as it is now.

        The log is read again first, so a bet added or settled during the read is kept as
        the owner left it. A bet settled meanwhile gets no closing price. The log is held
        from that read to the write, so nothing else changes it in between.
        """
        with log_lock(self._path):
            bets = read_log(self._path, missing_ok=True)
            current = {
                (target.bet.id, target.leg): target for bet in bets for target in targets(bet)
            }
            fresh = [
                current[(target.bet.id, target.leg)]
                for target in answered
                if (target.bet.id, target.leg) in current
            ]
            result = capture(bets, fresh, events, now)
            if result.captured:
                write_log(self._path, result.bets)
        return Capture(result.bets, result.captured, [*result.missed, *missed])

    def _retry(
        self, chosen: Sequence[Target], now: datetime, *, final: bool
    ) -> tuple[list[Target], list[Target]]:
        """Count a failed try for each, and split them into those tried again a minute
        later and those given up on. A final failure is not tried again."""
        again: list[Target] = []
        given_up: list[Target] = []
        for target in chosen:
            tries = self._tries.get(key(target), 0) + 1
            self._tries[key(target)] = tries
            if final or tries >= TRIES:
                self._done.add(key(target))
                given_up.append(target)
            else:
                self._retry_at[key(target)] = now + RETRY
                again.append(target)
        return again, given_up


def _final(error: OddsError) -> bool:
    """A used-up quota or a wrong key will be refused again, so neither is retried."""
    return isinstance(error, OddsQuotaError | OddsKeyError)


def _later(again: Sequence[Target], given_up: Sequence[Target]) -> str:
    """Which failed bets and legs are tried again, and which are not."""
    minutes = int(RETRY.total_seconds() // 60)
    return " ".join(
        [
            *([f"Not tried again: {names(given_up)}."] if given_up else []),
            *([f"Tried again in {minutes} minute: {names(again)}."] if again else []),
        ]
    )
