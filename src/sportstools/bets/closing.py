"""Closing prices, and what a bet was worth against them.

The closing price is the last price a book shows before kickoff. Beating it, bet after
bet, is the best early sign that picks are good, long before a win-loss record means
anything. The Odds API sells past prices on paid plans only, so the closing price is read
shortly before kickoff and kept in the log.

A moneyline, a spread or a total is read for every game of a sport in one call, which
costs one credit for each of those markets that an open bet is on. A player prop and an
alternate spread or total are read one game at a time, at up to a credit for each market
read on that game, so their read is asked for apart. An alternate line's close, a game's or
a player's, is the book's price at the bet's own number, whether the book shows that number
among its alternate lines or as its main line by then. Its main market is read beside it,
since its fair chance is the consensus of both. A parlay's closing price is worked out from
the closes of its legs, each read before its own game kicks off, once every leg is
matched to a game.
"""

import math
import re
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sportstools.bets.models import OVER_UNDER, TEAM_MARKETS, Bet, Leg
from sportstools.bets.steps import Steps
from sportstools.odds.consensus import (
    FairChance,
    Selection,
    alternate_line,
    at_two_prices,
    fair_chances,
    family,
    family_chances,
    selection,
)
from sportstools.odds.maths import american_from_decimal, decimal_from_american, edge
from sportstools.odds.models import (
    BOOK_NAMES,
    OUTRIGHTS,
    OWNER_BOOKS,
    SPREADS,
    TOTALS,
    BookOdds,
    Event,
    Outcome,
)
from sportstools.odds.names import one_spelling, same_player
from sportstools.odds.the_odds_api import NFL

# How long before kickoff a price is still read as the closing price.
CLOSING_WINDOW = timedelta(minutes=60)
# How long before kickoff `bets close --watch` reads a game's price. Nearer is nearer the
# true close, but leaves less time to try again when a read fails, and a game can start a
# minute or two early. Past prices are on paid plans only, so no sample decides it.
WATCH_LEAD = timedelta(minutes=10)

# Prices this close count as the same price: American odds are whole numbers.
_SAME_PRICE = 1e-9

AHEAD = "ahead"
LEVEL = "level"
BEHIND = "behind"

# A bet or a parlay's leg: what a closing price is read for. Both carry the same fields.
Pick = Bet | Leg


@dataclass(frozen=True)
class Target:
    """A bet, or one leg of a parlay, whose closing price is to be read."""

    bet: Bet
    # The leg's place among the parlay's legs, counted from 0. None for a bet of its own.
    leg: int | None = None

    @property
    def pick(self) -> Pick:
        return self.bet if self.leg is None else self.bet.legs[self.leg]

    @property
    def sport(self) -> str:
        """The sport its game is in, by which its price is read: the bet's, unless a parlay's
        leg names one of its own."""
        leg = None if self.leg is None else self.bet.legs[self.leg]
        return self.bet.sport if leg is None or leg.sport is None else leg.sport

    @property
    def by_game(self) -> bool:
        """Whether its price is read one game at a time: a player prop, or an alternate
        spread or total. The rest are read for every game of a sport at once."""
        return by_game(self.pick)


@dataclass(frozen=True)
class Missed:
    """A bet or a leg whose closing price could not be read, and why."""

    target: Target
    reason: str
    # Whether the book may show the price a few minutes later (`_may_return`).
    may_return: bool = False
    # When the watch reads it again, if it does.
    again: datetime | None = None

    @property
    def bet(self) -> Bet:
        return self.target.bet


@dataclass(frozen=True)
class Capture:
    """The log after a capture, with what got a closing price and what did not.

    Each captured target carries its bet as the log now holds it.
    """

    bets: list[Bet]
    captured: list[Target]
    missed: list[Missed]


