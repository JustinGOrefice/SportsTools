"""Problems with the lineup a team has set, which a change before kickoff can still fix.

These are checked without projections, so they come quickly and cover every starter,
team defences and kickers included:

- A starting slot with nobody in it.
- A starter on a bye, or with no NFL team, who will not score.
- A starter listed as out, doubtful, on injured reserve or suspended, as the start/sit
  engine reads those statuses.
- A starter listed as questionable, who may sit. This one is a warning, not a fault. So is
  one listed as out or doubtful when a later week than the next to be played is checked,
  because those two cover only that one.

A starter whose game has kicked off is locked, so nothing about him is reported. Nor is
anything about one whose NFL team let him go after his game, though another may have signed
him for a game still to come: Sleeper's points for the week say that he played, where they
are other than 0. A player let go before the week has 0 too, so a starter with no team and no
points is still reported, and once a game of the week has kicked off, in words that leave room
for his having played and scored nothing. For each problem the bench players who could take
the slot are named: those whose position fits it, whose game is still to come, who have not
played yet and who are not ruled out. Which of them to start is the start/sit report's call,
because that needs the projections.

The injury statuses come from Sleeper's player list, which is fetched at most once a day,
so the report says how old they are.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from sportstools.lineup.guillotine import CUT, cuts, earliest_cut, is_cut, open_week
from sportstools.lineup.matchup import GAME_LENGTH
from sportstools.lineup.playoffs import FINAL_WEEK, last_playoff_week, last_week
from sportstools.places import COMMANDS, Places, capital
from sportstools.projections.models import TEAM_DEFENCE, Schedule
from sportstools.projections.nflverse import ATTRIBUTION
from sportstools.projections.outlook import RULED_OUT, SHORT_TERM
from sportstools.promos.report import when
from sportstools.sleeper.lineup import LeagueLineup, LineupPlayer, TeamLineup
from sportstools.sleeper.models import (
    DRAFTING,
    LEAGUE_COMPLETE,
    PRE_DRAFT,
    League,
    Matchup,
    Roster,
    RosterSlots,
)

SLOT_WIDTH = 12

NO_TEAM = "You have no team in this league."
NO_PLAYERS = "This team has no players."
BEST_BALL = "Sleeper sets the lineup itself in a best-ball league, so there is nothing to check."
NO_GAME = (
    "Sleeper lists no game for this team this week, which is in the league's playoffs, "
    "so its lineup decides nothing."
)
# What is said of a team in a week of its league's playoffs where Sleeper did not give the week's
# matchups, which say whether it has a game: beside its alerts and its start/sit calls, and in a
# notification, after its league's name.
GAME_UNREAD = "Sleeper did not say whether this team has a game this week."
GAME_UNREAD_BRIEF = "Sleeper did not say if you have a game."
LOCKED = "Every game this week has kicked off, so the lineup is locked."
NOTHING_TO_FIX = (
    "Nothing to fix: every starter whose game is still to come has a game and no injury listed."
)


def season_over(last: int) -> str:
    """Why no lineup is looked at after a league's playoffs, which ended in week `last`."""
    return f"This league's season is over: its playoffs ended in week {last}."


# Why no lineup is looked at after week 17 in a league without playoffs, and in one whose
# settings do not say when its playoffs end.
NO_PLAYOFFS_OVER = (
    f"This league's season is over: it has no playoffs, so its last week is taken to be week "
    f"{FINAL_WEEK}."
)
UNKNOWN_END_OVER = (
    "This league's season is over: its settings don't say when its playoffs end, so its last "
    f"week is taken to be week {FINAL_WEEK}."
)


def guillotine_over(last: int) -> str:
    """Why no lineup is looked at after the week a league that cuts a team each week has its
    last two teams play, week `last`."""
    return (
        f"This league's season is over: it cuts a team each week, and its last two teams played "
        f"in week {last}."
    )


# Why no lineup is looked at after week 17 in a league that cuts a team each week, where at
# one cut a week its last two teams would play after it.
GUILLOTINE_CAPPED = (
    f"This league's season is over: at one cut a week its last two teams would play after week "
    f"{FINAL_WEEK}, and no week after week {FINAL_WEEK} counts in a league without playoffs."
)


