"""Ranked waiver targets for one team, each paired with the player to drop.

A pickup is worth the expected points it adds to the team's best lineup, summed over this
week and the weeks left in the season. That one figure carries what a pickup is judged by:

- Next week and the rest of the season are both in the sum.
- A free agent at the team's weakest position adds the most, because he takes a slot from
  the weakest starter. One who would only sit on the bench adds nothing.
- A week when a starter is on a bye is a week the free agent can fill, and a week when the
  free agent is on a bye is a week he adds nothing.

Each lineup is chosen by the start/sit engine, under its rules: a player whose game has
started is locked, and one ruled out by injury is not started.

The drop for a target is the player whose loss costs the lineup least once the target is
on the team. Among players who cost nothing, it is the one projected for the fewest points.
A player the tool cannot judge is never the drop: one with no projection, or one ruled out by
injury. Nor is one whose game has started, as he is locked, except for a target whose own game
this week has started. He is on waivers until the league's clear day, after this week, when
nobody is locked, so his move is a claim for then, its drop is made then too, and neither
changes this week's lineup: the move counts from next week on, and a move below it is counted
with that drop still on the team this week.

Nobody is dropped while the team has room for the target: first in its open roster spots, and
then in the spots that open when one of its players moves to an open reserve spot
(`pool.reserve_spots`): one listed on injured reserve or as physically unable to perform, or, where
the league's settings let him on reserve, one listed Out, Doubtful, suspended, DNR or NA. The move
names him. He stays on the team, and moving him costs the lineup nothing, as he is ruled out of
this week already. Once his status no longer lets him on reserve he has to come off it, and
somebody else has to go. For a player on injured reserve whose return is counted (below), that
is counted: from the week he may be back he takes a roster spot, and once more such players are
back than the roster has open spots, the player worth least goes (`back_on_roster`), counting
each week his points times the chance that he is still on the roster. So is it for a player
listed Out or Doubtful, from the next week in full (`returns.off_reserve`). For anyone else that
drop is not counted, and the move says so. A player listed Out or Doubtful, which cover this week
alone, is in the lineups again from the next week on while he is on the bench or in a starting
slot. One with any other of those statuses counts as out for the season, but for one on injured
reserve whose return is counted.

The team's own players on injured reserve count from the first week each may play, at the
chance that he is back by then, as a free agent on it does (below): one on the bench or in a
starting slot where he is, and one on the reserve list on the bench of each week he may be back
in, taking a roster spot as above. One on the reserve list who is fit, or listed Out or Doubtful,
is on the bench in full from the next week on, as he would be there, and takes a roster spot
then (`returns.off_reserve`), as the owner chose on 2027-01-01. Anyone else on the reserve list is
in no lineup.

A status that covers this week alone makes no room for a target who has played this week
(`brief`): he can be claimed only after it, when the status is gone. So such a target needs a
drop where no other room is left, and the spot goes to a move below for one who has yet to play.

A target is listed only when he clearly beats the bench: the move has to add points, and
the probability that it does has to be outside the coin-flip range the start/sit calls use.
"No move" is a normal result.

A week that counts nothing for the team, such as one of its bye in the league's playoffs, can
be named (`idle`). The first week given is still the one whose injury report is known and whose
games may have started, but nothing a move does in an idle week is counted, and no reason
gives points in it.

In a league that cuts the lowest score each week, each week after the next cut's counts at
the chance the team is still in then (`weights`): its gain and cover times the chance, their
variance times its square, and the lineup points the bid is set against times it too.

The targets are moves that fit on the roster together. The first is the move that adds most
to the roster as it is. Each after it is the move that adds most with the moves above it
made: their pickups are on the bench, their drops are gone and their open roster spots, those
opened by a move to reserve among them, are used. So no two moves drop the same player or fill
the same open spot, a player picked up above is never the drop, and a move that no longer
clearly adds points once those are made is left out. The first two are a pair: when another of
the moves that add most, with the best move after it, adds clearly more than the first move and
the best after it, that pair comes first. Each bid is worked out from the whole budget left, as
if no bid above it were placed, since not every claim wins, so the bids together can come to
more than the budget.

In a dynasty league each player's value in the seasons after this one can be given (from
`values/worth.py`). A move then also counts what it adds beyond this season: the target's
later value less the drop's. The drop is the player whose loss costs least this season and
after it together, a move that costs more later than it adds now is not listed, and the
targets are ranked by both together. A free agent who does not clearly add points this
season is listed as a stash only when the move adds at least `STASH_MARGIN` points this
season and after it together, and more after this season than it costs in it.

A free agent on injured reserve is valued from the first week he may play, each week at
his projection times the chance that he has come back by then (`returns.py`), as are the team's
own players on it. That counts
less than he adds if he is back, so such a target is not listed on points he may not score.
In a dynasty league a free agent ruled out by injury can still be a stash for the seasons
after this one.

Sleeper's trending adds are not points, so they are not mixed into the ranking. They
settle a tie, they are given as a reason, and the most-added free agents the projections
do not rate are listed separately, because the projections can be slow to notice a change
in a player's role and a wave of adds is often the first sign of one. The baseline is
slowest. The usage model reads snap counts and hands on part of the chances of a teammate
ruled out by his injury status, but it is slow to see a role that opens in full.
"""

import copy
import math
from collections import defaultdict
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime
from functools import partial

from sportstools.lineup.advice import (
    THIN_HISTORY,
    Absences,
    Candidate,
    Starters,
    Status,
    best_starters,
    best_starters_absent,
    classify,
    is_ruled_out,
)
from sportstools.lineup.confidence import chance_to_outscore, is_coin_flip
from sportstools.lineup.guillotine import CUT, lineup_in_league
from sportstools.lineup.playoffs import FINAL_WEEK
from sportstools.lineup.playoffs_report import chance_text
from sportstools.lineup.report import percent
from sportstools.projections.models import Schedule
from sportstools.projections.outlook import SHORT_TERM, PlayerOutlook
from sportstools.sleeper.lineup import LineupPlayer, LineupSlot, TeamLineup
from sportstools.sleeper.models import RosterSlots
from sportstools.values.worth import healed
from sportstools.waivers.cover import COVERED_POSITIONS, chances_label, miss_chance
from sportstools.waivers.pool import RESERVE_STATUSES, Spot
from sportstools.waivers.returns import Return, kept

# The most targets listed for a team.
MAX_TARGETS = 5

# The most trending free agents listed beside the targets.
MAX_WATCHED = 5

# The window Sleeper's trending adds are counted over, in hours.
TRENDING_HOURS = 24

# A bid is the share of the budget left that matches the pickup's share of the lineup's
# expected points, times this. A pickup that adds 4% to the lineup is worth 20% of it.
BID_FACTOR = 5.0

# The largest share of the budget left that is suggested for one player, except in the
# league's last week, when all of it can go.
MAX_BID_SHARE = 0.5

# The fewest points a stash, a pickup for the seasons after this one, has to add this season
# and after it together. Later values are averages over very different careers, so a stash has
# to add clearly more than nothing. Valued at week 8 of past seasons, 68% of the swaps of one
# player for another with this much between them paid off from 2005 to 2015, and 66% from 2016
# to 2020: `scripts/backtest_stash.py`, run on 2026-12-27. It was 17 until later values counted
# how far a player may score from his carried rate (`values/ages.py`), which makes every
# difference larger: 63% and 68% paid off at 17 then, over about as many swaps.
STASH_MARGIN = 60.0

# What the reports say of it.
MARGIN_BASIS = "a margin at which about two in three such swaps paid off on past seasons"

# How many of the moves that add most are looked at in each place of the leading set, each
# with the best moves after it, for a set that adds clearly more than the moves found one at
# a time. A third doubled the time the check of a pair cost and changed no list in made-up
# searches.
LEADING_FIRSTS = 2

# How many of the first moves are chosen as a set (`_Roster._leading_set`): each place but
# the last looks at the `LEADING_FIRSTS` moves that add most there. A set of three took 68%
# longer at 16 weeks and changed no list in made-up searches, so the owner chose two.
LEADING_SET = 2

# The least a move's worth as cover has to change for its reasons to say so: less rounds to
# nothing.
SHOWN_COVER = 0.05

# Differences smaller than this come from the order numbers were added in.
_EPSILON = 1e-9


@dataclass(frozen=True)
class WeekOutlooks:
    """Every relevant player's outlook for one week: the team's players and the free agents."""

    week: int
    outlooks: Mapping[str, PlayerOutlook]


@dataclass(frozen=True)
class WeekGain:
    """What a move does to the team's best lineup in one week."""

    week: int
    # The expected points the move adds. Negative when the drop would have started.
    gain: float
    # The slot the target starts in. None when he does not start.
    slot: str | None
    # The target's projected points that week. None when he does not start.
    points: float | None
    # The player who leaves the lineup to make room for him.
    leaver: PlayerOutlook | None
    # The variance of `gain` and `cover`: the squared spreads of the players who enter or
    # leave, and of those who would fill in for a starter who misses.
    variance: float
    # The expected points the move saves when a starter misses the week's game, because the
    # bench has someone better to fill in. Negative when the drop would have filled in.
    # Zero this week, whose injury report already says who is ruled out.
    cover: float = 0.0
    # For each starter whose absence the move changes what the lineup loses, the chance that
    # he misses the week and the move then adds points.
    misses: tuple[float, ...] = ()
    # What the week counts for: 1, or in a league that cuts a team each week, in a week after
    # the next cut, the chance that the team is still in then.
    weight: float = 1.0

    @property
    def counted_gain(self) -> float:
        """What the move adds to the best lineup in the week, as the total counts it."""
        return self.gain * self.weight

    @property
    def counted_cover(self) -> float:
        """What the move saves in the week when a starter misses, as the total counts it."""
        return self.cover * self.weight

    @property
    def counted_variance(self) -> float:
        """The variance of the week's counted gain and cover: a week that counts times its
        weight varies times its square."""
        return self.variance * self.weight**2


@dataclass(frozen=True)
class Bid:
    """A suggested bid in the league's waiver budget, and what held it where it is."""

    amount: int
    # The most any other team that can bid has left, when the bid is a dollar over it, so
    # that no other team can bid as much. None when the bid is below that.
    rival: int | None = None
    # Whether the bid is over the half of the budget left that a bid is held to outside the
    # league's last week.
    over_half: bool = False


# The fewest claims this season that a position needs before a target is compared with its
# claims alone. With fewer, he is compared with the claims at every position.
POSITION_CLAIMS = 5


@dataclass(frozen=True)
class PastClaims:
    """The waiver claims of one position, or of every position, that went through in the
    league this season."""

    # None for every position.
    position: str | None
    claims: int
    # How many had another team claiming the same player in the same run.
    contested: int
    # The winning bids of those, in a league with a waiver budget.
    bids: tuple[int, ...] = ()

    def beaten(self, amount: int) -> int:
        """How many of the contested claims a bid of `amount` is over the winning bid of."""
        return sum(amount > bid for bid in self.bids)


