"""The age curves the later-season values use, as fitted by `sportstools age-curves`.

Fitted on 2026-12-17 on nflverse's regular seasons from 1999 to 2025 (CC BY 4.0), with the
settings in `ages.py`: seasons of at least 6 games and 5 points a game, half a point a
catch, each age pooled with the ages either side. The defenders' rows (DL, LB and DB) were
fitted on 2026-12-26 on the same seasons, with a common scoring for defenders, and that fit
gave every other row as it is here. Only the ages with at least 40
player-seasons of their own are kept. Each row is the position, the age as the season
starts, the player-seasons at that age, the survival (the share, weighted by points a game,
who played the next season), the growth (next season's points a game played over this
season's points a game, among those who played) and the availability (the share of their
team's games they played next season, weighted by their points a game then).

Run `sportstools age-curves` to fit them again and print the same rows, but for the kickers'
spread, which `scripts/kicker_spread.py` fits.
"""

from sportstools.values.ages import AgeCurve

# Position, age, player-seasons, survival, growth, availability.
FITTED_STEPS: tuple[tuple[str, int, int, float, float, float], ...] = (
    ("QB", 22, 47, 0.969, 1.005, 0.818),
    ("QB", 23, 82, 0.949, 0.961, 0.811),
    ("QB", 24, 101, 0.944, 0.921, 0.780),
    ("QB", 25, 96, 0.923, 0.922, 0.798),
    ("QB", 26, 87, 0.936, 0.912, 0.789),
    ("QB", 27, 82, 0.924, 0.923, 0.795),
    ("QB", 28, 84, 0.954, 0.896, 0.768),
    ("QB", 29, 64, 0.950, 0.871, 0.772),
    ("QB", 30, 66, 0.956, 0.877, 0.787),
    ("QB", 31, 61, 0.926, 0.863, 0.809),
    ("QB", 32, 47, 0.909, 0.899, 0.816),
    ("QB", 33, 42, 0.900, 0.873, 0.795),
    ("QB", 34, 40, 0.892, 0.901, 0.787),
    ("RB", 21, 61, 0.952, 0.981, 0.837),
    ("RB", 22, 147, 0.963, 0.931, 0.830),
    ("RB", 23, 217, 0.956, 0.889, 0.821),
    ("RB", 24, 234, 0.955, 0.864, 0.830),
    ("RB", 25, 199, 0.944, 0.850, 0.837),
    ("RB", 26, 177, 0.943, 0.848, 0.847),
    ("RB", 27, 158, 0.932, 0.824, 0.824),
    ("RB", 28, 126, 0.913, 0.800, 0.799),
    ("RB", 29, 90, 0.892, 0.777, 0.782),
    ("RB", 30, 58, 0.850, 0.753, 0.777),
    ("RB", 31, 53, 0.825, 0.756, 0.794),
    ("WR", 21, 71, 0.988, 1.046, 0.854),
    ("WR", 22, 177, 0.973, 0.973, 0.850),
    ("WR", 23, 266, 0.960, 0.944, 0.854),
    ("WR", 24, 268, 0.958, 0.900, 0.854),
    ("WR", 25, 268, 0.957, 0.890, 0.855),
    ("WR", 26, 256, 0.956, 0.859, 0.847),
    ("WR", 27, 228, 0.951, 0.860, 0.845),
    ("WR", 28, 168, 0.943, 0.845, 0.849),
    ("WR", 29, 145, 0.943, 0.863, 0.843),
    ("WR", 30, 111, 0.927, 0.842, 0.844),
    ("WR", 31, 86, 0.913, 0.845, 0.831),
    ("WR", 32, 65, 0.881, 0.822, 0.852),
    ("WR", 33, 46, 0.871, 0.829, 0.851),
    ("TE", 22, 45, 0.948, 0.946, 0.809),
    ("TE", 23, 57, 0.962, 0.926, 0.842),
    ("TE", 24, 79, 0.981, 0.908, 0.860),
    ("TE", 25, 80, 0.984, 0.874, 0.855),
    ("TE", 26, 77, 0.978, 0.861, 0.840),
    ("TE", 27, 72, 0.964, 0.843, 0.845),
    ("TE", 28, 72, 0.952, 0.846, 0.854),
    ("TE", 29, 58, 0.932, 0.835, 0.847),
    ("K", 23, 54, 0.915, 0.961, 0.890),
    ("K", 24, 62, 0.947, 0.965, 0.882),
    ("K", 25, 61, 0.954, 0.938, 0.882),
    ("K", 26, 66, 0.936, 0.963, 0.885),
    ("K", 27, 65, 0.922, 0.973, 0.913),
    ("K", 28, 59, 0.939, 0.980, 0.900),
    ("K", 29, 62, 0.953, 0.963, 0.910),
    ("K", 30, 52, 0.950, 0.944, 0.894),
    ("K", 31, 46, 0.954, 0.986, 0.878),
    ("K", 32, 43, 0.957, 0.972, 0.877),
    ("DL", 22, 54, 0.994, 0.935, 0.853),
    ("DL", 23, 100, 0.984, 0.902, 0.864),
    ("DL", 24, 110, 0.961, 0.878, 0.846),
    ("DL", 25, 156, 0.968, 0.857, 0.845),
    ("DL", 26, 139, 0.967, 0.853, 0.847),
    ("DL", 27, 132, 0.979, 0.852, 0.856),
    ("DL", 28, 133, 0.965, 0.843, 0.854),
    ("DL", 29, 109, 0.950, 0.823, 0.840),
    ("DL", 30, 86, 0.954, 0.788, 0.816),
    ("DL", 31, 61, 0.938, 0.785, 0.808),
    ("LB", 21, 40, 0.984, 1.026, 0.874),
    ("LB", 22, 124, 0.969, 0.976, 0.859),
    ("LB", 23, 239, 0.969, 0.930, 0.853),
    ("LB", 24, 288, 0.962, 0.905, 0.849),
    ("LB", 25, 302, 0.959, 0.893, 0.848),
    ("LB", 26, 306, 0.946, 0.894, 0.850),
    ("LB", 27, 258, 0.945, 0.880, 0.843),
    ("LB", 28, 217, 0.930, 0.853, 0.844),
    ("LB", 29, 186, 0.920, 0.830, 0.835),
    ("LB", 30, 135, 0.896, 0.823, 0.849),
    ("LB", 31, 99, 0.879, 0.840, 0.844),
    ("LB", 32, 76, 0.867, 0.837, 0.854),
    ("LB", 33, 51, 0.856, 0.828, 0.852),
    ("DB", 21, 65, 0.964, 0.915, 0.851),
    ("DB", 22, 175, 0.957, 0.906, 0.840),
    ("DB", 23, 291, 0.965, 0.887, 0.833),
    ("DB", 24, 342, 0.962, 0.873, 0.826),
    ("DB", 25, 368, 0.964, 0.872, 0.826),
    ("DB", 26, 331, 0.951, 0.873, 0.823),
    ("DB", 27, 279, 0.947, 0.867, 0.823),
    ("DB", 28, 247, 0.927, 0.855, 0.818),
    ("DB", 29, 205, 0.903, 0.842, 0.818),
    ("DB", 30, 161, 0.878, 0.844, 0.822),
    ("DB", 31, 103, 0.857, 0.823, 0.820),
    ("DB", 32, 68, 0.836, 0.824, 0.802),
    ("DB", 33, 50, 0.784, 0.832, 0.796),
)

