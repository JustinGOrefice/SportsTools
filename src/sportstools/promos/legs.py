"""A leg: one outcome at one book, with its fair chance.

It is the unit the optimizer and the same-game parlays both work in, kept apart from both
so that neither has to import the other to name it.
"""

from dataclasses import dataclass
from datetime import datetime

from sportstools.odds.consensus import FairChance
from sportstools.odds.models import Event, Outcome
from sportstools.smart_bets.pushes import PushChance, whole


@dataclass(frozen=True)
class Leg:
    """One outcome at one book, with its price and its fair chance."""

    event: Event
    book: str
    market: str
    outcome: Outcome
    # When the provider last saw the price at the book.
    updated: datetime
    # The chance it wins if it is not a push: the books' prices leave a push out.
    chance: FairChance
    # The chance it is a push, when its line can be one and the chance is known.
    push: PushChance | None = None

    @property
    def price(self) -> float:
        return self.outcome.price

    @property
    def probability(self) -> float:
        return self.chance.probability

    @property
    def fair_return(self) -> float:
        """What a dollar staked returns on average: 1 at a fair price, less at most.

        A push is left out, as the same-game parlays leave it: see `return_with_push`.
        """
        return self.probability * self.price

    @property
    def can_push(self) -> bool:
        """Whether the line is a whole number, which the result can land on."""
        return whole(self.outcome.point)

    @property
    def push_chance(self) -> float:
        """The chance of a push, or 0 when it cannot be one or the chance is not known."""
        return 0.0 if self.push is None else self.push.probability

    @property
    def win_chance(self) -> float:
        """The chance it wins, with the chance of a push taken out."""
        return self.probability * (1.0 - self.push_chance)

    @property
    def lose_chance(self) -> float:
        return (1.0 - self.probability) * (1.0 - self.push_chance)

    @property
    def return_with_push(self) -> float:
        """What a dollar staked returns on average when a push returns the dollar."""
        return self.win_chance * self.price + self.push_chance
