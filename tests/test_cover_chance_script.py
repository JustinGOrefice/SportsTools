"""`scripts/cover_chance.py`: which seasons the chance of missing a game is measured on.
Every player and season here is made up; no data is read."""

import importlib.util
import sys
from pathlib import Path
from types import ModuleType

import pytest

from sportstools.projections.nflverse import SNAP_FIRST_SEASON

SCRIPT = Path(__file__).parents[1] / "scripts" / "cover_chance.py"

WEEKS = range(1, 18)


@pytest.fixture(scope="module")
def script() -> ModuleType:
    spec = importlib.util.spec_from_file_location("cover_chance_script", SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    # A dataclass looks its module up by name.
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


class LoadedError(Exception):
    """Stops the script once it has said which seasons it loads."""


def test_the_first_season_is_the_first_with_snap_counts(
    script: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked: list[tuple[int, int]] = []

    def load(first: int, last: int, cache_dir: Path) -> None:
        asked.append((first, last))
        raise LoadedError

    monkeypatch.setattr(script, "load", load)
    with pytest.raises(LoadedError):
        script.main([])

    assert asked == [(SNAP_FIRST_SEASON, 2025)]


def test_a_season_whose_week_1_has_no_snap_counts_is_skipped(script: ModuleType) -> None:
    # Two quarterbacks with a line every week of two seasons. The first season has snaps
    # from week 2 on but none in week 1, which the script takes for a season without snap
    # counts, as nflverse's 2012 is, and leaves out. Both miss week 10 of the second.
    first, second = SNAP_FIRST_SEASON - 1, SNAP_FIRST_SEASON
    teams = {"qb1": "BUF", "qb2": "MIA"}
    seasons = script.Seasons(
        points={
            (player, year): dict.fromkeys(WEEKS, 20.0)
            for player in teams
            for year in (first, second)
        },
        positions=dict.fromkeys(teams, "QB"),
        played={
            **{(first, week): frozenset(teams) for week in WEEKS if week != 1},
            **{(second, week): frozenset(teams) for week in WEEKS if week != 10},
        },
        teams={
            (player, year, week): team
            for player, team in teams.items()
            for year in (first, second)
            for week in WEEKS
        },
        games={
            (team, year): frozenset(WEEKS) for team in teams.values() for year in (first, second)
        },
        listed_out={},
    )
    both = {position: script.Tally.empty() for position in script.STARTERS}
    alone = {position: script.Tally.empty() for position in script.STARTERS}
    pairs, pairs_alone = script.Pairs.empty(), script.Pairs.empty()

    script.tally(seasons, range(first, second + 1), both)
    script.tally(seasons, range(second, second + 1), alone)
    script.together(seasons, range(first, second + 1), pairs)
    script.together(seasons, range(second, second + 1), pairs_alone)

    assert both == alone
    assert sum(both["QB"].missed.values()) > 0
    assert sum(both["QB"].games.values()) > sum(both["QB"].missed.values())
    assert pairs == pairs_alone
    assert sum(pairs.both.values()) > 0
    assert sum(pairs.pairs.values()) > sum(pairs.both.values())
