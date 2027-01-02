import math
import random
from collections.abc import Mapping
from dataclasses import replace

import pytest

from sportstools.lineup.playoffs import Out
from sportstools.projections.outlook import PlayerOutlook
from sportstools.values.ages import AgeCurve
from sportstools.values.worth import (
    Comeback,
    DraftedRookie,
    Ended,
    Later,
    LaterWorth,
    Replacement,
    added_over,
    healed,
    later_alone,
    later_value,
    later_values,
    league_values,
    replacement_levels,
    season_points,
    with_drafted,
)
from sportstools.waivers.returns import Return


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
    # A slot for punters, which the projections do not cover.
    levels = replacement_levels(["P", "K"], 2, {"K": [9, 8, 7]})

    assert set(levels) == {"K"}
    assert levels["K"].points == 7


def test_a_team_defence_slot_is_valued() -> None:
    levels = replacement_levels(["DEF"], 2, {"DEF": [9, 8, 7]})

    assert levels == {"DEF": Replacement("DEF", 2, 7)}


def test_defenders_slots_are_valued_the_narrowest_first() -> None:
    points = {"DL": [6, 5, 4, 1], "LB": [9, 8, 3], "DB": [2]}

    levels = replacement_levels(["DL", "IDP_FLEX"], 2, points)

    # The linemen's slot takes 6 and 5, and the flex the best left of any: 9 and 8.
    assert levels == {
        "DL": Replacement("DL", 2, 4),
        "LB": Replacement("LB", 2, 3),
        "DB": Replacement("DB", 0, 2),
    }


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


def test_season_points_count_each_week_at_its_weight() -> None:
    """As in a league that cuts a team each week, where a week counts at the chance the team
    is still in then. How many weeks he plays, and his rate, are his own."""
    weeks = [
        week(outlook("1", "WR", 10), outlook("2", "WR", 8, injury="Out")),
        week(outlook("1", "WR", None, bye=True), outlook("2", "WR", 8)),
        week(outlook("1", "WR", 11), outlook("2", "WR", 8)),
    ]

    totals = season_points(weeks, [1.0, 0.5, 0.25])

    assert totals["1"].points == pytest.approx(10 + 0.25 * 11)
    assert (totals["1"].weeks, totals["1"].rate) == (2, 10.5)
    assert totals["2"].points == pytest.approx(0.5 * 8 + 0.25 * 8)
    assert (totals["2"].weeks, totals["2"].rate) == (2, 8)
    with pytest.raises(ValueError, match="zip"):
        season_points(weeks, [1.0, 0.5])


def test_a_questionable_player_counts_his_cut_this_week_and_not_in_his_rate() -> None:
    hurt = replace(outlook("1", "WR", 8.9, injury="Questionable"), questionable_cut=1.1)
    weeks = [week(hurt), week(outlook("1", "WR", 10))]

    found = season_points(weeks)["1"]

    assert (found.points, found.weeks) == (pytest.approx(18.9), 2)
    assert found.rate == pytest.approx(10)


def test_injured_reserve_counts_nothing_in_any_week() -> None:
    weeks = [week(outlook("1", "RB", 12, injury="IR")), week(outlook("1", "RB", 12, injury="IR"))]

    found = season_points(weeks)["1"]

    assert (found.points, found.weeks) == (0, 0)
    # What he would score if he played still counts toward the seasons after this one.
    assert found.rate == 12


def test_injured_reserve_counts_his_projection_times_the_chance_he_is_back() -> None:
    hurt = outlook("1", "RB", 12, injury="IR")
    weeks = [week(hurt), week(hurt), week(hurt)]

    found = season_points(weeks, backs=[{}, {"1": 0.25}, {"1": 0.5}])["1"]

    # Nothing this week, then a quarter and a half of his projection.
    assert (found.points, found.weeks) == (pytest.approx(9), 2)
    assert found.rate == 12


def test_the_chance_he_is_back_counts_only_while_he_is_ruled_out() -> None:
    weeks = [week(outlook("1", "RB", 12)), week(outlook("1", "RB", 12))]

    found = season_points(weeks, backs=[{"1": 0.25}, {"1": 0.5}])["1"]

    assert (found.points, found.weeks) == (24, 2)
    assert found.against == (1, 1)


