# ruff: noqa: T201 - a script whose output is what it prints
"""Measure how a game's side and its total go together in the NFL (issue #52).

`sportstools promos` counts the chance that a game's side and its total both win as the
two chances multiplied, which holds only if the side winning tells nothing about the
total. This checks that on nflverse's public schedules (CC BY 4.0): every finished game
with a spread line and a total line, from --first to --last. It prints only totals, never
a game.

    uv run python scripts/same_game_link.py
    uv run python scripts/same_game_link.py --first 2010 --last 2025

For the favourite covering with the over, and the favourite winning with the over, it
prints the correlation between the two counted as won or lost (phi), with its standard
error, and how often both won against how often they would if unlinked. It does this for
every game, by size of spread and by thirds of the seasons. A push on either leg leaves
the game out, and so does a game with no favourite. For every game it also prints the
correlation of the margins themselves, before each is counted as won or lost. The
correlation the tool uses is the NFL's in `SIDE_TOTAL_LINKS`, in
`src/sportstools/promos/same_game.py`.
"""

import argparse
import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass

FIRST = 1999
LAST = 2025
SPREAD_BANDS = ((0.0, 3.5), (3.5, 7.0), (7.0, math.inf))


@dataclass(frozen=True)
class Game:
    season: int
    # The favourite's margin over the spread, its margin of victory and the points
    # scored over the total line.
    cover: float
    win: float
    over: float
    spread: float


@dataclass(frozen=True)
class Link:
    games: int
    phi: float
    error: float
    both: float
    apart: float


def load(first: int, last: int) -> list[Game]:
    import nflreadpy  # noqa: PLC0415 - polars is slow to load

    rows = nflreadpy.load_schedules(list(range(first, last + 1))).iter_rows(named=True)
    found = []
    for row in rows:
        spread, line = row["spread_line"], row["total_line"]
        home, away = row["home_score"], row["away_score"]
        if None in (spread, line, home, away) or spread == 0:
            continue
        # nflverse's spread_line is the home team's expected margin, so the favourite is
        # the home team when it is above 0.
        side = 1.0 if spread > 0 else -1.0
        margin = (home - away) * side
        found.append(
            Game(row["season"], margin - abs(spread), margin, home + away - line, abs(spread))
        )
    return found


def link(games: Sequence[Game], side: Callable[[Game], float]) -> Link | None:
    """The link between `side` and the over, leaving out a push on either."""
    kept = [(side(game) > 0, game.over > 0) for game in games if side(game) and game.over]
    count = len(kept)
    if count == 0:
        return None
    first = sum(won for won, _ in kept) / count
    second = sum(over for _, over in kept) / count
    both = sum(won and over for won, over in kept) / count
    spread = math.sqrt(first * (1 - first) * second * (1 - second))
    phi = (both - first * second) / spread if spread else 0.0
    return Link(count, phi, 1 / math.sqrt(count), both, first * second)


def margins(games: Sequence[Game]) -> float:
    """The correlation between the favourite's margin over the spread and the points over
    the total, before either is counted as won or lost."""
    count = len(games)
    first = sum(game.cover for game in games) / count
    second = sum(game.over for game in games) / count
    both = sum((game.cover - first) * (game.over - second) for game in games)
    one = sum((game.cover - first) ** 2 for game in games)
    other = sum((game.over - second) ** 2 for game in games)
    return both / math.sqrt(one * other)


def line(label: str, games: Sequence[Game]) -> str:
    parts = [f"{label:<16}"]
    for name, side in (("cover", _cover), ("win", _win)):
        found = link(games, side)
        if found is None:
            parts.append(f"{name}: no games")
            continue
        parts.append(
            f"{name}: phi {found.phi:+.4f} ± {found.error:.4f} over {found.games:,} games, "
            f"both {found.both:.4f} vs {found.apart:.4f} unlinked"
        )
    return "  ".join(parts)


def _cover(game: Game) -> float:
    return game.cover


def _win(game: Game) -> float:
    return game.win


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--first", type=int, default=FIRST)
    parser.add_argument("--last", type=int, default=LAST)
    args = parser.parse_args()
    games = load(args.first, args.last)
    print("The favourite with the over: phi is the correlation of the two, won or lost.")
    print(line("Every game", games))
    print(
        f"{'':<16}margins: {margins(games):+.4f} ± {1 / math.sqrt(len(games)):.4f}, the "
        "favourite's points over the spread with the points over the total"
    )
    for low, high in SPREAD_BANDS:
        band = [game for game in games if low < game.spread <= high]
        label = f"Spread {low:g}-{high:g}" if math.isfinite(high) else f"Spread over {low:g}"
        print(line(label, band))
    seasons = sorted({game.season for game in games})
    third = math.ceil(len(seasons) / 3)
    for start in range(0, len(seasons), third):
        chosen = seasons[start : start + third]
        part = [game for game in games if chosen[0] <= game.season <= chosen[-1]]
        print(line(f"{chosen[0]}-{chosen[-1]}", part))


if __name__ == "__main__":
    main()
