"""The bet log as text for the terminal: the list, the results, the closing-line value and
what the bonus bets returned.

It shows the owner's real bets, so it is printed and never committed.
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta, tzinfo

from sportstools.bets.bankroll import BUDGET, HELPLINE, LOSS_LIMIT, MAX_STAKE, Standing
from sportstools.bets.bonus import BonusTally, Share, bonus_tally, worth
from sportstools.bets.closing import (
    AHEAD,
    BEHIND,
    LEVEL,
    Capture,
    ClosingValue,
    Pick,
    Target,
    closing_value,
    lead_time,
    parlay_close,
    parlay_waiting,
    targets,
    unread_book,
)
from sportstools.bets.correction import has_close
from sportstools.bets.models import Bet, Leg
from sportstools.bets.steps import COMMANDS, Steps
from sportstools.odds.consensus import TYPICAL_ESTIMATE_MISS, alternate_line
from sportstools.odds.models import (
    ALTERNATE_SPREADS,
    BOOK_NAMES,
    LOG_BOOKS,
    MONEYLINE,
    SPREADS,
    TOTALS,
    Usage,
)
from sportstools.promos.models import DEFAULT_BONUS_BET_VALUE
from sportstools.promos.report import age, money, when

RESULT_NAMES = {
    "open": "open",
    "won": "won",
    "lost": "lost",
    "push": "push",
    "void": "void",
    "cash_out": "cashed out",
}

PERIOD_NAMES = {"week": "week", "month": "month", "year": "year"}

NOTES = (
    "Return is the profit as a share of your own money staked on settled bets. A handful "
    "of bets says little: it takes hundreds for a win-loss record to mean anything.",
    "Closing-line value compares the price you took with the last price read at the same "
    "book before kickoff. A bet whose line moved is counted by the line alone. A boosted "
    "bet is compared at the price before its boost, and the boost is shown apart. The "
    "average edge is on a stake of your own money, so it leaves bonus bets out: a bonus "
    "bet's win pays without its stake, and Bonus bets values them once they are won, lost "
    "or cashed out.",
    "The fair chance at the close is the average across the books read, with each book's "
    "margin removed. It is an estimate. A book that shows an alternate line with one side "
    "counts by a rougher one, from the nearest line it prices in full: where that could be "
    f"checked it was about {TYPICAL_ESTIMATE_MISS:g} points out on average, and a little high.",
    "A bonus bet's worth at the close is what a win pays times the fair chance at the "
    "close. It settles in a few dozen bets, where what bonus bets return in cash takes "
    "hundreds: one at +400 returns nothing or four times its face value. Each ± is about "
    "two standard errors, which covers about 95% of what chance alone does.",
    "Every bet is placed by you, by hand, in your own account, while in Pennsylvania.",
)


@dataclass(frozen=True)
class Tally:
    """The settled bets of a group, added up. Money is the owner's own: cash, not bonus bets."""

    bets: int = 0
    won: int = 0
    lost: int = 0
    returned_stake: int = 0  # pushes and voids
    cashed_out: int = 0
    bonus_bets: int = 0
    staked: float = 0.0
    returned: float = 0.0

    @property
    def profit(self) -> float:
        return self.returned - self.staked

    @property
    def roi(self) -> float | None:
        """The profit for each dollar staked. None when no cash was staked."""
        return self.profit / self.staked if self.staked else None


@dataclass(frozen=True)
class ClosingTally:
    """How the bets with a closing price did against it."""

    bets: int = 0
    ahead: int = 0
    level: int = 0
    behind: int = 0
    # The bets whose line did not move, which are the ones a price can be compared on.
    same_line: int = 0
    price_gain: float = 0.0
    # The bets among those with a fair chance at the close, and their summed edge. The
    # edge is on a stake of the owner's own money, so a bonus bet is left out of it.
    with_fair: int = 0
    fair_edge: float = 0.0
    line_moved: int = 0
    lead: timedelta = timedelta(0)
    timed: int = 0
    # The boosted bets among them, and how much more their boosts paid, summed.
    boosted: int = 0
    boost_gain: float = 0.0
    # The bonus bets with a fair chance at the close, left out of the edge.
    bonus_left_out: int = 0


