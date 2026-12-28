# ruff: noqa: T201 - a script whose output is what it prints
"""Fit the forecast the draft board ranks players by, and check it on past seasons (#331).

It fits the rows that `src/sportstools/draft/forecast.py` holds, which says what each term
means, and prints them. First it checks them: each season from --split on is forecast with rows
fitted on the seasons before it alone, and the forecasts are set against what the players did.
The same is done with a plain order: a player's points a game last season, mixed with four games
of the season before, and no rookie. The tool's own values go by last season's games too, and
agreed a little less well with the season when they were tried here. Then it fits on every season.

    uv run python scripts/draft_forecast.py
    uv run python scripts/draft_forecast.py --split 2018

It reads nflverse's player statistics, weekly rosters and depth charts (CC BY 4.0) and
DynastyProcess's player ids into the tool's cache directory. It reads no fantasy league, and
prints only totals, never a player.

The players of a season are the quarterbacks, running backs, receivers and tight ends on a
team's roster in its first week of the season, those drafted that year, and those who played
the season before and are on no roster. Their places are those of that week's depth chart, or
from 2025 of the last one before the season opens, and only at a player's own position, as the
board reads Sleeper's. A draft held in the summer has less to go by. Before 2017 the rosters
hardly say who had been let go by that week, so there everyone listed counts. A fullback, whom
the rosters call a running back from 2016 and Sleeper does not, is left out. The NFL picks come
from DynastyProcess's ids, and from nflverse's rosters for the players it leaves out, most of
them drafted before 2006.

A player's points are those of the whole regular season at half a point a catch, over his
team's games, and never below 0. What he adds is his points over the replacement player's a
game he played, for every game, or nothing: the replacement player is the one ranked just past
the starters at his position that season, among those with at least 6 games.

Every fit counts a season half as much as one eight seasons after it, and the fits of the
later seasons as one four seasons after it, because the game changes. Whole seasons are left
out as the check moves back, so nothing that happened after a season began is in its forecast.
"""

import argparse
import math
from collections import defaultdict
from collections.abc import Callable, Iterable, Mapping, Sequence
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

from sportstools.config import load_settings
from sportstools.draft.forecast import (
    CHARTED,
    POSITIONS,
    ROOKIE_AGE,
    SEASON_WEIGHTS,
    SEASONS_AHEAD,
    UNDRAFTED,
    USUAL_AGE,
    Candidate,
    Listed,
    PlayedSeason,
    PositionFit,
    later_terms,
    new_terms,
    pick_terms,
    places,
    played_terms,
)
from sportstools.projections.nflverse import STAT_FRAME_COLUMNS, TEAM_NAMES, Row, stat_line
from sportstools.values.ages import (
    HALF_PPR,
    MIN_GAMES,
    AgeCurve,
    SeasonLine,
    age_on,
    curves,
    fit,
    season_games,
)
from sportstools.values.fit import FIRST_SEASON, last_finished_season
from sportstools.values.worth import Later, later_value

# The first season with rosters, and so the first forecast.
FIRST_ROSTERS = 2002
# The first season whose rosters mark a player who had been let go by the first week. The first
# of them marks few.
STATUS_FIRST = 2016
# What a roster says of a player who is not on the team.
LET_GO = frozenset({"CUT", "RET", "UFA", "TRC", "TRT", "TRD", "NWT"})
# The first season whose depth charts are published by the day and not by the week.
DAILY_CHARTS = 2025
# The rosters' and charts' names of teams that the statistics name otherwise.
OLD_NAMES = {
    **TEAM_NAMES,
    **{"JAC": "JAX", "ARZ": "ARI", "BLT": "BAL", "CLV": "CLE", "HST": "HOU", "SL": "LAR"},
}
ROSTER_COLUMNS = (
    *("season", "week", "team", "position", "status", "gsis_id"),
    *("entry_year", "draft_number", "birth_date"),
)
ROSTER_POSITIONS = {"HB": "RB"}
FULLBACK = "FB"
# What the depth charts call each position a place is used at, and a fullback's.
CHART_POSITIONS = {
    **{"QB": "QB", "RB": "RB", "HB": "RB", "TE": "TE", "LTE": "TE", "RTE": "TE"},
    FULLBACK: FULLBACK,
}
# A season counts half as much as one this many seasons after it.
HALF_LIFE = 8.0
LATER_HALF_LIFE = 4.0
# The most games a rookie's points a game count for.
ROOKIE_GAMES_COUNTED = 8
# The numbers of starters the later seasons are fitted on.
GRID = {
    "QB": (8, 12, 16, 24, 32),
    "RB": (16, 24, 32, 40, 48),
    "WR": (16, 24, 32, 40, 48, 60),
    "TE": (8, 12, 16, 24),
}
# The leagues checked, by how many players at each position they start.
LEAGUES = {
    "8 teams, two QB slots": (8, {"QB": 16, "RB": 24, "WR": 24, "TE": 8}),
    "12 teams, one QB slot": (12, {"QB": 12, "RB": 30, "WR": 42, "TE": 12}),
    "16 teams, SUPER_FLEX": (16, {"QB": 26, "RB": 42, "WR": 46, "TE": 16}),
}
# How many players at each position the order is checked over: about those drafted.
RANKED = {"QB": 32, "RB": 60, "WR": 75, "TE": 25}
# How many names from the top the points added are checked over.
NAMES = (60, 120)
STARTUP_ROUNDS = 5
# The first picks of an NFL draft, whose rookies' later seasons are checked apart.
FIRST_PICKS = 12
# The season before counts as this many games in the plain order the forecast is set against.
PRIOR_GAMES = 4.0


