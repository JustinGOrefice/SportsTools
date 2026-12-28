# ruff: noqa: T201 - a script whose output is what it prints
"""Fit the spread kickers' later seasons count, and check it on seasons it was not fitted on (#1).

A later season in a dynasty league counts what a player adds over the replacement player on
average, with a spread around the points a game carried to it (`values/worth.py`). At the other
positions that spread is how far past players' scores ended from the rate carried to them
(`values/ages.py`). Most of a kicker's good season is luck, which nobody can act on beforehand,
so his is how far his own projection moves instead: what a manager sees when he picks a starter.

A kicker's lead is his projected points a game less those of the best kicker left once every
team of the league starts one. The spread, one to five seasons on, is the root of the mean
square of how far his lead then was from his lead at --fit-week of the season he is valued in,
each season counting with the games he played in it, over the replacement kicker's points a
game. So it takes in how much the leads shrink on average too. It rests on the kickers who
start in a league of 12 teams and as many again.

The check fits it on the seasons to --fit-last, values the kickers of each season after it at
--weeks, and sets what the later-value code says against what they went on to add in the seasons
after, counted two ways:

- with hindsight, as `backtest_stash.py` does: his points over the replacement player's rate at
  the time in each season he scored more, and nothing in one he scored less;
- week by week: his points over those of the freely available kickers in the weeks his
  projection, made before the game, was among the best the league starts, and nothing in the
  others. That is what a manager could have got without knowing the scores.

Each is the average squared miss with a spread less without one. It does better when that is
below zero by more than its margin, the owner's test for a setting. The margins are 95%, by
Student's t with each season valued as one unit. They are too narrow, because the seasons that
follow one season are mostly those that follow the next, and the same kickers come back. Beside
it stands the spread fitted as the other positions' is, on how far kickers' scores ended from
their projections.

The survival, growth and availability are the ones in use, which were fitted on all of these
seasons, and the pull on kickers' projections was fitted on 2013 to 2019 (`kicker_pull.py`).
`backtest_stash.py` counts no spread for kickers, whom it values from season-long rates by
default. The league's own scoring is not known here, so it goes by the scoring most leagues use.

    uv run python scripts/kicker_spread.py
    uv run python scripts/kicker_spread.py --teams 8

It takes about 10 seconds. The first row it prints, fitted on every finished season, is the one
for kickers in `src/sportstools/values/curves.py`. It changes no setting: that is the owner's
decision. It reads nflverse's public statistics (CC BY 4.0) into the tool's cache directory. It
reads no fantasy league, and prints only totals, never a player.
"""

import argparse
import math
from collections import defaultdict
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime
from pathlib import Path

from sportstools.backtest.replay import season_window
from sportstools.config import load_settings
from sportstools.projections.baseline import Baseline
from sportstools.projections.models import KICKER, Dataset, Schedule
from sportstools.projections.nflverse import (
    ATTRIBUTION,
    SCHEDULE_COLUMNS,
    STAT_FRAME_COLUMNS,
    build_dataset,
    projected_position,
)
from sportstools.values.ages import (
    HALF_PPR,
    MIN_PLAYERS,
    SPREAD_SEASONS,
    AgeCurve,
    age_on,
    birth_dates,
    season_games,
)
from sportstools.values.curves import FITTED_SPREADS, fitted_curves
from sportstools.values.fit import last_finished_season
from sportstools.values.worth import Later, later_value

# nflverse's betting lines start in 1999 and kickers' projections rest on two seasons. This is
# the first season valued in the research of 2026-12-28.
FIRST_VALUED = 2005
FIT_LAST = 2012
FIT_WEEK = 8
WEEKS = (0, 4, 8, 13)
# The league the spread is fitted on, as `ages.SPREAD_STARTERS` has the other positions'.
TEAMS = 12
# The kickers ranked just past the ones a league starts, who stand for the freely available.
FREE = 4
# The leagues the check can be tried in. In a larger one every kicker who plays starts in many
# weeks, and nobody is left over to set the others against.
FEWEST_TEAMS, MOST_TEAMS = 2, 24
# The 97.5% point of Student's t for 1, 2, 3 ... degrees of freedom. More than 20 take the last.
T_95 = (
    *(12.71, 4.30, 3.18, 2.78, 2.57, 2.45, 2.36, 2.31, 2.26, 2.23),
    *(2.20, 2.18, 2.16, 2.14, 2.13, 2.12, 2.11, 2.10, 2.09, 2.09),
)


