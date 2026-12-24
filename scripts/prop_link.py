# ruff: noqa: T201 - a script whose output is what it prints
"""Measure how a player prop goes with its game's total and side in the NFL (issue #126).

`sportstools promos` lists same-game parlays of a player prop with its game's total. Their
fair chance needs how far the two go together. This measures it on nflverse's public
player stats and schedules (CC BY 4.0), from --first to --last, and prints only totals,
never a player or a game.

    uv run python scripts/prop_link.py
    uv run python scripts/prop_link.py --first 2006 --last 2025 --held-out 2018

nflverse keeps no prop lines, so each player-game gets the line a book would most likely
set: the middle of the player's other games that season. A yards market takes their
median, a count such as receptions the half point under their average rounded up, and an
anytime touchdown is a touchdown or not. A player is counted in a market only when they
played at least `MIN_OTHER_GAMES` other games that season and their line is at least the
market's floor, the regulars a book posts lines for. A push on either leg leaves the
player-game out.

For each market it prints, against the game's over, the player's team covering the
spread and the team winning: how often each leg won, how often both won against how often
they would if unlinked, phi (their correlation counted as won or lost) and the latent
correlation, the correlation of two normal variables, each cut at its leg's chance, that
gives the same chance of both. That is what `PROP_LINKS` in
`src/sportstools/promos/same_game.py` keeps, because it carries a link from one line to
another: an alternate line far from the middle is linked by less, counted as won or lost.
The error is from resampling whole games, since every player in a game shares its total.

It then fits the latent correlation on the seasons before --held-out and checks it on that
season and the ones after: how often both won there, against what the fitted link and
unlinked chances say. A link is used only where it is more than two standard errors from
zero and the held-out seasons agree with it better than with no link.
"""

import argparse
import math
import random
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from statistics import median

from sportstools.projections.nflverse import TEAM_NAMES
from sportstools.promos.same_game import latent_joint

FIRST = 2006
LAST = 2025
HELD_OUT = 2018
MIN_OTHER_GAMES = 5
RESAMPLES = 200
SEED = 126

Row = Mapping[str, object]


@dataclass(frozen=True)
class Market:
    """A prop market by The Odds API's key, and how its line and result are found."""

    key: str
    positions: frozenset[str]
    stat: Callable[[Row], float]
    # "yards": the median of their other games. "count": the half point under their average
    # of them, rounded up. "touchdown": scored or not, with no line.
    kind: str
    # The shortest line, or for a touchdown the lowest share of games scored in, that a
    # book posts for a regular.
    floor: float


def _number(row: Row, name: str) -> float:
    value = row[name]
    return float(value) if isinstance(value, int | float) else 0.0


QB = frozenset({"QB"})
RB = frozenset({"RB"})
CATCHERS = frozenset({"WR", "TE", "RB"})
SCORERS = frozenset({"WR", "TE", "RB"})

MARKETS = (
    Market("player_pass_yds", QB, lambda row: _number(row, "passing_yards"), "yards", 150.0),
    Market("player_pass_attempts", QB, lambda row: _number(row, "attempts"), "count", 20.0),
    Market("player_pass_completions", QB, lambda row: _number(row, "completions"), "count", 12.0),
    Market("player_pass_tds", QB, lambda row: _number(row, "passing_tds"), "count", 0.5),
    Market("player_rush_yds", RB, lambda row: _number(row, "rushing_yards"), "yards", 30.0),
    Market("player_rush_attempts", RB, lambda row: _number(row, "carries"), "count", 8.0),
    Market(
        "player_reception_yds", CATCHERS, lambda row: _number(row, "receiving_yards"), "yards", 25.0
    ),
    Market("player_receptions", CATCHERS, lambda row: _number(row, "receptions"), "count", 2.0),
    Market(
        "player_anytime_td",
        SCORERS,
        lambda row: _number(row, "rushing_tds") + _number(row, "receiving_tds"),
        "touchdown",
        0.2,
    ),
    # A quarterback's rushing, measured apart from a running back's: a book posts these for
    # quarterbacks who run, and their link with the game need not be a running back's.
    Market("qb:player_rush_yds", QB, lambda row: _number(row, "rushing_yards"), "yards", 15.0),
    Market("qb:player_rush_attempts", QB, lambda row: _number(row, "carries"), "count", 3.0),
    Market(
        "qb:player_anytime_td",
        QB,
        lambda row: _number(row, "rushing_tds") + _number(row, "receiving_tds"),
        "touchdown",
        0.2,
    ),
)


