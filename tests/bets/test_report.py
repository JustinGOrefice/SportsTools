from datetime import timedelta

import pytest

from sportstools.bets.bankroll import HELPLINE, BankrollRules, standing
from sportstools.bets.closing import Capture, Missed, Target
from sportstools.bets.report import (
    ClosingTally,
    Tally,
    by_game_count,
    closing_line,
    closing_tally,
    line,
    pick,
    render_bankroll,
    render_capture,
    render_list,
    render_report,
    tally,
)
from sportstools.bets.steps import COMMANDS
from sportstools.odds.models import Usage
from tests.bets.builders import KICKOFF, NOW, PLACED, bet, settled

SEEN = KICKOFF - timedelta(minutes=20)
EVENING = NOW.replace(hour=20, minute=0)


def closed(**changes: object) -> dict[str, object]:
    return {"closing_odds": -110, "closing_point": -6.5, "closing_seen": SEEN} | changes


def season() -> list:
    """A handful of made-up bets, covering every result."""
    return [
        settled("won", **closed(odds=100, closing_fair=0.51)),
        settled("lost", id=2, book="draftkings", stake=25, **closed(odds=-120)),
        settled("push", id=3, **closed(closing_point=-7.5)),
        settled("won", id=4, book="draftkings", odds=150, stake=40, bonus_bet=True),
        settled("cash_out", id=5, payout=14.5, stake=10),
        bet(id=6, stake=15, notes="A made-up note"),
    ]


def test_settled_bets_are_added_up_and_open_ones_left_out() -> None:
    assert tally(season()) == Tally(
        bets=5,
        won=2,
        lost=1,
        returned_stake=1,
        cashed_out=1,
        bonus_bets=1,
        staked=75,
        returned=40 + 0 + 20 + 60 + 14.5,
    )
    assert tally(season()).profit == 59.5
    assert tally(season()).roi == pytest.approx(0.7933, abs=0.0001)


def test_with_no_money_staked_there_is_no_return_to_give() -> None:
    assert tally([]).roi is None
    assert tally([settled("won", bonus_bet=True)]).roi is None


def test_bets_with_a_closing_price_are_compared_with_it() -> None:
    result = closing_tally(season())

    assert result.bets == 3
    assert (result.ahead, result.level, result.behind) == (2, 0, 1)
    assert (result.same_line, result.line_moved, result.with_fair) == (2, 1, 1)
    assert result.fair_edge == pytest.approx(0.02)
    assert result.lead == timedelta(minutes=60)
    assert result.timed == 3
    assert closing_tally([bet()]) == ClosingTally()


@pytest.mark.parametrize(
    ("market", "selection", "point", "odds", "text"),
    [
        ("h2h", "Dallas Cowboys", None, 180, "Dallas Cowboys moneyline +180"),
        ("spreads", "Dallas Cowboys", 6.5, -110, "Dallas Cowboys +6.5 -110"),
        ("totals", "Over", 44.5, -108, "Over 44.5 -108"),
        ("parlay", "Three legs", None, 595, "Three legs (parlay) +595"),
        ("player_pass_yds", "Over", 250.5, -115, "Over 250.5 (player_pass_yds) -115"),
        ("alternate_totals", "Over", 52.5, 250, "Over 52.5 (alternate total) +250"),
        (
            "alternate_spreads",
            "Kansas City Chiefs",
            -10.5,
            200,
            "Kansas City Chiefs -10.5 (alternate spread) +200",
        ),
        (
            "alternate_spreads",
            "Dallas Cowboys",
            10.5,
            -250,
            "Dallas Cowboys +10.5 (alternate spread) -250",
        ),
        ("alternate_totals", "Over", None, 250, "Over (alternate_totals) +250"),
    ],
)
def test_a_side_reads_as_the_books_show_it(
    market: str, selection: str, point: float | None, odds: float, text: str
) -> None:
    assert line(market, selection, point, odds) == text


