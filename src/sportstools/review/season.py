"""A season of the owner's lineups, reviewed league by league.

For each league the finished weeks are replayed under its own scoring, which gives what the
tool would have projected for every player who went on to play. Sleeper's matchups then
give the lineup the owner set each week and what every player on the team scored. No week
after a league's last counts in it, so week 18 counts in no league whose playoffs end
before it.

The command line calls this, and the web service can call the same function.
"""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Self

from sportstools.backtest.replay import graded_weeks, replay_season
from sportstools.lineup.playoffs import last_week, league_weeks
from sportstools.projections.models import Dataset, GameLog
from sportstools.projections.sources import source_factory
from sportstools.review.lineups import Idle, WeekReview, review_week
from sportstools.sleeper import SleeperClient
from sportstools.sleeper.lineup import LeagueLineup, find_opponent, find_roster
from sportstools.sleeper.models import League, Matchup, Player, User

NO_TEAM = "You have no team in this league."
BEST_BALL = (
    "This is a best-ball league. Sleeper picks the lineup, so there is no start/sit decision "
    "to review."
)
NO_WEEKS = "No finished week has a lineup of yours to review."


def after_last(week: int, last: int) -> str:
    """Why a week asked for alone is not reviewed in a league whose last week, `last`, comes
    before it."""
    return f"Week {week} comes after this league's last week, week {last}, so it is not reviewed."


def counted_weeks(leagues: Iterable[League], weeks: Sequence[int]) -> list[int]:
    """The weeks of `weeks` that count in at least one of the leagues: none after the last
    week of every one of them. A review is headed with these."""
    last = max((last_week(league.settings) for league in leagues), default=0)
    return [week for week in weeks if week <= last]


def ended_before(league: League, weeks: Sequence[int]) -> int | None:
    """A league's last week, when a review graded on `weeks` grades later weeks elsewhere, so
    that nothing after it is graded in the league. None when it grades none."""
    last = last_week(league.settings)
    return last if weeks and weeks[-1] > last else None


@dataclass(frozen=True)
class TeamReview:
    entry: LeagueLineup
    weeks: tuple[WeekReview, ...]
    # Why there is nothing to review, when there is not.
    skipped: str | None = None


@dataclass(frozen=True)
class SeasonReview:
    season: int
    # The finished weeks looked at, in order.
    weeks: Sequence[int]
    # The projection source the tool's lineups came from, by its name.
    source: str
    teams: Sequence[TeamReview]


def team_that_week(
    logs: Sequence[GameLog], season: int, week: int, listed: str | None
) -> str | None:
    """The team a player was on in a week he has no statistics for.

    The team of his last game before it that season, or else of his first game after it.
    With no game that season, `listed`: the team Sleeper has him on now.
    """
    earlier = [log.team for log in logs if log.season == season and log.week < week]
    if earlier:
        return earlier[-1]
    later = [log.team for log in logs if log.season == season and log.week > week]
    return later[0] if later else listed


def idle_players(
    matchup: Matchup, players: Mapping[str, Player], dataset: Dataset, season: int, week: int
) -> Idle:
    """The players on a team with no statistics for a week, apart by whether their team played.

    A bye is in the schedule before the week, where nothing here says beforehand that a
    player whose team played would not.

    The statistics do not follow everyone: a team defence has none, and neither has a
    player who has yet to play. Such a player is on a bye when the team Sleeper lists him
    on had no game, as the weekly commands work it out. He is never counted as not having
    played, because without statistics there is no telling.
    """
    byes: set[str] = set()
    absent: set[str] = set()
    for player_id in (*matchup.starters, *matchup.players):
        listed = players[player_id].team if player_id in players else None
        logs = dataset.logs.get(player_id)
        if logs is None:
            if listed is not None and dataset.schedule.game_for(season, week, listed) is None:
                byes.add(player_id)
            continue
        if any(log.when == (season, week) for log in logs):
            continue
        team = team_that_week(logs, season, week, listed)
        on_bye = team is not None and dataset.schedule.game_for(season, week, team) is None
        (byes if on_bye else absent).add(player_id)
    return Idle(byes=byes, absent=absent)


