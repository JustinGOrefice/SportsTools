"""What a check of a price typed in says. Every game, price and bet here is made up."""

import shlex
from collections.abc import Sequence
from dataclasses import replace
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest

from sportstools.cli import build_parser
from sportstools.odds.metered import Spent
from sportstools.odds.models import BookOdds, Market, Outcome, Usage
from sportstools.odds.the_odds_api import NBA
from sportstools.promos.models import PENNSYLVANIA
from sportstools.promos.report import RESULTS_NOTE, quoted, spent_note
from sportstools.smart_bets.finder import StakeLimits, size_stakes
from sportstools.smart_bets.report import HELPLINE, KELLY_NOTE, NO_LIMITS_NOTE, RULES_NOTE
from sportstools.smart_bets.rules import LOSS_LIMIT_REACHED, StakePlan
from sportstools.smart_bets.typed_price import TypedBet, judge
from sportstools.smart_bets.typed_report import (
    TypedCheck,
    Verdict,
    answer,
    cost_line,
    heading,
    log_command,
    notes,
    render_text,
    verdict,
)
from tests.bets.builders import bet as logged_bet
from tests.markets import EVERYTHING
from tests.promos.builders import (
    KICKOFF,
    NOW,
    UPDATED,
    KnownPushes,
    alternate_spreads,
    at_two,
    book,
    event,
    moneyline,
    points,
    spread,
    with_draw,
)
from tests.smart_bets.builders import OTHER_BOOKS

HERE = NOW.astimezone(PENNSYLVANIA)
RULES = StakePlan(StakeLimits(200.0, 5.0, 50.0), from_rules=True)
EVEN = tuple(book(key, spread(-110, -110)) for key in OTHER_BOOKS)


def typed(odds: float = +105, market: str = "spreads", **values: object) -> TypedBet:
    fields: dict[str, object] = {
        "event": event(),
        "book": "fanatics",
        "name": "Home Team",
        "point": -3.5,
    } | values
    return TypedBet(market=market, odds=odds, **fields)


def check(
    bet: TypedBet | None = None,
    books: Sequence[BookOdds] = EVEN,
    plan: StakePlan = RULES,
    logged: int | None = None,
    pushes: KnownPushes | None = None,
    **more: Any,
) -> TypedCheck:
    """A price judged by `books`, with its stake, as `betting.check_typed` puts it together."""
    bet = typed() if bet is None else bet
    judged = judge(replace(bet.event, books=tuple(books)), bet, EVERYTHING, NOW, pushes)
    if judged.bet is not None:
        found = replace(judged.bet, logged=logged)
        if judged.worth_a_stake and plan.limits is not None:
            (found,) = size_stakes([found], plan.limits)
        judged = replace(judged, bet=found)
    return TypedCheck(HERE, judged, plan, **more)


def test_a_price_worth_a_stake_says_the_stake_the_fair_price_and_the_least_to_take() -> None:
    found = check(typed(+104))

    assert verdict(found) is Verdict.WORTH
    assert heading(found) == "Worth a stake: Home Team -3.5 +104 at Fanatics"
    assert answer(found) == [
        "Stake: $0.96, which is 25% of the Kelly amount.",
        "Fair price: +100, from a chance of 50.0% across 4 other books.",
        "Estimated edge: 2.0%, or $2.00 for each $100 staked.",
        "It is worth a stake at +102 or better.",
        (
            "Away Team at Home Team, Sun Dec 13, 1:00 PM EST. The oldest of the other books' "
            "prices was seen 12 min ago."
        ),
    ]


def test_a_price_below_the_fair_one_says_to_leave_it_and_what_would_do() -> None:
    found = check(typed(-110))

    assert heading(found) == "Leave it: Home Team -3.5 -110 at Fanatics"
    said = answer(found)
    assert said[0] == "No stake: it pays less than the fair price."
    assert "Estimated edge: -4.5%, or -$4.55 for each $100 staked." in said
    assert "It would be worth a stake at +102 or better." in said
    assert "$0.00" not in render_text(found)
    assert KELLY_NOTE not in notes(found)
    assert log_command(found) is None


