"""A stand-in for Sleeper's API that serves synthetic data in Sleeper's format.

Nothing here is a real user, league or player. Real responses are never committed.
"""

import json
from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx

from sportstools.projections.defence import allowed
from sportstools.projections.models import Dataset, Game, GameLog, Schedule
from sportstools.sleeper.client import BASE_URL, SleeperClient

USER_ID = "900000000000000001"
RIVAL_ID = "900000000000000002"
LEAGUE_ID = "800000000000000001"
OTHER_LEAGUE_ID = "800000000000000002"
SEASON = "2026"


def user_json() -> dict[str, Any]:
    return {
        "username": "test_manager",
        "user_id": USER_ID,
        "display_name": "Test Manager",
        "avatar": None,
    }


def league_json(**overrides: Any) -> dict[str, Any]:
    league = {
        "league_id": LEAGUE_ID,
        "name": "Synthetic League",
        "season": SEASON,
        "sport": "nfl",
        "status": "in_season",
        "season_type": "regular",
        "total_rosters": 2,
        "draft_id": "700000000000000001",
        "previous_league_id": None,
        "avatar": None,
        "settings": {"waiver_type": 2, "waiver_budget": 100, "playoff_week_start": 15},
        "scoring_settings": {"pass_yd": 0.04, "pass_td": 4, "rec": 1, "rec_yd": 0.1, "rec_td": 6},
        "roster_positions": ["QB", "RB", "WR", "FLEX", "SUPER_FLEX", "BN", "BN", "BN"],
    }
    return league | overrides


def guillotine_json(
    teams: int = 16,
    start_week: int = 1,
    last_chopped_leg: int | None = None,
    status: str = "in_season",
    **overrides: Any,
) -> dict[str, Any]:
    """A made-up league that cuts the lowest score each week, as Sleeper marks one: type 3 in
    its settings, no playoffs, `teams` teams from `start_week`, and the last week a team was
    cut in, where one has been."""
    settings = league_json()["settings"] | {
        "type": 3,
        "playoff_week_start": 0,
        "start_week": start_week,
    }
    if last_chopped_leg is not None:
        settings["last_chopped_leg"] = last_chopped_leg
    return league_json(total_rosters=teams, status=status, settings=settings) | overrides


def cut_roster_json(roster_id: int, owner_id: str | None = None) -> dict[str, Any]:
    """A made-up team Sleeper has cut from a league that cuts a team each week: every one of
    its lists is empty."""
    return roster_json(
        roster_id=roster_id, owner_id=owner_id, starters=[], players=[], reserve=[], taxi=[]
    )


def roster_json(**overrides: Any) -> dict[str, Any]:
    roster = {
        "roster_id": 1,
        "league_id": LEAGUE_ID,
        "owner_id": USER_ID,
        "co_owners": None,
        "starters": ["101", "102", "103", "0", "105"],
        "players": ["101", "102", "103", "105", "106", "107", "108", "999"],
        "reserve": ["107"],
        "taxi": None,
        "settings": {
            "wins": 8,
            "losses": 5,
            "ties": 1,
            "fpts": 1450,
            "fpts_decimal": 62,
            "fpts_against": 1390,
            "fpts_against_decimal": 8,
            "waiver_budget_used": 37,
        },
    }
    return roster | overrides


def players_json() -> dict[str, Any]:
    def player(player_id: str, first: str, last: str, position: str, team: str) -> dict[str, Any]:
        return {
            "player_id": player_id,
            "first_name": first,
            "last_name": last,
            "full_name": f"{first} {last}",
            "position": position,
            "fantasy_positions": [position],
            "team": team,
            "status": "Active",
            "active": True,
            "injury_status": None,
            "age": 26,
            "years_exp": 4,
        }

    return {
        "101": player("101", "Quinn", "Backer", "QB", "KC"),
        "102": player("102", "Rush", "Carrier", "RB", "DAL"),
        "103": player("103", "Wade", "Receiver", "WR", "MIA"),
        "105": player("105", "Sam", "Signal", "QB", "BUF"),
        "106": player("106", "Tad", "Ender", "TE", "DET"),
        "107": player("107", "Hurt", "Runner", "RB", "SEA") | {"injury_status": "IR"},
        "108": player("108", "Flex", "Option", "WR", "GB") | {"injury_status": "Questionable"},
        # A team defence has no full name, and a free agent has no team.
        "DET": {
            "player_id": "DET",
            "first_name": "Detroit",
            "last_name": "Lions",
            "position": "DEF",
        },
        "110": player("110", "Free", "Agent", "WR", "KC") | {"team": None},
    }


