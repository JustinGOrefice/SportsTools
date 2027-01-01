# ruff: noqa: T201 - a script whose output is what it prints
"""Measure how predictable an NBA night's leader in points, rebounds and assists is (#190).

DraftKings' King of the Court shares a pool of bonus bets between everyone whose bet was on
the player with the night's most points, rebounds and assists.
`src/sportstools/promos/night_leader.py` gives each player's chance of that from the figure
expected of him and a spread fitted here. This fits the spread on the seasons before --split
and checks the chances on that season and the ones after, which the fit did not see. Then it
fits it again on every season, which is the figure the tool keeps. It prints only totals.

    uv run python scripts/night_leader.py
    uv run python scripts/night_leader.py --paid 2026-12-15=37 --paid 2026-12-22=657

The figure expected of a player here is his own recent average, since past prop lines are not
free to read. So this checks the spread and the chances worked out from it, not the lines the
tool starts from on the night. It also knows who played, which nobody does beforehand.

With --paid, what each backer of a night's leader was paid, it works out how many people
backed him and so how many entered, if they back players as often as they lead. A night with
a tie is left out.

It reads SportsDataverse's ESPN NBA player box scores (CC BY 4.0, "Data: SportsDataverse
(sportsdataverse.org)") from its release, into --data, by default the tool's cache directory.
They are never committed.
"""

import argparse
import math
from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from statistics import fmean, linear_regression

from sportstools.config import load_settings
from sportstools.promos import night_leader
from sportstools.promos.night_leader import lead_chances

RELEASE = "espn_nba_player_boxscores"
URL = (
    "https://github.com/sportsdataverse/sportsdataverse-data/releases/download/"
    "{release}/player_box_{season}.parquet"
)
# ESPN's seasons, by the year each ends.
SEASONS = (2024, 2025, 2026, 2027)
SPLIT = 2026
REGULAR_SEASON = 2
POOL = 1_000_000.0

# A game counts half as much as one HALF_LIFE games later in a player's average. Of 5, 8, 12,
# 18 and 27 games, 8 missed by the least on the seasons before the split.
HALF_LIFE = 8
# What is left of a player's earlier games at the start of a season.
CARRIED = 0.35
# The games a player needs behind him, as weighted, before he has an average.
ENOUGH = 1.5
# A player expected to have less than this is left out: he never leads a night.
FEWEST = 8.0
# A night has this many games at least.
GAMES = 2

BANDS = ((0.0, 0.01), (0.01, 0.025), (0.025, 0.06), (0.06, 0.1), (0.1, 0.2), (0.2, 0.3), (0.3, 1.0))
SLATES = ((2, 3), (4, 5), (6, 8), (9, 15))


@dataclass(frozen=True)
class Line:
    """One player's night: what he had, and his recent average before it."""

    day: date
    season: int
    game: int
    had: int
    average: float | None


@dataclass(frozen=True)
class Fit:
    """What is expected of a player from his average, and how far he lands from it."""

    base: float
    per_point: float
    variance: float
    variance_per_point: float

    def expected(self, average: float) -> float:
        return self.base + self.per_point * average


@dataclass(frozen=True)
class Night:
    """One night: its games, and each player's chance of leading beside whether he did."""

    day: date
    season: int
    games: int
    players: tuple[tuple[float, bool], ...]

    @property
    def leaders(self) -> list[float]:
        return [chance for chance, led in self.players if led]


def fetch(data: Path) -> list[Path]:
    """Each season's box scores. The season in play is downloaded again each time."""
    import httpx  # noqa: PLC0415 - only to download

    paths = []
    for season in SEASONS:
        path = data / RELEASE / f"player_box_{season}.parquet"
        if not path.exists() or season == SEASONS[-1]:
            url = URL.format(release=RELEASE, season=season)
            print(f"Downloading {url}")
            response = httpx.get(url, follow_redirects=True, timeout=120.0)
            response.raise_for_status()
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(response.content)
        paths.append(path)
    return paths


def load(paths: Iterable[Path]) -> list[tuple[date, int, int, int, int]]:
    """Each regular-season line of a player who played, oldest first: the day, the season,
    the game, the player and his points, rebounds and assists."""
    import polars as pl  # noqa: PLC0415 - polars is slow to load

    counted = ["points", "rebounds", "assists"]
    columns = ["game_date", "season", "game_id", "athlete_id", "season_type", "minutes", *counted]
    lines = pl.concat([pl.read_parquet(path, columns=columns) for path in paths])
    lines = lines.filter((pl.col("season_type") == REGULAR_SEASON) & (pl.col("minutes") > 0))
    return (
        lines.with_columns(pl.sum_horizontal(counted).alias("had"))
        .sort("game_date", "game_id", "athlete_id")
        .select("game_date", "season", "game_id", "athlete_id", "had")
        .rows()
    )


def averaged(rows: Iterable[tuple[date, int, int, int, int]]) -> list[Line]:
    """Each line with the player's average before it, his latest games counting most."""
    kept = 0.5 ** (1.0 / HALF_LIFE)
    total: dict[int, float] = defaultdict(float)
    weight: dict[int, float] = defaultdict(float)
    last: dict[int, int] = {}
    lines = []
    for day, season, game, player, had in rows:
        if last.get(player, season) != season:
            total[player] *= CARRIED
            weight[player] *= CARRIED
        last[player] = season
        known = weight[player] > ENOUGH
        lines.append(
            Line(day, season, game, had, total[player] / weight[player] if known else None)
        )
        total[player] = total[player] * kept + had
        weight[player] = weight[player] * kept + 1.0
    return lines


