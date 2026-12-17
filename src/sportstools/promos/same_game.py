"""Same-game parlays to check at the book, for a parlay boost.

A book sets its own price for several outcomes of one game in one bet, and no provider
the tool reads shows it. So the tool cannot pick the best same-game parlay. What it can do
is work out the fair chance that outcomes from one game all win, and from that the
shortest price the book could offer that is still worth taking with the boost. The owner
looks the parlays up in the book's app, and `check` says whether the price the app offers
clears that mark.

Two legs are a game's side (its moneyline or its spread) with its total, or a team's
moneyline with a half-point spread. Three are its moneyline, a half-point spread and its
total. Two legs may also be, for a parlay boost that names prop markets, a player prop
with its game's total or a side, linked as `PROP_LINKS` measured, or two props of one
game, linked as `PROP_PAIR_LINKS` measured. Only the NFL is covered, where each was checked
against what happened. ROADMAP.md, Phase 5, has the measurements.

Every leg is won on one of two numbers from the game: the margin between the teams, for
a moneyline or a spread, or the points scored, for a total. Legs on the margin are
decided by one number, so a team's moneyline with its own spread wins as the spread does,
and a favourite's moneyline with the underdog's spread wins only when the favourite wins
by less than the points. The margin and the points are linked by `SIDE_TOTAL_LINK`.
`copula.rectangle` puts the two together.
"""

import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from itertools import product

from sportstools.odds.consensus import family
from sportstools.odds.models import FEATURED_MARKETS, MONEYLINE, SPREADS, TOTALS, Event
from sportstools.odds.the_odds_api import NFL
from sportstools.promos import copula, valuation
from sportstools.promos.legs import Leg
from sportstools.promos.models import ParlayBoost
from sportstools.promos.players import Players, name_key

# How a game's margin, from the favourite's side, and its total points go together: their
# correlation once each is put on the normal scale (a Gaussian copula), counted from
# whether the legs on each won or lost. Measured on nflverse's NFL schedules. For a side
# with the total, 1999 to 2025: the correlation of the two counted as won or lost is
# 0.004 ± 0.012 for the favourite covering with the over, across 6,947 games, and 0.006 ±
# 0.012 for the favourite winning with the over, across 7,125, which neither band of
# spreads nor third of those seasons moves from 0. For the moneyline, the spread and the
# total together, 2006 to 2025, fitted on 2006 to 2015 and checked on 2016 to 2025: see
# ROADMAP.md. Both count the two as unlinked, so the legs on the margin and the legs on
# the points multiply. `scripts/same_game_link.py` and `scripts/same_game_three_legs.py`
# measure it again.
SIDE_TOTAL_LINK = 0.0

# The sports the parlays were checked in. A promotion for any other gets none.
MEASURED_SPORTS = frozenset({NFL})

# How many parlays of each size to show, each from a different game, so that a game the
# book will not combine leaves others to try.
SHOWN = 3

SIDES = frozenset({MONEYLINE, SPREADS})

# The markets a same-game parlay of each size is built from, one leg from each: two legs
# of one market on one game either cannot both win or repeat each other. So three is the
# most these markets give.
BUILDS: dict[int, tuple[tuple[str, ...], ...]] = {
    2: ((MONEYLINE, TOTALS), (SPREADS, TOTALS), (MONEYLINE, SPREADS)),
    3: ((MONEYLINE, SPREADS, TOTALS),),
}

