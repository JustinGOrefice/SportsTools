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

In the regular season of a league that also plays each team against the median score, the
same runs give the chance to win that game too: every other team's players are drawn the
same way, each team scores its best lineup of the draws, and the run is a win when yours is
in the top half of the week's scores. A tie at the line between the halves shares the places
left above it among the teams level there.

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
# The other teams' players are drawn from a seed of their own, so that adding the game
# against the median leaves the head-to-head game's draws as they were.
OTHERS_SEED = SEED + 1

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


def top_half_share(mine: float, scores: Sequence[float]) -> float:
    """How much of a win against the median a score is, among every other team's scores.

    The top half of the week's scores wins. A tie at the line between the halves shares the
    places left above it among the teams level there.
    """
    places = (len(scores) + 1) // 2
    above = sum(1 for score in scores if score > mine and not math.isclose(score, mine))
    level = sum(1 for score in scores if math.isclose(score, mine))
    if above + level < places:
        return 1.0
    if above >= places:
        return 0.0
    return (places - above) / (level + 1)


def best_ball(
    slots: Sequence[str],
    mine: Side,
    theirs: Side,
    *,
    others: Sequence[Side] | None = None,
    runs: int = RUNS,
) -> BestBall:
    """The chance the first team's best lineup outscores the second's, and both teams' scores.

    `slots` is the league's starting slots, and each side holds every player who can score.
    `others` holds every other team in the league when it also plays each team against the
    median score this week: the chance to win that game is then worked out too. An empty
    `others` is a league of the two teams alone.
    """
    # The draws only need to be repeatable, not unpredictable.
    rng = random.Random(SEED)  # noqa: S311 - a simulation, not a secret
    rest = random.Random(OTHERS_SEED)  # noqa: S311 - a simulation, not a secret
    fits = _eligible(slots, mine.entries), _eligible(slots, theirs.entries)
    teams = [(team.entries, _eligible(slots, team.entries)) for team in others or ()]
    ours: list[float] = []
    rivals: list[float] = []
    won = 0.0
    top = 0.0
    for _ in range(runs):
        first = best_score(slots, fits[0], _draw(mine.entries, rng))
        second = best_score(slots, fits[1], _draw(theirs.entries, rng))
        ours.append(first)
        rivals.append(second)
        won += 0.5 if math.isclose(first, second) else 1.0 if first > second else 0.0
        if others is not None:
            scores = [
                best_score(slots, eligible, _draw(entries, rest)) for entries, eligible in teams
            ]
            top += top_half_share(first, [second, *scores])
    return BestBall(
        chance=_unsettled(won / runs),
        points=statistics.fmean(ours),
        spread=statistics.pstdev(ours),
        their_points=statistics.fmean(rivals),
        their_spread=statistics.pstdev(rivals),
        median=_unsettled(top / runs) if others is not None else None,
    )


def _unsettled(chance: float) -> float:
    """A chance kept off 0 and 1, because a simulation cannot tell a sure thing from a near one."""
    return min(max(chance, UNSETTLED), 1.0 - UNSETTLED)
