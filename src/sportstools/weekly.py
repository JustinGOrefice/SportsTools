"""One week's work for a set of leagues: the outlooks, the start/sit calls, the waiver targets,
the player values, a trade's worth, the alerts on the lineups as they are set, the chance to
win each matchup, the chance to win each title and what rides on each game.

The command line and the web service both call these, so each shows the same answers.
"""

import logging
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from contextlib import suppress
from dataclasses import dataclass, replace
from datetime import datetime, timedelta

from sportstools.bets.models import Bet
from sportstools.exposure.tally import Exposure, tally
from sportstools.lineup import guillotine, matchup_report, playoffs_report
from sportstools.lineup.advice import Status, advise, classify
from sportstools.lineup.alerts import (
    AlertReport,
    GameWeek,
    TeamAlerts,
    has_lineup_players,
    in_playoffs,
    league_over,
    no_game,
    team_alerts,
    why_empty,
    why_over,
)
from sportstools.lineup.best_ball import BestBallSurvival, best_ball, best_ball_survival, pool
from sportstools.lineup.freshness import DEFAULT_STATUS_MAX_AGE, DataAge
from sportstools.lineup.matchup import (
    Counted,
    MatchupOutlook,
    OtherWeek,
    Side,
    assess,
    gap,
    side,
)
from sportstools.lineup.matchup_report import MatchupReport, TeamMatchup
from sportstools.lineup.playoffs import (
    EVERY_WEEK,
    FINAL_WEEK,
    Duel,
    Out,
    TeamWeeks,
    has_lost,
    last_playoff_week,
    last_week,
    place_weeks,
    reseeded_odds,
    round_chance,
    round_weeks,
    scored,
    settled,
    third_place,
    title_odds,
    title_path,
)
from sportstools.lineup.playoffs_report import (
    LastTeam,
    MatchScore,
    PlayoffOutlook,
    PlayoffRace,
    PlayoffsReport,
    TeamPlayoffs,
)
from sportstools.lineup.race import (
    Game,
    RaceWeek,
    Record,
    Score,
    finish_chances,
    median_chance,
    past_reach,
    race_odds,
    seeded_in_order,
    seeded_title,
    seeds,
)
from sportstools.lineup.report import Report, TeamAdvice, notes_for, source_note
from sportstools.lineup.survival import (
    Survival,
    SurvivalOutlook,
    assess_survival,
    survival_chance,
    survival_odds,
    week_weights,
)
from sportstools.places import Places
from sportstools.projections.history import PastSeasons
from sportstools.projections.models import Schedule
from sportstools.projections.nflverse import NflverseError
from sportstools.projections.outlook import PlayerOutlook, Projector, with_played
from sportstools.review.draft_review import is_rookie_draft
from sportstools.review.today import Today, league_today
from sportstools.review.transactions import league_transactions
from sportstools.sleeper import SleeperClient, SleeperError, SleeperNotFoundError
from sportstools.sleeper.lineup import (
    UNKNOWN_SLOT,
    LeagueLineup,
    LineupPlayer,
    TeamLineup,
    build_lineup,
    fetch_lineups,
    find_opponent,
    find_roster,
)
from sportstools.sleeper.models import (
    DYNASTY_LEAGUE_TYPE,
    EMPTY_SLOT,
    NO_OFFSEASON_ADDS,
    POSTSEASON,
    PRESEASON,
    REGULAR_SEASON,
    RESEEDED,
    TWO_WEEK_FINAL,
    TWO_WEEK_ROUNDS,
    BracketMatch,
    Draft,
    DraftPick,
    League,
    LeagueSettings,
    Matchup,
    NflState,
    Player,
    Roster,
    User,
)
from sportstools.trades.analysis import (
    Limits,
    Trade,
    TradeError,
    analyze_trade,
    find_player,
    members,
)
from sportstools.trades.picks import Giver, find_pick, names_pick
from sportstools.trades.report import TradeReport, no_verdict
from sportstools.values.ages import age_on
from sportstools.values.curves import fitted_curves
from sportstools.values.picks import (
    DraftStandings,
    LeaguePicks,
    RookiePick,
    TeamPicks,
    capped,
    league_picks,
    value_picks,
)
from sportstools.values.report import (
    TeamValues,
    ValuesReport,
    estimates_note,
    nothing_left,
    seasons_label,
)
from sportstools.values.rookies import pick_worths
from sportstools.values.worth import (
    DraftedRookie,
    Ended,
    Later,
    LeagueValues,
    later_alone,
    later_values,
    league_values,
    with_drafted,
)
from sportstools.waivers.history import past_claims, priority
from sportstools.waivers.pool import (
    budget_left,
    free_agents,
    open_spots,
    reserve_spots,
    rival_budget,
    rostered,
    unqualified,
)
from sportstools.waivers.report import (
    KEEPER_TYPES,
    TeamWaivers,
    WaiverReport,
    after_draft,
    closed,
    footnotes_for,
    later_only,
    may_wait,
    no_date,
    no_draft,
    no_moves,
    roster_locked,
    roster_will_lock,
)
from sportstools.waivers.returns import INJURED_RESERVE, Return, expected_return, off_reserve
from sportstools.waivers.stashes import find_stashes
from sportstools.waivers.tags import lapsed
from sportstools.waivers.targets import (
    CUT_WAIVERS,
    TRENDING_HOURS,
    WaiverAdvice,
    WeekOutlooks,
    find_targets,
    has_players,
    horizon,
    season_ended,
    without_players,
)

logger = logging.getLogger(__name__)

# The latest week of an NFL regular season.
LAST_WEEK = 18

# Why no week is looked at once a season is over and the next is not in sight.
NO_WEEK_LEFT = ", so there is no week left to look at."

# Reads a season's schedule, apart from the statistics, which a new season has none of yet.
# Raises NflverseError.
ReadSchedule = Callable[[int], Schedule]

# What a keeper league is told once nothing is left to count of its season.
ONLY_DYNASTY = "Only a dynasty league counts the seasons after it."

# The youngest age taken as a player's own. A younger one comes from a wrong birth date or
# age, and is treated as unknown.
YOUNGEST_PLAYER = 18

# How many of Sleeper's most-added players are asked for. Many are taken in any one league.
TRENDING_LIMIT = 50

# The most rounds a bracket can have and play the same games re-seeded or not: semifinals
# and a final.
SAME_RESEEDED = 2


@dataclass(frozen=True)
class Week:
    """What the commands that look at one week share."""

    client: SleeperClient
    user: User
    projector: Projector
    players: Mapping[str, Player]
    season: int
    week: int
    now: datetime
    # How old the injury statuses may be before the start/sit calls show them as out of date.
    status_max_age: timedelta = DEFAULT_STATUS_MAX_AGE
    # The most seasons after this one a dynasty league's values count. None: as many as
    # each player is projected to play.
    later_cap: int | None = None
    # Whether the regular season is over, so that no week of it is left to count. `week` is
    # then its last one, before which the players' games give what they score.
    over: bool = False
    # Whether the season has yet to begin, so that `week` is its week 1 and a player may be
    # signed before it.
    ahead: bool = False
    # Reads what is known of the players before a season, which only a draft held before one
    # needs. Unless one is given, nothing is known of them.
    history: Callable[[int], PastSeasons] = PastSeasons
    # The week it is, where `week` may be a later one that was asked for. None: `week` itself.
    current: int | None = None

    @property
    def this_week(self) -> int:
        """The week it is, whichever later one is looked at."""
        return self.week if self.current is None else self.current

    @property
    def shown(self) -> int | None:
        """The week a report on the values or a trade is headed with. None once the season
        is over."""
        return None if self.over else self.week

    def game_week(self) -> GameWeek:
        """The week as the lineup alerts check it: its games, without projections."""
        return GameWeek(
            self.projector.dataset.schedule, self.season, self.week, self.now, self.current
        )

    @property
    def season_notes(self) -> tuple[str, ...]:
        """What every report of the week that rests on its projections says of them all."""
        return self.projector.season_notes(self.season)


# The leagues a command looks at, each part with the week that its leagues count from. There is one
# part, but between seasons, when the leagues of the next season come first, then those of the one
# that is over.
type Parts = Sequence[tuple[Week, Sequence[LeagueLineup]]]


@dataclass(frozen=True)
class PastWeek:
    """A week, or a whole season, that is over, so its lineups are not looked at."""

    season: int
    # None when the whole season is over.
    week: int | None
    # Why it is not looked at, without where to look back at it.
    reason: str

    @property
    def review(self) -> str:
        """The command that grades the lineups set in it. A page links to its review."""
        if self.week is None:
            return f"`sportstools review --season {self.season}` grades the lineups you set in it."
        return (
            f"`sportstools review --week {self.week}` grades the lineup you set in week "
            f"{self.week}."
        )


@dataclass(frozen=True)
class WeekNow:
    """The regular-season week it is, which the weekly commands look at unless told another."""

    season: int
    week: int
    # Whether the season has yet to begin, so that this is its week 1 and the season before
    # is the last one played.
    ahead: bool = False


def week_now(  # noqa: PLR0911 - one return for each place in the NFL's year
    state: NflState, schedule: ReadSchedule
) -> WeekNow | PastWeek:
    """The regular-season week it is, week 1 of a season yet to begin, or the season that is
    over when there is no week to look at.

    Sleeper's week is read only while its season type says the regular season is on. After
    it the week could be any number, week 1 again among them, which would put today's
    lineups in games that are over. In the offseason Sleeper's leagues, and in time its own
    season, move on to the next one, whose week 1 is looked at once its schedule is out.

    Sleeper documents three season types. Any other is read through the schedule, whatever
    word Sleeper uses between seasons. Regular with a week from 1 to 18, pre, and post until
    Sleeper's leagues move on, are taken at their word without it: Sleeper is taken to say
    regular with such a week only from the regular season's week 1 until it leaves week 18,
    pre only while the next season, its own or its leagues', has its schedule out and has
    yet to begin, and post only while the season it gives is the one just played.

    `schedule` is read only when what Sleeper says does not settle it, so no week of the
    regular season waits for it. Raises NflverseError when it is needed and cannot be read.
    """
    season = int(state.season)
    if state.season_type == REGULAR_SEASON and 1 <= state.week <= LAST_WEEK:
        return WeekNow(season, state.week)
    latest = max(season, int(state.current_league_season))
    if state.season_type == PRESEASON:
        return WeekNow(latest, 1, ahead=True)
    if state.season_type == POSTSEASON and latest == season:
        return _season_over(season, NO_WEEK_LEFT)
    try:
        games = schedule(latest)
    except NflverseError:
        if latest == season:
            raise
        # Sleeper's season is over whatever becomes of the next one's schedule.
        unread = f", and the {latest} schedule cannot be read now, so there is no week to look at."
        return _season_over(season, unread)
    # A result past week 1 tells a season that is over from one yet to begin. In week 1
    # itself Sleeper may still say what it said before it.
    if latest == season and any(
        game.season == season and game.week > 1 and game.played for game in games.games
    ):
        return _season_over(season, NO_WEEK_LEFT)
    if games.has_games(latest, 1):
        return WeekNow(latest, 1, ahead=True)
    waiting = f", and there is no week to look at until the {latest} schedule is out."
    return _season_over(latest - 1, waiting)


def _season_over(season: int, rest: str) -> PastWeek:
    return PastWeek(season, None, f"the {season} regular season is over{rest}")


def no_leagues_yet(now: WeekNow | PastWeek, user: User) -> PastWeek | None:
    """The season before, for a user with no leagues in one yet to begin: it is the one to
    look back at. None once the season has begun."""
    if isinstance(now, PastWeek) or not now.ahead:
        return None
    return PastWeek(
        now.season - 1,
        None,
        f"the {now.season - 1} season is over, and {user.name} has no NFL leagues in "
        f"{now.season} yet.",
    )


@dataclass(frozen=True)
class Offseason:
    """The user's leagues between two seasons, by what is left to count in each."""

    # The season that is over.
    season: int
    # The next season's leagues, once it has a week 1 to count from. Empty until then.
    ahead: Sequence[League]
    # The dynasty leagues with no week to count from, whose values and trades count only the
    # seasons after the one that is over.
    kept: Sequence[League]
    # The other leagues of the season that is over, with nothing left to count. Empty once
    # the next season has a week 1.
    over: Sequence[League]
    # Why no week is looked at, until the next season has a week 1.
    past: PastWeek | None = None


def between(now: WeekNow | PastWeek) -> bool:
    """Whether one season is over and the next has not begun."""
    return isinstance(now, PastWeek) or now.ahead


def offseason(client: SleeperClient, user: User, now: WeekNow | PastWeek) -> Offseason:
    """The user's leagues between two seasons, which `now` has to be.

    A dynasty league renewed for the next season is read as the new league, where its trades
    and pickups are made from then on, and one not renewed yet as the season left it. Once
    the next season has a week 1, only the leagues not renewed for it are left without one.
    """
    season = now.season if isinstance(now, PastWeek) else now.season - 1
    last = client.leagues(user.user_id, str(season))
    following = client.leagues(user.user_id, str(season + 1))
    renewed = {league.previous_league_id for league in following}
    kept = [league for league in last if is_dynasty(league) and league.league_id not in renewed]
    if isinstance(now, WeekNow):
        return Offseason(season, following, kept, ())
    kept = [*(league for league in following if is_dynasty(league)), *kept]
    return Offseason(season, (), kept, [found for found in last if not is_dynasty(found)], now)


def is_dynasty(league: League) -> bool:
    """Whether a league's rosters carry over whole, so that the seasons to come count."""
    return league.settings.type == DYNASTY_LEAGUE_TYPE


def first_week(now: WeekNow | PastWeek, season: int) -> int:
    """The first week of a season that is not over: this one, or week 1 of a later season."""
    return now.week if isinstance(now, WeekNow) and season == now.season else 1


def week_over(now: WeekNow | PastWeek, season: int, week: int) -> PastWeek | None:
    """The week, or its season, when it is over. None for this week or a later one.

    Each lineup is read as it is set now, so an earlier week would put today's lineup in
    games that are over. The review grades the lineups that were set in them.
    """
    if isinstance(now, PastWeek) and season == now.season:
        return now
    if season < now.season:
        if isinstance(now, PastWeek):
            only = "a season that is over cannot be looked at"
        elif now.ahead:
            only = f"only the {now.season} season can be looked at"
        else:
            only = "only this season can be looked at"
        return PastWeek(
            season,
            None,
            f"the {season} season is over. Each lineup is read as it is set now, so {only}.",
        )
    first = first_week(now, season)
    if season == now.season and week < first:
        return PastWeek(
            season,
            week,
            f"week {week} of {season} is over. Each lineup is read as it is set now, so "
            f"only week {first} and later can be looked at.",
        )
    return None


def places(entry: LeagueLineup) -> dict[str, str]:
    """Where each of a team's players sits now: a starting slot, the bench, reserve or taxi."""
    lineup = entry.lineup
    if lineup is None:
        return {}
    spots = {item.player.player_id: item.slot for item in lineup.starters if item.player}
    for label, group in (("BN", lineup.bench), ("IR", lineup.reserve), ("TAXI", lineup.taxi)):
        spots.update({player.player_id: label for player in group})
    return spots


def roster_outlooks(context: Week, entry: LeagueLineup) -> list[PlayerOutlook]:
    """The outlook for each of a team's players this week."""
    return context.projector.outlooks(
        entry.league, places(entry), context.players, context.season, context.week
    )


