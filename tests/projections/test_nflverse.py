import json
import sys
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
from polars.exceptions import ColumnNotFoundError

from sportstools.backtest.command import standard_scoring
from sportstools.backtest.replay import replay_season
from sportstools.projections.models import Dataset, Placement
from sportstools.projections.nflverse import (
    DATASET_MAX_AGE,
    DUE_MAX_AGE,
    INJURY_CHANGED,
    INJURY_COLUMNS,
    PLAYER_COLUMNS,
    ROSTER_COLUMNS,
    SCHEDULE_COLUMNS,
    SCHEDULE_FALLBACK_MAX_AGE,
    SNAP_COLUMNS,
    STAT_FRAME_COLUMNS,
    TEAM_COLUMNS,
    NflverseError,
    absences,
    build_dataset,
    dataset_from_json,
    dataset_max_age,
    dataset_to_json,
    defence_line,
    defence_logs,
    defender_line,
    defensive_games,
    game,
    kickoff,
    load_dataset,
    load_schedule,
    placements,
    player_ids,
    snap_shares,
    stat_line,
)
from sportstools.sleeper.cache import MemoryCache
from tests.fakes import standard_dataset

# Synthetic rows in nflverse's column names. None of this is real data.
ID_ROWS = [
    {"gsis_id": "00-0000001", "sleeper_id": 101},
    {"gsis_id": "00-0000002", "sleeper_id": 102},
    {"gsis_id": "00-0000003", "sleeper_id": 103},
    {"gsis_id": "00-0000004", "sleeper_id": 104},
    {"gsis_id": "00-0000005", "sleeper_id": 105},
]
# nflverse's player table, which links the id in its snap counts to the id in its statistics.
PLAYER_ROWS = [
    {"gsis_id": "00-0000001", "pfr_id": "QuarQu00"},
    {"gsis_id": "00-0000002", "pfr_id": "RunnRu00"},
    {"gsis_id": "00-0000003", "pfr_id": None},
    {"gsis_id": "00-0000004", "pfr_id": "LineLi00"},
    {"gsis_id": "00-0000005", "pfr_id": "CornCo00"},
    {"gsis_id": None, "pfr_id": "GhosGh00"},
]


def snap_row(pfr_id: str | None, week: int, share: Any, **fields: Any) -> dict[str, Any]:
    row = {
        "season": 2026,
        "week": week,
        "game_type": "REG",
        "pfr_player_id": pfr_id,
        "team": "KC",
        "opponent": "DAL",
        "offense_pct": share,
        "defense_snaps": 0,
    }
    return row | fields


# What reading nflverse's data can fail with: a download, a file nflreadpy cannot read,
# and a column nflverse has stopped publishing, which polars refuses in its own words.
FAILURES = [
    ConnectionError("Failed to download"),
    ValueError("Failed to parse data"),
    ColumnNotFoundError('unable to find column "date_modified"'),
]


def stat_row(player_id: str, position: str, week: int, **fields: Any) -> dict[str, Any]:
    row = {
        "player_id": player_id,
        "position": position,
        "season": 2026,
        "week": week,
        "season_type": "REG",
        "team": "KC",
        "opponent_team": "DAL",
    }
    return row | fields


def schedule_row(week: int, **fields: Any) -> dict[str, Any]:
    row = {
        "season": 2026,
        "week": week,
        "game_type": "REG",
        "gameday": "2026-12-13",
        "gametime": "13:00",
        "home_team": "KC",
        "away_team": "DAL",
        "home_score": 27,
        "away_score": 20,
        "spread_line": 3.0,
        "total_line": 45.0,
    }
    return row | fields


def team_row(team: str, opponent: str, week: int, **fields: Any) -> dict[str, Any]:
    """A team's row of nflverse's team statistics, with every column the loader reads."""
    row = dict.fromkeys(TEAM_COLUMNS, 0) | {
        "season": 2026,
        "week": week,
        "season_type": "REG",
        "team": team,
        "opponent_team": opponent,
    }
    return row | fields


def injury_row(gsis_id: str | None, week: int, status: str | None, **fields: Any) -> dict[str, Any]:
    row = {
        "season": 2026,
        "week": week,
        "game_type": "REG",
        "team": "KC",
        "gsis_id": gsis_id,
        "report_status": status,
        # The Friday before a Sunday game.
        "date_modified": datetime(2026, 12, 11, 20, 0, tzinfo=UTC),
    }
    return row | fields


def roster_row(
    gsis_id: str | None, week: int, abbr: str | None = "R01", **fields: Any
) -> dict[str, Any]:
    row = {
        "season": 2026,
        "week": week,
        "game_type": "REG",
        "gsis_id": gsis_id,
        "status": "RES" if abbr and abbr.startswith("R") else "ACT",
        "status_description_abbr": abbr,
    }
    return row | fields


def same(first: Dataset, second: Dataset) -> bool:
    return (
        {key: list(logs) for key, logs in first.logs.items()}
        == {key: list(logs) for key, logs in second.logs.items()}
        and first.positions == second.positions
        and first.schedule.games == second.schedule.games
        and first.unmatched == second.unmatched
        and first.absences == second.absences
        and first.reserve == second.reserve
    )


def test_stat_line_uses_sleeper_s_stat_names() -> None:
    row = {
        "attempts": 30,
        "completions": 20,
        "passing_yards": 250.0,
        "passing_tds": 2,
        "passing_interceptions": 1,
        "carries": 4,
        "rushing_yards": 18.0,
        "sack_fumbles": 1,
        "rushing_fumbles": 1,
        "sack_fumbles_lost": 1,
        "receptions": 0,
        "targets": None,
    }

    assert stat_line(row, "QB") == {
        "pass_att": 30.0,
        "pass_cmp": 20.0,
        "pass_inc": 10.0,
        "pass_yd": 250.0,
        "pass_td": 2.0,
        "pass_int": 1.0,
        "rush_att": 4.0,
        "rush_yd": 18.0,
        "fum": 2.0,
        "fum_lost": 1.0,
    }


def test_stat_line_counts_receptions_for_the_position_s_bonus() -> None:
    stats = stat_line({"receptions": 5, "targets": 8, "receiving_yards": 61.0}, "TE")

    assert stats == {"rec": 5.0, "rec_tgt": 8.0, "rec_yd": 61.0, "bonus_rec_te": 5.0}


def test_stat_line_gives_long_field_goals_as_one_range_and_as_two() -> None:
    row = {"fg_made": 3, "fg_att": 3, "fg_made_30_39": 1, "fg_made_50_59": 1, "fg_made_60_": 1}

    assert stat_line(row, "K") == {
        "fgm": 3.0,
        "fga": 3.0,
        "fgm_30_39": 1.0,
        "fgm_50_59": 1.0,
        "fgm_60p": 1.0,
        "fgm_50p": 2.0,
    }


