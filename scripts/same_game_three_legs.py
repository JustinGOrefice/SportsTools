# ruff: noqa: T201 - a script whose output is what it prints
"""Measure how a game's moneyline, spread and total go together in the NFL (issue #127).

`sportstools promos` lists three-leg same-game parlays: a game's moneyline, its spread and
its total. The moneyline and the spread are both won on the margin, so together they win
where both lines are cleared: the favourite's moneyline with its spread wins when it
covers, the underdog's moneyline with its points wins when it wins, and the favourite's
moneyline with the underdog's points wins when the favourite wins by less than the
points. That splits the margin three ways, and the total splits the points two ways, so
every three-leg parlay that can win is one of six cells. The tool counts each cell's
chance from the books' chances for the legs, with the margin and the points linked as
`SIDE_TOTAL_LINKS` has it for the NFL, in `src/sportstools/promos/same_game.py`.

This checks that on nflverse's public schedules (CC BY 4.0), with the closing lines and
prices they carry, from --first to --last. It fits the link on the seasons up to --split
and checks it on the seasons after, which it did not see. It prints only totals, never a
game.

    uv run python scripts/same_game_three_legs.py
    uv run python scripts/same_game_three_legs.py --first 2006 --last 2025 --split 2015

A game is left out when its spread is on a whole number, as the tool leaves out, when
either team's moneyline, spread or the total has no line or price, or when the game is a
tie or the total lands on its line, since a pushed leg drops out of the parlay. Each
two-way market's margin is taken out by the power method, as the tool does.
"""

import argparse
import math
from collections.abc import Sequence
from dataclasses import dataclass

from sportstools.odds.maths import decimal_from_american, fair_probabilities
from sportstools.promos.copula import rectangle

FIRST = 2006  # nflverse's schedules carry moneylines from 2006.
LAST = 2025
SPLIT = 2015
SPREAD_BANDS = ((0.0, 3.5), (3.5, 7.0), (7.0, math.inf))
# The region of the margin each three-leg parlay wins on, from the favourite's side.
REGIONS = ("underdog wins", "favourite wins, no cover", "favourite covers")
REGION_LEGS = (
    "underdog moneyline + underdog points",
    "favourite moneyline + underdog points",
    "favourite moneyline + favourite spread",
)
TOTALS = ("under", "over")
# The link is fitted inside this range.
LIMIT = 0.5
STEPS = 60


@dataclass(frozen=True)
class Game:
    season: int
    spread: float
    # The books' chances, with their margin taken out, from the favourite's side.
    win: float
    cover: float
    over: float
    # Which region of the margin, and which side of the total, the game landed in.
    region: int
    total: int


def load(first: int, last: int) -> tuple[list[Game], int]:
    """The games to measure, and how many had the cover likelier than the win."""
    import nflreadpy  # noqa: PLC0415 - polars is slow to load

    rows = nflreadpy.load_schedules(list(range(first, last + 1))).iter_rows(named=True)
    found, inverted = [], 0
    for row in rows:
        game = _game(row)
        if game is None:
            continue
        inverted += game.cover > game.win
        found.append(game)
    return found, inverted


def _game(row: dict[str, object]) -> Game | None:
    names = (
        "spread_line",
        "total_line",
        "home_score",
        "away_score",
        "home_moneyline",
        "away_moneyline",
        "home_spread_odds",
        "away_spread_odds",
        "over_odds",
        "under_odds",
    )
    values = [float(value) for name in names if isinstance(value := row[name], int | float)]
    season = row["season"]
    if len(values) < len(names) or not isinstance(season, int):
        return None
    spread, line, home, away, home_ml, away_ml, home_sp, away_sp, over, under = values
    if spread.is_integer():
        # A spread on a whole number, or none, can push, and the tool lists no three legs
        # with one.
        return None
    # nflverse's spread_line is the home team's expected margin, so the favourite is the
    # home team when it is above 0.
    home_favoured = spread > 0
    margin = (home - away) * (1 if home_favoured else -1)
    points = home + away
    spread = abs(spread)
    if margin == 0 or points == line:
        return None
    win = _fair(home_ml, away_ml)
    cover = _fair(home_sp, away_sp)
    if not home_favoured:
        win, cover = 1.0 - win, 1.0 - cover
    region = 0 if margin < 0 else 1 if margin < spread else 2
    return Game(season, spread, win, cover, _fair(over, under), region, int(points > line))


def _fair(first: float, second: float) -> float:
    """The first side's chance, with the margin of a two-way market taken out by the power
    method, as the tool does."""
    prices = [decimal_from_american(first), decimal_from_american(second)]
    return fair_probabilities(prices, "power")[0]


