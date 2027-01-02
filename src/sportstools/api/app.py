"""The FastAPI application: the weekly reports as JSON under /api, and the web app's files.

It is meant to run on the owner's own machine, and listens on localhost unless told
otherwise. There it asks for no password. When it listens beyond this machine it asks for
one (`api/login.py`): every answer under /api then needs a session, but for logging in and
out and the notice under every page. The web app's own files hold no data and load
without one, since the login page is part of the app.

Every GET only reads: nothing changes a league, a file or a setting, and none reads
prices, which cost credits. The few POSTs do what a button in the web app asks for: log
in or out, read prices, run the backtest, add a bet placed to the log, match one to its
game, name a prop's player, settle one or change its result, correct one, remove one, read
the closing prices due, add a promotion to the promotions file or take one out, or turn
this device's notifications on or off or send it a test. One only reads: the settings page
asks with it whether the service has this device, whose address a GET would put in the logs.
They are refused unless they come from the web app itself, so no other website can set
one off through the owner's browser.
"""

from collections.abc import AsyncIterator, Awaitable, Callable, Sequence
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Any

from fastapi import Body, Depends, FastAPI, Header, Query, Request, Response
from fastapi import Path as PathParam
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import Headers
from starlette.middleware.body_limit import RequestBodyLimitMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.types import Receive, Scope, Send

from sportstools import __version__
from sportstools.api import login as logins
from sportstools.api import price_check, promo_form, reports, schemas
from sportstools.api.engine import (
    Engine,
    EngineError,
    ForbiddenError,
    RosterReview,
    WeekOverError,
    sentence,
)
from sportstools.api.login import COOKIE, SESSION_LENGTH, Login, RefusedError
from sportstools.api.notifications import Devices
from sportstools.bets.checks import cannot_save
from sportstools.bets.models import BetsError
from sportstools.draft.follow import DEFAULT_TOP as DRAFT_TOP
from sportstools.odds import OddsError, OddsKeyError, OddsQuotaError
from sportstools.odds.pa_markets import MarketsListError
from sportstools.odds.the_odds_api import NFL
from sportstools.projections.nflverse import ATTRIBUTION, NflverseError
from sportstools.promos.models import PromoFileError
from sportstools.push.webpush import PushError
from sportstools.review import draft_report, layout, trade_report, waiver_report
from sportstools.review import report as review_report
from sportstools.sleeper import SleeperError
from sportstools.values.report import DEFAULT_TOP
from sportstools.weekly import LAST_WEEK

# The names a browser on this machine reaches the service by. A request for any other
# host is refused, so a web page elsewhere cannot point a name of its own at the service
# and read the leagues through the owner's browser.
LOCAL_HOSTS = ("localhost", "127.0.0.1", "[::1]")

# The header the web app sends with every POST, and its value. A page on another site
# cannot add a header of its own to a request without the browser asking this service
# first, and the service never says yes, so a POST that carries it came from the web app.
ACTION_HEADER = "X-SportsTools"
ACTION_VALUE = "1"

NOT_FROM_APP = "This request did not come from the web app, so it was not carried out."

# The most bytes a request's body may have. The longest password or device the service takes
# makes one of about 6 KB, and a form filled in one of 2 KB or so. Its text boxes, such as a
# note, have no limit of their own, and this leaves room for tens of pages in them.
# deploy/caddy/sportstools.caddy has a limit of its own a little above it.
MOST_BODY = 256 * 1024

TOO_LARGE = (
    f"This request is larger than the {MOST_BODY // 1024} KB the service takes, so it was not "
    "carried out. Shorten what you typed."
)

# What answers without a session when the service asks for a password: logging in and
# out, and the notice the login page shows under it like every other page.
OPEN_PATHS = frozenset({"/api/login", "/api/logout", "/api/notice"})

# Sent with every answer. The web app loads only its own files, so nothing else is allowed.
SECURITY_HEADERS = {
    "Content-Security-Policy": "default-src 'self'; frame-ancestors 'none'; base-uri 'self'",
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
}

CREDITS = (
    "Leagues, rosters and trending adds: Sleeper.",
    ATTRIBUTION,
)

# What the app says under every page, in the README's words: whose project this is, what
# it is not, and where to get help. The legal rules in ROADMAP.md ask for it.
NOTICE = (
    "This is a personal project. It is not affiliated with Sleeper, FanDuel, DraftKings, "
    "BetMGM, Fanatics, the NFL, nflverse, CollegeFootballData or CollegeBasketballData, and "
    "nothing in it is betting advice.",
    "Sports betting is for people aged 21 and over. If gambling is a problem for you or "
    "someone you know, call 1-800-GAMBLER.",
)

