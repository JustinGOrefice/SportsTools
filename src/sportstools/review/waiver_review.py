"""The waiver moves of the owner's leagues, read from Sleeper and graded on what followed.

Sleeper's documented transactions call gives each week's waiver claims and free-agent
moves, complete and failed, with the players added and dropped and the bid. Its matchups
give what every player on a team scored each week and who was in its lineup, and which
players were on a roster as the week was played, so who was free when a move went through is
read from them and the league's transactions around it (`free_agents_when`): its claims,
free-agent moves and trades, and in a league that cuts a team each week, its cuts, which
Sleeper's documentation does not describe (`CHOPPED`). Those lists leave out the reserve and
taxi lists, so a player stashed there is found from the move that got him, or from a later
week that lists him, or a later move that drops him, before any claim or free-agent move adds
him. nflverse's statistics give what a player scored wherever he played, under the league's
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

from collections import deque
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime

from sportstools.backtest.replay import Gaps
from sportstools.review.claims import WonClaim, same_run, winning_claim, won_claims
from sportstools.review.draft import Outcome
from sportstools.review.draft_review import Results, last_kickoffs, season_outcomes, week_starts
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
    counts_from,
    in_order,
    involving,
    later,
    league_transactions,
    made_before,
    settled_before,
    stint,
)
from sportstools.review.waivers import Dropped, Move, Pickup, WaiversSummary, summarize
from sportstools.sleeper import SleeperClient
from sportstools.sleeper.lineup import LeagueLineup, find_roster
from sportstools.sleeper.models import (
    CHOPPED,
    FREE_AGENT,
    TRADE,
    WAIVER,
    League,
    Player,
    Transaction,
    User,
)

NO_MOVES = "Sleeper lists no waiver claim or free-agent move of your team's in the weeks read."

# The types of the transactions read for who was free: those seen to change a league's rosters
# in the Sleeper answers kept in the tool's cache. Another type, such as a commissioner's
# change, was not seen, and what it would say of a player is not known.
ROSTER_CHANGES = frozenset({WAIVER, FREE_AGENT, TRADE, CHOPPED})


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
    # The games with no statistics, in those weeks and in those that wait for them.
    gaps: Gaps = field(default_factory=Gaps)


def rostered_in(lineups: LeagueWeeks, week: int) -> frozenset[str] | None:
    """Every player on a roster in a week, as Sleeper's matchups show them.

    None when the week's matchups were not read, or list no players.
    """
    sides = lineups.matchups.get(week)
    if not sides:
        return None
    players = frozenset(player for side in sides for player in side.players)
    return players or None


def _see(seen: dict[str, bool], move: Transaction) -> None:
    """What a move says of the players it names, where nothing was seen of them before it: a
    claim or free-agent move that added a player found him free, and every other player it
    names was on a roster before it, as one a trade moved or a cut let go was."""
    for player in move.adds:
        seen.setdefault(player, move.is_completed_move)
    for player in move.drops:
        seen.setdefault(player, False)


def seen_after(
    lineups: LeagueWeeks,
    after: Sequence[Transaction],
    week: int,
    starts: Mapping[int, datetime | None],
    ends: Mapping[int, datetime],
) -> dict[str, bool]:
    """Whether each player seen after a move was free as it went through, by the first thing
    seen of him after it, from the matchups of `week` on.

    `after` holds the moves read that count as after the move, in order (`free_agents_when`).
    The first of them that names a player decides (`_see`): a claim or free-agent move that
    added him found him free, and one that dropped him, a trade that moved or released him, or
    a cut, found him on a roster. A week's matchups list who was on its rosters after the moves
    made before its last game kicked off, by `ends`, or after every move where the schedule
    gives that week's games no time. So a player they list was on a roster, unless one of those
    moves was seen of him first. They leave out the reserve and taxi lists, so a player a later
    week lists with no move putting him there was on a roster all along. A player seen nowhere
    is left out. `starts` places a move Sleeper gives no time (`made_before`).
    """
    seen: dict[str, bool] = {}
    waiting = deque(after)
    for number in sorted(read for read in lineups.matchups if read >= week):
        end = ends.get(number)
        while waiting and made_before(waiting[0], end, starts):
            _see(seen, waiting.popleft())
        for player in rostered_in(lineups, number) or ():
            seen.setdefault(player, False)
    for move in waiting:
        _see(seen, move)
    return seen


def compare_to_free_agents(
    pickup: Pickup, free: frozenset[str] | None, outcomes: Mapping[str, Outcome]
) -> Pickup:
    """Set a pickup against the free agents of his position as the move went through, by what
    they scored.

    `free` holds the players on nobody's roster then, or None when that is not known
    (`free_agents_when`).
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
    # last game among them. Who was free is read with every claim, free-agent move, trade and
    # cut among them (`ROSTER_CHANGES`): what a move did to the rosters does not depend on
    # whether the review counts it.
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
    return last_kickoffs(results).get(results.last(league))