def test_a_price_that_rounds_to_the_fair_one_is_said_to_be_about_it() -> None:
    said = answer(check(typed(-115), [book(key, spread(-125, +105)) for key in OTHER_BOOKS]))

    assert said[0] == "No stake: it pays about the fair price, and a stake needs an edge of 1%."
    assert said[1].startswith("Fair price: -115, ")


def test_an_edge_that_rounds_up_to_one_percent_is_said_to_be_short_of_it() -> None:
    said = answer(check(typed(-112), [book(key, spread(-124, +105)) for key in OTHER_BOOKS]))

    assert said[0] == "No stake: the edge is under 1%, the least that gets one."
    assert "Estimated edge: just under 1%." in said


def test_an_edge_under_one_percent_is_too_close_to_call() -> None:
    found = check(typed(+101))

    assert heading(found).startswith("Too close to call: ")
    assert answer(found)[0] == "No stake: the edge is under 1%, the least that gets one."
    assert "It would be worth a stake at +102 or better." in answer(found)


@pytest.mark.parametrize(
    ("books", "counted", "seen"),
    [
        (1, "only 1 other book prices this line", "The other book's price was seen 12 min ago."),
        (3, "only 3 other books price this line", "The oldest of the other books' prices"),
    ],
)
def test_too_few_books_show_rough_figures_and_no_stake(books: int, counted: str, seen: str) -> None:
    found = check(typed(+110), EVEN[:books])

    assert heading(found).startswith("Too few books to judge: ")
    said = answer(found)
    assert said[0] == (f"No stake: {counted}, and a stake needs 4. The figures here are rough.")
    assert said[-1].endswith(seen) or seen in said[-1]
    assert any(line.startswith("Estimated edge: 5.0%") for line in said)
    assert not any("worth a stake" in line for line in said)
    assert log_command(found) is None


def test_a_large_edge_asks_for_a_second_look_and_still_has_its_stake() -> None:
    found = check(typed(+120))

    assert heading(found).startswith("Check this first: ")
    said = answer(found)
    assert said[0].startswith("Stake: $4.16")
    assert any(line.startswith("An edge this large usually means a slip") for line in said)
    assert log_command(found) is not None


# Each way a stake comes out.


@pytest.mark.parametrize(
    ("plan", "first", "stake"),
    [
        (
            StakePlan(StakeLimits(2000.0, 5.0)),
            Verdict.WORTH,
            "Stake: $5.00, held to your maximum stake. 25% of the Kelly amount would be $9.62.",
        ),
        (
            StakePlan(StakeLimits(200.0, 5.0, on_games={"game-1": 5.0}), from_rules=True),
            Verdict.NO_STAKE,
            "Stake: nothing, because bets on one game share one maximum stake, and you have "
            "$5.00 on this game in open bets. 25% of the Kelly amount would be $0.96.",
        ),
        (
            StakePlan(StakeLimits(200.0, 5.0, 0.5), from_rules=True),
            Verdict.WORTH,
            "Stake: $0.50, which is what is left before your loss limit. 25% of the Kelly amount "
            "would be $0.96.",
        ),
        (
            StakePlan(withheld=LOSS_LIMIT_REACHED, from_rules=True),
            Verdict.NO_STAKE,
            "Stake: nothing. Your bankroll rules allow no new stake now, because your loss limit "
            "is reached.",
        ),
        (
            StakePlan(StakeLimits(1.0, 1.0)),
            Verdict.NO_STAKE,
            "Stake: nothing, because 25% of the Kelly amount is less than a cent at this bankroll.",
        ),
        (
            StakePlan(),
            Verdict.WORTH,
            "Stake: 0.48% of your bankroll, which is 25% of the Kelly share of 1.92%.",
        ),
    ],
)
def test_the_stake_is_held_and_worded_as_a_smart_bets_is(
    plan: StakePlan, first: Verdict, stake: str
) -> None:
    found = check(typed(+104), plan=plan)

    assert verdict(found) is first
    assert answer(found)[0] == stake
    assert (log_command(found) is not None) == (found.stake > 0.0)
    # No price is said to be worth a stake when the rules or the bankroll leave none.
    assert any("worth a stake at" in line for line in answer(found)) == (first is Verdict.WORTH)


