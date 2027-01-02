"""What the web service asks of the engine, with the slow parts kept between requests.

Each request reads Sleeper through a new client, so the player list and the rosters are
as fresh as the cache's own limits allow, and every client shares one rate limiter. The
projections are slow to build, so one projector for each season is kept in memory for as
long as the nflverse data behind it is reused.

The betting pages read the owner's own promotions file, bet log and bankroll rules, and
the prices already kept from The Odds API. Opening a page never reads prices, because a
read costs credits: only `read_promo_prices`, `read_smart_bet_prices`, `check_price` and
`read_closes` do, and the service calls them for a press of a button alone.

Everything returned is real league or betting data. It is sent to the browser and stored
nowhere. The engine keeps the result of a backtest it runs, which is made of public
results and made-up leagues. It writes the bet log when a bet is added, matched to its
game, given its player, settled, corrected or removed from the app, or its closing prices
are read there, as the command line would, with the log's history for a bet removed, or for
one as it was before it was matched, named, corrected or given another result, and the
promotions file when a promotion is added or taken out there. Of a form that logged a bet it
keeps a hash, the bet's number and a hash of the bet, so that the same form sent again logs
nothing (`api/logged_forms.py`).
"""

import threading
from collections import Counter
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import AbstractContextManager, contextmanager
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from pathlib import Path

from sportstools.api import price_check, promo_form, reports
from sportstools.api.logged_forms import LoggedForms
from sportstools.api.reports import PriceState
from sportstools.api.schemas import Weeks
from sportstools.backtest.command import (
    BacktestError,
    Choices,
    backtest,
    default_seasons,
    seasons_to_load,
    standard_rules,
)
from sportstools.backtest.page import FROM_APP, BacktestRun, latest_run, run_page, save_run
from sportstools.bets.bankroll import BankrollError, Standing, load_rules, standing
from sportstools.bets.commands import (
    LoggedBets,
    Namesakes,
    add_bet,
    closing_due,
    correct_bet,
    featured_markets,
    history_missed,
    link_bet,
    log_placed,
    logged_already,
    logged_bets,
    match_leg,
    name_player,
    read_closes,
    remove_bet,
    said_when_logged,
    settle_bet,
    smart_bet_in,
)
from sportstools.bets.history import history_path
from sportstools.bets.log import BetLogError, read_log
from sportstools.bets.models import Bet
from sportstools.bets.report import log_unread, pick
from sportstools.bets.summary import summarize, year_of
from sportstools.betting import (
    PAGE_SPORTS,
    SmartBetChoices,
    boosted_read,
    check_same_game,
    check_typed,
    game_reads,
    named,
    page_sports,
    pairs_props,
    players_from,
    promo_markets,
    promo_report,
    prop_markets,
    read_promo_prices,
    rules_standing,
    smart_bet_markets,
    smart_bet_report,
    split_promotions,
    stake_plan,
)
from sportstools.clock import current_time
from sportstools.config import Settings
from sportstools.draft.follow import DEFAULT_TOP as DRAFT_TOP
from sportstools.draft.follow import (
    VALUES_RETRY,
    DraftReport,
    draft_lineups,
    draft_values,
    read_again,
)
from sportstools.draft.report import old_values
from sportstools.exposure.tally import Exposure
from sportstools.lineup.alerts import AlertReport
from sportstools.lineup.matchup_report import MatchupReport
from sportstools.lineup.playoffs_report import PlayoffsReport
from sportstools.lineup.report import Report
from sportstools.odds import KeptPrices, OddsNotKeptError, OddsSource, TheOddsApiClient
from sportstools.odds.consensus import CONSENSUS_BOOKS
from sportstools.odds.maths import decimal_from_american
from sportstools.odds.metered import MeteredSource, Spent
from sportstools.odds.pa_markets import PaMarkets, load_pa_markets
from sportstools.odds.the_odds_api import NFL, ODDS_MAX_AGE, credit_cost
from sportstools.places import WEB_APP
from sportstools.projections.history import PastSeasons, load_past_seasons
from sportstools.projections.models import Dataset, Schedule
from sportstools.projections.nflverse import (
    DUE_MAX_AGE,
    NflverseError,
    dataset_max_age,
    load_dataset,
    load_schedule,
)
from sportstools.projections.outlook import Projector
from sportstools.projections.sources import build_source
from sportstools.promos.entry import PromoEntryError, add_promotion, remove_promotion
from sportstools.promos.models import (
    PENNSYLVANIA,
    AnyPromotion,
    BoostedPrice,
    ParlayBoost,
    PromoFileError,
    load_promotions,
)
from sportstools.promos.players import Players
from sportstools.promos.plays import Play, plays, same_game_play, smart_play
from sportstools.promos.prune import prune_promotions
from sportstools.promos.report import log_values, pair_name, same_game_note
from sportstools.promos.same_game import SameGameCheck
from sportstools.push.digest import Digest, week_digest
from sportstools.review import report as review_report
from sportstools.review.draft_review import DraftsReview, Results, review_drafts, rookie_years
from sportstools.review.season import Past, SeasonReview, after_last, past_weeks, review_season
from sportstools.review.today import LeagueWorths
from sportstools.review.trade_review import TradesReview, review_trades
from sportstools.review.waiver_review import WaiversReview, review_waivers
from sportstools.services import ServiceLine, service_lines
from sportstools.sleeper import SleeperClient, SleeperError
from sportstools.sleeper.cache import Cache, FileCache
from sportstools.sleeper.client import MAX_CALLS_PER_MINUTE, MINUTE
from sportstools.sleeper.lineup import LeagueLineup, fetch_leagues, fetch_lineups
from sportstools.sleeper.models import League, User
from sportstools.sleeper.ratelimit import RateLimiter
from sportstools.smart_bets.pushes import LazyPushes, PushChances, load_push_chances
from sportstools.smart_bets.report import sport_name
from sportstools.smart_bets.rules import StakePlan
from sportstools.smart_bets.typed_price import typed_bet
from sportstools.store import LoggedForm, open_store
from sportstools.trades.analysis import TradeError
from sportstools.values.report import DEFAULT_TOP, ValuesReport
from sportstools.waivers.report import WaiverReport
from sportstools.weekly import (
    LAST_WEEK,
    NO_CALENDAR,
    Offseason,
    PastWeek,
    ReadSchedule,
    TradeOffer,
    Week,
    WeekNow,
    between,
    exposure,
    is_dynasty,
    lineup_alerts,
    matchup_chances,
    no_leagues_yet,
    offseason,
    player_values,
    review_week,
    review_worths,
    start_sit,
    team_trade,
    title_chances,
    trade_teams,
    waiver_targets,
    week_now,
    week_over,
)

# Opens a Sleeper client for one request. The argument is whether to skip the cache.
ClientFactory = Callable[[bool], AbstractContextManager[SleeperClient]]

# Loads the nflverse data for the given seasons.
DatasetLoader = Callable[[list[int]], Dataset]

# Reads the user's lineup in each of the given leagues.
LineupReader = Callable[[SleeperClient, User, Sequence[League]], list[LeagueLineup]]

# Loads the past results the chance of a push is taken from, for the season of a day.
PushLoader = Callable[[date], PushChances]

# Opens the odds provider over the cache its answers are kept in. Reading from it can
# cost credits, so only a request the owner made by hand opens one.
OddsFactory = Callable[[Cache], AbstractContextManager[OddsSource]]

# Why a same-game price cannot be checked: the prices it is checked against are not kept.
PRICES_NOT_KEPT = (
    "The prices for this promotion have not been read, or are too old to use. Read prices "
    "first: checking a price reads none and costs no credits."
)