def league_over(
    league: League, rosters: Sequence[Roster] | None = None, *, earliest: int | None = None
) -> str:
    """Why no lineup is looked at after a league's last week, as `last_week` gives it from
    the league and its `rosters`, with `earliest`."""
    found = cuts(league, rosters, earliest=earliest)
    if found is not None:
        return guillotine_over(found.end) if found.end <= FINAL_WEEK else GUILLOTINE_CAPPED
    settings = league.settings
    last = last_playoff_week(settings)
    if last is not None:
        return season_over(last)
    # Sleeper gives 0 to a league without playoffs.
    return UNKNOWN_END_OVER if settings.playoff_week_start else NO_PLAYOFFS_OVER


# Why no lineup is looked at in a league Sleeper lists as complete before its last week, as in
# one that cuts a team each week and is down to its winner. `waivers` says the same.
LISTED_COMPLETE = "This league's season is over: Sleeper lists it as complete."


def why_over(
    league: League,
    week: int,
    rosters: Sequence[Roster] | None = None,
    *,
    earliest: int | None = None,
) -> str | None:
    """Why a league's season is over in `week`. None while it is not.

    It is over after its last week, as `last_week` gives it, and once Sleeper lists it as
    complete, which can come before that week. The last week's words come first, so a league
    listed as complete after it says when its season ended, as every league did before.

    In a league that cuts a team each week, the league's `rosters` say how many teams are
    left, where they are given, and the week looked at is the week of the next cut where that
    comes later (`guillotine.open_week`): once the last two teams' week has its cut, one team
    is left and the season is over, before Sleeper's week moves on. Before any team has been
    cut, the next cut is no earlier than `earliest`, as `guillotine.earliest_cut` gives it.
    """
    if open_week(league, week, rosters, earliest=earliest) > last_week(
        league, rosters, earliest=earliest
    ):
        return league_over(league, rosters, earliest=earliest)
    if league.status == LEAGUE_COMPLETE:
        return LISTED_COMPLETE
    return None


def _free_agents(places: Places) -> str:
    return f"{capital(places.waivers)} ranks the free agents."


def _nobody_fits(places: Places) -> str:
    return f"Nobody on your bench fits this slot. {_free_agents(places)}"


def _nobody_can_play(places: Places) -> str:
    return (
        "Nobody on your bench who fits this slot can play: each has no game still to come this "
        f"week, has already played, or is ruled out. {_free_agents(places)}"
    )


def _which_one(places: Places) -> str:
    return f"{capital(places.start_sit)} says which bench player to start, from the projections."


# The command line's words. A page names its own tabs in their place.
NOBODY_FITS = _nobody_fits(COMMANDS)
NOBODY_CAN_PLAY = _nobody_can_play(COMMANDS)
WHICH_ONE = _which_one(COMMANDS)


class Problem(StrEnum):
    EMPTY = "empty"
    UNKNOWN = "unknown"
    NO_TEAM = "no team"
    BYE = "bye"
    OUT = "out"
    QUESTIONABLE = "questionable"


@dataclass(frozen=True)
class Alert:
    """One slot whose starter will not score, or may not."""

    slot: str
    # None when the slot is empty.
    player: LineupPlayer | None
    problem: Problem
    message: str
    # The bench players who could take the slot, in the order Sleeper lists the bench.
    options: tuple[LineupPlayer, ...]
    # How many bench players have a position that fits the slot, whether or not they can
    # play. With no options, it tells a bench that cannot help from one that has nobody.
    fitting: int = 0

    @property
    def certain(self) -> bool:
        """Whether the slot will score nothing as it stands, rather than only perhaps. A starter
        with no NFL team counts as certain once the week has begun too, as few will have played."""
        return self.problem is not Problem.QUESTIONABLE


@dataclass(frozen=True)
class TeamAlerts:
    entry: LeagueLineup
    alerts: tuple[Alert, ...] = ()
    # Why the lineup was not checked. None when it was.
    skipped: str | None = None
    # Whether the team may have no game this week, in its league's playoffs, as Sleeper did not
    # say (`GAME_UNREAD`).
    game_unread: bool = False


@dataclass(frozen=True)
class AlertReport:
    context: GameWeek
    teams: Sequence[TeamAlerts]
    # When Sleeper's player list, and so the injury statuses, was fetched.
    statuses_as_of: datetime | None

    @property
    def count(self) -> int:
        return sum(len(team.alerts) for team in self.teams)


