"""A client for Sleeper's documented, read-only API (https://docs.sleeper.com/).

Sleeper allows non-commercial use of this API without a login, asks callers to stay under
1,000 calls a minute and to fetch the player list at most once a day. The client calls
only documented endpoints. ROADMAP.md, "Phase 0 findings", has the terms it works within.
"""

import json
import logging
import math
import re
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from types import TracebackType
from typing import Literal, Self
from urllib.parse import quote, urlencode

import httpx
from pydantic import TypeAdapter, ValidationError

from sportstools import __version__
from sportstools.clock import EASTERN
from sportstools.sleeper.cache import Cache, MemoryCache
from sportstools.sleeper.models import (
    BracketMatch,
    Draft,
    DraftPick,
    League,
    LeagueUser,
    Matchup,
    NflState,
    Player,
    Roster,
    TradedPick,
    Transaction,
    TrendingPlayer,
    User,
)
from sportstools.sleeper.ratelimit import RateLimiter

logger = logging.getLogger(__name__)

BASE_URL = "https://api.sleeper.app/v1"
SPORT = "nfl"

# A tenth of the 1,000 calls a minute Sleeper asks callers to stay under.
MAX_CALLS_PER_MINUTE = 100

MINUTE = 60.0
HOUR = 60 * MINUTE
DAY = 24 * HOUR

# How long a response is reused before it is fetched again, in seconds.
USER_MAX_AGE = DAY
STATE_MAX_AGE = HOUR
LEAGUES_MAX_AGE = HOUR
LEAGUE_MAX_AGE = 15 * MINUTE
LEAGUE_USERS_MAX_AGE = HOUR
ROSTERS_MAX_AGE = 5 * MINUTE
MATCHUPS_MAX_AGE = 5 * MINUTE
BRACKET_MAX_AGE = 5 * MINUTE
TRENDING_MAX_AGE = HOUR
DRAFTS_MAX_AGE = HOUR
DRAFT_PICKS_MAX_AGE = HOUR
# How old a draft's picks may be while the draft assistant follows it as it happens.
LIVE_DRAFT_MAX_AGE = 0.0
# As short as the rosters', because a trade moves both.
TRADED_PICKS_MAX_AGE = 5 * MINUTE
TRANSACTIONS_MAX_AGE = 15 * MINUTE
# Sleeper: the player list "is intended only to be used once per day at most".
PLAYERS_PATH = f"/players/{SPORT}"
PLAYERS_MAX_AGE = DAY
# When the player list is due to be fetched again and Sleeper cannot be reached, a cached
# copy up to this old is used in its place, and the client says so, rather than the run
# stopping. The injury statuses in it are then out of date, which the reports show.
PLAYERS_FALLBACK_MAX_AGE = 7 * DAY
# Where `refresh --watch` keeps the time of its next fetch of the player list, in the cache
# every command shares. Until then the others read the cache's copy, even when it is over a
# day old, rather than fetch it themselves and move the time of day the watch keeps.
PLAYERS_PLAN_KEY = f"{PLAYERS_PATH}#next-fetch"
# How long after its time a planned fetch is still waited for, as the watch makes it.
PLAYERS_PLAN_GRACE = 5 * MINUTE
# The watch plans each fetch under two days after the last, so a plan further on than this
# is not one of its own, and is not waited for.
PLAYERS_PLAN_MAX_GAP = 2 * DAY

RETRY_STATUSES = frozenset({429, 500, 502, 503, 504})
MAX_RETRY_AFTER = 60.0

_USER = TypeAdapter(User)
_LEAGUE = TypeAdapter(League)
_STATE = TypeAdapter(NflState)
_PLAYER = TypeAdapter(Player)
_LEAGUES = TypeAdapter(list[League])
_ROSTERS = TypeAdapter(list[Roster])
_LEAGUE_USERS = TypeAdapter(list[LeagueUser])
_MATCHUPS = TypeAdapter(list[Matchup])
_BRACKET = TypeAdapter(list[BracketMatch])
_TRENDING = TypeAdapter(list[TrendingPlayer])
_DRAFT = TypeAdapter(Draft)
_DRAFTS = TypeAdapter(list[Draft])
_DRAFT_PICKS = TypeAdapter(list[DraftPick])
_TRADED_PICKS = TypeAdapter(list[TradedPick])
_TRANSACTIONS = TypeAdapter(list[Transaction])

# JSON text that holds an object begins with "{", after any whitespace.
_AN_OBJECT = re.compile(r"\s*\{")
# What a player in the player list's text is read as while the text is checked.
_A_PLAYER = object()

