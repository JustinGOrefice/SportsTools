"""`scripts/backtest_stash.py`: the rates players are valued from, and how the two are set
against each other. Every player and game here is made up; no data is read."""

import importlib.util
import math
import sys
from argparse import Namespace
from collections.abc import Callable, Iterator
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from sportstools.projections.nflverse import Row
from sportstools.values.ages import AgeCurve, SeasonLine

SCRIPT = Path(__file__).parents[1] / "scripts" / "backtest_stash.py"


@pytest.fixture(scope="module")
def script() -> ModuleType:
    spec = importlib.util.spec_from_file_location("backtest_stash_script", SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    # A dataclass looks its module up by name.
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def played(player: str, season: int, week: int, yards: float, **changes: Any) -> Row:
    """A receiver's game: ten targets, five catches and `yards`."""
    row: dict[str, Any] = {
        "player_id": player,
        "position": "WR",
        "season": season,
        "week": week,
        "season_type": "REG",
        "team": "LV",
        "opponent_team": "BUF",
        "targets": 10,
        "receptions": 5,
        "receiving_yards": yards,
    }
    return row | changes


def meeting(season: int, week: int, **changes: Any) -> Row:
    """Oakland at home to Buffalo, as nflverse's schedule named the Raiders before 2020."""
    row: dict[str, Any] = {
        "season": season,
        "week": week,
        "game_type": "REG",
        "gameday": f"{season}-10-01",
        "gametime": "13:00",
        "home_team": "OAK",
        "away_team": "BUF",
        "home_score": 20,
        "spread_line": 0.0,
        "total_line": 40.0,
    }
    return row | changes


def games(script: ModuleType, stats: list[Row], schedule: list[Row]) -> Any:
    return script.GameRows(stats, schedule, {}, [])


STATS = [
    *(played("00-1", 2018, week, 60.0) for week in range(1, 17)),
    *(played("00-1", 2019, week, 80.0) for week in range(1, 9)),
    *(played("00-2", 2019, week, 20.0, targets=4, receptions=2) for week in range(1, 9)),
]
SCHEDULE = [meeting(season, week) for season in (2018, 2019) for week in range(1, 18)]


class Frame:
    """The little of a data frame that the script uses."""

    def __init__(self, rows: list[Row]) -> None:
        self.rows = rows
        self.columns = list(rows[0])

    def select(self, *columns: Any) -> Frame:
        return self

    def iter_rows(self, *, named: bool) -> Iterator[Row]:
        assert named
        return iter(self.rows)


def test_the_usage_model_s_files_are_read_for_the_season_and_the_one_before(
    script: ModuleType, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    asked: list[list[int]] = []

    def file(rows: list[Row]) -> Callable[[list[int]], Frame]:
        def load(seasons: list[int]) -> Frame:
            asked.append(seasons)
            return Frame(rows)

        return load

    snap = {
        "season": 2019,
        "week": 1,
        "game_type": "REG",
        "pfr_player_id": "Made00",
        "offense_pct": 0.8,
    }
    report: Row = {"season": 2019, "week": 1, "gsis_id": "00-1", "report_status": "Out"}
    package, config = ModuleType("nflreadpy"), ModuleType("nflreadpy.config")
    package.__dict__.update(
        load_player_stats=file(STATS),
        load_schedules=file(SCHEDULE),
        load_snap_counts=file([snap]),
        load_injuries=file([report]),
        load_players=lambda: Frame([{"gsis_id": "00-1", "pfr_id": "Made00"}]),
    )
    kept: dict[str, Any] = {}
    config.__dict__.update(update_config=kept.update)
    monkeypatch.setitem(sys.modules, "nflreadpy", package)
    monkeypatch.setitem(sys.modules, "nflreadpy.config", config)

    rows = script.load_games(2019, tmp_path)

    assert asked == [[2018, 2019]] * 4
    assert kept["cache_dir"] == tmp_path
    assert rows == script.GameRows(STATS, SCHEDULE, {("00-1", 2019, 1): 0.8}, [report])


def test_the_season_long_rate_blends_the_games_so_far_with_last_season(script: ModuleType) -> None:
    past = script.Past(
        [SeasonLine("a", "WR", 2018, 24, games=10, points=100.0)],
        {("a", 2019): {1: 20.0, 2: 10.0, 9: 50.0}, ("b", 2019): {2: 6.0}, ("c", 2019): {9: 9.0}},
    )

    rates = script.season_rates(2019, 8, past)

    # Two games of 15 and four of last season's 10. A player with no game by week 8 has none.
    assert rates == {"a": pytest.approx((30 + 40) / 6), "b": pytest.approx(6.0)}


def test_the_usage_rate_covers_a_team_that_has_moved_since(script: ModuleType) -> None:
    rates = script.usage_rates(2019, 8, games(script, STATS, SCHEDULE))

    # Half a point for each of about 5 catches and a tenth for each of about 80 yards. The
    # schedule's "OAK" is the statistics' "LV": without that neither player has a game.
    assert set(rates) == {"00-1", "00-2"}
    assert rates["00-1"] == pytest.approx(10.0, abs=1.5)
    assert rates["00-1"] > rates["00-2"] > 0


def test_the_usage_rate_sees_nothing_from_after_the_week(script: ModuleType) -> None:
    known = script.usage_rates(2019, 8, games(script, STATS, SCHEDULE))

    later_games = [played("00-1", 2019, week, 300.0, receptions=10) for week in range(9, 17)]
    later_lines = [
        {**row, "total_line": 70.0} if script._when(row) > (2019, 9) else row for row in SCHEDULE
    ]
    # Some of nflverse's files hold the season and the week as decimals.
    injuries = [
        {
            "season": 2019.0,
            "week": 12.0,
            "game_type": "REG",
            "team": "OAK",
            "gsis_id": "00-1",
            "report_status": "Out",
        }
    ]
    rows = script.GameRows([*STATS, *later_games], later_lines, {}, injuries)
    assert script.usage_rates(2019, 8, rows) == known


def test_the_next_week_s_line_and_injury_report_are_known(script: ModuleType) -> None:
    known = script.usage_rates(2019, 8, games(script, STATS, SCHEDULE))

    next_line = [
        {**row, "total_line": 50.0} if script._when(row) == (2019, 9) else row for row in SCHEDULE
    ]
    assert script.usage_rates(2019, 8, games(script, STATS, next_line))["00-1"] > known["00-1"]
    ruled_out = {
        "season": 2019,
        "week": 9,
        "game_type": "REG",
        "team": "OAK",
        "gsis_id": "00-1",
        "report_status": "Out",
    }
    rows = script.GameRows(STATS, SCHEDULE, {}, [ruled_out])
    # His teammate is handed part of his chances for that week.
    assert script.usage_rates(2019, 8, rows)["00-2"] > known["00-2"]


def valued(script: ModuleType, player: str, projected: float, actual: float = 0.0) -> Any:
    return script.Valued(2019, "WR", player, 0.5, projected, actual)


def test_only_pairs_in_opposite_orders_are_set_against_each_other(script: ModuleType) -> None:
    season_long = [
        valued(script, "a", 30.0, 50.0),
        valued(script, "b", 10.0, 80.0),
        valued(script, "c", 5.0, 0.0),
        valued(script, "d", 5.0, 0.0),
    ]
    usage = [valued(script, "a", 12.0), valued(script, "b", 20.0), valued(script, "c", 5.0)]
    # Level by the season-long rate and not by the usage model's, so in no order to oppose.
    season_long.append(valued(script, "e", 5.0, 90.0))
    usage.append(valued(script, "e", 6.0))

    pairs = script.opposite_orders(season_long, usage)

    # a and b only: the season-long rate has a ahead by 20 and the usage model b by 8, and b
    # added 30 more. d is not near the starters by the usage model's rate.
    assert pairs == [script.Pair(2019, 28.0, -30.0)]
    # The pair is told from the season-long rate's side whichever player is listed first.
    assert script.opposite_orders(season_long[::-1], usage) == pairs


def test_the_table_of_opposite_orders_leaves_level_pairs_out_of_the_share(
    script: ModuleType, capsys: pytest.CaptureFixture[str]
) -> None:
    pairs = [
        script.Pair(2019, 30.0, 5.0),
        script.Pair(2020, 20.0, 5.0),
        script.Pair(2020, 20.0, -5.0),
        script.Pair(2020, 20.0, 0.0),
    ]

    script.report_opposite("Seasons", pairs, [0, 25, 90])

    shown = [line.split() for line in capsys.readouterr().out.splitlines()]
    assert shown[-2] == ["0", "4", "1", "0.67", "0.50", "to", "1.00"]
    # One season gives no range, and no pair is 90 points apart.
    assert shown[-1] == ["25", "1", "0", "1.00", "one", "season"]


def test_the_free_agents_behind_the_pairs_are_counted(
    script: ModuleType, capsys: pytest.CaptureFixture[str]
) -> None:
    pairs = [
        script.Pair(2019, 30.0, 5.0, "a"),
        script.Pair(2019, 20.0, 5.0, "a"),
        script.Pair(2019, 20.0, -5.0, "b"),
        # The same player a season later is another chance to be right.
        script.Pair(2020, 20.0, 5.0, "a"),
    ]

    script.report("Seasons", [], pairs, [0, 25])

    shown = [line.split() for line in capsys.readouterr().out.splitlines()]
    assert shown[-2][:4] == ["0", "4", "3", "0.75"]
    assert shown[-1][:4] == ["25", "1", "1", "1.00"]


def test_one_season_has_no_range(script: ModuleType) -> None:
    pairs = [script.Pair(2020, 20.0, 5.0), script.Pair(2020, 20.0, -5.0)]

    assert all(math.isnan(end) for end in script.win_range(pairs, 0))


@pytest.mark.parametrize(
    ("arguments", "reason"),
    [
        # Snap counts start in 2013, and the model reads the season before too.
        (["--rate", "usage", "--first", "2013"], "--first must be 2014 or later"),
        (["--rate", "both", "--week", "16"], "--week must leave a week to project"),
        (["--rate", "both", "--held-out-from", "2019"], "--held-out-from is always 2020"),
        (["--rate", "usage", "--held-out-from", "2021"], "--held-out-from is always 2020"),
        (["--first", "2010", "--last", "2009"], "--last must not be before --first"),
        (["--ahead", "0"], "--ahead must be at least 1"),
        (["--first", "1999"], "--first must be after 1999"),
        (["--last", "2100"], "the last season played in full"),
    ],
)
def test_arguments_that_cannot_be_checked_are_refused(
    script: ModuleType,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    arguments: list[str],
    reason: str,
) -> None:
    monkeypatch.setattr(sys, "argv", ["backtest_stash.py", *arguments])

    with pytest.raises(SystemExit) as stopped:
        script.main()

    assert stopped.value.code == 2
    assert reason in capsys.readouterr().err


# Made-up receivers, each scoring the same yards in every game of every season: the first
# gains 150 a game, and each one after him 12 less.
PLAYERS = 12


def made_up_games(season: int) -> list[Row]:
    return [
        played(f"00-{number:02}", season, week, 150.0 - 12.0 * number)
        for number in range(PLAYERS)
        for week in range(1, 17)
    ]


def late_starter(season: int) -> list[Row]:
    """The best receiver, who plays from week 9 of each season on."""
    return [played("00-99", season, week, 200.0) for week in range(9, 17)]


@pytest.fixture
def made_up(script: ModuleType, monkeypatch: pytest.MonkeyPatch) -> None:
    """Seasons of made-up receivers from 22 to 26 in a league that starts four of them."""

    def load(first: int, last: int, _cache_dir: Path) -> Any:
        rows = [
            row
            for season in range(first, last + 1)
            for row in [*made_up_games(season), *late_starter(season)]
        ]
        weekly: dict[tuple[str, int], dict[int, float]] = {}
        totals: dict[tuple[str, int], float] = {}
        for row in rows:
            key = (str(row["player_id"]), int(str(row["season"])))
            points = 2.5 + float(str(row["receiving_yards"])) / 10
            weekly.setdefault(key, {})[int(str(row["week"]))] = points
            totals[key] = totals.get(key, 0.0) + points
        lines = [
            SeasonLine(player, "WR", season, 22 + (int(player[-2:]) + season) % 5, 16, points)
            for (player, season), points in totals.items()
        ]
        return script.Past(lines, weekly)

    def load_games(season: int, _cache_dir: Path) -> Any:
        window = (season - 1, season)
        stats = [row for one in window for row in [*made_up_games(one), *late_starter(one)]]
        return games(script, stats, [meeting(s, w) for s in window for w in range(1, 18)])

    monkeypatch.setattr(script, "load", load)
    monkeypatch.setattr(script, "load_games", load_games)
    monkeypatch.setattr(script, "STARTERS", {"WR": 4})


@pytest.mark.usefixtures("made_up")
def test_both_rates_value_the_players_who_have_played_by_the_week(
    script: ModuleType, tmp_path: Path
) -> None:
    args = Namespace(rate="both", week=8, ahead=1, without_spread=False, cache_dir=tmp_path)

    graded = script.value_seasons([2019], args, script.load(1999, 2020, tmp_path))

    # The eight best of the receivers with a game by week 8, and not the one still to come,
    # whom the usage model projects from last season.
    best = {f"00-{number:02}" for number in range(8)}
    assert {kind: {item.player_id for item in graded[kind][2019].valued} for kind in graded} == {
        "season": best,
        "usage": best,
    }
    # The free agents are the third and fourth best.
    free = {pair.free_agent for pair in graded["season"][2019].pairs}
    assert free == {"00-02", "00-03"}


@pytest.mark.usefixtures("made_up")
def test_both_rates_are_shown_on_the_same_seasons(
    script: ModuleType, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    arguments = ["--rate", "both", "--first", "2018", "--last", "2020", "--ahead", "2"]
    monkeypatch.setattr(sys, "argv", ["backtest_stash.py", *arguments, "--margins", "0"])

    script.main()

    shown = capsys.readouterr().out
    assert "2018: 8 players" in shown
    season_long, usage = (
        shown.index("the season-long rate."),
        shown.index("the usage model's rate,"),
    )
    assert season_long < usage
    # Each rate has the seasons the model was fitted on and the one held out.
    assert shown.count("Seasons 2018 to 2019 (usage model fitted on these)") == 3
    assert shown.count("Seasons 2020 to 2020 (held out)") == 3
    assert "opposite orders" in shown


@pytest.mark.usefixtures("made_up")
@pytest.mark.parametrize(
    ("season", "title"),
    [
        ("2018", "Seasons 2018 to 2018 (usage model fitted on these)"),
        ("2021", "Seasons 2021 to 2021 (held out)"),
    ],
)
def test_only_the_seasons_valued_are_named(
    script: ModuleType,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    season: str,
    title: str,
) -> None:
    arguments = ["--rate", "usage", "--first", season, "--last", season, "--ahead", "2"]
    monkeypatch.setattr(sys, "argv", ["backtest_stash.py", *arguments, "--margins", "0"])

    script.main()

    shown = capsys.readouterr().out.splitlines()
    assert [line for line in shown if line.startswith("Seasons")] == [title]


@pytest.mark.usefixtures("made_up")
def test_the_season_long_rate_alone_needs_no_other_downloads(
    script: ModuleType, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(script, "load_games", None)
    arguments = ["--first", "2015", "--last", "2016", "--ahead", "2", "--margins", "0"]
    monkeypatch.setattr(sys, "argv", ["backtest_stash.py", *arguments])

    script.main()

    shown = capsys.readouterr().out
    assert "Seasons 2015 to 2015 (margin chosen on these)" in shown
    assert "Seasons 2016 to 2016 (held out)" in shown
    assert "Valued from" not in shown
    assert "opposite orders" not in shown


def test_defenders_have_curves_and_the_league_starts_none(script: ModuleType) -> None:
    lines = [
        SeasonLine(f"{position}-{number}", position, 2019, 25, 16, 160.0 - number)
        for position in ("WR", "DL")
        for number in range(90)
    ]
    past = script.Past(lines, {(line.player_id, 2019): {1: line.points} for line in lines})
    curve = {position: AgeCurve(position, {25: (1.0, 1.0, 1.0)}, 40) for position in ("WR", "DL")}

    valued, pairs = script.value_season(
        2019, 1, past, curve, {line.player_id: line.rate for line in lines}
    )

    assert {item.position for item in valued} == {"WR"}
    assert pairs


def test_what_a_player_added_is_counted_for_every_game_and_for_those_he_played(
    script: ModuleType,
) -> None:
    # Twelve games of 20 points in 2020 and one of 5 in 2021, over a replacement player's 10.
    weekly = {("a", 2020): dict.fromkeys(range(1, 13), 20.0), ("a", 2021): {3: 5.0}}

    assert script.actual_later({2020: 240.0, 2021: 5.0}, 2019, 2, 10.0) == pytest.approx(80.0)
    assert script.added_in_games(weekly, "a", 2019, 2, 10.0) == pytest.approx(120.0)


@pytest.mark.usefixtures("made_up")
def test_the_spread_can_be_left_out(
    script: ModuleType, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    curve = AgeCurve("WR", {24: (1.0, 1.0, 1.0)}, 40, (0.4,))
    monkeypatch.setattr(script, "fit", lambda _lines: None)
    monkeypatch.setattr(script, "curves", lambda _fit: {"WR": curve})
    past = script.load(1999, 2020, tmp_path)

    def last_of(*, without: bool) -> float:
        args = Namespace(rate="season", week=8, ahead=1, without_spread=without, cache_dir=tmp_path)
        valued = script.value_seasons([2019], args, past)["season"][2019].valued
        return min(item.projected for item in valued)

    # The eighth best of a league that starts four adds nothing but by the chance he does better.
    assert last_of(without=True) == 0
    assert last_of(without=False) > 0


def test_the_report_gives_the_share_that_paid_off_and_the_share_that_lost(
    script: ModuleType, capsys: pytest.CaptureFixture[str]
) -> None:
    actual = {2018: (30.0, 0.0), 2019: (-5.0, 10.0)}
    pairs = [script.Pair(year, 65.0, more, "a") for year, found in actual.items() for more in found]

    script.report("Made up", [script.Valued(2018, "WR", "a", 0.2, 50.0, 40.0, 45.0)], pairs, [60])

    shown = capsys.readouterr().out.splitlines()
    assert shown[3].split() == ["0.0", "to", "0.5", "1", "50.0", "40.0", "45.0"]
    margin, count, free, paid, *_, lost, projected, more = shown[5].split()
    assert (margin, count, free, paid, lost) == ("60", "4", "2", "0.50", "0.25")
    assert (projected, more) == ("65.0", "8.8")
