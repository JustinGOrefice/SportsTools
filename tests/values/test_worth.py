from collections.abc import Mapping

import pytest

from sportstools.projections.outlook import PlayerOutlook
from sportstools.values.worth import (
    Replacement,
    healed,
    league_values,
    replacement_levels,
    season_points,
)


def outlook(
    player_id: str,
    position: str,
    points: float | None,
    *,
    injury: str | None = None,
    bye: bool = False,
) -> PlayerOutlook:
    return PlayerOutlook(
        player_id,
        f"Player {player_id}",
        position=position,
        team="KC",
        injury_status=injury,
        points=points,
        spread=None if points is None else 5.0,
        bye=bye,
    )


def week(*outlooks: PlayerOutlook) -> Mapping[str, PlayerOutlook]:
    return {item.player_id: item for item in outlooks}


def test_dedicated_slots_start_the_best_at_each_position() -> None:
    levels = replacement_levels(
        ["QB", "RB", "RB"], 3, {"QB": [30, 20, 10, 5], "RB": list(range(10))}
    )

    assert levels["QB"] == Replacement("QB", starters=3, points=5)
    assert levels["QB"].rank == 4
    # Two running back slots for each of three teams start the six best.
    assert levels["RB"] == Replacement("RB", starters=6, points=3)


def test_a_flex_slot_takes_the_best_left_at_any_position_it_takes() -> None:
    points = {"RB": [20, 18, 9, 5], "WR": [19, 12, 11, 2], "TE": [8, 3, 1]}

    levels = replacement_levels(["RB", "WR", "TE", "FLEX"], 2, points)

    # The two flex slots go to the WR worth 11 and then the RB worth 9, over the TE worth 1.
    assert levels["WR"] == Replacement("WR", starters=3, points=2)
    assert levels["RB"] == Replacement("RB", starters=3, points=5)
    assert levels["TE"] == Replacement("TE", starters=2, points=1)


def test_the_narrowest_flex_slot_is_filled_first() -> None:
    # SUPER_FLEX would take the RB worth 15 first if it were filled before the FLEX slot.
    points = {"QB": [10], "RB": [15, 1], "WR": [14, 0]}

    levels = replacement_levels(["SUPER_FLEX", "FLEX"], 1, points)

    assert (levels["RB"].starters, levels["WR"].starters, levels["QB"].starters) == (1, 1, 0)
    assert levels["QB"].points == 10


def test_a_position_every_player_of_starts_has_a_replacement_worth_nothing() -> None:
    levels = replacement_levels(["QB", "QB"], 2, {"QB": [20, 10, 5]})

    assert levels["QB"] == Replacement("QB", starters=3, points=0.0)


def test_slots_for_positions_without_projections_are_left_out() -> None:
    levels = replacement_levels(["DEF", "IDP_FLEX", "K"], 2, {"K": [9, 8, 7]})

    assert set(levels) == {"K"}
    assert levels["K"].points == 7


def test_a_position_with_a_slot_and_no_players_is_worth_nothing_to_replace() -> None:
    assert replacement_levels(["TE"], 2, {}) == {"TE": Replacement("TE", 0, 0.0)}


def test_season_points_count_the_weeks_a_player_can_play() -> None:
    weeks = [
        week(outlook("1", "WR", 10), outlook("2", "WR", 8, injury="Out"), outlook("3", "RB", 9)),
        week(outlook("1", "WR", None, bye=True), outlook("2", "WR", 8), outlook("3", "RB", 9)),
        week(outlook("1", "WR", 11), outlook("2", "WR", 8), outlook("3", "RB", 9, injury="IR")),
    ]

    totals = season_points(weeks)

    assert totals["1"][1:] == (21, 2)
    # Out this week, and back in the weeks after.
    assert totals["2"][1:] == (16, 2)
    # A status that is not only this week's still counts in the week it is given for.
    assert totals["3"][1:] == (18, 2)


def test_injured_reserve_counts_nothing_in_any_week() -> None:
    weeks = [week(outlook("1", "RB", 12, injury="IR")), week(outlook("1", "RB", 12, injury="IR"))]

    assert season_points(weeks)["1"][1:] == (0, 0)


def test_a_player_never_projected_is_left_out() -> None:
    assert season_points([week(outlook("1", "WR", None)), week(outlook("1", "WR", None))]) == {}
    assert season_points([]) == {}


def test_healed_drops_only_the_statuses_that_cover_this_week() -> None:
    found = healed(
        week(outlook("1", "WR", 5, injury="Doubtful"), outlook("2", "WR", 5, injury="IR"))
    )

    assert found["1"].injury_status is None
    assert found["2"].injury_status == "IR"


def test_league_values_set_each_player_against_his_position() -> None:
    weeks = [
        week(
            outlook("1", "QB", 25),
            outlook("2", "QB", 20),
            outlook("3", "QB", 15),
            outlook("4", "WR", 18),
            outlook("5", "WR", 9),
            outlook("6", "WR", 4),
            outlook("7", "DEF", 10),
        )
    ]

    values = league_values(["QB", "WR"], 2, (15,), weeks)

    ranked = [(value.player_id, value.value) for value in values.values]
    assert ranked == [("4", 14), ("1", 10), ("2", 5), ("5", 5), ("3", 0), ("6", 0)]
    assert values.weeks == (15,)
    assert values.teams == 2
    # A team defence is not valued.
    assert values.get("7") is None
    assert values.get("4") is not None


@pytest.mark.parametrize("teams", [1, 12])
def test_a_league_with_no_players_has_no_values(teams: int) -> None:
    values = league_values(["QB"], teams, (15,), [{}])

    assert values.values == ()
    assert values.replacements == {"QB": Replacement("QB", 0, 0.0)}
