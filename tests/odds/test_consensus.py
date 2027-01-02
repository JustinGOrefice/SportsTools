import math
from dataclasses import replace
from datetime import UTC, datetime

import pytest

from sportstools.odds.consensus import (
    CONSENSUS_BOOKS,
    MAX_ESTIMATE_GAP,
    BookChance,
    FairChance,
    OneSidedEstimate,
    Selection,
    alternate_line,
    alternates,
    at_two_prices,
    book_chance,
    fair_chances,
    family,
    family_chances,
    futures_field,
    has_draw,
    line,
    one_sided_chance,
    one_sided_estimate,
    opposite,
    own_spread,
    selection,
)
from sportstools.odds.maths import fair_probabilities
from sportstools.odds.models import OWNER_BOOKS, BookOdds, Event, Market, Outcome
from sportstools.odds.the_odds_api import BOOKS_PER_REGION, credit_cost

NOW = datetime(2026, 12, 10, 21, 0, tzinfo=UTC)

HOME = Outcome("Home Team", 1.5)
AWAY = Outcome("Away Team", 2.7)
MONEYLINE = Market("h2h", NOW, (HOME, AWAY))


def market(key: str, *outcomes: Outcome) -> Market:
    return Market(key, NOW, outcomes)


def event(*books: BookOdds) -> Event:
    return Event("game-1", "americanfootball_nfl", NOW, "Home Team", "Away Team", NOW, books)


def test_the_consensus_books_cost_the_same_as_one_region() -> None:
    assert set(OWNER_BOOKS) <= set(CONSENSUS_BOOKS)
    assert len(set(CONSENSUS_BOOKS)) == len(CONSENSUS_BOOKS) == BOOKS_PER_REGION
    assert credit_cost(["h2h"], CONSENSUS_BOOKS) == 1


def test_a_moneyline_is_one_line() -> None:
    assert line(MONEYLINE, HOME) == (HOME, AWAY)
    assert line(MONEYLINE, AWAY) == (HOME, AWAY)
    assert opposite(MONEYLINE, HOME) == [AWAY]
    assert opposite(MONEYLINE, AWAY) == [HOME]


def test_a_spread_pairs_opposite_handicaps() -> None:
    favourite = Outcome("Home Team", 1.91, -6.5)
    underdog = Outcome("Away Team", 1.91, 6.5)
    # An alternate line has the same teams the other way round.
    other_favourite = Outcome("Away Team", 3.4, -6.5)
    other_underdog = Outcome("Home Team", 1.3, 6.5)
    spreads = market("spreads", favourite, underdog, other_favourite, other_underdog)

    assert line(spreads, favourite) == (favourite, underdog)
    assert opposite(spreads, underdog) == [favourite]
    assert opposite(spreads, other_favourite) == [other_underdog]


def test_a_total_pairs_the_same_threshold() -> None:
    over = Outcome("Over", 1.9, 44.5)
    under = Outcome("Under", 1.92, 44.5)
    higher = Outcome("Over", 2.4, 47.5)
    totals = market("totals", over, under, higher)

    assert line(totals, over) == (over, under)
    assert opposite(totals, under) == [over]
    # The book shows only one side at the higher threshold.
    assert line(totals, higher) is None
    assert opposite(totals, higher) == []


def test_player_props_are_paired_within_a_player() -> None:
    one_over = Outcome("Over", 1.87, 251.5, "Quinn Backer")
    one_under = Outcome("Under", 1.95, 251.5, "Quinn Backer")
    two_over = Outcome("Over", 1.8, 251.5, "Tad Ender")
    props = market("player_pass_yds", one_over, one_under, two_over)

    assert line(props, one_under) == (one_over, one_under)
    assert line(props, two_over) is None


def test_a_line_with_a_repeated_side_is_not_used() -> None:
    twice = market("h2h", HOME, AWAY, Outcome("Home Team", 1.6))

    assert line(twice, AWAY) is None


