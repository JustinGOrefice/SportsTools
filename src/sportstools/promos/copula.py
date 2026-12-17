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
