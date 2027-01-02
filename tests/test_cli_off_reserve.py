"""`waivers` with a player on the reserve list who comes off it next week (#427). Made-up data."""

from pathlib import Path

import pytest

from sportstools import cli
from sportstools.cli import main
from sportstools.config import Settings
from sportstools.projections.sources import BASELINE
from sportstools.waivers.report import ROOM_COUNTED, ROOM_NOT_COUNTED
from tests.fakes import LEAGUE_ID, FakeSleeper
from tests.test_cli_matchups import FRIDAY
from tests.waivers.builders import waiver_dataset, waiver_sleeper


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(
        sleeper_username="test_manager", cache_dir=tmp_path / "cache", projection_source=BASELINE
    )


@pytest.fixture(autouse=True)
def friday(monkeypatch: pytest.MonkeyPatch) -> None:
    """Before week 15's games: once one has kicked off, its players are locked in their slots."""
    monkeypatch.setattr(cli, "current_time", lambda: FRIDAY)


def with_hurt_runner(status: str | None) -> FakeSleeper:
    """The waiver league with an open roster spot, and Hurt Runner on the reserve list as
    `status`. BUF plays in each week counted."""
    fake = waiver_sleeper()
    fake.routes[f"/league/{LEAGUE_ID}/rosters"][0]["players"].remove("109")
    fake.routes["/players/nfl"]["107"] |= {"team": "BUF", "injury_status": status}
    return fake


def waivers(fake: FakeSleeper, settings: Settings) -> None:
    code = main(
        ["waivers", "--league", LEAGUE_ID],
        settings=settings,
        client=fake.client(),
        dataset=waiver_dataset(),
    )
    assert code == 0


@pytest.mark.parametrize("status", [None, "Out"])
def test_a_player_coming_off_the_reserve_list_needs_the_spot_a_pickup_fills(
    settings: Settings, capsys: pytest.CaptureFixture[str], status: str | None
) -> None:
    waivers(with_hurt_runner(status), settings)

    out = capsys.readouterr().out
    assert (
        "Hurt Runner may come off your reserve list in these weeks, and would need a roster "
        "spot. With this move taking the room, the player worth least goes then, which the total "
        "counts at the chance that each is back."
    ) in out


def test_a_fit_player_on_reserve_locks_the_roster_and_his_spot_is_counted(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    waivers(with_hurt_runner(None), settings)

    out = capsys.readouterr().out
    assert "Hurt Runner is on reserve and no longer qualifies for it" in out
    assert ROOM_COUNTED in out
    assert ROOM_NOT_COUNTED not in out


def test_a_suspended_player_on_reserve_is_not_counted(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    waivers(with_hurt_runner("Sus"), settings)

    out = capsys.readouterr().out
    assert "Hurt Runner may come off your reserve list" not in out