def team_waivers(  # noqa: PLR0911 - one return for each reason there are no targets
    context: Week, entry: LeagueLineup, trending: Mapping[str, int]
) -> WaiverAdvice | None:
    """The waiver targets for a team. None when the user has no team in the league.

    Sleeper does not carry a move made between a league's championship and its renewal into
    the next season, so a league whose championship is over has none, with the reason. A
    dynasty league renewed for the next season lists stashes for the seasons to come until that
    season has a week 1, and its pickups from then on. Any renewed league whose team has
    players, a keeper league as well as a dynasty league, lists its moves once it takes adds,
    as `_draft_wait` reads that: not while its draft is under way, nor, where its settings are
    those of the leagues seen to take no add before their draft, once that draft has a date,
    until it is over. Where nothing shows whether it takes adds yet, its moves say so. A renewed
    team with no players is told it has none, in place of any line on the draft.

    While the season goes on only the weeks that may still bring the team first, second or third
    place are counted (`_team_weeks`). With none of them left, a dynasty team gets stashes for
    the seasons to come alone, and any other team no move, with the reason.
    """
    league, lineup = entry.league, entry.lineup
    if lineup is None:
        return None
    cutting = _guillotine_rosters(context, league)
    renewed = _renewed(context, league)
    if not renewed and (over := _championship_over(context, league, cutting)) is not None:
        playoffs = last_playoff_week(league.settings) is not None
        return season_ended(closed(over, int(league.season) + 1, championship=playoffs))
    wait = _draft_wait(context, league, lineup)
    if wait is not None and wait.closed:
        return season_ended(wait.line)
    caution = wait.line if wait is not None else None
    beyond = later_seasons(context, league)
    if renewed and beyond is not None:
        return _stashes(context, league, lineup, beyond, caution)
    ahead = _ahead(context, league, cutting)
    if not has_players(lineup):
        # Nothing is projected for a team that can claim nobody.
        cut = guillotine.is_cut(league, lineup)
        return without_players(ahead, CUT_WAIVERS) if cut else without_players(ahead)
    rosters = _rosters(context, league, cutting)
    mine = find_roster(rosters, context.user.user_id)
    counted = _team_weeks(context, league, rosters, mine, ahead)
    if counted.out is not None:
        return _when_out(context, league, lineup, rosters, counted.out)
    pool = free_agents(league, rosters, context.players)
    wanted = [*places(entry), *pool]
    if cutting is not None:
        # Every team's players too, for the chance that your team is still in each later week,
        # from the same runs of the projections.
        wanted = list(dict.fromkeys([*wanted, *sorted(rostered(rosters))]))
    weeks = [
        WeekOutlooks(
            week,
            {
                outlook.player_id: outlook
                for outlook in context.projector.outlooks(
                    league, wanted, context.players, context.season, week
                )
            },
        )
        for week in ahead
    ]
    first = _for_moves(context, league, _in_play(lineup), weeks[0].outlooks)
    weeks[0] = replace(weeks[0], outlooks=first)
    found = {week.week: week.outlooks for week in weeks}
    survival, unread_week = _still_in(context, league, rosters, found)
    weights = _weights(survival, mine, ahead)
    # A dynasty league's moves also count what the players are worth after this season.
    later = None
    if beyond is not None:
        values = team_values(context, entry).values
        later = values.later() if values is not None else None
    started = [
        player_id
        for player_id, outlook in weeks[0].outlooks.items()
        if classify(outlook, context.now) is Status.STARTED
    ]
    everyone = _movable(lineup)
    games, fetched = context.game_week(), context.client.players_as_of
    gone = lapsed(everyone, games, fetched)
    # Gone, too, by the time a pickup who has played this week can play again.
    brief = lapsed(everyone, games, fetched, played=True)
    # A tag that covers only a week that counts nothing, as on a bye in the playoffs, makes no room
    # for a pickup, though a claim that week still runs under it.
    no_room, no_room_late = (
        lapsed(everyone, games, fetched, played=played, idle=counted.idle)
        for played in (False, True)
    )
    advice = find_targets(
        lineup,
        pool,
        weeks,
        context.now,
        open_spots=open_spots(league, lineup),
        reserve_spots=reserve_spots(
            league,
            lineup,
            later=later,
            started=started,
            lapsed=no_room,
            brief=brief,
        ),
        brief=no_room_late,
        soon=brief,
        trending=trending,
        budget_left=budget_left(league, mine),
        rival_budget=rival_budget(league, rosters, mine),
        # A budget left after the league's last week is taken as worth nothing.
        last_run=_last_run(context, league, rosters),
        later=later,
        later_cap=context.later_cap,
        # The team's own players on injured reserve count from the week each may return too, and
        # those who come off its reserve list in full from the next week.
        returns=returning(context, wanted) | (leaving := off_reserve(lineup, ahead)),
        roster_limit=len(league.roster_slots.starting) + league.roster_slots.bench,
        past=past_claims(
            league_transactions(context.client, league, [context.week]), context.players
        ),
        priority=priority(rosters, mine),
        weights=weights,
        idle=counted.idle,
    )
    # A pickup listed who has played has to wait, so the tags gone by then count for the line.
    played = any(target.player.player_id in started for target in advice.targets)
    moving = [player for target in advice.targets for player in target.to_reserve]
    lapsing = brief if played else gone
    return replace(
        advice,
        caution=caution,
        lock=_reserve_lock(league, lineup, lapsing, moving=moving, played=played),
        lock_counted=all(
            player.player_id in leaving
            for player in _locking(league, lineup, lapsing, moving=moving)
        ),
        last_two=_last_two(context, league, rosters),
        unread_week=unread_week,
    )


def _movable(lineup: TeamLineup) -> tuple[LineupPlayer, ...]:
    """A team's players but for those on its taxi list: its starters, its bench and its
    reserve list."""
    starters = (item.player for item in lineup.starters if item.player)
    return (*starters, *lineup.bench, *lineup.reserve)


def _when_out(
    context: Week, league: League, lineup: TeamLineup, rosters: Sequence[Roster], out: Out
) -> WaiverAdvice:
    """What a team with no week left that counts gets while its league's season goes on, `out`
    saying what it can no longer do: in a dynasty league its stashes for the seasons to come,
    at the later values `values` shows, and in any other league no move."""
    if not is_dynasty(league):
        return season_ended(_for_keepers(league, no_moves(out)))
    ahead = _ahead(context, league)
    outlooks = _league_outlooks(context, league, _valued_players(context, league, rosters), ahead)
    values = _league_values(context, league, rosters, ahead, outlooks)
    games, everyone = context.game_week(), _movable(lineup)
    playing = _for_moves(context, league, _in_play(lineup), outlooks[0])
    started = [
        player_id
        for player_id, outlook in playing.items()
        if classify(outlook, context.now) is Status.STARTED
    ]
    counted = seasons_label(context.season, context.later_cap)
    advice = find_stashes(
        lineup,
        free_agents(league, rosters, context.players),
        values,
        later_only(out, counted),
        counted=counted,
        open_spots=open_spots(league, lineup),
        # A status that covers this week alone makes no room for the seasons to come.
        reserve_spots=reserve_spots(
            league, lineup, later=values.later(), started=started, between_seasons=True
        ),
        started=started,
        budget_left=budget_left(league, find_roster(rosters, context.user.user_id)),
        in_season=True,
    )
    # A pickup listed who has played has to wait, so the tags gone by then count for the line.
    played = any(
        classify(target.player, context.now) is Status.STARTED for target in advice.targets
    )
    gone = lapsed(everyone, games, context.client.players_as_of, played=played)
    return replace(advice, lock=_reserve_lock(league, lineup, gone, played=played))


def _for_keepers(league: League, line: str) -> str:
    """Why nothing counts for a team this season, and in a keeper league that the seasons after
    it do not either."""
    return f"{line} {ONLY_DYNASTY}" if league.settings.type in KEEPER_TYPES else line


def _reserve_lock(
    league: League,
    lineup: TeamLineup,
    lapsed: Collection[str] = (),
    *,
    moving: Iterable[LineupPlayer] = (),
    played: bool = False,
) -> str | None:
    """That Sleeper locks the team's roster, or soon will, for a player on its reserve list: one
    who no longer qualifies, or else one of `lapsed`, whose one-week status is gone before a claim
    for a pickup listed can run. The players `moving` there in the moves listed count with those
    on it. `played` says whether one of those pickups has played this week, and so has to wait.
    None where nobody is so."""
    if locking := unqualified(league, lineup):
        return roster_locked(locking)
    staying, going = (
        [player for player in players if player.player_id in lapsed]
        for players in (lineup.reserve, moving)
    )
    return roster_will_lock(staying, going, played=played) if staying or going else None


def _locking(
    league: League,
    lineup: TeamLineup,
    lapsed: Collection[str] = (),
    *,
    moving: Iterable[LineupPlayer] = (),
) -> list[LineupPlayer]:
    """The players `_reserve_lock` names: those on the reserve list who no longer qualify, or else
    those of `lapsed` on it or `moving` there."""
    if locking := unqualified(league, lineup):
        return list(locking)
    return [player for player in (*lineup.reserve, *moving) if player.player_id in lapsed]


def _guillotine_rosters(context: Week, league: League) -> Sequence[Roster] | None:
    """A league's rosters where it cuts a team each week, as the teams left are counted from
    them. None in any other league, whose rosters are not read for this."""
    return context.client.rosters(league.league_id) if league.is_guillotine else None


def _rosters(context: Week, league: League, read: Sequence[Roster] | None) -> Sequence[Roster]:
    """A league's rosters: those `_guillotine_rosters` has `read` already, or else read now."""
    return read if read is not None else context.client.rosters(league.league_id)


def _earliest_cut(context: Week, league: League) -> int | None:
    """The earliest week the first cut can be in, in a league that cuts a team each week, as
    `guillotine.earliest_cut` reads it from the week looked at and the schedule's games
    (`_played`). None in any other league."""
    return guillotine.earliest_cut(league, context.week, context.game_week().played)


def _open_week(context: Week, league: League, rosters: Sequence[Roster] | None) -> int:
    """The week the league's next lineups count in, as `guillotine.open_week` reads it: the
    week looked at, or the week of the next cut in a league that cuts a team each week where
    Sleeper has made a cut before its own week moves on."""
    earliest = _earliest_cut(context, league)
    return guillotine.open_week(league, context.week, rosters, earliest=earliest)


def _last_run(context: Week, league: League, rosters: Sequence[Roster]) -> bool:
    """Whether the week looked at is the league's last, so that a budget left after it is
    worth nothing: from the week the next lineups count in (`_open_week`)."""
    last = last_week(league, rosters, earliest=_earliest_cut(context, league))
    return _open_week(context, league, rosters) >= last


def _last_two(context: Week, league: League, rosters: Sequence[Roster]) -> int | None:
    """The week a league that cuts a team each week has its last two teams play, when it is
    the league's last week and the week looked at is that one. None otherwise."""
    found = guillotine.cuts(league, rosters, earliest=_earliest_cut(context, league))
    if found is None or found.end > FINAL_WEEK or not _last_run(context, league, rosters):
        return None
    return found.end


def _renewed(context: Week, league: League) -> bool:
    """Whether a league is the next season's, while the season before it is the one counted:
    a dynasty league renewed once its championship was over, before the next season has a
    week 1."""
    return int(league.season) > context.season


def renewals(context: Week, lineups: Sequence[LeagueLineup]) -> list[LeagueLineup]:
    """The lineups, with each dynasty league whose championship is over read as the league it
    was renewed as for the next season, where Sleeper keeps the moves made from then on.

    Sleeper lets a league be renewed as soon as its championship is over, which can be before
    the NFL's regular season is, so the next season's leagues are read then. Once the regular
    season is over the leagues come from `offseason`, which has read each one as the renewed
    league already.
    """
    if context.over:
        return list(lineups)
    done = {
        entry.league.league_id
        for entry in lineups
        if is_dynasty(entry.league)
        and not _renewed(context, entry.league)
        and _championship_over(context, entry.league) is not None
    }
    if not done:
        return list(lineups)
    following = context.client.leagues(context.user.user_id, str(context.season + 1))
    renewed = {
        league.previous_league_id: league
        for league in following
        if is_dynasty(league) and league.previous_league_id in done
    }
    return [
        fetch_lineups(context.client, context.user, [renewed[entry.league.league_id]])[0]
        if entry.league.league_id in renewed
        else entry
        for entry in lineups
    ]


def _championship_over(
    context: Week, league: League, rosters: Sequence[Roster] | None = None
) -> str | None:
    """That a league's championship is over, once its season is, as `_why_ended` reads it
    from the league and its `rosters`. None while it is not."""
    return _why_ended(context, league, rosters)


@dataclass(frozen=True)
class DraftWait:
    """Why a league renewed for a season yet to begin may not take its moves yet."""

    # Said above the moves, or in place of them.
    line: str
    # Whether no move is suggested until the league's draft is over.
    closed: bool = False


def _draft_wait(context: Week, league: League, lineup: TeamLineup) -> DraftWait | None:
    """Why a league renewed for a season yet to begin may not take its moves yet, from that
    season's draft. None once the draft is over, in a league not renewed, and for a team with
    no players.

    The check is made in any renewed league whose team has players, whatever kind of league it
    is: a dynasty league, or a keeper league whose rosters carry over. A team with no players
    gets no pickup in any league, so it is told that, with no line on the draft.

    Sleeper's help pages say that rosters are locked once any draft begins, that moves before a
    draft need a setting of the league's turned on once the draft is scheduled, with a date and
    time set, and that between seasons only its daily waiver settings apply. Its API documents
    neither setting. So no move is suggested while a draft of that season is under way, nor
    before one that has a date where the settings are those of the leagues seen to take no add
    before it. The one seen was a dynasty league, and the reading is applied to every kind.
    With other settings, before a draft with no date, or with no draft of that season listed,
    nothing shows whether the league takes adds, and the moves say so.
    """
    if league.previous_league_id is None or not has_players(lineup):
        return None
    if not (_renewed(context, league) or context.ahead):
        return None
    drafts = [
        draft for draft in context.client.drafts(league.league_id) if draft.season == league.season
    ]
    if not drafts:
        return DraftWait(no_draft(league.season))
    waiting = [draft for draft in drafts if not draft.is_complete]
    return _wait_for(league, waiting) if waiting else None


def _wait_for(league: League, waiting: Sequence[Draft]) -> DraftWait:
    """Why a renewed league may not take its moves yet, from its drafts of the new season that
    are not over, as `_draft_wait` reads them. A finished draft is not among them, so its start
    time gives none of them a date."""
    season = league.season
    if any(draft.has_begun for draft in waiting):
        return DraftWait(after_draft(season), closed=True)
    if not any(draft.has_date for draft in waiting):
        return DraftWait(no_date(season))
    if league.settings.offseason_adds == NO_OFFSEASON_ADDS:
        return DraftWait(after_draft(season), closed=True)
    return DraftWait(may_wait(season))


def _stashes(
    context: Week, league: League, lineup: TeamLineup, later: Later, caution: str | None
) -> WaiverAdvice:
    """A renewed dynasty team's targets between seasons, which count the seasons to come."""
    rosters = context.client.rosters(league.league_id)
    counted = seasons_label(context.season, context.later_cap)
    values = _later_values(context, league, rosters, later)
    advice = find_stashes(
        lineup,
        free_agents(league, rosters, context.players),
        values,
        f"The {context.season} season is over, so a move counts only {counted}.",
        counted=counted,
        open_spots=open_spots(league, lineup),
        reserve_spots=reserve_spots(league, lineup, later=values.later(), between_seasons=True),
        budget_left=budget_left(league, find_roster(rosters, context.user.user_id)),
    )
    return replace(advice, caution=caution, lock=_reserve_lock(league, lineup))


def returning(context: Week, pool: Iterable[str]) -> dict[str, Return]:
    """When each player of `pool` on injured reserve may play again, and the chance he has
    by each week, for those nflverse's weekly rosters show on it this season."""
    found = {}
    for player_id in pool:
        player = context.players.get(player_id)
        placed = context.projector.dataset.reserve.get(player_id)
        if (
            player is None
            or placed is None
            or placed.season != context.season
            or (player.injury_status or "").casefold() != INJURED_RESERVE
        ):
            continue
        expected = expected_return(
            context.projector.dataset.schedule, placed, player.team, context.week
        )
        if expected is not None:
            found[player_id] = expected
    return found


def waiver_targets(context: Week, lineups: Sequence[LeagueLineup], places: Places) -> WaiverReport:
    """The waiver targets of each team, with notes that name the backtest as `places` does. A
    dynasty league whose championship is over is shown as the league it was renewed as, where
    it has been."""
    adds = context.client.trending("add", lookback_hours=TRENDING_HOURS, limit=TRENDING_LIMIT)
    trending = {player.player_id: player.count for player in adds}
    teams = [
        TeamWaivers(
            entry,
            team_waivers(context, entry, trending),
            # A renewed league has no week of the season counted to look at.
            dated=not (context.over or _renewed(context, entry.league)),
        )
        for entry in renewals(context, lineups)
    ]
    notes = waiver_notes(context, teams, places)
    return WaiverReport(context.season, context.shown, teams, notes, context.season_notes)


def waiver_notes(context: Week, teams: Sequence[TeamWaivers], places: Places) -> tuple[str, ...]:
    """The notes under the waiver targets of these teams, which name the backtest as `places`
    does. Those on what a pickup adds are left out where no team shown has a week left that
    counts."""
    found = [team.advice for team in teams if team.advice is not None]
    playing = any(advice.weeks and advice.note is None for advice in found)
    if not playing and any(not advice.weeks for advice in found):
        return (estimates_note(places),) if any(advice.targets for advice in found) else ()
    return footnotes_for(context.projector.source, places)


