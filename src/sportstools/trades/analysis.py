"""A proposed trade's worth to both teams in it, from what it does to each team's lineups.

A trade is worth what it adds to a team's best lineup, summed over this week and the weeks
left in the season, as a waiver pickup is (`waivers/targets.py`). That one figure sets the
players against each roster's needs:

- A player at a team's weakest position adds the most, because he takes a slot from its
  weakest starter. One who would only sit on its bench adds only what he saves as cover.
- A player given away costs what the lineup loses without him, which is little when the
  bench has someone nearly as good.
- Byes and injuries count week by week, because each lineup is chosen by the start/sit
  engine, under its rules: a player whose game has started is locked, and one ruled out by
  injury is not started.
- A bench player is worth something as cover for an injury, counted as the waiver targets
  count it (`waivers/cover.py`): in each week after this one every starter has a chance of
  missing his game, and the bench fills in for him. A team's points in a week are its best
  lineup's less what it is expected to lose that way. So a trade that sends away a team's
  only backup at a position costs points, and one that brings a backup adds what he saves.

Both teams are valued the same way, each against its own roster, so the owner sees what the
trade does for the other team as well. In a league that cuts the lowest score each week, each
team's weeks after the next cut's count at its own chance to still be in then, as a waiver
pickup's count at its team's.

Each team has its own weeks that count, too. One that can no longer bring a team first, second
or third place, such as one of its bye in the league's playoffs, counts nothing for it (`idle`),
in its points, its drops and its pickups. Once no week left counts for a team, a dynasty league's
trade counts for it what the players are worth after this season alone, as between seasons
(below), and any other league's trade counts nothing for it.

The players change hands as they are listed. One on a reserve or taxi list goes on the same
list at his new team if it has room there, and on its bench if not. A player on either list
counts in no lineup, but for one on injured reserve who may be back (`waivers/returns.py`): on
either team, he counts from the first week he may play at his projection times the chance that
he is back by then, as the waiver targets count him. One on the reserve list joins the bench of
each such week, and takes a roster spot once back: once more such players are back than the
roster has open spots, the player worth least goes (`back_on_roster`). So does one on either
team's reserve list who is fit, or listed Out or Doubtful, in full from the next week
(`returns.off_reserve`).

A team that ends up with more players than its roster holds drops, one at a time, the player
whose loss costs least, as a waiver target's drop is chosen. A player it gets is never the
drop, and nor is a player the tool cannot judge. A team whose roster is full and that ends
up with open spots fills each, one at a time, with its best waiver target, if one is worth
picking up. Each team's pickups are chosen alone, so both can be given the same free agent.
A team with an open spot already gets no pickup counted: one worth making there is worth
making without the trade.

When a player in the trade has played this week, the trade counts from next week, because
which team his points this week go to is not known here.

A trade is worth making for a team when it clearly adds points: what it adds is above zero,
and the probability that it adds points is outside the coin-flip range the start/sit calls
use. It is not worth making when it clearly costs points, and too close to call otherwise.

In a dynasty league what the players are worth after this season counts too
(`values/worth.py`): the players got and picked up, less those given and dropped. A trade
is then worth making when it adds points this season and after it together, and either
clearly adds points this season or adds at least `LATER_MARGIN` in all, some of them after
this season. It is not worth making the other way round.

Once no week of the season is left to count in a dynasty league, for the league or for one of
the teams, only what the players are worth in the seasons after it counts, so a trade is worth
making when that adds up to `LATER_MARGIN` or more. No lineup is looked at, a team over its
roster's size drops the player worth least, never one whose game this week has started, and a
spot a trade frees counts for nothing: it is room for a rookie or a player signed later.

Each player's value above a replacement player is given as well: what he is worth to any
team in the league, whatever its roster. Where a week left counts nothing for your team, and in
a league that cuts a team each week, at your team's chance to still be in each, it is what he is
worth to your team, as `values` counts it.

In a dynasty league rookie picks can be traded beside players, or on their own
(`values/picks.py`). A pick counts only in what a trade adds after this season. It takes no
roster spot, joins no lineup and is never a drop, so a team that gives players for picks is
left with open spots, which are filled as any other trade's are.

Waiver budget that changes hands is not counted.
"""

