"""Projections for individual defenders: linemen (DL), linebackers (LB) and defensive backs (DB).

Sleeper scores a defender on what he did himself: his tackles, sacks, passes broken up,
takeaways and the like, under stat names that start `idp_`. His past games come from
nflverse's player statistics, and a game he was on the field for on defence without doing
any of those, from its snap counts, is a game of none (`nflverse.build_dataset`). A week whose snap
counts are not out yet counts only the defenders with statistics.

A defender's expected stat line is the average of his games this season and last, the
latest counting most and last season's half as much, pulled towards his position's average
by a game or two of it. It assumes he plays: injuries are handled where lineups are chosen.

Nothing else tried on the 2013 to 2019 seasons did better than that average, by more than a
hundredth of a point of the typical miss: a rate for each snap he played times his latest
share of the snaps, or a lean towards an opponent whose defenders at the position have done
more or less. The settings were fitted on those seasons and on no later one, with a common
scoring for defenders. ROADMAP.md says how they did on 2020 to 2026.
"""

from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from sportstools.projections.base import StatProjection
from sportstools.projections.models import (
    DEFENDER_POSITIONS,
    NO_OPPONENT,
    Dataset,
    GameLog,
)

# A common scoring for defenders, the one the settings were fitted with. Sleeper's
# documentation gives no default for them. The backtest and the age curves score defenders
# with it.
DEFENDER_WEIGHTS: Mapping[str, float] = {
    "idp_tkl_solo": 1.0,
    "idp_tkl_ast": 0.5,
    "idp_tkl_loss": 1.0,
    "idp_sack": 3.0,
    "idp_qb_hit": 1.0,
    "idp_int": 3.0,
    "idp_pass_def": 1.0,
    "idp_ff": 3.0,
    "idp_fum_rec": 2.0,
    "idp_def_td": 6.0,
}


@dataclass(frozen=True)
class DefenderConfig:
    """The settings for the defenders at one position."""

    # How much less each game counts than the one after it, and a further discount on the
    # games of the season before.
    decay: float
    last_season: float
    # The weight of the position's average, in games.
    prior_games: float


# Each position's settings, as fitted on the 2013 to 2019 seasons. Every setting near these
# did about as well: the best and the next ten were within 0.01 of a point of the typical
# miss of each other.
DEFENDER_CONFIGS: Mapping[str, DefenderConfig] = {
    "DL": DefenderConfig(decay=0.95, last_season=0.5, prior_games=2.0),
    "LB": DefenderConfig(decay=0.9, last_season=0.5, prior_games=1.0),
    "DB": DefenderConfig(decay=0.9, last_season=0.5, prior_games=2.0),
}


def _in_window(log: GameLog, season: int, week: int) -> bool:
    """Whether a game was before the week, in that season or the one before."""
    return log.when < (season, week) and log.season >= season - 1


class DefenderModel:
    """Projects every individual defender with past games.

    `UsageModel` and `Baseline` both hand defenders to it, so the two sources project them
    alike.
    """

    def __init__(
        self, dataset: Dataset, configs: Mapping[str, DefenderConfig] | None = None
    ) -> None:
        self.dataset = dataset
        self.configs = configs or DEFENDER_CONFIGS
        self._logs = {
            player_id: logs
            for player_id, logs in dataset.logs.items()
            if dataset.positions.get(player_id) in DEFENDER_POSITIONS
        }
        self._averages: dict[tuple[int, int], dict[str, dict[str, float]]] = {}

    def project_week(
        self, season: int, week: int, teams: Mapping[str, str | None] | None = None
    ) -> dict[str, StatProjection]:
        """Projections for the defenders with past games and a game that week.

        `teams` gives a defender's current team, which decides his game. One mapped to None
        is a free agent and gets no projection, and one left out is taken to be on the team
        he last played for.
        """
        averages = self._position_averages(season, week)
        projections = {}
        for player_id, logs in self._logs.items():
            history = [log for log in logs if _in_window(log, season, week)][::-1]
            if not history:
                continue
            if teams is not None and player_id in teams and teams[player_id] is None:
                continue  # a free agent has no game
            team = (teams or {}).get(player_id) or history[0].team
            game = self.dataset.schedule.game_for(season, week, team)
            if game is None:
                continue  # a bye week
            projections[player_id] = self._project(
                player_id, history, game.opponent_of(team), season, averages
            )
        return projections

    def project_average(self, season: int, week: int) -> dict[str, StatProjection]:
        """What each defender with past games would do in an average game: see
        `ProjectionSource`. His projection does not look at the opponent or the line, so it
        is his projection for any game."""
        averages = self._position_averages(season, week)
        found = {}
        for player_id, logs in self._logs.items():
            history = [log for log in logs if _in_window(log, season, week)][::-1]
            if history:
                found[player_id] = self._project(player_id, history, NO_OPPONENT, season, averages)
        return found

    def _position_averages(self, season: int, week: int) -> dict[str, dict[str, float]]:
        """Each position's average of each statistic in a game, over the games before the
        week, this season and last."""
        if (season, week) not in self._averages:
            totals: dict[str, dict[str, float]] = defaultdict(lambda: defaultdict(float))
            games: dict[str, int] = defaultdict(int)
            for player_id, logs in self._logs.items():
                position = self.dataset.positions[player_id]
                for log in logs:
                    if _in_window(log, season, week):
                        games[position] += 1
                        for name, amount in log.stats.items():
                            totals[position][name] += amount
            self._averages[(season, week)] = {
                position: {name: total / games[position] for name, total in stats.items()}
                for position, stats in totals.items()
            }
        return self._averages[(season, week)]

    def _project(
        self,
        player_id: str,
        history: Sequence[GameLog],
        opponent: str,
        season: int,
        averages: Mapping[str, Mapping[str, float]],
    ) -> StatProjection:
        """The weighted average of his games, latest first, pulled towards his position's."""
        position = self.dataset.positions[player_id]
        config = self.configs[position]
        prior = averages.get(position, {})
        weights = [
            config.decay**age * (config.last_season if log.season < season else 1.0)
            for age, log in enumerate(history)
        ]
        total_weight = sum(weights) + config.prior_games
        sums: dict[str, float] = defaultdict(float)
        for weight, log in zip(weights, history, strict=True):
            for name, amount in log.stats.items():
                sums[name] += weight * amount
        stats = {
            name: (sums.get(name, 0.0) + config.prior_games * prior.get(name, 0.0)) / total_weight
            for name in {*prior, *sums}
        }
        return StatProjection(
            player_id=player_id,
            position=position,
            stats={name: amount for name, amount in stats.items() if amount},
            games=len(history),
            opponent=opponent or None,
        )
