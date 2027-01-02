"""`sportstools bets close --watch`: closing prices read near kickoff without the owner.

The Odds API sells past prices on paid plans only, so a closing price has to be read
before the game starts. `bets close` reads it when the owner runs it. The watch keeps
running instead: it reads the log every few minutes, sleeps until a little before the
next game an open bet is on, reads that game's price and keeps it, and waits for the
next one. The watch runs where the log is: on the hosted copy as the close-watch service
(deploy/compose.yaml), and on a computer as long as it is left running there.

Each game is read at the lead before its kickoff, and every game kicking off then is read
in the same call, so a week costs a credit or so for each kickoff time with an open bet on
it. Player props and alternate lines are read one game at a time, and only when the watch is
told to. A price read with `bets close` an hour out is read again nearer kickoff, and the
later one stands. When the month's credits are used up, The Odds API refuses the read at no
cost, and the watch says so and does not try that game again.

A book can have a bet's market, side or line down when its game is read, or its side at two
prices. Then the game is read again for that bet alone, halfway to its kickoff, and once more
halfway from there: 5 and 2.5 minutes before it with the usual lead, for the same credits each
time. The owner chose this on 2027-01-02. It ends once the bet has its price, and a price that
no read can find is not read for again (`Missed.may_return`).

A kickoff in the log is the one the game had when its bet was matched, and the NFL moves
games: it sets week 18's times only after week 17, and can move a late-season game to
another day. So before it sleeps toward a read, the watch reads the odds provider's list of
games again, which is free. A game listed at another time gets its new kickoff in the log,
held as any change to the log is, and is read before it. A game moved earlier that has
kicked off by then is not read. For a day after a kickoff in the log passes with no price
read near it, the watch still looks for the game in the list, so one moved later while the
watch was not looking is read at its new time too. While the list cannot be read, the
log's kickoffs stand.

The kickoff of a bet that no closing price is read for, such as a same-game parlay, is kept
up in the same way: the exposure view finds a bet's game by its teams and its day.
"""

from collections.abc import Callable, Collection, Iterable, Sequence
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

from sportstools.bets.closing import (
    WATCH_LEAD,
    Capture,
    Missed,
    Move,
    Pick,
    Target,
    gives_no_close,
    moved,
    on_games,
    prop_reads,
    rescheduled,
    targets,
)
from sportstools.bets.commands import (
    OpenOdds,
    failure,
    featured_markets,
    keep_closes,
    names,
    read_prices,
)
from sportstools.bets.correction import line_read_at
from sportstools.bets.lock import log_lock
from sportstools.bets.log import read_log, write_log
from sportstools.bets.models import Bet, BetsError
from sportstools.bets.report import by_game_count, count, render_capture
from sportstools.bets.steps import COMMANDS
from sportstools.odds.consensus import CONSENSUS_BOOKS
from sportstools.odds.models import Event, OddsError, OddsKeyError, OddsQuotaError
from sportstools.odds.the_odds_api import credit_cost
from sportstools.promos.report import when
from sportstools.services import After, Recorder, keep_looking

# How often the log is read again, so a bet added while the watch runs is seen, and a
# computer that slept past a read catches up when it wakes.
RECHECK = timedelta(minutes=5)
# How long after a failed read it is tried again, and how many tries a read gets.
RETRY = timedelta(minutes=1)
TRIES = 2
# How many times more a game is read when the book showed no price that could be kept. Each is
# at least `RETRY` after the last, as a price is hardly back any sooner.
MORE_READS = 2
# How many outages in a row may lose a price, The Odds API answering in between, before that
# is a problem until a read goes well.
LOST_IN_A_ROW = 2
# How long after a kickoff in the log has passed with no price read near it the watch
# still looks for its game in the list of games, in case the game moved later while the
# watch was stopped, asleep or unable to read the list.
LOOK_BACK = timedelta(days=1)

Clock = Callable[[], datetime]
Sleep = Callable[[float], None]
Say = Callable[[str], None]

# A bet or a leg, and the kickoff it is read before. A leg moved to another game is new,
# and so is a game moved to another time. A bet is known by its number and when it was
# placed: the tool never gives a number to a second bet, even once the first is removed,
# but a log edited by hand can, and that bet is new too. So is one corrected to another
# book, pick, line or player, whose price read before was cleared. A main spread's or
# total's price is read whatever its line, and kept through a line corrected, so its line
# is left out (`correction.line_read_at`).
Side = tuple[str, str, float | None, str | None]
Key = tuple[int, datetime, int | None, datetime | None, Side]