@pytest.mark.parametrize("plan", [RULES, StakePlan(), StakePlan(withheld=LOSS_LIMIT_REACHED)])
def test_a_bet_in_the_log_gets_nothing_more(plan: StakePlan) -> None:
    found = check(plan=plan, logged=7)

    assert heading(found).startswith("In your log already: ")
    said = answer(found)
    assert said[0] == "Stake: nothing more, because this bet is in your log already."
    assert not any("worth a stake" in line for line in said)
    assert log_command(found) is None


def test_the_open_bets_on_the_game_are_listed() -> None:
    one = logged_bet(id=3, market="h2h", point=None, selection="Away Team", odds=130, stake=5)
    two = logged_bet(id=4, selection="Home Team", odds=-115, stake=6)

    (said,) = [line for line in answer(check(on_game=(one, two))) if "in your log" in line]

    assert said == (
        "2 open bets on this game in your log: #3 Away Team moneyline +130 at FanDuel, $5.00; "
        "#4 Home Team -6.5 -115 at FanDuel, $6.00."
    )


# What is said of the chance.


def test_a_push_is_counted_and_credited() -> None:
    three = [book(key, spread(-110, -110, -3.0)) for key in OTHER_BOOKS]
    found = check(typed(+110, point=-3.0), three, pushes=KnownPushes({("spreads", 3.0): 0.1}))

    said = answer(found)
    assert said[1].endswith("across 4 other books, if it is not a push.")
    assert said[2].startswith("The Home Team can win by exactly 3, which is a push")
    assert RESULTS_NOTE in notes(found)


def test_a_push_that_could_not_be_worked_out_is_said() -> None:
    three = [book(key, spread(-110, -110, -3.0)) for key in OTHER_BOOKS]
    found = check(typed(+110, point=-3.0), three, push_error="nflverse is down")

    assert "the chance of that is not counted" in answer(found)[2]
    assert notes(found)[0] == (
        "The chance of a push could not be worked out (nflverse is down), so the edge does not "
        "count it."
    )
    assert RESULTS_NOTE not in notes(found)


MAIN = points("Star Scorer", 24.5, -110, -110)
LOWER = points("Star Scorer", 22.5, -130, +106)
ALONE = points("Star Scorer", 24.5, +105, key="player_points_alternate")
SCORER: dict[str, object] = {"market": "player_points", "point": 24.5, "player": "Star Scorer"}


@pytest.mark.parametrize("shown", [ALONE, at_two(MAIN, "Over", -110)])
def test_an_estimated_chance_is_said_to_be_one(shown: Market) -> None:
    """The line with its over alone, and with its over there twice at one price."""
    books = [book("betrivers", MAIN), book("betmgm", LOWER, shown)]

    said = answer(check(typed(+110, name="Over", **SCORER), books))

    estimated = "1 of the books does not price each side of this line once, so its fair chance was"
    assert any(line.startswith(estimated) for line in said)


@pytest.mark.parametrize(
    ("full", "some"),
    [
        (0, " For each book the over's was estimated"),
        (1, " For 2 of the books the over's was estimated"),
    ],
)
def test_an_under_taken_from_the_over_says_so(full: int, some: str) -> None:
    books = [book(key, MAIN) for key in OTHER_BOOKS[:full]]
    books += [book("fanduel", LOWER, ALONE), book("betmgm", LOWER, ALONE)]

    said = answer(check(typed(+110, name="Under", **SCORER), books))

    (told,) = [line for line in said if line.startswith("Too few books price this under")]
    assert some in told
    assert told.endswith("so the under's here is as rough, and a little low.")
    assert not any("each side of this line" in line for line in said)


