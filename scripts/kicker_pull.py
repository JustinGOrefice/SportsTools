# ruff: noqa: T201 - a script whose output is what it prints
"""Fit how hard a kicker's projection is pulled towards the average kicker's (#349).

Both projection sources take kickers from the baseline
(`src/sportstools/projections/baseline.py`). Until 2026-12-27 it pulled them towards their
average by the weight of one game, as it does the players on offence, and it moves their kicks
made by up to 10% for the points the betting lines expect of the team. Kickers differ from each
other less than their recent games do, so the gaps between their projections came out too wide.
This fits two settings of the kickers' own on the seasons from --fit-first to --fit-last and
tries them on those after, to --last:

- the pull alone, in games of the average kicker, with the 10% as it is;
- the pull and the most the expected points may move the kicks made, together.

Each week is projected from only what was known before it, as `sportstools backtest` replays
it. The kickers counted are those who played and had tried a kick in the games the projection
rests on. nflverse also lists men as kickers who never try one, and score nothing: --everyone
counts them too. Each setting is fitted by the typical miss (the root of the average squared
miss), and set against what kickers had before, a pull of 1 and 10%, on the seasons it was
fitted on and on those it was not. The second are the test:

- the average squared miss with the change less without it. It does better when that is below
  zero by more than its margin, the owner's test for a setting. The two together are set
  against the pull alone as well, to tell what the second setting adds;
- how much of a projected gap between two kickers of one week was in their scores: 1 is all;
- what the kickers ranked highest and lowest each week were projected and scored;
- how far the kickers missed for the spread stated, where 1 is a spread of the right size, and
  whether a call between two of them, every two of a week, was right as often as it said. The
  spreads are the usage model's in a league that pays half a point a catch or less, measured
  again from each setting's own past misses.

Every margin is 95% and counts each week as one unit. It changes no setting: that is the
owner's decision. The owner chose the pull of 12 it found on 2026-12-27.

    uv run python scripts/kicker_pull.py
    uv run python scripts/kicker_pull.py --everyone
    uv run python scripts/kicker_pull.py --fit-first 2020 --fit-last 2023

It takes about 40 seconds. It reads nflverse's public statistics (CC BY 4.0) into the tool's
cache directory, as the weekly commands do. It reads no fantasy league, and prints only
totals, never a player.
"""

import argparse
import math
from collections import defaultdict
from collections.abc import Callable, Iterable, Mapping, Sequence
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from itertools import combinations
from pathlib import Path

from sportstools.backtest.command import default_seasons, seasons_to_load, standard_scoring

# The margins are the backtest's own code, not a copy.
from sportstools.backtest.compare import Difference, _difference
from sportstools.backtest.models import GradedPlayer
from sportstools.backtest.replay import graded_weeks, replay_season, season_window
from sportstools.backtest.scores import _weekly_margin, summarize
from sportstools.config import load_settings
from sportstools.lineup.confidence import chance_to_outscore
from sportstools.projections.baseline import Baseline, BaselineConfig
from sportstools.projections.model import FITTED_SEASONS, UsageModel
from sportstools.projections.models import KICKER, Dataset, GameLog
from sportstools.projections.nflverse import ATTRIBUTION, load_dataset
from sportstools.projections.spread import MODEL_FULL_POINT_SPREAD_SCALE, MODEL_SPREAD_SCALE
from sportstools.sleeper.cache import FileCache
from sportstools.sleeper.models import ScoringSettings

FIT_FIRST, FIT_LAST = FITTED_SEASONS
WORKERS = 8
# No points for a reception, which a kicker hardly ever makes.
PPR = 0.0
# A kick tried, made or not, by Sleeper's stat names.
KICKS_TRIED = ("fga", "xpa")

# The pulls tried, in games of the average kicker, and the most the points expected of the
# team may move the kicks made, either way. Each list holds the settings in use and before.
PULLS = (0.0, 1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0, 9.0, 10.0, 12.0, 16.0, 20.0, 30.0, 50.0)
LIMITS = (0.0, 0.025, 0.05, 0.075, 0.1, 0.15, 0.2)

