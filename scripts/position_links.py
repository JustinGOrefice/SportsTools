# ruff: noqa: T201 - a script whose output is what it prints
"""Measure the links the chance to win leaves at 0, by position, and test them (#326).

`sportstools matchups` treats each starter's score as normal around his projection, and
links two starters in one game by `SAME_GAME_LINK` (`src/sportstools/lineup/confidence.py`),
which is 0. That figure was measured only on pairs who can meet in one start/sit call, and
a call never sets a quarterback against a receiver. The backtest's past-season check of the
chance to win (#76) found the favourites given a little more than they won.

This replays the seasons from --first to --last as `sportstools backtest` does, with
standard scoring at --ppr points a reception and the default lineup shape, and takes every
two rostered players in one game. For each pair of positions, teammates and opponents
apart, it prints the link between the two misses (each as a multiple of its spread, as the
backtest measures `SAME_GAME_LINK`), with a 95% margin that counts each week as one unit,
and how many pairs and weeks it rests on.

It then runs the backtest's matchup check twice on the same made-up leagues: once with the
chance to win as it is, and once with the links that come out clearly apart from 0, over
--least pairs or more, put between the starters of those positions. Every other pair keeps
`SAME_GAME_LINK`. It changes no setting itself: using a link is the owner's decision.

    uv run python scripts/position_links.py
    uv run python scripts/position_links.py --first 2013 --last 2026 --leagues 20 --seed 2

It reads nflverse's public statistics (CC BY 4.0) into the tool's cache directory, as the
weekly commands do. It reads no fantasy league, and prints only totals, never a player.
"""

import argparse
import math
import random
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime

from sportstools.backtest.command import (
    default_seasons,
    describe_ppr,
    seasons_to_load,
    standard_scoring,
)
from sportstools.backtest.leagues import (
    DEFAULT_SLOTS,
    DEFAULT_TEAMS,
    _advised,
    _team,
    deal,
    game_pairs,
)
from sportstools.backtest.models import GradedMatchup, WeekReplay
from sportstools.backtest.replay import replay
from sportstools.backtest.scores import (
    PairLink,
    Stated,
    bands,
    fit_spread_scale,
    links_by_position,
    summarize,
)
from sportstools.config import load_settings
from sportstools.lineup.confidence import EVEN, SAME_GAME_LINK, chance_to_outscore
from sportstools.lineup.matchup import Entry, Side, gap
from sportstools.projections.models import POSITIONS
from sportstools.projections.nflverse import load_dataset
from sportstools.projections.sources import DEFAULT_SOURCE, FACTORIES
from sportstools.sleeper.cache import FileCache

FIRST = 2013
PPR = 0.5
LEAGUES = 20
SEED = 1
LEAST = 300

# A link by the two positions, in the order the projections list them, and whether the
# two are teammates.
Links = Mapping[tuple[tuple[str, str], bool], float]


def order(position: str) -> int:
    return POSITIONS.index(position) if position in POSITIONS else len(POSITIONS)


def pair_name(link: PairLink) -> str:
    first, second = link.positions
    if first == second:
        return f"two {first}s, {'teammates' if link.teammates else 'opponents'}"
    whose = "his own" if link.teammates else "the other team's"
    return f"{first} and {whose} {second}"


def supported(links: Sequence[PairLink], least: int) -> dict[tuple[tuple[str, str], bool], float]:
    """The links clearly apart from 0 over at least `least` pairs."""
    return {
        (link.positions, link.teammates): link.link.value
        for link in links
        if link.apart_from_zero and link.link.pairs >= least
    }


def _covariance(first: Entry, second: Entry, links: Links) -> float:
    """How far two starters' scores move together, with a link for their positions."""
    if not first.spread or not second.spread or first.player is None or second.player is None:
        return 0.0
    if not first.player.same_game(second.player):
        return 0.0
    positions = sorted((first.player.position, second.player.position), key=order)
    teammates = first.player.team == second.player.team
    link = links.get(((positions[0], positions[1]), teammates), SAME_GAME_LINK)
    return link * first.spread * second.spread


def linked_gap(mine: Side, opponent: Side, links: Links) -> tuple[float, float]:
    """`matchup.gap`, with a link for each pair of positions in place of one for all."""
    entries = [(entry, 1.0) for entry in mine.entries] + [
        (entry, -1.0) for entry in opponent.entries
    ]
    variance = sum(entry.spread * entry.spread for entry, _ in entries)
    for index, (one, one_sign) in enumerate(entries):
        for other, other_sign in entries[index + 1 :]:
            variance += 2.0 * one_sign * other_sign * _covariance(one, other, links)
    return mine.points - opponent.points, max(variance, 0.0)


def _graded(week: WeekReplay, expected: float, variance: float, outcome: float) -> GradedMatchup:
    spread = math.sqrt(variance)
    chance = chance_to_outscore(expected, spread, 0.0, 0.0)
    if chance < EVEN:
        chance, expected, outcome = 1.0 - chance, -expected, 1.0 - outcome
    return GradedMatchup(week.season, week.week, chance, expected, spread, outcome)