def tally(bets: Iterable[Bet]) -> Tally:
    """Add up the settled bets. Open bets are left out."""
    counts = {"won": 0, "lost": 0, "push": 0, "void": 0, "cash_out": 0}
    total = bonus = 0
    staked = returned = 0.0
    for bet in bets:
        back = bet.returned
        if back is None:
            continue
        total += 1
        counts[bet.result] += 1
        bonus += bet.bonus_bet
        staked += bet.cash_staked
        returned += back
    return Tally(
        total,
        counts["won"],
        counts["lost"],
        counts["push"] + counts["void"],
        counts["cash_out"],
        bonus,
        staked,
        returned,
    )


def closing_tally(bets: Iterable[Bet]) -> ClosingTally:
    """Compare every bet that has a closing price with it."""
    verdicts = {AHEAD: 0, LEVEL: 0, BEHIND: 0}
    same_line = with_fair = moved = timed = left_out = 0
    price_gain = fair_edge = boost_gain = 0.0
    boosted = 0
    lead = timedelta(0)
    for bet in bets:
        value = closing_value(bet)
        if value is None:
            continue
        verdicts[value.verdict] += 1
        if value.boost_gain is not None:
            boosted += 1
            boost_gain += value.boost_gain
        if value.price_gain is None:
            moved += 1
        else:
            same_line += 1
            price_gain += value.price_gain
        if value.fair_edge is not None and bet.bonus_bet:
            left_out += 1
        elif value.fair_edge is not None:
            with_fair += 1
            fair_edge += value.fair_edge
        before = lead_time(bet)
        if before is not None:
            timed += 1
            lead += before
    return ClosingTally(
        sum(verdicts.values()),
        verdicts[AHEAD],
        verdicts[LEVEL],
        verdicts[BEHIND],
        same_line,
        price_gain,
        with_fair,
        fair_edge,
        moved,
        lead,
        timed,
        boosted,
        boost_gain,
        left_out,
    )


def signed(amount: float) -> str:
    """A win or a loss in dollars, with its sign: +$18.18 or -$20.00."""
    return f"+{money(amount)}" if amount > 0 else money(amount)


def count(number: int, noun: str) -> str:
    return f"{number} {noun}" if number == 1 else f"{number} {noun}s"


def log_unread(means: str, error: str, what: str = "bet log") -> str:
    """What a list that went on without the bet log, or without `what` is named in its place,
    says: that it could not be read, what that `means` there, and the `error` it gave."""
    return f"Your {what} could not be read, so {means}. The reason: {error}."


def by_game_count(wanted: Sequence[Target]) -> str:
    """How many player props and alternate lines are among the wanted bets and legs, read
    one game at a time, in words, as in "1 player prop and 2 alternate lines"."""
    alternates = sum(alternate_line(target.pick.market) for target in wanted)
    props = len(wanted) - alternates
    counted = [
        *([count(props, "player prop")] if props else []),
        *([count(alternates, "alternate line")] if alternates else []),
    ]
    return " and ".join(counted)


def points(number: float) -> str:
    return f"{abs(number):g} point" + ("" if abs(number) == 1 else "s")


# A spread's line is signed, main or alternate: Chiefs +6.5.
_SPREAD_MARKETS = (SPREADS, ALTERNATE_SPREADS)


def side(market: str, selection: str, point: float | None, player: str | None = None) -> str:
    """A side and its line, as they would be read out, after a prop's player. An alternate
    line says so, as in "Over 52.5 (alternate total)"."""
    if player is not None:
        selection = f"{player} {selection}"
    if market == MONEYLINE:
        return f"{selection} moneyline"
    if point is None:
        return f"{selection} ({market})"
    spread = market in _SPREAD_MARKETS
    number = f"{point:+g}" if spread else f"{point:g}"
    if market in (SPREADS, TOTALS):
        return f"{selection} {number}"
    if alternate_line(market):
        return f"{selection} {number} (alternate {'spread' if spread else 'total'})"
    return f"{selection} {number} ({market})"


