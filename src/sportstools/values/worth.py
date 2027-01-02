"""What each player is worth in one league for the rest of this season, and after it.

A player's value is the expected points he scores over the weeks left, from this week to
the league's last week (that of its playoffs, or week 17 where its settings do not say),
minus what a replacement player at his position would score over the same weeks. This week is
one of them until his game kicks off: what he scores then goes to whoever has him now. The
replacement player is the best one a league of this size, with these starting slots, leaves
out of its lineups:

- Every team fills each starting slot, so a league of 12 teams with one QB slot starts the
  12 best quarterbacks, and the 13th best is the replacement at QB.
- A slot that takes one position is filled first. A slot that takes several (FLEX,
  SUPER_FLEX) is then filled with the best player left at any position it takes, the
  slot taking the fewest positions first, so a FLEX slot raises the bar at running back,
  receiver and tight end by as many players as it takes from each.

A value above zero is what a player adds over someone a team could find, and the same
sum is what the trade analyzer and the waiver wire set players against each other with.
A value below zero is a player a team in this league would not start.

Each league's own scoring, slots and size go in, so the same player can be worth more in
one league than another. Weeks in which a player has a bye, or is ruled out by an injury
that only covers this week (out or doubtful), count nothing; he counts in full in the
later weeks. One who is ruled out is set against the replacement player only from the first
week he may play, since a team starts somebody else until then. So his NFL team's kickoff
changes nothing for one who sits this week out, and one who is ruled out of every week left is
worth nothing this season. A bye does not do the same: the replacement player has one too. A
player listed questionable counts this week at his projection less the cut for that status, and
his later seasons go by his projection before the cut. A player on injured reserve whom
nflverse's weekly rosters show going on it this season counts from the first week he may play,
each week at his projection times the chance that he has come back by then
(`waivers/returns.py`), as the waiver wire counts a free agent on it; his later seasons go by
his projection in full. The replacement player's points in each week count at the same chance,
since a team starts somebody else until he is back, and so they do in a week of his team's bye.
So one sure to be back is worth what a fit player is, and the less likely he is to be, the nearer
his value this season is to nothing. Any other player on injured reserve, or with another status
that rules him out, counts nothing in any week.
A position without projections is not valued, and its slots are left out of the count. A
team defence has no age, so in a dynasty league it is valued on this season alone. In a
league that cuts the lowest score each week, each week after the next cut's counts at the
chance your team is still in then,
every player's and the replacement players' alike, so a value is what a player is worth to
your team.

In a dynasty league a player is also worth what he is expected to add in the seasons after
this one, for as long as he is projected to play. With the age curve at his position
(`ages.py`), each season carries forward his points a game if he plays, as projected now,
by the growth at his age, and the chance that he is still playing by the survival at his
age. A season counts that chance times what his rate adds over the replacement player's
rate at his position, for the share of the season's games he is expected to play (the
availability at his age, taken once in each season). What he adds is an average over how he
may do, and not what his carried rate alone would: a team starts him in the seasons he turns
out better than a replacement player and leaves him out in the others, so a player carried to
less than the replacement player still counts for the chance that he beats him. The spread
around the carried rate is fitted on past seasons (`ages.py`), as a share of the replacement
player's rate: how far players' scores ended from it, or for kickers how far their projections
moved, since most of a kicker's good season is luck. Later seasons are not discounted. The
replacement player's rate is found as above, from every player's points a game. His projected
seasons are the sum of those chances: the seasons he is expected to play after this one, up to the
oldest age at which a player at his position has had a season that counts. A cap on the
seasons counted, where one is set, limits the value and not the projected seasons.

Once no week of the season is left for a dynasty league, after its playoffs and until the next
season has a week 1 to start from, only the later seasons count (`later_values`). Each starts
from the player's points in an average game at the season's end, in place of the weeks'
average, and is worked out as above.

Where the values are those of one team, a week left that can no longer bring it first, second or
third place counts nothing (`idle`), for any player or the replacement player: one of its bye in
the league's playoffs. A player's points a game still come from every week left, so his later
value is the same. Once no week left counts for the team, a dynasty league's values are the later
seasons' alone (`later_alone`), each as it was with the weeks counted.
"""

