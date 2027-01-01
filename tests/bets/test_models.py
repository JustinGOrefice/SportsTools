from datetime import date, datetime, timedelta, timezone

import pytest
from pydantic import ValidationError

from sportstools.bets.models import Bet, entered, parse_moment, whole_cents
from sportstools.promos.models import PENNSYLVANIA
from tests.bets.builders import KICKOFF, PLACED, bet, settled


@pytest.mark.parametrize(
    "text",
    [
        "2026-12-13T13:00",
        "2026-12-13 13:00:00",
        "2026-12-13T13:00:00-05:00",
        "2026-12-13T18:00:00Z",
        "12/13/2026 13:00",
        "12/13/2026 1:00 PM",
        " 2026-12-13T13:00 ",
    ],
)
def test_a_time_is_read_in_eastern_time_unless_it_names_a_zone(text: str) -> None:
    assert parse_moment(text) == KICKOFF


@pytest.mark.parametrize(
    ("amount", "rounded"),
    [
        (8.699, 8.69),
        (-16.304, -16.31),
        # Each of these is whole cents that a float holds, or works out to, a hair off.
        (0.29, 0.29),
        (10 - 1.12, 8.88),
        (1.1 + 2.2, 3.3),
        (-5.1 - 10.95 - 13.95, -30.0),
        # Too large to count in cents.
        (1e307, 1e307),
        (-1e307, -1e307),
    ],
)
def test_an_amount_is_rounded_down_to_the_cent_and_whole_cents_stay(
    amount: float, rounded: float
) -> None:
    assert whole_cents(amount) == rounded


@pytest.mark.parametrize("value", ["2026-12-13", "12/13/2026", date(2026, 12, 13)])
def test_a_date_alone_is_the_start_of_that_day(value: object) -> None:
    assert parse_moment(value) == datetime(2026, 12, 13, tzinfo=PENNSYLVANIA)


def test_a_time_with_a_zone_keeps_it() -> None:
    pacific = datetime(2026, 12, 13, 10, 0, tzinfo=timezone(timedelta(hours=-8)))

    assert parse_moment(pacific) is pacific


def test_what_is_not_a_time_is_left_for_the_model_to_reject() -> None:
    assert parse_moment("next Sunday") == "next Sunday"
    with pytest.raises(ValidationError, match="placed"):
        bet(placed="next Sunday")


def test_an_open_bet_has_no_result_yet() -> None:
    open_bet = bet()

    assert open_bet.is_open
    assert open_bet.returned is None
    assert open_bet.profit is None
    assert open_bet.cash_staked == 20
    assert open_bet.counted_on == KICKOFF


def test_a_bet_without_a_kickoff_counts_from_when_it_was_placed() -> None:
    assert bet(kickoff=None).counted_on == PLACED


def test_a_winning_bet_returns_the_stake_and_the_profit() -> None:
    won = settled("won", odds=150, stake=40)

    assert won.price == 2.5
    assert won.returned == 100
    assert won.profit == 60
    assert won.counted_on == won.settled


def test_a_losing_bet_loses_the_stake() -> None:
    lost = settled("lost")

    assert lost.returned == 0
    assert lost.profit == -20


@pytest.mark.parametrize("result", ["push", "void"])
def test_a_push_or_a_void_returns_the_stake(result: str) -> None:
    returned = settled(result)

    assert returned.returned == 20
    assert returned.profit == 0


def test_a_bonus_bet_wins_the_profit_and_can_lose_nothing() -> None:
    won = settled("won", odds=150, stake=40, bonus_bet=True)
    lost = settled("lost", bonus_bet=True)
    pushed = settled("push", bonus_bet=True)

    assert won.cash_staked == 0
    assert (won.returned, won.profit) == (60, 60)
    assert (lost.returned, lost.profit) == (0, 0)
    assert (pushed.returned, pushed.profit) == (0, 0)


