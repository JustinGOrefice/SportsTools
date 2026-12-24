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


def test_a_season_with_no_snap_counts_is_skipped(script: ModuleType) -> None:
    # A quarterback with a line every week of two seasons, but snaps only in the second,
    # as nflverse has none for 2012. He has no snap in week 10 of 2013.
    first, second = SNAP_FIRST_SEASON - 1, SNAP_FIRST_SEASON
    seasons = script.Seasons(
        points={("qb", year): dict.fromkeys(WEEKS, 20.0) for year in (first, second)},
        positions={"qb": "QB"},
        played={(second, week): frozenset({"qb"}) for week in WEEKS if week != 10},
        teams={("qb", year, week): "BUF" for year in (first, second) for week in WEEKS},
        games={("BUF", year): frozenset(WEEKS) for year in (first, second)},
        listed_out={},
    )
    both = {position: script.Tally.empty() for position in script.STARTERS}
    alone = {position: script.Tally.empty() for position in script.STARTERS}

    script.tally(seasons, range(first, second + 1), both)
    script.tally(seasons, range(second, second + 1), alone)

    assert both == alone
    assert sum(both["QB"].missed.values()) > 0
    assert sum(both["QB"].games.values()) > sum(both["QB"].missed.values())
