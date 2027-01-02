"""A client for The Odds API (https://the-odds-api.com/liveapi/guides/v4/).

The Odds API charges credits: one for each market in each region of a call, where every
ten books named count as one region. Listing events is free. So the client names the
books and the markets it wants, caches every answer, and keeps the quota the API reports.

Its terms allow storing the data and showing it in an app, and forbid reselling it as a
data product. Answers are cached in the user's cache directory and never committed.
ROADMAP.md, "Phase 0 findings", has the terms and the way usage is counted.

The API key travels in a request header, so it never appears in a URL, a cache key, a log
line or an error message.
"""

import logging
import math
import re
import time
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, datetime
from types import TracebackType
from typing import Protocol, Self, runtime_checkable
from urllib.parse import quote, urlencode

import httpx
from pydantic import AwareDatetime, BaseModel, ConfigDict, TypeAdapter, ValidationError

from sportstools import __version__
from sportstools.odds.models import (
    SPORT_WIDE_MARKETS,
    BookOdds,
    Competition,
    Event,
    Market,
    OddsError,
    OddsKeyError,
    OddsNotFoundError,
    OddsNotKeptError,
    OddsQuotaError,
    OddsSource,
    Outcome,
    Usage,
)
from sportstools.sleeper.cache import Cache, MemoryCache
from sportstools.sleeper.ratelimit import RateLimiter

logger = logging.getLogger(__name__)

BASE_URL = "https://api.the-odds-api.com/v4"
NFL = "americanfootball_nfl"
NCAAF = "americanfootball_ncaaf"
NCAAB = "basketball_ncaab"
NBA = "basketball_nba"
NHL = "icehockey_nhl"

API_KEY_HEADER = "x-api-key"
API_KEY_SETTING = "ODDS_API_KEY"

# A sixth of the 30 calls a second The Odds API allows.
MAX_CALLS_PER_SECOND = 5

# Naming up to this many books costs the same as one region.
BOOKS_PER_REGION = 10

MINUTE = 60.0
HOUR = 60 * MINUTE
DAY = 24 * HOUR

# How long an answer is reused before it is fetched again, in seconds. Listing events and
# sports is free; prices cost credits, so they are reused unless the caller asks for
# fresher ones.
EVENTS_MAX_AGE = HOUR
ODDS_MAX_AGE = 10 * MINUTE
# The quota resets every month, so an older report says nothing about what is left.
USAGE_MAX_AGE = 31 * DAY
# How long prices are worth showing again without a new read. Past this the games they
# are for have mostly kicked off, and a price that old says little about the one posted.
KEPT_MAX_AGE = DAY

RETRY_STATUSES = frozenset({429, 500, 502, 503, 504})
MAX_RETRY_AFTER = 60.0
# The Odds API: "consider retrying the request after a couple of seconds".
RATE_LIMIT_WAIT = 2.0

KEY_ERRORS = frozenset({"MISSING_KEY", "INVALID_KEY", "DEACTIVATED_KEY"})
QUOTA_ERROR = "OUT_OF_USAGE_CREDITS"
NOT_FOUND_ERRORS = frozenset({"UNKNOWN_SPORT", "EVENT_NOT_FOUND"})
# Errors that the same request will meet again, whatever status they arrive with.
FINAL_ERRORS = KEY_ERRORS | NOT_FOUND_ERRORS | {QUOTA_ERROR}

# What is kept in place of one game's prices when the provider had no such game.
NO_SUCH_GAME = "no such game"

CACHE_PREFIX = "the-odds-api"
USAGE_KEY = f"{CACHE_PREFIX}/usage"

_KEY = re.compile(r"[a-z0-9_]+")
_ERROR_CODE = re.compile(r"[A-Z0-9_]+")


class _Model(BaseModel):
    model_config = ConfigDict(extra="ignore", frozen=True)


class _Outcome(_Model):
    name: str
    price: float
    point: float | None = None
    description: str | None = None


