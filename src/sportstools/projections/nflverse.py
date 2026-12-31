"""Past results from nflverse (https://github.com/nflverse), read through `nflreadpy`.

nflverse data is published under CC BY 4.0, which asks for attribution. The table that
links nflverse player ids to Sleeper ids comes from DynastyProcess. Nothing read here is
committed or passed on: it is cached in the user's cache directory, outside the repository.
"""

import logging
import time
from collections import defaultdict
from collections.abc import Callable, Collection, Iterable, Iterator, Mapping, Sequence
from dataclasses import replace
from datetime import UTC, datetime
from http import HTTPStatus
from pathlib import Path
from types import ModuleType
from typing import Any

from sportstools.clock import EASTERN
from sportstools.projections.defence import allowed
from sportstools.projections.models import (
    DEFENDER_POSITIONS,
    PLAYER_POSITIONS,
    TEAM_DEFENCE,
    Dataset,
    Game,
    GameLog,
    Placement,
    Schedule,
)
from sportstools.sleeper.cache import Cache

logger = logging.getLogger(__name__)

ATTRIBUTION = (
    "Player and team statistics, schedules, rosters and injury reports: nflverse (CC BY 4.0). "
    "Player ids: DynastyProcess."
)

# nflverse publishes new results overnight, so the built dataset is reused for this long.
DATASET_MAX_AGE = 6 * 60 * 60

# A game's statistics are out some hours after it. Until they are, a dataset without them is
# not kept for the next run, which asks for them again. nflreadpy hands back its own copy of a
# file until that is a day old, so only then is nflverse asked. The web service holds a dataset
# in memory for this long, so that pages opened together share it.
DUE_MAX_AGE = 5 * 60

# When the schedule is due to be downloaded again and nflverse cannot be reached, a cached
# copy up to this old is used in its place, so the lineup alerts still go out. Kickoffs
# rarely change within a week, but the NFL moves late-season games, so an older copy could
# name the wrong time.
SCHEDULE_FALLBACK_MAX_AGE = 7 * 24 * 60 * 60

# nflverse's team abbreviations that differ from Sleeper's. Its schedules and injury reports
# name a team that has since moved as it was then: the Rams STL to 2015, the Chargers SD to
# 2016 and the Raiders OAK to 2019. Its statistics name them as they are now in every season,
# so each old name is mapped to today's, or no player of theirs would have a game.
TEAM_NAMES: Mapping[str, str] = {"LA": "LAR", "STL": "LAR", "SD": "LAC", "OAK": "LV"}

# nflverse's position names that differ from the ones the projections use.
POSITION_NAMES: Mapping[str, str] = {"FB": "RB"}

# The nflverse column for each Sleeper stat name.
STAT_COLUMNS: Mapping[str, str] = {
    "pass_att": "attempts",
    "pass_cmp": "completions",
    "pass_yd": "passing_yards",
    "pass_td": "passing_tds",
    "pass_int": "passing_interceptions",
    "pass_sack": "sacks_suffered",
    "pass_2pt": "passing_2pt_conversions",
    "pass_fd": "passing_first_downs",
    "rush_att": "carries",
    "rush_yd": "rushing_yards",
    "rush_td": "rushing_tds",
    "rush_2pt": "rushing_2pt_conversions",
    "rush_fd": "rushing_first_downs",
    "rec": "receptions",
    "rec_tgt": "targets",
    "rec_yd": "receiving_yards",
    "rec_td": "receiving_tds",
    "rec_2pt": "receiving_2pt_conversions",
    "rec_fd": "receiving_first_downs",
    "st_td": "special_teams_tds",
    "fgm": "fg_made",
    "fga": "fg_att",
    "fgmiss": "fg_missed",
    "fgm_0_19": "fg_made_0_19",
    "fgm_20_29": "fg_made_20_29",
    "fgm_30_39": "fg_made_30_39",
    "fgm_40_49": "fg_made_40_49",
    "fgm_50_59": "fg_made_50_59",
    "fgm_60p": "fg_made_60_",
    "fgm_yds": "fg_made_distance",
    "xpm": "pat_made",
    "xpa": "pat_att",
    "xpmiss": "pat_missed",
}

# Sleeper stats that are sums of several nflverse columns.
SUMMED_COLUMNS: Mapping[str, tuple[str, ...]] = {
    "fum": ("sack_fumbles", "rushing_fumbles", "receiving_fumbles"),
    "fum_lost": ("sack_fumbles_lost", "rushing_fumbles_lost", "receiving_fumbles_lost"),
    # A league scores long field goals either as one range or as two.
    "fgm_50p": ("fg_made_50_59", "fg_made_60_"),
}

# An individual defender's statistics, by Sleeper stat name, from his row of nflverse's player
# statistics. Sleeper names them apart from a team defence's, with `idp_` in front.
DEFENDER_COLUMNS: Mapping[str, str] = {
    "idp_tkl_ast": "def_tackle_assists",
    "idp_tkl_loss": "def_tackles_for_loss",
    "idp_sack": "def_sacks",
    "idp_sack_yd": "def_sack_yards",
    "idp_qb_hit": "def_qb_hits",
    "idp_int": "def_interceptions",
    "idp_int_ret_yd": "def_interception_yards",
    "idp_pass_def": "def_pass_defended",
    "idp_ff": "def_fumbles_forced",
    "idp_fum_rec": "fumble_recovery_opp",
    "idp_fum_ret_yd": "fumble_recovery_yards_opp",
    "idp_safe": "def_safeties",
}
# The passes a defender must break up in a game for Sleeper's bonus for three or more.
PASSES_DEFENDED_BONUS = 3