class FakeSleeper:
    """Answers requests from `routes`, and records every request it receives."""

    def __init__(self) -> None:
        self.routes: dict[str, Any] = {}
        self.requests: list[str] = []
        self.sleeps: list[float] = []
        # Responses or errors to give before the routes are consulted.
        self.failures: list[httpx.Response | Exception] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path.removeprefix("/v1")
        # The path as it was sent, with its escapes and its query.
        self.requests.append(request.url.raw_path.decode().removeprefix("/v1"))
        if self.failures:
            failure = self.failures.pop(0)
            if isinstance(failure, Exception):
                raise failure
            return failure
        if path not in self.routes:
            return httpx.Response(404, text="Not Found")
        # Sleeper answers null, with status 200, for a user or league it does not know.
        body = json.dumps(self.routes[path])
        return httpx.Response(200, content=body, headers={"Content-Type": "application/json"})

    def client(self, **kwargs: Any) -> SleeperClient:
        http = httpx.Client(transport=httpx.MockTransport(self.handler), base_url=BASE_URL)
        return SleeperClient(http=http, sleep=self.sleeps.append, **kwargs)


def clock_at(moment: datetime) -> Callable[[], float]:
    """A clock stopped at `moment`, for a client whose fetch times a test compares."""
    return moment.timestamp


def standard_sleeper() -> FakeSleeper:
    """A fake Sleeper with one user in two leagues, and a team in the first of them."""
    fake = FakeSleeper()
    fake.routes = {
        "/user/test_manager": user_json(),
        "/state/nfl": {
            "week": 15,
            "leg": 15,
            "display_week": 15,
            "season": SEASON,
            "season_type": "regular",
            "league_season": SEASON,
            "league_create_season": SEASON,
            "previous_season": "2025",
            "season_start_date": "2026-09-10",
        },
        f"/user/{USER_ID}/leagues/nfl/{SEASON}": [
            league_json(),
            league_json(league_id=OTHER_LEAGUE_ID, name="Commissioner Only", total_rosters=1),
        ],
        f"/league/{LEAGUE_ID}": league_json(),
        f"/league/{LEAGUE_ID}/rosters": [
            roster_json(),
            roster_json(roster_id=2, owner_id=RIVAL_ID, starters=None, players=None, reserve=None),
        ],
        f"/league/{LEAGUE_ID}/users": [
            {
                "user_id": USER_ID,
                "display_name": "Test Manager",
                "is_owner": True,
                "metadata": {"team_name": "Synthetic Squad"},
            },
            {"user_id": RIVAL_ID, "display_name": "Rival Manager", "metadata": None},
        ],
        # Read in a dynasty league: no pick has changed hands, and no draft is listed.
        f"/league/{LEAGUE_ID}/traded_picks": [],
        f"/league/{LEAGUE_ID}/drafts": [],
        # No game of the week has kicked off, so nobody has points: a player who has some before
        # his own game has played for another team.
        f"/league/{LEAGUE_ID}/matchups/15": [
            {
                "roster_id": 1,
                "matchup_id": 1,
                "points": 0.0,
                "custom_points": None,
                "starters": ["101", "102", "103", "0", "105"],
                "players": ["101", "102", "103", "105", "106"],
                "starters_points": [0.0, 0.0, 0.0, 0.0, 0.0],
                "players_points": dict.fromkeys(["101", "102", "103", "105", "106"], 0.0),
            },
            {"roster_id": 2, "matchup_id": 1, "points": None, "starters": None, "players": None},
        ],
        f"/league/{OTHER_LEAGUE_ID}/rosters": [roster_json(roster_id=1, owner_id=RIVAL_ID)],
        # No trade, claim or free-agent move in any week, unless a test lists some.
        **{
            f"/league/{league_id}/transactions/{week}": []
            for league_id in (LEAGUE_ID, OTHER_LEAGUE_ID)
            for week in range(1, 19)
        },
        "/players/nfl": players_json(),
        "/players/nfl/trending/add": [
            {"player_id": "110", "count": 4200},
            {"player_id": "106", "count": 1300},
        ],
    }
    return fake


def set_week(fake: FakeSleeper, week: int) -> None:
    """Make Sleeper say it is another week of the season."""
    fake.routes["/state/nfl"] |= {"week": week, "leg": week, "display_week": week}