# The groups a week's kickers are put in by their projections, highest first: the rank each
# group ends at. The last holds the rest.
RANKS = (3, 12, 20)

When = tuple[int, int]


@dataclass(frozen=True, order=True)
class Setting:
    """The kickers' own settings in the baseline."""

    # The weight of the average kicker, in games.
    pull: float
    # The most the points expected of the team move the kicks made, either way.
    limit: float

    def config(self) -> BaselineConfig:
        return BaselineConfig(
            kicker_prior_games=self.pull,
            matchup_low=1.0 - self.limit,
            matchup_high=1.0 + self.limit,
        )

    def __str__(self) -> str:
        return f"a pull of {self.pull:g}, the team's points {self.limit:.1%} at most"


# What kickers had until 2026-12-27, which each change is set against, and what they have now.
BEFORE = Setting(1.0, 0.1)
IN_USE = Setting(BaselineConfig().kicker_prior_games, round(BaselineConfig().matchup_high - 1.0, 6))


class KickerSource(Baseline):
    """The baseline with the usage model's spread settings: what the usage model, which takes
    its kickers from the baseline, gives a kicker."""

    spread_scale = MODEL_SPREAD_SCALE
    full_point_spread_scale = MODEL_FULL_POINT_SPREAD_SCALE
    spread_shape = UsageModel.spread_shape


def only_kickers(dataset: Dataset) -> Dataset:
    """The dataset with no player but the kickers, whose projections rest on nobody else's.
    Nor do their spreads, once `spread.MIN_SAMPLES` of them have been projected before."""
    kept = {key for key, position in dataset.positions.items() if position == KICKER}
    return replace(
        dataset,
        logs={key: logs for key, logs in dataset.logs.items() if key in kept},
        positions=dict.fromkeys(kept, KICKER),
    )


def had_kicked(logs: Sequence[GameLog], season: int, week: int) -> bool:
    """Whether a kicker had tried a kick in the games his projection for a week rests on. `logs`
    are his games of that season and the one before, oldest first."""
    past = [log for log in logs if log.when < (season, week)][-BaselineConfig().max_games :]
    return any(log.stats.get(name, 0.0) > 0.0 for log in past for name in KICKS_TRIED)


def replayed(
    dataset: Dataset, season: int, scoring: ScoringSettings, setting: Setting, *, everyone: bool
) -> list[GradedPlayer]:
    """The kickers projected and played in a season's finished weeks, with `setting`: those who
    `had_kicked`, or with `everyone` all of them."""
    config = setting.config()
    weeks = replay_season(
        dataset,
        season,
        scoring,
        source=lambda window: KickerSource(window, config),
        positions=(KICKER,),
    )
    return [
        player
        for week in weeks
        for player in week.players
        if everyone or had_kicked(dataset.logs[player.player_id], season, week.week)
    ]


def season_misses(
    window: Dataset, season: int, settings: Sequence[Setting], *, everyone: bool = False
) -> dict[Setting, list[float]]:
    """How far each kicker `replayed` gives was from his projection, with each of the settings.
    It measures no spread, which the fit has no use for and which takes most of the time."""
    scoring = standard_scoring(PPR)
    weeks = {
        week: {
            player_id: log
            for player_id, logs in window.logs.items()
            for log in logs
            if log.when == (season, week) and (everyone or had_kicked(logs, season, week))
        }
        for week in graded_weeks(window, season)
    }
    found: dict[Setting, list[float]] = {}
    for setting in settings:
        source = KickerSource(window, setting.config())
        found[setting] = [
            scoring.points(played[player_id].stats) - scoring.points(projection.stats)
            for week, played in weeks.items()
            for player_id, projection in source.project_players(
                season, week, {player_id: log.team for player_id, log in played.items()}
            ).items()
            if player_id in played
        ]
    return found


