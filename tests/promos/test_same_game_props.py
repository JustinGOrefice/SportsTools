"""Same-game parlays with a player prop, for a parlay boost. Every player, game and price
here is made up."""

import math
from collections.abc import Sequence
from dataclasses import replace
from datetime import timedelta

import pytest

from sportstools.odds.consensus import FairChance
from sportstools.odds.models import Event, Outcome
from sportstools.odds.the_odds_api import NFL
from sportstools.promos import same_game
from sportstools.promos.copula import below_all
from sportstools.promos.legs import Leg
from sportstools.promos.models import ParlayBoost
from sportstools.promos.optimizer import recommend
from sportstools.promos.players import Players
from sportstools.promos.report import PromoReport, render_text
from sportstools.promos.same_game import (
    OPPONENTS,
    PROP_LINKS,
    PROP_PAIR_LINKS,
    PROP_POSITIONS,
    SAME_PLAYER,
    SIDE_TOTAL_LINKS,
    TEAMMATES,
    SameGameParlay,
    candidates,
    latent_joint,
    link_key,
)
from tests.promos.builders import (
    NOW,
    UPDATED,
    book,
    event,
    moneyline,
    points,
    promotion,
    spread,
    total,
)

Matrix = Sequence[Sequence[float]]

PLAYERS = Players(
    [
        ("Pat Passer", "Home Team", "QB"),
        ("Rex Runner", "Home Team", "RB"),
        ("Hal Hands", "Home Team", "WR"),
        ("Cal Catcher", "Away Team", "WR"),
        ("Quinn Scrambler", "Away Team", "QB"),
    ]
)


def boost(**settings: object) -> ParlayBoost:
    values: dict[str, object] = {"boost": 50, "legs": 2, "max_stake": 25} | settings
    # A boost for a number of legs or more names no number exactly.
    values = {key: value for key, value in values.items() if value is not None}
    found = promotion("parlay_boost", **values)
    assert isinstance(found, ParlayBoost)
    return found


def leg(market: str, outcome: Outcome, chance: float = 0.5) -> Leg:
    return Leg(event(), "fanduel", market, outcome, UPDATED, FairChance(chance, 4))


def prop(market: str, player: str, side: str = "Over", chance: float = 0.5) -> Leg:
    return leg(market, Outcome(side, 1.91, 50.5, player), chance)


def game_total(side: str = "Over", chance: float = 0.5) -> Leg:
    return leg("totals", Outcome(side, 1.91, 44.5), chance)


def team_spread(team: str, chance: float = 0.5) -> Leg:
    return leg("spreads", Outcome(team, 1.91, -3.5), chance)


def only(*legs: Leg, players: Players | None = PLAYERS) -> SameGameParlay:
    found = candidates(boost(), legs, players)
    assert len(found) == 1
    return found[0]


def test_every_measured_prop_has_its_positions() -> None:
    assert set(PROP_POSITIONS) == set(PROP_LINKS)


def test_a_latent_link_of_nothing_multiplies_the_chances() -> None:
    assert latent_joint(0.3, 0.6, 0.0) == pytest.approx(0.18)


def test_a_latent_link_at_even_chances_is_the_arcsine_law() -> None:
    for link in (0.336, -0.2):
        expected = 0.25 + math.asin(link) / (2 * math.pi)
        assert latent_joint(0.5, 0.5, link) == pytest.approx(expected, abs=1e-6)


def test_a_latent_link_counts_for_less_far_from_the_middle() -> None:
    near = latent_joint(0.5, 0.5, 0.3) - 0.25
    far = latent_joint(0.1, 0.5, 0.3) - 0.05
    assert 0 < far < near


def test_a_certain_or_impossible_leg_needs_no_link() -> None:
    assert latent_joint(0.0, 0.5, 0.3) == 0.0
    assert latent_joint(1.0, 0.4, 0.3) == 0.4
    assert latent_joint(0.4, 1.0, -0.3) == 0.4


