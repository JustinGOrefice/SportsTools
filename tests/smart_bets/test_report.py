"""The smart bets list as the terminal shows it, from made-up prices."""

from dataclasses import replace
from datetime import timedelta
from zoneinfo import ZoneInfo

import pytest

from sportstools.odds.consensus import FairChance
from sportstools.odds.metered import Spent
from sportstools.odds.models import Outcome, Usage
from sportstools.promos.legs import Leg
from sportstools.smart_bets.finder import SmartBet, Stake, StakeLimits, find_bets, size_stakes
from sportstools.smart_bets.pushes import PushChance
from sportstools.smart_bets.report import (
    HELPLINE,
    NO_LIMITS_NOTE,
    NOTES,
    RESULTS_NOTE,
    RULES_NOTE,
    SmartBetReport,
    over_the_cap,
    percent,
    render_cost,
    render_text,
)
from tests.promos.builders import NOW, UPDATED, book, event, moneyline, price
from tests.smart_bets.builders import bet, game_with

EASTERN = ZoneInfo("America/New_York")
THURSDAY = NOW.astimezone(EASTERN)


def one_bet_report(**settings: object) -> SmartBetReport:
    game = game_with(
        book("fanduel", moneyline(+106, -126)), book("draftkings", moneyline(+110, -130))
    )
    return replace(SmartBetReport(THURSDAY, find_bets([game], THURSDAY), games=1), **settings)


def test_each_other_book_with_the_bet_has_a_line_best_price_first() -> None:
    game = game_with(
        book("fanduel", moneyline(+104, -124)),
        book("draftkings", moneyline(+106, -126)),
        book("betmgm", moneyline(+112, -132)),
    )
    report = SmartBetReport(THURSDAY, find_bets([game], THURSDAY), games=1)

    lines = render_text(report).splitlines()

    assert "1. Home Team moneyline +112 at BetMGM" in lines
    assert [line for line in lines if "has the same bet" in line] == [
        "     DraftKings has the same bet at +106.",
        "     FanDuel has the same bet at +104.",
    ]


def test_a_bet_is_shown_with_its_edge_and_its_share_of_a_bankroll() -> None:
    assert render_text(one_bet_report()).splitlines() == [
        "Smart bets for the NFL at Thu Dec 10, 4:00 PM EST",
        (
            "1 price at FanDuel, DraftKings and BetMGM beats the fair price by 1% or more, in 1 "
            "upcoming game."
        ),
        "",
        "1. Home Team moneyline +110 at DraftKings",
        "     Away Team at Home Team, Sun Dec 13, 1:00 PM EST",
        (
            "     Fair chance 48.6% from 6 books, which is a fair price of +106. "
            "Price seen 12 min ago."
        ),
        "     Estimated edge: 2.1%, or $2.12 for each $100 staked.",
        "     Stake: 0.48% of your bankroll, which is 25% of the Kelly share of 1.93%.",
        "     FanDuel has the same bet at +106.",
        "",
        *NOTES,
        HELPLINE,
        NO_LIMITS_NOTE,
    ]


def test_the_notes_say_the_edges_are_estimates_and_name_the_helpline() -> None:
    assert NOTES[0].startswith("The edges are small estimates.")
    assert "1-800-GAMBLER" in HELPLINE
    assert "by hand, in your own account, while in Pennsylvania" in NOTES[-1]


def test_stakes_are_shown_in_dollars_inside_the_limits() -> None:
    limits = StakeLimits(budget=500.0, max_stake=10.0)
    report = one_bet_report(limits=limits)
    report = replace(report, bets=size_stakes(report.bets, limits))

    lines = render_text(report).splitlines()

    assert lines[2] == (
        "Stakes are 25% of the Kelly amount on a budget of $500.00, with at most $10.00 on "
        "one game. Together they come to $2.41."
    )
    assert "     Stake: $2.41, which is 25% of the Kelly amount." in lines
    assert NO_LIMITS_NOTE not in lines