def _ahead(
    context: Week, league: League, rosters: Sequence[Roster] | None = None
) -> tuple[int, ...]:
    """The weeks a league's moves and values count: from this one to its last, that of its
    playoffs or week 17 where its settings do not say, or in a league that cuts a team each
    week the week its last two teams play, from its `rosters` where they are given."""
    last = last_week(league, rosters, earliest=_earliest_cut(context, league))
    return horizon(context.projector.dataset.schedule, context.season, context.week, last)


def _league_outlooks(
    context: Week, league: League, wanted: Sequence[str], ahead: Sequence[int]
) -> list[dict[str, PlayerOutlook]]:
    """Each week's outlooks for the players wanted, by id.

    Before a season begins, a player with no NFL team counts in a dynasty league's every week
    at his rate, as he has since the season before ended. Elsewhere, and once the season has
    begun, he counts nothing.
    """
    unsigned = {}
    if _counts_unsigned(context, league):
        teamless = [pid for pid in wanted if _teamless(context.players.get(pid))]
        # From the games before the season, whichever week of it is asked about. Sleeper can
        # still say that it has not begun when its first game has been played.
        unsigned = context.projector.averages(league, teamless, context.players, context.season, 1)
    return [
        {
            outlook.player_id: outlook
            for outlook in context.projector.outlooks(
                league, wanted, context.players, context.season, week
            )
        }
        | unsigned
        for week in ahead
    ]


def _counts_unsigned(context: Week, league: League) -> bool:
    """Whether a player with no NFL team counts at his rate: in a dynasty league between
    seasons, because he may be signed again."""
    return is_dynasty(league) and (
        context.ahead or _renewed(context, league) or _ended(context, league) is not None
    )


def _teamless(player: Player | None) -> bool:
    return player is not None and player.team is None


def _valued_players(context: Week, league: League, rosters: Sequence[Roster]) -> list[str]:
    """Everyone who could start in a league: its teams' players and its free agents. The free
    agents with no NFL team are among them where such players count: without them what a
    replacement player scores would fall as the NFL's teams let players go each March."""
    unsigned = _counts_unsigned(context, league)
    return [
        *rostered(rosters),
        *free_agents(league, rosters, context.players, unsigned=unsigned),
    ]


def _league_values(  # noqa: PLR0913 - the weights are named
    context: Week,
    league: League,
    rosters: Sequence[Roster],
    ahead: Sequence[int],
    outlooks: Sequence[Mapping[str, PlayerOutlook]],
    *,
    weights: Mapping[int, float] | None = None,
    counted: TeamWeeks = EVERY_WEEK,
) -> LeagueValues:
    """Each player's value over the weeks `ahead`, each week at its weight in `weights`, by
    week, where it is given. The replacement level is set for a lineup for each of the
    league's teams, or in a league in play that cuts a team each week, each of the teams
    left. A player on injured reserve counts from the first week he may play, at the chance
    that he is back by then, as `returning` gives it. `counted` says which of the weeks count
    for the team the values are for: with none of them left, as only a dynasty league's values
    may be, they are those of the seasons after this one alone. What a player is worth in those
    is the same whichever weeks count. This week counts for a player until his game kicks off, and
    for nobody once every game has."""
    found = guillotine.cuts(league, rosters)
    left = found.left if found is not None and found.members is not None else None
    teams = left or league.total_rosters or len(rosters)
    later = later_seasons(context, league)
    slots = league.roster_slots.starting
    back = returning(context, outlooks[0])
    over = (context.week,) if _all_kicked_off(context) else ()
    values = league_values(
        slots,
        teams,
        ahead,
        outlooks,
        later,
        weights=weights,
        returns=back,
        idle=(*counted.idle, *over),
        played=_have_played(context, league, rosters, outlooks[0]),
    )
    begun = context.game_week().begun() and context.week not in counted.idle
    values = replace(
        values,
        teams_left=left is not None,
        idle=counted.idle,
        begun=context.week if begun else None,
    )
    values = _with_drafted(context, league, values, outlooks[0])
    ended = _ended_for(context, counted)
    return values if ended is None else later_alone(values, ended)


def _have_played(
    context: Week,
    league: League,
    rosters: Sequence[Roster],
    outlooks: Mapping[str, PlayerOutlook],
) -> frozenset[str]:
    """The players whose game this week has kicked off, from this week's `outlooks`, and those on a
    team in the league who played in it before their NFL team let them go and another signed them
    (`with_played`). One with no NFL team has no value, so nothing is read for him."""
    signed = {pid for pid in rostered(rosters) if outlooks[pid].team is not None}
    seen = _for_moves(context, league, signed, outlooks)
    return frozenset(
        player_id
        for player_id, outlook in seen.items()
        if classify(outlook, context.now) is Status.STARTED
    )


def _rookie(player: Player | None) -> bool:
    """Whether a player is in his first NFL season, as Sleeper's player list counts them."""
    return player is not None and player.years_exp == 0


def _with_drafted(
    context: Week,
    league: League,
    values: LeagueValues,
    outlooks: Mapping[str, PlayerOutlook],
) -> LeagueValues:
    """A dynasty league's values with each rookie who has yet to play counting his pick.
    `outlooks` holds every player valued, those with no projection included. A rookie is a
    player in his first NFL season, so the drafts are read only when one has yet to play.

    The picks are those of the league's completed rookie drafts, as the draft review tells
    them, the latest first: a keeper's pick is not a rookie's, and an auction has no numbers.
    """
    if not is_dynasty(league) or not values.counts_later or values.later_cap is not None:
        return values
    unplayed = {
        player_id
        for player_id, outlook in outlooks.items()
        if outlook.games == 0 and _rookie(context.players.get(player_id))
    }
    if not unplayed:
        return values
    taken: dict[str, tuple[Draft, DraftPick, int]] = {}
    for draft in context.client.drafts(league.league_id):
        if not draft.is_complete or draft.is_auction or not is_rookie_draft(draft, league):
            continue
        teams = draft.settings.teams or league.total_rosters or 1
        for pick in context.client.draft_picks(draft.draft_id):
            if pick.player_id in unplayed and not pick.is_keeper:
                taken.setdefault(pick.player_id, (draft, pick, teams))
    if not taken:
        return values
    worths = pick_worths(sorted({pick.pick_no for _, pick, _ in taken.values()}), values.rates)
    drafted = {
        player_id: DraftedRookie(
            f"{draft.season} {pick.round}.{pick.pick_no - (pick.round - 1) * teams:02}",
            worths[pick.pick_no].later,
        )
        for player_id, (draft, pick, teams) in taken.items()
    }
    return with_drafted(values, drafted, outlooks)


def _why_ended(
    context: Week, league: League, rosters: Sequence[Roster] | None = None
) -> str | None:
    """Why none of the season's weeks is left to count in a league: the regular season is
    over, the league's last week is, that of its playoffs or week 17 where its settings do not
    say when they end, as in a league without playoffs, or Sleeper lists the league as complete,
    which can come before that week (`why_over`). None while one is left, so that week 18
    counts in no league whose settings do not put its playoffs in it. In a league that cuts a
    team each week, its `rosters` say how many teams are left, where they are given."""
    earliest = _earliest_cut(context, league)
    if context.over:
        return league_over(league, rosters, earliest=earliest)
    return why_over(league, context.week, rosters, earliest=earliest)


def _ended(context: Week, league: League, rosters: Sequence[Roster] | None = None) -> Ended | None:
    """The season, when none of its weeks is left to count in a league, as `_why_ended`
    reads it. None while one is left."""
    if _why_ended(context, league, rosters) is not None:
        return Ended(context.season, context.week)
    return None


def _ended_for(context: Week, counted: TeamWeeks) -> Ended | None:
    """The season, when none of its weeks left counts for a team, as `counted` says. None while
    one does."""
    if counted.out is None:
        return None
    return Ended(context.season, context.week, counted.out)


def _nothing_left(
    context: Week, league: League, rosters: Sequence[Roster] | None = None
) -> str | None:
    """Why a league has nothing to count: its season is over, and it is no dynasty league,
    whose players are worth something in the seasons after it. None when it has."""
    over = _why_ended(context, league, rosters)
    if is_dynasty(league) or over is None:
        return None
    return f"{over} {ONLY_DYNASTY}"


def _later_values(
    context: Week, league: League, rosters: Sequence[Roster], later: Later
) -> LeagueValues:
    """Each player's value in the seasons after this one alone, from what he scores in an
    average game."""
    wanted = _valued_players(context, league, rosters)
    averages = context.projector.averages(
        league, wanted, context.players, context.season, context.week
    )
    teams = league.total_rosters or len(rosters)
    values = later_values(league.roster_slots.starting, teams, context.week, averages, later)
    return _with_drafted(context, league, values, averages)


def team_values(context: Week, entry: LeagueLineup, *, by_place: bool = False) -> TeamValues:
    """Each player's value in a league for the rest of the season, and in a dynasty league
    the seasons after it, the owner's marked.

    Once no week of the season is left, or every game of its last one has kicked off, a dynasty
    league's values are those of the seasons after it alone, and any other league has none, with
    the reason.

    `by_place` counts only the weeks that may still bring the owner's team first, second or
    third place (`_team_weeks`), as `values` does, and with none of them left gives what it
    gives once the season is over. Without it every week left counts, as for the draft board,
    the reviews' worth today and the waiver targets, which take the later values alone from
    here. Those are the same either way.
    """
    league, lineup = entry.league, entry.lineup
    if lineup is None:
        return TeamValues(entry, None)
    cutting = _guillotine_rosters(context, league)
    if (over := _nothing_left(context, league, cutting)) is not None:
        return TeamValues(entry, None, over=over)
    if guillotine.is_cut(league, lineup):
        return TeamValues(entry, None, over=guillotine.CUT)
    rosters = _rosters(context, league, cutting)
    mine, taken = frozenset(places(entry)), rostered(rosters)
    later = later_seasons(context, league)
    if later is not None and _ended(context, league) is not None:
        values = _later_values(context, league, rosters, later)
        return TeamValues(entry, values, mine, taken)
    ahead = _ahead(context, league, rosters)
    roster = find_roster(rosters, context.user.user_id)
    counted = EVERY_WEEK
    if by_place:
        counted = _team_weeks(context, league, rosters, roster, ahead)
    if counted.out is None and ahead == (context.week,) and _all_kicked_off(context):
        counted = TeamWeeks(out=Out.KICKED_OFF)
    if counted.out is not None and later is None:
        return TeamValues(entry, None, over=_for_keepers(league, nothing_left(counted.out)))
    wanted = _valued_players(context, league, rosters)
    outlooks = _league_outlooks(context, league, wanted, ahead)
    survival, unread_week = _still_in(
        context, league, rosters, dict(zip(ahead, outlooks, strict=True))
    )
    weights = _weights(survival, roster, ahead)
    values = _league_values(
        context, league, rosters, ahead, outlooks, weights=weights, counted=counted
    )
    values = replace(values, unread_week=unread_week)
    return TeamValues(entry, values, mine, taken, outlooks=outlooks[0])


def season_begun(context: Week, season: int) -> bool:
    """Whether a game of the season has kicked off."""
    return any(
        game.season == season
        and (game.played or (game.kickoff is not None and game.kickoff <= context.now))
        for game in context.projector.dataset.schedule.games
    )


def _rookie_picks(context: Week, league: League, rosters: Sequence[Roster]) -> LeaguePicks | None:
    """The rookie picks each team of a dynasty league has. None in any other league, whose
    players do not carry over, so that no rookie is worth more than his first season."""
    if not is_dynasty(league):
        return None
    if context.later_cap is not None:
        return LeaguePicks({}, missing=(capped(context.later_cap),))
    names = team_names(context.client, league, rosters)
    begun = season_begun(context, int(league.season))

    def standings(season: int) -> DraftStandings | None:
        return _draft_standings(context, league, rosters, names, season, begun=begun)

    return league_picks(context.client, league, names, begun=begun, standings=standings)


def _results_a_week(settings: LeagueSettings) -> int:
    """How many results each team gets in a week of a regular season: two in a league that also
    plays each team against its median score."""
    return 2 if settings.league_average_match else 1


def _regular_games(league: League) -> int | None:
    """How many results each team has once a league's regular season is over, its games
    against the median included. None when its settings do not say."""
    settings = league.settings
    if not settings.playoff_week_start:
        return None
    weeks = settings.playoff_week_start - (settings.start_week or 1)
    return weeks * _results_a_week(settings)


def _final(league: League, rosters: Sequence[Roster]) -> dict[int, dict[int, float]] | None:
    """Each team's place in a regular season's standings that are final, or None when its
    teams' results do not add up to the whole regular season."""
    records = {roster.roster_id: _record(roster) for roster in rosters}
    games = {record.wins + record.losses + record.ties for record in records.values()}
    regular = _regular_games(league)
    if not records or regular is None or games != {regular}:
        return None
    return finish_chances(records, [])


def _draft_standings(  # noqa: PLR0913 - what `_rookie_picks` has read, passed on whole
    context: Week,
    league: League,
    rosters: Sequence[Roster],
    names: Mapping[int, str],
    season: int,
    *,
    begun: bool,
) -> DraftStandings | None:
    """Where each team's picks in the rookie draft of `season` are likely to fall, from the
    standings of the season before it. None when they cannot be read.

    Once the league's season has begun, the next draft is the following season's, so the
    places come from this season's standings. Before it begins, a renewed league's next
    draft is its own season's, and the places come from the previous season's.
    """
    if begun and season == int(league.season) + 1:
        finishes = _season_finishes(context, league, rosters, names)
    elif not begun and season == int(league.season):
        finishes = _previous_finishes(context, league, rosters)
    else:
        finishes = None
    return DraftStandings(season, finishes) if finishes is not None else None


def _season_finishes(
    context: Week, league: League, rosters: Sequence[Roster], names: Mapping[int, str]
) -> dict[int, dict[int, float]] | None:
    """Each team's chance of each place in this season's final standings: as they are once
    the regular season is over, and played out over the weeks still to come until then."""
    final = _final(league, rosters)
    if final is not None:
        return final
    records = {roster.roster_id: _record(roster) for roster in rosters}
    left = _weeks_left(context.week, league, records)
    if isinstance(left, str) or not left:
        return None
    weeks = _LeagueWeeks(context, league, rosters, names)
    played = []
    for week in left:
        pairs = weeks.pairs(week)
        if pairs is None:
            return None
        played.append(weeks.race_week(week, pairs))
    return finish_chances(records, played)


def _previous_finishes(
    context: Week, league: League, rosters: Sequence[Roster]
) -> dict[int, dict[int, float]] | None:
    """Each team's place in the previous season's final standings, when the league was renewed
    with the same teams."""
    if not league.previous_league_id:
        return None
    try:
        previous = context.client.league(league.previous_league_id)
    except SleeperNotFoundError:
        return None
    before = context.client.rosters(previous.league_id)
    if {roster.roster_id for roster in before} != {roster.roster_id for roster in rosters}:
        return None
    return _final(previous, before)


def with_picks(context: Week, team: TeamValues) -> TeamValues:
    """A team's values with its rookie picks', in a dynasty league."""
    league, values = team.entry.league, team.values
    if values is None:
        return team
    rosters = context.client.rosters(league.league_id)
    mine = find_roster(rosters, context.user.user_id)
    picks = _rookie_picks(context, league, rosters)
    if picks is None or mine is None:
        return team
    valued = value_picks(picks.held_by(mine.roster_id), picks.teams, values.rates)
    return replace(team, picks=TeamPicks(valued, picks.missing))


NO_VALUES = "This league has no values today, so its worth today is not shown."


NO_CALENDAR = (
    "The NFL's calendar cannot be read now, so what the players and picks are worth today is "
    "not shown."
)


def not_under_way(season: int) -> str:
    """Why a review of a past season has no worth today."""
    return (
        f"The {season} season is not the one under way, so what its players and picks are "
        "worth today is not shown."
    )


@dataclass(frozen=True)
class ReviewWeek:
    """The week the worth today is read from in a review of the season under way."""

    week: int
    # Whether no week of the season is left, so that only the seasons after it count.
    over: bool = False