def key(target: Target) -> Key:
    pick = target.pick
    side = (target.bet.book, pick.selection, line_read_at(pick), pick.player)
    return (target.bet.id, target.bet.placed, target.leg, pick.kickoff, side)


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


def overdue(bets: Iterable[Bet], now: datetime, lead: timedelta) -> list[Target]:
    """The open bets and legs whose kickoff in the log passed within `LOOK_BACK` with no
    price read within the lead before it. Each game has started, or moved later while the
    watch was not looking. Every leg of a parlay is here, though once one has started
    without a close `waiting` gives none of them."""
    return [
        target
        for bet in bets
        for target in targets(bet)
        if (kickoff := target.pick.kickoff) is not None
        and now - LOOK_BACK < kickoff <= now
        and not read_near_kickoff(target.pick, lead)
    ]


def unpriced(bets: Iterable[Bet], now: datetime) -> list[Target]:
    """The games of open bets that no closing price is read for, such as those of a same-game
    parlay, whose kickoff in the log is still to come or passed within `LOOK_BACK`."""
    found = []
    for bet in bets:
        priced = {target.leg for target in targets(bet, now)}
        found += [
            target
            for target in on_games(bet)
            if target.leg not in priced
            and (kickoff := target.pick.kickoff) is not None
            and kickoff > now - LOOK_BACK
        ]
    return found


def keep_kickoffs(path: Path, moves: Sequence[Move]) -> list[Move]:
    """Write the moves' new kickoffs into the log as it is now, held from its read to its
    write, and give the moves made.

    The list of games is read with the log let go, so each move is found again on the log
    as it is: as `keep_closes` keeps prices, a bet settled meanwhile is kept as the owner
    left it, and so is a bet or a leg matched to another game.
    """
    kickoffs = {move.target.pick.event_id or "": move.kickoff for move in moves}
    chosen = {(move.target.bet.id, move.target.leg) for move in moves}
    with log_lock(path):
        bets = read_log(path, missing_ok=True)
        current = [
            target
            for bet in bets
            for target in on_games(bet)
            if (target.bet.id, target.leg) in chosen
        ]
        made = moved(current, kickoffs)
        if made:
            write_log(path, rescheduled(bets, made))
    return made


