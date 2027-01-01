"""`scripts/quarterback_later.py`: that it values players as the tool does, that the parts of the
gap add up, and what each correction changes. Every player here is made up; no data is read."""

import importlib.util
import random
import sys
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Any

import pytest

from sportstools.values.ages import AgeCurve, SeasonLine
from sportstools.values.worth import Later, later_value

SCRIPTS = Path(__file__).parents[1] / "scripts"
STARTERS = {"QB": 12}
CURVE = AgeCurve("QB", {22: (0.95, 0.97, 0.8), 30: (0.9, 0.9, 0.8)}, 40, (0.25, 0.3, 0.35))

# A player's points a game in a season, from his talent, his age and the season.
type Scores = Callable[[float, int, int], float]


@pytest.fixture(scope="module")
def script() -> Iterator[ModuleType]:
    # It reads the scripts beside it, which are on the path when it is run.
    sys.path.insert(0, str(SCRIPTS))
    try:
        spec = importlib.util.spec_from_file_location(
            "quarterback_later_script", SCRIPTS / "quarterback_later.py"
        )
        assert spec is not None
        assert spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = module
        spec.loader.exec_module(module)
        yield module
    finally:
        sys.path.remove(str(SCRIPTS))


def careers(
    script: ModuleType,
    scores: Scores,
    *,
    positions: Sequence[str] = ("QB",),
    games: Sequence[int] = tuple(range(6, 17)),
    missed: float = 0.1,
) -> Any:
    """Forty-five players a season at each position from 1999 to 2025, each with a career of 15
    seasons, of which he misses some."""
    rng = random.Random(1)  # noqa: S311 - made-up players, not security
    lines, weekly = [], {}
    for position in positions:
        for first in range(1985, 2026):
            for number in range(3):
                talent = rng.uniform(8, 20)
                for age in range(22, 37):
                    season = first + age - 22
                    if not 1999 <= season <= 2025 or rng.random() < missed:
                        continue
                    count = rng.choice(games)
                    rate = scores(talent, age, season)
                    key = f"{position}-{first}-{number}"
                    lines.append(SeasonLine(key, position, season, age, count, rate * count))
                    weekly[(key, season)] = dict.fromkeys(range(1, count + 1), rate)
    return script.history_of(script.Past(lines, weekly), 8)


def ageing() -> Scores:
    rng = random.Random(2)  # noqa: S311 - made-up players, not security
    return lambda talent, age, _: max(talent - 0.025 * (age - 27) ** 2 + rng.gauss(0, 2), 5.0)


@pytest.fixture(scope="module")
def history(script: ModuleType) -> Any:
    return careers(script, ageing())


def ahead(script: ModuleType, points: float, games: int = 16, **given: float) -> Any:
    """A season said to be played in full at 20 points a game with no spread, over a replacement
    player who scores 15, unless another figure is given."""
    said = {"chance": 1.0, "carried": 20.0, "spread": 0.0, "expected": 16.0}
    came = {"level": 15.0, "end": 15.0}
    return script.Ahead(**{**said, **came, **given}, games=games, points=points)


def case(script: ModuleType, said: float, *aheads: Any, **given: Any) -> Any:
    usual = {"season": 2016, "position": "QB", "player_id": "a", "rank": 0.0, "age": 25}
    return script.Case(**{**usual, **given}, level=15.0, said=said, aheads=aheads)


@dataclass(frozen=True)
class Board:
    """A draft board's fit that likes those the values like least."""

    rates: dict[int, float]
    later: float

    def points(self, candidate: object) -> float:
        return -self.rates[id(candidate)]

    def added_later(self, points: float, _candidate: object, _starters: int) -> list[float]:
        return [self.later + points] * 5


def adds(script: ModuleType, said: float, added: float, **given: Any) -> Any:
    """A player who was said to add one figure and added another, by every count."""
    return case(script, said, ahead(script, 240.0 + added), **given)


