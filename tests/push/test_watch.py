"""The alerts watch, with a clock the tests move on in place of sleeping, stand-ins for
Sleeper, nflverse and the devices, and, where a test needs one, a store in the test's own
folder. Every league, team and player here is made up."""

from collections.abc import Callable, Sequence
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from sportstools.lineup.alerts import AlertReport, GameWeek, Problem, TeamAlerts, find_alerts
from sportstools.projections.models import Game, Schedule
from sportstools.projections.nflverse import NflverseError
from sportstools.push.notify import NO_DEVICES, Notification, Sent
from sportstools.push.watch import (
    AlertWatch,
    WeekGames,
    alert_tag,
    device_name,
    device_tag,
    expires,
    read_kept,
    round_tag,
    week_tag,
)
from sportstools.push.webpush import Subscription
from sportstools.sleeper import SleeperError
from sportstools.sleeper.lineup import LeagueLineup, TeamLineup
from sportstools.store import FILE_NAME, Store, StoreError
from tests.fakes import LEAGUE_ID
from tests.lineup.builders import player, team_lineup
from tests.lineup.test_alerts import league
from tests.push.test_lineup import (
    EARLY_LATE,
    FIRST,
    LEAD,
    MONDAY,
    SCHEDULE,
    SUNDAY,
    SUNDAY_NIGHT,
    THURSDAY,
    eastern,
)

WATCHING = (
    "Watching the lineups. Each round of kickoffs is checked 60 minutes before it, and what "
    "needs fixing is sent to each device with notifications turned on. Stop with Ctrl+C."
)
SENT = Sent("Sent to 1 device.", reached=1)
# What a check before Thursday's game says first, with alerts of both kinds to send.
ON_THEIR_OWN = (
    "Checked at Thu Dec 17, 7:15 PM EST, before the kickoff at Thu Dec 17, 8:15 PM EST: the "
    "alerts with no game make a notification of their own, of use until the week's last "
    "kickoff at Mon Dec 21, 8:15 PM EST.\n"
)
# FIRST's starter ruled out, as a notification before Thursday's game says it.
RULED_OUT = "Hurt Passer is listed Out. His game kicks off Sun 1:00 PM EST."
# FIRST's alerts with a game, before Thursday's.
WITH_A_GAME = (
    "2 lineup alerts before Thu 8:15 PM EST\n"
    f"Main League, QB: {RULED_OUT}\n"
    "Main League, WR: Maybe Wideout is listed Questionable. His game kicks off Sun 8:20 PM "
    "EST.\n"
)


# What a push service that cannot take a notification now makes of it.
FAILED = Sent("Not sent: its push service answered HTTP 503.", again=True)
# FIRST, once its WR slot is empty too.
EMPTIER = team_lineup(
    [
        ("QB", player("Hurt Passer", "QB", 20.0, team="KC", injury_status="Out")),
        ("RB", None),
        ("WR", None),
    ]
)
# What a store that cannot be used says.
UNUSABLE = "the store at /data could not be used (OperationalError)."

# Made-up devices, at the push services' own hosts. The watch keeps each by a digest of its
# endpoint, never the endpoint.
PHONE = Subscription(
    "https://fcm.googleapis.com/fcm/send/made-up-phone", "made-up-p256dh", "made-up-auth"
)
LAPTOP = Subscription(
    "https://wns2-by3p.notify.windows.com/w/?token=made-up-laptop", "made-up-p256dh", "made-up-auth"
)
TABLET = Subscription(
    "https://updates.push.services.mozilla.com/wpush/v2/made-up-tablet",
    "made-up-p256dh",
    "made-up-auth",
)


def delivered(devices: Sequence[Subscription]) -> Sent:
    """What sending to these devices comes to when each push service takes it, as the
    notifier says it. With none, as when a test keeps no device, the one device of SENT."""
    if not devices:
        return SENT
    count = len(devices)
    return Sent(
        f"Sent to {count} device{'' if count == 1 else 's'}.",
        reached=count,
        endpoints=tuple(device.endpoint for device in devices),
    )


class Harness:
    """The watch's stand-ins: a clock that sleeping moves on, a week, the lineups and the
    devices. Sleeping past `until` stops the watch, as Ctrl+C would."""

    def __init__(self, start: datetime, until: datetime) -> None:
        self.now = start
        self.until = until
        self.lines: list[str] = []
        # When each line was said.
        self.said_at: list[datetime] = []
        self.sleeps: list[float] = []
        self.sent: list[tuple[Notification, datetime]] = []
        # The endpoints each notification was sent to alone, or None when it went to every
        # device.
        self.sent_to: list[tuple[str, ...] | None] = []
        # The week it is at a time: week 15 unless a test says otherwise.
        self.week_at: Callable[[datetime], WeekGames | None] = lambda _: WeekGames(
            2026, 15, SCHEDULE
        )
        self.lineups: list[tuple[str, TeamLineup]] = [("Main League", FIRST)]
        # The lineups at a time: `lineups` unless a test says otherwise.
        self.lineups_at: Callable[[datetime], list[tuple[str, TeamLineup]]] = lambda _: self.lineups
        # What the next reads and sends fail with, or answer, in turn.
        self.week_failures: list[Exception] = []
        self.check_failures: list[Exception] = []
        self.answers: list[Sent | Exception] = []
        # What the watch keeps it sent in: none, to keep it in memory alone, unless a test
        # says otherwise.
        self.store: Store | None = None
        # Devices that turn notifications on at a time, in order: each is kept in the store
        # at the watch's first look at the week from then.
        self.turned_on: list[tuple[datetime, Subscription]] = []

    def clock(self) -> datetime:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        moment = self.now + timedelta(seconds=seconds)
        if moment > self.until:
            raise KeyboardInterrupt
        self.now = moment

    def read_week(self) -> WeekGames | None:
        while self.turned_on and self.turned_on[0][0] <= self.now:
            at, device = self.turned_on.pop(0)
            assert self.store is not None, "a device is kept in the store"
            self.store.save_device(device, at)
        if self.week_failures:
            raise self.week_failures.pop(0)
        return self.week_at(self.now)

    def check(self, games: WeekGames, now: datetime) -> AlertReport:
        if self.check_failures:
            raise self.check_failures.pop(0)
        week = GameWeek(games.schedule, games.season, games.week, now)
        teams = [
            TeamAlerts(
                LeagueLineup(league().model_copy(update={"name": name}), lineup),
                find_alerts(lineup, week),
            )
            for name, lineup in self.lineups_at(now)
        ]
        return AlertReport(week, teams, None)

    def send(
        self,
        notification: Notification,
        kickoff: datetime,
        *,
        to: Sequence[Subscription] | None = None,
    ) -> Sent:
        self.sent.append((notification, kickoff))
        self.sent_to.append(None if to is None else tuple(device.endpoint for device in to))
        if self.answers:
            answer = self.answers.pop(0)
        elif to is not None:
            answer = delivered(to)
        else:
            answer = delivered([] if self.store is None else self.store.devices())
        if isinstance(answer, Exception):
            raise answer
        return answer

    def went(self) -> list[tuple[str, datetime, tuple[str, ...] | None]]:
        """Each notification sent, by its title, when it is of no more use, and who it went
        to alone, or None for every device."""
        return [
            (note.title, until, to)
            for (note, until), to in zip(self.sent, self.sent_to, strict=True)
        ]

    def say(self, line: str) -> None:
        self.lines.append(line)
        self.said_at.append(self.now)

    def run(self, lead: timedelta = LEAD) -> list[str]:
        watch = AlertWatch(
            self.read_week,
            self.check,
            self.send,
            self.store,
            lead=lead,
            clock=self.clock,
            sleep=self.sleep,
            say=self.say,
        )
        with pytest.raises(KeyboardInterrupt):
            watch.run()
        return self.lines


def test_each_round_is_checked_an_hour_before_and_only_what_is_due_is_sent() -> None:
    harness = Harness(eastern(17, 12), MONDAY + timedelta(hours=1))

    assert harness.run() == [
        WATCHING,
        "Next check at Thu Dec 17, 7:15 PM EST, before the kickoff at Thu Dec 17, 8:15 PM EST.",
        (
            f"{ON_THEIR_OWN}"
            "1 lineup alert for week 15\n"
            "Main League, RB: Nobody starts here.\n"
            "Sent to 1 device.\n"
            f"{WITH_A_GAME}"
            "Sent to 1 device."
        ),
        "Next check at Sun Dec 20, 12:00 PM EST, before the kickoff at Sun Dec 20, 1:00 PM EST.",
        (
            "Checked at Sun Dec 20, 12:00 PM EST, before the kickoff at Sun Dec 20, 1:00 PM EST: "
            "1 lineup alert before Sun 1:00 PM EST\n"
            "Main League, QB: Hurt Passer is listed Out.\n"
            "Sent to 1 device."
        ),
        "Next check at Sun Dec 20, 3:05 PM EST, before the kickoff at Sun Dec 20, 4:05 PM EST.",
        (
            "Checked at Sun Dec 20, 3:05 PM EST, before the kickoff at Sun Dec 20, 4:05 PM EST: "
            "nothing to send."
        ),
        "Next check at Sun Dec 20, 7:20 PM EST, before the kickoff at Sun Dec 20, 8:20 PM EST.",
        (
            "Checked at Sun Dec 20, 7:20 PM EST, before the kickoff at Sun Dec 20, 8:20 PM EST: "
            "1 lineup alert before Sun 8:20 PM EST\n"
            "Main League, WR: Maybe Wideout is listed Questionable.\n"
            "Sent to 1 device."
        ),
        "Next check at Mon Dec 21, 7:15 PM EST, before the kickoff at Mon Dec 21, 8:15 PM EST.",
        (
            "Checked at Mon Dec 21, 7:15 PM EST, before the kickoff at Mon Dec 21, 8:15 PM EST: "
            "nothing to send."
        ),
        # Checked an hour before it kicks off, so the week's last round is not yet under way.
        "No round of week 15 is left to check. The week is read again every 30 minutes.",
        "Every game of week 15 has kicked off. The week is read again every 30 minutes.",
    ]
    # The empty slot is of use until the week's last kickoff, and the alerts with a game only
    # until their round's first.
    assert [(note.title, until) for note, until in harness.sent] == [
        ("1 lineup alert for week 15", MONDAY),
        ("2 lineup alerts before Thu 8:15 PM EST", THURSDAY),
        ("1 lineup alert before Sun 1:00 PM EST", SUNDAY),
        ("1 lineup alert before Sun 8:20 PM EST", SUNDAY_NIGHT),
    ]
    # It is still sent once a week.
    assert [note.body.count("Nobody starts here.") for note, _ in harness.sent] == [1, 0, 0, 0]
    # It wakes at least every half hour while it waits, and no more often.
    assert max(harness.sleeps) == 30 * 60
    assert harness.sleeps.count(0) == 5


