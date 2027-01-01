import sys
from collections.abc import Iterator, Mapping, Sequence
from datetime import UTC, date, datetime
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from sportstools import cli
from sportstools.cli import main
from sportstools.config import Settings
from sportstools.values.ages import MIN_PLAYERS, AgeStep, Fit
from sportstools.values.fit import last_finished_season, load_fit, render_fit


class Frame:
    def __init__(self, rows: Sequence[Mapping[str, Any]]) -> None:
        self.rows = rows

    def select(self, *columns: Any) -> Frame:
        return self

    def iter_rows(self, *, named: bool) -> Iterator[Mapping[str, Any]]:
        assert named
        return iter(self.rows)


def stat(player_id: str, season: int, receptions: float) -> dict[str, Any]:
    return {
        "player_id": player_id,
        "position": "WR",
        "season": season,
        "season_type": "REG",
        "receptions": receptions,
        "receiving_yards": 100.0,
    }


class FakeNflverse:
    """Stands in for `nflreadpy`: one receiver, for two seasons."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.seasons: list[int] = []
        self.config: dict[str, Any] = {}
        self.failure: Exception | None = None
        package, config = ModuleType("nflreadpy"), ModuleType("nflreadpy.config")
        package.__dict__.update(
            load_player_stats=self.load_player_stats, load_players=self.load_players
        )
        config.__dict__.update(update_config=self.config.update)
        monkeypatch.setitem(sys.modules, "nflreadpy", package)
        monkeypatch.setitem(sys.modules, "nflreadpy.config", config)

    def load_players(self) -> Frame:
        if self.failure:
            raise self.failure
        return Frame([{"gsis_id": "00-1", "birth_date": "2000-01-01"}])

    def load_player_stats(self, seasons: list[int]) -> Frame:
        self.seasons = seasons
        # 12 points a game in 2023, then 12.75 in each of 2024's 17 games.
        rows = [stat("00-1", 2023, 4) for _ in range(6)]
        rows += [stat("00-1", 2024, 5.5) for _ in range(17)]
        return Frame(rows)


def test_load_fit_fits_the_seasons_asked_for(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    nflverse = FakeNflverse(monkeypatch)

    found = load_fit(2023, 2024, tmp_path)

    assert nflverse.seasons == [2023, 2024]
    assert nflverse.config == {"cache_mode": "filesystem", "cache_dir": tmp_path}
    # Born on 1 January 2000, so 23 as 2023 starts.
    step = found.steps["WR"][23]
    assert (step.players, step.factor) == (1, pytest.approx(12.75 / 12))
    assert (step.survival, step.growth) == (1.0, pytest.approx(12.75 / 12))
    assert found.oldest == {"WR": 24}


def test_render_fit_marks_the_kept_ages_and_the_older_row() -> None:
    found = Fit(
        steps={
            "WR": {
                25: AgeStep("WR", 25, MIN_PLAYERS, 0.7361, 0.0123, 0.95, 0.9, 0.8609),
                21: AgeStep("WR", 21, 3, 0.9, 0.2, 1.0, 1.0, 0.9),
            }
        },
        older={"WR": AgeStep("WR", 26, 41, 0.5, 0.05, 0.8, 0.8, 0.78125)},
        oldest={"WR": 38},
        spreads={"WR": (0.3654, 0.418), "TE": (0.34,)},
    )

    assert render_fit(found, 1999, 2025).splitlines()[9:] == [
        "Position   Age  Seasons  Survival  Growth  Availability  Factor  Error  Kept",
        "WR          21        3     1.000   1.000         0.900   0.900  0.200",
        "WR          25       40     0.950   0.900         0.861   0.736  0.012  yes",
        "WR         26+       41     0.800   0.800         0.781   0.500  0.050  yes",
        "",
        "Oldest age with a season that counts, the last one a player is counted at: WR 38.",
        "",
        "Spread: how far players near the starters were from the points a game carried to each",
        "season ahead, over a replacement player's. The last one goes for every later season.",
        "Kickers' goes by how far their projections moved: scripts/kicker_spread.py fits it.",
        "",
        "Position      1      2      3      4      5",
        "WR        0.365  0.418",
        "TE        0.340",
    ]


def settings(tmp_path: Path) -> Settings:
    return Settings(sleeper_username=None, cache_dir=tmp_path)


def test_the_age_curves_command_prints_the_fit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    FakeNflverse(monkeypatch)

    code = main(["age-curves", "--first", "2023", "--last", "2024"], settings=settings(tmp_path))

    out = capsys.readouterr().out
    assert code == 0
    assert out.startswith("Age curves fitted on nflverse's regular seasons 2023 to 2024.")
    assert "WR          23        1     1.000   1.062         1.000   1.062    inf" in out
    assert out.endswith("Player statistics and birth dates: nflverse (CC BY 4.0).\n")


@pytest.mark.parametrize("seasons", [["--first", "1998"], ["--first", "2025", "--last", "2025"]])
def test_the_age_curves_command_checks_the_seasons(
    seasons: list[str], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["age-curves", *seasons], settings=settings(tmp_path)) == 2
    assert "--first must be 1999 or later" in capsys.readouterr().err


def test_the_age_curves_command_reports_a_failed_download(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    FakeNflverse(monkeypatch).failure = ConnectionError("offline")

    assert main(["age-curves"], settings=settings(tmp_path)) == 1
    assert "Could not load the nflverse data: offline" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("today", "last"),
    [(date(2027, 1, 11), 2025), (date(2027, 1, 12), 2026), (date(2026, 12, 17), 2025)],
)
def test_the_last_finished_season_is_the_one_whose_regular_season_is_over(
    today: date, last: int
) -> None:
    assert last_finished_season(today) == last


def test_the_age_curves_command_refuses_a_season_still_being_played(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(cli, "current_time", lambda: datetime(2026, 12, 17, tzinfo=UTC))

    assert main(["age-curves", "--last", "2026"], settings=settings(tmp_path)) == 2
    assert capsys.readouterr().err == (
        "error: --last must be 2025 or earlier: the 2026 regular season is not over.\n"
    )


def test_the_age_curves_command_goes_by_the_day_in_eastern_time(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    # 9 PM Eastern on 11 January, which is the 12th on a clock in UTC.
    FakeNflverse(monkeypatch)
    monkeypatch.setattr(cli, "current_time", lambda: datetime(2026, 1, 12, 2, tzinfo=UTC))

    code = main(["age-curves", "--last", "2025"], settings=settings(tmp_path))

    err = capsys.readouterr().err
    assert code == 2
    assert "--last must be 2024 or earlier" in err
