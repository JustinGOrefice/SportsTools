"""The weekly digest: each league's week in a line, from the engine's own reports, in two forms.

The whole digest is what `sportstools digest` prints and the app's Weekly digest page shows.
For each league with a team of yours, one line: start/sit's changes and the points they
gain, the chance to win the matchup as set and with the changes, or in a league that cuts the
lowest score each week the chance to survive the week's cut, the chance to win the title, or
in such a league the chance to be the last team left, and how many lineup alerts the lineup
has, in the words the reports use. A lineup that decides nothing this week, with no game in
the league's playoffs, once the league's season is over or in a best-ball league, gets the
lineup alerts' reason in place of its changes. It rests on the news as it stands when it is
built. What changes after that reaches the phone through the lineup alerts before each round
of kickoffs.

Where Sleeper does not give what a league's chances rest on, such as the week's matchups, its
line says so and has the rest, and the other leagues' lines are whole (#590). In a league's
playoffs, and after them, start/sit needs the matchups too, to know whether your team has a
game, so there the error still ends the digest.

The notification is short, since a phone shows only part of a long one: on 2026-12-31 the
owner could not read the whole of one, and chose one short line a league, none for a league
with nothing left to decide, and a tap that opens the whole digest in the app (#388).
Both forms are made here from the same reports, and their figures by the reports' own functions
(`matchup_report.brief` and `playoffs_report.brief` beside the headlines), so the two cannot
disagree. What each short line says, and which leagues are left out, are Claude's choices:

- A line has the changes and what they gain, the chance to win, or over a round of two weeks to
  win the round, or to survive the week's cut, with the changes after an arrow, the chance at
  the title or to be the last team left, and the alerts. What a report leaves out is left out.
  A best-ball league's chance in a round of two weeks is for this week alone, and says so.
- Left out are a league whose season is over, one that has cut your team, and one your team has
  no game in this week, unless it may still win the title, as on a playoff bye. A best-ball
  league stays while your team has a game, for its chances.
- Beside the league's name a line is meant to take 60 characters or fewer. A usual one takes
  about 50, and one with every part at its longest a few over 60. A name over `NAME_LENGTH`
  is cut at its end, or in its middle where two leagues would then read alike. What is measured
  is characters: how many lines they take, and how many of those are shown, is up to the phone,
  its font and its settings.
- The warning that the injury statuses may be out of date, and what is said while nflverse has
  no statistics of the season, come first, in a few words each.
"""

import logging
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime

from sportstools.lineup import freshness, matchup_report, playoffs_report
from sportstools.lineup.advice import Advice
from sportstools.lineup.alerts import BEST_BALL, NO_GAME, TeamAlerts, team_alerts
from sportstools.lineup.matchup_report import TeamMatchup
from sportstools.lineup.playoffs_report import TeamPlayoffs
from sportstools.lineup.report import NO_PLAYERS, Report, TeamAdvice, has_players
from sportstools.places import COMMANDS
from sportstools.projections.models import Schedule
from sportstools.projections.outlook import NO_STATISTICS_BRIEF
from sportstools.promos.report import when
from sportstools.push.notify import Notification
from sportstools.sleeper import SleeperError
from sportstools.sleeper.lineup import LeagueLineup
from sportstools.sleeper.models import League
from sportstools.weekly import Week, lineup_alerts, start_sit, team_matchup, team_playoffs

logger = logging.getLogger(__name__)

# The app's page with the whole digest, which a tap on the notification opens.
DIGEST_PAGE = "/#/digest"

NOTHING = "You have no team whose lineup decides anything this week, so there is no digest."

# Why a lineup decides nothing this week, as the lineup alerts say it. Its start/sit changes
# are left out, and a digest with no other lineup is not sent.
IDLE = frozenset({NO_GAME, BEST_BALL})

# What the digest says first when the injury statuses may be out of date, as `start-sit` does.
STALE = f"WARNING: {freshness.TEAM_WARNING}"
# The same in the notification.
STALE_BRIEF = "Injury statuses may be out of date."