def test_player_ids_keeps_only_rows_with_both_ids() -> None:
    rows = [
        {"gsis_id": " 00-0000001 ", "sleeper_id": 101.0},
        {"gsis_id": "00-0000002", "sleeper_id": None},
        {"gsis_id": None, "sleeper_id": 103},
        {"gsis_id": " ", "sleeper_id": 104},
    ]

    assert player_ids(rows) == {"00-0000001": "101"}


def test_snap_shares_are_keyed_by_nflverse_id_season_and_week() -> None:
    rows = [
        snap_row("QuarQu00", 1, 1.0),
        snap_row("RunnRu00", 1, 0.62),
        snap_row("RunnRu00", 2, 0),
        # Left out: a playoff game, players the player table does not link, a share that
        # is not a fraction and a row without an id.
        snap_row("QuarQu00", 19, 1.0, game_type="WC"),
        snap_row("NobodNo00", 1, 0.5),
        snap_row("GhosGh00", 1, 0.5),
        snap_row("QuarQu00", 3, 64.0),
        snap_row("QuarQu00", 4, None),
        snap_row(None, 1, 0.5),
    ]

    assert snap_shares(rows, PLAYER_ROWS) == {
        ("00-0000001", 2026, 1): 1.0,
        ("00-0000002", 2026, 1): 0.62,
        ("00-0000002", 2026, 2): 0.0,
    }


def test_the_games_on_defence_are_those_with_a_defensive_snap() -> None:
    rows = [
        snap_row("LineLi00", 1, 0.0, defense_snaps=40),
        # The Rams' and Raiders' old names are today's.
        snap_row("CornCo00", 1, 0.0, defense_snaps=55, team="LA", opponent="OAK"),
        # Left out: no snap on defence, a playoff game and a player the table does not link.
        snap_row("LineLi00", 2, 0.0, defense_snaps=0),
        snap_row("LineLi00", 3, 0.0),
        snap_row("LineLi00", 19, 0.0, defense_snaps=40, game_type="WC"),
        snap_row("NobodNo00", 1, 0.0, defense_snaps=40),
    ]

    assert defensive_games(rows, PLAYER_ROWS) == {
        ("00-0000004", 2026, 1): ("KC", "DAL"),
        ("00-0000005", 2026, 1): ("LAR", "LV"),
    }


def test_a_defender_s_line_counts_what_he_did_in_sleeper_s_names() -> None:
    row = stat_row(
        "00-0000004",
        "CB",
        1,
        position_group="DB",
        def_tackles_solo=4,
        def_tackles_with_assist=1,
        def_tackle_assists=2,
        def_tackles_for_loss=1,
        def_sacks=0.5,
        def_qb_hits=1,
        def_interceptions=1,
        def_interception_yards=30,
        def_pass_defended=3,
        def_tds=1,
        def_fg_blocks=1,
        fumble_recovery_opp=1,
        fumble_recovery_tds=1,
        special_teams_tds=1,
    )

    assert defender_line(row, "DB") == {
        # A tackle made with help is solo, as the NFL counts it.
        "idp_tkl_solo": 5.0,
        "idp_tkl_ast": 2.0,
        "idp_tkl": 7.0,
        "idp_tkl_loss": 1.0,
        "idp_sack": 0.5,
        "idp_qb_hit": 1.0,
        "idp_int": 1.0,
        "idp_int_ret_yd": 30.0,
        "idp_pass_def": 3.0,
        "idp_pass_def_3p": 1.0,
        # The interception's and the fumble's.
        "idp_def_td": 2.0,
        "idp_blk_kick": 1.0,
        "idp_fum_rec": 1.0,
        # What he did as a player on offence or returning kicks counts too.
        "st_td": 1.0,
    }
    assert defender_line(stat_row("00-0000004", "DE", 1, def_pass_defended=2), "DL") == {
        "idp_pass_def": 2.0
    }


def test_kickoff_is_in_us_eastern_time() -> None:
    winter = kickoff({"gameday": "2026-12-13", "gametime": "13:00"})
    summer = kickoff({"gameday": "2026-09-13", "gametime": "20:20"})

    assert winter is not None
    assert (winter.hour, winter.utcoffset()) == (13, timedelta(hours=-5))
    assert summer is not None
    assert (summer.minute, summer.utcoffset()) == (20, timedelta(hours=-4))


def test_no_kickoff_when_the_time_is_not_set() -> None:
    assert kickoff({"gameday": "2026-12-13", "gametime": None}) is None
    assert kickoff({}) is None


def test_a_game_splits_the_total_by_the_spread() -> None:
    match = game(schedule_row(14, home_team="LA", home_score=None))

    # The home team is favoured by 3 in a game expected to have 45 points.
    assert (match.home_implied, match.away_implied) == (24.0, 21.0)
    assert (match.season, match.week, match.home, match.away) == (2026, 14, "LAR", "DAL")
    assert match.kickoff is not None
    assert not match.played


def test_a_game_without_betting_lines() -> None:
    match = game(schedule_row(14, spread_line=None, total_line=None))

    assert (match.home_implied, match.away_implied) == (None, None)
    assert match.played


def test_a_defence_s_line_counts_what_it_did_and_what_it_held_the_other_team_to() -> None:
    row = team_row(
        "KC",
        "DAL",
        1,
        def_interceptions=2,
        def_interception_yards=35,
        def_tackles_solo=36,
        def_tackles_with_assist=4,
        def_tackle_assists=12,
        def_punt_blocks=1,
        def_tds=1,
        fumble_recovery_opp=1,
    )
    faced = team_row(
        "DAL",
        "KC",
        1,
        sacks_suffered=3,
        sack_yards_lost=21,
        pt_att=5,
        passing_yards=230,
        rushing_yards=90,
        rushing_fumbles=1,
        rushing_fumbles_lost=1,
        fumbles_forced_by_opp=1,
    )

    assert defence_line(row, faced, 20.0) == {
        "int": 2.0,
        "int_ret_yd": 35.0,
        # A tackle made with help is solo, as the NFL counts it.
        "tkl_solo": 40.0,
        "tkl_ast": 12.0,
        "tkl": 52.0,
        "blk_kick": 1.0,
        "def_td": 1.0,
        # The sacks and punts are the other team's.
        "sack": 3.0,
        "sack_yd": 21.0,
        "def_forced_punts": 5.0,
        "fum_rec": 1.0,
        "ff": 1.0,
        "pts_allow": 20.0,
        "pts_allow_14_20": 1.0,
        # Its passing and rushing yards, less what it lost to sacks.
        "yds_allow": 299.0,
        "yds_allow_200_299": 1.0,
    }


