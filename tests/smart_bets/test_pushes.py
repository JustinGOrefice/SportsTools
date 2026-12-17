"""The chance of a push on a whole-number line, from made-up past results."""

import sys
from datetime import date
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from sportstools.odds.the_odds_api import NFL
from sportstools.projections.nflverse import NflverseError
from sportstools.sleeper.cache import MemoryCache
from sportstools.smart_bets.pushes import (
    FIRST_SEASON,
    LazyPushes,
    PastGame,
    PushChance,
    PushChances,
    load_push_chances,
    past_games,
    season_of,
    whole,
)


def home_favourite(line: float, margin: int, season: int = 2020) -> PastGame:
    """A made-up game: the home team favoured by `line`, winning by `margin`."""
    return PastGame(season, line, margin, None, 40)


def closed_total(line: float, points: int, season: int = 2020) -> PastGame:
    return PastGame(season, None, 3, line, points)


def test_a_whole_number_is_a_line_a_result_can_land_on() -> None:
    assert whole(3.0)
    assert whole(-7.0)
    assert whole(0.0)
    assert not whole(3.5)
    assert not whole(None)
    assert not whole(float("nan"))


def test_a_spread_pushes_when_the_favourite_wins_by_exactly_the_line() -> None:
    games = [
        home_favourite(3.0, 3),
        home_favourite(3.0, 7),
        # The away team was favoured by 3 and won by 3: home margin -3.
        home_favourite(-3.0, -3),
        # The underdog won by 3, which is not a push on the favourite's line.
        home_favourite(3.0, -3),
    ]

    found = PushChances(games, min_games=4).spread(-3.0)

    assert found == PushChance(0.5, 4, 0.0, 2020, 2020)
    # The underdog's side of the line pushes on the same result.
    assert PushChances(games, min_games=4).spread(3.0) == found


def test_a_spread_of_zero_pushes_on_a_tie() -> None:
    games = [
        PastGame(2020, 0.0, 0, None, 40),
        PastGame(2020, 0.0, 3, None, 40),
        PastGame(2020, -1.0, 0, None, 40),
        PastGame(2020, 6.0, 0, None, 40),
        PastGame(2020, None, 0, None, 40),
    ]

    found = PushChances(games, min_games=3).spread(0.0)

    assert found is not None
    assert (found.probability, found.games, found.reach) == (pytest.approx(2 / 3), 3, 1.0)


def test_the_nearest_games_are_taken_and_a_tie_at_the_last_one_is_kept_whole() -> None:
    games = [
        home_favourite(7.0, 7),
        home_favourite(7.0, 3),
        # Two games half a point out: both are kept, though only one is needed for three.
        home_favourite(6.5, 7),
        home_favourite(7.5, 10),
        # Further out, and not needed.
        home_favourite(10.0, 7, season=2016),
        # A game with no favourite says nothing about a favourite's margin.
        home_favourite(0.0, 7),
    ]

    found = PushChances(games, min_games=3).spread(7.0)

    assert found == PushChance(0.5, 4, 0.5, 2020, 2020)


def test_a_line_with_few_games_near_it_reaches_further_out_and_says_so() -> None:
    games = [home_favourite(3.0, 3, season=2017), home_favourite(14.0, 14, season=2024)]

    found = PushChances(games, min_games=10).spread(14.0)

    assert found == PushChance(0.5, 2, 11.0, 2017, 2024)


def test_a_total_pushes_when_the_points_land_on_it() -> None:
    games = [closed_total(44.0, 44), closed_total(44.0, 41), closed_total(43.5, 44)]

    found = PushChances(games, min_games=2).total(44.0)

    assert found == PushChance(0.5, 2, 0.0, 2020, 2020)


def test_a_line_that_cannot_land_or_has_no_games_has_no_chance() -> None:
    chances = PushChances([home_favourite(3.0, 3)], min_games=1)

    assert chances.spread(3.5) is None
    assert chances.total(44.5) is None
    # No game had a closing total.
    assert chances.total(44.0) is None
    assert PushChances([]).spread(3.0) is None


def test_the_chance_is_for_the_nfl_s_spreads_and_totals_alone() -> None:
    chances = PushChances([home_favourite(3.0, 3), closed_total(44.0, 44)], min_games=1)

    assert chances.chance(NFL, "spreads", -3.0) == chances.spread(3.0)
    assert chances.chance(NFL, "totals", 44.0) == chances.total(44.0)
    assert chances.chance(NFL, "h2h", None) is None
    assert chances.chance(NFL, "player_receptions", 5.0) is None
    assert chances.chance("basketball_nba", "spreads", -3.0) is None


def test_a_chance_rests_on_at_least_one_game() -> None:
    with pytest.raises(ValueError, match="at least one game"):
        PushChances([], min_games=0)


