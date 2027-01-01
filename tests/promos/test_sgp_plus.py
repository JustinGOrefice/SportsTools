"""SGP+ and SGPx: a same-game parlay with legs from other games in one bet. Every game and
price here is made up."""

import math
from dataclasses import replace
from datetime import timedelta
from zoneinfo import ZoneInfo

import pytest

from sportstools import cli
from sportstools.api.reports import same_game_check
from sportstools.bets.bankroll import BankrollRules, standing
from sportstools.bets.commands import LoggedBets
from sportstools.betting import promo_markets
from sportstools.odds.models import OWNER_BOOKS, Event, Market
from sportstools.odds.the_odds_api import NBA, NCAAB, NFL
from sportstools.promos import sgp_plus
from sportstools.promos.models import AnyPromotion, ParlayBoost, ProfitBoost
from sportstools.promos.optimizer import ONLY_SAME_GAME, Recommendation, recommend
from sportstools.promos.players import Players
from sportstools.promos.plays import same_game_play
from sportstools.promos.report import (
    COUNTS_EVERY_LEG,
    LOG_IT,
    LOG_IT_ON_THE_PAGE,
    PromoReport,
    check_lines,
    how_to_log,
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
    UPDATED,
    book,
    event,
    moneyline,
    points,
    price,
    promotion,
    spread,
    total,
)
from tests.test_betting import MAIN_LISTED

LOCAL_NOW = NOW.astimezone(ZoneInfo("America/New_York"))
NHL = "icehockey_nhl"
NO_SGP_PLUS = (
    "The tool found no SGP+ that fits it. One needs a same-game parlay from one game, a leg "
    "from another, and a boost on three to 5 legs."
)
PLAYERS = Players([("Pat Passer", "Hosts 1", "QB")])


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
    """A game between Hosts and Guests of this number, priced alike at each of the owner's
    books: by default at -110 a side for the spread and the total."""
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
        *(book(key, *priced) for key in OWNER_BOOKS),
        event_id=f"game-{number}",
        home_team=names["Home Team"],
        away_team=names["Away Team"],
        kickoff=KICKOFF + timedelta(hours=number),
        sport=sport,
    )


def found_for(entry: AnyPromotion, *games: Event, players: Players | None = None) -> Recommendation:
    by_sport: dict[str, list[Event]] = {}
    for each in games:
        by_sport.setdefault(each.sport, []).append(each)
    (found,) = recommend([entry], by_sport, LOCAL_NOW, players=players)
    return found


def listed(
    entry: AnyPromotion, *games: Event, players: Players | None = None
) -> list[SameGameParlay]:
    """The SGP+ listed, without the same-game parlays listed before them."""
    found = found_for(entry, *games, players=players)
    return [parlay for parlay in found.same_game if parlay.others]


def report_on(found: Recommendation) -> list[str]:
    return render_text(PromoReport(LOCAL_NOW, (found,))).splitlines()


def with_props(each: Event, *props: Market) -> Event:
    """The game with these player props at both books."""
    return replace(
        each,
        books=tuple(replace(priced, markets=(*priced.markets, *props)) for priced in each.books),
    )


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

    said, none = found.remarks
    assert said.startswith(
        "It is for same-game parlays and SGP+ alone, and no same-game parlay fits it: the tool "
        "lists same-game parlays from NFL, "
    )
    assert none == NO_SGP_PLUS


def test_a_same_game_boost_that_takes_one_does_not_say_it_is_for_one_game_alone() -> None:
    entry = boost(parlay_type="same_game", book="draftkings")

    assert found_for(entry, game(1), game(2)).remarks == (
        "It is for same-game parlays and SGPx alone, whose price the book sets itself, so no "
        "parlay of single legs across games is recommended.",
    )


