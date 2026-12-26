"""A league's transactions, read from Sleeper week by week.

Sleeper's documented transactions call answers for one week of a league with every trade,
waiver claim and free-agent move. The reviews of the trades and the waiver moves both read
it, from the first week to the last finished one.

A transaction is placed in time by when Sleeper says it went through. One Sleeper gives no
time is placed just before the first game of the week it lists it under, by nflverse's
schedule (`involving`, `later`, `made_before`), and a player it got counts from that week
(`counts_from`). Sleeper lists many moves made after a week's games under that week, so a
player such a transaction let go still counts for that week wherever its matchups show him on
the roster (`stops_from`). No week counts for two of a roster's stints with a player
(`stint`).
"""

import math
from collections import deque
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from itertools import chain

from sportstools.sleeper import SleeperClient
from sportstools.sleeper.models import FREE_AGENT, WAIVER, League, Transaction


def _order(
    transaction: Transaction, starts: Mapping[int, datetime | None]
) -> tuple[float, int, int]:
    """Where a transaction sits among the others, by `starts`, which gives when each week's
    first game kicked off.

    One with a time sits at it. One without sits just before the first game of the week
    Sleeper lists it under, or, where the schedule gives that week's games no time, of the
    first later week whose games have one: after every transaction made before that game, and
    before one made at it. It sits after every transaction with a time when no such week was
    read, and before every one when Sleeper lists it under no week.
    """
    made, leg = transaction.made, transaction.leg
    if made is not None:
        return (made.timestamp(), 1, leg or 0)
    if leg is None:
        return (-math.inf, 0, 0)
    kickoff = next(
        (start for week, start in sorted(starts.items()) if week >= leg and start is not None),
        None,
    )
    return (kickoff.timestamp() if kickoff else math.inf, 0, leg)


def league_transactions(
    client: SleeperClient, league: League, weeks: Sequence[int]
) -> dict[int, list[Transaction]]:
    """Every transaction of the league, by the week Sleeper lists it under.

    The weeks read run from week 1 to the last week given. A transaction listed under
    more than one week is kept under the first.
    """
    seen: set[str] = set()
    listed: dict[int, list[Transaction]] = {}
    for week in range(1, max(weeks, default=0) + 1):
        kept = []
        for transaction in client.transactions(league.league_id, week):
            if transaction.transaction_id not in seen:
                seen.add(transaction.transaction_id)
                kept.append(transaction)
        listed[week] = kept
    return listed


def settled_before(
    listed: Mapping[int, Sequence[Transaction]], moment: datetime | None
) -> dict[int, list[Transaction]]:
    """The transactions, by week, without the waiver claims and free-agent moves, complete
    or failed, that went through or failed once `moment` had come, whatever week Sleeper
    lists them under.

    A claim or move Sleeper gives no time is kept, as is every trade, and every transaction
    when `moment` is None.
    """
    return {
        week: [
            transaction
            for transaction in transactions
            if moment is None
            or transaction.type not in (WAIVER, FREE_AGENT)
            or transaction.made is None
            or transaction.made < moment
        ]
        for week, transactions in listed.items()
    }


def later(
    transaction: Transaction, than: Transaction, starts: Mapping[int, datetime | None]
) -> bool:
    """Whether a transaction went through after another, by when Sleeper says they did.

    One without a time is placed just before the first game of the week Sleeper lists it
    under, by `starts` (`_order`). Two such transactions listed under the same week went
    through together.
    """
    return _order(transaction, starts) > _order(than, starts)


def made_before(
    transaction: Transaction, moment: datetime | None, starts: Mapping[int, datetime | None]
) -> bool:
    """Whether a transaction went through before `moment`, by when Sleeper says it did. Every
    one did when `moment` is None.

    One without a time is placed as `later` places it, just before the first game of the
    week Sleeper lists it under, so one placed at `moment` went through before it.
    """
    if moment is None:
        return True
    at, timed, _ = _order(transaction, starts)
    return at < moment.timestamp() or (at == moment.timestamp() and not timed)


def in_order(
    transactions: Iterable[Transaction], starts: Mapping[int, datetime | None]
) -> list[Transaction]:
    """The transactions in the order they went through (`later`)."""
    return sorted(transactions, key=lambda transaction: _order(transaction, starts))