@dataclass(frozen=True)
class Week:
    """One kicker's week in a season gone by."""

    player: str
    # His points as projected before the game, and as scored.
    projected: float
    scored: float


# Each season's weeks, by week, with the kickers who played in each.
type Played = Mapping[int, Mapping[int, Sequence[Week]]]


@dataclass(frozen=True)
class Kicker:
    """A kicker as he stood when he was valued."""

    player: str
    age: int
    # His projected points a game over the weeks left.
    rate: float


@dataclass(frozen=True)
class SeasonAfter:
    """What the kickers did in one season, for a league that starts so many of them."""

    # The projected points a game of the best one left over, on average by week.
    bar: float
    # By kicker: his games, his projected and his scored points in all, and his points over
    # the freely available kickers' in the weeks he was projected among the starters.
    games: Mapping[str, int]
    projected: Mapping[str, float]
    scored: Mapping[str, float]
    gained: Mapping[str, float]


def season_after(weeks: Mapping[int, Sequence[Week]], teams: int) -> SeasonAfter:
    bars: list[float] = []
    games: defaultdict[str, int] = defaultdict(int)
    projected: defaultdict[str, float] = defaultdict(float)
    scored: defaultdict[str, float] = defaultdict(float)
    gained: defaultdict[str, float] = defaultdict(float)
    for played in weeks.values():
        ranked = sorted(played, key=lambda one: (-one.projected, one.player))
        for one in ranked:
            games[one.player] += 1
            projected[one.player] += one.projected
            scored[one.player] += one.scored
        free = ranked[teams : teams + FREE]
        if not free:
            continue  # nobody is left over, so there is no bar that week
        bars.append(free[0].projected)
        level = math.fsum(one.scored for one in free) / len(free)
        for one in ranked[:teams]:
            gained[one.player] += one.scored - level
    bar = math.fsum(bars) / len(bars) if bars else 0.0
    return SeasonAfter(bar, games, projected, scored, gained)


def known_after(window: Dataset, season: int, week: int) -> Dataset:
    """What was known after a week: the games up to it, and the betting lines of the week
    after it. Those of later weeks were not out."""
    return replace(
        window,
        logs={
            key: kept
            for key, logs in window.logs.items()
            if (kept := [log for log in logs if log.when <= (season, week)])
        },
        schedule=Schedule(
            game
            if (game.season, game.week) <= (season, week + 1)
            else replace(game, home_implied=None, away_implied=None)
            for game in window.schedule.games
        ),
    )


def weeks_played(window: Dataset, season: int) -> dict[int, list[Week]]:
    """Each week of a season with the kickers who played in it, up to the last week most
    leagues play, each projected from what was known before the week."""
    source = Baseline(window)
    found = {}
    for week in range(1, season_games(season) + 1):
        logs = {
            key: log
            for key, games in window.logs.items()
            for log in games
            if log.when == (season, week)
        }
        projections = source.project_players(
            season, week, {key: log.team for key, log in logs.items()}
        )
        found[week] = [
            Week(key, HALF_PPR.points(projections[key].stats), HALF_PPR.points(log.stats))
            for key, log in logs.items()
            if key in projections
        ]
    return {week: played for week, played in found.items() if played}