def test_passing_yards_go_with_the_over() -> None:
    found = only(game_total("Over"), prop("player_pass_yds", "Pat Passer", "Over"))

    assert found.legs[0].market == "totals"
    assert found.has_prop
    assert found.probability == pytest.approx(latent_joint(0.5, 0.5, 0.336))
    assert found.probability > 0.25
    assert found.likely_price == pytest.approx(found.separate_price * 0.25 / found.probability)
    assert found.likely_price < found.separate_price


def test_a_book_is_not_counted_on_to_pay_more_for_legs_that_go_apart() -> None:
    found = only(game_total("Under"), prop("player_pass_yds", "Pat Passer", "Over"))

    assert found.probability < 0.25
    assert found.likely_price == found.separate_price


@pytest.mark.parametrize(
    ("prop_side", "total_side", "sign"),
    [("Over", "Under", -1.0), ("Under", "Over", -1.0), ("Under", "Under", 1.0)],
)
def test_the_link_turns_with_each_side(prop_side: str, total_side: str, sign: float) -> None:
    found = only(game_total(total_side), prop("player_pass_yds", "Pat Passer", prop_side))

    assert found.probability == pytest.approx(latent_joint(0.5, 0.5, sign * 0.336))


def test_an_anytime_touchdowns_yes_counts_as_its_over() -> None:
    found = only(game_total("Over"), prop("player_anytime_td", "Cal Catcher", "Yes", 0.3))

    assert found.probability == pytest.approx(latent_joint(0.5, 0.3, 0.253))


def test_rushing_yards_go_with_his_own_team_covering() -> None:
    own = only(team_spread("Home Team"), prop("player_rush_yds", "Rex Runner"))
    theirs = only(team_spread("Away Team"), prop("player_rush_yds", "Rex Runner"))

    assert own.probability == pytest.approx(latent_joint(0.5, 0.5, 0.323))
    assert theirs.probability == pytest.approx(latent_joint(0.5, 0.5, -0.323))


def test_a_moneyline_takes_the_link_measured_for_winning() -> None:
    moneyline = leg("h2h", Outcome("Home Team", 1.91))

    found = only(moneyline, prop("player_rush_yds", "Rex Runner"))

    assert found.probability == pytest.approx(latent_joint(0.5, 0.5, 0.329))


def test_a_prop_measured_as_unlinked_with_a_side_is_priced_apart() -> None:
    found = only(team_spread("Away Team"), prop("player_pass_yds", "Pat Passer"))

    assert found.probability == pytest.approx(0.25)
    assert found.likely_price == found.separate_price
    assert found.has_prop


def test_an_alternate_line_takes_its_markets_link() -> None:
    found = only(game_total("Over"), prop("player_pass_yds_alternate", "Pat Passer"))

    assert found.probability == pytest.approx(latent_joint(0.5, 0.5, 0.336))


@pytest.mark.parametrize(
    ("market", "player"),
    [
        # Not on either team, or not found at all.
        ("player_pass_yds", "Someone Else"),
        # A receiver's rushing was not measured.
        ("player_rush_yds", "Hal Hands"),
        # A market whose link was not measured.
        ("player_kicking_points", "Pat Passer"),
    ],
)
def test_a_prop_that_cannot_be_placed_is_not_paired(market: str, player: str) -> None:
    assert candidates(boost(), [game_total(), prop(market, player)], PLAYERS) == ()


def test_a_prop_without_a_named_player_is_not_paired() -> None:
    nameless = leg("player_pass_yds", Outcome("Over", 1.91, 250.5))

    assert candidates(boost(), [game_total(), nameless], PLAYERS) == ()


def test_without_the_players_no_prop_is_paired() -> None:
    assert candidates(boost(), [game_total(), prop("player_pass_yds", "Pat Passer")]) == ()