@dataclass(frozen=True)
class ClosingValue:
    """How a bet compares with the closing price at its own book."""

    # How many points better than the closing line the bet's line is. Zero when the line
    # did not move, and for a moneyline, which has no line.
    line_gain: float
    # How much more the bet pays than the closing price would, as a share: 0.03 is 3%
    # more. None when the line moved, because prices on two lines do not compare.
    price_gain: float | None
    # The bet's edge at the consensus fair chance of the closing line: the expected
    # profit for each dollar staked, had it been placed at the close. None when the line
    # moved, or when no fair chance was read.
    fair_edge: float | None
    # A boosted bet is compared with the close at its price before the boost, so the
    # verdict says whether that price was any good. A win pays back this much more with
    # the boost, as a share: 0.2 is 20% more. None for a bet without a boost.
    boost_gain: float | None = None
    # The edge at the closing fair chance once the boost is counted. None as `fair_edge`
    # is, and for a bet without a boost.
    boosted_edge: float | None = None
    # The consensus fair chance of the closing line, a parlay's from its legs. None as
    # `fair_edge` is.
    fair: float | None = None

    @property
    def verdict(self) -> str:
        """Whether the bet beat the close. A moved line decides it before the price."""
        gain = self.line_gain or self.price_gain or 0.0
        if abs(gain) < _SAME_PRICE:
            return LEVEL
        return AHEAD if gain > 0 else BEHIND


@dataclass(frozen=True)
class ParlayClose:
    """A parlay's closing price, from the closes of its legs at the parlay's book."""

    # The legs' closing prices multiplied, as a decimal price.
    price: float
    # The legs' closing fair chances multiplied. None unless every leg has one.
    fair: float | None

    @property
    def odds(self) -> int:
        """The price as American odds, to the nearest whole number."""
        return american_from_decimal(self.price)


# A market as the odds provider names it. A prop in other words cannot be asked for.
MARKET_KEY = re.compile(r"[a-z0-9_]+")


def is_prop(pick: Pick) -> bool:
    """Whether the pick is a player prop the provider can be asked for: on a player, in a
    market not on a team, named by the provider's key."""
    return (
        pick.player is not None
        and pick.market not in TEAM_MARKETS
        and MARKET_KEY.fullmatch(pick.market) is not None
    )


def by_game(pick: Pick) -> bool:
    """Whether the pick's price is read one game at a time: a player prop, or an alternate
    spread or total."""
    return is_prop(pick) or alternate_line(pick.market)


def at_its_number(market: str) -> bool:
    """Whether a closing price in the market is read at the bet's own number and no other:
    a game's alternate spread or total, or a player prop's alternate line."""
    return family(market) != market


def on_a_line(market: str) -> bool:
    """Whether a market on a team has a line: a spread or a total, main or alternate."""
    return market in (SPREADS, TOTALS) or alternate_line(market)


def _line_missing(pick: Pick) -> bool:
    """A spread, a total or an over or under on a player needs its line: the close is
    compared with it, or for an alternate line read at it."""
    needs_line = on_a_line(pick.market) or (
        is_prop(pick) and pick.selection.casefold() in OVER_UNDER
    )
    return needs_line and pick.point is None


def unread_book(bet: Bet) -> bool:
    """Whether no prices are read at the bet's book, as at one the bet log alone takes.

    Such a bet gets no closing price, and a read for it would cost credits for nothing. It
    still counts on its game in `exposure` and the stake limits of the smart bets.
    """
    return bet.book not in OWNER_BOOKS


def no_prices_at(bet: Bet) -> str:
    """That no prices are read at the bet's book (`unread_book`), as part of a sentence."""
    return f"no prices are read at {BOOK_NAMES[bet.book]}"


def counted_by(bet: Bet) -> str | None:
    """What counts a bet on its game once it is matched to it, as the start of a clause such
    as "exposure and your stake limits count". None when nothing does.

    `exposure` covers the week's NFL games, and a parlay in another sport can have a leg on
    one. The stake limits are on the owner's own money, in every sport, and a bonus bet puts
    none of it on a game.
    """
    exposed = bet.is_parlay or bet.sport == NFL
    if bet.cash_staked > 0.0:
        return "exposure and your stake limits count" if exposed else "your stake limits count"
    return "exposure counts" if exposed else None


