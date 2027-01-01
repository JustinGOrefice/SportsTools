"""A made-up league in its playoffs, for the tests of which weeks count for a team.

Your team is the waiver tests' own, with a full roster and free agents worth a move, and each
other team has the players of one of `test_cli_survival`'s two made-up teams. Nothing here is
real league data.
"""

from collections.abc import Mapping, Sequence
from copy import deepcopy
from dataclasses import replace
from datetime import datetime, timedelta
from typing import Any

from sportstools.projections.models import Dataset, Schedule
from sportstools.projections.outlook import Projector
from sportstools.sleeper.lineup import LeagueLineup, fetch_leagues, fetch_lineups
from sportstools.weekly import Week
from tests.fakes import (
    LEAGUE_ID,
    SEASON,
    USER_ID,
    FakeSleeper,
    clock_at,
    log,
    roster_json,
    set_week,
)
from tests.test_cli_matchups import FRIDAY
from tests.test_cli_survival import OTHER_TEAMS
from tests.waivers.builders import waiver_dataset, waiver_sleeper

LEAGUE = f"/league/{LEAGUE_ID}"
ROSTERS = f"{LEAGUE}/rosters"
BRACKET = f"{LEAGUE}/winners_bracket"

Bracket = list[dict[str, Any]]

# Six teams, seeded 1 to 6 by their ids, with byes for the first two: the semifinals are
# matches 3 and 4, match 5 is for fifth place, 6 is the final and 7 is for third place.
SIX: Bracket = [
    {"r": 1, "m": 1, "t1": 3, "t2": 6},
    {"r": 1, "m": 2, "t1": 4, "t2": 5},
    {"r": 2, "m": 3, "t1": 1, "t2": None, "t2_from": {"w": 2}},
    {"r": 2, "m": 4, "t1": 2, "t2": None, "t2_from": {"w": 1}},
    {"r": 2, "m": 5, "p": 5, "t1_from": {"l": 1}, "t2_from": {"l": 2}},
    {"r": 3, "m": 6, "p": 1, "t1_from": {"w": 3}, "t2_from": {"w": 4}},
    {"r": 3, "m": 7, "p": 3, "t1_from": {"l": 3}, "t2_from": {"l": 4}},
]
# Four teams: two semifinals, the final and the game for third place.
FOUR: Bracket = [
    {"r": 1, "m": 1, "t1": 1, "t2": 4},
    {"r": 1, "m": 2, "t1": 2, "t2": 3},
    {"r": 2, "m": 3, "p": 1, "t1_from": {"w": 1}, "t2_from": {"w": 2}},
    {"r": 2, "m": 4, "p": 3, "t1_from": {"l": 1}, "t2_from": {"l": 2}},
]

# Who plays whom in a week, by roster id. A team left out is paired with nobody.
Pairs = Sequence[tuple[int, int]]


def swapped(bracket: Bracket, first: int, second: int) -> Bracket:
    """The bracket with two teams in each other's places."""
    found = deepcopy(bracket)
    places = {first: second, second: first}
    for match in found:
        for side in ("t1", "t2", "w", "l"):
            match[side] = places.get(match.get(side), match.get(side))
    return found


def without(bracket: Bracket, number: int) -> Bracket:
    """The bracket without one of its matches."""
    return [match for match in deepcopy(bracket) if match["m"] != number]


def unsourced(bracket: Bracket) -> Bracket:
    """The bracket with its first round as it is, and in the later ones neither the teams nor
    where they come from."""
    return [
        match if match["r"] == 1 else {"r": match["r"], "m": match["m"], "p": match.get("p")}
        for match in bracket
    ]


def record(won: int, lost: int, ties: int = 0, points: int = 1450) -> dict[str, int]:
    return {"wins": won, "losses": lost, "ties": ties, "fpts": points}


def in_order(teams: int, first: int = 1) -> dict[int, dict[str, int]]:
    """Records that seed the teams by their ids, with 14 results each, for `playoff_league`."""
    return {team: record(14 - team, team) for team in range(first, teams + first)}


