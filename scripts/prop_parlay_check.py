# ruff: noqa: T201 - a script whose output is what it prints
"""Check the chance of a same-game parlay of three legs or more with props (issue #126).

`sportstools promos` lists same-game parlays of three or four legs with player props. It
has measured links only a pair at a time: each prop with its game's total and spread
(`scripts/prop_link.py`) and two props together (`scripts/prop_pair_link.py`). It puts
the pairs together as one Gaussian copula, `copula.below_all`. That every pair is right
does not make three or four together right, so this checks the whole parlay on nflverse's
public player stats and schedules (CC BY 4.0), from --first to --last, and prints only
totals, never a player or a game.

    uv run python scripts/prop_parlay_check.py
    uv run python scripts/prop_parlay_check.py --first 2006 --last 2025 --held-out 2018
    uv run python scripts/prop_parlay_check.py --folds 5 --five-draws 40

Each player-game gets the line a book would most likely set, as the other two scripts set
it. Every link is fitted on the seasons before --held-out alone: each prop with the total
and with its team covering, and each pair of markets for the same player, teammates and
opponents, where the fit has at least --least pairs. A pair with fewer is never put in a
parlay, as the tool never pairs one it has no link for.

On the held-out seasons it then draws, from each game, --draws parlays of each size: legs
from the game's props, its spread and its total, each on a side picked at random, at most
one spread and one total, and every pair linked. Each leg's chance is how often its
market went its way in the fitted seasons. For each size it prints how often the drawn
parlays won, against the chance the copula gives and the chances multiplied, with the
error from resampling whole games, and the log loss of each. It then splits the parlays
by how far the copula moved the chance from the chances multiplied, to show the move is
the right size as well as the right way, and last how much lower the copula's log loss is,
with its error from resampling games. A moneyline is left out: nflverse has no price for
it to give each game its own chance.

With --folds the seasons are split into that many runs of seasons in a row, and each run
is held out in turn, its links fitted on all the other seasons, so every game is held out
once. Five legs take far longer to work out, so only --five-draws of them are drawn from
each game; each run is worked out in a process of its own.
"""

import argparse
import math
import random
from collections.abc import Container, Iterable, Mapping, Sequence
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from itertools import combinations

from prop_link import MARKETS, Game, _games, latent
from prop_pair_link import Prop, load

from sportstools.promos.copula import below_all, positive_definite

FIRST = 2006
LAST = 2025
HELD_OUT = 2018
LEAST = 1000
SIZES = (3, 4, 5)
# Five legs take far longer to work out, so fewer are drawn unless --five-draws says.
DRAWS = {3: 40, 4: 40, 5: 5}
SEED = 126
RESAMPLES = 200
# How far the copula moved the chance from the chances multiplied: the copula's over the
# multiplied, split at these.
BANDS = (0.8, 0.95, 1.05, 1.25)


@dataclass(frozen=True)
class Leg:
    """One leg of a drawn parlay. `market` is a prop market's number, or "side" or "total"."""

    market: int | str
    team: str
    player: str
    # Whether it is the prop's over, the side's team covering, or the total's over.
    high: bool
    won: bool


# Each prop market's link with "total" and "side", each pair of markets' link, and each
# leg's chance: see `fit_links`.
Fitted = tuple[dict[tuple[int, str], float], dict[tuple[int, int, int], float], dict[str, float]]


