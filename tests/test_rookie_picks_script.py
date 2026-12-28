"""`scripts/rookie_picks.py`: how it reads the rookie classes, fits what they went on to add
and checks it. Every rookie and season here is made up; no data is read."""

import importlib.util
import math
import random
import re
import sys
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import replace
from datetime import date
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from sportstools.projections.nflverse import Row
from sportstools.values.ages import AgeCurve, SeasonLine, birth_dates, season_lines
from sportstools.values.rookies import NFL_PICKS, PickWorth, RookieFit, RookiePosition

SCRIPT = Path(__file__).parents[1] / "scripts" / "rookie_picks.py"


@pytest.fixture(scope="module")
def script() -> ModuleType:
    spec = importlib.util.spec_from_file_location("rookie_picks_script", SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    # A dataclass looks its module up by name.
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def line(player: str, season: int, points: float, games: int = 16, age: int = 24) -> SeasonLine:
    return SeasonLine(player, "RB", season, age, games, points)


def drafted(
    player: str,
    position: str,
    year: int | None,
    nfl_pick: int | None,
    draft_round: int | None = None,
) -> Row:
    return {
        "gsis_id": player,
        "position": position,
        "draft_year": year,
        "draft_round": draft_round,
        "draft_pick": nfl_pick,
        "birth_date": date((year or 2010) - 22, 1, 1),
    }


def test_a_class_holds_the_prospects_drafted_that_year(script: ModuleType) -> None:
    rows = [
        drafted("a", "RB", 2010, 5),
        drafted("b", "QB", 2011, 1),
        # A fullback, a defender, a player nobody drafted and one from before the classes.
        drafted("c", "FB", 2010, 90),
        drafted("d", "LB", 2010, 7),
        drafted("e", "WR", None, None),
        drafted("f", "WR", 1998, 21),
    ]

    classes = script.rookie_classes(rows, 2010, 2012)

    assert [(one.year, [rookie.player_id for rookie in one.rookies]) for one in classes] == [
        (2010, ["a"]),
        (2011, ["b"]),
        (2012, []),
    ]


def test_a_supplemental_pick_is_left_out(script: ModuleType) -> None:
    rows = [
        drafted("first", "QB", 2010, 1, 1),
        drafted("end-of-first", "LB", 2010, 32, 1),
        drafted("second", "RB", 2010, 33, 2),
        # A supplemental pick as nflverse gives those of 2002 to 2007: pick 1 of its round.
        drafted("supplemental", "RB", 2010, 1, 2),
        # Any pick numbered no later than the end of an earlier round.
        drafted("in-a-later-round", "WR", 2010, 30, 3),
        # Another draft's rounds say nothing of this one's.
        drafted("next-year", "TE", 2011, 20, 2),
        drafted("no-round", "TE", 2010, 50),
    ]

    classes = script.rookie_classes(rows, 2010, 2011)

    assert [(one.year, [rookie.player_id for rookie in one.rookies]) for one in classes] == [
        (2010, ["first", "second", "no-round"]),
        (2011, ["next-year"]),
    ]


def test_a_season_adds_the_points_over_the_replacement_player_for_every_game(
    script: ModuleType,
) -> None:
    history = script.History(
        [
            line("star", 2010, 320.0),
            line("starter", 2010, 200.0),
            # The third best by points a game over at least six games is the replacement for two
            # starters: the one who played twice is not counted.
            line("spare", 2010, 80.0, games=8),
            line("brief", 2010, 60.0, games=2),
            line("star", 2021, 340.0, games=17),
        ]
    )

    assert history.replacement(2010, "RB", 2) == 10.0
    assert history.added("star", 2010, "RB", 2) == pytest.approx(320 - 160)
    assert history.added("spare", 2010, "RB", 2) == 0.0
    # A rookie who never played added nothing, like anyone in a season he did not play.
    assert history.added("never", 2010, "RB", 2) == 0.0
    # 17 games from 2021, and nobody left out of the lineups to replace him with.
    assert history.added("star", 2021, "RB", 2) == pytest.approx(340)


def test_a_player_s_rate_blends_the_season_before_as_four_games(script: ModuleType) -> None:
    before, now = line("a", 2009, 80.0, games=8), line("a", 2010, 240.0)
    history = script.History([before, now])

    assert history.rate(now) == pytest.approx((240 + 4 * 10) / 20)
    assert history.rate(before) == pytest.approx(10.0)


@pytest.mark.parametrize(
    ("ahead", "seasons"), [(None, [2010, 2011, 2012]), (2, [2010, 2011]), (9, [2010, 2011, 2012])]
)
def test_a_span_stops_at_the_last_known_season(
    script: ModuleType, ahead: int | None, seasons: list[int]
) -> None:
    assert list(script.Span(2012, ahead).seasons(2010)) == seasons


def test_the_share_of_a_career_goes_by_the_rookies_who_have_reached_each_season(
    script: ModuleType,
) -> None:
    # 30 on average in the first season, 60 in the second among the two who have had one,
    # and 30 in the third.
    shares = script.career_shares([[20, 90, 30], [40, 30], [30], []])

    assert shares == pytest.approx([30 / 120, 90 / 120, 1.0])


def test_the_worth_fitted_is_the_curve_the_rookies_followed(script: ModuleType) -> None:
    def career(nfl_pick: int, seasons: int) -> list[float]:
        worth = 300 * math.exp(-0.25 * math.sqrt(nfl_pick))
        return [worth * share for share in (0.2, 0.5, 0.3)][:seasons]

    # Half the rookies have finished, and the others are one or two seasons in.
    rookies = [
        (nfl_pick, career(nfl_pick, seasons))
        for nfl_pick in (1, 9, 25, 64, 100, 200)
        for seasons in (3, 3, 2, 1)
    ]

    scale, fall = script.fit_worth(rookies)

    assert (scale, fall) == (pytest.approx(300), pytest.approx(0.25))


def test_a_rookie_who_added_nothing_brings_the_worth_down(script: ModuleType) -> None:
    kept = [(nfl_pick, [100.0]) for nfl_pick in (4, 16, 36)]
    blanks = [(nfl_pick, [0.0]) for nfl_pick in (4, 16, 36)]

    scale, fall = script.fit_worth([*kept, *blanks])

    assert (scale, fall) == (pytest.approx(50), pytest.approx(0, abs=1e-6))


@pytest.mark.parametrize("rookies", [[], [(4, [])], [(4, [0.0]), (9, [0.0, 0.0])]])
def test_rookies_who_all_added_nothing_are_worth_nothing(
    script: ModuleType, rookies: list[tuple[int, list[float]]]
) -> None:
    assert script.fit_worth(rookies) == (0.0, 0.0)


def valued(script: ModuleType, later: float, *added: float, count: int = 40) -> list[Any]:
    """As many players as a group needs, all given `later` and all adding the same."""
    return [script.Valued(2010, "RB", later, added)] * count


def test_what_players_went_on_to_add_is_averaged_season_by_season(script: ModuleType) -> None:
    group = [
        script.Valued(2010, "RB", 60.0, (160.0, 160.0)),
        script.Valued(2010, "RB", 40.0, (0.0, 0.0)),
        # Valued a season later, so only one season after it is known.
        script.Valued(2011, "RB", 50.0, (170.0,)),
    ]

    # 110 on average in the first season after, and 80 in the second among the two who have
    # had one.
    assert script.went_on_to_add(group) == pytest.approx(110 + 80)


def test_the_scale_sets_later_values_against_what_the_players_added(script: ModuleType) -> None:
    players = [
        *valued(script, 5.0, 10.0),
        *valued(script, 15.0, 50.0),
        *valued(script, 25.0, 70.0),
        # Just past 25 points, so in the next group.
        *valued(script, 26.0, 90.0, 20.0),
    ]

    assert script.fit_scale(players) == (
        (pytest.approx(5.0), pytest.approx(10.0)),
        (pytest.approx(20.0), pytest.approx(60.0)),
        (pytest.approx(26.0), pytest.approx(110.0)),
    )


def test_a_group_too_small_to_go_by_joins_the_one_below(script: ModuleType) -> None:
    players = [
        *valued(script, 0.0, 10.0),
        *valued(script, 50.0, 100.0),
        # 40 between them, which is enough once the two are together.
        *valued(script, 200.0, 200.0, count=30),
        *valued(script, 400.0, 600.0, count=10),
    ]

    shown = script.fit_scale(players)

    assert shown[-1] == (pytest.approx(250.0), pytest.approx(300.0))
    assert len(shown) == 3
    fewer = script.fit_scale(players[:-1])
    assert fewer[-1][0] == pytest.approx((40 * 50 + 30 * 200 + 9 * 400) / 79)
    assert len(fewer) == 2


def test_groups_that_do_not_rise_are_joined(script: ModuleType) -> None:
    players = [
        *valued(script, 10.0, 80.0),
        *valued(script, 50.0, 100.0),
        # Less than the group below, and with it less than the first.
        *valued(script, 100.0, 30.0),
        *valued(script, 200.0, 300.0),
    ]

    assert script.fit_scale(players) == (
        (pytest.approx(160 / 3), pytest.approx(70.0)),
        (pytest.approx(200.0), pytest.approx(300.0)),
    )


@pytest.mark.parametrize(
    ("later", "added"), [(0.0, 20.0), (5.0, 60.0), (10.0, 100.0), (30.0, 150.0), (90.0, 200.0)]
)
def test_the_scale_says_what_players_go_on_to_add(
    script: ModuleType, later: float, added: float
) -> None:
    assert script.read_scale(((0.0, 20.0), (10.0, 100.0), (50.0, 200.0)), later) == pytest.approx(
        added
    )


def test_players_near_the_starters_are_valued_with_the_tool_s_later_value(
    script: ModuleType,
) -> None:
    pool = [line(f"back-{number}", 2010, 320.0 - 32 * number) for number in range(6)]
    # The season after, the best two and a newcomer play. The newcomer is the replacement.
    after = [
        line("back-0", 2011, 320.0),
        line("back-1", 2011, 192.0),
        line("new", 2011, 160.0),
        line("back-0", 2012, 80.0),
    ]
    history = script.History([*pool, *after])
    curve = AgeCurve("RB", {24: (0.5, 1.0, 1.0), 25: (0.5, 1.0, 1.0)}, oldest=26)

    def value(ahead: int | None) -> list[Any]:
        span = script.Span(2012, ahead)
        starters = {"RB": 2, "QB": 1}
        found: list[Any] = script.value_players(history, [2010], starters, {"RB": curve}, span)
        return found

    # Twice the two starters. The third best is the replacement, at 16 points a game, so the
    # best adds 4 a game over 16 games in each season he plays: half the time in the first of
    # the two he may have left, and a quarter in the second.
    assert [(item.later, item.added) for item in value(None)] == [
        (pytest.approx(0.75 * 4 * 16), (pytest.approx(160.0), pytest.approx(80.0))),
        (pytest.approx(0.75 * 2 * 16), (pytest.approx(32.0), 0.0)),
        (0.0, (0.0, 0.0)),
        (0.0, (0.0, 0.0)),
    ]
    # One season counted, in what each is given and in what he added.
    assert [(item.later, item.added) for item in value(1)][:2] == [
        (pytest.approx(0.5 * 4 * 16), (pytest.approx(160.0),)),
        (pytest.approx(0.5 * 2 * 16), (pytest.approx(32.0),)),
    ]


def test_a_check_sets_each_pick_against_the_players_of_the_season_before(
    script: ModuleType, capsys: pytest.CaptureFixture[str]
) -> None:
    # Two starters, and the third best is the replacement: 160 points in 2010, 80 after.
    seasons = {2010: (320.0, 240.0, 160.0, 80.0), 2011: (160.0, 240.0, 80.0, 0.0)}
    history = script.History(
        [
            *(
                line(f"back-{number}", season, points)
                for season, found in seasons.items()
                for number, points in enumerate(found)
            ),
            line("rookie", 2011, 200.0),
        ]
    )
    curve = AgeCurve("RB", {24: (1.0, 1.0, 1.0)}, oldest=25)
    taken = (0.0,) * (len(NFL_PICKS) - 1) + (1.0,)
    fitted = RookieFit(
        {"RB": RookiePosition({2: (100.0, 0.0)}, taken)}, {2: ((0.0, 0.0), (160.0, 80.0))}
    )
    held_out = [
        script.RookieClass(2011, (script.Rookie("rookie", "RB", 3),)),
        script.RookieClass(2012, (script.Rookie("next", "RB", 3),)),
    ]

    checked = script.check_league(history, held_out, {"RB": 2}, fitted, {"RB": curve})

    # The replacement of 2011 scored 160, so the rookie added 40 and the second back 80.
    result, _ = checked.picks[1]
    # Each pick is set against the four players valued as the season before its draft ended.
    assert [trade.year for trade in checked.trades] == [2011] * 4 + [2012] * 4
    assert (result.year, result.actual) == (2011, pytest.approx(40.0))
    assert result.said == pytest.approx(100 * (1 - math.exp(-1)), rel=1e-3)
    best, second, *_ = checked.trades
    assert (best.year, best.pick) == (2011, 1)
    # Said to be worth 160 and 80 later, so to add 80 and 40.
    assert (best.later, best.expected) == (pytest.approx(160.0), pytest.approx(80.0))
    assert (second.later, second.expected) == (pytest.approx(80.0), pytest.approx(40.0))
    assert best.actual == pytest.approx(40.0 - 0.0)
    assert second.actual == pytest.approx(40.0 - 80.0)
    assert best.ahead == pytest.approx(result.said * 2 - 160)
    assert best.points_ahead == pytest.approx(result.said - 80)
    assert best.off_scale == pytest.approx(result.said - 160)

    script.report_players(replace(checked, players=checked.players[:4]), 5)

    shown = capsys.readouterr().out.splitlines()
    rows = {row[4:22].strip(): row[22:].split()[:4] for row in shown[2:]}
    assert rows == {
        "up to 10": ["2", "0.0", "0.0", "+0.0"],
        "up to 100": ["1", "40.0", "80.0", "+40.0"],
        "up to 200": ["1", "80.0", "0.0", "-80.0"],
        "RB, over 10": ["2", "60.0", "40.0", "-20.0"],
    }


def trade(
    script: ModuleType, pick: int, worth: tuple[float, float], later: float, more: float
) -> Any:
    """A pick, its later value and the points it was said to add, against a player."""
    return script.Trade(2010 + pick % 2, pick, PickWorth(*worth), later, 100.0, more)


def test_close_trades_are_split_by_how_early_the_pick_is(
    script: ModuleType, capsys: pytest.CaptureFixture[str]
) -> None:
    trades = [
        trade(script, 1, (60.0, 500.0), 50.0, 30.0),
        trade(script, 5, (40.0, 500.0), 50.0, 20.0),
        trade(script, 12, (40.0, 500.0), 40.0, 40.0),
        # The player is ahead in later value, and the pick by the points each was said to add.
        trade(script, 13, (4.0, 110.0), 14.0, -50.0),
        trade(script, 2, (110.0, 500.0), 50.0, 90.0),
        trade(script, 2, (50.0, 500.0), 111.0, -90.0),
        trade(script, 2, (170.0, 500.0), 50.0, 70.0),
        # Next to nothing on both sides.
        trade(script, 32, (1.0, 500.0), 9.0, 5.0),
        # Said to add as much as the player goes on to, but he has no later value.
        trade(script, 32, (1.0, 100.0), 0.0, 5.0),
        # Next to nothing on both sides, and said to add far more.
        trade(script, 32, (1.0, 200.0), 5.0, 5.0),
    ]

    script.report_trades(trades, 5)

    shown = capsys.readouterr().out.splitlines()
    rows = [
        (row[4:26].strip(), row[26:].split()[:5])
        for row in shown
        if re.match(r" {4}(?!Worth)", row)
    ]
    assert rows == [
        ("player by 60 to 120", ["1", "-61.0", "0%", "100%", "-90.0"]),
        ("within 60", ["4", "-2.5", "75%", "25%", "+10.0"]),
        ("picks 1 to 4", ["1", "+10.0", "100%", "0%", "+30.0"]),
        ("picks 5 to 12", ["2", "-5.0", "100%", "0%", "+30.0"]),
        ("picks 13 to 32", ["1", "-10.0", "0%", "100%", "-50.0"]),
        ("pick by 60 to 120", ["1", "+60.0", "100%", "0%", "+90.0"]),
        ("pick by 120 or more", ["1", "+120.0", "100%", "0%", "+70.0"]),
        ("within 60", ["1", "+10.0", "0%", "100%", "-50.0"]),
        ("picks 13 to 32", ["1", "+10.0", "0%", "100%", "-50.0"]),
    ]


def test_a_class_is_put_in_order_as_it_stood_on_draft_day(script: ModuleType) -> None:
    fitted = RookieFit(
        {
            "QB": RookiePosition({1: (100.0, 0.1), 2: (400.0, 0.1)}, (0.0,) * len(NFL_PICKS)),
            "RB": RookiePosition({2: (300.0, 0.3)}, (0.0,) * len(NFL_PICKS)),
        },
        {3: ((0.0, 0.0), (1.0, 1.0))},
    )
    one = script.RookieClass(
        2010,
        (
            script.Rookie("late", "RB", 100),
            script.Rookie("passer", "QB", 9),
            script.Rookie("back", "RB", 4),
        ),
    )

    def order(quarterbacks: int) -> list[str]:
        ordered = script.in_order(one, fitted, {"QB": quarterbacks, "RB": 2})
        return [rookie.player_id for rookie, _ in ordered]

    # The quarterback goes first only in a league that starts two of them.
    assert order(1) == ["back", "passer", "late"]
    assert order(2) == ["passer", "back", "late"]


def test_the_middle_nine_tenths_are_shown(script: ModuleType) -> None:
    assert script.shown_range(range(100)) == "5 to 95"


def test_an_average_s_range_draws_whole_years_again(script: ModuleType) -> None:
    # A year of three and a year of one: drawn together they average 25.
    results = [*[(2010, 0.0)] * 3, (2011, 100.0)]

    assert script.drawn_range(results, 200) == "0 to 100"


def test_classes_and_seasons_are_both_drawn_again(
    script: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(script, "LEAGUES", {"A made-up league": {"RB": 2}})
    # The one back of one class added 100 and the other's nothing.
    careers = {("RB", 2): {2010: [(1, [100.0])], 2011: [(1, [0.0])]}}
    players = [
        script.Valued(season, "RB", later, (added,))
        for season, reached in ((2010, 80.0), (2011, 160.0))
        for later, added in ((0.0, 0.0), (50.0, reached))
        for _ in range(40)
    ]

    drawn = script.drawn_worths(careers, {2: players}, 50)["A made-up league"][1]

    # Two classes drawn from the two hold the good back twice, once or not at all.
    share = 1 - math.exp(-1)
    added = sorted({round(worth.added, 6) for worth in drawn})
    assert added == [pytest.approx(points * share, abs=1e-5) for points in (0, 50, 100)]
    # The same back is worth more or less later as the seasons drawn say players add.
    later = {round(worth.later, 6) for worth in drawn if worth.added > 60}
    assert len(later) == 3


FIRST, LAST = 1999, 2016
# The NFL picks each made-up class has at each position, and the points a game a rookie with
# the first of them is good for.
MADE_UP = {"QB": 24.0, "RB": 20.0, "WR": 18.0, "TE": 14.0}
MADE_UP_PICKS = (2, 11, 30, 55, 90, 140, 200)


def made_up_players() -> list[Row]:
    """Rookies in every class, and older players who were in the league before the first, in
    rounds of 32 picks."""
    return [
        drafted(f"{position}-{year}-{nfl_pick}", position, year, nfl_pick, (nfl_pick - 1) // 32 + 1)
        for year in range(FIRST - 6, LAST + 1)
        for position in MADE_UP
        for nfl_pick in MADE_UP_PICKS
    ]


def made_up_games(seasons: Sequence[int]) -> list[Row]:
    """Each player's games: he fades with his NFL pick and his age, and some never play."""
    rng = random.Random(7)  # noqa: S311 - made-up players, not security
    games: list[Row] = []
    for player in made_up_players():
        position, year = str(player["position"]), int(str(player["draft_year"]))
        nfl_pick = int(str(player["draft_pick"]))
        if nfl_pick > 100 and rng.random() < 0.5:
            continue
        level = MADE_UP[position] * math.exp(-0.05 * math.sqrt(nfl_pick)) * rng.uniform(0.6, 1.4)
        for season in range(year, min(year + rng.randint(3, 8), LAST + 1)):
            rate = level * (1 - 0.06 * (season - year))
            if season in seasons:
                game = {
                    "player_id": player["gsis_id"],
                    "position": position,
                    "season": season,
                    "season_type": "REG",
                    "rushing_yards": 10 * rate,
                }
                games.extend([game] * 16)
    return games


class Frame:
    def __init__(self, rows: Sequence[Mapping[str, Any]]) -> None:
        self.rows = rows

    def select(self, *columns: str | Sequence[str]) -> Frame:
        """Only the columns asked for, as polars keeps. A made-up row leaves out those it has
        nothing in."""
        wanted = [name for item in columns for name in ([item] if isinstance(item, str) else item)]
        return Frame([{name: row[name] for name in wanted if name in row} for row in self.rows])

    def iter_rows(self, *, named: bool) -> Iterator[Mapping[str, Any]]:
        assert named
        return iter(self.rows)


@pytest.fixture
def nflverse(script: ModuleType, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Made-up classes and seasons in place of nflverse's, and small leagues to suit them."""
    package, config = ModuleType("nflreadpy"), ModuleType("nflreadpy.config")
    package.__dict__.update(
        load_players=lambda: Frame(made_up_players()),
        load_player_stats=lambda seasons: Frame(made_up_games(seasons)),
    )
    config.__dict__.update(update_config=lambda **settings: None)
    monkeypatch.setitem(sys.modules, "nflreadpy", package)
    monkeypatch.setitem(sys.modules, "nflreadpy.config", config)
    monkeypatch.setenv("SPORTSTOOLS_CACHE_DIR", str(tmp_path))
    starters = {"QB": 6, "RB": 8, "WR": 8, "TE": 6}
    monkeypatch.setattr(script, "LEAGUES", {"A made-up league": starters})
    grid = {position: (4, 6, 8, 10) for position in starters}
    monkeypatch.setattr(script, "GRID", grid)


@pytest.mark.usefixtures("nflverse")
def test_the_whole_run_checks_later_classes_and_prints_the_rows(
    script: ModuleType, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    arguments = ["--last", str(LAST), "--split", "2008", "--resamples", "5"]
    monkeypatch.setattr(sys, "argv", ["rookie_picks.py", *arguments])

    script.main()

    shown = capsys.readouterr().out
    # Five seasons each, so the drafts of 2008 to 2012 have played theirs by 2016.
    assert "Fitted on the seasons from 1999 to 2007, and checked on the drafts of 2008" in shown
    assert "to 2012," in shown
    first = re.search(r"^   1 to 2 +10 +([\d.]+) +([\d.]+)", shown, re.MULTILINE)
    assert first is not None
    said, added = map(float, first.groups())
    # The held-out classes are made as the fitted ones were.
    assert said == pytest.approx(added, rel=0.35)
    assert "pick by 120 or more" in shown
    assert re.search(r'^    \("QB", 4, [\d.]+, [\d.]+\),$', shown, re.MULTILINE)
    # A made-up class has two of each position by the 12th pick.
    assert '"QB": (0.00, 1.00, 1.00, 1.00, 2.00,' in shown
    worths = re.findall(
        r"^ +(\d+) +(\d+)  \d+ to \d+ +(\d+)([+ ])  \d+ to \d+", shown, re.MULTILINE
    )
    assert [int(pick) for pick, *_ in worths] == list(script.PICKS_SHOWN)
    points, later = ([int(row[column]) for row in worths] for column in (1, 2))
    assert points == sorted(points, reverse=True)
    assert later == sorted(later, reverse=True)
    # The one league starts 28, and its rows say how many players the top of the scale rests on.
    scale = re.search(
        r"^    28: \((.+)\),  # the last on (\d+) player-seasons$", shown, re.MULTILINE
    )
    assert scale is not None
    assert int(scale[2]) >= 40
    assert re.search(r"^    up to 10 +\d+ ", shown, re.MULTILINE)
    assert "is valued: the seasons" not in shown
    # It names no player.
    assert "RB-20" not in shown


@pytest.mark.usefixtures("nflverse")
def test_the_classes_read_the_round_of_each_pick(
    script: ModuleType, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    # A supplemental pick as nflverse gives those of 2002 to 2007: pick 1 of its round.
    players = [*made_up_players(), drafted("supplemental", "RB", 2005, 1, 2)]
    monkeypatch.setattr(sys.modules["nflreadpy"], "load_players", lambda: Frame(players))

    _, classes = script.load(FIRST, LAST, tmp_path)

    taken = {rookie.player_id for one in classes for rookie in one.rookies}
    assert "supplemental" not in taken
    assert {"RB-2005-2", "RB-2005-55"} <= taken


@pytest.mark.usefixtures("nflverse")
def test_the_fit_reads_nothing_from_the_drafts_it_is_checked_on(script: ModuleType) -> None:
    # The first class checked has one more passer than the ones before it.
    players = [*made_up_players(), drafted("one-more", "QB", 2008, 1)]
    births = birth_dates(players)

    def fit_to(last: int) -> Any:
        history = script.History(season_lines(made_up_games(range(FIRST, last + 1)), births))
        return script.fit_before(history, script.rookie_classes(players, FIRST, last), 2008)

    assert fit_to(LAST) == fit_to(2007)
    # It would show: a season less to fit on changes the fit.
    assert fit_to(LAST) != fit_to(2006)


@pytest.mark.usefixtures("nflverse")
def test_a_position_with_no_age_curve_is_named(
    script: ModuleType, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    fitted = script.curves

    def without_tight_ends(steps: Any) -> dict[str, AgeCurve]:
        return {position: curve for position, curve in fitted(steps).items() if position != "TE"}

    monkeypatch.setattr(script, "curves", without_tight_ends)
    arguments = ["--last", str(LAST), "--split", "2008", "--resamples", "1"]
    monkeypatch.setattr(sys, "argv", ["rookie_picks.py", *arguments])

    script.main()

    shown = capsys.readouterr().out
    assert "No player at TE is valued: the seasons before 2008 are too few" in shown
    assert "QB, over 10" in shown
    assert "TE, over 10" not in shown


def test_the_draws_are_fitted_for_each_league_s_own_numbers_of_starters(
    script: ModuleType,
) -> None:
    assert script.league_grid() == {
        "QB": [12, 16, 24],
        "RB": [24, 30],
        "WR": [24, 42],
        "TE": [8, 12],
    }


def test_a_pick_at_the_top_of_the_scale_is_marked(
    script: ModuleType, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(script, "LEAGUES", {"A made-up league": {"RB": 2}})
    # One back a class, who adds what the best players do or a little less.
    backs = {"RB": RookiePosition({2: (100.0, 0.0)}, (1.0,) * len(NFL_PICKS))}
    best = 100 * (1 - math.exp(-1))
    drawn = {"A made-up league": {pick: [PickWorth(3.0, 4.0)] for pick in script.PICKS_SHOWN}}
    classes = [script.RookieClass(year, ()) for year in range(2010, 2016)]

    def first_row(reached: float) -> list[str]:
        fitted = RookieFit(backs, {2: ((0.0, 0.0), (80.0, reached))})
        script.report_worths(script.History([]), classes, fitted, drawn)
        [row] = re.findall(r"^     1 .*", capsys.readouterr().out, re.MULTILINE)
        return str(row).split()

    assert first_row(best - 1) == ["1", "63", "4", "to", "4", "80+", "3", "to", "3", "100%"]
    assert first_row(best + 1)[5] == "79"


@pytest.mark.parametrize(
    ("arguments", "reason"),
    [
        (["--split", "2006"], "--split must be from 2007 to"),
        (["--split", "2012", "--last", "2016"], "--split must be from 2007 to 2011"),
        (["--last", "2010"], "--last must be from 2012 to"),
        (["--last", "2100"], "the last season played in full"),
        (["--resamples", "0"], "--resamples must be at least 1"),
    ],
)
def test_arguments_with_too_little_to_check_are_refused(
    script: ModuleType,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    arguments: list[str],
    reason: str,
) -> None:
    monkeypatch.setattr(sys, "argv", ["rookie_picks.py", *arguments])

    with pytest.raises(SystemExit) as stopped:
        script.main()

    assert stopped.value.code == 2
    assert reason in " ".join(capsys.readouterr().err.split())
