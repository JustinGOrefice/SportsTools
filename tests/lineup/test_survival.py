"""The chance to survive the week's cut, from made-up scores. Nothing here is real data."""

import math
import random
from dataclasses import replace

import pytest

from sportstools.lineup.confidence import chance_to_outscore
from sportstools.lineup.matchup import Basis, Entry, Side, moves_with, side
from sportstools.lineup.race import UNSETTLED, RaceWeek, Score
from sportstools.lineup.survival import (
    assess_survival,
    lowest_chance,
    lowest_chances,
    lowest_shown,
    settled,
    survival_chance,
    survival_odds,
    survival_swing,
    week_weights,
)
from tests.lineup.builders import BEFORE, player, recommend


def test_with_two_teams_the_lowest_is_the_one_outscored() -> None:
    scores = {1: Score(110.0, 18.0), 2: Score(100.0, 15.0)}

    found = lowest_chances(scores)

    assert found[1] == pytest.approx(1 - chance_to_outscore(110.0, 18.0, 100.0, 15.0), abs=1e-10)
    assert found[2] == pytest.approx(chance_to_outscore(110.0, 18.0, 100.0, 15.0), abs=1e-10)


@pytest.mark.parametrize("teams", [3, 6, 18])
def test_teams_projected_alike_are_each_as_likely_to_be_cut(teams: int) -> None:
    found = lowest_chances(dict.fromkeys(range(1, teams + 1), Score(100.0, 15.0)))

    assert list(found.values()) == pytest.approx([1 / teams] * teams, abs=1e-9)


def made_up(teams: int, seed: int) -> dict[int, Score]:
    rng = random.Random(seed)  # noqa: S311 - made-up scores, not a secret
    return {team: Score(rng.uniform(95, 125), rng.uniform(14, 24)) for team in range(teams)}


def test_the_chances_add_up_to_one() -> None:
    assert sum(lowest_chances(made_up(18, 1)).values()) == pytest.approx(1.0, abs=1e-9)


def test_the_chances_agree_with_a_simulation_of_the_week() -> None:
    """Twelve made-up teams, the week played out 40,000 times from a fixed seed: each share
    is within four standard errors of the chance worked out."""
    scores = made_up(12, 3)
    runs = 40_000
    rng = random.Random(7)  # noqa: S311 - a simulation, not a secret
    lowest = [0] * len(scores)
    for _ in range(runs):
        drawn = {team: score.points + score.spread * rng.gauss() for team, score in scores.items()}
        lowest[min(drawn, key=drawn.__getitem__)] += 1

    for team, chance in lowest_chances(scores).items():
        error = math.sqrt(chance * (1 - chance) / runs)
        assert abs(lowest[team] / runs - chance) <= 4 * error


def test_a_fixed_score_below_another_cannot_be_the_lowest_or_be_above_it() -> None:
    # Two teams whose games are over, and one still to play.
    scores = {1: Score(80.0, 0.0), 2: Score(90.0, 0.0), 3: Score(85.0, 10.0)}

    found = lowest_chances(scores)

    # The team at 90 is never the lowest, and the team still to play is when it scores
    # below 80: half a standard deviation below its 85.
    assert found[2] == 0.0
    assert found[3] == pytest.approx(chance_to_outscore(80.0, 0.0, 85.0, 10.0), abs=1e-10)
    assert found[1] == pytest.approx(1 - found[3], abs=1e-10)
    assert settled(scores, 2)
    assert not settled(scores, 1)
    assert not settled(scores, 3)
    assert survival_chance(scores, 2) == 1.0


def test_fixed_scores_level_to_the_hundredth_share_the_cut() -> None:
    # 80.004 and 80.001 are both 80.00 as Sleeper keeps them.
    scores = {1: Score(80.004, 0.0), 2: Score(80.001, 0.0), 3: Score(100.0, 10.0)}

    found = lowest_chances(scores)

    above = 1 - chance_to_outscore(80.0, 0.0, 100.0, 10.0)
    assert found[1] == found[2] == pytest.approx(above / 2, abs=1e-12)


def test_with_every_score_fixed_the_cut_is_settled() -> None:
    scores = {1: Score(80.0, 0.0), 2: Score(90.0, 0.0), 3: Score(80.0, 0.0)}

    assert [survival_chance(scores, team) for team in scores] == [0.5, 1.0, 0.5]
    assert lowest_shown(scores) == {1: 0.5, 2: 0.0, 3: 0.5}


