"""The weekly digest, whole and as the notification sent, from made-up reports. Every league,
team and player here is made up."""

import re
from collections.abc import Callable, Sequence
from dataclasses import replace
from functools import partial

import pytest

from sportstools.lineup.advice import Advice, Change
from sportstools.lineup.alerts import (
    BEST_BALL,
    LOCKED,
    NO_GAME,
    Alert,
    Problem,
    TeamAlerts,
    season_over,
)
from sportstools.lineup.best_ball import BestBallSurvival
from sportstools.lineup.freshness import TEAM_WARNING, DataAge
from sportstools.lineup.guillotine import CUT
from sportstools.lineup.matchup import BestBall, Counted, MatchupOutlook, OtherWeek, Side
from sportstools.lineup.matchup_report import NO_OPPONENT, TeamMatchup
from sportstools.lineup.playoffs_report import BEST_BALL as NO_TITLE_IN_BEST_BALL
from sportstools.lineup.playoffs_report import (
    NO_BRACKET,
    NOT_IN,
    OUT,
    RESEEDS,
    YOU_LAST,
    LastTeam,
    PlayoffOutlook,
    TeamPlayoffs,
)
from sportstools.lineup.race import Score, SeededTitle
from sportstools.lineup.report import Report, TeamAdvice
from sportstools.lineup.survival import Survival, SurvivalOutlook
from sportstools.projections.models import Game, Schedule
from sportstools.projections.outlook import no_statistics_note
from sportstools.push.digest import (
    NAME_LENGTH,
    UNREAD,
    Digest,
    changes_line,
    digest,
    kickoffs,
    league_text,
    short_names,
    tag,
    title_line,
    worked_out,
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
) -> Digest | None:
    """The digest of week 15 from the start/sit calls, chances and alerts given."""
    calls = [team if isinstance(team, TeamAdvice) else TeamAdvice(*team) for team in teams]
    return digest(
        Report(2026, 15, NOW, calls, data_age=data_age, season_notes=season_notes),
        matchups,
        titles,
        alerts,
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

    assert found is not None
    assert (found.title, found.body) == (
        "Week 15: 1 change to make, 3 lineup alerts",
        "Main League: 1 change to make (+6.0 points). Chance to win: 64% with your lineup as "
        "set, 80% with the start/sit changes. Chance to win the title: 7%. Chance to reach the "
        "final: 19%. 1 lineup alert.\n"
        # A chance the reports leave out is left out here, and the app says why.
        f"Second League: No changes to make. {OUT} 2 lineup alerts.",
    )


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

    assert found is not None
    assert (found.title, found.body) == (
        # Start/sit finds a change in each, but only the lineup that decides something counts.
        "Week 15: 1 change to make, 1 lineup alert",
        "Main League: 1 change to make (+6.0 points). 1 lineup alert.\n"
        # A team on a bye still has its chance at the title to tell.
        f"Bye League: {NO_GAME} Chance to win the title: 7%. Chance to reach the final: 19%.\n"
        f"Best League: {BEST_BALL}",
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

    assert found is not None
    assert (found.title, found.body) == (
        "Week 15: 1 change to make, 1 lineup alert",
        "Main League: 1 change to make (+6.0 points). 1 lineup alert.\n"
        f"Bye League: {NO_GAME} Chance to win the title: 7%. Chance to reach the final: 19%.\n"
        "Over League: This league's season is over: its playoffs ended in week 14.",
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


def test_a_league_s_part_leaves_out_what_has_nothing_to_say() -> None:
    main = league("Main League")

    alone = league_text(changes_line(SET), None, None, 0)
    without = league_text(
        changes_line(SET), TeamMatchup(main), TeamPlayoffs(main, skipped=NOT_IN), 0
    )

    assert alone == "No changes to make."
    assert without == "No changes to make."


def test_a_league_that_cuts_a_team_each_week_gives_the_chance_to_survive() -> None:
    main = league("Main League")
    survival = SurvivalOutlook(MINE, 1, {2: RIVAL}, 0.6382)

    line = league_text(changes_line(SET), TeamMatchup(main, survival=survival), None, 0)

    assert line == (
        "No changes to make. Chance to survive this week's cut: 64% with your lineup as set."
    )


def test_a_league_that_cuts_a_team_each_week_gives_the_chance_to_be_the_last_team_left() -> None:
    main = league("Main League")
    survival = Survival((16, 17), {1: 0.6, 2: 0.4, 3: 0.99}, {}, {1: 0.31, 2: 0.08, 3: 0.61})
    last = LastTeam(1, {1: "Mine", 2: "Rival", 3: "Third"}, {}, 16, 1, survival)

    def line(found: LastTeam) -> str:
        title = TeamPlayoffs(main, last_team=found)
        return league_text(changes_line(SET), None, title, 0)

    assert line(last) == "No changes to make. Chance to be the last team left: 31%."
    # Left out once your team is cut, or where the last two would play after week 17, when the
    # chance to survive the week's cut is the matchup's.
    assert line(replace(last, mine=4)) == "No changes to make."
    assert line(replace(last, survival=replace(survival, last=None))) == "No changes to make."
    won = LastTeam(1, {1: "Mine"}, {}, 16, 1)
    assert line(won) == f"No changes to make. {YOU_LAST}"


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


LEAGUE = league("Redraft")
AS_SET = MatchupOutlook(MINE, RIVAL, 0.6382)
# The round's other week, with each team as the start/sit engine would set it.
NEXT_WEEK = OtherWeek((15, 16), 16, Counted.ADVISED, MINE, RIVAL)
DRAWN = BestBallSurvival({1: 0.1, 2: 0.9}, {1: Score(40.0, 6.0), 2: Score(31.0, 5.5)})
SURVIVES = SurvivalOutlook(
    MINE, 1, {2: RIVAL}, 0.6382, CHANCES.changes, CHANCES.recommended, CHANCES.recommended_chance
)
ODDS = Survival((15, 16), {1: 0.6, 2: 0.4, 3: 0.99}, {}, {1: 0.31, 2: 0.08, 3: 0.61})
LAST = LastTeam(1, {1: "Mine", 2: "Rival", 3: "Third"}, {}, 15, 1, ODDS)
FINALIST = outlook(1, m1={"w": 3, "l": 6}, m3={"t2": 3, "w": 1, "l": 3}, m6={"t1": 1})
KNOCKED_OUT = outlook(6, m1={"w": 3, "l": 6})
FINISHED = outlook(
    4,
    m1={"w": 3, "l": 6},
    m2={"w": 4, "l": 5},
    m3={"t2": 3, "w": 1, "l": 3},
    m4={"t2": 4, "w": 4, "l": 2},
    m6={"t1": 1, "t2": 4, "w": 4, "l": 1},
)


# A team in no match of a re-seeding bracket whose teams on a bye Sleeper has yet to name.
MAY_HAVE_BYE = PlayoffOutlook(
    7, FINALIST.names, outlook().odds, 15, 15, follows_reseeding=False, may_have_bye=True
)


def before_the_playoffs(title: float) -> PlayoffOutlook:
    """The made-up league a week before its playoffs, over the seedings to come."""
    return replace(outlook(week=14), seeded=SeededTitle({3: 0.2}, {3: title}))


def both(
    calls: Advice | str | None,
    matchup: MatchupOutlook | SurvivalOutlook | str | None = None,
    title: PlayoffOutlook | LastTeam | str | None = None,
    alerts: int | str = 0,
) -> tuple[str, str | None]:
    """What the whole digest and the notification say of one league, each without its name,
    None when the notification leaves it out. `calls` is start/sit's or why it has none,
    `matchup` and `title` the chances or why there is none, and `alerts` how many the lineup has
    or why it was not checked. Another league stands beside it, so there is a digest."""
    advice, skipped = (None, calls) if isinstance(calls, str) else (calls, None)
    chance = TeamMatchup(LEAGUE, skipped=matchup if isinstance(matchup, str) else NO_OPPONENT)
    if isinstance(matchup, SurvivalOutlook):
        chance = TeamMatchup(LEAGUE, survival=matchup)
    elif isinstance(matchup, MatchupOutlook):
        chance = TeamMatchup(LEAGUE, matchup)
    playoffs = TeamPlayoffs(LEAGUE, skipped=title if isinstance(title, str) else NO_BRACKET)
    if isinstance(title, LastTeam):
        playoffs = TeamPlayoffs(LEAGUE, last_team=title)
    elif isinstance(title, PlayoffOutlook):
        playoffs = TeamPlayoffs(LEAGUE, title)
    checked = TeamAlerts(LEAGUE, flagged(0 if isinstance(alerts, str) else alerts))
    if isinstance(alerts, str):
        checked = TeamAlerts(LEAGUE, skipped=alerts)
    found = reports(
        [(league("Beside"), SET), TeamAdvice(LEAGUE, advice, skipped=skipped)],
        matchups=[chance],
        titles=[playoffs],
        alerts=[checked],
    )
    assert found is not None
    beside, *lines = found.notification().body.split("\n")
    assert beside == "Beside: no changes"
    mine = "\n".join(lines)
    return found.leagues[1].text, mine.removeprefix("Redraft: ") if lines else None


PERCENT = re.compile(r"[<>]?\d+%")


@pytest.mark.parametrize(
    ("said", "short"),
    [
        pytest.param(
            partial(both, CHANGED, CHANCES, outlook(), 1),
            "1 change (+6.0), win 64% → 80%, title 7%, 1 alert",
            id="changes to make",
        ),
        pytest.param(
            partial(both, SET, AS_SET, outlook(), 2),
            "no changes, win 64%, title 7%, 2 alerts",
            id="none",
        ),
        pytest.param(partial(both, CHANGED), "1 change (+6.0)", id="chances the reports leave out"),
        pytest.param(partial(both, EMPTY), "no players", id="no players"),
        pytest.param(
            partial(both, CHANGED, replace(CHANCES, chance=0.001, recommended_chance=0.999)),
            "1 change (+6.0), win <1% → >99%",
            id="as near to certain as the reports say",
        ),
        pytest.param(
            partial(both, CHANGED, replace(CHANCES, other=NEXT_WEEK), outlook()),
            "1 change (+6.0), round 64% → 80%, title 7%",
            id="a playoff round over two weeks",
        ),
        pytest.param(
            # The chance is to win the game against the opponent, as the whole digest's is.
            partial(both, SET, replace(AS_SET, median=0.5512)),
            "no changes, win 64%",
            id="a league that plays the median",
        ),
        pytest.param(
            partial(
                both,
                SET,
                MatchupOutlook(MINE, RIVAL, 0.712, best_ball=BestBall(0.712, 34.3, 5.8, 30, 5.1)),
                NO_TITLE_IN_BEST_BALL,
                BEST_BALL,
            ),
            "best ball, win 71%",
            id="a best-ball league",
        ),
        pytest.param(
            # Its chance is for this week alone, and the round goes to the total of both.
            partial(
                both,
                SET,
                MatchupOutlook(
                    MINE,
                    RIVAL,
                    0.712,
                    best_ball=BestBall(0.712, 34.3, 5.8, 30, 5.1, round_weeks=(15, 16)),
                ),
                NO_TITLE_IN_BEST_BALL,
                BEST_BALL,
            ),
            "best ball, win this week 71%",
            id="a best-ball league in a playoff round over two weeks",
        ),
        pytest.param(
            partial(both, CHANGED, SURVIVES, LAST, 1),
            "1 change (+6.0), survive 64% → 80%, last left 31%, 1 alert",
            id="a league that cuts a team each week",
        ),
        pytest.param(
            partial(both, SET, SURVIVES, replace(LAST, survival=replace(ODDS, last=None))),
            "no changes, survive 64% → 80%",
            id="one whose last two teams would play after week 17",
        ),
        pytest.param(
            partial(
                both,
                CHANGED,
                SurvivalOutlook(MINE, 1, {2: RIVAL}, 0.9, lowest=DRAWN.lowest, best_ball=DRAWN),
                replace(LAST, best_ball=True),
                BEST_BALL,
            ),
            "best ball, survive 90%, last left 31%",
            id="a best-ball league that cuts a team each week",
        ),
        pytest.param(
            partial(both, SET, title=LastTeam(1, {1: "Mine"}, {}, 15, 1)),
            "no changes, league won",
            id="the last team left",
        ),
        pytest.param(
            partial(both, SET, AS_SET, before_the_playoffs(0.02)),
            "no changes, win 64%, title 2%",
            id="before the playoffs",
        ),
        pytest.param(
            partial(both, SET, AS_SET, before_the_playoffs(0.0)),
            "no changes, win 64%, no title chance",
            id="out of the running with a game",
        ),
        pytest.param(
            partial(both, SET, AS_SET, PlayoffOutlook(7, FINALIST.names, FINALIST.odds, 14, 15)),
            "no changes, win 64%, outside the playoffs now",
            id="outside the playoffs as the standings stand",
        ),
        pytest.param(
            partial(both, CHANGED, CHANCES, FINALIST),
            "1 change (+6.0), win 64% → 80%, title 75%",
            id="in the final",
        ),
        pytest.param(partial(both, SET, title=FINISHED), "no changes, title won", id="won"),
        pytest.param(
            partial(both, SET, AS_SET, replace(FINISHED, mine=1)),
            "no changes, win 64%, no title chance",
            id="won by another team",
        ),
        pytest.param(
            partial(both, NO_GAME, title=outlook(1), alerts=NO_GAME),
            "no game this week, title 56%",
            id="on a playoff bye",
        ),
        pytest.param(
            partial(both, NO_GAME, title=RESEEDS, alerts=NO_GAME),
            "no game this week",
            id="on a bye with its title chance left out",
        ),
        pytest.param(
            partial(both, NO_GAME, title=MAY_HAVE_BYE, alerts=NO_GAME),
            "no game this week",
            id="on a bye Sleeper has yet to name",
        ),
        pytest.param(
            partial(both, SET, AS_SET, replace(MAY_HAVE_BYE, week=14)),
            "no changes, win 64%",
            id="with a bye to come Sleeper has yet to name",
        ),
        pytest.param(
            partial(both, season_over(14), title=FINISHED), None, id="a season that is over"
        ),
        pytest.param(partial(both, CUT, title=CUT, alerts=CUT), None, id="a team that was cut"),
        pytest.param(partial(both, NO_GAME, title=KNOCKED_OUT), None, id="out with no game"),
        pytest.param(
            partial(both, NO_GAME, title=NOT_IN), None, id="not in the playoffs, with no game"
        ),
        pytest.param(
            partial(both, NO_GAME, title=NO_TITLE_IN_BEST_BALL, alerts=BEST_BALL),
            None,
            id="a best-ball team with no game",
        ),
        pytest.param(
            partial(both, CHANGED, UNREAD, UNREAD, 1),
            "1 change (+6.0), chances not read, 1 alert",
            id="chances Sleeper did not give what they rest on for",
        ),
        pytest.param(
            partial(both, CHANGED, CHANCES, UNREAD, 1),
            "1 change (+6.0), win 64% → 80%, title not read, 1 alert",
            id="the title's alone",
        ),
        pytest.param(
            partial(both, NO_GAME, title=UNREAD, alerts=NO_GAME),
            "no game this week, title not read",
            id="with no game, which may be a bye",
        ),
        pytest.param(
            partial(both, season_over(14), title=UNREAD), None, id="a season over, title not read"
        ),
    ],
)
def test_a_league_s_short_line_has_the_whole_digest_s_figures(
    said: Callable[[], tuple[str, str | None]], short: str | None
) -> None:
    text, sent = said()
    assert sent == short
    # Every percentage and gain is one the whole digest gives, rounded as there, in its order.
    figures = PERCENT.findall(sent or "")
    given = iter(PERCENT.findall(text))
    missing = [figure for figure in figures if figure not in given]
    assert missing == []
    length = len(sent or "")
    assert length <= 60


def test_the_notification_has_the_title_the_page_and_the_tag() -> None:
    main, second = league("Main League"), league("Second League")

    found = reports(
        [(main, CHANGED), (second, SET)],
        matchups=[TeamMatchup(main, CHANCES)],
        alerts=[TeamAlerts(main, flagged(1)), TeamAlerts(second, flagged(2))],
    )

    assert found is not None
    sent = found.notification()
    assert sent == Notification(
        "Week 15: 1 change to make, 3 lineup alerts",
        "Main League: 1 change (+6.0), win 64% → 80%, 1 alert\nSecond League: no changes, 2 alerts",
        "/#/digest?week=15",
        "digest-2026-15",
    )


def test_the_notification_starts_with_how_far_the_rest_can_be_trusted() -> None:
    note = no_statistics_note(2026)

    found = reports(
        [(league("Main League"), SET)],
        data_age=DataAge(NOW, statuses_as_of=None),
        season_notes=[note],
    )

    assert found is not None
    assert found.warnings == (f"WARNING: {TEAM_WARNING}", note)
    lines = found.notification().body.split("\n")
    assert lines == [
        "Injury statuses may be out of date.",
        "Projections rest on last season's games.",
        "Main League: no changes",
    ]


def test_the_notification_cuts_a_long_league_name_and_the_whole_digest_does_not() -> None:
    long = "The Synthetic League of Made-Up Names"

    found = reports([(league(long), SET)])

    assert found is not None
    assert found.body == f"{long}: No changes to make."
    sent = found.notification()
    assert sent.body == "The Synthetic League of…: no changes"
    longest, cut = short_names(["x" * NAME_LENGTH, "x" * (NAME_LENGTH + 1)])
    assert longest == "x" * NAME_LENGTH
    assert cut == "x" * (NAME_LENGTH - 1) + "…"


def test_two_leagues_whose_long_names_begin_alike_are_told_apart() -> None:
    redraft = league("The Made-Up Smith Family League Redraft")
    dynasty = league("The Made-Up Smith Family League Dynasty")

    found = reports(
        [(redraft, CHANGED), (dynasty, SET)],
        alerts=[TeamAlerts(redraft, flagged(1)), TeamAlerts(dynasty)],
    )

    assert found is not None
    sent = found.notification()
    assert sent.body == (
        "The Made-Up…ague Redraft: 1 change (+6.0), 1 alert\nThe Made-Up…ague Dynasty: no changes"
    )
    # Names that differ only where both cuts leave them out are given whole, and two leagues of
    # one name read alike wherever they are cut.
    between = [f"The Made-Up Family League of {name} Synthetic Teams" for name in ("Oak", "Elm")]
    whole, same = short_names(between), short_names([between[0]] * 2)
    assert whole == between
    assert same == ["The Made-Up Family Leag…"] * 2


def test_the_page_says_when_its_digest_was_worked_out() -> None:
    said = worked_out(NOW)
    assert said == (
        "Worked out at Thu Dec 17, 5:15 PM EST for this page, so its figures may be newer than a "
        "notification's."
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
