"""The free agents worth picking up between seasons in a dynasty league renewed for the next.

Until the next season has a week 1, no week is left for a pickup to add points in, so a move
counts only the seasons to come: the target's later value less the drop's, from the league's
values (`values/worth.py`), as `values` counts them then. Every move is a stash, and it needs
what a stash needs during the season, `STASH_MARGIN` points.

The first move is the one that adds most to the roster as it is, and each after it the one
that adds most with the moves above it made. With no lineup to look at, what one move adds
does not depend on the others, so the free agent worth most goes with the player who costs
least, the next with the next, and the open roster spots go first. During the season the
first two moves are also checked as a pair (`targets.py`). Here no pair adds more than the
first two found this way, so that check would change nothing. Pairing the free agents with
the players on the roster and the open spots another way can list more moves of
`STASH_MARGIN` points or more each, but they add less than `STASH_MARGIN` points over the
moves listed for each move more. A player with no later value is never the drop, because
what he would cost is not known, as in a trade between seasons.

No bid is suggested: a bid goes by the points a move adds in a season's weeks.
"""

from collections.abc import Iterable

from sportstools.sleeper.lineup import TeamLineup
from sportstools.values.worth import LeagueValues, PlayerValue
from sportstools.waivers.targets import (
    MAX_TARGETS,
    STASH_MARGIN,
    Target,
    WaiverAdvice,
    has_players,
    made_first,
    without_players,
)


def _later(value: PlayerValue) -> float:
    return value.later or 0.0


def _reasons(
    target: PlayerValue, drop: PlayerValue | None, made: int, counted: str
) -> tuple[str, ...]:
    """What a move is counted with, and what both players are worth in the seasons counted."""
    name, later = target.outlook.name, _later(target)
    worth = f"{name} is worth {later:.1f} points over a replacement player"
    if drop is not None:
        worth += f", and {drop.outlook.name} {_later(drop):.1f}"
        later -= _later(drop)
    plays = (
        f"He scores {target.rate:.1f} points in an average game, and players of his position "
        f"and age go on to play {target.seasons or 0.0:.1f} more seasons on average."
    )
    found = (f"Over {counted}: {worth} ({later:+.1f}).", plays)
    return (made_first(made), *found) if made else found


def find_stashes(  # noqa: PLR0913 - the optional arguments are named
    lineup: TeamLineup,
    free_agents: Iterable[str],
    values: LeagueValues,
    over: str,
    *,
    counted: str,
    open_spots: int = 0,
    budget_left: int | None = None,
) -> WaiverAdvice:
    """The free agents worth picking up for the seasons to come, best first, with a drop for
    each once the open roster spots are used.

    `values` are the league's values between seasons, `over` says that the season before is
    over, and `counted` names the seasons the values count, as in "the seasons from 2027 on".
    """
    if not has_players(lineup):
        return without_players(())
    pool = set(free_agents)
    members = {item.player.player_id for item in lineup.starters if item.player is not None}
    members |= {player.player_id for player in lineup.bench}
    valued = [value for value in values.values if value.later is not None]
    best = sorted(
        (value for value in valued if value.player_id in pool),
        key=lambda value: (-_later(value), value.outlook.name, value.player_id),
    )
    cheapest = sorted(
        (value for value in valued if value.player_id in members),
        key=lambda value: (_later(value), value.rate, value.outlook.name, value.player_id),
    )
    # A drop for each move: nobody for as many as there are open spots, then the cheapest.
    drops: list[PlayerValue | None] = [*([None] * open_spots), *cheapest]
    targets: list[Target] = []
    for target, drop in zip(best[:MAX_TARGETS], drops, strict=False):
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
                reasons=_reasons(target, drop, made, counted),
                later=later,
                stash=True,
                made=made,
            )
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
    )
