"""The bets priced better than fair value at the owner's books, and a stake for each.

The fair chance of an outcome is the consensus of the books that price its line, with each
book's margin removed: the same figure the promotions use. A price at one of the
owner's books that pays more than that chance warrants has a positive expected value, which
is its edge. Most prices have none, so a short or empty list is the normal result, and
every edge found is a small estimate that rests on the other books being right.

A whole-number spread or total can land on the line, and the bet is then a push: the
stake comes back. The books' prices leave a push out, so the fair chance is the chance to
win if the bet is not a push, and the edge is counted on the rest: see `SmartBet.edge`.

A player prop is read one game at a time, and its fair chance is the consensus across
its market and the alternate lines beside it, as the promotions value one: a book that
shows the line with one side counts by an estimate, which the bet says.

A stake is a fraction of the Kelly amount, held to the limits it is given. The limits are
plain figures here. The bankroll rules that set them belong to the bet log.

Bets are only ever listed at the owner's books; `typed_price.py` judges a price typed in at
any book whose bets the log takes. The tool lists and the owner places
every bet by hand.
"""

import math
from collections.abc import Collection, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime
from typing import Literal

from sportstools.bets.models import to_cents, whole_cents
from sportstools.odds.consensus import (
    TRUSTED_BOOKS,
    FairChance,
    Selection,
    at_two_prices,
    fair_chances,
    family,
    family_chances,
    selection,
)
from sportstools.odds.maths import (
    MarginMethod,
    edge,
    kelly_fraction,
    kelly_stake,
    price_from_probability,
)
from sportstools.odds.models import OWNER_BOOKS, SPREADS, Event
from sportstools.odds.names import one_spelling
from sportstools.odds.pa_markets import PaMarkets
from sportstools.odds.the_odds_api import NBA, NCAAB, NCAAF, NHL
from sportstools.promos.legs import Leg
from sportstools.smart_bets.pushes import GamePushes, PushChance, PushLookup, whole

# The smallest edge worth listing. Below it an edge is lost in the error of the estimate.
DEFAULT_MIN_EDGE = 0.01

# A line counts only when this many books price it. Fewer make a consensus of the owner's
# book and one or two others, which says little about the market.
DEFAULT_MIN_BOOKS = TRUSTED_BOOKS

# The share of the Kelly amount to stake. Full Kelly assumes the fair chance is exactly
# right, and a quarter of it gives up little growth for far smaller swings when it is not.
DEFAULT_KELLY_FRACTION = 0.25

# The maximum stake when only a budget is given, as a share of the budget.
DEFAULT_MAX_STAKE_SHARE = 0.02

# An edge this large is rarely real. It usually means one book's price is out of date.
SUSPECT_EDGE = 0.05

# The sports that play on until one team wins, so no game ends level and a spread of 0
# cannot be a push.
NO_TIES = frozenset({NBA, NCAAB, NCAAF, NHL})

# What held a stake below the fraction of the Kelly amount.
Limit = Literal["max_stake", "game", "budget", "loss_limit"]


@dataclass(frozen=True)
class StakeLimits:
    """The bankroll rules a stake is held to, in dollars.

    `budget` is the money set aside for betting, which the Kelly amount is a share of and
    which the stakes of one list never add up to more than. `max_stake` is the most to
    put on one bet, and on one game. `loss_room` is what a loss limit still allows to be
    lost, which the stakes of one list never add up to more than either; it is None when
    there is no loss limit. `on_games` is the owner's own money already on open bets, by
    the odds provider's id for each game, which counts toward that game's maximum stake. A
    parlay is there whole on each game its legs are matched to.
    `smart_bets/rules.py` builds one of these from the bet log and the bankroll rules, or a
    budget given in their place; nothing here reads a file or a setting.
    """

    budget: float
    max_stake: float
    loss_room: float | None = None
    on_games: Mapping[str, float] = field(default_factory=dict)

    def __post_init__(self) -> None:
        amounts = [("budget", self.budget), ("maximum stake", self.max_stake)]
        if self.loss_room is not None:
            amounts.append(("room before a loss limit", self.loss_room))
        for name, amount in amounts:
            if not math.isfinite(amount) or amount <= 0.0:
                raise ValueError(f"a {name} is an amount above zero, not {amount!r}")
        for game, amount in self.on_games.items():
            if not math.isfinite(amount) or amount < 0.0:
                raise ValueError(f"the money on game {game} is zero or more, not {amount!r}")

    @classmethod
    def for_budget(cls, budget: float, max_stake: float | None = None) -> StakeLimits:
        """The limits for a budget, with the default maximum stake when none is given."""
        return cls(budget, budget * DEFAULT_MAX_STAKE_SHARE if max_stake is None else max_stake)

    def on_game(self, game: str) -> float:
        """The owner's own money already on open bets on a game."""
        return self.on_games.get(game, 0.0)


