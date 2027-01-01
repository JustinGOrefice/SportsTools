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

from sportstools.projections.outlook import SHORT_TERM
from sportstools.sleeper.lineup import LineupPlayer, TeamLineup
from sportstools.sleeper.models import (
    EMPTY_SLOT,
    TURNED_OFF,
    TURNED_ON,
    League,
    LeagueSettings,
    Player,
    Roster,
    RosterSlots,
)
from sportstools.waivers.returns import INJURED_RESERVE

# The injury statuses of the players every league's reserve spots take, as Sleeper lists them,
# compared without case: injured reserve and physically unable to perform. Sleeper's help pages,
# read on 2026-12-31, say that a player listed PUP is "automatically eligible for IR", and give no
# league setting for either. The other statuses wait on the league's settings
# (`_reserve_settings`).
RESERVE_STATUSES = frozenset({INJURED_RESERVE, "pup"})

# Sleeper's status for a player listed for COVID, in lower case.
COVID = "cov"

# Who goes first during the season when more players could move than there are open reserve
# spots, by status: those whose spot lasts longest. On nflverse's injury reports of 2021 to 2025,
# over players at 4 or more PPR points a game, the spot was gone by the team's next game for none
# on injured reserve, half of those listed Out and two thirds of those listed Doubtful. How long
# it lasts for a player suspended, listed DNR or listed NA was not measured. The order is Claude's
# choice.
RESERVE_ORDER: Mapping[str, int] = {
    INJURED_RESERVE: 0,
    "pup": 0,
    "sus": 1,
    "dnr": 1,
    "na": 1,
    "out": 2,
    "doubtful": 3,
}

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


def _reserve_settings(settings: LeagueSettings) -> dict[str, int | None]:
    """The league's own setting for each injury status, in lower case, that its reserve spots
    take only where that setting is on."""
    return {
        "out": settings.reserve_allow_out,
        "doubtful": settings.reserve_allow_doubtful,
        "sus": settings.reserve_allow_sus,
        "dnr": settings.reserve_allow_dnr,
        "na": settings.reserve_allow_na,
        COVID: settings.reserve_allow_cov,
    }


def reserve_statuses(settings: LeagueSettings) -> frozenset[str]:
    """The injury statuses, in lower case, of the players the tool moves to a league's reserve
    spots: those every league's take, and each of the others where the league's own setting for
    it is on.

    The owner chose on 2026-12-31 to count the others too, knowing that the spot of a player
    listed Out or Doubtful is often gone by his team's next game. Sleeper's answers have a
    suspended player as Sus and a holdout as DNR. No player listed Doubtful has been seen in
    one, so that spelling is read from its help pages. COVID (COV) has a setting as well, which
    no help page mentions, and is left out.
    """
    waiting = _reserve_settings(settings)
    allowed = {status for status, setting in waiting.items() if setting == TURNED_ON}
    return RESERVE_STATUSES | (allowed - {COVID})


def _status(player: LineupPlayer) -> str:
    return (player.injury_status or "").casefold()


def unqualified(league: League, lineup: TeamLineup) -> tuple[LineupPlayer, ...]:
    """The players on the reserve list whose status no longer lets them on it, by the player
    list.

    While there is one, Sleeper locks the roster: its help page "How does Injured Reserve (IR)
    work?" says that the team can add and claim nobody and change nothing on its roster. A
    status with a setting of its own does not qualify only where the league sends that setting
    as off, and a player the list does not have is not said to have lost his.
    """
    settings = _reserve_settings(league.settings)
    off = {status for status, setting in settings.items() if setting == TURNED_OFF}
    staying = (RESERVE_STATUSES | settings.keys()) - off
    return tuple(
        player
        for player in lineup.reserve
        if player.position is not None and _status(player) not in staying
    )


def reserve_spots(  # noqa: PLR0913 - the optional arguments are named
    league: League,
    lineup: TeamLineup,
    *,
    later: Mapping[str, float] | None = None,
    started: Collection[str] = (),
    lapsed: Collection[str] = (),
    brief: Collection[str] = (),
    between_seasons: bool = False,
) -> tuple[Spot, ...]:
    """The roster spots the team can free by moving players to its open reserve spots, in the
    order to use them, once its open roster spots are used.

    A player on the bench or in a starting slot can be moved when Sleeper lists him with one of
    the league's `reserve_statuses`. `lapsed` are the players whose one-week status does not cover
    the week a pickup is for, as `tags.lapsed` finds them, and none is moved. `started` are those
    whose games this week have kicked off: one of them in a starting slot is not moved, as he is
    locked in it, and nor is one on the bench where the league's `bench_lock` is on. Each player
    moved frees a spot, but a team over its limit frees its first only once enough are moved to
    bring it under, so that spot names every one of them. With too few of them for that, it frees
    none, and nor does a team whose roster is locked by a player already on reserve
    (`unqualified`).

    With more such players than open reserve spots, the order is Claude's choice. During the
    season those whose status lasts longest go first: `brief` are the players whose status does not
    cover the week a pickup who has played is for, and they go last, and among them and the others
    `RESERVE_ORDER` decides. Then those `later` has no value for, then those it says are worth
    most after this season, and then the first by name.

    `between_seasons` is for a list that counts only the seasons to come. A status that covers one
    week covers none of theirs, so no such player is moved. The order there starts from `later`:
    one who is left can be the drop, so he should be the cheapest, and one with no later value is
    never the drop, so left behind he only fills a spot.
    """
    if unqualified(league, lineup):
        return ()
    statuses = reserve_statuses(league.settings)
    if between_seasons:
        statuses -= SHORT_TERM
    bench_locks = league.settings.bench_lock == TURNED_ON
    free = max((league.settings.reserve_slots or 0) - len(lineup.reserve), 0)
    staying = {player.player_id for player in (*lineup.reserve, *lineup.taxi)} | set(lapsed)
    starters = [
        item.player
        for item in lineup.starters
        if item.player is not None and item.player.player_id not in started
    ]
    bench = [player for player in lineup.bench if not (bench_locks and player.player_id in started)]
    able = [
        player
        for player in (*starters, *bench)
        if _status(player) in statuses and player.player_id not in staying
    ]
    worth = later or {}
    able.sort(
        key=lambda item: (
            item.player_id in brief,
            0 if between_seasons else RESERVE_ORDER[_status(item)],
            -worth.get(item.player_id, math.inf),
            item.name,
            item.player_id,
        )
    )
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