def first_week_after(transaction: Transaction, starts: Mapping[int, datetime | None]) -> int | None:
    """The first of the weeks read whose first game kicked off after a transaction went
    through, by `starts`, which gives when each week's first game kicked off. None when every
    one of them had kicked off by then.

    Sleeper lists many moves made after a week's games under that week, so the week it lists
    one under is not taken alone. It decides for a transaction Sleeper gives no time. Where a
    week's games have no time, so that the week may have kicked off before the transaction or
    after it, it decides among the weeks that can be the first after it.
    """
    made = transaction.made
    if made is None:
        return transaction.leg
    leg = transaction.leg or 0
    # The first of the weeks with no time since the last that kicked off before the move.
    unsure: int | None = None
    for week in sorted(starts):
        start = starts[week]
        if start is None:
            unsure = week if unsure is None else unsure
        elif start > made:
            return week if unsure is None else min(max(leg, unsure), week)
        else:
            unsure = None
    return None if unsure is None else max(leg, unsure)


def counts_from(transaction: Transaction, starts: Mapping[int, datetime | None]) -> int | None:
    """The first week a transaction counts from, for a player it got and for the weeks it is
    graded on: the first of the weeks read whose first game kicked off after it
    (`first_week_after`). None when every one of them had kicked off by then.

    For a transaction Sleeper gives no time it is the week Sleeper lists it under, where it
    is placed just before that week's first game. One Sleeper lists under no week either
    counts from the first week read.
    """
    if transaction.made is None and transaction.leg is None:
        return min(starts, default=None)
    return first_week_after(transaction, starts)


def stops_from(transaction: Transaction, starts: Mapping[int, datetime | None]) -> int | None:
    """The first week a player a transaction let go no longer counts for the roster that let
    him go: the first of the weeks read whose first game kicked off after it
    (`first_week_after`). None when every one of them had kicked off by then.

    For a transaction Sleeper gives no time it is the week after the one Sleeper lists it
    under. Sleeper lists many moves made after a week's games under that week, and the week's
    matchups show the roster it was played with, so they decide whether he counts for it.
    """
    if transaction.made is None and transaction.leg is not None:
        return transaction.leg + 1
    return first_week_after(transaction, starts)


@dataclass(frozen=True)
class Stint:
    """The weeks a transaction that got a player counts for him: from `since` up to `until`,
    the first week it no longer does. No week when `since` is None, and every week from
    `since` on when `until` is None."""

    since: int | None
    until: int | None = None

    def weeks(self, weeks: Iterable[int]) -> list[int]:
        """The weeks of `weeks` the stint counts for."""
        since, until = self.since, self.until
        if since is None:
            return []
        return [week for week in weeks if week >= since and (until is None or week < until)]


def _gets(transaction: Transaction, player_id: str, roster_id: int) -> bool:
    return transaction.is_complete and transaction.adds.get(player_id) == roster_id


def _lets_go(transaction: Transaction, player_id: str, roster_id: int) -> bool:
    return (
        transaction.is_complete
        and transaction.leg is not None
        and transaction.drops.get(player_id) == roster_id
    )


def _unsure(first: Transaction, second: Transaction) -> bool:
    """Whether two transactions could have gone through either way round: Sleeper lists them
    under the same week, and one of them has no time."""
    return first.leg == second.leg and None in (first.made, second.made)


def _held_before(
    rostered: Collection[int],
    starts: Mapping[int, datetime | None],
    leg: int | None,
    next_from: int | None,
) -> bool | None:
    """Whether the roster had the player from before its first move of his, by the matchups,
    for two moves of his listed under week `leg` that could have gone either way round. None
    when no week read can tell.

    It had him if the matchups list him on the roster in a week read before `leg`, or in one
    after it and before `next_from`, the week the next of his moves counts from: a roster that
    had him before a drop and a pickup again had him after them, and one that got him and let
    him go had him in neither.
    """
    week = leg or 0
    telling = [
        read
        for read in starts
        if read < week or (week < read and (next_from is None or read < next_from))
    ]
    return any(read in rostered for read in telling) if telling else None


def _stops(
    let_go: Transaction, following: Iterable[Transaction], starts: Mapping[int, datetime | None]
) -> int | None:
    """The first week a transaction that let a player go stops a stint from (`stops_from`).

    For one without a time it is no later than the first week of the transaction that got
    him next, `following` holding those after it: it went through before that one did.
    """
    until = stops_from(let_go, starts)
    after = next(iter(following), None)
    if let_go.made is not None or after is None or until is None:
        return until
    first = counts_from(after, starts)
    return until if first is None else min(until, first)


