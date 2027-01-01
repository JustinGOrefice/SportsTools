"""Odds as the rest of the tool sees them, whichever provider they came from.

Prices are decimal odds. Books and markets are named by short keys, such as `fanduel` and
`spreads`, and each provider's adapter maps its own names onto them.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Final, Literal, Protocol, runtime_checkable

# The books the owner has accounts at whose prices are read. Bets are only ever found at
# these; any other book is read for its prices alone. The promotions file and the
# Pennsylvania markets list take no other. The web app's Add a promotion form has the same
# list, as BOOKS in web/src/forms.tsx.
OwnerBook = Literal["fanduel", "draftkings", "betmgm"]
FANDUEL: Final = "fanduel"
DRAFTKINGS: Final = "draftkings"
BETMGM: Final = "betmgm"
OWNER_BOOKS: tuple[OwnerBook, ...] = (FANDUEL, DRAFTKINGS, BETMGM)
# The books the bet log takes: those, and any other the owner bets at. No prices are read at
# the others, as the odds provider has Fanatics' on its paid plans alone, so no bet is found
# there and a bet there gets no closing price. A price that the owner types in can be checked
# at any of them (`smart_bets/typed_price.py`). `CONSENSUS_BOOKS` still asks for
# them, for the fair chance alone. A book taken out of here makes a log with a bet at it
# unreadable. The web app's forms for a bet have it as LOG_BOOKS.
LogBook = Literal[OwnerBook, "fanatics"]
FANATICS: Final = "fanatics"
LOG_BOOKS: tuple[LogBook, ...] = (*OWNER_BOOKS, FANATICS)
# How the reports name them.
BOOK_NAMES: dict[str, str] = {
    FANDUEL: "FanDuel",
    DRAFTKINGS: "DraftKings",
    BETMGM: "BetMGM",
    FANATICS: "Fanatics",
}


def owner_books(joined: Literal["and", "or"]) -> str:
    """The owner's books in a sentence: "FanDuel, DraftKings and BetMGM", or with "or"."""
    return _in_a_sentence(OWNER_BOOKS, joined)


def log_books(joined: Literal["and", "or"]) -> str:
    """The books the bet log takes, in a sentence, as `owner_books` has the owner's."""
    return _in_a_sentence(LOG_BOOKS, joined)


def _in_a_sentence(books: Sequence[str], joined: str) -> str:
    *names, last = (BOOK_NAMES[book] for book in books)
    return f"{', '.join(names)} {joined} {last}"


# The markets a provider returns for every game of a sport in one call.
MONEYLINE = "h2h"
SPREADS = "spreads"
TOTALS = "totals"
FEATURED_MARKETS = frozenset({MONEYLINE, SPREADS, TOTALS})
# A game's spread and total at other numbers than the main line, such as a team -10.5 or
# over 52.5. The Odds API reads them one game at a time, as it reads a player prop.
ALTERNATE_SPREADS = "alternate_spreads"
ALTERNATE_TOTALS = "alternate_totals"
# A futures market: who wins a competition, such as a league's title or a tournament,
# bet on before it is played. The Odds API lists each competition as a sport of its own,
# such as "americanfootball_nfl_super_bowl_winner", with one event and this one market.
OUTRIGHTS = "outrights"
# The markets a provider returns for every event of a sport in one call.
SPORT_WIDE_MARKETS = FEATURED_MARKETS | {OUTRIGHTS}


class OddsError(Exception):
    """The odds provider could not be reached, or answered with something unusable."""


class OddsKeyError(OddsError):
    """The provider's API key is missing, or the provider did not accept it."""


class OddsQuotaError(OddsError):
    """The provider's quota is used up."""


class OddsNotFoundError(OddsError):
    """The provider has no such sport or event."""


class OddsNotKeptError(OddsError):
    """No answer kept from the provider holds these prices, and none is to be fetched."""


@dataclass(frozen=True)
class Outcome:
    """One side of a market, and its price."""

    # A team, "Over" or "Under", or "Yes" or "No".
    name: str
    price: float
    # The line: the handicap for a spread, or the threshold for a total or a player prop.
    point: float | None = None
    # The player a prop is about.
    description: str | None = None


@dataclass(frozen=True)
class Market:
    """One book's prices for one kind of bet on an event."""

    key: str
    # When the provider last saw these prices at the book.
    updated: datetime
    outcomes: tuple[Outcome, ...]

    def age(self, now: datetime) -> timedelta:
        """How old the prices are. Show it wherever a price is shown."""
        return max(now - self.updated, timedelta(0))


@dataclass(frozen=True)
class BookOdds:
    """One book's markets for an event."""

    book: str
    title: str
    markets: tuple[Market, ...]

    def market(self, key: str) -> Market | None:
        return next((market for market in self.markets if market.key == key), None)


@dataclass(frozen=True)
class Event:
    """A game, with the prices each book offers on it."""

    event_id: str
    sport: str
    kickoff: datetime
    home_team: str | None
    away_team: str | None
    # When this was read from the provider. A cached answer keeps its first time.
    fetched_at: datetime
    books: tuple[BookOdds, ...] = ()
    # The provider's name for the sport or the competition, such as "NFL Super Bowl
    # Winner". A futures event has no teams, so this is what names it.
    title: str | None = None

    def book(self, key: str) -> BookOdds | None:
        return next((book for book in self.books if book.book == key), None)

    def started(self, now: datetime) -> bool:
        """Whether the game has kicked off, after which its prices are in-play prices."""
        return self.kickoff <= now


@dataclass(frozen=True)
class Competition:
    """A sport or a competition the provider lists, and whether it has futures."""

    # The provider's key, as a promotion names it in `sport`.
    key: str
    title: str
    # The sport it is part of, such as "American Football".
    group: str
    # Whether its prices are futures: who wins it, rather than single games.
    has_outrights: bool
    # Whether it is in season, so that its prices can be read.
    active: bool


@dataclass(frozen=True)
class Usage:
    """How much of a provider's quota is left, as it last reported."""

    remaining: int | None
    used: int | None
    # What the last call cost.
    last_cost: int | None
    as_of: datetime


@runtime_checkable
class ListsCompetitions(Protocol):
    """A provider that lists its sports and competitions, for free."""

    def competitions(self) -> list[Competition]:
        """Every sport and competition in season, futures among them."""


class OddsSource(Protocol):
    """A provider of odds. The Odds API is the first; the rest of the tool sees only this."""

    def events(self, sport: str) -> list[Event]:
        """The sport's upcoming and in-play games, without prices."""

    def odds(self, sport: str, markets: Sequence[str], books: Sequence[str]) -> list[Event]:
        """Every event of the sport, with the sport-wide `markets` at each of the `books`:
        the featured markets for games, and outrights for a competition's futures."""

    def event_odds(
        self, sport: str, event_id: str, markets: Sequence[str], books: Sequence[str]
    ) -> Event:
        """One game with any `markets`, player props included, at each of the `books`."""

    def usage(self) -> Usage | None:
        """The quota left, if the provider has reported one."""
