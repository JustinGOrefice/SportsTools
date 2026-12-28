"""A baseline projection built from past results.

Each player's expected stat line is the average of his recent games, weighted towards the
latest, pulled a little towards the average for his position, and scaled by how many points
the betting lines expect from his team this week compared with those recent games. It
assumes the player plays: injuries are handled where lineups are chosen.

It does not yet use snap counts or the opposing defence, so it is slow to notice a change
in a player's role. Team defences are projected by their own model, `defence.py`, and
individual defenders by theirs, `defenders.py`.

The settings were compared on the 2025 and 2026 seasons to date. They matter little: every
choice tried landed within 2% of the others, and the adjustment for expected team points
only helped when it was kept small. Kickers have a pull of their own, a heavy one, since they
differ from each other less than their recent games do: see `BaselineConfig`.
"""

from collections import defaultdict
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass

from sportstools.projections.base import SpreadShape, StatProjection
from sportstools.projections.defence import DefenceModel
from sportstools.projections.defenders import DefenderModel
from sportstools.projections.models import (
    KICKER,
    PLAYER_POSITIONS,
    Dataset,
    Game,
    GameLog,
    average_game,
)
from sportstools.projections.spread import BASELINE_SPREAD_SCALE

# Statistics that do not grow with the points a team is expected to score.
UNSCALED_STATS = frozenset(
    {"pass_int", "pass_inc", "pass_sack", "fum", "fum_lost", "fgmiss", "xpmiss"}
)


@dataclass(frozen=True)
class BaselineConfig:
    # How much less each game counts than the one after it.
    decay: float = 0.9
    # A further discount on games from the season before.
    last_season: float = 0.5
    # The weight of the position's average, in games, for every position but the kickers'.
    prior_games: float = 1.0
    # The weight of the average kicker for a kicker, in games. At 1, as for the others, a
    # projected gap of 1 point between two kickers was worth 0.43 on the 2013 to 2019 seasons.
    # Fitted on those by the typical miss, over the kickers who had tried a kick in the games
    # the projection rests on, it came out at 12, with 8 to 20 missing by about as little. On
    # 2020 to 2026, which it was not fitted on, the average squared miss was 1.11 ± 0.34 lower
    # than at 1, and the gap was worth 0.79: `scripts/kicker_pull.py`, run on 2026-12-27. The
    # owner chose it that day (#349).
    kicker_prior_games: float = 12.0
    # The most recent games to use.
    max_games: int = 16
    # The limits on the adjustment for the team's expected points.
    matchup_low: float = 0.9
    matchup_high: float = 1.1

    def prior_weight(self, position: str) -> float:
        """The weight of a position's average, in games."""
        return self.kicker_prior_games if position == KICKER else self.prior_games


# Finds the game a team plays, or None when it has none.
FindGame = Callable[[str], Game | None]


