# ruff: noqa: T201 - a script whose output is what it prints
"""Check the later-season values and the stash margin against past NFL seasons (issue #1).

For each season it fits the age curves on the seasons before it only, values the players
near the starters at a week of that season with the later-value code `sportstools values`
uses, and sets what each was projected to add in the seasons after it against what he did
add. Nothing here reads a fantasy league: it uses nflverse's public player statistics
(CC BY 4.0), which `sportstools age-curves` downloads too, and prints only totals, never a
player.

    uv run python scripts/backtest_stash.py                         # week 8, five seasons on
    uv run python scripts/backtest_stash.py --week 4 --ahead 3
    uv run python scripts/backtest_stash.py --first 2005 --last 2020 --held-out-from 2016
    uv run python scripts/backtest_stash.py --rate both --ahead 3 --last 2022
    uv run python scripts/backtest_stash.py --without-spread        # as before 2026-12-27

The league it stands in for has 12 teams starting 12 quarterbacks, 30 running backs, 42
receivers, 12 tight ends and 12 kickers, so the replacement player at a position is the
one ranked just past those, by points a game at the week. What a player added in a later
season is his points a team game over that replacement rate, for every game, or nothing. The
table by rank also has what he added in the games he played alone, which is how the values
count him: a team starts someone else in the games he misses.

Kickers are valued without the spread the tool counts for them, which goes by how far their
projections moved and not by these scores: `kicker_spread.py` checks theirs.

--without-spread values the players on their carried rates alone, as the values did until the
spread around them was counted. The spread makes every edge larger, so set the two side by side
at margins that leave about as many pairs, not at the same margin.

--rate says which points a game each player is valued from:

- season: his games so far this season blended with last season's rate, worth four games.
- usage: what `sportstools values` starts from, the usage model's projections for the weeks
  left, averaged. The model sees only what was known after the week: the games up to it, and
  the betting lines and the injury report of the week after it. The players on injured
  reserve are not known here, so their chances are not handed to teammates.
- both: the same tables for each, on the same seasons, and then the pairs of players at one
  position that the two rates put in opposite orders, with how often the season-long rate
  was right.

The usage model reads snap counts in the season valued and the one before it, and nflverse
has them from 2013: its file for 2012 has no rows. The model was fitted on 2013 to 2019. So
with it the first season valued is 2014, and the seasons after 2019 are the ones that grade it
fairly.

A stash is a pair of players ranked between half and all of the starters (the free agent)
and between half and twice the starters (the drop), where the free agent's projected later
value is above the drop's. For each margin it prints how many such pairs have a projected
edge of at least that much and how many free agents they come from, the share in which the
free agent did add more after the season than the drop, with a 90% range from resampling
whole seasons, the share in which he added less, and the projected and actual edge on average.
In the rest the two added the same, nearly always nothing. One free agent is in a pair with
every drop, so a share that rests on a few of them says little, however many pairs it has and
however narrow the range from a few seasons. The seasons up to --held-out-from are the ones
the margin is chosen on; the later ones check it.
"""

import argparse
import math
import random
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from itertools import combinations
from pathlib import Path

from sportstools.projections.model import FITTED_SEASONS, UsageModel
from sportstools.projections.nflverse import (
    INJURY_CHANGED,
    INJURY_COLUMNS,
    PLAYER_COLUMNS,
    POSITION_NAMES,
    SCHEDULE_COLUMNS,
    SNAP_COLUMNS,
    SNAP_FIRST_SEASON,
    STAT_FRAME_COLUMNS,
    Row,
    SnapKey,
    build_dataset,
    snap_shares,
    stat_line,
)
from sportstools.values.ages import (
    HALF_PPR,
    AgeCurve,
    SeasonLine,
    birth_dates,
    curves,
    fit,
    season_games,
    season_lines,
)
from sportstools.values.fit import FIRST_SEASON, last_finished_season
from sportstools.values.worth import Later, later_value

