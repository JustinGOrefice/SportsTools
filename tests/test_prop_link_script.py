"""`scripts/prop_link.py` and the scripts built on it: that a team that has moved is one team
in nflverse's schedules and its player stats. Every game and player here is made up; no data
is read."""

import importlib
import sys
from collections.abc import Iterator, Sequence
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Any

import pytest

SCRIPTS = Path(__file__).parents[1] / "scripts"
SEASON = 2015
GAMES = 7


@pytest.fixture(scope="module")
def scripts() -> Iterator[SimpleNamespace]:
    with pytest.MonkeyPatch.context() as patch:
        # They read each other, as they can when they are run.
        patch.syspath_prepend(str(SCRIPTS))
        yield SimpleNamespace(
            link=importlib.import_module("prop_link"),
            pairs=importlib.import_module("prop_pair_link"),
            parlay=importlib.import_module("prop_parlay_check"),
            narrow=importlib.import_module("narrow_win_prop"),
        )


class Frame:
    """The little of a data frame that the scripts use."""

    def __init__(self, rows: Sequence[dict[str, Any]]) -> None:
        self.rows = rows

    def iter_rows(self, *, named: bool) -> Iterator[dict[str, Any]]:
        assert named
        return iter(self.rows)


def schedule(home: str) -> list[dict[str, Any]]:
    """`home` at home to Buffalo every week, favoured by 3.5 and winning by 7."""
    return [
        {
            "game_id": f"{SEASON}_{week:02}_BUF_{home}",
            "season": SEASON,
            "home_team": home,
            "away_team": "BUF",
            "home_score": 27,
            "away_score": 20,
            "spread_line": 3.5,
            "total_line": 44.5,
            "home_moneyline": -180,
            "away_moneyline": 155,
            "home_spread_odds": -110,
            "away_spread_odds": -110,
        }
        for week in range(1, GAMES + 1)
    ]


def stats(team: str, home: str) -> list[dict[str, Any]]:
    """The home team's quarterback, as the player stats name his team, in each game."""
    return [
        {
            "game_id": f"{SEASON}_{week:02}_BUF_{home}",
            "player_id": "00-0000001",
            "season": SEASON,
            "position": "QB",
            "team": team,
            "passing_yards": 200 + 20 * week,
            "attempts": 28 + 3 * week,
            "completions": 18 + 2 * week,
            "passing_tds": week % 3,
            "rushing_yards": 10 + week,
            "carries": 3 + week % 2,
            "receiving_yards": 0,
            "receptions": 0,
            "rushing_tds": 0,
            "receiving_tds": 0,
        }
        for week in range(1, GAMES + 1)
    ]


# How nflverse's player stats and its schedules name the Rams, Chargers and Raiders in a
# season before each moved, and the Rams after.
MOVED = [("LA", "STL"), ("LAC", "SD"), ("LV", "OAK"), ("LA", "LA")]


@pytest.fixture(params=MOVED, ids=[schedule for _, schedule in MOVED])
def nflverse(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> None:
    team, home = request.param
    fake = ModuleType("nflreadpy")
    fake.__dict__.update(
        load_schedules=lambda seasons: Frame(schedule(home)),
        load_player_stats=lambda seasons: Frame(stats(team, home)),
    )
    monkeypatch.setitem(sys.modules, "nflreadpy", fake)


@pytest.mark.usefixtures("nflverse")
def test_a_moved_team_s_player_covers_and_wins_with_his_home_team(scripts: Any) -> None:
    found = scripts.link.load(SEASON, SEASON)
    pairs = [pair for market in found.values() for pair in market]
    assert pairs
    # The home team covered and won every game, and the player is theirs.
    assert all(pair.cover and pair.win for pair in pairs)


@pytest.mark.usefixtures("nflverse")
def test_a_moved_team_s_player_is_on_the_home_side_of_a_parlay(scripts: Any) -> None:
    games = scripts.parlay._games(SEASON, SEASON)
    props = scripts.parlay.load(SEASON, SEASON)
    assert props
    for prop in props:
        side = next(
            leg for leg in scripts.parlay.game_legs([prop], games[prop.game]) if leg[0] == "side"
        )
        assert side[1] == prop.team
        own = scripts.parlay.Leg(prop.market, prop.team, prop.player, True, prop.over)
        cover = scripts.parlay.Leg("side", side[1], "", True, side[3])
        # The side's link is the prop's with its own team covering, so it is not turned round.
        found = scripts.parlay.link(own, cover, {(prop.market, "side"): 0.3}, {})
        assert found == 0.3


@pytest.mark.usefixtures("nflverse")
def test_a_moved_team_s_player_is_on_the_favourite(scripts: Any) -> None:
    games = scripts.narrow.priced_games(SEASON, SEASON)
    props = scripts.narrow.load(SEASON, SEASON)
    assert props
    assert all(prop.team == games[prop.game].favourite for prop in props)