def season_kickers(
    window: Dataset, season: int, settings: Sequence[Setting], *, everyone: bool = False
) -> dict[Setting, list[GradedPlayer]]:
    """One season replayed with each of the settings, from the kickers' games of it and of the
    season before."""
    scoring = standard_scoring(PPR)
    return {
        setting: replayed(window, season, scoring, setting, everyone=everyone)
        for setting in settings
    }


def _when(player: GradedPlayer) -> When:
    return (player.season, player.week)


def by_week(players: Iterable[GradedPlayer]) -> dict[When, list[GradedPlayer]]:
    weeks: dict[When, list[GradedPlayer]] = defaultdict(list)
    for player in players:
        weeks[_when(player)].append(player)
    return weeks


def typical_miss(misses: Sequence[float]) -> float:
    """The root of the average squared miss."""
    return math.sqrt(math.fsum(miss**2 for miss in misses) / len(misses))


def best(misses: Mapping[Setting, float]) -> Setting:
    """The setting with the smallest typical miss, or of those that tie the nearest `BEFORE`."""
    return min(
        misses,
        key=lambda one: (misses[one], abs(one.pull - BEFORE.pull), abs(one.limit - BEFORE.limit)),
    )


@dataclass(frozen=True)
class Figure:
    """A measured figure with its 95% margin by week. None with too few weeks."""

    value: float
    margin: float | None

    def __str__(self) -> str:
        margin = "" if self.margin is None else f" ± {self.margin:.2f}"
        return f"{self.value:.2f}{margin}"


def share(rows: Iterable[tuple[When, float, float]]) -> Figure | None:
    """One total over another, each row its week and what it adds to the two. None when the
    second comes to nothing."""
    kept = list(rows)
    below = math.fsum(row[2] for row in kept)
    if below <= 0.0:
        return None
    value = math.fsum(row[1] for row in kept) / below
    residuals = ((when, above - value * under) for when, above, under in kept)
    return Figure(value, _weekly_margin(residuals, below))


def average(rows: Iterable[tuple[When, float]]) -> Figure | None:
    return share((when, value, 1.0) for when, value in rows)


def slope(players: Iterable[GradedPlayer]) -> Figure | None:
    """How much of a projected gap between two kickers of one week was in their scores."""
    rows = []
    for when, group in by_week(players).items():
        projected = sum(player.projected for player in group) / len(group)
        scored = sum(player.actual for player in group) / len(group)
        rows += [
            (
                when,
                (player.projected - projected) * (player.actual - scored),
                (player.projected - projected) ** 2,
            )
            for player in group
        ]
    return share(rows)


def miss_size(players: Iterable[GradedPlayer]) -> Figure | None:
    """How far the kickers missed over the spread stated: the root of their mean square miss
    over their mean square spread. 1 is a spread of the right size."""
    found = share((_when(player), player.miss**2, player.spread**2) for player in players)
    if found is None:
        return None
    root = math.sqrt(found.value)
    # The margin of a square root, to the first order.
    return Figure(root, None if found.margin is None or not root else found.margin / (2.0 * root))


@dataclass(frozen=True)
class Call:
    """One kicker of a week over another, told from the side the projections favour."""

    when: When
    confidence: float
    outcome: float
    gap: float
    spread: float


def calls(players: Iterable[GradedPlayer]) -> list[Call]:
    """Every two kickers of one week, with the chance stated that the one projected higher
    outscores the other. Two projected the same are left out: neither is favoured."""
    found = []
    for when, group in by_week(players).items():
        for one, other in combinations(group, 2):
            if one.projected == other.projected:
                continue
            high, low = (one, other) if one.projected > other.projected else (other, one)
            chance = chance_to_outscore(high.projected, high.spread, low.projected, low.spread)
            finished = high.actual - low.actual
            outcome = 0.5 if finished == 0.0 else float(finished > 0.0)
            spread = math.hypot(high.spread, low.spread)
            found.append(Call(when, chance, outcome, high.projected - low.projected, spread))
    return found


