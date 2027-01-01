"""Players who come off the reserve list in full from the next week (#427). Made-up only."""

from dataclasses import replace

import pytest

from sportstools.projections.outlook import PlayerOutlook
from sportstools.sleeper.lineup import LineupPlayer, TeamLineup
from sportstools.trades.analysis import Limits, Trade, analyze_trade
from sportstools.waivers.returns import Return, off_reserve
from sportstools.waivers.targets import find_targets
from tests.lineup.builders import BEFORE, player, team_lineup
from tests.trades.test_analysis import EVERYONE as TRADED
from tests.trades.test_analysis import ours, theirs, valued
from tests.trades.test_analysis import weeks as trade_weeks
from tests.waivers.test_targets import weeks


def listed(outlook: PlayerOutlook) -> LineupPlayer:
    return LineupPlayer(
        outlook.player_id, outlook.name, outlook.position, outlook.team, outlook.injury_status
    )


def on_reserve(lineup: TeamLineup, *outlooks: PlayerOutlook) -> TeamLineup:
    return replace(lineup, reserve=tuple(listed(outlook) for outlook in outlooks))


def listed_as(name: str, status: str | None, points: float = 10.0) -> PlayerOutlook:
    return replace(player(name, "WR", points), injury_status=status)


def test_off_the_reserve_list_in_full_from_the_next_week() -> None:
    reserve = [
        listed_as(name, status)
        for name, status in [
            ("Fit", None),
            ("Questionable", "Questionable"),
            ("Out", "Out"),
            ("Doubtful", "doubtful"),
            ("Injured", "IR"),
            ("Suspended", "Sus"),
            ("Unable", "PUP"),
            ("Away", "NA"),
            ("Holdout", "DNR"),
        ]
    ]
    bench = [listed_as("Bench Out", "Out"), listed_as("Bench Fit", None)]
    starter = listed_as("Starter Doubtful", "Doubtful")
    lineup = on_reserve(team_lineup([("WR", starter)], bench), *reserve)

    found = off_reserve(lineup, [15, 16, 17])

    back = Return(placed=15, earliest=16, chances={16: 1.0, 17: 1.0}, injured=False)
    assert found == dict.fromkeys(
        ["Starter Doubtful", "Bench Out", "Fit", "Questionable", "Out", "Doubtful"], back
    )
    # With no week after the one looked at, nobody comes back in one.
    assert off_reserve(lineup, [17]) == {}


@pytest.mark.parametrize("status", [None, "Out", "Doubtful"])
def test_a_player_on_the_reserve_list_counts_in_full_from_the_next_week(
    status: str | None,
) -> None:
    backup, wire = player("Backup", "WR", 2.0), player("Wire", "WR", 12.0)
    star = listed_as("Star", status, 20.0)
    each = [backup, star, wire]
    lineup = on_reserve(team_lineup([("WR", backup)]), star)

    def gains(returns: dict[str, Return]) -> list[float]:
        found = find_targets(
            lineup,
            ["Wire"],
            weeks(each, each, each),
            BEFORE,
            open_spots=1,
            returns=returns,
            roster_limit=3,
        )
        return [round(week.gain, 6) for week in found.targets[0].weeks]

    # Counted nowhere, Star leaves Wire 10 points over Backup each week.
    assert gains({}) == [10.0, 10.0, 10.0]
    # From week 16 Star starts in full, and Wire adds nothing then.
    assert gains(off_reserve(lineup, [15, 16, 17])) == [10.0, 0.0, 0.0]


def test_a_move_to_reserve_by_an_out_tag_counts_the_spot_he_takes_from_the_next_week() -> None:
    first, wire = player("First", "WR", 10.0), player("Wire", "WR", 14.0)
    sore = listed_as("Sore", "Out", 12.0)
    each = [first, sore, wire]
    lineup = team_lineup([("WR", first)], [sore])

    advice = find_targets(
        lineup,
        ["Wire"],
        weeks(each, each, each),
        BEFORE,
        reserve_spots=((listed(sore),),),
        returns=off_reserve(lineup, [15, 16, 17]),
        roster_limit=2,
    )

    target = advice.targets[0]
    assert target.to_reserve == (listed(sore),)
    assert (
        "Once he no longer qualifies for reserve, often within a week or two, he has to come off "
        "it and takes a roster spot again, or Sleeper locks your roster to adds and claims. The "
        "player worth least goes then, which the total counts from the next week."
    ) in target.reasons
    assert not [reason for reason in target.reasons if "is not counted" in reason]


def test_a_player_got_from_their_reserve_list_listed_out_counts_from_the_next_week() -> None:
    hurt = listed_as("Hurt Back", "Out", 20.0)
    hurt = replace(hurt, position="RB")
    everyone = (*TRADED, hurt)
    them = on_reserve(theirs(), hurt)

    def gains(returns: dict[str, Return]) -> list[float]:
        analysis = analyze_trade(
            ours(),
            them,
            Trade(("Spare Wide",), ("Hurt Back",)),
            trade_weeks(everyone, everyone, everyone),
            BEFORE,
            values=valued(*everyone),
            limits=Limits(roster=3, reserve=1),
            returns=returns,
        )
        return [round(week.gain, 6) for week in analysis.yours.weeks]

    assert gains({}) == [0.0, 0.0, 0.0]
    # He goes on your reserve list and from week 16 takes Weak Back's slot: 20 points for 5.
    assert gains(off_reserve(them, [15, 16, 17])) == [0.0, 15.0, 15.0]
