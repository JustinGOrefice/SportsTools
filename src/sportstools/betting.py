"""What the command line and the web service share for promotions and smart bets.

Both build their report here, from the same promotions file, bankroll rules, bet log and
prices, so a figure in the browser is the figure the terminal prints.
"""

import logging
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime

from sportstools.bets.bankroll import Standing, find_rules, standing
from sportstools.bets.log import read_log
from sportstools.bets.models import Bet
from sportstools.config import Settings
from sportstools.odds.consensus import CONSENSUS_BOOKS, alternate_line
from sportstools.odds.models import (
    FEATURED_MARKETS,
    OWNER_BOOKS,
    SPREADS,
    Event,
    OddsError,
    OddsNotFoundError,
    OddsSource,
)
from sportstools.odds.names import name_holds
from sportstools.odds.pa_markets import PaMarkets
from sportstools.odds.the_odds_api import (
    NBA,
    NCAAB,
    NCAAF,
    NFL,
    NHL,
    ODDS_MAX_AGE,
    KeptPrices,
    credit_cost,
)
from sportstools.promos.models import (
    AnyPromotion,
    BoostedPrice,
    KingOfTheCourt,
    ParlayBoost,
    ProfitBoost,
    PromoFileError,
)
from sportstools.promos.optimizer import game_gone, recommend
from sportstools.promos.players import Players, from_sleeper
from sportstools.promos.report import PromoReport
from sportstools.promos.same_game import PROP_SPORTS, SameGameCheck, needs_spread
from sportstools.promos.same_game import check as check_price
from sportstools.sleeper import SleeperClient, SleeperError
from sportstools.smart_bets.finder import (
    DEFAULT_KELLY_FRACTION,
    DEFAULT_MIN_EDGE,
    SmartBet,
    find_bets,
    size_stakes,
)
from sportstools.smart_bets.pushes import LazyPushes
from sportstools.smart_bets.report import SmartBetReport
from sportstools.smart_bets.rules import StakePlan, games_of, plan_for_budget, plan_from_rules
from sportstools.smart_bets.typed_price import (
    Judged,
    TypedBet,
    judge,
    means,
    needs_more_lines,
)
from sportstools.smart_bets.typed_report import TypedCheck

logger = logging.getLogger(__name__)

# What a price typed in is told when the odds provider no longer has its game: that it cannot be
# judged, or, with its main lines read before that, why those at other numbers were not.
TYPED_GAME_GONE = "this price cannot be checked"
MORE_LINES_GONE = (
    "the odds provider no longer has the game, which may have been postponed or moved, so make "
    "sure it is still to be played before you bet"
)


def split_promotions(
    promotions: Sequence[AnyPromotion], now: datetime
) -> tuple[list[AnyPromotion], list[AnyPromotion]]:
    """The promotions that can still be used, and the ones whose expiry has passed."""
    active = [promotion for promotion in promotions if promotion.active(now)]
    expired = [promotion for promotion in promotions if not promotion.active(now)]
    return active, expired


def promo_markets(active: Sequence[AnyPromotion], offered: PaMarkets) -> dict[str, list[str]]:
    """The markets to read for each sport the active promotions are for.

    Each market costs a credit, so only the ones a promotion can use are asked for: a
    market the Pennsylvania markets list does not have at the promotion's book, for that
    sport, is not. A boosted price is left out, and so are the player props and alternate
    lines a promotion names: they are read one game at a time, by `game_reads`. An Early Win
    reads only the sports it was measured for, the only ones it is valued in. The spreads are
    read beside a moneyline and a total whose same-game parlays need each game's spread to be
    listed (`needs_spread`), as in college games.
    """
    searching = [promotion for promotion in active if not isinstance(promotion, BoostedPrice)]
    wanted: dict[str, set[str]] = {}
    for promotion in searching:
        parlay = parlay_terms(promotion)
        for sport in promotion.valued_sports:
            listed = {
                market
                for market in promotion.main_markets
                if offered.offers(promotion.book, sport, market)
            }
            if parlay is not None and needs_spread(parlay, sport, listed):
                listed.add(SPREADS)
            if listed:
                wanted.setdefault(sport, set()).update(listed)
    return {sport: sorted(markets) for sport, markets in sorted(wanted.items())}


def boosted_read(promotion: BoostedPrice, offered: PaMarkets) -> bool:
    """Whether a boosted price's game is read: it gives the day of its game, and the
    Pennsylvania markets list has any of its markets."""
    (sport,) = promotion.sports
    return promotion.dated and any(
        offered.offers(promotion.book, sport, market) for market in promotion.market_keys
    )