def review_week(now: WeekNow | PastWeek, season: int) -> ReviewWeek | str:
    """The week a review of `season` reads the worth today from, or why it reads none.

    The season under way reads it from this week, and the season just over, until the next
    one begins, from its last week, as the values do then. A review of any other season has
    none: what its players and picks are worth now is another season's business.
    """
    if isinstance(now, WeekNow) and not now.ahead:
        return ReviewWeek(now.week) if now.season == season else not_under_way(season)
    ended = now.season if isinstance(now, PastWeek) else now.season - 1
    return ReviewWeek(LAST_WEEK, over=True) if ended == season else not_under_way(season)


def review_worth(context: Week, entry: LeagueLineup) -> Today | str:
    """What a league's players and rookie picks are worth today, for the draft and trade
    reviews to set what happened against. Why there is none, where there is none: in a league
    whose season is over and that is no dynasty league, nothing is left to count."""
    team = team_values(context, entry)
    if team.values is None:
        return team.over or NO_VALUES
    league = entry.league
    picks = _rookie_picks(context, league, context.client.rosters(league.league_id))
    if picks is None:
        return league_today(team.values)
    valued = value_picks(picks.picks, picks.teams, team.values.rates)
    return league_today(team.values, valued, picks.missing)


def review_worths(context: Week, lineups: Sequence[LeagueLineup]) -> dict[str, Today | str]:
    """Each league's worth today, or why it has none, by league id."""
    return {entry.league.league_id: review_worth(context, entry) for entry in lineups}


def _held_by(roster: Roster) -> list[str]:
    """Every player on a roster, the reserve and taxi lists included."""
    found = [*roster.players, *roster.starters, *roster.reserve, *roster.taxi]
    return [player_id for player_id in dict.fromkeys(found) if player_id != EMPTY_SLOT]


def _named_once(
    player_ids: Sequence[str], players: Mapping[str, Player], picks: Sequence[RookiePick] = ()
) -> None:
    names = {pick.pick_id: f"The {pick.name}" for pick in picks}
    seen: set[str] = set()
    for item in (*player_ids, *(pick.pick_id for pick in picks)):
        if item in seen:
            player = players.get(item)
            name = player.name if player is not None else names.get(item, item)
            raise TradeError(f"{name} is named more than once.")
        seen.add(item)


@dataclass(frozen=True)
class TradeTeams:
    """The teams of a league the owner can trade with, for him to pick the players from."""

    entry: LeagueLineup
    # Every other team in the league that has a player or a rookie pick, by its roster's
    # number. None of them when the owner has no team in the league, or when no trade can be
    # looked at.
    others: Sequence[tuple[int, TeamLineup]]
    # The season, when a trade counts only the ones after it for the owner's team: it is over,
    # or no week left of it counts for the team.
    ended: Ended | None = None
    # Why no trade can be looked at: nothing is left to count, in the league or for the team.
    over: str | None = None
    # The rookie picks each team has, by its roster's number, and the owner's roster. No picks
    # outside a dynasty league.
    picks: LeaguePicks | None = None
    mine: int | None = None

    def picks_of(self, roster_id: int | None) -> tuple[RookiePick, ...]:
        """The rookie picks a trade can get from a team, or can give when it is the owner's."""
        if self.picks is None or roster_id is None:
            return ()
        return self.picks.held_by(roster_id)


@dataclass(frozen=True)
class TradeOffer:
    """The teams of a league to trade with, and the trade asked about, if one was."""

    teams: TradeTeams
    # None once the regular season is over.
    week: int | None
    # The weeks the page can pick from, and the week it is now: none once the season is over.
    weeks: Sequence[int]
    current_week: int | None
    # What was asked about: the owner's players to give and another team's to get, by Sleeper
    # id, and picks by their own.
    give: Sequence[str] = ()
    get: Sequence[str] = ()
    # What the trade does for both teams. None when no trade was asked about, or when it
    # cannot be looked at, which `refused` says why.
    report: TradeReport | None = None
    refused: str | None = None


def _no_trade(league: League, counted: TeamWeeks) -> str | None:
    """Why no trade is looked at for the owner's team while its league's season goes on:
    outside a dynasty league, no week left of it counts for the team. None when one may be."""
    if counted.out is None or is_dynasty(league):
        return None
    return _for_keepers(league, no_verdict(counted.out))


def trade_teams(context: Week, entry: LeagueLineup) -> TradeTeams:
    """Each other team in the owner's league, with its players and its rookie picks, as a
    trade reads them."""
    league = entry.league
    if entry.lineup is None:
        return TradeTeams(entry, ())
    cutting = _guillotine_rosters(context, league)
    if (over := _nothing_left(context, league, cutting)) is not None:
        return TradeTeams(entry, (), over=over)
    if guillotine.is_cut(league, entry.lineup):
        return TradeTeams(entry, (), over=guillotine.CUT)
    rosters = _rosters(context, league, cutting)
    mine = find_roster(rosters, context.user.user_id)
    ended = _ended(context, league, rosters)
    if ended is None:
        counted = _team_weeks(context, league, rosters, mine, _ahead(context, league, rosters))
        if (over := _no_trade(league, counted)) is not None:
            return TradeTeams(entry, (), over=over)
        ended = _ended_for(context, counted)
    names = team_names(context.client, league, rosters)
    picks = _rookie_picks(context, league, rosters)
    others = tuple(
        (roster.roster_id, build_lineup(league, roster, context.players, names[roster.roster_id]))
        for roster in rosters
        if (mine is None or roster.roster_id != mine.roster_id)
        and (_held_by(roster) or (picks is not None and picks.held_by(roster.roster_id)))
    )
    return TradeTeams(
        entry,
        others,
        ended,
        picks=picks,
        mine=mine.roster_id if mine is not None else None,
    )


@dataclass(frozen=True)
class _Named:
    """A trade as it was named: who and what change hands, before anything is valued."""

    give: tuple[str, ...]
    get: tuple[str, ...]
    # The other team in it, and its name.
    theirs: Roster
    their_name: str
    give_picks: tuple[RookiePick, ...] = ()
    get_picks: tuple[RookiePick, ...] = ()
    # How many picks a round of the league's rookie draft has.
    teams: int = 0

    def valued(self, values: LeagueValues) -> Trade:
        """The trade with what each pick in it is worth in the league."""
        picks = value_picks((*self.give_picks, *self.get_picks), self.teams, values.rates)
        given = len(self.give_picks)
        return Trade(self.give, self.get, picks[:given], picks[given:])


def _picks_to_trade(context: Week, league: League, rosters: Sequence[Roster]) -> LeaguePicks:
    """The league's rookie picks, for a trade that names one. Raises `TradeError` with the
    reason where none has a value."""
    picks = _rookie_picks(context, league, rosters)
    if picks is None:
        raise TradeError(
            f"Rookie picks count only in a dynasty league, and {league.name} is not one."
        )
    if not picks.picks and picks.missing:
        raise TradeError(" ".join(picks.missing))
    return picks


def _named_trade(
    context: Week,
    league: League,
    lineup: TeamLineup,
    give: Sequence[str],
    get: Sequence[str],
) -> _Named:
    """The players and picks a trade names, each found among those of the team that gives it.

    Raises `TradeError` with the reason when one is not, or when what is got is on more than
    one team.
    """
    rosters = context.client.rosters(league.league_id)
    mine = find_roster(rosters, context.user.user_id)
    others = [roster for roster in rosters if mine is None or roster.roster_id != mine.roster_id]
    yours = [player.player_id for player in members(lineup)]
    holders = {player_id: roster.roster_id for roster in others for player_id in _held_by(roster)}
    where = f"on another team in {league.name}"
    give_ids = _players(give, yours, context.players, "on your team")
    get_ids = _players(get, holders, context.players, where)
    partners = dict.fromkeys(holders[player_id] for player_id in get_ids)
    names = team_names(context.client, league, rosters)
    give_picks: tuple[RookiePick, ...] = ()
    get_picks: tuple[RookiePick, ...] = ()
    if any(names_pick(name) for name in (*give, *get)):
        picks = _picks_to_trade(context, league, rosters)
        mine_id = mine.roster_id if mine is not None else None
        own = Giver(tuple(picks.held_by(mine_id)), "of yours", "Your picks")
        theirs = tuple(pick for pick in picks.picks if pick.holder != mine_id)
        other = Giver(theirs, where, None)
        if len(partners) == 1:
            # The players to get say which team the picks come from too.
            (partner,) = partners
            whose = f"{names[partner]}'s"
            other = Giver(picks.held_by(partner), f"of {whose}", f"{whose} picks")
        give_picks = tuple(find_pick(name, own, picks) for name in give if names_pick(name))
        get_picks = tuple(find_pick(name, other, picks) for name in get if names_pick(name))
        partners |= dict.fromkeys(pick.holder for pick in get_picks)
    _named_once([*give_ids, *get_ids], context.players, (*give_picks, *get_picks))
    if len(partners) > 1:
        what = "players and picks" if get_picks else "players"
        raise TradeError(
            f"A trade here is between two teams, and the {what} to get are on "
            f"{len(partners)}: {', '.join(names[partner] for partner in partners)}."
        )
    (partner,) = partners
    return _Named(
        give_ids,
        get_ids,
        next(roster for roster in others if roster.roster_id == partner),
        names[partner],
        give_picks,
        get_picks,
        len(rosters),
    )


def _players(
    named: Sequence[str], candidates: Iterable[str], players: Mapping[str, Player], where: str
) -> tuple[str, ...]:
    """The players named for one side of a trade, by Sleeper id, the picks left out."""
    ids = list(candidates)
    return tuple(find_player(name, ids, players, where) for name in named if not names_pick(name))


def team_trade(
    context: Week, entry: LeagueLineup, give: Sequence[str], get: Sequence[str]
) -> TradeReport:
    """What a trade does for the owner's team and for the other team in it.

    `give` names what the owner gives and `get` what the other team does: players, each by
    name, part of a name or Sleeper id, and in a dynasty league rookie picks, as
    `trades/picks.py` reads them. What is got must all be on one team. Each team counts its own
    weeks: those that may still bring it first, second or third place (`_team_weeks`). A trade
    that cannot be looked at raises `TradeError` with the reason: among them, a league that is
    no dynasty league and whose season is over, or has no week left that counts for the owner's
    team, so that nothing is left to count.
    """
    league, lineup = entry.league, entry.lineup
    if lineup is None:
        raise TradeError(f"You have no team in {league.name}.")
    cutting = _guillotine_rosters(context, league)
    if (over := _nothing_left(context, league, cutting)) is not None:
        raise TradeError(over)
    if guillotine.is_cut(league, lineup):
        raise TradeError(guillotine.CUT)
    rosters = _rosters(context, league, cutting)
    later = later_seasons(context, league)
    finished = later is not None and _ended(context, league) is not None
    ahead = () if finished else _ahead(context, league, rosters)
    mine = find_roster(rosters, context.user.user_id)
    counted = EVERY_WEEK if finished else _team_weeks(context, league, rosters, mine, ahead)
    if (refused := _no_trade(league, counted)) is not None:
        raise TradeError(refused)
    named = _named_trade(context, league, lineup, give, get)
    their_lineup = build_lineup(league, named.theirs, context.players, named.their_name)
    if later is not None and finished:
        values = _later_values(context, league, rosters, later)
        analysis = analyze_trade(
            lineup,
            their_lineup,
            named.valued(values),
            (),
            context.now,
            values=values,
            limits=Limits.of(league),
        )
        return TradeReport(entry, context.shown, analysis)
    theirs_counted = _team_weeks(context, league, rosters, named.theirs, ahead)
    # The free agents a spot the trade frees can go to, whom the values count among others.
    pool = free_agents(league, rosters, context.players)
    outlooks = _league_outlooks(context, league, _valued_players(context, league, rosters), ahead)
    # In a league that cuts a team each week, each team's weeks count at its own chance to
    # still be in then, and the values at yours, as `values` gives them.
    survival, unread_week = _still_in(
        context, league, rosters, dict(zip(ahead, outlooks, strict=True))
    )
    yours = _weights(survival, mine, ahead)
    theirs = _weights(survival, named.theirs, ahead)
    values = _league_values(
        context, league, rosters, ahead, outlooks, weights=yours, counted=counted
    )
    # After the values, whose points a game take this week in for those who have played too. Among
    # the players it moves too, since a trade of one who has played counts from next week.
    concerned = {*_in_play(lineup), *_in_play(their_lineup), *named.give, *named.get}
    outlooks[0] = _for_moves(context, league, concerned, outlooks[0])
    analysis = analyze_trade(
        lineup,
        their_lineup,
        named.valued(values),
        [WeekOutlooks(week, found) for week, found in zip(ahead, outlooks, strict=True)],
        context.now,
        values=values,
        limits=Limits.of(league),
        free_agents=pool,
        # Both teams' players on injured reserve count from the week each may return, as the
        # free agents do, and those who come off a reserve list in full from the next week.
        returns=returning(
            context,
            [
                *pool,
                *(player.player_id for team in (lineup, their_lineup) for player in members(team)),
            ],
        )
        | off_reserve(lineup, ahead)
        | off_reserve(their_lineup, ahead),
        weights=(yours or {}, theirs or {}) if survival is not None else None,
        idle=(counted.idle, theirs_counted.idle),
        their_end=_ended_for(context, theirs_counted),
    )
    analysis = replace(analysis, unread_week=unread_week)
    return TradeReport(entry, context.week, analysis, context.season_notes)


def later_seasons(context: Week, league: League) -> Later | None:
    """What a dynasty league's values need to count the seasons after this one. None in
    any other league, whose rosters do not all carry over."""
    if not is_dynasty(league):
        return None
    return Later(
        context.season,
        season_ages(context.players, context.season),
        fitted_curves(),
        context.later_cap,
    )


def season_ages(players: Mapping[str, Player], season: int) -> dict[str, int]:
    """Each player's age as `season` started, the age the age curves are indexed by.

    It comes from his birth date. Sleeper's age is his age today, a year more for a player
    whose birthday has passed since the season started, so it is used only for a player
    without a birth date. An age under `YOUNGEST_PLAYER` is left out as wrong.
    """
    ages = {}
    for player_id, player in players.items():
        if player.birth_date is not None:
            age: int | None = age_on(player.birth_date, season)
        else:
            age = player.age
        if age is not None and age >= YOUNGEST_PLAYER:
            ages[player_id] = age
    return ages


def player_values(context: Week, lineups: Sequence[LeagueLineup], top: int) -> ValuesReport:
    """Each league's player values, over the weeks that count for the owner's team in it."""
    teams = [with_picks(context, team_values(context, entry, by_place=True)) for entry in lineups]
    return ValuesReport(context.season, context.shown, teams, top, context.season_notes)


def data_age(context: Week) -> DataAge:
    """When the injury statuses and the projections' data were read, as of now."""
    return DataAge(
        now=context.now,
        statuses_as_of=context.client.players_as_of,
        projections_as_of=context.projector.dataset.fetched_at,
        status_max_age=context.status_max_age,
        statuses_refresh_failed=context.client.players_refresh_failed,
    )


def _week_sides(client: SleeperClient, league: League, week: int) -> list[Matchup] | None:
    """Every team's side of a week's matchups, for a report that goes on without them. None when
    Sleeper does not give them, which is logged."""
    try:
        return client.matchups(league.league_id, week)
    except SleeperError as error:
        logger.warning("Could not read the week's matchups from Sleeper: %s", error)
        return None


def _side_of(
    sides: Sequence[Matchup] | None, roster: Roster | None
) -> tuple[Matchup | None, bool | None]:
    """A roster's side of a week's matchups, if Sleeper lists one, and whether Sleeper pairs
    any team in the week, as `no_game` reads them: None for both where Sleeper did not give
    them."""
    if sides is None:
        return None, None
    mine = roster.roster_id if roster else None
    found = next((side for side in sides if side.roster_id == mine), None)
    return found, any(side.matchup_id is not None for side in sides)


def _my_side(
    client: SleeperClient, user: User, league: League, week: int
) -> tuple[Matchup | None, bool | None]:
    """The user's side of a week's matchups, if Sleeper lists one, and whether Sleeper pairs
    any team in the week, as `_side_of` gives them."""
    roster = find_roster(client.rosters(league.league_id), user.user_id)
    return _side_of(_week_sides(client, league, week), roster)


