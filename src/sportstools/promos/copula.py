"""The chance that two linked quantities each land in a range, for same-game parlays.

Every leg of a same-game parlay that the tool lists wins on one of two numbers from the
game: the margin between the teams (a moneyline or a spread) or the points scored (a
total). On each number a leg wins above or below a line, so the legs on one number
together win in a range, and the parlay wins when both numbers land in their ranges.

Each range is given on the scale of chances, from 0 to 1: a leg with a 60% chance of
winning above its line wins from 0.4 to 1. Both numbers are taken as normal once put on
that scale, linked by `link`, their correlation (a Gaussian copula). That keeps the answer
a valid probability for any ranges and any link from -1 to 1: at 0 it is the two chances
multiplied, and at 1 or -1 the most or the least the two can share.
"""

import math
from collections.abc import Sequence
from statistics import NormalDist

_NORMAL = NormalDist()

# Gauss-Legendre points and weights for half of [-1, 1], from Genz's BVNU, in three sizes:
# the stronger the link, the more points the integral needs.
_POINTS = (
    (0.9324695142031522, 0.6612093864662647, 0.2386191860831970),
    (
        0.9815606342467191,
        0.9041172563704750,
        0.7699026741943050,
        0.5873179542866171,
        0.3678314989981802,
        0.1252334085114692,
    ),
    (
        0.9931285991850949,
        0.9639719272779138,
        0.9122344282513259,
        0.8391169718222188,
        0.7463319064601508,
        0.6360536807265150,
        0.5108670019508271,
        0.3737060887154196,
        0.2277858511416451,
        0.07652652113349733,
    ),
)
_WEIGHTS = (
    (0.1713244923791705, 0.3607615730481384, 0.4679139345726904),
    (
        0.04717533638651177,
        0.1069393259953183,
        0.1600783285433464,
        0.2031674267230659,
        0.2334925365383547,
        0.2491470458134029,
    ),
    (
        0.01761400713915212,
        0.04060142980038694,
        0.06267204833410906,
        0.08327674157670475,
        0.1019301198172404,
        0.1181945319615184,
        0.1316886384491766,
        0.1420961093183821,
        0.1491729864726037,
        0.1527533871307259,
    ),
)

# Below this strength of link the first formula is accurate, and above it the second.
_WEAK, _MIDDLE, _STRONG = 0.3, 0.75, 0.925


def rectangle(first: tuple[float, float], second: tuple[float, float], link: float) -> float:
    """The chance that the first number lands in `first` and the second in `second`.

    Each range is a pair (low, high) on the scale of chances, inside [0, 1]. `link` is
    the correlation of the two numbers on the normal scale, kept inside [-1, 1].
    """
    (low_a, high_a), (low_b, high_b) = first, second
    if high_a <= low_a or high_b <= low_b:
        return 0.0
    if link == 0.0:
        return (high_a - low_a) * (high_b - low_b)
    link = min(max(link, -1.0), 1.0)
    a, b = _normal(low_a), _normal(high_a)
    c, d = _normal(low_b), _normal(high_b)
    chance = above(a, c, link) - above(a, d, link) - above(b, c, link) + above(b, d, link)
    return min(max(chance, 0.0), high_a - low_a, high_b - low_b)


def _normal(chance: float) -> float:
    """The point of a standard normal below which `chance` of it lies."""
    if chance <= 0.0:
        return -math.inf
    if chance >= 1.0:
        return math.inf
    return _NORMAL.inv_cdf(chance)


def _below(point: float) -> float:
    return _NORMAL.cdf(point)


