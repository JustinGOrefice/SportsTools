"""The weekly digest, from made-up reports. Every league, team and player here is made up."""

from collections.abc import Sequence
from dataclasses import replace

from sportstools.lineup.advice import Advice, Change
from sportstools.lineup.alerts import (
    BEST_BALL,
    LOCKED,
    NO_GAME,
    Alert,
    AlertReport,
    GameWeek,
    Problem,
    TeamAlerts,
    season_over,
)
from sportstools.lineup.best_ball import BestBallSurvival
from sportstools.lineup.freshness import TEAM_WARNING, DataAge
from sportstools.lineup.matchup import MatchupOutlook, Side
from sportstools.lineup.matchup_report import NO_OPPONENT, MatchupReport, TeamMatchup
from sportstools.lineup.playoffs_report import (
    NOT_IN,
    OUT,
    YOU_LAST,
    LastTeam,
    PlayoffsReport,
    TeamPlayoffs,
)
from sportstools.lineup.race import Score
from sportstools.lineup.report import Report, TeamAdvice
from sportstools.lineup.survival import Survival, SurvivalOutlook
from sportstools.projections.models import Game, Schedule
from sportstools.push.digest import (
    LEAGUES_PAGE,
    changes_line,
    digest,
    kickoffs,
    league_line,
    tag,
    title_line,
)
from sportstools.push.notify import Notification
from sportstools.sleeper.lineup import LeagueLineup
from tests.lineup.builders import player, recommend
from tests.lineup.test_alerts import named
from tests.lineup.test_matchup_report import MINE, RIVAL, entry
from tests.lineup.test_playoffs_report import outlook
from tests.push.test_lineup import (
    EARLY_LATE,
    LATE,
    MONDAY,
    SCHEDULE,
    SUNDAY,
    SUNDAY_NIGHT,
    THURSDAY,
    eastern,
)

NOW = eastern(17, 17, 15)

# Start the quick receiver in place of the slow one: one change, for 6.0 more points.
CHANGED = recommend(
    [("QB", player("Passer", "QB", 20.0)), ("WR", player("Slow", "WR", 8.0))],
    [player("Quick", "WR", 14.0)],
)
SET = recommend([("QB", player("Passer", "QB", 20.0)), ("WR", player("Quick", "WR", 14.0))])
EMPTY = recommend([("QB", None)])

BETTER = Side(MINE.team_name, (MINE.entries[0], entry("WR", "Better", 15.0, 4.0)))
CHANCES = MatchupOutlook(
    MINE,
    RIVAL,
    0.6382,
    (Change("WR", BETTER.entries[1].player, MINE.entries[1].player, 3.0),),
    BETTER,
    0.8,
)


def flagged(count: int) -> tuple[Alert, ...]:
    return tuple(
        Alert(f"BN{number}", None, Problem.EMPTY, "Nobody starts here.", ())
        for number in range(count)
    )


def reports(  # noqa: PLR0913 - each part of the digest is named
    teams: Sequence[tuple[LeagueLineup, Advice | None] | TeamAdvice],
    matchups: Sequence[TeamMatchup] = (),
    titles: Sequence[TeamPlayoffs] = (),
    alerts: Sequence[TeamAlerts] = (),
    data_age: DataAge | None = None,
    *,
    season_notes: Sequence[str] = (),
) -> Notification | None:
    """The digest of week 15 from the start/sit calls, chances and alerts given."""
    calls = [team if isinstance(team, TeamAdvice) else TeamAdvice(*team) for team in teams]
    return digest(
        Report(2026, 15, NOW, calls, data_age=data_age, season_notes=season_notes),
        MatchupReport(2026, 15, NOW, matchups),
        PlayoffsReport(2026, 15, NOW, titles),
        AlertReport(GameWeek(SCHEDULE, 2026, 15, NOW), alerts, None),
    )


def league(name: str) -> LeagueLineup:
    """A made-up league. The digest reads its name and id, and the advice given with it."""
    return LeagueLineup(named(name).model_copy(update={"league_id": name}), None)


def test_each_league_gets_a_line_from_the_reports_own_words() -> None:
    main, second, none = league("Main League"), league("Second League"), league("Nobody's")

    found = reports(
        [(main, CHANGED), (none, None), (second, SET)],
        matchups=[TeamMatchup(second, skipped=NO_OPPONENT), TeamMatchup(main, CHANCES)],
        titles=[TeamPlayoffs(main, outlook()), TeamPlayoffs(second, outlook(6, m1={"w": 3}))],
        alerts=[TeamAlerts(main, flagged(1)), TeamAlerts(second, flagged(2))],
    )

    assert found == Notification(
        "Week 15: 1 change to make, 3 lineup alerts",
        "Main League: 1 change to make (+6.0 points). Chance to win: 64% with your lineup as "
        "set, 80% with the start/sit changes. Chance to win the title: 7%. Chance to reach the "
        "final: 19%. 1 lineup alert.\n"
        # A chance the reports leave out is left out here, and the app says why.
        f"Second League: No changes to make. {OUT} 2 lineup alerts.",
        LEAGUES_PAGE,
        "digest-2026-15",
    )
    assert LEAGUES_PAGE == "/#/"