# How each player prop goes with its game, as the latent link `latent_joint` takes: with
# the over, and with the player's own team covering the spread or winning outright, each
# from the prop's over (or, for an anytime touchdown, its "Yes"). Measured on nflverse's
# player stats and schedules for 2006 to 2025 by `scripts/prop_link.py`, against the line
# a book would most likely set, the middle of the player's other games that season. Each
# link held on the seasons from 2018 on when fitted on the ones before. One within two
# standard errors of nothing, or that the held-out seasons agreed with less than with no
# link, is 0. ROADMAP.md, Phase 5, has the figures.
PROP_LINKS: Mapping[str, Mapping[str, float]] = {
    "player_pass_yds": {TOTALS: 0.336, SPREADS: 0.0, MONEYLINE: 0.0},
    "player_pass_attempts": {TOTALS: 0.093, SPREADS: -0.307, MONEYLINE: -0.324},
    "player_pass_completions": {TOTALS: 0.172, SPREADS: -0.127, MONEYLINE: -0.136},
    "player_pass_tds": {TOTALS: 0.468, SPREADS: 0.263, MONEYLINE: 0.214},
    "player_rush_yds": {TOTALS: 0.060, SPREADS: 0.323, MONEYLINE: 0.329},
    "player_rush_attempts": {TOTALS: 0.0, SPREADS: 0.406, MONEYLINE: 0.421},
    "player_reception_yds": {TOTALS: 0.154, SPREADS: 0.022, MONEYLINE: 0.027},
    "player_receptions": {TOTALS: 0.096, SPREADS: -0.060, MONEYLINE: -0.053},
    "player_anytime_td": {TOTALS: 0.253, SPREADS: 0.201, MONEYLINE: 0.222},
}

# The positions each prop's link was measured for. A quarterback's rushing yards, say,
# were not, so their rushing props are not paired.
_PASSER = frozenset({"QB"})
_CATCHERS = frozenset({"WR", "TE", "RB"})
PROP_POSITIONS: Mapping[str, frozenset[str]] = {
    "player_pass_yds": _PASSER,
    "player_pass_attempts": _PASSER,
    "player_pass_completions": _PASSER,
    "player_pass_tds": _PASSER,
    "player_rush_yds": frozenset({"RB"}),
    "player_rush_attempts": frozenset({"RB"}),
    "player_reception_yds": _CATCHERS,
    "player_receptions": _CATCHERS,
    "player_anytime_td": _CATCHERS,
}

# How two players' props in one game stand: the same player's, teammates' or opponents'.
SAME_PLAYER = "same player"
TEAMMATES = "teammates"
OPPONENTS = "opponents"