class _Market(_Model):
    key: str
    last_update: AwareDatetime | None = None
    outcomes: tuple[_Outcome, ...] = ()


class _Bookmaker(_Model):
    key: str
    title: str | None = None
    markets: tuple[_Market, ...] = ()


class _Event(_Model):
    id: str
    sport_key: str
    sport_title: str | None = None
    commence_time: AwareDatetime
    home_team: str | None = None
    away_team: str | None = None
    bookmakers: tuple[_Bookmaker, ...] = ()


class _Sport(_Model):
    key: str
    title: str
    group: str = ""
    active: bool = True
    has_outrights: bool = False


_EVENT = TypeAdapter(_Event)
_EVENTS = TypeAdapter(list[_Event])
_SPORTS = TypeAdapter(list[_Sport])


def credit_cost(markets: Sequence[str], books: Sequence[str]) -> int:
    """What a call for prices costs: one credit for each market for every ten books named.

    A call for every game costs exactly this. A call for one game is charged only for the
    markets the books actually offer, so this is the most it can cost.
    """
    return len(set(markets)) * math.ceil(len(set(books)) / BOOKS_PER_REGION)


@runtime_checkable
class KeepsPrices(Protocol):
    """A source that can say which prices it would reuse at no cost."""

    def kept(self) -> KeptPrices | None:
        """The prices the source would reuse at no cost, or None when it reads them all."""