def ranked(players: Iterable[GradedPlayer]) -> list[list[GradedPlayer]]:
    """The kickers in `RANKS`' groups, by the rank of each one's projection in his week."""
    groups: list[list[GradedPlayer]] = [[] for _ in range(len(RANKS) + 1)]
    for group in by_week(players).values():
        order = sorted(group, key=lambda player: (-player.projected, player.player_id))
        for rank, player in enumerate(order, start=1):
            groups[sum(rank > last for last in RANKS)].append(player)
    return groups


def set_against(one: Sequence[GradedPlayer], changed: Sequence[GradedPlayer]) -> Difference:
    """The average squared miss with a change less without it, on the same kickers."""
    before = {(player.season, player.week, player.player_id): player.miss**2 for player in one}
    return _difference(
        [
            (_when(player), before[player.season, player.week, player.player_id], player.miss**2)
            for player in changed
        ]
    )


def better(change: Difference) -> bool:
    """Whether a change does better by more than its margin: the owner's test."""
    return change.margin is not None and change.value < -change.margin


def fit_lines(misses: Mapping[Setting, float]) -> list[str]:
    """The typical miss at each pull and limit, a row for each pull."""
    limits = sorted({setting.limit for setting in misses})
    lines = [
        "Typical miss at each pull (down) and the most the team's points may move the kicks:",
        f"  {'':>5}" + "".join(f"{limit:>8.1%}" for limit in limits),
    ]
    lines += [
        f"  {pull:>5g}" + "".join(f"{misses[Setting(pull, limit)]:>8.3f}" for limit in limits)
        for pull in sorted({setting.pull for setting in misses})
    ]
    return lines


def _signed(figure: Difference) -> str:
    margin = "" if figure.margin is None else f" ± {figure.margin:.3f}"
    return f"{figure.value:+.3f}{margin}"


def set_line(change: Difference, *, test: bool) -> str:
    """What a change did, with the verdict only where the seasons are a test of it."""
    if not test:
        return f"squared miss {_signed(change)}"
    verdict = "better" if better(change) else "not better by more than the margin"
    return f"squared miss {_signed(change)}, {verdict}"


def setting_lines(
    name: str, players: Sequence[GradedPlayer], before: Sequence[GradedPlayer], *, test: bool
) -> list[str]:
    """What one setting did on some seasons, against what kickers had `before`, on the same
    kickers."""
    lines = [f"  {name}: typical miss {typical_miss([player.miss for player in players]):.3f}"]
    if players is not before:
        lines[0] += f", {set_line(set_against(before, players), test=test)}"
    lines.append(f"    a projected gap of 1 point was worth {slope(players)}")
    lines.append(f"    missed {miss_size(players)} times the spread stated")
    told = summarize(calls(players))
    if told is not None:
        margin = "" if told.margin is None else f" ± {told.margin * 100:.1f}"
        lines.append(
            f"    {told.calls:,} calls between two kickers: stated {told.stated:.1%}, right "
            f"{told.right:.1%} ({told.difference * 100:+.1f}{margin})"
        )
    first = 1
    for last, group in zip((*RANKS, None), ranked(players), strict=True):
        label = f"{first} and lower" if last is None else f"{first} to {last}"
        first = first if last is None else last + 1
        if group:
            projected = sum(player.projected for player in group) / len(group)
            scored = average((_when(player), player.actual) for player in group)
            lines.append(f"    ranked {label:<13} projected {projected:.2f}, scored {scored}")
    return lines


def _seasons(first: int, last: int) -> str:
    return str(first) if first == last else f"{first} to {last}"


# Runs one of `season_misses` and `season_kickers` on each of some seasons, one after the other.
type Over[Row] = Callable[[Sequence[int], Sequence[Setting]], dict[Setting, list[Row]]]


