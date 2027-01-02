from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from sportstools.bets.bankroll import BankrollRules, standing
from sportstools.odds.models import BookOdds, Event, Market, Outcome, Usage
from sportstools.odds.pa_markets import PaMarkets
from sportstools.odds.the_odds_api import NFL
from sportstools.promos.early_win import lead_and_lose
from sportstools.promos.legs import Leg
from sportstools.promos.models import AnyPromotion
from sportstools.promos.optimizer import recommend
from sportstools.promos.report import (
    EARLY_WIN_FEW_MEASURED,
    EARLY_WIN_LONG_UNDERDOG,
    EARLY_WIN_NOTE,
    NOTES,
    PromoReport,
    age,
    american,
    describe,
    game,
    kept_under,
    limits,
    money,
    pick,
    render_list,
    render_text,
    when,
)
from tests.promos.builders import (
    KICKOFF,
    NOW,
    UPDATED,
    at_two,
    book,
    event,
    moneyline,
    points,
    promotion,
    total,
    with_draw,
)

EASTERN = ZoneInfo("America/New_York")
LOCAL_NOW = NOW.astimezone(EASTERN)


def games() -> list[Event]:
    return [
        event(book("fanduel", moneyline(-400, 310)), book("draftkings", moneyline(-380, 300))),
        event(
            book("fanduel", moneyline(-150, 125)),
            book("draftkings", moneyline(-145, 120)),
            event_id="game-2",
            home_team="Third Team",
            away_team="Fourth Team",
            kickoff=KICKOFF + timedelta(hours=3, minutes=25),
        ),
    ]


def report(
    *promotions: AnyPromotion,
    slate: list[Event] | None = None,
    rules: BankrollRules | None = None,
) -> str:
    """The report for the promotions. With `rules`, an empty bet log stands behind them."""
    events = {NFL: games() if slate is None else slate}
    where = standing(rules, [], LOCAL_NOW) if rules else None
    found = recommend(promotions, events, LOCAL_NOW)
    return render_text(PromoReport(LOCAL_NOW, found, standing=where))


def test_money() -> None:
    assert money(17.598) == "$17.60"
    assert money(1234.5) == "$1,234.50"
    assert money(-1.2) == "-$1.20"
    assert money(0.0) == "$0.00"


def test_american() -> None:
    assert american(4.1) == "+310"
    assert american(1.25) == "-400"
    assert american(2.0) == "+100"


def test_when_shows_a_time_in_the_zone_asked_for() -> None:
    moment = datetime(2026, 12, 13, 18, 0, tzinfo=UTC)

    assert when(moment, EASTERN) == "Sun Dec 13, 1:00 PM EST"
    assert when(moment, UTC) == "Sun Dec 13, 6:00 PM UTC"
    assert when(datetime(2026, 12, 14, 5, 5, tzinfo=UTC), EASTERN) == "Mon Dec 14, 12:05 AM EST"
    assert when(datetime(2026, 7, 4, 16, 30, tzinfo=UTC), EASTERN) == "Sat Jul 4, 12:30 PM EDT"


def test_a_time_in_another_year_than_now_carries_its_year() -> None:
    far_off = datetime(2030, 1, 7, 4, 59, tzinfo=UTC)

    assert when(far_off, EASTERN) == "Sun Jan 6, 11:59 PM EST"
    assert when(far_off, EASTERN, LOCAL_NOW) == "Sun Jan 6 2030, 11:59 PM EST"
    assert when(KICKOFF, EASTERN, LOCAL_NOW) == when(KICKOFF, EASTERN)
    # The year is judged in the zone shown: 03:00 UTC on New Year's Day is still 2026 there.
    assert when(datetime(2027, 1, 1, 3, tzinfo=UTC), EASTERN, LOCAL_NOW) == (
        "Thu Dec 31, 10:00 PM EST"
    )


@pytest.mark.parametrize(
    ("elapsed", "text"),
    [
        (timedelta(seconds=40), "under a minute"),
        (timedelta(seconds=-5), "under a minute"),
        (timedelta(minutes=12, seconds=59), "12 min"),
        (timedelta(hours=3, minutes=5), "3 h 5 min"),
        (timedelta(days=2, hours=4, minutes=30), "2 d 4 h"),
    ],
)
def test_age(elapsed: timedelta, text: str) -> None:
    assert age(elapsed) == text


def leg(market: str, outcome: Outcome, book_key: str = "fanduel") -> Leg:
    (recommendation,) = recommend(
        [promotion("bonus_bet", amount=5, book=book_key)],
        {NFL: [event(book(book_key, Market(market, UPDATED, (outcome, Outcome("Other", 2.0)))))]},
        NOW,
    )
    assert recommendation.unhedged is not None
    return recommendation.unhedged.legs[0]


def test_pick_reads_a_bet_out() -> None:
    assert pick(leg("h2h", Outcome("Home Team", 4.1))) == "Home Team moneyline +310 at FanDuel"
    assert pick(leg("h2h", Outcome("Home Team", 4.1), "draftkings")).endswith("at DraftKings")


def test_pick_shows_a_line() -> None:
    (spread_bet, total_bet) = (
        Leg(event(), "fanduel", "spreads", Outcome("Home Team", 1.91, 3.5), UPDATED, chance)
        for chance in [leg("h2h", Outcome("Home Team", 4.1)).chance] * 2
    )
    total_bet = Leg(
        event(), "fanduel", "totals", Outcome("Over", 1.91, 44.5), UPDATED, total_bet.chance
    )
    prop = Leg(
        event(),
        "betrivers",
        "player_pass_yds",
        Outcome("Over", 1.87, 251.5, "Quinn Backer"),
        UPDATED,
        total_bet.chance,
    )
    yes = Leg(event(), "fanduel", "player_anytime_td", Outcome("Yes", 2.5), UPDATED, prop.chance)

    assert pick(spread_bet) == "Home Team +3.5 -110 at FanDuel"
    assert pick(total_bet) == "Over 44.5 -110 at FanDuel"
    assert pick(prop) == "Quinn Backer: Over 251.5 -115 at betrivers"
    assert pick(yes) == "Yes +150 at FanDuel"
    # An alternate spread is signed as the main one is, and an alternate total is not.
    getting = replace(
        spread_bet, market="alternate_spreads", outcome=Outcome("Away Team", 1.5, 7.5)
    )
    giving = replace(getting, outcome=Outcome("Home Team", 2.6, -7.5))
    over = replace(total_bet, market="alternate_totals", outcome=Outcome("Over", 3.0, 52.5))
    assert pick(getting) == "Away Team +7.5 -200 at FanDuel"
    assert pick(giving) == "Home Team -7.5 +160 at FanDuel"
    assert pick(over) == "Over 52.5 +200 at FanDuel"


