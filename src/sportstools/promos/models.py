"""Promotions, as the owner enters them in a file.

A sportsbook shows its promotions only to a logged-in customer, and this tool never logs
in to one, so each promotion is typed in by hand: its kind, its limits, its expiry and its
terms. The file is TOML, with one `[[promotion]]` table for each. `promos.example.toml`
shows every kind.

The file describes the owner's own accounts, so it stays out of the repository:
`promos.toml` is ignored by git.
"""

import math
import tomllib
from collections.abc import Iterable
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Annotated, ClassVar, Literal, Self, get_args
from zoneinfo import ZoneInfo

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    TypeAdapter,
    ValidationError,
    ValidationInfo,
    field_validator,
    model_validator,
)
from pydantic_core import PydanticCustomError

from sportstools.odds.maths import decimal_from_american
from sportstools.odds.models import (
    ALTERNATE_SPREADS,
    ALTERNATE_TOTALS,
    BETMGM,
    DRAFTKINGS,
    FANDUEL,
    FEATURED_MARKETS,
    MONEYLINE,
    OUTRIGHTS,
    Event,
    OwnerBook,
)
from sportstools.odds.names import closeness, name_holds
from sportstools.odds.the_odds_api import NBA, NFL
from sportstools.promos.early_win import (
    FEWEST_POINTS,
    MEASURED_SPORTS,
    MOST_POINTS,
    measured,
)
from sportstools.promos.night_leader import ENTRANTS, MEASURED_SPORT, POINTS_REBOUNDS_ASSISTS

# The owner bets in Pennsylvania, so a date or a time without a zone is Eastern time.
PENNSYLVANIA = ZoneInfo("America/New_York")
END_OF_DAY = time(23, 59, 59)

# The share of a bonus bet's face value counted as cash when a promotion pays out in
# bonus bets, as a percentage. It is a rule of thumb for a bonus bet played at long odds;
# a promotion can set its own with `bonus_bet_value`.
DEFAULT_BONUS_BET_VALUE = 70.0

# The owner's book that a promotion's hedge goes to, by the book the promotion is at. BetMGM's
# has none, and no other book's hedge goes there: its Pennsylvania terms count hedging with
# bonus funds as bonus abuse. ROADMAP.md, "Sportsbook terms", has what was read.
HEDGE_BOOKS: dict[OwnerBook, OwnerBook | None] = {
    FANDUEL: DRAFTKINGS,
    DRAFTKINGS: FANDUEL,
    BETMGM: None,
}

MIN_LEGS = 2

# A boost for a number of legs "or more" is tried at that number and at the next ones, this
# many in all. Each leg added gives more away to the book, so with one boost for every
# number the best parlay is seldom longer, and each number tried is one more search.
LEGS_TRIED = 3

# Which parlays a promotion takes: any, as most do, those from one game alone ("SGP"), or
# those across games alone.
ParlayType = Literal["any", "same_game", "across_games"]

Dollars = Annotated[float, Field(gt=0, allow_inf_nan=False)]
Percent = Annotated[float, Field(gt=0, allow_inf_nan=False)]
# A percentage that cannot pass 100, such as the share of a stake that is refunded.
Share = Annotated[float, Field(gt=0, le=100)]
AmericanOdds = Annotated[float, Field(allow_inf_nan=False)]


class PromoFileError(Exception):
    """The promotions file is missing, or something in it cannot be used."""


# The kinds of refusal of a promotion as a whole, whose words name the file's settings. The
# file's own refusals say them as they are, and the web app's form says each in words that
# name its boxes (`api/promo_form.py`).
FUTURES_KIND = "futures_kind"
FUTURES_KICKOFF = "futures_kickoff"
ODDS_ORDER = "odds_order"
KICKOFF_ORDER = "kickoff_order"
PARLAY_TYPE_ALONE = "parlay_type_alone"
SGP_PLUS_ALONE = "sgp_plus_alone"
SGP_PLUS_ACROSS = "sgp_plus_across"
FUTURES_PARLAY = "futures_parlay"
WAGERING_OR_PLAYTHROUGH = "wagering_or_playthrough"
REWARD_AND_BONUS = "reward_and_bonus"
REWARD_VALUE_ALONE = "reward_value_alone"
REWARD_WITHOUT_VALUE = "reward_without_value"
REWARD_BONUS_VALUE = "reward_bonus_value"
NO_REWARD = "no_reward"
WIN_AND_SEVERAL = "win_and_several"
NO_LEGS_BOOST = "no_legs_boost"
BOOST_BY_LEGS_AND_BOOST = "boost_by_legs_and_boost"
LEGS_AND_MIN_LEGS = "legs_and_min_legs"
NO_BOOST = "no_boost"
BOOSTED_NO_GAME = "boosted_no_game"
BOOSTED_SPORTS = "boosted_sports"
BOOSTED_NO_DAY = "boosted_no_day"
KING_NO_NIGHT = "king_no_night"
KING_LONG_NIGHT = "king_long_night"
KING_SOME_GAMES = "king_some_games"


