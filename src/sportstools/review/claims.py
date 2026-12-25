"""What each waiver claim in a league went for, and the next bid for the same player.

Bids only have a price in a league with a waiver budget. Sleeper's documented transactions
call lists the league's claims with their bids, those that went through and those that
failed, the other teams' among them. Its documentation does not say whose failed claims it
lists, so a player nobody else bid for here is one Sleeper lists no other bid for.

A failed claim is matched to the claim that took the player in the same run, which is when
Sleeper settles a league's claims together:

- Sleeper gives the claims of one run the same time. Two claims with times within a few
  minutes of each other are taken as one run's.
- The week they are listed under does not have to match: Sleeper lists some bids of a run
  under one week and the rest under the next.
- A claim that failed on Wednesday, with nobody getting the player, was no bid against the
  one that took him on Thursday.
- When Sleeper gives no time for one of the two, they match if they are of the same week.

The next bid is the highest that another team lost with and that was no higher than the
winning bid. A higher bid can fail too, when the team had no room for the player or bid
more than it had left. The winner did not beat that bid on price, so it is kept apart,
with Sleeper's note on it. A team can claim one player several times, with a different
drop each time, so the winner's own other claims are never the next bid, and another
team's count once, at its best.

A bid of $0 is a bid. A free-agent move has none, and is not a claim.
"""

from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from statistics import median

from sportstools.review.trade_review import describe
from sportstools.sleeper.models import WAIVER, Player, Transaction

# How far apart, in milliseconds, two claims can be settled and still be of one run.
RUN_SPAN = 5 * 60 * 1000

# The fewest claims a position needs before its median is given.
POSITION_CLAIMS = 5

# The fewest claims there are quarters of, so that the middle half says something.
MIDDLE_HALF_CLAIMS = 4


@dataclass(frozen=True)
class Bid:
    """A bid that did not take the player."""

    amount: int
    # The roster that made it.
    roster: int
    # What Sleeper says about why it failed.
    notes: str | None = None


@dataclass(frozen=True)
class WonClaim:
    """A waiver claim that went through, by any team of the league, with its bid."""

    transaction_id: str
    week: int
    player_id: str
    name: str
    position: str | None
    # The roster that got him, and what it bid.
    winner: int
    bid: int
    # The highest bid of another team that was no higher than the winning one. None when
    # Sleeper lists none.
    next_bid: Bid | None = None
    # The highest bid of another team over the winning one, which failed all the same.
    higher: Bid | None = None

    @property
    def contested(self) -> bool:
        """Whether Sleeper lists another team's bid for him."""
        return self.next_bid is not None or self.higher is not None


@dataclass(frozen=True)
class PositionPrice:
    """What the claims for one position went for."""

    position: str
    claims: int
    median: float


@dataclass(frozen=True)
class ClaimsSummary:
    """What the claims of one league that went through cost."""

    claims: int
    # How many of them were the owner's.
    yours: int
    # The winning bids: their median, their highest and how many were $0.
    median: float
    highest: int
    free: int
    # Where the middle half of the winning bids lies. None with too few claims for that.
    middle: tuple[float, float] | None
    # How many had another team's bid for the same player, and how many of those had one
    # no higher than the winning bid.
    contested: int
    beaten: int
    # The median gap between the winning bid and the next, over the `beaten` ones.
    gap: float | None
    # The positions with enough claims, the dearest first.
    positions: tuple[PositionPrice, ...]


def same_run(one: Transaction, other: Transaction) -> bool:
    """Whether two claims were settled together."""
    if one.status_updated is None or other.status_updated is None:
        return one.leg is not None and one.leg == other.leg
    return abs(one.status_updated - other.status_updated) < RUN_SPAN


def with_runs_listed_after(
    listed: Mapping[int, Sequence[Transaction]], week: int, following: Sequence[Transaction]
) -> dict[int, list[Transaction]]:
    """`listed`, with the claims among `following`, Sleeper's list of `week`, that were
    settled in the same run as a claim listed by then.

    A league's last week is the last whose list is read, and Sleeper can list some bids of a
    run under the week after it, so the list of that week completes its runs. No other claim
    or move of it is kept, so a run of its own is not among the league's.
    """
    claims = [
        transaction
        for transactions in listed.values()
        for transaction in transactions
        if transaction.type == WAIVER
    ]
    seen = {claim.transaction_id for claim in claims}
    kept = [
        transaction
        for transaction in following
        if transaction.type == WAIVER
        and transaction.transaction_id not in seen
        and any(same_run(transaction, claim) for claim in claims)
    ]
    return {**{number: list(found) for number, found in listed.items()}, week: kept}


