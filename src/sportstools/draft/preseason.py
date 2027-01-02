"""What each player is worth in a draft held before its season begins (#331), and what one with
no game to go by is expected to score in a draft held just after (#612).

The league's own values go by the projections, which before a season rest on a player's last
games: a rookie has none, and a player who missed the season has little to go by. So until the
season's first game kicks off, the draft board ranks players by values of its own. They are
worked out as `values/worth.py` works out the league's, from the same scoring, starting slots
and number of teams, and differ in what each player is expected to score:

- A quarterback, running back, receiver or tight end scores what `forecast.py` says, for every
  week the league plays in which his team does. The forecast is at half a point a catch. It is
  put in the league's scoring by what the league paid for the player's last three seasons,
  against half a point a catch, held towards what it paid everyone at his position.
- A kicker, a team defence and an individual defender score what the projections give them in an
  average game, one with no NFL team as if he had one. The projections already hold a kicker
  near the average one, as little of a kicker's difference lasts to the next season.

In a redraft league that is all: a player's value is his points over the replacement player's.
In a dynasty league, a startup and a yearly draft alike, what he adds in the five seasons after
this one is counted too, and this season counts nothing, not less, for a player who would not
start in it. A rookie and a veteran stand on one scale in both.

A kicker or a defence past the ones the league starts goes after every other player: nobody
drafts a second one while others are left, though he is close to the replacement player.

An injury is shown beside a player. Sleeper moves one who is ruled out to the back of his team's
depth chart. He is forecast as if he were fit: moved up the chart past the team-mates he is
forecast to outscore, as far as the first he is not. In the last weeks before the season he keeps
the share of that which such players went on to score, and his team-mates go by the chart as it
stands. The seasons after this one count him as fit, but for a lesser player on reserve.

Once the season has begun the board goes by the league's values, which need games. Until his NFL
team's first game of the season is in the statistics, a player with none in them, this season or
last, is set among the others there by the forecast (`unplayed`). The values count a player as if
he played every game he is not ruled out of, and the forecast is in points a game his team plays.
So it is divided by the share of their team's games that players at his position and age go on to
play, the availability of `values/curves.py`.

The league's values, and the trade analyzer that goes by them, are as they were: only the board
uses these.
"""

import math
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date, timedelta

from sportstools.draft.forecast import (
    FITTED,
    ROOKIE_AGE,
    SEASON_WEIGHTS,
    SEASONS_AHEAD,
    UNDRAFTED,
    USUAL_AGE,
    Candidate,
    Listed,
    PlayedSeason,
    places,
)
from sportstools.draft.forecast import POSITIONS as FORECAST
from sportstools.lineup.playoffs import last_week
from sportstools.projections.history import Drafted, PastSeasons, SeasonTotal
from sportstools.projections.models import KICKER, TEAM_DEFENCE, Schedule
from sportstools.projections.outlook import RULED_OUT, PlayerOutlook
from sportstools.sleeper.models import League, Player, ScoringSettings
from sportstools.values.ages import HALF_PPR, SEASON_START, season_games
from sportstools.values.curves import fitted_curves
from sportstools.values.worth import (
    Later,
    LeagueValues,
    PlayerValue,
    Replacement,
    later_value,
    replacement_levels,
)
from sportstools.waivers.pool import startable_positions
from sportstools.weekly import Week, is_dynasty, season_ages, season_begun

# The positions a second player at which goes after every other player.
ONE_ONLY = (KICKER, TEAM_DEFENCE)

# A player who adds less than this many points in all, this season and the later ones counted, is
# worth next to nothing, and his total says nothing of him beside another such player.
LITTLE = 5.0

# How long before the season's first game an injury counts, and Sleeper's depth charts are used as
# they stand. Before that a player may well be back in time, as one hurt in training camp, and a
# tag may be left from the season before.
NEAR = timedelta(days=21)

# The share of his forecast for the season that a player who is ruled out as it opens keeps, by
# how he is: what those at every position who were forecast to score 4 or more a game went on to
# score, out, doubtful or suspended from 2010 to 2025 and on reserve from 2021 to 2025. In the
# five seasons before those a player on reserve came back less, and the owner chose the later.
OUT_KEEPS = 0.54
RESERVE_KEEPS = 0.29

# The statuses that rule a player out for a while. Any other that rules him out is a reserve list.
FOR_A_WHILE = frozenset({"out", "doubtful", "sus", "cov"})

# What a player on reserve adds in later seasons counts for nothing where he would be forecast
# this many points a game or fewer, at half a point a catch, if he were fit, in full from the
# second figure on, and in proportion between them. Few of the lesser ones added anything again,
# and three of the seven said 8 or more did. Where it ends is a judgement.
RESERVE_LATER = (6.0, 10.0)