class TheOddsApiClient(OddsSource):
    """Reads events and prices from The Odds API."""

    def __init__(  # noqa: PLR0913 - every argument but the key is an optional, named collaborator
        self,
        api_key: str | None,
        *,
        http: httpx.Client | None = None,
        cache: Cache | None = None,
        limiter: RateLimiter | None = None,
        max_retries: int = 3,
        backoff: float = 0.5,
        refresh: bool = False,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.time,
    ) -> None:
        """Build a client. `refresh` skips the cache, so every call for prices costs credits."""
        if not api_key:
            raise OddsKeyError(f"no API key for The Odds API. Set {API_KEY_SETTING} in .env.")
        if max_retries < 0:
            raise ValueError("max_retries cannot be negative")
        self._api_key = api_key
        self._http = http or httpx.Client(
            base_url=BASE_URL,
            timeout=30.0,
            headers={"User-Agent": f"sportstools/{__version__}"},
        )
        self._cache: Cache = cache if cache is not None else MemoryCache()
        self._limiter = limiter or RateLimiter(MAX_CALLS_PER_SECOND, 1.0)
        self._max_retries = max_retries
        self._backoff = backoff
        self._refresh = refresh
        self._sleep = sleep
        self._clock = clock
        self._usage: Usage | None = None

    def close(self) -> None:
        self._http.close()

    def kept(self) -> KeptPrices | None:
        """The prices this client would reuse at no cost, read from its cache. None when it
        reads every price again, as with `refresh`."""
        return None if self._refresh else KeptPrices(self._cache)

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self.close()

    def events(self, sport: str = NFL) -> list[Event]:
        """The sport's upcoming and in-play games, without prices. This call is free."""
        data, fetched_at = self._get(
            f"{_sport_path(sport)}/events", {"dateFormat": "iso"}, EVENTS_MAX_AGE
        )
        return [_to_event(raw, fetched_at) for raw in _parse(_EVENTS, data, "events")]

    def competitions(self) -> list[Competition]:
        """Every sport and competition in season, futures among them. This call is free.

        A competition with futures, such as "americanfootball_nfl_super_bowl_winner", is a
        sport of its own at The Odds API, read with the outrights market.
        """
        data, _ = self._get("/sports", {}, EVENTS_MAX_AGE)
        return [
            Competition(raw.key, raw.title, raw.group, raw.has_outrights, raw.active)
            for raw in _parse(_SPORTS, data, "sports")
        ]

    def odds(
        self,
        sport: str,
        markets: Sequence[str],
        books: Sequence[str],
        *,
        max_age: float = ODDS_MAX_AGE,
    ) -> list[Event]:
        """Every event of the sport, with the sport-wide `markets` at each of the `books`.

        The sport-wide markets are the featured markets of a sport's games, and the
        outrights of a competition's futures. It costs `credit_cost(markets, books)`
        credits unless an answer no older than `max_age` seconds is cached. Player props
        and other markets are not offered for every game at once: ask for them with
        `event_odds`.
        """
        other = sorted(set(markets) - SPORT_WIDE_MARKETS)
        if other:
            raise ValueError(
                f"{', '.join(other)} cannot be read for every game at once. "
                "Ask for one game at a time with event_odds."
            )
        params = _price_params(markets, books)
        data, fetched_at = self._get(f"{_sport_path(sport)}/odds", params, max_age)
        return [_to_event(raw, fetched_at) for raw in _parse(_EVENTS, data, "odds")]

    def event_odds(
        self,
        sport: str,
        event_id: str,
        markets: Sequence[str],
        books: Sequence[str],
        *,
        max_age: float = ODDS_MAX_AGE,
    ) -> Event:
        """One game with any `markets`, player props included, at each of the `books`.

        It costs up to `credit_cost(markets, books)` credits unless an answer no older
        than `max_age` seconds is cached. That the provider has no such game is cached as
        well, so that `KeptPrices` can say so of a game on a list of games read earlier.
        """
        path = f"{_sport_path(sport)}/events/{quote(event_id, safe='')}/odds"
        params = _price_params(markets, books)
        try:
            data, fetched_at = self._get(path, params, max_age)
        except OddsNotFoundError:
            entry = {"fetched_at": self._clock(), "body": NO_SUCH_GAME}
            self._cache.set(_cache_key(path, params), entry)
            raise
        return _one_game(data, fetched_at, path)

    def usage(self) -> Usage | None:
        """The credits left this month, as The Odds API last reported them.

        The report is kept between runs. None means it has not reported yet.
        """
        if self._usage is None:
            self._usage = _usage_from_cache(self._cache.get(USAGE_KEY, USAGE_MAX_AGE))
        return self._usage

    def _get(self, path: str, params: Mapping[str, str], max_age: float) -> tuple[object, datetime]:
        """The answer for a path, and when it was fetched."""
        key = _cache_key(path, params)
        if not self._refresh:
            kept = _kept(self._cache, key, max_age)
            if kept is not None:
                return kept
        body = self._fetch(path, params)
        fetched_at = self._clock()
        self._cache.set(key, {"fetched_at": fetched_at, "body": body})
        return body, _utc(fetched_at)

    def _fetch(self, path: str, params: Mapping[str, str]) -> object:
        failure = ""
        for attempt in range(self._max_retries + 1):
            self._limiter.acquire()
            delay: float | None = None
            try:
                response = self._http.get(
                    path, params=params, headers={API_KEY_HEADER: self._api_key}
                )
            except httpx.TransportError as error:
                failure = type(error).__name__
            else:
                self._record_usage(response)
                code = _error_code(response)
                if response.status_code not in RETRY_STATUSES or code in FINAL_ERRORS:
                    return _decode(response, path, code)
                failure = f"HTTP {response.status_code}"
                delay = _retry_after(response)
            if attempt < self._max_retries:
                wait = delay if delay is not None else self._backoff * 2**attempt
                logger.warning("The Odds API request to %s failed (%s); retrying", path, failure)
                self._sleep(wait)
        attempts = self._max_retries + 1
        raise OddsError(f"The Odds API did not answer {path} after {attempts} attempts ({failure})")

    def _record_usage(self, response: httpx.Response) -> None:
        remaining = _credits(response.headers.get("x-requests-remaining"))
        used = _credits(response.headers.get("x-requests-used"))
        last_cost = _credits(response.headers.get("x-requests-last"))
        if remaining is None and used is None:
            return
        as_of = self._clock()
        self._usage = Usage(remaining, used, last_cost, _utc(as_of))
        self._cache.set(
            USAGE_KEY,
            {"remaining": remaining, "used": used, "last_cost": last_cost, "as_of": as_of},
        )