def test_a_stake_says_which_limit_held_it() -> None:
    limits = StakeLimits(budget=1000.0, max_stake=20.0)
    bets = [
        replace(bet(+100, 0.60), stake=Stake(20.0, 50.0, "max_stake")),
        replace(bet(+100, 0.56), stake=Stake(5.0, 30.0, "game")),
        replace(bet(+100, 0.55), stake=Stake(0.0, 25.0, "game")),
        replace(bet(+100, 0.54), stake=Stake(3.5, 20.0, "budget")),
        replace(bet(+100, 0.53), stake=Stake(0.0, 15.0, "budget")),
    ]

    out = render_text(SmartBetReport(THURSDAY, bets, games=3, kelly_fraction=0.5, limits=limits))

    stakes = [line.strip() for line in out.splitlines() if line.strip().startswith("Stake:")]
    assert stakes == [
        "Stake: $20.00, held to your maximum stake. 50% of the Kelly amount would be $50.00.",
        (
            "Stake: $5.00, because bets on one game share one maximum stake. "
            "50% of the Kelly amount would be $30.00."
        ),
        (
            "Stake: nothing, because bets on one game share one maximum stake. "
            "50% of the Kelly amount would be $25.00."
        ),
        (
            "Stake: $3.50, which is what is left of your budget. "
            "50% of the Kelly amount would be $20.00."
        ),
        (
            "Stake: nothing, which is what is left of your budget. "
            "50% of the Kelly amount would be $15.00."
        ),
    ]
    assert "Together they come to $28.50." in out
    assert "5 prices at FanDuel, DraftKings and BetMGM beat the fair price" in out
    assert "in 3 upcoming games." in out


def test_limits_from_the_bankroll_rules_name_the_bankroll_and_the_loss_limit() -> None:
    limits = StakeLimits(budget=440.0, max_stake=25.0, loss_room=40.0)
    report = one_bet_report(limits=limits, from_rules=True)
    report = replace(report, bets=size_stakes(report.bets, limits))

    lines = render_text(report).splitlines()

    assert lines[2] == (
        "Stakes are 25% of the Kelly amount on a bankroll of $440.00, with at most $25.00 "
        "on one game and $40.00 in all, which is what is left before your loss limit. "
        "Together they come to $2.12."
    )
    assert RULES_NOTE in lines
    assert NO_LIMITS_NOTE not in lines


def test_room_before_the_loss_limit_is_left_out_when_the_bankroll_is_smaller() -> None:
    limits = StakeLimits(budget=30.0, max_stake=25.0, loss_room=100.0)
    report = one_bet_report(limits=limits, from_rules=True)
    report = replace(report, bets=size_stakes(report.bets, limits))

    assert "on a bankroll of $30.00, with at most $25.00 on one game. Together" in render_text(
        report
    )


def test_a_stake_held_by_the_rules_says_which_one() -> None:
    limits = StakeLimits(budget=440.0, max_stake=25.0, loss_room=40.0)
    bets = [
        replace(bet(+100, 0.60), stake=Stake(10.0, 30.0, "loss_limit")),
        replace(bet(+100, 0.56, "game-2"), stake=Stake(0.0, 20.0, "loss_limit")),
        replace(bet(+100, 0.55, "game-3"), stake=Stake(0.0, 15.0, "budget")),
    ]

    out = render_text(SmartBetReport(THURSDAY, bets, games=3, limits=limits, from_rules=True))

    stakes = [line.strip() for line in out.splitlines() if line.strip().startswith("Stake:")]
    assert stakes == [
        (
            "Stake: $10.00, which is what is left before your loss limit. "
            "25% of the Kelly amount would be $30.00."
        ),
        (
            "Stake: nothing, which is what is left before your loss limit. "
            "25% of the Kelly amount would be $20.00."
        ),
        (
            "Stake: nothing, which is what is left of your bankroll. "
            "25% of the Kelly amount would be $15.00."
        ),
    ]