@dataclass(frozen=True)
class Start:
    """One player before one season, and what he did in it."""

    player_id: str
    season: int
    candidate: Candidate
    # His points and games in the season. None when it has not been played.
    did: PlayedSeason | None = None
    # Whether he was on a team's roster in its first week.
    rostered: bool = True

    @property
    def points(self) -> float:
        """The points a team game he went on to score."""
        return 0.0 if self.did is None else max(self.did.points, 0.0) / self.did.team_games


@dataclass(frozen=True)
class Seasons:
    """Every player's regular seasons, by season and then by player."""

    played: Mapping[int, Mapping[str, tuple[str, PlayedSeason]]]
    # The players the statistics have at fullback, by season.
    fullbacks: Mapping[int, frozenset[str]] = field(default_factory=dict)
    _rates: dict[tuple[int, str], list[float]] = field(default_factory=dict)

    def of(self, player_id: str, season: int) -> PlayedSeason | None:
        found = self.played.get(season, {}).get(player_id)
        return None if found is None else found[1]

    def replacement(self, season: int, position: str, starters: int) -> float:
        """The replacement player's points a game he played."""
        key = (season, position)
        if key not in self._rates:
            self._rates[key] = sorted(
                (
                    did.points / did.games
                    for at, did in self.played.get(season, {}).values()
                    if at == position and did.games >= MIN_GAMES
                ),
                reverse=True,
            )
        rates = self._rates[key]
        return rates[starters] if starters < len(rates) else 0.0

    def added(self, player_id: str, season: int, position: str, starters: int) -> float:
        """The points a player added over the replacement player in a season."""
        did = self.of(player_id, season)
        if did is None:
            return 0.0
        needed = self.replacement(season, position, starters) * did.team_games
        return max(did.points - needed, 0.0)


# ---------------------------------------------------------------- reading


def played_seasons(rows: Iterable[Row]) -> Seasons:
    """Every season at the positions forecast, from nflverse's season totals."""
    found: defaultdict[int, dict[str, tuple[str, PlayedSeason]]] = defaultdict(dict)
    fullbacks: defaultdict[int, set[str]] = defaultdict(set)
    for row in rows:
        position, games, season = (
            str(row.get("position")),
            row.get("games"),
            int(str(row["season"])),
        )
        if position == FULLBACK:
            fullbacks[season].add(str(row["player_id"]))
        if position not in POSITIONS or not isinstance(games, int) or games < 1:
            continue
        team = str(row.get("recent_team"))
        points = HALF_PPR.points(stat_line(row, position))
        did = PlayedSeason(points, games, season_games(season), OLD_NAMES.get(team, team))
        found[season][str(row["player_id"])] = (position, did)
    return Seasons(dict(found), {season: frozenset(them) for season, them in fullbacks.items()})


@dataclass(frozen=True)
class Known:
    """What the player ids and the rosters say of a player for good."""

    position: str | None = None
    year: int | None = None
    nfl_pick: int | None = None
    birth: date | None = None


def _whole(value: object) -> int | None:
    try:
        return int(str(value))
    except ValueError:
        return None


def _day(value: object) -> date | None:
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def known_players(id_rows: Iterable[Row], roster_rows: Iterable[Row]) -> dict[str, Known]:
    """Each player's position, NFL draft and birthday, by nflverse's id: from DynastyProcess's
    ids, and where they do not say, from nflverse's rosters."""
    found: dict[str, Known] = {}
    for row in id_rows:
        player_id = row.get("gsis_id")
        if isinstance(player_id, str) and player_id.strip():
            found[player_id.strip()] = Known(
                str(row.get("position")),
                _whole(row.get("draft_year")),
                _whole(row.get("draft_ovr")),
                _day(row.get("birthdate")),
            )
    for row in roster_rows:
        player_id = str(row.get("gsis_id"))
        now = found.get(player_id, Known())
        # A pick is taken with the year from the same place, or a later player's row could give
        # one of them.
        drafted = now.nfl_pick is not None or _whole(row.get("draft_number")) is None
        found[player_id] = Known(
            now.position,
            now.year if now.year is not None else _whole(row.get("entry_year")),
            now.nfl_pick if drafted else _whole(row.get("draft_number")),
            now.birth or _day(row.get("birth_date")),
        )
    return found


@dataclass(frozen=True)
class Spot:
    """Where a roster has a player."""

    position: str
    team: str


