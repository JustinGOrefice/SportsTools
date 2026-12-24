"""Every page of the web app in week 1 of a season nflverse has no statistics of yet: what
the service answers, before the first game and the morning after it.

The engine loads its data as it does for the owner, through the real `nflreadpy`, with only
Sleeper and nflverse's download server stood in for. Nothing here is real league data.
"""

from collections.abc import Callable
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
import requests
from fastapi.testclient import TestClient

from sportstools.api import engine as engine_module
from sportstools.api.engine import Engine
from sportstools.backtest.command import standard_rules
from sportstools.projections.baseline import Baseline
from sportstools.projections.line_source import LineFilled, underlying
from sportstools.projections.lines import RECEIVING_YARDS
from sportstools.projections.nflverse import DUE_MAX_AGE
from tests.api.builders import FROM_APP, Recorder, leagues_from, make_client, make_settings
from tests.fakes import LEAGUE_ID
from tests.new_season import (
    FRIDAY,
    LAST,
    LINES_NOTE,
    NOTE,
    ROOKIE,
    ROOKIE_LINES,
    SCHEDULE,
    SEASON,
    STATS,
    NflverseServer,
    frame,
    keep_rookie_lines,
    new_season_files,
    new_season_sleeper,
    opener_stats,
    opening_night_rows,
    opening_night_sleeper,
    schedule_rows,
)
from tests.projections.line_records import READ, over_under, priced, read, record, write
from tests.projections.line_records import game as line_game

LEAGUE = f"/api/leagues/{LEAGUE_ID}"
GAIN = "Projected points: 55.2 now, 65.3 with these changes (+10.1)."
# Each weekly page, and the part of its answer that says it answered. The figures are the
# baseline's, from last season's games.
WEEKLY: dict[str, tuple[Callable[[Any], object], object]] = {
    "/api/overview": (lambda page: page["teams"][0]["summary"], GAIN),
    "/api/alerts": (lambda page: page["heading"], "Lineup alerts for week 1 of 2027: 1 to look at"),
    "/api/exposure": (
        lambda page: [item["text"] for item in page["sections"][0]["items"]],
        [f"{game}, Sun Sep 12, 1:00 PM EDT" for game in ("DAL at KC", "BUF at MIA", "GB at DET")],
    ),
    f"{LEAGUE}/lineup": (lambda page: page["lineup"]["summary"], GAIN),
    f"{LEAGUE}/waivers": (
        lambda page: page["waivers"]["no_move"],
        "No move this week: nobody available clearly beats your bench.",
    ),
    f"{LEAGUE}/matchup": (
        lambda page: page["matchup"]["headline"][0],
        "Chance to win: >99% with your lineup as set, >99% with the start/sit changes.",
    ),
    f"{LEAGUE}/trade?give=102&get=201": (
        lambda page: page["trade"]["verdict"],
        "Worth making: it clearly adds points to your lineups.",
    ),
    f"{LEAGUE}/values": (
        lambda page: page["values"]["yours"]["rows"][0],
        ["Quinn Backer (QB, KC)", "269.9", "+269.9", "15 wk"],
    ),
    f"{LEAGUE}/playoffs": (
        lambda page: page["playoffs"]["headline"],
        ["Chance to win the title: >99%. Chance to reach the final: >99%."],
    ),
}
REVIEWS = ["/api/review", "/api/review/draft", "/api/review/trades", "/api/review/waivers"]
# The one page whose figures are not projections, so says nothing of what those rest on.
ALERTS = "/api/alerts"
# What each page answers once the season's first game is over, where it is not the same.
AFTER_THE_OPENER = {
    "/api/exposure": [f"{game}, Sun Sep 12, 1:00 PM EDT" for game in ("BUF at MIA", "GB at DET")],
}


@pytest.fixture
def nflverse(monkeypatch: pytest.MonkeyPatch) -> NflverseServer:
    server = NflverseServer(new_season_files())
    server.install(monkeypatch)
    return server


@pytest.fixture
def recorder() -> Recorder:
    """The league in week 1 of the new season, with none of the user's before last season."""
    recorder = Recorder(leagues_from(new_season_sleeper(), LAST))
    recorder.now = recorder.fetched = FRIDAY
    return recorder


@pytest.fixture
def client(recorder: Recorder, nflverse: NflverseServer, tmp_path: Path) -> TestClient:
    """The service with its own loader of nflverse's data, where other tests hand it some."""
    settings = make_settings(tmp_path)
    return make_client(Engine(settings, clients=recorder.clients, clock=recorder.clock))


