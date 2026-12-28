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
  is not quite what he goes on to add: it counts the games he plays alone, where a rookie's
  worth here counts the games he misses against him, it leans a little high for the players
  given least, and in a league of 12 it leans low for those given most. So the fit also takes
  what players went on to add, by the later value they were given, and a pick gets the later
  value of the players who went on to add as much as its rookies do. Below the players given
  least it falls away in proportion, to nothing. Each league measured has a scale of its own, by
  how many players its lineups start in all, because the players given most go on to add
  less in a small league. A league between two of them takes a value between theirs.

Later seasons are not discounted, as in `worth.py`, so a pick two drafts away counts like
the next one.

`scripts/rookie_picks.py` fits the rows again, checks them on classes the fit did not see
and prints how sure they are. What they cannot say:

- They are averages over very different careers. About half of the rookies taken around the
  8th pick, and most of those taken later, added nothing in their first five seasons.
- The scale stops at the average of the players given more than 200 points, about 275: too
  few were given far more to tell them apart. The first pick reaches it in every league
  measured, so read it as that much or more.
- On drafts the fit did not see, players given more than 25 points added less than the scale
  says, so the first 12 picks may be worth more beside them: the rookies taken there added 29
  to 70 points more than the players within 60 points of their pick. Quarterbacks added about
  what the scale says or more, and players at the other positions less, so a pick looks too
  cheap beside a running back, a receiver or a tight end.
- The Nth pick is the Nth best by position and NFL pick alone. A manager who knows more
  about the prospects may do better than this, and one who drafts for need worse.
- nflverse's player table leaves out some players drafted before 2008, most of them late
  picks who never played, so late picks may be worth a little less. It gives a player the
  position he plays now, not always the one he was drafted at. It gives the six supplemental
  draft picks of 2002 to 2007 pick 1 of the round they were taken in, and the others since
  1999 no draft year. All are left out, as players not drafted are: one of the six is a
  running back.
- A quarterback's worth rests on a few long careers, which matters most in a league that
  starts two.
- Scoring is half a point a catch, as in `ages.py`. Rookie kickers, fullbacks and players
  who were not drafted are left out.

The statistics and draft picks are nflverse's (CC BY 4.0).
"""

import bisect
import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass

from sportstools.values.worth import Replacement

# The positions a rookie is valued at.
PROSPECTS = ("QB", "RB", "WR", "TE")

# The NFL picks the players taken so far are counted at.
NFL_PICKS = (1, 2, 4, 8, 12, 16, 24, 32, 48, 64, 96, 128, 160, 192, 224, 256)

# The rest of the prospects are left out once the pick is this sure to be filled.
CERTAIN = 1.0 - 1e-9


def _around(known: Iterable[int], starters: int) -> tuple[int, int, float]:
    """The fitted numbers of starters either side of `starters`, and how far it is from the
    first to the second. Outside the numbers fitted, the nearest one twice."""
    ordered = sorted(known)
    above = min(bisect.bisect_left(ordered, starters), len(ordered) - 1)
    below = above if starters >= ordered[above] else max(above - 1, 0)
    width = ordered[above] - ordered[below]
    return ordered[below], ordered[above], (starters - ordered[below]) / width if width else 0.0


def _read_back(scale: Sequence[tuple[float, float]], added: float) -> float:
    """The later value of the players who went on to add `added` points. Below the first of
    the scale it falls away in proportion, to nothing for adding nothing."""
    values, reached = zip(*scale, strict=True)
    above = bisect.bisect_left(reached, added)
    if above == 0:
        return float(values[0] * max(added, 0.0) / reached[0]) if reached[0] > 0 else 0.0
    if above == len(reached):
        return float(values[-1])
    share = (added - reached[above - 1]) / (reached[above] - reached[above - 1])
    return float(values[above - 1] + share * (values[above] - values[above - 1]))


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
        below, above, share = _around(self.worth, starters)
        low, high = (
            scale * math.exp(-fall * math.sqrt(nfl_pick))
            for scale, fall in (self.worth[below], self.worth[above])
        )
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
    # By how many players the league's lineups start at the positions together: later values
    # as `worth.later_value` gives them, each with what the players given it went on to add on
    # average, both rising.
    scales: Mapping[int, Sequence[tuple[float, float]]]

    def later_value(self, added: float, starters: int) -> float:
        """The later value of the players who went on to add `added` points, in a league that
        starts `starters` players in all.

        No more than the best players fitted were given on average. Outside the numbers of
        starters fitted, the nearest one is used.
        """
        below, above, share = _around(self.scales, starters)
        low, high = (_read_back(self.scales[one], added) for one in (below, above))
        return low + share * (high - low)


@dataclass(frozen=True)
class PickWorth:
    """What one rookie pick is worth in a league."""

    # On the scale of a player's later value, `PlayerValue.later`: what it can be set
    # against a player with. It stops at the top of the scale, however much `added` is.
    later: float
    # The points over a replacement player that the rookies taken there go on to add on
    # average.
    added: float


def _filled(pick: int, expected: float) -> float:
    """The chance that a class has `pick` or more of the prospects it has `expected` of on
    average."""
    chance = fewer = math.exp(-expected)
    for number in range(1, pick):
        chance *= expected / number
        fewer += chance
    return 1.0 - fewer


def pick_worths(
    picks: Iterable[int], replacements: Mapping[str, Replacement], fit: RookieFit | None = None
) -> dict[int, PickWorth]:
    """What each of a league's rookie `picks`, counted from 1 through every round, is worth.

    `replacements` is the league's replacement player at each position, as
    `worth.replacement_levels` gives them: how many players its lineups start decides both
    who the best prospects are and what they add. `fit` is the fitted rows below unless
    another is given.

    The figures are for a rookie's whole career, so they go with later values that count every
    season, not with ones cut short by a cap on the seasons.
    """
    fit = fit or fitted_rookies()
    starters = {
        position: replacements[position].starters
        for position in fit.positions
        if position in replacements
    }
    prospects = sorted(
        (
            (found.added(starters[position], nfl_pick), found.chance(nfl_pick))
            for position, found in fit.positions.items()
            if position in starters
            for nfl_pick in range(1, NFL_PICKS[-1] + 1)
        ),
        reverse=True,
    )
    worths = {}
    for pick in picks:
        if pick < 1:
            raise ValueError("a rookie pick is counted from 1")
        added = expected = filled = 0.0
        for worth, chance in prospects:
            # The pick is spent on this prospect when he is the one who makes up the number.
            expected += chance
            reached = _filled(pick, expected)
            added += worth * (reached - filled)
            filled = reached
            if filled >= CERTAIN:
                break
        worths[pick] = PickWorth(fit.later_value(added, sum(starters.values())), added)
    return worths


def pick_worth(
    pick: int, replacements: Mapping[str, Replacement], fit: RookieFit | None = None
) -> PickWorth:
    """What a league's `pick`th rookie pick is worth, as `pick_worths` gives it."""
    return pick_worths((pick,), replacements, fit)[pick]


