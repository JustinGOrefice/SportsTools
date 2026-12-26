"""The waiver moves of the owner's leagues, read from Sleeper and graded on what followed.

Sleeper's documented transactions call gives each week's waiver claims and free-agent
moves, complete and failed, with the players added and dropped and the bid. Its matchups
give what every player on a team scored each week and who was in its lineup, and which
players were on a roster that week, so the free agents of the week are everyone else. Those
lists leave out the reserve and taxi lists, so a player stashed there is found from the
later week he is listed again, with no claim or free-agent move putting him there.
nflverse's statistics give what a player scored wherever he played, under the league's
own rules. The transactions list the other teams' claims too, so a league with a waiver
budget also shows what each of its claims went for. No week after a league's last counts in
it, and no move or claim Sleeper lists under one. In a league Sleeper lists as complete its
last week is read from its matchups (`review_last`).

A claim or free-agent move that went through or failed once the last game of the league's
last week had kicked off, by nflverse's schedule, does not count either, whatever week
Sleeper lists it under (`season_close`): nothing it added could play in the league.
Sleeper's documentation does not say under which week it lists a claim. Its answers were
seen to list a claim under the week it was made in, so the run of claims settled after a
league's last game is listed in part under the league's last week.

A pickup stops counting for the owner's team from the first week whose first game kicked off
after it dropped him or traded him away, whatever week Sleeper lists that move under
(`stint`), as in the review of the trades. A move Sleeper gives no time is placed just before
the first game of the week it lists it under, for this and for who was free.

The command line calls this, and the web service can call the same function.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime

from sportstools.review.claims import WonClaim, winning_claim, won_claims
from sportstools.review.draft import Outcome
from sportstools.review.draft_review import Results, season_outcomes, week_starts
from sportstools.review.season import NO_TEAM, ended_before
from sportstools.review.trade_review import (
    LeagueWeeks,
    describe,
    lineup_credit,
    member_names,
    outcome_of,
    team_names,
    weeks_in_play,
)
from sportstools.review.transactions import (
    involving,
    later,
    league_transactions,
    settled_before,
    stint,
)
from sportstools.review.waivers import Dropped, Move, Pickup, WaiversSummary, summarize
from sportstools.sleeper import SleeperClient
from sportstools.sleeper.lineup import LeagueLineup, find_roster
from sportstools.sleeper.models import League, Player, Transaction, User

NO_MOVES = "Sleeper lists no waiver claim or free-agent move of your team's in the weeks read."


@dataclass(frozen=True)
class TeamWaivers:
    entry: LeagueLineup
    # The owner's roster. None when he has no team in the league.
    roster: int | None = None
    # His team's moves, complete and failed, in the order they went through.
    moves: tuple[Move, ...] = ()
    # The name of each team in the league, by roster.
    names: Mapping[int, str] = field(default_factory=dict)
    summary: WaiversSummary | None = None
    # What every claim in the league that went through went for, the dearest first. Empty
    # in a league without a waiver budget.
    claims: tuple[WonClaim, ...] = ()
    # Why there is nothing to review, when there is not.
    skipped: str | None = None
    # The last week the team was in, when the league then put it out. Nothing later is
    # graded.
    out_after: int | None = None
    # The league's last week, when the review grades later weeks in another league. Nothing
    # after it is graded here.
    last_week: int | None = None
    # Whether the league's last week has finished, so that a move made once it was under way
    # had no week left in the league to be graded on.
    season_over: bool = False


@dataclass(frozen=True)
class WaiversReview:
    season: int
    # The finished weeks the moves are graded on, in order. Empty when there is none.
    weeks: Sequence[int]
    teams: Sequence[TeamWaivers]


def rostered_in(lineups: LeagueWeeks, week: int) -> frozenset[str] | None:
    """Every player on a roster in a week, as Sleeper's matchups show them.

    None when the week's matchups were not read, or list no players.
    """
    sides = lineups.matchups.get(week)
    if not sides:
        return None
    players = frozenset(player for side in sides for player in side.players)
    return players or None


def stashed_in(
    lineups: LeagueWeeks, listed: Mapping[int, Sequence[Transaction]], week: int
) -> frozenset[str]:
    """The players on a roster in a week that Sleeper's list of it leaves out.

    A week's list holds the active roster, not the reserve and taxi lists. A player listed
    in a later week whom no claim or free-agent move put there between the two was on that
    roster all along, so he was not a free agent in the week.
    """
    claimed: set[str] = set()
    stashed: set[str] = set()
    for following in sorted(number for number in lineups.matchups if number > week):
        for transaction in listed.get(following, ()):
            if transaction.is_completed_move:
                claimed.update(transaction.adds)
        on_rosters = rostered_in(lineups, following)
        if on_rosters is not None:
            stashed.update(on_rosters - claimed)
    return frozenset(stashed)


def compare_to_free_agents(
    pickup: Pickup, free: frozenset[str] | None, outcomes: Mapping[str, Outcome]
) -> Pickup:
    """Set a pickup against the free agents of his position that week, by what they scored.

    `free` holds the players on nobody's roster that week, or None when that is not known.
    """
    if free is None or pickup.since is None:
        return pickup
    better = [
        outcome
        for player_id, outcome in outcomes.items()
        if player_id in free
        and player_id != pickup.player_id
        and outcome.position == pickup.since.position
        and outcome.points > pickup.since.points
    ]
    return replace(
        pickup,
        outscored_by=len(better),
        best_available=max(better, key=lambda outcome: outcome.points, default=None),
    )


@dataclass(frozen=True)
class LeagueContext:
    """What every move of one league is graded with."""

    league: League
    roster_id: int
    players: Mapping[str, Player]
    results: Results
    lineups: LeagueWeeks
    # The transactions the review counts, by the week Sleeper lists them under.
    listed: Mapping[int, Sequence[Transaction]]
    # The league's claims that went through with a bid, by transaction id.
    claims: Mapping[str, WonClaim]
    # Every transaction Sleeper lists under the weeks read, those settled after the league's
    # last game among them. The rosters Sleeper shows for a week can show them, so who was
    # free is read with all of them.
    shown: Mapping[int, Sequence[Transaction]]

    @property
    def out_after(self) -> int | None:
        """The last week the owner's team was in, when the league then put it out."""
        return self.lineups.last_week(self.roster_id)

    @property
    def season_over(self) -> bool:
        """Whether the league's last week has finished, so that a move made once it was under
        way had no week left in the league to be graded on."""
        return self.results.last(self.league) in self.results.weeks