def test_injured_reserve_counts_from_the_week_he_may_return() -> None:
    """Player 1 is on injured reserve and may play from week 16, with a chance of 0.19 to be
    back then and 0.32 by week 17. Player 2 is on it with no week counted that he may play."""
    hurt = outlook("1", "WR", 20, injury="IR")
    out = outlook("2", "WR", 15, injury="IR")
    weeks = [week(hurt, out, outlook("3", "WR", 5)) for _ in range(3)]
    returns = {
        "1": Return(11, 16, {16: 0.19, 17: 0.32}),
        "2": Return(14, 18, {18: 0.19}),
    }
    curves = {"WR": AgeCurve("WR", {22: (1.0, 1.0, 1.0)}, 24)}
    later = Later(2026, {"1": 22, "2": 22, "3": 22}, curves)

    values = league_values(["WR"], 1, (15, 16, 17), weeks, later, returns=returns)

    found = {value.player_id: value for value in values.values}
    assert (found["1"].points, found["1"].weeks) == (pytest.approx(20 * 0.51), 2)
    assert found["1"].back == Comeback(16, 0.32)
    # His later seasons go by his projection in full.
    assert found["1"].rate == 20
    assert found["1"].later == pytest.approx((20 - 15) * 17 * 2)
    # No week he may play is counted: he counts nothing, and is not marked.
    assert (found["2"].points, found["2"].back) == (0, None)
    assert found["3"].back is None


def test_without_returns_injured_reserve_counts_nothing() -> None:
    weeks = [week(outlook("1", "WR", 20, injury="IR"), outlook("2", "WR", 5))]

    found = league_values(["WR"], 1, (15,), weeks).get("1")

    assert found is not None
    assert (found.points, found.weeks, found.back) == (0, 0, None)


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
    # A team defence is not valued in a league that starts none.
    assert values.get("7") is None
    assert values.get("4") is not None


def test_a_league_that_starts_a_team_defence_values_one() -> None:
    weeks = [week(outlook("7", "DEF", 10), outlook("8", "DEF", 7), outlook("9", "DEF", 4))]

    values = league_values(["DEF"], 2, (15,), weeks)

    ranked = [(value.player_id, value.value) for value in values.values]
    assert ranked == [("7", 6), ("8", 3), ("9", 0)]
    assert values.replacements["DEF"] == Replacement("DEF", starters=2, points=4)


def test_league_values_set_the_replacement_level_from_the_weighted_points() -> None:
    """Player 1 scores 10 in week 15 and is on a bye in week 16, and player 2 scores 6 in
    each. With every week in full player 2 is the one quarterback a team of one starts, but
    with week 16 at half, player 1 is, and player 2 is the replacement."""
    weeks = [
        week(outlook("1", "QB", 10), outlook("2", "QB", 6)),
        week(outlook("1", "QB", None, bye=True), outlook("2", "QB", 6)),
    ]

    full = league_values(["QB"], 1, (15, 16), weeks)
    weighted = league_values(["QB"], 1, (15, 16), weeks, weights={16: 0.5})

    assert full.replacements["QB"] == Replacement("QB", starters=1, points=10)
    assert weighted.replacements["QB"] == Replacement("QB", starters=1, points=9)
    assert [(value.player_id, value.value) for value in weighted.values] == [
        ("1", pytest.approx(1)),
        ("2", 0),
    ]
    assert (weighted.weights, full.weights) == ({16: 0.5}, None)


@pytest.mark.parametrize("teams", [1, 12])
def test_a_league_with_no_players_has_no_values(teams: int) -> None:
    values = league_values(["QB"], teams, (15,), [{}])

    assert values.values == ()
    assert values.replacements == {"QB": Replacement("QB", 0, 0.0)}


def flat(
    growth: float, survival: float = 1.0, oldest: int = 28, availability: float = 1.0
) -> AgeCurve:
    return AgeCurve("WR", {25: (survival, growth, availability)}, oldest)


def test_later_value_counts_each_season_he_would_start_up_to_the_oldest_age() -> None:
    later = Later(2026, {}, {})

    # Ten points a game over the replacement player, for three seasons of 17 games, to 28.
    assert later_value(20, 25, flat(1.0), 10, later) == LaterWorth(pytest.approx(510), 3)
    # 16, 12.8 and 10.24 a game: 6, 2.8 and 0.24 over the replacement player.
    assert later_value(20, 25, flat(0.8), 10, later).points == pytest.approx(153.68)
    # A season he would not start counts nothing, not less than nothing.
    assert later_value(20, 25, flat(0.4), 10, later) == LaterWorth(0, 3)
    # Past the oldest age a player at his position has played at, nothing is counted.
    assert later_value(20, 29, flat(1.0), 10, later) == LaterWorth(0, 0)


def test_later_value_weighs_each_season_by_the_chance_that_he_still_plays() -> None:
    later = Later(2026, {}, {})

    found = later_value(20, 25, flat(1.0, survival=0.5, oldest=27), 10, later)

    # Half a chance of the first season, a quarter of the second.
    assert found.points == pytest.approx((0.5 + 0.25) * 10 * 17)
    assert found.seasons == pytest.approx(0.75)