@pytest.mark.parametrize(
    "sides",
    [
        (Outcome("Over", 1.8, 44.5), Outcome("Over", 2.1, 44.5), Outcome("Under", 1.9, 44.5)),
        (
            Outcome("Under", 1.9, 24.5, "Scorer"),
            Outcome("Over", 1.9, 24.5, "Scorer"),
            Outcome("Under", 2.1, 24.5, "Scorer"),
        ),
        (
            Outcome("Home Team", 1.8, -3.5),
            Outcome("Away Team", 1.9, 3.5),
            Outcome("Home Team", 2.1, -3.5),
        ),
        # A pick'em, where each team has the same number.
        (
            Outcome("Home Team", 1.9, 0.0),
            Outcome("Away Team", 1.8, -0.0),
            Outcome("Away Team", 2.1, 0.0),
        ),
    ],
)
def test_a_line_with_a_side_at_two_prices_is_read_for_neither_side(
    sides: tuple[Outcome, ...],
) -> None:
    beside = (Outcome("Over", 1.9, 45.5), Outcome("Under", 1.9, 45.5))
    shown = market("lines", *sides, *beside)

    assert [line(shown, side) for side in sides] == [None] * 3
    assert line(shown, beside[0]) == beside
    # The side that is there once is still what the other two are hedged with.
    (once,) = (side for side in sides if [other.name for other in sides].count(side.name) == 1)
    twice = [side for side in sides if side != once]
    assert [opposite(shown, side) for side in sides] == [
        twice if side == once else [once] for side in sides
    ]


@pytest.mark.parametrize(
    ("twice", "once"),
    [
        (
            (Outcome("Over", 1.8, 44.5), Outcome("Over", 2.1, 44.5)),
            (Outcome("Under", 1.9, 44.5), Outcome("Over", 2.0, 45.5)),
        ),
        (
            (Outcome("Home Team", 1.9, 0.0), Outcome("Home Team", 1.8, -0.0)),
            (Outcome("Away Team", 1.9, 0.0), Outcome("Home Team", 2.0, 1.5)),
        ),
        ((Outcome("Home Team", 1.6), Outcome("Home Team", 1.5)), (AWAY, Outcome("Draw", 3.5))),
        (
            (Outcome("Yes", 2.1, None, "Scorer"), Outcome("Yes", 2.5, None, "Scorer")),
            (Outcome("Yes", 2.5, None, "Backup"), Outcome("No", 1.6, None, "Scorer")),
        ),
        # Two players the book gives no name for cannot be told apart.
        ((Outcome("Over", 1.8, 24.5), Outcome("Over", 1.9, 24.5)), ()),
    ],
)
def test_a_side_at_two_prices_has_no_price_to_bet_at(
    twice: tuple[Outcome, ...], once: tuple[Outcome, ...]
) -> None:
    shown = market("lines", *twice, *once)
    same = market("lines", twice[0], *once, replace(twice[0]))

    assert [at_two_prices(shown, side) for side in shown.outcomes] == [True] * 2 + [False] * len(
        once
    )
    assert not any(at_two_prices(same, side) for side in same.outcomes)


def test_a_pick_em_pairs_the_two_teams_at_no_points() -> None:
    sides = (Outcome("Home Team", 1.8, 0.0), Outcome("Away Team", 2.0, 0.0))

    assert line(market("spreads", *sides), sides[1]) == sides


def test_a_three_way_line_has_no_single_opposite() -> None:
    draw = Outcome("Draw", 3.5)
    three_way = market("h2h", HOME, AWAY, draw)

    assert line(three_way, draw) == (HOME, AWAY, draw)
    assert opposite(three_way, draw) == []
    assert opposite(market("h2h", HOME, AWAY, Outcome("Neither", 3.5)), HOME) == []


def test_selection_names_an_outcome_the_same_way_at_every_book() -> None:
    over = Outcome("Over", 1.87, 251.5, "Quinn Backer")
    props = market("player_pass_yds", over)

    assert selection(event(), props, over) == Selection(
        "game-1", "player_pass_yds", "Over", 251.5, "Quinn Backer"
    )


def test_one_book_gives_its_own_fair_chances() -> None:
    game = event(BookOdds("fanduel", "FanDuel", (MONEYLINE,)))

    chances = fair_chances([game])

    home, away = fair_probabilities([1.5, 2.7], "power")
    assert chances == {
        Selection("game-1", "h2h", "Home Team"): FairChance(home, 1),
        Selection("game-1", "h2h", "Away Team"): FairChance(away, 1),
    }


def test_the_method_can_be_chosen() -> None:
    game = event(BookOdds("fanduel", "FanDuel", (MONEYLINE,)))

    chances = fair_chances([game], "multiplicative")

    home, _ = fair_probabilities([1.5, 2.7], "multiplicative")
    assert chances[Selection("game-1", "h2h", "Home Team")].probability == home


def test_the_consensus_is_the_average_across_books() -> None:
    other = market("h2h", Outcome("Home Team", 1.6), Outcome("Away Team", 2.5))
    game = event(
        BookOdds("fanduel", "FanDuel", (MONEYLINE,)), BookOdds("pinnacle", "Pinnacle", (other,))
    )

    chance = fair_chances([game])[Selection("game-1", "h2h", "Away Team")]

    first = fair_probabilities([1.5, 2.7], "power")[1]
    second = fair_probabilities([1.6, 2.5], "power")[1]
    assert chance.books == 2
    assert chance.probability == pytest.approx((first + second) / 2)


