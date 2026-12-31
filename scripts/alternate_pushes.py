# ruff: noqa: T201 - a script whose output is what it prints
"""Measure whether an alternate line's chance of a push should go by its game's own line (#368).

A whole-number spread or total is a push when the result lands on it, and
`src/sportstools/smart_bets/pushes.py` takes the chance of that from nflverse's results since
2015. The past games it counts can be chosen in two ways:

- by the line: those whose closing line was nearest to the line's own number. For a spread of
  3 they are the games closed near 3, however far its own game's spread is from it;
- by the game: those whose closing line was nearest to this game's own spread or total. For an
  underdog of 7 giving 3 they are the games closed near 7, and the ones that count are those
  the underdog won by exactly 3.

This tries both on past games. Each season is held out in turn, and its games' lines get their
chances from the other seasons alone, by the tool's own code. Every whole number a book could
offer as an alternate line is tried: for the spreads, from the favourite giving --furthest
points to the underdog giving as many, and for both no further than that from the game's own
line. It prints, by how far the line is from the game's own and by which side of it:

- the share that were pushes, and the average chance each way gave them;
- the log loss and the Brier score of each way, and the second's less the first's, with a 95%
  range from drawing the games again. Whole games are drawn and not lines, since the lines of
  one game all rest on the one result;
- in how many of the held-out seasons the second way's log loss was the lower.

A chance of zero that comes true would make the log loss endless, so for that score alone a
chance is held to at least half a game of those it was counted from.

    uv run python scripts/alternate_pushes.py
    uv run python scripts/alternate_pushes.py --min-games 200

It takes about 10 seconds. The spreads go by the game's own since 2026-12-31, as the owner
chose, and the totals by the line's number. It changes no setting. It reads nflverse's public
results and closing lines (CC BY 4.0), as `sportstools` does, into the tool's cache directory,
and prints only totals, never a game.
"""

import argparse
import math
import random
from collections import defaultdict
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from sportstools.config import load_settings
from sportstools.sleeper.cache import FileCache

# `PushChances._nearest` finds the totals closed nearest to a game's own, and `_Nearest` is what
# it answers: the same code as the tool's, not a copy.
from sportstools.smart_bets.pushes import (
    MIN_GAMES,
    PastGame,
    PushChance,
    PushChances,
    _Nearest,
    load_push_chances,
)

# How far a line may be from its game's own, in points, and the most either team gives.
FURTHEST = 14
RESAMPLES = 1000

# The distances from the game's own line the results are given by: each one's name, and the
# furthest a line in it is. The first is the lines at the game's own.
DISTANCES = (
    ("at the game's own", 0.0),
    ("half a point off", 0.5),
    ("1 to 3 points off", 3.0),
    ("3.5 to 7 points off", 7.0),
    ("7.5 points off or more", math.inf),
)
# The lines the choice between the two ways goes by.
FAR_ENOUGH = "1 point off or more"

FAVOURITE_GIVES = "favourite gives"
UNDERDOG_GIVES = "underdog gives"
NOBODY_GIVES = "line of 0"
NO_FAVOURITE = "no favourite"
OVER, UNDER = "above the game's own", "below the game's own"
SIDES = (FAVOURITE_GIVES, UNDERDOG_GIVES, NOBODY_GIVES, NO_FAVOURITE, OVER, UNDER)


@dataclass(frozen=True)
class Tried:
    """One whole-number line on one past game, with its chance of a push each way."""

    # Which game it is on, by its place among all of them, and the season it was played in.
    game: int
    season: int
    # How far the line is from the game's own, in points, and which side of it.
    away: float
    side: str
    pushed: bool
    by_line: PushChance
    by_game: PushChance


class HeldOut:
    """The chances of one season's lines, from the games of every other season alone."""

    def __init__(self, games: Iterable[PastGame], season: int, min_games: int = MIN_GAMES) -> None:
        self.chances = PushChances(
            (game for game in games if game.season != season), min_games=min_games
        )
        self._closed: dict[float, _Nearest | None] = {}

    def spread(self, line: float, own: float) -> PushChance | None:
        """The chance of a spread, for the team whose points in the game's own are `own`."""
        return self.chances.spread(line, own)

    def total(self, line: int, closed: float) -> PushChance | None:
        """The share of the games closed nearest to a total of `closed` whose points landed on
        `line`. With `closed` at the line's own number it is the tool's chance."""
        if closed not in self._closed:
            self._closed[closed] = self.chances._nearest(
                [
                    (abs(game.total - closed), game.points, game.season)
                    for game in self.chances.games
                    if game.total is not None
                ]
            )
        near = self._closed[closed]
        if near is None:
            return None
        share = near.ends[line] / near.games
        return PushChance(share, near.games, near.reach, near.first_season, near.last_season)