import math
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import datetime
from enum import StrEnum

from sportstools.lineup.advice import Absences, Candidate, Status, classify
from sportstools.lineup.confidence import chance_to_outscore, is_coin_flip
from sportstools.odds.names import begins_a_word, fitting
from sportstools.projections.outlook import PlayerOutlook
from sportstools.sleeper.lineup import LineupPlayer, LineupSlot, TeamLineup
from sportstools.sleeper.models import League, Player
from sportstools.values.picks import PickValue
from sportstools.values.worth import Ended, LeagueValues, PlayerValue, healed
from sportstools.waivers.returns import Return
from sportstools.waivers.targets import (
    STASH_MARGIN,
    Target,
    WeekOutlooks,
    back_on_roster,
    counted_weeks,
    expected_loss,
    find_targets,
    least_worth,
    lineups_without,
    week_cover,
)

# The fewest points a trade has to add this season and after it together, in a dynasty
# league, to be worth making without clearly adding points this season: the margin a stash
# needs, because later values are averages over very different careers.
LATER_MARGIN = STASH_MARGIN

# Differences smaller than this come from the order numbers were added in.
_EPSILON = 1e-9

# A team's best lineup in a week, and the best lineups without the players who could miss
# the week's game.
_Lineups = Absences


class TradeError(Exception):
    """A trade that cannot be looked at, with the reason in words for the owner."""


@dataclass(frozen=True)
class Trade:
    """The players who change hands, by Sleeper id, and the rookie picks."""

    # The owner's players, who go to the other team.
    give: tuple[str, ...]
    # The other team's players, who come to the owner.
    get: tuple[str, ...]
    # The picks that go to the other team, and those that come to the owner. Each is held by
    # the team that gives it.
    give_picks: tuple[PickValue, ...] = ()
    get_picks: tuple[PickValue, ...] = ()


@dataclass(frozen=True)
class Limits:
    """How many players a team in the league may hold, on its roster and on each list."""

    # The starting slots and the bench together.
    roster: int
    reserve: int = 0
    taxi: int = 0

    @classmethod
    def of(cls, league: League) -> Limits:
        settings = league.settings
        return cls(
            len(league.roster_positions), settings.reserve_slots or 0, settings.taxi_slots or 0
        )


@dataclass(frozen=True)
class Traded:
    """A player who changes hands."""

    outlook: PlayerOutlook
    # His value in the league. None when he is not valued: he has no NFL team or no
    # projection, or no starting slot takes his position.
    value: PlayerValue | None


@dataclass(frozen=True)
class Drop:
    """A player a team drops to make room for the players it gets."""

    outlook: PlayerOutlook
    # The expected points the team's lineups lose without him, over the weeks counted.
    cost: float
    # His value after this season, where it counts. Zero elsewhere.
    later: float = 0.0


@dataclass(frozen=True)
class TradeWeek:
    """What a trade does to one team's best lineup in one week."""

    week: int
    # The expected points it adds. Negative when the lineup is worse off.
    gain: float
    # The variance of `gain` and `cover`: the squared spreads of the players who join or leave
    # it, and of those who would fill in for a starter who misses.
    variance: float
    # Who starts after the trade and did not before, and the other way round.
    joins: tuple[PlayerOutlook, ...]
    leaves: tuple[PlayerOutlook, ...]
    # How many fewer points the lineup is expected to lose when a starter misses the week's
    # game: because the bench has someone better to fill in, or because a starter who would
    # cost less to lose takes the place of one who would cost more. Negative when it is
    # expected to lose more. Zero this week, whose injury report already says who is out.
    cover: float = 0.0
    # What the week counts for: 1, or in a league that cuts a team each week, in a week after
    # the next cut, the chance that the team is still in then.
    weight: float = 1.0

    @property
    def counted_gain(self) -> float:
        """What the trade adds to the best lineup in the week, as the team's figures count it."""
        return self.gain * self.weight

    @property
    def counted_cover(self) -> float:
        """What the trade changes in the week's expected loss to starters who miss, as the
        team's figures count it."""
        return self.cover * self.weight

    @property
    def counted_variance(self) -> float:
        """The variance of the week's counted gain and cover: a week that counts times its
        weight varies times its square."""
        return self.variance * self.weight**2


