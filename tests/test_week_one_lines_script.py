"""`scripts/week_one_lines.py`: how it measures the constants `projections/lines.py` reads
betting lines with. Every player, team and game here is made up; no data is read."""

import importlib.util
import math
import statistics
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from sportstools.projections.lines import poisson_mean
from sportstools.projections.models import Dataset, GameLog, Schedule
from sportstools.sleeper.models import ScoringSettings

SCRIPT = Path(__file__).parents[1] / "scripts" / "week_one_lines.py"


@pytest.fixture(scope="module")
def script() -> ModuleType:
    spec = importlib.util.spec_from_file_location("week_one_lines_script", SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    # A dataclass looks its module up by name.
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def played(
    week: int, share: float | None, team: str = "KC", season: int = 2026, **stats: float
) -> GameLog:
    return GameLog(season, week, team, "DAL", stats, snap_share=share)


def dataset(logs: Mapping[str, Sequence[GameLog]], positions: Mapping[str, str]) -> Dataset:
    return Dataset(logs, positions, Schedule([]))


def kicker(points: Sequence[float], season: int = 2026, team: str = "KC") -> list[GameLog]:
    """A kicker's games, each with the plain kicking points given, from extra points alone."""
    return [
        GameLog(season, week, team, "DAL", {"xpm": value, "xpa": value})
        for week, value in enumerate(points, 1)
    ]


def test_a_players_role_is_his_rank_in_his_teams_game_before(script: ModuleType) -> None:
    logs = {
        "wide-a": [played(1, 0.9, rec_yd=10.0), played(2, 0.5, rec_yd=20.0), played(3, 0.8)],
        "wide-b": [played(1, 0.7), played(2, 0.9), played(3, 0.6)],
        # He took no snap in week 2, so that game is not his, and he had no role in week 3.
        "wide-c": [played(1, 0.2), played(2, 0.0), played(3, 0.4)],
        "back-a": [played(2, 0.6), played(3, 0.6)],
        "kicker-a": [played(2, None), played(3, None)],
    }
    positions = {"wide-a": "WR", "wide-b": "WR", "wide-c": "WR", "back-a": "RB", "kicker-a": "K"}

    games = script.role_games(dataset(logs, positions), 2026, 2026)

    found = {(game.player_id, game.week): game.rank for game in games}
    # Week 1 has no game before it, and the back had no game in week 1.
    assert found == {
        ("wide-a", 2): 1,
        ("wide-b", 2): 2,
        ("wide-a", 3): 2,
        ("wide-b", 3): 1,
        ("back-a", 3): 1,
    }
    assert next(game for game in games if game.week == 2).stats == {"rec_yd": 20.0}


def test_only_the_seasons_asked_for_are_measured(script: ModuleType) -> None:
    logs = {"wide-a": [played(1, 0.9, season=2025), played(2, 0.9, season=2025)]}

    assert script.role_games(dataset(logs, {"wide-a": "WR"}), 2026, 2026) == []
    assert len(script.role_games(dataset(logs, {"wide-a": "WR"}), 2025, 2026)) == 1


def test_a_season_in_a_role_is_its_games_in_order(script: ModuleType) -> None:
    game = script.RoleGame
    games = [
        game("wide-a", 2026, 3, "WR", 1, {"rush_td": 1.0, "rec_td": 1.0}),
        game("wide-a", 2026, 2, "WR", 2, {"rec_td": 1.0}),
        game("wide-a", 2026, 4, "WR", 4, {"rec_td": 3.0}),
        game("wide-a", 2025, 2, "WR", 1, {}),
        game("back-a", 2026, 2, "RB", 1, {"rush_td": 1.0}),
    ]

    seasons = script.seasons_of(games, script.WR1_3, ("rush_td", "rec_td"))

    assert sorted(seasons) == [[0.0], [1.0, 2.0]]


def test_a_quantile_lies_between_the_two_nearest_values(script: ModuleType) -> None:
    assert script.quantile([0.0, 10.0], 0.5) == pytest.approx(5.0)
    assert script.quantile([0.0, 10.0, 20.0], 0.25) == pytest.approx(5.0)
    assert script.quantile([4.0], 0.6) == pytest.approx(4.0)


def test_a_yards_shape_is_each_game_over_its_seasons_median(script: ModuleType) -> None:
    season = [50.0, 100.0, 100.0, 100.0, 100.0, 100.0, 100.0, 150.0]
    # Too short, and a median of nothing, which cannot be divided by.
    shape = script.yard_shape([season, [10.0] * 7, [0.0] * 8])

    assert shape.seasons == 1
    assert shape.games == 8
    assert shape.quantiles == pytest.approx((1.0, 1.0, 1.0, 1.0, 1.0))
    assert script.yard_shape([]).quantiles == ()


def test_the_mean_less_the_median_is_measured_on_alternate_games(script: ModuleType) -> None:
    season = [0.0, 10.0, 10.0, 10.0, 10.0, 10.0, 10.0, 10.0, 10.0, 40.0, 10.0, 40.0]

    halves, gap = script.yard_offset([season, [10.0] * 11])

    # The odd games are 0, 10, 10, 10, 10, 10 and the even ones 10, 10, 10, 10, 40, 40.
    odd = statistics.mean(season[0::2]) - statistics.median(season[0::2])
    even = statistics.mean(season[1::2]) - statistics.median(season[1::2])
    assert halves == 2
    assert gap == pytest.approx((odd + even) / 2)
    assert script.yard_offset([]) == (0, 0.0)


def test_a_catches_read_is_the_poisson_means_over_the_actual_ones(script: ModuleType) -> None:
    season = [2.0] * 4 + [4.0] * 4

    counted, ratio = script.catches_read([season, [5.0] * 7])

    # The median is 3, so lines of 3.5 and 2.5: each is gone over in half the games.
    expected = (poisson_mean(4, 0.5) + poisson_mean(3, 0.5)) / (2 * 3.0)
    assert counted == 1
    assert ratio == pytest.approx(expected)
    assert math.isnan(script.catches_read([])[1])


def test_a_touchdown_read_is_made_in_groups_by_the_other_games(script: ModuleType) -> None:
    season = [0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 2.0]

    found = script.touchdown_read([season, [1.0] * 6], (10.0,))

    mean = 3.0 / 7.0
    assert found.games == 7
    assert found.from_one == pytest.approx(-math.log(1.0 - 2.0 / 7.0) / mean)
    assert found.from_two == pytest.approx(poisson_mean(2, 1.0 / 7.0) / mean)
    # Nobody scored 3 here.
    assert math.isnan(found.from_three)


def test_a_read_from_three_or_more_is_also_made_on_the_high_groups_alone(
    script: ModuleType,
) -> None:
    low = [0.0, 1.0, 1.0, 1.0, 1.0, 1.0, 3.0]
    high = [2.0, 2.0, 3.0, 3.0, 2.0, 2.0, 4.0]

    found = script.touchdown_read([low, high], (1.75,), 1.75)

    # Every game of the first is in the group below 1.75, and every game of the second above.
    low_read = poisson_mean(3, 1.0 / 7.0)
    high_read = poisson_mean(3, 3.0 / 7.0)
    assert found.from_three == pytest.approx(
        (low_read + high_read) / (statistics.mean(low) + statistics.mean(high))
    )
    assert found.from_three_high == pytest.approx(high_read / statistics.mean(high))
    # With no `high`, no group is high.
    assert math.isnan(script.touchdown_read([low, high], (1.75,)).from_three_high)


def test_games_are_grouped_by_the_players_mean_in_his_other_games(script: ModuleType) -> None:
    season = [0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 1.0]

    together = script.touchdown_read([season], (10.0,))
    apart = script.touchdown_read([season], (0.1, 1.0))

    # In one group, he scored in 1 of 7 games, at a mean of 1/7.
    assert together.from_one == pytest.approx(-math.log(6.0 / 7.0) * 7.0)
    # Split by his mean in his other games, 1/6 where he did not score and 0 where he did,
    # the game he scored in is alone in its group, where every game scored, and the others
    # are in one where none did: neither gives a chance to read.
    assert apart.games == 7
    assert math.isnan(apart.from_one)
    assert math.isnan(apart.from_two)
    assert math.isnan(script.touchdown_read([], (1.0,)).from_one)


def test_a_teams_place_kicker_is_kept_and_a_kickoff_specialist_left_out(
    script: ModuleType,
) -> None:
    logs = {
        "kicker-a": kicker([7.0, 0.0]),
        # He kicked off beside the place kicker in week 1, and was KC's only kicker in week 3.
        "kicker-b": [
            GameLog(2026, 1, "KC", "DAL", {}),
            GameLog(2026, 3, "KC", "DAL", {}),
        ],
        "kicker-c": kicker([5.0], season=2024),
        "wide-a": [played(1, 0.9, xpm=1.0)],
    }
    positions = {"kicker-a": "K", "kicker-b": "K", "kicker-c": "K", "wide-a": "WR"}

    games = script.kicker_games(dataset(logs, positions), 2025, 2026)

    assert sorted((game.player_id, game.week) for game in games) == [
        ("kicker-a", 1),
        ("kicker-a", 2),
        ("kicker-b", 3),
    ]


def test_plain_kicking_points_are_three_a_field_goal_and_one_an_extra_point(
    script: ModuleType,
) -> None:
    game = script.KickerGame("kicker-a", 2026, 1, {"fgm": 2.0, "xpm": 3.0, "fgm_50_59": 1.0})

    assert game.plain == pytest.approx(9.0)


def test_the_shares_are_of_games_on_each_number_of_points(script: ModuleType) -> None:
    games = [
        script.KickerGame("kicker-a", 2026, week, {"xpm": value})
        for week, value in enumerate([5.0, 5.0, 6.0, 12.0], 1)
    ]

    shares = script.kicking_shares(games)

    assert shares == {5: 0.5, 6: 0.25, 7: 0.0, 8: 0.0, 9: 0.0}
    assert script.kicking_shares([]) == dict.fromkeys(script.KICK_POINTS, 0.0)


def test_the_kicking_offset_is_a_straight_line_in_the_line(script: ModuleType) -> None:
    # Half his games are 4 points and half 10, so every line from 4.5 to 9.5 is even, and
    # his mean of 7 is 7 less the line above it.
    logs = {"kicker-a": kicker([4.0, 10.0] * 4), "kicker-b": kicker([4.0] * 7, team="DAL")}
    games = script.kicker_games(dataset(logs, {"kicker-a": "K", "kicker-b": "K"}), 2026, 2026)

    fit = script.kicking_offsets(games)

    assert fit.rows == 6
    assert fit.slope == pytest.approx(-1.0)
    assert fit.level == pytest.approx(-0.5)
    assert [line for line, *_ in fit.lines] == [4.5, 5.5, 6.5, 7.5, 8.5, 9.5]
    for line, count, mean, left in fit.lines:
        assert count == 1
        assert mean == pytest.approx(7.0 - line)
        assert left == pytest.approx(0.0)


def test_a_line_off_even_is_moved_by_its_chance_at_the_density(script: ModuleType) -> None:
    # He went over every line from 4.5 to 8.5 in 6 of 10 games, at a mean of 7.
    values = [4.0] * 4 + [9.0] * 6
    games = script.kicker_games(
        dataset({"kicker-a": kicker(values)}, {"kicker-a": "K"}), 2026, 2026
    )

    fit = script.kicking_offsets(games, density=0.5)

    # A 60% chance at 0.5 a point moves each line up 0.2 points.
    assert fit.rows == 5
    assert fit.slope == pytest.approx(-1.0)
    assert fit.level == pytest.approx(7.0 - 7.5 - 0.2)


def test_one_line_near_even_is_too_few_to_fit(script: ModuleType) -> None:
    values = [4.0] * 4 + [5.0] * 4
    games = script.kicker_games(
        dataset({"kicker-a": kicker(values)}, {"kicker-a": "K"}), 2026, 2026
    )

    fit = script.kicking_offsets(games)

    assert fit.rows == 1
    assert math.isnan(fit.level)
    assert math.isnan(fit.slope)
    assert fit.lines == ()


def test_kickers_points_over_plain_points_are_measured_by_season(script: ModuleType) -> None:
    scoring = ScoringSettings({"fgm": 3.0, "xpm": 1.0, "fgm_50_59": 2.0})
    games = [
        script.KickerGame("kicker-a", 2026, 1, {"fgm": 2.0, "xpm": 2.0, "fgm_50_59": 1.0}),
        script.KickerGame("kicker-a", 2026, 2, {"xpm": 2.0}),
        script.KickerGame("kicker-a", 2025, 1, {"fgm": 1.0}),
        script.KickerGame("kicker-a", 2024, 1, {}),
    ]

    ratios = script.kicking_ratios(games, scoring)

    assert ratios == pytest.approx({2025: 1.0, 2026: 12.0 / 10.0})
    assert list(ratios) == [2025, 2026]


def test_the_script_prints_totals_and_never_a_player(
    script: ModuleType,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    logs: dict[str, list[GameLog]] = {
        "wide-a": [
            played(week, 0.9, rec=4.0 + week % 3, rec_yd=50.0 + week) for week in range(1, 15)
        ],
        "back-a": [played(week, 0.7, rush_yd=60.0, rush_td=week % 2) for week in range(1, 15)],
        "kicker-a": kicker([4.0, 10.0] * 7),
    }
    positions = {"wide-a": "WR", "back-a": "RB", "kicker-a": "K"}
    asked: list[Any] = []

    def load(seasons: list[int], *args: object) -> Dataset:
        asked.append((seasons, args[0]))
        return dataset(logs, positions)

    monkeypatch.setattr(script, "load_dataset", load)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "week_one_lines.py",
            "--first",
            "2025",
            "--last",
            "2026",
            "--kickers-from",
            "2026",
            "--cache-dir",
            str(tmp_path),
        ],
    )

    script.main()

    printed = capsys.readouterr().out
    assert asked == [([2025, 2026], tmp_path / "nflverse")]
    assert "nflverse's regular seasons 2025 to 2026" in printed
    assert "lines.py holds" in printed
    assert "Kickers, 2026 to 2026: 14 games" in printed
    for player_id in logs:
        assert player_id not in printed


def test_the_seasons_must_be_in_order(script: ModuleType, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "argv", ["week_one_lines.py", "--first", "2026", "--last", "2025"])

    with pytest.raises(SystemExit):
        script.main()
