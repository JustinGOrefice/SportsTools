"""The chance an NBA team leads by a margin and still loses, as Early Win is valued."""

import math
from statistics import NormalDist

import pytest

from sportstools.promos import early_win
from sportstools.promos.early_win import (
    FEWEST_POINTS,
    HIGHEST_CHANCE,
    LOWEST_CHANCE,
    MOST_POINTS,
    SWING_AT_TEN,
    SWING_PER_POINT,
    in_range,
    lead_and_lose,
    lead_and_lose_at,
    measured,
    swing,
)


def test_an_even_game_is_the_reflection_of_a_path_with_no_drift() -> None:
    # With no drift, a path that reaches the margin ends below 0 as often as it ends
    # beyond twice the margin.
    expected = NormalDist().cdf(-2 * 10 / 19)

    assert lead_and_lose_at(0.5, 10, 19) == pytest.approx(expected)


def test_a_team_loses_after_leading_no_more_often_than_it_loses() -> None:
    for chance in (0.06, 0.2, 0.5, 0.8, 0.94):
        for margin in range(FEWEST_POINTS, MOST_POINTS + 1):
            assert 0.0 < lead_and_lose(chance, margin) < 1.0 - chance


def test_a_larger_lead_is_lost_less_often() -> None:
    chances = [lead_and_lose(0.4, margin) for margin in range(FEWEST_POINTS, MOST_POINTS + 1)]

    assert chances == sorted(chances, reverse=True)


def test_a_wider_swing_loses_more_leads() -> None:
    assert lead_and_lose_at(0.4, 10, 22) > lead_and_lose_at(0.4, 10, 16)


def test_the_chance_rises_and_falls_with_the_team_s_chance_of_winning() -> None:
    # A long underdog seldom leads, and a heavy favourite seldom loses.
    long_shot, middle, favourite = (lead_and_lose(chance, 10) for chance in (0.06, 0.4, 0.94))

    assert middle > long_shot
    assert middle > favourite


def test_a_team_sure_of_the_result_never_leads_and_loses() -> None:
    assert lead_and_lose_at(0.0, 10, 19) == 0.0
    assert lead_and_lose_at(1.0, 10, 19) == 0.0


@pytest.mark.parametrize(
    ("chance", "margin", "spread"),
    [(-0.1, 10, 19), (1.1, 10, 19), (0.5, 0, 19), (0.5, 10, 0), (0.5, -3, 19)],
)
def test_impossible_inputs_are_refused(chance: float, margin: float, spread: float) -> None:
    with pytest.raises(ValueError, match=r"between 0 and 1|more than 0"):
        lead_and_lose_at(chance, margin, spread)


def test_the_swing_is_a_line_in_the_margin() -> None:
    assert swing(10) == pytest.approx(SWING_AT_TEN)
    assert swing(15) == pytest.approx(SWING_AT_TEN + 5 * SWING_PER_POINT)
    assert lead_and_lose(0.4, 15) == pytest.approx(lead_and_lose_at(0.4, 15, swing(15)))


def test_only_whole_margins_in_the_measured_range_are_measured() -> None:
    assert measured(FEWEST_POINTS)
    assert measured(10)
    assert measured(MOST_POINTS)
    assert not measured(FEWEST_POINTS - 1)
    assert not measured(MOST_POINTS + 1)
    assert not measured(10.5)


@pytest.mark.parametrize("margin", [4, 21, 25])
def test_a_margin_not_measured_has_no_figure(margin: int) -> None:
    with pytest.raises(ValueError, match="measured for margins of 5 to 20 points"):
        lead_and_lose(0.4, margin)


def test_only_chances_like_the_teams_measured_are_in_range() -> None:
    assert in_range(LOWEST_CHANCE)
    assert in_range(0.5)
    assert in_range(HIGHEST_CHANCE)
    assert not in_range(LOWEST_CHANCE - 0.001)
    assert not in_range(HIGHEST_CHANCE + 0.001)


def test_the_figures_kept_are_those_the_roadmap_records() -> None:
    # ROADMAP.md, under #189, gives these. A refit changes them there too.
    assert (SWING_AT_TEN, SWING_PER_POINT) == (19.20, -0.124)
    assert early_win.GAMES_MEASURED == 5_879
    assert (FEWEST_POINTS, MOST_POINTS) == (5, 20)
    assert {"basketball_nba"} == early_win.MEASURED_SPORTS


def test_ten_up_for_an_even_game() -> None:
    # A worked figure: at a 50% chance, up by 10 and lost about one game in seven.
    assert lead_and_lose(0.5, 10) == pytest.approx(NormalDist().cdf(-20 / 19.2))
    assert math.isclose(lead_and_lose(0.5, 10), 0.1488, abs_tol=0.0005)
