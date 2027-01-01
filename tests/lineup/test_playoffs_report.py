from dataclasses import replace
from datetime import UTC, datetime
from typing import Any

import pytest

from sportstools.lineup.guillotine import BEST_BALL_LATER, CUT
from sportstools.lineup.playoffs import reseeded_odds, title_odds, title_path
from sportstools.lineup.playoffs_report import (
    BRACKET_LEAD,
    BYES_UNNAMED,
    IN_FINAL,
    LAST_TEAM_HOW,
    NAME_WIDTH,
    NO_BRACKET,
    NO_TEAM,
    NOT_IN,
    NOT_IN_YET,
    NOTES,
    OUT,
    RACE_LEAD,
    RACE_LEAD_BYE,
    RACE_SEEDS,
    RESEEDED_BRACKET,
    RESEEDED_UNFOLLOWED,
    TABLE_LEAD,
    TWO_WEEKS,
    YOU_LAST,
    YOU_WON,
    LastTeam,
    MatchScore,
    PlayoffOutlook,
    PlayoffRace,
    PlayoffsReport,
    TeamPlayoffs,
    best_ball_first,
    bracket,
    cautions,
    chance_text,
    headline,
    last_team_cautions,
    last_team_header,
    last_team_headline,
    last_team_lead,
    last_team_line,
    last_team_rows,
    last_team_table,
    notes,
    race_headline,
    race_lead,
    race_rows,
    race_table,
    render_text,
    table,
    table_rows,
    weeks_label,
)
from sportstools.lineup.race import UNSETTLED, RaceOdds, Record, SeededTitle
from sportstools.lineup.survival import Survival
from sportstools.places import COMMANDS, WEB_APP
from sportstools.projections.nflverse import ATTRIBUTION
from sportstools.sleeper.lineup import LeagueLineup
from sportstools.sleeper.models import BracketMatch, League
from tests.fakes import league_json
from tests.lineup.builders import player, team_lineup
from tests.lineup.test_playoffs import WEEKS, lower_wins, match, six_teams

NAMES = {
    1: "First Seed",
    2: "Second Seed",
    3: "Synthetic Squad",
    4: "Fourth Team",
    5: "Fifth Team",
    6: "Sixth Team",
}


def outlook(
    mine: int = 3,
    *,
    week: int = 15,
    weeks: dict[int, tuple[int, ...]] | None = None,
    **decided: dict[str, Any],
) -> PlayoffOutlook:
    odds = title_odds(title_path(six_teams(**decided)), weeks or WEEKS, lower_wins)
    return PlayoffOutlook(mine, NAMES, odds, week, first_week=15)


def test_a_certain_chance_is_shown_as_certain() -> None:
    assert [chance_text(chance) for chance in (0.0, 1.0, 0.999, 0.001, 0.25)] == [
        "0%",
        "100%",
        ">99%",
        "<1%",
        "25%",
    ]


def test_weeks_are_named_one_or_two_at_a_time() -> None:
    assert weeks_label([15]) == "week 15"
    assert weeks_label([14, 15]) == "weeks 14 and 15"


def test_the_headline_gives_the_title_and_the_next_match() -> None:
    assert headline(outlook()) == [
        "Chance to win the title: 7%. Chance to reach the final: 19%.",
        "Next: round 1, in week 15, against Sixth Team. Chance to win it: 75%.",
    ]


def test_a_team_with_a_bye_may_meet_more_than_one_team_next() -> None:
    assert headline(outlook(1))[1] == (
        "Next: round 2, in week 16, against Synthetic Squad (75%) or Sixth Team (25%). "
        "Chance to win it: 75%."
    )


def test_a_team_in_the_final_is_told_so() -> None:
    lines = headline(outlook(1, m1={"w": 3, "l": 6}, m3={"t2": 3, "w": 1, "l": 3}, m6={"t1": 1}))

    assert lines[0] == f"Chance to win the title: 75%. {IN_FINAL}"
    assert lines[1].startswith("Next: the final, in week 17, against Second Seed (75%) or ")


