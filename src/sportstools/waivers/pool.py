"""The free-agent pool for a league: every player minus the ones on its rosters.

Sleeper's API does not say which unrostered players are on waivers and which are free to
add at once, so the pool holds both.
"""

from collections.abc import Iterable, Mapping

from sportstools.sleeper.lineup import TeamLineup
from sportstools.sleeper.models import EMPTY_SLOT, League, Player, Roster, RosterSlots


def startable_positions(league: League) -> frozenset[str]:
    """The positions that can fill at least one of the league's starting slots."""
    positions: set[str] = set()
    for slot in league.roster_slots.starting:
        positions |= RosterSlots.eligible_positions(slot)
    return frozenset(positions)


def rostered(rosters: Iterable[Roster]) -> frozenset[str]:
    """Every player on any roster in the league, the reserve and taxi lists included."""
    taken: set[str] = set()
    for roster in rosters:
        taken.update(roster.players, roster.starters, roster.reserve, roster.taxi)
    taken.discard(EMPTY_SLOT)
    return frozenset(taken)


def free_agents(
    league: League,
    rosters: Iterable[Roster],
    players: Mapping[str, Player],
    *,
    unsigned: bool = False,
) -> list[str]:
    """The ids of the players nobody in the league has, in the order Sleeper lists them.

    Players without an NFL team are left out, and so are players at a position the league
    has no starting slot for, because neither can score for a team in this league. With
    `unsigned` the players without a team are kept: between seasons one may be signed yet.
    """
    taken = rostered(rosters)
    positions = startable_positions(league)
    return [
        player_id
        for player_id, player in players.items()
        if player_id not in taken
        and (unsigned or player.team is not None)
        and player.position in positions
    ]


def open_spots(league: League, lineup: TeamLineup) -> int:
    """How many players the team can add without dropping one."""
    slots = league.roster_slots
    held = sum(item.player is not None for item in lineup.starters) + len(lineup.bench)
    return max(len(slots.starting) + slots.bench - held, 0)


def budget_left(league: League, roster: Roster | None) -> int | None:
    """What a team has left of its waiver budget. None when the league does not use one."""
    budget = league.settings.waiver_budget
    if not league.settings.uses_waiver_budget or budget is None or roster is None:
        return None
    return max(budget - roster.settings.waiver_budget_used, 0)


def rival_budget(league: League, rosters: Iterable[Roster], mine: Roster | None) -> int | None:
    """The most waiver budget any other team with players and a manager has left: the most
    it can bid.

    A team out of the playoffs counts, since it can still claim. A team without players, as
    Sleeper shows one that is out of a league that drops a team each week, does not, and
    neither does a team nobody manages, which cannot bid. Each budget left is the league's
    budget less what Sleeper says the team has used. None when the league does not use a
    budget, when the team is not known, or when no other team has players and a manager.
    """
    if mine is None:
        return None
    left = [
        budget_left(league, roster)
        for roster in rosters
        if roster.roster_id != mine.roster_id and roster.has_manager and rostered([roster])
    ]
    return max((amount for amount in left if amount is not None), default=None)