def test_props_and_alternate_lines_are_counted_apart() -> None:
    prop = bet(market="player_pass_yds", selection="Over", point=250.5, player="Quinn Backer")
    alternate = bet(id=2, market="alternate_totals", selection="Over", point=52.5)

    assert by_game_count([Target(prop)]) == "1 player prop"
    assert by_game_count([Target(alternate), Target(alternate)]) == "2 alternate lines"
    assert by_game_count([Target(prop), Target(alternate)]) == (
        "1 player prop and 1 alternate line"
    )


def test_an_alternate_spread_s_closing_line_is_signed() -> None:
    closed = bet(
        market="alternate_spreads",
        point=-10.5,
        odds=220,
        closing_odds=200,
        closing_point=-10.5,
        closing_seen=KICKOFF - timedelta(minutes=10),
    )

    assert closing_line(closed) == (
        "Closing line: -10.5 at +200, seen 10 min before kickoff. Your price pays 6.7% more."
    )


def test_a_pick_names_the_book_and_the_stake() -> None:
    assert pick(bet()) == "Kansas City Chiefs -6.5 -110 at FanDuel, $20.00"
    prop = bet(market="player_pass_yds", selection="Over", point=250.5, player="Quinn Backer")
    assert pick(prop) == "Quinn Backer Over 250.5 (player_pass_yds) -110 at FanDuel, $20.00"
    assert pick(bet(book="draftkings", bonus_bet=True)).endswith("at DraftKings, $20.00 bonus bet")


def test_a_boosted_pick_names_its_boost_and_what_it_would_win() -> None:
    boosted = bet(market="h2h", point=None, odds=150, boost=50)
    capped = bet(market="h2h", point=None, odds=150, stake=100, boost=50, boost_cap=25)

    assert pick(boosted) == (
        "Kansas City Chiefs moneyline +150 with a 50% profit boost at FanDuel, $20.00 to win $45.00"
    )
    assert pick(capped) == (
        "Kansas City Chiefs moneyline +150 with a 50% profit boost (at most $25.00 extra) "
        "at FanDuel, $100.00 to win $175.00"
    )
    assert pick(bet(boost=25, bonus_bet=True)).endswith("$20.00 bonus bet to win $22.73")


def test_the_closing_line_shows_a_boost_apart_from_the_price_before_it() -> None:
    boosted = bet(**closed(odds=100, boost=50, closing_fair=0.51))
    level = bet(**closed(boost=20))
    moved = bet(**closed(odds=100, boost=50, closing_point=-7.5))

    assert closing_line(boosted) == (
        "Closing line: -6.5 at -110, seen 20 min before kickoff. Your price before the boost "
        "pays 4.8% more, an edge of +2.0% at the closing fair chance. The boost pays 25.0% "
        "more on top, an edge of +27.5% with it."
    )
    assert closing_line(level) == (
        "Closing line: -6.5 at -110, seen 20 min before kickoff. Your price before the boost "
        "was the same. The boost pays 9.5% more on top."
    )
    assert closing_line(moved) == (
        "Closing line: -7.5 at -110, seen 20 min before kickoff. Your line is 1 point better "
        "than the close. The boost pays 25.0% more on top."
    )


def test_the_closing_tally_counts_the_boosts_apart() -> None:
    bets = [
        settled("won", **closed(odds=100, boost=50)),
        settled("lost", id=2, **closed(odds=-120, boost=100)),
        settled("won", id=3, **closed(odds=100)),
    ]

    result = closing_tally(bets)

    assert (result.ahead, result.level, result.behind) == (2, 0, 1)
    assert result.boosted == 2
    assert result.boost_gain == pytest.approx(0.25 + 1 / 1.2 / (1 + 1 / 1.2))
    assert closing_tally(season()).boosted == 0


def test_the_report_says_how_much_the_boosts_paid() -> None:
    bets = [
        settled("won", **closed(odds=100, boost=50)),
        settled("won", id=2, **closed(odds=100, boost=30)),
    ]

    report = render_report(bets, EVENING)

    assert (
        "  2 bets had a profit boost, compared above at the price before it. The boosts "
        "paid +20.0% more on average."
    ) in report
    assert "Ahead of the close: 2. Level: 0. Behind: 0." in report
    assert "profit +$56.00" in report
    assert "2 bets had a profit boost" not in render_report(season(), EVENING)


