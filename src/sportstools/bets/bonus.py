"""What the owner's bonus bets returned, and what they were worth at the close.

A promotion that pays in bonus bets is valued at a share of their face value: 70% unless
it sets its own (`promos/models.py`). That share is an assumption, and the log measures it
two ways. What the bonus bets paid back in cash is the plain answer, but one at +400 pays
nothing or four times its face, so that figure takes hundreds of bets to settle. What they
were worth at the closing fair chance moves far less from one bet to the next, and settles
in a few dozen.

A push or a void gives a bonus bet back to be played again, so only a win, a loss or a
cash-out ends one. The figures come from the owner's real bets, so they are printed and
never committed.
"""

import math
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from sportstools.bets.closing import (
    ClosingValue,
    closing_value,
    complete,
    legs_moved,
    matched,
    same_game,
    unread_book,
)
from sportstools.bets.correction import has_close
from sportstools.bets.models import Bet
from sportstools.odds.maths import expected_value, implied_probability

# The results that end a bonus bet. A push or a void gives it back as a bonus bet.
ENDED = frozenset({"won", "lost", "cash_out"})

# About two standard errors either way, which covers about 95% of what chance alone does,
# as the backtest's margins do.
MARGIN_ERRORS = 1.96

# The fewest bets whose spread can be measured.
MIN_SPREAD = 2

# Why an ended bonus bet has no worth at the close.
# Logged without what a closing price takes: its game, a market that gets one and its line,
# or for a parlay, every leg so.
UNMATCHED = "unmatched"
# It could get a closing price, but none was read for it, or it gets none however it is logged:
# a same-game parlay, or a bet at a book whose prices are not read.
NO_CLOSE = "no_close"
LINE_MOVED = "line_moved"  # its close, or a parlay leg's, is for another line
NO_FAIR = "no_fair"  # a closing price, but no fair chance read with it


@dataclass(frozen=True)
class Share:
    """An amount of cash, as a share of the face value of the bonus bets it comes from."""

    bets: int
    face: float
    amount: float
    # About two standard errors either way, as a share of face value. None when there are
    # too few bets to measure one.
    margin: float | None

    @property
    def share(self) -> float:
        return self.amount / self.face


@dataclass(frozen=True)
class BonusTally:
    """The bonus bets that have ended, added up."""

    won: int = 0
    lost: int = 0
    cashed_out: int = 0
    # Pushed or void, so back as a bonus bet: left out of every figure.
    returned_stake: int = 0
    # What they paid back in cash. None until a bonus bet has ended.
    returned: Share | None = None
    # What those with a fair chance at the close were worth at it, in cash. None when
    # none has one.
    at_close: Share | None = None
    # The ones with no worth at the close, by why: logged without what a closing price
    # takes, no closing price read, the line moved, or no fair chance read with the close.
    unmatched: int = 0
    no_close: int = 0
    line_moved: int = 0
    no_fair: int = 0

    @property
    def bets(self) -> int:
        return self.won + self.lost + self.cashed_out

    @property
    def without_close(self) -> int:
        return self.unmatched + self.no_close + self.line_moved + self.no_fair


def worth(bet: Bet, chance: float) -> float:
    """What a bonus bet is worth in cash at a chance of winning: what a win pays, boost
    included, times the chance. The stake is not returned, so a loss costs nothing."""
    return expected_value(bet.stake, bet.boosted_price, chance, stake_returned=False)


def _no_worth(bet: Bet, value: ClosingValue | None) -> str:
    """Why a bonus bet has no worth at the close.

    A bet on its game is logged without what a closing price takes, as one with no game
    is, when its market gets no close or its line is missing. A parlay whose leg's line
    moved has no closing price at all, and is counted as moved, unless two legs are on one
    game, which gives it none whatever the lines did.
    """
    if value is not None:
        return LINE_MOVED if value.price_gain is None else NO_FAIR
    if unread_book(bet) and not has_close(bet):
        return NO_CLOSE
    if not bet.is_parlay:
        return NO_CLOSE if matched(bet) else UNMATCHED
    if not complete(bet):
        return UNMATCHED
    return LINE_MOVED if legs_moved(bet) and not same_game(bet) else NO_CLOSE


def _returned(ended: Sequence[tuple[Bet, ClosingValue | None]]) -> Share:
    """What the bonus bets paid back in cash, as a share of their face value.

    The margin comes from how far a win or a loss moves each bet's return, at its chance
    of winning: the fair chance at the close where there is one, and otherwise the chance
    its own price implies before any boost, which keeps the book's margin and so is a
    little high.
    """
    face = sum(bet.stake for bet, _ in ended)
    variance = 0.0
    for bet, value in ended:
        fair = None if value is None else value.fair
        chance = implied_probability(bet.price) if fair is None else fair
        variance += bet.to_win**2 * chance * (1.0 - chance)
    amount = sum(bet.returned or 0.0 for bet, _ in ended)
    return Share(len(ended), face, amount, MARGIN_ERRORS * math.sqrt(variance) / face)


def _at_close(valued: Sequence[tuple[Bet, float]]) -> Share:
    """What the bonus bets were worth at the closing fair chance, as a share of their face
    value.

    The margin comes from how the bets' worths spread about that share: a ratio of two sums,
    with the standard error such a ratio has. One bet has no spread, so no margin.
    """
    count = len(valued)
    face = sum(bet.stake for bet, _ in valued)
    amount = sum(cash for _, cash in valued)
    if count < MIN_SPREAD:
        return Share(count, face, amount, None)
    ratio = amount / face
    spread = sum((cash - ratio * bet.stake) ** 2 for bet, cash in valued)
    error = math.sqrt(spread * count / (count - 1)) / face
    return Share(count, face, amount, MARGIN_ERRORS * error)


def bonus_tally(bets: Iterable[Bet]) -> BonusTally:
    """Add up the bonus bets that have ended. Cash bets and open bets are left out, and so
    are pushes and voids, which come back as bonus bets."""
    settled = [bet for bet in bets if bet.bonus_bet and not bet.is_open]
    ended = [(bet, closing_value(bet)) for bet in settled if bet.result in ENDED]
    if not ended:
        return BonusTally(returned_stake=len(settled))
    results = Counter(bet.result for bet, _ in ended)
    valued = [
        (bet, worth(bet, value.fair))
        for bet, value in ended
        if value is not None and value.fair is not None
    ]
    missing = Counter(
        _no_worth(bet, value) for bet, value in ended if value is None or value.fair is None
    )
    return BonusTally(
        won=results["won"],
        lost=results["lost"],
        cashed_out=results["cash_out"],
        returned_stake=len(settled) - len(ended),
        returned=_returned(ended),
        at_close=_at_close(valued) if valued else None,
        unmatched=missing[UNMATCHED],
        no_close=missing[NO_CLOSE],
        line_moved=missing[LINE_MOVED],
        no_fair=missing[NO_FAIR],
    )
