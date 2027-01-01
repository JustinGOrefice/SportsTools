"""Trades with players on injured reserve who may be back (#365). Made-up players only."""

from dataclasses import replace

import pytest

from sportstools.trades.analysis import Limits, Trade, analyze_trade
from sportstools.trades.report import BACK_LINEUPS_NOTE
from sportstools.waivers.returns import Return
from tests.lineup.builders import BEFORE, player
from tests.trades.test_analysis import (
    BACKUP_RB,
    GOOD_RB,
    SPARE_WR,
    STAR_WR,
    THEIR_WR,
    WEAK_RB,
    listed,
    ours,
    theirs,
    valued,
    weeks,
)

HURT = replace(player("Hurt Back", "RB", 20.0), injury_status="IR")
EVERYONE = (WEAK_RB, STAR_WR, SPARE_WR, GOOD_RB, THEIR_WR, BACKUP_RB, HURT)
# Back by week 16 half the time, and no more after it.
BACK = Return(placed=11, earliest=16, chances={16: 0.5, 17: 0.5})


def their_team_with_him_on_reserve() -> object:
    return replace(theirs(), reserve=(listed(HURT),))


@pytest.mark.parametrize(
    ("returns", "gains"), [({}, [0.0, 0.0, 0.0]), ({"Hurt Back": BACK}, [0.0, 5.0, 5.0])]
)
def test_a_player_got_from_their_reserve_list_counts_from_the_week_he_may_be_back(
    returns: dict[str, Return], gains: list[float]
) -> None:
    analysis = analyze_trade(
        ours(),
        replace(theirs(), reserve=(listed(HURT),)),
        Trade(("Spare Wide",), ("Hurt Back",)),
        weeks(EVERYONE, EVERYONE, EVERYONE),
        BEFORE,
        values=valued(*EVERYONE),
        limits=Limits(roster=3, reserve=1),
        returns=returns,
    )

    # He goes on your reserve list, and from week 16 takes Weak Back's slot half the time: 10
    # points for Weak Back's 5. Spare Wide only sat on the bench.
    assert [round(week.gain, 6) for week in analysis.yours.weeks] == gains


def test_the_other_team_loses_its_player_on_reserve_from_the_week_he_may_be_back() -> None:
    analysis = analyze_trade(
        ours(),
        replace(theirs(), reserve=(listed(HURT),)),
        Trade(("Spare Wide",), ("Hurt Back",)),
        weeks(EVERYONE, EVERYONE, EVERYONE),
        BEFORE,
        values=valued(*EVERYONE),
        limits=Limits(roster=3, reserve=1),
        returns={"Hurt Back": BACK},
    )

    # Half the time he would have been back to start over Good Back's 14 at RB: 10 points
    # against Good Back's 14, so they lose nothing at RB. Spare Wide's 12 beats Their Wide's 6.
    assert [round(week.gain, 6) for week in analysis.theirs.weeks] == [6.0, 6.0, 6.0]


def test_the_note_says_the_lineups_count_him_from_the_week_he_may_be_back() -> None:
    assert "count a player on injured reserve on either team the same way" in BACK_LINEUPS_NOTE