def test_books_on_different_lines_are_not_averaged_together() -> None:
    def spreads(point: float) -> Market:
        return market(
            "spreads", Outcome("Home Team", 1.91, point), Outcome("Away Team", 1.91, -point)
        )

    game = event(
        BookOdds("fanduel", "FanDuel", (spreads(-6.5),)),
        BookOdds("draftkings", "DraftKings", (spreads(-7.0),)),
    )

    chances = fair_chances([game])

    assert chances[Selection("game-1", "spreads", "Home Team", -6.5)] == FairChance(0.5, 1)
    assert chances[Selection("game-1", "spreads", "Home Team", -7.0)] == FairChance(0.5, 1)


DRAW = Outcome("Draw", 17.0)
WITH_DRAW = market("h2h", Outcome("Home Team", 1.59), Outcome("Away Team", 2.6), DRAW)


def test_a_moneyline_with_a_draw_is_not_averaged_with_one_without() -> None:
    game = event(
        BookOdds("fanduel", "FanDuel", (MONEYLINE,)),
        BookOdds("draftkings", "DraftKings", (WITH_DRAW,)),
        BookOdds("pinnacle", "Pinnacle", (MONEYLINE,)),
    )

    chances = fair_chances([game])

    two_way = fair_probabilities([1.5, 2.7], "power")
    three_way = fair_probabilities([1.59, 2.6, 17.0], "power")
    assert chances == {
        Selection("game-1", "h2h", "Home Team"): FairChance(two_way[0], 2),
        Selection("game-1", "h2h", "Away Team"): FairChance(two_way[1], 2),
        Selection("game-1", "h2h", "Home Team", draw=True): FairChance(three_way[0], 1),
        Selection("game-1", "h2h", "Away Team", draw=True): FairChance(three_way[1], 1),
        Selection("game-1", "h2h", "Draw", draw=True): FairChance(three_way[2], 1),
    }
    # Each of the two adds up to 1, where the three averaged together came to more.
    assert family_chances([game], ["h2h"]) == chances


@pytest.mark.parametrize("team", WITH_DRAW.outcomes[:2])
def test_one_team_and_the_draw_are_not_a_line_in_full(team: Outcome) -> None:
    part = market("h2h", team, DRAW)
    game = event(
        BookOdds("fanduel", "FanDuel", (WITH_DRAW,)),
        BookOdds("draftkings", "DraftKings", (part,)),
    )

    # Nobody knows its margin without the other team, and the draw is not the bet that hedges one.
    assert line(part, team) is None
    assert opposite(part, team) == []
    assert fair_chances([game]) == fair_chances([event(game.books[0])])


@pytest.mark.parametrize(
    ("others", "draw"),
    [
        ((MONEYLINE, MONEYLINE), False),
        ((WITH_DRAW, WITH_DRAW), True),
        ((MONEYLINE, WITH_DRAW), None),
        # No book shows the line in full, so there is no chance to look for.
        ((market("h2h", AWAY),), False),
    ],
)
def test_a_moneyline_with_one_side_is_taken_as_the_books_that_show_it_in_full(
    others: tuple[Market, ...], draw: bool | None
) -> None:
    alone = market("h2h", Outcome("Home Team", 1.55))
    books = [BookOdds(str(index), "", (each,)) for index, each in enumerate((alone, *others))]
    game = event(*books)

    assert has_draw(game, alone, alone.outcomes[0]) is draw
    found = fair_chances([game]).get(selection(game, alone, alone.outcomes[0]))
    full = [each for each in others if len(each.outcomes) > 1]
    if draw is None or not full:
        assert found is None
    else:
        assert found is not None
        assert found.books == len(full)


@pytest.mark.parametrize("sides", [(HOME, DRAW), (DRAW,), (HOME, AWAY, Outcome("Tie", 17.0))])
def test_a_draw_or_any_third_side_makes_a_line_one_with_a_draw(sides: tuple[Outcome, ...]) -> None:
    assert has_draw(event(), market("h2h", *sides), sides[0]) is True


@pytest.mark.parametrize(
    ("key", "outcome"),
    [
        ("spreads", Outcome("Home Team", 1.91, -3.5)),
        ("player_points", Outcome("Over", 1.91, 20.5, "Quinn Backer")),
        ("player_anytime_td", Outcome("Yes", 1.91, None, "Quinn Backer")),
        ("outrights", Outcome("Home Team", 1.91)),
    ],
)
def test_only_a_line_with_no_number_and_no_player_can_have_a_draw(
    key: str, outcome: Outcome
) -> None:
    others = tuple(Outcome(name, 3.0, outcome.point, outcome.description) for name in "ABC")
    crowded = market(key, outcome, *others)

    assert has_draw(event(), crowded, outcome) is False