@pytest.mark.parametrize("path", WEEKLY)
def test_each_weekly_page_answers_from_last_season_s_games(path: str, client: TestClient) -> None:
    part, expected = WEEKLY[path]

    response = client.get(path)

    assert response.status_code == 200
    page = response.json()
    assert (page["season"], page["week"]) == (SEASON, 1)
    assert part(page) == expected
    assert page["notes"].count(NOTE) == (0 if path == ALERTS else 1)


@pytest.mark.parametrize("path", WEEKLY)
def test_with_no_record_of_week_one_s_lines_each_page_is_the_same(
    path: str, recorder: Recorder, nflverse: NflverseServer, tmp_path: Path
) -> None:
    # The projections are read through what fills week 1 from the record of its lines in
    # the data directory, which holds none.
    settings = make_settings(tmp_path, data_dir=tmp_path / "data")
    engine = Engine(settings, clients=recorder.clients, clock=recorder.clock)
    part, expected = WEEKLY[path]

    page = make_client(engine).get(path).json()

    assert part(page) == expected
    assert page["notes"].count(NOTE) == (0 if path == ALERTS else 1)
    source = engine._projector(SEASON).source
    assert isinstance(source, LineFilled)
    assert isinstance(underlying(source), Baseline)


@pytest.mark.usefixtures("nflverse")
def test_a_record_of_week_one_s_lines_kept_after_the_projections_were_built_is_read(
    recorder: Recorder, tmp_path: Path
) -> None:
    settings = make_settings(tmp_path, data_dir=tmp_path / "data")
    engine = Engine(settings, clients=recorder.clients, clock=recorder.clock)
    source = engine._projector(SEASON).source
    assert isinstance(source, LineFilled)
    assert source.conversions(SEASON).read_at == ()

    yards = over_under("Made Up Name", 50.5)
    kept = record(line_game("KC", "DAL", read(priced("fanduel", RECEIVING_YARDS, yards))))
    write(tmp_path / "data", kept, season=SEASON)

    assert engine._projector(SEASON).source is source
    assert source.conversions(SEASON).read_at == (READ,)
    assert source.conversions(SEASON).games == {frozenset({"KC", "DAL"})}


def no_odds(_: object) -> Any:
    """An odds provider no page may call: the lines are read from the record alone."""
    raise AssertionError("A page asked the odds provider.")


@pytest.mark.parametrize("path", WEEKLY)
def test_a_record_of_week_one_s_lines_is_noted_on_every_page_with_no_odds_call(
    path: str, recorder: Recorder, nflverse: NflverseServer, tmp_path: Path
) -> None:
    keep_rookie_lines(tmp_path / "data")
    settings = make_settings(tmp_path, data_dir=tmp_path / "data")
    engine = Engine(settings, clients=recorder.clients, clock=recorder.clock, odds=no_odds)

    response = make_client(engine).get(path)

    assert response.status_code == 200
    notes = response.json()["notes"]
    assert notes.count(LINES_NOTE) == (0 if path == ALERTS else 1)
    assert NOTE not in notes
    lines = [note for note in notes if note.startswith("In week 1, a player the projections")]
    assert len(lines) == (0 if path == ALERTS else 1)


@pytest.mark.usefixtures("nflverse")
def test_a_player_projected_from_betting_lines_carries_the_engine_s_label(
    recorder: Recorder, tmp_path: Path
) -> None:
    keep_rookie_lines(tmp_path / "data")
    settings = make_settings(tmp_path, data_dir=tmp_path / "data")
    client = make_client(Engine(settings, clients=recorder.clients, clock=recorder.clock))

    lineup = client.get(f"{LEAGUE}/lineup").json()["lineup"]
    matchup = client.get(f"{LEAGUE}/matchup").json()["matchup"]

    players = [call["player"] for call in lineup["calls"] if call["player"]]
    players += [call["player"] for call in lineup["bench"]]
    basis = {player["player_id"]: player["basis"] for player in players}
    assert basis.pop(ROOKIE) == "From betting lines, not checked on past seasons"
    assert set(basis.values()) == {None}
    [rookie] = [
        call for call in lineup["calls"] if call["player"] and call["player"]["player_id"] == ROOKIE
    ]
    assert any(reason.startswith(ROOKIE_LINES) for reason in rookie["reasons"])
    # He starts only in the lineup with the changes, which the cautions name him in.
    assert any("Rookie Runner (RB, DET)" in caution for caution in matchup["cautions"])


@pytest.mark.usefixtures("nflverse")
def test_without_a_data_directory_the_projections_are_the_source_s_alone(
    recorder: Recorder, tmp_path: Path
) -> None:
    engine = Engine(make_settings(tmp_path), clients=recorder.clients, clock=recorder.clock)

    assert isinstance(engine._projector(SEASON).source, Baseline)


@pytest.fixture
def opening_night(recorder: Recorder, nflverse: NflverseServer) -> None:
    """The morning after the season's first game, whose statistics are not out."""
    recorder.sleeper = leagues_from(opening_night_sleeper(), LAST)
    nflverse.files[SCHEDULE] = frame(opening_night_rows())


