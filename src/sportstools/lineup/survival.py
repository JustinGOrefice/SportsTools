"""The chance to survive this week's cut, in a league that cuts the lowest score each week.

What counts in such a league is not having the lowest score of the teams left, so the chance
to survive is the chance that your score is not the lowest. Each team's score is treated as the
chance to win treats it (`matchup.py`): normal around the sum of its starters' points, with a
spread from theirs. Two players in one NFL game are linked by `SAME_GAME_LINK`, which is 0, so
the teams' scores are independent of each other, and the chance that one team has the lowest
score is one integral over its score: the chance of each score, times the chance that every
other team scores more. It is worked out exactly, to well within a hundredth of a percentage
point, so nothing is simulated. Were the link set above 0, the links between teams would be
left out, as each team's own would not.

A team whose every starter's game is over, or who counts for nothing, has a fixed score. A tie
for the lowest score between fixed scores, compared to the hundredth as Sleeper scores, is
split evenly, since Sleeper does not document how it breaks one. A chance is shown as settled
only where the fixed scores settle it.

The lineup with the most expected points does not always give the best chance to survive, so
for each bench player, starting him in place of the starter the start/sit engine would take
out is checked, as for the chance to win, and each swap that raises the chance to survive by
`MIN_GAIN` or more is listed.
"""

import itertools
import math
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
from datetime import datetime

from sportstools.lineup.advice import Advice, Change
from sportstools.lineup.confidence import SAME_GAME_LINK
from sportstools.lineup.matchup import Side, Swap, Swing, bench_swaps, moves_with, side
from sportstools.lineup.race import UNSETTLED, Score

# How many standard deviations either side of a team's expected score the integral runs over.
# A score further out has a chance below 1e-18.
REACH = 9.0
# The integral is split into this many equal panels first. Each is then halved until its
# halves agree with it to within the tolerance, so a steep step, as from a team whose spread is
# near zero, is followed as closely as a gentle slope.
PANELS = 16
TOLERANCE = 1e-10
# How many times a panel may be halved. A panel of a spread of 18 standard deviations halved
# this often is far narrower than any spread.
DEPTH = 40


def _above(x: float) -> float:
    """The chance that a standard normal variable is above `x`."""
    return 0.5 * math.erfc(x / math.sqrt(2.0))


def _density(z: float) -> float:
    """The standard normal density at `z`."""
    return math.exp(-0.5 * z * z) / math.sqrt(2.0 * math.pi)


def _hundredths(points: float) -> float:
    """A fixed score as Sleeper keeps it: to the hundredth."""
    return round(points, 2)


def _simpson(
    f: Callable[[float], float], low: float, high: float, ends: tuple[float, float]
) -> tuple[float, float]:
    """Simpson's rule over one panel, whose ends have the integrand at `ends`: the integrand
    at its middle, and the estimate."""
    at = f((low + high) / 2)
    return at, (high - low) / 6 * (ends[0] + 4 * at + ends[1])


def _refined(  # noqa: PLR0913, PLR0917 - one panel as Simpson's rule left it, passed on whole
    f: Callable[[float], float],
    low: float,
    high: float,
    ends: tuple[float, float, float],
    whole: float,
    tolerance: float,
    depth: int = 0,
) -> float:
    """The integral over one panel, halved until its halves agree with the whole. `ends` is
    the integrand at the panel's low end, its middle and its high end."""
    middle = (low + high) / 2
    left_at, left = _simpson(f, low, middle, (ends[0], ends[1]))
    right_at, right = _simpson(f, middle, high, (ends[1], ends[2]))
    error = left + right - whole
    if depth >= DEPTH or abs(error) <= 15 * tolerance:
        return left + right + error / 15
    return _refined(
        f, low, middle, (ends[0], left_at, ends[1]), left, tolerance / 2, depth + 1
    ) + _refined(f, middle, high, (ends[1], right_at, ends[2]), right, tolerance / 2, depth + 1)


