"""`scripts/week_one_bias.py`: how far week 1's projections lean for each group, and the
test of a multiple on seasons it was not fitted on. Every player, game and season here is
made up; no data is read."""

import importlib.util
import sys
from collections.abc import Sequence
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from sportstools.backtest.models import GradedPlayer
from sportstools.projections.models import Dataset, Game, GameLog, Schedule
from sportstools.projections.nflverse import SNAP_FIRST_SEASON

SCRIPT = Path(__file__).parents[1] / "scripts" / "week_one_bias.py"


@pytest.fixture(scope="module")
def script() -> ModuleType:
    spec = importlib.util.spec_from_file_location("week_one_bias_script", SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    # A dataclass looks its module up by name.
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def player(season: int, actual: float, **changes: Any) -> GradedPlayer:
    """A receiver in week 1 projected for 10 points, who scored `actual`."""
    fields: dict[str, Any] = {
        "season": season,
        "week": 1,
        "player_id": "1",
        "position": "WR",
        "team": "BUF",
        "opponent": "MIA",
        "projected": 10.0,
        "spread": 5.0,
        "actual": actual,
    }
    return GradedPlayer(**(fields | changes))


def log(season: int, week: int, team: str, opponent: str, **stats: float) -> GameLog:
    return GameLog(season, week, team, opponent, stats)


def two_seasons() -> Dataset:
    """Three played weeks of 2025 and of 2026 between BUF and MIA.

    A receiver stays on BUF, a running back moves from MIA to BUF for 2026, and a tight end
    and a kicker stay on MIA.
    """
    games = [
        Game(season, week, "BUF", "MIA", played=True)
        for season in (2025, 2026)
        for week in (1, 2, 3)
    ]
    weeks = [(season, week) for season in (2025, 2026) for week in (1, 2, 3)]
    logs = {
        "1": [log(s, w, "BUF", "MIA", rec=5.0, rec_yd=60.0) for s, w in weeks],
        "2": [
            log(s, w, "MIA" if s == 2025 else "BUF", "BUF" if s == 2025 else "MIA", rush_yd=70.0)
            for s, w in weeks
        ],
        "3": [log(s, w, "MIA", "BUF", rec=4.0, rec_yd=40.0) for s, w in weeks],
        "4": [log(s, w, "MIA", "BUF", fgm_30_39=2.0) for s, w in weeks],
    }
    positions = {"1": "WR", "2": "RB", "3": "TE", "4": "K"}
    return Dataset(logs, positions, Schedule(games))


def test_week_one_only_keeps_the_seasons_before_and_the_seasons_week_one(
    script: ModuleType,
) -> None:
    cut = script.week_one_only(two_seasons(), 2026)
    assert sorted({(game.season, game.week) for game in cut.schedule.games}) == [
        (2025, 1),
        (2025, 2),
        (2025, 3),
        (2026, 1),
    ]
    # No statistic is dropped, so the season before keeps its later games.
    assert cut.logs == two_seasons().logs


def test_each_player_is_set_against_the_team_he_last_played_for(script: ModuleType) -> None:
    dataset = Dataset(
        {"1": [log(2025, 3, "MIA", "BUF"), log(2025, 9, "NYJ", "BUF"), log(2026, 1, "NYJ", "BUF")]},
        {"1": "WR"},
        Schedule([]),
    )
    teams = script.last_teams(dataset)
    assert teams == {(2026, "1"): "NYJ", (2027, "1"): "NYJ"}
    assert script.group_of(player(2026, 0.0, team="NYJ"), teams) == script.OTHERS
    assert script.group_of(player(2026, 0.0, team="BUF"), teams) == script.NEW_TEAM


@pytest.mark.parametrize(
    ("position", "group"),
    [("TE", "tight ends who stayed"), ("RB", "running backs who stayed"), ("QB", None)],
)
def test_players_who_stayed_are_grouped_by_position(
    script: ModuleType, position: str, group: str | None
) -> None:
    teams = {(2026, "1"): "BUF"}
    expected = group or script.OTHERS
    assert script.group_of(player(2026, 0.0, position=position), teams) == expected


def test_kickers_and_players_with_no_last_team_are_left_out(script: ModuleType) -> None:
    teams = {(2026, "1"): "BUF"}
    assert script.group_of(player(2026, 0.0, position="K"), teams) is None
    assert script.group_of(player(2026, 0.0, player_id="2"), teams) is None


def test_the_lean_is_the_average_miss_and_the_share_of_the_points(script: ModuleType) -> None:
    found = script.lean([player(2020, 8.0), player(2020, 6.0, team="MIA")])
    assert found.players == 2
    assert found.miss == pytest.approx(-3.0)
    assert found.ratio == pytest.approx(0.7)
    # Two team games that missed by 2 and by 4 around an average of 3: residuals of 1 and
    # -1, a variance of 2 x 2 / 1 over the two units, and a standard error of 2 / 2.
    assert found.margin == pytest.approx(1.96)
    assert script.lean([]) is None


def test_one_team_game_gives_no_margin(script: ModuleType) -> None:
    assert script.lean([player(2020, 8.0), player(2020, 6.0)]).margin is None


def test_the_multiple_is_the_least_squares_fit_to_two_places(script: ModuleType) -> None:
    players = [player(2014, 9.0), player(2015, 17.0, projected=20.0)]
    # (10 x 9 + 20 x 17) / (10^2 + 20^2) = 430 / 500.
    assert script.fit_multiple(players) == 0.86
    assert script.fit_multiple([]) is None


def test_a_multiple_that_fits_the_tested_seasons_does_better(script: ModuleType) -> None:
    scored = ((8.5, "BUF"), (9.5, "MIA"), (8.8, "NYJ"), (9.2, "NE"), (9.0, "KC"), (8.9, "LV"))
    players = [
        player(2020 + index % 3, actual, team=team) for index, (actual, team) in enumerate(scored)
    ]
    test = script.test_multiple(players, 0.9)
    assert test is not None
    assert test.players == 6
    assert test.units == 6
    assert test.change < 0
    assert test.better


def test_a_multiple_the_tested_seasons_do_not_support_is_not_better(
    script: ModuleType,
) -> None:
    players = [
        player(2020, actual, team=team)
        for actual, team in ((4.0, "BUF"), (16.0, "MIA"), (9.0, "NYJ"), (12.0, "NE"))
    ]
    test = script.test_multiple(players, 0.9)
    assert test is not None
    assert not test.better
    assert script.test_multiple([], 0.9) is None


def test_a_test_with_no_margin_is_never_better(script: ModuleType) -> None:
    test = script.test_multiple([player(2020, 9.0)], 0.9)
    assert test is not None
    assert test.margin is None
    assert not test.better


def test_rows_fit_before_the_tested_seasons_and_skip_small_projections(
    script: ModuleType,
) -> None:
    teams = {(season, "1"): "BUF" for season in range(2014, 2024)} | {
        (season, "2"): "MIA" for season in range(2014, 2024)
    }
    # A new-team player who scores 80% of his projection, fitted and tested.
    players = [
        player(season, 8.0, player_id="2", team=team)
        for season in (2014, 2015)
        for team in ("BUF", "NYJ")
    ]
    players += [player(2020, 8.0, player_id="2", team=team) for team in ("BUF", "NYJ", "NE")]
    # A receiver who stayed, projected under the smallest counted.
    players += [player(2014, 30.0, projected=4.0)]
    found = {row.group: row for row in script.rows(players, teams, 2020, 5.0)}
    assert list(found) == list(script.GROUPS)
    new_team = found[script.NEW_TEAM]
    assert new_team.fitted.players == 4
    assert new_team.tested.players == 3
    assert new_team.multiple == 0.8
    # Every tested player's miss shrinks by the same amount, so the margin is 0.
    assert new_team.test.change < 0
    assert new_team.test.margin == pytest.approx(0.0)
    others = found[script.OTHERS]
    assert others.fitted is None
    assert others.multiple is None
    assert others.test is None


def test_the_report_names_each_group_and_whether_its_multiple_holds(
    script: ModuleType,
) -> None:
    row = script.Row
    lean = script.Lean
    found = [
        row(script.NEW_TEAM, lean(10, -1.0, 0.5, 0.9), lean(12, -1.2, 0.6, 0.88), 0.86, None),
        row(
            script.TIGHT_ENDS,
            lean(5, 0.0, None, 1.0),
            None,
            1.0,
            script.Test(4, 3, -0.2, 0.1),
        ),
        row(script.OTHERS, None, None, None, None),
    ]
    lines = script.report("model:", found, 2020)
    assert lines[0] == "model:"
    text = "\n".join(lines)
    assert "fitted: 10 players, miss -1.00 ± 0.50, scored 0.900 of the points projected" in text
    assert "multiple 0.86, no tested players" in text
    assert "fitted: 5 players, miss +0.00, scored" in text
    assert "tested: none" in text
    assert "squared miss -0.200 ± 0.100 over 3 team games from 2020, better" in text


def test_measure_replays_only_week_one_with_the_source_and_scoring(
    script: ModuleType,
) -> None:
    lines = script.measure(two_seasons(), [2026], "baseline", 0.5, first_tested=2026)
    text = "\n".join(lines)
    assert lines[0] == (
        "baseline, 0.5 points a reception, week 1 of 2026 to 2026, "
        "fitted before 2026 and tested from it:"
    )
    # The running back who moved, the tight end and the receiver who stayed are each
    # counted once, in week 1 alone, and the kicker is left out.
    tested = [lines[lines.index(f"  {name}:") + 2].strip() for name in script.GROUPS]
    assert [line.startswith("tested: 1 players") for line in tested] == [True, True, False, True]
    assert tested[2] == "tested: none"
    assert text.count("fitted: none") == 4


def test_main_loads_the_seasons_and_reports_each_choice(
    script: ModuleType,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    loaded: list[list[int]] = []
    measured: list[tuple[Sequence[int], str, float, int]] = []

    def load_dataset(seasons: list[int], *_: Any) -> Dataset:
        loaded.append(seasons)
        return Dataset({}, {}, Schedule([]))

    def measure(
        dataset: Dataset, seasons: Sequence[int], source: str, ppr: float, **kwargs: Any
    ) -> Any:
        measured.append((seasons, source, ppr, kwargs["first_tested"]))
        return [f"{source} {ppr:g}"]

    monkeypatch.setattr(script, "load_dataset", load_dataset)
    monkeypatch.setattr(script, "measure", measure)
    script.main(
        [
            *("--first", "2018", "--last", "2021", "--first-tested", "2020"),
            *("--sources", "model, baseline", "--ppr", "0,1", "--cache-dir", str(tmp_path)),
        ]
    )
    seasons = [2018, 2019, 2020, 2021]
    assert loaded == [[2017, *seasons]]
    assert measured == [
        (seasons, "model", 0.0, 2020),
        (seasons, "model", 1.0, 2020),
        (seasons, "baseline", 0.0, 2020),
        (seasons, "baseline", 1.0, 2020),
    ]
    out = capsys.readouterr().out
    assert "model 0\n\nmodel 1\n\nbaseline 0\n\nbaseline 1\n\n" in out
    assert out.endswith("nflverse (CC BY 4.0).\n")


def test_by_default_week_one_starts_after_the_first_season_with_snap_counts(
    script: ModuleType,
) -> None:
    assert script.FIRST_SEASON == SNAP_FIRST_SEASON + 1
    assert script.FIRST_TESTED == 2020


@pytest.mark.parametrize(
    ("argv", "error"),
    [
        (["--first", "2020", "--first-tested", "2020"], "--first-tested must be after"),
        (["--last", "2019", "--first-tested", "2020"], "--first-tested must be after"),
        (["--sources", "model,guess"], "unknown source guess"),
        (["--ppr", "half"], "--ppr takes numbers"),
    ],
)
def test_main_refuses_choices_it_cannot_run(
    script: ModuleType, capsys: pytest.CaptureFixture[str], argv: list[str], error: str
) -> None:
    with pytest.raises(SystemExit):
        script.main(argv)
    assert error in capsys.readouterr().err
