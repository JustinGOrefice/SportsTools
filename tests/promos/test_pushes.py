"""The chance of a push in the promotions, counted before a bet is picked. Every price, game and
chance here is made up."""

import math
from collections.abc import Sequence
from datetime import timedelta
from itertools import combinations, product

import pytest

from sportstools.odds.consensus import FairChance, fair_chances
from sportstools.odds.models import Event, Outcome
from sportstools.odds.the_odds_api import NBA, NFL
from sportstools.projections.nflverse import NflverseError
from sportstools.promos import optimizer, valuation
from sportstools.promos.legs import Leg
from sportstools.promos.models import AnyPromotion
from sportstools.promos.optimizer import Option, Recommendation, boost_at, recommend
from sportstools.promos.report import RESULTS_NOTE, PromoReport, landed, render_text
from sportstools.promos.same_game import SameGameParlay
from sportstools.smart_bets.pushes import (
    LazyPushes,
    PastGame,
    PushChance,
    PushChances,
    PushLookup,
)
from tests.promos.builders import (
    KICKOFF,
    NOW,
    KnownPushes,
    alternate_spreads,
    alternate_totals,
    book,
    event,
    moneyline,
    points,
    promotion,
    spread,
    total,
)

# A tenth of the games closed at a spread of 3 landed on it, as ROADMAP.md has it for the NFL.
ON_THREE = KnownPushes({("spreads", 3.0): 0.1})


def one(
    entry: AnyPromotion,
    games: Sequence[Event],
    pushes: PushLookup | None = ON_THREE,
    sport: str = NFL,
) -> Recommendation:
    (found,) = recommend([entry], {sport: games}, NOW, pushes=pushes)
    return found


def played(found: Recommendation) -> Option:
    assert found.unhedged is not None
    return found.unhedged


def hedged(found: Recommendation) -> Option:
    assert found.hedged is not None
    assert found.hedged.hedge is not None
    return found.hedged


def lines(entry: AnyPromotion, games: Sequence[Event], pushes: PushLookup | None) -> list[str]:
    found = recommend([entry], {NFL: games}, NOW, pushes=pushes)
    return render_text(PromoReport(NOW, found)).splitlines()


def spread_and_total() -> list[Event]:
    """The example of issue #368: a spread of -3 at -105 and an Over 44.5 at -105."""
    return [
        event(
            book("fanduel", spread(-105, -115, -3.0), total(-105, -115, 44.5)),
            book("draftkings", spread(-105, -115, -3.0), total(-103, -114, 44.5)),
        )
    ]


def whole_spread() -> list[Event]:
    """A game whose only market is a spread of 3."""
    return [
        event(
            book("fanduel", spread(100, -120, -3.0)), book("draftkings", spread(-104, -116, -3.0))
        )
    ]


BOOST = promotion("profit_boost", boost=30, max_stake=50)


def test_counting_a_push_changes_the_bet_picked() -> None:
    before = played(one(BOOST, spread_and_total(), pushes=None))
    after = played(one(BOOST, spread_and_total()))

    # The spread by itself is worth a tenth less than it was said to be.
    only_spread = promotion("profit_boost", boost=30, max_stake=50, markets=["spreads"])
    counted = played(one(only_spread, spread_and_total()))
    (spread_leg,), (total_leg,) = before.legs, after.legs
    assert (spread_leg.outcome.name, spread_leg.outcome.point) == ("Home Team", -3.0)
    assert before.expected_value == pytest.approx(4.65, abs=0.005)
    assert (total_leg.outcome.name, total_leg.outcome.point) == ("Over", 44.5)
    assert after.expected_value == pytest.approx(4.58, abs=0.005)
    assert counted.legs[0].outcome == spread_leg.outcome
    assert counted.expected_value == pytest.approx(4.19, abs=0.005)
    assert counted.expected_value == pytest.approx(0.9 * before.expected_value)


def test_the_past_games_give_the_chance_a_line_pushes() -> None:
    # Ten games closed at 3, and one of them landed on it.
    past = PushChances([PastGame(2024, 3.0, 3 if n == 0 else 7, None, 40) for n in range(10)])
    loads: list[int] = []

    def load() -> PushChances:
        loads.append(1)
        return past

    lazy = LazyPushes(load)
    markets = ["spreads"]
    entry = promotion("profit_boost", boost=30, max_stake=50, markets=markets)

    found = played(one(entry, spread_and_total(), lazy))

    (leg,) = found.legs
    assert leg.push == PushChance(0.1, 10, 0.0, 2024, 2024)
    assert found.expected_value == pytest.approx(4.19, abs=0.005)
    assert loads == [1]


