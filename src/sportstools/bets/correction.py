"""What correcting a bet in the log changes: one of its details typed wrong, such as its
odds, its stake or its pick.

A closing price is read for one side at one book. A bet corrected to another side or book
was never that bet, so the price read for it goes: kept, it would set the bet against a
price it was not offered. It can be read again until the game kicks off. An alternate
line's price, a player's too, is read at the bet's own number, and any other prop's at the
line nearest the bet's when a book lists him on more than one, so a line corrected clears
theirs too.

A game's main spread or total keeps its price when its line is corrected, as the owner chose
on 2026-12-23. The book lists one closing line for each side, which is read whatever the
bet's line, and the bet's line is compared with it as the bet now has it
(`closing.line_gain`), so a price the tool read gives what reading it again would. A price
imported without its closing line has none to compare the bet's with, so only the prices
are compared. A bet's odds, stake, boost, time placed and note are not part of what the
price was read for, so correcting one keeps it too.
"""

from collections.abc import Callable
from datetime import datetime

from sportstools.bets.models import Bet, Leg
from sportstools.odds.consensus import family
from sportstools.odds.models import BOOK_NAMES, SPREADS, TOTALS
from sportstools.promos.players import plain_name
from sportstools.promos.report import money, when

# What a closing price read for a bet, or for a parlay's leg, is kept in.
_NO_CLOSE: dict[str, object] = {
    "closing_odds": None,
    "closing_point": None,
    "closing_fair": None,
    "closing_seen": None,
}

# Said wherever a main spread's or total's line is corrected, or could be.
ONE_LINE = "since the book lists one closing line for each side of a main spread or total"


def has_close(bet: Bet) -> bool:
    """Whether a closing price was read for the bet, or for any leg of a parlay."""
    return bet.closing_odds is not None or any(leg.closing_odds is not None for leg in bet.legs)


def one_line(market: str) -> bool:
    """Whether a closing price in the market is read for the side whatever the bet's line: a
    game's main spread or total, of which the book lists one line for each side."""
    return market in (SPREADS, TOTALS)


def line_read_at(pick: Bet | Leg) -> float | None:
    """The line a bet's or a leg's closing price is read at: its own, or None for a main
    spread or total, whose price is read for the side whatever its line."""
    return None if one_line(pick.market) else pick.point


def same_side(bet: Bet, changed: Bet) -> bool:
    """Whether the two are on one side at one book, however each is typed, and at one line
    where the price is read at the bet's own: what a closing price is read for. A parlay's
    price is made of its legs', each on a side of its own, so only its book counts."""
    if bet.book != changed.book:
        return False
    return bet.is_parlay or _side(bet) == _side(changed)


def without_stale_close(bet: Bet, changed: Bet) -> Bet:
    """`changed`, which `bet` is corrected to, without a closing price read for another side
    or book than its own, or at another line (`same_side`)."""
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
    given = bet.player or ""
    # A suffix counts here, as it can be all that tells a father from a son. A name with no
    # letter that `plain_name` keeps is known by itself.
    player = plain_name(given) or given.casefold()
    return (bet.selection.casefold(), line_read_at(bet), player)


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
