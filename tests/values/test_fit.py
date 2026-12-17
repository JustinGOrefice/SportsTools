import sys
from collections.abc import Iterator, Mapping, Sequence
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from sportstools.cli import main
from sportstools.config import Settings
from sportstools.values.ages import MIN_PLAYERS, AgeStep
from sportstools.values.fit import load_steps, render_steps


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


def test_load_steps_fit_the_seasons_asked_for(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    nflverse = FakeNflverse(monkeypatch)

    steps = load_steps(2023, 2024, tmp_path)

    assert nflverse.seasons == [2023, 2024]
    assert nflverse.config == {"cache_mode": "filesystem", "cache_dir": tmp_path}
    # Born on 1 January 2000, so 23 as 2023 starts.
    step = steps["WR"][23]
    assert (step.players, step.factor) == (1, pytest.approx(12.75 / 12))


def test_render_steps_mark_the_kept_ages() -> None:
    steps = {
        "WR": {
            25: AgeStep("WR", 25, MIN_PLAYERS, 0.7361, 0.0123),
            21: AgeStep("WR", 21, 3, 0.9, 0.2),
        }
    }

    assert render_steps(steps, 1999, 2025).splitlines()[4:] == [
        "Position  Age  Seasons  Factor  Error  Kept",
        "WR         21        3   0.900  0.200",
        "WR         25       40   0.736  0.012  yes",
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
    assert "WR         23        1   1.062    inf" in out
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