def past_for(
    position: str | None, past: Mapping[str | None, PastClaims], *, budget: bool
) -> PastClaims | None:
    """The claims a target is compared with: those of his position when it has enough,
    otherwise those of every position, or None when neither has enough.

    In a league with a budget only the contested claims say what it took to win one, so
    they are the ones counted.
    """

    def enough(found: PastClaims | None) -> bool:
        if found is None:
            return False
        return (found.contested if budget else found.claims) >= POSITION_CLAIMS

    found = past.get(position) if position is not None else None
    if enough(found):
        return found
    found = past.get(None)
    return found if enough(found) else None


@dataclass(frozen=True)
class Priority:
    """Where a team stands in a league's waiver order, in a league without a budget."""

    # 1 claims first.
    position: int
    teams: int


@dataclass(frozen=True)
class Target:
    """A free agent to pick up, and who to drop for him, or to move to reserve."""

    player: PlayerOutlook
    # None when the team has room for him: an open roster spot, or one that `to_reserve` opens.
    drop: PlayerOutlook | None
    # The expected points the move adds to the best lineup over the weeks looked at.
    gain: float
    # The probability that the move adds points.
    chance: float
    weeks: tuple[WeekGain, ...]
    # How many times Sleeper's users added him in the trending window, if he is trending.
    adds: int | None
    # A suggested bid in the league's waiver budget. None when the league has no budget.
    bid: Bid | None
    reasons: tuple[str, ...]
    # What the move adds in the seasons after this one: his later value less the drop's.
    # Zero where later seasons are not counted.
    later: float = 0.0
    # Whether he is a stash: picked up for the seasons after this one, because he does not
    # clearly add points in it.
    stash: bool = False
    # How many moves above this one it is counted with, as made first. Zero for the first.
    made: int = 0
    # The league's claims this season he is compared with. None when too few went through.
    past: PastClaims | None = None
    # Where the team stands in the waiver order, in a league without a budget.
    priority: Priority | None = None
    # The players to move to an open reserve spot first, which makes the room for him. Empty when
    # somebody is dropped or a roster spot is open already.
    to_reserve: Spot = ()

    @property
    def cover(self) -> float:
        """What the move saves when a starter misses a later week, which `gain` counts."""
        return _clean(sum(week.counted_cover for week in self.weeks))

    @property
    def total(self) -> float:
        """What the move adds this season and after it."""
        return self.gain + self.later


@dataclass(frozen=True)
class Watched:
    """A free agent many Sleeper users are adding, whom the projections do not rate."""

    player: PlayerOutlook
    adds: int
    why: str


# What a team without players is told. Sleeper empties the roster of a team that is out of
# a league that drops one each week, and such a team can claim nobody.
NO_PLAYERS = (
    "This team has no players, so no pickup is suggested. In a league that drops a team "
    "each week, a team without players is out of it."
)
# What a team Sleeper has cut from a league that cuts a team each week is told.
CUT_WAIVERS = f"{CUT} No pickup is suggested."


@dataclass(frozen=True)
class WaiverAdvice:
    # The weeks the values cover, the first that counts first. Empty once the league's season is
    # over, or no week left counts for the team.
    weeks: tuple[int, ...]
    # The best first. Empty when there is no move worth making.
    targets: tuple[Target, ...]
    watched: tuple[Watched, ...]
    # How many players the team can add without dropping one or moving one to reserve.
    open_spots: int
    # What is left of the waiver budget. None when the league has no budget.
    budget_left: int | None
    # How many free agents were looked at.
    pool: int
    # Why no targets were looked for. None when they were.
    note: str | None = None
    # Whether the moves count the seasons after this one, as in a dynasty league.
    counts_later: bool = False
    # The most seasons after this one counted, where the owner set a cap.
    later_cap: int | None = None
    # Why the moves count only the seasons after this one, when they do: the league's season is
    # over, or no week left of it counts for the team.
    over: str | None = None
    # Whether that is so while the league's season goes on.
    in_season: bool = False
    # Whether there is no move then only because each player it would drop has started his game
    # this week.
    held: bool = False
    # Why the moves may have to wait, said above them.
    caution: str | None = None
    # That Sleeper locks the team's roster, or soon will, for a player on its reserve list. Said
    # above the moves, and in place of them where there are none.
    lock: str | None = None
    # Whether the moves count the roster spot each player the lock names takes once he comes off
    # reserve (`returns.off_reserve`).
    lock_counted: bool = False
    # In a league that cuts a team each week, the week its last two teams play, when the
    # week looked at is the league's last because of it: the bid then says so.
    last_two: int | None = None
    # What each week counts for, by week, in a league that cuts a team each week: the chance
    # that the team is still in then, from the week of the next cut, the first given, which
    # counts in full. A week it leaves out counts in full. None in any other league.
    weights: Mapping[int, float] | None = None
    # In such a league, the week whose matchups Sleeper did not give: the chance is not known
    # then, and each week after it counts in full. None otherwise.
    unread_week: int | None = None
    # The weeks left that count nothing for the team, which `weeks` leaves out, such as one of
    # its bye in the league's playoffs.
    idle: tuple[int, ...] = ()


def has_players(lineup: TeamLineup) -> bool:
    """Whether a team has anyone at all: a starter, or a player on any of its lists, as a
    league that cuts a team each week tells a team that is still in it."""
    return lineup_in_league(lineup)


def season_ended(over: str) -> WaiverAdvice:
    """What a team gets once nothing is left to count for it: no targets, and the reason."""
    return WaiverAdvice((), (), (), open_spots=0, budget_left=None, pool=0, note=over)


def without_players(weeks: Iterable[int], note: str = NO_PLAYERS) -> WaiverAdvice:
    """What a team with no players gets: no targets, and the reason, which `note` gives for a
    team Sleeper has cut from a league that cuts a team each week."""
    return WaiverAdvice(tuple(weeks), (), (), open_spots=0, budget_left=None, pool=0, note=note)


def horizon(
    schedule: Schedule, season: int, week: int, last_week: int = FINAL_WEEK
) -> tuple[int, ...]:
    """The weeks a pickup is valued over: from `week` to `last_week`, the league's last week
    as `lineup.playoffs.last_week` gives it: that of its playoffs, or week 17 where its
    settings do not say.

    Weeks without games in the schedule are left out. The first week is always kept.
    """
    weeks = range(week, max(week, last_week) + 1)
    return tuple(w for w in weeks if w == week or schedule.has_games(season, w))


def _dollars(budget_left: int, share: float) -> int:
    """A share of the budget left, to the nearest dollar, and at least one."""
    return max(1, math.floor(budget_left * share + 0.5))


def suggested_bid(
    gain: float,
    lineup_points: float,
    budget_left: int,
    *,
    rival: int | None = None,
    last_run: bool = False,
) -> Bid:
    """A bid for a pickup that adds `gain` points to a lineup worth `lineup_points`.

    A rule of thumb from the size of the gain, held to half of the budget left. `last_run`
    lifts that cap in the league's last week, since the budget is taken to start again each
    season, so what is left after that week is worth nothing. Sleeper neither resets a budget
    nor rolls it over between seasons on its own: the commissioner resets it. The owner said
    on 2026-12-21 that their dynasty league's resets each season. Every other league is taken
    to do the same, which has not been checked. The bid is never more than a dollar over
    `rival`, the most any other team that can bid has left, which no other team can match.
    Beyond that it knows nothing about how the league bids. A pickup that adds nothing this
    season, as a stash can, gets a dollar.
    """
    if budget_left <= 0:
        return Bid(0)
    most = 1.0 if last_run else MAX_BID_SHARE
    share = most
    if gain <= 0:
        share = 0.0
    elif lineup_points > 0:
        share = min(most, BID_FACTOR * gain / lineup_points)
    amount = _dollars(budget_left, share)
    half = _dollars(budget_left, MAX_BID_SHARE)
    if rival is not None and amount > rival:
        return Bid(rival + 1, rival, over_half=rival + 1 > half)
    return Bid(amount, over_half=amount > half)


def find_targets(  # noqa: PLR0913 - the optional arguments are named
    lineup: TeamLineup,
    free_agents: Iterable[str],
    weeks: Sequence[WeekOutlooks],
    now: datetime,
    *,
    open_spots: int = 0,
    reserve_spots: Sequence[Spot] = (),
    brief: Collection[str] = (),
    soon: Collection[str] | None = None,
    trending: Mapping[str, int] | None = None,
    budget_left: int | None = None,
    rival_budget: int | None = None,
    last_run: bool = False,
    later: Mapping[str, float] | None = None,
    later_cap: int | None = None,
    returns: Mapping[str, Return] | None = None,
    most: int = MAX_TARGETS,
    this_week: int | None = None,
    past: Mapping[str | None, PastClaims] | None = None,
    priority: Priority | None = None,
    weights: Mapping[int, float] | None = None,
    idle: Collection[int] = (),
    roster_limit: int | None = None,
) -> WaiverAdvice:
    """The free agents worth picking up for a team, best first, with a drop for each once the
    roster has no room: moves that fit on the roster together.

    `weeks` holds the outlooks for the week being looked at and then each later week to
    count, for the team's players and the free agents alike. `open_spots` is how many roster
    spots are open, and `reserve_spots` those a move to reserve opens once they are used, as
    `pool.reserve_spots` gives them. `brief` are the ids of the players among them whose status
    is gone before the first week that counts for a target who has played this week, as
    `tags.lapsed` finds them, and `soon` those whose status goes on the Wednesday after this week's
    games, which are the same unless given.
    `trending` gives Sleeper's add counts by player id. `rival_budget` is the most budget any
    other team that can bid has left, one with players and a manager, and `last_run` says
    whether the week looked at is the league's last, as `suggested_bid` takes them. `later`
    gives each player's value in the seasons after this one, by player id, where they count; a
    player it leaves out is worth nothing then.
    `later_cap` is the most seasons after this one those values count, where one is set.
    `returns` gives, for players on injured reserve, free agents and the team's own, when each
    may play again and the chance that he has by each week. One of the team's own on its reserve
    list joins its lineups from then on, and takes a roster spot once back: with `roster_limit`,
    the most players its starting slots and bench hold, the player worth least goes once more of
    them are back than it has open spots (`back_on_roster`). `most` is the most targets to find,
    at most `MAX_TARGETS`, for a caller that needs fewer. `this_week` is the week whose injury
    report is known, from which a starter's chance of missing a later game is counted: the first
    week given unless it says otherwise, as for a trade whose weeks start with the next one.
    `past` gives the league's claims this season that went through, by position and for every
    position under None, and `priority` where the team stands in a league's waiver order without
    a budget: each target carries what it is compared with. `weights` gives what each week
    counts for, by week, in a league that cuts a team each week: its gain and cover times the
    weight, their variance times its square. A week it leaves out, and every week without it,
    counts in full. `idle` names the weeks among `weeks` that count nothing for the team, as in
    a bye in the league's playoffs: at least one has to be left. `now` must carry a time zone.
    """
    if all(week.week in idle for week in weeks):
        raise ValueError("at least one week that counts is needed")
    if not has_players(lineup):
        return without_players(week.week for week in weeks)
    pool = list(free_agents)
    spots = (*[()] * open_spots, *reserve_spots)
    # Only those who may move matter: with none of them the search is the same as without `brief`.
    leaving = {player.player_id for spot in spots for player in spot}.intersection(brief)
    roster = _Roster(
        lineup,
        weeks,
        now,
        later,
        returns,
        this_week=this_week,
        weights=weights,
        brief=leaving,
        soon=leaving if soon is None else soon,
        idle=idle,
        limit=roster_limit,
    )
    trending = trending or {}
    budget = None if budget_left is None else _Budget(budget_left, rival_budget, last_run)
    targets = roster.targets(pool, spots, trending, budget, min(most, MAX_TARGETS))
    targets = tuple(
        replace(
            target,
            past=past_for(target.player.position, past or {}, budget=budget_left is not None),
            priority=priority if budget_left is None else None,
        )
        for target in targets
    )
    return WaiverAdvice(
        weeks=tuple(week.week for week in weeks if week.week not in idle),
        targets=targets,
        watched=roster.watched(pool, trending, {target.player.player_id for target in targets}),
        open_spots=open_spots,
        budget_left=budget_left,
        pool=len(pool),
        counts_later=later is not None,
        later_cap=later_cap if later is not None else None,
        weights=weights,
        idle=tuple(week.week for week in weeks if week.week in idle),
    )