def describe(player: LineupPlayer) -> str:
    details = ", ".join(part for part in (player.position, player.team) if part)
    text = f"{player.name} ({details})" if details else player.name
    return f"{text} [{player.injury_status}]" if player.injury_status else text


@dataclass(frozen=True)
class GameWeek:
    """The week checked, its games, and the time now, which must carry a time zone."""

    schedule: Schedule
    season: int
    week: int
    now: datetime
    # The week it is, where `week` may be a later one that was asked for. None: `week` itself.
    current: int | None = None

    def kickoff(self, player: LineupPlayer) -> datetime | None:
        game = self.schedule.game_for(self.season, self.week, player.team)
        return game.kickoff if game else None

    def has_game(self, player: LineupPlayer) -> bool:
        return self.schedule.game_for(self.season, self.week, player.team) is not None

    def started(self, player: LineupPlayer) -> bool:
        kickoff = self.kickoff(player)
        return kickoff is not None and kickoff <= self.now

    def played(self, week: int) -> bool:
        """Whether every game of `week` has been on for as long as a game lasts. A week the
        schedule has no games for counts as played."""
        end = self.now - GAME_LENGTH
        return not any(
            game.kickoff is None or game.kickoff > end
            for game in self.schedule.games
            if game.season == self.season and game.week == week
        )

    def begun(self) -> bool:
        """Whether any game this week has kicked off."""
        return any(
            game.season == self.season
            and game.week == self.week
            and game.kickoff is not None
            and game.kickoff <= self.now
            for game in self.schedule.games
        )

    def next_kickoff(self) -> datetime | None:
        """When the next game this week kicks off. None when none whose time is known is left."""
        return min(
            (
                game.kickoff
                for game in self.schedule.games
                if game.season == self.season
                and game.week == self.week
                and game.kickoff is not None
                and game.kickoff > self.now
            ),
            default=None,
        )

    def games_to_come(self) -> bool:
        """Whether any game this week has yet to kick off. A game without a time counts."""
        return any(
            game.season == self.season
            and game.week == self.week
            and (game.kickoff is None or game.kickoff > self.now)
            for game in self.schedule.games
        )

    def ruled_out(self, player: LineupPlayer) -> bool:
        """Whether his injury status says that he will not play this week. Out and doubtful
        cover only the next week to be played, as the projections read them."""
        status = (player.injury_status or "").casefold()
        if status not in SHORT_TERM:
            return status in RULED_OUT
        current = self.week if self.current is None else self.current
        return self.week <= self.schedule.next_week(self.season, self.week, (self.season, current))

    def can_start(self, player: LineupPlayer) -> bool:
        """Whether a bench player could be put in now and play."""
        return self.has_game(player) and not self.started(player) and not self.ruled_out(player)

    def with_kickoff(self, player: LineupPlayer, sentence: str) -> str:
        """The sentence, followed by when the player's game kicks off if that is known."""
        kickoff = self.kickoff(player)
        if kickoff is None:
            return sentence
        return f"{sentence} His game kicks off {when(kickoff, self.now.tzinfo)}."


def find_alerts(
    lineup: TeamLineup, context: GameWeek, scored: Mapping[str, float] | None = None
) -> tuple[Alert, ...]:
    """The problems with a lineup, slot by slot. `scored` holds Sleeper's points so far in the
    week by player id, which say who has played."""
    alerts = []
    for item in lineup.starters:
        found = _problem(item.player, context, scored or {})
        if found is None:
            continue
        problem, message = found
        eligible = RosterSlots.eligible_positions(item.slot)
        fitting = [player for player in lineup.bench if player.position in eligible]
        options = tuple(
            player
            for player in fitting
            if context.can_start(player) and not _has_played(player, scored or {})
        )
        alerts.append(Alert(item.slot, item.player, problem, message, options, len(fitting)))
    return tuple(alerts)


def _has_played(player: LineupPlayer, scored: Mapping[str, float]) -> bool:
    """Whether Sleeper's points for the week say that a player has played, for an NFL team that
    may have let him go since. A team defence may have some before its game, for having allowed
    nothing so far."""
    return bool(scored.get(player.player_id)) and player.position != TEAM_DEFENCE


def _problem(
    player: LineupPlayer | None, context: GameWeek, scored: Mapping[str, float]
) -> tuple[Problem, str] | None:
    """What is wrong with a slot's starter, and the sentence that says so."""
    if player is None:
        return Problem.EMPTY, "Nobody starts here."
    if _has_played(player, scored):
        # His slot is locked and his points count, whichever NFL team he has now.
        return None
    if player.team is None:
        return _without_team(player, context)
    return _this_week(player, context)


