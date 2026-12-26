"""Projections for team defences.

Sleeper lists a team defence as a player whose id and team are both its team's code, and
scores it on what the whole defence and its special teams do: sacks, takeaways, return
touchdowns and the like, and the points and yards it allows. Its past games come from
nflverse's team statistics (`nflverse.defence_logs`).

Points and yards allowed score by range: a league pays for the one range the defence lands
in, and may pay for each point or yard as well. A projection holds the chance of each range
as that range's amount, so a league's scoring, which multiplies each amount by its points,
gives what the ranges are expected to score. Its `pts_allow` and `yds_allow` are the expected
points and yards.

- **Points allowed** follow the betting line. The chance of each range is the share of past
  games in which an offence the line expected to score about as many points left the
  defence in that range, the games nearest in expected points counting most. On the seasons
  fitted, the defence's own record added nothing to the line.
- **Yards allowed** follow the line the same way, moved by how many yards more than the
  league's average the defence has allowed and the opponent has gained, both pulled hard
  towards the average.
- **Without a line**, the points the opponent is expected to score are the league's average,
  moved by what the defence has allowed and what the opponent has scored against it.
- **Everything else** is the league's average for a game, times the defence's own rate and
  the opponent's rate of giving it up, each against the league's and pulled towards it. The
  rarer statistics lean towards the defence that faces an offence expected to score little.

The settings were fitted on the 2013 to 2019 seasons and on no later season, with the
scoring Sleeper's leagues start with. ROADMAP.md says how they did on 2020 to 2026.
"""

import bisect
import math
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

from sportstools.projections.base import StatProjection
from sportstools.projections.models import NO_OPPONENT, TEAM_DEFENCE, Dataset, GameLog

# Sleeper's ranges of points allowed, each with the fewest points in it. A defence is paid
# for the one it lands in.
POINTS_ALLOWED_RANGES = (
    ("pts_allow_0", 0.0),
    ("pts_allow_1_6", 1.0),
    ("pts_allow_7_13", 7.0),
    ("pts_allow_14_20", 14.0),
    ("pts_allow_21_27", 21.0),
    ("pts_allow_28_34", 28.0),
    ("pts_allow_35p", 35.0),
)
# The same for yards allowed. The first takes anything under 100, a loss of yards included.
YARDS_ALLOWED_RANGES = (
    ("yds_allow_0_100", 0.0),
    ("yds_allow_100_199", 100.0),
    ("yds_allow_200_299", 200.0),
    ("yds_allow_300_349", 300.0),
    ("yds_allow_350_399", 350.0),
    ("yds_allow_400_449", 400.0),
    ("yds_allow_450_499", 450.0),
    ("yds_allow_500_549", 500.0),
    ("yds_allow_550p", 550.0),
)
# The points and yards allowed themselves, which a league may pay for each one of.
POINTS_ALLOWED = "pts_allow"
YARDS_ALLOWED = "yds_allow"

# Tackles, which Sleeper counts as the solo and the assisted ones together.
TACKLES = "tkl"
SOLO_TACKLES = "tkl_solo"
ASSISTED_TACKLES = "tkl_ast"

Ranges = tuple[tuple[str, float], ...]


def range_of(ranges: Ranges, amount: float) -> int:
    """Which of `ranges` an amount falls in, by its place among them."""
    starts = [start for _, start in ranges[1:]]
    return bisect.bisect_right(starts, amount)


def allowed(points: float, yards: float) -> dict[str, float]:
    """The part of a defence's stat line for the points and yards it allowed in a game."""
    return {
        POINTS_ALLOWED: points,
        POINTS_ALLOWED_RANGES[range_of(POINTS_ALLOWED_RANGES, points)][0]: 1.0,
        YARDS_ALLOWED: yards,
        YARDS_ALLOWED_RANGES[range_of(YARDS_ALLOWED_RANGES, yards)][0]: 1.0,
    }


