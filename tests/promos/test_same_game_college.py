"""Same-game parlays in college basketball and college football, whose sides and totals
were measured apart from the NFL's. Every game and price here is made up."""

import math
from dataclasses import replace
from datetime import timedelta
from zoneinfo import ZoneInfo

import pytest

from sportstools.betting import pairs_props
from sportstools.odds.consensus import FairChance
from sportstools.odds.models import Event, Market, Outcome
from sportstools.odds.pa_markets import PaMarkets
from sportstools.odds.the_odds_api import NBA, NCAAB, NCAAF, NFL
from sportstools.promos import copula, optimizer, same_game
from sportstools.promos.legs import Leg
from sportstools.promos.models import AnyPromotion, ParlayBoost
from sportstools.promos.optimizer import recommend
from sportstools.promos.players import Players
from sportstools.promos.report import (
    PromoReport,
    check_lines,
    log_command,
    log_values,
    pair_name,
    render_text,
)
from sportstools.promos.same_game import (
    NARROW_WINS,
    PROP_SPORTS,
    SIDE_TOTAL_LINKS,
    SameGameParlay,
    candidates,
    chance,
    check,
    game_spread,
    link_for,
    side_total_band,
)
from tests.promos.builders import (
    KICKOFF,
    NOW,
    UPDATED,
    book,
    event,
    moneyline,
    price,
    promotion,
    spread,
    total,
)

NHL = "icehockey_nhl"
LOCAL_NOW = NOW.astimezone(ZoneInfo("America/New_York"))
# How far a college football favourite's margin goes with the points once it gives more
# than 21 points, from the favourite covering with the over.
BLOWOUT = SIDE_TOTAL_LINKS[NCAAF][-1].link
# How far a college basketball favourite winning goes with the points where it gives more
# than 10 points and up to 15: with the under.
WINNING = -0.070
# What a narrow win is counted at in college football where the favourite gives 14 points
# or fewer: this share of the chance the two legs' own chances give.
NARROW = NARROW_WINS[NCAAF][0].share


# A game's moneyline, spread and total, which a boost that names player props names too.
MAIN = ["h2h", "spreads", "totals"]


def boost(sport: str | list[str], **settings: object) -> ParlayBoost:
    values: dict[str, object] = {"boost": 50, "legs": 2, "max_stake": 25, "sport": sport}
    found = promotion("parlay_boost", **(values | settings))
    assert isinstance(found, ParlayBoost)
    return found


def game(sport: str, point: float | None = -24.5) -> Event:
    """A game of `sport` whose books give the home team `point`, or read no spread."""
    markets = () if point is None else (spread(-110, -110, point),)
    return event(book("fanduel", *markets), book("draftkings", *markets), sport=sport)


def leg(played: Event, market: str, name: str, point: float | None, chance: float) -> Leg:
    return passing(played, market, Outcome(name, price(-105), point), chance)


def passing(played: Event, market: str, outcome: Outcome, chance: float) -> Leg:
    return Leg(played, "fanduel", market, outcome, UPDATED, FairChance(chance, 4))


class Legs:
    """The legs of one game: the home team is the favourite, giving `point`."""

    def __init__(self, played: Event, point: float = -24.5, win: float = 0.97) -> None:
        self.favourite_wins = leg(played, "h2h", "Home Team", None, win)
        self.underdog_wins = leg(played, "h2h", "Away Team", None, 1.0 - win)
        self.favourite_covers = leg(played, "spreads", "Home Team", point, 0.5)
        self.underdog_covers = leg(played, "spreads", "Away Team", -point, 0.5)
        self.over = leg(played, "totals", "Over", 52.5, 0.5)
        self.under = leg(played, "totals", "Under", 52.5, 0.5)


def test_college_games_are_measured_for_sides_and_totals_but_not_props() -> None:
    assert {NFL, NCAAB, NCAAF} < same_game.MEASURED_SPORTS
    assert {NFL} == PROP_SPORTS
    # The favourite winning by less than the points could not be checked in the NBA.
    assert {NFL, NCAAB, NCAAF} == set(NARROW_WINS)


def link(sport: str, spread: float | None) -> float | None:
    band = side_total_band(game(sport), spread)
    return None if band is None else band.link


def moneyline_counted(sport: str, spread: float) -> bool:
    band = side_total_band(game(sport), spread)
    assert band is not None
    return band.moneyline


def test_the_link_of_the_margin_with_the_points_is_the_sports_and_the_spreads() -> None:
    assert link(NFL, None) == 0.0
    assert link(NCAAB, 30.5) == 0.0
    # College football's is 0 up to 21 points and linked past them, from either side.
    assert link(NCAAF, 21.0) == 0.0
    assert link(NCAAF, -21.5) == BLOWOUT
    assert BLOWOUT > 0.0
    # Without a spread, a college sport's band is not known.
    assert link(NCAAF, None) is None
    assert link(NCAAB, None) is None
    assert link(NHL, 1.5) is None


def test_a_moneyline_goes_with_the_total_only_in_the_bands_it_was_measured_for() -> None:
    assert moneyline_counted(NFL, 30.5)
    # College basketball's goes with it in every band, at a link of its own in one of them.
    assert all(band.moneyline for band in SIDE_TOTAL_LINKS[NCAAB])
    # College football's, where the link is counted, did not go with it as the link says.
    assert moneyline_counted(NCAAF, 21.0)
    assert not moneyline_counted(NCAAF, 21.5)


def test_the_games_spread_is_a_spread_legs_or_the_middle_of_its_books() -> None:
    legs = Legs(game(NCAAF, -20.5), point=-24.5)
    assert game_spread([legs.over, legs.underdog_covers]) == 24.5
    # Without a spread among the legs, the books' lines are read: -20.5 and -24.5 here.
    two_lines = event(
        book("fanduel", spread(-110, -110, -20.5)),
        book("draftkings", spread(-110, -110, -24.5)),
        sport=NCAAF,
    )
    assert game_spread([Legs(two_lines).over]) == 22.5
    assert game_spread([Legs(game(NCAAF, None)).over]) is None
    assert game_spread([]) is None


def test_legs_all_on_the_margin_or_all_on_the_points_are_unlinked_in_any_sport() -> None:
    nhl = Legs(game(NHL))

    assert link_for([nhl.favourite_wins, nhl.favourite_covers]) == 0.0
    assert link_for([nhl.over]) == 0.0
    assert link_for([nhl.favourite_covers, nhl.over]) is None
    blowout = Legs(game(NCAAF))
    assert link_for([blowout.underdog_wins, blowout.over]) == BLOWOUT


