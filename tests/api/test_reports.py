"""How report lines become the outline a page shows, and what a page says of its prices."""

from datetime import UTC, datetime, timedelta

from sportstools.api.reports import (
    NO_KEY,
    NOT_READ,
    NOTHING_TO_READ,
    REUSED,
    PriceState,
    cards,
    outline,
    prices_out,
)

NOW = datetime(2026, 12, 10, 21, 0, tzinfo=UTC)


def test_an_outline_keeps_the_lines_under_the_line_they_are_indented_beneath() -> None:
    items = outline(["First", "  under the first", "    deeper", "Second"])

    assert [item.model_dump() for item in items] == [
        {
            "text": "First",
            "items": [{"text": "under the first", "items": [{"text": "deeper", "items": []}]}],
        },
        {"text": "Second", "items": []},
    ]


def test_cards_make_each_section_one_item_whatever_starts_at_its_margin() -> None:
    items = cards(["First\n  under the first\nAt the margin", "Second", ""])

    assert [item.model_dump() for item in items] == [
        {
            "text": "First",
            "items": [
                {"text": "under the first", "items": []},
                {"text": "At the margin", "items": []},
            ],
        },
        {"text": "Second", "items": []},
        {"text": "", "items": []},
    ]


def test_prices_not_read_yet_say_what_a_read_costs() -> None:
    prices = prices_out(PriceState(read_at=None, cost=2, key_set=True, usage=None), NOW)

    assert (prices.read, prices.can_read, prices.credits) == (False, True, 2)
    assert prices.lines == [NOT_READ, "A new read costs 2 credits of The Odds API."]


def test_prices_not_read_yet_say_what_each_game_of_player_props_adds() -> None:
    state = PriceState(read_at=None, cost=3, key_set=True, usage=None, per_game=2)

    prices = prices_out(state, NOW)

    assert (prices.credits, prices.per_game) == (3, 2)
    assert prices.lines[-1] == (
        "A new read costs 3 credits of The Odds API, and up to 2 credits more for each game "
        "whose player props or alternate lines are read. The games are counted once their "
        "list is read, which is free and comes with the first read."
    )


def test_prices_say_how_long_ago_they_were_read_and_what_is_left() -> None:
    read_at = NOW - timedelta(minutes=42)

    prices = prices_out(PriceState(read_at=read_at, cost=1, key_set=True, usage=None), NOW)

    assert prices.read is True
    assert prices.lines[0] == (
        "Prices read 42 min ago, at Thu Dec 10, 8:18 PM UTC. "
        "Each price below says how long ago it was seen at its book."
    )
    assert prices.lines[-1] == "A new read costs 1 credit of The Odds API."


def test_prices_read_a_moment_ago_are_reused_at_no_cost() -> None:
    state = PriceState(read_at=NOW - timedelta(minutes=2), cost=0, key_set=True, usage=None)

    prices = prices_out(state, NOW)

    assert (prices.can_read, prices.credits) == (True, 0)
    assert prices.lines[-1] == REUSED


def test_without_a_key_prices_cannot_be_read() -> None:
    prices = prices_out(PriceState(read_at=None, cost=1, key_set=False, usage=None), NOW)

    assert prices.can_read is False
    assert NO_KEY in prices.lines


def test_with_nothing_to_price_there_is_no_read_to_make() -> None:
    prices = prices_out(
        PriceState(read_at=None, cost=0, key_set=True, usage=None, needed=False), NOW
    )

    assert prices.can_read is False
    assert prices.lines == [NOTHING_TO_READ]
