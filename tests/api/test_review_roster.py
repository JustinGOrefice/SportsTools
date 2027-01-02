"""The reviews of the draft, the trades and the waiver moves, run on made-up seasons.

Nothing here reads nflverse or a real league.
"""

from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from sportstools import cli
from sportstools.cli import main
from sportstools.projections.models import Dataset, Schedule
from sportstools.projections.nflverse import ATTRIBUTION
from sportstools.review import claim_report, draft_report, trade_report, waiver_report
from sportstools.review.draft_review import UNFINISHED
from sportstools.review.season import NO_TEAM
from sportstools.review.waiver_review import NO_MOVES
from sportstools.weekly import not_under_way
from tests.api.builders import (
    NOW,
    Recorder,
    ReviewRecorder,
    leagues_from,
    leagues_path,
    make_client,
    make_engine,
    make_settings,
)
from tests.fakes import FakeSleeper, league_json, standard_dataset
from tests.review.builders import DRAFT_ID, draft_sleeper, set_draft, traded_picks_json
from tests.review.trade_builders import trade_sleeper, transactions_path
from tests.review.waiver_builders import (
    claim_json,
    rival_claim_json,
    waiver_moves_dataset,
    waiver_moves_sleeper,
)
from tests.waivers.builders import waiver_dataset

DRAFT = "/api/review/draft"
TRADES = "/api/review/trades"
WAIVERS = "/api/review/waivers"
NOTHING_FINISHED = "No week of 2026 is finished yet, so there is nothing to review."


def serve(recorder: Recorder, tmp_path: Path, **settings: Any) -> TestClient:
    return make_client(make_engine(recorder, make_settings(tmp_path, **settings)))


