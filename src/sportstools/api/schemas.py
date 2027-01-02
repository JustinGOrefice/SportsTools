"""The shapes the web service answers in, and how the engine's results become them.

The wording comes from the report modules, so the web app says what the command line says.
`web/src/types.ts` mirrors these models for the front end.
"""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from sportstools.api.login import MOST_CHARACTERS
from sportstools.draft import report as draft_report
from sportstools.draft.follow import WATCH_SECONDS, Board, DraftReport, LeagueDrafts
from sportstools.lineup import alerts as lineup_alerts
from sportstools.lineup import freshness, matchup_report, playoffs_report
from sportstools.lineup import report as lineup_report
from sportstools.lineup.advice import BenchCall, Call, Change, Status
from sportstools.lineup.alerts import Alert, AlertReport, TeamAlerts
from sportstools.lineup.matchup import Entry, MatchupOutlook, Side
from sportstools.lineup.matchup_report import MatchupReport
from sportstools.lineup.playoffs_report import LastTeam, PlayoffOutlook, PlayoffRace, PlayoffsReport
from sportstools.lineup.report import Report, TeamAdvice
from sportstools.lineup.survival import SurvivalOutlook
from sportstools.places import WEB_APP
from sportstools.projections.nflverse import ATTRIBUTION
from sportstools.projections.outlook import PlayerOutlook
from sportstools.promos.report import when
from sportstools.push import digest as weekly_digest
from sportstools.push.digest import Digest
from sportstools.sleeper.lineup import LeagueLineup, TeamLineup
from sportstools.sleeper.models import Player
from sportstools.trades import report as trade_report
from sportstools.trades.analysis import members
from sportstools.trades.report import TradeReport
from sportstools.values import pick_report
from sportstools.values import report as values_report
from sportstools.values.picks import RookiePick, TeamPicks
from sportstools.values.report import TeamValues, ValuesReport
from sportstools.waivers import report as waiver_report
from sportstools.waivers.report import TeamWaivers
from sportstools.waivers.targets import Target, WaiverAdvice, Watched
from sportstools.weekly import Offseason, TradeOffer


class Schema(BaseModel):
    model_config = ConfigDict(frozen=True)


@dataclass(frozen=True)
class Weeks:
    """The weeks a page can show, for its week picker."""

    # This week and the later ones that have regular-season games, in order. The weeks
    # before are over, and each lineup is read as it is set now.
    choices: Sequence[int]
    # The week it is now, by Sleeper. It may have no games, as in the offseason.
    current: int
    # Before a season begins, the user's leagues by what is left to count in each, for the
    # page that lists them.
    offseason: Offseason | None = None


class PlayerOut(Schema):
    player_id: str
    name: str
    position: str | None
    team: str | None
    injury_status: str | None
    # Expected fantasy points under the league's scoring, and one standard deviation.
    points: float | None
    spread: float | None
    # The opponent as the reports show it: "@DAL" away, "DAL" at home, "bye" on a bye.
    game: str
    kickoff: datetime | None
    bye: bool


class CallOut(Schema):
    slot: str
    player: PlayerOut | None
    was: PlayerOut | None
    alternative: PlayerOut | None
    confidence: float | None
    # The confidence as the reports print it, such as "62%" or ">99%". Empty without one.
    confidence_text: str
    coin_flip: bool
    changed: bool
    # His game has kicked off, so he stays where he is.
    locked: bool
    reasons: list[str]


class BenchOut(Schema):
    player: PlayerOut
    instead_of: PlayerOut | None
    chance: float | None
    # Such as "41% to outscore Rush Carrier". Empty when there is nobody to compare with.
    verdict: str
    coin_flip: bool
    reasons: list[str]


class ChangeOut(Schema):
    # Who to start and who to sit, in words.
    text: str
    # The starters who change slot to make room for it, in words and in the order to make
    # the moves in. They start either way, so none of them is a change.
    room: list[str]


class LineupOut(Schema):
    current_points: float
    recommended_points: float
    gain: float
    summary: str
    # What to change in Sleeper: who comes into the lineup and who goes out of it.
    changes: list[ChangeOut]
    calls: list[CallOut]
    bench: list[BenchOut]


class LeagueOut(Schema):
    league_id: str
    name: str
    season: str
    # None when the user has no team in the league.
    team_name: str | None
    # The team's wins and losses. None without a team, and in a league that cuts a team each
    # week, where they count for nothing.
    record: str | None


class TeamSummary(Schema):
    league: LeagueOut
    # None when there are no start/sit calls, and `skipped` says why.
    summary: str | None
    # Why there are no calls: the league's season is over, Sleeper lists no game for the
    # team in a playoff week, the user has no team in the league or the team has no
    # players. None when there are calls.
    skipped: str | None
    recommended_points: float | None
    changes: int
    coin_flips: int
    # How many alerts its lineup has as it is set: a slot that will not score, or a starter
    # to check. 0 when the lineup was not checked, as in a best-ball league.
    alerts: int


class KeptLeague(Schema):
    league_id: str
    name: str


class KeptOut(Schema):
    """The dynasty leagues with no week to look at between seasons, whose values and trades
    count the seasons to come."""

    text: str
    leagues: list[KeptLeague]


