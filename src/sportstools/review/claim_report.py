"""What the waiver claims in a league went for, in words, for the review of the waiver moves.

Bids are whole dollars. A median can fall between two, so it is given to the cent then.
"""

from collections.abc import Mapping, Sequence

from sportstools.review.claims import (
    POSITION_CLAIMS,
    Bid,
    ClaimsSummary,
    PositionPrice,
    WonClaim,
    summarize_claims,
)
from sportstools.review.report import counted
from sportstools.review.trade_report import joined, possessive, team

NOTES = (
    "In a league with a waiver budget, what the claims went for counts every waiver claim "
    "that went through and that Sleeper lists, from every team, yours included. The middle "
    "half leaves out the cheapest quarter of them and the dearest. A position's median is "
    f"given once it has {POSITION_CLAIMS} claims.",
    "The next bid is the highest one Sleeper lists from another team for the same player, "
    "settled at the same time, that was no higher than the winning bid. A higher bid can "
    "fail too, when the team had no room for the player or not enough budget left, so it is "
    "named apart, with what Sleeper says about it.",
    "What would have won a player is hindsight: nobody sees the other bids beforehand, and "
    "claims are settled from the highest bid down, so a lower bid could also have changed "
    "which of your claims came first. Sleeper settles equal bids by an order its "
    "transactions do not give, so for those nothing is said about what would have won him.",
)

TITLE = "What the waiver claims in the league went for"

# How many claims the table lists.
SHOWN = 15

# The columns of the table of claims. The teams are in the last, which is the one that wraps
# on a page, so a long team name does not push the next bid off a phone's screen.
CLAIM_COLUMNS = ("Player", "Week", "Winning bid", "Who won him, and the next bid")


def dollars(value: float) -> str:
    """Whole dollars without cents, and anything else with them: "$7", "$2.50"."""
    return f"${value:.0f}" if value == int(value) else f"${value:.2f}"


def _went_through(summary: ClaimsSummary) -> str:
    """How many claims went through, whose they were and what they cost."""
    if summary.claims == 1:
        whose = "yours" if summary.yours else "another team's"
        return f"1 waiver claim went through in the league: {whose}, for ${summary.highest}."
    if summary.yours == summary.claims:
        yours = "all of them yours"
    else:
        yours = f"{summary.yours or 'none'} of them yours"
    start = f"{counted(summary.claims, 'waiver claim')} went through in the league, {yours}"
    if summary.free == summary.claims:
        return f"{start}, each for $0."
    parts = [
        f"{start}.",
        f"The median winning bid was {dollars(summary.median)}, and the highest "
        f"${summary.highest}.",
    ]
    if summary.middle is not None:
        low, high = (dollars(bid) for bid in summary.middle)
        went = f"all went for {low}" if low == high else f"went for {low} to {high}"
        parts.append(f"The middle half {went}.")
    if summary.free:
        parts.append(f"{summary.free} went for $0.")
    return " ".join(parts)


def _bid_against(summary: ClaimsSummary) -> str | None:
    """How many claims another team bid against, and how close the next bid came.

    None for a single claim, whose row in the table says it.
    """
    if summary.claims == 1:
        return None
    if not summary.contested:
        return "Sleeper lists no other team's bid for any of these players."
    every = summary.contested == summary.claims
    count = "each" if every else f"{summary.contested}"
    start = f"Sleeper lists another team's bid for the same player on {count} of them"
    if summary.gap is None:
        which = "a higher one" if summary.contested == 1 else "each time a higher one"
        return f"{start}, {which} that failed."
    typical = "the median gap" if summary.beaten > 1 else "the gap"
    between = f"between the winning bid and the next was {dollars(summary.gap)}"
    if summary.beaten == summary.contested:
        return f"{start}, and {typical} {between}."
    return (
        f"{start}. On {summary.beaten} it was no higher than the winning bid, and there "
        f"{typical} {between}."
    )


def _by_position(positions: Sequence[PositionPrice]) -> str | None:
    if not positions:
        return None
    prices = [
        f"{dollars(price.median)} for {price.position} ({price.claims} claims)"
        for price in positions
    ]
    return f"By position, the median was {joined(prices)}."


def summary_lines(summary: ClaimsSummary) -> list[str]:
    """What a league's claims went for, in a few sentences."""
    lines = (_went_through(summary), _bid_against(summary), _by_position(summary.positions))
    return [line for line in lines if line]