@pytest.mark.parametrize(
    ("kind", "settings", "worth"),
    [
        ("profit_boost", {"boost": 30, "max_stake": 50}, 0.0),
        ("no_sweat", {"max_stake": 100}, 0.0),
        ("no_sweat", {"max_stake": 100, "refund_as": "cash"}, 0.0),
        # It comes back as a bonus bet, which counts at 70% of its face value.
        ("bonus_bet", {"amount": 25}, 17.5),
        ("bet_and_get", {"stake": 5, "bonus": 100}, 0.0),
        ("bet_and_get", {"stake": 5, "bonus": 100, "requires_win": True}, 0.0),
    ],
)
def test_each_kind_is_worth_what_comes_back_on_a_push(
    kind: str, settings: dict[str, object], worth: float
) -> None:
    entry = promotion(kind, **settings)

    without, counted = one(entry, whole_spread(), None), one(entry, whole_spread())

    # There is one line, so the same side is best with or without the push.
    before, after = played(without), played(counted)
    assert after.legs[0].outcome == before.legs[0].outcome
    assert after.expected_value == pytest.approx(0.9 * before.expected_value + 0.1 * worth)
    # The hedge is at the same number, so both stakes come back with it.
    before, after = hedged(without), hedged(counted)
    assert after.hedge == before.hedge
    assert after.expected_value == pytest.approx(0.9 * before.expected_value + 0.1 * worth)


def test_a_deposit_match_s_pushed_bet_is_made_again_so_a_push_changes_nothing() -> None:
    entry = promotion("deposit_match", amount=100, wagering=500)

    without, counted = one(entry, whole_spread(), None), one(entry, whole_spread())

    before, after = played(without), played(counted)
    assert after.expected_value == before.expected_value
    before, after = hedged(without), hedged(counted)
    assert (after.expected_value, after.hedge) == (before.expected_value, before.hedge)


def test_a_boosted_price_counts_the_push_of_its_own_line() -> None:
    entry = promotion(
        "boosted_price",
        odds=130,
        max_stake=20,
        games=["Home Team"],
        market="spreads",
        pick="Home Team",
        point=-3,
        kickoff_to=NOW + timedelta(days=7),
    )

    without, counted = one(entry, whole_spread(), None), one(entry, whole_spread())

    before, after = played(without), played(counted)
    assert after.expected_value == pytest.approx(0.9 * before.expected_value)
    both_before, both_after = hedged(without), hedged(counted)
    assert both_after.expected_value == pytest.approx(0.9 * both_before.expected_value)
    assert both_after.hedge_leg is not None
    # The other side at the same number pushes with it.
    assert both_after.hedge_leg.push == after.legs[0].push
    assert optimizer.PUSH in without.remarks
    assert optimizer.PUSH not in counted.remarks


def test_a_line_worth_less_than_a_push_gains_from_one() -> None:
    # A short favourite converts little of a bonus bet, so one given back is worth more.
    sides = book("fanduel", spread(-300, 230, -3.0)), book("draftkings", spread(-290, 220, -3.0))
    entry = promotion("bonus_bet", amount=100, max_odds=-200)

    without, counted = (
        played(one(entry, [event(*sides)], None)),
        played(one(entry, [event(*sides)])),
    )

    assert without.expected_value < counted.expected_value < 70.0


def test_an_alternate_line_pushes_as_the_main_market_does() -> None:
    alternates = event(
        book("fanduel", alternate_spreads((-3.0, 120, -145)), alternate_totals((44.0, 110, -130))),
        book(
            "draftkings", alternate_spreads((-3.0, 110, -130)), alternate_totals((44.0, 105, -125))
        ),
    )
    entry = promotion(
        "profit_boost", boost=30, max_stake=50, markets=["alternate_spreads", "alternate_totals"]
    )
    known = KnownPushes({("spreads", 3.0): 0.1, ("totals", 44.0): 0.04})

    found = one(entry, [alternates], known)

    (leg,) = played(found).legs
    assert leg.market in {"alternate_spreads", "alternate_totals"}
    assert leg.push is not None
    # With no main spread read, the game's own is the alternate priced nearest to even.
    asked = {(market, point, own) for _, market, point, own in known.asked}
    assert asked == {("spreads", -3.0, -3.0), ("spreads", 3.0, 3.0), ("totals", 44.0, None)}


def test_the_hedged_bets_are_ranked_with_the_push_counted() -> None:
    # The spread of 3 locks in a little more than the total, which cannot push.
    games = [
        event(
            book("fanduel", spread(105, -125, -3.0), total(103, -123, 44.5)),
            book("draftkings", spread(-120, 100, -3.0), total(-120, 100, 44.5)),
        )
    ]

    without, counted = hedged(one(BOOST, games, None)), hedged(one(BOOST, games))

    assert without.legs[0].outcome.point == -3.0
    assert counted.legs[0].outcome.point == 44.5
    assert without.hedge is not None
    assert counted.hedge is not None
    assert 0.9 * without.hedge.guaranteed < counted.hedge.guaranteed < without.hedge.guaranteed