def test_a_line_a_book_shows_in_part_has_no_fair_chance() -> None:
    half = market("totals", Outcome("Over", 1.9, 44.5))

    assert fair_chances([event(BookOdds("fanduel", "FanDuel", (half,)))]) == {}


def over(player: str, point: float, price: float) -> Outcome:
    return Outcome("Over", price, point, player)


def under(player: str, point: float, price: float) -> Outcome:
    return Outcome("Under", price, point, player)


def test_a_book_with_a_side_at_two_prices_counts_for_neither_side() -> None:
    clear = market("player_points", over("Scorer", 24.5, 1.9), under("Scorer", 24.5, 1.9))
    two_overs = market(
        "player_points",
        over("Scorer", 24.5, 1.8),
        over("Scorer", 24.5, 2.1),
        under("Scorer", 24.5, 1.9),
    )
    # A line in full near it, which an estimate could take its margin from.
    near = market("player_points_alternate", over("Scorer", 25.5, 2.0), under("Scorer", 25.5, 1.8))
    fanduel = BookOdds("fanduel", "FanDuel", (clear,))
    draftkings = BookOdds("draftkings", "DraftKings", (two_overs, near))
    game = event(fanduel, draftkings)

    for chances in (fair_chances([game]), family_chances([game], ["player_points"])):
        for side in ("Over", "Under"):
            at_line = Selection("game-1", "player_points", side, 24.5, "Scorer")
            assert chances[at_line] == FairChance(pytest.approx(0.5), 1)
    for outcome in two_overs.outcomes:
        assert book_chance(draftkings, two_overs, outcome) is None


def test_no_estimate_is_taken_from_a_line_with_a_side_at_two_prices() -> None:
    nearest = (over("Scorer", 25.5, 1.8), over("Scorer", 25.5, 2.1), under("Scorer", 25.5, 1.9))
    further = (over("Scorer", 27.5, 2.0), under("Scorer", 27.5, 1.8))
    alone = over("Scorer", 24.5, 1.7)
    shown = market("player_points", alone, *nearest, *further)
    without = market("player_points", alone, *further)

    assert book_chance(BookOdds("fanduel", "FanDuel", (shown,)), shown, alone) == book_chance(
        BookOdds("fanduel", "FanDuel", (without,)), without, alone
    )


def test_a_line_a_book_has_twice_at_the_same_prices_counts_by_an_estimate() -> None:
    sides = (over("Scorer", 24.5, 1.9), under("Scorer", 24.5, 1.9))
    main = market("player_points", over("Scorer", 25.5, 2.0), under("Scorer", 25.5, 1.8))
    twice = market("player_points_alternate", *sides, *sides)
    fanduel = BookOdds("fanduel", "FanDuel", (main, twice))

    assert line(twice, sides[0]) is None
    found = book_chance(fanduel, twice, sides[0])
    assert found is not None
    assert found.estimated
    at_line = Selection("game-1", "player_points", "Over", 24.5, "Scorer")
    chances = family_chances([event(fanduel)], ["player_points"])
    assert chances[at_line] == FairChance(pytest.approx(found.probability), 1, 1)


def test_an_alternate_market_belongs_to_the_market_it_is_named_after() -> None:
    assert family("player_points_alternate") == "player_points"
    assert family("player_points") == "player_points"
    assert family("h2h") == "h2h"
    # A game's own alternate lines are named with the word in front.
    assert family("alternate_spreads") == "spreads"
    assert family("alternate_totals") == "totals"
    assert family("alternate_team_totals") == "alternate_team_totals"


def test_only_a_game_s_alternate_spreads_and_totals_are_its_alternate_lines() -> None:
    assert alternate_line("alternate_spreads")
    assert alternate_line("alternate_totals")
    assert not alternate_line("totals")
    assert not alternate_line("player_points_alternate")


def total_line(key: str, point: float, over_price: float, under_price: float | None) -> Market:
    sides = [Outcome("Over", over_price, point)]
    if under_price is not None:
        sides.append(Outcome("Under", under_price, point))
    return market(key, *sides)