# How two player props from one game go together, as the latent link `latent_joint` takes,
# from both overs, by the two markets in order and how the players stand. Measured on
# nflverse's player stats and schedules for 2006 to 2025 by `scripts/prop_pair_link.py`,
# with each prop's line set as `PROP_LINKS`' are. Each held on the seasons from 2018 on
# when fitted on the ones before. One within two standard errors of nothing, or that the
# held-out seasons agreed with less than with no link, is 0. A pair that is not here, such
# as two lines of one player's market or a pair with too few games to measure, is not
# paired. ROADMAP.md, Phase 5, has the figures.
PROP_PAIR_LINKS: Mapping[tuple[str, str, str], float] = {
    ("player_anytime_td", "player_anytime_td", OPPONENTS): 0.000,
    ("player_anytime_td", "player_pass_attempts", OPPONENTS): 0.114,
    ("player_anytime_td", "player_pass_completions", OPPONENTS): 0.084,
    ("player_anytime_td", "player_pass_tds", OPPONENTS): 0.055,
    ("player_anytime_td", "player_pass_yds", OPPONENTS): 0.078,
    ("player_anytime_td", "player_reception_yds", OPPONENTS): 0.032,
    ("player_anytime_td", "player_receptions", OPPONENTS): 0.039,
    ("player_anytime_td", "player_rush_attempts", OPPONENTS): -0.092,
    ("player_anytime_td", "player_rush_yds", OPPONENTS): -0.067,
    ("player_pass_attempts", "player_pass_attempts", OPPONENTS): -0.130,
    ("player_pass_attempts", "player_pass_completions", OPPONENTS): -0.112,
    ("player_pass_attempts", "player_pass_tds", OPPONENTS): 0.153,
    ("player_pass_attempts", "player_pass_yds", OPPONENTS): 0.000,
    ("player_pass_attempts", "player_reception_yds", OPPONENTS): 0.000,
    ("player_pass_attempts", "player_receptions", OPPONENTS): -0.044,
    ("player_pass_attempts", "player_rush_attempts", OPPONENTS): 0.079,
    ("player_pass_attempts", "player_rush_yds", OPPONENTS): 0.073,
    ("player_pass_completions", "player_pass_completions", OPPONENTS): -0.087,
    ("player_pass_completions", "player_pass_tds", OPPONENTS): 0.158,
    ("player_pass_completions", "player_pass_yds", OPPONENTS): 0.000,
    ("player_pass_completions", "player_reception_yds", OPPONENTS): 0.000,
    ("player_pass_completions", "player_receptions", OPPONENTS): -0.032,
    ("player_pass_completions", "player_rush_attempts", OPPONENTS): 0.000,
    ("player_pass_completions", "player_rush_yds", OPPONENTS): 0.000,
    ("player_pass_tds", "player_pass_tds", OPPONENTS): 0.117,
    ("player_pass_tds", "player_pass_yds", OPPONENTS): 0.175,
    ("player_pass_tds", "player_reception_yds", OPPONENTS): 0.072,
    ("player_pass_tds", "player_receptions", OPPONENTS): 0.075,
    ("player_pass_tds", "player_rush_attempts", OPPONENTS): 0.000,
    ("player_pass_tds", "player_rush_yds", OPPONENTS): -0.048,
    ("player_pass_yds", "player_pass_yds", OPPONENTS): 0.093,
    ("player_pass_yds", "player_reception_yds", OPPONENTS): 0.042,
    ("player_pass_yds", "player_receptions", OPPONENTS): 0.000,
    ("player_pass_yds", "player_rush_attempts", OPPONENTS): -0.039,
    ("player_pass_yds", "player_rush_yds", OPPONENTS): 0.000,
    ("player_reception_yds", "player_reception_yds", OPPONENTS): 0.030,
    ("player_reception_yds", "player_receptions", OPPONENTS): 0.000,
    ("player_reception_yds", "player_rush_attempts", OPPONENTS): 0.000,
    ("player_reception_yds", "player_rush_yds", OPPONENTS): 0.000,
    ("player_receptions", "player_receptions", OPPONENTS): -0.020,
    ("player_receptions", "player_rush_attempts", OPPONENTS): 0.000,
    ("player_receptions", "player_rush_yds", OPPONENTS): 0.000,
    ("player_rush_attempts", "player_rush_attempts", OPPONENTS): -0.253,
    ("player_rush_attempts", "player_rush_yds", OPPONENTS): -0.198,
    ("player_rush_yds", "player_rush_yds", OPPONENTS): -0.145,
    ("player_anytime_td", "player_reception_yds", SAME_PLAYER): 0.386,
    ("player_anytime_td", "player_receptions", SAME_PLAYER): 0.295,
    ("player_anytime_td", "player_rush_attempts", SAME_PLAYER): 0.385,
    ("player_anytime_td", "player_rush_yds", SAME_PLAYER): 0.418,
    ("player_pass_attempts", "player_pass_completions", SAME_PLAYER): 0.865,
    ("player_pass_attempts", "player_pass_tds", SAME_PLAYER): 0.149,
    ("player_pass_attempts", "player_pass_yds", SAME_PLAYER): 0.661,
    ("player_pass_completions", "player_pass_tds", SAME_PLAYER): 0.299,
    ("player_pass_completions", "player_pass_yds", SAME_PLAYER): 0.774,
    ("player_pass_tds", "player_pass_yds", SAME_PLAYER): 0.471,
    ("player_reception_yds", "player_receptions", SAME_PLAYER): 0.810,
    ("player_receptions", "player_rush_attempts", SAME_PLAYER): 0.000,
    ("player_receptions", "player_rush_yds", SAME_PLAYER): 0.000,
    ("player_rush_attempts", "player_rush_yds", SAME_PLAYER): 0.784,
    ("player_anytime_td", "player_anytime_td", TEAMMATES): -0.043,
    ("player_anytime_td", "player_pass_attempts", TEAMMATES): -0.038,
    ("player_anytime_td", "player_pass_completions", TEAMMATES): 0.037,
    ("player_anytime_td", "player_pass_tds", TEAMMATES): 0.283,
    ("player_anytime_td", "player_pass_yds", TEAMMATES): 0.129,
    ("player_anytime_td", "player_reception_yds", TEAMMATES): 0.017,
    ("player_anytime_td", "player_receptions", TEAMMATES): -0.009,
    ("player_anytime_td", "player_rush_attempts", TEAMMATES): 0.000,
    ("player_anytime_td", "player_rush_yds", TEAMMATES): 0.000,
    ("player_pass_attempts", "player_reception_yds", TEAMMATES): 0.239,
    ("player_pass_attempts", "player_receptions", TEAMMATES): 0.312,
    ("player_pass_attempts", "player_rush_attempts", TEAMMATES): -0.212,
    ("player_pass_attempts", "player_rush_yds", TEAMMATES): -0.217,
    ("player_pass_completions", "player_reception_yds", TEAMMATES): 0.286,
    ("player_pass_completions", "player_receptions", TEAMMATES): 0.374,
    ("player_pass_completions", "player_rush_attempts", TEAMMATES): -0.140,
    ("player_pass_completions", "player_rush_yds", TEAMMATES): -0.174,
    ("player_pass_tds", "player_reception_yds", TEAMMATES): 0.164,
    ("player_pass_tds", "player_receptions", TEAMMATES): 0.090,
    ("player_pass_tds", "player_rush_attempts", TEAMMATES): 0.060,
    ("player_pass_tds", "player_rush_yds", TEAMMATES): 0.056,
    ("player_pass_yds", "player_reception_yds", TEAMMATES): 0.387,
    ("player_pass_yds", "player_receptions", TEAMMATES): 0.287,
    ("player_pass_yds", "player_rush_attempts", TEAMMATES): -0.061,
    ("player_pass_yds", "player_rush_yds", TEAMMATES): -0.110,
    ("player_reception_yds", "player_reception_yds", TEAMMATES): 0.000,
    ("player_reception_yds", "player_receptions", TEAMMATES): 0.000,
    ("player_reception_yds", "player_rush_attempts", TEAMMATES): 0.000,
    ("player_reception_yds", "player_rush_yds", TEAMMATES): -0.053,
    ("player_receptions", "player_receptions", TEAMMATES): 0.036,
    ("player_receptions", "player_rush_attempts", TEAMMATES): -0.062,
    ("player_receptions", "player_rush_yds", TEAMMATES): -0.079,
    ("player_rush_attempts", "player_rush_attempts", TEAMMATES): -0.081,
    ("player_rush_attempts", "player_rush_yds", TEAMMATES): 0.000,
    ("player_rush_yds", "player_rush_yds", TEAMMATES): 0.000,
}

