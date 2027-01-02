"""A made-up draft in the made-up league, for the tests of the command and of the web app's
Draft page. Nothing here is real league data.
"""

from dataclasses import replace
from datetime import UTC, datetime
from typing import Any

from sportstools.projections.history import Drafted, PastSeasons, SeasonTotal
from sportstools.projections.models import Dataset, Schedule
from tests.fakes import LEAGUE_ID, OTHER_LEAGUE_ID, FakeSleeper
from tests.offseason import (
    LEAGUES_2027,
    RENEWED_ID,
    WEEK_1_2027,
    dynasty_sleeper,
    hold_draft,
    renew,
    season_dataset,
    with_2027,
)

DRAFT_ID = "900000000000000009"
RENEWED_DRAFT_ID = "700000000000000003"
# The season the renewed league drafts for.
NEXT_SEASON = 2027
# When 2027's first game kicks off in the tests of its first weekend, between MIA and BUF. The
# others are on the Sunday.
THURSDAY = datetime(2027, 9, 10, 0, 20, tzinfo=UTC)


def draft_json(**overrides: Any) -> dict[str, Any]:
    return {
        "draft_id": DRAFT_ID,
        "league_id": LEAGUE_ID,
        "season": "2026",
        "type": "snake",
        "status": "drafting",
        "settings": {"teams": 2, "rounds": 3},
    } | overrides


def pick_json(number: int, player_id: str, roster_id: int, round_: int = 1) -> dict[str, Any]:
    return {"player_id": player_id, "pick_no": number, "round": round_, "roster_id": roster_id}


def with_draft(fake: FakeSleeper, *picks: dict[str, Any], **overrides: Any) -> None:
    """Give the first league a draft under way, the owner's roster in its second column."""
    listed = draft_json(**overrides)
    fake.routes[f"/league/{LEAGUE_ID}/drafts"] = [listed]
    fake.routes[f"/draft/{DRAFT_ID}"] = listed | {"slot_to_roster_id": {"1": 2, "2": 1}}
    fake.routes[f"/draft/{DRAFT_ID}/picks"] = list(picks)
    fake.routes[f"/draft/{DRAFT_ID}/traded_picks"] = []


def with_rookie_draft(fake: FakeSleeper) -> None:
    """Renew the dynasty league for 2027, with its rookie draft yet to begin and the owner's
    roster in its first column. The other league's draft is over."""
    renew(fake)
    hold_draft(fake, "pre_draft")
    listed = fake.routes[f"/league/{RENEWED_ID}/drafts"][0]
    fake.routes[f"/draft/{RENEWED_DRAFT_ID}"] = listed | {"slot_to_roster_id": {"1": 1, "2": 2}}
    fake.routes[f"/draft/{RENEWED_DRAFT_ID}/picks"] = []
    fake.routes[f"/draft/{RENEWED_DRAFT_ID}/traded_picks"] = []
    fake.routes[f"/league/{OTHER_LEAGUE_ID}/drafts"] = [draft_json(status="complete")]


def past_seasons(season: int) -> PastSeasons:
    """What nflverse would have of the made-up players before 2027: two seasons of Sore Catcher
    and one of Deep Reserve and of some of those on a roster, with New Face, a rookie, taken
    fifth. Nothing before another season."""
    if season != NEXT_SEASON:
        return PastSeasons(season)
    return PastSeasons(
        season,
        {
            "204": [
                SeasonTotal(2026, "BUF", 17, {"rec": 100.0, "rec_yd": 1200.0, "rec_td": 8.0}),
                SeasonTotal(2025, "BUF", 17, {"rec": 80.0, "rec_yd": 1000.0, "rec_td": 6.0}),
            ],
            "203": [SeasonTotal(2026, "MIA", 17, {"rec": 50.0, "rec_yd": 500.0, "rec_td": 4.0})],
            "101": [SeasonTotal(2026, "KC", 17, {"pass_yd": 4000.0, "pass_td": 25.0})],
            "105": [SeasonTotal(2026, "BUF", 17, {"pass_yd": 3000.0, "pass_td": 15.0})],
            "102": [SeasonTotal(2026, "DAL", 17, {"rec": 60.0, "rec_yd": 500.0, "rush_td": 6.0})],
            "107": [SeasonTotal(2026, "SEA", 9, {"rec": 20.0, "rec_yd": 200.0, "rush_td": 2.0})],
            "103": [SeasonTotal(2026, "MIA", 17, {"rec": 60.0, "rec_yd": 800.0})],
            "108": [SeasonTotal(2026, "GB", 17, {"rec": 40.0, "rec_yd": 500.0})],
        },
        {
            "204": Drafted(2022, 40),
            "301": Drafted(NEXT_SEASON, 5),
            "303": Drafted(NEXT_SEASON, None),
        },
    )


