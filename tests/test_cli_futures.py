"""The futures command, run against a stand-in for The Odds API with made-up prices."""

from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx
import pytest

from sportstools import cli
from sportstools.cli import main
from sportstools.config import Settings
from sportstools.odds.futures_check import render_books, render_competitions
from sportstools.odds.models import Competition, Event, Usage
from tests.odds.fakes import (
    API_KEY,
    FUTURES,
    FUTURES_PATH,
    FakeOddsApi,
    error_json,
    futures_json,
    sports_json,
)

EASTERN = ZoneInfo("America/New_York")
NOW = datetime(2026, 12, 10, 21, 0, tzinfo=UTC).astimezone(EASTERN)


@pytest.fixture(autouse=True)
def thursday(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cli, "current_time", lambda: NOW)


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(sleeper_username=None, cache_dir=tmp_path / "cache", odds_api_key=API_KEY)


def fake_api() -> FakeOddsApi:
    fake = FakeOddsApi()
    fake.now = NOW.timestamp()
    fake.routes = {"/sports": sports_json(), FUTURES_PATH: futures_json()}
    return fake


def test_futures_lists_the_competitions_for_free(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = fake_api()

    assert main(["futures"], settings=settings, odds=fake.client()) == 0

    out = capsys.readouterr().out
    assert f"  {FUTURES}: NFL Super Bowl Winner (American Football)" in out
    assert "  golf_masters_tournament_winner: Masters Tournament Winner (Golf)" in out
    # The NFL's games have no futures, so the sport itself is not listed.
    assert "  americanfootball_nfl:" not in out
    assert "Listing them costs nothing" in out
    assert "for 1 credit." in out
    assert fake.used == 0


def test_futures_reads_one_competition_and_names_its_books(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = fake_api()

    assert main(["futures", FUTURES], settings=settings, odds=fake.client()) == 0

    out = capsys.readouterr().out
    assert "NFL Super Bowl Winner, played from Sun Feb 7 2027: 3 outcomes in its field" in out
    assert "  FanDuel: 3 outcomes, the whole field" in out
    assert "  DraftKings: no futures price" in out
    assert "  BetMGM: 3 outcomes, the whole field" in out
    assert "  LowVig.ag: 2 outcomes, 1 of the field missing" in out
    assert "The read cost 1 credit, 499 left this month." in out
    assert fake.used == 1


def test_futures_says_when_no_book_prices_the_competition(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = fake_api()
    fake.routes[FUTURES_PATH] = []

    assert main(["futures", FUTURES], settings=settings, odds=fake.client()) == 0

    assert f"No book read prices futures on {FUTURES} at the moment." in capsys.readouterr().out


def test_futures_reports_an_error_from_the_api(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = fake_api()
    fake.failures.append(httpx.Response(401, json=error_json("INVALID_KEY")))

    assert main(["futures"], settings=settings, odds=fake.client()) == 1

    assert capsys.readouterr().err.startswith("error: ")


class Unlisted:
    """An odds provider that cannot list its competitions."""

    def events(self, sport: str) -> list[Event]:
        return []

    def odds(self, sport: str, markets: Sequence[str], books: Sequence[str]) -> list[Event]:
        return []

    def event_odds(
        self, sport: str, event_id: str, markets: Sequence[str], books: Sequence[str]
    ) -> Event:
        raise NotImplementedError

    def usage(self) -> Usage | None:
        return None


def test_futures_needs_a_provider_that_lists_competitions(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["futures"], settings=settings, odds=Unlisted()) == 1

    assert "does not list its competitions" in capsys.readouterr().err


def test_render_competitions_says_when_none_has_futures() -> None:
    games = Competition("americanfootball_nfl", "NFL", "American Football", False, True)

    found = render_competitions([games])

    assert found == "The Odds API lists no competition with futures in season."


def test_render_competitions_names_a_competition_with_no_sport() -> None:
    found = render_competitions([Competition("made_up_winner", "Made-up Winner", "", True, True)])

    assert "  made_up_winner: Made-up Winner (no sport given)" in found


def test_render_books_leaves_out_a_cost_it_was_not_told() -> None:
    usage = Usage(remaining=None, used=None, last_cost=2, as_of=NOW)

    with_cost = render_books(FUTURES, [], usage, NOW)
    without = render_books(FUTURES, [], None, NOW)

    assert with_cost.endswith("The read cost 2 credits.")
    assert "The read cost" not in without