# Why a same-game price was not checked: the parlays listed have changed since the page
# was loaded, so the number typed may be another pair's.
PAIRS_CHANGED = (
    "The same-game parlays listed have changed since the page was loaded. Load the page "
    "again and check the price against the new list."
)
# Why a bet the page recommended is not logged: it is not one the promotions recommend now.
# The owner may have placed it all the same, so each says where it can be logged.
PLAY_CHANGED = (
    "This is no longer a bet the page recommends, so it was not logged: the prices, the "
    "promotion, the games still to start or the past results a push is counted from have "
    "changed since the page was loaded. If you placed it, log it with Add a bet, on the Bets "
    "page. Load the page again to see what is recommended now."
)
# When the promotion has expired or was taken out, so nothing is recommended for it.
PROMOTION_GONE = (
    "This promotion has expired or was taken out of the promotions file, so its bet was not "
    "logged from here. If you placed it, log it with Add a bet, on the Bets page."
)
# When the prices it was worked out from are past the day they are kept.
PLAY_NOT_KEPT = (
    "The prices this bet was worked out from are no longer kept, so it was not logged. If you "
    "placed it, log it with Add a bet, on the Bets page."
)
# Why a bet the Smart bets page listed is not logged: it is not one it lists now.
SMART_BET_CHANGED = (
    "This is no longer a bet the page lists, so it was not logged: the prices, your "
    "Pennsylvania markets list, the games still to start or the past results a push is counted "
    "from have changed since the page was loaded. If you placed it and it is not in your log, "
    "log it with Add a bet, on the Bets page. Load the page again to see what is listed now."
)
# Why a bet whose price was checked is not logged: its game is no longer listed, as some time
# after it has ended, so there is nothing to match the bet to.
CHECKED_GAME_GONE = (
    "The odds provider no longer lists this bet's game, so it was not logged. If you placed it "
    "and it is not in your log, log it with Add a bet, on the Bets page, and pick In my own words "
    "for the game."
)
# What follows when a same-game parlay is not logged because it cannot be checked any more,
# as once its game has started: the owner may have placed it all the same.
IF_PLACED = "If you placed it, log it with Add a bet, on the Bets page."
# When the same bet is in the log for the same promotion, as after a press whose answer was
# lost on the way.
PLAY_LOGGED = (
    "this bet is in your log already, as bet #{id}, so it was not logged again: {bet}. If you "
    "placed it twice, log the second with Add a bet, on the Bets page."
)
# What the Promotions page says while there is no promotions file: its form makes one.
NO_PROMOS_FILE = (
    "There is no promotions file at {path} yet. Add a promotion here, which makes it, or "
    "copy promos.example.toml to promos.toml and enter your own."
)
NOT_WORTH_LOGGING = (
    "This price is not worth taking with the boost, so it is not logged. Check it again, "
    "or log a bet placed anyway under Add a bet on the Bets page."
)
# What the Bets page says while there is no bet log: its Add a bet form makes one. A file
# of bets is imported on the command line alone.
NO_BET_LOG = (
    "There is no bet log at {path} yet. Add a bet here, which makes it, or import a file of "
    "bets with `sportstools bets import`."
)

# What the Trade tab says to an address that names players on one side of a trade only.
# Its form asks for both before it looks.
ONE_SIDED = "A trade needs something on each side. Tick at least one box to give and one to get."

# How long the values the drafts are read against are kept, in seconds. They take a few seconds
# for each league with a draft, and a draft followed as it happens is read twice a minute, so
# only the draft itself is read each time. A trade of players meanwhile shows once they are
# worked out again. A kickoff that changes them comes first (`LeagueDrafts.due`).
DRAFT_VALUES_MAX_AGE = 15 * MINUTE

# How long after the last look at the drafts their values still stand in for new ones that cannot
# be worked out. After a longer time without one, the season or the leagues may be others.
DRAFT_VALUES_KEPT = timedelta(days=1)

# The first season the review offers: Sleeper's fantasy football began in 2017.
FIRST_SEASON = 2017


class EngineError(Exception):
    """A request the engine cannot answer, with the HTTP status that says why."""

    status = 500


class NotConfiguredError(EngineError):
    """The service has not been told whose leagues to read."""

    status = 503


class NotFoundError(EngineError):
    """No such league, no games in the week asked for, or a week that is over."""

    status = 404


class WeekOverError(NotFoundError):
    """A week, or a season, that is over: its review is where to look back at it."""

    def __init__(
        self, message: str, season: int, week: int | None, offseason: Offseason | None = None
    ) -> None:
        super().__init__(message)
        self.season = season
        # None when the whole season is over.
        self.week = week
        # The user's leagues between seasons, for the page that lists them: a dynasty
        # league's values and trades go on.
        self.offseason = offseason


class ForbiddenError(EngineError):
    """A request the service does not take, because it came from outside the web app."""

    status = 403


class CannotError(EngineError):
    """A request that cannot be done as things stand, such as a second backtest at once."""

    status = 409


class BadRequestError(EngineError):
    """A request whose own values cannot be used, such as a price that is not American odds."""

    status = 422


@dataclass(frozen=True)
class LineupsReview:
    """The review of the lineups set in a season, with the seasons and weeks to choose from."""

    report: SeasonReview
    # Every season the user has leagues in, the latest first.
    seasons: list[int]
    # The season's finished weeks, any of which can be reviewed alone.
    finished: list[int]
    # The week reviewed alone, or None for every finished week.
    week: int | None
    # The user's leagues in the season, in Sleeper's order, and the one reviewed: the one
    # asked for, or the first when none is asked for or it is not one of them.
    leagues: list[League]
    league: League
    # Why nothing is reviewed: no finished week, or the week asked for is not finished.
    message: str | None = None


@dataclass(frozen=True)
class RosterReview[R]:
    """The review of a season's draft, trades or waiver moves, with the seasons to choose."""

    # None when no week of the season is finished, which `message` says.
    report: R | None
    season: int
    # Every season the user has leagues in, the latest first.
    seasons: list[int]
    message: str | None = None


@dataclass(frozen=True)
class WeekReport:
    """The start/sit calls for a week, and whose leagues they are."""

    user: User
    report: Report
    weeks: Weeks
    # The alerts on each lineup as it is set, for the overview. None on a league's page.
    alerts: AlertReport | None = None


@dataclass(frozen=True)
class AlertsWeek:
    """What needs fixing in each lineup as it is set."""

    report: AlertReport
    weeks: Weeks


@dataclass(frozen=True)
class DigestWeek:
    """The weekly digest, worked out when its page was opened."""

    season: int
    week: int
    # In the zone the page says it in.
    now: datetime
    # None when no lineup decides anything this week.
    digest: Digest | None


@dataclass(frozen=True)
class WaiverWeek:
    """The waiver targets for a week."""

    report: WaiverReport
    weeks: Weeks


@dataclass(frozen=True)
class MatchupWeek:
    """The chance to win a week's matchup."""

    report: MatchupReport
    weeks: Weeks


@dataclass(frozen=True)
class ValuesWeek:
    """The player values from a week to the end of the season, and in a dynasty league
    after it."""

    report: ValuesReport
    weeks: Weeks


@dataclass(frozen=True)
class DraftsRead:
    """The drafts of the user's leagues that are not over, as last read."""

    report: DraftReport
    # When the drafts were read from Sleeper, in Eastern time.
    read_at: datetime
    # When the values they are read against were worked out, and when they are to be again.
    valued_at: datetime
    due: datetime
    # That the values are old and why, once they could not be worked out again.
    old: str | None = None


@dataclass(frozen=True)
class ExposureWeek:
    """What rides on each game in a week."""

    report: Exposure
    weeks: Weeks


def _game_cost(
    active: Sequence[AnyPromotion], kept: KeptPrices, now: datetime, offered: PaMarkets
) -> tuple[int, int]:
    """What the one-game reads would cost now, in credits, and what each further game costs.

    A boosted price's game and each game a promotion reads player props or alternate
    lines in are read apart, at a credit for each market, unless prices for them are kept
    from the last ten minutes. The games are found in the list of their sport's games,
    which is free to read but is not read here: a page reads nothing unasked. Until that
    list is kept, a boosted price is counted as its one game, and the games the others
    cover cannot be counted, so the second figure is what each of them adds: the most, where two
    sports differ.
    """
    try:
        reads = game_reads(active, kept, now, offered)
    except OddsNotKeptError:
        # A market the sport-wide read brings is not read again, as `game_reads` has it,
        # and a promotion the list has none of the markets of is not read at all, nor is a
        # boosted price without the day of its game.
        covered = promo_markets(active, offered)
        boosted = sum(
            credit_cost(
                sorted(set(promotion.market_keys) - set(covered.get(promotion.sports[0], ()))),
                CONSENSUS_BOOKS,
            )
            for promotion in active
            if isinstance(promotion, BoostedPrice) and boosted_read(promotion, offered)
        )
        props: dict[str, set[str]] = {}
        for promotion in active:
            for sport in promotion.sports:
                props.setdefault(sport, set()).update(
                    set(prop_markets(promotion, sport, offered)) - set(covered.get(sport, ()))
                )
        per_game = max(
            (credit_cost(sorted(markets), CONSENSUS_BOOKS) for markets in props.values()),
            default=0,
        )
        return boosted, per_game
    cost = sum(
        read.cost
        for read in reads
        if not kept.holds_event(
            read.sport, read.event_id, read.markets, CONSENSUS_BOOKS, ODDS_MAX_AGE
        )
    )
    return cost, 0


def sentence(message: str) -> str:
    """An error as the command line words it, with the capital a page starts it with."""
    return message[:1].upper() + message[1:]


def _may_be_on(bet: Bet, games: Sequence[str]) -> bool:
    """Whether a parlay in the log can be the one on these games, its own game first.

    A leg on any other game rules it out. So does having the most legs on another of them: when
    two teams meet twice, two SGP+ of one name are on the same two games the other way round. A
    bet with no leg matched names no game, and may be.
    """
    legs = Counter(leg.event_id for leg in bet.legs)
    if not legs.keys() <= set(games):
        return False
    return len(bet.legs) != bet.leg_count or legs[games[0]] == max(legs.values())


def _decimal(price: str) -> float:
    """A price typed in American odds, in decimal."""
    try:
        return decimal_from_american(float(price))
    except ValueError:
        raise BadRequestError(f"{price!r} is not American odds, such as +250 or -120.") from None


def week_is_over(over: PastWeek, offseason: Offseason | None = None) -> WeekOverError:
    """The refusal of a week that is over. The page links to the review of the week, or of
    the whole season, under it, and to the leagues in `offseason` with more to count."""
    return WeekOverError(sentence(over.reason), over.season, over.week, offseason)


