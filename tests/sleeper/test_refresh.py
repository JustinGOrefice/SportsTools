"""The player list's daily fetch, with a clock the tests move on in place of sleeping, and the
fake Sleeper. Every player here is made up."""

import logging
from collections.abc import Callable
from datetime import UTC, datetime, time, timedelta
from itertools import pairwise
from pathlib import Path
from typing import Literal

import httpx
import pytest

from sportstools.promos.models import PENNSYLVANIA
from sportstools.sleeper.cache import Cache, FileCache, MemoryCache
from sportstools.sleeper.client import BASE_URL, Refreshed, SleeperClient
from sportstools.sleeper.models import NflState
from sportstools.sleeper.refresh import (
    DAY,
    DEFAULT_AT,
    RECHECK,
    NextFetch,
    PlayersWatch,
    next_fetch,
    time_of_day,
)
from tests.fakes import standard_sleeper

WATCHING = (
    "Fetching Sleeper's player list once a day at 11:40 AM EST, never within 24 hours of the "
    "last fetch, while Sleeper says there are NFL games. Stop with Ctrl+C."
)


def eastern(day: int, hour: int, minute: int = 0, second: int = 0) -> datetime:
    """A time in December 2026 in Pennsylvania. Sunday 20 December is week 15's Sunday."""
    return datetime(2026, 12, day, hour, minute, second, tzinfo=PENNSYLVANIA)


