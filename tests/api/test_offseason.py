"""The Values and Trade tabs of a dynasty league between seasons, and the page that lists the
leagues. Nothing here is real league data, and nothing calls an outside service."""

from collections.abc import Mapping
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from sportstools import cli
from sportstools.cli import main
from sportstools.places import WEB_APP
from sportstools.projections.models import Dataset
from sportstools.projections.nflverse import ATTRIBUTION
from sportstools.values.report import PICKS_NOTE, UNSIGNED_NOTE, ended_note, estimates_note
from sportstools.values.worth import Ended
from sportstools.waivers.report import NO_BID
from tests.api.builders import ReviewRecorder, make_client, make_engine, make_settings
from tests.fakes import LEAGUE_ID, OTHER_LEAGUE_ID
from tests.offseason import (
    DYNASTY,
    FIRST_GAME,
    FIRST_GAME_2027,
    LEAGUES_2026,
    LEAGUES_2027,
    OFFSEASON,
    POSTSEASON,
    PRESEASON,
    REDRAFT,
    RENEWED_ID,
    WEEK_1_2027,
    WEEK_18,
    dynasty_sleeper,
    let_go,
    renew,
    season_dataset,
    with_2027,
)

# Rush Carrier, the owner's running back, for Wire Wonder, the rival's receiver.
RUSH_FOR_WIRE = {"give": "102", "get": "201"}

KEPT_LINE = (
    "With no week of 2026 left, a dynasty league's values and trades count the seasons from "
    "2027 on:"
)
OVER = "The 2026 regular season is over, so there is no week left to look at."
REDRAFT_OVER = (
    "This league's season is over: its playoffs ended in week 16. Only a dynasty league counts "
    "the seasons after it."
)


def values_path(league_id: str = LEAGUE_ID) -> str:
    return f"/api/leagues/{league_id}/values"


def trade_path(league_id: str = LEAGUE_ID) -> str:
    return f"/api/leagues/{league_id}/trade"


def quinn(body: Any) -> list[str]:
    """Quinn Backer's row among the owner's players."""
    (row,) = [row for row in body["values"]["yours"]["rows"] if row[0].startswith("Quinn")]
    return row


class Service:
    """The service over the made-up leagues at one point of the calendar."""

    def __init__(
        self, tmp_path: Path, calendar: Mapping[str, Any], dataset: Dataset | None = None
    ) -> None:
        self.tmp_path = tmp_path
        self.sleeper = dynasty_sleeper(calendar)
        self.recorder = ReviewRecorder(self.sleeper, dataset or season_dataset())
        self.recorder.now = FIRST_GAME + timedelta(weeks=18)
        self.client: TestClient = make_client(make_engine(self.recorder, make_settings(tmp_path)))

    def get(self, path: str, status: int = 200, **params: Any) -> Any:
        response = self.client.get(path, params=params)
        assert response.status_code == status, response.text
        return response.json()


@pytest.fixture
def january(tmp_path: Path) -> Service:
    return Service(tmp_path, POSTSEASON)


@pytest.fixture
def march(tmp_path: Path) -> Service:
    """Sleeper's leagues are 2027's, and the dynasty league has been renewed."""
    found = Service(tmp_path, OFFSEASON)
    renew(found.sleeper)
    return found


@pytest.fixture
def summer(tmp_path: Path) -> Service:
    """2027's schedule is out, and no league has been renewed yet."""
    found = Service(tmp_path, PRESEASON, with_2027(season_dataset()))
    found.recorder.now = FIRST_GAME_2027 - timedelta(days=60)
    return found