def _without_team(player: LineupPlayer, context: GameWeek) -> tuple[Problem, str]:
    if player.position is None:
        return Problem.UNKNOWN, f"Sleeper's player list has no player {player.player_id}."
    sentence = f"{player.name} has no NFL team, so he will not score"
    # He may have played, scored nothing and been let go since, which nothing read here says.
    unless = " unless he has already played this week" if context.begun() else ""
    return Problem.NO_TEAM, f"{sentence}{unless}."


def _this_week(player: LineupPlayer, context: GameWeek) -> tuple[Problem, str] | None:
    """What his game and his injury status say. Nothing once his game has kicked off."""
    if context.started(player):
        return None
    if not context.has_game(player):
        return Problem.BYE, f"{player.name} is on a bye: {player.team} has no game this week."
    status = player.injury_status
    if context.ruled_out(player):
        return Problem.OUT, context.with_kickoff(player, f"{player.name} is listed {status}.")
    if status:
        sentence = f"{player.name} is listed {status}: check that he is active before kickoff."
        return Problem.QUESTIONABLE, context.with_kickoff(player, sentence)
    return None


def has_lineup_players(lineup: TeamLineup) -> bool:
    """Whether a team has anyone to set in its lineup: a starter, or a player on its bench.

    A player on its reserve or taxi list cannot start, so a team of only those has no
    players to the alerts, and to the start/sit calls.
    """
    return any(item.player for item in lineup.starters) or bool(lineup.bench)


def in_playoffs(league: League, week: int) -> bool:
    """Whether `week` is one of the league's playoff weeks, or comes after them."""
    # Sleeper gives 0 to a league without playoffs.
    start = league.settings.playoff_week_start or 0
    return 0 < start <= week


def no_game(  # noqa: PLR0913 - a team's side of the week, and how its league counts weeks
    league: League,
    week: int,
    matchup: Matchup | None,
    paired: bool | None,
    rosters: Sequence[Roster] | None = None,
    *,
    earliest: int | None = None,
) -> str | None:
    """Why a team's lineup decides nothing in `week`. None when it may decide a game.

    After the league's last week its season is over: the last week of its playoffs, or week
    17 where its settings do not say when they end, as in a league without playoffs, so that
    week 18 never counts there. It is over too once Sleeper lists the league as complete,
    which can come before that week (`why_over`). In a week of its playoffs, a team Sleeper
    pairs with nobody has a bye or is out. `matchup` is the team's side of the week, if
    Sleeper lists one, and `paired` whether Sleeper pairs any team in the week, or None where
    it did not give the week's matchups, so that the team may have a game. A round it has not
    paired yet, such as next week's, pairs nobody, so it is not read as a week without a game.
    The league's `rosters`, where they are given, say how many teams are left in a league that
    cuts a team each week, and so when its season ends there (`why_over`, with `earliest`).

    The start/sit calls skip such a team too, with the same words.
    """
    if (over := why_over(league, week, rosters, earliest=earliest)) is not None:
        return over
    if in_playoffs(league, week) and paired and (matchup is None or matchup.matchup_id is None):
        return NO_GAME
    return None


def why_empty(
    league: League,
    lineup: TeamLineup,
    week: int,
    rosters: Sequence[Roster] | None = None,
    *,
    earliest: int | None = None,
) -> str | None:
    """Why a team without players has none: Sleeper has cut it from a league in play that cuts a
    team each week, or the league's season is over, as `why_over` reads it from the same
    `rosters` and `earliest`. Sleeper can show a team without players once its league is over.

    None in a league still to be played, and in one that has yet to finish its draft, whatever
    the week: each report then says that the team has no players.
    """
    if is_cut(league, lineup):
        return CUT
    if league.status in {PRE_DRAFT, DRAFTING}:
        return None
    return why_over(league, week, rosters, earliest=earliest)