def test_a_chance_needs_the_link_measured_for_its_sport() -> None:
    nhl = Legs(game(NHL))

    with pytest.raises(ValueError, match="was not measured"):
        chance([nhl.favourite_covers, nhl.over])
    # Given a link, it is worked out as for any game.
    assert chance([nhl.favourite_covers, nhl.over], 0.0) == pytest.approx(0.25)


def test_in_a_college_football_blowout_the_favourite_covering_goes_with_the_over() -> None:
    legs = Legs(game(NCAAF))
    linked = copula.rectangle((0.5, 1.0), (0.5, 1.0), BLOWOUT)

    assert chance([legs.favourite_covers, legs.over]) == pytest.approx(linked)
    assert chance([legs.underdog_covers, legs.under]) == pytest.approx(linked)
    assert chance([legs.favourite_covers, legs.under]) == pytest.approx(0.5 - linked)
    assert linked > 0.25
    # Up to 21 points it is unlinked.
    close = Legs(game(NCAAF, -6.5), point=-6.5)
    assert chance([close.favourite_covers, close.over]) == pytest.approx(0.25)


def listed(sport: str, *legs: Leg, count: int = 2) -> tuple[SameGameParlay, ...]:
    return candidates(boost(sport, legs=count), legs)


def test_a_blowouts_spread_and_total_are_listed_with_their_link() -> None:
    legs = Legs(game(NCAAF))

    (found,) = listed(NCAAF, legs.favourite_covers, legs.over)

    assert found.link == BLOWOUT
    assert found.probability == pytest.approx(copula.rectangle((0.5, 1.0), (0.5, 1.0), BLOWOUT))
    fair = legs.favourite_covers.fair_return * legs.over.fair_return
    # The link makes the two likelier together, so the book's price is likely shorter.
    assert found.likely_price == pytest.approx(fair / found.probability)
    assert found.likely_price < found.separate_price


def test_in_a_blowout_only_the_legs_the_link_makes_likelier_are_listed() -> None:
    # A game with a team from outside FBS, which the tool cannot tell apart, was linked
    # more strongly, so the others' chance would be too high there.
    legs = Legs(game(NCAAF))

    assert listed(NCAAF, legs.favourite_covers, legs.under) == ()
    assert listed(NCAAF, legs.underdog_covers, legs.over) == ()
    assert listed(NCAAF, legs.favourite_wins, legs.favourite_covers, legs.under, count=3) == ()
    (found,) = listed(NCAAF, legs.underdog_covers, legs.under)
    assert found.link == BLOWOUT
    assert found.probability == pytest.approx(copula.rectangle((0.0, 0.5), (0.0, 0.5), BLOWOUT))
    # Unlinked, up to 21 points, either way is listed.
    close = Legs(game(NCAAF, -6.5), point=-6.5)
    (unlinked,) = listed(NCAAF, close.favourite_covers, close.under)
    assert unlinked.probability == pytest.approx(0.25)


def test_in_a_blowout_a_moneyline_goes_with_the_total_only_beside_the_favourites_spread() -> None:
    # The link was fitted on the favourite covering, and an upset did not go with the total
    # as it says.
    legs = Legs(game(NCAAF))

    assert listed(NCAAF, legs.favourite_wins, legs.over) == ()
    assert listed(NCAAF, legs.underdog_wins, legs.under) == ()
    assert listed(NCAAF, legs.underdog_wins, legs.underdog_covers, legs.under, count=3) == ()
    (found,) = listed(NCAAF, legs.favourite_wins, legs.favourite_covers, legs.over, count=3)
    assert found.link == BLOWOUT
    # The favourite's moneyline adds nothing to its spread.
    assert found.probability == pytest.approx(copula.rectangle((0.5, 1.0), (0.5, 1.0), BLOWOUT))
    # Up to 21 points, a moneyline goes with the total, unlinked.
    close = Legs(game(NCAAF, -6.5), point=-6.5, win=0.7)
    (unlinked,) = listed(NCAAF, close.underdog_wins, close.under)
    assert unlinked.link == 0.0
    assert unlinked.probability == pytest.approx(0.3 * 0.5)


def test_without_a_spread_read_a_college_moneyline_is_not_paired_with_the_total() -> None:
    # Its band of the spread, and so how it goes with the total, is not known.
    for sport in (NCAAF, NCAAB):
        legs = Legs(game(sport, None))
        assert listed(sport, legs.favourite_wins, legs.over) == ()
    # The NFL has one band for every spread.
    nfl = Legs(game(NFL, None))
    (found,) = listed(NFL, nfl.favourite_wins, nfl.over)
    assert found.probability == pytest.approx(0.97 * 0.5)


def test_from_10_to_15_points_a_basketball_win_goes_with_the_total_at_its_own_link() -> None:
    # The favourite winning went with the under there, and so an upset with the over.
    legs = Legs(game(NCAAB, -12.5), point=-12.5, win=0.85)
    win, upset = (0.15, 1.0), (0.0, 0.15)

    (favourite,) = listed(NCAAB, legs.favourite_wins, legs.under)
    (underdog,) = listed(NCAAB, legs.underdog_wins, legs.over)

    assert (favourite.link, underdog.link) == (WINNING, WINNING)
    # The under is the low half of the points, and the over the high half.
    assert favourite.probability == pytest.approx(copula.rectangle(win, (0.0, 0.5), WINNING))
    assert underdog.probability == pytest.approx(copula.rectangle(upset, (0.5, 1.0), WINNING))
    assert favourite.probability > 0.85 * 0.5
    assert underdog.probability > 0.15 * 0.5
    # Against the link, neither is listed.
    assert listed(NCAAB, legs.favourite_wins, legs.over) == ()
    assert listed(NCAAB, legs.underdog_wins, legs.under) == ()


def test_from_10_to_15_points_a_basketball_spread_is_unlinked_beside_a_moneyline_or_not() -> None:
    legs = Legs(game(NCAAB, -12.5), point=-12.5, win=0.85)

    (pair,) = listed(NCAAB, legs.favourite_covers, legs.under)
    # The favourite's moneyline adds nothing to its spread, so the two win as it covers.
    (three,) = listed(NCAAB, legs.favourite_wins, legs.favourite_covers, legs.under, count=3)
    # The underdog's does: the two win only when it does, at the link for winning.
    (upset,) = listed(NCAAB, legs.underdog_wins, legs.underdog_covers, legs.over, count=3)
    (alone,) = listed(NCAAB, legs.underdog_wins, legs.over)

    assert (pair.link, three.link, upset.link) == (0.0, 0.0, WINNING)
    assert (pair.probability, three.probability) == pytest.approx((0.25, 0.25))
    assert upset.probability == pytest.approx(alone.probability)
    # Outside those points a moneyline goes with the total unlinked.
    close = Legs(game(NCAAB, -6.5), point=-6.5, win=0.7)
    (found,) = listed(NCAAB, close.favourite_wins, close.under)
    assert found.link == 0.0
    assert found.probability == pytest.approx(0.7 * 0.5)


