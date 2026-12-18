import pytest

from sportstools.projections.models import Placement, Schedule
from sportstools.waivers.returns import RETURN_CHANCES, Return, expected_return
from tests.fakes import game

# KC plays every week but 14.
SCHEDULE = Schedule([game(week, "KC", "DAL") for week in range(1, 19) if week != 14])


def test_a_player_may_play_once_he_has_missed_four_of_his_team_s_games() -> None:
    found = expected_return(SCHEDULE, Placement(2026, 10), "KC", 12)

    assert found is not None
    # He misses the games of weeks 10 to 13; week 14 is a bye.
    assert (found.placed, found.earliest) == (10, 15)
    assert found.chances == pytest.approx(
        {15: 0.19, 16: 1 - 0.81 * 0.84, 17: 1 - 0.81 * 0.84 * 0.91, 18: 1 - 0.81 * 0.84 * 0.91**2}
    )
    assert found.by_end() == pytest.approx(found.chances[18])


def test_games_he_was_allowed_to_play_and_missed_are_not_counted() -> None:
    found = expected_return(SCHEDULE, Placement(2026, 10), "KC", 17)

    assert found is not None
    assert found.earliest == 15
    # He was not back for weeks 15 and 16, so the chance starts at the third game's.
    assert found.chances == pytest.approx({17: 0.09, 18: 1 - 0.91**2})


def test_after_the_last_chance_he_is_not_expected_back() -> None:
    found = expected_return(SCHEDULE, Placement(2026, 1), "KC", 1)

    assert found is not None
    assert found.earliest == 5
    last = 1.0
    for chance in RETURN_CHANCES:
        last *= 1 - chance
    # The six chances cover weeks 5 to 10; the later weeks keep the last of them.
    assert found.chances[10] == pytest.approx(1 - last)
    assert found.chances[18] == pytest.approx(1 - last)
    assert 14 not in found.chances

    # Once the six games have passed without him, he has no chance left.
    assert expected_return(SCHEDULE, Placement(2026, 1), "KC", 12) == Return(1, 5, {})


@pytest.mark.parametrize(
    ("placed", "team"),
    [
        # Weeks 15 to 18 are only four games, so he cannot come back this season.
        (Placement(2026, 15), "KC"),
        (Placement(2026, 10), None),
        (Placement(2025, 10), "KC"),
    ],
)
def test_no_return_without_a_team_or_games_left(placed: Placement, team: str | None) -> None:
    assert expected_return(SCHEDULE, placed, team, 15) is None


def test_a_player_with_no_chance_left_plays_again_with_none() -> None:
    assert Return(1, 5, {}).by_end() == 0.0


def test_the_chance_by_a_week_keeps_the_one_before_a_bye() -> None:
    found = Return(placed=3, earliest=8, chances={8: 0.2, 9: 0.3, 11: 0.4})

    assert [found.by(week) for week in (7, 8, 10, 11, 12)] == pytest.approx(
        [0.0, 0.2, 0.3, 0.4, 0.4]
    )
