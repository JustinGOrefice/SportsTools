"""Same-game parlays in college basketball and college football, whose sides and totals
were measured apart from the NFL's. Every game and price here is made up."""

from dataclasses import replace
from datetime import timedelta
from zoneinfo import ZoneInfo

import pytest

from sportstools.odds.consensus import FairChance
from sportstools.odds.models import Event, Market, Outcome
from sportstools.odds.the_odds_api import NCAAB, NCAAF, NFL
from sportstools.promos import copula, same_game
from sportstools.promos.legs import Leg
from sportstools.promos.models import ParlayBoost
from sportstools.promos.optimizer import recommend
from sportstools.promos.players import Players
from sportstools.promos.report import PromoReport, log_command, log_values, render_text
from sportstools.promos.same_game import (
    NARROW_WIN_SPORTS,
    PROP_SPORTS,
    SIDE_TOTAL_LINKS,
    SameGameParlay,
    candidates,
    chance,
    check,
    game_spread,
    link_for,
    side_total_link,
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

NBA = "basketball_nba"
LOCAL_NOW = NOW.astimezone(ZoneInfo("America/New_York"))
# How far a college football favourite's margin goes with the points once it gives more
# than 21 points, from the favourite covering with the over.
BLOWOUT = SIDE_TOTAL_LINKS[NCAAF][1][1]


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
    assert {NFL, NCAAB, NCAAF} == same_game.MEASURED_SPORTS
    assert {NFL} == PROP_SPORTS
    # The favourite winning by less than the points did not hold in college football.
    assert {NFL, NCAAB} == NARROW_WIN_SPORTS


def test_the_link_of_the_margin_with_the_points_is_the_sports_and_the_spreads() -> None:
    assert side_total_link(game(NFL), None) == 0.0
    assert side_total_link(game(NCAAB), 30.5) == 0.0
    # College football's is 0 up to 21 points and linked past them, from either side.
    assert side_total_link(game(NCAAF), 21.0) == 0.0
    assert side_total_link(game(NCAAF), -21.5) == BLOWOUT
    assert BLOWOUT > 0.0
    # Without a spread, college football's band is not known.
    assert side_total_link(game(NCAAF), None) is None
    assert side_total_link(game(NBA), 3.5) is None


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
    nba = Legs(game(NBA))

    assert link_for([nba.favourite_wins, nba.favourite_covers]) == 0.0
    assert link_for([nba.over]) == 0.0
    assert link_for([nba.favourite_covers, nba.over]) is None
    blowout = Legs(game(NCAAF))
    assert link_for([blowout.underdog_wins, blowout.over]) == BLOWOUT


def test_a_chance_needs_the_link_measured_for_its_sport() -> None:
    nba = Legs(game(NBA))

    with pytest.raises(ValueError, match="was not measured"):
        chance([nba.favourite_covers, nba.over])
    # Given a link, it is worked out as for any game.
    assert chance([nba.favourite_covers, nba.over], 0.0) == pytest.approx(0.25)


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


def test_a_link_that_makes_the_legs_less_likely_does_not_lengthen_their_price() -> None:
    legs = Legs(game(NCAAF))

    (found,) = listed(NCAAF, legs.favourite_covers, legs.under)

    assert found.probability < 0.25
    fair = legs.favourite_covers.fair_return * legs.under.fair_return
    assert found.likely_price == pytest.approx(fair / 0.25)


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


def test_without_a_spread_read_a_college_football_moneyline_is_not_paired_with_the_total() -> None:
    # Its link depends on the spread, so it is not known.
    football = Legs(game(NCAAF, None))
    basketball = Legs(game(NCAAB, None))

    assert listed(NCAAF, football.favourite_wins, football.over) == ()
    (found,) = listed(NCAAB, basketball.favourite_wins, basketball.over)
    assert found.probability == pytest.approx(0.97 * 0.5)


def test_a_narrow_win_is_listed_in_college_basketball_but_not_college_football() -> None:
    for sport, kept in ((NCAAB, True), (NCAAF, False)):
        legs = Legs(game(sport, -6.5), point=-6.5, win=0.7)
        pair = listed(sport, legs.favourite_wins, legs.underdog_covers)
        three = listed(sport, legs.favourite_wins, legs.underdog_covers, legs.over, count=3)

        assert bool(pair) is kept
        assert bool(three) is kept
        # One team's moneyline with its own spread is listed in both.
        assert listed(sport, legs.favourite_wins, legs.favourite_covers, legs.over, count=3)
    legs = Legs(game(NCAAB, -6.5), point=-6.5, win=0.7)
    (found,) = listed(NCAAB, legs.favourite_wins, legs.underdog_covers, legs.over, count=3)
    assert found.probability == pytest.approx((0.7 - 0.5) * 0.5)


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
NO_NARROW_WIN = (
    "    In college football the favourite's moneyline with the underdog's spread is not "
    "listed: on past games the favourite won by less than the points less often than the "
    "two legs' chances said."
)


def test_a_college_basketball_parlay_names_its_sport_and_where_it_was_measured() -> None:
    lines = report_lines(boost(NCAAB, legs=3), {NCAAB: [hoops()]})

    assert "    1. Home Team moneyline + Away Team +6.5 + Over 145.5" in lines
    assert notes(lines)[:2] == [
        (
            "    In college basketball a game's margin and its total were measured as unlinked, "
            "so the chance of the sides and the chance of the total multiply."
        ),
        CBB_CREDIT,
    ]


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
    named = {NFL: "the NFL", NCAAB: "college basketball"}
    said = [line for line in notes(lines) if line.startswith("    In ")]
    assert said == [
        f"    In {named[sport]} a game's side and its total were measured as unlinked, so each "
        "fair chance is the two legs' chances multiplied."
        for sport in sports
    ]
    # The credit follows its own sport's note. The NFL's sources are in the README.
    assert notes(lines) == [
        line
        for sport, note in zip(sports, said, strict=True)
        for line in ([note, CBB_CREDIT] if sport == NCAAB else [note])
    ]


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
            "    In college football a game's side and its total were measured as unlinked "
            "where the favourite gives 21 points or fewer, so there each fair chance is the two "
            "legs' chances multiplied. Where it gives more, its covering went with the over, a "
            f"link of {BLOWOUT:+.2f}, which the fair chance counts, and a moneyline goes with "
            "the total there only as the favourite's, beside its spread: an upset did not go "
            "with the total as the link says."
        ),
        NO_NARROW_WIN,
        CFB_CREDIT,
    ]