@pytest.mark.parametrize(("sport", "share"), [(NFL, 1.0), (NCAAB, 1.0), (NCAAF, NARROW)])
def test_a_narrow_win_is_counted_at_the_share_of_its_chance_its_sport_had(
    sport: str, share: float
) -> None:
    # Up to 5 points no sport's band leans, so the total goes with any side there.
    legs = Legs(game(sport, -3.5), point=-3.5, win=0.62)

    (pair,) = listed(sport, legs.favourite_wins, legs.underdog_covers)
    (three,) = listed(sport, legs.favourite_wins, legs.underdog_covers, legs.over, count=3)
    (own,) = listed(sport, legs.favourite_wins, legs.favourite_covers, legs.under, count=3)

    assert (pair.share, three.share) == (share, share)
    assert pair.probability == pytest.approx((0.62 - 0.5) * share)
    assert three.probability == pytest.approx((0.62 - 0.5) * 0.5 * share)
    # One team's moneyline with its own spread is counted whole.
    assert own.share == 1.0
    assert own.probability == pytest.approx(0.25)


def test_the_share_of_a_narrow_win_lengthens_no_price_and_raises_the_one_worth_taking() -> None:
    football = Legs(game(NCAAF, -3.5), point=-3.5, win=0.62)
    basketball = Legs(game(NCAAB, -3.5), point=-3.5, win=0.62)

    (cut,) = listed(NCAAF, football.favourite_wins, football.underdog_covers)
    (whole,) = listed(NCAAB, basketball.favourite_wins, basketball.underdog_covers)

    # The same legs at the same prices. A book need not have seen that it comes in less
    # often, so no longer price is expected of it.
    assert cut.likely_price == pytest.approx(whole.likely_price)
    assert cut.separate_price == whole.separate_price
    assert cut.expected_value < whole.expected_value
    assert cut.break_even > whole.break_even


def test_a_football_narrow_win_is_counted_whole_where_the_favourite_gives_over_14() -> None:
    shares: dict[float, float] = {}
    chances: dict[float, float] = {}
    for point in (13.5, 14.5, 24.5):
        legs = Legs(game(NCAAF, -point), point=-point, win=0.9)
        (found,) = listed(NCAAF, legs.favourite_wins, legs.underdog_covers)
        shares[point] = found.share
        chances[point] = found.probability

    assert shares == {13.5: NARROW, 14.5: 1.0, 24.5: 1.0}
    assert chances == pytest.approx({13.5: 0.4 * NARROW, 14.5: 0.4, 24.5: 0.4})


def test_the_share_of_a_narrow_win_is_read_from_its_spread() -> None:
    legs = Legs(game(NCAAF, -14.0), point=-14.0, win=0.88)
    nba = Legs(game(NBA, -3.5), point=-3.5, win=0.62)

    # 14 points are in the band below, as the script measured them.
    narrow = same_game.narrow_share([legs.favourite_wins, legs.underdog_covers])
    own = same_game.narrow_share([legs.favourite_wins, legs.favourite_covers])
    alone = same_game.narrow_share([legs.favourite_wins, legs.over])
    unmeasured = same_game.narrow_share([nba.favourite_wins, nba.underdog_covers])

    assert (narrow, own, alone, unmeasured) == (NARROW, 1.0, 1.0, 1.0)


@pytest.mark.parametrize(
    ("sport", "point", "win"),
    [
        (NCAAB, -7.5, 0.75),
        (NCAAB, -12.5, 0.85),
        (NCAAB, -24.5, 0.97),
        (NCAAF, -17.5, 0.88),
        (NCAAF, -24.5, 0.97),
    ],
)
def test_where_a_college_band_leans_a_narrow_win_goes_with_no_total(
    sport: str, point: float, win: float
) -> None:
    # Which way it leans turns on winning and covering each going with the total, which
    # were not measured closely enough to say, so it is listed alone but with neither total.
    legs = Legs(game(sport, point), point=point, win=win)
    over = listed(sport, legs.favourite_wins, legs.underdog_covers, legs.over, count=3)
    under = listed(sport, legs.favourite_wins, legs.underdog_covers, legs.under, count=3)
    alone = listed(sport, legs.favourite_wins, legs.underdog_covers)

    assert (over, under) == ((), ())
    assert len(alone) == 1


def test_a_band_leans_as_given_or_the_way_its_link_does() -> None:
    plain = same_game.Band(10.0, 0.0)
    leaning = same_game.Band(10.0, 0.0, lean=-1)
    linked = same_game.Band(math.inf, 0.3)
    against = same_game.Band(math.inf, -0.3, lean=-1)

    assert (plain.lean, leaning.lean, linked.lean, against.lean) == (0, -1, 1, -1)
    with pytest.raises(ValueError, match="a band leans"):
        same_game.Band(10.0, 0.3, lean=-1)
    with pytest.raises(ValueError, match="a band leans"):
        same_game.Band(10.0, 0.0, lean=2)


def test_a_bands_link_for_winning_goes_the_way_the_band_leans() -> None:
    leaning = same_game.Band(15.0, 0.0, lean=-1, winning=-0.07)
    linked = same_game.Band(15.0, 0.3, winning=0.1)

    assert (leaning.winning, linked.winning, linked.lean) == (-0.07, 0.1, 1)
    # Against the lean, or in a band with none, which would list the pairs it makes rarer.
    for link, lean, winning in ((0.0, -1, 0.07), (0.3, 0, -0.1), (0.0, 0, 0.07), (0.0, -1, 0.0)):
        with pytest.raises(ValueError, match="link for winning"):
            same_game.Band(15.0, link, lean=lean, winning=winning)


