"""A made-up dynasty league, or keeper league, and one of a single season, as the season ends
and until the next one begins. Nothing here is real league data.
"""

from collections.abc import Mapping
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import Any

from sportstools.projections.models import Dataset, GameLog, Schedule
from tests.fakes import (
    LEAGUE_ID,
    OTHER_LEAGUE_ID,
    USER_ID,
    FakeSleeper,
    game,
    league_json,
    roster_json,
)
from tests.waivers.builders import waiver_dataset, waiver_sleeper

# The first league, a dynasty or keeper league, as it is renewed for 2027.
RENEWED_ID = "800000000000000003"

DYNASTY = "Everlasting League"
KEEPER = "Some Stay League"
REDRAFT = "One Year League"

LEAGUES_2026 = f"/user/{USER_ID}/leagues/nfl/2026"
LEAGUES_2027 = f"/user/{USER_ID}/leagues/nfl/2027"

# The dynasty league's playoffs end in week 17, and the other's in week 16.
DYNASTY_SETTINGS = {"type": 2, "playoff_week_start": 15, "playoff_teams": 6}
# Sleeper's league type of a keeper league.
KEEPER_TYPE = 1
REDRAFT_SETTINGS = {"type": 0, "playoff_week_start": 15, "playoff_teams": 4}

# What Sleeper says of the calendar at each point from the season's last week to the next
# season's first.
WEEK_16: dict[str, Any] = {"season_type": "regular", "week": 16}
WEEK_17: dict[str, Any] = {"season_type": "regular", "week": 17}
WEEK_18: dict[str, Any] = {"season_type": "regular", "week": 18}
POSTSEASON: dict[str, Any] = {"season_type": "post", "week": 1}
OFFSEASON: dict[str, Any] = {"season_type": "off", "week": 0, "league_season": "2027"}
PRESEASON: dict[str, Any] = {
    "season_type": "pre",
    "week": 2,
    "season": "2027",
    "league_season": "2027",
}
# The next season's first week, whose games may still be to come.
WEEK_1_2027: dict[str, Any] = {
    "season_type": "regular",
    "week": 1,
    "season": "2027",
    "league_season": "2027",
}

FIRST_GAME = datetime(2026, 9, 13, 18, tzinfo=UTC)
FIRST_GAME_2027 = datetime(2027, 9, 12, 18, tzinfo=UTC)
# When the renewed league's 2027 draft is set to begin, in milliseconds as Sleeper gives a
# draft's start time.
DRAFT_DAY = int(datetime(2027, 9, 4, 23, tzinfo=UTC).timestamp() * 1000)
PAIRS = [("KC", "DAL"), ("MIA", "BUF"), ("DET", "GB"), ("SEA", "NYJ")]


def says(fake: FakeSleeper, calendar: Mapping[str, Any]) -> None:
    """Make Sleeper say it is this point of the calendar."""
    week = calendar["week"]
    fake.routes["/state/nfl"] |= {"leg": week, "display_week": week} | calendar


def dynasty_sleeper(calendar: Mapping[str, Any] = POSTSEASON) -> FakeSleeper:
    """The owner's team in a dynasty league and in one of a single season, with a rival in
    the first who has three of the waiver tests' free agents. Neither is renewed yet."""
    fake = waiver_sleeper()
    dynasty, redraft = fake.routes[LEAGUES_2026]
    dynasty |= {"name": DYNASTY, "settings": dynasty["settings"] | DYNASTY_SETTINGS}
    redraft |= {
        "name": REDRAFT,
        "total_rosters": 2,
        "settings": redraft["settings"] | REDRAFT_SETTINGS,
    }
    fake.routes[LEAGUES_2027] = []
    rosters = fake.routes[f"/league/{LEAGUE_ID}/rosters"]
    rosters[1] |= {"players": ["201", "202", "203"], "starters": ["0", "202", "201", "203", "0"]}
    fake.routes[f"/league/{OTHER_LEAGUE_ID}/rosters"] = [
        roster_json(league_id=OTHER_LEAGUE_ID),
        roster_json(roster_id=2, league_id=OTHER_LEAGUE_ID, owner_id="1", players=["201"]),
    ]
    fake.routes[f"/league/{OTHER_LEAGUE_ID}/users"] = fake.routes[f"/league/{LEAGUE_ID}/users"]
    for row in fake.routes["/players/nfl"].values():
        # Every player's birthday is on 1 October, after a season starts.
        row["birth_date"] = "2000-10-01"
    says(fake, calendar)
    return fake


def keeper_sleeper(calendar: Mapping[str, Any] = POSTSEASON) -> FakeSleeper:
    """The same with a keeper league in place of the dynasty league, and Sore Catcher, a free
    agent, no longer out, so that a pickup this season beats the bench."""
    fake = dynasty_sleeper(calendar)
    league = fake.routes[LEAGUES_2026][0]
    league |= {"name": KEEPER, "settings": league["settings"] | {"type": KEEPER_TYPE}}
    fake.routes["/players/nfl"]["204"]["injury_status"] = None
    return fake


def complete_early(fake: FakeSleeper, *, complete: bool = True) -> None:
    """Take the playoffs out of both leagues' settings, so that week 17 is their last, and have
    Sleeper list them as complete unless `complete` is False, as it does a league that cuts a
    team each week once it is down to its winner."""
    for league in fake.routes[LEAGUES_2026]:
        league["settings"] = {**league["settings"], "playoff_week_start": 0}
        if complete:
            league["status"] = "complete"