ID_COLUMNS = (
    "player_id",
    "position",
    "position_group",
    "season",
    "week",
    "season_type",
    "team",
    "opponent_team",
)
SCHEDULE_COLUMNS = (
    "season",
    "week",
    "game_type",
    "gameday",
    "gametime",
    "home_team",
    "away_team",
    "home_score",
    "away_score",
    "spread_line",
    "total_line",
)

# A team defence's statistics, by Sleeper stat name: the nflverse column of its own team's row
# in the team statistics for each, and the column of the row of the offence it faced.
DEFENCE_COLUMNS: Mapping[str, str] = {
    "int": "def_interceptions",
    "int_ret_yd": "def_interception_yards",
    "fum_ret_yd": "fumble_recovery_yards_opp",
    "safe": "def_safeties",
    "def_st_td": "special_teams_tds",
    "def_2pt": "def_2pt_made",
    "tkl_ast": "def_tackle_assists",
    "tkl_loss": "def_tackles_for_loss",
    "qb_hit": "def_qb_hits",
    "def_pass_def": "def_pass_defended",
    "def_kr_yd": "kickoff_return_yards",
    "def_pr_yd": "punt_return_yards",
}
FACED_COLUMNS: Mapping[str, str] = {
    "sack": "sacks_suffered",
    "sack_yd": "sack_yards_lost",
    "def_forced_punts": "pt_att",
}
# A solo tackle: nflverse counts one made with others' help apart, and the NFL's figures and
# Sleeper's count it as solo. Their sum gives each season's leaders the totals reported.
SOLO_TACKLES = ("def_tackles_solo", "def_tackles_with_assist")
# The touchdowns a team scored by recovering a fumble. They are its defence's when it
# recovered the other team's fumble, and its offence's when it recovered its own.
FUMBLE_TDS = "fumble_recovery_tds"
BLOCKED_KICKS = ("def_punt_blocks", "def_fg_blocks", "def_pat_blocks")
# The fumbles an offence made and lost on plays from scrimmage. Its other fumbles were on
# kicks and punts, so the defence's special teams forced and recovered them.
SCRIMMAGE_FUMBLES = ("sack_fumbles", "rushing_fumbles", "receiving_fumbles")
SCRIMMAGE_FUMBLES_LOST = ("sack_fumbles_lost", "rushing_fumbles_lost", "receiving_fumbles_lost")
# The yards an offence gained: passing, less the yards it lost to sacks, and rushing.
GAINED_COLUMNS = ("passing_yards", "rushing_yards")
TEAM_COLUMNS = tuple(
    dict.fromkeys(
        (
            "season",
            "week",
            "season_type",
            "team",
            "opponent_team",
            *DEFENCE_COLUMNS.values(),
            *FACED_COLUMNS.values(),
            *SOLO_TACKLES,
            "def_tds",
            FUMBLE_TDS,
            *BLOCKED_KICKS,
            *SCRIMMAGE_FUMBLES,
            *SCRIMMAGE_FUMBLES_LOST,
            *GAINED_COLUMNS,
            "fumble_recovery_opp",
            "fumbles_forced_by_opp",
            "def_2pt_made",
        )
    )
)

STAT_FRAME_COLUMNS = tuple(
    dict.fromkeys(
        (
            *ID_COLUMNS,
            *STAT_COLUMNS.values(),
            *(c for cols in SUMMED_COLUMNS.values() for c in cols),
            *DEFENDER_COLUMNS.values(),
            *SOLO_TACKLES,
            "def_tds",
            FUMBLE_TDS,
            *BLOCKED_KICKS,
        )
    )
)

PLAYER_COLUMNS = ("gsis_id", "pfr_id")
SNAP_COLUMNS = (
    "season",
    "week",
    "game_type",
    "pfr_player_id",
    "team",
    "opponent",
    "offense_pct",
    "defense_snaps",
)

# The first season nflverse has snap counts for. It has a file for 2012, with no rows.
SNAP_FIRST_SEASON = 2013

INJURY_COLUMNS = (
    "season",
    "week",
    "game_type",
    "team",
    "gsis_id",
    "report_status",
)
# When each line of the injury report last changed. nflverse's reports up to the 2024
# season carry it, and those from 2025 on do not, so it is read only where it is there.
INJURY_CHANGED = "date_modified"

# The injury report's game statuses for a player not expected to play. Over the 2016 to
# 2026 seasons, of the players who had five chances or more in their team's game before,
# 611 of 612 listed as out and 143 of 146 listed as doubtful missed the game. A
# questionable player missed it about one time in four, so he is expected to play.
ABSENT_STATUSES = frozenset({"Out", "Doubtful"})

# The first season nflverse has injury reports for.
INJURY_FIRST_SEASON = 2009

ROSTER_COLUMNS = ("season", "week", "game_type", "gsis_id", "status", "status_description_abbr")

# The weekly rosters' codes for a player on injured reserve: reserve/injured, and the same
# once his team has designated him to return.
RESERVE_CODES = frozenset({"R01", "R48"})