def test_a_watch_started_after_a_check_was_due_checks_at_once() -> None:
    harness = Harness(SUNDAY - timedelta(minutes=10), SUNDAY)

    lines = harness.run()

    assert lines[1].startswith(
        "Checked at Sun Dec 20, 12:50 PM EST, before the kickoff at Sun Dec 20, 1:00 PM EST: "
        "the alerts with no game make a notification of their own"
    )
    assert harness.sleeps[0] == 0


def test_a_lineup_with_nothing_to_fix_sends_nothing() -> None:
    harness = Harness(THURSDAY - LEAD, THURSDAY)
    harness.lineups = []

    harness.run()

    assert harness.sent == []
    assert harness.lines[1] == (
        "Checked at Thu Dec 17, 7:15 PM EST, before the kickoff at Thu Dec 17, 8:15 PM EST: "
        "nothing to send."
    )


def test_lineups_that_cannot_be_read_are_tried_again_while_there_is_time() -> None:
    harness = Harness(THURSDAY - LEAD, THURSDAY)
    harness.check_failures = [SleeperError("Sleeper answered 503"), NflverseError("no schedule")]

    lines = harness.run()

    assert lines[1:4] == [
        (
            "Checked at Thu Dec 17, 7:15 PM EST, before the kickoff at Thu Dec 17, 8:15 PM EST: "
            "the lineups cannot be read now (Sleeper answered 503). Tried again in 5 minutes."
        ),
        "Next check at Thu Dec 17, 7:20 PM EST, before the kickoff at Thu Dec 17, 8:15 PM EST.",
        (
            "Checked at Thu Dec 17, 7:20 PM EST, before the kickoff at Thu Dec 17, 8:15 PM EST: "
            "the lineups cannot be read now (no schedule). Tried again in 5 minutes."
        ),
    ]
    assert lines[5].startswith("Checked at Thu Dec 17, 7:25 PM EST")
    # The round's two notifications, the alerts with no game on their own.
    assert len(harness.sent) == 2


def test_a_round_is_given_up_on_after_three_tries_or_near_its_kickoff() -> None:
    harness = Harness(THURSDAY - LEAD, THURSDAY)
    harness.check_failures = [SleeperError("down")] * 3

    lines = harness.run()

    assert [line.rsplit(". ", 1)[-1] for line in lines if line.startswith("Checked")] == [
        "Tried again in 5 minutes.",
        "Tried again in 5 minutes.",
        "Not tried again before this kickoff.",
    ]
    assert harness.sent == []

    late = Harness(THURSDAY - timedelta(minutes=4), THURSDAY)
    late.check_failures = [SleeperError("down")]
    assert late.run()[1].endswith("Not tried again before this kickoff.")


def test_a_notification_no_device_got_is_sent_again_and_counted_as_new() -> None:
    harness = Harness(THURSDAY - LEAD, SUNDAY - LEAD)
    harness.answers = [
        Sent("Not sent: its push service answered HTTP 503.", again=True),
        StoreError("the store at /data could not be used (OperationalError)."),
        Sent("Not sent: its push service answered HTTP 503.", again=True),
    ]

    lines = harness.run()

    checked = [line for line in lines if line.startswith("Checked")]
    assert checked[0] == (
        f"{ON_THEIR_OWN}"
        "1 lineup alert for week 15\n"
        "Main League, RB: Nobody starts here.\n"
        "Not sent: its push service answered HTTP 503.\n"
        f"{WITH_A_GAME}"
        "Not sent, since the notification before it was not.\n"
        "Tried again in 5 minutes."
    )
    assert [line.splitlines()[3] for line in checked[1:3]] == [
        (
            "Not sent: the devices cannot be read (the store at /data could not be used "
            "(OperationalError))."
        ),
        "Not sent: its push service answered HTTP 503.",
    ]
    # The third try is the round's last, so the alerts with a game go anyway.
    assert checked[2].endswith(
        "Not sent: its push service answered HTTP 503.\n"
        f"{WITH_A_GAME}"
        "Sent to 1 device.\n"
        "Not tried again before this kickoff. The alerts with no game are tried again before "
        "the next round."
    )
    # The first two tries sent only the first of the two. The empty slot reached no device on
    # Thursday, so Sunday's check sends it again, with the round's own starter.
    assert [note.title for note, _ in harness.sent] == [
        "1 lineup alert for week 15",
        "1 lineup alert for week 15",
        "1 lineup alert for week 15",
        "2 lineup alerts before Thu 8:15 PM EST",
        "1 lineup alert for week 15",
        "1 lineup alert before Sun 1:00 PM EST",
    ]
    assert checked[3].endswith("Sent to 1 device.")


def test_on_a_rounds_last_try_the_alerts_with_a_game_go_after_a_failed_first() -> None:
    # Started 3 minutes before the kickoff, too near it for a second try.
    harness = Harness(SUNDAY - timedelta(minutes=3), SUNDAY)
    out = player("Sunday Back", "RB", 20.0, team="KC", injury_status="Out")
    harness.lineups = [("Main League", team_lineup([("RB", out), ("WR", None)]))]
    harness.answers = [
        Sent("Not sent: its push service answered HTTP 503.", again=True),
        StoreError("the store at /data could not be used (OperationalError)."),
    ]

    lines = harness.run()

    assert lines[1] == (
        "Checked at Sun Dec 20, 12:57 PM EST, before the kickoff at Sun Dec 20, 1:00 PM EST: the "
        "alerts with no game make a notification of their own, of use until the week's last "
        "kickoff at Mon Dec 21, 8:15 PM EST.\n"
        "1 lineup alert for week 15\n"
        "Main League, WR: Nobody starts here.\n"
        "Not sent: its push service answered HTTP 503.\n"
        "1 lineup alert before Sun 1:00 PM EST\n"
        "Main League, RB: Sunday Back is listed Out.\n"
        "Not sent: the devices cannot be read (the store at /data could not be used "
        "(OperationalError)).\n"
        "Not tried again before this kickoff. The alerts with no game are tried again before "
        "the next round."
    )
    # Both were tried, each with its own expiry.
    assert [(note.title, until) for note, until in harness.sent] == [
        ("1 lineup alert for week 15", MONDAY),
        ("1 lineup alert before Sun 1:00 PM EST", SUNDAY),
    ]


def test_a_last_try_whose_alerts_with_no_game_went_says_nothing_of_them() -> None:
    # Too near the kickoff for a second try. The empty slot reaches the phone, and only the
    # round's own notification does not.
    harness = Harness(SUNDAY - timedelta(minutes=3), SUNDAY)
    out = player("Sunday Back", "RB", 20.0, team="KC", injury_status="Out")
    harness.lineups = [("Main League", team_lineup([("RB", out), ("WR", None)]))]
    harness.answers = [SENT, FAILED]

    lines = harness.run()

    assert lines[1].endswith(
        "1 lineup alert for week 15\n"
        "Main League, WR: Nobody starts here.\n"
        "Sent to 1 device.\n"
        "1 lineup alert before Sun 1:00 PM EST\n"
        "Main League, RB: Sunday Back is listed Out.\n"
        "Not sent: its push service answered HTTP 503.\n"
        "Not tried again before this kickoff."
    )
    # Nor when the round has no alerts with no game at all.
    alone = Harness(SUNDAY - timedelta(minutes=3), SUNDAY)
    alone.lineups = [("Main League", team_lineup([("RB", out)]))]
    alone.answers = [FAILED]
    assert alone.run()[1].endswith(
        "Not sent: its push service answered HTTP 503. Not tried again before this kickoff."
    )


def test_when_only_the_second_notification_fails_only_it_is_sent_again() -> None:
    harness = Harness(THURSDAY - LEAD, THURSDAY)
    harness.answers = [SENT, Sent("Not sent: its push service answered HTTP 503.", again=True)]

    lines = harness.run()

    assert lines[1] == (
        f"{ON_THEIR_OWN}"
        "1 lineup alert for week 15\n"
        "Main League, RB: Nobody starts here.\n"
        "Sent to 1 device.\n"
        f"{WITH_A_GAME}"
        "Not sent: its push service answered HTTP 503.\n"
        "Tried again in 5 minutes."
    )
    # The empty slot reached the phone, so the next try sends the rest alone.
    assert lines[3] == (
        "Checked at Thu Dec 17, 7:20 PM EST, before the kickoff at Thu Dec 17, 8:15 PM EST: "
        f"{WITH_A_GAME}"
        "Sent to 1 device."
    )
    assert [(note.title, until) for note, until in harness.sent] == [
        ("1 lineup alert for week 15", MONDAY),
        ("2 lineup alerts before Thu 8:15 PM EST", THURSDAY),
        ("2 lineup alerts before Thu 8:15 PM EST", THURSDAY),
    ]


