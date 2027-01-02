"""What a check of a price typed in says, on the command line and on the page.

It holds the owner's stakes and a provider's prices, so it is shown and never committed.
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from pathlib import Path

from sportstools.bets.games import day_of, game_text
from sportstools.bets.models import Bet
from sportstools.bets.report import count, line, log_unread
from sportstools.bets.report import pick as bet_in_log
from sportstools.odds.consensus import TYPICAL_ESTIMATE_MISS
from sportstools.odds.metered import Spent
from sportstools.odds.models import BOOK_NAMES, OWNER_BOOKS, SPREADS, Usage
from sportstools.odds.pa_markets import LIST_NAME
from sportstools.odds.the_odds_api import NFL
from sportstools.promos.models import PENNSYLVANIA
from sportstools.promos.report import (
    LOG_IT,
    RESULTS_NOTE,
    age,
    american,
    at_least,
    quoted,
    spent_note,
    usage_note,
    when,
)
from sportstools.smart_bets.finder import DEFAULT_MIN_EDGE, SmartBet
from sportstools.smart_bets.report import (
    BY_HAND_NOTE,
    HELPLINE,
    KELLY_NOTE,
    NO_LIMITS_NOTE,
    RULES_HELD,
    edge_line,
    estimated,
    no_stake_now,
    percent,
    push_line,
    sport_name,
    stake_line,
)
from sportstools.smart_bets.rules import StakePlan
from sportstools.smart_bets.typed_price import (
    ENOUGH_BOOKS,
    Judged,
    TypedBet,
    Unjudged,
    Why,
    worth_at,
)

ONE_BET_NOTE = (
    "The price is judged as a bet of your own money at the odds typed in, with no boost and "
    "no bonus bet."
)

FAIR_NOTE = (
    "The fair chance is the average across the other books read, with each book's margin "
    "removed. It is an estimate, and no better than their prices."
)


@dataclass(frozen=True)
class NextSteps:
    """Where the notes send the owner next, as the place they are read has it: a command to
    run, or a page of the web app. Each is one or more sentences of its own."""

    # Matches an open bet to its game, and a parlay's leg to its own.
    match: str
    # Shows the bankroll rules.
    rules: str
    # With no bankroll to work a stake out from: how to have one in dollars.
    no_bankroll: str


# On the command line, each step is a command or an option.
COMMANDS = NextSteps(
    match=(
        "`sportstools bets link` matches a bet to its game, and `sportstools bets leg` a "
        "parlay's leg."
    ),
    rules="`sportstools bets bankroll` shows the rules.",
    no_bankroll=NO_LIMITS_NOTE,
)


class Verdict(Enum):
    """What the first line says of a price."""

    WORTH = "Worth a stake"
    # An edge large enough to doubt what was typed, or the other prices.
    CHECK = "Check this first"
    # Worth a stake, but for what the owner's own rules or bet log say.
    NO_STAKE = "A good price, but no stake"
    LOGGED = "In your log already"
    CLOSE = "Too close to call"
    LEAVE = "Leave it"
    FEW = "Too few books to judge"
    CANNOT = "Cannot judge"


@dataclass(frozen=True)
class TypedCheck:
    """A price typed in, judged, with what the owner's rules and bet log make of it."""

    # When it was checked, in the time zone its times are shown in.
    generated: datetime
    # Its bet has its stake, and its number in the log when it is there.
    judged: Judged
    plan: StakePlan
    # Whether the Pennsylvania markets list has the bet's market at its book. True at a book
    # the list cannot hold.
    listed: bool = True
    # The open bets in the log on the same game.
    on_game: Sequence[Bet] = ()
    # The numbers of the open bets, and parlays with a leg, matched to no game: one could be
    # on this game without its money being counted there.
    unmatched: Sequence[int] = ()
    # Why the lines at other numbers could not be read, when they were asked for and failed.
    missed: str | None = None
    # Why nflverse's results could not be read for the chance of a push.
    push_error: str | None = None
    usage: Usage | None = None
    spent: Spent | None = None
    # Why the bet log, or its history, could not be read.
    log_error: str | None = None
    history_error: str | None = None

    @property
    def stake(self) -> float:
        """The stake worked out, in dollars. 0 when there is none."""
        bet = self.judged.bet
        return 0.0 if bet is None or bet.stake is None else bet.stake.amount


def verdict(check: TypedCheck) -> Verdict:
    judged, bet = check.judged, check.judged.bet
    if bet is None:
        return Verdict.CANNOT
    if not judged.enough_books:
        return Verdict.FEW
    if not judged.worth_a_stake:
        return Verdict.LEAVE if bet.edge < 0.0 else Verdict.CLOSE
    if bet.logged is not None:
        return Verdict.LOGGED
    if check.plan.withheld is not None or (bet.stake is not None and bet.stake.amount <= 0.0):
        return Verdict.NO_STAKE
    return Verdict.CHECK if bet.suspect else Verdict.WORTH