def game(week: int, home: str, away: str, *, season: int = 2026, **fields: Any) -> Game:
    return Game(season, week, home, away, **fields)


def log(week: int, team: str, opponent: str, *, season: int = 2026, **stats: float) -> GameLog:
    return GameLog(season, week, team, opponent, stats)


def with_defences(dataset: Dataset) -> Dataset:
    """The dataset with a team defence for each team in a game played, which makes 2 sacks
    and allows 20 points and 300 yards in every game."""
    logs = dict(dataset.logs)
    teams = set()
    for found in dataset.schedule.games:
        if not found.played:
            continue
        for team in (found.home, found.away):
            teams.add(team)
            line = {**allowed(20.0, 300.0), "sack": 2.0}
            played = GameLog(found.season, found.week, team, found.opponent_of(team), line)
            logs[team] = [*logs.get(team, ()), played]
    return Dataset(logs, {**dataset.positions, **dict.fromkeys(teams, "DEF")}, dataset.schedule)


def unscored(dataset: Dataset, week: int) -> Dataset:
    """The dataset with no score for the first game of `week`, as in a schedule read before the
    game ended, or for a game that was never played."""
    games = list(dataset.schedule.games)
    index = next(index for index, found in enumerate(games) if found.week == week)
    games[index] = replace(games[index], played=False)
    return replace(dataset, schedule=Schedule(games))


# The Sunday night the clocks go back, 8:20 PM Eastern on 1 November 2026, which is Monday in
# UTC, and the Friday before it, while they are still on daylight saving time.
AFTER_THE_CHANGE = datetime(2026, 11, 2, 1, 20, tzinfo=UTC)
BEFORE_THE_CHANGE = datetime(2026, 10, 30, 16, tzinfo=UTC)


def kicking_off(dataset: Dataset, week: int, kickoff: datetime) -> Dataset:
    """The dataset with every game of `week` kicking off at `kickoff`."""
    games = [
        replace(found, kickoff=kickoff) if found.week == week else found
        for found in dataset.schedule.games
    ]
    return replace(dataset, schedule=Schedule(games))


def standard_dataset() -> Dataset:
    """Fourteen finished weeks for the players in `players_json`, and an unplayed week 15.

    Week 15 is the current week in `standard_sleeper`. Each pair of teams meets every week,
    with the same betting line, so the adjustment for expected team points is neutral. SEA
    has a bye in week 15. Every game kicks off at 18:00 UTC on a Sunday.
    """

    def kickoff(week: int) -> datetime:
        return datetime(2026, 9, 13, 18, tzinfo=UTC) + timedelta(weeks=week - 1)

    pairs = [("KC", "DAL"), ("MIA", "BUF"), ("DET", "GB")]
    games = [
        game(
            week,
            home,
            away,
            kickoff=kickoff(week),
            home_implied=24.0,
            away_implied=21.0,
            played=week < 15,
        )
        for week in range(1, 16)
        for home, away in pairs
    ]
    games += [game(week, "SEA", "NYJ", kickoff=kickoff(week), played=True) for week in range(1, 15)]
    weeks = range(1, 15)
    logs = {
        "101": [log(w, "KC", "DAL", pass_yd=250.0 + w, pass_td=2.0, pass_int=1.0) for w in weeks],
        "102": [
            log(w, "DAL", "KC", rush_yd=80.0, rush_td=0.5, rec=3.0, rec_yd=20.0) for w in weeks
        ],
        "103": [log(w, "MIA", "BUF", rec=6.0, rec_yd=70.0 + 2 * w, rec_td=0.5) for w in weeks],
        "105": [log(w, "BUF", "MIA", pass_yd=220.0, pass_td=1.5, rush_yd=30.0) for w in weeks],
        "106": [log(w, "DET", "GB", rec=4.0, rec_yd=45.0, rec_td=0.25) for w in weeks],
        "107": [log(w, "SEA", "NYJ", rush_yd=60.0, rush_td=0.5) for w in weeks],
        "108": [log(w, "GB", "DET", rec=5.0, rec_yd=55.0) for w in weeks],
    }
    positions = {
        "101": "QB",
        "102": "RB",
        "103": "WR",
        "105": "QB",
        "106": "TE",
        "107": "RB",
        "108": "WR",
    }
    return Dataset(logs, positions, Schedule(games))
