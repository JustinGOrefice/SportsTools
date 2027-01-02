"""The web app's page of the weekly digest, which a tap on its notification opens. Nothing
here is real league data, and nothing calls an outside service."""

from collections import Counter
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from sportstools.cli import main
from sportstools.lineup import freshness
from sportstools.projections.nflverse import ATTRIBUTION
from sportstools.push.digest import NAME_LENGTH, NOTHING
from sportstools.sleeper import SleeperClient
from tests.api.builders import (
    ReviewRecorder,
    leagues_path,
    make_client,
    make_engine,
    make_settings,
)
from tests.fakes import LEAGUE_ID, FakeSleeper, standard_sleeper
from tests.test_cli_digest import LINE, TITLE, UNREAD, beside_a_cutting_league
from tests.test_cli_last_team import last_team_dataset
from tests.test_cli_matchups import FRIDAY, RIVAL_STARTERS, with_rival
from tests.test_cli_playoffs import BRACKET, FINAL, later_weeks
from tests.test_cli_survival import WEEK_15

DIGEST = "/api/digest"
LEAGUE = f"/api/leagues/{LEAGUE_ID}"
# The pages of the four reports the digest is made of.
PARTS = ("/api/alerts", f"{LEAGUE}/lineup", f"{LEAGUE}/matchup", f"{LEAGUE}/playoffs")
NAME = "Synthetic League"


class FreshRecorder(ReviewRecorder):
    """Reads Sleeper past the cache when the page asks for that, as the service does."""

    @contextmanager
    def clients(self, refresh: bool) -> Iterator[SleeperClient]:
        self.refreshes.append(refresh)
        with self.sleeper.client(refresh=refresh) as client:
            yield client


@pytest.fixture
def sleeper() -> FakeSleeper:
    """The made-up league in its final, as the command line's tests have it."""
    fake = standard_sleeper()
    with_rival(fake)
    fake.routes[f"/league/{LEAGUE_ID}/rosters"][1] |= {
        "starters": RIVAL_STARTERS,
        "players": RIVAL_STARTERS,
    }
    fake.routes[BRACKET] = FINAL
    return fake


@pytest.fixture
def recorder(sleeper: FakeSleeper) -> FreshRecorder:
    recorder = FreshRecorder(sleeper, later_weeks())
    recorder.now = FRIDAY
    return recorder


@pytest.fixture
def client(recorder: FreshRecorder, tmp_path: Path) -> TestClient:
    return make_client(make_engine(recorder, make_settings(tmp_path)))


def test_the_page_has_the_whole_digest(client: TestClient) -> None:
    response = client.get(DIGEST)

    page = response.json()
    assert response.status_code == 200
    assert page == {
        "season": 2026,
        "week": 15,
        "generated": "2026-12-18T07:00:00-05:00",
        "title": TITLE,
        "about": (
            "Worked out at Fri Dec 18, 7:00 AM EST for this page, so its figures may be newer "
            "than a notification's."
        ),
        "warnings": [],
        # The league without a team of yours is left out. The page links each to its own.
        "leagues": [{"league_id": LEAGUE_ID, "name": NAME, "text": LINE.removeprefix(f"{NAME}: ")}],
        "notes": [ATTRIBUTION],
    }


def test_the_page_says_what_the_command_prints(
    client: TestClient,
    sleeper: FakeSleeper,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr("sportstools.cli.current_time", lambda: FRIDAY)
    settings = make_settings(tmp_path)

    code = main(["digest"], settings=settings, client=sleeper.client(), dataset=later_weeks())
    page = client.get(DIGEST).json()

    assert code == 0
    parts = [f"{league['name']}: {league['text']}" for league in page["leagues"]]
    whole = "\n".join([page["title"], *page["warnings"], *parts, "", *page["notes"]])
    out = capsys.readouterr().out
    assert out == f"{whole}\n"


def test_the_page_goes_on_without_a_league_s_matchups_until_sleeper_gives_them(
    sleeper: FakeSleeper, tmp_path: Path
) -> None:
    recorder = FreshRecorder(beside_a_cutting_league(sleeper), last_team_dataset())
    recorder.now = FRIDAY
    client = make_client(make_engine(recorder, make_settings(tmp_path)))
    sides = sleeper.routes.pop(WEEK_15)

    without = client.get(DIGEST).json()
    sleeper.routes[WEEK_15] = sides
    after = client.get(DIGEST).json()

    title, *lines = UNREAD.splitlines()
    assert without["title"] == title
    assert [f"{league['name']}: {league['text']}" for league in without["leagues"]] == lines
    assert "Chance to survive this week's cut: 7%" in after["leagues"][0]["text"]


def test_a_name_the_notification_cuts_is_whole_on_the_page(
    client: TestClient, sleeper: FakeSleeper
) -> None:
    name = "The Made-Up League Of Extraordinary Length"
    sleeper.routes[leagues_path(2026)][0] |= {"name": name}

    page = client.get(DIGEST).json()

    cut = name[NAME_LENGTH:]
    assert cut != ""
    assert [league["name"] for league in page["leagues"]] == [name]


def test_the_page_warns_when_the_injury_statuses_may_be_out_of_date(
    sleeper: FakeSleeper, tmp_path: Path
) -> None:
    recorder = ReviewRecorder(sleeper, later_weeks())
    recorder.now = FRIDAY
    recorder.fetched = FRIDAY - timedelta(hours=3)
    settings = make_settings(tmp_path, status_max_age=timedelta(hours=2))

    page = make_client(make_engine(recorder, settings)).get(DIGEST).json()

    assert page["warnings"] == [f"WARNING: {freshness.TEAM_WARNING}"]


def test_the_page_says_why_there_is_no_digest(client: TestClient, sleeper: FakeSleeper) -> None:
    # Sleeper pairs the rival and not you, as for a team that is out.
    sleeper.routes[f"/league/{LEAGUE_ID}/matchups/15"][0]["matchup_id"] = None

    response = client.get(DIGEST)

    assert response.status_code == 200
    page = response.json()
    assert (page["title"], page["about"]) == (None, NOTHING)
    assert (page["warnings"], page["leagues"]) == ([], [])


def test_there_is_only_this_week_s_digest(client: TestClient) -> None:
    """The notification's address names its week, which the service is not asked for."""
    page = client.get(DIGEST, params={"week": 16}).json()

    assert page["week"] == 15


def test_a_refresh_reads_no_more_than_the_pages_the_digest_is_made_of(
    client: TestClient, recorder: FreshRecorder, sleeper: FakeSleeper
) -> None:
    for path in PARTS:
        answered = client.get(path, params={"refresh": "true"})
        assert answered.status_code == 200
    pages = set(sleeper.requests)
    sleeper.requests.clear()

    client.get(DIGEST, params={"refresh": "true"})

    asked = Counter(sleeper.requests)
    more = asked.keys() - pages
    # Each thing once, though the reports share the rosters and the matchups.
    again = [path for path, times in asked.items() if times > 1]
    assert more == set()
    assert again == []
    assert recorder.refreshes == [True] * 5
    # The statistics are read once for every page.
    assert recorder.seasons == [[2025, 2026]]
