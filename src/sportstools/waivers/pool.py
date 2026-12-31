"""The free-agent pool for a league, every player minus the ones on its rosters, and the room a
team has for one of them.

Sleeper's API does not say which unrostered players are on waivers and which are free to
add at once, so the pool holds both.

A team has room for a pickup while one of its roster spots is open, and then while one of its
players on the bench or in the lineup can go to an open reserve spot. Only after that does
somebody have to be dropped.
"""

import math
from collections.abc import Collection, Iterable, Mapping

from sportstools.sleeper.lineup import LineupPlayer, TeamLineup
from sportstools.sleeper.models import EMPTY_SLOT, League, Player, Roster, RosterSlots
from sportstools.waivers.returns import INJURED_RESERVE

# The injury statuses of the players who can go to a reserve spot, as Sleeper lists them,
# compared without case: injured reserve and physically unable to perform. Sleeper's help pages,
# read on 2026-12-31, say that a player listed PUP is "automatically eligible for IR", and give no
# league setting for either. A player listed Out, Doubtful, suspended, NA or DNR can go there only
# where the league's settings let him, so none of those is here.
RESERVE_STATUSES = frozenset({INJURED_RESERVE, "pup"})

# A roster spot a pickup can take with nobody dropped: the players who have to move to an open
# reserve spot first. Empty for a spot that is open already.
Spot = tuple[LineupPlayer, ...]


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


def _room(league: League, lineup: TeamLineup) -> int:
    """How many more players the team's roster holds: below zero for a team over its limit. A
    player on the reserve or taxi list takes no spot on it."""
    slots = league.roster_slots
    held = sum(item.player is not None for item in lineup.starters) + len(lineup.bench)
    return len(slots.starting) + slots.bench - held


def open_spots(league: League, lineup: TeamLineup) -> int:
    """How many players the team can add without dropping one or moving one to reserve."""
    return max(_room(league, lineup), 0)


def reserve_spots(
    league: League,
    lineup: TeamLineup,
    *,
    later: Mapping[str, float] | None = None,
    started: Collection[str] = (),
) -> tuple[Spot, ...]:
    """The roster spots the team can free by moving players to its open reserve spots, in the
    order to use them, once its open roster spots are used.

    A player on the bench or in a starting slot can be moved when Sleeper lists him with one of
    `RESERVE_STATUSES`. `started` are the players whose games this week have kicked off: one of
    them in a starting slot is not moved, as he is locked in it. Each player moved frees a spot,
    but a team over its limit frees its first only once enough are moved to bring it under, so
    that spot names every one of them. With too few of them for that, it frees none.

    With more such players than open reserve spots, the order is Claude's choice. Those `later`
    has no value for go first, then those it says are worth most after this season, and then the
    first by name. Between seasons one who is left can be the drop, so he should be the cheapest,
    and one with no later value is never the drop, so left behind he only fills a spot.
    """
    free = max((league.settings.reserve_slots or 0) - len(lineup.reserve), 0)
    listed = {player.player_id for player in (*lineup.reserve, *lineup.taxi)}
    starters = [
        item.player
        for item in lineup.starters
        if item.player is not None and item.player.player_id not in started
    ]
    able = [
        player
        for player in (*starters, *lineup.bench)
        if (player.injury_status or "").casefold() in RESERVE_STATUSES
        and player.player_id not in listed
    ]
    worth = later or {}
    able.sort(key=lambda item: (-worth.get(item.player_id, math.inf), item.name, item.player_id))
    moved = able[:free]
    first = max(-_room(league, lineup), 0) + 1
    if len(moved) < first:
        return ()
    return (tuple(moved[:first]), *((player,) for player in moved[first:]))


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
