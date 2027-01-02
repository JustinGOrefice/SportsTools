"""Each player's outlook for a week under one league's scoring rules."""

from collections.abc import Iterable, Mapping
from copy import copy
from dataclasses import dataclass, replace
from datetime import datetime
from typing import Self

from sportstools.projections.base import PointsProjection, ProjectionSource, StatProjection
from sportstools.projections.baseline import Baseline, BaselineConfig
from sportstools.projections.models import TEAM_DEFENCE, Dataset
from sportstools.projections.scoring import score
from sportstools.projections.spread import (
    SpreadModel,
    backtest,
    backtest_weeks,
    spread_settings,
)
from sportstools.sleeper.models import League, Player, ScoringSettings

# Sleeper's injury statuses for a player who will not play, compared without case.
# "Doubtful" is included because players listed as doubtful very rarely play.
RULED_OUT = frozenset({"out", "doubtful", "ir", "pup", "sus", "cov", "na", "dnr"})

# The statuses among them that cover only the next game, and say nothing about the weeks
# after it.
SHORT_TERM = frozenset({"out", "doubtful"})

# The fewest points from absent teammates' chances that a reason mentions.
COVERING_SHOWN = 1.0

# Sleeper's status for a player who may or may not play, compared without case.
QUESTIONABLE = "questionable"

# What share of his projection a player listed questionable scored when he played. In
# nflverse's injury reports for 2013 to 2026, players projected for 5 points or more who
# were listed questionable before kickoff scored 0.89 of their projection when they played,
# both in 2013-2019 and in 2020-2026, against 0.99 for players with no status. About one in
# three of them did not play at all.
QUESTIONABLE_SCORE = 0.89
_QUESTIONABLE_CUT = round((1 - QUESTIONABLE_SCORE) * 100)

# The smallest cut a reason mentions: anything less rounds to nothing.
QUESTIONABLE_SHOWN = 0.05

# The note beside projections that may include that cut.
QUESTIONABLE_NOTE = (
    "A player listed questionable for the next game has his projection cut by "
    f"{_QUESTIONABLE_CUT}%, which is how far below their projections "
    "such players have scored when they played."
)


def no_statistics_note(season: int) -> str:
    """What each report that rests on the projections says while nflverse has no statistics of
    its season: before the season's first game, and until they are out after it."""
    return (
        f"nflverse has no statistics of the {season} season yet, so the projections rest on "
        "last season's games, and a player without any, such as a rookie, has no projection."
    )


# The same in a few words, as the digest's notification has room for.
NO_STATISTICS_BRIEF = "Projections rest on last season's games."