def test_the_college_bands_lean_where_the_data_did_on_every_season() -> None:
    # Basketball from 5 to 15 points leans to the under and past 20 to the over; football
    # from 14 to 21 to the over, and past 21 its link is counted.
    hoops_bands = [(band.top, band.link, band.lean) for band in SIDE_TOTAL_LINKS[NCAAB]]
    winning = {band.top: band.winning for band in SIDE_TOTAL_LINKS[NCAAB] if band.winning}
    football_bands = [(band.top, band.link, band.lean) for band in SIDE_TOTAL_LINKS[NCAAF]]

    assert hoops_bands == [
        (5.0, 0.0, 0),
        (10.0, 0.0, -1),
        (15.0, 0.0, -1),
        (20.0, 0.0, 0),
        (math.inf, 0.0, 1),
    ]
    # Winning alone held up there in one of basketball's bands.
    assert winning == {15.0: WINNING}
    assert football_bands == [(14.0, 0.0, 0), (21.0, 0.0, 1), (math.inf, BLOWOUT, 1)]


def test_a_spread_on_a_bands_edge_is_in_the_band_below_it_as_measured() -> None:
    # Each band takes in its top, as `scripts/college_same_game.py` put the games: which
    # totals go with the favourite's spread at each, and the link counted.
    both, over, under = {"Over", "Under"}, {"Over"}, {"Under"}
    expected = {
        (NCAAB, 4.5): both,
        (NCAAB, 5.0): both,
        (NCAAB, 5.5): under,
        (NCAAB, 9.5): under,
        (NCAAB, 10.0): under,
        (NCAAB, 10.5): under,
        (NCAAB, 14.5): under,
        (NCAAB, 15.0): under,
        (NCAAB, 15.5): both,
        (NCAAB, 19.5): both,
        (NCAAB, 20.0): both,
        (NCAAB, 20.5): over,
        (NCAAF, 13.5): both,
        (NCAAF, 14.0): both,
        (NCAAF, 14.5): over,
        (NCAAF, 20.5): over,
        (NCAAF, 21.0): over,
        (NCAAF, 21.5): over,
    }
    found: dict[tuple[str, float], set[str]] = {}
    links: dict[tuple[str, float], set[float]] = {}
    for sport, point in expected:
        legs = Legs(game(sport, -point), point=-point)
        parlays = [
            parlay
            for chosen in (legs.over, legs.under)
            for parlay in listed(sport, legs.favourite_covers, chosen)
        ]
        found[sport, point] = {parlay.legs[1].outcome.name for parlay in parlays}
        links[sport, point] = {parlay.link for parlay in parlays}

    assert found == expected
    assert links == {key: {BLOWOUT if key == (NCAAF, 21.5) else 0.0} for key in expected}


def side_with_total(legs: Legs) -> dict[str, tuple[Leg, ...]]:
    """Each parlay of a side with the total from the game's legs, by name."""
    return {
        "favourite covers, over": (legs.favourite_covers, legs.over),
        "favourite covers, under": (legs.favourite_covers, legs.under),
        "underdog covers, over": (legs.underdog_covers, legs.over),
        "underdog covers, under": (legs.underdog_covers, legs.under),
        "favourite wins, over": (legs.favourite_wins, legs.over),
        "favourite wins, under": (legs.favourite_wins, legs.under),
        "underdog wins, over": (legs.underdog_wins, legs.over),
        "underdog wins, under": (legs.underdog_wins, legs.under),
        "favourite wins and covers, over": (legs.favourite_wins, legs.favourite_covers, legs.over),
        "favourite wins and covers, under": (
            legs.favourite_wins,
            legs.favourite_covers,
            legs.under,
        ),
        "underdog wins and covers, over": (legs.underdog_wins, legs.underdog_covers, legs.over),
        "underdog wins and covers, under": (legs.underdog_wins, legs.underdog_covers, legs.under),
        # The favourite winning by less than the points.
        "favourite wins narrowly, over": (legs.favourite_wins, legs.underdog_covers, legs.over),
        "favourite wins narrowly, under": (legs.favourite_wins, legs.underdog_covers, legs.under),
    }


# The parlays of a side with the total listed where the favourite's side leans to the
# under, and where it leans to the over. The favourite winning by less than the points goes
# with neither total there.
WITH_THE_UNDER = frozenset(
    {
        "favourite covers, under",
        "underdog covers, over",
        "favourite wins, under",
        "underdog wins, over",
        "favourite wins and covers, under",
        "underdog wins and covers, over",
    }
)
WITH_THE_OVER = frozenset(
    {
        "favourite covers, over",
        "underdog covers, under",
        "favourite wins, over",
        "underdog wins, under",
        "favourite wins and covers, over",
        "underdog wins and covers, under",
    }
)


# Those won where a team wins, not where a spread is covered.
WON_BY_WINNING = frozenset(
    {"favourite wins, under", "underdog wins, over", "underdog wins and covers, over"}
)


@pytest.mark.parametrize(
    ("sport", "point", "win", "kept", "winning"),
    [
        # Basketball from 5 to 10 points, leaning to the under.
        (NCAAB, -7.5, 0.75, WITH_THE_UNDER, 0.0),
        # From 10 to 15 too, where winning has a link of its own.
        (NCAAB, -12.5, 0.85, WITH_THE_UNDER, WINNING),
        # Past 20, leaning to the over.
        (NCAAB, -24.5, 0.97, WITH_THE_OVER, 0.0),
        # Football from 14 to 21, leaning to the over.
        (NCAAF, -17.5, 0.88, WITH_THE_OVER, 0.0),
    ],
)
def test_where_a_band_leans_only_the_pairs_it_makes_likelier_are_listed(
    sport: str, point: float, win: float, kept: frozenset[str], winning: float
) -> None:
    # A link that did not hold up is counted as 0, so the tool may count one of these a
    # little less likely than it is, but never likelier.
    legs = Legs(game(sport, point), point=point, win=win)
    pairs = side_with_total(legs)
    found = {
        name: parlays
        for name, chosen in pairs.items()
        if (parlays := listed(sport, *chosen, count=len(chosen)))
    }
    links = {name: [parlay.link for parlay in parlays] for name, parlays in found.items()}
    chances = {name: parlays[0].probability for name, parlays in found.items()}
    counted = {name: winning if name in WON_BY_WINNING else 0.0 for name in kept}
    expected = {name: chance(pairs[name], link) for name, link in counted.items()}
    unlinked = {name: chance(pairs[name], 0.0) for name in kept}

    assert set(found) == kept
    assert links == {name: [link] for name, link in counted.items()}
    assert chances == pytest.approx(expected)
    # Any link counted makes a parlay listed likelier.
    assert all(expected[name] > unlinked[name] for name, link in counted.items() if link)
    # A side with its moneyline, and no total, is listed whichever way the band leans.
    sides = listed(sport, legs.underdog_wins, legs.underdog_covers)
    assert len(sides) == 1