# Why a price cannot be judged.


def yes(key: str, price: float) -> BookOdds:
    outcome = Outcome("Yes", price, None, "Star Scorer")
    return book(key, Market("player_anytime_td", UPDATED, (outcome,)))


OVER: dict[str, object] = SCORER | {"name": "Over"}
TOUCHDOWN: dict[str, object] = {
    "market": "player_anytime_td",
    "name": "Yes",
    "point": None,
    "player": "Star Scorer",
}


@pytest.mark.parametrize(
    ("bet", "books", "why"),
    [
        (typed(), [], "No other book has this market on the game yet."),
        (
            typed(),
            [book("betrivers", spread(-110, -110, -6.5), alternate_spreads((-3.0, -170, 145)))],
            "No other book shows this line. The nearest are -6.5 and -3.",
        ),
        (
            typed(**OVER | {"point": 25.0}),
            [book("betrivers", MAIN)],
            "No other book shows this line. The nearest is 24.5. An app's 25+ is over 24.5 here.",
        ),
        (
            typed(**OVER),
            [book("fanatics", MAIN), book("betrivers", points("Second Scorer", 9.5, -110, -110))],
            "No other book shows a price on Star Scorer in this market.",
        ),
        (
            typed(**OVER | {"player": "Nobody"}),
            [book("betrivers", MAIN)],
            "No book read has a price on Nobody in this market. It has: Star Scorer.",
        ),
        (
            typed(**OVER | {"player": "Scorer"}),
            [book("betrivers", MAIN), book("fanduel", points("Second Scorer", 9.5, -110, -110))],
            "Scorer fits more than one player: Second Scorer, Star Scorer. Give the full name.",
        ),
        (
            typed(+130, **TOUCHDOWN),
            [yes("betrivers", 2.2), yes("fanduel", 2.0)],
            "The other books show only one side of this line, and no line near it with each side "
            "once to take their margin from. At this price the bet breaks even at a chance of "
            "43.5%. The other books' prices for it imply 45.5% to 50.0%, with each book's margin "
            "still in them.",
        ),
        (
            typed(+130, **TOUCHDOWN),
            [yes("betrivers", 2.0)],
            "The other books show only one side of this line, and no line near it with each side "
            "once to take their margin from. At this price the bet breaks even at a chance of "
            "43.5%. The other books' prices for it imply 50.0%, with each book's margin still in "
            "them.",
        ),
        (
            # Each has the line but for its over there twice, at two prices or at one.
            typed(+130, **OVER),
            [
                book("betrivers", at_two(MAIN, "Over", 150)),
                book("fanduel", at_two(MAIN, "Over", -110)),
                book("betmgm", ALONE),
            ],
            "A side of this line is there twice at Betrivers, Fanduel, so its margin cannot be "
            "worked out there, and no other book gives a fair chance. At this price the bet "
            "breaks even at a chance of 43.5%. The other books' prices for it imply 48.8% to "
            "52.4%, with each book's margin still in them.",
        ),
        (
            typed(+130, **OVER),
            [book("betrivers", at_two(MAIN, "Over", 150))],
            "A side of this line is there twice at Betrivers, so its margin cannot be worked out "
            "there, and no other book gives a fair chance.",
        ),
        (
            typed(+110, "h2h", point=None),
            [
                book("betrivers", moneyline(-110, -110)),
                book("fanduel", with_draw(-104, -104, 1600)),
            ],
            "Some books price this moneyline with a draw and some without, which are different "
            "bets, and no other book is known to have the same one as Fanatics.",
        ),
    ],
)
def test_a_price_that_cannot_be_judged_gives_one_reason(
    bet: TypedBet, books: list[BookOdds], why: str
) -> None:
    found = check(bet, books)

    assert heading(found).startswith("Cannot judge: ")
    assert answer(found) == [why, "Away Team at Home Team, Sun Dec 13, 1:00 PM EST."]
    assert log_command(found) is None
    assert HELPLINE in notes(found)


