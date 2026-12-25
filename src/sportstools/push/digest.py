"""The weekly digest: each league's week in one notification, from the engine's own reports.

For each league with a team of yours, one line: start/sit's changes and the points they
gain, the chance to win the matchup as set and with the changes, or in a league that cuts the
lowest score each week the chance to survive the week's cut, the chance to win the title, or
in such a league the chance to be the last team left, and how many lineup alerts the lineup
has, in the words the reports use. A lineup
that decides nothing this week, with no game in the league's playoffs, once the league's
season is over or in a best-ball league, gets the lineup alerts' reason in place of its
changes. It rests on the news as it stands when it is built. What changes after that
reaches the phone through the lineup alerts before each round of kickoffs.
"""

from collections.abc import Sequence
from datetime import datetime

from sportstools.lineup import freshness, matchup_report, playoffs_report
from sportstools.lineup.advice import Advice
from sportstools.lineup.alerts import BEST_BALL, NO_GAME, AlertReport
from sportstools.lineup.matchup_report import MatchupReport, TeamMatchup
from sportstools.lineup.playoffs_report import PlayoffsReport, TeamPlayoffs
from sportstools.lineup.report import NO_PLAYERS, Report, has_players
from sportstools.places import COMMANDS
from sportstools.projections.models import Schedule
from sportstools.push.notify import Notification
from sportstools.sleeper.lineup import LeagueLineup
from sportstools.weekly import Week, lineup_alerts, matchup_chances, start_sit, title_chances

# The Leagues page, which a tap on the digest opens.
LEAGUES_PAGE = "/#/"

NOTHING = "You have no team whose lineup decides anything this week, so there is no digest."

# Why a lineup decides nothing this week, as the lineup alerts say it. Its start/sit changes
# are left out, and a digest with no other lineup is not sent.
IDLE = frozenset({NO_GAME, BEST_BALL})

# What the digest says first when the injury statuses may be out of date, as `start-sit` does.
STALE = f"WARNING: {freshness.TEAM_WARNING}"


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


def league_line(
    first: str, name: str, matchup: TeamMatchup | None, title: TeamPlayoffs | None, alerts: int
) -> str:
    """One league's part: its name, then each part that has something to say.

    `first` is start/sit's changes, from `changes_line`, or why the lineup decides nothing
    this week in their place. A chance the reports leave out, with their reason, is left out
    here: the app has it.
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
    if alerts:
        parts.append(f"{_plural(alerts, 'lineup alert')}.")
    return f"{name}: {' '.join(parts)}"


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


def digest(
    report: Report, matchups: MatchupReport, titles: PlayoffsReport, alerts: AlertReport
) -> Notification | None:
    """The week's digest: a line for each league with a team of yours, the leagues in the
    order of the start/sit report. None when no lineup of yours decides anything this week,
    as when you have no team, or every league's playoffs are over."""
    by_matchup = {team.entry.league.league_id: team for team in matchups.teams}
    by_title = {team.entry.league.league_id: team for team in titles.teams}
    counts = {team.entry.league.league_id: len(team.alerts) for team in alerts.teams}
    idle = {
        team.entry.league.league_id: team.skipped for team in alerts.teams if team.skipped in IDLE
    }
    lines = []
    changes = flagged = 0
    deciding = False
    for team in report.teams:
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
        lines.append(league_line(first, league.name, matchup, title, count))
        flagged += count
    if not deciding:
        return None
    return Notification(
        title_line(report.week, changes, flagged),
        "\n".join([*([STALE] if stale(report) else []), *report.season_notes, *lines]),
        LEAGUES_PAGE,
        tag(report.season, report.week),
    )


def week_digest(context: Week, lineups: Sequence[LeagueLineup]) -> Notification | None:
    """The digest of the week the context looks at, from the start/sit calls, the chances
    to win the matchup and the title, and the lineup alerts."""
    return digest(
        start_sit(context, lineups, COMMANDS),
        matchup_chances(context, lineups),
        title_chances(context, lineups),
        lineup_alerts(context.client, context.user, context.game_week(), lineups),
    )