@dataclass(frozen=True)
class PlayerOutlook:
    player_id: str
    name: str
    position: str | None = None
    team: str | None = None
    injury_status: str | None = None
    # The expected fantasy points if the player plays. None when there is no projection.
    points: float | None = None
    # One standard deviation around `points`: the typical miss for projections like it.
    spread: float | None = None
    opponent: str | None = None
    home: bool | None = None
    kickoff: datetime | None = None
    # How many past games the projection rests on.
    games: int = 0
    bye: bool = False
    # Teammates not expected to play whose chances his projection counts, by name, and the
    # points those chances add to it.
    covering: tuple[str, ...] = ()
    covering_points: float = 0.0
    # The points taken off his projection because he is listed questionable.
    questionable_cut: float = 0.0
    # Whether he has no NFL team and counts at his rate all the same: see `averages`.
    unsigned: bool = False
    # The season he played no game in, when he has no NFL team and so gets no rate either.
    missed: int | None = None
    # Whether his injury status covers only a week before this one, so that it does not rule him
    # out of this one: see `Projector.for_lineups`.
    status_over: bool = False
    # Whether it is not known which team he had that week, as in the review of a past one, so
    # that giving none does not say he had none.
    team_unknown: bool = False
    # Whether he has played this week though no game of his has kicked off, as Sleeper's points
    # say of a player his NFL team let go after its game: see `with_played`.
    played: bool = False

    @property
    def ruled_out(self) -> bool:
        """Whether his injury status says that he will not play this week."""
        return not self.status_over and (self.injury_status or "").casefold() in RULED_OUT

    @property
    def projection(self) -> PointsProjection | None:
        """The expected points and spread together. None when there is no projection."""
        if self.points is None or self.spread is None:
            return None
        return PointsProjection(self.player_id, self.points, self.spread)

    @property
    def teamless(self) -> bool:
        """Whether he has no NFL team. A player Sleeper's list does not have is not said to
        have none: he has no position either, and nothing is known of him."""
        return self.team is None and self.position is not None and not self.team_unknown

    def moved_if_played(self, now: datetime) -> bool:
        """Whether, if he has played this week, it was for a team that has let him go since: he
        has no NFL team, his is on a bye, or its game is still to come. A team defence never
        changes teams, and may have points before its game, for having allowed nothing so far."""
        if self.position == TEAM_DEFENCE:
            return False
        if self.kickoff is None:
            return self.team is None or self.bye
        return self.kickoff > now

    def covering_reason(self) -> str | None:
        """What absent teammates' chances add to his projection, when it is enough to say."""
        if not self.covering or self.covering_points < COVERING_SHOWN:
            return None
        names = self.covering
        listed = names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"
        return (
            f"{self.covering_points:.1f} of {self.name}'s projected points come from chances "
            f"left by {listed}, not expected to play."
        )

    def questionable_reason(self) -> str | None:
        """What being listed questionable does to his projection, when it does anything."""
        if self.questionable_cut < QUESTIONABLE_SHOWN:
            return None
        return (
            f"About 1 in 3 players listed questionable sit, and those who play score about "
            f"{_QUESTIONABLE_CUT}% below their projection, so {self.name}'s is cut by "
            f"{self.questionable_cut:.1f} points."
        )

    def same_game(self, other: PlayerOutlook) -> bool:
        """Whether the two play in the same game this week, as teammates or as opponents."""
        if self.team is None or self.opponent is None:
            return False
        return self.team in (other.team, other.opponent)


def with_played(
    outlooks: Mapping[str, PlayerOutlook], scored: Mapping[str, float], now: datetime
) -> dict[str, PlayerOutlook]:
    """A week's outlooks by player id, with `played` set for each player no game of whose has
    kicked off whom `scored`, Sleeper's points so far in the week, gives any: his NFL team let
    him go after he played, so he is locked in his slot. Another team's game still to come adds
    nothing, so it and his projection for it are left out. Points of 0 do not say that he has
    played: a player let go before the week has them too."""
    return {
        player_id: replace(outlook, played=True, points=None, spread=None, opponent=None, home=None)
        if scored.get(player_id) and outlook.moved_if_played(now)
        else outlook
        for player_id, outlook in outlooks.items()
    }