# The outcomes of a prop that count as its over.
_OVERS = frozenset({"over", "yes"})

# A pair of a game's leg with a player prop, and the fair chance that both win.
PropPair = tuple[tuple[Leg, Leg], float]


@dataclass(frozen=True)
class SameGameParlay:
    """Legs from one game, to look up at the book as one parlay."""

    # The moneyline, then the spread, then the total, as many as it has; or the game's
    # leg and then a player prop.
    legs: tuple[Leg, ...]
    # The fair chance that all of them win.
    probability: float
    # What the legs' prices multiply to. The book's price for the parlay is its own, and
    # usually shorter.
    separate_price: float
    # The fair price for the parlay cut by what each leg's price keeps for the book: what
    # the legs would make together if the book priced the parlay as it prices the legs.
    # For unlinked legs it is `separate_price`. For a moneyline with a spread, which a
    # book prices as one, it is where the book's price is likelier to be. A prop's link is
    # an estimate, so one that would make this longer than `separate_price` is not counted.
    likely_price: float
    # The shortest price worth taking with the boost: below it, the parlay loses money on
    # average, or the price is shorter than the promotion allows and gets no boost.
    break_even: float
    # The expected profit if the book paid `likely_price`, or the longest price the
    # promotion allows when that is shorter, which ranks the parlays.
    expected_value: float

    @property
    def event(self) -> Event:
        return self.legs[0].event

    @property
    def linked(self) -> bool:
        """Whether a moneyline and a spread are among the legs, which the margin links."""
        return {MONEYLINE, SPREADS} <= {leg.market for leg in self.legs}

    @property
    def has_prop(self) -> bool:
        """Whether one of the legs is a player prop."""
        return any(leg.market not in FEATURED_MARKETS for leg in self.legs)


