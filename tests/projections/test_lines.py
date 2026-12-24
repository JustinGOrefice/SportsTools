"""Turning a player's betting lines into an expected stat line (`projections/lines.py`).

Every price, player and average here is made up.
"""

import math
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta

import pytest

from sportstools.odds.maths import fair_probabilities
from sportstools.projections.baseline import position_averages
from sportstools.projections.lines import (
    ANYTIME_TD,
    KICK_LINES,
    KICK_OFFSET,
    KICK_OFFSET_SLOPE,
    KICKING_POINTS,
    PASSING_TDS,
    PASSING_TDS_MANY,
    PASSING_TDS_ONE,
    PASSING_TDS_SEVERAL,
    PASSING_YARDS,
    RECEIVING_YARDS,
    RECEPTIONS,
    RUSHING_YARDS,
    TOUCHDOWN_CAP,
    YARD_OFFSETS,
    YARD_SHAPES,
    BookLine,
    Converted,
    MarketLines,
    NotConverted,
    PlayerLines,
    Side,
    convert,
    kicker_line,
    kickers_readable,
    kicking_offset,
    poisson_at_least,
    poisson_mean,
    read_count,
    read_kicking,
    read_touchdowns,
    read_yards,
    stat_line,
    usable_exponents,
    yes_only_exponents,
)
from sportstools.projections.models import Dataset, GameLog, Schedule
from sportstools.sleeper.models import ScoringSettings

READ = datetime(2027, 9, 9, 14, tzinfo=UTC)

# A receiver's average game at his position, made up: about 45 receiving yards and a yard
# rushing, as a position's receivers average.
WR_AVERAGE = {
    "rec_tgt": 5.0,
    "rec": 3.2,
    "rec_yd": 40.0,
    "rec_td": 0.25,
    "rec_fd": 2.0,
    "rec_2pt": 0.01,
    "rush_att": 0.2,
    "rush_yd": 1.0,
    "rush_td": 0.01,
    "rush_fd": 0.05,
    "fum": 0.05,
    "fum_lost": 0.03,
    "pass_att": 0.02,
    "pass_cmp": 0.01,
    "pass_yd": 0.2,
}
RB_AVERAGE = {
    "rush_att": 10.0,
    "rush_yd": 45.0,
    "rush_td": 0.3,
    "rush_fd": 2.5,
    "rush_2pt": 0.01,
    "rec_tgt": 2.5,
    "rec": 2.0,
    "rec_yd": 15.0,
    "rec_td": 0.08,
    "rec_fd": 0.7,
    "fum": 0.15,
    "fum_lost": 0.08,
}
QB_AVERAGE = {
    "pass_att": 32.0,
    "pass_cmp": 21.0,
    "pass_yd": 220.0,
    "pass_td": 1.4,
    "pass_int": 0.7,
    "pass_sack": 2.2,
    "pass_fd": 11.0,
    "pass_2pt": 0.08,
    "rush_att": 4.0,
    "rush_yd": 18.0,
    "rush_td": 0.15,
    "rush_fd": 1.5,
    "fum": 0.4,
    "fum_lost": 0.2,
}
TE_AVERAGE = {**WR_AVERAGE, "rec_yd": 30.0, "rec": 2.8}
K_AVERAGE = {"fgm": 1.6, "fga": 1.9, "fgmiss": 0.3, "fgm_40_49": 0.5, "xpm": 2.4, "xpa": 2.5}
AVERAGES = {"WR": WR_AVERAGE, "RB": RB_AVERAGE, "QB": QB_AVERAGE, "TE": TE_AVERAGE, "K": K_AVERAGE}

HALF_POINT = ScoringSettings(
    {
        "pass_yd": 0.04,
        "pass_td": 4.0,
        "pass_int": -1.0,
        "rush_yd": 0.1,
        "rush_td": 6.0,
        "rec": 0.5,
        "rec_yd": 0.1,
        "rec_td": 6.0,
        "fum_lost": -2.0,
    }
)


def priced(book: str, point: float, over: float, under: float, **fields: object) -> BookLine:
    """A line with both sides priced at one book."""
    updated = fields.get("updated")
    return BookLine(
        book,
        (Side("Over", over, point), Side("Under", under, point)),
        updated if isinstance(updated, datetime) else None,
    )


def at_chance(book: str, point: float, chance: float) -> BookLine:
    """A line priced with no margin, at this fair chance of the over."""
    return priced(book, point, 1.0 / chance, 1.0 / (1.0 - chance))


