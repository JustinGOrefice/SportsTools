"""The chance an NBA player leads a night in points, rebounds and assists, and a share of the
pool when he does, as King of the Court is valued."""

import math
import random
from statistics import NormalDist

import pytest

from sportstools.promos import night_leader
from sportstools.promos.night_leader import expected_from, lead_chances, share, spread


def test_the_spread_grows_with_the_figure_expected() -> None:
    fixed, each_point = night_leader.VARIANCE, night_leader.VARIANCE_PER_POINT
    assert spread(0.0) == pytest.approx(math.sqrt(fixed))
    assert spread(40.0) == pytest.approx(math.sqrt(fixed + 40 * each_point))
    with pytest.raises(ValueError, match="0 or more"):
        spread(-1.0)


@pytest.mark.parametrize("point", [12.5, 30.5, 48.5])
@pytest.mark.parametrize("over", [0.3, 0.45, 0.5, 0.55, 0.7])
def test_the_figure_expected_gives_the_line_its_chance_back(point: float, over: float) -> None:
    figure = expected_from(point, over)

    assert 1.0 - NormalDist(figure, spread(figure)).cdf(point) == pytest.approx(over)


def test_an_even_line_is_the_figure_expected_and_a_lean_moves_it() -> None:
    assert expected_from(40.5, 0.5) == pytest.approx(40.5)
    assert expected_from(40.5, 0.4) < 40.5 < expected_from(40.5, 0.6)


@pytest.mark.parametrize("over", [0.0, 1.0, -0.2])
def test_a_chance_of_going_over_that_cannot_be_is_refused(over: float) -> None:
    with pytest.raises(ValueError, match="between 0 and 1"):
        expected_from(30.5, over)


def test_the_chances_of_leading_add_up_to_one() -> None:
    for figures in ([45.0], [45.0, 20.0], [50.0, 41.0, 41.0, 33.0, *[18.0] * 60]):
        assert sum(lead_chances(figures)) == pytest.approx(1.0, abs=1e-3)
    assert lead_chances([]) == []


def test_two_players_go_by_the_chance_one_finishes_above_the_other() -> None:
    ahead, behind = lead_chances([45.0, 38.0])
    apart = NormalDist(7.0, math.hypot(spread(45.0), spread(38.0)))

    assert ahead == pytest.approx(1.0 - apart.cdf(0.0), abs=1e-3)
    assert behind == pytest.approx(apart.cdf(0.0), abs=1e-3)


def test_players_expected_to_have_the_same_lead_as_often() -> None:
    first, second, third = lead_chances([40.0, 30.0, 40.0])

    assert first == pytest.approx(third)
    assert second < first


def test_the_chances_match_nights_played_out_at_random() -> None:
    figures = [48.0, 44.0, 40.0, 36.0, *[25.0] * 20]
    draw = random.Random(190)  # noqa: S311 - made-up nights, not a secret
    nights = 20_000
    led = [0] * len(figures)
    for _ in range(nights):
        had = [draw.gauss(figure, spread(figure)) for figure in figures]
        led[had.index(max(had))] += 1

    for chance, times in zip(lead_chances(figures)[:4], led[:4], strict=True):
        # Four standard errors of a count over that many nights.
        assert times / nights == pytest.approx(
            chance, abs=4 * math.sqrt(chance * (1 - chance) / nights)
        )


def test_a_share_is_smaller_the_likelier_the_leader() -> None:
    assert share(1_000_000, 80_000, 0.25) == pytest.approx(50.0)
    assert share(1_000_000, 80_000, 0.05) == pytest.approx(250.0)
    # Backed as often as he leads, every player is worth the same on average.
    assert 0.25 * share(1_000_000, 80_000, 0.25) == pytest.approx(
        0.05 * share(1_000_000, 80_000, 0.05)
    )


def test_no_share_is_more_than_the_pool() -> None:
    assert share(1_000, 10, 0.05) == 1_000


@pytest.mark.parametrize(
    ("pool", "entrants", "chance", "says"),
    [(0, 10, 0.5, "more than 0"), (10, 0, 0.5, "more than 0"), (10, 10, 0.0, "at most 1")],
)
def test_a_share_that_cannot_be_is_refused(
    pool: float, entrants: float, chance: float, says: str
) -> None:
    with pytest.raises(ValueError, match=says):
        share(pool, entrants, chance)
