"""The data the projections are built from: past games and the schedule.

Statistics are keyed by Sleeper's stat names (`pass_yd`, `rec`, `rush_td`), the same names a
league's scoring settings use, so a stat line can be scored under any league's rules.
"""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from sportstools.sleeper import models as sleeper

# The positions of the players on offence and the kickers, whose statistics come from
# nflverse's player statistics.
PLAYER_POSITIONS = ("QB", "RB", "WR", "TE", "K")

KICKER = "K"

# A team defence: one for each NFL team, which Sleeper lists as a player whose id and team
# are both the team's code.
TEAM_DEFENCE = "DEF"

# Individual defenders' positions, as Sleeper's lineup slots name them: linemen, linebackers
# and defensive backs.
DEFENDER_POSITIONS = sleeper.DEFENDER_POSITIONS

# The positions the projections cover. Individual defenders (DL, LB and DB) have statistics
# in nflverse's player statistics too, but a model of their own (`defenders.py`).
POSITIONS = (*PLAYER_POSITIONS, TEAM_DEFENCE, *DEFENDER_POSITIONS)

# The opponent in a game that stands for any other: no team, so none that has allowed more
# or less than another.
NO_OPPONENT = ""

# How long after a game's kickoff its statistics are waited for. nflverse has mostly published
# them by the next morning, and has them for every game finished since 2013, so a game still
# without any by then is left out rather than hold its week back for good.
STATISTICS_WAIT = timedelta(days=3)


@dataclass(frozen=True)
class GameLog:
    """What one player did in one game."""

    season: int
    week: int
    team: str
    opponent: str
    stats: Mapping[str, float]
    # The share of his team's offensive snaps he was on the field for, from 0 to 1. None
    # when the snap counts do not list him for the game.
    snap_share: float | None = None

    @property
    def when(self) -> tuple[int, int]:
        return (self.season, self.week)


@dataclass(frozen=True)
class Game:
    season: int
    week: int
    home: str
    away: str
    kickoff: datetime | None = None
    # The points the betting lines expect each team to score.
    home_implied: float | None = None
    away_implied: float | None = None
    played: bool = False

    def opponent_of(self, team: str) -> str:
        return self.away if team == self.home else self.home

    def implied_for(self, team: str) -> float | None:
        return self.home_implied if team == self.home else self.away_implied


def average_game(season: int, week: int, team: str) -> Game:
    """A game that stands for any other: against nobody in particular, with no betting line."""
    return Game(season, week, team, NO_OPPONENT)


class Schedule:
    """Every game, looked up by season, week and team."""

    def __init__(self, games: Iterable[Game]) -> None:
        self.games = tuple(games)
        self._by_team = {
            (game.season, game.week, team): game
            for game in self.games
            for team in (game.home, game.away)
        }

    def game_for(self, season: int, week: int, team: str | None) -> Game | None:
        """The team's game that week. None on a bye, or for a player without a team."""
        return self._by_team.get((season, week, team)) if team else None

    def has_games(self, season: int, week: int) -> bool:
        return any(game.season == season and game.week == week for game in self.games)

    def next_week(self, season: int, week: int, now: tuple[int, int] | None = None) -> int:
        """The first week of the season with a game still to be played, or `week` if there is
        none. `now` is the season and the week it is, where that is known: a week before it has
        no game to be played, whatever its games say."""
        return min(
            (
                game.week
                for game in self.games
                if game.season == season
                and not game.played
                and (now is None or (game.season, game.week) >= now)
            ),
            default=week,
        )


@dataclass(frozen=True)
class Placement:
    """The week a player went on the NFL's injured reserve, for his current stay on it."""

    season: int
    week: int


@dataclass(frozen=True)
class Dataset:
    """Past game logs by Sleeper player id, oldest first, and the schedule."""

    logs: Mapping[str, Sequence[GameLog]]
    positions: Mapping[str, str]
    schedule: Schedule
    # Players with statistics that could not be matched to a Sleeper id.
    unmatched: int = 0
    # When the dataset was built from nflverse's data. None when that is not known, as for
    # a dataset made in a test.
    fetched_at: datetime | None = None
    # The players not expected to play each week, by season and week: those the injury
    # report listed as out or doubtful before the game. Empty when not known.
    absences: Mapping[tuple[int, int], frozenset[str]] = field(default_factory=dict)
    # The players on injured reserve in the latest week of nflverse's weekly rosters, by
    # Sleeper id, with the week each went on it. Empty when not known.
    reserve: Mapping[str, Placement] = field(default_factory=dict)
    # The teams' games nflverse's player statistics have a row of, by season, week and team.
    # None when that is not known, as for a dataset made in a test: then no game is taken to
    # be without its statistics.
    published: frozenset[tuple[int, int, str]] | None = None

    def followed(self, season: int) -> frozenset[str]:
        """The positions whose statistics the dataset holds for a season: the players' on
        offence and the kickers' always, and team defences' and each defender's position once
        a game log of one is here for it. Team defences' need nflverse's team statistics."""
        found = set(PLAYER_POSITIONS)
        for player_id, position in self.positions.items():
            if position not in found and any(
                log.season == season for log in self.logs.get(player_id, ())
            ):
                found.add(position)
        return frozenset(found)

    def has_statistics(self, season: int) -> bool:
        """Whether there is a game log of the season. nflverse has none of a season before its
        first game, and for some hours after it."""
        return any(log.season == season for logs in self.logs.values() for log in logs)

    def unpublished(self, season: int) -> tuple[Game, ...]:
        """The season's games that have been played and whose statistics are not here, for one
        of the two teams or both, in the schedule's order."""
        published = self.published
        if published is None:
            return ()
        return tuple(
            game
            for game in self.schedule.games
            if game.season == season
            and game.played
            and not {(season, game.week, game.home), (season, game.week, game.away)} <= published
        )

    def awaits(self, game: Game) -> bool:
        """Whether the statistics of a game that has none here are still waited for: until
        `STATISTICS_WAIT` after its kickoff, counted to when the dataset was built. A game is
        not waited for when either time is not known."""
        if game.kickoff is None or self.fetched_at is None:
            return False
        return self.fetched_at < game.kickoff + STATISTICS_WAIT

    def statistics_due(self, season: int) -> bool:
        """Whether a game of the season has been played and its statistics are not here yet:
        the season has none at all, or a game's are still waited for (`awaits`)."""
        played = any(game.season == season and game.played for game in self.schedule.games)
        if played and not self.has_statistics(season):
            return True
        return any(self.awaits(game) for game in self.unpublished(season))