@dataclass(frozen=True)
class StatGroup:
    """Statistics that share their settings, because they behave alike."""

    stats: tuple[str, ...]
    # The weight of the league's average in the defence's own rate, and in the opponent's
    # rate of giving the statistics up, in games.
    own_prior: float
    opponent_prior: float
    # How the statistics follow the points the line expects from the opponent, against the
    # league's average: the change in each for a 1% change in those points.
    line: float


# Statistics a defence makes several of in most games.
FREQUENT = StatGroup(
    ("tkl_solo", "tkl_ast", "tkl_loss", "qb_hit", "def_pass_def", "def_kr_yd"), 8.0, 4.0, 0.0
)
PASS_RUSH = StatGroup(("sack", "sack_yd", "def_forced_punts"), 64.0, 16.0, -0.5)
TAKEAWAYS = StatGroup(
    ("int", "int_ret_yd", "fum_rec", "fum_ret_yd", "ff", "def_td", "safe", "def_2pt"),
    128.0,
    64.0,
    -0.5,
)
SPECIAL_TEAMS = StatGroup(
    ("def_st_td", "def_st_ff", "def_st_fum_rec", "blk_kick", "def_pr_yd"), 64.0, 64.0, -0.5
)


@dataclass(frozen=True)
class DefenceConfig:
    """The model's settings, as fitted on the 2013 to 2019 seasons."""

    # How much less each game counts than the one after it, and a further discount on the
    # games of the season before.
    decay: float = 0.95
    last_season: float = 0.5
    groups: tuple[StatGroup, ...] = (FREQUENT, PASS_RUSH, TAKEAWAYS, SPECIAL_TEAMS)
    # How far apart in expected points two games can be and still be alike, for the points
    # allowed and for the yards allowed: one standard deviation of the weight, in points.
    points_width: float = 2.0
    yards_width: float = 3.0
    # The weight of the league's average, in games, in how many more yards than it the
    # defence has allowed and the opponent has gained.
    yards_prior: float = 32.0
    # Without a line, the same in how many more points than it the defence has allowed and
    # the opponent has scored.
    allowed_prior: float = 8.0
    scored_prior: float = 4.0


def _in_window(log: GameLog, season: int, week: int) -> bool:
    """Whether a game was before the week, in that season or the one before."""
    return log.when < (season, week) and log.season >= season - 1


@dataclass
class _Alike:
    """The past games in which the line expected the same points of the offence."""

    # How many ended in each range of points allowed.
    ranges: list[int]
    points: float = 0.0
    games: int = 0
    # The yards allowed in each, smallest first.
    yards: list[float] = field(default_factory=list)


@dataclass(frozen=True)
class _League:
    """What every defence did in the games before a week, this season and last."""

    # A game's average of each statistic.
    averages: Mapping[str, float]
    # The average points the line expected of an offence.
    implied: float
    # The games by the points the line expected of the offence. None for games without a line.
    alike: Mapping[float | None, _Alike]