# How many points at half a point a catch at his position's rate are mixed into what the
# league's scoring made of a player's own statistics.
SCORING_HELD = 50.0


@dataclass(frozen=True)
class Preseason:
    """What the values of a draft held before its season rest on."""

    # The season drafted for.
    season: int
    # The pick each player in his first season was taken with in the NFL draft, by Sleeper id.
    # None for one nobody drafted.
    rookies: Mapping[str, int | None] = field(default_factory=dict)
    # Those of them whose NFL draft is not known yet, who count as not drafted.
    unknown: frozenset[str] = frozenset()
    # Whether the season's schedule has been read, so that each team's bye is known. It has not
    # been before it is out, or for a league still read with the season that is over.
    scheduled: bool = True


@dataclass(frozen=True)
class Unplayed:
    """The players a draft board ranks by the forecast once its season has begun: see
    `unplayed`."""

    # What each is forecast to score in a game he plays, by Sleeper id.
    rates: Mapping[str, float] = field(default_factory=dict)
    # As in `Preseason`.
    rookies: Mapping[str, int | None] = field(default_factory=dict)
    unknown: frozenset[str] = frozenset()


def draft_season(context: Week, league: League, values: LeagueValues) -> int:
    """The season a league's draft is held for: its own, or the one to come once its `values`
    count nothing of its own any more."""
    ended = values.ended
    return max(int(league.season), context.season if ended is None else ended.season + 1)


@dataclass(frozen=True)
class _Calendar:
    """The weeks a league plays, and what each counts for."""

    schedule: Schedule
    season: int
    weeks: Sequence[int]
    weights: Mapping[int, float]

    @property
    def scheduled(self) -> bool:
        return any(self.schedule.has_games(self.season, week) for week in self.weeks)

    def games(self, team: str | None) -> float:
        """How many of the weeks a player plays, each at its weight: all but his team's bye.
        One week is taken off where the bye is not known, as for a player with no team."""
        whole = sum(self.weights.get(week, 1.0) for week in self.weeks)
        if team is None or not self.scheduled:
            return whole * (1 - 1 / len(self.weeks)) if len(self.weeks) > 1 else whole
        return sum(
            self.weights.get(week, 1.0)
            for week in self.weeks
            if self.schedule.game_for(self.season, week, team) is not None
        )


def _calendar(context: Week, league: League, values: LeagueValues, season: int) -> _Calendar:
    # Values with no week left are those of a season that is over.
    weeks = values.weeks or tuple(range(1, last_week(league) + 1))
    return _Calendar(context.projector.dataset.schedule, season, weeks, values.weights or {})


def _line(total: SeasonTotal, position: str) -> dict[str, float]:
    """A season's statistics, with the receptions some leagues pay his position more for."""
    return {**total.stats, f"bonus_rec_{position.lower()}": total.stats.get("rec", 0.0)}


def _played(
    totals: Iterable[SeasonTotal], position: str, season: int
) -> tuple[PlayedSeason | None, ...]:
    """A player's seasons before `season` as the forecast reads them."""
    by_season = {total.season: total for total in totals}
    found: list[PlayedSeason | None] = []
    for back, _ in enumerate(SEASON_WEIGHTS, start=1):
        total = by_season.get(season - back)
        found.append(
            None
            if total is None
            else PlayedSeason(
                HALF_PPR.points(_line(total, position)),
                total.games,
                season_games(total.season),
                total.team,
            )
        )
    return tuple(found)


def _age(player: Player, season: int, *, rookie: bool) -> float:
    """A player's age as the season starts, in years."""
    if player.birth_date is not None:
        return (date(season, *SEASON_START) - player.birth_date).days / 365.25
    if player.age is not None:
        return float(player.age)
    return ROOKIE_AGE if rookie else USUAL_AGE


def _candidate(
    player: Player, totals: Sequence[SeasonTotal], drafted: Drafted | None, season: int
) -> Candidate | None:
    """A player as the forecast reads him. None for one who has most likely stopped playing,
    which Sleeper's list does not say: he has no NFL team and did not play last season, or he
    came into the NFL before the seasons read, played in none of them and has no place on a
    depth chart. Sleeper goes on naming a team for some players years after they stopped."""
    position = str(player.position)
    played = _played(totals, position, season)
    if player.team is None and played[0] is None:
        return None
    came = player.years_exp if drafted is None else season - drafted.year
    if (
        came is not None
        and came >= len(SEASON_WEIGHTS)
        and not any(played)
        and player.depth_chart_order is None
    ):
        return None
    # One of whom nothing says when he came is not taken for a rookie, as in the fit.
    years = len(SEASON_WEIGHTS) if came is None else max(came, 0)
    pick = drafted.pick if drafted is not None else None
    return Candidate(
        position,
        played,
        UNDRAFTED if pick is None else pick,
        years,
        _age(player, season, rookie=years == 0 and not any(played)),
        player.team,
    )