def fitted(lines: Iterable[Line]) -> Fit:
    """What is expected from an average, and the variance around it, each a straight line."""
    pairs = [
        (line.average, float(line.had))
        for line in lines
        if line.average is not None and line.average > FEWEST
    ]
    per_point, base = linear_regression([a for a, _ in pairs], [h for _, h in pairs])
    expected = [base + per_point * average for average, _ in pairs]
    misses = [(had - figure) ** 2 for (_, had), figure in zip(pairs, expected, strict=True)]
    slope, start = linear_regression(expected, misses)
    return Fit(base, per_point, start, slope)


def nights(lines: Iterable[Line], fit: Fit) -> list[Night]:
    """Each of these lines' nights with enough games, with every player's chance of leading
    it, worked out as the tool does but with this fit's spread. It is the slow part, so give
    it only the nights wanted."""
    by_day: dict[date, list[Line]] = defaultdict(list)
    for line in lines:
        by_day[line.day].append(line)
    found = []
    kept = night_leader.VARIANCE, night_leader.VARIANCE_PER_POINT
    night_leader.VARIANCE, night_leader.VARIANCE_PER_POINT = fit.variance, fit.variance_per_point
    try:
        for day, played in sorted(by_day.items()):
            games = len({line.game for line in played})
            if games < GAMES:
                continue
            most = max(line.had for line in played)
            known = [
                (fit.expected(line.average), line.had == most)
                for line in played
                if line.average is not None and line.average > FEWEST
            ]
            chances = lead_chances([figure for figure, _ in known])
            players = tuple((chance, led) for chance, (_, led) in zip(chances, known, strict=True))
            found.append(Night(day, played[0].season, games, players))
    finally:
        night_leader.VARIANCE, night_leader.VARIANCE_PER_POINT = kept
    return found


def checked(found: Sequence[Night]) -> list[str]:
    """How often players led against the chance given them, by band of it and by slate. A tie
    counts each player tied as leading a part of the night."""
    unknown = sum(not night.leaders for night in found)
    lines = [f"  {len(found)} nights; on {unknown} the leader had no average yet"]
    for low, high in BANDS:
        each = [
            (chance, 1.0 / len(night.leaders) if led else 0.0)
            for night in found
            for chance, led in night.players
            if low <= chance < high
        ]
        expected = sum(chance for chance, _ in each)
        error = math.sqrt(sum(chance * (1.0 - chance) for chance, _ in each))
        led = sum(part for _, part in each)
        off = (led - expected) / error if error else 0.0
        lines.append(
            f"  {low:6.1%} to {high:6.1%}: {len(each):6,} players, {expected:6.1f} expected to "
            f"lead, {led:6.1f} did ({off:+.1f} errors)"
        )
    for fewest, most in SLATES:
        slate = [night for night in found if fewest <= night.games <= most]
        if not slate:
            continue
        likeliest = [max(night.players) for night in slate]
        lines.append(
            f"  {fewest} to {most} games: {len(slate)} nights, the likeliest player given "
            f"{fmean(chance for chance, _ in likeliest):.0%} and led "
            f"{fmean(led for _, led in likeliest):.0%}"
        )
    return lines


def crowd(found: Iterable[Night], paid: dict[date, float], pool: float) -> list[str]:
    """How many people entered each night with a reported share, and how the number who backed
    the leader goes with his chance: 1 when they back players as often as they lead."""
    points = []
    lines = []
    for night in found:
        if night.day not in paid or len(night.leaders) != 1:
            continue
        (chance,) = night.leaders
        backers = pool / paid[night.day]
        points.append((math.log(chance), math.log(backers)))
        lines.append(
            f"  {night.day}: {night.games} games, the leader given {chance:.1%}, backed by "
            f"{backers:,.0f}, so {backers / chance:,.0f} entered"
        )
    if len(points) > GAMES:
        slope, start = linear_regression([x for x, _ in points], [y for _, y in points])
        centre = fmean(x for x, _ in points)
        left = sum((y - start - slope * x) ** 2 for x, y in points) / (len(points) - 2)
        error = math.sqrt(left / sum((x - centre) ** 2 for x, _ in points))
        entered = math.exp(fmean(y - x for x, y in points))
        lines += [
            f"  Backers go as the chance to the power {slope:.2f} +- {error:.2f}",
            f"  Entered on a typical night: {entered:,.0f}",
        ]
    return lines


def described(fit: Fit) -> str:
    return (
        f"expected = {fit.base:.2f} + {fit.per_point:.3f} x average, variance = "
        f"{fit.variance:.1f} + {fit.variance_per_point:.2f} x expected"
    )


def paid_on(text: str) -> tuple[date, float]:
    """A night's reported share, as DAY=DOLLARS."""
    day, _, dollars = text.partition("=")
    return date.fromisoformat(day), float(dollars)


def main() -> None:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n", 1)[0])
    parser.add_argument("--data", type=Path, help="where the box scores are kept")
    parser.add_argument("--split", type=int, default=SPLIT, help="the first season checked on")
    parser.add_argument("--paid", type=paid_on, action="append", default=[], metavar="DAY=DOLLARS")
    parser.add_argument("--pool", type=float, default=POOL, help="the pool on those nights")
    given = parser.parse_args()

    lines = averaged(load(fetch(given.data or load_settings().cache_dir)))
    before = fitted(line for line in lines if line.season < given.split)
    print(f"Fitted before {given.split}: {described(before)}")
    found = nights([line for line in lines if line.season >= given.split], before)
    print(f"Checked on {given.split} and after, which the fit did not see:")
    print("\n".join(checked(found)))
    whole = fitted(lines)
    print(f"Fitted on every season, which the tool keeps: {described(whole)}")
    if given.paid:
        paid = dict(given.paid)
        reported = nights([line for line in lines if line.day in paid], whole)
        print("The nights with a reported share:")
        print("\n".join(crowd(reported, paid, given.pool)))


if __name__ == "__main__":
    main()
