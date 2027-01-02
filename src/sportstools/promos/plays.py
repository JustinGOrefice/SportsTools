"""The bets a promotion's report recommends, and those the smart bets list, as the bet log
takes them.

The report names a play and, where another book prices the other side, a hedge. The
owner places each by hand in a sportsbook's app, and the web app's Log this bet then
records it here, at the price and the stake the app gave. Nothing here places a bet.

Each kind of promotion marks its bet in the log in its own way. A profit boost is kept
beside the odds before it, with its cap, and a bonus bet is marked as one. The log holds
no refund and no reward, so a bet that earns either is an ordinary one there, and so is
one at a boosted price, whose odds are the boosted ones, and a hedge. Wagering that can be
spread over many bets is not one bet, so it is not logged from the report. A smart bet has
no promotion, so it is an ordinary bet too, with no note.
"""

import hashlib
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Literal

from sportstools.bets.models import PARLAY, TEAM_MARKETS
from sportstools.odds.consensus import alternates, at_two_prices, family
from sportstools.odds.maths import american_from_decimal, decimal_from_american
from sportstools.odds.models import BOOK_NAMES, OUTRIGHTS, Event
from sportstools.odds.names import name_key
from sportstools.promos.legs import Leg
from sportstools.promos.models import (
    AnyPromotion,
    BetAndGet,
    BonusBet,
    BoostedPrice,
    EarlyWin,
    KingOfTheCourt,
    ParlayBoost,
    ProfitBoost,
)
from sportstools.promos.optimizer import Recommendation
from sportstools.promos.report import bet_name, money, over_many_bets
from sportstools.promos.same_game import SameGameCheck
from sportstools.promos.valuation import parlay_price
from sportstools.smart_bets.finder import SmartBet

# Which of a promotion's bets one is: its best play, the first bet of the hedged use when
# that is a different bet, or the hedge.
Kind = Literal["play", "first", "hedge"]

# What the form says before anything else: what a press does and never does, and what the
# owner can change.
RECORDS_ONLY = (
    "Place the bet yourself in the sportsbook's app first. This only records it in your bet "
    "log: it places no bet and reaches no sportsbook. If the app gave you other odds or "
    "another stake, change them here."
)

# Why a play whose stake is wagering has no form.
MANY_BETS = (
    "There is no one bet to log here, since the wagering can be spread over several bets. Log "
    "each one you place with Add a bet, on the Bets page."
)

# How many hex digits of a play's hash its version keeps, as a bet's version does.
_VERSION_DIGITS = 16