def _total(starters: Iterable[Candidate | None]) -> float:
    return sum(candidate.expected for candidate in starters if candidate is not None)


def _clean(amount: float) -> float:
    return 0.0 if abs(amount) < _EPSILON else amount


def _gain(weeks: Iterable[WeekGain]) -> float:
    """What a move adds over the weeks, each week at its weight: to the best lineup, and when
    a starter misses."""
    return _clean(sum(week.counted_gain + week.counted_cover for week in weeks))


def _returning(week: WeekOutlooks, returns: Mapping[str, Return]) -> WeekOutlooks:
    """A week's outlooks with each player on injured reserve who may be back that week
    counted as available, at his projection times the chance that he is."""
    outlooks = dict(week.outlooks)
    for player_id, found in returns.items():
        outlook = outlooks.get(player_id)
        chance = found.chances.get(week.week, 0.0)
        if outlook is None or outlook.points is None or chance <= 0:
            continue
        outlooks[player_id] = replace(
            outlook,
            injury_status=None,
            points=outlook.points * chance,
            covering_points=outlook.covering_points * chance,
        )
    return WeekOutlooks(week.week, outlooks)


def counted_weeks(
    weeks: Sequence[WeekOutlooks], returns: Mapping[str, Return]
) -> tuple[WeekOutlooks, ...]:
    """The outlooks each week is counted with, the first being this week.

    A later week leaves out the injury statuses that only cover this week, and counts each
    player in `returns` who may be back by then at his projection times the chance that he is.
    """
    first, *later = weeks
    healed_weeks = (first, *(WeekOutlooks(week.week, healed(week.outlooks)) for week in later))
    return tuple(_returning(week, returns) for week in healed_weeks)


def _joined(
    lineup: TeamLineup, week: int, returns: Mapping[str, Return], moved: Collection[str]
) -> tuple[TeamLineup, dict[str, float]]:
    """A team in one week with those on its reserve list who may be back by then on its bench,
    and the chance that each player who takes a roster spot once back is back by then: those,
    and those of `moved` in `returns`."""
    reserve = {player.player_id for player in lineup.reserve}
    back = {
        player_id: chance
        for player_id, found in returns.items()
        if (chance := found.by(week)) > 0 and (player_id in moved or player_id in reserve)
    }
    joining = [
        player
        for player in lineup.reserve
        if player.player_id in back and player.player_id not in moved
    ]
    return (replace(lineup, bench=(*lineup.bench, *joining)) if joining else lineup), back


def holding(lineup: TeamLineup, moved: Collection[str] = ()) -> list[str]:
    """The ids of a team's players who hold a roster spot: its starters and its bench, but for
    those in `moved`."""
    return [
        player.player_id
        for player in (
            *(item.player for item in lineup.starters if item.player is not None),
            *lineup.bench,
        )
        if player.player_id not in moved
    ]


def least_worth(  # noqa: PLR0913 - the weeks' weights and the players moved are named
    lineup: TeamLineup,
    weeks: Sequence[WeekOutlooks],
    returns: Mapping[str, Return],
    now: datetime,
    *,
    weights: Sequence[float],
    later: Mapping[str, float],
    projected: Callable[[str], float | None],
    moved: Collection[str] = (),
) -> list[str]:
    """The ids of a team's players who hold a roster spot or take one once back, the one whose
    loss costs it least first, as a waiver target's drop is chosen: what the best lineup of each
    of `weeks` loses without him, at its weight in `weights`, with the players who may be back in
    it (`_joined`), and his value after this season in `later`. A player who may be back counts
    what he costs once he is: his loss in a week over his chance to be back by then, since the
    one worth least goes whether or not he has just come back. Among players who cost the same
    it goes by `projected`, their points over the weeks. A player it gives None for, one the tool
    cannot judge, is left out."""
    found = [_joined(lineup, week.week, returns, moved) for week in weeks]
    full = [
        _total(best_starters(team, week.outlooks, now))
        for (team, _), week in zip(found, weeks, strict=True)
    ]
    reserve = {player.player_id for player in lineup.reserve}
    coming = [player_id for player_id in returns if player_id in reserve or player_id in moved]
    ranked = []
    for player_id in (*holding(lineup, moved), *coming):
        if (points := projected(player_id)) is None:
            continue
        cost = 0.0
        for weight, total, (team, back), week in zip(weights, full, found, weeks, strict=True):
            chance = back.get(player_id, 0.0) if player_id in coming else 1.0
            if chance <= 0:
                continue
            without = _total(best_starters(_dropped(team, player_id), week.outlooks, now))
            cost += weight * (total - without) / chance
        ranked.append((_clean(cost) + later.get(player_id, 0.0), points, player_id))
    ranked.sort()
    return [player_id for _, _, player_id in ranked]


def _dropped(lineup: TeamLineup, player_id: str) -> TeamLineup:
    """The team without one of its starters or bench players."""
    return replace(
        lineup,
        starters=tuple(
            LineupSlot(item.slot, None)
            if item.player is not None and item.player.player_id == player_id
            else item
            for item in lineup.starters
        ),
        bench=tuple(player for player in lineup.bench if player.player_id != player_id),
    )


def back_on_roster(  # noqa: PLR0913 - the roster's limit and the players moved are named
    lineup: TeamLineup,
    outlooks: Mapping[str, PlayerOutlook],
    week: int,
    returns: Mapping[str, Return],
    *,
    limit: int | None,
    order: Callable[[], Sequence[str]],
    moved: Collection[str] = (),
) -> tuple[TeamLineup, dict[str, PlayerOutlook]]:
    """A team in one week with its players on injured reserve who may be back by then on its
    bench, and the roster spot each takes once he is.

    Those on its reserve list who may be back (`returns`) join the bench, at the outlook the
    week gives them, which counts his projection times the chance that he is back
    (`counted_weeks`). `moved` are the players who hold no roster spot that week: those a
    move sends to reserve, who take one once back where they are in `returns`, and a pickup who
    joins the roster only after it. Once more of these players are back than the roster of
    `limit` players has open spots, the player worth least goes to make room, the first that
    `order` gives, as `least_worth` ranks them, and then the next, one of those just back among
    them. He then counts, in this week, his points times the chance that he is still on the
    roster, or for one just back that he stays once back (`returns.kept`). A player `order`
    leaves out never goes. Without a `limit`, nobody goes.
    """
    found, back = _joined(lineup, week, returns, moved)
    outlooks = dict(outlooks)
    holders = holding(lineup, moved)
    if limit is None or len(back) <= max(limit - len(holders), 0):
        return found, outlooks
    for player_id, chance in kept(holders, back, limit, order()).items():
        outlook = outlooks.get(player_id)
        if chance >= 1.0 - _EPSILON or outlook is None or outlook.points is None:
            continue
        outlooks[player_id] = replace(
            outlook,
            points=outlook.points * chance,
            covering_points=outlook.covering_points * chance,
        )
    return found, outlooks


@dataclass(frozen=True)
class _Budget:
    """What a team's bids are worked out from, in a league with a waiver budget."""

    left: int
    # The most any other team that can bid has left. None when it is not known.
    rival: int | None
    # Whether the week looked at is the league's last.
    last_run: bool

    def bid(self, gain: float, lineup_points: float) -> Bid:
        """A bid from the whole budget left, whatever the moves above bid: not every claim
        wins, so the bids together can come to more than the budget."""
        return suggested_bid(
            gain, lineup_points, self.left, rival=self.rival, last_run=self.last_run
        )


@dataclass(frozen=True)
class _Move:
    add: str
    drop: str | None

    @classmethod
    def of(cls, target: Target) -> _Move:
        return cls(target.player.player_id, target.drop.player_id if target.drop else None)


def made_first(count: int) -> str:
    """What a move is counted with: the `count` moves above it, made first."""
    if count == 1:
        return "Counted with move 1 made first."
    if count == 2:  # noqa: PLR2004 - two moves are named, not a range
        return "Counted with moves 1 and 2 made first."
    return f"Counted with moves 1 to {count} made first."


def _order(target: Target) -> tuple[float, int, str]:
    """How targets are ranked: by what they add, then by Sleeper's trending adds."""
    return (-target.total, -(target.adds or 0), target.player.name)


def _changed(
    before: Sequence[Candidate | None], after: Sequence[Candidate | None]
) -> list[Candidate]:
    """The players in one lineup and not the other."""
    was = {candidate.player_id: candidate for candidate in before if candidate}
    now = {candidate.player_id: candidate for candidate in after if candidate}
    return [
        candidate
        for player_id, candidate in (was | now).items()
        if (player_id in was) != (player_id in now)
    ]


def _variance(players: Iterable[Candidate]) -> float:
    return sum((candidate.outlook.spread or 0.0) ** 2 for candidate in players)


def _covered(candidate: Candidate) -> bool:
    """Whether a player's chance of missing a game was measured."""
    return candidate.outlook.position in COVERED_POSITIONS


def _losses(found: Absences) -> tuple[dict[str, float], dict[tuple[str, str], float]]:
    """What the lineup loses without each starter, and what two players who miss together
    cost beyond what each costs alone: nothing for two whose absences do not meet."""
    full = _total(found.full)
    alone = {player_id: full - _total(without) for player_id, without in found.alone.items()}
    together = {
        pair: full - _total(without) - alone.get(pair[0], 0.0) - alone.get(pair[1], 0.0)
        for pair, without in found.pairs.items()
    }
    return alone, together


