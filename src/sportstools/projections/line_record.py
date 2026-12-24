"""The record of week 1's betting lines, kept in the data directory (#75).

In week 1 a player the projections have no game of, such as a rookie, is projected from the
lines on his game: see `lines.py`. The lines are The Odds API's player props, read one game
at a time when the owner asks, and kept here in one file a season,
`week-one-lines-<season>.json`, in the data directory, outside the repository. Nothing here
reads them from the provider, and nothing in the tool yet writes the file.

Every read is kept, in order: when it was made, the markets asked for and returned, the
books that answered, what it cost, each book's prices with the time it last changed them,
and the injury status of each matched player at that read. Which Sleeper player each line
names is kept beside them, by the name the books give him. The prices used are each
market's latest read before the game's kickoff that returned it, so a read made once the
game is on, which may hold prices made during it, is never used. The season's credits are
added up from every read, so neither is kept twice. Every priced player is kept, so the
conversion can be checked after week 1.

The prices are the provider's: its terms allow keeping them and showing them to the owner,
not passing them on. The file holds no API key and is never committed; every record in the
tests is made up.

Reading is tolerant. A missing file means no lines. One that cannot be read, is of another
version or does not hold a record means no lines and a warning, so a bad file never stops a
page, a command or the digest.
"""

import json
import logging
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Literal, Self

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, ValidationError, model_validator

logger = logging.getLogger(__name__)

# The record's layout. A file with another was written by another version of the tool.
RECORD_VERSION = 1

FILE_NAME = "week-one-lines-{season}.json"

Text = Annotated[str, Field(min_length=1)]
Price = Annotated[float, Field(gt=1, allow_inf_nan=False)]
Point = Annotated[float, Field(allow_inf_nan=False)]


def record_path(data_dir: Path, season: int) -> Path:
    """Where the record of a season's week-1 lines is kept."""
    return data_dir / FILE_NAME.format(season=season)


