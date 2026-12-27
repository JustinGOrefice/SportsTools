"""The drafts of the owner's leagues, read from Sleeper and graded on the season's results.

Sleeper's documented draft calls give each of a league's drafts and every pick made in it.
The points are worked out here, from nflverse's statistics for the finished weeks under
the league's own scoring: Sleeper's matchups only hold the players a team had, and a draft
is graded against players nobody picked as well. No week after a league's last counts in it,
which in a league Sleeper lists as complete is read from its matchups (`review_last`).

The command line calls this, and the web service can call the same function.
"""

from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime
from typing import Self

from sportstools.backtest.replay import Gaps, gaps_in
from sportstools.lineup.playoffs import league_weeks
from sportstools.projections.models import PLAYER_POSITIONS, POSITIONS, Dataset
from sportstools.review.draft import (
    DraftSummary,
    GradedPick,
    Outcome,
    Pick,
    grade_draft,
    summarize,
)
from sportstools.review.season import (
    NO_TEAM,
    Lasts,
    counted_weeks,
    ended_before,
    last_of,
    read_lasts,
)
from sportstools.review.today import (
    DraftWorths,
    LeagueWorths,
    Today,
    by_rookie_worth,
    draft_worths,
)
from sportstools.sleeper import SleeperClient
from sportstools.sleeper.lineup import LeagueLineup, find_roster
from sportstools.sleeper.models import (
    DYNASTY_LEAGUE_TYPE,
    EMPTY_SLOT,
    Draft,
    DraftPick,
    League,
    Player,
    Roster,
    ScoringSettings,
    Transaction,
    User,
)
from sportstools.values.picks import MOST_ROOKIE_ROUNDS

NO_DRAFT = "Sleeper lists no draft for this league."
UNFINISHED = "This draft has not finished."
AUCTION = "This was an auction draft. Prices are not reviewed yet."
NO_PICKS = "Your team made no pick in this draft."
NO_WEEKS_SINCE = "No week has finished since this draft, so there is nothing to grade it on."


@dataclass(frozen=True)
class DraftReview:
    draft: Draft
    # The picks the owner's team made, in the order they were made, the ones it traded for
    # among them. Empty when the draft is not reviewed.
    picks: tuple[GradedPick, ...] = ()
    # None when the draft is not reviewed.
    summary: DraftSummary | None = None
    # Whether the league's rosters carried over into this draft. Then the players on them
    # were not there to pick, and only the players picked later and that year's undrafted
    # rookies count as still on the board.
    carried_over: bool = False
    # Why the draft is not reviewed, when it is not.
    skipped: str | None = None
    # The weeks the picks are graded on, when the draft ended after the season had begun
    # and the weeks before it do not count. Empty when every finished week counts.
    late_weeks: Sequence[int] = ()
    # The picks that began as the owner's team's and were made by another team, after a
    # trade: what was taken with what he gave up.
    traded_away: tuple[GradedPick, ...] = ()
    # Every pick on draft day against today, by its number in the draft. None when the
    # league has no worth today.
    worths: DraftWorths | None = None


@dataclass(frozen=True)
class TeamDrafts:
    entry: LeagueLineup
    drafts: tuple[DraftReview, ...] = ()
    # Why there is nothing to review, when there is not.
    skipped: str | None = None
    # Why the league's picks have no worth today, when the review was asked for it and they
    # have none.
    no_today: str | None = None
    # The league's last week, when the review grades later weeks in another league. Nothing
    # after it is graded here.
    last_week: int | None = None


@dataclass(frozen=True)
class DraftsReview:
    season: int
    # The finished weeks the picks are graded on, in order. Empty when there is none.
    weeks: Sequence[int]
    teams: Sequence[TeamDrafts]
    # The games with no statistics, in those weeks and in those that wait for them.
    gaps: Gaps = field(default_factory=Gaps)