def test_a_league_without_your_team_is_left_out_and_with_none_there_is_no_digest() -> None:
    assert reports([(league("Nobody's"), None)]) is None


def test_a_lineup_that_decides_nothing_gets_the_alerts_reason_in_place_of_its_changes() -> None:
    main, bye, best = league("Main League"), league("Bye League"), league("Best League")

    found = reports(
        [(main, CHANGED), (bye, CHANGED), (best, CHANGED)],
        matchups=[TeamMatchup(bye, skipped=NO_OPPONENT)],
        titles=[TeamPlayoffs(bye, outlook())],
        alerts=[
            TeamAlerts(main, flagged(1)),
            TeamAlerts(bye, skipped=NO_GAME),
            TeamAlerts(best, skipped=BEST_BALL),
        ],
    )

    assert found == Notification(
        # Start/sit finds a change in each, but only the lineup that decides something counts.
        "Week 15: 1 change to make, 1 lineup alert",
        "Main League: 1 change to make (+6.0 points). 1 lineup alert.\n"
        # A team on a bye still has its chance at the title to tell.
        f"Bye League: {NO_GAME} Chance to win the title: 7%. Chance to reach the final: 19%.\n"
        f"Best League: {BEST_BALL}",
        LEAGUES_PAGE,
        "digest-2026-15",
    )


def test_start_sit_s_reason_for_a_team_without_calls_takes_the_place_of_its_changes() -> None:
    main, bye, over = league("Main League"), league("Bye League"), league("Over League")
    ended = season_over(14)

    # Start/sit gives the alerts' reason, and no calls, for a lineup that decides nothing.
    found = reports(
        [
            (main, CHANGED),
            TeamAdvice(bye, None, skipped=NO_GAME),
            TeamAdvice(over, None, skipped=ended),
        ],
        titles=[TeamPlayoffs(bye, outlook())],
        alerts=[
            TeamAlerts(main, flagged(1)),
            TeamAlerts(bye, skipped=NO_GAME),
            TeamAlerts(over, skipped=ended),
        ],
    )
    idle = reports(
        [TeamAdvice(bye, None, skipped=NO_GAME), TeamAdvice(over, None, skipped=ended)],
        alerts=[TeamAlerts(bye, skipped=NO_GAME), TeamAlerts(over, skipped=ended)],
    )

    assert found == Notification(
        "Week 15: 1 change to make, 1 lineup alert",
        "Main League: 1 change to make (+6.0 points). 1 lineup alert.\n"
        f"Bye League: {NO_GAME} Chance to win the title: 7%. Chance to reach the final: 19%.\n"
        "Over League: This league's season is over: its playoffs ended in week 14.",
        LEAGUES_PAGE,
        "digest-2026-15",
    )
    assert idle is None


def test_with_no_lineup_that_decides_anything_there_is_no_digest() -> None:
    over, best = league("Over League"), league("Best League")

    # As in week 18, once every league's playoffs are over.
    found = reports(
        [(over, CHANGED), (best, SET)],
        titles=[TeamPlayoffs(over, outlook())],
        alerts=[TeamAlerts(over, skipped=NO_GAME), TeamAlerts(best, skipped=BEST_BALL)],
    )

    assert found is None


def test_a_lineup_the_alerts_skip_for_another_reason_keeps_its_changes() -> None:
    main = league("Main League")

    found = reports([(main, CHANGED)], alerts=[TeamAlerts(main, skipped=LOCKED)])

    assert found is not None
    assert found.title == "Week 15: 1 change to make"
    assert found.body == "Main League: 1 change to make (+6.0 points)."


def test_with_statuses_that_may_be_out_of_date_the_digest_starts_with_the_warning() -> None:
    main = league("Main League")
    warning = f"WARNING: {TEAM_WARNING}"

    # When the player list was fetched is not known.
    unknown = reports([(main, SET)], data_age=DataAge(NOW, statuses_as_of=None))
    # Start/sit's calls say their statuses are out of date.
    flagged_calls = reports([(main, replace(SET, stale_statuses=True))])
    # The player list was fetched within the limit.
    current = reports([(main, SET)], data_age=DataAge(NOW, statuses_as_of=NOW))

    assert unknown is not None
    assert unknown.body == f"{warning}\nMain League: No changes to make."
    assert flagged_calls is not None
    assert flagged_calls.body == unknown.body
    assert current is not None
    assert current.body == "Main League: No changes to make."


def test_what_the_projections_rest_on_comes_before_the_leagues() -> None:
    main, notes = league("Main League"), ["The projections rest on last season's games."]

    current = reports([(main, SET)], season_notes=notes)
    unknown = reports([(main, SET)], data_age=DataAge(NOW, statuses_as_of=None), season_notes=notes)

    assert current is not None
    assert current.body == f"{notes[0]}\nMain League: No changes to make."
    assert unknown is not None
    assert unknown.body == f"WARNING: {TEAM_WARNING}\n{current.body}"