def test_the_closing_line_says_how_the_bet_compares() -> None:
    assert closing_line(bet()) is None
    assert closing_line(bet(**closed(odds=100, closing_fair=0.51))) == (
        "Closing line: -6.5 at -110, seen 20 min before kickoff. Your price pays 4.8% more, "
        "an edge of +2.0% at the closing fair chance."
    )
    assert closing_line(bet(**closed(odds=-120))) == (
        "Closing line: -6.5 at -110, seen 20 min before kickoff. Your price pays 4.0% less."
    )
    assert closing_line(bet(**closed())) == (
        "Closing line: -6.5 at -110, seen 20 min before kickoff. You took the same price."
    )
    assert closing_line(bet(**closed(closing_point=-7.5, kickoff=None))) == (
        "Closing line: -7.5 at -110. Your line is 1 point better than the close."
    )
    assert closing_line(bet(**closed(closing_point=-5))) == (
        "Closing line: -5 at -110, seen 20 min before kickoff. "
        "Your line is 1.5 points worse than the close."
    )
    moneyline = bet(market="h2h", point=None, odds=180, closing_odds=170, closing_seen=SEEN)
    assert closing_line(moneyline) == (
        "Closing price: +170, seen 20 min before kickoff. Your price pays 3.7% more."
    )
    total = bet(market="totals", selection="Over", point=44.5, **closed(closing_point=44.5))
    assert closing_line(total).startswith("Closing line: 44.5 at -110, seen")


def test_a_bonus_bet_s_closing_line_says_its_worth_in_place_of_an_edge() -> None:
    cowboys = {"market": "h2h", "selection": "Dallas Cowboys", "point": None, "stake": 25}
    at_close = {"odds": 400, "closing_odds": 380, "closing_fair": 0.19, "closing_seen": SEEN}
    bonus = bet(bonus_bet=True, **cowboys, **at_close)
    start = "Closing price: +380, seen 20 min before kickoff. Your price pays 4.2% more"

    # A win pays $100 on $25, so at 19% it is worth $19, where $25 in cash loses $1.25.
    assert closing_line(bonus) == (
        f"{start}. The bonus bet was worth 76% of face value at the closing fair chance."
    )
    assert closing_line(bet(**cowboys, **at_close)) == (
        f"{start}, an edge of -5.0% at the closing fair chance."
    )
    # The bet's own line gives the share the Bonus bets section adds up.
    ended = settled("lost", bonus_bet=True, **cowboys, **at_close)
    assert "Worth at the closing fair chance: 76% of face value (1 bet)." in render_report(
        [ended], EVENING
    )
    assert closing_line(ended) == closing_line(bonus)


def test_a_bonus_bet_is_given_no_worth_without_a_fair_chance_on_its_line() -> None:
    level = "Closing line: -6.5 at -110, seen 20 min before kickoff. You took the same price."

    assert closing_line(bet(bonus_bet=True, **closed())) == level
    assert closing_line(bet(bonus_bet=True, **closed(closing_fair=0.5))) == (
        f"{level} The bonus bet was worth 45% of face value at the closing fair chance."
    )
    # The chance read is of the line the game closed at, not of the one taken.
    assert closing_line(bet(bonus_bet=True, **closed(closing_point=-7.5, closing_fair=0.5))) == (
        "Closing line: -7.5 at -110, seen 20 min before kickoff. Your line is 1 point better "
        "than the close."
    )


