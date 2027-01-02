"""The check of the estimate for a line with one side, on made-up prices."""

from datetime import UTC, datetime
from typing import Any

import pytest

from sportstools.odds.consensus import (
    MAX_ESTIMATE_GAP,
    TYPICAL_ESTIMATE_MISS,
    one_sided_estimate,
)
from sportstools.odds.estimate_check import (
    DEFAULT_MARKETS,
    Comparison,
    Miss,
    Plan,
    at_least_one,
    bands,
    book_spread,
    compare,
    miss,
    prop_market,
    read,
    render_text,
    run,
)
from sportstools.odds.maths import fair_probabilities
from sportstools.odds.models import BookOdds, Event, Market, Outcome
from tests.odds.fakes import (
    SPORT,
    FakeOddsApi,
    book_json,
    event_json,
    market_json,
)

NOW = datetime(2026, 12, 10, 21, 0, tzinfo=UTC)
KICKOFF = datetime(2026, 12, 13, 18, 0, tzinfo=UTC)
PLAYER = "Wide Out"


def over(point: float, price: float, player: str = PLAYER) -> Outcome:
    return Outcome("Over", price, point, player)


def under(point: float, price: float, player: str = PLAYER) -> Outcome:
    return Outcome("Under", price, point, player)


def market(key: str, *outcomes: Outcome) -> Market:
    return Market(key, NOW, outcomes)


def game(*books: BookOdds, event_id: str = "game-1") -> Event:
    return Event(event_id, SPORT, KICKOFF, "Home Team", "Away Team", NOW, books)


# FanDuel prices 4.5 receptions in full and shows 5.5 with the over alone. DraftKings
# prices 5.5 in full, and BetMGM prices 4.5 in full.
FANDUEL = BookOdds(
    "fanduel",
    "FanDuel",
    (
        market("player_receptions", over(4.5, 1.9), under(4.5, 1.9)),
        market("player_receptions_alternate", over(5.5, 2.6), over(6.5, 4.0)),
    ),
)
DRAFTKINGS = BookOdds(
    "draftkings", "DraftKings", (market("player_receptions", over(5.5, 2.2), under(5.5, 1.68)),)
)
BETMGM = BookOdds(
    "betmgm", "BetMGM", (market("player_receptions", over(4.5, 1.85), under(4.5, 1.95)),)
)


def test_a_line_with_one_side_is_set_against_the_books_that_price_it_in_full() -> None:
    found = compare([(game(FANDUEL, DRAFTKINGS, BETMGM), "player_receptions")])

    # FanDuel's 6.5 is priced in full by nobody, so only its 5.5 is checked.
    estimate = one_sided_estimate(FANDUEL, FANDUEL.markets[1], over(5.5, 2.6))
    assert estimate is not None
    assert found == [
        Comparison(
            "player_receptions",
            "fanduel",
            estimate.gap,
            estimate.probability,
            1 / 2.6,
            fair_probabilities([2.2, 1.68], "power")[0],
            1,
        )
    ]
    # The price's chance is 38.5% and the over at 4.5 implies 52.6%.
    assert estimate.gap == pytest.approx((1 / 1.9 - 1 / 2.6) * 100)


def one_sided(player: str) -> BookOdds:
    """A book that prices 4.5 receptions in full for a player and shows 5.5 with the over alone."""
    return BookOdds(
        "fanduel",
        "FanDuel",
        (
            market("player_receptions", over(4.5, 1.9, player), under(4.5, 1.9, player)),
            market("player_receptions_alternate", over(5.5, 2.6, player)),
        ),
    )


def in_full(book: str, player: str, price: float = 2.2) -> BookOdds:
    """A book that prices 5.5 receptions in full for a player."""
    prices = market("player_receptions", over(5.5, price, player), under(5.5, 1.68, player))
    return BookOdds(book, book.title(), (prices,))


JUNIOR = "Pat Sample Jr."


@pytest.mark.parametrize("spelled", ["Pat Sample Jr", "Pat Sample", "PÁT SAMPLE"])
def test_a_line_is_checked_whichever_way_the_books_write_the_player(spelled: str) -> None:
    alike = game(one_sided(JUNIOR), in_full("draftkings", JUNIOR), in_full("betmgm", JUNIOR, 2.3))
    apart = game(one_sided(JUNIOR), in_full("draftkings", spelled), in_full("betmgm", JUNIOR, 2.3))

    found = compare([(apart, "player_receptions")])

    assert [each.books for each in found] == [2]
    assert found == compare([(alike, "player_receptions")])
    # The yardstick is measured on the same lines.
    spread = book_spread([(apart, "player_receptions")])
    assert spread is not None
    assert spread == book_spread([(alike, "player_receptions")])


