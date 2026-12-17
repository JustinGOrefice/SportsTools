"""Which competitions The Odds API has futures for, and which books price them (#51).

A futures bet is on who wins a competition, such as a league's title or a golf major. The
Odds API lists each competition as a sport of its own, such as
"americanfootball_nfl_super_bowl_winner", with one event and one market, `outrights`. Its
documentation shows the market in the US region and names no book that prices it, so the
owner checks before a promotion depends on it:

- `sportstools futures` lists the competitions in season that have futures. Listing them
  is free.
- `sportstools futures KEY` reads one competition's futures at the books a fair chance is
  averaged over, for the credits `credit_cost` says, and says which books price it and
  which of them price its whole field. It recommends nothing, so it reads the market
  whatever the Pennsylvania markets list says.
"""

import argparse
from collections.abc import Sequence
from datetime import datetime

from sportstools.odds.consensus import CONSENSUS_BOOKS, futures_field
from sportstools.odds.models import (
    BOOK_NAMES,
    OUTRIGHTS,
    OWNER_BOOKS,
    Competition,
    Event,
    ListsCompetitions,
    OddsSource,
    Usage,
)
from sportstools.odds.the_odds_api import credit_cost


def add_futures_command(commands: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    futures = commands.add_parser(
        "futures",
        help="list the competitions The Odds API has futures for, or check which books price one",
    )
    futures.add_argument(
        "competition",
        nargs="?",
        metavar="KEY",
        help="a competition's key, from the list, such as "
        "americanfootball_nfl_super_bowl_winner. Reading it costs a credit. Without one, the "
        "competitions are listed for free",
    )
    futures.add_argument(
        "--refresh",
        action="store_true",
        help="read prices again, which costs credits, instead of reusing recent ones",
    )


def render_competitions(competitions: Sequence[Competition]) -> str:
    """The competitions in season that have futures, by sport."""
    found = sorted(
        (competition for competition in competitions if competition.has_outrights),
        key=lambda competition: (competition.group.casefold(), competition.key),
    )
    if not found:
        return "The Odds API lists no competition with futures in season."
    lines = ["Competitions with futures at The Odds API, in season:"]
    lines += [f"  {item.key}: {item.title} ({item.group or 'no sport given'})" for item in found]
    cost = credit_cost([OUTRIGHTS], CONSENSUS_BOOKS)
    lines += [
        "",
        "Listing them costs nothing. To see which books price one, run "
        f"`sportstools futures KEY`, for {_credits(cost)}.",
        'A promotion names one as its sport, with markets = ["outrights"].',
    ]
    return "\n".join(lines)


def render_books(
    competition: str, events: Sequence[Event], usage: Usage | None, now: datetime
) -> str:
    """Which books price a competition's futures, and which of them price its whole field."""
    if not any(event.books for event in events):
        lines = [f"No book read prices futures on {competition} at the moment."]
    else:
        lines = []
        for event in events:
            lines += _event_lines(event, now)
    owners = ", ".join(BOOK_NAMES[book] for book in OWNER_BOOKS)
    lines += [
        "",
        f"A promotion's fair chance is the consensus of the books that price the whole "
        f"field. A bet is recommended only at {owners}, and only once your Pennsylvania "
        f"markets list has {OUTRIGHTS} for {competition} at that book.",
    ]
    if usage is not None and usage.last_cost is not None:
        left = "" if usage.remaining is None else f", {usage.remaining:,} left this month"
        lines.append(f"The read cost {_credits(usage.last_cost)}{left}.")
    return "\n".join(lines)


def _event_lines(event: Event, now: datetime) -> list[str]:
    field = futures_field(event)
    played = event.kickoff.astimezone(now.tzinfo)
    lines = [
        f"{event.title or event.sport}, played from {played:%a %b} {played.day} {played.year}: "
        f"{len(field)} outcomes in its field"
    ]
    priced = {
        book.book: market for book in event.books if (market := book.market(OUTRIGHTS)) is not None
    }
    order = [*OWNER_BOOKS, *sorted(set(priced) - set(OWNER_BOOKS))]
    for key in order:
        name = BOOK_NAMES.get(key) or _title(event, key)
        market = priced.get(key)
        if market is None:
            lines.append(f"  {name}: no futures price")
            continue
        names = {outcome.name for outcome in market.outcomes}
        whole = (
            "the whole field" if field <= names else f"{len(field - names)} of the field missing"
        )
        lines.append(f"  {name}: {len(names)} outcomes, {whole}")
    return lines


def _title(event: Event, key: str) -> str:
    book = event.book(key)
    return book.title if book is not None else key


def _credits(count: int) -> str:
    return "1 credit" if count == 1 else f"{count} credits"


def run(
    source: OddsSource,
    lister: ListsCompetitions,
    competition: str | None,
    now: datetime,
) -> str:
    """The list of competitions with futures, or one competition's books.

    A competition's events that have started are left out, because their prices are
    in-play prices. Times are shown in `now`'s zone.
    """
    if competition is None:
        return render_competitions(lister.competitions())
    events = [
        event
        for event in source.odds(competition, [OUTRIGHTS], CONSENSUS_BOOKS)
        if not event.started(now)
    ]
    return render_books(competition, events, source.usage(), now)
