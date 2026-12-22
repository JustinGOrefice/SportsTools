"""Which lineup alerts to send before a round of kickoffs, and how a phone shows them.

A week's games kick off in rounds: Thursday night, Sunday at 1:00, at 4:05 and 4:25 (one
round, since they start close together), Sunday night and Monday night. Before each round
the alerts on starters whose games are in it are sent, since it is the last chance to
change them, with any other alert not sent before that week. So a starter ruled out on
Friday is heard about at the next round, and again before his own game, while a bye that
was already sent waits for the app.
"""

from collections.abc import Collection, Iterator, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta, tzinfo

from sportstools.lineup.alerts import Alert, AlertReport, Problem, TeamAlerts, brief
from sportstools.projections.models import Schedule
from sportstools.promos.report import NOON
from sportstools.push.notify import Notification

# The Alerts page, which a tap on the notification opens.
ALERTS_PAGE = "/#/alerts"


@dataclass(frozen=True)
class Slate:
    """The games of a week that kick off close together, checked once, before the first."""

    # In order, the first first.
    kickoffs: tuple[datetime, ...]

    @property
    def first(self) -> datetime:
        return self.kickoffs[0]

    def holds(self, kickoff: datetime) -> bool:
        return self.kickoffs[0] <= kickoff <= self.kickoffs[-1]


def slates(schedule: Schedule, season: int, week: int, lead: timedelta) -> list[Slate]:
    """The week's rounds of kickoffs, in order. A kickoff within `lead` of a round's first
    is in that round, since a check before the first comes after it. A game without a
    kickoff time is in none."""
    times = sorted(
        {
            game.kickoff
            for game in schedule.games
            if game.season == season and game.week == week and game.kickoff is not None
        }
    )
    rounds: list[list[datetime]] = []
    for kickoff in times:
        if rounds and kickoff - rounds[-1][0] < lead:
            rounds[-1].append(kickoff)
        else:
            rounds.append([kickoff])
    return [Slate(tuple(kickoffs)) for kickoffs in rounds]


# An alert as the watch remembers it was sent: the league, the slot, the player and what
# was wrong. A player whose status changes is a new alert.
Key = tuple[str, str, str | None, Problem]


@dataclass(frozen=True)
class Due:
    """An alert to send, with its team and its player's kickoff, if he has a game."""

    team: TeamAlerts
    alert: Alert
    kickoff: datetime | None

    @property
    def key(self) -> Key:
        player = self.alert.player
        league = self.team.entry.league.league_id
        return (league, self.alert.slot, player.player_id if player else None, self.alert.problem)


def _alerts(report: AlertReport) -> Iterator[Due]:
    for team in report.teams:
        for alert in team.alerts:
            player = alert.player
            kickoff = report.context.kickoff(player) if player is not None else None
            yield Due(team, alert, kickoff)


def due(report: AlertReport, slate: Slate, sent: Collection[Key]) -> list[Due]:
    """The alerts to send before a round: on starters whose games are in it, and every
    other alert not in `sent`, those sent before this week."""
    return [
        item
        for item in _alerts(report)
        if (item.kickoff is not None and slate.holds(item.kickoff)) or item.key not in sent
    ]


def day_and_time(moment: datetime, zone: tzinfo | None) -> str:
    """A kickoff within the week, as a phone has room for it: Sun 1:00 PM EST."""
    local = moment.astimezone(zone)
    half = "AM" if local.hour < NOON else "PM"
    return f"{local:%a} {local.hour % NOON or NOON}:{local:%M} {half} {local:%Z}".strip()


def notification(report: AlertReport, slate: Slate, alerts: Sequence[Due]) -> Notification:
    """The notification for the alerts due before a round: a line for each, under the
    league's name. An alert on a starter in a later round says when his game kicks off."""
    zone = report.context.now.tzinfo
    count = len(alerts)
    title = (
        f"{count} lineup alert{'' if count == 1 else 's'} before {day_and_time(slate.first, zone)}"
    )
    lines = []
    for item in alerts:
        line = f"{item.team.entry.league.name}, {item.alert.slot}: {brief(item.alert)}"
        if item.kickoff is not None and not slate.holds(item.kickoff):
            line += f" His game kicks off {day_and_time(item.kickoff, zone)}."
        lines.append(line)
    context = report.context
    tag = f"lineup-{context.season}-{context.week}-{int(slate.first.timestamp())}"
    return Notification(title, "\n".join(lines), ALERTS_PAGE, tag)