def test_a_stake_held_by_open_bets_on_its_game_says_how_much_is_on_it() -> None:
    limits = StakeLimits(budget=440.0, max_stake=25.0, on_games={"game-1": 18.5, "game-3": 30.0})
    bets = [
        replace(bet(+100, 0.60), stake=Stake(6.5, 30.0, "game")),
        replace(bet(+100, 0.56, "game-2"), stake=Stake(0.0, 20.0, "game")),
        replace(bet(+100, 0.55, "game-3"), stake=Stake(0.0, 15.0, "game")),
    ]

    out = render_text(SmartBetReport(THURSDAY, bets, games=3, limits=limits, from_rules=True))

    stakes = [line.strip() for line in out.splitlines() if line.strip().startswith("Stake:")]
    assert stakes == [
        (
            "Stake: $6.50, because bets on one game share one maximum stake, and you have "
            "$18.50 on this game in open bets. 25% of the Kelly amount would be $30.00."
        ),
        (
            "Stake: nothing, because bets on one game share one maximum stake. "
            "25% of the Kelly amount would be $20.00."
        ),
        (
            "Stake: nothing, because bets on one game share one maximum stake, and you have "
            "$30.00 on this game in open bets. 25% of the Kelly amount would be $15.00."
        ),
    ]
    # A budget given without the rules counts the same bets.
    no_rules = render_text(SmartBetReport(THURSDAY, bets, games=3, limits=limits))
    assert "and you have $18.50 on this game in open bets. 25% of" in no_rules
    assert "your open bets on a game count toward its maximum stake" in RULES_NOTE
    assert "A parlay counts whole on each game its legs are matched to." in RULES_NOTE


def test_a_bet_in_the_log_is_given_no_new_stake_and_is_left_out_of_the_total() -> None:
    limits = StakeLimits(budget=440.0, max_stake=25.0, on_games={"game-1": 9.0})
    logged = replace(bet(+100, 0.60), logged=7)
    bets = size_stakes([logged, bet(+100, 0.52, "game-2")], limits)
    report = SmartBetReport(THURSDAY, bets, games=2, limits=limits, from_rules=True)

    with_rules = render_text(report)
    withheld = render_text(replace(report, bets=[logged], limits=None, withheld="x"))
    no_rules = render_text(replace(report, bets=[logged], limits=None, from_rules=False))

    says = "     Stake: nothing more, because this bet is in your log already."
    for out in (with_rules, withheld, no_rules):
        assert out.splitlines().count(says) == 1
    assert "Together they come to $4.40." in with_rules
    assert with_rules.count("Stake: ") == 2
    assert "of your bankroll, which is" not in no_rules


def test_open_bets_logged_in_words_are_named_as_not_counted() -> None:
    limits = StakeLimits(budget=440.0, max_stake=25.0)
    report = one_bet_report(limits=limits, from_rules=True)
    report = replace(report, bets=size_stakes(report.bets, limits))

    one = render_text(replace(report, uncounted=[4])).splitlines()
    two = render_text(replace(report, uncounted=[4, 7])).splitlines()

    assert one[3] == (
        "1 open bet (number 4) was logged in your own words, with no game at the odds "
        "provider, so it is not counted toward any game's maximum stake. If it is on a game "
        "listed here, the stakes shown for that game do not allow for it. A bet is matched "
        "to its game with --game or `sportstools bets link`."
    )
    assert two[3] == (
        "2 open bets (numbers 4, 7) were logged in your own words, with no game at the odds "
        "provider, so they are not counted toward any game's maximum stake. If one is on a "
        "game listed here, the stakes shown for that game do not allow for it. A bet is "
        "matched to its game with --game or `sportstools bets link`."
    )
    # Without stakes, or without a bet listed, there is nothing for them to be counted in.
    assert "own words" not in render_text(replace(report, limits=None, uncounted=[4]))
    assert "own words" not in render_text(replace(report, bets=[], uncounted=[4]))