def fit_links(
    props: Sequence[Prop], games: Mapping[str, Game], held: Container[int], least: int
) -> Fitted:
    """The links fitted on the seasons not `held` out, and each leg's chance there.

    The first holds each prop market with "total" and with "side", its team covering; the
    second each pair of markets, the smaller number first, with 0 for the same player, 1
    teammates and 2 opponents; the third each market's chance of its over, by number, and
    of the home team covering and the over.
    """
    fit = [prop for prop in props if prop.season not in held]
    by_game: dict[str, list[Prop]] = {}
    for prop in fit:
        by_game.setdefault(prop.game, []).append(prop)
    game_counts: dict[tuple[int, str], list[int]] = {}
    pair_counts: dict[tuple[int, int, int], list[int]] = {}
    for game_id, found in by_game.items():
        game = games[game_id]
        for prop in found:
            for leg, result in (
                ("total", _won(game.over)),
                ("side", _won(game.home_cover * (1 if prop.team == game.home else -1))),
            ):
                if result is not None:
                    _add(
                        game_counts.setdefault((prop.market, leg), [0, 0, 0, 0]), prop.over, result
                    )
        for first, second in combinations(found, 2):
            low, high = sorted((first, second), key=lambda prop: prop.market)
            relation = 0 if low.player == high.player else 1 if low.team == high.team else 2
            _add(
                pair_counts.setdefault((low.market, high.market, relation), [0, 0, 0, 0]),
                low.over,
                high.over,
            )
    game_links = {key: _latent(counts) for key, counts in game_counts.items() if counts[0] >= least}
    pair_links = {key: _latent(counts) for key, counts in pair_counts.items() if counts[0] >= least}
    chances: dict[str, float] = {}
    for number in range(len(MARKETS)):
        overs = [prop.over for prop in fit if prop.market == number]
        if overs:
            chances[str(number)] = sum(overs) / len(overs)
    fitted = [games[game_id] for game_id in by_game]
    chances["side"] = _share(_won(game.home_cover) for game in fitted)
    chances["total"] = _share(_won(game.over) for game in fitted)
    return game_links, pair_links, chances


def _add(counts: list[int], first: bool, second: bool) -> None:
    counts[0] += 1
    counts[1] += first
    counts[2] += second
    counts[3] += first and second


def _latent(counts: Sequence[int]) -> float:
    count, first, second, both = counts
    return latent(first / count, second / count, both / count)


def _share(results: Iterable[bool | None]) -> float:
    kept = [result for result in results if result is not None]
    return sum(kept) / len(kept)


def _won(value: float) -> bool | None:
    return None if value == 0 else value > 0


def link(
    first: Leg,
    second: Leg,
    game_links: Mapping[tuple[int, str], float],
    pair_links: Mapping[tuple[int, int, int], float],
) -> float | None:
    """The signed link of two legs as the copula takes it, or None for an unmeasured pair."""
    if isinstance(first.market, int) and isinstance(second.market, int):
        relation = 0 if first.player == second.player else 1 if first.team == second.team else 2
        markets = (first.market, second.market)
        found = pair_links.get((min(markets), max(markets), relation))
        if first.market == second.market and relation == 0:
            found = None
    elif isinstance(first.market, int) or isinstance(second.market, int):
        prop, game = (first, second) if isinstance(first.market, int) else (second, first)
        found = game_links.get((int(prop.market), str(game.market)))
        if found is not None and game.market == "side" and game.team != prop.team:
            # The side's link is for the prop's own team covering.
            found = -found
    else:
        # A side with the total, which the tool counts as unlinked.
        found = 0.0
    return None if found is None else found * (1.0 if first.high == second.high else -1.0)


def game_legs(props: Sequence[Prop], game: Game) -> list[tuple[int | str, str, str, bool]]:
    """A game's markets to draw from: each prop's, its spread's and its total's, with
    whether each went high. A push leaves the spread or the total out."""
    found: list[tuple[int | str, str, str, bool]] = [
        (prop.market, prop.team, prop.player, prop.over) for prop in props
    ]
    cover = _won(game.home_cover)
    if cover is not None:
        found.append(("side", game.home, "", cover))
    over = _won(game.over)
    if over is not None:
        found.append(("total", "", "", over))
    return found


