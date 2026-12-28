"""`scripts/kicker_pull.py`: the fit of the kickers' pull towards the average kicker on some
seasons and its test on others. Every player, game and season here is made up; no data is
read."""

import importlib.util
import math
import sys
from collections.abc import Callable, Sequence
from dataclasses import replace
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from sportstools.backtest.command import standard_scoring
from sportstools.backtest.models import GradedPlayer
from sportstools.backtest.replay import replay_season
from sportstools.projections.baseline import BaselineConfig
from sportstools.projections.model import UsageModel
from sportstools.projections.models import Dataset
from tests.backtest.builders import graded, season_dataset

SCRIPT = Path(__file__).parents[1] / "scripts" / "kicker_pull.py"


@pytest.fixture(scope="module")
def script() -> ModuleType:
    spec = importlib.util.spec_from_file_location("kicker_pull_script", SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    # A dataclass looks its module up by name.
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def everyone() -> Dataset:
    return season_dataset()


@pytest.fixture(scope="module")
def kickers(script: ModuleType, everyone: Dataset) -> Any:
    return script.only_kickers(everyone)


def tried(dataset: Dataset) -> Dataset:
    """The dataset with an extra point tried in every game."""
    logs = {
        player_id: [replace(log, stats={**log.stats, "xpa": 1.0}) for log in games]
        for player_id, games in dataset.logs.items()
    }
    return replace(dataset, logs=logs)


def kicker(player_id: str, projected: float, actual: float, **fields: Any) -> GradedPlayer:
    return graded(player_id, "K", projected=projected, actual=actual, **fields)


def test_the_setting_in_use_is_the_baselines_and_is_among_those_tried(script: ModuleType) -> None:
    config = script.IN_USE.config()
    default = BaselineConfig()

    assert config.kicker_prior_games == default.kicker_prior_games
    assert config.matchup_low == pytest.approx(default.matchup_low)
    assert config.matchup_high == pytest.approx(default.matchup_high)
    # Kickers were pulled as hard as the players on offence before.
    assert script.BEFORE.pull == default.prior_games
    for setting in (script.IN_USE, script.BEFORE):
        assert setting.pull in script.PULLS
        assert setting.limit in script.LIMITS


def test_a_setting_gives_the_baseline_its_pull_and_its_limit_either_way(
    script: ModuleType,
) -> None:
    config = script.Setting(3.0, 0.05).config()

    assert config.kicker_prior_games == 3.0
    assert config.matchup_low == pytest.approx(0.95)
    assert config.matchup_high == pytest.approx(1.05)


def test_only_the_kickers_are_kept(kickers: Dataset, everyone: Dataset) -> None:
    assert set(kickers.positions.values()) == {"K"}
    assert set(kickers.logs) == {key for key, at in everyone.positions.items() if at == "K"}
    assert kickers.schedule is everyone.schedule


def test_in_use_a_kicker_gets_the_usage_models_projection_and_spread(script: ModuleType) -> None:
    # Long enough that the kickers' spreads rest on their own past misses alone.
    everyone = season_dataset(weeks=14)
    scoring = standard_scoring(script.PPR)
    expected = [
        player
        for week in replay_season(everyone, 2026, scoring, source=UsageModel, positions=("K",))
        for player in week.players
    ]

    kickers = script.only_kickers(everyone)
    found = script.replayed(kickers, 2026, scoring, script.IN_USE, everyone=True)

    assert [player.player_id for player in found] == [player.player_id for player in expected]
    for one, other in zip(found, expected, strict=True):
        assert one.projected == pytest.approx(other.projected)
        assert one.spread == pytest.approx(other.spread)


def never_kicked(dataset: Dataset, player_id: str) -> Dataset:
    """The dataset with one kicker who tried a kick only in 2026's week 4."""
    logs = {
        **dataset.logs,
        player_id: [
            replace(log, stats={"xpa": 1.0} if log.when == (2026, 4) else {})
            for log in dataset.logs[player_id]
        ],
    }
    return replace(dataset, logs=logs)


@pytest.mark.parametrize("kick", ["fga", "xpa"])
def test_a_field_goal_or_an_extra_point_tried_is_a_kick(
    script: ModuleType, kickers: Dataset, kick: str
) -> None:
    log = next(iter(kickers.logs.values()))[0]
    season, week = log.when

    assert script.had_kicked([replace(log, stats={kick: 1.0})], season, week + 1)
    assert not script.had_kicked([replace(log, stats={kick: 0.0})], season, week + 1)
    # Nor does a kick in the week projected itself count.
    assert not script.had_kicked([replace(log, stats={kick: 1.0})], season, week)


@pytest.mark.parametrize(("games_since", "counts"), [(0, True), (15, True), (16, False)])
def test_a_kick_counts_only_in_the_games_a_projection_rests_on(
    script: ModuleType, kickers: Dataset, games_since: int, counts: bool
) -> None:
    assert BaselineConfig().max_games == 16
    log = next(iter(kickers.logs.values()))[0]
    logs = [
        replace(log, season=2026, week=week, stats={"fga": 1.0} if week == 1 else {})
        for week in range(1, games_since + 2)
    ]

    assert script.had_kicked(logs, 2026, games_since + 2) is counts


@pytest.mark.parametrize(("all_of_them", "projected"), [(True, 24), (False, 20)])
def test_the_fit_misses_by_as_much_as_the_replay(
    script: ModuleType, kickers: Dataset, all_of_them: bool, projected: int
) -> None:
    """Both count a kicker once he has tried a kick, or all along with `everyone`."""
    settings = [script.BEFORE, script.Setting(8.0, 0.05)]
    player_id = min(kickers.logs)
    dataset = never_kicked(tried(kickers), player_id)

    misses = script.season_misses(dataset, 2026, settings, everyone=all_of_them)
    replayed = script.season_kickers(dataset, 2026, settings, everyone=all_of_them)

    for setting in settings:
        weeks = [player.week for player in replayed[setting] if player.player_id == player_id]
        assert weeks == ([1, 2, 3, 4, 5, 6] if all_of_them else [5, 6])
        assert len(misses[setting]) == projected
        assert sorted(misses[setting]) == pytest.approx(
            sorted(player.miss for player in replayed[setting])
        )


def test_a_harder_pull_brings_the_projections_together(
    script: ModuleType, kickers: Dataset
) -> None:
    light, hard = script.Setting(1.0, 0.1), script.Setting(50.0, 0.1)
    found = script.season_kickers(kickers, 2026, [light, hard], everyone=True)

    def width(players: Sequence[GradedPlayer]) -> float:
        points = [player.projected for player in players if player.week == 6]
        return max(points) - min(points)

    assert width(found[hard]) < 0.5 * width(found[light])


def test_the_best_setting_misses_least_and_a_tie_goes_to_the_nearest_before(
    script: ModuleType,
) -> None:
    near, far = script.Setting(2.0, 0.1), script.Setting(8.0, 0.1)

    assert script.best({near: 4.5, far: 4.4}) == far
    assert script.best({far: 4.4, near: 4.4}) == near


def test_the_slope_is_the_share_of_a_projected_gap_in_the_scores(script: ModuleType) -> None:
    # Each week's scores are half as far apart as projected, around that week's own level.
    players = [
        kicker(str(at), points, level + 0.5 * points, week=week)
        for week, level in ((5, 1.0), (6, 9.0))
        for at, points in enumerate((6.0, 8.0, 10.0))
    ]

    found = script.slope(players)

    assert found.value == pytest.approx(0.5)
    assert found.margin == pytest.approx(0.0, abs=1e-9)


def test_kickers_all_projected_the_same_have_no_slope(script: ModuleType) -> None:
    assert script.slope([kicker("1", 8.0, 3.0), kicker("2", 8.0, 9.0)]) is None


def test_a_spread_of_the_right_size_is_missed_by_once_its_size(script: ModuleType) -> None:
    right = [kicker("1", 8.0, 13.0, week=5), kicker("2", 8.0, 3.0, week=6)]
    wide = [kicker("1", 8.0, 18.0, week=5), kicker("2", 8.0, -2.0, week=6)]

    assert script.miss_size(right).value == pytest.approx(1.0)
    assert script.miss_size(wide).value == pytest.approx(2.0)
    assert script.miss_size([]) is None


def test_every_two_kickers_of_a_week_make_a_call_from_the_side_favoured(
    script: ModuleType,
) -> None:
    players = [
        kicker("1", 7.0, 12.0),
        kicker("2", 9.0, 10.0),
        kicker("3", 8.0, 10.0),
        kicker("4", 9.0, 10.0, week=6),
    ]

    found = script.calls(players)

    # The one alone in week 6 has nobody to be set against.
    assert [(call.when, call.gap, call.outcome) for call in found] == [
        ((2026, 5), 2.0, 0.0),
        ((2026, 5), 1.0, 0.0),
        ((2026, 5), 1.0, 0.5),
    ]
    assert all(call.confidence > 0.5 for call in found)
    assert found[0].spread == pytest.approx(math.hypot(5.0, 5.0))


def test_two_projected_the_same_make_no_call(script: ModuleType) -> None:
    assert script.calls([kicker("1", 8.0, 3.0), kicker("2", 8.0, 9.0)]) == []


def test_a_weeks_kickers_are_grouped_by_rank(script: ModuleType) -> None:
    players = [kicker(str(at), 20.0 - at, 8.0) for at in range(25)]

    groups = script.ranked(reversed(players))

    assert [len(group) for group in groups] == [3, 9, 8, 5]
    assert [player.projected for player in groups[0]] == [20.0, 19.0, 18.0]


def test_a_change_is_better_only_past_its_margin(script: ModuleType) -> None:
    before = [kicker("1", 8.0, 10.0, week=week) for week in (5, 6, 7)]
    closer = [kicker("1", 9.0, 10.0, week=week) for week in (5, 6, 7)]
    mixed = [
        kicker("1", projected, 10.0, week=week)
        for week, projected in ((5, 10.0), (6, 7.0), (7, 8.0))
    ]

    change = script.set_against(before, closer)

    assert change.value == pytest.approx(-3.0)
    assert script.better(change)
    assert not script.better(script.set_against(before, mixed))
    assert not script.better(script.set_against(before[:1], closer[:1]))  # one week, no margin


def test_the_report_fits_on_some_seasons_and_tries_on_the_others(script: ModuleType) -> None:
    """The fit is asked only for the seasons it is fitted on, and picks the setting that
    misses least there though the seasons after it favour what was there before. Only those
    after are a test, so only they are given a verdict."""
    asked: list[tuple[str, tuple[int, ...]]] = []
    chosen = script.Setting(8.0, 0.1)
    both = script.Setting(8.0, 0.05)

    def miss(seasons: Sequence[int], settings: Sequence[Any]) -> dict[Any, list[float]]:
        asked.append(("fit", tuple(seasons)))
        sizes = {chosen: 2.0, both: 1.0}
        return {setting: [sizes.get(setting, 3.0)] for setting in settings}

    def replay(seasons: Sequence[int], settings: Sequence[Any]) -> dict[Any, list[GradedPlayer]]:
        asked.append(("try", tuple(seasons)))
        off = {script.BEFORE: 1.0, chosen: 2.0, both: 3.0}
        return {
            setting: [
                kicker(str(at), 8.0 + at, 8.0 + at - off[setting], season=season, week=week)
                for season in seasons
                for week in (5, 6)
                for at in range(3)
            ]
            for setting in settings
        }

    lines = script.report(miss, replay, [2013, 2014], [2015])
    text = "\n".join(lines)

    assert asked == [("fit", (2013, 2014)), ("try", (2013, 2014)), ("try", (2015,))]
    assert "The pull alone: a pull of 8, the team's points 10.0% at most." in lines
    assert "The pull and the limit: a pull of 8, the team's points 5.0% at most." in lines
    assert "Fitted, 2013 to 2014: 4 weeks, 12 projections." in lines
    assert "Not fitted, 2015: 2 weeks, 6 projections." in lines
    assert "In use: a pull of 12, the team's points 10.0% at most." in lines
    in_the_fit, in_the_test = text.split("Not fitted, 2015")
    assert "squared miss +3.000 ± 0.000\n" in in_the_fit
    assert "better" not in in_the_fit
    assert "squared miss +3.000 ± 0.000, not better by more than the margin" in in_the_test
    assert "The two against the pull alone: squared miss +5.000 ± 0.000, not" in in_the_test


def test_seasons_with_no_kicker_are_said_to_have_none(script: ModuleType) -> None:
    def none(seasons: Sequence[int], settings: Sequence[Any]) -> dict[Any, list[Any]]:
        return {setting: [] for setting in settings}

    def some(seasons: Sequence[int], settings: Sequence[Any]) -> dict[Any, list[float]]:
        return {setting: [1.0] for setting in settings}

    assert script.report(none, none, [2013, 2014], [2015]) == [
        "No kicker to fit on in 2013 to 2014."
    ]
    lines = script.report(some, none, [2013, 2014], [2015])
    assert lines[-1] == "Not fitted, 2015: no kicker to try the settings on."


@pytest.fixture
def run(
    script: ModuleType,
    everyone: Dataset,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> Callable[[str], str]:
    """Runs the script with some options on made-up seasons, where one kicker tried no kick
    until 2026's week 4, and gives what it printed."""

    class HerePool:
        """A pool whose jobs run at once, in this process."""

        def __init__(self, workers: int) -> None:
            assert workers == 2  # no more than the seasons

        def __enter__(self) -> HerePool:
            return self

        def __exit__(self, *_: object) -> None:
            pass

        def submit(self, job: Any, *given: Any, **named: Any) -> Any:
            result = job(*given, **named)
            return type("Done", (), {"result": staticmethod(lambda: result)})

    dataset = never_kicked(tried(everyone), min(script.only_kickers(everyone).logs))
    loads: list[Sequence[int]] = []

    def load(seasons: Sequence[int], *_: object) -> Dataset:
        loads.append(seasons)
        return dataset

    monkeypatch.setattr(script, "ProcessPoolExecutor", HerePool)
    monkeypatch.setattr(script, "load_dataset", load)
    monkeypatch.setattr(script, "PULLS", (1.0, 12.0))
    monkeypatch.setattr(script, "LIMITS", (0.05, 0.1))

    def printed(options: str) -> str:
        given = f"--fit-first 2025 --fit-last 2025 --last 2026 --workers 99 {options}"
        script.main([*given.split(), "--cache-dir", str(tmp_path)])
        assert len(loads) == 1  # the data is read once
        return capsys.readouterr().out

    return printed


@pytest.mark.parametrize(("options", "projected"), [("", 20), ("--everyone", 24)])
def test_a_run_counts_who_it_is_asked_to_and_prints_its_source(
    run: Callable[[str], str], options: str, projected: int
) -> None:
    printed = run(options)

    assert "Kickers, fitted on 2025." in printed
    assert f"Not fitted, 2026: 6 weeks, {projected} projections." in printed
    assert "nflverse" in printed.splitlines()[-1]


@pytest.mark.parametrize("given", ["--fit-last 2012", "--last 2019", "--workers 0"])
def test_seasons_out_of_order_and_no_workers_are_refused(script: ModuleType, given: str) -> None:
    with pytest.raises(SystemExit):
        script.main(given.split())