def matched(pick: Pick) -> bool:
    """Whether a closing price can be read for a bet or a leg on its own, at a book whose
    prices are read.

    It needs the odds provider's game, a moneyline, a spread or a total, main or
    alternate, or a player prop, and the line where the market has one.
    """
    return (
        pick.event_id is not None
        and pick.kickoff is not None
        and (pick.market in TEAM_MARKETS or is_prop(pick))
        and not _line_missing(pick)
    )


def complete(bet: Bet) -> bool:
    """Whether every leg of a parlay is matched to a game."""
    return (
        bet.leg_count is not None
        and len(bet.legs) == bet.leg_count
        and all(matched(leg) for leg in bet.legs)
    )


def leg_without_close(bet: Bet) -> bool:
    """Whether a parlay has every leg in, and no close is ever read for one of them, as in a
    market such as who wins the first half. So the parlay gets none."""
    return bet.leg_count is not None and len(bet.legs) == bet.leg_count and not complete(bet)


# Said wherever a parlay's legs are still to be matched so it can get a closing price: until
# they are, the log cannot tell a same-game parlay from one across games. The games of its
# legs are what `exposure` and the stake limits of the smart bets count a parlay on, so they
# are worth matching all the same.
TWO_ON_ONE_GAME = (
    "A parlay with two legs on one game gets none, but its legs still say which games it counts on."
)


def same_game(bet: Bet) -> bool:
    """Whether two legs of a parlay are on one game.

    A book prices a same-game parlay as a whole, for how its legs go together, so the
    closes of the legs do not make its closing price.
    """
    games = [leg.event_id for leg in bet.legs]
    return len(set(games)) < len(games)


def legs_to_match(bet: Bet) -> bool:
    """Whether an open parlay has a leg still to be matched to its game.

    That does not turn on whether it can still get a closing price, as it cannot once two
    legs are on one game or a leg's game has started unread: `exposure` and the stake limits
    of the smart bets count a parlay on the games of its matched legs.
    """
    if not bet.is_open or not bet.is_parlay:
        return False
    return bet.leg_count is None or len(bet.legs) < bet.leg_count


def capturable(bet: Bet) -> bool:
    """Whether a closing price can be read for the bet at all.

    A parlay can be given one once every leg is matched to a game, unless two legs are on
    the same game. A bet at a book whose prices are not read never can.
    """
    if not bet.is_open or unread_book(bet):
        return False
    if bet.is_parlay:
        return complete(bet) and not same_game(bet)
    return matched(bet)


def targets(bet: Bet, now: datetime | None = None) -> list[Target]:
    """What a closing price is read for on an open bet: the bet, or each matched leg.

    A leg is read before its own game kicks off, whether or not the rest of the parlay's
    legs are in yet, because its game may be the first to start. With `now`, a parlay
    that can no longer get a closing price gives none, so its other legs are not read for
    nothing: one with a leg whose game started before its close was read, or after its
    line moved. One with a leg no close is ever read for gives none either, and nor does a
    bet at a book whose prices are not read.
    """
    if not bet.is_open or unread_book(bet):
        return []
    if bet.is_parlay:
        if same_game(bet) or leg_without_close(bet):
            return []
        if now is not None and _settled_without_close(bet, now):
            return []
        return [Target(bet, index) for index, leg in enumerate(bet.legs) if matched(leg)]
    return [Target(bet)] if matched(bet) else []


def on_games(bet: Bet) -> list[Target]:
    """Every game an open bet is on, by the provider's id for it: its own, or that of each
    matched leg of a parlay.

    A closing price is read for some of them alone (`targets`), but the log's kickoff of each
    says which day's game the bet counts on, so each is followed when its game moves. A
    futures bet is on no game.
    """
    if not bet.is_open:
        return []
    picks = (
        [Target(bet, index) for index in range(len(bet.legs))] if bet.is_parlay else [Target(bet)]
    )
    return [
        target
        for target in picks
        if target.pick.event_id is not None
        and target.pick.kickoff is not None
        and target.pick.market != OUTRIGHTS
    ]


@dataclass(frozen=True)
class Move:
    """A bet or a leg whose game the odds provider lists at another kickoff than the log
    has, as when the NFL moves a game to another time."""

    target: Target
    # The kickoff the log has, and the one the provider lists now.
    was: datetime
    kickoff: datetime


