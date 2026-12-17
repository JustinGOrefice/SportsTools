"""A leg: one outcome at one book, with its fair chance.

It is the unit the optimizer and the same-game parlays both work in, kept apart from both
so that neither has to import the other to name it.
"""

from dataclasses import dataclass
from datetime import datetime

from sportstools.odds.consensus import FairChance
from sportstools.odds.models import Event, Outcome


@dataclass(frozen=True)
class Leg:
    """One outcome at one book, with its price and its fair chance."""

    event: Event
    book: str
    market: str
    outcome: Outcome
    # When the provider last saw the price at the book.
    updated: datetime
    chance: FairChance

    @property
    def price(self) -> float:
        return self.outcome.price

    @property
    def probability(self) -> float:
        return self.chance.probability

    @property
    def fair_return(self) -> float:
        """What a dollar staked returns on average: 1 at a fair price, less at most."""
        return self.probability * self.price