def _cover(
    chance: Callable[[str], float], before: Absences, after: Absences, most: float = 0.0
) -> tuple[float, float, tuple[float, ...]]:
    """What a move saves in a week when players miss the game, its variance, and for each
    absence whose cost it changes the chance that it happens and the move then adds points.

    `before` and `after` hold the best lineups before the move and after it, in full and
    without the players who could miss. Every player whose chance was measured misses,
    each on his own, at his `chance`, by player id. Where both rosters' open slots are
    nested, what the move saves is the difference between their expected losses with every
    number of absences at once counted (`best_starters_absent`). Where they are not, it is
    counted to the second order: the sum of what each starter costs alone times his
    chance, plus the sum of what each pair costs together beyond that times both chances,
    which leaves out three or more absences that meet. A player who does not start costs
    nothing alone, and a pair costs nothing extra when its absences do not meet. The
    variance and `misses` take each starter's absence alone either way: several together
    are rarer, and the move adds about what it adds for each. What the exact count saves
    beyond each absence alone has the variance of a saving that comes only now and then,
    which is at most `most` in any week, the points of the players the move adds and drops:
    at the most its mean times `most`, less its mean squared. So a pickup who adds points
    only when several starters miss at once is never taken for a sure gain.
    """
    losses = (_losses(before), _losses(after))
    gain = 0.0
    variance = 0.0
    misses = []
    absences: list[tuple[float, float, Starters, Starters, bool]] = []
    for player_id in losses[0][0].keys() | losses[1][0].keys():
        saved = losses[0][0].get(player_id, 0.0) - losses[1][0].get(player_id, 0.0)
        was = before.alone.get(player_id, before.full)
        now = after.alone.get(player_id, after.full)
        absences.append((chance(player_id), saved, was, now, True))
    # One roster's pairs are not counted beside the other's expected loss: a drop can leave
    # nested slots where they were not.
    pairs = (
        ()
        if before.shortfall is not None or after.shortfall is not None
        else (losses[0][1].keys() | losses[1][1].keys())
    )
    for pair in pairs:
        saved = losses[0][1].get(pair, 0.0) - losses[1][1].get(pair, 0.0)
        was = before.pairs.get(pair, before.full)
        now = after.pairs.get(pair, after.full)
        absences.append((chance(pair[0]) * chance(pair[1]), saved, was, now, False))
    changed = _variance(_changed(before.full, after.full))
    for happens, saved, was, now, alone in absences:
        gain += happens * saved
        # Whether the absence happens is a coin weighted by its chance, and when it does,
        # the players who fill in for one starter are as uncertain as their projections.
        # Those who fill in for two are left to the first: a pair can be on one side only.
        extra = max(_variance(_changed(was, now)) - changed, 0.0) if alone else 0.0
        variance += happens * (1.0 - happens) * saved**2 + happens * extra
        if alone and abs(saved) > _EPSILON:
            misses.append(happens * chance_to_outscore(saved, math.sqrt(extra), 0.0, 0.0))
    if before.shortfall is not None and after.shortfall is not None:
        beyond = before.shortfall - after.shortfall - gain
        variance += max(abs(beyond) * most - beyond**2, 0.0)
        gain += beyond
    return _clean(gain), variance, tuple(misses)


def _position_groups(starters: Iterable[LineupSlot]) -> dict[str, str]:
    """For each position a lineup's slots take, the group of positions it shares slots
    with, named by one of them.

    No player moves between slots of two groups, so each group's slots are filled apart
    from the others': a kicker's slot takes only kickers, and a flex links the positions it
    takes. A starter in a slot his position does not take links them too, since he may
    stay in it.
    """
    parent: dict[str, str] = {}

    def root(position: str) -> str:
        while parent.setdefault(position, position) != position:
            position = parent[position]
        return position

    for item in starters:
        taken = set(RosterSlots.eligible_positions(item.slot))
        if item.player is not None and item.player.position:
            taken.add(item.player.position)
        first, *rest = sorted(taken)
        for other in [first, *rest]:
            parent[root(other)] = root(first)
    return {position: root(position) for position in parent}


def _lineup_gain(weeks: Iterable[WeekGain]) -> float:
    """What a move adds to the best lineup over the weeks, in weeks everyone plays, each week
    at its weight."""
    return _clean(sum(week.counted_gain for week in weeks))


def _only_cover(weeks: Iterable[WeekGain]) -> bool:
    """Whether a move changes nothing but what the lineup loses when a starter misses: the
    pickup never starts and the drop costs nothing."""
    weeks = list(weeks)
    return any(week.misses for week in weeks) and all(
        week.slot is None and abs(week.gain) < _EPSILON for week in weeks
    )


def _any_miss(weeks: Iterable[WeekGain]) -> float:
    """The chance that the move adds points in some week through a starter who misses,
    each absence taken alone.

    A week that counts for nothing, as one no team left plays in a league that cuts a team
    each week, adds nothing whoever misses it, so its absences are left out. Any other week's
    weight leaves its chance as it is, as a weight shared by every week leaves the chance of
    any other move: what the move adds there still counts for something.
    """
    none = 1.0
    for week in weeks:
        if week.weight <= 0:
            continue
        for chance in week.misses:
            none *= 1.0 - chance
    return 1.0 - none


def _swapped(lineup: TeamLineup, move: _Move) -> TeamLineup:
    """The team with a free agent on its bench, and without the player dropped for him."""
    starters = tuple(
        LineupSlot(item.slot, None) if item.player and item.player.player_id == move.drop else item
        for item in lineup.starters
    )
    bench = [player for player in lineup.bench if player.player_id != move.drop]
    # The name is a placeholder: the player is described by his outlook.
    return replace(lineup, starters=starters, bench=(*bench, LineupPlayer(move.add, move.add)))


def _week_gain(  # noqa: PLR0913 - the week's weight is named
    week: int,
    slots: Sequence[LineupSlot],
    before: Sequence[Candidate | None],
    after: Sequence[Candidate | None],
    move: _Move,
    *,
    weight: float = 1.0,
) -> WeekGain:
    """What a move does in one week, from the best lineup before it and after it, in a week
    that counts for `weight`."""
    was = {candidate.player_id: candidate for candidate in before if candidate}
    now = {candidate.player_id: candidate for candidate in after if candidate}
    starting = [
        index
        for index, candidate in enumerate(after)
        if candidate and candidate.player_id == move.add
    ]
    index = starting[0] if starting else None
    leaver = None
    if index is not None:
        leavers = [candidate for player_id, candidate in was.items() if player_id not in now]
        # The dropped player first, then whoever was worth least.
        leavers.sort(key=lambda candidate: (candidate.player_id != move.drop, candidate.expected))
        leaver = leavers[0].outlook if leavers else None
    return WeekGain(
        week=week,
        gain=_clean(_total(after) - _total(before)),
        slot=slots[index].slot if index is not None else None,
        points=now[move.add].expected if index is not None else None,
        leaver=leaver,
        variance=_variance(_changed(before, after)),
        weight=weight,
    )


def _unchanged(week: int, weight: float) -> WeekGain:
    """A week a move changes nothing in, as this week for a claim that waits for the league's
    clear day."""
    return WeekGain(
        week=week, gain=0.0, slot=None, points=None, leaver=None, variance=0.0, weight=weight
    )


def lineups_without(
    lineup: TeamLineup,
    outlooks: Mapping[str, PlayerOutlook],
    now: datetime,
    ahead: int,
    *,
    pairs: bool = True,
) -> Absences:
    """A team's best lineup in a week `ahead` weeks after the one whose injury report is
    known, and, where its players have a chance of missing the game, what absences cost it,
    as the waiver targets count them: the best lineup without each starter alone, and the
    expected loss with every number of absences at once where the open slots are nested.
    Where they are not, the best lineups without two at once with `pairs` stand in for it.
    """
    if miss_chance(ahead) <= 0:
        return Absences(best_starters(lineup, outlooks, now), {}, {}, shortfall=0.0)

    def chance(candidate: Candidate) -> float:
        return miss_chance(ahead, candidate.outlook.position or "")

    return best_starters_absent(lineup, outlooks, now, _covered, pairs=pairs, chance=chance)


def _chances(ahead: int, *found: Absences) -> Callable[[str], float]:
    """Each player's chance of missing a game `ahead` weeks from this one, by player id, for
    the players in the lineups `found`, by their positions."""
    positions = {
        candidate.player_id: candidate.outlook.position
        for each in found
        for lineup in (each.full, *each.alone.values(), *each.pairs.values())
        for candidate in lineup
        if candidate
    }
    return lambda player_id: miss_chance(ahead, positions.get(player_id) or "")


def week_cover(ahead: int, before: Absences, after: Absences) -> tuple[float, float]:
    """What a change to a roster saves in a week `ahead` weeks from this one when players
    miss the game, and its variance, counted as a waiver move's is, from `lineups_without`
    before the change and after it. The players on one roster and not the other give the
    most it changes in any set of absences, a backup who would play only when several miss
    at once among them."""
    was, now = _on_roster(before), _on_roster(after)
    most = sum(
        points
        for player_id, points in (was | now).items()
        if (player_id in was) != (player_id in now)
    )
    saved, variance, _ = _cover(_chances(ahead, before, after), before, after, most)
    return saved, variance


def _on_roster(found: Absences) -> dict[str, float]:
    """The team's players `found` holds, and their expected points: every one who could
    start or come in, and at least those in its lineups."""
    in_lineups = {
        each.player_id: each.expected
        for lineup in (found.full, *found.alone.values(), *found.pairs.values())
        for each in lineup
        if each
    }
    return in_lineups | dict(found.players)


def expected_loss(ahead: int, found: Absences) -> float:
    """What a team's best lineup is expected to lose in a week `ahead` weeks from this one
    when players miss the game, each on his own at his chance, from `lineups_without`: what
    each starter costs alone, and what two cost together beyond that at both chances.
    Where the open slots are nested, it is the expected loss with every number of absences
    at once counted, worked out exactly."""
    if found.shortfall is not None:
        return found.shortfall
    chance = _chances(ahead, found)
    alone, together = _losses(found)
    return sum(chance(player_id) * loss for player_id, loss in alone.items()) + sum(
        chance(first) * chance(second) * extra for (first, second), extra in together.items()
    )


@dataclass(frozen=True)
class _Search:
    """What the search for each move looks at."""

    # The free agents who could be among the best targets, and the stashes among them.
    looked_at: tuple[str, ...]
    stashes: frozenset[str]
    trending: Mapping[str, int]


