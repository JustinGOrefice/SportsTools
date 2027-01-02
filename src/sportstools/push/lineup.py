"""Which lineup alerts to send before a round of kickoffs, and how a phone shows them.

A week's games kick off in rounds: Thursday night, Sunday at 1:00, at 4:05 and 4:25 (one
round, since they start close together), Sunday night and Monday night. Before each round
the alerts on starters whose games are in it are sent, since it is the last chance to
change them, with any other alert not sent before that week. So a starter ruled out on
Friday is heard about at the next round, and again before his own game, while a bye that
was already sent waits for the app.

A push service holds a notification for a phone that has not woken for it only while it is
of use. An alert on a starter with a game is of use until the round's first kickoff: by
then his game has kicked off, or it is in a later round, before which the alert is sent
again. An alert with no kickoff of its own, such as an empty slot or a starter on a bye, is
sent once a week, so it is held until the week's last kickoff. A round with alerts of both
kinds sends those with no game as their own notification, unless the round's first kickoff
is the week's last, when both kinds last as long and go together.

A device that has not had the week's alerts with no game, such as one that turned
notifications on since they were sent, gets those still found at the next check, as one
notification of the same kind, to it alone. A device whose push service could not take a
notification is sent it again, alone, or with the devices that missed the same, built by
the same rules from those of its alerts still found, under the same tag and held until the
same time. A round's notification, or the one for a device that has not had the week's
alerts with no game, sent anew under a tag holds every alert still found that the one sent
before under it held, so on a phone it takes that one's place without taking a line away.
"""

from collections.abc import Collection, Iterator, Sequence
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, tzinfo

from sportstools.lineup.alerts import (
    GAME_UNREAD_BRIEF,
    Alert,
    AlertReport,
    Problem,
    TeamAlerts,
    brief,
)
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

    @property
    def last(self) -> datetime:
        return self.kickoffs[-1]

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

    def lasts_until(self, slate: Slate, last: datetime) -> datetime:
        """When the alert, sent before `slate`, is of no more use: the round's first kickoff
        for a starter with a game, and `last`, the week's last kickoff, for an alert with no
        kickoff of its own."""
        return slate.first if self.kickoff is not None else last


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


def found(report: AlertReport) -> frozenset[Key]:
    """Every alert the report lists, by key."""
    return frozenset(item.key for item in _alerts(report))


def still_found(report: AlertReport, keys: Sequence[Key]) -> list[Due]:
    """Those of the alerts `keys` that the report still lists, in their order. One fixed
    since is left out."""
    found = {item.key: item for item in _alerts(report)}
    return [found[key] for key in keys if key in found]


def held_too(report: AlertReport, alerts: Sequence[Due], held: Collection[Key]) -> list[Due]:
    """`alerts`, with those of `held` that the report still lists, in the report's order:
    what a notification sent anew under a tag holds, with `held` the alerts that the one
    sent before under it held, so on a phone it takes that one's place without taking a
    line away. One fixed since is left out."""
    keys = {item.key for item in alerts} | set(held)
    return [item for item in _alerts(report) if item.key in keys]


def earlier(report: AlertReport, sent: Collection[Key]) -> list[Due]:
    """The alerts with no game in `sent`, those sent before this week, that the report still
    lists: what a device that has not had them is sent. One fixed since is left out."""
    return [item for item in _alerts(report) if item.kickoff is None and item.key in sent]


def day_and_time(moment: datetime, zone: tzinfo | None) -> str:
    """A kickoff within the week, as a phone has room for it: Sun 1:00 PM EST."""
    local = moment.astimezone(zone)
    half = "AM" if local.hour < NOON else "PM"
    return f"{local:%a} {local.hour % NOON or NOON}:{local:%M} {half} {local:%Z}".strip()


