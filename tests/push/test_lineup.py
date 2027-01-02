"""Which lineup alerts go before which round of kickoffs, and how a phone shows them. Every
league, team and player here is made up."""

from collections.abc import Sequence
from dataclasses import replace
from datetime import datetime, timedelta

import pytest

from sportstools.lineup.alerts import (
    AlertReport,
    GameWeek,
    Problem,
    TeamAlerts,
    brief,
    find_alerts,
)
from sportstools.projections.models import Game, Schedule
from sportstools.projections.outlook import PlayerOutlook
from sportstools.promos.models import PENNSYLVANIA
from sportstools.push.lineup import (
    ALERTS_PAGE,
    Due,
    Slate,
    catch_up,
    day_and_time,
    due,
    earlier,
    missed_tag,
    notification,
    notifications,
    resent,
    slates,
    still_found,
)
from sportstools.push.notify import Notification
from sportstools.sleeper.lineup import LeagueLineup, TeamLineup
from tests.lineup.builders import player, team_lineup
from tests.lineup.test_alerts import league

LEAD = timedelta(minutes=60)


def eastern(day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 12, day, hour, minute, tzinfo=PENNSYLVANIA)


THURSDAY = eastern(17, 20, 15)
SUNDAY = eastern(20, 13)
EARLY_LATE = eastern(20, 16, 5)
LATE = eastern(20, 16, 25)
SUNDAY_NIGHT = eastern(20, 20, 20)
MONDAY = eastern(21, 20, 15)

SCHEDULE = Schedule(
    [
        Game(2026, 15, "LAC", "LV", kickoff=THURSDAY),
        Game(2026, 15, "KC", "DAL", kickoff=SUNDAY),
        Game(2026, 15, "BUF", "MIA", kickoff=EARLY_LATE),
        Game(2026, 15, "GB", "DET", kickoff=LATE),
        Game(2026, 15, "NYG", "PHI", kickoff=SUNDAY_NIGHT),
        Game(2026, 15, "ARI", "SF", kickoff=MONDAY),
        # A game whose time is not set yet is in no round.
        Game(2026, 15, "NYJ", "NE", kickoff=None),
        Game(2026, 16, "KC", "LV", kickoff=eastern(25, 13)),
    ]
)


def test_kickoffs_close_together_are_one_round() -> None:
    assert slates(SCHEDULE, 2026, 15, LEAD) == [
        Slate((THURSDAY,)),
        Slate((SUNDAY,)),
        Slate((EARLY_LATE, LATE)),
        Slate((SUNDAY_NIGHT,)),
        Slate((MONDAY,)),
    ]


def test_a_shorter_lead_splits_them() -> None:
    rounds = slates(SCHEDULE, 2026, 15, timedelta(minutes=20))

    assert Slate((EARLY_LATE,)) in rounds
    assert Slate((LATE,)) in rounds


def test_a_week_without_games_has_no_rounds() -> None:
    assert slates(SCHEDULE, 2026, 17, LEAD) == []


def test_a_round_holds_its_kickoffs_and_no_others() -> None:
    late = Slate((EARLY_LATE, LATE))

    assert late.first == EARLY_LATE
    assert late.last == LATE
    assert late.holds(EARLY_LATE)
    assert late.holds(LATE)
    assert not late.holds(SUNDAY)
    assert not late.holds(SUNDAY_NIGHT)


# A team with a starter ruled out on Sunday at 1:00, one questionable on Sunday night, and
# an empty slot.
FIRST = team_lineup(
    [
        ("QB", player("Hurt Passer", "QB", 20.0, team="KC", injury_status="Out")),
        ("RB", None),
        ("WR", player("Maybe Wideout", "WR", 9.0, team="NYG", injury_status="Questionable")),
    ],
    bench=[player("Spare Back", "RB", 6.0, team="DAL")],
)
# A team in another league with a starter on a bye this week.
SECOND = team_lineup([("TE", player("Rest End", "TE", 8.0, team="SEA"))], team_name="Second Squad")


