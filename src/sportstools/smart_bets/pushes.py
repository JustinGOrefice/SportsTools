"""The chance that a bet on a whole-number NFL spread or total ends as a push.

A spread of 3 or a total of 44 can land exactly on the line. The bet is then a push: the
stake comes back, and the bet neither wins nor loses. The books' prices leave that out, so
the fair chance taken from them is the chance to win if the bet is not a push. The push
takes its share from both sides.

The chance of a push is the share of past games that ended on it, among the games whose
closing line was nearest, from nflverse's results. A favourite of 3 wins by exactly 3 far
more often than one of 6 does, so games closed at other lines say little.

A spread goes by its game's own spread, and not only by its own number, since a book offers
alternate lines far from it. Of the games whose closing spread was nearest to this game's,
the chance is the share that ended with the winning margin that makes this line a push: the
favourite's when it is the favourite that must win, and the underdog's when it is the
underdog. That was measured on held-out seasons, in `scripts/alternate_pushes.py`. Where a
game's own spread is not known, the line's own number stands in for it. A total goes by its
own number, whatever its game's own total is.

Each estimate rests on at least `MIN_GAMES` games: every game closed at the number they are
chosen by, which for a spread is its game's own and not the line's, and the games closed a
little either side of it when those are too few. A number with fewer games near it, such as a
spread of 17, takes in games whose closing line was further off, and a chance taken from them
is the rougher for it; each chance says how far out it went.
"""

import math
from collections import Counter
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Protocol

from sportstools.odds.consensus import FairChance, Selection, family, own_spread
from sportstools.odds.models import SPREADS, TOTALS, Event, Outcome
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
    # The furthest those games' closing lines were from the number they were chosen by, in
    # points: `spread` where it is given, and otherwise the line's own number. 0 when every one
    # of them closed at that number itself.
    reach: float
    # The seasons the games were played in.
    first_season: int
    last_season: int
    # For a spread that is not its game's own: the points the favourite gives in the game's own,
    # which the games counted closed nearest to. None for any other line, where the games are
    # those that closed nearest to the line's own number.
    spread: float | None = None
    # What that favourite wins by when the line is a push: negative when the underdog must win,
    # and 0 for a tie. Where `spread` is 0 there is no favourite, either team can win by it, and
    # `probability` is half the share of the games that ended so.
    favourite_by: int | None = None


class PushLookup(Protocol):
    """Where the chance of a push on a line comes from: see `LazyPushes`."""

    def chance(
        self, sport: str, market: str, point: float | None, own: float | None = None
    ) -> PushChance | None:
        """The chance a line is a push, or None when it is not known.

        `own` is the bet's own team's points in the game's own spread, negative when it is the
        favourite, for a line that is a spread. None when that is not known.
        """


def whole(point: float | None) -> bool:
    """Whether a line is a whole number of points, which a result can land on."""
    return point is not None and math.isfinite(point) and point == round(point)


def measured(sport: str, market: str, point: float | None) -> bool:
    """Whether a line is one whose chance of a push is taken from past results: a whole-number
    NFL spread or total. `market` is the main one an alternate line belongs to."""
    return sport == NFL and market in {SPREADS, TOTALS} and whole(point)


def _favourite_by(point: float, own: float) -> int:
    """What the game's favourite wins by when a spread of `point` is a push, for the team whose
    points in the game's own spread are `own`.

    That team must win by exactly the points it gives, and it is the favourite when `own` is
    negative. Both sides of a line get the same answer. With no favourite, when `own` is 0, it
    is what either team wins by.
    """
    if own == 0:
        return abs(round(point))
    return round(-point if own < 0 else point)


@dataclass(frozen=True)
class _Nearest:
    """The past games closed nearest to a line, by how they ended."""

    games: int
    # The furthest their closing lines were from it.
    reach: float
    first_season: int
    last_season: int
    # How many of them ended each way: by a winning margin, or by the points both teams scored.
    ends: Counter[int]