def _same_league(leagues: Sequence[League], league_id: str | None) -> League | None:
    """The league with an id, or the one a league with that id was renewed as: a page of the
    season before may be open or bookmarked still."""
    if league_id is None:
        return None
    return next(
        (
            league
            for league in leagues
            if league_id in (league.league_id, league.previous_league_id)
        ),
        None,
    )


def _renewed_from(
    client: SleeperClient, user: User, leagues: Sequence[League], season: int, league_id: str
) -> list[League]:
    """The dynasty league of `season` that the league with an id was renewed from, for a page
    that shows a renewed league in its place. Only a dynasty league is shown so, and the next
    season's leagues are read only when there is one."""
    dynasty = [league for league in leagues if is_dynasty(league)]
    if not dynasty:
        return []
    following = client.leagues(user.user_id, str(season + 1))
    start = {league.previous_league_id for league in following if league.league_id == league_id}
    return [league for league in dynasty if league.league_id in start]


def _without_path(why: str | None, path: Path) -> str | None:
    """Why a file could not be read, without where it is on the server."""
    return None if why is None else why.replace(f" at {path}", "")


def _smart_choices(sport: str) -> SmartBetChoices:
    """What the Smart bets page looks through for a sport: what the command does with its
    defaults, and no player props. A sport the page does not read is refused."""
    if sport not in PAGE_SPORTS:
        *names, last = (sport_name(each) for each in PAGE_SPORTS)
        raise NotFoundError(
            f"The Smart bets page does not read that sport. It reads {', '.join(names)} and "
            f"{last}. `sportstools smart-bets --sport` reads any other."
        )
    return SmartBetChoices(sport)