# Why the digest has no chance for a league where the reports would: Sleeper did not give what it
# rests on, such as the week's matchups.
UNREAD = "Sleeper did not give what this chance rests on."
# What a league's line says then, whole and in the notification: of both its chances, and of the
# chance at the title alone.
CHANCES_UNREAD = ("Your chances could not be read from Sleeper.", "chances not read")
TITLE_UNREAD = ("Your chance at the title could not be read from Sleeper.", "title not read")

# The most characters of a league's name the notification gives. The name is whatever its
# commissioner typed, so a longer one is cut, with an ellipsis in place of the rest.
NAME_LENGTH = 24


def tag(season: int, week: int) -> str:
    """The digest's tag. A device shows a newer digest of the same week in place of the
    last, and the store keeps by it which weeks' digests were sent."""
    return f"digest-{season}-{week}"


def kickoffs(schedule: Schedule, season: int, week: int) -> list[datetime]:
    """The week's kickoff times, the first first. A game without one is left out."""
    return sorted(
        {
            game.kickoff
            for game in schedule.games
            if game.season == season and game.week == week and game.kickoff is not None
        }
    )


def _plural(count: int, word: str) -> str:
    return f"{count} {word}{'' if count == 1 else 's'}"


def changes_line(advice: Advice) -> str:
    """Start/sit's changes and the points they gain, as its summary counts them."""
    if not has_players(advice):
        return NO_PLAYERS
    if not advice.changes:
        return "No changes to make."
    return f"{_plural(len(advice.changes), 'change')} to make ({advice.gain:+.1f} points)."


def _unread(matchup: TeamMatchup | None, title: TeamPlayoffs | None) -> tuple[str, str] | None:
    """What a league's line says of the chances that are `UNREAD`, whole and in the notification.
    None where there are none. The title's is, wherever the matchup's is (`_league_reports`)."""
    if title is None or title.skipped != UNREAD:
        return None
    return CHANCES_UNREAD if matchup is not None and matchup.skipped == UNREAD else TITLE_UNREAD


def league_text(
    first: str, matchup: TeamMatchup | None, title: TeamPlayoffs | None, alerts: int
) -> str:
    """One league's part of the whole digest: each part that has something to say.

    `first` is start/sit's changes, from `changes_line`, or why the lineup decides nothing
    this week in their place. A chance the reports leave out, with their reason, is left out
    here: the app has it. One that could not be read is said to be missing.
    """
    parts = [first]
    if matchup is not None and matchup.survival is not None:
        parts.append(matchup_report.survival_headline(matchup.survival)[0])
    elif matchup is not None and matchup.outlook is not None:
        parts.append(matchup_report.headline(matchup.outlook)[0])
    if title is not None and title.outlook is not None:
        parts.append(playoffs_report.headline(title.outlook)[0])
    elif title is not None and title.last_team is not None:
        parts += playoffs_report.last_team_line(title.last_team)
    if (unread := _unread(matchup, title)) is not None:
        parts.append(unread[0])
    if alerts:
        parts.append(f"{_plural(alerts, 'lineup alert')}.")
    return " ".join(parts)


def _cut(name: str, end: int) -> str:
    """A name of at most `NAME_LENGTH` characters, with an ellipsis in place of what is left out
    before its last `end`."""
    if len(name) <= NAME_LENGTH:
        return name
    start = name[: NAME_LENGTH - 1 - end].rstrip()
    return f"{start}…{name[len(name) - end :].lstrip()}"