def test_an_alternate_total_is_one_line_with_the_main_total_at_the_same_number() -> None:
    # FanDuel's main total is 44.5 and DraftKings's is 47.5, which FanDuel has among its
    # alternates. Pinnacle shows 47.5 in both of its markets, at the same prices.
    fanduel = BookOdds(
        "fanduel",
        "FanDuel",
        (
            total_line("totals", 44.5, 1.91, 1.91),
            total_line("alternate_totals", 47.5, 2.3, 1.6),
        ),
    )
    draftkings = BookOdds("draftkings", "DraftKings", (total_line("totals", 47.5, 2.2, 1.68),))
    pinnacle = BookOdds(
        "pinnacle",
        "Pinnacle",
        (total_line("totals", 47.5, 2.25, 1.7), total_line("alternate_totals", 47.5, 2.25, 1.7)),
    )

    # Naming the alternate market alone is enough: the main one is in its family.
    chances = family_chances([event(fanduel, draftkings, pinnacle)], ["alternate_totals"])

    over_47 = Selection("game-1", "totals", "Over", 47.5)
    each = [
        fair_probabilities(prices, "power")[0] for prices in ([2.3, 1.6], [2.2, 1.68], [2.25, 1.7])
    ]
    # Every book counts once, whichever of its markets shows the line.
    assert chances[over_47] == FairChance(pytest.approx(sum(each) / 3), 3, 0)
    main = Selection("game-1", "totals", "Over", 44.5)
    assert chances[main] == FairChance(fair_probabilities([1.91, 1.91], "power")[0], 1, 0)
    assert all(key.market == "totals" for key in chances)


def test_an_alternate_spread_pairs_each_team_with_the_other_at_the_opposite_number() -> None:
    home = Outcome("Home Team", 2.5, -7.5)
    away = Outcome("Away Team", 1.55, 7.5)
    lone = Outcome("Home Team", 4.0, -13.5)
    alternates = market("alternate_spreads", Outcome("Away Team", 1.25, 3.5), home, away, lone)
    main = market("spreads", Outcome("Home Team", 1.91, -3.5), Outcome("Away Team", 1.91, 3.5))
    book = BookOdds("fanduel", "FanDuel", (main, alternates))

    assert line(alternates, home) == (home, away)
    assert opposite(alternates, away) == [home]
    # The away team at +3.5 has no home team at -3.5 in this market, so no line in full.
    assert line(alternates, alternates.outcomes[0]) is None
    # A team's line with one side takes the margin of the same team's nearest full line.
    estimate = one_sided_estimate(book, alternates, lone)
    assert estimate is not None
    assert estimate.gap == pytest.approx((1 / 2.5 - 1 / 4.0) * 100)
    assert family_chances([event(book)], ["alternate_spreads"])[
        Selection("game-1", "spreads", "Home Team", -13.5)
    ] == FairChance(pytest.approx(estimate.probability), 1, 1)


def test_a_line_with_one_side_takes_the_margin_of_the_book_s_nearest_full_line() -> None:
    alone = over("Scorer", 24.5, 1.65)
    main = market("player_points", over("Scorer", 25.5, 1.8), under("Scorer", 25.5, 1.95))
    far = market("player_points", over("Scorer", 31.5, 3.0), under("Scorer", 31.5, 1.3))
    alternates = market("player_points_alternate", alone, over("Scorer", 28.5, 2.4))
    book = BookOdds("fanduel", "FanDuel", (far, alternates, main))

    power = one_sided_chance(book, alternates, alone, "power")
    share = one_sided_chance(book, alternates, alone, "multiplicative")

    # The line at 25.5 is the nearest in full, and its over holds 1/1.8 where 0.5200 is fair.
    fair_power = fair_probabilities([1.8, 1.95], "power")[0]
    fair_share = fair_probabilities([1.8, 1.95], "multiplicative")[0]
    assert power == pytest.approx((1 / 1.65) ** (math.log(fair_power) / math.log(1 / 1.8)))
    assert share == pytest.approx((1 / 1.65) * fair_share / (1 / 1.8))
    # Either way the margin comes out of it, and it stays likelier than the line above it.
    assert power is not None
    assert share is not None
    assert fair_power < power < 1 / 1.65
    assert fair_share < share < 1 / 1.65


def test_a_line_with_one_side_has_no_estimate_without_a_full_line_for_the_same_bet() -> None:
    alone = over("Scorer", 24.5, 1.65)
    alternates = market("player_points_alternate", alone)
    another_player = market("player_points", over("Other", 25.5, 1.8), under("Other", 25.5, 1.95))
    another_market = market("player_rebounds", over("Scorer", 8.5, 1.8), under("Scorer", 8.5, 1.95))
    only_the_under = market("player_points", under("Scorer", 25.5, 1.95))

    for other in (another_player, another_market, only_the_under):
        book = BookOdds("fanduel", "FanDuel", (alternates, other))
        assert one_sided_chance(book, alternates, alone) is None
    # A bet with no line, such as a moneyline, has no nearest line to borrow from.
    moneyline = market("h2h", HOME)
    assert one_sided_chance(BookOdds("fanduel", "FanDuel", (moneyline,)), moneyline, HOME) is None