def test_a_later_try_sends_new_alerts_with_no_game_beside_those_already_sent() -> None:
    harness = Harness(THURSDAY - LEAD, THURSDAY)
    # The empty RB slot reaches the phone and the alerts with a game do not. By the next try
    # the WR slot is empty too.
    harness.answers = [SENT, FAILED]
    harness.lineups_at = lambda now: [("Main League", FIRST if now == THURSDAY - LEAD else EMPTIER)]

    lines = harness.run()

    assert lines[3] == (
        f"{ON_THEIR_OWN}"
        "1 lineup alert for week 15\n"
        "Main League, WR: Nobody starts here.\n"
        "Sent to 1 device.\n"
        "1 lineup alert before Thu 8:15 PM EST\n"
        f"Main League, QB: {RULED_OUT}\n"
        "Sent to 1 device."
    ).replace("Thu Dec 17, 7:15 PM", "Thu Dec 17, 7:20 PM")
    # The second try's alert with no game has a tag of its own, with the time of its check,
    # so on the phone it does not take the place of the first's, whose empty RB slot is not
    # sent again.
    tag = f"lineup-2026-15-{int(THURSDAY.timestamp())}"
    first, second = THURSDAY - LEAD, THURSDAY - LEAD + timedelta(minutes=5)
    assert [(note.tag, note.body.splitlines()[0]) for note, _ in harness.sent] == [
        (f"{tag}-week-{int(first.timestamp())}", "Main League, RB: Nobody starts here."),
        (tag, f"Main League, QB: {RULED_OUT}"),
        (f"{tag}-week-{int(second.timestamp())}", "Main League, WR: Nobody starts here."),
        (tag, f"Main League, QB: {RULED_OUT}"),
    ]


def test_an_alert_with_no_game_alone_lasts_until_the_weeks_last_kickoff() -> None:
    harness = Harness(THURSDAY - LEAD, MONDAY + timedelta(hours=1))
    harness.lineups = [("Main League", team_lineup([("RB", None)]))]

    lines = harness.run()

    assert lines[1] == (
        "Checked at Thu Dec 17, 7:15 PM EST, before the kickoff at Thu Dec 17, 8:15 PM EST: "
        "1 lineup alert for week 15\n"
        "Main League, RB: Nobody starts here.\n"
        "Sent to 1 device."
    )
    # Sent once, before Thursday's game, and held until Monday night's.
    assert [(note.title, until) for note, until in harness.sent] == [
        ("1 lineup alert for week 15", MONDAY)
    ]
    assert (
        lines.count(
            "Checked at Sun Dec 20, 12:00 PM EST, before the kickoff at Sun Dec 20, 1:00 PM EST: "
            "nothing to send."
        )
        == 1
    )


# A week whose last round is two Monday games 45 minutes apart.
MONDAY_EARLY = MONDAY - timedelta(minutes=45)
DOUBLEHEADER = WeekGames(
    2026, 15, Schedule([*SCHEDULE.games, Game(2026, 15, "CHI", "MIN", kickoff=MONDAY_EARLY)])
)


def test_the_weeks_last_kickoff_is_the_last_of_its_last_round() -> None:
    harness = Harness(THURSDAY - LEAD, THURSDAY)
    harness.week_at = lambda _: DOUBLEHEADER
    harness.lineups = [("Main League", team_lineup([("RB", None)]))]

    harness.run()

    # The empty slot is of use until the later Monday game, not the round's first.
    assert [(note.title, until) for note, until in harness.sent] == [
        ("1 lineup alert for week 15", MONDAY)
    ]


def test_a_week_has_kicked_off_only_once_its_last_game_has() -> None:
    # The last round is checked at 7:27, then the week is read at 7:57, between the two
    # Monday games, and at 8:27, after the second.
    harness = Harness(MONDAY_EARLY - timedelta(minutes=3), MONDAY + timedelta(minutes=15))
    harness.week_at = lambda _: DOUBLEHEADER

    lines = harness.run()

    said = zip(harness.said_at, lines, strict=True)
    assert [(at, line) for at, line in said if line.startswith(("No round", "Every"))] == [
        (
            MONDAY_EARLY - timedelta(minutes=3),
            "No round of week 15 is left to check. The week is read again every 30 minutes.",
        ),
        (
            MONDAY + timedelta(minutes=12),
            "Every game of week 15 has kicked off. The week is read again every 30 minutes.",
        ),
    ]


def test_a_watch_started_after_the_last_rounds_first_kickoff_checks_nothing() -> None:
    # Started at 7:35, between the two Monday games, so no round is left to check, though
    # none was checked by this watch.
    harness = Harness(MONDAY_EARLY + timedelta(minutes=5), MONDAY + timedelta(minutes=30))
    harness.week_at = lambda _: DOUBLEHEADER

    lines = harness.run()

    assert lines[1:] == [
        "No round of week 15 is left to check. The week is read again every 30 minutes.",
        "Every game of week 15 has kicked off. The week is read again every 30 minutes.",
    ]
    assert harness.sent == []


def test_with_no_round_after_it_a_last_try_says_nothing_of_a_next_one() -> None:
    # Too near the round's kickoff for a second try.
    harness = Harness(MONDAY_EARLY - timedelta(minutes=3), MONDAY_EARLY)
    harness.week_at = lambda _: DOUBLEHEADER
    night = player("Night Wideout", "WR", 9.0, team="ARI", injury_status="Out")
    harness.lineups = [("Main League", team_lineup([("RB", None), ("WR", night)]))]
    harness.answers = [Sent("Not sent: its push service answered HTTP 503.", again=True)]

    lines = harness.run()

    assert lines[1] == (
        "Checked at Mon Dec 21, 7:27 PM EST, before the kickoff at Mon Dec 21, 7:30 PM EST: the "
        "alerts with no game make a notification of their own, of use until the week's last "
        "kickoff at Mon Dec 21, 8:15 PM EST.\n"
        "1 lineup alert for week 15\n"
        "Main League, RB: Nobody starts here.\n"
        "Not sent: its push service answered HTTP 503.\n"
        "1 lineup alert before Mon 7:30 PM EST\n"
        "Main League, WR: Night Wideout is listed Out.\n"
        "Sent to 1 device.\n"
        "Not tried again before this kickoff."
    )


def test_an_alert_with_a_game_alone_lasts_until_its_rounds_first_kickoff() -> None:
    harness = Harness(THURSDAY - LEAD, SUNDAY)
    out = player("Hurt Passer", "QB", 20.0, team="KC", injury_status="Out")
    harness.lineups = [("Main League", team_lineup([("QB", out)]))]

    harness.run()

    assert [(note.title, until) for note, until in harness.sent] == [
        ("1 lineup alert before Thu 8:15 PM EST", THURSDAY),
        ("1 lineup alert before Sun 1:00 PM EST", SUNDAY),
    ]


def test_a_week_that_cannot_be_read_is_read_again_shortly() -> None:
    harness = Harness(THURSDAY - LEAD - timedelta(minutes=3), THURSDAY - LEAD)
    harness.week_failures = [SleeperError("Sleeper answered 502")]

    lines = harness.run()

    assert lines[1] == (
        "The week's games cannot be read now (Sleeper answered 502), so they are read again "
        "in 5 minutes."
    )
    assert harness.sleeps[0] == 5 * 60


def test_without_games_it_waits_and_says_so_once() -> None:
    harness = Harness(eastern(17, 12), eastern(17, 14))
    harness.week_at = lambda _: None

    assert harness.run() == [
        WATCHING,
        "There are no NFL games this week. The week is read again every 30 minutes.",
    ]
    assert harness.sleeps == [30 * 60] * 5


def test_a_week_whose_games_have_no_kickoff_time_yet_says_so() -> None:
    harness = Harness(eastern(16, 12), eastern(16, 13))
    untimed = Schedule([Game(2026, 15, "NYJ", "NE", kickoff=None)])
    harness.week_at = lambda _: WeekGames(2026, 15, untimed)

    # Not that every game has kicked off, as the digest watch says too.
    assert harness.run()[1:] == [
        "No game of week 15 has a kickoff time yet. The week is read again every 30 minutes."
    ]


def test_a_new_week_starts_afresh() -> None:
    harness = Harness(MONDAY - LEAD, eastern(24, 13))
    next_week = WeekGames(
        2026, 16, Schedule([*SCHEDULE.games, Game(2026, 16, "NYG", "SEA", kickoff=eastern(24, 13))])
    )

    this_week = WeekGames(2026, 15, SCHEDULE)
    # Sleeper starts week 16 on the Tuesday.
    harness.week_at = lambda now: this_week if now < eastern(22, 12) else next_week

    lines = harness.run()

    # Monday night's game is the week's last kickoff, so the empty slot lasts as long as the
    # round's own alerts, and goes with them.
    assert lines[1].endswith(
        "1 lineup alert before Mon 8:15 PM EST\n"
        "Main League, RB: Nobody starts here.\n"
        "Sent to 1 device."
    )
    assert (
        "Next check at Thu Dec 24, 12:00 PM EST, before the kickoff at Thu Dec 24, 1:00 PM EST."
        in lines
    )
    # Week 16's first round sends every alert as new, the empty slot sent in week 15 too,
    # and holds it until week 16's last kickoff, on Christmas Day.
    assert [(note.title, until) for note, until in harness.sent] == [
        ("1 lineup alert before Mon 8:15 PM EST", MONDAY),
        ("1 lineup alert for week 16", eastern(25, 13)),
        ("2 lineup alerts before Thu 1:00 PM EST", eastern(24, 13)),
    ]


class FlakyStore(Store):
    """A store whose reads or writes of what was sent, or reads of the devices, fail, as a
    full disk or a broken file would make them."""

    def __init__(
        self, path: Path, *, reads: int = 0, writes: int = 0, device_reads: int = 0
    ) -> None:
        super().__init__(path)
        # How many reads, and writes, of what was sent, and reads of the devices, fail in
        # turn before the rest work.
        self.reads = reads
        self.writes = writes
        self.device_reads = device_reads

    def sent_tags(self, prefix: str) -> list[str]:
        if self.reads:
            self.reads -= 1
            raise StoreError(UNUSABLE)
        return super().sent_tags(prefix)

    def save_sent(self, tag: str, now: datetime) -> None:
        if self.writes:
            self.writes -= 1
            raise StoreError(UNUSABLE)
        super().save_sent(tag, now)

    def devices(self) -> list[Subscription]:
        if self.device_reads:
            self.device_reads -= 1
            raise StoreError(UNUSABLE)
        return super().devices()