@dataclass(frozen=True)
class Game:
    # Points over the total line, and the home team's margin over the spread and outright.
    over: float
    home_cover: float
    home_win: float
    home: str


@dataclass(frozen=True)
class Pair:
    """One player-game: whether the prop went over, with the game's results for their team."""

    season: int
    game: str
    prop: bool
    # None for a push.
    over: bool | None
    cover: bool | None
    win: bool | None


def team_name(name: object) -> str:
    """A team's name as both nflverse's player stats and its schedules give it.

    Its schedules name the Rams STL to 2015, the Chargers SD to 2016 and the Raiders OAK to
    2019, where its player stats name them as they are now in every season. Both are put in
    today's names, or in those seasons their players would count as the visitors in their own
    home games.
    """
    text = str(name)
    return TEAM_NAMES.get(text, text)


def _games(first: int, last: int) -> dict[str, Game]:
    import nflreadpy  # noqa: PLC0415 - polars is slow to load

    found = {}
    rows = nflreadpy.load_schedules(list(range(first, last + 1))).iter_rows(named=True)
    for row in rows:
        spread, line = row["spread_line"], row["total_line"]
        home, away = row["home_score"], row["away_score"]
        if None in (spread, line, home, away):
            continue
        # nflverse's spread_line is the home team's expected margin.
        margin = home - away
        found[row["game_id"]] = Game(
            home + away - line, margin - spread, margin, team_name(row["home_team"])
        )
    return found


def _line(market: Market, others: Sequence[float]) -> float | None:
    if market.kind == "yards":
        line = median(others)
    elif market.kind == "count":
        line = math.floor(sum(others) / len(others)) + 0.5
    else:
        share = sum(1 for value in others if value > 0) / len(others)
        return 0.5 if share >= market.floor else None
    return line if line >= market.floor else None


def _won(value: float) -> bool | None:
    return None if value == 0 else value > 0


def load(first: int, last: int) -> dict[str, list[Pair]]:
    """Every counted player-game of each market, keyed by the market."""
    import nflreadpy  # noqa: PLC0415 - polars is slow to load

    games = _games(first, last)
    stats = nflreadpy.load_player_stats(list(range(first, last + 1)))
    by_player: dict[tuple[str, int], list[Row]] = {}
    for row in stats.iter_rows(named=True):
        if row["game_id"] in games:
            by_player.setdefault((row["player_id"], row["season"]), []).append(row)
    found: dict[str, list[Pair]] = {market.key: [] for market in MARKETS}
    for (_, season), rows in by_player.items():
        if len(rows) <= MIN_OTHER_GAMES:
            continue
        for market in MARKETS:
            if rows[0]["position"] not in market.positions:
                continue
            values = [market.stat(row) for row in rows]
            for index, row in enumerate(rows):
                line = _line(market, values[:index] + values[index + 1 :])
                if line is None or values[index] == line:
                    continue
                game = games[str(row["game_id"])]
                side = 1.0 if team_name(row["team"]) == game.home else -1.0
                found[market.key].append(
                    Pair(
                        season,
                        str(row["game_id"]),
                        values[index] > line,
                        _won(game.over),
                        _won(game.home_cover * side),
                        _won(game.home_win * side),
                    )
                )
    return found


@dataclass(frozen=True)
class Link:
    count: int
    prop: float
    leg: float
    both: float
    phi: float
    latent: float


