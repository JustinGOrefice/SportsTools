"""The players' last three seasons and their NFL draft, as the draft board reads them. Every
row here is made up."""

import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
from polars.exceptions import ColumnNotFoundError

from sportstools.projections.history import (
    DRAFT_COLUMNS,
    TOTAL_COLUMNS,
    Drafted,
    PastSeasons,
    SeasonTotal,
    load_past_seasons,
    nfl_drafts,
    past_from_json,
    past_to_json,
    season_totals,
)
from sportstools.projections.nflverse import NflverseError
from sportstools.sleeper.cache import MemoryCache
from tests.projections.test_nflverse import FakeFrame

IDS = {"00-1": "101", "00-2": "102", "00-3": "103"}


def total_row(player: str, position: str, season: int = 2026, **fields: Any) -> dict[str, Any]:
    empty = dict.fromkeys(TOTAL_COLUMNS)
    row = {
        "player_id": player,
        "position": position,
        "season": season,
        "recent_team": "KC",
        "games": 17,
    }
    return empty | row | fields


def id_row(sleeper_id: int | None, year: int | None, pick: int | None) -> dict[str, Any]:
    return {
        "gsis_id": f"00-{sleeper_id}",
        "sleeper_id": sleeper_id,
        "draft_year": year,
        "draft_ovr": pick,
    }


def test_a_player_s_seasons_come_latest_first() -> None:
    rows = [
        total_row("00-1", "RB", 2025, games=9, rushing_yards=400, receptions=20),
        # Sleeper's name for the Rams.
        total_row("00-1", "RB", 2026, recent_team="LA", rushing_yards=900, rushing_tds=7),
    ]

    found = season_totals(rows, IDS)["101"]

    assert [(one.season, one.team, one.games) for one in found] == [
        (2026, "LAR", 17),
        (2025, "KC", 9),
    ]
    assert (found[0].stats["rush_yd"], found[0].stats["rush_td"]) == (900, 7)
    assert found[1].stats["rec"] == 20
    # Receptions a league pays a position more for are counted at the position Sleeper gives.
    assert not [name for one in found for name in one.stats if name.startswith("bonus_rec_")]


@pytest.mark.parametrize("position", ["QB", "RB", "WR", "TE", "FB"])
def test_every_position_forecast_has_its_seasons(position: str) -> None:
    # Sleeper lists some of those the statistics have at fullback as running backs.
    found = season_totals([total_row("00-1", position, receiving_yards=300)], IDS)

    (one,) = found["101"]
    assert (one.games, one.stats["rec_yd"]) == (17, 300)


def test_who_is_left_out_of_the_seasons() -> None:
    rows = [
        total_row("00-1", "LB"),
        total_row("00-2", "WR", games=0),
        total_row("00-3", "WR", games=None),
        total_row("00-9", "WR"),
    ]

    assert season_totals(rows, IDS) == {}


def test_a_player_s_nfl_draft_with_no_pick_where_nobody_took_him() -> None:
    rows = [id_row(1, 2027, 5), id_row(2, 2026, None), id_row(3, None, 9), id_row(None, 2027, 8)]

    assert nfl_drafts(rows) == {"1": Drafted(2027, 5), "2": Drafted(2026, None)}


def test_what_is_kept_reads_back_the_same() -> None:
    past = PastSeasons(
        2027,
        {"101": [SeasonTotal(2026, "KC", 17, {"rush_yd": 900.0})]},
        {"101": Drafted(2022, 40), "102": Drafted(2027, None)},
    )

    assert past_from_json(past_to_json(past)) == past


@pytest.mark.parametrize(
    "kept", [None, {}, [], {"season": 2027, "totals": [], "drafted": {}}, {"season": "x"}]
)
def test_what_does_not_read_as_the_seasons_is_nothing(kept: Any) -> None:
    assert past_from_json(kept) is None


class FakeTotals:
    """Stands in for the parts of the `nflreadpy` package the seasons are read with."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.asked: list[tuple[list[int], str]] = []
        self.failure: Exception | None = None
        self.config: dict[str, Any] = {}
        package, config = ModuleType("nflreadpy"), ModuleType("nflreadpy.config")
        package.__dict__.update(
            load_player_stats=self.load_player_stats, load_ff_playerids=self.load_ff_playerids
        )
        config.__dict__.update(update_config=self.config.update)
        monkeypatch.setitem(sys.modules, "nflreadpy", package)
        monkeypatch.setitem(sys.modules, "nflreadpy.config", config)

    def load_player_stats(self, seasons: list[int], summary_level: str) -> FakeFrame:
        self.asked.append((seasons, summary_level))
        if self.failure is not None:
            raise self.failure
        return FakeFrame([total_row("00-101", "RB", receptions=30)])

    def load_ff_playerids(self) -> FakeFrame:
        rows: Sequence[Mapping[str, Any]] = [id_row(101, 2024, 12)]
        return FakeFrame(rows)


def test_the_three_seasons_before_one_are_read_and_kept(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    fake, cache = FakeTotals(monkeypatch), MemoryCache()

    past = load_past_seasons(2027, tmp_path, cache)

    assert fake.asked == [([2024, 2025, 2026], "reg")]
    assert fake.config == {"cache_mode": "filesystem", "cache_dir": tmp_path}
    assert past.season == 2027
    assert past.drafted == {"101": Drafted(2024, 12)}
    (season,) = past.totals["101"]
    assert (season.games, season.stats["rec"]) == (17, 30)
    # Read once, and from the cache the next time.
    assert load_past_seasons(2027, tmp_path, cache) == past
    assert len(fake.asked) == 1


def test_a_failed_download_is_said(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    fake = FakeTotals(monkeypatch)
    fake.failure = ColumnNotFoundError("no such column")

    with pytest.raises(NflverseError, match="Could not load nflverse's past seasons"):
        load_past_seasons(2027, tmp_path, MemoryCache())


def test_only_columns_nflverse_has_are_asked_for() -> None:
    # Its season totals have no week, and a player's last team in place of each game's.
    assert {"recent_team", "games"} <= set(TOTAL_COLUMNS)
    assert not {"week", "team", "opponent_team"} & set(TOTAL_COLUMNS)
    assert DRAFT_COLUMNS[0] == "gsis_id"