@dataclass(frozen=True)
class SameGameCheck:
    """What a price the owner was offered for a parlay is worth with the boost."""

    parlay: SameGameParlay
    # The price offered, in decimal odds.
    price: float
    stake: float
    expected_value: float
    # Whether the price is inside the promotion's odds limits.
    qualifies: bool

    @property
    def worth_taking(self) -> bool:
        return self.qualifies and self.expected_value > 0.0


def joint_chance(side: Leg, total: Leg, link: float = SIDE_TOTAL_LINK) -> float:
    """The fair chance that a game's side and its total both win."""
    return chance((side, total), link)


def chance(legs: Sequence[Leg], link: float = SIDE_TOTAL_LINK) -> float:
    """The fair chance that legs from one game, each a side or a total, all win.

    The legs on the margin win together where all of their lines are cleared, and so do
    the legs on the points. Legs whose lines cannot all be cleared, such as one team's
    moneyline with the other's points given, never win together. `link` is the
    correlation of the favourite's margin with the points, so it counts for the favourite
    with the over and for the underdog with the under.
    """
    margin = [leg for leg in legs if leg.market in SIDES]
    points = [leg for leg in legs if leg.market == TOTALS]
    if len(margin) + len(points) != len(legs):
        raise ValueError("a same-game parlay here has only sides and totals")
    # The margin is counted from the side of the team the first leg on it names, so the
    # legs alone say which way it runs.
    team = margin[0].outcome.name.casefold() if margin else ""

    def ours(leg: Leg) -> bool:
        return leg.outcome.name.casefold() == team

    first = _range(margin, ours)
    second = _range(points, _over)
    if first is None or second is None:
        return 0.0
    # The link is counted from the favourite's side, so it turns over when that team is
    # the underdog.
    if margin and not _favoured(margin, ours):
        link = -link
    return copula.rectangle(first, second, link)


def latent_joint(first: float, second: float, link: float) -> float:
    """The chance that two outcomes both win, from their chances and a latent link.

    Each outcome is counted as a normal variable falling below the point that gives its
    chance, and `link` is the correlation of the two variables. Unlike a correlation of
    the outcomes themselves, it carries from one line to another: a line far from the
    middle of a player's range is linked by less, counted as won or lost.
    """
    return copula.rectangle((0.0, first), (0.0, second), link)


def sides_chance(moneyline: Leg, spread: Leg) -> float | None:
    """The fair chance that a team's moneyline and a spread from the same game both win.

    The final margin settles both, so no link has to be measured. For one team, covering a
    spread it gives means it has won, and winning means it has covered a spread it gets,
    so both win at the smaller chance. A favourite's moneyline with the underdog's spread
    wins only when the favourite wins by less than the points, and since one of the two
    always wins, that is the two chances added less 1. None when the pair can never win:
    the underdog's moneyline with the favourite's spread, or two chances too small to
    overlap. Also None for a spread on a whole number, where a push on the spread changes
    what the parlay pays. A tie, which each book settles a moneyline on by its own rules,
    is left out: it is rare, and `scripts/same_game_sides.py` checks these chances on past
    games without it.
    """
    if _pushes((moneyline, spread)):
        return None
    joint = chance((moneyline, spread))
    return joint if joint > 0.0 else None


