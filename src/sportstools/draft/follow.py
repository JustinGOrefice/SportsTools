"""The drafts of the owner's leagues that are not over, read from Sleeper (#333).

A league's values are worked out for a draft held before its season begins by the forecast in
`preseason.py`, and after that as `sportstools values` works them out at the time, but with every
week up to the league's last counted, whether or not it can still bring the owner's team a place
that counts. They hold until the week's next kickoff, after which those who play in it count for
the weeks after it alone (#589), and for an hour at most, since injuries, rosters, statistics and
the week move on in a draft that lasts for days (#603). Each draft is read again as often as it is
followed: its picks, its traded picks and its status. Snake and linear drafts are followed, full
drafts and a dynasty league's rookie drafts alike. An auction draft, or any other whose picks go in
no set order, is named and left out, as the draft review leaves an auction out.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta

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
    unvalued_rookies,
    valued_left,
)
from sportstools.draft.preseason import Preseason, preseason_values
from sportstools.review.draft_review import is_rookie_draft
from sportstools.sleeper.client import LIVE_DRAFT_MAX_AGE, SleeperClient, SleeperError
from sportstools.sleeper.lineup import LeagueLineup, fetch_lineups, find_roster
from sportstools.sleeper.models import Draft, DraftPick, League, Player, User
from sportstools.values.worth import LeagueValues
from sportstools.waivers.pool import rostered
from sportstools.weekly import Parts, Week, team_names, team_values

# How many of the players still there each draft lists, unless asked for another number.
DEFAULT_TOP = 15

# How many of the picks made last each draft lists.
LATEST = 5

# How often a draft followed as it happens is read again, in seconds.
WATCH_SECONDS = 30.0

# How long the values hold while a draft is followed, unless a kickoff changes them first.
VALUES_MAX_AGE = timedelta(hours=1)

# How long after a failed try to work them out again the next one is made. The picks are not read
# while one is made, and a failed read can take minutes.
VALUES_RETRY = timedelta(minutes=5)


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
    # Each roster's team name, by roster id.
    names: Mapping[int, str] = field(default_factory=dict)
    # The owner's roster in the league. None when Sleeper does not say which it is.
    roster_id: int | None = None
    # The players on the league's rosters, and on the owner's.
    rostered: frozenset[str] = frozenset()
    mine: frozenset[str] = frozenset()
    # The players in their first season at a position the league starts, with an NFL team.
    rookies: frozenset[str] = frozenset()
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
NOT_FOUND = (
    "Not followed any more: `sportstools draft` no longer finds this league, as when it has been "
    "renewed for the next season."
)


def _rookies(players: Mapping[str, Player], positions: Sequence[str]) -> frozenset[str]:
    return frozenset(
        player_id
        for player_id, player in players.items()
        if player.years_exp == 0 and player.team is not None and player.position in positions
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
        unvalued_rookies(league.rookies, values, gone),
    )


def _open(client: SleeperClient, league: League) -> tuple[list[Draft], list[Draft]]:
    """A league's drafts that are not over: those to follow, then those whose picks go in no set
    order."""
    waiting = [draft for draft in client.drafts(league.league_id) if not draft.is_complete]
    return (
        [draft for draft in waiting if draft.type in ORDERED_TYPES],
        [draft for draft in waiting if draft.type not in ORDERED_TYPES],
    )


def draft_lineups(
    client: SleeperClient, user: User, leagues: Sequence[League]
) -> list[LeagueLineup]:
    """What `fetch_lineups` gives, but a league with no draft to follow does without its rosters
    when Sleeper does not give them: nothing in it is valued."""
    found = []
    for league in leagues:
        try:
            found += fetch_lineups(client, user, [league])
        except SleeperError:
            followed, _ = _open(client, league)
            if followed:
                raise
            found.append(LeagueLineup(league, None, unread=True))
    return found


def _league_values(context: Week, entry: LeagueLineup) -> LeagueDrafts:
    """A league's drafts that are not over, none of them read yet, and what they are read
    against."""
    if entry.lineup is None and not entry.unread:
        return LeagueDrafts(entry, reason=NO_TEAM)
    followed, unordered = _open(context.client, entry.league)
    if not followed:
        return LeagueDrafts(entry, unordered=unordered, reason=None if unordered else NO_DRAFT)
    found = replace(_valued(context, entry), unordered=unordered)
    if found.values is None:
        return found
    unread = [Board(draft, False, None, None, (), (), (), 0, 0) for draft in followed]
    return replace(found, boards=tuple(unread))


def _valued(context: Week, entry: LeagueLineup) -> LeagueDrafts:
    """What a league's drafts are read against, before any is read, or why there is nothing."""
    league: League = entry.league
    worth = team_values(context, entry)
    if worth.values is None:
        return LeagueDrafts(entry, reason=worth.over or NO_TEAM)
    values, preseason = preseason_values(context, league, worth.values)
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
        names=team_names(context.client, league, rosters),
        roster_id=None if roster is None else roster.roster_id,
        rostered=rostered(rosters),
        mine=worth.mine,
        rookies=_rookies(context.players, tuple(values.replacements)),
        due=games.next_kickoff(),
    )