def test_what_alone_fits_is_named_by_what_is_listed() -> None:
    games = [game(1), game(2)]
    # Two games have no parlay of three legs across games.
    only_plus = found_for(boost(), *games)
    markets = ["h2h", "spreads", "totals"]
    both = found_for(boost(markets=markets, book="draftkings"), full(1), full(2))
    neither = found_for(boost(markets=markets, sgp_plus=None), full(1))

    assert all(parlay.others for parlay in only_plus.same_game)
    assert only_plus.remarks == ("Only the SGP+ below fit this promotion's limits.",)
    assert {bool(parlay.others) for parlay in both.same_game} == {True, False}
    assert both.remarks == (
        "Only the same-game parlays and SGPx below fit this promotion's limits.",
    )
    assert neither.same_game
    assert neither.remarks == (ONLY_SAME_GAME,)


def test_a_sport_with_no_same_game_parlays_says_only_that() -> None:
    games = [game(1, sport=NHL), game(2, sport=NHL)]
    found = found_for(boost(sport=NHL), *games)
    alone = found_for(boost(sport=NHL, parlay_type="same_game"), *games)

    assert not found.same_game
    assert NO_SGP_PLUS not in found.remarks
    (said,) = alone.remarks
    assert said.startswith(
        "It is for same-game parlays and SGP+ alone, and the tool lists neither for the NHL: "
    )


def test_at_most_three_are_listed_each_on_another_games_parlay() -> None:
    bets = listed(boost(min_legs=3, legs=None), *(game(number) for number in range(1, 7)))

    assert len(bets) == sgp_plus.SHOWN
    assert len({bet.event.event_id for bet in bets}) == sgp_plus.SHOWN
    values = [bet.expected_value for bet in bets]
    assert values == sorted(values, reverse=True)


def full(number: int, home: int = -165, away: int = 140, point: float = -3.5) -> Event:
    """A game with its moneyline as well, and the spread and the total at -110 a side."""
    return game(
        number,
        moneyline(home, away),
        spread(-110, -110, point),
        total(-110, -110, 40.5 + number),
    )


def test_one_without_a_moneyline_beside_a_spread_is_listed_where_the_best_all_have_both() -> None:
    entry = boost(markets=["h2h", "spreads", "totals"])
    found = found_for(entry, full(1, -225, 185, -5.5), full(2), full(3))
    bets = [parlay for parlay in found.same_game if parlay.others]

    # The favourite's moneyline with the underdog's spread is worth the most in every game.
    assert [bet.linked for bet in bets] == [True, True, False]
    values = [bet.expected_value for bet in bets]
    assert values == sorted(values, reverse=True)
    assert values[-1] > 0.0
    # The report names it, since the app may refuse the two others.
    last = len(found.same_game)
    assert (
        "    If the app will not combine a game's moneyline with its spread, try parlay "
        f"{last}, which does not have both from one game."
    ) in report_on(found)


def test_a_losing_one_without_both_does_not_keep_out_one_worth_taking() -> None:
    entry = boost(sport=NCAAB, markets=["h2h", "spreads", "totals"], min_odds=500)
    games = [
        game(
            1,
            moneyline(-900, 600),
            spread(-105, -115, -13.5),
            total(-105, -115, 140.5),
            sport=NCAAB,
        ),
        game(
            2,
            moneyline(-175, 145),
            spread(-110, -110, -3.5),
            total(-105, -115, 141.5),
            sport=NCAAB,
        ),
    ]

    bets = listed(entry, *games)

    # The best on the first game has no such pair, and loses money at the price expected.
    assert any(not bet.linked and bet.expected_value < 0.0 for bet in bets)
    assert any(not bet.linked and bet.expected_value > 0.0 for bet in bets)
    assert len(bets) == len(set(map(pair_name, bets))) <= sgp_plus.SHOWN


def test_one_without_both_is_found_where_none_with_both_fits_the_limits() -> None:
    entry = boost(markets=["h2h", "spreads", "totals"], min_odds=300, max_odds=400)

    bets = listed(entry, full(1, -450, 340, -9.5), full(2, -450, 340, -9.5))

    # The favourite's moneyline with the underdog's spread takes every place in the search,
    # and with a leg beside it pays more than +400.
    (bet,) = bets
    assert not bet.linked
    assert bet.expected_value > 0.0
    assert price(300) <= bet.likely_price
    assert bet.break_even <= price(400)


