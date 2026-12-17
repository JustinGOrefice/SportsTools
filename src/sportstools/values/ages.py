"""How a player's scoring changes from one season to the next with his age, fitted on past
seasons, and what that makes him worth in the seasons after this one.

The fit takes every player-season in the regular seasons fitted on in which a player at
QB, RB, WR, TE or K played at least `MIN_GAMES` games and scored at least `MIN_RATE`
points a game, and sets his points a game that season against his points for each of his
team's games the next season. A player who did not play the next season, or played a few
games, counts with what he scored, so the fit takes in injuries, lost jobs and retirement
as well as the change in how well players play. The factor at an age is the next season's
points over this season's, summed over every player of that position at that age and the
ages either side of it, which steadies it:

    factor = sum(next season's points / team games) / sum(this season's points / games)

Scoring is half a point a catch, the setting the owner's leagues use. The factor is a
ratio, so it moves little with the scoring.

A factor is used only where it rests on at least `MIN_PLAYERS` player-seasons. A younger
or older player than the ages with enough of them is given the factor of the nearest age
that has enough, which is stated with the fit.

The statistics are nflverse's (CC BY 4.0) and its player table's birth dates.
"""

import math
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date

from sportstools.projections.nflverse import POSITION_NAMES, Row, stat_line
from sportstools.sleeper.models import ScoringSettings

# The fewest games a season counts with, and the fewest points a game.
MIN_GAMES = 6
MIN_RATE = 5.0

# The fewest player-seasons a factor at one age is used with.
MIN_PLAYERS = 40

# The ages pooled into the factor at an age: it and the ages either side.
NEIGHBOURS = (-1, 0, 1)

# The positions fitted.
FITTED = ("QB", "RB", "WR", "TE", "K")

# A player's age in a season is his age on this day of the year it starts in.
SEASON_START = (9, 1)

# The first season of 17 games a team. Before it a team played 16.
SEVENTEEN_GAMES = 2021

# Half a point a catch, with the scoring most leagues use for everything else.
HALF_PPR = ScoringSettings(
    {
        "pass_yd": 0.04,
        "pass_td": 4.0,
        "pass_int": -2.0,
        "pass_2pt": 2.0,
        "rush_yd": 0.1,
        "rush_td": 6.0,
        "rush_2pt": 2.0,
        "rec": 0.5,
        "rec_yd": 0.1,
        "rec_td": 6.0,
        "rec_2pt": 2.0,
        "fum_lost": -2.0,
        "st_td": 6.0,
        "fgm_0_19": 3.0,
        "fgm_20_29": 3.0,
        "fgm_30_39": 3.0,
        "fgm_40_49": 4.0,
        "fgm_50p": 5.0,
        "fgmiss": -1.0,
        "xpm": 1.0,
        "xpmiss": -1.0,
    }
)


@dataclass(frozen=True)
class SeasonLine:
    """What one player scored in one regular season."""

    player_id: str
    position: str
    season: int
    age: int
    games: int
    points: float

    @property
    def rate(self) -> float:
        return self.points / self.games


@dataclass(frozen=True)
class AgeStep:
    """The change from one season to the next for players of one position and age."""

    position: str
    age: int
    # How many player-seasons the factor rests on.
    players: int
    # Next season's points a team game over this season's points a game.
    factor: float
    # The factor's standard error.
    error: float


def season_games(season: int) -> int:
    return 17 if season >= SEVENTEEN_GAMES else 16


def age_on(birth: date, season: int) -> int:
    """A player's age on the day the season starts."""
    month, day = SEASON_START
    return season - birth.year - ((month, day) < (birth.month, birth.day))


def _number(value: object) -> int:
    return int(value) if isinstance(value, int | float) else 0


def birth_dates(player_rows: Iterable[Row]) -> dict[str, date]:
    """Birth dates by nflverse (GSIS) id. A player without a readable one is left out."""
    births = {}
    for row in player_rows:
        gsis_id, birth = row.get("gsis_id"), row.get("birth_date")
        if not isinstance(gsis_id, str):
            continue
        if isinstance(birth, date):
            births[gsis_id] = birth
        elif isinstance(birth, str):
            try:
                births[gsis_id] = date.fromisoformat(birth[:10])
            except ValueError:
                continue
    return births