@pytest.fixture
def store(tmp_path: Path) -> Store:
    return Store(tmp_path / FILE_NAME)


def watched(start: datetime, until: datetime, store: Store | None) -> Harness:
    """A watch run from `start` until it is stopped at `until`, keeping what it sent in
    `store`, as on a server a deploy stops it."""
    harness = Harness(start, until)
    harness.store = store
    harness.run()
    return harness


THURSDAY_TAG = f"lineup-2026-15-{int(THURSDAY.timestamp())}"


def test_what_reached_a_device_is_kept_by_its_round_and_its_alerts(store: Store) -> None:
    watched(THURSDAY - LEAD, THURSDAY, store)

    kept = store.sent_tags("lineup-2026-15-")
    times = {store.sent_at(tag) for tag in kept}

    # Every alert sent, those with a game in a later round too, which that round sends only
    # if it is their own, and the round.
    assert kept == [
        f'lineup-2026-15-alert-["{LEAGUE_ID}","QB","Hurt Passer","out"]',
        f'lineup-2026-15-alert-["{LEAGUE_ID}","RB",null,"empty"]',
        f'lineup-2026-15-alert-["{LEAGUE_ID}","WR","Maybe Wideout","questionable"]',
        "lineup-2026-15-round-1797556500",
    ]
    assert times == {THURSDAY - LEAD}


def test_a_watch_started_again_sends_no_alert_twice_that_week(store: Store) -> None:
    # Stopped after Thursday's check, and started again on Friday.
    watched(THURSDAY - LEAD, THURSDAY, store)

    again = watched(eastern(18, 12), MONDAY + timedelta(hours=1), store)

    # Each later round sends its own starter alone, as a watch that kept running would: the
    # empty slot, and the starter whose game is Sunday night, were sent on Thursday.
    assert [(note.title, until) for note, until in again.sent] == [
        ("1 lineup alert before Sun 1:00 PM EST", SUNDAY),
        ("1 lineup alert before Sun 8:20 PM EST", SUNDAY_NIGHT),
    ]
    shown = "\n".join(note.body for note, _ in again.sent)
    assert "Nobody starts here." not in shown


def test_a_round_sent_then_a_restart_before_its_kickoff_is_not_sent_again(store: Store) -> None:
    watched(SUNDAY - LEAD, SUNDAY - LEAD + timedelta(minutes=10), store)

    again = watched(SUNDAY - timedelta(minutes=30), SUNDAY, store)

    assert again.lines[1:] == [
        "Next check at Sun Dec 20, 3:05 PM EST, before the kickoff at Sun Dec 20, 4:05 PM EST."
    ]
    assert again.sent == []


def test_a_watch_started_again_between_tries_sends_only_what_no_device_got(store: Store) -> None:
    # The empty RB slot reaches the phone and the alerts with a game do not. The watch is
    # stopped before the next try, and by the time it is started again the WR slot is empty
    # too.
    first = Harness(THURSDAY - LEAD, THURSDAY - LEAD + timedelta(minutes=2))
    first.store = store
    first.answers = [SENT, FAILED]
    first.run()
    restarted = THURSDAY - LEAD + timedelta(minutes=3)
    again = Harness(restarted, THURSDAY)
    again.store = store
    again.lineups = [("Main League", EMPTIER)]

    lines = again.run()

    # Checked at once, with its tries afresh. The empty RB slot is not sent again, and the
    # new alert with no game has a tag of its own, with the time of its check, so on the
    # phone it does not take the place of the first watch's.
    assert lines[1].startswith("Checked at Thu Dec 17, 7:18 PM EST")
    assert lines[1].endswith("Sent to 1 device.")
    sent = [(note.tag, note.body.splitlines()[0]) for note, _ in first.sent + again.sent]
    assert sent == [
        (
            f"{THURSDAY_TAG}-week-{int((THURSDAY - LEAD).timestamp())}",
            "Main League, RB: Nobody starts here.",
        ),
        (THURSDAY_TAG, f"Main League, QB: {RULED_OUT}"),
        (
            f"{THURSDAY_TAG}-week-{int(restarted.timestamp())}",
            "Main League, WR: Nobody starts here.",
        ),
        (THURSDAY_TAG, f"Main League, QB: {RULED_OUT}"),
    ]
    done = store.sent_at(round_tag(2026, 15, THURSDAY))
    assert done == restarted


def test_a_watch_started_again_with_a_longer_lead_checks_a_round_that_grew(
    store: Store,
) -> None:
    # Checked 30 minutes before each, the two Monday games are rounds of their own, and the
    # first is checked at 7:00 and kept.
    first = Harness(MONDAY_EARLY - timedelta(minutes=30), MONDAY_EARLY - timedelta(minutes=10))
    first.week_at = lambda _: DOUBLEHEADER
    first.store = store
    healthy = player("Night Wideout", "WR", 9.0, team="ARI")
    first.lineups = [("Main League", team_lineup([("RB", None), ("WR", healthy)]))]
    first.run(lead=timedelta(minutes=30))
    # Started again at 7:05 with an hour's lead, the later game, whose starter has since
    # been ruled out, joins the first's round.
    again = Harness(MONDAY_EARLY - timedelta(minutes=25), MONDAY_EARLY)
    again.week_at = lambda _: DOUBLEHEADER
    again.store = store
    out = player("Night Wideout", "WR", 9.0, team="ARI", injury_status="Out")
    again.lineups = [("Main League", team_lineup([("RB", None), ("WR", out)]))]

    again.run()

    # So the round is checked again, for the later game: the empty slot is not sent twice.
    assert [note.title for note, _ in first.sent + again.sent] == [
        "1 lineup alert for week 15",
        "1 lineup alert before Mon 7:30 PM EST",
    ]
    assert again.sent[0][0].body.startswith("Main League, WR: Night Wideout is listed Out.")
    kept = store.sent_tags(week_tag(2026, 15))
    assert round_tag(2026, 15, MONDAY_EARLY) in kept
    assert round_tag(2026, 15, MONDAY) in kept


def test_a_restart_in_a_new_week_sends_that_weeks_alerts(store: Store) -> None:
    watched(THURSDAY - LEAD, THURSDAY, store)
    harness = Harness(eastern(24, 11), eastern(24, 13))
    harness.store = store
    harness.week_at = lambda _: WeekGames(
        2026, 16, Schedule([*SCHEDULE.games, Game(2026, 16, "NYG", "SEA", kickoff=eastern(24, 13))])
    )

    harness.run()

    # What was sent in week 15 holds nothing back in week 16: the empty slot goes again.
    assert [(note.title, until) for note, until in harness.sent] == [
        ("1 lineup alert for week 16", eastern(25, 13)),
        ("2 lineup alerts before Thu 1:00 PM EST", eastern(24, 13)),
    ]


def test_what_reached_no_device_is_not_kept(store: Store) -> None:
    harness = Harness(THURSDAY - LEAD, THURSDAY)
    harness.store = store
    harness.answers = [Sent("Not sent: no key for notifications is set.")] * 2

    harness.run()

    # So a watch started again sends it again, as the digest watch does.
    assert not store.path.exists()
    assert len(harness.sent) == 2


def test_a_round_given_up_on_is_kept_when_its_last_try_reached_a_device(store: Store) -> None:
    # The empty slot reaches no device at any of the three tries. At the last, the round's
    # own notification goes anyway, and reaches one.
    first = Harness(SUNDAY - LEAD, SUNDAY - LEAD + timedelta(minutes=11))
    first.store = store
    first.answers = [FAILED, FAILED, FAILED, SENT]
    first.run()

    again = watched(SUNDAY - timedelta(minutes=30), SUNDAY, store)

    # So the watch started again does not check the round again and send it twice.
    checked = [line for line in first.lines if line.startswith("Checked")]
    assert checked[-1].endswith(
        "Sent to 1 device.\nNot tried again before this kickoff. The alerts with no game are "
        "tried again before the next round."
    )
    done = store.sent_at(round_tag(2026, 15, SUNDAY))
    assert done == SUNDAY - LEAD + timedelta(minutes=10)
    assert again.sent == []


UNKEPT = (
    "What was sent cannot be kept (the store at /data could not be used "
    "(OperationalError)), so the watch started again may send it again."
)


def test_what_cannot_be_kept_as_sent_is_said_and_the_watch_goes_on(tmp_path: Path) -> None:
    harness = Harness(THURSDAY - LEAD, SUNDAY)
    harness.store = FlakyStore(tmp_path / FILE_NAME, writes=99)
    harness.answers = [SENT, FAILED]

    lines = harness.run()

    checked = [line for line in lines if line.startswith("Checked")]
    assert checked[0].endswith(
        f"Not sent: its push service answered HTTP 503.\nTried again in 5 minutes. {UNKEPT}"
    )
    assert checked[1].endswith(f"Sent to 1 device. {UNKEPT}")
    # This run still knows what it sent, so the empty slot is not sent again on Sunday.
    assert [note.title for note, _ in harness.sent] == [
        "1 lineup alert for week 15",
        "2 lineup alerts before Thu 8:15 PM EST",
        "2 lineup alerts before Thu 8:15 PM EST",
        "1 lineup alert before Sun 1:00 PM EST",
    ]