def test_later_value_follows_the_curve_by_age_and_the_season_lengths() -> None:
    curve = AgeCurve("RB", {24: (1.0, 1.0, 1.0), 25: (1.0, 0.5, 1.0)}, 26)
    later = Later(2019, {}, {})

    # At 24 he keeps his rate into 2020, of 16 games; at 25 he halves it into 2021, of 17.
    assert later_value(20, 24, curve, 0, later).points == pytest.approx(20 * 16 + 10 * 17)


def test_what_a_player_adds_on_average_counts_how_far_he_may_score_from_his_rate() -> None:
    # With no spread, his lead over the replacement player or nothing.
    assert [added_over(rate, 0.0, 10.0) for rate in (14.0, 10.0, 6.0)] == [4.0, 0.0, 0.0]
    # Level with him, he adds 0.4 of the spread: half of the bell curve's mean distance.
    assert added_over(10.0, 5.0, 10.0) == pytest.approx(5.0 / math.sqrt(2 * math.pi))
    # Behind him he still counts for the chance that he beats him, and far ahead just his lead.
    assert 0 < added_over(6.0, 5.0, 10.0) < added_over(10.0, 5.0, 10.0)
    assert added_over(40.0, 5.0, 10.0) == pytest.approx(30.0)
    # What he adds less what the replacement player adds on him is his lead.
    assert added_over(13.0, 5.0, 10.0) - added_over(7.0, 5.0, 10.0) == pytest.approx(3.0)


def test_later_value_counts_the_spread_of_each_season_ahead() -> None:
    curve = replace(flat(1.0, oldest=28), spreads=(0.2, 0.5))
    later = Later(2026, {}, {})

    # The spread is a share of the replacement player's 10 a game: 2 in the first season, 5 in
    # the second and, the last one fitted, in the third.
    found = later_value(9, 25, curve, 10, later)

    each = [added_over(9, spread, 10) * 17 for spread in (2.0, 5.0, 5.0)]
    assert found == LaterWorth(pytest.approx(sum(each)), 3)
    # Without a replacement player there is nobody to beat, and his rate counts in full.
    assert later_value(9, 25, curve, 0, later).points == pytest.approx(9 * 3 * 17)


def test_later_value_takes_off_the_games_he_misses_once_in_each_season() -> None:
    later = Later(2026, {}, {})

    # He plays three games in four. His rate a game played stays at 20, so each of the two
    # seasons counts 10 over the replacement player in three quarters of 17 games.
    found = later_value(20, 25, flat(1.0, oldest=27, availability=0.75), 10, later)

    assert found.points == pytest.approx(2 * 10 * 0.75 * 17)
    # The games he misses are not missed seasons.
    assert found.seasons == 2


def test_later_value_carries_the_rate_a_game_played_and_not_a_team_game() -> None:
    later = Later(2026, {}, {})

    # Growth of 0.9 a season: 18 then 16.2 a game played, each in half the games.
    found = later_value(20, 25, flat(0.9, oldest=27, availability=0.5), 10, later)

    assert found.points == pytest.approx((8 + 6.2) * 0.5 * 17)


def test_a_cap_limits_the_seasons_counted_and_not_the_seasons_projected() -> None:
    later = Later(2026, {}, {}, cap=1)

    assert later_value(20, 25, flat(1.0), 10, later) == LaterWorth(pytest.approx(170), 3)


def test_league_values_add_the_later_seasons_in_a_dynasty_league() -> None:
    weeks = [
        week(
            outlook("1", "WR", 20),
            outlook("2", "WR", 18),
            outlook("3", "WR", 10),
            outlook("4", "QB", 15),
        )
    ]
    curves = {"WR": AgeCurve("WR", {22: (1.0, 1.0, 1.0), 30: (1.0, 0.5, 1.0)}, 31)}
    later = Later(2026, {"1": 30, "2": 22, "3": 22, "4": 27}, curves, cap=1)

    values = league_values(["WR", "QB"], 2, (15,), weeks, later)

    # The older receiver is worth more this season and less after it.
    found = {value.player_id: value for value in values.values}
    assert (found["1"].value, found["1"].later) == (10, 0)
    assert (found["2"].value, found["2"].later) == (8, 8 * 17)
    assert found["2"].total == 8 + 8 * 17
    # He may play to 31: one more season at 30, nine at 22, however many count.
    assert (found["1"].seasons, found["2"].seasons) == (1, 9)
    # No curve at his position: nothing is counted after this season.
    assert found["4"].later is None
    assert found["4"].total == found["4"].value
    assert [value.player_id for value in values.values] == ["2", "4", "1", "3"]
    assert values.later() == {"1": 0, "2": 136, "3": 0}
    assert (values.counts_later, values.later_cap) == (True, 1)