def _kept(pairs: Sequence[Pair], leg: str) -> list[tuple[bool, bool]]:
    kept = []
    for pair in pairs:
        result = getattr(pair, leg)
        if result is not None:
            kept.append((pair.prop, result))
    return kept


def link(kept: Sequence[tuple[bool, bool]]) -> Link | None:
    count = len(kept)
    if not count:
        return None
    prop = sum(first for first, _ in kept) / count
    leg = sum(second for _, second in kept) / count
    both = sum(first and second for first, second in kept) / count
    spread = math.sqrt(prop * (1 - prop) * leg * (1 - leg))
    phi = (both - prop * leg) / spread if spread else 0.0
    return Link(count, prop, leg, both, phi, latent(prop, leg, both))


def latent(prop: float, leg: float, both: float) -> float:
    """The latent correlation that gives `both` for legs won `prop` and `leg` of the time."""
    low, high = -0.99, 0.99
    for _ in range(60):
        middle = (low + high) / 2
        if latent_joint(prop, leg, middle) < both:
            low = middle
        else:
            high = middle
    return (low + high) / 2


def error(pairs: Sequence[Pair], leg: str, rng: random.Random) -> float:
    """The standard error of the latent correlation, resampling whole games."""
    by_game: dict[str, list[Pair]] = {}
    for pair in pairs:
        by_game.setdefault(pair.game, []).append(pair)
    groups = list(by_game.values())
    found = []
    for _ in range(RESAMPLES):
        drawn = [pair for _ in groups for pair in rng.choice(groups)]
        result = link(_kept(drawn, leg))
        if result is not None:
            found.append(result.latent)
    mean = sum(found) / len(found)
    return math.sqrt(sum((value - mean) ** 2 for value in found) / (len(found) - 1))


def held_out(pairs: Sequence[Pair], leg: str, start: int, rho: float) -> str:
    """How often both won in the held-out seasons, against the fitted link and no link."""
    kept = _kept([pair for pair in pairs if pair.season >= start], leg)
    found = link(kept)
    if found is None:
        return "no held-out games"
    count = found.count
    linked = latent_joint(found.prop, found.leg, rho)
    apart = found.prop * found.leg
    margin = math.sqrt(found.both * (1 - found.both) / count)
    closer = "linked" if abs(found.both - linked) < abs(found.both - apart) else "unlinked"
    return (
        f"held out {count:,}: both {found.both:.4f} ± {margin:.4f}, linked says "
        f"{linked:.4f}, unlinked {apart:.4f}; {closer} is closer"
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--first", type=int, default=FIRST)
    parser.add_argument("--last", type=int, default=LAST)
    parser.add_argument("--held-out", type=int, default=HELD_OUT)
    args = parser.parse_args()
    found = load(args.first, args.last)
    rng = random.Random(SEED)  # noqa: S311 - resampling for an error bar, not a secret
    print("Each prop's over with the game's over, their team covering and their team winning.")
    for market in MARKETS:
        pairs = found[market.key]
        print(
            f"\n{market.key}: {len(pairs):,} player-games, {len({p.game for p in pairs}):,} games"
        )
        for leg in ("over", "cover", "win"):
            whole = link(_kept(pairs, leg))
            if whole is None:
                print(f"  {leg:<6} no games")
                continue
            fit = link(_kept([pair for pair in pairs if pair.season < args.held_out], leg))
            fitted = fit.latent if fit else 0.0
            print(
                f"  {leg:<6} {whole.count:>6,}: prop {whole.prop:.3f}, leg {whole.leg:.3f}, "
                f"both {whole.both:.4f} vs {whole.prop * whole.leg:.4f} unlinked, "
                f"phi {whole.phi:+.3f}, latent {whole.latent:+.3f} ± "
                f"{error(pairs, leg, rng):.3f}"
            )
            print(f"         fit before {args.held_out}: latent {fitted:+.3f}; ", end="")
            print(held_out(pairs, leg, args.held_out, fitted))


if __name__ == "__main__":
    main()