def moved(wanted: Iterable[Target], kickoffs: Mapping[str, datetime]) -> list[Move]:
    """The wanted bets and legs whose games `kickoffs`, by the provider's id for each game,
    lists at another time than the log has. A game it does not list keeps the log's."""
    return [
        Move(target, was, kickoff)
        for target in wanted
        if (was := target.pick.kickoff) is not None
        and (kickoff := kickoffs.get(target.pick.event_id or "")) is not None
        and kickoff != was
    ]


def rescheduled(bets: Sequence[Bet], moves: Iterable[Move]) -> list[Bet]:
    """The bets with each move's new kickoff, on the bet or on its leg. The moves are ones
    `moved` found on these bets.

    A parlay with every leg in that is listed at its first leg's kickoff, as one logged from
    the promotions is, is listed at its first leg's new one.
    """
    changed = {bet.id: bet for bet in bets}
    for move in moves:
        bet, leg = changed[move.target.bet.id], move.target.leg
        if leg is None:
            bet = bet.model_copy(update={"kickoff": move.kickoff})
        else:
            legs = list(bet.legs)
            legs[leg] = legs[leg].model_copy(update={"kickoff": move.kickoff})
            bet = bet.model_copy(update={"legs": tuple(legs)})
        changed[bet.id] = bet
    return [_first_kickoff_kept(bet, changed[bet.id]) for bet in bets]


def _first_kickoff_kept(before: Bet, after: Bet) -> Bet:
    """`after`, at its first leg's kickoff if `before` was at its own first leg's. The log has
    a parlay's kickoff to the minute."""
    if before.kickoff is None or not before.legs or len(before.legs) != before.leg_count:
        return after
    old, new = (
        min(leg.kickoff for leg in bet.legs).replace(second=0, microsecond=0)
        for bet in (before, after)
    )
    if old == new or before.kickoff != old:
        return after
    return after.model_copy(update={"kickoff": new})


def due(bets: Iterable[Bet], now: datetime, window: timedelta = CLOSING_WINDOW) -> list[Target]:
    """The bets and legs whose games kick off within the window, and have not started."""
    # In UTC, so a window over a clock change is as long as it says.
    end = now.astimezone(UTC) + window
    return [
        target
        for bet in bets
        for target in targets(bet, now)
        if (kickoff := target.pick.kickoff) is not None and now < kickoff <= end
    ]


def next_due(bets: Iterable[Bet], now: datetime) -> Target | None:
    """The bet or leg whose game kicks off next, among those a price can be read for."""
    waiting = [
        target
        for bet in bets
        for target in targets(bet, now)
        if (kickoff := target.pick.kickoff) is not None and kickoff > now
    ]
    return min(waiting, key=lambda target: target.pick.kickoff or now, default=None)


@dataclass(frozen=True)
class PropRead:
    """One game whose player props or alternate lines are to be read, and the markets to
    read on it."""

    sport: str
    event_id: str
    markets: tuple[str, ...]


def prop_reads(
    wanted: Iterable[Target], sport_wide: Mapping[str, Collection[str]] | None = None
) -> list[PropRead]:
    """The one-game reads the wanted props and alternate lines need, each game once with
    all its markets.

    An alternate line, a game's or a player's, is read with its main market: the book's
    main line may be at the bet's number by kickoff, and a line shown with one side takes
    its fair chance from the main one's margin. A game's main spread or total is left out
    when the read of every game of the sport has it already: `sport_wide` holds that read's
    markets, by sport.
    """
    read_already = sport_wide or {}
    games: dict[tuple[str, str], set[str]] = {}
    for target in wanted:
        pick = target.pick
        if not target.by_game or pick.event_id is None:
            continue
        markets = games.setdefault((target.sport, pick.event_id), set())
        markets.add(pick.market)
        main = family(pick.market)
        if main not in read_already.get(target.sport, ()):
            markets.add(main)
    return [
        PropRead(sport, event_id, tuple(sorted(markets)))
        for (sport, event_id), markets in sorted(games.items())
    ]