def test_a_pair_the_book_would_price_under_the_shortest_allowed_is_left_out() -> None:
    legs = [
        leg("totals", Outcome("Over", 2.0, 44.5)),
        leg("player_pass_tds", Outcome("Over", 2.0, 1.5, "Pat Passer")),
    ]
    # The legs make 4.0, but the link makes the pair likelier, so the book would offer
    # about 3.05.
    assert candidates(boost(min_odds=200), legs, PLAYERS) != ()
    assert candidates(boost(min_odds=210), legs, PLAYERS) == ()


def prop_game() -> Event:
    """A game with its total and a quarterback's passing yards at both books."""
    yards = "player_pass_yds"
    return event(
        book(
            "fanduel",
            spread(-110, -110),
            total(-110, -110),
            points("Pat Passer", 250.5, 120, -140, yards),
        ),
        book(
            "draftkings",
            spread(-110, -110),
            total(-110, -110),
            points("Pat Passer", 250.5, -110, -110, yards),
        ),
    )


def test_a_parlay_boost_on_props_lists_a_prop_pair() -> None:
    entry = boost(markets=["spreads", "totals", "player_pass_yds"])

    (found,) = recommend([entry], {NFL: [prop_game()]}, NOW, players=PLAYERS)

    (pair,) = found.same_game
    assert pair.has_prop
    assert pair.legs[1].market == "player_pass_yds"
    assert pair.legs[1].outcome.description == "Pat Passer"


def test_a_son_sleeper_does_not_list_is_not_paired_as_his_father() -> None:
    yards = "player_pass_yds"
    game = prop_game()
    father, son = (
        points("Pat Passer", 250.5, -110, -110, yards),
        points("Pat Passer Jr", 220.5, 120, -140, yards),
    )
    both = replace(father, outcomes=father.outcomes + son.outcomes)
    books = (
        # The promotion's own book prices the son alone.
        replace(game.books[0], markets=(total(-110, -110), son)),
        replace(game.books[1], markets=(total(-110, -110), both)),
    )
    entry = boost(markets=["totals", yards])

    (found,) = recommend([entry], {NFL: [replace(game, books=books)]}, NOW, players=PLAYERS)
    (named,) = recommend(
        [entry],
        {NFL: [replace(game, books=books)]},
        NOW,
        players=Players([("Pat Passer", "Home Team", "QB"), ("Pat Passer Jr.", "Away Team", "QB")]),
    )

    assert found.same_game == ()
    (pair,) = named.same_game
    assert [leg.outcome.description for leg in pair.legs] == [None, "Pat Passer Jr"]


def test_without_the_players_a_parlay_boost_says_its_props_are_not_paired() -> None:
    entry = boost(markets=["spreads", "totals", "player_pass_yds"])

    (found,) = recommend([entry], {NFL: [prop_game()]}, NOW)

    assert not any(pair.has_prop for pair in found.same_game)
    assert any("not paired in same-game parlays" in remark for remark in found.remarks)


def test_a_parlay_boost_names_the_props_it_does_not_pair() -> None:
    entry = boost(markets=["totals", "player_pass_yds", "player_points"])

    (found,) = recommend([entry], {NFL: [prop_game()]}, NOW, players=PLAYERS)

    assert (
        "Not paired in same-game parlays, because how they go with their game was not "
        "measured: player_points."
    ) in found.remarks


def test_a_parlay_boost_in_a_sport_not_measured_says_why_once() -> None:
    nhl = "icehockey_nhl"
    entry = boost(markets=["totals", "player_points"], sport=nhl)
    games = [replace(prop_game(), sport=nhl)]

    # With the players or without, its props are not paired for the one reason.
    for players in (PLAYERS, None):
        (found,) = recommend([entry], {nhl: games}, NOW, players=players)

        assert not any("paired" in remark for remark in found.remarks)
        assert (
            "The tool lists no same-game parlays for the NHL: the links between a same-game "
            "parlay's legs were measured only for the NFL, college football, the NBA and "
            "college basketball."
        ) in found.remarks


