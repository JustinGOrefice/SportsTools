"""What a rookie draft pick is worth in a dynasty league, from what past rookies went on to do.

The league's Nth pick is worth what the Nth best prospect of an average NFL draft class
goes on to add over a replacement player, for as long as he plays. Only what is known on
draft day decides who the Nth best is: his position and the NFL pick he was taken with.

- **What a prospect adds.** At each position, the points rookies went on to add over the
  replacement player fall away with the NFL pick they were taken with:

      worth = scale * exp(-fall * sqrt(NFL pick))

  The replacement player is found by rank: in a league whose lineups start 24 running
  backs, he is each past season's 25th best running back by points a game. So each season
  is measured against its own players, and passing getting easier since 1999 does not move
  the worth. The rows below hold the scale and the fall for several numbers of starters,
  and a number between two rows takes a worth between theirs.
- **An average class.** How many players at each position have been taken by each NFL pick,
  averaged over the classes. The Nth best prospect is better in some years than in others,
  and a pick is worth the average over them, taking the classes to vary around the average
  one as counts of rare things do (a Poisson distribution).
- **The same scale as a player.** What `worth.py` projects a player to add in later seasons
  leans low, while what past rookies added is what they really scored. Set side by side as
  they are, a pick would look too dear. So the fit also takes what players went on to add,
  by the later value they were given, and a pick gets the later value of the players who
  went on to add as much as its rookies do. A pick whose rookies add no more than players
  with no later value do is worth nothing.

Later seasons are not discounted, as in `worth.py`, so a pick two drafts away counts like
the next one.

`scripts/rookie_picks.py` fits the rows again, checks them on classes the fit did not see
and prints how sure they are. What they cannot say:

- They are averages over very different careers. About half of the rookies taken around the
  8th pick, and most of those taken later, added nothing in their first five seasons.
- The first pick or two are the least sure on the scale of a later value: the players
  valued highest went on to add much the same whether they were given 200 points or 400.
- The Nth pick is the Nth best by position and NFL pick alone. A manager who knows more
  about the prospects may do better than this, and one who drafts for need worse.
- nflverse's player table leaves out some players drafted before 2008, most of them late
  picks who never played, so late picks may be worth a little less. It gives a player the
  position he plays now, not always the one he was drafted at.
- A quarterback's worth rests on a few long careers, which matters most in a league that
  starts two.
- Scoring is half a point a catch, as in `ages.py`. Rookie kickers, fullbacks and players
  who were not drafted are left out.

The statistics and draft picks are nflverse's (CC BY 4.0).
"""

import bisect
import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from sportstools.values.worth import Replacement

# The positions a rookie is valued at.
PROSPECTS = ("QB", "RB", "WR", "TE")

# The NFL picks the players taken so far are counted at.
NFL_PICKS = (1, 2, 4, 8, 12, 16, 24, 32, 48, 64, 96, 128, 160, 192, 224, 256)

# The rest of the prospects are left out once the pick is this sure to be filled.
CERTAIN = 1.0 - 1e-9


@dataclass(frozen=True)
class RookiePosition:
    """What rookies at one position add, and how many are drafted."""

    # The scale and the fall of the worth, by how many players at the position the league's
    # lineups start.
    worth: Mapping[int, tuple[float, float]]
    # How many players at the position an average class has by each of `NFL_PICKS`.
    drafted: Sequence[float]

    def added(self, starters: int, nfl_pick: int) -> float:
        """The points a rookie taken with `nfl_pick` adds over the replacement player in a
        league that starts `starters` players at his position.

        Outside the numbers fitted, the nearest one is used.
        """
        known = sorted(self.worth)
        above = min(bisect.bisect_left(known, starters), len(known) - 1)
        below = above if starters >= known[above] else max(above - 1, 0)
        low, high = (
            scale * math.exp(-fall * math.sqrt(nfl_pick))
            for scale, fall in (self.worth[known[below]], self.worth[known[above]])
        )
        if above == below:
            return low
        share = (starters - known[below]) / (known[above] - known[below])
        return low + share * (high - low)

    def chance(self, nfl_pick: int) -> float:
        """The chance that a class has a player at this position taken with `nfl_pick`."""
        above = bisect.bisect_left(NFL_PICKS, nfl_pick)
        if above == 0:
            return self.drafted[0]
        width = NFL_PICKS[above] - NFL_PICKS[above - 1]
        return (self.drafted[above] - self.drafted[above - 1]) / width


@dataclass(frozen=True)
class RookieFit:
    """Everything a pick's worth is worked out from."""

    positions: Mapping[str, RookiePosition]
    # Later values as `worth.later_value` gives them, each with what the players given it
    # went on to add on average, both rising. The first is a later value of nothing.
    scale: Sequence[tuple[float, float]]

    def later_value(self, added: float) -> float:
        """The later value of the players who went on to add `added` points.

        Nothing when players with no later value add as much, and no more than the best
        players fitted were given.
        """
        values, reached = zip(*self.scale, strict=True)
        above = bisect.bisect_left(reached, added)
        if above == 0:
            return 0.0
        if above == len(reached):
            return float(values[-1])
        share = (added - reached[above - 1]) / (reached[above] - reached[above - 1])
        return float(values[above - 1] + share * (values[above] - values[above - 1]))


