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

In a league that cuts the lowest score each week, one set of runs draws every team left the
same way, and each team's chance to be cut is the share of the runs in which its best lineup
scores the least, a tie for the lowest shared evenly among the teams level there
(`best_ball_survival`). Where the players who fit each two of a team's slots are either apart
or one group holds the other, as in any league whose slots' positions nest, as those of a
position's own slot, FLEX and SUPER_FLEX do, filling the slots from the fewest players to the
most, each with the highest draw left that fits it, finds each best lineup exactly and far
faster (`fill_order`), which a league of 18 teams needs.

The runs start from a fixed seed, so the same rosters and projections give the same chance.
A team's best lineup over the runs scores more on average than the lineup with the most
expected points, because each run picks whoever happened to score most.
"""

import itertools
import math
import random
import statistics
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime

from sportstools.lineup.matchup import BestBall, Entry, Side, count
from sportstools.lineup.optimizer import FILL_BONUS, Option, best_lineup
from sportstools.lineup.race import Score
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


def fill_order(slot_count: int, eligible: Sequence[frozenset[int]]) -> tuple[int, ...] | None:
    """The order to fill a team's `slot_count` slots in, by index, one at a time with the
    highest draw left that fits each, so that it is sure to find the best lineup. None where
    no such order is sure to. `eligible` holds the slots each of the team's players fits.

    The slots go from the fewest players who fit them to the most, and the order is given
    only where the players who fit any two slots are either apart or one group holds the
    other. Then whenever two slots share a player, every player who fits the earlier one fits
    the later one too, and filling in order is exact. Take the first slot and the highest
    draw that fits it. A best lineup that starts him in a later slot can swap him with whoever
    it starts in the first, who fits the later slot too, for the same points. One that leaves
    the first slot empty can move him there, and one that leaves him out can start him there
    in place of whoever it starts, for as many points or more. So some best lineup starts him
    in the first slot, unless his draw would take points off, when some best lineup leaves it
    empty. The slots and players left are the same problem again, and still keep the rule.

    That holds whatever positions a player fits. With one position each, as `_eligible`
    reads them, the rule holds wherever the positions of each two slots are nested or apart.
    With slots RB and WR, a player who fits both and draws 10 and one who fits RB alone and
    draws 5, WR goes first, to the player who fits both, and RB to the other, for 15, where
    filling RB first would leave WR empty. Add a player who fits WR alone and no order is
    given, since RB and WR then share a player and each has one the other lacks. WRRB_FLEX
    and REC_FLEX, with a receiver, a back and a tight end, are the same.
    """
    players = [
        frozenset(player for player, fits in enumerate(eligible) if slot in fits)
        for slot in range(slot_count)
    ]
    for first, second in itertools.combinations(players, 2):
        if not first.isdisjoint(second) and not (first.issubset(second) or second.issubset(first)):
            return None
    return tuple(sorted(range(slot_count), key=lambda slot: len(players[slot])))


def filled_score(
    order: Sequence[int], eligible: Sequence[frozenset[int]], draws: Sequence[float]
) -> float:
    """The most a team scores with one draw of its players' scores, filling the slots in
    `order`, as `fill_order` gives it, each with the highest draw left that fits it: what
    `best_score` finds, faster. A slot is left empty, as the start/sit engine leaves it, when
    the highest draw left for it is below the engine's bonus for filling a slot."""
    left = sorted(range(len(draws)), key=draws.__getitem__, reverse=True)
    total = 0.0
    # Plain loops, not a generator for each slot: this runs for every team in every run.
    for slot in order:
        for at, player in enumerate(left):
            if slot in eligible[player]:
                if draws[player] + FILL_BONUS > 0:
                    total += draws[player]
                    del left[at]
                break
    return total


def lineup_scorer(
    slots: Sequence[str], eligible: Sequence[frozenset[int]]
) -> Callable[[Sequence[float]], float]:
    """How a team's best lineup of one draw is scored, `eligible` holding the slots each of its
    players fits: by filling the slots in order where `fill_order` gives an order, and
    otherwise as the start/sit engine fills them (`best_score`)."""
    order = fill_order(len(slots), eligible)
    if order is None:
        return lambda draws: best_score(slots, eligible, draws)
    return lambda draws: filled_score(order, eligible, draws)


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