def test_fumbles_beyond_the_offence_s_own_are_the_special_teams() -> None:
    # Two fumbles forced and recovered, and the other team lost one on a play from scrimmage:
    # the other came on a kick or a punt.
    row = team_row("KC", "DAL", 1, fumble_recovery_opp=2)
    faced = team_row(
        "DAL", "KC", 1, rushing_fumbles=1, rushing_fumbles_lost=1, fumbles_forced_by_opp=2
    )

    line = defence_line(row, faced, 20.0)

    assert (line["fum_rec"], line["def_st_fum_rec"]) == (1.0, 1.0)
    assert (line["ff"], line["def_st_ff"]) == (1.0, 1.0)


def test_a_fumble_its_offence_recovered_for_a_touchdown_is_no_return() -> None:
    own = team_row("KC", "DAL", 1, fumble_recovery_tds=1)
    returned = team_row("KC", "DAL", 1, fumble_recovery_tds=1, fumble_recovery_opp=1)
    faced = team_row("DAL", "KC", 1)

    assert "def_td" not in defence_line(own, faced, 20.0)
    assert defence_line(returned, faced, 20.0)["def_td"] == 1.0


def test_points_allowed_leave_out_what_the_other_team_s_defence_scored() -> None:
    # Of the other team's 30 points, a return touchdown and a safety were its defence's. Its
    # kick return touchdown counts against this defence.
    faced = team_row("DAL", "KC", 1, def_tds=1, def_safeties=1, special_teams_tds=1)

    line = defence_line(team_row("KC", "DAL", 1), faced, 30.0)

    assert (line["pts_allow"], line["pts_allow_21_27"]) == (22.0, 1.0)


def test_each_defence_s_games_need_a_final_score_and_the_other_team_s_row() -> None:
    schedule = [
        schedule_row(1, home_team="LA", away_team="DAL", home_score=27, away_score=20),
        schedule_row(2, home_team="DAL", away_team="LA", home_score=None, away_score=None),
        schedule_row(3, home_team="LA", away_team="DAL"),
        schedule_row(4, game_type="WC", home_team="LA", away_team="DAL"),
    ]
    teams = [
        team_row("LA", "DAL", 1),
        team_row("DAL", "LA", 1),
        team_row("LA", "DAL", 2),
        team_row("DAL", "LA", 2),
        # Week 3 has only one team's row.
        team_row("LA", "DAL", 3),
        team_row("LA", "DAL", 4, season_type="POST"),
        team_row("DAL", "LA", 4, season_type="POST"),
    ]

    logs = defence_logs(teams, schedule)

    assert set(logs) == {"LAR", "DAL"}
    (rams,) = logs["LAR"]
    assert (rams.week, rams.team, rams.opponent) == (1, "LAR", "DAL")
    assert rams.stats["pts_allow"] == 20.0
    assert [log.stats["pts_allow"] for log in logs["DAL"]] == [27.0]


def test_build_dataset_keys_game_logs_by_sleeper_id() -> None:
    stat_rows = [
        stat_row("00-0000001", "QB", 2, passing_yards=280.0),
        stat_row("00-0000001", "QB", 1, passing_yards=240.0),
        stat_row("00-0000002", "FB", 1, team="LA", opponent_team="SEA", carries=3),
    ]

    dataset = build_dataset(stat_rows, [schedule_row(1), schedule_row(2)], ID_ROWS)

    assert [(log.week, log.stats) for log in dataset.logs["101"]] == [
        (1, {"pass_yd": 240.0}),
        (2, {"pass_yd": 280.0}),
    ]
    assert [(log.team, log.opponent) for log in dataset.logs["102"]] == [("LAR", "SEA")]
    assert dataset.positions == {"101": "QB", "102": "RB"}
    assert [match.week for match in dataset.schedule.games] == [1, 2]
    assert dataset.unmatched == 0


def test_a_team_that_has_moved_since_finds_its_games() -> None:
    # nflverse's statistics call the Chargers, Rams and Raiders LAC, LA and LV in every
    # season, and its schedule SD, STL and OAK in 2015.
    stat_rows = [
        stat_row("00-0000001", "QB", 1, season=2015, team="LAC", opponent_team="LA"),
        stat_row("00-0000002", "RB", 1, season=2015, team="LA", opponent_team="LAC"),
        stat_row("00-0000003", "WR", 1, season=2015, team="LV", opponent_team="KC"),
    ]
    schedule_rows = [
        schedule_row(1, season=2015, gameday="2015-09-13", home_team="SD", away_team="STL"),
        schedule_row(1, season=2015, gameday="2015-09-13", home_team="OAK", away_team="KC"),
    ]
    # The injury reports use the old names too. The Raider's line was changed after his
    # kickoff, so it is dropped only if his report finds his game.
    friday = injury_row(
        "00-0000001",
        1,
        "Out",
        season=2015,
        team="SD",
        date_modified=datetime(2015, 9, 11, 20, 0, tzinfo=UTC),
    )
    late = injury_row(
        "00-0000003",
        1,
        "Out",
        season=2015,
        team="OAK",
        date_modified=datetime(2015, 9, 13, 21, 0, tzinfo=UTC),
    )

    dataset = build_dataset(stat_rows, schedule_rows, ID_ROWS, injury_rows=[friday, late])

    for player in ("101", "102", "103"):
        (log,) = dataset.logs[player]
        match = dataset.schedule.game_for(2015, 1, log.team)
        assert match is not None
        assert {match.home, match.away} == {log.team, log.opponent}
    assert dataset.absences == {(2015, 1): frozenset({"101"})}


def test_a_season_before_a_team_moved_grades_its_players() -> None:
    # A Chargers receiver in 2014 and 2015, when nflverse's schedule called them SD.
    stat_rows = [
        stat_row(
            "00-0000003",
            "WR",
            week,
            season=season,
            team="LAC",
            receptions=5,
            receiving_yards=60.0,
        )
        for season in (2014, 2015)
        for week in (1, 2)
    ]
    schedule_rows = [
        schedule_row(week, season=season, home_team="SD")
        for season in (2014, 2015)
        for week in (1, 2)
    ]
    dataset = build_dataset(stat_rows, schedule_rows, ID_ROWS)

    weeks = replay_season(dataset, 2015, standard_scoring(0.5))

    assert [(week.week, [graded.player_id for graded in week.players]) for week in weeks] == [
        (1, ["103"]),
        (2, ["103"]),
    ]


def test_build_dataset_gives_each_game_its_snap_share() -> None:
    stat_rows = [
        stat_row("00-0000002", "RB", 1, carries=12),
        stat_row("00-0000002", "RB", 2, carries=15),
    ]
    snaps = snap_shares([snap_row("RunnRu00", 2, 0.71)], PLAYER_ROWS)

    dataset = build_dataset(stat_rows, [schedule_row(1), schedule_row(2)], ID_ROWS, snaps)

    # The snap counts do not list him in week 1.
    assert [log.snap_share for log in dataset.logs["102"]] == [None, 0.71]