def test_game_names_the_teams_and_the_kickoff() -> None:
    known = leg("h2h", Outcome("Home Team", 4.1))
    unknown = Leg(
        event(home_team=None, away_team=None),
        "fanduel",
        "h2h",
        known.outcome,
        UPDATED,
        known.chance,
    )

    assert game(known, EASTERN) == "Away Team at Home Team, Sun Dec 13, 1:00 PM EST"
    assert game(unknown, EASTERN) == "Away team at home team, Sun Dec 13, 1:00 PM EST"


@pytest.mark.parametrize(
    ("entry", "text"),
    [
        (promotion("bonus_bet", amount=25), "FanDuel bonus bet of $25.00"),
        (
            promotion("profit_boost", boost=30, max_stake=50, book="draftkings"),
            "DraftKings 30% profit boost, stake up to $50.00",
        ),
        (
            promotion("profit_boost", boost=33.5, max_stake=50, max_extra=100),
            "FanDuel 33.5% profit boost, stake up to $50.00, extra winnings up to $100.00",
        ),
        (
            promotion("no_sweat", max_stake=100),
            "FanDuel no-sweat bet up to $100.00, 100% back in bonus bets (counted at 70% of "
            "face value) if it loses",
        ),
        (
            promotion("no_sweat", max_stake=100, refund=50, refund_as="cash"),
            "FanDuel no-sweat bet up to $100.00, 50% back in cash if it loses",
        ),
        (
            promotion("deposit_match", amount=100, playthrough=10),
            "FanDuel deposit match: $100.00 bonus once $1,000.00 has been wagered",
        ),
        (
            promotion("bet_and_get", stake=5, bonus=150, bonus_bet_value=65),
            "FanDuel bet $5.00, get $150.00 in bonus bets (counted at 65% of face value)",
        ),
        (
            promotion("bet_and_get", stake=5, bonus=150, requires_win=True),
            "FanDuel bet $5.00, get $150.00 in bonus bets (counted at 70% of face value), only "
            "if the bet wins",
        ),
        (
            promotion("bet_and_get", stake=50, reward="a month of a magazine", reward_value=8),
            "FanDuel bet $50.00, get a month of a magazine (not a bonus bet), counted at "
            "$8.00, your own value for it",
        ),
        (
            promotion("bet_and_get", stake=100, bonus=25, over_several_bets=True),
            "FanDuel wager $100.00 over one bet or more, get $25.00 in bonus bets (counted at "
            "70% of face value)",
        ),
        (
            promotion("parlay_boost", boost=25, legs=3, max_stake=25, max_extra=50),
            "FanDuel 25% boost on a parlay of 3 legs, stake up to $25.00, extra winnings up "
            "to $50.00",
        ),
        (
            promotion("parlay_boost", boost_by_legs={2: 5, 3: 10, 4: 20}, max_stake=10),
            "FanDuel parlay boost that grows with the legs: 5% on 2 legs, 10% on 3, 20% on 4 "
            "or more, stake up to $10.00",
        ),
        (
            promotion("parlay_boost", boost_by_legs={3: 15}, max_stake=10, max_extra=100),
            "FanDuel parlay boost that grows with the legs: 15% on 3 or more legs, stake up to "
            "$10.00, extra winnings up to $100.00",
        ),
        (
            promotion("parlay_boost", boost=25, min_legs=3, max_stake=10),
            "FanDuel 25% boost on a parlay of 3 legs or more, stake up to $10.00",
        ),
        (
            promotion("profit_boost", boost=25, max_stake=10, parlays=True),
            "FanDuel 25% profit boost on a single or a parlay, stake up to $10.00",
        ),
        (
            promotion("parlay_insurance", legs=4, max_stake=25),
            "FanDuel insurance on a parlay of 4 legs, stake up to $25.00, 100% back in bonus "
            "bets (counted at 70% of face value) if exactly one leg loses",
        ),
        (
            promotion("early_win", margin=10, max_stake=25),
            "FanDuel Early Win: a moneyline paid as a win once its team leads by 10 points, "
            "stake up to $25.00",
        ),
        (
            promotion("early_win", margin=20, max_stake=50, book="draftkings"),
            "DraftKings Early Win: a moneyline paid as a win once its team leads by 20 points, "
            "stake up to $50.00",
        ),
    ],
)
def test_describe(entry: AnyPromotion, text: str) -> None:
    assert describe(entry) == text


def test_limits_list_a_kickoff_window_and_more_than_one_sport() -> None:
    first, last = date(2026, 12, 11), date(2026, 12, 12)
    days = promotion("bonus_bet", amount=5, kickoff_from=first, kickoff_to=last)
    until = promotion("bonus_bet", amount=5, kickoff_to=datetime(2026, 12, 13, 3, tzinfo=EASTERN))
    after = promotion("bonus_bet", amount=5, kickoff_from=date(2026, 12, 19))
    combat = promotion("bonus_bet", amount=5, sport=["mma_mixed_martial_arts", "boxing_boxing"])
    hockey = promotion("bonus_bet", amount=5, sport="icehockey_nhl")

    assert limits(days) == ["games that kick off from Fri Dec 11 to Sat Dec 12"]
    one_day = promotion("bonus_bet", amount=5, kickoff_from=last, kickoff_to=last)
    assert limits(one_day) == ["games that kick off on Sat Dec 12"]
    assert limits(until) == ["games that kick off by Sun Dec 13, 3:00 AM EST"]
    assert limits(after) == ["games that kick off from Sat Dec 19"]
    assert limits(combat) == ["sports: mma_mixed_martial_arts, boxing_boxing"]
    # One sport is shown too when it is not the NFL, the kind's own.
    assert limits(hockey) == ["sport: icehockey_nhl"]


