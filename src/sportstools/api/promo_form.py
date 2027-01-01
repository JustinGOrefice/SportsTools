"""The Add a promotion form on the Promotions page, and what a refusal of it says.

A promotion is given by its settings, as the promotions file names them, such as
`max_stake`, and its checks (`promos/models.py`) name those settings when they refuse one.
The form has boxes in their place, such as "Stake up to, in dollars", so a promotion
refused there is said again here in words that name the form's boxes, by their labels in
web/src/PromoForm.tsx. A label renamed there is renamed here too:
tests/api/test_promo_form.py fails until it is.
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from pydantic_core import ErrorDetails

from sportstools.odds.models import OUTRIGHTS
from sportstools.promos import models


@dataclass(frozen=True)
class Box:
    """One of the form's boxes: its label, and what it takes."""

    label: str
    # What a value typed in the box can be, said after its label. None for words, which can
    # be anything but empty.
    rule: str | None = None


DOLLARS = "a number of dollars, more than 0"
PERCENT = "a percentage, more than 0"
SHARE = "a percentage, more than 0 and at most 100"
ODDS = "American odds, such as -110 or +150"
LEGS = "a whole number of legs, 2 or more"
DAY = "a day, such as 2026-12-20"

# The box each setting is typed in, by the setting's name in the file.
BOXES = {
    "name": Box("Name"),
    "book": Box("Book", "FanDuel or DraftKings"),
    "kind": Box("Kind", "one of the kinds listed"),
    "expires": Box("Day it expires", DAY),
    "terms": Box("Terms"),
    "sport": Box("Sport keys"),
    "markets": Box("Prop markets"),
    "min_odds": Box("Shortest odds", ODDS),
    "max_odds": Box("Longest odds", ODDS),
    "games": Box("Teams"),
    "kickoff_from": Box("First day of games", DAY),
    "kickoff_to": Box("Last day of games", DAY),
    "amount": Box("Amount, in dollars", DOLLARS),
    "boost": Box("Boost, in percent", PERCENT),
    "max_stake": Box("Stake up to, in dollars", DOLLARS),
    "max_extra": Box("Extra winnings up to, in dollars", DOLLARS),
    "parlays": Box("It also takes a parlay"),
    "parlay_type": Box("Parlays it takes", "any, same-game only or across games only"),
    "sgp_plus": Box("It also takes SGP+ or SGPx"),
    "refund": Box("Refund, in percent", SHARE),
    "refund_as": Box("Refund paid in", "bonus bets or cash"),
    "bonus_bet_value": Box("Bonus bets counted at, in percent", SHARE),
    "wagering": Box("Wagering, in dollars", DOLLARS),
    "playthrough": Box("Playthrough, times the bonus", "a number more than 0"),
    "stake": Box("Qualifying stake, in dollars", DOLLARS),
    "bonus": Box("Bonus bets, in dollars", DOLLARS),
    "reward": Box("Reward"),
    "reward_value": Box("Its worth to you, in dollars", DOLLARS),
    "requires_win": Box("Paid only if the bet wins"),
    "over_several_bets": Box("Wagered over more than one bet"),
    "legs": Box("Legs", LEGS),
    "min_legs": Box("Legs", LEGS),
    "boost_by_legs": Box("Boost for each number of legs, in percent", PERCENT),
    "min_leg_odds": Box("Shortest odds for a leg", ODDS),
    "odds": Box("Boosted odds", ODDS),
    "market": Box("Prop market"),
    "pick": Box("Pick"),
    "point": Box("Line", "a number, such as 29.5"),
    "player": Box("Player"),
    "margin": Box("Lead it needs, in points", "a whole number of points, such as 10"),
    "pool": Box("Bonus bets shared out, in dollars", DOLLARS),
    "entrants": Box("People who enter", "a whole number, 1 or more"),
}