def test_a_prop_is_paired_in_an_nfl_game_but_not_a_college_one() -> None:
    # A prop's links were measured with the NFL's games alone.
    players = Players([("Pat Passer", "Home Team", "QB")])
    for sport, paired in ((NFL, True), (NCAAF, False)):
        legs = Legs(game(sport, -6.5), point=-6.5)
        over = Outcome("Over", price(-105), 250.5, "Pat Passer")
        yards = passing(legs.over.event, "player_pass_yds", over, 0.5)
        entry = boost(sport, markets=[*MAIN, "player_pass_yds"])

        found = candidates(entry, [legs.over, yards], players)

        assert bool(found) is paired


# A college basketball game with a moneyline, a spread and a total, FanDuel's total
# priced longer than DraftKings'.
def hoops(number: int = 1, sport: str = NCAAB, point: float = -6.5) -> Event:
    return event(
        book("fanduel", moneyline(-280, 230), spread(-110, -110, point), total(100, -120, 145.5)),
        book(
            "draftkings", moneyline(-290, 235), spread(-110, -110, point), total(-110, -110, 145.5)
        ),
        sport=sport,
        event_id=f"{sport}-{number}",
        kickoff=KICKOFF + timedelta(hours=number),
    )


def report_lines(entry: ParlayBoost, games: dict[str, list[Event]]) -> list[str]:
    found = recommend([entry], games, LOCAL_NOW)
    return render_text(PromoReport(LOCAL_NOW, found)).splitlines()


def notes(lines: list[str]) -> list[str]:
    """The notes under the parlays listed: the lines after the last one, as far as they
    are indented as notes."""
    start = max(index for index, line in enumerate(lines) if "Worth taking at" in line) + 1
    said = []
    for line in lines[start:]:
        if not line.startswith("    ") or line.startswith("    To check the price"):
            break
        said.append(line)
    return said


CBB_CREDIT = (
    "    College basketball was measured on CollegeBasketballData's betting lines, which are "
    "of unknown timing: they may not be the closing lines. Data provided by "
    "CollegeBasketballData.com."
)
CFB_CREDIT = (
    "    College football was measured on CollegeFootballData's betting lines, which are of "
    "unknown timing: they may not be the closing lines. Data provided by "
    "CollegeFootballData.com."
)
CBB_FOUND = (
    "    On every season, though, a favourite giving more than 5 points and up to 15 covered "
    "or won with the over a little less often than unlinked, and one giving more than 20 a "
    "little more often. Apart from the win counted above, neither is counted: from 5 to 15 "
    "the later seasons agreed, but the earlier fits were within two errors of unlinked, and "
    "past 20 the later seasons did not agree. So there a side goes with the total only the "
    "way the data lean, and at the unlinked chance it may be a little low but not high: from "
    "5 to 15 points the favourite's side with the under or the underdog's with the over, and "
    "past 20 the favourite's with the over or the underdog's with the under. The favourite "
    "winning by less than the points does not go with the total there: which way it leans "
    "turns on how winning and covering each go with the total, which were not measured "
    "closely enough to say."
)
# What is said of the link before it, for parlays of `sides` and for how their chance is worked out.
CBB_UNLINKED = (
    "    In college basketball a game's {sides} and its total are counted as unlinked, except "
    "for a team winning where the favourite gives more than 10 points and up to 15, since no "
    "other link between them held up, fitted on earlier seasons and checked on later ones, so "
    "otherwise {multiply}. There the favourite winning went with the under, a link of -0.07, "
    "which the fair chance counts."
)
CFB_FOUND = (
    "    Where the favourite gives more than 21 points, only its spread with the over, or the "
    "underdog's with the under, is listed, and a moneyline only as the favourite's, beside "
    "its spread with the over: the link was measured on games between two FBS teams, a game "
    "with a team from outside FBS, which the tool cannot tell apart, was linked more "
    "strongly, and an upset did not go with the total as the link says. A favourite giving "
    "more than 14 points and up to 21 covered with the over a little more often than "
    "unlinked on every season too, and the later seasons agreed, but the earlier fit was "
    "within two errors of unlinked, so it is not counted. So there only its side with the "
    "over, or the underdog's with the under, is listed, at the unlinked chance, which may be "
    "a little low but not high. Past 14 points the favourite winning by less than the points "
    "does not go with the total."
)
CFB_NARROW = (
    "    In college football, where the favourite gives 14 points or fewer, its moneyline with "
    "the underdog's spread is counted at 83% of the chance the two legs' own chances give: on "
    "past games the favourite won by less than the points that much less often. The price to "
    "expect leaves that out, since a book need not count it."
)


def test_a_college_basketball_parlay_names_its_sport_and_where_it_was_measured() -> None:
    lines = report_lines(boost(NCAAB, legs=3), {NCAAB: [hoops()]})

    # At 6.5 points the favourite's side leans to the under, so the underdog's goes with
    # the over, and the favourite winning by less than the points with neither.
    assert "    1. Away Team moneyline + Away Team +6.5 + Over 145.5" in lines
    assert not [line for line in lines if "Home Team moneyline + Away Team +6.5" in line]
    assert notes(lines)[:3] == [
        CBB_UNLINKED.format(
            sides="margin", multiply="the chance of the sides and the chance of the total multiply"
        ),
        CBB_FOUND,
        CBB_CREDIT,
    ]


def test_with_no_total_listed_nothing_is_said_of_the_total() -> None:
    sides = event(
        book("fanduel", moneyline(-280, 230), spread(-110, -110, -6.5)),
        book("draftkings", moneyline(-290, 235), spread(-110, -110, -6.5)),
        sport=NCAAB,
    )

    lines = report_lines(boost(NCAAB), {NCAAB: [sides]})

    assert "    1. Home Team moneyline + Away Team +6.5" in lines
    assert CBB_FOUND not in lines
    assert not any("its total" in line for line in notes(lines))
    assert CBB_CREDIT in notes(lines)


def sides_and_total(number: int, sport: str) -> Event:
    """A game with a spread and a total and no moneyline, FanDuel's priced longer than
    DraftKings', so its parlays are a side with the total."""
    return event(
        book("fanduel", spread(100, -120, -6.5), total(100, -120, 140.5)),
        book("draftkings", spread(-110, -110, -6.5), total(-110, -110, 140.5)),
        sport=sport,
        event_id=f"{sport}-{number}",
        kickoff=KICKOFF + timedelta(hours=number),
    )