class OverviewOut(Schema):
    user: str
    season: int
    # The week shown, the season's weeks that have games, and the week it is now.
    week: int
    weeks: list[int]
    current_week: int
    generated: datetime
    teams: list[TeamSummary]
    # Before a season begins, the dynasty leagues not renewed for it yet. None without any.
    kept: KeptOut | None
    # What to say of the figures while nflverse has no statistics of the season yet. Each
    # league's own page has every note.
    notes: list[str]


class LineupPage(Schema):
    league: LeagueOut
    season: int
    week: int
    weeks: list[int]
    current_week: int
    generated: datetime
    # None when there are no start/sit calls, and `skipped` says why, as `TeamSummary` does.
    lineup: LineupOut | None
    skipped: str | None
    notes: list[str]
    # How old the injury statuses and the projections' data are, in the report's words.
    data_age: list[str]
    # Whether the injury statuses cannot be shown as current: past the freshness limit,
    # of unknown age, or kept after a fetch that failed. `data_age` then warns.
    stale: bool
    # When Sleeper's player list, and the nflverse data, were read. None when not known.
    statuses_as_of: datetime | None
    projections_as_of: datetime | None


class TargetOut(Schema):
    player: PlayerOut
    drop: PlayerOut | None
    gain: float
    chance: float
    chance_text: str
    # What the move adds after this season, in a dynasty league, and whether it is a stash:
    # a move for those seasons that does not clearly add points in this one.
    later: float
    stash: bool
    # The command line's verdict on the move, word for word.
    verdict: str
    trending: bool
    reasons: list[str]


class WatchedOut(Schema):
    player: PlayerOut
    note: str


class WaiversOut(Schema):
    heading: str
    # What the figures beside each target are.
    intro: str
    targets: list[TargetOut]
    # Why there are no targets. None when there are some.
    no_move: str | None
    # What the targets leave out, or count, in a keeper or dynasty league, or in a league that
    # cuts a team each week how its later weeks count. None elsewhere.
    keeper_note: str | None
    # The most-added free agents the projections do not rate. Sleeper is credited in `notes`.
    watched: list[WatchedOut]


class WaiversPage(Schema):
    league: LeagueOut
    season: int
    # The week shown and the week it is now, as `TradePage` gives them: None between seasons,
    # in a league with no week to look at, and in a league renewed for the next season.
    week: int | None
    weeks: list[int]
    current_week: int | None
    # None when the user has no team in the league.
    waivers: WaiversOut | None
    notes: list[str]


class StarterOut(Schema):
    slot: str
    # None when the slot is empty.
    player: PlayerOut | None
    # The points the slot counts for, and one standard deviation around them. The spread is
    # None when nothing about them is left to chance: a game over, or a starter who will not
    # score.
    points: float
    spread: float | None
    # What the points are when they are not the projection, such as "scored", "bye" or
    # "4.2 so far, game on". Empty when they are the projection.
    label: str


class SideOut(Schema):
    team_name: str
    # The title the command line gives this team's starters.
    title: str
    points: float
    spread: float
    starters: list[StarterOut]


class TableOut(Schema):
    """A table as the engine words it: every cell is already text."""

    header: list[str]
    rows: list[list[str]]


class MatchupOut(Schema):
    opponent: str
    # The chance to win and the projected scores, as set and with the changes, in words. In a
    # playoff round over two weeks the chance is for the round, with the other week's score.
    headline: list[str]
    # For the round, in a playoff round over two weeks, as is the recommended lineup's.
    chance: float
    chance_text: str
    # None, and empty, when the start/sit engine would start the same players.
    recommended_chance: float | None
    recommended_chance_text: str
    # The start/sit changes, as the lineup page words them.
    changes: list[ChangeOut]
    # Whether a riskier or a steadier bench player raises the chance to win, in words.
    risk: list[str]
    mine: SideOut
    theirs: SideOut
    # What the figures leave out or rest on, for this matchup.
    cautions: list[str]


class SurvivalOut(Schema):
    """The chance to survive the week's cut, in a league that cuts the lowest score each week."""

    # The chance to survive and the projected score, as set and with the changes, or in a
    # best-ball league for your best lineup, and how many teams are left, in words.
    headline: list[str]
    chance: float
    chance_text: str
    # None, and empty, when the start/sit engine would start the same players.
    recommended_chance: float | None
    recommended_chance_text: str
    # The start/sit changes, as the lineup page words them.
    changes: list[ChangeOut]
    # Whether a riskier or a steadier bench player raises the chance to survive, in words.
    risk: list[str]
    # Every team left, with its projected score as set, or in a best-ball league its best
    # lineup's, and its chance to have the week's lowest score, and the line that leads into
    # them.
    table_lead: str
    table: TableOut
    # Your starters as set, or in a best-ball league everyone of yours who can score.
    mine: SideOut
    # What the chance leaves out or rests on, for this league.
    cautions: list[str]


class MatchupPage(Schema):
    league: LeagueOut
    season: int
    week: int
    weeks: list[int]
    current_week: int
    generated: datetime
    # None when there is no chance to win to give, and `skipped` says why, or `survival` is
    # given in its place.
    matchup: MatchupOut | None
    # In a league that cuts the lowest score each week, the chance to survive the week's cut,
    # in place of the chance to win. None otherwise, and when `skipped` says why there is none.
    survival: SurvivalOut | None
    skipped: str | None
    notes: list[str]