STARTERS = {"QB": 12, "RB": 30, "WR": 42, "TE": 12, "K": 12}
# Last season's rate counts as this many games of this season's.
PRIOR_GAMES = 4.0
RESAMPLES = 1000
MARGINS = (0, 17, 30, 40, 50, 60, 70, 80, 100)
# The players ranked between these multiples of the starters, as a share of the starters.
RANK_BINS = ((0.0, 0.5), (0.5, 1.0), (1.0, 2.0))

SEASON, USAGE, BOTH = "season", "usage", "both"
# Each rate, as the end of "Valued from ...".
RATE_NAMES = {
    SEASON: "the season-long rate",
    USAGE: "the usage model's rate, which `sportstools values` starts from",
}
# The first and last seasons valued and the first held out, for each choice of rate. The
# usage model needs snap counts in the season valued and the one before it, and the seasons
# after the ones it was fitted on are held out.
DEFAULT_SEASONS = {SEASON: (2005, 2020, 2016)}
USAGE_FIRST_SEASON = SNAP_FIRST_SEASON + 1
USAGE_SEASONS = (USAGE_FIRST_SEASON, 2020, FITTED_SEASONS[1] + 1)

Weekly = Mapping[tuple[str, int], Mapping[int, float]]
# Each player's points a game, by nflverse id.
Rates = Mapping[str, float]


@dataclass(frozen=True)
class Valued:
    season: int
    position: str
    player_id: str
    # His rank at the position, as a share of the starters: 0 is the best, 1 the replacement.
    rank: float
    projected: float
    actual: float
    # What he added counting only the games he played.
    in_games: float = 0.0


@dataclass(frozen=True)
class Pair:
    season: int
    projected: float
    actual: float
    # The free agent's nflverse id, for a stash.
    free_agent: str | None = None


@dataclass(frozen=True)
class Past:
    """What was scored in past seasons."""

    # Every player's regular seasons.
    lines: Sequence[SeasonLine]
    # His points in each week, by nflverse id and season.
    weekly: Weekly


def load(first: int, last: int, cache_dir: Path) -> Past:
    """Every player's regular seasons and his points in each week, from nflverse."""
    import nflreadpy  # noqa: PLC0415 - slow to load
    from nflreadpy.config import update_config  # noqa: PLC0415

    update_config(cache_mode="filesystem", cache_dir=cache_dir)
    births = birth_dates(
        nflreadpy.load_players().select("gsis_id", "birth_date").iter_rows(named=True)
    )
    stats = nflreadpy.load_player_stats(list(range(first, last + 1))).select(STAT_FRAME_COLUMNS)
    rows = [row for row in stats.iter_rows(named=True) if row.get("season_type") == "REG"]
    weekly: defaultdict[tuple[str, int], dict[int, float]] = defaultdict(dict)
    for row in rows:
        raw = str(row.get("position"))
        position = POSITION_NAMES.get(raw, raw)
        key = (str(row["player_id"]), int(row["season"]))
        weekly[key][int(row["week"])] = HALF_PPR.points(stat_line(row, position))
    return Past(season_lines(rows, births), weekly)


@dataclass(frozen=True)
class GameRows:
    """What the usage model reads for a season and the one before it, as nflverse gives it."""

    stats: Sequence[Row]
    schedule: Sequence[Row]
    snaps: Mapping[SnapKey, float]
    injuries: Sequence[Row]


def load_games(season: int, cache_dir: Path) -> GameRows:
    """The statistics, schedule, snap counts and injury reports the usage model reads to
    project `season`, from nflverse."""
    import nflreadpy  # noqa: PLC0415 - slow to load
    from nflreadpy.config import update_config  # noqa: PLC0415

    update_config(cache_mode="filesystem", cache_dir=cache_dir)
    window = [season - 1, season]
    stats = nflreadpy.load_player_stats(window).select(STAT_FRAME_COLUMNS)
    schedule = nflreadpy.load_schedules(window).select(SCHEDULE_COLUMNS)
    snaps = nflreadpy.load_snap_counts(window).select(SNAP_COLUMNS)
    players = nflreadpy.load_players().select(PLAYER_COLUMNS)
    injuries = nflreadpy.load_injuries(window)
    changed = [INJURY_CHANGED] if INJURY_CHANGED in injuries.columns else []
    injuries = injuries.select([*INJURY_COLUMNS, *changed])
    return GameRows(
        list(stats.iter_rows(named=True)),
        list(schedule.iter_rows(named=True)),
        snap_shares(snaps.iter_rows(named=True), players.iter_rows(named=True)),
        list(injuries.iter_rows(named=True)),
    )


