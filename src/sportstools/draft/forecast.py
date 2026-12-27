"""What each player is expected to score in a season yet to begin, and to add in the five
after it, for the draft board (#331).

The projections go by a player's last games, which says nothing of a rookie and little of a
player who missed the season. Before a season this forecast is used in their place, for
quarterbacks, running backs, receivers and tight ends. It is in points a team game, at half a
point a catch, so games missed are counted in it.

- **A player who has played** in any of the last three seasons goes by his points a game over
  them, the latest counting most (`SEASON_WEIGHTS`), with four games at what a rookie taken with
  his NFL pick scores mixed in, so that a few good games do not carry him far. To that are
  added the share of the games he played, his age past 27, whether he has an NFL team, and
  whether it is a new one.
- **A player who has not** goes by the NFL pick he was taken with, a player nobody drafted
  counting as the pick after the last (`UNDRAFTED`), and by whether this is his first season.
- **His place on his team's depth chart** is added at quarterback, running back and tight end,
  where being first or second says something his past does not. At receiver it did not help.
  A player with no place listed is forecast without one, never as if he were third.

Each position has a fit of its own, a Poisson regression with a log link: the logarithm of the
points is a sum of the terms above, each times its row below.

What a player adds over a replacement player in each of the five seasons after this one has a
fit of its own too, on his forecast for this season, his age, whether he is a rookie, and how
many players at his position the league starts. Later seasons are not discounted, as in
`values/worth.py`. Five are counted because that is as far as the fit was checked.

`scripts/draft_forecast.py` fits the rows again and checks them on seasons the fit did not see.
What they cannot say:

- A forecast is an average over very different seasons. Nobody's injuries, suspensions or
  holdouts to come are in it, and a player who is hurt now is forecast as if he were not.
- The best rookies are few: nine running backs were taken in the first five picks from 2002 to
  2025. Rookies taken from the 13th pick to the 64th scored about a point a game more than said.
- A player's college statistics, his age when drafted, his tests at the combine and the other
  players at his position on his team were tried for rookies, and made no forecast better.
- What a player adds in later seasons leans high at quarterback: in a league of 16 teams that
  can start two, veterans were said to add about half as much again as they did from 2014 on.
- It has not been compared with where players are drafted by others.

The statistics, rosters and depth charts the rows were fitted on are nflverse's (CC BY 4.0),
and the NFL picks DynastyProcess's and nflverse's rosters'.
"""

import math
from collections import defaultdict
from collections.abc import Hashable, Mapping, Sequence
from dataclasses import dataclass

# The positions forecast.
POSITIONS = ("QB", "RB", "WR", "TE")

# The positions whose place on the depth chart is used.
CHARTED = ("QB", "RB", "TE")

# How many seasons before the one forecast are read, and what a game in each counts, the
# latest first.
SEASON_WEIGHTS = (1.0, 0.5, 0.25)

# How many games at a rookie's rate are mixed into a player's own.
ROOKIE_GAMES = 4.0

# The pick a player nobody drafted counts as. An NFL draft has had up to 262 picks.
UNDRAFTED = 262

# Added to an NFL pick before its square root is taken, which makes the first few picks more
# alike. Without it a running back taken third was forecast at 18.5 points a game, where those
# taken in the first five have averaged 12, and the later rounds were forecast worse too.
PICK_SHIFT = 32

# How many seasons after the one forecast are counted.
SEASONS_AHEAD = 5

# The age a player whose birthday is not known counts as, about the average.
USUAL_AGE = 26.0

# The age past which a year older counts against a player.
AGEING = 27.0

# Added before a logarithm, so that nothing scored or played can be read.
LEVEL_FLOOR = 0.3
PLAY_FLOOR = 0.15

# The number of starters the rows for the later seasons are centred on.
USUAL_STARTERS = 20

# The second season since a player was drafted, from which the season before last counts in the
# share of games he played.
SECOND_SEASON = 2


@dataclass(frozen=True)
class PlayedSeason:
    """What a player did in one regular season."""

    # His points at half a point a catch.
    points: float
    games: int
    # How many games his team played.
    team_games: int
    # The team he played for last in it.
    team: str | None = None


@dataclass(frozen=True)
class Candidate:
    """What is known of a player before the season he is forecast for."""

    position: str
    # The seasons before it in `SEASON_WEIGHTS`' order, None for one he did not play in.
    played: tuple[PlayedSeason | None, ...] = (None,) * len(SEASON_WEIGHTS)
    # The pick he was taken with in the NFL draft, counted through every round.
    nfl_pick: int = UNDRAFTED
    # How many seasons ago he came into the NFL: 0 for a rookie.
    years: int = 0
    # His age as the season starts, in years.
    age: float = USUAL_AGE
    # His NFL team. None when he has none.
    team: str | None = None
    # His place among his team's players at the position, 1 for the first. None when it is not
    # known.
    place: int | None = None

    @property
    def has_played(self) -> bool:
        """Whether he played in any of the seasons read."""
        return any(self.played)

    @property
    def is_rookie(self) -> bool:
        """Whether this is his first season."""
        return not self.has_played and self.years <= 0

    @property
    def is_new_here(self) -> bool:
        """Whether his team is not the one he played for last."""
        latest = next((season for season in self.played if season is not None), None)
        return self.team is not None and latest is not None and latest.team != self.team


