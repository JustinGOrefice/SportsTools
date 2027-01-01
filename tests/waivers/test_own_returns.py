"""The team's own players on injured reserve in the waiver targets (#365). Made-up players only."""

from collections.abc import Sequence
from dataclasses import replace

import pytest

from sportstools.projections.outlook import PlayerOutlook
from sportstools.sleeper.lineup import LineupPlayer, TeamLineup
from sportstools.waivers.returns import Return, kept
from sportstools.waivers.targets import (
    WeekGain,
    _spot_reason,
    _week_change,
    back_on_roster,
    find_targets,
)
from tests.lineup.builders import BEFORE, player, team_lineup
from tests.waivers.test_targets import weeks

# Back by week 16 six times in ten, and by week 17 eight times in ten.
BACK = Return(placed=11, earliest=16, chances={16: 0.6, 17: 0.8})


def listed(outlook: PlayerOutlook) -> LineupPlayer:
    return LineupPlayer(
        outlook.player_id, outlook.name, outlook.position, outlook.team, outlook.injury_status
    )


def on_reserve(lineup: TeamLineup, *outlooks: PlayerOutlook) -> TeamLineup:
    return replace(lineup, reserve=tuple(listed(outlook) for outlook in outlooks))


def star() -> PlayerOutlook:
    return replace(player("Star", "WR", 20.0), injury_status="IR")


def gains(found: Sequence[WeekGain]) -> list[float]:
    return [round(week.gain, 6) for week in found]


def test_nobody_goes_while_the_roster_has_a_spot_for_each_player_back() -> None:
    assert kept(["First", "Second"], {"Star": 0.6}, 3, ["Second", "First", "Star"]) == {}
    assert kept(["First"], {}, 1, ["First"]) == {}


def test_the_player_worth_least_stays_while_nobody_needs_his_spot() -> None:
    # One player back six times in ten, into a full roster: Second goes when he is.
    assert kept(["First", "Second"], {"Star": 0.6}, 2, ["Second", "First", "Star"]) == (
        pytest.approx({"Second": 0.4})
    )
    # Two players back half the time each: the one worth least goes when either is, the next
    # only when both are.
    found = kept(["A", "B", "C"], {"X": 0.5, "Y": 0.5}, 3, ["A", "B", "C", "X", "Y"])
    assert found == pytest.approx({"A": 0.25, "B": 0.75})
    # A team over its limit frees no spot for him, and nobody goes for those it holds now.
    assert kept(["A", "B", "C"], {"X": 0.5}, 1, ["A", "B", "X", "C"]) == pytest.approx({"A": 0.5})


def test_a_player_back_who_is_worth_least_is_the_one_who_goes() -> None:
    # Star is back six times in ten into a full roster, and worth less than either player there,
    # so he goes himself and nobody else does.
    assert kept(["First", "Second"], {"Star": 0.6}, 2, ["Star", "Second", "First"]) == {"Star": 0.0}


@pytest.mark.parametrize("where", ["bench", "reserve list"])
def test_your_own_player_on_injured_reserve_counts_from_the_week_he_may_return(
    where: str,
) -> None:
    backup, wire, hurt = player("Backup", "WR", 2.0), player("Wire", "WR", 12.0), star()
    each = [backup, hurt, wire]
    lineup = team_lineup([("WR", backup)], [hurt] if where == "bench" else [])
    if where == "reserve list":
        lineup = on_reserve(lineup, hurt)

    def advice(returns: dict[str, Return]) -> list[float]:
        found = find_targets(
            lineup,
            ["Wire"],
            weeks(each, each, each),
            BEFORE,
            open_spots=1,
            returns=returns,
            roster_limit=3,
        )
        assert [target.player.name for target in found.targets] == ["Wire"]
        return gains(found.targets[0].weeks)

    # Counted as out for the season, Star leaves Wire 10 points over Backup each week.
    assert advice({}) == [10.0, 10.0, 10.0]
    # Counted from week 16 at 12 and then 16 points, Star starts over Wire then.
    assert advice({"Star": BACK}) == [10.0, 0.0, 0.0]


def test_a_player_back_from_the_reserve_list_takes_the_spot_of_the_one_worth_least() -> None:
    first, second = player("First", "WR", 10.0), player("Second", "WR", 6.0)
    hurt = star()
    lineup = on_reserve(team_lineup([("WR", first), ("WR", second)]), hurt)
    outlooks = {item.player_id: item for item in (first, second, hurt)}

    def week(number: int, limit: int | None) -> tuple[TeamLineup, dict[str, PlayerOutlook]]:
        return back_on_roster(
            lineup, outlooks, number, {"Star": BACK}, limit=limit, order=lambda: ["Second", "First"]
        )

    # Not back before week 16: no change.
    team, found = week(15, 2)
    assert team == lineup
    assert found == outlooks
    # In week 16 he joins the bench. The roster is full, so Second counts the four times in ten
    # that Star is not back.
    team, found = week(16, 2)
    assert [player.player_id for player in team.bench] == ["Star"]
    assert found["Second"].points == pytest.approx(6.0 * 0.4)
    assert found["First"].points == 10.0
    # With an open spot, or no limit known, nobody goes.
    for limit in (3, None):
        assert week(17, limit)[1]["Second"].points == 6.0


