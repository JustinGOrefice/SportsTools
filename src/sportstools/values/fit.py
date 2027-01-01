"""Fit the age curves again from nflverse, for `sportstools age-curves`.

The rows it prints are the ones `curves.py` holds, but for the kickers' spread, with each
factor's standard error, so a new season can be added and the steps compared before they are
changed.
"""

from datetime import date
from pathlib import Path

from sportstools.projections.nflverse import STAT_FRAME_COLUMNS, NflverseError
from sportstools.values.ages import (
    MIN_PLAYERS,
    SPREAD_SEASONS,
    AgeStep,
    Fit,
    birth_dates,
    fit,
    season_lines,
)

# The first season nflverse has player statistics for.
FIRST_SEASON = 1999

# The day of January from which a season's regular season, the games the fit reads, is over. It
# starts in the week after Labor Day, so the Sunday of its week 18 is the 10th at the latest.
SEASON_OVER_DAY = 12


def last_finished_season(today: date) -> int:
    """The last season whose regular season had been played in full by `today`.

    A season still being played has only part of its games, so its rates and its players'
    games are short.
    """
    over = today >= date(today.year, 1, SEASON_OVER_DAY)
    return today.year - 1 if over else today.year - 2


def load_fit(first: int, last: int, cache_dir: Path) -> Fit:
    """Download nflverse's statistics and birth dates and fit every position and age.

    Raises NflverseError if a download fails or cannot be read.
    """
    # Imported here because polars is slow to load and no other command needs this.
    import nflreadpy  # noqa: PLC0415
    from nflreadpy.config import update_config  # noqa: PLC0415

    update_config(cache_mode="filesystem", cache_dir=cache_dir)
    try:
        players = nflreadpy.load_players().select("gsis_id", "birth_date")
        stats = nflreadpy.load_player_stats(list(range(first, last + 1)))
        stats = stats.select(STAT_FRAME_COLUMNS)
    except (OSError, ValueError) as error:
        raise NflverseError(f"Could not load the nflverse data: {error}") from error
    births = birth_dates(players.iter_rows(named=True))
    return fit(season_lines(stats.iter_rows(named=True), births))


def _row(step: AgeStep, age: str, kept: str) -> str:
    return (
        f"{step.position:<8}  {age:>4}  {step.players:>7}  {step.survival:>8.3f}"
        f"  {step.growth:>6.3f}  {step.availability:>12.3f}  {step.factor:>6.3f}"
        f"  {step.error:>5.3f}  {kept}"
    ).rstrip()


def render_fit(found: Fit, first: int, last: int) -> str:
    """Every fitted age, with the rows `curves.py` keeps marked, and how far careers ran."""
    lines = [
        f"Age curves fitted on nflverse's regular seasons {first} to {last}.",
        "Survival: the share, weighted by points a game, who played the next season.",
        "Growth: next season's points a game played over this season's points a game, among them.",
        "Availability: the share of their team's games they played next season, weighted by",
        "their points a game then.",
        "Factor: the three together, for everyone.",
        f"Kept: the ages with at least {MIN_PLAYERS} player-seasons, which the values use, and",
        "the row of every older age, shown with a +, when it has as many.",
        "",
        "Position   Age  Seasons  Survival  Growth  Availability  Factor  Error  Kept",
    ]
    for position, ages in found.steps.items():
        for age, step in sorted(ages.items()):
            lines.append(_row(step, str(age), "yes" if step.players >= MIN_PLAYERS else ""))
        if (older := found.older.get(position)) is not None:
            lines.append(_row(older, f"{older.age}+", "yes"))
    oldest = ", ".join(f"{position} {age}" for position, age in found.oldest.items())
    lines += [
        "",
        f"Oldest age with a season that counts, the last one a player is counted at: {oldest}.",
        "",
        "Spread: how far players near the starters were from the points a game carried to each",
        "season ahead, over a replacement player's. The last one goes for every later season.",
        "Kickers' goes by how far their projections moved: scripts/kicker_spread.py fits it.",
        "",
        "Position  " + "  ".join(f"{ahead:>5}" for ahead in range(1, SPREAD_SEASONS + 1)),
        *(
            f"{position:<8}  " + "  ".join(f"{spread:.3f}" for spread in spreads)
            for position, spreads in found.spreads.items()
        ),
    ]
    return "\n".join(lines)