Row = Mapping[str, object]

# A player in one game: his nflverse (GSIS) id, the season and the week.
SnapKey = tuple[str, int, int]


class NflverseError(Exception):
    """The nflverse data could not be downloaded or read."""


def _number(value: object) -> float:
    return float(value) if isinstance(value, int | float) else 0.0


def _team(value: object) -> str:
    name = str(value)
    return TEAM_NAMES.get(name, name)


def stat_line(row: Row, position: str) -> dict[str, float]:
    """One nflverse row as a stat line in Sleeper's stat names, leaving out the zeros."""
    stats = {name: _number(row.get(column)) for name, column in STAT_COLUMNS.items()}
    for name, columns in SUMMED_COLUMNS.items():
        stats[name] = sum(_number(row.get(column)) for column in columns)
    stats["pass_inc"] = stats["pass_att"] - stats["pass_cmp"]
    # Some leagues pay a bonus for each reception by one position.
    stats[f"bonus_rec_{position.lower()}"] = stats["rec"]
    return {name: amount for name, amount in stats.items() if amount}


def _total(row: Row, columns: Iterable[str]) -> float:
    return sum(_number(row.get(column)) for column in columns)


def defence_tds(row: Row) -> float:
    """The touchdowns a team's defence scored on returns.

    nflverse counts a fumble recovered for a touchdown the same whether the defence or the
    offence recovered it, so no more of those count than the other team's fumbles it
    recovered. When it recovered both its own and the other team's, one that was its
    offence's may still count.
    """
    recovered = min(_number(row.get(FUMBLE_TDS)), _number(row.get("fumble_recovery_opp")))
    return _number(row.get("def_tds")) + recovered


def defence_line(row: Row, faced: Row, scored: float) -> dict[str, float]:
    """A team defence's stat line in Sleeper's stat names, leaving out the zeros.

    `row` is its own team's row of nflverse's team statistics for the game, `faced` the row of
    the team it played and `scored` that team's points. Sleeper's points allowed leave out what
    that team's own defence scored, on returns, safeties and two-point returns, but not its
    kick and punt returns.
    """
    stats = {name: _number(row.get(column)) for name, column in DEFENCE_COLUMNS.items()}
    stats.update({name: _number(faced.get(column)) for name, column in FACED_COLUMNS.items()})
    stats["def_td"] = defence_tds(row)
    stats["blk_kick"] = _total(row, BLOCKED_KICKS)
    stats["tkl_solo"] = _total(row, SOLO_TACKLES)
    stats["tkl"] = stats["tkl_solo"] + stats["tkl_ast"]
    recovered, forced = (
        _number(row.get("fumble_recovery_opp")),
        _number(faced.get("fumbles_forced_by_opp")),
    )
    stats["fum_rec"] = min(recovered, _total(faced, SCRIMMAGE_FUMBLES_LOST))
    stats["def_st_fum_rec"] = recovered - stats["fum_rec"]
    stats["ff"] = min(forced, _total(faced, SCRIMMAGE_FUMBLES))
    stats["def_st_ff"] = forced - stats["ff"]
    returned = 6 * defence_tds(faced) + 2 * (
        _number(faced.get("def_safeties")) + _number(faced.get("def_2pt_made"))
    )
    gained = _total(faced, GAINED_COLUMNS) - _number(faced.get("sack_yards_lost"))
    stats.update(allowed(scored - returned, gained))
    return {name: amount for name, amount in stats.items() if amount}


def defence_logs(
    team_rows: Iterable[Row], schedule_rows: Iterable[Row]
) -> dict[str, list[GameLog]]:
    """Each team defence's regular-season games, oldest first, by Sleeper id: the code of its
    team. A game without a final score, or without the other team's row, is left out."""
    scored: dict[tuple[int, int, str], float] = {}
    for row in schedule_rows:
        home, away = row.get("home_score"), row.get("away_score")
        if row.get("game_type") != "REG" or not isinstance(home, int | float):
            continue
        if not isinstance(away, int | float):
            continue
        when = (int(_number(row.get("season"))), int(_number(row.get("week"))))
        scored[(*when, _team(row.get("home_team")))] = float(away)
        scored[(*when, _team(row.get("away_team")))] = float(home)
    rows = {
        (
            int(_number(row.get("season"))),
            int(_number(row.get("week"))),
            _team(row.get("team")),
        ): row
        for row in team_rows
        if row.get("season_type") == "REG"
    }
    logs: dict[str, list[GameLog]] = defaultdict(list)
    for (season, week, team), row in rows.items():
        opponent = _team(row.get("opponent_team"))
        faced = rows.get((season, week, opponent))
        against = scored.get((season, week, team))
        if faced is None or against is None:
            continue
        logs[team].append(GameLog(season, week, team, opponent, defence_line(row, faced, against)))
    for team_logs in logs.values():
        team_logs.sort(key=lambda log: log.when)
    return dict(logs)


def player_ids(rows: Iterable[Row]) -> dict[str, str]:
    """Sleeper ids by nflverse (GSIS) id, from the DynastyProcess id table."""
    ids = {}
    for row in rows:
        gsis_id, sleeper_id = row.get("gsis_id"), row.get("sleeper_id")
        if isinstance(gsis_id, str) and gsis_id.strip() and isinstance(sleeper_id, int | float):
            ids[gsis_id.strip()] = str(int(sleeper_id))
    return ids