class DefenceModel:
    """Projects every team defence with past games.

    `UsageModel` and `Baseline` both hand team defences to it, so the two sources project
    them alike.
    """

    def __init__(self, dataset: Dataset, config: DefenceConfig | None = None) -> None:
        self.dataset = dataset
        self.config = config or DefenceConfig()
        self._logs = {
            player_id: logs
            for player_id, logs in dataset.logs.items()
            if dataset.positions.get(player_id) == TEAM_DEFENCE
        }
        # The defences' games against each offence, oldest first.
        faced: dict[str, list[GameLog]] = defaultdict(list)
        for logs in self._logs.values():
            for log in logs:
                faced[log.opponent].append(log)
        self._faced = {team: sorted(logs, key=lambda log: log.when) for team, logs in faced.items()}
        self._leagues: dict[tuple[int, int], _League | None] = {}

    def project_week(
        self, season: int, week: int, teams: Mapping[str, str | None] | None = None
    ) -> dict[str, StatProjection]:
        """Projections for the defences with past games and a game that week.

        `teams` gives a defence's team, which is its own code. One mapped to None gets no
        projection.
        """
        league = self._league(season, week)
        if league is None:
            return {}
        projections = {}
        for player_id in self._logs:
            team = teams.get(player_id, player_id) if teams is not None else player_id
            game = self.dataset.schedule.game_for(season, week, team)
            if team is None or game is None:
                continue  # a bye week, or no team
            opponent = game.opponent_of(team)
            projection = self._project(
                player_id, opponent, game.implied_for(opponent), league, (season, week)
            )
            if projection is not None:
                projections[player_id] = projection
        return projections

    def project_average(self, season: int, week: int) -> dict[str, StatProjection]:
        """What each defence with past games would do in an average game: against an
        average opponent, with no betting line."""
        league = self._league(season, week)
        if league is None:
            return {}
        found = {
            player_id: self._project(player_id, NO_OPPONENT, None, league, (season, week))
            for player_id in self._logs
        }
        return {player_id: average for player_id, average in found.items() if average is not None}

    def _league(self, season: int, week: int) -> _League | None:
        """What the league's defences did before the week. None without a game to go on."""
        if (season, week) not in self._leagues:
            self._leagues[(season, week)] = self._measure(season, week)
        return self._leagues[(season, week)]

    def _measure(self, season: int, week: int) -> _League | None:
        sums: dict[str, float] = defaultdict(float)
        alike: dict[float | None, _Alike] = {}
        implied_sum = lined = games = 0.0
        for logs in self._logs.values():
            for log in logs:
                if not _in_window(log, season, week):
                    continue
                games += 1
                for name, amount in log.stats.items():
                    sums[name] += amount
                implied = self._implied(log)
                if implied is not None:
                    implied_sum += implied
                    lined += 1
                group = alike.setdefault(implied, _Alike([0] * len(POINTS_ALLOWED_RANGES)))
                points = log.stats.get(POINTS_ALLOWED, 0.0)
                group.ranges[range_of(POINTS_ALLOWED_RANGES, points)] += 1
                group.points += points
                group.games += 1
                group.yards.append(log.stats.get(YARDS_ALLOWED, 0.0))
        if not games:
            return None
        for group in alike.values():
            group.yards.sort()
        averages = {name: total / games for name, total in sums.items()}
        return _League(
            averages,
            implied_sum / lined if lined else averages.get(POINTS_ALLOWED, 0.0),
            alike,
        )

    def _implied(self, log: GameLog) -> float | None:
        """The points the line expected of the offence the defence faced in a past game."""
        game = self.dataset.schedule.game_for(log.season, log.week, log.team)
        return game.implied_for(log.opponent) if game is not None else None

    def _project(
        self,
        player_id: str,
        opponent: str,
        implied: float | None,
        league: _League,
        when: tuple[int, int],
    ) -> StatProjection | None:
        season, week = when
        own = [log for log in self._logs[player_id] if _in_window(log, season, week)][::-1]
        if not own:
            return None
        faced = [log for log in self._faced.get(opponent, ()) if _in_window(log, season, week)]
        faced.reverse()
        config = self.config
        if implied is None:
            implied = (
                league.implied
                + self._above(own, POINTS_ALLOWED, league, season, config.allowed_prior)
                + self._above(faced, POINTS_ALLOWED, league, season, config.scored_prior)
            )
        stats = self._counted(own, faced, implied, league, season)
        stats.update(self._points_allowed(implied, league))
        shift = self._above(own, YARDS_ALLOWED, league, season, config.yards_prior) + self._above(
            faced, YARDS_ALLOWED, league, season, config.yards_prior
        )
        stats.update(self._yards_allowed(implied, shift, league))
        return StatProjection(
            player_id=player_id,
            position=TEAM_DEFENCE,
            stats={name: amount for name, amount in stats.items() if amount},
            games=len(own),
            opponent=opponent or None,
        )

    def _weights(self, logs: Sequence[GameLog], season: int) -> list[float]:
        """A weight for each game, latest first."""
        config = self.config
        return [
            config.decay**age * (config.last_season if log.season < season else 1.0)
            for age, log in enumerate(logs)
        ]

    def _above(
        self, logs: Sequence[GameLog], name: str, league: _League, season: int, prior: float
    ) -> float:
        """How much more of a statistic than the league's average was in these games, pulled
        towards none by `prior` games of it."""
        average = league.averages.get(name, 0.0)
        weights = self._weights(logs, season)
        above = sum(
            w * (log.stats.get(name, 0.0) - average) for w, log in zip(weights, logs, strict=True)
        )
        return above / (sum(weights) + prior)

    def _rate(
        self,
        logs: Sequence[GameLog],
        weights: Sequence[float],
        name: str,
        average: float,
        prior: float,
    ) -> float:
        """A statistic's rate in these games against the league's, pulled towards it."""
        total = sum(w * log.stats.get(name, 0.0) for w, log in zip(weights, logs, strict=True))
        return (total + prior * average) / (sum(weights) + prior) / average

    def _counted(
        self,
        own: Sequence[GameLog],
        faced: Sequence[GameLog],
        implied: float,
        league: _League,
        season: int,
    ) -> dict[str, float]:
        """The statistics that are counted, not paid for by range."""
        own_weights, faced_weights = self._weights(own, season), self._weights(faced, season)
        stats = {}
        lean = implied / league.implied if league.implied > 0 and implied > 0 else 1.0
        for group in self.config.groups:
            for name in group.stats:
                average = league.averages.get(name, 0.0)
                if average <= 0:
                    continue
                mine = self._rate(own, own_weights, name, average, group.own_prior)
                theirs = self._rate(faced, faced_weights, name, average, group.opponent_prior)
                stats[name] = average * mine * theirs * lean**group.line
        stats[TACKLES] = stats.get(SOLO_TACKLES, 0.0) + stats.get(ASSISTED_TACKLES, 0.0)
        return stats

    def _alike_weights(
        self, implied: float, league: _League, width: float
    ) -> list[tuple[float, _Alike]]:
        """Each group of past games with its weight: the nearer the points the line expected
        of it to `implied`, the more. With no past line, every game counts the same."""
        lined = [(key, group) for key, group in league.alike.items() if key is not None]
        if not lined:
            return [(1.0, group) for group in league.alike.values()]
        weighted = [
            (math.exp(-0.5 * ((key - implied) / width) ** 2), group) for key, group in lined
        ]
        if not any(weight * group.games for weight, group in weighted):
            return [(1.0, group) for _, group in lined]
        return weighted

    def _points_allowed(self, implied: float, league: _League) -> dict[str, float]:
        weighted = self._alike_weights(implied, league, self.config.points_width)
        total = sum(weight * group.games for weight, group in weighted)
        stats = {
            name: sum(weight * group.ranges[place] for weight, group in weighted) / total
            for place, (name, _) in enumerate(POINTS_ALLOWED_RANGES)
        }
        stats[POINTS_ALLOWED] = sum(weight * group.points for weight, group in weighted) / total
        return stats

    def _yards_allowed(self, implied: float, shift: float, league: _League) -> dict[str, float]:
        """The chance of each range of yards allowed, and the yards to expect: those of the
        games alike, moved by `shift`."""
        weighted = self._alike_weights(implied, league, self.config.yards_width)
        total = sum(weight * group.games for weight, group in weighted)
        starts = [start - shift for _, start in YARDS_ALLOWED_RANGES[1:]]
        stats = dict.fromkeys((name for name, _ in YARDS_ALLOWED_RANGES), 0.0)
        expected = 0.0
        for weight, group in weighted:
            if not weight:
                continue
            below = 0
            for place, start in enumerate([*starts, math.inf]):
                up_to = bisect.bisect_left(group.yards, start)
                stats[YARDS_ALLOWED_RANGES[place][0]] += weight * (up_to - below)
                below = up_to
            expected += weight * (sum(group.yards) + shift * group.games)
        stats = {name: amount / total for name, amount in stats.items()}
        stats[YARDS_ALLOWED] = expected / total
        return stats
