"""`scripts/draft_forecast.py`: how it reads the seasons, fits the forecast the draft board
ranks players by and checks it. Every player and season here is made up; no data is read."""

import importlib.util
import math
import random
import re
import sys
from dataclasses import replace
from datetime import date
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from sportstools.draft.forecast import (
    CHARTED,
    FITTED,
    POSITIONS,
    UNDRAFTED,
    USUAL_AGE,
    Candidate,
    PlayedSeason,
)
from sportstools.projections.nflverse import Row

SCRIPT = Path(__file__).parents[1] / "scripts" / "draft_forecast.py"


@pytest.fixture(scope="module")
def script() -> ModuleType:
    spec = importlib.util.spec_from_file_location("draft_forecast_script", SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    # A dataclass looks its module up by name.
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def total(player: str, position: str, season: int, **fields: Any) -> Row:
    row = {"player_id": player, "position": position, "season": season, "games": 16}
    return row | {"recent_team": "KC"} | fields


def rostered(player: str, position: str, season: int, **fields: Any) -> Row:
    row = {
        "gsis_id": player,
        "position": position,
        "season": season,
        "week": 1,
        "team": "KC",
        "status": "ACT",
        "entry_year": None,
        "draft_number": None,
        "birth_date": None,
    }
    return row | fields


def test_a_season_is_read_at_half_a_point_a_catch(script: ModuleType) -> None:
    rows = [
        total("a", "RB", 2010, rushing_yards=1000, receptions=40, recent_team="SD"),
        total("a", "RB", 2021, games=9, rushing_yards=500),
        total("b", "LB", 2010),
        total("c", "WR", 2010, games=0),
    ]

    seasons = script.played_seasons(rows)

    # Its old name for a team is Sleeper's, as the rosters give it too.
    assert seasons.of("a", 2010) == PlayedSeason(120.0, 16, 16, "LAC")
    assert seasons.of("a", 2021) == PlayedSeason(50.0, 9, 17, "KC")
    assert [seasons.of(key, 2010) for key in ("b", "c", "nobody")] == [None] * 3


def test_a_season_adds_the_points_over_the_replacement_player_for_every_game(
    script: ModuleType,
) -> None:
    points = {"star": 320.0, "starter": 200.0, "spare": 160.0}
    played = {key: ("RB", PlayedSeason(value, 16, 16)) for key, value in points.items()}
    # Nobody goes by a player of two games.
    played["brief"] = ("RB", PlayedSeason(60.0, 2, 16))
    seasons = script.Seasons({2010: played})

    assert seasons.replacement(2010, "RB", 2) == 10.0
    assert seasons.added("star", 2010, "RB", 2) == pytest.approx(160)
    assert seasons.added("spare", 2010, "RB", 2) == 0.0
    assert seasons.added("nobody", 2010, "RB", 2) == 0.0
    # With nobody left out of the lineups there is nobody to replace him with.
    assert seasons.replacement(2010, "RB", 5) == 0.0


def test_the_ids_say_when_a_player_was_drafted_and_the_rosters_where_they_do_not(
    script: ModuleType,
) -> None:
    ids = [
        {
            "gsis_id": "a",
            "position": "RB",
            "draft_year": 2010,
            "draft_ovr": 5,
            "birthdate": "1988-03-01",
        },
        {"gsis_id": "b", "position": "WR", "draft_year": None, "draft_ovr": None},
        {"gsis_id": None, "position": "WR"},
    ]
    rosters = [
        rostered("a", "RB", 2010, entry_year=2011, draft_number=99),
        rostered("b", "WR", 2005, entry_year=2003, draft_number="40", birth_date="1981-01-02"),
        rostered("c", "TE", 2005, entry_year="unknown"),
    ]

    assert script.known_players(ids, rosters) == {
        "a": script.Known("RB", 2010, 5, date(1988, 3, 1)),
        "b": script.Known("WR", 2003, 40, date(1981, 1, 2)),
        "c": script.Known(None, None, None, None),
    }


def test_a_team_s_first_roster_holds_those_not_let_go(script: ModuleType) -> None:
    rows = [
        rostered("a", "HB", 2017),
        rostered("b", "WR", 2017, status="CUT"),
        # A team whose first game was put off has no roster for week 1.
        rostered("late", "TE", 2017, team="MIA", week=2),
        rostered("signed", "WR", 2017, week=2),
        rostered("lineman", "OL", 2017),
        rostered(None, "WR", 2017),
        # Before 2016 the rosters did not say who had been let go.
        rostered("old", "WR", 2010, status="CUT", team="JAC"),
    ]

    assert script.first_rosters(rows) == {
        2017: {"a": script.Spot("RB", "KC"), "late": script.Spot("TE", "MIA")},
        2010: {"old": script.Spot("WR", "JAX")},
    }


def test_a_chart_by_the_week_gives_each_player_his_best_place(script: ModuleType) -> None:
    rows = [
        {"gsis_id": "a", "club_code": "ARZ", "depth_team": "2"},
        {"gsis_id": "a", "club_code": "ARZ", "depth_team": "1"},
        {"gsis_id": "b", "club_code": "KC", "depth_team": "3"},
        {"gsis_id": None, "club_code": "KC", "depth_team": "1"},
        {"gsis_id": "c", "club_code": "KC", "depth_team": None},
    ]

    assert script.weekly_chart(rows) == {"a": ("ARI", 1), "b": ("KC", 3)}


def test_a_chart_by_the_day_is_each_team_s_last_before_the_season(script: ModuleType) -> None:
    def row(player: str | None, day: str, team: str, rank: int) -> Row:
        return {"gsis_id": player, "dt": f"{day}T07:00:00Z", "team": team, "pos_rank": rank}

    rows = [
        row("a", "2025-09-01", "KC", 1),
        row("a", "2025-09-03", "KC", 2),
        row("b", "2025-09-03", "KC", 1),
        row("b", "2025-09-03", "KC", 3),
        row(None, "2025-09-03", "KC", 4),
        # Another team's chart was last set on another day.
        row("c", "2025-09-02", "GB", 1),
        # The season had begun.
        row("a", "2025-09-04", "KC", 5),
    ]

    assert script.daily_chart(rows, "2025-09-04") == {
        "a": ("KC", 2),
        "b": ("KC", 1),
        "c": ("GB", 1),
    }


def test_who_there_was_to_draft_before_a_season(script: ModuleType) -> None:
    last, now = PlayedSeason(120.0, 16, 16, "KC"), PlayedSeason(90.0, 12, 16, "KC")
    seasons = script.Seasons(
        {
            2010: {"back": ("RB", last), "let-go": ("WR", last)},
            2011: {"back": ("RB", now)},
        }
    )
    known = {
        "back": script.Known("RB", 2008, 30, date(1986, 9, 1)),
        "hurt-rookie": script.Known("TE", 2011, 300, None),
        "tackle": script.Known("OL", 2011, 1, None),
        "undrafted": script.Known("QB", 2011, None, None),
        "next-year": script.Known("QB", 2012, 1, None),
    }
    roster = {"back": script.Spot("RB", "KC"), "stranger": script.Spot("WR", "GB")}

    found = {one.player_id: one for one in script.starts_of(2011, seasons, known, roster)}

    assert set(found) == {"back", "let-go", "hurt-rookie", "stranger"}
    back = found["back"]
    assert (back.did, back.points, back.rostered) == (now, 90 / 16, True)
    assert back.candidate == Candidate(
        "RB", (last, None, None), 30, 3, pytest.approx(25, abs=0.01), "KC"
    )
    # Someone who played last season and is on no roster was there to draft, and scored nothing.
    assert (found["let-go"].rostered, found["let-go"].points) == (False, 0.0)
    assert found["hurt-rookie"].candidate.is_rookie
    assert found["hurt-rookie"].candidate.nfl_pick == UNDRAFTED
    # A player nothing is known of is no rookie.
    assert not found["stranger"].candidate.is_rookie
    assert found["stranger"].candidate.age == USUAL_AGE


def test_the_regression_finds_the_row_the_points_were_made_with(script: ModuleType) -> None:
    rows = [[1.0, x / 10, float(x % 2)] for x in range(40)]
    row = (0.7, 0.4, -0.5)
    targets = [math.exp(math.sumprod(terms, row)) for terms in rows]

    assert script.fit_poisson(rows, targets, [1.0] * 40) == pytest.approx(row, abs=1e-4)


def test_a_term_nobody_has_counts_for_nothing(script: ModuleType) -> None:
    rows = [[1.0, float(x % 2), 0.0] for x in range(10)]

    found = script.fit_poisson(rows, [2.0, 6.0] * 5, [1.0] * 10)

    assert found == pytest.approx([math.log(2), math.log(3), 0.0], abs=1e-4)


def test_a_heavier_season_counts_for_more(script: ModuleType) -> None:
    (level,) = script.fit_poisson([[1.0], [1.0]], [2.0, 8.0], [3.0, 1.0])

    assert math.exp(level) == pytest.approx(3.5)


def start(
    script: ModuleType,
    player: str,
    points: float,
    *played: PlayedSeason | None,
    season: int = 2010,
    **fields: Any,
) -> Any:
    candidate = Candidate("RB", (*played, None, None, None)[:3], team="KC", years=3)
    did = PlayedSeason(points * 16, 16, 16, "KC")
    return script.Start(player, season, replace(candidate, **fields), did)


def test_the_order_now_goes_by_last_season_with_four_games_of_the_one_before(
    script: ModuleType,
) -> None:
    last, before = PlayedSeason(240.0, 16, 16), PlayedSeason(80.0, 8, 16)

    assert script.rate_now(start(script, "a", 0, last, before)) == pytest.approx(280 / 20)
    assert script.rate_now(start(script, "a", 0, None, before)) == pytest.approx(10)
    # Neither a rookie nor someone who last played three seasons ago has a figure.
    assert script.rate_now(start(script, "a", 0)) == 0.0
    assert script.rate_now(start(script, "a", 0, None, None, before)) == 0.0


def test_two_orders_agree_from_the_same_to_the_reverse(script: ModuleType) -> None:
    assert script.agreement([1, 2, 3, 4], [10, 20, 30, 40]) == pytest.approx(1)
    assert script.agreement([1, 2, 3, 4], [4, 3, 2, 1]) == pytest.approx(-1)
    # Two that are equal share the middle of their places.
    assert script.agreement([1, 1, 2], [1, 2, 3]) == pytest.approx(math.sqrt(3) / 2)


def test_a_margin_is_over_the_best_player_left_out_of_the_lineups(script: ModuleType) -> None:
    starts = [start(script, key, 0) for key in ("a", "b", "c")]
    by = {"a": 12.0, "b": 9.0, "c": 4.0}

    assert script.margins(starts, by, {"RB": 1}) == {"a": 3.0, "b": 0.0, "c": -5.0}
    assert script.margins(starts, by, {"RB": 3}) == by


def test_a_chart_that_has_a_player_with_another_team_gives_him_no_place(
    script: ModuleType,
) -> None:
    starts = [start(script, key, 0) for key in ("a", "b", "c")]
    chart = {"a": ("KC", 1), "b": ("GB", 1)}

    placed = script.with_places(starts, chart, FITTED)

    assert [one.candidate.place for one in placed] == [1, None, None]


SEASONS = range(2002, 2013)


@pytest.fixture(scope="module")
def history(script: ModuleType) -> Any:
    """Eleven made-up seasons, in which a player's points go by how good he is, with a little
    luck, and a rookie's by his pick. Each player lasts five seasons."""
    luck = random.Random(7)  # noqa: S311 - made-up seasons, not a secret
    played: dict[int, dict[str, tuple[str, PlayedSeason]]] = {}
    known, rosters = {}, {}
    charts: dict[int, dict[str, tuple[str, int]]] = {}
    for season in SEASONS:
        played[season], rosters[season], charts[season] = {}, {}, {}
        for position in POSITIONS:
            for number in range(50):
                # Ten come in each year and the ten of five years before are gone.
                year = season - number % 5
                pick = 1 + 25 * (number // 5)
                key = f"{position}-{year}-{pick}"
                good = 18 * math.exp(-0.5 * math.sqrt(pick) / 4)
                points = max(good * luck.uniform(0.7, 1.3), 0.1)
                known[key] = script.Known(position, year, pick, date(year - 22, 9, 1))
                rosters[season][key] = script.Spot(position, f"T{number // 5}")
                charts[season][key] = (f"T{number // 5}", 1 + number % 5)
                played[season][key] = (
                    position,
                    PlayedSeason(points * 16, 16, 16, f"T{number // 5}"),
                )
    seasons = script.Seasons(played)
    starts = {
        season: script.starts_of(season, seasons, known, rosters[season]) for season in SEASONS
    }
    return script.History(seasons, starts, charts)


@pytest.fixture
def smaller(script: ModuleType, monkeypatch: pytest.MonkeyPatch) -> None:
    """Fewer league sizes and names, for the fifty made-up players at each position."""
    monkeypatch.setattr(script, "GRID", dict.fromkeys(POSITIONS, (8, 24)))
    monkeypatch.setattr(script, "SEASONS_AHEAD", 2)
    monkeypatch.setattr(script, "RANKED", dict.fromkeys(POSITIONS, 30))
    starters = dict.fromkeys(POSITIONS, 12)
    leagues = dict.fromkeys(("8 teams, two QB slots", "12 teams, one QB slot"), (6, starters))
    monkeypatch.setattr(script, "LEAGUES", leagues)


@pytest.mark.usefixtures("smaller")
def test_a_check_goes_by_the_seasons_before_the_one_checked_alone(
    script: ModuleType, history: Any, capsys: pytest.CaptureFixture[str]
) -> None:
    checked = script.check_season(history, 2010, 2012)

    # The forecast knows of rookies, whom the order now leaves at nothing.
    new, old = checked.order["on a roster"]
    assert new > old > 0
    assert checked.names[60][0] > checked.names[60][1] > 0
    assert set(checked.startup) == set(script.LEAGUES)
    number, said, did, _ = checked.said["rookies, picks 1 to 12"]
    assert number == len(POSITIONS)
    assert said == pytest.approx(did, rel=0.2)
    # What happened in the season and after it has no part in its forecast.
    later = {season: starts for season, starts in history.starts.items() if season < 2010}
    earlier = replace(history, starts=later | {2010: history.starts[2010]})
    assert script.fit_season(earlier, 2009) == script.fit_season(history, 2009)

    last = script.check_season(history, 2012, 2012)
    assert last.startup == {}
    script.report_check([checked, last])
    out = capsys.readouterr().out.splitlines()
    assert out[0].split() == ["Now", "Forecast", "Gain"]
    assert out[1].startswith("  Order, on a roster ")
    assert out[1].endswith("better in 2 of 2")
    assert next(line for line in out if "Startup, 8 teams" in line).endswith("better in 1 of 1")
    assert any(line.startswith("  rookies, picks 1 to 12 ") for line in out)
    # Nobody here has changed teams, so there is no such group to show.
    assert not [line for line in out if "on a new team" in line]


@pytest.mark.usefixtures("smaller")
def test_the_rows_are_printed_as_the_module_holds_them(
    script: ModuleType, history: Any, capsys: pytest.CaptureFixture[str]
) -> None:
    fits = script.fit_all(history, 2012)

    script.report_fit(fits)

    printed = capsys.readouterr().out
    assert printed.count(": PositionFit(") == len(POSITIONS)
    for position, found in fits.items():
        part = printed.split(f'"{position}": PositionFit(')[1].split("\n    ),\n")[0]
        intercept, by_pick = found.rookie_rate
        assert f"rookie_rate=({intercept:.4f}, {by_pick:.4f})," in part
        # Two seasons after this one, each of six terms.
        assert len(re.findall(r"^ {12}\((?:-?\d+\.\d{4}(?:, )?){6}\),$", part, re.MULTILINE)) == 2
        assert ("new_placed=" in part) == (position in CHARTED)
    # An earlier pick is worth more, as these players were made.
    rookies = [Candidate("WR", nfl_pick=nfl_pick) for nfl_pick in (1, 100, 220)]
    points = [fits["WR"].points(one) for one in rookies]
    assert points == sorted(points, reverse=True)


def test_one_season_says_nothing_of_the_spread(script: ModuleType) -> None:
    assert script.error([3.0]) == math.inf
    assert script.error([1.0, 3.0]) == pytest.approx(1.0)
    assert script.mean([1.0, 3.0]) == 2.0


@pytest.mark.parametrize(
    ("argv", "says"),
    [
        (["--split", "2005"], "--split must be from 2009"),
        (["--split", "2020", "--last", "2019"], "--split must be from 2009"),
        (["--workers", "0"], "--workers must be at least 1"),
    ],
)
def test_seasons_there_is_nothing_to_check_on_are_refused(
    script: ModuleType,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    argv: list[str],
    says: str,
) -> None:
    monkeypatch.setattr(sys, "argv", ["draft_forecast.py", *argv])

    with pytest.raises(SystemExit):
        script.main()

    assert says in capsys.readouterr().err