# The row of every age older than the oldest kept one, at the age after it: position,
# that age, the player-seasons of every older age, survival, growth, availability.
FITTED_OLDER: tuple[tuple[str, int, int, float, float, float], ...] = (
    ("QB", 35, 114, 0.850, 0.843, 0.805),
    ("RB", 32, 53, 0.712, 0.756, 0.780),
    ("WR", 34, 77, 0.790, 0.749, 0.855),
    ("TE", 30, 122, 0.843, 0.853, 0.833),
    ("K", 33, 213, 0.867, 0.959, 0.896),
    ("DL", 32, 81, 0.854, 0.733, 0.826),
    ("LB", 34, 70, 0.794, 0.854, 0.808),
    ("DB", 34, 66, 0.679, 0.835, 0.863),
)

# The oldest age at which a player at each position had a season that counts. Nobody is
# counted in a season past it.
FITTED_OLDEST: dict[str, int] = {
    "QB": 45,
    "RB": 37,
    "WR": 41,
    "TE": 37,
    "K": 47,
    "DL": 39,
    "LB": 38,
    "DB": 38,
}

# How far players near the starters were from the points a game carried to each of the next
# seasons, as a share of a replacement player's, the next season first. The last one goes for
# every season after it. Fitted on 2026-12-27 on the same seasons, and that fit gave every row
# above as it is here. Kickers' row is another measure, how far their projections moved, and was
# fitted by `scripts/kicker_spread.py` on 2026-12-28, on kickers valued in 2005 to 2024 (`ages.py`).
FITTED_SPREADS: dict[str, tuple[float, ...]] = {
    "QB": (0.247, 0.286, 0.355, 0.430, 0.497),
    "RB": (0.421, 0.495, 0.551, 0.595, 0.653),
    "WR": (0.365, 0.418, 0.473, 0.531, 0.576),
    "TE": (0.340, 0.376, 0.431, 0.476, 0.552),
    "K": (0.088, 0.090, 0.092, 0.092, 0.100),
    "DL": (0.304, 0.334, 0.386, 0.452, 0.503),
    "LB": (0.222, 0.254, 0.298, 0.348, 0.399),
    "DB": (0.205, 0.238, 0.287, 0.336, 0.393),
}

# The seasons the rows above were fitted on, but for the kickers' spread.
FITTED_SEASONS = (1999, 2025)


def fitted_curves() -> dict[str, AgeCurve]:
    """The curve at each position from the rows above."""
    steps: dict[str, dict[int, tuple[float, float, float]]] = {}
    for position, age, _, survival, growth, availability in (*FITTED_STEPS, *FITTED_OLDER):
        steps.setdefault(position, {})[age] = (survival, growth, availability)
    return {
        position: AgeCurve(
            position, ages, FITTED_OLDEST[position], FITTED_SPREADS.get(position, ())
        )
        for position, ages in steps.items()
    }
