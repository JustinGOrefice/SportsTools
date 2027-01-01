"""A bet, as the log holds it.

The tool never logs in to a sportsbook, so every bet is typed in or imported by the owner.
A bet carries what a record of gambling winnings and losses needs: the date, the kind of
wager, the book it was placed at, and the amount won or lost. ROADMAP.md, "Phase 6", has
the sources for that list.

Odds are American odds here, as the books show them and as the owner types them. The
arithmetic uses the decimal price.
"""

import json
import math
from collections.abc import Mapping
from datetime import date, datetime
from typing import Annotated, Literal, Self

from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    ValidationInfo,
    field_validator,
    model_validator,
)
from pydantic_core import PydanticCustomError

from sportstools.odds.maths import decimal_from_american
from sportstools.odds.models import (
    ALTERNATE_SPREADS,
    ALTERNATE_TOTALS,
    FEATURED_MARKETS,
    LogBook,
)
from sportstools.odds.the_odds_api import NFL
from sportstools.promos.models import PENNSYLVANIA

# The market a parlay is logged under. Its legs can be matched to games one at a time.
PARLAY = "parlay"
# The two sides of a total, and of a player prop with a line.
OVER_UNDER = frozenset({"over", "under"})
# The markets of a bet on a team, which names no player: a moneyline, and a spread or a
# total, at the game's main line or at another number, in the provider's alternate lines.
TEAM_MARKETS = FEATURED_MARKETS | {ALTERNATE_SPREADS, ALTERNATE_TOTALS}

# How a bet ended. A push and a void both return the stake. A cash-out pays whatever the
# book offered, so it needs the amount.
Result = Literal["open", "won", "lost", "push", "void", "cash_out"]
RESULTS: tuple[Result, ...] = ("open", "won", "lost", "push", "void", "cash_out")

# Dates as a spreadsheet writes them, tried after the ISO forms.
_OTHER_FORMATS = ("%m/%d/%Y %I:%M %p", "%m/%d/%Y %H:%M", "%m/%d/%Y")


class BetsError(Exception):
    """The bet log or the bankroll rules are missing, or something in them cannot be used."""


def parse_moment(value: object) -> object:
    """A date or a time as typed, in Eastern time unless it carries a zone of its own.

    The owner bets in Pennsylvania, so `2026-12-13 13:00` is one o'clock Eastern. A date
    alone is the start of that day.
    """
    if isinstance(value, str):
        text = value.strip()
        try:
            value = datetime.fromisoformat(text)
        except ValueError:
            for layout in _OTHER_FORMATS:
                try:
                    value = datetime.strptime(text, layout)  # noqa: DTZ007 - the zone is set below
                    break
                except ValueError:
                    continue
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=PENNSYLVANIA)
    if isinstance(value, date):
        return datetime(value.year, value.month, value.day, tzinfo=PENNSYLVANIA)
    return value


Moment = Annotated[AwareDatetime, BeforeValidator(parse_moment)]


def to_cents(amount: float) -> float:
    """An amount to the cent, as the log writes it, so what a bet is checked and counted at
    is what is read back. An amount under half a cent is nothing, which a stake cannot be."""
    return round(amount, 2)


def whole_cents(amount: float) -> float:
    """An amount rounded down to the cent, for what a limit leaves, so that no stake passes the
    limit by rounding. Below zero, down is the larger loss."""
    # The nudge keeps an amount such as 0.29, which is stored a hair under, at 29 cents. It is
    # a millionth of a cent, far more than the sums of a bet log are out by.
    cents = amount * 100.0 + 1e-6
    # An amount too large to count in cents is far past the size where a float has any.
    return math.floor(cents) / 100.0 if math.isfinite(cents) else amount


# An amount of money: a stake or a boost's cap, which are more than nothing.
Dollars = Annotated[float, Field(allow_inf_nan=False), AfterValidator(to_cents), Field(gt=0)]
Text = Annotated[str, Field(min_length=1)]

# The largest profit boost the log takes, in percent. The books' boosts run from 10% to
# 100%, and a few go higher, so this only stops a stake or a price typed in its place.
MAX_BOOST = 1000.0

# The kind of refusal for a boost cap given without its boost. The log's reader names the
# columns, and a bet typed in says it in words of its own (`bets/checks.py`).
CAP_WITHOUT_BOOST = "cap_without_boost"

# The longest odds a bet typed in or imported can have, either way: -100,000 and +100,000.
# A long parlay can pay more, but odds past these are taken to be a typo. Only odds entered
# are held to them (`entered`), so a bet in the log already loads whatever its odds.
LONGEST_ODDS = 100_000.0

# The key of a validation context that names the odds entered, by their fields.
_ENTERED = "entered"


def entered(*fields: str) -> dict[str, frozenset[str]]:
    """The validation context of a bet typed in or imported, whose odds in `fields`, such as
    `odds` and `closing_odds`, are held to `LONGEST_ODDS`. Its legs' `closing_odds` are held
    with its own."""
    return {_ENTERED: frozenset(fields)}