def prop_markets(promotion: AnyPromotion, sport: str, offered: PaMarkets) -> tuple[str, ...]:
    """The markets a promotion reads in each of its games of `sport`: the player props and
    alternate lines it names.

    Only the ones the Pennsylvania markets list has at the promotion's book for the sport.
    """
    return tuple(
        market for market in promotion.prop_markets if offered.offers(promotion.book, sport, market)
    )


def pairs_props(active: Sequence[AnyPromotion], offered: PaMarkets) -> bool:
    """Whether a parlay boost among the active promotions reads player props in a sport
    whose same-game parlays pair them (`PROP_SPORTS`), once each player's team is known. A
    game's alternate lines are read one game at a time too, but have no player."""
    return any(
        takes_parlays(promotion)
        and sport in PROP_SPORTS
        and any(not alternate_line(market) for market in prop_markets(promotion, sport, offered))
        for promotion in active
        for sport in promotion.sports
    )


def parlay_terms(promotion: AnyPromotion) -> ParlayBoost | None:
    """The parlays a promotion takes, as a parlay boost: itself, or a profit boost's that
    takes parlays. None for any other."""
    if isinstance(promotion, ParlayBoost):
        return promotion
    if isinstance(promotion, ProfitBoost) and promotion.parlays:
        return promotion.as_parlay()
    return None


def takes_parlays(promotion: AnyPromotion) -> bool:
    """Whether a promotion lists same-game parlays: a parlay boost, or a profit boost that
    takes parlays."""
    return parlay_terms(promotion) is not None


def players_from(client: SleeperClient) -> Players | None:
    """Each NFL player's team and position, from Sleeper's player list. It costs nothing,
    and is kept for a day. None when Sleeper cannot give it."""
    try:
        return from_sleeper(client.players())
    except SleeperError as error:
        logger.warning("Could not read Sleeper's player list for same-game props: %s", error)
        return None


@dataclass(frozen=True)
class GameRead:
    """One game to read on its own: the sport, the game and its markets."""

    sport: str
    # The game as the list of the sport's games has it, without prices.
    game: Event
    markets: tuple[str, ...]
    # The promotions that need it, which is none for the smart bets. It is the same read for
    # whichever they are.
    read_for: tuple[AnyPromotion, ...] = field(default=(), compare=False)

    @property
    def event_id(self) -> str:
        return self.game.event_id

    @property
    def cost(self) -> int:
        """The most the read can cost, in credits."""
        return credit_cost(self.markets, CONSENSUS_BOOKS)

    def prices(self, source: OddsSource) -> Event | None:
        """The game with its prices. None when the provider no longer has it, as the list of
        games is kept for an hour and a game can be postponed or moved meanwhile."""
        try:
            return source.event_odds(self.sport, self.event_id, self.markets, CONSENSUS_BOOKS)
        except OddsNotFoundError:
            return None


def game_reads(
    active: Sequence[AnyPromotion], source: OddsSource, now: datetime, offered: PaMarkets
) -> list[GameRead]:
    """The one-game reads the active promotions need, each game once.

    Two kinds of promotion read games one at a time. A boosted price names its game, which is
    found in the list of the sport's games: the first of the named team's games, unless it has
    kicked off, and no other. One that names player props or alternate lines reads each game
    of its sport that it covers and that has not kicked off, for each of those markets it
    names: all of them, or those of the teams its `games` names. Listing the games is free.
    Each game read costs a credit for each market.

    A game two promotions need is read once, for the markets of both. A market the
    sport-wide read already brings for that sport is left out, so a game is never read
    twice for it and no book's line is counted twice. A promotion whose markets are all
    brought that way needs no read of its own, and nor does one that the Pennsylvania
    markets list has none of the markets of, or a boosted price without the day of its game.
    """
    return _game_reads(active, source.events, now, offered)


def _game_reads(
    active: Sequence[AnyPromotion],
    games: Callable[[str], Sequence[Event]],
    now: datetime,
    offered: PaMarkets,
) -> list[GameRead]:
    """The reads of `game_reads`, with `games` giving the list of a sport's games."""
    covered = promo_markets(active, offered)
    wanted: dict[tuple[str, str], set[str]] = {}
    listed: dict[tuple[str, str], Event] = {}
    read_for: dict[tuple[str, str], list[AnyPromotion]] = {}
    for promotion in active:
        for sport in promotion.sports:
            markets = _own_read(promotion, sport, offered, covered)
            if not markets:
                continue
            for game in _games_read(promotion, games(sport), now):
                key = (sport, game.event_id)
                wanted.setdefault(key, set()).update(markets)
                listed[key] = game
                read_for.setdefault(key, []).append(promotion)
    return [
        GameRead(key[0], listed[key], tuple(sorted(markets)), tuple(read_for[key]))
        for key, markets in sorted(wanted.items())
    ]