def _part_values(context: Week, lineups: Sequence[LeagueLineup], top: int) -> DraftReport:
    return DraftReport(
        context.season,
        [_league_values(context, entry) for entry in lineups],
        context.season_notes,
        top,
        context.players,
    )


def draft_values(parts: Parts, top: int) -> DraftReport:
    """The drafts of the leagues of every part that are not over, in one report, none of them
    read yet: `read_again` does that, against the values worked out here."""
    first, *others = [_part_values(context, lineups, top) for context, lineups in parts]
    for other in others:
        first = replace(
            first,
            leagues=[*first.leagues, *other.leagues],
            # The leagues of the season that is over count from that season's own statistics.
            season_notes=[f"For the {first.season} leagues: {note}" for note in first.season_notes],
        )
    return first


def draft_reports(parts: Parts, top: int) -> DraftReport:
    """The drafts of the leagues of every part that are not over, each as it stands."""
    return read_again(parts[0][0].client, draft_values(parts, top))


def read_again(client: SleeperClient, report: DraftReport) -> DraftReport:
    """The same drafts read from Sleeper, as they stand now. A draft already over is left as it
    was."""
    leagues = []
    for league in report.leagues:
        boards = tuple(
            board if board.over else read_board(client, league, board.draft.draft_id, report.top)
            for board in league.boards
        )
        leagues.append(replace(league, boards=boards))
    return replace(report, leagues=leagues)


def same_projections(parts: Parts, before: Parts) -> Parts:
    """`parts` with the projections of `before` where nflverse's data is still the copy those rest
    on. Most of the time that values take goes to measuring how far past projections missed, which
    a projector keeps."""
    kept = {context.season: context.projector for context, _ in before}
    found = []
    for context, lineups in parts:
        was, built = kept.get(context.season), context.projector.dataset.fetched_at
        if was is not None and built is not None and was.dataset.fetched_at == built:
            same = was.in_week(context.season, context.this_week)
            found.append((replace(context, projector=same), lineups))
        else:
            found.append((context, lineups))
    return found


def values_due(report: DraftReport, now: datetime) -> datetime:
    """When the values of a report, worked out `now`, are to be worked out again: at the next
    kickoff that changes those of a league with a draft to follow, and after `VALUES_MAX_AGE` at
    the latest."""
    kickoffs = [league.due for league in report.leagues if league.following and league.due]
    return min([now + VALUES_MAX_AGE, *kickoffs])


def values_again(parts: Parts, report: DraftReport) -> DraftReport:
    """The same drafts, for `read_again` to read against the values of `parts`: the leagues as
    they are now, read as they were for the report. A league's are worked out again only while it
    has a draft to follow. A draft or a league there was none of then is not followed."""
    entries = {
        entry.league.league_id: (context, entry) for context, lineups in parts for entry in lineups
    }
    leagues = []
    for league in report.leagues:
        if not league.following:
            leagues.append(league)
            continue
        at = entries.get(league.entry.league.league_id)
        if at is None:
            leagues.append(LeagueDrafts(league.entry, reason=NOT_FOUND))
            continue
        found = replace(_valued(*at), unordered=league.unordered)
        # With nothing left to value no draft is followed any more, and `found` says why.
        leagues.append(found if found.values is None else replace(found, boards=league.boards))
    return replace(report, leagues=leagues, players=parts[0][0].players)
