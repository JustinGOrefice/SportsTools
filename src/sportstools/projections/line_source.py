"""Week 1's projections, with the players the projections leave out filled from betting lines.

In week 1 of a season the projections have no game of a rookie, or of a player back from a
season out, so they leave him out. `LineFilled` wraps the configured source and, for week 1
of a season whose record of lines is in the data directory (`line_record.py`), adds a
projection from those lines (`lines.py`) for each such player the books priced. Every other
player's projection is the configured source's, unchanged, as the plan the owner approved
says.

It only reads the record. It never builds an odds client, needs no key and makes no call,
so no page, command or digest can spend credits through it. Without a record it changes
nothing. Neither these projections nor their spreads have been checked on past seasons.
"""

from collections.abc import Collection, Mapping
from dataclasses import dataclass, field, replace
from datetime import datetime
from pathlib import Path

from sportstools.projections.base import ProjectionSource, StatProjection
from sportstools.projections.baseline import position_averages
from sportstools.projections.line_record import (
    Game,
    LinesReader,
    LinesRecord,
    Match,
    Stamp,
    record_path,
)
from sportstools.projections.lines import (
    ANYTIME_TD,
    KICKING_POINTS,
    BookLine,
    Converted,
    MarketLines,
    PlayerLines,
    Side,
    convert,
    kickers_readable,
    usable_exponents,
    yes_only_exponents,
)
from sportstools.projections.models import Dataset
from sportstools.projections.nflverse import POSITION_NAMES
from sportstools.projections.sources import SourceFactory

# The only week projected from the lines.
WEEK = 1

# Sleeper's status for a player who may or may not play, compared without case.
QUESTIONABLE = "questionable"


@dataclass(frozen=True)
class Filled:
    """A player's projection from his lines, before his week-1 opponent is set."""

    projection: StatProjection
    # The team he was matched on, and the two teams of the game the lines priced.
    team: str
    teams: frozenset[str]


@dataclass(frozen=True)
class Conversions:
    """What a record of lines gives: each matched player's projection, by Sleeper id, and why
    the others' lines give none."""

    players: Mapping[str, Filled] = field(default_factory=dict)
    refused: Mapping[str, str] = field(default_factory=dict)
    # When each read whose prices are used was made, and the games they are of.
    read_at: tuple[datetime, ...] = ()
    games: frozenset[frozenset[str]] = frozenset()


NOTHING = Conversions()


def _book_lines(game: Game) -> dict[str, dict[str, MarketLines]]:
    """Every priced name's lines in each market, from the prices used, by the books' name for
    him and by market. Each market's read found him questionable when it listed him so."""
    found: dict[str, dict[str, dict[str, list[Side]]]] = {}
    updated: dict[tuple[str, str], datetime] = {}
    reads = game.prices_used()
    for market, (_, prices) in reads.items():
        for book in prices:
            updated[(market, book.book)] = book.last_update
            for outcome in book.outcomes:
                sides = found.setdefault(outcome.description, {}).setdefault(market, {})
                sides.setdefault(book.book, []).append(
                    Side(outcome.name, outcome.price, outcome.point)
                )
    lines: dict[str, dict[str, MarketLines]] = {}
    for description, markets in found.items():
        match = game.matches.get(description)
        for market, books in markets.items():
            read = reads[market][0]
            status = read.statuses.get(match.player_id) if match is not None else None
            lines.setdefault(description, {})[market] = MarketLines(
                read.at,
                tuple(
                    BookLine(book, tuple(sides), updated[(market, book)])
                    for book, sides in books.items()
                ),
                questionable=(status or "").casefold() == QUESTIONABLE,
            )
    return lines


def _matched(
    game: Game, lines: Mapping[str, Mapping[str, MarketLines]]
) -> list[tuple[PlayerLines, Match]]:
    """Each matched player's lines, the books' names for him put together, and his match."""
    players: dict[str, dict[str, MarketLines]] = {}
    matches: dict[str, Match] = {}
    for description, markets in lines.items():
        match = game.matches.get(description)
        if match is None:
            continue
        matches.setdefault(match.player_id, match)
        kept = players.setdefault(match.player_id, {})
        for market, found in markets.items():
            joined = found
            if market in kept:
                joined = replace(found, books=(*kept[market].books, *found.books))
            kept[market] = joined
    return [
        (PlayerLines(player_id, matches[player_id].position, markets), matches[player_id])
        for player_id, markets in players.items()
    ]


def conversions(record: LinesRecord, averages: Mapping[str, Mapping[str, float]]) -> Conversions:
    """The projection each matched player's lines in the record give, and why the others'
    give none.

    The Yes-only touchdown exponents are fitted over every priced name in the record, and
    the kicking lines are checked over every kicker it prices.
    """
    by_game = [(game, _book_lines(game)) for game in record.games]
    every = [markets for _, lines in by_game for markets in lines.values()]
    exponents = usable_exponents(
        yes_only_exponents(markets[ANYTIME_TD].books for markets in every if ANYTIME_TD in markets)
    )
    kickers = kickers_readable(
        PlayerLines(name, "K", {KICKING_POINTS: markets[KICKING_POINTS]})
        for _, lines in by_game
        for name, markets in lines.items()
        if KICKING_POINTS in markets
    )
    players: dict[str, Filled] = {}
    refused: dict[str, str] = {}
    for game, lines in by_game:
        for found, match in _matched(game, lines):
            if found.player_id in players or found.player_id in refused:
                continue
            result = convert(found, averages, exponents, kickers=kickers)
            if not isinstance(result, Converted):
                refused[found.player_id] = result.reason
                continue
            projection = StatProjection(
                player_id=found.player_id,
                position=POSITION_NAMES.get(found.position, found.position),
                stats=result.stats,
                games=0,
                lines=result.basis,
            )
            players[found.player_id] = Filled(
                projection, match.team, frozenset((game.home, game.away))
            )
    used = [game.prices_used() for game in record.games]
    return Conversions(
        players,
        refused,
        tuple(sorted({read.at for prices in used for read, _ in prices.values()})),
        frozenset(
            frozenset((game.home, game.away))
            for game, prices in zip(record.games, used, strict=True)
            if prices
        ),
    )


