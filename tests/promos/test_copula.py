"""The chance that two linked numbers each land in a range."""

import math
import random
from statistics import NormalDist

import pytest

from sportstools.promos import copula
from sportstools.promos.copula import above, below_all, positive_definite, rectangle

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


def evenly(count: int, link: float) -> list[list[float]]:
    return [[1.0 if row == column else link for column in range(count)] for row in range(count)]


@pytest.mark.parametrize(("count", "expected"), [(3, 1 / 4), (4, 1 / 5)])
def test_several_numbers_below_their_middles_at_a_half_link(count: int, expected: float) -> None:
    # Numbers that go together by a half each fall in order at random, so all three are
    # below their middles a quarter of the time and all four a fifth.
    assert below_all([0.5] * count, evenly(count, 0.5)) == pytest.approx(expected, abs=1e-4)


def test_three_numbers_below_their_middles_follow_the_arcsine_law() -> None:
    links = [[1.0, 0.3, -0.4], [0.3, 1.0, 0.6], [-0.4, 0.6, 1.0]]
    expected = 1 / 8 + (math.asin(0.3) + math.asin(-0.4) + math.asin(0.6)) / (4 * math.pi)

    assert below_all([0.5] * 3, links) == pytest.approx(expected, abs=1e-4)


def test_unlinked_numbers_multiply() -> None:
    assert below_all([0.3, 0.6, 0.5, 0.8], evenly(4, 0.0)) == pytest.approx(0.072, abs=1e-6)


def test_two_numbers_are_the_rectangle_from_nothing() -> None:
    links = [[1.0, 0.4], [0.4, 1.0]]

    assert below_all([0.3, 0.7], links) == pytest.approx(rectangle((0.0, 0.3), (0.0, 0.7), 0.4))
    assert below_all([0.3], [[1.0]]) == pytest.approx(0.3)


def test_a_certain_number_drops_out_and_an_impossible_one_ends_it() -> None:
    links = [[1.0, 0.4, 0.2], [0.4, 1.0, 0.3], [0.2, 0.3, 1.0]]

    certain = below_all([0.3, 0.7, 1.0], links)
    assert certain == pytest.approx(rectangle((0.0, 0.3), (0.0, 0.7), 0.4))
    assert below_all([0.3, 0.0, 0.5], links) == 0.0
    assert below_all([1.0, 1.0, 1.0], links) == 1.0


def test_several_numbers_match_a_far_finer_integral(monkeypatch: pytest.MonkeyPatch) -> None:
    rng = random.Random(126)  # noqa: S311 - made-up cases to check, not a secret
    cases = []
    while len(cases) < 60:
        count = rng.choice((3, 4))
        links = evenly(count, 0.0)
        for row in range(count):
            for column in range(row):
                links[row][column] = links[column][row] = rng.uniform(-0.9, 0.9)
        if positive_definite(links):
            cases.append(([rng.uniform(0.2, 0.8) for _ in range(count)], links))
    found = [below_all(chances, links) for chances, links in cases]
    monkeypatch.setattr(copula, "_GRID", copula._legendre(60))

    for value, (chances, links) in zip(found, cases, strict=True):
        assert value == pytest.approx(below_all(chances, links), rel=3e-3)


def five_numbers(count: int) -> list[tuple[list[float], list[list[float]]]]:
    """Made-up chances and links for five numbers, links up to 0.9 either way."""
    rng = random.Random(5)  # noqa: S311 - made-up cases to check, not a secret
    cases = []
    while len(cases) < count:
        links = evenly(5, 0.0)
        for row in range(5):
            for column in range(row):
                links[row][column] = links[column][row] = rng.uniform(-0.9, 0.9)
        if positive_definite(links):
            cases.append(([rng.uniform(0.2, 0.8) for _ in range(5)], links))
    return cases


def test_five_numbers_match_a_finer_integral(monkeypatch: pytest.MonkeyPatch) -> None:
    cases = five_numbers(6)
    found = [below_all(chances, links) for chances, links in cases]
    monkeypatch.setattr(copula, "_GRID", copula._legendre(24))

    for value, (chances, links) in zip(found, cases, strict=True):
        assert value == pytest.approx(below_all(chances, links), rel=3e-3)


def test_a_rough_answer_is_near_the_full_one_where_it_matters() -> None:
    near = 0
    for chances, links in five_numbers(60):
        full = below_all(chances, links)
        rough = below_all(chances, links, rough=True)
        if full >= 0.01:
            near += 1
            assert rough == pytest.approx(full, rel=0.02)
        assert rough == pytest.approx(full, abs=2e-3)

    assert near > 30


def test_links_that_cannot_hold_together_are_refused() -> None:
    links = [[1.0, 0.9, -0.9], [0.9, 1.0, 0.9], [-0.9, 0.9, 1.0]]

    assert not positive_definite(links)
    assert positive_definite(evenly(4, 0.5))
    with pytest.raises(ValueError, match="cannot all hold"):
        below_all([0.5] * 3, links)
    with pytest.raises(ValueError, match="every pair"):
        below_all([0.5, 0.5], evenly(3, 0.0))


def test_the_integral_points_are_exact_for_a_polynomial() -> None:
    points, weights = copula._legendre(16)

    assert sum(weights) == pytest.approx(1.0, abs=1e-14)
    assert sum(w * x**9 for x, w in zip(points, weights, strict=True)) == pytest.approx(0.1)
    assert all(0.0 < x < 1.0 for x in points)