def test_a_player_is_valued_as_the_tool_values_him(script: ModuleType, history: Any) -> None:
    model = script.Model("", {"QB": CURVE})
    cases = script.value(history, 2016, model, STARTERS)
    assert len(cases) == 24
    rates = history.rates[2016]
    later = Later(2016, {}, {}, cap=5)
    for one in cases:
        wanted = later_value(rates[one.player_id], one.age, CURVE, one.level, later).points
        assert one.said == pytest.approx(wanted)


def test_what_was_said_of_each_season_adds_up_to_the_value(
    script: ModuleType, history: Any
) -> None:
    for one in script.value(history, 2016, script.Model("", {"QB": CURVE}), STARTERS):
        seasons = [
            year.chance * year.expected * script.added_over(year.carried, year.spread, one.level)
            for year in one.aheads
        ]
        assert sum(seasons) == pytest.approx(one.said)


def test_what_came_matches_the_stash_script(script: ModuleType, history: Any) -> None:
    stash = sys.modules["backtest_stash"]
    model = script.Model("", {"QB": CURVE})
    cases = {one.player_id: one for one in script.value(history, 2016, model, STARTERS)}
    valued, _ = stash.value_season(2016, 5, history.past, {"QB": CURVE}, history.rates[2016])
    assert {item.player_id for item in valued} == set(cases)
    for item in valued:
        assert cases[item.player_id].said == pytest.approx(item.projected)
        assert cases[item.player_id].fixed == pytest.approx(item.in_games)


def test_a_season_counts_over_three_replacement_players_and_never_below_them(
    script: ModuleType,
) -> None:
    one = case(
        script,
        0.0,
        ahead(script, 200.0, games=10, level=16.0, end=17.0),
        ahead(script, 100.0, games=10),
        ahead(script, 0.0, games=0),
    )
    assert (one.fixed, one.own, one.end) == (50.0, 40.0, 30.0)


def test_other_rates_are_read_only_in_the_seasons_they_are_for(
    script: ModuleType, history: Any
) -> None:
    pool = history.pools[("QB", 2016)]
    turned = {player: 30.0 - rate for rate, player, _ in pool}
    changed = history.with_rates({2016: turned})
    best = changed.pools[("QB", 2016)][0]
    level = changed.level("QB", 2016, 12)
    ends = [found.end("QB", 2016, 12) for found in (history, changed)]
    assert best[1] == pool[-1][1]
    assert level == pytest.approx(30.0 - pool[-13][0])
    assert changed.pools[("QB", 2017)] == history.pools[("QB", 2017)]
    assert ends[0] == ends[1]


def test_the_parts_add_up_to_the_gap(script: ModuleType, history: Any) -> None:
    model = script.Model("", {"QB": CURVE})
    cases = [one for year in (2014, 2016) for one in script.value(history, year, model, STARTERS)]
    gap = script.mean(one.fixed - one.said for one in cases)
    found = script.parts(cases)
    assert set(found) == set(script.PARTS)
    assert sum(found.values()) == pytest.approx(gap)


@pytest.mark.parametrize(
    ("season", "said", "part", "points"),
    [
        # As said in every way: 5 points a game over 16 games.
        ({"points": 320.0}, 80.0, "rate", 0.0),
        # The replacement player went from 15 to 17, and the player's lead over him held.
        ({"points": 352.0, "level": 17.0}, 80.0, "level", 32.0),
        ({"points": 320.0, "chance": 0.5}, 40.0, "playing", 40.0),
        ({"points": 160.0, "games": 8}, 80.0, "games", -40.0),
        ({"points": 352.0}, 80.0, "rate", 32.0),
    ],
)
def test_each_part_is_what_one_thing_changes(
    script: ModuleType, season: dict[str, Any], said: float, part: str, points: float
) -> None:
    found = script.parts([case(script, said, ahead(script, **season))])
    wanted = {name: points if name == part else 0.0 for name in script.PARTS}
    assert found == pytest.approx(wanted, abs=1e-9)


