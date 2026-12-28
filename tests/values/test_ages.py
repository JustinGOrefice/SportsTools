import math
from dataclasses import replace
from datetime import date

import pytest

from sportstools.projections.nflverse import Row
from sportstools.values.ages import (
    MIN_GAMES,
    MIN_PLAYERS,
    SPREAD_SEASONS,
    AgeCurve,
    AgeStep,
    Fit,
    SeasonLine,
    age_on,
    birth_dates,
    curves,
    fit,
    fit_spreads,
    fit_steps,
    season_games,
    season_lines,
)
from sportstools.values.curves import FITTED_OLDER, FITTED_OLDEST, FITTED_STEPS, fitted_curves


def game(player_id: str, season: int, position: str = "WR", **stats: float) -> Row:
    return {
        "player_id": player_id,
        "position": position,
        "season": season,
        "season_type": "REG",
        **stats,
    }


def line(player_id: str, season: int, age: int, points: float, games: int = 10) -> SeasonLine:
    return SeasonLine(player_id, "WR", season, age, games, points)


def test_a_season_has_17_games_from_2021() -> None:
    assert season_games(2020) == 16
    assert season_games(2021) == 17


@pytest.mark.parametrize(
    ("birth", "age"),
    [(date(2000, 1, 5), 26), (date(2000, 9, 1), 26), (date(2000, 9, 2), 25)],
)
def test_age_on_is_the_age_as_the_season_starts(birth: date, age: int) -> None:
    assert age_on(birth, 2026) == age


def test_birth_dates_read_dates_and_iso_text_and_skip_the_rest() -> None:
    rows: list[Row] = [
        {"gsis_id": "00-1", "birth_date": date(1999, 3, 4)},
        {"gsis_id": "00-2", "birth_date": "1998-07-21T00:00:00"},
        {"gsis_id": "00-3", "birth_date": "not a date"},
        {"gsis_id": "00-4", "birth_date": None},
        {"gsis_id": None, "birth_date": "1998-07-21"},
    ]

    assert birth_dates(rows) == {"00-1": date(1999, 3, 4), "00-2": date(1998, 7, 21)}


def test_season_lines_total_each_regular_season_in_half_a_point_a_catch() -> None:
    rows = [
        game("1", 2024, receptions=4, receiving_yards=50),
        game("1", 2024, receptions=2, receiving_yards=30, receiving_tds=1),
        {**game("1", 2024, receptions=9), "season_type": "POST"},
        game("2", 2024, "FB", carries=10, rushing_yards=40),
        game("3", 2024, "OL"),
        game("4", 2024, receptions=1),
    ]
    births = {"1": date(2000, 1, 1), "2": date(1995, 12, 1), "3": date(1990, 1, 1)}

    lines = {found.player_id: found for found in season_lines(rows, births)}

    # 6 catches for 80 yards and a touchdown: 3 + 8 + 6.
    assert lines["1"] == SeasonLine("1", "WR", 2024, 24, 2, 17.0)
    assert lines["1"].rate == 8.5
    # A fullback is a running back.
    assert lines["2"] == SeasonLine("2", "RB", 2024, 28, 1, 4.0)
    # A position not fitted, and a player without a birth date, are left out.
    assert set(lines) == {"1", "2"}


def test_season_lines_put_a_player_at_his_most_listed_position() -> None:
    rows = [game("1", 2024, "TE"), game("1", 2024, "WR"), game("1", 2024, "TE")]

    (found,) = season_lines(rows, {"1": date(2000, 1, 1)})

    assert found.position == "TE"


def test_fit_steps_set_next_season_against_this_one() -> None:
    lines = [
        line("1", 2019, 24, 100),
        line("1", 2020, 25, 80 * 16 / 10),
        line("2", 2019, 24, 200),
        line("2", 2020, 25, 160 * 16 / 10),
        # Missed the next season: counts as nothing.
        line("3", 2019, 24, 100),
        # Too few games, or too few points a game, to count.
        line("4", 2019, 24, 100, games=MIN_GAMES - 1),
        line("5", 2019, 24, 40),
        line("5", 2020, 25, 400),
    ]

    steps = fit_steps(lines)["WR"]

    # 10, 20 and 10 points a game, then 8, 16 and nothing a team game.
    assert steps[24].players == 3
    assert steps[24].factor == pytest.approx(24 / 40)
    assert steps[24].error > 0
    # 2020 is the last season, so nothing says what came after it.
    assert set(steps) == {24}


def test_fit_steps_pool_each_age_with_the_ages_either_side() -> None:
    lines = [
        line("1", 2019, 23, 100),
        line("1", 2020, 24, 100 * 16 / 10),
        line("2", 2019, 25, 100),
        line("2", 2020, 26, 50 * 16 / 10),
        line("3", 2019, 30, 100),
        line("3", 2020, 31, 0.0, games=1),
    ]

    steps = fit_steps(lines)["WR"]

    assert steps[23].factor == pytest.approx(1.0)
    assert steps[25].factor == pytest.approx(0.5)
    assert set(steps) == {23, 25, 30}
    # One player-season gives no spread.
    assert math.isinf(steps[30].error)
    assert steps[30].factor == 0