def test_a_bye_names_no_opponent() -> None:
    # Team 3 has a bye in round 1, so it is sure of the final, where team 1 waits.
    bracket = [match(1, 1, t1=3), match(2, 2, t1_from={"w": 1}, t2=1)]
    odds = title_odds(title_path(bracket), {1: (15,), 2: (16,)}, lower_wins)

    assert headline(PlayoffOutlook(3, NAMES, odds, 15, first_week=15)) == [
        f"Chance to win the title: 25%. {IN_FINAL}"
    ]


def test_a_team_knocked_out_is_told_so() -> None:
    assert headline(outlook(6, m1={"w": 3, "l": 6})) == [OUT]


@pytest.mark.parametrize(("mine", "expected"), [(4, YOU_WON), (1, "Fourth Team won the title.")])
def test_once_the_final_is_decided_its_winner_is_named(mine: int, expected: str) -> None:
    decided = outlook(
        mine,
        m1={"w": 3, "l": 6},
        m2={"w": 4, "l": 5},
        m3={"t2": 3, "w": 1, "l": 3},
        m4={"t2": 4, "w": 4, "l": 2},
        m6={"t1": 1, "t2": 4, "w": 4, "l": 1},
    )

    assert headline(decided) == [expected]
    assert table(decided) == []
    assert table_rows(decided) == []
    assert cautions(decided) == []


def test_the_table_lists_each_team_that_can_still_win_it() -> None:
    assert table(outlook()) == [
        "Team                                      Final  Title",
        "First Seed                                  75%    56%",
        "Second Seed                                 75%    28%",
        "Synthetic Squad (you)                       19%     7%",
        "Fourth Team                                 19%     5%",
        "Fifth Team                                   6%     2%",
        "Sixth Team                                   6%     2%",
    ]


def test_the_table_rows_are_its_cells_for_the_web_app() -> None:
    rows = table_rows(outlook())

    assert rows[2] == ("Synthetic Squad (you)", "19%", "7%")
    assert [row[0] for row in rows] == [line[:NAME_WIDTH].rstrip() for line in table(outlook())[1:]]


def test_the_cautions_say_when_the_bracket_may_change_and_when_rounds_last_two_weeks() -> None:
    early = outlook(week=14, weeks={1: (15, 16), 2: (17, 18), 3: (19, 20)})

    assert cautions(early) == [
        "The playoffs start in week 15. The bracket is Sleeper's from the standings as they "
        "are, so the games before then can still change it.",
        TWO_WEEKS,
    ]
    assert cautions(outlook()) == []


def test_the_bracket_gives_every_match_with_who_may_play_in_it_and_the_chances() -> None:
    assert bracket(outlook()) == [
        (
            "Round 1, in week 15: Synthetic Squad (you) against Sixth Team. Chance to win it: "
            "Synthetic Squad (you) 75%, Sixth Team 25%."
        ),
        (
            "Round 1, in week 15: Fourth Team against Fifth Team. Chance to win it: Fourth Team "
            "75%, Fifth Team 25%."
        ),
        (
            "Round 2, in week 16: First Seed against Synthetic Squad (you) or Sixth Team. Chance "
            "to win it: First Seed 75%, Synthetic Squad (you) 19%, Sixth Team 6%."
        ),
        (
            "Round 2, in week 16: Second Seed against Fourth Team or Fifth Team. Chance to win "
            "it: Second Seed 75%, Fourth Team 19%, Fifth Team 6%."
        ),
        (
            "The final, in week 17: First Seed or Synthetic Squad (you) or Sixth Team against "
            "Second Seed or Fourth Team or Fifth Team. Chance to win it: First Seed 56%, Second "
            "Seed 28%, Synthetic Squad (you) 7%, Fourth Team 5%, Fifth Team 2%, Sixth Team 2%."
        ),
    ]