def report(
    miss: Over[float], replay: Over[GradedPlayer], fitted: Sequence[int], tested: Sequence[int]
) -> list[str]:
    """The fit on one run of seasons and the test on the other."""
    grid = [Setting(pull, limit) for pull in PULLS for limit in LIMITS]
    found = miss(fitted, grid)
    if not any(found.values()):
        return [f"No kicker to fit on in {_seasons(fitted[0], fitted[-1])}."]
    misses = {setting: typical_miss(each) for setting, each in found.items()}
    alone = best({one: size for one, size in misses.items() if one.limit == BEFORE.limit})
    both = best(misses)
    chosen = {"Before": BEFORE, "The pull alone": alone, "The pull and the limit": both}
    lines = [f"Kickers, fitted on {_seasons(fitted[0], fitted[-1])}.", "", *fit_lines(misses), ""]
    lines += [f"{name}: {setting}." for name, setting in chosen.items()]
    lines.append(f"In use: {IN_USE}.")
    settings = sorted(set(chosen.values()))
    for name, seasons, test in (("Fitted", fitted, False), ("Not fitted", tested, True)):
        kickers = replay(seasons, settings)
        before = kickers[BEFORE]
        heading = f"{name}, {_seasons(seasons[0], seasons[-1])}: "
        if not before:
            lines += ["", f"{heading}no kicker to try the settings on."]
            continue
        lines += ["", f"{heading}{len(by_week(before))} weeks, {len(before):,} projections."]
        for label, setting in chosen.items():
            lines += setting_lines(label, kickers[setting], before, test=test)
        if both != alone:
            added = set_against(kickers[alone], kickers[both])
            lines.append(f"  The two against the pull alone: {set_line(added, test=test)}")
    return lines


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    latest = default_seasons(datetime.now(UTC).astimezone().date())[1]
    parser.add_argument("--fit-first", type=int, default=FIT_FIRST, help="the first season fitted")
    parser.add_argument("--fit-last", type=int, default=FIT_LAST, help="the last season fitted")
    parser.add_argument("--last", type=int, default=latest, help="the last season tried")
    parser.add_argument(
        "--everyone",
        action="store_true",
        help="count the kickers who had tried no kick too",
    )
    parser.add_argument("--workers", type=int, default=WORKERS, help="seasons replayed at a time")
    parser.add_argument("--cache-dir", type=Path, help="where nflverse's files are kept")
    args = parser.parse_args(argv)
    if not args.fit_first <= args.fit_last < args.last:
        parser.error("the fitted seasons must come before --last, first to last")
    if args.workers < 1:
        parser.error("--workers must be at least 1")
    cache_dir = args.cache_dir or load_settings().cache_dir
    seasons = range(args.fit_first, args.last + 1)
    loaded = load_dataset(seasons_to_load(seasons), cache_dir / "nflverse", FileCache(cache_dir))
    kickers = only_kickers(loaded)
    windows = {season: season_window(kickers, season) for season in seasons}
    # More workers than seasons have nothing to do, and Windows takes 61 at most.
    with ProcessPoolExecutor(min(args.workers, len(seasons))) as pool:

        def over[Row](
            one_season: Callable[..., dict[Setting, list[Row]]],
        ) -> Over[Row]:
            def run(
                seasons: Sequence[int], settings: Sequence[Setting]
            ) -> dict[Setting, list[Row]]:
                jobs = [
                    pool.submit(one_season, windows[at], at, settings, everyone=args.everyone)
                    for at in seasons
                ]
                merged: dict[Setting, list[Row]] = {setting: [] for setting in settings}
                for job in jobs:
                    for setting, rows in job.result().items():
                        merged[setting] += rows
                return merged

            return run

        lines = report(
            over(season_misses),
            over(season_kickers),
            range(args.fit_first, args.fit_last + 1),
            range(args.fit_last + 1, args.last + 1),
        )
    print("\n".join(lines))
    print(f"\n{ATTRIBUTION}")


if __name__ == "__main__":
    main()