def test_what_could_not_be_kept_is_kept_at_the_next_check_that_can(tmp_path: Path) -> None:
    store = FlakyStore(tmp_path / FILE_NAME, writes=1)
    harness = Harness(THURSDAY - LEAD, SUNDAY)
    harness.store = store

    lines = harness.run()

    # After two notifications, on a line of its own, as it is about both.
    assert lines[1].endswith(f"Sent to 1 device.\n{UNKEPT}")
    # Sunday's check keeps Thursday's, as they were sent, with its own.
    kept = store.sent_tags(week_tag(2026, 15))
    times = {tag: store.sent_at(tag) for tag in kept}
    assert times == {
        f'lineup-2026-15-alert-["{LEAGUE_ID}","QB","Hurt Passer","out"]': SUNDAY - LEAD,
        f'lineup-2026-15-alert-["{LEAGUE_ID}","RB",null,"empty"]': THURSDAY - LEAD,
        f'lineup-2026-15-alert-["{LEAGUE_ID}","WR","Maybe Wideout","questionable"]': (
            THURSDAY - LEAD
        ),
        round_tag(2026, 15, THURSDAY): THURSDAY - LEAD,
        round_tag(2026, 15, SUNDAY): SUNDAY - LEAD,
    }
    # So a watch started again does not send the empty slot again.
    again = watched(SUNDAY + timedelta(hours=2), SUNDAY_NIGHT, store)
    assert [note.title for note, _ in again.sent] == ["1 lineup alert before Sun 8:20 PM EST"]


def test_a_check_with_nothing_to_send_keeps_what_could_not_be_kept(tmp_path: Path) -> None:
    store = FlakyStore(tmp_path / FILE_NAME, writes=1)
    harness = Harness(THURSDAY - LEAD, SUNDAY)
    harness.store = store
    harness.lineups = [("Main League", team_lineup([("RB", None)]))]

    lines = harness.run()

    assert lines[1].endswith(f"Sent to 1 device. {UNKEPT}")
    checked = [line for line in lines if line.startswith("Checked")]
    assert checked[-1] == (
        "Checked at Sun Dec 20, 12:00 PM EST, before the kickoff at Sun Dec 20, 1:00 PM EST: "
        "nothing to send."
    )
    kept = store.sent_tags(week_tag(2026, 15))
    assert kept == [
        f'lineup-2026-15-alert-["{LEAGUE_ID}","RB",null,"empty"]',
        round_tag(2026, 15, THURSDAY),
    ]


def test_a_check_that_sent_nothing_says_what_cannot_be_kept_is_earlier_checks(
    tmp_path: Path,
) -> None:
    harness = Harness(THURSDAY - LEAD, SUNDAY)
    harness.store = FlakyStore(tmp_path / FILE_NAME, writes=99)
    harness.lineups = [("Main League", team_lineup([("RB", None)]))]

    lines = harness.run()

    # Sunday's check sends nothing, so what it cannot keep is Thursday's.
    checked = [line for line in lines if line.startswith("Checked")]
    assert checked[-1] == (
        "Checked at Sun Dec 20, 12:00 PM EST, before the kickoff at Sun Dec 20, 1:00 PM EST: "
        "nothing to send. What earlier checks sent cannot be kept (the store at /data could "
        "not be used (OperationalError)), so the watch started again may send it again."
    )


def test_a_store_that_cannot_be_read_is_read_again_shortly(tmp_path: Path) -> None:
    harness = Harness(THURSDAY - LEAD - timedelta(minutes=3), THURSDAY)
    harness.store = FlakyStore(tmp_path / FILE_NAME, reads=1)

    lines = harness.run()

    # By the check, which is sooner than 5 minutes.
    assert lines[1] == (
        "What was sent cannot be read now (the store at /data could not be used "
        "(OperationalError)), so it is read again at the check at Thu Dec 17, 7:15 PM EST."
    )
    assert harness.sleeps[0] == 3 * 60
    assert lines[2].startswith("Checked at Thu Dec 17, 7:15 PM EST")
    assert len(harness.sent) == 2


def test_a_round_due_while_the_store_cannot_be_read_is_checked_but_not_sent(
    tmp_path: Path,
) -> None:
    harness = Harness(THURSDAY - LEAD, THURSDAY)
    harness.store = FlakyStore(tmp_path / FILE_NAME, reads=2)

    lines = harness.run()

    # What was sent before cannot be known, so nothing is sent until it can, as when no
    # device can be reached.
    assert lines[1:3] == [
        (
            f"{ON_THEIR_OWN}"
            "1 lineup alert for week 15\n"
            "Main League, RB: Nobody starts here.\n"
            "Not sent: what was sent before cannot be read now (the store at /data could not be "
            "used (OperationalError)).\n"
            f"{WITH_A_GAME}"
            "Not sent, since the notification before it was not.\n"
            "Tried again in 5 minutes."
        ),
        (
            "What was sent cannot be read now (the store at /data could not be used "
            "(OperationalError)), so it is read again in 5 minutes."
        ),
    ]
    assert lines[3].startswith("Checked at Thu Dec 17, 7:20 PM EST")
    assert [note.title for note, _ in harness.sent] == [
        "1 lineup alert for week 15",
        "2 lineup alerts before Thu 8:15 PM EST",
    ]


def test_a_round_given_up_while_the_store_cannot_be_read_stays_given_up(
    tmp_path: Path,
) -> None:
    # Its three tries, at 7:15, 7:20 and 7:25, are made while the store cannot be read, so
    # none sends, and the round is given up. What the store says once it can be read, here
    # nothing, is added to that, not put in its place, so the round is not tried a fourth
    # time.
    harness = Harness(THURSDAY - LEAD, THURSDAY)
    store = FlakyStore(tmp_path / FILE_NAME, reads=6)
    harness.store = store

    lines = harness.run()

    assert store.reads == 0
    assert harness.sent == []
    assert lines[-1].startswith("Next check at Sun Dec 20, 12:00 PM EST")


def test_with_no_round_left_a_store_that_cannot_be_read_does_not_hide_the_week_s_line(
    tmp_path: Path,
) -> None:
    # Nothing the store says could change what is left to check, so the watch says that.
    harness = Harness(MONDAY_EARLY + timedelta(minutes=5), MONDAY + timedelta(minutes=30))
    harness.week_at = lambda _: DOUBLEHEADER
    harness.store = FlakyStore(tmp_path / FILE_NAME, reads=100)

    lines = harness.run()

    assert lines[1:] == [
        "No round of week 15 is left to check. The week is read again every 30 minutes.",
        "Every game of week 15 has kicked off. The week is read again every 30 minutes.",
    ]
    # It waits as for the week, not to read the store again in 5 minutes.
    assert set(harness.sleeps) == {30 * 60}


def test_without_a_store_a_watch_started_again_sends_its_alerts_again() -> None:
    watched(THURSDAY - LEAD, THURSDAY, None)

    again = watched(SUNDAY - LEAD, SUNDAY, None)

    assert [note.title for note, _ in again.sent] == [
        "1 lineup alert for week 15",
        "2 lineup alerts before Sun 1:00 PM EST",
    ]


# Friday at noon, after Thursday's check and before Sunday's.
FRIDAY = eastern(18, 12)
# The empty slot as a notification shows it, and as the line for a check says it went to a
# device that had not had it.
EMPTY_SLOT = "1 lineup alert for week 15\nMain League, RB: Nobody starts here."
FOR_ONE = (
    "alerts with no game found earlier this week, for 1 device that has not had them, such as "
    "one that turned notifications on since:"
)
# As it follows the round's own notifications.
SINCE = f"The {FOR_ONE}"


def kept_devices(store: Store, week: int = 15) -> dict[str, datetime | None]:
    """The devices kept as having had the week's alerts with no game, and when."""
    tags = [tag for tag in store.sent_tags(week_tag(2026, week)) if "-device-" in tag]
    return {tag: store.sent_at(tag) for tag in tags}


def test_a_device_turned_on_mid_week_gets_the_alerts_with_no_game_sent_before(
    store: Store,
) -> None:
    store.save_device(PHONE, THURSDAY - timedelta(days=1))
    harness = Harness(THURSDAY - LEAD, MONDAY + timedelta(hours=1))
    harness.store = store
    # The laptop turns notifications on on Friday, after Thursday's check sent the phone the
    # empty slot.
    harness.turned_on = [(FRIDAY, LAPTOP)]

    lines = harness.run()

    checked = [line for line in lines if line.startswith("Checked")]
    assert checked[1] == (
        "Checked at Sun Dec 20, 12:00 PM EST, before the kickoff at Sun Dec 20, 1:00 PM EST: "
        "1 lineup alert before Sun 1:00 PM EST\n"
        "Main League, QB: Hurt Passer is listed Out.\n"
        "Sent to 2 devices.\n"
        f"{SINCE}\n"
        f"{EMPTY_SLOT}\n"
        "Sent to 1 device."
    )
    # To the laptop alone, once, and held until the week's last kickoff, as the phone's was.
    # The phone, which had it on Thursday, gets nothing more, and the later rounds send each
    # device only their own starters.
    assert harness.went() == [
        ("1 lineup alert for week 15", MONDAY, None),
        ("2 lineup alerts before Thu 8:15 PM EST", THURSDAY, None),
        ("1 lineup alert before Sun 1:00 PM EST", SUNDAY, None),
        ("1 lineup alert for week 15", MONDAY, (LAPTOP.endpoint,)),
        ("1 lineup alert before Sun 8:20 PM EST", SUNDAY_NIGHT, None),
    ]
    caught_up = harness.sent[3][0]
    assert caught_up.body == "Main League, RB: Nobody starts here."
    # A tag for the week, so on the laptop it takes the place of none of the week's others.
    assert caught_up.tag == "lineup-2026-15-missed"
    # Each device is kept, by a digest of its endpoint, from when it had them.
    assert kept_devices(store) == {
        device_tag(2026, 15, device_name(PHONE.endpoint)): THURSDAY - LEAD,
        device_tag(2026, 15, device_name(LAPTOP.endpoint)): SUNDAY - LEAD,
    }
    assert not any("made-up" in line for line in lines)


