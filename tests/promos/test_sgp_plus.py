"""SGP+ and SGPx: a same-game parlay with legs from other games in one bet. Every game and
price here is made up."""

import math
from dataclasses import replace
from datetime import timedelta
from zoneinfo import ZoneInfo

import pytest

from sportstools.betting import promo_markets
from sportstools.odds.models import Event, Market
from sportstools.odds.the_odds_api import NBA, NCAAB, NFL
from sportstools.promos import sgp_plus
from sportstools.promos.models import AnyPromotion, ParlayBoost, ProfitBoost
from sportstools.promos.optimizer import NO_SAME_GAME, Recommendation, recommend
from sportstools.promos.report import (
    COUNTS_EVERY_LEG,
    PromoReport,
    check_lines,
    log_command,
    log_values,
    pair_name,
    render_text,
)
from sportstools.promos.same_game import (
    SameGameParlay,
    boost_for,
    check,
    game_parlays,
    needs_spread,
    sgp_plus_boosts,
)
from tests.promos.builders import (
    KICKOFF,
    NOW,
    book,
    event,
    moneyline,
    price,
    promotion,
    spread,
    total,
)
from tests.test_betting import MAIN_LISTED

LOCAL_NOW = NOW.astimezone(ZoneInfo("America/New_York"))
NHL = "icehockey_nhl"
NO_SGP_PLUS = (
    "No SGP+ fits it. One needs a same-game parlay from one game, a leg from another, and a "
    "boost on three to 5 legs."
)


def boost(**settings: object) -> ParlayBoost:
    values: dict[str, object] = {
        "boost": 25,
        "legs": 3,
        "max_stake": 10,
        "markets": ["spreads", "totals"],
        "sgp_plus": True,
    } | settings
    found = promotion("parlay_boost", **{key: value for key, value in values.items() if value})
    assert isinstance(found, ParlayBoost)
    return found


def game(number: int, *markets: Market, sport: str = NFL) -> Event:
    """A game between Hosts and Guests of this number, priced alike at both books: by
    default at -110 a side for the spread and the total."""
    names = {"Home Team": f"Hosts {number}", "Away Team": f"Guests {number}"}
    priced = [
        replace(
            market,
            outcomes=tuple(
                replace(outcome, name=names.get(outcome.name, outcome.name))
                for outcome in market.outcomes
            ),
        )
        for market in markets or (spread(-110, -110), total(-110, -110, 40.5 + number))
    ]
    return event(
        book("fanduel", *priced),
        book("draftkings", *priced),
        event_id=f"game-{number}",
        home_team=names["Home Team"],
        away_team=names["Away Team"],
        kickoff=KICKOFF + timedelta(hours=number),
        sport=sport,
    )


def found_for(entry: AnyPromotion, *games: Event) -> Recommendation:
    by_sport: dict[str, list[Event]] = {}
    for each in games:
        by_sport.setdefault(each.sport, []).append(each)
    (found,) = recommend([entry], by_sport, LOCAL_NOW)
    return found


def listed(entry: AnyPromotion, *games: Event) -> list[SameGameParlay]:
    """The SGP+ listed, without the same-game parlays listed before them."""
    return [parlay for parlay in found_for(entry, *games).same_game if parlay.others]


def test_a_pair_from_one_game_goes_with_a_leg_from_another() -> None:
    bets = listed(boost(), game(1), game(2))

    assert len(bets) == 2
    for bet in bets:
        (other,) = bet.others
        assert len(bet.legs) == 2
        assert len(bet.every_leg) == 3
        assert {leg.event.event_id for leg in bet.legs} == {bet.event.event_id}
        assert other.event.event_id != bet.event.event_id
        # Three even legs, unlinked, at -110 each.
        assert bet.probability == pytest.approx(0.125)
        assert bet.likely_price == pytest.approx(price(-110) ** 3)
        assert bet.separate_price == pytest.approx(price(-110) ** 3)
        # $10 at 25% more than +596: an eighth of the time it makes $74.47, and else loses $10.
        won = 10.0 * (price(-110) ** 3 - 1.0) * 1.25
        assert bet.expected_value == pytest.approx(0.125 * won - 0.875 * 10.0)
        assert bet.break_even == pytest.approx(1.0 + 7.0 / 1.25)