def test_a_spread_said_too_wide_is_a_part_of_its_own(script: ModuleType) -> None:
    said = 16 * script.added_over(20.0, 10.0, 15.0)
    found = script.parts([case(script, said, ahead(script, 320.0, spread=10.0))])
    assert found["spread"] == pytest.approx(80.0 - said)


def test_drawing_players_again_moves_an_average(script: ModuleType) -> None:
    groups = {("a", 2016): (10.0,), ("a", 2017): (10.0,), ("b", 2016): (0.0,)}
    averages = {round(one[0] / one[-1], 3) for one in script.drawn(groups, "players", 200)}
    assert averages == {0.0, 6.667, 10.0}


def test_the_share_of_three_players_is_of_all_that_was_added(script: ModuleType) -> None:
    cases = [adds(script, 0.0, amount, player_id=str(amount)) for amount in (40, 30, 20, 10)]
    share = script.most_by_three(cases, script.fixed)
    assert share == pytest.approx(0.9)


def test_the_gap_is_shared_out_over_the_seasons_it_comes_from(script: ModuleType) -> None:
    cases = [
        adds(script, 10.0, 70.0),
        adds(script, 10.0, 60.0, season=2017),
        adds(script, 40.0, 30.0, season=2018),
    ]
    share = script.share_of_gap(cases, script.fixed, (2016, 2018))
    assert share == pytest.approx(0.5)


def test_a_few_games_in_relief_weigh_no_more_than_they_are(script: ModuleType) -> None:
    lines = [
        SeasonLine("starter", "QB", 2014, 25, 16, 320.0),
        SeasonLine("starter", "QB", 2015, 26, 16, 320.0),
        SeasonLine("relief", "QB", 2014, 25, 16, 320.0),
        SeasonLine("relief", "QB", 2015, 26, 1, 0.0),
    ]
    history = script.history_of(script.Past(lines, {}), 8)
    alike, weighted, played = script.yearly_step(history, 2015, "QB")
    assert alike == pytest.approx(0.5)
    assert weighted == pytest.approx(16 / 17)
    assert played == pytest.approx(17 / 32)


def test_steps_by_games_are_the_tool_s_when_everyone_plays_as_many(script: ModuleType) -> None:
    history = careers(script, ageing(), games=(12,))
    now = script.fitted(history, 2015)
    again = script.by_games(history, 2015)
    for age, step in now["QB"].steps.items():
        assert again["QB"].steps[age] == pytest.approx(step)
    assert again["QB"].spreads == pytest.approx(now["QB"].spreads)


def test_the_tool_s_availability_is_kept_when_growth_alone_goes_by_games(
    script: ModuleType, history: Any
) -> None:
    now = script.fitted(history, 2015)["QB"].steps
    alone = script.by_games(history, 2015, growth_only=True)["QB"].steps
    both = script.by_games(history, 2015)["QB"].steps
    assert [step[2] for step in alone.values()] == [step[2] for step in now.values()]
    assert [step[1] for step in alone.values()] == [step[1] for step in both.values()]
    assert all(both[age][2] != step[2] for age, step in now.items())


def test_a_rise_in_what_everyone_scores_is_no_growth_on_one_level(script: ModuleType) -> None:
    history = careers(
        script,
        lambda talent, _, season: talent * 1.03 ** (season - 1999),
        positions=("QB", "RB", "WR", "TE"),
        missed=0.0,
    )
    levelled = script.on_one_level(history, 2015)["QB"]
    for age, (_, growth, _) in script.fitted(history, 2015)["QB"].steps.items():
        assert growth == pytest.approx(1.03)
        assert levelled.steps[age][1] == pytest.approx(1.0, abs=0.02)


