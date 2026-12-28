"""How a player's scoring changes from one season to the next with his age, and how long
he keeps playing, fitted on past seasons, for what he is worth in the seasons after this one.

The fit takes every player-season in the regular seasons fitted on in which a player at
QB, RB, WR, TE, K, DL, LB or DB played at least `MIN_GAMES` games and scored at least
`MIN_RATE` points a game, and sets his points a game that season against the next season.
A defender is at nflverse's group for his position, and scored with a common scoring for
defenders (`defenders.DEFENDER_WEIGHTS`). His games are those nflverse's player statistics
have a row for, which leaves out a game in which he did nothing that scores: the snap counts
that would give them start in 2013. The
change splits in three:

- Survival: the share of the players who played at least one game the next season. Each
  player counts with his points a game this season, so the better players weigh more, as
  they do in the values.
- Growth: among those who played, their points a game played the next season over their
  points a game this season: how well they played, in the games they played.
- Availability: among them, the share of their team's games they played the next season,
  each counting with his points a game then. It takes in injuries and lost jobs.

Growth keeps a player's rate in points a game played, the unit it starts in, so it can be
carried from one season to the next; availability is taken once in each season, for the
games he misses then. Their product is the factor, next season's points a team game over
this season's points a game for everyone:

    survival = sum(this season's points a game, of those who played on) / sum(of all)
    growth = sum(next season's points a game played) / sum(this season's points a game),
             both over those who played on
    availability = sum(next season's points / team games)
                   / sum(next season's points a game played), over those who played on
    factor = survival * growth * availability

Each age pools the player-seasons at it and at the ages either side, which steadies it.
Scoring is half a point a catch, the setting the owner's leagues use; the ratios move
little with the scoring.

An age is used only where it rests on at least `MIN_PLAYERS` player-seasons of its own. A
younger player than those ages is given the youngest one. The player-seasons older than
the oldest such age are pooled into one row, used for every older age, when there are at
least `MIN_PLAYERS` of them; otherwise an older player is given the oldest age. No
player is counted past the oldest age at which a player at his position has had such a
season, which bounds how many seasons he can have left.

A player does not score just what his rate is carried to: some do far better, and those are
worth starting. So the fit also takes the spread, how far players' points a game were from
the rate carried to each of the next `SPREAD_SEASONS` seasons, for the players near the
starters of a league of 12 teams (`SPREAD_STARTERS`). It is the root of the mean square of
the misses, each counting with the games played in the later season, so it takes in both how
widely players vary and how far the carried rate is out on average. It is held as a share of
the replacement player's points a game, so that it goes with a league's scoring and size, and
a season further ahead than those fitted takes the last one's.

Kickers' spread is not fitted here. Most of what sets one kicker's season apart from another's
is luck, which nobody can act on beforehand, so a spread taken from their scores would count
seasons no manager could have picked. Theirs is how far their projections moved instead, which
`scripts/kicker_spread.py` fits, since nothing here reads projections.

The statistics are nflverse's (CC BY 4.0) and its player table's birth dates.
"""

import math
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date
from typing import NamedTuple

from sportstools.projections.defenders import DEFENDER_WEIGHTS
from sportstools.projections.models import DEFENDER_POSITIONS, PLAYER_POSITIONS
from sportstools.projections.nflverse import POSITION_NAMES, Row, defender_line, stat_line
from sportstools.sleeper.models import ScoringSettings

# The fewest games a season counts with, and the fewest points a game.
MIN_GAMES = 6
MIN_RATE = 5.0

# The fewest player-seasons a factor at one age is used with.
MIN_PLAYERS = 40

# The ages pooled into the factor at an age: it and the ages either side.
NEIGHBOURS = (-1, 0, 1)

# The positions fitted.
FITTED = (*PLAYER_POSITIONS, *DEFENDER_POSITIONS)

# How many seasons ahead the spread is fitted for.
SPREAD_SEASONS = 5

# How many players at each position start in the league the spread is fitted on, of 12 teams.
# The players it is taken over are as many again. Kickers' is fitted apart (see above).
SPREAD_STARTERS = {"QB": 12, "RB": 30, "WR": 42, "TE": 12, "DL": 24, "LB": 24, "DB": 24}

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
        **DEFENDER_WEIGHTS,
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
    # Next season's points a game played over this season's points a game, among them.
    growth: float = 1.0
    # The share of their team's games they played next season, weighted by their points a
    # game then.
    availability: float = 1.0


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
    # How far players were from the rate carried to each season ahead, over the replacement
    # player's points a game, by position.
    spreads: Mapping[str, tuple[float, ...]] = field(default_factory=dict)


class Pair(NamedTuple):
    """A player-season against the next."""

    # This season's points a game.
    now: float
    # The next season's points a team game, 0 if he did not play.
    then: float
    # Whether he played the next season.
    played: bool
    # The next season's points a game played, 0 if he did not play.
    per_game: float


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
        group = str(row.get("position_group"))
        defender = position not in PLAYER_POSITIONS and group in DEFENDER_POSITIONS
        position = group if defender else position
        line = defender_line(row, position) if defender else stat_line(row, position)
        key = (str(row.get("player_id")), _number(row.get("season")))
        games[key] += 1
        points[key] += scoring.points(line)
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
    now = sum(pair.now for pair in pairs)
    then = sum(pair.then for pair in pairs)
    ratio = then / now
    if count < 2:  # noqa: PLR2004 - a spread needs two
        return ratio, math.inf
    residuals = sum((pair.then - ratio * pair.now) ** 2 for pair in pairs) / (count - 1)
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
        if after is None:
            pair = Pair(line.rate, 0.0, played=False, per_game=0.0)
        else:
            pair = Pair(line.rate, after.points / season_games(after.season), True, after.rate)
        pairs[(line.position, line.age)].append(pair)
    return dict(pairs)


