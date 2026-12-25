"""`scripts/cover_chance.py`: that a team that has moved is one team in nflverse's schedules
and its statistics, and which seasons the chance of missing a game is measured on. Every
game, player and season here is made up; no data is read."""

import importlib.util
import sys
from collections.abc import Iterator, Sequence
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from sportstools.projections.nflverse import SNAP_FIRST_SEASON

SCRIPT = Path(__file__).parents[1] / "scripts" / "cover_chance.py"
SEASON = 2015
# The home team's quarterback, a receiver and the kicker, by nflverse's two ids for each.
PLAYERS = {
    "QB": ("00-0000001", "PlayQu00"),
    "WR": ("00-0000002", "PlayWr00"),
    "K": ("00-0000003", "PlayKi00"),
}
# The home team's games, and the weeks its players had a snap in: an offensive snap for the
# quarterback and receiver, a special-teams snap for the kicker.
GAMES = range(1, 7)
PLAYED = range(1, 6)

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


class Frame:
    """The little of a data frame that the script uses."""

    def __init__(self, rows: Sequence[dict[str, Any]]) -> None:
        self.rows = rows

    def select(self, columns: Sequence[str]) -> Frame:
        return self

    def iter_rows(self, *, named: bool) -> Iterator[dict[str, Any]]:
        assert named
        return iter(self.rows)


def schedule(home: str) -> list[dict[str, Any]]:
    """`home` at home to Buffalo in each of its games."""
    return [
        {"season": SEASON, "week": week, "game_type": "REG", "home_team": home, "away_team": "BUF"}
        for week in GAMES
    ]


def stats(team: str) -> list[dict[str, Any]]:
    """The home team's players, as the statistics name their team, in each game they
    played."""
    return [
        {
            "player_id": player,
            "season": SEASON,
            "week": week,
            "season_type": "REG",
            "position": position,
            "team": team,
            "passing_yards": 250 if position == "QB" else 0,
            "receiving_yards": 80 if position == "WR" else 0,
            "fg_made_30_39": 2 if position == "K" else 0,
            "pat_made": 3 if position == "K" else 0,
        }
        for position, (player, _) in PLAYERS.items()
        for week in PLAYED
    ]


def snaps() -> list[dict[str, Any]]:
    return [
        {
            "season": SEASON,
            "week": week,
            "game_type": "REG",
            "pfr_player_id": pfr_id,
            "offense_pct": 0.0 if position == "K" else 1.0,
            "st_snaps": 6 if position == "K" else 0,
        }
        for position, (_, pfr_id) in PLAYERS.items()
        for week in PLAYED
    ]


# How nflverse's statistics and its schedules name the Rams, Chargers and Raiders in a season
# before each moved, and the Rams after.
MOVED = [("LA", "STL"), ("LAC", "SD"), ("LV", "OAK"), ("LA", "LA")]


@pytest.fixture(params=MOVED, ids=[schedule for _, schedule in MOVED])
def nflverse(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> None:
    team, home = request.param
    fake = ModuleType("nflreadpy")
    config = ModuleType("nflreadpy.config")
    config.__dict__.update(update_config=lambda **kwargs: None)
    fake.__dict__.update(
        config=config,
        load_player_stats=lambda seasons: Frame(stats(team)),
        load_snap_counts=lambda seasons: Frame(snaps()),
        load_players=lambda: Frame(
            [{"gsis_id": player, "pfr_id": pfr_id} for player, pfr_id in PLAYERS.values()]
        ),
        load_schedules=lambda seasons: Frame(schedule(home)),
        load_injuries=lambda seasons: Frame([]),
    )
    monkeypatch.setitem(sys.modules, "nflreadpy", fake)
    monkeypatch.setitem(sys.modules, "nflreadpy.config", config)


@pytest.mark.usefixtures("nflverse")
def test_a_moved_team_s_starters_have_their_team_s_later_games(
    script: ModuleType, tmp_path: Path
) -> None:
    seasons = script.load(SEASON, SEASON, tmp_path)
    found = {position: script.Tally.empty() for position in script.STARTERS}
    script.tally(seasons, [SEASON], found)
    # Each counts at weeks 3, 4 and 5, which he played, for each later game of his team's,
    # and missed week 6.
    for position in PLAYERS:
        assert dict(found[position].games) == {1: 3, 2: 2, 3: 1}
        assert dict(found[position].missed) == {1: 1, 2: 1, 3: 1}


@pytest.mark.usefixtures("nflverse")
def test_a_moved_team_s_starters_are_paired_in_their_team_s_later_games(
    script: ModuleType, tmp_path: Path
) -> None:
    seasons = script.load(SEASON, SEASON, tmp_path)
    found = script.Pairs.empty()
    script.together(seasons, [SEASON], found)
    # The quarterback and receiver are a pair in each later game of their team's, and both
    # missed week 6. A kicker is not paired.
    assert {ahead: pairs for ahead, pairs in found.pairs.items() if pairs} == {1: 3, 2: 2, 3: 1}
    assert {ahead: both for ahead, both in found.both.items() if both} == {1: 1, 2: 1, 3: 1}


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