def team_advice(context: Week, entry: LeagueLineup, stale_statuses: bool) -> TeamAdvice:
    """A team's start/sit calls, or why it has none.

    A team whose lineup decides nothing this week gets the lineup alerts' reason in place
    of calls: the league's season is over, or Sleeper lists no game for it in a playoff week.
    Where Sleeper does not give the matchups of a playoff week, the calls are made as if the team
    has a game, and say that it is not known.
    A team with nobody to start, as the alerts count players, gets their reason for that
    (`why_empty`). Without one it is given no changes, and the report says it has no players.

    A player's NFL team may have let him go after he played, and another signed him since, which
    Sleeper's points for the week say. Before the playoffs they are read only where one may have
    (`_points_if_needed`).
    """
    league, lineup = entry.league, entry.lineup
    if lineup is None:
        return TeamAdvice(entry, None)
    rosters = _guillotine_rosters(context, league)
    earliest = _earliest_cut(context, league)
    matchup: Matchup | None = None
    paired: bool | None = False
    if has_lineup_players(lineup):
        # The matchups only count in the playoffs, so before them they are not read here.
        matchup, paired = (
            _my_side(context.client, context.user, league, context.week)
            if in_playoffs(league, context.week)
            else (None, False)
        )
        skipped = no_game(league, context.week, matchup, paired, rosters, earliest=earliest)
    else:
        skipped = why_empty(league, lineup, context.week, rosters, earliest=earliest)
    if skipped is not None:
        return TeamAdvice(entry, None, skipped=skipped)
    found = roster_outlooks(context, entry)
    if matchup is not None:
        scored = matchup.players_points
    elif paired is None:
        # Sleeper has just not given them.
        scored = {}
    else:
        scored = _points_if_needed(context, league, _in_play(lineup), found)
    outlooks = context.projector.for_lineups(found, context.season, context.week)
    advice = advise(
        lineup,
        with_played(outlooks, scored, context.now),
        context.now,
        stale_statuses=stale_statuses,
        locked=_all_kicked_off(context),
    )
    return TeamAdvice(entry, advice, game_unread=paired is None)


def _in_play(lineup: TeamLineup) -> frozenset[str]:
    """The ids of the players who may be in a team's lineup this week: its starters, and those on
    its bench with an NFL team."""
    starters = [item.player for item in lineup.starters if item.player]
    bench = [player for player in lineup.bench if player.team is not None]
    return frozenset(player.player_id for player in (*starters, *bench))


def _may_have_played(context: Week, outlook: PlayerOutlook) -> bool:
    """Whether a player may have played this week for a team that has let him go since: no game of
    his has kicked off, and he has no NFL team, or another one than in his last game."""
    logs = context.projector.dataset.logs.get(outlook.player_id, ())
    moved = outlook.team is None or (bool(logs) and logs[-1].team != outlook.team)
    return moved and outlook.moved_if_played(context.now)


def _points_if_needed(
    context: Week, league: League, player_ids: Collection[str], outlooks: Iterable[PlayerOutlook]
) -> dict[str, float]:
    """Sleeper's points so far this week by player id, where one of `player_ids` may have played
    in it before his NFL team let him go, as `with_played` reads them. Empty where nobody may
    have, for which nothing is read, as before the week's first kickoff. Empty too when Sleeper
    does not give them: the calls are made without, as he may not have played."""
    wanted = any(
        found.player_id in player_ids and _may_have_played(context, found) for found in outlooks
    )
    if not wanted or not context.game_week().begun():
        return {}
    return {
        player_id: points
        for side_of in _week_sides(context.client, league, context.week) or ()
        for player_id, points in side_of.players_points.items()
    }


def _for_moves(
    context: Week,
    league: League,
    player_ids: Collection[str],
    outlooks: Mapping[str, PlayerOutlook],
) -> dict[str, PlayerOutlook]:
    """This week's outlooks as the waiver targets and a trade read them, by player id: a player
    who has played in it for a team that has let him go since is locked where he is
    (`with_played`). `player_ids` are those it matters for: the players who may be in a lineup,
    and whoever changes hands."""
    scored = _points_if_needed(context, league, player_ids, outlooks.values())
    return with_played(outlooks, scored, context.now)


def start_sit(context: Week, lineups: Sequence[LeagueLineup], places: Places) -> Report:
    """The start/sit calls of each team, with notes that name the backtest as `places` does."""
    ages = data_age(context)
    teams = [team_advice(context, entry, ages.statuses_uncertain) for entry in lineups]
    notes = notes_for(context.projector.source, places)
    return Report(
        context.season,
        context.week,
        context.now,
        teams,
        notes=notes,
        data_age=ages,
        season_notes=context.season_notes,
    )


def lineup_alerts(
    client: SleeperClient, user: User, context: GameWeek, lineups: Sequence[LeagueLineup]
) -> AlertReport:
    """What needs fixing in each lineup as it is set now. It needs no projections, and goes on
    without a league's matchups where Sleeper does not give them."""
    teams = []
    for entry in lineups:
        wanted = entry.lineup is not None
        sides = _week_sides(client, entry.league, context.week) if wanted else None
        teams.append(league_alerts(client, user, context, entry, sides))
    return AlertReport(context, teams, client.players_as_of)


def league_alerts(
    client: SleeperClient,
    user: User,
    context: GameWeek,
    entry: LeagueLineup,
    sides: Sequence[Matchup] | None,
) -> TeamAlerts:
    """What needs fixing in one league's lineup. `sides` is every team's side of the week, or
    None where Sleeper did not give the matchups."""
    rosters = client.rosters(entry.league.league_id)
    matchup, paired = _side_of(sides, find_roster(rosters, user.user_id))
    return team_alerts(entry, matchup, context, paired=paired, rosters=rosters)


def team_name(
    client: SleeperClient, league: League, rosters: Sequence[Roster], roster_id: int
) -> str:
    """The name a roster's owner gives his team, or his name, or the roster's number."""
    roster = next((roster for roster in rosters if roster.roster_id == roster_id), None)
    owner = roster.owner_id if roster else None
    if owner is not None:
        for member in client.league_users(league.league_id):
            if member.user_id == owner:
                return member.team_name or member.display_name or f"Team {roster_id}"
    return f"Team {roster_id}"


def team_names(client: SleeperClient, league: League, rosters: Sequence[Roster]) -> dict[int, str]:
    """Each roster's team name, as `team_name` gives it, from one read of the members."""
    named = {
        member.user_id: member.team_name or member.display_name
        for member in client.league_users(league.league_id)
    }
    return {
        roster.roster_id: named.get(roster.owner_id or "") or f"Team {roster.roster_id}"
        for roster in rosters
    }


def _opponent_starters(league: League, theirs: Matchup) -> list[tuple[str, str | None]]:
    """A team's starters as set for a week, by slot, with None for an empty slot."""
    slots = league.roster_slots.starting
    starters: list[tuple[str, str | None]] = [
        (slots[index] if index < len(slots) else UNKNOWN_SLOT, None if pid == EMPTY_SLOT else pid)
        for index, pid in enumerate(theirs.starters)
    ]
    starters += [(slot, None) for slot in slots[len(theirs.starters) :]]
    return starters


def _no_matchup(context: Week, entry: LeagueLineup, *, best_ball: bool) -> str | None:
    """Why a team's matchup is not worth judging, before the week's matchups are read for it.

    A team with nobody to start, as start/sit and the alerts count players, has no players
    to it either: a player on the reserve or taxi list cannot score this week. It is told why
    where the alerts tell it (`why_empty`). A best-ball league is judged only when `best_ball`
    asks for it.
    """
    league, lineup = entry.league, entry.lineup
    if lineup is None:
        return matchup_report.NO_TEAM
    if league.settings.best_ball and not best_ball:
        return matchup_report.BEST_BALL
    if has_lineup_players(lineup):
        return None
    rosters = _guillotine_rosters(context, league)
    earliest = _earliest_cut(context, league)
    why = why_empty(league, lineup, context.week, rosters, earliest=earliest)
    return why or matchup_report.NO_PLAYERS


def _all_kicked_off(context: Week) -> bool:
    """Whether every game of the week has kicked off, so no lineup can change, by the lineup
    alerts' rule: a game without a time is still to come. A week the schedule has no games for
    never gets here, since every command and page refuses it."""
    schedule = context.projector.dataset.schedule
    return not GameWeek(schedule, context.season, context.week, context.now).games_to_come()


def _round_partner(context: Week, league: League) -> tuple[tuple[int, ...], int] | None:
    """The weeks of the playoff round this week is in and its other week, when it lasts two.

    None when the round lasts one week, and outside the playoffs.
    """
    settings = league.settings
    start, kind = settings.playoff_week_start, settings.playoff_round_type
    if not start or context.week < start or kind not in {TWO_WEEK_FINAL, TWO_WEEK_ROUNDS}:
        return None
    bracket = context.client.winners_bracket(league.league_id)
    if not bracket:
        return None
    rounds = max(match.round_number for match in bracket)
    for weeks in round_weeks(start, kind, rounds).values():
        if context.week in weeks and len(weeks) > 1:
            return weeks, next(week for week in weeks if week != context.week)
    return None


def _other_week(
    context: Week,
    league: League,
    rosters: Sequence[Roster],
    weeks: tuple[tuple[int, ...], int],
    names: Mapping[int, str],
) -> OtherWeek | None:
    """The round's other week, or None when Sleeper does not pair the same two teams in it.

    `weeks` is the round's weeks and its other week, and `names` the two teams' names by
    roster id, yours first.
    """
    (played, week), (mine, theirs) = weeks, names
    sides = context.client.matchups(league.league_id, week)
    ours = next((item for item in sides if item.roster_id == mine), None)
    paired = find_opponent(sides, ours) if ours else None
    if paired is None or paired.roster_id != theirs:
        return None
    found = _LeagueWeeks(context, league, rosters, names)
    return OtherWeek(
        played, week, found.counted(week), found.side(mine, week), found.side(theirs, week)
    )


def team_matchup(  # noqa: C901, PLR0911 - one return for each reason there is no chance to win
    context: Week,
    entry: LeagueLineup,
    *,
    locked: bool = False,
    whole_round: bool = True,
    starters_only: bool = False,
) -> TeamMatchup:
    """The chance to win a team's matchup this week, or why there is none.

    In a playoff round over two weeks the chance is for the round, unless `whole_round` is
    False. Once every game of the week has kicked off, nothing is left to choose and Sleeper
    has the week's score, so the matchup is skipped unless `locked` asks for it all the same.
    A week of a round over two weeks is still judged then, for the round's score.

    A team whose lineup decides nothing this week is skipped with start/sit's reason, by
    start/sit's rule, whether or not the week's games have kicked off: the league's season is
    over, or Sleeper lists no game for the team in a week of the league's playoffs.

    In the regular season of a league that also plays each team against its median score,
    the chance to win that game is worked out too, and a best-ball league is judged by each
    team's best lineup of the week. `starters_only` leaves both out, for a caller that needs
    only the starters set for the week: a best-ball league is then skipped, and so is one whose
    matchups Sleeper does not give, where the error is raised otherwise.

    A league that cuts the lowest score each week has no game to win against one team, so
    while its season is on, the chance to survive the week's cut takes the place of the chance
    to win (`_survival`). A week with no cut to survive says why (`_no_cut`), even once every
    game of it has kicked off, as when Sleeper has made its cut.
    """
    league, lineup = entry.league, entry.lineup
    skipped = _no_matchup(context, entry, best_ball=not starters_only)
    if skipped is not None or lineup is None:
        return TeamMatchup(entry, skipped=skipped)
    kicked_off = _all_kicked_off(context)
    # A week whose every game has kicked off is left to Sleeper, unless a round needs it.
    to_skip = kicked_off and not locked
    # A league without playoffs is never in them, and its season is over after its last week,
    # or once Sleeper lists it as complete. One that cuts a team each week counts its weeks
    # from the teams left.
    cutting = _guillotine_rosters(context, league)
    earliest = _earliest_cut(context, league)
    over = why_over(league, context.week, cutting, earliest=earliest)
    if to_skip and not in_playoffs(league, context.week) and over is None:
        # Before the playoffs no lineup is idle by start/sit's rule and no round lasts two
        # weeks, so nothing more is read.
        locked_out = _cut_reason(context, league, cutting) or matchup_report.LOCKED
        return TeamMatchup(entry, skipped=locked_out)
    rosters = _rosters(context, league, cutting)
    roster = find_roster(rosters, context.user.user_id)
    sides = (
        _week_sides(context.client, league, context.week)
        if starters_only
        else context.client.matchups(league.league_id, context.week)
    )
    if sides is None:
        return TeamMatchup(entry, skipped=over or matchup_report.UNREAD)
    mine, _ = _side_of(sides, roster)
    if (no_game_to_win := _no_game_to_win(context, entry, rosters, sides, kicked_off)) is not None:
        return no_game_to_win
    weeks = _round_partner(context, league) if whole_round else None
    if to_skip and weeks is None:
        return TeamMatchup(entry, skipped=matchup_report.LOCKED)
    theirs = find_opponent(sides, mine) if mine else None
    if mine is None or theirs is None:
        return TeamMatchup(entry, skipped=matchup_report.NO_OPPONENT)
    if league.settings.best_ball:
        pair = (mine, theirs)
        return _best_ball_team(context, entry, rosters, (pair, sides), weeks, locked=to_skip)
    starters = _opponent_starters(league, theirs)
    their_ids = [player_id for _, player_id in starters if player_id is not None]
    if not their_ids:
        return TeamMatchup(entry, skipped=matchup_report.NO_STARTERS)
    their_name = team_name(context.client, league, rosters, theirs.roster_id)
    other = unpaired = None
    if weeks is not None:
        names = {mine.roster_id: lineup.team_name, theirs.roster_id: their_name}
        other = _other_week(context, league, rosters, weeks, names)
        unpaired = weeks[1] if other is None else None
    if to_skip and other is None:
        # Sleeper pairs other teams in the round's other week, so the week stands alone.
        return TeamMatchup(entry, skipped=matchup_report.LOCKED)
    # One run of the projections for both teams, because each run projects every player.
    projector = context.projector
    found = projector.outlooks(
        league, [*places(entry), *their_ids], context.players, context.season, context.week
    )
    scored = {**theirs.players_points, **mine.players_points}
    now = context.now
    outlooks = with_played(projector.for_lineups(found, context.season, context.week), scored, now)
    ours = side(
        lineup.team_name,
        [
            (item.slot, outlooks[item.player.player_id] if item.player else None)
            for item in lineup.starters
        ],
        now,
        scored,
    )
    rival = side(
        their_name,
        [(slot, outlooks[player_id] if player_id else None) for slot, player_id in starters],
        now,
        scored,
    )
    mine_only = {player_id: outlooks[player_id] for player_id in places(entry)}
    advice = advise(lineup, mine_only, now, locked=kicked_off)
    outlook = assess(ours, advice, rival, now, scored, other, locked=kicked_off)
    outlook = _with_median(context, league, rosters, outlook, wanted=not starters_only)
    median = bool(league.settings.league_average_match)
    return TeamMatchup(entry, outlook, median=median, unpaired=unpaired)


def _no_game_to_win(
    context: Week,
    entry: LeagueLineup,
    rosters: Sequence[Roster],
    sides: Sequence[Matchup],
    locked: bool,
) -> TeamMatchup | None:
    """A team's matchup when it has no game to win against one team, from every team's side
    of the week, `sides`: start/sit's reason when its lineup decides nothing this week
    (`no_game`), or in a league that cuts the lowest score each week, the chance to survive the
    week's cut (`_survival`). `locked` says every game of the week has kicked off. None when
    the team has a game to win."""
    league = entry.league
    mine, paired = _side_of(sides, find_roster(rosters, context.user.user_id))
    earliest = _earliest_cut(context, league)
    idle = no_game(league, context.week, mine, paired, rosters, earliest=earliest)
    if idle is not None:
        return TeamMatchup(entry, skipped=idle)
    if league.is_guillotine:
        return _survival(context, entry, rosters, sides, locked=locked)
    return None


def _cut_reason(context: Week, league: League, rosters: Sequence[Roster] | None) -> str | None:
    """Why a league that cuts the lowest score each week, with the `rosters` read for it, has
    no chance to survive to give for the week looked at, as `_no_cut` says. None in any other
    league, whose `rosters` are None, and in a week that has a chance to give."""
    earliest = _earliest_cut(context, league)
    found = guillotine.cuts(league, rosters, earliest=earliest) if rosters is not None else None
    return None if found is None else _no_cut(context, league, found)