@pytest.mark.parametrize("sport", [NFL, "icehockey_nhl"])
def test_a_boost_for_parlays_across_games_says_nothing_of_pairing_its_props(sport: str) -> None:
    # It takes no same-game parlay, so there is none to pair a prop in, with the players or
    # without, in a sport that was measured or one that was not.
    entry = boost(markets=["totals", "player_pass_yds"], parlay_type="across_games", sport=sport)
    games = [replace(prop_game(), sport=sport)]

    (found,) = recommend([entry], {sport: games}, NOW)

    assert found.same_game == ()
    assert not any("paired" in remark for remark in found.remarks)
    assert not any("same-game parlays" in remark for remark in found.remarks)


def test_a_parlay_boost_pairing_every_prop_says_nothing_of_it() -> None:
    entry = boost(markets=["totals", "player_pass_yds"])

    (found,) = recommend([entry], {NFL: [prop_game()]}, NOW, players=PLAYERS)

    assert not any("paired" in remark for remark in found.remarks)


def test_a_prop_can_be_a_leg_of_a_parlay_across_games() -> None:
    later = event(*prop_game().books, event_id="game-2", kickoff=prop_game().kickoff + timedelta(1))
    entry = boost(markets=["player_pass_yds"])

    (found,) = recommend([entry], {NFL: [prop_game(), later]}, NOW, players=PLAYERS)

    assert found.unhedged is not None
    assert {leg.market for leg in found.unhedged.legs} == {"player_pass_yds"}


def test_the_report_names_the_props_market_and_its_link() -> None:
    entry = boost(markets=["totals", "player_pass_yds"])
    report = PromoReport(NOW, recommend([entry], {NFL: [prop_game()]}, NOW, players=PLAYERS))

    text = render_text(report)

    assert "1. Over 44.5 + Pat Passer passing yards: Over 250.5" in text
    assert "with their link counted" in text
    assert "A player prop was measured as linked with its game's total, its sides" in text
    assert "a game's side and its total were measured as unlinked" not in text


def test_a_report_with_both_kinds_of_pair_says_how_each_is_priced() -> None:
    entry = boost(markets=["spreads", "totals", "player_pass_yds"])
    plain = event(
        book("fanduel", spread(-105, -115), total(100, -120)),
        book("draftkings", spread(-110, -110), total(-110, -110)),
        event_id="game-2",
    )
    report = PromoReport(NOW, recommend([entry], {NFL: [prop_game(), plain]}, NOW, players=PLAYERS))

    text = render_text(report)

    assert "so a side with the total has a fair chance of the two legs' chances" in text
    assert "A player prop was measured as linked" in text


def test_every_measured_prop_pair_is_of_measured_props_in_order() -> None:
    for (first, second, relation), link in PROP_PAIR_LINKS.items():
        assert first <= second
        assert {first, second} <= set(PROP_LINKS)
        assert relation in {SAME_PLAYER, TEAMMATES, OPPONENTS}
        assert -1.0 < link < 1.0
        if relation == SAME_PLAYER:
            assert first != second
            assert PROP_POSITIONS[first] & PROP_POSITIONS[second]


def test_two_passers_props_go_together() -> None:
    found = only(prop("player_pass_yds", "Pat Passer"), prop("player_pass_yds", "Quinn Scrambler"))

    assert found.has_prop
    assert {leg.outcome.description for leg in found.legs} == {"Pat Passer", "Quinn Scrambler"}
    assert found.probability == pytest.approx(latent_joint(0.5, 0.5, 0.093))
    assert found.likely_price < found.separate_price


def test_one_players_two_props_take_the_link_measured_for_the_same_player() -> None:
    found = only(prop("player_pass_tds", "Pat Passer"), prop("player_pass_yds", "Pat Passer"))

    assert found.probability == pytest.approx(latent_joint(0.5, 0.5, 0.471))