# For one size, one band and one game: parlays, wins, the copula's and the multiplied
# chances, and the copula's and the multiplied log loss, each added up.
Sums = list[float]
# Each size and band's sums, by game.
Drawn = dict[tuple[int, int], dict[str, Sums]]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--first", type=int, default=FIRST)
    parser.add_argument("--last", type=int, default=LAST)
    parser.add_argument("--held-out", type=int, default=HELD_OUT)
    parser.add_argument("--least", type=int, default=LEAST)
    parser.add_argument("--folds", type=int, default=0, help="hold out each of this many runs")
    parser.add_argument("--five-draws", type=int, default=DRAWS[5])
    args = parser.parse_args()
    games = _games(args.first, args.last)
    props = load(args.first, args.last)
    draws = {**DRAWS, 5: args.five_draws}
    rng = random.Random(SEED)  # noqa: S311 - drawing parlays to check, not a secret
    if args.folds:
        seasons = list(range(args.first, args.last + 1))
        jobs = [
            (props, games, run, args.least, draws, SEED + index)
            for index, run in enumerate(_runs(seasons, args.folds))
        ]
        sums: Drawn = {}
        with ProcessPoolExecutor(max_workers=len(jobs)) as pool:
            for found in pool.map(_fold, jobs):
                for key, drawn in found.items():
                    sums.setdefault(key, {}).update(drawn)
        held_games = len({game for drawn in sums.values() for game in drawn})
        print(
            f"Held out in {args.folds} runs of seasons, each fitted on the others: "
            f"{held_games:,} games with a parlay drawn."
        )
    else:
        held = range(args.held_out, args.last + 1)
        fitted = fit_links(props, games, held, args.least)
        by_game = _held_games(props, held)
        sums = draw_all(by_game, games, fitted, rng, draws)
        print(f"Held out from {args.held_out}: {len(by_game):,} games, links fitted before it.")
    print("Each size: parlays drawn, how often they won, what the copula and the chances")
    print("multiplied said, each one's miss with its error from resampling games, and log loss.")
    print("Then the same split by how far the copula moved the chance: how often they won and")
    print("what the copula said, each as a share of the chances multiplied.")
    # The log loss's error is drawn apart, so the figures above it stay as first published.
    gaps = random.Random(SEED + 1)  # noqa: S311 - resampling to check, not a secret
    for size in SIZES:
        show(size, sums, rng, gaps)


def _runs(seasons: Sequence[int], count: int) -> list[list[int]]:
    """The seasons cut into `count` runs of seasons in a row, as even as they go."""
    size, extra = divmod(len(seasons), count)
    runs, at = [], 0
    for index in range(count):
        length = size + (index < extra)
        runs.append(list(seasons[at : at + length]))
        at += length
    return runs


def _held_games(props: Sequence[Prop], held: Container[int]) -> dict[str, list[Prop]]:
    by_game: dict[str, list[Prop]] = {}
    for prop in props:
        if prop.season in held:
            by_game.setdefault(prop.game, []).append(prop)
    return by_game


def _fold(
    job: tuple[Sequence[Prop], Mapping[str, Game], list[int], int, Mapping[int, int], int],
) -> Drawn:
    """One run of seasons held out: its links fitted on the others, and its parlays drawn."""
    props, games, held, least, draws, seed = job
    fitted = fit_links(props, games, set(held), least)
    rng = random.Random(seed)  # noqa: S311 - drawing parlays to check, not a secret
    return draw_all(_held_games(props, set(held)), games, fitted, rng, draws)


def draw_all(
    by_game: Mapping[str, Sequence[Prop]],
    games: Mapping[str, Game],
    fitted: Fitted,
    rng: random.Random,
    draws: Mapping[int, int],
) -> Drawn:
    """Every drawn parlay's result, chances and log loss, added up by size, band and game."""
    sums: Drawn = {}
    for game_id in sorted(by_game):
        markets = game_legs(by_game[game_id], games[game_id])
        for size in SIZES:
            for _ in range(draws[size] if len(markets) >= size else 0):
                drawn = _draw(markets, size, rng, fitted)
                if drawn is None:
                    continue
                legs, chance_list, links = drawn
                linked = below_all(chance_list, links)
                apart = math.prod(chance_list)
                won = all(leg.won for leg in legs)
                band = sum(linked / apart > edge for edge in BANDS)
                held = sums.setdefault((size, band), {}).setdefault(game_id, [0.0] * 6)
                losses = (
                    -math.log(linked if won else 1.0 - linked),
                    -math.log(apart if won else 1.0 - apart),
                )
                for index, value in enumerate((1.0, won, linked, apart, *losses)):
                    held[index] += value
    return sums