def test_a_payout_overrides_what_the_odds_would_pay() -> None:
    cashed_out = settled("cash_out", payout=14.5)
    boosted = settled("won", payout=45)

    assert cashed_out.profit == -5.5
    assert boosted.profit == 25


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"payout": 10}, "an open bet has no payout"),
        ({"settled": "2026-12-13"}, "an open bet has no payout"),
        ({"result": "cash_out"}, "a cashed-out bet needs its payout"),
        ({"result": "lost", "payout": 5}, "a lost bet pays nothing"),
        ({"closing_odds": -105}, "closing_odds and closing_seen go together"),
        ({"odds": 50}, "American odds"),
        ({"closing_odds": 0, "closing_seen": "2026-12-13"}, "American odds"),
        ({"stake": 0}, "greater than 0"),
        ({"book": "betrivers"}, "fanduel"),
        ({"closing_fair": 1.2}, "less than 1"),
        ({"unknown": 1}, "Extra inputs"),
        ({"player": "Quinn Backer"}, "a moneyline, a spread or a total is on a team"),
        ({"market": "h2h", "point": None, "player": "Quinn Backer"}, "is on a team"),
        ({"market": "alternate_totals", "player": "Quinn Backer"}, "is on a team"),
        ({"market": "alternate_spreads", "player": "Quinn Backer"}, "is on a team"),
        ({"market": "player_pass_yds", "player": ""}, "at least 1 character"),
        ({"boost_cap": 25}, "boost_cap caps a boost: give the boost too"),
        ({"boost": 0}, "greater than 0"),
        ({"boost": -10}, "greater than 0"),
        ({"boost": 5000}, "less than or equal to 1000"),
        ({"boost": 50, "boost_cap": 0}, "greater than 0"),
        ({"boost": "fifty"}, "valid number"),
    ],
)
def test_a_bet_that_does_not_add_up_is_rejected(changes: dict[str, object], message: str) -> None:
    with pytest.raises(ValidationError, match=message):
        bet(**changes)


PAST_THE_LIMIT = "are past the limit of -100,000 or \\+100,000, so they are taken to be a typo"


@pytest.mark.parametrize(
    ("odds", "shown"), [(-100_001, "-100,001"), (150_000, "\\+150,000"), (-1e18, "-1e\\+18")]
)
def test_odds_entered_past_the_limit_are_taken_to_be_a_typo(odds: float, shown: str) -> None:
    values = bet().model_dump() | {"odds": odds}

    with pytest.raises(ValidationError, match=f"odds of {shown} {PAST_THE_LIMIT}"):
        Bet.model_validate(values, context=entered("odds"))
    # A bet in the log already is read whatever its odds.
    logged = Bet.model_validate(values)
    assert logged.odds == odds


@pytest.mark.parametrize("odds", [-100_000, 100_000, -110, 150])
def test_odds_entered_up_to_the_limit_are_taken(odds: float) -> None:
    values = bet().model_dump() | {"odds": odds}

    typed = Bet.model_validate(values, context=entered("odds"))

    assert typed.odds == odds


def test_a_lost_bet_may_say_it_paid_nothing() -> None:
    assert settled("lost", payout=0).profit == -20


def test_a_book_and_a_result_are_read_as_a_spreadsheet_writes_them() -> None:
    written = bet(book=" FanDuel ", result="Cash out", payout=12, settled=KICKOFF)

    assert (written.book, written.result) == ("fanduel", "cash_out")
    assert bet(book="BetMGM").book == "betmgm"
    assert bet(book="DRAFTKINGS", result="Cash-Out", payout=12).result == "cash_out"
    with pytest.raises(ValidationError):
        bet(book="another book")


def test_a_prop_names_its_player() -> None:
    prop = bet(market="player_pass_yds", selection="Over", point=250.5, player=" Quinn Backer ")

    assert prop.player == "Quinn Backer"
    assert bet().player is None


def test_a_parlay_names_no_player_of_its_own() -> None:
    parlay = {"market": "parlay", "selection": "Chiefs and Lions", "point": None, "leg_count": 2}

    # Each leg names its player as it is matched, so the parlay's own would only read as if
    # the bet were on him.
    with pytest.raises(ValidationError, match="a parlay has no player of its own"):
        bet(**parlay, event_id=None, player="Quinn Backer")
    assert bet(**parlay, event_id=None).player is None


def test_a_profit_boost_adds_to_what_a_win_pays_beyond_the_stake() -> None:
    plain = bet(market="h2h", point=None, odds=150, stake=20)
    boosted = bet(market="h2h", point=None, odds=150, stake=20, boost=50)

    assert plain.to_win == 30
    assert plain.boost_extra == 0
    assert boosted.boost_extra == 15
    assert boosted.to_win == 45
    # The listed price stays as it was. The boosted price is what a win pays at.
    assert boosted.price == 2.5
    assert boosted.boosted_price == 3.25