def test_a_father_and_a_son_on_one_team_are_teammates() -> None:
    players = Players([("Pat Catcher", "Home Team", "WR"), ("Pat Catcher Jr.", "Home Team", "WR")])

    found = only(
        prop("player_receptions", "Pat Catcher"),
        prop("player_receptions", "Pat Catcher Jr"),
        players=players,
    )

    link = PROP_PAIR_LINKS["player_receptions", "player_receptions", TEAMMATES]
    assert found.probability == pytest.approx(latent_joint(0.5, 0.5, link))


def test_a_passer_and_a_teammates_receiving_yards_go_together() -> None:
    found = only(
        prop("player_pass_yds", "Pat Passer"),
        prop("player_reception_yds", "Hal Hands", chance=0.4),
    )

    assert found.probability == pytest.approx(latent_joint(0.5, 0.4, 0.387))


def test_a_prop_pairs_link_turns_with_an_under() -> None:
    found = only(
        prop("player_pass_yds", "Pat Passer", "Under"),
        prop("player_reception_yds", "Hal Hands"),
    )

    assert found.probability == pytest.approx(latent_joint(0.5, 0.5, -0.387))
    assert found.likely_price == found.separate_price


def test_a_prop_pair_measured_as_unlinked_is_priced_apart() -> None:
    found = only(
        prop("player_pass_attempts", "Pat Passer"), prop("player_reception_yds", "Cal Catcher")
    )

    assert found.probability == pytest.approx(0.25)


def test_a_prop_pair_with_an_alternate_line_takes_its_markets_link() -> None:
    found = only(
        prop("player_pass_yds_alternate", "Pat Passer"),
        prop("player_pass_yds", "Quinn Scrambler"),
    )

    assert found.probability == pytest.approx(latent_joint(0.5, 0.5, 0.093))


@pytest.mark.parametrize(
    ("first", "second"),
    [
        # Two lines of one player's market.
        (("player_pass_yds", "Pat Passer"), ("player_pass_yds_alternate", "Pat Passer")),
        # One player's pair with too few games to measure.
        (("player_rush_yds", "Rex Runner"), ("player_reception_yds", "Rex Runner")),
        # A player who cannot be placed.
        (("player_pass_yds", "Pat Passer"), ("player_reception_yds", "Someone Else")),
    ],
)
def test_a_prop_pair_that_was_not_measured_is_not_paired(
    first: tuple[str, str], second: tuple[str, str]
) -> None:
    assert candidates(boost(), [prop(*first), prop(*second)], PLAYERS) == ()


def test_a_prop_pair_and_a_prop_with_the_total_are_weighed_together() -> None:
    legs = [
        game_total(),
        prop("player_pass_yds", "Pat Passer"),
        prop("player_pass_tds", "Pat Passer"),
    ]

    found = only(*legs)

    # The more a pair is linked, the shorter the book would price it, and with the boost
    # the less it is worth: the same player's two passing props are linked the most, and
    # passing yards with the total the least.
    assert [leg.market for leg in found.legs] == ["totals", "player_pass_yds"]


def test_a_quarterbacks_rushing_takes_the_links_measured_for_quarterbacks() -> None:
    total = only(game_total(), prop("player_rush_yds", "Quinn Scrambler"))
    winning = only(
        leg("h2h", Outcome("Away Team", 1.91)), prop("player_rush_attempts", "Quinn Scrambler")
    )

    assert total.probability == pytest.approx(latent_joint(0.5, 0.5, 0.066))
    assert winning.probability == pytest.approx(latent_joint(0.5, 0.5, 0.259))


def test_a_quarterbacks_touchdown_is_not_a_receivers() -> None:
    passer = only(game_total(), prop("player_anytime_td", "Pat Passer", "Yes", 0.2))
    receiver = only(game_total(), prop("player_anytime_td", "Hal Hands", "Yes", 0.2))

    assert passer.probability == pytest.approx(latent_joint(0.5, 0.2, 0.207))
    assert receiver.probability == pytest.approx(latent_joint(0.5, 0.2, 0.253))