def test_an_under_shown_by_its_over_alone_implies_nothing() -> None:
    far = points("Star Scorer", 39.5, +900, key="player_points_alternate")
    found = check(typed(**SCORER | {"name": "Under", "point": 39.5}), [book("fanduel", MAIN, far)])

    assert answer(found)[0].endswith("with each side once to take their margin from.")


def test_a_game_that_has_kicked_off_cannot_be_judged() -> None:
    started = event(kickoff=NOW - timedelta(minutes=1))

    said = answer(check(typed(event=started)))

    assert said[0] == (
        "The game has kicked off, so the other books' prices on it are in-play prices."
    )


# What is said beside it.


def test_a_longer_price_and_a_market_off_the_list_are_said() -> None:
    books = [*EVEN, book("draftkings", spread(+108, -130))]

    said = answer(check(typed(+104, book="fanduel"), books, listed=False))

    assert said[-2:] == [
        "DraftKings has the same bet at +108, which pays more.",
        (
            "Your Pennsylvania markets list (pa-markets.toml) does not have spreads for the NFL at "
            "FanDuel, so make sure the app is showing Pennsylvania's markets."
        ),
    ]


def test_the_market_named_is_the_one_the_bet_is_logged_in() -> None:
    main = points("Star Scorer", 24.5, -110, -110)
    twice = replace(main, outcomes=(*main.outcomes, replace(main.outcomes[0], price=2.5)))
    others = points("Star Scorer", 24.5, +115, key="player_points_alternate")
    bet = replace(typed(+115, **OVER), book="fanduel", player="Star Scorer")
    spreads = [*EVEN, book("fanduel", spread(-110, -110, -7.0))]

    def said(*own: Market) -> tuple[str, str | None]:
        found = check(bet, [*(book(key, main) for key in OTHER_BOOKS), book("fanduel", *own)])
        return heading(found), log_command(found)

    first, command = said(twice, others)
    assert first == (
        "Check this first: Star Scorer Over 24.5 (player_points_alternate) +115 at FanDuel"
    )
    assert command is not None
    assert " --market player_points_alternate " in command
    assert said(main, others)[0] == (
        "Check this first: Star Scorer Over 24.5 (player_points) +115 at FanDuel"
    )
    assert heading(check(typed(+104, book="fanduel"), spreads)) == (
        "Worth a stake: Home Team -3.5 (alternate spread) +104 at FanDuel"
    )


def test_a_bet_its_book_has_at_two_prices_where_it_is_logged_may_get_no_close() -> None:
    def twice(market: Market) -> Market:
        return replace(market, outcomes=(*market.outcomes, replace(market.outcomes[0], price=2.5)))

    def said(key: str, *own: Market, market: str = "spreads", point: float | None = -3.5) -> str:
        others = [book(each, spread(-110, -110), moneyline(-110, -110)) for each in OTHER_BOOKS]
        bet = typed(+104, market, book=key, point=point)
        return answer(check(bet, [*others, book(key, *own)]))[-1]

    main = twice(spread(-110, -110))
    assert said("fanduel", main) == (
        "FanDuel shows this side at two prices in spreads now, and nothing says which is right. "
        "While it does, a bet logged there gets no closing price."
    )
    line = said("fanduel", twice(moneyline(-110, -110)), market="h2h", point=None)
    assert line.startswith("FanDuel shows this side at two prices in h2h now, ")
    others = twice(alternate_spreads((-3.5, +104, -130)))
    assert " in alternate_spreads now, " in said("fanduel", others)
    assert "two prices" not in said("fanduel", main, alternate_spreads((-3.5, +104, -130)))
    # Its main line is another number, at one price.
    assert "two prices" not in said("fanduel", spread(-110, -110, -7.0))
    # No closing price is ever read there.
    assert "two prices" not in said("fanatics", main)