def by_game_kind(markets: Iterable[str]) -> str:
    """What a read of one game at a time is for, by the markets read: "props", "alternate
    lines", or "props and alternate lines"."""
    keys = set(markets)
    alternates = any(alternate_line(market) for market in keys)
    props = any(market not in TEAM_MARKETS for market in keys)
    if alternates and props:
        return "props and alternate lines"
    return "alternate lines" if alternates else "props"


@dataclass(frozen=True)
class _Consensus:
    """The fair chances a capture reads its closes against."""

    # Each line in its own market, as `fair_chances` keys it.
    main: Mapping[Selection, FairChance]
    # The lines of the alternate markets wanted by market family, main and alternate as
    # one, as `family_chances` keys them: an alternate line's close is the book's price at
    # its number in either market. It is the consensus the promotions and the smart bets
    # value an alternate line with, and counts a book that shows the line with one side, as
    # most show a player's, by an estimate.
    lines: Mapping[Selection, FairChance]


def capture(
    bets: Sequence[Bet], wanted: Sequence[Target], events: Iterable[Event], now: datetime
) -> Capture:
    """Read the closing price of each wanted bet or leg from the events, and keep it.

    A game read more than once must come as one event, with every market it was read
    for. A later capture replaces an earlier one, so the last one before kickoff stands.

    A player two books spell differently is one player, whichever way the log has the name.
    """
    games = {event.event_id: one_spelling(event) for event in events}
    alternates = {target.pick.market for target in wanted if at_its_number(target.pick.market)}
    consensus = _Consensus(
        fair_chances(games.values()),
        family_chances(games.values(), alternates) if alternates else {},
    )
    changed: dict[int, Bet] = {}
    done: list[tuple[int, int | None]] = []
    missed: list[Missed] = []
    for target in wanted:
        pick = target.pick
        event = games.get(pick.event_id or "")
        result = _closing(target.bet.book, pick, event, consensus, now)
        if isinstance(result, str):
            missed.append(Missed(target, result, _may_return(pick, event, now)))
            continue
        bet = changed.get(target.bet.id, target.bet)
        if target.leg is None:
            bet = bet.model_copy(update=result)
        else:
            legs = list(bet.legs)
            legs[target.leg] = legs[target.leg].model_copy(update=result)
            bet = bet.model_copy(update={"legs": tuple(legs)})
        changed[bet.id] = bet
        done.append((bet.id, target.leg))
    captured = [Target(changed[bet_id], leg) for bet_id, leg in done]
    return Capture([changed.get(bet.id, bet) for bet in bets], captured, missed)


# Why a bet or a leg has no close, when its book shows nothing in its market.
_NO_MARKET = "your book shows no price for this market now"
# And when the book has its side twice in one market.
_TWO_PRICES = "your book shows this side at two prices now, and nothing says which is right"


def _closing(
    book_key: str,
    pick: Pick,
    event: Event | None,
    consensus: _Consensus,
    now: datetime,
) -> dict[str, object] | str:
    """The closing fields for the bet or leg, or the reason there are none."""
    if event is None:
        return "the odds provider no longer lists this game"
    if _under_way(event, now):
        return "the game has kicked off"
    book = event.book(book_key)
    if book is not None and at_its_number(pick.market):
        return _alternate_closing(book, pick, event, consensus.lines)
    market = book.market(pick.market) if book else None
    if market is None:
        return _NO_MARKET
    outcome = _outcome(pick, event, market.outcomes)
    if outcome is None or at_two_prices(market, outcome):
        return _no_side(pick) if outcome is None else _TWO_PRICES
    fair = consensus.main.get(selection(event, market, outcome))
    return _fields(outcome, fair, event)


def _under_way(event: Event, now: datetime) -> bool:
    """Whether the game has kicked off, now or by the time its prices were read."""
    return event.started(now) or event.started(event.fetched_at)


# The sides of a player prop: an over and an under, or a yes and a no.
_PROP_SIDES = OVER_UNDER | {"yes", "no"}


