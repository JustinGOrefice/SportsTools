"""What a league's waiver claims went for, in words, on made-up claims."""

from dataclasses import replace
from typing import Any

import pytest

from sportstools.review.claim_report import (
    SHOWN,
    claim_cells,
    dollars,
    next_bid_lines,
    rest_line,
    rows,
    summary_lines,
    text_lines,
)
from sportstools.review.claims import Bid, ClaimsSummary, PositionPrice, WonClaim

# Roster 4 has no manager, so no name, and roster 9 is not in the league any more.
NAMES = {1: "your team", 2: "Rival Manager", 3: "Third Team", 4: "team 4"}
BUDGET = "You are over the budget for this transaction."


def claim(bid: int, next_bid: Bid | None = None, **fields: Any) -> WonClaim:
    """Deep Reserve, claimed in week 3 by the owner unless `fields` says otherwise."""
    return replace(WonClaim("1", 3, "203", "Deep Reserve", "TE", 1, bid, next_bid), **fields)


def summary(**fields: object) -> ClaimsSummary:
    values: dict[str, object] = {
        "claims": 12,
        "yours": 3,
        "median": 7.5,
        "highest": 61,
        "free": 2,
        "middle": (2.5, 15),
        "contested": 6,
        "beaten": 6,
        "gap": 4,
        "positions": (PositionPrice("RB", 5, 12), PositionPrice("WR", 7, 2.5)),
    }
    return ClaimsSummary(**(values | fields))  # type: ignore[arg-type]


def test_dollars_show_cents_only_when_there_are_some() -> None:
    assert [dollars(value) for value in (0, 7, 7.0, 2.5, 100)] == [
        "$0",
        "$7",
        "$7",
        "$2.50",
        "$100",
    ]


def test_what_a_leagues_claims_went_for_in_a_few_sentences() -> None:
    assert summary_lines(summary()) == [
        (
            "12 waiver claims went through in the league, 3 of them yours. The median winning "
            "bid was $7.50, and the highest $61. The middle half went for $2.50 to $15. 2 went "
            "for $0."
        ),
        (
            "Sleeper lists another team's bid for the same player on 6 of them, and the median "
            "gap between the winning bid and the next was $4."
        ),
        "By position, the median was $12 for RB (5 claims) and $2.50 for WR (7 claims).",
    ]


@pytest.mark.parametrize(
    ("fields", "sentence"),
    [
        ({"yours": 0, "free": 0, "middle": None}, "12 waiver claims went through in the league, "),
        ({"yours": 12}, "12 waiver claims went through in the league, all of them yours. "),
    ],
)
def test_whose_the_claims_were(fields: dict[str, object], sentence: str) -> None:
    assert summary_lines(summary(**fields))[0].startswith(sentence)


def test_what_a_summary_leaves_out() -> None:
    bare = summary(yours=0, free=0, middle=None, positions=())

    assert summary_lines(bare)[0] == (
        "12 waiver claims went through in the league, none of them yours. The median winning bid "
        "was $7.50, and the highest $61."
    )
    assert len(summary_lines(bare)) == 2


def test_claims_that_went_for_the_same() -> None:
    assert "The middle half all went for $1." in summary_lines(summary(middle=(1, 1)))[0]
    free = summary(claims=6, yours=2, median=0, highest=0, free=6, middle=(0, 0))
    assert summary_lines(free)[0] == (
        "6 waiver claims went through in the league, 2 of them yours, each for $0."
    )


def test_one_claim_is_told_in_one_sentence() -> None:
    one = summary(claims=1, yours=1, median=12, highest=12, free=0, middle=None, positions=())

    assert summary_lines(one) == ["1 waiver claim went through in the league: yours, for $12."]
    free = summary(claims=1, yours=0, median=0, highest=0, free=1, middle=None, positions=())
    assert summary_lines(free) == [
        "1 waiver claim went through in the league: another team's, for $0."
    ]


@pytest.mark.parametrize(
    ("fields", "line"),
    [
        (
            {"contested": 0, "beaten": 0, "gap": None},
            "Sleeper lists no other team's bid for any of these players.",
        ),
        (
            {"contested": 1, "beaten": 1, "gap": 3},
            "Sleeper lists another team's bid for the same player on 1 of them, and the gap "
            "between the winning bid and the next was $3.",
        ),
        (
            {"contested": 12, "beaten": 12, "gap": 0},
            "Sleeper lists another team's bid for the same player on each of them, and the median "
            "gap between the winning bid and the next was $0.",
        ),
        (
            {"contested": 6, "beaten": 5, "gap": 2.5},
            "Sleeper lists another team's bid for the same player on 6 of them. On 5 it was no "
            "higher than the winning bid, and there the median gap between the winning bid and "
            "the next was $2.50.",
        ),
        (
            {"contested": 2, "beaten": 0, "gap": None},
            "Sleeper lists another team's bid for the same player on 2 of them, each time a "
            "higher one that failed.",
        ),
        (
            {"contested": 1, "beaten": 0, "gap": None},
            "Sleeper lists another team's bid for the same player on 1 of them, a higher one that "
            "failed.",
        ),
    ],
)
def test_how_close_the_next_bids_came(fields: dict[str, object], line: str) -> None:
    assert summary_lines(summary(**fields))[1] == line