def season_lines(
    stat_rows: Iterable[Row], births: Mapping[str, date], scoring: ScoringSettings = HALF_PPR
) -> list[SeasonLine]:
    """Each player's regular season: his games and points, and his age as it started.

    A player is put at the position he was listed at in most of his games. One without a
    birth date, or at a position not fitted, is left out.
    """
    games: Counter[tuple[str, int]] = Counter()
    points: defaultdict[tuple[str, int], float] = defaultdict(float)
    positions: defaultdict[tuple[str, int], Counter[str]] = defaultdict(Counter)
    for row in stat_rows:
        if row.get("season_type") != "REG":
            continue
        raw = str(row.get("position"))
        position = POSITION_NAMES.get(raw, raw)
        key = (str(row.get("player_id")), _number(row.get("season")))
        games[key] += 1
        points[key] += scoring.points(stat_line(row, position))
        positions[key][position] += 1
    lines = []
    for key, count in games.items():
        player_id, season = key
        position = positions[key].most_common(1)[0][0]
        birth = births.get(player_id)
        if birth is None or position not in FITTED:
            continue
        lines.append(
            SeasonLine(player_id, position, season, age_on(birth, season), count, points[key])
        )
    return lines


def _ratio(pairs: Sequence[tuple[float, float]]) -> tuple[float, float]:
    """The ratio of the sums of the seconds to the firsts, and its standard error."""
    count = len(pairs)
    now = sum(first for first, _ in pairs)
    then = sum(second for _, second in pairs)
    ratio = then / now
    if count < 2:  # noqa: PLR2004 - a spread needs two
        return ratio, math.inf
    residuals = sum((second - ratio * first) ** 2 for first, second in pairs) / (count - 1)
    return ratio, math.sqrt(residuals / count) / (now / count)


def fit_steps(lines: Iterable[SeasonLine]) -> dict[str, dict[int, AgeStep]]:
    """The factor at each position and age, for every age with any player-seasons.

    Each factor pools the player-seasons at its age and the ages either side; `players`
    counts those at its own age.

    A season counts when the season after it is among `lines`, so the last season fitted
    on only says what came after the one before it.
    """
    lines = list(lines)
    seasons = {line.season for line in lines}
    by_player = {(line.player_id, line.season): line for line in lines}
    pairs: defaultdict[tuple[str, int], list[tuple[float, float]]] = defaultdict(list)
    for line in lines:
        if line.season + 1 not in seasons or line.games < MIN_GAMES or line.rate < MIN_RATE:
            continue
        after = by_player.get((line.player_id, line.season + 1))
        then = after.points / season_games(after.season) if after else 0.0
        pairs[(line.position, line.age)].append((line.rate, then))
    steps: defaultdict[str, dict[int, AgeStep]] = defaultdict(dict)
    for (position, age), found in sorted(pairs.items()):
        # The ages either side are pooled in, which steadies a factor without moving it far.
        window = [pair for near in NEIGHBOURS for pair in pairs.get((position, age + near), [])]
        factor, error = _ratio(window)
        steps[position][age] = AgeStep(position, age, len(found), factor, error)
    return dict(steps)


@dataclass(frozen=True)
class AgeCurve:
    """The factors used at one position, by age: those resting on enough player-seasons."""

    position: str
    factors: Mapping[int, float]

    def factor(self, age: int) -> float:
        """The factor at an age, or at the nearest age with one."""
        nearest = min(self.factors, key=lambda known: (abs(known - age), known))
        return self.factors[nearest]


def curves(steps: Mapping[str, Mapping[int, AgeStep]]) -> dict[str, AgeCurve]:
    """The curve at each position, from the ages with at least `MIN_PLAYERS` player-seasons.

    A position with no such age has no curve.
    """
    found = {}
    for position, ages in steps.items():
        kept = {age: step.factor for age, step in ages.items() if step.players >= MIN_PLAYERS}
        if kept:
            found[position] = AgeCurve(position, kept)
    return found
