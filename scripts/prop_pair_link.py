# ruff: noqa: T201 - a script whose output is what it prints
"""Measure how two player props from one NFL game go together (issue #126).

`sportstools promos` can list a same-game parlay of two player props. Its fair chance
needs how far the two go together. This measures it on nflverse's public player stats
and schedules (CC BY 4.0), from --first to --last, and prints only totals, never a
player or a game.

    uv run python scripts/prop_pair_link.py
    uv run python scripts/prop_pair_link.py --first 2006 --last 2025 --held-out 2018

Each player-game gets the line a book would most likely set, as `scripts/prop_link.py`
sets it, and counts only for the regulars it counts. Two props are then paired three
ways: the same player's two markets, two teammates, and two opponents. For each pair of
markets and each of those ways it prints how often both overs won against how often they
would if unlinked, and the latent correlation, the correlation of two normal variables,
each cut at its leg's chance, that gives the same chance of both. That is what
`PROP_PAIR_LINKS` in `src/sportstools/promos/same_game.py` keeps. The error is from
resampling whole games, since every pair in a game shares its result.

It then fits the latent correlation on the seasons before --held-out and checks it on that
season and the ones after. A link is used only where it is more than two standard errors
from zero, the held-out seasons agree with it better than with no link, and at least
--least pairs back it.
"""

import argparse
import math
import random
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from itertools import combinations

from prop_link import MARKETS, MIN_OTHER_GAMES, Market, Row, _games, _line, latent, team_name

from sportstools.promos.same_game import latent_joint

FIRST = 2006
LAST = 2025
HELD_OUT = 2018
RESAMPLES = 200
LEAST = 2000
SEED = 126
RELATIONS = ("same player", "teammates", "opponents")


@dataclass(frozen=True)
class Prop:
    """One counted player-game in one market."""

    season: int
    game: str
    team: str
    player: str
    market: int
    over: bool


def load(first: int, last: int) -> list[Prop]:
    """Every counted player-game of every market."""
    import nflreadpy  # noqa: PLC0415 - polars is slow to load

    games = _games(first, last)
    stats = nflreadpy.load_player_stats(list(range(first, last + 1)))
    by_player: dict[tuple[str, int], list[Row]] = {}
    for row in stats.iter_rows(named=True):
        if row["game_id"] in games:
            by_player.setdefault((row["player_id"], row["season"]), []).append(row)
    found = []
    for (player, season), rows in by_player.items():
        if len(rows) <= MIN_OTHER_GAMES:
            continue
        for number, market in enumerate(MARKETS):
            found += _props(market, number, player, season, rows)
    return found


def _props(
    market: Market, number: int, player: str, season: int, rows: Sequence[Row]
) -> list[Prop]:
    if rows[0]["position"] not in market.positions:
        return []
    values = [market.stat(row) for row in rows]
    found = []
    for index, row in enumerate(rows):
        line = _line(market, values[:index] + values[index + 1 :])
        if line is None or values[index] == line:
            continue
        found.append(
            Prop(
                season,
                str(row["game_id"]),
                team_name(row["team"]),
                player,
                number,
                values[index] > line,
            )
        )
    return found


# A pair of markets, the first's number no more than the second's, and how the players
# stand: 0 the same player, 1 teammates, 2 opponents.
Cell = tuple[int, int, int]
# For one game: how many pairs, how often the first won, the second, and both.
Counts = tuple[int, int, int, int]


def tally(props: Iterable[Prop]) -> dict[Cell, dict[str, list[int]]]:
    """Each cell's counts in each game."""
    by_game: dict[str, list[Prop]] = {}
    for prop in props:
        by_game.setdefault(prop.game, []).append(prop)
    cells: dict[Cell, dict[str, list[int]]] = {}
    for game, found in by_game.items():
        for pair in combinations(found, 2):
            first, second = sorted(pair, key=lambda prop: prop.market)
            if first.player == second.player:
                if first.market == second.market:
                    continue
                relation = 0
            else:
                relation = 1 if first.team == second.team else 2
            counts = cells.setdefault((first.market, second.market, relation), {})
            held = counts.setdefault(game, [0, 0, 0, 0])
            held[0] += 1
            held[1] += first.over
            held[2] += second.over
            held[3] += first.over and second.over
    return cells


@dataclass(frozen=True)
class Link:
    count: int
    first: float
    second: float
    both: float
    latent: float


def link(counts: Iterable[Sequence[int]]) -> Link | None:
    count = first = second = both = 0
    for one in counts:
        count += one[0]
        first += one[1]
        second += one[2]
        both += one[3]
    if not count:
        return None
    p, q, r = first / count, second / count, both / count
    return Link(count, p, q, r, latent(p, q, r))


def error(counts: dict[str, list[int]], draws: Sequence[dict[str, int]]) -> float:
    """The standard error of the latent correlation over resampled games."""
    found = []
    for weights in draws:
        drawn = (
            [value * weight for value in counts[game]]
            for game, weight in weights.items()
            if game in counts
        )
        result = link(drawn)
        if result is not None:
            found.append(result.latent)
    mean = sum(found) / len(found)
    return math.sqrt(sum((value - mean) ** 2 for value in found) / (len(found) - 1))


def _season(game: str) -> int:
    return int(game[:4])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--first", type=int, default=FIRST)
    parser.add_argument("--last", type=int, default=LAST)
    parser.add_argument("--held-out", type=int, default=HELD_OUT)
    parser.add_argument("--least", type=int, default=LEAST)
    args = parser.parse_args()
    cells = tally(load(args.first, args.last))
    games = sorted({game for counts in cells.values() for game in counts})
    rng = random.Random(SEED)  # noqa: S311 - resampling for an error bar, not a secret
    draws = []
    for _ in range(RESAMPLES):
        weights: dict[str, int] = {}
        for game in rng.choices(games, k=len(games)):
            weights[game] = weights.get(game, 0) + 1
        draws.append(weights)
    print(f"{len(games):,} games. Each line: pairs, both won against unlinked, the latent")
    print("correlation and its error, the fit before the held-out seasons, and how the held-out")
    print("seasons came out against the fitted link and no link.")
    kept = 0
    for cell in sorted(cells):
        counts = cells[cell]
        whole = link(counts.values())
        if whole is None or whole.count < args.least:
            continue
        fit = link(value for game, value in counts.items() if _season(game) < args.held_out)
        late = link(value for game, value in counts.items() if _season(game) >= args.held_out)
        if fit is None or late is None:
            continue
        spread = error(counts, draws)
        linked = latent_joint(late.first, late.second, fit.latent)
        apart = late.first * late.second
        margin = math.sqrt(late.both * (1 - late.both) / late.count)
        closer = abs(late.both - linked) < abs(late.both - apart)
        used = abs(whole.latent) > 2 * spread and closer
        kept += used
        first, second, relation = cell
        print(
            f"{MARKETS[first].key} + {MARKETS[second].key}, {RELATIONS[relation]}: "
            f"{whole.count:,} pairs, both {whole.both:.4f} vs {whole.first * whole.second:.4f}, "
            f"latent {whole.latent:+.3f} ± {spread:.3f}; fit {fit.latent:+.3f}; held out "
            f"{late.count:,}: both {late.both:.4f} ± {margin:.4f}, linked {linked:.4f}, "
            f"unlinked {apart:.4f}; {'used' if used else 'not used'}"
        )
    print(f"\n{kept} links used.")


if __name__ == "__main__":
    main()