from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from functools import cache
from statistics import NormalDist

from sportstools.lineup.advice import is_ruled_out
from sportstools.lineup.playoffs import Out
from sportstools.projections.models import POSITIONS
from sportstools.projections.outlook import SHORT_TERM, PlayerOutlook
from sportstools.sleeper.models import RosterSlots
from sportstools.values.ages import AgeCurve, season_games
from sportstools.waivers.returns import Return


@dataclass(frozen=True)
class Later:
    """What the values beyond this season need: each player's age, and the age curves."""

    # This season, which the later seasons follow.
    season: int
    # Each player's age as the season started, by Sleeper id. A player without one gets no
    # later value.
    ages: Mapping[str, int]
    curves: Mapping[str, AgeCurve]
    # The most seasons after this one the values count. None: as many as he may play.
    cap: int | None = None


@dataclass(frozen=True)
class LaterWorth:
    """What a player is expected to add after this season, and for how many seasons."""

    # The points he adds over a replacement player, summed over the seasons counted.
    points: float
    # The seasons he is expected to play after this one.
    seasons: float


@dataclass(frozen=True)
class Replacement:
    """The replacement player at one position: the best one the league leaves out."""

    position: str
    # How many players at the position the league's lineups start.
    starters: int
    # His expected points over the weeks. Zero when every player at the position starts.
    points: float

    @property
    def rank(self) -> int:
        """Where he ranks at his position: one past the last starter."""
        return self.starters + 1


@dataclass(frozen=True)
class Comeback:
    """A player on injured reserve who may play again in the weeks valued."""

    # The first week he may play.
    earliest: int
    # The chance that he has come back by the last week valued.
    chance: float


@dataclass(frozen=True)
class PlayerValue:
    """One player's worth in a league for the rest of this season, and after it."""

    outlook: PlayerOutlook
    # His expected points over the weeks.
    points: float
    # How many of the weeks he is expected to play: not on a bye and not ruled out.
    weeks: int
    # The replacement player's expected points over the same weeks, each at the chance that the
    # player is not ruled out of it.
    replacement: float
    # His expected points a game if he plays: the projections' average over the weeks.
    rate: float = 0.0
    # What he adds over a replacement player in the seasons after this one. None where
    # they are not counted, or he has no age or no curve at his position.
    later: float | None = None
    # The seasons he is expected to play after this one, where `later` is counted.
    seasons: float | None = None
    # The rookie pick he was taken with, as "2026 1.04", when `later` is that pick's worth:
    # he has yet to play an NFL game. See `with_drafted`.
    drafted: str | None = None
    # When a player on injured reserve counted from the first week he may play can be back,
    # and his chance to be by the last week. None for anyone else.
    back: Comeback | None = None

    @property
    def player_id(self) -> str:
        return self.outlook.player_id

    @property
    def value(self) -> float:
        """The expected points he adds over a replacement player at his position."""
        return self.points - self.replacement

    @property
    def total(self) -> float:
        """His value this season and in the seasons after it."""
        return self.value + (self.later or 0.0)


@dataclass(frozen=True)
class Ended:
    """The season none of whose weeks is left to count, when only the ones after it do: it is
    over for the league, or the team can no longer play for a place that counts."""

    season: int
    # The week asked about. Once the season is over, a player's points a game are from his games
    # before it.
    week: int
    # What the team can no longer do, while the league's season goes on. A player's points a
    # game are then those projected for the weeks left. None once the season is over.
    out: Out | None = None