def test_limits_lists_only_what_was_entered() -> None:
    plain = promotion("bonus_bet", amount=25)
    limited = promotion(
        "parlay_boost",
        boost=25,
        legs=3,
        max_stake=25,
        min_odds=-200,
        max_odds=400,
        min_leg_odds=-300,
        markets=["h2h"],
        games=["Home", "Third"],
    )

    assert limits(plain) == []
    assert limits(limited) == [
        "the whole parlay at -200 or longer",
        "the whole parlay at +400 or shorter",
        "each leg -300 or longer",
        "markets: h2h",
        "games with: Home, Third",
    ]


def test_limits_say_a_parlay_s_odds_are_its_whole_price_and_which_parlays_it_takes() -> None:
    same_game = promotion(
        "parlay_boost", boost=30, min_legs=3, max_stake=10, parlay_type="same_game"
    )
    across = promotion("parlay_boost", boost=30, legs=3, max_stake=10, parlay_type="across_games")
    either = promotion("profit_boost", boost=25, max_stake=10, min_odds=-200, parlays=True)
    single = promotion("profit_boost", boost=25, max_stake=10, min_odds=-200)
    several = promotion(
        "parlay_boost",
        book="draftkings",
        boost=25,
        min_legs=3,
        max_stake=10,
        parlay_type="same_game",
        sgp_plus=True,
    )

    assert limits(several) == ["same-game parlays only", "SGPx taken too"]
    assert limits(same_game) == ["same-game parlays only"]
    assert limits(across) == ["parlays across games only, no same-game parlays"]
    assert limits(either) == ["the whole bet, single or parlay, at -200 or longer"]
    assert limits(single) == ["odds of -200 or longer"]


def test_the_report_for_a_bonus_bet() -> None:
    entry = promotion(
        "bonus_bet",
        name="Sunday bonus bet",
        amount=25,
        expires=datetime(2026, 12, 20, 23, 59, 59, tzinfo=EASTERN),
        terms="One bet. It cannot be split.",
        max_odds=400,
    )

    assert report(entry).splitlines() == [
        "Promotions at Thu Dec 10, 4:00 PM EST",
        "",
        "Sunday bonus bet: FanDuel bonus bet of $25.00",
        "  Expires Sun Dec 20, 11:59 PM EST",
        "  Limits: odds of +400 or shorter",
        "  Terms: One bet. It cannot be split.",
        "  Best play:",
        "    Away Team moneyline +310 at FanDuel",
        "      Away Team at Home Team, Sun Dec 13, 1:00 PM EST",
        "      Fair chance 21.9% from 2 books. Price seen 12 min ago.",
        (
            "      Only 2 books price this line, so its fair chance is a rough "
            "estimate, and so is the value worked out from it."
        ),
        "    Stake: the whole $25.00 bonus bet",
        "    Expected value: $17.00, which is 68% of its face value",
        "  With a hedge, on the same bet:",
        "    Hedge: $61.35 on Home Team moneyline -380 at DraftKings. Price seen 12 min ago.",
        "    Locks in $16.14: $16.15 if the first bet wins, $16.14 if the hedge wins.",
        "",
        *NOTES,
    ]


def test_a_hedge_on_a_different_bet_shows_that_bet() -> None:
    slate = games()
    # DraftKings prices only the second game, so only a bet there can be hedged.
    slate[0] = event(book("fanduel", moneyline(-400, 310)))

    lines = report(promotion("bonus_bet", amount=25), slate=slate).splitlines()

    start = lines.index("  With a hedge, on a different bet:")
    assert lines[start + 1 : start + 8] == [
        "    Away Team moneyline +125 at FanDuel",
        "      Fourth Team at Third Team, Sun Dec 13, 4:25 PM EST",
        "      Fair chance 42.5% from 2 books. Price seen 12 min ago.",
        (
            "      Only 2 books price this line, so its fair chance is a rough "
            "estimate, and so is the value worked out from it."
        ),
        "    Stake: the whole $25.00 bonus bet",
        "    Hedge: $18.49 on Home Team moneyline -145 at DraftKings. Price seen 12 min ago.",
        "    Locks in $12.75: $12.76 if the first bet wins, $12.75 if the hedge wins.",
    ]


def test_no_hedge_and_one_book() -> None:
    slate = [event(book("fanduel", moneyline(-400, 310)))]

    text = report(promotion("bonus_bet", amount=25), slate=slate)

    assert "      Fair chance 21.6% from 1 book. Price seen 12 min ago." in text
    assert (
        "      Only 1 book prices this line, so its fair chance is a rough estimate, and so "
        "is the value worked out from it."
    ) in text
    assert "  No hedge: DraftKings does not price the other side of a bet that fits." in text


def test_a_draw_at_one_book_says_why_there_is_no_hedge() -> None:
    fight = event(
        book("fanduel", moneyline(-180, 150)), book("draftkings", with_draw(-170, 160, 1600))
    )

    text = report(promotion("bonus_bet", amount=100), slate=[fight])

    assert "    Away Team moneyline +150 at FanDuel" in text
    assert (
        "  No hedge: a draw is priced on the moneyline, and a bet on the other side would not "
        "cover it."
    ) in text.splitlines()
    assert "Locks in" not in text


def test_a_promotion_at_betmgm_says_why_it_has_no_hedge() -> None:
    lines = moneyline(-400, 310)
    slate = [event(*(book(key, lines) for key in ("fanduel", "draftkings", "betmgm")))]

    text = report(promotion("bonus_bet", amount=25, book="betmgm"), slate=slate)

    assert "    Away Team moneyline +310 at BetMGM" in text
    assert (
        "  No hedge is worked out for a BetMGM promotion: its terms count hedging with bonus "
        "funds as abuse."
    ) in text.splitlines()
    assert "Hedge:" not in text
    # Nor do the notes under it say that there is one to choose.
    assert "with and without a hedge" not in text
    assert "so where a hedge is worked out, the play is shown without it as well." in text


def test_nothing_fits() -> None:
    text = report(promotion("bonus_bet", amount=25, min_odds=1000))

    assert "  No current market fits this promotion's limits." in text
    assert "Best play" not in text