def test_the_bracket_still_shows_the_results_and_points_once_the_user_is_out() -> None:
    knocked_out = replace(
        outlook(m1={"w": 6, "l": 3}),
        scores={1: MatchScore((15,), 101.5, 110.25), 2: MatchScore((15,), 50.0, 40.0)},
    )

    assert headline(knocked_out) == [OUT]
    assert bracket(knocked_out)[:3] == [
        "Round 1, in week 15: Sixth Team beat Synthetic Squad (you), 110.25 to 101.50.",
        (
            "Round 1, in week 15: Fourth Team against Fifth Team, 50.00 to 40.00 so far. Chance "
            "to win it: Fourth Team 75%, Fifth Team 25%."
        ),
        (
            "Round 2, in week 16: First Seed against Sixth Team. Chance to win it: First Seed "
            "75%, Sixth Team 25%."
        ),
    ]
    # Each team that can still win it stays in the table.
    assert [row[0] for row in table_rows(knocked_out)][:2] == ["First Seed", "Second Seed"]


@pytest.mark.parametrize(("week", "expected"), [(15, NOT_IN), (14, NOT_IN_YET)])
def test_a_team_outside_the_bracket_still_sees_it(week: int, expected: str) -> None:
    outside = PlayoffOutlook(7, NAMES, outlook().odds, week, first_week=15)

    assert headline(outside) == [expected]
    assert [line.replace(" (you)", "") for line in bracket(outlook())] == bracket(outside)
    assert len(table_rows(outside)) == 6


@pytest.mark.parametrize("week", [14, 15])
def test_a_team_that_may_have_a_bye_sleeper_has_yet_to_name_is_told_so(week: int) -> None:
    outside = PlayoffOutlook(7, NAMES, outlook().odds, week, first_week=15, may_have_bye=True)

    assert headline(outside) == [BYES_UNNAMED]
    # Once the title is won, who won it is told in its place.
    odds = outlook(m1={"w": 3}, m2={"w": 4}, m3={"w": 1}, m4={"w": 2}, m6={"t1": 1, "w": 1}).odds
    assert headline(replace(outside, odds=odds)) == ["First Seed won the title."]


def test_a_round_of_two_weeks_gives_its_points_so_far_and_the_week_they_are_from() -> None:
    weeks = {1: (14, 15), 2: (16, 17), 3: (18, 19)}
    found = replace(outlook(week=15, weeks=weeks), scores={1: MatchScore((14,), 120.34, 110.2)})

    assert headline(found)[1] == (
        "Next: round 1, in weeks 14 and 15, against Sixth Team, 120.34 to 110.20 so far, from "
        "week 14. Chance to win it: 75%."
    )
    assert bracket(found)[0].startswith(
        "Round 1, in weeks 14 and 15: Synthetic Squad (you) against Sixth Team, 120.34 to 110.20 "
        "so far, from week 14. Chance to win it: "
    )
    # From the second team's side, its own points come first.
    theirs = replace(found, mine=6)
    assert ", against Synthetic Squad, 110.20 to 120.34 so far, " in headline(theirs)[1]


def test_a_side_with_nobody_in_it_goes_through_without_a_game() -> None:
    lone = [match(1, 1, t1=3), match(2, 2, t1_from={"w": 1}, t2=1)]
    odds = title_odds(title_path(lone), {1: (15,), 2: (16,)}, lower_wins)
    decided = [match(1, 1, t1=3, w=3), match(2, 2, t1_from={"w": 1}, t2=1)]
    after = title_odds(title_path(decided), {1: (15,), 2: (16,)}, lower_wins)

    assert bracket(PlayoffOutlook(3, NAMES, odds, 15, first_week=15))[0] == (
        "Round 1, in week 15: Synthetic Squad (you) goes through without a game."
    )
    assert bracket(PlayoffOutlook(3, NAMES, after, 15, first_week=15))[0] == (
        "Round 1, in week 15: Synthetic Squad (you) went through without a game."
    )


def drawn(*matches: BracketMatch, mine: int = 6) -> list[str]:
    """The bracket lines of a made-up league followed as Sleeper draws it."""
    return bracket(
        PlayoffOutlook(
            mine, NAMES, title_odds(title_path(matches), WEEKS, lower_wins), 15, first_week=15
        )
    )