@dataclass(frozen=True)
class Results:
    """What the picks are graded on, shared by every league."""

    dataset: Dataset
    season: int
    # The finished weeks counted, in order.
    weeks: Sequence[int]
    # How many seasons a player drafted as a rookie that year has behind him now, which
    # is how Sleeper's player list tells that year's rookies from everyone else.
    rookie_years: int = 0
    # Each league's last week, by its id, once `ended` has read it. Any other league's is the
    # last its settings give.
    lasts: Lasts = field(default_factory=dict)

    def ended(self, client: SleeperClient, leagues: Iterable[League]) -> Self:
        """What the picks and moves are graded on, with the last week of each of the leagues
        read, from its matchups where Sleeper lists it as complete (`review_last`)."""
        return replace(self, lasts=read_lasts(client, leagues, self.weeks, self.lasts))

    def last(self, league: League) -> int:
        """A league's last week: none after it is graded."""
        return last_of(self.lasts, league)

    def of(self, league: League) -> Self:
        """What one league's picks and moves are graded on: no week after its last."""
        return replace(self, weeks=league_weeks(self.last(league), self.weeks))

    def counted(self, leagues: Iterable[League]) -> Self:
        """What a review of these leagues is graded on: the weeks that count in at least one."""
        return replace(
            self, weeks=counted_weeks((self.last(league) for league in leagues), self.weeks)
        )

    def gaps(self, leagues: Iterable[League]) -> Gaps:
        """The games with no statistics, in the weeks that count in at least one of these
        leagues."""
        last = max((self.last(league) for league in leagues), default=0)
        return gaps_in(self.dataset, self.season).within(lambda week: week <= last)


def rookie_years(client: SleeperClient, season: int) -> int:
    """How many seasons a player who was a rookie in `season` has behind him now.

    Sleeper counts a player's seasons from the one he was a rookie in.
    """
    return max(int(client.state().season) - season, 0)


def weeks_since(draft: Draft, results: Results) -> list[int]:
    """The finished weeks that kicked off after the draft was over.

    A draft held once the season is under way is graded on the weeks after it only: what
    a player scored before he was picked says nothing about the pick. A week counts when
    Sleeper gives the draft no time, or the schedule gives the week's games none.
    """
    return weeks_after(draft.ended, results)


def first_kickoffs(results: Results) -> dict[int, datetime]:
    """When the first game of each week of the season kicked off, by the schedule, for the
    weeks whose games it gives a time."""
    first: dict[int, datetime] = {}
    for game in results.dataset.schedule.games:
        if game.season == results.season and game.kickoff is not None:
            first[game.week] = min(first.get(game.week, game.kickoff), game.kickoff)
    return first


def last_kickoffs(results: Results) -> dict[int, datetime]:
    """When the last game of each week of the season kicked off, by the schedule, for the
    weeks whose games it gives a time."""
    last: dict[int, datetime] = {}
    for game in results.dataset.schedule.games:
        if game.season == results.season and game.kickoff is not None:
            last[game.week] = max(last.get(game.week, game.kickoff), game.kickoff)
    return last


def week_starts(results: Results) -> dict[int, datetime | None]:
    """When the first game of each finished week counted kicked off, in order. None for a
    week whose games the schedule gives no time."""
    first = first_kickoffs(results)
    return {week: first.get(week) for week in results.weeks}


def weeks_after(moment: datetime | None, results: Results) -> list[int]:
    """The finished weeks whose first game kicked off after `moment`.

    Every finished week when `moment` is None. A week whose games the schedule gives no
    time counts.
    """
    if moment is None:
        return list(results.weeks)
    first = first_kickoffs(results)
    return [week for week in results.weeks if week not in first or first[week] > moment]


def season_outcomes(
    results: Results, scoring: ScoringSettings, players: Mapping[str, Player]
) -> dict[str, Outcome]:
    """What each player with statistics in the weeks graded has scored under `scoring`."""
    weeks = set(results.weeks)
    outcomes = {}
    for player_id, logs in results.dataset.logs.items():
        played = [log for log in logs if log.season == results.season and log.week in weeks]
        if not played:
            continue
        listed = players.get(player_id)
        # Sleeper's position, when it is one the statistics follow, and else nflverse's.
        position = listed.position if listed and listed.position in POSITIONS else None
        outcomes[player_id] = Outcome(
            player_id=player_id,
            name=listed.name if listed else f"Unknown player {player_id}",
            position=position or results.dataset.positions.get(player_id, ""),
            points=round(sum(scoring.points(log.stats) for log in played), 2),
            games=len(played),
        )
    return outcomes