def spread_lines(
    number: int, game: PastGame, held: HeldOut, furthest: int = FURTHEST
) -> list[Tried]:
    """Every whole-number spread tried on a game. A line is named by the points its favourite
    gives, negative where the underdog gives them, and the home team stands for the favourite
    in a game with none."""
    if game.spread is None:
        return []
    gives = abs(game.spread)
    margin = game.margin if game.spread >= 0 else -game.margin
    tried = []
    for line in range(-furthest, furthest + 1):
        away = abs(line - gives)
        # The favourite's side of the line, which it gives `line` points on.
        by_line, by_game = held.spread(-line, -line), held.spread(-line, -gives)
        if away > furthest or by_line is None or by_game is None:
            continue
        if gives == 0:
            side = NO_FAVOURITE
        elif line == 0:
            side = NOBODY_GIVES
        else:
            side = FAVOURITE_GIVES if line > 0 else UNDERDOG_GIVES
        tried.append(Tried(number, game.season, away, side, margin == line, by_line, by_game))
    return tried


def total_lines(
    number: int, game: PastGame, held: HeldOut, furthest: int = FURTHEST
) -> list[Tried]:
    """Every whole-number total tried on a game."""
    if game.total is None:
        return []
    tried = []
    for line in range(math.ceil(game.total - furthest), math.floor(game.total + furthest) + 1):
        by_line, by_game = held.total(line, line), held.total(line, game.total)
        if by_line is None or by_game is None:
            continue
        side = OVER if line > game.total else UNDER
        away = abs(line - game.total)
        pushed = game.points == line
        tried.append(Tried(number, game.season, away, side, pushed, by_line, by_game))
    return tried


def try_lines(
    games: Sequence[PastGame],
    lines: Callable[[int, PastGame, HeldOut, int], list[Tried]],
    *,
    min_games: int = MIN_GAMES,
    furthest: int = FURTHEST,
) -> list[Tried]:
    """Every line `lines` finds on every game, each season's from the other seasons."""
    held = {season: HeldOut(games, season, min_games) for season in {g.season for g in games}}
    return [
        tried
        for number, game in enumerate(games)
        for tried in lines(number, game, held[game.season], furthest)
    ]


def log_loss(chance: PushChance, pushed: bool) -> float:
    """A chance's log loss, with the chance held to half a game of those it rests on."""
    least = 0.5 / chance.games
    held = min(max(chance.probability, least), 1.0 - least)
    return -math.log(held if pushed else 1.0 - held)


def brier(chance: PushChance, pushed: bool) -> float:
    return (chance.probability - pushed) ** 2


@dataclass(frozen=True)
class Score:
    """How one score came out for the two ways, on average for each line."""

    by_line: float
    by_game: float
    # The second less the first, below 0 where going by the game did better, and its range.
    difference: float
    low: float
    high: float


@dataclass(frozen=True)
class Row:
    """What came of one group of lines."""

    name: str
    lines: int
    games: int
    # The share of them that were pushes, and the average chance each way gave them.
    pushed: float
    by_line: float
    by_game: float
    log: Score
    brier: Score
    # In how many seasons the log loss by the game was the lower, and of how many.
    better: int
    seasons: int


def _scores(
    tried: Sequence[Tried], kinds: Sequence[Callable[[PushChance, bool], float]], draws: int
) -> list[Score]:
    """Each kind of score, with the range of its difference from drawing the games again."""
    lines: defaultdict[int, int] = defaultdict(int)
    sums = [(defaultdict[int, float](float), defaultdict[int, float](float)) for _ in kinds]
    for each in tried:
        lines[each.game] += 1
        for kind, (first, second) in zip(kinds, sums, strict=True):
            first[each.game] += kind(each.by_line, each.pushed)
            second[each.game] += kind(each.by_game, each.pushed)
    games = sorted(lines)
    counts = [lines[game] for game in games]
    gaps = [[second[game] - first[game] for game in games] for first, second in sums]
    # Not for security: the seed only makes the ranges repeatable.
    rng = random.Random(1)  # noqa: S311
    drawn: list[list[float]] = [[] for _ in kinds]
    for _ in range(draws):
        picked = rng.choices(range(len(games)), k=len(games))
        count = sum(counts[index] for index in picked)
        for gap, found in zip(gaps, drawn, strict=True):
            found.append(sum(gap[index] for index in picked) / count)
    scores = []
    for (first, second), gap, found in zip(sums, gaps, drawn, strict=True):
        found.sort()
        scores.append(
            Score(
                sum(first.values()) / len(tried),
                sum(second.values()) / len(tried),
                sum(gap) / len(tried),
                found[int(0.025 * len(found))],
                found[min(len(found) - 1, int(0.975 * len(found)))],
            )
        )
    return scores


