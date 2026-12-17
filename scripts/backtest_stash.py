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

The league it stands in for has 12 teams starting 12 quarterbacks, 30 running backs, 42
receivers, 12 tight ends and 12 kickers, so the replacement player at a position is the
one ranked just past those, by points a game so far. A player's rate at the week blends his
games so far with last season's rate, worth four games. What he added in a later season is
his points a team game over that replacement rate, for every game, or nothing.

A stash is a pair of players ranked between half and all of the starters (the free agent)
and between half and twice the starters (the drop), where the free agent's projected later
value is above the drop's. For each margin it prints how many such pairs have a projected
edge of at least that much, the share in which the free agent did add more after the
season than the drop, with a 90% range from resampling whole seasons, and the projected
and actual edge on average. The seasons up to --held-out-from are the ones the margin is
chosen on; the later ones check it.
"""

import argparse
import random
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from sportstools.projections.nflverse import POSITION_NAMES, STAT_FRAME_COLUMNS, stat_line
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
MARGINS = (0, 10, 17, 20, 22, 25, 30, 40, 50)
# The players ranked between these multiples of the starters, as a share of the starters.
RANK_BINS = ((0.0, 0.5), (0.5, 1.0), (1.0, 2.0))

Weekly = Mapping[tuple[str, int], Mapping[int, float]]


@dataclass(frozen=True)
class Valued:
    season: int
    position: str
    player_id: str
    # His rank at the position, as a share of the starters: 0 is the best, 1 the replacement.
    rank: float
    projected: float
    actual: float


@dataclass(frozen=True)
class Pair:
    season: int
    projected: float
    actual: float


def load(first: int, last: int, cache_dir: Path) -> tuple[list[SeasonLine], Weekly]:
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
    return season_lines(rows, births), weekly


def actual_later(points: Mapping[int, float], season: int, ahead: int, replacement: float) -> float:
    """What a player added over the replacement rate in the seasons after `season`."""
    total = 0.0
    for later in range(season + 1, season + ahead + 1):
        games = season_games(later)
        total += max(points.get(later, 0.0) / games - replacement, 0.0) * games
    return total


@dataclass(frozen=True)
class Setting:
    week: int
    ahead: int


def value_season(
    season: int,
    setting: Setting,
    lines: Sequence[SeasonLine],
    weekly: Weekly,
    found: Mapping[str, AgeCurve],
) -> tuple[list[Valued], list[Pair]]:
    """Every player near the starters at `setting.week` of `season`, with his projected and
    actual later value, and the stash pairs among them."""
    week, ahead = setting.week, setting.ahead
    by_key = {(line.player_id, line.season): line for line in lines}
    totals: defaultdict[str, dict[int, float]] = defaultdict(dict)
    for (player_id, played), weeks in weekly.items():
        totals[player_id][played] = sum(weeks.values())
    pools: defaultdict[str, list[tuple[float, str, int]]] = defaultdict(list)
    for (player_id, played), weeks in weekly.items():
        line = by_key.get((player_id, played))
        so_far = [points for number, points in weeks.items() if number <= week]
        if played != season or line is None or not so_far:
            continue
        before = by_key.get((player_id, season - 1))
        prior = (PRIOR_GAMES * before.rate, PRIOR_GAMES) if before else (0.0, 0.0)
        rate = (sum(so_far) + prior[0]) / (len(so_far) + prior[1])
        pools[line.position].append((rate, player_id, line.age))
    valued: list[Valued] = []
    pairs: list[Pair] = []
    later = Later(season, {}, found, cap=ahead)
    for position, players in pools.items():
        starters = STARTERS[position]
        if position not in found or len(players) <= 2 * starters:
            continue
        players.sort(reverse=True)
        replacement = players[starters][0]
        worth: dict[str, Valued] = {}
        for rank, (rate, player_id, age) in enumerate(players[: 2 * starters]):
            projected = later_value(rate, age, found[position], replacement, later).points
            actual = actual_later(totals[player_id], season, ahead, replacement)
            worth[player_id] = Valued(
                season, position, player_id, rank / starters, projected, actual
            )
        valued.extend(worth.values())
        free = [player_id for _, player_id, _ in players[starters // 2 : starters]]
        drops = [player_id for _, player_id, _ in players[starters // 2 : 2 * starters]]
        for target in free:
            for drop in drops:
                edge = worth[target].projected - worth[drop].projected
                if target != drop and edge > 0:
                    pairs.append(Pair(season, edge, worth[target].actual - worth[drop].actual))
    return valued, pairs


def win_range(pairs: Sequence[Pair], margin: float) -> tuple[float, float]:
    """A 90% range for the share of pairs that paid off, resampling whole seasons."""
    by_season: defaultdict[int, list[Pair]] = defaultdict(list)
    for pair in pairs:
        by_season[pair.season].append(pair)
    seasons = sorted(by_season)
    rng = random.Random(0)  # noqa: S311 - resampling, not security
    shares = []
    for _ in range(RESAMPLES):
        drawn = [pair for _ in seasons for pair in by_season[rng.choice(seasons)]]
        kept = [pair for pair in drawn if pair.projected >= margin]
        if kept:
            shares.append(sum(pair.actual > 0 for pair in kept) / len(kept))
    shares.sort()
    if not shares:
        return float("nan"), float("nan")
    return shares[int(0.05 * len(shares))], shares[int(0.95 * len(shares))]


def report(
    name: str, valued: Sequence[Valued], pairs: Sequence[Pair], margins: Sequence[int]
) -> None:
    print(f"\n{name}")
    print("  Ranks (x starters)  Players  Projected  Actual")
    for low, high in RANK_BINS:
        found = [item for item in valued if low <= item.rank < high]
        if found:
            projected = sum(item.projected for item in found) / len(found)
            actual = sum(item.actual for item in found) / len(found)
            print(
                f"  {low:.1f} to {high:.1f}          {len(found):7}"
                f"  {projected:9.1f}  {actual:6.1f}"
            )
    print("  Margin  Pairs  Paid off  90% range    Projected  Actual")
    for margin in margins:
        kept = [pair for pair in pairs if pair.projected >= margin]
        if not kept:
            continue
        share = sum(pair.actual > 0 for pair in kept) / len(kept)
        low, high = win_range(pairs, margin)
        projected = sum(pair.projected for pair in kept) / len(kept)
        actual = sum(pair.actual for pair in kept) / len(kept)
        print(
            f"  {margin:6}  {len(kept):5}  {share:8.2f}  {low:.2f} to {high:.2f}"
            f"  {projected:9.1f}  {actual:6.1f}"
        )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--week", type=int, default=8, help="the week the players are valued at")
    parser.add_argument("--ahead", type=int, default=5, help="the later seasons counted")
    parser.add_argument("--first", type=int, default=2005, help="the first season valued")
    parser.add_argument("--last", type=int, default=2020, help="the last season valued")
    parser.add_argument("--held-out-from", type=int, default=2016, help="the first held-out season")
    parser.add_argument(
        "--margins", default=",".join(map(str, MARGINS)), help="comma-separated margins"
    )
    parser.add_argument(
        "--cache-dir", type=Path, default=Path.home() / ".cache" / "sportstools" / "nflverse"
    )
    args = parser.parse_args()
    last_data = args.last + args.ahead
    finished = last_finished_season(datetime.now(UTC).astimezone().date())
    if args.ahead < 1:
        parser.error("--ahead must be at least 1")
    if args.first <= FIRST_SEASON:
        parser.error(f"--first must be after {FIRST_SEASON}, so the curves have a season to fit")
    if args.last < args.first:
        parser.error("--last must not be before --first")
    if last_data > finished:
        parser.error(
            f"--last plus --ahead must be at most {finished}, the last season played in full"
        )
    lines, weekly = load(FIRST_SEASON, last_data, args.cache_dir)
    margins = [int(margin) for margin in args.margins.split(",")]
    fitted: tuple[list[Valued], list[Pair]] = ([], [])
    held: tuple[list[Valued], list[Pair]] = ([], [])
    for season in range(args.first, args.last + 1):
        found = curves(fit([line for line in lines if line.season < season]))
        setting = Setting(args.week, args.ahead)
        valued, pairs = value_season(season, setting, lines, weekly, found)
        into = held if season >= args.held_out_from else fitted
        into[0].extend(valued)
        into[1].extend(pairs)
        print(f"{season}: {len(valued)} players, {len(pairs)} pairs")
    print(
        f"\nWeek {args.week}, {args.ahead} seasons on; curves fitted on {FIRST_SEASON} to the "
        "season before each one."
    )
    report(
        f"Seasons {args.first} to {args.held_out_from - 1} (margin chosen on these)",
        *fitted,
        margins,
    )
    report(f"Seasons {args.held_out_from} to {args.last} (held out)", *held, margins)


if __name__ == "__main__":
    main()
