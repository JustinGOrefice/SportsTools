# ruff: noqa: T201 - a script whose output is what it prints
"""Grade the usage model's full-point spread setting on seasons it was not fitted on (#294).

`MODEL_FULL_POINT_SPREAD_SCALE` in `src/sportstools/projections/spread.py` widens the spreads
of a player whose catch scores a full point. It was the best fit of one backtest over the 2013
to 2026 seasons, which hold the seasons that would test it. This replays every season from
--first to --last with `sportstools backtest`'s code and the usage model, with a full point
for each reception, deals each week into made-up leagues as the backtest does, and then:

- fits the multiple of every spread on the calls from --first to --fit-last alone, as the
  backtest's best-fitting spread does, which gives the setting those seasons fit best and the
  range that chance allows it;
- grades the calls of the seasons after --fit-last at that fit, rounded to two places as the
  settings are kept, at the model's own setting (`MODEL_SPREAD_SCALE`) and at the full-point
  setting in place, with the log loss, the Brier score, and what the calls stated against how
  often they were right, with the backtest's verdict on that;
- gives each setting's log loss less the model's own setting's, with its 95% margin counting
  each week as one unit, as `sportstools backtest --compare` counts its differences.

Under a full point for each reception every position has the same setting, so the calls are
graded at another setting by multiplying each spread by the ratio of the two, as the
backtest's own fit does.

    uv run python scripts/full_point_spread.py
    uv run python scripts/full_point_spread.py --first 2013 --fit-last 2019 --last 2026

It reads nflverse's public statistics (CC BY 4.0) into the tool's cache directory, as the
weekly commands do. It reads no fantasy league, and prints only totals, never a player.
"""

import argparse
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from pathlib import Path

from sportstools.backtest.command import (
    default_seasons,
    describe_ppr,
    seasons_to_load,
    standard_scoring,
)

# `_difference` is the backtest's difference between two figures with its margin by week,
# and `_scale_loss` below the loss its fit scores a call by at a multiple of its spread: the
# same code, not a copy.
from sportstools.backtest.compare import Difference, _difference
from sportstools.backtest.leagues import DEFAULT_SEED, DEFAULT_SLOTS, DEFAULT_TEAMS, grade
from sportstools.backtest.models import GradedCall
from sportstools.backtest.replay import replay
from sportstools.backtest.scores import (
    Verdict,
    _scale_loss,
    brier_score,
    fit_spread_scale,
    log_loss,
    summarize,
)
from sportstools.config import load_settings
from sportstools.lineup.confidence import chance_to_outscore
from sportstools.projections.model import FITTED_SEASONS
from sportstools.projections.models import PLAYER_POSITIONS, Dataset
from sportstools.projections.nflverse import ATTRIBUTION, SNAP_FIRST_SEASON, load_dataset
from sportstools.projections.sources import (
    FULL_POINT_SPREAD_SCALES,
    FULL_POINT_SPREAD_SETTINGS,
    MODEL,
    SPREAD_SCALES,
    SPREAD_SETTINGS,
    source_factory,
)
from sportstools.projections.spread import FULL_POINT, catch_scale
from sportstools.sleeper.cache import FileCache
from sportstools.sleeper.models import ScoringSettings

# The seasons the backtest's fits of the spread settings ran on start in the first season
# with snap counts, and the usage model's own settings were fitted on those to 2019.
FIRST_SEASON = SNAP_FIRST_SEASON
FIT_LAST = FITTED_SEASONS[1]
LEAGUES = 20

# A setting is kept to two places, so the fit is graded as it would be kept.
PLACES = 2

# The places a log loss, a Brier score and a difference between two are shown to. The
# settings near each other differ in the fifth.
PLACES_SHOWN = 6

# How far a call's confidence may sit from the one restated from its gap and spread before
# the spreads cannot be graded at another setting by scaling them.
_RESTATED = 1e-9


class SettingsDifferError(ValueError):
    """The positions' spreads were replayed with different settings, so one ratio cannot
    grade them all at another."""


def replayed_setting(scoring: ScoringSettings) -> float:
    """The usage model's spread setting at every position under `scoring`.

    Raises `SettingsDifferError` when the positions' settings differ, as with a bonus for
    one position's catches.
    """
    settings = {
        catch_scale(SPREAD_SCALES[MODEL], FULL_POINT_SPREAD_SCALES[MODEL], scoring.catch_points(at))
        for at in PLAYER_POSITIONS
    }
    if len(settings) != 1:
        raise SettingsDifferError(
            f"the positions' spread settings differ: {', '.join(map(str, sorted(settings)))}"
        )
    return settings.pop()


def at_ratio(call: GradedCall, ratio: float) -> GradedCall:
    """The call with its spread at `ratio` times what it was, and the confidence it gives."""
    spread = call.spread * ratio
    return replace(call, spread=spread, confidence=chance_to_outscore(call.gap, spread, 0.0, 0.0))