def test_a_bet_in_the_log_is_named_by_the_market_it_is_in() -> None:
    main = spread(-110, -110)
    main = replace(main, outcomes=(*main.outcomes, replace(main.outcomes[0], price=2.5)))
    others = [book(each, spread(-110, -110)) for each in OTHER_BOOKS]

    def said(market: str, *own: Market) -> list[str]:
        there = logged_bet(id=7, market=market, point=-3.5, selection="Home Team")
        bet = typed(+104, book="fanduel")
        found = check(bet, [*others, book("fanduel", *own)], logged=7, on_game=(there,))
        return [heading(found), *answer(found)]

    # One like it would be logged as an alternate line now.
    first = said("spreads", main, alternate_spreads((-3.5, +104, -130)))[0]
    assert first == "In your log already: Home Team -3.5 +104 at FanDuel"
    # One like it would be logged in the main market, and get no close.
    first, *more = said("alternate_spreads", main)
    assert first == "In your log already: Home Team -3.5 (alternate spread) +104 at FanDuel"
    assert not any("two prices" in line for line in more)
    assert any("two prices" in line for line in said("spreads", main))


def test_lines_that_could_not_be_read_are_said() -> None:
    assert answer(check(missed="The Odds API answered HTTP 500."))[-1] == (
        "The other books' lines at other numbers could not be read, so a book counts here only by "
        "its main line. The reason: The Odds API answered HTTP 500."
    )


def test_a_log_that_could_not_be_read_is_said() -> None:
    found = check(plan=StakePlan(), log_error="row 2 is wrong", history_error="it is not CSV")

    assert notes(found)[:2] == [
        (
            "Your bet log could not be read, so neither this bet nor the open bets on its game "
            "were looked for in it. The reason: row 2 is wrong."
        ),
        (
            "Your bet log's history could not be read, so a bet you have logged already, and added "
            "a note to later, is judged as new. The reason: it is not CSV."
        ),
    ]


def test_open_bets_on_no_known_game_are_said_beside_a_stake() -> None:
    said = (
        "If it is on this game, the stake does not allow for it. `sportstools bets link` matches "
        "a bet to its game, and `sportstools bets leg` a parlay's leg."
    )

    one, two = notes(check(unmatched=(4,)))[0], notes(check(unmatched=(4, 6)))[0]

    assert one == (
        f"1 open bet (number 4) has a game or a leg not matched to the odds provider's. {said}"
    )
    assert two.startswith("2 open bets (numbers 4, 6) have a game or a leg not matched")
    assert "If one is on this game" in two
    assert "not matched" not in " ".join(notes(check(typed(-110), unmatched=(4,))))


def test_the_notes_say_what_the_price_was_judged_as() -> None:
    usage = Usage(498, 2, 2, NOW)
    fanatics = notes(check(usage=usage, spent=Spent(2)))
    fanduel = notes(check(typed(book="fanduel"), plan=StakePlan()))

    assert any("no boost and no bonus bet" in note for note in fanatics)
    assert not any("The smart bets count" in note for note in fanatics)
    assert any("The smart bets count FanDuel's own price" in note for note in fanduel)
    assert RULES_NOTE in fanatics
    assert NO_LIMITS_NOTE in fanduel
    assert fanatics[-2] == "This read used 2 credits of The Odds API."
    assert "498 credits left" in fanatics[-1]


# The command that logs it.


def parsed(command: str) -> Any:
    words = shlex.split(command)
    assert words[:3] == ["uv", "run", "sportstools"]
    return build_parser().parse_args(words[3:])


def test_the_command_that_logs_it_names_the_game_the_day_and_the_market() -> None:
    found = check(typed(+104))

    command = log_command(found)

    assert command == (
        "uv run sportstools bets add --book fanatics --game 'Home Team' --kickoff 2026-12-13 "
        "--market spreads --pick 'Home Team' --point -3.5 --odds +104 --stake 0.96"
    )
    assert f"If you place it, log it with:\n  {command}" in render_text(found)