def _pushes(legs: Sequence[Leg]) -> bool:
    """Whether legs that include a moneyline have a spread on a whole number, which can
    push and change what the parlay pays."""
    if not any(leg.market == MONEYLINE for leg in legs):
        return False
    return any(
        leg.market == SPREADS and (leg.outcome.point is None or leg.outcome.point.is_integer())
        for leg in legs
    )


def _range(legs: Sequence[Leg], high: Callable[[Leg], bool]) -> tuple[float, float] | None:
    """Where legs on one number all win, on the scale of chances, or None for nowhere.

    A leg won above its line wins on the top part of the scale as long as its chance, and
    one won below it on the bottom part. Legs whose lines leave no number that clears
    them all never win together, whatever their chances.
    """
    low, top = 0.0, 1.0
    floor, ceiling = -math.inf, math.inf
    for leg in legs:
        above = high(leg)
        line = _line(leg, above)
        if above:
            low = max(low, 1.0 - leg.probability)
            floor = max(floor, line)
        else:
            top = min(top, leg.probability)
            ceiling = min(ceiling, line)
    if floor >= ceiling or low >= top:
        return None
    return (low, top)


def _line(leg: Leg, above: bool) -> float:
    """The number a leg is won above or below: one team's margin, or the points. `above`
    says whether the leg is won above it, which for a side means it is that team's."""
    point = leg.outcome.point or 0.0
    if leg.market == TOTALS:
        return point
    if leg.market == MONEYLINE:
        return 0.0
    # The team giving 3.5 points covers when it wins by more than 3.5, and the other team
    # getting 3.5 covers when the first wins by less than 3.5.
    return -point if above else point


def _over(leg: Leg) -> bool:
    return leg.outcome.name.casefold() == "over"


def _favoured(margin: Sequence[Leg], ours: Callable[[Leg], bool]) -> bool:
    """Whether the team the margin is counted for is the favourite, read from a spread
    when there is one."""
    spreads = [leg for leg in margin if leg.market == SPREADS]
    leg = (spreads or list(margin))[0]
    return _favourite(leg) == ours(leg)


def _favourite(leg: Leg) -> bool:
    """Whether a side is the favourite's: giving points, or likelier than not to win."""
    point = leg.outcome.point
    if leg.market == SPREADS and point is not None and point != 0.0:
        return point < 0.0
    return leg.probability > 0.5  # noqa: PLR2004 - an even chance splits the two sides


def break_even(probability: float, boost: float) -> float:
    """The shortest decimal price at which a boosted bet with this chance breaks even.

    `boost` is a share: 0.3 is a 30% boost on the profit. A cap on the extra winnings
    lowers the stake, not the price, so it does not move this.
    """
    return 1.0 + (1.0 / probability - 1.0) / (1.0 + boost)


def candidates(
    promotion: ParlayBoost, legs: Sequence[Leg], players: Players | None = None
) -> tuple[SameGameParlay, ...]:
    """Parlays to look up: for each size the promotion boosts, up to `SHOWN`, each the
    best of its game, best first, the two-leg parlays before the three-leg ones.

    None when the promotion boosts neither two legs nor three, or covers no sport the
    parlays were checked in. A leg shorter than the promotion's shortest leg is left out,
    and so is a parlay whose likely price is shorter than its shortest, since the book's
    own price is usually shorter still, or one that would need a price longer than its
    longest to be worth taking. A parlay whose likely price is past its longest is kept:
    the book's own price may fall inside. A moneyline with a spread on a whole number is
    left out, since a push on the spread changes what the parlay pays.

    A player prop is paired only with `players`, where its player is found on one of the
    game's two teams at a position its link was measured for.
    """
    if not MEASURED_SPORTS & set(promotion.sports):
        return ()
    games = _by_game(promotion, legs)
    props = _prop_pairs(promotion, legs, games, players)
    found: list[SameGameParlay] = []
    for count, builds in BUILDS.items():
        boost = promotion.boost_for(count)
        if boost is not None:
            pairs = props if count == 2 else {}  # noqa: PLR2004 - a prop pair has two legs
            found += _best(promotion, games, builds, boost / 100.0, pairs)[:SHOWN]
    return tuple(found)