def test_a_player_without_an_age_has_no_later_value() -> None:
    weeks = [week(outlook("1", "WR", 20), outlook("2", "WR", 10))]
    later = Later(2026, {}, {"WR": flat(1.0)})

    values = league_values(["WR"], 1, (15,), weeks, later)

    assert values.get("1") is not None
    assert values.later() == {}


def test_league_values_count_no_later_seasons_unless_asked() -> None:
    values = league_values(["WR"], 1, (15,), [week(outlook("1", "WR", 20))])

    assert (values.counts_later, values.later_cap) == (False, None)
    assert values.later() == {}


def test_once_the_season_is_over_only_the_later_seasons_are_counted() -> None:
    averages = week(
        outlook("1", "WR", 20),
        outlook("2", "WR", 18),
        outlook("3", "WR", 10),
        outlook("4", "QB", 15),
        # No games behind him, so no rate.
        outlook("5", "WR", None),
        # No slot of the league takes a tight end.
        outlook("6", "TE", 9),
    )
    curves = {"WR": AgeCurve("WR", {22: (1.0, 1.0, 1.0), 30: (1.0, 1.0, 1.0)}, 31)}
    later = Later(2026, {"1": 30, "2": 22, "3": 22, "4": 27}, curves, cap=2)

    values = later_values(["WR", "QB"], 2, 18, averages, later)

    assert (values.weeks, values.teams, values.ended) == ((), 2, Ended(2026, 18))
    assert (values.counts_later, values.later_cap) == (True, 2)
    # The third receiver is the first one left out, at ten points a game.
    assert values.replacements["WR"] == Replacement("WR", 2, 10)
    found = {value.player_id: value for value in values.values}
    # The older one is 31 in the only season he has left. The younger counts two of his nine.
    assert (found["1"].later, found["1"].seasons) == (10 * 17, 1)
    assert (found["2"].later, found["2"].seasons) == (8 * 17 * 2, 9)
    assert (found["2"].value, found["2"].points, found["2"].weeks) == (0, 0, 0)
    assert found["2"].rate == 18
    # A quarterback here has no age curve, so no later value, and is listed all the same.
    assert (found["4"].later, found["4"].seasons, found["4"].total) == (None, None, 0)
    assert [value.player_id for value in values.values] == ["2", "1", "3", "4"]
    assert values.later() == {"1": 170, "2": 272, "3": 0}


def test_the_later_values_after_a_season_are_those_a_week_at_the_same_rates_gives() -> None:
    """So nothing moves by itself as the last week goes: only the rates can."""
    rates = week(outlook("1", "WR", 20), outlook("2", "WR", 18), outlook("3", "WR", 10))
    later = Later(2026, {"1": 25, "2": 25, "3": 25}, {"WR": flat(0.9)})

    in_season = league_values(["WR"], 2, (17,), [rates], later)
    after = later_values(["WR"], 2, 18, rates, later)

    assert in_season.ended is None
    assert after.later() == in_season.later()
    # A rookie pick goes by the replacement players' points a game too, and not the weeks'.
    assert after.rates == in_season.rates == {"WR": Replacement("WR", 2, 10)}


def bye_weeks() -> list[Mapping[str, PlayerOutlook]]:
    """Three weeks of three receivers: the best is out in the first and has a bye in the last."""
    return [
        week(outlook("1", "WR", 30, injury="Out"), outlook("2", "WR", 8), outlook("3", "WR", 4)),
        week(outlook("1", "WR", 24), outlook("2", "WR", 10), outlook("3", "WR", 6)),
        week(outlook("1", "WR", None, bye=True), outlook("2", "WR", 12), outlook("3", "WR", 8)),
    ]


def test_an_idle_week_counts_for_nobody_s_points_and_still_sets_his_rate() -> None:
    later = Later(2026, {"1": 25, "2": 25, "3": 25}, {"WR": flat(0.9)})

    full = league_values(["WR"], 2, (15, 16, 17), bye_weeks(), later)
    values = league_values(["WR"], 2, (15, 16, 17), bye_weeks(), later, idle=(15,))

    assert (values.weeks, values.idle) == ((16, 17), (15,))
    assert (full.weeks, full.idle) == ((15, 16, 17), ())
    found = {value.player_id: (value.points, value.weeks, value.rate) for value in values.values}
    # A week's status still covers that week alone, whether or not it counts.
    assert found == {"1": (24, 1, 27), "2": (22, 2, 10), "3": (14, 2, 6)}
    level, first = values.replacements["WR"], values.get("1")
    assert (level.starters, level.points) == (2, 14)
    assert first is not None
    assert first.outlook.injury_status == "Out"
    # What he is worth after this season goes by the rate, so the weeks that count leave it be.
    after, before = values.later(), full.later()
    assert after == before
    assert values.rates == full.rates


