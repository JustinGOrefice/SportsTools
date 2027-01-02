import math
import random
from collections.abc import Sequence
from datetime import timedelta

import pytest

from sportstools.lineup import best_ball as best_ball_module
from sportstools.lineup.best_ball import (
    UNSETTLED,
    best_ball,
    best_ball_survival,
    best_score,
    fill_order,
    filled_score,
    lowest_share,
    pool,
    top_half_share,
)
from sportstools.lineup.matchup import Basis, Entry, Side, count
from sportstools.sleeper.models import RosterSlots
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


def test_the_pool_counts_a_player_signed_after_his_game_at_the_points_he_scored() -> None:
    """Starter or bench, his new team's game still to come adds nothing (#561)."""
    signed = player("Signed", "WR", 9.0, kickoff=AFTER + timedelta(days=1))

    for lineup in (team_lineup([("WR", signed)]), team_lineup([("WR", None)], [signed])):
        [found] = pool(lineup, {"Signed": signed}, AFTER, {"Signed": 18.4}).entries
        assert (found.basis, found.points, found.spread) == (Basis.SCORED, 18.4, 0.0)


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


@pytest.mark.parametrize(
    ("scores", "share"),
    [
        # Every other score is higher: the lowest is yours alone.
        ([30.0, 25.0], 1.0),
        # One lower score leaves you none of it, however many are higher.
        ([30.0, 19.0], 0.0),
        # One level with you, and none lower, share it half each.
        ([30.0, 20.0], 0.5),
        # Two level with you share it three ways.
        ([20.0, 20.0, 30.0], 1 / 3),
        # A score a rounding error away, either side, counts as level.
        ([20.0 + 1e-12, 30.0], 0.5),
        ([20.0 - 1e-12, 30.0], 0.5),
        # Alone, a team has the lowest score.
        ([], 1.0),
    ],
)
def test_the_lowest_score_is_shared_by_the_teams_level_there(
    scores: list[float], share: float
) -> None:
    assert lowest_share(20.0, scores) == pytest.approx(share)


def test_with_two_teams_the_chance_to_survive_is_the_chance_to_win_from_the_same_draws() -> None:
    mine = Side("Synthetic Squad", (entry("Passer", "QB", 18.0), entry("Back", "RB", 12.0)))
    theirs = Side("Rival Squad", (entry("Other", "QB", 17.0), entry("Runner", "RB", 12.0)))

    game = best_ball(SLOTS, mine, theirs, runs=RUNS)
    found = best_ball_survival(SLOTS, {2: theirs, 1: mine}, runs=RUNS)

    # The lower roster id is drawn first, as `best_ball` draws your team first.
    assert found.survival(1) == pytest.approx(game.chance)
    assert found.lowest[2] == pytest.approx(game.chance)
    assert found.scores[1].points == pytest.approx(game.points)
    assert found.scores[1].spread == pytest.approx(game.spread)
    assert found.scores[2].points == pytest.approx(game.their_points)
    assert found.scores[2].spread == pytest.approx(game.their_spread)


def test_among_teams_alike_each_is_as_likely_as_the_others_to_be_cut() -> None:
    teams = {team: alike(f"Squad {team}") for team in range(1, 5)}

    found = best_ball_survival(("QB", "RB"), teams, runs=RUNS)

    assert sum(found.lowest.values()) == pytest.approx(1.0)
    for team in teams:
        assert found.lowest[team] == pytest.approx(0.25, abs=0.05)
        assert found.survival(team) == pytest.approx(1.0 - found.lowest[team])


def test_the_chances_to_be_cut_are_the_same_each_time_from_the_fixed_seed() -> None:
    teams = {team: alike(f"Squad {team}") for team in range(1, 4)}

    assert best_ball_survival(("QB", "RB"), teams, runs=RUNS) == best_ball_survival(
        ("QB", "RB"), teams, runs=RUNS
    )


def test_a_deep_bench_keeps_a_team_off_the_lowest_score() -> None:
    # Each team's best lineup takes the better of its backs, so the team with two backs for the
    # one RB slot scores more and is cut less often than the two with one.
    deep = Side(
        "Deep Squad",
        (
            entry("Deep Passer", "QB", 18.0),
            entry("Deep Back", "RB", 12.0),
            entry("Deep Runner", "RB", 12.0),
        ),
    )
    teams = {1: deep, 2: alike("Second Squad"), 3: alike("Third Squad")}

    found = best_ball_survival(("QB", "RB"), teams, runs=RUNS)

    assert found.scores[1].points > found.scores[2].points + 2.0
    assert found.lowest[1] < found.lowest[2] - 0.15
    assert found.lowest[1] < found.lowest[3] - 0.15