class PlayoffsOut(Schema):
    # The chance to win the title and the next match on the way, or who won it, in words.
    headline: list[str]
    # Every team that can still win the title, with its chance to reach the final and to win
    # it, and the line that leads into them. No rows once the title is decided.
    table_lead: str
    table: TableOut
    # Each match on the way to the title in words, every team's, with its result, its points
    # so far and its chances, and the line that leads into them. Empty before the playoffs
    # while the regular season's games left can still seed the bracket.
    bracket_lead: str
    bracket: list[str]
    # What the figures rest on, for this league.
    cautions: list[str]


class RaceOut(Schema):
    # The chance to make the playoffs, and of a bye while one is in reach, and how many
    # teams make it, in words. In a league that cuts the lowest score each week, the chance to
    # be the last team left and to survive the next cut, how many teams are left, and what the
    # chances rest on or leave out.
    headline: list[str]
    # Every team, with its record and points and its chances, and the line that leads into
    # them. In a league that cuts the lowest score each week, every team left, with its points
    # and its chances.
    table_lead: str
    table: TableOut


class PlayoffsPage(Schema):
    league: LeagueOut
    season: int
    # The week the figures are from: always the week it is now.
    week: int
    generated: datetime
    # The chance to make the playoffs, while the regular season has games left, or in a
    # league that cuts the lowest score each week the chance to be the last team left. None,
    # and `race_skipped` empty, once it has none, or when there is no chance at all to give.
    race: RaceOut | None
    # Why there is no chance to make the playoffs, when the regular season has games left.
    race_skipped: str | None
    # None when there is no chance at the title to give, and `skipped` says why. In a league
    # that cuts the lowest score each week, `race` has the chance to be the last team left in
    # its place, or else `skipped` says why there is none, or which team has won the league.
    playoffs: PlayoffsOut | None
    skipped: str | None
    notes: list[str]


class TradePlayerOut(Schema):
    player_id: str
    # The player as the reports name him, such as "Quinn Backer (QB, KC) [Questionable]".
    text: str


class TradePickOut(Schema):
    # Its id in an address and a request, which no Sleeper player id looks like.
    pick_id: str
    # The pick as `sportstools trade` can be given it among the picks of the team that has it,
    # such as "2027 1st from Rival Manager". A pick to get with no player beside it is looked
    # for on every other team, where a name without a team may fit more than one.
    text: str


class TradeTeamOut(Schema):
    """Another team in the league, with the players and rookie picks a trade can get from it."""

    roster_id: int
    name: str
    players: list[TradePlayerOut]
    # Empty outside a dynasty league.
    picks: list[TradePickOut]


class TradeSideOut(Schema):
    # What the trade does for the team, in figures, and for the other team whether it helps.
    heading: str
    # Each week's change to the team's lineup, and the drops and pickups the trade makes.
    lines: list[str]


class TradeOut(Schema):
    """A trade's worth to both teams in it, as `sportstools trade` prints it."""

    # Who the trade is with and over which weeks, who changes hands, which weeks count nothing
    # for a team, and in a league that cuts a team each week how each team's later weeks count.
    lead: list[str]
    # Whether the trade is worth making for you, and why.
    verdict: str
    yours: TradeSideOut
    theirs: TradeSideOut
    # The players' values above a replacement player, and what they come to in all.
    values_title: str
    values: TableOut
    values_lines: list[str]


class TradePage(Schema):
    league: LeagueOut
    season: int
    # The week shown and the week it is now. Neither, and no week to pick, once the regular
    # season is over, when a dynasty league's trade counts the seasons to come.
    week: int | None
    weeks: list[int]
    current_week: int | None
    # Which seasons a trade counts, once no week of the league's season is left that counts for
    # your team. None before.
    counted: str | None
    # Your players, any of whom a trade can give. None when you have no team in the league.
    yours: list[TradePlayerOut] | None
    # Your rookie picks, which a trade can give too. Empty outside a dynasty league.
    your_picks: list[TradePickOut]
    # Every other team in the league that has a player or a rookie pick.
    teams: list[TradeTeamOut]
    # Why some of a dynasty league's rookie picks, or all of them, are not listed.
    missing_picks: list[str]
    # What the address asks about: players by Sleeper id, and picks by their own.
    give: list[str]
    get: list[str]
    # What the trade asked about does for both teams. None when none is asked about, or
    # when it cannot be looked at, and `refused` says why.
    trade: TradeOut | None
    refused: str | None
    # The command line's notes for the trade, or none when no trade is shown.
    notes: list[str]


class PicksOut(Schema):
    """Your rookie picks in a dynasty league, as `sportstools values` lists them."""

    title: str
    # None when you have none with a value.
    table: TableOut | None
    # What they are worth in all, and why any have no value.
    lines: list[str]


class ValuesOut(Schema):
    """A league's player values, as `sportstools values` lists them."""

    # Which weeks and seasons the values cover and how many teams the league has, which weeks
    # left count nothing for your team, the replacement player at each position, and in a league
    # that cuts a team each week how its later weeks count.
    lead: list[str]
    # Your players that have a value, and how many have none: None when all have one.
    yours_title: str
    yours: TableOut
    unvalued: str | None
    # Your rookie picks. None outside a dynasty league.
    picks: PicksOut | None
    # The league's most valuable players, with who has each.
    best_title: str
    best: TableOut
    # How many players in the league have a value, of whom `best` lists the first.
    valued: int


