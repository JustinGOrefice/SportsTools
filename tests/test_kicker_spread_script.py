"""`scripts/kicker_spread.py`: the spread kickers' later seasons count, and its check on
seasons it was not fitted on. Every kicker, game and season here is made up; no data is
read."""

import importlib.util
import math
import sys
from collections.abc import Mapping, Sequence
from dataclasses import replace
from datetime import date
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from sportstools.projections.baseline import Baseline
from sportstools.projections.models import Dataset, Game, GameLog, Schedule
from sportstools.values.ages import HALF_PPR, AgeCurve
from sportstools.values.curves import FITTED_SPREADS

SCRIPT = Path(__file__).parents[1] / "scripts" / "kicker_spread.py"


@pytest.fixture(scope="module")
def script() -> ModuleType:
    spec = importlib.util.spec_from_file_location("kicker_spread_script", SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    # A dataclass looks its module up by name.
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def kicked(seasons: Sequence[int], kickers: int = 6, weeks: int = 17) -> Dataset:
    """Kickers who each play every week for a team of their own, two teams to a game, the
    later-numbered better, with a wobble from game to game."""
    games, logs = [], {str(number): list[GameLog]() for number in range(kickers)}
    for season in seasons:
        for week in range(1, weeks + 1):
            for home in range(0, kickers, 2):
                teams = (f"T{home}", f"T{home + 1}")
                games.append(
                    Game(season, week, *teams, home_implied=24.0, away_implied=20.0, played=True)
                )
                for number, (team, other) in enumerate((teams, teams[::-1]), start=home):
                    made = 1.0 + 0.2 * number + 0.5 * ((number * 5 + season + week * 3) % 4)
                    logs[str(number)].append(
                        GameLog(season, week, team, other, {"xpm": made, "xpa": made})
                    )
    return Dataset(logs, dict.fromkeys(logs, "K"), Schedule(games))


def test_the_bar_is_the_best_left_over_and_a_gain_counts_only_the_weeks_he_starts(
    script: ModuleType,
) -> None:
    weeks = {
        1: [
            script.Week("a", 9.0, 12.0),
            script.Week("b", 8.0, 1.0),
            script.Week("c", 7.0, 5.0),
            script.Week("d", 6.0, 3.0),
        ],
        # The best of the first week is projected second here, so he sits.
        2: [script.Week("a", 7.0, 20.0), script.Week("b", 8.0, 6.0)],
        # Nobody is left over, so there is no bar.
        3: [script.Week("a", 7.0, 4.0)],
    }

    found = script.season_after(weeks, 1)

    assert found.bar == pytest.approx((8.0 + 7.0) / 2)
    assert (found.games["a"], found.games["d"]) == (3, 1)
    assert found.projected["a"] == pytest.approx(23.0)
    assert found.scored["a"] == pytest.approx(36.0)
    # Week 1: 12 less the average of 1, 5 and 3. Week 2: b's 6 less a's 20.
    assert found.gained == {"a": pytest.approx(9.0), "b": pytest.approx(-14.0)}


def test_a_season_where_nobody_is_left_over_has_no_bar(script: ModuleType) -> None:
    assert script.season_after({1: [script.Week("a", 7.0, 4.0)]}, 1).bar == 0.0


def test_after_a_week_only_its_games_and_the_next_weeks_lines_are_known(
    script: ModuleType,
) -> None:
    dataset = kicked((2024, 2025), weeks=6)

    known = script.known_after(dataset, 2025, 3)

    for logs in known.logs.values():
        assert logs[-1].when == (2025, 3)
        assert logs[0].when == (2024, 1)
    lines = {(game.season, game.week): game.home_implied for game in known.schedule.games}
    assert lines[2025, 4] == 24.0
    assert (lines[2025, 5], lines[2025, 6]) == (None, None)
    # Before a season nobody has a game of it.
    before = script.known_after(dataset, 2025, 0)
    assert all(logs[-1].season == 2024 for logs in before.logs.values())


def test_a_week_is_projected_as_the_baseline_does_before_it(script: ModuleType) -> None:
    dataset = kicked((2024, 2025), weeks=6)

    found = script.weeks_played(dataset, 2025)

    assert sorted(found) == [1, 2, 3, 4, 5, 6]
    expected = Baseline(dataset).project_players(2025, 4)
    for week in found[4]:
        assert week.projected == pytest.approx(HALF_PPR.points(expected[week.player].stats))
        log = next(log for log in dataset.logs[week.player] if log.when == (2025, 4))
        assert week.scored == pytest.approx(HALF_PPR.points(log.stats))


@pytest.mark.parametrize("week", [0, 3])
def test_nothing_after_the_week_reaches_what_a_kicker_is_valued_from(
    script: ModuleType, week: int
) -> None:
    dataset = kicked((2024, 2025), weeks=6)
    ages = dict.fromkeys(dataset.logs, 27)
    changed = replace(
        dataset,
        logs={
            key: [
                replace(log, stats={"xpm": 50.0}) if log.when > (2025, week) else log
                for log in logs
            ]
            for key, logs in dataset.logs.items()
        },
    )

    found = script.valued_after(dataset, 2025, week, ages)

    assert found == script.valued_after(changed, 2025, week, ages)
    assert [one.rate for one in found] == sorted((one.rate for one in found), reverse=True)
    assert len(found) == len(dataset.logs)


def test_a_kicker_is_valued_with_a_game_this_season_and_an_age(script: ModuleType) -> None:
    dataset = kicked((2024, 2025), weeks=6)
    gone = {**dataset.logs, "0": [log for log in dataset.logs["0"] if log.season == 2024]}
    ages = {key: 27 for key in dataset.logs if key != "1"}

    def valued(week: int) -> set[str]:
        found = script.valued_after(replace(dataset, logs=gone), 2025, week, ages)
        return {one.player for one in found}

    assert valued(3) == {"2", "3", "4", "5"}
    # Before the season's first game last season's kickers are.
    assert valued(0) == {"0", "2", "3", "4", "5"}


def after(script: ModuleType, bar: float, **kickers: tuple[int, float, float]) -> Any:
    """A season after, each kicker with his games and his projected and scored points a game."""
    return script.SeasonAfter(
        bar,
        {name: games for name, (games, _, _) in kickers.items()},
        {name: games * projected for name, (games, projected, _) in kickers.items()},
        {name: games * scored for name, (games, _, scored) in kickers.items()},
        {},
    )


def test_the_spread_is_how_far_the_leads_moved_or_the_scores_ended(
    script: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(script, "TEAMS", 1)
    monkeypatch.setattr(script, "MIN_PLAYERS", 2)
    valued = {
        2010: [
            script.Kicker("a", 27, 10.0),
            script.Kicker("b", 27, 8.0),
            script.Kicker("past them", 27, 7.0),
        ],
        2011: [script.Kicker("a", 28, 9.0)],  # nobody is left over to be the replacement
    }
    later = {
        # Their leads go from 2 to 0.4 in 10 games and from 0 to 1.2 in 5. The third is past
        # the starters and as many again, so he counts for nothing.
        2011: after(
            script, 8.0, a=(10, 8.4, 6.0), b=(5, 9.2, 12.0), **{"past them": (9, 1.0, 1.0)}
        ),
        # Only one played, which is too few.
        2012: after(script, 8.0, a=(10, 8.0, 8.0)),
    }

    leads = script.fit_spread(valued, later)
    scores = script.fit_spread(valued, later, scores=True)

    assert leads == (pytest.approx(math.sqrt((10 * 0.2**2 + 5 * 0.15**2) / 15)),)
    assert scores == (pytest.approx(math.sqrt((10 * 0.5**2 + 5 * 0.5**2) / 15)),)
    assert script.fit_spread(valued, {}) == ()


def test_a_kicker_is_graded_on_the_five_seasons_after(script: ModuleType) -> None:
    kickers = [script.Kicker("a", 27, 10.0), script.Kicker("b", 27, 8.0)]
    curve = AgeCurve("K", {27: (1.0, 1.0, 1.0)}, 40)
    seasons = {
        2010 + ahead: replace(after(script, 8.0, a=(10, 9.0, scored)), gained={"a": 3.0})
        for ahead, scored in enumerate((9.0, 7.0, 8.5, 8.0, 10.0), start=1)
    }

    found = script.graded(2010, kickers, seasons, {"none": curve}, 1)

    assert [(one.season, one.rank) for one in found] == [(2010, 0.0), (2010, 1.0)]
    # 2 a game more than the replacement's 8 in five seasons of 16 games.
    assert found[0].said["none"] == pytest.approx(5 * 16 * 2.0)
    # 1, 0.5 and 2 a game more in three seasons of 10, and nothing in the two others.
    assert found[0].hindsight == pytest.approx(35.0)
    assert found[0].by_week == pytest.approx(15.0)
    assert (found[1].hindsight, found[1].by_week) == (0.0, 0.0)
    assert script.graded(2010, kickers[:1], seasons, {"none": curve}, 1) == []


def one(script: ModuleType, season: int, said: Mapping[str, float], added: float) -> Any:
    return script.Graded(season, 0.0, said, added, added)


def test_a_change_counts_each_season_once_and_needs_its_margin(script: ModuleType) -> None:
    # Two kickers of 2010 and one of 2011: the misses go from 4 to 1, 4 to 1 and 9 to 4.
    kickers = [
        one(script, 2010, {"new": 9.0, "old": 8.0}, 10.0),
        one(script, 2010, {"new": 9.0, "old": 8.0}, 10.0),
        one(script, 2011, {"new": 8.0, "old": 7.0}, 10.0),
    ]

    def added(kicker: Any) -> float:
        return float(kicker.by_week)

    found = script.change(kickers, "new", "old", added)

    assert found.value == pytest.approx((-3.0 - 5.0) / 2)
    # One degree of freedom, and a standard error of 1.
    assert found.margin == pytest.approx(12.71)
    assert not found.better
    assert str(found) == "-4 ± 13, not better by more than the margin"
    alone = script.change(kickers[:2], "new", "old", added)
    assert alone.margin is None
    assert not alone.better
    steady = [one(script, season, {"new": 9.0, "old": 8.0}, 10.0) for season in range(2010, 2040)]
    assert script.change(steady, "new", "old", added).better


@pytest.fixture
def few(script: ModuleType, monkeypatch: pytest.MonkeyPatch) -> list[tuple[int, int]]:
    """The script on a league of two teams and made-up seasons, with what it asks to load."""
    asked: list[tuple[int, int]] = []

    def load(first: int, last: int, _: Path) -> tuple[Dataset, dict[str, date]]:
        asked.append((first, last))
        dataset = kicked(range(first, last + 1))
        return dataset, dict.fromkeys(dataset.logs, date(1985, 1, 1))

    monkeypatch.setattr(script, "load", load)
    monkeypatch.setattr(script, "TEAMS", 2)
    monkeypatch.setattr(script, "MIN_PLAYERS", 2)
    return asked


def test_a_run_prints_the_row_the_check_and_its_source(
    script: ModuleType,
    few: list[tuple[int, int]],
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    script.main(["--fit-last", "2008", "--last", "2015", "--cache-dir", str(tmp_path)])

    printed = capsys.readouterr().out
    assert few == [(2004, 2015)]
    assert "Kickers valued at week 8 of 2005 to 2014, one to 5 seasons on" in printed
    in_use = ", ".join(f"{spread:.3f}" for spread in FITTED_SPREADS["K"])
    assert f"In use, in values/curves.py:        {in_use}" in printed
    # Two seasons, 2009 and 2010, have five after them. Four kickers each at four weeks.
    assert "Tried on the 32 kickers valued in 2009 to 2010 at weeks 0, 4, 8, 13" in printed
    assert "Points by rank               1-1     2-2     3-4" in printed
    assert printed.count("    with hindsight ") == printed.count("    week by week ") == 2
    assert "nflverse" in printed.splitlines()[-1]


@pytest.mark.parametrize("last", ["2012", "2010"])
def test_too_few_seasons_to_check_on_are_said_to_be(
    script: ModuleType,
    few: list[tuple[int, int]],
    capsys: pytest.CaptureFixture[str],
    last: str,
) -> None:
    del few
    script.main(["--fit-last", "2008", "--last", last])

    assert (
        "Too few seasons to 2008, or after it, to check the spread on." in capsys.readouterr().out
    )


@pytest.mark.parametrize(
    "given", ["--fit-last 2005", "--fit-last 2025 --last 2025", "--last 2999", "--teams 0"]
)
def test_seasons_out_of_order_or_unfinished_and_no_teams_are_refused(
    script: ModuleType, given: str
) -> None:
    with pytest.raises(SystemExit):
        script.main(given.split())