def first_rosters(rows: Iterable[Row]) -> dict[int, dict[str, Spot]]:
    """The players on each team's roster in its first week of each season. A team whose first
    game was put off, as two were in 2017, has no roster for week 1."""
    rows = list(rows)
    first: dict[tuple[int, str], int] = {}
    for row in rows:
        key = (int(str(row["season"])), str(row["team"]))
        week = int(str(row["week"]))
        first[key] = min(first.get(key, week), week)
    found: defaultdict[int, dict[str, Spot]] = defaultdict(dict)
    for row in rows:
        season, team, player_id = int(str(row["season"])), str(row["team"]), row.get("gsis_id")
        position = ROSTER_POSITIONS.get(str(row["position"]), str(row["position"]))
        if (
            position not in POSITIONS
            or not isinstance(player_id, str)
            or int(str(row["week"])) != first[(season, team)]
            or (season >= STATUS_FIRST and row.get("status") in LET_GO)
        ):
            continue
        found[season].setdefault(player_id, Spot(position, OLD_NAMES.get(team, team)))
    return dict(found)


# Each player's team and the order its depth chart lists him in before a season, by the player
# and the position it lists him at.
type Chart = Mapping[tuple[str, str], tuple[str, int]]


def _charted(rows: Iterable[tuple[object, object, object, object]]) -> Chart:
    """A chart from each row's player, position, team and order: his best place at each."""
    found: dict[tuple[str, str], tuple[str, int]] = {}
    for player_id, listed_at, team, number in rows:
        position, order = CHART_POSITIONS.get(str(listed_at).strip()), _whole(number)
        if not isinstance(player_id, str) or position is None or order is None:
            continue
        key = (player_id, position)
        if key not in found or order < found[key][1]:
            found[key] = (OLD_NAMES.get(str(team), str(team)), order)
    return found


def weekly_chart(rows: Iterable[Row]) -> Chart:
    """A season's depth chart for its first week, as nflverse published them to 2024. A row
    that names no position on the chart is left out."""
    return _charted(
        (row.get("gsis_id"), row.get("depth_position"), row["club_code"], row.get("depth_team"))
        for row in rows
    )


def daily_chart(rows: Iterable[Row], opening: str) -> Chart:
    """The latest depth chart from before the day a season opens, from 2025."""
    rows = [row for row in rows if str(row["dt"])[:10] < opening]
    # Each team's chart is dated apart.
    latest: dict[str, str] = {}
    for row in rows:
        team = str(row["team"])
        latest[team] = max(latest.get(team, ""), str(row["dt"]))
    return _charted(
        (row.get("gsis_id"), row.get("pos_abb"), row["team"], row.get("pos_rank"))
        for row in rows
        if row["dt"] == latest[str(row["team"])]
    )


def _age(birth: date | None, season: int, *, rookie: bool) -> float:
    if birth is None:
        return ROOKIE_AGE if rookie else USUAL_AGE
    return (date(season, 9, 1) - birth).days / 365.25


def _is_fullback(player_id: str, season: int, seasons: Seasons, chart: Chart) -> bool:
    """Whether a player the rosters call a running back is a fullback, by the seasons read
    before this one and by the chart."""
    listed = (player_id, FULLBACK) in chart and (player_id, "RB") not in chart
    return listed or any(
        player_id in seasons.fullbacks.get(season - back, ())
        for back, _ in enumerate(SEASON_WEIGHTS, 1)
    )


def starts_of(
    season: int,
    seasons: Seasons,
    known: Mapping[str, Known],
    roster: Mapping[str, Spot],
    chart: Chart,
) -> list[Start]:
    """Every player there was to draft before a season, without his place on its `chart`."""
    spots: dict[str, tuple[str, str | None]] = {
        player_id: (spot.position, spot.team) for player_id, spot in roster.items()
    }
    for player_id, (position, _) in seasons.played.get(season - 1, {}).items():
        spots.setdefault(player_id, (position, None))
    for player_id, one in known.items():
        # A player drafted that year and not on a roster in the first week, as one hurt in the
        # summer, was there to draft too.
        if one.year == season and one.nfl_pick is not None and one.position in POSITIONS:
            spots.setdefault(player_id, (one.position, None))
    found = []
    for player_id, (position, team) in sorted(spots.items()):
        if position == "RB" and _is_fullback(player_id, season, seasons, chart):
            continue
        one = known.get(player_id, Known())
        years = max(season - one.year, 0) if one.year is not None else len(SEASON_WEIGHTS)
        candidate = Candidate(
            position,
            tuple(seasons.of(player_id, season - back) for back, _ in enumerate(SEASON_WEIGHTS, 1)),
            min(one.nfl_pick or UNDRAFTED, UNDRAFTED),
            years,
            _age(one.birth, season, rookie=years == 0),
            team,
        )
        found.append(
            Start(player_id, season, candidate, seasons.of(player_id, season), rostered=bool(team))
        )
    return found


@dataclass(frozen=True)
class History:
    """Everything the fits are made from."""

    seasons: Seasons
    # Each season's players, by season.
    starts: Mapping[int, Sequence[Start]]
    charts: Mapping[int, Chart]
    # Every player's birthday, where it is known.
    births: Mapping[str, date] = field(default_factory=dict)


