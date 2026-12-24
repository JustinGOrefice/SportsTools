"""The chance to win a week's game in a best-ball league.

In a best-ball league nobody sets a lineup: once the week is over, Sleeper starts each
team's highest-scoring lineup, so a team scores its best lineup of the week. That lineup is
only known afterwards, so the week is played out many times over:

- Each player who can score counts as a starter does in `matchup.py`: at Sleeper's points
  once his game is over, at his points so far and the share of his projection still to come
  while it is on, and at his projection otherwise. A player on a bye, without an NFL team,
  ruled out or without a projection counts as 0. Players on the reserve or taxi list cannot
  score.
- In each run, every player's score is drawn from a normal spread around those points, with
  their spread as its standard deviation, each independent of the others.
- Each team's best lineup from the draws is found as the start/sit engine fills its slots
  (`optimizer.py`), exactly, so a flex slot takes whoever scored most of those left.
- The run goes to the team whose best lineup scores more, and a tie counts as half a win.

The runs start from a fixed seed, so the same rosters and projections give the same chance.
A team's best lineup over the runs scores more on average than the lineup with the most
expected points, because each run picks whoever happened to score most.
"""

import math
import random
import statistics
from collections.abc import Mapping, Sequence
from datetime import datetime

from sportstools.lineup.matchup import BestBall, Entry, Side, count
from sportstools.lineup.optimizer import Option, best_lineup
from sportstools.projections.outlook import PlayerOutlook
from sportstools.sleeper.lineup import TeamLineup
from sportstools.sleeper.models import RosterSlots

# How many times the week is played out. A chance near one half is then within about one
# and a half percentage points, nineteen times in twenty.
RUNS = 5_000
SEED = 20261224

# How close to 0 or 1 the chance may come, as the chance to make the playoffs keeps it.
UNSETTLED = 1e-12

# What a player without a position is listed under.
NO_POSITION = "-"


def pool(
    lineup: TeamLineup,
    outlooks: Mapping[str, PlayerOutlook],
    now: datetime,
    scored: Mapping[str, float],
) -> Side:
    """A team's players who can score this week, its starters and its bench, by position.

    `outlooks` holds each player's outlook by player id, and `scored` Sleeper's points so far.
    """
    players = [item.player for item in lineup.starters if item.player is not None]
    players += lineup.bench
    entries = []
    for player in players:
        outlook = outlooks.get(player.player_id)
        if outlook is not None:
            entries.append(count(outlook.position or NO_POSITION, outlook, now, scored))
    return Side(lineup.team_name, tuple(entries))


def _eligible(slots: Sequence[str], entries: Sequence[Entry]) -> list[frozenset[int]]:
    """The slots each player may fill, by his position."""
    return [
        frozenset(
            index
            for index, slot in enumerate(slots)
            if entry.player is not None
            and entry.player.position in RosterSlots.eligible_positions(slot)
        )
        for entry in entries
    ]


def best_score(
    slots: Sequence[str], eligible: Sequence[frozenset[int]], draws: Sequence[float]
) -> float:
    """The most a team scores with one draw of its players' scores, over the league's slots."""
    options = [
        Option(str(index), draw, fits)
        for index, (draw, fits) in enumerate(zip(draws, eligible, strict=True))
        if fits
    ]
    chosen = best_lineup(len(slots), options)
    return sum(draws[int(player_id)] for player_id in chosen.values())


def _draw(entries: Sequence[Entry], rng: random.Random) -> list[float]:
    return [
        entry.points + entry.spread * rng.gauss() if entry.spread else entry.points
        for entry in entries
    ]


def best_ball(slots: Sequence[str], mine: Side, theirs: Side, *, runs: int = RUNS) -> BestBall:
    """The chance the first team's best lineup outscores the second's, and both teams' scores.

    `slots` is the league's starting slots, and each side holds every player who can score.
    """
    # The draws only need to be repeatable, not unpredictable.
    rng = random.Random(SEED)  # noqa: S311 - a simulation, not a secret
    fits = _eligible(slots, mine.entries), _eligible(slots, theirs.entries)
    ours: list[float] = []
    rivals: list[float] = []
    won = 0.0
    for _ in range(runs):
        first = best_score(slots, fits[0], _draw(mine.entries, rng))
        second = best_score(slots, fits[1], _draw(theirs.entries, rng))
        ours.append(first)
        rivals.append(second)
        won += 0.5 if math.isclose(first, second) else 1.0 if first > second else 0.0
    chance = min(max(won / runs, UNSETTLED), 1.0 - UNSETTLED)
    return BestBall(
        chance=chance,
        points=statistics.fmean(ours),
        spread=statistics.pstdev(ours),
        their_points=statistics.fmean(rivals),
        their_spread=statistics.pstdev(rivals),
    )