class Verdict(StrEnum):
    MAKE = "make"
    DECLINE = "decline"
    CLOSE = "close"


@dataclass(frozen=True)
class Side:
    """What a trade does for one of the two teams in it."""

    team_name: str
    gives: tuple[Traded, ...]
    gets: tuple[Traded, ...]
    # The weeks that count for the team, the first one first.
    weeks: tuple[TradeWeek, ...]
    # The expected points the trade adds to the team's best lineups over the weeks counted,
    # with the players it drops and the free agents it picks up, and with what its bench
    # saves when a starter misses a game.
    gain: float
    # The probability that the trade adds points to them.
    chance: float
    verdict: Verdict
    # What the trade adds after this season, where that counts. Zero elsewhere.
    later: float = 0.0
    drops: tuple[Drop, ...] = ()
    # The free agents picked up for the roster spots the trade frees.
    adds: tuple[Target, ...] = ()
    # How many more players the team has to drop, whom the tool could not choose.
    undropped: int = 0
    # How many roster spots the trade frees that the team did not have open before, and how
    # many it had open.
    freed: int = 0
    open_before: int = 0
    # The rookie picks given and got, which `later` counts.
    gives_picks: tuple[PickValue, ...] = ()
    gets_picks: tuple[PickValue, ...] = ()
    # The weeks left that count nothing for the team, such as one of its bye in the league's
    # playoffs.
    idle: tuple[int, ...] = ()
    # The season, when none of its weeks counts for the team: only the ones after it do, where
    # the trade counts them, and nothing else.
    ended: Ended | None = None

    @property
    def cover(self) -> float:
        """How many fewer points the team's lineups are expected to lose to starters who miss a
        later week, which `gain` counts."""
        return _clean(sum(week.counted_cover for week in self.weeks))

    @property
    def picks(self) -> tuple[PickValue, ...]:
        """Every pick that changes hands."""
        return (*self.gives_picks, *self.gets_picks)

    @property
    def total(self) -> float:
        """What the trade adds this season and after it."""
        return self.gain + self.later

    @property
    def clear(self) -> bool:
        """Whether the probability that the trade adds points this season is outside the
        coin-flip range. Never with no week left to count."""
        return bool(self.weeks) and not is_coin_flip(self.chance)


@dataclass(frozen=True)
class TradeAnalysis:
    # The weeks counted for either team, the first one first. Empty when none is left to count.
    weeks: tuple[int, ...]
    yours: Side
    theirs: Side
    # Whether the seasons after this one count, as in a dynasty league, and the most counted.
    counts_later: bool = False
    later_cap: int | None = None
    # This week, when a player in the trade has played in it, so that it is not counted.
    played: int | None = None
    # The week whose injury report is known, from which a starter's chance of missing a later
    # game is counted. None when no week is counted.
    this_week: int | None = None
    # What each week counts for, by week, for your team and then for the other team, in a
    # league that cuts a team each week, as `analyze_trade` takes them. None elsewhere.
    weights: tuple[Mapping[int, float], Mapping[int, float]] | None = None
    # In such a league, the week whose matchups Sleeper did not give: the chances are not known
    # then, and each week after it counts in full. None otherwise.
    unread_week: int | None = None

    @property
    def ended(self) -> Ended | None:
        """The season, when none of its weeks counts for either team. None while one does."""
        return self.yours.ended if self.theirs.ended is not None else None


def members(lineup: TeamLineup) -> tuple[LineupPlayer, ...]:
    """Every player on a team: its starters, its bench, and its reserve and taxi lists."""
    starters = tuple(item.player for item in lineup.starters if item.player is not None)
    return (*starters, *lineup.bench, *lineup.reserve, *lineup.taxi)


