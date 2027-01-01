"""The markets offered in Pennsylvania at each of the owner's books, as the owner lists them.

The owner bets in Pennsylvania, so only promotions and markets offered there are to be
considered. No odds provider says which state a price is offered in, and each book's list
of events and wagers is approved by the Pennsylvania Gaming Control Board without being
published. So the list is kept by hand, in `pa-markets.toml` at the top of the repository,
and the betting tools check every recommendation against it: a bet in a market that is
not on it, at that book and for that sport, is left out and named. The owner confirms each
market in the book's app. One may be listed before that, and its note then says it is not
yet confirmed; the tool reads no note, so it treats both alike.

The list describes what Pennsylvania offers, not the owner's accounts, so it is committed.
"""

import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from sportstools.odds.models import OwnerBook

# What the reports call the list.
LIST_NAME = "your Pennsylvania markets list"

Name = Annotated[str, Field(min_length=1)]


class MarketsListError(Exception):
    """The Pennsylvania markets list is missing, or something in it cannot be used."""


class _Entry(BaseModel):
    """Markets offered for one sport at one or more of the owner's books."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    books: tuple[OwnerBook, ...]
    # The Odds API's name for the sport, such as "americanfootball_nfl".
    sport: Name
    # The Odds API's names for the markets, such as "h2h" or "player_points".
    markets: tuple[Name, ...]
    # How the entry was confirmed, and when. The tool does not read it.
    note: str = ""

    @field_validator("books", "markets")
    @classmethod
    def _named_once(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        if not value:
            raise ValueError("name at least one")
        if any(not name.strip() for name in value):
            raise ValueError("a name is empty")
        if len(set(value)) != len(value):
            raise ValueError("a name is given twice")
        return value

    @field_validator("sport")
    @classmethod
    def _sport(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("a sport needs a name, as The Odds API spells it")
        return value


class _File(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    market: tuple[_Entry, ...] = ()


@dataclass(frozen=True)
class PaMarkets:
    """Each market on the list, as a book, a sport and a market."""

    entries: frozenset[tuple[str, str, str]]

    def offers(self, book: str, sport: str, market: str) -> bool:
        """Whether the list has the market at the book for the sport."""
        return (book, sport, market) in self.entries

    def unlisted(
        self, book: str, sports: tuple[str, ...], markets: tuple[str, ...]
    ) -> list[tuple[str, str]]:
        """Each sport and market, of those given, that the list does not have at the book."""
        return [
            (sport, market)
            for sport in sports
            for market in markets
            if not self.offers(book, sport, market)
        ]


def parse_pa_markets(text: str) -> PaMarkets:
    """The list in the text of a markets file."""
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as error:
        raise MarketsListError(
            f"the Pennsylvania markets list is not valid TOML: {error}"
        ) from None
    try:
        found = _File.model_validate(data)
    except ValidationError as error:
        raise MarketsListError(_problems(error)) from None
    return PaMarkets(
        frozenset(
            (book, entry.sport, market)
            for entry in found.market
            for book in entry.books
            for market in entry.markets
        )
    )


def load_pa_markets(path: Path) -> PaMarkets:
    """The list in a file. A missing file is an error: nothing is checked without it."""
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        raise MarketsListError(
            f"there is no Pennsylvania markets list at {path}. It comes with the repository "
            "as pa-markets.toml: run the command from the repository's folder, or set "
            "SPORTSTOOLS_MARKETS_FILE."
        ) from None
    except (OSError, UnicodeDecodeError) as error:
        raise MarketsListError(
            f"the Pennsylvania markets list at {path} could not be read ({type(error).__name__})"
        ) from None
    return parse_pa_markets(text)


def _problems(error: ValidationError) -> str:
    """Each problem with the file, naming the entry and the setting at fault."""
    lines = []
    for issue in error.errors():
        location = list(issue["loc"])
        where = "the Pennsylvania markets list"
        if len(location) > 1 and location[0] == "market" and isinstance(location[1], int):
            where = f"entry {location[1] + 1}"
            location = location[2:]
        setting = ".".join(str(part) for part in location)
        message = issue["msg"].removeprefix("Value error, ")
        lines.append(f"{where}: {setting + ': ' if setting else ''}{message}")
    return "the Pennsylvania markets list has problems:\n  " + "\n  ".join(lines)