def line(
    market: str, selection: str, point: float | None, odds: float, player: str | None = None
) -> str:
    """A side, its line and its odds, as they would be read out, after a prop's player."""
    return f"{side(market, selection, point, player)} {odds:+g}"


def leg_side(leg: Leg) -> str:
    return side(leg.market, leg.selection, leg.point, leg.player)


def boost_text(bet: Bet) -> str:
    """A bet's profit boost and its cap, after its odds. Empty for a bet without one."""
    if bet.boost is None:
        return ""
    text = f" with a {bet.boost:g}% profit boost"
    if bet.boost_cap is not None:
        text += f" (at most {money(bet.boost_cap)} extra)"
    return text


def pick(bet: Bet) -> str:
    """A bet in one line: the side, the line, the odds, the book and the stake.

    A boosted bet adds its boost, and what a win pays beyond the stake with it.
    """
    stake = f"{money(bet.stake)} bonus bet" if bet.bonus_bet else money(bet.stake)
    side = line(bet.market, bet.selection, bet.point, bet.odds, bet.player) + boost_text(bet)
    if bet.boost is not None:
        stake += f" to win {money(bet.to_win)}"
    return f"{side} at {BOOK_NAMES.get(bet.book, bet.book)}, {stake}"


def outcome(bet: Bet) -> str:
    """How a bet stands: open, or its result with what it won or lost."""
    profit = bet.profit
    name = RESULT_NAMES[bet.result]
    return name if profit is None else f"{name} {signed(profit)}"


def _close_seen(pick: Pick) -> str:
    """A bet's or a leg's closing line or price, and how long before kickoff it was seen."""
    text = f"Closing price: {pick.closing_odds:+g}"
    if pick.closing_point is not None:
        spread = pick.market in _SPREAD_MARKETS
        number = f"{pick.closing_point:+g}" if spread else f"{pick.closing_point:g}"
        text = f"Closing line: {number} at {pick.closing_odds:+g}"
    before = lead_time(pick)
    if before is not None:
        text += f", seen {age(before)} before kickoff"
    return text


def closing_line(bet: Bet) -> str | None:
    """A bet's closing price and how the bet compares with it. None when there is none.

    A parlay's closing price is the one its legs' closes make. At the closing fair chance a
    bet of the owner's own money has an edge, and a bonus bet a worth in its place, since
    its win pays without its stake.
    """
    value = closing_value(bet)
    if value is None:
        return None
    close = parlay_close(bet)
    if close is not None:
        text = f"Closing price from its {count(len(bet.legs), 'leg')}: {close.odds:+d}"
    elif bet.closing_odds is not None:
        text = _close_seen(bet)
    else:
        return None
    if value.price_gain is None:
        way = "better" if value.line_gain > 0 else "worse"
        text += f". Your line is {points(value.line_gain)} {way} than the close."
        return text + _boost_worth(bet, value)
    # A boosted bet is compared at its price before the boost.
    boosted = value.boost_gain is not None
    yours = "Your price before the boost" if boosted else "Your price"
    if value.verdict == LEVEL:
        text += f". {yours} was the same" if boosted else ". You took the same price"
    else:
        way = "more" if value.price_gain > 0 else "less"
        text += f". {yours} pays {abs(value.price_gain):.1%} {way}"
    if value.fair_edge is not None and not bet.bonus_bet:
        text += f", an edge of {value.fair_edge:+.1%} at the closing fair chance"
    return text + "." + _boost_worth(bet, value) + _bonus_worth(bet, value)


def leg_lines(bet: Bet, now: datetime) -> list[str]:
    """A parlay's matched legs, each with its game and any close read for it."""
    lines = []
    for number, leg in enumerate(bet.legs, 1):
        lines.append(
            f"    Leg {number}: {leg_side(leg)}, {leg.event}, {when(leg.kickoff, now.tzinfo, now)}"
        )
        if leg.closing_odds is not None:
            lines.append(f"      {_close_seen(leg)}")
    return lines