def _by_game(promotion: ParlayBoost, legs: Sequence[Leg]) -> dict[str, dict[str, list[Leg]]]:
    """The legs that can go in a same-game parlay, by game and then by market."""
    floor = promotion.min_leg_price
    games: dict[str, dict[str, list[Leg]]] = {}
    for leg in legs:
        if (
            leg.event.sport in MEASURED_SPORTS
            and (leg.market in SIDES or leg.market == TOTALS)
            and (floor is None or leg.price >= floor)
        ):
            games.setdefault(leg.event.event_id, {}).setdefault(leg.market, []).append(leg)
    return games


def _prop_pairs(
    promotion: ParlayBoost,
    legs: Sequence[Leg],
    games: dict[str, dict[str, list[Leg]]],
    players: Players | None,
) -> dict[str, list[PropPair]]:
    """Each game's player props paired with its total, its sides and its other props,
    with the fair chance of each pair, by game. None without `players`."""
    if players is None:
        return {}
    floor = promotion.min_leg_price
    placed: dict[str, list[tuple[Leg, str]]] = {}
    for prop in legs:
        if family(prop.market) not in PROP_LINKS or (floor is not None and prop.price < floor):
            continue
        team = _placed(prop, players)
        if team is not None:
            placed.setdefault(prop.event.event_id, []).append((prop, team))
    return {
        event_id: [
            pair
            for index, (prop, team) in enumerate(props)
            for pair in (
                *_with_game(prop, team, games.get(event_id, {})),
                *_with_props(prop, team, props[index + 1 :]),
            )
        ]
        for event_id, props in placed.items()
    }


def _with_game(prop: Leg, team: str, markets: Mapping[str, Sequence[Leg]]) -> list[PropPair]:
    """The prop paired with its game's total and its sides."""
    links = PROP_LINKS[family(prop.market)]
    over = _prop_over(prop)
    found: list[PropPair] = []
    for total in markets.get(TOTALS, ()):
        link = links[TOTALS] * (1.0 if over == _over(total) else -1.0)
        found.append(((total, prop), latent_joint(total.probability, prop.probability, link)))
    for side in (*markets.get(MONEYLINE, ()), *markets.get(SPREADS, ())):
        # A side is the player's own team's or the other team's.
        own_team = side.outcome.name == team
        link = links[side.market] * (1.0 if over == own_team else -1.0)
        found.append(((side, prop), latent_joint(side.probability, prop.probability, link)))
    return found


def _with_props(prop: Leg, team: str, others: Sequence[tuple[Leg, str]]) -> list[PropPair]:
    """The prop paired with each of the game's later props whose link was measured."""
    found: list[PropPair] = []
    for other, other_team in others:
        link = prop_pair_link(prop, team, other, other_team)
        if link is not None:
            joint = latent_joint(prop.probability, other.probability, link)
            found.append(((prop, other), joint))
    return found


def prop_pair_link(first: Leg, first_team: str, second: Leg, second_team: str) -> float | None:
    """The latent link of two props of one game, from each one's market, side and team.

    None where the pair was not measured, which includes two lines of one player's market.
    """
    if first_team != second_team:
        relation = OPPONENTS
    elif name_key(first.outcome.description or "") == name_key(second.outcome.description or ""):
        relation = SAME_PLAYER
    else:
        relation = TEAMMATES
    low, high = sorted((family(first.market), family(second.market)))
    link = PROP_PAIR_LINKS.get((low, high, relation))
    if link is None:
        return None
    return link if _prop_over(first) == _prop_over(second) else -link


