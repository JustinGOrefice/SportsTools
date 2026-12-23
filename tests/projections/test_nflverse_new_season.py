"""Loading a season nflverse has no statistics of yet, through the real `nflreadpy`, with only
nflverse's download server stood in for. Nothing here is a real result."""

import json
import sys
from pathlib import Path

import pytest
import requests

from sportstools.projections.models import Dataset
from sportstools.projections.nflverse import NflverseError, dataset_to_json, load_dataset
from sportstools.sleeper.cache import MemoryCache
from tests.new_season import (
    INJURIES,
    LAST,
    PLAYERS,
    ROSTERS,
    SCHEDULE,
    SEASON,
    SNAPS,
    STATS,
    Failure,
    NflverseServer,
    frame,
    injury_row,
    new_season_files,
    schedule_rows,
)

LOADERS = ("load_snap_counts", "load_injuries", "load_rosters_weekly")
NO_NETWORK = requests.exceptions.ConnectionError("Failed to resolve 'github.com'")
UNREADABLE = b"not a parquet file"
NEW_FILES = tuple(name.format(SEASON) for name in (SNAPS, INJURIES, ROSTERS))
KEY = f"nflverse-dataset:4:{LAST},{SEASON}"


@pytest.fixture
def nflverse(monkeypatch: pytest.MonkeyPatch) -> NflverseServer:
    """nflverse before the season's first game, with nflreadpy still on the last season."""
    server = NflverseServer(new_season_files())
    server.install(monkeypatch)
    nflreadpy_season(monkeypatch, LAST)
    return server


def nflreadpy_season(monkeypatch: pytest.MonkeyPatch, season: int) -> None:
    """Set the season nflreadpy takes to be the current one, whatever day the tests run on. It
    refuses to ask for some files of a later one."""
    for name in LOADERS:
        module = sys.modules[f"nflreadpy.{name}"]
        monkeypatch.setattr(module, "get_current_season", lambda: season)


def load(tmp_path: Path, cache: MemoryCache | None = None) -> Dataset:
    return load_dataset([LAST, SEASON], tmp_path / "nflverse", cache or MemoryCache())