def _no_cut(context: Week, league: League, found: guillotine.Cuts) -> str | None:
    """Why a league that cuts the lowest score each week, standing as `found` says, has no
    chance to survive to give for the week looked at: the week is before the league's first,
    its games are over and its cut has been made, or it comes after the next cut while the
    teams left in it are not known yet. They are not known while the week before it still has
    games to play, nor, once a team has been cut, while the next cut's games are over and
    Sleeper has yet to make it, since one team is taken to be cut each week.

    None for the week of the next cut, which before any team has been cut is no earlier than
    the latest week whose week before is over (`guillotine.earliest_cut`), as before a first
    cut that comes after the league's first week. None too for a week before the next cut that
    is still to play, as the count gives after a week with two cuts: the teams left play it.
    """
    week = context.week
    first = league.settings.start_week or 1
    if week < first:
        return matchup_report.not_started(first)
    if week > found.next_week:
        if found.left < found.teams and _played(context, found.next_week):
            return matchup_report.cut_to_come(week, found.next_week)
        if not _played(context, week - 1):
            return matchup_report.later_cut(week, found.next_week)
    if week < found.next_week and _played(context, week):
        return matchup_report.cut_done(week, found.next_week)
    return None


def _survival(
    context: Week,
    entry: LeagueLineup,
    rosters: Sequence[Roster],
    sides: Sequence[Matchup],
    *,
    locked: bool,
) -> TeamMatchup:
    """The chance to survive the week's cut in a league that cuts the lowest score each week,
    with the lineup as set and with the start/sit changes, or why there is none to give.

    `sides` is every team's side of the week, and `locked` says every game of it has kicked
    off. Every other team left counts as its lineup is set now, with the points so far, and
    all of them are projected in one run. A team Sleeper lists as your opponent is named, and
    its game left out. In a best-ball league every team left scores its best lineup of the
    week instead, as Sleeper sets it (`_best_ball_survival`).
    """
    league, lineup = entry.league, entry.lineup
    roster = find_roster(rosters, context.user.user_id)
    found = guillotine.cuts(league, rosters, earliest=_earliest_cut(context, league))
    if lineup is None or roster is None or found is None:
        return TeamMatchup(entry, skipped=matchup_report.NO_TEAM)
    if (skipped := _no_cut(context, league, found)) is not None:
        return TeamMatchup(entry, skipped=skipped)
    left = found.members or {item.roster_id for item in rosters if guillotine.in_league(item)}
    names = team_names(context.client, league, rosters)
    weeks = _LeagueWeeks(
        context,
        league,
        rosters,
        {team: name for team, name in names.items() if team in left},
        also=places(entry),
    )
    mine = next((item for item in sides if item.roster_id == roster.roster_id), None)
    theirs = find_opponent(sides, mine) if mine is not None else None
    paired_with = names.get(theirs.roster_id) if theirs is not None else None
    if league.settings.best_ball:
        outlook = _best_ball_survival(
            weeks, roster.roster_id, lineup.team_name, locked=locked, paired_with=paired_with
        )
        return TeamMatchup(entry, survival=outlook)
    outlooks = weeks.outlooks(context.week)
    scored = mine.players_points if mine is not None else {}
    now = context.now
    ours = side(
        lineup.team_name,
        [
            (item.slot, outlooks[item.player.player_id] if item.player else None)
            for item in lineup.starters
        ],
        now,
        scored,
    )
    mine_only = {player_id: outlooks[player_id] for player_id in places(entry)}
    advice = advise(lineup, mine_only, now, locked=locked)
    others = {
        team: weeks.side(team, context.week) for team in sorted(left) if team != roster.roster_id
    }
    outlook = assess_survival(
        ours,
        roster.roster_id,
        others,
        advice,
        now,
        scored,
        locked=locked,
        paired_with=paired_with,
    )
    return TeamMatchup(entry, survival=outlook)


def _best_ball_survival(
    weeks: _LeagueWeeks, mine: int, name: str, *, locked: bool, paired_with: str | None
) -> SurvivalOutlook:
    """The chance to survive this week's cut in a best-ball league that cuts the lowest score
    each week, for your team, `mine`, named `name`: each team left in `weeks` scores its best
    lineup of the week, from the players on its roster now (`_LeagueWeeks.best_lineups`).
    There are no changes or swaps, since Sleeper sets the lineup itself. `locked` says every
    game of the week has kicked off, and `paired_with` names the team Sleeper lists as your
    opponent, if it does."""
    week = weeks.context.week
    drawn = weeks.best_lineups(week)
    others = {team: weeks.pool_of(team, week) for team in sorted(weeks.rosters) if team != mine}
    return SurvivalOutlook(
        replace(weeks.pool_of(mine, week), team_name=name),
        mine,
        others,
        drawn.survival(mine),
        lowest=drawn.lowest,
        locked=locked,
        paired_with=paired_with,
        best_ball=drawn,
    )


def _with_median(
    context: Week,
    league: League,
    rosters: Sequence[Roster],
    outlook: MatchupOutlook,
    *,
    wanted: bool,
) -> MatchupOutlook:
    """The matchup with the chance to win the game against the median, as set and with the
    start/sit changes, in the regular season of a league that plays one.

    Every other team counts as its lineup is set this week, as the chance to make the
    playoffs counts it, and yours as in the matchup. Outside such a week, or unless
    `wanted`, the matchup is returned as it is.
    """
    roster = find_roster(rosters, context.user.user_id)
    plays = league.settings.league_average_match and not in_playoffs(league, context.week)
    if not wanted or not plays or roster is None:
        return outlook
    mine = roster.roster_id
    names = team_names(context.client, league, rosters)
    weeks = _LeagueWeeks(context, league, rosters, names)
    pairs = weeks.pairs(context.week) or []
    week = weeks.race_week(context.week, pairs)

    def chance(team: Side) -> float:
        scores = {**week.scores, mine: Score(team.points, team.spread)}
        return median_chance(replace(week, scores=scores), mine)

    later = chance(outlook.recommended) if outlook.recommended is not None else None
    return replace(outlook, median=chance(outlook.mine), recommended_median=later)


def _best_ball_team(  # noqa: PLR0913 - what `team_matchup` has read, passed on whole
    context: Week,
    entry: LeagueLineup,
    rosters: Sequence[Roster],
    sides: tuple[tuple[Matchup, Matchup], Sequence[Matchup]],
    weeks: tuple[tuple[int, ...], int] | None,
    *,
    locked: bool,
) -> TeamMatchup:
    """A team's matchup in a best-ball league, or why there is none.

    `sides` is your side of the week and your opponent's, then every team's side. The chance
    is for this week alone, so once every game of the week has kicked off (`locked`) the
    week is left to Sleeper, as a round of one week is.
    """
    if locked:
        return TeamMatchup(entry, skipped=matchup_report.LOCKED)
    found = _best_ball_matchup(context, entry, rosters, sides, weeks)
    return TeamMatchup(
        entry,
        found,
        skipped=matchup_report.NO_RIVAL_PLAYERS if found is None else None,
        median=bool(entry.league.settings.league_average_match),
    )


def _best_ball_matchup(
    context: Week,
    entry: LeagueLineup,
    rosters: Sequence[Roster],
    sides: tuple[tuple[Matchup, Matchup], Sequence[Matchup]],
    weeks: tuple[tuple[int, ...], int] | None,
) -> MatchupOutlook | None:
    """The chance to win a best-ball game, with each team scoring its best lineup of the week.

    `sides` is your side of the week and your opponent's, then every team's side, and `weeks`
    the playoff round's weeks when it lasts two. None when your opponent has no players who
    can score. In the regular season of a league that also plays each team against its
    median score, the chance to win that game comes with it, every other team scoring its
    best lineup of the week too.
    """
    league, lineup = entry.league, entry.lineup
    (mine, theirs), everyone = sides
    roster = next((found for found in rosters if found.roster_id == theirs.roster_id), None)
    if lineup is None or roster is None:
        return None
    plays = league.settings.league_average_match and not in_playoffs(league, context.week)
    others = [
        found for found in rosters if found.roster_id not in (mine.roster_id, theirs.roster_id)
    ]
    their_name = team_name(context.client, league, rosters, theirs.roster_id)
    their_lineup = build_lineup(league, roster, context.players, their_name)
    ids = [*places(entry), *roster.players]
    if plays:
        ids += [player_id for found in others for player_id in found.players]
    projected = context.projector.outlooks(
        league, ids, context.players, context.season, context.week
    )
    scored = {
        player_id: points
        for side_of in (*everyone, theirs, mine)
        for player_id, points in side_of.players_points.items()
    }
    outlooks = with_played(
        context.projector.for_lineups(projected, context.season, context.week),
        scored,
        context.now,
    )
    ours = pool(lineup, outlooks, context.now, scored)
    rival = pool(their_lineup, outlooks, context.now, scored)
    if not rival.entries:
        return None
    rest = None
    if plays:
        # The other teams are not shown, so they go by their rosters' numbers.
        rest = [
            pool(
                build_lineup(league, found, context.players, f"Team {found.roster_id}"),
                outlooks,
                context.now,
                scored,
            )
            for found in others
        ]
    found = best_ball(league.roster_slots.starting, ours, rival, others=rest)
    if weeks is not None:
        found = replace(found, round_weeks=weeks[0])
    return MatchupOutlook(ours, rival, found.chance, best_ball=found)


def matchup_chances(
    context: Week,
    lineups: Sequence[LeagueLineup],
    *,
    locked: bool = False,
    whole_round: bool = True,
    starters_only: bool = False,
) -> MatchupReport:
    """The chance to win each team's matchup this week, and after every kickoff if `locked`.

    In a playoff round over two weeks the chance is for the round, unless `whole_round` is
    False. `starters_only` leaves out the game against the median and best-ball leagues, as
    `team_matchup` says.
    """
    teams = [
        team_matchup(
            context,
            entry,
            locked=locked,
            whole_round=whole_round,
            starters_only=starters_only,
        )
        for entry in lineups
    ]
    note = source_note(context.projector.source)
    return MatchupReport(
        context.season, context.week, context.now, teams, note, context.season_notes
    )


class _LeagueWeeks:
    """Each team's starters in a week, worked out once each, for the playoffs, the race, a
    playoff round over two weeks and the chance to survive a week's cut.

    A week before this one counts at Sleeper's points once its games are over, and as each
    lineup is set, with the points so far, until then. This week counts as each lineup is set,
    and a later week as the start/sit engine would set each lineup, because nobody has set
    it yet. In a best-ball league that cuts the lowest score each week, the week of the next
    cut can count each team's best lineup of the week instead (`best_lineups`).
    """

    def __init__(  # noqa: PLR0913 - the players and outlooks to add are named
        self,
        context: Week,
        league: League,
        rosters: Sequence[Roster],
        names: Mapping[int, str],
        *,
        also: Iterable[str] = (),
        prefilled: Mapping[int, Mapping[str, PlayerOutlook]] | None = None,
    ) -> None:
        """The teams in `names`, by roster id, from `rosters`. `also` lists more players to
        project in each week's run, such as everyone on your lineup. `prefilled` holds
        outlooks a command has worked out already, by week, which are used in place of a run:
        a player a week's outlooks leave out is projected on his own."""
        self.context = context
        self.league = league
        self.names = names
        self.rosters = {roster.roster_id: roster for roster in rosters if roster.roster_id in names}
        self.also = frozenset(also)
        self.prefilled = prefilled or {}
        self._sides: dict[tuple[int, int], Side] = {}
        self._chances: dict[tuple[tuple[int, ...], int, int], float] = {}
        self._matchups: dict[int, dict[int, Matchup]] = {}
        self._outlooks: dict[int, dict[str, PlayerOutlook]] = {}

    def chance(self, weeks: tuple[int, ...], first: int, second: int) -> float:
        """The chance the first team outscores the second over a round's weeks.

        Each pair is worked out once: before the playoffs, every seeding the regular season
        may end with asks again for the same few.
        """
        key = (weeks, first, second)
        if key not in self._chances:
            sides = [(self.side(first, week), self.side(second, week)) for week in weeks]
            self._chances[key] = round_chance(sides)
        return self._chances[key]

    def pairs(self, week: int) -> list[tuple[int, int]] | None:
        """The games of a week, or None when Sleeper does not pair every team in it."""
        found = self._matchups_in(week)
        games: dict[int, list[int]] = {}
        for roster_id in self.rosters:
            item = found.get(roster_id)
            if item is None or item.matchup_id is None:
                return None
            games.setdefault(item.matchup_id, []).append(roster_id)
        if any(len(teams) != 2 for teams in games.values()):  # noqa: PLR2004 - two teams a game
            return None
        return [(first, second) for first, second in games.values()]

    def points(self, roster_id: int, week: int) -> float | None:
        """The points that decide a team's week: the commissioner's correction where there is
        one, or else Sleeper's points. None where it gives neither."""
        found = self._matchups_in(week).get(roster_id)
        if found is None:
            return None
        return found.points if found.custom_points is None else found.custom_points

    def has_game(self, roster_id: int, week: int) -> bool:
        """Whether Sleeper pairs a team with another in a week."""
        found = self._matchups_in(week).get(roster_id)
        return found is not None and found.matchup_id is not None

    def race_week(self, week: int, pairs: Sequence[tuple[int, int]]) -> RaceWeek:
        """Every team's score in a week of the regular season, and its games."""
        sides = {team: self.side(team, week) for team in self.rosters}
        scores = {team: Score(found.points, found.spread) for team, found in sides.items()}
        games = []
        for first, second in pairs:
            one, other = sides[first], sides[second]
            # What the gap's variance leaves out of the two teams' own is what they share.
            _, variance = gap(one, other)
            shared = (one.spread**2 + other.spread**2 - variance) / 2
            games.append(Game(first, second, shared))
        median = bool(self.league.settings.league_average_match)
        return RaceWeek(week, scores, games, median=median)

    def counted(self, week: int) -> Counted:
        """How a week counts: at Sleeper's points, as set, or as the start/sit engine would set it.

        A week counts as played once every game of it has been on for as long as a game
        lasts. A week the schedule has no games for counts as played too.
        """
        context = self.context
        if week > context.week:
            return Counted.ADVISED
        if week == context.week:
            return Counted.SET
        return Counted.PLAYED if _played(context, week) else Counted.SET

    def side(self, roster_id: int, week: int) -> Side:
        key = (roster_id, week)
        if key not in self._sides:
            self._sides[key] = self._work_out(roster_id, week)
        return self._sides[key]

    def pool_of(self, roster_id: int, week: int) -> Side:
        """The players of a team in `names` who can score in this week or a later one, from its
        roster as it is now, with Sleeper's points so far in this week: what a best-ball league
        starts each team's best lineup of the week from."""
        name = self.names[roster_id]
        lineup = build_lineup(self.league, self.rosters[roster_id], self.context.players, name)
        played = None
        if self.counted(week) is not Counted.ADVISED:
            played = self._matchups_in(week).get(roster_id)
        scored = played.players_points if played is not None else {}
        return pool(lineup, self._outlooks_in(week), self.context.now, scored)

    def best_lineups(self, week: int) -> BestBallSurvival:
        """Each team's best lineup of a week and its chance to have the week's lowest score,
        from one set of draws of every team's players (`best_ball_survival`), in a best-ball
        league that cuts the lowest score each week."""
        teams = {team: self.pool_of(team, week) for team in self.rosters}
        return best_ball_survival(self.league.roster_slots.starting, teams)

    def _work_out(self, roster_id: int, week: int) -> Side:
        name = self.names.get(roster_id, f"Team {roster_id}")
        now = self.context.now
        counted = self.counted(week)
        if counted is not Counted.ADVISED:
            played = self._matchups_in(week).get(roster_id)
            if counted is Counted.PLAYED:
                return scored(name, played.points or 0.0 if played else 0.0)
            if played is not None:
                outlooks = self._outlooks_in(week)
                starters = [
                    (slot, outlooks[player_id] if player_id else None)
                    for slot, player_id in _opponent_starters(self.league, played)
                ]
                return side(name, starters, now, played.players_points)
        roster = self.rosters.get(roster_id)
        if roster is None:
            return Side(name, ())
        lineup = build_lineup(self.league, roster, self.context.players, name)
        advice = advise(lineup, self._outlooks_in(week), now)
        return side(name, [(call.slot, call.player) for call in advice.calls], now, {})

    def _matchups_in(self, week: int) -> dict[int, Matchup]:
        if week not in self._matchups:
            found = self.context.client.matchups(self.league.league_id, week)
            self._matchups[week] = {item.roster_id: item for item in found}
        return self._matchups[week]

    def outlooks(self, week: int) -> Mapping[str, PlayerOutlook]:
        """Every team's players in a week, and those `also` lists, by player id."""
        return self._outlooks_in(week)

    def _outlooks_in(self, week: int) -> dict[str, PlayerOutlook]:
        """Every bracket team's players in a week, in one run of the projections, or from the
        outlooks given for the week, with a run only for those they leave out."""
        if week not in self._outlooks:
            ids = {player_id for roster in self.rosters.values() for player_id in roster.players}
            ids |= self.also
            scored: dict[str, float] = {}
            if week <= self.context.week:
                for item in self._matchups_in(week).values():
                    ids |= {player_id for player_id in item.starters if player_id != EMPTY_SLOT}
                    scored |= item.players_points
            given = self.prefilled.get(week, {})
            outlooks = {player_id: given[player_id] for player_id in ids if player_id in given}
            if missing := sorted(ids - outlooks.keys()):
                found = self.context.projector.outlooks(
                    self.league, missing, self.context.players, self.context.season, week
                )
                outlooks |= {outlook.player_id: outlook for outlook in found}
            self._outlooks[week] = with_played(
                self.context.projector.for_lineups(outlooks.values(), self.context.season, week),
                scored,
                self.context.now,
            )
        return self._outlooks[week]