def test_fit_steps_split_the_factor_into_survival_growth_and_availability() -> None:
    lines = [
        line("1", 2019, 24, 100),
        # 12 a game in 8 of his team's 16 games: 6 a team game.
        line("1", 2020, 25, 96, games=8),
        # Missed the next season, with half the first player's points a game.
        line("2", 2019, 24, 50),
    ]

    step = fit_steps(lines)["WR"][24]

    # He scored 10 a game of the 15 between them, and went on at 12 a game in half the games.
    assert step.survival == pytest.approx(10 / 15)
    assert step.growth == pytest.approx(12 / 10)
    assert step.availability == pytest.approx(0.5)
    assert step.factor == pytest.approx(step.survival * step.growth * step.availability)


def test_availability_weighs_each_player_by_his_points_a_game_then() -> None:
    lines = [
        line("1", 2019, 24, 100),
        line("1", 2020, 25, 160, games=16),
        line("2", 2019, 24, 100),
        # A third as good a game, in half the games.
        line("2", 2020, 25, 40, games=8),
    ]

    step = fit_steps(lines)["WR"][24]

    # 10 and 5 a game played, 10 and 2.5 a team game.
    assert step.growth == pytest.approx(15 / 20)
    assert step.availability == pytest.approx(12.5 / 15)


def test_a_step_with_nobody_who_played_on_has_no_growth_or_availability() -> None:
    step = fit_steps([line("1", 2019, 24, 100), line("2", 2020, 25, 100)])["WR"][24]

    assert (step.survival, step.growth, step.availability) == (0, 0, 0)