def _when(row: Row) -> tuple[int, int]:
    """The season and week of a row. Some of nflverse's files hold them as decimals."""
    return int(float(str(row["season"]))), int(float(str(row["week"])))


def _then_known(row: Row, next_week: tuple[int, int]) -> Row:
    """A game without its betting lines when it is after `next_week`, because those were
    not out yet."""
    lines = {} if _when(row) <= next_week else {"spread_line": None, "total_line": None}
    return {**row, **lines}


def usage_rates(season: int, week: int, rows: GameRows) -> dict[str, float]:
    """Each player's points a game after `week` of `season` as `sportstools values` would
    have started from: the usage model's projections for the weeks left, averaged.

    The weeks left run to the last week most leagues play: week 17, or 16 when a season had
    16 games. A bye counts nothing either way.
    """
    after = (season, week + 1)
    stats = [row for row in rows.stats if _when(row) < after]
    # The model reads Sleeper's ids, and older players have none, so each gets a stand-in.
    players = sorted({str(row["player_id"]) for row in stats})
    dataset = build_dataset(
        stats,
        [_then_known(row, after) for row in rows.schedule],
        [{"gsis_id": player, "sleeper_id": number} for number, player in enumerate(players)],
        rows.snaps,
        injury_rows=[row for row in rows.injuries if _when(row) <= after],
    )
    model = UsageModel(dataset)
    projected: defaultdict[str, list[float]] = defaultdict(list)
    for later_week in range(week + 1, season_games(season) + 1):
        for stand_in, projection in model.project_week(season, later_week).items():
            projected[players[int(stand_in)]].append(HALF_PPR.points(projection.stats))
    return {player: sum(points) / len(points) for player, points in projected.items()}


def season_rates(season: int, week: int, past: Past) -> Rates:
    """The points a game of each player with a game by `week` of `season`: his games so far,
    with last season's rate as `PRIOR_GAMES` more."""
    before = {line.player_id: line for line in past.lines if line.season == season - 1}
    rates = {}
    for (player_id, played), weeks in past.weekly.items():
        so_far = [points for number, points in weeks.items() if number <= week]
        if played != season or not so_far:
            continue
        last = before.get(player_id)
        prior = (PRIOR_GAMES * last.rate, PRIOR_GAMES) if last else (0.0, 0.0)
        rates[player_id] = (sum(so_far) + prior[0]) / (len(so_far) + prior[1])
    return rates


def actual_later(points: Mapping[int, float], season: int, ahead: int, replacement: float) -> float:
    """What a player added over the replacement rate in the seasons after `season`."""
    total = 0.0
    for later in range(season + 1, season + ahead + 1):
        games = season_games(later)
        total += max(points.get(later, 0.0) / games - replacement, 0.0) * games
    return total


def added_in_games(
    weekly: Weekly, player_id: str, season: int, ahead: int, replacement: float
) -> float:
    """What a player added over the replacement rate in the seasons after `season`, in the games
    he played."""
    played = [weekly.get((player_id, later), {}) for later in range(season + 1, season + ahead + 1)]
    return sum(max(sum(weeks.values()) - replacement * len(weeks), 0.0) for weeks in played)