def _settle(
    moves: list[Transaction],
    index: int,
    gets: Callable[[Transaction], bool],
    had: Callable[[int | None, Sequence[Transaction]], bool | None],
) -> None:
    """Put the two moves of a player's at `index` in the order they went through, where the
    times cannot tell: one that let him go and one that got him, listed under the same week
    with one of them without a time (`_unsure`). The one that let him go went first where the
    roster had him then (`had`), and the one that got him where it did not. Where nothing
    tells, they stay in the order they are placed in."""
    if index + 1 >= len(moves):
        return
    first, second = moves[index], moves[index + 1]
    if gets(first) == gets(second) or not _unsure(first, second):
        return
    went = had(first.leg, moves[index + 2 :])
    if went is not None and gets(first) == went:
        moves[index], moves[index + 1] = second, first


def _since(got: Transaction, ended: int, starts: Mapping[int, datetime | None]) -> int | None:
    first = counts_from(got, starts)
    return None if first is None else max(first, ended)


def stint(  # noqa: PLR0913 - the weeks on the roster are optional and named
    listed: Mapping[int, Sequence[Transaction]],
    player_id: str,
    roster_id: int,
    got: Transaction,
    starts: Mapping[int, datetime | None],
    *,
    rostered: Collection[int] = (),
) -> Stint:
    """The weeks a roster had a player for a transaction that got him, `got`: from the first
    week it counts from (`counts_from`) up to the first week the roster no longer had him once
    it next dropped him or traded him away (`stops_from`). `starts` gives the weeks read and
    when each one's first game kicked off, and `rostered` the weeks Sleeper's matchups list
    him on the roster.

    The roster's transactions that got him, `got` among them, and those that let him go are
    read in the order they went through (`involving`). Each one that let him go ends the
    earliest of his stints still open, or, with none open, the one he was on the roster for
    before, such as from the draft. A stint counts no week before the ones ahead of it ended,
    and one that let him go without a time ends a stint no later than the next one begins, so
    no week counts for two of them. A stint still open after the last of them counts through
    the weeks read, and one behind it counts for no week.

    Where the next two are one that let him go and one that got him, listed under the same
    week with one of them without a time (`_unsure`), the times cannot tell which went first.
    With a stint of his still open it makes no difference, since the one that let him go ends
    that stint either way. Otherwise the one that let him go went first where the roster had
    him from before (`_held_before`), as it cannot once it has let him go, and the one that got
    him went first where it did not. Where nothing tells, they stay in the order placed.

    A team's lineup credit for a player it acquired runs over these weeks, so that getting
    him back later does not count a week twice.
    """
    found = involving(listed, roster_id, starts)
    if all(transaction.transaction_id != got.transaction_id for transaction in found):
        found = sorted([*found, got], key=lambda transaction: _order(transaction, starts))

    def gets(transaction: Transaction) -> bool:
        return transaction.transaction_id == got.transaction_id or _gets(
            transaction, player_id, roster_id
        )

    def had(leg: int | None, after: Sequence[Transaction]) -> bool | None:
        """Whether the roster had him from before two moves of his listed under week `leg`,
        with `after` holding his moves that follow them. Not once it had let him go."""
        if ended != 0:
            return False
        then = next(
            ((counts_from if gets(move) else stops_from)(move, starts) for move in after), None
        )
        return _held_before(rostered, starts, leg, then)

    moves = [move for move in found if gets(move) or _lets_go(move, player_id, roster_id)]
    # The week the stints ahead had ended by, 0 before any ended.
    ended = 0
    waiting: deque[Transaction] = deque()
    index = 0
    while index < len(moves):
        _settle(moves, index, gets, had)
        transaction = moves[index]
        index += 1
        if gets(transaction):
            waiting.append(transaction)
            continue
        held = waiting.popleft() if waiting else None
        following = chain(waiting, filter(gets, moves[index:]))
        until = _stops(transaction, following, starts)
        if held is not None and held.transaction_id == got.transaction_id:
            return Stint(_since(got, ended, starts), until)
        if until is None:
            # It never ended, so no week read is left for the stints behind it.
            return Stint(None)
        ended = max(ended, until)
    if waiting and waiting[0].transaction_id == got.transaction_id:
        return Stint(_since(got, ended, starts))
    return Stint(None)


def involving(
    listed: Mapping[int, Sequence[Transaction]],
    roster_id: int,
    starts: Mapping[int, datetime | None],
) -> list[Transaction]:
    """The transactions a roster was in, in the order they went through (`later`)."""
    found = (
        transaction
        for transactions in listed.values()
        for transaction in transactions
        if roster_id in transaction.roster_ids
    )
    return in_order(found, starts)