ROUND_ONE = [match(1, 1, t1=3, t2=6, w=3, l=6), match(1, 2, t1=4, t2=5)]
ROUND_ONE_LINES = [
    "Round 1, in week 15: Synthetic Squad beat Sixth Team (you).",
    (
        "Round 1, in week 15: Fourth Team against Fifth Team. Chance to win it: Fourth Team 75%, "
        "Fifth Team 25%."
    ),
]


@pytest.mark.parametrize(
    "later",
    [
        pytest.param([match(2, 3, p=1), match(2, 4, p=3)], id="a final that names nobody"),
        pytest.param(
            [match(2, 3, t1=1), match(2, 4, t2=2), match(3, 5, p=1)], id="only the teams on a bye"
        ),
        pytest.param(
            [
                match(2, 3, t1=1),
                match(2, 4, t1=2),
                match(3, 5, t1_from={"w": 3}, t2_from={"w": 4}, p=1),
            ],
            id="a final that names such matches",
        ),
    ],
)
def test_a_later_match_that_does_not_say_who_plays_in_it_is_left_out(
    later: list[BracketMatch],
) -> None:
    assert drawn(*ROUND_ONE, *later) == ROUND_ONE_LINES


def test_a_later_match_is_shown_once_its_teams_are_named() -> None:
    later = [match(2, 3, t1=1, t2=3), match(2, 4, t1=2), match(3, 5, p=1)]

    assert drawn(*ROUND_ONE, *later) == [
        *ROUND_ONE_LINES,
        (
            "Round 2, in week 16: First Seed against Synthetic Squad. Chance to win it: First Seed "
            "75%, Synthetic Squad 25%."
        ),
    ]


def test_a_bye_whose_empty_side_names_its_source_still_reads_as_one() -> None:
    # Nobody plays in match 1, so nobody comes from it, and it has no line of its own.
    found = drawn(match(1, 1), match(1, 2, t1=4, t2=5), match(2, 3, t1=1, t2_from={"w": 1}))

    assert found == [
        ROUND_ONE_LINES[1],
        "The final, in week 16: First Seed goes through without a game.",
    ]


def reseeded(mine: int = 3, **decided: dict[str, Any]) -> PlayoffOutlook:
    odds = reseeded_odds(title_path(six_teams(**decided)), [1, 2, 3, 4, 5, 6], WEEKS, lower_wins)
    return PlayoffOutlook(mine, NAMES, odds, 15, first_week=15, reseeds=True)


def test_a_re_seeding_bracket_gives_each_team_s_chance_through_the_re_seeding() -> None:
    found = reseeded(1)

    # The first seed's semifinal is left unnamed until Sleeper sets its teams.
    assert headline(found) == [
        f"Chance to win the title: {chance_text(0.75 * 0.75)}. Chance to reach the final: 75%."
    ]
    assert table_rows(found)[0] == ("First Seed (you)", "75%", "56%")
    assert len(table_rows(found)) == 6
    assert cautions(found) == [RESEEDED_BRACKET]


def test_a_re_seeding_bracket_names_a_first_round_match_whose_teams_are_set() -> None:
    assert headline(reseeded(3))[1] == (
        "Next: round 1, in week 15, against Sixth Team. Chance to win it: 75%."
    )


def test_a_re_seeding_bracket_leaves_out_the_matches_whose_teams_are_not_set() -> None:
    found = reseeded(6, m1={"w": 3, "l": 6})

    assert [line.split(":")[0] for line in bracket(found)] == [
        "Round 1, in week 15",
        "Round 1, in week 15",
    ]
    assert headline(found) == [OUT]


def test_a_re_seeding_bracket_it_cannot_follow_gives_no_team_s_chance() -> None:
    unfollowed = replace(outlook(6, m1={"w": 3, "l": 6}), reseeds=True, follows_reseeding=False)

    assert [line.split(":")[0] for line in bracket(unfollowed)] == [
        "Round 1, in week 15",
        "Round 1, in week 15",
        "Round 2, in week 16",
    ]
    assert table_rows(unfollowed) == []
    assert cautions(unfollowed) == [RESEEDED_UNFOLLOWED]