# Where one kind's box for a setting has a label of its own.
KIND_BOXES = {
    ("deposit_match", "amount"): Box("Bonus, in dollars", DOLLARS),
    ("boosted_price", "games"): Box("Team"),
    ("boosted_price", "kickoff_to"): Box("Day of the game", DAY),
    ("king_of_the_court", "kickoff_from"): Box("Day of the games", DAY),
    ("king_of_the_court", "kickoff_to"): Box("Day of the games", DAY),
}

# Settings one kind's form has no box for, though others have: an Early Win is on moneylines
# alone, so its form has no markets to tick, and a King of the Court is on a whole night of the
# NBA, read from one market.
KIND_NO_BOX = frozenset(
    {
        ("early_win", "markets"),
        ("king_of_the_court", "sport"),
        ("king_of_the_court", "markets"),
        ("king_of_the_court", "games"),
    }
)

# Where a promotion on a futures bet has a box of its own: the competition is its sport,
# and the outcomes it may be used on its games.
FUTURES_BOXES = {"sport": Box("Competition"), "games": Box("Outcomes")}

# What a refusal of a promotion as a whole says, by its kind, in words that name the form's
# boxes where the file's checks name its settings.
WHOLE = {
    models.FUTURES_KIND: (
        "Only a profit boost, a bonus bet or a no-sweat bet can be used on a futures bet."
    ),
    models.FUTURES_KICKOFF: (
        "A futures bet has no game to kick off: leave First day of games and Last day of games "
        "empty."
    ),
    models.ODDS_ORDER: "Shortest odds are longer than Longest odds.",
    models.KICKOFF_ORDER: "First day of games is after Last day of games.",
    models.PARLAY_TYPE_ALONE: (
        "Parlays it takes is for a boost that takes parlays: tick It also takes a parlay."
    ),
    models.SGP_PLUS_ALONE: (
        "It also takes SGP+ or SGPx is for a boost that takes parlays: tick It also takes a parlay."
    ),
    models.SGP_PLUS_ACROSS: (
        "An SGP+ or SGPx holds a same-game parlay, which Parlays across games only leaves out: "
        "untick It also takes SGP+ or SGPx, or change Parlays it takes."
    ),
    models.FUTURES_PARLAY: "A futures bet is one outcome: untick It also takes a parlay.",
    models.WAGERING_OR_PLAYTHROUGH: (
        "Fill in how much must be wagered: Playthrough, times the bonus, or Wagering, in dollars."
    ),
    models.REWARD_AND_BONUS: (
        "A reward that is not a bonus bet takes the place of Bonus bets, in dollars: give one "
        "or the other."
    ),
    models.REWARD_VALUE_ALONE: "Fill in Reward, what the worth is for.",
    models.REWARD_WITHOUT_VALUE: (
        "Fill in Its worth to you, in dollars, which can be less than the reward's price."
    ),
    models.REWARD_BONUS_VALUE: (
        "Bonus bets counted at is for bonus bets. A reward that is not one is counted at its "
        "worth to you."
    ),
    models.NO_REWARD: (
        "Fill in what it earns: Bonus bets, in dollars, or a Reward with Its worth to you."
    ),
    models.WIN_AND_SEVERAL: (
        "Paid only if the bet wins is for one qualifying bet, and Wagered over more than one "
        "bet is for several: tick one or the other."
    ),
    models.NO_LEGS_BOOST: "Fill in the boost for one number of legs at least.",
    models.BOOST_BY_LEGS_AND_BOOST: (
        "A boost for each number of legs takes the place of Boost, in percent and Legs: give "
        "one or the other."
    ),
    models.LEGS_AND_MIN_LEGS: "Give Legs once: that many exactly, or that many or more.",
    models.NO_BOOST: "Fill in Boost, in percent and Legs.",
    models.BOOSTED_NO_GAME: "Fill in Team, for the game the boosted price is on.",
    models.BOOSTED_SPORTS: "A boosted price is on one game, so it names one sport.",
    models.BOOSTED_NO_DAY: "Fill in Day of the game, or Day it expires.",
    models.KING_NO_NIGHT: "Fill in Day of the games.",
    models.KING_LONG_NIGHT: "Day of the games is one day: King of the Court is for one night.",
    models.KING_SOME_GAMES: (
        "King of the Court goes to the leader of the whole night, so it names no teams."
    ),
}