def even(book: str, point: float) -> BookLine:
    return priced(book, point, 1.91, 1.91)


def yes_no(book: str, yes: float, no: float | None = None) -> BookLine:
    sides = (Side("Yes", yes),) if no is None else (Side("Yes", yes), Side("No", no))
    return BookLine(book, sides)


def market(*books: BookLine, read_at: datetime = READ, questionable: bool = False) -> MarketLines:
    return MarketLines(read_at, books, questionable)


def player(
    position: str, markets: Mapping[str, MarketLines], player_id: str = "9001"
) -> PlayerLines:
    return PlayerLines(player_id, position, markets)


def converted(found: Converted | NotConverted) -> Converted:
    assert isinstance(found, Converted), found
    return found


# Yards


def test_a_yards_line_at_even_is_the_median_and_the_mean_adds_the_gap() -> None:
    found = read_yards(market(even("fanduel", 50.5)), "rec_yd", "WR")

    assert found is not None
    assert found[0] == pytest.approx(50.5 + YARD_OFFSETS[("rec_yd", "WR")])


def test_a_line_priced_over_even_moves_the_median_by_the_shape() -> None:
    found = read_yards(market(at_chance("fanduel", 50.5, 0.55)), "rec_yd", "WR")

    # A fair 55% over puts the line at the 45th percentile of his games.
    shape = YARD_SHAPES[("rec_yd", "WR")]
    assert found is not None
    assert found[0] == pytest.approx(50.5 / shape[1] + YARD_OFFSETS[("rec_yd", "WR")])


def test_the_chance_is_held_to_the_shapes_measured() -> None:
    held = read_yards(market(at_chance("fanduel", 50.5, 0.60)), "rec_yd", "WR")
    beyond = read_yards(market(at_chance("fanduel", 50.5, 0.75)), "rec_yd", "WR")
    under = read_yards(market(at_chance("fanduel", 50.5, 0.40)), "rec_yd", "WR")
    far_under = read_yards(market(at_chance("fanduel", 50.5, 0.10)), "rec_yd", "WR")

    assert held is not None
    assert beyond is not None
    assert under is not None
    assert far_under is not None
    assert beyond[0] == pytest.approx(held[0])
    assert far_under[0] == pytest.approx(under[0])


def test_books_on_different_points_are_read_apart_and_one_far_off_does_not_move_it() -> None:
    books = (even("fanduel", 48.5), even("draftkings", 50.5), even("betmgm", 52.5))
    wild = (*books[:2], even("betmgm", 150.5))

    found = read_yards(market(*books), "rec_yd", "WR")
    with_wild = read_yards(market(*wild), "rec_yd", "WR")

    gap = YARD_OFFSETS[("rec_yd", "WR")]
    assert found is not None
    assert with_wild is not None
    assert found[0] == pytest.approx(50.5 + gap)
    # The median of 48.5, 50.5 and 150.5 is still 50.5.
    assert with_wild[0] == pytest.approx(50.5 + gap)
    assert [book.book for book in found[1]] == ["fanduel", "draftkings", "betmgm"]


def test_a_book_with_one_side_priced_is_not_read() -> None:
    over_only = BookLine("betrivers", (Side("Over", 1.5, 80.5),))

    found = read_yards(market(even("fanduel", 50.5), over_only), "rec_yd", "WR")
    alone = read_yards(market(over_only), "rec_yd", "WR")

    assert found is not None
    assert [book.book for book in found[1]] == ["fanduel"]
    assert alone is None


def test_of_two_points_at_one_book_the_one_nearer_even_is_read() -> None:
    sides = (
        Side("Over", 1.5, 40.5),
        Side("Under", 2.7, 40.5),
        Side("Over", 1.95, 50.5),
        Side("Under", 1.87, 50.5),
    )

    found = read_yards(market(BookLine("fanduel", sides)), "rec_yd", "WR")

    chance = fair_probabilities([1.95, 1.87], "power")[0]
    shape = YARD_SHAPES[("rec_yd", "WR")]
    assert found is not None
    middle = 50.5 / (shape[2] + (shape[1] - shape[2]) * (chance - 0.5) / 0.05)
    assert found[0] == pytest.approx(middle + YARD_OFFSETS[("rec_yd", "WR")])