def test_a_quarterbacks_rushing_and_passing_take_the_same_players_link() -> None:
    found = only(
        prop("player_pass_tds", "Pat Passer"), prop("player_anytime_td", "Pat Passer", "Yes", 0.2)
    )

    assert found.probability == pytest.approx(latent_joint(0.5, 0.2, -0.150))


def test_the_link_key_sets_a_quarterbacks_rushing_apart() -> None:
    assert link_key("player_rush_yds_alternate", "QB") == "qb:player_rush_yds"
    assert link_key("player_rush_yds", "RB") == "player_rush_yds"
    assert link_key("player_pass_yds", "QB") == "player_pass_yds"


def three_legs(**settings: object) -> ParlayBoost:
    return boost(**({"legs": 3} | settings))


def test_a_side_a_total_and_a_prop_make_three_legs() -> None:
    legs = [
        game_total("Over", 0.5),
        team_spread("Home Team", 0.5),
        prop("player_rush_yds", "Rex Runner", chance=0.4),
    ]

    found = candidates(three_legs(), legs, PLAYERS)[0]

    assert [leg.market for leg in found.legs] == ["spreads", "totals", "player_rush_yds"]
    # The home team giving points is the favourite, so its margin goes with the over by
    # the side's link with the total, and the runner's yards with both by theirs.
    side_total = SIDE_TOTAL_LINKS[NFL][0].link
    links = [[1.0, side_total, 0.323], [side_total, 1.0, 0.060], [0.323, 0.060, 1.0]]
    assert found.probability == pytest.approx(below_all([0.5, 0.5, 0.4], links))
    assert found.probability > 0.5 * 0.5 * 0.4
    assert found.likely_price < found.separate_price


def test_three_props_take_every_pairs_link_at_once() -> None:
    legs = [
        prop("player_pass_yds", "Pat Passer"),
        prop("player_reception_yds", "Hal Hands", chance=0.4),
        prop("player_reception_yds", "Cal Catcher", "Under", 0.6),
    ]

    found = candidates(three_legs(), legs, PLAYERS)

    assert len(found) == 1
    parlay = found[0]
    assert len(parlay.legs) == 3
    # Teammates go together, and an opponent's under goes against both overs.
    links = [[1.0, 0.387, -0.042], [0.387, 1.0, -0.030], [-0.042, -0.030, 1.0]]
    assert parlay.probability == pytest.approx(below_all([0.5, 0.4, 0.6], links))


def five_legs() -> list[Leg]:
    return [
        game_total(),
        team_spread("Home Team"),
        prop("player_pass_yds", "Pat Passer"),
        prop("player_reception_yds", "Hal Hands"),
        prop("player_rush_yds", "Rex Runner"),
    ]


def test_a_boost_for_four_legs_or_more_gets_four_and_five_legs_with_props() -> None:
    found = candidates(boost(legs=None, min_legs=4), five_legs(), PLAYERS)

    assert [len(parlay.legs) for parlay in found] == [4, 5]
    assert all(parlay.has_prop and parlay.probability > 0.0 for parlay in found)


def test_a_boost_for_four_legs_gets_none_from_sides_and_totals_alone() -> None:
    legs = [game_total(), team_spread("Home Team"), leg("h2h", Outcome("Home Team", 1.5), 0.6)]

    assert candidates(boost(legs=None, min_legs=4), legs, PLAYERS) == ()