def test_a_chance_to_be_back_counts_only_in_the_weeks_that_do() -> None:
    hurt = outlook("1", "WR", 20, injury="IR")
    bye = outlook("1", "WR", None, injury="IR", bye=True)
    weeks = [week(hurt, outlook("2", "WR", 10))] * 2
    this_week = Return(10, 15, {15: 0.5})
    both = Return(10, 15, {15: 0.5, 16: 0.75})

    gone = league_values(
        ["WR"], 1, (15, 16), [weeks[0], weeks[1] | week(bye)], returns={"1": this_week}, idle=(15,)
    )
    back = league_values(["WR"], 1, (15, 16), weeks, returns={"1": both}, idle=(15,))

    found = [
        (value.points, value.weeks, value.back) for value in (gone.get("1"), back.get("1")) if value
    ]
    chance = Comeback(15, 0.75)
    assert found == [(0, 0, None), (15, 1, chance)]


def test_the_first_week_counts_nothing_for_a_player_who_has_played_in_it() -> None:
    later = Later(2026, {"1": 25, "2": 25, "3": 25, "4": 25}, {"WR": flat(0.9)})
    found = week(*(outlook(f"{n}", "WR", points) for n, points in enumerate((20, 15, 12, 11), 1)))
    weeks = [found] * 3

    before = league_values(["WR"], 2, (15, 16, 17), weeks, later)
    after = league_values(["WR"], 2, (15, 16, 17), weeks, later, played={"1", "4"})

    assert after.weeks == before.weeks == (15, 16, 17)
    counted = {value.player_id: (value.points, value.weeks) for value in after.values}
    assert counted == {"1": (40, 2), "2": (45, 3), "3": (36, 3), "4": (22, 2)}
    # The best two start, so the third of them is the replacement, as before anybody played, and
    # over the two weeks the first and the fourth have left he scores 24.
    assert after.replacements["WR"] == Replacement("WR", 2, 36)
    values = {value.player_id: value.value for value in after.values}
    assert values == {"1": 16, "2": 9, "3": 0, "4": -2}
    # What each scores a game takes the week in, and so does what he is worth after the season.
    rates = {value.player_id: value.rate for value in after.values}
    assert rates == {"1": 20, "2": 15, "3": 12, "4": 11}
    kept, was = after.later(), before.later()
    assert kept == was
    assert after.rates == before.rates


def test_a_player_yet_to_play_is_worth_the_same_once_the_replacement_player_has_played() -> None:
    weeks = [week(outlook("1", "QB", 20), outlook("2", "QB", 15))] * 2

    values = league_values(["QB"], 1, (16, 17), weeks, played={"2"})

    first, second = values.get("1"), values.get("2")
    assert first is not None
    assert second is not None
    assert values.replacements["QB"] == Replacement("QB", 1, 30)
    assert (first.value, second.value) == (10, 0)


@pytest.mark.parametrize("seed", range(20))
def test_a_kickoff_changes_what_nobody_else_is_worth(seed: int) -> None:
    rng = random.Random(seed)  # noqa: S311 - made-up players, not a secret
    points = {f"{n}": rng.uniform(5, 25) for n in range(12)}
    places = {player_id: rng.choice(["QB", "RB", "WR"]) for player_id in points}
    out = {player_id for player_id in points if rng.random() < 0.25}
    weeks = [
        week(
            *(
                outlook(
                    player_id,
                    places[player_id],
                    most * rng.uniform(0.5, 1.5),
                    injury="Out" if player_id in out else None,
                )
                for player_id, most in points.items()
            )
        )
        for _ in range(3)
    ]
    weights = {15: 1.0, 16: rng.random(), 17: rng.random()}
    slots, played = ["QB", "RB", "FLEX"], set[str]()

    before = league_values(slots, 2, (15, 16, 17), weeks, weights=weights)
    for player_id in rng.sample(sorted(points), 12):
        played.add(player_id)
        after = league_values(slots, 2, (15, 16, 17), weeks, weights=weights, played=played)

        was = {value.player_id: value for value in before.values}
        now = {value.player_id: value for value in after.values}
        changed = {moved for moved, value in now.items() if value != was[moved]}
        assert changed == {player_id} - out
        assert after.replacements == before.replacements
        before = after


def test_a_player_who_has_played_in_the_last_week_is_worth_nothing_more() -> None:
    weeks = [week(outlook("1", "QB", 20), outlook("2", "QB", 18), outlook("3", "QB", 15))]

    values = league_values(["QB"], 2, (17,), weeks, played={"1"})

    first = values.get("1")
    assert first is not None
    assert (first.points, first.weeks, first.value, first.rate) == (0, 0, 0, 20)


