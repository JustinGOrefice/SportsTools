"""Reading a league's transactions week by week, from a stand-in for Sleeper."""

from datetime import UTC, datetime, timedelta

from sportstools.review.transactions import (
    first_week_after,
    involving,
    later,
    league_transactions,
    let_go,
    settled_before,
)
from sportstools.sleeper.models import League, Transaction
from tests.fakes import FakeSleeper, league_json
from tests.review.trade_builders import (
    SWAP_ID,
    TRADE_ID,
    kickoff,
    millis,
    trade_sleeper,
    transaction_json,
    transactions_path,
)

# When each week's first game kicks off, for the weeks read: weeks 1 to 17, as in a league
# whose last week is week 17. Week 18 is never read.
STARTS: dict[int, datetime | None] = {week: kickoff(week) for week in range(1, 18)}


def league() -> League:
    return League.model_validate(league_json())


def drop(week: int, moment: datetime | None) -> Transaction:
    """A free-agent move of the test manager's dropping Flex Option, listed under `week`."""
    return Transaction.model_validate(
        transaction_json(
            str(week),
            week,
            type="free_agent",
            status_updated=millis(moment) if moment else None,
            roster_ids=[1],
            drops={"108": 1},
        )
    )


def after_week(week: int, **since: float) -> datetime:
    """Some time after the first game of a week kicked off."""
    return kickoff(week) + timedelta(**since)


def test_every_week_up_to_the_last_given_is_read_once() -> None:
    sleeper = trade_sleeper()

    listed = league_transactions(sleeper.client(), league(), [3, 5])

    assert sorted(listed) == [1, 2, 3, 4, 5]
    assert [request for request in sleeper.requests if "/transactions/" in request] == [
        transactions_path(week) for week in (1, 2, 3, 4, 5)
    ]
    assert [transaction.transaction_id for transaction in listed[1]] == [
        SWAP_ID,
        "600000000000000003",
    ]


def test_a_transaction_listed_under_two_weeks_is_kept_under_the_first() -> None:
    sleeper = trade_sleeper()

    listed = league_transactions(sleeper.client(), league(), [14])

    assert [transaction.transaction_id for transaction in listed[10]] == [
        "600000000000000004",
        TRADE_ID,
        "600000000000000005",
    ]
    assert listed[11] == []


def test_no_week_means_nothing_is_read() -> None:
    sleeper = trade_sleeper()

    assert league_transactions(sleeper.client(), league(), []) == {}
    assert sleeper.requests == []


def test_the_owners_transactions_are_ordered_by_when_they_went_through() -> None:
    sleeper = trade_sleeper()
    october = millis(datetime(2026, 10, 1, tzinfo=UTC))
    sleeper.routes[transactions_path(2)] = [
        transaction_json("9", 2, status_updated=october, roster_ids=[1]),
        transaction_json("8", 2, roster_ids=[1]),
    ]

    found = involving(league_transactions(sleeper.client(), league(), [14]), 1)

    # Transactions without a date come first, in the order of their weeks: the week 1
    # waiver claim, "8" and the failed week 10 trade. The dated ones follow in order.
    assert [transaction.transaction_id for transaction in found] == [
        "600000000000000003",
        "8",
        "600000000000000004",
        SWAP_ID,
        "9",
        TRADE_ID,
    ]


def test_let_go_finds_the_week_the_roster_next_dropped_the_player() -> None:
    october = millis(datetime(2026, 10, 1, tzinfo=UTC))
    november = millis(datetime(2026, 11, 1, tzinfo=UTC))
    got = Transaction.model_validate(
        transaction_json("1", 4, status_updated=october, adds={"108": 1}, drops={"108": 2})
    )
    listed = {
        # Before the trade: counts for nothing.
        2: [Transaction.model_validate(transaction_json("0", 2, drops={"108": 1}))],
        6: [
            # The rival dropping him, and a failed drop of the owner's, do not end it.
            Transaction.model_validate(transaction_json("2", 6, roster_ids=[2], drops={"108": 2})),
            Transaction.model_validate(
                transaction_json("3", 6, status="failed", roster_ids=[1], drops={"108": 1})
            ),
        ],
        8: [
            Transaction.model_validate(
                transaction_json(
                    "4",
                    8,
                    type="free_agent",
                    status_updated=november,
                    roster_ids=[1],
                    drops={"108": 1},
                    adds={"109": 1},
                )
            )
        ],
        9: [
            Transaction.model_validate(transaction_json("5", 9, drops={"108": 1}, adds={"108": 2}))
        ],
    }

    assert let_go(listed, "108", 1, got, STARTS) == 8
    assert let_go(listed, "109", 1, got, STARTS) is None
    assert let_go({}, "108", 1, got, STARTS) is None
    # Made after week 8's game, and listed under it, the drop leaves him week 8.
    listed[8] = [drop(8, after_week(8, days=2))]
    assert let_go(listed, "108", 1, got, STARTS) == 9