NOT_BUILT = """<!doctype html>
<html lang="en">
<head><meta charset="utf-8"><title>SportsTools</title></head>
<body>
<h1>SportsTools</h1>
<p>The service is running, but the web app has not been built yet. In the repository, run:</p>
<pre>npm --prefix web ci
npm --prefix web run build</pre>
<p>Then reload this page. The reports are also at <a href="/api/overview">/api/overview</a>.</p>
</body>
</html>
"""

Week = Annotated[
    int | None,
    Query(ge=1, le=LAST_WEEK, description="The week to look at. The current one if left out."),
]
Refresh = Annotated[
    bool,
    Query(description="Read the leagues from Sleeper again, not the answers kept from before."),
]
Players = Annotated[
    list[str] | None,
    Query(
        description=(
            "A player in a trade, by Sleeper id, or a rookie pick, by the id the page lists it "
            "with. Give it once for each: those to give are yours, and those to get are on one "
            "other team."
        ),
    ),
]
# More players than a league values, so a larger number is not one the app asks for.
MOST_LISTED = 1000
Top = Annotated[
    int,
    Query(
        ge=1,
        le=MOST_LISTED,
        description=f"How many of the league's most valuable players to list. {DEFAULT_TOP} if "
        "left out.",
    ),
]
BetSport = Annotated[
    str,
    Query(
        description=(
            "The sport whose bets to list, by The Odds API's key for it, such as "
            "basketball_nba. The NFL if left out."
        ),
    ),
]
StillThere = Annotated[
    int,
    Query(
        ge=1,
        le=MOST_LISTED,
        description="How many of the players still there to list in each draft. "
        f"{DRAFT_TOP} if left out.",
    ),
]
Year = Annotated[
    int | None,
    Query(ge=1900, le=2200, description="The year to add up. This year if left out."),
]
Season = Annotated[
    int | None,
    Query(
        ge=1900, le=2200, description="The season to review. The latest with leagues if left out."
    ),
]
ReviewedLeague = Annotated[
    str | None,
    Query(
        description=(
            "The league to review. The season's first league if left out, or if it is not one "
            "of the user's leagues in the season."
        ),
    ),
]
ReviewedWeek = Annotated[
    int | None,
    Query(
        ge=1, le=LAST_WEEK, description="The one week to review. Every finished one if left out."
    ),
]


def _from_app(x_sportstools: Annotated[str | None, Header()] = None) -> None:
    """Refuse a request to do something unless the web app sent it."""
    if x_sportstools != ACTION_VALUE:
        raise ForbiddenError(NOT_FROM_APP)


def _error(status: int, message: str) -> JSONResponse:
    return JSONResponse({"detail": message}, status_code=status)


def refused_values(error: RequestValidationError) -> str:
    """The values a request was refused for, in words, as every other refusal is, so a
    page can show it as it is."""
    problems = []
    for issue in error.errors():
        # The first part says where the value was, such as the body or the query.
        field = ".".join(str(part) for part in issue["loc"][1:])
        message = str(issue["msg"]).removeprefix("Value error, ")
        problems.append(f"{field}: {message}" if field else message)
    return "The request cannot be used:\n  " + "\n  ".join(problems)


