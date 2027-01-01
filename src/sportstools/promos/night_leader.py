"""The chance an NBA player has the night's most points, rebounds and assists, for
DraftKings' King of the Court, and what a share of its pool is likely to be.

King of the Court splits a pool of bonus bets between everyone whose qualifying bet was on
the player who led the night in points, rebounds and assists together. So its worth turns on
two things no book prices: how often a player leads the night, and how many people share the
pool when he does.

The first comes from the night's own prices. A book's line on a player, with its margin
removed, says what he is expected to have. How far players land from what was expected of
them was fitted by `scripts/night_leader.py` on SportsDataverse's ESPN box scores, as a
normal curve whose variance grows in a straight line with the figure expected. Each player's
chance of finishing above every other then follows, taking the players as independent.

The second is an estimate. Everyone who backs the leader gets an equal share, so a popular
player pays less. On the nights with a reported share, the number who backed the leader went
up in step with his chance of leading, so the people entered are taken to pick players as
often as they lead. ROADMAP.md, under #190, has the figures and what they do not show.
"""

import math
from collections.abc import Sequence
from statistics import NormalDist

from sportstools.odds.the_odds_api import NBA

# The market each player's expected figure is read from, by The Odds API's key.
POINTS_REBOUNDS_ASSISTS = "player_points_rebounds_assists"

# The sport it was measured for.
MEASURED_SPORT = NBA

# The variance of a player's points, rebounds and assists around the figure expected of him:
# VARIANCE, and VARIANCE_PER_POINT more for each point of that figure. Fitted by
# `scripts/night_leader.py`.
VARIANCE = 27.2
VARIANCE_PER_POINT = 2.05

# How many people enter on a night, until the promotion gives its own figure. Worked out from
# the shares reported for six nights of the 2026-27 season with one leader, which put it
# between about 55,000 and 182,000. The owner chose it on 2026-12-31.
ENTRANTS = 80_000

# A player less likely to lead than this is left out, as the owner chose that day. The least
# likely leader of those six nights was given 2.3%, so how many people back a longer shot is
# not known.
LOWEST_CHANCE = 0.025

# The width of the steps the chance of leading is added up over, in points, and how many
# spreads past the lowest and the highest figure expected they run.
_STEP = 1.0
_REACH = 8.0
# Stands in for a chance too small to take the logarithm of.
_TINY = 1e-300

_NORMAL = NormalDist()
_ROOT_TWO = math.sqrt(2.0)


def spread(expected: float) -> float:
    """How far a player lands from the figure expected of him, as a standard deviation."""
    if expected < 0.0:
        raise ValueError(f"a player is expected to have 0 or more, not {expected!r}")
    return math.sqrt(VARIANCE + VARIANCE_PER_POINT * expected)


def expected_from(point: float, over: float) -> float:
    """The figure a line expects of a player, from its fair chance of going over.

    The chance of going over `point` is the normal chance above it, for a curve centred on
    the figure and as wide as `spread` has it there. That is a quadratic in the distance
    between the two, and the root on the side the chance leans to is the one meant.
    """
    if not 0.0 < over < 1.0:
        raise ValueError(f"a chance of going over is between 0 and 1, not {over!r}")
    lean = _NORMAL.inv_cdf(over)
    half = lean * lean * VARIANCE_PER_POINT / 2.0
    reach = math.sqrt(half * half + lean * lean * (VARIANCE + VARIANCE_PER_POINT * point))
    return max(0.0, point + half + math.copysign(reach, lean))


def lead_chances(expected: Sequence[float]) -> list[float]:
    """Each player's chance of finishing above all the others, from the figures expected of
    them, in the order given. They add up to 1.

    A tie splits the pool between the players tied, which this counts as each leading half
    the time.
    """
    if not expected:
        return []
    curves = [(figure, spread(figure) * _ROOT_TWO) for figure in expected]
    low = min(figure - _REACH * width for figure, width in curves)
    high = max(figure + _REACH * width for figure, width in curves)
    chances = [0.0] * len(curves)
    below = [0.0] * len(curves)
    for step in range(1, math.ceil((high - low) / _STEP) + 1):
        edge = low + step * _STEP
        here = [0.5 * math.erfc((figure - edge) / width) for figure, width in curves]
        # The chance each player is under the middle of this step, as a logarithm, so that
        # the product over the others is a sum with one taken out.
        logs = [
            math.log(max((before + now) / 2.0, _TINY))
            for before, now in zip(below, here, strict=True)
        ]
        everyone = sum(logs)
        for index, (before, now) in enumerate(zip(below, here, strict=True)):
            if now > before:
                chances[index] += (now - before) * math.exp(everyone - logs[index])
        below = here
    return chances


def share(pool: float, entrants: float, chance: float) -> float:
    """What each person who backed a player is likely to be paid if he leads, in bonus bets.

    The people entered are taken to back each player as often as he leads, and the pool is
    split equally between those who backed the leader. No share is more than the pool.
    """
    if pool <= 0.0 or entrants <= 0.0:
        raise ValueError("a pool and the people who share it are more than 0")
    if not 0.0 < chance <= 1.0:
        raise ValueError(f"a chance of leading is more than 0 and at most 1, not {chance!r}")
    return min(pool, pool / (entrants * chance))
