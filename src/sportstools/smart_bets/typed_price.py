"""What a price typed in is worth: one bet, at a book whose app the owner has open.

The smart bets find their prices in what the odds provider shows. This takes one the owner
reads in a sportsbook's app and types in, which can be at a book the provider shows no prices
for, such as Fanatics, and judges it against the other books' prices.

The fair chance is the consensus of the other books, with each one's margin removed, at
exactly the line typed in. The book the price is at is left out, so that its own price does
not vouch for itself. Too few other books make no stake: see `ENOUGH_BOOKS`. Its own line still
says whether a moneyline prices the draw, where that book is read.

Nothing here reads a price or a file. `betting.check_typed` reads the prices, and
`typed_report` words the answer.
"""

import math
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from datetime import datetime
from enum import Enum, auto

from sportstools.bets.games import day_of, game_text, games_on, side_of, team_games, teams_of
from sportstools.bets.models import LONGEST_ODDS, TEAM_MARKETS, BetsError, parse_moment
from sportstools.odds.consensus import (
    TRUSTED_BOOKS,
    FairChance,
    Selection,
    alternates,
    at_two_prices,
    counts_with_sides_once,
    fair_chances,
    family,
    family_chances,
    has_draw,
)
from sportstools.odds.maths import (
    MIN_AMERICAN,
    american_from_decimal,
    decimal_from_american,
    implied_probability,
)
from sportstools.odds.models import (
    MONEYLINE,
    OWNER_BOOKS,
    SPREADS,
    TOTALS,
    BookOdds,
    Event,
    Market,
    Outcome,
)
from sportstools.odds.names import fitting, name_key, one_spelling
from sportstools.odds.pa_markets import PaMarkets
from sportstools.odds.the_odds_api import NFL
from sportstools.promos.legs import Leg
from sportstools.smart_bets.finder import DEFAULT_MIN_EDGE, SmartBet
from sportstools.smart_bets.pushes import GamePushes, PushLookup

# A stake is given only when this many books price the line, not counting the one the bet is
# at. The smart bets ask for as many with that one counted. Set by the owner on 2027-01-01.
ENOUGH_BOOKS = TRUSTED_BOOKS

# The odds provider's names for the player prop markets: what they start with, and the only
# characters it writes them in.
_PROP_MARKET = re.compile(r"(player|batter|pitcher)_[a-z0-9_]+")

_OVER, _UNDER = "Over", "Under"
_TOTAL_PICKS = {"over": _OVER, "under": _UNDER}
_PROP_PICKS = _TOTAL_PICKS | {"yes": "Yes", "no": "No"}

# Odds go through a float, so an edge that is the smallest worth a stake can come out a hair
# under it.
_HAIR = 1e-8


class TypedPriceError(BetsError):
    """A price cannot be checked as it was typed in: something in it is missing or wrong."""


@dataclass(frozen=True)
class Typed:
    """A price as it was typed in. Each field is the option of `bets add` of the same name.

    The line and the odds are text, because a sign left out is a mistake that changes the
    bet: 105 typed for -105 would look like a better price than it is.
    """

    book: str
    market: str
    # Part of a team's name, to find the game by.
    game: str
    odds: str
    # The side. None for a bet on the team named in `game`.
    pick: str | None = None
    player: str | None = None
    point: str | None = None
    # The day of the game, which picks another than the team's next one.
    kickoff: str | None = None
    sport: str = NFL


@dataclass(frozen=True)
class Asks:
    """What a refusal calls each thing typed in: an option of the command, or a box on the
    page."""

    team: str
    market: str
    pick: str
    player: str
    line: str
    price: str
    day: str
    # What to look at again when no listed game has the team. A sentence.
    check: str


# The command's own names.
OPTIONS = Asks(
    team="--game",
    market="--market",
    pick="--pick",
    player="--player",
    line="--point",
    price="--odds",
    day="--kickoff",
    check="Check the name and --sport.",
)


