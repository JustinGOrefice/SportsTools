# ruff: noqa: T201 - a script whose output is what it prints
"""Find why the chance to win a matchup runs a little high (#336).

The backtest's past-season check gives the favourites of its made-up matchups a little more
than they win, and `scripts/position_links.py` ruled out the links between players in one
game. This replays the seasons from --first to --last as `sportstools backtest` does, with
the usage model, standard scoring at --ppr points a reception and the default lineup shape,
deals the same made-up leagues, and looks at what the chance rests on:

- how far players missed for the spread stated: every player projected, those who start, and
  the starters in the lower and the upper half of the five-point steps that
  `src/sportstools/projections/spread.py` gives one spread each. Beside it, the same with a
  spread read off a line between the steps;
- how much of a projected difference between two starters of one position was there in their
  scores, how far the lowest, middle and highest projected third of them finished from their
  projections, and whether that goes with how the last game went;
- what the shape of the scores does by itself: with every projection and spread made exactly
  right, and each miss drawn again from the real ones, which multiple of the spreads fits the
  lineups best, and which fits the start/sit calls;
- what each change to one of these does to the chance to win and to the start/sit calls. What
  a change needs fitted is fitted on the seasons to --fit-last and tried on those after it,
  and the other way round, so no season is graded on a figure it helped to fit.

Every margin is 95% and counts each week as one unit. The margin on how far a change moves the
chance takes what was fitted as given, so it leaves out how far that fit could be off. It
changes no setting: that is the owner's decision.

    uv run python scripts/matchup_lean.py
    uv run python scripts/matchup_lean.py --seed 2 --ppr 1

It reads nflverse's public statistics (CC BY 4.0) into the tool's cache directory, as the
weekly commands do. It reads no fantasy league, and prints only totals, never a player.
"""

import argparse
import math
import random
from bisect import bisect_right
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Mapping, Sequence
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime
from itertools import pairwise
from pathlib import Path

from sportstools.backtest.command import (
    default_seasons,
    describe_ppr,
    seasons_to_load,
    standard_scoring,
)

# The deal, the advice and the margins are the backtest's own code, not a copy.
from sportstools.backtest.compare import _difference
from sportstools.backtest.leagues import (
    DEFAULT_SEED,
    DEFAULT_SLOTS,
    DEFAULT_TEAMS,
    _advised,
    deal,
)
from sportstools.backtest.models import GradedPlayer, WeekReplay
from sportstools.backtest.replay import replay_season, season_window
from sportstools.backtest.scores import (
    Band,
    SpreadFit,
    _scale_loss,
    _weekly_margin,
    fit_spread_scale,
    summarize,
)
from sportstools.config import load_settings
from sportstools.lineup.confidence import chance_to_outscore
from sportstools.projections.model import FITTED_SEASONS
from sportstools.projections.models import PLAYER_POSITIONS, Dataset
from sportstools.projections.nflverse import ATTRIBUTION, SNAP_FIRST_SEASON, load_dataset
from sportstools.projections.outlook import Projector
from sportstools.projections.sources import MODEL, source_factory
from sportstools.projections.spread import (
    BUCKET_EDGES,
    MIN_SAMPLES,
    Sample,
    SpreadModel,
    backtest,
    backtest_weeks,
)
from sportstools.sleeper.cache import FileCache
from sportstools.sleeper.models import ScoringSettings

FIRST_SEASON = SNAP_FIRST_SEASON
FIT_LAST = FITTED_SEASONS[1]
LEAGUES = 20
PPR = 0.5
WORKERS = 8

# How often the misses are drawn again, and one call in how many is fitted then: the calls
# repeat the same players, so a share of them fits the same spread sooner.
REDRAWS = 16
CALL_SHARE = 5

# The width of the groups of projections whose misses are drawn from each other, and the
# fewest misses in one. A smaller group draws from its whole position.
SHAPE_STEP = 2.5
SHAPE_LEAST = 100

# The fewest games a player has before his last one, for an average to set that one against.
PAST_GAMES = 3

# The positions whose projected differences are corrected in the changes tried.
RECEIVERS = ("WR",)
CATCHERS_AND_KICKERS = ("WR", "TE", "K")

When = tuple[int, int]
# A straight line: where it starts and how steep it is.
Line = tuple[float, float]