def _odds(value: float | None, info: ValidationInfo) -> float | None:
    """Odds as the log takes them: American odds, and no longer than `LONGEST_ODDS` either
    way where the context says they were entered."""
    if value is None:
        return None
    decimal_from_american(value)
    held = info.context.get(_ENTERED, ()) if isinstance(info.context, Mapping) else ()
    if info.field_name in held and abs(value) > LONGEST_ODDS:
        raise ValueError(
            f"odds of {value:+,.10g} are past the limit of {-LONGEST_ODDS:,.0f} or "
            f"{LONGEST_ODDS:+,.0f}, so they are taken to be a typo"
        )
    return value


def parse_legs(value: object) -> object:
    """A parlay's legs as the log keeps them: a JSON list in one cell."""
    if isinstance(value, str):
        try:
            return json.loads(value)
        except ValueError:
            raise ValueError("legs is a JSON list, as `sportstools bets leg` writes it") from None
    return value


class Leg(BaseModel):
    """One leg of a parlay, matched to the odds provider's game so it can get a close.

    A leg carries the same closing fields as a bet: the leg's own price at its book
    shortly before its game kicks off. The parlay's closing price is worked out from them.
    """

    model_config = ConfigDict(extra="forbid", frozen=True, str_strip_whitespace=True)

    event: Text
    event_id: Text
    kickoff: Moment
    market: Text
    selection: Text
    player: Text | None = None
    point: Annotated[float, Field(allow_inf_nan=False)] | None = None
    closing_odds: Annotated[float, Field(allow_inf_nan=False)] | None = None
    closing_point: Annotated[float, Field(allow_inf_nan=False)] | None = None
    closing_fair: Annotated[float, Field(gt=0, lt=1)] | None = None
    closing_seen: Moment | None = None
    # The leg's own sport, when it is not the parlay's: a parlay can be on games in two.
    sport: Text | None = None

    @field_validator("closing_odds")
    @classmethod
    def _american(cls, value: float | None, info: ValidationInfo) -> float | None:
        return _odds(value, info)

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        if (self.closing_odds is None) != (self.closing_seen is None):
            raise ValueError("closing_odds and closing_seen go together")
        if self.player is not None and self.market in TEAM_MARKETS:
            raise ValueError(
                "a moneyline, a spread or a total is on a team: a player is for a prop"
            )
        return self