@dataclass(frozen=True)
class Stake:
    """What to put on a bet, in dollars."""

    # The stake, rounded down to the cent. Zero when a limit leaves nothing for the bet.
    amount: float
    # The fraction of the Kelly amount, before any limit.
    wanted: float
    # The limit that held the stake below `wanted` to the cent, if one did.
    held_by: Limit | None = None


@dataclass(frozen=True)
class SmartBet:
    """A price beside its fair chance: one at a book of the owner's that beats the fair price, as
    `find_bets` lists them, or any price typed in, as `typed_price.judge` makes one."""

    leg: Leg
    # The same bet at each other book of the owner's that prices the same line, best price
    # first. None is better than the leg's.
    others: tuple[Leg, ...] = ()
    # None until `size_stakes` has been given the limits.
    stake: Stake | None = None
    # The chance the bet is a push, when its line can be one and the chance is known.
    push: PushChance | None = None
    # The bet's number in the owner's bet log, when the list was asked to look and it is there.
    logged: int | None = None

    @property
    def can_push(self) -> bool:
        """Whether the line is a whole number, which the result can land on."""
        point = self.leg.outcome.point
        if point == 0 and family(self.leg.market) == SPREADS:
            return self.leg.event.sport not in NO_TIES
        return whole(point)

    @property
    def push_chance(self) -> float:
        """The chance of a push, or 0 when it cannot be one or the chance is not known."""
        return 0.0 if self.push is None else self.push.probability

    @property
    def win_chance(self) -> float:
        """The chance the bet wins. The fair chance is the chance to win if it is not a push."""
        return self.leg.probability * (1.0 - self.push_chance)

    @property
    def lose_chance(self) -> float:
        return (1.0 - self.leg.probability) * (1.0 - self.push_chance)

    @property
    def edge(self) -> float:
        """The expected profit for each dollar staked, if the fair chance is right.

        A push returns the stake and makes nothing either way, so the edge is earned on
        the rest alone: the edge without a push, times the chance it is not one.
        """
        return edge(self.leg.price, self.leg.probability) * (1.0 - self.push_chance)

    @property
    def fair_price(self) -> float:
        """The price at which the bet would break even. A push does not move it."""
        return price_from_probability(self.leg.probability)

    @property
    def kelly(self) -> float:
        """The share of a bankroll that full Kelly stakes on the bet.

        A push does not change it: with a chance p to win, l to lose and the rest to push
        at a profit of b for each dollar, Kelly stakes (b p - l) / (b (p + l)), and p and l
        are the fair chance and its other side, each times the same chance of no push,
        which cancels.
        """
        return kelly_fraction(self.leg.price, self.leg.probability)

    @property
    def suspect(self) -> bool:
        """Whether the edge is large enough to doubt the prices it comes from."""
        return self.edge >= SUSPECT_EDGE


def find_bets(  # noqa: PLR0913 - every argument after `now` is a keyword with a default
    events: Iterable[Event],
    now: datetime,
    *,
    min_edge: float = DEFAULT_MIN_EDGE,
    min_books: int = DEFAULT_MIN_BOOKS,
    method: MarginMethod = "power",
    offered: PaMarkets | None = None,
    props: Collection[str] = (),
    pushes: PushLookup | None = None,
) -> list[SmartBet]:
    """Every bet at the owner's books with an edge of `min_edge` or more, largest first.

    Games that have kicked off are left out, because their prices are in-play prices. An
    outcome more than one of them prices on the same line is listed once, at the best price. One
    that a market of a book has at two prices has none there (`at_two_prices`). The
    fair chance is the consensus of every book read, the owner's own included, so a price
    has to beat an average that it is itself part of.

    `props` are the player prop markets read, by The Odds API's keys, alternates
    included. Their fair chance is `family_chances`: each book once, by its line in full,
    or else by the estimate from the nearest line it prices in full. A player two books spell
    differently is one player, by the name the first of the owner's books to price them gives,
    in the order of `OWNER_BOOKS`.

    With `pushes`, a bet on a whole-number line has its edge counted with the chance of a
    push, before `min_edge` is applied. A spread's chance goes by its game's own spread, as
    `GamePushes` has it. Without `pushes`, or where the chance is not known, the bet is listed
    as one that can push.

    With `offered`, a price at one of the owner's books counts only when the Pennsylvania
    markets list has its market at that book for the sport. Every book's price still
    counts toward the fair chance.
    """
    if not math.isfinite(min_edge) or min_edge < 0.0:
        raise ValueError(f"the smallest edge to list is zero or more, not {min_edge!r}")
    games = [one_spelling(event, *OWNER_BOOKS) for event in events if not event.started(now)]
    chances = fair_chances(games, method)
    if props:
        chances |= family_chances(games, props, method)
    counted = None if pushes is None else GamePushes(pushes, chances)
    found: dict[Selection, list[Leg]] = {}
    for chosen, leg in _owner_legs(games, chances, min_books, offered, props):
        found.setdefault(chosen, []).append(leg)
    bets = []
    for legs in found.values():
        # The sort is stable, so the owner's books keep their order at the same price. A
        # book can show a prop's line in its main and its alternate market: only its best
        # price counts, so each other price named is another book's.
        by_book: dict[str, Leg] = {}
        for leg in sorted(legs, key=lambda leg: -leg.price):
            by_book.setdefault(leg.book, leg)
        best, *rest = by_book.values()
        bet = SmartBet(best, tuple(rest))
        # A push only lowers an edge, so a line already below the floor needs no chance.
        if bet.edge >= min_edge and counted is not None and bet.can_push:
            bet = replace(bet, push=counted.chance(best.event, best.market, best.outcome))
        if bet.edge >= min_edge:
            bets.append(bet)
    return sorted(bets, key=_order)