def higher_line(higher: Bid, roster: int, names: Mapping[int, str]) -> str:
    """That a bid over the winning one failed, and what Sleeper says about it.

    Sleeper's note speaks to the team that bid: "your roster will have too many players".
    """
    whose = possessive(team(names, higher.roster))
    line = f"{whose[0].upper()}{whose[1:]} higher bid of ${higher.amount} failed."
    if higher.notes is None:
        return line
    told = "Sleeper says" if higher.roster == roster else "Sleeper told that team"
    return f"{line} {told}: {higher.notes}"


def next_bid_lines(claim: WonClaim, roster: int, names: Mapping[int, str]) -> list[str]:
    """What the owner's winning claim had to beat, and what would have been enough.

    Between equal bids Sleeper's waiver order decides, which its transactions do not give,
    so nothing is said there about what would have won him.
    """
    following = claim.next_bid
    if following is None:
        if claim.higher is None:
            return ["Sleeper lists no other bid for him."]
        return [f"Sleeper lists no lower bid for him. {higher_line(claim.higher, roster, names)}"]
    whose = f"{possessive(team(names, following.roster))} ${following.amount}"
    enough = following.amount + 1
    if following.amount == claim.bid:
        line = f"The next bid was the same: {whose}."
    elif enough == claim.bid:
        line = f"The next bid was {whose}, a dollar less than yours."
    else:
        line = f"The next bid was {whose}, so ${enough} would have won him."
    if claim.higher is not None:
        line += f" {higher_line(claim.higher, roster, names)}"
    return [line]


# A row's cells, in the order of `CLAIM_COLUMNS`.
ClaimCells = tuple[str, str, str, str]


def _who(bidder: int, roster: int, names: Mapping[int, str]) -> str:
    return "you" if bidder == roster else team(names, bidder)


def won_over(claim: WonClaim, roster: int, names: Mapping[int, str]) -> str:
    """Who won a player, and over what: "Rival Manager, over $12 by you"."""
    following = claim.next_bid
    if following is None:
        over = f"with no {'lower' if claim.higher else 'other'} bid listed"
    else:
        beat = "level with" if following.amount == claim.bid else "over"
        over = f"{beat} ${following.amount} by {_who(following.roster, roster, names)}"
    won = f"{_who(claim.winner, roster, names)}, {over}"
    return f"{won}. {higher_line(claim.higher, roster, names)}" if claim.higher else won


def claim_cells(claim: WonClaim, roster: int, names: Mapping[int, str]) -> ClaimCells:
    """A claim as the cells of a row, in the order of `CLAIM_COLUMNS`."""
    label = f"{claim.name} ({claim.position})" if claim.position else claim.name
    return (label, str(claim.week), f"${claim.bid}", won_over(claim, roster, names))


def rest_line(claims: Sequence[WonClaim]) -> str | None:
    """How many claims the table leaves out, and what they went for. None when none is."""
    rest = claims[SHOWN:]
    if not rest:
        return None
    dearest, cheapest = rest[0].bid, rest[-1].bid
    start = f"These are the {SHOWN} dearest."
    if len(rest) == 1:
        return f"{start} The other one went for ${dearest}."
    price = f"${dearest} each" if dearest == cheapest else f"${dearest} or less"
    return f"{start} The other {len(rest)} went for {price}."


def rows(claims: Sequence[WonClaim], roster: int, names: Mapping[int, str]) -> list[ClaimCells]:
    """The dearest claims, as rows of the table. `claims` has the dearest first."""
    return [claim_cells(claim, roster, names) for claim in claims[:SHOWN]]


def text_lines(claims: Sequence[WonClaim], roster: int, names: Mapping[int, str]) -> list[str]:
    """What a league's claims went for, for the terminal. Empty without a claim."""
    summary = summarize_claims(claims, roster)
    if summary is None:
        return []
    table = [CLAIM_COLUMNS, *rows(claims, roster, names)]
    # Each column is as wide as its longest cell, but for the last, which ends the line.
    player, week, bid, _ = (max(map(len, column)) for column in zip(*table, strict=True))
    lines = [f"  {TITLE}", *(f"    {line}" for line in summary_lines(summary))]
    lines += [
        f"      {row[0]:<{player}}  {row[1]:>{week}}  {row[2]:>{bid}}  {row[3]}" for row in table
    ]
    rest = rest_line(claims)
    return [*lines, f"    {rest}"] if rest else lines
