"""SGP+ and SGPx to check at the book: a same-game parlay with legs from other games.

FanDuel and BetMGM call the bet SGP+ and DraftKings SGPx. It is one bet that holds a same-game
parlay from one game and at least one leg from another. As with any same-game parlay the
book sets its own price, which no provider the tool reads shows, so these are listed for the
owner to look up, with the shortest price still worth taking.

The same-game part is chanced and priced as `same_game` does for its sport. The other legs
are single ones, each from a game of its own, valued as a parlay across games values them.
Separate games are unlinked, so the chances multiply. Two same-game parlays in one bet are
not tried: a second one gave more away to the book than it added, at every price tried.

A promotion's number of legs counts every selection, as the owner chose on 2026-12-28: two
legs from one game and one from another are three. ROADMAP.md, Phase 5, has what was read of
each book's rules, and the figures.
"""

import math
from collections.abc import Callable, Iterable, Mapping, Sequence
from itertools import combinations

from sportstools.bets.models import LONGEST_ODDS
from sportstools.odds.maths import decimal_from_american
from sportstools.odds.models import BETMGM, DRAFTKINGS, FANDUEL, OwnerBook
from sportstools.promos.legs import Leg
from sportstools.promos.models import ParlayBoost
from sportstools.promos.players import Players
from sportstools.promos.same_game import (
    SameGameParlay,
    game_parlays,
    lists_same_game,
    sgp_plus_boosts,
    worth,
)

# What each book calls the bet.
NAMES: dict[OwnerBook, str] = {FANDUEL: "SGP+", DRAFTKINGS: "SGPx", BETMGM: "SGP+"}

# How many to show, each built on another game's same-game parlay, so that a game the book
# will not combine leaves others to try. The last can share a game: see `candidates`.
SHOWN = 3
# The search is over a few same-game parlays of each of this many games at most (`_games`).
# One leg beside them is tried from every other game, and two or three from the best leg of
# each of `KEPT` games by each of a few measures. So it usually finds the best bet, and can
# miss it, or miss every one where a promotion's shortest and longest prices are close.
GAMES = 12
KEPT = 5

# The longest price the bet log takes, past which a bet could not be logged once placed. The
# owner chose on 2026-12-25 that the optimizer leaves such bets out.
LONGEST_PRICE = decimal_from_american(LONGEST_ODDS)


def candidates(
    promotion: ParlayBoost, legs: Sequence[Leg], players: Players | None = None
) -> tuple[SameGameParlay, ...]:
    """The SGP+ or SGPx to look up, up to `SHOWN`, each the best on its game's same-game
    parlay at any number of legs the promotion boosts, best first.

    An app may refuse a moneyline beside a spread from the same game. Where every one of
    those worth taking has the two, the best without them is listed as well if it is worth
    taking, in place of the last where there are `SHOWN`. It can be on a game already used.
    It is looked for where none is found at all too, since parlays with the two can fill a
    game's few places in the search and all miss the odds limits.

    None when the promotion does not take them or boosts no parlay of three to `MOST_LEGS`
    legs. The promotion's odds limits hold the whole bet's price, and its shortest leg each
    leg, as for any parlay.
    """
    boosts = sgp_plus_boosts(promotion)
    if not boosts or not lists_same_game(promotion):
        return ()
    floor = promotion.min_leg_price
    boost = max(boosts.values())
    allowed = [leg for leg in legs if floor is None or leg.price >= floor]
    pool = _pool(allowed, boost)

    def search(games: Iterable[Sequence[SameGameParlay]]) -> list[SameGameParlay]:
        found = [
            best
            for parlays in _games(games, boost)
            if (best := _best(promotion, parlays, allowed, pool, boosts)) is not None
        ]
        return sorted(found, key=_most_first)

    games = game_parlays(promotion, legs, players, boosts)
    shown = search(games)[:SHOWN]
    if all(bet.linked or bet.expected_value <= 0.0 for bet in shown):
        apart = [[parlay for parlay in parlays if not parlay.linked] for parlays in games]
        best = next(iter(search(parlays for parlays in apart if parlays)), None)
        if best is not None and best.expected_value > 0.0:
            shown = sorted([*shown[: SHOWN - 1], best], key=_most_first)
    return tuple(shown)


def _most_first(parlay: SameGameParlay) -> float:
    """What sorts the parlay worth the most first."""
    return -parlay.expected_value