def test_a_parlay_logged_in_words_is_named_with_how_its_legs_are_matched() -> None:
    limits = StakeLimits(budget=440.0, max_stake=25.0)
    report = one_bet_report(limits=limits, from_rules=True)
    report = replace(report, bets=size_stakes(report.bets, limits))

    parlay = render_text(replace(report, uncounted=[4], uncounted_parlays=[4])).splitlines()
    both = render_text(replace(report, uncounted=[4, 7], uncounted_parlays=[7])).splitlines()

    assert parlay[3] == (
        "1 open bet (number 4) was logged in your own words, with no game at the odds "
        "provider, so it is not counted toward any game's maximum stake. If it is on a game "
        "listed here, the stakes shown for that game do not allow for it. `sportstools bets "
        "leg` matches a parlay's leg to its game."
    )
    assert both[3].endswith(
        "do not allow for it. A bet is matched to its game with --game or `sportstools bets "
        "link`, and `sportstools bets leg` matches a parlay's leg to its game."
    )


def test_open_parlays_with_a_leg_not_matched_are_named_as_counted_in_part() -> None:
    limits = StakeLimits(budget=440.0, max_stake=25.0)
    report = one_bet_report(limits=limits, from_rules=True)
    report = replace(report, bets=size_stakes(report.bets, limits))

    one = render_text(replace(report, part_counted=[4])).splitlines()
    two = render_text(replace(report, uncounted=[5], part_counted=[4, 7])).splitlines()

    assert one[3] == (
        "1 open parlay (number 4) has one or more legs not matched to a game, so it counts "
        "only toward the maximum stake of the games it is matched to. If a leg not matched is "
        "on another game listed here, the stakes shown for that game do not allow for it. "
        "`sportstools bets leg` matches a leg to its game."
    )
    # Apart from the bets that name no game, which count toward none.
    assert two[3].startswith("1 open bet (number 5) was logged in your own words")
    assert two[4] == (
        "2 open parlays (numbers 4, 7) have one or more legs not matched to a game, so each "
        "counts only toward the maximum stake of the games it is matched to. If a leg not "
        "matched is on another game listed here, the stakes shown for that game do not allow "
        "for it. `sportstools bets leg` matches a leg to its game."
    )
    # Without stakes, or without a bet listed, there is nothing for them to be counted in.
    assert "open parlay" not in render_text(replace(report, limits=None, part_counted=[4]))
    assert "open parlay" not in render_text(replace(report, bets=[], part_counted=[4]))


def test_when_the_rules_allow_no_stake_the_prices_are_listed_without_one() -> None:
    report = one_bet_report(withheld="your loss limit is reached", from_rules=True)

    lines = render_text(report).splitlines()

    assert lines[2] == (
        "Your bankroll rules allow no new stake now, because your loss limit is reached. "
        "The prices are listed without stakes."
    )
    assert "     Stake: nothing, under your bankroll rules." in lines
    assert not any("of your bankroll" in line for line in lines)
    assert RULES_NOTE in lines
    assert NO_LIMITS_NOTE not in lines


def test_an_empty_list_says_nothing_of_the_rules() -> None:
    report = SmartBetReport(THURSDAY, [], games=2, withheld="x", from_rules=True)

    out = render_text(report)

    assert "bankroll rules" not in out
    assert RULES_NOTE not in out


def test_a_large_edge_comes_with_a_warning() -> None:
    out = render_text(SmartBetReport(THURSDAY, [bet(+150, 0.44)], games=1))

    assert "     Estimated edge: 10.0%, or $10.00 for each $100 staked." in out
    assert (
        "     Check before betting: an edge this large usually means a price has moved or "
        "the line is different."
    ) in out


def test_an_ordinary_edge_comes_without_one() -> None:
    assert "Check before betting" not in render_text(one_bet_report())


def test_a_price_shows_its_age_and_how_many_books_stand_behind_it() -> None:
    wager = bet(+100, 0.52)
    old = replace(wager.leg, updated=THURSDAY - timedelta(hours=3), chance=FairChance(0.52, 1))

    out = render_text(SmartBetReport(THURSDAY, [replace(wager, leg=old)], games=1))

    assert (
        "     Fair chance 52.0% from 1 book, which is a fair price of -108. "
        "Price seen 3 h 0 min ago."
    ) in out