def _played(context: Week, week: int) -> bool:
    """Whether every game of a week has been on for as long as a game lasts. A week the
    schedule has no games for counts as played."""
    return context.game_week().played(week)


def _record(roster: Roster) -> Record:
    found = roster.settings
    return Record(found.wins, found.losses, found.ties, found.points_for)


def _weeks_left(week: int, league: League, records: Mapping[int, Record]) -> range | str:
    """The regular season's weeks still to play from `week` on, or why they cannot be told.

    Sleeper adds a week's results to its standings once the week is over, so the games the
    standings hold say whether `week` is still to play.
    """
    settings = league.settings
    per_week = _results_a_week(settings)
    done = (week - (settings.start_week or 1)) * per_week
    last = (settings.playoff_week_start or 0) - 1
    counted = {record.wins + record.losses + record.ties for record in records.values()}
    if counted == {done}:
        return range(week, last + 1)
    if counted == {done + per_week}:
        return range(week + 1, last + 1)
    return playoffs_report.RACE_UNEVEN


def _bracket_places(bracket: Sequence[BracketMatch]) -> tuple[set[int], set[int]]:
    """The teams Sleeper's bracket holds before the playoffs, and those of them with a bye."""
    teams = {team for match in bracket for team in match.teams}
    byes = {team for match in bracket if match.round_number > 1 for team in match.teams}
    return teams, byes


def _race_reason(
    league: League, records: Mapping[int, Record], bracket: Sequence[BracketMatch]
) -> str | None:
    """Why the chance to make the playoffs cannot be given, or None when it can."""
    settings = league.settings
    if settings.divisions:
        return playoffs_report.RACE_DIVISIONS
    spots = settings.playoff_teams
    if not spots:
        return playoffs_report.RACE_NO_SPOTS
    teams, byes = _bracket_places(bracket)
    order = seeds(records)
    # Sleeper fills its bracket from the standings as they are, which checks the ranking.
    if teams and (
        teams != set(order[:spots])
        or byes != set(order[: len(byes)])
        or not seeded_in_order(bracket, order)
    ):
        return playoffs_report.RACE_SEEDS
    return None


def _follows_standings(
    league: League, records: Mapping[int, Record], bracket: Sequence[BracketMatch]
) -> bool:
    """Whether the bracket names the teams the standings put in it, seeded as they rank them, so
    that the two together say who makes the playoffs.

    A league that re-seeds may name no team on a bye until its first round is over. Its bracket
    follows the standings when the teams it leaves out are the best of them (`_reseeded_order`).
    """
    teams, byes = _bracket_places(bracket)
    if not teams:
        return False
    if _race_reason(league, records, bracket) is None:
        return True
    unnamed = _Bracket.of(league, bracket).reseeds and not byes
    return unnamed and not isinstance(_reseeded_order(league, records, bracket), str)


def _race(
    context: Week,
    league: League,
    mine: int,
    bracket: Sequence[BracketMatch],
    weeks: _LeagueWeeks,
) -> PlayoffRace | str | None:
    """The chance each team makes the playoffs, or why it cannot be given.

    None once the regular season's games are all played.
    """
    records = {roster_id: _record(roster) for roster_id, roster in weeks.rosters.items()}
    left = _weeks_left(context.week, league, records)
    if isinstance(left, str):
        return left
    if not left:
        return None
    reason = _race_reason(league, records, bracket)
    if reason is not None:
        return reason
    pairs = {week: weeks.pairs(week) for week in left}
    for week, found in pairs.items():
        if found is None:
            return playoffs_report.race_no_games(week)
    played = [weeks.race_week(week, found) for week, found in pairs.items() if found is not None]
    spots = league.settings.playoff_teams or 0
    byes = len(_bracket_places(bracket)[1])
    odds = race_odds(records, played, spots, byes)
    return PlayoffRace(mine, weeks.names, records, odds, spots, tuple(left))


def _no_title(
    context: Week, entry: LeagueLineup, rosters: Sequence[Roster] | None = None
) -> str | None:
    """Why a league has no chance at the title to give, before its bracket is read.

    A team Sleeper has cut from a league that cuts a team each week is told so. Any other team
    without players is told it has none, unless the league's season is over (`why_empty`): then
    it is answered as a team with players is, and `team_playoffs` sees to its bracket.

    A league that cuts a team each week has no playoffs, best ball or not. Where it has no
    chance to be the last team left to give (`_last_team`), as before its draft and once its
    season is over, it says when its last two teams play, from its `rosters` where they are
    given: when they played, once its season is over as `why_over` reads it, Sleeper listing it
    as complete included.
    """
    league, lineup = entry.league, entry.lineup
    if lineup is None:
        return playoffs_report.NO_TEAM
    if league.settings.best_ball and not league.is_guillotine:
        return playoffs_report.BEST_BALL
    earliest = _earliest_cut(context, league)
    over = why_over(league, context.week, rosters, earliest=earliest) is not None
    if not has_players(lineup):
        why = why_empty(league, lineup, context.week, rosters, earliest=earliest)
        if why is None or why == guillotine.CUT:
            return why or playoffs_report.NO_PLAYERS
    if (found := guillotine.cuts(league, rosters, earliest=earliest)) is not None:
        return playoffs_report.guillotine_no_playoffs(found.end, over=over)
    if not league.settings.playoff_week_start:
        return playoffs_report.NO_PLAYOFFS
    return None


def team_playoffs(context: Week, entry: LeagueLineup) -> TeamPlayoffs:
    """The chance to win a league's title from this week, or why there is none. In a league
    that cuts the lowest score each week, the chance to be the last team left in its place,
    while it has one to give (`_last_team`).

    A team without players in a league whose season is over is told who won the title, or that
    the season is over where the bracket does not say: a chance needs a lineup.
    """
    league, lineup = entry.league, entry.lineup
    cutting = _guillotine_rosters(context, league)
    if cutting is not None and (last := _last_team(context, entry, cutting)) is not None:
        return last
    skipped = _no_title(context, entry, cutting)
    first_week = league.settings.playoff_week_start
    if skipped is not None or lineup is None or not first_week:
        return TeamPlayoffs(entry, skipped=skipped)
    rosters = _rosters(context, league, cutting)
    roster = find_roster(rosters, context.user.user_id)
    if roster is None:
        return TeamPlayoffs(entry, skipped=playoffs_report.NOT_IN)
    names = {
        found.roster_id: team_name(context.client, league, rosters, found.roster_id)
        for found in rosters
    }
    names[roster.roster_id] = lineup.team_name
    weeks = _LeagueWeeks(context, league, rosters, names)
    bracket = context.client.winners_bracket(league.league_id)
    path = title_path(bracket)
    if not has_players(lineup) and not (path and path[-1].winner):
        over = why_over(league, context.week, cutting, earliest=_earliest_cut(context, league))
        return TeamPlayoffs(entry, skipped=over)
    race = None
    if context.week < first_week:
        race = _race(context, league, roster.roster_id, bracket, weeks)
    if isinstance(race, str):
        return replace(_title(context, entry, roster, bracket, weeks), race_skipped=race)
    return replace(_title(context, entry, roster, bracket, weeks, race), race=race)


def _last_team(
    context: Week, entry: LeagueLineup, rosters: Sequence[Roster]
) -> TeamPlayoffs | None:
    """The chance to be the last team left, in a league in play that cuts the lowest score
    each week, in place of the chance at the title. None where `_no_title` says why there is
    none: you have no team, a league before its draft or Sleeper listing it as complete, and a
    season over.

    A team Sleeper has cut still sees the teams left. Once one team is left it has won the
    league, which is said before the season reads as over. Each team's points so far are
    Sleeper's, from its standings. In a best-ball league the week of the next cut counts each
    team's best lineup of the week, as `matchups` counts it (`_guillotine`).

    Where Sleeper's week comes after the next cut's and `matchups` gives no chance to survive
    in it (`_no_cut`), Sleeper has yet to make that cut, so one of the teams with players will
    not play Sleeper's week, and the teams left and their weeks are not known: that is said in
    place of the chances.
    """
    league = entry.league
    if entry.lineup is None:
        return None
    # The teams left are counted only while the league is in play.
    earliest = _earliest_cut(context, league)
    found = guillotine.cuts(league, rosters, earliest=earliest)
    roster = find_roster(rosters, context.user.user_id)
    if found is None or not found.members or roster is None:
        return None
    names = {
        team: name
        for team, name in team_names(context.client, league, rosters).items()
        if team in found.members
    }
    points = {item.roster_id: _record(item).points for item in rosters if item.roster_id in names}
    start = league.settings.start_week or 1
    outlook = LastTeam(
        roster.roster_id,
        names,
        points,
        context.week,
        start,
        best_ball=bool(league.settings.best_ball),
    )
    if found.left == 1:
        return TeamPlayoffs(entry, last_team=outlook)
    if why_over(league, context.week, rosters, earliest=earliest) is not None:
        return None
    if _cut_to_make(context, league, found):
        unknown = playoffs_report.cut_to_make(context.week, found.next_week)
        cut = [guillotine.CUT] if outlook.cut else []
        return TeamPlayoffs(entry, skipped=" ".join([*cut, unknown]))
    first, end = _cut_weeks(context, league, found)
    survival = _guillotine(context, league, rosters, names, range(first, min(end, FINAL_WEEK) + 1))
    return TeamPlayoffs(entry, last_team=replace(outlook, survival=survival))


def _cut_to_make(context: Week, league: League, found: guillotine.Cuts) -> bool:
    """Whether Sleeper's week comes after the next cut's and `matchups` gives no chance to
    survive in it (`_no_cut`), so that Sleeper has yet to make that cut, and the teams left
    and their weeks are not known."""
    return context.week > found.next_week and _no_cut(context, league, found) is not None


def _cut_weeks(context: Week, league: League, found: guillotine.Cuts) -> tuple[int, int]:
    """The week of the next cut, which the chances to survive are from, and the week the
    teams left would play the last two in, at one cut a week, in a league standing as `found`
    says.

    The next cut's week is Sleeper's week while that week's games are still to play, as the
    chance to survive in `matchups` takes it, and the week after once they are over and the
    count has its cut made, before Sleeper's week moves on. Before the league's first week it
    is the league's first. Sleeper's week is taken too where it comes after the count's next
    cut and `matchups` still gives a chance to survive in it: `_last_team` gives no chances in
    any other week after the next cut's.
    """
    week = context.week
    start = league.settings.start_week or 1
    if week < start:
        first = start
    elif week < found.next_week and _played(context, week):
        first = week + 1
    else:
        first = week
    return first, first + found.left - 2


def _guillotine(  # noqa: PLR0913 - the outlooks a command has worked out are named
    context: Week,
    league: League,
    rosters: Sequence[Roster],
    names: Mapping[int, str],
    weeks: Iterable[int],
    *,
    prefilled: Mapping[int, Mapping[str, PlayerOutlook]] | None = None,
) -> Survival:
    """Each team left's chance to play in each of `weeks` and to be the last team left, in a
    league that cuts the lowest score each week, from the week of the next cut, the first of
    them.

    `names` gives the teams left, by roster id. Each team's score in a week is as the playoffs
    count it (`_LeagueWeeks`): Sleeper's week as each lineup is set, with the points so far,
    and a later week with the lineup the start/sit engine would set, from the roster as it is
    now. The first week's chance to survive is the exact one (`survival_chance`), which the
    later chances rest on (`survival_odds`). `prefilled` holds the outlooks a command has
    worked out already, by week, which are used in place of running the projections again.

    In a best-ball league the first week counts each team's best lineup of the week instead,
    as `matchups` counts it (`_LeagueWeeks.best_lineups`): its chance to survive is the share
    of the draws its best lineup does not score the least in, and the runs draw each team's
    score that week around its best lineup's, with its spread. A later week counts the
    lineup the start/sit engine would set, as in any league.
    """
    found = _LeagueWeeks(context, league, rosters, names, prefilled=prefilled)
    ahead = tuple(weeks)
    if not league.settings.best_ball:
        played = [found.race_week(week, []) for week in ahead]
        first = {team: survival_chance(played[0].scores, team) for team in names}
        return survival_odds(played, first)
    drawn = found.best_lineups(ahead[0])
    later = [found.race_week(week, []) for week in ahead[1:]]
    first = {team: drawn.survival(team) for team in names}
    return survival_odds([RaceWeek(ahead[0], drawn.scores, []), *later], first)


def _still_in(
    context: Week,
    league: League,
    rosters: Sequence[Roster],
    prefilled: Mapping[int, Mapping[str, PlayerOutlook]],
) -> tuple[Survival | None, int | None]:
    """Each team left's chance to still be in each week from the next cut's, in a league in
    play that cuts the lowest score each week, as `playoffs` plays the weeks out
    (`_guillotine`), for the waiver targets, the values and a trade to weight their weeks by.
    `prefilled` holds the command's own outlooks by week, every team's players among them, so
    the projections are not run again.

    None in any other league, before its draft or once Sleeper lists it as complete, while
    Sleeper has yet to make a cut whose week is over (`_cut_to_make`), as the playoffs page
    gives no chances then, and where no week after the next cut's is left by week 17, as in the
    week the last two teams play and once the season is over: every team left plays the next
    cut's week.

    None too when Sleeper does not give the week's matchups, which have the lineups and the
    points so far: the command goes on with every week in full, and the week comes second, for
    its report to say so. It is None in every other case.
    """
    if not league.is_guillotine:
        return None, None
    found = guillotine.cuts(league, rosters, earliest=_earliest_cut(context, league))
    if found is None or not found.members or found.left < 2:  # noqa: PLR2004 - a cut needs two
        return None, None
    if _cut_to_make(context, league, found):
        return None, None
    first, end = _cut_weeks(context, league, found)
    weeks = range(first, min(end, FINAL_WEEK) + 1)
    if len(weeks) < 2:  # noqa: PLR2004 - a week after the next cut's
        return None, None
    names = {
        team: name
        for team, name in team_names(context.client, league, rosters).items()
        if team in found.members
    }
    try:
        # Of Sleeper's answers it reads the week's matchups alone.
        return _guillotine(context, league, rosters, names, weeks, prefilled=prefilled), None
    except SleeperError as error:
        logger.warning("Could not read the week's lineups from Sleeper: %s", error)
        return None, context.week


def _weights(
    survival: Survival | None, roster: Roster | None, weeks: Iterable[int]
) -> dict[int, float] | None:
    """What each of a command's `weeks` counts for, by week, for a team in a league that cuts
    a team each week: its chance to still be in then, from `survival` (`week_weights`). None
    where there is no `survival`, and for a team that is not among the teams left."""
    if survival is None or roster is None or roster.roster_id not in survival.alive:
        return None
    return week_weights(survival, roster.roster_id, weeks)