def test_a_spread_near_zero_beside_a_wide_one_is_counted_right() -> None:
    """A team with one starter's game on and the rest over can have a spread far narrower
    than the others', so its chance to score more turns within a sliver of the wide team's
    range."""
    scores = {1: Score(100.0, 15.0), 2: Score(101.0, 0.01), 3: Score(110.0, 20.0)}

    found = lowest_chances(scores)

    assert sum(found.values()) == pytest.approx(1.0, abs=1e-9)
    # The narrow team is the lowest when it is below both, nearly as when it is fixed at 101.
    alone = lowest_chance({1: scores[1], 2: Score(101.0, 0.0), 3: scores[3]}, 2)
    assert found[2] == pytest.approx(alone, abs=1e-3)


def test_a_chance_that_is_not_settled_is_kept_off_0_and_1() -> None:
    scores = {1: Score(10.0, 1.0), 2: Score(200.0, 5.0)}

    assert survival_chance(scores, 1) == UNSETTLED
    assert survival_chance(scores, 2) == 1 - UNSETTLED
    assert lowest_shown(scores) == {1: 1 - UNSETTLED, 2: UNSETTLED}


def projected(slot: str, name: str, points: float, spread: float) -> Entry:
    outlook = player(name, "WR", points, spread=spread)
    return Entry(slot, outlook, Basis.PROJECTED, points, spread)


def team(name: str, *entries: Entry) -> Side:
    return Side(name, entries)


# Two other teams, each well clear of the other: the lower of them is the one to beat.
OTHERS = {
    2: team("Rival", projected("WR", "Rival One", 30.0, 3.0)),
    3: team("Third", projected("WR", "Third One", 60.0, 3.0)),
}


def test_the_chance_to_survive_as_set_and_with_the_changes() -> None:
    advice = recommend([("WR", player("Slow", "WR", 25.0))], [player("Quick", "WR", 31.0)])
    mine = side("Synthetic Squad", [("WR", player("Slow", "WR", 25.0))], BEFORE, {})

    outlook = assess_survival(mine, 1, OTHERS, advice, BEFORE, {})

    # As set, 25 ± 5 against the rival's 30 ± 3, and with the change 31 ± 5.
    assert outlook.chance == pytest.approx(chance_to_outscore(25.0, 5.0, 30.0, 3.0), abs=1e-6)
    assert outlook.recommended_chance == pytest.approx(
        chance_to_outscore(31.0, 5.0, 30.0, 3.0), abs=1e-6
    )
    assert outlook.changes == advice.changes
    assert outlook.teams == 3
    assert sum(outlook.lowest.values()) == pytest.approx(1.0, abs=1e-9)
    assert outlook.lowest[1] == pytest.approx(1 - outlook.chance, abs=1e-9)


def test_a_team_likely_to_be_cut_is_shown_a_riskier_player_who_raises_its_chance() -> None:
    """Your steady starter leaves you well below the rival, so a wider spread helps, though
    it costs a point."""
    steady = player("Steady", "WR", 20.0, spread=2.0)
    risky = player("Risky", "WR", 19.0, spread=12.0)
    advice = recommend([("WR", steady)], [risky])
    mine = side("Synthetic Squad", [("WR", steady)], BEFORE, {})

    outlook = assess_survival(mine, 1, OTHERS, advice, BEFORE, {})

    (swap,) = outlook.swaps
    assert (swap.start, swap.sit, swap.slot) == (risky, steady, "WR")
    assert swap.cost == pytest.approx(1.0)
    assert swap.chance == pytest.approx(chance_to_outscore(19.0, 12.0, 30.0, 3.0), abs=1e-6)
    assert swap.chance > outlook.chance


def test_a_team_likely_to_survive_is_shown_no_riskier_player() -> None:
    steady = player("Steady", "WR", 40.0, spread=2.0)
    risky = player("Risky", "WR", 39.0, spread=12.0)
    advice = recommend([("WR", steady)], [risky])
    mine = side("Synthetic Squad", [("WR", steady)], BEFORE, {})

    assert assess_survival(mine, 1, OTHERS, advice, BEFORE, {}).swaps == ()


def test_a_starter_s_swing_moves_your_score_and_leaves_the_others_as_they_are() -> None:
    mine = team("Synthetic Squad", projected("WR", "Catcher", 25.0, 4.0))
    mine = Side(mine.team_name, (*mine.entries, projected("QB", "Passer", 5.0, 3.0)))
    outlook = assess_survival(mine, 1, OTHERS, recommend([]), BEFORE, {})

    found = survival_swing(outlook, "Catcher")

    # His score one spread low or high moves yours by 4, and leaves the passer's 3 of spread.
    assert found is not None
    assert found.low == pytest.approx(chance_to_outscore(26.0, 3.0, 30.0, 3.0), abs=1e-6)
    assert found.high == pytest.approx(chance_to_outscore(34.0, 3.0, 30.0, 3.0), abs=1e-6)
    assert found.low < outlook.chance < found.high
    assert moves_with(mine.entries, mine.entries[0]) == pytest.approx(16.0)


