"""`scripts/position_links.py`: the links between two players in one game by position, and
the matchup check with them. Every player, game and season here is made up; no data is
read."""

import importlib.util
import sys
from pathlib import Path
from types import ModuleType

import pytest

from sportstools.backtest.command import standard_scoring
from sportstools.backtest.leagues import grade_all
from sportstools.backtest.models import WeekReplay
from sportstools.backtest.replay import replay
from sportstools.backtest.scores import Link, PairLink
from sportstools.lineup.matchup import Basis, Entry, Side, gap
from sportstools.projections.outlook import PlayerOutlook
from tests.backtest.builders import season_dataset

SCRIPT = Path(__file__).parents[1] / "scripts" / "position_links.py"


@pytest.fixture(scope="module")
def script() -> ModuleType:
    spec = importlib.util.spec_from_file_location("position_links_script", SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    # A dataclass looks its module up by name.
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def weeks() -> list[WeekReplay]:
    return replay(season_dataset(), [2025, 2026], standard_scoring(0.5))


def entry(player_id: str, position: str, team: str, opponent: str, spread: float) -> Entry:
    player = PlayerOutlook(
        player_id, player_id, position, team, points=10.0, spread=spread, opponent=opponent
    )
    return Entry(position, player, Basis.PROJECTED, 10.0, spread)


def pair_link(
    positions: tuple[str, str], value: float, margin: float | None, pairs: int, *, teammates: bool
) -> PairLink:
    return PairLink(positions, teammates, Link(pairs, value, margin), weeks=10)


def test_without_links_the_check_grades_the_games_the_backtest_does(
    script: ModuleType, weeks: list[WeekReplay]
) -> None:
    as_is, linked = script.matchups(weeks, {}, leagues=2, seed=1)
    graded = grade_all(weeks, leagues=2, seed=1).matchups

    assert len(as_is) == len(graded) > 0
    for mine, theirs in zip(as_is, graded, strict=True):
        assert mine.when == theirs.when
        assert mine.confidence == pytest.approx(theirs.confidence)
        assert mine.gap == pytest.approx(theirs.gap)
        assert mine.spread == pytest.approx(theirs.spread)
        assert mine.outcome == theirs.outcome
    assert [game.confidence for game in linked] == pytest.approx(
        [game.confidence for game in as_is]
    )


def test_a_link_for_a_quarterback_and_his_receiver_widens_his_team_s_spread(
    script: ModuleType,
) -> None:
    quarterback = entry("qb", "QB", "KC", "DAL", 6.0)
    receiver = entry("wr", "WR", "KC", "DAL", 5.0)
    other = entry("rb", "RB", "MIA", "BUF", 4.0)
    mine, theirs = Side("", (quarterback, other)), Side("", (receiver,))
    links = {(("QB", "WR"), True): 0.5}

    _, as_is = gap(mine, theirs)
    _, together = script.linked_gap(Side("", (quarterback, receiver)), Side("", (other,)), links)
    _, apart = script.linked_gap(mine, theirs, links)

    assert as_is == pytest.approx(36.0 + 25.0 + 16.0)
    # On one team the link adds to the variance of the gap, and across the two it takes away.
    assert together == pytest.approx(as_is + 2.0 * 0.5 * 6.0 * 5.0)
    assert apart == pytest.approx(as_is - 2.0 * 0.5 * 6.0 * 5.0)
    # A link for opponents does nothing for teammates.
    _, opponents_only = script.linked_gap(mine, theirs, {(("QB", "WR"), False): 0.5})
    assert opponents_only == pytest.approx(as_is)


def test_only_links_clearly_apart_from_zero_over_enough_pairs_are_used(
    script: ModuleType,
) -> None:
    links = [
        pair_link(("QB", "WR"), 0.35, 0.02, 6000, teammates=True),
        pair_link(("QB", "QB"), 0.29, 0.10, 400, teammates=False),
        pair_link(("QB", "RB"), 0.04, 0.04, 3000, teammates=True),
        pair_link(("QB", "K"), 0.5, 0.2, 50, teammates=True),
        pair_link(("RB", "TE"), 0.5, None, 500, teammates=True),
    ]

    assert script.supported(links, 300) == {
        (("QB", "WR"), True): 0.35,
        (("QB", "QB"), False): 0.29,
    }
    assert script.pair_name(links[0]) == "QB and his own WR"
    assert script.pair_name(links[1]) == "two QBs, opponents"
    assert script.pair_name(pair_link(("QB", "TE"), 0.1, 0.1, 9, teammates=False)) == (
        "QB and the other team's TE"
    )
    lines = script.link_lines(links)
    assert "apart from 0" in lines[0]
    assert "fits 0" in lines[2]
    assert "too few weeks" in lines[4]


def test_the_check_lines_give_the_favourites_bands_and_the_spread_fit(
    script: ModuleType, weeks: list[WeekReplay]
) -> None:
    as_is, _ = script.matchups(weeks, {}, leagues=2, seed=1)

    lines = script._check_lines("As it is", as_is)

    assert lines[0].startswith(f"As it is: {len(as_is):,} games, favourites given")
    assert any("Best-fitting team spread" in line for line in lines)
    assert script._check_lines("None", []) == ["None: no game graded."]


def test_main_prints_the_links_and_both_checks(
    script: ModuleType, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(script, "load_dataset", lambda *_: season_dataset())

    script.main(["--first", "2025", "--last", "2026", "--leagues", "1", "--least", "1"])

    printed = capsys.readouterr().out
    assert printed.startswith("2025 to 2026, ")
    assert "Link between two rostered players' misses in one game" in printed
    assert "Links used below" in printed
    assert "As it is (SAME_GAME_LINK 0.00)" in printed
    assert "With the links above" in printed