def load(first: int, last: int, cache_dir: Path) -> History:
    """What the fits need of the seasons from `first` to `last`."""
    import nflreadpy  # noqa: PLC0415 - slow to load
    import polars as pl  # noqa: PLC0415
    from nflreadpy.config import update_config  # noqa: PLC0415

    update_config(cache_mode="filesystem", cache_dir=cache_dir)
    columns = [name for name in STAT_FRAME_COLUMNS if name not in SEASON_ONLY]
    totals = nflreadpy.load_player_stats(list(range(first, last + 1)), summary_level="reg")
    seasons = played_seasons(totals.select(*columns, "recent_team", "games").iter_rows(named=True))
    ids = nflreadpy.load_ff_playerids().select(
        "gsis_id", "position", "draft_year", "draft_ovr", "birthdate"
    )
    listed = [*POSITIONS, *ROSTER_POSITIONS]
    rosters: list[Row] = []
    charts: dict[int, Chart] = {}
    opening = {
        int(season): str(day)
        for season, day in nflreadpy.load_schedules(list(range(FIRST_ROSTERS, last + 1)))
        .group_by("season")
        .agg(pl.col("gameday").min())
        .iter_rows()
    }
    for season in range(FIRST_ROSTERS, last + 1):
        frame = nflreadpy.load_rosters_weekly([season]).select(ROSTER_COLUMNS)
        frame = frame.filter(pl.col("position").is_in(listed) & (pl.col("week") <= 2))  # noqa: PLR2004
        rosters += frame.iter_rows(named=True)
        chart = nflreadpy.load_depth_charts([season])
        if season >= DAILY_CHARTS:
            chart = chart.filter(pl.col("pos_abb").is_in(list(CHART_POSITIONS)))
            charts[season] = daily_chart(chart.iter_rows(named=True), opening[season])
        else:
            chart = chart.filter((pl.col("week") == 1) & (pl.col("formation") == "Offense"))
            charts[season] = weekly_chart(chart.iter_rows(named=True))
    known = known_players(ids.iter_rows(named=True), rosters)
    on = first_rosters(rosters)
    starts = {
        season: starts_of(season, seasons, known, on[season], charts[season])
        for season in range(FIRST_ROSTERS, last + 1)
    }
    births = {key: one.birth for key, one in known.items() if one.birth is not None}
    return History(seasons, starts, charts, births)


# The columns of nflverse's weekly statistics that its season totals do not have.
SEASON_ONLY = frozenset({"week", "team", "opponent_team"})


# ---------------------------------------------------------------- fitting


def _solve(matrix: list[list[float]], wanted: list[float]) -> list[float]:
    """The answer to a small set of linear equations, by elimination."""
    size = len(wanted)
    rows = [[*row, value] for row, value in zip(matrix, wanted, strict=True)]
    for column in range(size):
        best = max(range(column, size), key=lambda row: abs(rows[row][column]))
        rows[column], rows[best] = rows[best], rows[column]
        for row in range(column + 1, size):
            share = rows[row][column] / rows[column][column]
            rows[row] = [
                value - share * above for value, above in zip(rows[row], rows[column], strict=True)
            ]
    answer = [0.0] * size
    for row in reversed(range(size)):
        known = math.sumprod(rows[row][row + 1 : size], answer[row + 1 :])
        answer[row] = (rows[row][size] - known) / rows[row][row]
    return answer


def fit_poisson(
    rows: Sequence[Sequence[float]], targets: Sequence[float], weights: Sequence[float]
) -> list[float]:
    """The row of a Poisson regression with a log link, by Newton's steps.

    A trace of a penalty on every term but the first keeps one that never varies, as a term
    for a player none of these is, from having no answer.
    """
    total, size = sum(weights), len(rows[0])
    penalty = [0.0, *([1e-6 * total] * (size - 1))]
    columns = [list(map(float, column)) for column in zip(*rows, strict=True)]
    products = [
        [[a * b for a, b in zip(columns[i], columns[j], strict=True)] for j in range(i + 1)]
        for i in range(size)
    ]
    mean = math.sumprod(weights, targets) / total
    row = [math.log(max(mean, 1e-6)), *([0.0] * (size - 1))]

    def lost(row: Sequence[float]) -> float:
        reached = [math.sumprod(terms, row) for terms in rows]
        return math.sumprod(
            weights,
            [math.exp(min(r, 30.0)) - t * r for r, t in zip(reached, targets, strict=True)],
        ) + 0.5 * sum(p * r * r for p, r in zip(penalty, row, strict=True))

    current = lost(row)
    for _ in range(60):
        means = [
            weight * math.exp(min(math.sumprod(terms, row), 30.0))
            for terms, weight in zip(rows, weights, strict=True)
        ]
        short = [w * t - m for w, t, m in zip(weights, targets, means, strict=True)]
        gradient = [
            math.sumprod(column, short) - p * r
            for column, p, r in zip(columns, penalty, row, strict=True)
        ]
        curve = [[0.0] * size for _ in range(size)]
        for i in range(size):
            for j in range(i + 1):
                curve[i][j] = curve[j][i] = math.sumprod(means, products[i][j])
            curve[i][i] += penalty[i] + 1e-9
        step, share = _solve(curve, gradient), 1.0
        while True:
            tried = [r + share * s for r, s in zip(row, step, strict=True)]
            reached = lost(tried)
            if reached <= current + 1e-12 or share < 1e-4:  # noqa: PLR2004 - as good as still
                break
            share /= 2
        row, gained, current = tried, current - reached, reached
        if abs(gained) < 1e-10 * abs(current) + 1e-12:
            break
    return row


def _weight(season: int, last: int, half_life: float) -> float:
    return float(0.5 ** ((last - season) / half_life))