def restated_gap(calls: Iterable[GradedCall]) -> float:
    """The furthest a call's confidence sits from the one its gap and spread give: 0 when
    every call can be graded at another setting by scaling its spread."""
    return max(
        (abs(at_ratio(call, 1.0).confidence - call.confidence) for call in calls), default=0.0
    )


def split(calls: Iterable[GradedCall], fit_last: int) -> tuple[list[GradedCall], list[GradedCall]]:
    """The calls of the seasons to `fit_last`, and those of the seasons after it."""
    fitted: list[GradedCall] = []
    tested: list[GradedCall] = []
    for call in calls:
        (fitted if call.season <= fit_last else tested).append(call)
    return fitted, tested


@dataclass(frozen=True)
class Fit:
    """The setting that fits a set of calls best, and the range that fits about as well."""

    setting: float
    low: float | None
    high: float | None
    weeks: int
    calls: int


def fit_setting(calls: Sequence[GradedCall], replayed: float) -> Fit | None:
    """The best-fitting setting for `calls`, whose spreads hold `replayed`. None when no
    call has a spread to scale."""
    fit = fit_spread_scale(calls)
    if fit is None:
        return None
    low, high = fit.low, fit.high
    return Fit(
        replayed * fit.scale,
        None if low is None else replayed * low,
        None if high is None else replayed * high,
        fit.weeks,
        len(calls),
    )


@dataclass(frozen=True)
class Grade:
    """The calls graded with every spread at one setting."""

    label: str
    setting: float
    log_loss: float
    brier: float
    stated: float
    right: float
    # The 95% margin of error on right less stated, by week. None with too few weeks.
    margin: float | None
    # Whether right less stated is inside that margin, as the backtest says it.
    verdict: Verdict
    # The log loss less that at the model's own setting, with its margin. None for that
    # setting itself.
    difference: Difference | None = None


def _losses(calls: Sequence[GradedCall], ratio: float) -> list[float]:
    return [_scale_loss(call, ratio) for call in calls]


def grade_at(
    calls: Sequence[GradedCall],
    replayed: float,
    setting: float,
    label: str,
    against: Sequence[float] | None = None,
) -> Grade:
    """The calls, whose spreads hold `replayed`, graded at `setting`. `against` is each
    call's loss at the model's own setting, which the log loss is set against."""
    ratio = setting / replayed
    scaled = [at_ratio(call, ratio) for call in calls]
    losses = _losses(calls, ratio)
    band = summarize(scaled)
    brier, loss = brier_score(scaled), log_loss(scaled)
    if band is None or brier is None or loss is None:
        raise ValueError("no calls to grade")
    difference = None
    if against is not None:
        difference = _difference(
            [
                (call.when, before, after)
                for call, before, after in zip(calls, against, losses, strict=True)
            ]
        )
    return Grade(
        label,
        setting,
        loss,
        brier,
        band.stated,
        band.right,
        band.margin,
        band.verdict,
        difference,
    )


def _seasons(first: int, last: int) -> str:
    return str(first) if first == last else f"{first} to {last}"


@dataclass(frozen=True)
class Measure:
    """The fit on the earlier seasons, and the later seasons' calls graded at it and the
    other settings."""

    replayed: float
    fitted: Fit
    tested: Fit
    grades: tuple[Grade, ...]


def measure(
    calls: Sequence[GradedCall],
    replayed: float,
    fit_last: int,
    *,
    own: float = SPREAD_SCALES[MODEL],
    in_place: float = FULL_POINT_SPREAD_SCALES[MODEL],
) -> Measure | None:
    """Fit the setting on the calls to `fit_last` and grade the later calls at it, at `own`
    and at `in_place`. None when either side has no call to fit."""
    fitted_calls, tested_calls = split(calls, fit_last)
    fitted = fit_setting(fitted_calls, replayed)
    tested = fit_setting(tested_calls, replayed)
    if fitted is None or tested is None:
        return None
    against = _losses(tested_calls, own / replayed)
    seasons = [call.season for call in fitted_calls]
    first, last = min(seasons), max(seasons)
    kept = round(fitted.setting, PLACES)
    grades = (
        grade_at(tested_calls, replayed, kept, f"the {_seasons(first, last)} fit", against),
        grade_at(tested_calls, replayed, own, f"the model's own ({SPREAD_SETTINGS[MODEL]})"),
        grade_at(
            tested_calls,
            replayed,
            in_place,
            f"in place ({FULL_POINT_SPREAD_SETTINGS[MODEL]})",
            against,
        ),
    )
    return Measure(replayed, fitted, tested, grades)


