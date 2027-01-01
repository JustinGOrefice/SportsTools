"""Loading a season nflverse has no statistics of yet, through the real `nflreadpy`, with only
nflverse's download server stood in for. Nothing here is a real result."""

import json
from pathlib import Path
from typing import Any

import nflreadpy
import pytest
import requests

from sportstools.projections.models import Dataset
from sportstools.projections.nflverse import (
    DATASET_MAX_AGE,
    DUE_MAX_AGE,
    NflverseError,
    dataset_max_age,
    dataset_to_json,
    load_dataset,
)
from sportstools.projections.outlook import Projector
from sportstools.sleeper.cache import MemoryCache
from tests.new_season import (
    INJURIES,
    LAST,
    NOTE,
    PLAYERS,
    ROSTERS,
    SCHEDULE,
    SEASON,
    SNAPS,
    STATS,
    TEAM_STATS,
    Failure,
    NflverseServer,
    frame,
    injury_row,
    new_season_files,
    nflreadpy_season,
    opener_stats,
    opening_night_rows,
    schedule_rows,
    team_rows,
)

NO_NETWORK = requests.exceptions.ConnectionError("Failed to resolve 'github.com'")
UNREADABLE = b"not a parquet file"
NEW_FILES = tuple(name.format(SEASON) for name in (SNAPS, INJURIES, ROSTERS))
KEY = f"nflverse-dataset:8:{LAST},{SEASON}"
# What is said, to the log alone, of a season with nothing to read yet.
NONE_YET = [
    ("INFO", f"nflverse has no {name} for {SEASON} yet")
    for name in ("player statistics", "snap counts", "injury reports", "weekly rosters")
]


@pytest.fixture
def nflverse(monkeypatch: pytest.MonkeyPatch) -> NflverseServer:
    """nflverse before the season's first game, with nflreadpy already in the season."""
    server = NflverseServer(new_season_files())
    server.install(monkeypatch)
    return server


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
    # nflreadpy moves on to the new season in the week after Labor Day. Until then it refuses
    # to ask for its files, and after that the server has none of them.
    nflreadpy_season(monkeypatch, current)

    with caplog.at_level("INFO"):
        dataset = load(tmp_path)

    logs = [log for player_logs in dataset.logs.values() for log in player_logs]
    assert {log.season for log in logs} == {LAST}
    assert len(dataset.logs["101"]) == 14
    # Last season's snap counts and injury reports are kept, though the new season has none.
    # A team defence's games have no snap share.
    played = [
        log
        for player, games in dataset.logs.items()
        if dataset.positions[player] != "DEF"
        for log in games
    ]
    assert {log.snap_share for log in played} == {0.8}
    assert dataset.absences == {(LAST, 15): frozenset({"102"})}
    # The rosters are read for the new season alone, and it has none.
    assert dataset.reserve == {}
    games = [game for game in dataset.schedule.games if game.season == SEASON]
    assert len(games) == 17 * 4
    assert not any(game.played for game in games)
    # The team defences have last season's games too, and the new season's team statistics
    # are not asked for while its players have none.
    assert len(dataset.logs["KC"]) == 17
    assert TEAM_STATS.format(SEASON) not in nflverse.asked
    # Nothing has failed, so nothing is warned about.
    assert [(record.levelname, record.message) for record in caplog.records] == NONE_YET


def test_team_statistics_out_before_the_players_do_not_start_the_season(
    nflverse: NflverseServer, tmp_path: Path
) -> None:
    nflverse.files[SCHEDULE] = frame(opening_night_rows())
    nflverse.files[TEAM_STATS.format(SEASON)] = frame(team_rows(SEASON))
    cache = MemoryCache()

    dataset = load(tmp_path, cache)

    # Its defences would have had games before any player, and the season would have seemed
    # to start, so the dataset would have been kept without the players' statistics.
    assert not dataset.has_statistics(SEASON)
    assert dataset_max_age(dataset, SEASON) == DUE_MAX_AGE
    assert cache.get(KEY, 60) is None