def test_an_empty_list_says_that_is_usual() -> None:
    report = SmartBetReport(THURSDAY, [], games=14, min_edge=0.025)

    assert render_text(report).splitlines() == [
        "Smart bets for the NFL at Thu Dec 10, 4:00 PM EST",
        (
            "No price at FanDuel, DraftKings or BetMGM beats the fair price by 2.5% or more, in 14 "
            "upcoming games. That is the usual result: most posted prices lose money on average."
        ),
        "",
        HELPLINE,
    ]


def test_an_empty_list_shows_no_limits() -> None:
    report = SmartBetReport(THURSDAY, [], games=14, limits=StakeLimits(500.0, 10.0))

    assert "Stakes are" not in render_text(report)


def test_no_games_is_said_plainly() -> None:
    assert render_text(SmartBetReport(THURSDAY, [], games=0)).splitlines() == [
        "Smart bets for the NFL at Thu Dec 10, 4:00 PM EST",
        (
            "The odds provider shows no upcoming games with prices for the NFL. That is usual "
            "between seasons."
        ),
        "",
        HELPLINE,
    ]


def test_games_that_have_all_started_are_not_taken_for_the_end_of_a_season() -> None:
    started = SmartBetReport(THURSDAY, [], games=0, sport="icehockey_nhl", held=2, started=2)

    all_started = render_text(started).splitlines()
    unpriced = render_text(replace(started, started=1)).splitlines()

    assert all_started[1] == (
        "Every game in the prices last read for the NHL has started. A new read shows whether "
        "others have prices now."
    )
    # A game still to come has no prices yet, so the season is not over.
    assert unpriced[1] == "The odds provider shows no upcoming games with prices for the NHL."


def test_the_credits_left_are_shown_last() -> None:
    usage = Usage(remaining=497, used=3, last_cost=3, as_of=THURSDAY)

    for report in (one_bet_report(usage=usage), SmartBetReport(THURSDAY, [], 2, usage=usage)):
        assert render_text(report).splitlines()[-1] == (
            "Prices come from The Odds API, which reported 497 credits left this month at "
            "Thu Dec 10, 4:00 PM EST."
        )


def test_a_percentage_has_no_more_decimals_than_it_needs() -> None:
    assert percent(0.01) == "1%"
    assert percent(0.025) == "2.5%"
    assert percent(0.25) == "25%"
    assert percent(0.004725) == "0.47%"
    assert percent(0.0) == "0%"


def test_markets_off_the_pennsylvania_list_are_named_under_the_summary() -> None:
    report = SmartBetReport(
        THURSDAY,
        [],
        games=2,
        unlisted=[("fanduel", "spreads"), ("draftkings", "totals")],
    )

    lines = render_text(report).splitlines()

    assert lines[2] == (
        "Left out, because your Pennsylvania markets list (pa-markets.toml) does not have "
        "them for the NFL: spreads at FanDuel; totals at DraftKings."
    )


def test_a_list_with_none_of_the_markets_says_nothing_was_read() -> None:
    report = SmartBetReport(
        THURSDAY,
        [],
        games=0,
        sport="icehockey_nhl",
        unlisted=[("fanduel", "h2h"), ("draftkings", "h2h")],
        read=False,
    )

    out = render_text(report)

    assert (
        "None of the markets asked for is on your Pennsylvania markets list for "
        "the NHL at FanDuel, DraftKings or BetMGM, so no prices were read. Add a market to "
        "pa-markets.toml once you have seen it offered there in Pennsylvania."
    ) in out
    assert "Left out" not in out
    assert "no upcoming games" not in out


def spread_bet(push: PushChance | None) -> SmartBet:
    """A made-up bet on the home team giving 3 points, at +115 with a 49% fair chance."""
    leg = Leg(
        event(),
        "fanduel",
        "spreads",
        Outcome("Home Team", price(+115), -3.0),
        UPDATED,
        FairChance(0.49, 5),
    )
    return SmartBet(leg, push=push)