def roster_name(roster_id: int) -> str:
    """The name a team's picks go under."""
    return f"roster {roster_id}"


def drafter_of(pick: DraftPick) -> str:
    """The team a pick was made for.

    A pick counts for the roster it went to. Sleeper also gives the user who entered it,
    who can be a co-owner or the commissioner, so that only stands in when the pick names
    no roster.
    """
    if pick.roster_id is not None:
        return roster_name(pick.roster_id)
    return pick.picked_by or "nobody"


def board_pick(
    pick: DraftPick,
    teams: int,
    scored: LeagueResults,
    first_owner: int | None = None,
) -> Pick:
    """A pick as the grading reads it, with what the player went on to score.

    `first_owner` is the roster the pick's column of the draft board began with. Sleeper
    leaves a traded pick in that column, so a pick made there by another roster was
    traded. A pick has what he scored only at a position whose statistics are here
    (`LeagueResults.followed`).
    """
    traded = None not in (first_owner, pick.roster_id) and first_owner != pick.roster_id
    listed = scored.players.get(pick.player_id)
    name = listed.name if listed else pick.metadata.name or f"Unknown player {pick.player_id}"
    # His position when he was picked, which Sleeper keeps with the pick.
    position = pick.metadata.position or (listed.position if listed else None)
    outcome = None
    if position is not None and position in scored.followed:
        found = scored.outcomes.get(pick.player_id)
        # A player the statistics follow who has none for these weeks did not play.
        outcome = Outcome(
            player_id=pick.player_id,
            name=name,
            position=position,
            points=found.points if found else 0.0,
            games=found.games if found else 0,
        )
    return Pick(
        pick_no=pick.pick_no,
        round=pick.round,
        slot=(pick.pick_no - 1) % teams + 1,
        drafter=drafter_of(pick),
        name=name,
        position=position,
        outcome=outcome,
        keeper=bool(pick.is_keeper),
        traded_from=roster_name(first_owner) if traded and first_owner is not None else None,
    )


def carries_rosters_over(league: League) -> bool:
    """Whether the league's teams came into this season's draft with players already."""
    return league.settings.type == DYNASTY_LEAGUE_TYPE and league.previous_league_id is not None


def _teams(draft: Draft, league: League, picks: Sequence[DraftPick]) -> int:
    """How many picks a round of the draft has."""
    counted = len({pick.roster_id for pick in picks})
    return draft.settings.teams or league.total_rosters or counted or 1


@dataclass(frozen=True)
class LeagueResults:
    """What one league's picks are graded on."""

    players: Mapping[str, Player]
    # What each player with statistics has scored under the league's rules.
    outcomes: Mapping[str, Outcome]
    # See `Results.rookie_years`.
    rookie_years: int = 0
    # The players taken in any of the league's finished drafts. A player another draft
    # took was on a roster, or was kept for that draft, so he was on no other board.
    taken: Collection[str] = ()
    # The positions whose statistics are here (`Dataset.followed`).
    followed: Collection[str] = PLAYER_POSITIONS


def held_players(roster: Roster) -> set[str]:
    """Every player on a roster, the reserve and taxi lists included."""
    found = {*roster.players, *roster.starters, *roster.reserve, *roster.taxi}
    return found - {EMPTY_SLOT}


def _made(transaction: Transaction) -> int | None:
    """When a transaction went through, or else when it was proposed, in milliseconds."""
    return transaction.status_updated or transaction.created


# Players who joined the league's rosters at one moment, in milliseconds since 1970, such as
# the players an earlier draft took as it ended.
Joined = tuple[int, Collection[str]]