def find_player(
    wanted: str, candidates: Iterable[str], players: Mapping[str, Player], where: str
) -> str:
    """The one player among `candidates` whom `wanted` names, by his Sleeper id, his full name
    or a part of it that `begins_a_word`, case aside.

    What no name holds as it was typed is looked for as a bet's player is, by `fitting`, where
    accents, punctuation and dashes do not count. `where` says where the player was looked for,
    as the error says it: "on your team".
    """
    ids = list(dict.fromkeys(candidates))
    if wanted in ids:
        return wanted
    text = wanted.strip().casefold()
    names = {player_id: _name(player_id, players) for player_id in ids}
    found = [player_id for player_id in ids if names[player_id].casefold() == text]
    found = found or [
        player_id for player_id in ids if text and begins_a_word(text, names[player_id].casefold())
    ]
    if text and not found:
        fits = fitting(text, names.values())
        found = [player_id for player_id in ids if names[player_id] in fits]
    if len(found) == 1:
        return found[0]
    if not found:
        raise TradeError(f"No player {where} matches {wanted!r}.")
    listed = "; ".join(_described(player_id, players) for player_id in found)
    raise TradeError(
        f"{wanted!r} matches more than one player {where}: {listed}. Give more of the name, "
        "or the player's Sleeper id."
    )


def _name(player_id: str, players: Mapping[str, Player]) -> str:
    player = players.get(player_id)
    return player.name if player is not None else player_id


def _described(player_id: str, players: Mapping[str, Player]) -> str:
    player = players.get(player_id)
    if player is None:
        return player_id
    details = ", ".join(part for part in (player.position, player.team) if part)
    return f"{player.name} ({details})" if details else player.name


def analyze_trade(  # noqa: PLR0913 - the optional arguments are named
    yours: TeamLineup,
    theirs: TeamLineup,
    trade: Trade,
    weeks: Sequence[WeekOutlooks],
    now: datetime,
    *,
    values: LeagueValues,
    limits: Limits,
    free_agents: Sequence[str] = (),
    returns: Mapping[str, Return] | None = None,
    weights: tuple[Mapping[int, float], Mapping[int, float]] | None = None,
    idle: tuple[Collection[int], Collection[int]] = ((), ()),
    their_end: Ended | None = None,
) -> TradeAnalysis:
    """What a trade does for the owner's team and for the other team in it.

    `weeks` holds the outlooks for this week and each later one to count, for both teams'
    players and the free agents. `values` are the league's player values, and in a dynasty
    league what each player is worth after this season. `free_agents` are the players a team
    can pick up for a spot the trade frees, and `returns` says when each of them on injured
    reserve may play again. `weights` gives what each week counts for, by week, for your team
    and then for the other team, in a league that cuts a team each week: each team's own, as
    `find_targets` takes them, for its lineups, its drops and its pickups. A week left out,
    and every week without them, counts in full. `idle` names the weeks among `weeks` that count
    nothing for your team, and then for the other. `now` must carry a time zone.

    `weeks` is empty only when the league's season is over, so that the values count the seasons
    after it alone. While it goes on, `values.ended` says that none of the weeks counts for your
    team, in a dynasty league, and `their_end` that none does for the other, in any league. No
    free agent is picked up for such a team.
    """
    if not weeks and values.ended is None:
        raise ValueError("at least one week is needed")
    if values.ended is not None and not values.counts_later:
        raise ValueError("a trade needs something to count for your team")
    if not (trade.give or trade.give_picks) or not (trade.get or trade.get_picks):
        raise ValueError("a trade needs a player or a pick on each side")
    if (trade.give_picks or trade.get_picks) and not values.counts_later:
        raise ValueError("a pick is worth something only after this season")
    _check(yours, trade.give, "yours")
    _check(theirs, trade.get, "theirs")
    listed: Mapping[str, PlayerOutlook]
    if weeks:
        listed = weeks[0].outlooks
    else:
        listed = {value.player_id: value.outlook for value in values.values}
    moving = (*trade.give, *trade.get)
    this_week = weeks[0].week if weeks else None
    started = bool(weeks) and any(_started(listed.get(pid), now) for pid in moving)
    counted = _from_next_week(weeks) if started else list(weeks)
    later = values.later() if values.counts_later else None
    # A season that is over is over for both teams.
    ends = (values.ended, their_end if weeks else values.ended)
    # This week is left out because a player in the trade has played only where it would count.
    counts = any(end is None and this_week not in out for end, out in zip(ends, idle, strict=True))
    played = this_week if started and counts else None

    def found(team: int) -> _Found:
        return _Found(
            counted,
            now,
            later,
            free_agents,
            returns or {},
            limits,
            values,
            listed,
            this_week=this_week,
            weights=weights[team] if weights is not None else None,
            idle=[week.week for week in weeks if week.week in idle[team] and week.week != played],
            ended=ends[team],
        )

    mine = found(0).side(yours, theirs, trade)
    back = Trade(trade.get, trade.give, trade.get_picks, trade.give_picks)
    others = found(1).side(theirs, yours, back)
    either = sorted({week.week for side in (mine, others) for week in side.weeks})
    return TradeAnalysis(
        weeks=tuple(either),
        yours=mine,
        theirs=others,
        counts_later=values.counts_later,
        later_cap=values.later_cap if values.counts_later else None,
        played=played,
        this_week=this_week if either else None,
        weights=weights,
    )