def pick_json(season: int, number: int, first: int, owner: int, before: int = 1) -> dict[str, Any]:
    """A pick that changed hands, as Sleeper lists it: its draft and round, the roster it began
    with, the one that has it now and the one that gave it up last."""
    return {
        "season": str(season),
        "round": number,
        "roster_id": first,
        "owner_id": owner,
        "previous_owner_id": before,
    }


def trade_picks(fake: FakeSleeper, *moves: Mapping[str, Any], rounds: int = 2) -> None:
    """Give the dynasty league a third team, a rookie draft of `rounds` rounds and the picks
    that changed hands in it."""
    league = fake.routes[LEAGUES_2026][0]
    league["total_rosters"] = 3
    league["settings"]["draft_rounds"] = rounds
    fake.routes[f"/league/{LEAGUE_ID}/rosters"].append(
        roster_json(roster_id=3, owner_id=None, starters=["204"], players=["204"], reserve=None)
    )
    fake.routes[f"/league/{LEAGUE_ID}/traded_picks"] = [dict(move) for move in moves]


def renew(fake: FakeSleeper, *, redraft: bool = False) -> None:
    """Renew the dynasty or keeper league for 2027 with its rosters, as its commissioner does,
    and the other league as well when asked.

    Whether Sleeper lists a renewed keeper league's rosters before its draft was not checked
    against a real league. Its keepers are set from last season's rosters before the draft.
    """
    first = fake.routes[LEAGUES_2026][0]
    leagues = [
        league_json(
            league_id=RENEWED_ID,
            name=first["name"],
            season="2027",
            previous_league_id=LEAGUE_ID,
            settings=first["settings"],
        )
    ]
    if redraft:
        settings = fake.routes[LEAGUES_2026][1]["settings"]
        leagues.append(
            league_json(
                league_id="800000000000000004",
                name=REDRAFT,
                season="2027",
                previous_league_id=OTHER_LEAGUE_ID,
                settings=settings,
            )
        )
    fake.routes[LEAGUES_2027] = leagues
    for league in leagues:
        before, after = league["previous_league_id"], league["league_id"]
        for part in ("rosters", "users"):
            fake.routes[f"/league/{after}/{part}"] = fake.routes[f"/league/{before}/{part}"]
        # Sleeper goes on listing the picks traded before the renewal.
        traded = fake.routes.get(f"/league/{before}/traded_picks", [])
        fake.routes |= {f"/league/{after}/traded_picks": traded, f"/league/{after}/drafts": []}
        # Sleeper answers an empty list for a week whose matchups are not set yet, and for one
        # with no move in it.
        fake.routes[f"/league/{after}/matchups/1"] = []
        fake.routes[f"/league/{after}/transactions/1"] = []


def hold_draft(
    fake: FakeSleeper,
    status: str,
    *,
    offseason_adds: int | None = None,
    start_time: int | None = DRAFT_DAY,
) -> None:
    """Give the renewed dynasty or keeper league its 2027 draft, as Sleeper lists it at
    `status`, and the league the undocumented setting `offseason_adds` when one is given.

    The draft has `start_time`, the date set for it, or no start time at all with None.
    """
    draft: dict[str, Any] = {
        "draft_id": "700000000000000003",
        "league_id": RENEWED_ID,
        "season": "2027",
        "status": status,
        "type": "linear",
        "settings": {"rounds": 2, "teams": 2},
    }
    if start_time is not None:
        draft["start_time"] = start_time
    fake.routes[f"/league/{RENEWED_ID}/drafts"] = [draft]
    if offseason_adds is not None:
        league = fake.routes[LEAGUES_2027][0]
        # The renewed league was given the settings of the one before it, which stay as they are.
        league["settings"] = league["settings"] | {"offseason_adds": offseason_adds}


def let_go(fake: FakeSleeper, player_id: str) -> None:
    """A player's NFL team lets him go."""
    fake.routes["/players/nfl"][player_id]["team"] = None


def season_dataset(played: int = 18) -> Dataset:
    """The waiver tests' players with 2026 played through a week, and no bye in it.

    Each did in weeks 15 to 17 what he did in week 14, and nothing in week 18, when his
    team rested him.
    """
    before = waiver_dataset()

    def through(logs: list[GameLog]) -> list[GameLog]:
        more = [
            replace(logs[-1], week=week, stats=logs[-1].stats if week < 18 else {})
            for week in range(15, played + 1)
        ]
        return [*logs, *more]

    games = [
        game(
            week,
            home,
            away,
            kickoff=FIRST_GAME + timedelta(weeks=week - 1),
            home_implied=24.0,
            away_implied=21.0,
            played=week <= played,
        )
        for week in range(1, 19)
        for home, away in PAIRS
    ]
    logs = {player_id: through(list(found)) for player_id, found in before.logs.items()}
    return replace(before, logs=logs, schedule=Schedule(games))


def with_2027(dataset: Dataset, *, opened: bool = False) -> Dataset:
    """The same with 2027's schedule out and no line on any game. None of them is played, or
    only the first when `opened`, with no statistics of it yet."""
    games = [
        game(
            week,
            home,
            away,
            season=2027,
            kickoff=FIRST_GAME_2027 + timedelta(weeks=week - 1),
            played=opened and week == 1 and (home, away) == PAIRS[0],
        )
        for week in range(1, 19)
        for home, away in PAIRS
    ]
    return replace(dataset, schedule=Schedule([*dataset.schedule.games, *games]))
