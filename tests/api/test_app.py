from datetime import timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from sportstools import __version__, services
from sportstools.api.app import create_app
from sportstools.api.engine import Engine
from sportstools.bets.bankroll import HELPLINE
from sportstools.bets.log import write_log
from sportstools.config import Settings
from sportstools.exposure import report as exposure_report
from sportstools.lineup import alerts, matchup_report, playoffs_report
from sportstools.lineup import report as lineup_report
from sportstools.odds.models import BOOK_NAMES
from sportstools.places import WEB_APP
from sportstools.projections.models import Dataset
from sportstools.projections.nflverse import ATTRIBUTION, NflverseError
from sportstools.sleeper.models import RESEEDED, TWO_WEEK_FINAL
from sportstools.store import FILE_NAME, Store
from sportstools.waivers import report as waiver_report
from tests.api.builders import (
    NOW,
    Recorder,
    ReviewRecorder,
    leagues_from,
    make_client,
    make_engine,
    make_settings,
)
from tests.bets.builders import bet
from tests.fakes import (
    AFTER_THE_CHANGE,
    BEFORE_THE_CHANGE,
    LEAGUE_ID,
    OTHER_LEAGUE_ID,
    USER_ID,
    kicking_off,
    league_json,
    roster_json,
    unscored,
)
from tests.waivers.builders import waiver_dataset

# The repository, where the README is.
ROOT = Path(__file__).parents[2]

LINEUP = f"/api/leagues/{LEAGUE_ID}/lineup"
WAIVERS = f"/api/leagues/{LEAGUE_ID}/waivers"
MATCHUP = f"/api/leagues/{LEAGUE_ID}/matchup"
PLAYOFFS = f"/api/leagues/{LEAGUE_ID}/playoffs"
EXPOSURE = "/api/exposure"
ALERTS = "/api/alerts"

# An open bet on the made-up week 15's game of KC and DAL, which kicks off at 18:00 UTC.
ON_KC = bet(id=1, kickoff="2026-12-20T18:00:00+00:00", point=-3.5)

# The rival's lineup in week 15, from players nobody in the made-up league has: nobody at
# QB, two players with a past and a kicker without one.
RIVAL_STARTERS = ["0", "202", "201", "203", "206"]


def names(players: list[dict[str, Any]]) -> list[str]:
    return [item["player"]["name"] for item in players]