@dataclass(frozen=True)
class TypedBet:
    """A price typed in, on its game and its side as the odds provider names them."""

    # The game from the provider's list of games, which has no prices.
    event: Event
    book: str
    # The main market it is in: "spreads" for a spread at any number.
    market: str
    name: str
    # American odds, as typed.
    odds: float
    point: float | None = None
    # The player a prop is on, as typed until the books' prices have been read.
    player: str | None = None
    # When the same teams' other game on the day starts, for a day they play twice.
    other_kickoff: datetime | None = None
    # Whether its line prices the draw, once the books' prices have been read. None when its own
    # book does not show that and the others differ.
    draw: bool | None = False

    @property
    def price(self) -> float:
        return decimal_from_american(self.odds)

    @property
    def on_a_player(self) -> bool:
        return self.player is not None

    @property
    def more_lines(self) -> str | None:
        """The market with this bet's lines at other numbers. None for a bet without a line."""
        return None if self.point is None else alternates(self.market)


def typed_bet(
    typed: Typed, asks: Asks, games: Callable[[str], Sequence[Event]], now: datetime
) -> TypedBet:
    """The bet typed in, on its game.

    `games` lists a sport's games, which is free, and is asked only once the rest of what was
    typed can be used. Anything missing or wrong raises `TypedPriceError`, or `BetLogError` for
    a name that fits no team or two, so that no credit is spent on a price that cannot be
    checked.
    """
    market = _market(typed, asks)
    odds = _odds(typed.odds, asks)
    pick = _pick(typed, market, asks)
    point = _line(typed, market, pick, asks)
    player = _player(typed, market, asks)
    kickoff = _kickoff(typed.kickoff, asks)
    team = typed.game.strip()
    if not team:
        raise TypedPriceError(f"name the game by one of its teams, with {asks.team}")
    listed = team_games(games(typed.sport), team, asks.check)
    event = _game(listed, team, kickoff, asks, now)
    if market in {MONEYLINE, SPREADS}:
        pick = side_of(market, pick or team, teams_of(event))
    other = _other_that_day(event, listed)
    return TypedBet(event, typed.book, market, pick, odds, point, player, other)


def _market(typed: Typed, asks: Asks) -> str:
    """The main market of the one typed in. An alternate line is asked for by its number."""
    given = typed.market.strip()
    if given in TEAM_MARKETS or _PROP_MARKET.fullmatch(given):
        return family(given)
    raise TypedPriceError(
        f"this checks one bet on one game, so {asks.market} is h2h (moneyline), spreads, totals "
        "or a player prop by the odds provider's name for it, such as player_pass_yds. "
        + (f"{given} is none of them." if given else "None was given.")
    )


def _number(text: str) -> float | None:
    """A number as typed or pasted, which an app can write with a true minus sign."""
    try:
        value = float(text.strip().replace("\N{MINUS SIGN}", "-"))
    except ValueError:
        return None
    return value if math.isfinite(value) else None


def _signed(text: str) -> bool:
    return text.strip().startswith(("+", "-", "\N{MINUS SIGN}"))


def _odds(text: str, asks: Asks) -> float:
    odds = _number(text)
    if odds is None:
        raise TypedPriceError(
            f"{asks.price} is American odds, such as -110 or +150, not {text.strip() or 'nothing'}"
        )
    if not _signed(text):
        raise TypedPriceError(
            f"{asks.price} needs its sign, as the app shows it: +{odds:g} or -{odds:g}"
        )
    if not MIN_AMERICAN <= abs(odds) <= LONGEST_ODDS:
        raise TypedPriceError(
            f"{asks.price} is +100 or longer, or -100 or shorter, and at most "
            f"{LONGEST_ODDS:,.0f} either way, not {text.strip()}"
        )
    return odds


def _pick(typed: Typed, market: str, asks: Asks) -> str:
    """The side, as the provider names it. A team is looked up once its game is known, and is
    empty here when it is the one the game was named by."""
    given = (typed.pick or "").strip()
    if market in {MONEYLINE, SPREADS}:
        return given
    picks, needs = (
        (_TOTAL_PICKS, "a total is over or under")
        if market == TOTALS
        else (_PROP_PICKS, "a player prop is over or under, or yes or no")
    )
    if given.casefold() not in picks:
        raise TypedPriceError(f"{needs}: name its side with {asks.pick}")
    return picks[given.casefold()]