def test_a_boosted_bonus_bet_counts_its_boost_on_what_a_win_pays_without_the_stake() -> None:
    boosted = bet(bonus_bet=True, **closed(odds=100, boost=50, closing_fair=0.52))
    # Half again is $10 on a win of $20, and the cap holds it to $5.
    capped = bet(bonus_bet=True, **closed(odds=100, boost=50, boost_cap=5, closing_fair=0.52))
    unread = bet(bonus_bet=True, **closed(odds=100, boost=50))
    moved = bet(bonus_bet=True, **closed(odds=100, boost=50, closing_point=-7.5))
    start = (
        "Closing line: -6.5 at -110, seen 20 min before kickoff. Your price before the boost "
        "pays 4.8% more."
    )

    assert closing_line(boosted) == (
        f"{start} The boost pays 50.0% more on top. With it, the bonus bet was worth 78% of "
        "face value at the closing fair chance."
    )
    assert closing_line(capped) == (
        f"{start} The boost pays 25.0% more on top. With it, the bonus bet was worth 65% of "
        "face value at the closing fair chance."
    )
    assert closing_line(unread) == f"{start} The boost pays 50.0% more on top."
    assert closing_line(moved) == (
        "Closing line: -7.5 at -110, seen 20 min before kickoff. Your line is 1 point better "
        "than the close. The boost pays 50.0% more on top."
    )
    # The report's average counts each boost as the bet's own line does.
    assert "The boosts paid +50.0% more on average." in render_report([boosted, unread], NOW)


def test_a_bet_at_odds_that_pay_next_to_nothing_is_listed_and_reported() -> None:
    # A slip such as -1e18 for the odds, with a closing fair chance, in a log from before odds
    # typed in were held to a limit, which the log still reads.
    slip = {"odds": -1e18, **closed(closing_fair=0.5)}
    bets = [
        bet(**slip),
        settled("won", id=2, bonus_bet=True, **slip),
        # A bonus bet with no close still has its chance worked out from its own price.
        settled("lost", id=3, bonus_bet=True, odds=-1e18),
    ]
    start = "Closing line: -6.5 at -110, seen 20 min before kickoff. Your price pays 47.6% less"

    listed = render_list(bets, NOW)
    report = render_report(bets, EVENING)

    assert f"    {start}, an edge of -50.0% at the closing fair chance." in listed
    assert (
        f"    {start}. The bonus bet was worth 0% of face value at the closing fair chance."
    ) in listed
    assert "  Worth at the closing fair chance: 0% of face value (1 bet)." in report


def test_the_list_shows_every_bet_newest_first() -> None:
    bets = [
        settled("won", **closed(odds=100)),
        bet(id=2, placed=KICKOFF.replace(hour=9), kickoff=None, notes="A made-up note"),
    ]

    assert render_list(bets, NOW).splitlines() == [
        "#2 open: Kansas City Chiefs -6.5 -110 at FanDuel, $20.00",
        "    Dallas Cowboys at Kansas City Chiefs. Placed Sun Dec 13, 9:00 AM EST.",
        "    Note: A made-up note",
        "#1 won +$20.00: Kansas City Chiefs -6.5 +100 at FanDuel, $20.00",
        (
            "    Dallas Cowboys at Kansas City Chiefs, Sun Dec 13, 1:00 PM EST. "
            "Placed Thu Dec 10, 4:00 PM EST."
        ),
        "    Closing line: -6.5 at -110, seen 20 min before kickoff. Your price pays 4.8% more.",
    ]
    assert render_list([], NOW) == "No bets to show."


def test_a_bet_from_another_year_shows_the_year() -> None:
    last_year = settled(
        "won",
        placed=PLACED.replace(year=2025),
        kickoff=KICKOFF.replace(year=2025),
        settled=KICKOFF.replace(year=2025, hour=16),
    )

    assert render_list([last_year], NOW).splitlines()[1] == (
        "    Dallas Cowboys at Kansas City Chiefs, Sat Dec 13 2025, 1:00 PM EST. "
        "Placed Wed Dec 10 2025, 4:00 PM EST."
    )


