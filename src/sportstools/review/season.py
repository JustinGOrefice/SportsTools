"""A season of the owner's lineups, reviewed league by league.

For each league the finished weeks are replayed under its own scoring, which gives what the
tool would have projected for every player who went on to play. Sleeper's matchups then
give the lineup the owner set each week and what every player on the team scored. No week
after a league's last counts in it, so week 18 counts in no league whose playoffs end
before it. A league Sleeper lists as complete may have ended before the last week its
settings give, as one that cuts a team each week does once it is down to its winner, and its
matchups say when (`ended_in`).

The command line calls this, and the web service can call the same function.
"""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Self

from sportstools.backtest.replay import Gaps, gaps_in, graded_weeks, replay_season
from sportstools.lineup.playoffs import last_week, league_weeks
from sportstools.projections.models import POSITIONS, Dataset, GameLog
from sportstools.projections.sources import source_factory
from sportstools.review.lineups import Idle, WeekReview, review_week
from sportstools.sleeper import SleeperClient
from sportstools.sleeper.lineup import LeagueLineup, find_opponent, find_roster
from sportstools.sleeper.models import LEAGUE_COMPLETE, League, Matchup, Player, User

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


def counted_weeks(lasts: Iterable[int], weeks: Sequence[int]) -> list[int]:
    """The weeks of `weeks` that count in at least one league, from the leagues' last weeks:
    none after the last of them. A review is headed with these."""
    last = max(lasts, default=0)
    return [week for week in weeks if week <= last]


def ended_before(last: int, weeks: Sequence[int]) -> int | None:
    """A league's last week, `last`, when a review graded on `weeks` grades later weeks
    elsewhere, so that nothing after it is graded in the league. None when it grades none."""
    return last if weeks and weeks[-1] > last else None


def ended_in(matchups: Mapping[int, Sequence[Matchup]]) -> int | None:
    """The week a league ended in, from Sleeper's matchups of its weeks, by week, where they
    show that it was over before the last of them. None where they do not.

    Sleeper's documentation does not say what the matchups show once a league is over. In the
    leagues that cut a team each week seen so far, Sleeper showed a team without players from
    the week after it was cut, and players again for many of those teams in some weeks after
    the league was over. So a team is out from the first week Sleeper shows it without players
    after a week with them, and the league is over once one team or none is left that is not
    out, or once a team that is out has players again while fewer teams are left than are out.
    It ended in the last week read before then. A team with players in every week, such as the
    winner, is never out. A team that is out and has players again while at least as many
    teams are left as are out, as when a team's roster is emptied and filled again, is back
    in. A week with no side, as Sleeper answers for a week it has nothing on, says nothing
    either way.
    """
    fielded: set[int] = set()
    out: set[int] = set()
    before: int | None = None
    for week in sorted(matchups):
        sides = matchups[week]
        if not sides:
            continue
        playing = {found.roster_id for found in sides if found.players}
        if playing & out and len(fielded - out) < len(out):
            return before
        emptied = {found.roster_id for found in sides if not found.players} & fielded
        out = (out - playing) | emptied
        fielded |= playing
        if out and len(fielded - out) <= 1:
            return before
        before = week
    return None


def review_last(client: SleeperClient, league: League, weeks: Iterable[int]) -> int:
    """A league's last week in a review of the finished `weeks`: as `last_week` gives it, from
    its settings, or in a league Sleeper lists as complete, the week its matchups show it ended
    in, where they show one (`ended_in`). Sleeper lists every league of a season that is over as
    complete, so the status alone does not say when a league ended. Only a league listed as
    complete has its matchups read, for its weeks up to the last its settings give."""
    last = last_week(league)
    if league.status != LEAGUE_COMPLETE:
        return last
    ended = ended_in(
        {week: client.matchups(league.league_id, week) for week in weeks if week <= last}
    )
    return last if ended is None else ended


# Each league's last week in a review, by its id, as `review_last` reads it.
Lasts = Mapping[str, int]


def read_lasts(
    client: SleeperClient, leagues: Iterable[League], weeks: Sequence[int], known: Lasts
) -> dict[str, int]:
    """The last week of each league in a review of the finished `weeks`, with those `known`
    already, which are not read again."""
    found = dict(known)
    for league in leagues:
        if league.league_id not in found:
            found[league.league_id] = review_last(client, league, weeks)
    return found