class ValuesPage(Schema):
    league: LeagueOut
    season: int
    # The week shown and the week it is now, as `TradePage` gives them.
    week: int | None
    weeks: list[int]
    current_week: int | None
    # How many of the league's most valuable players the address asks for.
    top: int
    # None when you have no team in the league, or when nothing is left to count for it, and
    # `skipped` says why.
    values: ValuesOut | None
    skipped: str | None
    # The command line's notes for the values, or none when no values are shown.
    notes: list[str]


class DraftOut(Schema):
    """One draft as it stands, as `sportstools draft` shows it."""

    draft_id: str
    # Which draft it is, where it stands and how many of its picks are made.
    status: str
    # Whose pick it is and when your next one is. Empty once the draft is over.
    clock: list[str]
    # Whether the pick being made now is yours.
    on_the_clock: bool
    # Your picks so far in order, and the picks made last, the latest first.
    yours_title: str
    yours: list[str]
    latest_title: str
    latest: list[str]
    # The best players still there. None once the draft is over, or with nobody valued left.
    best_title: str
    best: TableOut | None
    # That nobody valued is left, and how many rookies have no value.
    left_out: list[str]
    # How many players with a value are still there, of whom `best` lists the first.
    valued: int


class LeagueDraftsOut(Schema):
    """A league's drafts that are not over."""

    league: LeagueOut
    # Why nothing is followed in the league. None when a draft is, or `unordered` names one.
    reason: str | None
    # What the values the players are ranked by cover, as the Values tab says it, and last, while
    # they could not be worked out again, from when they are and why.
    lead: list[str]
    drafts: list[DraftOut]
    # The drafts whose picks go in no set order, which are not followed.
    unordered: list[str]


class DraftPage(Schema):
    # How many of the players still there the address asks for, in each draft.
    top: int
    # When the drafts were read from Sleeper, in words.
    read: str
    # Whether the page goes on reading them, in words, and after how many seconds it is to
    # read them again: None once no draft is left to follow.
    following: str
    again: int | None
    leagues: list[LeagueDraftsOut]
    # The command line's notes for the drafts shown.
    notes: list[str]


class AlertOut(Schema):
    slot: str
    # Whether the slot will score nothing as it stands, rather than only perhaps, as with a
    # questionable starter. See `Alert.certain` for one with no NFL team.
    certain: bool
    # What is wrong, in a sentence or two.
    message: str
    # Who on the bench could take the slot, or why nobody there can.
    remedy: str


class TeamAlertsOut(Schema):
    league: LeagueOut
    alerts: list[AlertOut]
    # What to say before the alerts: why the lineup was not checked, that nothing in it needs
    # fixing, or that Sleeper did not say whether the team has a game. None when they say it all.
    remark: str | None


class AlertsPage(Schema):
    season: int
    week: int
    weeks: list[int]
    current_week: int
    generated: datetime
    heading: str
    teams: list[TeamAlertsOut]
    notes: list[str]


class DigestLeague(Schema):
    """One league's part of the weekly digest."""

    league_id: str
    name: str
    text: str


class DigestPage(Schema):
    """The weekly digest, whole, as `sportstools digest` prints it. Its notification says the
    same in fewer words."""

    season: int
    week: int
    generated: datetime
    # The notification's title. None when there is no digest, and `about` says why.
    title: str | None
    about: str
    # What is said before the leagues of how far the rest can be trusted.
    warnings: list[str]
    leagues: list[DigestLeague]
    notes: list[str]


class NotificationsOut(Schema):
    """Whether a device can turn the notifications on, and what the page says about them."""

    # The public half of the service's key, which a browser subscribes with. None when the
    # service has no key to sign notifications with, so none can be turned on.
    key: str | None
    # What is sent and when, and how many devices have them on, or why none can. With none
    # on, when the last was dropped, if its push service ended it.
    text: str
    devices: int


class ServiceOut(Schema):
    """What a backup or a watch that runs beside the service last did."""

    name: str
    text: str
    # Whether it needs a look, as one that has stopped does. `text` then says why, and what to
    # do about it.
    flagged: bool


class SettingsOut(Schema):
    version: str
    sleeper_username: str | None
    # Whether a key is set. The key itself is never sent.
    odds_api_key_set: bool
    credits: list[str]
    # Whether the service asks for a password, so the page can offer to log out.
    login_required: bool
    # What the page says about it: until when this device is logged in, or why no password
    # is asked for.
    login: str
    notifications: NotificationsOut
    # The backups and the watches with a record of what they did, the last backup first. None
    # on a computer that never ran one.
    services: list[ServiceOut]


# The longest a push service's address or a key is taken to be. Each is far shorter.
MOST_ENDPOINT = 2048
MOST_KEY = 256


class DeviceKeysIn(Schema):
    # The device's public key, and the secret it shares with the service, in base64url.
    p256dh: str = Field(min_length=1, max_length=MOST_KEY)
    auth: str = Field(min_length=1, max_length=MOST_KEY)


class DeviceIn(Schema):
    """A device's subscription, as the browser gives it."""

    endpoint: str = Field(min_length=1, max_length=MOST_ENDPOINT)
    keys: DeviceKeysIn