class Engine:
    """Answers the web service's questions, one request at a time."""

    def __init__(  # noqa: PLR0913 - every argument but the settings is a named stand-in for tests
        self,
        settings: Settings,
        *,
        clients: ClientFactory | None = None,
        datasets: DatasetLoader | None = None,
        schedules: ReadSchedule | None = None,
        clock: Callable[[], datetime] = current_time,
        prices: Cache | None = None,
        odds: OddsFactory | None = None,
        pushes: PushLoader | None = None,
        past: Callable[[int], PastSeasons] | None = None,
    ) -> None:
        """Every argument but `settings` is for tests, which read no outside service."""
        self.settings = settings
        self._clients = clients or self._open_client
        self._datasets = datasets or self._load_dataset
        self._schedules = schedules or self._load_schedule
        self._pushes = pushes or self._load_pushes
        # The last past results read, for logging a bet the page showed when they can no
        # longer be read: see `_pushes_shown`.
        self._last_pushes: PushChances | None = None
        self._past = past or self._load_past
        self._clock = clock
        # Where the odds provider's answers are kept: the cache the command line shares.
        self._prices: Cache = prices if prices is not None else FileCache(settings.cache_dir)
        self._odds = odds or self._open_odds
        # One read of prices at a time, so two presses cannot both pay for the same ones.
        self._reading = threading.Lock()
        self._backtesting = threading.Lock()
        self._logging = threading.Lock()
        # The forms that logged a bet, each found and kept while `_logging` is held.
        self._forms = LoggedForms(open_store(settings))
        # One change to the promotions file at a time, so two cannot each write the file over
        # the other's change. A read waits for its turn too: on Windows a file that is open
        # cannot be replaced, so the change would fail.
        self._promo_file = threading.Lock()
        # The last backtest run here, when the store could not keep it.
        self._unsaved_run: BacktestRun | None = None
        self._limiter = RateLimiter(MAX_CALLS_PER_MINUTE, MINUTE)
        # The engine's caches are plain dictionaries, so requests take turns.
        self._lock = threading.Lock()
        # Each season's projector, with the time its data is due to be read again.
        self._projectors: dict[int, tuple[datetime, Projector]] = {}
        # The drafts as last read, with the values they are read against. Kept only while one is
        # followed, since Sleeper's whole player list is kept with them.
        self._drafts: DraftsRead | None = None

    def overview(self, week: int | None = None, *, refresh: bool = False) -> WeekReport:
        """The start/sit calls for every league the user is in, and the alerts on each.

        Between seasons it names the dynasty leagues with no week to look at too, whose
        values and trades go on, in the refusal while no league has one.
        """
        with self._week(week, refresh, later=True) as (context, lineups, weeks):
            alerts = lineup_alerts(context.client, context.user, context.game_week(), lineups)
            return WeekReport(context.user, start_sit(context, lineups, WEB_APP), weeks, alerts)

    def alerts(self, week: int | None = None, *, refresh: bool = False) -> AlertsWeek:
        """What needs fixing in every league's lineup as it is set.

        The alerts need no projections, but the schedule is read with the data behind them,
        so the first page of a season waits for that as the others do.
        """
        with self._week(week, refresh) as (context, lineups, weeks):
            report = lineup_alerts(context.client, context.user, context.game_week(), lineups)
            return AlertsWeek(report, weeks)

    def digest(self, *, refresh: bool = False) -> DigestWeek:
        """The weekly digest, whole, which a tap on its notification opens.

        It is built as the notification is, by `week_digest`, from the lineups as they are
        now, so there is only this week's. Its reports are built one after another, as each
        is for its own page, and share one reading of the week.
        """
        with self._week(None, refresh) as (context, lineups, _weeks):
            built = week_digest(context, lineups)
            return DigestWeek(context.season, context.week, context.now, built)

    def lineup(
        self, league_id: str, week: int | None = None, *, refresh: bool = False
    ) -> WeekReport:
        """The start/sit calls for one league."""
        with self._week(week, refresh, league_id) as (context, lineups, weeks):
            return WeekReport(context.user, start_sit(context, lineups, WEB_APP), weeks)

    def waivers(
        self, league_id: str, week: int | None = None, *, refresh: bool = False
    ) -> WaiverWeek:
        """The waiver targets for one league.

        Between seasons a dynasty league with no week to look at goes on, as `waivers` does:
        once its championship is over it says that moves wait for the renewed league, and the
        renewed league lists stashes for the seasons to come. A league renewed in the last
        weeks of the season before is shown at its own address and at the one before.
        """
        with self._week(week, refresh, league_id, later=True, renewals=True) as (
            context,
            lineups,
            weeks,
        ):
            return WaiverWeek(waiver_targets(context, lineups, WEB_APP), weeks)

    def matchup(
        self, league_id: str, week: int | None = None, *, refresh: bool = False
    ) -> MatchupWeek:
        """The chance to win one league's matchup."""
        with self._week(week, refresh, league_id) as (context, lineups, weeks):
            return MatchupWeek(matchup_chances(context, lineups), weeks)

    def playoffs(self, league_id: str, *, refresh: bool = False) -> PlayoffsReport:
        """The chance to win one league's title, from the week it is now.

        As with `sportstools playoffs`, there is no other week to look from.
        """
        with self._week(None, refresh, league_id) as (context, lineups, _weeks):
            return title_chances(context, lineups)

    def trade(
        self,
        league_id: str,
        week: int | None = None,
        give: Sequence[str] = (),
        get: Sequence[str] = (),
        *,
        refresh: bool = False,
    ) -> TradeOffer:
        """The teams of one league to trade with, and what the trade asked about does for
        both teams in it, as `sportstools trade` says. `give` and `get` name the players by
        Sleeper id and the rookie picks by their own. A trade that cannot be looked at is not
        an error: the page keeps its rosters to pick from, and says why."""
        with self._week(week, refresh, league_id, later=True) as (context, lineups, weeks):
            entry = lineups[0]
            teams = trade_teams(context, entry)
            current = weeks.current if context.shown is not None else None
            offer = TradeOffer(teams, context.shown, weeks.choices, current, give, get)
            if (not give and not get) or teams.over is not None:
                return offer
            if not give or not get:
                return replace(offer, refused=ONE_SIDED)
            try:
                return replace(offer, report=team_trade(context, entry, give, get))
            except TradeError as error:
                return replace(offer, refused=str(error))

    def values(
        self,
        league_id: str,
        week: int | None = None,
        top: int = DEFAULT_TOP,
        *,
        refresh: bool = False,
    ) -> ValuesWeek:
        """The player values of one league, with its `top` most valuable players, as
        `sportstools values` lists them. They count every season each player is projected
        to play, as the command does without `--seasons`."""
        with self._week(week, refresh, league_id, later=True) as (context, lineups, weeks):
            return ValuesWeek(player_values(context, lineups, top), weeks)

    def draft(self, top: int = DRAFT_TOP, *, refresh: bool = False) -> DraftsRead:
        """Every league's drafts that are not over, each with the `top` best players still
        there, as `sportstools draft` shows them.

        Each draft is read from Sleeper every time, as `draft --watch` reads it. The values
        behind it are worked out again only when `refresh` asks for it, once they are
        `DRAFT_VALUES_MAX_AGE` old, or once a game has kicked off that changes them.
        """
        username = self._username()
        with self._lock, self._clients(refresh) as client:
            kept = self._drafts
            if refresh or kept is None or self._clock() >= kept.due:
                # Dropped first, so none are left of a season that turns out to be over, and kept
                # before the drafts are read, so that when these cannot be, the next read does
                # not wait for the values again.
                self._drafts = None
                self._drafts = kept = self._draft_values(client, username, top, kept)
            report = read_again(client, replace(kept.report, top=top))
            found = replace(kept, report=report, read_at=self._now())
            self._drafts = found if report.following else None
            return found

    def _draft_values(
        self, client: SleeperClient, username: str, top: int, kept: DraftsRead | None
    ) -> DraftsRead:
        """The drafts to follow, with values worked out now to read them against. When what the
        values need cannot be read, these are those `kept`, with why, until the next try."""
        try:
            report = draft_values(self._draft_parts(client, username), top)
        except (SleeperError, NflverseError) as error:
            if kept is None or self._clock() >= kept.read_at + DRAFT_VALUES_KEPT:
                raise
            due = self._clock() + VALUES_RETRY
            return replace(kept, due=due, old=old_values(error, kept.valued_at))
        kickoffs = [league.due for league in report.leagues if league.due is not None]
        due = min([self._clock() + timedelta(seconds=DRAFT_VALUES_MAX_AGE), *kickoffs])
        now = self._now()
        return DraftsRead(report, now, now, due)

    def _draft_parts(
        self, client: SleeperClient, username: str
    ) -> list[tuple[Week, list[LeagueLineup]]]:
        """The leagues to look for drafts in, with the week their values count from.

        They are this season's, but between seasons, as `sportstools draft` has it: those of
        the next season once it has a week 1, then a dynasty league not renewed for it, whose
        values count the seasons to come, with the other leagues of the season that is over
        while the next one has no week to look at.
        """
        now = week_now(client.state(), self._schedules)
        parts: list[tuple[Week, list[LeagueLineup]]] = []
        found = None
        if between(now):
            user = client.user(username)
            found = offseason(client, user, now)
            if found.kept:
                leagues = [*found.kept, *found.over]
                over = self._after(client, user, leagues, found.season, lineups=draft_lineups)
                parts.append(over[:2])
        if found is None or not found.kept or found.ahead:
            week = self._at_week(client, now, None, None, None, lineups=draft_lineups)
            parts.insert(0, week[:2])
        return parts

    def exposure(self, week: int | None = None, *, refresh: bool = False) -> ExposureWeek:
        """What rides on each game across every league, and on the open bets."""
        with self._week(week, refresh) as (context, lineups, weeks):
            log = read_log(self.settings.bets_file, missing_ok=True)
            return ExposureWeek(exposure(context, lineups, log), weeks)

    def review(
        self,
        season: int | None = None,
        week: int | None = None,
        league_id: str | None = None,
        *,
        refresh: bool = False,
    ) -> LineupsReview:
        """The review of the lineups the user set in one league of a season.

        It is what `sportstools review` prints for that league, for the season asked for or
        the current one. Only the league reviewed is read: the season's first one, unless
        `league_id` names another of the user's leagues in it. Its weeks to choose from end
        with its last week, after which none counts: in a league Sleeper lists as complete,
        the week its matchups show it ended in, where they show one.
        """
        username = self._username()
        with self._lock, self._clients(refresh) as client:
            user, seasons, year = self._review_season(client, username, season)
            # The season has leagues of the user's, or `_review_season` would have refused it.
            leagues = client.leagues(user.user_id, str(year))
            league = next((found for found in leagues if found.league_id == league_id), leagues[0])
            source = self.settings.projection_source
            past = past_weeks(self._projector(year).dataset, year, source, week)
            past = past.ended(client, [league])
            own = past.of(league)
            empty = SeasonReview(year, own.weeks, source, [])
            finished = list(own.finished)
            if not past.finished:
                message = sentence(review_report.nothing_finished(past))
                return LineupsReview(empty, seasons, finished, week, leagues, league, message)
            if week is not None and not past.weeks:
                message = sentence(review_report.not_finished(past, week))
                return LineupsReview(empty, seasons, finished, week, leagues, league, message)
            if week is not None and not own.weeks:
                message = after_last(week, past.last(league))
                return LineupsReview(empty, seasons, finished, week, leagues, league, message)
            lineups = fetch_lineups(client, user, [league])
            return LineupsReview(
                review_season(client, user, lineups, past), seasons, finished, week, leagues, league
            )

    def review_draft(
        self, season: int | None = None, *, refresh: bool = False
    ) -> RosterReview[DraftsReview]:
        """The review of the picks the user's teams made in a season's drafts.

        It is what `sportstools review draft` prints, for the season asked for or the
        latest one with leagues.
        """

        def grade(
            client: SleeperClient, user: User, lineups: list[LeagueLineup], past: Past
        ) -> DraftsReview:
            rookies = rookie_years(client, past.season)
            results = Results(past.dataset, past.season, past.finished, rookies)
            today = self._worths(client, user, lineups, past.season)
            return review_drafts(client, user, lineups, results, today)

        return self._review_roster(season, refresh, grade)

    def review_trades(
        self, season: int | None = None, *, refresh: bool = False
    ) -> RosterReview[TradesReview]:
        """The review of the trades the user's teams made in a season, as `review trades`."""

        def grade(
            client: SleeperClient, user: User, lineups: list[LeagueLineup], past: Past
        ) -> TradesReview:
            results = Results(past.dataset, past.season, past.finished)
            today = self._worths(client, user, lineups, past.season)
            return review_trades(client, user, lineups, results, today)

        return self._review_roster(season, refresh, grade)

    def review_waivers(
        self, season: int | None = None, *, refresh: bool = False
    ) -> RosterReview[WaiversReview]:
        """The review of the players the user's teams picked up and dropped, as `review waivers`."""

        def grade(
            client: SleeperClient, user: User, lineups: list[LeagueLineup], past: Past
        ) -> WaiversReview:
            results = Results(past.dataset, past.season, past.finished)
            return review_waivers(client, user, lineups, results)

        return self._review_roster(season, refresh, grade)

    def _review_roster[R](
        self,
        season: int | None,
        refresh: bool,
        grade: Callable[[SleeperClient, User, list[LeagueLineup], Past], R],
    ) -> RosterReview[R]:
        """A review of a season's draft, trades or waiver moves, graded by `grade`."""
        username = self._username()
        with self._lock, self._clients(refresh) as client:
            user, seasons, year = self._review_season(client, username, season)
            source = self.settings.projection_source
            past = past_weeks(self._projector(year).dataset, year, source)
            if not past.finished:
                message = sentence(review_report.nothing_finished(past))
                return RosterReview(None, year, seasons, message)
            lineups = fetch_lineups(client, user, client.leagues(user.user_id, str(year)))
            return RosterReview(grade(client, user, lineups, past), year, seasons)

    def _worths(
        self, client: SleeperClient, user: User, lineups: Sequence[LeagueLineup], season: int
    ) -> LeagueWorths:
        """What each league's players and picks are worth today, for a review of `season`, or
        why they have no worth today: only the season under way has one, or the one just over
        until the next begins."""
        try:
            now = week_now(client.state(), self._schedules)
        except NflverseError:
            return dict.fromkeys((entry.league.league_id for entry in lineups), NO_CALENDAR)
        found = review_week(now, season)
        if isinstance(found, str):
            return dict.fromkeys((entry.league.league_id for entry in lineups), found)
        context = replace(self._context(client, user, season, found.week), over=found.over)
        return review_worths(context, lineups)

    def _review_season(
        self, client: SleeperClient, username: str, season: int | None
    ) -> tuple[User, list[int], int]:
        """The user, every season with leagues of theirs, latest first, and the one to review.

        Until the user joins a league of the new season, the latest one with leagues is the
        one reviewed when none is asked for.
        """
        user = client.user(username)
        current = int(client.state().current_league_season)
        seasons = [
            year
            for year in range(current, FIRST_SEASON - 1, -1)
            if client.leagues(user.user_id, str(year))
        ]
        year = season or (seasons[0] if seasons else current)
        if year not in seasons:
            raise NotFoundError(f"{user.name} has no NFL leagues in {year}.")
        return user, seasons, year

    def promos(self) -> reports.PromosPage:
        """The best use of each active promotion, from the prices already kept.

        It reads no prices. Without kept ones it shows the promotions as they were entered.
        Those whose time has passed are left out and named, and the file stays as it is.
        """
        return self._promos_page(self._promotions())

    def _promos_page(
        self,
        entered: Sequence[AnyPromotion] | str,
        spent: Spent | None = None,
        *,
        prune: bool = False,
    ) -> reports.PromosPage:
        """The page for the promotions `entered`. With `prune`, those whose time has passed
        are taken out of the file too."""
        now = self._now()
        if isinstance(entered, str):
            return reports.promos_missing(entered, now)
        active, expired = split_promotions(entered, now)
        kept = KeptPrices(self._prices)
        # A rules file or a bet log that cannot be read is an error, as on the smart bets,
        # and so is a markets list that cannot be.
        rules = rules_standing(self.settings, now)
        offered = self._offered() if active else PaMarkets(frozenset())
        players = self._players() if pairs_props(active, offered) else None
        try:
            report = promo_report(
                active,
                expired,
                kept,
                now,
                offered,
                rules,
                players,
                pushes=self._lazy_pushes(now),
            )
        except OddsNotKeptError:
            report = None
        cost = sum(
            credit_cost(markets, CONSENSUS_BOOKS)
            for sport, markets in promo_markets(active, offered).items()
            if not kept.holds(sport, markets, CONSENSUS_BOOKS, ODDS_MAX_AGE)
        )
        one_game, per_game = _game_cost(active, kept, now, offered)
        cost += one_game
        state = self._price_state(
            kept, cost, needed=bool(active), read=report is not None, per_game=per_game
        )
        removed: Sequence[AnyPromotion] = ()
        if prune and expired:
            # Done last, so that none is taken out unless the page is there to name it.
            with self._promo_file:
                pruned = prune_promotions(self.settings.promos_file, now)
            removed = pruned.removed
            _, expired = split_promotions(pruned.promotions, now)
        if report is None:
            return reports.promos_unread(active, expired, now, state, removed)
        report = replace(report, expired=expired, removed=removed, spent=spent)
        return reports.promos_page(report, state, self._logged_bets())

    def _logged_bets(self) -> LoggedBets:
        """The bets in the log, to say which of those a page lists are in it, or why it or its
        history could not be read, which stops no list: the page says so, without where the
        files are on the server."""
        path = self.settings.bets_file
        log = logged_bets(path)
        return replace(
            log,
            error=_without_path(log.error, path),
            history_error=_without_path(log.history_error, history_path(path)),
        )

    def read_promo_prices(self) -> reports.PromosPage:
        """Read the prices the active promotions need, then answer as `promos` does.

        This is the one way the promotions page spends credits. Prices under ten minutes
        old are reused at no cost, as on the command line. Once they are read, the promotions
        whose time has passed are taken out of the file and named. A read that fails leaves
        the file as it is.
        """
        entered = self._promotions()
        spent = None
        if not isinstance(entered, str):
            now = self._now()
            active, _ = split_promotions(entered, now)
            if active:
                offered = self._offered()
                with self._reading, self._odds(self._prices) as source:
                    metered = MeteredSource(source)
                    read_promo_prices(active, metered, now, offered)
                    spent = metered.spent
        # The page says what the read just made used, as the command line does.
        return self._promos_page(entered, spent, prune=True)

    def _players(self) -> Players | None:
        """Each player's team, for a parlay boost's same-game props, from Sleeper's player
        list, which is kept for a day. None when Sleeper cannot give it."""
        with self._lock, self._clients(False) as client:
            return players_from(client)

    def _check_same_game(
        self, promotion: str, number: int, price: float, pair: str | None, games: list[str] | None
    ) -> tuple[ParlayBoost, SameGameCheck, datetime, Standing | None]:
        """The check of `price`, in decimal odds, for same-game parlay `number` of
        `promotion`, the promotion it is for, when it was made, and where the bankroll
        stood then.

        It is refused when that parlay is no longer the one the page named: when it has
        another name than `pair`, or is on other games than `games`, since two can share a
        name, as when two teams meet twice. Either is None when the page did not give it.
        """
        entered = self._promotions()
        if isinstance(entered, str):
            raise CannotError(entered)
        now = self._now()
        active, _ = split_promotions(entered, now)
        chosen = named(active, promotion)
        rules = rules_standing(self.settings, now)
        offered = self._offered()
        players = self._players() if pairs_props(chosen, offered) else None
        try:
            # The prices are the ones the page read for every promotion, so the parlays are
            # the ones it lists, whatever markets this promotion names itself.
            report = promo_report(
                chosen,
                [],
                KeptPrices(self._prices),
                now,
                offered,
                rules,
                players,
                read_for=active,
                pushes=self._lazy_pushes(now),
            )
        except OddsNotKeptError:
            raise CannotError(PRICES_NOT_KEPT) from None
        boost, checked = check_same_game(report, number, price)
        renamed = pair is not None and pair != pair_name(checked.parlay)
        if renamed or (games is not None and games != checked.parlay.event_ids):
            raise CannotError(PAIRS_CHANGED)
        return boost, checked, now, rules

    def check_same_game(
        self,
        promotion: str,
        number: int,
        price: str,
        pair: str | None = None,
        games: list[str] | None = None,
    ) -> reports.SameGameCheckOut:
        """What `price`, typed in American odds, is worth for same-game parlay `number` of
        `promotion`, as `promos --same-game` says on the command line.

        It reads no prices: it checks against the prices the page shows, so a check costs no
        credits. With `pair` and `games`, the parlay must still be the one the page named, on
        the same games.
        """
        boost, checked, now, rules = self._check_same_game(
            promotion, number, _decimal(price), pair, games
        )
        return reports.same_game_check(checked, boost, now, self._logged_bets(), rules)

    def log_same_game(self, placed: reports.SameGameLogIn) -> reports.BetChangedOut:
        """Log a same-game parlay the page lists, as the owner placed it by hand, as the `bets
        add` command the check prints would, with its legs matched to their game as well.

        The odds given are checked again first, against the prices the page shows, so only a
        price worth taking is logged, at the stake given. One in the log already is not
        logged again. It reads no prices, and like everything here it cannot place a bet.
        """
        price = _decimal(f"{placed.odds:+g}")
        try:
            boost, checked, now, _ = self._check_same_game(
                placed.promotion, placed.number, price, placed.pair, placed.games
            )
        except (CannotError, PromoFileError) as error:
            why = sentence(str(error)).removesuffix(".")
            raise self._parlay_not_logged(placed, f"{why}. {IF_PLACED}") from None
        if not checked.worth_taking:
            raise self._parlay_not_logged(placed, NOT_WORTH_LOGGING)
        bet = {
            "placed": now.replace(microsecond=0),
            **log_values(checked, boost),
            "odds": placed.odds,
            "stake": placed.stake,
        }
        play = same_game_play(boost, checked)
        text = self._log_once(bet, now, play.namesakes)
        return reports.play_logged(text, play.outside_limits(placed.odds, placed.stake))

    def _parlay_not_logged(self, placed: reports.SameGameLogIn, why: str) -> CannotError:
        """The refusal of a same-game parlay that cannot be logged from the page: that it is an
        open bet in the log already, or else `why`, and that it may be there when the log could
        not be read.

        It may not be listed any more, so it is known by its name on the page and its
        promotion's. Without this, a page left open from before it was logged would say to
        add it to the log by hand, a second time. One on other games than its `games` is
        another of the same name, as when two teams meet twice.
        """
        wanted = (same_game_note(placed.promotion), placed.pair)
        log = self._logged_bets()
        for bet in log.bets:
            here = placed.games is None or _may_be_on(bet, placed.games)
            if bet.is_open and here and (bet.notes, bet.selection) == wanted:
                return CannotError(sentence(PLAY_LOGGED.format(id=bet.id, bet=pick(bet))))
        if log.error is None:
            return CannotError(why)
        return CannotError(f"{why} {log_unread(reports.MAY_BE_LOGGED, log.error)}")

    def _log_once(self, bet: Mapping[str, object], now: datetime, namesakes: Namesakes) -> str:
        """Add a bet from the Promotions, the Smart bets or the Check a price page to the log,
        unless it is there already, and say what was logged. `namesakes` is what its game's
        prices tell of its player's name."""
        # One bet is added at a time, so two presses cannot log one bet twice.
        with self._logging:
            return add_bet(
                self.settings.bets_file,
                bet,
                self.settings,
                now,
                fields=reports.PLAY_FORM,
                once=PLAY_LOGGED,
                namesakes=namesakes,
            ).text

    def log_play(self, placed: reports.PlayLogIn) -> reports.BetChangedOut:
        """Log a bet the page recommends for a promotion, its play or its hedge, as the owner
        placed it by hand: on its game, with the promotion's boost, its cap or its bonus-bet
        mark, at the odds and the stake the app gave.

        The promotion's bets are worked out again from the prices the page shows, and only
        one still recommended is logged. One that loses money on average is logged too, since
        the log holds every bet placed. A bet in the log already is not logged again. It
        reads no prices, and like everything here it cannot place a bet.
        """
        now = self._now()
        play = self._recommended_play(placed.promotion, placed.version, now)
        return self._log_listed(play, placed, now)

    def _log_listed(
        self, play: Play, placed: reports.ListedIn, now: datetime
    ) -> reports.BetChangedOut:
        """Log a bet a page lists, at the odds and the stake the owner gives."""
        bet = {
            "placed": now.replace(microsecond=0),
            **play.logged_as(),
            "odds": placed.odds,
            "stake": placed.stake,
        }
        text = self._log_once(bet, now, play.namesakes)
        return reports.play_logged(text, play.outside_limits(placed.odds, placed.stake))

    def _recommended_play(self, promotion: str, version: str, now: datetime) -> Play:
        """The bet with this version among those now recommended for the promotion with this
        name, from the prices kept.

        One the page showed is found as well when nothing has changed since but whether
        nflverse's results can be read: see `_pushes_shown`.
        """
        entered = self._promotions()
        if isinstance(entered, str):
            raise CannotError(PROMOTION_GONE)
        active, _ = split_promotions(entered, now)
        chosen = [each for each in active if each.name == promotion]
        if not chosen:
            raise CannotError(PROMOTION_GONE)
        offered = self._offered()
        for pushes in self._pushes_shown(now):
            try:
                # Worked out from the prices the page read for every promotion, as a same-game
                # price is checked. No player's team is needed: that is for same-game parlays.
                # The chance of a push is, or the bet found could be another than the page shows.
                report = promo_report(
                    chosen,
                    [],
                    KeptPrices(self._prices),
                    now,
                    offered,
                    read_for=active,
                    pushes=pushes,
                )
            except OddsNotKeptError:
                raise CannotError(PLAY_NOT_KEPT) from None
            for recommendation in report.recommendations:
                for play in plays(recommendation):
                    if play.version == version:
                        return play
        raise CannotError(PLAY_CHANGED)

    def _pushes_shown(self, now: datetime) -> Iterator[LazyPushes | None]:
        """The chances of a push that the page's bets may have been picked with: those that can
        be read now and, once a report was made with them and has not the bet, the others.

        nflverse can fail or be read again between the page and the press. A page made while it
        could be read counted a push by the last results read, and one made while it could not
        counted none.
        """
        pushes = self._lazy_pushes(now)
        yield pushes
        last = self._last_pushes
        if pushes.error is not None and last is not None:
            yield LazyPushes(lambda: last)
        if pushes.counted:
            yield None

    def _promotions(self) -> list[AnyPromotion] | str:
        """The promotions entered, or what to say when there is no file of them yet.

        The file is only read, so those whose time has passed are among them, for the caller
        to leave out.
        """
        path = self.settings.promos_file
        try:
            with self._promo_file:
                return load_promotions(path)
        except PromoFileError:
            if path.exists():
                raise
            # No promotion has been entered, which is where everyone starts and not a failure.
            return NO_PROMOS_FILE.format(path=path)

    def add_promotion(self, settings: Mapping[str, object]) -> reports.PromoChangedOut:
        """Add a promotion typed in on the page to the end of the promotions file, which is
        made if there is none yet, and say what was added, as the page will list it. Those
        whose time has passed are taken out of the file, and named.

        `settings` are named as the file names them. A refusal of one names the Add a
        promotion form's boxes where the file's checks name its settings.
        """
        now = self._now()
        try:
            with self._promo_file:
                text = add_promotion(self.settings.promos_file, settings, now)
        except PromoEntryError as error:
            raise BadRequestError(sentence(promo_form.cannot_add(error.issues, settings))) from None
        return reports.promo_changed(text)

    def remove_promotion(self, name: str) -> reports.PromoChangedOut:
        """Take the promotion with this name out of the promotions file, as when it has been
        used, and say which it was. Those whose time has passed go with it, and are named.
        Every other line of the file stays as it was."""
        now = self._now()
        with self._promo_file:
            text = remove_promotion(self.settings.promos_file, name, now)
        return reports.promo_changed(text)

    def smart_bets(self, sport: str = NFL) -> reports.SmartBetsPage:
        """The bets that beat the fair price in a sport, from the prices already kept for it. It
        reads none."""
        choices = _smart_choices(sport)
        now = self._now()
        # Read before the rules read it again, so a bet said to be in it is always counted there.
        log = self._logged_bets()
        plan = stake_plan(self.settings, now, log.bets)
        offered = self._offered()
        sports = page_sports(offered, sport)
        markets = smart_bet_markets(choices, offered)
        kept = KeptPrices(self._prices)
        try:
            report = smart_bet_report(
                choices,
                plan,
                kept,
                now,
                offered,
                pushes=self._lazy_pushes(now),
                in_log=lambda bet: smart_bet_in(log, bet, now),
                log_error=log.error,
            )
        except OddsNotKeptError:
            report = None
        fresh = not markets or kept.holds(choices.sport, markets, CONSENSUS_BOOKS, ODDS_MAX_AGE)
        cost = 0 if fresh else credit_cost(markets, CONSENSUS_BOOKS)
        state = replace(
            self._price_state(kept, cost, needed=bool(markets), read=report is not None),
            nothing=reports.NO_MARKET_TO_READ,
        )
        if report is None:
            return reports.smart_bets_unread(now, state, sport, sports, markets)
        report = replace(report, history_error=history_missed(log, report.bets, now))
        return reports.smart_bets_page(report, state, sports, log.known)

    def read_smart_bet_prices(self, sport: str = NFL) -> reports.SmartBetsPage:
        """Read the prices the smart bets look through for one sport, then answer as
        `smart_bets` does.

        This is the one way the smart bets page spends credits, and no other sport's prices are
        read.
        """
        choices = _smart_choices(sport)
        markets = smart_bet_markets(choices, self._offered())
        if markets:
            with self._reading, self._odds(self._prices) as source:
                source.odds(choices.sport, markets, CONSENSUS_BOOKS)
        return self.smart_bets(sport)

    def log_smart_bet(self, placed: reports.SmartBetLogIn) -> reports.BetChangedOut:
        """Log a bet the Smart bets page lists, as the owner placed it by hand: on its game, at
        the odds and the stake the app gave.

        The sport's list is worked out again from the prices the page shows, and only a bet
        still on it is logged, and not one in the log already. It reads no prices, and like
        everything here it cannot place a bet.
        """
        now = self._now()
        return self._log_listed(self._listed_bet(placed.sport, placed.version, now), placed, now)

    def _listed_bet(self, sport: str, version: str, now: datetime) -> Play:
        """The bet with this version among those the smart bets now list for a sport, from the
        prices kept. One the page showed is found as `_recommended_play` finds one."""
        choices = _smart_choices(sport)
        offered = self._offered()
        for pushes in self._pushes_shown(now):
            try:
                # The owner gives the stake, and no stake is in the version, so none is set.
                report = smart_bet_report(
                    choices, StakePlan(), KeptPrices(self._prices), now, offered, pushes=pushes
                )
            except OddsNotKeptError:
                raise CannotError(PLAY_NOT_KEPT) from None
            for bet in report.bets:
                play = smart_play(bet)
                if play.version == version:
                    return play
        raise CannotError(SMART_BET_CHANGED)

    def price_form(self) -> price_check.CheckPricePage:
        """The form that checks a price typed in, with what a check can cost in each market. It
        reads no prices, and lists no games."""
        return price_check.check_price_page(
            self._offered(),
            self._now(),
            key_set=bool(self.settings.odds_api_key),
            usage=KeptPrices(self._prices).usage(),
        )

    def check_price(self, typed: price_check.PriceIn) -> price_check.PriceCheckOut:
        """Judge a price typed in against the other books' prices, as `sportstools bets check`
        does, in the same words, with what the form that logs the bet starts from.

        This is the one way the Check a price page spends credits: at most 2, and none for
        something typed in that cannot be checked, as listing the games is free.
        """
        now = self._now()
        # Read before the rules read it again, so a bet said to be in it is always counted there.
        log = self._logged_bets()
        plan = stake_plan(self.settings, now, log.bets)
        offered = self._offered()
        with self._reading, self._odds(self._prices) as source:
            bet = typed_bet(typed.typed(), price_check.FORM, source.events, now)
            metered = MeteredSource(source)
            check = check_typed(
                bet,
                plan,
                metered,
                now,
                offered,
                kept=KeptPrices(self._prices),
                pushes=self._lazy_pushes(now),
                log=log.bets,
                in_log=lambda found: smart_bet_in(log, found, now),
            )
        judged = [] if check.judged.bet is None else [check.judged.bet]
        check = replace(
            check,
            spent=metered.spent,
            log_error=log.error,
            history_error=history_missed(log, judged, now),
        )
        return price_check.price_check_out(check, log.known)

    def log_checked(self, placed: price_check.PriceLogIn) -> reports.BetChangedOut:
        """Log a bet whose price was checked, as the owner placed it by hand: on its game, at
        the odds and the stake the app gave.

        The bet comes back as the check named it, and its game is found by its id in the list
        of games, which is free. So it can be logged long after its prices are kept. Once the
        game has started it is logged as placed when it was checked. A bet in the log already is
        not logged again. It reads no prices, and like everything here it cannot place a bet.
        """
        now = self._now()
        bet = placed.bet
        with self._odds(self._prices) as source:
            games = source.events(bet.sport)
        game = next((each for each in games if each.event_id == bet.event_id), None)
        if game is None:
            raise self._checked_not_logged(bet)
        when = bet.placed(game, now)
        values = {"placed": when, **bet.on(game), "odds": placed.odds, "stake": placed.stake}
        text = self._log_once(values, now, bet.told_apart)
        late = price_check.logged_late(when) if game.started(now) else None
        return reports.play_logged(text, late)

    def _checked_not_logged(self, bet: price_check.CheckedBet) -> CannotError:
        """The refusal of a checked bet whose game is no longer listed: that it is in the log
        already, or else why it was not logged, and that it may be there when the log could not
        be read. Without this, a form sent again after its answer was lost would say to add the
        bet by hand, a second time."""
        log = self._logged_bets()
        # Any odds and stake will do: the log knows a bet whatever they were.
        wanted = {"placed": bet.checked, **bet.on(None), "odds": 100, "stake": 1.0}
        known = logged_already(log.known, wanted, bet.told_apart)
        if known is not None:
            return CannotError(sentence(PLAY_LOGGED.format(id=known.id, bet=pick(known))))
        if log.error is None:
            return CannotError(CHECKED_GAME_GONE)
        return CannotError(f"{CHECKED_GAME_GONE} {log_unread('it may be in it', log.error)}")

    def _offered(self) -> PaMarkets:
        """The Pennsylvania markets list, read again each time so an edit shows at once."""
        return load_pa_markets(self.settings.markets_file)

    def bets(self) -> reports.BetsPage:
        """The bet log: its return, its closing-line value, where the closing prices due
        stand and every bet. It reads no prices."""
        now = self._now()
        path = self.settings.bets_file
        try:
            bets = read_log(path)
        except BetLogError:
            if path.exists():
                raise
            # There is no log yet, which is where every log starts and not a failure.
            return reports.bets_page([], now, notice=NO_BET_LOG.format(path=path))
        return reports.bets_page(bets, now, self._closing(bets, now))

    def _closing(self, bets: Sequence[Bet], now: datetime) -> reports.ClosingOut | None:
        """What a read of the closing prices due would read now, and what it would cost,
        from the prices kept: those from the last ten minutes are reused at no cost."""
        found = closing_due(bets, now)
        kept = KeptPrices(self._prices)
        credits = sum(
            credit_cost(markets, CONSENSUS_BOOKS)
            for sport, markets in featured_markets(found.featured).items()
            if not kept.holds(sport, markets, CONSENSUS_BOOKS, ODDS_MAX_AGE)
        )
        prop_credits = sum(
            credit_cost(read.markets, CONSENSUS_BOOKS)
            for read in found.reads
            if not kept.holds_event(
                read.sport, read.event_id, read.markets, CONSENSUS_BOOKS, ODDS_MAX_AGE
            )
        )
        return reports.closing_out(
            found,
            now,
            credits=credits,
            prop_credits=prop_credits,
            key_set=bool(self.settings.odds_api_key),
            usage=kept.usage(),
        )

    def read_closes(self, props: bool) -> reports.BetChangedOut:
        """Read the closing prices of the open bets about to kick off, and keep them in the
        log, as `sportstools bets close` does, or `bets close --props` with `props`.

        This is the one way the Bets page spends credits. Prices under ten minutes old are
        reused at no cost, as on the command line. The log is held while the prices are
        read, so a bet changed from the page meanwhile is not written over.
        """
        now = self._now()
        with self._reading, self._logging:
            text = read_closes(
                self.settings.bets_file,
                now,
                lambda: self._odds(self._prices),
                props=props,
                steps=reports.BETS_PAGE,
            )
        return reports.bet_changed(text)

    def name_player(self, bet_id: int, named: reports.PlayerIn) -> reports.BetChangedOut:
        """Name the player of a prop in the log, as `sportstools bets player` does, keeping
        its earlier row in the log's history, and say whether it can now get a closing price,
        in the words of the forms under the bet.

        Only a bet the page offers the form for is named: a page loaded before the bet
        settled, or before its player was named, cannot change it.
        """
        now = self._now()
        with self._logging:
            text = name_player(
                self.settings.bets_file,
                bet_id,
                named.player,
                now,
                fields=reports.PLAYER_FORM,
                unnamed_only=True,
            )
        return reports.bet_changed(text)

    def log_bet(self, placed: reports.BetIn) -> reports.BetChangedOut:
        """Add a bet the owner placed to the log, as `sportstools bets add` does.

        A bet whose game is named by a team is matched to it at the odds provider, which
        reads the list of games: that is free, so it costs no credits. A refusal names the
        Add a bet form's boxes where the command line would name its options.

        A form can come twice: a browser sends one again by itself when its connection closes
        without an answer, and the owner can when the answer was lost. One that logged a bet
        is told again which it logged (`said_when_logged`), and nothing is logged. A refused
        form logged none, so it is looked at afresh, and so is one whose bet is no longer in the
        log.
        """
        now = self._now()
        form = placed.form()
        # One bet is changed at a time, so two presses cannot give two bets one number, and a
        # form that comes again while it is being logged waits until it is.
        with self._logging:
            text = None if form is None else self._said_before(form, placed)
            if text is None:
                logged = log_placed(
                    placed.placed_bet(),
                    self.settings.bets_file,
                    self.settings,
                    now,
                    lambda: self._odds(self._prices),
                    fields=reports.BET_FORM,
                )
                text = logged.text
                if form is not None:
                    bet = logged.bet
                    self._forms.keep(form, LoggedForm(bet.id, placed.bet_known_by(bet), now))
        return reports.bet_changed(text)

    def _said_before(self, form: str, placed: reports.BetIn) -> str | None:
        """What was said when this form, known by the hash `form`, logged its bet. None when it
        logged none, or none that the log still has."""
        kept = self._forms.find(form)
        if kept is None:
            return None
        return said_when_logged(
            self.settings.bets_file,
            kept.bet_id,
            self.settings,
            kept.logged.astimezone(PENNSYLVANIA),
            fields=reports.BET_FORM,
            same=lambda bet: placed.bet_known_by(bet) == kept.known_by,
        )

    def link_bet(self, bet_id: int, link: reports.LinkIn) -> reports.BetChangedOut:
        """Match a bet logged in the owner's own words to its game, as `sportstools bets
        link` does, so it can get a closing price, keeping its earlier row in the log's
        history.

        The game is looked up at the odds provider, which reads the list of games: that is
        free, so it costs no credits. A refusal names the Match to its game form's boxes.
        """
        now = self._now()
        with self._logging:
            text = link_bet(
                self.settings.bets_file,
                bet_id,
                link.link(),
                now,
                lambda: self._odds(self._prices),
                fields=reports.LINK_FORM,
            )
        return reports.bet_changed(text)

    def match_leg(self, bet_id: int, leg: reports.LegIn) -> reports.BetChangedOut:
        """Match the next leg of a parlay to its game, as `sportstools bets leg` does.

        As with a bet, the game is looked up for free. A refusal names the Match a leg
        form's boxes.
        """
        now = self._now()
        with self._logging:
            text = match_leg(
                self.settings.bets_file,
                bet_id,
                leg.new_leg(),
                now,
                lambda: self._odds(self._prices),
                fields=reports.LEG_FORM,
            )
        return reports.bet_changed(text)

    def settle_bet(self, bet_id: int, settled: reports.SettleIn) -> reports.BetChangedOut:
        """Record how a bet ended, as `sportstools bets settle` does: an open bet's result,
        or a settled bet's result changed, with the reason, keeping its earlier row in the
        log's history.

        Only a bet as the page showed it is settled: a bet that changed after the page
        loaded, such as by settling elsewhere or by a closing price kept, is refused and the
        log is left as it is.
        """
        now = self._now()
        with self._logging:
            text = settle_bet(
                self.settings.bets_file,
                bet_id,
                settled.result,
                now,
                payout=settled.payout,
                on=settled.on,
                reason=settled.reason,
                shown=settled.version,
            )
        return reports.bet_changed(text)

    def edit_bet(self, bet_id: int, edited: reports.EditIn) -> reports.BetChangedOut:
        """Correct details of a bet in the log, open or settled, as `sportstools bets edit`
        does, keeping its earlier row in the log's history, and say what was corrected.

        Only a bet as the page showed it is corrected: a bet that changed after the page
        loaded, such as by settling or by a closing price kept, is refused and the log is
        left as it is. A refusal names the Correct bet form's boxes.
        """
        now = self._now()
        with self._logging:
            text = correct_bet(
                self.settings.bets_file,
                bet_id,
                edited.values(),
                self.settings,
                now,
                reason=edited.reason,
                shown=edited.version,
                fields=reports.EDIT_FORM,
            )
        return reports.bet_changed(text)

    def remove_bet(self, bet_id: int, removed: reports.RemoveIn) -> reports.BetChangedOut:
        """Remove a bet from the log, as `sportstools bets remove` does, keeping its whole
        row in the log's history, and say what was removed.

        Any bet can be removed, open or settled, but only as the page showed it: a bet that
        changed after the page loaded, such as by settling or by a closing price kept, is
        refused and the log is left as it is.
        """
        now = self._now()
        with self._logging:
            text = remove_bet(
                self.settings.bets_file, bet_id, removed.reason, now, shown=removed.version
            )
        return reports.bet_changed(text)

    def bankroll(self) -> reports.BankrollPage:
        """The bankroll rules, and where the bankroll stands under them."""
        now = self._now()
        path = self.settings.bankroll_file
        try:
            rules = load_rules(path)
        except BankrollError as error:
            if path.exists():
                raise
            # No rules have been set, which is the owner's choice and not a failure.
            return reports.bankroll_page(None, now, sentence(str(error)))
        log = read_log(self.settings.bets_file, missing_ok=True)
        return reports.bankroll_page(standing(rules, log, now), now, None)

    def summary(self, year: int | None = None) -> reports.SummaryPage:
        """A year's settled bets added up. The year is this one unless another is asked for."""
        now = self._now()
        log = read_log(self.settings.bets_file, missing_ok=True)
        years = {year_of(bet) for bet in log if not bet.is_open} | {now.year}
        return reports.summary_page(summarize(log, year or now.year), sorted(years), now)

    def backtest(self) -> reports.BacktestPage:
        """The last backtest kept, and whether one is running now."""
        run = self._unsaved_run or latest_run(self.settings)
        return reports.backtest_page(run, self._backtesting.locked())

    def run_backtest(self) -> reports.BacktestPage:
        """Run the backtest with its defaults and keep the result. It takes a while."""
        if not self._backtesting.acquire(blocking=False):
            raise CannotError("A backtest is already running. This page shows it once it is done.")
        try:
            now = self._now()
            dataset = self._datasets(seasons_to_load(default_seasons(now.date())))
            try:
                report = backtest(standard_rules(), Choices(), self.settings, dataset, now)
            except BacktestError as error:
                raise CannotError(sentence(str(error))) from None
            run = run_page(report, FROM_APP)
            self._unsaved_run = None if save_run(self.settings, run) else run
        finally:
            self._backtesting.release()
        return self.backtest()

    def services(self) -> list[ServiceLine]:
        """What the backups and the watches that run beside the service last did, with those
        that need a look flagged."""
        return service_lines(self.settings, self._clock())

    def _now(self) -> datetime:
        """The time now in Eastern time, which every page shows, as the books do. How long
        something is kept is counted on `_clock`, which no clock change puts an hour out."""
        return self._clock().astimezone(PENNSYLVANIA)

    def _price_state(
        self, kept: KeptPrices, cost: int, *, read: bool, needed: bool = True, per_game: int = 0
    ) -> PriceState:
        return PriceState(
            read_at=min(kept.fetched) if read and kept.fetched else None,
            cost=cost,
            key_set=bool(self.settings.odds_api_key),
            usage=kept.usage(),
            needed=needed,
            per_game=per_game,
        )

    @contextmanager
    def _week(
        self,
        week: int | None,
        refresh: bool,
        league_id: str | None = None,
        *,
        later: bool = False,
        renewals: bool = False,
    ) -> Iterator[tuple[Week, list[LeagueLineup], Weeks]]:
        """What a request needs to look at one week, for every league or for one.

        `later` is for the pages that go on between seasons. A dynasty league with no week
        to look at then gives the week its season ended with, and that it is over, for the
        seasons after it to count. The page of every league gets their names. `renewals` is
        for the page that shows a league renewed for the next season in place of the one it
        was renewed from, during the season before: the renewed league's id gives that one.
        """
        username = self._username()
        with self._lock, self._clients(refresh) as client:
            # The calendar is read before the leagues and the statistics: once a season is
            # over, what is said of it needs none of the next one's, which may not be there.
            now = week_now(client.state(), self._schedules)
            found = None
            if later and week is None and between(now):
                found = offseason(client, client.user(username), now)
            kept = _same_league(found.kept, league_id) if found is not None else None
            if found is not None and kept is not None:
                yield self._after(client, client.user(username), [kept], found.season)
            else:
                yield self._at_week(client, now, week, league_id, found, renewals=renewals)

    def _at_week(  # noqa: PLR0913 - `renewals` and `lineups` are named
        self,
        client: SleeperClient,
        now: WeekNow | PastWeek,
        week: int | None,
        league_id: str | None,
        found: Offseason | None,
        *,
        renewals: bool = False,
        lineups: LineupReader = fetch_lineups,
    ) -> tuple[Week, list[LeagueLineup], Weeks]:
        """The week asked for, or this one, in every league or in one. `found` are the user's
        leagues between seasons, for the pages that go on then. With `renewals`, the id of a
        league renewed for the next season gives the league it was renewed from."""
        listed = found if league_id is None else None
        if isinstance(now, PastWeek):
            raise week_is_over(now, listed)
        year = now.season
        user, season, leagues = fetch_leagues(client, self._username(), str(year))
        if not leagues and (before := no_leagues_yet(now, user)) is not None:
            raise week_is_over(before, listed)
        if league_id is not None:
            renewed = _same_league(found.ahead, league_id) if found is not None else None
            wanted = renewed.league_id if renewed is not None else league_id
            every, leagues = leagues, [league for league in leagues if league.league_id == wanted]
            if not leagues and renewals:
                leagues = _renewed_from(client, user, every, year, wanted)
            if not leagues:
                raise NotFoundError(f"{user.name} has no league with that id in {season}.")
        week = week or now.week
        if (over := week_over(now, year, week)) is not None:
            raise week_is_over(over)
        schedule = self._projector(year).dataset.schedule
        if not schedule.has_games(year, week):
            raise NotFoundError(
                f"The schedule has no regular-season games in week {week} of {season}."
            )
        choices = [
            number
            for number in range(1, LAST_WEEK + 1)
            if schedule.has_games(year, number) and week_over(now, year, number) is None
        ]
        teams = lineups(client, user, leagues)
        context = replace(
            self._context(client, user, year, week, current=now.week), ahead=now.ahead
        )
        return context, teams, Weeks(choices, now.week, listed)

    def _context(
        self,
        client: SleeperClient,
        user: User,
        season: int,
        week: int,
        *,
        current: int | None = None,
    ) -> Week:
        """What a request needs to look at a week. `current` is the week it is, where `week` may
        be a later one that was asked for."""
        return Week(
            client,
            user,
            self._projector(season).in_week(season, week if current is None else current),
            client.players(),
            season,
            week,
            self._now(),
            self.settings.status_max_age,
            history=self._past,
            current=current,
        )

    def _after(
        self,
        client: SleeperClient,
        user: User,
        leagues: Sequence[League],
        season: int,
        lineups: LineupReader = fetch_lineups,
    ) -> tuple[Week, list[LeagueLineup], Weeks]:
        """What a request needs to look at leagues with only the seasons after `season` to
        count: they have no week to pick."""
        context = replace(self._context(client, user, season, LAST_WEEK), over=True)
        return context, lineups(client, user, leagues), Weeks((), LAST_WEEK)

    def _username(self) -> str:
        """The Sleeper user whose leagues the service reads."""
        username = self.settings.sleeper_username
        if not username:
            raise NotConfiguredError(
                "No Sleeper username is set. Add SLEEPER_USERNAME to .env and start the "
                "server again."
            )
        return username

    def _projector(self, season: int) -> Projector:
        """The projector for a season, built again once its data is due to be read again.

        The data's age counts from when the dataset was built, not from when it was read
        here, since one read from the cache may already be hours old. It is kept for
        `DUE_MAX_AGE` at least from when it is ready, however long building it took, so that
        pages opened together share it.
        """
        kept = self._projectors.get(season)
        if kept is not None and self._clock() < kept[0]:
            return kept[1]
        dataset = self._datasets([season - 1, season])
        source = build_source(self.settings.projection_source, dataset)
        projector = Projector(dataset, source=source)
        ready = self._clock()
        built = dataset.fetched_at or ready
        due = built + timedelta(seconds=dataset_max_age(dataset, season))
        self._projectors[season] = (max(due, ready + timedelta(seconds=DUE_MAX_AGE)), projector)
        return projector

    @contextmanager
    def _open_client(self, refresh: bool) -> Iterator[SleeperClient]:
        with SleeperClient(
            cache=FileCache(self.settings.cache_dir), limiter=self._limiter, refresh=refresh
        ) as client:
            yield client

    @contextmanager
    def _open_odds(self, cache: Cache) -> Iterator[OddsSource]:
        with TheOddsApiClient(self.settings.odds_api_key, cache=cache) as source:
            yield source

    def _lazy_pushes(self, now: datetime) -> LazyPushes:
        """The chance of a push on a whole-number line, read only once one is found."""
        return LazyPushes(lambda: self._read_pushes(now.date()))

    def _read_pushes(self, today: date) -> PushChances:
        self._last_pushes = self._pushes(today)
        return self._last_pushes

    def _load_pushes(self, today: date) -> PushChances:
        cache_dir = self.settings.cache_dir
        return load_push_chances(cache_dir / "nflverse", FileCache(cache_dir), today)

    def _load_dataset(self, seasons: list[int]) -> Dataset:
        cache_dir = self.settings.cache_dir
        return load_dataset(
            seasons,
            cache_dir / "nflverse",
            FileCache(cache_dir),
            clock=lambda: self._clock().timestamp(),
        )

    def _load_past(self, season: int) -> PastSeasons:
        cache_dir = self.settings.cache_dir
        return load_past_seasons(season, cache_dir / "nflverse", FileCache(cache_dir))

    def _load_schedule(self, season: int) -> Schedule:
        cache_dir = self.settings.cache_dir
        return load_schedule(season, cache_dir / "nflverse", FileCache(cache_dir))
