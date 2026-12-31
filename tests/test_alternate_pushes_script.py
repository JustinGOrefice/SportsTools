"""`scripts/alternate_pushes.py`: an alternate line's chance of a push, by the line's number and
by its game's own line. Every game and season here is made up; no data is read."""

import importlib.util
import math
import random
import sys
from datetime import date
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from sportstools.sleeper.cache import Cache
from sportstools.smart_bets.pushes import MIN_GAMES, PastGame, PushChance, PushChances

SCRIPT = Path(__file__).parents[1] / "scripts" / "alternate_pushes.py"


@pytest.fixture(scope="module")
def script() -> ModuleType:
    spec = importlib.util.spec_from_file_location("alternate_pushes_script", SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    # A dataclass looks its module up by name.
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def played(spread: float, margin: int, season: int = 2020, points: int = 40) -> PastGame:
    """A made-up game: the home team favoured by `spread`, winning by `margin`."""
    return PastGame(season, spread, margin, 44.0, points)


def seasons_of(count: int, spreads: tuple[float, ...] = (2.0, 9.0)) -> list[PastGame]:
    """Made-up seasons whose winning margins and points spread around their closing lines."""
    # Not for security: the seed only makes the made-up results repeatable.
    rng = random.Random(5)  # noqa: S311
    games = []
    for n in range(count):
        spread, total = rng.choice(spreads) * rng.choice([1, -1]), rng.choice([38.0, 44.5, 51.0])
        margin, points = round(rng.gauss(spread, 5)), round(rng.gauss(total, 5))
        games.append(PastGame(2020 + n % 4, spread, margin, total, points))
    return games


def test_the_defaults_are_the_run_behind_the_choice(script: ModuleType) -> None:
    # At least as many games as the tool counts, and lines up to 14 points off.
    assert (script.MIN_GAMES, script.FURTHEST) == (MIN_GAMES, 14) == (400, 14)


def test_a_season_s_lines_get_their_chances_from_the_other_seasons(script: ModuleType) -> None:
    games = [played(3.0, 3, 2020), played(3.0, 3, 2021), played(3.0, 7, 2022)]

    held = script.HeldOut(games, 2020, min_games=1)

    seasons = [game.season for game in held.chances.games]
    assert seasons == [2021, 2022]
    chance = held.spread(-3.0, -3.0)
    assert chance == PushChance(0.5, 2, 0.0, 2021, 2022)


def test_every_whole_number_near_a_game_s_spread_is_tried_on_each_side(script: ModuleType) -> None:
    # An away favourite of 2.5 that lost by 3, with lines up to 4 points off.
    game = played(-2.5, 3)
    others = [played(2.5, -3, 2021), played(3.0, 3, 2021)]
    held = script.HeldOut([game, *others], 2020, min_games=1)

    tried = script.spread_lines(7, game, held, 4)

    lines = [(each.away, each.side, each.pushed) for each in tried]
    assert lines == [
        (3.5, "underdog gives", False),
        (2.5, "line of 0", False),
        (1.5, "favourite gives", False),
        (0.5, "favourite gives", False),
        (0.5, "favourite gives", False),
        (1.5, "favourite gives", False),
    ]
    assert {(each.game, each.season) for each in tried} == {(7, 2020)}


def test_the_two_ways_count_different_games(script: ModuleType) -> None:
    # The underdog of 7 won by 3: a push for it at -3.
    game = played(7.0, -3)
    others = [played(7.0, -3, 2021), played(7.0, 7, 2021), played(3.0, 3, 2021)]
    held = script.HeldOut([game, *others], 2020, min_games=1)

    tried = script.spread_lines(0, game, held, 14)

    (pushed,) = [each for each in tried if each.pushed]
    assert (pushed.away, pushed.side) == (10.0, "underdog gives")
    # The one game closed at 3 landed on it, and one of the two closed at 7 ended so.
    ways = (pushed.by_line.probability, pushed.by_game.probability)
    assert ways == (1.0, 0.5)


def test_a_game_with_no_favourite_is_tried_for_its_home_team(script: ModuleType) -> None:
    game = played(0.0, -3)
    held = script.HeldOut([game, played(0.0, 3, 2021), played(3.0, 3, 2021)], 2020, min_games=1)

    tried = script.spread_lines(0, game, held, 3)

    (pushed,) = [each for each in tried if each.pushed]
    assert (len(tried), pushed.side, pushed.away) == (7, "no favourite", 3)
    assert pushed.by_game.probability == 0.5


def test_a_total_is_tried_by_its_number_and_by_the_game_s_own(script: ModuleType) -> None:
    game = PastGame(2020, 3.0, 3, 44.5, 42)
    others = [PastGame(2021, 3.0, 3, 44.5, 42), PastGame(2021, 3.0, 3, 42.0, 47)]
    held = script.HeldOut([game, *others], 2020, min_games=1)

    tried = script.total_lines(0, game, held, 3)

    lines = [(each.away, each.side, each.pushed) for each in tried]
    above, below = "above the game's own", "below the game's own"
    assert lines == [
        (2.5, below, True),
        (1.5, below, False),
        (0.5, below, False),
        (0.5, above, False),
        (1.5, above, False),
        (2.5, above, False),
    ]
    first = tried[0]
    assert (first.by_line.probability, first.by_game.probability) == (0.0, 1.0)


def test_a_total_by_its_number_is_the_tool_s_own_chance(script: ModuleType) -> None:
    games = seasons_of(400)
    held = script.HeldOut(games, 2020, min_games=50)
    tool = PushChances([game for game in games if game.season != 2020], min_games=50)

    found = [held.total(line, line) for line in range(35, 55)]

    expected = [tool.total(line) for line in range(35, 55)]
    assert found == expected


def test_a_game_without_a_closing_line_has_no_line_to_try(script: ModuleType) -> None:
    game = PastGame(2020, None, 3, None, 40)
    held = script.HeldOut([played(3.0, 3, 2021)], 2020, min_games=1)
    empty = script.HeldOut([], 2020, min_games=1)

    found = [script.spread_lines(0, game, held), script.total_lines(0, game, held)]
    nothing = [
        script.spread_lines(0, played(3.0, 3), empty),
        script.total_lines(0, played(3.0, 3), empty),
    ]

    assert found == nothing == [[], []]


def test_a_chance_of_zero_that_comes_true_has_a_log_loss_with_an_end(script: ModuleType) -> None:
    never = PushChance(0.0, 400, 0.0, 2015, 2026)

    came_true, did_not = script.log_loss(never, True), script.log_loss(never, False)

    assert came_true == pytest.approx(-math.log(0.5 / 400))
    assert did_not == pytest.approx(-math.log(1 - 0.5 / 400))
    assert (script.brier(never, True), script.brier(never, False)) == (1.0, 0.0)


def test_going_by_the_game_does_better_where_the_margins_follow_its_spread(
    script: ModuleType,
) -> None:
    games = seasons_of(800)
    tried = script.try_lines(games, script.spread_lines, min_games=100)

    found = {each.name: each for each in script.rows(tried, draws=50)}

    # Made-up margins keep to within some 5 points of the spread, so a line's number alone says
    # little about a game whose own spread is far from it.
    far, own = found["1 point off or more"], found["at the game's own"]
    assert far.log.high < 0
    assert far.brier.high < 0
    assert (far.better, far.seasons) == (4, 4)
    assert far.by_game == pytest.approx(far.pushed, abs=0.005)
    assert far.games == 800
    # A line at the game's own spread has one chance, whichever way it is counted.
    assert (own.by_line, own.log.difference, own.log.low, own.log.high) == (own.by_game, 0, 0, 0)
    apart = [each.lines for name, each in found.items() if name.endswith(("own", "off", "more"))]
    assert sum(apart) - far.lines == len(tried)


def test_a_group_with_no_line_has_no_row(script: ModuleType) -> None:
    found = script.rows([])

    assert found == []


def test_it_prints_both_tables_from_the_results_kept(
    script: ModuleType,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    asked: list[Path] = []

    def load(cache_dir: Path, cache: Cache, today: date) -> PushChances:
        asked.append(cache_dir)
        return PushChances(seasons_of(200))

    monkeypatch.setattr(script, "load_push_chances", load)

    script.main(["--min-games", "50", "--resamples", "20", "--cache-dir", str(tmp_path)])

    out = capsys.readouterr().out
    assert asked == [tmp_path / "nflverse"]
    assert "200 NFL games from 2020 to 2023" in out
    assert "at least 50 past games" in out
    titles = [line for line in out.splitlines() if line in {"Spreads", "Totals"}]
    assert titles == ["Spreads", "Totals"]
    assert "nflverse (CC BY 4.0)" in out


@pytest.mark.parametrize("flag", ["--min-games", "--furthest", "--resamples"])
def test_a_figure_below_one_is_refused(
    script: ModuleType, capsys: pytest.CaptureFixture[str], flag: str
) -> None:
    arguments: list[Any] = [flag, "0"]

    with pytest.raises(SystemExit):
        script.main(arguments)

    said = capsys.readouterr().err
    assert "must be at least 1" in said