def test_the_title_counts_every_league_s_changes_and_alerts() -> None:
    assert title_line(16, 0, 0) == "Week 16: no changes to make"
    assert title_line(16, 0, 1) == "Week 16: no changes to make, 1 lineup alert"
    assert title_line(16, 3, 0) == "Week 16: 3 changes to make"


def test_the_changes_are_counted_as_start_sit_s_summary_counts_them() -> None:
    assert changes_line(CHANGED) == "1 change to make (+6.0 points)."
    assert changes_line(SET) == "No changes to make."
    assert changes_line(EMPTY) == "This team has no players."


def test_a_league_line_leaves_out_the_parts_with_nothing_to_say() -> None:
    main = league("Main League")

    alone = league_line(changes_line(SET), "Main League", None, None, 0)
    without = league_line(
        changes_line(SET), "Main League", TeamMatchup(main), TeamPlayoffs(main, skipped=NOT_IN), 0
    )

    assert alone == "Main League: No changes to make."
    assert without == "Main League: No changes to make."


def test_a_league_that_cuts_a_team_each_week_gives_the_chance_to_survive() -> None:
    main = league("Main League")
    survival = SurvivalOutlook(MINE, 1, {2: RIVAL}, 0.6382)

    line = league_line(
        changes_line(SET), "Main League", TeamMatchup(main, survival=survival), None, 0
    )

    assert line == (
        "Main League: No changes to make. Chance to survive this week's cut: 64% with your lineup "
        "as set."
    )


def test_a_league_that_cuts_a_team_each_week_gives_the_chance_to_be_the_last_team_left() -> None:
    main = league("Main League")
    survival = Survival((16, 17), {1: 0.6, 2: 0.4, 3: 0.99}, {}, {1: 0.31, 2: 0.08, 3: 0.61})
    last = LastTeam(1, {1: "Mine", 2: "Rival", 3: "Third"}, {}, 16, 1, survival)

    def line(found: LastTeam) -> str:
        title = TeamPlayoffs(main, last_team=found)
        return league_line(changes_line(SET), "Main League", None, title, 0)

    assert line(last) == "Main League: No changes to make. Chance to be the last team left: 31%."
    # Left out once your team is cut, or where the last two would play after week 17, when the
    # chance to survive the week's cut is the matchup's.
    assert line(replace(last, mine=4)) == "Main League: No changes to make."
    assert line(replace(last, survival=replace(survival, last=None))) == (
        "Main League: No changes to make."
    )
    won = LastTeam(1, {1: "Mine"}, {}, 16, 1)
    assert line(won) == f"Main League: No changes to make. {YOU_LAST}"


def test_a_best_ball_league_that_cuts_a_team_each_week_gives_its_chances_after_its_reason() -> None:
    main, best = league("Main League"), league("Best League")
    drawn = BestBallSurvival({1: 0.1, 2: 0.9}, {1: Score(40.0, 6.0), 2: Score(31.0, 5.5)})
    survival = SurvivalOutlook(MINE, 1, {2: RIVAL}, 0.9, lowest=drawn.lowest, best_ball=drawn)
    odds = Survival((15,), {1: 0.9, 2: 0.1}, {1: {15: 1.0}, 2: {15: 1.0}}, {1: 0.9, 2: 0.1})
    last = LastTeam(1, {1: "Mine", 2: "Rival"}, {}, 15, 1, odds, best_ball=True)

    found = reports(
        [(main, CHANGED), (best, CHANGED)],
        matchups=[TeamMatchup(best, survival=survival)],
        titles=[TeamPlayoffs(best, last_team=last)],
        alerts=[TeamAlerts(main), TeamAlerts(best, skipped=BEST_BALL)],
    )

    assert found is not None
    # Its lineup decides nothing, since Sleeper sets it, but its chances are still told.
    assert found.body.splitlines()[1] == (
        f"Best League: {BEST_BALL} Chance to survive this week's cut: 90%, with each team "
        "scoring its best lineup of the week. Chance to be the last team left: 90%."
    )


def test_a_week_s_tag_and_its_kickoffs_in_order() -> None:
    assert tag(2026, 16) == "digest-2026-16"
    # A game without a kickoff time is left out.
    assert kickoffs(SCHEDULE, 2026, 15) == [
        THURSDAY,
        SUNDAY,
        EARLY_LATE,
        LATE,
        SUNDAY_NIGHT,
        MONDAY,
    ]
    assert kickoffs(SCHEDULE, 2026, 18) == []
    # A time two games share is there once.
    christmas = eastern(25, 13)
    shared = Schedule([Game(2026, 16, "NYG", "SEA", kickoff=christmas), *SCHEDULE.games])
    assert kickoffs(shared, 2026, 16) == [christmas]