def test_only_a_promotion_that_takes_one_lists_them() -> None:
    plain = found_for(boost(sgp_plus=None), game(1), game(2))

    assert not any(parlay.others for parlay in plain.same_game)
    assert not any("SGP+" in remark for remark in plain.remarks)


@pytest.mark.parametrize(
    ("entry", "games"),
    [
        # One game has no other to take a leg from, and two legs cannot be on both.
        (boost(), [game(1)]),
        (boost(legs=2), [game(1), game(2)]),
        # Six legs are more than a same-game parlay here has.
        (boost(legs=6), [game(1), game(2)]),
    ],
)
def test_a_promotion_that_takes_one_says_when_none_fits(
    entry: ParlayBoost, games: list[Event]
) -> None:
    found = found_for(entry, *games)

    assert not any(parlay.others for parlay in found.same_game)
    assert found.remarks[-1] == NO_SGP_PLUS


def test_a_same_game_boost_with_none_keeps_what_it_says_of_same_game_parlays() -> None:
    found = found_for(boost(parlay_type="same_game"), game(1))

    assert found.remarks == (NO_SAME_GAME, NO_SGP_PLUS)


def test_a_sport_with_no_same_game_parlays_says_only_that() -> None:
    found = found_for(boost(sport=NHL), game(1, sport=NHL), game(2, sport=NHL))

    assert not found.same_game
    assert not any("SGP+ fits" in remark for remark in found.remarks)


def test_at_most_three_are_listed_each_on_another_games_parlay() -> None:
    bets = listed(boost(min_legs=3, legs=None), *(game(number) for number in range(1, 7)))

    assert len(bets) == sgp_plus.SHOWN
    assert len({bet.event.event_id for bet in bets}) == sgp_plus.SHOWN
    values = [bet.expected_value for bet in bets]
    assert values == sorted(values, reverse=True)


def test_the_odds_limits_hold_the_whole_bet_and_not_its_same_game_parlay() -> None:
    # The pair alone pays +264 and the bet +596.
    assert listed(boost(min_odds=500), game(1), game(2))
    assert not listed(boost(min_odds=700), game(1), game(2))
    # A price worth taking has to be inside the longest too: +560 is the shortest that is.
    assert listed(boost(max_odds=580), game(1), game(2))
    assert not listed(boost(max_odds=540), game(1), game(2))


def test_a_bet_is_found_inside_short_odds_among_longer_ones() -> None:
    # Only the favourites' moneylines keep the whole price at +300 or shorter.
    games = [
        game(number, moneyline(-300, 250), spread(-110, -110, -7.5), total(-110, -110))
        for number in (1, 2, 3)
    ]
    entry = boost(markets=["h2h", "spreads", "totals"], max_odds=300)

    bets = listed(entry, *games)

    assert bets
    assert all(bet.break_even <= price(300) for bet in bets)


def test_every_leg_is_held_to_the_shortest_a_leg_may_be() -> None:
    games = [game(1), game(2, spread(-150, 130), total(-150, 130))]

    bets = listed(boost(min_leg_odds=-115), *games)

    assert bets
    assert all(leg.price >= price(-115) for bet in bets for leg in bet.every_leg)


def test_the_boost_is_the_one_for_every_leg_of_the_bet() -> None:
    entry = boost(boost=None, legs=None, boost_by_legs={2: 5, 3: 10, 4: 60})
    best = listed(entry, game(1), game(2), game(3))[0]

    # The boost is so much larger on four legs that they are worth the most.
    assert sgp_plus_boosts(entry) == {3: 0.10, 4: 0.60, 5: 0.60}
    assert len(best.every_leg) > 3
    assert boost_for(entry, best) == 60.0