def _check(lineup: TeamLineup, player_ids: Sequence[str], whose: str) -> None:
    on_team = {player.player_id for player in members(lineup)}
    if len(set(player_ids)) != len(player_ids):
        raise ValueError(f"a player of {whose} is named more than once")
    if not set(player_ids) <= on_team:
        raise ValueError(f"a player named is not on {whose}")


def _started(outlook: PlayerOutlook | None, now: datetime) -> bool:
    return outlook is not None and classify(outlook, now) is Status.STARTED


def _from_next_week(weeks: Sequence[WeekOutlooks]) -> list[WeekOutlooks]:
    """The weeks after this one, the first of them without this week's short injuries."""
    if len(weeks) == 1:
        return []
    first = weeks[1]
    return [WeekOutlooks(first.week, healed(first.outlooks)), *weeks[2:]]


def _clean(amount: float) -> float:
    return 0.0 if abs(amount) < _EPSILON else amount


def _total(starters: Iterable[Candidate | None]) -> float:
    return sum(candidate.expected for candidate in starters if candidate is not None)


def held(lineup: TeamLineup) -> int:
    """How many of a team's roster spots are taken: its starters and its bench."""
    return sum(item.player is not None for item in lineup.starters) + len(lineup.bench)


def _without(lineup: TeamLineup, gone: set[str]) -> TeamLineup:
    """The team without some of its players, wherever they are listed."""
    return replace(
        lineup,
        starters=tuple(
            LineupSlot(item.slot, None)
            if item.player is not None and item.player.player_id in gone
            else item
            for item in lineup.starters
        ),
        bench=tuple(player for player in lineup.bench if player.player_id not in gone),
        reserve=tuple(player for player in lineup.reserve if player.player_id not in gone),
        taxi=tuple(player for player in lineup.taxi if player.player_id not in gone),
    )


def traded(
    team: TeamLineup, other: TeamLineup, give: Sequence[str], get: Sequence[str], limits: Limits
) -> TeamLineup:
    """The team after the trade: without the players it gives, and with those it gets.

    A player it gets goes on the list he is on now, reserve or taxi, if the team has room on
    it, and on the bench if not. He is listed once: a team put together by hand may list him
    already, and is read without him first.
    """
    after = _without(team, {*give, *get})
    bench, reserve, taxi = list(after.bench), list(after.reserve), list(after.taxi)
    on_reserve = {player.player_id for player in other.reserve}
    on_taxi = {player.player_id for player in other.taxi}
    coming = {player.player_id: player for player in members(other)}
    for player_id in get:
        player = coming[player_id]
        if player_id in on_reserve and len(reserve) < limits.reserve:
            reserve.append(player)
        elif player_id in on_taxi and len(taxi) < limits.taxi:
            taxi.append(player)
        else:
            bench.append(player)
    return replace(after, bench=tuple(bench), reserve=tuple(reserve), taxi=tuple(taxi))