def _integral(f: Callable[[float], float], low: float, high: float) -> float:
    """The integral of `f` from `low` to `high`, by adaptive Simpson's rule over `PANELS`
    even panels."""
    edges = [low + (high - low) * step / PANELS for step in range(PANELS + 1)]
    total = 0.0
    for start, end in itertools.pairwise(edges):
        first, last = f(start), f(end)
        at, whole = _simpson(f, start, end, (first, last))
        total += _refined(f, start, end, (first, at, last), whole, TOLERANCE / PANELS)
    return total


def lowest_chance(scores: Mapping[int, Score], team: int) -> float:
    """The chance that `team` has the lowest of the week's scores, by roster id.

    A team with a spread: the integral, over its score, of the chance of that score times the
    chance that every other team scores more, which a fixed score below it rules out. A team
    with a fixed score: none while another fixed score is lower, and otherwise the chance that
    every team with a spread scores more, shared evenly with the fixed scores level with it.
    """
    own = scores[team]
    fixed = {
        other: _hundredths(score.points) for other, score in scores.items() if score.spread <= 0
    }
    spread = [score for other, score in scores.items() if other != team and score.spread > 0]
    floor = min(fixed.values(), default=math.inf)
    if own.spread <= 0:
        points = fixed[team]
        if points > floor:
            return 0.0
        level = sum(1 for found in fixed.values() if found == points)
        above = math.prod(_above((points - score.points) / score.spread) for score in spread)
        return above / level
    top = REACH if math.isinf(floor) else min(REACH, (floor - own.points) / own.spread)
    if top <= -REACH:
        return 0.0

    def chance(z: float) -> float:
        points = own.points + own.spread * z
        above = math.prod(_above((points - score.points) / score.spread) for score in spread)
        return _density(z) * above

    return _integral(chance, -REACH, top)


def lowest_chances(scores: Mapping[int, Score]) -> dict[int, float]:
    """Each team's chance to have the lowest of the week's scores, by roster id, as
    `lowest_chance` works it out. They add up to 1."""
    return {team: lowest_chance(scores, team) for team in scores}


def settled(scores: Mapping[int, Score], team: int) -> bool:
    """Whether the fixed scores settle whether `team` has the lowest score: every score is
    fixed, or its own is and another fixed score is lower."""
    if scores[team].spread > 0:
        return False
    fixed = [_hundredths(score.points) for score in scores.values() if score.spread <= 0]
    return len(fixed) == len(scores) or _hundredths(scores[team].points) > min(fixed)


def _kept(chance: float, sure: bool) -> float:
    """A chance kept off 0 and 1, unless it is `sure`, since an estimate rounded to them would
    read as settled."""
    return chance if sure else min(max(chance, UNSETTLED), 1.0 - UNSETTLED)


def survival_chance(scores: Mapping[int, Score], team: int) -> float:
    """The chance `team` survives the week's cut: that its score is not the lowest, kept off 0
    and 1 unless the fixed scores settle it."""
    return _kept(1.0 - lowest_chance(scores, team), settled(scores, team))


def lowest_shown(scores: Mapping[int, Score]) -> dict[int, float]:
    """Each team's chance to have the lowest score, as `lowest_chances` gives it, kept off 0
    and 1 unless the fixed scores settle it."""
    return {
        team: _kept(chance, settled(scores, team))
        for team, chance in lowest_chances(scores).items()
    }