@pytest.mark.usefixtures("opening_night")
@pytest.mark.parametrize("path", WEEKLY)
def test_each_weekly_page_still_answers_after_the_first_game(path: str, client: TestClient) -> None:
    part, expected = WEEKLY[path]

    response = client.get(path)

    assert response.status_code == 200
    page = response.json()
    assert part(page) == AFTER_THE_OPENER.get(path, expected)
    assert page["notes"].count(NOTE) == (0 if path == ALERTS else 1)


@pytest.mark.usefixtures("opening_night")
def test_a_player_who_has_played_counts_at_his_points_in_sleeper(client: TestClient) -> None:
    page = client.get(f"{LEAGUE}/matchup").json()

    starters = page["matchup"]["mine"]["starters"]
    assert [(starter["points"], starter["label"]) for starter in starters[:2]] == [
        (31.5, "scored"),
        (6.4, "scored"),
    ]


@pytest.mark.usefixtures("opening_night")
def test_the_season_s_statistics_are_read_within_minutes_of_coming_out(
    recorder: Recorder, nflverse: NflverseServer, client: TestClient
) -> None:
    def notes() -> list[str]:
        found: list[str] = client.get("/api/overview").json()["notes"]
        return found

    first = notes()
    asked = len(nflverse.asked)
    nflverse.files[STATS.format(SEASON)] = frame(opener_stats())
    recorder.now += timedelta(seconds=DUE_MAX_AGE - 1)
    # Pages opened one after another do not build the projections again for each.
    second = notes()
    assert len(nflverse.asked) == asked
    recorder.now += timedelta(seconds=1)
    third = notes()

    assert [first, second, third] == [[NOTE], [NOTE], []]


@pytest.mark.parametrize("path", REVIEWS)
def test_a_review_waits_for_the_statistics_of_a_finished_week(
    path: str, nflverse: NflverseServer, client: TestClient
) -> None:
    nflverse.files[SCHEDULE] = frame(opening_night_rows(played=4))

    page = client.get(path).json()

    assert page["message"] == "No statistics of 2027 are out yet, so there is nothing to review."


@pytest.mark.parametrize("path", REVIEWS)
def test_a_review_opens_on_the_new_season_and_offers_the_one_before(
    path: str, client: TestClient
) -> None:
    page = client.get(path).json()

    assert (page["season"], page["seasons"]) == (SEASON, [SEASON, LAST])
    assert page["message"] == "No week of 2027 is finished yet, so there is nothing to review."


def test_before_the_nfl_sets_its_schedule_a_review_still_opens(
    nflverse: NflverseServer, client: TestClient
) -> None:
    # Sleeper may move on to the new season months before the NFL sets its schedule.
    rows = [row for row in schedule_rows() if row["season"] != SEASON]
    nflverse.files[SCHEDULE] = frame(rows)

    for path in REVIEWS:
        page = client.get(path).json()
        assert page["message"].startswith("No week of 2027 is finished yet")
    weekly = client.get("/api/overview")
    assert weekly.status_code == 404
    assert weekly.json() == {
        "detail": "The schedule has no regular-season games in week 1 of 2027."
    }


def test_the_backtest_page_replays_the_season_before(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The made-up league has enough players for leagues of two teams.
    monkeypatch.setattr(engine_module, "standard_rules", lambda: standard_rules(teams=2))

    response = client.post("/api/backtest/run", headers=FROM_APP)

    assert response.status_code == 200
    assert "17 finished weeks replayed" in response.text


@pytest.mark.parametrize("path", [*WEEKLY, *REVIEWS])
@pytest.mark.parametrize(
    ("failure", "played", "said"),
    [
        (requests.exceptions.ConnectionError("no network"), 0, "no network"),
        # The same once the first game is over: only a missing file is one still to come.
        (requests.exceptions.ConnectionError("no network"), 1, "no network"),
        # A game of week 2 has been played, so the statistics are not still to come.
        (404, 5, "404 Client Error"),
    ],
    ids=["no network", "no network after a game", "week 2 played"],
)
def test_any_other_failure_is_a_bad_gateway(  # noqa: PLR0913, PLR0917 - the fixtures and the cases' parts
    failure: int | Exception,
    played: int,
    said: str,
    path: str,
    nflverse: NflverseServer,
    client: TestClient,
) -> None:
    nflverse.failures[STATS.format(SEASON)] = failure
    nflverse.files[SCHEDULE] = frame(schedule_rows(played))

    response = client.get(path)

    assert response.status_code == 502
    detail = response.json()["detail"]
    assert detail.startswith("Could not load the nflverse data: Failed to download ")
    assert said in detail