class Bet(BaseModel):
    """One bet. The closing fields are filled in later, by the closing-price capture."""

    model_config = ConfigDict(extra="forbid", frozen=True, str_strip_whitespace=True)

    # The bet's number in the log, counted from 1.
    id: Annotated[int, Field(ge=1)]
    placed: Moment
    # The tool covers the owner's own accounts, so a bet is at one of their books, among them
    # any whose prices are not read.
    book: LogBook
    sport: Text = NFL
    # The game in words, such as "Dallas Cowboys at Kansas City Chiefs".
    event: Text
    kickoff: Moment | None = None
    # The kind of wager: "h2h" for a moneyline, "spreads", "totals", "alternate_spreads"
    # and "alternate_totals" for a spread or a total at another number than the main line,
    # or any other name, such as "parlay". A moneyline, a spread, a total, an alternate
    # line and a player prop on a game looked up at the odds provider can be given a
    # closing price, and so can a parlay whose every leg is.
    market: Text
    # The side taken: a team, "Over" or "Under", or whatever describes another kind of bet.
    selection: Text
    # The player a prop is on, by his full name, such as "Patrick Mahomes". A moneyline, a
    # spread or a total is on a team, so it has none.
    player: Text | None = None
    # The line: the handicap for a spread, or the threshold for a total.
    point: Annotated[float, Field(allow_inf_nan=False)] | None = None
    # American odds, as the book listed them when the bet was placed, before any boost.
    odds: Annotated[float, Field(allow_inf_nan=False)]
    # A profit boost taken on the bet, in percent: 50 adds half again to what a win pays
    # beyond the stake. Many boosts cap the extra winnings, at `boost_cap` dollars.
    boost: Annotated[float, Field(gt=0, le=MAX_BOOST, allow_inf_nan=False)] | None = None
    boost_cap: Dollars | None = None
    stake: Dollars
    # A bonus bet costs nothing to place, and a win pays the profit without the stake.
    bonus_bet: bool = False
    result: Result = "open"
    # What the book paid back, stake included. It is worked out from the result unless it
    # is given, which a cash-out needs and a dead heat can use. A won bet's payout counts
    # its boost.
    payout: Annotated[float, Field(ge=0, allow_inf_nan=False), AfterValidator(to_cents)] | None = (
        None
    )
    settled: Moment | None = None
    # The odds provider's id for the game, which the closing-price capture looks it up by.
    event_id: str | None = None
    # The book's line and odds for the same side shortly before kickoff, the consensus
    # fair chance of that closing line, and when they were seen.
    closing_odds: Annotated[float, Field(allow_inf_nan=False)] | None = None
    closing_point: Annotated[float, Field(allow_inf_nan=False)] | None = None
    closing_fair: Annotated[float, Field(gt=0, lt=1)] | None = None
    closing_seen: Moment | None = None
    # How many legs a parlay has, and the ones matched to a game so far. A parlay gets a
    # closing price only once every leg is in, from the closes of its legs.
    leg_count: Annotated[int, Field(ge=2)] | None = None
    legs: Annotated[tuple[Leg, ...], BeforeValidator(parse_legs)] = ()
    notes: str = ""

    @field_validator("book", "result", mode="before")
    @classmethod
    def _as_a_spreadsheet_writes_it(cls, value: object) -> object:
        """Accept "FanDuel" for fanduel and "Cash out" for cash_out."""
        if isinstance(value, str):
            return "_".join(value.casefold().replace("-", " ").split())
        return value

    @field_validator("boost", mode="before")
    @classmethod
    def _percent(cls, value: object) -> object:
        """Accept "50%" for a 50% boost, as a spreadsheet may write it."""
        if isinstance(value, str):
            return value.strip().removesuffix("%").strip()
        return value

    @field_validator("odds", "closing_odds")
    @classmethod
    def _american(cls, value: float | None, info: ValidationInfo) -> float | None:
        return _odds(value, info)

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        if self.result == "open" and (self.payout is not None or self.settled is not None):
            raise ValueError("an open bet has no payout and no settled date")
        if self.result == "cash_out" and self.payout is None:
            raise ValueError("a cashed-out bet needs its payout")
        if self.result == "lost" and self.payout:
            raise ValueError("a lost bet pays nothing")
        if self.boost_cap is not None and self.boost is None:
            raise PydanticCustomError(
                CAP_WITHOUT_BOOST, "boost_cap caps a boost: give the boost too"
            )
        if (self.closing_odds is None) != (self.closing_seen is None):
            raise ValueError("closing_odds and closing_seen go together")
        if (self.leg_count is not None or self.legs) and not self.is_parlay:
            raise ValueError(f"only a bet logged with the market {PARLAY} has legs")
        if self.legs and self.leg_count is None:
            raise ValueError("a parlay with legs needs leg_count, the number of its legs")
        if self.leg_count is not None and len(self.legs) > self.leg_count:
            raise ValueError(f"the parlay has {self.leg_count} legs, and more are logged")
        return self

    @model_validator(mode="after")
    def _player_fits(self) -> Self:
        """A player is for a prop. A bet on a team names none, and nor does a parlay: each
        leg is matched with its own, so the parlay's would only read as if it were on him."""
        if self.player is not None and self.market in TEAM_MARKETS:
            raise ValueError(
                "a moneyline, a spread or a total is on a team: a player is for a prop"
            )
        if self.player is not None and self.is_parlay:
            raise ValueError(
                "a parlay has no player of its own: each leg names its player as it is matched"
            )
        return self

    @property
    def is_parlay(self) -> bool:
        return self.market.casefold() == PARLAY

    @property
    def price(self) -> float:
        """The decimal price the bet was placed at, before any boost."""
        return decimal_from_american(self.odds)

    @property
    def boost_extra(self) -> float:
        """What the boost adds to a win, within its cap. 0 for a bet without a boost."""
        if self.boost is None:
            return 0.0
        extra = self.stake * (self.price - 1.0) * self.boost / 100.0
        return extra if self.boost_cap is None else min(extra, self.boost_cap)

    @property
    def to_win(self) -> float:
        """What a win pays beyond the stake, boost included. A bonus bet wins the same."""
        return self.stake * (self.price - 1.0) + self.boost_extra

    @property
    def boosted_price(self) -> float:
        """The decimal price a win pays at once the boost is counted, for this stake."""
        return 1.0 + self.to_win / self.stake

    @property
    def is_open(self) -> bool:
        return self.result == "open"

    @property
    def cash_staked(self) -> float:
        """The owner's own money on the bet. A bonus bet puts none at risk."""
        return 0.0 if self.bonus_bet else self.stake

    @property
    def returned(self) -> float | None:
        """What the book paid back in cash, stake included. None while the bet is open."""
        if self.is_open:
            return None
        if self.payout is not None:
            return self.payout
        if self.result == "won":
            return self.to_win + self.cash_staked
        if self.result == "lost":
            return 0.0
        # A push or a void returns the stake. A bonus bet comes back as a bonus bet.
        return self.cash_staked

    @property
    def profit(self) -> float | None:
        """What the bet won or lost in cash. None while it is open."""
        returned = self.returned
        return None if returned is None else returned - self.cash_staked

    @property
    def counted_on(self) -> datetime:
        """The moment the result counts from: when it settled, or the nearest time known."""
        return self.settled or self.kickoff or self.placed