def test_the_report_gives_the_return_and_the_closing_line_value() -> None:
    lines = render_report(season(), EVENING).splitlines()

    assert lines[:25] == [
        "Bet log at Sun Dec 13, 8:00 PM EST: 6 bets, 5 settled and 1 open",
        "",
        "Results",
        "  Record: 2 won, 1 lost, 1 pushed or void, 1 cashed out",
        "  Staked: $75.00 of your own money. Returned: $134.50.",
        "  Overall: profit +$59.50, a return of +79.3%",
        "  FanDuel: 3 bets, $50.00 staked, profit +$24.50, a return of +49.0%",
        "  DraftKings: 2 bets, $25.00 staked, profit +$35.00, a return of +140.0%",
        (
            "  1 bonus bet among them: a bonus bet's stake is not your money, so it is not "
            "counted as staked."
        ),
        "",
        "Closing-line value",
        "  3 bets with a closing price, seen 20 min before kickoff on average.",
        "  Ahead of the close: 2. Level: 0. Behind: 1.",
        (
            "  Where the line did not move (2 bets), your price paid +0.4% against the "
            "closing price on average."
        ),
        "  At the closing fair chance, those bets had an average edge of +2.0% (1 bet).",
        "  The line itself moved on 1 bet.",
        "",
        "Bonus bets",
        "  1 bonus bet, $40.00 face value: 1 won, 0 lost.",
        # +150 pays $60 on $40, at the 40% chance its price implies.
        "  Returned: $60.00 in cash, 150% ± 144% of face value (1 bet).",
        "  No worth at the close for 1 bet: 1 with no closing price.",
        (
            "  The promotions count a bonus bet at 70% of face value unless a promotion sets "
            "its own, and these figures do not change that."
        ),
        "",
        "Open bets: 1, with $15.00 of your own money on them.",
        "",
    ]
    assert lines[-1] == HELPLINE


def test_the_report_says_a_line_with_one_side_counts_by_a_rougher_estimate() -> None:
    text = render_report(season(), EVENING)

    assert (
        "It is an estimate. A book that shows an alternate line with one side counts by a "
        "rougher one, from the nearest line it prices in full: where that could be checked it "
        "was about 2.8 points out on average, and a little high."
    ) in text


def test_the_report_says_so_when_there_is_nothing_to_report_yet() -> None:
    text = render_report([bet(bonus_bet=True)], NOW)

    assert "Bet log at Sun Dec 13, 12:30 PM EST: 1 bet, 0 settled and 1 open" in text
    assert "  No bet has settled yet." in text
    assert "  No bet has a closing price yet. Run `sportstools bets close`" in text
    assert "Open bets: 1, with $0.00 of your own money on them." in text


def test_the_report_does_not_send_you_to_read_a_closing_price_no_open_bet_can_have() -> None:
    # A prop without its player gets no closing price, and nor does a bet logged in the
    # owner's own words until it is matched to its game.
    prop = bet(market="player_points", selection="Made-up Player 30+ points", point=None)
    own_words = bet(id=2, event_id=None)
    waiting = bet(id=3)

    for unreadable in ([prop], [own_words], [prop, own_words], []):
        text = render_report(unreadable, NOW)
        assert (
            "  No bet has a closing price, and no open bet can be given one: that takes a "
            "moneyline, a spread, a total, an alternate line or a player prop matched to its "
            "game, with --game or `sportstools bets link`, or a parlay whose legs are matched "
            "with `sportstools bets leg`."
        ) in text
        assert "Run `sportstools bets close`" not in text
    assert "  No bet has a closing price yet. Run `sportstools bets close`" in render_report(
        [prop, waiting], NOW
    )
    # A parlay whose first leg's game started before its close was read can get none.
    leg = {
        "event": "A made-up game",
        "event_id": "a" * 32,
        "kickoff": KICKOFF,
        "market": "h2h",
        "selection": "Kansas City Chiefs",
    }
    parlay = bet(id=4, event_id=None, market="parlay", point=None, leg_count=2, legs=[leg])
    assert "Run `sportstools bets close`" in render_report([parlay], NOW)
    assert "Run `sportstools bets close`" not in render_report([parlay], KICKOFF)


def test_the_report_counts_the_bets_where_no_prices_are_read_and_says_they_are_left_out() -> None:
    at_fanatics = [
        settled("won", id=2, book="fanatics", odds=100, stake=10),
        bet(id=3, book="fanatics"),
    ]
    left_out = "  Left out: 2 bets at Fanatics, where no prices are read.\n"

    alone = render_report(at_fanatics, EVENING)
    beside = render_report([settled("won", **closed()), *at_fanatics], EVENING)
    none = render_report([settled("won", **closed())], EVENING)

    assert "  Fanatics: 1 bet, $10.00 staked, profit +$10.00, a return of +100.0%\n" in alone
    # No command would read a price for the open one, and nothing done to it would let one.
    assert (f"  No bet has a closing price, and no open bet can be given one.\n{left_out}") in alone
    assert left_out in beside
    assert "Left out: " not in none