@pytest.mark.parametrize("played", [1, 4], ids=["one game", "every game"])
def test_after_a_game_of_week_1_the_season_before_still_stands_in(
    played: int,
    nflverse: NflverseServer,
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    nflverse.files[SCHEDULE] = frame(opening_night_rows(played))

    with caplog.at_level("INFO"):
        dataset = load(tmp_path)

    logs = [log for player_logs in dataset.logs.values() for log in player_logs]
    assert {log.season for log in logs} == {LAST}
    games = [game for game in dataset.schedule.games if game.season == SEASON and game.played]
    assert [game.week for game in games] == [1] * played
    assert Projector(dataset).season_notes(SEASON) == (NOTE,)
    assert [(record.levelname, record.message) for record in caplog.records] == NONE_YET


def test_statistics_that_are_due_are_read_on_the_first_run_after_they_come_out(
    nflverse: NflverseServer, tmp_path: Path
) -> None:
    nflverse.files[SCHEDULE] = frame(opening_night_rows())
    cache = MemoryCache()

    waiting = load(tmp_path, cache)

    # It is not kept, so the next run asks nflverse again, but for the missing file alone.
    assert cache.get(KEY, 60) is None
    assert dataset_max_age(waiting, SEASON) == DUE_MAX_AGE
    nflverse.files[STATS.format(SEASON)] = frame(opener_stats())
    dataset = load(tmp_path, cache)
    assert [log.when for log in dataset.logs["101"]][-2:] == [(LAST, 14), (SEASON, 1)]
    assert nflverse.asked.count(STATS.format(LAST)) == 1
    # From then on it is a dataset like any other, and says nothing of the season.
    assert cache.get(KEY, 60) is not None
    assert dataset_max_age(dataset, SEASON) == DATASET_MAX_AGE
    assert Projector(dataset).season_notes(SEASON) == ()


def test_a_dataset_kept_from_before_the_first_game_is_used_until_it_is_too_old(
    nflverse: NflverseServer, tmp_path: Path
) -> None:
    cache = MemoryCache()
    before = load(tmp_path, cache)
    nflverse.files[SCHEDULE] = frame(opening_night_rows())
    asked = len(nflverse.asked)

    kept = load(tmp_path, cache)

    assert len(nflverse.asked) == asked
    assert dataset_max_age(before, SEASON) == DATASET_MAX_AGE
    assert Projector(kept).season_notes(SEASON) == (NOTE,)


def test_the_season_s_other_files_are_warned_about_once_its_statistics_are_out(
    nflverse: NflverseServer,
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    nflverse.files[SCHEDULE] = frame(opening_night_rows())
    nflverse.files[STATS.format(SEASON)] = frame(opener_stats())

    load(tmp_path)

    assert [record.message.split(", so ")[0] for record in caplog.records] == [
        f"Could not load nflverse's {name} for {SEASON}"
        for name in ("snap counts", "injury reports", "weekly rosters", "team statistics")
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


@pytest.mark.parametrize("played", [0, 1], ids=["before the first game", "after it"])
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
def test_any_other_failure_in_week_1_is_reported_and_not_kept(  # noqa: PLR0913, PLR0917 - the fixtures and the cases' parts
    missing: str,
    failure: Failure,
    said: str,
    played: int,
    nflverse: NflverseServer,
    tmp_path: Path,
) -> None:
    nflverse.files[SCHEDULE] = frame(opening_night_rows(played))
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
def test_statistics_missing_once_a_game_of_week_2_has_been_played_are_reported(
    home_score: int, nflverse: NflverseServer, tmp_path: Path
) -> None:
    rows = opening_night_rows(played=5)
    played = [row for row in rows if row["season"] == SEASON and row["home_score"] is not None]
    assert [row["week"] for row in played] == [1, 1, 1, 1, 2]
    # A game the home team did not score in has been played like any other.
    played[-1]["home_score"] = home_score
    nflverse.files[SCHEDULE] = frame(rows)
    cache = MemoryCache()

    # From 0.2.1 nflreadpy says how many times it tried between the two.
    with pytest.raises(NflverseError, match=rf"stats_player_week_{SEASON}\.parquet.*: 404"):
        load(tmp_path, cache)

    assert cache.get(KEY, 60) is None


@pytest.fixture
def refused(monkeypatch: pytest.MonkeyPatch) -> None:
    """nflreadpy still on the last season, as it is from 0.2.0: it does not ask for the new
    season's player statistics, where the versions before did and were answered 404."""
    ask = nflreadpy.load_player_stats

    def load_player_stats(seasons: list[int]) -> Any:
        if SEASON in seasons:
            raise ValueError(f"Season must be between 1999 and {LAST}")
        return ask(seasons)

    monkeypatch.setattr(nflreadpy, "load_player_stats", load_player_stats)


@pytest.mark.usefixtures("refused")
def test_statistics_nflreadpy_does_not_ask_for_yet_are_still_to_come(
    nflverse: NflverseServer, tmp_path: Path
) -> None:
    dataset = load(tmp_path)

    assert {log.season for logs in dataset.logs.values() for log in logs} == {LAST}
    assert len(dataset.logs["101"]) == 14
    assert {game.season for game in dataset.schedule.games} == {LAST, SEASON}
    assert STATS.format(SEASON) not in nflverse.asked


@pytest.mark.usefixtures("refused")
def test_statistics_nflreadpy_does_not_ask_for_in_week_2_are_reported(
    nflverse: NflverseServer, tmp_path: Path
) -> None:
    nflverse.files[SCHEDULE] = frame(schedule_rows(played=5))

    with pytest.raises(NflverseError, match="Season must be between"):
        load(tmp_path)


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
    caplog: pytest.LogCaptureFixture,
) -> None:
    nflverse.failures |= failures

    dataset = load(tmp_path)

    assert len(dataset.logs["101"]) == 14
    assert [record.message.split(", so ")[0] for record in caplog.records] == [
        f"Could not load nflverse's {name} for {SEASON}"
        for name in ("snap counts", "injury reports", "weekly rosters")
    ]


def test_the_new_season_s_injury_reports_count_once_they_are_out(
    nflverse: NflverseServer, tmp_path: Path
) -> None:
    # Week 1's report comes out before its games.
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