def valued_after(window: Dataset, season: int, week: int, ages: Mapping[str, int]) -> list[Kicker]:
    """Every kicker with a game this season by `week`, or last season for week 0, at his
    average projection over the weeks left, the highest first, as `sportstools values` has it."""
    known = known_after(window, season, week)
    since = season if week else season - 1
    seen = {key for key, logs in known.logs.items() if logs[-1].season >= since}
    source = Baseline(known)
    rates: defaultdict[str, list[float]] = defaultdict(list)
    for left in range(week + 1, season_games(season) + 1):
        for key, projection in source.project_players(season, left).items():
            if key in seen and key in ages:
                rates[key].append(HALF_PPR.points(projection.stats))
    kickers = [Kicker(key, ages[key], math.fsum(each) / len(each)) for key, each in rates.items()]
    return sorted(kickers, key=lambda one: (-one.rate, one.player))


def fit_spread(
    valued: Mapping[int, Sequence[Kicker]],
    after: Mapping[int, SeasonAfter],
    *,
    scores: bool = False,
) -> tuple[float, ...]:
    """The spread one season on, two, and so on, over the replacement kicker's points a game.

    `valued` holds the kickers of each season valued and `after` each season a spread may be
    taken from. With `scores` it is how far they scored from their projection, as the other
    positions' is, and not how far their lead moved. It stops at the last season ahead with at
    least `MIN_PLAYERS` kickers.
    """
    misses: defaultdict[int, list[tuple[float, int]]] = defaultdict(list)
    for season, kickers in valued.items():
        if len(kickers) <= TEAMS:
            continue
        replacement = kickers[TEAMS].rate
        for kicker in kickers[: 2 * TEAMS]:
            for ahead in range(1, SPREAD_SEASONS + 1):
                then = after.get(season + ahead)
                if then is None or kicker.player not in then.games:
                    continue
                games = then.games[kicker.player]
                if scores:
                    miss = then.scored[kicker.player] / games - kicker.rate
                else:
                    lead = then.projected[kicker.player] / games - then.bar
                    miss = lead - (kicker.rate - replacement)
                misses[ahead].append((miss / replacement, games))
    row: list[float] = []
    for ahead in range(1, SPREAD_SEASONS + 1):
        known = misses[ahead]
        if len(known) < MIN_PLAYERS:
            break
        square = math.fsum(games * miss**2 for miss, games in known)
        row.append(math.sqrt(square / sum(games for _, games in known)))
    return tuple(row)


@dataclass(frozen=True)
class Graded:
    """One kicker valued in a season: what was said of him with each spread, and what he added
    in the seasons after it."""

    season: int
    # How many were projected above him.
    rank: int
    said: Mapping[str, float]
    hindsight: float
    by_week: float


def graded(
    season: int,
    kickers: Sequence[Kicker],
    after: Mapping[int, SeasonAfter],
    curves: Mapping[str, AgeCurve],
    teams: int,
) -> list[Graded]:
    """The kickers near the starters valued with each of `curves`, against the `SPREAD_SEASONS`
    seasons after."""
    if len(kickers) <= teams:
        return []
    replacement = kickers[teams].rate
    later = Later(season, {}, {}, cap=SPREAD_SEASONS)
    seasons = [after[season + ahead] for ahead in range(1, SPREAD_SEASONS + 1)]
    return [
        Graded(
            season,
            rank,
            {
                name: later_value(kicker.rate, kicker.age, curve, replacement, later).points
                for name, curve in curves.items()
            },
            math.fsum(
                max(then.scored[kicker.player] - replacement * then.games[kicker.player], 0.0)
                for then in seasons
                if kicker.player in then.games
            ),
            math.fsum(then.gained.get(kicker.player, 0.0) for then in seasons),
        )
        for rank, kicker in enumerate(kickers[: 2 * teams])
    ]


@dataclass(frozen=True)
class Change:
    """The average squared miss with a spread less without it. No margin with one season."""

    value: float
    margin: float | None

    @property
    def better(self) -> bool:
        return self.margin is not None and self.value < -self.margin

    def __str__(self) -> str:
        if self.margin is None:
            return f"{self.value:+.0f}, from one season, so with no margin"
        verdict = "better" if self.better else "not better by more than the margin"
        return f"{self.value:+.0f} ± {self.margin:.0f}, {verdict}"


