"""What correcting a bet changes, over made-up bets."""

from datetime import timedelta
from typing import Any

import pytest

from sportstools.bets.closing import Target, capture, closing_value, line_gain
from sportstools.bets.correction import differences, has_close, same_side, without_stale_close
from sportstools.bets.models import Bet
from sportstools.odds.models import Market
from tests.bets.builders import KICKOFF, NOW, bet
from tests.odds.fakes import EVENT_ID
from tests.promos.builders import book, event, spread, total

CLOSE = {"closing_odds": -115, "closing_point": -6.5, "closing_fair": 0.51, "closing_seen": NOW}
PROP = {"market": "player_pass_yds", "selection": "Over", "point": 250.5, "player": "Quinn Backer"}


def parlay(**overrides: Any) -> Bet:
    """A two-leg parlay whose first leg has its closing price."""
    leg = {"event": "A game", "event_id": EVENT_ID, "kickoff": KICKOFF, "market": "h2h"}
    legs = [
        leg | {"selection": "Chiefs", "closing_odds": -120, "closing_seen": NOW},
        leg | {"selection": "Lions", "event_id": "another"},
    ]
    values = {"market": "parlay", "selection": "Two teams", "point": None, "event_id": None}
    return bet(**(values | {"leg_count": 2, "legs": legs} | overrides))


@pytest.mark.parametrize(
    "change",
    [
        {"odds": 150},
        {"stake": 5, "bonus_bet": True},
        {"boost": 50, "boost_cap": 10},
        {"placed": NOW},
        {"notes": "Made up"},
        {"selection": "KANSAS CITY CHIEFS"},
        # A main spread's price is read for its side whatever its line.
        {"point": -3.5, "odds": 150},
    ],
)
def test_a_close_stays_with_a_bet_on_the_side_it_was_read_for(change: dict[str, Any]) -> None:
    before = bet(**CLOSE)
    after = Bet.model_validate(before.model_dump() | change)

    kept = without_stale_close(before, after)

    assert same_side(before, after)
    assert kept == after
    assert has_close(kept)


@pytest.mark.parametrize(
    "change",
    [{"book": "draftkings"}, {"selection": "Under"}, {"point": 245.5}, {"player": "Other Backer"}],
)
def test_a_close_goes_once_the_bet_is_on_another_side(change: dict[str, Any]) -> None:
    before = bet(**PROP, **(CLOSE | {"closing_point": 250.5}))
    after = Bet.model_validate(before.model_dump() | change)

    cleared = without_stale_close(before, after)

    assert not same_side(before, after)
    assert has_close(after)
    assert not has_close(cleared)
    # Nothing of the price is left, and the rest of the bet is as it was corrected.
    assert cleared == bet(**(PROP | change))


def read(pick: Bet, *markets: Market) -> Bet:
    """The bet with the closing price a read of the made-up game at FanDuel gives it, two
    minutes before now. The game's teams are named Home Team and Away Team."""
    seen = NOW - timedelta(minutes=2)
    game = event(book("fanduel", *markets), event_id=EVENT_ID, kickoff=KICKOFF, fetched_at=seen)
    (target,) = capture([pick], [Target(pick)], [game], NOW).captured
    return target.bet


@pytest.mark.parametrize(
    ("logged", "market", "line"),
    [
        ({"selection": "Home Team", "point": -6.5}, spread(-105, -115, -7), -3.5),
        ({"market": "totals", "selection": "Over", "point": 4.5}, total(-110, -110, 45.5), 44.5),
    ],
    ids=["spread", "total"],
)
def test_a_main_line_corrected_keeps_the_close_a_read_at_the_new_line_would_give(
    logged: dict[str, Any], market: Market, line: float
) -> None:
    before = read(bet(**logged), market)
    after = Bet.model_validate(before.model_dump() | {"point": line})

    kept = without_stale_close(before, after)
    again = read(bet(**(logged | {"point": line})), market)

    # The book lists one line for each side, read whatever the bet's line.
    assert same_side(before, after)
    assert kept == after == again
    assert closing_value(kept) == closing_value(again)
    assert closing_value(kept) is not None
    # What the line gained on the close is worked out from the line as corrected.
    assert line_gain(kept) != line_gain(before)