def test_the_command_holds_a_name_with_an_apostrophe_another_sport_and_another_log() -> None:
    game = event(home_team="St. Made's Saints", sport=NBA)
    books = [book(key, MAIN) for key in OTHER_BOOKS]
    bet = replace(typed(+110, **OVER), event=game, player="Star Scorer")
    log = Path("my bets") / "log.csv"

    command = log_command(check(bet, books), log)

    assert command is not None
    args = parsed(command)
    assert (args.game, args.sport, args.file) == ("St. Made's Saints", NBA, log)
    assert (args.market, args.pick, args.player) == ("player_points", "Over", "Star Scorer")
    assert (args.point, args.odds, args.stake) == (24.5, 110.0, check(bet, books).stake)


def test_the_command_logs_a_line_its_book_has_elsewhere_as_an_alternate() -> None:
    """Logged as the main line, it would close against the book's own main number."""
    books = [*EVEN, book("draftkings", spread(-110, -110, -7.0))]

    command = log_command(check(typed(+104, book="draftkings"), books))

    assert command is not None
    assert " --market alternate_spreads " in command


@pytest.mark.parametrize(
    "text",
    ["D'Made Up", "D\N{RIGHT SINGLE QUOTATION MARK}Made Up", r"C:\Made Up's\bets.csv"],
)
def test_an_apostrophe_goes_in_double_quotes_which_every_shell_takes(text: str) -> None:
    assert quoted(text) == f'"{text}"'
    assert shlex.split(quoted(text)) == [text]


@pytest.mark.parametrize("text", ["Home Team", "It's $5", 'It\'s "on"', "Who's `it`", "It's \\"])
def test_what_a_shell_reads_in_double_quotes_is_kept_out_of_them(text: str) -> None:
    assert quoted(text).startswith("'")
    assert shlex.split(quoted(text)) == [text]


def test_a_day_with_two_games_says_which_one_this_is_not() -> None:
    later = replace(typed(), other_kickoff=KICKOFF + timedelta(hours=6))
    earlier = replace(typed(), other_kickoff=KICKOFF - timedelta(hours=3))
    said = "The teams play twice that day, and this is not their game of Sun Dec 13, "

    assert (
        f"{said}7:00 PM EST. A price on that one can be checked once this one has started."
        in answer(check(later))
    )
    assert f"{said}10:00 AM EST." in answer(check(earlier))
    # The day alone would name either game to `bets add`.
    command = log_command(check(later))
    assert command is not None
    assert " --kickoff 2026-12-13T13:00:00 " in command
    assert parsed(command).kickoff == "2026-12-13T13:00:00"


def test_a_late_kickoff_is_logged_on_its_day_in_pennsylvania() -> None:
    night = event(kickoff=KICKOFF + timedelta(hours=8))

    command = log_command(check(typed(event=night)))

    assert command is not None
    assert "--kickoff 2026-12-13 " in command


def test_the_cost_is_the_most_the_check_can_take() -> None:
    assert cost_line(0) == "Checking this price costs no credits of The Odds API now."
    assert cost_line(1).startswith("Checking this price costs at most 1 credit of The Odds API")
    assert cost_line(2).startswith("Checking this price costs at most 2 credits of The Odds API")


def test_the_terminal_shows_the_answer_then_the_command_then_the_notes() -> None:
    found = check()

    first, command, under = render_text(found).split("\n\n")

    assert first.splitlines() == [heading(found), *(f"  {line}" for line in answer(found))]
    assert command.startswith("If you place it, log it with:\n  uv run sportstools bets add ")
    assert under.splitlines() == notes(found)


def test_a_read_that_cost_nothing_is_not_called_a_reused_one() -> None:
    assert spent_note(Spent(0, asked=True)) == "This read used no credits of The Odds API."
    assert "every price was reused" in spent_note(Spent(0))