def test_games_already_over_settle_who_is_cut() -> None:
    """As the chance to survive settles it in any league that cuts the lowest score each week,
    so the playoffs page reads 0% and 100% once the week's games are over."""
    teams = {
        1: Side("Synthetic Squad", (scored("Passer", "QB", 22.0),)),
        2: Side("Rival Squad", (scored("Other", "QB", 15.0),)),
        3: Side("Third Squad", (scored("Third", "QB", 30.0),)),
    }

    found = best_ball_survival(("QB",), teams, runs=RUNS)

    assert found.lowest == {1: 0.0, 2: 1.0, 3: 0.0}
    assert found.survival(2) == 0.0
    assert found.survival(1) == 1.0
    assert found.scores[2].points == pytest.approx(15.0)
    assert found.scores[2].spread == pytest.approx(0.0)


def test_a_tie_for_the_lowest_score_is_split_evenly() -> None:
    teams = {
        1: Side("Synthetic Squad", (scored("Passer", "QB", 15.0),)),
        2: Side("Rival Squad", (scored("Other", "QB", 15.0),)),
        3: Side("Third Squad", (scored("Third", "QB", 30.0),)),
    }

    found = best_ball_survival(("QB",), teams, runs=RUNS)

    assert found.lowest == {1: 0.5, 2: 0.5, 3: 0.0}


def test_a_score_already_over_is_settled_only_above_another_one() -> None:
    """The fixed 30 is above the fixed 15, so it is never the lowest. The 15 and the score
    still to come may each be, so their chances stay off 0 and 1."""
    teams = {
        1: Side("Synthetic Squad", (scored("Passer", "QB", 30.0),)),
        2: Side("Rival Squad", (scored("Other", "QB", 15.0),)),
        3: Side("Third Squad", (entry("Third", "QB", 40.0),)),
        4: Side("Fourth Squad", (scored("Fourth", "QB", 60.0),)),
    }

    found = best_ball_survival(("QB",), teams, runs=RUNS)

    assert found.lowest[1] == 0.0
    assert found.lowest[4] == 0.0
    assert found.lowest[2] == 1.0 - UNSETTLED
    assert found.lowest[3] == UNSETTLED
    # Below a score still to come, a fixed score is not settled, however far below it is.
    far = Side("Third Squad", (entry("Third", "QB", 100.0),))
    alone = best_ball_survival(("QB",), {1: teams[1], 3: far}, runs=RUNS)
    assert alone.lowest == {1: 1.0 - UNSETTLED, 3: UNSETTLED}


# The slots of a league with a flex, a superflex, a kicker and individual defenders: the
# positions of each two of them are nested or apart.
NESTED = (
    "QB",
    "RB",
    "RB",
    "WR",
    "WR",
    "TE",
    "FLEX",
    "SUPER_FLEX",
    "K",
    "DL",
    "LB",
    "IDP_FLEX",
)
POSITIONS = ("QB", "QB", "RB", "RB", "RB", "WR", "WR", "WR", "TE", "TE", "K", "DL", "LB", "DB", "P")


def fits(slots: Sequence[str], positions: Sequence[str]) -> list[frozenset[int]]:
    """The slots each player fits, a player listed at every one of his `positions`."""
    return [
        frozenset(
            index
            for index, slot in enumerate(slots)
            if set(position.split("/")) & RosterSlots.eligible_positions(slot)
        )
        for position in positions
    ]


def test_slots_whose_positions_nest_are_filled_from_the_fewest_players() -> None:
    eligible = fits(NESTED, POSITIONS)

    order = fill_order(len(NESTED), eligible)

    assert order is not None
    widths = [sum(1 for found in eligible if index in found) for index in order]
    assert widths == sorted(widths)
    assert sorted(order) == list(range(len(NESTED)))
    # A position's own slots come before FLEX, and FLEX before SUPER_FLEX.
    assert order.index(6) < order.index(7)
    assert max(order.index(index) for index in (0, 1, 2, 3, 4, 5)) < order.index(6)
    # WRRB_FLEX and REC_FLEX share receivers, but each has players the other lacks.
    crossed = ("WR", "WRRB_FLEX", "REC_FLEX")
    assert fill_order(len(crossed), fits(crossed, POSITIONS)) is None
    # Without a receiver they share nobody.
    assert fill_order(len(crossed), fits(crossed, ("RB", "TE", "QB"))) is not None
    nested = ("WRRB_FLEX", "FLEX", "SUPER_FLEX")
    assert fill_order(len(nested), fits(nested, POSITIONS)) is not None


def test_a_player_who_fits_two_slots_goes_to_the_one_fewer_players_fit() -> None:
    # Filling RB first would start the player who fits both there and leave WR empty: 10.
    # WR goes first, since only he fits it, and RB to the back: 15.
    eligible = fits(("RB", "WR"), ("RB/WR", "RB"))
    score = best_ball_module.lineup_scorer(("RB", "WR"), eligible)

    assert fill_order(2, eligible) == (1, 0)
    assert score([10.0, 5.0]) == pytest.approx(15.0)


