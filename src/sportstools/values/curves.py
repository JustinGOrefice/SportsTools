"""The age curves the later-season values use, as fitted by `sportstools age-curves`.

Fitted on 2026-12-17 on nflverse's regular seasons from 1999 to 2025 (CC BY 4.0), with the
settings in `ages.py`: seasons of at least 6 games and 5 points a game, half a point a
catch, each age pooled with the ages either side. Only the ages with at least 40
player-seasons of their own are kept. Each row is the position, the age as the season
starts, the player-seasons at that age, and the factor: next season's points for each of
his team's games over this season's points a game.

Run `sportstools age-curves` to fit them again and print the same rows.
"""

from sportstools.values.ages import AgeCurve

# Position, age, player-seasons, factor.
FITTED_STEPS: tuple[tuple[str, int, int, float], ...] = (
    ("QB", 22, 47, 0.796),
    ("QB", 23, 82, 0.740),
    ("QB", 24, 101, 0.678),
    ("QB", 25, 96, 0.679),
    ("QB", 26, 87, 0.674),
    ("QB", 27, 82, 0.678),
    ("QB", 28, 84, 0.657),
    ("QB", 29, 64, 0.639),
    ("QB", 30, 66, 0.660),
    ("QB", 31, 61, 0.647),
    ("QB", 32, 47, 0.666),
    ("QB", 33, 42, 0.625),
    ("QB", 34, 40, 0.632),
    ("RB", 21, 61, 0.782),
    ("RB", 22, 147, 0.744),
    ("RB", 23, 217, 0.698),
    ("RB", 24, 234, 0.685),
    ("RB", 25, 199, 0.671),
    ("RB", 26, 177, 0.677),
    ("RB", 27, 158, 0.633),
    ("RB", 28, 126, 0.584),
    ("RB", 29, 90, 0.542),
    ("RB", 30, 58, 0.497),
    ("RB", 31, 53, 0.495),
    ("WR", 21, 71, 0.882),
    ("WR", 22, 177, 0.805),
    ("WR", 23, 266, 0.774),
    ("WR", 24, 268, 0.736),
    ("WR", 25, 268, 0.728),
    ("WR", 26, 256, 0.696),
    ("WR", 27, 228, 0.691),
    ("WR", 28, 168, 0.676),
    ("WR", 29, 145, 0.686),
    ("WR", 30, 111, 0.659),
    ("WR", 31, 86, 0.641),
    ("WR", 32, 65, 0.617),
    ("WR", 33, 46, 0.614),
    ("TE", 22, 45, 0.725),
    ("TE", 23, 57, 0.750),
    ("TE", 24, 79, 0.766),
    ("TE", 25, 80, 0.735),
    ("TE", 26, 77, 0.708),
    ("TE", 27, 72, 0.687),
    ("TE", 28, 72, 0.688),
    ("TE", 29, 58, 0.660),
    ("K", 23, 54, 0.783),
    ("K", 24, 62, 0.806),
    ("K", 25, 61, 0.789),
    ("K", 26, 66, 0.798),
    ("K", 27, 65, 0.819),
    ("K", 28, 59, 0.828),
    ("K", 29, 62, 0.836),
    ("K", 30, 52, 0.802),
    ("K", 31, 46, 0.825),
    ("K", 32, 43, 0.816),
)

# The seasons the steps above were fitted on.
FITTED_SEASONS = (1999, 2025)


def fitted_curves() -> dict[str, AgeCurve]:
    """The curve at each position from the rows above."""
    factors: dict[str, dict[int, float]] = {}
    for position, age, _, factor in FITTED_STEPS:
        factors.setdefault(position, {})[age] = factor
    return {position: AgeCurve(position, ages) for position, ages in factors.items()}