def test_the_weeks_after_one_he_has_played_in_count_as_they_do_for_everybody() -> None:
    weeks = [week(outlook("1", "QB", 20), outlook("2", "QB", 10))] * 4
    weights = {15: 1.0, 16: 0.5, 17: 0.25}

    values = league_values(
        ["QB"], 1, (14, 15, 16, 17), weeks, weights=weights, idle=(15,), played={"1"}
    )

    found = {value.player_id: (value.points, value.weeks) for value in values.values}
    assert found == {"1": (15, 2), "2": (17.5, 3)}


def receivers(*injuries: str | None, weeks: int = 3) -> list[Mapping[str, PlayerOutlook]]:
    """Weeks of four receivers worth 15, 14, 13 and 12 points in each, the first of them with the
    `injuries` given, by number. Two of them start, so the third sets the level."""
    hurt = dict(enumerate(injuries, 1))
    return [
        week(
            *(
                outlook(f"{n}", "WR", points, injury=hurt.get(n))
                for n, points in enumerate((15, 14, 13, 12), 1)
            )
        )
    ] * weeks


@pytest.mark.parametrize("status", ["Out", "Doubtful"])
def test_a_player_ruled_out_this_week_is_set_against_the_weeks_after_it(status: str) -> None:
    before = league_values(["WR"], 2, (15, 16, 17), receivers(status))
    after = league_values(["WR"], 2, (15, 16, 17), receivers(status), played={"1"})

    first = before.get("1")
    assert first is not None
    assert (first.points, first.weeks) == (30, 2)
    # Two weeks of the third best over them, and not three of the one over them all.
    assert (first.replacement, first.value) == (26, 4)
    # His NFL team's kickoff changes nothing for him.
    assert after == before
    # The level for the others is the one it was.
    assert before.replacements["WR"] == Replacement("WR", 2, 36)
    assert {value.player_id: value.value for value in before.values} == {
        "1": 4,
        "2": 6,
        "3": 3,
        "4": 0,
    }


def test_a_week_a_player_is_missing_from_keeps_its_place_among_the_weeks() -> None:
    """He is listed Out this week, missing from the next, and fit in the one after."""
    hurt, gone, fit = receivers("Out")
    weeks = [hurt, {key: found for key, found in gone.items() if key != "1"}, fit]

    found = season_points(weeks)["1"]

    assert (found.expected, found.against) == ((0, 0, 15), (0, 0, 1))


def test_a_player_ruled_out_of_the_last_week_is_worth_nothing_more() -> None:
    values = league_values(["WR"], 2, (17,), receivers("Out", weeks=1))

    first = values.get("1")
    assert first is not None
    assert (first.points, first.weeks, first.replacement, first.rate) == (0, 0, 0, 15)


def test_a_player_on_injured_reserve_is_set_against_each_week_at_his_chance_to_be_back() -> None:
    returns = {"1": Return(10, 15, {15: 0.19, 16: 0.32, 17: 0.38})}

    values = league_values(["WR"], 2, (15, 16, 17), receivers("IR"), returns=returns)

    first = values.get("1")
    assert first is not None
    assert (first.points, first.weeks) == (pytest.approx(15 * 0.89), 3)
    # The fourth best is the one left out while he is hurt, and counts at the same chances.
    assert first.replacement == pytest.approx(12 * 0.89)
    assert first.value == pytest.approx(2.67)
    # The level for the others is the one it was.
    assert values.replacements["WR"] == Replacement("WR", 2, 36)
    others = {value.player_id: value.value for value in values.values if value.player_id != "1"}
    assert others == {"2": 6, "3": 3, "4": 0}


def test_his_chances_count_beside_what_the_weeks_count_for() -> None:
    """In a league that cuts a team each week, with one week that does not count for the team and
    the first of them over for the players who have played."""
    weeks = (13, 14, 15, 16, 17)
    early, late = Return(9, 13, dict.fromkeys(weeks, 0.5)), Return(11, 16, {16: 0.5, 17: 0.75})
    weights = {13: 1.0, 14: 0.9, 15: 0.8, 16: 0.6, 17: 0.4}

    def levels(played: set[str]) -> list[tuple[float, float]]:
        values = league_values(
            ["WR"],
            1,
            weeks,
            receivers("IR", "IR", weeks=5),
            returns={"1": early, "2": late},
            weights=weights,
            idle=(15,),
            played=played,
        )
        found = (values.get(player_id) for player_id in ("1", "2"))
        return [(value.points, value.replacement) for value in found if value is not None]

    # Each against the fourth best, who is left out while both are hurt: 12 a week.
    late_back = (pytest.approx(14 * (0.3 + 0.3)), pytest.approx(12 * (0.3 + 0.3)))
    assert levels(set()) == [
        (pytest.approx(15 * (0.5 + 0.45 + 0.3 + 0.2)), pytest.approx(12 * 1.45)),
        late_back,
    ]
    # This week is gone for both, and the second could not have played in it.
    assert levels({"1", "2"}) == [
        (pytest.approx(15 * (0.45 + 0.3 + 0.2)), pytest.approx(12 * 0.95)),
        late_back,
    ]


