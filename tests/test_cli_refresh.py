"""`sportstools refresh`, with and without `--watch`, against the fake Sleeper. Every player
here is made up."""

import json
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest

from sportstools import cli
from sportstools.cli import main
from sportstools.config import Settings
from sportstools.promos.models import PENNSYLVANIA
from sportstools.services import FOLDER, PLAYERS
from sportstools.sleeper import SleeperClient, command
from sportstools.sleeper.cache import FileCache
from tests.fakes import FakeSleeper
from tests.test_cli_alerts_watch import Clock

# Twenty minutes before the lineup alerts' check for week 15's 1 PM games.
SET_TIME = datetime(2026, 12, 20, 11, 40, tzinfo=PENNSYLVANIA)


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    # The list needs no Sleeper account.
    return Settings(sleeper_username=None, cache_dir=tmp_path / "cache")


def client_at(sleeper: FakeSleeper, settings: Settings, clock: Clock) -> SleeperClient:
    """A client of the fake Sleeper on the settings' cache, on the test's clock."""
    return sleeper.client(
        cache=FileCache(settings.cache_dir, clock=lambda: clock().timestamp()),
        clock=lambda: clock().timestamp(),
    )


def refresh(
    sleeper: FakeSleeper,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    clock: Clock,
    *argv: str,
) -> int:
    monkeypatch.setattr(cli, "current_time", clock)
    monkeypatch.setattr(cli, "pause", clock.sleep)
    return main(["refresh", *argv], settings=settings, client=client_at(sleeper, settings, clock))


def test_refresh_fetches_the_list_once_a_day_has_passed(
    sleeper: FakeSleeper,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    clock = Clock(SET_TIME, SET_TIME)
    code = refresh(sleeper, settings, monkeypatch, clock)
    assert code == 0
    fetched = "Fetched Sleeper's player list at Sun Dec 20, 11:40 AM EST.\n"
    assert capsys.readouterr() == (fetched, "")

    clock.now += timedelta(hours=23)
    code = refresh(sleeper, settings, monkeypatch, clock)
    assert code == 0
    assert capsys.readouterr().out == (
        "Sleeper's player list was fetched at Sun Dec 20, 11:40 AM EST, under a day ago. "
        "Sleeper asks for it at most once a day, so it can be fetched again from Mon Dec 21, "
        "11:40 AM EST.\n"
    )
    assert sleeper.requests == ["/players/nfl"]


def test_refresh_says_when_sleeper_cannot_give_the_list(
    sleeper: FakeSleeper,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    sleeper.failures = [httpx.Response(503)] * 4

    code = refresh(sleeper, settings, monkeypatch, Clock(SET_TIME, SET_TIME))

    assert code == 1
    assert capsys.readouterr() == (
        "",
        "error: Sleeper did not answer /players/nfl after 4 attempts (HTTP 503)\n",
    )


def test_the_watch_fetches_the_list_at_the_set_time_until_stopped(
    sleeper: FakeSleeper,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    clock = Clock(SET_TIME - timedelta(days=1), SET_TIME)
    # The list fetched a day before, as the watch fetched it then.
    client_at(sleeper, settings, clock).refresh_players()
    clock.now = SET_TIME - timedelta(hours=1)

    code = refresh(sleeper, settings, monkeypatch, clock, "--watch")

    assert code == 0
    assert capsys.readouterr().out == (
        "Fetching Sleeper's player list once a day at 11:40 AM EST, never within 24 hours of "
        "the last fetch, while Sleeper says there are NFL games. Stop with Ctrl+C.\n"
        "Sleeper's player list was fetched at Sat Dec 19, 11:40 AM EST. Next fetch at Sun Dec "
        "20, 11:40 AM EST.\n"
        "Fetched Sleeper's player list at Sun Dec 20, 11:40 AM EST.\n"
        "Sleeper's player list was fetched at Sun Dec 20, 11:40 AM EST. Next fetch at Mon Dec "
        "21, 11:40 AM EST.\n"
        "Stopped watching.\n"
    )
    assert sleeper.requests == ["/players/nfl", "/state/nfl", "/players/nfl"]


def test_the_watch_takes_the_time_of_its_fetch(
    sleeper: FakeSleeper,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    clock = Clock(SET_TIME, SET_TIME + timedelta(minutes=30))

    code = refresh(sleeper, settings, monkeypatch, clock, "--watch", "--at", "16:05")

    assert code == 0
    out = capsys.readouterr().out
    assert out.startswith("Fetching Sleeper's player list once a day at 4:05 PM EST,")
    # Without a list, it fetches one at once, and the next at 4:05 PM the next day.
    assert "Next fetch at Mon Dec 21, 4:05 PM EST.\n" in out


def test_at_goes_with_watch(settings: Settings, capsys: pytest.CaptureFixture[str]) -> None:
    code = main(["refresh", "--at", "11:50"], settings=settings)

    assert code == 2
    assert capsys.readouterr().err == (
        "error: --at is the time of each day's fetch, so it goes with --watch.\n"
    )


@pytest.mark.parametrize("text", ["24:00", "11:60", "11", "noon", "11:5", "-1:30"])
def test_at_is_a_time_of_day(
    settings: Settings, capsys: pytest.CaptureFixture[str], text: str
) -> None:
    with pytest.raises(SystemExit) as stopped:
        main(["refresh", "--watch", "--at", text], settings=settings)

    assert stopped.value.code == 2
    assert "expected a time of day as HH:MM, on the 24-hour clock, such as 11:40" in (
        capsys.readouterr().err
    )


def test_refresh_opens_and_closes_its_own_client_on_the_settings_cache(
    sleeper: FakeSleeper,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    opened: list[SleeperClient] = []

    def open_client(**kwargs: Any) -> SleeperClient:
        client = sleeper.client(**kwargs)
        opened.append(client)
        return client

    monkeypatch.setattr(command, "SleeperClient", open_client)
    monkeypatch.setattr(cli, "current_time", lambda: SET_TIME)

    code = main(["refresh"], settings=settings)

    assert code == 0
    assert capsys.readouterr().out.startswith("Fetched Sleeper's player list at ")
    # The list is in the settings' cache, where every other command reads it.
    fetched_at = sleeper.client(cache=FileCache(settings.cache_dir)).players_fetched_at()
    assert fetched_at is not None
    # It closed its client once it was done.
    (client,) = opened
    with pytest.raises(RuntimeError, match="closed"):
        client.state()


def test_the_watch_keeps_a_record_until_it_is_stopped(
    sleeper: FakeSleeper, settings: Settings, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    settings = replace(settings, data_dir=tmp_path / "data")
    record = tmp_path / "data" / FOLDER / f"{PLAYERS}.json"
    clock = Clock(SET_TIME, SET_TIME + timedelta(minutes=40))
    kept: list[dict[str, str]] = []

    def pause(seconds: float) -> None:
        kept.append(json.loads(record.read_text(encoding="utf-8")))
        clock.sleep(seconds)

    monkeypatch.setattr(cli, "current_time", clock)
    monkeypatch.setattr(cli, "pause", pause)
    client = client_at(sleeper, settings, clock)
    code = main(["refresh", "--watch"], settings=settings, client=client)
    left = record.exists()

    assert code == 0
    # At once after the fetch, then every half hour.
    assert [(one["looked"][11:16], one["due"][11:16]) for one in kept] == [
        ("16:40", "16:40"),
        ("16:40", "17:10"),
        ("17:10", "17:40"),
    ]
    assert left is False
