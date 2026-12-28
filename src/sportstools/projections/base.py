"""The interface every projection source meets, so a source can be swapped.

A source projects each player's stat line for a week, in Sleeper's stat names (`pass_yd`,
`rec`, `rush_td`). Points are worked out afterwards under each league's own scoring, because
the same stat line is worth different points in different leagues.

There is no spread for each statistic. Statistics move together (a receiver's catches, yards
and touchdowns rise and fall as one), so a spread in points cannot be built from them without
knowing how. Instead the spread is measured in points, under each league's scoring, from how
far a source's past projections missed: see `spread.py`.
"""

from collections.abc import Collection, Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Protocol


@dataclass(frozen=True)
class StatProjection:
    """A player's expected stat line for one game, if he plays."""

    player_id: str
    position: str
    # The expected amount of each statistic, by Sleeper stat name.
    stats: Mapping[str, float]
    # How many past games the projection rests on.
    games: int
    opponent: str | None = None
    # The multiplier applied for the points the betting lines expect from the team.
    matchup: float = 1.0
    notes: tuple[str, ...] = field(default=())
    # Absent teammates whose chances were handed to the player, by Sleeper id, and what
    # those chances add to each of his statistics.
    covering: tuple[str, ...] = ()
    covering_stats: Mapping[str, float] = field(default_factory=dict)


@dataclass(frozen=True)
class PointsProjection:
    """A player's expected fantasy points under one league's scoring, if he plays."""

    player_id: str
    mean: float
    # One standard deviation around `mean`: the typical miss of past projections like it.
    sd: float


class SpreadShape(StrEnum):
    """How the spread of a player on offence or a kicker follows the size of his projection.

    Every source uses `STEPS`. The others are there to be tried beside it with
    `scripts/matchup_lean.py`, and changing a source's `spread_shape` puts one in use. That
    is the owner's decision (ROADMAP.md, Phase 7, "Fitting the usage model's settings
    again"). A team defence and an individual defender have the steps under each, which
    their own spread settings were measured with.
    """

    # One typical miss for each group of `BUCKET_EDGES` in `spread.py`.
    STEPS = "steps"
    # Read off a line from each group's average to the next one's, flat past either end.
    BETWEEN = "between"
    # The same, with groups half as wide (`FINER_EDGES`).
    FINER = "finer"
    # Read off one straight line through every past squared miss at the position.
    LINE = "line"


class ProjectionSource(Protocol):
    """Anything that projects players' stat lines for a week."""

    @property
    def spread_scale(self) -> float:
        """How much wider its spreads are than its typical past miss: see `spread.py`."""

    @property
    def full_point_spread_scale(self) -> float:
        """The same for a player whose catch scores a full point: see `spread.py`."""

    @property
    def spread_shape(self) -> SpreadShape:
        """How its players' spreads follow the size of a projection: see `spread.py`."""

    def project_week(
        self,
        season: int,
        week: int,
        teams: Mapping[str, str | None] | None = None,
        absent: Collection[str] | None = None,
    ) -> Mapping[str, StatProjection]:
        """Projections by Sleeper player id, for the players with a game that week.

        `teams` gives each player's current team, which decides his game; a player mapped
        to None is a free agent and gets no projection. A player left out of `teams` is
        taken to be on the team he last played for. `absent` lists the players not
        expected to play; a source may hand their chances to their teammates. Without it
        the source goes by its own data, and an absent player is still projected.
        """

    def project_average(self, season: int, week: int) -> Mapping[str, StatProjection]:
        """What each player with past games would do in an average game, by Sleeper player id.

        It is his projection from his games before `week`, as `project_week` makes it, but
        for a game against an average opponent with no betting line, with all his teammates
        there, and on the team he last played for. It is his rate with nothing of one week
        in it, for the seasons after this one. The schedule is not looked at, so a player
        whose team has no game, or who has no team, has one too.
        """
