"""`scripts/nba_same_game.py`: how it puts a spread and a total in the place of the ones it
does not have, and that a game's own score never counts in them. Every game here is made up;
no data is read."""

import importlib.util
import math
import random
import sys
from collections.abc import Iterator
from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

SCRIPTS = Path(__file__).parents[1] / "scripts"
TEAMS = [f"Team {letter}" for letter in "ABCDEFGHIJKL"]
SPLIT = 2032


@pytest.fixture(scope="module")
def script() -> Iterator[ModuleType]:
    spec = importlib.util.spec_from_file_location(
        "nba_same_game_script", SCRIPTS / "nba_same_game.py"
    )
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    with pytest.MonkeyPatch.context() as patch:
        # It reads the two scripts beside it, as it can when it is run.
        patch.syspath_prepend(str(SCRIPTS))
        # A dataclass looks its module up by name.
        patch.setitem(sys.modules, spec.name, module)
        spec.loader.exec_module(module)
        yield module


def season(script: ModuleType, year: int, rounds: int = 2, link: float = 0.0) -> list[Any]:
    """A season where every team hosts every other `rounds` times, a day's games at a time.
    The margin and the points move together as `link` says."""
    rng = random.Random(f"{year} {rounds} {link}")  # noqa: S311 - made-up games, not a secret
    games = []
    for number in range(rounds):
        for step in range(1, len(TEAMS)):
            day = date(year, 10, 1) + timedelta(days=number * len(TEAMS) + step)
            for index, home in enumerate(TEAMS):
                away = TEAMS[(index + step) % len(TEAMS)]
                chance = rng.choice((0.3, 0.45, 0.6, 0.75))
                with_it, against = rng.gauss(), rng.gauss()
                swing = link * with_it + math.sqrt(1.0 - link**2) * against
                # The link is of the favourite's margin, so it turns with the favourite.
                side = 1.0 if chance > 0.5 else -1.0
                margin = 12.0 * script._NORMAL.inv_cdf(chance) + 13.0 * with_it * side
                points = 2 * round(110.0 + 9.0 * swing) + round(margin) % 2
                home_score = (points + (round(margin) or 1)) // 2
                games.append(
                    script.Played(
                        year, day.isoformat(), home, away, home_score, points - home_score, chance
                    )
                )
    return games


def seasons(script: ModuleType, rounds: int = 2, link: float = 0.0) -> list[Any]:
    years = range(SPLIT - 2, SPLIT + 3)
    return [game for year in years for game in season(script, year, rounds, link)]


def blown_up(games: list[Any], index: int) -> list[Any]:
    """The same games, but for one that ends with far more points."""
    game = games[index]
    louder = replace(game, home_score=game.home_score + 300, away_score=game.away_score + 100)
    return [louder if place == index else each for place, each in enumerate(games)]


def test_a_game_s_own_score_never_reaches_its_typical_total(script: ModuleType) -> None:
    games = season(script, 2030)
    index = 70

    before = script.typical(games)
    after = script.typical(blown_up(games, index))

    assert after[index] == before[index]
    # It counts for the games of its teams, and through the league for the rest.
    assert all(after[other] != before[other] for other in before if other != index)


def test_a_typical_total_is_the_average_of_the_teams_other_games(script: ModuleType) -> None:
    games = season(script, 2030)
    game, others = games[5], games[:5] + games[6:]

    def average(team: str | None = None) -> float:
        points = [each.points for each in others if team in (None, each.home, each.away)]
        return float(sum(points)) / len(points)

    mine = script.typical(games)[5]

    assert mine.league == pytest.approx(average())
    apart = average(game.home) + average(game.away) - 2.0 * average()
    assert mine.teams == pytest.approx(apart)


def test_games_before_it_count_only_from_the_days_before(script: ModuleType) -> None:
    games = season(script, 2030)
    index = 100
    day = games[index].day
    same_day = next(place for place, game in enumerate(games) if game.day == day and place != index)
    earlier = next(place for place, game in enumerate(games) if game.day < day)

    def mine(played: list[Any]) -> Any:
        return script.typical(played, earlier=True)[index]

    before = mine(games)
    # Neither its own score, a later game's nor another's of the same day reaches it.
    assert [mine(blown_up(games, place)) for place in (index, -1 % len(games), same_day)] == [
        before
    ] * 3
    assert mine(blown_up(games, earlier)) != before