class EndpointIn(Schema):
    """A device, by the address its notifications go to."""

    endpoint: str = Field(min_length=1, max_length=MOST_ENDPOINT)


class DeviceOut(Schema):
    """Where a device stands with the service, which never sends its address back."""

    # Whether the service has it as one with notifications on.
    on: bool


class NotificationsChangedOut(Schema):
    """What the service did for a device, and the notifications as they now stand."""

    text: str
    # Whether the device has them on now. It does not after a test whose push service says that
    # its subscription has ended.
    on: bool
    notifications: NotificationsOut


class NoticeOut(Schema):
    lines: list[str]


class LoginIn(Schema):
    # The password, sent once over https to be checked. It is never kept or logged.
    password: str = Field(min_length=1, max_length=MOST_CHARACTERS)


class LoginOut(Schema):
    """What the app says once it has logged in or out."""

    text: str


def player_out(player: PlayerOutlook) -> PlayerOut:
    return PlayerOut(
        player_id=player.player_id,
        name=player.name,
        position=player.position,
        team=player.team,
        injury_status=player.injury_status,
        points=player.points,
        spread=player.spread,
        game=lineup_report.opponent(player),
        kickoff=player.kickoff,
        bye=player.bye,
    )


def _optional(player: PlayerOutlook | None) -> PlayerOut | None:
    return player_out(player) if player else None


def call_out(call: Call) -> CallOut:
    return CallOut(
        slot=call.slot,
        player=_optional(call.player),
        was=_optional(call.was),
        alternative=_optional(call.alternative),
        confidence=call.confidence,
        confidence_text=lineup_report.percent(call.confidence)
        if call.confidence is not None
        else "",
        coin_flip=call.coin_flip,
        changed=call.changed,
        locked=call.status is Status.STARTED,
        reasons=list(call.reasons),
    )


def bench_out(call: BenchCall) -> BenchOut:
    return BenchOut(
        player=player_out(call.player),
        instead_of=_optional(call.instead_of),
        chance=call.chance,
        verdict=lineup_report.bench_verdict(call),
        coin_flip=call.coin_flip,
        reasons=list(call.reasons),
    )


def change_out(change: Change) -> ChangeOut:
    return ChangeOut(
        text=lineup_report.describe_change(change),
        room=[lineup_report.describe_move(move) for move in change.moves],
    )


def lineup_out(team: TeamAdvice) -> LineupOut | None:
    advice = team.advice
    if advice is None or not lineup_report.has_players(advice):
        return None
    return LineupOut(
        current_points=advice.current_points,
        recommended_points=advice.recommended_points,
        gain=advice.gain,
        summary=lineup_report.summary(advice, game_unread=team.game_unread),
        changes=[change_out(change) for change in advice.changes],
        calls=[call_out(call) for call in advice.calls],
        bench=[bench_out(call) for call in advice.bench],
    )


def league_out(entry: LeagueLineup) -> LeagueOut:
    """A league and the user's team in it. A league that cuts a team each week shows no
    record: the lowest score is cut each week, so wins and losses count for nothing."""
    league, lineup = entry.league, entry.lineup
    record = None
    if lineup is not None and not league.is_guillotine:
        record = f"{lineup.wins}-{lineup.losses}"
        if lineup.ties:
            record += f"-{lineup.ties}"
    return LeagueOut(
        league_id=league.league_id,
        name=league.name,
        season=league.season,
        team_name=lineup.team_name if lineup else None,
        record=record,
    )


def team_summary(team: TeamAdvice, alerts: int = 0) -> TeamSummary:
    lineup = lineup_out(team)
    return TeamSummary(
        league=league_out(team.entry),
        summary=lineup.summary if lineup else None,
        skipped=lineup_report.remark(team),
        recommended_points=lineup.recommended_points if lineup else None,
        changes=len(lineup.changes) if lineup else 0,
        coin_flips=sum(call.coin_flip for call in lineup.calls) if lineup else 0,
        alerts=alerts,
    )


def kept_out(offseason: Offseason | None) -> KeptOut | None:
    """The dynasty leagues with no week to look at, and what is counted in them. None when
    there are none."""
    if offseason is None or not offseason.kept:
        return None
    return KeptOut(
        text=values_report.kept_line(offseason.season),
        leagues=[
            KeptLeague(league_id=league.league_id, name=league.name) for league in offseason.kept
        ],
    )


def overview_out(
    user: str, report: Report, weeks: Weeks, alerts: AlertReport | None = None
) -> OverviewOut:
    """Every league with its start/sit summary, and with its alerts when they are given."""
    counts = {
        team.entry.league.league_id: len(team.alerts) for team in (alerts.teams if alerts else ())
    }
    return OverviewOut(
        user=user,
        season=report.season,
        week=report.week,
        weeks=list(weeks.choices),
        current_week=weeks.current,
        generated=report.generated,
        teams=[
            team_summary(team, counts.get(team.entry.league.league_id, 0)) for team in report.teams
        ],
        kept=kept_out(weeks.offseason),
        notes=list(report.season_notes),
    )


