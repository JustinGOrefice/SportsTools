"""The chance that two linked numbers each land in a range."""

import math
from statistics import NormalDist

import pytest

from sportstools.promos.copula import above, rectangle

NORMAL = NormalDist()


def by_hand(h: float, k: float, link: float, steps: int = 4000) -> float:
    """`above` by Simpson's rule over the first number, to check it against."""
    spread = math.sqrt(1.0 - link * link)
    top = 10.0
    width = (top - h) / steps
    total = 0.0
    for step in range(steps + 1):
        x = h + step * width
        weight = 1 if step in (0, steps) else 4 if step % 2 else 2
        total += weight * NORMAL.pdf(x) * (1.0 - NORMAL.cdf((k - link * x) / spread))
    return total * width / 3.0


@pytest.mark.parametrize("link", [-0.99, -0.95, -0.8, -0.5, -0.1, 0.0, 0.1, 0.5, 0.8, 0.95, 0.99])
def test_both_above_their_middles_is_a_quarter_and_asin_of_the_link_over_two_pi(
    link: float,
) -> None:
    assert above(0.0, 0.0, link) == pytest.approx(0.25 + math.asin(link) / (2.0 * math.pi))


@pytest.mark.parametrize(
    ("h", "k", "link"),
    [
        (0.3, -0.7, 0.4),
        (-1.2, 0.5, -0.6),
        (0.8, 1.1, 0.93),
        (-0.4, 0.9, -0.97),
        (-0.4, -0.9, -0.97),
        (1.5, -1.5, -0.95),
        (0.2, 0.2, 0.2),
        (-2.0, 1.0, 0.7),
    ],
)
def test_above_matches_the_integral_worked_by_hand(h: float, k: float, link: float) -> None:
    assert above(h, k, link) == pytest.approx(by_hand(h, k, link), abs=1e-9)


def test_an_endless_or_whole_case_is_worked_out_directly() -> None:
    assert above(math.inf, 0.0, 0.3) == 0.0
    assert above(-math.inf, -math.inf, 0.3) == 1.0
    assert above(-math.inf, 1.0, 0.3) == pytest.approx(NORMAL.cdf(-1.0))
    assert above(1.0, -math.inf, 0.3) == pytest.approx(NORMAL.cdf(-1.0))
    assert above(0.5, -0.5, 1.0) == pytest.approx(NORMAL.cdf(-0.5))
    assert above(0.5, -0.5, -1.0) == 0.0
    assert above(-0.5, -0.5, -1.0) == pytest.approx(NORMAL.cdf(0.5) - NORMAL.cdf(-0.5))


def test_unlinked_ranges_multiply() -> None:
    assert rectangle((0.2, 0.7), (0.4, 1.0), 0.0) == pytest.approx(0.5 * 0.6)


def test_a_link_moves_the_chance_toward_what_the_ranges_share() -> None:
    apart = 0.5 * 0.5
    assert rectangle((0.5, 1.0), (0.5, 1.0), 0.3) > apart
    assert rectangle((0.5, 1.0), (0.0, 0.5), 0.3) < apart
    assert rectangle((0.5, 1.0), (0.5, 1.0), 0.3) == pytest.approx(
        0.25 + math.asin(0.3) / (2.0 * math.pi)
    )


def test_a_whole_link_gives_the_most_or_the_least_two_ranges_can_share() -> None:
    # At 1 the two numbers are one, so the chance is where the ranges overlap; at -1 one
    # is the other turned over.
    assert rectangle((0.1, 1.0), (0.0, 0.3), 1.0) == pytest.approx(0.2)
    assert rectangle((0.1, 1.0), (0.7, 1.0), -1.0) == pytest.approx(0.2)
    assert rectangle((0.1, 1.0), (0.0, 0.3), 5.0) == pytest.approx(0.2)
    assert rectangle((0.5, 1.0), (0.0, 0.4), 1.0) == 0.0


def test_a_middle_range_stays_inside_what_it_can_be() -> None:
    for link in (-0.9, -0.4, 0.4, 0.9):
        found = rectangle((0.3, 0.45), (0.2, 0.9), link)
        assert 0.0 <= found <= 0.15


def test_an_empty_range_never_happens() -> None:
    assert rectangle((0.5, 0.5), (0.0, 1.0), 0.2) == 0.0
    assert rectangle((0.0, 1.0), (0.6, 0.4), 0.2) == 0.0
