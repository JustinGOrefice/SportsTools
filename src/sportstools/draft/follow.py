"""The drafts of the owner's leagues that are not over, read from Sleeper (#333).

A league's values are worked out for a draft held before its season begins by the forecast in
`preseason.py`, and after that as `sportstools values` works them out at the time, but with every
week up to the league's last counted, whether or not it can still bring the owner's team a place
that counts, and the forecast for a player who has no game to go by yet (#612). They hold until
the week's next kickoff, after which those who play in it count for the weeks after it alone
(#589). Each draft is read again as often as it is followed: its picks, its traded picks and its
status. Snake and linear drafts are followed, full drafts and a dynasty league's rookie drafts
alike. An auction draft, or any other whose picks go in no set order, is named and left out, as
the draft review leaves an auction out.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime

from sportstools.draft.board import (
    ORDERED_TYPES,
    Available,
    Clock,
    Turn,
    available,
    clock,
    picked_by,
    taken,
    turns,
    unvalued_left,
    valued_left,
)
from sportstools.draft.preseason import Preseason, Unplayed, preseason_values, unplayed
from sportstools.review.draft_review import is_rookie_draft
from sportstools.sleeper.client import LIVE_DRAFT_MAX_AGE, SleeperClient
from sportstools.sleeper.lineup import LeagueLineup, fetch_lineups, find_roster
from sportstools.sleeper.models import Draft, DraftPick, League, Player
from sportstools.values.worth import LeagueValues
from sportstools.waivers.pool import rostered
from sportstools.weekly import Week, team_names, team_values

# How many of the players still there each draft lists, unless asked for another number.
DEFAULT_TOP = 15

# How many of the picks made last each draft lists.
LATEST = 5

# How often a draft followed as it happens is read again, in seconds.
WATCH_SECONDS = 30.0


@dataclass(frozen=True)
class Board:
    """One draft as it stands."""

    draft: Draft
    # Whether it is a dynasty league's rookie draft, as the draft review tells one.
    rookie: bool
    # Every pick in order with the roster that has it. None when the draft gives no number
    # of teams or rounds.
    order: Sequence[Turn] | None
    clock: Clock | None
    picks: Sequence[DraftPick]
    # The owner's picks so far, in order.
    yours: Sequence[DraftPick]
    available: Sequence[Available]
    # How many players with a value are still there, of whom `available` lists the first.
    valued: int
    # How many players in their first season, at a position the league starts, are still
    # there with no value: they have yet to play, so they have no projection. Before a season
    # they are kickers and defenders alone, since the forecast has the others.
    unvalued: int
    # How many of `LeagueDrafts.veterans` are still there with no value.
    unvalued_veterans: int = 0

    @property
    def over(self) -> bool:
        """Whether every pick has been made, or Sleeper lists the draft as complete."""
        return self.draft.is_complete or (self.clock is not None and self.clock.now is None)


@dataclass(frozen=True)
class LeagueDrafts:
    """A league's drafts that are not over, and what they are read against."""

    entry: LeagueLineup
    boards: Sequence[Board] = ()
    # The drafts not over whose picks go in no set order, which are not followed: auctions.
    unordered: Sequence[Draft] = ()
    # Why nothing is followed in the league, when nothing is.
    reason: str | None = None
    # What its players are ranked by.
    values: LeagueValues | None = None
    # What `values` rest on when the season drafted for has yet to begin. None once it has,
    # when they are the league's own.
    preseason: Preseason | None = None
    # The players among the league's own values who go by the forecast.
    unplayed: Unplayed = field(default_factory=Unplayed)
    # Each roster's team name, by roster id.
    names: Mapping[int, str] = field(default_factory=dict)
    # The owner's roster in the league. None when Sleeper does not say which it is.
    roster_id: int | None = None
    # The players on the league's rosters, and on the owner's.
    rostered: frozenset[str] = frozenset()
    mine: frozenset[str] = frozenset()
    # The players in their first season at a position the league starts, with an NFL team.
    rookies: frozenset[str] = frozenset()
    # Those past it with no game in the statistics, which hold this season and the last. Nobody
    # before the season begins.
    veterans: frozenset[str] = frozenset()
    # When `values` go out of date: the next kickoff of the week they were worked out in, or for a
    # forecast the first of its season. None when none is to come.
    due: datetime | None = None

    @property
    def following(self) -> bool:
        """Whether any of its drafts is still to be followed."""
        return any(not board.over for board in self.boards)