def test_a_team_needs_enough_other_games(script: ModuleType) -> None:
    games = [game for game in season(script, 2030) if TEAMS[0] not in (game.home, game.away)]
    visits = [
        script.Played(2030, f"2030-11-{day:02}", TEAMS[0], TEAMS[day], 120, 110, 0.6)
        for day in range(1, script.FEWEST + 1)
    ]
    one_more = script.Played(2030, "2030-12-01", TEAMS[0], TEAMS[8], 120, 110, 0.6)

    # The team's own games leave it one short, so none of them is measured.
    short = script.typical([*games, *visits])
    enough = script.typical([*games, *visits, one_more])

    assert set(short) == set(range(len(games)))
    assert set(enough) == set(range(len(games) + len(visits) + 1))


def test_the_scales_are_the_ones_the_games_were_made_with(script: ModuleType) -> None:
    fitted = []
    for number in range(40):
        chance = 0.3 + 0.01 * number
        mine = script.Typical(league=220.0, teams=(number % 7) - 3.0)
        margin = 12.0 * script._NORMAL.inv_cdf(chance)
        points = 220.0 + 0.8 * mine.teams - 0.5
        game = script.Played(
            2030, "", "", "", (points + margin) / 2.0, (points - margin) / 2.0, chance
        )
        fitted.append((game, chance, mine))

    found = script.scales(fitted)

    assert (found.margin, found.teams, found.level) == pytest.approx((12.0, 0.8, -0.5))
    assert found.spread(0.5) == 0.0
    assert found.line(script.Typical(220.0, 5.0)) == pytest.approx(223.5)


def test_a_game_s_own_score_moves_neither_figure_put_in_its_place(script: ModuleType) -> None:
    games = seasons(script)
    # One game of a season the link is fitted on, and one of a season it is checked on.
    for index in (40, len(games) - 40):
        before, _ = script.pairs(games, SPLIT)
        after, _ = script.pairs(blown_up(games, index), SPLIT)
        one, other = before[index].placed, after[index].placed

        assert (other.spread, other.line, other.win) == (one.spread, one.line, one.win)
        assert other.points == one.points + 400


def test_the_scales_come_from_the_other_seasons_up_to_the_split(script: ModuleType) -> None:
    games = seasons(script)
    by_year = {year: season(script, year) for year in range(SPLIT - 2, SPLIT + 3)}

    def fitted(year: int) -> Any:
        """The scales with one season's games ending far apart."""
        found = []
        for game in games:
            wide = replace(game, home_score=2 * game.home_score)
            found.append(wide if game.season == year else game)
        return script.pairs(found, SPLIT)[1]

    _, plain = script.pairs(games, SPLIT)
    first, later = fitted(SPLIT - 2), fitted(SPLIT + 1)

    assert set(plain) == set(by_year)
    # A season's own games do not count in its scales, and one after the split counts nowhere.
    assert first[SPLIT - 2] == plain[SPLIT - 2]
    assert first[SPLIT - 1] != plain[SPLIT - 1]
    assert first[SPLIT + 1] != plain[SPLIT + 1]
    assert later == plain


def test_a_game_with_an_even_chance_or_none_counts_only_for_its_teams(
    script: ModuleType,
) -> None:
    games = seasons(script)
    missing = [
        replace(game, chance=None if index == 3 else 0.5) if index in (3, 9) else game
        for index, game in enumerate(games)
    ]

    found, _ = script.pairs(missing, SPLIT)

    assert len(found) == len(games) - 2
    assert set(script.typical(missing)) == set(range(len(games)))