def a_rookie(fake: FakeSleeper, player_id: str = "301", **fields: Any) -> None:
    fake.routes["/players/nfl"][player_id] = {
        "player_id": player_id,
        "full_name": "New Face",
        "position": "WR",
        "team": "KC",
        "years_exp": 0,
    } | fields


def first_weekend(*, dynasty: bool = False) -> tuple[FakeSleeper, Dataset]:
    """A league of two teams that drafts on 2027's first weekend, every roster empty, with two
    rookies and a receiver who missed 2026 whose NFL teams play on the Sunday."""
    fake = dynasty_sleeper(WEEK_1_2027)
    renew(fake, redraft=True)
    league = fake.routes[LEAGUES_2027][0 if dynasty else 1]
    fake.routes[LEAGUES_2027] = [league]
    path = f"/league/{league['league_id']}"
    fake.routes[f"{path}/rosters"] = [
        roster | {"players": [], "starters": [], "reserve": None}
        for roster in fake.routes[f"{path}/rosters"]
    ]
    draft = draft_json(
        league_id=league["league_id"], season="2027", settings={"teams": 2, "rounds": 12}
    )
    fake.routes |= {
        f"{path}/drafts": [draft],
        f"/draft/{DRAFT_ID}": draft | {"slot_to_roster_id": {"1": 1, "2": 2}},
        f"/draft/{DRAFT_ID}/picks": [],
        f"/draft/{DRAFT_ID}/traded_picks": [],
    }
    fake.routes["/players/nfl"]["204"]["injury_status"] = None
    born = {"birth_date": "2000-10-01"}
    a_rookie(fake, "901", full_name="Ann Sample", position="RB", team="SEA", **born)
    a_rookie(fake, "902", full_name="Ben Example", team="DET", **born)
    a_rookie(fake, "903", full_name="Cal Sample", team="GB", years_exp=5, **born)
    return fake, thursday_first(with_2027(season_dataset()))


def thursday_first(data: Dataset) -> Dataset:
    """The dataset with the game between MIA and BUF of 2027's week 1 on the Thursday."""
    games = [
        replace(game, kickoff=THURSDAY)
        if (game.season, game.week, game.home) == (NEXT_SEASON, 1, "MIA")
        else game
        for game in data.schedule.games
    ]
    return replace(data, schedule=Schedule(games))


def past_first_weekend(season: int) -> PastSeasons:
    """What nflverse would have of the same players before 2027."""
    past = past_seasons(season)
    if season != NEXT_SEASON:
        return past
    missed = [
        SeasonTotal(2025, "GB", 17, {"rec": 95.0, "rec_yd": 1250.0, "rec_td": 9.0}),
        SeasonTotal(2024, "GB", 17, {"rec": 90.0, "rec_yd": 1150.0, "rec_td": 8.0}),
    ]
    picks = {"901": Drafted(NEXT_SEASON, 1), "902": Drafted(NEXT_SEASON, 12)}
    return replace(past, totals={**past.totals, "903": missed}, drafted={**past.drafted, **picks})