def short_names(names: Sequence[str]) -> list[str]:
    """The leagues' names as the notification gives them, each cut to `NAME_LENGTH` characters
    at its end. Where that would leave two alike they are cut in their middle, and where that
    would too, not at all, so that a line never leaves open which league it is of."""
    for end in (0, NAME_LENGTH // 2):
        cut = [_cut(name, end) for name in names]
        if len(set(cut)) == len(set(names)):
            return cut
    return list(names)


def _changes_brief(advice: Advice) -> str:
    """`changes_line` in a few words."""
    if not has_players(advice):
        return "no players"
    if not advice.changes:
        return "no changes"
    return f"{_plural(len(advice.changes), 'change')} ({advice.gain:+.1f})"


def _first_brief(advice: Advice | None, why: str | None, title: TeamPlayoffs | None) -> str | None:
    """What a league's short line begins with: the changes, or `why` its lineup decides
    nothing this week in a few words. None for a league with nothing left to decide, which the
    notification leaves out."""
    if why is None:
        return None if advice is None else _changes_brief(advice)
    if why == BEST_BALL:
        return "best ball"
    # Without a game a team still in the running is on a bye, and the league's season is on. One
    # whose chance at the title could not be read may be.
    if (
        why == NO_GAME
        and title is not None
        and (playoffs_report.may_win(title) or title.skipped == UNREAD)
    ):
        return "no game this week"
    return None


def league_brief(
    first: str, name: str, matchup: TeamMatchup | None, title: TeamPlayoffs | None, alerts: int
) -> str:
    """One league's line in the notification: `league_text` in a few words, from the same
    figures. `first` is what it begins with, from `_first_brief`, and `name` the league's, from
    `short_names`."""
    unread = _unread(matchup, title)
    parts = [
        first,
        matchup_report.brief(matchup) if matchup is not None else None,
        playoffs_report.brief(title) if title is not None else None,
        unread[1] if unread is not None else None,
        _plural(alerts, "alert") if alerts else None,
    ]
    return f"{name}: {', '.join(part for part in parts if part is not None)}"


def title_line(week: int, changes: int, alerts: int) -> str:
    """The digest's title, which a phone shows before it is opened."""
    made = f"{_plural(changes, 'change')} to make" if changes else "no changes to make"
    if alerts:
        made += f", {_plural(alerts, 'lineup alert')}"
    return f"Week {week}: {made}"


def stale(report: Report) -> bool:
    """Whether the injury statuses the calls rest on may be out of date."""
    return report.stale or any(
        team.advice is not None and team.advice.stale_statuses for team in report.teams
    )


@dataclass(frozen=True)
class LeagueWeek:
    """One league's part of the digest."""

    league: League
    # What the whole digest says of it, without its name.
    text: str
    # Its line in the notification, its name included. None when it is left out.
    short: str | None


@dataclass(frozen=True)
class Digest:
    """A week's digest, whole and as the notification sent."""

    season: int
    week: int
    # What a phone shows before the notification is opened, and the whole digest's first line.
    title: str
    # What is said before the leagues of how far the rest can be trusted, whole and short.
    warnings: tuple[str, ...]
    short_warnings: tuple[str, ...]
    leagues: tuple[LeagueWeek, ...]

    @property
    def body(self) -> str:
        """The whole digest under its title."""
        lines = [f"{part.league.name}: {part.text}" for part in self.leagues]
        return "\n".join([*self.warnings, *lines])

    def notification(self) -> Notification:
        """The digest as it is sent: a short line for each league with something to decide."""
        lines = [part.short for part in self.leagues if part.short is not None]
        return Notification(
            self.title,
            "\n".join([*self.short_warnings, *lines]),
            # The page starts afresh at a new address (App.tsx), so a tap reads this week's
            # digest in an app left open on the last one's.
            f"{DIGEST_PAGE}?week={self.week}",
            tag(self.season, self.week),
        )


def digest(
    report: Report,
    matchups: Sequence[TeamMatchup],
    titles: Sequence[TeamPlayoffs],
    alerts: Sequence[TeamAlerts],
) -> Digest | None:
    """The week's digest: a line for each league with a team of yours, the leagues in the
    order of the start/sit report. None when no lineup of yours decides anything this week,
    as when you have no team, or every league's playoffs are over."""
    by_matchup = {team.entry.league.league_id: team for team in matchups}
    by_title = {team.entry.league.league_id: team for team in titles}
    counts = {team.entry.league.league_id: len(team.alerts) for team in alerts}
    idle = {team.entry.league.league_id: team.skipped for team in alerts if team.skipped in IDLE}
    leagues = []
    changes = flagged = 0
    deciding = False
    names = short_names([team.entry.league.name for team in report.teams])
    for team, name in zip(report.teams, names, strict=True):
        league = team.entry.league
        # Start/sit gives no calls, only the reason, for a team without a game or once the
        # league's season is over. The alerts' reason covers a best-ball league.
        advice, why = team.advice, team.skipped or idle.get(league.league_id)
        if why is not None:
            first = why
        elif advice is not None:
            first = changes_line(advice)
            changes += len(advice.changes)
            deciding = True
        else:
            # You have no team in the league.
            continue
        count = counts.get(league.league_id, 0)
        matchup, title = by_matchup.get(league.league_id), by_title.get(league.league_id)
        begins = _first_brief(advice, why, title)
        leagues.append(
            LeagueWeek(
                league,
                league_text(first, matchup, title, count),
                None if begins is None else league_brief(begins, name, matchup, title, count),
            )
        )
        flagged += count
    if not deciding:
        return None
    # The one note a season has says that the projections rest on last season's games.
    return Digest(
        report.season,
        report.week,
        title_line(report.week, changes, flagged),
        ((STALE,) if stale(report) else ()) + tuple(report.season_notes),
        ((STALE_BRIEF,) if stale(report) else ())
        + ((NO_STATISTICS_BRIEF,) if report.season_notes else ()),
        tuple(leagues),
    )


def _league_reports(
    context: Week, team: TeamAdvice, *, every_chance: bool
) -> tuple[TeamMatchup, TeamPlayoffs, TeamAlerts]:
    """A league's chances to win the matchup and the title, and its lineup alerts, beside its
    start/sit calls, `team`.

    Where Sleeper does not give what a chance rests on, it is `UNREAD`, and so is the title's
    where the matchup's is, or with `every_chance` the error is raised. The alerts read the
    week's matchups first. Where Sleeper does not give them they are found without: before a
    league's playoffs the matchups only say who has played already for an NFL team that let him
    go since. In its playoffs start/sit has read them by then, or ended the digest.

    A team without players, or whose season is over, has no chance to miss, so what Sleeper does
    not give of its league is neither said nor raised.
    """
    entry, client, week = team.entry, context.client, context.game_week()
    # A lineup that decides nothing by start/sit's rule has no matchup nor alerts by it either.
    idle = team.skipped
    empty = team.advice is not None and not has_players(team.advice)
    # Without a game this week a team may be on a bye, and still win the title.
    unread = UNREAD if idle in {None, NO_GAME} and not empty else idle or NO_PLAYERS
    matchup = TeamMatchup(entry, skipped=idle or unread)
    title = TeamPlayoffs(entry, skipped=unread)
    alerts = None if idle is None else TeamAlerts(entry, skipped=idle)
    try:
        if alerts is None:
            alerts = lineup_alerts(client, context.user, week, [entry]).teams[0]
            matchup = team_matchup(context, entry)
        title = team_playoffs(context, entry)
    except SleeperError as error:
        if every_chance and unread == UNREAD:
            raise
        logger.warning("Could not read a league's chances from Sleeper: %s", error)
    if alerts is None:
        rosters = client.rosters(entry.league.league_id)
        alerts = team_alerts(entry, None, week, paired=False, rosters=rosters)
    return matchup, title, alerts


def week_digest(
    context: Week, lineups: Sequence[LeagueLineup], *, every_chance: bool = False
) -> Digest | None:
    """The digest of the week the context looks at, from the start/sit calls, the chances
    to win the matchup and the title, and the lineup alerts. Where Sleeper does not give what a
    league's chances rest on, it goes on without them and says so, or with `every_chance` ends
    with the error, as it does where any other read fails."""
    report = start_sit(context, lineups, COMMANDS)
    found = [_league_reports(context, team, every_chance=every_chance) for team in report.teams]
    return digest(
        report,
        [matchup for matchup, _, _ in found],
        [title for _, title, _ in found],
        [alerts for _, _, alerts in found],
    )


def worked_out(now: datetime) -> str:
    """What the app's page says of the digest it shows, worked out at `now`: a notification's
    may be older."""
    return (
        f"Worked out at {when(now, now.tzinfo)} for this page, so its figures may be newer than "
        "a notification's."
    )