def test_a_receivers_rushing_line_is_his_median_with_the_gap_of_receivers_who_run() -> None:
    receiver = read_yards(market(at_chance("fanduel", 8.5, 0.55)), "rush_yd", "WR")
    under = read_yards(market(at_chance("fanduel", 8.5, 0.40)), "rush_yd", "WR")
    tight_end = read_yards(market(at_chance("fanduel", 8.5, 0.55)), "rush_yd", "TE")

    # No shape is measured for either, so the price does not move the line.
    assert receiver is not None
    assert under is not None
    assert receiver[0] == pytest.approx(8.5 + 2.9)
    assert under[0] == pytest.approx(receiver[0])
    assert YARD_OFFSETS[("rush_yd", "WR")] == 2.9
    # No main tight end's half season had a median rushing game above 0.
    assert tight_end is not None
    assert tight_end[0] == pytest.approx(8.5)


# Counts


def test_catches_are_read_as_a_poisson_count() -> None:
    at_even = read_count(market(at_chance("fanduel", 3.5, 0.5)))
    over = read_count(market(at_chance("fanduel", 3.5, poisson_at_least(4.0, 4))))

    assert at_even is not None
    assert over is not None
    assert at_even[0] == pytest.approx(3.672, abs=0.001)
    assert poisson_at_least(4.0, 4) == pytest.approx(0.5665, abs=0.0001)
    assert over[0] == pytest.approx(4.0)


def test_passing_touchdowns_are_cut_for_how_little_they_spread() -> None:
    several = read_count(market(at_chance("fanduel", 1.5, 0.5)), passing_touchdowns=True)
    one = read_count(market(at_chance("fanduel", 0.5, 0.7)), passing_touchdowns=True)
    many = read_count(market(at_chance("fanduel", 2.5, 0.428)), passing_touchdowns=True)
    plain = read_count(market(at_chance("fanduel", 2.5, 0.428)))

    assert several is not None
    assert one is not None
    assert many is not None
    assert plain is not None
    assert several[0] == pytest.approx(1.678 / PASSING_TDS_SEVERAL, abs=0.001)
    assert several[0] == pytest.approx(1.598, abs=0.001)
    assert one[0] == pytest.approx(-math.log(0.3) / PASSING_TDS_ONE)
    # From the chance of 3 or more a Poisson read is about right for the quarterbacks a
    # line of 2.5 is for, so it is not cut.
    assert PASSING_TDS_MANY == 1.0
    assert many[0] == pytest.approx(plain[0])
    assert many[0] == pytest.approx(2.39, abs=0.01)


def test_a_count_is_read_at_a_held_chance() -> None:
    lopsided = read_count(market(priced("fanduel", 0.5, 1.001, 500.0)))

    assert lopsided is not None
    assert lopsided[0] == pytest.approx(-math.log(0.05))


def test_the_poisson_mean_gives_back_its_chance() -> None:
    for count, chance in ((1, 0.3), (2, 0.5), (5, 0.9), (8, 0.05)):
        assert poisson_at_least(poisson_mean(count, chance), count) == pytest.approx(chance)


# Touchdowns


def test_a_touchdown_priced_both_ways_uses_the_power_method() -> None:
    found = read_touchdowns(market(yes_no("pinnacle", 3.4, 1.3)), {})

    chance = fair_probabilities([3.4, 1.3], "power")[0]
    assert found is not None
    assert found[0] == pytest.approx(-math.log(1.0 - chance))


def test_the_touchdown_chance_is_capped() -> None:
    found = read_touchdowns(market(yes_no("pinnacle", 1.01, 60.0)), {})

    assert found is not None
    assert found[0] == pytest.approx(-math.log(1.0 - TOUCHDOWN_CAP))


def test_a_yes_alone_needs_its_books_exponent() -> None:
    lines = market(yes_no("fanduel", 3.6))

    assert read_touchdowns(lines, {}) is None
    found = read_touchdowns(lines, {"fanduel": 1.14})
    assert found is not None
    chance = (1.0 / 3.6) ** 1.14
    assert chance == pytest.approx(0.2322, abs=0.0001)
    assert found[0] == pytest.approx(-math.log(1.0 - chance))
    assert found[0] == pytest.approx(0.2642, abs=0.0001)


