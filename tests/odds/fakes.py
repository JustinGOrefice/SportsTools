"""A stand-in for The Odds API that serves synthetic data in its format.

The games, prices and ids here are made up. Real responses are never committed.
"""

import json
from typing import Any

import httpx

from sportstools.odds.the_odds_api import BASE_URL, TheOddsApiClient

API_KEY = "synthetic-key-not-a-real-one"
SPORT = "americanfootball_nfl"
EVENT_ID = "0123456789abcdef0123456789abcdef"
OTHER_EVENT_ID = "fedcba9876543210fedcba9876543210"

EVENTS_PATH = f"/sports/{SPORT}/events"
ODDS_PATH = f"/sports/{SPORT}/odds"
EVENT_ODDS_PATH = f"/sports/{SPORT}/events/{EVENT_ID}/odds"

KICKOFF = "2026-12-13T18:00:00Z"
LAST_UPDATE = "2026-12-10T15:00:00Z"


def event_json(event_id: str = EVENT_ID, **overrides: Any) -> dict[str, Any]:
    event = {
        "id": event_id,
        "sport_key": SPORT,
        "sport_title": "NFL",
        "commence_time": KICKOFF,
        "home_team": "Kansas City Chiefs",
        "away_team": "Dallas Cowboys",
    }
    return event | overrides


def market_json(key: str, outcomes: list[dict[str, Any]], **overrides: Any) -> dict[str, Any]:
    return {"key": key, "last_update": LAST_UPDATE, "outcomes": outcomes} | overrides


def moneyline_json(home: float = 1.5, away: float = 2.7) -> dict[str, Any]:
    return market_json(
        "h2h",
        [
            {"name": "Kansas City Chiefs", "price": home},
            {"name": "Dallas Cowboys", "price": away},
        ],
    )


def spreads_json() -> dict[str, Any]:
    return market_json(
        "spreads",
        [
            {"name": "Kansas City Chiefs", "price": 1.91, "point": -6.5},
            {"name": "Dallas Cowboys", "price": 1.91, "point": 6.5},
        ],
    )


def whole_spread_json() -> dict[str, Any]:
    """A game with a spread of 3 and a total of 44.5, close enough that the chance of a push on
    the spread, about a tenth, decides which of the two a profit boost goes on."""
    teams = ("Kansas City Chiefs", "Dallas Cowboys")
    books = []
    for key, title, over, under in (
        ("fanduel", "FanDuel", 1.9524, 1.8696),
        ("draftkings", "DraftKings", 1.9709, 1.8772),
    ):
        spread = [
            {"name": name, "price": price, "point": point}
            for name, price, point in zip(teams, (1.9524, 1.8696), (-3.0, 3.0), strict=True)
        ]
        total = [
            {"name": "Over", "price": over, "point": 44.5},
            {"name": "Under", "price": under, "point": 44.5},
        ]
        books.append(
            book_json(key, title, [market_json("spreads", spread), market_json("totals", total)])
        )
    return event_json(bookmakers=books)


def passing_yards_json() -> dict[str, Any]:
    return market_json(
        "player_pass_yds",
        [
            {"name": "Over", "description": "Quinn Backer", "price": 1.87, "point": 251.5},
            {"name": "Under", "description": "Quinn Backer", "price": 1.95, "point": 251.5},
        ],
    )


def book_json(key: str, title: str, markets: list[dict[str, Any]]) -> dict[str, Any]:
    # The Odds API still sends a last_update for each book on this call. It is deprecated.
    return {"key": key, "title": title, "last_update": LAST_UPDATE, "markets": markets}


def odds_json() -> list[dict[str, Any]]:
    """Two games. The first has two books; the second has none yet."""
    return [
        event_json(
            bookmakers=[
                book_json("draftkings", "DraftKings", [moneyline_json(), spreads_json()]),
                book_json("fanduel", "FanDuel", [moneyline_json(1.48, 2.8)]),
            ]
        ),
        event_json(
            OTHER_EVENT_ID,
            home_team="Detroit Lions",
            away_team="Green Bay Packers",
            bookmakers=[],
        ),
    ]


def event_odds_json() -> dict[str, Any]:
    return event_json(
        bookmakers=[{"key": "fanduel", "title": "FanDuel", "markets": [passing_yards_json()]}]
    )


def error_json(code: str) -> dict[str, Any]:
    return {
        "message": "A message from the API, which the client never repeats.",
        "error_code": code,
        "details_url": "https://the-odds-api.com/liveapi/guides/v4/api-error-codes.html",
    }