# A value left out, or given as nothing: words with none in them.
_MISSING = frozenset({"missing", "string_too_short", "too_short"})
# The kind left out, or one the form does not list.
_NO_KIND = frozenset({"union_tag_not_found", "union_tag_invalid"})


def box(setting: str, kind: str | None, *, futures: bool = False) -> Box | None:
    """The box a setting is typed in, for a promotion of this kind. None for a setting the
    form has no box for."""
    if futures and setting in FUTURES_BOXES:
        return FUTURES_BOXES[setting]
    if (kind or "", setting) in KIND_NO_BOX:
        return None
    return KIND_BOXES.get((kind or "", setting)) or BOXES.get(setting)


def problem(issue: ErrorDetails, settings: Mapping[str, object]) -> str:
    """One thing wrong with a promotion typed in, in a sentence that names the form's box.

    `issue` is placed as `validate_promotion` places it: under the kind it was checked as,
    then the setting and any part of it, or nowhere for the kind itself.
    """
    if issue["type"] in WHOLE:
        return WHOLE[issue["type"]]
    if issue["type"] in _NO_KIND:
        return "Pick the promotion's Kind."
    place = issue["loc"]
    setting = str(place[1]) if len(place) > 1 else ""
    found = box(setting, _kind(settings), futures=_is_futures(settings.get("markets")))
    if found is None or issue["type"] == "extra_forbidden":
        # A value without a box, which the form never sends.
        part = ".".join(str(each) for each in place[1:])
        message = _message(issue)
        return f"{part}: {message}" if part else _sentence(message)
    if setting == "markets" and issue["input"] in ([], ()):
        return "Tick one of the markets at least."
    if setting == "boost_by_legs" and len(place) > 2:  # noqa: PLR2004 - the setting, then its key
        return _in_box(issue, Box(f"The boost for {place[2]} legs", found.rule))
    return _in_box(issue, found)


def _in_box(issue: ErrorDetails, found: Box) -> str:
    """What is wrong with the value typed in one box."""
    if issue["type"] in _MISSING or issue["input"] is None:
        return f"Fill in {found.label}."
    if issue["type"] == "value_error" or found.rule is None:
        return f"{found.label}: {_sentence(_message(issue))}"
    return f"{found.label}: {found.rule}."


def _message(issue: ErrorDetails) -> str:
    return issue["msg"].removeprefix("Value error, ")


def cannot_add(issues: Iterable[ErrorDetails], settings: Mapping[str, object]) -> str:
    """Why a promotion typed in on the form cannot be added, one problem to a line."""
    return "the promotion cannot be added:\n  " + "\n  ".join(
        problem(issue, settings) for issue in issues
    )


def request_problems(issues: Iterable[ErrorDetails]) -> str:
    """Why a request to add a promotion could not be read at all, as when its body is not a
    set of settings."""
    return "the promotion cannot be added:\n  " + "\n  ".join(
        _sentence(_message(issue)) for issue in issues
    )


def _kind(settings: Mapping[str, object]) -> str | None:
    kind = settings.get("kind")
    return kind if isinstance(kind, str) else None


def _is_futures(markets: object) -> bool:
    return markets == OUTRIGHTS or (isinstance(markets, list | tuple) and OUTRIGHTS in markets)


def _sentence(words: str) -> str:
    """Words as a sentence, with a capital and a full stop."""
    return words[:1].upper() + words[1:] + ("" if words.endswith(".") else ".")