def test_a_link_in_one_game_moves_your_score_with_him_and_his_partner() -> None:
    """Were two of your starters in one game linked at 0.5, your score and the catcher's would
    share 16 + 0.5 * 4 * 3 = 22, and your score's variance would be 16 + 9 + 12 = 37."""
    catcher = Entry(
        "WR", player("Catcher", "WR", 25.0, spread=4.0, opponent="DAL"), Basis.PROJECTED, 25.0, 4.0
    )
    passer = Entry(
        "QB", player("Passer", "QB", 5.0, spread=3.0, opponent="DAL"), Basis.PROJECTED, 5.0, 3.0
    )
    mine = team("Synthetic Squad", catcher, passer)
    outlook = assess_survival(mine, 1, OTHERS, recommend([]), BEFORE, {})

    found = survival_swing(outlook, "Catcher", link=0.5)

    # Your score moves by 22 / 4 = 5.5, and 37 - 22 * 22 / 16 = 6.75 of its variance is left.
    left = math.sqrt(6.75)
    scores = outlook.scores()
    assert found is not None
    assert found.low == pytest.approx(survival_chance({**scores, 1: Score(24.5, left)}, 1))
    assert found.high == pytest.approx(survival_chance({**scores, 1: Score(35.5, left)}, 1))
    assert moves_with(mine.entries, catcher, 0.5) == pytest.approx(22.0)


def test_a_starter_who_counts_at_fixed_points_or_is_not_yours_moves_nothing() -> None:
    done = Entry("QB", player("Done", "QB", 20.0), Basis.SCORED, 20.0, so_far=20.0)
    mine = team("Synthetic Squad", done, projected("WR", "Catcher", 25.0, 4.0))
    outlook = assess_survival(mine, 1, OTHERS, recommend([]), BEFORE, {})

    assert survival_swing(outlook, "Done") is None
    assert survival_swing(outlook, "Rival One") is None


def weeks_of(*scores: dict[int, Score], start: int = 15) -> list[RaceWeek]:
    """Each week's made-up scores, from week `start`, with no games."""
    return [RaceWeek(start + index, found, ()) for index, found in enumerate(scores)]


def exact(week: RaceWeek) -> dict[int, float]:
    """Each team's exact chance to survive a week's cut."""
    return {team: survival_chance(week.scores, team) for team in week.scores}


def test_the_weeks_to_come_repeat_from_the_seed() -> None:
    weeks = weeks_of(*(made_up(6, seed) for seed in range(5)))

    first, again = (survival_odds(weeks, exact(weeks[0]), runs=2_000) for _ in range(2))

    assert first == again
    assert first.weeks == (15, 16, 17, 18, 19)


def test_a_team_s_chance_to_be_in_never_rises_from_week_to_week() -> None:
    weeks = weeks_of(*(made_up(6, seed) for seed in range(5)))

    found = survival_odds(weeks, exact(weeks[0]), runs=4_000)

    assert found.last is not None
    for team, alive in found.alive.items():
        chances = [alive[week] for week in found.weeks]
        assert chances[0] == 1.0
        assert chances == sorted(chances, reverse=True)
        assert found.last[team] <= chances[-1]


def test_the_week_after_the_first_is_the_exact_chance_to_survive_it() -> None:
    weeks = weeks_of(made_up(5, 1), made_up(5, 2), made_up(5, 3))
    first = exact(weeks[0])

    found = survival_odds(weeks, first, runs=1_000)

    assert {team: alive[16] for team, alive in found.alive.items()} == first
    assert found.first == first


def test_with_two_teams_left_the_last_is_the_exact_chance_to_survive_the_week() -> None:
    week = RaceWeek(17, {1: Score(110.0, 18.0), 2: Score(100.0, 15.0)}, ())
    first = exact(week)

    found = survival_odds([week], first, runs=10)

    assert found.last == first
    assert first[1] == pytest.approx(chance_to_outscore(110.0, 18.0, 100.0, 15.0), abs=1e-10)


def test_three_teams_alike_are_each_the_last_a_third_of_the_time() -> None:
    alike = dict.fromkeys((1, 2, 3), Score(100.0, 15.0))
    weeks = weeks_of(alike, alike)

    found = survival_odds(weeks, exact(weeks[0]))

    assert found.last is not None
    # A share of 20,000 runs near a third is within one percentage point, nineteen times in
    # twenty.
    assert list(found.last.values()) == pytest.approx([1 / 3] * 3, abs=0.015)
    assert [alive[16] for alive in found.alive.values()] == pytest.approx([2 / 3] * 3, abs=1e-9)