@dataclass(frozen=True)
class LeagueValues:
    """Every valued player in a league, the most valuable first, and how they were valued."""

    # The weeks the values cover, the first that counts first.
    weeks: tuple[int, ...]
    # How many teams' lineups the replacement level is set for.
    teams: int
    values: tuple[PlayerValue, ...]
    replacements: Mapping[str, Replacement]
    # Whether the values count the seasons after this one, and the most they count.
    counts_later: bool = False
    later_cap: int | None = None
    # The season none of whose weeks counts, when only the ones after it do. The weeks are then
    # empty, every player's value this season is zero, and the replacement players' points are
    # points a game.
    ended: Ended | None = None
    # The replacement players by points a game, which the later seasons go by.
    rates: Mapping[str, Replacement] = field(default_factory=dict)
    # Whether `teams` counts only the teams left, in a league that cuts a team each week.
    teams_left: bool = False
    # What each week counts for, by week, in a league that cuts a team each week: the chance
    # that your team is still in then, from the week of the next cut, the first given, which
    # counts in full. A week it leaves out counts in full. None in any other league.
    weights: Mapping[int, float] | None = None
    # In such a league, the week whose matchups Sleeper did not give: the chance is not known
    # then, and each week after it counts in full. None otherwise.
    unread_week: int | None = None
    # The weeks left that count nothing for the team the values are for, which `weeks` leaves
    # out, such as one of its bye in the league's playoffs.
    idle: tuple[int, ...] = ()
    # This week, once a game of it has kicked off: it counts only for a player whose own has not,
    # and `weeks` leaves it out once every game has. None before then, and where it is `idle`.
    begun: int | None = None

    def get(self, player_id: str) -> PlayerValue | None:
        return next((value for value in self.values if value.player_id == player_id), None)

    def later(self) -> dict[str, float]:
        """Each player's value after this season, by Sleeper id, where it is counted."""
        return {value.player_id: value.later for value in self.values if value.later is not None}


@dataclass(frozen=True)
class SeasonPoints:
    """What one player is expected to score over the weeks."""

    outlook: PlayerOutlook
    points: float
    # How many of the weeks he is expected to play, or for a player on injured reserve
    # counted at the chance he is back, may play.
    weeks: int
    # His expected points a game if he plays, whether or not he is hurt now.
    rate: float
    # What he is expected to score in each of the weeks, before any weight.
    expected: tuple[float, ...]
    # What each week counts for in the points he is set against: its weight times the chance that he
    # is not ruled out of it, and 0 for a week that is not counted.
    against: tuple[float, ...]


def healed(outlooks: Mapping[str, PlayerOutlook]) -> dict[str, PlayerOutlook]:
    """Outlooks for a later week, without the injury statuses that only cover this week."""
    return {
        player_id: replace(outlook, injury_status=None)
        if (outlook.injury_status or "").casefold() in SHORT_TERM
        else outlook
        for player_id, outlook in outlooks.items()
    }


def _expected(outlook: PlayerOutlook | None, back: float = 0.0) -> float | None:
    """What a player is expected to score in a week. None when he has no projection. A
    player ruled out counts his projection times `back`, the chance that he has come back
    from injured reserve by then, which is 0 for anyone else."""
    if outlook is None or outlook.points is None:
        return None
    return outlook.points * back if is_ruled_out(outlook) else outlook.points


def _may_play(outlook: PlayerOutlook | None, back: float) -> float:
    """The chance that a player is not ruled out of a week: for one who is, `back`, the chance that
    he has come back from injured reserve by then. Not where he is listed Out or Doubtful while his
    team has a bye: he misses no game by it, and counts as a fit player on a bye does."""
    if outlook is None:
        return 0.0
    misses_none = outlook.bye and (outlook.injury_status or "").casefold() in SHORT_TERM
    return back if is_ruled_out(outlook) and not misses_none else 1.0