def _fit(
    starts: Sequence[Start],
    terms: Callable[[Start], Sequence[float]],
    last: int,
    points: Callable[[Start], float] = lambda start: start.points,
    games: Callable[[Start], float] = lambda _: 1.0,
) -> list[float]:
    return fit_poisson(
        [terms(start) for start in starts],
        [points(start) for start in starts],
        [_weight(start.season, last, HALF_LIFE) * games(start) for start in starts],
    )


def fit_position(position: str, starts: Sequence[Start], last: int) -> PositionFit:
    """The rows for this season at a position, without its depth charts, from the players of
    the seasons to `last`."""
    starts = [start for start in starts if start.candidate.position == position]
    rookies = [start for start in starts if start.candidate.is_rookie and start.did is not None]
    rate = _fit(
        rookies,
        lambda start: pick_terms(start.candidate),
        last,
        lambda start: max(start.did.points, 0.0) / start.did.games if start.did else 0.0,
        lambda start: min(start.did.games, ROOKIE_GAMES_COUNTED) if start.did else 0.0,
    )
    found = PositionFit(rate, (), ())
    return replace(found, **_season_rows(found, starts, last, placed=False))


def _season_rows(
    found: PositionFit, starts: Sequence[Start], last: int, *, placed: bool
) -> dict[str, Any]:
    """The rows for players who have played and for those who have not."""

    def rate(start: Start) -> float:
        return math.exp(math.sumprod(pick_terms(start.candidate), found.rookie_rate))

    names = ("played_placed", "new_placed") if placed else ("played", "new")
    return {
        names[0]: _fit(
            [start for start in starts if start.candidate.has_played],
            lambda start: played_terms(start.candidate, rate(start), placed=placed),
            last,
        ),
        names[1]: _fit(
            [start for start in starts if not start.candidate.has_played],
            lambda start: new_terms(start.candidate, placed=placed),
            last,
        ),
    }


def with_places(
    starts: Sequence[Start], chart: Chart, fits: Mapping[str, PositionFit]
) -> list[Start]:
    """A season's players with their places on its depth charts."""
    listed = {}
    for start in starts:
        position = start.candidate.position
        spot = chart.get((start.player_id, position))
        # A chart that has him with another team is out of date.
        if spot is not None and spot[0] == start.candidate.team:
            listed[start.player_id] = Listed(
                position, *spot, fits[position].points(start.candidate)
            )
    found = places(listed)
    return [
        replace(start, candidate=replace(start.candidate, place=found.get(start.player_id)))
        for start in starts
    ]


def fit_season(history: History, last: int) -> dict[str, PositionFit]:
    """The rows for the season after `last`, from the seasons to it."""
    seasons = [season for season in history.starts if season <= last]
    starts = [start for season in seasons for start in history.starts[season]]
    fits = {position: fit_position(position, starts, last) for position in POSITIONS}
    charted = [
        start
        for season in seasons
        for start in with_places(history.starts[season], history.charts[season], fits)
        if start.candidate.place is not None
    ]
    for position in CHARTED:
        there = [start for start in charted if start.candidate.position == position]
        rows = _season_rows(fits[position], there, last, placed=True)
        fits[position] = replace(fits[position], **rows)
    return fits


def fit_later(
    history: History, position: str, fits: Mapping[str, PositionFit], last: int
) -> list[list[float]]:
    """The rows for each of the seasons after this one at a position, from the seasons to
    `last`: on the forecasts the board makes, places and all."""
    said = {
        season: [
            (start, fits[position].points(start.candidate))
            for start in with_places(history.starts[season], history.charts[season], fits)
            if start.candidate.position == position
        ]
        for season in range(FIRST_ROSTERS, last)
    }
    rows = []
    for ahead in range(1, SEASONS_AHEAD + 1):
        terms, targets, weights = [], [], []
        for season in range(FIRST_ROSTERS, last - ahead + 1):
            weight = _weight(season, last - ahead, LATER_HALF_LIFE)
            for start, points in said[season]:
                for starters in GRID[position]:
                    terms.append(later_terms(points, start.candidate, starters))
                    targets.append(
                        history.seasons.added(start.player_id, season + ahead, position, starters)
                    )
                    weights.append(weight)
        rows.append(fit_poisson(terms, targets, weights))
    return rows


def fit_all(history: History, last: int, *, later: bool = True) -> dict[str, PositionFit]:
    fits = fit_season(history, last)
    if later:
        fits = {
            position: replace(found, later=fit_later(history, position, fits, last))
            for position, found in fits.items()
        }
    return fits


# ---------------------------------------------------------------- checking


def rate_now(start: Start) -> float:
    """The plain order's figure: his points a game last season, with the season before's
    counting as `PRIOR_GAMES`. Nothing for a player with neither."""
    last, before, _ = start.candidate.played
    points = games = 0.0
    if last is not None:
        points, games = last.points, float(last.games)
    if before is not None:
        points += PRIOR_GAMES * before.points / before.games
        games += PRIOR_GAMES
    return max(points / games, 0.0) if games else 0.0