def row(name: str, tried: Sequence[Tried], draws: int = RESAMPLES) -> Row | None:
    """One group of lines, scored both ways. None when there are none."""
    if not tried:
        return None
    seasons: defaultdict[int, float] = defaultdict(float)
    for each in tried:
        seasons[each.season] += log_loss(each.by_game, each.pushed)
        seasons[each.season] -= log_loss(each.by_line, each.pushed)
    log, squared = _scores(tried, (log_loss, brier), draws)
    return Row(
        name,
        len(tried),
        len({each.game for each in tried}),
        sum(each.pushed for each in tried) / len(tried),
        sum(each.by_line.probability for each in tried) / len(tried),
        sum(each.by_game.probability for each in tried) / len(tried),
        log,
        squared,
        sum(gap < 0 for gap in seasons.values()),
        len(seasons),
    )


def distance(away: float) -> str:
    """The name of the group a line this far from its game's own is in."""
    return next(name for name, furthest in DISTANCES if away <= furthest)


def rows(tried: Sequence[Tried], draws: int = RESAMPLES) -> list[Row]:
    """The lines at least a point from their game's own, which the choice goes by; every line by
    its distance from it; and those at least a point off by their side of it."""
    far = [each for each in tried if each.away >= 1]
    groups = [(FAR_ENOUGH, far)]
    groups += [
        (name, [each for each in tried if distance(each.away) == name]) for name, _ in DISTANCES
    ]
    groups += [(side, [each for each in far if each.side == side]) for side in SIDES]
    return [found for name, each in groups if (found := row(name, each, draws)) is not None]


def _score(score: Score) -> str:
    """A score each way, and its difference in thousandths, the size the differences come in."""
    gap, low, high = (1000 * value for value in (score.difference, score.low, score.high))
    return f"{score.by_line:.4f} {score.by_game:.4f} {gap:+.2f} ({low:+.2f} to {high:+.2f})"


def report(title: str, found: Sequence[Row]) -> list[str]:
    """The table printed for the spreads or the totals."""
    lines = [
        title,
        f"  {'':22} {'lines':>7} {'games':>6}  {'pushed':>6} {'by line':>7} {'by game':>7}  "
        f"{'log loss of each, and the difference':38} "
        f"{'Brier score of each, and the difference':38} seasons",
    ]
    lines += [
        f"  {each.name:22} {each.lines:7,} {each.games:6,}  {each.pushed:6.2%} "
        f"{each.by_line:7.2%} {each.by_game:7.2%}  {_score(each.log):38} "
        f"{_score(each.brier):38} {each.better} of {each.seasons}"
        for each in found
    ]
    return lines


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--min-games", type=int, default=MIN_GAMES, help="the fewest games a chance rests on"
    )
    parser.add_argument(
        "--furthest", type=int, default=FURTHEST, help="points a line may be from the game's own"
    )
    parser.add_argument("--resamples", type=int, default=RESAMPLES, help="draws behind a range")
    parser.add_argument("--cache-dir", type=Path, help="where nflverse's files are kept")
    args = parser.parse_args(argv)
    if min(args.min_games, args.furthest, args.resamples) < 1:
        parser.error("--min-games, --furthest and --resamples must be at least 1")
    cache_dir = args.cache_dir or load_settings().cache_dir
    today = datetime.now(UTC).astimezone().date()
    games = load_push_chances(cache_dir / "nflverse", FileCache(cache_dir), today).games
    seasons = sorted({game.season for game in games})
    print(
        f"{len(games):,} NFL games from {seasons[0]} to {seasons[-1]}, each season held out in "
        f"turn, with at least {args.min_games} past games behind each chance."
    )
    print("A difference is in thousandths, below 0 where going by the game's own line did better.")
    kinds = (("Spreads", spread_lines), ("Totals", total_lines))
    for title, lines in kinds:
        tried = try_lines(games, lines, min_games=args.min_games, furthest=args.furthest)
        print()
        print("\n".join(report(title, rows(tried, args.resamples))))
    print()
    print("Results and closing lines: nflverse (CC BY 4.0).")


if __name__ == "__main__":
    main()
