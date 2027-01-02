"""One name, a player's or a team's, written in more than one way.

The books, Sleeper and the owner each write a name in their own way, so what matches one name
with another is here.
"""

import re
import unicodedata
from collections import Counter
from collections.abc import Collection, Mapping
from dataclasses import replace
from functools import lru_cache

from sportstools.odds.models import Event, Outcome

# What a name may end in that one source writes and another leaves out.
_SUFFIXES = frozenset({"jr", "sr", "ii", "iii", "iv", "v"})

# What Unicode calls an accent once it is taken off its letter, and a letter that only changes the
# one beside it, as the Hawaiian apostrophe does.
_MARKS = frozenset({"Mn", "Lm"})

# What is typed for an apostrophe.
_APOSTROPHE = re.compile("['\u2018\u2019\u00b4`]")

# Letters found in names that are no plain letter with an accent to Unicode, and so have none to
# take off, with what each is usually written with instead.
_USUAL = str.maketrans(
    {
        "ø": "o",
        "ł": "l",
        "đ": "d",
        "ð": "d",
        "ħ": "h",
        "ŧ": "t",
        # The Turkish i with no dot.
        "\u0131": "i",
        "æ": "ae",
        "œ": "oe",
        "þ": "th",
    }
)


def _letters(text: str) -> str:
    """Text in one case without its accents, where a letter such as "ø" is the plain one it is
    usually written with."""
    apart = unicodedata.normalize("NFKD", text)
    # A letter of another alphabet stays, so that two names in it are two.
    plain = "".join(each for each in apart if unicodedata.category(each) not in _MARKS)
    # A few letters with no small form, such as a mathematical J, have become capitals. The table
    # comes last, as an "ǿ" is an "ø" only once its accent is off.
    return plain.casefold().translate(_USUAL)


def plain_name(name: str) -> str:
    """A name in one case without accents, punctuation or dashes, with any suffix it has.

    "Pat Sample, Jr." and "Pat Sample Jr" are the same, and "Pat Sample" is another. A letter
    such as "ø" counts as the plain one it is usually written with.
    """
    # The punctuation goes first, as an accent typed for an apostrophe would leave a space.
    # The Catalan "ŀ" is an l and a dot to Unicode, so its dot would come back after that.
    bare = re.sub(r"[^\w\s]", "", name.casefold().replace("-", " ").replace("ŀ", "l"))
    return " ".join(_letters(bare).split())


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


# A report looks for the teams of each promotion in every game of a read, so the same names come
# again and again.
@lru_cache(maxsize=4096)
def _ways(name: str) -> tuple[str, str]:
    """A team's name as `plain_name` has it, and with a space for each stop and such, as
    "D.C. Example" is written "DC Example" and "D C Example". Both are empty for marks alone."""
    return plain_name(name), " ".join(re.findall(r"\w+", _letters(name)))


def closeness(name: str, typed: str) -> int | None:
    """How near a team's name is to what was typed of it: 0 is the nearest. None when the name
    does not hold it.

    What was typed begins where a word of the name does, so "St Sample" is no part of "West
    Sample". One word can also be the end of a longer one, as "Birds" is of "Seabirds". Accents,
    punctuation and dashes do not count. A whole name is nearer than a part, and of two whole names
    or two parts the one written just so is nearer.
    """
    shown, wanted = name.casefold(), typed.casefold()
    if shown == wanted:
        return 0
    # An apostrophe does not part two words, or "Sample's" would be a part of "Sample State".
    joined, apart = given = _ways(_APOSTROPHE.sub("", typed))
    # A mark typed alone is looked for as it is.
    if not (joined and apart):
        return 2 if wanted in shown else None
    ways = _ways(name)
    if not {*given}.isdisjoint(ways):
        return 1
    if re.search(rf"(?<!\w){re.escape(wanted)}", shown):
        return 2
    # Letters with a mark between them are a whole word, so "A&M" begins neither "American" nor
    # "A Michigan".
    ending = "" if joined.split()[-1] == apart.split()[-1] else " "
    if any(f" {each}{ending}" in f" {way} " for each in given for way in ways):
        return 3
    return 4 if wanted.isalnum() and any(f"{joined} " in f"{way} " for way in ways) else None


def name_holds(name: str, typed: str) -> bool:
    """Whether a team's name holds what was typed of it: see `closeness`."""
    return closeness(name, typed) is not None


def closest(typed: str, names: Collection[str]) -> list[str]:
    """Those of `names` that what was typed of a team's name can mean: the nearest to it, by
    `closeness`. There is more than one when it fits them alike."""
    near = {name: closeness(name, typed) for name in names}
    best = min((each for each in near.values() if each is not None), default=None)
    return [] if best is None else [name for name, each in near.items() if each == best]


def begins_a_word(typed: str, name: str) -> bool:
    """Whether what was typed of a player's name begins where a word of it does: at its start, or
    after a space, a dash, a quotation mark or a bracket, as a nickname does.

    "Hall" is no part of "Marshall", nor "Andre" of "De'Andre", nor "J. Sample" of "A.J. Sample",
    as each can be another man. So a stop or an apostrophe begins no word, and a book that leaves
    it out changes nothing.
    """
    return any(f"{before}{typed}" in f" {name}" for before in ' -"(')


def fitting(given: str, names: Collection[str]) -> list[str]:
    """Those of `names` that a name typed in can mean: the `same_player`, or else each in which
    what was typed `begins_a_word`, as a surname alone does."""
    if same := same_player(given, names):
        return same
    plain, key = plain_name(given), name_key(given)
    if not plain:
        return [name for name in names if given.casefold() in name.casefold()]
    return [name for name in names if begins_a_word(plain, plain_name(name))] or [
        name for name in names if begins_a_word(key, name_key(name))
    ]


def _once(outcomes: tuple[Outcome, ...], names: Mapping[str, str]) -> tuple[Outcome, ...]:
    """One book's outcomes in one market, less each that is there already under another spelling
    of the player's name, at the same price. `names` has the one spelling for each that is to
    change.

    A line with a side at two prices stays whole, as nothing says which is right, and no fair
    chance is read from it. So does one that the book has twice under one spelling.
    """
    lines: dict[tuple[str, float | None], list[Outcome]] = {}
    for each in outcomes:
        name = each.description or ""
        lines.setdefault((names.get(name, name), each.point), []).append(each)
    again: set[Outcome] = set()
    for entries in lines.values():
        sides = {each.name: each for each in entries}
        if len(set(entries)) == len(entries) and all(
            each.price == sides[each.name].price for each in entries
        ):
            again |= set(entries) - set(sides.values())
    return tuple(each for each in outcomes if each not in again)


def one_spelling(event: Event, *first: str) -> Event:
    """The game with each player's name written one way at every book: as the first of the books
    `first` to price them has it, or else as the first other book that does.

    Books write a name differently, with a stop after "Jr" or without. A player would otherwise
    be in the running against himself, and his bet valued without the other books' prices. Two
    names at one book that a suffix tells apart are taken for two players, such as a father and
    a son, and then a suffix counts at every book. A stop, an accent or a dash never does, as one
    book can write one player both ways. A line it then has twice in one market is there once,
    where the prices are the same.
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
                    replace(
                        market,
                        outcomes=tuple(respelled(each) for each in _once(market.outcomes, changed)),
                    )
                    for market in book.markets
                ),
            )
            for book in event.books
        ),
    )