def test_a_player_moved_to_reserve_takes_a_roster_spot_again_once_back() -> None:
    first, wire, hurt = player("First", "WR", 10.0), player("Wire", "WR", 5.0), star()
    # Star is on the bench, and a move sends him to reserve for Wire: he holds no spot.
    lineup = team_lineup([("WR", first)], [hurt, wire])
    outlooks = {item.player_id: item for item in (first, hurt, wire)}
    team, found = back_on_roster(
        lineup,
        outlooks,
        17,
        {"Star": BACK},
        limit=2,
        order=lambda: ["Wire", "Star", "First"],
        moved={"Star"},
    )

    assert team == lineup
    assert found["Wire"].points == pytest.approx(5.0 * 0.2)
    assert found["First"].points == 10.0
    assert found["Star"] == hurt


def test_a_move_to_reserve_says_that_the_spot_his_return_takes_is_counted() -> None:
    first, wire, hurt = player("First", "WR", 10.0), player("Wire", "WR", 14.0), star()
    each = [first, hurt, wire]

    advice = find_targets(
        team_lineup([("WR", first)], [hurt]),
        ["Wire"],
        weeks(each, each, each),
        BEFORE,
        reserve_spots=((listed(hurt),),),
        returns={"Star": BACK},
        roster_limit=2,
    )

    target = advice.targets[0]
    assert target.to_reserve == (listed(hurt),)
    assert target.drop is None
    # Wire adds 4 over First while Star is out. Once Star may be back, Wire still starts over
    # First when Star does not, and counts only the times he stays on the roster.
    assert target.weeks[0].gain == pytest.approx(4.0)
    assert target.weeks[1].gain < 4.0
    assert (
        "Once he is back from injured reserve he takes a roster spot again, and the player worth "
        "least goes then. The total counts that each week at the chance that he is back by then."
    ) in target.reasons
    assert not [reason for reason in target.reasons if "which is not counted" in reason]


def test_a_move_to_reserve_of_a_player_whose_return_is_not_known_says_it_is_not_counted() -> None:
    first, wire, hurt = player("First", "WR", 10.0), player("Wire", "WR", 14.0), star()
    each = [first, hurt, wire]

    advice = find_targets(
        team_lineup([("WR", first)], [hurt]),
        ["Wire"],
        weeks(each, each),
        BEFORE,
        reserve_spots=((listed(hurt),),),
        roster_limit=2,
    )

    assert (
        "Once he is fit he has to come off reserve, and somebody else has to go then, which is "
        "not counted."
    ) in advice.targets[0].reasons


SPOT_REASON = (
    "Star may come off your reserve list in these weeks, and would need a roster spot. With this "
    "move taking the room, the player worth least goes then, which the total counts at the "
    "chance that each is back."
)


@pytest.mark.parametrize(("limit", "said"), [(2, True), (3, False)])
def test_a_pickup_into_the_last_spot_a_player_back_from_the_reserve_list_needs_says_so(
    limit: int, *, said: bool
) -> None:
    first, wire, hurt = player("First", "WR", 10.0), player("Wire", "WR", 8.0), star()
    each = [first, hurt, wire]
    # An empty WR slot for Wire to fill, and Star on the reserve list.
    lineup = on_reserve(team_lineup([("WR", first), ("WR", None)]), hurt)

    advice = find_targets(
        lineup,
        ["Wire"],
        weeks(each, each, each),
        BEFORE,
        open_spots=limit - 1,
        returns={"Star": BACK},
        roster_limit=limit,
    )

    target = advice.targets[0]
    assert target.drop is None
    # With a spot left over for Star, nothing is said of it.
    assert (SPOT_REASON in target.reasons) is said


def test_a_starter_moved_to_reserve_counts_toward_the_spots_the_players_back_need() -> None:
    first, wire, hurt = player("First", "WR", 10.0), player("Wire", "WR", 8.0), star()
    # Sore, listed IR in a starting slot, moves to reserve for Wire. He and Star, on the reserve
    # list, both need a spot once back, and the roster has room for one.
    sore = replace(player("Sore", "WR", 15.0), injury_status="IR")
    each = [first, sore, hurt, wire]
    lineup = on_reserve(team_lineup([("WR", first), ("WR", sore)]), hurt)

    advice = find_targets(
        lineup,
        ["Wire"],
        weeks(each, each, each),
        BEFORE,
        reserve_spots=((listed(sore),),),
        returns={"Star": BACK, "Sore": BACK},
        roster_limit=3,
    )

    target = advice.targets[0]
    assert target.to_reserve == (listed(sore),)
    assert SPOT_REASON in target.reasons


def test_two_players_back_from_the_reserve_list_are_named_together() -> None:
    assert _spot_reason(["Star", "Sore"]) == (
        "Star and Sore may come off your reserve list in these weeks, and would need a roster "
        "spot each. With this move taking the room, the player worth least goes then, which the "
        "total counts at the chance that each is back."
    )


def test_a_week_the_spot_costs_the_lineup_says_why_with_nobody_dropped() -> None:
    week = WeekGain(week=16, gain=-1.6, slot=None, points=None, leaver=None, variance=0.0)

    assert _week_change(week, None) == (
        "Week 16: your lineup loses 1.6 points, as a player coming off your reserve list by then "
        "needs the roster spot this move fills."
    )
