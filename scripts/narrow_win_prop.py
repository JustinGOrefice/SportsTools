# ruff: noqa: T201 - a script whose output is what it prints
"""Check a favourite winning without covering, beside a player prop, in the NFL (issue #126).

A favourite's moneyline with the underdog's spread wins when the favourite wins by less
than the points. `sportstools promos` counts that with a player prop as the favourite
winning with the prop, less the favourite covering with the prop: covering is part of
winning, so what is left is the narrow win. Each of the two is a pair the tool already
prices, with the prop's latent link with its team winning and with its team covering, as
`scripts/prop_link.py` measures them. A difference of two close chances carries both
their errors, so this checks it against what happened, on nflverse's public player stats
and schedules (CC BY 4.0), and prints only totals, never a player or a game.

    uv run python scripts/narrow_win_prop.py
    uv run python scripts/narrow_win_prop.py --first 2006 --last 2025 --held-out 2018

A game counts when it has a half-point spread, prices for both moneylines and both sides
of the spread, and no tie; its fair chances of the favourite winning and covering have
the margin removed by the power method, as the tool does. Each player-game gets the line a
book would most likely set, as `scripts/prop_link.py` sets it, for the same regulars.

The links, and each market's chance of its over, are fitted on the seasons before
--held-out. On that season and the ones after, for each market and each side of the prop,
it adds up how often the prop and the narrow win both happened, what the difference says,
and what the narrow win's chance times the prop's says, which is no link, then each side
pooled over the markets. The error is from resampling whole games, since every player in
a game shares its result.
"""

import argparse
import math
import random
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from prop_link import MARKETS, latent, team_name
from prop_pair_link import Prop, load

from sportstools.odds.maths import decimal_from_american, fair_probabilities
from sportstools.promos.same_game import latent_joint

FIRST = 2006
LAST = 2025
HELD_OUT = 2018
RESAMPLES = 200
SEED = 126
SIDES = ("over", "under")


@dataclass(frozen=True)
class Priced:
    """A game with its favourite's fair chances, and how it went for the favourite."""

    season: int
    favourite: str
    win: float
    cover: float
    won: bool
    covered: bool


def priced_games(first: int, last: int) -> dict[str, Priced]:
    """Each counted game, by nflverse's game id."""
    import nflreadpy  # noqa: PLC0415 - polars is slow to load

    rows = nflreadpy.load_schedules(list(range(first, last + 1))).iter_rows(named=True)
    found = {}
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
        side = 0 if spread > 0 else 1
        margin = (home - away) * (1 if side == 0 else -1)
        found[row["game_id"]] = Priced(
            row["season"],
            team_name(row["home_team"] if side == 0 else row["away_team"]),
            win[side],
            cover[side],
            margin > 0,
            margin > abs(spread),
        )
    return found


# Each market's latent link with its player's team winning and covering, by market number
# and "win" or "cover", and each market's chance of its over.
Fitted = tuple[dict[tuple[int, str], float], dict[int, float]]


def fit(props: Sequence[Prop], games: Mapping[str, Priced], held_out: int) -> Fitted:
    """The links and chances, on the seasons before `held_out`."""
    counts: dict[tuple[int, str], list[int]] = {}
    overs: dict[int, list[int]] = {}
    for prop in props:
        game = games.get(prop.game)
        if game is None or prop.season >= held_out:
            continue
        held = overs.setdefault(prop.market, [0, 0])
        held[0] += 1
        held[1] += prop.over
        favoured = prop.team == game.favourite
        for leg, result in (
            ("win", game.won == favoured),
            ("cover", game.covered == favoured),
        ):
            count = counts.setdefault((prop.market, leg), [0, 0, 0, 0])
            count[0] += 1
            count[1] += prop.over
            count[2] += result
            count[3] += prop.over and result
    links = {
        key: latent(over / count, leg / count, both / count)
        for key, (count, over, leg, both) in counts.items()
    }
    chances = {market: over / count for market, (count, over) in overs.items()}
    return links, chances


def narrow(prop: float, game: Priced, favoured: bool, win: float, cover: float) -> float:
    """The chance the favourite wins without covering and the prop wins, from the prop's
    chance and its links with its own team winning and covering.

    For the favourite's player it is their team winning with the prop, less their team
    covering with it. For the underdog's it is their team covering, which the underdog
    does when it loses by less than the points, less their team winning with it.
    """
    if favoured:
        found = latent_joint(game.win, prop, win) - latent_joint(game.cover, prop, cover)
    else:
        found = latent_joint(1.0 - game.cover, prop, cover) - latent_joint(
            1.0 - game.win, prop, win
        )
    return max(found, 0.0)