@dataclass(frozen=True)
class Play:
    """One bet a report recommends, which the owner can log once it is placed."""

    # The promotion it is for. None for a smart bet, which is listed for its price alone.
    promotion: AnyPromotion | None
    kind: Kind
    # One bet, or a parlay's legs, one from each game, the first to kick off first.
    legs: tuple[Leg, ...]
    # The stake the report gives: cash, or the face value of a bonus bet. 0 for a smart bet
    # that is given none.
    stake: float

    @property
    def book(self) -> str:
        return self.legs[0].book

    @property
    def name(self) -> str:
        """The bet in words, without its price: Dallas Cowboys moneyline at FanDuel."""
        return f"{self._selection} at {BOOK_NAMES.get(self.book, self.book)}"

    @property
    def _selection(self) -> str:
        return " + ".join(bet_name(leg) for leg in self.legs)

    @property
    def odds(self) -> int:
        """The American odds the report shows, before any profit boost."""
        return american_from_decimal(parlay_price([leg.price for leg in self.legs]))

    @property
    def boost(self) -> float | None:
        """The profit boost the bet is placed with, in percent. None for none."""
        if self.kind == "hedge":
            return None
        if isinstance(self.promotion, ProfitBoost):
            return self.promotion.boost
        if isinstance(self.promotion, ParlayBoost):
            return self.promotion.boost_for(len(self.legs))
        return None

    @property
    def boost_cap(self) -> float | None:
        """The most the boost adds to a win, in dollars. None for no cap, or no boost."""
        if self.boost is None or not isinstance(self.promotion, ProfitBoost | ParlayBoost):
            return None
        return self.promotion.max_extra

    @property
    def bonus_bet(self) -> bool:
        return self.kind != "hedge" and isinstance(self.promotion, BonusBet)

    @property
    def note(self) -> str:
        """What the log notes beside the bet: its promotion, by the name it was entered with.
        Nothing for a smart bet, so that one typed in under Add a bet is known as the same."""
        if self.promotion is None:
            return ""
        name = " ".join(self.promotion.name.split())
        return f"hedge for {name}" if self.kind == "hedge" else name

    @property
    def version(self) -> str:
        """A short hash of the bet and of what it is logged with, which a page sends back, so
        a bet the report no longer recommends is not logged from there.

        The prices, the stake and the kickoff are left out: the owner gives what the app gave,
        and a game moved to another time is the same game. So is a line the book now shows as
        an alternate one, and a parlay whose legs kick off in another order.
        """
        sides = sorted(
            repr(
                (
                    leg.event.event_id,
                    family(self._market(leg)),
                    leg.outcome.name,
                    _player(leg),
                    leg.outcome.point,
                )
            )
            for leg in self.legs
        )
        marks = [self.book, self.note, self.boost, self.boost_cap, self.bonus_bet]
        text = repr([marks, sides])
        return hashlib.sha256(text.encode("utf-8")).hexdigest()[:_VERSION_DIGITS]

    @property
    def namesakes(self) -> dict[tuple[str, str], list[str]]:
        """The names of two players that only a suffix tells apart, as a father and a son, where
        the bet is on one of them, by the game's id and the market's `family`. The bet log goes by
        them to tell a bet on one from a bet on the other.

        They are two where one book lists both in the bet's own market, main or alternate. One
        book can write one player both ways in two markets, and a name logged for a bet in a
        market that has only the other is more likely his, with the suffix left out.
        """
        found: dict[tuple[str, str], set[str]] = {}
        for leg in self.legs:
            player = _player(leg)
            if not player:
                continue
            key, its_market = name_key(player), family(leg.market)
            by_book = [
                {
                    outcome.description
                    for market in book.markets
                    if family(market.key) == its_market
                    for outcome in market.outcomes
                    if outcome.description
                }
                for book in leg.event.books
            ]
            alike = {name for name in set[str]().union(*by_book) if name_key(name) == key}
            for listed in by_book:
                if len(both := listed & alike) > 1:
                    found.setdefault((leg.event.event_id, its_market), set()).update(both)
        return {market: sorted(names) for market, names in found.items()}

    def _market(self, leg: Leg) -> str:
        """The market the bet's own book shows it in, which its closing price is read from.

        It is the leg's own, but for a boosted price that names two markets: its leg is in
        the one the books it is valued against show it in, and its own book may show it in
        the other. Where the main market has it at two prices and the alternate one at one, it
        is the alternate: a bet in the main market closes from that alone, and no close is taken
        from two prices.
        """
        if self.kind == "hedge" or not isinstance(self.promotion, BoostedPrice):
            return leg.market
        book = leg.event.book(leg.book)
        bet = (leg.outcome.name, leg.outcome.point, leg.outcome.description)
        twice = {
            market.key: at_two_prices(market, outcome)
            for market in (book.markets if book else ())
            for outcome in market.outcomes
            if (outcome.name, outcome.point, outcome.description) == bet
        }
        named = self.promotion.market_keys
        market = next((key for key in (leg.market, *named) if key in twice), leg.market)
        other = alternates(market)
        if other in named and twice.get(market) and twice.get(other) is False:
            return other
        return market

    def logged_as(self) -> dict[str, object]:
        """The bet as the log's fields, on its game, but for its number and when it was
        placed. The odds and the stake are the report's, for the owner's own to replace.

        A parlay is logged with each leg matched to its game, so it can get a closing price
        from its legs' own. A leg in another sport than the first says which.
        """
        first = self.legs[0].event
        values: dict[str, object] = {
            "book": self.book,
            "sport": first.sport,
            "kickoff": first.kickoff,
            "odds": float(self.odds),
            "boost": self.boost,
            "boost_cap": self.boost_cap,
            "stake": round(self.stake, 2),
            "bonus_bet": self.bonus_bet,
            "notes": self.note,
        }
        if len(self.legs) == 1:
            return values | self._pick(self.legs[0])
        return values | {
            "event": " + ".join(_event_name(leg.event) for leg in self.legs),
            "market": PARLAY,
            "selection": self._selection,
            "leg_count": len(self.legs),
            "legs": [
                self._pick(leg)
                | {"kickoff": leg.event.kickoff}
                | ({} if leg.event.sport == first.sport else {"sport": leg.event.sport})
                for leg in self.legs
            ],
        }

    def _pick(self, leg: Leg) -> dict[str, object]:
        """What a bet and a parlay's leg both say of the side taken and its game."""
        return {
            "event": _event_name(leg.event),
            "event_id": leg.event.event_id,
            "market": self._market(leg),
            "selection": leg.outcome.name,
            "player": _player(leg),
            "point": leg.outcome.point,
        }

    def says(self) -> list[str]:
        """What the form that logs the bet says above its boxes."""
        return [RECORDS_ONLY, self._marked()]

    def _marked(self) -> str:
        """What of its promotion the bet is logged with, or what the log does not hold."""
        promotion = self.promotion
        if promotion is None or self.kind == "hedge":
            why = "" if promotion is None else ": a hedge has no promotion"
            return f"It is logged as an ordinary bet of your own money{why}."
        if self.boost is not None:
            cap = "" if self.boost_cap is None else f" (at most {money(self.boost_cap)} extra)"
            return (
                f"It is logged with its {self.boost:g}% profit boost{cap}, so give the odds as "
                "they are before the boost."
            )
        if isinstance(promotion, BonusBet):
            return "It is logged as a bonus bet, so none of your own money is counted on it."
        if isinstance(promotion, BoostedPrice):
            return (
                "It is logged at the boosted odds, with no boost beside them, so its "
                "closing-line value counts what the boost added."
            )
        if isinstance(promotion, EarlyWin):
            return (
                f"If its team goes up by {promotion.margin} and still loses, the book pays it as "
                "a win, so settle it as won."
            )
        what = "reward" if isinstance(promotion, BetAndGet | KingOfTheCourt) else "refund"
        return f"It is logged as an ordinary bet: the log does not hold the {what}."

    def outside_limits(self, odds: float, stake: float) -> str | None:
        """What to say of a bet logged with its boost, or as a bonus bet, at odds or a stake
        the promotion does not take, when the app may not have applied it. None when it is
        inside them, and for a bet with no such mark.

        It is logged all the same, because the log holds every bet placed.
        """
        promotion = self.promotion
        if self.bonus_bet and isinstance(promotion, BonusBet):
            most, mark = promotion.amount, "taken it as a bonus bet"
        elif self.boost is not None and isinstance(promotion, ProfitBoost | ParlayBoost):
            most, mark = promotion.max_stake, "applied the boost"
        else:
            return None
        outside = []
        if round(stake, 2) > round(most, 2):
            outside.append(f"Its stake is over the {money(most)} the promotion takes.")
        if not promotion.accepts(decimal_from_american(odds)):
            outside.append("Its odds are outside the promotion's limits.")
        if not outside:
            return None
        return (
            f"{' '.join(outside)} Check that the app has {mark}. If it has not, correct the bet "
            "with Correct bet, on the Bets page."
        )