def _step(position: str, age: int, players: int, window: Sequence[Pair]) -> AgeStep:
    factor, error = _ratio(window)
    played = [pair for pair in window if pair.played]
    survival = sum(pair.now for pair in played) / sum(pair.now for pair in window)
    per_game = sum(pair.per_game for pair in played)
    growth = per_game / sum(pair.now for pair in played) if played else 0.0
    availability = sum(pair.then for pair in played) / per_game if per_game else 0.0
    return AgeStep(position, age, players, factor, error, survival, growth, availability)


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
    """Every step, the rows of the older ages, the oldest age and the spread at each
    position."""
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
    found = Fit(steps, older, oldest)
    return replace(found, spreads=fit_spreads(lines, curves(found)))


@dataclass(frozen=True)
class AgeCurve:
    """The steps used at one position, by age, and the oldest age a player is counted at.

    Each step is its survival, growth and availability. The ages are those resting on enough
    player-seasons, and the row of every older age where there is one, at the age after
    the oldest of them.
    """

    position: str
    steps: Mapping[int, tuple[float, float, float]]
    oldest: int
    # The spread in each season ahead, over the replacement player's points a game.
    spreads: tuple[float, ...] = ()

    def step(self, age: int) -> tuple[float, float, float]:
        """The survival, growth and availability from `age` to the next season, or at the
        nearest age with a step: the row of every older age for an older player."""
        nearest = min(self.steps, key=lambda known: (abs(known - age), known))
        return self.steps[nearest]

    def spread(self, ahead: int) -> float:
        """How far players are from the rate carried `ahead` seasons, over the replacement
        player's points a game: the last fitted for a season past it, and nothing at a
        position with none."""
        return self.spreads[min(ahead, len(self.spreads)) - 1] if self.spreads else 0.0


def _misses(
    lines: Sequence[SeasonLine], found: Mapping[str, AgeCurve]
) -> dict[tuple[str, int], list[tuple[float, int]]]:
    """How far each player near the starters was from the rate carried to each season ahead he
    played in, over the replacement player's rate, with his games in it, by position and
    seasons ahead."""
    by_player = {(line.player_id, line.season): line for line in lines}
    pools: defaultdict[tuple[int, str], list[SeasonLine]] = defaultdict(list)
    for line in lines:
        if _counts(line) and line.position in SPREAD_STARTERS and line.position in found:
            pools[(line.season, line.position)].append(line)
    misses: defaultdict[tuple[str, int], list[tuple[float, int]]] = defaultdict(list)
    for (season, position), pool in pools.items():
        starters, curve = SPREAD_STARTERS[position], found[position]
        if len(pool) <= starters:
            continue
        pool.sort(key=lambda line: (-line.rate, line.player_id))
        replacement = pool[starters].rate
        for line in pool[: 2 * starters]:
            rate = line.rate
            for ahead in range(1, min(SPREAD_SEASONS, curve.oldest - line.age) + 1):
                _, growth, _ = curve.step(line.age + ahead - 1)
                rate *= growth
                after = by_player.get((line.player_id, season + ahead))
                if after is not None:
                    miss = (after.rate - rate) / replacement
                    misses[(position, ahead)].append((miss, after.games))
    return dict(misses)


def fit_spreads(
    lines: Sequence[SeasonLine], found: Mapping[str, AgeCurve]
) -> dict[str, tuple[float, ...]]:
    """The spread in each season ahead, by position, around the rates `found` carries.

    They stop at the last season ahead with at least `MIN_PLAYERS` players, and a position
    with too few in the first has none.
    """
    misses = _misses(lines, found)
    spreads = {}
    for position in SPREAD_STARTERS:
        kept: list[float] = []
        for ahead in range(1, SPREAD_SEASONS + 1):
            known = misses.get((position, ahead), [])
            if len(known) < MIN_PLAYERS:
                break
            square = sum(games * miss**2 for miss, games in known)
            kept.append(math.sqrt(square / sum(games for _, games in known)))
        if kept:
            spreads[position] = tuple(kept)
    return spreads


def curves(found: Fit) -> dict[str, AgeCurve]:
    """The curve at each position, from the ages with at least `MIN_PLAYERS` player-seasons
    and the row of the older ages, with its spread.

    A position with no such age has no curve.
    """
    kept = {}
    for position, ages in found.steps.items():
        steps = {
            age: (step.survival, step.growth, step.availability)
            for age, step in ages.items()
            if step.players >= MIN_PLAYERS
        }
        if not steps:
            continue
        if (older := found.older.get(position)) is not None:
            steps[older.age] = (older.survival, older.growth, older.availability)
        oldest = found.oldest.get(position, max(steps))
        kept[position] = AgeCurve(position, steps, oldest, found.spreads.get(position, ()))
    return kept