def _trade_players(lineup: TeamLineup) -> list[TradePlayerOut]:
    """A team's players as a trade lists them: its starters, bench, reserve and taxi."""
    return [
        TradePlayerOut(player_id=player.player_id, text=lineup_report.describe(player))
        for player in members(lineup)
    ]


def _trade_picks(picks: Iterable[RookiePick]) -> list[TradePickOut]:
    return [TradePickOut(pick_id=pick.pick_id, text=pick.name) for pick in picks]


def trade_out(report: TradeReport) -> TradeOut:
    analysis = report.analysis
    header, rows = trade_report.value_table(analysis)
    return TradeOut(
        lead=trade_report.lead_lines(report),
        verdict=trade_report.verdict_line(analysis),
        yours=TradeSideOut(
            heading=trade_report.side_heading(analysis, yours=True),
            lines=trade_report.side_lines(analysis, yours=True),
        ),
        theirs=TradeSideOut(
            heading=trade_report.side_heading(analysis, yours=False),
            lines=trade_report.side_lines(analysis, yours=False),
        ),
        values_title=trade_report.VALUE_TITLE,
        values=TableOut(header=header, rows=rows),
        values_lines=trade_report.value_summary(analysis),
    )


def trade_page(offer: TradeOffer) -> TradePage:
    """The teams to trade with in one league, and the trade asked about, if one was."""
    entry, report, ended = offer.teams.entry, offer.report, offer.teams.ended
    return TradePage(
        league=league_out(entry),
        season=int(entry.league.season),
        week=offer.week,
        weeks=list(offer.weeks),
        current_week=offer.current_week,
        counted=trade_report.ended_line(ended) if ended is not None else None,
        yours=_trade_players(entry.lineup) if entry.lineup is not None else None,
        your_picks=_trade_picks(offer.teams.picks_of(offer.teams.mine)),
        teams=[
            TradeTeamOut(
                roster_id=roster_id,
                name=team.team_name,
                players=_trade_players(team),
                picks=_trade_picks(offer.teams.picks_of(roster_id)),
            )
            for roster_id, team in offer.teams.others
        ],
        missing_picks=list(offer.teams.picks.missing) if offer.teams.picks is not None else [],
        give=list(offer.give),
        get=list(offer.get),
        trade=trade_out(report) if report is not None else None,
        refused=offer.teams.over or offer.refused,
        notes=[*trade_report.notes_for(report, WEB_APP), ATTRIBUTION] if report else [],
    )


def alert_out(alert: Alert) -> AlertOut:
    return AlertOut(
        slot=alert.slot,
        certain=alert.certain,
        message=alert.message,
        remedy=lineup_alerts.remedy(alert, WEB_APP),
    )


def team_alerts_out(team: TeamAlerts) -> TeamAlertsOut:
    return TeamAlertsOut(
        league=league_out(team.entry),
        alerts=[alert_out(alert) for alert in team.alerts],
        remark=lineup_alerts.remark(team),
    )


def picks_out(picks: TeamPicks) -> PicksOut:
    table = pick_report.picks_table(picks)
    return PicksOut(
        title=pick_report.PICKS_TITLE,
        table=TableOut(header=table[0], rows=table[1]) if table is not None else None,
        lines=pick_report.picks_lines(picks),
    )


def values_out(team: TeamValues, top: int) -> ValuesOut | None:
    """A league's values, the `top` most valuable of its players listed. None when the
    owner has no team in it."""
    values = team.values
    if values is None:
        return None
    yours_header, yours_rows = values_report.yours_table(team, values)
    best_header, best_rows = values_report.best_table(team, values, top)
    return ValuesOut(
        lead=values_report.lead_lines(values, best_ball=bool(team.entry.league.settings.best_ball)),
        yours_title=values_report.YOURS_TITLE,
        yours=TableOut(header=yours_header, rows=yours_rows),
        unvalued=values_report.unvalued_line(team, values),
        picks=picks_out(team.picks) if team.picks is not None else None,
        best_title=values_report.best_title(values, top),
        best=TableOut(header=best_header, rows=best_rows),
        valued=len(values.values),
    )


def values_page(report: ValuesReport, weeks: Weeks) -> ValuesPage:
    """The page for the one league in the report."""
    team = report.teams[0]
    values = values_out(team, report.top)
    return ValuesPage(
        league=league_out(team.entry),
        # The league's own, as `TradePage` has it: a renewed league's is the season to come.
        season=int(team.entry.league.season),
        week=report.week,
        weeks=list(weeks.choices),
        current_week=weeks.current if report.week is not None else None,
        top=report.top,
        values=values,
        skipped=team.over,
        notes=[*values_report.notes_for(report, WEB_APP), ATTRIBUTION] if values else [],
    )


def _draft_out(board: Board, league: LeagueDrafts, players: Mapping[str, Player]) -> DraftOut:
    best = None
    if league.values is not None and board.available and not board.over:
        header, rows = draft_report.best_table(board, league)
        best = TableOut(header=header, rows=rows)
    return DraftOut(
        draft_id=board.draft.draft_id,
        status=draft_report.status_line(board),
        clock=draft_report.clock_lines(board, league),
        on_the_clock=draft_report.on_the_clock(board),
        yours_title=draft_report.YOURS_TITLE,
        yours=draft_report.your_picks(board, league, players),
        latest_title=draft_report.LATEST_TITLE,
        latest=draft_report.latest_picks(board, league, players),
        best_title=draft_report.BEST_TITLE,
        best=best,
        left_out=[] if board.over else draft_report.left_out_lines(board),
        valued=board.valued,
    )