def test_before_the_playoffs_are_seeded_the_bracket_is_left_out() -> None:
    seeded = SeededTitle({3: 0.2}, {3: 0.1})

    assert bracket(replace(outlook(), seeded=seeded)) == []


def test_the_report_shows_each_league() -> None:
    league = League.model_validate(league_json())
    lineup = team_lineup([("QB", player("Quinn", "QB", 20.0))])
    other = League.model_validate(league_json(league_id="2", name="Commissioner Only"))
    report = PlayoffsReport(
        2026,
        15,
        datetime(2026, 12, 17, 12, tzinfo=UTC),
        [
            TeamPlayoffs(LeagueLineup(league, lineup), outlook()),
            TeamPlayoffs(LeagueLineup(other, None), skipped=NO_TEAM),
        ],
        source_note="What the projections do not know.",
    )

    assert render_text(report) == "\n".join(
        [
            "Chances in the playoffs, from week 15 of 2026",
            "",
            "Synthetic League (2026): Synthetic Squad",
            "  Chance to win the title: 7%. Chance to reach the final: 19%.",
            "  Next: round 1, in week 15, against Sixth Team. Chance to win it: 75%.",
            f"  {TABLE_LEAD}",
            *(f"    {row}" for row in table(outlook())),
            f"  {BRACKET_LEAD}",
            *(f"    {line}" for line in bracket(outlook())),
            "",
            "Commissioner Only (2026)",
            f"  {NO_TEAM}",
            "",
            *NOTES,
            "What the projections do not know.",
            ATTRIBUTION,
        ]
    )
    empty = PlayoffsReport(2026, 15, report.generated, [])
    printed, shown = notes(empty, COMMANDS), notes(empty, WEB_APP)
    assert printed == [*NOTES, ATTRIBUTION]
    # A page names the Backtest page in place of the command.
    assert shown == [
        *NOTES[:-1],
        (
            "These figures are estimates. The Backtest page checks the start/sit calls against "
            "past seasons, and not this chance."
        ),
        ATTRIBUTION,
    ]


# Four made-up teams a week from the end of the regular season, two of them in the playoffs.
RECORDS = {
    1: Record(10, 3, 0, 1548.9),
    2: Record(8, 5, 0, 1466.68),
    3: Record(7, 5, 1, 1326.4),
    4: Record(7, 6, 0, 1398.28),
}


def race(bye: dict[int, float] | None = None) -> PlayoffRace:
    made = {1: 1.0, 2: 0.81, 3: 0.4925, 4: 0.6975}
    return PlayoffRace(3, NAMES, RECORDS, RaceOdds(made, bye or {}), 2, (14,))


def test_the_race_gives_the_chance_to_make_the_playoffs_and_how_many_do() -> None:
    assert race_headline(race()) == [
        "Chance to make the playoffs: 49%.",
        "2 of 4 teams make it, after the games of week 14.",
    ]
    assert race_lead(race()) == RACE_LEAD


def test_the_race_gives_the_chance_of_a_bye_while_one_is_in_reach() -> None:
    within = race({1: 0.9, 2: 0.08, 3: 0.02, 4: 0.0})
    beyond = race({1: 0.92, 2: 0.08, 3: 0.0, 4: 0.0})

    assert race_headline(within)[0] == (
        "Chance to make the playoffs: 49%. Chance of a first-round bye: 2%."
    )
    assert race_headline(beyond)[0] == "Chance to make the playoffs: 49%."
    assert race_lead(beyond) == RACE_LEAD_BYE