def _may_return(pick: Pick, event: Event | None, now: datetime) -> bool:
    """Whether the book may show the price a few minutes later, when `event` has none that can
    be kept.

    A book takes a market, a side or a line down for a while, or has a side at two prices.
    Nothing in the prices tells a market taken down from one the book never had, so either
    may. None comes for a game that has kicked off or is no longer listed, for a pick that is
    no side of its market, or for a name that is two players'.
    """
    if event is None or _under_way(event, now):
        return False
    side = pick.selection.casefold()
    if is_prop(pick):
        return side in _PROP_SIDES and len(_players(pick, event)) <= 1
    if family(pick.market) == TOTALS:
        return side in OVER_UNDER
    # Soccer's moneyline has the draw as a side too.
    sides = (event.home_team, event.away_team, "Draw")
    return side in {name.casefold() for name in sides if name}


def _no_side(pick: Pick) -> str:
    """Why a bet or a leg has no close when its book's market has no side like it."""
    if pick.player is not None:
        return f"your book's market has no {pick.selection} for {pick.player}"
    return f"your book's market has no side called {pick.selection}"


def _alternate_closing(
    book: BookOdds, pick: Pick, event: Event, chances: Mapping[Selection, FairChance]
) -> dict[str, object] | str:
    """An alternate line's closing fields, a game's or a player's: its side at its own
    number, among the book's alternate lines or as its main line, at the longer price if
    both show it.

    No other number stands in for it, as a moved line would: an alternate line's prices
    step from one number to the next, so the close is at the bet's number or not at all.
    """
    main = family(pick.market)
    markets = [market for market in book.markets if family(market.key) == main]
    if not markets:
        return _NO_MARKET
    same = [
        (market, outcome)
        for market in markets
        for outcome in _sides(pick, event, market.outcomes)
        if outcome.point == pick.point
    ]
    if not same:
        side = pick.selection if pick.player is None else f"{pick.player} {pick.selection}"
        if pick.point is not None:
            side += f" {pick.point:+g}" if main == SPREADS else f" {pick.point:g}"
        return f"your book shows no {side} now"
    clear = [outcome for market, outcome in same if not at_two_prices(market, outcome)]
    if not clear:
        return _TWO_PRICES
    outcome = max(clear, key=lambda outcome: outcome.price)
    key = Selection(event.event_id, main, outcome.name, outcome.point, outcome.description)
    return _fields(outcome, chances.get(key), event)


def _fields(outcome: Outcome, fair: FairChance | None, event: Event) -> dict[str, object]:
    """The closing fields of a pick whose close is `outcome`, as `event` was read."""
    return {
        "closing_odds": float(american_from_decimal(outcome.price)),
        "closing_point": outcome.point,
        "closing_fair": fair.probability if fair else None,
        "closing_seen": event.fetched_at,
    }


def _players(pick: Pick, event: Event) -> list[str]:
    """The players of `event` whom the pick's may be, by the names it has.

    Every book of the game is looked at, so that a father whom the pick's own book no longer
    prices is not taken for his son. Once no book prices him, nothing in the prices tells the two
    apart.
    """
    if pick.player is None:
        return []
    names = {
        outcome.description
        for book in event.books
        for market in book.markets
        for outcome in market.outcomes
        if outcome.description
    }
    return same_player(pick.player, names)


def _player(pick: Pick, event: Event) -> str | None:
    """The pick's player, by the name `event` has, or the log's when no book has a player of
    that name. A name that could be either of two players' stays as the log has it, and is found
    at no price."""
    found = _players(pick, event)
    return found[0] if len(found) == 1 else pick.player


def _sides(pick: Pick, event: Event, outcomes: Iterable[Outcome]) -> list[Outcome]:
    """The outcomes on the pick's side, and for a prop on its player, at any line."""
    player = (_player(pick, event) or "").casefold()
    return [
        outcome
        for outcome in outcomes
        if outcome.name.casefold() == pick.selection.casefold()
        and (outcome.description or "").casefold() == player
    ]


def _outcome(pick: Pick, event: Event, outcomes: Sequence[Outcome]) -> Outcome | None:
    """The book's outcome for the pick's side, and for a prop its player.

    A book may show a player on more than one line in a market. The pick's own line is
    taken when it is there, and otherwise the nearest one, as a moved line.
    """
    sides = _sides(pick, event, outcomes)
    if len(sides) <= 1 or pick.point is None:
        return sides[0] if sides else None
    point = pick.point
    return min(sides, key=lambda outcome: abs((outcome.point or 0.0) - point))