def lowest_share(mine: float, scores: Sequence[float]) -> float:
    """How much of the week's lowest score a score is, among every other team's scores, in a
    league that cuts the lowest score each week.

    It is all of it when every other score is higher, and none of it when any is lower. A tie
    for the lowest score is shared evenly among the teams level there, since Sleeper does not
    document how it breaks one.
    """
    if any(score < mine and not math.isclose(score, mine) for score in scores):
        return 0.0
    level = sum(1 for score in scores if math.isclose(score, mine))
    return 1.0 / (level + 1)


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


@dataclass(frozen=True)
class BestBallSurvival:
    """The week's cut in a best-ball league that cuts the lowest score each week, where each
    team scores its best lineup of the week, by roster id."""

    # Each team's chance to have the week's lowest score: the share of the draws in which its
    # best lineup scores the least, a tie shared evenly. Kept off 0 and 1, unless the scores of
    # the games already over settle it (`_settled`).
    lowest: Mapping[int, float]
    # Each team's best lineup over the draws: its mean, and one standard deviation around it.
    scores: Mapping[int, Score]

    def survival(self, team: int) -> float:
        """The chance `team` survives the cut: that its best lineup does not score the least,
        kept off 0 and 1 where `lowest` is."""
        return 1.0 - self.lowest[team]


def best_ball_survival(
    slots: Sequence[str], teams: Mapping[int, Side], *, runs: int = RUNS
) -> BestBallSurvival:
    """Each team's chance to have the lowest of the week's scores, with each team scoring its
    best lineup of the week, and its best lineup's score.

    `slots` is the league's starting slots, and `teams` every team left, by roster id, each
    with every player who can score. One set of draws from the fixed seed gives every figure:
    in each run every team's players are drawn, the teams in the order of their roster ids,
    each team scores its best lineup of the draws (`lineup_scorer`), and the lowest score is cut
    (`lowest_share`). So with two teams the draws are those of `best_ball`, the lower roster
    id's team first. A chance is kept off 0 and 1 unless the fixed scores settle it
    (`_settled`).
    """
    # The draws only need to be repeatable, not unpredictable.
    rng = random.Random(SEED)  # noqa: S311 - a simulation, not a secret
    gauss = rng.gauss
    order = sorted(teams)
    scorers = {team: lineup_scorer(slots, _eligible(slots, teams[team].entries)) for team in order}
    # Each player's points and spread, read once: each run draws them as `_draw` does.
    counted = {team: [(item.points, item.spread) for item in teams[team].entries] for team in order}
    drawn: dict[int, list[float]] = {team: [] for team in order}
    shares = dict.fromkeys(order, 0.0)
    for _ in range(runs):
        scores = {
            team: scorers[team](
                [
                    points + spread * gauss() if spread else points
                    for points, spread in counted[team]
                ]
            )
            for team in order
        }
        low = min(scores.values(), default=0.0)
        for team, score in scores.items():
            drawn[team].append(score)
            # Only a score level with the lowest has any share of it.
            if math.isclose(score, low):
                others = [found for other, found in scores.items() if other != team]
                shares[team] += lowest_share(score, others)
    fixed = {
        team: drawn[team][0]
        for team in order
        if drawn[team] and not any(entry.spread for entry in teams[team].entries)
    }
    lowest = {}
    for team in order:
        settled = _settled(team, fixed, len(order))
        lowest[team] = _unsettled(shares[team] / runs) if settled is None else settled
    return BestBallSurvival(
        lowest=lowest,
        scores={
            team: Score(statistics.fmean(drawn[team]), statistics.pstdev(drawn[team]))
            for team in order
        },
    )


def _settled(team: int, fixed: Mapping[int, float], teams: int) -> float | None:
    """`team`'s chance to have the lowest score where the scores of the games already over
    settle it, as the chance to survive in any other league that cuts the lowest score each
    week settles it (`survival.settled`). None where they do not.

    `fixed` holds the best score of each team whose every player counts at fixed points, the
    same in every draw, and `teams` how many teams are left. A team with a fixed score is sure
    not to be cut while another fixed score is lower, and every team's chance is settled once
    every score is fixed, a tie split evenly.
    """
    if team not in fixed:
        return None
    share = lowest_share(fixed[team], [score for other, score in fixed.items() if other != team])
    return share if share == 0.0 or len(fixed) == teams else None