def test_the_race_table_lists_every_team_the_likeliest_first() -> None:
    assert race_rows(race()) == [
        ("First Seed", "10-3", "1548.90", "100%"),
        ("Second Seed", "8-5", "1466.68", "81%"),
        ("Fourth Team", "7-6", "1398.28", "70%"),
        ("Synthetic Squad (you)", "7-5-1", "1326.40", "49%"),
    ]
    assert race_table(race({1: 0.9, 2: 0.08, 3: 0.02, 4: 0.0})) == [
        "Team                                      Record    Points  Playoffs   Bye",
        "First Seed                                  10-3   1548.90      100%   90%",
        "Second Seed                                  8-5   1466.68       81%    8%",
        "Fourth Team                                  7-6   1398.28       70%    0%",
        "Synthetic Squad (you)                      7-5-1   1326.40       49%    2%",
    ]


def test_the_race_comes_first_and_stands_beside_a_league_without_a_bracket() -> None:
    league = League.model_validate(league_json())
    lineup = team_lineup([("QB", player("Quinn", "QB", 20.0))])
    entry = LeagueLineup(league, lineup)
    report = PlayoffsReport(
        2026,
        14,
        datetime(2026, 12, 10, 12, tzinfo=UTC),
        [
            TeamPlayoffs(entry, skipped=NO_BRACKET, race=race()),
            TeamPlayoffs(entry, skipped=NOT_IN_YET, race_skipped=RACE_SEEDS),
        ],
    )

    sections = render_text(report).split("\n\n")

    assert sections[1].splitlines() == [
        "Synthetic League (2026): Synthetic Squad",
        "  Chance to make the playoffs: 49%.",
        "  2 of 4 teams make it, after the games of week 14.",
        f"  {RACE_LEAD}",
        *(f"    {row}" for row in race_table(race())),
        f"  {NO_BRACKET}",
    ]
    assert sections[2].splitlines() == [
        "Synthetic League (2026): Synthetic Squad",
        f"  {RACE_SEEDS}",
        f"  {NOT_IN_YET}",
    ]


def seeded(title: float = 0.02) -> PlayoffOutlook:
    """The made-up league a week before its playoffs, over the seedings to come."""
    chances = SeededTitle(
        final={1: 0.62, 2: 0.55, 3: 0.07, 4: 0.4, 5: 0.36, 6: 0.0},
        title={1: 0.4, 2: 0.3, 3: title, 4: 0.16, 5: 0.12, 6: 0.0},
    )
    return replace(outlook(week=14), seeded=chances)


def test_before_the_playoffs_the_title_chance_is_over_every_seeding() -> None:
    found = seeded()

    # No match is named next: who plays whom waits on this week's games.
    assert headline(found) == ["Chance to win the title: 2%. Chance to reach the final: 7%."]
    assert table_rows(found) == [
        ("First Seed", "62%", "40%"),
        ("Second Seed", "55%", "30%"),
        ("Fourth Team", "40%", "16%"),
        ("Fifth Team", "36%", "12%"),
        ("Synthetic Squad (you)", "7%", "2%"),
    ]
    assert cautions(found)[0] == (
        "The playoffs start in week 15. The chance to win the title takes in every bracket "
        "the games before then may seed, each as often as the runs of those games seed it."
    )


def test_a_team_its_wins_leave_out_of_the_playoffs_is_out_of_the_running() -> None:
    assert headline(seeded(title=0.0)) == [OUT]


# A made-up league that cuts the lowest score each week, with four teams left in week 15, the
# week Sleeper says it is: yours is 3.
LEFT = {3: "Synthetic Squad", 4: "Fourth Team", 5: "Fifth Team", 6: "Sixth Team"}
POINTS = {3: 1450.62, 4: 1500.0, 5: 1390.25, 6: 1500.0}


def survival(*, capped: bool = False, start: int = 15) -> Survival:
    """Made-up chances from week `start`, the week of the next cut: to week 17, or to week 17
    with the last two teams to play after it when `capped`."""
    first = {3: 0.07, 4: 0.95, 5: 0.98, 6: 1.0 - UNSETTLED}
    weeks = tuple(range(start, 18))
    alive = {team: dict.fromkeys(weeks, 1.0) | {weeks[1]: chance} for team, chance in first.items()}
    last = None if capped else {3: 0.01, 4: 0.30, 5: 0.25, 6: 0.44}
    return Survival(weeks, first, alive, last)


