"""What correcting a bet changes, over made-up bets."""

from typing import Any

import pytest

from sportstools.bets.correction import differences, has_close, same_side, without_stale_close
from sportstools.bets.models import Bet
from tests.bets.builders import KICKOFF, NOW, bet
from tests.odds.fakes import EVENT_ID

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


def test_a_close_stays_when_only_the_capitals_of_the_player_s_name_change() -> None:
    before = bet(**(PROP | {"player": "quinn backer"}), **CLOSE)
    after = bet(**PROP, **CLOSE)

    assert without_stale_close(before, after) == after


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