def _boost_worth(bet: Bet, value: ClosingValue) -> str:
    """What a boost added, apart from the closing-line value. Empty without a boost."""
    if value.boost_gain is None:
        return ""
    text = f" The boost pays {value.boost_gain:.1%} more on top"
    if value.boosted_edge is not None and not bet.bonus_bet:
        text += f", an edge of {value.boosted_edge:+.1%} with it"
    return text + "."


def _bonus_worth(bet: Bet, value: ClosingValue) -> str:
    """What a bonus bet was worth in cash at the closing fair chance, boost included, as a
    share of its face value: the figure Bonus bets adds up. Empty for a bet of the owner's
    own money, and without a fair chance."""
    if not bet.bonus_bet or value.fair is None:
        return ""
    who = "The bonus bet" if bet.boost is None else "With it, the bonus bet"
    share = worth(bet, value.fair) / bet.stake
    return f" {who} was worth {share:.0%} of face value at the closing fair chance."


def bet_lines(bet: Bet, now: datetime, *, steps: Steps | None) -> list[str]:
    """A bet as the list shows it: how it stands, then its game, its close and its note.

    A log runs over more than one year, so a time in another year than now's shows it. A
    step still to take is named as `steps` names it: a command, or the web app's form.
    None names none: for a bet no longer in the log, which has no step left, or one that
    `bets remove` asks to take out of it.
    """
    zone = now.tzinfo
    game = bet.event if bet.kickoff is None else f"{bet.event}, {when(bet.kickoff, zone, now)}"
    lines = [
        f"#{bet.id} {outcome(bet)}: {pick(bet)}",
        f"    {game}. Placed {when(bet.placed, zone, now)}.",
    ]
    lines += leg_lines(bet, now)
    if close := closing_line(bet):
        lines.append(f"    {close}")
    elif bet.is_open and steps is not None and (waiting := parlay_waiting(bet, now, steps=steps)):
        lines.append(f"    {waiting}")
    if bet.notes:
        lines.append(f"    Note: {bet.notes}")
    return lines


def newest_first(bets: Sequence[Bet]) -> list[Bet]:
    return sorted(bets, key=lambda bet: (bet.placed, bet.id), reverse=True)


def render_list(bets: Sequence[Bet], now: datetime) -> str:
    """Every bet given, newest first."""
    if not bets:
        return "No bets to show."
    return "\n".join(
        text for bet in newest_first(bets) for text in bet_lines(bet, now, steps=COMMANDS)
    )


def _return(result: Tally) -> str:
    roi = result.roi
    if roi is None:
        return f"profit {signed(result.profit)}"
    return f"profit {signed(result.profit)}, a return of {roi:+.1%}"


def _results(bets: Sequence[Bet]) -> list[str]:
    total = tally(bets)
    if not total.bets:
        return ["Results", "  No bet has settled yet."]
    record = [f"{total.won} won", f"{total.lost} lost"]
    if total.returned_stake:
        record.append(f"{total.returned_stake} pushed or void")
    if total.cashed_out:
        record.append(f"{total.cashed_out} cashed out")
    lines = [
        "Results",
        f"  Record: {', '.join(record)}",
        f"  Staked: {money(total.staked)} of your own money. Returned: {money(total.returned)}.",
        f"  Overall: {_return(total)}",
    ]
    for book in LOG_BOOKS:
        part = tally(bet for bet in bets if bet.book == book)
        if part.bets:
            lines.append(
                f"  {BOOK_NAMES[book]}: {count(part.bets, 'bet')}, "
                f"{money(part.staked)} staked, {_return(part)}"
            )
    if total.bonus_bets:
        lines.append(
            f"  {count(total.bonus_bets, 'bonus bet')} among them: a bonus bet's stake is "
            "not your money, so it is not counted as staked."
        )
    return lines


