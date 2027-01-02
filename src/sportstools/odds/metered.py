"""An odds source that counts the credits its reads use.

The Odds API reports what each call cost in a response header, which the client keeps as
`Usage.last_cost`. An answer reused from the cache costs nothing and leaves the usage as
it was. A call whose cost is not reported is counted at the most it could have cost.
"""

from collections.abc import Sequence
from dataclasses import dataclass

from sportstools.odds.models import Event, OddsNotFoundError, OddsSource, Usage
from sportstools.odds.the_odds_api import NFL, credit_cost


@dataclass(frozen=True)
class Spent:
    """The credits a run's reads used."""

    credits: int
    # True when every read's cost was reported by the provider, or reused at no cost.
    # Otherwise a cost is counted at the most it could have been.
    exact: bool = True
    # Whether a read is known to have reached the provider, or to have found no such game there,
    # so that not every price was reused. One that finds nothing is free.
    asked: bool = False
    # Whether any price was asked for. None is when no listed game is one to read, as when none
    # has the team named.
    read: bool = True


class MeteredSource(OddsSource):
    """Another odds source, with the credits its price reads use added up in `spent`."""

    def __init__(self, source: OddsSource) -> None:
        self._source = source
        self._credits = 0
        self._exact = True
        self._asked = False
        self._read = False

    @property
    def spent(self) -> Spent:
        return Spent(self._credits, self._exact, self._asked, self._read)

    def events(self, sport: str = NFL) -> list[Event]:
        # Listing a sport's games is free.
        return self._source.events(sport)

    def odds(self, sport: str, markets: Sequence[str], books: Sequence[str]) -> list[Event]:
        before = self._source.usage()
        found = self._source.odds(sport, markets, books)
        self._count(before, credit_cost(markets, books))
        return found

    def event_odds(
        self, sport: str, event_id: str, markets: Sequence[str], books: Sequence[str]
    ) -> Event:
        before = self._source.usage()
        try:
            found = self._source.event_odds(sport, event_id, markets, books)
        except OddsNotFoundError:
            self._asked = True
            self._count(before, credit_cost(markets, books))
            raise
        self._count(before, credit_cost(markets, books))
        return found

    def usage(self) -> Usage | None:
        return self._source.usage()

    def _count(self, before: Usage | None, most: int) -> None:
        """Add what the read just made cost: what the provider reported, or else the most."""
        self._read = True
        after = self._source.usage()
        if after is not None and after is not before:
            self._asked = True
        if after is None or (after is not before and after.last_cost is None):
            # Nothing says what the read cost, or whether it was kept from before.
            self._credits += most
            self._exact = False
        elif after is not before and after.last_cost is not None:  # read just now
            self._credits += after.last_cost
