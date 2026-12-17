"""The check-estimate command, run against a stand-in for The Odds API with made-up prices."""

from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx
import pytest

from sportstools import cli
from sportstools.cli import main
from sportstools.config import Settings
from tests.odds.fakes import API_KEY, SPORT, FakeOddsApi, error_json
from tests.odds.test_estimate_check import fake_api, odds_requests

EASTERN = ZoneInfo("America/New_York")
NOW = datetime(2026, 12, 10, 21, 0, tzinfo=UTC).astimezone(EASTERN)


@pytest.fixture(autouse=True)
def thursday(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cli, "current_time", lambda: NOW)


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(sleeper_username=None, cache_dir=tmp_path / "cache", odds_api_key=API_KEY)


def test_check_estimate_reads_within_the_cap_and_reports(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = fake_api(30)

    assert main(["check-estimate"], settings=settings, odds=fake.client()) == 0

    out = capsys.readouterr().out
    # Twenty games at two credits each is the 40 allowed by default.
    assert (
        f"Read 20 games of {SPORT}: 10 for player_reception_yds, 10 for player_receptions." in out
    )
    assert "Credits used: 40, of the 40 allowed." in out
    assert len(odds_requests(fake)) == 20
    assert fake.used == 40


def test_check_estimate_takes_its_sport_markets_and_limits(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = FakeOddsApi()
    fake.now = NOW.timestamp()
    nba = "basketball_nba"
    fake.routes[f"/sports/{nba}/events"] = []

    args = [
        "check-estimate",
        "--sport",
        nba,
        "--markets",
        "player_points_alternate",
        "player_points",
        "--max-credits",
        "6",
        "--max-games",
        "3",
    ]
    assert main(args, settings=settings, odds=fake.client()) == 0

    out = capsys.readouterr().out
    assert f"Read 0 games of {nba}: 0 for player_points." in out
    assert "Credits used: 0, of the 6 allowed." in out


@pytest.mark.parametrize(
    "args",
    [["--markets", "h2h"], ["--max-credits", "0"], ["--max-games", "none"]],
)
def test_check_estimate_refuses_what_it_cannot_read(
    args: list[str], settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit):
        main(["check-estimate", *args], settings=settings, odds=fake_api(1).client())
    assert "check-estimate: error" in capsys.readouterr().err


def test_check_estimate_reports_a_rejected_key(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = fake_api(1)
    fake.failures.append(httpx.Response(401, json=error_json("INVALID_KEY")))

    assert main(["check-estimate"], settings=settings, odds=fake.client()) == 1

    assert "did not accept the API key" in capsys.readouterr().err