def _prop_over(prop: Leg) -> bool:
    """Whether a prop's outcome is its over, or for an anytime touchdown its "Yes"."""
    return prop.outcome.name.casefold() in _OVERS


def _placed(prop: Leg, players: Players) -> str | None:
    """The team of the prop's player, where their position's link was measured."""
    name = prop.outcome.description
    positions = PROP_POSITIONS.get(family(prop.market), frozenset())
    found = players.find(name, prop.event) if name else None
    return found.team if found is not None and found.position in positions else None


def _best(
    promotion: ParlayBoost,
    games: dict[str, dict[str, list[Leg]]],
    builds: tuple[tuple[str, ...], ...],
    boost: float,
    props: Mapping[str, Sequence[PropPair]],
) -> list[SameGameParlay]:
    """The best parlay of each game from these builds and its prop pairs, best first."""
    best: dict[str, SameGameParlay] = {}
    # A game with only props read pairs its props alone.
    for event_id in {**dict.fromkeys(games), **dict.fromkeys(props)}:
        markets = games.get(event_id, {})
        chosen = [
            (legs, None)
            for build in builds
            for legs in product(*(markets.get(market, ()) for market in build))
        ]
        for legs, probability in [*chosen, *props.get(event_id, ())]:
            parlay = _parlay(promotion, legs, boost, probability)
            if parlay is None:
                continue
            held = best.get(event_id)
            if held is None or parlay.expected_value > held.expected_value:
                best[event_id] = parlay
    return sorted(best.values(), key=lambda parlay: -parlay.expected_value)


def _parlay(
    promotion: ParlayBoost, legs: Sequence[Leg], boost: float, probability: float | None = None
) -> SameGameParlay | None:
    """The parlay with its prices and value. `probability` is given for a prop pair, and
    otherwise found from the legs."""
    if _pushes(legs):
        return None
    if probability is None:
        probability = chance(legs)
    if probability <= 0.0:
        # The legs cannot all win, or the books' chances leave no room for it.
        return None
    price = valuation.parlay_price([leg.price for leg in legs])
    likely = math.prod(leg.fair_return for leg in legs) / probability
    if any(leg.market not in FEATURED_MARKETS for leg in legs):
        # A prop's link is measured, not certain, so it is not counted on to lengthen it.
        likely = min(likely, price)
    low, high = promotion.min_price, promotion.max_price
    if low is not None and likely < low:
        # The book's own price is usually shorter still, so it would not qualify either.
        return None
    # A price shorter than the promotion's shortest gets no boost, so it is not worth
    # taking however long the break-even price is.
    needed = max(break_even(probability, boost), low or 1.0)
    if high is not None and needed > high:
        # No price inside the limits is worth taking.
        return None
    # The legs may come to more than the longest price allowed, where the boost would not
    # apply, while the book's own, shorter price falls inside. The parlay is ranked at the
    # longest price it could be offered and boosted at.
    best = likely if high is None else min(likely, high)
    stake = valuation.largest_boosted_stake(best, boost, promotion.max_stake, promotion.max_extra)
    value = valuation.profit_boost(stake, best, boost, promotion.max_extra).expected_value(
        probability
    )
    return SameGameParlay(tuple(legs), probability, price, likely, needed, value)


def boost_for(promotion: ParlayBoost, parlay: SameGameParlay) -> float:
    """The boost the promotion gives the parlay, as a percentage."""
    return promotion.boost_for(len(parlay.legs)) or 0.0


def check(promotion: ParlayBoost, parlay: SameGameParlay, price: float) -> SameGameCheck:
    """What `price`, the book's own price for the parlay, is worth with the boost."""
    boost = boost_for(promotion, parlay) / 100.0
    stake = valuation.largest_boosted_stake(price, boost, promotion.max_stake, promotion.max_extra)
    value = valuation.profit_boost(stake, price, boost, promotion.max_extra).expected_value(
        parlay.probability
    )
    return SameGameCheck(parlay, price, stake, value, promotion.accepts(price))
