"""The alerts watch, with a clock the tests move on in place of sleeping, and stand-ins for
Sleeper, nflverse and the devices. Every league, team and player here is made up."""

from collections.abc import Callable
from datetime import datetime, timedelta

import pytest

from sportstools.lineup.alerts import AlertReport, GameWeek, TeamAlerts, find_alerts
from sportstools.projections.models import Game, Schedule
from sportstools.projections.nflverse import NflverseError
from sportstools.push.notify import Notification, Sent
from sportstools.push.watch import AlertWatch, WeekGames, expires
from sportstools.sleeper import SleeperError
from sportstools.sleeper.lineup import LeagueLineup, TeamLineup
from sportstools.store import StoreError
from tests.lineup.builders import player, team_lineup
from tests.lineup.test_alerts import league
from tests.push.test_lineup import (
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
SENT = Sent("Sent to 1 device.")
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

    def clock(self) -> datetime:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        moment = self.now + timedelta(seconds=seconds)
        if moment > self.until:
            raise KeyboardInterrupt
        self.now = moment

    def read_week(self) -> WeekGames | None:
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

    def send(self, notification: Notification, kickoff: datetime) -> Sent:
        self.sent.append((notification, kickoff))
        answer = self.answers.pop(0) if self.answers else SENT
        if isinstance(answer, Exception):
            raise answer
        return answer

    def say(self, line: str) -> None:
        self.lines.append(line)
        self.said_at.append(self.now)

    def run(self, lead: timedelta = LEAD) -> list[str]:
        watch = AlertWatch(
            self.read_week,
            self.check,
            self.send,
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
        "Every round of week 15 has been checked. The week is read again every 30 minutes.",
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
    harness.answers = [SENT, Sent("Not sent: its push service answered HTTP 503.", again=True)]
    emptier = team_lineup(
        [
            ("QB", player("Hurt Passer", "QB", 20.0, team="KC", injury_status="Out")),
            ("RB", None),
            ("WR", None),
        ]
    )
    harness.lineups_at = lambda now: [("Main League", FIRST if now == THURSDAY - LEAD else emptier)]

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
    # The second try's alert with no game has a tag of its own, so on the phone it does not
    # take the place of the first's, whose empty RB slot is not sent again.
    round_tag = f"lineup-2026-15-{int(THURSDAY.timestamp())}"
    assert [(note.tag, note.body.splitlines()[0]) for note, _ in harness.sent] == [
        (f"{round_tag}-week", "Main League, RB: Nobody starts here."),
        (round_tag, f"Main League, QB: {RULED_OUT}"),
        (f"{round_tag}-week-2", "Main League, WR: Nobody starts here."),
        (round_tag, f"Main League, QB: {RULED_OUT}"),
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
    assert [(at, line) for at, line in said if line.startswith("Every")] == [
        (
            MONDAY_EARLY - timedelta(minutes=3),
            "Every round of week 15 has been checked. The week is read again every 30 minutes.",
        ),
        (
            MONDAY + timedelta(minutes=12),
            "Every game of week 15 has kicked off. The week is read again every 30 minutes.",
        ),
    ]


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


def test_a_notification_lasts_until_its_kickoff() -> None:
    assert expires(SUNDAY, SUNDAY - LEAD) == LEAD
    assert expires(SUNDAY, SUNDAY + LEAD) == timedelta(0)
