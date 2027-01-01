"""What the command line and the web service share for promotions and smart bets.

Both build their report here, from the same promotions file, bankroll rules, bet log and
prices, so a figure in the browser is the figure the terminal prints.
"""

import logging
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import datetime

from sportstools.bets.bankroll import Standing, find_rules, standing
from sportstools.bets.log import read_log
from sportstools.bets.models import Bet
from sportstools.config import Settings
from sportstools.odds.consensus import CONSENSUS_BOOKS, alternate_line
from sportstools.odds.models import FEATURED_MARKETS, OWNER_BOOKS, SPREADS, Event, OddsSource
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
from sportstools.promos.optimizer import recommend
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
from sportstools.smart_bets.rules import StakePlan, plan_for_budget, plan_from_rules

logger = logging.getLogger(__name__)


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
    event_id: str
    markets: tuple[str, ...]

    @property
    def cost(self) -> int:
        """The most the read can cost, in credits."""
        return credit_cost(self.markets, CONSENSUS_BOOKS)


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
    covered = promo_markets(active, offered)
    wanted: dict[tuple[str, str], set[str]] = {}
    for promotion in active:
        for sport in promotion.sports:
            markets = set(_game_markets(promotion, sport, offered)) - set(covered.get(sport, ()))
            if not markets:
                continue
            for game in _games_read(promotion, source.events(sport), now):
                wanted.setdefault((sport, game.event_id), set()).update(markets)
    return [
        GameRead(sport, event_id, tuple(sorted(markets)))
        for (sport, event_id), markets in sorted(wanted.items())
    ]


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


def read_promo_prices(
    active: Sequence[AnyPromotion], source: OddsSource, now: datetime, offered: PaMarkets
) -> dict[str, list[Event]]:
    """The prices the active promotions need, by sport.

    A King of the Court goes to the leader of a whole night, so the games of it already under
    way are kept too, without prices: the report says that their players are not counted.
    """
    prices = {
        sport: source.odds(sport, markets, CONSENSUS_BOOKS)
        for sport, markets in promo_markets(active, offered).items()
    }
    for read in game_reads(active, source, now, offered):
        game = source.event_odds(read.sport, read.event_id, read.markets, CONSENSUS_BOOKS)
        prices[read.sport] = with_game(prices.get(read.sport, ()), game)
    for promotion in active:
        if not isinstance(promotion, KingOfTheCourt):
            continue
        for sport in promotion.sports:
            for game in source.events(sport):
                if game.started(now) and promotion.names(game):
                    prices[sport] = with_game(prices.get(sport, ()), game)
    return prices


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
    events: Mapping[str, Sequence[Event]] = (
        read_promo_prices(active if read_for is None else read_for, source, now, offered)
        if active
        else {}
    )
    usage = source.usage() if active else None
    recommendations = recommend(
        active, events, now, offered=offered, players=players, pushes=pushes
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
    markets = tuple(smart_prop_markets(choices, offered))
    if not markets:
        return []
    return [
        GameRead(choices.sport, event.event_id, markets)
        for event in source.events(choices.sport)
        if not event.started(now) and plays_in(event, choices.teams)
    ]


def plays_in(event: Event, teams: Sequence[str]) -> bool:
    """Whether a team named, by any part of its name, plays in the game. True for none."""
    playing = f"{event.away_team or ''} {event.home_team or ''}".casefold()
    return not teams or any(team.casefold() in playing for team in teams)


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
    player props are read one game at a time, in the games `smart_prop_reads` names.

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
    prop_reads = smart_prop_reads(choices, source, now, offered)
    for read in prop_reads:
        game = source.event_odds(read.sport, read.event_id, read.markets, CONSENSUS_BOOKS)
        events = with_game(events, game)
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
        prop_games=len(prop_reads),
        push_error=None if pushes is None else pushes.error,
        part_counted=tuple(bet.id for bet in part_counted),
        uncounted_parlays=tuple(bet.id for bet in uncounted if bet.is_parlay),
        log_error=log_error,
    )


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