def verdict(gain: float, chance: float, later: float, *, counts_later: bool) -> Verdict:
    """Whether a trade is worth making for a team, from what it adds this season and after."""
    clear = not is_coin_flip(chance)
    total = gain + later
    if total > 0 and (
        (gain > 0 and clear) or (counts_later and later > 0 and total >= LATER_MARGIN)
    ):
        return Verdict.MAKE
    if total < 0 and (
        (gain < 0 and clear) or (counts_later and later < 0 and total <= -LATER_MARGIN)
    ):
        return Verdict.DECLINE
    return Verdict.CLOSE


def _change(
    week: int, ahead: int, before: _Lineups, after: _Lineups, weight: float = 1.0
) -> TradeWeek:
    """What a trade does in one week, `ahead` weeks after the one whose injury report is
    known, from the best lineups before it and after it, in a week that counts for
    `weight`."""
    was = {candidate.player_id: candidate for candidate in before.full if candidate}
    now = {candidate.player_id: candidate for candidate in after.full if candidate}
    joins = tuple(candidate.outlook for key, candidate in now.items() if key not in was)
    leaves = tuple(candidate.outlook for key, candidate in was.items() if key not in now)
    cover, variance = week_cover(ahead, before, after)
    return TradeWeek(
        week=week,
        gain=_clean(_total(after.full) - _total(before.full)),
        variance=variance + sum((outlook.spread or 0.0) ** 2 for outlook in (*joins, *leaves)),
        joins=joins,
        leaves=leaves,
        cover=cover,
        weight=weight,
    )


def _expected(lineups: _Lineups, ahead: int) -> float:
    """What a team's best lineup is expected to score in a week `ahead` weeks from the one
    whose injury report is known, less what it is expected to lose when players miss the
    game."""
    return _total(lineups.full) - expected_loss(ahead, lineups)