def test_a_deposit_match_and_a_plain_stake() -> None:
    text = report(
        promotion("deposit_match", amount=100, wagering=500),
        promotion("no_sweat", max_stake=100),
    )

    assert "    Stake: the $500.00 of wagering, on bets priced like this one" in text
    assert "    Stake: $100.00" in text


def test_a_parlay_lists_its_legs_and_has_no_hedge() -> None:
    lines = report(promotion("parlay_boost", boost=50, legs=2, max_stake=25)).splitlines()

    start = lines.index("  Best parlay, one leg from each game:")
    assert lines[start + 1 : start + 13] == [
        "    Away Team moneyline +310 at FanDuel",
        "      Away Team at Home Team, Sun Dec 13, 1:00 PM EST",
        "      Fair chance 21.9% from 2 books. Price seen 12 min ago.",
        (
            "      Only 2 books price this line, so its fair chance is a rough "
            "estimate, and so is the value worked out from it."
        ),
        "    Away Team moneyline +125 at FanDuel",
        "      Fourth Team at Third Team, Sun Dec 13, 4:25 PM EST",
        "      Fair chance 42.5% from 2 books. Price seen 12 min ago.",
        (
            "      Only 2 books price this line, so its fair chance is a rough "
            "estimate, and so is the value worked out from it."
        ),
        "    Together +822 before the promotion, fair chance 9.3%",
        "    Stake: $25.00",
        "    Expected value: $6.10",
        "  No hedge is worked out for a parlay.",
    ]


def test_a_boost_that_grows_with_the_legs_says_how_many_to_take() -> None:
    # Two games, so a parlay of three cannot be made.
    entry = promotion("parlay_boost", boost_by_legs={2: 50, 3: 100}, max_stake=25)

    lines = report(entry).splitlines()

    start = lines.index("    Expected value: $6.10")
    assert lines[start + 1 : start + 4] == [
        (
            "    Take 2 legs, for the 50% boost: of 2 to 3 legs, it has the highest expected "
            "value at these prices."
        ),
        (
            "    Expected value by number of legs: 2 legs at 50%, $6.10; 3 legs at 100%, no "
            "parlay fits."
        ),
        "  No hedge is worked out for a parlay.",
    ]


def test_a_line_that_four_books_price_carries_no_warning() -> None:
    prices = moneyline(-400, 310)
    books = [book(key, prices) for key in ("fanduel", "draftkings", "betmgm", "pinnacle")]

    text = report(promotion("bonus_bet", amount=25), slate=[event(*books)])

    assert "from 4 books. Price seen 12 min ago." in text
    assert "rough estimate" not in text


TIGHT = BankrollRules(budget=500, max_stake=10, loss_limit=500)


def test_a_stake_and_a_hedge_over_the_bankroll_rules_are_marked_and_not_cut_down() -> None:
    lines = report(promotion("no_sweat", max_stake=100), rules=TIGHT).splitlines()

    stake = lines.index("    Stake: $100.00")
    assert lines[stake + 1] == (
        "    This stake is over your bankroll rules: the maximum stake allows $10.00."
    )
    hedge = next(index for index, line in enumerate(lines) if line.startswith("    Hedge: "))
    assert lines[hedge + 1] == (
        "    This hedge is over your bankroll rules: with the first bet placed, the maximum "
        "stake allows $10.00."
    )
    assert lines[hedge + 2].startswith("    Locks in ")


def test_a_hedge_is_held_to_the_rules_with_the_first_bet_already_placed() -> None:
    # The stake is $60.00 and the hedge $161.50. Each fits a budget of $200 alone, and
    # the two together do not: with the first placed, $140 is left.
    together = BankrollRules(budget=200, max_stake=200, loss_limit=200)

    lines = report(promotion("no_sweat", max_stake=60), rules=together).splitlines()

    assert "    Stake: $60.00" in lines
    assert not any(line.startswith("    This stake is over") for line in lines)
    hedge = next(index for index, line in enumerate(lines) if line.startswith("    Hedge: $161.50"))
    assert lines[hedge + 1] == (
        "    This hedge is over your bankroll rules: with the first bet placed, the budget "
        "allows $140.00."
    )


def test_a_hedge_that_fits_with_the_first_bet_placed_carries_no_warning() -> None:
    enough = BankrollRules(budget=250, max_stake=200, loss_limit=250)

    text = report(promotion("no_sweat", max_stake=60), rules=enough)

    assert "over your bankroll rules" not in text


def test_a_hedge_that_comes_to_exactly_what_is_left_carries_no_warning() -> None:
    # As floats, $38.76 less the $10.50 stake is a hair under the $28.26 hedge.
    exact = BankrollRules(budget=38.76, max_stake=38.76, loss_limit=38.76)
    short = BankrollRules(budget=38.75, max_stake=38.75, loss_limit=38.75)
    offer = promotion("no_sweat", max_stake=10.5)

    within = report(offer, rules=exact)

    assert "    Hedge: $28.26 on " in within
    assert "over your bankroll rules" not in within
    assert "with the first bet placed, the budget allows $28.25." in report(offer, rules=short)


def test_a_bonus_bet_is_not_your_money_but_its_hedge_is() -> None:
    text = report(promotion("bonus_bet", amount=25), rules=TIGHT)

    assert "This stake is over" not in text
    assert "    This hedge is over your bankroll rules: the maximum stake allows $10.00." in text


def test_a_bonus_bet_takes_nothing_from_the_budget_before_its_hedge() -> None:
    # The hedge is $61.35. A budget of $70 covers it, because the $25 bonus bet is not the
    # owner's money. Were it counted as at risk, only $45 would be left and the hedge
    # would be marked.
    small = BankrollRules(budget=70, max_stake=70, loss_limit=70)

    text = report(promotion("bonus_bet", amount=25), rules=small)

    assert "    Hedge: $61.35 on Home Team moneyline -380 at DraftKings." in text
    assert "over your bankroll rules" not in text


def test_a_deposit_match_is_spread_over_many_bets_so_it_is_not_held_to_one_stake() -> None:
    text = report(promotion("deposit_match", amount=100, wagering=500), rules=TIGHT)

    assert "    Stake: the $500.00 of wagering, on bets priced like this one" in text
    assert "over your bankroll rules" not in text