def _pfr_ids(player_rows: Iterable[Row]) -> dict[str, str]:
    """The id nflverse's statistics use, by Pro Football Reference id, from its player table."""
    ids = {}
    for row in player_rows:
        pfr_id, gsis_id = row.get("pfr_id"), row.get("gsis_id")
        if isinstance(pfr_id, str) and pfr_id.strip() and isinstance(gsis_id, str):
            ids[pfr_id.strip()] = gsis_id.strip()
    return ids


def snap_shares(snap_rows: Iterable[Row], player_rows: Iterable[Row]) -> dict[SnapKey, float]:
    """Each player's share of his team's offensive snaps in each regular-season game.

    nflverse's snap counts name players by their Pro Football Reference id, which its
    player table links to the id its statistics use. A player it cannot link is left out.
    """
    ids = _pfr_ids(player_rows)
    shares = {}
    for row in snap_rows:
        gsis_id = ids.get(str(row.get("pfr_player_id")))
        share = row.get("offense_pct")
        if gsis_id is None or row.get("game_type") != "REG":
            continue
        if isinstance(share, int | float) and 0.0 <= share <= 1.0:
            when = (int(_number(row.get("season"))), int(_number(row.get("week"))))
            shares[(gsis_id, *when)] = float(share)
    return shares


def defensive_games(
    snap_rows: Iterable[Row], player_rows: Iterable[Row]
) -> dict[SnapKey, tuple[str, str]]:
    """The team and the opponent of each player in each regular-season game he was on the
    field for on defence, from the snap counts, linked as `snap_shares` links them.

    nflverse's player statistics have a row only for a game in which a player did something,
    so these give a defender the games in which he made no tackle or any other statistic.
    """
    ids = _pfr_ids(player_rows)
    games = {}
    for row in snap_rows:
        gsis_id = ids.get(str(row.get("pfr_player_id")))
        on_field = _number(row.get("defense_snaps")) > 0
        if gsis_id is None or row.get("game_type") != "REG" or not on_field:
            continue
        when = (int(_number(row.get("season"))), int(_number(row.get("week"))))
        games[(gsis_id, *when)] = (_team(row.get("team")), _team(row.get("opponent")))
    return games


def defender_line(row: Row, position: str) -> dict[str, float]:
    """An individual defender's stat line in Sleeper's stat names, leaving out the zeros: his
    defensive statistics and whatever he did as a player on offence or returning kicks.

    A tackle made with others' help is solo, as the NFL and Sleeper count it: nflverse keeps
    it in a column of its own. A defender's touchdowns on fumbles he recovered are counted as
    a team defence's are (`defence_tds`).
    """
    stats = stat_line(row, position)
    stats.update({name: _number(row.get(column)) for name, column in DEFENDER_COLUMNS.items()})
    stats["idp_tkl_solo"] = _total(row, SOLO_TACKLES)
    stats["idp_tkl"] = stats["idp_tkl_solo"] + stats["idp_tkl_ast"]
    stats["idp_def_td"] = defence_tds(row)
    stats["idp_blk_kick"] = _total(row, BLOCKED_KICKS)
    stats["idp_pass_def_3p"] = float(stats["idp_pass_def"] >= PASSES_DEFENDED_BONUS)
    return {name: amount for name, amount in stats.items() if amount}


def absences(
    injury_rows: Iterable[Row], id_rows: Iterable[Row], schedule: Schedule
) -> dict[tuple[int, int], frozenset[str]]:
    """The players each week's injury report ruled out or listed as doubtful, by Sleeper id.

    Only the report as it stood before the game counts: a line last changed after its
    team's kickoff is left out, because it may say what the game showed. A line with no
    date is kept, since nflverse's reports from 2025 on carry none.
    """
    ids = player_ids(id_rows)
    out: dict[tuple[int, int], set[str]] = defaultdict(set)
    for row in injury_rows:
        sleeper_id = ids.get(str(row.get("gsis_id")).strip())
        if (
            sleeper_id is None
            or row.get("game_type") != "REG"
            or row.get("report_status") not in ABSENT_STATUSES
        ):
            continue
        season, week = int(_number(row.get("season"))), int(_number(row.get("week")))
        played = schedule.game_for(season, week, _team(row.get("team")))
        changed = row.get(INJURY_CHANGED)
        if (
            played is not None
            and played.kickoff is not None
            and isinstance(changed, datetime)
            and changed.tzinfo is not None
            and changed > played.kickoff
        ):
            continue
        out[(season, week)].add(sleeper_id)
    return {when: frozenset(players) for when, players in out.items()}


