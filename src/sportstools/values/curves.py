"""The age curves the later-season values use, as fitted by `sportstools age-curves`.

Fitted on 2026-12-17 on nflverse's regular seasons from 1999 to 2025 (CC BY 4.0), with the
settings in `ages.py`: seasons of at least 6 games and 5 points a game, half a point a
catch, each age pooled with the ages either side. Only the ages with at least 40
player-seasons of their own are kept. Each row is the position, the age as the season
starts, the player-seasons at that age, the survival (the share, weighted by points a game,
who played the next season) and the growth (next season's points for each of his team's
games over this season's points a game, among those who played).

Run `sportstools age-curves` to fit them again and print the same rows.
"""

from sportstools.values.ages import AgeCurve

# Position, age, player-seasons, survival, growth.
FITTED_STEPS: tuple[tuple[str, int, int, float, float], ...] = (
    ("QB", 22, 47, 0.969, 0.822),
    ("QB", 23, 82, 0.949, 0.780),
    ("QB", 24, 101, 0.944, 0.719),
    ("QB", 25, 96, 0.923, 0.736),
    ("QB", 26, 87, 0.936, 0.719),
    ("QB", 27, 82, 0.924, 0.733),
    ("QB", 28, 84, 0.954, 0.688),
    ("QB", 29, 64, 0.950, 0.673),
    ("QB", 30, 66, 0.956, 0.690),
    ("QB", 31, 61, 0.926, 0.699),
    ("QB", 32, 47, 0.909, 0.733),
    ("QB", 33, 42, 0.900, 0.694),
    ("QB", 34, 40, 0.892, 0.708),
    ("RB", 21, 61, 0.952, 0.821),
    ("RB", 22, 147, 0.963, 0.773),
    ("RB", 23, 217, 0.956, 0.730),
    ("RB", 24, 234, 0.955, 0.717),
    ("RB", 25, 199, 0.944, 0.711),
    ("RB", 26, 177, 0.943, 0.718),
    ("RB", 27, 158, 0.932, 0.679),
    ("RB", 28, 126, 0.913, 0.640),
    ("RB", 29, 90, 0.892, 0.607),
    ("RB", 30, 58, 0.850, 0.585),
    ("RB", 31, 53, 0.825, 0.600),
    ("WR", 21, 71, 0.988, 0.893),
    ("WR", 22, 177, 0.973, 0.827),
    ("WR", 23, 266, 0.960, 0.806),
    ("WR", 24, 268, 0.958, 0.768),
    ("WR", 25, 268, 0.957, 0.761),
    ("WR", 26, 256, 0.956, 0.728),
    ("WR", 27, 228, 0.951, 0.727),
    ("WR", 28, 168, 0.943, 0.717),
    ("WR", 29, 145, 0.943, 0.727),
    ("WR", 30, 111, 0.927, 0.711),
    ("WR", 31, 86, 0.913, 0.702),
    ("WR", 32, 65, 0.881, 0.700),
    ("WR", 33, 46, 0.871, 0.705),
    ("TE", 22, 45, 0.948, 0.765),
    ("TE", 23, 57, 0.962, 0.779),
    ("TE", 24, 79, 0.981, 0.781),
    ("TE", 25, 80, 0.984, 0.747),
    ("TE", 26, 77, 0.978, 0.724),
    ("TE", 27, 72, 0.964, 0.712),
    ("TE", 28, 72, 0.952, 0.722),
    ("TE", 29, 58, 0.932, 0.707),
    ("K", 23, 54, 0.915, 0.856),
    ("K", 24, 62, 0.947, 0.851),
    ("K", 25, 61, 0.954, 0.827),
    ("K", 26, 66, 0.936, 0.852),
    ("K", 27, 65, 0.922, 0.889),
    ("K", 28, 59, 0.939, 0.882),
    ("K", 29, 62, 0.953, 0.877),
    ("K", 30, 52, 0.950, 0.844),
    ("K", 31, 46, 0.954, 0.866),
    ("K", 32, 43, 0.957, 0.852),
)

# The row of every age older than the oldest kept one, at the age after it: position,
# that age, the player-seasons of every older age, survival, growth.
FITTED_OLDER: tuple[tuple[str, int, int, float, float], ...] = (
    ("QB", 35, 114, 0.850, 0.679),
    ("RB", 32, 53, 0.712, 0.590),
    ("WR", 34, 77, 0.790, 0.640),
    ("TE", 30, 122, 0.843, 0.710),
    ("K", 33, 213, 0.867, 0.860),
)

# The oldest age at which a player at each position had a season that counts. Nobody is
# counted in a season past it.
FITTED_OLDEST: dict[str, int] = {"QB": 45, "RB": 37, "WR": 41, "TE": 37, "K": 47}

# The seasons the steps above were fitted on.
FITTED_SEASONS = (1999, 2025)


def fitted_curves() -> dict[str, AgeCurve]:
    """The curve at each position from the rows above."""
    steps: dict[str, dict[int, tuple[float, float]]] = {}
    for position, age, _, survival, growth in (*FITTED_STEPS, *FITTED_OLDER):
        steps.setdefault(position, {})[age] = (survival, growth)
    return {
        position: AgeCurve(position, ages, FITTED_OLDEST[position])
        for position, ages in steps.items()
    }
