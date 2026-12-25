"""`scripts/full_point_spread.py`: the full-point spread setting fitted on some seasons and
graded on the later ones. Every call and season here is made up; no data is read."""

import importlib.util
import random
import sys
from collections.abc import Sequence
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from sportstools.backtest.compare import Difference
from sportstools.backtest.models import GradedCall, WeekReplay
from sportstools.backtest.scores import (
    Verdict,
    brier_score,
    fit_spread_scale,
    log_loss,
    summarize,
)
from sportstools.lineup.confidence import chance_to_outscore
from sportstools.projections.models import Dataset, Schedule
from sportstools.sleeper.models import ScoringSettings

SCRIPT = Path(__file__).parents[1] / "scripts" / "full_point_spread.py"


@pytest.fixture(scope="module")
def script() -> ModuleType:
    spec = importlib.util.spec_from_file_location("full_point_spread_script", SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    # A dataclass looks its module up by name.
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def call(season: int, week: int, gap: float, spread: float, outcome: float) -> GradedCall:
    """A call stated as its gap and spread give, as the lineup engine states it."""
    confidence = chance_to_outscore(gap, spread, 0.0, 0.0)
    return GradedCall(season, week, "WR", "WR", confidence, gap, spread, outcome)


def made_up(
    seasons: Sequence[int], multiple: float, seed: int, *, weeks: int = 6, per_week: int = 200
) -> list[GradedCall]:
    """Calls with a spread of 5 whose results spread `multiple` times as wide."""
    # Not for security: the seed only makes the made-up results repeatable.
    rng = random.Random(seed)  # noqa: S311
    calls = []
    for season in seasons:
        for week in range(1, weeks + 1):
            for _ in range(per_week):
                gap = rng.uniform(0.0, 10.0)
                finished = gap + rng.gauss(0.0, 5.0 * multiple)
                calls.append(call(season, week, gap, 5.0, float(finished > 0.0)))
    return calls


def test_the_defaults_are_the_runs_behind_the_setting(script: ModuleType) -> None:
    # The 2013 to 2026 fit, 20 made-up leagues a week, and the model's fitting seasons.
    assert (script.FIRST_SEASON, script.FIT_LAST, script.LEAGUES) == (2013, 2019, 20)


def test_a_full_point_gives_every_position_the_full_point_setting(script: ModuleType) -> None:
    assert script.replayed_setting(ScoringSettings({"rec": 1.0})) == pytest.approx(1.03)
    assert script.replayed_setting(ScoringSettings({"rec": 0.5})) == pytest.approx(0.99)


def test_a_bonus_for_one_position_cannot_be_graded_by_one_ratio(script: ModuleType) -> None:
    with pytest.raises(script.SettingsDifferError, match="settings differ"):
        script.replayed_setting(ScoringSettings({"rec": 0.5, "bonus_rec_te": 0.5}))


def test_a_call_at_a_ratio_states_what_its_wider_spread_gives(script: ModuleType) -> None:
    before = call(2020, 1, 2.0, 5.0, 1.0)
    after = script.at_ratio(before, 2.0)
    assert after.spread == pytest.approx(10.0)
    assert after.confidence == pytest.approx(chance_to_outscore(2.0, 10.0, 0.0, 0.0))
    assert after.confidence < before.confidence
    assert (after.gap, after.outcome, after.when) == (before.gap, before.outcome, before.when)


def test_the_restated_gap_finds_a_call_its_spread_does_not_give(script: ModuleType) -> None:
    calls = [call(2020, 1, 2.0, 5.0, 1.0), call(2020, 2, 0.0, 0.0, 0.5)]
    assert script.restated_gap(calls) == pytest.approx(0.0)
    off = GradedCall(2020, 1, "WR", "WR", 0.7, 2.0, 5.0, 1.0)
    assert script.restated_gap([*calls, off]) == pytest.approx(
        0.7 - chance_to_outscore(2.0, 5.0, 0.0, 0.0)
    )
    # A call stated below what its gap and spread give is as far off as one stated above.
    under = GradedCall(2020, 1, "WR", "WR", 0.55, 2.0, 5.0, 1.0)
    assert script.restated_gap([*calls, under]) == pytest.approx(
        chance_to_outscore(2.0, 5.0, 0.0, 0.0) - 0.55
    )
    assert script.restated_gap([]) == 0.0


def test_the_calls_split_after_the_last_season_fitted(script: ModuleType) -> None:
    calls = [call(season, 1, 1.0, 5.0, 1.0) for season in (2018, 2019, 2020, 2021)]
    fitted, tested = script.split(calls, 2019)
    assert [one.season for one in fitted] == [2018, 2019]
    assert [one.season for one in tested] == [2020, 2021]


def test_the_fit_is_a_setting_the_spreads_were_replayed_at_times_the_multiple(
    script: ModuleType,
) -> None:
    calls = made_up((2013, 2014), 1.5, seed=1)
    multiple = fit_spread_scale(calls)
    assert multiple is not None
    assert multiple.low is not None
    assert multiple.high is not None
    fit = script.fit_setting(calls, 1.03)
    assert fit.setting == pytest.approx(1.03 * multiple.scale)
    assert fit.low == pytest.approx(1.03 * multiple.low)
    assert fit.high == pytest.approx(1.03 * multiple.high)
    assert (fit.weeks, fit.calls) == (12, 2400)
    assert 1.03 * 1.2 < fit.setting < 1.03 * 1.8
    assert script.fit_setting([], 1.03) is None


def test_a_fit_on_one_week_gives_a_setting_and_no_range(script: ModuleType) -> None:
    calls = made_up((2013,), 1.5, seed=13, weeks=1)
    multiple = fit_spread_scale(calls)
    assert multiple is not None
    assert multiple.margin is None
    fit = script.fit_setting(calls, 1.03)
    assert fit.setting == pytest.approx(1.03 * multiple.scale)
    assert (fit.low, fit.high, fit.weeks) == (None, None, 1)
    assert script._range(fit) == "no range"


def test_graded_at_the_setting_replayed_the_calls_score_as_they_are(script: ModuleType) -> None:
    calls = made_up((2020, 2021), 1.0, seed=2, weeks=3, per_week=50)
    graded = script.grade_at(calls, 1.03, 1.03, "in place")
    band = summarize(calls)
    assert band is not None
    assert graded.log_loss == pytest.approx(log_loss(calls))
    assert graded.brier == pytest.approx(brier_score(calls))
    assert (graded.stated, graded.right, graded.margin) == pytest.approx(
        (band.stated, band.right, band.margin)
    )
    assert graded.verdict == band.verdict
    assert graded.difference is None


def test_graded_at_another_setting_every_spread_moves_by_the_ratio(script: ModuleType) -> None:
    calls = made_up((2020, 2021), 2.0, seed=3, weeks=3, per_week=50)
    graded = script.grade_at(calls, 1.03, 2.06, "wider")
    doubled = [script.at_ratio(one, 2.0) for one in calls]
    assert graded.setting == 2.06
    assert graded.log_loss == pytest.approx(log_loss(doubled))
    assert graded.brier == pytest.approx(brier_score(doubled))
    with pytest.raises(ValueError, match="no calls"):
        script.grade_at([], 1.03, 0.99, "none")


def test_each_setting_has_the_backtest_verdict_on_its_calls(script: ModuleType) -> None:
    # Results twice as wide as the spreads: the calls state too much until the spreads widen.
    calls = made_up((2020, 2021), 2.0, seed=14)
    assert script.grade_at(calls, 1.03, 1.03, "in place").verdict == Verdict.TOO_CONFIDENT
    assert script.grade_at(calls, 1.03, 2.06, "wider").verdict == Verdict.IN_LINE


def test_the_difference_is_the_log_loss_less_the_one_set_against(script: ModuleType) -> None:
    calls = made_up((2020, 2021), 2.0, seed=4, weeks=4, per_week=100)
    against = [script._scale_loss(one, 0.99 / 1.03) for one in calls]
    own = script.grade_at(calls, 1.03, 0.99, "own")
    wider = script.grade_at(calls, 1.03, 2.06, "wider", against)
    assert wider.difference is not None
    assert wider.difference.value == pytest.approx(wider.log_loss - own.log_loss)
    # Results twice as wide as the spreads fit the doubled spreads better, by far more than
    # chance alone would give over 8 weeks.
    assert wider.difference.value < 0.0
    assert wider.difference.shown


def test_the_fit_rests_on_the_earlier_seasons_alone(script: ModuleType) -> None:
    # The later seasons' results spread twice as wide, which the fit must not see.
    calls = made_up((2013, 2014), 1.0, seed=5) + made_up((2015, 2016), 2.0, seed=6)
    found = script.measure(calls, 1.03, 2014)
    assert found is not None
    assert found.replayed == 1.03
    assert 0.9 < found.fitted.setting < 1.2
    assert found.tested.setting > 1.5
    assert (found.fitted.calls, found.tested.calls) == (2400, 2400)
    labels = [(row.setting, row.label) for row in found.grades]
    assert labels == [
        (round(found.fitted.setting, 2), "the 2013 to 2014 fit"),
        (0.99, "the model's own (MODEL_SPREAD_SCALE)"),
        (1.03, "in place (MODEL_FULL_POINT_SPREAD_SCALE)"),
    ]
    fit, own, in_place = found.grades
    assert own.difference is None
    assert fit.difference is not None
    assert in_place.difference is not None
    assert fit.difference.value == pytest.approx(fit.log_loss - own.log_loss)
    assert in_place.difference.value == pytest.approx(in_place.log_loss - own.log_loss)
    # Wider spreads fit the later seasons better.
    assert in_place.difference.value < 0.0


def test_a_fit_that_holds_on_the_later_seasons_beats_the_own_setting(
    script: ModuleType,
) -> None:
    calls = made_up((2013, 2014), 2.0, seed=7) + made_up((2015, 2016), 2.0, seed=8)
    found = script.measure(calls, 1.03, 2014)
    assert found is not None
    fit = found.grades[0]
    # Far wider than either setting graded beside it.
    assert fit.setting > 1.5
    assert fit.difference is not None
    assert fit.difference.value < 0.0
    assert fit.difference.shown


def test_nothing_is_measured_without_calls_on_both_sides(script: ModuleType) -> None:
    calls = made_up((2013, 2014), 1.0, seed=9, weeks=2, per_week=10)
    assert script.measure(calls, 1.03, 2014) is None
    assert script.measure(calls, 1.03, 2012) is None


def test_the_report_gives_each_setting_and_its_difference(script: ModuleType) -> None:
    found = script.Measure(
        1.03,
        script.Fit(1.0412, 0.9871, 1.0983, 120, 120_960),
        script.Fit(1.0213, 0.9702, 1.0751, 121, 121_968),
        (
            script.Grade(
                "the 2013 to 2019 fit",
                1.04,
                0.65012,
                0.22981,
                0.619,
                0.622,
                0.004,
                Verdict.IN_LINE,
                Difference(-0.00031, 0.00042),
            ),
            script.Grade(
                "the model's own (MODEL_SPREAD_SCALE)",
                0.99,
                0.65043,
                0.22993,
                0.624,
                0.622,
                0.004,
                Verdict.IN_LINE,
            ),
            script.Grade(
                "in place (MODEL_FULL_POINT_SPREAD_SCALE)",
                1.03,
                0.65,
                0.2298,
                0.62,
                0.622,
                None,
                Verdict.TOO_FEW,
                Difference(-0.0006, 0.0005),
            ),
        ),
    )
    lines = script.report(found, "2013 to 2019", "2020 to 2026")
    assert lines == [
        (
            "Fitted on 2013 to 2019: 120 weeks, 120,960 calls. The setting that fits best is "
            "1.041 (0.987 to 1.098)."
        ),
        (
            "Graded on 2020 to 2026: 121 weeks, 121,968 calls. Fitted on those alone, it would be "
            "1.021 (0.970 to 1.075)."
        ),
        "",
        "2020 to 2026, with every spread at each setting:",
        (
            "  1.04, the 2013 to 2019 fit: log loss 0.650120, Brier 0.229810, stated 61.9%, "
            "right 62.2% ± 0.4%, in line"
        ),
        (
            "  0.99, the model's own (MODEL_SPREAD_SCALE): log loss 0.650430, Brier 0.229930, "
            "stated 62.4%, right 62.2% ± 0.4%, in line"
        ),
        (
            "  1.03, in place (MODEL_FULL_POINT_SPREAD_SCALE): log loss 0.650000, Brier 0.229800, "
            "stated 62.0%, right 62.2%, too few weeks to say"
        ),
        "",
        "Log loss less 0.99's, with its 95% margin by week:",
        (
            "  1.04, the 2013 to 2019 fit: -0.000310 ± 0.000420, inside the margin, so no "
            "difference is shown"
        ),
        (
            "  1.03, in place (MODEL_FULL_POINT_SPREAD_SCALE): -0.000600 ± 0.000500, lower by more "
            "than the margin"
        ),
    ]


@pytest.mark.parametrize(
    ("difference", "reading"),
    [
        (Difference(0.0012, 0.0005), "higher by more than the margin"),
        (Difference(-0.0012, None), "too few weeks to give a margin"),
    ],
)
def test_a_difference_reads_as_its_margin_says(
    script: ModuleType, difference: Difference, reading: str
) -> None:
    assert script._reading(difference) == reading


def test_a_difference_that_rounds_to_nothing_has_no_minus(script: ModuleType) -> None:
    assert script._signed(-0.0000004) == "+0.000000"
    assert script._signed(-0.0000216) == "-0.000022"
    assert script._signed(0.0012) == "+0.001200"


def test_a_fit_with_no_range_says_so(script: ModuleType) -> None:
    assert script._range(script.Fit(1.0, None, None, 1, 10)) == "no range"


def test_the_setup_names_the_scoring_the_setting_and_the_leagues(script: ModuleType) -> None:
    assert script.setup("2013 to 2026", 241, 1.03, 20, 1) == [
        (
            "The usage model, standard, with 1 point for each reception, over 2013 to 2026: 241 "
            "weeks replayed with every spread at 1.03 (MODEL_FULL_POINT_SPREAD_SCALE)."
        ),
        (
            "20 made-up leagues a week of 12 teams, seed 1, each team starting QB, RB, RB, WR, WR, "
            "TE, FLEX, K."
        ),
    ]


# One season fitted on and one graded.
ONE_EACH = ["--first", "2019", "--fit-last", "2019", "--last", "2020"]


def _fake_run(
    script: ModuleType, monkeypatch: pytest.MonkeyPatch, calls: list[GradedCall]
) -> dict[str, Any]:
    asked: dict[str, Any] = {}

    def load_dataset(seasons: list[int], *_: Any) -> Dataset:
        asked["loaded"] = seasons
        return Dataset({}, {}, Schedule([]))

    def replay(dataset: Dataset, seasons: Sequence[int], scoring: Any, **kwargs: Any) -> Any:
        asked["replayed"] = (list(seasons), scoring.weights["rec"], kwargs["source"])
        return [WeekReplay(one.season, one.week, ()) for one in {c.when: c for c in calls}.values()]

    def grade(weeks: Any, **kwargs: Any) -> list[GradedCall]:
        asked["graded"] = kwargs
        return calls

    monkeypatch.setattr(script, "load_dataset", load_dataset)
    monkeypatch.setattr(script, "replay", replay)
    monkeypatch.setattr(script, "grade", grade)
    monkeypatch.setattr(script, "source_factory", lambda name: f"factory:{name}")
    return asked


def test_main_replays_a_full_point_and_grades_the_later_seasons(
    script: ModuleType,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    calls = made_up((2013, 2014), 1.0, seed=10, weeks=2, per_week=100) + made_up(
        (2015, 2016), 1.0, seed=11, weeks=2, per_week=100
    )
    asked = _fake_run(script, monkeypatch, calls)
    argv = ["--first", "2013", "--fit-last", "2014", "--last", "2016", "--leagues", "3"]
    script.main([*argv, "--seed", "7", "--cache-dir", str(tmp_path)])
    assert asked["loaded"] == [2012, 2013, 2014, 2015, 2016]
    assert asked["replayed"] == ([2013, 2014, 2015, 2016], 1.0, "factory:model")
    assert asked["graded"] == {"leagues": 3, "seed": 7}
    out = capsys.readouterr().out
    lines = out.splitlines()
    assert lines[0].startswith("The usage model, standard, with 1 point for each reception, ")
    assert "over 2013 to 2016: 8 weeks replayed with every spread at 1.03" in lines[0]
    assert lines[1].startswith("3 made-up leagues a week of 12 teams, seed 7,")
    assert lines[3].startswith("Fitted on 2013 to 2014: 4 weeks, 400 calls.")
    assert lines[4].startswith("Graded on 2015 to 2016: 4 weeks, 400 calls.")
    assert "Log loss less 0.99's, with its 95% margin by week:" in lines
    assert out.endswith("nflverse (CC BY 4.0). Player ids: DynastyProcess.\n")


def test_main_refuses_calls_whose_spread_does_not_give_their_confidence(
    script: ModuleType, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    off = GradedCall(2020, 1, "WR", "WR", 0.9, 1.0, 5.0, 1.0)
    _fake_run(script, monkeypatch, [off])
    with pytest.raises(SystemExit, match="confidence is"):
        script.main([*ONE_EACH, "--cache-dir", str(tmp_path)])


def test_main_says_when_one_side_has_no_call(
    script: ModuleType, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _fake_run(script, monkeypatch, made_up((2019,), 1.0, seed=12, weeks=2, per_week=5))
    with pytest.raises(SystemExit, match="no call to fit"):
        script.main([*ONE_EACH, "--cache-dir", str(tmp_path)])


@pytest.mark.parametrize(
    ("argv", "error"),
    [
        (["--first", "2020", "--fit-last", "2019"], "--fit-last must be from --first"),
        (["--fit-last", "2026", "--last", "2026"], "--fit-last must be from --first"),
        (["--leagues", "0"], "must be at least 1"),
    ],
)
def test_main_refuses_choices_it_cannot_run(
    script: ModuleType, capsys: pytest.CaptureFixture[str], argv: list[str], error: str
) -> None:
    with pytest.raises(SystemExit):
        script.main(argv)
    assert error in capsys.readouterr().err
