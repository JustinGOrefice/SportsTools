"""The team's own players on injured reserve in the waiver targets (#365). Made-up players only."""

from collections.abc import Sequence
from dataclasses import replace

import pytest

from sportstools.projections.outlook import PlayerOutlook
from sportstools.sleeper.lineup import LineupPlayer, TeamLineup
from sportstools.waivers.returns import Return, kept
from sportstools.waivers.targets import WeekGain, back_on_roster, find_targets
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
    assert kept([0.6], 1, 2) == (1.0, 1.0)
    assert kept([], 0, 2) == (1.0, 1.0)


def test_the_player_worth_least_stays_while_nobody_needs_his_spot() -> None:
    # One player back six times in ten, into a full roster.
    assert kept([0.6], 0, 2) == pytest.approx((0.4, 1.0))
    # Two players back half the time each: the second worth least goes only when both are.
    assert kept([0.5, 0.5], 0, 3) == pytest.approx((0.25, 0.75, 1.0))
    # A team over its limit frees no spot for them.
    assert kept([0.5], -2, 1) == pytest.approx((0.5,))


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
    worth = {"First": 30.0, "Second": 18.0}

    def week(number: int, limit: int | None) -> tuple[TeamLineup, dict[str, PlayerOutlook]]:
        return back_on_roster(
            lineup, outlooks, number, {"Star": BACK}, limit=limit, worth=worth.get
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
    worth = {"First": 30.0, "Wire": 15.0, "Star": 40.0}

    team, found = back_on_roster(
        lineup, outlooks, 17, {"Star": BACK}, limit=2, worth=worth.get, moved={"Star"}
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
