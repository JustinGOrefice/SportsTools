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
  holdouts to come are in it, and nothing is taken off for a player who is hurt now.
- The best rookies are few: nine running backs were taken in the first five picks from 2002 to
  2025. Rookies taken from the 13th pick to the 64th scored about a point a game more than said.
- A player's college statistics, his age when drafted, his tests at the combine and the other
  players at his position on his team were tried for rookies, and made no forecast better.
- What a player adds in later seasons leans high. In the drafts of 2014 to 2020 the quarterbacks
  with the most were said to add 35% to 50% more than they did, with one slot or two, the running
  backs and receivers 5% to 20% more, and the few tight ends up to 40% more. Of the rookies taken
  in the first 12 picks the nine receivers were said to add at least 60% more than they did, and
  the quarterbacks and running backs less than they did. A slope of their own for rookies was
  tried, and made no startup clearly better.
- A player with no place on his team's chart is forecast by a fit on everyone, listed or not. From
  2014 on such players scored 0.8 points a game where 2.1 was said.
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
# alike. Without it a running back taken third was forecast at 18.2 points a game, where those
# taken in the first five have averaged 12, and the later rounds were forecast worse too.
PICK_SHIFT = 32

# How many seasons after the one forecast are counted.
SEASONS_AHEAD = 5

# The age a player whose birthday is not known counts as, about the average, and the same for a
# rookie.
USUAL_AGE = 26.0
ROOKIE_AGE = 23.0

# The age past which a year older counts against a player.
AGEING = 27.0

# Added before a logarithm, so that nothing scored or played can be read.
LEVEL_FLOOR = 0.3
PLAY_FLOOR = 0.15

# The number of starters the rows for the later seasons are centred on, and the most at each
# position that they are fitted on. They go on past it. For 40 quarterbacks that came nearer to
# what players did than stopping there, and at the other positions it came a little less near, with
# the points a pick of a startup about level.
USUAL_STARTERS = 20
MOST_STARTERS = {"QB": 32, "RB": 48, "WR": 60, "TE": 24}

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


def _is_behind(hurt: Listed, one: Listed) -> bool:
    """Whether a chart lists a hurt player behind one forecast to score less than him, as it
    does once it has moved him to the back."""
    return hurt.hurt and one.order < hurt.order and one.points < hurt.points


def _charts[Key: Hashable](listed: Mapping[Key, Listed]) -> list[list[tuple[Key, Listed]]]:
    """Each team's chart at each position a place is used at, in its order.

    A chart can list two players first, one for each formation, so players who share a place
    are put in the order of their forecasts."""
    charts: defaultdict[tuple[str, str], list[tuple[Key, Listed]]] = defaultdict(list)
    for key, one in listed.items():
        if one.position in CHARTED:
            charts[(one.team, one.position)].append((key, one))
    return [
        sorted(chart, key=lambda item: (item[1].order, -item[1].points))
        for chart in charts.values()
    ]


def places[Key: Hashable](listed: Mapping[Key, Listed]) -> dict[Key, int]:
    """Each player's place on his team's depth chart, one player to a place.

    Sleeper puts a player who is ruled out at the back of his team's chart, where he would read
    as having lost his job and his backup as having won it. So the first player listed ahead of
    a hurt one forecast to score more is given no place, and nor is anyone after him. Those in
    front of them all keep theirs.
    """
    placed: dict[Key, int] = {}
    for chart in _charts(listed):
        for number, (key, one) in enumerate(chart, start=1):
            if any(_is_behind(other, one) for _, other in chart):
                break
            placed[key] = number
    return placed


def places_if_fit[Key: Hashable](listed: Mapping[Key, Listed]) -> dict[Key, int]:
    """The place each hurt player his team's chart has moved back would have on it by the
    forecasts: one after those forecast to score more than him."""
    return {
        key: 1 + sum(other.points > one.points for _, other in chart)
        for chart in _charts(listed)
        for key, one in chart
        if any(_is_behind(one, other) for _, other in chart)
    }


