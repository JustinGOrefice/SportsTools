"""What a league's waiver claims went for, on made-up claims. Nothing here is real."""

from datetime import timedelta
from typing import Any

import pytest

from sportstools.review.claims import (
    POSITION_CLAIMS,
    Bid,
    PositionPrice,
    WonClaim,
    middle_half,
    summarize_claims,
    winning_claim,
    won_claims,
)
from sportstools.sleeper.models import Player, Transaction
from tests.review.trade_builders import millis, transaction_json
from tests.review.waiver_builders import (
    FAILED_MADE,
    claim_json,
    failed_json,
    rival_claim_json,
)
from tests.waivers.builders import free_agents_json

PLAYERS = {
    player_id: Player.model_validate(player) for player_id, player in free_agents_json().items()
}

ROOM = "Unfortunately, your roster will have too many players after this transaction."


def claim(
    transaction_id: str,
    roster: int,
    bid: int | None,
    after: timedelta | None = timedelta(0),
    **fields: Any,
) -> Transaction:
    """A claim on Sore Catcher (204) in week 9 that went through.

    It was settled `after` the week's first run of claims, or at no known time.
    """
    made = transaction_json(
        transaction_id,
        9,
        type="waiver",
        status_updated=None if after is None else millis(FAILED_MADE + after),
        roster_ids=[roster],
        settings=None if bid is None else {"waiver_bid": bid},
        adds={"204": roster},
    )
    return Transaction.model_validate(made | fields)


def lost(
    transaction_id: str,
    roster: int,
    bid: int | None,
    after: timedelta | None = timedelta(0),
    **fields: Any,
) -> Transaction:
    """The same claim, failed."""
    return claim(transaction_id, roster, bid, after, status="failed", **fields)


def won(*claims: Transaction) -> tuple[WonClaim, ...]:
    return won_claims({8: [], 9: list(claims)}, PLAYERS)


def bids(*claims: Transaction) -> tuple[Bid | None, Bid | None]:
    """The next bid and the higher one of the only claim that went through."""
    (found,) = won(*claims)
    return found.next_bid, found.higher


def test_the_winning_claim_is_of_the_same_kind_and_took_the_same_player() -> None:
    failed = Transaction.model_validate(failed_json())
    rival = Transaction.model_validate(rival_claim_json())
    other_player = Transaction.model_validate(rival_claim_json(adds={"205": 2}))
    free_agent = Transaction.model_validate(rival_claim_json(type="free_agent"))
    also_failed = Transaction.model_validate(rival_claim_json(status="failed"))

    assert winning_claim(failed, {9: [other_player, free_agent, also_failed, rival]}) == rival
    assert winning_claim(failed, {9: [other_player, free_agent, also_failed]}) is None
    assert winning_claim(failed, {9: [failed]}) is None
    assert winning_claim(failed, {}) is None


def test_the_winning_claim_is_of_the_same_run() -> None:
    first = claim("1", 2, 35)
    second = claim("2", 3, 8, timedelta(days=1))
    listed = {9: [first, second]}

    early = lost("3", 1, 30, timedelta(seconds=3))
    late = lost("4", 1, 5, timedelta(days=1, seconds=-3))

    assert winning_claim(early, listed) == first
    assert winning_claim(late, listed) == second
    # Two runs on one day are still two.
    assert winning_claim(lost("5", 1, 5, timedelta(hours=3)), listed) is None


@pytest.mark.parametrize("week", [8, 10])
def test_the_winning_claim_can_be_listed_under_another_week(week: int) -> None:
    """Sleeper lists some bids of a run under one week and the rest under the next."""
    failed = lost("2", 1, 30, leg=week)
    listed = {week: [failed], 9: [claim("1", 2, 35)]}

    assert winning_claim(failed, listed) == listed[9][0]
    (found,) = won_claims(listed, PLAYERS)
    assert (found.week, found.next_bid) == (9, Bid(30, 1))