def _add_headers(app: FastAPI) -> None:
    @app.middleware("http")
    async def add_headers(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        response = await call_next(request)
        for name, value in SECURITY_HEADERS.items():
            response.headers.setdefault(name, value)
        if request.url.path.startswith("/api/"):
            # The answers are real league data, so no browser or proxy should keep them.
            response.headers["Cache-Control"] = "no-store"
        return response


def _said_length(scope: Scope) -> int:
    """How many bytes a request says its body has, or 0 if it does not say."""
    try:
        return int(Headers(scope=scope).get("content-length", "0"))
    except ValueError:
        return 0


class BodyLimit(RequestBodyLimitMiddleware):
    """Starlette's limit on a request's body, which counts the pieces as they are read and
    stops at the limit. A request that says its body is over it is refused here at once, so
    that nothing of it is read or carried out."""

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and _said_length(scope) > self.max_body_size:
            await _error(413, TOO_LARGE)(scope, receive, send)
            return
        await super().__call__(scope, receive, send)


def _add_body_limit(app: FastAPI) -> None:
    """Refuse a body over MOST_BODY, before a route reads it."""
    app.add_middleware(BodyLimit, max_body_size=MOST_BODY)

    @app.exception_handler(413)
    def too_large(_request: Request, _error_raised: Exception) -> JSONResponse:
        # The count went over the limit while a route read the body.
        return _error(413, TOO_LARGE)


# The paths that log a bet the Promotions page recommends, a same-game parlay it lists, and a
# bet the Smart bets page lists.
PLAY_PATH = "/api/promos/log"
SAME_GAME_PATH = "/api/promos/same-game/log"
SMART_BET_PATH = "/api/smart-bets/log"
# The path that logs a bet whose price was checked on the Check a price page.
CHECKED_PATH = "/api/check-price/log"

# The paths that take a bet, or details of one, as typed in. A refusal there says what is
# wrong in the plain words the command line uses (`bets/checks.py`), which name none of the
# page's boxes and none of the request's fields.
BET_PATHS = frozenset(
    {
        "/api/bets",
        "/api/bets/{bet_id}/link",
        "/api/bets/{bet_id}/leg",
        "/api/bets/{bet_id}/player",
        "/api/bets/{bet_id}/settle",
        "/api/bets/{bet_id}/edit",
        PLAY_PATH,
        SAME_GAME_PATH,
        SMART_BET_PATH,
        CHECKED_PATH,
    }
)

# The path that takes a promotion typed in on the Promotions page.
PROMO_PATH = "/api/promos"


def _add_refusal_handler(app: FastAPI) -> None:
    @app.exception_handler(RequestValidationError)
    def invalid(request: Request, error: RequestValidationError) -> JSONResponse:
        path = getattr(request.scope.get("route"), "path", None)
        if path in BET_PATHS:
            # The first part of each place says where the value was, such as the body.
            return _error(422, sentence(cannot_save(error.errors(), skip=1)))
        if path == PROMO_PATH and request.method == "POST":
            return _error(422, sentence(promo_form.request_problems(error.errors())))
        return _error(422, refused_values(error))


def _week_over(error: WeekOverError) -> dict[str, Any]:
    """What a page is told of a week that is over, with where to go from it."""
    # The week is still there to look back at, in its review.
    review = {
        "season": error.season,
        "week": error.week,
        "text": review_report.review_link(error.season, error.week),
    }
    body: dict[str, Any] = {"detail": str(error), "review": review}
    kept = schemas.kept_out(error.offseason)
    if kept is not None:
        # The dynasty leagues whose values and trades go on all the same.
        body["kept"] = kept.model_dump()
    return body


def _add_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(EngineError)
    def engine_error(_: Request, error: EngineError) -> JSONResponse:
        if isinstance(error, WeekOverError):
            return JSONResponse(_week_over(error), status_code=error.status)
        return _error(error.status, str(error))

    @app.exception_handler(SleeperError)
    def sleeper_error(_: Request, error: SleeperError) -> JSONResponse:
        return _error(502, str(error))

    @app.exception_handler(NflverseError)
    def nflverse_error(_: Request, error: NflverseError) -> JSONResponse:
        return _error(502, str(error))

    @app.exception_handler(PromoFileError)
    def promo_file_error(_: Request, error: PromoFileError) -> JSONResponse:
        # A file of the owner's that is missing or cannot be used, in the engine's words.
        return _error(409, sentence(str(error)))

    @app.exception_handler(MarketsListError)
    def markets_list_error(_: Request, error: MarketsListError) -> JSONResponse:
        # The Pennsylvania markets list is missing or cannot be used: nothing is checked.
        return _error(409, sentence(str(error)))

    @app.exception_handler(BetsError)
    def bets_error(_: Request, error: BetsError) -> JSONResponse:
        return _error(409, sentence(str(error)))

    @app.exception_handler(OddsError)
    def odds_error(_: Request, error: OddsError) -> JSONResponse:
        if isinstance(error, OddsKeyError):
            return _error(503, sentence(str(error)))
        return _error(429 if isinstance(error, OddsQuotaError) else 502, sentence(str(error)))


def _add_betting_routes(app: FastAPI, engine: Engine) -> None:
    acted = [Depends(_from_app)]
    _add_promo_routes(app, engine, acted)
    _add_price_check_routes(app, engine, acted)
    _add_bet_log_routes(app, engine, acted)

    @app.get("/api/smart-bets")
    def smart_bets(sport: BetSport = NFL) -> reports.SmartBetsPage:
        """One sport's prices that beat the fair price, from prices already read. It reads
        none."""
        return engine.smart_bets(sport)

    @app.post("/api/smart-bets/prices", dependencies=acted)
    def read_smart_bet_prices(sport: BetSport = NFL) -> reports.SmartBetsPage:
        """Read one sport's prices to look through, which can cost credits of The Odds API."""
        return engine.read_smart_bet_prices(sport)

    @app.post(SMART_BET_PATH, dependencies=acted)
    def log_smart_bet(placed: reports.SmartBetLogIn) -> reports.BetChangedOut:
        """Log a bet the smart bets page lists, as the owner placed it by hand, at the odds and
        the stake the app gave.

        The list is worked out again first, so one no longer on it is not logged, and nor is
        one in the log already. It records a bet, and places none.
        """
        return engine.log_smart_bet(placed)

    @app.get("/api/bets/bankroll")
    def bankroll() -> reports.BankrollPage:
        """The bankroll rules, and where the bankroll stands under them."""
        return engine.bankroll()

    @app.get("/api/bets/summary")
    def summary(year: Year = None) -> reports.SummaryPage:
        """A year's settled bets added up, for tax records."""
        return engine.summary(year)


def _add_price_check_routes(app: FastAPI, engine: Engine, acted: Sequence[Any]) -> None:
    """The Check a price page. `acted` guards what can spend credits or change the log."""

    @app.get("/api/check-price")
    def price_form() -> price_check.CheckPricePage:
        """What the form that checks a price asks for in each sport and market, and the most a
        check can cost. It reads nothing."""
        return engine.price_form()

    @app.post("/api/check-price", dependencies=acted)
    def check_price(typed: price_check.PriceIn) -> price_check.PriceCheckOut:
        """Judge a price typed in against the other books' prices, and say what to stake, as
        `sportstools bets check` does.

        The game is looked up first, which is free. Reading the prices can cost credits of The
        Odds API: one, or two for a bet with a line.
        """
        return engine.check_price(typed)

    @app.post(CHECKED_PATH, dependencies=acted)
    def log_checked(placed: price_check.PriceLogIn) -> reports.BetChangedOut:
        """Log a bet whose price was checked, as the owner placed it by hand, at the odds and
        the stake the app gave.

        Its game is found again in the list of games, which is free, and a bet in the log
        already is not logged again. It records a bet, and places none.
        """
        return engine.log_checked(placed)


def _add_bet_log_routes(app: FastAPI, engine: Engine, acted: Sequence[Any]) -> None:
    """The bet log's page. `acted` guards what can spend credits or change the log."""

    @app.get("/api/bets")
    def bets() -> reports.BetsPage:
        """The bet log: its return, its closing-line value, the closing prices due and
        every bet. It reads no prices."""
        return engine.bets()

    @app.post("/api/bets", dependencies=acted)
    def log_bet(placed: reports.BetIn) -> reports.BetChangedOut:
        """Log a bet placed, as `sportstools bets add` does, and say what was logged.

        A game named by a team is looked up at the odds provider, which costs no credits.
        """
        return engine.log_bet(placed)

    @app.post("/api/bets/{bet_id}/link", dependencies=acted)
    def link_bet(
        bet_id: Annotated[int, PathParam(ge=1)], link: reports.LinkIn
    ) -> reports.BetChangedOut:
        """Match a bet logged in your own words to its game, as `sportstools bets link`
        does, so it can get a closing price, keeping its earlier row in the log's history.
        The game is looked up for no credits."""
        return engine.link_bet(bet_id, link)

    @app.post("/api/bets/{bet_id}/leg", dependencies=acted)
    def match_leg(
        bet_id: Annotated[int, PathParam(ge=1)], leg: reports.LegIn
    ) -> reports.BetChangedOut:
        """Match a parlay's next leg to its game, as `sportstools bets leg` does. The game
        is looked up for no credits."""
        return engine.match_leg(bet_id, leg)

    @app.post("/api/bets/{bet_id}/player", dependencies=acted)
    def name_player(
        bet_id: Annotated[int, PathParam(ge=1)], named: reports.PlayerIn
    ) -> reports.BetChangedOut:
        """Name the player a prop is on, as `sportstools bets player` does, for one matched
        to its game without its player, keeping its earlier row in the log's history."""
        return engine.name_player(bet_id, named)

    @app.post("/api/bets/close", dependencies=acted)
    def read_closes(read: reports.CloseIn) -> reports.BetChangedOut:
        """Read the closing prices of the open bets about to kick off, as `sportstools bets
        close` does, which costs credits of The Odds API."""
        return engine.read_closes(read.props)

    @app.post("/api/bets/{bet_id}/settle", dependencies=acted)
    def settle_bet(
        bet_id: Annotated[int, PathParam(ge=1)], settled: reports.SettleIn
    ) -> reports.BetChangedOut:
        """Record how a bet ended, as `sportstools bets settle` does, or change a settled
        bet's result, keeping its earlier row in the log's history. A bet changed since the
        page showed it is not settled."""
        return engine.settle_bet(bet_id, settled)

    @app.post("/api/bets/{bet_id}/edit", dependencies=acted)
    def edit_bet(
        bet_id: Annotated[int, PathParam(ge=1)], edited: reports.EditIn
    ) -> reports.BetChangedOut:
        """Correct a bet's details, such as its odds or its stake, as `sportstools bets edit`
        does, keeping its earlier row in the log's history. Only the details given change. A
        bet changed since the page showed it is not corrected."""
        return engine.edit_bet(bet_id, edited)

    @app.post("/api/bets/{bet_id}/remove", dependencies=acted)
    def remove_bet(
        bet_id: Annotated[int, PathParam(ge=1)], removed: reports.RemoveIn
    ) -> reports.BetChangedOut:
        """Remove a bet logged by mistake, open or settled, as `sportstools bets remove`
        does. Its whole row is kept in the log's history. A bet changed since the page
        showed it is not removed."""
        return engine.remove_bet(bet_id, removed)


def _add_promo_routes(app: FastAPI, engine: Engine, acted: Sequence[Any]) -> None:
    """The promotions page. `acted` guards what can spend credits or change a file."""

    @app.get("/api/promos")
    def promos() -> reports.PromosPage:
        """The best use of each promotion, from prices already read. It reads none, and
        leaves the promotions file as it is."""
        return engine.promos()

    @app.post(PROMO_PATH, dependencies=acted)
    def add_promotion(
        settings: Annotated[
            dict[str, Any],
            Body(
                description=(
                    "The promotion's settings, each named as in promos.toml, as "
                    "promos.example.toml shows them for every kind."
                ),
            ),
        ],
    ) -> reports.PromoChangedOut:
        """Add a promotion to the end of the promotions file, and say what was added.

        The file is made if there is none yet. The promotions in it whose time has passed
        are taken out, and every other line already in it stays as it was.
        """
        return engine.add_promotion(settings)

    @app.post("/api/promos/remove", dependencies=acted)
    def remove_promotion(removed: reports.PromoRemoveIn) -> reports.PromoChangedOut:
        """Take a promotion out of the promotions file, as when it has been used, with those
        whose time has passed."""
        return engine.remove_promotion(removed.name)

    @app.post("/api/promos/prices", dependencies=acted)
    def read_promo_prices() -> reports.PromosPage:
        """Read the prices the promotions need, which can cost credits of The Odds API. Once
        they are read, the promotions whose time has passed are taken out of the file."""
        return engine.read_promo_prices()

    @app.get("/api/promos/same-game")
    def check_same_game(
        promotion: Annotated[str, Query(min_length=1, description="The promotion's name.")],
        number: Annotated[
            int, Query(ge=1, description="The same-game parlay's number, as the page lists it.")
        ],
        price: Annotated[
            str, Query(min_length=1, description="The price the app offers, such as +250.")
        ],
        pair: Annotated[
            str | None, Query(description="The pair the page named, to check it is the same.")
        ] = None,
        games: Annotated[
            list[str] | None,
            Query(
                description=(
                    "The pair's `games` as the page has them, once for each, to check they are "
                    "the same."
                )
            ),
        ] = None,
    ) -> reports.SameGameCheckOut:
        """What the price offered for a same-game parlay is worth, from prices already read.

        It reads none, so it costs no credits.
        """
        return engine.check_same_game(promotion, number, price, pair, games)

    @app.post(SAME_GAME_PATH, dependencies=acted)
    def log_same_game(placed: reports.SameGameLogIn) -> reports.BetChangedOut:
        """Log a same-game parlay as the owner placed it by hand, with its legs.

        Its odds are checked again first, so a price not worth taking is not logged, and nor
        is one in the log already. It records a bet, and places none.
        """
        return engine.log_same_game(placed)

    @app.post(PLAY_PATH, dependencies=acted)
    def log_play(placed: reports.PlayLogIn) -> reports.BetChangedOut:
        """Log a bet the promotions page recommends, a play or its hedge, as the owner placed
        it by hand, at the odds and the stake the app gave.

        It is worked out again first, so one no longer recommended is not logged, and nor is
        one in the log already. It records a bet, and places none.
        """
        return engine.log_play(placed)


def _add_backtest_routes(app: FastAPI, engine: Engine) -> None:
    @app.get("/api/backtest")
    def backtest() -> reports.BacktestPage:
        """The last backtest kept, and whether one is running now."""
        return engine.backtest()

    @app.post("/api/backtest/run", dependencies=[Depends(_from_app)])
    def run_backtest() -> reports.BacktestPage:
        """Run the backtest with its defaults, which takes a while, and keep the result."""
        return engine.run_backtest()


def _add_league_routes(app: FastAPI, engine: Engine) -> None:
    """The pages of one league: its lineup, matchup, waivers, playoffs, trade and values."""

    @app.get("/api/leagues/{league_id}/lineup")
    def lineup(league_id: str, week: Week = None, refresh: Refresh = False) -> schemas.LineupPage:
        """The recommended lineup for one league, with a confidence for each call."""
        found = engine.lineup(league_id, week, refresh=refresh)
        return schemas.lineup_page(found.report, found.weeks)

    @app.get("/api/leagues/{league_id}/waivers")
    def waivers(league_id: str, week: Week = None, refresh: Refresh = False) -> schemas.WaiversPage:
        """The waiver targets for one league, each with a bid and who to drop for him, or to
        move to an open reserve spot."""
        found = engine.waivers(league_id, week, refresh=refresh)
        return schemas.waivers_page(found.report, found.weeks)

    @app.get("/api/leagues/{league_id}/matchup")
    def matchup(league_id: str, week: Week = None, refresh: Refresh = False) -> schemas.MatchupPage:
        """The chance to win one league's matchup, as set and with the start/sit changes."""
        found = engine.matchup(league_id, week, refresh=refresh)
        return schemas.matchup_page(found.report, found.weeks)

    @app.get("/api/leagues/{league_id}/trade")
    def trade(
        league_id: str,
        week: Week = None,
        give: Players = None,
        get: Players = None,
        refresh: Refresh = False,
    ) -> schemas.TradePage:
        """The other teams of one league with their players, and what a trade does for both
        teams in it, once players are named on each side, as `sportstools trade` says."""
        found = engine.trade(league_id, week, give or (), get or (), refresh=refresh)
        return schemas.trade_page(found)

    @app.get("/api/leagues/{league_id}/values")
    def values(
        league_id: str, week: Week = None, top: Top = DEFAULT_TOP, refresh: Refresh = False
    ) -> schemas.ValuesPage:
        """Each player's value in one league for the rest of the season, and in a dynasty
        league the seasons after it, as `sportstools values` lists them."""
        found = engine.values(league_id, week, top, refresh=refresh)
        return schemas.values_page(found.report, found.weeks)

    @app.get("/api/leagues/{league_id}/playoffs")
    def playoffs(league_id: str, refresh: Refresh = False) -> schemas.PlayoffsPage:
        """The chance to win one league's title, through its playoff bracket.

        It is always from the week it is now, so the page takes no week.
        """
        return schemas.playoffs_page(engine.playoffs(league_id, refresh=refresh))


def _add_review_routes(app: FastAPI, engine: Engine) -> None:
    """The reviews of a season: the lineups, the draft, the trades and the waiver moves."""

    @app.get("/api/review")
    def review(
        season: Season = None,
        week: ReviewedWeek = None,
        league: ReviewedLeague = None,
        refresh: Refresh = False,
    ) -> reports.ReviewPage:
        """The review of the lineups the user set in one league of a season."""
        found = engine.review(season, week, league, refresh=refresh)
        return reports.review_page(
            found.report,
            seasons=found.seasons,
            leagues=found.leagues,
            league=found.league.league_id,
            finished=found.finished,
            week=found.week,
            message=found.message,
        )

    @app.get("/api/review/draft")
    def review_draft(season: Season = None, refresh: Refresh = False) -> reports.RosterReviewPage:
        """The review of the picks the user's teams made in a season's drafts."""
        found = engine.review_draft(season, refresh=refresh)
        return _roster_page(found, layout.draft_layout, draft_report.NOTES)

    @app.get("/api/review/trades")
    def review_trades(season: Season = None, refresh: Refresh = False) -> reports.RosterReviewPage:
        """The review of the trades the user's teams made in a season."""
        found = engine.review_trades(season, refresh=refresh)
        return _roster_page(found, layout.trades_layout, trade_report.NOTES)

    @app.get("/api/review/waivers")
    def review_waivers(season: Season = None, refresh: Refresh = False) -> reports.RosterReviewPage:
        """The review of the players the user's teams picked up and dropped in a season."""
        found = engine.review_waivers(season, refresh=refresh)
        return _roster_page(found, layout.waivers_layout, waiver_report.NOTES)


def _roster_page[R](
    found: RosterReview[R], lay_out: Callable[[R], layout.Layout], notes: Sequence[str]
) -> reports.RosterReviewPage:
    """A season's draft, trades or waiver moves, laid out for the page."""
    return reports.roster_page(
        None if found.report is None else lay_out(found.report),
        season=found.season,
        seasons=found.seasons,
        message=found.message,
        notes=layout.notes(notes),
    )


def _add_push_routes(app: FastAPI, devices: Devices) -> None:
    """Turning this device's notifications on and off, and a test. Each answers with what
    the page says, and the notifications as they now stand. And whether the service has this
    device, which is a POST so that its address goes in the body and into no log."""
    acted = [Depends(_from_app)]

    @app.exception_handler(PushError)
    def push_error(_: Request, error: PushError) -> JSONResponse:
        # A subscription the service will not send to, in words the page shows.
        return _error(422, str(error))

    @app.post("/api/push/devices", dependencies=acted)
    def turn_on(device: schemas.DeviceIn) -> schemas.NotificationsChangedOut:
        """Keep this device, as its browser subscribed, so the lineup alerts and the weekly
        digest go to it."""
        return devices.add(device)

    @app.post("/api/push/devices/remove", dependencies=acted)
    def turn_off(device: schemas.EndpointIn) -> schemas.NotificationsChangedOut:
        """Stop sending to this device."""
        return devices.remove(device.endpoint)

    @app.post("/api/push/devices/check", dependencies=acted)
    def check(device: schemas.EndpointIn) -> schemas.DeviceOut:
        """Whether the service has this device as one with notifications on."""
        return devices.check(device.endpoint)

    @app.post("/api/push/test", dependencies=acted)
    def send_test(device: schemas.EndpointIn) -> schemas.NotificationsChangedOut:
        """Send this device a test notification, through its browser's push service."""
        return devices.test(device.endpoint)


def _add_routes(app: FastAPI, engine: Engine, login: Login | None, devices: Devices) -> None:
    @app.get("/api/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "version": __version__}

    @app.get("/api/settings")
    def settings(request: Request) -> schemas.SettingsOut:
        if login is None:
            said = logins.NO_LOGIN
        else:
            # The request got here, so its session is open.
            token = request.cookies.get(COOKIE, "")
            expires = login.session(token)
            said = login.not_logged_in if expires is None else login.until(token, expires)
        return schemas.SettingsOut(
            version=__version__,
            sleeper_username=engine.settings.sleeper_username,
            odds_api_key_set=bool(engine.settings.odds_api_key),
            credits=list(CREDITS),
            login_required=login is not None,
            login=said,
            notifications=devices.notifications(),
            services=[
                schemas.ServiceOut(name=line.name, text=line.text, flagged=line.flagged)
                for line in engine.services()
            ],
        )

    @app.get("/api/notice")
    def notice() -> schemas.NoticeOut:
        """The notice the app shows under every page."""
        return schemas.NoticeOut(lines=list(NOTICE))

    @app.get("/api/overview")
    def overview(week: Week = None, refresh: Refresh = False) -> schemas.OverviewOut:
        """Every league the user is in, with a line on its lineup for the week."""
        found = engine.overview(week, refresh=refresh)
        return schemas.overview_out(found.user.name, found.report, found.weeks, found.alerts)

    @app.get("/api/alerts")
    def alerts(week: Week = None, refresh: Refresh = False) -> schemas.AlertsPage:
        """What needs fixing in every league's lineup as it is set.

        That is an empty slot, a starter who will not score, or one who may sit.
        """
        found = engine.alerts(week, refresh=refresh)
        return schemas.alerts_page(found.report, found.weeks)

    @app.get("/api/digest")
    def digest(refresh: Refresh = False) -> schemas.DigestPage:
        """This week's digest, whole, as `sportstools digest` prints it. Its notification is
        shorter, and a tap on it opens the page this answers."""
        found = engine.digest(refresh=refresh)
        return schemas.digest_page(found.season, found.week, found.now, found.digest)

    @app.get("/api/draft")
    def draft(top: StillThere = DRAFT_TOP, refresh: Refresh = False) -> schemas.DraftPage:
        """Every league's drafts that are not over, each read from Sleeper as it stands now:
        whose pick it is, and the best players still there, as `sportstools draft` shows them."""
        found = engine.draft(top, refresh=refresh)
        return schemas.draft_page(found.report, found.read_at, found.old)

    @app.get("/api/exposure")
    def exposure(week: Week = None, refresh: Refresh = False) -> reports.ExposurePage:
        """What rides on each game across every league, and on the open bets."""
        found = engine.exposure(week, refresh=refresh)
        return reports.exposure_page(found.report, found.weeks)


def _add_login(app: FastAPI, login: Login) -> None:
    """Ask for the password: refuse every answer under /api without a session, but for
    those in OPEN_PATHS, and add the routes that log in and out."""

    @app.middleware("http")
    async def require_login(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        # The path as the routes match it, so no spelling of one gets past this.
        path: str = request.scope["path"]
        if path.startswith("/api/") and path not in OPEN_PATHS:
            token = request.cookies.get(COOKIE)
            # The store may be read, so not on the loop that serves every request.
            if await run_in_threadpool(login.session, token) is None:
                return _error(401, login.not_logged_in if token is None else logins.RUN_OUT)
        return await call_next(request)

    @app.exception_handler(RefusedError)
    def refused(_: Request, error: RefusedError) -> JSONResponse:
        response = _error(error.status, str(error))
        if error.retry_after is not None:
            response.headers["Retry-After"] = str(error.retry_after)
        return response

    @app.post("/api/login", dependencies=[Depends(_from_app)])
    def log_in(attempt: schemas.LoginIn, response: Response) -> schemas.LoginOut:
        """Check the password and, if it is right, give this device a session."""
        token, expires = login.log_in(attempt.password)
        response.set_cookie(
            COOKIE,
            token,
            max_age=int(SESSION_LENGTH.total_seconds()),
            path="/",
            secure=True,
            httponly=True,
            samesite="strict",
        )
        return schemas.LoginOut(text=login.until(token, expires))

    @app.post("/api/logout", dependencies=[Depends(_from_app)])
    def log_out(request: Request, response: Response) -> schemas.LoginOut:
        """End this device's session, so its cookie lets no one in again, and say so if the
        store could not be used to make that last. The browser drops the cookie either way."""
        said = login.log_out(request.cookies.get(COOKIE))
        response.delete_cookie(COOKIE, path="/", secure=True, httponly=True, samesite="strict")
        return schemas.LoginOut(text=said)


def _add_unknown_route(app: FastAPI) -> None:
    @app.api_route(
        "/api/{rest:path}",
        methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        include_in_schema=False,
    )
    def unknown(rest: str) -> JSONResponse:
        """An address under /api that is not one of the above."""
        return _error(404, "Not found")


def _add_web_app(app: FastAPI, web_dir: Path | None) -> None:
    if web_dir is not None and (web_dir / "index.html").is_file():
        app.mount("/", StaticFiles(directory=web_dir, html=True), name="web")
        return

    @app.get("/", include_in_schema=False)
    def not_built() -> HTMLResponse:
        return HTMLResponse(NOT_BUILT)


def create_app(
    engine: Engine,
    *,
    web_dir: Path | None = None,
    allowed_hosts: Sequence[str] = LOCAL_HOSTS,
    login: Login | None = None,
    devices: Devices | None = None,
) -> FastAPI:
    """Build the service around an engine. `web_dir` is the built web app, if there is one.

    `login` asks for the password, which a service that others can reach must do. Without
    it every answer is open to whoever reaches the service. `devices` are those with
    notifications on, as the engine's settings name them unless a test passes its own.
    """
    devices = devices or Devices(engine.settings)

    @asynccontextmanager
    async def until_stopped(_: FastAPI) -> AsyncIterator[None]:
        # What comes after the yield is done once the last request is answered.
        yield
        if login is not None:
            await run_in_threadpool(login.stop)

    # The interactive documentation page loads its script from a CDN, so it is left out.
    app = FastAPI(
        title="SportsTools",
        version=__version__,
        docs_url=None,
        redoc_url=None,
        openapi_url="/api/openapi.json",
        lifespan=until_stopped,
    )
    # The last middleware added runs first: the headers go on every answer, the host is
    # checked next, then the size of the body, then the session.
    if login is not None:
        _add_login(app, login)
    _add_body_limit(app)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=list(allowed_hosts))
    _add_headers(app)
    _add_refusal_handler(app)
    _add_error_handlers(app)
    _add_routes(app, engine, login, devices)
    _add_push_routes(app, devices)
    _add_league_routes(app, engine)
    _add_betting_routes(app, engine)
    _add_backtest_routes(app, engine)
    _add_review_routes(app, engine)
    # Last, so that it only catches what none of the above is.
    _add_unknown_route(app)
    _add_web_app(app, web_dir)
    return app