def _own_read(
    promotion: AnyPromotion, sport: str, offered: PaMarkets, covered: Mapping[str, Sequence[str]]
) -> set[str]:
    """The markets a promotion reads one game at a time that the sport-wide read, `covered`,
    does not bring."""
    return set(_game_markets(promotion, sport, offered)) - set(covered.get(sport, ()))


def _game_markets(promotion: AnyPromotion, sport: str, offered: PaMarkets) -> tuple[str, ...]:
    """The markets a promotion reads one game at a time, for a sport."""
    if isinstance(promotion, BoostedPrice):
        return promotion.market_keys if boosted_read(promotion, offered) else ()
    return prop_markets(promotion, sport, offered)


def _games_read(promotion: AnyPromotion, events: Sequence[Event], now: datetime) -> list[Event]:
    """The games a promotion reads one at a time, from the list of its sport's games."""
    if isinstance(promotion, BoostedPrice):
        game = promotion.its_game(events)
        # A game that has kicked off has only in-play prices, and the bet can no longer
        # be made. The team's next game is not this bet's game.
        return [game] if game is not None and not game.started(now) else []
    return [event for event in events if not event.started(now) and promotion.names(event)]


@dataclass(frozen=True)
class ReadCost:
    """What reading the prices the active promotions need costs, at most, in credits."""

    # The reads of every game of a sport at once.
    sport_wide: int
    # The reads of one game at a time.
    games: tuple[GameRead, ...]

    @property
    def one_game(self) -> int:
        return sum(read.cost for read in self.games)

    @property
    def total(self) -> int:
        return self.sport_wide + self.one_game


def read_cost(
    active: Sequence[AnyPromotion],
    source: OddsSource,
    now: datetime,
    offered: PaMarkets,
    kept: KeptPrices | None = None,
) -> ReadCost:
    """What a read would cost now, before it is made. It reads only the free lists of games.

    It is the most each call can cost, as a game is charged only for the markets its books
    offer. With `kept`, the prices the source would reuse, a read whose answer is kept from
    the last ten minutes costs nothing and is left out.
    """
    sport_wide = sum(
        credit_cost(markets, CONSENSUS_BOOKS)
        for sport, markets in promo_markets(active, offered).items()
        if kept is None or not kept.holds(sport, markets, CONSENSUS_BOOKS, ODDS_MAX_AGE)
    )
    games = tuple(
        read
        for read in game_reads(active, source, now, offered)
        if kept is None
        or not kept.holds_event(
            read.sport, read.event_id, read.markets, CONSENSUS_BOOKS, ODDS_MAX_AGE
        )
    )
    return ReadCost(sport_wide, games)


@dataclass(frozen=True)
class PromoPrices:
    """The prices the active promotions need, and the games that could not be read for them."""

    # The games with their prices, by sport.
    events: Mapping[str, Sequence[Event]]
    # The ids of those the provider no longer had when they were read on their own, each with
    # the promotions it was read for. They have only the prices that the sport-wide read
    # brought, if any.
    gone: Mapping[str, Sequence[AnyPromotion]]
    # Every game the provider lists in each sport read, with prices or without, so that a team in
    # none of them is told from one whose games were not read.
    listed: Mapping[str, Sequence[Event]]