def _ranks(values: Sequence[float]) -> list[float]:
    """Each value's rank, the ones that are equal sharing the middle of theirs."""
    order = sorted(range(len(values)), key=lambda index: values[index])
    ranks = [0.0] * len(values)
    first = 0
    while first < len(order):
        last = first
        while last + 1 < len(order) and values[order[last + 1]] == values[order[first]]:
            last += 1
        for place in range(first, last + 1):
            ranks[order[place]] = (first + last) / 2
        first = last + 1
    return ranks


def agreement(first: Sequence[float], second: Sequence[float]) -> float:
    """How well two orders agree, from 1 for the same to -1 for the reverse (Spearman's)."""
    a, b = _ranks(first), _ranks(second)
    middle = (len(a) - 1) / 2
    a, b = [value - middle for value in a], [value - middle for value in b]
    return math.sumprod(a, b) / math.sqrt(math.sumprod(a, a) * math.sumprod(b, b))


def _most(starts: Sequence[Start], by: Mapping[str, float], count: int) -> list[Start]:
    return sorted(starts, key=lambda start: (-by[start.player_id], start.player_id))[:count]


def margins(
    starts: Sequence[Start], by: Mapping[str, float], starters: Mapping[str, int]
) -> dict[str, float]:
    """Each player's points over the replacement player's, by the points `by` gives."""
    levels = {}
    for position, count in starters.items():
        ranked = sorted(
            (by[start.player_id] for start in starts if start.candidate.position == position),
            reverse=True,
        )
        levels[position] = ranked[count] if count < len(ranked) else 0.0
    return {
        start.player_id: by[start.player_id] - levels[start.candidate.position] for start in starts
    }


@dataclass(frozen=True)
class Checked:
    """What one season's check found: the forecast's figure, then the one it is set against."""

    season: int
    # How well each order agrees with the season's, averaged over the positions, for everyone
    # on a roster and for those who had played.
    order: Mapping[str, tuple[float, float]]
    # The points added by the first names, by how many, and the same set against the forecast
    # with no rookie ranked.
    names: Mapping[int, tuple[float, float]]
    rookies: Mapping[int, tuple[float, float]]
    # Each league's points a pick over the first rounds of a startup, this season and the
    # five after it, where they have been played.
    startup: Mapping[str, Startup]
    # How many players are in each group, and the sums of what the forecast said they would
    # score, of what they did and of how far apart the two were.
    said: Mapping[str, tuple[int, float, float, float]]


@dataclass(frozen=True)
class Startup:
    """One league's startup, by the forecast and by the plain order."""

    # The points a pick over six seasons.
    points: tuple[float, float]
    # Each player's part in the difference between the two.
    parts: Mapping[str, float]
    # The players with the most later value, as many as are picked: by position, how many they
    # are, what they were said to add in the later seasons and what they did.
    later: Mapping[str, tuple[int, float, float]]
    # The same of the rookies taken with the NFL draft's first `FIRST_PICKS`.
    first: Mapping[str, tuple[int, float, float]]


type Added = Callable[[Start, int], float]


def _order(
    starts: Sequence[Start], new: Mapping[str, float], old: Mapping[str, float]
) -> tuple[float, float]:
    """How well each order agrees with the season's, over the players either has at the top."""
    totals = [0.0, 0.0]
    for position, count in RANKED.items():
        there = [start for start in starts if start.candidate.position == position]
        chosen = {start.player_id: start for by in (new, old) for start in _most(there, by, count)}
        did = [start.points for start in chosen.values()]
        for index, by in enumerate((new, old)):
            totals[index] += agreement([by[key] for key in chosen], did) / len(RANKED)
    return totals[0], totals[1]


def _groups(
    starts: Sequence[Start], new: Mapping[str, float]
) -> dict[str, tuple[int, float, float, float]]:
    groups: dict[str, Callable[[Start], bool]] = {
        "played, 12 or more said": lambda s: s.candidate.has_played and new[s.player_id] >= 12,  # noqa: PLR2004
        "played, 8 to 12": lambda s: s.candidate.has_played and 8 <= new[s.player_id] < 12,  # noqa: PLR2004
        "played, 4 to 8": lambda s: s.candidate.has_played and 4 <= new[s.player_id] < 8,  # noqa: PLR2004
        "on a new team, 4 or more": lambda s: s.candidate.is_new_here and new[s.player_id] >= 4,  # noqa: PLR2004
        "rookies, picks 1 to 12": lambda s: s.candidate.is_rookie and s.candidate.nfl_pick <= 12,  # noqa: PLR2004
        "rookies, picks 13 to 64": lambda s: (
            s.candidate.is_rookie and 12 < s.candidate.nfl_pick <= 64  # noqa: PLR2004
        ),
        "rookies, picks 65 to 262": lambda s: s.candidate.is_rookie and s.candidate.nfl_pick > 64,  # noqa: PLR2004
        "played, not on the depth chart": lambda s: (
            s.candidate.has_played
            and s.rostered
            and s.candidate.position in CHARTED
            and s.candidate.place is None
        ),
        "no team": lambda s: s.candidate.has_played and s.candidate.team is None,
    }
    found = {}
    for name, belongs in groups.items():
        group = [start for start in starts if belongs(start)]
        found[name] = (
            len(group),
            sum(new[start.player_id] for start in group),
            sum(start.points for start in group),
            sum(abs(new[start.player_id] - start.points) for start in group),
        )
    return found


