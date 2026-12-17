import pytest

from sportstools.sleeper.models import NflState, Player
from sportstools.weekly import season_ages, week_over


def state(season: str = "2026", week: int = 15) -> NflState:
    return NflState(season=season, season_type="regular", week=week)


@pytest.mark.parametrize("week", [15, 16, 18])
def test_this_week_and_the_later_ones_are_not_over(week: int) -> None:
    assert week_over(state(), 2026, week) is None


def test_an_earlier_week_is_over_and_the_review_grades_it() -> None:
    assert week_over(state(), 2026, 14) == (
        "week 14 of 2026 is over. Each lineup is read as it is set now, so only week 15 and "
        "later can be looked at. `sportstools review --week 14` grades the lineup you set in "
        "week 14."
    )


def test_every_week_of_an_earlier_season_is_over() -> None:
    expected = (
        "the 2025 season is over. Each lineup is read as it is set now, so only this season "
        "can be looked at. `sportstools review --season 2025` grades the lineups you set in it."
    )

    assert week_over(state(), 2025, 15) == expected
    assert week_over(state(), 2025, 18) == expected


def test_a_later_season_is_not_over() -> None:
    """In the offseason Sleeper's leagues run a season ahead of its calendar."""
    assert week_over(state(season="2026", week=0), 2027, 1) is None


def test_ages_are_taken_as_the_season_started_from_the_birth_date() -> None:
    """The age curves are indexed by the age on 1 September, so a birthday since then
    does not move a player on a year, as Sleeper's age today does."""
    players = {
        "1": Player(player_id="1", age=30, birth_date="1996-10-01"),
        "2": Player(player_id="2", age=30, birth_date="1996-08-01"),
        "3": Player(player_id="3", age=24, birth_date=""),
        "4": Player(player_id="4", age=None, birth_date=None),
    }

    assert season_ages(players, 2026) == {"1": 29, "2": 30, "3": 24}


def test_an_age_too_young_to_be_right_is_left_out() -> None:
    players = {
        "1": Player(player_id="1", age=None, birth_date="2026-01-01"),
        "2": Player(player_id="2", age=-3, birth_date=None),
        "3": Player(player_id="3", age=None, birth_date="2008-08-31"),
    }

    assert season_ages(players, 2026) == {"3": 18}