NOT_A_PLAYER_LIST = "Sleeper's player list was not in the expected format"
NO_PLAYERS = "Sleeper's player list had no players in it"


class SleeperError(Exception):
    """Sleeper could not be reached, or answered with something unusable."""


class SleeperNotFoundError(SleeperError):
    """Sleeper has no such user or league."""


@dataclass(frozen=True)
class Refreshed:
    """What `SleeperClient.refresh_players` did."""

    # When the player list in the cache was fetched from Sleeper.
    at: datetime
    # Whether it was fetched just now. When the cache's copy is under a day old it is not.
    fetched: bool


class SleeperClient:
    """Reads users, leagues, rosters, matchups, transactions, drafts and players.

    It cannot change anything.
    """

    def __init__(  # noqa: PLR0913 - every argument is an optional, named collaborator
        self,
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
        """Build a client.

        `refresh` skips the cache for everything except the player list, which is still
        fetched at most once a day. What this client has fetched itself it then reads from the
        cache like any other, for as long as it may be kept, so reports built one after
        another over one client, as the weekly digest's are, ask Sleeper once for what they
        share.
        """
        if max_retries < 0:
            raise ValueError("max_retries cannot be negative")
        self._http = http or httpx.Client(
            base_url=BASE_URL,
            timeout=30.0,
            headers={"User-Agent": f"sportstools/{__version__}"},
        )
        self._cache: Cache = cache if cache is not None else MemoryCache()
        self._limiter = limiter or RateLimiter(MAX_CALLS_PER_MINUTE, MINUTE)
        self._max_retries = max_retries
        self._backoff = backoff
        self._refresh = refresh
        # When this client fetched each of the cache's keys it has, which a refresh need not
        # fetch again.
        self._fetched: dict[str, float] = {}
        self._sleep = sleep
        self._clock = clock
        self._players: dict[str, Player] | None = None
        self._players_as_of: datetime | None = None
        self._players_refresh_failed = False

    def close(self) -> None:
        self._http.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self.close()

    def user(self, username_or_id: str) -> User:
        data = self._get(f"/user/{quote(username_or_id, safe='')}", max_age=USER_MAX_AGE)
        if data is None:
            raise SleeperNotFoundError(f"Sleeper has no user named {username_or_id!r}")
        return _parse(_USER, data, "user")

    def leagues(self, user_id: str, season: str) -> list[League]:
        """The user's NFL leagues in a season."""
        path = f"/user/{quote(user_id, safe='')}/leagues/{SPORT}/{quote(season, safe='')}"
        return _parse(_LEAGUES, self._get(path, max_age=LEAGUES_MAX_AGE) or [], "leagues")

    def league(self, league_id: str) -> League:
        data = self._get(self._league_path(league_id), max_age=LEAGUE_MAX_AGE)
        if data is None:
            raise SleeperNotFoundError(f"Sleeper has no league with the id {league_id!r}")
        return _parse(_LEAGUE, data, "league")

    def rosters(self, league_id: str) -> list[Roster]:
        path = f"{self._league_path(league_id)}/rosters"
        return _parse(_ROSTERS, self._get(path, max_age=ROSTERS_MAX_AGE) or [], "rosters")

    def league_users(self, league_id: str) -> list[LeagueUser]:
        path = f"{self._league_path(league_id)}/users"
        data = self._get(path, max_age=LEAGUE_USERS_MAX_AGE) or []
        return _parse(_LEAGUE_USERS, data, "league users")

    def matchups(self, league_id: str, week: int) -> list[Matchup]:
        path = f"{self._league_path(league_id)}/matchups/{week}"
        return _parse(_MATCHUPS, self._get(path, max_age=MATCHUPS_MAX_AGE) or [], "matchups")

    def winners_bracket(self, league_id: str) -> list[BracketMatch]:
        """The playoff bracket for the title, with the games for third and fifth place.

        Empty when Sleeper has none, as for a league without playoffs. Before the playoffs
        Sleeper fills it from the standings as they are.
        """
        path = f"{self._league_path(league_id)}/winners_bracket"
        return _parse(_BRACKET, self._get(path, max_age=BRACKET_MAX_AGE) or [], "playoff bracket")

    def transactions(self, league_id: str, week: int) -> list[Transaction]:
        """The league's trades, waiver claims and free-agent moves in one week."""
        path = f"{self._league_path(league_id)}/transactions/{week}"
        data = self._get(path, max_age=TRANSACTIONS_MAX_AGE) or []
        return _parse(_TRANSACTIONS, data, "transactions")

    def drafts(self, league_id: str) -> list[Draft]:
        """The league's drafts, the latest first. A dynasty league can have several."""
        path = f"{self._league_path(league_id)}/drafts"
        return _parse(_DRAFTS, self._get(path, max_age=DRAFTS_MAX_AGE) or [], "drafts")

    def traded_picks(self, league_id: str) -> list[TradedPick]:
        """Each of the league's picks that has changed hands, with the roster that has it now.

        A pick not listed is still its first owner's. Picks of drafts already held are listed
        too.
        """
        path = f"{self._league_path(league_id)}/traded_picks"
        data = self._get(path, max_age=TRADED_PICKS_MAX_AGE) or []
        return _parse(_TRADED_PICKS, data, "traded picks")

    def draft(self, draft_id: str, *, max_age: float = DRAFTS_MAX_AGE) -> Draft:
        """One draft, with the roster each column of its board began with. `max_age` is how
        old a kept copy may be, in seconds."""
        data = self._get(f"/draft/{quote(draft_id, safe='')}", max_age=max_age)
        if data is None:
            raise SleeperNotFoundError(f"Sleeper has no draft with the id {draft_id!r}")
        return _parse(_DRAFT, data, "draft")

    def draft_picks(
        self, draft_id: str, *, max_age: float = DRAFT_PICKS_MAX_AGE
    ) -> list[DraftPick]:
        """Every pick made in a draft so far. `max_age` is how old a kept copy may be, in
        seconds."""
        path = f"/draft/{quote(draft_id, safe='')}/picks"
        data = self._get(path, max_age=max_age) or []
        return _parse(_DRAFT_PICKS, data, "draft picks")

    def draft_traded_picks(
        self, draft_id: str, *, max_age: float = TRADED_PICKS_MAX_AGE
    ) -> list[TradedPick]:
        """Each of a draft's picks that has changed hands, with the roster that has it now. A
        pick not listed is still its first owner's. `max_age` is how old a kept copy may be,
        in seconds."""
        path = f"/draft/{quote(draft_id, safe='')}/traded_picks"
        data = self._get(path, max_age=max_age) or []
        return _parse(_TRADED_PICKS, data, "traded picks")

    def state(self) -> NflState:
        """The current NFL season and week."""
        data = self._get(f"/state/{SPORT}", max_age=STATE_MAX_AGE)
        return _parse(_STATE, data, "state")

    def players(self) -> dict[str, Player]:
        """Every NFL player, keyed by player id.

        The response is about 5 MB. It is cached for a day, whatever `refresh` says. When
        it is due again and Sleeper cannot give it, or answers with something that is not a
        player list, an older copy from the cache is used, and `players_refresh_failed` says
        so. An answer that is not a player list is never kept. While `refresh --watch` has a
        fetch planned (`plan_players_fetch`), the cache's copy is used until then, even when
        it is over a day old.
        """
        if self._players is None:
            stored_at, data = self._players_entry()
            if not isinstance(data, dict):
                raise SleeperError(NOT_A_PLAYER_LIST)
            self._players = _parse_players(data)
            self._players_as_of = datetime.fromtimestamp(stored_at, UTC)
        return self._players

    @property
    def players_as_of(self) -> datetime | None:
        """When the player list `players` gave was fetched from Sleeper. None before then.

        The injury statuses in it are as of this time.
        """
        return self._players_as_of

    @property
    def players_refresh_failed(self) -> bool:
        """Whether an older copy of the player list was used, as Sleeper could not give it."""
        return self._players_refresh_failed

    def players_fetched_at(self) -> datetime | None:
        """When the player list in the cache was fetched from Sleeper, however long ago.

        It is read without reading the list. None when the cache holds none.
        """
        stored_at = self._cache.stored_at(PLAYERS_PATH)
        return None if stored_at is None else datetime.fromtimestamp(stored_at, UTC)

    def refresh_players(self) -> Refreshed:
        """Fetch the player list again once the cache's copy is a day old, and keep it there.

        The cache keeps it as Sleeper sent it, with the time it was asked for, so the next
        fetch, a day on, is a day after this one. It is checked to hold players, one row at a
        time, but not kept as players, so it takes a small part of the memory that `players`
        does. When the cache's copy is under a day old, nothing is fetched. Raises
        SleeperError when Sleeper cannot give it, or answers with something else, and the
        cache's copy stays as it was.
        """
        now = self._clock()
        stored_at = self._cache.stored_at(PLAYERS_PATH)
        if stored_at is not None and now - stored_at < PLAYERS_MAX_AGE:
            return Refreshed(datetime.fromtimestamp(stored_at, UTC), fetched=False)
        response = _answered(self._respond(PLAYERS_PATH, None), PLAYERS_PATH)
        text = response.text
        _check_players_text(text, PLAYERS_PATH)
        self._cache.set_json(PLAYERS_PATH, text, now)
        return Refreshed(datetime.fromtimestamp(now, UTC), fetched=True)

    def plan_players_fetch(self, at: datetime) -> None:
        """Say that `refresh --watch` fetches the player list next at `at`.

        Until a few minutes after it, `players` in any command sharing the cache reads the
        cache's copy rather than fetch the list, even when the copy is over a day old.
        """
        self._cache.set(PLAYERS_PLAN_KEY, at.timestamp())

    def _players_entry(self) -> tuple[float, object]:
        path = PLAYERS_PATH
        held = self._held_players()
        if held is not None:
            return held
        try:
            return self._get_entry(
                path, max_age=PLAYERS_MAX_AGE, ignore_refresh=True, check=_check_players
            )
        except SleeperError as error:
            older = self._cache.entry(path, PLAYERS_FALLBACK_MAX_AGE)
            if older is None:
                raise
            logger.warning(
                "Could not fetch Sleeper's player list again (%s); using the copy from %s",
                error,
                f"{datetime.fromtimestamp(older[0], EASTERN):%Y-%m-%d %H:%M %Z}",
            )
            self._players_refresh_failed = True
            return older

    def _held_players(self) -> tuple[float, object] | None:
        """The cache's copy of the player list, over a day old, when `refresh --watch` plans
        to fetch it soon. None otherwise, and the list is read or fetched as it always is."""
        stored_at = self._cache.stored_at(PLAYERS_PATH)
        # The plan's own age matters little: the time in it does.
        planned = self._cache.get(PLAYERS_PLAN_KEY, PLAYERS_FALLBACK_MAX_AGE)
        now = self._clock()
        if (
            stored_at is None
            or now - stored_at < PLAYERS_MAX_AGE
            or not isinstance(planned, int | float)
            or now >= planned + PLAYERS_PLAN_GRACE
            or planned - stored_at >= PLAYERS_PLAN_MAX_GAP
        ):
            return None
        return self._cache.entry(PLAYERS_PATH, PLAYERS_FALLBACK_MAX_AGE)

    def trending(
        self, kind: Literal["add", "drop"], *, lookback_hours: int = 24, limit: int = 25
    ) -> list[TrendingPlayer]:
        """The players added or dropped most across Sleeper.

        Sleeper asks for attribution wherever this data is shown.
        """
        data = self._get(
            f"/players/{SPORT}/trending/{kind}",
            params={"lookback_hours": lookback_hours, "limit": limit},
            max_age=TRENDING_MAX_AGE,
        )
        return _parse(_TRENDING, data or [], "trending players")

    @staticmethod
    def _league_path(league_id: str) -> str:
        return f"/league/{quote(league_id, safe='')}"

    def _get(
        self,
        path: str,
        *,
        max_age: float,
        params: Mapping[str, int] | None = None,
        ignore_refresh: bool = False,
    ) -> object:
        return self._get_entry(path, max_age=max_age, params=params, ignore_refresh=ignore_refresh)[
            1
        ]

    def _get_entry(
        self,
        path: str,
        *,
        max_age: float,
        params: Mapping[str, int] | None = None,
        ignore_refresh: bool = False,
        check: Callable[[object], None] | None = None,
    ) -> tuple[float, object]:
        """The response and when it was fetched, from the cache if it holds a recent one.

        `check` raises SleeperError for an answer that cannot be used, which is then not kept
        and leaves the cache's copy as it was.
        """
        key = f"{path}?{urlencode(sorted(params.items()))}" if params else path
        # The oldest copy to take. A refresh takes none from before its own fetch: where the cache
        # could not be written, what it holds is still what another run kept.
        oldest = self._fetched.get(key) if self._refresh and not ignore_refresh else -math.inf
        if oldest is not None:
            cached = self._cache.entry(key, max_age)
            if cached is not None and cached[0] >= oldest:
                return cached
        fetched_at = self._clock()
        data = self._fetch(path, params)
        if check is not None:
            check(data)
        if data is not None:
            self._fetched[key] = self._clock()
            self._cache.set(key, data)
        return fetched_at, data

    def _fetch(self, path: str, params: Mapping[str, int] | None) -> object:
        return _decode(self._respond(path, params), path)

    def _respond(self, path: str, params: Mapping[str, int] | None) -> httpx.Response:
        """Sleeper's answer, once it is one not worth asking again for. Raises SleeperError
        when every attempt failed."""
        failure = ""
        for attempt in range(self._max_retries + 1):
            self._limiter.acquire()
            delay: float | None = None
            try:
                response = self._http.get(path, params=params)
            except httpx.TransportError as error:
                failure = type(error).__name__
            else:
                if response.status_code not in RETRY_STATUSES:
                    return response
                failure = f"HTTP {response.status_code}"
                delay = _retry_after(response)
            if attempt < self._max_retries:
                wait = delay if delay is not None else self._backoff * 2**attempt
                logger.warning("Sleeper request to %s failed (%s); retrying", path, failure)
                self._sleep(wait)
        attempts = self._max_retries + 1
        raise SleeperError(f"Sleeper did not answer {path} after {attempts} attempts ({failure})")


def _answered(response: httpx.Response, path: str) -> httpx.Response:
    """The response, when it is not an error."""
    if response.status_code == httpx.codes.NOT_FOUND:
        raise SleeperNotFoundError(f"Sleeper has nothing at {path}")
    if response.is_error:
        raise SleeperError(f"Sleeper answered HTTP {response.status_code} for {path}")
    return response


def _decode(response: httpx.Response, path: str) -> object:
    try:
        data: object = _answered(response, path).json()
    except ValueError as error:
        raise SleeperError(f"Sleeper's answer for {path} was not JSON") from error
    return data


def _check_players(data: object) -> None:
    """Check that an answer is a player list: an object with a player in it that can be read.

    An empty object, or one that holds an error, would otherwise pass for a league without
    players.
    """
    if not isinstance(data, dict):
        raise SleeperError(NOT_A_PLAYER_LIST)
    if not any(_is_player(row) for row in data.values()):
        raise SleeperError(NO_PLAYERS)


def _check_players_text(text: str, path: str) -> None:
    """Check JSON text as `_check_players` checks an answer, without keeping what is in it."""
    holds_players = False

    def read(pairs: list[tuple[str, object]]) -> object:
        """What an object in the text is read as: `_A_PLAYER`, or nothing."""
        nonlocal holds_players
        # An object is read after those in it, so the last one read is the whole list.
        holds_players = any(value is _A_PLAYER for _, value in pairs)
        return _A_PLAYER if _is_player(dict(pairs)) else None

    try:
        # Each object read is dropped as soon as it is checked, so the check holds little at
        # once, where reading the player list into values takes many times its size.
        json.loads(text, object_pairs_hook=read)
    except ValueError as error:
        raise SleeperError(f"Sleeper's answer for {path} was not JSON") from error
    if _AN_OBJECT.match(text) is None:
        raise SleeperError(NOT_A_PLAYER_LIST)
    if not holds_players:
        raise SleeperError(NO_PLAYERS)


def _is_player(row: object) -> bool:
    try:
        _PLAYER.validate_python(row)
    except ValidationError:
        return False
    return True


def _retry_after(response: httpx.Response) -> float | None:
    """The wait a Retry-After header asks for, when it gives one in seconds."""
    try:
        seconds = float(response.headers.get("Retry-After", ""))
    except ValueError:
        return None
    return min(max(seconds, 0.0), MAX_RETRY_AFTER)


def _parse[T](adapter: TypeAdapter[T], data: object, what: str) -> T:
    try:
        return adapter.validate_python(data)
    except ValidationError as error:
        # The message names the fields at fault and leaves the response's values out.
        fields = sorted({".".join(str(part) for part in issue["loc"]) for issue in error.errors()})
        raise SleeperError(
            f"Sleeper's {what} response was not in the expected format (fields: "
            f"{', '.join(fields[:5])})"
        ) from None


def _parse_players(data: Mapping[str, object]) -> dict[str, Player]:
    """Parse the player list one row at a time, so one odd row does not lose the rest."""
    players: dict[str, Player] = {}
    skipped = 0
    for player_id, row in data.items():
        try:
            players[player_id] = _PLAYER.validate_python(row)
        except ValidationError:
            skipped += 1
    if skipped:
        logger.warning("Skipped %d players that were not in the expected format", skipped)
    return players
