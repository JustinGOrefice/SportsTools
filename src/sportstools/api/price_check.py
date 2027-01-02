"""The Check a price page: its form, a price typed into it, the answer, and the bet it logs.

The form has the boxes each market needs, and the service says which, so the page decides
nothing. What was typed goes to `betting.check_typed` as it was typed, signs and all, and the
answer is the lines `sportstools bets check` prints (`smart_bets/typed_report.py`). A refusal
names the form's boxes where the command names its options, by their labels in
web/src/CheckPricePage.tsx. A label renamed there is renamed here too:
tests/api/test_check_price.py fails until it is.
"""

from collections.abc import Sequence
from datetime import datetime
from typing import Annotated

from pydantic import AwareDatetime, ConfigDict, Field

from sportstools.api.reports import (
    NO_KEY,
    Figure,
    ItemOut,
    SportOut,
    ToLogOut,
    Words,
    smart_bet_out,
    sports_out,
)
from sportstools.api.schemas import Schema
from sportstools.bets.commands import Namesakes
from sportstools.bets.games import game_text
from sportstools.bets.models import Bet
from sportstools.odds.consensus import CONSENSUS_BOOKS, alternates, family
from sportstools.odds.models import (
    MONEYLINE,
    OWNER_BOOKS,
    SPREADS,
    TOTALS,
    Event,
    LogBook,
    Usage,
)
from sportstools.odds.pa_markets import PaMarkets
from sportstools.odds.the_odds_api import (
    NBA,
    NCAAB,
    NCAAF,
    NFL,
    NHL,
    ODDS_MAX_AGE,
    credit_cost,
)
from sportstools.promos.plays import smart_play
from sportstools.promos.report import PROP_NAMES, usage_note, when
from sportstools.smart_bets.report import BY_HAND_NOTE, HELPLINE
from sportstools.smart_bets.typed_price import Asks, Typed
from sportstools.smart_bets.typed_report import (
    NextSteps,
    TypedCheck,
    answer,
    heading,
    notes,
)

HEADING = "Check a price"

WHAT = (
    "Type in a price that a sportsbook's app shows you. This compares it with the other books' "
    "prices and says whether it is worth a stake, and how much by your bankroll rules. It places "
    "no bet and reaches no sportsbook."
)
COST = (
    "Opening this page reads no prices. The button reads them, and says the most it can cost in "
    f"credits of The Odds API. Prices under {ODDS_MAX_AGE / 60:g} minutes old are reused."
)

# What a refusal calls each box of the form.
FORM = Asks(
    team="Team",
    market="Market name",
    pick="Pick",
    player="Player",
    line="Line",
    price="Price",
    day="Day of the game",
    check="Check the name and Sport.",
)

# Where the answer's notes send the owner, on the web app's pages.
STEPS = NextSteps(
    match=(
        "Match a bet to its game, or a parlay's legs to theirs, under it among the open bets on "
        "the Bets page."
    ),
    rules="The Bankroll tab of the Bets page shows the rules.",
    no_bankroll=(
        "There are no bankroll rules, so the stake is a share of your bankroll. Set your rules in "
        "bankroll.toml for one in dollars."
    ),
)

# What the form that logs the bet says when the check gives no stake to start from.
NO_STAKE = "The check gives no stake in dollars for this bet, so fill in the one you placed."

# The sports the form offers: those the Add a bet form logs a bet in, in the same order.
SPORTS = (NFL, NCAAF, NBA, NCAAB, NHL, "baseball_mlb")

_OVER_UNDER = ("Over", "Under")
_YES_NO = ("Yes", "No")
# The props on the Pennsylvania markets list that are a yes or a no, and have no line.
_NO_LINE = frozenset({"player_anytime_td", "player_goal_scorer_anytime"})


class PriceMarketOut(Schema):
    """A market the form can check a price in, and the boxes it needs beside the team, the
    price and the day."""

    # The odds provider's name for it. Empty when the form asks for that name.
    key: str
    # As the form lists it, such as Moneyline or Passing yards.
    name: str
    # The sides to pick from. None to pick when the bet is on the team itself.
    picks: list[str]
    # Whether the bet has a line, and whether it is on a player.
    line: bool
    player: bool
    # The most a check can cost, in credits of The Odds API.
    credits: int