def no_close(waiting: bool, steps: Steps, *, unread: bool = False) -> str:
    """What the report says when no bet has a closing price: how to read one, when an open
    bet can be given one, and otherwise what it takes. With `unread`, every open bet is at a
    book whose prices are not read, so nothing done to one would give it a price."""
    if waiting:
        return (
            f"  No bet has a closing price yet. {steps.close} within an hour of kickoff to "
            "read them."
        )
    none = "  No bet has a closing price, and no open bet can be given one"
    return f"{none}." if unread else f"{none}: that takes {steps.needs}."


def _unread(bets: Iterable[Bet]) -> list[str]:
    """The bets with no closing price as no prices are read at their book, counted by book.
    One imported with its closing price has one, so it is not among them."""
    left_out = [bet.book for bet in bets if unread_book(bet) and not has_close(bet)]
    return [
        f"  Left out: {count(left_out.count(book), 'bet')} at {BOOK_NAMES[book]}, where no "
        "prices are read."
        for book in LOG_BOOKS
        if book in left_out
    ]


def _closing(bets: Sequence[Bet], now: datetime | None, steps: Steps) -> list[str]:
    total = closing_tally(bets)
    if not total.bets:
        waiting = any(targets(bet, now) for bet in bets)
        still_open = [bet for bet in bets if bet.is_open]
        unread = bool(still_open) and all(unread_book(bet) for bet in still_open)
        return ["Closing-line value", no_close(waiting, steps, unread=unread), *_unread(bets)]
    seen = ""
    if total.timed:
        seen = f", seen {age(total.lead / total.timed)} before kickoff on average"
    lines = [
        "Closing-line value",
        f"  {count(total.bets, 'bet')} with a closing price{seen}.",
        f"  Ahead of the close: {total.ahead}. Level: {total.level}. Behind: {total.behind}.",
    ]
    if total.same_line:
        lines.append(
            f"  Where the line did not move ({count(total.same_line, 'bet')}), your price "
            f"paid {total.price_gain / total.same_line:+.1%} against the closing price on "
            "average."
        )
    if total.with_fair:
        lines.append(
            f"  At the closing fair chance, those bets had an average edge of "
            f"{total.fair_edge / total.with_fair:+.1%} ({count(total.with_fair, 'bet')})."
        )
    if total.bonus_left_out and total.with_fair:
        lines.append(
            f"  Left out of the edge: {count(total.bonus_left_out, 'bonus bet')} with a "
            "closing fair chance, since a bonus bet's stake is not your money."
        )
    elif total.bonus_left_out:
        lines.append(
            "  No average edge at the closing fair chance: every bet with one is a bonus bet "
            f"({count(total.bonus_left_out, 'bet')}), and a bonus bet's stake is not your money."
        )
    if total.line_moved:
        lines.append(f"  The line itself moved on {count(total.line_moved, 'bet')}.")
    if total.boosted:
        lines.append(
            f"  {count(total.boosted, 'bet')} had a profit boost, compared above at the price "
            f"before it. The boosts paid {total.boost_gain / total.boosted:+.1%} more on "
            "average."
        )
    return lines + _unread(bets)


def _share(figure: Share) -> str:
    """A share of face value, with its margin when there is one: 64% ± 9%."""
    text = f"{figure.share:.0%}"
    return text if figure.margin is None else f"{text} ± {figure.margin:.0%}"


def _without_close(total: BonusTally) -> str:
    """The bonus bets with no worth at the close, by why, in words."""
    reasons = [
        (total.unmatched, "logged without what a closing price takes"),
        (total.no_close, "with no closing price"),
        (total.line_moved, "whose line moved"),
        (total.no_fair, "with no fair chance read"),
    ]
    named = ", ".join(f"{number} {why}" for number, why in reasons if number)
    return f"  No worth at the close for {count(total.without_close, 'bet')}: {named}."