def read_promo_prices(
    active: Sequence[AnyPromotion], source: OddsSource, now: datetime, offered: PaMarkets
) -> PromoPrices:
    """The prices the active promotions need, by sport.

    A game the provider no longer has is kept as its list of games has it, for the report to
    name, and the rest are read. Any other error stops the read, since a promotion missing its
    prices with no reason given would mislead.

    Some games already under way are kept too, without prices. A King of the Court goes to the
    leader of a whole night, and the report says that the players of those games are not
    counted. A boosted price stays on its own game, and the report says that it has kicked off:
    without it, the bet would pass to the team's next game once another promotion reads that.
    """
    covered = promo_markets(active, offered)
    prices = {
        sport: source.odds(sport, markets, CONSENSUS_BOOKS) for sport, markets in covered.items()
    }
    lists: dict[str, Sequence[Event]] = {}

    def games(sport: str) -> Sequence[Event]:
        # Asked for once, as it is free but not kept when the prices are refreshed.
        if sport not in lists:
            lists[sport] = source.events(sport)
        return lists[sport]

    gone = {}
    for read in _game_reads(active, games, now, offered):
        priced = read.prices(source)
        if priced is None:
            gone[read.event_id] = read.read_for
        prices[read.sport] = with_game(prices.get(read.sport, ()), priced or read.game)
    for promotion in active:
        for sport in promotion.sports:
            # Where the sport-wide read brings a boosted price's markets, it has these games too.
            own = isinstance(promotion, BoostedPrice) and _own_read(
                promotion, sport, offered, covered
            )
            if not own and not isinstance(promotion, KingOfTheCourt):
                continue
            for game in games(sport):
                if game.started(now) and promotion.names(game):
                    prices[sport] = with_game(prices.get(sport, ()), game)
    listed = {sport: [*prices.get(sport, ()), *lists.get(sport, ())] for sport in {*prices, *lists}}
    return PromoPrices(prices, gone, listed)


def with_game(events: Sequence[Event], game: Event) -> list[Event]:
    """A sport's games with one game's further markets added to it.

    The game is one event however many reads its prices came from. A second copy of it
    would have every book's line counted twice in the consensus, and a fair chance from
    two books would say four.
    """
    if not any(event.event_id == game.event_id for event in events):
        return [*events, game]
    return [_merged(event, game) if event.event_id == game.event_id else event for event in events]


def _merged(event: Event, more: Event) -> Event:
    """The event with the markets `more` has that it lacks, book by book."""
    books = {book.book: book for book in event.books}
    for book in more.books:
        held = books.get(book.book)
        if held is None:
            books[book.book] = book
            continue
        keys = {market.key for market in held.markets}
        new = tuple(market for market in book.markets if market.key not in keys)
        books[book.book] = replace(held, markets=(*held.markets, *new))
    return replace(event, books=tuple(books.values()))


def rules_standing(settings: Settings, now: datetime) -> Standing | None:
    """Where the owner's bankroll rules stand, with the bet log counted in.

    None when there is no rules file. A rules file or a bet log that cannot be read
    raises, as it does for the smart bets.
    """
    rules = find_rules(settings.bankroll_file)
    if rules is None:
        return None
    return standing(rules, read_log(settings.bets_file, missing_ok=True), now)


def promo_report(  # noqa: PLR0913, PLR0917 - the list and the rules sit beside the prices
    active: Sequence[AnyPromotion],
    expired: Sequence[AnyPromotion],
    source: OddsSource,
    now: datetime,
    offered: PaMarkets,
    rules: Standing | None = None,
    players: Players | None = None,
    *,
    read_for: Sequence[AnyPromotion] | None = None,
    pushes: LazyPushes | None = None,
) -> PromoReport:
    """Read the prices the active promotions need, and find the best use of each.

    Only markets on the Pennsylvania markets list, `offered`, are recommended or hedged
    in. With `rules`, a stake or a hedge of the owner's own money that is over them is
    marked. With `players`, a parlay boost's player props are paired with their games.
    With `read_for`, the prices read are the ones those promotions need, as a report of
    them all read them, and `active` is a few of them.

    `pushes` gives the chance of a push on a whole-number spread or total, as it does for the
    smart bets, so that a bet on one is ranked and valued with it. Every place that works out
    a promotion's bets passes it, or the bet shown and the bet logged could differ.
    """
    prices = (
        read_promo_prices(active if read_for is None else read_for, source, now, offered)
        if active
        else PromoPrices({}, {}, {})
    )
    usage = source.usage() if active else None
    recommendations = recommend(
        active,
        prices.events,
        now,
        listed=prices.listed,
        gone=prices.gone,
        offered=offered,
        players=players,
        pushes=pushes,
    )
    return PromoReport(
        now,
        recommendations,
        expired,
        usage,
        rules,
        push_error=None if pushes is None else pushes.error,
    )


def named(promotions: Sequence[AnyPromotion], name: str) -> list[AnyPromotion]:
    """The active promotion with this name, matched without regard to case."""
    found = [each for each in promotions if each.name.casefold() == name.casefold()]
    if not found:
        raise PromoFileError(f"no active promotion is named {name!r}")
    if len(found) > 1:
        raise PromoFileError(f"{len(found)} active promotions are named {name!r}")
    return found