def test_the_figures_are_from_the_favourite_s_side(script: ModuleType) -> None:
    # The first game's favourite is the away team, whose loss is a margin below 0.
    games = seasons(script)
    games[0] = replace(games[0], chance=0.2, home_score=120, away_score=100)

    found, fitted = script.pairs(games, SPLIT)
    placed = found[0].placed

    assert placed.win == pytest.approx(0.8)
    assert placed.margin == -20
    assert placed.spread == pytest.approx(fitted[SPLIT - 2].spread(0.8))
    assert placed.spread > 0.0
    assert found[0].known is None


@pytest.mark.parametrize(("link", "said"), [(0.0, "0"), (0.3, "holds"), (-0.3, "holds")])
def test_the_method_finds_a_link_that_is_there_and_none_where_there_is_none(
    script: ModuleType, link: float, said: str
) -> None:
    found, _ = script.pairs(seasons(script, rounds=4, link=link), SPLIT)
    placed = [pair.placed for pair in found]

    for on in (script.COVER, script.WIN):
        measured = script.band_link("every game", placed, SPLIT, on)
        assert script.verdict(measured) == said
        assert measured.every == pytest.approx(link, abs=2.5 * measured.every_error + 0.03)


def test_a_link_leans_when_every_season_is_far_from_0_but_it_did_not_hold(
    script: ModuleType,
) -> None:
    found = script.BandLink("", 0.05, 0.03, 0.0, 0.9, 0.05, 0.02, 0.0, 100, 100)

    assert script.verdict(found) == "leans"
    assert script.verdict(replace(found, every=-0.05)) == "leans"
    assert script.verdict(replace(found, every_error=0.03)) == "0"
    assert script.verdict(replace(found, before=0.05)) == "holds"


def test_two_errors_the_wrong_way_make_a_pair_less_likely(script: ModuleType) -> None:
    assert script.at_worst(0.0, 0.0) == 0.25
    # Two even chances linked by a half against each other land together one time in six.
    assert script.at_worst(0.1, 0.2) == pytest.approx(1 / 6)
    assert script.at_worst(-0.1, 0.2) == pytest.approx(1 / 6)


def test_the_error_of_a_difference_is_0_on_the_same_lines(script: ModuleType) -> None:
    games = [
        script.Game(2030, False, 5.0, float(margin), float(points), 220.5, 0.7)
        for margin in range(-10, 20)
        for points in range(200, 240)
    ]
    same = [(game, game) for game in games]
    moved = [(game, replace(game, line=222.5)) for game in games]

    for on in (script.COVER, script.WIN):
        assert script.apart(same, on) == 0.0
        assert 0.0 < script.apart(moved, on) < script.whole(games, on)[1]


def test_each_side_with_each_total_is_counted_against_the_two_chances(
    script: ModuleType, capsys: pytest.CaptureFixture[str]
) -> None:
    def ended(margin: float, points: float) -> Any:
        return script.Game(2030, False, 5.0, margin, points, 220.5, 0.8)

    script.landed([ended(8, 230), ended(8, 210), ended(2, 230), ended(-4, 230)])

    said = [line.split("(")[0].split() for line in capsys.readouterr().out.splitlines()[1:]]
    counted = {" ".join(words[:-4]): (words[-4], words[-1]) for words in said}
    assert counted == {
        "favourite covers, over": ("1", "1.0"),
        "favourite covers, under": ("1", "1.0"),
        "underdog covers, over": ("2", "1.0"),
        "underdog covers, under": ("0", "1.0"),
        "favourite wins, over": ("2", "1.6"),
        "favourite wins, under": ("1", "1.6"),
        "underdog wins, over": ("1", "0.4"),
        "underdog wins, under": ("0", "0.4"),
    }


def test_bet_better_s_games_are_read_by_the_year_the_season_starts(script: ModuleType) -> None:
    close = script.Close("2030-31", date(2031, 1, 6), "Team A", "Team B", 0.62, 118, 110)

    (found,) = script.nba_games([close])

    assert found == script.Played(2030, "2031-01-06", "Team A", "Team B", 118, 110, 0.62)
    assert (found.points, found.margin) == (228, 8)