def test_a_book_s_chance_is_its_full_line_s_or_else_an_estimate() -> None:
    full = over("Scorer", 25.5, 1.8)
    alone = over("Scorer", 24.5, 1.65)
    main = market("player_points", full, under("Scorer", 25.5, 1.95))
    alternates = market("player_points_alternate", alone)
    book = BookOdds("fanduel", "FanDuel", (main, alternates))

    assert book_chance(book, main, full) == BookChance(
        fair_probabilities([1.8, 1.95], "power")[0], estimated=False
    )
    estimate = book_chance(book, alternates, alone)
    assert estimate is not None
    assert estimate.estimated
    assert estimate.probability == pytest.approx(one_sided_chance(book, alternates, alone))
    lonely = BookOdds("fanduel", "FanDuel", (alternates,))
    assert book_chance(lonely, alternates, alone) is None


def test_an_estimate_says_how_far_its_price_is_from_the_line_its_margin_came_from() -> None:
    near = over("Scorer", 24.5, 1.65)
    far = over("Scorer", 30.5, 3.5)
    main = market("player_points", over("Scorer", 25.5, 1.8), under("Scorer", 25.5, 1.95))
    alternates = market("player_points_alternate", near, far)
    book = BookOdds("fanduel", "FanDuel", (main, alternates))

    close = one_sided_estimate(book, alternates, near)
    distant = one_sided_estimate(book, alternates, far)

    # 1/1.65 is 60.6% and 1/1.8 is 55.6%: 5.1 points apart. 1/3.5 is 28.6%: 27.0 apart.
    assert close == OneSidedEstimate(
        pytest.approx(one_sided_chance(book, alternates, near)),
        pytest.approx((1 / 1.65 - 1 / 1.8) * 100),
    )
    assert distant is not None
    assert distant.gap == pytest.approx((1 / 1.8 - 1 / 3.5) * 100)
    assert distant.gap > MAX_ESTIMATE_GAP
    # The far line is past the limit, so it gets no chance unless the limit is lifted.
    assert one_sided_chance(book, alternates, far) is None
    assert book_chance(book, alternates, far) is None
    assert one_sided_chance(book, alternates, far, max_gap=None) == distant.probability
    lifted = book_chance(book, alternates, far, max_gap=None)
    assert lifted == BookChance(distant.probability, estimated=True)
    # A limit is kept to exactly: a line right at it still gets its estimate.
    assert one_sided_chance(book, alternates, far, max_gap=distant.gap) == distant.probability
    assert one_sided_estimate(book, alternates, Outcome("Over", 2.0)) is None


def test_a_prop_s_fair_chance_counts_each_book_once_across_its_main_and_alternate_markets() -> None:
    main = market("player_points", over("Scorer", 25.5, 1.8), under("Scorer", 25.5, 1.95))
    # FanDuel shows the 25.5 line in full twice, in its main and its alternate market.
    doubled = market(
        "player_points_alternate", over("Scorer", 25.5, 1.8), under("Scorer", 25.5, 1.95)
    )
    # Two lines with one side, each estimated from the same full line.
    lone = market("player_points_alternate", over("Scorer", 24.5, 1.65), over("Scorer", 23.5, 1.55))
    fanduel = BookOdds("fanduel", "FanDuel", (main, doubled, lone))
    draftkings = BookOdds(
        "draftkings", "DraftKings", (market("player_points_alternate", over("Scorer", 24.5, 1.7)),)
    )
    unread = market("player_rebounds", over("Scorer", 8.5, 1.8), under("Scorer", 8.5, 1.95))
    betmgm = BookOdds("betmgm", "BetMGM", (unread,))

    chances = family_chances(
        [event(fanduel, draftkings, betmgm)], ["player_points", "player_points_alternate"]
    )

    full = Selection("game-1", "player_points", "Over", 25.5, "Scorer")
    alone = Selection("game-1", "player_points", "Over", 24.5, "Scorer")
    assert chances[full] == FairChance(fair_probabilities([1.8, 1.95], "power")[0], 1, 0)
    # DraftKings has no full line to take a margin from, so only FanDuel's estimate counts.
    estimate = one_sided_chance(fanduel, lone, lone.outcomes[0])
    assert chances[alone] == FairChance(pytest.approx(estimate), 1, 1)
    lower = Selection("game-1", "player_points", "Over", 23.5, "Scorer")
    assert chances[lower].probability == pytest.approx(
        one_sided_chance(fanduel, lone, lone.outcomes[1])
    )
    # Markets that weren't asked for are left out.
    assert all(key.market == "player_points" for key in chances)


