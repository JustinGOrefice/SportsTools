"""The Draft page while what its values need cannot be read (#604): it goes on showing the picks
against the values it has, and says from when these are and why. Nothing here is real league
data."""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from sportstools.draft.follow import ALL_OVER, NO_DRAFT, VALUES_RETRY
from sportstools.projections.models import Dataset
from sportstools.projections.nflverse import NflverseError
from tests.api.builders import Recorder, ReviewRecorder, make_client, make_engine, make_settings
from tests.draft.builders import (
    DRAFT_ID,
    draft_json,
    past_seasons,
    pick_json,
    with_draft,
    with_rookie_draft,
)
from tests.fakes import LEAGUE_ID, OTHER_LEAGUE_ID, FakeSleeper
from tests.offseason import (
    FIRST_GAME_2027,
    LEAGUES_2027,
    OFFSEASON,
    PRESEASON,
    RENEWED_ID,
    WEEK_1_2027,
    dynasty_sleeper,
    says,
    season_dataset,
    with_2027,
)
from tests.test_cli_draft_kickoffs import OTHER_DRAFT_ID, each_read, other_draft
from tests.waivers.builders import waiver_sleeper

DRAFT = "/api/draft"
ROSTERS = f"/league/{LEAGUE_ID}/rosters"
OTHER_ROSTERS = f"/league/{OTHER_LEAGUE_ID}/rosters"
PICKS = f"/draft/{DRAFT_ID}/picks"
# When every game of week 15 kicks off.
KICKOFF = datetime(2026, 12, 20, 18, tzinfo=UTC)
LOOK = timedelta(seconds=30)
MINUTE = timedelta(minutes=1)
HOUR = timedelta(hours=1)
WHOLE = "Values for weeks 15 to 17, with 2 teams."
REST = "Values for weeks 16 to 17, with 2 teams."


def still(since: str, why: str = f"Sleeper (Sleeper has nothing at {ROSTERS})") -> str:
    """What the page says of values it could not work out again."""
    return (
        f"The values are still those from {since}: what new ones need could not be read from "
        f"{why}. Trying again every 5 minutes."
    )


class Page:
    """The Draft page over the made-up league, a pick of its first draft made."""

    def __init__(self, client: TestClient, recorder: Recorder) -> None:
        self.client, self.recorder, self.fake = client, recorder, recorder.sleeper
        recorder.now = KICKOFF - 10 * MINUTE
        with_draft(self.fake, pick_json(1, "204", 2))

    def at(self, time: datetime, status: int = 200, **params: Any) -> Any:
        """What the service answers at a time, with what it asks of Sleeper in `requests` and the
        waits between its tries in `sleeps`."""
        self.recorder.now = time
        self.fake.requests.clear()
        self.fake.sleeps.clear()
        response = self.client.get(DRAFT, params=params)
        assert response.status_code == status, response.text
        return response.json()

    def pick(self, number: int, player_id: str, roster_id: int, round_: int = 1) -> None:
        self.fake.routes[PICKS].append(pick_json(number, player_id, roster_id, round_))


@pytest.fixture
def page(client: TestClient, recorder: Recorder) -> Page:
    return Page(client, recorder)


def made(body: Any, league: int = 0) -> str:
    """How many picks are made in a league's one draft."""
    (draft,) = body["leagues"][league]["drafts"]
    return str(draft["status"]).split(", ")[-1]


def lead(body: Any, league: int = 0) -> tuple[str, str]:
    """The weeks the values of a league count, and the last line over its drafts."""
    lines = body["leagues"][league]["lead"]
    return lines[0], lines[-1]


def answers_500(fake: FakeSleeper, *paths: str) -> Callable[[], None]:
    """Have Sleeper answer HTTP 500 on some paths, until what this gives is called."""
    real, broken = fake.handler, set(paths)

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path.removeprefix("/v1")
        if path in broken:
            fake.requests.append(path)
            return httpx.Response(500, text="busy")
        return real(request)

    fake.handler = handler  # type: ignore[method-assign]
    return broken.clear