@pytest.mark.parametrize("current", [LAST, SEASON])
def test_a_season_with_no_statistics_yet_has_its_schedule_and_the_season_before(
    current: int,
    nflverse: NflverseServer,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    # nflreadpy moves on to the new season on the Thursday after Labor Day. Until then it
    # refuses to ask for its snap counts, injury reports and rosters, and after that the
    # server has none of them.
    nflreadpy_season(monkeypatch, current)

    with caplog.at_level("INFO"):
        dataset = load(tmp_path)

    logs = [log for player_logs in dataset.logs.values() for log in player_logs]
    assert {log.season for log in logs} == {LAST}
    assert len(dataset.logs["101"]) == 14
    # Last season's snap counts and injury reports are kept, though the new season has none.
    assert {log.snap_share for log in logs} == {0.8}
    assert dataset.absences == {(LAST, 15): frozenset({"102"})}
    # The rosters are read for the new season alone, and it has none.
    assert dataset.reserve == {}
    games = [game for game in dataset.schedule.games if game.season == SEASON]
    assert len(games) == 17 * 4
    assert not any(game.played for game in games)
    # Nothing has failed, so nothing is warned about.
    assert [(record.levelname, record.message) for record in caplog.records] == [
        ("INFO", f"nflverse has no {name} for {SEASON} yet")
        for name in ("player statistics", "snap counts", "injury reports", "weekly rosters")
    ]


def test_a_dataset_with_no_statistics_yet_is_kept_like_any_other(
    nflverse: NflverseServer, tmp_path: Path
) -> None:
    cache = MemoryCache()

    dataset = load(tmp_path, cache)
    asked = len(nflverse.asked)
    again = load(tmp_path, cache)

    assert dataset_to_json(again) == json.loads(json.dumps(dataset_to_json(dataset)))
    assert len(nflverse.asked) == asked
    # Last season's file is asked for once, though its statistics are read a second time.
    assert nflverse.asked.count(STATS.format(LAST)) == 1


def test_a_season_whose_schedule_is_not_out_yet_has_no_games_and_no_statistics(
    nflverse: NflverseServer, tmp_path: Path
) -> None:
    # The NFL sets its schedule in May, and Sleeper may move on to the new season before.
    rows = [row for row in schedule_rows() if row["season"] != SEASON]
    nflverse.files[SCHEDULE] = frame(rows)

    dataset = load(tmp_path)

    assert {game.season for game in dataset.schedule.games} == {LAST}
    assert len(dataset.logs["101"]) == 14


@pytest.mark.parametrize(
    ("missing", "failure", "said"),
    [
        # nflreadpy raises the same error for each of these as for a file not out yet.
        (STATS.format(SEASON), NO_NETWORK, "Failed to resolve"),
        (STATS.format(SEASON), requests.exceptions.ReadTimeout("Read timed out"), "Read timed"),
        (STATS.format(SEASON), 500, "500 Server Error"),
        (STATS.format(SEASON), 403, "403 Client Error"),
        # A file that is there and cannot be read is not missing.
        (STATS.format(SEASON), UNREADABLE, "Failed to parse"),
        # A file for a season already played is not one that is still to come.
        (STATS.format(LAST), 404, "404 Client Error"),
        (SCHEDULE, 404, "404 Client Error"),
        (SCHEDULE, NO_NETWORK, "Failed to resolve"),
    ],
)
def test_any_other_failure_before_the_first_game_is_reported_and_not_kept(
    missing: str, failure: Failure, said: str, nflverse: NflverseServer, tmp_path: Path
) -> None:
    nflverse.failures[missing] = failure
    cache = MemoryCache()

    with pytest.raises(NflverseError) as raised:
        load(tmp_path, cache)

    text = str(raised.value)
    assert text.startswith("Could not load the nflverse data: Failed to ")
    assert missing in text
    assert said in text
    assert cache.get(KEY, 60) is None


@pytest.mark.parametrize("home_score", [24, 0])
def test_statistics_missing_once_a_game_has_been_played_are_reported(
    home_score: int, nflverse: NflverseServer, tmp_path: Path
) -> None:
    rows = schedule_rows(played=1)
    [first] = [row for row in rows if row["season"] == SEASON and row["home_score"] is not None]
    # A game the home team did not score in has been played like any other.
    first["home_score"] = home_score
    nflverse.files[SCHEDULE] = frame(rows)
    cache = MemoryCache()

    with pytest.raises(NflverseError, match=f"stats_player_week_{SEASON}.parquet: 404"):
        load(tmp_path, cache)

    assert cache.get(KEY, 60) is None


def test_a_season_alone_with_no_statistics_leaves_nothing_to_project_from(
    nflverse: NflverseServer, tmp_path: Path
) -> None:
    with pytest.raises(NflverseError, match="404 Client Error"):
        load_dataset([SEASON], tmp_path, MemoryCache())


def test_one_season_s_failure_leaves_the_other_s_snap_counts_and_injury_reports(
    nflverse: NflverseServer, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    earlier = LAST - 1
    nflverse.failures[SNAPS.format(LAST)] = 500
    nflverse.failures[INJURIES.format(earlier)] = NO_NETWORK

    dataset = load_dataset([earlier, LAST], tmp_path, MemoryCache())

    shares = {
        season: {log.snap_share for log in dataset.logs["101"] if log.season == season}
        for season in (earlier, LAST)
    }
    assert shares == {earlier: {0.8}, LAST: {None}}
    assert dataset.absences == {(LAST, 15): frozenset({"102"})}
    assert [record.message.split(": Failed to download")[0] for record in caplog.records] == [
        f"Could not load nflverse's snap counts for {LAST}, so they are left out",
        f"Could not load nflverse's injury reports for {earlier}, so they are left out",
    ]


@pytest.mark.parametrize(
    "failures",
    [
        dict(zip(NEW_FILES, (500, 403, NO_NETWORK), strict=True)),
        # A file that is there and cannot be read is not one still to come either: one that is
        # not a table, and one without the columns that are read.
        dict.fromkeys(NEW_FILES, UNREADABLE),
        dict.fromkeys(NEW_FILES, frame([{"season": SEASON}])),
    ],
    ids=["not reached", "unreadable", "no columns"],
)
def test_a_new_season_s_file_that_fails_for_another_reason_is_warned_about(
    failures: dict[str, Failure],
    nflverse: NflverseServer,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    nflreadpy_season(monkeypatch, SEASON)
    nflverse.failures |= failures

    dataset = load(tmp_path)

    assert len(dataset.logs["101"]) == 14
    assert [record.message.split(", so ")[0] for record in caplog.records] == [
        f"Could not load nflverse's {name} for {SEASON}"
        for name in ("snap counts", "injury reports", "weekly rosters")
    ]


def test_the_new_season_s_injury_reports_count_once_they_are_out(
    nflverse: NflverseServer, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Week 1's report comes out before its games.
    nflreadpy_season(monkeypatch, SEASON)
    nflverse.files[INJURIES.format(SEASON)] = frame([injury_row(SEASON, 1, "101")])

    dataset = load(tmp_path)

    assert dataset.absences == {
        (LAST, 15): frozenset({"102"}),
        (SEASON, 1): frozenset({"101"}),
    }


def test_without_the_table_of_players_no_snap_counts_are_used(
    nflverse: NflverseServer, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    nflverse.failures[PLAYERS] = 500

    dataset = load(tmp_path)

    assert {log.snap_share for log in dataset.logs["101"]} == {None}
    [record] = caplog.records
    assert record.message.startswith(
        "Could not load nflverse's table of players, so no snap counts are used: Failed to download"
    )