def season_points(
    weeks: Sequence[Mapping[str, PlayerOutlook]],
    weights: Sequence[float | None] | None = None,
    backs: Sequence[Mapping[str, float]] | None = None,
) -> dict[str, SeasonPoints]:
    """What each player is expected to score over the weeks.

    `weeks` holds each week's outlooks, the current week first, as `Projector.outlooks`
    gives them. The later weeks are read without the statuses that only cover this week.
    A player with no projection in any week is left out. `weights` gives what each week
    counts for, in the order of `weeks`, as in a league that cuts a team each week: each
    week's expected points count times its weight. A week whose weight is None is not counted,
    in his points or in the weeks he plays, and only his rate takes it in. `backs` gives, for
    each week in the same order, the chance that each player on injured reserve has come back
    by then, by id: he counts his projection times it. His rate, and how many of the weeks
    counted he plays, are his own whatever the weights and the chances.
    """
    if not weeks:
        return {}
    first, *later = weeks
    readings = [first, *(healed(week) for week in later)]
    # One weight and one set of chances for each week: `zip` refuses any other count.
    counted: list[float | None] = [1.0] * len(readings) if weights is None else list(weights)
    chances = list(backs) if backs is not None else [{}] * len(readings)
    totals = {}
    for player_id in first:
        found = [
            (weight, week.get(player_id), back.get(player_id, 0.0))
            for weight, week, back in zip(counted, readings, chances, strict=True)
        ]
        # The rate goes by his projection before any cut for being listed questionable.
        projected = [
            item.points + item.questionable_cut
            for _, item, _ in found
            if item is not None and item.points is not None
        ]
        if not projected:
            continue
        expected = tuple(_expected(item, back) or 0.0 for _, item, back in found)
        played = [
            (weight, points)
            for weight, points in zip(counted, expected, strict=True)
            if weight is not None and points
        ]
        totals[player_id] = SeasonPoints(
            first[player_id],
            sum(weight * points for weight, points in played),
            len(played),
            sum(projected) / len(projected),
            expected,
            tuple((weight or 0.0) * _may_play(item, back) for weight, item, back in found),
        )
    return totals


_STANDARD = NormalDist()


def added_over(rate: float, spread: float, replacement: float) -> float:
    """The points a game a player adds over a replacement player on average, when what he
    scores varies around `rate` by `spread` and he is started only where he scores more."""
    lead = rate - replacement
    if spread <= 0:
        return max(lead, 0.0)
    return lead * _STANDARD.cdf(lead / spread) + spread * _STANDARD.pdf(lead / spread)


def later_value(
    rate: float, age: int, curve: AgeCurve, replacement: float, later: Later
) -> LaterWorth:
    """What a player scoring `rate` a game now, at `age`, adds over a replacement player
    scoring `replacement` a game in the seasons after `later.season`, and how many of them
    he is expected to play.

    Each season up to the oldest age on the curve counts the chance that he still plays
    times what he adds then in the games he is expected to play, averaged over the curve's
    spread around his carried rate (`added_over`). His rate stays in points a game played from
    season to season, and the games he misses are taken off once in each.
    """
    chance, total, seasons = 1.0, 0.0, 0.0
    for ahead in range(1, curve.oldest - age + 1):
        survival, growth, availability = curve.step(age + ahead - 1)
        chance *= survival
        rate *= growth
        seasons += chance
        if later.cap is None or ahead <= later.cap:
            games = availability * season_games(later.season + ahead)
            spread = curve.spread(ahead) * replacement
            total += chance * added_over(rate, spread, replacement) * games
    return LaterWorth(total, seasons)


def _valued_positions(slot: str) -> frozenset[str]:
    return RosterSlots.eligible_positions(slot) & frozenset(POSITIONS)


def replacement_levels(
    slots: Iterable[str], teams: int, points: Mapping[str, Sequence[float]]
) -> dict[str, Replacement]:
    """The replacement player at each position the league can start.

    `points` holds each position's players' expected points. A slot is filled by every
    team, the slots that take one position first and the slots that take several after,
    the narrowest first.
    """
    taken: dict[str, int] = {}
    ranked = {position: sorted(players, reverse=True) for position, players in points.items()}
    eligible = [positions for slot in slots if (positions := _valued_positions(slot))]
    for positions in eligible:
        taken.update({position: 0 for position in positions})
    for positions in sorted(eligible, key=len):
        for _ in range(teams):
            # The best player left at any position the slot takes.
            left = [
                (ranked[position][taken[position]], position)
                for position in sorted(positions)
                if taken[position] < len(ranked.get(position, ()))
            ]
            if left:
                best = max(left, key=lambda item: item[0])[1]
                taken[best] += 1
    return {
        position: Replacement(
            position,
            starters=count,
            points=ranked[position][count] if count < len(ranked.get(position, ())) else 0.0,
        )
        for position, count in taken.items()
    }


def _by_position(
    found: Iterable[SeasonPoints],
    startable: Iterable[str],
    measure: Callable[[SeasonPoints], float],
) -> dict[str, list[float]]:
    by_position: dict[str, list[float]] = {position: [] for position in startable}
    for item in found:
        if item.outlook.position in by_position:
            by_position[item.outlook.position].append(measure(item))
    return by_position


