"""A made-up draft in the made-up league, for the tests of the command and of the web app's
Draft page. Nothing here is real league data.
"""

from typing import Any

from tests.fakes import LEAGUE_ID, OTHER_LEAGUE_ID, FakeSleeper
from tests.offseason import RENEWED_ID, hold_draft, renew

DRAFT_ID = "900000000000000009"
RENEWED_DRAFT_ID = "700000000000000003"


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


def a_rookie(fake: FakeSleeper, player_id: str = "301") -> None:
    fake.routes["/players/nfl"][player_id] = {
        "player_id": player_id,
        "full_name": "New Face",
        "position": "WR",
        "team": "KC",
        "years_exp": 0,
    }