# The markets a promotion can name: a game's featured markets, or a competition's futures.
PROMO_MARKETS = FEATURED_MARKETS | {OUTRIGHTS}
# The markets some kinds can name as well: a game's alternate spreads and totals.
ALTERNATE_MARKETS = frozenset({ALTERNATE_SPREADS, ALTERNATE_TOTALS})


def _teams(event: Event) -> str:
    """A game's two teams, for what was typed of one to be looked for in."""
    return f"{event.away_team or ''} {event.home_team or ''}".casefold()


class Promotion(BaseModel):
    """What every promotion carries: where it is, when it ends and what limits it.

    A promotion on a futures bet, who wins a competition, names the competition as its
    `sport`, by The Odds API's key such as "americanfootball_nfl_super_bowl_winner", and
    `markets = ["outrights"]`. Only the kinds that are one bet on one outcome take it.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    # Whether the kind can be played on a futures bet.
    takes_futures: ClassVar[bool] = False
    # Whether the kind can name a game's alternate spreads and totals beside its main markets.
    takes_alternates: ClassVar[bool] = False

    name: Annotated[str, Field(min_length=1)]
    # Bets are only ever recommended at the books the owner has accounts at.
    book: OwnerBook
    # The last moment the promotion can be used. Without one it lapses with `kickoff_to`,
    # or never.
    expires: AwareDatetime | None = None
    # The promotion's own terms, in the owner's words. They are shown with every
    # recommendation, because the tool checks only the limits below.
    terms: str = ""
    # The Odds API's name for the sport, or several of them for a promotion that covers
    # more than one, such as any fight in boxing or mixed martial arts.
    sport: str | tuple[str, ...] = NFL
    markets: tuple[str, ...] = tuple(sorted(FEATURED_MARKETS))
    # American odds, as the books show them: -200 means "-200 or longer".
    min_odds: AmericanOdds | None = None
    max_odds: AmericanOdds | None = None
    # Parts of team names. With any given, only games with a matching team count. On a
    # futures market, only the outcomes with a matching name.
    games: tuple[str, ...] = ()
    # The first and the last moment a game may kick off, for a promotion that is only for
    # the games of certain days. `expires` is when the bet has to be placed by, which says
    # nothing about when its game is played.
    kickoff_from: AwareDatetime | None = None
    kickoff_to: AwareDatetime | None = None

    @field_validator("expires", "kickoff_to", mode="before")
    @classmethod
    def _in_eastern_time(cls, value: object) -> object:
        if isinstance(value, datetime):
            return value if value.tzinfo else value.replace(tzinfo=PENNSYLVANIA)
        if isinstance(value, date):
            return datetime.combine(value, END_OF_DAY, PENNSYLVANIA)
        return value

    @field_validator("kickoff_from", mode="before")
    @classmethod
    def _from_the_start_of_the_day(cls, value: object) -> object:
        if isinstance(value, datetime):
            return value if value.tzinfo else value.replace(tzinfo=PENNSYLVANIA)
        if isinstance(value, date):
            return datetime.combine(value, time.min, PENNSYLVANIA)
        return value

    @field_validator("sport")
    @classmethod
    def _named_sports(cls, value: str | tuple[str, ...]) -> str | tuple[str, ...]:
        names = (value,) if isinstance(value, str) else value
        if not names or any(not name.strip() for name in names):
            raise ValueError("a sport needs a name, as The Odds API spells it")
        if len(set(names)) != len(names):
            raise ValueError("a sport is named twice")
        return value

    @field_validator("games")
    @classmethod
    def _named_games(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        # A blank is in every team's name, so it would take every game.
        if any(not name.strip() for name in value):
            raise ValueError("a team needs a name, or a part of one: take out any blank")
        return value

    @field_validator("markets")
    @classmethod
    def _priced_markets(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        markets = PROMO_MARKETS | ALTERNATE_MARKETS if cls.takes_alternates else PROMO_MARKETS
        if not value or not markets.issuperset(value):
            allowed = ", ".join(sorted(markets))
            raise ValueError(f"only these markets are priced so far: {allowed}")
        if OUTRIGHTS in value and len(set(value)) > 1:
            raise ValueError(
                'a futures market is a competition\'s alone: give markets = ["outrights"] '
                "with the competition as the sport, and no other market"
            )
        return tuple(sorted(set(value)))

    @model_validator(mode="after")
    def _futures_kind(self) -> Self:
        if not self.futures:
            return self
        if not self.takes_futures:
            raise PydanticCustomError(
                FUTURES_KIND,
                "only a profit boost, a bonus bet or a no-sweat bet can be used on a futures "
                "market",
            )
        if self.kickoff_from is not None or self.kickoff_to is not None:
            raise PydanticCustomError(
                FUTURES_KICKOFF,
                "a futures bet has no game to kick off: name the competition as the sport "
                "and leave out kickoff_from and kickoff_to",
            )
        return self

    @field_validator("min_odds", "max_odds")
    @classmethod
    def _american(cls, value: float) -> float:
        decimal_from_american(value)
        return value

    @model_validator(mode="after")
    def _odds_in_order(self) -> Self:
        low, high = self.min_price, self.max_price
        if low is not None and high is not None and low > high:
            raise PydanticCustomError(ODDS_ORDER, "min_odds is longer than max_odds")
        return self

    @model_validator(mode="after")
    def _kickoffs_in_order(self) -> Self:
        first, last = self.kickoff_from, self.kickoff_to
        if first is not None and last is not None and first > last:
            raise PydanticCustomError(KICKOFF_ORDER, "kickoff_from is after kickoff_to")
        return self

    @property
    def futures(self) -> bool:
        """Whether the promotion is for a futures bet: who wins a competition."""
        return OUTRIGHTS in self.markets

    @property
    def sports(self) -> tuple[str, ...]:
        """Every sport the promotion covers. Most cover one."""
        return (self.sport,) if isinstance(self.sport, str) else self.sport

    @property
    def valued_sports(self) -> tuple[str, ...]:
        """The sports the tool values the promotion in, and so reads its main markets for:
        every sport it covers, but for a kind measured in some sports alone."""
        return self.sports

    @property
    def prop_markets(self) -> tuple[str, ...]:
        """The markets it names that are read one game at a time: its player props and
        alternate lines. None for a kind that takes neither."""
        return tuple(market for market in self.markets if market not in PROMO_MARKETS)

    @property
    def main_markets(self) -> tuple[str, ...]:
        """The markets it names that are read for every game, or the competition, at once."""
        return tuple(market for market in self.markets if market in PROMO_MARKETS)

    def covers(self, kickoff: datetime) -> bool:
        """Whether a game that kicks off then is one of the promotion's games."""
        first, last = self.kickoff_from, self.kickoff_to
        return (first is None or kickoff >= first) and (last is None or kickoff <= last)

    def names(self, event: Event) -> bool:
        """Whether a game is one the promotion is for: by its teams and by its kickoff."""
        if not self.covers(event.kickoff):
            return False
        # A futures event has no teams. Its `games` pick from its outcomes: see `picks`.
        if not self.games or self.futures:
            return True
        return any(name_holds(_teams(event), game) for game in self.games)

    def picks(self, name: str) -> bool:
        """Whether an outcome of a futures market is one the promotion is for, by its name."""
        return not self.games or any(name_holds(name, game) for game in self.games)

    @property
    def min_price(self) -> float | None:
        """The shortest decimal price the promotion accepts."""
        return None if self.min_odds is None else decimal_from_american(self.min_odds)

    @property
    def max_price(self) -> float | None:
        """The longest decimal price the promotion accepts."""
        return None if self.max_odds is None else decimal_from_american(self.max_odds)

    @property
    def hedge_book(self) -> OwnerBook | None:
        """The owner's book a hedge goes to, or None when none is worked out."""
        return HEDGE_BOOKS[self.book]

    def active(self, now: datetime) -> bool:
        """Whether the promotion can still be used: its expiry has not passed, and nor has
        the last kickoff it allows, after which none of its games is left to bet on."""
        return all(end is None or now <= end for end in (self.expires, self.kickoff_to))

    def accepts(self, price: float) -> bool:
        """Whether a price is inside the promotion's odds limits."""
        low, high = self.min_price, self.max_price
        return (low is None or price >= low) and (high is None or price <= high)