def report(now: datetime, *lineups: tuple[str, TeamLineup]) -> AlertReport:
    week = GameWeek(SCHEDULE, 2026, 15, now)
    teams = [
        TeamAlerts(
            LeagueLineup(
                league().model_copy(update={"name": name, "league_id": f"{index}" * 18}), lineup
            ),
            find_alerts(lineup, week),
        )
        for index, (name, lineup) in enumerate(lineups, start=1)
    ]
    return AlertReport(week, teams, None)


def described(items: Sequence[Due]) -> list[tuple[str, str, Problem]]:
    return [(item.team.entry.league.name, item.alert.slot, item.alert.problem) for item in items]


def test_before_the_first_round_every_alert_is_new() -> None:
    found = report(THURSDAY - LEAD, ("Main League", FIRST), ("Dynasty League", SECOND))

    assert described(due(found, Slate((THURSDAY,)), sent=set())) == [
        ("Main League", "QB", Problem.OUT),
        ("Main League", "RB", Problem.EMPTY),
        ("Main League", "WR", Problem.QUESTIONABLE),
        ("Dynasty League", "TE", Problem.BYE),
    ]


def test_an_alert_sent_before_comes_again_only_before_its_own_game() -> None:
    found = report(SUNDAY - LEAD, ("Main League", FIRST), ("Dynasty League", SECOND))
    sent = {item.key for item in due(found, Slate((THURSDAY,)), sent=set())}

    assert described(due(found, Slate((SUNDAY,)), sent)) == [("Main League", "QB", Problem.OUT)]
    assert described(due(found, Slate((EARLY_LATE, LATE)), sent)) == []
    assert described(due(found, Slate((SUNDAY_NIGHT,)), sent)) == [
        ("Main League", "WR", Problem.QUESTIONABLE)
    ]


def test_a_player_whose_status_changes_is_a_new_alert() -> None:
    found = report(THURSDAY - LEAD, ("Main League", FIRST))
    sent = {item.key for item in due(found, Slate((THURSDAY,)), sent=set())}
    worse = team_lineup(
        [
            ("QB", player("Hurt Passer", "QB", 20.0, team="KC", injury_status="Out")),
            ("RB", None),
            ("WR", player("Maybe Wideout", "WR", 9.0, team="NYG", injury_status="Doubtful")),
        ]
    )

    later = report(EARLY_LATE - LEAD, ("Main League", worse))

    assert described(due(later, Slate((EARLY_LATE, LATE)), sent)) == [
        ("Main League", "WR", Problem.OUT)
    ]


def test_the_notification_names_each_league_and_slot() -> None:
    found = report(THURSDAY - LEAD, ("Main League", FIRST), ("Dynasty League", SECOND))
    slate = Slate((SUNDAY,))

    note = notification(found, slate, due(found, slate, sent=set()), SUNDAY)

    assert note.title == "4 lineup alerts before Sun 1:00 PM EST"
    assert note.body == (
        "Main League, QB: Hurt Passer is listed Out.\n"
        "Main League, RB: Nobody starts here.\n"
        "Main League, WR: Maybe Wideout is listed Questionable. His game kicks off Sun 8:20 PM "
        "EST.\n"
        "Dynasty League, TE: Rest End is on a bye."
    )
    assert note.url == ALERTS_PAGE == "/#/alerts"
    assert note.tag == f"lineup-2026-15-{int(SUNDAY.timestamp())}"


def test_a_league_that_may_have_no_game_says_so_once_after_the_alerts() -> None:
    found = report(THURSDAY - LEAD, ("Main League", FIRST), ("Dynasty League", SECOND))
    main, dynasty = found.teams
    unread = replace(found, teams=[replace(main, game_unread=True), dynasty])
    slate = Slate((THURSDAY,))
    alerts = due(unread, slate, sent=set())
    said = "Main League: Sleeper did not say if you have a game."

    first = notification(unread, slate, alerts, THURSDAY)
    assert first.body.splitlines()[3:] == ["Dynasty League, TE: Rest End is on a bye.", said]
    # The title counts the alerts alone.
    assert first.title.startswith("4 lineup alerts ")

    missed = [item for item in alerts if item.kickoff is None]
    assert catch_up(unread, missed, MONDAY).notification.body == (
        f"Main League, RB: Nobody starts here.\nDynasty League, TE: Rest End is on a bye.\n{said}"
    )
    # Nothing is said of a league with no alert in the notification.
    other = notification(unread, slate, alerts[-1:], THURSDAY)
    assert other.body == "Dynasty League, TE: Rest End is on a bye."