def above(h: float, k: float, link: float) -> float:
    """The chance that two standard normals with correlation `link` are above h and k.

    Genz's BVNU (Drezner and Wesolowsky's method), accurate to about 1e-15.
    """
    edge = _edge(h, k, link)
    if edge is not None:
        return edge
    size = 0 if abs(link) < _WEAK else 1 if abs(link) < _MIDDLE else 2
    points, weights = _POINTS[size], _WEIGHTS[size]
    hk = h * k
    if abs(link) < _STRONG:
        half = (h * h + k * k) / 2.0
        angle = math.asin(link)
        total = 0.0
        for point, weight in zip(points, weights, strict=True):
            for sign in (-1.0, 1.0):
                sine = math.sin(angle * (1.0 + sign * point) / 2.0)
                total += weight * math.exp((sine * hk - half) / (1.0 - sine * sine))
        return total * angle / (4.0 * math.pi) + _below(-h) * _below(-k)
    return _strong(h, k, link, points, weights)


def _edge(h: float, k: float, link: float) -> float | None:
    """`above` where a point is infinite or the link is whole, or None elsewhere."""
    if math.inf in (h, k):
        return 0.0
    if h == -math.inf:
        return 1.0 if k == -math.inf else _below(-k)
    if k == -math.inf:
        return _below(-h)
    if link >= 1.0:
        return _below(-max(h, k))
    if link <= -1.0:
        return max(0.0, _below(-h) - _below(k))
    return None


def _strong(
    h: float, k: float, link: float, points: tuple[float, ...], weights: tuple[float, ...]
) -> float:
    """`above` for a link near 1 or -1, where the first formula loses accuracy."""
    if link < 0.0:
        k = -k
    hk = h * k
    gap = (1.0 - link) * (1.0 + link)
    root = math.sqrt(gap)
    squared = (h - k) ** 2
    c = (4.0 - hk) / 8.0
    d = (12.0 - hk) / 16.0
    total = (
        root
        * math.exp(-(squared / gap + hk) / 2.0)
        * (1.0 - c * (squared - gap) * (1.0 - d * squared / 5.0) / 3.0 + c * d * gap * gap / 5.0)
    )
    if hk > -160.0:  # noqa: PLR2004 - Genz's bound, past which the term underflows
        b = math.sqrt(squared)
        total -= (
            math.exp(-hk / 2.0)
            * math.sqrt(2.0 * math.pi)
            * _below(-b / root)
            * b
            * (1.0 - c * squared * (1.0 - d * squared / 5.0) / 3.0)
        )
    half = root / 2.0
    for point, weight in zip(points, weights, strict=True):
        for sign in (-1.0, 1.0):
            x = (half * (sign * point + 1.0)) ** 2
            r = math.sqrt(1.0 - x)
            total += (
                half
                * weight
                * (
                    math.exp(-squared / (2.0 * x) - hk / (1.0 + r)) / r
                    - math.exp(-(squared / x + hk) / 2.0) * (1.0 + c * x * (1.0 + d * x))
                )
            )
    total = -total / (2.0 * math.pi)
    if link > 0.0:
        return total + _below(-max(h, k))
    if h >= k:
        return -total
    between = _below(k) - _below(h) if h < 0.0 else _below(-h) - _below(-k)
    return between - total


# Gauss-Legendre points on [0, 1] for `below_all`, which integrates one number out at a
# time. Checked against a far finer integral in tests/promos/test_copula.py. Each number
# past two multiplies the work by the points, so a rough answer, to rank many parlays,
# takes fewer. For five numbers it is about forty times as fast, and on the tests' made-up
# cases within 2% of the full answer wherever that is 1% or more.
_NODES = 16
_ROUGH_NODES = 4


# Points on [0, 1], and their weights.
Grid = tuple[tuple[float, ...], tuple[float, ...]]


def _legendre(count: int) -> Grid:
    """Gauss-Legendre points and weights for [0, 1], found by Newton's method."""
    points, weights = [], []
    for index in range(1, count + 1):
        x = math.cos(math.pi * (index - 0.25) / (count + 0.5))
        for _ in range(100):
            before, value = 0.0, 1.0
            for degree in range(1, count + 1):
                before, value = (
                    value,
                    ((2 * degree - 1) * x * value - (degree - 1) * before) / degree,
                )
            slope = count * (x * value - before) / (x * x - 1.0)
            step = value / slope
            x -= step
            if abs(step) < 1e-15:  # noqa: PLR2004 - as close as a float holds
                break
        points.append((1.0 - x) / 2.0)
        weights.append(1.0 / ((1.0 - x * x) * slope * slope))
    return tuple(points), tuple(weights)