def check_same_game(
    report: PromoReport, number: int, price: float
) -> tuple[ParlayBoost, SameGameCheck]:
    """What `price`, in decimal odds, is worth for same-game parlay `number` of the one
    promotion in the report, as the report numbers them from 1."""
    (recommendation,) = report.recommendations
    promotion = recommendation.promotion
    if isinstance(promotion, ProfitBoost) and promotion.parlays:
        # Its same-game parlays are checked at its boost, as a parlay boost's are.
        promotion = promotion.as_parlay()
    if not isinstance(promotion, ParlayBoost):
        raise PromoFileError(f"{promotion.name} takes no parlays")
    shown = recommendation.same_game
    if not 1 <= number <= len(shown):
        found = {0: "no same-game parlays", 1: "only 1 same-game parlay"}.get(
            len(shown), f"only {len(shown)} same-game parlays"
        )
        raise PromoFileError(f"{promotion.name} has {found} to check at these prices")
    return promotion, check_price(promotion, shown[number - 1], price)


@dataclass(frozen=True)
class SmartBetChoices:
    """What to look through for smart bets, and how to size them."""

    sport: str = NFL
    # Each market read costs a credit.
    markets: Sequence[str] = tuple(sorted(FEATURED_MARKETS))
    kelly: float = DEFAULT_KELLY_FRACTION
    # The smallest edge to list, as a share of the stake.
    min_edge: float = DEFAULT_MIN_EDGE
    # The player prop markets to read, by The Odds API's keys. Each is read one game at a
    # time, at a credit for each market in each game.
    props: Sequence[str] = ()
    # The games to read props in, by part of a team's name, as in "Chiefs". None names
    # every game that has not kicked off.
    teams: Sequence[str] = ()


def smart_bet_markets(choices: SmartBetChoices, offered: PaMarkets) -> list[str]:
    """The markets to read: those asked for that the Pennsylvania markets list has, for
    the sport, at one or more of the owner's books."""
    return _listed(choices.markets, choices.sport, offered)


# The sports the web app's Smart bets page reads, in the order it offers them. It opens on the
# first. The command reads any sport.
PAGE_SPORTS = (NFL, NBA, NHL, NCAAF, NCAAB)


def page_sports(offered: PaMarkets, shown: str) -> list[str]:
    """The sports the Smart bets page offers: those the Pennsylvania markets list has a
    moneyline, a spread or a total for, at one or more of the owner's books, and the one
    `shown`, so that the page never names another than the one it is about."""
    return [
        sport
        for sport in PAGE_SPORTS
        if sport == shown or smart_bet_markets(SmartBetChoices(sport), offered)
    ]


def smart_prop_markets(choices: SmartBetChoices, offered: PaMarkets) -> list[str]:
    """The player prop markets to read, as `smart_bet_markets` picks the main ones."""
    return _listed(choices.props, choices.sport, offered)


def _listed(markets: Sequence[str], sport: str, offered: PaMarkets) -> list[str]:
    return [
        market
        for market in sorted(set(markets))
        if any(offered.offers(book, sport, market) for book in OWNER_BOOKS)
    ]


def smart_prop_reads(
    choices: SmartBetChoices, source: OddsSource, now: datetime, offered: PaMarkets
) -> list[GameRead]:
    """The games to read player props in, one read each.

    Every game of the sport that has not kicked off and, when `choices.teams` names any,
    that one of them plays in. Listing the games is free; each read costs a credit for
    each prop market. None when no prop market asked for is on the Pennsylvania markets
    list at any of the owner's books.
    """
    props = smart_prop_markets(choices, offered)
    return _prop_reads(choices, props, source.events(choices.sport), now) if props else []


def _prop_reads(
    choices: SmartBetChoices, props: Sequence[str], games: Sequence[Event], now: datetime
) -> list[GameRead]:
    return [
        GameRead(choices.sport, event, tuple(props))
        for event in games
        if not event.started(now) and plays_in(event, choices.teams)
    ]


def plays_in(event: Event, teams: Sequence[str]) -> bool:
    """Whether a team named, by a part of its name, plays in the game. True for none."""
    playing = f"{event.away_team or ''} {event.home_team or ''}"
    return not teams or any(name_holds(playing, team) for team in teams)


