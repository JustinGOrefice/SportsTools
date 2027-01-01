"""`scripts/night_leader.py`: how it averages a player's games, fits the spread and counts a
night's leader. Every line here is made up; no data is read."""

import importlib.util
import random
import sys
from datetime import date, timedelta
from pathlib import Path
from types import ModuleType

import pytest

from sportstools.promos import night_leader

SCRIPT = Path(__file__).parents[1] / "scripts" / "night_leader.py"
DAY = date(2026, 1, 1)


@pytest.fixture(scope="module")
def script() -> ModuleType:
    spec = importlib.util.spec_from_file_location("night_leader_script", SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    # A dataclass looks its module up by name.
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_an_average_knows_only_the_games_before_it(script: ModuleType) -> None:
    rows = [(DAY + timedelta(days=each), 2026, each, 7, 30) for each in range(4)]
    rows.append((DAY + timedelta(days=4), 2026, 4, 7, 90))

    lines = script.averaged(rows)

    # Two games make an average, and the last game is not in its own.
    assert [line.average for line in lines[:2]] == [None, None]
    assert lines[4].average == pytest.approx(30.0)


def test_a_new_season_counts_the_old_one_less(script: ModuleType) -> None:
    old = [(DAY + timedelta(days=each), 2025, each, 7, 10) for each in range(20)]
    new = [(DAY + timedelta(days=300 + each), 2026, 50 + each, 7, 40) for each in range(4)]
    same = [(day, 2025, game, player, had) for day, _, game, player, had in new]

    changed = script.averaged([*old, *new])[-1].average
    unchanged = script.averaged([*old, *same])[-1].average

    assert changed > unchanged > 10.0


def test_the_fit_finds_the_spread_the_lines_were_made_with(script: ModuleType) -> None:
    draw = random.Random(1)  # noqa: S311 - made-up games, not a secret
    lines = []
    for _ in range(40_000):
        average = draw.uniform(10, 50)
        had = draw.gauss(2 + 0.9 * average, (30 + 2 * (2 + 0.9 * average)) ** 0.5)
        lines.append(script.Line(DAY, 2026, 1, had, average))

    fit = script.fitted(lines)

    assert fit.expected(40.0) == pytest.approx(38.0, abs=0.4)
    assert fit.variance + fit.variance_per_point * 38.0 == pytest.approx(106.0, rel=0.05)


def night(script: ModuleType, day: date, games: int = 2) -> list[object]:
    """A night of two players a game, the first game's first player ahead of the rest."""
    lines = []
    for number in range(games):
        lines += [
            script.Line(day, 2026, number, 50 - 10 * number, 45.0 - 10 * number),
            script.Line(day, 2026, number, 20, 20.0),
        ]
    return lines


def test_a_night_has_each_player_s_chance_and_who_led(script: ModuleType) -> None:
    fit = script.Fit(0.0, 1.0, 27.0, 2.0)
    kept = night_leader.VARIANCE, night_leader.VARIANCE_PER_POINT

    (only,) = script.nights(
        [*night(script, DAY), *night(script, DAY + timedelta(days=1), games=1)], fit
    )

    # A night of one game is left out, and the tool's own spread is put back.
    assert only.games == 2
    assert [led for _, led in only.players] == [True, False, False, False]
    assert sum(chance for chance, _ in only.players) == pytest.approx(1.0, abs=1e-3)
    assert kept == (night_leader.VARIANCE, night_leader.VARIANCE_PER_POINT)


def test_a_tie_counts_each_player_for_part_of_the_night(script: ModuleType) -> None:
    tied = script.Night(DAY, 2026, 3, ((0.25, True), (0.25, True), (0.25, False)))

    said = "\n".join(script.checked([tied]))

    assert "3 players,    0.8 expected to lead,    1.0 did" in said
    assert "2 to 3 games: 1 nights" in said


def test_the_people_entered_come_from_a_share_and_a_chance(script: ModuleType) -> None:
    chances = (0.5, 0.25, 0.05)
    found = [
        script.Night(DAY + timedelta(days=each), 2026, 3, ((chance, True), (0.01, False)))
        for each, chance in enumerate(chances)
    ]
    tied = script.Night(DAY + timedelta(days=9), 2026, 3, ((0.5, True), (0.5, True)))
    paid = {each.day: 1e6 / (80_000 * each.leaders[0]) for each in found} | {tied.day: 9.0}

    said = script.crowd([*found, tied], paid, 1e6)

    # A crowd that backs players as often as they lead goes as the chance itself.
    assert len(said) == 5
    assert all(line.endswith("so 80,000 entered") for line in said[:3])
    assert "to the power 1.00" in said[3]
    assert said[4] == "  Entered on a typical night: 80,000"


def test_a_reported_share_is_read_from_the_command_line(script: ModuleType) -> None:
    assert script.paid_on("2026-12-15=37") == (date(2026, 12, 15), 37.0)


def test_the_tool_keeps_the_spread_the_script_describes(script: ModuleType) -> None:
    fit = script.Fit(0.83, 0.959, night_leader.VARIANCE, night_leader.VARIANCE_PER_POINT)

    assert script.described(fit).endswith("variance = 27.2 + 2.05 x expected")