class KeptPrices(OddsSource):
    """The prices already kept from The Odds API, read without a call to it.

    It needs no API key and spends no credits, so a page can be opened on it freely. What
    it cannot find in the cache it does not fetch: it raises `OddsNotKeptError`.
    """

    def __init__(self, cache: Cache, *, max_age: float = KEPT_MAX_AGE) -> None:
        """Read from `cache`, taking answers up to `max_age` seconds old."""
        self._cache = cache
        self._max_age = max_age
        # When each answer given out was fetched, so a caller can say how old they are.
        self.fetched: list[datetime] = []

    def events(self, sport: str = NFL) -> list[Event]:
        # A list of games holds no price, so its age is left out of `fetched`.
        path = f"{_sport_path(sport)}/events"
        data, fetched_at = self._get(path, {"dateFormat": "iso"}, prices=False)
        return [_to_event(raw, fetched_at) for raw in _parse(_EVENTS, data, "events")]

    def odds(self, sport: str, markets: Sequence[str], books: Sequence[str]) -> list[Event]:
        data, fetched_at = self._get(f"{_sport_path(sport)}/odds", _price_params(markets, books))
        return [_to_event(raw, fetched_at) for raw in _parse(_EVENTS, data, "odds")]

    def event_odds(
        self, sport: str, event_id: str, markets: Sequence[str], books: Sequence[str]
    ) -> Event:
        path = f"{_sport_path(sport)}/events/{quote(event_id, safe='')}/odds"
        data, fetched_at = self._get(path, _price_params(markets, books))
        return _one_game(data, fetched_at, path)

    def usage(self) -> Usage | None:
        return _usage_from_cache(self._cache.get(USAGE_KEY, USAGE_MAX_AGE))

    def holds(
        self, sport: str, markets: Sequence[str], books: Sequence[str], max_age: float
    ) -> bool:
        """Whether every game's prices are kept from the last `max_age` seconds.

        With `ODDS_MAX_AGE` it says whether a client would reuse them, at no cost.
        """
        return self.odds_read(sport, markets, books, max_age) is not None

    def odds_read(
        self, sport: str, markets: Sequence[str], books: Sequence[str], max_age: float
    ) -> datetime | None:
        """When every game's prices were read, if they are kept from the last `max_age`
        seconds."""
        key = _cache_key(f"{_sport_path(sport)}/odds", _price_params(markets, books))
        kept = _kept(self._cache, key, max_age)
        return None if kept is None else kept[1]

    def holds_event(
        self,
        sport: str,
        event_id: str,
        markets: Sequence[str],
        books: Sequence[str],
        max_age: float,
    ) -> bool:
        """Whether one game's prices are kept from the last `max_age` seconds, or that the
        provider had no such game, which a client would not ask again either."""
        return self._event_kept(sport, event_id, markets, books, max_age) is not None

    def event_odds_read(
        self,
        sport: str,
        event_id: str,
        markets: Sequence[str],
        books: Sequence[str],
        max_age: float,
    ) -> datetime | None:
        """When one game's prices were read, if they are kept from the last `max_age`
        seconds."""
        kept = self._event_kept(sport, event_id, markets, books, max_age)
        return None if kept is None or kept[0] == NO_SUCH_GAME else kept[1]

    def _event_kept(
        self,
        sport: str,
        event_id: str,
        markets: Sequence[str],
        books: Sequence[str],
        max_age: float,
    ) -> tuple[object, datetime] | None:
        path = f"{_sport_path(sport)}/events/{quote(event_id, safe='')}/odds"
        return _kept(self._cache, _cache_key(path, _price_params(markets, books)), max_age)

    def _get(
        self, path: str, params: Mapping[str, str], *, prices: bool = True
    ) -> tuple[object, datetime]:
        kept = _kept(self._cache, _cache_key(path, params), self._max_age)
        if kept is None:
            raise OddsNotKeptError("No prices have been read for this yet.")
        if prices:
            self.fetched.append(kept[1])
        return kept