class Projector:
    """Projects players and scores the projections under a league's rules.

    `dataset` supplies the schedule and the past results the spread is measured against.
    The projections come from `source`, which is the nflverse baseline unless another
    source is given; `config` only applies to the baseline. Each spread is widened by the
    source's own spread setting, for what a catch scores the player in the league.
    """

    def __init__(
        self,
        dataset: Dataset,
        config: BaselineConfig | None = None,
        source: ProjectionSource | None = None,
    ) -> None:
        self.dataset = dataset
        self.source: ProjectionSource = source or Baseline(dataset, config)
        self._spreads: dict[tuple[object, ...], SpreadModel] = {}
        self._averages: dict[tuple[int, int], Mapping[str, StatProjection]] = {}
        # The season and the week it is, as `in_week` gives them. None when not known.
        self._now: tuple[int, int] | None = None

    def in_week(self, season: int, week: int) -> Self:
        """This projector while it is `week`, as Sleeper says, whichever week is asked about.
        It shares what this one has worked out.

        A game of an earlier week with no score, because the schedule's copy is from before it
        ended or because it was never played, is then not taken for the next one.
        """
        found = copy(self)
        found._now = (season, week)
        return found

    def season_notes(self, season: int) -> tuple[str, ...]:
        """What to say of every projection for a season: that nflverse has no statistics of it
        yet, until it has. None after that."""
        return () if self.dataset.has_statistics(season) else (no_statistics_note(season),)

    def spread_model(self, scoring: ScoringSettings, season: int, week: int) -> SpreadModel:
        """How far past projections missed under this scoring, measured before this week."""
        key = (season, week, *sorted(scoring.weights.items()))
        if key not in self._spreads:
            weeks = backtest_weeks(self.dataset.schedule, season, week)
            samples = backtest(self.source, self.dataset, scoring, weeks)
            self._spreads[key] = SpreadModel(
                samples,
                self.source.spread_scale,
                spread_settings(self.source, scoring),
                self.source.spread_shape,
            )
        return self._spreads[key]

    def outlooks(
        self,
        league: League,
        player_ids: Iterable[str],
        players: Mapping[str, Player],
        season: int,
        week: int,
    ) -> list[PlayerOutlook]:
        """The outlook for each of the given players, in the order given.

        A player whose injury status rules him out is not expected to play, and the source
        may hand his chances to his teammates. Out and doubtful only cover the next week to
        be played, so a later week counts only the longer absences, such as injured reserve.
        Today's statuses say nothing about a week already played, so the source goes by its
        own data there.

        A player listed questionable for the next week to be played has his projection cut
        to `QUESTIONABLE_SCORE` of it, which is what such players scored when they played.
        The chance that he sits is left to the reasons, because a manager who checks before
        kickoff can still start someone else.

        A player who has statistics for the week with another NFL team than he has now played
        before that team let him go, so he keeps its game: he is locked in his slot, his points
        count, and a game his new team has still to play adds nothing.
        """
        teams = {player_id: player.team for player_id, player in players.items()}
        next_week = self._next_week(season, week)
        absent = self.absent(players, season, week) if week >= next_week else None
        projections = self.source.project_week(season, week, teams, absent=absent)
        spreads = self.spread_model(league.scoring, season, week)
        outlooks = []
        for player_id in player_ids:
            player = players.get(player_id)
            if player is None:
                outlooks.append(PlayerOutlook(player_id, f"Unknown player {player_id}"))
                continue
            # The game he has statistics for, or else his present team's.
            team = self._team_played_for(player_id, season, week) or player.team
            game = self.dataset.schedule.game_for(season, week, team)
            stat_projection = projections.get(player_id)
            scored = score(stat_projection, league.scoring, spreads) if stat_projection else None
            covering_points = (
                league.scoring.points(stat_projection.covering_stats) if stat_projection else 0.0
            )
            share = (
                QUESTIONABLE_SCORE
                if week == next_week
                and (player.injury_status or "").casefold() == QUESTIONABLE
                and scored is not None
                and scored.mean > 0
                else 1.0
            )
            outlooks.append(
                PlayerOutlook(
                    player_id=player_id,
                    name=player.name,
                    position=player.position,
                    team=player.team,
                    injury_status=player.injury_status,
                    points=scored.mean * share if scored else None,
                    spread=scored.sd if scored else None,
                    opponent=game.opponent_of(team) if game and team else None,
                    home=game.home == team if game else None,
                    kickoff=game.kickoff if game else None,
                    games=stat_projection.games if stat_projection else 0,
                    bye=player.team is not None and game is None,
                    covering=tuple(
                        players[teammate].name if teammate in players else teammate
                        for teammate in stat_projection.covering
                    )
                    if stat_projection
                    else (),
                    covering_points=covering_points * share,
                    questionable_cut=scored.mean * (1 - share) if scored else 0.0,
                )
            )
        return outlooks

    def for_lineups(
        self,
        outlooks: Iterable[PlayerOutlook],
        season: int,
        week: int,
    ) -> dict[str, PlayerOutlook]:
        """The outlooks for `week`, by player id, as a lineup set for it reads them: after the
        next week to be played, out and doubtful no longer rule a player out (`status_over`).

        The values, the waiver targets and the trades leave those statuses out of their later
        weeks themselves."""
        over = week > self._next_week(season, week)
        return {
            outlook.player_id: replace(outlook, status_over=True)
            if over and (outlook.injury_status or "").casefold() in SHORT_TERM
            else outlook
            for outlook in outlooks
        }

    def at_rates(
        self,
        outlooks: Mapping[str, PlayerOutlook],
        rates: Mapping[str, float],
        season: int,
        week: int,
    ) -> dict[str, PlayerOutlook]:
        """The outlooks for `week`, by player id, with each player in `rates`, who has no
        projection, at his points a game there if his NFL team plays, cut as a projection is
        while he is listed questionable."""
        next_week = self._next_week(season, week)
        found = dict(outlooks)
        for player_id, rate in rates.items():
            outlook = outlooks[player_id]
            if outlook.opponent is None:
                continue
            listed = (outlook.injury_status or "").casefold() == QUESTIONABLE
            share = QUESTIONABLE_SCORE if listed and week == next_week else 1.0
            found[player_id] = replace(
                outlook, points=rate * share, questionable_cut=rate * (1 - share)
            )
        return found

    def averages(
        self,
        league: League,
        player_ids: Iterable[str],
        players: Mapping[str, Player],
        season: int,
        week: int,
    ) -> dict[str, PlayerOutlook]:
        """Each of the given players at the points he scores in an average game, from his games
        before `week`: his rate between seasons, when no week of one is left to count.

        Nothing of one week is in it: no opponent, no betting line, no bye and no injury, his
        own or a teammate's.

        A player with no NFL team keeps his rate too, and is marked as unsigned, if he played
        in the season last played, because he may be signed again. One who played no game in
        it either has most likely stopped playing, which Sleeper's list does not say, so he
        gets no points. The season last played is the latest with statistics from before
        `week`: in the hours after a season's first game there are none of it yet.
        """
        if (season, week) not in self._averages:
            self._averages[(season, week)] = self.source.project_average(season, week)
        projections = self._averages[(season, week)]
        spreads = self.spread_model(league.scoring, season, week)
        latest = max(
            (
                log.season
                for logs in self.dataset.logs.values()
                for log in logs
                if (log.season, log.week) < (season, week)
            ),
            default=season,
        )
        found = {}
        for player_id in player_ids:
            player = players.get(player_id)
            if player is None:
                found[player_id] = PlayerOutlook(player_id, f"Unknown player {player_id}")
                continue
            missed = player.team is None and not self._played_in(player_id, latest)
            projection = None if missed else projections.get(player_id)
            scored = score(projection, league.scoring, spreads) if projection else None
            found[player_id] = PlayerOutlook(
                player_id=player_id,
                name=player.name,
                position=player.position,
                team=player.team,
                injury_status=player.injury_status,
                points=scored.mean if scored else None,
                spread=scored.sd if scored else None,
                games=projection.games if projection else 0,
                unsigned=player.team is None and projection is not None,
                missed=latest if missed else None,
            )
        return found

    def _team_played_for(self, player_id: str, season: int, week: int) -> str | None:
        """The team a player has statistics with in the week. None without any."""
        logs = self.dataset.logs.get(player_id, ())
        return next((log.team for log in logs if log.when == (season, week)), None)

    def _played_in(self, player_id: str, season: int) -> bool:
        return any(log.season == season for log in self.dataset.logs.get(player_id, ()))

    def absent(self, players: Mapping[str, Player], season: int, week: int) -> frozenset[str]:
        """The players not expected to play in `week`, from their injury statuses."""
        statuses = RULED_OUT if week <= self._next_week(season, week) else RULED_OUT - SHORT_TERM
        return frozenset(
            player_id
            for player_id, player in players.items()
            if (player.injury_status or "").casefold() in statuses
        )

    def _next_week(self, season: int, week: int) -> int:
        """The first week of the season with a game still to be played, or `week` if the
        schedule has none. A week before the one it is has none, whatever the schedule says."""
        return self.dataset.schedule.next_week(season, week, self._now)
