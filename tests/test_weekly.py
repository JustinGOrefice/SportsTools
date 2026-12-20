from dataclasses import replace
from datetime import UTC, datetime

import pytest

from sportstools.projections.models import Placement, Schedule
from sportstools.projections.outlook import Projector
from sportstools.sleeper.lineup import fetch_leagues
from sportstools.sleeper.models import NflState, Player
from sportstools.weekly import PastWeek, Week, returning, season_ages, week_over
from tests.fakes import FakeSleeper, game, standard_dataset


def state(season: str = "2026", week: int = 15) -> NflState:
    return NflState(season=season, season_type="regular", week=week)


@pytest.mark.parametrize("week", [15, 16, 18])
def test_this_week_and_the_later_ones_are_not_over(week: int) -> None:
    assert week_over(state(), 2026, week) is None


def test_an_earlier_week_is_over_and_the_review_grades_it() -> None:
    over = week_over(state(), 2026, 14)

    assert over is not None
    assert (over.season, over.week) == (2026, 14)
    assert over.reason == (
        "week 14 of 2026 is over. Each lineup is read as it is set now, so only week 15 and "
        "later can be looked at."
    )
    # The command line says how to look back at it. A page links to its review instead.
    assert over.review == "`sportstools review --week 14` grades the lineup you set in week 14."


def test_every_week_of_an_earlier_season_is_over() -> None:
    expected = PastWeek(
        2025,
        None,
        "the 2025 season is over. Each lineup is read as it is set now, so only this season "
        "can be looked at.",
    )

    assert week_over(state(), 2025, 15) == expected
    assert week_over(state(), 2025, 18) == expected
    assert expected.review == (
        "`sportstools review --season 2025` grades the lineups you set in it."
    )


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


def test_free_agents_on_injured_reserve_this_season_get_their_return(
    sleeper: FakeSleeper,
) -> None:
    # SEA plays every week but 15, through week 18.
    schedule = Schedule(
        [game(week, "SEA", "NYJ") for week in range(1, 19) if week != 15]
        + [game(week, "MIA", "BUF") for week in range(1, 19)]
    )
    dataset = replace(
        standard_dataset(),
        schedule=schedule,
        reserve={
            # Hurt Runner (SEA), listed IR, went on injured reserve in week 11.
            "107": Placement(2026, 11),
            # On injured reserve last season: nothing to say about this one.
            "106": Placement(2025, 11),
            # Not listed IR by Sleeper, whatever the rosters say.
            "103": Placement(2026, 11),
            # Without an NFL team, so without games to come back for.
            "110": Placement(2026, 11),
        },
    )
    with sleeper.client() as client:
        user, _, _ = fetch_leagues(client, "test_manager")
        players = client.players()
        for player_id in ("106", "110"):
            players[player_id] = players[player_id].model_copy(update={"injury_status": "IR"})
        context = Week(
            client, user, Projector(dataset), players, 2026, 15, datetime(2026, 12, 18, tzinfo=UTC)
        )

        found = returning(context, ["107", "106", "103", "110", "108", "999"])

    assert list(found) == ["107"]
    # SEA's games in weeks 11 to 14 are the four he misses.
    assert (found["107"].placed, found["107"].earliest) == (11, 16)
    assert found["107"].chances[16] == pytest.approx(0.19)