def matchups(
    weeks: Sequence[WeekReplay], links: Links, *, leagues: int, seed: int
) -> tuple[list[GradedMatchup], list[GradedMatchup]]:
    """Every game of the made-up leagues as the backtest deals them: graded with the chance
    to win as it is, and with `links`."""
    as_is, linked = [], []
    for week in weeks:
        for league in range(leagues):
            # The same deal as `leagues.grade_all`. Not for security: the seed only makes
            # the made-up leagues repeatable.
            rng = random.Random(f"{seed}:{week.season}:{week.week}:{league}")  # noqa: S311
            dealt = [
                _team(roster, *_advised(roster, DEFAULT_SLOTS))
                for roster in deal(week.players, DEFAULT_SLOTS, DEFAULT_TEAMS, rng)
            ]
            for index in range(0, len(dealt) - 1, 2):
                first, second = dealt[index], dealt[index + 1]
                if first.scored == second.scored:
                    outcome = 0.5
                else:
                    outcome = float(first.scored > second.scored)
                as_is.append(_graded(week, *gap(first.side, second.side), outcome))
                linked.append(_graded(week, *linked_gap(first.side, second.side, links), outcome))
    return as_is, linked


def _check_lines(label: str, graded: Sequence[Stated]) -> list[str]:
    overall = summarize(graded)
    if overall is None:
        return [f"{label}: no game graded."]
    margin = f" ± {overall.margin:.1%}" if overall.margin is not None else ""
    lines = [
        f"{label}: {overall.calls:,} games, favourites given {overall.stated:.1%} and won "
        f"{overall.right:.1%} ({overall.difference:+.1%}{margin})."
    ]
    for band in bands(graded):
        band_margin = f" ± {band.margin:.1%}" if band.margin is not None else ""
        lines.append(
            f"  {band.low:.0%} to {band.high:.0%}: {band.calls:,} games, given "
            f"{band.stated:.1%}, won {band.right:.1%} ({band.difference:+.1%}{band_margin})"
        )
    fit = fit_spread_scale(graded)
    if fit is not None:
        steady = (
            f" ({fit.low:.2f} to {fit.high:.2f})"
            if fit.low is not None and fit.high is not None
            else ""
        )
        lines.append(f"  Best-fitting team spread: {fit.scale:.2f}{steady}")
    return lines


def link_lines(links: Sequence[PairLink]) -> list[str]:
    lines = []
    for link in links:
        margin = f" ± {link.link.margin:.2f}" if link.link.margin is not None else ""
        apart = {True: "apart from 0", False: "fits 0", None: "too few weeks"}[link.apart_from_zero]
        lines.append(
            f"  {pair_name(link):<36}{link.link.value:+.2f}{margin:<8}  "
            f"{link.link.pairs:>8,} pairs over {link.weeks:>4,} weeks   {apart}"
        )
    return lines


def main(argv: Sequence[str] | None = None) -> None:
    today = datetime.now(UTC)
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--first", type=int, default=FIRST)
    parser.add_argument("--last", type=int, default=default_seasons(today.date())[1])
    parser.add_argument("--ppr", type=float, default=PPR)
    parser.add_argument("--leagues", type=int, default=LEAGUES)
    parser.add_argument("--seed", type=int, default=SEED)
    parser.add_argument("--least", type=int, default=LEAST)
    parser.add_argument("--source", choices=sorted(FACTORIES), default=DEFAULT_SOURCE)
    args = parser.parse_args(argv)

    settings = load_settings()
    seasons = list(range(args.first, args.last + 1))
    dataset = load_dataset(
        seasons_to_load(seasons), settings.cache_dir / "nflverse", FileCache(settings.cache_dir)
    )
    weeks = replay(dataset, seasons, standard_scoring(args.ppr), source=FACTORIES[args.source])
    print(
        f"{args.first} to {args.last}, {describe_ppr(args.ppr)}, the {args.source}, "
        f"{len(weeks):,} weeks, {DEFAULT_TEAMS}-team leagues of the default shape."
    )
    links = links_by_position(game_pairs(weeks, DEFAULT_SLOTS, teams=DEFAULT_TEAMS))
    print("\nLink between two rostered players' misses in one game (95% margin by week):")
    print("\n".join(link_lines(links)))
    used = supported(links, args.least)
    print(
        f"\nLinks used below (apart from 0 over {args.least:,} pairs or more): "
        + (
            ", ".join(
                f"{p[0]}-{p[1]} {'teammates' if t else 'opponents'} {v:+.2f}"
                for (p, t), v in used.items()
            )
            or "none"
        )
    )
    as_is, linked = matchups(weeks, used, leagues=args.leagues, seed=args.seed)
    print(f"\nMatchup check, {args.leagues} leagues a week, seed {args.seed}:")
    print("\n".join(_check_lines(f"As it is (SAME_GAME_LINK {SAME_GAME_LINK:.2f})", as_is)))
    print("\n".join(_check_lines("With the links above", linked)))


if __name__ == "__main__":
    main()