def season_close(results: Results, league: League) -> datetime | None:
    """When the last game of a league's last week kicked off, from the schedule: from then on
    nothing a move adds can play in the league. None when the schedule gives none of that
    week's games a time."""
    last = results.last(league)
    return max(
        (
            game.kickoff
            for game in results.dataset.schedule.games
            if game.season == results.season and game.week == last and game.kickoff is not None
        ),
        default=None,
    )


def free_agents_when(
    transaction: Transaction,
    week: int,
    outcomes: Mapping[str, Outcome],
    context: LeagueContext,
) -> frozenset[str] | None:
    """The free agents of the week as the move went through, or None when not known.

    Everyone not on a roster in the week is free, counting the players stashed on reserve
    or taxi lists, whom the week's lists leave out. The matchups show the rosters once the
    week's moves were made, so the players this move dropped count as free and the ones it
    added do not, and the moves that went through later in the week are undone: what they
    added was still free, and what they dropped was still on a roster. Those moves include the
    ones settled after the league's last game, which the review does not count. A move Sleeper
    gives no time is placed just before the first game of the week it lists it under (`later`).
    """
    on_rosters = rostered_in(context.lineups, week)
    if on_rosters is None:
        return None
    stashed = stashed_in(context.lineups, context.shown, week)
    free = (frozenset(outcomes) - on_rosters - stashed) | frozenset(transaction.drops)
    starts = week_starts(context.results)
    for other in context.shown.get(week, ()):
        if other.is_completed_move and later(other, transaction, starts):
            free = (free | frozenset(other.adds)) - frozenset(other.drops)
    return free