def change(
    kickers: Iterable[Graded], name: str, without: str, added: Callable[[Graded], float]
) -> Change:
    """What the spread `name` does against `without`, each season valued as one unit."""
    by_season: defaultdict[int, list[float]] = defaultdict(list)
    for one in kickers:
        miss, before = (one.said[key] - added(one) for key in (name, without))
        by_season[one.season].append(miss**2 - before**2)
    means = [math.fsum(each) / len(each) for each in by_season.values()]
    count = len(means)
    value = math.fsum(means) / count
    if count == 1:
        return Change(value, None)
    square = math.fsum((mean - value) ** 2 for mean in means) / (count - 1)
    return Change(value, T_95[min(count - 1, len(T_95)) - 1] * math.sqrt(square / count))


NONE, LEADS, SCORES = "none", "leads", "scores"
NAMES = {
    NONE: "Said, with no spread",
    LEADS: "Said, with the spread",
    SCORES: "Said, spread by scores",
}


def _shown(row: Sequence[float]) -> str:
    return ", ".join(f"{spread:.3f}" for spread in row) or "too few kickers"


def _average(values: Iterable[float]) -> float:
    each = list(values)
    return math.fsum(each) / len(each)


def check_lines(kickers: Sequence[Graded], teams: int) -> list[str]:
    """What was said and added by rank, and whether each spread did better than none."""
    half = (teams + 1) // 2
    bins = ((0, half), (half, teams), (teams, 2 * teams))
    groups = [[one for one in kickers if low <= one.rank < high] for low, high in bins]
    ranks = [f"{low + 1}-{high}" for low, high in bins]
    rows: list[tuple[str, Callable[[Graded], float]]] = [
        ("Added, with hindsight", lambda one: one.hindsight),
        ("Added, week by week", lambda one: one.by_week),
        *((NAMES[name], lambda one, name=name: one.said[name]) for name in NAMES),
    ]
    lines = [f"  {'Points by rank':<24}" + "".join(f"{label:>8}" for label in ranks)]
    lines += [
        f"  {label:<24}" + "".join(f"{_average(map(figure, group)):>8.1f}" for group in groups)
        for label, figure in rows
    ]
    for name, title in ((LEADS, "The spread"), (SCORES, "The spread by scores")):
        lines.append(f"  {title} against none, average squared miss:")
        lines += [
            f"    with hindsight {change(kickers, name, NONE, lambda one: one.hindsight)}",
            f"    week by week {change(kickers, name, NONE, lambda one: one.by_week)}",
        ]
    return lines


def report(
    valued: Mapping[tuple[int, int], Sequence[Kicker]],
    played: Played,
    *,
    fit_last: int,
    teams: int = TEAMS,
) -> list[str]:
    """The row for `curves.py`, and the check of one fitted on the seasons to `fit_last`."""
    twelve = {season: season_after(weeks, TEAMS) for season, weeks in played.items()}
    after = {season: season_after(weeks, teams) for season, weeks in played.items()}
    last = max(played)
    at_fit = {season: each for (season, week), each in valued.items() if week == FIT_WEEK}
    first = min(at_fit)
    lines = [
        f"Kickers valued at week {FIT_WEEK} of {first} to {last - 1}, one to {SPREAD_SEASONS} "
        "seasons on, as a share of the",
        "replacement kicker's points a game:",
        f"  How far their projected lead moved: {_shown(fit_spread(at_fit, twelve))}",
        f"  In use, in values/curves.py:        {_shown(FITTED_SPREADS[KICKER])}",
        f"  How far they scored from it:        {_shown(fit_spread(at_fit, twelve, scores=True))}",
        "",
    ]
    early = {season: each for season, each in twelve.items() if season <= fit_last}
    leads, scores = (fit_spread(at_fit, early, scores=scores) for scores in (False, True))
    tried = range(fit_last + 1, last - SPREAD_SEASONS + 1)
    if not leads or not scores or not tried:
        return [*lines, f"Too few seasons to {fit_last}, or after it, to check the spread on."]
    curve = fitted_curves()[KICKER]
    curves = {
        NONE: replace(curve, spreads=()),
        LEADS: replace(curve, spreads=leads),
        SCORES: replace(curve, spreads=scores),
    }
    kickers = [
        one
        for (season, _), each in sorted(valued.items())
        if season in tried
        for one in graded(season, each, after, curves, teams)
    ]
    weeks = sorted({week for season, week in valued if season in tried})
    lines += [
        f"Fitted on the seasons to {fit_last}: {_shown(leads)}, and by scores {_shown(scores)}.",
        f"Tried on the {len(kickers):,} kickers valued in {tried[0]} to {tried[-1]} at weeks "
        f"{', '.join(map(str, weeks))}, {teams} teams, {SPREAD_SEASONS} seasons on:",
        *(check_lines(kickers, teams) if kickers else ["  No kicker to try it on."]),
    ]
    return lines