def test_a_prop_s_fair_chance_takes_a_book_s_full_line_over_its_estimate() -> None:
    main = market("player_points", over("Scorer", 25.5, 1.8), under("Scorer", 25.5, 1.95))
    lone = market("player_points_alternate", over("Scorer", 24.5, 1.65))
    # Caesars shows 24.5 with one side in its alternate market and in full in its main one.
    caesars_alternate = market("player_points_alternate", over("Scorer", 24.5, 1.6))
    caesars_main = market("player_points", over("Scorer", 24.5, 1.75), under("Scorer", 24.5, 2.0))
    fanduel = BookOdds("fanduel", "FanDuel", (main, lone))
    caesars = BookOdds("williamhill_us", "Caesars", (caesars_alternate, caesars_main))

    chances = family_chances(
        [event(fanduel, caesars)], ["player_points", "player_points_alternate"]
    )

    alone = Selection("game-1", "player_points", "Over", 24.5, "Scorer")
    estimate = one_sided_chance(fanduel, lone, lone.outcomes[0])
    assert estimate is not None
    caesars_fair = fair_probabilities([1.75, 2.0], "power")[0]
    assert chances[alone] == FairChance(pytest.approx((estimate + caesars_fair) / 2), 2, 1)


def test_a_prop_too_far_from_any_full_line_has_no_fair_chance_unless_the_limit_is_lifted() -> None:
    main = market("player_points", over("Scorer", 25.5, 1.8), under("Scorer", 25.5, 1.95))
    far = market("player_points_alternate", over("Scorer", 30.5, 3.5))
    fanduel = BookOdds("fanduel", "FanDuel", (main, far))
    markets = ["player_points", "player_points_alternate"]
    distant = Selection("game-1", "player_points", "Over", 30.5, "Scorer")

    assert distant not in family_chances([event(fanduel)], markets)
    lifted = family_chances([event(fanduel)], markets, max_gap=None)
    assert lifted[distant].books == 1
    assert lifted[distant].estimated == 1
    # A one-sided bet with no line, such as a moneyline, gets nothing either.
    alone = market("h2h", HOME)
    assert family_chances([event(BookOdds("fanduel", "FanDuel", (alone,)))], ["h2h"]) == {}


def spreads(key: str, *lines: tuple[float, float, float | None], home: str = "Home Team") -> Market:
    """A market of spreads: for each line, the home team's points and the two sides' prices."""
    outcomes = []
    for point, first, second in lines:
        outcomes.append(Outcome(home, first, point))
        if second is not None:
            outcomes.append(Outcome("Away Team", second, -point))
    return market(key, *outcomes)


def own_of(*books: tuple[str, tuple[Market, ...]]) -> float | None:
    """A game's own spread, from each book's markets."""
    game = event(*(BookOdds(key, key.title(), markets) for key, markets in books))
    return own_spread(game, fair_chances([game]))


def test_a_game_s_own_spread_is_the_middle_one_of_the_books_main_spreads() -> None:
    main = {point: (spreads("spreads", (point, 1.91, 1.91)),) for point in (-3.0, -3.5, -7.0)}

    odd = own_of(("a", main[-3.0]), ("b", main[-7.0]), ("c", main[-3.5]))
    even = own_of(("a", main[-3.0]), ("b", main[-3.5]))
    one = own_of(("a", main[-7.0]))

    # One book far from the rest does not move it, and two books meet halfway.
    assert (odd, even, one) == (-3.5, -3.25, -7.0)


def test_a_book_s_main_spread_counts_once_and_from_either_side() -> None:
    twice = spreads("spreads", (-3.0, 1.91, 1.91), (-7.0, 2.9, 1.4))
    away_alone = market("spreads", Outcome("Away Team", 1.91, 6.0))

    found = own_of(("a", (twice,)), ("b", (away_alone,)), ("c", (away_alone,)))

    assert found == -6.0


def test_the_main_spread_is_the_game_s_own_whatever_the_alternates_say() -> None:
    main = spreads("spreads", (-6.0, 1.8, 2.02))
    alternates = spreads("alternate_spreads", (-7.0, 1.91, 1.91), (3.0, 1.2, 4.5))

    found = own_of(("a", (main, alternates)), ("b", (alternates,)))

    assert found == -6.0


def test_without_a_main_spread_the_game_s_own_is_the_alternate_nearest_to_even() -> None:
    first = spreads("alternate_spreads", (-3.0, 1.5, 2.6), (-6.5, 1.87, 1.95), (-10.0, 2.7, 1.45))
    # The second book leaves a line with one side, which says nothing of how even it is.
    second = spreads("alternate_spreads", (-6.5, 1.87, 1.95), (-7.0, 1.99, None))

    found = own_of(("a", (first,)), ("b", (second,)))

    assert found == -6.5