def _league_drafts_out(
    league: LeagueDrafts, players: Mapping[str, Player], old: str | None
) -> LeagueDraftsOut:
    lead = draft_report.lead(league)
    return LeagueDraftsOut(
        league=league_out(league.entry),
        reason=league.reason,
        lead=lead if old is None or not league.following else [*lead, old],
        drafts=[_draft_out(board, league, players) for board in league.boards],
        unordered=draft_report.unordered_lines(league.unordered),
    )


def draft_page(report: DraftReport, read_at: datetime, old: str | None) -> DraftPage:
    """Every league's drafts that are not over, as `sportstools draft` prints them. `old` is what
    to say of the values when they could not be worked out again."""
    notes = draft_report.notes(report, WEB_APP)
    return DraftPage(
        top=report.top,
        read=f"Read from Sleeper at {when(read_at, read_at.tzinfo)}.",
        following=draft_report.following_line(report),
        again=int(WATCH_SECONDS) if report.following else None,
        leagues=[_league_drafts_out(league, report.players, old) for league in report.leagues],
        notes=[*notes, ATTRIBUTION] if notes else [],
    )


def alerts_page(report: AlertReport, weeks: Weeks) -> AlertsPage:
    """What needs fixing in every league's lineup, as `sportstools alerts` prints it."""
    context = report.context
    return AlertsPage(
        season=context.season,
        week=context.week,
        weeks=list(weeks.choices),
        current_week=weeks.current,
        generated=context.now,
        heading=lineup_alerts.heading(report),
        teams=[team_alerts_out(team) for team in report.teams],
        notes=lineup_alerts.notes(report, WEB_APP),
    )


def digest_page(season: int, week: int, now: datetime, built: Digest | None) -> DigestPage:
    """The week's digest worked out at `now`, or why there is none."""
    return DigestPage(
        season=season,
        week=week,
        generated=now,
        title=None if built is None else built.title,
        about=weekly_digest.NOTHING if built is None else weekly_digest.worked_out(now),
        warnings=[] if built is None else list(built.warnings),
        leagues=[]
        if built is None
        else [
            DigestLeague(league_id=part.league.league_id, name=part.league.name, text=part.text)
            for part in built.leagues
        ],
        notes=[ATTRIBUTION],
    )


def lineup_page(report: Report, weeks: Weeks) -> LineupPage:
    """The page for the one league in the report."""
    team = report.teams[0]
    lineup = lineup_out(team)
    return LineupPage(
        league=league_out(team.entry),
        season=report.season,
        week=report.week,
        weeks=list(weeks.choices),
        current_week=weeks.current,
        generated=report.generated,
        lineup=lineup,
        skipped=lineup_report.remark(team),
        notes=[*report.notes, *report.season_notes, ATTRIBUTION],
        # The warning under a team is about its calls, so a team without them has none.
        data_age=[
            *report.freshness,
            *([freshness.TEAM_WARNING] if report.stale and lineup is not None else []),
        ],
        stale=report.stale,
        statuses_as_of=report.data_age.statuses_as_of if report.data_age else None,
        projections_as_of=report.data_age.projections_as_of if report.data_age else None,
    )


def target_out(target: Target, budget_left: int | None, last_two: int | None = None) -> TargetOut:
    return TargetOut(
        player=player_out(target.player),
        drop=_optional(target.drop),
        gain=target.gain,
        chance=target.chance,
        chance_text=lineup_report.percent(target.chance),
        later=target.later,
        stash=target.stash,
        verdict=waiver_report.verdict(target),
        trending=target.adds is not None,
        reasons=waiver_report.card_reasons(target, budget_left, last_two),
    )


def watched_out(watched: Watched) -> WatchedOut:
    return WatchedOut(
        player=player_out(watched.player), note=waiver_report.describe_watched(watched)
    )


def waivers_out(team: TeamWaivers) -> WaiversOut | None:
    advice: WaiverAdvice | None = team.advice
    if advice is None:
        return None
    note = waiver_report.league_note(team.entry.league, advice) if advice.targets else None
    return WaiversOut(
        heading=waiver_report.heading(advice),
        intro=waiver_report.intro(advice),
        targets=[
            target_out(target, advice.budget_left, advice.last_two) for target in advice.targets
        ],
        no_move=None if advice.targets else waiver_report.no_move(advice),
        keeper_note=note,
        watched=[watched_out(watched) for watched in advice.watched],
    )


def waivers_page(report: waiver_report.WaiverReport, weeks: Weeks) -> WaiversPage:
    """The page for the one league in the report."""
    team = report.teams[0]
    # A league renewed for the next season has no week to pick, in the last weeks of the
    # season before as well.
    week = report.week if team.dated else None
    return WaiversPage(
        league=league_out(team.entry),
        # The league's own, as `ValuesPage` has it: a renewed league's is the season to come.
        season=int(team.entry.league.season),
        week=week,
        weeks=list(weeks.choices) if week is not None else [],
        current_week=weeks.current if week is not None else None,
        waivers=waivers_out(team),
        # The notes the command line prints, in its order. One of them credits Sleeper.
        notes=[*report.notes, *report.season_notes, ATTRIBUTION],
    )