class PriceSportOut(SportOut):
    """A sport the form can check a price in."""

    markets: list[PriceMarketOut]


class CheckPricePage(Schema):
    """The form that checks a price, before anything is typed in it."""

    heading: str
    lines: list[str]
    # Whether a price can be checked: there is a key to read the other books' prices with.
    can_check: bool
    sports: list[PriceSportOut]
    notes: list[str]


class PriceIn(Schema):
    """A price as it was typed in, to check as `sportstools bets check` would.

    Each field is the option of the same name. The line and the odds are text, so that a sign
    left out is asked for.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    book: Annotated[LogBook, Field(description="The book whose app shows the price.")]
    sport: Annotated[
        Words,
        Field(description="The odds provider's name for the sport, such as basketball_nba."),
    ] = NFL
    market: Annotated[
        str,
        Field(description="h2h, spreads, totals, or a player prop, such as player_pass_yds."),
    ]
    game: Annotated[
        str, Field(description="Part of a team's name, to look the game up at the odds provider.")
    ]
    kickoff: Annotated[
        str | None, Field(description="The day of the game. The team's next one if left out.")
    ] = None
    pick: Annotated[
        str | None,
        Field(description="Over, under, yes or no, or the team when it is not `game`'s."),
    ] = None
    player: Annotated[str | None, Field(description="For a player prop, the player.")] = None
    point: Annotated[
        str | None, Field(description="The line as the app shows it, such as -6.5 or 44.5.")
    ] = None
    odds: Annotated[
        str, Field(description="American odds as the app shows them, with the sign: -110.")
    ]

    def typed(self) -> Typed:
        """The price as the check takes it."""
        return Typed(**self.model_dump())


class CheckedBet(Schema):
    """A bet on its game, as a check named it. The form that logs it sends it back whole."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    sport: Words
    event_id: Words
    book: LogBook
    # The market it is logged in, which its closing price is read from.
    market: Words
    pick: Words
    player: Words | None
    point: Figure | None
    # His name and that of another player whom only a suffix tells from him, where a book lists
    # both, as `Play.namesakes` gives them: the prices may not be kept by the time the bet is
    # logged. Empty for any other bet, and from a page opened before the check gave them.
    namesakes: tuple[Words, ...] = ()
    # When its price was checked.
    checked: AwareDatetime

    def on(self, game: Event | None) -> dict[str, object]:
        """The bet as the log's fields, on its game, but for when it was placed, its odds and
        its stake. It is an ordinary bet, with no note, as a smart bet is logged. Without the
        game, its fields are enough to look for the bet in the log."""
        return {
            "book": self.book,
            "sport": self.sport,
            "event": self.event_id if game is None else game_text(game),
            "event_id": self.event_id,
            "kickoff": None if game is None else game.kickoff,
            "market": self.market,
            "selection": self.pick,
            "player": self.player,
            "point": self.point,
            "boost": None,
            "boost_cap": None,
            "bonus_bet": False,
            "notes": "",
        }

    @property
    def told_apart(self) -> Namesakes:
        """`namesakes` as the log takes them."""
        return {(self.event_id, family(self.market)): self.namesakes}

    def placed(self, game: Event, now: datetime) -> datetime:
        """When to log it as placed: now, or once the game has started, when it was checked,
        which was before that."""
        at = min(self.checked.astimezone(now.tzinfo), now) if game.started(now) else now
        return at.replace(microsecond=0)