def line_gain(pick: Pick) -> float:
    """How many points better than the closing line the bet's or leg's line is.

    A spread is better with a larger handicap: +7.5 beats +6.5, and -6.5 beats -7.5. An
    over is better with a lower total or player line, and an under with a higher one. An
    alternate line's close is read at its own number, so its line does not move.
    """
    if pick.point is None or pick.closing_point is None:
        return 0.0
    team_line = on_a_line(pick.market)
    if team_line and family(pick.market) == SPREADS:
        return pick.point - pick.closing_point
    if team_line or (is_prop(pick) and pick.selection.casefold() in OVER_UNDER):
        moved = pick.point - pick.closing_point
        return -moved if pick.selection.casefold() == "over" else moved
    return 0.0


def _moved(leg: Leg) -> bool:
    return (
        leg.point is not None and leg.closing_point is not None and leg.closing_point != leg.point
    )


def gives_no_close(leg: Leg) -> bool:
    """Whether a parlay gets no closing price from the leg as the log has it: it has no close,
    or its line moved."""
    return leg.closing_odds is None or _moved(leg)


def legs_moved(bet: Bet) -> bool:
    """Whether the line moved on a leg of a parlay, so the closes of its legs are prices for
    another parlay."""
    return any(_moved(leg) for leg in bet.legs)


def parlay_close(bet: Bet) -> ParlayClose | None:
    """A parlay's closing price, from the closes of its legs at its book.

    A book prices a parlay of legs on different games at their prices multiplied, so
    the legs' closing prices multiplied are what the parlay would have paid at the close.
    None until every leg is matched and has its close, when two legs are on one game, and
    when a leg's line moved: the close is then a price for another parlay.
    """
    if not complete(bet) or same_game(bet):
        return None
    closes = [leg.closing_odds for leg in bet.legs]
    if any(odds is None for odds in closes) or legs_moved(bet):
        return None
    price = math.prod(decimal_from_american(odds) for odds in closes if odds is not None)
    fairs = [leg.closing_fair for leg in bet.legs]
    fair = math.prod(chance for chance in fairs if chance is not None)
    return ParlayClose(price, fair if None not in fairs else None)


def parlay_waiting(bet: Bet, now: datetime | None = None, *, steps: Steps) -> str | None:
    """Why a parlay has no closing price yet, in words. None when it has one, or for a bet
    that is not a parlay or a parlay logged without its legs.

    With `now`, a leg whose game has started and that has no close is named: that close
    can no longer be read, so the parlay will not get one. A step still to take is named
    as `steps` names it: a command, or the web app's form. Legs still to be matched are
    counted either way, since they say which games the parlay counts on.
    """
    if not bet.is_parlay or bet.leg_count is None or parlay_close(bet) is not None:
        return None
    left = bet.leg_count - len(bet.legs)
    if (none := _gets_none(bet, now)) is not None:
        if not left:
            return none
        return (
            f"{none} {left} of its {bet.leg_count} legs {'is' if left == 1 else 'are'} still to "
            f"be matched to a game. {steps.match_rest} so {counted_by(bet)} all its games."
        )
    if left:
        return (
            f"{len(bet.legs)} of its {bet.leg_count} legs are matched to a game. "
            f"{steps.match_rest} so it can get a closing price. {TWO_ON_ONE_GAME}"
        )
    if (moved := _line_moved(bet)) is not None:
        return moved
    read = sum(leg.closing_odds is not None for leg in bet.legs)
    return (
        f"Closing prices read for {read} of its {bet.leg_count} legs. Each is read within an "
        "hour of its own game's kickoff."
    )