def heading(check: TypedCheck) -> str:
    """The first line: the answer, and the bet spelled out, so that a slip in it shows."""
    typed, bet = check.judged.typed, check.judged.bet
    market = typed.market if bet is None else _market(check, bet)
    side = line(market, typed.name, typed.point, typed.odds, typed.player)
    return f"{verdict(check).value}: {side} at {_book(typed)}"


def _market(check: TypedCheck, bet: SmartBet) -> str:
    """The market a bet is in: the one it is to be logged in, or the log's once it is there."""
    there = {each.id: each.market for each in check.on_game}
    return bet.leg.market if bet.logged is None else there.get(bet.logged, bet.leg.market)


def answer(check: TypedCheck) -> list[str]:
    """What is said of the price under its first line."""
    judged = check.judged
    game = f"{game_text(judged.typed.event)}, {_kickoff(check)}."
    if judged.bet is None:
        said = [] if judged.unjudged is None else [_why(judged.typed, judged.unjudged), game]
    else:
        said = [*_judged(check, judged.bet), f"{game} {_seen(check, judged.bet)}"]
    if judged.longer is not None:
        book, price = BOOK_NAMES[judged.longer.book], american(judged.longer.price)
        said.append(f"{book} has the same bet at {price}, which pays more.")
    for extra in (
        _twice(check),
        _open_bets(check),
        _two_prices(check),
        _not_listed(check),
        _missed(check),
    ):
        if extra is not None:
            said.append(extra)
    return said


def _judged(check: TypedCheck, bet: SmartBet) -> list[str]:
    judged, chance, found = check.judged, bet.leg.chance, verdict(check)
    books = count(chance.books, "other book")
    if_not = ", if it is not a push" if bet.push is not None else ""
    fair = american(bet.fair_price)
    said = [
        _stake(check, bet, found),
        f"Fair price: {fair}, from a chance of {chance.probability:.1%} across {books}{if_not}.",
    ]
    if judged.from_over:
        said.append(_from_over(bet))
    elif chance.estimated:
        said.append(estimated(chance))
    if bet.can_push:
        said.append(push_line(bet))
    just_short = f"{bet.edge:.1%}" == f"{DEFAULT_MIN_EDGE:.1%}" and found is Verdict.CLOSE
    said.append(
        f"Estimated edge: just under {percent(DEFAULT_MIN_EDGE)}." if just_short else edge_line(bet)
    )
    if bet.suspect:
        said.append(
            "An edge this large usually means a slip in what was typed, or a price that has "
            "moved. Check the line, the odds and the day's news before you bet."
        )
    if judged.enough_books and found not in {Verdict.LOGGED, Verdict.NO_STAKE}:
        would = "is" if judged.worth_a_stake else "would be"
        said.append(f"It {would} worth a stake at {at_least(worth_at(bet))} or better.")
    return said


def _stake(check: TypedCheck, bet: SmartBet, found: Verdict) -> str:
    if found is Verdict.FEW:
        prices = "prices" if bet.leg.chance.books == 1 else "price"
        return (
            f"No stake: only {count(bet.leg.chance.books, 'other book')} {prices} this line, and "
            f"a stake needs {ENOUGH_BOOKS}. The figures here are rough."
        )
    if found is Verdict.LEAVE and american(bet.fair_price) == american(check.judged.typed.price):
        least = percent(DEFAULT_MIN_EDGE)
        return f"No stake: it pays about the fair price, and a stake needs an edge of {least}."
    if found is Verdict.LEAVE:
        return "No stake: it pays less than the fair price."
    if found is Verdict.CLOSE:
        return f"No stake: the edge is under {percent(DEFAULT_MIN_EDGE)}, the least that gets one."
    if bet.logged is None and check.plan.withheld is not None:
        return f"Stake: nothing. {no_stake_now(check.plan.withheld)}"
    return stake_line(bet, check.plan)


def _from_over(bet: SmartBet) -> str:
    """That an under's chance is what the over's leaves, and how rough that is."""
    chance = bet.leg.chance
    said = (
        "Too few books price this under, so its chance is taken from the over's at the same "
        "number: 100% less it."
    )
    if not chance.estimated:
        return said
    some = "each book" if chance.estimated == chance.books else f"{chance.estimated} of the books"
    return (
        f"{said} For {some} the over's was estimated from the nearest line priced in full. Where "
        f"that could be checked it was about {TYPICAL_ESTIMATE_MISS:g} points out on average, and "
        "a little high, so the under's here is as rough, and a little low."
    )