def _line(typed: Typed, market: str, pick: str, asks: Asks) -> float | None:
    text = (typed.point or "").strip()
    what, example = {SPREADS: ("a spread", "-6.5"), TOTALS: ("a total", "44.5")}.get(
        market, ("an over or under on a player", "24.5")
    )
    if market == MONEYLINE or pick in {"Yes", "No"}:
        if text:
            bet = "a moneyline" if market == MONEYLINE else "a yes or no"
            raise TypedPriceError(f"{bet} has no line, so leave {asks.line} out")
        return None
    if not text:
        raise TypedPriceError(f"{what} needs its line: add {asks.line}, such as {example}")
    point = _number(text)
    if point is None:
        raise TypedPriceError(f"{asks.line} is a number, such as {example}, not {text}")
    if market == SPREADS:
        if point != 0 and not _signed(text):
            raise TypedPriceError(
                f"a spread's line needs its sign, as the app shows it: +{point:g} or -{point:g}"
            )
    elif point <= 0:
        raise TypedPriceError(f"the line of {what} is above 0, not {text}")
    return point


def _player(typed: Typed, market: str, asks: Asks) -> str | None:
    given = (typed.player or "").strip()
    if market in TEAM_MARKETS:
        if given:
            raise TypedPriceError(
                f"a moneyline, a spread or a total is on no player. Leave {asks.player} out, or "
                f"give the player's own market as {asks.market}."
            )
        return None
    if not name_key(given):
        raise TypedPriceError(f"a player prop needs its player: name them with {asks.player}")
    return given


def _kickoff(text: str | None, asks: Asks) -> datetime | None:
    """The day of the game, with its time when that was typed too."""
    if not (text or "").strip():
        return None
    moment = parse_moment(text)
    if not isinstance(moment, datetime):
        raise TypedPriceError(f"{asks.day} is a day, such as 2026-12-13, not {text}")
    return moment


def _game(
    games: Sequence[Event], team: str, kickoff: datetime | None, asks: Asks, now: datetime
) -> Event:
    """The team's next game, or its game on the day given. On a day it plays twice, that is the
    game at the time given, or else the first that has not kicked off."""
    if kickoff is not None:
        games = games_on(games, kickoff)
        if not games:
            raise TypedPriceError(
                f"no listed game with a team called {team} kicks off on "
                f"{day_of(kickoff).isoformat()}. Check {asks.day}, or leave it out for the next "
                "game."
            )
        games = [event for event in games if not event.started(now)] or games
    game = min(games, key=lambda event: event.kickoff)
    if game.started(now):
        later = [event.kickoff for event in games if not event.started(now)]
        another = (
            f" For the team's game on {day_of(min(later)).isoformat()}, give that day with "
            f"{asks.day}."
            if later
            else ""
        )
        raise TypedPriceError(
            f"{game_text(game)} has kicked off, and the other books' prices on it are in-play "
            f"prices now, so none can be checked.{another}"
        )
    return game


def _other_that_day(game: Event, listed: Sequence[Event]) -> datetime | None:
    """When the game's two teams play again on its day, or played before, as baseball's can."""
    teams = set(teams_of(game))
    return next(
        (
            event.kickoff
            for event in listed
            if event.event_id != game.event_id
            and set(teams_of(event)) == teams
            and day_of(event.kickoff) == day_of(game.kickoff)
        ),
        None,
    )


class Why(Enum):
    """Why a price cannot be judged."""

    # The game kicked off between the list of games and the prices.
    STARTED = auto()
    # No other book has the market on the game.
    NO_MARKET = auto()
    # No player the books price has the name typed in, or more than one does.
    NO_PLAYER = auto()
    TWO_PLAYERS = auto()
    # No other book shows the line.
    NO_LINE = auto()
    # Other books show the line with one side, and no full line to take their margin from.
    ONE_SIDE = auto()
    # Other books would give a fair chance, were a side of the line not there twice.
    TWICE = auto()
    # Other books price the moneyline, and none is known to treat a draw as the bet's own does.
    DRAW = auto()