def placements(roster_rows: Iterable[Row], id_rows: Iterable[Row]) -> dict[str, Placement]:
    """The players on injured reserve in the latest regular-season week of the weekly
    rosters, by Sleeper id, with the first week of their current stay on it.

    A stay is the run of weeks in a row the rosters list him on injured reserve, so a
    player who came off it and went back on starts a new one.
    """
    ids = player_ids(id_rows)
    on_reserve: dict[str, set[tuple[int, int]]] = defaultdict(set)
    latest: tuple[int, int] | None = None
    for row in roster_rows:
        if row.get("game_type") != "REG":
            continue
        when = (int(_number(row.get("season"))), int(_number(row.get("week"))))
        latest = max(latest, when) if latest else when
        sleeper_id = ids.get(str(row.get("gsis_id")).strip())
        if (
            sleeper_id is not None
            and row.get("status") == "RES"
            and row.get("status_description_abbr") in RESERVE_CODES
        ):
            on_reserve[sleeper_id].add(when)
    if latest is None:
        return {}
    season, week = latest
    found = {}
    for sleeper_id, weeks in on_reserve.items():
        if latest not in weeks:
            continue
        first = week
        while (season, first - 1) in weeks:
            first -= 1
        found[sleeper_id] = Placement(season, first)
    return found


def kickoff(row: Row) -> datetime | None:
    try:
        moment = datetime.fromisoformat(f"{row.get('gameday')}T{row.get('gametime')}")
    except ValueError:
        return None
    # nflverse gives kickoff times in US Eastern time.
    return moment.replace(tzinfo=EASTERN)


def game(row: Row) -> Game:
    spread, total = row.get("spread_line"), row.get("total_line")
    home_implied = away_implied = None
    if isinstance(spread, int | float) and isinstance(total, int | float):
        # A positive spread line means the home team is favoured by that many points.
        home_implied, away_implied = (total + spread) / 2, (total - spread) / 2
    return Game(
        season=int(_number(row.get("season"))),
        week=int(_number(row.get("week"))),
        home=_team(row.get("home_team")),
        away=_team(row.get("away_team")),
        kickoff=kickoff(row),
        home_implied=home_implied,
        away_implied=away_implied,
        played=row.get("home_score") is not None,
    )


def projected_position(row: Row) -> str | None:
    """The position an nflverse row of player statistics is projected at, or None for one
    that is not projected, such as a punter's.

    A player at a position on offence keeps it, whatever group nflverse puts him in, and an
    individual defender's position is nflverse's group for it: DL, LB or DB.
    """
    position = POSITION_NAMES.get(str(row.get("position")), str(row.get("position")))
    if position in PLAYER_POSITIONS:
        return position
    group = str(row.get("position_group"))
    return group if group in DEFENDER_POSITIONS else None


def _team_week(row: Row) -> tuple[str, int, int] | None:
    """A regular-season row's team, season and week, or None for a row of the playoffs."""
    if row.get("season_type") != "REG":
        return None
    return _team(row.get("team")), int(_number(row.get("season"))), int(_number(row.get("week")))


def _idle_games(
    defended: Mapping[SnapKey, tuple[str, str]],
    defenders: Mapping[str, str],
    played: Collection[SnapKey],
    published: Collection[tuple[str, int, int]],
    snaps: Mapping[SnapKey, float],
) -> Iterator[tuple[str, GameLog]]:
    """Each defender's games without statistics, by Sleeper id: those in `defended` he has no
    row for, in a game of his team's the statistics have rows of. `defenders` maps his
    nflverse id to his Sleeper id."""
    for key, (team, opponent) in defended.items():
        sleeper_id = defenders.get(key[0])
        _, season, week = key
        if sleeper_id is None or key in played or (team, season, week) not in published:
            continue
        yield sleeper_id, GameLog(season, week, team, opponent, {}, snaps.get(key))


def build_dataset(  # noqa: PLR0913 - the optional rows are named
    stat_rows: Iterable[Row],
    schedule_rows: Iterable[Row],
    id_rows: Iterable[Row],
    snaps: Mapping[SnapKey, float] | None = None,
    *,
    injury_rows: Iterable[Row] = (),
    roster_rows: Iterable[Row] = (),
    team_rows: Iterable[Row] = (),
    defended: Mapping[SnapKey, tuple[str, str]] | None = None,
) -> Dataset:
    """Turn nflverse rows into game logs by Sleeper id. Only the regular season is kept.

    `snaps` is what `snap_shares` gives. Without it no game log has a snap share. Without
    `injury_rows` no one is known to be absent, and without `roster_rows` no one is known
    to be on injured reserve. `team_rows`, nflverse's team statistics, give each team
    defence its games, and without them there are none.

    An individual defender's position is nflverse's group for it: DL, LB or DB. `defended` is
    what `defensive_games` gives: a game in it that a defender has no row of statistics for is
    a game in which he did nothing that scores, once the statistics have a row of his team's
    game: before that nflverse has not published what he did. The snap counts mostly come out
    after the statistics, and until `defended` covers a game, only the defenders with
    statistics have it, as the owner chose on 2026-12-26.
    """
    schedule_rows = list(schedule_rows)
    id_rows = list(id_rows)
    ids = player_ids(id_rows)
    snaps = snaps or {}
    logs: dict[str, list[GameLog]] = defaultdict(list)
    positions: dict[str, str] = {}
    unmatched: set[str] = set()
    # The defenders, by nflverse id, and the games each has statistics for.
    defenders: dict[str, str] = {}
    played: set[SnapKey] = set()
    # Each team's games that the statistics have a row of.
    published: set[tuple[str, int, int]] = set()
    for row in stat_rows:
        team_week = _team_week(row)
        if team_week is None:
            continue
        published.add(team_week)
        _, season, week = team_week
        position = projected_position(row)
        if position is None:
            continue
        defender = position in DEFENDER_POSITIONS
        nflverse_id = str(row.get("player_id"))
        sleeper_id = ids.get(nflverse_id)
        if sleeper_id is None:
            unmatched.add(nflverse_id)
            continue
        positions[sleeper_id] = position
        if defender:
            defenders[nflverse_id] = sleeper_id
            played.add((nflverse_id, season, week))
        logs[sleeper_id].append(
            GameLog(
                season=season,
                week=week,
                team=_team(row.get("team")),
                opponent=_team(row.get("opponent_team")),
                stats=defender_line(row, position) if defender else stat_line(row, position),
                snap_share=snaps.get((nflverse_id, season, week)),
            )
        )
    for sleeper_id, idle in _idle_games(defended or {}, defenders, played, published, snaps):
        logs[sleeper_id].append(idle)
    for player_logs in logs.values():
        player_logs.sort(key=lambda log: log.when)
    for team, team_logs in defence_logs(team_rows, schedule_rows).items():
        logs[team] = team_logs
        positions[team] = TEAM_DEFENCE
    if unmatched:
        logger.info("%d nflverse players have no Sleeper id and were left out", len(unmatched))
    schedule = Schedule(game(row) for row in schedule_rows if row.get("game_type") == "REG")
    return Dataset(
        dict(logs),
        positions,
        schedule,
        unmatched=len(unmatched),
        absences=absences(injury_rows, id_rows, schedule),
        reserve=placements(roster_rows, id_rows),
        published=frozenset((season, week, team) for team, season, week in published),
    )


