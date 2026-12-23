"""How often an NBA team goes up by a margin and still loses, for Early Win.

Early Win, which FanDuel and DraftKings both run, pays a moneyline as a win once the team
leads by the promotion's margin at any point in the game, overtime included, or wins at
the end. Its worth is the chance the team gets that far ahead and goes on to lose, on top
of the moneyline's own chance.

The game's margin is taken as a Brownian path from 0 at tip-off: it drifts toward the
team's expected margin and wanders by `swing` points over the game. A team whose fair
chance of winning is p ends up ahead with that chance when the drift is the swing times
the normal quantile of p. The reflection principle then gives the chance that the path
reaches the margin and still ends below 0:

    exp(2 z m / s) * Phi(-2 m / s - z)

with z the normal quantile of p, m the margin and s the swing. The real score moves in
baskets and its swings run larger than its final margin suggests, so the swing is not the
spread of final margins: it was fitted on what happened, by `scripts/early_win.py`, on
SportsDataverse's ESPN play-by-play and Bet Better's closing win chances for the NBA's
2021-22 to 2025-26 regular seasons. ROADMAP.md, under #189, has the figures and the check
on seasons the fit did not see.
"""

import math
from statistics import NormalDist

from sportstools.odds.the_odds_api import NBA

# The sport it was measured for, by The Odds API's key.
MEASURED_SPORTS = frozenset({NBA})

# The margins measured, in whole points. Past 20 too few games went that way to check.
FEWEST_POINTS = 5
MOST_POINTS = 20

# The swing in points, a straight line in the margin: SWING_AT_TEN at a margin of 10, and
# SWING_PER_POINT more for each point above it. Fitted by `scripts/early_win.py` on the
# 5,879 regular-season games from 2021-22 to mid-March 2026 that it kept, after a fit on
# 2021-22 to 2023-24 had been checked on the two seasons after.
SWING_AT_TEN = 19.20
SWING_PER_POINT = -0.124
GAMES_MEASURED = 5_879

# The closing win chances of the teams measured ran from 5.7% to 94.3%. A team whose fair
# chance is outside this range was not measured, so no figure is given for it.
LOWEST_CHANCE = 0.06
HIGHEST_CHANCE = 0.94

# Under this fair chance, the figure ran a little high on the seasons measured: teams with a
# 10% to 20% chance led by 10 and lost 128 times where it gives 160.
LONG_UNDERDOG = 0.2
# Under this fair chance, few teams were measured: TEAM_GAMES_UNDER_TENTH of them.
TENTH = 0.1
TEAM_GAMES_UNDER_TENTH = 87

_NORMAL = NormalDist()


def measured(margin: float) -> bool:
    """Whether Early Win was measured for this margin: a whole number of points in range."""
    return float(margin).is_integer() and FEWEST_POINTS <= margin <= MOST_POINTS


def in_range(probability: float) -> bool:
    """Whether a team with this fair chance of winning is like the teams measured."""
    return LOWEST_CHANCE <= probability <= HIGHEST_CHANCE


def swing(margin: float) -> float:
    """How far a game's margin wanders, in points, for a lead of `margin`."""
    return SWING_AT_TEN + SWING_PER_POINT * (margin - 10.0)


def lead_and_lose_at(probability: float, margin: float, spread: float) -> float:
    """The chance a team leads by `margin` at some point and loses, on a path whose swing is
    `spread` points, given its fair chance of winning."""
    if not 0.0 <= probability <= 1.0:
        raise ValueError(f"a probability is between 0 and 1, not {probability!r}")
    if margin <= 0.0 or spread <= 0.0:
        raise ValueError("a margin and a swing are more than 0 points")
    # A team sure to win never loses, and one sure to lose never leads.
    if probability in (0.0, 1.0):
        return 0.0
    drift = _NORMAL.inv_cdf(probability)
    reach = margin / spread
    return math.exp(2.0 * drift * reach) * _NORMAL.cdf(-2.0 * reach - drift)


def lead_and_lose(probability: float, margin: int) -> float:
    """The chance an NBA team leads by `margin` points at some point and loses, from the
    model with the swing fitted on the games measured."""
    if not measured(margin):
        raise ValueError(
            f"Early Win was measured for margins of {FEWEST_POINTS} to {MOST_POINTS} points, "
            f"not {margin!r}"
        )
    return lead_and_lose_at(probability, margin, swing(margin))