@dataclass(frozen=True)
class Unjudged:
    """Why a price cannot be judged, and what the books do show."""

    why: Why
    # The players the books price, or those the name fits. Or the books with a side twice.
    names: tuple[str, ...] = ()
    # The nearest numbers other books show for the same side, lowest first.
    points: tuple[float, ...] = ()
    # The chances the other books' prices for the bet imply, lowest first, each with its
    # book's margin still in it.
    implied: tuple[float, ...] = ()


@dataclass(frozen=True)
class Judged:
    """A price typed in beside what the other books say it is worth."""

    # The bet, with its player as the books write the name once it is found.
    typed: TypedBet
    # The bet at the price typed in and the other books' fair chance, in the market it is to be
    # logged in. None when it cannot be judged.
    bet: SmartBet | None = None
    unjudged: Unjudged | None = None
    # Whether an under's chance was taken from the overs, too few books pricing it directly.
    from_over: bool = False
    # The same bet at another of the owner's books that pays more, the best of them.
    longer: Leg | None = None
    # Whether its own book has its side at two prices in the market it is to be logged in, where
    # neither is kept as a close.
    two_prices: bool = False

    @property
    def enough_books(self) -> bool:
        return self.bet is not None and self.bet.leg.chance.books >= ENOUGH_BOOKS

    @property
    def worth_a_stake(self) -> bool:
        """Whether enough books price it and its edge is one the smart bets would list."""
        return (
            self.bet is not None and self.enough_books and self.bet.edge >= DEFAULT_MIN_EDGE - _HAIR
        )


def worth_at(bet: SmartBet) -> float:
    """The lowest price, in decimal odds, at which the bet would have the smallest edge that
    gets a stake. A push earns nothing, so one that can push has to pay more."""
    return (1.0 + DEFAULT_MIN_EDGE / (1.0 - bet.push_chance)) / bet.leg.probability


def needs_more_lines(event: Event, typed: TypedBet) -> bool:
    """Whether the lines at other numbers are to be read too, which costs a credit more.
    `event` is the game with the main market's prices.

    A book whose main line is another number can show this one as an alternate. For a spread or
    a total they are read unless every other book has the number as its main line: to count only
    the books that do would lean the answer to their side. For a player they are read only when
    too few other books have the number, since most show other numbers with the over alone,
    which gives a rougher chance. Both were set by the owner on 2027-01-01. They are not read
    when no other book has the market, or for a name that is not found, as they would not help.
    """
    if typed.point is None:
        return False
    event = one_spelling(event, typed.book)
    others = _without(event, typed.book)
    mains = [market for book in others.books if (market := book.market(typed.market))]
    if not mains:
        return False
    if not typed.on_a_player:
        return not all(_shown(market, typed) for market in mains)
    found = _named(event, typed)
    if len(found) != 1:
        return False
    chance, _ = _consensus(others, replace(typed, player=found[0]))
    return chance is None or chance.books < ENOUGH_BOOKS


def judge(
    event: Event,
    typed: TypedBet,
    offered: PaMarkets,
    now: datetime,
    pushes: PushLookup | None = None,
) -> Judged:
    """What the price typed in is worth by the other books' prices in `event`, the game.

    `offered`, the Pennsylvania markets list, is what another of the owner's books is named by
    for a longer price. The price typed in is judged whether or not its market is on it: the
    owner has it on the screen.
    """
    if event.started(now) or event.started(event.fetched_at):
        # It can kick off while its prices are read.
        return Judged(typed, unjudged=Unjudged(Why.STARTED))
    event = one_spelling(event, typed.book)
    others = _without(event, typed.book)
    if not any(market.outcomes for book in others.books for market in _family(book, typed)):
        return Judged(typed, unjudged=Unjudged(Why.NO_MARKET))
    if typed.on_a_player:
        found = _named(event, typed)
        if len(found) != 1:
            names = tuple(found) or tuple(_players(event, typed))
            why = Why.TWO_PLAYERS if found else Why.NO_PLAYER
            return Judged(typed, unjudged=Unjudged(why, names=names))
        typed = replace(typed, player=found[0])
    typed = replace(typed, draw=_draw(event, typed))
    chance, side = _consensus(others, typed)
    if chance is None:
        return Judged(typed, unjudged=_unjudged(others, typed))
    outcome = Outcome(typed.name, typed.price, typed.point, typed.player)
    market, two_prices = _logged_in(event, typed)
    updated = min(
        at for book in others.books if (at := _updated(others, book, typed, side)) is not None
    )
    bet = SmartBet(Leg(event, typed.book, market, outcome, updated, chance))
    if pushes is not None and bet.can_push:
        # On every book read, this one's among them, as the smart bets work out a game's own
        # spread, so that a line has one chance of a push wherever it is shown.
        chances = fair_chances([event]) | family_chances([event], [typed.market])
        bet = replace(bet, push=GamePushes(pushes, chances).chance(event, market, outcome))
    return Judged(
        typed,
        bet,
        from_over=side != typed.name,
        longer=_longer(event, typed, chance, offered),
        two_prices=two_prices,
    )