def games_to_json(schedule: Schedule) -> list[list[object]]:
    return [
        [
            item.season,
            item.week,
            item.home,
            item.away,
            item.kickoff.isoformat() if item.kickoff else None,
            item.home_implied,
            item.away_implied,
            item.played,
        ]
        for item in schedule.games
    ]


def games_from_json(rows: Iterable[Sequence[Any]]) -> Schedule:
    """The schedule `games_to_json` kept. Raises ValueError or TypeError for another shape."""
    return Schedule(
        Game(
            season,
            week,
            home,
            away,
            datetime.fromisoformat(start) if start else None,
            home_implied,
            away_implied,
            played,
        )
        for season, week, home, away, start, home_implied, away_implied, played in rows
    )


def dataset_to_json(dataset: Dataset) -> dict[str, object]:
    return {
        "logs": {
            player_id: [
                [log.season, log.week, log.team, log.opponent, log.stats, log.snap_share]
                for log in logs
            ]
            for player_id, logs in dataset.logs.items()
        },
        "positions": dataset.positions,
        "games": games_to_json(dataset.schedule),
        "unmatched": dataset.unmatched,
        "absences": [
            [season, week, sorted(players)]
            for (season, week), players in sorted(dataset.absences.items())
        ],
        "reserve": [
            [player_id, placed.season, placed.week]
            for player_id, placed in sorted(dataset.reserve.items())
        ],
        "published": None
        if dataset.published is None
        else [list(played) for played in sorted(dataset.published)],
    }


def dataset_from_json(data: object) -> Dataset | None:
    """Rebuild a cached dataset. None if the cached value is not in the expected shape."""
    try:
        if not isinstance(data, dict):
            return None
        logs = {
            player_id: [GameLog(*fields) for fields in player_logs]
            for player_id, player_logs in data["logs"].items()
        }
        schedule = games_from_json(data["games"])
        absent = {
            (int(season), int(week)): frozenset(str(player) for player in players)
            for season, week, players in data["absences"]
        }
        return Dataset(
            logs,
            dict(data["positions"]),
            schedule,
            int(data["unmatched"]),
            absences=absent,
            reserve={
                str(player_id): Placement(int(season), int(week))
                for player_id, season, week in data["reserve"]
            },
            published=None
            if data["published"] is None
            else frozenset(
                (int(season), int(week), team) for season, week, team in data["published"]
            ),
        )
    except KeyError, TypeError, ValueError, AttributeError:
        return None


def download_errors() -> tuple[type[Exception], ...]:
    """What reading nflverse's data can fail with.

    nflreadpy raises ConnectionError for a failed download and ValueError for a file it
    cannot read or a season nflverse does not have. Polars raises errors of its own, which
    are neither, such as for a column nflverse has stopped publishing.
    """
    # nflreadpy has loaded polars by the time anything is read, so this costs nothing.
    from polars.exceptions import PolarsError  # noqa: PLC0415

    return (OSError, ValueError, PolarsError)


def _not_published(error: BaseException) -> bool:
    """Whether a download failed because nflverse has no such file: its server said 404.

    nflreadpy raises the same ConnectionError for that as for a server it cannot reach,
    from the error underneath, which holds the server's answer when there was one.
    """
    cause: BaseException | None = error
    while cause is not None:
        answer = getattr(cause, "response", None)
        if getattr(answer, "status_code", None) == HTTPStatus.NOT_FOUND:
            return True
        cause = cause.__cause__
    return False


def _none_yet(error: Exception) -> bool:
    """Whether a season's file could not be read because there is none to read yet.

    Beside a 404, nflreadpy refuses to ask for files of a season after its own current one,
    which changes in the week after Labor Day: for some of them, and from 0.2.0 for the
    player and team statistics too. That ValueError is raised on its own, where the one for
    a file it cannot read comes from another error.
    """
    return _not_published(error) or (isinstance(error, ValueError) and error.__cause__ is None)