def smart_read_cost(
    choices: SmartBetChoices,
    source: OddsSource,
    now: datetime,
    offered: PaMarkets,
    kept: KeptPrices | None = None,
) -> ReadCost:
    """What the smart bets' read would cost now, before it is made, as `read_cost` says.

    The main markets are read for every game at once and the player props one game at a
    time. A read kept from the last ten minutes costs nothing and is left out.
    """
    markets = smart_bet_markets(choices, offered)
    sport_wide = (
        credit_cost(markets, CONSENSUS_BOOKS)
        if markets
        and (kept is None or not kept.holds(choices.sport, markets, CONSENSUS_BOOKS, ODDS_MAX_AGE))
        else 0
    )
    games = tuple(
        read
        for read in smart_prop_reads(choices, source, now, offered)
        if kept is None
        or not kept.holds_event(
            read.sport, read.event_id, read.markets, CONSENSUS_BOOKS, ODDS_MAX_AGE
        )
    )
    return ReadCost(sport_wide, games)


def smart_bet_report(  # noqa: PLR0913 - what is looked up beside the prices is by keyword
    choices: SmartBetChoices,
    plan: StakePlan,
    source: OddsSource,
    now: datetime,
    offered: PaMarkets,
    *,
    pushes: LazyPushes | None = None,
    in_log: Callable[[SmartBet], Sequence[Bet]] | None = None,
    log_error: str | None = None,
) -> SmartBetReport:
    """Read the prices, and list the bets that beat the fair price.

    A price counts only in a market the Pennsylvania markets list, `offered`, has at its
    book for the sport. A market that no book of the owner's has there is not read at all. The
    player props are read one game at a time, in the games `smart_prop_reads` names. A game the
    provider no longer has is named, and the rest are read.

    `pushes` gives the chance of a push on a whole-number spread or total. It reads
    nflverse only once such a line is found. Without it, such a line is listed as one that
    can push.

    `in_log` gives a listed bet as it is in the bet log: more than once when it was placed
    again, and empty when it is not there. One that is there is given no stake, and leaves the
    room under the limits to the others: the plan's limits count its money on its game already,
    as they do every open bet's. Without `in_log`, no bet is looked for in the log. `log_error`
    is why the log could not be read, when it could not, for the report to say.
    """
    markets = smart_bet_markets(choices, offered)
    props = smart_prop_markets(choices, offered)
    events = source.odds(choices.sport, markets, CONSENSUS_BOOKS) if markets else []
    listed = source.events(choices.sport) if props else []
    prop_reads = _prop_reads(choices, props, listed, now)
    gone = []
    for read in prop_reads:
        priced = read.prices(source)
        if priced is None:
            gone.append(read.game)
        events = with_game(events, priced or read.game)
    bets = find_bets(
        events, now, min_edge=choices.min_edge, offered=offered, props=props, pushes=pushes
    )
    asked = tuple(sorted({*choices.markets, *choices.props}))
    unlisted = tuple(
        (book, market)
        for book in OWNER_BOOKS
        for _, market in offered.unlisted(book, (choices.sport,), asked)
    )
    limits = plan.limits
    if in_log is not None:
        bets = [
            replace(bet, logged=known[0].id if (known := in_log(bet)) else None) for bet in bets
        ]
    if limits is not None:
        bets = size_stakes(bets, limits, choices.kelly)
    games = sum(1 for event in events if event.books and not event.started(now))
    uncounted, part_counted = _not_counted(plan, choices.sport, now)
    # With no game listed there is none to look for a team in. The list can be older than the
    # prices, so a team is looked for in both.
    teams = tuple(choices.teams) if listed else ()
    every = (*events, *listed)
    return SmartBetReport(
        now,
        bets,
        games,
        choices.min_edge,
        choices.kelly,
        limits,
        source.usage(),
        plan.withheld,
        plan.from_rules,
        tuple(bet.id for bet in uncounted),
        choices.sport,
        held=len(events),
        started=sum(1 for event in events if event.started(now)),
        unlisted=unlisted,
        read=bool(markets or props),
        props=tuple(props),
        prop_games=len(prop_reads) - len(gone),
        gone=tuple(gone),
        teams=teams,
        unknown_teams=tuple(
            team for team in teams if not any(plays_in(event, [team]) for event in every)
        ),
        coming=any(not event.started(now) and plays_in(event, teams) for event in every),
        unread=bool(listed) and not markets and not prop_reads,
        push_error=None if pushes is None else pushes.error,
        part_counted=tuple(bet.id for bet in part_counted),
        uncounted_parlays=tuple(bet.id for bet in uncounted if bet.is_parlay),
        log_error=log_error,
    )