# The rows below were fitted on 2026-12-23 by `scripts/rookie_picks.py`, on the classes and
# regular seasons from 1999 to 2025. `FITTED_SCALES` was fitted again on 2026-12-27, when later
# values came to count how far a player may score from his carried rate, and that fit gave the
# other rows as they are here.
FITTED_SEASONS = (1999, 2025)

# Position, starters, scale, fall.
FITTED_WORTH: tuple[tuple[str, int, float, float], ...] = (
    ("QB", 8, 91.9, 0.2093),
    ("QB", 12, 163.9, 0.2067),
    ("QB", 16, 232.8, 0.2020),
    ("QB", 24, 424.2, 0.2024),
    ("QB", 32, 798.5, 0.2040),
    ("RB", 16, 504.1, 0.3588),
    ("RB", 24, 714.5, 0.3284),
    ("RB", 32, 966.6, 0.3052),
    ("RB", 40, 1221.5, 0.2890),
    ("RB", 48, 1433.7, 0.2750),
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
        *(0.00, 0.11, 0.33, 0.67, 0.93, 1.04, 1.48, 2.15),
        *(3.15, 4.63, 7.11, 10.22, 12.89, 15.41, 17.85, 20.19),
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

# By how many players a league's lineups start at the positions together: a later value, and
# what the players given about that went on to add. The groups are those given up to 10, 25, 50,
# 100 and 200 points, then more, which rests on 151, 238 and 271 player-seasons. The leagues
# are 8 teams with two QB slots, 12 with one, and 12 with one and a SUPER_FLEX.
FITTED_SCALES: dict[int, tuple[tuple[float, float], ...]] = {
    72: ((7.8, 1.4), (18.4, 7.5), (37.4, 22.3), (70.3, 66.1), (136.1, 162.4), (270.8, 258.7)),
    96: ((6.9, 1.1), (18.3, 9.9), (36.4, 26.3), (70.3, 72.0), (138.6, 187.7), (274.8, 303.5)),
    108: ((7.1, 1.8), (18.1, 10.3), (36.2, 33.3), (70.5, 85.1), (140.0, 220.4), (282.7, 362.1)),
}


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
        FITTED_SCALES,
    )