def test_a_boost_s_cap_limits_the_extra_winnings() -> None:
    capped = bet(market="h2h", point=None, odds=150, stake=100, boost=50, boost_cap=25)
    under = bet(market="h2h", point=None, odds=150, stake=20, boost=50, boost_cap=25)

    assert capped.boost_extra == 25
    assert capped.to_win == 175
    assert capped.boosted_price == 2.75
    assert under.boost_extra == 15


def test_a_boosted_bet_that_wins_pays_the_boosted_profit_without_a_payout() -> None:
    won = settled("won", odds=-110, stake=22, boost=25)

    assert won.returned == pytest.approx(22 + 20 * 1.25)
    assert won.profit == pytest.approx(25)


def test_a_boost_does_not_change_a_bet_that_did_not_win() -> None:
    assert settled("lost", boost=50).profit == -20
    assert settled("push", boost=50).profit == 0
    assert settled("cash_out", boost=50, payout=30).profit == 10


def test_a_boosted_bonus_bet_wins_the_boosted_profit() -> None:
    won = settled("won", odds=150, stake=40, bonus_bet=True, boost=50)

    assert (won.returned, won.profit) == (90, 90)


def test_a_payout_overrides_a_boost_too() -> None:
    assert settled("won", odds=150, stake=20, boost=50, payout=60).profit == 40


@pytest.mark.parametrize("typed", ["50", "50%", " 50 % ", 50])
def test_a_boost_is_read_with_or_without_its_percent_sign(typed: object) -> None:
    assert bet(boost=typed).boost == 50


LEG = {
    "event": "Dallas Cowboys at Kansas City Chiefs",
    "event_id": "0123456789abcdef0123456789abcdef",
    "kickoff": KICKOFF,
    "market": "h2h",
    "selection": "Kansas City Chiefs",
}
PARLAY = {"market": "Parlay", "selection": "Chiefs and Lions", "point": None, "odds": 264}


def test_a_parlay_keeps_its_legs_and_how_many_it_has() -> None:
    parlay = bet(**PARLAY, leg_count=2, legs=[LEG])

    assert parlay.is_parlay
    assert parlay.legs[0].selection == "Kansas City Chiefs"
    assert not bet().is_parlay


def test_a_parlay_s_leg_names_its_sport_only_when_it_is_another() -> None:
    parlay = bet(**PARLAY, leg_count=2, legs=[LEG, LEG | {"sport": "basketball_nba"}])

    assert [leg.sport for leg in parlay.legs] == [None, "basketball_nba"]


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"leg_count": 2}, "only a bet logged with the market parlay has legs"),
        ({"legs": [LEG]}, "only a bet logged with the market parlay has legs"),
        (PARLAY | {"legs": [LEG]}, "needs leg_count"),
        (PARLAY | {"leg_count": 1}, "greater than or equal to 2"),
        (PARLAY | {"leg_count": 2, "legs": [LEG] * 3}, "more are logged"),
        (PARLAY | {"leg_count": 2, "legs": [LEG | {"odds": 5}]}, "extra"),
        (PARLAY | {"leg_count": 2, "legs": [LEG | {"closing_odds": -110}]}, "closing_seen"),
        (PARLAY | {"leg_count": 2, "legs": [LEG | {"player": "Quinn Backer"}]}, "is on a team"),
        (
            PARLAY
            | {
                "leg_count": 2,
                "legs": [LEG | {"market": "alternate_totals", "player": "Quinn Backer"}],
            },
            "is on a team",
        ),
        (PARLAY | {"leg_count": 2, "legs": "not json"}, "legs is a JSON list"),
    ],
)
def test_a_parlay_that_does_not_add_up_is_rejected(
    changes: dict[str, object], message: str
) -> None:
    with pytest.raises(ValidationError, match=message):
        bet(**changes)


def test_only_the_odds_named_as_entered_are_held_to_the_limit() -> None:
    leg = LEG | {"closing_odds": 200_000, "closing_seen": KICKOFF}
    values = bet(**PARLAY, leg_count=2).model_dump() | {"legs": [leg]}

    typed = Bet.model_validate(values, context=entered("odds"))
    with pytest.raises(ValidationError, match=f"odds of \\+200,000 {PAST_THE_LIMIT}") as caught:
        Bet.model_validate(values, context=entered("odds", "closing_odds"))
    issues = caught.value.errors()

    assert typed.legs[0].closing_odds == 200_000
    assert [issue["loc"] for issue in issues] == [("legs", 0, "closing_odds")]