# The rows below were fitted on 2026-12-27 by `scripts/draft_forecast.py`, on the regular
# seasons from 2002 to 2025.
FITTED_SEASONS = (2002, 2025)

FITTED: Mapping[str, PositionFit] = {
    "QB": PositionFit(
        rookie_rate=(3.1324, -0.6887),
        played=(-0.9461, 1.2662, 0.7740, -0.0199, -2.6766, -0.3841),
        new=(4.0950, -2.3393, -0.5758),
        played_placed=(-1.2073, 0.6950, 0.2281, -0.0309, 0.0000, -0.1723, 1.9455, 0.7074),
        new_placed=(1.8889, -1.0313, -0.6525, 1.5163, 0.9138),
        later=(
            (-1.9051, 1.9623, -0.1121, 0.4244, 3.0006, -0.5506),
            (-1.7324, 1.8732, -0.2032, 0.1276, 3.0118, -0.5581),
            (-1.5613, 1.7820, -0.3078, 0.1332, 2.5786, -0.3935),
            (-1.5621, 1.7420, -0.3824, 0.1719, 2.5523, -0.3848),
            (-1.3949, 1.6100, -0.4372, 0.3710, 2.2409, -0.2405),
        ),
    ),
    "RB": PositionFit(
        rookie_rate=(3.3513, -1.0580),
        played=(-0.3308, 1.0523, 0.6000, -0.2407, -2.1373, -0.3026),
        new=(4.1426, -1.9833, -0.6670),
        played_placed=(0.0791, 0.5836, 0.1815, -0.1998, 0.0000, -0.1151, 0.8402, 0.5511),
        new_placed=(2.8434, -1.0291, -0.4170, 0.5485, 0.3731),
        later=(
            (-3.8951, 2.7969, -0.4348, 0.2705, 3.5851, -0.9224),
            (-3.9421, 2.6753, -0.7026, 0.3303, 3.3403, -0.8160),
            (-4.2204, 2.6218, -1.0582, 0.0755, 3.4744, -0.8615),
            (-4.2231, 2.3992, -1.6090, -0.1936, 3.0367, -0.6665),
            (-4.1884, 2.1356, -2.0325, -0.0727, 2.4650, -0.4526),
        ),
    ),
    "WR": PositionFit(
        rookie_rate=(2.9991, -1.0490),
        played=(-0.3387, 1.0814, 0.6701, -0.2097, -2.1980, -0.2584),
        new=(3.7944, -2.0620, -0.6010),
        later=(
            (-5.5752, 3.3792, -0.5640, -0.0875, 3.8487, -1.0732),
            (-3.6315, 2.4217, -0.7818, 0.5191, 1.9613, -0.2606),
            (-4.2745, 2.5714, -1.0898, 0.2412, 2.3394, -0.4137),
            (-3.2148, 1.8744, -1.2094, 0.5333, 1.5318, -0.0062),
            (-3.4726, 1.7761, -1.6757, -0.0571, 1.6327, -0.0022),
        ),
    ),
    "TE": PositionFit(
        rookie_rate=(2.7832, -1.0614),
        played=(-0.3193, 1.0780, 0.7761, -0.1450, -2.2858, -0.2552),
        new=(4.0417, -2.4814, -0.4372),
        played_placed=(-0.4790, 0.8226, 0.3439, -0.1281, 0.0000, -0.1520, 0.7382, 0.4322),
        new_placed=(2.4369, -1.3298, -0.4132, 0.7262, 0.4254),
        later=(
            (-1.7019, 2.3215, -0.1232, 0.3558, 2.7419, -0.7637),
            (-1.4794, 2.1825, -0.4224, 0.0754, 2.0740, -0.4311),
            (-1.7517, 2.2038, -0.4784, 0.9408, 1.5315, -0.1666),
            (-2.3714, 2.4602, -0.7093, 0.4191, 2.1411, -0.4722),
            (-2.3474, 2.3567, -0.9785, 0.2611, 1.9275, -0.3680),
        ),
    ),
}