def test_a_watch_started_again_sends_no_device_the_alerts_with_no_game_twice(
    store: Store,
) -> None:
    store.save_device(PHONE, THURSDAY - timedelta(days=1))
    watched(THURSDAY - LEAD, THURSDAY, store)
    store.save_device(LAPTOP, FRIDAY)

    # Started again on Saturday, and again on Sunday afternoon, as deploys would.
    sunday = watched(eastern(19, 12), SUNDAY, store)
    later = watched(SUNDAY + timedelta(hours=1), MONDAY + timedelta(hours=1), store)

    # The phone, kept as having had the empty slot on Thursday, gets it from neither. The
    # laptop gets it once, at Sunday's check.
    assert sunday.went() == [
        ("1 lineup alert before Sun 1:00 PM EST", SUNDAY, None),
        ("1 lineup alert for week 15", MONDAY, (LAPTOP.endpoint,)),
    ]
    assert later.went() == [("1 lineup alert before Sun 8:20 PM EST", SUNDAY_NIGHT, None)]


# The lineup on Sunday: the WR slot is filled since Thursday, and the TE slot is empty.
REFILLED = team_lineup(
    [
        ("QB", player("Hurt Passer", "QB", 20.0, team="KC", injury_status="Out")),
        ("RB", None),
        ("WR", player("Fit Wideout", "WR", 9.0, team="NYG")),
        ("TE", None),
    ]
)


def test_a_new_device_gets_only_those_still_found_and_a_new_one_goes_to_every_device(
    store: Store,
) -> None:
    store.save_device(PHONE, THURSDAY - timedelta(days=1))
    harness = Harness(THURSDAY - LEAD, SUNDAY)
    harness.store = store
    harness.turned_on = [(FRIDAY, LAPTOP)]
    # On Thursday the RB and WR slots are empty.
    harness.lineups_at = lambda now: [("Main League", EMPTIER if now < FRIDAY else REFILLED)]

    lines = harness.run()

    checked = [line for line in lines if line.startswith("Checked")]
    # The WR slot, filled since, is not sent to the laptop. The empty TE slot is new, so it
    # goes to every device, the laptop too, as its own notification.
    assert checked[1] == (
        "Checked at Sun Dec 20, 12:00 PM EST, before the kickoff at Sun Dec 20, 1:00 PM EST: the "
        "alerts with no game make a notification of their own, of use until the week's last "
        "kickoff at Mon Dec 21, 8:15 PM EST.\n"
        "1 lineup alert for week 15\n"
        "Main League, TE: Nobody starts here.\n"
        "Sent to 2 devices.\n"
        "1 lineup alert before Sun 1:00 PM EST\n"
        "Main League, QB: Hurt Passer is listed Out.\n"
        "Sent to 2 devices.\n"
        f"{SINCE}\n"
        f"{EMPTY_SLOT}\n"
        "Sent to 1 device."
    )
    sunday = SUNDAY - LEAD
    tags = [(note.tag, to) for (note, _), to in zip(harness.sent, harness.sent_to, strict=True)]
    # The two for the week have tags of their own, so on the laptop neither takes the place
    # of the other.
    assert tags[2:] == [
        (f"lineup-2026-15-{int(SUNDAY.timestamp())}-week-{int(sunday.timestamp())}", None),
        (f"lineup-2026-15-{int(SUNDAY.timestamp())}", None),
        ("lineup-2026-15-missed", (LAPTOP.endpoint,)),
    ]


def test_a_device_turned_on_between_a_rounds_tries_gets_them_at_the_next(store: Store) -> None:
    store.save_device(PHONE, THURSDAY - timedelta(days=1))
    harness = Harness(THURSDAY - LEAD, SUNDAY)
    harness.store = store
    # The empty slot reaches the phone at 7:15 and the round's own notification does not.
    # The laptop turns notifications on at 7:17, before the next try.
    harness.answers = [delivered([PHONE]), FAILED]
    harness.turned_on = [(THURSDAY - LEAD + timedelta(minutes=2), LAPTOP)]

    lines = harness.run()

    checked = [line for line in lines if line.startswith("Checked")]
    assert checked[1] == (
        "Checked at Thu Dec 17, 7:20 PM EST, before the kickoff at Thu Dec 17, 8:15 PM EST: "
        f"{WITH_A_GAME}"
        "Sent to 2 devices.\n"
        f"{SINCE}\n"
        f"{EMPTY_SLOT}\n"
        "Sent to 1 device."
    )
    # Sunday's check sends neither device the empty slot again.
    assert harness.went()[3:] == [
        ("1 lineup alert for week 15", MONDAY, (LAPTOP.endpoint,)),
        ("1 lineup alert before Sun 1:00 PM EST", SUNDAY, None),
    ]


def test_after_the_weeks_last_check_a_new_device_waits_for_the_next_week(
    store: Store,
) -> None:
    store.save_device(PHONE, THURSDAY - timedelta(days=1))
    harness = Harness(MONDAY - LEAD, eastern(24, 13))
    harness.store = store
    this_week = WeekGames(2026, 15, SCHEDULE)
    next_week = WeekGames(
        2026, 16, Schedule([*SCHEDULE.games, Game(2026, 16, "NYG", "SEA", kickoff=eastern(24, 13))])
    )
    harness.week_at = lambda now: this_week if now < eastern(22, 12) else next_week
    # The laptop turns notifications on half an hour after the week's last check, so that
    # week has no check left to send it the empty slot.
    harness.turned_on = [(MONDAY - LEAD + timedelta(minutes=30), LAPTOP)]

    lines = harness.run()

    # In week 16 it is a device like the phone: the week's first check sends both of them
    # every alert, and nothing goes to the laptop alone.
    assert harness.went() == [
        ("1 lineup alert before Mon 8:15 PM EST", MONDAY, None),
        ("1 lineup alert for week 16", eastern(25, 13), None),
        ("2 lineup alerts before Thu 1:00 PM EST", eastern(24, 13), None),
    ]
    firsts = [line for line in lines if line.startswith("Checked at Thu Dec 24")]
    assert len(firsts) == 1
    assert firsts[0].count("Sent to 2 devices.") == 2
    assert list(kept_devices(store, week=16)) == [
        device_tag(2026, 16, name)
        for name in sorted(device_name(device.endpoint) for device in (PHONE, LAPTOP))
    ]


def test_while_the_store_cannot_be_read_a_new_device_gets_nothing_either(
    tmp_path: Path,
) -> None:
    path = tmp_path / FILE_NAME
    Store(path).save_device(PHONE, THURSDAY - timedelta(days=1))
    watched(THURSDAY - LEAD, THURSDAY, Store(path))
    Store(path).save_device(LAPTOP, FRIDAY)
    # Started again at Sunday's check, while the store cannot be read.
    harness = Harness(SUNDAY - LEAD, SUNDAY)
    harness.store = FlakyStore(path, reads=1)

    lines = harness.run()

    # Nothing goes at 12:00, since what was sent, and who had it, cannot be known.
    assert lines[1].startswith("Checked at Sun Dec 20, 12:00 PM EST")
    assert "Not sent: what was sent before cannot be read now" in lines[1]
    assert "has not had them" not in lines[1]
    # At 12:05 it can be read: the laptop alone gets the empty slot.
    assert harness.went() == [
        ("1 lineup alert before Sun 1:00 PM EST", SUNDAY, None),
        ("1 lineup alert for week 15", MONDAY, (LAPTOP.endpoint,)),
    ]


def test_a_device_that_could_not_be_kept_is_kept_at_the_next_check_that_can(
    tmp_path: Path,
) -> None:
    path = tmp_path / FILE_NAME
    Store(path).save_device(PHONE, THURSDAY - timedelta(days=1))
    watched(THURSDAY - LEAD, THURSDAY, Store(path))
    Store(path).save_device(LAPTOP, FRIDAY)
    store = FlakyStore(path, writes=1)
    harness = Harness(eastern(19, 12), SUNDAY + timedelta(hours=3))
    harness.store = store

    lines = harness.run()

    checked = [line for line in lines if line.startswith("Checked")]
    # After two notifications, on a line of its own.
    assert checked[0].endswith(f"{SINCE}\n{EMPTY_SLOT}\nSent to 1 device.\n{UNKEPT}")
    # The late games' check, with nothing to send, keeps it, as it was sent.
    assert checked[1] == (
        "Checked at Sun Dec 20, 3:05 PM EST, before the kickoff at Sun Dec 20, 4:05 PM EST: "
        "nothing to send."
    )
    assert kept_devices(store)[device_tag(2026, 15, device_name(LAPTOP.endpoint))] == (
        SUNDAY - LEAD
    )
    # This run did not send it twice, nor does a watch started again.
    again = watched(SUNDAY + timedelta(hours=4), MONDAY + timedelta(hours=1), store)
    assert [to for to in harness.sent_to + again.sent_to if to is not None] == [(LAPTOP.endpoint,)]


def test_while_the_devices_cannot_be_read_a_new_device_waits_for_the_next_check(
    tmp_path: Path,
) -> None:
    path = tmp_path / FILE_NAME
    Store(path).save_device(PHONE, THURSDAY - timedelta(days=1))
    watched(THURSDAY - LEAD, THURSDAY, Store(path))
    Store(path).save_device(LAPTOP, FRIDAY)
    harness = Harness(eastern(19, 12), SUNDAY + timedelta(hours=3))
    harness.store = FlakyStore(path, device_reads=1)
    # The round's own notification goes; then the devices cannot be read.
    harness.answers = [SENT]

    lines = harness.run()

    checked = [line for line in lines if line.startswith("Checked")]
    assert checked == [
        (
            "Checked at Sun Dec 20, 12:00 PM EST, before the kickoff at Sun Dec 20, 1:00 PM EST: "
            "1 lineup alert before Sun 1:00 PM EST\n"
            "Main League, QB: Hurt Passer is listed Out.\n"
            "Sent to 1 device. The devices cannot be read now (the store at /data could not be "
            "used (OperationalError)), so a device that has not had the alerts with no game "
            "found earlier this week gets them at the next check."
        ),
        # The round's own notification went, so the round is not tried again for it.
        (
            "Checked at Sun Dec 20, 3:05 PM EST, before the kickoff at Sun Dec 20, 4:05 PM EST: "
            f"the {FOR_ONE}\n"
            f"{EMPTY_SLOT}\n"
            "Sent to 1 device."
        ),
    ]