@dataclass(frozen=True)
class DraftReport:
    season: int
    leagues: Sequence[LeagueDrafts]
    # What the projections the values come from rest on.
    season_notes: Sequence[str] = ()
    top: int = DEFAULT_TOP
    # Sleeper's player list, which names a player picked who has no value.
    players: Mapping[str, Player] = field(default_factory=dict)

    @property
    def following(self) -> bool:
        """Whether any draft is still to be followed."""
        return any(league.following for league in self.leagues)


NO_TEAM = "You have no team in this league."
NOTHING_TO_FOLLOW = "No draft is left to follow."
ALL_OVER = "Every draft followed is over."
NO_DRAFT = "No draft to follow: the league has no draft that is not over."


def _signed(
    players: Mapping[str, Player], positions: Sequence[str], *, rookies: bool
) -> frozenset[str]:
    """The players with an NFL team in their first season, or past it. One of whom Sleeper does
    not say which it is counts as neither."""
    return frozenset(
        player_id
        for player_id, player in players.items()
        if player.years_exp is not None
        and (player.years_exp == 0) is rookies
        and player.team is not None
        and player.position in positions
    )


def read_board(client: SleeperClient, league: LeagueDrafts, draft_id: str, top: int) -> Board:
    """One of a league's drafts as it stands now: the draft, its picks and its traded picks
    are read from Sleeper each time, never from a kept copy, since a draft under way moves on
    from one minute to the next."""
    age = LIVE_DRAFT_MAX_AGE
    draft = client.draft(draft_id, max_age=age)
    picks = client.draft_picks(draft_id, max_age=age)
    order = turns(draft, client.draft_traded_picks(draft_id, max_age=age))
    values = league.values
    if values is None:
        raise ValueError("a draft is read only in a league with values")
    gone = taken(picks, league.rostered)
    yours = picked_by(picks, league.roster_id)
    held = league.mine | {pick.player_id for pick in yours}
    slots = league.entry.league.roster_slots.starting
    return Board(
        draft,
        is_rookie_draft(draft, league.entry.league),
        order,
        None if order is None else clock(order, picks, league.roster_id),
        tuple(picks),
        tuple(yours),
        tuple(available(values, slots, gone, held, top)),
        valued_left(values, gone),
        unvalued_left(league.rookies, values, gone),
        unvalued_left(league.veterans, values, gone),
    )


def _open(drafts: Sequence[Draft]) -> list[Draft]:
    return [draft for draft in drafts if not draft.is_complete]


def league_drafts(context: Week, entry: LeagueLineup, top: int) -> LeagueDrafts:
    """A league's drafts that are not over, each as it stands."""
    if entry.lineup is None:
        return LeagueDrafts(entry, reason=NO_TEAM)
    waiting = _open(context.client.drafts(entry.league.league_id))
    followed = [draft for draft in waiting if draft.type in ORDERED_TYPES]
    unordered = [draft for draft in waiting if draft.type not in ORDERED_TYPES]
    if not followed:
        return LeagueDrafts(entry, unordered=unordered, reason=None if unordered else NO_DRAFT)
    found = replace(_valued(context, entry), unordered=unordered)
    if found.values is None:
        return found
    boards = [read_board(context.client, found, draft.draft_id, top) for draft in followed]
    return replace(found, boards=tuple(boards))