class Watch:
    """Reads closing prices near each kickoff until it is stopped.

    `clock`, `sleep` and `say` are the time now, a pause of some seconds, and where its
    lines go: the command line passes the real ones, and tests their stand-ins. `after` is
    done after each look, as keeping when it was, and `record` keeps that prices are being
    read, so that a watch started again knows it died in a read (`services.py`).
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
        after: After | None = None,
        record: Recorder | None = None,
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
        self._after = after
        self._record = record
        # Whether the last look went without a problem, and whether the last read of prices
        # had one, or the watch died in it. That stands until a read goes well, though no bet
        # waits for one: the credits are still used up then, and each read is given up on
        # after a try or two, so with one bet a week no look would ever say so.
        self.well = True
        self._read_failed = record is not None and record.died
        # A price lost to an outage is a problem only until the outage has passed. These are
        # the sports it lost one for, until their lists of games, which are free, can be read
        # again. And how many outages in a row lost one: at LOST_IN_A_ROW it stands after all,
        # as when the lists answer and the prices never do.
        self._outage: frozenset[str] = frozenset()
        self._lost = 1 if self._read_failed else 0
        # The bets and legs this watch is done with, read or not, and when a failed one
        # is tried again.
        self._done: set[Key] = set()
        self._tries: dict[Key, int] = {}
        self._retry_at: dict[Key, datetime] = {}
        # How many times more each was to be read, once its book showed no price to keep.
        self._more: dict[Key, int] = {}
        # Each bet and leg as the log last had it, by its numbers: when it was placed, its
        # side, and whether it had a closing price.
        self._seen: dict[tuple[int, int | None], tuple[datetime, Side, bool]] = {}
        self._announced: str | None = None
        # The moves said while the log could not take them, so each is said once.
        self._unkept: set[Key] = set()
        # Why the list of games could not be read, as last said, so it is said once.
        self._unlisted: str | None = None

    def run(self) -> None:
        """Watch until stopped, which Ctrl+C does."""
        minutes = int(self._lead.total_seconds() // 60)
        props = (
            "Player props and alternate lines are read too, one game at a time, at up to a "
            "credit for each market read on a game."
            if self._props
            else "Player props and alternate lines are left out: --props reads them too."
        )
        self._say(
            f"Watching {self._path}. Each open bet's closing price is read {minutes} minutes "
            "before its game kicks off, and up to twice more if your book shows none that can be "
            f"kept. {props} Stop with Ctrl+C."
        )
        keep_looking(self, self._sleep, self._after)

    def step(self) -> timedelta:
        """Read whatever is due now, and say how long to wait before looking again."""
        now = self._clock()
        self.well = True
        try:
            bets = read_log(self._path, missing_ok=True)
        except BetsError as error:
            # The owner may be part way through editing the log. Look again shortly.
            self.well = False
            self._tell(f"The bet log cannot be read now, so it is read again shortly. {error}")
            return RECHECK
        self._reopen_corrected(bets)
        pending = self._pending(bets, now)
        moves = self._moves(bets, pending, now)
        if moves:
            bets = self._reschedule(bets, moves, now)
            pending = self._pending(bets, now)
        due = [target for target in pending if self._read_at(target) <= now]
        if due:
            if self._record is not None:
                self._record.trying()
            self._read(due, now)
        self.well = self.well and not self._read_failed
        if due:
            self._announced = None
            return timedelta(0)
        return self._wait(pending, now)

    def _reopen_corrected(self, bets: Iterable[Bet]) -> None:
        """Start afresh with each bet or leg that is not on the side the log last had it on,
        or whose price has gone from the log: it was corrected, perhaps to another side and
        back to one this watch was done with, and is read again with all its tries."""
        before = self._seen.copy()
        for target in self._note(bets):
            number = (target.bet.id, target.leg)
            if number not in before:
                continue
            *was, had_price = before[number]
            *now, has_price = self._seen[number]
            if was == now and (has_price or not had_price):
                continue
            self._done.discard(key(target))
            self._tries.pop(key(target), None)
            self._retry_at.pop(key(target), None)
            self._more.pop(key(target), None)

    def _note(self, bets: Iterable[Bet]) -> list[Target]:
        """Remember each open bet and leg as the log has it now, and give them."""
        open_now = [target for bet in bets for target in targets(bet)]
        for target in open_now:
            _, placed, _, _, side = key(target)
            priced = target.pick.closing_odds is not None
            self._seen[(target.bet.id, target.leg)] = (placed, side, priced)
        return open_now

    def _pending(self, bets: Iterable[Bet], now: datetime) -> list[Target]:
        """The bets and legs waiting for a read that this watch is not done with."""
        return [
            target for target in waiting(bets, now, self._lead) if key(target) not in self._done
        ]

    def _moves(self, bets: list[Bet], pending: Sequence[Target], now: datetime) -> list[Move]:
        """The pending bets and legs whose games the odds provider lists at another time
        than the log has, and the overdue ones whose games it lists later.

        An overdue one is moved only if that brings it back to be read. One that no closing
        price is read for is moved as well: to any other time while the log has its game still
        to start, and after that only to a time still to come.
        """
        late = overdue(bets, now, self._lead)
        others = unpriced(bets, now)
        sports = {target.sport for target in [*pending, *late, *others]} | self._outage
        if not sports:
            return []
        listed = self._kickoffs(sports)
        moves = moved(pending, listed)
        later = moved(late, listed)
        if later:
            back = self._pending(rescheduled(bets, [*moves, *later]), now)
            read = {(target.bet.id, target.leg) for target in back}
            moves += [move for move in later if (move.target.bet.id, move.target.leg) in read]
        found = {(move.target.bet.id, move.target.leg) for move in moves}
        return moves + [
            move
            for move in moved(others, listed)
            if (move.target.bet.id, move.target.leg) not in found
            and (move.was > now or move.kickoff > now)
        ]

    def _kickoffs(self, sports: Collection[str]) -> dict[str, datetime]:
        """The kickoff of each game the odds provider lists for these sports, by its id. The
        list of games is free. Empty when it cannot be read, and the log's kickoffs stand.
        Once it can, an outage that lost a price has passed."""
        try:
            with self._odds() as source:
                listed = [event for sport in sorted(sports) for event in source.events(sport)]
        except OddsError as error:
            self.well = False
            line = (
                "The kickoffs in the log could not be checked against The Odds API's list of "
                f"games ({str(error).rstrip('.')}), so each game is read at the kickoff in "
                "the log."
            )
            if line != self._unlisted:
                self._say(line)
                self._unlisted = line
                self._announced = None
            return {}
        self._unlisted = None
        if self._outage:
            self._outage, self._read_failed = frozenset(), False
        return {event.event_id: event.kickoff for event in listed}

    def _reschedule(self, bets: list[Bet], moves: Sequence[Move], now: datetime) -> list[Bet]:
        """Keep the moved kickoffs in the log, say so, and give the bets as they are to be
        read: at their new kickoffs, whether or not the log could take them yet."""
        problem: BetsError | None = None
        try:
            made = keep_kickoffs(self._path, moves)
        except BetsError as error:
            # The owner may be part way through editing the log. The next look finds the
            # moves again, and writes them then.
            self.well = False
            problem, made = error, list(moves)
        # A move said while the log could not take it is not said again.
        news = [move for move in made if _mark(move) not in self._unkept]
        marks = {_mark(move) for move in moves}
        if problem is None:
            self._unkept -= marks
        else:
            self._unkept |= marks
        if news:
            to_read = {
                (target.bet.id, target.leg)
                for bet in rescheduled(bets, moves)
                for target in targets(bet, now)
            }
            self._say(_moved_text(news, now, problem, to_read, props=self._props))
            self._announced = None
        return rescheduled(bets, moves)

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
        """Read the prices due, and keep them. The read failed when no game asked for could be
        read, or the log could not keep the prices. One game's props that could not be read,
        beside prices that were, is said and is no problem of the watch's."""
        featured = [target for target in due if not target.by_game]
        props = [target for target in due if target.by_game]
        games = prop_reads(props, featured_markets(featured))
        reads = games if self._props else []
        unread: list[str] = []
        if props and not self._props:
            most = sum(credit_cost(read.markets, CONSENSUS_BOOKS) for read in games)
            unread.append(
                f"Not read: {by_game_count(props)}, which could cost up to "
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
            self._failed(given_up, stands=_final(error))
            self._say(
                f"Closing prices at {when(now, now.tzinfo)}: The Odds API could not be read "
                f"({str(error).rstrip('.')}). {_later(again, given_up)}"
            )
            return
        # A game whose props or alternate lines the provider would not answer gets its own
        # second try.
        answered = [target for target in reading if failure(target, failed) is None]
        missed: list[Missed] = []
        lost: list[Target] = []
        refused = False
        for target in reading:
            if (reason := failure(target, failed)) is not None:
                again, given_up = self._retry([target], now, final=_final(reason.error))
                lost += given_up
                refused = refused or _final(reason.error)
                minutes = int(RETRY.total_seconds() // 60)
                later = f". It is tried again in {minutes} minute" if again else ""
                missed.append(Missed(target, reason.message + later))
        try:
            result = self._keep(answered, missed, events, now)
        except BetsError as error:
            # The owner may be part way through editing the log. A read a minute later
            # costs the same credits again, and still beats no closing price.
            again, given_up = self._retry(answered, now, final=False)
            self._failed([*lost, *given_up], stands=True)
            self._say(
                f"Closing prices at {when(now, now.tzinfo)}: read, but not kept, because the "
                f"bet log cannot be read or written now. {error} {_later(again, given_up)}"
            )
            return
        if answered:
            self._read_failed, self._outage, self._lost = False, frozenset(), 0
        else:
            self._failed(lost, stands=refused)
        # A bet corrected during the read was priced as it now is, so it is done with that
        # way too, and starts afresh if it is corrected back.
        found = [each.target for each in result.missed if each not in missed]
        self._done.update(key(target) for target in [*answered, *result.captured, *found])
        result = replace(result, missed=self._read_again(result, now))
        self._note(result.bets)
        self._say(render_capture(result, now, usage, unread, steps=COMMANDS))

    def _read_again(self, result: Capture, now: datetime) -> list[Missed]:
        """What was missed, with when each bet and leg is read again whose book may show its
        price by then: halfway to its kickoff, if that is no sooner than a failed read is.

        A parlay's leg is not, once another leg that is not read again leaves the parlay without
        a closing price."""

        def halfway(target: Target) -> datetime:
            return now + ((target.pick.kickoff or now) - now) / 2

        chosen = [
            miss.target
            for miss in result.missed
            if miss.may_return
            and halfway(miss.target) - now >= RETRY
            and self._more.get(key(miss.target), 0) < MORE_READS
        ]
        to_read = {
            (target.bet.id, target.leg) for target in [*chosen, *self._pending(result.bets, now)]
        }
        without = {
            bet.id
            for bet in result.bets
            for number, leg in enumerate(bet.legs)
            if gives_no_close(leg) and (bet.id, number) not in to_read
        }
        times: dict[Key, datetime] = {}
        for target in chosen:
            if target.bet.id in without:
                continue
            this = key(target)
            times[this] = self._retry_at[this] = halfway(target)
            self._more[this] = self._more.get(this, 0) + 1
            self._done.discard(this)
            # If that read fails, it has a second try of its own.
            self._tries.pop(this, None)
        return [replace(miss, again=times.get(key(miss.target))) for miss in result.missed]

    def _failed(self, given_up: Sequence[Target], *, stands: bool) -> None:
        """Know that a read of prices failed, and what it was given up for. That is a problem
        until a read goes well if it `stands`, as when the credits are used up or the log
        cannot keep a price: the list of games answers all the same."""
        self._read_failed = True
        if not given_up:
            return
        if not self._outage:
            self._lost += 1
        if stands or self._lost >= LOST_IN_A_ROW:
            self._outage = frozenset()
        else:
            self._outage |= {target.sport for target in given_up}

    def _keep(
        self,
        answered: Sequence[Target],
        missed: Sequence[Missed],
        events: list[Event],
        now: datetime,
    ) -> Capture:
        """Keep the prices read in the log as it is now, as `bets close` does: a bet added
        or settled during the read is kept as the owner left it, and a bet settled
        meanwhile gets no closing price."""
        result = keep_closes(self._path, answered, events, now)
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


def _mark(move: Move) -> Key:
    """A move by its bet or leg and its new kickoff."""
    number, placed, leg, _, side = key(move.target)
    return (number, placed, leg, move.kickoff, side)


def _moved_text(
    moves: Sequence[Move],
    now: datetime,
    problem: BetsError | None,
    to_read: Collection[tuple[int, int | None]],
    *,
    props: bool,
) -> str:
    """The games that moved, a line each, and whether the log has their new kickoffs.
    A closing price is read for the bets and legs in `to_read` alone, by their numbers, and for
    player props and alternate lines only with `props`."""
    games: dict[tuple[str | None, datetime, datetime], list[Target]] = {}
    for move in moves:
        game = (move.target.pick.event_id, move.was, move.kickoff)
        games.setdefault(game, []).append(move.target)
    lines = []
    for (_, was, kickoff), chosen in games.items():
        line = (
            f"{chosen[0].pick.event} moved from {when(was, now.tzinfo)} to "
            f"{when(kickoff, now.tzinfo)}"
        )
        if kickoff <= now:
            lines.append(f"{line}, and has kicked off. Not read: {names(chosen)}.")
            continue
        never = [target for target in chosen if (target.bet.id, target.leg) not in to_read]
        closing = [target for target in chosen if target not in never]
        read = [target for target in closing if props or not target.by_game]
        left = [target for target in closing if target not in read]
        lines.append(
            " ".join(
                [
                    f"{line}.",
                    *([f"Read before the new kickoff: {names(read)}."] if read else []),
                    *([f"Not read without --props: {names(left)}."] if left else []),
                    *([f"No closing price is read for {names(never)}."] if never else []),
                ]
            )
        )
    one = len(games) == 1
    if problem is None:
        lines.append(f"The log now has the new {'kickoff' if one else 'kickoffs'}.")
    else:
        lines.append(
            f"The bet log cannot be changed now, so the new "
            f"{'kickoff is' if one else 'kickoffs are'} written to it at the next look. {problem}"
        )
    return "\n".join(lines)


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
