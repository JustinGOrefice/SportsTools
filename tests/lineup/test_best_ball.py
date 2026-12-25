import math

import pytest

from sportstools.lineup.best_ball import UNSETTLED, best_ball, best_score, pool, top_half_share
from sportstools.lineup.matchup import Basis, Entry, Side, count
from tests.lineup.builders import AFTER, BEFORE, player, team_lineup

# Few runs keep the tests quick. A chance near one half is then within about four
# percentage points, nineteen times in twenty.
RUNS = 600

SLOTS = ("QB", "RB", "WR", "FLEX")


def entry(name: str, position: str, points: float, spread: float = 5.0) -> Entry:
    return count(position, player(name, position, points, spread=spread), BEFORE, {})


def scored(name: str, position: str, points: float) -> Entry:
    """A player whose game is over, at the points he scored."""
    outlook = player(name, position, 10.0)
    return Entry(position, outlook, Basis.SCORED, points)


def test_the_best_score_takes_whoever_scored_most_for_each_slot_and_the_flex() -> None:
    eligible = [frozenset({0}), frozenset({1, 3}), frozenset({1, 3}), frozenset({2, 3})]

    # The QB's 20, both backs' 14 and 9 in RB and FLEX, and the receiver's 7. The flex takes
    # the second back, who outscored the receiver, so the receiver plays WR.
    assert best_score(SLOTS, eligible, [20.0, 14.0, 9.0, 7.0]) == pytest.approx(50.0)


def test_a_player_who_fits_no_slot_adds_nothing() -> None:
    eligible = [frozenset({0}), frozenset()]

    assert best_score(("QB",), eligible, [10.0, 30.0]) == pytest.approx(10.0)


def test_games_already_over_settle_the_week() -> None:
    mine = Side("Synthetic Squad", (scored("Passer", "QB", 22.0), scored("Back", "RB", 8.0)))
    theirs = Side("Rival Squad", (scored("Other", "QB", 15.0), scored("Runner", "RB", 12.0)))

    found = best_ball(("QB", "RB"), mine, theirs, runs=RUNS)

    assert found.chance == 1.0 - UNSETTLED
    assert (found.points, found.spread) == (pytest.approx(30.0), pytest.approx(0.0))
    assert (found.their_points, found.their_spread) == (pytest.approx(27.0), pytest.approx(0.0))


def test_two_teams_alike_are_even() -> None:
    mine = Side("Synthetic Squad", (entry("Passer", "QB", 18.0), entry("Back", "RB", 12.0)))
    theirs = Side("Rival Squad", (entry("Other", "QB", 18.0), entry("Runner", "RB", 12.0)))

    found = best_ball(("QB", "RB"), mine, theirs, runs=RUNS)

    assert found.chance == pytest.approx(0.5, abs=0.06)


def test_a_bench_player_who_may_score_more_raises_the_best_lineup_s_score() -> None:
    # Two backs projected at 10 with a spread of 5 for one RB slot: the better of the two
    # scores 10 + 5 / sqrt(pi), about 12.8, on average, more than either alone.
    two = Side("Synthetic Squad", (entry("Back", "RB", 10.0), entry("Runner", "RB", 10.0)))
    one = Side("Rival Squad", (entry("Other", "RB", 10.0),))

    found = best_ball(("RB",), two, one, runs=RUNS)

    assert found.points == pytest.approx(10.0 + 5.0 / math.sqrt(math.pi), abs=0.5)
    assert found.their_points == pytest.approx(10.0, abs=0.5)
    assert found.chance == pytest.approx(2 / 3, abs=0.06)


def test_the_chance_is_the_same_each_time_from_the_fixed_seed() -> None:
    mine = Side("Synthetic Squad", (entry("Passer", "QB", 18.0), entry("Back", "RB", 12.0)))
    theirs = Side("Rival Squad", (entry("Other", "QB", 17.0), entry("Runner", "RB", 12.0)))

    assert best_ball(SLOTS, mine, theirs, runs=RUNS) == best_ball(SLOTS, mine, theirs, runs=RUNS)


def test_the_pool_holds_the_starters_and_the_bench_by_position() -> None:
    passer = player("Passer", "QB", 18.0)
    back = player("Back", "RB", 12.0)
    out = player("Hurt", "WR", 9.0, injury_status="Out")
    lineup = team_lineup([("QB", passer), ("FLEX", None)], [back, out])
    outlooks = {item.player_id: item for item in (passer, back, out)}

    found = pool(lineup, outlooks, BEFORE, {})

    assert [(item.slot, item.basis, item.points) for item in found.entries] == [
        ("QB", Basis.PROJECTED, 18.0),
        ("RB", Basis.PROJECTED, 12.0),
        ("WR", Basis.OUT, 0.0),
    ]