class PushChances:
    """The chance of a push on any whole-number NFL spread or total, from past results."""

    def __init__(self, games: Iterable[PastGame], *, min_games: int = MIN_GAMES) -> None:
        if min_games < 1:
            raise ValueError(f"a chance rests on at least one game, not {min_games!r}")
        self.games = tuple(games)
        self.min_games = min_games
        # The games nearest to each game's own spread asked for so far, by its size. Choosing
        # them sorts every past game, and a game's alternate lines all go by the same ones.
        self._by_spread: dict[float, _Nearest | None] = {}

    def spread(self, point: float, own: float | None = None) -> PushChance | None:
        """The chance a spread of `point` is a push, for the team whose points in the game's own
        spread are `own`.

        The team giving the points must win by exactly that many: a favourite of 3 by 3. Both
        sides of a line push on the same result, so they get the same chance. A spread of 0
        pushes on a tie. The games counted are those whose closing spread was nearest to the
        game's own. Without `own` they are those nearest to the line's own number, with the
        team giving the points as the favourite. None when the line is not a whole number, or
        no past game has the lines to tell.
        """
        if not whole(point):
            return None
        own = point if own is None else own
        gives, margin = abs(own), _favourite_by(point, own)
        if gives not in self._by_spread:
            self._by_spread[gives] = self._nearest(self._margins(gives))
        near = self._by_spread[gives]
        if near is None:
            return None
        share = near.ends[margin] / near.games
        if margin == gives:
            # The line is the game's own spread, or stands in for it.
            return PushChance(share, near.games, near.reach, near.first_season, near.last_season)
        if gives == 0:
            # Either team is as likely to be the one that wins by it, and the line is a push
            # for one of them. A tie is the case above.
            share /= 2
        return PushChance(
            share,
            near.games,
            near.reach,
            near.first_season,
            near.last_season,
            spread=gives,
            favourite_by=margin,
        )

    def total(self, point: float) -> PushChance | None:
        """The chance a total of `point`, over or under, is a push: the points land on it.

        None when the line is not a whole number, or no past game has the lines to tell.
        """
        if not whole(point):
            return None
        near = self._nearest(
            [
                (abs(game.total - point), game.points, game.season)
                for game in self.games
                if game.total is not None
            ]
        )
        if near is None:
            return None
        share = near.ends[round(point)] / near.games
        return PushChance(share, near.games, near.reach, near.first_season, near.last_season)

    def chance(
        self, sport: str, market: str, point: float | None, own: float | None = None
    ) -> PushChance | None:
        """The chance a line is a push, for the NFL's spreads and totals. None otherwise."""
        if sport != NFL or point is None:
            return None
        if market == SPREADS:
            return self.spread(point, own)
        if market == TOTALS:
            return self.total(point)
        return None

    def _margins(self, gives: float) -> list[tuple[float, int, int]]:
        """How far each past game's closing spread was from a favourite giving `gives` points,
        its favourite's winning margin, negative when the underdog won, and its season.

        A game with no favourite says nothing about a favourite's margin and is left out. For
        a game with none itself, every past game counts, by its winner's margin.
        """
        if gives == 0:
            return [
                (abs(game.spread), abs(game.margin), game.season)
                for game in self.games
                if game.spread is not None
            ]
        return [
            (
                abs(abs(game.spread) - gives),
                game.margin if game.spread > 0 else -game.margin,
                game.season,
            )
            for game in self.games
            if game.spread
        ]

    def _nearest(self, found: list[tuple[float, int, int]]) -> _Nearest | None:
        """How the games whose closing line was nearest ended. Each is given as how far its
        line was, how it ended and its season.

        The nearest `min_games` are taken, and every other game as near as the last of
        them, so that two games closed at the same line are never split.
        """
        if not found:
            return None
        found.sort(key=lambda item: item[0])
        cut = found[min(self.min_games, len(found)) - 1][0]
        kept = [item for item in found if item[0] <= cut]
        seasons = [season for _, _, season in kept]
        return _Nearest(
            len(kept), cut, min(seasons), max(seasons), Counter(ended for _, ended, _ in kept)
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
    chance. Each line's chance is kept once worked out, since that can sort every past game and
    the promotions ask for the same lines again and again.
    """

    def __init__(self, load: Callable[[], PushChances]) -> None:
        self._load = load
        self._chances: PushChances | None = None
        self._found: dict[tuple[str, float, float], PushChance | None] = {}
        # Why the results could not be read, once a read has failed.
        self.error: str | None = None

    @property
    def counted(self) -> bool:
        """Whether any line asked for so far was given a chance."""
        return any(found is not None for found in self._found.values())

    def chance(
        self, sport: str, market: str, point: float | None, own: float | None = None
    ) -> PushChance | None:
        if point is None or not measured(sport, market, point):
            return None
        line = (market, point, 0.0)
        if market == SPREADS:
            # Both sides of a spread push on the same result, and so are one line.
            by = point if own is None else own
            line = (market, _favourite_by(point, by), abs(by))
        if line not in self._found:
            self._found[line] = self._read(sport, market, point, own)
        return self._found[line]

    def _read(self, sport: str, market: str, point: float, own: float | None) -> PushChance | None:
        if self._chances is None and self.error is None:
            try:
                self._chances = self._load()
            except NflverseError as error:
                self.error = str(error)
        if self._chances is None:
            return None
        return self._chances.chance(sport, market, point, own)


class GamePushes:
    """The chance of a push on each line of the games being looked at, by each game's own spread.

    That spread is worked out once for each game, from the prices already read and `chances`,
    their consensus from `fair_chances`. Every spread of a game goes by it, main or alternate
    and whichever book's, so a line has one chance wherever it is offered.
    """

    def __init__(self, pushes: PushLookup, chances: Mapping[Selection, FairChance]) -> None:
        self._pushes = pushes
        self._chances = chances
        # Each game's own spread, for its home team, by the provider's id for the game.
        self._own: dict[str, float | None] = {}

    def chance(self, event: Event, market: str, outcome: Outcome) -> PushChance | None:
        """The chance a line is a push. One in an alternate market lands as the main market's
        does."""
        main = family(market)
        own = self._own_points(event, outcome.name) if main == SPREADS else None
        return self._pushes.chance(event.sport, main, outcome.point, own)

    def _own_points(self, event: Event, team: str) -> float | None:
        """A team's points in its game's own spread, or None when the prices cannot tell."""
        if event.event_id not in self._own:
            self._own[event.event_id] = own_spread(event, self._chances)
        home = self._own[event.event_id]
        if home is None or team not in {event.home_team, event.away_team}:
            return None
        return home if team == event.home_team else -home
