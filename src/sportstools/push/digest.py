"""The weekly digest: each league's week in one notification, from the engine's own reports.

For each league with a team of yours, one line: start/sit's changes and the points they
gain, the chance to win the matchup as set and with the changes, the chance to win the
title, and how many lineup alerts the lineup has, in the words the reports use. It rests on
the news as it stands when it is built. What changes after that reaches the phone through
the lineup alerts before each round of kickoffs.
"""

from collections.abc import Sequence
from datetime import datetime

from sportstools.lineup import matchup_report, playoffs_report
from sportstools.lineup.advice import Advice
from sportstools.lineup.alerts import AlertReport
from sportstools.lineup.matchup_report import MatchupReport, TeamMatchup
from sportstools.lineup.playoffs_report import PlayoffsReport, TeamPlayoffs
from sportstools.lineup.report import Report, has_players
from sportstools.places import COMMANDS
from sportstools.projections.models import Schedule
from sportstools.push.notify import Notification
from sportstools.sleeper.lineup import LeagueLineup
from sportstools.weekly import Week, lineup_alerts, matchup_chances, start_sit, title_chances

# The Leagues page, which a tap on the digest opens.
LEAGUES_PAGE = "/#/"

NOTHING = "You have no team in any of these leagues, so there is no digest."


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
        return playoffs_report.NO_PLAYERS
    if not advice.changes:
        return "No changes to make."
    return f"{_plural(len(advice.changes), 'change')} to make ({advice.gain:+.1f} points)."


def league_line(
    advice: Advice,
    name: str,
    matchup: TeamMatchup | None,
    title: TeamPlayoffs | None,
    alerts: int,
) -> str:
    """One league's part: its name, then each part that has something to say.

    A chance the reports leave out, with their reason, is left out here: the app has it.
    """
    parts = [changes_line(advice)]
    if matchup is not None and matchup.outlook is not None:
        parts.append(matchup_report.headline(matchup.outlook)[0])
    if title is not None and title.outlook is not None:
        parts.append(playoffs_report.headline(title.outlook)[0])
    if alerts:
        parts.append(f"{_plural(alerts, 'lineup alert')}.")
    return f"{name}: {' '.join(parts)}"


def title_line(week: int, changes: int, alerts: int) -> str:
    """The digest's title, which a phone shows before it is opened."""
    made = f"{_plural(changes, 'change')} to make" if changes else "no changes to make"
    if alerts:
        made += f", {_plural(alerts, 'lineup alert')}"
    return f"Week {week}: {made}"


def digest(
    report: Report, matchups: MatchupReport, titles: PlayoffsReport, alerts: AlertReport
) -> Notification | None:
    """The week's digest: a line for each league with a team of yours, the leagues in the
    order of the start/sit report. None when you have no team in any of them."""
    by_matchup = {team.entry.league.league_id: team for team in matchups.teams}
    by_title = {team.entry.league.league_id: team for team in titles.teams}
    counts = {team.entry.league.league_id: len(team.alerts) for team in alerts.teams}
    lines = []
    changes = flagged = 0
    for team in report.teams:
        advice = team.advice
        if advice is None:
            continue
        league = team.entry.league
        count = counts.get(league.league_id, 0)
        matchup, title = by_matchup.get(league.league_id), by_title.get(league.league_id)
        lines.append(league_line(advice, league.name, matchup, title, count))
        changes += len(advice.changes)
        flagged += count
    if not lines:
        return None
    return Notification(
        title_line(report.week, changes, flagged),
        "\n".join(lines),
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