class Harness:
    """The fake Sleeper behind a real client, a cache, and a clock that sleeping moves on.

    Sleeping past `until` stops the watch, as Ctrl+C would. `events` are things that happen
    once the clock reaches their time, such as another command fetching the list.
    """

    def __init__(self, start: datetime, until: datetime, *, cache: Cache | None = None) -> None:
        self.now = start
        self.until = until
        self.sleeper = standard_sleeper()
        self.cache = cache if cache is not None else MemoryCache(clock=self.timestamp)
        self.lines: list[str] = []
        self.sleeps: list[float] = []
        # When the watch's client asked Sleeper for the list.
        self.fetches: list[datetime] = []
        # How many of the next requests for the list Sleeper answers with an error.
        self.failures = 0
        self.events: list[tuple[datetime, Callable[[], object]]] = []

    def timestamp(self) -> float:
        return self.now.timestamp()

    def clock(self) -> datetime:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        moment = (self.now.astimezone(UTC) + timedelta(seconds=seconds)).astimezone(PENNSYLVANIA)
        while self.events and self.events[0][0] <= moment:
            happens, event = self.events.pop(0)
            self.now = happens
            event()
        if moment > self.until:
            raise KeyboardInterrupt
        self.now = moment

    def handler(self, request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/players/nfl"):
            self.fetches.append(self.now)
            if self.failures:
                self.failures -= 1
                return httpx.Response(503)
        return self.sleeper.handler(request)

    def client(self) -> SleeperClient:
        http = httpx.Client(transport=httpx.MockTransport(self.handler), base_url=BASE_URL)
        return SleeperClient(
            http=http, cache=self.cache, clock=self.timestamp, sleep=lambda _: None, max_retries=1
        )

    def fetched_by_another_command(self) -> None:
        """Another command, such as the alerts, fetches the list as it is due."""
        other = self.sleeper.client(cache=self.cache, clock=self.timestamp)
        other.players()

    def stored(self, moment: datetime) -> None:
        """The cache holds a list fetched at `moment`."""
        self.cache.set_json("/players/nfl", '{"101": {"player_id": "101"}}', moment.timestamp())

    def run(self, at: time = DEFAULT_AT) -> list[str]:
        watch = PlayersWatch(
            self.client(), at=at, clock=self.clock, sleep=self.sleep, say=self.lines.append
        )
        with pytest.raises(KeyboardInterrupt):
            watch.run()
        return self.lines


def gaps(fetches: list[datetime]) -> list[timedelta]:
    return [later - earlier for earlier, later in pairwise(fetches)]


@pytest.mark.parametrize(
    ("last", "expected", "kind"),
    [
        # At the set time: the same time the next day.
        (eastern(20, 11, 40), eastern(21, 11, 40), "set"),
        # Earlier in the day: the set time the next day, over 24 hours on.
        (eastern(19, 9), eastern(20, 11, 40), "set"),
        (eastern(22, 0, 30), eastern(23, 11, 40), "set"),
        # A moment after the set time, as the watch wakes: 24 hours on.
        (eastern(20, 11, 40, 30), eastern(21, 11, 40, 30), "set"),
        # Later on a Saturday: 24 hours on, so Sunday's games have a list under a day old.
        (eastern(26, 15), eastern(27, 15), "late"),
        (eastern(20, 11, 41, 1), eastern(21, 11, 41, 1), "late"),
        # Later on a Monday or a Tuesday: the next day's fetch waits for the day after.
        (eastern(21, 15), eastern(23, 11, 40), "back"),
        (eastern(22, 15), eastern(24, 11, 40), "back"),
        (eastern(21, 23, 30), eastern(23, 11, 40), "back"),
        # Later on a Wednesday: Thursday has a game, so it is 24 hours on.
        (eastern(23, 15), eastern(24, 15), "late"),
    ],
)
def test_next_fetch(
    last: datetime, expected: datetime, kind: Literal["set", "late", "back"]
) -> None:
    planned = next_fetch(last, DEFAULT_AT, PENNSYLVANIA)

    assert planned == NextFetch(expected.astimezone(UTC), kind)
    assert planned.at - last.astimezone(UTC) >= DAY


def test_next_fetch_counts_the_hours_as_they_pass_when_the_clocks_change() -> None:
    # The clocks go back an hour on 1 November 2026: the set time is 25 hours on.
    saturday = datetime(2026, 10, 31, 11, 40, tzinfo=PENNSYLVANIA)
    autumn = next_fetch(saturday, DEFAULT_AT, PENNSYLVANIA)
    assert autumn == NextFetch(datetime(2026, 11, 1, 16, 40, tzinfo=UTC), "set")
    # They go forward on 14 March 2027: the set time is 23 hours on, too soon, so the fetch
    # is at 12:40 PM on the Sunday, and moves back later in the week.
    saturday = datetime(2027, 3, 13, 11, 40, tzinfo=PENNSYLVANIA)
    spring = next_fetch(saturday, DEFAULT_AT, PENNSYLVANIA)
    assert spring == NextFetch(datetime(2027, 3, 14, 16, 40, tzinfo=UTC), "late")


@pytest.mark.parametrize(
    ("at", "expected"),
    [(time(11, 40), "11:40 AM"), (time(0, 5), "12:05 AM"), (time(12), "12:00 PM")],
)
def test_time_of_day(at: time, expected: str) -> None:
    assert time_of_day(at) == expected


def test_the_watch_fetches_the_list_each_day_at_the_set_time() -> None:
    harness = Harness(eastern(20, 9), eastern(21, 12))
    harness.stored(eastern(19, 11, 40))

    lines = harness.run()

    assert lines == [
        WATCHING,
        "Sleeper's player list was fetched at Sat Dec 19, 11:40 AM EST. Next fetch at Sun Dec "
        "20, 11:40 AM EST.",
        "Fetched Sleeper's player list at Sun Dec 20, 11:40 AM EST.",
        "Sleeper's player list was fetched at Sun Dec 20, 11:40 AM EST. Next fetch at Mon Dec "
        "21, 11:40 AM EST.",
        "Fetched Sleeper's player list at Mon Dec 21, 11:40 AM EST.",
        "Sleeper's player list was fetched at Mon Dec 21, 11:40 AM EST. Next fetch at Tue Dec "
        "22, 11:40 AM EST.",
    ]
    assert harness.fetches == [eastern(20, 11, 40), eastern(21, 11, 40)]
    # Sleeper is asked whether it is the season before each fetch, as the cache allows.
    assert harness.sleeper.requests == ["/state/nfl", "/players/nfl"] * 2
    # It reads the cache again every 30 minutes while it waits.
    assert max(harness.sleeps) == RECHECK.total_seconds()


def test_the_list_fetched_is_what_every_other_command_reads(tmp_path: Path) -> None:
    harness = Harness(eastern(20, 11), eastern(20, 12))
    harness.cache = FileCache(tmp_path, clock=harness.timestamp)

    harness.run()

    reader = harness.sleeper.client(cache=harness.cache, clock=harness.timestamp)
    players = reader.players()
    assert players["101"].name == "Quinn Backer"
    assert reader.players_as_of == eastern(20, 11)
    assert harness.fetches == [eastern(20, 11)]


def test_without_a_list_the_watch_fetches_one_at_once() -> None:
    harness = Harness(eastern(19, 9), eastern(20, 12))

    lines = harness.run()

    assert lines[1:3] == [
        "Fetched Sleeper's player list at Sat Dec 19, 9:00 AM EST.",
        "Sleeper's player list was fetched at Sat Dec 19, 9:00 AM EST. Next fetch at Sun Dec "
        "20, 11:40 AM EST.",
    ]
    assert harness.fetches == [eastern(19, 9), eastern(20, 11, 40)]


def test_a_later_fetch_is_followed_a_day_on_and_moved_back_on_a_tuesday() -> None:
    # Another command fetched the list at 3 PM on Saturday, while the watch was stopped.
    harness = Harness(eastern(26, 15, 1), eastern(31, 12))
    harness.stored(eastern(26, 15))

    lines = harness.run()

    assert harness.fetches == [
        eastern(27, 15),
        eastern(28, 15),
        # Not on Tuesday, but on Wednesday at the set time, and on each day after.
        eastern(30, 11, 40),
        eastern(31, 11, 40),
    ]
    assert lines[1] == (
        "Sleeper's player list was fetched at Sat Dec 26, 3:00 PM EST. Next fetch at Sun Dec "
        "27, 3:00 PM EST, 24 hours after the last, which was later than 11:40 AM. It moves "
        "back to 11:40 AM on the next Tuesday or Wednesday."
    )
    assert (
        "Sleeper's player list was fetched at Mon Dec 28, 3:00 PM EST. Next fetch at Wed Dec "
        "30, 11:40 AM EST, more than 24 hours after the last, which was later than 11:40 AM, "
        "to move it back to 11:40 AM."
    ) in lines
    assert min(gaps(harness.fetches)) == DAY


def test_the_watch_never_fetches_within_a_day_of_another_command_s_fetch() -> None:
    # The list was fetched early on Sunday, so the next fetch waits for 11:40 on Monday. On
    # Monday morning, the list a day old, another command fetches it first.
    harness = Harness(eastern(20, 9, 30), eastern(22, 12))
    harness.stored(eastern(20, 9))
    harness.events = [(eastern(21, 10), harness.fetched_by_another_command)]

    lines = harness.run()

    assert harness.fetches == [eastern(22, 11, 40)]
    assert (
        "Sleeper's player list was fetched at Mon Dec 21, 10:00 AM EST. Next fetch at Tue Dec "
        "22, 11:40 AM EST."
    ) in lines


def test_a_fetch_that_fails_is_tried_again() -> None:
    harness = Harness(eastern(20, 11), eastern(21, 13))
    harness.stored(eastern(19, 11, 40))
    # Four tries fail, with two requests each.
    harness.failures = 8

    lines = harness.run()

    failed = (
        "Sleeper's player list cannot be fetched now (Sleeper did not answer /players/nfl "
        "after 2 attempts (HTTP 503)), so it is tried again at Sun Dec 20, "
    )
    assert lines[2:7] == [
        f"{failed}11:45 AM EST.",
        f"{failed}11:50 AM EST.",
        f"{failed}12:20 PM EST.",
        f"{failed}12:50 PM EST.",
        "Fetched Sleeper's player list at Sun Dec 20, 12:50 PM EST.",
    ]
    # Three tries 5 minutes apart, then every 30 minutes.
    assert list(dict.fromkeys(harness.fetches)) == [
        eastern(20, 11, 40),
        eastern(20, 11, 45),
        eastern(20, 11, 50),
        eastern(20, 12, 20),
        eastern(20, 12, 50),
        # A day after the fetch that worked, as Monday has a game.
        eastern(21, 12, 50),
    ]


def test_the_watch_fetches_nothing_in_the_offseason() -> None:
    harness = Harness(eastern(19, 9), eastern(21, 12))
    harness.sleeper.routes["/state/nfl"] |= {"season_type": "off"}

    def preseason() -> None:
        harness.sleeper.routes["/state/nfl"] |= {"season_type": "pre"}

    harness.events = [(eastern(20, 20), preseason)]

    lines = harness.run()

    offseason = (
        "Sleeper says it is the offseason, so the player list is not fetched. Sleeper is "
        "asked again each day at 11:40 AM."
    )
    assert lines.count(offseason) == 1
    # Asked at once, and at 11:40 on Saturday and on Sunday, it is the offseason. By 11:40 on
    # Monday it is not.
    assert harness.fetches == [eastern(21, 11, 40)]
    assert harness.sleeper.requests.count("/state/nfl") == 4


def test_a_cache_that_cannot_keep_the_list_never_makes_the_watch_fetch_it_twice_a_day(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    blocked = tmp_path / "cache"
    blocked.write_text("not a directory", encoding="utf-8")
    harness = Harness(eastern(20, 11), eastern(21, 12))
    harness.cache = FileCache(blocked, clock=harness.timestamp)

    with caplog.at_level(logging.WARNING):
        harness.run()

    assert harness.fetches == [eastern(20, 11), eastern(21, 11, 40)]
    assert "Could not write to the cache" in caplog.text


def test_the_watch_takes_another_time() -> None:
    harness = Harness(eastern(20, 9), eastern(20, 12))
    harness.stored(eastern(19, 11, 50))

    lines = harness.run(at=time(11, 50))

    assert lines[0] == WATCHING.replace("11:40", "11:50")
    assert harness.fetches == [eastern(20, 11, 50)]


class Racing:
    """Sleeper as the watch sees it when another command fetches the list between the
    watch reading the cache and asking for the list."""

    def __init__(self) -> None:
        self.asked = 0

    def state(self) -> NflState:
        return NflState(season="2026", season_type="regular", week=15)

    def players_fetched_at(self) -> datetime | None:
        if self.asked:
            return eastern(20, 11, 40, 1)
        return eastern(19, 11, 40)

    def refresh_players(self) -> Refreshed:
        self.asked += 1
        return Refreshed(eastern(20, 11, 40, 1), fetched=False)


def test_a_fetch_another_command_made_first_is_not_made_again() -> None:
    harness = Harness(eastern(20, 11, 30), eastern(20, 12))
    racing = Racing()
    watch = PlayersWatch(racing, clock=harness.clock, sleep=harness.sleep, say=harness.lines.append)

    with pytest.raises(KeyboardInterrupt):
        watch.run()

    assert racing.asked == 1
    assert harness.lines[1:] == [
        "Sleeper's player list was fetched at Sat Dec 19, 11:40 AM EST. Next fetch at Sun Dec "
        "20, 11:40 AM EST.",
        "Sleeper's player list was fetched at Sun Dec 20, 11:40 AM EST. Next fetch at Mon Dec "
        "21, 11:40 AM EST.",
    ]
