"""The age curves the later-season values use, as fitted by `sportstools age-curves`.

Fitted on 2026-12-17 on nflverse's regular seasons from 1999 to 2025 (CC BY 4.0), with the
settings in `ages.py`: seasons of at least 6 games and 5 points a game, half a point a
catch, each age pooled with the ages either side. Only the ages with at least 40
player-seasons of their own are kept. Each row is the position, the age as the season
starts, the player-seasons at that age, the survival (the share, weighted by points a game,
who played the next season), the growth (next season's points a game played over this
season's points a game, among those who played) and the availability (the share of their
team's games they played next season, weighted by their points a game then).

Run `sportstools age-curves` to fit them again and print the same rows.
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
)

# The row of every age older than the oldest kept one, at the age after it: position,
# that age, the player-seasons of every older age, survival, growth, availability.
FITTED_OLDER: tuple[tuple[str, int, int, float, float, float], ...] = (
    ("QB", 35, 114, 0.850, 0.843, 0.805),
    ("RB", 32, 53, 0.712, 0.756, 0.780),
    ("WR", 34, 77, 0.790, 0.749, 0.855),
    ("TE", 30, 122, 0.843, 0.853, 0.833),
    ("K", 33, 213, 0.867, 0.959, 0.896),
)

# The oldest age at which a player at each position had a season that counts. Nobody is
# counted in a season past it.
FITTED_OLDEST: dict[str, int] = {"QB": 45, "RB": 37, "WR": 41, "TE": 37, "K": 47}

# The seasons the steps above were fitted on.
FITTED_SEASONS = (1999, 2025)


def fitted_curves() -> dict[str, AgeCurve]:
    """The curve at each position from the rows above."""
    steps: dict[str, dict[int, tuple[float, float, float]]] = {}
    for position, age, _, survival, growth, availability in (*FITTED_STEPS, *FITTED_OLDER):
        steps.setdefault(position, {})[age] = (survival, growth, availability)
    return {
        position: AgeCurve(position, ages, FITTED_OLDEST[position])
        for position, ages in steps.items()
    }