@dataclass(frozen=True)
class _TypedPrices:
    """The game a price typed in is on, with the other books' prices on it."""

    event: Event
    # Whether the lines at other numbers than the main one were read with it.
    more_lines: bool = False


def check_typed(  # noqa: PLR0913 - what is looked up beside the prices is by keyword
    typed: TypedBet,
    plan: StakePlan,
    source: OddsSource,
    now: datetime,
    offered: PaMarkets,
    *,
    kept: KeptPrices | None = None,
    pushes: LazyPushes | None = None,
    log: Iterable[Bet] = (),
    in_log: Callable[[SmartBet], Sequence[Bet]] | None = None,
) -> TypedCheck:
    """Read the other books' prices for a price typed in, and say what it is worth.

    The main market is read first, and the lines at other numbers only when
    `needs_more_lines` says they would help, so a check costs 2 credits at most. `kept` is what
    the source would reuse at no cost. When the second read fails, the answer comes from the
    first and says so.

    `log` is the bets in the owner's log, each once, for the open ones on the game, and `in_log`
    gives the bet as it is there, as `smart_bet_report` takes it. One that is there gets no
    stake. The stake is held to `plan` as a smart bet's is.
    """
    event, missed = _typed_prices(typed, source, kept)
    judged = judge(event, typed, offered, now, pushes)
    bet = judged.bet
    sport, game = typed.event.sport, typed.event.event_id
    on_game = tuple(each for each in log if each.is_open and game in games_of(each))
    if bet is not None:
        if in_log is not None and (known := _known(bet, in_log, _names(judged, event, on_game))):
            bet = replace(bet, logged=known[0].id)
        if judged.worth_a_stake and plan.limits is not None:
            (bet,) = size_stakes([bet], plan.limits)
        judged = replace(judged, bet=bet)
    uncounted, part_counted = _not_counted(plan, sport, now)
    unmatched = [each.id for each in (*uncounted, *part_counted) if game not in games_of(each)]
    return TypedCheck(
        now,
        judged,
        plan,
        listed=typed.book not in OWNER_BOOKS
        or bet is None
        or offered.offers(typed.book, sport, bet.leg.market),
        on_game=on_game,
        unmatched=tuple(sorted(unmatched)),
        missed=missed,
        push_error=None if pushes is None else pushes.error,
        usage=source.usage(),
    )


def _names(judged: Judged, event: Event, on_game: Iterable[Bet]) -> list[str | None]:
    """The names a judged bet's player can have in the owner's log: as the books write it, and
    as the owner typed it in a bet on the game, which can be a part of it. None for a bet on no
    player."""
    player = judged.typed.player
    if player is None:
        return [None]
    typed = {bet.player for bet in on_game if bet.player}
    return [player, *sorted(name for name in typed if means(event, judged.typed, name))]


def _known(
    bet: SmartBet, in_log: Callable[[SmartBet], Sequence[Bet]], names: Iterable[str | None]
) -> Sequence[Bet]:
    """A bet as it is in the owner's log, under any of its player's `names`."""
    for name in names:
        outcome = replace(bet.leg.outcome, description=name)
        if known := in_log(replace(bet, leg=replace(bet.leg, outcome=outcome))):
            return known
    return ()


def typed_cost(typed: TypedBet, kept: KeptPrices | None) -> int:
    """What checking a price typed in would cost now, at most, in credits. It calls nothing."""
    more = typed.more_lines
    second = 0 if more is None else credit_cost((more,), CONSENSUS_BOOKS)
    held = _kept_prices(typed, kept)
    sport, game = typed.event.sport, typed.event.event_id
    if held is None:
        main = (typed.market,)
        if (
            typed.market not in FEATURED_MARKETS
            and kept is not None
            and kept.holds_event(sport, game, main, CONSENSUS_BOOKS, ODDS_MAX_AGE)
        ):
            # That the provider has no such game, which is not asked again either.
            return 0
        return credit_cost(main, CONSENSUS_BOOKS) + second
    if more is None or held.more_lines or not needs_more_lines(held.event, typed):
        return 0
    if kept is not None and kept.holds_event(sport, game, (more,), CONSENSUS_BOOKS, ODDS_MAX_AGE):
        return 0
    return second