def rostered_before(
    client: SleeperClient, league: League, draft: Draft, earlier: Sequence[Joined] = ()
) -> frozenset[str]:
    """Who was on the league's rosters as a draft began.

    In a league whose rosters carried over into it from the season before, the previous
    season's league, which Sleeper names, keeps its rosters as that season left them. The
    players `earlier` holds joined them at their moments, such as those a rookie draft held
    before this one took. The renewed league's adds and drops that went through before the
    draft began change them, in the order they and `earlier` came. The moves are looked for
    under the renewed league's week 1, the first week Sleeper's transactions call takes,
    which is taken to list the moves made before the season; that could not be checked on a
    renewed league. A trade moves a player between teams, so it changes nobody's place on a
    roster. With no previous league and nothing earlier, nobody is known to have been
    rostered.
    """
    found: set[str] = set()
    if carries_rosters_over(league) and league.previous_league_id is not None:
        for roster in client.rosters(league.previous_league_id):
            found |= held_players(roster)
    began = draft.start_time
    if began is None or not (found or earlier):
        return frozenset(found.union(*(players for _, players in earlier)))
    # Each change as when it came, what it took off the rosters and what it put on them.
    changes: list[tuple[int, Collection[str], Collection[str]]] = [
        (moment, (), players) for moment, players in earlier
    ]
    changes += [
        (made, move.drops, move.adds)
        for move in client.transactions(league.league_id, 1)
        if move.is_complete and (made := _made(move)) is not None and made < began
    ]
    for _, dropped, added in sorted(changes, key=lambda change: change[0]):
        found -= set(dropped)
        found |= set(added)
    return frozenset(found)


def taken_earlier(
    draft: Draft, drafts: Sequence[Draft], picked: Mapping[str, Sequence[DraftPick]]
) -> list[Joined]:
    """The players taken in each of the league's other finished drafts that ended before
    `draft` began, such as a rookie draft held before a draft for veterans, with when that
    draft ended. Without a time for `draft`'s start, none is known to have come before it.

    `picked` holds each finished draft's picks, by its id.
    """
    began = draft.start_time
    if began is None:
        return []
    found: list[Joined] = []
    for other in drafts:
        ended = other.last_picked or other.start_time
        if other.draft_id == draft.draft_id or ended is None or ended >= began:
            continue
        found.append((ended, {pick.player_id for pick in picked.get(other.draft_id, ())}))
    return found


def is_rookie_draft(draft: Draft, league: League) -> bool:
    """Whether a draft is a dynasty league's rookie draft: its rosters carried over into it,
    and it has few enough rounds to be one."""
    rounds = draft.settings.rounds or 0
    return carries_rosters_over(league) and 0 < rounds <= MOST_ROOKIE_ROUNDS


def review_draft(  # noqa: PLR0913 - the worth today is optional and named
    draft: Draft,
    picks: Sequence[DraftPick],
    league: League,
    owner: Sequence[str],
    scored: LeagueResults,
    *,
    today: Today | None = None,
    rostered: Collection[str] = (),
) -> DraftReview:
    """Grade one finished draft and pick out the owner's part of it.

    `draft` should come from the call for one draft, which says which roster each column
    of the board began with: without that no pick is known to have been traded. `owner`
    holds the names the owner's picks can go under: the name of his roster, and his user
    id for a draft whose picks name no roster. With `today`, every pick is also set against
    what its place in the draft was worth, leaving out the players in `rostered`, who were
    on a team as the draft began.
    """
    carried_over = carries_rosters_over(league)
    teams = _teams(draft, league, picks)
    board = [board_pick(pick, teams, scored, draft.first_owner(pick.draft_slot)) for pick in picks]
    drafted = {pick.player_id for pick in picks}

    def available(player_id: str) -> bool:
        if player_id in drafted or player_id in scored.taken:
            return False
        if not carried_over:
            return True
        listed = scored.players.get(player_id)
        return listed is not None and listed.years_exp == scored.rookie_years

    undrafted = [player for player_id, player in scored.outcomes.items() if available(player_id)]
    graded = grade_draft(board, undrafted)
    # The teams that made a pick, and the teams that had one to begin with and traded it.
    teams_on_board = {
        name for pick in graded for name in (pick.pick.drafter, pick.pick.traded_from)
    }
    drafter = next((name for name in owner if name in teams_on_board), None)
    if drafter is None:
        return DraftReview(draft, carried_over=carried_over, skipped=NO_PICKS)
    worths = None
    if today is not None:
        rookie = is_rookie_draft(draft, league)
        worths = draft_worths(board, today, rookie=rookie, rostered=rostered)
    return DraftReview(
        draft,
        picks=tuple(pick for pick in graded if pick.pick.drafter == drafter),
        summary=summarize(graded, drafter),
        carried_over=carried_over,
        traded_away=tuple(pick for pick in graded if pick.pick.traded_from == drafter),
        worths=worths,
    )


