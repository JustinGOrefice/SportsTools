"""This season's claims the waiver targets are compared with, on made-up claims."""

from datetime import timedelta

from sportstools.sleeper.models import Player, Roster, Transaction
from sportstools.waivers.history import past_claims, priority
from sportstools.waivers.targets import PastClaims, Priority
from tests.fakes import roster_json
from tests.review.trade_builders import millis, transaction_json
from tests.review.waiver_builders import FAILED_MADE
from tests.waivers.builders import free_agents_json

PLAYERS = {
    player_id: Player.model_validate(player) for player_id, player in free_agents_json().items()
}


def claim(  # noqa: PLR0913 - the run and whether it failed are named
    transaction_id: str,
    player_id: str,
    roster: int,
    bid: int | None,
    *,
    run: int = 0,
    failed: bool = False,
) -> Transaction:
    """A claim in week 9, settled in the `run`-th day's run of claims."""
    made = transaction_json(
        transaction_id,
        9,
        type="waiver",
        status="failed" if failed else "complete",
        status_updated=millis(FAILED_MADE + timedelta(days=run)),
        roster_ids=[roster],
        settings=None if bid is None else {"waiver_bid": bid},
        adds={player_id: roster},
    )
    return Transaction.model_validate(made)


def test_the_claims_are_counted_by_position_and_for_every_position() -> None:
    listed = {
        9: [
            # Wire Wonder (WR) went for $20 with a $12 bid from another team.
            claim("1", "201", 2, 20),
            claim("2", "201", 3, 12, failed=True),
            # Sore Catcher (WR) went for $3 with nobody else bidding.
            claim("3", "204", 1, 3, run=1),
            # Spare Back (RB) went for $9, and the winner's own other claim is no rival.
            claim("4", "202", 4, 9, run=2),
            claim("5", "202", 4, 7, run=2, failed=True),
            # A free-agent move is not a claim.
            Transaction.model_validate(
                transaction_json("6", 9, type="free_agent", adds={"203": 1})
            ),
            # A player Sleeper does not list counts only under every position.
            claim("7", "999", 2, 1, run=3),
        ]
    }

    past = past_claims(listed, PLAYERS)

    assert past["WR"] == PastClaims("WR", claims=2, contested=1, bids=(20,))
    assert past["RB"] == PastClaims("RB", claims=1, contested=0)
    assert past[None] == PastClaims(None, claims=4, contested=1, bids=(20,))
    assert set(past) == {"WR", "RB", None}


def test_a_league_without_a_budget_counts_the_claims_with_no_bids() -> None:
    listed = {9: [claim("1", "201", 2, None), claim("2", "201", 3, None, failed=True)]}

    assert past_claims(listed, PLAYERS)["WR"] == PastClaims("WR", claims=1, contested=1)


def test_the_waiver_order_is_sleeper_s() -> None:
    mine = Roster.model_validate(roster_json(settings={"waiver_position": 3}))
    other = Roster.model_validate(roster_json(roster_id=2, owner_id="9"))
    unknown = Roster.model_validate(roster_json())

    assert priority([mine, other], mine) == Priority(3, 2)
    assert priority([unknown, other], unknown) is None
    assert priority([other], None) is None