@pytest.mark.parametrize("legs", [3, 4])
def test_the_search_finds_the_best_of_every_bet_on_a_small_slate(legs: int) -> None:
    games = [
        game(1, spread(-105, -115), total(-112, -108)),
        game(2, spread(-118, -102), total(100, -120)),
        game(3, spread(-110, -110), total(-104, -116)),
        game(4, spread(-108, -112), total(-120, 100)),
    ]
    # DraftKings level, so that the longer FanDuel sides are worth a leg.
    level = [game(number) for number in range(1, 5)]
    games = [
        replace(mine, books=(mine.books[0], even.books[1]))
        for mine, even in zip(games, level, strict=True)
    ]
    entry = boost(legs=legs)
    found = listed(entry, *games)[0]

    best = max(_every_value(entry, games, legs))
    assert found.expected_value == pytest.approx(best)


def _every_value(entry: ParlayBoost, games: list[Event], count: int) -> list[float]:
    """What every SGP+ of `count` legs is worth, worked out from the legs' own prices: any
    side with any total of one game, and a leg from each of `count` less two others."""
    singles: dict[str, list[tuple[float, float]]] = {}
    for each in games:
        singles[each.event_id] = [
            (_even(each, market, side), each.books[0].markets[market].outcomes[side].price)
            for market in (0, 1)
            for side in (0, 1)
        ]
    values = []
    for own in singles:
        rest = [each for other, each in singles.items() if other != own]
        for side in singles[own][:2]:
            for points in singles[own][2:]:
                for others in _picks(rest, count - 2):
                    chosen = [side, points, *others]
                    chance = math.prod(leg[0] for leg in chosen)
                    paid = math.prod(leg[1] for leg in chosen)
                    extra = (entry.boost or 0.0) / 100.0
                    values.append(10.0 * (chance * (1.0 + (paid - 1.0) * (1.0 + extra)) - 1.0))
    return values


def _picks(games: list[list[tuple[float, float]]], count: int) -> list[list[tuple[float, float]]]:
    """Every way to take a leg from each of `count` of these games."""
    if count == 0:
        return [[]]
    return [
        [leg, *more]
        for index, legs in enumerate(games)
        for leg in legs
        for more in _picks(games[index + 1 :], count - 1)
    ]


def _even(each: Event, market: int, side: int) -> float:
    """The fair chance of a side as the optimizer finds it, read off a single bet's leg."""
    key = each.books[0].markets[market].key
    name = each.books[0].markets[market].outcomes[side].name
    entry = promotion("profit_boost", boost=25, max_stake=10, markets=[key])
    only = replace(
        each,
        books=tuple(
            replace(
                priced,
                markets=tuple(one for one in priced.markets if one.key == key),
            )
            for priced in each.books
        ),
    )
    (found,) = recommend([entry], {NFL: [only]}, LOCAL_NOW)
    assert found.unhedged is not None
    (leg,) = found.unhedged.legs
    return leg.probability if leg.outcome.name == name else 1.0 - leg.probability


def test_three_legs_of_one_game_go_in_a_bet_of_more_than_three() -> None:
    # A game's moneyline, spread and total are three legs already, so a leg from another game
    # makes four, and a bet of three has only two of them.
    games = [
        game(number, moneyline(-240, 198), spread(-110, -110, -6.5), total(-110, -110))
        for number in (1, 2)
    ]
    entry = boost(markets=["h2h", "spreads", "totals"], legs=None, min_legs=3)

    bets = listed(entry, *games)

    assert bets
    for bet in bets:
        assert len(bet.every_leg) > len(bet.legs)
        assert 3 <= len(bet.every_leg) <= 5


def test_a_bet_longer_than_the_log_takes_is_left_out(monkeypatch: pytest.MonkeyPatch) -> None:
    games = (game(1), game(2))
    assert listed(boost(), *games)

    monkeypatch.setattr(sgp_plus, "LONGEST_PRICE", 6.0)

    assert not listed(boost(), *games)


def test_a_promotion_that_boosts_no_such_bet_weighs_no_parlay_for_one() -> None:
    assert game_parlays(boost(legs=2), [], None, sgp_plus_boosts(boost(legs=2))) == []


def test_a_profit_boost_that_takes_parlays_can_take_one() -> None:
    entry = promotion(
        "profit_boost",
        boost=25,
        max_stake=10,
        parlays=True,
        sgp_plus=True,
        markets=["spreads", "totals"],
    )
    assert isinstance(entry, ProfitBoost)

    assert entry.as_parlay().sgp_plus
    assert listed(entry, game(1), game(2))