def value_season(
    season: int,
    ahead: int,
    past: Past,
    found: Mapping[str, AgeCurve],
    rates: Rates,
) -> tuple[list[Valued], list[Pair]]:
    """Every player near the starters by `rates`, his points a game at a week of `season`,
    with his projected and actual value in the `ahead` seasons after it, and the stash pairs
    among them."""
    totals: defaultdict[str, dict[int, float]] = defaultdict(dict)
    for (player_id, played), weeks in past.weekly.items():
        totals[player_id][played] = sum(weeks.values())
    pools: defaultdict[str, list[tuple[float, str, int]]] = defaultdict(list)
    for line in past.lines:
        if line.season == season and line.player_id in rates:
            pools[line.position].append((rates[line.player_id], line.player_id, line.age))
    valued: list[Valued] = []
    pairs: list[Pair] = []
    later = Later(season, {}, found, cap=ahead)
    for position, players in pools.items():
        # The league starts no individual defenders, though they have age curves.
        starters = STARTERS.get(position)
        if starters is None or position not in found or len(players) <= 2 * starters:
            continue
        players.sort(reverse=True)
        replacement = players[starters][0]
        worth: dict[str, Valued] = {}
        for rank, (rate, player_id, age) in enumerate(players[: 2 * starters]):
            projected = later_value(rate, age, found[position], replacement, later).points
            actual = actual_later(totals[player_id], season, ahead, replacement)
            in_games = added_in_games(past.weekly, player_id, season, ahead, replacement)
            worth[player_id] = Valued(
                season, position, player_id, rank / starters, projected, actual, in_games
            )
        valued.extend(worth.values())
        free = [player_id for _, player_id, _ in players[starters // 2 : starters]]
        drops = [player_id for _, player_id, _ in players[starters // 2 : 2 * starters]]
        for target in free:
            for drop in drops:
                edge = worth[target].projected - worth[drop].projected
                if target != drop and edge > 0:
                    more = worth[target].actual - worth[drop].actual
                    pairs.append(Pair(season, edge, more, target))
    return valued, pairs


def opposite_orders(season_long: Sequence[Valued], usage: Sequence[Valued]) -> list[Pair]:
    """The pairs of players at one position that the two rates put in opposite orders by
    later value, both near the starters by each rate.

    Each pair is put the season-long rate's way round, so it was right where the first
    player did add more. `projected` is how far apart the rates are on the pair: one's edge
    for the first player and the other's for the second, together. Both go by what the
    players added over the season-long rate's replacement player.
    """
    other = {(item.season, item.player_id): item for item in usage}
    by_pool: defaultdict[tuple[int, str], list[tuple[Valued, Valued]]] = defaultdict(list)
    for item in season_long:
        if (match := other.get((item.season, item.player_id))) is not None:
            by_pool[(item.season, item.position)].append((item, match))
    pairs = []
    for (season, _), pool in by_pool.items():
        for (first, first_usage), (second, second_usage) in combinations(pool, 2):
            edge = first.projected - second.projected
            against = second_usage.projected - first_usage.projected
            if edge * against <= 0:
                continue
            actual = first.actual - second.actual
            pairs.append(Pair(season, abs(edge) + abs(against), actual if edge > 0 else -actual))
    return pairs


def win_range(pairs: Sequence[Pair], margin: float) -> tuple[float, float]:
    """A 90% range for the share of pairs that paid off, resampling whole seasons. Not a
    number when they all fall in one season, which has no other to be drawn against."""
    by_season: defaultdict[int, list[Pair]] = defaultdict(list)
    for pair in pairs:
        by_season[pair.season].append(pair)
    seasons = sorted(by_season)
    counted = {pair.season for pair in pairs if pair.projected >= margin}
    if len(counted) < 2:  # noqa: PLR2004 - a range needs two
        return float("nan"), float("nan")
    rng = random.Random(0)  # noqa: S311 - resampling, not security
    shares = []
    for _ in range(RESAMPLES):
        drawn = [pair for _ in seasons for pair in by_season[rng.choice(seasons)]]
        kept = [pair for pair in drawn if pair.projected >= margin]
        if kept:
            shares.append(sum(pair.actual > 0 for pair in kept) / len(kept))
    shares.sort()
    return shares[int(0.05 * len(shares))], shares[int(0.95 * len(shares))]


def shown_range(pairs: Sequence[Pair], margin: float) -> str:
    low, high = win_range(pairs, margin)
    return "one season  " if math.isnan(low) else f"{low:.2f} to {high:.2f}"


def report(
    name: str, valued: Sequence[Valued], pairs: Sequence[Pair], margins: Sequence[int]
) -> None:
    print(f"\n{name}")
    print("  Ranks (x starters)  Players  Projected  Actual  In games played")
    for low, high in RANK_BINS:
        found = [item for item in valued if low <= item.rank < high]
        if found:
            projected = sum(item.projected for item in found) / len(found)
            actual = sum(item.actual for item in found) / len(found)
            in_games = sum(item.in_games for item in found) / len(found)
            print(
                f"  {low:.1f} to {high:.1f}          {len(found):7}"
                f"  {projected:9.1f}  {actual:6.1f}  {in_games:15.1f}"
            )
    print("  Margin  Pairs  Free agents  Paid off  90% range     Lost  Projected  Actual")
    for margin in margins:
        kept = [pair for pair in pairs if pair.projected >= margin]
        if not kept:
            continue
        share = sum(pair.actual > 0 for pair in kept) / len(kept)
        lost = sum(pair.actual < 0 for pair in kept) / len(kept)
        projected = sum(pair.projected for pair in kept) / len(kept)
        actual = sum(pair.actual for pair in kept) / len(kept)
        free = len({(pair.season, pair.free_agent) for pair in kept})
        print(
            f"  {margin:6}  {len(kept):5}  {free:11}  {share:8.2f}  {shown_range(pairs, margin)}"
            f"  {lost:4.2f}  {projected:9.1f}  {actual:6.1f}"
        )


def report_opposite(name: str, pairs: Sequence[Pair], margins: Sequence[int]) -> None:
    print(f"\n{name}")
    print("  Apart   Pairs  Level  Season-long right  90% range")
    decided = [pair for pair in pairs if pair.actual != 0]
    for margin in margins:
        kept = [pair for pair in pairs if pair.projected >= margin]
        told = [pair for pair in decided if pair.projected >= margin]
        if not told:
            continue
        right = sum(pair.actual > 0 for pair in told) / len(told)
        print(
            f"  {margin:5}  {len(kept):6}  {len(kept) - len(told):5}  {right:17.2f}"
            f"  {shown_range(decided, margin)}"
        )


def _seasons(parser: argparse.ArgumentParser, args: argparse.Namespace) -> tuple[int, int, int]:
    """The first and last seasons valued and the first held out, checked."""
    defaults = DEFAULT_SEASONS.get(args.rate, USAGE_SEASONS)
    chosen = (args.first, args.last, args.held_out_from)
    first, last, held_out = (
        default if value is None else value for value, default in zip(chosen, defaults, strict=True)
    )
    finished = last_finished_season(datetime.now(UTC).astimezone().date())
    if args.ahead < 1:
        parser.error("--ahead must be at least 1")
    if first <= FIRST_SEASON:
        parser.error(f"--first must be after {FIRST_SEASON}, so the curves have a season to fit")
    if last < first:
        parser.error("--last must not be before --first")
    if last + args.ahead > finished:
        parser.error(
            f"--last plus --ahead must be at most {finished}, the last season played in full"
        )
    if args.rate != SEASON and first < USAGE_FIRST_SEASON:
        parser.error(
            f"--first must be {USAGE_FIRST_SEASON} or later with the usage model's rate, which "
            f"reads snap counts in the season before too: nflverse has them from "
            f"{SNAP_FIRST_SEASON}"
        )
    if args.rate != SEASON and held_out != USAGE_SEASONS[2]:
        parser.error(
            f"--held-out-from is always {USAGE_SEASONS[2]} with the usage model's rate, which was "
            f"fitted on {FITTED_SEASONS[0]} to {FITTED_SEASONS[1]}"
        )
    if args.rate != SEASON and not 1 <= args.week < season_games(first):
        parser.error("--week must leave a week to project with the usage model's rate")
    return first, last, held_out


@dataclass
class Graded:
    """The players valued with one rate and the stash pairs among them, over some seasons."""

    valued: list[Valued]
    pairs: list[Pair]


def value_seasons(
    seasons: Iterable[int], args: argparse.Namespace, past: Past
) -> dict[str, dict[int, Graded]]:
    """Each season valued with each rate asked for, by rate and season."""
    kinds = (SEASON, USAGE) if args.rate == BOTH else (args.rate,)
    graded: dict[str, dict[int, Graded]] = {kind: {} for kind in kinds}
    for season in seasons:
        found = curves(fit([line for line in past.lines if line.season < season]))
        if args.without_spread:
            found = {position: replace(curve, spreads=()) for position, curve in found.items()}
        rates = {SEASON: season_rates(season, args.week, past)}
        if USAGE in kinds:
            projected = usage_rates(season, args.week, load_games(season, args.cache_dir))
            # The same players for each rate: those with a game this season by the week.
            rates[USAGE] = {
                player: rate for player, rate in projected.items() if player in rates[SEASON]
            }
        for kind in kinds:
            result = value_season(season, args.ahead, past, found, rates[kind])
            graded[kind][season] = Graded(*result)
        counts = "; ".join(
            f"{len(graded[kind][season].valued)} players, {len(graded[kind][season].pairs)} pairs"
            for kind in kinds
        )
        print(f"{season}: {counts}")
    return graded


def gather(graded: Mapping[int, Graded], seasons: Iterable[int]) -> Graded:
    """The players and pairs of the seasons among `seasons`, together."""
    kept = [graded[season] for season in seasons if season in graded]
    return Graded(
        [item for one in kept for item in one.valued], [pair for one in kept for pair in one.pairs]
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--week", type=int, default=8, help="the week the players are valued at")
    parser.add_argument("--ahead", type=int, default=5, help="the later seasons counted")
    parser.add_argument(
        "--rate", choices=(SEASON, USAGE, BOTH), default=SEASON, help="the rate valued from"
    )
    parser.add_argument(
        "--first",
        type=int,
        help=f"the first season valued: 2005, or {USAGE_FIRST_SEASON} with the usage model",
    )
    parser.add_argument("--last", type=int, help="the last season valued (default 2020)")
    parser.add_argument(
        "--held-out-from",
        type=int,
        help="the first held-out season: 2016, or 2020 with the usage model",
    )
    parser.add_argument(
        "--without-spread",
        action="store_true",
        help="value the players on their carried rates alone",
    )
    parser.add_argument(
        "--margins", default=",".join(map(str, MARGINS)), help="comma-separated margins"
    )
    parser.add_argument(
        "--cache-dir", type=Path, default=Path.home() / ".cache" / "sportstools" / "nflverse"
    )
    args = parser.parse_args()
    first, last, held_out = _seasons(parser, args)
    past = load(FIRST_SEASON, last + args.ahead, args.cache_dir)
    margins = [int(margin) for margin in args.margins.split(",")]
    graded = value_seasons(range(first, last + 1), args, past)
    print(
        f"\nWeek {args.week}, {args.ahead} seasons on; curves fitted on {FIRST_SEASON} to the "
        "season before each one."
    )
    chosen = "margin chosen" if args.rate == SEASON else "usage model fitted"
    spans = {
        f"Seasons {seasons[0]} to {seasons[-1]} ({what})": seasons
        for seasons, what in (
            (range(first, min(held_out, last + 1)), f"{chosen} on these"),
            (range(max(first, held_out), last + 1), "held out"),
        )
        if seasons
    }
    for kind, by_season in graded.items():
        if len(graded) > 1 or kind != SEASON:
            print(f"\nValued from {RATE_NAMES[kind]}.")
        for name, seasons in spans.items():
            found = gather(by_season, seasons)
            report(name, found.valued, found.pairs, margins)
    if args.rate == BOTH:
        print(
            "\nWhere the two rates put a pair of players at one position in opposite orders, by how"
            "\nfar apart they are on the pair: how often the season-long rate had the better player"
            "\nfirst. The usage model's rate had him first in the rest, apart from the level pairs,"
            "\nwhose players added the same, most often nothing."
        )
        for name, seasons in spans.items():
            valued = [gather(graded[kind], seasons).valued for kind in (SEASON, USAGE)]
            report_opposite(name, opposite_orders(*valued), margins)


if __name__ == "__main__":
    main()
