"""What a team's rookie picks are worth, in words. Nothing here is real league data."""

import pytest

from sportstools.values.pick_report import picks_lines, picks_table, range_lines
from sportstools.values.picks import NO_ROUNDS, PickValue, RookiePick, TeamPicks

FIRST = PickValue(RookiePick(2027, 1, 1, "Synthetic Squad", 1), 56.24, 10.1, 223.5)
RIVAL = PickValue(RookiePick(2027, 1, 2, "Rival Manager", 1, place=3), 90.0, 90.0, 90.0)
THIRD = PickValue(RookiePick(2028, 3, 1, "Synthetic Squad", 1), 0.0, 0.0, 0.04)


def test_the_owner_s_picks_are_a_table_with_how_far_each_may_be_from_its_average() -> None:
    assert picks_table(TeamPicks((FIRST, RIVAL, THIRD))) == (
        ["Pick", "Later", "Lowest", "Highest"],
        [
            ["2027 1st", "+56.2", "+10.1", "+223.5"],
            # Its place is known, so it can be worth only that.
            ["2027 1.03 from Rival Manager", "+90.0", "-", "-"],
            ["2028 3rd", "+0.0", "+0.0", "+0.0"],
        ],
    )


def test_a_team_with_no_pick_has_no_table() -> None:
    assert picks_table(TeamPicks()) is None


@pytest.mark.parametrize(
    ("picks", "lines"),
    [
        (TeamPicks((FIRST, RIVAL)), ["Your 2 picks are worth +146.2 in all."]),
        (TeamPicks((FIRST,)), ["Your pick is worth +56.2 in all."]),
        (
            TeamPicks((FIRST,), ("An auction.",)),
            ["Your pick is worth +56.2 in all.", "An auction."],
        ),
        (TeamPicks(missing=(NO_ROUNDS,)), [NO_ROUNDS]),
        (TeamPicks(), ["You have no pick in the next 3 rookie drafts."]),
    ],
)
def test_what_the_owner_s_picks_are_worth_in_all(picks: TeamPicks, lines: list[str]) -> None:
    assert picks_lines(picks) == lines


def test_a_trade_says_how_far_its_picks_may_be_from_what_they_count() -> None:
    """Once for a round, and not for a pick whose place is known."""
    again = PickValue(RookiePick(2029, 1, 3, "Third Team", 1), 56.24, 10.1, 223.5)

    assert range_lines([THIRD, FIRST, RIVAL, again]) == [
        (
            "A round 1 pick counts the average over its round, from +10.1 to +223.5 by where it "
            "falls."
        ),
        "A round 3 pick adds nothing here, wherever in its round it falls.",
    ]
    assert range_lines([RIVAL]) == []


LIKELY = PickValue(
    RookiePick(2027, 1, 2, "Rival Manager", 1, chances=((3, 1.0),)), 40.0, 40.0, 40.0
)
OPEN = PickValue(
    RookiePick(2027, 2, 3, "Third Team", 1, chances=((1, 0.6), (2, 0.4), (4, 0.0))), 6.0, 5.0, 7.0
)


def test_a_pick_the_standings_place_shows_where_it_is_likely_to_fall() -> None:
    assert picks_table(TeamPicks((LIKELY, OPEN))) == (
        ["Pick", "Later", "Lowest", "Highest"],
        [
            ["2027 1st from Rival Manager (likely 1.03)", "+40.0", "-", "-"],
            ["2027 2nd from Third Team", "+6.0", "+5.0", "+7.0"],
        ],
    )


def test_a_trade_says_where_the_standings_put_each_of_its_picks() -> None:
    """A line for each, before the rounds' lines."""
    assert range_lines([FIRST, LIKELY, OPEN]) == [
        (
            "The 2027 1st from Rival Manager counts the 3rd place in its round, where Rival "
            "Manager's place in the standings puts it."
        ),
        (
            "The 2027 2nd from Third Team counts where Third Team's place in the standings may "
            "put it, from the 1st to the 2nd place in its round: from +5.0 to +7.0."
        ),
        (
            "A round 1 pick counts the average over its round, from +10.1 to +223.5 by where it "
            "falls."
        ),
    ]