def last_team(
    found: Survival | None = None, *, mine: int = 3, week: int = 15, start: int = 3
) -> LastTeam:
    return LastTeam(mine, LEFT, POINTS, week, start, found or survival())


def test_the_chance_to_be_the_last_team_left_and_to_survive_the_next_cut() -> None:
    outlook = last_team()

    assert last_team_headline(outlook) == [
        "Chance to be the last team left: 1%.",
        (
            "Chance to survive week 15's cut: 7%. 4 teams are left and one is cut each week, so "
            "the last two play in week 17."
        ),
    ]
    assert last_team_line(outlook) == ["Chance to be the last team left: 1%."]
    assert last_team_lead(outlook) == (
        "Each team left, with its points so far and its chance to survive week 15's cut and to "
        "be the last team left:"
    )
    assert last_team_cautions(outlook) == []
    # The likeliest to be the last first, and two teams level on points apart by it.
    assert last_team_table(outlook) == [
        f"{'Team':<{NAME_WIDTH}}    Points  Week 15  Last left",
        f"{'Sixth Team':<{NAME_WIDTH}}   1500.00     >99%        44%",
        f"{'Fourth Team':<{NAME_WIDTH}}   1500.00      95%        30%",
        f"{'Fifth Team':<{NAME_WIDTH}}   1390.25      98%        25%",
        f"{'Synthetic Squad (you)':<{NAME_WIDTH}}   1450.62       7%         1%",
    ]


def test_teams_level_on_their_chances_are_listed_by_points_then_roster() -> None:
    level = Survival((16,), dict.fromkeys(LEFT, 0.75), {}, dict.fromkeys(LEFT, 0.25))

    rows = last_team_rows(last_team(level))

    assert [row[0] for row in rows] == [
        "Fourth Team",
        "Sixth Team",
        "Synthetic Squad (you)",
        "Fifth Team",
    ]


def test_past_week_17_the_chance_to_be_the_last_team_left_is_left_out() -> None:
    outlook = last_team(survival(capped=True))

    assert last_team_headline(outlook) == [
        "Chance to survive week 15's cut: 7%. 4 teams are left and one is cut each week."
    ]
    assert last_team_line(outlook) == []
    assert last_team_lead(outlook) == (
        "Each team left, with its points so far and its chance to survive week 15's cut:"
    )
    assert last_team_header(outlook) == ("Team", "Points", "Week 15")
    assert last_team_rows(outlook)[0] == ("Sixth Team", "1500.00", ">99%")
    assert last_team_cautions(outlook) == [
        (
            "At one cut a week the 4 teams left would play after week 17, and no week after week "
            "17 counts in a league without playoffs, so the chance to be the last team left is "
            "left out."
        )
    ]


def test_a_cut_team_still_sees_the_teams_left() -> None:
    outlook = last_team(mine=1)

    assert last_team_headline(outlook) == [
        CUT,
        "4 teams are left and one is cut each week, so the last two play in week 17.",
    ]
    assert last_team_line(outlook) == []
    assert not any("(you)" in row[0] for row in last_team_rows(outlook))
    assert last_team_headline(last_team(survival(capped=True), mine=1)) == [
        CUT,
        "4 teams are left and one is cut each week.",
    ]


def test_once_one_team_is_left_it_has_won_the_league() -> None:
    yours = LastTeam(3, {3: "Synthetic Squad"}, {3: 1450.62}, 16, 3)
    theirs = replace(yours, mine=1)

    assert last_team_headline(yours) == [YOU_LAST]
    assert YOU_LAST == "Your team is the last one left: it has won the league."
    assert last_team_line(yours) == [YOU_LAST]
    assert last_team_headline(theirs) == [
        CUT,
        "Synthetic Squad is the last team left: it has won the league.",
    ]
    assert last_team_line(theirs) == []
    assert last_team_rows(yours) == last_team_table(yours) == last_team_cautions(yours) == []