def test_health(client: TestClient) -> None:
    response = client.get("/api/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "version": __version__}


def test_settings_say_whether_a_key_is_set_and_never_send_it(
    recorder: Recorder, tmp_path: Path
) -> None:
    settings = Settings(
        sleeper_username="test_manager", cache_dir=tmp_path, odds_api_key="made-up-key"
    )

    response = make_client(make_engine(recorder, settings)).get("/api/settings")

    assert response.json() == {
        "version": __version__,
        "sleeper_username": "test_manager",
        "odds_api_key_set": True,
        "credits": [
            "Leagues, rosters and trending adds: Sleeper.",
            (
                "Player and team statistics, schedules, rosters and injury reports: "
                "nflverse (CC BY 4.0). "
                "Player ids: DynastyProcess."
            ),
        ],
        "login_required": False,
        "login": "The service listens on this computer only, so it asks for no password.",
        "notifications": {
            "key": None,
            "text": (
                "This service has no key to sign notifications with, so they cannot be turned "
                "on. `sportstools push-key` makes one; see the Fantasy Football guide's "
                "Lineup alerts section."
            ),
            "devices": 0,
        },
        # This one has no data folder, so nothing it could tell of the backups and watches.
        "services": [],
    }
    assert "made-up-key" not in response.text


def service_settings(tmp_path: Path) -> Settings:
    """The settings of a service whose watches and off-server copier keep a record each."""
    return Settings(
        sleeper_username="test_manager",
        cache_dir=tmp_path / "cache",
        data_dir=tmp_path / "data",
        offsite_file=tmp_path / "offsite" / "last-copy",
    )


def test_settings_say_what_the_backups_and_the_watches_last_did(
    recorder: Recorder, tmp_path: Path
) -> None:
    settings = service_settings(tmp_path)
    client = make_client(make_engine(recorder, settings))
    before = client.get("/api/settings").json()["services"]
    half_hour = timedelta(minutes=30)
    # The alerts' watch looked 3 hours ago and not since; the backup's loop looks now.
    services.Recorder(settings.data_dir, services.ALERTS, lambda: NOW - timedelta(hours=3)).looked(
        half_hour, well=True
    )
    services.Recorder(settings.data_dir, services.BACKUP, lambda: NOW).looked(
        half_hour, well=True, archive=NOW - timedelta(hours=9)
    )

    response = client.get("/api/settings")

    assert before == []
    assert response.json()["services"] == [
        {
            "name": "Backup",
            "text": "The last backup was made at Wed Dec 16, 10:00 PM EST.",
            "flagged": False,
        },
        {
            "name": "Lineup alerts",
            "text": (
                "The lineup alerts' watch seems to have stopped: it last looked at Thu Dec 17, "
                "4:00 AM EST, and should have looked again by Thu Dec 17, 4:30 AM EST. On the "
                "server, `docker compose logs alerts-watch` shows why."
            ),
            "flagged": True,
        },
    ]


def test_a_record_that_cannot_be_read_does_not_break_the_settings(
    recorder: Recorder, tmp_path: Path
) -> None:
    settings = service_settings(tmp_path)
    assert settings.data_dir is not None
    folder = settings.data_dir / services.FOLDER
    folder.mkdir(parents=True)
    (folder / "close-watch.json").write_bytes(b"\xff half a record of made-up times")
    client = make_client(make_engine(recorder, settings))

    response = client.get("/api/settings")

    assert response.status_code == 200
    lines = response.json()["services"]
    assert len(lines) == 1
    line = lines[0]
    assert line["flagged"] is True
    assert "that file is empty or damaged" in line["text"]
    # Neither what the file holds nor where it is.
    assert "made-up times" not in response.text
    assert tmp_path.name not in response.text


def test_overview_lists_every_league(client: TestClient) -> None:
    body = client.get("/api/overview").json()

    assert body["user"] == "Test Manager"
    assert (body["season"], body["week"]) == (2026, 15)
    assert body["generated"] == "2026-12-17T07:00:00-05:00"
    team, no_team = body["teams"]
    assert team["league"] == {
        "league_id": LEAGUE_ID,
        "name": "Synthetic League",
        "season": "2026",
        "team_name": "Synthetic Squad",
        "record": "8-5-1",
    }
    assert (team["summary"], team["skipped"]) == (
        "Projected points: 65.3. No changes to make.",
        None,
    )
    assert team["recommended_points"] == pytest.approx(65.34, abs=0.01)
    # The starter at FLEX is listed questionable, and the cut for it leaves his call close.
    assert (team["changes"], team["coin_flips"]) == (0, 1)
    assert team["alerts"] == 1
    assert no_team == {
        "league": {
            "league_id": OTHER_LEAGUE_ID,
            "name": "Commissioner Only",
            "season": "2026",
            "team_name": None,
            "record": None,
        },
        "summary": None,
        "skipped": "You have no team in this league.",
        "recommended_points": None,
        "changes": 0,
        "coin_flips": 0,
        "alerts": 0,
    }


def test_overview_counts_the_changes_to_make(recorder: Recorder, client: TestClient) -> None:
    # The flex slot is left empty, with a receiver on the bench who can fill it.
    roster = recorder.sleeper.routes[f"/league/{LEAGUE_ID}/rosters"][0]
    roster["starters"] = ["101", "102", "103", "0", "105"]
    roster["settings"]["ties"] = 0

    team = client.get("/api/overview").json()["teams"][0]

    assert team["changes"] == 1
    assert team["league"]["record"] == "8-5"
    assert team["summary"].startswith("Projected points: ")
    assert "with these changes" in team["summary"]


def test_a_starter_who_only_changes_slot_is_not_counted_as_a_change(
    recorder: Recorder, client: TestClient
) -> None:
    # The quarterback slot is empty and the only passer starts at superflex. The receiver
    # on the bench fits the superflex and not the empty slot, so the passer moves up.
    roster = recorder.sleeper.routes[f"/league/{LEAGUE_ID}/rosters"][0]
    roster["starters"] = ["0", "102", "103", "106", "105"]
    roster["players"] = ["102", "103", "105", "106", "108"]

    lineup = client.get(LINEUP).json()["lineup"]
    team = client.get("/api/overview").json()["teams"][0]

    (change,) = lineup["changes"]
    assert change["text"].startswith(
        "Start Flex Option (WR, GB) [Questionable] at SUPER_FLEX, with nobody going out"
    )
    assert change["room"] == [
        "To make room, move Sam Signal from SUPER_FLEX to QB. He starts either way."
    ]
    passer, newcomer = lineup["calls"][0], lineup["calls"][4]
    assert (passer["player"]["name"], passer["changed"]) == ("Sam Signal", False)
    assert passer["reasons"][0] == (
        "Already in your lineup at SUPER_FLEX. He moves here to make room for Flex Option."
    )
    assert (newcomer["player"]["name"], newcomer["changed"]) == ("Flex Option", True)
    assert team["changes"] == 1


@pytest.mark.parametrize(("week", "cut"), [(15, True), (16, False)])
def test_an_earlier_game_with_no_score_changes_no_lineup(
    week: int, cut: bool, recorder: Recorder, client: TestClient, tmp_path: Path
) -> None:
    recorder.sleeper.routes["/players/nfl"]["103"]["injury_status"] = "Questionable"
    without_games(recorder, 16)
    stale = ReviewRecorder(recorder.sleeper, unscored(waiver_dataset(), 14))
    late = make_client(make_engine(stale, make_settings(tmp_path)))
    recorder.fetched = stale.fetched = NOW

    complete = client.get(LINEUP, params={"week": week})

    assert complete.status_code == 200
    # It is week 15, so the status cuts his projection in that week alone.
    assert ("so Wade Receiver's is cut by" in complete.text) is cut
    assert late.get(LINEUP, params={"week": week}).json() == complete.json()


def test_the_service_uses_the_projection_source_in_the_settings(
    recorder: Recorder, tmp_path: Path, client: TestClient
) -> None:
    settings = Settings(
        sleeper_username="test_manager", cache_dir=tmp_path, projection_source="model"
    )

    body = make_client(make_engine(recorder, settings)).get(LINEUP).json()

    assert body["notes"][-2].startswith("Projections are from the usage model.")
    assert body["lineup"] != client.get(LINEUP).json()["lineup"]


def test_lineup_gives_each_call_with_its_confidence(client: TestClient) -> None:
    body = client.get(LINEUP).json()

    assert body["league"]["team_name"] == "Synthetic Squad"
    assert (body["season"], body["week"]) == (2026, 15)
    lineup = body["lineup"]
    assert [call["slot"] for call in lineup["calls"]] == ["QB", "RB", "WR", "FLEX", "SUPER_FLEX"]
    quarterback = lineup["calls"][0]
    assert quarterback["player"]["name"] == "Quinn Backer"
    assert quarterback["player"]["game"] == "DAL"
    assert quarterback["player"]["kickoff"] == "2026-12-20T18:00:00Z"
    assert quarterback["alternative"]["name"] == "Tad Ender"
    assert quarterback["confidence"] > 0.99
    assert quarterback["confidence_text"] == ">99%"
    assert not quarterback["changed"]
    assert not quarterback["locked"]
    assert quarterback["reasons"][0].startswith("Projected for 18.2 points")
    assert lineup["calls"][1]["player"]["game"] == "@KC"
    assert lineup["calls"][1]["confidence"] is None
    assert lineup["calls"][1]["confidence_text"] == ""
    assert "Tad Ender" in names(lineup["bench"])
    assert body["notes"][0].startswith("Confidence is the probability")
    # Where the command line names `sportstools backtest`, the page names its own.
    assert body["notes"][2].startswith(
        "These figures are estimates. The Backtest page checks them against past seasons"
    )
    assert body["notes"][-2].startswith("Projections assume the player plays, and do not know")
    assert body["notes"][-1].startswith(
        "Player and team statistics, schedules, rosters and injury reports: nflverse"
    )


def test_lineup_lists_the_changes_in_words(recorder: Recorder, client: TestClient) -> None:
    roster = recorder.sleeper.routes[f"/league/{LEAGUE_ID}/rosters"][0]
    roster["starters"] = ["101", "102", "103", "0", "105"]

    lineup = client.get(LINEUP).json()["lineup"]

    (change,) = lineup["changes"]
    assert change["text"].startswith("Start Flex Option (WR, GB) [Questionable] at FLEX")
    assert change["room"] == []
    flex = lineup["calls"][3]
    assert flex["changed"]
    assert flex["was"] is None
    assert lineup["gain"] == pytest.approx(lineup["recommended_points"] - lineup["current_points"])
    bench = {item["player"]["name"]: item for item in lineup["bench"]}
    assert bench["Tad Ender"]["instead_of"] is not None
    assert "to outscore" in bench["Tad Ender"]["verdict"]


def test_lineup_says_how_current_the_injury_statuses_are(
    recorder: Recorder, client: TestClient
) -> None:
    recorder.fetched = NOW - timedelta(hours=3)

    body = client.get(LINEUP).json()

    assert body["stale"] is False
    assert body["statuses_as_of"] == "2026-12-17T09:00:00Z"
    assert body["data_age"] == [
        "Injury statuses are current: Sleeper's player list was fetched Thu Dec 17, 4:00 AM "
        "EST, 3 h 0 min ago. Sleeper asks for it at most once a day."
    ]
    # The made-up dataset says nothing of when it was built, so its age is not shown.
    assert body["projections_as_of"] is None


def test_lineup_warns_when_the_injury_statuses_are_past_the_limit(
    recorder: Recorder, tmp_path: Path
) -> None:
    recorder.fetched = NOW - timedelta(hours=3)
    settings = make_settings(tmp_path, status_max_age=timedelta(hours=2))

    body = make_client(make_engine(recorder, settings)).get(LINEUP).json()

    assert body["stale"] is True
    first, warning = body["data_age"]
    assert first.startswith("Injury statuses are out of date:")
    assert "past the 2-hour limit" in first
    assert warning.startswith("The injury statuses may be out of date, so each confidence")
    flex = body["lineup"]["calls"][3]
    assert flex["reasons"][-1].startswith("Listed Questionable by a status that is out of date")


def test_a_player_whose_game_has_started_is_locked(recorder: Recorder, client: TestClient) -> None:
    recorder.now = recorder.now.replace(day=20, hour=19)

    calls = client.get(LINEUP).json()["lineup"]["calls"]

    assert all(call["locked"] for call in calls)


def test_lineup_once_every_game_has_kicked_off_leaves_a_starter_with_no_game(
    recorder: Recorder, client: TestClient
) -> None:
    """Nobody can come in for a starter on a bye any more, so he is no change to make."""
    recorder.sleeper.routes["/players/nfl"]["103"]["team"] = "SEA"
    # With points he would have played for another team this week.
    matchup = recorder.sleeper.routes[f"/league/{LEAGUE_ID}/matchups/15"][0]
    matchup["players_points"]["103"] = 0.0
    before = client.get(LINEUP).json()["lineup"]
    recorder.now = recorder.now.replace(day=20, hour=23)

    after = client.get(LINEUP).json()["lineup"]
    team = client.get("/api/overview").json()["teams"][0]

    assert any("Wade Receiver" in change["text"] for change in before["changes"])
    assert after["changes"] == []
    assert after["gain"] == 0.0
    assert after["current_points"] == after["recommended_points"]
    assert after["summary"].endswith(" No changes to make.")
    receiver = after["calls"][2]
    assert (receiver["player"]["player_id"], receiver["changed"]) == ("103", False)
    assert receiver["reasons"] == [
        "He is on a bye.",
        "Every game this week has kicked off, so nobody can come in for him.",
    ]
    assert (team["changes"], team["summary"]) == (0, after["summary"])


def test_lineup_for_a_league_without_a_team(client: TestClient) -> None:
    body = client.get(f"/api/leagues/{OTHER_LEAGUE_ID}/lineup").json()

    assert body["league"]["team_name"] is None
    assert (body["lineup"], body["skipped"]) == (None, lineup_report.NO_TEAM)


def test_lineup_for_a_team_without_players(recorder: Recorder, client: TestClient) -> None:
    roster = recorder.sleeper.routes[f"/league/{LEAGUE_ID}/rosters"][0]
    roster.update(starters=None, players=None, reserve=None)
    recorder.sleeper.routes[f"/user/{USER_ID}/leagues/nfl/2026"] = [
        league_json(roster_positions=[])
    ]

    body = client.get(LINEUP).json()
    team = client.get("/api/overview").json()["teams"][0]

    assert body["league"]["team_name"] == "Synthetic Squad"
    assert (body["lineup"], body["skipped"]) == (None, lineup_report.NO_PLAYERS)
    assert (team["summary"], team["skipped"]) == (None, lineup_report.NO_PLAYERS)


def out_of_the_playoffs(recorder: Recorder) -> None:
    """Sleeper pairs two other teams in week 15, the league's first playoff week, and not
    yours: it is out, or has a bye."""
    recorder.sleeper.routes[f"/league/{LEAGUE_ID}/matchups/15"] = [
        {"roster_id": 1, "matchup_id": None},
        {"roster_id": 2, "matchup_id": 1},
        {"roster_id": 3, "matchup_id": 1},
    ]


def test_a_team_without_a_game_in_the_playoffs_gets_only_the_reason(
    recorder: Recorder, client: TestClient
) -> None:
    out_of_the_playoffs(recorder)

    team = client.get("/api/overview").json()["teams"][0]
    body = client.get(LINEUP).json()

    matchup = client.get(MATCHUP).json()

    # The same reason, in the same words, as the alerts give.
    assert (team["summary"], team["skipped"]) == (None, alerts.NO_GAME)
    assert (team["changes"], team["coin_flips"], team["alerts"]) == (0, 0, 0)
    assert (body["lineup"], body["skipped"]) == (None, alerts.NO_GAME)
    assert client.get(ALERTS).json()["teams"][0]["remark"] == alerts.NO_GAME
    assert (matchup["matchup"], matchup["skipped"]) == (None, alerts.NO_GAME)


def test_a_team_without_calls_is_not_warned_about_their_confidence(
    recorder: Recorder, tmp_path: Path
) -> None:
    out_of_the_playoffs(recorder)
    recorder.fetched = NOW - timedelta(hours=3)
    settings = make_settings(tmp_path, status_max_age=timedelta(hours=2))

    body = make_client(make_engine(recorder, settings)).get(LINEUP).json()

    assert body["stale"] is True
    (only,) = body["data_age"]
    assert only.startswith("Injury statuses are out of date:")


def after_the_final(recorder: Recorder) -> None:
    """The made-up league with four teams in its playoffs, over weeks 13 and 14."""
    routes = recorder.sleeper.routes
    over = league_json(settings={"playoff_week_start": 13, "playoff_teams": 4})
    routes[f"/user/{USER_ID}/leagues/nfl/2026"] = [over]
    routes[f"/league/{LEAGUE_ID}"] = over


def test_after_the_league_s_final_its_season_is_over(
    recorder: Recorder, client: TestClient
) -> None:
    after_the_final(recorder)

    team = client.get("/api/overview").json()["teams"][0]
    body = client.get(LINEUP).json()

    matchup = client.get(MATCHUP).json()

    over = "This league's season is over: its playoffs ended in week 14."
    assert alerts.season_over(14) == over
    assert (team["summary"], team["skipped"], team["alerts"]) == (None, over, 0)
    assert (body["lineup"], body["skipped"]) == (None, over)
    assert client.get(ALERTS).json()["teams"][0]["remark"] == over
    assert (matchup["matchup"], matchup["skipped"]) == (None, over)


def test_a_playoff_round_sleeper_has_not_paired_yet_still_gets_calls(
    recorder: Recorder, client: TestClient
) -> None:
    # Next week's round waits on this week's games, so Sleeper pairs nobody in it yet.
    without_games(recorder, 16)

    body = client.get(LINEUP, params={"week": 16}).json()
    matchup = client.get(MATCHUP, params={"week": 16}).json()

    assert body["skipped"] is None
    assert body["lineup"]["summary"].startswith("Projected points: ")
    assert client.get(ALERTS, params={"week": 16}).json()["teams"][0]["remark"] is None
    # Nor is the matchup said to have no game: Sleeper lists no opponent yet.
    assert (matchup["matchup"], matchup["skipped"]) == (None, matchup_report.NO_OPPONENT)


def test_waivers_rank_the_targets_with_a_drop_and_a_bid(client: TestClient) -> None:
    body = client.get(WAIVERS).json()

    waivers = body["waivers"]
    assert waivers["heading"] == "Waiver targets for weeks 15 to 17"
    assert waivers["intro"] == waiver_report.INTRO
    assert waivers["no_move"] is None
    assert waivers["keeper_note"] is None
    first, second = waivers["targets"][:2]
    assert first["player"]["name"] == "Wire Wonder"
    assert first["drop"]["name"] == "Tad Ender"
    assert first["gain"] > second["gain"] > 0
    assert first["chance_text"] == ">99%"
    assert (first["later"], first["stash"]) == (0, False)
    assert first["verdict"] == f"{first['gain']:+.1f} points, >99% to add points"
    assert not first["trending"]
    assert first["reasons"][0] == "Suggested bid: $26 of the $63 you have left."
    assert second["player"]["name"] == "Spare Back"
    assert second["trending"]
    # The moves fit on the roster together: the second drops someone else, is counted with the
    # first made, and bids from the whole budget left, all in the engine's own words.
    assert second["drop"]["name"] == "Flex Option"
    assert second["reasons"][:2] == [
        "Suggested bid: $8 of the $63 you have left.",
        "Counted with move 1 made first.",
    ]
    watched = {item["player"]["name"]: item["note"] for item in waivers["watched"]}
    assert watched["Sore Catcher"].startswith("900 adds in the last 24 hours.")
    # Sleeper asks for the credit wherever its trending data is shown.
    assert "Trending adds: Sleeper." in body["notes"]
    # The command line's notes, word for word but for the backtest, which the page names as
    # the Backtest page, then the credit for the statistics.
    expected = list(waiver_report.FOOTNOTES)
    expected[expected.index(waiver_report.CHECKS)] = waiver_report.checks(WEB_APP)
    assert body["notes"] == [*expected, ATTRIBUTION]


def test_waivers_bid_a_dollar_over_the_most_any_other_team_has_left(
    recorder: Recorder, client: TestClient
) -> None:
    rosters = recorder.sleeper.routes[f"/league/{LEAGUE_ID}/rosters"]
    rosters[1].update(players=["301"], settings={"waiver_budget_used": 95})
    # A team nobody manages has players and all of its budget left, but cannot bid.
    orphan = {"owner_id": None, "settings": {"waiver_budget_used": 0}}
    rosters.append(roster_json(roster_id=3, starters=["302"], players=["302"], **orphan))

    first = client.get(WAIVERS).json()["waivers"]["targets"][0]

    # The sentence is the engine's, so the page needs nothing new to show it.
    assert first["reasons"][0] == (
        "Suggested bid: $6 of the $63 you have left. No other team with players and a manager "
        "has more than $5 left."
    )


def test_waivers_with_no_move_worth_making(recorder: Recorder, client: TestClient) -> None:
    routes = recorder.sleeper.routes
    routes["/players/nfl"] = {
        player_id: player
        for player_id, player in routes["/players/nfl"].items()
        if not player_id.startswith("20")
    }

    waivers = client.get(WAIVERS).json()["waivers"]

    assert waivers["targets"] == []
    assert waivers["no_move"] == "No move this week: nobody available clearly beats your bench."


def test_waivers_say_that_the_roster_is_locked_when_there_is_no_move(
    recorder: Recorder, client: TestClient
) -> None:
    """The page shows this line alone then."""
    players = recorder.sleeper.routes["/players/nfl"]
    for player_id in [each for each in players if each.startswith("20")]:
        del players[player_id]
    players["107"]["injury_status"] = None

    waivers = client.get(WAIVERS).json()["waivers"]

    assert waivers["targets"] == []
    assert waivers["no_move"] == (
        "Hurt Runner is on reserve and no longer qualifies for it, so Sleeper locks your roster: "
        "nobody can be added or claimed until he comes off it. No move this week: with your roster "
        "as it is, nobody available clearly beats your bench."
    )


def test_waivers_for_a_team_without_players_say_why_there_are_none(
    recorder: Recorder, client: TestClient
) -> None:
    roster = recorder.sleeper.routes[f"/league/{LEAGUE_ID}/rosters"][0]
    roster.update(starters=None, players=None, reserve=None)

    waivers = client.get(WAIVERS).json()["waivers"]

    assert waivers["targets"] == []
    assert waivers["watched"] == []
    assert waivers["no_move"].startswith("This team has no players, so no pickup is suggested.")


def test_waivers_warn_about_drops_in_a_keeper_league(
    recorder: Recorder, client: TestClient
) -> None:
    keeper = league_json(settings={"type": 1, "waiver_type": 2, "waiver_budget": 100})
    recorder.sleeper.routes[f"/user/{USER_ID}/leagues/nfl/2026"] = [keeper]

    waivers = client.get(WAIVERS).json()["waivers"]

    assert waivers["targets"]
    assert waivers["keeper_note"].startswith("This is a keeper or dynasty league.")


def test_waivers_count_the_later_seasons_in_a_dynasty_league(
    recorder: Recorder, client: TestClient
) -> None:
    dynasty = league_json(settings={"type": 2, "waiver_type": 2, "waiver_budget": 100})
    recorder.sleeper.routes[f"/user/{USER_ID}/leagues/nfl/2026"] = [dynasty]

    waivers = client.get(WAIVERS).json()["waivers"]

    assert waivers["targets"]
    assert waivers["keeper_note"].startswith("This is a dynasty league, so each move also")
    assert waivers["intro"] == waiver_report.DYNASTY_INTRO
    assert all(
        any(reason.startswith("After this season: ") for reason in target["reasons"])
        for target in waivers["targets"]
    )


def test_waivers_for_a_league_without_a_team(client: TestClient) -> None:
    body = client.get(f"/api/leagues/{OTHER_LEAGUE_ID}/waivers").json()

    assert body["waivers"] is None
    assert "Trending adds: Sleeper." in body["notes"]


def with_rival(recorder: Recorder) -> None:
    recorder.sleeper.routes[f"/league/{LEAGUE_ID}/matchups/15"][1] |= {
        "starters": RIVAL_STARTERS,
        "players": RIVAL_STARTERS[1:],
        "players_points": {},
    }


def test_matchup_gives_the_chance_to_win_and_both_lineups(
    recorder: Recorder, client: TestClient
) -> None:
    with_rival(recorder)

    body = client.get(MATCHUP).json()

    assert body["league"]["team_name"] == "Synthetic Squad"
    assert (body["season"], body["week"]) == (2026, 15)
    assert (body["skipped"], body["survival"]) == (None, None)
    matchup = body["matchup"]
    assert matchup["opponent"] == "Rival Manager"
    assert (
        matchup["headline"][0]
        == f"Chance to win: {matchup['chance_text']} with your lineup as set."
    )
    # The made-up players' results barely vary, so their spreads are small and a lead is safe.
    assert 0.5 < matchup["chance"] <= 1
    assert (matchup["recommended_chance"], matchup["recommended_chance_text"]) == (None, "")
    assert matchup["changes"] == []
    assert matchup["risk"] == [matchup_report.BEST_ALREADY]
    mine, theirs = matchup["mine"], matchup["theirs"]
    assert (mine["title"], theirs["title"]) == (
        "Your starters as set",
        "Starters for Rival Manager",
    )
    assert [starter["slot"] for starter in mine["starters"]] == [
        "QB",
        "RB",
        "WR",
        "FLEX",
        "SUPER_FLEX",
    ]
    assert mine["points"] == pytest.approx(sum(starter["points"] for starter in mine["starters"]))
    quarterback = mine["starters"][0]
    assert quarterback["player"]["name"] == "Quinn Backer"
    assert quarterback["spread"] > 0
    assert quarterback["label"] == ""
    empty, *_, kicker = theirs["starters"]
    assert empty == {"slot": "QB", "player": None, "points": 0.0, "spread": None, "label": ""}
    assert kicker["player"]["name"] == "Kick Booter"
    assert (kicker["points"], kicker["spread"], kicker["label"]) == (0.0, None, "no projection")
    assert matchup["cautions"] == [
        (
            "Rival Manager starts 1 slot that will not score as it stands, so they may still "
            "change their lineup."
        ),
        "No projection, so each counts as 0: Kick Booter (K, KC).",
    ]
    # The command line's notes, word for word but for the backtest, which the page names.
    *how, backtest = matchup_report.NOTES
    assert body["notes"][: len(how)] == how
    assert body["notes"][len(how)] == (
        "These figures are estimates. The Backtest page checks the start/sit calls against "
        "past seasons, and not this chance to win."
    )
    assert backtest not in body["notes"]
    assert body["notes"][-2].startswith("Projections assume the player plays")
    assert body["notes"][-1] == ATTRIBUTION


def test_matchup_with_the_start_sit_changes(recorder: Recorder, client: TestClient) -> None:
    with_rival(recorder)
    roster = recorder.sleeper.routes[f"/league/{LEAGUE_ID}/rosters"][0]
    roster["starters"] = ["101", "102", "103", "0", "105"]

    matchup = client.get(MATCHUP).json()["matchup"]

    (change,) = matchup["changes"]
    assert change["text"].startswith("Start Flex Option (WR, GB) [Questionable] at FLEX")
    # Both round to certain here: the made-up players' spreads are small.
    assert matchup["recommended_chance"] >= matchup["chance"]
    assert matchup["recommended_chance_text"].endswith("%")
    assert matchup["headline"][0].endswith(
        f"{matchup['recommended_chance_text']} with the start/sit changes."
    )
    assert matchup["mine"]["starters"][3] == {
        "slot": "FLEX",
        "player": None,
        "points": 0.0,
        "spread": None,
        "label": "",
    }


def in_a_two_week_final(recorder: Recorder, week_16: list[dict[str, Any]]) -> None:
    """The made-up league in a final over weeks 15 and 16, with Sleeper's games for week 16."""
    routes = recorder.sleeper.routes
    final = league_json(settings={"playoff_week_start": 15, "playoff_round_type": TWO_WEEK_FINAL})
    routes[f"/user/{USER_ID}/leagues/nfl/2026"] = [final]
    routes[f"/league/{LEAGUE_ID}"] = final
    routes[f"/league/{LEAGUE_ID}/winners_bracket"] = [{"r": 1, "m": 1, "t1": 1, "t2": 2, "p": 1}]
    routes[f"/league/{LEAGUE_ID}/matchups/16"] = week_16


def test_matchup_in_a_two_week_round_is_for_the_round(
    recorder: Recorder, client: TestClient
) -> None:
    with_rival(recorder)
    in_a_two_week_final(recorder, recorder.sleeper.routes[f"/league/{LEAGUE_ID}/matchups/15"])

    matchup = client.get(MATCHUP).json()["matchup"]

    assert matchup["headline"][0] == (
        f"Chance to win the round of weeks 15 and 16: {matchup['chance_text']} with your lineup "
        "as set."
    )
    assert matchup["headline"][1].startswith("Projected score in week 15: ")
    assert matchup["headline"][2].startswith(
        "Projected score in week 16, with the lineup the start/sit engine would set"
    )
    assert matchup_report.ROUND in matchup["cautions"]


def test_matchup_keeps_a_two_week_round_in_view_once_its_week_has_kicked_off(
    recorder: Recorder, client: TestClient
) -> None:
    with_rival(recorder)
    in_a_two_week_final(recorder, recorder.sleeper.routes[f"/league/{LEAGUE_ID}/matchups/15"])
    # Sunday night of week 15, five hours after its every game kicked off.
    recorder.now = recorder.now.replace(day=20, hour=23)

    body = client.get(MATCHUP).json()

    assert body["skipped"] is None
    matchup = body["matchup"]
    assert matchup["headline"][0].startswith("Chance to win the round of weeks 15 and 16: ")
    assert matchup["headline"][3].startswith("Round score so far, from week 15: ")
    assert matchup["headline"][4].startswith("Projected round total: ")
    assert matchup["changes"] == []
    assert matchup["risk"] == [f"{matchup_report.WEEK_LOCKED} Week 16's lineup is still to set."]


def test_matchup_in_a_round_sleeper_does_not_pair_says_so(
    recorder: Recorder, client: TestClient
) -> None:
    with_rival(recorder)
    in_a_two_week_final(recorder, [])

    matchup = client.get(MATCHUP).json()["matchup"]

    assert matchup["headline"][0].startswith("Chance to win: ")
    assert matchup["cautions"][-1] == (
        "This playoff round lasts two weeks, but Sleeper does not pair the same two teams in "
        "week 16, so the chance is for this week alone."
    )


def test_matchup_in_a_best_ball_league_is_for_each_team_s_best_lineup(
    recorder: Recorder, client: TestClient
) -> None:
    with_rival(recorder)
    in_a_two_week_final(recorder, recorder.sleeper.routes[f"/league/{LEAGUE_ID}/matchups/15"])
    routes = recorder.sleeper.routes
    best = league_json(
        settings={"playoff_week_start": 15, "playoff_round_type": TWO_WEEK_FINAL, "best_ball": 1}
    )
    routes[f"/user/{USER_ID}/leagues/nfl/2026"] = [best]
    routes[f"/league/{LEAGUE_ID}"] = best
    routes[f"/league/{LEAGUE_ID}/rosters"][1] |= {"players": RIVAL_STARTERS[1:]}

    body = client.get(MATCHUP).json()

    assert body["skipped"] is None
    matchup = body["matchup"]
    assert matchup["headline"][0] == (
        f"Chance to win: {matchup['chance_text']}, with each team scoring its best lineup of "
        "the week."
    )
    assert matchup["changes"] == []
    assert matchup["risk"] == [matchup_report.BEST_BALL_SET]
    assert (matchup["mine"]["title"], matchup["theirs"]["title"]) == (
        "Your players who can score",
        "Players who can score for Rival Manager",
    )
    assert matchup_report.BEST_BALL_HOW in matchup["cautions"]
    assert matchup["cautions"][-1] == (
        "This playoff round lasts weeks 15 and 16, but in a best-ball league the chance is for "
        "this week alone."
    )


def test_matchup_leaves_a_best_ball_round_s_week_to_sleeper_once_it_has_kicked_off(
    recorder: Recorder, client: TestClient
) -> None:
    with_rival(recorder)
    in_a_two_week_final(recorder, recorder.sleeper.routes[f"/league/{LEAGUE_ID}/matchups/15"])
    routes = recorder.sleeper.routes
    best = league_json(
        settings={"playoff_week_start": 15, "playoff_round_type": TWO_WEEK_FINAL, "best_ball": 1}
    )
    routes[f"/user/{USER_ID}/leagues/nfl/2026"] = [best]
    routes[f"/league/{LEAGUE_ID}"] = best
    # Sunday night of week 15, five hours after its every game kicked off. A best-ball
    # league's chance is for this week alone, so the round is not kept in view.
    recorder.now = recorder.now.replace(day=20, hour=23)

    body = client.get(MATCHUP).json()

    assert body["matchup"] is None
    assert body["skipped"] == matchup_report.LOCKED


def test_matchup_says_why_there_is_no_chance_to_win(client: TestClient) -> None:
    # The made-up rival has no players at all.
    body = client.get(MATCHUP).json()

    assert body["matchup"] is None
    assert body["skipped"] == matchup_report.NO_STARTERS
    assert body["notes"][-1] == ATTRIBUTION


def test_matchup_for_a_league_without_a_team(client: TestClient) -> None:
    body = client.get(f"/api/leagues/{OTHER_LEAGUE_ID}/matchup").json()

    assert body["league"]["team_name"] is None
    assert (body["matchup"], body["skipped"]) == (None, matchup_report.NO_TEAM)


def with_final(recorder: Recorder) -> None:
    """The made-up league's two teams in its final, this week."""
    recorder.sleeper.routes[f"/league/{LEAGUE_ID}/winners_bracket"] = [
        {"r": 1, "m": 1, "t1": 1, "t2": 2, "w": None, "l": None}
    ]


def test_playoffs_gives_the_chance_to_win_the_title(recorder: Recorder, client: TestClient) -> None:
    with_rival(recorder)
    with_final(recorder)

    body = client.get(PLAYOFFS).json()

    assert body["league"]["team_name"] == "Synthetic Squad"
    assert (body["season"], body["week"]) == (2026, 15)
    assert body["skipped"] is None
    playoffs = body["playoffs"]
    # The final is this week's matchup, so the chance to win the title is the chance to win it.
    chance = client.get(MATCHUP).json()["matchup"]["chance_text"]
    assert playoffs["headline"] == [
        f"Chance to win the title: {chance}. {playoffs_report.IN_FINAL}",
        f"Next: the final, in week 15, against Rival Manager. Chance to win it: {chance}.",
    ]
    assert playoffs["table_lead"] == playoffs_report.TABLE_LEAD
    assert playoffs["table"]["header"] == ["Team", "Final", "Title"]
    mine, theirs = playoffs["table"]["rows"]
    assert mine == ["Synthetic Squad (you)", "100%", chance]
    assert theirs[:2] == ["Rival Manager", "100%"]
    assert playoffs["bracket_lead"] == playoffs_report.BRACKET_LEAD
    assert playoffs["bracket"] == [
        f"The final, in week 15: Synthetic Squad (you) against Rival Manager. Chance to win it: "
        f"Synthetic Squad (you) {chance}, Rival Manager {theirs[2]}."
    ]
    assert playoffs["cautions"] == []
    # The command line's notes, word for word but for the backtest, which the page names.
    *how, _ = playoffs_report.NOTES
    assert body["notes"][: len(how)] == how
    assert body["notes"][len(how)] == (
        "These figures are estimates. The Backtest page checks the start/sit calls against "
        "past seasons, and not this chance."
    )
    assert body["notes"][-1] == ATTRIBUTION


def before_the_playoffs(recorder: Recorder, **settings: int) -> None:
    """This week is the made-up league's last of the regular season."""
    for league in recorder.sleeper.routes[f"/user/{USER_ID}/leagues/nfl/2026"]:
        league["settings"] = league["settings"] | {"playoff_week_start": 16} | settings


def test_playoffs_before_they_start_give_the_chance_to_make_them(
    recorder: Recorder, client: TestClient
) -> None:
    with_rival(recorder)
    with_final(recorder)
    # Both made-up teams make the two places, whatever happens this week.
    before_the_playoffs(recorder, playoff_teams=2)

    body = client.get(PLAYOFFS).json()

    race = body["race"]
    assert race["headline"] == [
        "Chance to make the playoffs: 100%.",
        "2 of 2 teams make it, after the games of week 15.",
    ]
    assert race["table_lead"] == playoffs_report.RACE_LEAD
    assert race["table"]["header"] == ["Team", "Record", "Points", "Playoffs"]
    assert race["table"]["rows"] == [
        ["Synthetic Squad (you)", "8-5-1", "1450.62", "100%"],
        ["Rival Manager", "8-5-1", "1450.62", "100%"],
    ]
    assert body["race_skipped"] is None
    assert body["playoffs"]["cautions"][0].startswith("The playoffs start in week 16.")
    # The seeding waits on this week's games, so no bracket is drawn yet.
    assert body["playoffs"]["bracket"] == []
    assert body["notes"][: len(playoffs_report.NOTES) - 1] == list(playoffs_report.NOTES[:-1])


def test_playoffs_say_why_there_is_no_chance_to_make_them(
    recorder: Recorder, client: TestClient
) -> None:
    with_final(recorder)
    before_the_playoffs(recorder)

    body = client.get(PLAYOFFS).json()

    assert (body["race"], body["race_skipped"]) == (None, playoffs_report.RACE_NO_SPOTS)
    assert body["playoffs"] is not None


def test_playoffs_say_why_there_is_no_chance_to_give(
    recorder: Recorder, client: TestClient
) -> None:
    # Sleeper answers null for a league without a bracket yet.
    recorder.sleeper.routes[f"/league/{LEAGUE_ID}/winners_bracket"] = None

    body = client.get(PLAYOFFS).json()

    assert (body["playoffs"], body["skipped"]) == (None, playoffs_report.NO_BRACKET)
    assert body["notes"][-1] == ATTRIBUTION


def test_playoffs_say_why_a_re_seeded_bracket_has_no_chance_to_give(
    recorder: Recorder, client: TestClient
) -> None:
    for league in recorder.sleeper.routes[f"/user/{USER_ID}/leagues/nfl/2026"]:
        league["settings"] = league["settings"] | {"playoff_seed_type": RESEEDED}
    # Six teams over three rounds, with byes for the first two seeds.
    recorder.sleeper.routes[f"/league/{LEAGUE_ID}/winners_bracket"] = [
        {"r": 1, "m": 1, "t1": 3, "t2": 6},
        {"r": 1, "m": 2, "t1": 4, "t2": 5},
        {"r": 2, "m": 3, "t1": 1, "t2": None, "t2_from": {"w": 2}},
        {"r": 2, "m": 4, "t1": 2, "t2": None, "t2_from": {"w": 1}},
        {"r": 3, "m": 5, "t1_from": {"w": 3}, "t2_from": {"w": 4}, "p": 1},
    ]

    body = client.get(PLAYOFFS).json()

    # The made-up league does not say how many teams make the playoffs.
    assert (body["playoffs"], body["skipped"]) == (None, playoffs_report.RESEEDS_NO_SPOTS)


def test_playoffs_for_a_league_without_a_team(client: TestClient) -> None:
    body = client.get(f"/api/leagues/{OTHER_LEAGUE_ID}/playoffs").json()

    assert body["league"]["team_name"] is None
    assert (body["playoffs"], body["skipped"]) == (None, playoffs_report.NO_TEAM)


def test_playoffs_are_always_from_this_week(recorder: Recorder, client: TestClient) -> None:
    with_final(recorder)

    response = client.get(f"{PLAYOFFS}?refresh=true&week=14")

    assert response.status_code == 200
    assert response.json()["week"] == 15
    assert recorder.refreshes == [True]


def test_alerts_list_what_needs_fixing_in_every_league(client: TestClient) -> None:
    body = client.get(ALERTS).json()

    assert (body["season"], body["week"], body["current_week"]) == (2026, 15, 15)
    assert body["generated"] == "2026-12-17T07:00:00-05:00"
    assert body["heading"] == "Lineup alerts for week 15 of 2026: 1 to look at"
    team, no_team = body["teams"]
    assert team["league"]["team_name"] == "Synthetic Squad"
    assert team["remark"] is None
    assert team["alerts"] == [
        {
            "slot": "FLEX",
            "certain": False,
            "message": (
                "Flex Option is listed Questionable: check that he is active before kickoff. "
                "His game kicks off Sun Dec 20, 1:00 PM EST."
            ),
            "remedy": "If he sits, you could start: Tad Ender (TE, DET), Last Man (WR, DAL).",
        }
    ]
    assert no_team["league"]["league_id"] == OTHER_LEAGUE_ID
    assert (no_team["alerts"], no_team["remark"]) == ([], alerts.NO_TEAM)
    # The command line's notes after the age of the injury statuses, but for the place that
    # says whom to start: the page has a Lineup tab for each league.
    first, *rest = body["notes"]
    assert first.startswith("Injury statuses come from Sleeper's player list")
    assert rest == [
        "A starter whose game has kicked off is locked, so he is not checked.",
        "The league's Lineup tab says which bench player to start, from the projections.",
        ATTRIBUTION,
    ]


def test_the_league_pages_give_eastern_times_on_a_clock_in_utc(
    recorder: Recorder, tmp_path: Path
) -> None:
    # As on the server. The kickoff is after the clocks go back and the page is read before,
    # so an offset fixed when it is read would put the kickoff an hour out.
    dataset = kicking_off(waiver_dataset(), 15, AFTER_THE_CHANGE)
    october = ReviewRecorder(recorder.sleeper, dataset)
    october.now = october.fetched = BEFORE_THE_CHANGE
    with_rival(october)
    client = make_client(make_engine(october, make_settings(tmp_path)))

    alerted = client.get(ALERTS).json()
    exposed = client.get(EXPOSURE).json()
    lineup = client.get(LINEUP).json()

    (alert,) = alerted["teams"][0]["alerts"]
    assert "His game kicks off Sun Nov 1, 8:20 PM EST." in alert["message"]
    assert "as of Fri Oct 30, 12:00 PM EDT." in alerted["notes"][0]
    assert alerted["generated"] == "2026-10-30T12:00:00-04:00"
    assert exposed["sections"][0]["items"][0]["text"] == "DAL at KC, Sun Nov 1, 8:20 PM EST"
    assert "was fetched Fri Oct 30, 12:00 PM EDT, under a minute ago" in lineup["data_age"][0]


def test_an_empty_slot_names_the_bench_players_who_could_fill_it(
    recorder: Recorder, client: TestClient
) -> None:
    roster = recorder.sleeper.routes[f"/league/{LEAGUE_ID}/rosters"][0]
    roster["starters"] = ["101", "102", "103", "0", "105"]

    (alert,) = client.get(ALERTS).json()["teams"][0]["alerts"]

    assert alert == {
        "slot": "FLEX",
        "certain": True,
        "message": "Nobody starts here.",
        "remedy": (
            "You could start: Tad Ender (TE, DET), Flex Option (WR, GB) [Questionable], "
            "Last Man (WR, DAL)."
        ),
    }


def test_a_slot_nobody_on_the_bench_fits_sends_you_to_the_waivers_tab(
    recorder: Recorder, client: TestClient
) -> None:
    roster = recorder.sleeper.routes[f"/league/{LEAGUE_ID}/rosters"][0]
    # The running back is gone, and nobody else on the roster plays the position.
    roster["starters"] = ["101", "0", "103", "106", "105"]
    roster["players"] = ["101", "103", "105", "106", "108"]
    roster["reserve"] = []

    (alert,) = client.get(ALERTS).json()["teams"][0]["alerts"]

    # The command line names `sportstools waivers`, where the page has a Waivers tab.
    assert (alert["slot"], alert["remedy"]) == (
        "RB",
        "Nobody on your bench fits this slot. The league's Waivers tab ranks the free agents.",
    )


@pytest.mark.parametrize("path", ["/api/overview", ALERTS, LINEUP, WAIVERS, MATCHUP, PLAYOFFS])
def test_a_league_page_names_no_command_it_has_a_tab_or_a_page_for(
    recorder: Recorder, client: TestClient, path: str
) -> None:
    """The command line's notes name its commands. A page names its tabs and pages."""
    # Two empty slots, so the alerts say whom to start.
    roster = recorder.sleeper.routes[f"/league/{LEAGUE_ID}/rosters"][0]
    roster["starters"] = ["101", "0", "103", "0", "105"]

    body = client.get(path).json()

    assert "sportstools" not in str(body)


def test_alerts_say_when_nothing_needs_fixing(recorder: Recorder, client: TestClient) -> None:
    roster = recorder.sleeper.routes[f"/league/{LEAGUE_ID}/rosters"][0]
    roster["starters"] = ["101", "102", "103", "109", "105"]

    body = client.get(ALERTS).json()
    team = body["teams"][0]

    assert body["heading"] == "Lineup alerts for week 15 of 2026: none"
    assert (team["alerts"], team["remark"]) == ([], alerts.NOTHING_TO_FIX)
    assert not any("bench player to start" in note for note in body["notes"])
    assert client.get("/api/overview").json()["teams"][0]["alerts"] == 0


def test_alerts_once_every_game_has_kicked_off(recorder: Recorder, client: TestClient) -> None:
    recorder.now = NOW + timedelta(days=5)

    body = client.get(ALERTS).json()

    assert body["teams"][0]["remark"] == alerts.LOCKED
    assert client.get("/api/overview").json()["teams"][0]["alerts"] == 0


def test_alerts_for_another_week_and_afresh(recorder: Recorder, client: TestClient) -> None:
    without_games(recorder, 16)

    body = client.get(ALERTS, params={"week": 16, "refresh": "true"}).json()

    assert body["week"] == 16
    assert body["heading"].startswith("Lineup alerts for week 16 of 2026: ")
    assert recorder.refreshes[-1] is True
    assert client.get(ALERTS, params={"week": 19}).status_code == 422


def item(text: str, *children: dict[str, Any]) -> dict[str, Any]:
    return {"text": text, "items": list(children)}


def test_exposure_lists_each_game_with_the_starters_and_bets_on_it(
    recorder: Recorder, client: TestClient, tmp_path: Path
) -> None:
    with_rival(recorder)
    write_log(make_settings(tmp_path).bets_file, [ON_KC])

    body = client.get(EXPOSURE).json()

    assert (body["season"], body["week"], body["current_week"]) == (2026, 15, 15)
    assert body["heading"].startswith("Exposure in week 15 of 2026: what rides on each game")
    assert body["remarks"] == ["Open bets: 1, with $20.00 of your own money on them."]
    games, left_out = body["sections"]
    assert games["title"] == exposure_report.GAMES
    first, *_ = games["items"]
    # The made-up rival starts a kicker, who has no projection.
    assert first == item(
        "DAL at KC, Sun Dec 20, 1:00 PM EST",
        item(
            "For you: 23.1 points to come",
            item("Quinn Backer (QB, KC): 18.2 in Synthetic League"),
            item("Rush Carrier (RB, DAL): 5.0 in Synthetic League"),
        ),
        item(
            "Against you: 0.0 points to come",
            item("Kick Booter (K, KC): no projection in Synthetic League"),
        ),
        item(
            "Open bets: $20.00 of your own money, to win $18.18",
            item("#1 Kansas City Chiefs -3.5 -110 at FanDuel, $20.00"),
        ),
    )
    assert left_out == {
        "title": exposure_report.LEFT_OUT,
        "items": [item("Commissioner Only: You have no team in this league.")],
    }
    # The page's notes name its tabs and the Bets page's forms where the command line's
    # name commands.
    *same, props = exposure_report.NOTES[3:]
    assert body["notes"][3 : len(exposure_report.NOTES) - 1] == same
    assert body["notes"][len(exposure_report.NOTES) - 1].startswith("A prop that names its player")
    shown = " ".join(body["notes"])
    assert props not in body["notes"]
    assert "Correct bet names the player" in shown
    assert "`sportstools" not in shown
    assert "`start-sit`" not in shown
    assert "`matchups`" not in shown
    assert "`--player`" not in shown
    assert body["notes"][-1] == HELPLINE


# A two-leg parlay on no game yet, since neither leg is matched to one.
UNMATCHED_PARLAY = bet(
    id=2,
    event="Two-leg parlay",
    event_id=None,
    kickoff=None,
    market="parlay",
    selection="Chiefs and Lions",
    point=None,
    odds=264,
    leg_count=2,
)


def test_exposure_sends_a_parlay_still_to_match_to_the_bets_page(
    recorder: Recorder, client: TestClient, tmp_path: Path
) -> None:
    with_rival(recorder)
    write_log(make_settings(tmp_path).bets_file, [ON_KC, UNMATCHED_PARLAY])

    body = client.get(EXPOSURE).json()

    (other,) = [part for part in body["sections"] if part["title"] == exposure_report.OTHER_BETS]
    (parlay,) = other["items"]
    assert parlay["text"] == "#2 open: Chiefs and Lions (parlay) +264 at FanDuel, $20.00"
    # The legs are matched on the Bets page, which this page names in place of a command.
    assert parlay["items"][-1]["text"] == (
        "0 of its 2 legs are matched to a game. Match the rest on the Bets page so it can get "
        "a closing price. A parlay with two legs on one game gets none, but its legs still say "
        "which games it counts on."
    )


def test_exposure_lists_a_parlay_under_each_player_a_leg_is_on(
    recorder: Recorder, client: TestClient, tmp_path: Path
) -> None:
    with_rival(recorder)
    # His son is in the same game, and in no lineup.
    players = recorder.sleeper.routes["/players/nfl"]
    players["301"] = players["101"] | {"player_id": "301", "full_name": "Quinn Backer Jr."}
    leg = {
        "event": "Dallas Cowboys at Kansas City Chiefs",
        "event_id": "made-up-game",
        "kickoff": ON_KC.kickoff,
        "market": "player_pass_yds",
        "selection": "Over",
        "point": 250.5,
        "player": "Quinn Backer",
    }
    legs = [leg, leg | {"player": "Quinn Backer Jr."}]
    write_log(
        make_settings(tmp_path).bets_file, [bet(**UNMATCHED_PARLAY.model_dump() | {"legs": legs})]
    )

    body = client.get(EXPOSURE).json()

    players = [part for part in body["sections"] if part["title"] == exposure_report.PLAYERS]
    # The page shows the engine's words as they are.
    parlay = (
        "1 open parlay with a leg on him (#2): $20.00 of your own money on all its legs, to win "
        "$52.80 if every leg wins"
    )
    lines = [
        item(f"Quinn Backer (QB, KC): for you in Synthetic League (18.2); {parlay}"),
        item(f"Quinn Backer Jr., in no lineup, in DAL at KC: {parlay}"),
    ]
    assert players == [{"title": exposure_report.PLAYERS, "items": lines}]


def test_exposure_without_a_bet_log_says_no_bet_is_open(
    recorder: Recorder, client: TestClient
) -> None:
    with_rival(recorder)

    body = client.get(EXPOSURE).json()

    assert body["remarks"] == [exposure_report.NO_BETS]


def test_exposure_refuses_a_bet_log_it_cannot_read(recorder: Recorder, tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    settings.bets_file.write_text("not,a,bet,log\n1,2,3,4\n")
    client = make_client(make_engine(recorder, settings))

    response = client.get(EXPOSURE)

    assert response.status_code >= 400
    assert "bet log" in response.json()["detail"]


def test_an_unknown_league_is_not_found(client: TestClient) -> None:
    response = client.get("/api/leagues/123/lineup")

    assert response.status_code == 404
    assert response.json() == {"detail": "Test Manager has no league with that id in 2026."}


def test_a_week_without_games_is_not_found(client: TestClient) -> None:
    response = client.get("/api/overview", params={"week": 18})

    assert response.status_code == 404
    assert response.json() == {
        "detail": "The schedule has no regular-season games in week 18 of 2026."
    }


@pytest.mark.parametrize("path", ["/api/overview", ALERTS, LINEUP, WAIVERS, MATCHUP, EXPOSURE])
def test_a_week_that_is_over_is_not_found(client: TestClient, path: str) -> None:
    """Each lineup is read as it is set now, so a week before this one is not shown."""
    response = client.get(path, params={"week": 14})

    assert response.status_code == 404
    assert response.json() == {
        # The command line names `sportstools review`, where the page has the link below.
        "detail": (
            "Week 14 of 2026 is over. Each lineup is read as it is set now, so only week 15 "
            "and later can be looked at."
        ),
        # The page links to the week's review, in the engine's words.
        "review": {"season": 2026, "week": 14, "text": "Review the lineup you set in week 14"},
    }


@pytest.mark.parametrize("week", ["0", "19", "next"])
def test_a_week_that_cannot_be_one_is_refused(client: TestClient, week: str) -> None:
    assert client.get("/api/overview", params={"week": week}).status_code == 422


def without_games(recorder: Recorder, week: int) -> None:
    """A week Sleeper lists no matchups for yet, as it answers for one far ahead."""
    recorder.sleeper.routes[f"/league/{LEAGUE_ID}/matchups/{week}"] = []


def test_the_week_can_be_chosen(recorder: Recorder, client: TestClient) -> None:
    without_games(recorder, 17)

    assert client.get("/api/overview", params={"week": 17}).json()["week"] == 17


@pytest.mark.parametrize("path", ["/api/overview", ALERTS, LINEUP, WAIVERS, MATCHUP, EXPOSURE])
def test_every_weekly_page_lists_the_weeks_to_pick_from(
    recorder: Recorder, client: TestClient, path: str
) -> None:
    """The week picker offers this week and the later ones with games, and marks this one."""
    # Sleeper answers an empty list for a week whose matchups are not set yet.
    recorder.sleeper.routes[f"/league/{LEAGUE_ID}/matchups/16"] = []

    body = client.get(path, params={"week": 16}).json()

    assert body["week"] == 16
    assert body["current_week"] == 15
    # The made-up schedule has games in weeks 1 to 17 and none in week 18. The weeks
    # before week 15 are over.
    assert body["weeks"] == [15, 16, 17]


def test_refresh_reads_sleeper_again(recorder: Recorder, client: TestClient) -> None:
    client.get("/api/overview")
    client.get("/api/overview", params={"refresh": "true"})

    assert recorder.refreshes == [False, True]


def test_no_username_says_how_to_set_one(recorder: Recorder, tmp_path: Path) -> None:
    client = make_client(make_engine(recorder, make_settings(tmp_path, username=None)))

    response = client.get("/api/overview")

    assert response.status_code == 503
    assert response.json()["detail"].startswith("No Sleeper username is set.")
    assert recorder.refreshes == []


def test_a_failure_at_sleeper_is_a_bad_gateway(recorder: Recorder, client: TestClient) -> None:
    recorder.sleeper.failures = [httpx.Response(400, text="Bad Request")]

    response = client.get("/api/overview")

    assert response.status_code == 502
    # The calendar is what the service asks for first.
    assert response.json() == {"detail": "Sleeper answered HTTP 400 for /state/nfl"}


def test_a_failure_to_load_the_results_is_a_bad_gateway(recorder: Recorder, tmp_path: Path) -> None:
    def fail(seasons: list[int]) -> Dataset:
        raise NflverseError("Could not load the nflverse data: offline")

    engine = Engine(make_settings(tmp_path), clients=recorder.clients, datasets=fail)

    response = make_client(engine).get("/api/overview")

    assert response.status_code == 502
    assert response.json() == {"detail": "Could not load the nflverse data: offline"}


@pytest.mark.parametrize("method", ["get", "post", "delete"])
def test_an_unknown_address_under_api_answers_in_json(client: TestClient, method: str) -> None:
    response = client.request(method, "/api/no-such-report")

    assert response.status_code == 404
    assert response.json() == {"detail": "Not found"}


def test_answers_are_never_stored_and_load_nothing_from_elsewhere(client: TestClient) -> None:
    headers = client.get("/api/overview").headers

    assert headers["cache-control"] == "no-store"
    assert headers["content-security-policy"].startswith("default-src 'self'")
    assert headers["x-content-type-options"] == "nosniff"
    assert headers["referrer-policy"] == "no-referrer"


def test_a_request_for_another_host_is_refused(engine: Engine) -> None:
    """A page elsewhere cannot point a name of its own at the service and read it."""
    elsewhere = TestClient(create_app(engine), base_url="http://leagues.example")

    response = elsewhere.get("/api/overview")

    assert response.status_code == 400


def test_every_host_can_be_allowed(engine: Engine) -> None:
    app = create_app(engine, allowed_hosts=["*"])

    assert TestClient(app, base_url="http://192.0.2.10:8000").get("/api/health").is_success


def test_the_notice_says_whose_project_this_is_and_where_to_get_help(client: TestClient) -> None:
    lines = client.get("/api/notice").json()["lines"]

    text = " ".join(lines)
    assert "personal project" in text
    for name in ("Sleeper", *BOOK_NAMES.values(), "the NFL", "nflverse"):
        assert name in text
    assert "not affiliated" in text
    assert "nothing in it is betting advice" in text
    assert "aged 21 and over" in text
    assert "1-800-GAMBLER" in text


def test_the_notice_is_the_one_at_the_top_of_the_readme(client: TestClient) -> None:
    readme = " ".join((ROOT / "README.md").read_text(encoding="utf-8").split())

    for line in client.get("/api/notice").json()["lines"]:
        assert line in readme


def test_the_hosting_guide_names_every_path_that_answers_a_post(client: TestClient) -> None:
    guide = (ROOT / "wiki" / "Hosting.md").read_text(encoding="utf-8")
    paths = client.get("/api/openapi.json").json()["paths"]

    unnamed = [
        path for path, calls in paths.items() if "post" in calls and f"`{path}`" not in guide
    ]

    assert unnamed == []


# A promotion whose time has passed, and a parlay boost to check a price for.
PROMOTIONS = """
[[promotion]]
name = "Old bonus"
book = "fanduel"
kind = "bonus_bet"
amount = 5
expires = 2026-12-06

[[promotion]]
name = "Parlay boost"
book = "fanduel"
kind = "parlay_boost"
boost = 30
min_legs = 2
max_stake = 10
"""

# Made-up bankroll rules.
RULES = "budget = 2000\nmax_stake = 40\nloss_limit = 500\n"

# What the path that cannot be asked for bare is asked with.
ASKED_WITH = {
    "/api/promos/same-game": {"promotion": "Parlay boost", "number": "1", "price": "+250"}
}


def test_no_get_changes_what_a_file_of_the_owner_s_holds(
    recorder: Recorder, tmp_path: Path
) -> None:
    """Opening a page changes none of them."""
    with_final(recorder)
    routes = leagues_from(recorder.sleeper).routes
    # The season's review reads the weeks that are over too.
    for week in range(1, 15):
        routes[f"/league/{LEAGUE_ID}/matchups/{week}"] = routes[f"/league/{LEAGUE_ID}/matchups/15"]
    settings = make_settings(tmp_path, data_dir=tmp_path / "data")
    settings.promos_file.write_text(PROMOTIONS, encoding="utf-8")
    write_log(settings.bets_file, [ON_KC])
    settings.bankroll_file.write_text(RULES, encoding="utf-8")
    Store(tmp_path / "data" / FILE_NAME).save_session("made-up", "salt", NOW, NOW)
    services.Recorder(settings.data_dir, services.ALERTS, lambda: NOW).looked(
        timedelta(minutes=30), well=True
    )
    client = make_client(make_engine(recorder, settings))

    def held() -> dict[Path, bytes]:
        """Every file but those the answers of Sleeper and nflverse are kept in."""
        return {
            path: path.read_bytes()
            for path in tmp_path.rglob("*")
            if path.is_file() and not path.is_relative_to(settings.cache_dir)
        }

    paths = client.get("/api/openapi.json").json()["paths"]
    gets = [path for path, calls in paths.items() if "get" in calls]
    before = held()

    answered, changed = {}, []
    for path in gets:
        answer = client.get(path.format(league_id=LEAGUE_ID), params=ASKED_WITH.get(path))
        answered[path] = answer.status_code
        if held() != before:
            changed.append(path)

    assert changed == []
    # Each got as far as its report: only a price cannot be checked, as none are kept.
    assert answered == dict.fromkeys(gets, 200) | {"/api/promos/same-game": 409}


def test_the_openapi_description_lists_the_reports(client: TestClient) -> None:
    paths = client.get("/api/openapi.json").json()["paths"]

    assert set(paths) == {
        "/api/health",
        "/api/settings",
        "/api/notice",
        "/api/overview",
        "/api/alerts",
        "/api/digest",
        "/api/review",
        "/api/review/draft",
        "/api/review/trades",
        "/api/review/waivers",
        "/api/leagues/{league_id}/lineup",
        "/api/leagues/{league_id}/waivers",
        "/api/leagues/{league_id}/matchup",
        "/api/leagues/{league_id}/playoffs",
        "/api/leagues/{league_id}/trade",
        "/api/leagues/{league_id}/values",
        "/api/exposure",
        "/api/draft",
        "/api/promos",
        "/api/promos/remove",
        "/api/promos/prices",
        "/api/promos/same-game",
        "/api/promos/same-game/log",
        "/api/promos/log",
        "/api/smart-bets",
        "/api/smart-bets/prices",
        "/api/smart-bets/log",
        "/api/check-price",
        "/api/check-price/log",
        "/api/bets",
        "/api/bets/{bet_id}/link",
        "/api/bets/{bet_id}/leg",
        "/api/bets/{bet_id}/player",
        "/api/bets/close",
        "/api/bets/{bet_id}/settle",
        "/api/bets/{bet_id}/edit",
        "/api/bets/{bet_id}/remove",
        "/api/bets/bankroll",
        "/api/bets/summary",
        "/api/backtest",
        "/api/backtest/run",
        "/api/push/devices",
        "/api/push/devices/remove",
        "/api/push/devices/check",
        "/api/push/test",
    }
    assert client.get("/docs").status_code == 404


def test_without_a_built_web_app_the_front_page_says_how_to_build_it(
    engine: Engine, tmp_path: Path
) -> None:
    for web_dir in (None, tmp_path / "missing"):
        response = make_client(engine, web_dir).get("/")

        assert response.status_code == 200
        assert "npm --prefix web run build" in response.text
        assert "cache-control" not in response.headers


def test_the_built_web_app_is_served(engine: Engine, tmp_path: Path) -> None:
    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text("<!doctype html><title>Made-up app</title>")
    (tmp_path / "assets" / "app.js").write_text("export {};")
    client = make_client(engine, tmp_path)

    front = client.get("/")

    assert "Made-up app" in front.text
    assert front.headers["content-security-policy"].startswith("default-src 'self'")
    assert client.get("/assets/app.js").text == "export {};"
    assert client.get("/missing.js").status_code == 404
    # The reports still answer beside the files.
    assert client.get("/api/health").json()["status"] == "ok"