def test_a_bet_and_get_wagered_over_several_bets_is_not_held_to_one_stake() -> None:
    text = report(
        promotion("bet_and_get", stake=100, bonus=25, over_several_bets=True), rules=TIGHT
    )

    assert "    Stake: the $100.00 of wagering, on bets priced like this one" in text
    assert "over your bankroll rules" not in text


def test_a_bet_and_get_for_one_bet_is_held_to_the_rules() -> None:
    text = report(promotion("bet_and_get", stake=100, bonus=25), rules=TIGHT)

    assert "    Stake: $100.00" in text
    assert "    This stake is over your bankroll rules: the maximum stake allows $10.00." in text


def test_a_reward_that_is_not_a_bonus_bet_is_shown_for_what_it_is() -> None:
    entry = promotion(
        "bet_and_get",
        name="Bet and get a subscription",
        stake=50,
        reward="a month of a streaming service",
        reward_value=8,
    )

    lines = report(entry).splitlines()

    assert lines[2] == (
        "Bet and get a subscription: FanDuel bet $50.00, get a month of a streaming service "
        "(not a bonus bet), counted at $8.00, your own value for it"
    )
    assert "bonus bets" not in "\n".join(lines)
    assert "    Expected value: $6.79, counting the reward at your own value of $8.00" in lines
    locks = next(index for index, line in enumerate(lines) if line.startswith("    Locks in "))
    assert lines[locks + 1] == "    $8.00 of each figure is the reward at your value, not cash."


def test_a_reward_paid_only_on_a_win_is_not_cash_only_when_the_bet_wins() -> None:
    entry = promotion(
        "bet_and_get", stake=50, reward="a subscription", reward_value=8, requires_win=True
    )

    lines = report(entry).splitlines()

    locks = next(index for index, line in enumerate(lines) if line.startswith("    Locks in "))
    assert lines[locks + 1] == (
        "    If the first bet wins, $8.00 of it is the reward at your value, not cash."
    )


def test_bonus_bets_from_a_bet_and_get_carry_no_line_about_cash() -> None:
    text = report(promotion("bet_and_get", stake=5, bonus=150))

    assert "not cash" not in text
    assert "your own value" not in text


def test_a_stake_inside_the_rules_or_with_no_rules_carries_no_warning() -> None:
    roomy = BankrollRules(budget=5000, max_stake=2000, loss_limit=5000)
    offer = promotion("no_sweat", max_stake=100)

    assert "over your bankroll rules" not in report(offer, rules=roomy)
    assert "over your bankroll rules" not in report(offer)


def test_the_rule_that_binds_is_named() -> None:
    careful = BankrollRules(budget=500, max_stake=200, loss_limit=50)

    text = report(promotion("no_sweat", max_stake=100), rules=careful)

    assert "    This stake is over your bankroll rules: the loss limit allows $50.00." in text


def boosted_report(*books: BookOdds) -> list[str]:
    offer = promotion(
        "boosted_price",
        book="draftkings",
        odds=130,
        max_stake=10,
        games=["Home"],
        market=["player_points", "player_points_alternate"],
        player="Scorer",
        pick="Over",
        point=24.5,
        kickoff_to=KICKOFF,
    )
    return report(offer, slate=[event(*books)]).splitlines()


def one_sided(key: str) -> BookOdds:
    """A book with the over alone at 24.5, and both sides of the same player's 25.5."""
    alternates = points("Star Scorer", 24.5, -150, None, "player_points_alternate")
    return book(key, alternates, points("Star Scorer", 25.5, -130, -102))


def over_twice(key: str) -> BookOdds:
    """The same with the under at 24.5 too, and the over there a second time at its price."""
    line = at_two(points("Star Scorer", 24.5, -150, 120), "Over", -150)
    return book(key, line, points("Star Scorer", 25.5, -130, -102))


ESTIMATE = (
    "so the margin on the nearest line that book prices in full was taken out of its price. "
    "Where that could be checked it was about 2.8 points out on average, and a little high."
)


@pytest.mark.parametrize("estimated", [one_sided, over_twice])
def test_a_fair_chance_that_rests_on_estimates_says_so(
    estimated: Callable[[str], BookOdds],
) -> None:
    full = book("pinnacle", points("Star Scorer", 24.5, -140, 110))

    alone = boosted_report(estimated("fanduel"))
    several = boosted_report(*(estimated(key) for key in ("fanduel", "betmgm", "betrivers")))
    one_of_four = boosted_report(
        full, book("betmgm", points("Star Scorer", 24.5, -138, 112)), full, estimated("fanduel")
    )
    two_of_five = boosted_report(
        full,
        book("betmgm", points("Star Scorer", 24.5, -138, 112)),
        book("lowvig", points("Star Scorer", 24.5, -135, 115)),
        estimated("fanduel"),
        estimated("betrivers"),
    )
    none = boosted_report(full, book("betmgm", points("Star Scorer", 24.5, -138, 112)))

    assert f"      It does not price each side once, {ESTIMATE}" in alone
    # One book is few, and what it gives is an estimate: both are said.
    assert any(line.startswith("      Only 1 book prices this line") for line in alone)
    assert f"      None of them prices each side of it once, {ESTIMATE}" in several
    assert any(line.startswith("      Fair chance") and "from 3 books" in line for line in several)
    assert f"      1 of them does not price each side of it once, {ESTIMATE}" in one_of_four
    assert f"      2 of them do not price each side of it once, {ESTIMATE}" in two_of_five
    assert not any("each side" in line for line in none)


def test_a_promotion_not_worth_using_says_so() -> None:
    slate = [
        event(book("fanduel", moneyline(-110, -110), total(-110, -110))),
        event(book("fanduel", moneyline(-110, -110)), event_id="game-2"),
    ]

    text = report(promotion("parlay_boost", boost=5, legs=2, max_stake=25), slate=slate)

    assert "    Expected value: -$1.39" in text
    assert "    Not worth using at these prices: even the best bet loses money on average." in text