def test_after_the_season_the_values_tab_counts_the_seasons_to_come(january: Service) -> None:
    body = january.get(values_path(), top=3)

    assert (body["season"], body["week"], body["weeks"]) == (2026, None, [])
    assert (body["current_week"], body["skipped"], body["top"]) == (None, None, 3)
    values = body["values"]
    assert values["lead"][0] == (
        "Values for the seasons from 2027 on, with 2 teams. This league's 2026 season is over, "
        "so nothing of it counts."
    )
    figures = ["Per game", "Seasons", "Later"]
    assert values["yours"]["header"] == ["Player", *figures]
    assert values["yours"]["rows"][0] == ["Quinn Backer (QB, KC)", "18.2", "9.1", "+1171.3"]
    assert values["best"] == {
        "header": ["", "Player", *figures, "Roster"],
        "rows": [
            ["1", "Quinn Backer (QB, KC)", "18.2", "9.1", "+1171.3", "yours"],
            ["2", "Sam Signal (QB, BUF)", "15.0", "9.1", "+963.2", "yours"],
            ["3", "Sore Catcher (WR, BUF) [Out]", "23.0", "8.3", "+911.8", "free agent"],
        ],
    }
    assert body["notes"][1:3] == [ended_note(Ended(2026, 18), None), PICKS_NOTE]
    assert body["notes"][-1] == ATTRIBUTION
    # The season's own statistics are read, not the next one's.
    assert january.recorder.seasons == [[2025, 2026]]