def _cache_key(path: str, params: Mapping[str, str]) -> str:
    return f"{CACHE_PREFIX}{path}?{urlencode(sorted(params.items()))}"


def _kept(cache: Cache, key: str, max_age: float) -> tuple[object, datetime] | None:
    """A kept answer no older than `max_age` seconds, and when it was fetched."""
    cached = cache.get(key, max_age)
    if isinstance(cached, dict) and isinstance(cached.get("fetched_at"), int | float):
        return cached.get("body"), _utc(cached["fetched_at"])
    return None


def _sport_path(sport: str) -> str:
    return f"/sports/{quote(sport, safe='')}"


def _price_params(markets: Sequence[str], books: Sequence[str]) -> dict[str, str]:
    return {
        "markets": _keys(markets, "market"),
        "bookmakers": _keys(books, "book"),
        "oddsFormat": "decimal",
        "dateFormat": "iso",
    }


def _keys(values: Sequence[str], what: str) -> str:
    """The keys as The Odds API takes them: once each, in a fixed order, joined by commas."""
    keys = sorted(set(values))
    if not keys:
        raise ValueError(f"name at least one {what}")
    for key in keys:
        if not _KEY.fullmatch(key):
            raise ValueError(f"{key!r} is not a {what} key, such as 'fanduel' or 'spreads'")
    return ",".join(keys)


def _utc(timestamp: float) -> datetime:
    return datetime.fromtimestamp(timestamp, UTC)


def _credits(value: str | None) -> int | None:
    """A credit count from a response header, or None if it is missing or not a number."""
    try:
        return int(float(value)) if value is not None else None
    except ValueError, OverflowError:
        return None


def _usage_from_cache(entry: object) -> Usage | None:
    if not isinstance(entry, dict):
        return None
    as_of = entry.get("as_of")
    if not isinstance(as_of, int | float):
        return None
    remaining, used, last_cost = (
        value if isinstance(value, int) else None
        for value in (entry.get("remaining"), entry.get("used"), entry.get("last_cost"))
    )
    return Usage(remaining, used, last_cost, _utc(as_of))


def _error_code(response: httpx.Response) -> str | None:
    """The API's own name for an error, when the answer carries one."""
    if not response.is_error:
        return None
    try:
        body: object = response.json()
    except ValueError:
        return None
    code = body.get("error_code") if isinstance(body, dict) else None
    return code if isinstance(code, str) and _ERROR_CODE.fullmatch(code) else None


def _decode(response: httpx.Response, path: str, code: str | None) -> object:
    """The JSON of a good answer. The API's own message is left out of every error."""
    status = response.status_code
    if code == QUOTA_ERROR:
        raise OddsQuotaError("The Odds API quota for this month is used up")
    if code in KEY_ERRORS or (code is None and status == httpx.codes.UNAUTHORIZED):
        raise OddsKeyError(
            f"The Odds API did not accept the API key ({code or f'HTTP {status}'}). "
            f"Check {API_KEY_SETTING} in .env."
        )
    if code in NOT_FOUND_ERRORS or status == httpx.codes.NOT_FOUND:
        raise OddsNotFoundError(f"The Odds API has nothing at {path}")
    if response.is_error:
        detail = f" ({code})" if code else ""
        raise OddsError(f"The Odds API answered HTTP {status} for {path}{detail}")
    try:
        data: object = response.json()
    except ValueError as error:
        raise OddsError(f"The Odds API's answer for {path} was not JSON") from error
    return data


def _retry_after(response: httpx.Response) -> float | None:
    """How long to wait before asking again, when the answer says or implies it."""
    try:
        seconds = float(response.headers.get("Retry-After", ""))
    except ValueError:
        if response.status_code == httpx.codes.TOO_MANY_REQUESTS:
            return RATE_LIMIT_WAIT
        return None
    return min(max(seconds, 0.0), MAX_RETRY_AFTER)