def test_the_pool_counts_a_game_under_way_at_the_points_so_far() -> None:
    passer = player("Passer", "QB", 18.0)
    lineup = team_lineup([("QB", passer)])

    found = pool(lineup, {"Passer": passer}, AFTER, {"Passer": 3.0})

    assert found.entries[0].basis is Basis.LIVE
    assert found.entries[0].so_far == 3.0


def alike(name: str) -> Side:
    """A made-up team of a passer and a back, like each other team made by it."""
    return Side(name, (entry(f"{name} Passer", "QB", 18.0), entry(f"{name} Back", "RB", 12.0)))


def test_without_a_game_against_the_median_there_is_no_chance_for_it() -> None:
    found = best_ball(("QB", "RB"), alike("Synthetic Squad"), alike("Rival Squad"), runs=RUNS)

    assert found.median is None


def test_the_game_against_the_median_leaves_the_head_to_head_draws_as_they_were() -> None:
    mine, theirs = alike("Synthetic Squad"), alike("Rival Squad")
    others = [alike("Third Squad"), alike("Fourth Squad")]

    alone = best_ball(("QB", "RB"), mine, theirs, runs=RUNS)
    found = best_ball(("QB", "RB"), mine, theirs, others=others, runs=RUNS)

    assert (found.chance, found.points, found.spread) == (alone.chance, alone.points, alone.spread)
    assert found.median is not None


def test_in_a_league_of_two_the_median_game_goes_as_the_week_s_game() -> None:
    mine = Side("Synthetic Squad", (entry("Passer", "QB", 18.0), entry("Back", "RB", 12.0)))
    theirs = Side("Rival Squad", (entry("Other", "QB", 17.0), entry("Runner", "RB", 12.0)))

    found = best_ball(("QB", "RB"), mine, theirs, others=[], runs=RUNS)

    # The top half of two is the higher score, from the very same draws.
    assert found.median == found.chance


def test_among_four_teams_alike_the_top_half_is_an_even_chance() -> None:
    others = [alike("Third Squad"), alike("Fourth Squad")]

    found = best_ball(
        ("QB", "RB"), alike("Synthetic Squad"), alike("Rival Squad"), others=others, runs=RUNS
    )

    assert found.median == pytest.approx(0.5, abs=0.06)


def test_a_team_far_ahead_of_the_others_is_sure_of_the_top_half() -> None:
    strong = Side("Synthetic Squad", (entry("Passer", "QB", 40.0), entry("Back", "RB", 30.0)))
    others = [alike("Third Squad"), alike("Fourth Squad")]

    found = best_ball(("QB", "RB"), strong, alike("Rival Squad"), others=others, runs=RUNS)

    assert found.median == 1.0 - UNSETTLED


def test_the_others_best_lineups_count_their_bench_too() -> None:
    # Your team is alike with your opponent, but each other team has a second back for the
    # one RB slot, so its best lineup tends to score more and yours finishes lower.
    deep = [
        Side(
            name,
            (
                entry(f"{name} Passer", "QB", 18.0),
                entry(f"{name} Back", "RB", 12.0),
                entry(f"{name} Runner", "RB", 12.0),
            ),
        )
        for name in ("Third Squad", "Fourth Squad")
    ]
    plain = [alike("Third Squad"), alike("Fourth Squad")]
    mine, theirs = alike("Synthetic Squad"), alike("Rival Squad")

    shallow = best_ball(("QB", "RB"), mine, theirs, others=plain, runs=RUNS)
    found = best_ball(("QB", "RB"), mine, theirs, others=deep, runs=RUNS)

    assert found.median is not None
    assert shallow.median is not None
    assert found.median < shallow.median - 0.05


@pytest.mark.parametrize(
    ("scores", "share"),
    [
        # Four teams, two places: one above and two below is a place.
        ([30.0, 10.0, 5.0], 1.0),
        # Two above leave no place.
        ([30.0, 25.0, 5.0], 0.0),
        # One above and one level share the one place left: half each.
        ([30.0, 20.0, 5.0], 0.5),
        # Three teams, one place: one level with nobody above share it.
        ([20.0, 5.0], 0.5),
        # Two level with you below the one above share the two places left three ways.
        ([30.0, 20.0, 20.0, 5.0, 1.0], 2 / 3),
    ],
)
def test_a_tie_at_the_line_shares_the_places_left_above_it(
    scores: list[float], share: float
) -> None:
    assert top_half_share(20.0, scores) == pytest.approx(share)
