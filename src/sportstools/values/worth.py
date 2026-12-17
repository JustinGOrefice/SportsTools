"""What each player is worth in one league for the rest of this season.

A player's value is the expected points he scores over the weeks left, from this week to
the league's last week of playoffs, minus what a replacement player at his position would
score over the same weeks. The replacement player is the best one a league of this size,
with these starting slots, leaves out of its lineups:

- Every team fills each starting slot, so a league of 12 teams with one QB slot starts the
  12 best quarterbacks, and the 13th best is the replacement at QB.
- A slot that takes one position is filled first. A slot that takes several (FLEX,
  SUPER_FLEX) is then filled with the best player left at any position it takes, the
  slot taking the fewest positions first, so a FLEX slot raises the bar at running back,
  receiver and tight end by as many players as it takes from each.

A value above zero is what a player adds over someone a team could find, and the same
sum is what the trade analyzer and the waiver wire set players against each other with.
A value below zero is a player a team in this league would not start.

Each league's own scoring, slots and size go in, so the same player can be worth more in
one league than another. Weeks in which a player has a bye, or is ruled out by an injury
that only covers this week (out or doubtful), count nothing; he counts in full in the
later weeks. A player on injured reserve, or with another status that rules him out,
counts nothing in any week. Positions without projections, such as team defences and
individual defenders, are not valued, and their slots are left out of the count.
"""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace

from sportstools.lineup.advice import is_ruled_out
from sportstools.projections.models import POSITIONS
from sportstools.projections.outlook import PlayerOutlook
from sportstools.sleeper.models import RosterSlots

# Injury statuses that rule a player out this week and say nothing about the weeks after.
SHORT_TERM = frozenset({"out", "doubtful"})


@dataclass(frozen=True)
class Replacement:
    """The replacement player at one position: the best one the league leaves out."""

    position: str
    # How many players at the position the league's lineups start.
    starters: int
    # His expected points over the weeks. Zero when every player at the position starts.
    points: float

    @property
    def rank(self) -> int:
        """Where he ranks at his position: one past the last starter."""
        return self.starters + 1


@dataclass(frozen=True)
class PlayerValue:
    """One player's worth in a league for the rest of this season."""

    outlook: PlayerOutlook
    # His expected points over the weeks.
    points: float
    # How many of the weeks he is expected to play: not on a bye and not ruled out.
    weeks: int
    # The replacement player's expected points over the same weeks.
    replacement: float

    @property
    def player_id(self) -> str:
        return self.outlook.player_id

    @property
    def value(self) -> float:
        """The expected points he adds over a replacement player at his position."""
        return self.points - self.replacement


@dataclass(frozen=True)
class LeagueValues:
    """Every valued player in a league, the most valuable first, and how they were valued."""

    # The weeks the values cover, the current one first.
    weeks: tuple[int, ...]
    teams: int
    values: tuple[PlayerValue, ...]
    replacements: Mapping[str, Replacement]

    def get(self, player_id: str) -> PlayerValue | None:
        return next((value for value in self.values if value.player_id == player_id), None)


def healed(outlooks: Mapping[str, PlayerOutlook]) -> dict[str, PlayerOutlook]:
    """Outlooks for a later week, without the injury statuses that only cover this week."""
    return {
        player_id: replace(outlook, injury_status=None)
        if (outlook.injury_status or "").casefold() in SHORT_TERM
        else outlook
        for player_id, outlook in outlooks.items()
    }


def _expected(outlook: PlayerOutlook | None) -> float | None:
    """What a player is expected to score in a week. None when he has no projection."""
    if outlook is None or outlook.points is None:
        return None
    return 0.0 if is_ruled_out(outlook) else outlook.points


def season_points(
    weeks: Sequence[Mapping[str, PlayerOutlook]],
) -> dict[str, tuple[PlayerOutlook, float, int]]:
    """Each player's outlook, expected points over the weeks and the weeks he plays.

    `weeks` holds each week's outlooks, the current week first, as `Projector.outlooks`
    gives them. The later weeks are read without the statuses that only cover this week.
    A player with no projection in any week is left out.
    """
    if not weeks:
        return {}
    first, *later = weeks
    readings = [first, *(healed(week) for week in later)]
    totals: dict[str, tuple[PlayerOutlook, float, int]] = {}
    for player_id in first:
        expected = [_expected(week.get(player_id)) for week in readings]
        if all(points is None for points in expected):
            continue
        played = [points for points in expected if points]
        totals[player_id] = (first[player_id], sum(played), len(played))
    return totals


def _valued_positions(slot: str) -> frozenset[str]:
    return RosterSlots.eligible_positions(slot) & frozenset(POSITIONS)


def replacement_levels(
    slots: Iterable[str], teams: int, points: Mapping[str, Sequence[float]]
) -> dict[str, Replacement]:
    """The replacement player at each position the league can start.

    `points` holds each position's players' expected points. A slot is filled by every
    team, the slots that take one position first and the slots that take several after,
    the narrowest first.
    """
    taken: dict[str, int] = {}
    ranked = {position: sorted(players, reverse=True) for position, players in points.items()}
    eligible = [positions for slot in slots if (positions := _valued_positions(slot))]
    for positions in eligible:
        taken.update({position: 0 for position in positions})
    for positions in sorted(eligible, key=len):
        for _ in range(teams):
            # The best player left at any position the slot takes.
            left = [
                (ranked[position][taken[position]], position)
                for position in sorted(positions)
                if taken[position] < len(ranked.get(position, ()))
            ]
            if left:
                best = max(left, key=lambda item: item[0])[1]
                taken[best] += 1
    return {
        position: Replacement(
            position,
            starters=count,
            points=ranked[position][count] if count < len(ranked.get(position, ())) else 0.0,
        )
        for position, count in taken.items()
    }


def league_values(
    slots: Sequence[str],
    teams: int,
    weeks: Sequence[int],
    outlooks: Sequence[Mapping[str, PlayerOutlook]],
) -> LeagueValues:
    """Each player's value for the rest of the season in a league.

    `slots` are the league's starting slots and `teams` its number of teams. `outlooks`
    holds each of `weeks`' outlooks for every player to value, and for the players the
    replacement level is found among: a whole league's worth, free agents included.
    """
    totals = season_points(outlooks)
    startable = {position for slot in slots for position in _valued_positions(slot)}
    by_position: dict[str, list[float]] = {}
    for outlook, points, _ in totals.values():
        if outlook.position in startable:
            by_position.setdefault(outlook.position, []).append(points)
    replacements = replacement_levels(slots, teams, by_position)
    values = [
        PlayerValue(outlook, points, played, replacements[outlook.position].points)
        for outlook, points, played in totals.values()
        if outlook.position in replacements
    ]
    values.sort(key=lambda found: (-found.value, found.outlook.name, found.player_id))
    return LeagueValues(tuple(weeks), teams, tuple(values), replacements)