def test_fit_pools_the_ages_past_the_oldest_kept_one_and_finds_the_oldest_age() -> None:
    lines = []
    for number in range(MIN_PLAYERS):
        lines += [line(f"a{number}", 2019, 30, 100), line(f"a{number}", 2020, 31, 160)]
    for number in range(MIN_PLAYERS // 2):
        lines += [line(f"b{number}", 2019, 31, 100), line(f"b{number}", 2020, 32, 80)]
        lines += [line(f"c{number}", 2019, 33, 100)]
    # Too few games to count, so it does not make 36 an age players have played at.
    lines.append(line("d", 2019, 36, 100, games=MIN_GAMES - 1))

    found = fit(lines)

    older = found.older["WR"]
    # 31 and 33 together, as the row of every age past 30.
    assert (older.age, older.players) == (31, MIN_PLAYERS)
    # Half of them played on, at 8 a game in 10 of 16 games.
    assert older.survival == pytest.approx(0.5)
    assert older.growth == pytest.approx(0.8)
    assert older.availability == pytest.approx(10 / 16)
    # The pairs of 2020 have no next season, but its seasons still count for the oldest age.
    assert found.oldest == {"WR": 33}
    curve = curves(found)["WR"]
    # 30 pools in the players at 31 too: 16 a game played from 40 of them, 8 from 20, each
    # in 10 of 16 games.
    assert curve.steps == {
        30: (1.0, pytest.approx(800 / 600), pytest.approx(10 / 16)),
        31: (0.5, pytest.approx(0.8), pytest.approx(10 / 16)),
    }
    assert curve.oldest == 33


def test_fit_leaves_out_an_older_row_with_too_few_player_seasons() -> None:
    lines = []
    for number in range(MIN_PLAYERS):
        lines += [line(f"a{number}", 2019, 30, 100), line(f"a{number}", 2020, 31, 160)]
    lines += [line("b", 2019, 33, 100)]

    found = fit(lines)

    assert found.older == {}
    assert curves(found)["WR"].steps == {30: (1.0, pytest.approx(1.6), pytest.approx(10 / 16))}


def test_curves_keep_only_the_ages_with_enough_player_seasons() -> None:
    found = Fit(
        steps={
            "WR": {
                24: AgeStep("WR", 24, MIN_PLAYERS, 0.8, 0.01, 0.9, 1.0, 0.8 / 0.9),
                25: AgeStep("WR", 25, MIN_PLAYERS - 1, 0.1, 0.2, 0.5, 0.2),
            },
            "TE": {30: AgeStep("TE", 30, 3, 0.5, 0.3, 1.0, 0.5)},
        },
        older={},
        oldest={"WR": 36},
    )

    assert curves(found) == {"WR": AgeCurve("WR", {24: (0.9, 1.0, 0.8 / 0.9)}, 36)}


def test_an_age_curve_uses_the_nearest_fitted_age() -> None:
    curve = AgeCurve("RB", {22: (0.9, 0.8, 0.85), 24: (0.95, 0.7, 0.8), 30: (0.8, 0.5, 0.75)}, 35)

    assert curve.step(24) == (0.95, 0.7, 0.8)
    assert curve.step(19) == (0.9, 0.8, 0.85)
    assert curve.step(34) == (0.8, 0.5, 0.75)
    # Halfway between two, the younger one.
    assert curve.step(23) == (0.9, 0.8, 0.85)


def test_an_age_curve_s_last_spread_goes_for_every_later_season() -> None:
    curve = AgeCurve("RB", {22: (0.9, 0.8, 0.85)}, 35, (0.4, 0.5))

    assert [curve.spread(ahead) for ahead in (1, 2, 3, 9)] == [0.4, 0.5, 0.5, 0.5]
    assert AgeCurve("K", {22: (0.9, 1.0, 0.85)}, 35).spread(1) == 0.0


def test_the_spread_is_how_far_players_near_the_starters_were_from_the_rate_carried() -> None:
    curve = AgeCurve("WR", {24: (1.0, 0.5, 1.0)}, 40)
    lines = []
    # Two receivers of 20 points a game, the 43rd best at 10, and more than twice the starters.
    for number in range(100):
        lines.append(line(f"p{number}", 2018, 24, 200.0 if number < 42 else 100.0))
    # Carried to 10 a game, half of the best scored 14 in 10 games and half 7 in 5.
    for number in range(42):
        lines.append(
            line(f"p{number}", 2019, 25, 140.0, 10)
            if number % 2
            else line(f"p{number}", 2019, 25, 35.0, 5)
        )
    # Not among the 84 near the starters, so he counts for nothing. The rest did not play.
    lines.append(line("p99", 2019, 25, 900.0))

    found = fit_spreads(lines, {"WR": curve})

    # Over the replacement player's 10: 0.4 above in 10 games and 0.3 below in 5.
    assert found == {"WR": (pytest.approx(math.sqrt((10 * 0.4**2 + 5 * 0.3**2) / 15)),)}


def test_a_spread_needs_enough_players_a_replacement_and_a_curve() -> None:
    curve = AgeCurve("WR", {24: (1.0, 1.0, 1.0)}, 40)
    few = [line(f"p{number}", season, 24, 100.0) for number in range(42) for season in (2018, 2019)]
    # Nobody is left past the 42 starters to stand for the replacement player.
    assert fit_spreads(few, {"WR": curve}) == {}
    many = [line(f"p{number}", 2018, 24, 100.0) for number in range(50)]
    many += [line(f"p{number}", 2019, 25, 100.0) for number in range(MIN_PLAYERS - 1)]
    assert fit_spreads(many, {"WR": curve}) == {}
    enough = [*many, line(f"p{MIN_PLAYERS}", 2019, 25, 100.0)]
    assert fit_spreads(enough, {"WR": curve}) == {"WR": (0.0,)}
    assert fit_spreads(enough, {}) == {}


def test_every_position_has_a_growing_spread_and_kickers_the_smallest() -> None:
    found = fitted_curves()

    for curve in found.values():
        assert len(curve.spreads) == SPREAD_SEASONS
        assert list(curve.spreads) == sorted(curve.spreads)
        assert 0 < curve.spreads[0] < curve.spreads[-1] < 1
    # Theirs goes by how far their projections moved, and not by their scores.
    others = [curve.spreads for position, curve in found.items() if position != "K"]
    assert all(max(found["K"].spreads) < min(spreads) for spreads in others)


def test_the_fit_leaves_kickers_spread_to_the_script() -> None:
    curve = AgeCurve("K", {24: (1.0, 1.0, 1.0)}, 40)
    lines = [
        replace(line(f"p{number}", season, 24, 100.0), position="K")
        for number in range(80)
        for season in (2018, 2019, 2020)
    ]

    assert fit_spreads(lines, {"K": curve}) == {}
    # The same seasons at a position it fits do give one.
    receivers = [replace(line, position="WR") for line in lines]
    assert set(fit_spreads(receivers, {"WR": replace(curve, position="WR")})) == {"WR"}


def test_the_fitted_curves_rest_on_enough_player_seasons() -> None:
    found = fitted_curves()

    assert set(found) == {"QB", "RB", "WR", "TE", "K", "DL", "LB", "DB"}
    rows = (*FITTED_STEPS, *FITTED_OLDER)
    assert all(players >= MIN_PLAYERS for _, _, players, *_ in rows)
    # Every share is a share, and nobody plays more than all his team's games.
    assert all(0 < survival <= 1 and 0 < share <= 1 for *_, survival, _, share in rows)
    # Each older row follows the oldest kept age at its position.
    for position, age, *_ in FITTED_OLDER:
        assert age == 1 + max(kept for at, kept, *_ in FITTED_STEPS if at == position)
    assert all(curve.oldest == FITTED_OLDEST[position] for position, curve in found.items())

    def factor(position: str, age: int) -> float:
        survival, growth, availability = found[position].step(age)
        return survival * growth * availability

    # Running backs fall away faster with age than receivers, and play fewer seasons.
    assert factor("RB", 29) < factor("WR", 29)
    assert factor("RB", 22) > factor("RB", 29)
    assert found["RB"].step(31)[0] < found["WR"].step(31)[0]