def test_at_a_kickoff_the_picks_go_on_with_the_values_there_are(page: Page) -> None:
    assert lead(page.at(KICKOFF - 10 * MINUTE))[0] == WHOLE
    rosters = page.fake.routes.pop(ROSTERS)
    page.pick(2, "201", 1)
    note = still("Sun Dec 20, 12:50 PM EST")

    body = page.at(KICKOFF)
    assert (made(body), lead(body)) == ("2 of 6 picks made.", (WHOLE, note))
    assert body["read"] == "Read from Sleeper at Sun Dec 20, 1:00 PM EST."
    assert body["again"] == 30
    assert "Wire Wonder" not in str(body["leagues"][0]["drafts"][0]["best"])

    # The next looks read the picks alone, until the values are tried again.
    page.pick(3, "202", 1, 2)
    for time in (KICKOFF + LOOK, KICKOFF + VALUES_RETRY - LOOK):
        body = page.at(time)
        assert (made(body), lead(body)) == ("3 of 6 picks made.", (WHOLE, note))
        assert page.fake.requests == each_read()
    body = page.at(KICKOFF + VALUES_RETRY)
    assert ROSTERS in page.fake.requests
    assert (made(body), lead(body)) == ("3 of 6 picks made.", (WHOLE, note))

    page.fake.routes[ROSTERS] = rosters
    assert lead(page.at(KICKOFF + 2 * VALUES_RETRY - LOOK)) == (WHOLE, note)
    body = page.at(KICKOFF + 2 * VALUES_RETRY)
    assert (made(body), lead(body)[0]) == ("3 of 6 picks made.", REST)
    assert "still those from" not in str(body)
    # They hold for as long as any others from then on.
    assert "still those from" not in str(page.at(KICKOFF + 2 * VALUES_RETRY + LOOK))
    assert page.fake.requests == each_read()


def test_after_15_minutes_the_picks_go_on_too(page: Page) -> None:
    """With no kickoff near."""
    opened = KICKOFF - timedelta(days=1)
    page.at(opened)
    del page.fake.routes[ROSTERS]
    page.pick(2, "201", 1)

    body = page.at(opened + 15 * MINUTE - LOOK)
    assert (made(body), "still those from" in str(body)) == ("2 of 6 picks made.", False)

    page.pick(3, "202", 1, 2)
    for minutes in (15, 20):
        body = page.at(opened + minutes * MINUTE)
        assert made(body) == "3 of 6 picks made."
        assert lead(body) == (WHOLE, still("Sat Dec 19, 1:00 PM EST"))


class Lost(Recorder):
    """nflverse's statistics are read once, and cannot be when they are due again."""

    def datasets(self, seasons: list[int]) -> Dataset:
        if self.seasons:
            raise NflverseError("Could not load the nflverse data: no network")
        return super().datasets(seasons)


def test_nflverse_s_failed_read_keeps_the_values_too(tmp_path: Path) -> None:
    recorder = Lost(waiver_sleeper())
    page = Page(make_client(make_engine(recorder, make_settings(tmp_path))), recorder)
    for hours in (6, 1):
        assert "still those from" not in str(page.at(KICKOFF - hours * HOUR))
    page.pick(2, "201", 1)

    body = page.at(KICKOFF)

    assert made(body) == "2 of 6 picks made."
    why = "nflverse (Could not load the nflverse data: no network)"
    assert lead(body) == (WHOLE, still("Sun Dec 20, 12:00 PM EST", why))


def test_a_server_error_is_waited_for_once_in_five_minutes(page: Page) -> None:
    """Sleeper is asked four times, half a second, one and two seconds apart."""
    page.at(KICKOFF - 10 * MINUTE)
    mended = answers_500(page.fake, ROSTERS)

    body = page.at(KICKOFF)
    assert lead(body)[1] == still(
        "Sun Dec 20, 12:50 PM EST",
        f"Sleeper (Sleeper did not answer {ROSTERS} after 4 attempts (HTTP 500))",
    )
    assert page.fake.sleeps == [0.5, 1.0, 2.0]
    page.at(KICKOFF + LOOK)
    assert (page.fake.requests, page.fake.sleeps) == (each_read(), [])

    mended()
    assert lead(page.at(KICKOFF + VALUES_RETRY))[0] == REST


def test_while_the_draft_cannot_be_read_either_the_error_stands(page: Page) -> None:
    """The values are not waited for again meanwhile, and the picks show once they can be read."""
    page.at(KICKOFF - 10 * MINUTE)
    mended = answers_500(page.fake, ROSTERS, PICKS)
    page.pick(2, "201", 1)

    assert PICKS in page.at(KICKOFF, 502)["detail"]
    assert PICKS in page.at(KICKOFF + LOOK, 502)["detail"]
    assert page.fake.requests == [f"/draft/{DRAFT_ID}", *[PICKS] * 4]

    mended()
    body = page.at(KICKOFF + 2 * LOOK)
    assert made(body) == "2 of 6 picks made."
    assert lead(body)[1].startswith("The values are still those from Sun Dec 20, 12:50 PM EST: ")
    assert lead(page.at(KICKOFF + VALUES_RETRY))[0] == REST


