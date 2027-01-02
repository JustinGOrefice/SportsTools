"""The Draft page: each league's drafts that are not over, as `sportstools draft` shows them,
and what is read again while one is followed. Nothing here is real league data."""

from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from sportstools import cli
from sportstools.api.engine import DRAFT_VALUES_MAX_AGE
from sportstools.cli import main
from sportstools.draft.follow import ALL_OVER, NO_DRAFT, NO_TEAM, NOTHING_TO_FOLLOW
from sportstools.draft.report import (
    ADDS_NOTE,
    FORECAST_LINE,
    NO_GAME_NOTE,
    NO_GUESS_NOTE,
    NOBODY_LEFT,
    SURE_NOTE,
    UNORDERED_NOTE,
    UNPLAYED_NOTE,
    forecast_rank_note,
    rank_note,
)
from sportstools.places import WEB_APP
from sportstools.projections.nflverse import ATTRIBUTION
from tests.api.builders import (
    NOW,
    Recorder,
    ReviewRecorder,
    make_client,
    make_engine,
    make_settings,
)
from tests.draft.builders import (
    DRAFT_ID,
    THURSDAY,
    a_rookie,
    draft_json,
    first_weekend,
    past_first_weekend,
    past_seasons,
    pick_json,
    with_draft,
    with_rookie_draft,
)
from tests.fakes import LEAGUE_ID, OTHER_LEAGUE_ID, FakeSleeper
from tests.offseason import (
    DYNASTY,
    FIRST_GAME_2027,
    LEAGUES_2026,
    LEAGUES_2027,
    OFFSEASON,
    POSTSEASON,
    PRESEASON,
    REDRAFT,
    RENEWED_ID,
    dynasty_sleeper,
    renew,
    season_dataset,
    with_2027,
)
from tests.waivers.builders import waiver_dataset

DRAFT = "/api/draft"
EACH_READ = [f"/draft/{DRAFT_ID}", f"/draft/{DRAFT_ID}/picks", f"/draft/{DRAFT_ID}/traded_picks"]
FOLLOWING = (
    "This page reads each draft again every 30 seconds while it is on your screen, until every "
    "draft is over."
)


def read(client: TestClient, status: int = 200, **params: Any) -> Any:
    response = client.get(DRAFT, params=params)
    assert response.status_code == status, response.text
    return response.json()


def the_draft(body: Any) -> Any:
    """The one draft of the first league."""
    (draft,) = body["leagues"][0]["drafts"]
    return draft


def test_a_draft_under_way_shows_the_clock_and_who_is_left(
    client: TestClient, recorder: Recorder
) -> None:
    with_draft(recorder.sleeper, pick_json(1, "204", 2))
    a_rookie(recorder.sleeper)

    body = read(client, top=2)

    assert (body["top"], body["again"], body["following"]) == (2, 30, FOLLOWING)
    assert body["read"] == "Read from Sleeper at Thu Dec 17, 7:00 AM EST."
    first, second = body["leagues"]
    assert (first["league"]["league_id"], first["league"]["team_name"]) == (
        LEAGUE_ID,
        "Synthetic Squad",
    )
    assert (first["reason"], first["unordered"]) == (None, [])
    assert first["lead"][0] == "Values for weeks 15 to 17, with 2 teams."
    assert first["drafts"] == [
        {
            "draft_id": DRAFT_ID,
            "status": "The 2026 draft (snake, 2 teams, 3 rounds): under way, 1 of 6 picks made.",
            "clock": [
                "On the clock: pick 1.02 (2 overall), Synthetic Squad.",
                "Your pick: 1.02 (2 overall). You are on the clock.",
            ],
            "on_the_clock": True,
            "yours_title": "Your picks",
            "yours": [],
            "latest_title": "Latest picks",
            "latest": ["1.01 Sore Catcher (WR, BUF) [Out], Rival Manager"],
            "best_title": "Best still there",
            "best": {
                "header": ["", "Player", "Points", "Value", "Plays", "Adds"],
                "rows": [
                    ["1", "Wire Wonder (WR, DET)", "37.0", "+26.7", "2 wk", "+7.4"],
                    ["2", "Spare Back (RB, GB)", "17.0", "+17.0", "2 wk", "+2.1"],
                ],
            },
            "left_out": [
                "Not ranked: 1 rookie who has yet to play, with no value.",
            ],
            "valued": 3,
        }
    ]
    assert (second["reason"], second["drafts"], second["lead"]) == (NO_TEAM, [], [])
    # The notes name the web app's own pages where the command line names its commands.
    for note in (rank_note(WEB_APP), ADDS_NOTE, NO_GUESS_NOTE, NO_GAME_NOTE, ATTRIBUTION):
        assert note in body["notes"]
    assert "the league's Values tab" in body["notes"][0]
    assert "sportstools" not in " ".join(body["notes"])