def test_two_devices_turned_on_since_get_them_together_and_one_that_failed_later(
    store: Store,
) -> None:
    store.save_device(PHONE, THURSDAY - timedelta(days=1))
    watched(THURSDAY - LEAD, THURSDAY, store)
    store.save_device(LAPTOP, FRIDAY)
    store.save_device(TABLET, FRIDAY + timedelta(hours=1))
    harness = Harness(eastern(19, 12), SUNDAY + timedelta(hours=3))
    harness.store = store
    # The tablet's push service cannot take it on Sunday at noon.
    harness.answers = [
        delivered([PHONE, LAPTOP, TABLET]),
        Sent(
            "Sent to 1 of 2 devices. Not sent to 1: its push service answered HTTP 503.",
            reached=1,
            endpoints=(LAPTOP.endpoint,),
            failed=1,
        ),
    ]

    lines = harness.run()

    checked = [line for line in lines if line.startswith("Checked")]
    assert checked[0].endswith(
        "Sent to 3 devices.\n"
        "The alerts with no game found earlier this week, for 2 devices that have not had them, "
        "such as ones that turned notifications on since:\n"
        f"{EMPTY_SLOT}\n"
        "Sent to 1 of 2 devices. Not sent to 1: its push service answered HTTP 503. A device "
        "whose push service could not take them gets them at the next check."
    )
    # Not kept as having had them, the tablet gets them at the next check, alone.
    assert checked[1].endswith(f": the {FOR_ONE}\n{EMPTY_SLOT}\nSent to 1 device.")
    assert [to for to in harness.sent_to if to is not None] == [
        (LAPTOP.endpoint, TABLET.endpoint),
        (TABLET.endpoint,),
    ]


# What the line says after a catch-up that a device's push service could not take.
NEXT_CHECK = "A device whose push service could not take them gets them at the next check."
# Thursday's two notifications, which reach the phone, then Sunday's of the TE slot, new,
# and of the round's starter, which reach both devices.
TO_BOTH: list[Sent | Exception] = [
    delivered([PHONE]),
    delivered([PHONE]),
    delivered([PHONE, LAPTOP]),
    delivered([PHONE, LAPTOP]),
]
# The laptop's push service cannot take the new TE slot, while the phone's can.
TE_MISSED_THE_LAPTOP = Sent(
    "Sent to 1 of 2 devices. Not sent to 1: its push service answered HTTP 503.",
    reached=1,
    endpoints=(PHONE.endpoint,),
    failed=1,
)


@pytest.mark.parametrize(
    ("answers", "device_reads", "at_noon"),
    [
        pytest.param(
            [*TO_BOTH, FAILED],
            0,
            f"{SINCE}\n{EMPTY_SLOT}\nNot sent: its push service answered HTTP 503. {NEXT_CHECK}",
            id="its push service could not take the earlier ones",
        ),
        pytest.param(
            TO_BOTH,
            1,
            "Sent to 2 devices.\nThe devices cannot be read now (the store at /data could not "
            "be used (OperationalError)), so a device that has not had the alerts with no game "
            "found earlier this week gets them at the next check.",
            id="the devices could not be read for the earlier ones",
        ),
        pytest.param(
            [
                delivered([PHONE]),
                delivered([PHONE]),
                TE_MISSED_THE_LAPTOP,
                delivered([PHONE, LAPTOP]),
                delivered([LAPTOP]),
            ],
            0,
            f"{SINCE}\n{EMPTY_SLOT}\nSent to 1 device.",
            id="its push service could not take the new one",
        ),
    ],
)
def test_a_new_device_that_had_only_some_of_them_gets_them_all_at_the_next_check(
    tmp_path: Path, answers: list[Sent | Exception], device_reads: int, at_noon: str
) -> None:
    path = tmp_path / FILE_NAME
    Store(path).save_device(PHONE, THURSDAY - timedelta(days=1))
    harness = Harness(THURSDAY - LEAD, SUNDAY + timedelta(hours=3))
    harness.store = FlakyStore(path, device_reads=device_reads)
    harness.turned_on = [(FRIDAY, LAPTOP)]
    # The RB and WR slots are empty on Thursday, and the RB and TE slots from Friday, so
    # Sunday's check finds the TE slot new, which goes to both devices, and the RB slot
    # earlier, which the laptop has not had.
    harness.lineups_at = lambda now: [("Main League", EMPTIER if now < FRIDAY else REFILLED)]
    harness.answers = list(answers)

    lines = harness.run()

    checked = [line for line in lines if line.startswith("Checked")]
    assert checked[1].endswith(at_noon)
    # Not kept as having had them all at noon, the laptop gets both at the next check, to it
    # alone, though it may have had one of them, and is kept from then.
    assert checked[2] == (
        "Checked at Sun Dec 20, 3:05 PM EST, before the kickoff at Sun Dec 20, 4:05 PM EST: "
        f"the {FOR_ONE}\n"
        "2 lineup alerts for week 15\n"
        "Main League, RB: Nobody starts here.\n"
        "Main League, TE: Nobody starts here.\n"
        "Sent to 1 device."
    )
    caught_up = [note for (note, _), to in zip(harness.sent, harness.sent_to, strict=True) if to]
    assert caught_up[-1].tag == "lineup-2026-15-missed"
    assert kept_devices(harness.store)[device_tag(2026, 15, device_name(LAPTOP.endpoint))] == (
        EARLY_LATE - LEAD
    )


@pytest.mark.parametrize(
    "new_at_noon",
    [
        pytest.param(FAILED, id="no push service could take the new one"),
        pytest.param(StoreError(UNUSABLE), id="the devices could not be read for the new one"),
    ],
)
def test_a_new_device_is_not_kept_while_the_new_one_waits_for_the_next_try(
    store: Store, new_at_noon: Sent | Exception
) -> None:
    store.save_device(PHONE, THURSDAY - timedelta(days=1))
    harness = Harness(THURSDAY - LEAD, SUNDAY + timedelta(hours=3))
    harness.store = store
    harness.turned_on = [(FRIDAY, LAPTOP)]
    harness.lineups_at = lambda now: [("Main League", EMPTIER if now < FRIDAY else REFILLED)]
    # At noon the new TE slot reaches no device, so the round's own notification waits too,
    # while the catch-up of the RB slot reaches the laptop. At 12:05 the TE slot reaches the
    # phone alone.
    harness.answers = [
        delivered([PHONE]),
        delivered([PHONE]),
        new_at_noon,
        delivered([LAPTOP]),
        TE_MISSED_THE_LAPTOP,
        delivered([PHONE, LAPTOP]),
    ]

    lines = harness.run()

    checked = [line for line in lines if line.startswith("Checked")]
    assert checked[1].endswith(
        f"Not sent, since the notification before it was not.\n{SINCE}\n{EMPTY_SLOT}\n"
        "Sent to 1 device.\nTried again in 5 minutes."
    )
    # Kept at noon, the laptop would never have had the TE slot. It is sent the RB slot again
    # at 12:05, and both at the late games' check, under the same tag, and is kept from then.
    assert checked[3] == (
        "Checked at Sun Dec 20, 3:05 PM EST, before the kickoff at Sun Dec 20, 4:05 PM EST: "
        f"the {FOR_ONE}\n"
        "2 lineup alerts for week 15\n"
        "Main League, RB: Nobody starts here.\n"
        "Main League, TE: Nobody starts here.\n"
        "Sent to 1 device."
    )
    assert [to for to in harness.sent_to if to is not None] == [(LAPTOP.endpoint,)] * 3
    assert kept_devices(store)[device_tag(2026, 15, device_name(LAPTOP.endpoint))] == (
        EARLY_LATE - LEAD
    )


def test_a_device_whose_push_service_could_not_take_them_at_first_gets_them_next(
    store: Store,
) -> None:
    store.save_device(PHONE, THURSDAY - timedelta(days=1))
    store.save_device(LAPTOP, THURSDAY - timedelta(days=1))
    harness = Harness(THURSDAY - LEAD, SUNDAY + timedelta(hours=3))
    harness.store = store
    # At Thursday's check the laptop's push service cannot take the empty slot.
    harness.answers = [
        Sent(
            "Sent to 1 of 2 devices. Not sent to 1: its push service answered HTTP 503.",
            reached=1,
            endpoints=(PHONE.endpoint,),
            failed=1,
        )
    ]

    harness.run()

    # Sunday's check sends it to the laptop alone, and the late games' check nothing more.
    assert harness.went()[2:] == [
        ("1 lineup alert before Sun 1:00 PM EST", SUNDAY, None),
        ("1 lineup alert for week 15", MONDAY, (LAPTOP.endpoint,)),
    ]
    assert kept_devices(store) == {
        device_tag(2026, 15, device_name(PHONE.endpoint)): THURSDAY - LEAD,
        device_tag(2026, 15, device_name(LAPTOP.endpoint)): SUNDAY - LEAD,
    }