# For one cell and one game: player-games, both happened, the difference's chance and no
# link's, added up.
Sums = list[float]


def held_out_sums(
    props: Sequence[Prop], games: Mapping[str, Priced], fitted: Fitted, start: int
) -> dict[tuple[int, str], dict[str, Sums]]:
    """Each market and side's sums on the seasons from `start`, by game."""
    links, chances = fitted
    sums: dict[tuple[int, str], dict[str, Sums]] = {}
    for prop in props:
        game = games.get(prop.game)
        if game is None or prop.season < start or prop.market not in chances:
            continue
        favoured = prop.team == game.favourite
        happened = game.won and not game.covered
        for side in SIDES:
            sign = 1.0 if side == "over" else -1.0
            chance = chances[prop.market] if side == "over" else 1.0 - chances[prop.market]
            win = sign * links[(prop.market, "win")]
            cover = sign * links[(prop.market, "cover")]
            said = narrow(chance, game, favoured, win, cover)
            apart = (game.win - game.cover) * chance
            both = happened and prop.over == (side == "over")
            held = sums.setdefault((prop.market, side), {}).setdefault(prop.game, [0.0] * 4)
            for index, value in enumerate((1.0, both, said, apart)):
                held[index] += value
    return sums


def _miss_error(by_game: Mapping[str, Sums], said: int, rng: random.Random) -> float:
    """The standard error of how far the chance at `said` is from what happened, per
    player-game, resampling whole games."""
    games = list(by_game)
    found = []
    for _ in range(RESAMPLES):
        drawn = rng.choices(games, k=len(games))
        count = sum(by_game[game][0] for game in drawn)
        found.append(sum(by_game[game][1] - by_game[game][said] for game in drawn) / count)
    mean = sum(found) / len(found)
    return math.sqrt(sum((value - mean) ** 2 for value in found) / (len(found) - 1))


def show(label: str, by_game: Mapping[str, Sums], rng: random.Random) -> tuple[float, float]:
    """One cell's line, and how many errors the difference and no link each missed by."""
    count, both, said, apart = (sum(values[i] for values in by_game.values()) for i in range(4))
    error = _miss_error(by_game, 2, rng)
    missed = (both - said) / count
    missed_apart = (both - apart) / count
    closer = "difference" if abs(missed) < abs(missed_apart) else "no link"
    print(
        f"  {label:<34} {count:>7,.0f}: both {both / count:.4f}, difference "
        f"{said / count:.4f} (miss {missed:+.4f} ± {error:.4f}, {abs(missed) / error:.1f} "
        f"errors), no link {apart / count:.4f}; {closer} is closer"
    )
    return abs(missed) / error, abs(missed_apart) / error


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--first", type=int, default=FIRST)
    parser.add_argument("--last", type=int, default=LAST)
    parser.add_argument("--held-out", type=int, default=HELD_OUT)
    args = parser.parse_args()
    games = priced_games(args.first, args.last)
    props = load(args.first, args.last)
    fitted = fit(props, games, args.held_out)
    sums = held_out_sums(props, games, fitted, args.held_out)
    rng = random.Random(SEED)  # noqa: S311 - resampling for an error bar, not a secret
    held = sum(1 for game in games.values() if game.season >= args.held_out)
    print(
        f"Held out from {args.held_out}: {held:,} priced games, links fitted before it. "
        "For each market and side: player-games, how often the prop and the narrow win "
        "both happened, what the difference and no link say, and the difference's miss."
    )
    # Each side pooled over the markets: the two sides together add up to the narrow win
    # alone, which says nothing of the links.
    pooled: dict[str, dict[str, Sums]] = {side: {} for side in SIDES}
    beyond_two = beyond_three = closer = 0
    for (market, side), by_game in sorted(sums.items()):
        errors, errors_apart = show(f"{MARKETS[market].key} {side}", by_game, rng)
        beyond_two += errors > 2.0  # noqa: PLR2004 - two standard errors
        beyond_three += errors > 3.0  # noqa: PLR2004 - three standard errors
        closer += errors < errors_apart
        for game, values in by_game.items():
            total = pooled[side].setdefault(game, [0.0] * 4)
            for index, value in enumerate(values):
                total[index] += value
    print()
    for side in SIDES:
        show(f"Every market, {side}", pooled[side], rng)
    print(
        f"  Of {len(sums)} cells, {beyond_two} miss by more than two errors and "
        f"{beyond_three} by more than three; the difference is closer in {closer}."
    )


if __name__ == "__main__":
    main()