def _valued(context: Week, entry: LeagueLineup) -> LeagueDrafts:
    """What a league's drafts are read against, before any is read, or why there is nothing."""
    league: League = entry.league
    without_games = unplayed(context, league)
    worth = team_values(context, entry, rates=without_games.rates)
    if worth.values is None:
        return LeagueDrafts(entry, reason=worth.over or NO_TEAM)
    values, preseason = preseason_values(context, league, worth.values)
    positions = tuple(values.replacements)
    rosters = context.client.rosters(league.league_id)
    roster = find_roster(rosters, context.user.user_id)
    games = context.game_week()
    if preseason is not None:
        # A forecast holds until the first game of its own season, whatever is played before it.
        games = replace(games, season=preseason.season, week=1)
    return LeagueDrafts(
        entry,
        values=values,
        preseason=preseason,
        unplayed=without_games,
        names=team_names(context.client, league, rosters),
        roster_id=None if roster is None else roster.roster_id,
        rostered=rostered(rosters),
        mine=worth.mine,
        rookies=_signed(context.players, positions, rookies=True),
        veterans=frozenset()
        if preseason is not None
        else _signed(context.players, positions, rookies=False).difference(
            context.projector.dataset.logs
        ),
        due=games.next_kickoff(),
    )


def draft_report(context: Week, lineups: Sequence[LeagueLineup], top: int) -> DraftReport:
    """Every league's drafts that are not over, each as it stands."""
    return DraftReport(
        context.season,
        [league_drafts(context, entry, top) for entry in lineups],
        context.season_notes,
        top,
        context.players,
    )


def draft_reports(parts: Sequence[tuple[Week, Sequence[LeagueLineup]]], top: int) -> DraftReport:
    """The drafts of the leagues of every part, in one report. There is one part, but between
    seasons, when the leagues of the next season come first, then those of the one that is over.
    """
    first, *others = [draft_report(context, lineups, top) for context, lineups in parts]
    for other in others:
        first = replace(
            first,
            leagues=[*first.leagues, *other.leagues],
            # The leagues of the season that is over count from that season's own statistics.
            season_notes=[f"For the {first.season} leagues: {note}" for note in first.season_notes],
        )
    return first


def read_again(client: SleeperClient, report: DraftReport) -> DraftReport:
    """The same drafts read again from Sleeper, as they stand now. A draft already over is
    left as it was."""
    leagues = []
    for league in report.leagues:
        boards = tuple(
            board if board.over else read_board(client, league, board.draft.draft_id, report.top)
            for board in league.boards
        )
        leagues.append(replace(league, boards=boards))
    return replace(report, leagues=leagues)


def values_again(
    parts: Sequence[tuple[Week, Sequence[LeagueLineup]]], report: DraftReport, now: datetime
) -> DraftReport:
    """The same drafts, for `read_again` to read against the values as they are `now`. A league's
    are worked out again, with its rosters read again, only while it has a draft to follow and
    once a game has kicked off since they were. `parts` are those the report was made from."""
    entries = [(context, entry) for context, lineups in parts for entry in lineups]
    leagues = []
    for (context, entry), league in zip(entries, report.leagues, strict=True):
        if league.due is None or now < league.due or not league.following:
            leagues.append(league)
            continue
        (lineup,) = fetch_lineups(context.client, context.user, [entry.league])
        found = replace(_valued(replace(context, now=now), lineup), unordered=league.unordered)
        # With nothing left to value no draft is followed any more, and `found` says why.
        leagues.append(found if found.values is None else replace(found, boards=league.boards))
    return replace(report, leagues=leagues)


def moved(before: Board, after: Board) -> bool:
    """Whether a draft has changed between two reads: a pick made, its status, a pick traded,
    which changes whose turn each pick is, or a figure of a player listed, as after a kickoff."""
    return (
        len(before.picks) != len(after.picks)
        or before.draft.status != after.draft.status
        or before.order != after.order
        or before.available != after.available
    )


def changed_leagues(before: DraftReport, after: DraftReport) -> list[LeagueDrafts]:
    """The leagues with a draft that has changed between two reads, as `moved` tells them, and
    those whose drafts are followed no more because nothing is left to value."""
    return [
        league
        for was, league in zip(before.leagues, after.leagues, strict=True)
        if len(was.boards) != len(league.boards)
        or any(map(moved, was.boards, league.boards, strict=True))
    ]
