"""The first week of the 2027 season, before nflverse has any statistics of it: with no game
played yet, and on the morning after the first one.

It has a stand-in for nflverse's download server, which the real `nflreadpy` asks, so a file
that is not there fails as it does at nflverse, and a made-up league in week 1. Nothing here
is real league data or a real result, and nothing calls an outside service.
"""

import io
from collections.abc import Mapping
from datetime import datetime, timedelta
from http import HTTPStatus
from pathlib import Path, PurePosixPath
from typing import Any
from urllib.parse import urlsplit

import polars as pl
import pytest
from nflreadpy.downloader import get_downloader
from requests import PreparedRequest, Response, Session
from requests.adapters import BaseAdapter

from sportstools.projections.lines import ANYTIME_TD, RECEIVING_YARDS, RECEPTIONS, RUSHING_YARDS
from sportstools.projections.nflverse import (
    INJURY_COLUMNS,
    ROSTER_COLUMNS,
    SNAP_COLUMNS,
    STAT_COLUMNS,
    STAT_FRAME_COLUMNS,
)
from sportstools.promos.models import PENNSYLVANIA
from tests.fakes import LEAGUE_ID, USER_ID, FakeSleeper, league_json, set_week
from tests.projections.line_records import game as lined_game
from tests.projections.line_records import match, over_under, priced, read, record, write, yes
from tests.waivers.builders import waiver_dataset, waiver_sleeper

SEASON = 2027
# The seasons before it whose files nflverse has, the last one's at the end.
EARLIER = (2025, 2026)
LAST = EARLIER[-1]
# Every game of week 1 kicks off at 1:00 PM in Pennsylvania on Sunday 12 September 2027,
# but for the season's first one, once `opening_night_rows` puts it on the Thursday night.
KICKOFF = datetime(2027, 9, 12, 13, tzinfo=PENNSYLVANIA)
OPENER = datetime(2027, 9, 9, 20, 20, tzinfo=PENNSYLVANIA)
FRIDAY = KICKOFF - timedelta(days=2, hours=1)

SCHEDULE = "games.parquet"
PLAYER_IDS = "db_playerids.csv"
STATS = "stats_player_week_{}.parquet"
SNAPS = "snap_counts_{}.parquet"
INJURIES = "injuries_{}.parquet"
ROSTERS = "roster_weekly_{}.parquet"
PLAYERS = "players.parquet"

# A player with no games behind him: a rookie on the made-up team's bench.
ROOKIE = "301"
TEAMS = [("KC", "DAL"), ("MIA", "BUF"), ("DET", "GB"), ("SEA", "NYJ")]
# What the made-up team's starters scored in the first game, as Sleeper has it.
OPENER_POINTS = {"101": 31.5, "102": 6.4}

# What every report that rests on the projections says while the season has no statistics.
NOTE = (
    "nflverse has no statistics of the 2027 season yet, so the projections rest on last "
    "season's games, and a player without any, such as a rookie, has no projection."
)
# The same, when a record of week 1's betting lines projects some of those players.
LINES_NOTE = (
    "nflverse has no statistics of the 2027 season yet, so the projections rest on last "
    "season's games, and a player without any, such as a rookie, has none unless the betting "
    "lines on his week-1 game give him one."
)
# How the rookie's projection from his lines starts, wherever a reason gives it.
ROOKIE_LINES = (
    "Projected from betting lines read Wed Sep 8, 10:00 AM EDT, because the projections have "
    "no game of his from this season or last: his rushing yards, catches, receiving yards and "
    "touchdowns from 2 books."
)


# What the server does in place of sending a file: answer with a status, send something else
# or fail.
type Failure = int | bytes | pl.DataFrame | Exception