def _curves_before(history: History, season: int) -> dict[str, AgeCurve]:
    """The tool's age curves, from every player's seasons before one."""
    return curves(
        fit(
            [
                SeasonLine(key, at, year, age_on(history.births[key], year), did.games, did.points)
                for year, players in history.seasons.played.items()
                if year < season
                for key, (at, did) in players.items()
                if key in history.births
            ]
        )
    )


def _startup(
    history: History,
    starts: Sequence[Start],
    fits: Mapping[str, PositionFit],
    new: Mapping[str, float],
    old: Mapping[str, float],
) -> dict[str, Startup]:
    """The points a pick over six seasons of the first rounds of a startup, by the forecast and
    by the plain order with the tool's age curves, which ranks nobody without a team, as the
    tool gives such a player no projection before a season."""
    season = starts[0].season
    found, games = _curves_before(history, season), season_games(season)
    horizon = Later(season, {}, found, SEASONS_AHEAD)
    results = {}
    for name, (teams, starters) in LEAGUES.items():
        now, before = margins(starts, new, starters), margins(starts, old, starters)
        later: dict[str, float] = {}
        plain: dict[str, float] = {}
        for start in starts:
            key, at = start.player_id, start.candidate
            later[key] = sum(fits[at.position].added_later(new[key], at, starters[at.position]))
            plain[key] = before[key] * games if start.rostered else -math.inf
            if at.position in found:
                level = old[key] - before[key]
                plain[key] += later_value(
                    old[key], int(at.age), found[at.position], level, horizon
                ).points
        total = {key: max(now[key], 0.0) * games + later[key] for key in later}
        picks = STARTUP_ROUNDS * teams

        def added(start: Start, first: int, starters: Mapping[str, int] = starters) -> float:
            at = start.candidate.position
            return sum(
                history.seasons.added(start.player_id, season + ahead, at, starters[at])
                for ahead in range(first, SEASONS_AHEAD + 1)
            )

        parts: defaultdict[str, float] = defaultdict(float)
        sums = []
        for by, sign in ((total, 1), (plain, -1)):
            chosen = {
                start.player_id: added(start, 0) / picks for start in _most(starts, by, picks)
            }
            sums.append(sum(chosen.values()))
            for key, amount in chosen.items():
                parts[key] += sign * amount

        def said(
            group: Iterable[Start], later: Mapping[str, float] = later, added: Added = added
        ) -> dict[str, tuple[int, float, float]]:
            sums: dict[str, tuple[int, float, float]] = {}
            for start in group:
                number, told, did = sums.get(start.candidate.position, (0, 0.0, 0.0))
                sums[start.candidate.position] = (
                    number + 1,
                    told + later[start.player_id],
                    did + added(start, 1),
                )
            return sums

        first = [
            one
            for one in starts
            if one.candidate.is_rookie and one.candidate.nfl_pick <= FIRST_PICKS
        ]
        results[name] = Startup(
            (sums[0], sums[1]), dict(parts), said(_most(starts, later, picks)), said(first)
        )
    return results


def check_season(history: History, season: int, last: int) -> Checked:
    """How the forecast of a season, from the seasons before it, compares with what happened."""
    whole = season + SEASONS_AHEAD <= last
    fits = fit_all(history, season - 1, later=whole)
    starts = with_places(history.starts[season], history.charts[season], fits)
    new = {
        start.player_id: fits[start.candidate.position].points(start.candidate) for start in starts
    }
    old = {start.player_id: rate_now(start) for start in starts}
    there = [start for start in starts if start.rostered]
    _, starters = LEAGUES["12 teams, one QB slot"]
    now, before = margins(there, new, starters), margins(there, old, starters)

    def added(by: Mapping[str, float], count: int) -> float:
        return sum(
            history.seasons.added(
                start.player_id,
                season,
                start.candidate.position,
                starters[start.candidate.position],
            )
            for start in _most(there, by, count)
        )

    unranked = margins(
        there,
        {one.player_id: 0.0 if one.candidate.is_rookie else new[one.player_id] for one in there},
        starters,
    )
    return Checked(
        season,
        {
            "on a roster": _order(there, new, old),
            "of them, had played": _order(
                [start for start in there if start.candidate.has_played], new, old
            ),
        },
        {count: (added(now, count), added(before, count)) for count in NAMES},
        {count: (added(now, count), added(unranked, count)) for count in NAMES},
        _startup(history, starts, fits, new, old) if whole else {},
        _groups(starts, new),
    )


def mean(values: Sequence[float]) -> float:
    return sum(values) / len(values)


def error(values: Sequence[float]) -> float:
    """The standard error of an average over seasons."""
    if len(values) < 2:  # noqa: PLR2004 - a spread needs two
        return math.inf
    middle = mean(values)
    spread = sum((value - middle) ** 2 for value in values) / (len(values) - 1)
    return math.sqrt(spread / len(values))


def spread_of(parts: Sequence[Mapping[str, float]]) -> float:
    """The standard error of a startup's gain over several seasons. The six seasons each one
    counts are mostly the same as the next one's, so it goes by the players and not by the
    seasons: each player's parts in all of them together."""
    whole: defaultdict[str, float] = defaultdict(float)
    for one in parts:
        for key, amount in one.items():
            whole[key] += amount / len(parts)
    middle = mean(list(whole.values()))
    return math.sqrt(sum((value - middle) ** 2 for value in whole.values()))