def test_alerts_with_no_game_that_reached_no_device_are_kept_once_a_new_one_gets_them(
    store: Store,
) -> None:
    harness = Harness(THURSDAY - LEAD, SUNDAY)
    harness.store = store
    # No device has notifications on at Thursday's check, and the phone turns them on on
    # Friday.
    harness.answers = [Sent(NO_DEVICES), Sent(NO_DEVICES)]
    harness.turned_on = [(FRIDAY, PHONE)]

    harness.run()

    assert harness.went()[2:] == [
        ("1 lineup alert before Sun 1:00 PM EST", SUNDAY, None),
        ("1 lineup alert for week 15", MONDAY, (PHONE.endpoint,)),
    ]
    # The empty slot is kept from when the phone got it, so a watch started again, as a
    # deploy would, sends it to no device again.
    empty = alert_tag(2026, 15, (LEAGUE_ID, "RB", None, Problem.EMPTY))
    assert store.sent_at(empty) == SUNDAY - LEAD
    again = watched(SUNDAY + timedelta(minutes=5), MONDAY + timedelta(hours=1), store)
    shown = "\n".join(note.body for note, _ in again.sent)
    assert "Nobody starts here." not in shown
    # The starter whose game is Sunday night reached no device on Thursday either, so it is
    # not kept and goes before the next round, as what no device has got does after a
    # restart.
    assert again.went() == [
        ("1 lineup alert before Sun 4:05 PM EST", EARLY_LATE, None),
        ("1 lineup alert before Sun 8:20 PM EST", SUNDAY_NIGHT, None),
    ]


# The empty RB slot, as the watch keeps it.
EMPTY_RB = (LEAGUE_ID, "RB", None, Problem.EMPTY)


def test_an_alert_that_reached_no_device_is_kept_from_when_a_catch_up_first_got_it(
    store: Store,
) -> None:
    harness = Harness(THURSDAY - LEAD, SUNDAY_NIGHT)
    harness.store = store
    # No device has notifications on at Thursday's check. The phone turns them on on Friday,
    # the laptop after Sunday's 1 PM kickoff and the tablet after the late games'.
    harness.answers = [Sent(NO_DEVICES), Sent(NO_DEVICES), delivered([PHONE]), FAILED]
    harness.turned_on = [
        (FRIDAY, PHONE),
        (SUNDAY + timedelta(minutes=30), LAPTOP),
        (EARLY_LATE + timedelta(hours=1), TABLET),
    ]

    harness.run()

    # The phone's catch-up fails at noon, so the empty slot has reached no device yet. At the
    # late games' check it reaches the phone and the laptop, and is kept from then, not
    # again when the tablet gets it.
    assert [to for to in harness.sent_to if to is not None] == [
        (PHONE.endpoint,),
        (PHONE.endpoint, LAPTOP.endpoint),
        (TABLET.endpoint,),
    ]
    assert store.sent_at(alert_tag(2026, 15, EMPTY_RB)) == EARLY_LATE - LEAD


class DevicesUnkept(Store):
    """A store that keeps alerts and rounds but cannot keep a device, as one that fails
    after the first of what a check keeps would."""

    def save_sent(self, tag: str, now: datetime) -> None:
        if "-device-" in tag:
            raise StoreError(UNUSABLE)
        super().save_sent(tag, now)


def test_a_store_that_cannot_keep_the_device_keeps_the_alert_it_got_first(
    tmp_path: Path,
) -> None:
    path = tmp_path / FILE_NAME
    harness = Harness(THURSDAY - LEAD, SUNDAY)
    harness.store = DevicesUnkept(path)
    # No device has notifications on at Thursday's check, and the phone turns them on on
    # Friday.
    harness.answers = [Sent(NO_DEVICES), Sent(NO_DEVICES)]
    harness.turned_on = [(FRIDAY, PHONE)]

    lines = harness.run()

    checked = [line for line in lines if line.startswith("Checked")]
    assert checked[1].endswith(f"{SINCE}\n{EMPTY_SLOT}\nSent to 1 device.\n{UNKEPT}")
    # The empty slot was kept as it reached the phone at noon, the phone was not. So the
    # watch started again sends it to the phone alone, as a device that has not had it, not
    # to every device as new. The starter whose game is Sunday night, which no device got
    # on Thursday, goes to every device, as what reached no device does after a restart.
    again = watched(SUNDAY, MONDAY + timedelta(hours=1), Store(path))
    assert again.went() == [
        ("1 lineup alert before Sun 4:05 PM EST", EARLY_LATE, None),
        ("1 lineup alert for week 15", MONDAY, (PHONE.endpoint,)),
        ("1 lineup alert before Sun 8:20 PM EST", SUNDAY_NIGHT, None),
    ]


def test_a_new_week_forgets_the_alerts_that_reached_no_device(store: Store) -> None:
    harness = Harness(MONDAY - LEAD, eastern(25, 13))
    harness.store = store
    next_week = WeekGames(
        2026, 16, Schedule([*SCHEDULE.games, Game(2026, 16, "NYG", "SEA", kickoff=eastern(24, 13))])
    )
    this_week = WeekGames(2026, 15, SCHEDULE)
    harness.week_at = lambda now: this_week if now < eastern(22, 12) else next_week
    # Week 15's empty slot reaches no device. In week 16 it reaches the phone at the first
    # check, and the laptop, turned on after it, at the second.
    harness.answers = [Sent(NO_DEVICES)]
    harness.turned_on = [(eastern(23, 12), PHONE), (eastern(24, 14), LAPTOP)]

    harness.run()

    assert harness.went()[-1] == ("1 lineup alert for week 16", eastern(25, 13), (LAPTOP.endpoint,))
    # Kept from when it first reached a device in week 16, not again at the catch-up, as an
    # alert that reached no device that week would be.
    assert store.sent_at(alert_tag(2026, 16, EMPTY_RB)) == eastern(24, 12)


def test_a_catch_up_that_failed_at_the_weeks_last_check_says_none_is_left(store: Store) -> None:
    store.save_device(PHONE, THURSDAY - timedelta(days=1))
    watched(THURSDAY - LEAD, THURSDAY, store)
    # The laptop turns notifications on after Sunday night's check.
    store.save_device(LAPTOP, SUNDAY_NIGHT)
    harness = Harness(MONDAY - timedelta(hours=2), MONDAY + timedelta(hours=1))
    harness.store = store
    harness.answers = [FAILED]

    lines = harness.run()

    checked = [line for line in lines if line.startswith("Checked")]
    assert checked == [
        "Checked at Mon Dec 21, 7:15 PM EST, before the kickoff at Mon Dec 21, 8:15 PM EST: "
        f"the {FOR_ONE}\n"
        f"{EMPTY_SLOT}\n"
        "Not sent: its push service answered HTTP 503. A device whose push service could not "
        "take them does not get them, since no check is left this week."
    ]


def test_while_the_devices_cannot_be_read_the_line_says_why_once(tmp_path: Path) -> None:
    path = tmp_path / FILE_NAME
    Store(path).save_device(PHONE, THURSDAY - timedelta(days=1))
    watched(THURSDAY - LEAD, THURSDAY, Store(path))
    Store(path).save_device(LAPTOP, FRIDAY)
    harness = Harness(eastern(19, 12), SUNDAY)
    # At noon, neither the round's notification nor the catch-up can read the devices.
    harness.store = FlakyStore(path, device_reads=2)

    lines = harness.run()

    checked = [line for line in lines if line.startswith("Checked")]
    assert checked[0] == (
        "Checked at Sun Dec 20, 12:00 PM EST, before the kickoff at Sun Dec 20, 1:00 PM EST: "
        "1 lineup alert before Sun 1:00 PM EST\n"
        "Main League, QB: Hurt Passer is listed Out.\n"
        "Not sent: the devices cannot be read (the store at /data could not be used "
        "(OperationalError)). Tried again in 5 minutes. A device that has not had the alerts "
        "with no game found earlier this week gets them at the next check."
    )
    # At 12:05 both go.
    assert checked[1].endswith(f"Sent to 2 devices.\n{SINCE}\n{EMPTY_SLOT}\nSent to 1 device.")


def test_without_a_store_no_device_is_sent_them_alone() -> None:
    # As with no key, when the command passes the watch no store: the devices cannot be
    # read, and nothing can be kept.
    harness = Harness(THURSDAY - LEAD, SUNDAY)

    harness.run()

    assert harness.sent_to == [None] * 3


def test_a_tag_that_reads_as_nothing_kept_is_left_out() -> None:
    prefix = week_tag(2026, 15)
    key = (LEAGUE_ID, "RB", None, Problem.EMPTY)
    phone = device_name(PHONE.endpoint)
    kept = [round_tag(2026, 15, THURSDAY), alert_tag(2026, 15, key), device_tag(2026, 15, phone)]
    odd = [
        f"{prefix}round-soon",
        f"{prefix}round-{10**20}",
        f"{prefix}alert-not json",
        f'{prefix}alert-["{LEAGUE_ID}","RB"]',
        f'{prefix}alert-["{LEAGUE_ID}","RB",null,"late"]',
        f"{prefix}alert-7",
        f"{prefix}digest",
        f"{prefix}device-{phone[:15]}",
        f"{prefix}device-{phone.upper()}",
        f"{prefix}device-{PHONE.endpoint}",
    ]

    done, sent, had = read_kept([*kept, *odd], prefix)

    assert kept == [
        "lineup-2026-15-round-1797556500",
        f'lineup-2026-15-alert-["{LEAGUE_ID}","RB",null,"empty"]',
        f"lineup-2026-15-device-{phone}",
    ]
    assert done == {THURSDAY}
    assert sent == {key}
    assert had == {phone}


def test_a_device_is_kept_by_a_short_digest_of_its_endpoint() -> None:
    phone = device_name(PHONE.endpoint)
    names = {device_name(device.endpoint) for device in (PHONE, LAPTOP, TABLET)}

    # The first 16 hex digits of the endpoint's SHA-256, which names no push service and
    # cannot be sent to.
    assert phone == "ff0667e48e48de87"
    assert len(names) == 3
    assert all(len(name) == 16 for name in names)


def test_a_notification_lasts_until_its_kickoff() -> None:
    assert expires(SUNDAY, SUNDAY - LEAD) == LEAD
    assert expires(SUNDAY, SUNDAY + LEAD) == timedelta(0)