def test_the_season_is_the_one_being_played_or_the_last_one() -> None:
    assert season_of(date(2026, 12, 17)) == 2026
    assert season_of(date(2026, 9, 1)) == 2026
    assert season_of(date(2027, 2, 1)) == 2026


def test_only_finished_games_are_taken_from_the_schedule() -> None:
    rows: list[dict[str, Any]] = [
        {"season": 2020, "home_score": 24, "away_score": 21, "spread_line": 3.0, "total_line": 45},
        {
            "season": 2020,
            "home_score": 20,
            "away_score": 20,
            "spread_line": None,
            "total_line": None,
        },
        # Not played yet.
        {"season": 2026, "home_score": None, "away_score": None, "spread_line": 3.0},
        {"season": None, "home_score": 3, "away_score": 0},
    ]

    assert past_games(rows) == [
        PastGame(2020, 3.0, 3, 45.0, 45),
        PastGame(2020, None, 0, None, 40),
    ]


class FakeFrame:
    def __init__(self, rows: list[dict[str, Any]]) -> None:
        self.rows = rows

    def select(self, *columns: Any) -> FakeFrame:
        return self

    def iter_rows(self, *, named: bool) -> list[dict[str, Any]]:
        return self.rows


class FakeNflreadpy:
    """Stands in for `nflreadpy`, with two made-up games, and records the seasons asked."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch, error: Exception | None = None) -> None:
        self.asked: list[list[int]] = []
        self.error = error
        package, config = ModuleType("nflreadpy"), ModuleType("nflreadpy.config")
        package.load_schedules = self.load_schedules  # type: ignore[attr-defined]
        config.update_config = lambda **_: None  # type: ignore[attr-defined]
        monkeypatch.setitem(sys.modules, "nflreadpy", package)
        monkeypatch.setitem(sys.modules, "nflreadpy.config", config)

    def load_schedules(self, seasons: list[int]) -> FakeFrame:
        self.asked.append(seasons)
        if self.error is not None:
            raise self.error
        return FakeFrame(
            [
                {"season": 2025, "home_score": 27, "away_score": 24, "spread_line": 3.0},
                {"season": 2025, "home_score": 20, "away_score": 13, "spread_line": 3.0},
            ]
        )


def test_the_results_are_read_from_nflverse_once_and_then_kept(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    fake = FakeNflreadpy(monkeypatch)
    cache = MemoryCache()

    first = load_push_chances(tmp_path, cache, date(2026, 12, 17))
    again = load_push_chances(tmp_path, cache, date(2026, 12, 17))

    assert fake.asked == [list(range(FIRST_SEASON, 2027))]
    assert first.games == again.games
    assert again.spread(3.0) == PushChance(0.5, 2, 0.0, 2025, 2025)


def test_a_cache_in_another_shape_is_read_again(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    fake = FakeNflreadpy(monkeypatch)
    cache = MemoryCache()
    cache.set(f"nflverse-pushes:{FIRST_SEASON}-2026", {"version": 1, "games": [[1, 2]]})

    load_push_chances(tmp_path, cache, date(2026, 12, 17))

    assert len(fake.asked) == 1


def test_a_failed_read_says_so(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    FakeNflreadpy(monkeypatch, error=ConnectionError("offline"))

    with pytest.raises(NflverseError, match="offline"):
        load_push_chances(tmp_path, MemoryCache(), date(2026, 12, 17))


def test_the_results_are_read_only_for_a_line_that_can_push_and_only_once() -> None:
    loads: list[int] = []

    def load() -> PushChances:
        loads.append(1)
        return PushChances([home_favourite(3.0, 3)], min_games=1)

    lazy = LazyPushes(load)

    assert lazy.chance(NFL, "spreads", -3.5) is None
    assert lazy.chance(NFL, "h2h", None) is None
    assert lazy.chance("basketball_nba", "spreads", -3.0) is None
    assert lazy.chance(NFL, "player_receptions", 5.0) is None
    assert loads == []
    assert lazy.chance(NFL, "spreads", -3.0) == PushChance(1.0, 1, 0.0, 2020, 2020)
    assert lazy.chance(NFL, "spreads", 3.0) is not None
    assert loads == [1]
    assert lazy.error is None


def test_a_failed_read_is_kept_and_not_tried_again() -> None:
    loads: list[int] = []

    def load() -> PushChances:
        loads.append(1)
        raise NflverseError("Could not load nflverse's results: offline")

    lazy = LazyPushes(load)

    assert lazy.chance(NFL, "totals", 44.0) is None
    assert lazy.chance(NFL, "spreads", 3.0) is None
    assert loads == [1]
    assert lazy.error == "Could not load nflverse's results: offline"