def team_alerts(
    entry: LeagueLineup,
    matchup: Matchup | None,
    context: GameWeek,
    *,
    paired: bool | None = True,
    rosters: Sequence[Roster] | None = None,
) -> TeamAlerts:
    """The alerts for one team. `matchup` is its side of the week, if Sleeper lists one,
    `paired` whether Sleeper pairs any team in the week, and `rosters` the league's rosters,
    as `no_game` reads them. A team with nobody to start is told that it has no players, or
    why it has none (`why_empty`).

    Where Sleeper did not give the week's matchups, `paired` is None and the alerts are found all
    the same: a lineup left as it is costs more than an alert not needed. They may then be on a
    starter who has played for an NFL team that let him go since."""
    league, lineup = entry.league, entry.lineup
    if lineup is None:
        return TeamAlerts(entry, skipped=NO_TEAM)
    if league.settings.best_ball:
        return TeamAlerts(entry, skipped=BEST_BALL)
    earliest = earliest_cut(league, context.week, context.played)
    if not has_lineup_players(lineup):
        why = why_empty(league, lineup, context.week, rosters, earliest=earliest)
        return TeamAlerts(entry, skipped=why or NO_PLAYERS)
    idle = no_game(league, context.week, matchup, paired, rosters, earliest=earliest)
    if idle is not None:
        return TeamAlerts(entry, skipped=idle)
    if not context.games_to_come():
        return TeamAlerts(entry, skipped=LOCKED)
    scored = matchup.players_points if matchup is not None else {}
    unread = paired is None and in_playoffs(league, context.week)
    return TeamAlerts(entry, find_alerts(lineup, context, scored), game_unread=unread)


def brief(alert: Alert) -> str:
    """The alert in a few words, as a notification on a phone has room for: who, and what is
    wrong. The bench players who could take the slot are left to the app."""
    player = alert.player
    if player is None or alert.problem is Problem.UNKNOWN:
        return alert.message
    if alert.problem is Problem.BYE:
        return f"{player.name} is on a bye."
    if alert.problem is Problem.NO_TEAM:
        return f"{player.name} has no NFL team."
    return f"{player.name} is listed {player.injury_status}."


def remedy(alert: Alert, places: Places) -> str:
    """Who on the bench could take the slot, or why nobody there can, with where the free
    agents are ranked as `places` names it."""
    if not alert.options:
        return _nobody_can_play(places) if alert.fitting else _nobody_fits(places)
    lead = "If he sits, you could start" if not alert.certain else "You could start"
    return f"{lead}: {', '.join(describe(player) for player in alert.options)}."


def remark(team: TeamAlerts) -> str | None:
    """What to say of a team before its alerts: why the lineup was not checked, that nothing in
    it needs fixing, or that Sleeper did not say whether the team has a game. None when its
    alerts say it all."""
    if team.skipped is not None:
        return team.skipped
    said = [] if team.alerts else [NOTHING_TO_FIX]
    if team.game_unread:
        said.append(GAME_UNREAD)
    return " ".join(said) or None


def _text_alert(alert: Alert) -> list[str]:
    indent = " " * (2 + SLOT_WIDTH)
    return [f"  {alert.slot:<{SLOT_WIDTH}}{alert.message}", f"{indent}{remedy(alert, COMMANDS)}"]


def _text_team(team: TeamAlerts) -> str:
    league, lineup = team.entry.league, team.entry.lineup
    title = f"{league.name} ({league.season})"
    if lineup is not None:
        title += f": {lineup.team_name}"
    lines = [title]
    said = remark(team)
    if said is not None:
        lines.append(f"  {said}")
    for alert in team.alerts:
        lines += _text_alert(alert)
    return "\n".join(lines)


def notes(report: AlertReport, places: Places) -> list[str]:
    zone = report.context.now.tzinfo
    fetched = (
        f" as of {when(report.statuses_as_of, zone)}" if report.statuses_as_of is not None else ""
    )
    lines = [
        f"Injury statuses come from Sleeper's player list{fetched}. It is fetched at most "
        "once a day, as Sleeper asks, so check the latest news before kickoff.",
        "A starter whose game has kicked off is locked, so he is not checked.",
    ]
    if report.count:
        lines.append(_which_one(places))
    lines.append(ATTRIBUTION)
    return lines


def heading(report: AlertReport) -> str:
    alerts = report.count
    return (
        f"Lineup alerts for week {report.context.week} of {report.context.season}: "
        f"{alerts or 'none'}{'' if not alerts else ' to look at'}"
    )


def render_text(report: AlertReport) -> str:
    sections = [heading(report), *(_text_team(team) for team in report.teams)]
    return "\n\n".join(sections) + "\n\n" + "\n".join(notes(report, COMMANDS))