def test_a_defender_s_games_are_those_he_has_statistics_for_and_those_he_had_none_in() -> None:
    stat_rows = [
        stat_row("00-0000004", "DE", 1, position_group="DL", def_sacks=1.0),
        stat_row("00-0000005", "CB", 2, position_group="DB", def_pass_defended=1),
        # A player at a position on offence keeps it, whatever group nflverse puts him in.
        stat_row("00-0000002", "RB", 1, position_group="RB", carries=12),
        # A punter is not projected, but his row shows the Rams' statistics of week 1 are in.
        stat_row("00-0000009", "P", 1, position_group="SPEC", team="LA", opponent_team="OAK"),
    ]
    snaps = [
        snap_row("LineLi00", 1, 0.0, defense_snaps=40),
        snap_row("LineLi00", 2, 0.0, defense_snaps=38),
        snap_row("CornCo00", 1, 0.0, defense_snaps=60, team="LA"),
        # Only a defender is given games without statistics.
        snap_row("RunnRu00", 2, 0.4, defense_snaps=2),
    ]
    defended = defensive_games(snaps, PLAYER_ROWS)

    dataset = build_dataset(
        stat_rows, [schedule_row(1), schedule_row(2)], ID_ROWS, defended=defended
    )

    assert dataset.positions == {"104": "DL", "105": "DB", "102": "RB"}
    assert [(log.week, dict(log.stats)) for log in dataset.logs["104"]] == [
        (1, {"idp_sack": 1.0}),
        (2, {}),
    ]
    # His game without statistics comes first, on the team the snap counts give.
    assert [(log.week, log.team, dict(log.stats)) for log in dataset.logs["105"]] == [
        (1, "LAR", {}),
        (2, "KC", {"idp_pass_def": 1.0}),
    ]
    assert [log.week for log in dataset.logs["102"]] == [1]
    assert dataset.followed(2026) == {"QB", "RB", "WR", "TE", "K", "DL", "DB"}


def test_a_week_without_snap_counts_counts_the_defenders_with_statistics() -> None:
    """nflverse publishes a game's snap counts some hours after its statistics."""
    stat_rows = [
        stat_row("00-0000004", "DE", 1, position_group="DL", def_sacks=1.0),
        stat_row("00-0000005", "CB", 1, position_group="DB", def_pass_defended=1),
        # Week 2's statistics are out. The cornerback did nothing that scores in it.
        stat_row("00-0000004", "DE", 2, position_group="DL", def_sacks=2.0),
    ]
    schedule = [schedule_row(1), schedule_row(2)]
    first = [
        snap_row("LineLi00", 1, 0.0, defense_snaps=40),
        snap_row("CornCo00", 1, 0.0, defense_snaps=60),
    ]
    second = [
        snap_row("LineLi00", 2, 0.0, defense_snaps=38),
        snap_row("CornCo00", 2, 0.0, defense_snaps=55),
    ]

    def games(snaps: list[dict[str, Any]]) -> dict[str, list[tuple[int, dict[str, float]]]]:
        defended = defensive_games(snaps, PLAYER_ROWS)
        dataset = build_dataset(stat_rows, schedule, ID_ROWS, defended=defended)
        return {
            player_id: [(log.week, dict(log.stats)) for log in logs]
            for player_id, logs in dataset.logs.items()
        }

    lineman = [(1, {"idp_sack": 1.0}), (2, {"idp_sack": 2.0})]
    cornerback = [(1, {"idp_pass_def": 1.0})]
    assert games(first) == {"104": lineman, "105": cornerback}
    # The snap counts then give the cornerback his game without statistics.
    assert games([*first, *second]) == {"104": lineman, "105": [*cornerback, (2, {})]}
    # Without any snap counts, every week counts the defenders with statistics.
    assert games([]) == {"104": lineman, "105": cornerback}


def test_a_week_s_snap_counts_give_no_games_before_its_statistics_are_out() -> None:
    """nflverse can publish a week's snap counts before its player statistics."""
    stat_rows = [stat_row("00-0000004", "DE", 1, position_group="DL", def_sacks=1.0)]
    snaps = [
        snap_row("LineLi00", 1, 0.0, defense_snaps=40),
        snap_row("LineLi00", 2, 0.0, defense_snaps=38),
        # A new season's first game, with no statistics yet.
        snap_row("LineLi00", 1, 0.0, defense_snaps=41, season=2027),
    ]
    schedule = [schedule_row(1), schedule_row(2), schedule_row(1, season=2027)]

    dataset = build_dataset(
        stat_rows, schedule, ID_ROWS, defended=defensive_games(snaps, PLAYER_ROWS)
    )

    assert [log.when for log in dataset.logs["104"]] == [(2026, 1)]
    assert not dataset.has_statistics(2027)
    assert dataset.statistics_due(2027)


def test_build_dataset_leaves_out_what_the_projections_do_not_cover(
    caplog: pytest.LogCaptureFixture,
) -> None:
    stat_rows = [
        stat_row("00-0000001", "QB", 1, passing_yards=240.0),
        stat_row("00-0000001", "QB", 19, season_type="POST", passing_yards=300.0),
        stat_row("00-0000003", "P", 1, position_group="SPEC"),
        stat_row("00-0000009", "WR", 1, receptions=4),
        stat_row("00-0000009", "WR", 2, receptions=6),
    ]
    schedule_rows = [schedule_row(1), schedule_row(19, game_type="WC")]

    with caplog.at_level("INFO"):
        dataset = build_dataset(stat_rows, schedule_rows, ID_ROWS)

    assert list(dataset.logs) == ["101"]
    assert len(dataset.logs["101"]) == 1
    assert [match.week for match in dataset.schedule.games] == [1]
    # One player has no Sleeper id, however many games he played.
    assert dataset.unmatched == 1
    assert "1 nflverse players have no Sleeper id" in caplog.text


def test_a_dataset_survives_a_trip_through_json() -> None:
    dataset = build_dataset(
        [
            stat_row("00-0000001", "QB", 1, passing_yards=240.0),
            stat_row("00-0000001", "QB", 2, passing_yards=200.0),
            stat_row("00-0000009", "WR", 1),
        ],
        [schedule_row(1), schedule_row(2, gametime=None, spread_line=None, home_score=None)],
        ID_ROWS,
        {("00-0000001", 2026, 1): 0.97},
    )

    restored = dataset_from_json(json.loads(json.dumps(dataset_to_json(dataset))))

    assert restored is not None
    assert same(restored, dataset)
    assert [log.snap_share for log in restored.logs["101"]] == [0.97, None]
    assert restored.unmatched == 1
    assert restored.schedule.game_for(2026, 1, "DAL") == dataset.schedule.game_for(2026, 1, "DAL")