def test_new_values_show_once_a_draft_that_could_not_be_read_can_be(page: Page) -> None:
    """They are not worked out a second time for it."""
    page.at(KICKOFF - 10 * MINUTE)
    mended = answers_500(page.fake, PICKS)

    assert PICKS in page.at(KICKOFF, 502)["detail"]
    assert ROSTERS in page.fake.requests
    assert page.fake.requests.count(PICKS) == 4

    mended()
    body = page.at(KICKOFF + LOOK)
    assert page.fake.requests == each_read()
    assert lead(body)[0] == REST
    assert "still those from" not in str(body)


def test_with_no_values_yet_the_error_stands(page: Page) -> None:
    rosters = page.fake.routes.pop(ROSTERS)
    for time in (KICKOFF - HOUR, KICKOFF - HOUR + LOOK):
        refused = page.at(time, 502)
        assert refused["detail"] == f"Sleeper has nothing at {ROSTERS}"

    page.fake.routes[ROSTERS] = rosters
    assert lead(page.at(KICKOFF - HOUR + 2 * LOOK))[0] == WHOLE


def test_another_number_of_players_is_listed_from_the_same_values(page: Page) -> None:
    page.at(KICKOFF - 10 * MINUTE)
    del page.fake.routes[ROSTERS]

    body = page.at(KICKOFF, top=1)

    assert body["top"] == len(body["leagues"][0]["drafts"][0]["best"]["rows"]) == 1
    assert lead(body)[1] == still("Sun Dec 20, 12:50 PM EST")
    assert len(page.at(KICKOFF + LOOK)["leagues"][0]["drafts"][0]["best"]["rows"]) == 3


def test_a_refresh_that_fails_shows_the_picks_and_says_so(page: Page) -> None:
    """Before the values are due."""
    opened = KICKOFF - 2 * HOUR
    page.at(opened)
    rosters = page.fake.routes.pop(ROSTERS)
    page.pick(2, "201", 1)
    note = still("Sun Dec 20, 11:00 AM EST")

    body = page.at(opened + MINUTE, refresh=True)
    assert (made(body), lead(body)[1]) == ("2 of 6 picks made.", note)
    assert lead(page.at(opened + MINUTE + LOOK))[1] == note

    # A press tries at once, however long ago the last try was.
    page.fake.routes[ROSTERS] = rosters
    assert "still those from" not in str(page.at(opened + 2 * MINUTE, refresh=True))


def test_a_draft_that_ends_meanwhile_says_nothing_of_its_values(page: Page) -> None:
    page.at(KICKOFF - 10 * MINUTE)
    del page.fake.routes[ROSTERS]
    page.fake.routes[f"/draft/{DRAFT_ID}"]["status"] = "complete"

    body = page.at(KICKOFF)

    assert (body["again"], body["following"]) == (None, ALL_OVER)
    assert "still those from" not in str(body)
    # Nothing is kept once no draft is followed.
    assert page.at(KICKOFF + LOOK, 502)["detail"] == f"Sleeper has nothing at {ROSTERS}"


def test_each_league_with_a_draft_says_it(tmp_path: Path) -> None:
    fake = dynasty_sleeper({"season_type": "regular", "week": 15})
    other_draft(fake, OTHER_LEAGUE_ID)
    recorder = Recorder(fake)
    page = Page(make_client(make_engine(recorder, make_settings(tmp_path))), recorder)
    page.at(KICKOFF - 10 * MINUTE)
    del fake.routes[ROSTERS]
    fake.routes[f"/draft/{OTHER_DRAFT_ID}/picks"].append(pick_json(1, "204", 1))

    body = page.at(KICKOFF)

    assert made(body, 1) == "1 of 6 picks made."
    note = still("Sun Dec 20, 12:50 PM EST")
    assert [lead(body, league)[1] for league in (0, 1)] == [note, note]

    # A league whose draft is over by then has nothing to say of its values.
    fake.routes[f"/draft/{OTHER_DRAFT_ID}"]["status"] = "complete"
    body = page.at(KICKOFF + LOOK)
    assert lead(body)[1] == note
    assert note not in body["leagues"][1]["lead"]


def test_a_page_left_for_a_day_begins_anew(page: Page) -> None:
    """The values it has go on for as long as there is a look at it within a day."""
    opened, day = KICKOFF - 10 * MINUTE, timedelta(days=1)
    page.at(opened)
    rosters = page.fake.routes.pop(ROSTERS)

    for looks in (1, 2):
        body = page.at(opened + looks * (day - MINUTE))
        assert lead(body) == (WHOLE, still("Sun Dec 20, 12:50 PM EST"))
    refused = page.at(opened + 2 * (day - MINUTE) + day, 502)
    assert refused["detail"] == f"Sleeper has nothing at {ROSTERS}"

    page.fake.routes[ROSTERS] = rosters
    assert "still those from" not in str(page.at(opened + 4 * day))