def printed(
    kind: str,
    sleeper: FakeSleeper,
    dataset: Dataset,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> str:
    """What `sportstools review <kind>` prints for the same leagues and results, at the time the
    service's clock shows."""
    settings = make_settings(tmp_path / "cli")
    with pytest.MonkeyPatch.context() as clock:
        clock.setattr(cli, "current_time", lambda: NOW)
        main(["review", kind], settings=settings, client=sleeper.client(), dataset=dataset)
    return capsys.readouterr().out


def says_what_the_command_says(body: dict[str, Any], out: str) -> None:
    """Every line of the page is a line the command printed, and every row one of its rows."""
    lines = [body["title"], body["graded"], *body["notes"]]
    rows: list[list[str]] = []
    for team in body["teams"]:
        assert f"{team['league']['name']} (" in out
        lines += [*team["summary"], *team["closing"]]
        lines += [team["skipped"]] if team["skipped"] else []
        for section in team["sections"]:
            lines += [section["heading"], *section["lines"], *section["after"]]
            for table in section["tables"]:
                lines += [words for words in (table["title"], table["note"]) if words]
                rows += [table["header"], *table["rows"]]
    for line in lines:
        assert f"{line}\n" in out
    squeezed = out.replace(" ", "")
    for row in rows:
        assert "".join(row).replace(" ", "") in squeezed


def test_the_draft_review_grades_each_pick(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    sleeper = leagues_from(draft_sleeper())
    sleeper.routes[f"/draft/{DRAFT_ID}/picks"] = traded_picks_json()

    body = serve(Recorder(sleeper), tmp_path).get(DRAFT).json()

    assert (body["season"], body["seasons"], body["message"]) == (2026, [2026], None)
    assert body["title"] == "Review of your teams' picks in the 2026 drafts"
    assert body["graded"] == "Graded on weeks 1 to 14."
    assert body["notes"] == [*draft_report.NOTES, ATTRIBUTION]
    team, other = body["teams"]
    assert team["league"]["team_name"] == "Synthetic Squad"
    assert (team["skipped"], team["summary"], team["closing"]) == (None, [], [])
    [draft] = team["sections"]
    assert draft["heading"] == "A snake draft of 5 rounds and 2 teams."
    assert draft["lines"][0].startswith("Your team made 5 picks.")
    assert draft["lines"][-1].startswith("On draft day your picks' places were worth 141.10")
    [basis] = draft["after"]
    assert basis.startswith("Today is what the player is worth over a replacement player")
    picks, away, today = draft["tables"]
    assert picks["title"] is None
    assert picks["header"] == list(draft_report.PICK_COLUMNS)
    assert picks["rows"][2:4] == [
        ["3.01", "Rush Carrier (RB)", "70.00", "14", "", "", "Spare Back 126.00, picked 4.01"],
        ["3.02*", "Wire Wonder (WR)", "266.00", "14", "189.00", "+77.00", "nobody scored more"],
    ]
    assert picks["note"] == draft_report.TRADED_FOR_NOTE
    assert away == {
        "title": draft_report.TRADED_AWAY_TITLE,
        "header": list(draft_report.PICK_COLUMNS),
        "rows": [
            ["5.01", "Last Man (WR)", "28.00", "14", "249.67", "-221.67", "nobody scored more"]
        ],
        "note": None,
    }
    assert today["title"] == draft_report.TODAY_TITLE
    assert today["header"] == list(draft_report.TODAY_COLUMNS)
    assert today["rows"][3] == ["3.02*", "Wire Wonder (WR)", "10.40", "26.65", "+16.25"]
    assert today["note"] == draft_report.TRADED_FOR_NOTE
    assert other["skipped"] == NO_TEAM
    assert other["sections"] == []
    says_what_the_command_says(body, printed("draft", sleeper, waiver_dataset(), tmp_path, capsys))


def test_a_keeper_league_s_draft_says_what_it_leaves_out(tmp_path: Path) -> None:
    sleeper = leagues_from(draft_sleeper())
    dynasty = league_json(settings={"type": 2}, previous_league_id="800000000000000009")
    sleeper.routes[leagues_path(2026)] = [dynasty]

    body = serve(Recorder(sleeper), tmp_path).get(DRAFT).json()

    [team] = body["teams"]
    assert draft_report.CARRIED_OVER_NOTE in team["sections"][0]["lines"]
    assert team["closing"] == [draft_report.LATER_KEEPER_NOTE]


def test_a_draft_that_is_not_reviewed_says_why(tmp_path: Path) -> None:
    sleeper = leagues_from(draft_sleeper())
    set_draft(sleeper, status="drafting")

    body = serve(Recorder(sleeper), tmp_path).get(DRAFT).json()

    [draft] = body["teams"][0]["sections"]
    assert draft == {
        "heading": "A snake draft of 5 rounds and 2 teams.",
        "lines": [UNFINISHED],
        "tables": [],
        "after": [],
    }


def test_the_trades_review_grades_each_trade(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    sleeper = leagues_from(trade_sleeper())

    body = serve(Recorder(sleeper), tmp_path).get(TRADES).json()

    assert body["title"] == "Review of your teams' trades in 2026"
    assert body["notes"] == [*trade_report.NOTES, ATTRIBUTION]
    team, other = body["teams"]
    summary, worth, basis = team["summary"]
    assert summary.startswith("Your team made 2 trades.")
    assert worth.startswith("Worth today, what your trades got you comes to 37.05")
    assert basis.startswith("Worth today is a player's value over a replacement player")
    first, second = team["sections"]
    assert first["heading"] == "Week 1 trade with Rival Manager, graded on weeks 1 to 14."
    assert first["lines"][0].startswith("You got 24.00 points in your lineup from it")
    assert first["lines"][-1].startswith("Worth today, what you got comes to 26.65")
    header = [*trade_report.PLAYER_COLUMNS, trade_report.TODAY_COLUMN]
    assert first["tables"] == [
        {
            "title": "You got",
            "header": header,
            "rows": [["Wire Wonder (WR)", "24.00", "2 of 14", "266.00", "26.65"]],
            "note": None,
        },
        {
            "title": "You gave up",
            "header": header,
            "rows": [["Last Man (WR)", "28.00", "14 of 14", "28.00", "0.00"]],
            "note": None,
        },
    ]
    assert first["after"] == [
        (
            "Wire Wonder was taken with Rival Manager's 2026 round 3 pick, and Last Man with your "
            "2026 round 5 pick."
        )
    ]
    assert second["after"] == [
        "To make room you released Hurt Runner (RB), who scored 0.00 since.",
        "You also got Rival Manager's 2027 round 2 pick (no value today).",
        "You sent $10 of waiver budget to Rival Manager.",
    ]
    assert team["closing"] == []
    assert (other["skipped"], other["summary"], other["sections"]) == (NO_TEAM, [], [])
    says_what_the_command_says(body, printed("trades", sleeper, waiver_dataset(), tmp_path, capsys))


def test_the_waivers_review_grades_each_move(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    sleeper = leagues_from(waiver_moves_sleeper())

    body = serve(ReviewRecorder(sleeper, waiver_moves_dataset()), tmp_path).get(WAIVERS).json()

    title = "Review of your teams' waiver claims and free-agent moves in 2026"
    assert body["title"] == title
    assert body["notes"] == [*waiver_report.NOTES, ATTRIBUTION]
    team, other = body["teams"]
    assert len(team["summary"]) == 3
    claims, claim, move, failed = team["sections"]
    assert claims["heading"] == claim_report.TITLE
    assert claims["lines"][0].startswith("2 waiver claims went through in the league")
    assert claims["tables"] == [
        {
            "title": None,
            "header": list(claim_report.CLAIM_COLUMNS),
            "rows": [
                ["Sore Catcher (WR)", "9", "$35", "Rival Manager, over $30 by you"],
                ["Deep Reserve (TE)", "3", "$15", "you, with no other bid listed"],
            ],
            "note": None,
        }
    ]
    assert claims["after"] == []
    assert claim["heading"] == "Week 3 waiver claim for $15, graded on weeks 3 to 14."
    assert claim["lines"] == ["Sleeper lists no other bid for him."]
    assert claim["tables"] == [
        {
            "title": None,
            "header": list(waiver_report.PICKUP_COLUMNS),
            "rows": [["Deep Reserve (TE)", "14.00", "4 of 12", "42.00", "nobody scored more"]],
            "note": None,
        }
    ]
    assert claim["after"] == ["You dropped Hurt Runner (RB), who scored 0.00 since."]
    assert move["tables"][0]["rows"] == [
        ["Spare Back (RB)", "72.00", "8 of 9", "81.00", "Hot Hand 126.00"]
    ]
    assert move["after"] == []
    assert failed["heading"].startswith("Week 9 waiver claim for $30 that failed.")
    assert failed["lines"] == [
        "Sore Catcher (WR) scored 144.00 since.",
        "You would have dropped Flex Option (WR), who scored 63.00 since.",
    ]
    assert (failed["tables"], failed["after"]) == ([], [])
    assert other["skipped"] == NO_TEAM
    out = printed("waivers", sleeper, waiver_moves_dataset(), tmp_path, capsys)
    says_what_the_command_says(body, out)


def test_a_move_that_only_drops_a_player_has_no_table(tmp_path: Path) -> None:
    sleeper = leagues_from(waiver_moves_sleeper())
    sleeper.routes[transactions_path(3)] = [claim_json(adds=None)]
    sleeper.routes[transactions_path(6)] = []
    sleeper.routes[transactions_path(9)] = []

    body = serve(ReviewRecorder(sleeper, waiver_moves_dataset()), tmp_path).get(WAIVERS).json()

    [drop] = body["teams"][0]["sections"]
    assert drop["tables"] == []
    assert drop["after"] == ["You dropped Hurt Runner (RB), who scored 0.00 since."]


def test_a_league_without_a_waiver_budget_has_no_section_for_its_claims(tmp_path: Path) -> None:
    sleeper = leagues_from(waiver_moves_sleeper())
    for week in (3, 9):
        for transaction in sleeper.routes[transactions_path(week)]:
            transaction["settings"] = {"seq": 1}

    body = serve(ReviewRecorder(sleeper, waiver_moves_dataset()), tmp_path).get(WAIVERS).json()

    claim, move, failed = body["teams"][0]["sections"]
    assert claim["heading"] == "Week 3 waiver claim, graded on weeks 3 to 14."
    assert (claim["lines"], move["lines"]) == ([], [])
    assert failed["heading"].startswith("Week 9 waiver claim that failed.")


def test_a_league_shows_its_claims_when_the_owner_made_no_move(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    sleeper = leagues_from(waiver_moves_sleeper())
    for week in (3, 6):
        sleeper.routes[transactions_path(week)] = []
    sleeper.routes[transactions_path(9)] = [
        rival_claim_json(transaction_id=f"63{number:016d}", adds={player: 2})
        for number, player in enumerate(["204"] * claim_report.SHOWN + ["205"])
    ]

    body = serve(ReviewRecorder(sleeper, waiver_moves_dataset()), tmp_path).get(WAIVERS).json()

    team = body["teams"][0]
    assert (team["skipped"], team["summary"]) == (None, [NO_MOVES])
    [claims] = team["sections"]
    assert claims["heading"] == claim_report.TITLE
    assert len(claims["tables"][0]["rows"]) == claim_report.SHOWN
    assert claims["after"] == ["These are the 15 dearest. The other one went for $35."]
    out = printed("waivers", sleeper, waiver_moves_dataset(), tmp_path, capsys)
    says_what_the_command_says(body, out)


@pytest.mark.parametrize("path", [DRAFT, TRADES, WAIVERS])
def test_a_review_says_when_no_week_is_finished(path: str, tmp_path: Path) -> None:
    standard = standard_dataset()
    unplayed = Schedule(game for game in standard.schedule.games if not game.played)
    recorder = ReviewRecorder(
        leagues_from(trade_sleeper()), Dataset(standard.logs, standard.positions, unplayed)
    )

    body = serve(recorder, tmp_path).get(path).json()

    assert body["message"] == NOTHING_FINISHED
    assert (body["title"], body["graded"], body["teams"]) == ("", "", [])
    assert body["seasons"] == [2026]


@pytest.mark.parametrize("path", [DRAFT, TRADES, WAIVERS])
def test_a_review_takes_another_season(path: str, tmp_path: Path) -> None:
    sleeper = leagues_from(trade_sleeper(), 2025)
    sleeper.routes[leagues_path(2025)] = [league_json(season="2025")]
    recorder = Recorder(sleeper)
    client = serve(recorder, tmp_path)

    body = client.get(path, params={"season": 2025, "refresh": True}).json()

    assert (body["season"], body["seasons"]) == (2025, [2026, 2025])
    assert recorder.seasons == [[2024, 2025]]
    assert recorder.refreshes == [True]
    missing = client.get(path, params={"season": 2019})
    assert missing.status_code == 404
    assert missing.json() == {"detail": "Test Manager has no NFL leagues in 2019."}


@pytest.mark.parametrize("path", [DRAFT, TRADES, WAIVERS])
def test_a_review_needs_a_sleeper_username(path: str, tmp_path: Path) -> None:
    client = serve(Recorder(leagues_from(trade_sleeper())), tmp_path, username=None)

    response = client.get(path)

    assert response.status_code == 503
    assert response.json()["detail"].startswith("No Sleeper username is set.")


@pytest.mark.parametrize("season", ["1899", "2201", "next"])
def test_a_review_refuses_a_season_it_cannot_read(season: str, tmp_path: Path) -> None:
    client = serve(Recorder(leagues_from(trade_sleeper())), tmp_path)

    assert client.get(TRADES, params={"season": season}).status_code == 422


def test_a_review_of_another_season_says_it_shows_no_worth_today(tmp_path: Path) -> None:
    sleeper = leagues_from(trade_sleeper())
    sleeper.routes["/state/nfl"] |= {"season": "2027", "league_season": "2027", "week": 3}
    sleeper.routes[leagues_path(2027)] = []

    body = serve(Recorder(sleeper), tmp_path).get(TRADES, params={"season": 2026}).json()

    team = body["teams"][0]
    assert team["closing"] == [not_under_way(2026)]
    assert len(team["summary"]) == 1
    header = team["sections"][0]["tables"][0]["header"]
    assert header == list(trade_report.PLAYER_COLUMNS)
