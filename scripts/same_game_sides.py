# ruff: noqa: T201 - a script whose output is what it prints
"""Check a moneyline with a spread from one NFL game against what happened (issue #128).

`sportstools promos` counts the chance that a team's moneyline and a spread from the same
game both win from the two legs' own chances, with no measured link: the final margin
settles both. For one team, covering a spread it gives means it has won, and winning means
it has covered a spread it gets, so both win at the smaller of the two chances. For a
favourite's moneyline with the underdog's spread, both win only when the favourite wins by
less than the points, and since one of the two always wins, that is the two chances added
less 1. An underdog's moneyline with the favourite's spread never wins.

This checks those against nflverse's public schedules (CC BY 4.0): every finished game from
--first to --last with a half-point spread and prices for both moneylines and both sides of
the spread, the margin removed from each by the power method, as the tool does. A tie
leaves the game out. It prints only totals, never a game.

    uv run python scripts/same_game_sides.py
    uv run python scripts/same_game_sides.py --first 2015 --last 2025

For each pairing it prints how often both won, the chance worked out from the margin, and
the chance the two legs' chances multiplied would give, which is what pairing them with no
link would claim. It does this for every game, by size of spread and by thirds of the
seasons.
"""

import argparse
import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from sportstools.odds.maths import decimal_from_american, fair_probabilities

FIRST = 1999
LAST = 2025
SPREAD_BANDS = ((0.0, 3.5), (3.5, 7.0), (7.0, math.inf))


@dataclass(frozen=True)
class Game:
    season: int
    # The favourite's points, its margin of victory, and the fair chances of its
    # moneyline and of it covering.
    spread: float
    margin: float
    win: float
    cover: float


@dataclass(frozen=True)
class Pairing:
    label: str
    # Whether both won, the chance from the margin, and the chances multiplied.
    both: Callable[[Game], bool]
    margin: Callable[[Game], float]
    multiplied: Callable[[Game], float]


PAIRINGS = (
    Pairing(
        "Favourite's moneyline + its spread",
        lambda game: game.margin > game.spread,
        lambda game: min(game.win, game.cover),
        lambda game: game.win * game.cover,
    ),
    Pairing(
        "Underdog's moneyline + its spread",
        lambda game: game.margin < 0,
        lambda game: min(1 - game.win, 1 - game.cover),
        lambda game: (1 - game.win) * (1 - game.cover),
    ),
    Pairing(
        "Favourite's moneyline + underdog's spread",
        lambda game: 0 < game.margin < game.spread,
        lambda game: max(game.win + (1 - game.cover) - 1, 0.0),
        lambda game: game.win * (1 - game.cover),
    ),
    Pairing(
        "Underdog's moneyline + favourite's spread",
        lambda game: game.margin < 0 and game.margin > game.spread,
        lambda _game: 0.0,
        lambda game: (1 - game.win) * game.cover,
    ),
)


def load(first: int, last: int) -> list[Game]:
    import nflreadpy  # noqa: PLC0415 - polars is slow to load

    rows = nflreadpy.load_schedules(list(range(first, last + 1))).iter_rows(named=True)
    found = []
    for row in rows:
        spread = row["spread_line"]
        prices = (
            row["home_moneyline"],
            row["away_moneyline"],
            row["home_spread_odds"],
            row["away_spread_odds"],
        )
        home, away = row["home_score"], row["away_score"]
        if None in (spread, home, away, *prices) or spread % 1 == 0 or home == away:
            continue
        home_win, away_win, home_cover, away_cover = (decimal_from_american(p) for p in prices)
        win = fair_probabilities([home_win, away_win], "power")
        cover = fair_probabilities([home_cover, away_cover], "power")
        # nflverse's spread_line is the home team's expected margin, so the favourite is
        # the home team when it is above 0.
        favourite = 0 if spread > 0 else 1
        margin = (home - away) * (1 if spread > 0 else -1)
        found.append(Game(row["season"], abs(spread), margin, win[favourite], cover[favourite]))
    return found


def line(label: str, games: Sequence[Game]) -> list[str]:
    count = len(games)
    if count == 0:
        return [f"{label}: no games"]
    lines = [f"{label}, {count:,} games:"]
    for pairing in PAIRINGS:
        both = sum(pairing.both(game) for game in games) / count
        error = math.sqrt(both * (1 - both) / count)
        margin = sum(pairing.margin(game) for game in games) / count
        multiplied = sum(pairing.multiplied(game) for game in games) / count
        lines.append(
            f"  {pairing.label:<42} both won {both:.4f} ± {error:.4f}, from the margin "
            f"{margin:.4f}, multiplied {multiplied:.4f}"
        )
    return lines


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--first", type=int, default=FIRST)
    parser.add_argument("--last", type=int, default=LAST)
    args = parser.parse_args()
    games = load(args.first, args.last)
    if not games:
        print("No games with a half-point spread and prices for both markets.")
        return
    seasons = sorted({game.season for game in games})
    print(f"Seasons {seasons[0]}-{seasons[-1]}, half-point spreads only.")
    lines = line("Every game", games)
    for low, high in SPREAD_BANDS:
        band = [game for game in games if low < game.spread <= high]
        label = f"Spread {low:g}-{high:g}" if math.isfinite(high) else f"Spread over {low:g}"
        lines += line(label, band)
    third = math.ceil(len(seasons) / 3)
    for start in range(0, len(seasons), third):
        chosen = seasons[start : start + third]
        part = [game for game in games if chosen[0] <= game.season <= chosen[-1]]
        lines += line(f"{chosen[0]}-{chosen[-1]}", part)
    print("\n".join(lines))


if __name__ == "__main__":
    main()