def test_the_spreads_are_read_for_the_pair_an_sgp_plus_is_built_on() -> None:
    markets = ["h2h", "totals"]
    entry = boost(sport=NCAAB, markets=markets)

    # Three legs alone list no moneyline with the total, but an SGP+ holds that pair.
    assert needs_spread(entry, NCAAB, markets)
    assert not needs_spread(boost(sport=NCAAB, markets=markets, sgp_plus=None), NCAAB, markets)
    assert not needs_spread(boost(sport=NCAAB, markets=markets, legs=6), NCAAB, markets)
    assert promo_markets([entry], MAIN_LISTED) == {NCAAB: ["h2h", "spreads", "totals"]}


def test_the_report_lists_them_after_the_same_game_parlays() -> None:
    entry = boost(name="SGP boost", book="draftkings", sport=NBA, markets=None)
    games = [
        game(
            number,
            moneyline(-240, 198),
            spread(-110, -110, -6.5),
            total(-110, -110, 220.5 + number),
            sport=NBA,
        )
        for number in (1, 2)
    ]
    found = found_for(entry, *games)
    lines = render_text(PromoReport(LOCAL_NOW, (found,))).splitlines()

    heading = next(index for index, line in enumerate(lines) if line.startswith("  SGPx to look"))
    alone = [parlay for parlay in found.same_game if not parlay.others]
    first = next(parlay for parlay in found.same_game if parlay.others)
    (other,) = first.others
    assert "  Limits: SGPx taken too; sport: basketball_nba" in lines
    # The numbers run on from the same-game parlays', which the price check goes by.
    assert lines[heading + 1] == f"    {len(alone) + 1}. {pair_name(first)}"
    # Each game is named with what is taken in it.
    assert lines[heading + 2].startswith(f"       {first.event.away_team} at ")
    assert lines[heading + 2].endswith(" + ".join(pair_name(first).split(" + ")[:2]))
    assert lines[heading + 3].startswith(f"       {other.event.away_team} at ")
    assert any(line.endswith(COUNTS_EVERY_LEG) for line in lines)
    assert any("parlay 1 to " in line for line in lines)
    # It takes them already, so it is not told to say that it does.
    assert not any("enter that with it" in line for line in lines)


def test_a_total_from_another_game_says_which() -> None:
    entry = boost()
    (bet,) = listed(entry, game(1), game(2, total(-110, -110, 51.5)))

    assert pair_name(bet).endswith(" 51.5 in Guests 2 at Hosts 2")


def test_the_price_check_and_the_log_have_every_leg_by_its_game() -> None:
    entry = boost(name="Weekend SGP+", sport=[NFL, NBA])
    # The pair can only be the NFL game's, which kicks off after the NBA game.
    games = [
        game(3),
        game(1, spread(-110, -110, -4.5), sport=NBA),
    ]
    (bet,) = listed(entry, *games)
    found = check(entry, bet, price(650))

    lines = check_lines(found, entry, LOCAL_NOW)
    command = log_command(found, entry)
    values = log_values(found, entry)

    assert found.worth_taking
    assert f"    {COUNTS_EVERY_LEG}" in lines
    assert "  Stake: $10.00, with the 25% boost" in lines
    assert "--event 'Guests 3 at Hosts 3 + Guests 1 at Hosts 1'" in command
    assert "--legs 3" in command
    # The bet has to be placed before the first of its games.
    assert (
        f"--kickoff {(KICKOFF + timedelta(hours=1)).astimezone(LOCAL_NOW.tzinfo):%Y-%m-%dT%H:%M}"
        in (command)
    )
    assert values["event"] == "Guests 3 at Hosts 3 + Guests 1 at Hosts 1"
    assert values["leg_count"] == 3
    logged = values["legs"]
    assert isinstance(logged, list)
    assert [leg["event_id"] for leg in logged] == ["game-3", "game-3", "game-1"]
    assert [leg["event"] for leg in logged][-1] == "Guests 1 at Hosts 1"
    # The leg in another sport than the bet's says which.
    assert [leg.get("sport") for leg in logged] == [None, None, NBA]