def test_one_alert_is_one_alert() -> None:
    found = report(SUNDAY - LEAD, ("Main League", FIRST))
    slate = Slate((SUNDAY,))

    alerts = due(found, slate, {("x", "y", None, Problem.EMPTY)})[:1]

    note = notification(found, slate, alerts, SUNDAY)

    assert note.title == "1 lineup alert before Sun 1:00 PM EST"
    assert note.body == "Main League, QB: Hurt Passer is listed Out."


@pytest.mark.parametrize(
    ("starter", "until"),
    [
        # No kickoff of its own: sent once a week, so of use until the week's last kickoff.
        (None, MONDAY),
        (player("Rest End", "TE", 8.0, team="SEA"), MONDAY),
        (player("Cut Wideout", "WR", 8.0, team=None), MONDAY),
        (player("Ghost", None, None, team=None), MONDAY),
        # A game in the round, or in a later one, before which the alert is sent again.
        (player("Hurt", "RB", 8.0, team="LAC", injury_status="Out"), THURSDAY),
        (player("Maybe", "RB", 8.0, team="KC", injury_status="Questionable"), THURSDAY),
    ],
)
def test_an_alert_lasts_until_the_weeks_last_kickoff_or_its_rounds_first(
    starter: PlayerOutlook | None, until: datetime
) -> None:
    found = report(THURSDAY - LEAD, ("Main League", team_lineup([("FLEX", starter)])))
    alerts = due(found, Slate((THURSDAY,)), sent=set())

    lasting = [item.lasts_until(Slate((THURSDAY,)), MONDAY) for item in alerts]

    assert lasting == [until]


def test_a_round_with_both_kinds_sends_those_with_no_game_first_on_their_own() -> None:
    found = report(THURSDAY - LEAD, ("Main League", FIRST), ("Dynasty League", SECOND))
    slate = Slate((THURSDAY,))

    batches = notifications(found, slate, MONDAY, due(found, slate, sent=set()))

    assert [batch.until for batch in batches] == [MONDAY, THURSDAY]
    week, game = batches[0], batches[1]
    assert described(week.alerts) == [
        ("Main League", "RB", Problem.EMPTY),
        ("Dynasty League", "TE", Problem.BYE),
    ]
    assert week.notification.title == "2 lineup alerts for week 15"
    assert week.notification.body == (
        "Main League, RB: Nobody starts here.\nDynasty League, TE: Rest End is on a bye."
    )
    # A tag of its own, so that on a phone neither takes the other's place, with the time of
    # the check.
    checked = int((THURSDAY - LEAD).timestamp())
    assert week.notification.tag == f"lineup-2026-15-{int(THURSDAY.timestamp())}-week-{checked}"
    assert described(game.alerts) == [
        ("Main League", "QB", Problem.OUT),
        ("Main League", "WR", Problem.QUESTIONABLE),
    ]
    assert game.notification.title == "2 lineup alerts before Thu 8:15 PM EST"
    assert game.notification.body == (
        "Main League, QB: Hurt Passer is listed Out. His game kicks off Sun 1:00 PM EST.\n"
        "Main League, WR: Maybe Wideout is listed Questionable. His game kicks off Sun 8:20 PM "
        "EST."
    )
    assert game.notification.tag == f"lineup-2026-15-{int(THURSDAY.timestamp())}"


def test_a_later_check_of_the_round_tags_those_with_no_game_for_that_check() -> None:
    later = THURSDAY - LEAD + timedelta(minutes=5)
    found = report(later, ("Main League", FIRST))
    slate = Slate((THURSDAY,))

    batches = notifications(found, slate, MONDAY, due(found, slate, sent=set()))

    # Its alerts with no game are not those of an earlier check's, by this watch or one
    # started again, which on a phone it would take the place of. Those with a game are all
    # due at every check of the round, so it replaces those.
    round_tag = f"lineup-2026-15-{int(THURSDAY.timestamp())}"
    tags = [batch.notification.tag for batch in batches]
    assert tags == [f"{round_tag}-week-{int(later.timestamp())}", round_tag]