def test_once_sleeper_has_made_the_week_s_cut_the_chances_are_from_the_next_week() -> None:
    outlook = last_team(survival(start=16))

    assert last_team_headline(outlook)[1].startswith("Chance to survive week 16's cut: 7%.")
    assert last_team_cautions(outlook) == [
        (
            "Sleeper has made week 15's cut, so the chances are from week 16. Until Sleeper's week "
            "moves on to it, each team counts in it with the lineup the start/sit engine would "
            "set, as in the weeks after it."
        )
    ]


def test_before_the_league_s_first_week_the_chances_are_from_it() -> None:
    outlook = last_team(survival(start=16), start=16)

    assert last_team_cautions(outlook) == [
        (
            "This league's first week is week 16, and no team is cut before it, so the chances are "
            "from that week. Until Sleeper's week moves on to it, each team counts in it with the "
            "lineup the start/sit engine would set, as in the weeks after it."
        )
    ]


def test_a_best_ball_league_counts_the_next_cut_by_each_team_s_best_lineup() -> None:
    def cautions(found: Survival, start: int = 3) -> list[str]:
        return last_team_cautions(replace(last_team(found, start=start), best_ball=True))

    later = [best_ball_first(15), BEST_BALL_LATER]
    one_week = Survival((15,), {3: 0.5, 4: 0.5}, {3: {15: 1.0}, 4: {15: 1.0}}, {3: 0.5, 4: 0.5})

    assert cautions(survival()) == later
    assert cautions(one_week) == [best_ball_first(15)]
    # Without the chance to be the last team left, the page gives week 15's chance alone,
    # which turns on no later week's cut.
    capped = cautions(survival(capped=True))
    assert capped[0] == best_ball_first(15)
    assert BEST_BALL_LATER not in capped
    # After a cut and before the league's first week, the week of the next cut is still counted
    # by each team's best lineup, not as the start/sit engine would set it.
    assert cautions(survival(start=16)) == [
        "Sleeper has made week 15's cut, so the chances are from week 16.",
        best_ball_first(16),
        BEST_BALL_LATER,
    ]
    assert cautions(survival(start=16), start=16)[0] == (
        "This league's first week is week 16, and no team is cut before it, so the chances are "
        "from that week."
    )


def test_a_league_that_cuts_a_team_each_week_is_shown_with_its_own_notes() -> None:
    league = League.model_validate(league_json())
    lineup = team_lineup([("QB", player("Quinn", "QB", 20.0))])
    cutting = TeamPlayoffs(LeagueLineup(league, lineup), last_team=last_team())
    won = TeamPlayoffs(
        LeagueLineup(league, lineup), last_team=LastTeam(3, {3: "Synthetic Squad"}, {}, 16, 3)
    )
    titled = TeamPlayoffs(LeagueLineup(league, lineup), outlook())
    generated = datetime(2026, 12, 17, 12, tzinfo=UTC)
    report = PlayoffsReport(2026, 15, generated, [cutting])

    assert render_text(report) == "\n".join(
        [
            "Chances in the playoffs, from week 15 of 2026",
            "",
            "Synthetic League (2026): Synthetic Squad",
            *(f"  {line}" for line in last_team_headline(last_team())),
            f"  {last_team_lead(last_team())}",
            *(f"    {row}" for row in last_team_table(last_team())),
            "",
            LAST_TEAM_HOW,
            NOTES[-1],
            ATTRIBUTION,
        ]
    )
    # How the chance at the title is worked out shows wherever a league gives it, and how the
    # chance to be the last team left wherever one gives that.
    both = notes(replace(report, teams=[cutting, titled]), COMMANDS)
    assert both == [*NOTES[:-1], LAST_TEAM_HOW, NOTES[-1], ATTRIBUTION]
    assert notes(replace(report, teams=[won]), COMMANDS) == [NOTES[-1], ATTRIBUTION]
    assert LAST_TEAM_HOW.startswith(
        "In a league that cuts the lowest score each week, the chance to survive the next cut is "
        "the one the matchup gives, worked out exactly outside a best-ball league. The weeks "
        "after it are played out 20,000 times from a fixed seed,"
    )
