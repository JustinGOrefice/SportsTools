from collections.abc import Sequence
from datetime import UTC, datetime

import pytest

from sportstools.odds.metered import MeteredSource, Spent
from sportstools.odds.models import Event, OddsNotFoundError, OddsSource, Usage
from sportstools.odds.the_odds_api import NFL, credit_cost

NOW = datetime(2026, 12, 10, 21, 0, tzinfo=UTC)
GAME = Event("game-1", NFL, NOW, "Home Team", "Away Team", NOW, ())
BOOKS = ("fanduel", "draftkings")


class Reported(OddsSource):
    """A made-up source whose usage changes as the next read sets it, or not at all."""

    def __init__(self, costs: Sequence[int | str | None]) -> None:
        # Each read's reported cost: a number, None for none reported, or "kept" for an
        # answer reused from before, which leaves the usage as it was.
        self.costs = list(costs)
        self.last: Usage | None = None

    def events(self, sport: str) -> list[Event]:
        return [GAME]

    def odds(self, sport: str, markets: Sequence[str], books: Sequence[str]) -> list[Event]:
        self._read()
        return [GAME]

    def event_odds(
        self, sport: str, event_id: str, markets: Sequence[str], books: Sequence[str]
    ) -> Event:
        self._read()
        return GAME

    def usage(self) -> Usage | None:
        return self.last

    def _read(self) -> None:
        cost = self.costs.pop(0)
        if cost != "kept":
            self.last = Usage(400, 100, None if cost is None else int(cost), NOW)


def test_what_the_provider_reports_is_added_up_and_a_kept_answer_costs_nothing() -> None:
    metered = MeteredSource(Reported([3, "kept", 2]))

    assert metered.events(NFL) == [GAME]
    metered.odds(NFL, ["h2h", "spreads", "totals"], BOOKS)
    metered.odds(NFL, ["h2h", "spreads", "totals"], BOOKS)
    metered.event_odds(NFL, "game-1", ["player_pass_yds", "player_rush_yds"], BOOKS)

    assert metered.spent == Spent(5, exact=True, asked=True)
    assert metered.usage() is not None


def test_a_read_whose_cost_is_not_reported_counts_at_the_most_it_could_cost() -> None:
    markets = ["player_pass_yds", "player_rush_yds"]
    most = credit_cost(markets, BOOKS)

    unreported = MeteredSource(Reported([None]))
    unreported.event_odds(NFL, "game-1", markets, BOOKS)
    assert unreported.spent == Spent(most, exact=False, asked=True)

    # A source with no usage at all says nothing either, not even whether it was kept.
    silent = MeteredSource(Reported(["kept"]))
    silent.odds(NFL, markets, BOOKS)
    assert silent.spent == Spent(most, exact=False)


def test_a_read_that_cost_nothing_is_told_from_a_kept_answer() -> None:
    """The provider charges nothing for markets that no book has."""
    spent = []
    for cost in (0, "kept"):
        source = Reported([cost])
        source.last = Usage(400, 100, 1, NOW)
        metered = MeteredSource(source)
        metered.odds(NFL, ["h2h"], BOOKS)
        spent.append(metered.spent)

    assert spent == [Spent(0, asked=True), Spent(0)]


def test_a_run_that_asked_for_no_price_is_told_from_one_that_reused_them() -> None:
    metered = MeteredSource(Reported([]))

    metered.events(NFL)

    assert metered.spent == Spent(0, read=False)


class NoSuchGame(Reported):
    """A made-up source that no longer has any one game."""

    def event_odds(
        self, sport: str, event_id: str, markets: Sequence[str], books: Sequence[str]
    ) -> Event:
        self._read()
        raise OddsNotFoundError("The made-up provider has nothing here")


@pytest.mark.parametrize(("cost", "credits"), [(0, 0), (1, 1), ("kept", 0)])
def test_a_game_the_provider_no_longer_has_is_counted_at_what_it_says_it_cost(
    cost: int | str, credits: int
) -> None:
    source = NoSuchGame([cost])
    source.last = Usage(400, 100, 1, NOW)
    metered = MeteredSource(source)

    with pytest.raises(OddsNotFoundError):
        metered.event_odds(NFL, "game-1", ["player_pass_yds"], BOOKS)

    # No price was reused, so the report does not say that every one was.
    assert metered.spent == Spent(credits, asked=True)