def test_one_kind_alone_is_one_notification() -> None:
    found = report(THURSDAY - LEAD, ("Dynasty League", SECOND))
    slate = Slate((THURSDAY,))

    batches = notifications(found, slate, MONDAY, due(found, slate, sent=set()))

    assert len(batches) == 1
    assert batches[0].until == MONDAY
    assert batches[0].notification.title == "1 lineup alert for week 15"

    games = report(SUNDAY - LEAD, ("Main League", FIRST))
    sent = {item.key for item in due(games, Slate((THURSDAY,)), sent=set())}
    sunday = notifications(games, Slate((SUNDAY,)), MONDAY, due(games, Slate((SUNDAY,)), sent))

    assert [(batch.until, batch.notification.title) for batch in sunday] == [
        (SUNDAY, "1 lineup alert before Sun 1:00 PM EST")
    ]


def test_in_a_round_that_starts_at_the_weeks_last_kickoff_both_kinds_go_together() -> None:
    night = team_lineup(
        [("RB", None), ("WR", player("Night Wideout", "WR", 9.0, team="ARI", injury_status="Out"))]
    )
    found = report(MONDAY - LEAD, ("Main League", night))
    slate = Slate((MONDAY,))

    batches = notifications(found, slate, MONDAY, due(found, slate, sent=set()))

    # Both kinds last until the same kickoff, so one notification holds them all.
    assert len(batches) == 1
    assert batches[0].until == MONDAY
    assert batches[0].notification.title == "2 lineup alerts before Mon 8:15 PM EST"
    assert batches[0].notification.body == (
        "Main League, RB: Nobody starts here.\nMain League, WR: Night Wideout is listed Out."
    )
    assert batches[0].notification.tag == f"lineup-2026-15-{int(MONDAY.timestamp())}"


def test_a_last_round_of_kickoffs_close_together_holds_the_ones_with_no_game_to_its_last() -> None:
    # As if the late games were the week's last: the empty slot lasts until the 4:25 game,
    # and the alert with a game only until the round's first, at 4:05.
    found = report(EARLY_LATE - LEAD, ("Main League", FIRST))
    slate = Slate((EARLY_LATE, LATE))

    batches = notifications(found, slate, slate.last, due(found, slate, sent=set()))

    assert [(batch.until, batch.notification.title) for batch in batches] == [
        (LATE, "1 lineup alert for week 15"),
        (EARLY_LATE, "1 lineup alert before Sun 4:05 PM EST"),
    ]


def test_a_device_that_has_not_had_them_gets_the_alerts_with_no_game_still_found() -> None:
    thursday = report(THURSDAY - LEAD, ("Main League", FIRST), ("Dynasty League", SECOND))
    sent = {item.key for item in due(thursday, Slate((THURSDAY,)), sent=set())}
    # By Sunday the empty RB slot is filled, and the FLEX slot is empty.
    filled = team_lineup(
        [
            ("QB", player("Hurt Passer", "QB", 20.0, team="KC", injury_status="Out")),
            ("RB", player("Spare Back", "RB", 6.0, team="DAL")),
            ("FLEX", None),
        ]
    )
    sunday = report(SUNDAY - LEAD, ("Main League", filled), ("Dynasty League", SECOND))

    missed = earlier(sunday, sent)

    # The bye, sent on Thursday and still found. Not the RB slot, filled since, nor the FLEX
    # slot, which is new and goes to every device, nor the starter, who has a game.
    assert described(missed) == [("Dynasty League", "TE", Problem.BYE)]
    batch = catch_up(sunday, missed, MONDAY)
    assert batch.until == MONDAY
    assert batch.alerts == tuple(missed)
    assert batch.notification == Notification(
        "1 lineup alert for week 15",
        "Dynasty League, TE: Rest End is on a bye.",
        ALERTS_PAGE,
        "lineup-2026-15-missed",
    )


def test_in_the_weeks_last_round_those_sent_before_are_still_titled_for_the_week() -> None:
    monday = report(MONDAY - LEAD, ("Main League", team_lineup([("RB", None), ("WR", None)])))
    sent = {item.key for item in due(monday, Slate((THURSDAY,)), sent=set())}

    batch = catch_up(monday, earlier(monday, sent), MONDAY)

    # Not as the round's own, whose tag on a phone it would take the place of.
    assert batch.notification.title == "2 lineup alerts for week 15"
    assert batch.notification.body == (
        "Main League, RB: Nobody starts here.\nMain League, WR: Nobody starts here."
    )
    assert batch.notification.tag == "lineup-2026-15-missed"


