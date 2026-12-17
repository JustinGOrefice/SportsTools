from collections.abc import Mapping

import pytest

from sportstools.projections.outlook import PlayerOutlook
from sportstools.values.ages import AgeCurve
from sportstools.values.worth import (
    Later,
    Replacement,
    healed,
    later_value,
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

    assert (totals["1"].points, totals["1"].weeks, totals["1"].rate) == (21, 2, 10.5)
    # Out this week, and back in the weeks after. His rate is what he scores if he plays.
    assert (totals["2"].points, totals["2"].weeks, totals["2"].rate) == (16, 2, 8)
    # A status that is not only this week's still counts in the week it is given for.
    assert (totals["3"].points, totals["3"].weeks) == (18, 2)


def test_injured_reserve_counts_nothing_in_any_week() -> None:
    weeks = [week(outlook("1", "RB", 12, injury="IR")), week(outlook("1", "RB", 12, injury="IR"))]

    found = season_points(weeks)["1"]

    assert (found.points, found.weeks) == (0, 0)
    # What he would score if he played still counts toward the seasons after this one.
    assert found.rate == 12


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


def flat(factor: float, position: str = "WR") -> AgeCurve:
    return AgeCurve(position, {25: factor})


def test_later_value_counts_each_later_season_he_would_start() -> None:
    later = Later(2026, {}, {})

    # Ten points a game over the replacement player, for three seasons of 17 games.
    assert later_value(20, 25, flat(1.0), 10, later) == pytest.approx(510)
    # 16, 12.8 and 10.24 a game: 6, 2.8 and 0.24 over the replacement player.
    assert later_value(20, 25, flat(0.8), 10, later) == pytest.approx(153.68)
    # A season he would not start counts nothing, not less than nothing.
    assert later_value(20, 25, flat(0.4), 10, later) == 0


def test_later_value_follows_the_curve_by_age_and_the_season_lengths() -> None:
    curve = AgeCurve("RB", {24: 1.0, 25: 0.5})
    later = Later(2019, {}, {}, seasons=2)

    # At 24 he keeps his rate into 2020, of 16 games; at 25 he halves it into 2021, of 17.
    assert later_value(20, 24, curve, 0, later) == pytest.approx(20 * 16 + 10 * 17)


def test_league_values_add_the_later_seasons_in_a_dynasty_league() -> None:
    weeks = [
        week(
            outlook("1", "WR", 20),
            outlook("2", "WR", 18),
            outlook("3", "WR", 10),
            outlook("4", "QB", 15),
        )
    ]
    curves = {"WR": AgeCurve("WR", {22: 1.0, 30: 0.5})}
    later = Later(2026, {"1": 30, "2": 22, "3": 22, "4": 27}, curves, seasons=1)

    values = league_values(["WR", "QB"], 2, (15,), weeks, later)

    # The older receiver is worth more this season and less after it.
    found = {value.player_id: value for value in values.values}
    assert (found["1"].value, found["1"].later) == (10, 0)
    assert (found["2"].value, found["2"].later) == (8, 8 * 17)
    assert found["2"].total == 8 + 8 * 17
    # No curve at his position: nothing is counted after this season.
    assert found["4"].later is None
    assert found["4"].total == found["4"].value
    assert [value.player_id for value in values.values] == ["2", "4", "1", "3"]
    assert values.later() == {"1": 0, "2": 136, "3": 0}
    assert values.later_seasons == 1


def test_a_player_without_an_age_has_no_later_value() -> None:
    weeks = [week(outlook("1", "WR", 20), outlook("2", "WR", 10))]
    later = Later(2026, {}, {"WR": flat(1.0)})

    values = league_values(["WR"], 1, (15,), weeks, later)

    assert values.get("1") is not None
    assert values.later() == {}


def test_league_values_count_no_later_seasons_unless_asked() -> None:
    values = league_values(["WR"], 1, (15,), [week(outlook("1", "WR", 20))])

    assert values.later_seasons == 0
    assert values.later() == {}