@pytest.mark.parametrize(
    ("won", "line"),
    [
        (claim(20, Bid(12, 2)), "The next bid was Rival Manager's $12, so $13 would have won him."),
        (claim(1, Bid(0, 4)), "The next bid was team 4's $0, a dollar less than yours."),
        # Sleeper's order settled it, so nothing is said about what would have won him.
        (claim(12, Bid(12, 9)), "The next bid was the same: team 9's $12."),
        (claim(0), "Sleeper lists no other bid for him."),
        (
            claim(20, Bid(12, 2), higher=Bid(30, 3, BUDGET)),
            "The next bid was Rival Manager's $12, so $13 would have won him. Third Team's higher "
            f"bid of $30 failed. Sleeper told that team: {BUDGET}",
        ),
        (
            claim(20, higher=Bid(30, 4)),
            "Sleeper lists no lower bid for him. Team 4's higher bid of $30 failed.",
        ),
    ],
)
def test_the_next_bid_on_a_claim_of_the_owners(won: WonClaim, line: str) -> None:
    assert next_bid_lines(won, 1, NAMES) == [line]


@pytest.mark.parametrize(
    ("won", "cell"),
    [
        (claim(20, Bid(12, 2)), "you, over $12 by Rival Manager"),
        (claim(20, Bid(12, 1), winner=2), "Rival Manager, over $12 by you"),
        (claim(12, Bid(12, 2), winner=4), "team 4, level with $12 by Rival Manager"),
        (claim(12, winner=9), "team 9, with no other bid listed"),
        (
            claim(12, winner=2, higher=Bid(30, 1, BUDGET)),
            "Rival Manager, with no lower bid listed. Your higher bid of $30 failed. Sleeper "
            f"says: {BUDGET}",
        ),
        (
            claim(12, Bid(3, 1), winner=2, higher=Bid(30, 3)),
            "Rival Manager, over $3 by you. Third Team's higher bid of $30 failed.",
        ),
    ],
)
def test_who_won_a_player_and_over_what(won: WonClaim, cell: str) -> None:
    assert claim_cells(won, 1, NAMES) == ("Deep Reserve (TE)", "3", f"${won.bid}", cell)


def test_a_player_without_a_position_is_named_alone() -> None:
    assert claim_cells(claim(1, position=None), 1, NAMES)[0] == "Deep Reserve"


def test_the_table_holds_the_dearest_and_says_how_many_more_there_were() -> None:
    dear = [claim(50 - number) for number in range(SHOWN)]

    assert rest_line([]) is None
    assert rest_line(dear) is None
    assert rest_line([*dear, claim(7)]) == ("These are the 15 dearest. The other one went for $7.")
    assert rest_line([*dear, claim(7), claim(2)]) == (
        "These are the 15 dearest. The other 2 went for $7 or less."
    )
    assert rest_line([*dear, claim(0), claim(0)]) == (
        "These are the 15 dearest. The other 2 went for $0 each."
    )
    assert len(rows([*dear, claim(7)], 1, NAMES)) == SHOWN


def test_the_section_as_the_terminal_prints_it() -> None:
    claims = [
        claim(120, Bid(12, 1), winner=2, name="Sore Catcher", position="WR"),
        claim(5, winner=1),
    ]

    assert text_lines(claims, 1, NAMES) == [
        "  What the waiver claims in the league went for",
        (
            "    2 waiver claims went through in the league, 1 of them yours. The median winning "
            "bid was $62.50, and the highest $120."
        ),
        (
            "    Sleeper lists another team's bid for the same player on 1 of them, and the gap "
            "between the winning bid and the next was $108."
        ),
        "      Player             Week  Winning bid  Who won him, and the next bid",
        "      Sore Catcher (WR)     3         $120  Rival Manager, over $12 by you",
        "      Deep Reserve (TE)     3           $5  you, with no other bid listed",
    ]
    assert text_lines([], 1, NAMES) == []
    many = text_lines([claim(1)] * (SHOWN + 2), 1, NAMES)
    assert many[-1] == "    These are the 15 dearest. The other 2 went for $1 each."