def test_a_book_that_writes_a_player_two_ways_is_checked_on_his_line() -> None:
    main, other = one_sided("Pat Sample Jr").markets[0], one_sided(JUNIOR).markets[1]
    two_ways = BookOdds("fanduel", "FanDuel", (main, other))

    found = compare([(game(two_ways, in_full("draftkings", JUNIOR)), "player_receptions")])

    assert len(found) == 1


def test_two_players_a_suffix_tells_apart_at_one_book_are_not_checked_as_one() -> None:
    father = market(
        "player_receptions", over(4.5, 1.8, "Pat Sample"), under(4.5, 2.0, "Pat Sample")
    )
    both = BookOdds("fanduel", "FanDuel", (*one_sided(JUNIOR).markets, father))

    father_s = game(both, in_full("draftkings", "PAT SAMPLE", 2.4))
    each_s = game(*father_s.books, in_full("betmgm", "Pat Sample Jr"))

    assert compare([(father_s, "player_receptions")]) == []
    found = compare([(each_s, "player_receptions")])
    # Against the book that prices the son's line, and not the one that prices his father's.
    assert [each.answer for each in found] == [fair_probabilities([2.2, 1.68], "power")[0]]


def test_a_book_that_prices_the_line_in_full_somewhere_is_not_checked_on_it() -> None:
    both = BookOdds(
        "fanduel",
        "FanDuel",
        (*FANDUEL.markets, market("player_receptions", over(5.5, 2.25), under(5.5, 1.65))),
    )

    assert compare([(game(both, DRAFTKINGS), "player_receptions")]) == []


def test_only_the_market_a_game_was_read_for_is_checked() -> None:
    assert compare([(game(FANDUEL, DRAFTKINGS), "player_reception_yds")]) == []


def test_a_line_shown_twice_with_one_side_is_checked_once() -> None:
    twice = BookOdds(
        "fanduel",
        "FanDuel",
        (*FANDUEL.markets, market("player_receptions_alternate", over(5.5, 2.6))),
    )

    assert len(compare([(game(twice, DRAFTKINGS), "player_receptions")])) == 1


# FanDuel's main market, with the over at 5.5 at two prices beside 4.5 in full.
TWO_PRICES = market(
    "player_receptions", over(4.5, 1.9), under(4.5, 1.9), over(5.5, 2.6), over(5.5, 3.1)
)


@pytest.mark.parametrize("main_first", [True, False])
def test_a_line_is_checked_by_the_first_market_that_gives_an_estimate(main_first: bool) -> None:
    clear = market("player_receptions_alternate", over(5.5, 2.5))
    shown = (TWO_PRICES, clear) if main_first else (clear, TWO_PRICES)
    fanduel = BookOdds("fanduel", "FanDuel", shown)

    found = compare([(game(fanduel, DRAFTKINGS), "player_receptions")])

    estimate = one_sided_estimate(fanduel, clear, over(5.5, 2.5))
    assert estimate is not None
    assert [(each.estimate, each.untouched) for each in found] == [(estimate.probability, 1 / 2.5)]


def test_a_line_two_markets_give_an_estimate_for_is_checked_by_the_first() -> None:
    first = market("player_receptions", over(4.5, 1.9), under(4.5, 1.9), over(5.5, 2.6))
    second = market("player_receptions_alternate", over(5.5, 2.5))

    for shown, taken in (((first, second), 2.6), ((second, first), 2.5)):
        fanduel = BookOdds("fanduel", "FanDuel", shown)
        found = compare([(game(fanduel, DRAFTKINGS), "player_receptions")])
        assert [each.untouched for each in found] == [1 / taken]


@pytest.mark.parametrize("sides", [[over(5.5, 2.6)], [over(5.5, 2.6), under(5.5, 1.5)]])
def test_a_side_there_twice_at_one_price_is_checked_once(sides: list[Outcome]) -> None:
    again = market("player_receptions_alternate", over(5.5, 2.6), *sides)
    fanduel = BookOdds("fanduel", "FanDuel", (FANDUEL.markets[0], again))

    found = compare([(game(fanduel, DRAFTKINGS), "player_receptions")])

    assert [each.untouched for each in found] == [1 / side.price for side in sides]


def test_a_line_with_a_side_at_two_prices_alone_is_not_checked() -> None:
    fanduel = BookOdds("fanduel", "FanDuel", (TWO_PRICES,))

    assert compare([(game(fanduel, DRAFTKINGS), "player_receptions")]) == []


def test_a_line_with_one_side_and_no_full_line_at_its_book_is_not_checked() -> None:
    alone = BookOdds("fanduel", "FanDuel", (market("player_receptions_alternate", over(5.5, 2.6)),))

    assert compare([(game(alone, DRAFTKINGS), "player_receptions")]) == []