def _why(typed: TypedBet, unjudged: Unjudged) -> str:
    """Why the price cannot be judged, in one reason."""
    names = ", ".join(unjudged.names)
    implied = _implied(typed, unjudged.implied)
    return {
        Why.STARTED: (
            "The game has kicked off, so the other books' prices on it are in-play prices."
        ),
        Why.NO_MARKET: "No other book has this market on the game yet.",
        Why.NO_PLAYER: (
            f"No book read has a price on {typed.player} in this market. It has: {names}."
        ),
        Why.TWO_PLAYERS: (
            f"{typed.player} fits more than one player: {names}. Give the full name."
        ),
        Why.NO_LINE: _no_line(typed, unjudged.points),
        Why.ONE_SIDE: (
            "The other books show only one side of this line, and no line near it with each side "
            f"once to take their margin from.{implied}"
        ),
        Why.TWICE: (
            f"A side of this line is there twice at {names}, so its margin cannot be worked out "
            f"there, and no other book gives a fair chance.{implied}"
        ),
        Why.DRAW: (
            "Some books price this moneyline with a draw and some without, which are different "
            f"bets, and no other book is known to have the same one as {_book(typed)}."
        ),
    }[unjudged.why]


def _no_line(typed: TypedBet, points: Sequence[float]) -> str:
    if not points:
        who = f"a price on {typed.player} in this market" if typed.on_a_player else "this line"
        return f"No other book shows {who}."
    shown = [f"{point:+g}" if typed.market == SPREADS else f"{point:g}" for point in points]
    nearest = f"The nearest are {' and '.join(shown)}."
    if len(shown) == 1:
        nearest = f"The nearest is {shown[0]}."
    said = f"No other book shows this line. {nearest}"
    if typed.on_a_player and typed.point is not None and typed.point == round(typed.point):
        # The apps show a player's other lines as a number or more.
        said += f" An app's {typed.point:g}+ is over {typed.point - 0.5:g} here."
    return said


def _implied(typed: TypedBet, implied: Sequence[float]) -> str:
    """Where the price breaks even, beside the chances the other books' prices imply, if any."""
    if not implied:
        return ""
    low, high = implied[0], implied[-1]
    spread = f"{low:.1%}" if math.isclose(low, high) else f"{low:.1%} to {high:.1%}"
    return (
        f" At this price the bet breaks even at a chance of {1.0 / typed.price:.1%}. The other "
        f"books' prices for it imply {spread}, with each book's margin still in them."
    )


def _book(typed: TypedBet) -> str:
    return BOOK_NAMES.get(typed.book, typed.book)


def _kickoff(check: TypedCheck) -> str:
    now = check.generated
    return when(check.judged.typed.event.kickoff, now.tzinfo, now)


def _seen(check: TypedCheck, bet: SmartBet) -> str:
    old = age(check.generated - bet.leg.updated)
    if bet.leg.chance.books == 1:
        return f"The other book's price was seen {old} ago."
    return f"The oldest of the other books' prices was seen {old} ago."


def _twice(check: TypedCheck) -> str | None:
    """That the teams play twice that day, and which game this is not."""
    typed, now = check.judged.typed, check.generated
    if typed.other_kickoff is None:
        return None
    said = (
        "The teams play twice that day, and this is not their game of "
        f"{when(typed.other_kickoff, now.tzinfo, now)}."
    )
    if typed.other_kickoff > typed.event.kickoff:
        said += " A price on that one can be checked once this one has started."
    return said


def _open_bets(check: TypedCheck) -> str | None:
    """The open bets on the game, for the owner to see what a further one adds to."""
    if not check.on_game:
        return None
    listed = "; ".join(f"#{bet.id} {bet_in_log(bet)}" for bet in check.on_game)
    return f"{count(len(check.on_game), 'open bet')} on this game in your log: {listed}."


def _two_prices(check: TypedCheck) -> str | None:
    """That the bet may get no closing price, at a book whose prices are read for one."""
    judged = check.judged
    if judged.bet is None or not judged.two_prices or judged.typed.book not in OWNER_BOOKS:
        return None
    market = judged.bet.leg.market
    if _market(check, judged.bet) != market:
        return None
    return (
        f"{_book(judged.typed)} shows this side at two prices in {market} now, and "
        "nothing says which is right. While it does, a bet logged there gets no closing price."
    )


def _not_listed(check: TypedCheck) -> str | None:
    bet = check.judged.bet
    if check.listed or bet is None:
        return None
    typed = check.judged.typed
    return (
        f"{LIST_NAME[0].upper()}{LIST_NAME[1:]} (pa-markets.toml) does not have {bet.leg.market} "
        f"for {sport_name(typed.event.sport)} at {_book(typed)}, so make sure the app is showing "
        "Pennsylvania's markets."
    )


def _missed(check: TypedCheck) -> str | None:
    if check.missed is None:
        return None
    return (
        "The other books' lines at other numbers could not be read, so a book counts here only "
        f"by its main line. The reason: {check.missed.rstrip('.')}."
    )