def _in_first_week(schedule_rows: Iterable[Row], season: int) -> bool:
    """Whether the schedule shows no game of the season played after week 1, as before its
    first game and on its opening night, or before the NFL has set its schedule."""
    return not any(
        row.get("season") == season
        and row.get("home_score") is not None
        and _number(row.get("week")) > 1
        for row in schedule_rows
    )


def _load_stats(
    nflreadpy: ModuleType, seasons: list[int], *, first_week: bool
) -> tuple[Any, int | None]:
    """nflverse's frame of player statistics for these seasons, the newest last, and the
    season it has none of yet, if there is one.

    nflverse publishes a season's statistics once games are played, and not at once. So a
    file that is missing, or that nflreadpy will not ask for yet, is one still to come when
    it is the newest season's and that season is in its `first_week`, and the earlier
    seasons are then all there is. Every other failure is
    raised: a file missing once a game of a later week has been played, or for an earlier
    season, is not one that is still to come.
    """
    earlier, newest = seasons[:-1], seasons[-1]
    try:
        return nflreadpy.load_player_stats(seasons), None
    except (ConnectionError, ValueError) as error:
        if not earlier or not first_week or not _none_yet(error):
            raise
    # nflreadpy keeps each season's file as it reads it, so the earlier ones are not downloaded
    # again. This fails if the one missing was one of them.
    stats = nflreadpy.load_player_stats(earlier)
    logger.info("nflverse has no player statistics for %d yet", newest)
    return stats, newest


def _load_each_season(
    name: str, load: Callable[[list[int]], Any], seasons: Iterable[int], awaited: int | None
) -> list[Any]:
    """What `load` reads of nflverse's `name` for each season that can be read.

    nflreadpy refuses the whole call when one season cannot be read, so each season is asked
    for alone and the others are kept. A season left out is warned about, unless it is the
    `awaited` one, which has no statistics yet, and there is nothing to read of it yet.
    """
    frames = []
    for season in seasons:
        try:
            frames.append(load([season]))
        except download_errors() as error:
            if season == awaited and _none_yet(error):
                logger.info("nflverse has no %s for %d yet", name, season)
                continue
            logger.warning(
                "Could not load nflverse's %s for %d, so they are left out: %s", name, season, error
            )
    return frames


def _rows(frames: Iterable[Any]) -> Iterator[Row]:
    """The rows of several of nflverse's frames, one after another."""
    for frame in frames:
        yield from frame.iter_rows(named=True)


def _load_snap_counts(
    nflreadpy: ModuleType, seasons: list[int], awaited: int | None
) -> tuple[dict[SnapKey, float], dict[SnapKey, tuple[str, str]]]:
    """The snap shares for these seasons, and the games each player was on the field for on
    defence (`defensive_games`), without those of a season that cannot be read.

    The usage model reads snap shares, and works without them. Without a week's games on
    defence only the defenders with statistics have a game that week (`build_dataset`).
    Neither stops the projections.
    """
    frames = _load_each_season(
        "snap counts",
        lambda asked: nflreadpy.load_snap_counts(asked).select(SNAP_COLUMNS),
        [season for season in seasons if season >= SNAP_FIRST_SEASON],
        awaited,
    )
    if not frames:
        return {}, {}
    try:
        players = nflreadpy.load_players().select(PLAYER_COLUMNS)
    except download_errors() as error:
        logger.warning(
            "Could not load nflverse's table of players, so no snap counts are used: %s", error
        )
        return {}, {}
    snap_rows, player_rows = list(_rows(frames)), list(players.iter_rows(named=True))
    return snap_shares(snap_rows, player_rows), defensive_games(snap_rows, player_rows)


def _load_injuries(nflreadpy: ModuleType, seasons: list[int], awaited: int | None) -> list[Row]:
    """The injury reports for these seasons, without those of a season that cannot be read.

    Only the usage model reads them, to hand an absent player's chances to his
    teammates, and it works without them.
    """

    def load(asked: list[int]) -> Any:
        loaded = nflreadpy.load_injuries(asked)
        changed = [INJURY_CHANGED] if INJURY_CHANGED in loaded.columns else []
        return loaded.select([*INJURY_COLUMNS, *changed])

    wanted = [season for season in seasons if season >= INJURY_FIRST_SEASON]
    return list(_rows(_load_each_season("injury reports", load, wanted, awaited)))


def _load_rosters(nflreadpy: ModuleType, seasons: list[int], awaited: int | None) -> list[Row]:
    """The weekly rosters for the latest of these seasons, the only one whose injured
    reserve the commands use. Empty when they cannot be read.
    """
    return list(
        _rows(
            _load_each_season(
                "weekly rosters",
                lambda asked: nflreadpy.load_rosters_weekly(asked).select(ROSTER_COLUMNS),
                seasons[-1:],
                awaited,
            )
        )
    )


def _load_team_stats(nflreadpy: ModuleType, seasons: list[int], awaited: int | None) -> list[Row]:
    """nflverse's team statistics for these seasons, which give the team defences their games,
    without those of a season that cannot be read.

    A season whose player statistics are still to come is not asked for: its team defences
    would have games before its players had any, and the dataset would say the season's
    statistics are out (`Dataset.has_statistics`).
    """
    return list(
        _rows(
            _load_each_season(
                "team statistics",
                lambda asked: nflreadpy.load_team_stats(asked).select(TEAM_COLUMNS),
                [season for season in seasons if season != awaited],
                None,
            )
        )
    )


