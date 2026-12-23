"""Same-game parlays of an NBA game's sides and total, measured without past spreads and
totals. Every game and price here is made up."""

import math
from datetime import timedelta
from zoneinfo import ZoneInfo

import pytest

from sportstools.betting import promo_markets
from sportstools.odds.models import Event
from sportstools.odds.pa_markets import PaMarkets
from sportstools.odds.the_odds_api import NBA, NCAAB, NFL
from sportstools.promos import optimizer, same_game
from sportstools.promos.models import ParlayBoost
from sportstools.promos.optimizer import Recommendation, recommend
from sportstools.promos.report import (
    PromoReport,
    check_lines,
    log_command,
    log_values,
    money,
    render_text,
)
from sportstools.promos.same_game import Band, at_likely_price, chance, check, side_total_band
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
from tests.promos.test_same_game_college import (
    MAIN,
    Legs,
    boost,
    game,
    hoops,
    listed,
    notes,
    side_with_total,
    with_points,
)

LOCAL_NOW = NOW.astimezone(ZoneInfo("America/New_York"))

# The parlays of an NBA side with the total that are listed: a spread with either total, and
# a moneyline with the one that winning leans to. The favourite's moneyline beside its own
# spread wins as the spread does, and the underdog's beside its own as the moneyline does.
LISTED = frozenset(
    {
        "favourite covers, over",
        "favourite covers, under",
        "underdog covers, over",
        "underdog covers, under",
        "favourite wins, over",
        "underdog wins, under",
        "favourite wins and covers, over",
        "favourite wins and covers, under",
        "underdog wins and covers, under",
    }
)

LINKED = (
    "    In the NBA a game's margin and its total are counted as unlinked, since no link "
    "between them held up, fitted on earlier seasons and checked on later ones, so the chance "
    "of the sides and the chance of the total multiply."
)
FOUND = (
    "    Over all five seasons together, though, the favourite won with the over a little more "
    "often than unlinked. The later seasons agreed, but the earlier fit was within two errors of "
    "unlinked, so it is not counted. So a moneyline goes with the total only as the "
    "favourite's with the over or the underdog's with the under, at the unlinked chance, "
    "which is likelier to be a little low than high. Covering a spread went the same way, but "
    "by too little to tell from unlinked, so a spread goes with either total, and so does the "
    "favourite's moneyline beside its own spread. Their chance may be a little high for the "
    "favourite's side with the under, or the underdog's with the over."
)
NO_NARROW_WIN = (
    "    In the NBA the favourite's moneyline with the underdog's spread is not listed: that "
    "could not be checked without past spreads."
)
MEASURED = (
    "    The NBA was measured without past spreads and totals, a weaker way than the other "
    "sports had: each game's spread was worked out from its closing win chance, and its total "
    "from the two teams' other games that season. A link would look a little smaller that way "
    "than it is. On the NFL and the college sports, whose lines are known, it came close to "
    "what the lines gave. Only regular-season games were measured, and a playoff game is "
    "counted the same. Closing win chances from Bet Better "
    "(betbetter.world), https://doi.org/10.17632/5mygfmbjsj.1, CC BY 4.0. The licence is at "
    "https://creativecommons.org/licenses/by/4.0/."
)
TRY_THE_NEXT = "    If the app will not combine a moneyline with a spread, try the next one."


def test_the_nba_has_one_unlinked_band_where_only_winning_leans() -> None:
    bands = [side_total_band(game(NBA), point) for point in (None, 2.5, -30.5)]
    (only,) = same_game.SIDE_TOTAL_LINKS[NBA]

    # One band for every spread, so none has to be read to list a moneyline with the total.
    assert bands == [only, only, only]
    assert (only.link, only.lean, only.winning, only.moneyline) == (0.0, 0, 1, True)
    assert NBA in same_game.MEASURED_SPORTS
    assert NBA not in same_game.PROP_SPORTS
    assert NBA not in same_game.NARROW_WIN_SPORTS


def test_winning_leans_as_covering_does_unless_it_is_given_apart() -> None:
    leaning = Band(10.0, 0.0, lean=-1)
    linked = Band(math.inf, 0.3)
    apart = Band(math.inf, 0.0, winning=1)

    assert (leaning.winning, linked.winning) == (-1, 1)
    assert (apart.lean, apart.winning) == (0, 1)
    with pytest.raises(ValueError, match="winning leans"):
        Band(10.0, 0.0, winning=2)


@pytest.mark.parametrize(
    ("point", "win"), [(-1.5, 0.55), (-6.5, 0.7), (-12.5, 0.85), (-17.5, 0.93)]
)
def test_a_moneyline_goes_only_with_the_total_that_winning_leans_to(
    point: float, win: float
) -> None:
    legs = Legs(game(NBA, point), point=point, win=win)
    pairs = side_with_total(legs)
    found = {
        name: parlays
        for name, chosen in pairs.items()
        if (parlays := listed(NBA, *chosen, count=len(chosen)))
    }
    chances = {name: parlays[0].probability for name, parlays in found.items()}
    links = {parlay.link for parlays in found.values() for parlay in parlays}

    assert set(found) == LISTED
    # Each is priced as unrelated, as no link held.
    assert links == {0.0}
    assert chances == pytest.approx({name: chance(pairs[name], 0.0) for name in LISTED})