def test_one_without_both_is_left_out_where_it_would_lose() -> None:
    # A small boost pays for the likelier pair alone.
    entry = boost(boost=12, markets=["h2h", "spreads", "totals"])
    bets = listed(entry, full(1), full(2), full(3))
    apart = listed(boost(boost=12), full(1), full(2), full(3))

    assert all(bet.linked and bet.expected_value > 0.0 for bet in bets)
    assert apart
    assert all(bet.expected_value < 0.0 for bet in apart)


def test_a_spread_beside_another_games_moneyline_is_not_such_a_pair() -> None:
    entry = boost(sport=NBA, markets=["h2h", "spreads", "totals"])
    games = [
        game(1, moneyline(-150, 120), spread(-115, -105, -2.5), total(-115, -105), sport=NBA),
        game(2, moneyline(-260, 215), spread(-115, -105, -6.5), total(-110, -110), sport=NBA),
    ]
    found = found_for(entry, *games)
    numbers = [n for n, parlay in enumerate(found.same_game, start=1) if parlay.others]

    assert any(
        {"h2h", "spreads"} <= {leg.market for leg in bet.every_leg} and not bet.linked
        for bet in found.same_game
    )
    assert (
        "    If the app will not combine a game's moneyline with its spread, try parlay "
        f"{numbers[0]} or {numbers[1]}, which do not have both from one game."
    ) in report_on(found)


def test_every_one_can_have_both_where_no_other_is_priced() -> None:
    # With no total, a game's only pair is its moneyline and its spread.
    found = found_for(boost(markets=["h2h", "spreads"]), full(1), full(2), full(3))

    assert len(found.same_game) == sgp_plus.SHOWN
    assert all(bet.linked and bet.others for bet in found.same_game)
    assert "    If the app will not combine a moneyline with a spread, try the next one." in (
        report_on(found)
    )


def test_two_other_legs_are_never_from_one_game() -> None:
    entry = boost(legs=4, markets=["h2h", "spreads", "totals"])
    # Both teams' moneylines in the second game would look worth taking, and cannot both win.
    short = game(2, moneyline(-300, 260), total(-104, -116, 42.5))
    assert not listed(entry, game(1), short)

    for legs in (4, 5):
        bets = listed(boost(legs=legs), *(game(number) for number in range(1, 6)))
        assert bets
        for bet in bets:
            assert len({each.event_id for each in bet.events}) == len(bet.others) + 1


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
            for over_or_under in singles[own][2:]:
                for others in _picks(rest, count - 2):
                    chosen = [side, over_or_under, *others]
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

    three_or_more = listed(entry, *games)
    four = listed(boost(markets=["h2h", "spreads", "totals"], legs=4), *games)

    assert three_or_more
    assert all(3 <= len(bet.every_leg) <= 5 for bet in three_or_more)
    # With two games, four legs are all three of one and one of the other.
    assert [(len(bet.legs), len(bet.others)) for bet in four] == [(3, 1), (3, 1)]


def test_a_player_prop_goes_in_the_same_game_part() -> None:
    entry = boost(markets=["totals", "player_pass_yds"])
    passing = points("Pat Passer", 250.5, -110, -110, "player_pass_yds")
    games = [with_props(game(1), passing), game(2)]

    bets = listed(entry, *games, players=PLAYERS)

    assert bets
    assert all(bet.has_prop and bet.event.event_id == "game-1" for bet in bets)
    assert "Pat Passer passing yards: " in pair_name(bets[0])


def low_lines(sure: int, other: int) -> list[Market]:
    """A quarterback's attempts and completions on low lines, each at these prices."""
    return [
        points("Pat Passer", 24.5, sure, other, "player_pass_attempts"),
        points("Pat Passer", 14.5, sure, other, "player_pass_completions"),
    ]