def test_a_bonus_bet_s_hedge_can_gain_from_a_push() -> None:
    # What a hedge locks in is under the 70% that a bonus bet given back counts at.
    games = [
        event(
            book("fanduel", spread(103, -123, -3.0), total(105, -125, 44.5)),
            book("draftkings", spread(-120, 100, -3.0), total(-120, 100, 44.5)),
        )
    ]
    entry = promotion("bonus_bet", amount=100)

    without, counted = hedged(one(entry, games, None)), hedged(one(entry, games))

    assert without.legs[0].outcome.point == 44.5
    assert counted.legs[0].outcome.point == -3.0


# An alternate spread far from its game's own


def far_from_its_own() -> list[Event]:
    """The example of ROADMAP.md: an underdog of 7 whose alternate line gives 3 at +320, and an
    Over 44.5."""
    return [
        event(
            book(
                "fanduel",
                spread(-110, -110, 7.0),
                total(-108, -122, 44.5),
                alternate_spreads((-3.0, 320, -430)),
            ),
            book(
                "draftkings",
                spread(-110, -110, 7.0),
                total(-108, -112, 44.5),
                alternate_spreads((-3.0, 310, -400)),
            ),
        )
    ]


def closed_at(line: float, by: dict[int, int], rest: int) -> list[PastGame]:
    """A hundred made-up games closed at a spread, by how many the favourite won by each
    margin, and the rest by one that no line here is on."""
    margins = [margin for margin, count in by.items() for _ in range(count)]
    margins += [rest] * (100 - len(margins))
    return [PastGame(2024, line, margin, None, 40) for margin in margins]


# A tenth of the games closed at 3 landed on it. An underdog of 7 won by 3 half as often.
PAST = PushChances(
    [*closed_at(3.0, {3: 10}, 20), *closed_at(7.0, {-3: 5, 3: 6, 7: 8, 0: 1}, 20)], min_games=100
)
FAR = {"boost": 30, "max_stake": 50, "markets": ["alternate_spreads", "totals"]}


def test_an_alternate_spread_goes_by_its_game_s_own_and_so_keeps_its_place() -> None:
    entry = promotion("profit_boost", **FAR)
    # The chance the line's number alone gave it, which valued it under the total.
    too_often = KnownPushes({("spreads", 3.0): 0.1})

    before = played(one(entry, far_from_its_own(), too_often))
    after = played(one(entry, far_from_its_own(), LazyPushes(lambda: PAST)))
    without = played(one(entry, far_from_its_own(), None))

    (total_leg,), (spread_leg,) = before.legs, after.legs
    assert (total_leg.outcome.name, before.expected_value) == (
        "Over",
        pytest.approx(3.97, abs=0.01),
    )
    assert (spread_leg.market, spread_leg.outcome.point) == ("alternate_spreads", -3.0)
    assert spread_leg.push == PushChance(0.05, 100, 0.0, 2024, 2024, spread=7.0, favourite_by=-3)
    assert after.expected_value == pytest.approx(0.95 * without.expected_value)
    assert after.expected_value == pytest.approx(4.13, abs=0.01)


def test_a_hedge_has_the_chance_of_the_bet_it_is_for() -> None:
    # Either side can be the bet, and the hedge is the other side at the other book.
    for side, prices in (("Home Team", {"min_odds": 200}), ("Away Team", {"max_odds": -200})):
        settings = {"boost": 30, "max_stake": 50, "markets": ["alternate_spreads"], **prices}
        entry = promotion("profit_boost", **settings)
        found = hedged(one(entry, far_from_its_own(), LazyPushes(lambda: PAST)))
        (leg,), hedge_leg = found.legs, found.hedge_leg
        assert hedge_leg is not None
        assert (leg.outcome.name, hedge_leg.push) == (side, leg.push)
        assert leg.push_chance == 0.05


def test_a_boosted_alternate_spread_goes_by_its_game_s_own_too() -> None:
    entry = promotion(
        "boosted_price",
        odds=360,
        max_stake=20,
        games=["Home Team"],
        market="alternate_spreads",
        pick="Home Team",
        point=-3,
        kickoff_to=NOW + timedelta(days=7),
    )
    # The same game with no main spread read, whose most even alternate is the 7.
    lines = (7.0, -110, -110), (-3.0, 320, -430)
    alone = event(*(book(key, alternate_spreads(*lines)) for key in ("fanduel", "draftkings")))

    found = [
        played(one(entry, games, LazyPushes(lambda: PAST)))
        for games in (far_from_its_own(), [alone])
    ]

    chances = [option.legs[0].push_chance for option in found]
    assert chances == [0.05, 0.05]


# Parlays across games


def slate() -> list[Event]:
    """Four games, three of them with a whole number to land on."""
    lines = [
        (spread(-108, -112, -3.0), total(-105, -115, 44.0)),
        (spread(-110, -110, -7.0), total(-112, -108, 47.5)),
        (spread(-115, -105, -2.5), total(-104, -116, 41.0)),
        (spread(102, -122, -3.0), total(-118, -102, 50.5)),
    ]
    return [
        event(
            book("fanduel", moneyline(-160 - 10 * n, 135 + 9 * n), *markets),
            book("draftkings", moneyline(-155 - 10 * n, 130 + 9 * n), *markets),
            event_id=f"game-{n}",
            kickoff=KICKOFF + timedelta(hours=n),
        )
        for n, markets in enumerate(lines)
    ]