def _range(fit: Fit) -> str:
    if fit.low is None or fit.high is None:
        return "no range"
    return f"{fit.low:.3f} to {fit.high:.3f}"


def _signed(value: float) -> str:
    """A value with its sign, and no minus on a value that rounds to 0."""
    return f"{round(value, PLACES_SHOWN) + 0.0:+.{PLACES_SHOWN}f}"


def _reading(difference: Difference) -> str:
    if difference.margin is None:
        return "too few weeks to give a margin"
    if not difference.shown:
        return "inside the margin, so no difference is shown"
    return f"{'lower' if difference.value < 0 else 'higher'} by more than the margin"


def setup(seasons: str, weeks: int, replayed: float, leagues: int, seed: int) -> list[str]:
    """What was replayed, and how its weeks were dealt."""
    return [
        f"The usage model, {describe_ppr(FULL_POINT)}, over {seasons}: {weeks} weeks "
        f"replayed with every spread at {replayed:.2f} ({FULL_POINT_SPREAD_SETTINGS[MODEL]}).",
        f"{leagues} made-up leagues a week of {DEFAULT_TEAMS} teams, seed {seed}, each team "
        f"starting {', '.join(DEFAULT_SLOTS.starting)}.",
    ]


def report(found: Measure, fitted: str, tested: str) -> list[str]:
    """The lines printed. `fitted` and `tested` name the two sets of seasons."""
    own = next(row for row in found.grades if row.difference is None)
    lines = [
        f"Fitted on {fitted}: {found.fitted.weeks} weeks, {found.fitted.calls:,} calls. "
        f"The setting that fits best is {found.fitted.setting:.3f} ({_range(found.fitted)}).",
        f"Graded on {tested}: {found.tested.weeks} weeks, {found.tested.calls:,} calls. "
        f"Fitted on those alone, it would be {found.tested.setting:.3f} "
        f"({_range(found.tested)}).",
        "",
        f"{tested}, with every spread at each setting:",
    ]
    for row in found.grades:
        margin = "" if row.margin is None else f" ± {row.margin:.1%}"
        lines.append(
            f"  {row.setting:.2f}, {row.label}: log loss {row.log_loss:.{PLACES_SHOWN}f}, "
            f"Brier {row.brier:.{PLACES_SHOWN}f}, stated {row.stated:.1%}, "
            f"right {row.right:.1%}{margin}, {row.verdict}"
        )
    lines += ["", f"Log loss less {own.setting:.2f}'s, with its 95% margin by week:"]
    for row in found.grades:
        if row.difference is not None:
            difference = row.difference
            margin = "" if difference.margin is None else f" ± {difference.margin:.{PLACES_SHOWN}f}"
            lines.append(
                f"  {row.setting:.2f}, {row.label}: {_signed(difference.value)}{margin}, "
                f"{_reading(difference)}"
            )
    return lines


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    latest = default_seasons(datetime.now(UTC).astimezone().date())[1]
    parser.add_argument("--first", type=int, default=FIRST_SEASON, help="the first season")
    parser.add_argument("--fit-last", type=int, default=FIT_LAST, help="the last season fitted on")
    parser.add_argument("--last", type=int, default=latest, help="the last season")
    parser.add_argument("--leagues", type=int, default=LEAGUES, help="made-up leagues a week")
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED, help="deals the leagues")
    parser.add_argument("--cache-dir", type=Path, help="where nflverse's files are kept")
    args = parser.parse_args(argv)
    if not args.first <= args.fit_last < args.last:
        parser.error("--fit-last must be from --first and before --last")
    if args.leagues < 1:
        parser.error("--leagues must be at least 1")
    cache_dir = args.cache_dir or load_settings().cache_dir
    seasons = list(range(args.first, args.last + 1))
    scoring = standard_scoring(FULL_POINT)
    replayed = replayed_setting(scoring)
    dataset: Dataset = load_dataset(
        seasons_to_load(seasons), cache_dir / "nflverse", FileCache(cache_dir)
    )
    weeks = replay(dataset, seasons, scoring, source=source_factory(MODEL))
    calls = grade(weeks, leagues=args.leagues, seed=args.seed)
    if (gap := restated_gap(calls)) > _RESTATED:
        raise SystemExit(f"error: a call's confidence is {gap:g} from its gap and spread's")
    found = measure(calls, replayed, args.fit_last)
    if found is None:
        raise SystemExit("error: no call to fit on one side of --fit-last")
    lines = setup(_seasons(args.first, args.last), len(weeks), replayed, args.leagues, args.seed)
    fitted = _seasons(args.first, args.fit_last)
    tested = _seasons(args.fit_last + 1, args.last)
    print("\n".join([*lines, "", *report(found, fitted, tested)]), end="\n\n")
    print(ATTRIBUTION)


if __name__ == "__main__":
    main()