def _is_ruled_out(player: Player) -> bool:
    return (player.injury_status or "").casefold() in RULED_OUT


def _is_on_reserve(player: Player) -> bool:
    return _is_ruled_out(player) and (player.injury_status or "").casefold() not in FOR_A_WHILE


def _listed(found: Mapping[str, Candidate], players: Mapping[str, Player]) -> dict[str, Listed]:
    """The candidates Sleeper's depth charts list at their own position. It lists some at
    another's, as a receiver who returns kicks, and such a place says nothing of theirs."""
    listed = {}
    for player_id, candidate in found.items():
        player = players[player_id]
        if (
            player.team is not None
            and player.depth_chart_order is not None
            and player.depth_chart_position == candidate.position
        ):
            listed[player_id] = Listed(
                candidate.position,
                player.team,
                player.depth_chart_order,
                FITTED[candidate.position].points(candidate),
                hurt=_is_ruled_out(player),
            )
    return listed


def _is_near(context: Week, season: int) -> bool:
    """Whether the season's first game is at most `NEAR` away, as far as its schedule is out."""
    return any(
        game.season == season and game.kickoff is not None and game.kickoff - context.now <= NEAR
        for game in context.projector.dataset.schedule.games
    )


def _scales(
    found: Mapping[str, Candidate],
    totals: Mapping[str, Sequence[SeasonTotal]],
    scoring: ScoringSettings,
    season: int,
) -> tuple[dict[str, float], dict[str, float]]:
    """What the league pays for each point at half a point a catch: by position, and for each
    player, held towards his position's by `SCORING_HELD` points."""
    sums: dict[str, tuple[float, float]] = {}
    positions: defaultdict[str, list[float]] = defaultdict(lambda: [0.0, 0.0])
    for player_id, candidate in found.items():
        paid = half = 0.0
        for total in totals.get(player_id, ()):
            back = season - total.season
            if 1 <= back <= len(SEASON_WEIGHTS):
                line, weight = _line(total, candidate.position), SEASON_WEIGHTS[back - 1]
                paid += weight * scoring.points(line)
                half += weight * HALF_PPR.points(line)
        sums[player_id] = (paid, max(half, 0.0))
        positions[candidate.position][0] += paid
        positions[candidate.position][1] += max(half, 0.0)
    usual = {
        position: max(paid / half, 0.0) if half else 1.0
        for position, (paid, half) in positions.items()
    }
    return usual, {
        player_id: max(
            (paid + SCORING_HELD * usual[found[player_id].position]) / (half + SCORING_HELD), 0.0
        )
        for player_id, (paid, half) in sums.items()
    }


def _projected(values: LeagueValues) -> list[tuple[PlayerOutlook, float]]:
    """The kickers, team defences and individual defenders with their points in an average game."""
    return [
        (value.outlook, value.rate)
        for value in values.values
        if value.outlook.position not in FORECAST
    ]


@dataclass(frozen=True)
class _Forecast:
    """The quarterbacks, running backs, receivers and tight ends, forecast for a league."""

    candidates: Mapping[str, Candidate]
    # What the league pays for a point at half a point a catch, by position.
    scales: Mapping[str, float]
    # Each player's points a team game in the league's scoring.
    points: Mapping[str, float]
    # The same if nobody were hurt, which the seasons after this one go by.
    if_fit: Mapping[str, float]
    # The share of what he adds in later seasons that counts, for each player on reserve as the
    # season comes near. All of it does for everyone else.
    later_counts: Mapping[str, float]

    def later(self, player_id: str, starters: int, seasons: int) -> float:
        """What a player adds in the seasons after this one, in a league that starts `starters`
        players at his position."""
        candidate = self.candidates[player_id]
        # The fit is at half a point a catch, so the points go in and what comes out goes back
        # at the position's scale. What the league pays him beside others there stays in.
        scale = self.scales[candidate.position]
        if not scale:
            return 0.0
        points = self.if_fit[player_id] / scale
        added = FITTED[candidate.position].added_later(points, candidate, starters)
        return self.later_counts.get(player_id, 1.0) * scale * math.fsum(added[:seasons])