def _without(event: Event, book: str) -> Event:
    return replace(event, books=tuple(each for each in event.books if each.book != book))


def _family(book: BookOdds, typed: TypedBet) -> list[Market]:
    """A book's markets that hold the bet's lines, main and alternate."""
    return [market for market in book.markets if family(market.key) == typed.market]


def _outcomes(event: Event, typed: TypedBet) -> list[Outcome]:
    return [
        outcome
        for book in event.books
        for market in _family(book, typed)
        for outcome in market.outcomes
    ]


def _shown(market: Market, typed: TypedBet) -> Outcome | None:
    """The bet typed in, as a book's market shows it."""
    return next(
        (
            outcome
            for outcome in market.outcomes
            if (outcome.name, outcome.point, outcome.description)
            == (typed.name, typed.point, typed.player)
        ),
        None,
    )


def _draw(event: Event, typed: TypedBet) -> bool | None:
    """Whether the bet's line prices the draw, by its own book's prices or else the others'."""
    book = event.book(typed.book)
    own = None if book is None else book.market(typed.market)
    if own is None:
        own = Market(typed.market, event.fetched_at, ())
    return has_draw(event, own, Outcome(typed.name, typed.price, typed.point, typed.player))


def _players(event: Event, typed: TypedBet) -> list[str]:
    """Every player a book prices in the bet's market, by name."""
    return sorted({each.description for each in _outcomes(event, typed) if each.description})


def _named(event: Event, typed: TypedBet) -> list[str]:
    """The players the name typed in fits."""
    return fitting(typed.player or "", _players(event, typed))


def means(event: Event, judged: TypedBet, given: str) -> bool:
    """Whether a player's name, or a part of it, means the player a judged bet is on, and no
    other that the books price in its market."""
    found = _named(one_spelling(event, judged.book), replace(judged, player=given))
    return found == [judged.player]


def _consensus(others: Event, typed: TypedBet) -> tuple[FairChance | None, str]:
    """The other books' fair chance of the bet, and the side it is taken from.

    Most books show a player's other lines with the over alone. So an under that too few
    books price is judged by the over at the same number, when more books price that: the two
    add up to 1, as a push counts for neither. Set by the owner on 2027-01-01.
    """
    chances = family_chances([others], [typed.market])
    direct = chances.get(_selection(others, typed, typed.name))
    if typed.name != _UNDER or (direct is not None and direct.books >= ENOUGH_BOOKS):
        return direct, typed.name
    over = chances.get(_selection(others, typed, _OVER))
    if over is None or (direct is not None and over.books <= direct.books):
        return direct, typed.name
    return replace(over, probability=1.0 - over.probability), _OVER


def _selection(event: Event, typed: TypedBet, side: str) -> Selection:
    return Selection(event.event_id, typed.market, side, typed.point, typed.player, typed.draw)