@pytest.mark.parametrize(
    "cached",
    [
        None,
        "text",
        {},
        {"logs": {"101": [[2026, 1]]}, "positions": {}, "games": [], "unmatched": 0},
        {"logs": {}, "positions": {}, "games": [[2026, 1, "KC"]], "unmatched": 0},
        {"logs": {}, "positions": {}, "games": [], "unmatched": "many"},
        {"logs": [], "positions": {}, "games": [], "unmatched": 0},
    ],
)
def test_a_cached_dataset_in_another_shape_is_ignored(cached: object) -> None:
    assert dataset_from_json(cached) is None


class FakeFrame:
    """The polars methods the loader uses. Like polars, it refuses a column it lacks."""

    def __init__(self, rows: Sequence[Mapping[str, Any]]) -> None:
        self.rows = rows
        self.columns = list(dict.fromkeys(name for row in rows for name in row))

    def select(self, *columns: str | Sequence[str]) -> FakeFrame:
        names = tuple(
            name for column in columns for name in ([column] if isinstance(column, str) else column)
        )
        missing = [name for name in names if self.rows and name not in self.columns]
        if missing:
            raise ColumnNotFoundError(f'unable to find column "{missing[0]}"')
        return FakeFrame([{name: row.get(name) for name in names} for row in self.rows])

    def iter_rows(self, *, named: bool) -> Iterator[Mapping[str, Any]]:
        assert named
        return iter(self.rows)