def test_expired_promotions_and_credits_are_reported() -> None:
    entry = promotion("bonus_bet", amount=25)
    lapsed = [
        promotion("bonus_bet", name="Last week's bet", amount=10),
        promotion("no_sweat", name="Old no-sweat", max_stake=50),
    ]
    usage = Usage(remaining=1497, used=3, last_cost=3, as_of=NOW)
    recommendations = recommend([entry], {NFL: games()}, LOCAL_NOW)

    lines = render_text(PromoReport(LOCAL_NOW, recommendations, lapsed, usage)).splitlines()

    assert "Expired and left out: Last week's bet, Old no-sweat" in lines
    assert lines[-1] == (
        "Prices come from The Odds API, which reported 1,497 credits left this month at "
        "Thu Dec 10, 4:00 PM EST."
    )
    unknown = Usage(remaining=None, used=3, last_cost=None, as_of=NOW)
    text = render_text(PromoReport(LOCAL_NOW, recommendations, (), unknown))
    assert "reported an unknown number of credits left" in text


def test_a_report_with_nothing_active() -> None:
    lapsed = [promotion("bonus_bet", name="Last week's bet", amount=10)]

    assert render_text(PromoReport(LOCAL_NOW, [], lapsed)).splitlines() == [
        "Promotions at Thu Dec 10, 4:00 PM EST",
        "",
        "No promotion in the file is active.",
        "",
        "Expired and left out: Last week's bet",
    ]


def test_render_list_shows_the_file_as_it_was_read() -> None:
    entries = [
        promotion("bonus_bet", name="Current", amount=25, terms="One bet."),
        promotion("bonus_bet", name="Lapsed", amount=10, expires=NOW - timedelta(days=1)),
    ]

    assert render_list(entries, LOCAL_NOW).splitlines() == [
        "Current: FanDuel bonus bet of $25.00",
        "  No expiry",
        "  Terms: One bet.",
        "",
        "Lapsed: FanDuel bonus bet of $10.00",
        "  Expires Wed Dec 9, 4:00 PM EST",
        "  Expired: it is left out of the recommendations.",
    ]
    assert render_list([], LOCAL_NOW) == "The promotions file has no promotions."


def test_lines_typed_into_a_promotion_stay_beneath_its_first_line() -> None:
    entry = promotion("bonus_bet", name="Sunday\\nbonus", amount=25, terms="One.\\n\\n Two.")

    # A line at the margin would start another promotion, on the page as in the terminal.
    assert render_list([entry], LOCAL_NOW).splitlines() == [
        "Sunday",
        "  bonus: FanDuel bonus bet of $25.00",
        "  No expiry",
        "  Terms: One.",
        "    Two.",
    ]


@pytest.mark.parametrize(
    ("line", "kept"),
    [
        ("  Terms: One bet.", "  Terms: One bet."),
        ("  Terms: One bet.\nNo cash out.\n\n", "  Terms: One bet.\n    No cash out."),
        ("Name\n  more\n", "Name\n  more"),
        ("", ""),
    ],
)
def test_kept_under_indents_each_line_after_the_first_beneath_it(line: str, kept: str) -> None:
    assert kept_under(line) == kept


def test_promotions_taken_out_of_the_file_are_named() -> None:
    entry = promotion("bonus_bet", name="Current", amount=25)
    gone = [
        promotion("bonus_bet", name="Last week's bet", amount=10),
        promotion("no_sweat", name="Old no-sweat", max_stake=50),
    ]
    removed = "Expired and removed from the promotions file: Last week's bet, Old no-sweat"

    assert render_list([], LOCAL_NOW, gone).splitlines() == [
        "The promotions file has no promotions.",
        "",
        removed,
    ]
    assert render_list([entry], LOCAL_NOW, gone).splitlines()[-2:] == ["", removed]
    assert render_text(PromoReport(LOCAL_NOW, [], removed=gone)).splitlines()[-3:] == [
        "No promotion in the file is active.",
        "",
        removed,
    ]


def test_an_expiry_in_another_year_shows_the_year() -> None:
    far_off = promotion("bonus_bet", name="Later", amount=25, expires=NOW.replace(year=2030))

    assert render_list([far_off], LOCAL_NOW).splitlines()[1] == (
        "  Expires Tue Dec 10 2030, 4:00 PM EST"
    )


def test_a_hedge_left_out_by_the_pennsylvania_list_says_why() -> None:
    offered = PaMarkets(frozenset({("fanduel", NFL, "h2h")}))
    found = recommend(
        [promotion("bonus_bet", amount=25)], {NFL: games()}, LOCAL_NOW, offered=offered
    )

    text = render_text(PromoReport(LOCAL_NOW, found))

    assert "Best play" in text
    assert (
        "  No hedge: your Pennsylvania markets list has none of these markets at DraftKings."
    ) in text
    assert "does not price the other side" not in text


def test_markets_left_out_by_the_pennsylvania_list_are_named_under_the_promotion() -> None:
    offered = PaMarkets(frozenset({("fanduel", NFL, "h2h")}))
    entry = promotion("bonus_bet", amount=25, min_odds=1000, markets=["h2h", "totals"])
    found = recommend([entry], {NFL: games()}, LOCAL_NOW, offered=offered)

    text = render_text(PromoReport(LOCAL_NOW, found))

    assert "  No current market fits this promotion's limits." in text
    assert (
        "Left out, because your Pennsylvania markets list does not have them at FanDuel: totals."
    ) in text


def test_a_boost_for_legs_or_more_says_how_many_to_take() -> None:
    # Two games, so no parlay of three or four can be made.
    entry = promotion("parlay_boost", boost=50, min_legs=2, max_stake=25)

    lines = report(entry).splitlines()

    start = lines.index("    Expected value: $6.10")
    assert lines[start + 1 : start + 3] == [
        (
            "    Take 2 legs, for the 50% boost: of 2 to 4 legs, it has the highest expected "
            "value at these prices."
        ),
        (
            "    Expected value by number of legs: 2 legs at 50%, $6.10; 3 legs at 50%, no "
            "parlay fits; 4 legs at 50%, no parlay fits."
        ),
    ]


