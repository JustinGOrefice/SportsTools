"""Which team each player is on, and at what position, to pair their props with their game.

A player prop names its player and not their team, so linking it with a team's side needs
the team from elsewhere. Sleeper's player list has both, and it is free to read. A player
is found by name, among the players of the game's two teams only, so two players who
share a name on other teams do not get in each other's way.

Books write one player's name in more than one way too, so what matches a name with another
is here as well.
"""

import re
import unicodedata
from collections import Counter
from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass, replace

from sportstools.odds.models import Event, Outcome
from sportstools.odds.teams import NFL_TEAMS
from sportstools.sleeper.models import Player as SleeperPlayer

# What a name may end in that one source writes and another leaves out.
_SUFFIXES = frozenset({"jr", "sr", "ii", "iii", "iv", "v"})

# What Unicode calls an accent once it is taken off its letter, and a letter that only changes the
# one beside it, as the Hawaiian apostrophe does.
_MARKS = frozenset({"Mn", "Lm"})


def plain_name(name: str) -> str:
    """A name in one case without accents, punctuation or dashes, with any suffix it has.

    "Pat Sample, Jr." and "Pat Sample Jr" are the same, and "Pat Sample" is another.
    """
    # The punctuation goes first, as an accent typed for an apostrophe would leave a space.
    bare = re.sub(r"[^\w\s]", "", name.casefold().replace("-", " "))
    apart = unicodedata.normalize("NFKD", bare)
    # A letter of another alphabet stays, so that two names in it are two.
    plain = "".join(each for each in apart if unicodedata.category(each) not in _MARKS)
    # A few letters with no small form, such as a mathematical J, have become capitals.
    return " ".join(plain.casefold().split())


def name_key(name: str) -> str:
    """A name as both sources can match it: no accents, punctuation, dashes or suffixes.

    "D.J. Moore" and "DJ Moore", or "Kenneth Walker III" and "Kenneth Walker", are each
    the same key.
    """
    words = plain_name(name).split()
    while len(words) > 1 and words[-1] in _SUFFIXES:
        words.pop()
    return " ".join(words)


def same_player(given: str, names: Collection[str]) -> list[str]:
    """Those of `names` that are the name given: the one written just so, or else the same but
    for accents, punctuation and dashes, or else but for a suffix too.

    There is more than one when the suffix is all that tells them apart, as a father and a son,
    and the name given has neither's.
    """
    written = [name for name in names if name.casefold() == given.casefold()]
    plain, key = plain_name(given), name_key(given)
    # A name with no letter that `plain_name` keeps is known by itself alone.
    if written or not plain:
        return written
    return [name for name in names if plain_name(name) == plain] or [
        name for name in names if name_key(name) == key
    ]


def fitting(given: str, names: Collection[str]) -> list[str]:
    """Those of `names` that a name typed in can mean: the `same_player`, or else each whose
    name holds what was typed, as a surname alone is."""
    if same := same_player(given, names):
        return same
    plain, key = plain_name(given), name_key(given)
    if not plain:
        return [name for name in names if given.casefold() in name.casefold()]
    return [name for name in names if plain in plain_name(name)] or [
        name for name in names if key in name_key(name)
    ]


def one_spelling(event: Event, *first: str) -> Event:
    """The game with each player's name written one way at every book: as the first of the books
    `first` to price them has it, or else as the first other book that does.

    Books write a name differently, with a stop after "Jr" or without. A player would otherwise
    be in the running against himself, and his bet valued without the other books' prices. Two
    names at one book that a suffix tells apart are taken for two players, such as a father and
    a son, and then a suffix counts at every book. A stop, an accent or a dash never does, as one
    book can write one player both ways.
    """
    order = {book: place for place, book in enumerate(first)}
    plain: dict[str, str] = {}
    keys: dict[str, str] = {}
    by_plain: dict[str, str] = {}
    by_key: dict[str, str] = {}
    apart: set[str] = set()
    for book in sorted(event.books, key=lambda each: order.get(each.book, len(order))):
        written = {
            outcome.description
            for market in book.markets
            for outcome in market.outcomes
            if outcome.description is not None
        }
        for name in written - keys.keys():
            plain[name] = plain_name(name) or name
            keys[name] = name_key(name) or name
        players = {plain[name]: keys[name] for name in written}
        apart |= {key for key, count in Counter(players.values()).items() if count > 1}
        # In order, so that a book with two spellings gives the same one each time.
        for name in sorted(written):
            by_plain.setdefault(plain[name], name)
            by_key.setdefault(keys[name], name)
    wanted = {
        name: by_plain[plain[name]] if key in apart else by_key[key] for name, key in keys.items()
    }
    changed = {name: one for name, one in wanted.items() if one != name}
    # Most games have nothing to change, and a report goes through every price of each.
    if not changed:
        return event

    def respelled(outcome: Outcome) -> Outcome:
        name = changed.get(outcome.description or "")
        return outcome if name is None else replace(outcome, description=name)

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