class Baseline:
    """Projects every player with past games, for any week the schedule covers.

    It is a `ProjectionSource`.
    """

    # How much wider its spreads are than its typical past miss, whatever a catch scores.
    spread_scale = BASELINE_SPREAD_SCALE
    full_point_spread_scale = BASELINE_SPREAD_SCALE
    spread_shape = SpreadShape.STEPS

    def __init__(self, dataset: Dataset, config: BaselineConfig | None = None) -> None:
        self.dataset = dataset
        self.config = config or BaselineConfig()
        self._cache: dict[tuple[int, int], dict[str, StatProjection]] = {}
        self._players = [
            player_id
            for player_id in dataset.logs
            if dataset.positions[player_id] in PLAYER_POSITIONS
        ]
        self._defences = DefenceModel(dataset)
        self._defenders = DefenderModel(dataset)

    def project_week(
        self,
        season: int,
        week: int,
        teams: Mapping[str, str | None] | None = None,
        absent: Collection[str] | None = None,
    ) -> dict[str, StatProjection]:
        """Projections by player id for the players with a game that week.

        `teams` gives each player's current team, which decides his next game. Without
        it a player is taken to be on the team he last played for. The baseline averages
        each player's own games, so `absent` changes nothing.
        """
        del absent
        return {
            **self.project_players(season, week, teams),
            **self.project_defenders(season, week, teams),
        }

    def project_players(
        self, season: int, week: int, teams: Mapping[str, str | None] | None = None
    ) -> dict[str, StatProjection]:
        """`project_week`'s projections for everyone but the individual defenders: the
        players and the team defences.

        Without `teams` they are kept for the week. The individual defenders are not, since
        a thousand of them a week, for every past week a spread looks back on, would hold
        tens of megabytes, and they take a few hundredths of a second to project again.
        """
        if teams is None and (season, week) in self._cache:
            return self._cache[(season, week)]
        priors = self._position_averages(season, week)

        def find_game(team: str) -> Game | None:
            return self.dataset.schedule.game_for(season, week, team)

        projections = {}
        for player_id in self._players:
            team = teams.get(player_id) if teams is not None else None
            if teams is not None and player_id in teams and team is None:
                continue  # a free agent has no game
            projection = self._project_player(player_id, (season, week), team, find_game, priors)
            if projection is not None:
                projections[player_id] = projection
        projections.update(self._defences.project_week(season, week, teams))
        if teams is None:
            self._cache[(season, week)] = projections
        return projections

    def project_defenders(
        self, season: int, week: int, teams: Mapping[str, str | None] | None = None
    ) -> dict[str, StatProjection]:
        """`project_week`'s projections for the individual defenders, made afresh each time."""
        return self._defenders.project_week(season, week, teams)

    def project_average(self, season: int, week: int) -> dict[str, StatProjection]:
        """What each player with past games would do in an average game, on the team he last
        played for: see `ProjectionSource`."""
        priors = self._position_averages(season, week)

        def find_game(team: str) -> Game:
            return average_game(season, week, team)

        found = {
            player_id: self._project_player(player_id, (season, week), None, find_game, priors)
            for player_id in self._players
        }
        averages = {
            player_id: average for player_id, average in found.items() if average is not None
        }
        averages.update(self._defences.project_average(season, week))
        averages.update(self._defenders.project_average(season, week))
        return averages

    def _history(self, player_id: str, season: int, week: int) -> list[GameLog]:
        """A player's games before the week, latest first, back to the season before."""
        logs = self.dataset.logs.get(player_id, ())
        earlier = [log for log in logs if log.when < (season, week) and log.season >= season - 1]
        return earlier[::-1][: self.config.max_games]

    def _position_averages(self, season: int, week: int) -> dict[str, dict[str, float]]:
        totals: dict[str, dict[str, float]] = defaultdict(lambda: defaultdict(float))
        games: dict[str, int] = defaultdict(int)
        for player_id in self._players:
            position = self.dataset.positions[player_id]
            for log in self.dataset.logs[player_id]:
                if log.when < (season, week) and log.season >= season - 1:
                    games[position] += 1
                    for name, amount in log.stats.items():
                        totals[position][name] += amount
        return {
            position: {name: total / games[position] for name, total in stats.items()}
            for position, stats in totals.items()
        }

    def _project_player(
        self,
        player_id: str,
        when: tuple[int, int],
        team: str | None,
        find_game: FindGame,
        priors: Mapping[str, Mapping[str, float]],
    ) -> StatProjection | None:
        season, week = when
        history = self._history(player_id, season, week)
        if not history:
            return None
        team = team or history[0].team
        game = find_game(team)
        if game is None:
            return None  # a bye week
        config = self.config
        weights = [
            config.decay**age * (config.last_season if log.season < season else 1.0)
            for age, log in enumerate(history)
        ]
        position = self.dataset.positions[player_id]
        prior = priors.get(position, {})
        prior_games = config.prior_weight(position)
        matchup = self._matchup(game, team, history, weights)
        total_weight = sum(weights) + prior_games
        stats = {}
        for name in {*prior, *(name for log in history for name in log.stats)}:
            recent = sum(
                weight * log.stats.get(name, 0.0)
                for weight, log in zip(weights, history, strict=True)
            )
            expected = (recent + prior_games * prior.get(name, 0.0)) / total_weight
            stats[name] = expected if name in UNSCALED_STATS else expected * matchup
        return StatProjection(
            player_id=player_id,
            position=position,
            stats=stats,
            games=len(history),
            opponent=game.opponent_of(team) or None,
            matchup=matchup,
        )

    def _matchup(
        self, game: Game, team: str, history: Sequence[GameLog], weights: Sequence[float]
    ) -> float:
        """This week's expected team points over the same figure for the recent games."""
        expected = game.implied_for(team)
        if not expected:
            return 1.0
        total = weight_sum = 0.0
        for weight, log in zip(weights, history, strict=True):
            past = self.dataset.schedule.game_for(log.season, log.week, log.team)
            implied = past.implied_for(log.team) if past else None
            if implied:
                total += weight * implied
                weight_sum += weight
        if not weight_sum:
            return 1.0
        ratio = expected / (total / weight_sum)
        return min(max(ratio, self.config.matchup_low), self.config.matchup_high)