def notification(
    report: AlertReport, slate: Slate, alerts: Sequence[Due], until: datetime
) -> Notification:
    """The notification for alerts due before a round, which are of use until `until`: a
    line for each, under the league's name. An alert on a starter in a later round says when
    his game kicks off.

    One held past the round's first kickoff is titled for the week, not the round, and has
    a tag of its own, so that on a phone it does not take the place of the round's other
    notification. It holds only the alerts with no game that no check before this one got
    to a device, so its tag names the time of the check too: in place of an earlier check's,
    a later try's or that of a watch started again, it would take alerts off the phone that
    are not sent again.
    """
    context = report.context
    zone = context.now.tzinfo
    counted = _counted(alerts)
    tag = f"lineup-{context.season}-{context.week}-{int(slate.first.timestamp())}"
    if until > slate.first:
        title = f"{counted} for week {context.week}"
        tag += f"-week-{int(context.now.timestamp())}"
    else:
        title = f"{counted} before {day_and_time(slate.first, zone)}"
    lines = []
    for item in alerts:
        line = _line(item)
        if item.kickoff is not None and not slate.holds(item.kickoff):
            line += f" His game kicks off {day_and_time(item.kickoff, zone)}."
        lines.append(line)
    return Notification(title, _body(lines, alerts), ALERTS_PAGE, tag)


def _counted(alerts: Sequence[Due]) -> str:
    count = len(alerts)
    return f"{count} lineup alert{'' if count == 1 else 's'}"


def _line(item: Due) -> str:
    """An alert's line, under its league's name."""
    return f"{item.team.entry.league.name}, {item.alert.slot}: {brief(item.alert)}"


def _body(lines: Sequence[str], alerts: Sequence[Due]) -> str:
    """A notification's body: the `lines` of its alerts, and after them one for each of their
    leagues that Sleeper did not say your team has a game in."""
    unread = dict.fromkeys(item.team.entry.league.name for item in alerts if item.team.game_unread)
    return "\n".join([*lines, *(f"{name}: {GAME_UNREAD_BRIEF}" for name in unread)])


@dataclass(frozen=True)
class Batch:
    """Alerts that go as one notification, and when it is of no more use. A push service
    holds it until then for a phone that has not woken for it."""

    alerts: tuple[Due, ...]
    notification: Notification
    until: datetime


def notifications(
    report: AlertReport, slate: Slate, last: datetime, alerts: Sequence[Due]
) -> list[Batch]:
    """The notifications for the alerts due before a round: one for each time the alerts
    are of use until, with `last` the week's last kickoff. So a round with alerts of both
    kinds sends those with no game as their own notification, unless the round's first
    kickoff is the week's last, when both kinds last as long.

    Those with no game go first and the alerts with a game last, since the round's own
    starters are due at every try of the round, sent before or not: had they reached a
    phone ahead of a notification that then failed, the next try would send them again.
    """
    groups: dict[datetime, list[Due]] = {}
    for item in alerts:
        groups.setdefault(item.lasts_until(slate, last), []).append(item)
    return [
        Batch(tuple(groups[until]), notification(report, slate, groups[until], until), until)
        for until in sorted(groups, reverse=True)
    ]


def catch_up(report: AlertReport, alerts: Sequence[Due], last: datetime) -> Batch:
    """The notification for a device that has not had the week's alerts with no game, such
    as one that turned notifications on since they were sent: `alerts`, those of them still
    found, titled for the week, even in a round that starts at the week's last kickoff, and
    held until `last`, that kickoff, as when they were first sent.

    Its tag names the week alone, so on a phone it takes the place of none of the week's
    other notifications, and a copy sent again takes the first's: as to a device whose push
    service could not take it, or by a watch started again that could not keep that the
    device had them.
    """
    context = report.context
    title = f"{_counted(alerts)} for week {context.week}"
    tag = missed_tag(context.season, context.week)
    body = _body([_line(item) for item in alerts], alerts)
    return Batch(tuple(alerts), Notification(title, body, ALERTS_PAGE, tag), last)


def missed_tag(season: int, week: int) -> str:
    """The tag of the week's notification for a device that has not had its alerts with no
    game, which names the week alone."""
    return f"lineup-{season}-{week}-missed"


def resent(
    report: AlertReport, slate: Slate, alerts: Sequence[Due], until: datetime, tag: str
) -> Batch:
    """A notification for a device whose push service could not take it when it went with
    the tag `tag` before `slate`, held until `until`: built from `alerts`, those of its alerts
    still found, by the rules it was first built by, and sent with the same tag and held
    until the same time. So on the phone it takes the place of no other notification, and a
    copy that did arrive after all is replaced, not shown twice. The catch-up is built as
    `catch_up` builds it."""
    context = report.context
    if tag == missed_tag(context.season, context.week):
        return catch_up(report, alerts, until)
    first = notification(report, slate, alerts, until)
    return Batch(tuple(alerts), replace(first, tag=tag), until)