@pytest.mark.parametrize(
    ("chance", "found"),
    [(0.59, -6.5), (0.41, -6.5), (0.61, None), (0.39, None), (0.75, None)],
)
def test_an_alternate_spread_stands_in_only_within_ten_points_of_even(
    chance: float, found: float | None
) -> None:
    # Prices with no margin in them, so that the home team's fair chance is the one given.
    only = spreads("alternate_spreads", (-6.5, 1 / chance, 1 / (1 - chance)))

    own = own_of(("a", (only,)))

    assert own == found


@pytest.mark.parametrize(("smaller", "larger"), [(-6.0, -7.0), (6.0, 7.0)])
def test_of_two_alternate_spreads_as_even_as_each_other_the_smaller_is_the_game_s_own(
    smaller: float, larger: float
) -> None:
    # One book is even at one number and another book at the next.
    first, second = (
        (spreads("alternate_spreads", (point, 1.91, 1.91)),) for point in (smaller, larger)
    )

    # Whichever book comes first.
    found = [own_of(("a", first), ("b", second)), own_of(("a", second), ("b", first))]

    assert found == [smaller, smaller]


def test_a_game_with_no_spread_near_even_has_no_own_spread() -> None:
    far = spreads("alternate_spreads", (3.0, 1.2, 4.5), (7.0, 1.1, 7.0))
    one_sided = spreads("alternate_spreads", (-3.0, 1.91, None))
    no_teams = spreads("spreads", (-3.0, 1.91, 1.91), home="Somebody")

    found = [
        own_of(),
        own_of(("a", (MONEYLINE,))),
        own_of(("a", (far,))),
        own_of(("a", (one_sided,))),
        # The away team's side still places it.
        own_of(("a", (no_teams,))),
    ]

    assert found == [None, None, None, None, -3.0]


def futures(*books: tuple[str, tuple[tuple[str, float], ...]]) -> Event:
    """A made-up competition's futures: each book with its outcomes and decimal prices."""
    return Event(
        "futures-1",
        "americanfootball_nfl_super_bowl_winner",
        NOW,
        None,
        None,
        NOW,
        tuple(
            BookOdds(key, key, (market("outrights", *(Outcome(n, p) for n, p in prices)),))
            for key, prices in books
        ),
    )


FIELD = (("Alpha", 3.5), ("Bravo", 5.0), ("Charlie", 7.0), ("Delta", 13.0))


def test_a_futures_field_is_what_most_books_price() -> None:
    found = futures(
        ("fanduel", FIELD),
        ("draftkings", FIELD[:3]),
        ("pinnacle", (*FIELD, ("Echo", 51.0))),
    )

    # Delta is at two books of three, Echo at one.
    assert futures_field(found) == {"Alpha", "Bravo", "Charlie", "Delta"}


def test_a_futures_field_is_empty_without_a_futures_market() -> None:
    assert futures_field(event(BookOdds("fanduel", "FanDuel", (MONEYLINE,)))) == frozenset()


def test_a_book_that_leaves_part_of_the_field_out_is_not_counted() -> None:
    found = futures(
        ("fanduel", FIELD),
        ("draftkings", FIELD[:3]),
        ("pinnacle", (*FIELD, ("Echo", 51.0))),
    )

    chances = fair_chances([found])

    alpha = chances[Selection("futures-1", "outrights", "Alpha")]
    assert alpha.books == 2
    whole = fair_probabilities([price for _, price in FIELD], "power")[0]
    wider = fair_probabilities([price for _, price in (*FIELD, ("Echo", 51.0))], "power")[0]
    assert alpha.probability == pytest.approx((whole + wider) / 2)
    # An outcome beyond the field stays in the margin of the book that shows it.
    assert chances[Selection("futures-1", "outrights", "Echo")].books == 1


def test_each_counted_books_chances_cover_its_whole_field() -> None:
    chances = fair_chances([futures(("fanduel", FIELD))], "multiplicative")

    total = sum(chance.probability for chance in chances.values())
    assert total == pytest.approx(1.0)


@pytest.mark.parametrize(
    ("main", "other"),
    [
        ("spreads", "alternate_spreads"),
        ("totals", "alternate_totals"),
        ("player_points", "player_points_alternate"),
    ],
)
def test_a_main_market_and_its_other_lines_name_each_other(main: str, other: str) -> None:
    assert alternates(main) == other
    assert family(other) == family(main) == main