def test_the_edge_at_the_close_leaves_bonus_bets_out() -> None:
    # A bonus bet's win pays without its stake, so the cash edge misstates it.
    bonus = settled("lost", id=2, bonus_bet=True, **closed(odds=150, closing_fair=0.45))
    bets = [settled("won", **closed(odds=100, closing_fair=0.51)), bonus]

    result = closing_tally(bets)

    assert (result.with_fair, result.bonus_left_out, result.same_line) == (1, 1, 2)
    assert result.fair_edge == pytest.approx(0.02)
    text = render_report(bets, EVENING)
    assert (
        "  At the closing fair chance, those bets had an average edge of +2.0% (1 bet).\n" in text
    )
    assert (
        "  Left out of the edge: 1 bonus bet with a closing fair chance, since a bonus bet's "
        "stake is not your money.\n"
    ) in text
    assert "Left out of the edge" not in render_report(bets[:1], EVENING)


def test_with_only_bonus_bets_at_the_closing_fair_chance_there_is_no_edge_to_give() -> None:
    # An open bonus bet whose close was read before kickoff.
    text = render_report([bet(bonus_bet=True, **closed(odds=150, closing_fair=0.4))], NOW)

    assert (
        "  No average edge at the closing fair chance: every bet with one is a bonus bet "
        "(1 bet), and a bonus bet's stake is not your money.\n"
    ) in text
    assert "Left out of the edge" not in text
    # Bonus bets has nothing to show until one ends, and the note says so.
    assert "\nBonus bets\n" not in text
    assert "Bonus bets values them once they are won, lost or cashed out." in text


def test_a_bonus_bet_on_its_game_logged_without_what_a_close_takes_says_what_it_takes() -> None:
    first_half = settled(
        "lost", bonus_bet=True, market="h2h_h1", selection="Dallas Cowboys", point=None
    )

    section = render_report([first_half], EVENING).split("\n\n")[3].splitlines()

    assert section[3:5] == [
        "  No worth at the close for 1 bet: 1 logged without what a closing price takes.",
        (
            "  A bonus bet is valued at the close from its closing price, which takes a "
            "moneyline, a spread, a total, an alternate line or a player prop matched to its "
            "game, with --game or `sportstools bets link`, or a parlay whose legs are matched "
            "with `sportstools bets leg`."
        ),
    ]


def test_the_report_says_what_the_bonus_bets_returned_and_were_worth_at_the_close() -> None:
    cowboys = {"market": "h2h", "selection": "Dallas Cowboys", "point": None}
    bets = [
        settled(
            "won",
            odds=400,
            stake=25,
            bonus_bet=True,
            **cowboys,
            **closed(closing_odds=380, closing_fair=0.2),
        ),
        settled(
            "lost",
            id=2,
            odds=300,
            stake=10,
            bonus_bet=True,
            **cowboys,
            **closed(closing_odds=280, closing_fair=0.25),
        ),
        settled("cash_out", id=3, payout=12, stake=15, bonus_bet=True, event_id=None),
        settled("lost", id=4, bonus_bet=True, **closed(closing_point=-7.5)),
        settled("push", id=5, bonus_bet=True),
    ]

    text = render_report(bets, EVENING)

    section = text.split("\n\n")[3].splitlines()
    assert section == [
        "Bonus bets",
        "  4 bonus bets, $70.00 face value: 1 won, 2 lost, 1 cashed out.",
        (
            "  Left out: 1 pushed or void. A push or a void gives a bonus bet back, to be "
            "played again."
        ),
        "  Returned: $112.00 in cash, 160% ± 122% of face value (4 bets).",
        # $20 for the +400 at 20% and $7.50 for the +300 at 25%, on $35.
        "  Worth at the closing fair chance: 79% ± 4% of face value (2 bets).",
        (
            "  No worth at the close for 2 bets: 1 logged without what a closing price takes, "
            "1 whose line moved."
        ),
        (
            "  A bonus bet is valued at the close from its closing price, which takes a "
            "moneyline, a spread, a total, an alternate line or a player prop matched to its "
            "game, with --game or `sportstools bets link`, or a parlay whose legs are matched "
            "with `sportstools bets leg`."
        ),
        (
            "  The promotions count a bonus bet at 70% of face value unless a promotion sets "
            "its own, and these figures do not change that."
        ),
    ]