def _gets_none(bet: Bet, now: datetime | None) -> str | None:
    """Why a parlay will not get a closing price whatever is done next, or None when it
    still can. With `now`, a leg whose game has started is not read again."""
    if (never := _never_closes(bet)) is not None:
        return never
    if now is None or not _settled_without_close(bet, now):
        return None
    missed = _missed_legs(bet, now)
    if not missed:
        return _line_moved(bet)
    # The log does not say whether the game was read, and the book's price could not be kept.
    legs = (
        f"Leg {missed[0]} has no closing price and its game has started"
        if len(missed) == 1
        else f"Legs {', '.join(missed)} have no closing price and their games have started"
    )
    return f"{legs}, so the parlay gets none."


def _line_moved(bet: Bet) -> str | None:
    """That the line moved on a leg or more of a parlay, which gives it no closing price.
    None when it moved on none."""
    moved = [str(number) for number, leg in enumerate(bet.legs, 1) if _moved(leg)]
    if not moved:
        return None
    legs = "leg " + moved[0] if len(moved) == 1 else "legs " + ", ".join(moved)
    return (
        f"The line moved on {legs}, so the closes of its legs are prices for another "
        "parlay and give it no closing price."
    )


def _never_closes(bet: Bet) -> str | None:
    """Why a parlay gets no closing price whenever its legs are read, or None when it can."""
    if unread_book(bet):
        return f"It will not get a closing price: {no_prices_at(bet)}."
    if same_game(bet):
        return (
            "Two of its legs are on one game. A book prices a same-game parlay as a whole, "
            "so the closes of its legs do not make its closing price."
        )
    if leg_without_close(bet):
        return (
            "No closing price is read for one of its legs: that needs a moneyline, a spread, "
            "a total, an alternate line or a player prop, with its line."
        )
    return None


def _missed_legs(bet: Bet, now: datetime) -> list[str]:
    """The numbers of the legs whose game kicked off with no close read for them."""
    return [
        str(number)
        for number, leg in enumerate(bet.legs, 1)
        if leg.closing_odds is None and leg.kickoff <= now
    ]


def _settled_without_close(bet: Bet, now: datetime) -> bool:
    """Whether a leg's game has started with no close read, or with its line moved.

    A leg is not read again once its game starts, so either is final, and the parlay
    will not get a closing price.
    """
    return any(leg.kickoff <= now and gives_no_close(leg) for leg in bet.legs)


def _boost_gain(bet: Bet) -> float | None:
    """How much more a win pays back with the boost, as a share of what it pays without it.

    A win pays back the stake of the owner's own money with the profit, but a bonus bet's
    pays the profit alone, so the same boost adds a larger share to it. None for a bet
    without a boost.
    """
    if bet.boost is None:
        return None
    return bet.boost_extra / (bet.stake * (bet.price - 1.0) + bet.cash_staked)


def closing_value(bet: Bet) -> ClosingValue | None:
    """How the bet compares with its closing price.

    A boosted bet is compared at its price before the boost, which the book listed: the
    boosted price beats the close by the boost alone. The boost's worth is kept apart.

    None when none was captured, and for a spread, a total or a player's over or under
    logged without its line: the closing price may be for another line, so there is
    nothing to compare. A parlay is compared with the close its legs make.
    """
    boost_gain = _boost_gain(bet)
    if bet.is_parlay:
        close = parlay_close(bet)
        if close is None:
            return None
        closing_price, closing_fair = close.price, close.fair
    else:
        if bet.closing_odds is None or _line_missing(bet):
            return None
        gain = line_gain(bet)
        if gain:
            return ClosingValue(gain, None, None, boost_gain)
        closing_price, closing_fair = decimal_from_american(bet.closing_odds), bet.closing_fair
    price_gain = bet.price / closing_price - 1.0
    fair_edge = boosted_edge = None
    if closing_fair is not None:
        fair_edge = edge(bet.price, closing_fair)
        if bet.boost is not None:
            boosted_edge = edge(bet.boosted_price, closing_fair)
    return ClosingValue(0.0, price_gain, fair_edge, boost_gain, boosted_edge, closing_fair)


def lead_time(pick: Pick) -> timedelta | None:
    """How long before kickoff the closing price was seen. None for a parlay, whose legs
    each have their own."""
    if pick.closing_seen is None or pick.kickoff is None:
        return None
    return pick.kickoff - pick.closing_seen