def _best(
    promotion: ParlayBoost,
    parlays: Sequence[SameGameParlay],
    allowed: Sequence[Leg],
    pool: Sequence[Leg],
    boosts: Mapping[int, float],
) -> SameGameParlay | None:
    """The best bet on one of these same-game parlays, all from one game, with one leg of
    those `allowed` beside it, or two or three from the pool, each from another game. None
    when none fits the promotion."""
    best: SameGameParlay | None = None
    for parlay in parlays:
        for count, boost in boosts.items():
            more = count - len(parlay.legs)
            if more < 1:
                continue
            singles = [
                leg
                for leg in (allowed if more == 1 else pool)
                if leg.event.event_id != parlay.event.event_id
            ]
            for others in combinations(singles, more):
                if len({leg.event.event_id for leg in others}) < more:
                    continue
                bet = _with(promotion, boost, parlay, others)
                if bet is not None and (best is None or bet.expected_value > best.expected_value):
                    best = bet
    return best


def _with(
    promotion: ParlayBoost, boost: float, parlay: SameGameParlay, others: Sequence[Leg]
) -> SameGameParlay | None:
    """The same-game parlay with these legs from other games beside it, valued as one bet."""
    longer = math.prod(leg.price for leg in others)
    likely = parlay.likely_price * longer
    if likely > LONGEST_PRICE:
        return None
    probability = parlay.probability * math.prod(leg.probability for leg in others)
    valued = worth(promotion, boost, probability, likely)
    if valued is None:
        return None
    needed, value = valued
    return SameGameParlay(
        parlay.legs,
        probability,
        parlay.separate_price * longer,
        likely,
        needed,
        value,
        parlay.link,
        parlay.share,
        # By the teams and not the kickoff: the log knows a bet that was typed in by its
        # words, and a game that moves to another time of the day must not change them.
        tuple(sorted(others, key=lambda leg: (_teams(leg), leg.event.event_id))),
    )


def _teams(leg: Leg) -> tuple[str, str]:
    return leg.event.away_team or "", leg.event.home_team or ""


def _games(
    games: Iterable[Sequence[SameGameParlay]], boost: float
) -> list[tuple[SameGameParlay, ...]]:
    """The same-game parlays to build on, by game, from the `GAMES` whose best returns the
    most with the boost.

    For each number of legs a game keeps the one that returns the most on its own, the one
    that gives the least away, the likeliest and the longest. Beside other legs the boost goes
    on a longer price, so what a parlay gives away counts for more there than it does alone,
    and the last two are there to reach a promotion's odds limits.
    """

    def boosted(parlay: SameGameParlay) -> float:
        return _boosted(parlay.probability, parlay.likely_price, boost)

    kept: list[tuple[float, tuple[SameGameParlay, ...]]] = []
    for parlays in games:
        best: dict[tuple[Leg, ...], SameGameParlay] = {}
        for count in sorted({len(parlay.legs) for parlay in parlays}):
            same = [parlay for parlay in parlays if len(parlay.legs) == count]
            for measure in (boosted, _fair_return, _chance, _price):
                chosen = max(same, key=measure)
                best[chosen.legs] = chosen
        kept.append((max(map(boosted, best.values())), tuple(best.values())))
    kept.sort(key=lambda item: -item[0])
    return [parlays for _, parlays in kept[:GAMES]]


def _pool(legs: Sequence[Leg], boost: float) -> list[Leg]:
    """The single legs to try beside a same-game parlay: by each measure, the best leg of
    each of `KEPT` games. The longest and the shortest are there to reach a promotion's odds
    limits."""

    def boosted(leg: Leg) -> float:
        return _boosted(leg.probability, leg.price, boost)

    measures: tuple[Callable[[Leg], float], ...] = (
        boosted,
        lambda leg: leg.fair_return,
        lambda leg: leg.price,
        lambda leg: -leg.price,
    )
    games: dict[str, list[Leg]] = {}
    for leg in legs:
        games.setdefault(leg.event.event_id, []).append(leg)
    pool: dict[int, Leg] = {}
    for measure in measures:
        best = sorted((max(each, key=measure) for each in games.values()), key=measure)
        for leg in best[-KEPT:]:
            pool[id(leg)] = leg
    return list(pool.values())


def _fair_return(parlay: SameGameParlay) -> float:
    return parlay.probability * parlay.likely_price


def _chance(parlay: SameGameParlay) -> float:
    return parlay.probability


def _price(parlay: SameGameParlay) -> float:
    return parlay.likely_price


def _boosted(probability: float, price: float, boost: float) -> float:
    """What a dollar returns on average with the boost, with no limit on it."""
    return probability * (1.0 + (price - 1.0) * (1.0 + boost))