def review_team(  # noqa: PLR0913 - the worth today is optional and named
    client: SleeperClient,
    user: User,
    entry: LeagueLineup,
    players: Mapping[str, Player],
    results: Results,
    *,
    today: Today | str | None = None,
) -> TeamDrafts:
    """The owner's part of each draft of one league, graded on the weeks of `results` to the
    league's last.

    `today` is the league's worth today, or why it has none.
    """
    league = entry.league
    ended = ended_before(results.last(league), results.weeks)
    results = results.of(league)
    roster = find_roster(client.rosters(league.league_id), user.user_id)
    if entry.lineup is None or roster is None:
        return TeamDrafts(entry, skipped=NO_TEAM)
    drafts = client.drafts(league.league_id)
    if not drafts:
        return TeamDrafts(entry, skipped=NO_DRAFT)
    owner = (roster_name(roster.roster_id), user.user_id)
    worth = today if isinstance(today, Today) else None
    # Every finished draft's picks, an auction's too: a league can hold a draft for its
    # veterans and another for its rookies, and a player one took was not left for the other.
    picked = {
        draft.draft_id: client.draft_picks(draft.draft_id) for draft in drafts if draft.is_complete
    }
    taken = {pick.player_id for picks in picked.values() for pick in picks}
    reviews = []
    for draft in drafts:
        weeks = weeks_since(draft, results)
        if not draft.is_complete:
            reviews.append(DraftReview(draft, skipped=UNFINISHED))
        elif draft.is_auction:
            reviews.append(DraftReview(draft, skipped=AUCTION))
        elif not weeks:
            reviews.append(DraftReview(draft, skipped=NO_WEEKS_SINCE))
        else:
            since = replace(results, weeks=weeks)
            scored = LeagueResults(
                players,
                season_outcomes(since, league.scoring, players),
                results.rookie_years,
                taken,
                results.dataset.followed(results.season),
            )
            # Only the call for one draft says which roster each column began with.
            board = client.draft(draft.draft_id)
            # Who was on a team as the draft began matters only to a draft whose places go by
            # today's players: those carried over, and those an earlier draft took.
            rostered: frozenset[str] = frozenset()
            if worth is not None and not by_rookie_worth(
                worth, rookie=is_rookie_draft(board, league)
            ):
                earlier = taken_earlier(board, drafts, picked)
                rostered = rostered_before(client, league, board, earlier)
            review = review_draft(
                board,
                picked[draft.draft_id],
                league,
                owner,
                scored,
                today=worth,
                rostered=rostered,
            )
            late = weeks if len(weeks) < len(results.weeks) else ()
            reviews.append(replace(review, late_weeks=tuple(late)))
    no_today = today if isinstance(today, str) else None
    return TeamDrafts(entry, tuple(reviews), no_today=no_today, last_week=ended)


def review_drafts(
    client: SleeperClient,
    user: User,
    lineups: Sequence[LeagueLineup],
    results: Results,
    today: LeagueWorths | None = None,
) -> DraftsReview:
    """Review the owner's picks in each league's drafts.

    Each league's are graded to its last week, which for a league Sleeper lists as complete is
    read from its matchups, and the review is headed with the weeks that count in at least one
    league. With no finished week to grade them on, no draft is reviewed. `today` holds each
    league's worth today, or why it has none, for the picks to be set against what their places
    were worth.
    """
    leagues = [entry.league for entry in lineups]
    results = results.ended(client, leagues).counted(leagues)
    if not results.weeks:
        return DraftsReview(results.season, results.weeks, [])
    players = client.players()
    found = today or {}
    teams = [
        review_team(client, user, entry, players, results, today=found.get(entry.league.league_id))
        for entry in lineups
    ]
    return DraftsReview(results.season, results.weeks, teams, results.gaps(leagues))