LANDINGS = KnownPushes(
    {
        ("spreads", 3.0): 0.1,
        ("spreads", 7.0): 0.07,
        ("totals", 44.0): 0.04,
        ("totals", 41.0): 0.05,
    }
)


def chances_of(leg: Leg) -> dict[str, float]:
    """How a leg can end, each with its chance."""
    push = 0.0 if leg.push is None else leg.push.probability
    return {
        "win": leg.probability * (1.0 - push),
        "lose": (1.0 - leg.probability) * (1.0 - push),
        "push": push,
    }


def every_outcome(entry: AnyPromotion, legs: Sequence[Leg], stake: float) -> float:
    """A parlay's expected profit, by trying every way every leg can end."""
    ends = [chances_of(leg) for leg in legs]
    value = 0.0
    for way in product(("win", "lose", "push"), repeat=len(legs)):
        chance = math.prod(end[each] for end, each in zip(ends, way, strict=True))
        left = [leg.price for leg, each in zip(legs, way, strict=True) if each == "win"]
        value += chance * _paid(entry, stake, left, way.count("lose"), way.count("push"))
    return value


def _paid(entry: AnyPromotion, stake: float, left: list[float], lost: int, pushed: int) -> float:
    if lost:
        refund = getattr(entry, "refund_value", 0.0) if lost == 1 and not pushed else 0.0
        return stake * (refund - 1.0)
    profit = stake * (math.prod(left) - 1.0)
    if entry.kind == "parlay_insurance":
        return profit
    extra = profit * boost_at(entry, len(left)) / 100.0  # type: ignore[arg-type]
    cap = getattr(entry, "max_extra", None)
    return profit + (extra if cap is None else min(extra, cap))


def best_by_brute_force(entry: AnyPromotion, games: Sequence[Event], count: int) -> float:
    """The most any parlay of `count` legs is worth, each tried by every way its legs can end."""
    legs = optimizer._legs(entry, games, fair_chances(games, "power"), pushes=LANDINGS)
    by_game = [[leg for leg in legs if leg.event == game] for game in games]
    values = []
    for chosen in combinations(by_game, count):
        for parlay in product(*chosen):
            stake = entry.max_stake  # type: ignore[union-attr]
            if entry.kind == "parlay_boost":
                price = valuation.parlay_price([leg.price for leg in parlay])
                boost = boost_at(entry, count) / 100.0
                stake = valuation.largest_boosted_stake(price, boost, stake, entry.max_extra)
            values.append(every_outcome(entry, parlay, stake))
    return max(values)


PARLAYS = {
    "a boost on three legs": promotion("parlay_boost", boost=30, legs=3, max_stake=25),
    "a boost with a cap": promotion("parlay_boost", boost=50, legs=3, max_stake=25, max_extra=20),
    "insurance": promotion("parlay_insurance", legs=3, max_stake=25),
}