def test_parlays_of_two_sports_have_each_sports_notes_in_the_order_listed() -> None:
    entry = boost([NFL, NCAAB], parlay_type="same_game")
    games = {NFL: [sides_and_total(2, NFL)], NCAAB: [sides_and_total(1, NCAAB)]}

    found = recommend([entry], games, LOCAL_NOW)
    lines = render_text(PromoReport(LOCAL_NOW, found)).splitlines()

    sports = [parlay.event.sport for parlay in found[0].same_game]
    assert sorted(sports) == sorted([NFL, NCAAB])
    said = {
        NFL: [
            "    In the NFL a game's side and its total were measured as unlinked, so each fair "
            "chance is the two legs' chances multiplied."
        ],
        NCAAB: [
            CBB_UNLINKED.format(
                sides="side", multiply="each fair chance is the two legs' chances multiplied"
            ),
            CBB_FOUND,
            CBB_CREDIT,
        ],
    }
    # Each sport's notes, with the credit for its data, come in the order its parlays do.
    # The NFL's sources are in the Betting guide.
    assert notes(lines) == [line for sport in sports for line in said[sport]]


def blowout(number: int = 1) -> Event:
    """A college football game whose home team gives 24.5 points, with no moneyline, and
    FanDuel's spread and total priced longer than DraftKings'."""
    return event(
        book("fanduel", spread(100, -120, -24.5), total(100, -120, 58.5)),
        book("draftkings", spread(-110, -110, -24.5), total(-110, -110, 58.5)),
        sport=NCAAF,
        event_id=f"football-{number}",
        kickoff=KICKOFF + timedelta(hours=number),
    )


def test_a_college_football_blowout_says_its_link_is_counted() -> None:
    lines = report_lines(boost(NCAAF), {NCAAF: [blowout()]})

    start = lines.index("    1. Home Team -24.5 + Over 58.5")
    ((found,),) = [each.same_game for each in recommend([boost(NCAAF)], {NCAAF: [blowout()]}, NOW)]
    assert found.link == BLOWOUT
    assert lines[start + 2].startswith(
        f"       Fair chance {found.probability:.1%}. Apart, the legs make +300, or about "
    )
    assert " with their link counted. " in lines[start + 2]
    assert notes(lines)[:3] == [
        (
            "    In college football a game's side and its total are counted as unlinked where "
            "the favourite gives 21 points or fewer, since no link held up there, fitted on "
            "earlier seasons and checked on later ones, so there each fair chance is the two "
            "legs' chances multiplied. Where it gives more, its covering went with the over, "
            f"a link of {BLOWOUT:+.2f}, which the fair chance counts."
        ),
        CFB_FOUND,
        CFB_CREDIT,
    ]


def test_a_close_college_football_game_says_the_link_past_21_points_first() -> None:
    lines = report_lines(boost(NCAAF, legs=3), {NCAAF: [hoops(1, NCAAF)]})

    # No parlay listed is past 21 points, but what was found there follows, so the link
    # it speaks of is said first.
    assert notes(lines)[:3] == [
        (
            "    In college football a game's margin and its total are counted as unlinked "
            "where the favourite gives 21 points or fewer, since no link held up there, fitted "
            "on earlier seasons and checked on later ones, so there the chance of the sides "
            "and the chance of the total multiply. Where it gives more, its covering went "
            f"with the over, a link of {BLOWOUT:+.2f}, which the fair chance counts."
        ),
        CFB_FOUND,
        CFB_CREDIT,
    ]


def sides_only(sport: str, underdog: int = -110) -> Event:
    """A game whose home team gives 6.5 points, with no total, and FanDuel's price on the
    underdog's points."""
    return event(
        book("fanduel", moneyline(-250, 200), spread(-110, underdog, -6.5)),
        book("draftkings", moneyline(-290, 235), spread(-110, -110, -6.5)),
        sport=sport,
    )


def names_listed(entry: ParlayBoost, played: Event) -> list[str]:
    found = recommend([entry], {played.sport: [played]}, LOCAL_NOW)
    return [pair_name(parlay) for each in found for parlay in each.same_game]


def test_a_football_narrow_win_is_listed_only_where_it_is_still_its_games_best() -> None:
    narrow, own = "Home Team moneyline + Away Team +6.5", "Home Team moneyline + Home Team -6.5"

    # The same prices: counted whole it is the best of its game, and at its share it is not.
    assert names_listed(boost(NCAAB), sides_only(NCAAB)) == [narrow]
    assert names_listed(boost(NCAAF), sides_only(NCAAF)) == [own]
    # A longer price on the underdog's points makes it the best again.
    assert names_listed(boost(NCAAF), sides_only(NCAAF, 120)) == [narrow]


def test_a_football_narrow_win_says_what_it_is_counted_at_in_the_list_and_the_price_check() -> None:
    entry = boost(NCAAF)
    played = sides_only(NCAAF, 120)

    lines = report_lines(entry, {NCAAF: [played]})
    ((narrow,),) = [each.same_game for each in recommend([entry], {NCAAF: [played]}, NOW)]
    checked = check_lines(check(entry, narrow, price(450)), entry, LOCAL_NOW)

    assert narrow.share == NARROW
    assert notes(lines)[:2] == [CFB_NARROW, CFB_CREDIT]
    assert CFB_NARROW in checked
    # Not beside a parlay that is counted whole.
    whole = report_lines(entry, {NCAAF: [sides_only(NCAAF)]})
    assert CFB_NARROW not in whole


def test_a_parlay_where_a_band_leans_is_priced_unlinked_and_the_notes_say_why() -> None:
    # The favourite gives 17.5 points, where its side leans to the over. FanDuel prices its
    # spread and the under longest, but that pair goes against the lean, so the underdog's
    # spread with the under is listed first.
    leaning = event(
        book("fanduel", spread(100, -115, -17.5), total(-120, 100, 55.5)),
        book("draftkings", spread(-110, -110, -17.5), total(-110, -110, 55.5)),
        sport=NCAAF,
    )
    entry = boost(NCAAF)

    found = recommend([entry], {NCAAF: [leaning]}, LOCAL_NOW)
    lines = render_text(PromoReport(LOCAL_NOW, found)).splitlines()

    parlays = [parlay for each in found for parlay in each.same_game]
    assert [pair_name(parlay) for parlay in parlays] == ["Away Team +17.5 + Under 55.5"]
    side, under = parlays[0].legs
    assert parlays[0].link == 0.0
    assert parlays[0].probability == pytest.approx(side.probability * under.probability)
    start = lines.index("    1. Away Team +17.5 + Under 55.5")
    assert "with their link counted" not in lines[start + 2]
    assert notes(lines)[:3] == [
        (
            "    In college football a game's side and its total are counted as unlinked where "
            "the favourite gives 21 points or fewer, since no link held up there, fitted on "
            "earlier seasons and checked on later ones, so there each fair chance is the two "
            "legs' chances multiplied. Where it gives more, its covering went with the over, "
            f"a link of {BLOWOUT:+.2f}, which the fair chance counts."
        ),
        CFB_FOUND,
        CFB_CREDIT,
    ]