def dataset_max_age(dataset: Dataset, season: int) -> float:
    """How long a dataset built for `season` is used before nflverse is asked again, in
    seconds: not for long while the statistics of a game that has been played are due."""
    return DUE_MAX_AGE if dataset.statistics_due(season) else DATASET_MAX_AGE


def load_dataset(
    seasons: list[int], cache_dir: Path, cache: Cache, *, clock: Callable[[], float] = time.time
) -> Dataset:
    """Download, or read from the cache, what the projections need for these seasons, in
    order.

    The dataset says when it was built. nflverse may have no statistics of the latest season
    until some hours after its first game, and the dataset then holds its schedule and the
    seasons before. Raises NflverseError if a download fails otherwise or cannot be read.
    """
    # The 8 marks the cached shape that holds snap shares, absences, injured reserve, the team
    # defences, the individual defenders and the games with statistics, with the teams that
    # have moved since under today's names.
    key = f"nflverse-dataset:8:{','.join(str(season) for season in seasons)}"
    entry = cache.entry(key, DATASET_MAX_AGE)
    cached = dataset_from_json(entry[1]) if entry is not None else None
    if entry is not None and cached is not None:
        return replace(cached, fetched_at=datetime.fromtimestamp(entry[0], UTC))
    fetched_at = clock()
    # Imported here because polars is slow to load and a cached dataset does not need it.
    import nflreadpy  # noqa: PLC0415
    from nflreadpy.config import update_config  # noqa: PLC0415

    update_config(cache_mode="filesystem", cache_dir=cache_dir)
    try:
        schedules = nflreadpy.load_schedules(seasons).select(SCHEDULE_COLUMNS)
        schedule_rows = list(schedules.iter_rows(named=True))
        first_week = _in_first_week(schedule_rows, seasons[-1])
        stats, awaited = _load_stats(nflreadpy, seasons, first_week=first_week)
        stats = stats.select(STAT_FRAME_COLUMNS)
        ids = nflreadpy.load_ff_playerids().select("gsis_id", "sleeper_id")
    except download_errors() as error:
        # The page or command says why in words, where an error of polars' own would
        # have stopped the service with no reason given.
        raise NflverseError(f"Could not load the nflverse data: {error}") from error
    snaps, defended = _load_snap_counts(nflreadpy, seasons, awaited)
    dataset = build_dataset(
        stats.iter_rows(named=True),
        schedule_rows,
        ids.iter_rows(named=True),
        snaps,
        injury_rows=_load_injuries(nflreadpy, seasons, awaited),
        roster_rows=_load_rosters(nflreadpy, seasons, awaited),
        team_rows=_load_team_stats(nflreadpy, seasons, awaited),
        defended=defended,
    )
    dataset = replace(dataset, fetched_at=datetime.fromtimestamp(fetched_at, UTC))
    # Statistics that are due may be out by the next run, which then asks for them again.
    if not dataset.statistics_due(seasons[-1]):
        cache.set(key, dataset_to_json(dataset))
    return dataset


def _kept_schedule(cache: Cache, key: str, max_age: float) -> tuple[float, Schedule] | None:
    """When the schedule under `key` was kept, and the schedule, if a copy no older than
    `max_age` is kept in a shape that reads as games."""
    entry = cache.entry(key, max_age)
    if entry is None or not isinstance(entry[1], list):
        return None
    try:
        return entry[0], games_from_json(entry[1])
    except TypeError, ValueError:
        return None


def load_schedule(season: int, cache_dir: Path, cache: Cache) -> Schedule:
    """The season's regular-season games with their kickoffs, downloaded or read from the
    cache: what the lineup alerts need, without the statistics the projections read.

    When the download fails, a copy kept up to `SCHEDULE_FALLBACK_MAX_AGE` ago is used.
    Raises NflverseError if there is none, or the download cannot be read.
    """
    key = f"nflverse-schedule:1:{season}"
    kept = _kept_schedule(cache, key, DATASET_MAX_AGE)
    if kept is not None:
        return kept[1]
    # Imported here because polars is slow to load and a cached schedule does not need it.
    import nflreadpy  # noqa: PLC0415
    from nflreadpy.config import update_config  # noqa: PLC0415

    update_config(cache_mode="filesystem", cache_dir=cache_dir)
    try:
        rows = nflreadpy.load_schedules([season]).select(SCHEDULE_COLUMNS)
    except download_errors() as error:
        older = _kept_schedule(cache, key, SCHEDULE_FALLBACK_MAX_AGE)
        if older is None:
            raise NflverseError(f"Could not load nflverse's schedule: {error}") from error
        logger.warning(
            "Could not download nflverse's schedule again (%s); using the copy from %s",
            error,
            f"{datetime.fromtimestamp(older[0], EASTERN):%Y-%m-%d %H:%M %Z}",
        )
        return older[1]
    schedule = Schedule(
        game(row) for row in rows.iter_rows(named=True) if row.get("game_type") == "REG"
    )
    cache.set(key, games_to_json(schedule))
    return schedule