def test_nothing_is_kept_of_a_season_that_is_over(page: Page) -> None:
    page.at(KICKOFF - 10 * MINUTE)
    page.fake.routes[LEAGUES_2027] = []
    state = page.fake.routes["/state/nfl"].copy()
    says(page.fake, OFFSEASON)
    assert "The 2026 regular season is over" in page.at(KICKOFF, 404)["detail"]

    page.fake.routes["/state/nfl"] = state
    del page.fake.routes[ROSTERS]
    assert page.at(KICKOFF + LOOK, 502)["detail"] == f"Sleeper has nothing at {ROSTERS}"


def test_a_forecast_holds_past_the_season_s_first_kickoff(tmp_path: Path) -> None:
    """Until the league's own values can be worked out."""
    fake = dynasty_sleeper(PRESEASON)
    with_rookie_draft(fake)
    recorder = ReviewRecorder(fake, with_2027(season_dataset()))
    engine = make_engine(recorder, make_settings(tmp_path), past=past_seasons)
    page = Page(make_client(engine), recorder)
    forecast = lead(page.at(FIRST_GAME_2027 - 10 * MINUTE))[0]
    assert forecast.startswith("Forecast for 2027, weeks 1 to 17, ")
    path = f"/league/{RENEWED_ID}/rosters"
    rosters = fake.routes.pop(path)
    says(fake, WEEK_1_2027)

    assert lead(page.at(FIRST_GAME_2027)) == (
        forecast,
        still("Sun Sep 12, 1:50 PM EDT", f"Sleeper (Sleeper has nothing at {path})"),
    )

    fake.routes[path] = rosters
    assert lead(page.at(FIRST_GAME_2027 + VALUES_RETRY))[0].startswith("Values for ")


@pytest.mark.parametrize("opened_before", [True, False])
def test_a_league_with_no_draft_does_without_its_rosters(page: Page, opened_before: bool) -> None:
    """The values of the others are worked out as ever."""
    page.fake.routes[f"/league/{OTHER_LEAGUE_ID}/drafts"] = [draft_json(status="complete")]
    if opened_before:
        page.at(KICKOFF - 10 * MINUTE)
    del page.fake.routes[OTHER_ROSTERS]

    body = page.at(KICKOFF)

    assert lead(body)[0] == REST
    assert "still those from" not in str(body)
    _, other = body["leagues"]
    assert (other["league"]["name"], other["league"]["team_name"]) == ("Commissioner Only", None)
    assert (other["reason"], other["drafts"], other["unordered"]) == (NO_DRAFT, [], [])
    page.at(KICKOFF + LOOK)
    assert page.fake.requests == each_read()


def test_an_auction_is_named_without_the_league_s_rosters(page: Page) -> None:
    page.fake.routes[f"/league/{OTHER_LEAGUE_ID}/drafts"] = [draft_json(type="auction")]
    del page.fake.routes[OTHER_ROSTERS]

    _, other = page.at(KICKOFF - HOUR)["leagues"]

    assert other["reason"] is None
    assert other["unordered"] == [
        "Not followed: the 2026 auction draft, whose picks go in no set order."
    ]


def test_between_seasons_a_league_with_no_draft_does_without_its_rosters(tmp_path: Path) -> None:
    fake = dynasty_sleeper(OFFSEASON)
    with_rookie_draft(fake)
    recorder = ReviewRecorder(fake, season_dataset())
    engine = make_engine(recorder, make_settings(tmp_path), past=past_seasons)
    page = Page(make_client(engine), recorder)
    fake.routes[f"/league/{OTHER_LEAGUE_ID}/drafts"] = []
    del fake.routes[OTHER_ROSTERS]

    dynasty, redraft = page.at(FIRST_GAME_2027 - timedelta(days=120))["leagues"]

    assert len(dynasty["drafts"]) == 1
    assert (redraft["league"]["team_name"], redraft["reason"]) == (None, NO_DRAFT)


def test_a_league_with_a_draft_still_needs_its_rosters(page: Page) -> None:
    """Without them nobody could be valued."""
    other_draft(page.fake, OTHER_LEAGUE_ID)
    del page.fake.routes[OTHER_ROSTERS]

    assert page.at(KICKOFF - HOUR, 502)["detail"] == f"Sleeper has nothing at {OTHER_ROSTERS}"