class _Kept(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Outcome(_Kept):
    """One side of a player's line, as the provider gave it."""

    # "Over", "Under", "Yes" or "No".
    name: Text
    # The player, as the book names him.
    description: Text
    # Decimal odds.
    price: Price
    point: Point | None = None


class BookMarket(_Kept):
    """One book's prices in one market, as one read returned them."""

    book: Text
    market: Text
    # When the book last changed them, as the provider says.
    last_update: AwareDatetime
    outcomes: tuple[Outcome, ...]


class Read(_Kept):
    """One read of a game's lines."""

    at: AwareDatetime
    asked: tuple[Text, ...]
    returned: tuple[Text, ...] = ()
    # The books that answered.
    books: tuple[Text, ...] = ()
    credits: int = Field(ge=0)
    # Whether `credits` is the provider's own count, and not the most the read could cost.
    exact: bool
    # Whether the provider had no such game.
    not_listed: bool = False
    prices: tuple[BookMarket, ...] = ()
    # Each matched player's injury status at the read, by Sleeper id: None for no status.
    statuses: dict[Text, str | None] = Field(default_factory=dict)

    @property
    def nothing_posted(self) -> bool:
        """Whether the books had posted none of the markets asked for, which costs nothing."""
        return not self.not_listed and not self.returned

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        if not set(self.returned) <= set(self.asked):
            raise ValueError("a read returned a market it did not ask for")
        if any(found.market not in self.returned for found in self.prices):
            raise ValueError("a read holds prices of a market it did not return")
        if any(found.book not in self.books for found in self.prices):
            raise ValueError("a read holds prices of a book that did not answer")
        return self


class Match(_Kept):
    """The Sleeper player a line names."""

    player_id: Text
    # His position and team at Sleeper when he was matched.
    position: Text
    team: Text
    # How he was matched: by the name the books give him.
    how: Literal["name"] = "name"


class Game(_Kept):
    """One of week 1's games, and every read of its lines."""

    event_id: Text
    home: Text
    away: Text
    kickoff: AwareDatetime
    reads: tuple[Read, ...] = ()
    # The player each line names, by the books' name for him, as the latest run left them.
    matches: dict[Text, Match] = Field(default_factory=dict)
    # The books' names that matched no player, and those that matched more than one.
    unmatched: tuple[Text, ...] = ()
    ambiguous: tuple[Text, ...] = ()

    def before_kickoff(self) -> tuple[Read, ...]:
        """The reads made before the game kicked off. A read at or after kickoff may hold
        prices made during the game, so none of its prices is used."""
        return tuple(read for read in self.reads if read.at < self.kickoff)

    def latest(self, market: str) -> Read | None:
        """The latest read before kickoff that returned the market. None when none did."""
        found = [(read.at, order, read) for order, read in enumerate(self.before_kickoff())]
        returned = [entry for entry in found if market in entry[2].returned]
        return max(returned, key=lambda entry: entry[:2])[2] if returned else None

    def prices_used(self) -> dict[str, tuple[Read, tuple[BookMarket, ...]]]:
        """Each market's prices, from its latest read before kickoff that returned it, by
        market: the last lines read before the game."""
        used = {}
        reads = self.before_kickoff()
        for market in dict.fromkeys(market for read in reads for market in read.returned):
            read = self.latest(market)
            if read is not None:
                used[market] = (
                    read,
                    tuple(found for found in read.prices if found.market == market),
                )
        return used


@dataclass(frozen=True)
class Credits:
    """The credits spent on a season's week-1 lines."""

    spent: int
    # Whether every read's figure was the provider's own, and not the most it could cost.
    exact: bool


class LinesRecord(_Kept):
    """A season's week-1 lines, and every read of them."""

    version: Literal[1]
    season: int
    # The markets and books read.
    markets: tuple[Text, ...]
    books: tuple[Text, ...]
    games: tuple[Game, ...] = ()

    def credits(self) -> Credits:
        """What the season's reads cost, added up."""
        reads = [read for game in self.games for read in game.reads]
        return Credits(sum(read.credits for read in reads), all(read.exact for read in reads))


def _first_error(error: ValidationError) -> str:
    """The first thing wrong with a record, by where it is, without the values in it."""
    first = error.errors(include_url=False, include_input=False)[0]
    where = ".".join(str(part) for part in first["loc"])
    return f"{where}: {first['msg']}" if where else str(first["msg"])


def load_record(path: Path) -> LinesRecord | None:
    """The record kept at `path`. None when there is none, or it cannot be used."""
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return None
    except (OSError, UnicodeDecodeError) as error:
        logger.warning("Could not read the week-1 lines in %s, so none are used: %s", path, error)
        return None
    try:
        data = json.loads(text)
    except ValueError:
        logger.warning("The week-1 lines in %s are not JSON, so none are used", path)
        return None
    version = data.get("version") if isinstance(data, Mapping) else None
    if version != RECORD_VERSION:
        logger.warning(
            "The week-1 lines in %s are of a version this tool does not read (%r), so none are "
            "used",
            path,
            version,
        )
        return None
    try:
        return LinesRecord.model_validate(data)
    except ValidationError as error:
        logger.warning(
            "The week-1 lines in %s are not a record of them, so none are used: %s",
            path,
            _first_error(error),
        )
        return None


# What says a file has changed: its time of change in nanoseconds, its size and its file id.
# A file written again and put in place of the old one is a new file with a new id, so the
# id catches a rewrite that kept the time and the size, which Windows can do.
Stamp = tuple[int, int, int]


class LinesReader:
    """The record kept at a path, read again only when the file changes.

    Each read swaps in a whole record, so a page never sees half of one.
    """

    def __init__(self, path: Path) -> None:
        self.path = path
        self._kept: tuple[Stamp, LinesRecord | None] | None = None

    def read(self) -> tuple[Stamp | None, LinesRecord | None]:
        """The file's stamp and its record. None for either when there is no file, and a None
        record for a file that cannot be used."""
        try:
            found = self.path.stat()
        except FileNotFoundError:
            self._kept = None
            return None, None
        except OSError as error:
            logger.warning("Could not look at the week-1 lines in %s: %s", self.path, error)
            self._kept = None
            return None, None
        stamp = (found.st_mtime_ns, found.st_size, found.st_ino)
        kept = self._kept
        if kept is not None and kept[0] == stamp:
            return kept
        record = load_record(self.path)
        self._kept = (stamp, record)
        return stamp, record
