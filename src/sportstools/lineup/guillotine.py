"""A league that cuts the team with the lowest score each week, until one team is left.

Sleeper marks such a league with type 3 in its settings, and gives the last week it cut a
team in as `last_chopped_leg`. It documents neither, and the owner chose on 2026-12-25 (#290)
to read both. Sleeper empties the roster of a team it cuts, and its matchups were seen to
show the players of the cut teams again once such a league was over. So while the league is
in play, between its draft and Sleeper listing it as complete, a team is in it while it has a
player on any of its lists, the reserve and taxi lists included, and a team with none has
been cut.

Sleeper's documentation does not say how many teams are cut each week, or from which week.
One team is taken to be cut each week. The teams that still have players say how many have
been cut, and `last_chopped_leg` says when the last cut was made, which also covers the days
after a cut before Sleeper's week moves on. The week of the next cut is the later of the week
after it and the league's first week plus the teams cut so far, so a league list read before
the latest cut, and a first cut that came after the league's first week, are both read right.
Before any team has been cut, a week whose games are over with every team still in is taken to
have had no cut, as in a league whose first cut comes after its first week, so the next cut is
no earlier than the latest week up to the one looked at whose week before is over
(`earliest_cut`). After a week with two cuts the count runs a week long. The last two teams
play in the week of the next cut plus the teams left, less two.

The reviews, and a league Sleeper lists as complete, read no rosters, and the count comes from
the settings alone: the league's first week plus its teams, less two, or the week of the last
cut where that is later.
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass

from sportstools.sleeper.lineup import TeamLineup
from sportstools.sleeper.models import (
    DRAFTING,
    EMPTY_SLOT,
    LEAGUE_COMPLETE,
    PRE_DRAFT,
    League,
    Roster,
)

# What a team Sleeper has cut is told in place of its lineup, its matchup and its other
# figures.
CUT = (
    "Your team has been cut: this league cuts the lowest score each week, and Sleeper shows "
    "your team without players."
)
# In a best-ball league that cuts the lowest score each week, after the chances to still be in
# the league in a later week, and the weights they give: a later week counts each team as the
# start/sit engine would set its lineup, where Sleeper starts each team's best lineup.
BEST_BALL_LATER = (
    "Later weeks count each team with the lineup the start/sit engine would set, not its best "
    "lineup of the week, which undercounts every team, and most of all a team with a deep bench."
)

# The statuses of a league that is not in play: before its draft, during it, and once it is
# over.
NOT_IN_PLAY = frozenset({PRE_DRAFT, DRAFTING, LEAGUE_COMPLETE})


def in_league(roster: Roster) -> bool:
    """Whether a team has a player on any of its lists, the reserve and taxi lists included."""
    lists = (roster.players, roster.starters, roster.reserve, roster.taxi)
    return any(player_id != EMPTY_SLOT for found in lists for player_id in found)


def lineup_in_league(lineup: TeamLineup) -> bool:
    """Whether a team's lineup has a player anywhere: a starter, or a player on its bench, its
    reserve list or its taxi list."""
    return bool(
        any(item.player for item in lineup.starters)
        or lineup.bench
        or lineup.reserve
        or lineup.taxi
    )


def in_play(league: League) -> bool:
    """Whether a league cuts a team each week and is in play: its draft is over and Sleeper
    does not list it as complete."""
    return league.is_guillotine and league.status not in NOT_IN_PLAY


def is_cut(league: League, lineup: TeamLineup) -> bool:
    """Whether Sleeper has cut a team from a league in play that cuts a team each week: the
    team has no player on any of its lists.

    A team of only players on its reserve or taxi list is still in, and so is every team
    before the league's draft, when no team has players yet.
    """
    return in_play(league) and not lineup_in_league(lineup)


@dataclass(frozen=True)
class Cuts:
    """Where a league that cuts a team each week stands."""

    # How many teams it started with.
    teams: int
    # How many are left.
    left: int
    # The roster ids of the teams left, where the rosters were read. None where the count
    # comes from the settings alone.
    members: frozenset[int] | None
    # The week whose lowest score is the next to be cut.
    next_week: int
    # The week the last two teams play, which may come after week 17. No week after it counts.
    end: int


def earliest_cut(league: League, week: int, over: Callable[[int], bool]) -> int | None:
    """The earliest week the first cut of a league that cuts a team each week can be in, seen
    from `week`: the latest week from the league's first to `week` whose week before is
    `over`, as `over` says of a week's games, or the league's first week where there is none,
    as before it begins. A week whose games are over with no team cut is taken to have had no
    cut, as in a league whose first cut comes after its first week. None in any other
    league."""
    if not league.is_guillotine:
        return None
    start = league.settings.start_week or 1
    return next((found for found in range(week, start, -1) if over(found - 1)), start)


def cuts(
    league: League, rosters: Sequence[Roster] | None = None, *, earliest: int | None = None
) -> Cuts | None:
    """Where a league that cuts a team each week stands, from its `rosters` while it is in
    play, or else from its settings. None in any other league, and where its number of teams
    is not known.

    The rosters are not read once Sleeper lists the league as complete, since its matchups
    were seen to show the cut teams' players again once such a league was over, nor while no
    team has a player.

    While every team is still in and `last_chopped_leg` names no cut, the next cut is no
    earlier than `earliest`, as `earliest_cut` gives it, where it is given. A team the rosters
    show without players, as from a league list read before the first cut, counts as cut, so
    the rule is not used then.
    """
    if not league.is_guillotine:
        return None
    settings = league.settings
    start = settings.start_week or 1
    teams = league.total_rosters or len(rosters or ())
    if not teams:
        return None
    last_cut = settings.last_chopped_leg or 0
    after = max(last_cut + 1, start) if last_cut else start
    members = (
        frozenset(roster.roster_id for roster in rosters if in_league(roster))
        if rosters is not None and in_play(league)
        else frozenset()
    )
    if members:
        left = len(members)
        next_week = max(after, start + max(teams - left, 0))
        if earliest is not None and not last_cut and left >= teams:
            next_week = max(next_week, earliest)
        return Cuts(teams, left, members, next_week, next_week + left - 2)
    cut = min(max(last_cut - start + 1, 0), teams - 1) if last_cut else 0
    left = teams - cut
    return Cuts(teams, left, None, after, after + left - 2)


def open_week(
    league: League,
    week: int,
    rosters: Sequence[Roster] | None = None,
    *,
    earliest: int | None = None,
) -> int:
    """The first week from `week` whose lineups still count in a league: the week of the next
    cut where it comes later, in a league in play that cuts a team each week, as when Sleeper
    has made a week's cut before its own week moves on, counted as `cuts` counts it with
    `earliest`. `week` itself in any other league."""
    found = cuts(league, rosters, earliest=earliest) if in_play(league) else None
    return week if found is None else max(week, found.next_week)
