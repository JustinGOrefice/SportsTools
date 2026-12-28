"""`scripts/matchup_lean.py`: what the chance to win a matchup rests on, taken apart. Every
player, game and season here is made up; no data is read."""

import importlib.util
import math
import random
import sys
from collections.abc import Callable
from concurrent.futures import Future
from pathlib import Path
from types import ModuleType
from typing import Any, Self

import pytest

from sportstools.backtest.command import standard_scoring
from sportstools.backtest.leagues import grade_all
from sportstools.backtest.models import GradedPlayer, WeekReplay
from sportstools.backtest.replay import replay
from sportstools.projections.model import UsageModel
from sportstools.projections.spread import MIN_SAMPLES, Sample, SpreadModel
from tests.backtest.builders import graded, season_dataset

SCRIPT = Path(__file__).parents[1] / "scripts" / "matchup_lean.py"


@pytest.fixture(scope="module")
def script() -> ModuleType:
    spec = importlib.util.spec_from_file_location("matchup_lean_script", SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    # A dataclass looks its module up by name.
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def weeks() -> list[WeekReplay]:
    return replay(season_dataset(), [2025, 2026], standard_scoring(0.5), source=UsageModel)


@pytest.fixture(scope="module")
def table(script: ModuleType, weeks: list[WeekReplay]) -> Any:
    smooth = [player.spread for week in weeks for player in week.players]
    return script.dealt(weeks, smooth, 2, 1, teams=2)


def made_up(script: ModuleType, players: list[GradedPlayer], games: list[tuple[int, int]]) -> Any:
    """A table of one-player lineups, whose calls set the same two players against each other."""
    return script.Table(
        tuple(players),
        tuple(player.spread for player in players),
        tuple(
            script.Game((players[first].season, players[first].week), (first,), (second,))
            for first, second in games
        ),
        tuple(games),
    )


def samples(position: str, projected: float, miss: float, count: int = MIN_SAMPLES) -> list[Sample]:
    """Misses of one size, half of them over and half under."""
    return [
        Sample(position, projected, projected + (miss if at % 2 else -miss)) for at in range(count)
    ]


def test_the_games_and_calls_are_the_ones_the_backtest_grades(
    script: ModuleType, table: Any, weeks: list[WeekReplay]
) -> None:
    ours = grade_all(weeks, teams=2, leagues=2, seed=1)
    games = script.tell_games(table, table.points, table.spreads)
    calls = script.tell_calls(table, table.points, table.spreads)

    assert len(games) == len(ours.matchups) > 0
    for mine, theirs in zip(games, ours.matchups, strict=True):
        assert mine.when == theirs.when
        assert mine.confidence == pytest.approx(theirs.confidence)
        assert mine.gap == pytest.approx(theirs.gap)
        assert mine.spread == pytest.approx(theirs.spread)
        assert mine.outcome == theirs.outcome
    assert len(calls) == len(ours.calls) > 0
    for mine, call in zip(calls, ours.calls, strict=True):
        assert mine.when == call.when
        assert mine.confidence == pytest.approx(call.confidence)
        assert mine.outcome == call.outcome


def test_a_comparison_is_told_from_the_side_its_gap_favours(script: ModuleType) -> None:
    behind = script.tell((2026, 1), -3.0, 4.0, -1.0)
    assert behind.gap == pytest.approx(3.0)
    assert behind.confidence > 0.5
    assert behind.outcome == 1.0
    assert script.tell((2026, 1), 3.0, 4.0, -1.0).outcome == 0.0
    assert script.tell((2026, 1), 3.0, 4.0, 0.0).outcome == 0.5


def test_merging_moves_each_table_s_places_past_the_players_before_it(script: ModuleType) -> None:
    one = made_up(script, [graded("a"), graded("b")], [(0, 1)])
    two = made_up(script, [graded("c"), graded("d", projected=12.0)], [(1, 0)])
    both = script.merge([one, two])

    assert [player.player_id for player in both.players] == ["a", "b", "c", "d"]
    assert [(game.first, game.second) for game in both.games] == [((0,), (1,)), ((3,), (2,))]
    assert both.calls == ((0, 1), (3, 2))
    assert both.starts == {0: 1, 1: 1, 2: 1, 3: 1}


def test_the_smooth_spread_runs_straight_between_the_steps(script: ModuleType) -> None:
    past = samples("WR", 8.0, 4.0) + samples("WR", 12.0, 6.0)
    smooth = script.SmoothSpread(past)

    assert smooth.spread("WR", 8.0) == pytest.approx(4.0)
    assert smooth.spread("WR", 12.0) == pytest.approx(6.0)
    # Halfway, the mean square miss is halfway between 16 and 36.
    assert smooth.spread("WR", 10.0) == pytest.approx(math.sqrt(26.0))
    # Flat past either end.
    assert smooth.spread("WR", 1.0) == pytest.approx(4.0)
    assert smooth.spread("WR", 30.0) == pytest.approx(6.0)


def test_the_smooth_spread_borrows_as_the_tool_does_with_too_few_misses(
    script: ModuleType,
) -> None:
    past = samples("WR", 8.0, 4.0) + samples("WR", 12.0, 9.0, count=4) + samples("TE", 6.0, 3.0, 4)
    smooth = script.SmoothSpread(past)

    # The step with four misses is left out, so the one below it holds.
    assert smooth.spread("WR", 14.0) == pytest.approx(4.0)
    assert smooth.spread("TE", 6.0) == pytest.approx(SpreadModel(past).typical_miss("TE", 6.0))


def test_a_miss_twice_the_spread_counts_two(script: ModuleType) -> None:
    players = [
        graded("a", week=week, actual=10.0 + way * 10.0) for week in (1, 2) for way in (1, -1)
    ]
    table = made_up(script, players, [(0, 1), (2, 3)])

    found = script.miss_size(table, table.spreads, {0: 1.0, 1: 1.0, 2: 1.0, 3: 1.0})
    assert found.value == pytest.approx(2.0)
    assert found.margin == pytest.approx(0.0)
    assert str(found) == "2.00 ± 0.00"
    assert script.miss_size(table, table.spreads, {}) is None


def test_the_halves_of_a_step(script: ModuleType) -> None:
    assert [script.upper_half(points) for points in (5.0, 7.4, 7.5, 9.9, 10.0)] == [
        False,
        False,
        True,
        True,
        False,
    ]
    assert script.lower_half(6.0)
    # The last group has no upper edge, so it has no halves.
    assert not script.upper_half(23.0)
    assert not script.lower_half(23.0)


def narrowed(share: float, weeks: range, season: int = 2026) -> list[GradedPlayer]:
    """Receivers whose scores hold `share` of what they are projected apart, round 10."""
    return [
        graded(
            f"{season}-{week}-{projected}",
            "WR",
            season=season,
            week=week,
            projected=projected,
            actual=9.0 + share * (projected - 10.0),
        )
        for week in weeks
        for projected in (6.0, 9.0, 12.0, 15.0)
    ]


def test_the_slope_is_the_share_of_a_projected_difference_that_was_there(
    script: ModuleType,
) -> None:
    players = narrowed(0.6, range(1, 5))
    table = made_up(script, players, [(at, at + 1) for at in range(0, len(players), 2)])

    found = script.slope(table, "WR")
    assert found.value == pytest.approx(0.6)
    assert script.slope(table, "TE") is None
    # The line through the starters' averages: 9 at a projection of 10.
    start, steep = script.fitted_line(table, "WR")
    assert start + steep * 10.0 == pytest.approx(9.0)
    assert script.fitted_line(table, "TE") == (0.0, 1.0)


def test_a_player_who_never_starts_does_not_count_in_the_slope(script: ModuleType) -> None:
    players = [*narrowed(1.0, range(1, 3)), graded("bench", "WR", week=1, projected=1.0, actual=40)]
    table = made_up(script, players, [(at, at + 1) for at in range(0, 8, 2)])
    assert script.slope(table, "WR").value == pytest.approx(1.0)


def test_the_thirds_split_the_starts_by_projection(script: ModuleType) -> None:
    players = [
        graded(f"{week}-{points}", "WR", week=week, projected=points, actual=points + miss)
        for week in (1, 2)
        for points, miss in ((6.0, 1.0), (9.0, 0.0), (15.0, -3.0))
    ]
    table = made_up(script, players, [(0, 1), (2, 3), (4, 5)])
    found = script.thirds(table, "WR")

    assert [one.value for one in found] == pytest.approx([1.0, 0.0, -3.0])
    assert [script._cell(one) for one in found] == ["+1.00 ± 0.00", "+0.00 ± 0.00", "-3.00 ± 0.00"]
    assert script.thirds(table, "TE") == [None, None, None]
    assert script._cell(None) == "none"


def test_a_last_game_is_set_against_the_games_before_it(script: ModuleType) -> None:
    def game(season: int, week: int, scored: float) -> GradedPlayer:
        return graded("a", "WR", season=season, week=week, actual=scored)

    # Out of order, as a merged table need not be sorted by player.
    players = [game(2026, 2, 99.0), *(game(2025, week, 4.0 + week) for week in (1, 2, 3))]
    players += [game(2026, 1, 20.0), game(2024, 1, 500.0)]
    table = made_up(script, players, [(0, 1)])

    # Before 2026's week 2: 5, 6 and 7 last season, then 20. The season before that is out,
    # and no earlier game has three before its last.
    assert script.last_games(table) == {0: pytest.approx(20.0 - 6.0)}


def test_the_lean_on_the_last_game_holds_the_projection_level(script: ModuleType) -> None:
    rng = random.Random(2)  # noqa: S311 - made-up games
    players, last = [], {}
    for at in range(400):
        above = rng.uniform(-10.0, 10.0)
        # A projection that rose with the last game, and a score that did not follow all of it.
        projected = 12.0 + 0.3 * above + rng.uniform(-3.0, 3.0)
        actual = projected - 0.2 * above
        players.append(graded(str(at), "WR", week=1 + at // 40, projected=projected, actual=actual))
        last[at] = above
    table = made_up(script, players, [(at, at + 1) for at in range(0, 400, 2)])

    assert script.last_game_lean(table, "WR", last).value == pytest.approx(-0.2)
    assert script.last_game_lean(table, "RB", last) is None
    assert script.last_game_lean(table, "WR", {}) is None


def test_only_the_positions_with_a_line_are_corrected(script: ModuleType) -> None:
    table = made_up(script, [graded("a", "WR"), graded("b", "RB")], [(0, 1)])
    assert script.corrected(table, {"WR": (2.0, 0.5)}) == pytest.approx([7.0, 10.0])


def test_each_half_is_changed_by_what_the_other_one_fits(script: ModuleType) -> None:
    def half(share: float, season: int) -> Any:
        players = narrowed(share, range(1, 5), season)
        return made_up(script, players, [(at, at + 1) for at in range(0, len(players), 2)])

    halves = (half(0.5, 2019), half(1.0, 2020))
    change = script.Change("receivers", ("WR",))
    told, widened = script.tried(change, halves, script.tell_games)

    # The first half's gaps of 3 points are read off the second's line, which keeps them, and
    # the second's off the first's, which halves them.
    assert [one.gap for one in told if one.when[0] == 2019] == pytest.approx([3.0] * 8)
    assert [one.gap for one in told if one.when[0] == 2020] == pytest.approx([1.5] * 8)
    assert widened == (1.0, 1.0)


def test_smooth_and_widened_spreads_are_put_in(
    script: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    def half(season: int) -> Any:
        players = [graded("a", season=season, projected=12.0), graded("b", season=season)]
        game = script.Game((season, 5), (0,), (1,))
        return script.Table(tuple(players), (3.0, 4.0), (game,), ((0, 1),))

    halves = (half(2019), half(2020))
    smooth, _ = script.tried(script.Change("s", smooth=True), halves, script.tell_calls)
    assert [one.spread for one in smooth] == pytest.approx([5.0, 5.0])

    fits = {2019: 1.1, 2020: 1.3}
    monkeypatch.setattr(script, "_widening", lambda table: fits[table.players[0].season])
    wide, widened = script.tried(script.Change("w", widen=True), halves, script.tell_games)
    # Each half's spread, 5 for each player, is widened by the other's fit.
    assert widened == (1.3, 1.1)
    assert [one.spread for one in wide] == pytest.approx(
        [1.3 * math.hypot(5.0, 5.0), 1.1 * math.hypot(5.0, 5.0)]
    )


def test_a_long_tail_makes_calls_fit_a_narrower_spread_than_lineups(script: ModuleType) -> None:
    """Misses with a long upper tail: two players come out in order more often than a normal
    curve says, and sums of eight hardly do."""
    rng = random.Random(4)  # noqa: S311 - made-up misses
    players = []
    for week in range(1, 19):
        for at in range(160):
            projected = 8.0 + (at % 9)
            players.append(
                graded(
                    f"{week}-{at}",
                    week=week,
                    projected=projected,
                    spread=6.0,
                    actual=projected + 6.0 * (rng.expovariate(1.0) ** 1.5 - 1.33),
                )
            )
    games = []
    for start in range(0, len(players), 16):
        # Set apart by projection, so that every game has a favourite.
        group = sorted(range(start, start + 16), key=lambda at: -players[at].projected)
        games.append(script.Game((2026, players[start].week), tuple(group[:8]), tuple(group[8:])))
    calls = tuple((game.first[at], game.second[at]) for game in games for at in range(8))
    table = script.Table(tuple(players), tuple(p.spread for p in players), tuple(games), calls)

    drawn = [script.redraw(table, seed) for seed in range(3)]
    assert sum(one.calls for one in drawn) / 3 < 0.93
    assert sum(one.games for one in drawn) / 3 > sum(one.calls for one in drawn) / 3
    assert script.redraw(table, 0) == drawn[0]


def test_standard_misses_average_nothing_and_have_a_size_of_one(script: ModuleType) -> None:
    found = script._standard([1.0, 2.0, 6.0])
    assert sum(found) == pytest.approx(0.0)
    assert sum(miss * miss for miss in found) / 3 == pytest.approx(1.0)
    assert script._standard([2.0, 2.0]) == [0.0, 0.0]


class InlinePool:
    """Runs each job where it is submitted, in place of other processes."""

    def __init__(self, workers: int) -> None:
        self.workers = workers

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_: object) -> None:
        return None

    def submit(self, job: Callable[..., Any], *args: Any) -> Future[Any]:
        done: Future[Any] = Future()
        done.set_result(job(*args))
        return done


def test_main_replays_each_season_and_prints_every_part(
    script: ModuleType,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    loaded = []

    def load_dataset(seasons: list[int], *_: object) -> Any:
        loaded.append(seasons)
        return season_dataset((2024, 2025, 2026))

    monkeypatch.setattr(script, "load_dataset", load_dataset)
    monkeypatch.setattr(script, "ProcessPoolExecutor", InlinePool)
    monkeypatch.setattr(script, "REDRAWS", 2)
    # Four made-up teams of seven players fill two lineups with some left to call on.
    monkeypatch.setattr(script, "DEFAULT_TEAMS", 2)
    argv = ["--first", "2025", "--fit-last", "2025", "--last", "2026", "--leagues", "2"]
    script.main([*argv, "--cache-dir", str(tmp_path)])

    printed = capsys.readouterr().out
    assert loaded == [[2024, 2025], [2025, 2026]]
    assert printed.startswith("The usage model, standard, with 0.5 points for each reception, ")
    assert "2025 to 2026: 12 weeks, 2 made-up leagues a week of 2 teams, seed 1." in printed
    for part in (
        "The chance to win as it is",
        "How far players missed, over the spread stated",
        "How much of a projected difference",
        "How far starters finished from their projections",
        "each point his last game was above",
        "the misses drawn again 2 times",
        "The chance to win with each change",
        "The start/sit calls with each change",
    ):
        assert part in printed
    rows = printed.splitlines()
    for change in script.CHANGES:
        assert sum(row.startswith(f"  {change.name} ") for row in rows) == 2


def test_the_smooth_spreads_come_from_the_weeks_before(
    script: ModuleType, monkeypatch: pytest.MonkeyPatch, weeks: list[WeekReplay]
) -> None:
    seen: list[tuple[int, int]] = []

    def backtest(_: object, __: object, ___: object, when: list[tuple[int, int]]) -> list[Sample]:
        seen.extend(when)
        return samples("WR", 8.0, 4.0)

    monkeypatch.setattr(script, "backtest", backtest)
    season = [week for week in weeks if week.season == 2026]
    found = script.smooth_spreads(season_dataset(), 2026, standard_scoring(0.5), season)

    assert len(found) == sum(len(week.players) for week in season)
    # Last season from week 4, then each week of this one once it is over, each asked for once.
    assert seen == [(2025, 4), (2025, 5), (2025, 6), (2026, 4), (2026, 5)]


@pytest.mark.parametrize(
    ("argv", "error"),
    [
        (["--first", "2020", "--fit-last", "2019"], "--fit-last must be from --first"),
        (["--fit-last", "2026", "--last", "2026"], "--fit-last must be from --first"),
        (["--leagues", "0", "--last", "2026"], "--leagues and --workers must be at least 1"),
        (["--workers", "0", "--last", "2026"], "--leagues and --workers must be at least 1"),
    ],
)
def test_main_refuses_choices_it_cannot_run(
    script: ModuleType, capsys: pytest.CaptureFixture[str], argv: list[str], error: str
) -> None:
    with pytest.raises(SystemExit):
        script.main(argv)
    assert error in capsys.readouterr().err