@dataclass(frozen=True)
class PickWorth:
    """What one rookie pick is worth in a league."""

    # On the scale of a player's later value, `PlayerValue.later`: what it can be set
    # against a player with.
    later: float
    # The points over a replacement player that the rookies taken there go on to add on
    # average. More than `later`, because a player's later value leans low.
    added: float


def _filled(pick: int, expected: float) -> float:
    """The chance that a class has `pick` or more of the prospects it has `expected` of on
    average."""
    chance = fewer = math.exp(-expected)
    for number in range(1, pick):
        chance *= expected / number
        fewer += chance
    return 1.0 - fewer


def pick_worth(
    pick: int, replacements: Mapping[str, Replacement], fit: RookieFit | None = None
) -> PickWorth:
    """What a league's `pick`th rookie pick, counted from 1 through every round, is worth.

    `replacements` is the league's replacement player at each position, as
    `worth.replacement_levels` gives them: how many players its lineups start decides both
    who the best prospects are and what they add. `fit` is the fitted rows below unless
    another is given.

    The figure is for a rookie's whole career, so it goes with later values that count every
    season, not with ones cut short by a cap on the seasons.
    """
    if pick < 1:
        raise ValueError("a rookie pick is counted from 1")
    fit = fit or fitted_rookies()
    prospects = sorted(
        (
            (found.added(replacements[position].starters, nfl_pick), found.chance(nfl_pick))
            for position, found in fit.positions.items()
            if position in replacements
            for nfl_pick in range(1, NFL_PICKS[-1] + 1)
        ),
        reverse=True,
    )
    added = expected = filled = 0.0
    for worth, chance in prospects:
        # The pick is spent on this prospect when he is the one who makes up the number.
        expected += chance
        reached = _filled(pick, expected)
        added += worth * (reached - filled)
        filled = reached
        if filled >= CERTAIN:
            break
    return PickWorth(fit.later_value(added), added)


# The rows below were fitted on 2026-12-23 by `scripts/rookie_picks.py`, on the classes and
# regular seasons from 1999 to 2025.
FITTED_SEASONS = (1999, 2025)

# Position, starters, scale, fall.
FITTED_WORTH: tuple[tuple[str, int, float, float], ...] = (
    ("QB", 8, 91.9, 0.2093),
    ("QB", 12, 163.9, 0.2067),
    ("QB", 16, 232.8, 0.2020),
    ("QB", 24, 424.2, 0.2024),
    ("QB", 32, 798.5, 0.2040),
    ("RB", 16, 464.3, 0.3488),
    ("RB", 24, 663.0, 0.3197),
    ("RB", 32, 901.7, 0.2973),
    ("RB", 40, 1143.5, 0.2817),
    ("RB", 48, 1346.3, 0.2681),
    ("WR", 16, 115.0, 0.2602),
    ("WR", 24, 196.9, 0.2575),
    ("WR", 32, 299.1, 0.2546),
    ("WR", 40, 387.9, 0.2506),
    ("WR", 48, 491.5, 0.2474),
    ("WR", 60, 661.3, 0.2408),
    ("TE", 8, 192.1, 0.3013),
    ("TE", 12, 261.9, 0.2848),
    ("TE", 16, 415.4, 0.2904),
    ("TE", 24, 756.0, 0.2917),
)

# How many players at each position an average class has by each of `NFL_PICKS`.
FITTED_DRAFTED: dict[str, tuple[float, ...]] = {
    "QB": (
        *(0.74, 1.04, 1.41, 1.74, 2.22, 2.33, 2.74, 3.07),
        *(3.52, 4.00, 5.11, 6.11, 7.30, 8.74, 10.19, 11.26),
    ),
    "RB": (
        *(0.04, 0.15, 0.37, 0.70, 0.96, 1.07, 1.52, 2.19),
        *(3.19, 4.67, 7.15, 10.26, 12.93, 15.44, 17.89, 20.22),
    ),
    "WR": (
        *(0.00, 0.07, 0.37, 1.07, 1.59, 2.00, 3.11, 4.11),
        *(6.33, 8.52, 12.74, 16.56, 19.41, 23.15, 26.48, 30.11),
    ),
    "TE": (
        *(0.00, 0.00, 0.04, 0.15, 0.22, 0.37, 0.67, 1.11),
        *(2.11, 2.96, 4.85, 7.15, 9.33, 11.04, 12.70, 14.52),
    ),
}

# A later value, and what the players given about that went on to add. The groups are those
# with none, then up to 25, 75, 150 and 300 points, then more.
FITTED_SCALE: tuple[tuple[float, float], ...] = (
    (0.0, 28.9),
    (10.8, 95.5),
    (46.2, 170.7),
    (104.6, 263.5),
    (200.6, 338.4),
    (392.0, 371.1),
)


def fitted_rookies() -> RookieFit:
    """The fit from the rows above."""
    worth: dict[str, dict[int, tuple[float, float]]] = {}
    for position, starters, scale, fall in FITTED_WORTH:
        worth.setdefault(position, {})[starters] = (scale, fall)
    return RookieFit(
        {
            position: RookiePosition(rows, FITTED_DRAFTED[position])
            for position, rows in worth.items()
        },
        FITTED_SCALE,
    )