def starter_out(entry: Entry) -> StarterOut:
    return StarterOut(
        slot=entry.slot,
        player=_optional(entry.player),
        points=entry.points,
        spread=entry.spread or None,
        label=matchup_report.label(entry),
    )


def side_out(side: Side, title: str) -> SideOut:
    return SideOut(
        team_name=side.team_name,
        title=title,
        points=side.points,
        spread=side.spread,
        starters=[starter_out(entry) for entry in side.entries],
    )


def matchup_out(
    outlook: MatchupOutlook, *, median: bool, unpaired: int | None = None
) -> MatchupOut:
    later = outlook.recommended_chance
    theirs = outlook.opponent
    mine_title, theirs_title = matchup_report.titles(outlook)
    return MatchupOut(
        opponent=theirs.team_name,
        headline=matchup_report.headline(outlook),
        chance=outlook.chance,
        chance_text=lineup_report.percent(outlook.chance),
        recommended_chance=later,
        recommended_chance_text=lineup_report.percent(later) if later is not None else "",
        changes=[change_out(change) for change in outlook.changes],
        risk=matchup_report.risk(outlook),
        mine=side_out(outlook.mine, mine_title),
        theirs=side_out(theirs, theirs_title),
        cautions=matchup_report.cautions(outlook, median=median, unpaired=unpaired),
    )


def survival_out(outlook: SurvivalOutlook) -> SurvivalOut:
    later = outlook.recommended_chance
    return SurvivalOut(
        headline=matchup_report.survival_headline(outlook),
        chance=outlook.chance,
        chance_text=lineup_report.percent(outlook.chance),
        recommended_chance=later,
        recommended_chance_text=lineup_report.percent(later) if later is not None else "",
        changes=[change_out(change) for change in outlook.changes],
        risk=matchup_report.survival_risk(outlook),
        table_lead=matchup_report.survival_lead(outlook),
        table=TableOut(
            header=list(matchup_report.SURVIVAL_HEADER),
            rows=[list(row) for row in matchup_report.survival_rows(outlook)],
        ),
        mine=side_out(outlook.mine, matchup_report.survival_title(outlook)),
        cautions=matchup_report.survival_cautions(outlook),
    )


def matchup_page(report: MatchupReport, weeks: Weeks) -> MatchupPage:
    """The page for the one league in the report."""
    team = report.teams[0]
    return MatchupPage(
        league=league_out(team.entry),
        season=report.season,
        week=report.week,
        weeks=list(weeks.choices),
        current_week=weeks.current,
        generated=report.generated,
        matchup=(
            matchup_out(team.outlook, median=team.median, unpaired=team.unpaired)
            if team.outlook
            else None
        ),
        survival=survival_out(team.survival) if team.survival else None,
        skipped=team.skipped,
        notes=matchup_report.notes(report, WEB_APP),
    )


def playoffs_out(outlook: PlayoffOutlook) -> PlayoffsOut:
    return PlayoffsOut(
        headline=playoffs_report.headline(outlook),
        table_lead=playoffs_report.TABLE_LEAD,
        table=TableOut(
            header=list(playoffs_report.TABLE_HEADER),
            rows=[list(row) for row in playoffs_report.table_rows(outlook)],
        ),
        bracket_lead=playoffs_report.BRACKET_LEAD,
        bracket=playoffs_report.bracket(outlook),
        cautions=playoffs_report.cautions(outlook),
    )


def race_out(race: PlayoffRace) -> RaceOut:
    return RaceOut(
        headline=playoffs_report.race_headline(race),
        table_lead=playoffs_report.race_lead(race),
        table=TableOut(
            header=list(playoffs_report.race_header(race)),
            rows=[list(row) for row in playoffs_report.race_rows(race)],
        ),
    )


def last_team_out(outlook: LastTeam) -> RaceOut:
    """The chance to be the last team left, in a league that cuts the lowest score each week,
    with its cautions after its headline."""
    return RaceOut(
        headline=[
            *playoffs_report.last_team_headline(outlook),
            *playoffs_report.last_team_cautions(outlook),
        ],
        table_lead=playoffs_report.last_team_lead(outlook),
        table=TableOut(
            header=list(playoffs_report.last_team_header(outlook)),
            rows=[list(row) for row in playoffs_report.last_team_rows(outlook)],
        ),
    )


def playoffs_page(report: PlayoffsReport) -> PlayoffsPage:
    """The page for the one league in the report.

    In a league that cuts the lowest score each week, the chance to be the last team left
    takes the place of the chance to make the playoffs, and once one team is left, who has won
    the league is why there is no chance to give.
    """
    team = report.teams[0]
    race, skipped = race_out(team.race) if team.race else None, team.skipped
    last = team.last_team
    if last is not None and last.survival is not None:
        race = last_team_out(last)
    elif last is not None:
        skipped = " ".join(playoffs_report.last_team_headline(last))
    return PlayoffsPage(
        league=league_out(team.entry),
        season=report.season,
        week=report.week,
        generated=report.generated,
        race=race,
        race_skipped=team.race_skipped,
        playoffs=playoffs_out(team.outlook) if team.outlook else None,
        skipped=skipped,
        notes=playoffs_report.notes(report, WEB_APP),
    )