def test_the_later_chances_rest_on_the_exact_chance_to_survive_the_first_week() -> None:
    """The same runs, with the first week's chance halved for one team: each of its later
    chances halves with it, and no other team's changes."""
    weeks = weeks_of(made_up(4, 5), made_up(4, 6), made_up(4, 7))
    first = exact(weeks[0])
    halved = first | {0: first[0] / 2}

    found, less = (survival_odds(weeks, chances, runs=3_000) for chances in (first, halved))

    assert found.last is not None
    assert less.last is not None
    assert less.last[0] == pytest.approx(found.last[0] / 2, rel=1e-12)
    assert less.alive[0][17] == pytest.approx(found.alive[0][17] / 2, rel=1e-12)
    assert {team: less.last[team] for team in (1, 2, 3)} == {
        team: found.last[team] for team in (1, 2, 3)
    }


def test_weeks_that_end_with_more_than_one_team_give_no_last_team() -> None:
    weeks = weeks_of(made_up(4, 1), made_up(4, 2))

    found = survival_odds(weeks, exact(weeks[0]), runs=1_000)

    assert found.last is None
    assert set(found.alive[0]) == {15, 16}


def test_with_no_runs_only_the_exact_chance_is_known() -> None:
    weeks = weeks_of(made_up(4, 1), made_up(4, 2), made_up(4, 3))
    first = exact(weeks[0])

    found = survival_odds(weeks, first, runs=0)

    assert found.last == dict.fromkeys(first, UNSETTLED)
    assert {team: alive[16] for team, alive in found.alive.items()} == first
    assert {team: alive[17] for team, alive in found.alive.items()} == dict.fromkeys(
        first, UNSETTLED
    )


def test_a_team_sure_to_be_cut_in_the_first_week_has_no_chance_after_it() -> None:
    """Every game of the first week is over, and team 1 has its lowest score."""
    later = dict.fromkeys((1, 2, 3), Score(100.0, 15.0))
    weeks = weeks_of({1: Score(50.0, 0.0), 2: Score(80.0, 0.0), 3: Score(90.0, 0.0)}, later)

    found = survival_odds(weeks, exact(weeks[0]))

    assert found.last is not None
    assert (found.alive[1][16], found.last[1]) == (0.0, 0.0)
    assert (found.alive[2][16], found.alive[3][16]) == (1.0, 1.0)
    assert found.last[2] == pytest.approx(0.5, abs=0.015)


def test_a_tie_for_the_lowest_fixed_score_is_broken_at_random() -> None:
    """Teams 1 and 2 end the first week level at the bottom, so each is cut in about half the
    runs, and the one left then plays team 3 as an equal."""
    later = dict.fromkeys((1, 2, 3), Score(100.0, 15.0))
    weeks = weeks_of({1: Score(50.0, 0.0), 2: Score(50.004, 0.0), 3: Score(90.0, 0.0)}, later)

    found = survival_odds(weeks, exact(weeks[0]))

    assert found.last is not None
    assert (found.alive[1][16], found.alive[2][16]) == (0.5, 0.5)
    assert [found.last[team] for team in (1, 2, 3)] == pytest.approx([0.25, 0.25, 0.5], abs=0.015)


def test_eighteen_teams_from_week_1_end_with_one_team_in_week_17() -> None:
    weeks = weeks_of(*(made_up(18, seed) for seed in range(17)), start=1)

    found = survival_odds(weeks, exact(weeks[0]), runs=2_000)

    assert found.weeks == tuple(range(1, 18))
    assert found.last is not None
    assert sum(found.last.values()) == pytest.approx(1.0, abs=0.03)


def test_weeks_after_the_last_two_teams_play_change_nothing() -> None:
    """Two teams left and two weeks given: the second week has nobody to cut."""
    week = RaceWeek(16, {1: Score(110.0, 18.0), 2: Score(100.0, 15.0)}, ())
    first = exact(week)

    found = survival_odds([week, replace(week, week=17)], first, runs=1_000)

    assert found.last is not None
    assert found.last == pytest.approx(first, abs=1e-12)


def test_a_team_s_weeks_count_in_full_in_the_first_and_at_its_chance_to_be_in_after() -> None:
    weeks = weeks_of(made_up(5, 1), made_up(5, 2), made_up(5, 3))

    found = survival_odds(weeks, exact(weeks[0]), runs=1_000)

    for team, alive in found.alive.items():
        assert week_weights(found, team) == {15: 1.0, 16: alive[16], 17: alive[17]}
    assert week_weights(found, 0)[16] == found.first[0]


def test_a_week_after_the_last_two_play_counts_nothing() -> None:
    weeks = weeks_of(made_up(3, 1), made_up(3, 2))

    found = survival_odds(weeks, exact(weeks[0]), runs=1_000)

    alive = found.alive[0]
    assert week_weights(found, 0, (15, 16, 17, 18)) == {15: 1.0, 16: alive[16], 17: 0.0, 18: 0.0}
    assert week_weights(found, 0, (14, 15, 16)) == {15: 1.0, 16: alive[16]}