def test_a_parlay_with_a_leg_on_a_whole_number_says_it_can_push() -> None:
    def game_at(number: int, point: float, points: float) -> Event:
        return event(
            book("fanduel", spread(100, -120, point), total(100, -120, points)),
            book("draftkings", spread(-110, -110, point), total(-110, -110, points)),
            sport=NCAAB,
            event_id=f"game-{number}",
            kickoff=KICKOFF + timedelta(hours=number),
        )

    # A spread on 3 points, one on 2.5 with a total on 141, and neither on a whole number.
    games = [game_at(1, -3.0, 140.5), game_at(2, -2.5, 141.0), game_at(3, -3.5, 139.5)]
    entry = boost(NCAAB, parlay_type="same_game")

    (found,) = recommend([entry], {NCAAB: games}, LOCAL_NOW)
    lines = render_text(PromoReport(LOCAL_NOW, [found])).splitlines()

    numbers = {parlay.event.event_id: n for n, parlay in enumerate(found.same_game, start=1)}
    assert len(numbers) == len(games)
    first, second = sorted([numbers["game-1"], numbers["game-2"]])
    assert notes(lines)[-1] == (
        f"    A leg on a whole number, as in parlays {first} and {second}, can push, which "
        "takes it out of the parlay and shortens its price. The fair chance and the price "
        "worth taking leave that out."
    )
    # Its price check says so too, and one with no such leg does not.
    for event_id, pushes in (("game-1", True), ("game-3", False)):
        parlay = found.same_game[numbers[event_id] - 1]
        checked = check_lines(check(entry, parlay, price(300)), entry, LOCAL_NOW)
        assert (f"    {optimizer.PARLAY_PUSH}" in checked) is pushes


def test_spreads_the_list_leaves_out_are_said_to_be_read_only_where_a_band_needs_them() -> None:
    # The list has each sport's moneyline and total at both books, but no spread.
    offered = PaMarkets(
        frozenset(
            (book, sport, market)
            for book in ("fanduel", "draftkings")
            for sport in (NFL, NCAAB, NCAAF)
            for market in ("h2h", "totals")
        )
    )

    def said(entry: AnyPromotion) -> list[str]:
        games = {sport: [game(sport)] for sport in entry.sports}
        (found,) = recommend([entry], games, NOW, offered=offered)
        return [remark for remark in found.remarks if "spreads were read" in remark]

    assert said(boost([NCAAB, NFL, NCAAF], parlay_type="same_game")) == [
        "Its college basketball and college football spreads were read all the same, for a "
        "credit, though none is recommended: a moneyline goes with the total in a same-game "
        "parlay only where the game's spread is known, which tells its band."
    ]
    either = promotion("profit_boost", boost=25, max_stake=10, parlays=True, sport=NCAAF)
    assert said(either) == [
        "Its college football spreads were read all the same, for a credit, though none is "
        "recommended: a moneyline goes with the total in a same-game parlay only where the "
        "game's spread is known, which tells its band."
    ]
    # None for the NFL, which has one band for every spread, or for a boost that lists no
    # moneyline with the total: none of two legs, for parlays across games alone, a single,
    # or no total named.
    for entry in (
        boost(NFL),
        promotion("parlay_boost", boost=30, min_legs=3, max_stake=25, sport=NCAAB),
        boost(NCAAB, parlay_type="across_games"),
        promotion("profit_boost", boost=25, max_stake=10, sport=NCAAB),
        boost(NCAAB, markets=["h2h", "spreads"]),
    ):
        assert said(entry) == []


def test_a_college_parlay_is_logged_under_its_sport() -> None:
    entry = boost(NCAAB, legs=3)
    ((parlay, *_),) = [found.same_game for found in recommend([entry], {NCAAB: [hoops()]}, NOW)]
    found = check(entry, parlay, price(600))

    assert "--sport basketball_ncaab --note 'same-game parlay for Test promotion'" in log_command(
        found, entry
    )
    # The price check says where the chance was measured, as the list does.
    assert CBB_CREDIT in check_lines(found, entry, LOCAL_NOW)
    assert log_values(found, entry)["sport"] == NCAAB
    # The NFL is the log's own default, so its command names no sport.
    nfl = boost(NFL, legs=3)
    ((first, *_),) = [found.same_game for found in recommend([nfl], {NFL: [hoops(1, NFL)]}, NOW)]
    assert "--sport" not in log_command(check(nfl, first, price(600)), nfl)
    assert not any(
        "Data provided by" in line
        for line in check_lines(check(nfl, first, price(600)), nfl, LOCAL_NOW)
    )
    assert log_values(check(nfl, first, price(600)), nfl)["sport"] == NFL


def with_points(played: Event) -> Event:
    """The game with a player's points priced at FanDuel."""
    props = Market("player_points", UPDATED, (Outcome("Over", price(-110), 20.5, "A Guard"),))
    fanduel, draftkings = played.books
    return replace(played, books=(replace(fanduel, markets=(*fanduel.markets, props)), draftkings))


def test_a_college_boost_that_names_player_props_says_they_are_not_paired() -> None:
    entry = boost(NCAAB, markets=[*MAIN, "player_points"])

    (found,) = recommend([entry], {NCAAB: [with_points(hoops())]}, NOW)

    assert found.same_game
    assert (
        "The tool pairs no player props in same-game parlays for college basketball: how a "
        "player prop goes with its game was measured only for the NFL."
    ) in found.remarks
    # Not that they were not measured, or that the players could not be placed.
    assert not any("Not paired in same-game parlays" in remark for remark in found.remarks)
    assert not any("Sleeper's player list" in remark for remark in found.remarks)