def _reserve_later(points: float) -> float:
    """The share of what a player on reserve adds in later seasons that counts, by the points a
    game he would be forecast at half a point a catch if he were fit."""
    nothing, whole = RESERVE_LATER
    return min(max((points - nothing) / (whole - nothing), 0.0), 1.0)


def _forecast(
    context: Week, league: League, past: PastSeasons, positions: Iterable[str], season: int
) -> _Forecast:
    startable = frozenset(positions) & frozenset(FORECAST)
    found = {}
    for player_id, player in context.players.items():
        if player.position in startable:
            candidate = _candidate(
                player, past.totals.get(player_id, ()), past.drafted.get(player_id), season
            )
            if candidate is not None:
                found[player_id] = candidate
    usual, scales = _scales(found, past.totals, league.scoring, season)

    def at_half(placed: Mapping[str, int]) -> dict[str, float]:
        """Each player's points a game at half a point a catch."""
        return {
            player_id: FITTED[candidate.position].points(
                replace(candidate, place=placed.get(player_id))
            )
            for player_id, candidate in found.items()
        }

    def paid(points: Mapping[str, float]) -> dict[str, float]:
        """The same in the league's scoring."""
        return {player_id: scales[player_id] * points[player_id] for player_id in points}

    listed = _listed(found, context.players)
    fit = at_half(places(listed, as_if_fit=True))
    if_fit = paid(fit)
    if not _is_near(context, season):
        return _Forecast(found, usual, if_fit, if_fit, {})
    ruled_out = {key for key in found if _is_ruled_out(context.players[key])}
    on_reserve = {key for key in ruled_out if _is_on_reserve(context.players[key])}
    now = paid(at_half(places(listed))) | {
        key: if_fit[key] * (RESERVE_KEEPS if key in on_reserve else OUT_KEEPS) for key in ruled_out
    }
    later_counts = {key: _reserve_later(fit[key]) for key in on_reserve}
    return _Forecast(found, usual, now, if_fit, later_counts)


def _rookies(
    candidates: Mapping[str, Candidate], past: PastSeasons
) -> tuple[dict[str, int | None], frozenset[str]]:
    """The rookies among them, each with his NFL pick, and those whose NFL draft is not known."""
    picks = {
        player_id: None if (drafted := past.drafted.get(player_id)) is None else drafted.pick
        for player_id, candidate in candidates.items()
        if candidate.is_rookie
    }
    return picks, frozenset(player_id for player_id in picks if player_id not in past.drafted)


def unplayed(context: Week, league: League) -> Unplayed:
    """The players the league's values have no game to go by for, in a season that has begun,
    each at what the forecast says he scores in a game he plays. Nobody before it has.

    The forecast holds for a player until the statistics have a game of his NFL team's this
    season. From then on he has a value once he has played himself. The seasons before are read
    only while there is such a player.
    """
    season, logs = context.season, context.projector.dataset.logs
    if not season_begun(context, season):
        return Unplayed()
    opened = {log.team for found in logs.values() for log in found if log.season == season}
    waiting = [
        player_id
        for player_id, player in context.players.items()
        if player.team is not None and player.team not in opened and player_id not in logs
    ]
    if not waiting:
        return Unplayed()
    past = context.history(season)
    forecast = _forecast(context, league, past, startable_positions(league), season)
    curves = fitted_curves()
    found = {key: forecast.candidates[key] for key in waiting if key in forecast.candidates}
    rates = {}
    for player_id, candidate in found.items():
        # The values leave out the weeks a player who is ruled out misses.
        hurt = _is_ruled_out(context.players[player_id])
        points = (forecast.if_fit if hurt else forecast.points)[player_id]
        *_, availability = curves[candidate.position].step(int(candidate.age) - 1)
        rates[player_id] = points / availability
    return Unplayed(rates, *_rookies(found, past))


def _outlook(player: Player) -> PlayerOutlook:
    return PlayerOutlook(
        player.player_id,
        player.name,
        position=player.position,
        team=player.team,
        injury_status=player.injury_status,
        unsigned=player.team is None,
    )


def _board_order(
    found: PlayerValue, levels: Mapping[str, Replacement]
) -> tuple[bool, float, float, str, str]:
    """The most valuable first, then those worth next to nothing by how near they come this
    season to the replacement player at their position. The kickers and defences nobody would
    start are last.

    In a dynasty league a defender a little worse than the replacement player adds nothing at
    all, and hundreds of players at the other positions add a point or two in later seasons, so
    by the total alone he would come after every one of them."""
    position = str(found.outlook.position)
    over = found.points - levels[position].points
    spare = position in ONE_ONLY and over <= 0
    total = found.total if found.total >= LITTLE else 0.0
    return spare, -total, -over, found.outlook.name, found.player_id


