"""A player's worth as cover for an injury: what the bench saves when a starter misses a game.

In each week after this one, every starter at a position the chance was measured for has a
chance of missing his game, whatever the reason: an injury, an illness, a suspension or a
benching. This week's injury report already says who is ruled out this week, so this week
has none. When a starter misses, the best lineup without him takes his place, so a roster
loses less when its bench has someone to fill in. Each player misses on his own. Where a
team's open slots are nested, what it is expected to lose to absences in a week counts
every number of them at once, worked out exactly in `lineup/advice.py` (#270). That covers
a bench player who would fill in for two or three starters at once, and one who would fill
in but misses the game too. Where a league's flex slots overlap, it is counted to the
second order instead (#259): the chance times the sum over its starters of what the lineup
loses without each, plus the chance squared times the sum over pairs of what the two cost
together beyond what each costs alone, which leaves out three or more at once.

The chance, by how many weeks ahead the game is, was measured on nflverse's public weekly
statistics, snap counts and injury reports (CC BY 4.0) with `scripts/cover_chance.py`. A
starter there is a quarterback, running back, receiver or tight end ranked among the
starters of a league of 12 teams by half-PPR points a game, who played in a week and was
not listed out or doubtful before it. He missed a later game when he had no offensive snap
in it. nflverse's snap counts start in 2013. Its schedules call the Rams STL to 2015, the
Chargers SD to 2016 and the Raiders OAK to 2019, and its statistics name them as they are
now, so both are put in today's names. Fitted on 2013 to 2020, over 63,973 later games, the
chances held on 2021 to 2025, which the fit did not see: they expected 5,173 of the games
looked at to be missed, and 5,001 were. By position they were within about 11%:
quarterbacks and receivers missed fewer games than expected, running backs and tight ends
a few more. A factor for each position, fitted on the first seasons, did no better on the
later ones, so one chance serves every position.
The chances kept are those of every season from 2013 to 2025 together. Seasons from 2023
on missed about 15% fewer games than they expect. Of the pairs of starters looked at in the
same later week from 2021 to 2025, the chances fitted on 2013 to 2020, squared, expected
30,499 to have both missed it, and 27,873 did: 8.6% fewer, a little more than the 6.5% fewer
that the 3.3% fewer single absences give squared, so two absences are counted as unrelated.

A kicker's chance was measured the same way (#260), with the kickers ranked among the 12
starters by Sleeper's default kicking points, and a game missed when he had no
special-teams snap in it. From 2013 to 2025, over 13,740 later games, kickers missed
673, about 38% as often as the other positions would have. The share moves a great deal
from season to season, from 0.3% of the later games in 2014 to 14% in 2024, and recent
seasons ran above it: fitted on 2013 to 2020, it expected 159 of the later games in 2021
to 2025 to be missed, and 408 were. The owner chose on 2026-12-24 to count kickers at the
share over every season together, which likely counts them a little low.

Individual defenders were measured the same way (#1): linemen, linebackers and defensive
backs ranked among the starters of a league of 12 teams starting 24 of each and a defenders'
flex, by a common scoring for defenders, with a game missed when he had no defensive snap in
it. Fitted on 2013 to 2020 they missed 6,209 of 55,739 later games, 0.85 times what the
other positions' chances expect. On 2021 to 2025 they missed 4,210 of 33,774, where those
chances expected 4,445 and the same chances times 0.85 expected 3,767. That factor did no
better on the later seasons, as the factor for each position did not for the others, so a
defender has their chance. Linemen missed fewer games than it expects (983 where it expected
1,294 on the later seasons), linebackers and defensive backs about as many.

A team's defense always plays, so it has no chance of missing a game, and a second
defense is worth nothing as cover.
"""

from collections.abc import Sequence

# The chance that a starter expected to play this week misses his team's game, by how many
# weeks ahead the game is: a week ahead first. Further ahead than the table goes keeps its
# last chance, which rests on the fewest games.
MISS_CHANCES = (
    0.055,
    0.087,
    0.107,
    0.121,
    0.128,
    0.141,
    0.148,
    0.159,
    0.168,
    0.181,
    0.192,
    0.208,
    0.230,
    0.265,
)

# The same for a kicker: a week ahead first, the last for any week further ahead.
KICKER_MISS_CHANCES = (
    0.014,
    0.027,
    0.036,
    0.045,
    0.047,
    0.051,
    0.054,
    0.061,
    0.066,
    0.068,
    0.091,
    0.103,
    0.116,
    0.123,
)

# The positions the chance was measured for.
COVERED_POSITIONS = frozenset({"QB", "RB", "WR", "TE", "K", "DL", "LB", "DB"})


def miss_chance(ahead: int, position: str | None = None) -> float:
    """The chance a starter misses a game `ahead` weeks from this one: none this week.

    It is a kicker's for `position` K, and none for a position that was not measured, such
    as a team defense. With no position given it is that of the other positions measured,
    individual defenders' included.
    """
    if ahead <= 0 or (position is not None and position not in COVERED_POSITIONS):
        return 0.0
    chances = KICKER_MISS_CHANCES if position == "K" else MISS_CHANCES
    return chances[min(ahead, len(chances)) - 1]


def chances_label(this_week: int, weeks: Sequence[int], position: str | None = None) -> str:
    """The chance a starter misses a game, over the weeks shown after `this_week`, for a
    reason: a kicker's for `position` K."""
    later = [week for week in weeks if week > this_week]
    if not later:
        return ""
    first = miss_chance(later[0] - this_week, position)
    last = miss_chance(later[-1] - this_week, position)
    if first == last:
        return f"{first:.0%} a game"
    return f"{first:.0%} in week {later[0]}, rising to {last:.0%} by week {later[-1]}"