def playoff_league(  # noqa: PLR0913 - the league's shape, each part named
    bracket: Bracket | None,
    *,
    teams: int = 8,
    week: int = 15,
    pairs: Mapping[int, Pairs] | None = None,
    points: Mapping[int, Mapping[int, float]] | None = None,
    records: Mapping[int, dict[str, int]] | None = None,
    **settings: Any,
) -> FakeSleeper:
    """The made-up league with `teams` teams, of which yours is 1, playoffs of six from week 15
    and Sleeper's `bracket`, or none.

    `pairs` gives who plays whom in each week read, and `points` what each team has scored in
    it. `records` changes the teams' records from 8-5-1, and `settings` the league's.
    """
    fake = waiver_sleeper()
    players = fake.routes["/players/nfl"]
    for _, starters in OTHER_TEAMS.values():
        for player_id, (name, position, team, _, _) in starters.items():
            first, last = name.split()
            players[player_id] = {
                "player_id": player_id,
                "first_name": first,
                "last_name": last,
                "full_name": name,
                "position": position,
                "fantasy_positions": [position],
                "team": team,
                "injury_status": None,
                "age": 26,
            }
    league = fake.routes[f"/user/{USER_ID}/leagues/nfl/{SEASON}"][0]
    league["settings"] |= {"playoff_teams": 6} | settings
    league["total_rosters"] = teams
    fake.routes[LEAGUE] = league
    mine = fake.routes[ROSTERS][0]
    rosters = [mine]
    for team in range(2, teams + 1):
        ids = list(OTHER_TEAMS[3 if team % 2 else 4][1])
        owner = f"9000000000000000{team:02}"
        rosters.append(roster_json(roster_id=team, owner_id=owner, starters=ids, players=ids))
        rosters[-1]["reserve"] = None
    for team, changed in (records or {}).items():
        rosters[team - 1]["settings"] |= changed
    fake.routes[ROSTERS] = rosters
    if bracket is not None:
        fake.routes[BRACKET] = bracket
    set_week(fake, week)
    for played, found in (pairs or {}).items():
        sides = {team: game for game, pair in enumerate(found, start=1) for team in pair}
        scored = (points or {}).get(played, {})
        fake.routes[f"{LEAGUE}/matchups/{played}"] = [
            {
                "roster_id": roster["roster_id"],
                "matchup_id": sides.get(roster["roster_id"]),
                "points": scored.get(roster["roster_id"], 0.0),
                "starters": roster["starters"],
                "players": roster["players"],
                "players_points": {},
            }
            for roster in rosters
        ]
    return fake


def playoff_dataset() -> Dataset:
    """The waiver tests' made-up past, with one for the other teams' players, and a game for
    every NFL team in each of weeks 15 to 17."""
    base = waiver_dataset()
    logs, positions = dict(base.logs), dict(base.positions)
    for _, starters in OTHER_TEAMS.values():
        for player_id, (_, position, team, opponent, stats) in starters.items():
            logs[player_id] = [log(week, team, opponent, **stats) for week in range(1, 15)]
            positions[player_id] = position
    missing = [
        replace(game, week=16, kickoff=game.kickoff + timedelta(weeks=1))
        for game in base.schedule.games
        if game.week == 15 and game.home == "DET" and game.kickoff is not None
    ]
    return Dataset(logs, positions, Schedule([*base.schedule.games, *missing]))


def week_of(
    fake: FakeSleeper,
    *,
    week: int = 15,
    now: datetime = FRIDAY,
    dataset: Dataset | None = None,
    current: int | None = None,
) -> tuple[Week, LeagueLineup]:
    """The week as a command looks at it, and your team's lineup in the made-up league.
    `current` is the week it is, where `week` is a later one that was asked for."""
    # The player list is as of the same time, since a one-week tag in it is of that week.
    client = fake.client(clock=clock_at(now))
    user, _, leagues = fetch_leagues(client, "test_manager")
    entry = fetch_lineups(client, user, leagues[:1])[0]
    projector = Projector(dataset or playoff_dataset())
    found = Week(client, user, projector, client.players(), int(SEASON), week, now, current=current)
    return found, entry