@dataclass(frozen=True)
class Figure:
    """A measured figure with its 95% margin by week. None with too few weeks."""

    value: float
    margin: float | None

    def __str__(self) -> str:
        margin = "" if self.margin is None else f" ± {self.margin:.2f}"
        return f"{self.value:.2f}{margin}"


@dataclass(frozen=True)
class Told:
    """A comparison told from the side it favours: two lineups, or a call's two players."""

    when: When
    confidence: float
    gap: float
    spread: float
    outcome: float


def tell(when: When, gap: float, spread: float, finished: float) -> Told:
    """The comparison from the side `gap` favours, with whether it came out ahead."""
    if gap < 0.0:
        gap, finished = -gap, -finished
    outcome = 0.5 if finished == 0.0 else float(finished > 0.0)
    return Told(when, chance_to_outscore(gap, spread, 0.0, 0.0), gap, spread, outcome)


class SmoothSpread:
    """The typical miss read off a line between the five-point steps.

    `SpreadModel` gives every projection in a step the step's typical miss. This takes the
    same past misses, puts each step's mean square miss at the step's average projection and
    reads a projection off the straight line between two of those, flat past either end.
    A step with too few misses is left out, and a position with none has `SpreadModel`'s.
    """

    def __init__(self, samples: Iterable[Sample]) -> None:
        kept = list(samples)
        self._steps = SpreadModel(kept)
        grouped: dict[tuple[str, int], list[Sample]] = defaultdict(list)
        for sample in kept:
            grouped[sample.position, bisect_right(BUCKET_EDGES, sample.projected)].append(sample)
        self._points: dict[str, list[tuple[float, float]]] = defaultdict(list)
        for (position, _), group in sorted(grouped.items()):
            if len(group) >= MIN_SAMPLES:
                size = sum(sample.projected for sample in group) / len(group)
                square = sum((s.actual - s.projected) ** 2 for s in group) / len(group)
                self._points[position].append((size, square))

    def spread(self, position: str, projected: float) -> float:
        points = self._points.get(position)
        if not points:
            return self._steps.typical_miss(position, projected)
        if projected <= points[0][0]:
            return math.sqrt(points[0][1])
        for (low, at_low), (high, at_high) in pairwise(points):
            if projected <= high:
                share = (projected - low) / (high - low)
                return math.sqrt(at_low + share * (at_high - at_low))
        return math.sqrt(points[-1][1])


@dataclass(frozen=True)
class Game:
    """Two made-up lineups that play each other, as places in the table's players."""

    when: When
    first: tuple[int, ...]
    second: tuple[int, ...]


@dataclass(frozen=True)
class Table:
    """Replayed weeks as the made-up leagues play them. Players are told by their place in
    `players`, so another projection or spread for each can be put in."""

    players: tuple[GradedPlayer, ...]
    # Each player's spread read off the line between the steps.
    smooth: tuple[float, ...]
    games: tuple[Game, ...]
    # Each start/sit call's starter and alternative.
    calls: tuple[tuple[int, int], ...]

    @property
    def points(self) -> list[float]:
        return [player.projected for player in self.players]

    @property
    def spreads(self) -> list[float]:
        return [player.spread for player in self.players]

    @property
    def scored(self) -> list[float]:
        return [player.actual for player in self.players]

    @property
    def starts(self) -> Counter[int]:
        """How many made-up lineups each player starts in."""
        return Counter(place for game in self.games for place in (*game.first, *game.second))


def merge(tables: Iterable[Table]) -> Table:
    """Several tables as one, each one's players after those of the tables before it."""
    players: list[GradedPlayer] = []
    smooth: list[float] = []
    games: list[Game] = []
    calls: list[tuple[int, int]] = []
    for table in tables:
        past = len(players)
        players += table.players
        smooth += table.smooth
        games += [
            Game(
                game.when,
                tuple(past + place for place in game.first),
                tuple(past + place for place in game.second),
            )
            for game in table.games
        ]
        calls += [(past + starter, past + other) for starter, other in table.calls]
    return Table(tuple(players), tuple(smooth), tuple(games), tuple(calls))


def smooth_spreads(
    dataset: Dataset, season: int, scoring: ScoringSettings, weeks: Sequence[WeekReplay]
) -> list[float]:
    """Each replayed player's spread off the line between the steps, from the same past
    misses as his own spread: those of the weeks before, this season and last."""
    projector = Projector(dataset, source=source_factory(MODEL)(dataset))
    past: dict[When, list[Sample]] = {}
    found = []
    for week in weeks:
        before = backtest_weeks(dataset.schedule, season, week.week)
        for when in before:
            if when not in past:
                past[when] = backtest(projector.source, dataset, scoring, [when])
        model = SmoothSpread(sample for when in before for sample in past[when])
        found += [model.spread(player.position, player.projected) for player in week.players]
    return found