def test_the_bonus_bets_are_left_out_until_one_has_been_won_lost_or_cashed_out() -> None:
    for bets in ([], [bet(bonus_bet=True)], [settled("void", bonus_bet=True)], [settled("won")]):
        assert "\nBonus bets\n" not in render_report(bets, EVENING)


def test_a_return_is_left_out_when_only_bonus_bets_have_settled() -> None:
    text = render_report([settled("won", bonus_bet=True, odds=150)], EVENING)

    assert "  Overall: profit +$30.00\n" in text
    assert "Open bets" not in text


def test_a_capture_lists_what_it_read_and_what_it_could_not() -> None:
    captured = bet(**closed(odds=100))
    missed = Missed(Target(bet(id=2, book="draftkings")), "the game has kicked off")
    usage = Usage(remaining=499, used=1, last_cost=1, as_of=NOW)

    text = render_capture(
        Capture([captured], [Target(captured)], [missed]), NOW, usage, steps=COMMANDS
    )

    assert text.splitlines() == [
        "Closing prices at Sun Dec 13, 12:30 PM EST",
        "#1 Kansas City Chiefs -6.5 +100 at FanDuel, $20.00",
        "    Dallas Cowboys at Kansas City Chiefs",
        "    Closing line: -6.5 at -110, seen 20 min before kickoff. Your price pays 4.8% more.",
        "#2 Kansas City Chiefs -6.5 -110 at DraftKings, $20.00",
        "    No closing price: the game has kicked off.",
        "",
        (
            "Prices come from The Odds API, which reported 499 credits left this month at "
            "Sun Dec 13, 12:30 PM EST."
        ),
    ]
    alone = render_capture(Capture([], [], [missed]), NOW, None, steps=COMMANDS)
    assert alone.count("\n") == 2
    unknown = Usage(remaining=None, used=None, last_cost=None, as_of=NOW)
    unread = render_capture(Capture([], [], []), NOW, unknown, steps=COMMANDS)
    assert "reported an unknown number of credits" in unread


def test_the_bankroll_shows_the_rules_and_where_they_stand() -> None:
    rules = BankrollRules(budget=500, max_stake=25, loss_limit=100, loss_period="week")
    bets = [settled("lost", stake=25), bet(id=2, stake=15)]

    assert render_bankroll(standing(rules, bets, EVENING), EVENING).splitlines() == [
        "Bankroll rules",
        "  Budget: $500.00",
        "  Maximum stake: $25.00",
        "  Loss limit: $100.00 a week",
        "  Counting every bet in the log",
        "",
        "Where it stands at Sun Dec 13, 8:00 PM EST",
        "  Settled bets: -$25.00",
        "  On open bets: $15.00 of your own money",
        "  Bankroll now: $460.00",
        (
            "  Lost this week, since Tue Dec 8, 12:00 AM EST: $25.00, which leaves $60.00 "
            "before the loss limit, with the open bets counted as lost"
        ),
        "  The most the rules allow on a new bet now: $25.00, the maximum stake.",
        "",
        (
            "`smart-bets` never suggests a stake beyond these rules, and `promos` marks a "
            "stake or a hedge that is over them. " + HELPLINE
        ),
    ]