def cell(game: Game, region: int, total: int, link: float) -> float:
    """The chance of a region of the margin with a side of the total, linked by `link`.

    The scale of chances runs from the underdog's side of the margin to the favourite's,
    and from the under to the over, so a positive link is the favourite with the over.
    """
    edges = (0.0, 1.0 - game.win, max(1.0 - game.win, 1.0 - game.cover), 1.0)
    points = (0.0, 1.0 - game.over, 1.0)
    return rectangle((edges[region], edges[region + 1]), (points[total], points[total + 1]), link)


def log_likelihood(games: Sequence[Game], link: float) -> float:
    total = 0.0
    for game in games:
        total += math.log(max(cell(game, game.region, game.total, link), 1e-12))
    return total


def fit(games: Sequence[Game]) -> tuple[float, float]:
    """The link that makes the games likeliest, with its standard error."""
    low, high = -LIMIT, LIMIT
    ratio = (math.sqrt(5.0) - 1.0) / 2.0
    for _ in range(STEPS):
        a = high - ratio * (high - low)
        b = low + ratio * (high - low)
        if log_likelihood(games, a) > log_likelihood(games, b):
            high = b
        else:
            low = a
    best = (low + high) / 2.0
    step = 0.01
    curve = (
        log_likelihood(games, best + step)
        - 2.0 * log_likelihood(games, best)
        + log_likelihood(games, best - step)
    ) / step**2
    return best, (1.0 / math.sqrt(-curve) if curve < 0 else math.inf)


def phi(games: Sequence[Game], region: int) -> tuple[float, float]:
    """The correlation of landing in a region of the margin with the over, from the games
    alone, with its standard error."""
    count = len(games)
    first = sum(game.region == region for game in games) / count
    second = sum(game.total for game in games) / count
    both = sum(game.region == region and game.total == 1 for game in games) / count
    spread = math.sqrt(first * (1 - first) * second * (1 - second))
    return ((both - first * second) / spread if spread else 0.0), 1 / math.sqrt(count)


def cells(label: str, games: Sequence[Game], link: float) -> None:
    print(f"{label}: {len(games):,} games, the six three-leg parlays at a link of {link:+.3f}")
    for region, legs in enumerate(REGION_LEGS):
        for total, side in enumerate(TOTALS):
            chances = [cell(game, region, total, link) for game in games]
            expected = sum(chances)
            spread = math.sqrt(sum(chance * (1 - chance) for chance in chances))
            won = sum(game.region == region and game.total == total for game in games)
            print(
                f"  {legs} + {side:<5}  won {won:>4}, expected {expected:7.1f} "
                f"({(won - expected) / spread:+.2f} standard errors)"
            )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--first", type=int, default=FIRST)
    parser.add_argument("--last", type=int, default=LAST)
    parser.add_argument("--split", type=int, default=SPLIT)
    args = parser.parse_args()
    games, inverted = load(args.first, args.last)
    fitted = [game for game in games if game.season <= args.split]
    held = [game for game in games if game.season > args.split]
    print(
        f"{len(games):,} games from {args.first} to {args.last}; in {inverted} the books "
        "made covering likelier than winning."
    )
    print("Where each game's margin landed against what the books' chances expected:")
    for region, name in enumerate(REGIONS):
        expected = sum(cell(game, region, 0, 0.0) + cell(game, region, 1, 0.0) for game in games)
        won = sum(game.region == region for game in games)
        print(f"  {name:<25} {won:>5} games, expected {expected:8.1f}")
    print("The correlation of each region with the over, from the games alone:")
    for region, name in enumerate(REGIONS):
        value, error = phi(games, region)
        print(f"  {name:<25} {value:+.4f} ± {error:.4f}")
        for low, high in SPREAD_BANDS:
            band = [game for game in games if low < game.spread <= high]
            if band:
                value, error = phi(band, region)
                label = f"spread {low:g}-{high:g}" if math.isfinite(high) else f"spread >{low:g}"
                print(f"    {label:<23} {value:+.4f} ± {error:.4f} over {len(band):,} games")
    link, error = fit(fitted)
    print(
        f"Fitted on {args.first}-{args.split} ({len(fitted):,} games): link {link:+.4f} ± "
        f"{error:.4f}"
    )
    gain = log_likelihood(held, link) - log_likelihood(held, 0.0)
    print(
        f"On {args.split + 1}-{args.last} ({len(held):,} games, not seen in the fit), the "
        f"fitted link changes the log-likelihood by {gain:+.2f} against a link of 0."
    )
    cells(f"{args.split + 1}-{args.last}", held, 0.0)
    if abs(link) < 2.0 * error or gain <= 0.0:
        print("Verdict: the fitted link is within two standard errors of 0 or does no better")
        print("on the unseen seasons, so 0 stays.")
    else:
        print(f"Verdict: the fitted link {link:+.4f} does better on the unseen seasons.")
        cells(f"{args.split + 1}-{args.last}", held, link)


if __name__ == "__main__":
    main()