@pytest.mark.parametrize("settings", [{"legs": 3, "min_odds": 300}, {"legs": 2}])
def test_two_near_certain_props_that_go_together_make_no_parlay(
    settings: dict[str, object],
) -> None:
    # Their link takes the pair's likely price under the stake itself, which is no price.
    markets = ["totals", "player_pass_attempts", "player_pass_completions"]
    entry = boost(markets=markets, **settings)
    first = game(1)
    fanduel, draftkings, betmgm = first.books
    first = replace(
        first,
        books=(
            replace(fanduel, markets=(*fanduel.markets, *low_lines(-5000, 1600))),
            replace(draftkings, markets=(*draftkings.markets, *low_lines(-900, 550))),
            betmgm,
        ),
    )

    found = found_for(entry, first, game(2), game(3), players=PLAYERS)

    assert found.same_game
    overs = {("Over", 24.5), ("Over", 14.5)}
    for parlay in found.same_game:
        assert not overs <= {(leg.outcome.name, leg.outcome.point) for leg in parlay.legs}


@pytest.mark.parametrize("takes_one", [True, None])
def test_two_props_that_cannot_both_win_make_no_parlay(takes_one: bool | None) -> None:
    # Many attempts beside few completions, each a long shot, have no chance left together.
    entry = boost(
        markets=["totals", "player_pass_attempts", "player_pass_completions"], sgp_plus=takes_one
    )
    first = with_props(
        game(1),
        points("Pat Passer", 45.5, 2500, -8000, "player_pass_attempts"),
        points("Pat Passer", 12.5, -8000, 2500, "player_pass_completions"),
    )

    found = found_for(entry, first, game(2), players=PLAYERS)

    assert found.same_game
    never = {("Over", 45.5), ("Under", 12.5)}
    for parlay in found.same_game:
        assert not never <= {(leg.outcome.name, leg.outcome.point) for leg in parlay.legs}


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


@pytest.mark.parametrize(
    ("key", "name"), [("fanduel", "SGP+"), ("draftkings", "SGPx"), ("betmgm", "SGP+")]
)
def test_the_bet_has_the_name_its_book_gives_it(key: str, name: str) -> None:
    found = found_for(boost(book=key), game(1), game(2))
    text = render_text(PromoReport(LOCAL_NOW, (found,)))

    assert any(parlay.others for parlay in found.same_game)
    assert f"  {name} to look" in text


def test_a_total_from_another_game_says_which() -> None:
    entry = boost()
    (bet,) = listed(entry, game(1), game(2, total(-110, -110, 51.5)))

    assert pair_name(bet).endswith(" 51.5 in Guests 2 at Hosts 2")


@pytest.mark.parametrize(
    ("market", "name"),
    [
        ("player_rebounds", "rebounds"),
        ("player_assists_alternate", "assists"),
        ("player_points_rebounds_assists", "points, rebounds and assists"),
        # One with no name of its own is read off The Odds API's key.
        ("player_double_double", "double double"),
    ],
)
def test_a_prop_from_another_game_says_which_statistic(market: str, name: str) -> None:
    entry = boost(sport=NBA, markets=["spreads", "totals", market])
    guard = points("Jo Guard", 5.5, 130, -110, market)
    # The prop is the only leg the second game has.
    only = replace(
        game(2, sport=NBA),
        books=tuple(book(key, guard) for key in ("fanduel", "draftkings")),
    )

    (bet,) = listed(entry, game(1, spread(-110, -110, -4.5), total(-110, -110), sport=NBA), only)

    assert pair_name(bet).endswith(f" + Jo Guard {name}: {bet.others[0].outcome.name} 5.5")
    assert any(
        line.startswith("       Guests 2 at Hosts 2, ") and f": Jo Guard {name}: " in line
        for line in report_on(found_for(entry, bet.event, only))
    )