class FakeNflverse:
    """Stands in for the `nflreadpy` package, and records how it was used."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.calls: list[tuple[str, Any]] = []
        self.config: dict[str, Any] = {}
        # An error for every download to fail with, and one for the snap counts alone.
        self.failure: Exception | None = None
        self.snap_failure: Exception | None = None
        self.injury_failure: Exception | None = None
        self.roster_failure: Exception | None = None
        self.team_failure: Exception | None = None
        self.schedule = [schedule_row(1), schedule_row(2, home_score=None)]
        # The injury report's lines, as nflverse publishes them up to 2024, with a date.
        self.injuries: list[dict[str, Any]] = [
            injury_row("00-0000002", 2, "Out", report_primary_injury="Knee")
        ]
        package, config = ModuleType("nflreadpy"), ModuleType("nflreadpy.config")
        package.__dict__.update(
            load_player_stats=self.load_player_stats,
            load_schedules=self.load_schedules,
            load_ff_playerids=self.load_ff_playerids,
            load_snap_counts=self.load_snap_counts,
            load_players=self.load_players,
            load_injuries=self.load_injuries,
            load_rosters_weekly=self.load_rosters_weekly,
            load_team_stats=self.load_team_stats,
        )
        config.__dict__.update(update_config=self.config.update)
        monkeypatch.setitem(sys.modules, "nflreadpy", package)
        monkeypatch.setitem(sys.modules, "nflreadpy.config", config)

    def frame(self, name: str, argument: Any, rows: Sequence[Mapping[str, Any]]) -> FakeFrame:
        self.calls.append((name, argument))
        if self.failure:
            raise self.failure
        return FakeFrame(rows)

    def load_player_stats(self, seasons: list[int]) -> FakeFrame:
        rows = [
            stat_row("00-0000001", "QB", 1, passing_yards=240.0, ignored_column=1),
            stat_row("00-0000002", "RB", 1, team="DAL", opponent_team="KC", rushing_yards=90.0),
            stat_row("00-0000004", "DE", 1, position_group="DL", def_sacks=1.0),
        ]
        # nflverse's frame has every column, empty where a player has no figure.
        every = dict.fromkeys(STAT_FRAME_COLUMNS)
        return self.frame("stats", seasons, [every | row for row in rows])

    def load_schedules(self, seasons: list[int]) -> FakeFrame:
        return self.frame("schedules", seasons, self.schedule)

    def load_ff_playerids(self) -> FakeFrame:
        return self.frame("ids", None, [row | {"name": "ignored column"} for row in ID_ROWS])

    def optional(self, name: str, argument: Any, rows: Sequence[Mapping[str, Any]]) -> FakeFrame:
        self.calls.append((name, argument))
        failure = self.failure or self.snap_failure
        if failure:
            raise failure
        return FakeFrame(rows)

    def load_snap_counts(self, seasons: list[int]) -> FakeFrame:
        rows = [
            snap_row("QuarQu00", 1, 1.0, player="ignored column"),
            # A defender's game with a statistic, and one whose statistics are not out.
            snap_row("LineLi00", 1, 0.0, defense_snaps=40),
            snap_row("LineLi00", 2, 0.0, defense_snaps=35),
        ]
        return self.optional("snaps", seasons, rows)

    def load_players(self) -> FakeFrame:
        return self.optional("players", None, PLAYER_ROWS)

    def load_injuries(self, seasons: list[int]) -> FakeFrame:
        self.calls.append(("injuries", seasons))
        failure = self.failure or self.injury_failure
        if failure:
            raise failure
        return FakeFrame(self.injuries)

    def load_rosters_weekly(self, seasons: list[int]) -> FakeFrame:
        self.calls.append(("rosters", seasons))
        failure = self.failure or self.roster_failure
        if failure:
            raise failure
        return FakeFrame([roster_row("00-0000003", 1, jersey_number=88)])

    def load_team_stats(self, seasons: list[int]) -> FakeFrame:
        self.calls.append(("teams", seasons))
        failure = self.failure or self.team_failure
        if failure:
            raise failure
        rows = [
            team_row("KC", "DAL", 1, def_sacks=9, sacks_suffered=2, ignored_column=1),
            team_row("DAL", "KC", 1, def_sacks=2, sacks_suffered=3, def_interceptions=1),
        ]
        return FakeFrame([row for row in rows if row["season"] in seasons])


def test_load_dataset_downloads_and_caches(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    nflverse = FakeNflverse(monkeypatch)
    cache = MemoryCache()

    dataset = load_dataset([2025, 2026], tmp_path / "nflverse", cache)

    # Snap counts and injury reports are asked for a season at a time.
    assert nflverse.calls == [
        ("schedules", [2025, 2026]),
        ("stats", [2025, 2026]),
        ("ids", None),
        ("snaps", [2025]),
        ("snaps", [2026]),
        ("players", None),
        ("injuries", [2025]),
        ("injuries", [2026]),
        ("rosters", [2026]),
        ("teams", [2025]),
        ("teams", [2026]),
    ]
    # nflreadpy keeps its downloads in the user's cache directory, not in memory.
    assert nflverse.config == {"cache_mode": "filesystem", "cache_dir": tmp_path / "nflverse"}
    assert dataset.logs["101"][0].stats == {"pass_yd": 240.0}
    assert dataset.logs["102"][0].stats == {"rush_yd": 90.0}
    assert [match.played for match in dataset.schedule.games] == [True, False]
    assert dataset.logs["101"][0].snap_share == 1.0
    assert dataset.logs["102"][0].snap_share is None
    assert dataset.absences == {(2026, 2): frozenset({"102"})}
    assert dataset.reserve == {"103": Placement(2026, 1)}
    # Each team defence has its game, with what it allowed and what the other team gave up.
    assert dataset.positions["KC"] == dataset.positions["DAL"] == "DEF"
    assert dataset.logs["KC"][0].stats == {
        "sack": 3.0,
        "pts_allow": 20.0,
        "pts_allow_14_20": 1.0,
        "yds_allow_0_100": 1.0,
    }
    assert dataset.logs["DAL"][0].stats["int"] == 1.0
    assert dataset.logs["DAL"][0].stats["pts_allow_21_27"] == 1.0
    # A defender has his game with a sack, which the snap counts cover, and none in week 2,
    # whose statistics are not out.
    assert dataset.positions["104"] == "DL"
    assert [dict(log.stats) for log in dataset.logs["104"]] == [{"idp_sack": 1.0}]

    again = load_dataset([2025, 2026], tmp_path / "nflverse", cache)

    assert same(again, dataset)
    assert len(nflverse.calls) == 11


@pytest.mark.parametrize("failure", FAILURES)
def test_the_projections_load_without_snap_counts_when_those_fail(
    failure: Exception,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    nflverse = FakeNflverse(monkeypatch)
    nflverse.snap_failure = failure

    dataset = load_dataset([2025, 2026], tmp_path, MemoryCache())

    assert dataset.logs["101"][0].stats == {"pass_yd": 240.0}
    assert dataset.logs["101"][0].snap_share is None
    assert (
        f"Could not load nflverse's snap counts for 2026, so they are left out: {failure}"
        in caplog.text
    )


def test_snap_counts_are_asked_for_only_where_nflverse_has_them(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    nflverse = FakeNflverse(monkeypatch)

    load_dataset([2012, 2013], tmp_path, MemoryCache())
    load_dataset([2011, 2012], tmp_path, MemoryCache())

    # nflverse's file for 2012 has no rows, so it is not asked for.
    assert [call for call in nflverse.calls if call[0] == "snaps"] == [("snaps", [2013])]


def test_load_dataset_caches_each_set_of_seasons_apart(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    nflverse = FakeNflverse(monkeypatch)
    cache = MemoryCache()

    load_dataset([2025, 2026], tmp_path, cache)
    load_dataset([2024, 2025], tmp_path, cache)

    assert [call for call in nflverse.calls if call[0] == "stats"] == [
        ("stats", [2025, 2026]),
        ("stats", [2024, 2025]),
    ]


@pytest.mark.parametrize("failure", FAILURES)
def test_a_download_that_fails_is_reported_and_not_cached(
    failure: Exception, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    nflverse = FakeNflverse(monkeypatch)
    nflverse.failure = failure
    cache = MemoryCache()

    with pytest.raises(NflverseError, match=f"Could not load the nflverse data: {failure}"):
        load_dataset([2025, 2026], tmp_path, cache)

    assert cache.get("nflverse-dataset:8:2025,2026", 60) is None


def test_a_cached_dataset_is_read_without_loading_nflreadpy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cache = MemoryCache()
    cache.set("nflverse-dataset:8:2025,2026", dataset_to_json(standard_dataset()))
    # Importing a module whose entry is None fails, so this proves it is not imported.
    monkeypatch.setitem(sys.modules, "nflreadpy", None)

    dataset = load_dataset([2025, 2026], tmp_path, cache)

    assert same(dataset, standard_dataset())


def test_a_dataset_says_when_it_was_built(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    FakeNflverse(monkeypatch)
    now = [86_400.0]
    cache = MemoryCache(clock=lambda: now[0])

    fresh = load_dataset([2025, 2026], tmp_path, cache, clock=lambda: now[0])
    # Read again from the cache two hours on, it keeps the time it was built.
    now[0] += 7_200.0
    cached = load_dataset([2025, 2026], tmp_path, cache, clock=lambda: now[0])

    assert fresh.fetched_at == datetime(1970, 1, 2, tzinfo=UTC)
    assert cached.fetched_at == datetime(1970, 1, 2, tzinfo=UTC)


def test_the_loader_asks_for_columns_that_the_rows_are_read_by() -> None:
    assert {"player_id", "season_type", "passing_yards", "fg_made_60_"} <= set(STAT_FRAME_COLUMNS)
    assert len(STAT_FRAME_COLUMNS) == len(set(STAT_FRAME_COLUMNS))
    assert {"game_type", "home_score", "spread_line", "total_line"} <= set(SCHEDULE_COLUMNS)
    assert {"gsis_id", "pfr_id"} == set(PLAYER_COLUMNS)
    assert {"game_type", "pfr_player_id", "offense_pct"} <= set(SNAP_COLUMNS)
    assert {"gsis_id", "report_status"} <= set(INJURY_COLUMNS)
    # Read only where it is there: nflverse's reports from 2025 on do not carry it.
    assert INJURY_CHANGED == "date_modified"
    assert INJURY_CHANGED not in INJURY_COLUMNS
    assert {"gsis_id", "status", "status_description_abbr"} <= set(ROSTER_COLUMNS)


def test_a_dataset_cached_before_snap_shares_is_not_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    nflverse = FakeNflverse(monkeypatch)
    cache = MemoryCache()
    cache.set("nflverse-dataset:2025,2026", dataset_to_json(standard_dataset()))

    dataset = load_dataset([2025, 2026], tmp_path, cache)

    assert len(nflverse.calls) == 11
    assert dataset.logs["101"][0].snap_share == 1.0


def test_a_dataset_cached_before_absences_is_not_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    nflverse = FakeNflverse(monkeypatch)
    cache = MemoryCache()
    older = dataset_to_json(standard_dataset())
    del older["absences"]
    cache.set("nflverse-dataset:2:2025,2026", older)

    dataset = load_dataset([2025, 2026], tmp_path, cache)

    assert len(nflverse.calls) == 11
    assert dataset.absences == {(2026, 2): frozenset({"102"})}
    assert dataset_from_json(older) is None


@pytest.mark.parametrize("failure", FAILURES)
def test_the_projections_load_without_injury_reports_when_those_fail(
    failure: Exception,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    nflverse = FakeNflverse(monkeypatch)
    nflverse.injury_failure = failure

    dataset = load_dataset([2025, 2026], tmp_path, MemoryCache())

    assert dataset.logs["101"][0].stats == {"pass_yd": 240.0}
    assert dataset.absences == {}
    assert (
        f"Could not load nflverse's injury reports for 2026, so they are left out: {failure}"
        in caplog.text
    )


def test_injury_reports_without_a_date_as_nflverse_publishes_them_from_2025_are_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    nflverse = FakeNflverse(monkeypatch)
    undated = injury_row("00-0000002", 2, "Out")
    del undated[INJURY_CHANGED]
    nflverse.injuries = [undated]

    dataset = load_dataset([2025, 2026], tmp_path, MemoryCache())

    assert dataset.absences == {(2026, 2): frozenset({"102"})}
    assert "Could not load" not in caplog.text


def test_injury_reports_are_asked_for_only_where_nflverse_has_them(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    nflverse = FakeNflverse(monkeypatch)

    load_dataset([2008, 2009], tmp_path, MemoryCache())
    load_dataset([2007, 2008], tmp_path, MemoryCache())

    assert [call for call in nflverse.calls if call[0] == "injuries"] == [("injuries", [2009])]


def test_the_injury_report_rules_out_players_listed_out_or_doubtful() -> None:
    schedule = build_dataset([], [schedule_row(1), schedule_row(2)], []).schedule
    rows = [
        injury_row("00-0000001", 1, "Out"),
        injury_row("00-0000002", 1, "Doubtful"),
        injury_row("00-0000003", 1, "Questionable"),
        injury_row("00-0000003", 2, None),
        injury_row("00-0000001", 2, "Out", game_type="POST"),
        # No Sleeper id for him.
        injury_row("00-0000009", 2, "Out"),
    ]

    assert absences(rows, ID_ROWS, schedule) == {(2026, 1): frozenset({"101", "102"})}


def test_the_injury_report_counts_only_as_it_stood_before_kickoff() -> None:
    # Kickoff is at 1 PM Eastern on December 13, which is 6 PM in UTC.
    schedule = build_dataset([], [schedule_row(1)], []).schedule
    kickoff_utc = datetime(2026, 12, 13, 18, 0, tzinfo=UTC)
    rows = [
        injury_row("00-0000001", 1, "Out", date_modified=kickoff_utc - timedelta(minutes=1)),
        injury_row("00-0000002", 1, "Out", date_modified=kickoff_utc + timedelta(minutes=1)),
        # nflverse's older reports carry no date, and are kept.
        injury_row("00-0000003", 1, "Out", date_modified=None),
    ]

    assert absences(rows, ID_ROWS, schedule) == {(2026, 1): frozenset({"101", "103"})}


def test_an_injury_report_without_a_game_is_kept() -> None:
    schedule = build_dataset([], [schedule_row(1)], []).schedule

    assert absences([injury_row("00-0000001", 3, "Out")], ID_ROWS, schedule) == {
        (2026, 3): frozenset({"101"})
    }


def test_absences_survive_a_trip_through_json() -> None:
    dataset = build_dataset(
        [stat_row("00-0000001", "QB", 1)],
        [schedule_row(1), schedule_row(2)],
        ID_ROWS,
        injury_rows=[injury_row("00-0000002", 2, "Out"), injury_row("00-0000003", 2, "Doubtful")],
    )

    restored = dataset_from_json(json.loads(json.dumps(dataset_to_json(dataset))))

    assert restored is not None
    assert restored.absences == {(2026, 2): frozenset({"102", "103"})}


def test_kickoffs_keep_their_time_zone_in_the_cache() -> None:
    dataset = build_dataset([], [schedule_row(1)], [])

    restored = dataset_from_json(json.loads(json.dumps(dataset_to_json(dataset))))

    assert restored is not None
    start = restored.schedule.games[0].kickoff
    assert start == datetime.fromisoformat("2026-12-13T18:00:00+00:00")


def test_a_dataset_cached_before_injured_reserve_is_not_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    nflverse = FakeNflverse(monkeypatch)
    cache = MemoryCache()
    older = dataset_to_json(standard_dataset())
    del older["reserve"]
    cache.set("nflverse-dataset:3:2025,2026", older)

    dataset = load_dataset([2025, 2026], tmp_path, cache)

    assert len(nflverse.calls) == 11
    assert dataset.reserve == {"103": Placement(2026, 1)}
    assert dataset_from_json(older) is None


def test_a_dataset_cached_before_the_moved_teams_were_renamed_is_not_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    nflverse = FakeNflverse(monkeypatch)
    cache = MemoryCache()
    # The same shape, but its schedule may call a team SD, STL or OAK.
    cache.set("nflverse-dataset:4:2025,2026", dataset_to_json(standard_dataset()))

    load_dataset([2025, 2026], tmp_path, cache)

    assert len(nflverse.calls) == 11


def test_a_dataset_cached_before_the_team_defences_is_not_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    nflverse = FakeNflverse(monkeypatch)
    cache = MemoryCache()
    # The same shape, but without a game for any team defence.
    cache.set("nflverse-dataset:5:2025,2026", dataset_to_json(standard_dataset()))

    dataset = load_dataset([2025, 2026], tmp_path, cache)

    assert len(nflverse.calls) == 11
    assert dataset.positions["KC"] == "DEF"


@pytest.mark.parametrize("failure", FAILURES)
def test_the_projections_load_without_team_statistics_when_those_fail(
    failure: Exception,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    nflverse = FakeNflverse(monkeypatch)
    nflverse.team_failure = failure

    dataset = load_dataset([2025, 2026], tmp_path, MemoryCache())

    assert dataset.logs["101"][0].stats == {"pass_yd": 240.0}
    assert "KC" not in dataset.logs
    assert (
        f"Could not load nflverse's team statistics for 2026, so they are left out: {failure}"
        in caplog.text
    )


@pytest.mark.parametrize("failure", FAILURES)
def test_the_projections_load_without_weekly_rosters_when_those_fail(
    failure: Exception,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    nflverse = FakeNflverse(monkeypatch)
    nflverse.roster_failure = failure

    dataset = load_dataset([2025, 2026], tmp_path, MemoryCache())

    assert dataset.logs["101"][0].stats == {"pass_yd": 240.0}
    assert dataset.reserve == {}
    assert (
        f"Could not load nflverse's weekly rosters for 2026, so they are left out: {failure}"
        in caplog.text
    )


def test_injured_reserve_dates_from_the_first_week_of_the_current_stay() -> None:
    rows = [
        # On injured reserve from week 3, and still on it in week 5, the latest week.
        roster_row("00-0000001", 2, "A01"),
        roster_row("00-0000001", 3),
        roster_row("00-0000001", 4, "R48"),
        roster_row("00-0000001", 5, "R48"),
        # Back on it in week 5 after a game in week 4: a new stay.
        roster_row("00-0000002", 2),
        roster_row("00-0000002", 3),
        roster_row("00-0000002", 4, "A01"),
        roster_row("00-0000002", 5),
        # Off it by the latest week.
        roster_row("00-0000003", 4),
        roster_row("00-0000003", 5, "A01"),
        # Another reserve list, and a player without a Sleeper id.
        roster_row("00-0000003", 1, "R04", season=2026),
        roster_row("00-0000009", 5),
        # The playoffs say nothing about the regular season's latest week.
        roster_row("00-0000003", 19, game_type="WC"),
    ]

    assert placements(rows, ID_ROWS) == {
        "101": Placement(2026, 3),
        "102": Placement(2026, 5),
    }
    assert placements([], ID_ROWS) == {}


def test_injured_reserve_survives_a_trip_through_json() -> None:
    dataset = build_dataset(
        [stat_row("00-0000001", "QB", 1)],
        [schedule_row(1), schedule_row(2)],
        ID_ROWS,
        roster_rows=[roster_row("00-0000002", 1), roster_row("00-0000002", 2)],
    )

    restored = dataset_from_json(json.loads(json.dumps(dataset_to_json(dataset))))

    assert restored is not None
    assert restored.reserve == {"102": Placement(2026, 1)}


def test_load_schedule_downloads_the_seasons_games_alone_and_caches_them(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    nflverse = FakeNflverse(monkeypatch)
    cache = MemoryCache()

    schedule = load_schedule(2026, tmp_path / "nflverse", cache)

    # Nothing but the schedule, which is all the lineup alerts need.
    assert nflverse.calls == [("schedules", [2026])]
    assert nflverse.config == {"cache_mode": "filesystem", "cache_dir": tmp_path / "nflverse"}
    assert [(match.week, match.home, match.away) for match in schedule.games] == [
        (1, "KC", "DAL"),
        (2, "KC", "DAL"),
    ]
    assert schedule.games[0].kickoff == datetime.fromisoformat("2026-12-13T13:00-05:00")

    # Read again from the cache, without nflreadpy.
    monkeypatch.setitem(sys.modules, "nflreadpy", None)
    again = load_schedule(2026, tmp_path / "nflverse", cache)

    assert again.games == schedule.games
    assert len(nflverse.calls) == 1


def test_load_schedule_keeps_the_regular_season_alone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    FakeNflverse(monkeypatch)
    rows = [schedule_row(18), schedule_row(19, game_type="WC"), schedule_row(22, game_type="SB")]
    # The fake package's own, which it took when it was made.
    monkeypatch.setattr(sys.modules["nflreadpy"], "load_schedules", lambda _: FakeFrame(rows))

    schedule = load_schedule(2026, tmp_path, MemoryCache())

    assert [match.week for match in schedule.games] == [18]


@pytest.mark.parametrize("failure", FAILURES)
def test_a_schedule_that_fails_to_download_is_reported_and_not_cached(
    failure: Exception, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    nflverse = FakeNflverse(monkeypatch)
    nflverse.failure = failure
    cache = MemoryCache()

    with pytest.raises(NflverseError, match=f"Could not load nflverse's schedule: {failure}"):
        load_schedule(2026, tmp_path, cache)

    assert cache.get("nflverse-schedule:1:2026", 60) is None


class Clock:
    """A clock for the cache, which a test moves on."""

    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


def test_a_failed_download_falls_back_to_an_older_schedule(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    nflverse = FakeNflverse(monkeypatch)
    clock = Clock()
    cache = MemoryCache(clock=clock)
    kept = load_schedule(2026, tmp_path, cache)
    # Too old to use as it is, but within the week a fallback may be.
    clock.now = DATASET_MAX_AGE + 1
    nflverse.failure = ConnectionError("Failed to download")

    with caplog.at_level("WARNING"):
        schedule = load_schedule(2026, tmp_path, cache)

    assert schedule.games == kept.games
    assert len(nflverse.calls) == 2
    assert (
        "Could not download nflverse's schedule again (Failed to download); "
        "using the copy from 1970-01-01T00:00+00:00"
    ) in caplog.text


def test_a_failed_download_does_not_fall_back_to_a_schedule_over_a_week_old(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    nflverse = FakeNflverse(monkeypatch)
    clock = Clock()
    cache = MemoryCache(clock=clock)
    load_schedule(2026, tmp_path, cache)
    clock.now = SCHEDULE_FALLBACK_MAX_AGE
    nflverse.failure = ConnectionError("Failed to download")

    with pytest.raises(NflverseError, match="Could not load nflverse's schedule: Failed"):
        load_schedule(2026, tmp_path, cache)


@pytest.mark.parametrize("kept", [{"games": []}, [["not", "a", "game"]], "text"])
def test_a_schedule_kept_in_another_shape_is_downloaded_again(
    kept: object, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    nflverse = FakeNflverse(monkeypatch)
    cache = MemoryCache()
    cache.set("nflverse-schedule:1:2026", kept)

    schedule = load_schedule(2026, tmp_path, cache)

    assert nflverse.calls == [("schedules", [2026])]
    assert len(schedule.games) == 2


def test_the_games_the_statistics_have_are_kept_through_json() -> None:
    dataset = build_dataset(
        [
            stat_row("00-0000001", "QB", 1),
            # A player with no Sleeper id, and one at a position nothing is projected for, still
            # show that nflverse has their team's game.
            stat_row("00-0000099", "WR", 2),
            stat_row("00-0000098", "LS", 2, team="DAL", opponent_team="KC"),
            stat_row("00-0000001", "QB", 19, season_type="POST"),
        ],
        [schedule_row(week) for week in (1, 2)],
        ID_ROWS,
    )

    assert dataset.published == {(2026, 1, "KC"), (2026, 2, "KC"), (2026, 2, "DAL")}
    assert [game.week for game in dataset.unpublished(2026)] == [1]
    for found in (dataset, replace(dataset, published=None)):
        restored = dataset_from_json(json.loads(json.dumps(dataset_to_json(found))))
        assert restored is not None
        assert restored.published == found.published


def test_a_dataset_cached_before_the_games_with_statistics_is_not_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    nflverse = FakeNflverse(monkeypatch)
    cache = MemoryCache()
    older = dataset_to_json(standard_dataset())
    del older["published"]
    cache.set("nflverse-dataset:7:2025,2026", older)

    dataset = load_dataset([2025, 2026], tmp_path, cache)

    assert len(nflverse.calls) == 11
    assert dataset.published == {(2026, 1, "KC"), (2026, 1, "DAL")}
    assert dataset_from_json(older) is None


@pytest.mark.parametrize(("hours", "kept"), [(8, False), (71, False), (72, True)])
def test_a_dataset_is_kept_once_it_waits_for_no_game_s_statistics(
    hours: int, kept: bool, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    nflverse = FakeNflverse(monkeypatch)
    # Both weeks' games have a score, and the statistics have the first alone.
    monday = {"gameday": "2026-12-21", "gametime": "20:15"}
    nflverse.schedule = [schedule_row(1), schedule_row(2, **monday)]
    built = datetime(2026, 12, 22, 1, 15, tzinfo=UTC) + timedelta(hours=hours)
    cache = MemoryCache(clock=built.timestamp)

    dataset = load_dataset([2025, 2026], tmp_path, cache, clock=built.timestamp)

    assert (cache.get("nflverse-dataset:8:2025,2026", 60) is not None) is kept
    assert dataset_max_age(dataset, 2026) == (DATASET_MAX_AGE if kept else DUE_MAX_AGE)