class _Roster:
    """One team over the weeks looked at, and what each possible move does to its lineups."""

    def __init__(  # noqa: PLR0913 - the week the injury report covers is named
        self,
        lineup: TeamLineup,
        weeks: Sequence[WeekOutlooks],
        now: datetime,
        later_values: Mapping[str, float] | None,
        returns: Mapping[str, Return] | None = None,
        *,
        this_week: int | None = None,
        weights: Mapping[int, float] | None = None,
        brief: Collection[str] = (),
        soon: Collection[str] = (),
        idle: Collection[int] = (),
        limit: int | None = None,
    ) -> None:
        self.lineup = lineup
        # The most players the roster holds, its starting slots and bench together, for the roster
        # spot a player on injured reserve takes once he is back. None where it is not known.
        self.limit = limit
        # The players the moves made on this roster send to reserve, who hold no roster spot.
        self.moved: frozenset[str] = frozenset()
        # Each player's points over the weeks, where he is projected (`_worth_now`), by player
        # id, and the order in which a team's players go to make room for a player back from
        # injured reserve, by who holds a roster spot and who has moved to reserve.
        self._worths: dict[str, float | None] = {}
        self._orders: dict[tuple[tuple[str, ...], frozenset[str]], list[str]] = {}
        self.now = now
        # What each week counts for, by week: in full where none is given.
        self.weights = weights or {}
        # The week whose injury report is known: the chance of missing a game counts from
        # the week after it.
        self.this_week = weeks[0].week if this_week is None else this_week
        # Whether the seasons after this one count, as in a dynasty league.
        self.counts_later = later_values is not None
        # Each player's value in the seasons after this one, where they count. A player
        # left out has no later value counted: he has no age, or no curve covers him.
        self.later = later_values or {}
        # How each player on injured reserve is shown, before his weeks are counted at the
        # chance he is back.
        self.listed = weeks[0].outlooks
        # The players whose status lets them on reserve only until a pickup who has played this
        # week counts, and, where there are any, those who have played, for whom such a spot makes
        # no room. `soon` are the players whose status lets them there for this week alone.
        self.brief, self.soon = frozenset(brief), frozenset(soon)
        # The players whose games this week have kicked off. A pickup among them is on waivers
        # until the league's clear day, after this week, so his claim and its drop are made then.
        self.started = frozenset(
            player_id
            for player_id, outlook in self.listed.items()
            if classify(outlook, now) is Status.STARTED
        )
        self.played = self.started if self.brief else frozenset()
        # The players on injured reserve, free agents and the team's own, with a chance to come
        # back in the weeks that count.
        self.returns = {
            player_id: found
            for player_id, found in (returns or {}).items()
            if any(found.chances.get(week.week, 0.0) > 0 for week in weeks if week.week not in idle)
        }
        # The first week given is the one whose injury report is known and whose games may have
        # started. The weeks after it are read without the statuses that cover it alone, whether
        # or not it counts itself.
        first, *rest = counted_weeks(weeks, self.returns)
        self.first = first
        self.weeks = tuple(week for week in (first, *rest) if week.week not in idle)
        # Each week's weight, in the order of `weeks`.
        self.counted = [self.weights.get(week.week, 1.0) for week in self.weeks]
        # The players picked up by the moves made on this roster, who are never dropped.
        self.added: frozenset[str] = frozenset()
        # Where the first week given counts, its place in `weeks`. The team there is
        # `current`, which a claim for the league's clear day leaves as it is.
        self.now_index = 0 if self.weeks and self.weeks[0].week == first.week else None
        self._rebase(lineup, lineup)

    def _rebase(self, lineup: TeamLineup, current: TeamLineup) -> None:
        self.lineup = lineup
        # The team this week: without the pickups and drops of claims that wait for the league's
        # clear day.
        self.current = current
        # The groups of positions whose slots are filled apart from the others'.
        self.groups = _position_groups(lineup.starters)
        # The best lineup each week with the roster as it is, and in the weeks after this
        # one the best lineups without each starter who could miss, and without two whose
        # absences meet.
        self.absent = [
            self._lineups(index, current if index == self.now_index else lineup)
            for index in range(len(self.weeks))
        ]
        # Whether every week's expected loss to absences is worked out exactly.
        self.exact = all(found.shortfall is not None for found in self.absent)
        self.base = [found.full for found in self.absent]
        # What the lineups are expected to score, each week at its weight, as the bid sets a
        # move's gain against them: so a weight shared by every week leaves the bid as it is.
        self.points = sum(
            weight * _total(starters)
            for weight, starters in zip(self.counted, self.base, strict=True)
        )
        # What the lineup loses without each of them, and what two who miss together cost
        # beyond that.
        found = [_losses(absent) for absent in self.absent]
        self.losses = [alone for alone, _ in found]
        self.together = [together for _, together in found]

    def _most_cover(self, player_id: str, weeks: Sequence[WeekGain]) -> float:
        """The most a free agent picked up with nobody dropped can add as cover, from what
        he adds to each week's best lineup, `weeks`.

        In a week a starter misses, the move adds at most the free agent's own points to the
        lineup without that starter, and it already adds his gain to the full lineup, so it
        saves at most his points less that gain. It saves no more than the lineup loses
        without the starter either. When the free agent starts at a position whose chance of
        missing a game is counted, his own chance of missing takes his gain away. He saves
        nothing on a starter whose slots no player of his position can reach
        (`_position_groups`). So this, with `_most_together`, is never less than what `swap`
        counts, and it costs no lineups to work out. Each week's bound counts times the week's
        weight, as what `swap` counts there does, so the bound still holds.
        """
        most = 0.0
        for index, (points, week) in enumerate(zip(self._points(player_id), weeks, strict=True)):
            room = max(points - week.gain, 0.0)
            missed = week.gain if week.slot is not None else 0.0
            own = self._chance_of(index, player_id)
            linked = [
                (starter, loss)
                for starter, loss in self.losses[index].items()
                if self._linked(index, player_id, starter)
            ]
            shortfall = self.absent[index].shortfall
            if shortfall is not None:
                # When he plays, he saves at most his room and at most what the lineup loses,
                # and nothing unless a starter he can reach misses.
                none_out = math.prod(1.0 - self._chance_of(index, starter) for starter, _ in linked)
                saved = (1.0 - own) * min(room * (1.0 - none_out), shortfall)
            else:
                saved = sum(
                    self._chance_of(index, starter) * min(room, loss) for starter, loss in linked
                )
            most += week.weight * (saved - own * missed)
        return most + self._most_together(player_id, weeks)

    def _most_together(self, player_id: str, weeks: Sequence[WeekGain]) -> float:
        """The most a free agent picked up with nobody dropped can save on two players who
        miss the same week, beyond what he saves on each alone, from what he adds to each
        week's best lineup, `weeks`.

        Two players who miss together never cost less than nothing beyond what each costs
        alone, and with him on the roster they cost at least what they did without him less
        his points over his gain: whatever he adds to the lineup without both, he adds
        at least his gain to the lineup without either. A pair whose absences meet only once
        he is on the roster costs more with him, not less, and he saves nothing on a pair
        whose slots no player of his position can reach. Each week's bound counts times the
        week's weight.
        """
        most = 0.0
        for index, (points, week) in enumerate(zip(self._points(player_id), weeks, strict=True)):
            room = max(points - week.gain, 0.0)
            most += week.weight * sum(
                self._chance_of(index, first) * self._chance_of(index, second) * min(room, extra)
                for (first, second), extra in self.together[index].items()
                if extra > 0 and self._linked(index, player_id, first)
            )
        return most

    def _linked(self, index: int, player_id: str, other: str) -> bool:
        """Whether two players' positions share slots in the lineup, as the week at `index`
        lists them, so that one can change where the other plays."""
        groups = [
            self.groups.get(outlook.position or "") if outlook else None
            for outlook in (self._outlook_in(index, player_id), self._outlook_in(index, other))
        ]
        return groups[0] is not None and groups[0] == groups[1]

    def _outlook_in(self, index: int, player_id: str) -> PlayerOutlook | None:
        return self.weeks[index].outlooks.get(player_id) or self.listed.get(player_id)

    def _chance_of(self, index: int, player_id: str) -> float:
        """The chance a player misses the game of the week at `index`, by his position."""
        outlook = self._outlook_in(index, player_id)
        position = outlook.position if outlook else None
        return miss_chance(self.weeks[index].week - self.this_week, position or "")

    def _lineups(
        self,
        index: int,
        lineup: TeamLineup,
        *,
        cover: bool = True,
        pairs: bool = True,
        moved: Collection[str] = (),
    ) -> Absences:
        """The best lineup in the week at `index`, and, where its players have a chance of
        missing the game and `cover` is asked for, the best lineups without them: each
        starter alone, and with `pairs` two at once. The players on injured reserve who may
        be back that week are in it, with the roster spot each takes (`back_on_roster`):
        those on the reserve list, and those the moves made, and `moved`, send there."""
        week = self.weeks[index]
        ahead = week.week - self.this_week if cover else 0
        leaving = frozenset(self.moved | set(moved))
        team, outlooks = back_on_roster(
            lineup,
            week.outlooks,
            week.week,
            self.returns,
            limit=self.limit,
            order=partial(self._least_worth, lineup, leaving),
            moved=leaving,
        )
        return lineups_without(team, outlooks, self.now, ahead, pairs=pairs)

    def _least_worth(self, lineup: TeamLineup, moved: frozenset[str]) -> list[str]:
        """The team's players who hold a roster spot, the one whose loss costs least first,
        for who goes to make room for a player back from injured reserve (`least_worth`)."""
        key = (tuple(holding(lineup)), moved)
        if key not in self._orders:
            self._orders[key] = least_worth(
                lineup,
                self.weeks,
                self.returns,
                self.now,
                weights=self.counted,
                later=self.later,
                projected=self._worth_now,
                moved=moved,
            )
        return self._orders[key]

    def _worth_now(self, player_id: str) -> float | None:
        """A player's points over the weeks, each week at its weight, among players whose loss
        costs the same, for who goes first to make room for a player back from injured reserve.
        None for one with no projection in any week, who never goes."""
        if player_id not in self._worths:
            self._worths[player_id] = (
                sum(
                    weight * points
                    for weight, points in zip(self.counted, self._points(player_id), strict=True)
                )
                if self._projected(player_id)
                else None
            )
        return self._worths[player_id]

    def made(self, move: _Move, to_reserve: Spot = ()) -> _Roster:
        """The roster once a move is made: the pickup on the bench, the drop gone, and
        `to_reserve` on reserve. A claim for the league's clear day changes the team only from
        next week on."""
        after = copy.copy(self)
        after.added = self.added | {move.add}
        after.moved = self.moved | {player.player_id for player in to_reserve}
        current = self.current if self.waits(move.add) else _swapped(self.current, move)
        after._rebase(_swapped(self.lineup, move), current)
        return after

    def waits(self, player_id: str) -> bool:
        """Whether a pickup's claim waits for the league's clear day, after this week: his own
        game this week has kicked off, so he is on waivers until then, and his drop is made then
        too."""
        return player_id in self.started

    def swap(
        self,
        add: str,
        drop: str | None,
        *,
        cover: bool = True,
        pairs: bool = True,
        moved: Spot = (),
    ) -> tuple[WeekGain, ...]:
        """What picking up `add`, and dropping `drop` for him, or moving `moved` to reserve
        for him, does to each week's lineup.

        A pickup whose claim waits for the league's clear day (`waits`) changes nothing this
        week, and nor does his drop, who is on the team until then.

        Without `cover`, what the move saves when a starter misses is left out, which saves
        working out the lineups without each starter. Without `pairs`, only what it saves on
        each starter alone is counted, which saves working out the lineups without two.
        """
        move = _Move(add, drop)
        lineup = _swapped(self.lineup, move)
        leaving = {player.player_id for player in moved}
        waits = self.waits(add)
        found = []
        for index, (week, before) in enumerate(zip(self.weeks, self.base, strict=True)):
            if index == self.now_index and waits:
                found.append(_unchanged(week.week, self.counted[index]))
                continue
            team = _swapped(self.current, move) if index == self.now_index else lineup
            absent = self._lineups(index, team, cover=cover, pairs=pairs, moved=leaving)
            gained = _week_gain(
                week.week, lineup.starters, before, absent.full, move, weight=self.counted[index]
            )
            if not cover:
                found.append(gained)
                continue
            was = self.absent[index] if pairs else replace(self.absent[index], pairs={})
            # The most the move changes in any set of absences: the points of the players it
            # adds and drops.
            most = sum(self._points(player)[index] for player in (add, drop) if player)
            saved, variance, misses = _cover(partial(self._chance_of, index), was, absent, most)
            found.append(
                replace(gained, cover=saved, variance=gained.variance + variance, misses=misses)
            )
        return tuple(found)

    def _outlook(self, player_id: str) -> PlayerOutlook | None:
        return self.first.outlooks.get(player_id)

    def _needing_spots(self, to_reserve: Spot) -> list[str]:
        """The names of the team's players on its reserve list who may be back from injured
        reserve in these weeks and would then need a roster spot, once a pickup with nobody
        dropped has taken the room, `to_reserve` making it. Those a move sends to reserve need one
        too, but their move says so already (`reserve_reasons`). Empty where the roster then has a
        spot for each of them, or its limit is not known."""
        if self.limit is None:
            return []
        moved = self.moved | {player.player_id for player in to_reserve}
        listed = [player for player in self.lineup.reserve if player.player_id in self.returns]
        # Each player who takes a spot once back, wherever a move sent him from, as
        # `back_on_roster` counts them.
        waiting = {player.player_id for player in listed} | moved.intersection(self.returns)
        held = sum(item.player is not None for item in self.lineup.starters) + len(
            self.lineup.bench
        )
        spare = self.limit - (held + 1 - len(moved))
        if len(waiting) <= spare:
            return []
        return [player.name for player in listed if player.player_id not in moved]

    def _out(self, player_id: str) -> bool:
        """Whether a player is ruled out by injury, with no chance to come back in these
        weeks that is counted."""
        outlook = self.listed.get(player_id)
        return outlook is not None and is_ruled_out(outlook) and player_id not in self.returns

    def _rated(self, player_id: str) -> PlayerOutlook:
        """A player's outlook for the first week he is projected, which says what it rests on.

        His outlook for a week he is on a bye has no projection and no games behind it.
        """
        outlooks = [week.outlooks[player_id] for week in self.weeks if player_id in week.outlooks]
        return next((outlook for outlook in outlooks if outlook.points is not None), outlooks[0])

    def _points(self, player_id: str) -> tuple[float, ...]:
        """The points a player is expected to score each week, if he can be started."""
        points = []
        for week in self.weeks:
            outlook = week.outlooks.get(player_id)
            startable = outlook is not None and classify(outlook, self.now) is Status.AVAILABLE
            points.append((outlook.points or 0.0) if outlook and startable else 0.0)
        return tuple(points)

    def _projected(self, player_id: str) -> bool:
        """Whether a player has a projection in any of the weeks."""
        outlooks = (week.outlooks.get(player_id) for week in self.weeks)
        return any(outlook is not None and outlook.points is not None for outlook in outlooks)

    def _shortlist(self, pool: Iterable[str]) -> list[str]:
        """The free agents who could be among the best targets.

        A free agent is left out when enough others at his position are projected for at
        least as many points in every week, and are worth at least as much after this
        season, because each of them adds at least as much to any lineup. One who has played
        this week does not count against one who has not where a spot is gone by the time he
        can be claimed (`brief`), as he may need a drop where the other needs none. Nor does one
        yet to play count against one who has played: that claim waits for the league's clear
        day, so a player who has played can be its drop, and the drop plays this week. Players
        ruled out by injury are left out, as when they return is unknown, except those on
        injured reserve with a chance to come back in these weeks.
        """
        by_position: dict[str | None, list[tuple[tuple[float, ...], str]]] = defaultdict(list)
        for player_id in pool:
            outlook = self._outlook(player_id)
            if outlook is None or self._out(player_id):
                continue
            points = self._points(player_id)
            if any(points):
                by_position[outlook.position].append((points, player_id))
        shortlist = []
        for group in by_position.values():
            group.sort(key=lambda item: (-sum(item[0]), item[1]))
            kept: list[tuple[tuple[float, ...], float, bool, bool]] = []
            for points, player_id in group:
                later = self.later.get(player_id, 0.0)
                played, waits = player_id in self.played, self.waits(player_id)
                better = sum(
                    later_then >= later
                    and (played or not played_then)
                    and (waits_then or not waits)
                    and all(theirs >= his for theirs, his in zip(other, points, strict=True))
                    for other, later_then, played_then, waits_then in kept
                )
                if better < MAX_TARGETS:
                    kept.append((points, later, played, waits))
                    shortlist.append(player_id)
        return shortlist

    def _stashes(self, pool: Iterable[str]) -> list[str]:
        """The free agents worth looking at as a stash, the most valuable later first.

        Each is worth at least `STASH_MARGIN` points after this season. A player ruled out
        by injury can be one: what he is worth after this season does not wait on his
        return.
        """
        found = []
        for player_id in pool:
            outlook = self._outlook(player_id)
            worth = self.later.get(player_id, 0.0)
            if outlook is None:
                continue
            if worth >= STASH_MARGIN:
                found.append((worth, player_id))
        found.sort(key=lambda item: (-item[0], item[1]))
        return [player_id for _, player_id in found[: 2 * MAX_TARGETS]]

    def _droppable(self, *, later: bool = False) -> list[Candidate]:
        """The players who may be dropped, the one projected for the fewest points first, each
        week's points at its weight.

        A player picked up by a move above is not one of them, and nor is one whose game this
        week has kicked off, as he is locked, unless the drop is `later`, for a claim that waits
        for the league's clear day, when nobody is. One ruled out by injury never is.
        """
        allowed = {Status.AVAILABLE, Status.BYE}
        if later:
            allowed.add(Status.STARTED)
        members = [item.player for item in self.lineup.starters if item.player is not None]
        members += self.lineup.bench
        valued = []
        for member in members:
            if member.player_id in self.added:
                continue
            outlook = self._outlook(member.player_id)
            if outlook is None or not self._projected(member.player_id):
                continue
            status = classify(outlook, self.now)
            if status in allowed and not (status is Status.STARTED and is_ruled_out(outlook)):
                points = self._points(member.player_id)
                weighted = sum(
                    weight * each for weight, each in zip(self.counted, points, strict=True)
                )
                valued.append((weighted, Candidate(outlook, status)))
        valued.sort(key=lambda item: (item[0], item[1].name, item[1].player_id))
        return [candidate for _, candidate in valued]

    def targets(
        self,
        pool: Iterable[str],
        spots: Sequence[Spot],
        trending: Mapping[str, int],
        budget: _Budget | None,
        most: int = MAX_TARGETS,
    ) -> tuple[Target, ...]:
        """Up to `most` moves that fit on the roster together, best first.

        The first is the move that adds most to the roster as it is. Each after it is the
        move that adds most to the roster with the moves above it made. Each takes the next of
        `spots`, and drops somebody once they are used, or where the next is no room for its
        target. Its bid comes from the whole budget, as the first move's does. The first
        `LEADING_SET` are a set that adds clearly more together, where one does
        (`_leading_set`).
        """
        pool = list(pool)
        shortlist = self._shortlist(pool)
        stashes = self._stashes(pool)
        search = _Search(
            looked_at=(
                *shortlist,
                *(player_id for player_id in stashes if player_id not in shortlist),
            ),
            stashes=frozenset(stashes),
            trending=trending,
        )
        roster = self
        found: list[Target] = []
        if most > 1:
            size = min(LEADING_SET, most)
            found, roster = self._leading_set(search, spots, budget, size)
            if len(found) < size:
                return tuple(found)
        while len(found) < most:
            target = roster.best(search, _unused(spots, found), budget)
            if target is None:
                break
            if found:
                made = len(found)
                target = replace(target, made=made, reasons=(made_first(made), *target.reasons))
            found.append(target)
            roster = roster.made(_Move.of(target), target.to_reserve)
        return tuple(found)

    def _leading_set(
        self, search: _Search, spots: Sequence[Spot], budget: _Budget | None, size: int
    ) -> tuple[list[Target], _Roster]:
        """The first `size` moves, and the roster with them made.

        They are the moves found one at a time, each the move that adds most with the ones
        above it made, unless another set adds clearly more together: more, by a margin
        outside the coin-flip range given the spread of every move in both. The sets looked
        at take, in each place but the last, one of the `LEADING_FIRSTS` moves that add most
        with the ones above it made, and in the last place the move that adds most. Fewer
        come back when fewer are worth listing.
        """
        # Each set as it grows, the moves found one at a time first, with the roster once its
        # moves are made and whether a move was found in every place so far.
        sets: list[tuple[tuple[Target, ...], _Roster, bool]] = [((), self, True)]
        for place in range(size):
            width = LEADING_FIRSTS if place < size - 1 else 1
            grown = []
            for moves, roster, going in sets:
                left = _unused(spots, moves)
                found = roster.leading(search, left, budget, width) if going else []
                if not found:
                    grown.append((moves, roster, False))
                for each in found:
                    move = each
                    if moves:
                        reasons = (made_first(len(moves)), *each.reasons)
                        move = replace(each, made=len(moves), reasons=reasons)
                    grown.append(
                        ((*moves, move), roster.made(_Move.of(move), move.to_reserve), True)
                    )
            sets = grown
        one_at_a_time = sets[0][0]
        chosen = sets[0]
        for option in sets[1:]:
            if _together(option[0]) > _together(chosen[0]) and _clearly_more(
                option[0], one_at_a_time
            ):
                chosen = option
        moves, roster, _ = chosen
        if moves is not one_at_a_time:
            moves = _with_reason(moves, one_at_a_time)
        return list(moves), roster

    def best(self, search: _Search, spots: Sequence[Spot], budget: _Budget | None) -> Target | None:
        """The move that adds most to the roster as it is, or None when no move is worth
        listing. A free agent picked up by a move made on it is not looked at again."""
        found = self.leading(search, spots, budget, 1)
        return found[0] if found else None

    def leading(
        self, search: _Search, spots: Sequence[Spot], budget: _Budget | None, count: int
    ) -> list[Target]:
        """The `count` moves that add most to the roster as it is, each picking up someone
        else, best first: fewer when fewer are worth listing. Each takes the first of the
        `spots` left, and drops somebody where there is none, or where it is no room for him.
        """
        # What each free agent adds if nobody has to be dropped: the most he can add, this
        # season and, with his later value, after it. His worth as cover is at first only
        # bounded, and worked out for those who could beat the move found.
        spot = spots[0] if spots else None
        # The room for one who has played this week. The spots that are none for him come last
        # (`pool.reserve_spots`), so where the first is one of them there is no other.
        after_playing = None if spot is not None and self._is_brief(spot) else spot

        def room_for(player_id: str) -> Spot | None:
            return after_playing if player_id in self.played else spot

        alone = [
            (self.swap(player_id, None, cover=False, moved=room_for(player_id) or ()), player_id)
            for player_id in search.looked_at
            if player_id not in self.added
        ]
        promising = sorted(
            (
                (bound + self.later.get(player_id, 0.0), player_id)
                for weeks, player_id in alone
                if (bound := _gain(weeks) + self._most_cover(player_id, weeks)) > 0
                or player_id in search.stashes
            ),
            key=lambda item: (-item[0], item[1]),
        )
        # Who can be dropped now, and for a claim that waits for the league's clear day, when
        # nobody is locked. Each is worked out only where a move needs it.
        droppable: dict[bool, list[Candidate]] = {}
        found: list[Target] = []
        for ceiling, player_id in promising:
            floor = -math.inf if len(found) < count else found[-1].total
            if ceiling < floor:
                break  # nobody further down the list can add as much as the moves found
            room = room_for(player_id)
            each = self.swap(player_id, None, pairs=False, moved=room or ())
            reach = _gain(each) + self._most_together(player_id, each)
            if reach + self.later.get(player_id, 0.0) < floor:
                continue
            # Where every week's expected loss is worked out exactly, no pairs are counted,
            # so the move is what it was without them.
            weeks = each if self.exact else self.swap(player_id, None, moved=room or ())
            if _gain(weeks) + self.later.get(player_id, 0.0) < floor:
                continue
            drops = None
            if room is None:
                later = self.waits(player_id)
                if later not in droppable:
                    droppable[later] = self._droppable(later=later)
                drops = droppable[later]
            target = self._target(
                player_id,
                weeks,
                drops,
                search.trending,
                budget,
                floor=floor,
                to_reserve=room or (),
            )
            if target is not None:
                found = sorted([*found, target], key=_order)[:count]
        return found

    def _is_brief(self, spot: Spot) -> bool:
        """Whether a roster spot is gone by the time a pickup who has played this week counts."""
        return any(player.player_id in self.brief for player in spot)

    def _judge(
        self, player_id: str, drop: Candidate | None, weeks: tuple[WeekGain, ...]
    ) -> _Judged:
        """What a move adds, and whether it is worth listing."""
        gain = _gain(weeks)
        if _only_cover(weeks):
            # He never starts and the lineup never changes, so the move adds points only in
            # a week a starter misses and he does better than whoever would fill in now.
            chance = _any_miss(weeks)
        else:
            spread = math.sqrt(sum(week.counted_variance for week in weeks))
            chance = chance_to_outscore(gain, spread, 0.0, 0.0)
        later = self.later.get(player_id, 0.0) - (
            self.later.get(drop.player_id, 0.0) if drop else 0.0
        )
        clear = gain > 0 and not is_coin_flip(chance)
        stash = not clear and self.counts_later and later > 0 and gain + later >= STASH_MARGIN
        listed = (clear and gain + later > 0) or stash
        return _Judged(drop, weeks, gain, chance, later, stash, listed)

    def _best_drop(
        self,
        player_id: str,
        ceiling: float,
        droppable: Sequence[Candidate],
        floor: float = -math.inf,
    ) -> tuple[_Judged | None, bool]:
        """The move with the drop for a target that is worth listing and adds most, and
        whether a drop that costs less had to be passed over because its move was not.

        Among the moves worth listing, it drops the player whose loss costs least this
        season and after it together. `ceiling` is what the target adds with nobody dropped.
        A drop is not tried when, even if he cost nothing this season, the move could not
        reach `floor`, what a move already found adds, or beat the best drop tried: such a
        drop could change neither the moves listed nor whether one was passed over.
        """
        best: _Judged | None = None
        cheapest = -math.inf
        his = self.later.get(player_id, 0.0)
        for candidate in droppable:
            reach = ceiling + his - self.later.get(candidate.player_id, 0.0)
            if reach < floor or (best is not None and reach <= best.total):
                continue
            weeks = self.swap(player_id, candidate.player_id)
            judged = self._judge(player_id, candidate, weeks)
            kept = judged.gain - self.later.get(candidate.player_id, 0.0)
            cheapest = max(cheapest, kept)
            if judged.listed and (best is None or judged.total > best.total):
                best = judged
                if kept >= ceiling:
                    break  # dropping him costs nothing, and the rest are projected for more
        passed_over = best is not None and cheapest > best.gain - self._later_of(best.drop)
        return best, passed_over

    def _later_of(self, drop: Candidate | None) -> float:
        return self.later.get(drop.player_id, 0.0) if drop else 0.0

    def _target(  # noqa: PLR0913 - the floor is named
        self,
        player_id: str,
        alone: tuple[WeekGain, ...],
        droppable: Sequence[Candidate] | None,
        trending: Mapping[str, int],
        budget: _Budget | None,
        *,
        floor: float = -math.inf,
        to_reserve: Spot = (),
    ) -> Target | None:
        """The move for a free agent, and why. None when no move for him is worth listing.
        Where a drop is needed, a drop that cannot reach `floor` is not tried. Where none is,
        `to_reserve` are the players who have to move to reserve to make the room."""
        outlook = self.listed[player_id]
        passed_over = False
        if droppable is None:
            judged: _Judged | None = self._judge(player_id, None, alone)
        else:
            judged, passed_over = self._best_drop(player_id, _gain(alone), droppable, floor)
        if judged is None or not judged.listed:
            return None  # no move for him is worth listing
        drop, weeks, gain, later, stash = (
            judged.drop,
            judged.weeks,
            judged.gain,
            judged.later,
            judged.stash,
        )
        adds = trending.get(player_id)
        reasons = _reasons(
            self._rated(player_id),
            drop,
            weeks,
            # What the drop costs the lineup in weeks everyone plays. His worth as cover has
            # a reason of its own.
            _lineup_gain(alone) - _lineup_gain(weeks),
            _DropNote(
                counts_later=self.counts_later,
                passed_over=passed_over,
                to_reserve=to_reserve,
                brief=self.soon,
                back=self.returns,
                waiting=self._needing_spots(to_reserve) if drop is None else (),
            ),
        )
        # What absent teammates leave him is counted in the first week given alone.
        if self.first.week == self.weeks[0].week and (covering := outlook.covering_reason()):
            reasons.append(f"Week {self.first.week}: {covering}")
        cover = sum(week.counted_cover for week in weeks)
        if abs(cover) >= SHOWN_COVER:
            reasons.append(self._cover_reason(cover, outlook.position))
        if _only_cover(weeks):
            reasons.append(
                "He would only sit, so the move adds points only in a week a starter misses "
                f"and he fills in: {percent(judged.chance)} over these weeks."
            )
        if self.counts_later:
            reasons.append(self._later_reason(player_id, drop, later))
        reasons += self._injury_reasons(player_id)
        if stash:
            reasons.append(
                f"A stash for later seasons: he does not clearly add points this season, but "
                f"the move adds {gain + later:+.1f} this season and after it together, at "
                f"least the {STASH_MARGIN:.0f} a stash needs."
            )
        if self.waits(player_id):
            reasons.append(_claim_reason(drop))
        if adds is not None:
            reasons.append(
                f"Trending on Sleeper: added {adds:,} times in the last {TRENDING_HOURS} hours."
            )
        return Target(
            player=outlook,
            drop=drop.outlook if drop else None,
            gain=gain,
            chance=judged.chance,
            weeks=weeks,
            adds=adds,
            bid=None if budget is None else budget.bid(gain, self.points),
            reasons=tuple(reasons),
            later=later,
            stash=stash,
            to_reserve=to_reserve,
        )

    def _cover_reason(self, cover: float, position: str | None) -> str:
        """What a move changes in what the bench saves when a starter misses a game, with
        the chance at the pickup's `position` when he is a kicker."""
        more = "more" if cover > 0 else "less"
        weeks = [week.week for week in self.weeks]
        label = chances_label(self.this_week, weeks, "K" if position == "K" else None)
        # In a league that cuts a team each week, a later week's cover counts at its weight.
        still = " Each week counts at the chance your team is still in then."
        weighted = still if any(weight < 1 for weight in self.counted) else ""
        return (
            f"Cover for injuries ({cover:+.1f}): with this move your bench saves "
            f"{abs(cover):.1f} points {more} over these weeks when a starter misses a game "
            f"after this week, at the chance that one does: {label}.{weighted} The total "
            "counts it."
        )

    def _injury_reasons(self, player_id: str) -> list[str]:
        """When a target ruled out by injury may be back, and what that does to his points."""
        outlook = self.listed[player_id]
        found = self.returns.get(player_id)
        if found is not None:
            last = self.weeks[-1].week
            return [
                f"On injured reserve since week {found.placed}, so week {found.earliest} is "
                "the earliest he can play. Each week counts his projection times the chance "
                "that he is back by then, from how often players on injured reserve have come "
                f"back: {found.by(last):.0%} by week {last}."
            ]
        if not is_ruled_out(outlook):
            return []
        if (outlook.injury_status or "").casefold() in SHORT_TERM:
            return [f"Listed {outlook.injury_status}, so he adds nothing this week."]
        return [
            f"Listed {outlook.injury_status}, so he adds nothing this season until he is "
            "back, and when that will be is not known."
        ]

    def _later_reason(self, player_id: str, drop: Candidate | None, later: float) -> str:
        """What the move does beyond this season, in a league that counts it."""
        name = self.first.outlooks[player_id].name
        his = self._worth(player_id, name)
        if drop is None:
            return f"After this season: {his} ({later:+.1f})."
        if drop.player_id in self.later:
            theirs = f"{drop.name} {self.later[drop.player_id]:.1f}"
        else:
            theirs = self._worth(drop.player_id, drop.name)
        return f"After this season: {his}, and {theirs} ({later:+.1f})."

    def _worth(self, player_id: str, name: str) -> str:
        """A player's value after this season, or why none is counted."""
        if player_id in self.later:
            return f"{name} is worth {self.later[player_id]:.1f} points over a replacement player"
        return (
            f"{name} has no value counted (Sleeper gives no birth date or age for him, or no "
            "age curve covers his position), so he counts as 0"
        )

    def watched(
        self, pool: Iterable[str], trending: Mapping[str, int], targets: set[str]
    ) -> tuple[Watched, ...]:
        """The most-added free agents who are not among the targets, and why not."""
        free = set(pool) - targets
        ranked = sorted(trending.items(), key=lambda item: (-item[1], item[0]))
        watched = []
        for player_id, adds in ranked:
            outlook = self._outlook(player_id)
            if player_id not in free or outlook is None:
                continue
            if is_ruled_out(outlook):
                why = f"He is listed {outlook.injury_status}."
            elif not self._projected(player_id):
                why = "He has no projection."
            else:
                why = "The projections do not rate him among the best pickups for your team."
            watched.append(Watched(outlook, adds, why))
        return tuple(watched[:MAX_WATCHED])