@dataclass(frozen=True)
class SurvivalOutlook:
    """The chance to survive the week's cut, with the lineup as set and as recommended."""

    # Your starters as set, and your team's roster id.
    mine: Side
    mine_id: int
    # Every other team left, by roster id, with its starters as set now.
    others: Mapping[int, Side]
    # The chance to survive with the lineup as it is set now.
    chance: float
    # The start/sit engine's changes. Empty when it would start the same players.
    changes: tuple[Change, ...] = ()
    # The recommended lineup and its chance to survive. None without changes.
    recommended: Side | None = None
    recommended_chance: float | None = None
    # Swaps from the recommended lineup that raise the chance to survive, the best first.
    swaps: tuple[Swap, ...] = ()
    # Each team's chance to have the week's lowest score, yours as set, by roster id.
    lowest: Mapping[int, float] = field(default_factory=dict)
    # Whether every game of the week has kicked off, so the lineup can no longer change.
    locked: bool = False
    # The team Sleeper lists as your opponent this week, when it pairs teams. None otherwise.
    paired_with: str | None = None

    @property
    def best(self) -> Side:
        """The lineup the swaps start from: the recommended one, or the one set."""
        return self.recommended or self.mine

    @property
    def best_chance(self) -> float:
        return self.chance if self.recommended_chance is None else self.recommended_chance

    @property
    def teams(self) -> int:
        """How many teams are left, yours included."""
        return len(self.others) + 1

    def scores(self) -> dict[int, Score]:
        """Every team's score this week, by roster id, yours as set."""
        found = {team: Score(other.points, other.spread) for team, other in self.others.items()}
        return {**found, self.mine_id: Score(self.mine.points, self.mine.spread)}


def assess_survival(  # noqa: PLR0913, PLR0917 - the week's teams, as the caller has read them
    mine: Side,
    mine_id: int,
    others: Mapping[int, Side],
    advice: Advice,
    now: datetime,
    scored: Mapping[str, float],
    *,
    locked: bool = False,
    paired_with: str | None = None,
) -> SurvivalOutlook:
    """The chance to survive with the lineup as set and as recommended, and the swaps that help.

    `mine` is your lineup as set, with roster id `mine_id`, `others` every other team left, by
    roster id, `advice` the start/sit engine's calls for your lineup and `scored` Sleeper's
    points so far for your players, by player id. `locked` says every game of the week has
    kicked off, and `paired_with` names the team Sleeper lists as your opponent, if it does.
    """
    scores = {team: Score(other.points, other.spread) for team, other in others.items()}

    def chance(team: Side) -> float:
        return survival_chance({**scores, mine_id: Score(team.points, team.spread)}, mine_id)

    recommended = recommended_chance = None
    if advice.changes:
        starters = [(call.slot, call.player) for call in advice.calls]
        recommended = side(mine.team_name, starters, now, scored)
        recommended_chance = chance(recommended)
    outlook = SurvivalOutlook(
        mine,
        mine_id,
        others,
        chance(mine),
        advice.changes,
        recommended,
        recommended_chance,
        lowest=lowest_shown({**scores, mine_id: Score(mine.points, mine.spread)}),
        locked=locked,
        paired_with=paired_with,
    )
    swaps = bench_swaps(advice, outlook.best, outlook.best_chance, now, chance)
    return replace(outlook, swaps=swaps)


def survival_swing(
    outlook: SurvivalOutlook, player_id: str, link: float = SAME_GAME_LINK
) -> Swing | None:
    """How far the chance to survive moves with one of your starters' scores, as set.

    `low` is the chance when he scores one spread below the points he counts for, and `high`
    one spread above them. Your score and his are normal together, so once his is known yours
    is still normal: its mean moves by how far the two vary together, and its variance drops
    by what his score explains, as `matchup.swing` works it out. Every other team's score is
    left as it is. A starter who counts at fixed points, and one not in your lineup, moves
    nothing: each gives None.
    """
    mine = outlook.mine
    found = [
        entry
        for entry in mine.entries
        if entry.player is not None and entry.player.player_id == player_id
    ]
    if len(found) != 1 or not found[0].spread:
        return None
    his = found[0]
    together = moves_with(mine.entries, his, link)
    # Your score's variance, with the same link: how far it moves with each starter's, added up.
    variance = sum(moves_with(mine.entries, entry, link) for entry in mine.entries)
    shift = together / his.spread
    left = math.sqrt(max(variance - together * together / (his.spread * his.spread), 0.0))
    scores = outlook.scores()

    def chance(points: float) -> float:
        return survival_chance({**scores, outlook.mine_id: Score(points, left)}, outlook.mine_id)

    return Swing(chance(mine.points - shift), chance(mine.points + shift))