class LineFilled:
    """`inner`'s projections, with week 1 filled from the record of its lines.

    It is a `ProjectionSource`. Only week 1 of a season whose record is in `data_dir` is
    filled, only when `teams` is given, and only for the players `inner` leaves out. A
    player is projected from his lines only while his team is the one he was matched on: one
    who has moved, or has no team, gets nothing, and one left out of `teams` keeps the team
    he was read on. Without `teams`, as when the spreads are measured on past weeks, it
    passes `inner`'s projections on as they are, so no projection from lines is ever in the
    spreads' own samples. The record is read again when its file changes, so a new read
    shows without building the source again.
    """

    def __init__(self, inner: ProjectionSource, dataset: Dataset, data_dir: Path) -> None:
        self.inner = inner
        self.dataset = dataset
        self.data_dir = data_dir
        self._readers: dict[int, LinesReader] = {}
        self._kept: dict[int, tuple[Stamp, Conversions]] = {}
        self._averages: dict[int, dict[str, dict[str, float]]] = {}

    @property
    def spread_scale(self) -> float:
        return self.inner.spread_scale

    def project_week(
        self,
        season: int,
        week: int,
        teams: Mapping[str, str | None] | None = None,
        absent: Collection[str] | None = None,
    ) -> Mapping[str, StatProjection]:
        """`inner`'s projections, with those from the lines added in week 1: see the class."""
        projections = self.inner.project_week(season, week, teams, absent=absent)
        if week != WEEK or teams is None:
            return projections
        added = {}
        for player_id, found in self.conversions(season).players.items():
            if player_id in projections:
                continue
            if player_id in teams and teams[player_id] != found.team:
                continue
            game = self.dataset.schedule.game_for(season, WEEK, found.team)
            if game is None or frozenset((game.home, game.away)) != found.teams:
                continue
            added[player_id] = replace(found.projection, opponent=game.opponent_of(found.team))
        return {**projections, **added} if added else projections

    def project_average(self, season: int, week: int) -> Mapping[str, StatProjection]:
        """`inner`'s: a line covers one game, and says nothing of a player's rate."""
        return self.inner.project_average(season, week)

    def conversions(self, season: int) -> Conversions:
        """What the season's record of week-1 lines gives, worked out again only when its file
        changes. Nothing without a record that can be used."""
        reader = self._readers.setdefault(season, LinesReader(record_path(self.data_dir, season)))
        stamp, record = reader.read()
        if stamp is None or record is None or record.season != season:
            self._kept.pop(season, None)
            return NOTHING
        kept = self._kept.get(season)
        if kept is not None and kept[0] == stamp:
            return kept[1]
        if season not in self._averages:
            self._averages[season] = position_averages(self.dataset, season, WEEK)
        found = conversions(record, self._averages[season])
        self._kept[season] = (stamp, found)
        return found


def with_week_one_lines(
    source: ProjectionSource, dataset: Dataset, data_dir: Path | None
) -> ProjectionSource:
    """`source`, with week 1 filled from the record of its lines in `data_dir`. `source` as it
    is with no data directory."""
    return source if data_dir is None else LineFilled(source, dataset, data_dir)


def lines_factory(factory: SourceFactory, data_dir: Path | None) -> SourceFactory:
    """What builds `factory`'s source with week 1 filled from the lines in `data_dir`, for
    the data it is given. `factory` itself with no data directory."""
    if data_dir is None:
        return factory
    folder = data_dir

    def build(dataset: Dataset) -> ProjectionSource:
        return LineFilled(factory(dataset), dataset, folder)

    return build


def underlying(source: ProjectionSource) -> ProjectionSource:
    """The source of the projections, without the lines that fill week 1."""
    while isinstance(source, LineFilled):
        source = source.inner
    return source


@dataclass(frozen=True)
class LineSummary:
    """What the lines filling a season's week 1 rest on, for the notes."""

    # When each read whose prices are used was made, oldest first.
    read_at: tuple[datetime, ...]
    # How many of week 1's games the prices used are of, and how many week 1 has.
    games_read: int
    games: int


def line_summary(source: ProjectionSource, season: int) -> LineSummary | None:
    """When the lines filling `season`'s week 1 were read, and for how many of its games.
    None when no lines fill it."""
    if not isinstance(source, LineFilled):
        return None
    found = source.conversions(season)
    if not found.players:
        return None
    schedule = {
        frozenset((game.home, game.away))
        for game in source.dataset.schedule.games
        if game.season == season and game.week == WEEK
    }
    return LineSummary(found.read_at, len(found.games & schedule), len(schedule))