def _pick_term(nfl_pick: int) -> float:
    return math.sqrt(min(nfl_pick, UNDRAFTED) + PICK_SHIFT) / 8


def _exp(terms: Sequence[float], row: Sequence[float]) -> float:
    return math.exp(math.sumprod(terms, row))


def pick_terms(candidate: Candidate) -> list[float]:
    """The terms a rookie's points in a game he plays go by."""
    return [1.0, _pick_term(candidate.nfl_pick)]


def _level(candidate: Candidate, rookie_rate: float) -> float:
    """His points a game over the seasons read, with `ROOKIE_GAMES` at `rookie_rate`."""
    points, games = ROOKIE_GAMES * rookie_rate, ROOKIE_GAMES
    for weight, season in zip(SEASON_WEIGHTS, candidate.played, strict=True):
        if season is not None:
            points += weight * max(season.points, 0.0)
            games += weight * season.games
    return points / games


def _share_played(candidate: Candidate) -> float:
    """The share of his team's games he played last season, with half of the season before's
    where he was in the NFL then."""
    last, before = (
        0.0 if season is None else season.games / season.team_games
        for season in candidate.played[:2]
    )
    if candidate.years < SECOND_SEASON:
        return last + 0.5 * before
    return (last + 0.5 * before) / 1.5


def _place_terms(place: int | None) -> list[float]:
    return [float(place == 1), float(place == 2)]  # noqa: PLR2004 - the first and the second


def played_terms(candidate: Candidate, rookie_rate: float, *, placed: bool) -> list[float]:
    """The terms the forecast of a player who has played goes by, his place on the depth chart
    among them when `placed`."""
    return [
        1.0,
        math.log(_level(candidate, rookie_rate) + LEVEL_FLOOR),
        math.log(_share_played(candidate) + PLAY_FLOOR),
        max(candidate.age - AGEING, 0.0) / 4,
        float(candidate.team is None),
        float(candidate.is_new_here),
        *(_place_terms(candidate.place) if placed else ()),
    ]


def new_terms(candidate: Candidate, *, placed: bool) -> list[float]:
    """The same for a player who has not played in the seasons read."""
    return [
        1.0,
        _pick_term(candidate.nfl_pick),
        float(not candidate.is_rookie),
        *(_place_terms(candidate.place) if placed else ()),
    ]


def later_terms(points: float, candidate: Candidate, starters: int) -> list[float]:
    """The terms what a player adds in a later season goes by: `points` is his forecast for
    this one, and `starters` how many players at his position the league starts."""
    level, size = math.log(points + LEVEL_FLOOR), math.log(starters / USUAL_STARTERS)
    return [
        1.0,
        level,
        (candidate.age - USUAL_AGE) / 4,
        float(candidate.is_rookie),
        size,
        size * level,
    ]


@dataclass(frozen=True)
class PositionFit:
    """The rows for one position, each in the order of its terms."""

    # A rookie's points in a game he plays.
    rookie_rate: Sequence[float]
    # The points a team game of a player who has played, and of one who has not.
    played: Sequence[float]
    new: Sequence[float]
    # The same for a player whose place on the depth chart is known. None where it is not used.
    played_placed: Sequence[float] | None = None
    new_placed: Sequence[float] | None = None
    # What a player adds in each season after this one.
    later: Sequence[Sequence[float]] = ()

    def points(self, candidate: Candidate) -> float:
        """The points a team game a player is forecast to score."""
        placed = candidate.place is not None
        if candidate.has_played:
            rate = _exp(pick_terms(candidate), self.rookie_rate)
            if placed and self.played_placed is not None:
                return _exp(played_terms(candidate, rate, placed=True), self.played_placed)
            return _exp(played_terms(candidate, rate, placed=False), self.played)
        if placed and self.new_placed is not None:
            return _exp(new_terms(candidate, placed=True), self.new_placed)
        return _exp(new_terms(candidate, placed=False), self.new)

    def added_later(self, points: float, candidate: Candidate, starters: int) -> list[float]:
        """What a player forecast to score `points` a team game this season adds over a
        replacement player in each season after it, in a league that starts `starters` players
        at his position. Nothing where it starts none."""
        if starters <= 0:
            return [0.0] * len(self.later)
        terms = later_terms(points, candidate, starters)
        return [_exp(terms, row) for row in self.later]


@dataclass(frozen=True)
class Listed:
    """A player as a depth chart lists him."""

    position: str
    team: str
    # The place the chart gives him, 1 for the first. Two players can share one.
    order: int
    # His forecast without a place, which goes first among players who share one.
    points: float
    # Whether he is hurt, as far as is known.
    hurt: bool = False


def _set_for_an_injury(group: Sequence[Listed]) -> bool:
    """Whether a chart lists a hurt player behind one forecast to score less than him."""
    return any(
        one.hurt and other.order < one.order and other.points < one.points
        for one in group
        for other in group
    )