def test_a_close_college_football_game_says_only_where_it_was_unlinked() -> None:
    lines = report_lines(boost(NCAAF, legs=3), {NCAAF: [hoops(1, NCAAF)]})

    assert notes(lines)[:3] == [
        (
            "    In college football a game's margin and its total were measured as unlinked "
            "where the favourite gives 21 points or fewer, so there the chance of the sides "
            "and the chance of the total multiply."
        ),
        NO_NARROW_WIN,
        CFB_CREDIT,
    ]


def test_a_college_parlay_is_logged_under_its_sport() -> None:
    entry = boost(NCAAB, legs=3)
    ((parlay, *_),) = [found.same_game for found in recommend([entry], {NCAAB: [hoops()]}, NOW)]
    found = check(entry, parlay, price(600))

    assert "--sport basketball_ncaab --note 'same-game parlay'" in log_command(found, entry)
    assert log_values(found, entry)["sport"] == NCAAB
    # The NFL is the log's own default, so its command names no sport.
    nfl = boost(NFL, legs=3)
    ((first, *_),) = [found.same_game for found in recommend([nfl], {NFL: [hoops(1, NFL)]}, NOW)]
    assert "--sport" not in log_command(check(nfl, first, price(600)), nfl)
    assert log_values(check(nfl, first, price(600)), nfl)["sport"] == NFL


def test_a_college_boost_that_names_player_props_says_they_are_not_paired() -> None:
    entry = boost(NCAAB, markets=[*MAIN, "player_points"])
    props = Market("player_points", UPDATED, (Outcome("Over", price(-110), 20.5, "A Guard"),))
    played = hoops()
    fanduel, draftkings = played.books
    with_props = replace(
        played, books=(replace(fanduel, markets=(*fanduel.markets, props)), draftkings)
    )

    (found,) = recommend([entry], {NCAAB: [with_props]}, NOW)

    assert found.same_game
    assert (
        "The tool pairs no player props in same-game parlays for college basketball: how a "
        "player prop goes with its game was measured only for the NFL."
    ) in found.remarks
    # Not that they were not measured, or that the players could not be placed.
    assert not any("Not paired in same-game parlays" in remark for remark in found.remarks)
    assert not any("Sleeper's player list" in remark for remark in found.remarks)


def test_an_nba_boost_still_says_which_sports_were_measured() -> None:
    entry = boost(NBA, parlay_type="same_game")

    (found,) = recommend([entry], {NBA: [hoops(1, NBA)]}, NOW)

    assert found.same_game == ()
    assert found.remarks == (
        "It is for same-game parlays alone, and the tool lists none for the NBA: the links "
        "between a same-game parlay's legs were measured only for the NFL, college football "
        "and college basketball.",
    )


def piece(each: Leg) -> same_game._Piece:
    team = "" if each.market == "totals" else each.outcome.name
    return same_game._Piece(each, team, each.market)


def test_beside_a_prop_a_side_and_the_total_are_linked_only_as_measured() -> None:
    # Props are paired in the NFL alone, but a pair of a side and the total is read as the
    # parlays without props read it, whatever the sport.
    legs = Legs(game(NCAAF))

    assert same_game._pair_link(piece(legs.favourite_covers), piece(legs.over)) == BLOWOUT
    assert same_game._pair_link(piece(legs.under), piece(legs.favourite_covers)) == -BLOWOUT
    assert same_game._pair_link(piece(legs.favourite_wins), piece(legs.over)) is None
    nba = Legs(game(NBA))
    assert same_game._pair_link(piece(nba.favourite_covers), piece(nba.over)) is None