def dealt(
    weeks: Sequence[WeekReplay],
    smooth: Sequence[float],
    leagues: int,
    seed: int,
    teams: int = DEFAULT_TEAMS,
) -> Table:
    """The lineups and calls of the leagues `backtest.leagues.grade_all` deals."""
    players: list[GradedPlayer] = []
    games: list[Game] = []
    calls: list[tuple[int, int]] = []
    for week in weeks:
        place = {player.player_id: len(players) + at for at, player in enumerate(week.players)}
        players += week.players
        for league in range(leagues):
            # Not for security: the seed only makes the made-up leagues repeatable.
            rng = random.Random(f"{seed}:{week.season}:{week.week}:{league}")  # noqa: S311
            lineups = []
            for roster in deal(week.players, DEFAULT_SLOTS, teams, rng):
                advice, _ = _advised(roster, DEFAULT_SLOTS)
                lineups.append(tuple(place[c.player.player_id] for c in advice.calls if c.player))
                calls += [
                    (place[call.player.player_id], place[call.alternative.player_id])
                    for call in advice.calls
                    if call.player and call.alternative and call.confidence is not None
                ]
            games += [
                Game((week.season, week.week), first, second)
                for first, second in zip(lineups[0::2], lineups[1::2], strict=False)
            ]
    return Table(tuple(players), tuple(smooth), tuple(games), tuple(calls))


def season_table(season: int, ppr: float, leagues: int, seed: int, cache_dir: Path) -> Table:
    """One season replayed and dealt."""
    scoring = standard_scoring(ppr)
    loaded = load_dataset(seasons_to_load([season]), cache_dir / "nflverse", FileCache(cache_dir))
    dataset = season_window(loaded, season)
    weeks = replay_season(dataset, season, scoring, source=source_factory(MODEL))
    smooth = smooth_spreads(dataset, season, scoring, weeks)
    return dealt(weeks, smooth, leagues, seed, DEFAULT_TEAMS)


def tell_games(
    table: Table,
    points: Sequence[float],
    spreads: Sequence[float],
    widen: float = 1.0,
    scored: Sequence[float] | None = None,
) -> list[Told]:
    """Each game with these projections and spreads, and each lineup's spread `widen` times
    as wide. `scored` stands in for what the players scored."""
    results = table.scored if scored is None else scored
    told = []
    for game in table.games:
        gap = sum(points[p] for p in game.first) - sum(points[p] for p in game.second)
        finished = sum(results[p] for p in game.first) - sum(results[p] for p in game.second)
        spread = math.sqrt(sum(spreads[p] ** 2 for p in (*game.first, *game.second)))
        told.append(tell(game.when, gap, widen * spread, finished))
    return told


def tell_calls(
    table: Table,
    points: Sequence[float],
    spreads: Sequence[float],
    widen: float = 1.0,
    scored: Sequence[float] | None = None,
) -> list[Told]:
    """Each start/sit call, as `tell_games` gives each game."""
    results = table.scored if scored is None else scored
    return [
        tell(
            _when(table.players[starter]),
            points[starter] - points[other],
            widen * math.hypot(spreads[starter], spreads[other]),
            results[starter] - results[other],
        )
        for starter, other in table.calls
    ]


def _when(player: GradedPlayer) -> When:
    return (player.season, player.week)


def share(rows: Iterable[tuple[When, float, float]]) -> Figure | None:
    """One total over another, each row its week and what it adds to the two. None when the
    second comes to nothing."""
    kept = list(rows)
    below = sum(row[2] for row in kept)
    if below <= 0.0:
        return None
    value = sum(row[1] for row in kept) / below
    residuals = ((when, above - value * under) for when, above, under in kept)
    return Figure(value, _weekly_margin(residuals, below))


def miss_size(
    table: Table, spreads: Sequence[float], weights: Mapping[int, float]
) -> Figure | None:
    """How far the players weighted missed, over the spread stated: the root of their mean
    square miss over their mean square spread. 1 is a spread of the right size."""
    found = share(
        (
            _when(table.players[place]),
            weight * table.players[place].miss ** 2,
            weight * spreads[place] ** 2,
        )
        for place, weight in weights.items()
    )
    if found is None:
        return None
    root = math.sqrt(found.value)
    # The margin of a square root, to the first order.
    return Figure(root, None if found.margin is None else found.margin / (2.0 * root))