def _typed_prices(
    typed: TypedBet, source: OddsSource, kept: KeptPrices | None
) -> tuple[Event, str | None]:
    """The game with the prices that judge a bet typed in, and why its lines at other numbers
    could not be read, when they were asked for and failed."""
    sport, game, market = typed.event.sport, typed.event.event_id, typed.market
    found = _kept_prices(typed, kept)
    if found is None and market in FEATURED_MARKETS:
        # Every game of the sport for the one credit that this game alone would cost.
        found = _TypedPrices(_its_game(source.odds(sport, (market,), CONSENSUS_BOOKS), typed))
    elif found is None:
        try:
            found = _TypedPrices(source.event_odds(sport, game, (market,), CONSENSUS_BOOKS))
        except OddsNotFoundError:
            raise OddsNotFoundError(game_gone([typed.event], TYPED_GAME_GONE)) from None
    more = typed.more_lines
    if more is None or found.more_lines or not needs_more_lines(found.event, typed):
        return found.event, None
    try:
        others = source.event_odds(sport, game, (more,), CONSENSUS_BOOKS)
    except OddsNotFoundError:
        return found.event, MORE_LINES_GONE
    except OddsError as error:
        return found.event, str(error)
    return _merged(found.event, others), None


def _kept_prices(typed: TypedBet, kept: KeptPrices | None) -> _TypedPrices | None:
    """The prices on the game read in the last ten minutes, from the answer read last of those
    that hold the bet's main market. None when there is none.

    They are taken from the kept answers themselves, which call nothing. Asked of the source
    again, an answer for three markets that turned ten minutes old in between would be read
    anew for three credits.
    """
    if kept is None:
        return None
    sport, game, market = typed.event.sport, typed.event.event_id, typed.market
    if market in FEATURED_MARKETS:
        rest = sorted(FEATURED_MARKETS - {market})
        latest = _read_last(
            ((market, *rest), *((market, other) for other in rest), (market,)),
            lambda asked: kept.odds_read(sport, asked, CONSENSUS_BOOKS, ODDS_MAX_AGE),
        )
        if latest is None:
            return None
        return _TypedPrices(_its_game(kept.odds(sport, latest, CONSENSUS_BOOKS), typed))
    more = typed.more_lines
    latest = _read_last(
        (*([(market, more)] if more else []), (market,)),
        lambda asked: kept.event_odds_read(sport, game, asked, CONSENSUS_BOOKS, ODDS_MAX_AGE),
    )
    if latest is None:
        return None
    event = kept.event_odds(sport, game, latest, CONSENSUS_BOOKS)
    return _TypedPrices(event, more_lines=len(latest) > 1)


def _read_last(
    asked: Iterable[tuple[str, ...]], read: Callable[[tuple[str, ...]], datetime | None]
) -> tuple[str, ...] | None:
    """The markets of the answer read last, by when `read` says each was. The first of those
    read at one time, and None when none is kept."""
    times = {markets: at for markets in asked if (at := read(markets)) is not None}
    return max(times, key=lambda markets: times[markets], default=None)


def _its_game(events: Sequence[Event], typed: TypedBet) -> Event:
    """The game of a bet typed in among those read, or without prices when it is not there."""
    game = typed.event.event_id
    return next((event for event in events if event.event_id == game), typed.event)


def _not_counted(plan: StakePlan, sport: str, now: datetime) -> tuple[list[Bet], list[Bet]]:
    """The open bets that could be on a game of the sport and that its maximum stake does not
    count: those on no game at the odds provider, and the parlays with a leg on none."""
    # An open bet with no game id could be on any game still to come in the sport. So could
    # a parlay's leg not matched yet, whatever kickoff the parlay was logged with.
    uncounted = [
        bet
        for bet in plan.unmatched
        if bet.sport == sport and (bet.is_parlay or bet.kickoff is None or bet.kickoff > now)
    ]
    return uncounted, [bet for bet in plan.part_matched if bet.sport == sport]


def stake_plan(
    settings: Settings,
    now: datetime,
    log: Iterable[Bet],
    bankroll: float | None = None,
    max_stake: float | None = None,
) -> StakePlan:
    """How the stakes are set.

    The bankroll rules set the stakes when the owner has a rules file, with the bet log
    counted in, which is read again with them. A `bankroll` and a `max_stake` can then lower a
    figure and never raise it. Without rules they are the budget, with the open bets of `log`,
    each bet in it once, counted toward the maximum stake on their games. Without either the
    stakes are shares, which no open bet changes.
    """
    where = rules_standing(settings, now)
    if where is not None:
        return plan_from_rules(where, bankroll, max_stake)
    if bankroll is None:
        return StakePlan()
    return plan_for_budget(bankroll, max_stake, log)
