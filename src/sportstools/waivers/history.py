"""This season's waiver claims in a league, which the waiver targets are compared with.

They come from Sleeper's documented transactions call, read week by week as the review of
the waiver moves reads it (`review/transactions.py`), and the claims that went through are
matched with the failed ones for the same player in the same run as it matches them
(`review/claims.py`). A claim is contested when Sleeper lists another team's claim for the
same player in that run. Its documentation does not say whose failed claims it lists, so a
claim it lists no other for counts as one nobody else made.

In a league with a waiver budget, the winning bids of the contested claims say what it took
to win a player someone else wanted. The bid suggested is not changed by them: the owner
chose on 2026-12-24 that the bid only says how it compares, since the players worth a big
bid draw more than a position's past claims.
"""

from collections import defaultdict
from collections.abc import Mapping, Sequence

from sportstools.review.claims import rival_bids
from sportstools.sleeper.models import Player, Roster, Transaction
from sportstools.waivers.targets import PastClaims, Priority


def past_claims(
    listed: Mapping[int, Sequence[Transaction]], players: Mapping[str, Player]
) -> dict[str | None, PastClaims]:
    """The claims that went through, by the claimed player's position, and for every
    position under None."""
    rivals = rival_bids(listed)
    claims: defaultdict[str | None, int] = defaultdict(int)
    contested: defaultdict[str | None, int] = defaultdict(int)
    bids: defaultdict[str | None, list[int]] = defaultdict(list)
    for transactions in listed.values():
        for claim in transactions:
            if not claim.is_completed_claim:
                continue
            for player_id, winner in claim.adds.items():
                listed_player = players.get(player_id)
                position = listed_player.position if listed_player is not None else None
                others = [
                    rival
                    for rival in rivals.get(claim.transaction_id, ())
                    if rival.adds.get(player_id, winner) != winner
                ]
                keys = (None,) if position is None else (position, None)
                for key in keys:
                    claims[key] += 1
                    if others:
                        contested[key] += 1
                        if claim.bid is not None:
                            bids[key].append(claim.bid)
    return {
        key: PastClaims(key, count, contested[key], tuple(sorted(bids[key])))
        for key, count in claims.items()
    }


def priority(rosters: Sequence[Roster], mine: Roster | None) -> Priority | None:
    """Where a team stands in its league's waiver order, from Sleeper's rosters call. None
    when Sleeper does not say."""
    if mine is None or mine.settings.waiver_position is None:
        return None
    return Priority(mine.settings.waiver_position, len(rosters))