def _levels(
    slots: Sequence[str],
    teams: int,
    rated: Iterable[tuple[PlayerOutlook, float]],
    calendar: _Calendar,
) -> dict[str, Replacement]:
    """The replacement player at each position, from every player's points a game. Where the
    league starts every kicker or defence there is, he is as good as the last of them: with
    nothing to replace one by, each would be worth his whole season and go in the first
    rounds."""
    scored: defaultdict[str, list[float]] = defaultdict(list)
    for outlook, rate in rated:
        scored[str(outlook.position)].append(rate * calendar.games(outlook.team))
    levels = replacement_levels(slots, teams, scored)
    for position in ONE_ONLY:
        level, there = levels.get(position), scored.get(position, ())
        if level is not None and there and level.starters >= len(there):
            levels[position] = replace(level, points=min(there))
    return levels


def _valued(
    points: Mapping[str, tuple[PlayerOutlook, float]],
    levels: Mapping[str, Replacement],
    calendar: _Calendar,
) -> list[PlayerValue]:
    found = []
    for outlook, rate in points.values():
        games = calendar.games(outlook.team)
        level = levels[str(outlook.position)].points
        found.append(PlayerValue(outlook, rate * games, round(games), level, rate))
    return found


def preseason_values(
    context: Week, league: League, values: LeagueValues
) -> tuple[LeagueValues, Preseason | None]:
    """The values a league's draft board ranks players by: until the first game of the season
    drafted for kicks off, the board's own, with what they rest on. They keep the weeks, the
    teams, the kickers and the defences of the league's own `values`, which are used as they
    are from then on, with the players of `unplayed` among them."""
    season = draft_season(context, league, values)
    if season_begun(context, season):
        return values, None
    past = context.history(season)
    calendar = _calendar(context, league, values, season)
    slots, startable = league.roster_slots.starting, frozenset(values.replacements)
    forecast = _forecast(context, league, past, startable, season)
    players = {
        player_id: (_outlook(context.players[player_id]), points)
        for player_id, points in forecast.points.items()
    } | {outlook.player_id: (outlook, rate) for outlook, rate in _projected(values)}
    levels = _levels(slots, values.teams, players.values(), calendar)
    found = _valued(players, levels, calendar)
    ahead = 0
    if is_dynasty(league):
        cap = context.later_cap
        ahead = SEASONS_AHEAD if cap is None else min(cap, SEASONS_AHEAD)
        # How many start at a position goes by the same points as what they add later does, so
        # that an injury now does not move a flex slot from one position to another for years.
        fit = players | {key: (players[key][0], rate) for key, rate in forecast.if_fit.items()}
        usual = _levels(slots, values.teams, fit.values(), calendar)
        starting = {at: replace(one, starters=usual[at].starters) for at, one in levels.items()}
        found = _with_later(context, found, forecast, starting, calendar, ahead)
    board = LeagueValues(
        tuple(calendar.weeks),
        values.teams,
        tuple(sorted(found, key=lambda one: _board_order(one, levels))),
        levels,
        counts_later=ahead > 0,
        later_cap=ahead or None,
        teams_left=values.teams_left,
        weights=values.weights,
        unread_week=values.unread_week,
    )
    return board, Preseason(season, *_rookies(forecast.candidates, past), calendar.scheduled)


def _with_later(  # noqa: PLR0913, PLR0917 - what `preseason_values` has worked out, passed on
    context: Week,
    found: Sequence[PlayerValue],
    forecast: _Forecast,
    levels: Mapping[str, Replacement],
    calendar: _Calendar,
    ahead: int,
) -> list[PlayerValue]:
    """A dynasty league's values with what each player adds in the `ahead` seasons after this
    one. This season counts nothing for a player worth less than the replacement player, whom
    his team would not start."""
    later = Later(
        calendar.season,
        season_ages(context.players, calendar.season),
        fitted_curves(),
        ahead,
    )
    games = calendar.games(None)
    valued = []
    for value in found:
        position, worth = str(value.outlook.position), None
        level = levels[position]
        if value.player_id in forecast.candidates:
            worth = forecast.later(value.player_id, level.starters, ahead)
        elif (curve := later.curves.get(position)) is not None and (
            age := later.ages.get(value.player_id)
        ) is not None:
            worth = later_value(value.rate, age, curve, level.points / games, later).points
        valued.append(replace(value, replacement=min(level.points, value.points), later=worth))
    return valued
