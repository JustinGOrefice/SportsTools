"""The chance that a bet on a whole-number NFL spread or total ends as a push.

A spread of 3 or a total of 44 can land exactly on the line. The bet is then a push: the
stake comes back, and the bet neither wins nor loses. The books' prices leave that out, so
the fair chance taken from them is the chance to win if the bet is not a push. The push
takes its share from both sides.

The chance of a push is the share of past games that landed on the line, among the games
whose closing line was nearest to it, from nflverse's results. A favourite of 3 wins by
exactly 3 far more often than one of 6 does, so games closed at other lines say little.
Each estimate rests on at least `MIN_GAMES` games: every game closed at the line itself,
and the games closed a little either side of it when those are too few. A line with
fewer games near it, such as a spread of 17, takes in games whose closing line was
further off, and its chance is the rougher for it; each chance says how far out it went.
"""

import math
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Protocol

from sportstools.odds.models import SPREADS, TOTALS
from sportstools.odds.the_odds_api import NFL
from sportstools.projections.nflverse import NflverseError
from sportstools.sleeper.cache import Cache

# The first season the chances are taken from. From 2015 the extra point has been kicked
# from 15 yards out instead of 2, and more teams go for two points, which changed how often
# a game ends by 7, by 3 and by other margins. Seasons before it would weigh an older game.
FIRST_SEASON = 2015

# The fewest past games a chance rests on. With 400, a chance of 5% is known to within
# about 2 points either way, which moves an edge of 2% by less than a twentieth of
# itself: a push scales the edge, so the error in its chance matters little.
MIN_GAMES = 400

# How long the results are kept before nflverse is read again. A week adds about 16 games
# to some 3,000, which changes no chance by much.
RESULTS_MAX_AGE = 24 * 60 * 60

# The month a season starts in. Before it the season named for the year has not begun.
SEASON_START_MONTH = 9

# The nflverse schedule columns read: the score and the closing lines.
COLUMNS = ("season", "home_score", "away_score", "spread_line", "total_line")

# The cached shape. A change to what is kept changes the number.
_CACHE_VERSION = 1


@dataclass(frozen=True)
class PastGame:
    """One finished game's closing lines and its result, from the home team's side."""

    season: int
    # The points the home team was favoured by at the close: negative for an underdog.
    # None when nflverse has no line for the game.
    spread: float | None
    # The home team's points less the away team's.
    margin: int
    # The total points line at the close, or None.
    total: float | None
    # The points both teams scored.
    points: int


@dataclass(frozen=True)
class PushChance:
    """The chance a line is a push, and the past games it is taken from."""

    probability: float
    # How many past games it rests on.
    games: int
    # The furthest those games' closing lines were from the line, in points: 0 when every
    # one of them closed at the line itself.
    reach: float
    # The seasons the games were played in.
    first_season: int
    last_season: int


class PushLookup(Protocol):
    """Where the chance of a push on a line comes from: see `LazyPushes`."""

    def chance(self, sport: str, market: str, point: float | None) -> PushChance | None:
        """The chance a line is a push, or None when it is not known."""


def whole(point: float | None) -> bool:
    """Whether a line is a whole number of points, which a result can land on."""
    return point is not None and math.isfinite(point) and point == round(point)


def measured(sport: str, market: str, point: float | None) -> bool:
    """Whether a line is one whose chance of a push is taken from past results: a whole-number
    NFL spread or total. `market` is the main one an alternate line belongs to."""
    return sport == NFL and market in {SPREADS, TOTALS} and whole(point)


class PushChances:
    """The chance of a push on any whole-number NFL spread or total, from past results."""

    def __init__(self, games: Iterable[PastGame], *, min_games: int = MIN_GAMES) -> None:
        if min_games < 1:
            raise ValueError(f"a chance rests on at least one game, not {min_games!r}")
        self.games = tuple(games)
        self.min_games = min_games

    def spread(self, point: float) -> PushChance | None:
        """The chance a spread of `point`, for either side, is a push.

        The team giving the points must win by exactly that many: a favourite of 3 by 3.
        Either side of the line pushes on the same result, so the sign does not matter. A
        spread of 0 pushes on a tie. None when the line is not a whole number, or no past
        game has the lines to tell.
        """
        if not whole(point):
            return None
        handicap = abs(round(point))
        found: list[tuple[float, bool, int]] = []
        for game in self.games:
            if game.spread is None:
                continue
            if handicap == 0:
                found.append((abs(game.spread), game.margin == 0, game.season))
            elif game.spread != 0:
                # The favourite's winning margin: negative when the underdog won.
                favourite = game.margin if game.spread > 0 else -game.margin
                found.append((abs(abs(game.spread) - handicap), favourite == handicap, game.season))
        return self._nearest(found)

    def total(self, point: float) -> PushChance | None:
        """The chance a total of `point`, over or under, is a push: the points land on it.

        None when the line is not a whole number, or no past game has the lines to tell.
        """
        if not whole(point):
            return None
        line = round(point)
        found = [
            (abs(game.total - line), game.points == line, game.season)
            for game in self.games
            if game.total is not None
        ]
        return self._nearest(found)

    def chance(self, sport: str, market: str, point: float | None) -> PushChance | None:
        """The chance a line is a push, for the NFL's spreads and totals. None otherwise."""
        if sport != NFL or point is None:
            return None
        if market == SPREADS:
            return self.spread(point)
        if market == TOTALS:
            return self.total(point)
        return None

    def _nearest(self, found: list[tuple[float, bool, int]]) -> PushChance | None:
        """The share that landed, among the games whose closing line was nearest.

        The nearest `min_games` are taken, and every other game as near as the last of
        them, so that two games closed at the same line are never split.
        """
        if not found:
            return None
        found.sort(key=lambda item: item[0])
        cut = found[min(self.min_games, len(found)) - 1][0]
        kept = [item for item in found if item[0] <= cut]
        seasons = [season for _, _, season in kept]
        return PushChance(
            sum(landed for _, landed, _ in kept) / len(kept),
            len(kept),
            cut,
            min(seasons),
            max(seasons),
        )