def test_the_favourite_winning_by_less_than_the_points_is_not_listed_in_the_nba() -> None:
    legs = Legs(game(NBA, -6.5), point=-6.5, win=0.7)
    narrow = listed(NBA, legs.favourite_wins, legs.underdog_covers)
    beside_its_own = listed(NBA, legs.favourite_wins, legs.favourite_covers)

    assert narrow == ()
    assert len(beside_its_own) == 1


def test_an_nba_boost_on_moneylines_and_totals_reads_no_spread_and_still_lists_pairs() -> None:
    entry = boost(NBA, markets=["h2h", "totals"], parlay_type="same_game")
    offered = PaMarkets(
        frozenset((name, NBA, market) for name in ("fanduel", "draftkings") for market in MAIN)
    )
    read = event(
        book("fanduel", moneyline(-280, 230), total(100, -120, 222.5)),
        book("draftkings", moneyline(-290, 235), total(-110, -110, 222.5)),
        sport=NBA,
    )

    (found,) = recommend([entry], {NBA: [read]}, NOW, offered=offered)

    # A college boost naming the same two reads the spreads too, for a credit more.
    assert promo_markets([entry], offered) == {NBA: ["h2h", "totals"]}
    names = [[leg.outcome.name for leg in parlay.legs] for parlay in found.same_game]
    assert names == [["Home Team", "Over"]]
    assert not any("spreads were read" in remark for remark in found.remarks)


def or_more(legs: int, **settings: object) -> ParlayBoost:
    """A boost on NBA parlays of `legs` legs or more."""
    found = promotion("parlay_boost", sport=NBA, min_legs=legs, **settings)
    assert isinstance(found, ParlayBoost)
    return found


def report_lines(entry: ParlayBoost, games: dict[str, list[Event]]) -> list[str]:
    found = recommend([entry], games, LOCAL_NOW)
    return render_text(PromoReport(LOCAL_NOW, found)).splitlines()


def one(entry: ParlayBoost, *games: Event) -> Recommendation:
    (found,) = recommend([entry], {NBA: list(games)}, LOCAL_NOW)
    return found


def test_an_nba_parlay_says_how_it_was_measured_and_credits_the_data() -> None:
    lines = report_lines(or_more(2, boost=50, max_stake=25), {NBA: [hoops(1, NBA)]})

    assert "    1. Away Team +6.5 + Over 145.5" in lines
    assert "    2. Home Team moneyline + Home Team -6.5 + Over 145.5" in lines
    said = notes(lines)
    assert said[:4] == [LINKED, FOUND, NO_NARROW_WIN, MEASURED]
    # A boost on two legs has others to try when the app refuses three.
    assert said[-1] == TRY_THE_NEXT


def test_the_price_check_and_the_log_carry_the_nba() -> None:
    entry = boost(NBA)
    parlay, *_ = one(entry, hoops(1, NBA)).same_game
    found = check(entry, parlay, price(300))

    assert MEASURED in check_lines(found, entry, LOCAL_NOW)
    assert "--sport basketball_nba --note 'same-game parlay'" in log_command(found, entry)
    assert log_values(found, entry)["sport"] == NBA


def three_legs_only(sport: str, made: str) -> str:
    return (
        f"    In {sport} three legs from one game are always its moneyline, its spread and its "
        "total, since no player prop was measured there. The moneyline and the spread count as "
        "two legs but pay about what one does, so three legs pay about what two do: at the "
        f"price expected, the best of these {made} on average on a $10.00 stake. If the app "
        "will not combine a moneyline with a spread, the tool has no other same-game parlay "
        f"for this boost in {sport}: it prices none with a player prop there, and none across "
        "several games (SGP+ or SGPx)."
    )


def level(number: int = 1, sport: str = NBA) -> Event:
    """A game whose spread and total are priced alike on both sides at both books."""
    markets = (moneyline(-240, 198), spread(-110, -110, -6.5), total(-110, -110, 228.5))
    return event(
        book("fanduel", *markets),
        book("draftkings", *markets),
        sport=sport,
        event_id=f"{sport}-level-{number}",
        kickoff=KICKOFF + timedelta(hours=number),
    )


