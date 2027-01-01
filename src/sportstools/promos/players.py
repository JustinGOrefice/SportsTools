"""Which team each player is on, and at what position, to pair their props with their game.

A player prop names its player and not their team, so linking it with a team's side needs
the team from elsewhere. Sleeper's player list has both, and it is free to read. A player
is found by name, among the players of the game's two teams only, so two players who
share a name on other teams do not get in each other's way.
"""

import re
import unicodedata
from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace

from sportstools.odds.models import Event, Outcome
from sportstools.odds.teams import NFL_TEAMS
from sportstools.sleeper.models import Player as SleeperPlayer

# What a name may end in that one source writes and another leaves out.
_SUFFIXES = frozenset({"jr", "sr", "ii", "iii", "iv", "v"})


def name_key(name: str) -> str:
    """A name as both sources can match it: no accents, stops, dashes or suffixes.

    "D.J. Moore" and "DJ Moore", or "Kenneth Walker III" and "Kenneth Walker", are each
    the same key.
    """
    plain = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    # Curly apostrophes are gone with the accents, as neither is plain ASCII.
    words = re.sub(r"[.']", "", plain.casefold()).replace("-", " ").split()
    while len(words) > 1 and words[-1] in _SUFFIXES:
        words.pop()
    return " ".join(words)


def is_part_of(given: str, name: str) -> bool:
    """Whether `given` is a name or a part of it, such as the last name alone."""
    key = name_key(given)
    return bool(key) and key in name_key(name)


def one_spelling(event: Event, first: str) -> Event:
    """The game with each player's name written one way at every book: as the book `first` has
    it, or else as the first book that prices him.

    Books write a name differently, with a stop after "Jr" or without. A player would otherwise
    be in the running against himself, and his bet valued without the other books' prices. Two
    spellings at one book are taken for two players, such as a father and son, and left alone.
    """
    names: dict[str, str] = {}
    apart: set[str] = set()
    for book in sorted(event.books, key=lambda each: each.book != first):
        written = {
            outcome.description
            for market in book.markets
            for outcome in market.outcomes
            if outcome.description is not None
        }
        apart |= {key for key, count in Counter(map(name_key, written)).items() if count > 1}
        for name in written:
            names.setdefault(name_key(name), name)

    def respelled(outcome: Outcome) -> Outcome:
        if outcome.description is None or name_key(outcome.description) in apart:
            return outcome
        return replace(outcome, description=names[name_key(outcome.description)])

    return replace(
        event,
        books=tuple(
            replace(
                book,
                markets=tuple(
                    replace(market, outcomes=tuple(respelled(each) for each in market.outcomes))
                    for market in book.markets
                ),
            )
            for book in event.books
        ),
    )


@dataclass(frozen=True)
class Placed:
    """A player's team, as The Odds API names it, and their position."""

    team: str
    position: str


class Players:
    """Every player with a team, by name, to place a prop's player in their game."""

    def __init__(self, entries: Iterable[tuple[str, str, str]]) -> None:
        """`entries` holds each player's name, their team's full name and their position."""
        self._by_name: dict[str, list[Placed]] = {}
        for name, team, position in entries:
            self._by_name.setdefault(name_key(name), []).append(Placed(team, position))

    def find(self, name: str, event: Event) -> Placed | None:
        """The player of that name on one of the game's two teams.

        None when no player of that name is on either team, or more than one is.
        """
        teams = {event.home_team, event.away_team}
        found = [placed for placed in self._by_name.get(name_key(name), ()) if placed.team in teams]
        return found[0] if len(found) == 1 else None


def from_sleeper(players: Mapping[str, SleeperPlayer]) -> Players:
    """The players in Sleeper's player list that are on an NFL team, with a position."""
    return Players(
        (player.name, NFL_TEAMS[player.team], player.position)
        for player in players.values()
        if player.team is not None and player.team in NFL_TEAMS and player.position
    )