@pytest.mark.parametrize("seed", range(20))
def test_a_player_sure_to_be_back_is_worth_what_a_fit_one_is(seed: int) -> None:
    """Whatever the weeks count for, and with a bye of his in one of them. One who has no chance
    is worth nothing this season."""
    rng = random.Random(seed)  # noqa: S311 - made-up players, not a secret
    weeks = (13, 14, 15, 16, 17)
    off = rng.choice(weeks[1:])
    players = [outlook(f"{n}", rng.choice(["RB", "WR"]), rng.uniform(5, 25)) for n in range(1, 10)]
    fit = [
        week(*players) | (week(replace(players[0], points=None, bye=True)) if at == off else {})
        for at in weeks
    ]
    hurt = [found | week(replace(found["1"], injury_status="IR")) for found in fit]
    weights = {at: rng.random() for at in weeks}
    idle = [at for at in weeks if rng.random() < 0.25]
    played = {"1"} if rng.random() < 0.5 else set[str]()
    sure = {at: 1.0 for at in weeks if at != off}

    was, back, never = (
        league_values(
            ["RB", "WR", "FLEX"],
            2,
            weeks,
            outlooks,
            weights=weights,
            idle=idle,
            played=played,
            returns={"1": Return(9, 13, chances)},
        )
        for outlooks, chances in ((fit, sure), (hurt, sure), (hurt, {}))
    )

    assert was.replacements == back.replacements
    found = [values.get("1") for values in (was, back, never)]
    figures = [
        (value.points, value.replacement, value.weeks) for value in found if value is not None
    ]
    assert figures[0] == figures[1]
    assert figures[2] == (0, 0, 0)


def test_a_player_back_in_full_next_week_is_worth_what_he_is_without_a_return() -> None:
    """One who comes off the reserve list, fit or listed Out, as `off_reserve` gives them."""
    returns = {
        player_id: Return(15, 16, {16: 1.0, 17: 1.0}, injured=False) for player_id in ("1", "2")
    }

    values, without = (
        league_values(["WR"], 2, (15, 16, 17), receivers("Out"), returns=found)
        for found in (returns, None)
    )

    assert {value.player_id: value.value for value in values.values} == {
        "1": 4,
        "2": 6,
        "3": 3,
        "4": 0,
    }
    assert values.replacements == without.replacements


@pytest.mark.parametrize("status", ["IR", "PUP", "Sus"])
def test_a_player_with_no_week_he_may_play_in_is_worth_nothing_this_season(status: str) -> None:
    later = Later(2026, {"1": 25, "2": 25}, {"WR": flat(0.9)})

    hurt = league_values(["WR"], 2, (15, 16, 17), receivers(status), later).get("1")
    fit = league_values(["WR"], 2, (15, 16, 17), receivers(), later).get("1")

    assert hurt is not None
    assert fit is not None
    assert (hurt.points, hurt.weeks, hurt.replacement) == (0, 0, 0)
    # What he is worth after the season goes by his points a game, as if he were fit.
    assert (hurt.total, hurt.later) == (fit.later, fit.later)


def test_a_bye_still_counts_in_what_a_player_is_set_against() -> None:
    """The replacement player misses a week of his own, so he is not set against one week less
    for it, and nor is a player listed Out while his team has no game for him to miss."""
    off = [outlook("1", "WR", None, bye=True), outlook("1", "WR", None, injury="Out", bye=True)]
    weeks = receivers()

    fit, hurt = (
        league_values(["WR"], 2, (15, 16, 17), [weeks[0] | week(first), *weeks[1:]]).get("1")
        for first in off
    )

    assert fit is not None
    assert hurt is not None
    assert (fit.points, fit.replacement) == (hurt.points, hurt.replacement) == (30, 36)