def test_props_read_outside_the_nfl_alone_do_not_send_the_owner_to_sleeper() -> None:
    # The list has player points for college basketball alone, so the NFL reads no prop,
    # and Sleeper's player list is never asked for.
    offered = PaMarkets(
        frozenset(
            (book, sport, market)
            for book in ("fanduel", "draftkings")
            for sport, markets in ((NFL, MAIN), (NCAAB, [*MAIN, "player_points"]))
            for market in markets
        )
    )
    entry = boost([NFL, NCAAB], markets=[*MAIN, "player_points"])
    assert not pairs_props([entry], offered)
    games = {NFL: [hoops(2, NFL)], NCAAB: [with_points(hoops())]}

    (found,) = recommend([entry], games, NOW, offered=offered)

    assert not any("Sleeper's player list" in remark for remark in found.remarks)
    assert (
        "Not paired in same-game parlays, because how they go with their game was not "
        "measured: player_points."
    ) in found.remarks
    # Read in an NFL game, a prop does need the players, and says so when they are missing.
    (nfl,) = recommend([entry], games, NOW)
    assert any("Sleeper's player list, which could not be read" in said for said in nfl.remarks)


def none_fits(entry: ParlayBoost, games: dict[str, list[Event]]) -> tuple[str, ...]:
    (found,) = recommend([entry], games, NOW)
    assert found.same_game == ()
    return found.remarks


CBB_LEFT_OUT = (
    "In college basketball a moneyline goes with the total only in a game whose spread was "
    "read. Where the favourite gives more than 5 points and up to 15, a side goes with the "
    "total only as the favourite's with the under or the underdog's with the over, and where "
    "it gives more than 20 only as the favourite's with the over or the underdog's with the "
    "under, and in both the favourite winning by less than the points does not go with the "
    "total."
)


def test_a_same_game_boost_says_which_way_a_leaning_band_lists_none_fitting() -> None:
    # Only the favourite's spread and the over are priced long enough for the boost's
    # legs, and from 5 to 10 points the favourite's side goes with the under.
    entry = boost(NCAAB, markets=["spreads", "totals"], parlay_type="same_game", min_leg_odds=-105)
    leaning = event(
        book("fanduel", spread(100, -130, -7.5), total(100, -130, 140.5)),
        book("draftkings", spread(-110, -110, -7.5), total(-110, -110, 140.5)),
        sport=NCAAB,
    )

    remarks = none_fits(entry, {NCAAB: [leaning]})

    assert remarks == (optimizer.NO_SAME_GAME, CBB_LEFT_OUT)
    # Where it leans no way, the same legs are listed.
    level = event(
        book("fanduel", spread(100, -130, -4.5), total(100, -130, 140.5)),
        book("draftkings", spread(-110, -110, -4.5), total(-110, -110, 140.5)),
        sport=NCAAB,
    )
    found = recommend([entry], {NCAAB: [level]}, NOW)
    names = [[parlay.legs for parlay in each.same_game] for each in found]
    assert len(names) == 1
    assert [[leg.outcome.name for leg in legs] for legs in names[0]] == [["Home Team", "Over"]]


def test_a_same_game_boost_with_no_college_pair_says_which_pairs_are_left_out() -> None:
    # Past 21 points, a moneyline goes with the total only as the favourite's, beside its
    # spread and the over, and this boost names no spread.
    moneyline_total = boost(NCAAF, markets=["h2h", "totals"], parlay_type="same_game")
    blowout_game = event(
        book("fanduel", moneyline(-5000, 1800), spread(-110, -110, -24.5), total(-110, -110, 58.5)),
        book(
            "draftkings", moneyline(-5000, 1800), spread(-110, -110, -24.5), total(-110, -110, 58.5)
        ),
        sport=NCAAF,
    )

    remarks = none_fits(moneyline_total, {NCAAF: [blowout_game]})

    assert remarks == (
        optimizer.NO_SAME_GAME,
        "In college football a moneyline goes with the total only in a game whose spread was "
        "read. Where the favourite gives more than 14 points, a side goes with the total only "
        "as the favourite's with the over or the underdog's with the under, the favourite "
        "winning by less than the points does not go with it, and past 21 a moneyline goes "
        "with it only as the favourite's, beside its own spread.",
    )
    both = boost([NFL, NCAAB], markets=["h2h", "totals"], parlay_type="same_game", legs=4)
    assert none_fits(both, {NCAAB: [hoops()]}) == (
        optimizer.NO_SAME_GAME,
        CBB_LEFT_OUT,
    )
    # An NFL boost has no such pairs left out.
    nfl = boost(NFL, markets=["h2h", "totals"], parlay_type="same_game", legs=4)
    assert none_fits(nfl, {NFL: [hoops(1, NFL)]}) == (optimizer.NO_SAME_GAME,)


def test_a_boost_for_another_sport_still_says_which_sports_were_measured() -> None:
    entry = boost(NHL, parlay_type="same_game")

    (found,) = recommend([entry], {NHL: [hoops(1, NHL)]}, NOW)

    assert found.same_game == ()
    assert found.remarks == (
        "It is for same-game parlays alone, and the tool lists none for the NHL: the links "
        "between a same-game parlay's legs were measured only for the NFL, college football, "
        "the NBA and college basketball.",
    )


def piece(each: Leg) -> same_game._Piece:
    team = "" if each.market == "totals" else each.outcome.name
    return same_game._Piece(each, team, each.market)


def test_beside_a_prop_a_side_and_the_total_are_linked_only_as_measured() -> None:
    # Props are paired in the NFL alone, but a pair of a side and the total is read as the
    # parlays without props read it, whatever the sport.
    legs = Legs(game(NCAAF))

    assert same_game._pair_link(piece(legs.favourite_covers), piece(legs.over)) == BLOWOUT
    assert same_game._pair_link(piece(legs.under), piece(legs.underdog_covers)) == BLOWOUT
    assert same_game._pair_link(piece(legs.under), piece(legs.favourite_covers)) is None
    assert same_game._pair_link(piece(legs.favourite_wins), piece(legs.over)) is None
    close = Legs(game(NCAAF, -6.5), point=-6.5)
    assert same_game._pair_link(piece(close.under), piece(close.favourite_covers)) == 0.0
    # A win at its own link, which is of the favourite with the over, so less of the under.
    hoops_legs = Legs(game(NCAAB, -12.5), point=-12.5, win=0.85)
    under = piece(hoops_legs.under)
    assert same_game._pair_link(piece(hoops_legs.favourite_wins), under) == -WINNING
    assert same_game._pair_link(piece(hoops_legs.favourite_covers), under) == 0.0
    nhl = Legs(game(NHL))
    assert same_game._pair_link(piece(nhl.favourite_covers), piece(nhl.over)) is None
