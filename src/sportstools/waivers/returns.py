"""When a free agent on injured reserve can play again, and the chance that he does.

Since 2022 the NFL lets a player on injured reserve come back once he has missed four of
his team's games. nflverse's weekly rosters say which week he went on it, so the schedule
gives the first week he may play. No documented source says when he will.

How often such players came back was measured on nflverse's weekly rosters and results
for 2022 to 2024. Of the players who had scored 4 PPR points a game or more before going
on injured reserve, about 6 in 10 did not play again that season. The chance of a return
was highest in the first game he was allowed to play, 0.19 for those not yet back, then
0.16 in the second and about 0.09 in each of the next four. After those, almost none came
back. On 2025 and 2026, over 102 such players and the 482 games they were allowed to play,
the same chances expected them to have come back for 183 of those games, and they had for
182.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from sportstools.projections.models import Placement, Schedule

# Sleeper's injury status for a player on injured reserve, compared without case.
INJURED_RESERVE = "ir"

# The games a player on injured reserve has to miss before he may play again.
RESERVE_GAMES = 4

# The chance he plays in each of his team's games once he is allowed to, if he has not yet:
# the first, the second and the four after them. After those he is not expected back.
RETURN_CHANCES = (0.19, 0.16, 0.09, 0.09, 0.09, 0.09)


@dataclass(frozen=True)
class Return:
    """A player on injured reserve, and the chance that he has come back by each week."""

    # The week he went on injured reserve.
    placed: int
    # The first week he may play: his team's game after the four he has to miss.
    earliest: int
    # By week, from the week looked at: the chance he has come back by then. Weeks without
    # a chance, such as his team's bye, are left out.
    chances: Mapping[int, float]

    def by_end(self) -> float:
        """The chance that he plays again this season."""
        return max(self.chances.values(), default=0.0)

    def by(self, week: int) -> float:
        """The chance that he has come back by `week`. A week without a chance of its own,
        such as his team's bye, keeps the chance of the week before it."""
        return max((chance for when, chance in self.chances.items() if when <= week), default=0.0)


def expected_return(
    schedule: Schedule, placed: Placement, team: str | None, week: int
) -> Return | None:
    """When a player on injured reserve may play, and the chance he has by each week from
    `week` on. Games he was allowed to play before `week` passed without him, so their
    chances are not counted.

    None for a player without a team, and for one whose team has too few games left for
    him to come back this season.
    """
    if team is None:
        return None
    games = sorted(
        game.week
        for game in schedule.games
        if game.season == placed.season and team in (game.home, game.away)
        if game.week >= placed.week
    )
    if len(games) <= RESERVE_GAMES:
        return None
    allowed = games[RESERVE_GAMES:]
    chances = {}
    still_out = 1.0
    for index, game_week in enumerate(allowed[: len(RETURN_CHANCES)]):
        if game_week < week:
            continue
        still_out *= 1 - RETURN_CHANCES[index]
        chances[game_week] = 1 - still_out
    if chances:
        # The weeks after his last chance keep it: once back, he is expected to play.
        last = max(chances.values())
        chances |= {game_week: last for game_week in allowed if game_week > max(chances)}
    return Return(placed.week, allowed[0], chances)


def kept(chances: Sequence[float], spare: int, count: int) -> tuple[float, ...]:
    """The chance that each of a team's `count` players worth least, the least first, is still
    on its roster once its players on injured reserve who come back have taken their spots.

    Each of those players comes back at his chance in `chances`, on his own. He takes one of the
    `spare` open roster spots, and once they are gone the player worth least goes to make room
    for him. So the player at place `n`, counted from 0, stays while no more than `spare + n` of
    them are back.
    """
    # The chance that exactly so many of them are back, by how many.
    back = [1.0]
    for chance in chances:
        back = [
            (back[many] if many < len(back) else 0.0) * (1.0 - chance)
            + (back[many - 1] * chance if many > 0 else 0.0)
            for many in range(len(back) + 1)
        ]
    return tuple(min(sum(back[: max(spare, 0) + place + 1]), 1.0) for place in range(count))