def test_a_factor_puts_the_total_right_where_it_was_fitted(
    script: ModuleType, history: Any
) -> None:
    model = script.Model("", {"QB": CURVE})
    cases = script.starting(history, model, 2015, STARTERS)
    assert max(one.season for one in cases) == 2014
    put_right = script.with_factor(cases, model, script.end, (0, 29))
    again = script.starting(history, put_right, 2015, STARTERS)
    for old in (False, True):
        group = [one for one in again if (one.age >= 29) is old]
        said, added = sum(one.said for one in group), sum(one.end for one in group)
        assert said == pytest.approx(added)
    for_a_back = put_right.scale("RB", 30)
    assert for_a_back == 1.0


def test_a_wider_spread_puts_the_total_right_too(script: ModuleType, history: Any) -> None:
    narrow = replace(CURVE, spreads=(0.2, 0.2, 0.2))
    put_right = script.with_spread(history, script.Model("", {"QB": narrow}), 2015, STARTERS)
    cases = script.starting(history, put_right, 2015, STARTERS)
    said, added = sum(one.said for one in cases), sum(one.end for one in cases)
    assert said == pytest.approx(added, rel=0.01)
    assert put_right.curves["QB"].spreads[0] > 0.2


def test_each_season_is_valued_by_fits_on_those_before_it(
    script: ModuleType, history: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(script, "EARLIER", range(2014, 2016))
    monkeypatch.setattr(script, "HELD_OUT", range(2016, 2017))
    found = script.before_each(history, STARTERS)
    wanted = [
        one
        for year in (2014, 2015, 2016)
        for one in script.value(
            history, year, script.Model("", script.fitted(history, year - 1)), STARTERS
        )
    ]
    assert found["As it is"] == wanted
    assert [len(cases) for cases in found.values()] == [len(wanted)] * 4
    # Nothing that came later moves what was said.
    early = [line for line in history.past.lines if line.season < 2016]
    before = script.history_of(script.Past(early, history.past.weekly), 8)
    assert script.by_games(before, 2015) == script.by_games(history, 2015)


def test_the_order_counts_a_tie_as_half(script: ModuleType) -> None:
    cases = [
        adds(script, 50.0, 90.0),
        adds(script, 50.0, 60.0),
        adds(script, 10.0, 70.0),
        adds(script, 5.0, 70.0),
    ]
    found = script.order(cases, script.fixed)
    # The first two are level, and the third and fourth added the same, so are not counted.
    assert found == pytest.approx((0.5 + 2) / 5)


def test_the_root_miss_is_level_with_itself(script: ModuleType) -> None:
    cases = [adds(script, 30.0, 0.0), adds(script, 0.0, 40.0, player_id="b")]
    miss = script.root_miss(cases, script.fixed)
    more = script.more_missed(cases, cases, script.fixed)
    assert miss == pytest.approx(1250**0.5)
    assert more == (0.0, 0.0)


def test_a_stash_is_a_free_agent_said_to_add_more_than_a_drop(script: ModuleType) -> None:
    cases = [
        adds(script, 100.0, 0.0, rank=0.2),
        adds(script, 90.0, 10.0, rank=0.6, player_id="free agent"),
        adds(script, 20.0, 30.0, rank=1.5, player_id="drop"),
        adds(script, 5.0, 0.0, rank=0.7, position="RB"),
    ]
    calls = script.stash_calls(cases, script.fixed)
    told = [(one.first.player_id, one.second.player_id, one.edge, one.came) for one in calls]
    assert told == [("free agent", "drop", 70.0, -20.0)]


def test_trades_are_judged_from_the_side_said_to_add_more(script: ModuleType) -> None:
    cases = [
        adds(script, 100.0, 50.0, player_id="quarterback"),
        adds(script, 130.0, 20.0, player_id="back", position="RB"),
        adds(script, 10.0, 0.0, player_id="end", position="TE"),
        adds(script, 90.0, 0.0, player_id="not a starter", position="RB", rank=1.2),
    ]
    calls = script.trade_calls(cases, script.fixed)
    told = sorted((one.edge, one.came) for one in calls)
    assert told == [(30.0, -30.0), (90.0, 50.0)]
    share, first = script.paid(calls, 1)
    assert (share, first) == (1.0, 1.0)
    # Only the back is said to add within 60 of the quarterback, who added 30 more than he did.
    even = script.even_trades(cases, script.fixed)
    assert even == {("quarterback", 2016): (30.0, 1)}


def test_the_scale_for_picks_is_the_one_the_picks_script_fits(
    script: ModuleType, history: Any
) -> None:
    picks = sys.modules["rookie_picks"]
    lines = picks.History(history.past.lines)
    found = {"QB": CURVE}
    valued = picks.value_players(lines, range(2000, 2025), STARTERS, found, picks.Span(2025))
    scale = script.pick_scale(lines, script.Model("", found), STARTERS)
    wanted = picks.fit_scale(valued)
    assert scale == wanted


def test_the_board_s_seasons_are_counted_in_the_games_played_too(script: ModuleType) -> None:
    forecast = sys.modules["draft_forecast"]
    others = {str(number): ("QB", forecast.PlayedSeason(160.0, 16, 16, "A")) for number in range(2)}
    hurt = {"hurt": ("QB", forecast.PlayedSeason(120.0, 8, 16, "A"))}
    played = {2016: {**others, **hurt}}
    counts = [
        kind(played).added("hurt", 2016, "QB", 1) for kind in (forecast.Seasons, script.InGames)
    ]
    # Fifteen a game for 8 games, over a replacement player who scores ten.
    assert counts == [0.0, 40.0]
    assert script.InGames(played).added("nobody", 2016, "QB", 1) == 0.0


def test_the_board_and_the_values_are_set_against_each_other_before_a_season(
    script: ModuleType, history: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    forecast = sys.modules["draft_forecast"]
    lines = [line for line in history.by_season[("QB", 2016)] if line.games >= 6]
    starts = [
        SimpleNamespace(
            player_id=line.player_id,
            rostered=number > 0,
            rate=line.rate,
            candidate=SimpleNamespace(position="QB", age=float(line.age)),
        )
        for number, line in enumerate(sorted(lines, key=lambda line: -line.rate))
    ]
    rates = {id(one.candidate): one.rate for one in starts}

    class Added(forecast.Seasons):  # type: ignore[misc, name-defined]  # loaded by the script
        def added(self, _key: str, year: int, _at: str, starters: int) -> float:
            return year - 2017 + starters / 100

    def fit_later(past: Any, at: str, _fits: object, last: int) -> float:
        # The seasons before the draft, with what was added counted in the games played.
        return 50.0 if (type(past.seasons), at, last) == (script.InGames, "QB", 2016) else 0.0

    monkeypatch.setattr(forecast, "fit_all", lambda _past, _last: {"QB": Board(rates, 100.0)})
    monkeypatch.setattr(forecast, "fit_later", fit_later)
    monkeypatch.setattr(forecast, "with_places", lambda starts, _charts, _fits: starts)
    monkeypatch.setattr(forecast, "rate_now", lambda start: start.rate)
    past = forecast.History(Added({}), {2017: starts}, {2017: {}})
    found = script.draft(past, history, script.Model("", {"QB": CURVE}), 2017)
    rows = found[script.TWELVE_TEAMS]
    assert len(rows) == len(starts)
    # The best by last season's rate is on no roster, so the next six are the top half.
    assert [one.player_id for one in rows if one.top_half] == [one.player_id for one in starts[1:7]]
    assert all(one.picked for one in rows[-5:])
    first = rows[0]
    level = history.end("QB", 2016, 12)
    later = Later(2017, {}, {}, cap=5)
    wanted = later_value(starts[0].rate, int(starts[0].candidate.age), CURVE, level, later).points
    assert first.values == pytest.approx(wanted)
    assert first.board == pytest.approx(5 * (100.0 - starts[0].rate))
    assert first.refit == pytest.approx(5 * (50.0 - starts[0].rate))
    assert first.did == pytest.approx(1 + 2 + 3 + 4 + 5 + 0.6)
    theirs = [history.by_player.get((first.player_id, year)) for year in range(2018, 2023)]
    over = [max(line.points - level * line.games, 0.0) for line in theirs if line is not None]
    assert first.fixed == pytest.approx(sum(over))


@pytest.fixture
def small(script: ModuleType, monkeypatch: pytest.MonkeyPatch) -> None:
    """One league that starts twelve at each position, and few draws."""
    history = careers(script, ageing(), positions=script.POSITIONS)
    league = {script.TWELVE_TEAMS: dict.fromkeys(script.POSITIONS, 12)}
    monkeypatch.setattr(script, "load", lambda _cache_dir, _week: history)
    monkeypatch.setattr(script, "from_usage", lambda found, _week, _cache_dir: found)
    monkeypatch.setattr(script, "LEAGUES", league)
    monkeypatch.setattr(script, "FITTED_SCALES", {48: ((1.0, 2.0),)})
    # Three players a year are too few for a curve before the seasons to 2013.
    monkeypatch.setattr(script, "EARLIER", range(2014, 2016))
    monkeypatch.setattr(script, "RESAMPLES", 20)
    monkeypatch.setattr(script, "PART_RESAMPLES", 2)


@pytest.mark.usefixtures("small")
def test_a_run_prints_the_gap_its_parts_and_its_source_but_no_player(
    script: ModuleType, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    script.main(["--cache-dir", str(tmp_path)])
    shown = capsys.readouterr().out
    assert "curves fitted before each season: 12 teams, one QB slot" in shown
    assert "2016-2020 held out, curves fitted to 2015" in shown
    assert "QB top half, the parts: said" in shown
    assert "Of the gap, 2014 and 2015 hold: fixed" in shown
    assert "2016-2020, the curves in use, which have seen those seasons" in shown
    assert "Statistics: nflverse (CC BY 4.0)." in shown
    assert "QB-" not in shown
    assert "nan" not in shown


@pytest.mark.usefixtures("small")
def test_the_seasons_before_2016_are_left_out_with_the_usage_model_s_rate(
    script: ModuleType,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    script.main(["--rate", "usage", "--cache-dir", str(tmp_path)])
    shown = capsys.readouterr().out
    assert "from the usage model's rate" in shown
    assert "curves fitted before each season" not in shown
    monkeypatch.setattr(script, "report_corrections", lambda *_: None)
    script.main(["--rate", "usage", "--corrections", "--cache-dir", str(tmp_path)])
    shown = capsys.readouterr().out
    assert "tried on 2016-2020" in shown
    assert "Each fitted before the season it is tried on" not in shown


@pytest.mark.usefixtures("small")
def test_every_correction_is_set_beside_doing_nothing(
    script: ModuleType, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    script.main(["--corrections", "--cache-dir", str(tmp_path)])
    shown = capsys.readouterr().out
    for name in ("As it is", "One factor, by fixed", "Wider spread", "Growth by games played"):
        rows = [line for line in shown.splitlines() if line.startswith(f"  {name} ")]
        # By each count, then the picks, and for some the other positions.
        assert len(rows) >= 3
    assert "Each fitted before the season it is tried on, 2010-2020" in shown
    assert "  The same, every position  said" in shown
    assert "The first is the scale in `rookies.py`: no" in shown


@pytest.mark.parametrize(
    "given", ["--draft-board --rate usage", "--draft-board --corrections", "--rate last"]
)
def test_runs_that_make_no_sense_are_refused(script: ModuleType, given: str) -> None:
    with pytest.raises(SystemExit):
        script.main(given.split())