def notes(check: TypedCheck, steps: NextSteps = COMMANDS) -> list[str]:
    """The notes under the answer. The helpline is among them whatever the answer is."""
    return [*_warnings(check, steps), *_footnotes(check, steps)]


def _warnings(check: TypedCheck, steps: NextSteps) -> list[str]:
    """What could make the answer wrong: what could not be read or counted."""
    bet = check.judged.bet
    if bet is None:
        return []
    said = []
    if check.push_error is not None and bet.can_push:
        said.append(
            f"The chance of a push could not be worked out ({check.push_error}), so the edge does "
            "not count it."
        )
    if check.log_error is not None:
        means = "neither this bet nor the open bets on its game were looked for in it"
        said.append(log_unread(means, check.log_error))
    if check.history_error is not None:
        means = "a bet you have logged already, and added a note to later, is judged as new"
        said.append(log_unread(means, check.history_error, "bet log's history"))
    if check.unmatched and check.stake > 0.0:
        numbers = ", ".join(str(number) for number in check.unmatched)
        one = len(check.unmatched) == 1
        said.append(
            f"{count(len(check.unmatched), 'open bet')} ({'number' if one else 'numbers'} "
            f"{numbers}) {'has' if one else 'have'} a game or a leg not matched to the odds "
            f"provider's. If {'it' if one else 'one'} is on this game, the stake does not allow "
            f"for it. {steps.match}"
        )
    return said


def _footnotes(check: TypedCheck, steps: NextSteps) -> list[str]:
    judged, plan, bet = check.judged, check.plan, check.judged.bet
    said = []
    if bet is not None:
        said += [FAIR_NOTE, ONE_BET_NOTE]
        if judged.typed.book in OWNER_BOOKS:
            said.append(
                f"The smart bets count {_book(judged.typed)}'s own price in the fair chance and "
                "this check does not, so the two can show slightly different edges."
            )
    if judged.worth_a_stake:
        said.append(KELLY_NOTE)
        if plan.from_rules:
            said.append(f"{RULES_HELD} {steps.rules}")
        elif plan.limits is None:
            said.append(steps.no_bankroll)
    said += [BY_HAND_NOTE, HELPLINE]
    if bet is not None and bet.push is not None:
        said.append(RESULTS_NOTE)
    if check.spent is not None:
        said.append(spent_note(check.spent))
    if check.usage is not None:
        said.append(usage_note(check.usage, check.generated.tzinfo))
    return said


def log_command(check: TypedCheck, file: Path | None = None) -> str | None:
    """The command that logs the bet on its game, at the stake worked out. None when there is
    no stake to log. `file` is the bet log named for the check, when one was."""
    bet = check.judged.bet
    if bet is None or check.stake <= 0.0 or not check.judged.worth_a_stake:
        return None
    event, outcome = check.judged.typed.event, bet.leg.outcome
    team = event.home_team or event.away_team or ""
    kickoff = day_of(event.kickoff).isoformat()
    if check.judged.typed.other_kickoff is not None:
        # The day alone would name either of the two games.
        kickoff = event.kickoff.astimezone(PENNSYLVANIA).replace(tzinfo=None).isoformat()
    words = [
        "uv run sportstools bets add",
        f"--book {bet.leg.book}",
        f"--game {quoted(team)}",
        f"--kickoff {kickoff}",
        f"--market {bet.leg.market}",
        f"--pick {quoted(outcome.name)}",
    ]
    if outcome.description is not None:
        words.append(f"--player {quoted(outcome.description)}")
    if outcome.point is not None:
        words.append(f"--point {outcome.point:g}")
    words += [f"--odds {check.judged.typed.odds:+.10g}", f"--stake {check.stake:.2f}"]
    if event.sport != NFL:
        # The log takes a bet for the NFL unless told otherwise.
        words.append(f"--sport {quoted(event.sport)}")
    if file is not None:
        words.append(f"--file {quoted(str(file))}")
    return " ".join(words)


def cost_line(cost: int) -> str:
    """What a check would cost now, at most, in credits."""
    if cost == 0:
        return "Checking this price costs no credits of The Odds API now."
    return (
        f"Checking this price costs at most {count(cost, 'credit')} of The Odds API now. Prices "
        "read in the last ten minutes are reused at no cost and are not counted here, unless "
        "--refresh is given."
    )


def render_text(check: TypedCheck, file: Path | None = None) -> str:
    """The check for the terminal."""
    parts = ["\n".join([heading(check), *(f"  {said}" for said in answer(check))])]
    command = log_command(check, file)
    if command is not None:
        parts.append(f"{LOG_IT}\n  {command}")
    return "\n\n".join([*parts, "\n".join(notes(check))])