def league_values(  # noqa: PLR0913 - the weights are named
    slots: Sequence[str],
    teams: int,
    weeks: Sequence[int],
    outlooks: Sequence[Mapping[str, PlayerOutlook]],
    later: Later | None = None,
    *,
    weights: Mapping[int, float] | None = None,
    returns: Mapping[str, Return] | None = None,
    idle: Collection[int] = (),
    played: Collection[str] = (),
) -> LeagueValues:
    """Each player's value for the rest of the season in a league, and after it if
    `later` is given.

    `slots` are the league's starting slots and `teams` its number of teams. `outlooks`
    holds each of `weeks`' outlooks for every player to value, and for the players the
    replacement level is found among: a whole league's worth, free agents included.
    `weights` gives what each week counts for, by week, in a league that cuts a team each
    week: every player's points then count times the weight, as what he is worth to your
    team, and so do the replacement players'. A week it leaves out counts in full.
    `returns` gives, for players on injured reserve, when each may play again and the chance
    that he is back by each week: each week counts his projection times that chance, and so
    the points of the replacement player he is set against. A player not in it counts
    nothing while he is ruled out. `idle` names the weeks among `weeks` that count nothing
    for the team the values are for, as in a bye in its league's playoffs. They still count
    in each player's points a game, and so in what he is worth after this season. `played`
    names the players whose game in the first of `weeks` has kicked off, for whom it counts
    nothing in the same way. Each of them is set against the replacement player over the
    weeks he has left: with this week in, a starter who played on Thursday would be worth
    less than a free agent until the week is over. One who is ruled out is set against him
    from the first week he may play in, for the same reason.
    """
    left = tuple(week for week in weeks if week not in idle)
    counted = [(weights or {}).get(week, 1.0) if week in left else None for week in weeks]
    back = returns or {}
    backs = [{player_id: found.by(week) for player_id, found in back.items()} for week in weeks]
    whole = season_points(outlooks, counted, backs)
    # The same with nothing counted of the first week, for those who have played in it.
    rest = season_points(outlooks, [None, *counted[1:]], backs) if played else whole
    totals = [(rest if player_id in played else whole)[player_id] for player_id in whole]

    @cache
    def levels(counts: tuple[float, ...]) -> dict[str, Replacement]:
        """The replacement players over the weeks, each week counting for what `counts` gives."""
        return _point_levels(slots, teams, whole.values(), counts)

    # As before the week's first kickoff, for those yet to play: from what is left of the week
    # alone, each of them would be worth more as the others' games go by.
    replacements = levels(tuple(weight or 0.0 for weight in counted))
    rates = _rate_levels(slots, teams, totals)
    values = []
    for item in totals:
        position = item.outlook.position
        if position not in replacements:
            continue
        player_id = item.outlook.player_id
        found = PlayerValue(
            item.outlook,
            item.points,
            item.weeks,
            levels(item.against)[position].points,
            item.rate,
            back=_comeback(back.get(player_id), left) if item.weeks else None,
        )
        if later is not None:
            found = _with_later(found, rates[position], later)
        values.append(found)
    cap = later.cap if later is not None else None
    ranked = tuple(sorted(values, key=_best_first))
    return LeagueValues(
        left,
        teams,
        ranked,
        replacements,
        later is not None,
        cap,
        rates=rates,
        weights=weights or None,
        idle=tuple(week for week in weeks if week in idle),
    )


def later_alone(values: LeagueValues, ended: Ended) -> LeagueValues:
    """A dynasty league's `values` for a team none of whose weeks left counts, as `ended`
    says: each player's later value as it was, and nothing of this season."""
    found = [
        replace(value, points=0.0, weeks=0, replacement=0.0, back=None) for value in values.values
    ]
    return replace(
        values,
        weeks=(),
        values=tuple(sorted(found, key=_best_first)),
        replacements=values.rates,
        ended=ended,
        weights=None,
        idle=(),
        begun=None,
    )