def test_a_claim_without_a_time_goes_by_its_week() -> None:
    dated = claim("1", 2, 35)
    undated = claim("1", 2, 35, None)

    assert winning_claim(lost("2", 1, 5, None), {9: [dated]}) == dated
    assert winning_claim(lost("2", 1, 5), {9: [undated]}) == undated
    assert winning_claim(lost("2", 1, 5, None, leg=8), {9: [dated]}) is None
    # With neither a time nor a week there is nothing to go by.
    neither = lost("2", 1, 5, None, leg=None)
    assert winning_claim(neither, {9: [claim("1", 2, 35, leg=None)]}) is None


def test_a_claim_with_the_next_bid() -> None:
    (found,) = won(
        claim("1", 2, 35),
        lost("2", 1, 30, metadata={"notes": "This player was claimed by another owner."}),
        lost("3", 3, 12),
        lost("4", 3, 40, adds={"205": 3}),
    )

    assert found == WonClaim(
        transaction_id="1",
        week=9,
        player_id="204",
        name="Sore Catcher",
        position="WR",
        winner=2,
        bid=35,
        next_bid=Bid(30, 1, "This player was claimed by another owner."),
    )
    assert found.contested


def test_nobody_else_bid() -> None:
    (found,) = won(claim("1", 2, 35))

    assert (found.next_bid, found.higher, found.contested) == (None, None, False)


def test_a_teams_own_other_claims_are_not_the_next_bid() -> None:
    # The same player with another drop each time, higher and lower.
    mine = [lost("2", 1, 20, metadata={"notes": ROOM}), lost("3", 1, 9)]

    assert bids(claim("1", 1, 15), *mine) == (None, None)
    assert bids(claim("1", 1, 15), *mine, lost("4", 2, 4)) == (Bid(4, 2), None)


def test_a_rival_with_several_claims_counts_once_at_its_best() -> None:
    rival = [lost(str(number), 2, number) for number in (3, 11, 7)]

    assert bids(claim("1", 1, 15), *rival) == (Bid(11, 2), None)
    summary = summarize_claims(won(claim("1", 1, 15), *rival), 1)
    assert summary is not None
    assert (summary.contested, summary.beaten, summary.gap) == (1, 1, 4)


def test_a_higher_bid_that_failed_is_not_the_next_bid() -> None:
    too_full = lost("2", 2, 40, metadata={"notes": ROOM})
    next_best = lost("3", 3, 12)

    assert bids(claim("1", 1, 15), too_full, next_best) == (Bid(12, 3), Bid(40, 2, ROOM))
    assert bids(claim("1", 1, 15), too_full) == (None, Bid(40, 2, ROOM))


def test_an_equal_bid_is_the_next_bid() -> None:
    assert bids(claim("1", 1, 15), lost("2", 2, 15)) == (Bid(15, 2), None)
    assert bids(claim("1", 1, 0), lost("2", 2, 0)) == (Bid(0, 2), None)


def test_a_player_claimed_twice_in_a_week_has_each_runs_own_bids() -> None:
    """Claimed, dropped the same day and claimed again the day after, for less."""
    first, second = won(
        claim("1", 2, 35),
        lost("2", 1, 30, timedelta(seconds=2)),
        claim("3", 1, 6, timedelta(days=1)),
        lost("4", 3, 5, timedelta(days=1, seconds=2)),
        lost("5", 2, 4, timedelta(days=1, seconds=3)),
    )

    assert (first.bid, first.next_bid) == (35, Bid(30, 1))
    assert (second.bid, second.next_bid) == (6, Bid(5, 3))


def test_a_claim_that_failed_in_another_run_was_no_bid_against_the_winner() -> None:
    """On the first day nobody got him: the only claim was of a team without room."""
    alone = lost("1", 2, 3, metadata={"notes": ROOM})

    assert bids(alone, claim("2", 1, 5, timedelta(days=1))) == (None, None)
    # Without a time the week is all there is to go by, so it counts.
    undated = lost("1", 2, 3, None, metadata={"notes": ROOM})
    assert bids(undated, claim("2", 1, 5, timedelta(days=1))) == (Bid(3, 2, ROOM), None)