def show(
    size: int,
    sums: Mapping[tuple[int, int], Mapping[str, Sums]],
    rng: random.Random,
    gaps: random.Random,
) -> None:
    """One size's results, as a whole and by band, then how much lower the copula's log
    loss is, with its error from `gaps`."""
    whole: dict[str, Sums] = {}
    for band in range(len(BANDS) + 1):
        for game_id, values in sums.get((size, band), {}).items():
            held = whole.setdefault(game_id, [0.0] * 6)
            for index, value in enumerate(values):
                held[index] += value
    count, won, linked, apart, copula_loss, apart_loss = (
        sum(values[i] for values in whole.values()) for i in range(6)
    )
    if not count:
        return
    print(
        f"\n{size} legs: {count:,.0f} parlays, won {won / count:.4f}; copula "
        f"{linked / count:.4f} (miss {(won - linked) / count:+.4f} ± "
        f"{_error(whole, 2, rng):.4f}), multiplied {apart / count:.4f} (miss "
        f"{(won - apart) / count:+.4f} ± {_error(whole, 3, rng):.4f}); log loss copula "
        f"{copula_loss / count:.5f}, multiplied {apart_loss / count:.5f}"
    )
    edges = ("0", *(f"{edge:g}" for edge in BANDS), "up")
    for band in range(len(BANDS) + 1):
        found = sums.get((size, band), {})
        number, wins, said, multiplied = (sum(v[i] for v in found.values()) for i in range(4))
        if number:
            print(
                f"  copula / multiplied {edges[band]} to {edges[band + 1]}: {number:,.0f} "
                f"parlays, won {wins / multiplied:.3f} ± {_share_error(found, rng):.3f}, "
                f"copula {said / multiplied:.3f}"
            )
    print(
        f"  log loss lower with the copula by {(apart_loss - copula_loss) / count:.5f} ± "
        f"{_gap_error(whole, gaps):.5f}"
    )


def _draw(
    markets: Sequence[tuple[int | str, str, str, bool]],
    size: int,
    rng: random.Random,
    fitted: Fitted,
) -> tuple[list[Leg], list[float], list[list[float]]] | None:
    """One parlay drawn from a game's markets, with its legs' chances and links, or None
    when the draw has an unmeasured pair or links that cannot hold together."""
    game_links, pair_links, chances = fitted
    picked = rng.sample(list(markets), size)
    legs = []
    for market, team, player, went_high in picked:
        high = rng.random() < 0.5  # noqa: PLR2004 - either side of the leg
        legs.append(Leg(market, team, player, high, went_high == high))
    chance_list = []
    for leg in legs:
        over = chances[str(leg.market)]
        chance_list.append(over if leg.high else 1.0 - over)
    links = [[1.0] * size for _ in range(size)]
    for a, b in combinations(range(size), 2):
        found = link(legs[a], legs[b], game_links, pair_links)
        if found is None:
            return None
        links[a][b] = links[b][a] = found
    if not positive_definite(links):
        return None
    return legs, chance_list, links


def _error(by_game: Mapping[str, Sums], said: int, rng: random.Random) -> float:
    """The standard error of the miss of the chance at `said`, resampling whole games."""
    games = list(by_game)
    count = sum(values[0] for values in by_game.values())
    found = []
    for _ in range(RESAMPLES):
        drawn = rng.choices(games, k=len(games))
        found.append(sum(by_game[game][1] - by_game[game][said] for game in drawn) / count)
    return _spread(found)


def _share_error(by_game: Mapping[str, Sums], rng: random.Random) -> float:
    """The standard error of the wins as a share of the chances multiplied, resampling
    whole games."""
    games = list(by_game)
    found = []
    for _ in range(RESAMPLES):
        drawn = rng.choices(games, k=len(games))
        found.append(
            sum(by_game[game][1] for game in drawn) / sum(by_game[game][3] for game in drawn)
        )
    return _spread(found)


def _gap_error(by_game: Mapping[str, Sums], rng: random.Random) -> float:
    """The standard error of how much lower the copula's log loss is per parlay,
    resampling whole games."""
    games = list(by_game)
    found = []
    for _ in range(RESAMPLES):
        drawn = rng.choices(games, k=len(games))
        count = sum(by_game[game][0] for game in drawn)
        found.append(sum(by_game[game][5] - by_game[game][4] for game in drawn) / count)
    return _spread(found)


def _spread(values: Sequence[float]) -> float:
    mean = sum(values) / len(values)
    return math.sqrt(sum((value - mean) ** 2 for value in values) / (len(values) - 1))


if __name__ == "__main__":
    main()