def places[Key: Hashable](listed: Mapping[Key, Listed]) -> dict[Key, int]:
    """Each player's place on his team's depth chart, one player to a place.

    A chart can list two players first, one for each formation, so players who share a place
    are put in the order of their forecasts. Only the positions a place is used at are given
    one.

    Sleeper puts a player who is ruled out at the back of his team's chart, where he would read
    as having lost his job and his backup as having won it. So a team's chart at a position is
    left out for everyone there when it is set for an injury.
    """
    groups: defaultdict[tuple[str, str], list[Key]] = defaultdict(list)
    for key, found in listed.items():
        if found.position in CHARTED:
            groups[(found.team, found.position)].append(key)
    return {
        key: number
        for keys in groups.values()
        if not _set_for_an_injury([listed[key] for key in keys])
        for number, key in enumerate(
            sorted(keys, key=lambda key: (listed[key].order, -listed[key].points)), start=1
        )
    }


# The rows below were fitted on 2026-12-27 by `scripts/draft_forecast.py`, on the regular
# seasons from 2002 to 2025.
FITTED_SEASONS = (2002, 2025)

FITTED: Mapping[str, PositionFit] = {
    "QB": PositionFit(
        rookie_rate=(3.1324, -0.6887),
        played=(-0.9461, 1.2662, 0.7740, -0.0199, -2.6766, -0.3841),
        new=(4.0950, -2.3393, -0.5758),
        played_placed=(-1.1783, 0.6935, 0.2348, -0.0299, 0.0000, -0.1749, 1.9204, 0.6956),
        new_placed=(1.8467, -1.0289, -0.6536, 1.5566, 0.9534),
        later=(
            (-1.8092, 1.9515, -0.1269, 0.5344, 3.0887, -0.5917),
            (-1.4194, 1.7755, -0.2209, 0.1965, 2.7189, -0.4517),
            (-1.5788, 1.8132, -0.3235, 0.1726, 2.5904, -0.4007),
            (-1.2421, 1.6392, -0.3940, 0.1788, 2.1389, -0.2259),
            (-1.2512, 1.5873, -0.4603, 0.3200, 2.1331, -0.2015),
        ),
    ),
    "RB": PositionFit(
        rookie_rate=(3.3697, -1.0752),
        played=(-0.3096, 1.0441, 0.6248, -0.2579, -1.9025, -0.2982),
        new=(4.1844, -2.0249, -1.3519),
        played_placed=(0.0323, 0.6958, 0.2312, -0.2209, 0.0000, -0.1050, 0.6097, 0.3683),
        new_placed=(3.4965, -1.4333, -1.6584, 0.3272, 0.0363),
        later=(
            (-2.7814, 2.3384, -0.4443, 0.2817, 3.0100, -0.6812),
            (-2.9478, 2.2620, -0.7260, 0.3340, 2.8448, -0.6058),
            (-3.1348, 2.1618, -1.0729, 0.0914, 2.8958, -0.6161),
            (-3.6233, 2.1518, -1.6177, -0.1576, 2.8918, -0.6076),
            (-3.6132, 1.8944, -2.0534, -0.0673, 2.4304, -0.4455),
        ),
    ),
    "WR": PositionFit(
        rookie_rate=(2.9991, -1.0490),
        played=(-0.3387, 1.0814, 0.6701, -0.2097, -2.1980, -0.2584),
        new=(3.7944, -2.0620, -0.6010),
        later=(
            (-5.5752, 3.3792, -0.5640, -0.0875, 3.8491, -1.0734),
            (-3.6308, 2.4214, -0.7820, 0.5191, 1.9616, -0.2608),
            (-4.2738, 2.5711, -1.0899, 0.2413, 2.3401, -0.4140),
            (-3.2126, 1.8732, -1.2097, 0.5333, 1.5318, -0.0062),
            (-3.4711, 1.7753, -1.6758, -0.0569, 1.6327, -0.0022),
        ),
    ),
    "TE": PositionFit(
        rookie_rate=(2.7832, -1.0614),
        played=(-0.3193, 1.0780, 0.7761, -0.1450, -2.2858, -0.2552),
        new=(4.0417, -2.4814, -0.4372),
        played_placed=(-0.4793, 0.8490, 0.3741, -0.1297, 0.0000, -0.1497, 0.6861, 0.4031),
        new_placed=(2.6393, -1.4923, -0.3194, 0.6822, 0.4078),
        later=(
            (-1.3290, 2.1386, -0.1335, 0.2733, 2.3293, -0.5418),
            (-1.2562, 2.0812, -0.4382, 0.0027, 2.1663, -0.4813),
            (-1.5601, 2.1206, -0.4796, 0.8671, 1.6856, -0.2535),
            (-2.1495, 2.3578, -0.7113, 0.3138, 2.2412, -0.5191),
            (-2.0072, 2.1867, -0.9477, 0.1324, 1.7588, -0.2699),
        ),
    ),
}