class PriceLogIn(Schema):
    """A bet whose price was checked, to log as the owner placed it."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    bet: Annotated[CheckedBet, Field(description="The bet, as the check gave it.")]
    odds: Annotated[Figure, Field(description="American odds as the app gave them.")]
    stake: Annotated[Figure, Field(description="The stake in dollars, as placed.")]


class CheckedOut(ToLogOut):
    """A bet checked, with what the form that logs it starts from and sends back."""

    takes: CheckedBet


class PriceCheckOut(Schema):
    """What a price typed in is worth."""

    # The verdict and the bet spelled out, with the lines under it.
    answer: ItemOut
    # None for a price that could not be judged.
    to_log: CheckedOut | None
    notes: list[str]


def check_price_page(
    offered: PaMarkets, now: datetime, *, key_set: bool, usage: Usage | None
) -> CheckPricePage:
    """The form, with each sport's markets and what a check in each can cost."""
    lines = [WHAT, COST]
    if not key_set:
        lines.append(NO_KEY)
    elif usage is not None:
        lines.append(usage_note(usage, now.tzinfo))
    return CheckPricePage(
        heading=HEADING,
        lines=lines,
        can_check=key_set,
        sports=[
            PriceSportOut(key=sport.key, name=sport.name, markets=_markets(sport.key, offered))
            for sport in sports_out(SPORTS)
        ],
        notes=[BY_HAND_NOTE, HELPLINE],
    )


def _markets(sport: str, offered: PaMarkets) -> list[PriceMarketOut]:
    """The markets to choose from in a sport: the three main ones, the player props the
    Pennsylvania markets list has for it at any book, and any other prop by its name."""
    props = [
        _market(key, name[:1].upper() + name[1:], picks=_YES_NO if key in _NO_LINE else _OVER_UNDER)
        for key, name in PROP_NAMES.items()
        if any(offered.offers(book, sport, key) for book in OWNER_BOOKS)
    ]
    return [
        _market(MONEYLINE, "Moneyline", line=False, player=False),
        _market(SPREADS, "Spread", player=False),
        _market(TOTALS, "Total", picks=_OVER_UNDER, player=False),
        *props,
        _market("", "Another player prop", picks=(*_OVER_UNDER, *_YES_NO)),
    ]


def _market(
    key: str,
    name: str,
    *,
    picks: Sequence[str] = (),
    line: bool | None = None,
    player: bool = True,
) -> PriceMarketOut:
    """A market in the form. It has a line unless it is said to have none, or is a yes or no."""
    has_line = key not in _NO_LINE if line is None else line
    # The lines at other numbers are a market of their own, which a check can read too.
    markets = (key, alternates(key)) if has_line else (key,)
    return PriceMarketOut(
        key=key,
        name=name,
        picks=list(picks),
        line=has_line,
        player=player,
        credits=credit_cost(markets, CONSENSUS_BOOKS),
    )


def price_check_out(check: TypedCheck, log: Sequence[Bet]) -> PriceCheckOut:
    """A price checked, in the words the command line prints, with the form that logs the bet.
    `log` is the bets in the owner's log, for one on the same side that may be this one."""
    return PriceCheckOut(
        answer=ItemOut(
            text=heading(check), items=[ItemOut(text=line, items=[]) for line in answer(check)]
        ),
        to_log=_to_log(check, log),
        notes=notes(check, STEPS),
    )


def _to_log(check: TypedCheck, log: Sequence[Bet]) -> CheckedOut | None:
    """What the form that logs the bet starts from, whatever the check made of its price: the
    log holds every bet placed. None for one that could not be judged."""
    bet, typed = check.judged.bet, check.judged.typed
    if bet is None:
        return None
    listed = smart_bet_out(bet, check.generated, log, no_stake=NO_STAKE)
    return CheckedOut(
        **listed.model_dump(exclude={"odds"}),
        odds=f"{typed.odds:+.10g}",
        takes=CheckedBet.model_validate(
            {
                "sport": typed.event.sport,
                "event_id": typed.event.event_id,
                "book": bet.leg.book,
                "market": bet.leg.market,
                "pick": bet.leg.outcome.name,
                "player": bet.leg.outcome.description,
                "point": bet.leg.outcome.point,
                "namesakes": next(iter(smart_play(bet).namesakes.values()), []),
                "checked": check.generated,
            }
        ),
    )


def logged_late(placed: datetime) -> str:
    """What to say of a bet logged once its game had started, as placed when it was checked."""
    return (
        "The game has started, so the bet is logged as placed when you checked its price, at "
        f"{when(placed, placed.tzinfo)}. Correct bet, under it on the Bets page, changes that."
    )