class FakeOddsApi:
    """Answers requests from `routes`, and records every request it receives."""

    def __init__(self) -> None:
        self.routes: dict[str, Any] = {}
        # The path and query of every request, and the API key each one carried.
        self.requests: list[str] = []
        self.keys: list[str | None] = []
        self.sleeps: list[float] = []
        # Responses or errors to give before the routes are consulted: for one path, by the
        # path, and for any.
        self.failing: dict[str, list[httpx.Response | Exception]] = {}
        self.failures: list[httpx.Response | Exception] = []
        # The quota headers of the next answers.
        self.remaining = 500
        self.used = 0
        self.now = 1_000_000.0
        # Whether a price answer keeps only the markets asked for, as The Odds API's does.
        # Left off, each answers with every market its route has.
        self.only_asked = False

    def handler(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path.removeprefix("/v4")
        self.requests.append(request.url.raw_path.decode().removeprefix("/v4"))
        self.keys.append(request.headers.get("x-api-key"))
        failures = self.failing.get(path) or self.failures
        if failures:
            failure = failures.pop(0)
            if isinstance(failure, Exception):
                raise failure
            return failure
        if path not in self.routes:
            return httpx.Response(404, json=error_json("EVENT_NOT_FOUND"))
        # Listing events and sports is free.
        cost = 0 if path.endswith("/events") or path == "/sports" else self._cost(request)
        self.remaining -= cost
        self.used += cost
        body = self.routes[path]
        if self.only_asked and "markets" in request.url.params:
            body = only_markets(body, set(request.url.params["markets"].split(",")))
        return httpx.Response(
            200,
            content=json.dumps(body),
            headers={
                "Content-Type": "application/json",
                "x-requests-remaining": str(self.remaining),
                "x-requests-used": str(self.used),
                "x-requests-last": str(cost),
            },
        )

    @staticmethod
    def _cost(request: httpx.Request) -> int:
        """One credit for each market, as long as ten books or fewer are named."""
        return len(request.url.params["markets"].split(","))

    def clock(self) -> float:
        return self.now

    def client(self, **kwargs: Any) -> TheOddsApiClient:
        http = httpx.Client(transport=httpx.MockTransport(self.handler), base_url=BASE_URL)
        kwargs.setdefault("clock", self.clock)
        return TheOddsApiClient(API_KEY, http=http, sleep=self.sleeps.append, **kwargs)


def only_markets(body: Any, markets: set[str]) -> Any:
    """A price answer, for a sport's games or for one game, with only `markets` in each book."""

    def game(raw: dict[str, Any]) -> dict[str, Any]:
        books = [
            book | {"markets": [market for market in book["markets"] if market["key"] in markets]}
            for book in raw.get("bookmakers", [])
        ]
        return raw | {"bookmakers": books}

    return [game(raw) for raw in body] if isinstance(body, list) else game(body)


def standard_odds_api() -> FakeOddsApi:
    """A fake Odds API with two NFL games, and prices for the first of them."""
    fake = FakeOddsApi()
    fake.routes = {
        EVENTS_PATH: [
            event_json(),
            event_json(OTHER_EVENT_ID, home_team="Detroit Lions", away_team="Green Bay Packers"),
        ],
        ODDS_PATH: odds_json(),
        EVENT_ODDS_PATH: event_odds_json(),
    }
    return fake


FUTURES = "americanfootball_nfl_super_bowl_winner"
FUTURES_PATH = f"/sports/{FUTURES}/odds"


def sports_json() -> list[dict[str, Any]]:
    """The free list of sports, with a made-up competition that has futures."""
    return [
        {
            "key": SPORT,
            "group": "American Football",
            "title": "NFL",
            "description": "US Football",
            "active": True,
            "has_outrights": False,
        },
        {
            "key": FUTURES,
            "group": "American Football",
            "title": "NFL Super Bowl Winner",
            "description": "Super Bowl Winner 2026/2027",
            "active": True,
            "has_outrights": True,
        },
        {
            "key": "golf_masters_tournament_winner",
            "group": "Golf",
            "title": "Masters Tournament Winner",
            "description": "2027 Winner",
            "active": True,
            "has_outrights": True,
        },
    ]


def outrights_json(*prices: tuple[str, float]) -> dict[str, Any]:
    return market_json("outrights", [{"name": name, "price": price} for name, price in prices])


def futures_json() -> list[dict[str, Any]]:
    """One competition's futures. Two books price the whole field and one leaves part out."""
    field = (("Alpha Team", 3.5), ("Bravo Team", 5.0), ("Charlie Team", 7.0))
    return [
        {
            "id": "abcdef0123456789abcdef0123456789",
            "sport_key": FUTURES,
            "sport_title": "NFL Super Bowl Winner",
            "commence_time": "2027-02-07T23:30:00Z",
            "home_team": None,
            "away_team": None,
            "bookmakers": [
                book_json("fanduel", "FanDuel", [outrights_json(*field)]),
                book_json("betmgm", "BetMGM", [outrights_json(*field)]),
                book_json("lowvig", "LowVig.ag", [outrights_json(*field[:2])]),
            ],
        }
    ]