def in_one_run(one: Transaction, other: Transaction) -> bool:
    """Whether two waiver claims with a time were settled in the same run (`same_run`),
    whatever weeks Sleeper lists them under."""
    return (
        one.type == WAIVER
        and other.type == WAIVER
        and one.status_updated is not None
        and other.status_updated is not None
        and same_run(one, other)
    )


def rosters_week(
    transaction: Transaction, context: LeagueContext, starts: Mapping[int, datetime | None]
) -> int | None:
    """The first week whose matchups are read for who was free as a move went through: the
    first week whose first game kicked off after it (`counts_from`), or, where Sleeper's
    matchups of that week were not read, the week Sleeper lists the move under."""
    first = counts_from(transaction, starts)
    if first is not None and rostered_in(context.lineups, first) is not None:
        return first
    return transaction.leg


def free_agents_when(
    transaction: Transaction, outcomes: Mapping[str, Outcome], context: LeagueContext
) -> frozenset[str] | None:
    """The free agents as the move went through, or None when not known.

    The moves read are the league's claims, free-agent moves, trades and cuts that went
    through (`ROSTER_CHANGES`), whatever week Sleeper lists them under, those settled after the
    league's last game among them. A move Sleeper gives no time is placed just before the first
    game of the week it lists it under (`later`).

    A player one of them named before this move stood where the last of them left him. They
    are made in order: what a move added was on a roster, and what it dropped was free. A trade
    lists a player it moved among its adds, and most often among its drops too, so he stays on
    a roster, and a player it released is free. So a player another team signed and put on IR
    or its taxi squad, whom no week's matchups list, was on a roster.

    Every other player is read from what was seen of him after the move, from the matchups of
    the first week whose first game kicked off after it on (`rosters_week`), and the first thing
    seen of him decides (`seen_after`). He was free where that is a claim or free-agent move
    that added him, and on a roster where it is a move that dropped him, a trade or a cut that
    named him, or a week's matchups listing him. With nothing seen of him, he was free.
    Sleeper's matchups of a week list the rosters the week was played with, as Sleeper was seen
    to show them: nearly every move made before its first game, most of those made during its
    games, and almost none made once its last game had kicked off. Where they do not show a
    move made before this one, such as a drop before the week's games of a player they still
    list, the move decides.

    A waiver claim is read as of the rosters going into its run (`in_one_run`): the run's other
    claims count as after it, whatever week Sleeper lists them under and whatever order their
    times give. So a player another team won in the run was free, on waivers for anyone to bid
    for, and one dropped in it was not: he went on waivers once the run was over. What the
    same team's other claims of the run added does not count as free either, since he is not a
    free agent it passed over. Last, the players this move dropped count as free and the ones
    it added do not.
    """
    starts = week_starts(context.results)
    week = rosters_week(transaction, context, starts)
    if week is None or rostered_in(context.lineups, week) is None:
        return None

    def after(other: Transaction) -> bool:
        return later(other, transaction, starts) or in_one_run(other, transaction)

    moves = in_order(
        (
            other
            for others in context.shown.values()
            for other in others
            if other.is_complete
            and other.type in ROSTER_CHANGES
            and other.transaction_id != transaction.transaction_id
        ),
        starts,
    )
    seen = seen_after(
        context.lineups,
        [other for other in moves if after(other)],
        week,
        starts,
        last_kickoffs(context.results),
    )
    # Where the earlier moves left each player they named: the last of them to name him decides,
    # and a move that both dropped and added him left him on a roster.
    stood: dict[str, bool] = {}
    for other in moves:
        if not after(other):
            stood.update(dict.fromkeys(other.drops, True))
            stood.update(dict.fromkeys(other.adds, False))
    free = frozenset(
        player for player in outcomes if stood.get(player, seen.get(player, True))
    ) | frozenset(player for player, was_free in stood.items() if was_free)
    also_claimed = frozenset(
        player
        for other in moves
        if in_one_run(other, transaction) and other.roster_ids == transaction.roster_ids
        for player in other.adds
    )
    return (free - frozenset(transaction.adds) - also_claimed) | frozenset(transaction.drops)


def grade_move(transaction: Transaction, context: LeagueContext) -> Move:
    """One move, with what the players added and dropped did next."""
    league, players, results = context.league, context.players, context.results
    out_after = context.out_after
    weeks = weeks_in_play(transaction, results, out_after)
    starts = week_starts(results)
    outcomes = season_outcomes(replace(results, weeks=weeks), league.scoring, players)
    followed = results.dataset.followed(results.season)
    failed = transaction.is_failed_claim
    free = free_agents_when(transaction, outcomes, context)
    adds = []
    for player_id in transaction.adds:
        name, position = describe(player_id, players)
        since = outcome_of(player_id, name, position, outcomes, followed)
        pickup = Pickup(player_id, name, position, since)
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
        since = outcome_of(player_id, name, position, outcomes, followed)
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
    league's last week had kicked off counts (`season_close`), though who was free when a move
    went through is still read with it. A league whose teams made claims with a bid is reviewed
    without a move of the owner's.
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
    return WaiversReview(results.season, results.weeks, teams, results.gaps(leagues))