def nfl_row(**settings: Any) -> dict[str, Any]:
    row = {
        "season": 2030,
        "game_type": "REG",
        "gameday": "2030-09-08",
        "home_team": "Team A",
        "away_team": "Team B",
        "home_score": 27,
        "away_score": 20,
        "home_moneyline": -200,
        "away_moneyline": 170,
        "spread_line": 4.5,
        "total_line": 44.5,
    }
    return row | settings


def test_an_nfl_game_keeps_its_chance_only_where_its_lines_agree(script: ModuleType) -> None:
    rows = [
        nfl_row(),
        nfl_row(home_moneyline=170, away_moneyline=-200),
        nfl_row(home_moneyline=None),
        nfl_row(home_score=20),
        nfl_row(game_type="WC"),
        nfl_row(home_score=None),
    ]

    found = script.nfl_games(rows)

    # A playoff game and one not played are not read. The others count for their teams.
    assert len(found) == 4
    # A price of -200 is two chances in three with the book's margin still in it.
    assert 0.63 < found[0].chance < 2 / 3
    assert (found[0].spread, found[0].line) == (4.5, 44.5)
    assert [game.chance for game in found[1:]] == [None, None, None]


def college_row(**settings: Any) -> dict[str, Any]:
    row = {
        "season": 2030,
        "startDate": "2030-11-09T18:00:00.000Z",
        "homeTeamId": 1,
        "awayTeamId": 2,
        "homeScore": 80,
        "awayScore": 70,
        "homeClassification": "fbs",
        "awayClassification": "fbs",
        "lines": [
            {
                "provider": "Made Up",
                "spread": -6.5,
                "overUnder": 145.5,
                "homeMoneyline": -260,
                "awayMoneyline": 210,
            }
        ],
    }
    return row | settings


def test_a_college_game_is_read_from_the_home_team_s_side(script: ModuleType) -> None:
    line = college_row()["lines"][0]
    rows = [
        college_row(),
        college_row(lines=[line | {"spread": 6.5, "homeMoneyline": 210, "awayMoneyline": -260}]),
        college_row(lines=[line | {"spread": 6.5}]),
        college_row(lines=[line | {"provider": "Another"}]),
        college_row(homeScore=0, awayScore=0),
        college_row(awayClassification="fcs"),
    ]

    found = script.college_games(rows, "Made Up", "fbs")

    # One not played is not read, nor one with a team from outside FBS.
    assert len(found) == 4
    assert found[0].spread == 6.5
    assert found[0].chance > 0.65
    assert found[1].spread == -6.5
    assert found[1].chance == pytest.approx(1.0 - found[0].chance)
    # With moneylines on the other team, or no line from the provider, it has no chance.
    assert [game.chance for game in found[2:]] == [None, None]
    assert len(script.college_games(rows, "Made Up", None)) == 5


def test_the_report_prints_totals_and_no_team(
    script: ModuleType, capsys: pytest.CaptureFixture[str]
) -> None:
    sport = script.Sport("the NBA", SPLIT, (5.0, math.inf))
    games = [replace(game, spread=6.0, line=220.5) for game in seasons(script, link=0.3)]
    known = [replace(game, spread=game.spread if game.chance > 0.5 else -6.0) for game in games]

    script.report(sport, known)
    said = capsys.readouterr().out
    script.report(sport, known, earlier=True)
    earlier = capsys.readouterr().out

    assert f"The NBA: {len(games):,} games of {len(games):,}" in said
    assert "The same games on the known lines and on the figures in their place" in said
    assert "together would land" in said
    assert "holds" in said
    assert "the season's games before it" in earlier
    assert "Team" not in said + earlier


def test_the_nba_s_games_are_read_from_the_file_early_win_keeps(
    script: ModuleType, tmp_path: Path
) -> None:
    kept = tmp_path / "bet_better" / "nba_2021_2026_closing_prices_vs_results.csv"
    kept.parent.mkdir()
    kept.write_text(
        "season,date_utc,home_team,away_team,home_no_vig_close_prob,home_score,away_score\n"
        "2030-31,2031-01-06,Team A,Team B,0.62,118,110\n",
        encoding="utf-8",
    )

    (found,) = script.read("nba", tmp_path)

    assert (found.season, found.chance, found.points) == (2030, 0.62, 228)