class _Found:
    """What one side of a trade is worked out with."""

    def __init__(  # noqa: PLR0913, PLR0917 - what `analyze_trade` has read, passed on whole
        self,
        weeks: Sequence[WeekOutlooks],
        now: datetime,
        later: Mapping[str, float] | None,
        free_agents: Sequence[str],
        returns: Mapping[str, Return],
        limits: Limits,
        values: LeagueValues,
        listed: Mapping[str, PlayerOutlook],
        *,
        this_week: int | None = None,
        weights: Mapping[int, float] | None = None,
        idle: Sequence[int] = (),
        ended: Ended | None = None,
    ) -> None:
        # The weeks as given, which the waiver targets prepare for themselves, and the week
        # whose injury report is known, which they may start after.
        self.given = list(weeks)
        self.this_week = this_week
        # What each week counts for, by week: in full where it is left out. The weeks that
        # count nothing for the team, and the season where none of its weeks does.
        self.weights = weights or {}
        self.idle = idle if ended is None else ()
        self.ended = ended
        # Whether none counts though the league's season goes on.
        self.out = ended is not None and ended.out is not None
        prepared = counted_weeks(weeks, returns) if weeks else ()
        # How each player is in the first week given, whether or not it counts for the team.
        self.first = prepared[0].outlooks if prepared else {}
        self.weeks = tuple(
            week for week in prepared if ended is None and week.week not in self.idle
        )
        self.now = now
        self.counts_later = later is not None
        self.later = later or {}
        self.later_given = later
        self.free_agents = list(free_agents)
        self.returns = returns
        self.limits = limits
        self.values = values
        # How each player is shown: as he is this week.
        self.listed = listed

    def side(self, team: TeamLineup, other: TeamLineup, trade: Trade) -> Side:
        """What the trade does for `team`, which gives what `trade` gives, each week counted
        at its weight for the team. Nothing where neither a week of this season nor the seasons
        after it count."""
        give, get = trade.give, trade.get
        gives = tuple(self._traded(player_id, team) for player_id in give)
        gets = tuple(self._traded(player_id, other) for player_id in get)
        if self.ended is not None and not self.counts_later:
            return Side(team.team_name, gives, gets, (), 0.0, 0.5, Verdict.CLOSE, ended=self.ended)
        # A player the team gets is not on it before the trade, so a team put together by
        # hand that lists him already is read without him.
        before_trade = _without(team, set(get))
        after = traded(before_trade, other, give, get, self.limits)
        roster = max(self.limits.roster, 0)
        excess = held(after) - max(roster, held(before_trade))
        open_before = max(roster - held(before_trade), 0)
        freed = max((roster - held(after)) - open_before, 0)
        drops: list[Drop] = []
        for _ in range(max(excess, 0)):
            drop = self._cheapest_drop(after, set(get))
            if drop is None:
                break
            drops.append(drop)
            after = _without(after, {drop.outlook.player_id})
        adds: list[Target] = []
        for _ in range(freed if open_before == 0 else 0):
            taken = {target.player.player_id for target in adds}
            pickup = self._best_pickup(after, taken)
            if pickup is None:
                break
            adds.append(pickup)
            after = replace(after, bench=(*after.bench, _listed(pickup.player)))
        weeks = tuple(
            _change(week.week, self._ahead(week.week), before, now, self._weight(week.week))
            for week, before, now in zip(
                self.weeks, self._lineups(before_trade), self._lineups(after), strict=True
            )
        )
        gain = _clean(sum(week.counted_gain + week.counted_cover for week in weeks))
        spread = math.sqrt(sum(week.counted_variance for week in weeks))
        chance = chance_to_outscore(gain, spread, 0.0, 0.0)
        later = _clean(
            sum(self.later.get(player_id, 0.0) for player_id in get)
            + sum(target.later for target in adds)
            + sum(pick.later for pick in trade.get_picks)
            - sum(pick.later for pick in trade.give_picks)
            - sum(self.later.get(player_id, 0.0) for player_id in give)
            - sum(drop.later for drop in drops)
        )
        return Side(
            team_name=team.team_name,
            gives=gives,
            gets=gets,
            weeks=weeks,
            gain=gain,
            chance=chance,
            verdict=verdict(gain, chance, later, counts_later=self.counts_later),
            later=later,
            drops=tuple(drops),
            adds=tuple(adds),
            undropped=max(excess, 0) - len(drops),
            freed=freed,
            open_before=open_before,
            gives_picks=trade.give_picks,
            gets_picks=trade.get_picks,
            idle=tuple(self.idle),
            ended=self.ended,
        )

    def _weight(self, week: int) -> float:
        """What a week counts for, for the team."""
        return self.weights.get(week, 1.0)

    def _ahead(self, week: int) -> int:
        """How many weeks `week` is after the one whose injury report is known: none when
        no such week is known."""
        return 0 if self.this_week is None else week - self.this_week

    def _lineups(self, lineup: TeamLineup) -> list[_Lineups]:
        """The team's best lineup in each week counted, and in the weeks after this one the
        best lineup without each starter who could miss. Its players on the reserve list who
        may be back from injured reserve by then are in it, and take a roster spot once they
        are (`back_on_roster`)."""
        found = []
        order = _Once(
            lambda: least_worth(
                lineup,
                self.weeks,
                self.returns,
                self.now,
                weights=[self._weight(week.week) for week in self.weeks],
                later=self.later,
                projected=self._projected_points,
            )
        )
        for week in self.weeks:
            team, outlooks = back_on_roster(
                lineup,
                week.outlooks,
                week.week,
                self.returns,
                limit=self.limits.roster,
                order=order,
            )
            found.append(lineups_without(team, outlooks, self.now, self._ahead(week.week)))
        return found

    def _points(self, lineup: TeamLineup) -> float:
        """What the team's best lineups are expected to score over the weeks counted, less
        what they are expected to lose when a starter misses a game, each week at its weight
        for the team."""
        return sum(
            self._weight(week.week) * _expected(found, self._ahead(week.week))
            for week, found in zip(self.weeks, self._lineups(lineup), strict=True)
        )

    def _traded(self, player_id: str, team: TeamLineup) -> Traded:
        outlook = self.listed.get(player_id)
        if outlook is None:
            player = next(item for item in members(team) if item.player_id == player_id)
            outlook = PlayerOutlook(
                player.player_id, player.name, player.position, player.team, player.injury_status
            )
        return Traded(outlook, self.values.get(player_id))

    def _projected_points(self, player_id: str) -> float | None:
        """What a player is expected to score over the weeks he can be started in, each week
        at its weight for the team. None when he has no projection in any of them."""
        points = None
        for week in self.weeks:
            outlook = week.outlooks.get(player_id)
            if outlook is None or outlook.points is None:
                continue
            startable = classify(outlook, self.now) is Status.AVAILABLE
            weight = self._weight(week.week)
            points = (points or 0.0) + (weight * outlook.points if startable else 0.0)
        return points

    def _cheapest_drop(self, lineup: TeamLineup, kept: set[str]) -> Drop | None:
        """The player whose loss costs the team least, this season and after it together, each
        week at its weight for the team.

        Among players who cost the same, it is the one projected for the fewest points. The
        players in `kept` are never the drop, and nor is one the tool cannot judge: one with
        no projection, one ruled out by injury, or one whose game has started.
        """
        roster = [item.player for item in lineup.starters if item.player is not None]
        roster += lineup.bench
        points = self._points(lineup)
        best: tuple[tuple[float, float, str, str], Drop] | None = None
        for member in roster:
            if member.player_id in kept:
                continue
            judged = self._judged(member.player_id)
            if judged is None:
                continue
            outlook, projected = judged
            cost = _clean(points - self._points(_without(lineup, {member.player_id})))
            later = self.later.get(member.player_id, 0.0)
            key = (cost + later, projected, outlook.name, outlook.player_id)
            if best is None or key < best[0]:
                best = key, Drop(self.listed.get(member.player_id, outlook), cost, later)
        return best[1] if best is not None else None

    def _judged(self, player_id: str) -> tuple[PlayerOutlook, float] | None:
        """A player's outlook in the first week given and his projected points, when he can
        be judged as a drop. None when he cannot.

        With no week left to count, only his value after this season is at stake, so any
        player with an outlook can be, but for one that value is counted for and who has none:
        a rookie yet to play is worth something nobody here can tell. Nor can one whose game
        this week has started, while the league's season goes on. Among those worth the same it
        goes by their points a game.
        """
        if not self.weeks:
            outlook = self.listed.get(player_id)
            if outlook is None or (self.counts_later and player_id not in self.later):
                return None
            if self.out and _started(outlook, self.now):
                return None
            value = self.values.get(player_id)
            return outlook, value.rate if value is not None else 0.0
        first, projected = self.first.get(player_id), self._projected_points(player_id)
        if first is None or projected is None:
            return None
        if classify(first, self.now) not in {Status.AVAILABLE, Status.BYE}:
            return None
        return first, projected

    def _best_pickup(self, lineup: TeamLineup, taken: set[str]) -> Target | None:
        """The best waiver target for a roster spot the trade frees, if one is worth adding,
        each week at its weight for the team. None with no week left to count."""
        if not self.weeks:
            return None
        pool = [player_id for player_id in self.free_agents if player_id not in taken]
        advice = find_targets(
            lineup,
            pool,
            self.given,
            self.now,
            open_spots=1,
            later=self.later_given,
            returns=self.returns,
            # The first target is the best move for the roster as it is: the rest are not
            # needed.
            most=1,
            this_week=self.this_week,
            weights=self.weights or None,
            idle=self.idle,
            roster_limit=self.limits.roster,
        )
        return advice.targets[0] if advice.targets else None


class _Once:
    """A list worked out the first time it is asked for, and kept."""

    def __init__(self, work: Callable[[], list[str]]) -> None:
        self.work = work
        self.found: list[str] | None = None

    def __call__(self) -> list[str]:
        if self.found is None:
            self.found = self.work()
        return self.found


def _listed(outlook: PlayerOutlook) -> LineupPlayer:
    return LineupPlayer(
        outlook.player_id, outlook.name, outlook.position, outlook.team, outlook.injury_status
    )