def test_the_bankroll_names_the_rule_that_binds() -> None:
    rules = BankrollRules(budget=60, max_stake=25, loss_limit=60, since="2026-12-01")
    lost = [settled("lost", id=number, stake=20) for number in (1, 2)]

    nearly = render_bankroll(standing(rules, lost, EVENING), EVENING)
    reached = render_bankroll(standing(rules, [*lost, bet(id=3)], EVENING), EVENING)

    assert "  Counting bets placed since Tue Dec 1, 12:00 AM EST" in nearly
    assert "new bet now: $20.00, which is all that is left of the budget." in nearly
    assert "new bet now: $0.00, which is all that is left of the budget." in reached

    weekly = BankrollRules(budget=500, max_stake=25, loss_limit=50)
    close_to = render_bankroll(standing(weekly, [*lost, bet(id=3, stake=5)], EVENING), EVENING)
    over = render_bankroll(standing(weekly, [*lost, bet(id=3)], EVENING), EVENING)

    assert "new bet now: $5.00, which is what is left before the loss limit." in close_to
    spent = render_bankroll(standing(weekly, [*lost, settled("lost", id=3)], EVENING), EVENING)

    assert "$0.00. The open bets could take you to the loss limit, so no stake" in over
    assert "$0.00. The loss limit is reached, so no stake is suggested." in spent
    assert "which leaves $0.00 before the loss limit\n" in spent


def test_a_loss_limit_reached_to_the_cent_is_called_reached() -> None:
    # As floats the three come to a hair under $30.
    lost = [settled("lost", id=n, stake=stake) for n, stake in enumerate((5.1, 10.95, 13.95), 1)]
    rules = BankrollRules(budget=500, max_stake=25, loss_limit=30)

    text = render_bankroll(standing(rules, lost, EVENING), EVENING)

    assert "$0.00. The loss limit is reached, so no stake is suggested." in text


def test_the_bankroll_s_figures_add_up_when_a_win_does_not_come_to_whole_cents() -> None:
    # The win pays $8.69565, and it is counted down to the cent throughout.
    bets = [settled("won", odds=-115, stake=10), settled("lost", id=2, stake=25)]
    rules = BankrollRules(budget=500, max_stake=25, loss_limit=100)

    lines = render_bankroll(standing(rules, bets, EVENING), EVENING).splitlines()

    assert "  Settled bets: -$16.31" in lines
    assert "  Bankroll now: $483.69" in lines
    (lost,) = [line for line in lines if line.startswith("  Lost this month")]
    assert lost.endswith(": $16.31, which leaves $83.69 before the loss limit")


def test_a_parlay_is_listed_with_its_legs_and_its_close_from_them() -> None:
    def leg(event_id: str, selection: str, odds: int) -> dict[str, object]:
        return {
            "event": "A made-up game",
            "event_id": event_id,
            "kickoff": KICKOFF,
            "market": "h2h",
            "selection": selection,
            "closing_odds": odds,
            "closing_fair": 0.6,
            "closing_seen": KICKOFF - timedelta(minutes=20),
        }

    parlay = bet(
        event="Two-leg parlay",
        event_id=None,
        kickoff=None,
        market="parlay",
        selection="Chiefs and Lions",
        point=None,
        odds=264,
        leg_count=2,
        legs=[leg("a" * 32, "Kansas City Chiefs", -150), leg("b" * 32, "Detroit Lions", -150)],
    )

    assert closing_line(parlay) == (
        "Closing price from its 2 legs: +178. Your price pays 31.0% more, an edge of +31.0% "
        "at the closing fair chance."
    )
    assert render_list([parlay], NOW).splitlines() == [
        "#1 open: Chiefs and Lions (parlay) +264 at FanDuel, $20.00",
        "    Two-leg parlay. Placed Thu Dec 10, 4:00 PM EST.",
        "    Leg 1: Kansas City Chiefs moneyline, A made-up game, Sun Dec 13, 1:00 PM EST",
        "      Closing price: -150, seen 20 min before kickoff",
        "    Leg 2: Detroit Lions moneyline, A made-up game, Sun Dec 13, 1:00 PM EST",
        "      Closing price: -150, seen 20 min before kickoff",
        (
            "    Closing price from its 2 legs: +178. Your price pays 31.0% more, an edge of "
            "+31.0% at the closing fair chance."
        ),
    ]
    # Both legs win 36% of the time, and a bonus bet's win pays 2.64 times its face.
    assert closing_line(parlay.model_copy(update={"bonus_bet": True})) == (
        "Closing price from its 2 legs: +178. Your price pays 31.0% more. The bonus bet was "
        "worth 95% of face value at the closing fair chance."
    )