def size_stakes(
    bets: Sequence[SmartBet],
    limits: StakeLimits,
    fraction: float = DEFAULT_KELLY_FRACTION,
) -> list[SmartBet]:
    """The bets, each with a stake of `fraction` of its Kelly amount, inside the limits.

    The bets are taken in the order given, which is largest edge first from `find_bets`.
    No bet is staked more than the maximum stake. Bets on one game tend to win or lose
    together, so between them they share one maximum stake, and the owner's open bets on
    the game count toward it. The stakes of the whole list
    never add up to more than the budget, or than the room before a loss limit: if every
    bet on the list lost, the limit would still hold. A bet that a limit leaves nothing
    for keeps its place with a stake of zero.

    A bet known to be in the log keeps its place with no stake and takes no room: the limits
    count its money already, and what they leave is for the bets not placed yet.
    """
    # Every limit and stake is in whole cents here, so a stake that comes to exactly what a
    # limit leaves is not held by it.
    most = whole_cents(limits.max_stake)
    budget_left = whole_cents(limits.budget)
    loss_left = math.inf if limits.loss_room is None else whole_cents(limits.loss_room)
    left_by_game: dict[str, float] = {}
    sized = []
    for bet in bets:
        if bet.logged is not None:
            sized.append(bet)
            continue
        game = bet.leg.event.event_id
        game_left = left_by_game.get(game, max(whole_cents(most - limits.on_game(game)), 0.0))
        wanted = kelly_stake(limits.budget, bet.leg.price, bet.leg.probability, fraction=fraction)
        amount, held_by = whole_cents(wanted), None
        ceilings: tuple[tuple[float, Limit], ...] = (
            (most, "max_stake"),
            (game_left, "game"),
            (budget_left, "budget"),
            (loss_left, "loss_limit"),
        )
        for ceiling, limit in ceilings:
            if amount > ceiling:
                amount, held_by = ceiling, limit
        # Rounded again, as floats in whole cents do not subtract to whole cents exactly.
        budget_left = to_cents(budget_left - amount)
        loss_left = to_cents(loss_left - amount)
        left_by_game[game] = to_cents(game_left - amount)
        sized.append(replace(bet, stake=Stake(amount, wanted, held_by)))
    return sized


def _owner_legs(
    games: Sequence[Event],
    chances: Mapping[Selection, FairChance],
    min_books: int,
    offered: PaMarkets | None,
    props: Collection[str] = (),
) -> Iterator[tuple[Selection, Leg]]:
    """Every outcome the owner's books offer, at one price in its market, whose line enough books
    price.

    A main market's line must be priced in full. A player prop is looked up by its market
    family, as `family_chances` keys it, so a line in the alternate market finds the
    consensus of the main one and the same line in both is one bet.
    """
    for event in games:
        for key in OWNER_BOOKS:
            book = event.book(key)
            for market in book.markets if book else ():
                if offered is not None and not offered.offers(key, event.sport, market.key):
                    continue
                for outcome in market.outcomes:
                    chosen = selection(event, market, outcome)
                    if market.key in props:
                        chosen = replace(chosen, market=family(market.key))
                    chance = chances.get(chosen)
                    if (
                        chance is not None
                        and chance.books >= min_books
                        and not at_two_prices(market, outcome)
                    ):
                        yield chosen, Leg(event, key, market.key, outcome, market.updated, chance)


def _order(bet: SmartBet) -> tuple[float, datetime, str, str, str, float]:
    """Largest edge first, and then a fixed order so the same prices give the same list."""
    leg = bet.leg
    outcome = leg.outcome
    return (
        -bet.edge,
        leg.event.kickoff,
        leg.event.event_id,
        leg.market,
        outcome.name,
        outcome.point or 0.0,
    )