def test_a_whole_number_line_says_how_often_it_pushes_and_what_that_leaves() -> None:
    found = PushChance(0.094, 433, 0.0, 2015, 2025)
    report = SmartBetReport(THURSDAY, [spread_bet(found)], games=1)

    lines = render_text(report).splitlines()

    assert lines[3:8] == [
        "1. Home Team -3 +115 at FanDuel",
        "     Away Team at Home Team, Sun Dec 13, 1:00 PM EST",
        (
            "     Fair chance 49.0% from 5 books if it is not a push, which is a fair price of "
            "+104. Price seen 12 min ago."
        ),
        (
            "     The Home Team can win by exactly 3, which is a push: the stake comes back. "
            "9.4% of the 433 NFL games from 2015 to 2025 that closed at this spread landed on "
            "it. So it wins 44.4% of the time and loses 46.2%, and the edge counts only the "
            "games that are not a push."
        ),
        "     Estimated edge: 4.8%, or $4.85 for each $100 staked.",
    ]
    assert RESULTS_NOTE in lines


def test_a_spread_off_its_game_s_own_says_which_games_were_counted() -> None:
    # The books' middle spread is 2.5, and this book's is 3.
    found = PushChance(0.091, 894, 0.5, 2015, 2026, spread=2.5, favourite_by=3)

    out = render_text(SmartBetReport(THURSDAY, [spread_bet(found)], games=1))

    assert (
        "The Home Team can win by exactly 3, which is a push: the stake comes back. 9.1% of the "
        "894 NFL games from 2015 to 2026 that closed within 0.5 points of this game's spread of "
        "2.5 ended with the favourite winning by exactly 3. So it wins 44.5% of the time"
    ) in out


def test_a_push_chance_from_games_further_out_says_how_far() -> None:
    found = PushChance(0.03, 402, 1.5, 2020, 2020)
    bet = replace(spread_bet(found), leg=replace(spread_bet(found).leg, market="totals"))

    out = render_text(SmartBetReport(THURSDAY, [bet], games=1))

    assert "3.0% of the 402 NFL games in 2020 that closed within 1.5 points of this total" in out


def test_a_whole_number_line_without_a_chance_says_its_edge_is_a_little_high() -> None:
    report = SmartBetReport(THURSDAY, [spread_bet(None)], games=1)

    out = render_text(report)

    assert (
        "     The Home Team can win by exactly 3, which is a push, and the chance of that is not "
        "counted, so the edge is a little high."
    ) in out
    assert "if it is not a push" not in out
    assert RESULTS_NOTE not in out


def test_a_failed_read_of_the_results_is_named_when_a_line_can_push() -> None:
    error = "Could not load nflverse's results: offline"

    pushing = render_text(SmartBetReport(THURSDAY, [spread_bet(None)], 1, push_error=error))
    not_pushing = render_text(replace(one_bet_report(), push_error=error))

    assert (
        "The chance of a push could not be worked out (Could not load nflverse's results: "
        "offline), so no edge on a whole-number line counts it, and each such edge is a "
        "little high."
    ) in pushing.splitlines()
    assert "could not be worked out" not in not_pushing


def test_a_list_made_without_the_log_says_what_it_goes_without_and_why() -> None:
    error = "the bet log could not be read (UnicodeDecodeError)"
    limits = StakeLimits(budget=500.0, max_stake=10.0)
    shares = replace(one_bet_report(), log_error=error)
    budget = replace(shares, limits=limits, bets=size_stakes(shares.bets, limits))

    said = [
        [line for line in render_text(report).splitlines() if "bet log" in line]
        for report in (shares, budget, replace(budget, from_rules=True), replace(shares, bets=[]))
    ]

    passed_over = (
        "Your bet log could not be read, so no bet listed here is looked for in it, and one you "
        "have logged already can be listed with a new stake. "
    )
    why = f"The reason: {error}."
    not_counted = "Nor does any open bet count toward its game's maximum stake. "
    assert said[0] == [passed_over + why]
    assert said[1] == [passed_over + not_counted + why]
    # The rules read the log again for themselves, and stop the list when they cannot.
    assert said[2] == [passed_over + why, RULES_NOTE]
    # With nothing listed, nothing goes without the log.
    assert said[3] == []