def _bonus(bets: Sequence[Bet], steps: Steps) -> list[str]:
    """What the bonus bets returned and were worth at the close. Empty until one has been
    won, lost or cashed out."""
    total = bonus_tally(bets)
    returned = total.returned
    if returned is None:
        return []
    record = [f"{total.won} won", f"{total.lost} lost"]
    if total.cashed_out:
        record.append(f"{total.cashed_out} cashed out")
    lines = [
        "Bonus bets",
        f"  {count(total.bets, 'bonus bet')}, {money(returned.face)} face value: "
        f"{', '.join(record)}.",
    ]
    if total.returned_stake:
        lines.append(
            f"  Left out: {total.returned_stake} pushed or void. A push or a void gives a "
            "bonus bet back, to be played again."
        )
    lines.append(
        f"  Returned: {money(returned.amount)} in cash, {_share(returned)} of face value "
        f"({count(returned.bets, 'bet')})."
    )
    if total.at_close is not None:
        lines.append(
            f"  Worth at the closing fair chance: {_share(total.at_close)} of face value "
            f"({count(total.at_close.bets, 'bet')})."
        )
    if total.without_close:
        lines.append(_without_close(total))
    if total.unmatched:
        lines.append(
            f"  A bonus bet is valued at the close from its closing price, which takes "
            f"{steps.needs}."
        )
    lines.append(
        f"  The promotions count a bonus bet at {DEFAULT_BONUS_BET_VALUE:g}% of face value "
        "unless a promotion sets its own, and these figures do not change that."
    )
    return lines


def report_title(bets: Sequence[Bet], now: datetime) -> str:
    waiting = sum(bet.is_open for bet in bets)
    return (
        f"Bet log at {when(now, now.tzinfo)}: {count(len(bets), 'bet')}, "
        f"{len(bets) - waiting} settled and {waiting} open"
    )


def report_sections(bets: Sequence[Bet], now: datetime | None = None, *, steps: Steps) -> list[str]:
    """The results, the closing-line value and, once a bonus bet has ended, what the bonus
    bets returned, each as the lines the terminal shows.

    With `now`, a parlay that can no longer get a closing price is not counted as one
    waiting for it. A step still to take is named as `steps` names it.
    """
    sections = ["\n".join(_results(bets)), "\n".join(_closing(bets, now, steps))]
    if bonus := _bonus(bets, steps):
        sections.append("\n".join(bonus))
    return sections


def open_line(bets: Sequence[Bet]) -> str | None:
    """How many bets are open and what is on them. None when every bet has settled."""
    waiting = [bet for bet in bets if bet.is_open]
    if not waiting:
        return None
    at_risk = sum(bet.cash_staked for bet in waiting)
    return f"Open bets: {len(waiting)}, with {money(at_risk)} of your own money on them."


# Under the report. The helpline is the one the bankroll rules show.
REPORT_NOTES = (*NOTES, HELPLINE)


def render_report(bets: Sequence[Bet], now: datetime) -> str:
    """How the logged bets have done: return on the money staked, closing-line value and
    what the bonus bets returned."""
    sections = [report_title(bets, now), *report_sections(bets, now, steps=COMMANDS)]
    if (waiting := open_line(bets)) is not None:
        sections.append(waiting)
    sections.append("\n".join(REPORT_NOTES))
    return "\n\n".join(sections)


def usage_line(usage: Usage, zone: tzinfo | None) -> str:
    left = "an unknown number of" if usage.remaining is None else f"{usage.remaining:,}"
    return (
        f"Prices come from The Odds API, which reported {left} credits left this month "
        f"at {when(usage.as_of, zone)}."
    )


def _heading(target: Target) -> str:
    """The bet, or the parlay's leg, a closing price was read or missed for."""
    bet = target.bet
    if target.leg is None:
        return f"#{bet.id} {pick(bet)}"
    leg = bet.legs[target.leg]
    of = f" of {bet.leg_count}" if bet.leg_count is not None else ""
    book = BOOK_NAMES.get(bet.book, bet.book)
    return f"#{bet.id} leg {target.leg + 1}{of}: {leg_side(leg)} at {book}"