def test_a_profit_boost_that_takes_parlays_counts_a_single_as_one_leg() -> None:
    entry = promotion("profit_boost", boost=50, max_stake=25, parlays=True)

    lines = report(entry).splitlines()

    assert "  Best parlay, one leg from each game:" in lines
    taken = next(line for line in lines if line.startswith("    Take "))
    assert taken == (
        "    Take 2 legs, for the 50% boost: of 1 to 4 legs, it has the highest expected "
        "value at these prices."
    )
    each = next(line for line in lines if line.startswith("    Expected value by number"))
    assert each.startswith("    Expected value by number of legs: a single at 50%, $")
    # The single keeps its hedge.
    assert any(line.startswith("  With a hedge, on a different bet:") for line in lines)


def test_a_same_game_only_boost_says_why_it_has_no_parlay_across_games() -> None:
    entry = promotion("parlay_boost", boost=50, legs=4, max_stake=25, parlay_type="same_game")

    lines = report(entry).splitlines()

    start = lines.index("  Limits: same-game parlays only")
    assert lines[start + 1 : start + 2] == [
        (
            "  It is for same-game parlays alone, and none fits it: the tool lists same-game "
            "parlays from NFL, college football, NBA and college basketball games for you to "
            "look up, of two or three legs from a game's moneyline, spread and total, or in the "
            "NFL up to five with player props among them."
        ),
    ]


def test_a_boost_only_same_game_parlays_fit_says_so_over_them() -> None:
    entry = promotion("parlay_boost", boost=50, legs=2, max_stake=25)
    markets = (moneyline(-400, 310), total(-110, -110))
    game = event(book("fanduel", *markets), book("draftkings", *markets))

    text = report(entry, slate=[game])

    lines = text.splitlines()
    start = lines.index("  Only the same-game parlays below fit this promotion's limits.")
    assert lines[start + 1].startswith("  Same-game parlays to look up in the app:")
    assert "No current market fits" not in text


def test_a_same_game_only_boost_in_another_sport_says_why_none_is_listed() -> None:
    nhl = "icehockey_nhl"
    entry = promotion(
        "parlay_boost", boost=25, min_legs=3, max_stake=25, parlay_type="same_game", sport=nhl
    )
    slate = [replace(each, sport=nhl) for each in games()]
    found = recommend([entry], {nhl: slate}, LOCAL_NOW)

    lines = render_text(PromoReport(LOCAL_NOW, found)).splitlines()

    start = lines.index("  Limits: same-game parlays only; sport: icehockey_nhl")
    assert lines[start + 1 :][:2] == [
        (
            "  It is for same-game parlays alone, and the tool lists none for the NHL: the links "
            "between a same-game parlay's legs were measured only for the NFL, college football, "
            "the NBA and college basketball."
        ),
        "",
    ]


NBA = "basketball_nba"


def early_win_report(*promotions: AnyPromotion) -> str:
    """The report for the promotions, on the made-up games played as NBA games."""
    slate = [replace(each, sport=NBA) for each in games()]
    found = recommend(promotions, {NBA: slate}, LOCAL_NOW)
    return render_text(PromoReport(LOCAL_NOW, found))


def test_an_early_win_s_limits_leave_out_its_one_market() -> None:
    plain = promotion("early_win", margin=10, max_stake=25)
    limited = promotion(
        "early_win", margin=10, max_stake=25, min_odds=-200, max_odds=400, games=["Celtics"]
    )

    assert limits(plain) == []
    assert limits(limited) == [
        "odds of -200 or longer",
        "odds of +400 or shorter",
        "games with: Celtics",
    ]


def test_an_early_win_s_limits_show_a_sport_other_than_the_nba() -> None:
    # Its sport decides whether it is valued at all, so one other than the NBA is shown.
    football = promotion("early_win", margin=10, max_stake=25, sport=NFL, name="Football")
    basketball = promotion("early_win", margin=10, max_stake=25, sport=NBA)
    both = promotion("early_win", margin=10, max_stake=25, sport=[NBA, NFL])

    assert limits(football) == ["sport: americanfootball_nfl"]
    assert limits(basketball) == []
    assert limits(both) == ["sports: basketball_nba, americanfootball_nfl"]
    assert render_list([football], LOCAL_NOW).splitlines() == [
        (
            "Football: FanDuel Early Win: a moneyline paid as a win once its team leads by 10 "
            "points, stake up to $25.00"
        ),
        "  No expiry",
        "  Limits: sport: americanfootball_nfl",
    ]
    # Another kind's one sport is shown when it is not the NFL, its own.
    assert limits(promotion("bonus_bet", amount=5, sport=NBA)) == ["sport: basketball_nba"]
    assert limits(promotion("bonus_bet", amount=5, sport=NFL)) == []


def test_a_promotion_s_limits_show_one_sport_other_than_its_kind_s_own() -> None:
    # A boost for college games alone says which, as an Early Win says a sport other than
    # the NBA; a futures bet names its competition in its own words instead.
    college = promotion("profit_boost", boost=30, max_stake=25, sport="basketball_ncaab")
    football = promotion("profit_boost", boost=30, max_stake=25, sport=NFL)
    title = promotion(
        "profit_boost",
        boost=30,
        max_stake=25,
        sport="americanfootball_nfl_super_bowl_winner",
        markets=["outrights"],
    )

    assert limits(college) == ["sport: basketball_ncaab"]
    assert limits(football) == []
    assert "sport: americanfootball_nfl_super_bowl_winner" not in limits(title)