def prop_bet(estimated: int) -> SmartBet:
    leg = Leg(
        event(),
        "draftkings",
        "player_pass_yds_alternate",
        Outcome("Over", price(+160), 260.5, "Quinn Backer"),
        UPDATED,
        FairChance(0.42, 5, estimated),
    )
    return SmartBet(leg)


def test_a_prop_whose_chance_rests_on_estimates_says_how_rough_they_are() -> None:
    all_five = render_text(SmartBetReport(THURSDAY, [prop_bet(5)], 1)).splitlines()
    one = render_text(SmartBetReport(THURSDAY, [prop_bet(1)], 1)).splitlines()
    two = render_text(SmartBetReport(THURSDAY, [prop_bet(2)], 1)).splitlines()

    assert (
        all_five[3] == "1. Quinn Backer: Over 260.5 +160 at DraftKings (player_pass_yds_alternate)"
    )
    assert all_five[6] == (
        "     None of the books prices each side of this line once, so its fair chance was "
        "estimated from the nearest line it prices in full. Where that could be checked it "
        "was about 2.8 points out on average, and a little high, which can make an edge "
        "that is not there."
    )
    assert one[6].startswith("     1 of the books does not price each side of this line once, so")
    assert two[6].startswith("     2 of the books do not price each side of this line once, so")
    assert not any("push" in line for line in all_five)
    assert not any("estimated from" in line for line in render_text(one_bet_report()).split("\n"))


def test_the_props_read_are_named_with_the_games_they_were_read_in() -> None:
    props = ("player_pass_yds", "player_rush_yds")
    read = SmartBetReport(THURSDAY, [], 2, props=props, prop_games=2)
    one = replace(read, prop_games=1)
    none = replace(read, prop_games=0)

    assert render_text(read).splitlines()[2] == (
        "Player props (player_pass_yds and player_rush_yds) were read in 2 games, one game "
        "at a time."
    )
    assert "were read in 1 game, one game at a time." in render_text(one)
    assert (
        "No game that has not kicked off was read for player props (player_pass_yds and "
        "player_rush_yds)."
    ) in render_text(none)
    assert "Player props" not in render_text(replace(read, read=False))


def test_the_credits_the_read_used_are_noted() -> None:
    out = render_text(SmartBetReport(THURSDAY, [], 1, spent=Spent(4)))

    assert "This read used 4 credits of The Odds API." in out.splitlines()


def test_the_cost_before_a_read_names_each_part() -> None:
    assert render_cost(3, 2, 4).splitlines() == [
        "Reading the prices for the smart bets costs at most 7 credits of The Odds API:",
        "  3 credits for the main markets of every game at once",
        "  4 credits for player props in 2 games, read one at a time",
        (
            "Prices read in the last ten minutes are reused at no cost and are not counted "
            "here, unless --refresh is given."
        ),
    ]
    assert render_cost(1, 0, 0).splitlines()[1:2] == [
        "  1 credit for the main markets of every game at once"
    ]
    assert "player props in 1 game," in render_cost(0, 1, 1)
    assert render_cost(0, 0, 0) == (
        "Reading the prices for the smart bets costs no credits of The Odds API now."
    )


def test_a_read_over_the_cap_says_how_to_allow_it() -> None:
    assert over_the_cap(32, 20) == (
        "Nothing was read: the player props could cost 32 credits, more than the 20 credits "
        "allowed. Name fewer games with --games or fewer markets with --props, or allow it "
        "with --max-credits 32."
    )
    assert "could cost 1 credit, more than the 0 credits" in over_the_cap(1, 0)


