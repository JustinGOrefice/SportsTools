"""Which open bets are still to be matched to their games, and what matching each asks for,
and which still need their player named.

The web app puts a form under each such bet, and no other. All the bets are made up.
"""

from datetime import timedelta
from typing import Any

import pytest

from sportstools.bets.closing import capturable, legs_to_match, targets
from sportstools.bets.commands import ToMatch, player_to_name, to_match
from sportstools.bets.models import Bet
from sportstools.odds.the_odds_api import NFL
from tests.bets.builders import GAME, KICKOFF, NOW, bet, settled
from tests.odds.fakes import EVENT_ID, OTHER_EVENT_ID

# A bet logged in the owner's own words, before its game kicks off.
OWN_WORDS: dict[str, Any] = {"event": "Sunday's early game", "event_id": None}


def leg(**overrides: Any) -> dict[str, Any]:
    """A leg matched to the made-up game, which kicks off half an hour after NOW."""
    values: dict[str, Any] = {
        "event": GAME,
        "event_id": EVENT_ID,
        "kickoff": KICKOFF,
        "market": "h2h",
        "selection": "Kansas City Chiefs",
    }
    return values | overrides


def parlay(*legs: dict[str, Any], count: int | None = 3, **overrides: Any) -> Bet:
    values: dict[str, Any] = {
        "event": "Three-leg parlay",
        "event_id": None,
        "kickoff": None,
        "market": "parlay",
        "selection": "Three legs",
        "point": None,
        "odds": 595,
        "leg_count": count,
        "legs": list(legs),
    }
    return bet(**(values | overrides))


@pytest.mark.parametrize(
    ("overrides", "needed"),
    [
        ({}, ToMatch()),
        ({"point": None}, ToMatch(line=True)),
        ({"market": "alternate_spreads"}, ToMatch()),
        ({"market": "alternate_totals", "selection": "over", "point": None}, ToMatch(line=True)),
        ({"market": "h2h", "selection": "Chiefs", "point": None}, ToMatch()),
        (
            {"market": "player_pass_yds", "selection": "over", "point": None},
            ToMatch(line=True, player=True),
        ),
        ({"market": "player_pass_yds", "selection": "over", "player": "Quinn Backer"}, ToMatch()),
        # A yes on a player has no line.
        ({"market": "player_anytime_td", "selection": "Yes", "point": None}, ToMatch(player=True)),
        # Its game is not known, so it is not known to have kicked off.
        ({"kickoff": None}, ToMatch()),
    ],
)
def test_a_bet_in_your_own_words_asks_for_its_game_and_what_else_a_close_needs(
    overrides: dict[str, Any], needed: ToMatch
) -> None:
    assert to_match(bet(**(OWN_WORDS | overrides)), NOW) == needed


@pytest.mark.parametrize(
    "unmatchable",
    [
        # Matched already.
        bet(),
        settled("won", **OWN_WORDS),
        # Its game has kicked off, so its closing price can no longer be read.
        bet(**OWN_WORDS, kickoff=NOW),
        # No closing price is read for a market other than the three or a prop by its key.
        bet(**OWN_WORDS, market="Futures", selection="Chiefs", point=None),
        bet(**OWN_WORDS, market="Passing yards", selection="over", player="Quinn Backer"),
        bet(**OWN_WORDS, market="Passing yards", selection="over"),
    ],
)
def test_a_bet_that_matching_would_give_no_close_is_not_offered_it(unmatchable: Bet) -> None:
    assert to_match(unmatchable, NOW) is None


def test_a_parlay_asks_for_its_next_leg_and_for_its_count_when_it_has_none() -> None:
    assert to_match(parlay(count=None), NOW) == ToMatch(leg=1, sport=NFL)
    assert to_match(parlay(), NOW) == ToMatch(leg=1, legs=3, sport=NFL)
    assert to_match(parlay(leg()), NOW) == ToMatch(leg=2, legs=3, sport=NFL)
    # The leg is in the parlay's sport unless it is given one of its own.
    hoops = parlay(sport="basketball_nba")
    assert to_match(hoops, NOW) == ToMatch(leg=1, legs=3, sport="basketball_nba")


@pytest.mark.parametrize(
    "legs",
    [
        # Two legs on one game: a book prices a same-game parlay as a whole.
        [leg(), leg(market="totals", selection="Over", point=44.5)],
        # A leg's game kicked off with no close read for it.
        [leg(), leg(event_id=OTHER_EVENT_ID, kickoff=NOW - timedelta(minutes=1))],
    ],
    ids=["two legs on one game", "a leg's game started unread"],
)
def test_a_parlay_that_gets_no_close_is_still_asked_for_its_other_legs(
    legs: list[dict[str, Any]],
) -> None:
    held = parlay(*legs)

    # No close is read for it, but its last leg says which other game it counts on.
    assert targets(held, NOW) == []
    assert not capturable(held)
    assert legs_to_match(held)
    assert to_match(held, NOW) == ToMatch(leg=3, legs=3, sport=NFL)


def test_a_parlay_with_every_leg_in_or_settled_is_not_offered_a_leg() -> None:
    other = leg(event_id=OTHER_EVENT_ID, selection="Detroit Lions")
    total = leg(market="totals", selection="Over", point=44.5)
    unmatchable = [
        parlay(leg(), other, leg(event_id="third-game"), count=3),
        parlay(leg(), total, other, count=3),
        parlay(result="lost", settled=KICKOFF + timedelta(hours=3)),
    ]

    for each in unmatchable:
        assert to_match(each, NOW) is None
        assert not legs_to_match(each)
    # A bet of its own has no legs.
    assert not legs_to_match(bet(**OWN_WORDS))


# A prop on the made-up game's quarterback, matched to its game with its line.
PROP: dict[str, Any] = {"market": "player_pass_yds", "selection": "Over", "point": 250.5}


def test_a_prop_matched_without_its_player_is_asked_for_it() -> None:
    assert player_to_name(bet(**PROP), NOW)
    # A yes on a player has no line, and needs its player all the same.
    assert player_to_name(bet(**(PROP | {"selection": "Yes", "point": None})), NOW)


@pytest.mark.parametrize(
    "named",
    [
        bet(**PROP, player="Quinn Backer"),
        # Not matched yet: the player is named as it is matched.
        bet(**PROP, **OWN_WORDS),
        # A bet on a team, which has no player.
        bet(),
        # Its game has kicked off, so its closing price can no longer be read.
        bet(**PROP, kickoff=NOW),
        settled("won", **PROP),
        parlay(leg()),
    ],
)
def test_a_bet_whose_player_would_give_it_no_close_is_not_asked_for_one(named: Bet) -> None:
    assert not player_to_name(named, NOW)