def _line(
    name: str, pairs: Sequence[tuple[float, float]], digits: int = 0, spread: float | None = None
) -> None:
    """One check over the seasons: each figure averaged, and the gain with its standard error."""
    gains = [new - old for new, old in pairs]
    print(
        f"  {name:41}  {mean([old for _, old in pairs]):8.{digits}f}"
        f"  {mean([new for new, _ in pairs]):8.{digits}f}  {mean(gains):+7.{digits}f}"
        f" (se {error(gains) if spread is None else spread:.{digits}f})"
        f"  better in {sum(gain > 0 for gain in gains)} of {len(gains)}"
    )


def report_check(checked: Sequence[Checked]) -> None:
    """The checks over the seasons."""
    print(f"  {'':41}  {'Plain':>8}  {'Forecast':>8}  Gain")
    for name in checked[0].order:
        _line(f"Order, {name}", [one.order[name] for one in checked], 3)
    for count in NAMES:
        _line(f"Points added, first {count} names", [one.names[count] for one in checked])
    for count in NAMES:
        pairs = [one.rookies[count] for one in checked]
        _line(f"The same, against no rookie ranked, {count}", pairs)
    whole = [one.startup for one in checked if one.startup]
    for name in LEAGUES if whole else ():
        spread = spread_of([one[name].parts for one in whole])
        _line(f"Startup, {name}", [one[name].points for one in whole], spread=spread)
    print("\n  Points a team game: said, did, and the average miss")
    for name in checked[0].said:
        number = sum(one.said[name][0] for one in checked)
        if number:
            sums = (sum(one.said[name][part] for one in checked) for part in (1, 2, 3))
            print(f"  {name:34}  {number:5}", *(f"{total / number:6.1f}" for total in sums))
    if whole:
        report_later(whole)


def report_later(startups: Sequence[Mapping[str, Startup]]) -> None:
    """What the players said to add the most in the later seasons were said to, and did, and
    the same of the rookies taken first."""
    print("\n  Points added in the five later seasons by those with the most: said, and did")
    for name in LEAGUES:
        _report_added(name, [one[name].later for one in startups])
    print(f"\n  The same of the rookies taken with the first {FIRST_PICKS} picks")
    for name in LEAGUES:
        _report_added(name, [one[name].first for one in startups])


def _report_added(league: str, checked: Sequence[Mapping[str, tuple[int, float, float]]]) -> None:
    for position in POSITIONS:
        groups = [one.get(position, (0, 0.0, 0.0)) for one in checked]
        number = sum(one[0] for one in groups)
        if number:
            told, did = (sum(one[part] for one in groups) / number for part in (1, 2))
            print(f"  {f'{league}, {position}':34}  {number:5} {told:6.0f} {did:6.0f}")


def report_fit(fits: Mapping[str, PositionFit]) -> None:
    """The rows `forecast.py` holds, ready to be copied there."""

    def shown(row: Sequence[float]) -> str:
        return f"({', '.join(f'{value:.4f}' for value in row)})"

    for position, found in fits.items():
        print(f'    "{position}": PositionFit(')
        for name in ("rookie_rate", "played", "new", "played_placed", "new_placed"):
            row = getattr(found, name)
            if row is not None:
                print(f"        {name}={shown(row)},")
        print("        later=(")
        for row in found.later:
            print(f"            {shown(row)},")
        print("        ),\n    ),")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--split", type=int, default=2014, help="the first season checked")
    parser.add_argument("--last", type=int, help="the last season read (default: the last played)")
    parser.add_argument("--workers", type=int, default=8, help="seasons checked at a time")
    parser.add_argument("--cache-dir", type=Path, help="where nflverse's files are kept")
    args = parser.parse_args()
    finished = last_finished_season(datetime.now(UTC).astimezone().date())
    last = finished if args.last is None else args.last
    # The later seasons need some to be fitted on before the first season checked.
    earliest = FIRST_ROSTERS + SEASONS_AHEAD + 2
    if not earliest <= args.split < last <= finished:
        parser.error(
            f"--split must be from {earliest} and before --last, which must be {finished} or "
            "earlier, the last season played in full"
        )
    if args.workers < 1:
        parser.error("--workers must be at least 1")
    history = load(FIRST_SEASON, last, args.cache_dir or load_settings().cache_dir / "nflverse")
    held_out = range(args.split, last + 1)
    with ProcessPoolExecutor(args.workers) as pool:
        # The fit on every season is made beside the checks.
        whole = pool.submit(fit_all, history, last)
        checked = list(
            pool.map(check_season, *zip(*((history, one, last) for one in held_out), strict=True))
        )
        fits = whole.result()
    print(
        f"Each season from {held_out[0]} to {held_out[-1]} forecast by a fit on those before it. "
        "Half a point a catch.\nPlain: the order of a player's points a game last season, and no "
        "rookie.\n"
    )
    report_check(checked)
    print(f"\nFitted on the seasons from {FIRST_ROSTERS} to {last}:")
    report_fit(fits)
    print(
        "\nStatistics, rosters and depth charts: nflverse (CC BY 4.0). Player ids: DynastyProcess."
    )


if __name__ == "__main__":
    main()