def test_a_move_takes_effect_from_the_first_week_that_kicked_off_after_it() -> None:
    tuesday = after_week(6, days=2)
    # Sleeper lists a move made on the Tuesday after a week's games under that week or the next.
    assert first_week_after(drop(6, tuesday), STARTS) == 7
    assert first_week_after(drop(7, tuesday), STARTS) == 7
    # Made at the week's first kickoff, or during its games, the week had begun.
    assert first_week_after(drop(6, after_week(6)), STARTS) == 7
    assert first_week_after(drop(6, after_week(6, hours=3)), STARTS) == 7
    assert first_week_after(drop(6, after_week(6, seconds=-1)), STARTS) == 6
    # After the last week read had kicked off: no week, though week 18 is still to come.
    assert first_week_after(drop(17, after_week(17, days=2)), STARTS) is None
    # Without a time, the week Sleeper lists it under.
    assert first_week_after(drop(6, None), STARTS) == 6
    assert first_week_after(drop(6, None), {}) == 6
    assert first_week_after(drop(6, tuesday), {}) is None


def test_a_week_without_a_time_leaves_the_week_to_sleeper_where_it_cannot_tell() -> None:
    starts = STARTS | {7: None}
    tuesday = after_week(6, days=2)
    # Week 7 may have kicked off before the move or after it, and week 8 kicked off after it.
    assert first_week_after(drop(7, tuesday), starts) == 7
    assert first_week_after(drop(8, tuesday), starts) == 8
    # Week 6 kicked off before it, so the week is week 7 at the earliest and week 8 at the
    # latest, whatever week Sleeper lists it under.
    assert first_week_after(drop(6, tuesday), starts) == 7
    assert first_week_after(drop(9, tuesday), starts) == 8
    # Once week 8 had kicked off, week 7 had too.
    assert first_week_after(drop(8, after_week(8, days=2)), starts) == 9
    # With no time for the last weeks read, after every week with one.
    trailing = STARTS | {16: None, 17: None}
    assert first_week_after(drop(17, after_week(15, days=2)), trailing) == 17
    assert first_week_after(drop(15, after_week(15, days=2)), trailing) == 16


def test_later_goes_by_the_date_and_then_the_week() -> None:
    october = millis(datetime(2026, 10, 1, tzinfo=UTC))
    dated = Transaction.model_validate(transaction_json("1", 4, status_updated=october))
    next_day = Transaction.model_validate(
        transaction_json("2", 4, status_updated=october + 86_400_000)
    )
    undated = Transaction.model_validate(transaction_json("3", 9))

    assert later(next_day, dated)
    assert not later(dated, next_day)
    assert not later(dated, dated)
    # Without a date a transaction counts as before every dated one, whatever its week.
    assert later(dated, undated)
    assert not later(undated, dated)


def test_involving_keeps_the_transactions_of_one_roster() -> None:
    mine = Transaction.model_validate(transaction_json("1", 1, roster_ids=[1, 2]))
    theirs = Transaction.model_validate(transaction_json("2", 1, roster_ids=[2, 3]))
    sleeper = FakeSleeper()

    assert involving({1: [mine, theirs]}, 1) == [mine]
    assert involving({1: [mine, theirs]}, 3) == [theirs]
    assert involving({}, 1) == []
    assert sleeper.requests == []


def test_claims_and_moves_settled_once_a_moment_came_are_left_out() -> None:
    moment = datetime(2026, 12, 8, 1, 15, tzinfo=UTC)
    at = millis(moment)

    def made(transaction_id: str, **fields: object) -> Transaction:
        return Transaction.model_validate(transaction_json(transaction_id, 13, **fields))

    before = made("1", type="waiver", status_updated=at - 1)
    on_the_dot = made("2", type="free_agent", status_updated=at)
    failed_after = made("3", type="waiver", status="failed", status_updated=at + 1)
    # Without the time its status changed, the time it was proposed is read.
    made_after = made("4", type="free_agent", created=at + 1)
    undated = made("5", type="waiver")
    trade = made("6", status_updated=at + 1)
    listed = {12: [before], 13: [on_the_dot, failed_after, made_after, undated, trade]}

    kept = settled_before(listed, moment)

    ids = {week: [found.transaction_id for found in kept_in] for week, kept_in in kept.items()}
    assert ids == {12: ["1"], 13: ["5", "6"]}
    every = settled_before(listed, None)
    assert every == listed