def grade_move(transaction: Transaction, context: LeagueContext) -> Move:
    """One move, with what the players added and dropped did next."""
    league, players, results = context.league, context.players, context.results
    out_after = context.out_after
    weeks = weeks_in_play(transaction, results, out_after)
    starts = week_starts(results)
    outcomes = season_outcomes(replace(results, weeks=weeks), league.scoring, players)
    failed = transaction.is_failed_claim
    week = transaction.leg or 0
    free = free_agents_when(transaction, week, outcomes, context)
    adds = []
    for player_id in transaction.adds:
        name, position = describe(player_id, players)
        pickup = Pickup(player_id, name, position, outcome_of(player_id, name, position, outcomes))
        if not failed:
            on = context.lineups.rostered(context.roster_id, player_id)
            kept = stint(
                context.listed, player_id, context.roster_id, transaction, starts, rostered=on
            )
            given = lineup_credit(player_id, context.roster_id, kept.weeks(weeks), context.lineups)
            pickup = replace(
                pickup,
                started=given.started,
                rostered=given.rostered,
                weeks_started=given.weeks_started,
                weeks_rostered=given.weeks_rostered,
            )
            pickup = compare_to_free_agents(pickup, free, outcomes)
        adds.append(pickup)
    drops = []
    for player_id in transaction.drops:
        name, position = describe(player_id, players)
        since = outcome_of(player_id, name, position, outcomes)
        drops.append(Dropped(player_id, name, position, since))
    winner = winning_claim(transaction, context.listed) if failed else None
    return Move(
        transaction_id=transaction.transaction_id,
        kind=transaction.type,
        week=transaction.leg,
        made=transaction.made,
        weeks=tuple(weeks),
        adds=tuple(adds),
        drops=tuple(drops),
        bid=transaction.bid,
        failed=failed,
        notes=transaction.notes if failed else None,
        winning_bid=winner.bid if winner else None,
        winner=winner.roster_ids[0] if winner and winner.roster_ids else None,
        claim=context.claims.get(transaction.transaction_id),
        out_after=out_after,
        season_over=context.season_over,
    )


def review_team(
    client: SleeperClient,
    user: User,
    entry: LeagueLineup,
    players: Mapping[str, Player],
    results: Results,
) -> TeamWaivers:
    """The owner's waiver claims and free-agent moves in one league, and what its claims cost,
    graded on the weeks of `results` to the league's last.

    No claim or free-agent move that went through or failed once the last game of the
    league's last week had kicked off counts (`season_close`), though who was free in a week
    is still read with it. A league whose teams made claims with a bid is reviewed without a
    move of the owner's.
    """
    league = entry.league
    ended = ended_before(results.last(league), results.weeks)
    results = results.of(league)
    rosters = client.rosters(league.league_id)
    roster = find_roster(rosters, user.user_id)
    if entry.lineup is None or roster is None:
        return TeamWaivers(entry, skipped=NO_TEAM)
    shown = league_transactions(client, league, results.weeks)
    listed = settled_before(shown, season_close(results, league))
    found = [
        transaction
        for transaction in involving(listed, roster.roster_id, week_starts(results))
        if transaction.is_completed_move or transaction.is_failed_claim
    ]
    claims = won_claims(listed, players)
    if not found and not claims:
        return TeamWaivers(entry, roster.roster_id, skipped=NO_MOVES)
    names = team_names(rosters, member_names(client, league), roster.roster_id)
    if not found:
        # Nothing to grade, so the matchups are not read.
        return TeamWaivers(
            entry,
            roster.roster_id,
            names=names,
            summary=summarize(()),
            claims=claims,
            last_week=ended,
        )
    lineups = LeagueWeeks(
        league, {week: client.matchups(league.league_id, week) for week in results.weeks}
    )
    by_id = {claim.transaction_id: claim for claim in claims}
    context = LeagueContext(
        league, roster.roster_id, players, results, lineups, listed, by_id, shown
    )
    moves = tuple(grade_move(transaction, context) for transaction in found)
    return TeamWaivers(
        entry,
        roster.roster_id,
        moves,
        names,
        summarize(moves),
        claims,
        out_after=context.out_after,
        last_week=ended,
        season_over=context.season_over,
    )


def review_waivers(
    client: SleeperClient, user: User, lineups: Sequence[LeagueLineup], results: Results
) -> WaiversReview:
    """Review the players the owner's team picked up and dropped in each league.

    Each league's are graded to its last week, which for a league Sleeper lists as complete is
    read from its matchups, and the review is headed with the weeks that count in at least one
    league. With no finished week to grade them on, no move is reviewed.
    """
    leagues = [entry.league for entry in lineups]
    results = results.ended(client, leagues).counted(leagues)
    if not results.weeks:
        return WaiversReview(results.season, results.weeks, [])
    players = client.players()
    teams = [review_team(client, user, entry, players, results) for entry in lineups]
    return WaiversReview(results.season, results.weeks, teams)