def _claim_reason(drop: Candidate | None) -> str:
    """Why a pickup whose game this week has started adds nothing until next week, and, where he
    needs a drop, that it is a claim for the league's clear day, when the drop is made too."""
    if drop is None:
        return "His game this week has started, so he adds nothing until next week."
    return (
        "His game this week has started, so he is on waivers until your league's clear day, "
        "often early on the Wednesday after this week's games. This is a claim for then, and "
        f"{drop.name} is dropped then too, so both count from next week on."
    )


def _unused(spots: Sequence[Spot], moves: Iterable[Target]) -> list[Spot]:
    """The `spots` left once `moves` are made. A move with a drop uses none of them."""
    left = list(spots)
    for move in moves:
        if move.drop is None:
            left.remove(move.to_reserve)
    return left


def _together(moves: Sequence[Target | None]) -> float:
    """What moves made one after another add together, this season and after it."""
    return sum(move.total for move in moves if move is not None)


def _clearly_more(moves: Sequence[Target | None], than: Sequence[Target | None]) -> bool:
    """Whether `moves` add more than `than`, by a margin outside the coin-flip range.

    The spread counts every player who enters or leaves a lineup in either, as if they
    were apart, which they often are not, so the margin is wide.
    """
    variance = sum(
        week.counted_variance for move in (*moves, *than) if move is not None for week in move.weeks
    )
    more = _together(moves) - _together(than)
    return more > 0 and not is_coin_flip(chance_to_outscore(more, math.sqrt(variance), 0.0, 0.0))


