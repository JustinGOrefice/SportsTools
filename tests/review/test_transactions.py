"""Reading a league's transactions week by week, from a stand-in for Sleeper."""

import random
from collections import Counter
from datetime import UTC, datetime, timedelta

import pytest

from sportstools.review.transactions import (
    Stint,
    counts_from,
    first_week_after,
    in_order,
    involving,
    later,
    league_transactions,
    made_before,
    settled_before,
    stint,
    stops_from,
)
from sportstools.sleeper.models import League, Transaction
from tests.fakes import FakeSleeper, league_json
from tests.review.trade_builders import (
    SWAP_ID,
    TRADE_ID,
    kickoff,
    millis,
    owner_move,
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

    found = involving(league_transactions(sleeper.client(), league(), [14]), 1, STARTS)

    # Each transaction without a time sits just before the first game of the week it is
    # listed under: the week 1 waiver claim, "8" and the failed week 10 trade.
    assert [transaction.transaction_id for transaction in found] == [
        SWAP_ID,
        "600000000000000003",
        "8",
        "9",
        "600000000000000004",
        TRADE_ID,
    ]


def test_a_stint_runs_to_the_week_the_roster_next_dropped_the_player() -> None:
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

    found = [
        stint(listed, "108", 1, got, STARTS),
        stint(listed, "109", 1, got, STARTS),
        stint({}, "108", 1, got, STARTS),
    ]
    assert found == [Stint(4, 8), Stint(4), Stint(4)]
    # Made after week 8's game, and listed under it, the drop leaves him week 8.
    listed[8] = [drop(8, after_week(8, days=2))]
    after_the_games = stint(listed, "108", 1, got, STARTS)
    assert after_the_games == Stint(4, 9)


@pytest.mark.parametrize(
    ("listed_under", "moment", "starts", "expected"),
    [
        # Sleeper lists a move made on the Tuesday after a week's games under that week or the
        # next one.
        pytest.param(6, after_week(6, days=2), STARTS, 7, id="after week 6, listed under it"),
        pytest.param(7, after_week(6, days=2), STARTS, 7, id="after week 6, listed under 7"),
        # Made at the week's first kickoff, or during its games, the week had begun.
        pytest.param(6, after_week(6), STARTS, 7, id="at week 6's first kickoff"),
        pytest.param(6, after_week(6, hours=3), STARTS, 7, id="during week 6's games"),
        pytest.param(6, after_week(6, seconds=-1), STARTS, 6, id="just before week 6's games"),
        # Once the last week read had kicked off there is no week, though week 18 is to come.
        pytest.param(17, after_week(17, days=2), STARTS, None, id="after the last week read"),
        pytest.param(6, after_week(6, days=2), {}, None, id="with no week read"),
        # Without a time, the week Sleeper lists it under.
        pytest.param(6, None, STARTS, 6, id="without a time"),
        pytest.param(6, None, {}, 6, id="without a time or a week read"),
    ],
)
def test_a_move_takes_effect_from_the_first_week_that_kicked_off_after_it(
    listed_under: int,
    moment: datetime | None,
    starts: dict[int, datetime | None],
    expected: int | None,
) -> None:
    found = first_week_after(drop(listed_under, moment), starts)

    assert found == expected


# The weeks read, with no time for week 7's games, or for weeks 16 and 17's.
NO_WEEK_7 = STARTS | {7: None}
NO_LAST_WEEKS = STARTS | {16: None, 17: None}


@pytest.mark.parametrize(
    ("listed_under", "moment", "starts", "expected"),
    [
        # After week 6's games, week 7 may have kicked off before the move or after it, and
        # week 8 kicked off after it, so the week Sleeper lists it under decides.
        pytest.param(7, after_week(6, days=2), NO_WEEK_7, 7, id="listed under week 7"),
        pytest.param(8, after_week(6, days=2), NO_WEEK_7, 8, id="listed under week 8"),
        # Week 6 kicked off before it, so the week is week 7 at the earliest and week 8 at the
        # latest, whatever week Sleeper lists it under.
        pytest.param(6, after_week(6, days=2), NO_WEEK_7, 7, id="listed under week 6"),
        pytest.param(9, after_week(6, days=2), NO_WEEK_7, 8, id="listed under week 9"),
        # Once week 8 had kicked off, week 7 had too.
        pytest.param(8, after_week(8, days=2), NO_WEEK_7, 9, id="after week 8's games"),
        # After the last week with a time, the weeks without one may all be after it.
        pytest.param(17, after_week(15, days=2), NO_LAST_WEEKS, 17, id="listed under week 17"),
        pytest.param(15, after_week(15, days=2), NO_LAST_WEEKS, 16, id="listed under week 15"),
    ],
)
def test_a_week_without_a_time_leaves_the_week_to_sleeper_where_it_cannot_tell(
    listed_under: int,
    moment: datetime,
    starts: dict[int, datetime | None],
    expected: int,
) -> None:
    found = first_week_after(drop(listed_under, moment), starts)

    assert found == expected


def test_later_goes_by_the_time() -> None:
    october = millis(datetime(2026, 10, 1, tzinfo=UTC))
    dated = Transaction.model_validate(transaction_json("1", 4, status_updated=october))
    next_day = Transaction.model_validate(
        transaction_json("2", 4, status_updated=october + 86_400_000)
    )

    found = [
        later(next_day, dated, STARTS),
        later(dated, next_day, STARTS),
        later(dated, dated, STARTS),
    ]

    assert found == [True, False, False]


@pytest.mark.parametrize(
    ("listed_under", "starts", "before", "after"),
    [
        # Just before week 6's first game: after a move made a second before it, and before
        # one made at it or after the week's games, whatever week those are listed under.
        pytest.param(6, STARTS, after_week(6, seconds=-1), after_week(6), id="its week's game"),
        pytest.param(6, STARTS, after_week(5, days=2), after_week(6, days=2), id="its week"),
        # Where week 7's games have no time, just before week 8's first game.
        pytest.param(7, NO_WEEK_7, after_week(6, days=6), after_week(8), id="no time for it"),
        # With no week from it on that has a time, after every move with one.
        pytest.param(16, NO_LAST_WEEKS, after_week(17, days=2), None, id="no later time"),
    ],
)
def test_a_transaction_without_a_time_sits_just_before_its_week_s_first_game(
    listed_under: int,
    starts: dict[int, datetime | None],
    before: datetime,
    after: datetime | None,
) -> None:
    undated, earlier = drop(listed_under, None), drop(listed_under, before)
    # Each pair asks whether the second is later than the first, then the other way round.
    pairs = [(earlier, undated)]
    if after is not None:
        pairs.append((undated, drop(listed_under, after)))

    found = [
        (later(second, first, starts), later(first, second, starts)) for first, second in pairs
    ]

    assert found == [(True, False)] * len(pairs)


def test_transactions_without_a_time_go_by_their_weeks() -> None:
    week_6, week_7, also_6 = drop(6, None), drop(7, None), drop(6, None)
    unlisted = Transaction.model_validate(transaction_json("0", 1) | {"leg": None})
    preseason = drop(1, kickoff(1) - timedelta(days=60))

    by_week = [later(week_7, week_6, STARTS), later(week_6, week_7, STARTS)]
    # Two listed under the same week went through together.
    together = [later(week_6, also_6, STARTS), later(also_6, week_6, STARTS)]
    # One listed under no week comes before every other.
    first = [later(preseason, unlisted, STARTS), later(week_6, unlisted, STARTS)]

    assert (by_week, together, first) == ([True, False], [False, False], [True, True])


def test_made_before_goes_by_the_time_and_places_one_without_a_time_at_its_week() -> None:
    moment = kickoff(6)
    timed = [drop(6, moment + timedelta(milliseconds=apart)) for apart in (-1, 0, 1)]
    # Placed just before week 6's first game, and week 7's.
    untimed = [drop(6, None), drop(7, None)]

    found = [made_before(transaction, moment, STARTS) for transaction in (*timed, *untimed)]
    # Every one went through before no moment.
    unbounded = made_before(drop(17, after_week(17, days=2)), None, STARTS)

    # One made at the moment did not go through before it, and one placed there did.
    assert found == [True, False, False, True, False]
    assert unbounded


def test_in_order_puts_transactions_in_the_order_they_went_through() -> None:
    def made(transaction_id: str, week: int, moment: datetime | None) -> Transaction:
        return Transaction.model_validate(
            transaction_json(
                transaction_id, week, status_updated=millis(moment) if moment else None
            )
        )

    transactions = [
        made("after week 6", 6, after_week(6, days=2)),
        made("week 7, no time", 7, None),
        made("before week 6", 7, after_week(6, days=-3)),
        made("week 6, no time", 6, None),
    ]

    found = [transaction.transaction_id for transaction in in_order(transactions, STARTS)]

    assert found == ["before week 6", "week 6, no time", "after week 6", "week 7, no time"]


@pytest.mark.parametrize(
    ("moment", "listed_under", "starts", "counts", "stops"),
    [
        # With a time, both are the first week that kicked off after it.
        pytest.param(after_week(6, days=2), 6, STARTS, 7, 7, id="after week 6's games"),
        pytest.param(after_week(6, days=-3), 6, STARTS, 6, 6, id="before week 6's games"),
        pytest.param(after_week(17, days=2), 17, STARTS, None, None, id="after the last week"),
        pytest.param(after_week(8, days=2), 8, NO_WEEK_7, 9, 9, id="after a week with no time"),
        # Without one, placed just before the week's first game: a player got counts from that
        # week, and one let go still counts for it where its matchups list him.
        pytest.param(None, 6, STARTS, 6, 7, id="without a time"),
        pytest.param(None, 17, STARTS, 17, 18, id="without a time in the last week"),
        pytest.param(None, None, STARTS, 1, None, id="without a time or a week"),
        pytest.param(None, None, {}, None, None, id="without a week read"),
    ],
)
def test_the_week_a_transaction_starts_and_stops_a_stint_from(
    moment: datetime | None,
    listed_under: int | None,
    starts: dict[int, datetime | None],
    counts: int | None,
    stops: int | None,
) -> None:
    transaction = drop(1, moment).model_copy(update={"leg": listed_under})

    found = (counts_from(transaction, starts), stops_from(transaction, starts))

    assert found == (counts, stops)


def gets(transaction_id: str, week: int, moment: datetime | None) -> Transaction:
    """A free-agent move of the test manager's picking up Flex Option, listed under `week`."""
    return Transaction.model_validate(owner_move(transaction_id, week, moment, adds={"108": 1}))


def lets_go(transaction_id: str, week: int, moment: datetime | None) -> Transaction:
    """A free-agent move of the test manager's dropping Flex Option, listed under `week`."""
    return Transaction.model_validate(owner_move(transaction_id, week, moment, drops={"108": 1}))


# The Wednesday before week 3's games, when Flex Option is first picked up, and around week 6's.
CLAIMED = after_week(3, days=-4)
THURSDAY = after_week(6, days=-3)
TUESDAY = after_week(6, days=2)
WEDNESDAY = after_week(6, days=3)


def listed_as(*moves: Transaction) -> list[dict[int, list[Transaction]]]:
    """The moves by the week Sleeper lists them under, and again with each week's turned round."""
    listed: dict[int, list[Transaction]] = {}
    for move in moves:
        listed.setdefault(move.leg or 0, []).append(move)
    return [listed, {week: found[::-1] for week, found in listed.items()}]


@pytest.mark.parametrize(
    ("dropped", "claimed", "first", "second"),
    [
        pytest.param((6, TUESDAY), (7, WEDNESDAY), Stint(3, 7), Stint(7), id="both with a time"),
        pytest.param((6, None), (7, WEDNESDAY), Stint(3, 7), Stint(7), id="the drop without"),
        pytest.param((6, TUESDAY), (7, None), Stint(3, 7), Stint(7), id="the claim without"),
        pytest.param((6, None), (7, None), Stint(3, 7), Stint(7), id="neither with a time"),
        # Listed under the same week, with one of them or neither given a time.
        pytest.param((6, TUESDAY), (6, None), Stint(3, 7), Stint(7), id="one week, claim without"),
        pytest.param((6, None), (6, WEDNESDAY), Stint(3, 7), Stint(7), id="one week, drop without"),
        pytest.param((6, None), (6, THURSDAY), Stint(3, 6), Stint(6), id="claim before the games"),
        pytest.param((6, None), (6, None), Stint(3, 6), Stint(6), id="one week, neither"),
    ],
)
def test_a_player_got_back_counts_for_one_stint_each_week(
    dropped: tuple[int, datetime | None],
    claimed: tuple[int, datetime | None],
    first: Stint,
    second: Stint,
) -> None:
    """Flex Option is picked up before week 3's games, dropped around week 6's and picked up
    again. Each week counts for one of the two stints, and the weeks run on from one to the
    other."""
    claim, again = gets("1", 3, CLAIMED), gets("3", *claimed)
    for listed in listed_as(claim, lets_go("2", *dropped), again):
        found = [stint(listed, "108", 1, claim, STARTS), stint(listed, "108", 1, again, STARTS)]

        assert found == [first, second]


@pytest.mark.parametrize(
    ("dropped", "claimed", "on_before", "expected"),
    [
        # On the roster from before, such as from the draft, he was let go and got back.
        pytest.param((6, None), (6, THURSDAY), True, Stint(6), id="the drop without a time"),
        pytest.param((6, TUESDAY), (6, None), True, Stint(7), id="the claim without a time"),
        # Not on it before or after, he was got and let go.
        pytest.param((6, None), (6, THURSDAY), False, Stint(6, 7), id="not on, drop without"),
        pytest.param((6, TUESDAY), (6, None), False, Stint(6, 7), id="not on, claim without"),
        # With a time each, the times decide.
        pytest.param((6, TUESDAY), (6, THURSDAY), True, Stint(6, 7), id="both with a time"),
    ],
)
def test_where_the_order_cannot_be_told_the_matchups_decide(
    dropped: tuple[int, datetime | None],
    claimed: tuple[int, datetime | None],
    on_before: bool,
    expected: Stint,
) -> None:
    """A drop and a pickup of Flex Option listed under week 6, one of them without a time, and
    no other move of his. The matchups list him on the roster in every week, or in week 6
    only."""
    claim = gets("3", *claimed)
    rostered = range(1, 15) if on_before else range(6, 7)
    for listed in listed_as(lets_go("2", *dropped), claim):
        found = stint(listed, "108", 1, claim, STARTS, rostered=rostered)

        assert found == expected


def test_the_weeks_after_decide_where_those_before_do_not_list_him() -> None:
    """Flex Option, on the roster from the draft but on IR until week 5, which the matchups
    leave out, is dropped with no time and picked up again on the Thursday before week 6's
    games, both listed under week 6. The matchups list him from week 6 on, so the roster had
    him before the drop."""
    claim = gets("3", 6, THURSDAY)
    for listed in listed_as(lets_go("2", 6, None), claim):
        found = stint(listed, "108", 1, claim, STARTS, rostered=range(6, 15))

        assert found == Stint(6)


def test_the_matchups_decide_only_where_the_order_cannot_be_told() -> None:
    """Listed under different weeks, a pickup and a drop without a time go in the order of their
    weeks, although the matchups list Flex Option on the roster before either."""
    claim = gets("1", 3, CLAIMED)
    listed = {3: [claim], 6: [lets_go("2", 6, None)]}

    found = stint(listed, "108", 1, claim, STARTS, rostered=range(1, 15))

    assert found == Stint(3, 7)


def test_once_the_player_was_let_go_the_pickup_came_first() -> None:
    """Flex Option is dropped after week 3's games, and in week 6 picked up on the Thursday
    before the games and dropped with no time. The roster had let him go and had no stint of
    his open, so the pickup came first."""
    claim = gets("2", 6, THURSDAY)
    listed = {
        3: [lets_go("1", 3, after_week(3, days=2))],
        6: [claim, lets_go("3", 6, None)],
    }

    found = stint(listed, "108", 1, claim, STARTS, rostered=range(1, 4))

    assert found == Stint(6, 7)


def test_a_drop_placed_before_a_pickup_ends_it_where_the_roster_did_not_have_him() -> None:
    """Flex Option is picked up on the Monday after week 4's games and dropped with no time,
    both listed under week 4, and claimed again on the Wednesday, listed under week 5. Placed
    just before week 4's games, the drop sits before the pickup, but the matchups list him on
    the roster from week 5 only, so the roster did not have him then: the drop ended the
    pickup, which counts for no week, and the claim again counts from week 5."""
    first, again = gets("1", 4, after_week(4, days=1)), gets("3", 5, after_week(4, days=3))
    rostered = range(5, 15)
    for listed in listed_as(lets_go("2", 4, None), first, again):
        found = [
            stint(listed, "108", 1, first, STARTS, rostered=rostered),
            stint(listed, "108", 1, again, STARTS, rostered=rostered),
        ]

        assert found == [Stint(5, 5), Stint(5)]


@pytest.mark.parametrize(
    ("then", "rostered", "expected"),
    [
        # On the roster from the draft, he was dropped after week 1's games and got back, and
        # dropped again after week 6's.
        pytest.param(lets_go("3", 6, after_week(6, days=2)), range(1, 7), Stint(2, 7), id="on"),
        # Picked up before week 1's games, he was dropped after them, and claimed again for
        # week 5.
        pytest.param(
            gets("3", 5, after_week(4, days=3)), (1, *range(5, 15)), Stint(1, 2), id="off"
        ),
    ],
)
def test_in_the_first_week_read_the_weeks_after_it_decide(
    then: Transaction, rostered: tuple[int, ...] | range, expected: Stint
) -> None:
    """A pickup of Flex Option with no time and a drop on the Monday after week 1's games are
    both listed under week 1, and no earlier week was read to say whether the roster had him
    before. The weeks after it, up to his next move, say: a roster that had him before a drop
    and a pickup again had him after them."""
    claim = gets("1", 1, None)
    listed = {1: [claim, lets_go("2", 1, after_week(1, days=1))], then.leg or 0: [then]}

    found = stint(listed, "108", 1, claim, STARTS, rostered=rostered)

    assert found == expected


THURSDAY_BEFORE_WEEK_1 = after_week(1, days=-3)


@pytest.mark.parametrize(
    ("first", "second", "then", "expected"),
    [
        # Dropped on the Thursday before week 1's games, picked up with no time, and dropped
        # again on the Thursday before week 2's.
        pytest.param(
            lets_go("1", 1, THURSDAY_BEFORE_WEEK_1),
            gets("2", 1, None),
            lets_go("3", 2, after_week(2, days=-3)),
            [Stint(1, 2)],
            id="the drop placed first",
        ),
        # Picked up on the Thursday before week 1's games, dropped with no time, and picked
        # up again on the Thursday before week 2's.
        pytest.param(
            gets("1", 1, THURSDAY_BEFORE_WEEK_1),
            lets_go("2", 1, None),
            gets("3", 2, after_week(2, days=-3)),
            [Stint(1, 2), Stint(2)],
            id="the pickup placed first",
        ),
    ],
)
def test_where_no_week_tells_two_moves_stay_in_the_order_placed(
    first: Transaction, second: Transaction, then: Transaction, expected: list[Stint]
) -> None:
    """Two moves of Flex Option's listed under week 1, one without a time, and his next move
    counts from week 2: no week read comes before them or between them and it, so the
    matchups cannot tell whether the roster had him from before."""
    listed = {1: [first, second], 2: [then]}
    pickups = [move for move in (first, second, then) if move.adds]

    found = [stint(listed, "108", 1, move, STARTS, rostered=range(1, 15)) for move in pickups]

    assert found == expected


def made_up_moves(seed: int) -> list[Transaction]:
    """Flex Option picked up and dropped in turn by the test manager, at made-up times in weeks
    1 to 17, each listed under the week of its time, from Wednesday to Tuesday."""
    rng = random.Random(seed)  # noqa: S311 - made-up moves, not security
    held = rng.random() < 0.5
    moments = {
        kickoff(rng.randint(1, 17)) + timedelta(hours=rng.randint(-100, 60))
        for _ in range(rng.randint(1, 6))
    }
    moves = []
    for number, moment in enumerate(sorted(moments), start=1):
        leg = next((week for week in range(1, 17) if moment < after_week(week, days=3)), 17)
        moves.append((lets_go if held else gets)(str(number), leg, moment))
        held = not held
    return moves


def on_the_roster(moves: list[Transaction]) -> set[int]:
    """The weeks whose first game the moves leave Flex Option on the roster for."""
    weeks = set()
    for week, start in STARTS.items():
        before = [move for move in moves if move.made and start and move.made < start]
        if before[-1].adds if before else moves[0].drops:
            weeks.add(week)
    return weeks


SEEDS = range(300)


def test_with_every_time_given_a_pickup_counts_until_the_next_drop() -> None:
    """For made-up moves with a time, each pickup counts from the first week that kicked off
    after it up to the first that kicked off after the next drop, as when every move was
    read by its time alone."""
    wrong = []
    for seed in SEEDS:
        moves = made_up_moves(seed)
        listed: dict[int, list[Transaction]] = {}
        for move in moves:
            listed.setdefault(move.leg or 0, []).append(move)
        for index, move in enumerate(moves):
            if not move.adds:
                continue
            dropped = next((after for after in moves[index + 1 :] if after.drops), None)
            until = first_week_after(dropped, STARTS) if dropped else None
            expected = Stint(first_week_after(move, STARTS), until)
            found = stint(listed, "108", 1, move, STARTS)
            if found != expected:
                wrong.append((seed, move.transaction_id, found, expected))

    assert wrong == []


def test_no_week_counts_for_two_pickups_whatever_has_no_time() -> None:
    """The same made-up moves, with some of their times taken away, and the matchups listing
    Flex Option on the roster in the weeks he was on it. No week counts for two pickups. Where
    no week has more than two of his moves, each week he was on the roster since the first
    pickup or the first drop counts for one."""
    twice, lost = [], []
    for seed in SEEDS:
        moves = made_up_moves(seed)
        rostered = on_the_roster(moves)
        rng = random.Random(seed + len(SEEDS))  # noqa: S311 - made-up moves, not security
        shown = [
            (gets if move.adds else lets_go)(move.transaction_id, move.leg or 0, None)
            if rng.random() < 0.5
            else move
            for move in moves
        ]
        listed: dict[int, list[Transaction]] = {}
        for move in shown:
            listed.setdefault(move.leg or 0, []).append(move)
        counted = Counter(
            week
            for move in shown
            if move.adds
            for week in stint(listed, "108", 1, move, STARTS, rostered=rostered).weeks(STARTS)
        )
        twice += [(seed, week) for week, times in counted.items() if times > 1]
        # The weeks he was on the roster from before the first drop count for no pickup.
        since = first_week_after(moves[0], STARTS) if moves[0].drops else min(STARTS)
        if since is not None and max(Counter(move.leg for move in moves).values()) <= 2:
            lost += [
                (seed, week) for week in sorted(rostered) if week >= since and not counted[week]
            ]

    assert (twice, lost) == ([], [])


def test_a_stint_behind_one_still_open_counts_from_where_that_one_ended() -> None:
    """Flex Option is picked up before week 3's games and again before week 8's, with no drop
    between, and dropped after week 10's: no week counts for both pickups."""
    first, second = gets("1", 3, CLAIMED), gets("2", 8, after_week(8, days=-3))
    dropped = lets_go("3", 10, after_week(10, days=2))
    listed = {3: [first], 8: [second], 10: [dropped]}
    held = {3: [first], 8: [second]}

    found = [stint(listed, "108", 1, first, STARTS), stint(listed, "108", 1, second, STARTS)]
    # Never dropped, the first holds every week after it.
    kept = [stint(held, "108", 1, first, STARTS), stint(held, "108", 1, second, STARTS)]

    assert found == [Stint(3, 11), Stint(11)]
    assert kept == [Stint(3), Stint(None)]


def test_a_stint_ended_once_the_last_week_read_kicked_off_leaves_no_week_after_it() -> None:
    first, again = gets("1", 3, CLAIMED), gets("2", 17, None)
    listed = {3: [first], 17: [again, lets_go("3", 17, after_week(17, days=2))]}

    found = [stint(listed, "108", 1, first, STARTS), stint(listed, "108", 1, again, STARTS)]

    assert found == [Stint(3), Stint(None)]


def test_a_drop_before_a_pickup_ends_the_stint_he_was_on_the_roster_for_before() -> None:
    claim = gets("2", 6, THURSDAY)
    listed = {4: [lets_go("1", 4, after_week(4, days=2))], 6: [claim]}

    found = stint(listed, "108", 1, claim, STARTS)

    assert found == Stint(6)


def test_a_stint_gives_the_weeks_it_counts_for() -> None:
    weeks = range(1, 15)
    stints = [Stint(3, 7), Stint(12), Stint(None), Stint(None, 7), Stint(7, 7)]

    found = [held.weeks(weeks) for held in stints]

    assert found == [[3, 4, 5, 6], [12, 13, 14], [], [], []]


def test_involving_keeps_the_transactions_of_one_roster() -> None:
    mine = Transaction.model_validate(transaction_json("1", 1, roster_ids=[1, 2]))
    theirs = Transaction.model_validate(transaction_json("2", 1, roster_ids=[2, 3]))
    sleeper = FakeSleeper()

    found = [
        involving({1: [mine, theirs]}, 1, STARTS),
        involving({1: [mine, theirs]}, 3, STARTS),
        involving({}, 1, STARTS),
    ]

    assert found == [[mine], [theirs], []]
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