@dataclass(frozen=True)
class _Bracket:
    """A league's playoff bracket, as the chance at the title and the weeks that count for a
    team both read it."""

    # The matches on the way to the title, and the weeks of each round.
    path: Sequence[BracketMatch]
    weeks: Mapping[int, tuple[int, ...]]
    # Whether re-seeding pairs its later rounds in another way than the path as drawn does.
    # Re-seeding pairs the best seed left with the worst after each round, so each round's
    # pairings then come from the seeds of the teams left in it.
    reseeds: bool

    @classmethod
    def of(cls, league: League, bracket: Sequence[BracketMatch]) -> _Bracket:
        settings = league.settings
        rounds = max((match.round_number for match in bracket), default=0)
        weeks = round_weeks(settings.playoff_week_start or 0, settings.playoff_round_type, rounds)
        reseeds = settings.playoff_seed_type == RESEEDED and rounds > SAME_RESEEDED
        return cls(title_path(bracket), weeks, reseeds)

    @property
    def teams(self) -> set[int]:
        """The teams it names on the way to the title. None in a bracket Sleeper has laid out
        but not filled."""
        return {team for match in self.path for team in match.teams}

    @property
    def says_who_plays(self) -> bool:
        """Whether each match after the first round names, for both its sides, the team or the
        match that team comes from."""
        return all(
            (match.team1 is not None or match.team1_from is not None)
            and (match.team2 is not None or match.team2_from is not None)
            for match in self.path
            if match.round_number > 1
        )

    def weeks_from_first(self, team: int) -> frozenset[int]:
        """The weeks of each round from the first one it names a team in: all that is known of a
        team still in, when whom it may meet later cannot be followed. The rounds before that one
        are its bye."""
        first = min(match.round_number for match in self.path if team in match.teams)
        return self._weeks_from(first)

    def weeks_after_a_bye(self) -> frozenset[int]:
        """The weeks of each round after the first: all that count for a team that may have a bye
        in it."""
        return self._weeks_from(2)

    def may_lack(self, team: int) -> bool:
        """Whether a team in none of its matches may be the one a side of the first round is
        still open for."""
        opening = [match for match in self.path if match.round_number == 1]
        return team not in self.teams and any(
            match.team1 is None or match.team2 is None for match in opening
        )

    def _weeks_from(self, first: int) -> frozenset[int]:
        return frozenset(
            week for number, weeks in self.weeks.items() if number >= first for week in weeks
        )


def _team_weeks(
    context: Week,
    league: League,
    rosters: Sequence[Roster],
    roster: Roster | None,
    ahead: Sequence[int],
) -> TeamWeeks:
    """Which of the weeks `ahead` count for a team of the league, `roster`, which may be any of
    its teams.

    First, second and third place are the only ones that count, in every league, as the owner
    chose on 2026-12-31, since those are paid. So a week of the playoffs counts when the team
    may play in it, as far as is known, a match on the way to the title or the game for third
    place, and every such week counts in full, however unlikely the team is to get there. A
    bye, a game for a lower place, one in the bracket of the teams that missed the playoffs and
    a week with no game count nothing. The regular season's weeks count until the team can no
    longer make the playoffs on wins (`_misses_on_wins`), and from then on nothing does, a later
    week that is asked for included.

    A week counts when it cannot be told: when the results or the bracket cannot be read, or
    the bracket does not say who plays (`_place_weeks`). Then this week alone counts nothing
    where Sleeper lists no game for the team in it, by the start/sit calls' own rule
    (`no_game`). Every week counts in a league without playoffs and in one that cuts a team
    each week, for which nothing is read here, and for a team that is not known. No projection
    is run.
    """
    start = league.settings.playoff_week_start
    if roster is None or league.is_guillotine or not start:
        return EVERY_WEEK
    if _final(league, rosters) is None:
        if context.this_week < start and _misses_on_wins(
            context, league, rosters, roster.roster_id
        ):
            return TeamWeeks(out=Out.PLAYOFFS)
        if context.week < start:
            return EVERY_WEEK
    idle = {context.week} if _no_playoff_game(context, league, roster) else set()
    try:
        found = _place_weeks(context, league, rosters, roster.roster_id)
    except SleeperNotFoundError:
        found = None
    if found is not None:
        if not found:
            return TeamWeeks(out=Out.PLACES)
        idle |= {week for week in ahead if week >= start and week not in found}
    if idle.issuperset(ahead):
        return TeamWeeks(out=Out.PLACES)
    return TeamWeeks(tuple(week for week in ahead if week in idle))


def _no_playoff_game(context: Week, league: League, roster: Roster) -> bool:
    """Whether Sleeper lists no game for a team this week, in a week of its league's playoffs
    in which it pairs other teams (`no_game`)."""
    if not in_playoffs(league, context.week):
        return False
    try:
        sides = context.client.matchups(league.league_id, context.week)
    except SleeperNotFoundError:
        return False
    return no_game(league, context.week, *_side_of(sides, roster)) is not None


def _misses_on_wins(
    context: Week, league: League, rosters: Sequence[Roster], roster_id: int
) -> bool:
    """Whether a team can no longer make its league's playoffs on wins, with regular-season
    games left: as many other teams as there are places already have more wins than it can
    reach by winning every result left to it. The results left are those from the week it is,
    whichever later one is looked at.

    Only where that is certain. In a league with divisions, or whose bracket does not follow
    the standings, who gets in is not known (`_follows_standings`), nor is it where Sleeper's
    standings do not match the weeks played so far or it has no bracket to check them by. The
    bracket is read only once the wins say that the team is out.
    """
    settings = league.settings
    records = {found.roster_id: _record(found) for found in rosters}
    left, spots = _weeks_left(context.this_week, league, records), settings.playoff_teams
    if isinstance(left, str) or not spots or settings.divisions:
        return False
    most = records[roster_id].won + len(left) * _results_a_week(settings)
    if past_reach(records, roster_id, most) < spots:
        return False
    try:
        bracket = context.client.winners_bracket(league.league_id)
    except SleeperNotFoundError:
        return False
    return _follows_standings(league, records, bracket)


def _place_weeks(  # noqa: PLR0911 - one return for each way it can and cannot be told
    context: Week, league: League, rosters: Sequence[Roster], roster_id: int
) -> frozenset[int] | None:
    """The weeks of the playoffs a team may play for first, second or third place in, as
    `place_weeks` gives them: none for a team that is out. None when that cannot be told.

    A round whose weeks are all over goes to the team Sleeper's points put ahead, whether or
    not Sleeper has filled its bracket in since, and any other may go either way
    (`_known_duel`), so no projection is needed. A team that has lost a match on the way to the
    title (`has_lost`) is followed from it alone. For any other the regular season's results have
    to be all in, so that the bracket is the final one. Before the playoffs begin it has to follow
    them too (`_follows_standings`), since it may have been read before the last of them.

    Where the re-seeding cannot be followed, or a later round names neither its teams nor where
    they come from, a team still in has every round from the first that names it
    (`weeks_from_first`), and a team in no match is out unless it may have a bye Sleeper has yet
    to name (`_may_have_bye`), which then has every round after the first. Nothing can be told of
    a team in no match while a side of the first round is open (`may_lack`).
    Raises SleeperNotFoundError when Sleeper has no bracket, or no games, to read.
    """
    found = context.client.winners_bracket(league.league_id)
    bracket, third = _Bracket.of(league, found), third_place(found)
    if not bracket.teams:
        return None
    # The points and the pairs alone are read from the weeks, for which no team needs a name.
    weeks = _LeagueWeeks(context, league, rosters, {})
    duel = _known_duel(weeks)
    odds = title_odds(bracket.path, bracket.weeks, duel)
    if has_lost(odds, roster_id):
        return place_weeks(odds, third, bracket.weeks, roster_id)
    records = {roster.roster_id: _record(roster) for roster in rosters}
    if (
        _final(league, rosters) is None
        or (
            not in_playoffs(league, context.this_week)
            and not _follows_standings(league, records, found)
        )
        or bracket.may_lack(roster_id)
    ):
        return None
    followed = bracket.says_who_plays
    if bracket.reseeds:
        order = _reseeded_order(league, records, found)
        if not isinstance(order, str):
            # Its rounds may not pair the teams left in them.
            with suppress(ValueError):
                odds = reseeded_odds(bracket.path, order, bracket.weeks, duel)
                return place_weeks(odds, third, bracket.weeks, roster_id)
        followed = False
    if not followed and roster_id in bracket.teams:
        return bracket.weeks_from_first(roster_id)
    until = max(context.week, context.this_week)
    if _may_have_bye(league, roster_id, bracket.path, bracket.weeks, weeks, until=until):
        return bracket.weeks_after_a_bye()
    return place_weeks(odds, third, bracket.weeks, roster_id)


def _known_duel(weeks: _LeagueWeeks) -> Duel:
    """Who wins a round, by what is known of it: once every game of its weeks is over, the
    team with more of Sleeper's points over them, and until then, on a tie, or where Sleeper
    gives no points for one of the two, either."""

    def duel(played: tuple[int, ...], first: int, second: int) -> float:
        context = weeks.context
        # A week the schedule has no games for counts as played, so a later one is not asked.
        if not all(week <= context.week and _played(context, week) for week in played):
            return 0.5
        gap = 0.0
        for week in played:
            ours, theirs = weeks.points(first, week), weeks.points(second, week)
            if ours is None or theirs is None:
                return 0.5
            gap += ours - theirs
        return 0.5 if gap == 0 else float(gap > 0)

    return duel


def _title(  # noqa: PLR0913, PLR0917 - what `team_playoffs` has read, passed on whole
    context: Week,
    entry: LeagueLineup,
    roster: Roster,
    bracket: Sequence[BracketMatch],
    weeks: _LeagueWeeks,
    race: PlayoffRace | None = None,
) -> TeamPlayoffs:
    """The chance to win the title through the bracket.

    With the chance to make the playoffs, it is through each bracket the regular season may
    end with. Without, it is through the bracket as Sleeper has it now.
    """
    first_week = entry.league.settings.playoff_week_start or 0
    drawn = _Bracket.of(entry.league, bracket)
    path, played, reseeds = drawn.path, drawn.weeks, drawn.reseeds
    teams = drawn.teams
    # A bracket Sleeper has laid out but not filled has no places to seed or follow yet.
    if not teams:
        return TeamPlayoffs(entry, skipped=playoffs_report.NO_BRACKET)
    # A team outside the bracket still sees it, and the headline says it is not in it.
    seeded = None
    try:
        if reseeds:
            records = {roster_id: _record(found) for roster_id, found in weeks.rosters.items()}
            order = _reseeded_order(entry.league, records, bracket)
            if isinstance(order, str):
                return _unfollowed(context, entry, roster, path, played, weeks, race, order)
            odds = reseeded_odds(path, order, played, weeks.chance)
            # Teams on a bye may not be on the path while their round is still unset.
            teams |= set(order)
        else:
            odds = title_odds(path, played, weeks.chance)
            # Where a later round names nobody, nobody can be followed into it.
            if race is None and not drawn.says_who_plays and not settled(odds, roster.roster_id):
                return TeamPlayoffs(entry, skipped=playoffs_report.UNSOURCED)
        if race is not None:
            order = seeds(race.records)
            slots = {team: order.index(team) for team in teams}
            seeded = seeded_title(path, slots, race.odds, played, weeks.chance, reseeds=reseeds)
            teams |= set(seeded.title)
    except ValueError:
        # A re-seeding bracket whose rounds do not pair the teams left in them.
        reason = playoffs_report.RESEEDS_ROUNDS
        return _unfollowed(context, entry, roster, path, played, weeks, race, reason)
    names = {team: weeks.names.get(team, f"Team {team}") for team in teams}
    scores = _match_scores(context, path, played, weeks) if seeded is None else {}
    outlook = PlayoffOutlook(
        roster.roster_id,
        names,
        odds,
        context.week,
        first_week,
        seeded,
        scores=scores,
        reseeds=reseeds,
    )
    return TeamPlayoffs(entry, outlook)


def _unfollowed(  # noqa: PLR0913, PLR0917 - what `_title` has read, and why
    context: Week,
    entry: LeagueLineup,
    roster: Roster,
    path: Sequence[BracketMatch],
    played: Mapping[int, tuple[int, ...]],
    weeks: _LeagueWeeks,
    race: PlayoffRace | None,
    reason: str,
) -> TeamPlayoffs:
    """A re-seeding league whose re-seeding cannot be followed, for `reason`.

    Re-seeding leaves alone who has won the title and who is out, so those are still told, but
    for a team that may have a bye Sleeper has yet to name; any chance at the title is left
    out, with the reason. A team is out only once it has lost a match on the way to the title
    or is in none of them (`settled`), since the bracket may name nobody in a later round.
    """
    odds = title_odds(path, played, weeks.chance)
    if race is not None or not settled(odds, roster.roster_id):
        return TeamPlayoffs(entry, skipped=reason)
    teams = {team for match in path for team in match.teams}
    outlook = PlayoffOutlook(
        roster.roster_id,
        {team: weeks.names.get(team, f"Team {team}") for team in teams},
        odds,
        context.week,
        entry.league.settings.playoff_week_start or 0,
        scores=_match_scores(context, path, played, weeks),
        reseeds=True,
        follows_reseeding=False,
        may_have_bye=_may_have_bye(entry.league, roster.roster_id, path, played, weeks),
    )
    return TeamPlayoffs(entry, outlook)


def _may_have_bye(  # noqa: PLR0913 - the optional argument is named
    league: League,
    mine: int,
    path: Sequence[BracketMatch],
    played: Mapping[int, tuple[int, ...]],
    weeks: _LeagueWeeks,
    *,
    until: int = 0,
) -> bool:
    """Whether a team, in no match of a bracket, may have a bye in it that it does not name.

    The first round's matches do not name the teams on a bye, and Sleeper may set the second
    round's teams only once the first is over. Until then the bracket names fewer teams than it
    holds: as many as the league says make the playoffs, or, where it does not say, the first
    round's and a bye for each place its winners leave open in a full second round. A team
    Sleeper gives a game in the first round's weeks has no bye: in the week looked at, or in any
    of them up to the week `until`, where one is given.
    """
    named = {team for match in path for team in match.teams}
    first = sum(match.round_number == 1 for match in path)
    held = league.settings.playoff_teams or first + 2 ** (len(played) - 1)
    if mine in named or len(named) >= held:
        return False
    looked = weeks.context.week
    asked = [week for week in played[1] if week == looked or week <= until]
    return not any(weeks.has_game(mine, week) for week in asked)


def _reseeded_order(
    league: League, records: Mapping[int, Record], bracket: Sequence[BracketMatch]
) -> list[int] | str:
    """The playoff teams in seed order, for a bracket that re-seeds after each round.

    Sleeper seeds by record and then points scored, which the bracket's first round checks:
    its teams and byes must be the best of the standings, paired as those seeds pair. When
    the seeds cannot be read, the reason: the bracket does not match the standings, the
    league has divisions, whose seeding is not documented, or it does not say how many
    teams make the playoffs.
    """
    settings = league.settings
    spots = settings.playoff_teams
    if settings.divisions:
        return playoffs_report.RESEEDS_DIVISIONS
    if not spots:
        return playoffs_report.RESEEDS_NO_SPOTS
    order = seeds(records)[:spots]
    first = {team for match in bracket if match.round_number == 1 for team in match.teams}
    byes = [team for team in order if team not in first]
    fits = first <= set(order) and byes == order[: len(byes)]
    return order if fits and seeded_in_order(bracket, order) else playoffs_report.RESEEDS


def _match_scores(
    context: Week,
    path: Sequence[BracketMatch],
    played: Mapping[int, tuple[int, ...]],
    weeks: _LeagueWeeks,
) -> dict[int, MatchScore]:
    """Each match's points so far, for the matches whose two teams are set.

    A week of a round counts once a starter of either team has kicked off in it: at Sleeper's
    points once it is over, and at the points so far while it is on.
    """
    scores = {}
    for match in path:
        first, second = match.team1, match.team2
        if first is None or second is None:
            continue
        started = tuple(
            week
            for week in played.get(match.round_number, ())
            if week <= context.week
            and (weeks.side(first, week).started or weeks.side(second, week).started)
        )
        if started:
            scores[match.number] = MatchScore(
                started,
                sum(weeks.side(first, week).so_far for week in started),
                sum(weeks.side(second, week).so_far for week in started),
            )
    return scores


def title_chances(context: Week, lineups: Sequence[LeagueLineup]) -> PlayoffsReport:
    """The chance to win each league's title, through its playoff bracket."""
    teams = [team_playoffs(context, entry) for entry in lineups]
    note = source_note(context.projector.source)
    return PlayoffsReport(
        context.season, context.week, context.now, teams, note, context.season_notes
    )


def exposure(
    context: Week, lineups: Sequence[LeagueLineup], bets: Sequence[Bet] | None
) -> Exposure:
    """What rides on each game this week. `bets` is the bet log, or None to leave it out.

    A game on Monday night still rides on its starters once it has kicked off, so the
    matchups are read after every kickoff too. A league whose matchups Sleeper does not give is
    left out whole: without your opponent's lineup nothing says how far a starter of yours moves
    the chance to win.
    """
    # It needs each team's starters this week alone, so neither the game against the median
    # nor a best-ball league, which has no starters set, is worked out.
    matchups = matchup_chances(context, lineups, locked=True, whole_round=False, starters_only=True)
    schedule = context.projector.dataset.schedule
    return tally(matchups, schedule, bets, context.players.values())
