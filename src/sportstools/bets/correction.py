"""What correcting a bet in the log changes: one of its details typed wrong, such as its
odds, its stake or its pick.

A closing price is read for one side, at one line, at one book. A bet corrected to another
of those was never that bet, so the price read for it goes: kept, it would set the bet
against a price it was not offered. It can be read again until the game kicks off. A bet's
odds, stake, boost, time placed and note are not part of what the price was read for, so
correcting one keeps it.
"""

from collections.abc import Callable
from datetime import datetime

from sportstools.bets.models import Bet
from sportstools.odds.consensus import family
from sportstools.odds.models import BOOK_NAMES, SPREADS
from sportstools.promos.report import money, when

# What a closing price read for a bet, or for a parlay's leg, is kept in.
_NO_CLOSE: dict[str, object] = {
    "closing_odds": None,
    "closing_point": None,
    "closing_fair": None,
    "closing_seen": None,
}


def has_close(bet: Bet) -> bool:
    """Whether a closing price was read for the bet, or for any leg of a parlay."""
    return bet.closing_odds is not None or any(leg.closing_odds is not None for leg in bet.legs)


def same_side(bet: Bet, changed: Bet) -> bool:
    """Whether the two are on one side, at one line, at one book, however each is typed: what
    a closing price is read for. A parlay's price is made of its legs', each on a side of its
    own, so only its book counts."""
    if bet.book != changed.book:
        return False
    return bet.is_parlay or _side(bet) == _side(changed)


def without_stale_close(bet: Bet, changed: Bet) -> Bet:
    """`changed`, which `bet` is corrected to, without a closing price read for another side,
    line or book than its own."""
    if same_side(bet, changed) or not has_close(changed):
        return changed
    legs = tuple(leg.model_copy(update=_NO_CLOSE) for leg in changed.legs)
    return changed.model_copy(update={**_NO_CLOSE, "legs": legs})


def differences(bet: Bet, changed: Bet, now: datetime) -> list[str]:
    """Each detail the correction changed, as it is now and as it was: "Odds: +150, in place
    of -110."."""
    lines = []
    for name, words in _DETAILS:
        before, after = words(bet, now), words(changed, now)
        if before != after:
            lines.append(f"{name}: {after or 'none'}, in place of {before or 'none'}.")
    return lines


def _side(bet: Bet) -> tuple[str, float | None, str]:
    return (bet.selection.casefold(), bet.point, (bet.player or "").casefold())


def _line(bet: Bet) -> str:
    """A bet's line, with its sign for a spread."""
    if bet.point is None:
        return ""
    return f"{bet.point:+g}" if family(bet.market) == SPREADS else f"{bet.point:g}"


def _seconds(moment: datetime, now: datetime) -> str:
    """When a bet was placed, with its seconds when it has any: a correction of the seconds
    alone would otherwise read as none."""
    text = when(moment, now.tzinfo, now)
    return f"{text} ({moment.astimezone(now.tzinfo):%H:%M:%S})" if moment.second else text


# A bet's details, by the names the owner knows them by, and how each reads. "" is none.
_DETAILS: tuple[tuple[str, Callable[[Bet, datetime], str]], ...] = (
    ("Book", lambda bet, _: BOOK_NAMES.get(bet.book, bet.book)),
    ("Pick", lambda bet, _: bet.selection),
    ("Player", lambda bet, _: bet.player or ""),
    ("Line", lambda bet, _: _line(bet)),
    ("Odds", lambda bet, _: f"{bet.odds:+g}"),
    ("Stake", lambda bet, _: money(bet.stake)),
    ("Bonus bet", lambda bet, _: "yes" if bet.bonus_bet else "no"),
    ("Profit boost", lambda bet, _: "" if bet.boost is None else f"{bet.boost:g}%"),
    ("Boost cap", lambda bet, _: "" if bet.boost_cap is None else money(bet.boost_cap)),
    ("Placed", lambda bet, now: _seconds(bet.placed, now)),
    # A note of more than one line, as from a spreadsheet's cell, is said on one.
    ("Note", lambda bet, _: " / ".join(bet.notes.splitlines())),
)
