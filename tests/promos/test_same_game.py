"""Same-game parlays to look up for a parlay boost. Every game and price here is made up."""

from datetime import timedelta
from zoneinfo import ZoneInfo

import pytest

from sportstools.odds.consensus import FairChance
from sportstools.odds.models import Event, Outcome
from sportstools.odds.the_odds_api import NFL
from sportstools.promos import valuation
from sportstools.promos.legs import Leg
from sportstools.promos.models import AnyPromotion, ParlayBoost
from sportstools.promos.optimizer import recommend
from sportstools.promos.report import (
    PromoReport,
    at_least,
    check_lines,
    how_to_check,
    log_command,
    render_text,
    sections,
)
from sportstools.promos.same_game import (
    SHOWN,
    SameGameCheck,
    SameGameParlay,
    break_even,
    candidates,
    check,
    joint_chance,
    sides_chance,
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


def game(number: int, side: tuple[float, float], over_under: tuple[float, float]) -> Event:
    """A game whose spread and total FanDuel prices as given, and DraftKings at -110 a side.

    With DraftKings level, the FanDuel side priced longer is the one worth a leg.
    """
    return event(
        book("fanduel", spread(*side), total(*over_under)),
        book("draftkings", spread(-110, -110), total(-110, -110)),
        event_id=f"game-{number}",
        kickoff=KICKOFF + timedelta(hours=number),
    )


def slate() -> list[Event]:
    # Game 4 is priced alike at both books, so it is the worst of the four.
    return [
        game(1, (-105, -115), (-110, -110)),
        game(2, (-110, -110), (100, -120)),
        game(3, (-120, 100), (-115, -105)),
        game(4, (-110, -110), (-110, -110)),
    ]


def boost(**settings: object) -> ParlayBoost:
    values: dict[str, object] = {"boost": 50, "legs": 2, "max_stake": 25} | settings
    found = promotion("parlay_boost", **values)
    assert isinstance(found, ParlayBoost)
    return found


def pairs(entry: AnyPromotion, games: list[Event] | None = None) -> tuple[SameGameParlay, ...]:
    (found,) = recommend([entry], {NFL: slate() if games is None else games}, NOW)
    return found.same_game


def leg(market: str, outcome: Outcome, chance: float) -> Leg:
    return Leg(event(), "fanduel", market, outcome, UPDATED, FairChance(chance, 4))


def side_leg(point: float | None, chance: float) -> Leg:
    if point is None:
        return leg("h2h", Outcome("Home Team", 2.0), chance)
    return leg("spreads", Outcome("Home Team", 1.91, point), chance)


def over(chance: float) -> Leg:
    return leg("totals", Outcome("Over", 1.91, 44.5), chance)


def under(chance: float) -> Leg:
    return leg("totals", Outcome("Under", 1.91, 44.5), chance)


def test_unlinked_legs_are_as_likely_as_their_chances_multiplied() -> None:
    assert joint_chance(side_leg(-3.5, 0.5), over(0.4)) == pytest.approx(0.2)


def test_a_link_counts_for_the_favourite_with_the_over_and_the_underdog_with_the_under() -> None:
    apart = 0.5 * 0.4
    spread_both = (0.5 * 0.5 * 0.4 * 0.6) ** 0.5
    favourite, underdog = side_leg(-3.5, 0.5), side_leg(3.5, 0.5)

    assert joint_chance(favourite, over(0.4), 0.1) == pytest.approx(apart + 0.1 * spread_both)
    assert joint_chance(underdog, under(0.4), 0.1) == pytest.approx(apart + 0.1 * spread_both)
    assert joint_chance(underdog, over(0.4), 0.1) == pytest.approx(apart - 0.1 * spread_both)
    assert joint_chance(favourite, under(0.4), 0.1) == pytest.approx(apart - 0.1 * spread_both)


def test_a_side_without_points_given_is_the_favourites_when_likelier_to_win() -> None:
    likelier, less_likely = side_leg(None, 0.6), side_leg(None, 0.4)
    pick_em = side_leg(0.0, 0.55)

    assert joint_chance(likelier, over(0.5), 0.1) > 0.6 * 0.5
    assert joint_chance(less_likely, over(0.5), 0.1) < 0.4 * 0.5
    assert joint_chance(pick_em, over(0.5), 0.1) > 0.55 * 0.5


def test_the_chance_stays_inside_what_two_outcomes_can_share() -> None:
    # The most two outcomes share is the smaller chance, and the least is what the two
    # must overlap by when their chances add up to more than one.
    assert joint_chance(side_leg(-3.5, 0.9), over(0.3), 5.0) == pytest.approx(0.3)
    assert joint_chance(side_leg(-3.5, 0.9), under(0.3), 5.0) == pytest.approx(0.2)
    assert joint_chance(side_leg(-3.5, 0.2), under(0.3), 5.0) == 0.0


def test_the_break_even_price_loses_nothing_on_average() -> None:
    assert break_even(0.25, 0.5) == pytest.approx(3.0)
    level = break_even(0.24, 0.3)
    bet = valuation.profit_boost(25.0, level, 0.3, None)
    assert bet.expected_value(0.24) == pytest.approx(0.0)


def test_up_to_three_pairs_each_from_its_own_game_and_best_first() -> None:
    found = pairs(boost())

    assert len(found) == SHOWN
    assert [pair.first.event.event_id for pair in found] == ["game-3", "game-2", "game-1"]
    values = [pair.expected_value for pair in found]
    assert values == sorted(values, reverse=True)
    for pair in found:
        assert pair.first.market == "spreads"
        assert pair.second.market == "totals"
        assert pair.first.book == pair.second.book == "fanduel"
        assert pair.probability == pytest.approx(pair.first.probability * pair.second.probability)
        assert pair.separate_price == pytest.approx(pair.first.price * pair.second.price)
        assert pair.break_even == pytest.approx(break_even(pair.probability, 0.5))
        assert pair.legs == (pair.first, pair.second)


def test_the_best_pair_of_a_game_is_its_longest_priced_legs() -> None:
    (best, *_) = pairs(boost())

    assert (best.first.outcome.name, best.second.outcome.name) == ("Away Team", "Under")


def test_a_moneyline_side_can_be_paired_with_the_total() -> None:
    (found,) = pairs(
        boost(),
        [
            event(
                book("fanduel", moneyline(-150, 140), total(-110, -110)),
                book("draftkings", moneyline(-160, 135), total(-110, -110)),
            )
        ],
    )

    assert found.first.market == "h2h"


def test_a_game_with_no_total_has_no_pair() -> None:
    lone = event(book("fanduel", spread(-105, -115)), book("draftkings", spread(-110, -110)))

    assert pairs(boost(), [lone]) == ()


def test_a_boost_that_needs_more_than_two_legs_has_no_pairs() -> None:
    assert pairs(boost(legs=3)) == ()
    assert pairs(promotion("parlay_boost", boost_by_legs={3: 50, 4: 100}, max_stake=25)) == ()
    assert pairs(promotion("parlay_boost", boost_by_legs={2: 25, 3: 50}, max_stake=25)) != ()


def test_a_sport_the_link_was_not_measured_in_has_no_pairs() -> None:
    entry = boost(sport="basketball_nba")
    games = [replace_sport(each, "basketball_nba") for each in slate()]
    (found,) = recommend([entry], {"basketball_nba": games}, NOW)

    assert found.same_game == ()


def replace_sport(game: Event, sport: str) -> Event:
    return event(*game.books, event_id=game.event_id, kickoff=game.kickoff, sport=sport)


def test_a_leg_shorter_than_the_shortest_allowed_is_left_out() -> None:
    # Every leg is -105 or shorter but the even-money over in game 2.
    found = pairs(boost(min_leg_odds=-104))

    assert found == ()
    lone = pairs(boost(min_leg_odds=-104), [game(1, (100, 100), (100, -120))])
    assert [pair.first.price for pair in lone] == [price(100)]


def test_a_pair_whose_legs_multiply_to_less_than_the_shortest_price_is_left_out() -> None:
    # Every pair in these games multiplies to +290 or shorter, and the book's own price
    # is usually shorter still.
    assert pairs(boost(min_odds=300)) == ()
    assert len(pairs(boost(min_odds=240))) == SHOWN


def test_a_pair_whose_legs_multiply_past_the_longest_price_is_kept_and_ranked_at_it() -> None:
    # Every pair multiplies to +243 or longer, but the book's own price may be +240.
    entry = boost(max_odds=240)
    found = pairs(entry)

    assert len(found) == SHOWN
    for pair in found:
        stake = valuation.largest_boosted_stake(price(240), 0.5, 25.0, None)
        at_most = valuation.profit_boost(stake, price(240), 0.5, None)
        assert pair.expected_value == pytest.approx(at_most.expected_value(pair.probability))


def test_the_price_worth_taking_is_never_shorter_than_the_promotion_allows() -> None:
    # The pairs break even at +204 to +210 with the boost, but it applies only from +240.
    found = pairs(boost(min_odds=240))

    assert {round(pair.break_even, 6) for pair in found} == {price(240)}
    lines = render_text(
        PromoReport(LOCAL_NOW, recommend([boost(min_odds=240)], {NFL: slate()}, LOCAL_NOW))
    ).splitlines()
    assert sum("Worth taking at +240 or longer." in line for line in lines) == SHOWN


def test_a_pair_worth_taking_only_past_the_longest_price_allowed_is_left_out() -> None:
    # Each leg is an even chance at -130, so the pair multiplies to +213, inside the limit,
    # but with a 10% boost it is worth taking only at +273 or longer.
    short = [game(1, (-130, -130), (-130, -130))]

    assert pairs(boost(boost=10, max_odds=250), short) == ()
    (found,) = pairs(boost(boost=10, max_odds=300), short)
    assert found.break_even == pytest.approx(break_even(0.25, 0.1))


def test_a_parlay_insurance_has_no_pairs() -> None:
    entry = promotion("parlay_insurance", legs=4, max_stake=25, refund=100)

    assert pairs(entry) == ()


def test_candidates_takes_the_legs_as_given() -> None:
    (found,) = recommend([boost()], {NFL: slate()}, NOW)
    assert found.unhedged is not None

    assert candidates(boost(), found.unhedged.legs) == ()


def test_a_price_at_or_over_the_break_even_is_worth_taking() -> None:
    entry = boost()
    (pair, *_) = pairs(entry)

    longer = check(entry, pair, pair.break_even + 0.05)
    shorter = check(entry, pair, pair.break_even - 0.05)

    assert longer.worth_taking
    assert longer.stake == 25.0
    assert longer.expected_value > 0.0
    assert not shorter.worth_taking
    assert shorter.expected_value < 0.0
    assert shorter.qualifies


def test_a_price_outside_the_odds_limits_is_not_worth_taking() -> None:
    entry = boost(max_odds=400)
    (pair, *_) = pairs(entry)

    found = check(entry, pair, price(450))

    assert not found.qualifies
    assert not found.worth_taking


def test_a_cap_on_the_extra_winnings_lowers_the_stake() -> None:
    entry = boost(max_extra=10)
    (pair, *_) = pairs(entry)

    found = check(entry, pair, price(300))

    # 50% of the $20 a $6.67 stake wins at +300 is the $10 cap.
    assert found.stake == pytest.approx(6.67)


EASTERN = ZoneInfo("America/New_York")
LOCAL_NOW = NOW.astimezone(EASTERN)


def rendered(entry: AnyPromotion) -> PromoReport:
    return PromoReport(LOCAL_NOW, recommend([entry], {NFL: slate()}, LOCAL_NOW))


def test_the_report_lists_the_pairs_with_the_price_each_needs() -> None:
    lines = render_text(rendered(boost())).splitlines()

    start = lines.index(
        "  Same-game parlays to look up in the app: the book sets its own price for these, "
        "which the tool cannot see."
    )
    assert lines[start + 1 : start + 13] == [
        "    1. Away Team +3.5 + Under 44.5",
        "       Away Team at Home Team, Sun Dec 13, 4:00 PM EST",
        (
            "       Fair chance 24.1%. Apart, the legs make +290. Worth taking at +210 or "
            "longer. Prices seen 12 min ago."
        ),
        "    2. Away Team +3.5 + Over 44.5",
        "       Away Team at Home Team, Sun Dec 13, 3:00 PM EST",
        (
            "       Fair chance 24.4%. Apart, the legs make +282. Worth taking at +207 or "
            "longer. Prices seen 12 min ago."
        ),
        "    3. Home Team -3.5 + Over 44.5",
        "       Away Team at Home Team, Sun Dec 13, 2:00 PM EST",
        (
            "       Fair chance 24.7%. Apart, the legs make +273. Worth taking at +204 or "
            "longer. Prices seen 12 min ago."
        ),
        (
            "    In the NFL a game's side and its total were measured as unlinked, so each "
            "fair chance is the two legs' chances multiplied."
        ),
        (
            "    To check the price the app offers for parlay 1 to 3, with N its number and "
            "ODDS the price in American odds, such as +250:"
        ),
        "      uv run sportstools promos --promotion 'Test promotion' --same-game N --price ODDS",
    ]


def test_only_the_terminal_is_told_how_to_check_a_price() -> None:
    (section,) = sections(rendered(boost()))

    assert "Same-game parlays to look up in the app" in section
    assert "--same-game" not in section


def test_one_pair_is_named_as_parlay_1() -> None:
    (found,) = recommend([boost()], {NFL: [game(1, (-105, -115), (-110, -110))]}, LOCAL_NOW)

    assert how_to_check(found)[0].startswith("    To check the price the app offers for parlay 1,")


def test_a_promotion_with_no_pairs_says_nothing_of_them() -> None:
    text = render_text(rendered(boost(legs=3)))

    assert "Same-game" not in text
    assert "--same-game" not in text


@pytest.mark.parametrize(
    ("decimal", "text"),
    [(3.0, "+200"), (3.063, "+207"), (3.000000001, "+200"), (1.8, "-125"), (1.796, "-125")],
)
def test_a_break_even_price_is_rounded_to_the_longer_side(decimal: float, text: str) -> None:
    assert at_least(decimal) == text


def checked(entry: ParlayBoost, odds: float) -> tuple[list[str], SameGameCheck]:
    (pair, *_) = pairs(entry)
    found = check(entry, pair, price(odds))
    return check_lines(found, entry, LOCAL_NOW), found


def test_a_price_worth_taking_shows_its_stake_and_value() -> None:
    lines, _ = checked(boost(max_extra=10), 250)

    assert lines == [
        (
            "Test promotion: FanDuel 50% boost on a parlay of 2 legs, stake up to $25.00, "
            "extra winnings up to $10.00"
        ),
        "  Away Team +3.5 + Under 44.5, offered at +250",
        "    Away Team at Home Team, Sun Dec 13, 4:00 PM EST",
        (
            "    Fair chance 24.1%. Apart, the legs make +290. Worth taking at +210 or longer. "
            "Prices seen 12 min ago."
        ),
        "  Stake: $8.00, with the 50% boost",
        "  Expected value: $1.17",
        "  Worth taking at this price.",
    ]


def test_a_price_too_short_says_so() -> None:
    lines, _ = checked(boost(), 150)

    assert lines[-1] == (
        "  Not worth taking: the price is shorter than +210, so it loses money on average "
        "even with the boost."
    )


def test_a_price_outside_the_limits_says_the_boost_would_not_apply() -> None:
    lines, _ = checked(boost(max_odds=400), 450)

    assert lines[-1] == (
        "  +450 is outside this promotion's odds limits, so the boost would not apply."
    )


def test_the_log_command_logs_the_parlay_as_placed() -> None:
    entry = boost(max_extra=10)
    _, found = checked(entry, 250)

    assert log_command(found, entry) == (
        "uv run sportstools bets add --book fanduel --event 'Away Team at Home Team' "
        "--kickoff 2026-12-13T16:00 --market parlay --legs 2 --pick 'Away Team +3.5 + Under 44.5' "
        "--odds +250 --boost 50 --boost-cap 10 --stake 8.00 --note 'same-game parlay'"
    )
    uncapped = boost()
    _, plain = checked(uncapped, 250)
    assert "--boost-cap" not in log_command(plain, uncapped)


def team_leg(market: str, team: str, point: float | None, chance: float) -> Leg:
    return leg(market, Outcome(team, 2.0, point), chance)


def home_moneyline(chance: float) -> Leg:
    return team_leg("h2h", "Home Team", None, chance)


def test_a_team_covering_and_winning_both_win_at_the_less_likely_legs_chance() -> None:
    # Giving 3.5 points, covering means winning; getting them, winning means covering.
    assert sides_chance(home_moneyline(0.7), team_leg("spreads", "Home Team", -3.5, 0.55)) == 0.55
    assert sides_chance(home_moneyline(0.3), team_leg("spreads", "Home Team", 3.5, 0.45)) == 0.3


def test_a_favourite_winning_by_less_than_the_points_is_the_two_chances_less_1() -> None:
    underdog_covers = team_leg("spreads", "Away Team", 3.5, 0.45)

    assert sides_chance(home_moneyline(0.7), underdog_covers) == pytest.approx(0.15)
    # The two chances do not overlap, so the market gives the band no chance.
    assert sides_chance(home_moneyline(0.5), underdog_covers) is None


def test_an_underdogs_moneyline_with_the_favourites_spread_never_wins() -> None:
    favourite_covers = team_leg("spreads", "Away Team", -3.5, 0.55)

    assert sides_chance(home_moneyline(0.3), favourite_covers) is None


def test_a_spread_on_a_whole_number_is_not_paired_with_a_moneyline() -> None:
    assert sides_chance(home_moneyline(0.7), team_leg("spreads", "Home Team", -3.0, 0.5)) is None
    assert sides_chance(home_moneyline(0.7), team_leg("spreads", "Home Team", None, 0.5)) is None


def sides_game(spread_point: float = -3.5, event_id: str = "game-1") -> Event:
    """A game with a moneyline and a spread and no total, priced a little apart."""
    return event(
        book("fanduel", moneyline(-200, 175), spread(-110, -105, spread_point)),
        book("draftkings", moneyline(-210, 170), spread(-110, -110, spread_point)),
        event_id=event_id,
    )


def test_a_moneyline_and_a_spread_from_one_game_are_paired() -> None:
    (found,) = pairs(boost(), [sides_game()])

    assert found.linked
    assert (found.first.market, found.second.market) == ("h2h", "spreads")
    assert found.probability == pytest.approx(sides_chance(found.first, found.second))
    assert found.separate_price == pytest.approx(found.first.price * found.second.price)
    assert found.likely_price == pytest.approx(
        found.first.fair_return * found.second.fair_return / found.probability
    )
    assert found.break_even == pytest.approx(break_even(found.probability, 0.5))


def test_a_side_with_the_total_is_not_linked_and_its_likely_price_is_the_legs_multiplied() -> None:
    for pair in pairs(boost()):
        assert not pair.linked
        assert pair.likely_price == pytest.approx(pair.separate_price)


def test_a_game_with_a_whole_number_spread_and_no_total_has_no_pair() -> None:
    assert pairs(boost(), [sides_game(-3.0)]) == ()


def test_a_game_keeps_its_best_pair_of_either_kind() -> None:
    legs = [
        leg("h2h", Outcome("Home Team", price(-200)), 0.66),
        leg("h2h", Outcome("Away Team", price(175)), 0.34),
        leg("spreads", Outcome("Home Team", price(-110), -3.5), 0.5),
        leg("spreads", Outcome("Away Team", price(-105), 3.5), 0.5),
        leg("totals", Outcome("Over", price(-110), 44.5), 0.5),
        leg("totals", Outcome("Under", price(-110), 44.5), 0.5),
    ]
    each = [
        pair for first in legs for second in legs for pair in candidates(boost(), [first, second])
    ]
    kinds = {pair.linked for pair in each}

    assert kinds == {True, False}
    assert candidates(boost(), legs) == (max(each, key=lambda pair: pair.expected_value),)


def test_a_pair_whose_likely_price_is_shorter_than_the_shortest_allowed_is_left_out() -> None:
    # The home team's moneyline with its own -3.5 multiplies to about +186, but the book
    # prices the two as one, nearer the spread alone.
    favourite = [
        leg("h2h", Outcome("Home Team", price(-200)), 0.66),
        leg("spreads", Outcome("Home Team", price(-105), -3.5), 0.5),
    ]
    listed = candidates(boost(), favourite)
    assert len(listed) == 1
    found = listed[0]

    assert found.separate_price > price(180)
    assert found.likely_price < price(100)
    assert candidates(boost(min_odds=100), favourite) == ()


def linked_report(entry: ParlayBoost) -> list[str]:
    return render_text(
        PromoReport(LOCAL_NOW, recommend([entry], {NFL: [sides_game()]}, LOCAL_NOW))
    ).splitlines()


def test_the_report_says_where_a_linked_pairs_price_is_likelier_to_be() -> None:
    lines = linked_report(boost())

    start = lines.index(
        "  Same-game parlays to look up in the app: the book sets its own price for these, "
        "which the tool cannot see."
    )
    (found,) = pairs(boost(), [sides_game()])
    first, second = lines[start + 1], lines[start + 3]
    assert first.startswith("    1. ")
    assert " moneyline + " in first
    assert ", but they move together, so expect a price nearer " in second
    assert lines[start + 4 : start + 6] == [
        (
            "    A moneyline and a spread from one game are both settled by the final margin. "
            "For one team the fair chance is the less likely leg's, and for the favourite's "
            "moneyline with the underdog's spread it is the chance the favourite wins by less "
            "than the points."
        ),
        "    If the app will not combine a moneyline with a spread, try the next pair.",
    ]
    assert not any("measured as unlinked" in line for line in lines)
    assert found.linked


def test_a_linked_pair_is_checked_and_logged_like_any_other() -> None:
    entry = boost()
    (pair,) = pairs(entry, [sides_game()])
    found = check(entry, pair, price(300))

    assert found.expected_value == pytest.approx(
        valuation.profit_boost(found.stake, price(300), 0.5, None).expected_value(pair.probability)
    )
    command = log_command(found, entry)
    assert "--legs 2" in command
    assert f"--pick '{pair.first.outcome.name} moneyline + " in command
