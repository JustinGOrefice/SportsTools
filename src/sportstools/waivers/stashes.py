"""The free agents worth picking up between seasons in a dynasty league renewed for the next,
and in one still playing for a team with no week left that counts.

Until the next season has a week 1, no week is left for a pickup to add points in, so a move
counts only the seasons to come: the target's later value less the drop's, from the league's
values (`values/worth.py`), as `values` counts them then. Every move is a stash, and it needs
what a stash needs during the season, `STASH_MARGIN` points.

The first move is the one that adds most to the roster as it is, and each after it the one
that adds most with the moves above it made. With no lineup to look at, what one move adds
does not depend on the others, so the free agent worth most goes with the player who costs
least, the next with the next, and the open roster spots go first. After those go the spots
that open when a player moves to an open reserve spot: one listed on injured reserve or as
physically unable to perform, or, where the league's settings let him on reserve, one suspended
or listed DNR or NA. Out and Doubtful cover one week, which is none of the seasons to come. The
move names him, and he can no longer be the drop, as he fills no roster spot. During the season
the first two moves are also checked as a pair (`targets.py`). Here no pair adds more than the
first two found this way, so that check would change nothing. Pairing the free agents with the
players on the roster and the open spots another way can list more moves of `STASH_MARGIN` points
or more each, but they add less than `STASH_MARGIN` points over the moves listed for each move
more. A player with no later value is never the drop, because what he would cost is not known, as
in a trade between seasons.

A dynasty team with no week left that counts while its league's season goes on gets the same
list (`in_season`): one that can no longer play for first, second or third place, or make the
playoffs. Its players whose games this week have kicked off are not the drop.

No bid is suggested: a bid goes by the points a move adds in a season's weeks.
"""

from collections.abc import Collection, Iterable, Sequence

from sportstools.sleeper.lineup import TeamLineup
from sportstools.values.worth import LeagueValues, PlayerValue
from sportstools.waivers.pool import Spot
from sportstools.waivers.targets import (
    MAX_TARGETS,
    STASH_MARGIN,
    Target,
    WaiverAdvice,
    has_players,
    made_first,
    reserve_reasons,
    without_players,
)


def _later(value: PlayerValue) -> float:
    return value.later or 0.0


def _reasons(  # noqa: PLR0913 - what the rate is an average of is named
    target: PlayerValue,
    drop: PlayerValue | None,
    to_reserve: Spot,
    made: int,
    counted: str,
    *,
    in_season: bool,
) -> tuple[str, ...]:
    """What a move is counted with, what both players are worth in the seasons counted, and
    who has to move to reserve to make room for it. While the season goes on a player's rate is
    his projection for the weeks left, and after it what he averaged."""
    name, later = target.outlook.name, _later(target)
    worth = f"{name} is worth {later:.1f} points over a replacement player"
    if drop is not None:
        worth += f", and {drop.outlook.name} {_later(drop):.1f}"
        later -= _later(drop)
    scores = f"He scores {target.rate:.1f} points in an average game"
    if in_season:
        scores = (
            f"He is projected to score {target.rate:.1f} points in a game he plays, on average "
            "over the weeks left"
        )
    plays = (
        f"{scores}, and players of his position and age go on to play "
        f"{target.seasons or 0.0:.1f} more seasons on average."
    )
    found = [f"Over {counted}: {worth} ({later:+.1f}).", plays]
    if to_reserve:
        found += reserve_reasons(to_reserve)
    return (made_first(made), *found) if made else tuple(found)


def find_stashes(  # noqa: PLR0913 - the optional arguments are named
    lineup: TeamLineup,
    free_agents: Iterable[str],
    values: LeagueValues,
    over: str,
    *,
    counted: str,
    open_spots: int = 0,
    reserve_spots: Sequence[Spot] = (),
    started: Collection[str] = (),
    budget_left: int | None = None,
    in_season: bool = False,
) -> WaiverAdvice:
    """The free agents worth picking up for the seasons to come, best first, with a drop for
    each once the open roster spots are used, and the `reserve_spots` that a move to reserve
    opens, as `pool.reserve_spots` gives them.

    `values` are the league's values, of which only what each player is worth after the season
    counts, `over` says why, that the season is over or that no week left of it counts for the
    team, and `counted` names the seasons that do, as in "the seasons from 2027 on". `started`
    are the players whose games this week have kicked off, and `in_season` says that the
    league's season goes on.
    """
    if not has_players(lineup):
        return without_players(())
    pool = set(free_agents)
    members = {item.player.player_id for item in lineup.starters if item.player is not None}
    members |= {player.player_id for player in lineup.bench}
    # Every spot a move to reserve opens is used before anybody is dropped, so by then each of
    # these players has moved.
    members -= {player.player_id for spot in reserve_spots for player in spot}
    # A player whose game has kicked off is never the drop, as in the lists during the season.
    locked = members.intersection(started)
    members -= locked
    valued = [value for value in values.values if value.later is not None]
    best = sorted(
        (value for value in valued if value.player_id in pool),
        key=lambda value: (-_later(value), value.outlook.name, value.player_id),
    )
    cheapest = sorted(
        (value for value in valued if value.player_id in members),
        key=lambda value: (_later(value), value.rate, value.outlook.name, value.player_id),
    )
    # Who goes for each move: nobody for as many as there are open spots, then those who move to
    # reserve, then the cheapest drop.
    going: list[tuple[Spot, PlayerValue | None]] = [((), None)] * open_spots
    going += [(spot, None) for spot in reserve_spots]
    going += [((), drop) for drop in cheapest]
    targets: list[Target] = []
    for target, (to_reserve, drop) in zip(best[:MAX_TARGETS], going, strict=False):
        later = _later(target) - (_later(drop) if drop is not None else 0.0)
        if later < STASH_MARGIN:
            break  # each one after him is worth no more, and costs no less
        made = len(targets)
        targets.append(
            Target(
                player=target.outlook,
                drop=drop.outlook if drop is not None else None,
                gain=0.0,
                chance=0.0,
                weeks=(),
                adds=None,
                bid=None,
                reasons=_reasons(target, drop, to_reserve, made, counted, in_season=in_season),
                later=later,
                stash=True,
                made=made,
                to_reserve=to_reserve,
            )
        )
    held = not targets and any(
        _later(best[0]) - _later(value) >= STASH_MARGIN
        for value in valued
        if best and value.player_id in locked
    )
    return WaiverAdvice(
        weeks=(),
        targets=tuple(targets),
        watched=(),
        open_spots=open_spots,
        budget_left=budget_left,
        pool=len(pool),
        counts_later=True,
        later_cap=values.later_cap,
        over=over,
        in_season=in_season,
        held=held,
    )