def test_only_claims_that_went_through_with_a_bid_are_listed() -> None:
    assert won() == ()
    # No waiver budget, a free-agent move, and a claim that nobody won.
    assert won(claim("1", 1, None), lost("2", 2, None)) == ()
    assert won(claim("1", 1, None, type="free_agent")) == ()
    assert won(lost("1", 1, 15)) == ()
    # A failed claim without a bid says nothing of the next one.
    assert bids(claim("1", 1, 15), lost("2", 2, None)) == (None, None)


def test_the_claims_are_listed_the_dearest_first() -> None:
    listed = {
        3: [Transaction.model_validate(claim_json(settings={"waiver_bid": 4}))],
        9: [claim("1", 2, 4), claim("2", 2, 9, adds={"777": 2}), claim("3", 2, 4, adds={"201": 2})],
    }

    found = won_claims(listed, PLAYERS)

    assert [(each.name, each.position, each.week, each.bid) for each in found] == [
        ("Unknown player 777", None, 9, 9),
        ("Deep Reserve", "TE", 3, 4),
        ("Sore Catcher", "WR", 9, 4),
        ("Wire Wonder", "WR", 9, 4),
    ]


@pytest.mark.parametrize(
    ("found", "middle"),
    [
        ([4, 1, 3, 2], (1.5, 3.5)),
        ([1, 2, 3, 4, 5], (2, 4)),
        ([0, 0, 0, 0, 9], (0, 0)),
        ([8, 7, 6, 5, 4, 3, 2, 1], (2.5, 6.5)),
    ],
)
def test_the_middle_half(found: list[int], middle: tuple[float, float]) -> None:
    assert middle_half(found) == middle


def made_up(
    bid: int, position: str | None = "WR", *, winner: int = 2, next_bid: int | None = None
) -> WonClaim:
    following = None if next_bid is None else Bid(next_bid, 3)
    return WonClaim("1", 4, "9", "Someone", position, winner, bid, following)


def test_the_claims_added_up() -> None:
    claims = [
        made_up(20, winner=1, next_bid=11),
        made_up(9, next_bid=9),
        made_up(6, "RB", next_bid=2),
        WonClaim("1", 4, "9", "Someone", "RB", 2, 4, higher=Bid(30, 3)),
        made_up(1, None),
        made_up(0),
    ]

    summary = summarize_claims(claims, 1)

    assert summary is not None
    assert (summary.claims, summary.yours, summary.free) == (6, 1, 1)
    assert (summary.median, summary.highest, summary.middle) == (5, 20, (1, 9))
    # One of the four had only a higher bid, which has no gap: 9, 0 and 4 are left.
    assert (summary.contested, summary.beaten, summary.gap) == (4, 3, 4)
    assert summary.positions == ()


def test_the_claims_of_a_league_without_any() -> None:
    assert summarize_claims([], 1) is None


def test_too_few_claims_have_no_middle_half() -> None:
    three = summarize_claims([made_up(9), made_up(4), made_up(1)], 1)
    four = summarize_claims([made_up(9), made_up(4), made_up(2), made_up(1)], 1)

    assert three is not None
    assert four is not None
    assert three.middle is None
    assert (four.middle, four.median) == ((1.5, 6.5), 3)


def test_a_position_needs_enough_claims_for_a_median() -> None:
    receivers = [made_up(bid) for bid in range(POSITION_CLAIMS)]
    backs = [made_up(bid + 10, "RB") for bid in range(POSITION_CLAIMS + 1)]
    ends = [made_up(50, "TE") for _ in range(POSITION_CLAIMS - 1)]
    unknown = [made_up(60, None) for _ in range(POSITION_CLAIMS)]

    summary = summarize_claims([*receivers, *backs, *ends, *unknown], 1)

    assert summary is not None
    assert summary.positions == (PositionPrice("RB", 6, 12.5), PositionPrice("WR", 5, 2))