def plays(recommendation: Recommendation) -> list[Play]:
    """Each bet a promotion's report recommends that is one bet to log, in the report's
    order: its best play, then the hedge, after the bet it hedges when that is another.

    None for a promotion with no play, or whose stake is wagering over many bets.
    """
    return list(_recommended(recommendation))


def _recommended(recommendation: Recommendation) -> Iterator[Play]:
    promotion = recommendation.promotion
    if over_many_bets(promotion):
        return
    best, hedged = recommendation.unhedged, recommendation.hedged
    if best is not None:
        yield Play(promotion, "play", best.legs, best.stake)
    if hedged is None or hedged.hedge is None or hedged.hedge_leg is None:
        return
    if best is None or best.legs != hedged.legs:
        yield Play(promotion, "first", hedged.legs, hedged.stake)
    yield Play(promotion, "hedge", (hedged.hedge_leg,), hedged.hedge.stake)


def same_game_play(promotion: ParlayBoost, found: SameGameCheck) -> Play:
    """A same-game parlay at a price checked, for what the form that logs it says and for the
    promotion's limits. What it is logged as is `report.log_values`: two legs or more are on
    one game, which the log names once."""
    return Play(promotion, "play", found.parlay.every_leg, found.stake)


def smart_play(bet: SmartBet) -> Play:
    """A bet the smart bets list, at the stake the list gives it."""
    return Play(None, "play", (bet.leg,), 0.0 if bet.stake is None else bet.stake.amount)


def not_logged(recommendation: Recommendation) -> str | None:
    """Why a promotion's play cannot be logged from the report. None when it can be, and for
    a promotion with no play."""
    if recommendation.unhedged is None or not over_many_bets(recommendation.promotion):
        return None
    return MANY_BETS


def _event_name(event: Event) -> str:
    """A game as the log names it, or for a futures bet its competition, which has no teams."""
    if event.home_team is None and event.away_team is None:
        return event.title or event.sport
    return f"{event.away_team or 'Away team'} at {event.home_team or 'home team'}"


def _player(leg: Leg) -> str | None:
    """The player a prop is on. A bet on a team, or on who wins a competition, has none."""
    return None if leg.market in TEAM_MARKETS | {OUTRIGHTS} else leg.outcome.description
