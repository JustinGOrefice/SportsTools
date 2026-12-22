"""Which lineup alerts go before which round of kickoffs, and how a phone shows them. Every
league, team and player here is made up."""

from collections.abc import Sequence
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
    day_and_time,
    due,
    notification,
    slates,
)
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

    note = notification(found, slate, due(found, slate, sent=set()))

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


def test_one_alert_is_one_alert() -> None:
    found = report(SUNDAY - LEAD, ("Main League", FIRST))
    slate = Slate((SUNDAY,))

    note = notification(found, slate, due(found, slate, {("x", "y", None, Problem.EMPTY)})[:1])

    assert note.title == "1 lineup alert before Sun 1:00 PM EST"
    assert note.body == "Main League, QB: Hurt Passer is listed Out."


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