def later_values(
    slots: Sequence[str],
    teams: int,
    week: int,
    averages: Mapping[str, PlayerOutlook],
    later: Later,
) -> LeagueValues:
    """Each player's value in the seasons after `later.season`, when no week of it is left.

    `averages` holds each player at his points in an average game from his games before
    `week`, as `Projector.averages` gives them, for a whole league's worth of players, free
    agents included.
    """
    rated = season_points([averages]).values()
    rates = _rate_levels(slots, teams, rated)
    values = [
        _with_later(PlayerValue(item.outlook, 0.0, 0, 0.0, item.rate), rates[position], later)
        for item in rated
        if (position := item.outlook.position) in rates
    ]
    ranked = tuple(sorted(values, key=_best_first))
    ended = Ended(later.season, week)
    return LeagueValues((), teams, ranked, rates, True, later.cap, ended, rates)


@dataclass(frozen=True)
class DraftedRookie:
    """A rookie taken in one of a dynasty league's rookie drafts, and what his pick is worth."""

    # The pick, as "2026 1.04".
    pick: str
    # Its worth on the scale of a player's later value, from `rookies.py`.
    later: float


def with_drafted(
    values: LeagueValues,
    drafted: Mapping[str, DraftedRookie],
    outlooks: Mapping[str, PlayerOutlook],
) -> LeagueValues:
    """A league's values with each rookie who has yet to play an NFL game counting, after
    this season, what the pick he was taken with is worth.

    A player has no points a game until he plays, so without this a rookie taken with the
    first pick would count nothing the day after the draft, though the pick counted its whole
    worth the day before. One with no projection at all is left out of the values, so he is
    added from his outlook in `outlooks`, counting nothing this season. One who has played a
    game is valued as any other player. Only where the later seasons are counted, and all of
    them: a pick's worth is for a whole career.
    """
    if not values.counts_later or values.later_cap is not None or not drafted:
        return values
    found = [
        replace(value, later=rookie.later, seasons=None, drafted=rookie.pick)
        if (rookie := drafted.get(value.player_id)) is not None and value.outlook.games == 0
        else value
        for value in values.values
    ]
    valued = {value.player_id for value in found}
    for player_id, rookie in drafted.items():
        outlook = outlooks.get(player_id)
        if player_id in valued or outlook is None or outlook.games:
            continue
        if outlook.position not in values.replacements:
            continue
        found.append(PlayerValue(outlook, 0.0, 0, 0.0, later=rookie.later, drafted=rookie.pick))
    return replace(values, values=tuple(sorted(found, key=_best_first)))


def _comeback(found: Return | None, weeks: Sequence[int]) -> Comeback | None:
    """When a player on injured reserve may be back, and his chance to be by the last of
    `weeks`. None for a player not on it."""
    if found is None or not weeks:
        return None
    return Comeback(found.earliest, found.by(weeks[-1]))


def _startable(slots: Iterable[str]) -> set[str]:
    return {position for slot in slots for position in _valued_positions(slot)}


def _point_levels(
    slots: Sequence[str], teams: int, found: Iterable[SeasonPoints], counts: Sequence[float]
) -> dict[str, Replacement]:
    """The replacement player at each position by points over the weeks, each week counting for
    what `counts` gives."""
    by_position = _by_position(
        found,
        _startable(slots),
        lambda item: sum(
            count * points for count, points in zip(counts, item.expected, strict=True)
        ),
    )
    return replacement_levels(slots, teams, by_position)


def _rate_levels(
    slots: Sequence[str], teams: int, found: Iterable[SeasonPoints]
) -> dict[str, Replacement]:
    """The replacement player at each position by points a game, which later seasons go by."""
    by_position = _by_position(found, _startable(slots), lambda item: item.rate)
    return replacement_levels(slots, teams, by_position)


def _with_later(found: PlayerValue, replacement: Replacement, later: Later) -> PlayerValue:
    """A player's value with what he adds after this season, over a replacement player whose
    points are points a game. Left as it is without an age, or a curve at his position."""
    age, curve = later.ages.get(found.player_id), later.curves.get(replacement.position)
    if age is None or curve is None:
        return found
    worth = later_value(found.rate, age, curve, replacement.points, later)
    return replace(found, later=worth.points, seasons=worth.seasons)


def _best_first(found: PlayerValue) -> tuple[float, str, str]:
    return -found.total, found.outlook.name, found.player_id