def load(first: int, last: int, cache_dir: Path) -> tuple[Dataset, dict[str, date]]:
    """The kickers' games of these seasons and the schedule, from nflverse, and when each was
    born, by the number that stands in for his Sleeper id: older players have none."""
    import nflreadpy  # noqa: PLC0415 - slow to load
    from nflreadpy.config import update_config  # noqa: PLC0415

    update_config(cache_mode="filesystem", cache_dir=cache_dir)
    seasons = list(range(first, last + 1))
    births = birth_dates(
        nflreadpy.load_players().select("gsis_id", "birth_date").iter_rows(named=True)
    )
    stats = nflreadpy.load_player_stats(seasons).select(STAT_FRAME_COLUMNS)
    kicked = [row for row in stats.iter_rows(named=True) if projected_position(row) == KICKER]
    schedule = nflreadpy.load_schedules(seasons).select(SCHEDULE_COLUMNS)
    ids = list(enumerate(sorted({str(row["player_id"]) for row in kicked})))
    dataset = build_dataset(
        kicked,
        schedule.iter_rows(named=True),
        [{"gsis_id": player, "sleeper_id": number} for number, player in ids],
    )
    return dataset, {str(number): births[player] for number, player in ids if player in births}


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    finished = last_finished_season(datetime.now(UTC).astimezone().date())
    parser.add_argument("--fit-last", type=int, default=FIT_LAST, help="the last season fitted")
    parser.add_argument("--last", type=int, default=finished, help="the last season read")
    parser.add_argument("--teams", type=int, default=TEAMS, help="the teams of the league tried")
    parser.add_argument("--cache-dir", type=Path, help="where nflverse's files are kept")
    args = parser.parse_args(argv)
    if not FIRST_VALUED < args.fit_last < args.last <= finished:
        parser.error(
            f"--fit-last must be past {FIRST_VALUED} and before --last, and --last a finished "
            f"season, {finished} at most"
        )
    if not FEWEST_TEAMS <= args.teams <= MOST_TEAMS:
        parser.error(f"--teams must be from {FEWEST_TEAMS} to {MOST_TEAMS}")
    cache_dir = args.cache_dir or load_settings().cache_dir
    dataset, births = load(FIRST_VALUED - 1, args.last, cache_dir / "nflverse")
    played, valued = {}, {}
    for season in range(FIRST_VALUED, args.last + 1):
        window = season_window(dataset, season)
        played[season] = weeks_played(window, season)
        ages = {key: age_on(births[key], season) for key in window.logs if key in births}
        for week in WEEKS if season < args.last else ():
            valued[season, week] = valued_after(window, season, week, ages)
    print("\n".join(report(valued, played, fit_last=args.fit_last, teams=args.teams)))
    print(f"\n{ATTRIBUTION}")


if __name__ == "__main__":
    main()
