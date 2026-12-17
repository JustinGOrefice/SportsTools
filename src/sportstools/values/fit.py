"""Fit the age curves again from nflverse, for `sportstools age-curves`.

The rows it prints are the ones `curves.py` holds, with each factor's standard error, so a
new season can be added and the factors compared before they are changed.
"""

from collections.abc import Mapping
from pathlib import Path

from sportstools.projections.nflverse import STAT_FRAME_COLUMNS, NflverseError
from sportstools.values.ages import MIN_PLAYERS, AgeStep, birth_dates, fit_steps, season_lines

# The first season nflverse has player statistics for.
FIRST_SEASON = 1999


def load_steps(first: int, last: int, cache_dir: Path) -> dict[str, dict[int, AgeStep]]:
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
    return fit_steps(season_lines(stats.iter_rows(named=True), births))


def render_steps(steps: Mapping[str, Mapping[int, AgeStep]], first: int, last: int) -> str:
    """Every fitted age, with the rows `curves.py` keeps marked."""
    lines = [
        f"Age curves fitted on nflverse's regular seasons {first} to {last}.",
        "Factor: next season's points a team game over this season's points a game.",
        f"Kept: the ages with at least {MIN_PLAYERS} player-seasons, which the values use.",
        "",
        "Position  Age  Seasons  Factor  Error  Kept",
    ]
    for position, ages in steps.items():
        for age, step in sorted(ages.items()):
            kept = "yes" if step.players >= MIN_PLAYERS else ""
            lines.append(
                f"{position:<8}  {age:>3}  {step.players:>7}  {step.factor:>6.3f}"
                f"  {step.error:>5.3f}  {kept}".rstrip()
            )
    return "\n".join(lines)
