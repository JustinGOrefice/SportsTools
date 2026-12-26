"""A league's transactions, read from Sleeper week by week.

Sleeper's documented transactions call answers for one week of a league with every trade,
waiver claim and free-agent move. The reviews of the trades and the waiver moves both read
it, from the first week to the last finished one.
"""

from collections.abc import Mapping, Sequence
from datetime import datetime

from sportstools.sleeper import SleeperClient
from sportstools.sleeper.models import FREE_AGENT, WAIVER, League, Transaction


def _order(transaction: Transaction) -> tuple[float, int]:
    made = transaction.made
    return (made.timestamp() if made else 0.0, transaction.leg or 0)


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


def later(transaction: Transaction, than: Transaction) -> bool:
    """Whether a transaction went through after another, by when Sleeper says they did.

    One without a date counts as before every dated one.
    """
    return _order(transaction) > _order(than)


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


def let_go(
    listed: Mapping[int, Sequence[Transaction]],
    player_id: str,
    roster_id: int,
    after: Transaction,
    starts: Mapping[int, datetime | None],
) -> int | None:
    """The first week a roster no longer had a player, once it next dropped him or traded him
    away after a transaction: the first of the weeks read whose first game kicked off after
    that move went through (`first_week_after`).

    None when it kept him through the weeks read, or let him go once the last of them had
    kicked off. A team's lineup credit for a player it acquired stops there, so that getting
    him back later does not count the weeks twice. Which move came next goes by `later`, so a
    move without a time, which it takes as made before every move with one, is never the next
    after a transaction with a time.
    """
    for transaction in involving(listed, roster_id):
        if (
            later(transaction, after)
            and transaction.is_complete
            and transaction.leg is not None
            and transaction.drops.get(player_id) == roster_id
        ):
            return first_week_after(transaction, starts)
    return None


def involving(listed: Mapping[int, Sequence[Transaction]], roster_id: int) -> list[Transaction]:
    """The transactions a roster was in, in the order they went through."""
    found = [
        transaction
        for transactions in listed.values()
        for transaction in transactions
        if roster_id in transaction.roster_ids
    ]
    return sorted(found, key=_order)
