"""Each player's last three regular seasons and his NFL draft, for the draft board's forecast of
a season yet to begin (#331).

The projections read last season's games and this one's. The forecast looks further back, and at
rookies, who have no games: it needs each player's totals for three seasons and the pick he was
taken with. The totals are nflverse's (CC BY 4.0), and the picks and the Sleeper ids come from
DynastyProcess's table of player ids, which lists a new class soon after the NFL draft.
"""

from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from sportstools.projections.nflverse import (
    DATASET_MAX_AGE,
    POSITION_NAMES,
    STAT_FRAME_COLUMNS,
    TEAM_NAMES,
    NflverseError,
    Row,
    download_errors,
    player_ids,
    stat_line,
)
from sportstools.sleeper.cache import Cache

# How many seasons before the one forecast are read.
SEASONS_READ = 3

# The positions read.
POSITIONS = frozenset({"QB", "RB", "WR", "TE"})

# The columns of nflverse's weekly statistics that its season totals do not have, and the ones
# only its season totals have.
WEEKLY_ONLY = frozenset({"week", "team", "opponent_team"})
TOTAL_COLUMNS = (
    *(name for name in STAT_FRAME_COLUMNS if name not in WEEKLY_ONLY),
    "recent_team",
    "games",
)
DRAFT_COLUMNS = ("gsis_id", "sleeper_id", "draft_year", "draft_ovr")


@dataclass(frozen=True)
class SeasonTotal:
    """One player's regular season."""

    season: int
    # The team he played for last in it, under Sleeper's name for it.
    team: str
    games: int
    # What he did in all of it, in Sleeper's stat names.
    stats: Mapping[str, float]


@dataclass(frozen=True)
class Drafted:
    """When a player came into the NFL, and the pick he was taken with."""

    year: int
    # Counted through every round. None when nobody drafted him.
    pick: int | None


@dataclass(frozen=True)
class PastSeasons:
    """What is known of the players before a season, by Sleeper id."""

    # The season it is known before.
    season: int
    # Each player's regular seasons of the `SEASONS_READ` before it, the latest first.
    totals: Mapping[str, Sequence[SeasonTotal]] = field(default_factory=dict)
    drafted: Mapping[str, Drafted] = field(default_factory=dict)


def season_totals(rows: Iterable[Row], ids: Mapping[str, str]) -> dict[str, list[SeasonTotal]]:
    """Each player's seasons, by Sleeper id, the latest first, from nflverse's season totals.

    A player at another position, or whose Sleeper id is not known, is left out.
    """
    found: defaultdict[str, list[SeasonTotal]] = defaultdict(list)
    for row in rows:
        position = POSITION_NAMES.get(str(row.get("position")), str(row.get("position")))
        player_id, games = ids.get(str(row.get("player_id"))), row.get("games")
        if position not in POSITIONS or player_id is None or not isinstance(games, int):
            continue
        if games < 1:
            continue
        team = str(row.get("recent_team"))
        stats = {
            name: amount
            for name, amount in stat_line(row, position).items()
            # Counted again at the position Sleeper gives him, which can be another.
            if not name.startswith("bonus_rec_")
        }
        season = int(str(row.get("season")))
        found[player_id].append(SeasonTotal(season, TEAM_NAMES.get(team, team), games, stats))
    return {
        player_id: sorted(seasons, key=lambda one: one.season, reverse=True)
        for player_id, seasons in found.items()
    }


def nfl_drafts(rows: Iterable[Row]) -> dict[str, Drafted]:
    """Each player's NFL draft, by Sleeper id, from DynastyProcess's table of ids. A player
    whose year it does not give is left out."""
    found = {}
    for row in rows:
        player_id, year, pick = (row.get(name) for name in DRAFT_COLUMNS[1:])
        if isinstance(player_id, int | float) and isinstance(year, int | float):
            number = int(pick) if isinstance(pick, int | float) else None
            found[str(int(player_id))] = Drafted(int(year), number)
    return found


def past_to_json(past: PastSeasons) -> dict[str, object]:
    return {
        "season": past.season,
        "totals": {
            player_id: [[one.season, one.team, one.games, dict(one.stats)] for one in seasons]
            for player_id, seasons in past.totals.items()
        },
        "drafted": {player_id: [one.year, one.pick] for player_id, one in past.drafted.items()},
    }


def past_from_json(data: Any) -> PastSeasons | None:
    """The seasons back from the cache. None when what was kept does not read as them."""
    try:
        return PastSeasons(
            int(data["season"]),
            {
                player_id: [SeasonTotal(*one) for one in seasons]
                for player_id, seasons in data["totals"].items()
            },
            {player_id: Drafted(*one) for player_id, one in data["drafted"].items()},
        )
    except KeyError, TypeError, ValueError, AttributeError:
        return None


def load_past_seasons(season: int, cache_dir: Path, cache: Cache) -> PastSeasons:
    """What is known of the players before `season`, downloaded or read from the cache.

    Raises NflverseError if a download fails or cannot be read.
    """
    key = f"nflverse-past-seasons:1:{season}"
    kept = past_from_json(cache.get(key, DATASET_MAX_AGE))
    if kept is not None:
        return kept
    # Imported here because polars is slow to load and a kept copy does not need it.
    import nflreadpy  # noqa: PLC0415
    from nflreadpy.config import update_config  # noqa: PLC0415

    update_config(cache_mode="filesystem", cache_dir=cache_dir)
    try:
        totals = nflreadpy.load_player_stats(
            list(range(season - SEASONS_READ, season)), summary_level="reg"
        ).select(TOTAL_COLUMNS)
        id_rows = list(nflreadpy.load_ff_playerids().select(DRAFT_COLUMNS).iter_rows(named=True))
    except download_errors() as error:
        raise NflverseError(f"Could not load nflverse's past seasons: {error}") from error
    past = PastSeasons(
        season,
        season_totals(totals.iter_rows(named=True), player_ids(id_rows)),
        nfl_drafts(id_rows),
    )
    cache.set(key, past_to_json(past))
    return past