def test_the_tabs_say_what_the_commands_say(
    january: Service, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(cli, "current_time", january.recorder.clock)

    def printed(*argv: str) -> list[str]:
        code = main(
            [*argv, "--league", "Everlasting"],
            settings=make_settings(january.tmp_path / "cli"),
            client=january.sleeper.client(),
            dataset=season_dataset(),
        )
        assert code == 0
        return [line.strip().removeprefix("- ") for line in capsys.readouterr().out.splitlines()]

    values = january.get(values_path(), top=2)
    trade = january.get(trade_path(), **RUSH_FOR_WIRE)

    lines = printed("values", "--top", "2")
    assert values["values"]["lead"] == lines[1:3]
    # The page names the backtest's own page in the note before the credit.
    assert values["notes"][:-2] == lines[-5:-2]
    lines = printed("trade", "--give", "102", "--get", "201")
    shown = trade["trade"]
    assert [*shown["lead"], shown["verdict"]] == lines[1:5]
    assert [shown["yours"]["heading"], shown["theirs"]["heading"]] == lines[6:8]
    assert shown["values_lines"] == [lines[12]]


def test_the_trade_tab_says_which_seasons_count_before_a_trade_is_named(january: Service) -> None:
    body = january.get(trade_path())

    assert (body["season"], body["week"], body["weeks"]) == (2026, None, [])
    assert body["current_week"] is None
    assert body["counted"] == (
        "This league's 2026 season is over, so a trade counts the seasons from 2027 on. Draft "
        "picks have no value here yet."
    )
    assert len(body["yours"]) == 9
    assert [team["name"] for team in body["teams"]] == ["Rival Manager"]
    assert (body["trade"], body["refused"]) == (None, None)


def test_the_trade_tab_shows_a_trade_after_the_season(january: Service) -> None:
    trade = january.get(trade_path(), **RUSH_FOR_WIRE)["trade"]

    assert trade["verdict"] == (
        "Worth making: it adds at least 17 points over the seasons from 2027 on."
    )
    assert trade["yours"] == {"heading": "For you: +508.3 points.", "lines": []}
    assert trade["values"] == {
        "header": ["", "Player", "Later"],
        "rows": [
            ["Give", "Rush Carrier (RB, DAL)", "+159.9"],
            ["Get", "Wire Wonder (WR, DET)", "+668.2"],
        ],
    }


@pytest.mark.parametrize("page", ["lineup", "waivers", "matchup", "playoffs"])
def test_the_other_tabs_of_a_dynasty_league_say_the_season_is_over(
    january: Service, page: str
) -> None:
    body = january.get(f"/api/leagues/{LEAGUE_ID}/{page}", 404)

    assert body["detail"] == OVER
    # Only the page that lists the leagues links to the ones that go on.
    assert set(body) == {"detail", "review"}


@pytest.mark.parametrize("path", [values_path(OTHER_LEAGUE_ID), trade_path(OTHER_LEAGUE_ID)])
def test_a_league_of_one_season_says_the_season_is_over(january: Service, path: str) -> None:
    body = january.get(path, 404)

    assert body["detail"] == OVER
    assert set(body) == {"detail", "review"}


@pytest.mark.parametrize("path", [values_path(), trade_path()])
def test_a_week_of_the_season_over_is_not_looked_at(january: Service, path: str) -> None:
    body = january.get(path, 404, week=18)

    assert body["detail"] == OVER


def test_the_leagues_page_links_to_the_leagues_that_go_on(january: Service) -> None:
    body = january.get("/api/overview", 404)

    assert body["detail"] == OVER
    assert body["review"]["season"] == 2026
    assert body["kept"] == {
        "text": KEPT_LINE,
        "leagues": [{"league_id": LEAGUE_ID, "name": DYNASTY}],
    }


def test_the_leagues_page_links_to_none_where_none_goes_on(january: Service) -> None:
    january.sleeper.routes[LEAGUES_2026][0]["settings"]["type"] = 0

    body = january.get("/api/overview", 404)

    assert "kept" not in body


def test_in_week_18_the_week_is_there_and_the_leagues_have_ended(tmp_path: Path) -> None:
    service = Service(tmp_path, WEEK_18, season_dataset(17))
    service.recorder.now = FIRST_GAME + timedelta(weeks=17, days=-3)

    dynasty = service.get(values_path())
    redraft = service.get(values_path(OTHER_LEAGUE_ID))
    trade = service.get(trade_path(OTHER_LEAGUE_ID), **RUSH_FOR_WIRE)
    offer = service.get(trade_path())

    assert (dynasty["week"], dynasty["weeks"], dynasty["current_week"]) == (18, [18], 18)
    assert "Values for the seasons from 2027 on" in dynasty["values"]["lead"][0]
    assert offer["counted"] is not None
    # The league of one season has nothing left to count, and says so where it said it had
    # no projection.
    assert (redraft["week"], redraft["values"], redraft["notes"]) == (18, None, [])
    assert redraft["skipped"] == REDRAFT_OVER
    assert (trade["trade"], trade["teams"], trade["counted"]) == (None, [], None)
    assert trade["refused"] == REDRAFT_OVER


def test_in_week_18_the_waivers_tab_shows_stashes_or_says_the_season_is_over(
    tmp_path: Path,
) -> None:
    service = Service(tmp_path, WEEK_18, season_dataset(17))
    service.recorder.now = FIRST_GAME + timedelta(weeks=17, days=-3)

    dynasty = service.get(f"/api/leagues/{LEAGUE_ID}/waivers")
    redraft = service.get(f"/api/leagues/{OTHER_LEAGUE_ID}/waivers")

    assert (dynasty["week"], dynasty["waivers"]["heading"]) == (18, "Stashes for later seasons")
    assert dynasty["waivers"]["intro"].startswith(
        "This league's season is over: its playoffs ended in week 17. A move now counts only"
    )
    first = dynasty["waivers"]["targets"][0]
    assert first["verdict"] == "stash for later seasons, +911.8 after this season"
    assert (first["stash"], first["gain"], first["trending"]) == (True, 0.0, False)
    assert NO_BID in dynasty["waivers"]["keeper_note"]
    assert dynasty["notes"] == [estimates_note(WEB_APP), ATTRIBUTION]
    assert redraft["waivers"] == {
        "heading": "Waiver targets",
        "intro": redraft["waivers"]["intro"],
        "targets": [],
        "no_move": REDRAFT_OVER,
        "keeper_note": None,
        "watched": [],
    }
    assert redraft["notes"] == [ATTRIBUTION]


def test_nothing_moves_from_week_18_to_the_renewed_league(tmp_path: Path, march: Service) -> None:
    week_18 = Service(tmp_path / "before", WEEK_18, season_dataset(17))

    before, after = week_18.get(values_path()), march.get(values_path(RENEWED_ID))

    assert after["values"] == before["values"]
    assert after["notes"] == before["notes"]
    assert after["league"]["league_id"] == RENEWED_ID


def test_an_old_address_follows_the_league_to_its_new_one(march: Service) -> None:
    """A page of 2026's league is still open, or bookmarked."""
    let_go(march.sleeper, "201")

    values = march.get(values_path())
    trade = march.get(trade_path(), **RUSH_FOR_WIRE)

    for body in (values, trade):
        assert (body["league"]["league_id"], body["season"], body["week"]) == (
            RENEWED_ID,
            2027,
            None,
        )
    assert UNSIGNED_NOTE in values["notes"]
    assert trade["trade"]["lead"][-1] == "You get Wire Wonder (WR) [Unsigned]."
    assert UNSIGNED_NOTE in trade["notes"]
    kept = march.get("/api/overview", 404)["kept"]
    assert kept["leagues"] == [{"league_id": RENEWED_ID, "name": DYNASTY}]


def test_once_the_schedule_is_out_a_league_not_renewed_goes_on(summer: Service) -> None:
    refused = summer.get("/api/overview", 404)
    values = summer.get(values_path())

    assert refused["detail"] == (
        "The 2026 season is over, and Test Manager has no NFL leagues in 2027 yet."
    )
    assert refused["kept"]["leagues"] == [{"league_id": LEAGUE_ID, "name": DYNASTY}]
    assert (values["week"], values["season"]) == (None, 2026)
    assert "Values for the seasons from 2027 on" in values["values"]["lead"][0]


def test_once_the_schedule_is_out_a_renewed_league_counts_from_week_1(summer: Service) -> None:
    renew(summer.sleeper, redraft=True)
    let_go(summer.sleeper, "201")

    body = summer.get(values_path(RENEWED_ID))
    # A page of 2026's league, still open or bookmarked.
    old = summer.get(values_path())
    offer = summer.get(trade_path())
    overview = summer.get("/api/overview")

    assert old == body
    assert body["league"]["league_id"] == RENEWED_ID
    assert (body["season"], body["week"], body["current_week"]) == (2027, 1, 1)
    assert body["weeks"] == list(range(1, 19))
    assert "Values for weeks 1 to 17 and the seasons" in body["values"]["lead"][0]
    assert UNSIGNED_NOTE in body["notes"]
    # Everyone is a year older than in the values after 2026, which said 9.1 seasons.
    passer = dict(zip(body["values"]["yours"]["header"], quinn(body), strict=True))
    assert (passer["Plays"], passer["Seasons"]) == ("17 wk", "8.9")
    assert (offer["counted"], overview["kept"]) == (None, None)


def test_once_week_1_begins_the_tabs_say_who_has_no_nfl_team(tmp_path: Path) -> None:
    service = Service(tmp_path, WEEK_1_2027, with_2027(season_dataset()))
    service.recorder.now = FIRST_GAME_2027 - timedelta(days=2)
    renew(service.sleeper)
    for player_id in ("106", "201"):
        let_go(service.sleeper, player_id)

    values = service.get(values_path(RENEWED_ID))
    trade = service.get(trade_path(RENEWED_ID), give="106", get="201")["trade"]
    lineup = service.get(f"/api/leagues/{RENEWED_ID}/lineup")

    # The other one is not on Sleeper's list, so nothing is known of his team.
    assert values["values"]["unvalued"] == (
        "Not valued: 2 with no NFL team, no projection or no slot to start in."
    )
    assert trade["values_lines"][-1] == (
        "Not valued: Tad Ender (TE) and Wire Wonder (WR), with no NFL team."
    )
    assert "He has no NFL team." in str(lineup)


def test_the_leagues_page_shows_both_when_only_some_are_renewed(summer: Service) -> None:
    renew(summer.sleeper, redraft=True)
    summer.sleeper.routes[LEAGUES_2027].pop(0)

    body = summer.get("/api/overview")

    assert [team["league"]["name"] for team in body["teams"]] == [REDRAFT]
    assert body["kept"] == {
        "text": KEPT_LINE,
        "leagues": [{"league_id": LEAGUE_ID, "name": DYNASTY}],
    }


def test_a_league_that_is_nobody_s_is_not_found(january: Service, summer: Service) -> None:
    renew(summer.sleeper)

    over, ahead = january.get(values_path("1"), 404), summer.get(values_path("1"), 404)

    assert over["detail"] == OVER
    assert "no league with that id in 2027" in ahead["detail"]