def test_a_game_that_moves_in_the_day_leaves_the_words_as_they_were() -> None:
    entry = boost(legs=4)
    games = [game(1), game(2, spread(-110, -110)), game(3, spread(-110, -110))]
    moved = [*games[:1], replace(games[1], kickoff=games[1].kickoff + timedelta(hours=5)), games[2]]

    names = [pair_name(listed(entry, *slate)[0]) for slate in (games, moved)]

    assert " in " not in names[0]
    # The log knows a bet that was typed in by these words.
    assert names[0] == names[1]


def test_a_leg_from_another_game_counts_in_the_notes() -> None:
    # Only the second game's spread is on a whole number, and its prices are the oldest.
    old = replace(spread(-110, -110, -3.0), updated=UPDATED - timedelta(minutes=40))
    found = found_for(boost(), game(1), game(2, old))
    lines = report_on(found)

    (bet,) = found.same_game
    assert pair_name(bet).endswith("3")
    assert any(line.startswith("    A leg on a whole number, as in parlay 1, ") for line in lines)
    assert any(line.endswith("Prices seen 52 min ago.") for line in lines)
    # A spread names its team, so its game goes without saying.
    assert " in Guests 2 at " not in pair_name(bet)


def test_the_same_game_heading_is_left_out_with_nothing_under_it() -> None:
    entry = boost(sport=NBA, legs=4, markets=["h2h", "spreads", "totals"])
    games = [
        game(number, moneyline(-240, 198), spread(-110, -110, -6.5), total(-110, -110), sport=NBA)
        for number in (1, 2)
    ]
    found = found_for(entry, *games)
    lines = report_on(found)

    assert found.same_game
    assert all(parlay.others for parlay in found.same_game)
    assert not any(line.startswith("  Same-game parlays to look up") for line in lines)
    assert any(line.startswith("  SGP+ to look up") for line in lines)
    # What it says of three legs from one game is of parlays listed alone.
    assert not any("three legs from one game are always" in line for line in lines)


def test_the_price_check_of_one_marks_a_stake_over_the_bankroll_rules() -> None:
    entry = boost()
    (bet,) = listed(entry, game(3), game(1, spread(-110, -110, -4.5)))
    rules = BankrollRules(budget=500, max_stake=5, loss_limit=500)

    lines = check_lines(
        check(entry, bet, price(650)), entry, LOCAL_NOW, standing(rules, [], LOCAL_NOW)
    )

    stake = lines.index("  Stake: $10.00, with the 25% boost")
    assert lines[stake + 1] == (
        "    This stake is over your bankroll rules: the maximum stake allows $5.00."
    )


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
    assert values["kickoff"] == KICKOFF + timedelta(hours=1)
    assert values["event"] == "Guests 3 at Hosts 3 + Guests 1 at Hosts 1"
    assert values["leg_count"] == 3
    logged = values["legs"]
    assert isinstance(logged, list)
    assert [leg["event_id"] for leg in logged] == ["game-3", "game-3", "game-1"]
    assert [leg["event"] for leg in logged][-1] == "Guests 1 at Hosts 1"
    # The leg in another sport than the bet's says which.
    assert [leg.get("sport") for leg in logged] == [None, None, NBA]
    # The form says what the boost is on every leg, as the bet is logged with it.
    assert any("with its 25% profit boost" in said for said in same_game_play(entry, found).says())
    # The command names one sport, so a bet in two is better logged from the page, and the
    # command line and the web app both say so.
    assert how_to_log(bet) == LOG_IT_ON_THE_PAGE
    page = same_game_check(found, entry, LOCAL_NOW, LoggedBets())
    assert page.log is not None
    assert page.log.text == LOG_IT_ON_THE_PAGE
    report = PromoReport(LOCAL_NOW, (found_for(entry, *games),))
    assert LOG_IT_ON_THE_PAGE in cli.check_same_game(report, 1, price(650)).splitlines()
    (alone,) = listed(boost(), game(3), game(1, spread(-110, -110, -4.5)))
    assert how_to_log(alone) == LOG_IT