def render_capture(
    result: Capture,
    now: datetime,
    usage: Usage | None,
    unread: Sequence[str] = (),
    *,
    steps: Steps,
) -> str:
    """What a closing-price capture read, and what it could not.

    `unread` is what the capture left for another run, such as props not asked for. A step
    still to take is named as `steps` names it: a command, or the web app's form.
    """
    lines = [f"Closing prices at {when(now, now.tzinfo)}"]
    for number, target in enumerate(result.captured):
        bet = target.bet
        lines.append(_heading(target))
        if target.leg is None:
            lines += [f"    {bet.event}", f"    {closing_line(bet)}"]
            continue
        leg = bet.legs[target.leg]
        lines += [f"    {leg.event}", f"    {_close_seen(leg)}"]
        later = result.captured[number + 1 :]
        if not any(other.bet.id == bet.id for other in later):
            # Once, under the last leg read for the parlay.
            if close := closing_line(bet):
                lines.append(f"    The parlay: {close}")
            elif waiting := parlay_waiting(bet, now, steps=steps):
                lines.append(f"    The parlay: {waiting}")
    for miss in result.missed:
        why = f"No closing price: {miss.reason}."
        if miss.again is not None:
            why = (
                f"No closing price yet: {miss.reason}. It is read again at "
                f"{when(miss.again, now.tzinfo)}."
            )
        lines += [_heading(miss.target), f"    {why}"]
    if unread:
        lines += ["", *unread]
    if usage is not None:
        lines += ["", usage_line(usage, now.tzinfo)]
    return "\n".join(lines)


def _limit(standing: Standing) -> str:
    cap = standing.cap(standing.rules.max_stake)
    text = f"  The most the rules allow on a new bet now: {money(cap.amount)}"
    if cap.limited_by == BUDGET:
        return f"{text}, which is all that is left of the budget."
    if cap.limited_by == LOSS_LIMIT:
        if cap.amount <= 0:
            reached = (
                "The loss limit is reached"
                if standing.period_loss >= standing.rules.loss_limit
                else "The open bets could take you to the loss limit"
            )
            return f"{text}. {reached}, so no stake is suggested."
        return f"{text}, which is what is left before the loss limit."
    return f"{text}, {MAX_STAKE}."


# Under the bankroll rules, wherever they are shown.
BANKROLL_NOTE = (
    "`smart-bets` never suggests a stake beyond these rules, and `promos` marks a stake or "
    "a hedge that is over them. " + HELPLINE
)


def bankroll_sections(standing: Standing, now: datetime) -> list[str]:
    """The rules, then where the bankroll stands under them, as the terminal shows each."""
    rules = standing.rules
    zone = now.tzinfo
    period = PERIOD_NAMES[rules.loss_period]
    counting = (
        "every bet in the log"
        if rules.since is None
        else f"bets placed since {when(rules.since, zone, now)}"
    )
    # A stake on an open bet may yet be lost, so it is held against the loss limit.
    open_bets = ", with the open bets counted as lost" if standing.at_risk > 0 else ""
    return [
        "\n".join(
            [
                "Bankroll rules",
                f"  Budget: {money(rules.budget)}",
                f"  Maximum stake: {money(rules.max_stake)}",
                f"  Loss limit: {money(rules.loss_limit)} a {period}",
                f"  Counting {counting}",
            ]
        ),
        "\n".join(
            [
                f"Where it stands at {when(now, zone)}",
                f"  Settled bets: {signed(standing.settled_profit)}",
                f"  On open bets: {money(standing.at_risk)} of your own money",
                f"  Bankroll now: {money(standing.available)}",
                (
                    f"  Lost this {period}, since {when(standing.period_start, zone, now)}: "
                    f"{money(standing.period_loss)}, which leaves {money(standing.loss_room)} "
                    f"before the loss limit{open_bets}"
                ),
                _limit(standing),
            ]
        ),
    ]


def render_bankroll(standing: Standing, now: datetime) -> str:
    """The bankroll rules, and where the bankroll stands under them."""
    return "\n\n".join([*bankroll_sections(standing, now), BANKROLL_NOTE])