def test_the_alerts_still_found_are_those_not_fixed_since_in_the_order_given() -> None:
    thursday = report(THURSDAY - LEAD, ("Main League", FIRST))
    keys = [item.key for item in due(thursday, Slate((THURSDAY,)), sent=set())]
    # By Sunday the RB slot is filled.
    filled = team_lineup(
        [
            ("QB", player("Hurt Passer", "QB", 20.0, team="KC", injury_status="Out")),
            ("RB", player("Spare Back", "RB", 6.0, team="DAL")),
            ("WR", player("Maybe Wideout", "WR", 9.0, team="NYG", injury_status="Questionable")),
        ]
    )
    sunday = report(SUNDAY - LEAD, ("Main League", filled))

    found = still_found(sunday, list(reversed(keys)))

    assert described(found) == [
        ("Main League", "WR", Problem.QUESTIONABLE),
        ("Main League", "QB", Problem.OUT),
    ]


def test_a_notification_sent_again_keeps_its_tag_and_its_time() -> None:
    thursday = report(THURSDAY - LEAD, ("Main League", FIRST))
    slate = Slate((THURSDAY,))
    week, game = notifications(thursday, slate, MONDAY, due(thursday, slate, sent=set()))
    later = report(THURSDAY - LEAD + timedelta(minutes=5), ("Main League", FIRST))

    # Built at a later try, the alerts with no game keep the first check's tag, not this
    # one's, and those with a game theirs.
    again = resent(later, slate, week.alerts, week.until, week.notification.tag)
    assert again == week
    assert resent(later, slate, game.alerts, game.until, game.notification.tag) == game

    # Sent at a later round's check, of a round of its own, it is still titled as it was.
    sunday = report(SUNDAY - LEAD, ("Main League", FIRST))
    alerts = still_found(sunday, [item.key for item in week.alerts])
    copy = resent(sunday, slate, alerts, MONDAY, week.notification.tag)
    assert copy.notification == week.notification
    assert copy.until == MONDAY


def test_a_catch_up_sent_again_is_built_as_the_catch_up() -> None:
    monday = report(MONDAY - LEAD, ("Main League", FIRST))
    missed = earlier(monday, {item.key for item in due(monday, Slate((THURSDAY,)), sent=set())})
    tag = missed_tag(2026, 15)

    # Even in the week's last round, which a round's own would be titled for.
    again = resent(monday, Slate((MONDAY,)), missed, MONDAY, tag)

    assert tag == "lineup-2026-15-missed"
    assert again == catch_up(monday, missed, MONDAY)


@pytest.mark.parametrize(
    ("starter", "said"),
    [
        (None, "Nobody starts here."),
        (player("Rest End", "TE", 8.0, team="SEA"), "Rest End is on a bye."),
        (player("Cut Wideout", "WR", 8.0, team=None), "Cut Wideout has no NFL team."),
        (player("Ghost", None, None, team=None), "Sleeper's player list has no player Ghost."),
        (player("Hurt", "RB", 8.0, injury_status="IR"), "Hurt is listed IR."),
        (player("Maybe", "RB", 8.0, injury_status="Questionable"), "Maybe is listed Questionable."),
    ],
)
def test_each_alert_in_a_few_words(starter: PlayerOutlook | None, said: str) -> None:
    lineup = team_lineup([("FLEX", starter)])

    (alert,) = find_alerts(lineup, GameWeek(SCHEDULE, 2026, 15, THURSDAY - LEAD))

    assert brief(alert) == said


def test_a_kickoff_is_its_day_and_time() -> None:
    assert day_and_time(SUNDAY, PENNSYLVANIA) == "Sun 1:00 PM EST"
    assert day_and_time(eastern(21, 0, 30), PENNSYLVANIA) == "Mon 12:30 AM EST"
    assert day_and_time(eastern(21, 12, 5), PENNSYLVANIA) == "Mon 12:05 PM EST"