def last_of(lasts: Lasts, league: League) -> int:
    """A league's last week in a review: as `lasts` has it, or else as its settings give it."""
    return lasts.get(league.league_id, last_week(league))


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
    # The games with no statistics, in the weeks looked at and in those that wait for them.
    gaps: Gaps = field(default_factory=Gaps)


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

    The statistics do not follow everyone: a team defence has none when nflverse's team
    statistics could not be read, and neither has a player who has yet to play. Such a
    player is on a bye when the team Sleeper lists him on had no game, as the weekly
    commands work it out. He is never counted as not having played, because without
    statistics there is no telling. Neither is a player whose team's game has no statistics
    at all, nor one Sleeper gave points, who did play.
    """
    unpublished = {
        team
        for game in dataset.unpublished(season)
        if game.week == week
        for team in (game.home, game.away)
    }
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
        if team is not None and dataset.schedule.game_for(season, week, team) is None:
            byes.add(player_id)
        elif team not in unpublished and not matchup.players_points.get(player_id):
            absent.add(player_id)
    return Idle(byes=byes, absent=absent)


def counts(league: League, matchup: Matchup, week: int) -> bool:
    """Whether a week's lineup was one the owner had a reason to set.

    A team with no players did not exist yet, or has been eliminated. In the league's
    playoff weeks a team without a game has a bye or is out, and its lineup decides
    nothing. A regular-season week counts with or without an opponent, because some
    leagues have none. No week after the league's last counts: the last week of its
    playoffs, or week 17 where its settings do not say, as in a league without playoffs, or
    in a league that cuts a team each week the week its settings give its last two teams.
    """
    if not matchup.players or week > last_week(league):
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
    # Every finished week of the season that can be graded, in order (`graded_weeks`): none
    # until its statistics are out.
    finished: Sequence[int]
    # The weeks to review: all of them, or the one asked for. Empty when there is none.
    weeks: Sequence[int]
    # The projection source the tool's lineups come from, by its name.
    source: str
    # Each league's last week, by its id, once `ended` has read it. Any other league's is the
    # last its settings give.
    lasts: Lasts = field(default_factory=dict)
    # The games with no statistics, in the weeks to review and in those that wait for them.
    gaps: Gaps = field(default_factory=Gaps)

    def ended(self, client: SleeperClient, leagues: Iterable[League]) -> Self:
        """The weeks to review, with the last week of each of the leagues read, from its
        matchups where Sleeper lists it as complete (`review_last`)."""
        return replace(self, lasts=read_lasts(client, leagues, self.finished, self.lasts))

    def last(self, league: League) -> int:
        """A league's last week: none after it is reviewed."""
        return last_of(self.lasts, league)

    def of(self, league: League) -> Self:
        """The weeks to review in one league: none after its last week."""
        last = self.last(league)
        return replace(
            self,
            finished=league_weeks(last, self.finished),
            weeks=league_weeks(last, self.weeks),
        )


def past_weeks(dataset: Dataset, season: int, source: str, week: int | None = None) -> Past:
    """The finished weeks of a season, to review them all or only the one asked for."""
    finished = graded_weeks(dataset, season)
    weeks = [number for number in finished if week is None or number == week]
    gaps = gaps_in(dataset, season).within(lambda number: week is None or number == week)
    return Past(dataset, season, finished, weeks, source, gaps=gaps)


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
        return TeamReview(entry, (), after_last(asked[-1], past.last(league)))
    dataset, season = past.dataset, past.season
    # Every position, team defences included, as the weekly start/sit calls project them.
    replayed = replay_season(
        dataset, season, league.scoring, source=source_factory(past.source), positions=POSITIONS
    )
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
    """Review the lineups the owner set in each league, each to its last week, which for a
    league Sleeper lists as complete is read from its matchups (`review_last`).

    The review is headed with the weeks that count in at least one league. With none to look
    at, no team is reviewed.
    """
    past = past.ended(client, [entry.league for entry in lineups])
    lasts = [past.last(entry.league) for entry in lineups]
    weeks = counted_weeks(lasts, past.weeks)
    if not weeks:
        return SeasonReview(past.season, weeks, past.source, [])
    gaps = past.gaps.within(lambda week: week <= max(lasts))
    players = client.players()
    teams = [review_team(client, user, entry, players, past) for entry in lineups]
    return SeasonReview(past.season, weeks, past.source, teams, gaps)