def _parse[T](adapter: TypeAdapter[T], data: object, what: str) -> T:
    try:
        return adapter.validate_python(data)
    except ValidationError as error:
        # The message names the fields at fault and leaves the response's values out.
        fields = sorted({".".join(str(part) for part in issue["loc"]) for issue in error.errors()})
        raise OddsError(
            f"The Odds API's {what} response was not in the expected format (fields: "
            f"{', '.join(fields[:5])})"
        ) from None


def _one_game(data: object, fetched_at: datetime, path: str) -> Event:
    """The game in an answer for one, read now or kept. It raises when the provider had none."""
    if data == NO_SUCH_GAME:
        raise OddsNotFoundError(f"The Odds API has nothing at {path}")
    return _to_event(_parse(_EVENT, data, "event odds"), fetched_at)


def _to_event(raw: _Event, fetched_at: datetime) -> Event:
    books = []
    skipped = 0
    for bookmaker in raw.bookmakers:
        markets = []
        for market in bookmaker.markets:
            outcomes = _priced_lines(market.outcomes)
            if not outcomes:
                skipped += 1
                continue
            if len(outcomes) < len(market.outcomes):
                logger.debug(
                    "Left out %d outcomes of %s at %s: lines with a side that has no real price",
                    len(market.outcomes) - len(outcomes),
                    market.key,
                    bookmaker.key,
                )
            markets.append(
                Market(
                    key=market.key,
                    updated=(market.last_update or fetched_at).astimezone(UTC),
                    outcomes=tuple(
                        Outcome(outcome.name, outcome.price, outcome.point, outcome.description)
                        for outcome in outcomes
                    ),
                )
            )
        books.append(BookOdds(bookmaker.key, bookmaker.title or bookmaker.key, tuple(markets)))
    if skipped:
        logger.warning("Skipped %d markets with prices that cannot be used", skipped)
    return Event(
        event_id=raw.id,
        sport=raw.sport_key,
        kickoff=raw.commence_time.astimezone(UTC),
        home_team=raw.home_team,
        away_team=raw.away_team,
        fetched_at=fetched_at,
        books=tuple(books),
        title=raw.sport_title,
    )


# The two sides of a total or of a player's over and under, which share one number. Every
# other side with a number, such as a spread's, pairs with the other side at the opposite one.
_SAME_NUMBER = frozenset({"Over", "Under"})


def _priced_lines(outcomes: Sequence[_Outcome]) -> tuple[_Outcome, ...]:
    """A market's outcomes, less every line with a side that has no real decimal price.

    A fair price is worked out from all of a line's sides together, so one bad price spoils
    its line, which is left out whole and never priced from part of it. Most markets are
    one line, such as a moneyline or a futures field, and are then left out whole. A market
    of alternate lines holds many, and a book can show its furthest ones with a side at no
    real price, as FanDuel shows a near-certain side at 1.0: only those lines go.
    """
    bad = [outcome for outcome in outcomes if not _priced(outcome)]
    return tuple(
        outcome for outcome in outcomes if not any(_same_line(outcome, each) for each in bad)
    )


def _priced(outcome: _Outcome) -> bool:
    return math.isfinite(outcome.price) and outcome.price > 1.0


def _same_line(outcome: _Outcome, bad: _Outcome) -> bool:
    """Whether an outcome is a side of the line `bad` is on, `bad` itself included.

    Sides without a number, such as a moneyline's, are one line, for each player in a prop.
    A side with a number is on a line with its own number, and with the other sides at the
    same number for an over and under, or at the opposite number for a spread.
    """
    if outcome.description != bad.description:
        return False
    if bad.point is None or outcome.point is None:
        return bad.point is None and outcome.point is None
    if outcome.name == bad.name:
        return outcome.point == bad.point
    partner = bad.point if bad.name in _SAME_NUMBER else -bad.point
    return outcome.point == partner