def season_of(today: date) -> int:
    """The NFL season being played on `today`, or the last one between seasons."""
    return today.year if today.month >= SEASON_START_MONTH else today.year - 1


def past_games(rows: Iterable[dict[str, object]]) -> list[PastGame]:
    """The finished games in nflverse's schedule rows. A game with no score is left out."""
    games = []
    for row in rows:
        home, away = row.get("home_score"), row.get("away_score")
        season = row.get("season")
        if not isinstance(home, int | float) or not isinstance(away, int | float):
            continue
        if not isinstance(season, int | float):
            continue
        spread, total = row.get("spread_line"), row.get("total_line")
        games.append(
            PastGame(
                int(season),
                float(spread) if isinstance(spread, int | float) else None,
                int(home) - int(away),
                float(total) if isinstance(total, int | float) else None,
                int(home) + int(away),
            )
        )
    return games


def _to_json(games: Sequence[PastGame]) -> list[list[object]]:
    return [[game.season, game.spread, game.margin, game.total, game.points] for game in games]


def _from_json(data: object) -> list[PastGame] | None:
    """The cached games, or None when the cache holds something else."""
    if not isinstance(data, dict) or data.get("version") != _CACHE_VERSION:
        return None
    try:
        return [PastGame(*fields) for fields in data["games"]]
    except KeyError, TypeError:
        return None


def load_push_chances(
    cache_dir: Path,
    cache: Cache,
    today: date,
    *,
    first: int = FIRST_SEASON,
) -> PushChances:
    """Download, or read from the cache, the results the push chances are taken from.

    Every game nflverse has a score for, from `first` to the season being played on
    `today`, the playoffs included. Raises NflverseError if the download fails or cannot be
    read.
    """
    last = season_of(today)
    key = f"nflverse-pushes:{first}-{last}"
    cached = _from_json(cache.get(key, RESULTS_MAX_AGE))
    if cached is not None:
        return PushChances(cached)
    # Imported here because polars is slow to load and a cached read does not need it.
    import nflreadpy  # noqa: PLC0415
    from nflreadpy.config import update_config  # noqa: PLC0415

    update_config(cache_mode="filesystem", cache_dir=cache_dir)
    try:
        schedules = nflreadpy.load_schedules(list(range(first, last + 1))).select(COLUMNS)
    except (OSError, ValueError) as error:
        # nflreadpy raises ConnectionError for a failed download and ValueError for a
        # file it cannot read or a season nflverse does not have.
        raise NflverseError(f"Could not load nflverse's results: {error}") from error
    games = past_games(schedules.iter_rows(named=True))
    cache.set(key, {"version": _CACHE_VERSION, "games": _to_json(games)})
    return PushChances(games)


class LazyPushes:
    """The push chances, read from nflverse only once a line that can push is found.

    Many runs of the smart bets and the promotions find no whole-number spread or total, and
    need no read. A read that fails is kept as `error`, and every line is then left without a
    chance. Each line's chance is kept once worked out, since that sorts every past game and
    the promotions ask for the same lines again and again.
    """

    def __init__(self, load: Callable[[], PushChances]) -> None:
        self._load = load
        self._chances: PushChances | None = None
        self._found: dict[tuple[str, float], PushChance | None] = {}
        # Why the results could not be read, once a read has failed.
        self.error: str | None = None

    @property
    def counted(self) -> bool:
        """Whether any line asked for so far was given a chance."""
        return any(found is not None for found in self._found.values())

    def chance(self, sport: str, market: str, point: float | None) -> PushChance | None:
        if point is None or not measured(sport, market, point):
            return None
        # Both sides of a spread push on the same result.
        line = (market, abs(point))
        if line not in self._found:
            self._found[line] = self._read(sport, market, point)
        return self._found[line]

    def _read(self, sport: str, market: str, point: float) -> PushChance | None:
        if self._chances is None and self.error is None:
            try:
                self._chances = self._load()
            except NflverseError as error:
                self.error = str(error)
        if self._chances is None:
            return None
        return self._chances.chance(sport, market, point)