@pytest.mark.parametrize(
    ("market", "outcome", "landing"),
    [
        ("spreads", Outcome("Away Team", price(+115), 3.0), "The Away Team can lose by exactly 3"),
        ("spreads", Outcome("Away Team", price(+115), 0.0), "The game can end in a tie"),
        ("totals", Outcome("Over", price(+115), 44.0), "The two teams can score exactly 44 points"),
        (
            "alternate_spreads",
            Outcome("Home Team", price(+115), -7.0),
            "The Home Team can win by exactly 7",
        ),
        (
            "alternate_totals",
            Outcome("Under", price(+115), 51.0),
            "The two teams can score exactly 51 points",
        ),
        (
            "player_pass_yds",
            Outcome("Over", price(+115), 250.0, "Quinn Backer"),
            "The result can land on exactly 250",
        ),
    ],
)
def test_a_whole_number_line_says_how_the_game_can_land_on_it(
    market: str, outcome: Outcome, landing: str
) -> None:
    leg = replace(spread_bet(None).leg, market=market, outcome=outcome)

    out = render_text(SmartBetReport(THURSDAY, [SmartBet(leg)], games=1))

    assert f"     {landing}, which is a push, and the chance of that is not counted" in out


def sport_report(sport: str, *bets: SmartBet, games: int = 1) -> SmartBetReport:
    return SmartBetReport(THURSDAY, bets, games=games, sport=sport)


def test_a_sport_but_the_nfl_says_once_that_its_pushes_are_not_counted() -> None:
    says = (
        "The chance of a push, when the result lands exactly on the line and the stake comes "
        "back, has been measured for the NFL only. An edge on a whole-number spread or total "
        "for college basketball does not count it, and is a little high."
    )
    whole = spread_bet(None)

    listed = render_text(sport_report("basketball_ncaab", whole, whole, bet(+110, 0.5)))
    cannot_push = render_text(sport_report("basketball_ncaab", bet(+110, 0.5)))
    empty = render_text(sport_report("basketball_ncaab"))
    football = render_text(sport_report("americanfootball_nfl", whole))

    assert listed.splitlines()[0].startswith("Smart bets for college basketball at ")
    assert listed.count(says) == 1
    # With no whole-number line listed there is nothing for it to be said of.
    assert says not in cannot_push
    assert says not in empty
    assert "has been measured for the NFL only" not in football


def test_a_sport_with_no_name_is_named_by_its_key() -> None:
    out = render_text(sport_report("made_up_league", games=0))

    assert out.startswith("Smart bets for made_up_league at ")
    assert "no upcoming games with prices for made_up_league." in out


@pytest.mark.parametrize(
    ("sport", "counts"),
    [
        ("icehockey_nhl", "goals"),
        ("soccer_epl", "goals"),
        ("baseball_mlb", "runs"),
        ("basketball_nba", "points"),
        ("americanfootball_nfl", "points"),
    ],
)
def test_a_total_is_in_what_its_sport_counts(sport: str, counts: str) -> None:
    game = event(sport=sport)
    over = Leg(game, "fanduel", "totals", Outcome("Over", 2.1, 6.0), UPDATED, FairChance(0.5, 6))

    out = render_text(sport_report(sport, SmartBet(over)))

    assert f"The two teams can score exactly 6 {counts}, which is a push" in out


@pytest.mark.parametrize(
    ("sport", "ties"),
    [
        ("americanfootball_nfl", True),
        ("soccer_epl", True),
        ("americanfootball_ncaaf", False),
        ("basketball_nba", False),
        ("basketball_ncaab", False),
        ("icehockey_nhl", False),
    ],
)
def test_a_spread_of_0_is_a_push_only_where_a_game_can_end_level(sport: str, ties: bool) -> None:
    game = event(sport=sport)
    sides = [
        Leg(game, "fanduel", market, Outcome(name, 2.1, 0.0), UPDATED, FairChance(0.5, 6))
        for market, name in (("spreads", "Home Team"), ("alternate_spreads", "Away Team"))
    ]

    found = [SmartBet(leg) for leg in sides]
    out = render_text(sport_report(sport, *found))

    assert [each.can_push for each in found] == [ties, ties]
    assert ("The game can end in a tie" in out) == ties