class NflverseServer(BaseAdapter):
    """nflverse's download server. It answers 404 for a file it does not have."""

    def __init__(self, files: Mapping[str, pl.DataFrame]) -> None:
        super().__init__()
        # Each file by the last part of its address.
        self.files = dict(files)
        self.failures: dict[str, Failure] = {}
        self.asked: list[str] = []

    def send(self, request: PreparedRequest, *_: Any, **__: Any) -> Response:
        name = PurePosixPath(urlsplit(str(request.url)).path).name
        self.asked.append(name)
        failure = self.failures.get(name)
        if isinstance(failure, Exception):
            raise failure
        if isinstance(failure, int):
            status, sent = HTTPStatus(failure), None
        else:
            sent = self.files.get(name) if failure is None else failure
            status = HTTPStatus.NOT_FOUND if sent is None else HTTPStatus.OK
        response = Response()
        response.request, response.url = request, str(request.url)
        response.status_code, response.reason = status, status.phrase
        body = io.BytesIO(sent if isinstance(sent, bytes) else b"")
        if isinstance(sent, pl.DataFrame):
            (sent.write_csv if name.endswith(".csv") else sent.write_parquet)(body)
            body.seek(0)
        response.raw = body
        return response

    def close(self) -> None:
        """A stand-in has no connection to close."""

    def install(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Have nflreadpy ask this server in place of nflverse's."""
        session = Session()
        session.mount("https://", self)
        monkeypatch.setattr(get_downloader(), "session", session)


def gsis(player_id: str) -> str:
    """The made-up nflverse id of a player, by his Sleeper id."""
    return f"00-0000{player_id}"


def pfr(player_id: str) -> str:
    return f"Player{player_id}"


def stat_rows(season: int) -> list[dict[str, Any]]:
    """What each player of the waiver tests did in 14 weeks of a season, the same in each.

    He has the passes, carries and targets the usage model reads as well.
    """
    dataset = waiver_dataset()
    rows = []
    for player_id, logs in dataset.logs.items():
        for log in logs:
            stats = {STAT_COLUMNS[name]: amount for name, amount in log.stats.items()}
            chances = {
                "attempts": stats.get("passing_yards", 0.0) / 7,
                "carries": stats.get("rushing_yards", 0.0) / 4.5,
                "targets": stats.get("receptions", 0.0) * 1.5,
            }
            game = {
                "player_id": gsis(player_id),
                "position": dataset.positions[player_id],
                "season": season,
                "week": log.week,
                "season_type": "REG",
                "team": log.team,
                "opponent_team": log.opponent,
            }
            rows.append(dict.fromkeys(STAT_FRAME_COLUMNS, 0.0) | stats | chances | game)
    return rows


def schedule_row(season: int, week: int, home: str, away: str, *, played: bool) -> dict[str, Any]:
    start = KICKOFF + timedelta(weeks=week - 1) - timedelta(days=364 * (SEASON - season))
    # The books have lines for the games played and for week 1, not for the weeks after it.
    lined = played or week == 1
    return {
        "season": season,
        "week": week,
        "game_type": "REG",
        "gameday": start.date().isoformat(),
        "gametime": "13:00",
        "home_team": home,
        "away_team": away,
        "home_score": 24 if played else None,
        "spread_line": 3.0 if lined else None,
        "total_line": 45.0 if lined else None,
    }


def schedule_rows(played: int = 0) -> list[dict[str, Any]]:
    """The earlier seasons' games, all played, and the new one's, the first `played` of them."""
    games = [(week, home, away) for week in range(1, 18) for home, away in TEAMS]
    rows = [schedule_row(season, *game, played=True) for season in EARLIER for game in games]
    return rows + [
        schedule_row(SEASON, *game, played=number < played) for number, game in enumerate(games)
    ]


def opening_night_rows(played: int = 1) -> list[dict[str, Any]]:
    """The schedule once the season's first game, on the Thursday night, has a score: with it,
    the first `played` of the season's games have been played."""
    rows = schedule_rows(played)
    opener = next(row for row in rows if row["season"] == SEASON)
    opener |= {"gameday": OPENER.date().isoformat(), "gametime": f"{OPENER:%H:%M}"}
    return rows


def opener_stats() -> list[dict[str, Any]]:
    """The season's statistics as they first come out: those of its first game alone."""
    return [row for row in stat_rows(SEASON) if row["week"] == 1 and row["team"] in TEAMS[0]]


def frame(rows: list[dict[str, Any]]) -> pl.DataFrame:
    return pl.DataFrame(rows, infer_schema_length=None)


def snap_rows(season: int) -> list[dict[str, Any]]:
    """Every player on the field for four plays in five of each of his games."""
    return [
        dict(zip(SNAP_COLUMNS, (season, log.week, "REG", pfr(player_id), 0.8), strict=True))
        for player_id, logs in waiver_dataset().logs.items()
        for log in logs
    ]


def injury_row(season: int, week: int, player_id: str) -> dict[str, Any]:
    """A player the week's injury report lists as out."""
    values = (season, week, "REG", "DAL", gsis(player_id), "Out")
    return dict(zip(INJURY_COLUMNS, values, strict=True))


def new_season_files() -> dict[str, pl.DataFrame]:
    """nflverse's files before the season's first game: its schedule is out, and nothing
    else of it is."""
    files = {SCHEDULE: frame(schedule_rows())}
    for season in EARLIER:
        files[STATS.format(season)] = frame(stat_rows(season))
        files[SNAPS.format(season)] = frame(snap_rows(season))
        # Rush Carrier missed week 15 hurt, and Hurt Runner ended on injured reserve.
        files[INJURIES.format(season)] = frame([injury_row(season, 15, "102")])
        reserve = (season, 17, "REG", gsis("107"), "RES", "R01")
        files[ROSTERS.format(season)] = frame([dict(zip(ROSTER_COLUMNS, reserve, strict=True))])
    players = sorted({*waiver_dataset().logs, ROOKIE})
    ids = [{"gsis_id": gsis(one), "sleeper_id": int(one), "pfr_id": pfr(one)} for one in players]
    return files | {PLAYER_IDS: frame(ids), PLAYERS: frame(ids)}


def keep_rookie_lines(
    data_dir: Path, rushing: float = 55.5, catches: float = 5.5, receiving: float = 60.5
) -> Path:
    """Keep a made-up record of week 1's betting lines on the rookie's game, DET at home to
    GB, in the data directory: two made-up books price him in four markets, at the points
    given."""
    markets = (
        (RUSHING_YARDS, over_under("Rookie Runner", rushing)),
        (RECEPTIONS, over_under("Rookie Runner", catches)),
        (RECEIVING_YARDS, over_under("Rookie Runner", receiving)),
        (ANYTIME_TD, yes("Rookie Runner", 2.5, 1.5)),
    )
    prices = [
        priced(book, market, outcomes)
        for book in ("book a", "book b")
        for market, outcomes in markets
    ]
    matches = {"Rookie Runner": match(ROOKIE, "RB", "DET")}
    return write(data_dir, record(lined_game("DET", "GB", read(*prices), matches=matches)))


def new_season_sleeper() -> FakeSleeper:
    """The waiver tests' league in week 1 of the new season.

    The rival has three of its free agents. The user has a rookie on the bench and nobody
    at FLEX. Nobody has played, so every record is 0-0.
    """
    fake = waiver_sleeper()
    routes = fake.routes
    set_week(fake, 1)
    routes["/state/nfl"] |= {
        "season": str(SEASON),
        "league_season": str(SEASON),
        "league_create_season": str(SEASON),
        "previous_season": str(LAST),
        "season_start_date": "2027-09-09",
    }
    routes["/players/nfl"][ROOKIE] = routes["/players/nfl"]["202"] | {
        "player_id": ROOKIE,
        "first_name": "Rookie",
        "last_name": "Runner",
        "full_name": "Rookie Runner",
        "team": "DET",
        "years_exp": 0,
    }
    league = league_json(season=str(SEASON))
    league["settings"] = league["settings"] | {"playoff_teams": 2}
    routes[f"/user/{USER_ID}/leagues/nfl/{SEASON}"] = [league]
    routes[f"/league/{LEAGUE_ID}"] = league
    routes[f"/league/{LEAGUE_ID}/winners_bracket"] = [{"r": 1, "m": 1, "t1": 1, "t2": 2, "p": 1}]
    mine, rival = routes[f"/league/{LEAGUE_ID}/rosters"]
    mine["starters"][3] = "0"
    mine["players"].append(ROOKIE)
    rival |= {"players": ["201", "202", "203"], "starters": ["0", "202", "201", "203", "0"]}
    for roster in (mine, rival):
        roster["settings"] = dict.fromkeys(roster["settings"], 0)
    for week in range(1, 15):
        routes[f"/league/{LEAGUE_ID}/matchups/{week}"] = [
            {
                "roster_id": roster["roster_id"],
                "matchup_id": 1,
                "points": 0.0,
                "starters": roster["starters"],
                "players": roster["players"],
                "players_points": {},
            }
            for roster in (mine, rival)
        ]
    return fake


def opening_night_sleeper() -> FakeSleeper:
    """The league the morning after the season's first game, with its points in."""
    fake = new_season_sleeper()
    mine, _rival = fake.routes[f"/league/{LEAGUE_ID}/matchups/1"]
    mine |= {"players_points": dict(OPENER_POINTS), "points": sum(OPENER_POINTS.values())}
    return fake
