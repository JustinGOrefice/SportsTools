"""`scripts/early_win.py`: how it names teams, finds each game's largest leads and joins the
play-by-play to the closing win chances. Every game here is made up; no data is read."""

import importlib.util
import sys
from datetime import date
from pathlib import Path
from types import ModuleType

import httpx
import pytest

SCRIPT = Path(__file__).parents[1] / "scripts" / "early_win.py"


@pytest.fixture(scope="module")
def script() -> ModuleType:
    spec = importlib.util.spec_from_file_location("early_win_script", SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    # A dataclass looks its module up by name.
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize(
    ("location", "mascot", "name"),
    [
        ("LA", "Clippers", "Los Angeles Clippers"),
        ("Los Angeles", "Lakers", "Los Angeles Lakers"),
        ("Boston", "Celtics", "Boston Celtics"),
        ("Philadelphia", "76ers", "Philadelphia 76ers"),
    ],
)
def test_espn_s_team_names_become_bet_better_s(
    script: ModuleType, location: str, mascot: str, name: str
) -> None:
    assert script.team_name(location, mascot) == name


# The thirty teams as The Odds API, and so Bet Better, names them.
ODDS_API_TEAMS = {
    "Atlanta Hawks",
    "Boston Celtics",
    "Brooklyn Nets",
    "Charlotte Hornets",
    "Chicago Bulls",
    "Cleveland Cavaliers",
    "Dallas Mavericks",
    "Denver Nuggets",
    "Detroit Pistons",
    "Golden State Warriors",
    "Houston Rockets",
    "Indiana Pacers",
    "Los Angeles Clippers",
    "Los Angeles Lakers",
    "Memphis Grizzlies",
    "Miami Heat",
    "Milwaukee Bucks",
    "Minnesota Timberwolves",
    "New Orleans Pelicans",
    "New York Knicks",
    "Oklahoma City Thunder",
    "Orlando Magic",
    "Philadelphia 76ers",
    "Phoenix Suns",
    "Portland Trail Blazers",
    "Sacramento Kings",
    "San Antonio Spurs",
    "Toronto Raptors",
    "Utah Jazz",
    "Washington Wizards",
}

# The same teams as ESPN gives them: a location and a name.
ESPN_TEAMS = [
    ("Atlanta", "Hawks"),
    ("Boston", "Celtics"),
    ("Brooklyn", "Nets"),
    ("Charlotte", "Hornets"),
    ("Chicago", "Bulls"),
    ("Cleveland", "Cavaliers"),
    ("Dallas", "Mavericks"),
    ("Denver", "Nuggets"),
    ("Detroit", "Pistons"),
    ("Golden State", "Warriors"),
    ("Houston", "Rockets"),
    ("Indiana", "Pacers"),
    ("LA", "Clippers"),
    ("Los Angeles", "Lakers"),
    ("Memphis", "Grizzlies"),
    ("Miami", "Heat"),
    ("Milwaukee", "Bucks"),
    ("Minnesota", "Timberwolves"),
    ("New Orleans", "Pelicans"),
    ("New York", "Knicks"),
    ("Oklahoma City", "Thunder"),
    ("Orlando", "Magic"),
    ("Philadelphia", "76ers"),
    ("Phoenix", "Suns"),
    ("Portland", "Trail Blazers"),
    ("Sacramento", "Kings"),
    ("San Antonio", "Spurs"),
    ("Toronto", "Raptors"),
    ("Utah", "Jazz"),
    ("Washington", "Wizards"),
]


def test_every_team_in_the_league_is_named_as_bet_better_names_it(script: ModuleType) -> None:
    assert {script.team_name(location, name) for location, name in ESPN_TEAMS} == ODDS_API_TEAMS


def play(  # noqa: PLR0913 - one row of the play-by-play
    game: int,
    number: int,
    home: int,
    away: int,
    period: int = 1,
    *,
    season_type: int = 2,
    day: date = date(2030, 1, 6),
    teams: tuple[str, str, str, str] = ("Boston", "Celtics", "LA", "Clippers"),
) -> dict[str, object]:
    return {
        "game_id": game,
        "season_type": season_type,
        "game_play_number": number,
        "period_number": period,
        "game_date": day,
        "home_team_name": teams[0],
        "home_team_mascot": teams[1],
        "away_team_name": teams[2],
        "away_team_mascot": teams[3],
        "home_score": home,
        "away_score": away,
        # A betting line the play-by-play carries, which the script never reads.
        "game_spread": -4.5,
    }


def write_plays(path: Path, rows: list[dict[str, object]]) -> Path:
    import polars as pl

    pl.DataFrame(rows).write_parquet(path)
    return path


def test_each_game_s_largest_leads_are_found_in_espn_s_order(
    script: ModuleType, tmp_path: Path
) -> None:
    rows = [
        # Out of order in the file: the plays are taken by their number.
        play(1, 3, 2, 12),
        play(1, 1, 0, 0),
        play(1, 2, 2, 0),
        play(1, 4, 20, 14, period=2),
        play(1, 5, 30, 30, period=4),
        # The home team pulls 11 ahead only in overtime, and wins.
        play(1, 6, 41, 30, period=5),
    ]
    (game,) = script.load_games([write_plays(tmp_path / "plays.parquet", rows)])

    assert (game.home, game.away) == ("Boston Celtics", "Los Angeles Clippers")
    assert (game.home_score, game.away_score) == (41, 30)
    assert (game.home_lead, game.away_lead) == (11, 10)
    assert (game.home_lead_regulation, game.away_lead_regulation) == (6, 10)
    assert game.day == date(2030, 1, 6)
    assert not game.falls


def test_a_score_that_falls_and_games_that_are_not_the_regular_season(
    script: ModuleType, tmp_path: Path
) -> None:
    rows = [
        play(1, 1, 3, 0),
        play(1, 2, 2, 0),
        play(1, 3, 5, 2),
        # A playoff game and a preseason game are left out.
        play(2, 1, 9, 0, season_type=3),
        play(3, 1, 9, 0, season_type=1),
        # A team never ahead leads by 0, not by a negative margin.
        play(4, 1, 0, 2),
        play(4, 2, 0, 5),
    ]
    games = script.load_games([write_plays(tmp_path / "plays.parquet", rows)])

    assert [game.falls for game in games] == [True, False]
    assert (games[1].home_lead, games[1].away_lead) == (0, 5)


def close(script: ModuleType, **changes: object) -> object:
    values: dict[str, object] = {
        "season": "2029-30",
        "day": date(2030, 1, 6),
        "home": "Boston Celtics",
        "away": "Los Angeles Clippers",
        "home_chance": 0.7,
        "home_score": 101,
        "away_score": 104,
    }
    return script.Close(**(values | changes))


def game(script: ModuleType, **changes: object) -> object:
    values: dict[str, object] = {
        "day": date(2030, 1, 6),
        "home": "Boston Celtics",
        "away": "Los Angeles Clippers",
        "home_score": 101,
        "away_score": 104,
        "home_lead": 12,
        "away_lead": 3,
        "home_lead_regulation": 12,
        "away_lead_regulation": 3,
        "falls": False,
    }
    return script.Game(**(values | changes))


def test_a_game_joins_by_its_day_and_teams_with_a_side_for_each_team(
    script: ModuleType,
) -> None:
    joined = script.join([game(script)], [close(script)])

    home, away = joined.sides
    assert (home.chance, home.lead, home.won) == (0.7, 12, False)
    assert (away.chance, away.lead, away.won) == (pytest.approx(0.3), 3, True)
    # The home team led by 12 and lost: an event at 12 points, not at 13.
    assert home.event(12)
    assert not home.event(13)
    assert not away.event(3)
    assert not joined.left_out
    assert not joined.unmatched


def test_games_that_do_not_agree_are_left_out_and_counted(script: ModuleType) -> None:
    games = [
        game(script),
        game(script, day=date(2030, 1, 7), home_score=99),
        game(script, day=date(2030, 1, 8), falls=True),
        game(script, day=date(2030, 1, 9)),
        game(script, day=date(2030, 1, 9)),
        # Games Bet Better does not have: an All-Star game, one after its last day and
        # one it left out.
        game(script, day=date(2030, 2, 15), home="Team Stars Team Stars"),
        game(script, day=date(2030, 3, 1)),
        game(script, day=date(2030, 1, 5)),
    ]
    closes = [
        close(script),
        close(script, day=date(2030, 1, 7)),
        close(script, day=date(2030, 1, 8)),
        close(script, day=date(2030, 1, 9)),
        close(script, day=date(2030, 1, 10)),
        # A game Bet Better gives the other way round is not the same game.
        close(script, day=date(2030, 1, 6), home="Los Angeles Clippers", away="Boston Celtics"),
    ]
    joined = script.join(games, closes)

    assert len(joined.sides) == 2
    assert joined.left_out == {
        "last play-by-play score is not the final score": 1,
        "running score falls at some point": 1,
        "twice": 1,
        "no play-by-play for the day and teams": 2,
    }
    # The game the play-by-play has twice is in Bet Better's file, so neither copy is
    # counted as one it lacks.
    assert joined.unmatched == {
        "All-Star games": 1,
        "after Bet Better's last day": 1,
        "not in Bet Better's file": 1,
    }


def test_a_release_that_is_gone_says_why_and_stops(
    script: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def answer(url: str, **_: object) -> httpx.Response:
        return httpx.Response(404, request=httpx.Request("GET", url))

    monkeypatch.setattr(httpx, "get", answer)

    with pytest.raises(SystemExit) as stopped:
        script.fetch(tmp_path)

    url = script.PLAYS_URL.format(release=script.PLAYS_RELEASE, season=2022)
    assert str(stopped.value) == f"{url} is not there any more. {script.PLAYS_GONE}"
    assert "espn_nba_pbp, is partly built on NBA.com, which ROADMAP.md rules out" in (
        script.PLAYS_GONE
    )
    assert not any(tmp_path.iterdir())


def test_a_download_is_kept_where_it_is_asked_for(
    script: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def answer(url: str, **_: object) -> httpx.Response:
        return httpx.Response(200, content=b"made up", request=httpx.Request("GET", url))

    monkeypatch.setattr(httpx, "get", answer)
    path = tmp_path / "release" / "file.parquet"

    script.download("https://example.invalid/file.parquet", path, "gone")

    assert path.read_bytes() == b"made up"


def test_bet_better_s_file_is_read_by_its_columns(script: ModuleType, tmp_path: Path) -> None:
    path = tmp_path / "closes.csv"
    path.write_text(
        "date_utc,week,home_team,away_team,home_no_vig_close_prob,home_won,home_score,"
        "away_score,n_books,season,home_rest,away_rest\n"
        "2030-01-06,12,Boston Celtics,Los Angeles Clippers,0.7123,0,101,104,11,2029-30,1,2\n",
        encoding="utf-8",
    )

    (found,) = script.load_closes(path)

    expected = close(script, home_chance=0.7123)
    assert found == expected


def test_each_chance_falls_in_one_band(script: ModuleType) -> None:
    assert [script.band_of(chance) for chance in (0.0, 0.19, 0.2, 0.5, 0.79, 0.8, 0.99)] == [
        0,
        0,
        1,
        3,
        4,
        5,
        5,
    ]


def side(
    script: ModuleType, chance: float, lead: int, *, won: bool, regulation: int | None = None
) -> object:
    return script.Side("2029-30", 0, chance, lead, lead if regulation is None else regulation, won)


def test_the_figure_kept_is_shown_by_tenths_of_the_closing_chance(script: ModuleType) -> None:
    sides = [
        side(script, 0.07, 12, won=False),
        side(script, 0.93, 0, won=True),
        side(script, 0.45, 25, won=False),
        side(script, 0.55, 3, won=True),
    ]

    lines = script.every_season(sides, (19.0, 0.0))

    assert lines[0] == "Closing chances measured: 7.0% to 93.0%, 1 team-games under 10%."
    assert lines[1] == (
        "Led by more than the margins fitted and lost, every season: 1 at 21, 1 at 25, 0 at 30."
    )
    assert lines[2] == "  Up by 5, every season, by tenths of the closing chance:"
    # Only the tenths with a team in them, each with its events and the model's.
    tenths = [line.split(":")[0].strip() for line in lines[3:7]]
    assert tenths == ["0.0 to 0.1", "0.4 to 0.5", "0.5 to 0.6", "0.9 to 1.0"]
    assert lines[3].startswith("    0.0 to 0.1:     1 team-games,    1 events, model ")
    assert lines[5].startswith("    0.5 to 0.6:     1 team-games,    0 events, model ")
    assert len(lines) == 2 + 4 * 5


def test_leads_reached_only_in_overtime_are_counted(script: ModuleType) -> None:
    sides = [
        # Up by 6 only in overtime, and lost: an event at 5 that needed overtime.
        side(script, 0.4, 6, won=False, regulation=4),
        # Up by 12 in regulation, and lost.
        side(script, 0.4, 12, won=False),
        # Up by 11 only in overtime, and won: no event.
        side(script, 0.6, 11, won=True, regulation=2),
    ]

    assert script.overtime(sides) == (
        "Events whose lead was reached only in overtime: 1 at 5, 0 at 10, 0 at 15, 0 at 20."
    )