_GRID = _legendre(_NODES)
_ROUGH_GRID = _legendre(_ROUGH_NODES)


def positive_definite(links: Sequence[Sequence[float]]) -> bool:
    """Whether links, each pair's correlation, can all hold at once.

    Links measured a pair at a time need not fit together: three numbers cannot each go
    strongly with the next and strongly against the first. A Cholesky factorization
    finds out.
    """
    size = len(links)
    lower = [[0.0] * size for _ in range(size)]
    for row in range(size):
        for column in range(row + 1):
            total = links[row][column] if row != column else 1.0
            total -= sum(lower[row][k] * lower[column][k] for k in range(column))
            if row == column:
                if total <= _SINGULAR:
                    return False
                lower[row][row] = math.sqrt(total)
            else:
                lower[row][column] = total / lower[column][column]
    return True


# How far from whole a set of links has to stay to count as positive definite.
_SINGULAR = 1e-9


def below_all(
    chances: Sequence[float], links: Sequence[Sequence[float]], *, rough: bool = False
) -> float:
    """The chance that several linked numbers each land below the point giving its chance.

    Each number is normal once put on the scale of chances, and `links[i][j]` is the
    correlation of the i-th and the j-th (a Gaussian copula), so a leg that wins below
    its line with chance p is one entry. A leg won above its line is the same leg with
    its links turned over. At no link it is the chances multiplied; for two it is
    `rectangle` from 0.

    Above two, one number is integrated out: for each value it may take, the others are
    normal again, with their points moved and their links what is left once it is known.
    `rough` integrates on fewer points, for ranking many parlays before working out the
    best in full. Raises ValueError for links that cannot hold together: see
    `positive_definite`.
    """
    if len(chances) != len(links) or any(len(row) != len(links) for row in links):
        raise ValueError("give a link for every pair of numbers")
    if not positive_definite(links):
        raise ValueError("these links cannot all hold at once")
    grid = _ROUGH_GRID if rough else _GRID
    return min(max(_orthant([_normal(chance) for chance in chances], links, grid), 0.0), 1.0)


def _orthant(points: Sequence[float], links: Sequence[Sequence[float]], grid: Grid) -> float:
    """The chance that standard normals with these correlations are each below its point,
    integrating out one at a time on `grid`'s points and weights."""
    if -math.inf in points:
        return 0.0
    kept = [index for index, point in enumerate(points) if point != math.inf]
    if len(kept) == 0:
        return 1.0
    if len(kept) == 1:
        return _below(points[kept[0]])
    if len(kept) == 2:  # noqa: PLR2004 - two numbers have their own formula
        first, second = kept
        return above(-points[first], -points[second], links[first][second])
    # The number with the smallest chance goes first: its range is the shortest to
    # integrate over, and the others are most nearly settled once it is known.
    pivot = min(kept, key=lambda index: points[index])
    rest = [index for index in kept if index != pivot]
    leaning = [links[pivot][index] for index in rest]
    spread = [math.sqrt(1.0 - lean * lean) for lean in leaning]
    left = [
        [
            1.0
            if a == b
            else (links[rest[a]][rest[b]] - leaning[a] * leaning[b]) / (spread[a] * spread[b])
            for b in range(len(rest))
        ]
        for a in range(len(rest))
    ]
    # The pivot is integrated on the scale of chances, from 0 to its own chance.
    top = _below(points[pivot])
    total = 0.0
    for node, weight in zip(*grid, strict=True):
        value = _NORMAL.inv_cdf(top * node)
        moved = [
            (points[index] - lean * value) / root
            for index, lean, root in zip(rest, leaning, spread, strict=True)
        ]
        total += weight * _orthant(moved, left, grid)
    return total * top