def _with_reason(moves: Sequence[Target], one_at_a_time: Sequence[Target]) -> tuple[Target, ...]:
    """A set of moves chosen over the moves found one at a time, its first move that differs
    from theirs saying why."""
    # The last place takes the move that adds most, so the sets differ before it.
    place = next(
        index
        for index, (move, other) in enumerate(zip(moves, one_at_a_time, strict=False))
        if _Move.of(move) != _Move.of(other)
    )
    more = _together(moves) - _together(one_at_a_time)
    rest = [str(index + 1) for index in range(place + 1, len(moves))]
    if len(rest) == 1:
        others, after = f"move {rest[0]}", "the best move after it"
    else:
        others = f"moves {', '.join(rest[:-1])} and {rest[-1]}"
        after = "the best moves after it"
    where = "first" if place == 0 else f"as move {place + 1}"
    reason = (
        f"Listed {where} with {others}: together they add {more:.1f} points more than "
        f"adding {one_at_a_time[place].player.name} and {after}."
    )
    changed = moves[place]
    return (
        *moves[:place],
        replace(changed, reasons=(reason, *changed.reasons)),
        *moves[place + 1 :],
    )


def _spot_reason(names: Sequence[str]) -> str:
    """That the players `names` may come off the reserve list in these weeks and need the roster
    spot a move fills, which its total counts."""
    if len(names) == 1:
        who, each = names[0], "a roster spot"
    else:
        who, each = f"{', '.join(names[:-1])} and {names[-1]}", "a roster spot each"
    return (
        f"{who} may come off your reserve list in these weeks, and would need {each}. With this "
        "move taking the room, the player worth least goes then, which the total counts at the "
        "chance that each is back."
    )