class _PaysInBonusBets(Promotion):
    # What a dollar of bonus bets is counted as in cash, as a percentage.
    bonus_bet_value: Share = DEFAULT_BONUS_BET_VALUE


class BonusBet(Promotion):
    """A bet whose stake is not returned: a win pays only the profit.

    It is worth most at long odds, which a game's alternate lines have when its moneyline
    does not, so it can name them.
    """

    takes_futures: ClassVar[bool] = True
    takes_alternates: ClassVar[bool] = True

    kind: Literal["bonus_bet"]
    amount: Dollars


class _TakesProps(Promotion):
    """A kind that can name any market read one game at a time, player props among them, as
    well as its main markets.

    Props are named by The Odds API's keys, such as `player_pass_yds` and its alternate
    lines, `player_pass_yds_alternate`. A game's own alternate lines are
    `alternate_spreads` and `alternate_totals`, valued with its main spread and total.
    The main markets are read for every game at once. The others are read one game at a
    time, at a credit for each market in each game the promotion covers, so `games` and
    the kickoff window keep the cost down. Without them every game still to kick off is
    read, up to the command's `--max-credits`.
    """

    @field_validator("markets")
    @classmethod
    def _priced_markets(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        # The same name as the check every other kind keeps, so this one takes its place:
        # these kinds also take player prop markets.
        if not value or any(not name.strip() for name in value):
            raise ValueError("a market needs a name, as The Odds API spells it")
        if OUTRIGHTS in value and len(set(value)) > 1:
            raise ValueError(
                'a futures market is a competition\'s alone: give markets = ["outrights"] '
                "with the competition as the sport, and no other market"
            )
        return tuple(sorted(set(value)))


def _check_sgp_plus(parlay_type: ParlayType, *, sgp_plus: bool) -> None:
    """Refuse a boost that takes an SGP+ but no same-game parlay, which every SGP+ holds."""
    if sgp_plus and parlay_type == "across_games":
        raise PydanticCustomError(
            SGP_PLUS_ACROSS,
            'an SGP+ or SGPx holds a same-game parlay, which parlay_type = "across_games" '
            "leaves out: give one or the other",
        )


class ProfitBoost(_TakesProps):
    """A boost to the winnings of one bet.

    Besides the moneyline, the spread and the total, a profit boost can name player prop
    markets, for a boost on any player prop, and `alternate_spreads` and
    `alternate_totals`, for a boost that takes any line: see `_TakesProps`.

    Some boosts are for "a single, parlay or same-game parlay". `parlays = true` says so,
    and the best parlay is then weighed against the best single: see `as_parlay`. Its
    `min_odds` and `max_odds` are the whole bet's price, a parlay's included.
    """

    takes_futures: ClassVar[bool] = True

    kind: Literal["profit_boost"]
    # 30 is a 30% profit boost.
    boost: Percent
    max_stake: Dollars
    # The most the boost can add to the winnings, where the promotion caps it.
    max_extra: Dollars | None = None
    # Whether the boost also takes a parlay, and which parlays.
    parlays: bool = False
    parlay_type: ParlayType = "any"
    # Whether it takes an SGP+ or SGPx too: see `ParlayBoost`.
    sgp_plus: bool = False

    @model_validator(mode="after")
    def _parlays_allowed(self) -> Self:
        if self.sgp_plus and not self.parlays:
            raise PydanticCustomError(
                SGP_PLUS_ALONE, "sgp_plus is for a boost that takes parlays: add parlays = true"
            )
        _check_sgp_plus(self.parlay_type, sgp_plus=self.sgp_plus)
        if self.parlay_type != "any" and not self.parlays:
            raise PydanticCustomError(
                PARLAY_TYPE_ALONE,
                "parlay_type is for a boost that takes parlays: add parlays = true",
            )
        if self.parlays and self.futures:
            raise PydanticCustomError(
                FUTURES_PARLAY, "a futures bet is one outcome: leave out parlays"
            )
        return self

    def as_parlay(self) -> ParlayBoost:
        """The boost as it applies to a parlay: of two legs or more, at the same boost.

        Only for a boost that takes parlays. Every limit carries over, so the whole
        parlay's price is held to `min_odds` and `max_odds`.
        """
        if not self.parlays:
            raise ValueError(f"{self.name} takes no parlays")
        carried = {
            "kind": "parlay_boost",
            "name": self.name,
            "book": self.book,
            "expires": self.expires,
            "terms": self.terms,
            "sport": self.sport,
            "markets": self.markets,
            "min_odds": self.min_odds,
            "max_odds": self.max_odds,
            "games": self.games,
            "kickoff_from": self.kickoff_from,
            "kickoff_to": self.kickoff_to,
            "boost": self.boost,
            "min_legs": MIN_LEGS,
            "max_stake": self.max_stake,
            "max_extra": self.max_extra,
            "parlay_type": self.parlay_type,
            "sgp_plus": self.sgp_plus,
        }
        # A limit that is not set stays unset, as the file would leave it out.
        return ParlayBoost.model_validate(
            {setting: value for setting, value in carried.items() if value is not None}
        )


class NoSweat(_PaysInBonusBets):
    """A bet that is refunded if it loses. Also called a second-chance bet.

    Like a bonus bet it is worth most at long odds, so it can name a game's alternate lines.
    """

    takes_futures: ClassVar[bool] = True
    takes_alternates: ClassVar[bool] = True

    kind: Literal["no_sweat"]
    max_stake: Dollars
    # The share of a losing stake that comes back, as a percentage.
    refund: Share = 100.0
    refund_as: Literal["bonus_bet", "cash"] = "bonus_bet"

    @property
    def refund_value(self) -> float:
        """What the refund is worth in cash for each dollar staked."""
        share = self.refund / 100.0
        return share if self.refund_as == "cash" else share * self.bonus_bet_value / 100.0


class DepositMatch(Promotion):
    """A bonus for a deposit, released once enough has been wagered."""

    kind: Literal["deposit_match"]
    # The bonus in dollars.
    amount: Dollars
    # How much must be wagered: either in dollars, or as a multiple of the bonus.
    wagering: Dollars | None = None
    playthrough: Annotated[float, Field(gt=0, allow_inf_nan=False)] | None = None

    @model_validator(mode="after")
    def _one_requirement(self) -> Self:
        if (self.wagering is None) == (self.playthrough is None):
            raise PydanticCustomError(
                WAGERING_OR_PLAYTHROUGH, "give either wagering or playthrough"
            )
        return self

    @property
    def required_wagering(self) -> float:
        if self.wagering is not None:
            return self.wagering
        return self.amount * (self.playthrough or 0.0)


class BetAndGet(_PaysInBonusBets):
    """A qualifying bet that earns a reward: bonus bets, or something else.

    Most pay bonus bets: `bonus`, counted at `bonus_bet_value` of their face value. Some
    pay in something that is not a bet, such as a subscription. Those take `reward`, what
    it is, and `reward_value`, what it is worth to the owner in dollars, in place of
    `bonus`. That figure is the owner's own: a reward he would not have bought is worth
    less to him than its price, so the tool never guesses it.
    """

    kind: Literal["bet_and_get"]
    # The qualifying stake in dollars, or the amount to wager with `over_several_bets`.
    stake: Dollars
    # The bonus bets it earns, in dollars.
    bonus: Dollars | None = None
    # A reward that is not a bonus bet, in the owner's words, and what it is worth to him.
    reward: Annotated[str, Field(min_length=1)] | None = None
    reward_value: Dollars | None = None
    # Whether the bonus is paid only if the qualifying bet wins.
    requires_win: bool = False
    # Whether the stake may be wagered over more than one bet, as the terms of some count
    # the amount wagered and not a single bet.
    over_several_bets: bool = False

    @field_validator("reward")
    @classmethod
    def _reward_named(cls, value: str | None) -> str | None:
        if value is not None and not value.strip():
            raise ValueError(
                'say what the reward is, as in reward = "a month of a streaming service"'
            )
        return value if value is None else value.strip()

    @model_validator(mode="after")
    def _one_reward(self) -> Self:
        if self.reward is not None or self.reward_value is not None:
            if self.bonus is not None:
                raise PydanticCustomError(
                    REWARD_AND_BONUS,
                    "reward and reward_value take the place of bonus: give one or the other",
                )
            if self.reward is None:
                raise PydanticCustomError(
                    REWARD_VALUE_ALONE, 'reward_value needs the reward it is for: reward = "..."'
                )
            if self.reward_value is None:
                raise PydanticCustomError(
                    REWARD_WITHOUT_VALUE,
                    "give reward_value: what the reward is worth to you in dollars, "
                    "which can be less than its price",
                )
            if "bonus_bet_value" in self.model_fields_set:
                raise PydanticCustomError(
                    REWARD_BONUS_VALUE,
                    "bonus_bet_value is for bonus bets; a reward that is not one is counted "
                    "at reward_value",
                )
        elif self.bonus is None:
            raise PydanticCustomError(
                NO_REWARD,
                "give bonus, the bonus bets it earns, or reward and reward_value for a "
                "reward that is not a bonus bet",
            )
        return self

    @model_validator(mode="after")
    def _one_bet_to_win(self) -> Self:
        if self.requires_win and self.over_several_bets:
            raise PydanticCustomError(
                WIN_AND_SEVERAL,
                "requires_win is for one qualifying bet, and over_several_bets spreads the "
                "stake over more than one: give one or the other",
            )
        return self

    @property
    def bonus_value(self) -> float:
        """What the reward is worth in dollars: bonus bets at their share of face value, or
        a reward that is not a bonus bet at the owner's own value for it."""
        if self.reward_value is not None:
            return self.reward_value
        return (self.bonus or 0.0) * self.bonus_bet_value / 100.0


Legs = Annotated[int, Field(ge=MIN_LEGS)]


class _Parlay(Promotion):
    # `min_odds` and `max_odds` are the whole parlay's price, as in "total odds +300 or
    # longer". This is the shortest odds a leg may have, in American odds.
    min_leg_odds: AmericanOdds | None = None
    max_stake: Dollars

    @field_validator("min_leg_odds")
    @classmethod
    def _american_leg(cls, value: float) -> float:
        decimal_from_american(value)
        return value

    @property
    def min_leg_price(self) -> float | None:
        return None if self.min_leg_odds is None else decimal_from_american(self.min_leg_odds)


class ParlayBoost(_Parlay, _TakesProps):
    """A boost to the winnings of a parlay.

    Most boosts are for one number of legs: `boost` and `legs`, or `min_legs` in place of
    `legs` for that many legs or more. Some grow with each leg, such as 5% on two legs up
    to 105%, and take `boost_by_legs` in their place, as in `{ 2 = 5, 3 = 10, 4 = 20 }`.
    The largest number given counts for any parlay longer than it.

    `parlay_type` says which parlays the boost takes: "any", "same_game" for legs from one
    game alone, or "across_games" for one leg from each game.

    `sgp_plus` says it also takes a same-game parlay with legs from other games in the same
    bet, which FanDuel and BetMGM call SGP+ and DraftKings SGPx. The number of legs then
    counts every selection, whichever game it is from.

    `markets` may name player props, as a profit boost's can. A prop is then a leg of
    its own, and in a two-leg same-game parlay it is paired with its game's total and
    sides.
    """

    kind: Literal["parlay_boost"]
    # The boost, as a percentage, and how many legs the parlay needs.
    boost: Percent | None = None
    legs: Legs | None = None
    # The fewest legs, for a boost on that many legs or more.
    min_legs: Legs | None = None
    # The boost for each number of legs, for a boost that grows with the legs.
    boost_by_legs: dict[Legs, Percent] | None = None
    max_extra: Dollars | None = None
    parlay_type: ParlayType = "any"
    sgp_plus: bool = False

    @field_validator("boost_by_legs")
    @classmethod
    def _some_legs(cls, value: dict[int, float] | None) -> dict[int, float] | None:
        if value is not None and not value:
            raise PydanticCustomError(
                NO_LEGS_BOOST, "give a boost for at least one number of legs, as in { 2 = 5 }"
            )
        return value if value is None else dict(sorted(value.items()))

    @model_validator(mode="after")
    def _sgp_plus_allowed(self) -> Self:
        _check_sgp_plus(self.parlay_type, sgp_plus=self.sgp_plus)
        return self

    @model_validator(mode="after")
    def _one_boost(self) -> Self:
        if self.boost_by_legs is not None:
            if (self.boost, self.legs, self.min_legs) != (None, None, None):
                raise PydanticCustomError(
                    BOOST_BY_LEGS_AND_BOOST,
                    "boost_by_legs takes the place of boost, legs and min_legs: give one or "
                    "the other",
                )
        elif self.legs is not None and self.min_legs is not None:
            raise PydanticCustomError(
                LEGS_AND_MIN_LEGS,
                "legs is that many legs exactly and min_legs that many or more: give one",
            )
        elif self.boost is None or (self.legs is None and self.min_legs is None):
            raise PydanticCustomError(
                NO_BOOST,
                "give boost with legs or min_legs, or boost_by_legs for a boost that grows "
                "with the legs",
            )
        return self

    @property
    def schedule(self) -> tuple[tuple[int, float], ...]:
        """Each number of legs the boost is tried at, with its boost as a percentage, fewest
        first. A boost for `min_legs` or more is tried at `LEGS_TRIED` numbers of legs."""
        if self.boost_by_legs is not None:
            return tuple(self.boost_by_legs.items())
        boost = self.boost or 0.0
        if self.min_legs is not None:
            return tuple((legs, boost) for legs in range(self.min_legs, self.min_legs + LEGS_TRIED))
        return ((self.legs or MIN_LEGS, boost),)

    @property
    def grows(self) -> bool:
        """Whether the boost is given by the number of legs."""
        return self.boost_by_legs is not None

    @property
    def open_ended(self) -> bool:
        """Whether the boost counts for a parlay longer than the most legs it is tried at:
        one that grows with the legs, or one for `min_legs` or more."""
        return self.grows or self.min_legs is not None

    def boost_for(self, legs: int) -> float | None:
        """The boost a parlay of this many legs earns, as a percentage. None for none.

        In a boost that grows with the legs, the largest number given counts for any
        parlay longer than it, and a boost for `min_legs` or more counts for any parlay
        that long or longer.
        """
        schedule = dict(self.schedule)
        most = max(schedule)
        return schedule[most] if self.open_ended and legs > most else schedule.get(legs)


class ParlayInsurance(_Parlay, _PaysInBonusBets):
    """A parlay that is refunded when exactly one leg loses."""

    kind: Literal["parlay_insurance"]
    # How many legs the parlay needs.
    legs: Legs
    refund: Share = 100.0

    @property
    def refund_value(self) -> float:
        """What the refund is worth in cash for each dollar staked."""
        return self.refund / 100.0 * self.bonus_bet_value / 100.0


class BoostedPrice(Promotion):
    """One named bet at a price the book has raised, such as a player to reach a number.

    Every other kind is given a rule and finds its own best bet. This one is told its bet:
    the game, the market, the side, the line and, for a prop, the player. The price is
    the promotion's, so what is read is what the books pay for the same bet without it.

    It is valued only when `kickoff_to` gives the day of its game: see `dated`.
    """

    kind: Literal["boosted_price"]
    # The boosted price, in American odds.
    odds: AmericanOdds
    max_stake: Dollars
    # The market the bet is in, by The Odds API's key, such as "player_points". Two can be
    # named when books show the line in either, such as a player's points and their
    # alternate lines. Each one costs a credit for the game.
    market: str | tuple[str, ...]
    # The side: a team, or "Over", "Under", "Yes" or "No".
    pick: Annotated[str, Field(min_length=1)]
    # The line: 29.5 for "30 or more".
    point: Annotated[float, Field(allow_inf_nan=False)] | None = None
    # The player a prop is about, or part of his name.
    player: str | None = None

    @field_validator("odds")
    @classmethod
    def _american_price(cls, value: float) -> float:
        decimal_from_american(value)
        return value

    @field_validator("market")
    @classmethod
    def _named_markets(cls, value: str | tuple[str, ...]) -> str | tuple[str, ...]:
        names = (value,) if isinstance(value, str) else value
        if not names or any(not name.strip() for name in names):
            raise ValueError("a market needs a name, as The Odds API spells it")
        if len(set(names)) != len(names):
            raise ValueError("a market is named twice")
        return value

    @field_validator("pick", "player")
    @classmethod
    def _not_blank(cls, value: str | None) -> str | None:
        # A blank fits either team, and every player.
        if value is not None and not value.strip():
            raise ValueError("it cannot be blank")
        return value

    @model_validator(mode="after")
    def _names_its_game(self, info: ValidationInfo) -> Self:
        # Every game read costs a credit for each market, so the bet's game is asked for.
        if not self.games:
            raise PydanticCustomError(
                BOOSTED_NO_GAME,
                'a boosted price needs its game: games = ["part of a team\'s name"]',
            )
        if len(self.sports) > 1:
            raise PydanticCustomError(
                BOOSTED_SPORTS, "a boosted price is on one game, so it names one sport"
            )
        # One already in the file with its expiry alone is kept, so that the rest of the file
        # can still be read, and the report asks for the day. A new one is not added without.
        if not self.dated and (self.expires is None or info.context == _NEW):
            raise PydanticCustomError(
                BOOSTED_NO_DAY,
                "a boosted price needs the day of its game: kickoff_to = 2026-12-13",
            )
        return self

    @property
    def dated(self) -> bool:
        """Whether the promotion gives the day of its game, without which it is not valued.

        A team's name fits its next game as well as this one. A finished game leaves the
        list while the promotion can still be active, so without the day the bet would pass
        to the next game. The expiry does not say it: the team can play again before then,
        and a boost can expire before the day of its game.
        """
        return self.kickoff_to is not None

    def its_game(self, events: Iterable[Event]) -> Event | None:
        """The one game the bet is on, among a sport's games. None when there is none.

        A team's name fits every game it has to play. The bet is on one of them: the first
        to kick off, which is how `bets add --game` takes a team's name too, and a kickoff
        window chooses a later one. A game in play is still listed and still the bet's
        game, so the caller asks whether it has started: the bet does not pass to the
        team's next game when this one kicks off. The game with the most of the teams named
        goes first, and then the one whose team's name is nearest to what was typed, by
        `closeness`: another that holds it is another team.
        """

        def nearest(event: Event) -> tuple[int, float]:
            names = (event.away_team or "", event.home_team or "")
            near = [
                min(
                    (each for name in names if (each := closeness(name, game)) is not None),
                    default=math.inf,
                )
                for game in self.games
            ]
            return near.count(math.inf), min(near)

        games = [event for event in events if self.names(event)]
        return min(games, key=lambda event: (nearest(event), event.kickoff), default=None)

    @property
    def price(self) -> float:
        """The boosted price, as a decimal price."""
        return decimal_from_american(self.odds)

    @property
    def market_keys(self) -> tuple[str, ...]:
        """Every market the bet is looked for in."""
        return (self.market,) if isinstance(self.market, str) else self.market


class EarlyWin(Promotion):
    """A moneyline paid as a win once its team leads by `margin` points at any point in the
    game, overtime included, or wins at the end: Early Win, which FanDuel and DraftKings
    both run. FanDuel's is "10 up to win"; DraftKings' margin may differ.

    It is worth the chance the team gets that far ahead and still loses, on top of the
    moneyline's own chance. That was measured for the NBA alone, for margins of 5 to 20
    points (`promos/early_win.py`), so those are the margins it takes and the NBA is its
    sport unless another is named. A promotion for another sport is kept, and the report
    says the tool does not value it there.
    """

    kind: Literal["early_win"]
    # The lead, in points, that settles the bet as a win.
    margin: int
    max_stake: Dollars
    sport: str | tuple[str, ...] = NBA
    markets: tuple[str, ...] = (MONEYLINE,)

    @field_validator("margin")
    @classmethod
    def _measured_margin(cls, value: int) -> int:
        if not measured(value):
            raise ValueError(
                f"Early Win was measured for leads of {FEWEST_POINTS} to {MOST_POINTS} points, "
                f"not {value}"
            )
        return value

    @field_validator("markets")
    @classmethod
    def _priced_markets(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        # The same name as the check every other kind keeps, so this one takes its place.
        if set(value) != {MONEYLINE}:
            raise ValueError(f'Early Win is on moneylines alone: markets = ["{MONEYLINE}"]')
        return (MONEYLINE,)

    @property
    def valued_sports(self) -> tuple[str, ...]:
        """The sports it covers that Early Win was measured for, the only ones it is valued
        in, and so the only ones whose prices are read for it."""
        return tuple(sport for sport in self.sports if sport in MEASURED_SPORTS)


# The longest a night of games can be: a whole day, given as its first and last moment.
ONE_NIGHT = timedelta(days=1)


class KingOfTheCourt(_PaysInBonusBets):
    """A qualifying bet on an NBA player that earns a share of a pool of bonus bets when he
    has the night's most points, rebounds and assists: DraftKings' King of the Court.

    The bet itself need not win. It can be on any of the player's props, and the tool looks
    for the cheapest among his points, rebounds and assists lines, the market his chance of
    leading comes from: see `promos/night_leader.py`. That chance is against every player of
    the night, so the promotion names the night and never some of its games.

    Nobody knows before the games how many people will share the pool, so `entrants` is an
    estimate. A bigger stake earns no bigger share, so `stake` is the smallest that qualifies.
    """

    kind: Literal["king_of_the_court"]
    # The qualifying stake in dollars.
    stake: Dollars
    # The bonus bets shared out, in dollars.
    pool: Dollars
    # How many people are taken to enter, each with one qualifying bet.
    entrants: Annotated[int, Field(gt=0)] = ENTRANTS
    sport: str | tuple[str, ...] = MEASURED_SPORT
    markets: tuple[str, ...] = (POINTS_REBOUNDS_ASSISTS,)

    @field_validator("sport")
    @classmethod
    def _named_sports(cls, value: str | tuple[str, ...]) -> str | tuple[str, ...]:
        # The same name as the check every other kind keeps, so this one takes its place.
        if value not in (MEASURED_SPORT, (MEASURED_SPORT,)):
            raise ValueError(f'King of the Court is on the NBA alone: sport = "{MEASURED_SPORT}"')
        return MEASURED_SPORT

    @field_validator("markets")
    @classmethod
    def _priced_markets(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        if set(value) != {POINTS_REBOUNDS_ASSISTS}:
            raise ValueError(
                "a player's chance of leading is read from one market: "
                f'markets = ["{POINTS_REBOUNDS_ASSISTS}"]'
            )
        return (POINTS_REBOUNDS_ASSISTS,)

    @model_validator(mode="after")
    def _one_whole_night(self) -> Self:
        if self.kickoff_from is None or self.kickoff_to is None:
            raise PydanticCustomError(
                KING_NO_NIGHT,
                "King of the Court is for one night: give its day as both kickoff_from and "
                "kickoff_to",
            )
        if self.kickoff_to - self.kickoff_from > ONE_NIGHT:
            raise PydanticCustomError(
                KING_LONG_NIGHT,
                "King of the Court is for one night, so kickoff_from and kickoff_to are no more "
                "than a day apart",
            )
        if self.games:
            raise PydanticCustomError(
                KING_SOME_GAMES,
                "King of the Court goes to the leader of the whole night: leave out games",
            )
        return self


type AnyPromotion = (
    BonusBet
    | ProfitBoost
    | NoSweat
    | DepositMatch
    | BetAndGet
    | ParlayBoost
    | ParlayInsurance
    | BoostedPrice
    | EarlyWin
    | KingOfTheCourt
)


# Each kind of promotion by its `kind`, as the file names it.
KINDS: dict[str, type[Promotion]] = {
    get_args(model.model_fields["kind"].annotation)[0]: model
    for model in get_args(AnyPromotion.__value__)
}

OnePromotion = Annotated[AnyPromotion, Field(discriminator="kind")]

_ONE = TypeAdapter[AnyPromotion](OnePromotion)

# What the checks are told of a promotion being added, which the file does not hold yet.
_NEW = "new"


class _File(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    promotion: tuple[OnePromotion, ...] = ()


def parse_promotions(text: str) -> list[AnyPromotion]:
    """The promotions in the text of a promotions file."""
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as error:
        raise PromoFileError(f"the promotions file is not valid TOML: {error}") from None
    try:
        return list(_File.model_validate(data).promotion)
    except ValidationError as error:
        raise PromoFileError(_problems(data, error)) from None


def validate_promotion(settings: object) -> AnyPromotion:
    """One new promotion from its settings, as a `[[promotion]]` table of the file holds them.

    A promotion that cannot be used raises pydantic's `ValidationError`, whose problems
    are placed under the kind it was checked as, or nowhere when the kind itself is wrong.
    """
    return _ONE.validate_python(settings, context=_NEW)


def load_promotions(path: Path) -> list[AnyPromotion]:
    """The promotions in a file."""
    return parse_promotions(read_promotions_file(path))


def read_promotions_file(path: Path) -> str:
    """The text of a promotions file."""
    try:
        return path.read_text(encoding="utf-8")
    except FileNotFoundError:
        raise PromoFileError(
            f"there is no promotions file at {path}. Copy promos.example.toml to promos.toml "
            "and enter your own, or pass --file."
        ) from None
    except (OSError, UnicodeDecodeError) as error:
        raise PromoFileError(
            f"the promotions file at {path} could not be read ({type(error).__name__})"
        ) from None


def _problems(data: object, error: ValidationError) -> str:
    """Each problem with the file, naming the promotion and the setting at fault."""
    entries = data.get("promotion") if isinstance(data, dict) else None
    lines = []
    for issue in error.errors():
        location = [part for part in issue["loc"] if not _is_kind_tag(part)]
        where = "the promotions file"
        if len(location) > 1 and location[0] == "promotion" and isinstance(location[1], int):
            index = location[1]
            entry = entries[index] if isinstance(entries, list) and index < len(entries) else None
            name = entry.get("name") if isinstance(entry, dict) else None
            where = f"promotion {index + 1}" + (f" ({name})" if isinstance(name, str) else "")
            location = location[2:]
        setting = ".".join(str(part) for part in location)
        message = issue["msg"].removeprefix("Value error, ")
        lines.append(f"{where}: {setting + ': ' if setting else ''}{message}")
    return "the promotions file has problems:\n  " + "\n  ".join(lines)


def _is_kind_tag(part: object) -> bool:
    """Whether a part of an error's location is the kind pydantic matched, not a setting."""
    return isinstance(part, str) and part in KINDS