def test_five_legs_are_ranked_roughly_and_shown_in_full(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[tuple[int, bool, float]] = []

    def watched(chances: Sequence[float], links: Matrix, *, rough: bool = False) -> float:
        found = below_all(chances, links, rough=rough)
        calls.append((len(chances), rough, found))
        return found

    monkeypatch.setattr(same_game.copula, "below_all", watched)

    found = candidates(boost(legs=5), five_legs(), PLAYERS)

    assert len(found) == 1
    parlay = found[0]
    assert len(parlay.legs) == 5
    assert (5, True) in {(size, rough) for size, rough, _ in calls}
    assert not any(rough for size, rough, _ in calls if size < 5)
    full = [found for size, rough, found in calls if size == 5 and not rough]
    assert parlay.probability in full


def test_five_legs_are_chosen_within_the_promotions_limits(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    legs = [
        game_total(),
        team_spread("Home Team"),
        prop("player_pass_yds", "Pat Passer"),
        prop("player_reception_yds", "Hal Hands", chance=0.45),
        prop("player_rush_yds", "Rex Runner", chance=0.55),
        prop("player_reception_yds", "Cal Catcher", "Under", 0.6),
    ]
    monkeypatch.setattr(same_game, "FINALISTS", 1)
    unlimited = candidates(boost(legs=5), legs, PLAYERS)

    # The best would be priced under +1950, so the one the search keeps is the best that
    # is not, and not none at all.
    limited = candidates(boost(legs=5, min_odds=1950), legs, PLAYERS)

    assert (len(unlimited), len(limited)) == (1, 1)
    assert unlimited[0].likely_price < 20.5 <= limited[0].likely_price
    assert len(limited[0].legs) == 5


def test_no_more_than_five_legs_are_put_together() -> None:
    legs = [*five_legs(), prop("player_reception_yds", "Cal Catcher")]

    assert candidates(boost(legs=6), legs, PLAYERS) == ()


def home_moneyline(chance: float = 0.6) -> Leg:
    return leg("h2h", Outcome("Home Team", 1.5), chance)


def test_one_teams_moneyline_and_spread_beside_a_prop_count_as_the_less_likely_leg() -> None:
    legs = [
        home_moneyline(0.6),
        team_spread("Home Team", 0.5),
        prop("player_rush_yds", "Rex Runner"),
    ]

    found = candidates(three_legs(), legs, PLAYERS)

    assert len(found) == 1
    assert [leg.market for leg in found[0].legs] == ["h2h", "spreads", "player_rush_yds"]
    # Covering the points means winning, so the parlay wins as the spread with the prop does.
    covering = PROP_LINKS["player_rush_yds"]["spreads"]
    assert found[0].probability == pytest.approx(latent_joint(0.5, 0.5, covering))


def test_an_underdogs_moneyline_and_spread_beside_a_prop_count_as_its_moneyline() -> None:
    legs = [
        leg("h2h", Outcome("Away Team", 2.6), 0.4),
        leg("spreads", Outcome("Away Team", 1.91, 3.5), 0.5),
        prop("player_reception_yds", "Cal Catcher"),
    ]

    found = candidates(three_legs(), legs, PLAYERS)

    assert len(found) == 1
    winning = PROP_LINKS["player_reception_yds"]["h2h"]
    assert found[0].probability == pytest.approx(latent_joint(0.4, 0.5, winning))


def test_a_narrow_win_beside_props_is_unlinked_from_them() -> None:
    narrow = [home_moneyline(0.6), leg("spreads", Outcome("Away Team", 1.91, 3.5), 0.55)]
    rushing = prop("player_rush_yds", "Rex Runner", chance=0.4)

    found = candidates(three_legs(), [*narrow, rushing], PLAYERS)
    longer = candidates(boost(legs=4), [*narrow, rushing, game_total("Over", 0.5)], PLAYERS)

    # The favourite wins by less than the points at the two chances added less 1.
    assert len(found) == 1
    assert found[0].probability == pytest.approx(0.15 * 0.4)
    assert found[0].linked
    assert len(longer) == 1
    with_total = latent_joint(0.5, 0.4, PROP_LINKS["player_rush_yds"]["totals"])
    assert longer[0].probability == pytest.approx(0.15 * with_total)


def test_an_underdogs_moneyline_with_the_favourites_spread_is_never_listed() -> None:
    legs = [
        leg("h2h", Outcome("Away Team", 2.6), 0.4),
        team_spread("Home Team", 0.5),
        prop("player_rush_yds", "Rex Runner"),
    ]

    assert candidates(three_legs(), legs, PLAYERS) == ()


def test_a_moneyline_with_a_whole_number_spread_is_not_put_beside_a_prop() -> None:
    legs = [
        home_moneyline(0.6),
        leg("spreads", Outcome("Home Team", 1.91, -3.0), 0.5),
        prop("player_rush_yds", "Rex Runner"),
    ]

    assert candidates(three_legs(), legs, PLAYERS) == ()


def test_a_whole_number_spread_does_not_take_the_searchs_place(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    legs = [
        leg("h2h", Outcome("Away Team", 3.2), 0.3),
        # Priced far past its chance, so with the moneyline it would rank first, and push.
        leg("spreads", Outcome("Away Team", 2.4, 3.0), 0.55),
        game_total(),
        prop("player_reception_yds", "Cal Catcher"),
        prop("player_rush_yds", "Rex Runner"),
        prop("player_reception_yds", "Hal Hands"),
    ]
    monkeypatch.setattr(same_game, "BEAM", 1)

    found = candidates(boost(legs=4), legs, PLAYERS)

    assert len(found) == 1
    assert len(found[0].legs) == 4


def test_two_spreads_are_not_put_beside_a_prop() -> None:
    legs = [
        team_spread("Home Team", 0.5),
        leg("spreads", Outcome("Away Team", 1.91, 3.5), 0.5),
        prop("player_rush_yds", "Rex Runner"),
    ]

    assert candidates(three_legs(), legs, PLAYERS) == ()


def test_the_report_says_how_a_moneyline_and_a_spread_go_beside_a_prop() -> None:
    rushing = "player_rush_yds"
    game = event(
        *(
            book(
                key,
                moneyline(-200, 170),
                spread(-110, -110),
                points("Rex Runner", 60.5, -110, -110, rushing),
            )
            for key in ("fanduel", "draftkings")
        )
    )
    entry = three_legs(markets=["h2h", "spreads", rushing])
    report = PromoReport(NOW, recommend([entry], {NFL: [game]}, NOW, players=PLAYERS))

    text = render_text(report)

    assert " + Rex Runner rushing yards: " in text
    assert "Beside a player prop, one team's moneyline and spread count as" in text


def test_links_that_cannot_hold_together_are_not_put_in_one_parlay(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    links = dict(PROP_PAIR_LINKS)
    links[("player_pass_attempts", "player_pass_completions", SAME_PLAYER)] = 0.9
    links[("player_pass_completions", "player_pass_yds", SAME_PLAYER)] = 0.9
    links[("player_pass_attempts", "player_pass_yds", SAME_PLAYER)] = -0.9
    monkeypatch.setattr(same_game, "PROP_PAIR_LINKS", links)
    legs = [
        prop("player_pass_attempts", "Pat Passer"),
        prop("player_pass_completions", "Pat Passer"),
        prop("player_pass_yds", "Pat Passer"),
    ]

    assert candidates(three_legs(), legs, PLAYERS) == ()
    assert len(candidates(boost(), legs, PLAYERS)) == 1


def test_the_report_names_every_leg_of_a_longer_prop_parlay() -> None:
    entry = three_legs(markets=["spreads", "totals", "player_pass_yds"])
    report = PromoReport(NOW, recommend([entry], {NFL: [prop_game()]}, NOW, players=PLAYERS))

    text = render_text(report)

    assert " + Over 44.5 + Pat Passer passing yards: " in text
    assert "every pair of its legs" in text
    assert "chance of the sides and the chance of the total multiply" not in text