def test_the_page_says_what_the_command_says(
    client: TestClient,
    recorder: Recorder,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake = recorder.sleeper
    a_rookie(fake)
    with_draft(fake, pick_json(1, "204", 2), pick_json(2, "201", 1))
    monkeypatch.setattr(cli, "current_time", lambda: NOW)

    body = read(client)
    settings = make_settings(tmp_path)
    assert main(["draft"], settings=settings, client=fake.client(), dataset=waiver_dataset()) == 0

    out = capsys.readouterr().out
    draft = the_draft(body)
    for line in (*body["leagues"][0]["lead"], draft["status"], *draft["clock"], *draft["left_out"]):
        assert f"  {line}\n" in out
    assert f"  {draft['yours_title']}: {'; '.join(draft['yours'])}.\n" in out
    assert f"  {draft['latest_title']}: {'; '.join(draft['latest'])}.\n" in out
    lines = [" ".join(line.split()) for line in out.splitlines()]
    for rank, *cells in draft["best"]["rows"]:
        assert " ".join([f"{rank}.", *cells]) in lines


def test_reading_again_reads_the_draft_alone(client: TestClient, recorder: Recorder) -> None:
    fake = recorder.sleeper
    with_draft(fake)
    assert the_draft(read(client))["on_the_clock"] is False
    fake.requests.clear()
    fake.routes[f"/draft/{DRAFT_ID}/picks"].append(pick_json(1, "204", 2))
    recorder.now += timedelta(seconds=30)

    body = read(client)

    assert fake.requests == EACH_READ
    assert the_draft(body)["on_the_clock"] is True
    assert the_draft(body)["latest"] == ["1.01 Sore Catcher (WR, BUF) [Out], Rival Manager"]
    assert body["read"].startswith("Read from Sleeper at Thu Dec 17, 7:00 AM")

    # Another number of players needs no new values either.
    fake.requests.clear()
    assert len(the_draft(read(client, top=1))["best"]["rows"]) == 1
    assert fake.requests == EACH_READ


def test_the_values_are_worked_out_again_once_old_or_when_asked(
    client: TestClient, recorder: Recorder
) -> None:
    fake = recorder.sleeper
    with_draft(fake)
    rival = fake.routes[f"/league/{LEAGUE_ID}/rosters"][1]

    def best(**params: Any) -> str:
        name: str = the_draft(read(client, **params))["best"]["rows"][0][1]
        return name

    assert best() == "Sore Catcher (WR, BUF) [Out]"
    # The rival picks up the best player still there, outside the draft.
    rival["players"] = ["204"]

    recorder.now += timedelta(seconds=DRAFT_VALUES_MAX_AGE - 1)
    assert best() == "Sore Catcher (WR, BUF) [Out]"

    recorder.now += timedelta(seconds=1)
    assert best() == "Wire Wonder (WR, DET)"

    rival["players"] = []
    assert best() == "Wire Wonder (WR, DET)"
    assert best(refresh=True) == "Sore Catcher (WR, BUF) [Out]"
    assert recorder.refreshes == [False, False, False, False, True]


def test_the_values_are_worked_out_again_once_a_game_has_kicked_off(
    client: TestClient, recorder: Recorder
) -> None:
    fake = recorder.sleeper
    with_draft(fake)
    # Every game of week 15 kicks off then.
    kickoff = datetime(2026, 12, 20, 18, tzinfo=UTC)

    def weeks_at(time: datetime) -> tuple[str, list[str]]:
        """The weeks the values count, and what was asked of Sleeper for them."""
        fake.requests.clear()
        recorder.now = time
        lead: str = read(client)["leagues"][0]["lead"][0]
        return lead, fake.requests.copy()

    look = timedelta(seconds=30)
    whole, rest = "Values for weeks 15 to 17, with 2 teams.", "Values for weeks 16 to 17, with"
    lead, _ = weeks_at(kickoff - 10 * look)
    assert lead == whole
    lead, asked = weeks_at(kickoff - look)
    assert (lead, asked) == (whole, EACH_READ)
    lead, asked = weeks_at(kickoff)
    assert lead.startswith(rest)
    assert f"/league/{LEAGUE_ID}/rosters" in asked

    # No other game is left in the week, so the values are kept as long as at any time.
    for age, kept in ((look, True), (timedelta(seconds=DRAFT_VALUES_MAX_AGE), False)):
        lead, asked = weeks_at(kickoff + age)
        assert lead.startswith(rest)
        assert (asked == EACH_READ) is kept


def test_a_failed_read_is_said_and_the_next_one_goes_on(
    client: TestClient, recorder: Recorder
) -> None:
    fake = recorder.sleeper
    with_draft(fake)
    read(client)
    fake.failures.extend([httpx.ConnectError("no network")] * 4)

    assert "Sleeper" in read(client, 502)["detail"]

    fake.requests.clear()
    assert the_draft(read(client))["clock"][0].startswith("On the clock: pick 1.01")
    assert fake.requests == EACH_READ


def test_a_draft_that_ends_is_followed_no_more(client: TestClient, recorder: Recorder) -> None:
    fake = recorder.sleeper
    a_rookie(fake)
    with_draft(fake, pick_json(1, "204", 2), pick_json(2, "201", 1))
    read(client)
    fake.routes[f"/draft/{DRAFT_ID}"]["status"] = "complete"

    body = read(client)

    assert (body["again"], body["following"]) == (None, ALL_OVER)
    draft = the_draft(body)
    assert draft["status"] == (
        "The 2026 draft (snake, 2 teams, 3 rounds): over, 2 of 6 picks made."
    )
    assert (draft["clock"], draft["on_the_clock"]) == ([], False)
    assert (draft["best"], draft["left_out"]) == (None, [])
    assert draft["yours"] == ["1.02 Wire Wonder (WR, DET)"]

    # Nothing is kept once no draft is followed, so a new one is found the next time.
    with_draft(fake)
    assert read(client)["again"] == 30


def test_with_nobody_valued_left_the_page_says_so(client: TestClient, recorder: Recorder) -> None:
    made = [
        pick_json(number, player_id, 2, round_=(number + 1) // 2)
        for number, player_id in enumerate(("201", "202", "203", "204", "205"), start=1)
    ]
    with_draft(recorder.sleeper, *made)

    draft = the_draft(read(client))

    assert (draft["best"], draft["left_out"], draft["valued"]) == (None, [NOBODY_LEFT], 0)


def test_leagues_with_no_draft_to_follow_say_why(client: TestClient, recorder: Recorder) -> None:
    body = read(client)
    assert [league["reason"] for league in body["leagues"]] == [NO_DRAFT, NO_TEAM]
    assert (body["again"], body["following"], body["notes"]) == (None, NOTHING_TO_FOLLOW, [])

    recorder.sleeper.routes[f"/league/{LEAGUE_ID}/drafts"] = [
        draft_json(type="auction", status="pre_draft")
    ]
    body = read(client)
    first = body["leagues"][0]
    assert (first["reason"], first["drafts"]) == (None, [])
    assert first["unordered"] == [
        "Not followed: the 2026 auction draft, whose picks go in no set order."
    ]
    assert (body["again"], body["notes"]) == (None, [UNORDERED_NOTE, ATTRIBUTION])


@pytest.mark.parametrize("top", ["0", "1001", "many"])
def test_a_number_of_players_the_page_cannot_list_is_refused(client: TestClient, top: str) -> None:
    assert "top: " in read(client, 422, top=top)["detail"]


def test_without_a_username_the_page_says_what_to_set(recorder: Recorder, tmp_path: Path) -> None:
    client = make_client(make_engine(recorder, make_settings(tmp_path, username=None)))

    assert "SLEEPER_USERNAME" in read(client, 503)["detail"]
    assert recorder.sleeper.requests == []


def between_seasons(
    tmp_path: Path, calendar: dict[str, Any], **options: Any
) -> tuple[TestClient, FakeSleeper]:
    """The service over the made-up leagues between 2026 and 2027."""
    fake = dynasty_sleeper(calendar)
    recorder = ReviewRecorder(fake, options.get("dataset") or season_dataset())
    recorder.now = FIRST_GAME_2027 - timedelta(days=120)
    engine = make_engine(recorder, make_settings(tmp_path), past=past_seasons)
    return make_client(engine), fake


def test_a_rookie_draft_between_seasons(tmp_path: Path) -> None:
    client, fake = between_seasons(tmp_path, OFFSEASON)
    with_rookie_draft(fake)
    a_rookie(fake)

    body = read(client)

    dynasty, redraft = body["leagues"]
    assert dynasty["league"]["league_id"] == RENEWED_ID
    assert the_draft(body)["status"] == (
        "The 2027 rookie draft (linear, 2 teams, 2 rounds): not begun yet, 0 of 4 picks made."
    )
    best = the_draft(body)["best"]
    assert best["header"] == ["", "Player", "Points", "Value", "Later", "Total", "Adds"]
    assert [row[:2] for row in best["rows"][:2]] == [
        ["1", "Sore Catcher (WR, BUF) [Out]"],
        ["2", "New Face (WR, KC) [rookie, NFL pick 5]"],
    ]
    # The notes name the web app's own pages where the command line names its commands.
    for note in (forecast_rank_note(2027, WEB_APP), SURE_NOTE, ADDS_NOTE, ATTRIBUTION):
        assert note in body["notes"]
    assert "sportstools" not in " ".join(body["notes"])
    assert (redraft["league"]["name"], redraft["reason"]) == (REDRAFT, NO_DRAFT)


def test_a_draft_before_the_season_counts_from_week_1(tmp_path: Path) -> None:
    client, fake = between_seasons(tmp_path, PRESEASON, dataset=with_2027(season_dataset()))
    with_rookie_draft(fake)

    body = read(client)

    # Only the league renewed for 2027 is left to look at: the other was for one season.
    (league,) = body["leagues"]
    assert league["league"]["league_id"] == RENEWED_ID
    assert league["lead"][0] == (
        "Forecast for 2027, weeks 1 to 17, and the 5 seasons after it, with 2 teams."
    )
    # The schedule is out, so the bye of each player's team is known.
    assert not [line for line in league["lead"] if "byes" in line]
    assert body["again"] == 30


def test_a_rookie_stays_on_the_board_past_the_season_s_first_kickoff(tmp_path: Path) -> None:
    fake, data = first_weekend()
    recorder = ReviewRecorder(fake, data)
    recorder.now = THURSDAY + timedelta(hours=20)
    engine = make_engine(recorder, make_settings(tmp_path), past=past_first_weekend)

    body = read(make_client(engine), top=50)

    draft = the_draft(body)
    names = [row[1] for row in draft["best"]["rows"]]
    assert names[1] == "Ann Sample (RB, SEA) [rookie, NFL pick 1]"
    assert "Cal Sample (WR, GB) [forecast]" in names
    assert body["leagues"][0]["lead"][-1] == FORECAST_LINE
    assert UNPLAYED_NOTE in body["notes"]
    assert draft["left_out"] == []


def test_a_redraft_league_before_its_season_has_no_later_seasons(tmp_path: Path) -> None:
    client, fake = between_seasons(tmp_path, PRESEASON, dataset=with_2027(season_dataset()))
    with_rookie_draft(fake)
    listed = fake.routes[LEAGUES_2027][0]
    listed["settings"] = listed["settings"] | {"type": 0}

    best = the_draft(read(client))["best"]

    assert best["header"] == ["", "Player", "Points", "Value", "Adds"]
    assert {len(row) for row in best["rows"]} == {5}


def test_next_season_s_leagues_come_before_one_not_renewed(tmp_path: Path) -> None:
    client, fake = between_seasons(tmp_path, PRESEASON, dataset=with_2027(season_dataset()))
    renew(fake, redraft=True)
    # Only the league of a single season has been renewed.
    fake.routes[LEAGUES_2027].pop(0)

    body = read(client)

    assert [
        (league["league"]["name"], league["league"]["season"]) for league in body["leagues"]
    ] == [(REDRAFT, "2027"), (DYNASTY, "2026")]


def test_after_a_season_with_no_dynasty_league_the_page_links_to_its_review(
    tmp_path: Path,
) -> None:
    client, fake = between_seasons(tmp_path, POSTSEASON)
    fake.routes[LEAGUES_2026] = [
        league for league in fake.routes[LEAGUES_2026] if league["league_id"] == OTHER_LEAGUE_ID
    ]

    refused = read(client, 404)

    assert refused["detail"] == (
        "The 2026 regular season is over, so there is no week left to look at."
    )
    assert refused["review"]["season"] == 2026
    assert "kept" not in refused