def shared_record(book: str, exponent: float, fairs: list[float]) -> list[tuple[BookLine, ...]]:
    """Players a two-way book prices at these fair chances, and `book` prices Yes alone with a
    margin that grows as the price lengthens: its implied chance is the fair one ** (1 / k)."""
    found: list[tuple[BookLine, ...]] = []
    for fair in fairs:
        two_way = yes_no("pinnacle", 1.0 / fair, 1.0 / (1.0 - fair))
        found.append((two_way, yes_no(book, 1.0 / fair ** (1.0 / exponent))))
    return found


FAIRS = [0.08, 0.12, 0.18, 0.25, 0.33, 0.42, 0.5]


def test_a_books_exponent_is_fitted_on_the_players_another_prices_both_ways() -> None:
    found = yes_only_exponents(shared_record("fanduel", 1.17, FAIRS))

    assert set(found) == {"fanduel"}
    assert found["fanduel"].shared == len(FAIRS)
    assert found["fanduel"].exponent == pytest.approx(1.17)
    assert usable_exponents(found) == pytest.approx({"fanduel": 1.17})


def test_a_long_price_is_read_with_the_exponent_and_not_one_ratio() -> None:
    record = shared_record("fanduel", 1.17, FAIRS)
    exponents = usable_exponents(yes_only_exponents(record))
    # A long price: a fair chance of 8%, at 1 / 0.08 ** (1 / 1.17).
    long_price = 1.0 / 0.08 ** (1.0 / 1.17)

    found = read_touchdowns(market(yes_no("fanduel", long_price)), exponents)

    assert found is not None
    assert 1.0 - math.exp(-found[0]) == pytest.approx(0.08)
    # One ratio a book, the median of implied over fair, would read it higher.
    ratios = sorted(fair ** (1.0 / 1.17) / fair for fair in FAIRS)
    assert (1.0 / long_price) / ratios[len(ratios) // 2] > 0.08 * 1.1


def test_a_book_with_too_few_shared_players_or_an_odd_exponent_is_dropped() -> None:
    few = shared_record("betmgm", 1.15, FAIRS[:4])
    steep = shared_record("draftkings", 1.8, FAIRS)
    flat = shared_record("caesars", 0.9, FAIRS)

    found = yes_only_exponents([*few, *steep, *flat])

    assert found["betmgm"].shared == 4
    assert not found["betmgm"].usable
    assert found["draftkings"].exponent == pytest.approx(1.8)
    assert not found["draftkings"].usable
    assert not found["caesars"].usable
    assert usable_exponents(found) == {}


def test_a_player_no_book_prices_both_ways_fits_nothing() -> None:
    found = yes_only_exponents([(yes_no("fanduel", 3.0), yes_no("betmgm", 3.2))])

    assert found == {}


# The stat line


def test_each_family_is_the_position_average_at_the_scale_of_its_line() -> None:
    lined = {"rush_yd": 90.0, "rec_yd": 30.0}

    found = stat_line("RB", lined, None, RB_AVERAGE)

    assert found is not None
    stats, filled = found
    assert stats["rush_yd"] == 90.0
    assert stats["rush_att"] == pytest.approx(10.0 * 2.0)
    assert stats["rush_td"] == pytest.approx(0.3 * 2.0)
    assert stats["rec"] == pytest.approx(2.0 * 2.0)
    assert stats["rec_td"] == pytest.approx(0.08 * 2.0)
    # Fumbles follow all his yards: 120 over the position's 60.
    assert stats["fum_lost"] == pytest.approx(0.08 * 2.0)
    assert filled == ("passing",)


def test_a_receiver_with_a_rushing_line_scales_the_rest_by_his_yards_not_the_plain_average() -> (
    None
):
    average = {**WR_AVERAGE, "rush_yd": 0.8, "rec_yd": 30.0}
    lined = {"rush_yd": 10.5, "rec_yd": 50.5}

    found = stat_line("WR", lined, None, average)

    assert found is not None
    stats, _ = found
    weighted = (10.5 + 50.5) / (0.8 + 30.0)
    assert weighted == pytest.approx(1.98, abs=0.005)
    # The plain average of 13.1 and 1.68 would be 7.40.
    assert pytest.approx(7.40, abs=0.005) == (10.5 / 0.8 + 50.5 / 30.0) / 2
    assert stats["fum_lost"] == pytest.approx(weighted * average["fum_lost"])
    assert stats["pass_att"] == pytest.approx(weighted * average["pass_att"])
    # Each family's touchdowns keep its own scale, a rate per yard.
    assert stats["rush_td"] == pytest.approx(10.5 / 0.8 * average["rush_td"])


def test_a_receiver_with_only_a_catches_line_gets_his_positions_yards_a_catch() -> None:
    found = stat_line("WR", {"rec": 4.0}, None, WR_AVERAGE)

    assert found is not None
    stats, filled = found
    assert stats["rec"] == 4.0
    assert stats["rec_yd"] == pytest.approx(40.0 * 4.0 / 3.2)
    assert filled == ("passing", "rushing")


def test_touchdowns_are_shared_out_by_the_positions_rate_for_his_yards() -> None:
    found = stat_line("RB", {"rush_yd": 90.0, "rec_yd": 30.0}, 0.8, RB_AVERAGE)

    assert found is not None
    stats, _ = found
    rushing, receiving = 2.0 * 0.3, 2.0 * 0.08
    assert stats["rush_td"] == pytest.approx(0.8 * rushing / (rushing + receiving))
    assert stats["rush_td"] + stats["rec_td"] == pytest.approx(0.8)


def test_a_quarterbacks_touchdowns_are_rushing_and_a_receivers_receiving() -> None:
    quarterback = stat_line("QB", {"pass_yd": 250.0}, 0.3, QB_AVERAGE)
    receiver = stat_line("WR", {"rec_yd": 60.0}, 0.4, {**WR_AVERAGE, "rush_td": 0.0})

    assert quarterback is not None
    assert receiver is not None
    assert quarterback[0]["rush_td"] == pytest.approx(0.3)
    assert quarterback[0].get("rec_td", 0.0) == pytest.approx(0.0)
    assert receiver[0]["rec_td"] == pytest.approx(0.4)
    assert receiver[0]["rush_td"] == pytest.approx(0.0)


def test_with_no_bases_every_touchdown_is_a_rushing_one() -> None:
    average = {"rush_yd": 10.0, "rec_yd": 10.0}

    found = stat_line("WR", {"rec_yd": 20.0}, 0.5, average)

    assert found is not None
    assert found[0]["rush_td"] == pytest.approx(0.5)
    assert found[0]["rec_td"] == pytest.approx(0.0)


def full_receiver(position: str = "TE") -> PlayerLines:
    return player(
        position,
        {
            RECEIVING_YARDS: market(even("fanduel", 45.5), even("draftkings", 44.5)),
            RECEPTIONS: market(even("fanduel", 3.5)),
            ANYTIME_TD: market(yes_no("pinnacle", 4.0, 1.25)),
        },
    )


def test_the_stat_line_holds_every_statistic_the_leagues_score() -> None:
    found = converted(convert(full_receiver(), AVERAGES, {}))

    for stat in (
        "pass_int",
        "fum",
        "fum_lost",
        "pass_2pt",
        "rush_2pt",
        "rec_2pt",
        "pass_fd",
        "rush_fd",
        "rec_fd",
        "pass_inc",
        "pass_att",
        "rush_att",
        "rec_tgt",
        "bonus_rec_te",
    ):
        assert stat in found.stats, stat
    assert all(math.isfinite(amount) and amount >= 0 for amount in found.stats.values())
    assert found.stats["bonus_rec_te"] == found.stats["rec"]
    assert found.stats["pass_inc"] == pytest.approx(
        found.stats["pass_att"] - found.stats["pass_cmp"]
    )


def test_a_leagues_own_weights_score_the_whole_line() -> None:
    found = converted(convert(full_receiver(), AVERAGES, {}))
    premium = ScoringSettings({"bonus_rec_te": 0.5})
    fumbles = ScoringSettings({"fum_lost": -2.0})

    assert premium.points(found.stats) == pytest.approx(0.5 * found.stats["rec"])
    assert fumbles.points(found.stats) == pytest.approx(-2.0 * found.stats["fum_lost"])
    assert fumbles.points(found.stats) < 0


def test_a_back_with_no_receiving_line_takes_his_positions_share_and_says_so() -> None:
    lines = player("RB", {RUSHING_YARDS: market(even("fanduel", 60.5))})

    found = converted(convert(lines, AVERAGES, {}))

    scale = (60.5 + YARD_OFFSETS[("rush_yd", "RB")]) / 45.0
    assert found.stats["rec_yd"] == pytest.approx(scale * 15.0)
    assert found.basis.filled == ("passing", "receiving")
    assert found.basis.touchdowns == "yards"
    assert found.stats["rush_td"] == pytest.approx(scale * 0.3)


def test_a_player_priced_only_to_score_gets_no_projection() -> None:
    lines = player("WR", {ANYTIME_TD: market(yes_no("pinnacle", 6.0, 1.12))})

    found = convert(lines, AVERAGES, {})

    assert isinstance(found, NotConverted)
    assert "yards or catches" in found.reason


def test_a_quarterback_needs_a_passing_yards_line() -> None:
    lines = player(
        "QB",
        {RUSHING_YARDS: market(even("fanduel", 30.5)), PASSING_TDS: market(even("fanduel", 1.5))},
    )

    found = convert(lines, AVERAGES, {})

    assert isinstance(found, NotConverted)
    assert "passing-yards" in found.reason


@pytest.mark.parametrize("position", ["WR", "TE"])
def test_a_receiver_or_tight_end_needs_a_receiving_line(position: str) -> None:
    # His position's average rushing is a yard a game, so a rushing line alone would fill
    # his receiving at more than ten times his position's.
    rushing = {RUSHING_YARDS: market(even("fanduel", 10.5))}
    with_catches = {**rushing, RECEPTIONS: market(even("fanduel", 3.5))}

    alone = convert(player(position, rushing), AVERAGES, {})
    caught = converted(convert(player(position, with_catches), AVERAGES, {}))

    assert isinstance(alone, NotConverted)
    assert alone.reason == "no receiving-yards or catches line with both sides priced"
    assert caught.stats["rec_yd"] < 3 * AVERAGES[position]["rec_yd"]


@pytest.mark.parametrize(
    "markets", [(RECEIVING_YARDS,), (RECEPTIONS,), (RECEIVING_YARDS, RECEPTIONS)]
)
def test_a_back_needs_a_rushing_line(markets: tuple[str, ...]) -> None:
    # A line of 20.5 receiving yards reads as 23.6, 1.57 times his position's 15, so it would
    # fill his rushing at 1.57 times its 45 yards: 71, more than a line of 55.5 rushing gives.
    points = {RECEIVING_YARDS: 20.5, RECEPTIONS: 2.5}
    receiving = {name: market(even("fanduel", points[name])) for name in markets}
    rushing = {**receiving, RUSHING_YARDS: market(even("fanduel", 40.5))}

    alone = convert(player("RB", receiving), AVERAGES, {})
    with_rushing = converted(convert(player("RB", rushing), AVERAGES, {}))

    assert isinstance(alone, NotConverted)
    assert alone.reason == "no rushing-yards line with both sides priced"
    assert with_rushing.stats["rush_yd"] == pytest.approx(40.5 + YARD_OFFSETS[("rush_yd", "RB")])
    assert with_rushing.basis.filled == ("passing",)


def test_a_quarterbacks_lines_give_his_passing_and_rushing() -> None:
    lines = player(
        "QB",
        {
            PASSING_YARDS: market(even("fanduel", 230.5)),
            PASSING_TDS: market(at_chance("fanduel", 1.5, 0.5)),
            RUSHING_YARDS: market(even("fanduel", 20.5)),
        },
    )

    found = converted(convert(lines, AVERAGES, {}))

    assert found.stats["pass_yd"] == pytest.approx(230.5 + YARD_OFFSETS[("pass_yd", "QB")])
    assert found.stats["pass_td"] == pytest.approx(1.598, abs=0.001)
    scale = found.stats["pass_yd"] / 220.0
    assert found.stats["pass_int"] == pytest.approx(scale * 0.7)
    assert found.stats["rush_yd"] == pytest.approx(20.5 + YARD_OFFSETS[("rush_yd", "QB")])


def test_a_line_on_a_market_his_position_has_not_is_not_read() -> None:
    lines = player(
        "QB",
        {PASSING_YARDS: market(even("fanduel", 230.5)), RECEPTIONS: market(even("fanduel", 4.5))},
    )

    found = converted(convert(lines, AVERAGES, {}))

    assert found.basis.books_for(RECEPTIONS) == ()
    assert found.stats.get("rec", 0.0) < 0.1


def test_a_position_with_no_games_last_season_gets_nothing() -> None:
    found = convert(full_receiver(), {"WR": WR_AVERAGE}, {})

    assert isinstance(found, NotConverted)


def test_a_fullback_is_read_as_a_back() -> None:
    lines = player("FB", {RUSHING_YARDS: market(even("fanduel", 12.5))})

    found = converted(convert(lines, AVERAGES, {}))

    assert "rush_yd" in found.stats


def test_the_worked_example_comes_to_about_eight_and_a_half_points() -> None:
    lines = player(
        "WR",
        {
            RECEIVING_YARDS: market(at_chance("fanduel", 45.5, 0.5)),
            RECEPTIONS: market(at_chance("fanduel", 3.5, 0.5)),
            ANYTIME_TD: market(yes_no("draftkings", 3.6)),
        },
    )
    scoring = ScoringSettings({"rec": 0.5, "rec_yd": 0.1, "rec_td": 6.0, "rush_td": 6.0})

    found = converted(convert(lines, AVERAGES, {"draftkings": 1.14}))

    assert found.stats["rec_yd"] == pytest.approx(49.8)
    assert found.stats["rec"] == pytest.approx(3.672, abs=0.001)
    touchdowns = found.stats["rush_td"] + found.stats["rec_td"]
    assert touchdowns == pytest.approx(0.2642, abs=0.0001)
    assert scoring.points(found.stats) == pytest.approx(8.4, abs=0.05)


# What it rests on


def test_the_basis_names_the_reads_the_books_and_the_oldest_line() -> None:
    old = READ - timedelta(hours=30)
    later = READ + timedelta(days=1)
    lines = player(
        "WR",
        {
            RECEIVING_YARDS: market(
                priced("fanduel", 50.5, 1.91, 1.91, updated=old),
                priced("draftkings", 49.5, 1.91, 1.91, updated=READ),
                read_at=READ,
            ),
            ANYTIME_TD: market(yes_no("pinnacle", 3.4, 1.3), read_at=later),
        },
    )

    found = converted(convert(lines, AVERAGES, {}))

    assert found.basis.read_at == (READ, later)
    assert found.basis.oldest_line == old
    assert found.basis.books == (
        (RECEIVING_YARDS, ("fanduel", "draftkings")),
        (ANYTIME_TD, ("pinnacle",)),
    )
    assert found.basis.touchdowns == "price"
    assert found.basis.books_for(RECEIVING_YARDS) == ("fanduel", "draftkings")


def test_he_counts_as_questionable_only_if_every_read_used_found_him_so() -> None:
    def lines(*, yards: bool, touchdowns: bool) -> PlayerLines:
        return player(
            "WR",
            {
                RECEIVING_YARDS: market(even("fanduel", 50.5), questionable=yards),
                ANYTIME_TD: market(yes_no("pinnacle", 3.4, 1.3), questionable=touchdowns),
                # A market no book priced both ways is not used, so its read does not count.
                RECEPTIONS: market(BookLine("fanduel", (Side("Over", 1.8, 3.5),))),
            },
        )

    every = converted(convert(lines(yards=True, touchdowns=True), AVERAGES, {}))
    some = converted(convert(lines(yards=True, touchdowns=False), AVERAGES, {}))

    assert every.basis.questionable
    assert not some.basis.questionable
    assert RECEPTIONS not in dict(every.basis.books)


# Kickers


def test_a_kicking_line_is_moved_by_its_price_and_an_offset_that_falls_with_the_line() -> None:
    found = read_kicking(market(at_chance("fanduel", 7.5, 0.45)))
    low = read_kicking(market(at_chance("fanduel", 6.5, 0.5)))
    high = read_kicking(market(at_chance("fanduel", 8.5, 0.5)))

    assert found is not None
    assert low is not None
    assert high is not None
    assert found[0] == pytest.approx(7.5 - 0.5 + KICK_OFFSET)
    assert found[0] == pytest.approx(7.1, abs=0.02)
    assert low[0] == pytest.approx(6.5 + KICK_OFFSET - KICK_OFFSET_SLOPE)
    assert high[0] == pytest.approx(8.5 + KICK_OFFSET + KICK_OFFSET_SLOPE)
    assert kicking_offset(6.5) > kicking_offset(7.5) > kicking_offset(8.5)


def test_a_kicking_line_beyond_the_lines_measured_takes_the_offset_at_the_end() -> None:
    assert kicking_offset(4.5) == pytest.approx(kicking_offset(KICK_LINES[0]))
    assert kicking_offset(11.5) == pytest.approx(kicking_offset(KICK_LINES[1]))


def test_a_kickers_line_adds_up_to_his_plain_kicking_points() -> None:
    stats = kicker_line(7.0, K_AVERAGE)

    assert stats is not None
    assert 3 * stats["fgm"] + stats["xpm"] == pytest.approx(7.0)


def kicker_games() -> Dataset:
    """Last season's kickers' games, made up, with a kickoff specialist who never kicked."""

    def kicked(week: int, **stats: float) -> GameLog:
        return GameLog(2026, week, "KC", "DAL", stats)

    logs = {
        "k1": [
            kicked(1, fgm=2.0, fga=2.0, fgm_30_39=1.0, fgm_50_59=1.0, fgm_50p=1.0, xpm=3.0),
            kicked(2, fgm=1.0, fga=2.0, fgmiss=1.0, fgm_40_49=1.0, xpm=2.0, xpa=2.0),
            kicked(3, fgm=3.0, fga=3.0, fgm_20_29=1.0, fgm_60p=1.0, fgm_50p=1.0, fgm_40_49=1.0),
        ],
        "k2": [kicked(1, fgm=1.0, fga=1.0, fgm_0_19=1.0, xpm=1.0, xpa=2.0, xpmiss=1.0)],
    }
    return Dataset(logs, dict.fromkeys(logs, "K"), Schedule([]))


TIERED = ScoringSettings(
    {
        "fgm_0_19": 3.0,
        "fgm_20_29": 3.0,
        "fgm_30_39": 3.0,
        "fgm_40_49": 4.0,
        "fgm_50p": 5.0,
        "fgmiss": -1.0,
        "xpm": 1.0,
        "xpmiss": -1.0,
    }
)
LONG_KICKS = ScoringSettings(
    {**{key: value for key, value in TIERED.weights.items() if key != "fgm_50p"}}
    | {"fgm_50_59": 5.0, "fgm_60p": 6.0}
)


def test_each_league_gets_the_kicking_line_at_its_own_points_over_plain_points() -> None:
    dataset = kicker_games()
    games = [log for logs in dataset.logs.values() for log in logs]
    plain = sum(3 * log.stats.get("fgm", 0.0) + log.stats.get("xpm", 0.0) for log in games)
    average = position_averages(dataset, 2027, 1)["K"]

    stats = kicker_line(7.0, average)

    assert stats is not None
    for scoring in (TIERED, LONG_KICKS):
        ratio = sum(scoring.points(log.stats) for log in games) / plain
        assert scoring.points(stats) == pytest.approx(7.0 * ratio)
    assert TIERED.points(stats) != pytest.approx(LONG_KICKS.points(stats))


def test_a_game_with_no_kick_changes_nothing() -> None:
    dataset = kicker_games()
    with_specialist = Dataset(
        {**dataset.logs, "k3": [GameLog(2026, 1, "KC", "DAL", {})]},
        {**dataset.positions, "k3": "K"},
        dataset.schedule,
    )

    plain = kicker_line(7.0, position_averages(dataset, 2027, 1)["K"])
    with_one = kicker_line(7.0, position_averages(with_specialist, 2027, 1)["K"])

    assert plain is not None
    assert with_one is not None
    assert TIERED.points(with_one) == pytest.approx(TIERED.points(plain))


def kicker(point: float, player_id: str = "k9") -> PlayerLines:
    return player("K", {KICKING_POINTS: market(even("fanduel", point))}, player_id)


def test_a_kicker_is_projected_from_his_kicking_line() -> None:
    found = converted(convert(kicker(7.5), AVERAGES, {}))

    assert 3 * found.stats["fgm"] + found.stats["xpm"] == pytest.approx(7.5 + KICK_OFFSET)
    assert found.basis.touchdowns is None
    assert found.basis.books == ((KICKING_POINTS, ("fanduel",)),)


def test_kicking_lines_centred_outside_the_lines_measured_project_no_kicker() -> None:
    usual = [kicker(7.5, "a"), kicker(8.5, "b"), kicker(6.5, "c")]
    odd = [kicker(15.5, "a"), kicker(16.5, "b"), kicker(7.5, "c")]

    assert kickers_readable(usual)
    assert not kickers_readable(odd)
    assert kickers_readable([])
    found = convert(kicker(7.5), AVERAGES, {}, kickers=False)
    assert isinstance(found, NotConverted)
    assert "centred outside" in found.reason


def test_a_kicker_with_no_kicking_line_gets_nothing() -> None:
    lines = player("K", {RUSHING_YARDS: market(even("fanduel", 0.5))})

    assert isinstance(convert(lines, AVERAGES, {}), NotConverted)
