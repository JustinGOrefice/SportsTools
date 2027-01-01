"""A bet's own checks, in plain words, for a bet typed in.

A bet is typed in at the command line or on the Bets page, which name its values
differently: `--boost-cap` there, "Boost cap, in dollars" here. So a refusal says which
value cannot be used in words that fit both, and names no option or box: "The stake is a
number of dollars, more than 0." The bet log's reader names its columns instead, since
its answer is read beside the file.
"""

from collections.abc import Iterable
from dataclasses import dataclass

from pydantic_core import ErrorDetails

from sportstools.bets.models import CAP_WITHOUT_BOOST, MAX_BOOST
from sportstools.odds.models import owner_books


@dataclass(frozen=True)
class Value:
    """One of a bet's values in plain words: what it is, and what it can be."""

    # What a bet without it is missing, such as "stake".
    noun: str
    # What it can be, for a value given that cannot be used. None for words, which can be
    # anything but empty.
    rule: str | None = None


_PICK = Value("pick")
_LEGS = Value("number of legs", "A parlay has a whole number of legs, 2 or more.")

# A bet's values, by the bet's names and by the request's where they differ, such as pick
# for selection. The request's legs is the bet's leg_count: the bet's own legs, the ones
# matched to a game, are never typed in. A value not here is named as it was given.
VALUES = {
    "book": Value("book", f"The book is {owner_books('or')}."),
    "sport": Value("sport"),
    "game": Value("game"),
    "event": Value("game"),
    "market": Value("market"),
    "pick": _PICK,
    "selection": _PICK,
    "player": Value("player's name"),
    "point": Value("line", "The line is a number, such as -6.5 or 44.5."),
    "legs": _LEGS,
    "leg_count": _LEGS,
    "odds": Value("odds", "The odds are a number, such as -110 or +150."),
    "boost": Value(
        "profit boost", f"A profit boost is a percentage, more than 0 and at most {MAX_BOOST:g}."
    ),
    "boost_cap": Value("boost cap", "A boost cap is a number of dollars, more than 0."),
    "stake": Value("stake", "The stake is a number of dollars, more than 0."),
    "result": Value("result", "A bet ends as won, lost, push, void or cash out."),
    "payout": Value("payout", "What the book paid back is a number of dollars, 0 or more."),
}

# The checks of the bet as a whole whose own words name the log's columns, by their kind.
WHOLE = {CAP_WITHOUT_BOOST: "A boost cap needs a profit boost."}

# A value left out, or given as nothing: words with none in them.
_MISSING = frozenset({"missing", "string_too_short"})


def problem(field: str, issue: ErrorDetails) -> str:
    """One thing wrong with a bet's values, in a sentence that names no option or box.

    `field` is the value's name, as the bet or the request has it, or "" for the bet as a
    whole. A check with words of its own, such as that American odds are at least +100,
    keeps them.
    """
    if issue["type"] in WHOLE:
        return WHOLE[issue["type"]]
    message = issue["msg"].removeprefix("Value error, ")
    value = VALUES.get(field)
    if value is None or issue["type"] == "extra_forbidden":
        # A value without words of its own, or one the bet or the request does not take.
        return f"{field}: {message}" if field else _sentence(message)
    if issue["type"] in _MISSING or issue["input"] is None or value.rule is None:
        return f"The bet needs its {value.noun}."
    if issue["type"] == "value_error":
        return _sentence(message)
    return value.rule


def cannot_save(issues: Iterable[ErrorDetails], *, skip: int = 0) -> str:
    """Why a bet cannot be saved, one problem to a line, for an error the checks raised.

    `skip` is how many parts of each issue's place say where the value came from, such as
    the request's body, before its name.
    """
    problems = [
        problem(".".join(str(part) for part in issue["loc"][skip:]), issue) for issue in issues
    ]
    return "the bet cannot be saved:\n  " + "\n  ".join(problems)


def _sentence(words: str) -> str:
    """Words as a sentence, with a capital and a full stop."""
    return words[:1].upper() + words[1:] + ("" if words.endswith(".") else ".")