def test_an_early_win_shows_the_measured_chance_of_leading_and_losing() -> None:
    text = early_win_report(promotion("early_win", margin=10, max_stake=25, name="Ten up"))

    # The best play is the +310 underdog, whose fair chance is 21.9% from two books.
    extra = lead_and_lose(0.2194, 10)
    assert f"{extra:.1%}" == "17.6%"
    lines = text.splitlines()
    assert lines[2:12] == [
        (
            "Ten up: FanDuel Early Win: a moneyline paid as a win once its team leads by 10 "
            "points, stake up to $25.00"
        ),
        "  No expiry",
        "  Best play:",
        "    Away Team moneyline +310 at FanDuel",
        "      Away Team at Home Team, Sun Dec 13, 1:00 PM EST",
        "      Fair chance 21.9% from 2 books. Price seen 12 min ago.",
        (
            "      Only 2 books price this line, so its fair chance is a rough estimate, and so "
            "is the value worked out from it."
        ),
        (
            "      Up by 10 and still lost: 17.6% at this chance, from a model fitted on 5,879 "
            "NBA regular-season games. Paid as a win 39.6% of the time."
        ),
        "    Stake: $25.00",
        "    Expected value: $15.54",
    ]
    assert lines[12:16] == [
        "  With a hedge, on the same bet:",
        "    Hedge: $81.15 on Home Team moneyline -380 at DraftKings. Price seen 12 min ago.",
        # The hedge also wins when the team leads and loses, and then both are paid.
        (
            "    Locks in at least -$3.65: -$3.65 if the first bet wins, -$3.64 if the hedge "
            "wins without the first bet's team going up by 10."
        ),
        (
            "    If its team goes up by 10 and loses, both are paid: $98.86, 17.6% of the "
            "time. Expected value with the hedge: $14.41."
        ),
    ]
    # The sources the figures were measured on are credited as their licences ask.
    assert lines[-1] == EARLY_WIN_NOTE
    # Bet Better's with a link to its dataset and to the licence, as CC BY 4.0 asks.
    assert "Bet Better (betbetter.world), https://doi.org/10.17632/5mygfmbjsj.1, CC BY 4.0" in (
        EARLY_WIN_NOTE
    )
    assert "https://creativecommons.org/licenses/by/4.0/" in EARLY_WIN_NOTE
    assert "Data: SportsDataverse (sportsdataverse.org), CC BY 4.0" in EARLY_WIN_NOTE
    # Playoff games were not measured, and the note says their figure is the regular season's.
    assert "a playoff game is valued with the same figure" in EARLY_WIN_NOTE


def test_an_early_win_hedged_on_a_different_bet_shows_that_bet_s_chance_too() -> None:
    slate = [replace(each, sport=NBA) for each in games()]
    entry = promotion("early_win", margin=10, max_stake=25)
    (best,) = recommend([entry], {NBA: slate}, LOCAL_NOW)
    (second,) = recommend([entry], {NBA: slate[1:]}, LOCAL_NOW)
    # The hedge is ranked apart from the best play, so it can be on another game.
    moved = replace(best, hedged=second.hedged)

    lines = render_text(PromoReport(LOCAL_NOW, [moved])).splitlines()

    start = lines.index("  With a hedge, on a different bet:")
    chances = [line for line in lines if line.startswith("      Up by 10 and still lost: ")]
    assert len(chances) == 2
    assert lines.index(chances[1]) > start


def nba_game(
    fanduel: tuple[float, float],
    draftkings: tuple[float, float],
    pinnacle: tuple[float, float] | None = None,
    **overrides: Any,
) -> Event:
    """A made-up NBA game's moneylines at each book, the home team's first."""
    books = [book("fanduel", moneyline(*fanduel)), book("draftkings", moneyline(*draftkings))]
    if pinnacle is not None:
        books.append(book("pinnacle", moneyline(*pinnacle)))
    return event(*books, sport=NBA, **overrides)


def early_win_lines(margin: int, *slate: Event) -> list[str]:
    entry = promotion("early_win", margin=margin, max_stake=25)
    found = recommend([entry], {NBA: list(slate)}, LOCAL_NOW)
    return render_text(PromoReport(LOCAL_NOW, found)).splitlines()


def test_a_long_underdog_s_warning_is_beside_the_play_it_is_for() -> None:
    # The best play is a 23.7% underdog, and the best with a hedge a 16.8% one in another
    # game: only that one is a long underdog.
    lines = early_win_lines(
        10,
        nba_game((-300, 330), (-400, 300), (-320, 270)),
        nba_game(
            (-600, 420),
            (-450, 450),
            (-560, 420),
            event_id="game-2",
            home_team="Third Team",
            away_team="Fourth Team",
        ),
    )

    hedged = lines.index("  With a hedge, on a different bet:")
    chances = [index for index, line in enumerate(lines) if "% chance of winning" in line]
    assert lines[4:6] == ["  Best play:", "    Away Team moneyline +330 at FanDuel"]
    assert "Fair chance 23.7%" in lines[7]
    assert "Fair chance 16.8%" in lines[hedged + 3]
    # Its warning follows the bet it is for, under the hedge, and not the best play.
    assert chances == [hedged + 6]
    assert lines[hedged + 6] == f"      {EARLY_WIN_LONG_UNDERDOG}"


def test_a_play_under_a_tenth_says_how_few_teams_were_measured_there() -> None:
    longest = early_win_lines(10, nba_game((-1400, 1100), (-1500, 1000)))
    long = early_win_lines(10, nba_game((-650, 480), (-600, 450)))

    assert "Fair chance 7.0%" in longest[7]
    assert longest[10] == f"      {EARLY_WIN_LONG_UNDERDOG} {EARLY_WIN_FEW_MEASURED}"
    assert EARLY_WIN_FEW_MEASURED == (
        "Under a 10% chance, only 87 team-games were measured, so the figure is checked least "
        "there."
    )
    assert "Fair chance 15." in long[7]
    assert long[10] == f"      {EARLY_WIN_LONG_UNDERDOG}"


def test_an_early_win_s_hedge_that_loses_money_says_so() -> None:
    # Up by 20 the lead is rare, so no hedge makes up for what the other book keeps.
    losing = early_win_lines(20, nba_game((-588, 518), (-588, 512)))
    paying = early_win_lines(10, nba_game((-588, 518), (-588, 512)))

    worth = losing.index(next(line for line in losing if "Expected value with the hedge" in line))
    assert losing[worth].endswith("Expected value with the hedge: -$0.37.")
    assert losing[worth + 1] == (
        "    Not worth using with a hedge at these prices: even the best bet with one loses "
        "money on average."
    )
    # The best play without a hedge is still worth something, so it says nothing of it.
    assert (
        losing.count(
            "    Not worth using at these prices: even the best bet loses money on average."
        )
        == 0
    )
    assert not any("Not worth" in line for line in paying)


def test_an_early_win_in_a_sport_not_measured_says_so_and_credits_nothing() -> None:
    entry = promotion("early_win", margin=10, max_stake=25, sport=NFL)

    text = report(entry)

    assert (
        "  The tool values no Early Win for the NFL: how often a team that goes up by a margin "
        "still loses was measured only for the NBA."
    ) in text.splitlines()
    assert EARLY_WIN_NOTE not in text
    assert "Up by 10" not in text