@pytest.mark.parametrize(
    ("logged", "line"),
    [
        ({"market": "alternate_spreads", "selection": "Home Team", "point": -10.5}, -9.5),
        ({"market": "alternate_totals", "selection": "Over", "point": 52.5}, 51.5),
        (PROP, 249.5),
    ],
    ids=["alternate spread", "alternate total", "prop"],
)
def test_a_line_corrected_clears_the_close_where_it_is_read_at_the_bet_s_line(
    logged: dict[str, Any], line: float
) -> None:
    before = bet(**logged, **(CLOSE | {"closing_point": logged["point"]}))
    after = Bet.model_validate(before.model_dump() | {"point": line})

    cleared = without_stale_close(before, after)

    assert not same_side(before, after)
    assert not has_close(cleared)
    assert cleared == bet(**(logged | {"point": line}))


@pytest.mark.parametrize(
    "change",
    [{"book": "draftkings", "point": -3.5}, {"selection": "Dallas Cowboys", "point": 6.5}],
)
def test_a_main_line_s_close_goes_with_its_book_or_side_whatever_its_line(
    change: dict[str, Any],
) -> None:
    before = bet(**CLOSE)
    after = Bet.model_validate(before.model_dump() | change)

    assert not same_side(before, after)
    assert not has_close(without_stale_close(before, after))


@pytest.mark.parametrize(
    ("was", "now", "stays"),
    [
        ("quinn backer", "Quinn Backer", True),
        ("Quinn Backer Jr", "Quinn Backer Jr.", True),
        # It can be another player, such as his father.
        ("Quinn Backer", "Quinn Backer Jr.", False),
        # Names with no plain letter in them are still told apart.
        ("李明", "王芳", False),
    ],
)
def test_a_close_stays_when_only_the_writing_of_the_player_s_name_changes(
    was: str, now: str, stays: bool
) -> None:
    before = bet(**(PROP | {"player": was}), **CLOSE)
    after = bet(**(PROP | {"player": now}), **CLOSE)

    assert has_close(without_stale_close(before, after)) is stays


def test_a_parlay_s_legs_keep_their_closes_unless_its_book_changes() -> None:
    before = parlay()
    renamed = parlay(selection="Chiefs and Lions")
    moved = parlay(book="draftkings")

    cleared = without_stale_close(before, moved)

    assert without_stale_close(before, renamed) == renamed
    assert (has_close(renamed), has_close(cleared)) == (True, False)
    assert [leg.selection for leg in cleared.legs] == ["Chiefs", "Lions"]
    assert [leg.closing_seen for leg in cleared.legs] == [None, None]


def test_only_the_details_that_changed_are_told_apart() -> None:
    before = bet()

    changed = differences(before, bet(point=6.5, selection="Dallas Cowboys"), NOW)

    assert differences(before, bet(), NOW) == []
    # A spread's line has its sign, and a total's has none.
    assert changed == [
        "Pick: Dallas Cowboys, in place of Kansas City Chiefs.",
        "Line: +6.5, in place of -6.5.",
    ]
    total = {"market": "totals", "selection": "Over"}
    assert differences(bet(**total, point=44.5), bet(**total, point=47), NOW) == [
        "Line: 47, in place of 44.5."
    ]


def test_a_time_corrected_by_its_seconds_alone_shows_them() -> None:
    before = bet(placed=bet().placed.replace(second=42))

    assert differences(before, bet(), NOW) == [
        "Placed: Thu Dec 10, 4:00 PM EST, in place of Thu Dec 10, 4:00 PM EST (16:00:42)."
    ]