def test_a_boost_on_three_legs_or_more_says_what_it_gets_in_the_nba() -> None:
    # The kind of boost the owner is offered: 25% on an NBA same-game parlay of three legs
    # or more. With no player props measured, one game gives three legs one way.
    entry = or_more(3, boost=25, max_stake=10, parlay_type="same_game")
    found = one(entry, level())
    worth = [at_likely_price(entry, parlay) for parlay in found.same_game]

    assert [len(parlay.legs) for parlay in found.same_game] == [3]
    assert [each.price for each in worth] == [each.parlay.likely_price for each in worth]
    assert [each.expected_value for each in worth] == pytest.approx(
        [each.parlay.expected_value for each in worth]
    )
    # The same legs without the moneyline are worth more: its cut of the price is saved.
    pairs = one(boost(NBA, boost=25, max_stake=10), level()).same_game
    assert max(pair.expected_value for pair in pairs) > worth[0].expected_value > 0.0
    said = notes(report_lines(entry, {NBA: [level()]}))
    assert said[-1] == three_legs_only("the NBA", f"makes {money(worth[0].expected_value)}")
    assert TRY_THE_NEXT not in said


def test_three_legs_are_valued_by_the_best_of_them() -> None:
    entry = or_more(3, boost=25, max_stake=10, parlay_type="same_game")
    dearer = (moneyline(-240, 198), spread(-118, -102, -6.5), total(-118, -102, 228.5))
    worse = event(
        book("fanduel", *dearer), book("draftkings", *dearer), sport=NBA, event_id="nba-worse"
    )
    games = [worse, level()]
    worth = [parlay.expected_value for parlay in one(entry, *games).same_game]

    said = notes(report_lines(entry, {NBA: games}))

    assert len({money(each) for each in worth}) == 2
    assert said[-1] == three_legs_only("the NBA", f"makes {money(max(worth))}")


def test_only_a_moneyline_beside_a_spread_has_another_to_try() -> None:
    # The NFL's parlay here has no moneyline beside a spread, so the app would not refuse it.
    entry = boost([NFL, NBA], boost=25, legs=3, max_stake=10)
    pair = boost(NFL, boost=25, legs=2, markets=["spreads", "totals"])
    (listed_there,) = recommend([pair], {NFL: [level(sport=NFL)]}, LOCAL_NOW)
    alone = listed_there.same_game
    three = one(or_more(3, boost=25, max_stake=10), level()).same_game
    found = Recommendation(entry, same_game=(*three, *alone))

    said = notes(render_text(PromoReport(LOCAL_NOW, (found,))).splitlines())

    assert alone
    assert TRY_THE_NEXT not in said
    assert any(line.startswith("    In the NBA three legs from one game") for line in said)


def test_a_boost_too_small_for_three_legs_says_they_lose() -> None:
    entry = boost(NBA, boost=5, legs=3, max_stake=10)
    (parlay,) = one(entry, level()).same_game

    said = notes(report_lines(entry, {NBA: [level()]}))

    assert parlay.expected_value < 0.0
    assert said[-1] == three_legs_only("the NBA", f"loses {money(-parlay.expected_value)}")


def test_the_price_expected_is_no_longer_than_the_longest_the_boost_takes() -> None:
    entry = boost(NBA, boost=50, legs=3, max_stake=10, max_odds=240)
    (parlay,) = one(entry, level()).same_game
    found = at_likely_price(entry, parlay)

    assert parlay.likely_price > price(240)
    assert found.price == pytest.approx(price(240))
    assert found.expected_value == pytest.approx(parlay.expected_value)


def test_each_sport_says_what_three_legs_get_there_by_its_own_measure() -> None:
    # The NFL's props were measured, so its next parlay may do where the first will not.
    # College basketball's were not, so it is told as the NBA is.
    entry = boost([NFL, NBA, NCAAB], boost=25, legs=3, max_stake=10)
    games = {sport: [level(number, sport)] for number, sport in enumerate(entry.sports)}
    (found,) = recommend([entry], games, LOCAL_NOW)
    best = {parlay.event.sport: parlay.expected_value for parlay in found.same_game}

    said = notes(report_lines(entry, games))

    assert set(best) == {NFL, NBA, NCAAB}
    assert three_legs_only("the NBA", f"makes {money(best[NBA])}") in said
    assert three_legs_only("college basketball", f"makes {money(best[NCAAB])}") in said
    assert TRY_THE_NEXT in said


def test_an_nba_boost_with_no_pair_to_list_says_which_are_left_out() -> None:
    entry = boost(NBA, legs=4, parlay_type="same_game")

    found = one(entry, hoops(1, NBA))

    assert found.same_game == ()
    assert found.remarks == (
        optimizer.NO_SAME_GAME,
        "In the NBA a moneyline goes with the total only as the favourite's with the over or "
        "the underdog's with the under, though the favourite's beside its own spread goes with "
        "either. The favourite's moneyline with the underdog's spread is never listed.",
    )


def test_an_nba_boost_that_names_player_props_says_they_are_not_paired() -> None:
    entry = boost(NBA, markets=[*MAIN, "player_points"])

    found = one(entry, with_points(hoops(1, NBA)))

    assert found.same_game
    assert (
        "The tool pairs no player props in same-game parlays for the NBA: how a player prop "
        "goes with its game was measured only for the NFL."
    ) in found.remarks