def test_the_books_spread_compares_each_full_line_with_the_others() -> None:
    spread = book_spread([(game(FANDUEL, DRAFTKINGS, BETMGM), "player_receptions")])

    fanduel = fair_probabilities([1.9, 1.9], "power")
    betmgm = fair_probabilities([1.85, 1.95], "power")
    # Two books at 4.5, both sides each: four pairs, each the same distance apart.
    assert spread == Miss(4, pytest.approx(abs(fanduel[0] - betmgm[0]) * 100), 0.0)
    assert book_spread([(game(FANDUEL), "player_receptions")]) is None


def test_a_miss_is_the_average_distance_and_its_sign() -> None:
    assert miss([]) is None
    found = miss([(0.55, 0.5), (0.47, 0.5)])
    assert found is not None
    assert found.lines == 2
    assert found.average == pytest.approx(4.0)
    assert found.bias == pytest.approx(1.0)


def comparison(gap: float, estimate: float, market: str = "player_receptions") -> Comparison:
    return Comparison(market, "fanduel", gap, estimate, estimate + 0.03, 0.5, 2)


def test_the_miss_is_shown_in_bands_of_distance() -> None:
    found = bands([comparison(1.0, 0.52), comparison(5.0, 0.47), comparison(25.0, 0.6)])

    assert [band.label for band in found] == [
        "Under 5 points",
        "5 to 10 points",
        "10 to 20 points",
        "20 points or more",
    ]
    assert [band.estimate.lines if band.estimate else 0 for band in found] == [1, 1, 0, 1]


def listing(count: int) -> list[dict[str, Any]]:
    return [event_json(f"game{index}") for index in range(count)]


def props(event_id: str) -> dict[str, Any]:
    """FanDuel and DraftKings on one made-up player's receptions, as The Odds API sends them."""

    def side(name: str, point: float, price: float) -> dict[str, Any]:
        return {"name": name, "description": PLAYER, "price": price, "point": point}

    return event_json(
        event_id,
        bookmakers=[
            book_json(
                "fanduel",
                "FanDuel",
                [
                    market_json(
                        "player_receptions", [side("Over", 4.5, 1.9), side("Under", 4.5, 1.9)]
                    ),
                    market_json("player_receptions_alternate", [side("Over", 5.5, 2.6)]),
                ],
            ),
            book_json(
                "draftkings",
                "DraftKings",
                [
                    market_json(
                        "player_receptions", [side("Over", 5.5, 2.2), side("Under", 5.5, 1.68)]
                    )
                ],
            ),
        ],
    )


def fake_api(games: int, readable: int | None = None) -> FakeOddsApi:
    """A listing of `games` games, the first `readable` of which have prices."""
    fake = FakeOddsApi()
    fake.now = NOW.timestamp()
    fake.routes[f"/sports/{SPORT}/events"] = listing(games)
    for index in range(games if readable is None else readable):
        fake.routes[f"/sports/{SPORT}/events/game{index}/odds"] = props(f"game{index}")
    return fake


def odds_requests(fake: FakeOddsApi) -> list[str]:
    return [request for request in fake.requests if "/odds" in request]


def test_the_reads_take_the_markets_in_turn_and_stop_before_the_cap() -> None:
    fake = fake_api(5)

    reading = read(fake.client(), Plan(SPORT, DEFAULT_MARKETS, max_credits=5), NOW)

    # Each read names a market and its alternate lines: two credits. A third would pass 5.
    assert [family for _, family in reading.events] == list(DEFAULT_MARKETS)
    assert reading.credits == 4
    assert reading.exact
    assert (
        reading.stopped
        == "The next read could cost up to 2 credits, which would pass the 5 allowed."
    )
    requests = odds_requests(fake)
    assert len(requests) == 2
    assert "markets=player_reception_yds%2Cplayer_reception_yds_alternate" in requests[0]
    assert "markets=player_receptions%2Cplayer_receptions_alternate" in requests[1]
    assert all("pinnacle" in each and "bookmakers=" in each for each in requests)
    assert fake.used == 4


def test_the_reads_stop_at_the_most_games_and_say_when_fewer_were_listed() -> None:
    fake = fake_api(3)
    reading = read(fake.client(), Plan(SPORT, ("player_receptions",), 100, max_games=2), NOW)
    assert len(reading.events) == 2
    assert reading.stopped is None

    short = read(fake_api(1).client(), Plan(SPORT, ("player_receptions",), 100, 20), NOW)
    assert read(fake_api(3).client(), Plan(SPORT, ("player_receptions",), 100, 5), NOW).stopped == (
        "Only 3 games still to kick off were listed."
    )
    assert short.stopped == "Only 1 game still to kick off was listed."


