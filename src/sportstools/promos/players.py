"""Which team each player is on, and at what position, to pair their props with their game.

A player prop names its player and not their team, so linking it with a team's side needs
the team from elsewhere. Sleeper's player list has both, and it is free to read. A player
is found by name, among the players of the game's two teams only, so two players who
share a name on other teams do not get in each other's way. A father and a son are told
apart by the suffix in their names.
"""

from collections import Counter
from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass

from sportstools.odds.models import Event
from sportstools.odds.names import name_key, plain_name, same_player
from sportstools.odds.teams import NFL_TEAMS
from sportstools.sleeper.models import Player as SleeperPlayer


@dataclass(frozen=True)
class Placed:
    """A player's team, as The Odds API names it, and their position."""

    team: str
    position: str


class Players:
    """Every player with a team, by name, to place a prop's player in their game."""

    def __init__(self, entries: Iterable[tuple[str, str, str]]) -> None:
        """`entries` holds each player's name, their team's full name and their position."""
        self._by_name: dict[str, list[tuple[str, Placed]]] = {}
        for name, team, position in entries:
            self._by_name.setdefault(name_key(name), []).append((name, Placed(team, position)))

    def find(self, name: str, event: Event, apart: Collection[str]) -> Placed | None:
        """The player of that name on one of the game's two teams, as `same_player` matches
        names.

        A suffix that the list or the prices leave out does not matter, unless the name's key is
        in `apart`, the game's `told_apart`: the one in the list may then be the other player.
        None when no player of that name is on either team, or more than one is.
        """
        teams = {event.home_team, event.away_team}
        key = name_key(name)
        listed = [each for each in self._by_name.get(key, ()) if each[1].team in teams]
        fits = {plain_name(full) for full in same_player(name, [full for full, _ in listed])}
        if key in apart:
            fits &= {plain_name(name)}
        # Two whose names a stop or an accent alone sets apart are both here, as a book may write
        # either one with it or without.
        found = [placed for full, placed in listed if plain_name(full) in fits]
        return found[0] if len(found) == 1 else None


def told_apart(event: Event) -> frozenset[str]:
    """The `name_key` of each name that two players in a game's prices share, as a father and a
    son do.

    The prices are as `one_spelling` leaves them, with one name for each player.
    """
    names = {
        outcome.description
        for book in event.books
        for market in book.markets
        for outcome in market.outcomes
        if outcome.description
    }
    return frozenset(key for key, count in Counter(map(name_key, names)).items() if count > 1)


def from_sleeper(players: Mapping[str, SleeperPlayer]) -> Players:
    """The players in Sleeper's player list that are on an NFL team, with a position."""
    return Players(
        (player.name, NFL_TEAMS[player.team], player.position)
        for player in players.values()
        if player.team is not None and player.team in NFL_TEAMS and player.position
    )