def counts(league: League, matchup: Matchup, week: int) -> bool:
    """Whether a week's lineup was one the owner had a reason to set.

    A team with no players did not exist yet, or has been eliminated. In the league's
    playoff weeks a team without a game has a bye or is out, and its lineup decides
    nothing. A regular-season week counts with or without an opponent, because some
    leagues have none. No week after the league's last counts: the last week of its
    playoffs, or week 17 where its settings do not say, as in a league without playoffs.
    """
    if not matchup.players or week > last_week(league.settings):
        return False
    # Sleeper gives 0 to a league without playoffs.
    start = league.settings.playoff_week_start or 0
    in_playoffs = 0 < start <= week
    return matchup.matchup_id is not None or not in_playoffs


@dataclass(frozen=True)
class Past:
    """The finished weeks to review, and what replaying them takes."""

    dataset: Dataset
    season: int
    # Every finished week of the season, in order. Empty until its statistics are out.
    finished: Sequence[int]
    # The weeks to review: all of them, or the one asked for. Empty when there is none.
    weeks: Sequence[int]
    # The projection source the tool's lineups come from, by its name.
    source: str

    def of(self, league: League) -> Self:
        """The weeks to review in one league: none after its last week."""
        settings = league.settings
        return replace(
            self,
            finished=league_weeks(settings, self.finished),
            weeks=league_weeks(settings, self.weeks),
        )


def past_weeks(dataset: Dataset, season: int, source: str, week: int | None = None) -> Past:
    """The finished weeks of a season, to review them all or only the one asked for."""
    finished = graded_weeks(dataset, season)
    weeks = [number for number in finished if week is None or number == week]
    return Past(dataset, season, finished, weeks, source)


def review_team(
    client: SleeperClient,
    user: User,
    entry: LeagueLineup,
    players: Mapping[str, Player],
    past: Past,
) -> TeamReview:
    """The owner's lineups in one league, week by week, to its last week."""
    league = entry.league
    roster = find_roster(client.rosters(league.league_id), user.user_id)
    if entry.lineup is None or roster is None:
        return TeamReview(entry, (), NO_TEAM)
    if league.settings.best_ball:
        return TeamReview(entry, (), BEST_BALL)
    asked, past = past.weeks, past.of(league)
    if asked and not past.weeks:
        # Only a week asked for alone can come after the league's last.
        return TeamReview(entry, (), after_last(asked[-1], last_week(league.settings)))
    dataset, season = past.dataset, past.season
    replayed = replay_season(dataset, season, league.scoring, source=source_factory(past.source))
    projected = {
        week.week: {player.player_id: player for player in week.players} for week in replayed
    }
    reviews = []
    # Whether the team has had players in an earlier week.
    fielded = False
    for week in past.finished:
        if week > max(past.weeks, default=0):
            break
        matchups = client.matchups(league.league_id, week)
        mine = next((item for item in matchups if item.roster_id == roster.roster_id), None)
        if mine is not None and fielded and not mine.players:
            # The team has been eliminated. Sleeper empties its roster, and whatever it
            # shows for the weeks after that was not a lineup the owner set.
            break
        fielded = fielded or (mine is not None and bool(mine.players))
        if mine is None or week not in past.weeks or not counts(league, mine, week):
            continue
        reviews.append(
            review_week(
                league,
                week,
                mine,
                players,
                projected.get(week, {}),
                idle=idle_players(mine, players, dataset, season, week),
                opponent=find_opponent(matchups, mine),
            )
        )
    return TeamReview(entry, tuple(reviews), None if reviews else NO_WEEKS)


def review_season(
    client: SleeperClient, user: User, lineups: Sequence[LeagueLineup], past: Past
) -> SeasonReview:
    """Review the lineups the owner set in each league, each to its last week.

    The review is headed with the weeks that count in at least one league. With none to look
    at, no team is reviewed.
    """
    weeks = counted_weeks((entry.league for entry in lineups), past.weeks)
    if not weeks:
        return SeasonReview(past.season, weeks, past.source, [])
    players = client.players()
    teams = [review_team(client, user, entry, players, past) for entry in lineups]
    return SeasonReview(past.season, weeks, past.source, teams)