def test_a_game_that_cannot_be_read_is_skipped_and_costs_nothing() -> None:
    fake = fake_api(2, readable=1)

    reading = read(fake.client(), Plan(SPORT, ("player_receptions",), 40, 2), NOW)

    assert len(reading.events) == 1
    assert reading.missing == 1
    assert reading.credits == 2


def test_a_game_that_has_kicked_off_is_not_read() -> None:
    fake = fake_api(2)
    later = datetime(2026, 12, 14, tzinfo=UTC)

    reading = read(fake.client(), Plan(SPORT, ("player_receptions",), 40, 2), later)

    assert reading.events == ()
    assert odds_requests(fake) == []


def test_a_kept_answer_costs_nothing_the_second_time() -> None:
    fake = fake_api(1)
    client = fake.client()
    plan = Plan(SPORT, ("player_receptions",), 40, 1)

    assert read(client, plan, NOW).credits == 2
    assert read(client, plan, NOW).credits == 0
    assert fake.used == 2


class Unreported:
    """A source that never reports its credits, so each read counts at its most."""

    def __init__(self, fake: FakeOddsApi) -> None:
        self.client = fake.client()

    def events(self, sport: str) -> list[Event]:
        return self.client.events(sport)

    def odds(self, sport: str, markets: Any, books: Any) -> list[Event]:  # pragma: no cover
        raise AssertionError

    def event_odds(self, sport: str, event_id: str, markets: Any, books: Any) -> Event:
        return self.client.event_odds(sport, event_id, markets, books)

    def usage(self) -> None:
        return None


def test_a_read_whose_cost_is_not_reported_counts_at_its_most() -> None:
    reading = read(Unreported(fake_api(1)), Plan(SPORT, ("player_receptions",), 40, 1), NOW)

    assert reading.credits == 2
    assert not reading.exact
    assert "Credits used: at most 2, of the 40 allowed." in render_text(
        Plan(SPORT, ("player_receptions",), 40, 1), reading, [], None
    )


def test_the_report_gives_the_miss_by_distance_and_the_credits_used() -> None:
    fake = fake_api(2)
    plan = Plan(SPORT, ("player_receptions",), 40, 2)

    text = run(fake.client(), plan, NOW)

    lines = text.splitlines()
    assert lines[:4] == [
        "Check of the fair chance estimated for a line with one side",
        "",
        f"Read 2 games of {SPORT}: 2 for player_receptions.",
        "Credits used: 4, of the 40 allowed.",
    ]
    assert "2 lines were estimated at one book and priced in full by another." in lines
    assert "  Under 5 points: no lines" in lines
    assert any(line.startswith("  10 to 20 points: 2 lines, missed by ") for line in lines)
    within = f"  Within the limit in use, {MAX_ESTIMATE_GAP:g} points: 2 lines, missed by "
    assert any(line.startswith(within) for line in lines)
    assert any(line.startswith("Taking nothing out of the price: 2 lines,") for line in lines)
    assert any(line.startswith("  player_receptions: 2 lines,") for line in lines)
    assert (
        "Books that price a line in full, against the other books' fair chance: no lines." in lines
    )
    assert lines[-2] == (
        f"The miss in use is {TYPICAL_ESTIMATE_MISS:g} points, from one game on 2026-12-11. "
        "A band of fewer than 20 lines says little."
    )
    assert lines[-1] == "The Odds API reported 496 credits left this month."


def test_the_report_says_when_there_was_nothing_to_check() -> None:
    fake = fake_api(2, readable=0)

    text = run(fake.client(), Plan(SPORT, ("player_receptions",), 40, 2), NOW)

    assert "2 listed games could not be read and were skipped." in text
    assert (
        "No line was estimated at one book and priced in full by another, so there was nothing "
        "to check."
    ) in text
    assert "Read 0 games" in text


def test_a_miss_reads_low_and_counts_one_line() -> None:
    reading = read(fake_api(0).client(), Plan(SPORT, ("player_receptions",), 40, 1), NOW)
    text = render_text(
        Plan(SPORT, ("player_receptions",), 40, 1), reading, [comparison(1.0, 0.45)], None
    )
    assert "  Under 5 points: 1 line, missed by 5.0 on average and ran 5.0 low" in text
    assert "\n1 line was estimated at one book and priced in full by another.\n" in text


def test_the_command_line_takes_prop_markets_and_whole_numbers() -> None:
    import argparse

    assert prop_market("player_points_alternate") == "player_points"
    assert prop_market(" player_points ") == "player_points"
    with pytest.raises(argparse.ArgumentTypeError, match="not a player prop market"):
        prop_market("h2h")
    assert at_least_one("3") == 3
    for text in ("0", "-2", "two"):
        with pytest.raises(argparse.ArgumentTypeError, match="whole number of 1 or more"):
            at_least_one(text)