@pytest.mark.parametrize(
    ("off", "chances", "against"),
    [
        # Before the first week he may play, whether or not he could have played already.
        (15, {16: 0.5, 17: 0.75}, 0.5 + 0.75),
        # After it he may be back by then, and the week counts as in a fit player's level.
        (16, {15: 0.5, 17: 0.75}, 0.5 + 0.5 + 0.75),
        (17, {15: 0.5, 16: 0.75}, 0.5 + 0.75 + 0.75),
    ],
)
def test_a_bye_counts_at_the_chance_that_a_player_is_back_by_then(
    off: int, chances: dict[int, float], against: float
) -> None:
    bye = outlook("1", "WR", None, injury="IR", bye=True)
    weeks = [
        found | (week(bye) if at == off else {})
        for at, found in zip((15, 16, 17), receivers("IR"), strict=True)
    ]

    found = league_values(
        ["WR"], 2, (15, 16, 17), weeks, returns={"1": Return(9, 13, chances)}
    ).get("1")

    assert found is not None
    assert (found.points, found.weeks) == (15 * 1.25, 2)
    assert found.replacement == 12 * against


def test_a_player_ruled_out_of_a_week_that_does_not_count_is_valued_as_if_he_were_fit() -> None:
    hurt, fit = (
        league_values(["WR"], 2, (15, 16, 17), receivers(status), idle=(15,)).get("1")
        for status in ("Out", None)
    )

    assert hurt is not None
    assert fit is not None
    assert (hurt.points, hurt.replacement) == (fit.points, fit.replacement) == (30, 26)


def test_a_team_with_no_week_left_that_counts_keeps_the_later_values_alone() -> None:
    hurt = outlook("4", "WR", 9, injury="IR")
    weeks = [found | {"4": hurt} for found in bye_weeks()]
    # The one with no age has no later value, and the best this season is the oldest.
    later = Later(2026, {"1": 29, "2": 22, "4": 22}, {"WR": flat(0.9)})
    returns = {"4": Return(11, 16, {16: 0.5, 17: 0.5})}
    full = league_values(["WR"], 1, (15, 16, 17), weeks, later, returns=returns)
    ended = Ended(2026, 15, Out.PLACES)

    values = later_alone(full, ended)

    after, before = values.later(), full.later()
    assert (values.weeks, values.idle, values.ended) == ((), (), ended)
    assert after == before
    assert values.rates == values.replacements == full.rates
    assert {(value.points, value.weeks, value.value) for value in values.values} == {(0, 0, 0)}
    assert [value.back for value in values.values] == [None] * 4
    # Listed by what each is worth after the season, and points a game as they were.
    worth = [value.total for value in values.values]
    descending = sorted(worth, reverse=True)
    assert worth == descending
    rates = {value.player_id: value.rate for value in values.values}
    assert rates == {value.player_id: value.rate for value in full.values}


def test_a_drafted_rookie_who_has_yet_to_play_counts_his_pick_after_this_season() -> None:
    played = replace(outlook("2", "WR", 10), games=3)
    rookie = outlook("3", "WR", None)
    weeks = [week(outlook("1", "WR", 20), played, rookie)]
    later = Later(2026, {"1": 25, "2": 22, "3": 21}, {"WR": flat(1.0)})
    values = league_values(["WR"], 1, (15,), weeks, later)
    drafted = {
        "2": DraftedRookie("2026 1.03", 500.0),
        "3": DraftedRookie("2026 1.01", 9000.0),
    }

    found = with_drafted(values, drafted, weeks[0])

    # The rookie who has played is valued from his games, as before.
    assert found.get("2") == values.get("2")
    rookie_value = found.get("3")
    assert rookie_value is not None
    assert (rookie_value.later, rookie_value.seasons, rookie_value.drafted) == (
        9000.0,
        None,
        "2026 1.01",
    )
    # He counts nothing this season, not less than nothing.
    assert (rookie_value.value, rookie_value.total) == (0.0, 9000.0)
    # He ranks by his pick's worth.
    assert next(value.player_id for value in found.values) == "3"


@pytest.mark.parametrize("cap", [None, 2], ids=["this season only", "capped"])
def test_a_rookie_counts_his_pick_only_where_every_later_season_counts(cap: int | None) -> None:
    weeks = [week(outlook("3", "WR", None))]
    later = None if cap is None else Later(2026, {"3": 21}, {"WR": flat(1.0)}, cap=cap)
    values = league_values(["WR"], 1, (15,), weeks, later)

    assert with_drafted(values, {"3": DraftedRookie("2026 1.01", 400.0)}, weeks[0]) == values


def test_a_drafted_rookie_at_a_position_no_slot_starts_is_not_valued() -> None:
    kicker = outlook("5", "K", None)
    weeks = [week(outlook("1", "WR", 20), kicker)]
    later = Later(2026, {"1": 25}, {"WR": flat(1.0)})
    values = league_values(["WR"], 1, (15,), weeks, later)

    found = with_drafted(values, {"5": DraftedRookie("2026 1.01", 400.0)}, weeks[0])

    assert found.get("5") is None