def upper_half(projected: float) -> bool:
    """Whether a projection is in the upper half of its five-point step. Past the last edge
    there is no step, so it is not."""
    step = BUCKET_EDGES[0]
    return projected < BUCKET_EDGES[-1] and projected % step >= step / 2.0


def lower_half(projected: float) -> bool:
    return projected < BUCKET_EDGES[-1] and not upper_half(projected)


def slope(table: Table, position: str) -> Figure | None:
    """How much of a projected difference between two starters of one position, in one week,
    was there in their scores: 1 is all of it. Each counts as often as he starts."""
    weeks: dict[When, list[tuple[float, float, float]]] = defaultdict(list)
    for place, times in table.starts.items():
        player = table.players[place]
        if player.position == position:
            weeks[_when(player)].append((float(times), player.projected, player.actual))
    rows = []
    for when, group in weeks.items():
        total = sum(times for times, _, _ in group)
        projected = sum(times * points for times, points, _ in group) / total
        scored = sum(times * points for times, _, points in group) / total
        rows += [
            (when, times * (p - projected) * (s - scored), times * (p - projected) ** 2)
            for times, p, s in group
        ]
    return share(rows)


def thirds(table: Table, position: str) -> list[Figure | None]:
    """How far the starters at one position finished from their projections, on average: the
    third of the starts projected lowest, the middle third and the highest."""
    ranked = sorted(
        (table.players[place].projected, place, times)
        for place, times in table.starts.items()
        if table.players[place].position == position
    )
    total = sum(times for _, _, times in ranked)
    groups: list[list[tuple[When, float, float]]] = [[], [], []]
    before = 0
    for _, place, times in ranked:
        player = table.players[place]
        groups[3 * before // total].append((_when(player), times * player.miss, float(times)))
        before += times
    return [share(group) for group in groups]


def last_games(table: Table) -> dict[int, float]:
    """How far each player's last game before a week was above his average in the games before
    that one, this season and last, by his place in the table. Only the games replayed count,
    and a player with fewer than `PAST_GAMES` of them before his last has none."""
    by_player: dict[str, list[tuple[When, int]]] = defaultdict(list)
    for place, player in enumerate(table.players):
        by_player[player.player_id].append((_when(player), place))
    found = {}
    for games in by_player.values():
        games.sort()
        for at, ((season, _), place) in enumerate(games):
            past = [
                table.players[earlier].actual
                for (year, _), earlier in games[:at]
                if year >= season - 1
            ]
            if len(past) > PAST_GAMES:
                found[place] = past[-1] - sum(past[:-1]) / (len(past) - 1)
    return found


def last_game_lean(table: Table, position: str, last: Mapping[int, float]) -> Figure | None:
    """How many points a starter finished above his projection for each point his last game
    was above his average, set against the week's other starters at his position with their
    projections held level. Below 0 the projections lean on the last game too hard."""
    weeks: dict[When, list[tuple[float, float, float, float]]] = defaultdict(list)
    for place, times in table.starts.items():
        player = table.players[place]
        if player.position == position and place in last:
            row = (float(times), player.projected, last[place], player.miss)
            weeks[_when(player)].append(row)
    level = []
    for when, group in weeks.items():
        total = sum(row[0] for row in group)
        middle = [sum(row[0] * row[at] for row in group) / total for at in (1, 2, 3)]
        level += [
            (when, times, points - middle[0], above - middle[1], miss - middle[2])
            for times, points, above, miss in group
        ]
    across = sum(times * points * points for _, times, points, _, _ in level)
    if across <= 0.0:
        return None
    # What the projection says of the last game is taken out of it first.
    held = sum(times * points * above for _, times, points, above, _ in level) / across
    return share(
        (when, times * (above - held * points) * miss, times * (above - held * points) ** 2)
        for when, times, points, above, miss in level
    )


def fitted_line(table: Table, position: str) -> Line:
    """The score to expect of a starter at one position for his projection, as a line
    through the starters' averages with the slope `slope` gives."""
    steep = slope(table, position)
    group = [
        (times, table.players[place])
        for place, times in table.starts.items()
        if table.players[place].position == position
    ]
    if steep is None or not group:
        return (0.0, 1.0)
    total = sum(times for times, _ in group)
    projected = sum(times * player.projected for times, player in group) / total
    scored = sum(times * player.actual for times, player in group) / total
    return (scored - steep.value * projected, steep.value)


def corrected(table: Table, lines: Mapping[str, Line]) -> list[float]:
    """Each player's projection, read off his position's line where it has one."""
    points = []
    for player in table.players:
        start, steep = lines.get(player.position, (0.0, 1.0))
        points.append(start + steep * player.projected)
    return points


@dataclass(frozen=True)
class Redrawn:
    """What fits best when every projection and spread is right."""

    games: float
    calls: float


def redraw(table: Table, seed: int) -> Redrawn | None:
    """The multiple of the spreads that fits the lineups and the calls best once each
    player's miss is drawn from those of players of his position and size, moved and scaled
    so that the projections and the spreads are exactly right."""
    # Not for security: the seed only makes the draw repeatable.
    rng = random.Random(f"shape:{seed}")  # noqa: S311
    sizes: dict[tuple[str, int], list[float]] = defaultdict(list)
    positions: dict[str, list[float]] = defaultdict(list)
    for player in table.players:
        if player.spread > 0.0:
            miss = player.miss / player.spread
            sizes[player.position, int(player.projected // SHAPE_STEP)].append(miss)
            positions[player.position].append(miss)
    by_size = {key: _standard(group) for key, group in sizes.items() if len(group) >= SHAPE_LEAST}
    by_position = {position: _standard(group) for position, group in positions.items()}
    scored = []
    for player in table.players:
        pool = by_size.get(
            (player.position, int(player.projected // SHAPE_STEP)),
            by_position.get(player.position, [0.0]),
        )
        scored.append(player.projected + player.spread * rng.choice(pool))
    fewer = Table(table.players, table.smooth, table.games, table.calls[::CALL_SHARE])
    games = fit_spread_scale(tell_games(fewer, table.points, table.spreads, scored=scored))
    calls = fit_spread_scale(tell_calls(fewer, table.points, table.spreads, scored=scored))
    return None if games is None or calls is None else Redrawn(games.scale, calls.scale)


def _standard(misses: Sequence[float]) -> list[float]:
    """The misses moved to average 0 and scaled to a typical size of 1."""
    middle = sum(misses) / len(misses)
    size = math.sqrt(sum((miss - middle) ** 2 for miss in misses) / len(misses))
    return [(miss - middle) / size if size else 0.0 for miss in misses]


@dataclass(frozen=True)
class Change:
    """One change to what the chance rests on. Each part is made from the half the change
    is not tried on."""

    name: str
    # Positions whose projections are read off their line.
    positions: tuple[str, ...] = ()
    # Whether the spread runs smoothly between the steps, with no setting on it.
    smooth: bool = False
    # Whether every lineup's spread is widened by the multiple that fits.
    widen: bool = False


CHANGES = (
    Change("as it is"),
    Change("spreads read between the steps", smooth=True),
    Change("each lineup's spread widened to fit", widen=True),
    Change("receivers' differences narrowed", RECEIVERS),
    Change("receivers', and spreads between steps", RECEIVERS, smooth=True),
    Change("receivers, tight ends and kickers", CATCHERS_AND_KICKERS),
)


# What a change is tried on, by what the report calls it.
TELLERS: Mapping[str, Callable[[Table, Sequence[float], Sequence[float], float], list[Told]]] = {
    "chance to win": tell_games,
    "start/sit calls": tell_calls,
}


def _widening(half: Table) -> float:
    fit = fit_spread_scale(tell_games(half, half.points, half.spreads))
    return 1.0 if fit is None else fit.scale


def tried(
    change: Change,
    halves: tuple[Table, Table],
    teller: Callable[[Table, Sequence[float], Sequence[float], float], list[Told]],
) -> tuple[list[Told], tuple[float, float]]:
    """Both halves told with a change, each half with what the other one fits, and the
    multiple of the spread each half was given."""
    told: list[Told] = []
    widened = []
    for half, other in (halves, halves[::-1]):
        lines = {position: fitted_line(other, position) for position in change.positions}
        spreads = half.smooth if change.smooth else half.spreads
        widen = _widening(other) if change.widen else 1.0
        told += teller(half, corrected(half, lines), spreads, widen)
        widened.append(widen)
    return told, (widened[0], widened[1])


def _percent(band: Band) -> str:
    margin = "" if band.margin is None else f" ± {band.margin * 100:.1f}"
    return f"{band.stated:.1%} {band.right:.1%}  {band.difference * 100:+.1f}{margin}"


def _fit(fit: SpreadFit | None) -> str:
    if fit is None:
        return "no fit"
    if fit.low is None or fit.high is None:
        return f"{fit.scale:.2f}"
    return f"{fit.scale:.2f} ({fit.low:.2f} to {fit.high:.2f})"


def check_lines(tables: Mapping[str, Table]) -> list[str]:
    lines = ["The chance to win as it is: given, won and the difference in points, then the"]
    lines.append("multiple of each game's spread that fits best:")
    for name, table in tables.items():
        told = tell_games(table, table.points, table.spreads)
        band = summarize(told)
        if band is not None:
            fit = _fit(fit_spread_scale(told))
            lines.append(f"  {name}: {band.calls:,} games, {_percent(band)}   {fit}")
    return lines


def miss_lines(table: Table) -> list[str]:
    """How far players missed for their spread, as it is and read between the steps."""
    starts = {place: float(times) for place, times in table.starts.items()}

    def those(within: Callable[[float], bool]) -> dict[int, float]:
        return {p: w for p, w in starts.items() if within(table.players[p].projected)}

    groups: tuple[tuple[str, Mapping[int, float]], ...] = (
        ("every player projected", dict.fromkeys(range(len(table.players)), 1.0)),
        ("starters", starts),
        ("  in the lower half of a step", those(lower_half)),
        ("  in the upper half of a step", those(upper_half)),
        *(
            (f"  {at}", {p: w for p, w in starts.items() if table.players[p].position == at})
            for at in PLAYER_POSITIONS
        ),
    )
    lines = [
        "How far players missed, over the spread stated (1 is a spread of the right size):",
        f"  {'':<34}{'as it is':<16}read between the steps",
    ]
    for name, weights in groups:
        now = miss_size(table, table.spreads, weights)
        smooth = miss_size(table, table.smooth, weights)
        if now is not None and smooth is not None:
            lines.append(f"  {name:<34}{now!s:<16}{smooth}")
    return lines


def slope_lines(tables: Mapping[str, Table]) -> list[str]:
    lines = [
        "How much of a projected difference between two starters was in their scores (1 is all):",
        "  " + " " * 4 + "".join(f"{name:<16}" for name in tables).rstrip(),
    ]
    for position in PLAYER_POSITIONS:
        found = [slope(table, position) for table in tables.values()]
        cells = "".join(f"{'none' if one is None else str(one):<16}" for one in found)
        lines.append(f"  {position:<4}{cells.rstrip()}")
    return lines


def _cell(figure: Figure | None) -> str:
    """A figure that can fall either side of 0, with its sign."""
    if figure is None:
        return "none"
    margin = "" if figure.margin is None else f" ± {figure.margin:.2f}"
    return f"{figure.value:+.2f}{margin}"


def third_lines(table: Table) -> list[str]:
    lines = [
        "How far starters finished from their projections, in points, by the third of each",
        "position's starts projected lowest, in the middle and highest:",
    ]
    for position in PLAYER_POSITIONS:
        cells = "".join(f"{_cell(one):<16}" for one in thirds(table, position))
        lines.append(f"  {position:<4}{cells.rstrip()}")
    return lines


def last_game_lines(tables: Mapping[str, Table]) -> list[str]:
    lines = [
        "How far a starter finished from his projection for each point his last game was above",
        "his average, with the projection held level (below 0 it leans on that game too hard):",
        "  " + " " * 4 + "".join(f"{name:<16}" for name in tables).rstrip(),
    ]
    last = [last_games(table) for table in tables.values()]
    for position in PLAYER_POSITIONS:
        found = [
            last_game_lean(table, position, games)
            for table, games in zip(tables.values(), last, strict=True)
        ]
        lines.append(f"  {position:<4}" + "".join(f"{_cell(one):<16}" for one in found).rstrip())
    return lines


def shape_lines(redrawn: Sequence[Redrawn]) -> list[str]:
    if not redrawn:
        return []
    count = len(redrawn)
    games = sum(one.games for one in redrawn) / count
    calls = sum(one.calls for one in redrawn) / count
    return [
        f"With every projection and spread right and the misses drawn again {count} times, the",
        f"lineups fit best at {games:.2f} times their spreads and the start/sit calls at "
        f"{calls:.2f}.",
    ]


def change_lines(halves: tuple[Table, Table], name: str) -> list[str]:
    """What each change does to one of `TELLERS`: the chance to win, or the start/sit calls."""
    lines = [
        f"The {name} with each change, tried on the half it was not fitted on: given, came",
        "true and the difference in points, how far the change moved it, and the log loss",
        "less today's, in ten-thousandths:",
    ]
    today: list[Told] = []
    for change in CHANGES:
        told, widened = tried(change, halves, TELLERS[name])
        band = summarize(told)
        if band is None:
            continue
        row = f"  {change.name:<42}{_percent(band)}"
        if today:
            both = list(zip(today, told, strict=True))
            moved = _difference(
                [(a.when, a.outcome - a.confidence, b.outcome - b.confidence) for a, b in both]
            )
            loss = _difference(
                [(a.when, _scale_loss(a, 1.0), _scale_loss(b, 1.0)) for a, b in both]
            )
            row += f"   {_signed(moved.value, moved.margin, 100.0)}"
            row += f"   {_signed(loss.value, loss.margin, 10_000.0)}"
        else:
            today = told
        if change.widen:
            row += f"   (by {widened[0]:.2f} and {widened[1]:.2f})"
        lines.append(row)
    return lines


def _signed(value: float, margin: float | None, times: float) -> str:
    return f"{value * times:+.1f}" + ("" if margin is None else f" ± {margin * times:.1f}")


def _seasons(first: int, last: int) -> str:
    return str(first) if first == last else f"{first} to {last}"


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    latest = default_seasons(datetime.now(UTC).astimezone().date())[1]
    parser.add_argument("--first", type=int, default=FIRST_SEASON, help="the first season")
    parser.add_argument("--fit-last", type=int, default=FIT_LAST, help="where the halves part")
    parser.add_argument("--last", type=int, default=latest, help="the last season")
    parser.add_argument("--ppr", type=float, default=PPR, help="points for each reception")
    parser.add_argument("--leagues", type=int, default=LEAGUES, help="made-up leagues a week")
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED, help="deals the leagues")
    parser.add_argument("--workers", type=int, default=WORKERS, help="seasons replayed at a time")
    parser.add_argument("--cache-dir", type=Path, help="where nflverse's files are kept")
    args = parser.parse_args(argv)
    if not args.first <= args.fit_last < args.last:
        parser.error("--fit-last must be from --first and before --last")
    if args.leagues < 1 or args.workers < 1:
        parser.error("--leagues and --workers must be at least 1")
    cache_dir = args.cache_dir or load_settings().cache_dir
    seasons = range(args.first, args.last + 1)
    with ProcessPoolExecutor(args.workers) as pool:
        jobs = [
            pool.submit(season_table, season, args.ppr, args.leagues, args.seed, cache_dir)
            for season in seasons
        ]
        found = {season: job.result() for season, job in zip(seasons, jobs, strict=True)}
        early = merge(found[season] for season in seasons if season <= args.fit_last)
        late = merge(found[season] for season in seasons if season > args.fit_last)
        whole = merge((early, late))
        tables = {
            _seasons(args.first, args.last): whole,
            _seasons(args.first, args.fit_last): early,
            _seasons(args.fit_last + 1, args.last): late,
        }
        before = [
            pool.submit(check_lines, tables),
            pool.submit(miss_lines, whole),
            pool.submit(slope_lines, tables),
            pool.submit(third_lines, whole),
            pool.submit(last_game_lines, tables),
        ]
        after = [pool.submit(change_lines, (early, late), name) for name in TELLERS]
        draws = [pool.submit(redraw, whole, one) for one in range(REDRAWS)]
        redrawn = [one for one in (job.result() for job in draws) if one is not None]
        parts = [job.result() for job in before]
        parts.append(shape_lines(redrawn))
        parts += [job.result() for job in after]
    weeks = len({_when(player) for player in whole.players})
    print(
        f"The usage model, {describe_ppr(args.ppr)}, {_seasons(args.first, args.last)}: {weeks} "
        f"weeks, {args.leagues} made-up leagues a week of {DEFAULT_TEAMS} teams, seed {args.seed}."
    )
    for lines in filter(None, parts):
        print("\n" + "\n".join(lines))
    print(f"\n{ATTRIBUTION}")


if __name__ == "__main__":
    main()
