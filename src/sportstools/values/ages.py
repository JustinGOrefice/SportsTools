"""How a player's scoring changes from one season to the next with his age, and how long
he keeps playing, fitted on past seasons, for what he is worth in the seasons after this one.

The fit takes every player-season in the regular seasons fitted on in which a player at
QB, RB, WR, TE or K played at least `MIN_GAMES` games and scored at least `MIN_RATE`
points a game, and sets his points a game that season against his points for each of his
team's games the next season. The change splits in two:

- Survival: the share of the players who played at least one game the next season. Each
  player counts with his points a game this season, so the better players weigh more, as
  they do in the values.
- Growth: among those who played, their points for each of their team's games the next
  season over their points a game this season. A player who played a few games counts
  with what he scored, so growth takes in injuries and lost jobs as well as the change in
  how well players play.

Their product is the factor, next season's points over this season's for everyone:

    survival = sum(this season's points a game, of those who played on) / sum(of all)
    growth = sum(next season's points / team games) / sum(this season's points a game),
             both over those who played on
    factor = survival * growth

Each age pools the player-seasons at it and at the ages either side, which steadies it.
Scoring is half a point a catch, the setting the owner's leagues use; the ratios move
little with the scoring.

An age is used only where it rests on at least `MIN_PLAYERS` player-seasons of its own. A
younger player than those ages is given the youngest one. The player-seasons older than
the oldest such age are pooled into one row, used for every older age, when there are at
least `MIN_PLAYERS` of them; otherwise an older player is given the oldest age. No
player is counted past the oldest age at which a player at his position has had such a
season, which bounds how many seasons he can have left.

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
    # How many player-seasons the step rests on: those at its own age, or for the row of
    # every older age, all of them.
    players: int
    # Next season's points a team game over this season's points a game.
    factor: float
    # The factor's standard error.
    error: float
    # The share of this season's points a game whose players played the next season.
    survival: float = 1.0
    # Next season's points a team game over this season's points a game, among them.
    growth: float = 1.0


@dataclass(frozen=True)
class Fit:
    """Every fitted step, and how far careers have run, by position."""

    # Each age with any player-seasons, by position.
    steps: Mapping[str, Mapping[int, AgeStep]]
    # The row of every age older than the oldest kept one, by position, where there are
    # enough player-seasons for it.
    older: Mapping[str, AgeStep]
    # The oldest age at which a player at each position had a season that counts.
    oldest: Mapping[str, int]


# A player-season against the next: this season's points a game, the next season's
# points a team game, and whether he played the next season.
Pair = tuple[float, float, bool]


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


def _ratio(pairs: Sequence[Pair]) -> tuple[float, float]:
    """The ratio of the sums of the next seasons to this one, and its standard error."""
    count = len(pairs)
    now = sum(first for first, _, _ in pairs)
    then = sum(second for _, second, _ in pairs)
    ratio = then / now
    if count < 2:  # noqa: PLR2004 - a spread needs two
        return ratio, math.inf
    residuals = sum((second - ratio * first) ** 2 for first, second, _ in pairs) / (count - 1)
    return ratio, math.sqrt(residuals / count) / (now / count)


def _counts(line: SeasonLine) -> bool:
    return line.games >= MIN_GAMES and line.rate >= MIN_RATE


def _pairs(lines: Sequence[SeasonLine]) -> dict[tuple[str, int], list[Pair]]:
    """Each player-season that counts, against the next, by position and age.

    A season counts when the season after it is among `lines`, so the last season fitted
    on only says what came after the one before it.
    """
    seasons = {line.season for line in lines}
    by_player = {(line.player_id, line.season): line for line in lines}
    pairs: defaultdict[tuple[str, int], list[Pair]] = defaultdict(list)
    for line in lines:
        if line.season + 1 not in seasons or not _counts(line):
            continue
        after = by_player.get((line.player_id, line.season + 1))
        then = after.points / season_games(after.season) if after else 0.0
        pairs[(line.position, line.age)].append((line.rate, then, after is not None))
    return dict(pairs)


def _step(position: str, age: int, players: int, window: Sequence[Pair]) -> AgeStep:
    factor, error = _ratio(window)
    played = [pair for pair in window if pair[2]]
    survival = sum(rate for rate, _, _ in played) / sum(rate for rate, _, _ in window)
    growth = _ratio(played)[0] if played else 0.0
    return AgeStep(position, age, players, factor, error, survival, growth)


def fit_steps(lines: Iterable[SeasonLine]) -> dict[str, dict[int, AgeStep]]:
    """The step at each position and age, for every age with any player-seasons.

    Each step pools the player-seasons at its age and the ages either side; `players`
    counts those at its own age.
    """
    pairs = _pairs(list(lines))
    steps: defaultdict[str, dict[int, AgeStep]] = defaultdict(dict)
    for (position, age), found in sorted(pairs.items()):
        # The ages either side are pooled in, which steadies a step without moving it far.
        window = [pair for near in NEIGHBOURS for pair in pairs.get((position, age + near), [])]
        steps[position][age] = _step(position, age, len(found), window)
    return dict(steps)


def _last_kept(ages: Mapping[int, AgeStep]) -> int | None:
    kept = [age for age, step in ages.items() if step.players >= MIN_PLAYERS]
    return max(kept) if kept else None


def fit(lines: Iterable[SeasonLine]) -> Fit:
    """Every step, the rows of the older ages, and the oldest age at each position."""
    lines = list(lines)
    pairs = _pairs(lines)
    steps = fit_steps(lines)
    older = {}
    for position, ages in steps.items():
        last = _last_kept(ages)
        if last is None:
            continue
        window = [
            pair
            for (at, age), found in pairs.items()
            if at == position and age > last
            for pair in found
        ]
        if len(window) >= MIN_PLAYERS:
            older[position] = _step(position, last + 1, len(window), window)
    oldest: dict[str, int] = {}
    for line in lines:
        if _counts(line):
            oldest[line.position] = max(oldest.get(line.position, line.age), line.age)
    return Fit(steps, older, oldest)


@dataclass(frozen=True)
class AgeCurve:
    """The steps used at one position, by age, and the oldest age a player is counted at.

    Each step is its survival and growth. The ages are those resting on enough
    player-seasons, and the row of every older age where there is one, at the age after
    the oldest of them.
    """

    position: str
    steps: Mapping[int, tuple[float, float]]
    oldest: int

    def step(self, age: int) -> tuple[float, float]:
        """The survival and growth from `age` to the next season, or at the nearest age
        with a step: the row of every older age for an older player."""
        nearest = min(self.steps, key=lambda known: (abs(known - age), known))
        return self.steps[nearest]


def curves(found: Fit) -> dict[str, AgeCurve]:
    """The curve at each position, from the ages with at least `MIN_PLAYERS` player-seasons
    and the row of the older ages.

    A position with no such age has no curve.
    """
    kept = {}
    for position, ages in found.steps.items():
        steps = {
            age: (step.survival, step.growth)
            for age, step in ages.items()
            if step.players >= MIN_PLAYERS
        }
        if not steps:
            continue
        if (older := found.older.get(position)) is not None:
            steps[older.age] = (older.survival, older.growth)
        oldest = found.oldest.get(position, max(steps))
        kept[position] = AgeCurve(position, steps, oldest)
    return kept