def _week_reason(week: WeekGain, drop: Candidate | None) -> str | None:
    found = _week_change(week, drop)
    if found is None:
        return None
    return f"{found}{still_in(week.weight, week.gain, week.counted_gain)}"


def _week_change(week: WeekGain, drop: Candidate | None) -> str | None:
    """What a move does to the lineup in a week, with the points it adds then."""
    if week.gain == 0:
        return None
    if week.slot is None:
        # Only a drop who would have started can cost points in a week the target sits, or,
        # with nobody dropped, the player worth least once a player back from injured reserve
        # needs the roster spot the move fills.
        if drop is None:
            return (
                f"Week {week.week}: your lineup loses {-week.gain:.1f} points, as a player coming "
                "off your reserve list by then needs the roster spot this move fills."
            )
        return f"Week {week.week}: your lineup loses {-week.gain:.1f} points without {drop.name}."
    start = f"Week {week.week}: starts at {week.slot} for a projected {week.points:.1f} points"
    if week.leaver is None:
        return f"{start}, in a slot that would be empty ({week.gain:+.1f})."
    if drop is not None and week.leaver.player_id == drop.player_id:
        return f"{start}, in place of {week.leaver.name} ({week.gain:+.1f})."
    return f"{start}, and {week.leaver.name} leaves your lineup ({week.gain:+.1f})."


def still_in(weight: float, points: float, counted: float, whose: str = "your team is") -> str:
    """What a week's `points` count for at its `weight`, the chance that the team is still in
    then, as " At the 81% chance your team is still in then, it counts +2.4.", or nothing
    where the two read the same to a tenth of a point. A chance that is settled reads 0% or
    100%, as on the playoffs page (`chance_text`), and a figure that rounds to nothing reads
    +0.0, never -0.0."""
    shown = _tenths(counted)
    if shown == _tenths(points):
        return ""
    return f" At the {chance_text(weight)} chance {whose} still in then, it counts {shown}."


def _tenths(amount: float) -> str:
    """An amount to a tenth of a point, with its sign: +0.0 where it rounds to nothing."""
    return f"{round(amount, 1) + 0.0:+.1f}"


@dataclass(frozen=True)
class _Judged:
    """One move for a target: what it adds, and whether it is worth listing."""

    drop: Candidate | None
    weeks: tuple[WeekGain, ...]
    gain: float
    chance: float
    later: float
    stash: bool
    # Whether it clearly adds points and more than it costs later, or is a stash.
    listed: bool

    @property
    def total(self) -> float:
        return self.gain + self.later


@dataclass(frozen=True)
class _DropNote:
    """What the reason for a drop has to say beyond what he costs this season, or the reason
    that nobody is dropped beyond the open roster spot."""

    # Whether the drop's later value counts too, as in a dynasty league.
    counts_later: bool = False
    # Whether a drop who costs less was passed over, because his move had no clear gain.
    passed_over: bool = False
    # The players who move to reserve to open the roster spot. Empty when it was open already.
    to_reserve: Spot = ()
    # The ids of the players whose status lets them on reserve for this week alone.
    brief: Collection[str] = ()
    # The return of each player whose return is counted, those among `to_reserve` among them.
    back: Mapping[str, Return] = field(default_factory=dict)
    # The names of the team's players on injured reserve who may need the roster spot the move
    # fills once they are back, where nobody is dropped.
    waiting: Sequence[str] = ()


def reserve_reasons(
    to_reserve: Spot, brief: Collection[str] = (), back: Mapping[str, Return] | None = None
) -> list[str]:
    """Why nobody has to be dropped for a pickup once `to_reserve` move to open reserve spots,
    and that the room lasts only as long as each of them can stay there. `brief` are the ids of
    the players whose status covers this week and not the next, and `back` the return of each
    player whose return, and the roster spot it takes, the move counts."""
    names = [player.name for player in to_reserve]
    if len(names) == 1:
        makes_room = (
            f"{names[0]} is listed {to_reserve[0].injury_status}, so he can go to an open reserve "
            "spot, and nobody has to be dropped."
        )
    else:
        # A team over its limit has no room until enough players have moved to bring it under.
        makes_room = (
            f"Your team is {len(names) - 1} over its roster limit, so there is room only once "
            f"{', '.join(names[:-1])} and {names[-1]} have gone to open reserve spots. "
            "Nobody has to be dropped."
        )
    return [makes_room, _borrowed(to_reserve, brief, back or {})]


def _borrowed(
    to_reserve: Spot, brief: Collection[str], back: Mapping[str, Return] | None = None
) -> str:
    """What comes after the move: `to_reserve` have to come off reserve again. Where each has
    his return counted (`back`), the roster spot he takes then is counted too
    (`back_on_roster`): for one on injured reserve at the chance that he is back, and for one
    listed Out or Doubtful in full from the next week (`returns.off_reserve`). Otherwise it is
    not. A suspended player or a holdout is not hurt, so only the reserve lists' own statuses
    are said to end when he is fit. The Wednesday is named for a player listed Out alone, since
    Sleeper's help page says of no other status when it goes."""
    back = back or {}
    who = "he" if len(to_reserve) == 1 else "one of them"
    counted = [back[player.player_id] for player in to_reserve if player.player_id in back]
    if len(counted) == len(to_reserve) and all(found.injured for found in counted):
        return (
            f"Once {who} is back from injured reserve he takes a roster spot again, and the "
            "player worth least goes then. The total counts that each week at the chance that "
            "he is back by then."
        )
    statuses = {(player.injury_status or "").casefold() for player in to_reserve}
    if len(counted) < len(to_reserve) and statuses <= RESERVE_STATUSES:
        return (
            f"Once {who} is fit he has to come off reserve, and somebody else has to go then, "
            "which is not counted."
        )
    this_week = {
        (player.injury_status or "").casefold()
        for player in to_reserve
        if player.player_id in brief
    }
    if "out" in this_week:
        soon = ", often early on the Wednesday after this week's games,"
    else:
        soon = ", often within a week or two," if statuses & SHORT_TERM else ""
    if len(counted) == len(to_reserve):
        hurt = any(found.injured for found in counted)
        return (
            f"Once {who} no longer qualifies for reserve{soon} he has to come off it and takes a "
            "roster spot again, or Sleeper locks your roster to adds and claims. The player worth "
            "least goes then, which the total counts from the next week"
            f"{', and for one on injured reserve at the chance that he is back' if hurt else ''}."
        )
    return (
        f"Once {who} no longer qualifies for reserve{soon} he has to come off it and somebody else "
        "has to go, or Sleeper locks your roster to adds and claims. That is not counted."
    )


def _reasons(
    outlook: PlayerOutlook,
    drop: Candidate | None,
    weeks: Sequence[WeekGain],
    drop_cost: float,
    note: _DropNote = _DropNote(),
) -> list[str]:
    reasons = [reason for week in weeks if (reason := _week_reason(week, drop)) is not None]
    if note.to_reserve:
        reasons += reserve_reasons(note.to_reserve, note.brief, note.back)
    elif drop is None:
        reasons.append("You have an open roster spot, so nobody has to be dropped.")
    elif _clean(drop_cost) > 0:
        # A cheaper drop that leaves the move short of a clear gain is passed over.
        least = (
            "No other drop that leaves a move worth making costs less."
            if note.passed_over
            else "Nobody costs less this season and after it together."
            if note.counts_later
            else "Nobody costs less."
        )
        reasons.append(
            f"Dropping {drop.name} costs your lineup {drop_cost:.1f} points over these weeks, "
            f"which the total already counts. {least}"
        )
    else:
        reasons.append(f"Dropping {drop.name} costs your lineup nothing in these weeks.")
        if note.passed_over:
            reasons.append(
                "Dropping a player who costs less after this season would leave the move "
                "without a clear gain in it."
            )
    if note.waiting:
        reasons.append(_spot_reason(note.waiting))
    if outlook.injury_status:
        if questionable := outlook.questionable_reason():
            reasons.append(questionable)
        reasons.append(
            f"Listed {outlook.injury_status}: check that he is expected to play before you "
            "pick him up."
        )
    if outlook.games < THIN_HISTORY:
        games = outlook.games
        reasons.append(
            f"His projection rests on only {games} past game{'' if games == 1 else 's'}."
        )
    return reasons