def winning_claim(
    failed: Transaction, listed: Mapping[int, Sequence[Transaction]]
) -> Transaction | None:
    """The claim that took a player this failed claim asked for, in the same run."""
    return next(
        (
            claim
            for transactions in listed.values()
            for claim in transactions
            if claim.is_completed_claim
            and not claim.adds.keys().isdisjoint(failed.adds)
            and same_run(failed, claim)
        ),
        None,
    )


def rival_bids(
    listed: Mapping[int, Sequence[Transaction]],
) -> dict[str, list[Transaction]]:
    """The failed claims for the player each claim took, settled in its run, by its id."""
    rivals: dict[str, list[Transaction]] = {}
    for transactions in listed.values():
        for transaction in transactions:
            if not transaction.is_failed_claim:
                continue
            winner = winning_claim(transaction, listed)
            if winner is not None:
                rivals.setdefault(winner.transaction_id, []).append(transaction)
    return rivals


def _highest(bids: Collection[Bid]) -> Bid | None:
    return max(bids, key=lambda bid: bid.amount, default=None)


def won_claims(
    listed: Mapping[int, Sequence[Transaction]], players: Mapping[str, Player]
) -> tuple[WonClaim, ...]:
    """Every claim of the league that went through with a bid, the dearest first.

    Empty in a league without a waiver budget, whose claims have no bid.
    """
    rivals = rival_bids(listed)
    found = []
    for week, transactions in listed.items():
        for claim in transactions:
            if not claim.is_completed_claim or claim.bid is None:
                continue
            # A claim adds one player.
            for player_id, winner in claim.adds.items():
                others = [
                    Bid(rival.bid, rival.adds[player_id], rival.notes)
                    for rival in rivals.get(claim.transaction_id, ())
                    if rival.bid is not None and rival.adds.get(player_id, winner) != winner
                ]
                name, position = describe(player_id, players)
                found.append(
                    WonClaim(
                        claim.transaction_id,
                        week,
                        player_id,
                        name,
                        position,
                        winner,
                        claim.bid,
                        next_bid=_highest([bid for bid in others if bid.amount <= claim.bid]),
                        higher=_highest([bid for bid in others if bid.amount > claim.bid]),
                    )
                )
    return tuple(sorted(found, key=lambda claim: (-claim.bid, claim.week, claim.name)))


def middle_half(bids: Sequence[int]) -> tuple[float, float]:
    """Where the middle half of some bids lies: the medians of their lower and upper halves.

    With an odd number of bids, the one in the middle is in both halves.
    """
    ordered = sorted(bids)
    size = len(ordered)
    return median(ordered[: (size + 1) // 2]), median(ordered[size // 2 :])


def position_prices(claims: Sequence[WonClaim]) -> tuple[PositionPrice, ...]:
    """The median winning bid at each position with enough claims, the dearest first."""
    bids: dict[str, list[int]] = {}
    for claim in claims:
        if claim.position is not None:
            bids.setdefault(claim.position, []).append(claim.bid)
    prices = [
        PositionPrice(position, len(found), median(found))
        for position, found in bids.items()
        if len(found) >= POSITION_CLAIMS
    ]
    return tuple(sorted(prices, key=lambda price: (-price.median, price.position)))


def summarize_claims(claims: Sequence[WonClaim], roster: int) -> ClaimsSummary | None:
    """What a league's claims went for. None when none went through with a bid.

    `roster` is the owner's own.
    """
    if not claims:
        return None
    bids = [claim.bid for claim in claims]
    gaps = [claim.bid - claim.next_bid.amount for claim in claims if claim.next_bid is not None]
    return ClaimsSummary(
        claims=len(claims),
        yours=sum(claim.winner == roster for claim in claims),
        median=median(bids),
        highest=max(bids),
        free=bids.count(0),
        middle=middle_half(bids) if len(bids) >= MIDDLE_HALF_CLAIMS else None,
        contested=sum(claim.contested for claim in claims),
        beaten=len(gaps),
        gap=median(gaps) if gaps else None,
        positions=position_prices(claims),
    )
