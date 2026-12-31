"""An engine and a service over the made-up league, for the web service's tests.

Nothing here is real league data, and nothing calls an outside service.
"""

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
from fastapi.testclient import TestClient

from sportstools.api.app import create_app
from sportstools.api.engine import FIRST_SEASON, Engine
from sportstools.api.login import LEAST_COST, Login, hash_password, parse_hash
from sportstools.api.reports import BETS_PAGE
from sportstools.bets.steps import COMMANDS, Steps
from sportstools.config import Settings
from sportstools.projections.history import PastSeasons
from sportstools.projections.models import Dataset, Schedule
from sportstools.projections.sources import BASELINE
from sportstools.sleeper import SleeperClient
from sportstools.smart_bets.pushes import PushChances
from sportstools.store import Store
from tests.fakes import USER_ID, FakeSleeper, clock_at
from tests.markets import write_markets
from tests.waivers.builders import waiver_dataset

# The Thursday before week 15's games, which kick off on Sunday 2026-12-20.
NOW = datetime(2026, 12, 17, 12, tzinfo=UTC)


class Recorder:
    """Counts what an engine asks for, and hands it the made-up league and results."""

    def __init__(self, sleeper: FakeSleeper, schedule: Schedule | None = None) -> None:
        self.sleeper = sleeper
        self.refreshes: list[bool] = []
        self.seasons: list[list[int]] = []
        self.schedule_reads: list[int] = []
        self.schedule = schedule or waiver_dataset().schedule
        self.now = NOW
        # When the clients fetch what they fetch, the player list among it. None is the
        # time on the clock of the machine running the tests.
        self.fetched: datetime | None = None

    @contextmanager
    def clients(self, refresh: bool) -> Iterator[SleeperClient]:
        self.refreshes.append(refresh)
        clock = {} if self.fetched is None else {"clock": clock_at(self.fetched)}
        with self.sleeper.client(**clock) as client:
            yield client

    def datasets(self, seasons: list[int]) -> Dataset:
        self.seasons.append(seasons)
        return waiver_dataset()

    def schedules(self, season: int) -> Schedule:
        """The schedule alone, which the engine reads only when Sleeper's week does not say
        where the season stands."""
        self.schedule_reads.append(season)
        return self.schedule

    def clock(self) -> datetime:
        return self.now


class ReviewRecorder(Recorder):
    """Hands the engine the results it is given, for a review, in place of the waiver tests'."""

    def __init__(self, sleeper: FakeSleeper, dataset: Dataset) -> None:
        super().__init__(sleeper, dataset.schedule)
        self.dataset = dataset

    def datasets(self, seasons: list[int]) -> Dataset:
        self.seasons.append(seasons)
        return self.dataset


def leagues_path(season: int) -> str:
    return f"/user/{USER_ID}/leagues/nfl/{season}"


def leagues_from(sleeper: FakeSleeper, season: int = 2026) -> FakeSleeper:
    """The fake Sleeper with no leagues of the user's before `season`.

    A review asks for the user's leagues of every season back to the first.
    """
    for year in range(FIRST_SEASON, season):
        sleeper.routes[leagues_path(year)] = []
    return sleeper


def make_settings(
    tmp_path: Path, username: str | None = "test_manager", **overrides: Any
) -> Settings:
    """Settings whose every file is in the test's own folder.

    The promotions, the bet log and the bankroll rules default to names in the working
    directory, which in a clone of the repository is where the owner's real ones are. A
    test must never read those, so each is pointed at a file the test makes or leaves out.
    Nothing names a data directory, so no test writes to the owner's store. The figures
    the tests check were worked out with the baseline's projections, so it is named here.
    The Pennsylvania markets list is a made-up one with every market the tests read.
    """
    values: dict[str, Any] = {
        "markets_file": write_markets(tmp_path / "pa-markets.toml"),
        "sleeper_username": username,
        "projection_source": BASELINE,
        "cache_dir": tmp_path / "cache",
        "promos_file": tmp_path / "promos.toml",
        "bets_file": tmp_path / "bets.csv",
        "bankroll_file": tmp_path / "bankroll.toml",
    }
    return Settings(**(values | overrides))


def make_engine(recorder: Recorder, settings: Settings, **stand_ins: Any) -> Engine:
    return Engine(
        settings,
        clients=recorder.clients,
        datasets=recorder.datasets,
        schedules=recorder.schedules,
        clock=recorder.clock,
        # Nothing is known of the players' earlier seasons, or of the past games a push's
        # chance is taken from, unless a test says otherwise.
        **({"past": PastSeasons, "pushes": lambda _: PushChances([])} | stand_ins),
    )


def make_client(engine: Engine, web_dir: Path | None = None, **options: Any) -> TestClient:
    """A browser on this machine: the test client asks for the host `localhost`."""
    return TestClient(create_app(engine, web_dir=web_dir, **options), base_url="http://localhost")


# What the web app sends with every POST. A request without it is refused.
FROM_APP = {"X-SportsTools": "1"}

# The steps a line about the bet log can name, the longest first: a step that starts
# another, as `bets close` starts `bets close --props`, is swapped after it.
_STEPS = ("needs", "close_props", "close", "match_rest", "settle")


def on_the_page(line: str, steps: Steps = BETS_PAGE) -> str:
    """A line the command line prints about the bet log, as the web app says it: each step
    named by the page's button or form, as `steps` names them, where the command line names
    its command. The rest of the line is the command line's, word for word."""
    for step in _STEPS:
        line = line.replace(getattr(COMMANDS, step), getattr(steps, step))
    return line


# A made-up password, and a hash of it made at the least cost read, so the tests run fast.
PASSWORD = "made-up horse battery staple"  # noqa: S105 - made up for the tests
PASSWORD_HASH = hash_password(PASSWORD, cost=LEAST_COST)

# Where a phone on the owner's network reaches the service, over https.
ON_NETWORK = "https://192.0.2.10:8443"


def make_login(store: Store | None = None, clock: Callable[[], datetime] = lambda: NOW) -> Login:
    """The login for the made-up password, at a time the test sets."""
    return Login(parse_hash(PASSWORD_HASH), store, clock=clock)


def network_client(
    engine: Engine, login: Login | None = None, web_dir: Path | None = None
) -> TestClient:
    """A device on the owner's network, which the service asks for the password."""
    app = create_app(engine, web_dir=web_dir, allowed_hosts=["*"], login=login or make_login())
    return TestClient(app, base_url=ON_NETWORK)


def log_in(client: TestClient, password: str = PASSWORD) -> httpx.Response:
    """Log in as the web app does."""
    return client.post("/api/login", json={"password": password}, headers=FROM_APP)