@pytest.mark.parametrize("entry", PARLAYS.values(), ids=PARLAYS)
@pytest.mark.parametrize("most_tried", [150_000, 0], ids=["all tried", "searched"])
def test_a_parlay_s_value_counts_every_way_its_legs_can_push(
    entry: AnyPromotion, most_tried: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(optimizer, "MAX_PARLAYS_TRIED", most_tried)

    option = played(one(entry, slate(), LANDINGS))

    best = best_by_brute_force(entry, slate(), 3)
    its_own = every_outcome(entry, option.legs, option.stake)
    assert option.expected_value == pytest.approx(best)
    assert option.expected_value == pytest.approx(its_own)


def test_a_boost_that_grows_pays_the_boost_for_the_legs_left() -> None:
    entry = promotion(
        "parlay_boost", boost_by_legs={2: 10, 3: 30, 4: 60}, max_stake=25, markets=["spreads"]
    )

    found = one(entry, slate(), LANDINGS)

    # Three of the four spreads can push, so every parlay of two legs or more counts one.
    by_brute_force = {count: best_by_brute_force(entry, slate(), count) for count in (2, 3, 4)}
    assert dict(found.by_legs) == pytest.approx(by_brute_force)


def test_a_profit_boost_that_takes_parlays_keeps_its_boost_down_to_one_leg() -> None:
    markets = ["spreads"]
    entry = promotion("profit_boost", boost=60, max_stake=25, parlays=True, markets=markets)
    # The same boost on parlays alone is lost once one leg is left.
    parlays_only = promotion("parlay_boost", boost=60, min_legs=2, max_stake=25, markets=markets)
    games = slate()[:2]

    either, only = one(entry, games, LANDINGS), one(parlays_only, games, LANDINGS)

    pairs = dict(either.by_legs)[2], dict(only.by_legs)[2]
    assert pairs[0] is not None
    assert pairs[1] is not None
    assert pairs[0] > pairs[1]
    option = played(either)
    expected = every_outcome(entry, option.legs, option.stake)
    assert option.expected_value == pytest.approx(expected)


def test_a_search_starts_from_the_legs_that_give_least_away_with_the_push_counted(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # The spreads give more away than the totals at their prices, and less once the dollar that
    # comes back on a push is counted. The moneylines, the longest legs and the shortest, give
    # the most away.
    others = moneyline(-260, 165), total(-109, -109, 44.5)
    whole = spread(-110, -110, -3.0)
    games = [
        event(book("fanduel", *each), event_id=f"game-{n}", kickoff=KICKOFF + timedelta(hours=n))
        for n, each in enumerate([(*others, whole), others, (*others, whole)])
    ]
    entry = promotion("parlay_boost", boost=1, legs=2, max_stake=25, parlay_type="across_games")
    # A search that swaps no leg ends on the best parlay of the legs it starts from, and one
    # that starts from two games has one parlay to make of them.
    monkeypatch.setattr(optimizer, "MAX_PARLAYS_TRIED", 0)
    monkeypatch.setattr(optimizer, "PARLAY_POOL", 2)
    monkeypatch.setattr(optimizer, "_better_by_one_swap", lambda *_: None)
    monkeypatch.setattr(optimizer, "_better_by_two_swaps", lambda *_: None)

    counted, without = played(one(entry, games)), played(one(entry, games, None))

    started = [(leg.event.event_id, leg.market) for leg in counted.legs]
    before = [(leg.event.event_id, leg.market) for leg in without.legs]
    # Both the leg taken from each game and the games taken go by the push.
    assert started == [("game-0", "spreads"), ("game-2", "spreads")]
    assert before == [("game-0", "totals"), ("game-1", "totals")]


def test_a_dollar_that_comes_back_on_a_push_gives_nothing_away() -> None:
    games = whole_spread()
    leg = optimizer._legs(BOOST, games, fair_chances(games), pushes=ON_THREE)[0]

    assert leg.push_chance == 0.1
    assert leg.fair_return == pytest.approx(leg.probability * leg.price)
    assert leg.return_with_push == pytest.approx(0.9 * leg.fair_return + 0.1)
    assert leg.win_chance + leg.lose_chance == pytest.approx(0.9)


# What a push does not touch


EVERY_KIND = [
    promotion("bonus_bet", amount=25),
    BOOST,
    promotion("profit_boost", boost=30, max_stake=50, parlays=True),
    promotion("no_sweat", max_stake=100),
    promotion("deposit_match", amount=100, wagering=500),
    promotion("bet_and_get", stake=5, bonus=100),
    promotion("parlay_boost", boost=30, min_legs=2, max_stake=25),
    promotion("parlay_insurance", legs=3, max_stake=25),
]


@pytest.mark.parametrize("entry", EVERY_KIND, ids=lambda entry: entry.kind)
def test_with_no_chance_known_every_figure_is_what_it_was(entry: AnyPromotion) -> None:
    known, without = one(entry, slate(), KnownPushes({})), one(entry, slate(), None)

    assert known == without


def test_a_line_that_cannot_push_keeps_its_value() -> None:
    entry = promotion("profit_boost", boost=30, max_stake=50, markets=["totals"])

    known, without = one(entry, spread_and_total()), one(entry, spread_and_total(), None)

    assert known == without


def test_the_same_game_parlays_figures_leave_the_push_out() -> None:
    entry = promotion("parlay_boost", boost=50, legs=2, max_stake=25, sgp_plus=True)

    without, counted = (
        [figures(each) for each in one(entry, slate(), pushes).same_game]
        for pushes in (None, LANDINGS)
    )

    assert without
    assert counted == without


def figures(parlay: SameGameParlay) -> tuple[object, ...]:
    return (
        [(leg.event.event_id, leg.market, leg.outcome) for leg in parlay.every_leg],
        parlay.probability,
        parlay.separate_price,
        parlay.likely_price,
        parlay.break_even,
        parlay.expected_value,
    )


@pytest.mark.parametrize(
    ("entry", "games", "sport"),
    [
        # A boost for same-game parlays alone counts no push.
        (
            promotion("parlay_boost", boost=50, legs=2, max_stake=25, parlay_type="same_game"),
            slate(),
            NFL,
        ),
        # No line is a whole number, and a moneyline has none.
        (BOOST, [event(book("fanduel", moneyline(-150, 130), spread(-110, -110)))], NFL),
        # No other sport's chances are measured.
        (
            promotion("profit_boost", boost=30, max_stake=50, sport=NBA),
            [event(book("fanduel", spread(-110, -110, -3.0)), sport=NBA)],
            NBA,
        ),
        (
            promotion("profit_boost", boost=30, max_stake=50, markets=["player_points"]),
            [event(book("fanduel", points("Scorer", 25.0, -110, -110)))],
            NFL,
        ),
    ],
    ids=["same-game", "half points", "NBA", "prop"],
)
def test_the_past_results_are_not_read_for_a_line_they_say_nothing_of(
    entry: AnyPromotion, games: list[Event], sport: str
) -> None:
    def refuse() -> PushChances:
        raise AssertionError("nothing here needs the past results")

    lazy = LazyPushes(refuse)

    found, without = one(entry, games, lazy, sport), one(entry, games, None, sport)

    assert found == without


# What the report says


def landed_on(point: str, side: str, chance: str) -> str:
    """The line on how a team's game can land on its spread, up to what comes back."""
    return (
        f"The {side} by exactly {point}, which is a push: {{back}}. {chance} of the 430 NFL games "
        "from 2015 to 2026 that closed at this spread landed on it."
    )


WINS_BY_3 = landed_on("3", "Home Team can win", "10.0%")
SO_IT_WINS = " So it wins 43.3% of the time and loses 46.7%, and "


def test_a_play_that_can_push_says_how_often_and_that_its_value_counts_it() -> None:
    said = lines(BOOST, whole_spread(), ON_THREE)

    start = said.index("    Home Team -3 +100 at FanDuel")
    back = "the stake comes back, and the boost is counted as used up"
    pushes = f"      {WINS_BY_3.format(back=back)}{SO_IT_WINS}the expected value counts that."
    assert said[start + 2] == (
        "      Fair chance 48.1% from 2 books if it is not a push. Price seen 12 min ago."
    )
    assert said[start + 4 : start + 11] == [
        pushes,
        "    Stake: $50.00",
        "    Expected value: $4.83",
        "  With a hedge, on the same bet:",
        "    Hedge: $61.76 on Away Team +3 -116 at DraftKings. Price seen 12 min ago.",
        (
            "    Locks in $3.24 if it is not a push: $3.24 if the first bet wins, $3.24 if the "
            "hedge wins."
        ),
        (
            "    A push, 10.0% of the time, is one on both: both stakes come back and nothing is "
            "locked in."
        ),
    ]
    # The past results it rests on are credited, and the old sentences are gone.
    assert RESULTS_NOTE in said
    assert f"    {optimizer.PUSH}" not in said
    assert f"    {optimizer.HEDGE_PUSH}" not in said


def test_an_alternate_spread_says_which_games_were_counted() -> None:
    said = lines(promotion("profit_boost", **FAR), far_from_its_own(), LazyPushes(lambda: PAST))

    pushes = (
        "      The Home Team can win by exactly 3, which is a push: the stake comes back, and the "
        "boost is counted as used up. 5.0% of the 100 NFL games in 2024 that closed at this "
        "game's spread of 7 ended with the underdog winning by exactly 3. So it wins 20.0% of "
        "the time and loses 75.0%, and the expected value counts that."
    )
    assert pushes in said


def test_a_main_spread_between_two_of_the_books_names_the_number_halfway() -> None:
    # Two books at 3 and two at 2.5: the game's own spread is 2.75, which no book offers.
    owner = [book(key, spread(-105, -115, -3.0)) for key in ("fanduel", "draftkings")]
    others = [book(key, spread(-120, 100, -2.5)) for key in ("betmgm", "pinnacle")]
    past = PushChances([*closed_at(3.0, {3: 10}, 20), *closed_at(2.5, {3: 8}, 20)], min_games=200)
    entry = promotion("profit_boost", boost=30, max_stake=50, markets=["spreads"], min_odds=-110)

    said = "\n".join(lines(entry, [event(*owner, *others)], LazyPushes(lambda: past)))

    assert "    Home Team -3 -105 at FanDuel\n" in said
    assert (
        "9.0% of the 200 NFL games in 2024 that closed within 0.25 points of this game's spread "
        "of 2.75 ended with the favourite winning by exactly 3."
    ) in said


def line_at(name: str, point: float, market: str = "spreads") -> Leg:
    """A leg on one side of a line, at a price that does not matter here."""
    game = event()
    outcome = Outcome(name, 1.9, point)
    return Leg(game, "fanduel", market, outcome, NOW, FairChance(0.5, 5))


# The words before what the games ended with, for the made-up games closed at each spread.
OF_THE_HUNDRED = "of the 100 NFL games in 2024 that closed at this"
OF_SEVEN = f"{OF_THE_HUNDRED} game's spread of 7 ended"


@pytest.mark.parametrize(
    ("point", "own", "said"),
    [
        # The line is the game's own spread, or its own is not known.
        (-7.0, -7.0, f"8.0% {OF_THE_HUNDRED} spread landed on it."),
        (7.0, 7.0, f"8.0% {OF_THE_HUNDRED} spread landed on it."),
        (-3.0, None, f"10.0% {OF_THE_HUNDRED} spread landed on it."),
        # An underdog giving points, and the favourite taking them.
        (-3.0, 7.0, f"5.0% {OF_SEVEN} with the underdog winning by exactly 3."),
        (3.0, -7.0, f"5.0% {OF_SEVEN} with the underdog winning by exactly 3."),
        # A favourite giving fewer than the game's own, and the underdog taking them.
        (-3.0, -7.0, f"6.0% {OF_SEVEN} with the favourite winning by exactly 3."),
        (3.0, 7.0, f"6.0% {OF_SEVEN} with the favourite winning by exactly 3."),
        (0.0, 7.0, f"1.0% {OF_SEVEN} in a tie."),
        # No game ended so.
        (-10.0, -7.0, f"0.0% {OF_SEVEN} with the favourite winning by exactly 10."),
    ],
)
def test_the_report_says_which_side_had_to_win_and_by_how_many(
    point: float, own: float | None, said: str
) -> None:
    found = PAST.spread(point, own)

    assert found is not None
    text = landed(found, line_at("Home Team", point))
    assert text == said


def test_the_report_says_how_far_out_the_games_counted_go() -> None:
    games = [PastGame(2020, 7.0, -3, None, 40), PastGame(2024, 6.0, 7, None, 40)]
    past = PushChances(games, min_games=2)
    leg = line_at("Home Team", -3.0)

    texts = [
        landed(found, leg) for own in (7.0, 6.5) if (found := past.spread(-3.0, own)) is not None
    ]

    which = "50.0% of the 2 NFL games from 2020 to 2024 that closed within"
    ended = "ended with the underdog winning by exactly 3."
    assert texts == [
        f"{which} 1 point of this game's spread of 7 {ended}",
        f"{which} 0.5 points of this game's spread of 6.5 {ended}",
    ]


def test_the_report_says_that_half_are_counted_where_no_team_is_the_favourite() -> None:
    margins = (3, -3, 3, 0, 7)
    past = PushChances([PastGame(2024, 0.0, margin, None, 40) for margin in margins], min_games=5)

    by_three, tie = past.spread(-3.0, 0.0), past.spread(0.0, 0.0)

    assert by_three is not None
    assert tie is not None
    texts = [
        landed(by_three, line_at("Home Team", -3.0)),
        landed(tie, line_at("Home Team", 0.0)),
    ]
    assert texts == [
        (
            "60.0% of the 5 NFL games in 2024 that closed at this game's spread of 0 ended with "
            "either team winning by exactly 3, and half of those are counted, 30.0%."
        ),
        "20.0% of the 5 NFL games in 2024 that closed at this spread landed on it.",
    ]


@pytest.mark.parametrize(
    ("kind", "settings", "back"),
    [
        (
            "bonus_bet",
            {"amount": 25},
            "the bonus bet comes back as one, counted at 70% of its face value",
        ),
        (
            "no_sweat",
            {"max_stake": 100},
            "the stake comes back, and the no-sweat is counted as used up",
        ),
        (
            "bet_and_get",
            {"stake": 5, "bonus": 100},
            "the stake comes back, and no reward is counted",
        ),
    ],
)
def test_each_kind_says_what_comes_back_on_a_push(
    kind: str, settings: dict[str, object], back: str
) -> None:
    said = lines(promotion(kind, **settings), whole_spread(), ON_THREE)

    pushes = f"      {WINS_BY_3.format(back=back)}{SO_IT_WINS}the expected value counts that."
    assert pushes in said


def test_a_pushed_bonus_bet_comes_back_beside_the_hedge_s_stake() -> None:
    said = lines(promotion("bonus_bet", amount=25), whole_spread(), ON_THREE)

    start = said.index("  With a hedge, on the same bet:")
    assert said[start + 3] == (
        "    A push, 10.0% of the time, is one on both: the hedge's stake comes back, and the "
        "bonus bet comes back as one, counted at 70% of its face value."
    )


def test_a_deposit_match_says_a_pushed_bet_is_made_again() -> None:
    entry = promotion("deposit_match", amount=100, wagering=500)

    said = lines(entry, whole_spread(), ON_THREE)

    back = "the stake comes back and is counted as not wagered, so the bet is made again"
    leaves = "a push leaves the expected value as it is."
    pushes = f"      {WINS_BY_3.format(back=back)}{SO_IT_WINS}{leaves}"
    assert pushes in said
    assert (
        "    A push, 10.0% of the time, is one on both: both stakes come back, and the two bets "
        "are made again."
    ) in said


def test_a_boosted_price_says_it_is_used_up_by_a_push() -> None:
    entry = promotion(
        "boosted_price",
        odds=130,
        max_stake=20,
        games=["Home Team"],
        market="spreads",
        pick="Home Team",
        point=-3,
        kickoff_to=NOW + timedelta(days=7),
    )

    said = "\n".join(lines(entry, whole_spread(), ON_THREE))

    assert "the stake comes back, and the boosted price is counted as used up." in said


def test_a_hedge_on_another_bet_that_can_push_says_how_often() -> None:
    # The longer total is the best play alone, and the spread is the only bet with a hedge.
    games = [
        event(
            book("fanduel", spread(100, -120, -3.0), total(115, -135, 44.5)),
            book("draftkings", spread(-104, -116, -3.0)),
            book("pinnacle", total(105, -125, 44.5)),
        )
    ]

    said = lines(BOOST, games, ON_THREE)

    start = said.index("  With a hedge, on a different bet:")
    assert said[start + 1] == "    Home Team -3 +100 at FanDuel"
    pushes = WINS_BY_3.format(back="the hedge pushes with it")
    assert said[start + 5] == f"      {pushes}"


SPREADS = {"markets": ["spreads"], "max_stake": 25}
COMES_OUT = (
    "    A leg that pushes comes out, and the legs left are paid at their own prices multiplied, "
)


@pytest.mark.parametrize(
    ("entry", "games", "kept"),
    [
        (
            promotion("parlay_boost", boost_by_legs={2: 10, 3: 30, 4: 60}, **SPREADS),
            slate(),
            ("with a boost of 30% for 3 left, a boost of 10% for 2 left and no boost for 1 left."),
        ),
        # No article stands before the figure: "a 8%" and "a 11%" would read wrongly.
        (
            promotion("parlay_boost", boost_by_legs={2: 8, 3: 11, 4: 60}, **SPREADS),
            slate(),
            ("with a boost of 11% for 3 left, a boost of 8% for 2 left and no boost for 1 left."),
        ),
        (
            promotion("parlay_boost", boost=30, legs=3, **SPREADS),
            slate(),
            "with no boost, since the promotion gives none for that many legs.",
        ),
        (
            promotion("profit_boost", boost=60, parlays=True, **SPREADS),
            [slate()[0], slate()[3]],
            "with the same 60% boost. If every leg pushes, the stake comes back.",
        ),
        (
            promotion("parlay_insurance", legs=3, **SPREADS),
            slate(),
            ("and no refund is counted if one of them loses, since the promotion asks for 3 legs."),
        ),
    ],
    ids=["grows", "eight and eleven", "three legs", "a single too", "insurance"],
)
def test_a_parlay_says_what_the_legs_left_are_paid(
    entry: AnyPromotion, games: list[Event], kept: str
) -> None:
    said = lines(entry, games, LANDINGS)

    assert f"{COMES_OUT}{kept} The expected value counts that." in said
    together = [line for line in said if line.startswith("    Together ")]
    if_none_pushes = [line for line in together if line.endswith(" if no leg pushes")]
    assert len(together) == 1
    assert if_none_pushes == together
    leg = "The {side} by exactly 3, which is a push: it comes out of the parlay. 10.0% of the 430 "
    ways = [leg.format(side="Home Team can win"), leg.format(side="Away Team can lose")]
    assert any(way in line for way in ways for line in said)


def test_a_parlay_with_one_leg_s_chance_known_says_the_other_s_is_not_counted() -> None:
    entry = promotion("parlay_insurance", legs=3, **SPREADS)

    known, partly, unknown = (
        lines(entry, slate(), KnownPushes(chances))
        for chances in (LANDINGS.chances, {("spreads", 3.0): 0.1}, {})
    )

    other, usual = f"    {optimizer.OTHER_LEG_PUSH}", f"    {optimizer.PARLAY_PUSH}"
    assert [other in said for said in (known, partly, unknown)] == [False, True, False]
    assert [usual in said for said in (known, partly, unknown)] == [False, False, True]
    assert not any(" if no leg pushes" in line for line in unknown)


def test_results_that_cannot_be_read_are_named_once_and_nothing_is_counted() -> None:
    def offline() -> PushChances:
        raise NflverseError("Could not load nflverse's results: offline")

    lazy = LazyPushes(offline)
    entries = [BOOST, promotion("no_sweat", max_stake=100)]
    found = recommend(entries, {NFL: whole_spread()}, NOW, pushes=lazy)
    usual = recommend(entries, {NFL: whole_spread()}, NOW)

    said = render_text(PromoReport(NOW, found, push_error=lazy.error)).splitlines()

    assert found == usual
    why = (
        "The chance of a push could not be worked out (Could not load nflverse's results: "
        "offline), so no expected value on a whole-number line counts it."
    )
    named, plays = said.count(why), said.count(f"    {optimizer.PUSH}")
    assert (named, plays) == (1, 2)
    assert RESULTS_NOTE not in said


def test_a_failed_read_is_not_named_when_no_play_needed_it() -> None:
    # The whole-number line was looked at and not picked, and the NBA's are never counted.
    half = event(
        book("fanduel", total(115, -135, 44.5)), book("draftkings", total(105, -125, 44.5))
    )
    nba = event(book("fanduel", spread(-105, -115, -3.0)), sport=NBA)
    hoops = promotion("profit_boost", boost=30, max_stake=50, sport=NBA)
    found = recommend([BOOST, hoops], {NFL: [half], NBA: [nba]}, NOW)

    said = render_text(PromoReport(NOW, found, push_error="offline"))

    assert "could not be worked out" not in said
    assert optimizer.PUSH in said
