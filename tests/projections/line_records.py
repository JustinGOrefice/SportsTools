"""Made-up records of week 1's betting lines, as `projections/line_record.py` keeps them.

Every game, player, book name, price and time here is invented. None is a provider's answer.
"""

from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from pathlib import Path

from sportstools.projections.line_record import (
    BookMarket,
    Game,
    LinesRecord,
    Match,
    Outcome,
    Read,
    record_path,
)
from sportstools.projections.lines import MARKETS

SEASON = 2027
KICKOFF = datetime(2027, 9, 12, 17, tzinfo=UTC)
READ = datetime(2027, 9, 8, 14, tzinfo=UTC)
LATER = READ + timedelta(days=2)


def over_under(
    description: str, point: float, over: float = 1.91, under: float = 1.91
) -> tuple[Outcome, ...]:
    return (
        Outcome(name="Over", description=description, price=over, point=point),
        Outcome(name="Under", description=description, price=under, point=point),
    )


def yes(description: str, price: float, no: float | None = None) -> tuple[Outcome, ...]:
    found = [Outcome(name="Yes", description=description, price=price)]
    if no is not None:
        found.append(Outcome(name="No", description=description, price=no))
    return tuple(found)


def priced(
    book: str, market: str, *outcomes: tuple[Outcome, ...], updated: datetime = READ
) -> BookMarket:
    """One book's prices in one market."""
    return BookMarket(
        book=book,
        market=market,
        last_update=updated,
        outcomes=tuple(outcome for found in outcomes for outcome in found),
    )


def read(
    *prices: BookMarket,
    at: datetime = READ,
    credits: int | None = None,
    exact: bool = True,
    statuses: Mapping[str, str | None] | None = None,
) -> Read:
    """A read that asked for every market and returned those it holds prices of."""
    returned = tuple(dict.fromkeys(found.market for found in prices))
    return Read(
        at=at,
        asked=MARKETS,
        returned=returned,
        books=tuple(dict.fromkeys(found.book for found in prices)),
        credits=len(returned) if credits is None else credits,
        exact=exact,
        prices=prices,
        statuses=dict(statuses or {}),
    )


def match(player_id: str, position: str, team: str) -> Match:
    return Match(player_id=player_id, position=position, team=team)


def game(
    home: str,
    away: str,
    *reads: Read,
    matches: Mapping[str, Match] | None = None,
    event_id: str = "e1",
    kickoff: datetime = KICKOFF,
) -> Game:
    return Game(
        event_id=event_id,
        home=home,
        away=away,
        kickoff=kickoff,
        reads=reads,
        matches=dict(matches or {}),
    )


def record(*games: Game, season: int = SEASON) -> LinesRecord:
    return LinesRecord(
        version=1, season=season, markets=MARKETS, books=("fanduel", "draftkings"), games=games
    )


def write(data_dir: Path, kept: LinesRecord, season: int = SEASON) -> Path:
    """Keep the record where the season's is kept, as the command will."""
    path = record_path(data_dir, season)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(kept.model_dump_json(indent=2), encoding="utf-8")
    return path