def _updated(others: Event, book: BookOdds, typed: TypedBet, side: str) -> datetime | None:
    """When the prices that a book's fair chance of `side` is worked out from were seen, by the
    oldest of them. None for a book that is not one of those the chance is averaged over."""

    def chance(*markets: Market) -> FairChance | None:
        alone = replace(others, books=(replace(book, markets=markets),))
        return family_chances([alone], [typed.market]).get(_selection(others, typed, side))

    markets = _family(book, typed)
    found = chance(*markets)
    if found is None:
        return None
    if found.estimated:
        return min(market.updated for market in markets)
    # The first market that shows the line in full is the one the chance is from.
    return next(
        market.updated
        for market in markets
        if (direct := chance(market)) is not None and not direct.estimated
    )


def _unjudged(others: Event, typed: TypedBet) -> Unjudged:
    """What the other books show, when none gives the bet a fair chance."""
    # An under can be judged by the over: see `_consensus`.
    sides = {typed.name, _OVER} if typed.name == _UNDER else {typed.name}
    # Each book that would give one, had it each side of its line once, and whether its line
    # treats a draw as the bet's does.
    would = [
        (book.title, has_draw(others, market, shown) == typed.draw)
        for book in others.books
        for market in _family(book, typed)
        for shown in market.outcomes
        if shown.name in sides
        and (shown.point, shown.description) == (typed.point, typed.player)
        and counts_with_sides_once(book, market, shown)
    ]
    twice = tuple(dict.fromkeys(title for title, alike in would if alike))
    if would and not twice:
        return Unjudged(Why.DRAW)
    same = [each for each in _outcomes(others, typed) if each.description == typed.player]
    at_line = [each for each in same if each.point == typed.point]
    # The two sides of a total or a prop have one number, and those of a spread opposite ones.
    if any(each.name == typed.name or typed.market != SPREADS for each in at_line):
        implied = {
            implied_probability(shown.price)
            for book in others.books
            for market in _family(book, typed)
            if (shown := _shown(market, typed)) is not None and not at_two_prices(market, shown)
        }
        why = Why.TWICE if twice else Why.ONE_SIDE
        return Unjudged(why, names=twice, implied=tuple(sorted(implied)))
    numbers = {
        each.point
        for each in same
        if each.point is not None and (typed.market != SPREADS or each.name == typed.name)
    }
    point = typed.point or 0.0
    below = [number for number in numbers if number < point]
    above = [number for number in numbers if number > point]
    nearest = (*([max(below)] if below else []), *([min(above)] if above else []))
    return Unjudged(Why.NO_LINE, points=nearest)


def _logged_in(event: Event, typed: TypedBet) -> tuple[str, bool]:
    """The market the bet is to be logged in, which its closing price is read from, and whether
    its own book has its side at two prices there.

    It is the one its own book shows the number in, and the main one of two, unless only the
    other has its side at one price: no close is taken from two. When that is not known, it is
    the market of alternate lines if the book's main line was read at another number: logged as
    the main one, the bet would close against that other number. Otherwise it is the main market.
    """
    book = event.book(typed.book)
    if book is None:
        return typed.market, False
    twice = {
        market.key: at_two_prices(market, side)
        for market in _family(book, typed)
        if (side := _shown(market, typed)) is not None
    }
    if twice:
        market = min(twice, key=lambda key: (twice[key], key != typed.market))
        return market, twice[market]
    main, more = book.market(typed.market), typed.more_lines
    elsewhere = main is not None and any(
        (each.name, each.description) == (typed.name, typed.player) for each in main.outcomes
    )
    return more if more is not None and elsewhere else typed.market, False


def _longer(event: Event, typed: TypedBet, chance: FairChance, offered: PaMarkets) -> Leg | None:
    """The same bet at another of the owner's books, when one pays more: the best of them, in
    a market the Pennsylvania markets list has there."""
    found = [
        Leg(event, key, market.key, outcome, market.updated, chance)
        for key in OWNER_BOOKS
        if key != typed.book and (book := event.book(key)) is not None
        for market in _family(book, typed)
        if offered.offers(key, event.sport, market.key)
        and (outcome := _shown(market, typed)) is not None
        and not at_two_prices(market, outcome)
        and has_draw(event, market, outcome) == typed.draw
        # By the American odds the apps show, as the provider rounds its decimal ones.
        and decimal_from_american(american_from_decimal(outcome.price)) > typed.price + _HAIR
    ]
    return max(found, key=lambda leg: leg.price, default=None)
