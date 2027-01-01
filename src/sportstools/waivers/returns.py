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

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from itertools import product

from sportstools.projections.models import Placement, Schedule
from sportstools.projections.outlook import RULED_OUT, SHORT_TERM
from sportstools.sleeper.lineup import TeamLineup

# Sleeper's injury status for a player on injured reserve, compared without case.
INJURED_RESERVE = "ir"

# The games a player on injured reserve has to miss before he may play again.
RESERVE_GAMES = 4

# The chance he plays in each of his team's games once he is allowed to, if he has not yet:
# the first, the second and the four after them. After those he is not expected back.
RETURN_CHANCES = (0.19, 0.16, 0.09, 0.09, 0.09, 0.09)


@dataclass(frozen=True)
class Return:
    """A player on injured reserve, and the chance that he has come back by each week. Or a
    player who comes off the reserve list in full from the next week (`off_reserve`), where
    `injured` is False."""

    # The week he went on injured reserve.
    placed: int
    # The first week he may play: his team's game after the four he has to miss.
    earliest: int
    # By week, from the week looked at: the chance he has come back by then. Weeks without
    # a chance, such as his team's bye, are left out.
    chances: Mapping[int, float]
    # Whether he is on injured reserve, back at a chance measured for it. False for one who
    # is fit, or whose Out or Doubtful tag covers this week alone, and is back in full.
    injured: bool = True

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


def kept(
    holders: Sequence[str], back: Mapping[str, float], limit: int, order: Sequence[str]
) -> dict[str, float]:
    """The chance that a player stays on a roster of `limit` players once those who may be back,
    by id in `back` with the chance that each is, have come back: for one who holds a spot
    (`holders`) the chance that he stays, and for one who may be back the chance that he stays
    once he is. A player left out always stays.

    Each comes back on his own, at his chance. Whenever more are on the roster than it holds, the
    first of them in `order`, the player worth least first, go, whether or not they have just
    come back. A team over its limit already frees no spot for them, but nobody goes for the
    players it holds now. A player `order` leaves out never goes. Every way the returns can fall
    is counted, which takes long only for many players who may be back: a team rarely has more
    than three.
    """
    ids = list(back)
    limit = max(limit, len(holders))
    stays: dict[str, float] = {}
    present: dict[str, float] = {}
    for returned in product((False, True), repeat=len(ids)):
        came = [player_id for player_id, is_back in zip(ids, returned, strict=True) if is_back]
        chance = math.prod(back[pid] if pid in came else 1.0 - back[pid] for pid in ids)
        if chance <= 0:
            continue
        members = {*holders, *came}
        going = [player_id for player_id in order if player_id in members]
        going = going[: max(len(members) - limit, 0)]
        for player_id in members:
            present[player_id] = present.get(player_id, 0.0) + chance
            if player_id not in going:
                stays[player_id] = stays.get(player_id, 0.0) + chance
    return {
        player_id: stays.get(player_id, 0.0) / total
        for player_id, total in present.items()
        if stays.get(player_id, 0.0) < total * (1.0 - 1e-9)
    }


def off_reserve(lineup: TeamLineup, weeks: Sequence[int]) -> dict[str, Return]:
    """The players of a team who come off its reserve list from the week after the first of
    `weeks`, in full, by player id: those on it who are fit, with no status that rules them
    out, or whose Out or Doubtful tag covers one week, and those whom a move may send there by
    such a tag, on its bench or in a starting slot.

    On the bench such a player counts in full from the next week on, since his tag covers the
    week looked at alone (`values.worth.healed`). The owner chose on 2027-01-01 that he counts
    the same way on the reserve list, taking a roster spot once back (#427). Any other status
    there, suspended, DNR, NA or PUP among them, counts in no week, as does IR, which
    `expected_return` counts where the week he went on it is known.
    """
    later = weeks[1:]
    if not later:
        return {}
    back = Return(
        placed=weeks[0], earliest=later[0], chances=dict.fromkeys(later, 1.0), injured=False
    )

    def status(player_status: str | None) -> str:
        return (player_status or "").casefold()

    on_team = [item.player for item in lineup.starters if item.player is not None]
    found = {
        player.player_id: back
        for player in (*on_team, *lineup.bench)
        if status(player.injury_status) in SHORT_TERM
    }
    found |= {
        player.player_id: back
        for player in lineup.reserve
        if status(player.injury_status) in SHORT_TERM
        or status(player.injury_status) not in RULED_OUT
    }
    return found