def test_players_whose_slots_cross_are_filled_as_the_start_sit_engine_fills_them(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # With a receiver too, RB and WR share the player who fits both, and each has one the other
    # lacks, so no order is sure to find the best lineup: back 5 at RB and the player who fits
    # both at WR, 15, where RB first gives 14.
    eligible = fits(("RB", "WR"), ("RB/WR", "RB", "WR"))
    assigned: list[float] = []

    def assignment(
        slots: Sequence[str], found: Sequence[frozenset[int]], draws: Sequence[float]
    ) -> float:
        assigned.append(best_score(slots, found, draws))
        return assigned[-1]

    monkeypatch.setattr(best_ball_module, "best_score", assignment)
    score = best_ball_module.lineup_scorer(("RB", "WR"), eligible)

    assert fill_order(2, eligible) is None
    assert score([10.0, 5.0, 4.0]) == pytest.approx(15.0)
    assert assigned == [pytest.approx(15.0)]


# The slots of every kind Sleeper names here, for made-up leagues drawn from them.
EVERY_SLOT = (
    "QB",
    "RB",
    "WR",
    "TE",
    "K",
    "DEF",
    "DL",
    "LB",
    "DB",
    "FLEX",
    "SUPER_FLEX",
    "WRRB_FLEX",
    "REC_FLEX",
    "IDP_FLEX",
)
EVERY_POSITION = ("QB", "RB", "WR", "TE", "K", "DEF", "DL", "LB", "DB", "P")


def test_a_best_lineup_is_the_start_sit_engine_s_for_any_slots_and_players() -> None:
    """Made-up leagues and teams, players listed at up to three positions among them, each
    scored as `best_ball_survival` scores it, against the start/sit engine's assignment."""
    rng = random.Random(11)  # noqa: S311 - made-up leagues, not a secret
    filled = mixed = 0
    for _ in range(300):
        slots = [rng.choice(EVERY_SLOT) for _ in range(rng.randint(1, 10))]
        listed = [
            "/".join(rng.sample(EVERY_POSITION, rng.choice((1, 1, 2, 3))))
            for _ in range(rng.randint(0, 14))
        ]
        eligible = fits(slots, listed)
        score = best_ball_module.lineup_scorer(slots, eligible)
        if fill_order(len(slots), eligible) is not None:
            filled += 1
            mixed += any("/" in position for position in listed)
        for _ in range(10):
            # Some draws level with each other or below zero, as fixed scores may be.
            if rng.random() < 0.3:
                draws = [float(rng.choice((0, 0, 5, 10, -2, 3))) for _ in listed]
            else:
                draws = [rng.gauss(3.0, 6.0) for _ in listed]
            expected = best_score(slots, eligible, draws)
            assert score(draws) == pytest.approx(expected)
    # Most teams are filled in order, many with players listed at more than one position.
    assert filled > 150
    assert mixed > 100


@pytest.mark.parametrize(
    "slots",
    [NESTED, ("QB", "RB", "WR", "FLEX"), ("QB", "RB", "WR", "WRRB_FLEX", "FLEX", "SUPER_FLEX")],
)
def test_filling_the_slots_in_order_finds_the_best_lineup(slots: tuple[str, ...]) -> None:
    """Over many made-up draws, some below zero and a punter who fits no slot among them."""
    eligible = fits(slots, POSITIONS)
    order = fill_order(len(slots), eligible)
    assert order is not None
    rng = random.Random(7)  # noqa: S311 - made-up draws, not a secret
    for _ in range(400):
        draws = [rng.gauss(4.0, 6.0) for _ in POSITIONS]
        assert filled_score(order, eligible, draws) == pytest.approx(
            best_score(slots, eligible, draws)
        )


def test_slots_whose_positions_nest_never_need_the_start_sit_engine_s_assignment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def assignment(*_: object) -> float:
        raise AssertionError("the slots nest, so filling them in order is enough")

    monkeypatch.setattr(best_ball_module, "best_score", assignment)
    team = Side("Synthetic Squad", (entry("Passer", "QB", 18.0), entry("Back", "RB", 12.0)))
    other = Side("Rival Squad", (entry("Other", "QB", 17.0), entry("Runner", "RB", 11.0)))

    found = best_ball_survival(SLOTS, {1: team, 2: other}, runs=RUNS)

    assert found.scores[1].points > found.scores[2].points


def test_slots_whose_positions_cross_are_filled_as_the_start_sit_engine_fills_them() -> None:
    # Filling WRRB_FLEX first would take the receiver's 10 there and leave REC_FLEX the tight
    # end's 1. The best lineup starts the back there and the receiver in REC_FLEX: 15.
    team = Side(
        "Synthetic Squad",
        (scored("Wideout", "WR", 10.0), scored("Back", "RB", 5.0), scored("Tight", "TE", 1.0)),
    )
    other = Side("Rival Squad", (scored("Other", "WR", 12.0),))

    found = best_ball_survival(("WRRB_FLEX", "REC_FLEX"), {1: team, 2: other}, runs=RUNS)

    assert found.scores[1].points == pytest.approx(15.0)
    assert found.lowest[1] == 0.0
