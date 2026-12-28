import math

import pytest

from sportstools.values.rookies import (
    FITTED_DRAFTED,
    FITTED_SCALES,
    FITTED_WORTH,
    NFL_PICKS,
    PROSPECTS,
    RookieFit,
    RookiePosition,
    fitted_rookies,
    pick_worth,
    pick_worths,
)
from sportstools.values.worth import Replacement, replacement_levels
from sportstools.waivers.targets import STASH_MARGIN

# One player taken with the first NFL pick of every class, and nobody after him.
ONE_TAKEN = (1.0,) * len(NFL_PICKS)
# One scale for every league, on which a later value is what the players given it added, less
# 10 points.
LEVEL_SCALE = {72: ((0.0, 10.0), (990.0, 1000.0))}

EIGHT_TEAMS = {"QB": 16, "RB": 24, "WR": 24, "TE": 8}


def league(**starters: int) -> dict[str, Replacement]:
    return {
        position: Replacement(position, count, points=9.0) for position, count in starters.items()
    }


def test_what_a_prospect_adds_falls_with_the_nfl_pick() -> None:
    backs = RookiePosition({24: (100.0, 0.5)}, ONE_TAKEN)

    assert backs.added(24, 1) == pytest.approx(100 * math.exp(-0.5))
    assert backs.added(24, 16) == pytest.approx(100 * math.exp(-2.0))


@pytest.mark.parametrize(
    ("starters", "worth"),
    # Between two rows a worth between theirs, and past either end the nearest row's.
    [(12, 100.0), (15, 150.0), (18, 200.0), (24, 300.0), (8, 100.0), (30, 300.0), (0, 100.0)],
)
def test_a_number_of_starters_between_two_rows_is_worth_between_them(
    starters: int, worth: float
) -> None:
    backs = RookiePosition({24: (300.0, 0.0), 12: (100.0, 0.0)}, ONE_TAKEN)

    assert backs.added(starters, 40) == pytest.approx(worth)


def test_the_chance_of_each_nfl_pick_adds_up_to_the_players_drafted() -> None:
    backs = fitted_rookies().positions["RB"]

    assert backs.chance(1) == backs.drafted[0]
    # From the 65th pick to the 96th, 32 picks share the players taken between them.
    expected = (backs.drafted[10] - backs.drafted[9]) / 32
    assert backs.chance(65) == backs.chance(96) == pytest.approx(expected)
    drafted = sum(backs.chance(nfl_pick) for nfl_pick in range(1, NFL_PICKS[-1] + 1))
    assert drafted == pytest.approx(backs.drafted[-1])


@pytest.mark.parametrize(
    ("added", "later"),
    # What players with no later value add is worth nothing, and the best players' value is
    # the most a pick is given.
    [(5.0, 0.0), (30.0, 0.0), (65.0, 10.0), (100.0, 20.0), (150.0, 60.0), (900.0, 100.0)],
)
def test_a_pick_gets_the_later_value_of_players_who_added_as_much(
    added: float, later: float
) -> None:
    fit = RookieFit({}, {72: ((0.0, 30.0), (20.0, 100.0), (100.0, 200.0))})

    assert fit.later_value(added, 72) == pytest.approx(later)


@pytest.mark.parametrize(
    ("starters", "later"),
    # Between two leagues a value between theirs, and past either end the nearest league's.
    [(70, 80.0), (80, 60.0), (90, 40.0), (40, 80.0), (120, 40.0)],
)
def test_a_league_between_two_scales_takes_a_value_between_theirs(
    starters: int, later: float
) -> None:
    fit = RookieFit({}, {90: ((0.0, 0.0), (80.0, 200.0)), 70: ((0.0, 0.0), (160.0, 200.0))})

    assert fit.later_value(100.0, starters) == pytest.approx(later)


@pytest.mark.parametrize(
    ("added", "later"), [(0.0, 0.0), (5.0, 10.0), (10.0, 20.0), (30.0, 60.0), (90.0, 100.0)]
)
def test_below_the_scale_a_value_falls_away_to_nothing(added: float, later: float) -> None:
    fit = RookieFit({}, {90: ((20.0, 10.0), (100.0, 50.0))})

    assert fit.later_value(added, 90) == pytest.approx(later)


def test_a_pick_is_put_on_the_scale_of_a_league_of_its_size() -> None:
    backs = {"RB": RookiePosition({24: (200.0, 0.0)}, ONE_TAKEN)}
    fit = RookieFit(backs, {24: ((0.0, 0.0), (400.0, 400.0)), 36: ((0.0, 0.0), (100.0, 400.0))})

    # Kickers are not counted among the starters: no rookie is valued at the position.
    worth = pick_worth(1, league(RB=24, K=12), fit)
    assert worth.later == pytest.approx(worth.added)


def test_a_pick_is_worth_the_average_over_classes_that_vary() -> None:
    fit = RookieFit({"RB": RookiePosition({24: (200.0, 0.0)}, ONE_TAKEN)}, LEVEL_SCALE)

    # One such back a class on average: a class has one or more of them in 1 - 1/e of years,
    # and two or more in 1 - 2/e.
    first, second = (pick_worth(pick, league(RB=24), fit) for pick in (1, 2))
    assert first.added == pytest.approx(200 * (1 - math.exp(-1)))
    assert first.later == pytest.approx(first.added - 10)
    assert second.added == pytest.approx(200 * (1 - 2 * math.exp(-1)))


def test_the_best_prospects_go_first_whatever_their_position() -> None:
    # A quarterback worth 100 and a receiver worth 40, one of each a class.
    fit = RookieFit(
        {
            "WR": RookiePosition({24: (40.0, 0.0)}, ONE_TAKEN),
            "QB": RookiePosition({12: (100.0, 0.0)}, ONE_TAKEN),
        },
        LEVEL_SCALE,
    )

    none, one = math.exp(-1), math.exp(-2)
    both = pick_worth(1, league(QB=12, WR=24), fit).added
    # The quarterback when there is one, and else the receiver when there is one.
    assert both == pytest.approx(100 * (1 - none) + 40 * (none - one))
    assert pick_worth(1, league(WR=24), fit).added == pytest.approx(40 * (1 - none))


def test_a_league_with_no_slot_for_a_rookie_has_picks_worth_nothing() -> None:
    worth = pick_worth(1, league(K=12))

    assert (worth.later, worth.added) == (0.0, 0.0)


@pytest.mark.parametrize("pick", [0, -1])
def test_picks_are_counted_from_one(pick: int) -> None:
    with pytest.raises(ValueError, match="counted from 1"):
        pick_worth(pick, league(RB=24))


def test_several_picks_are_each_worth_what_they_are_alone() -> None:
    levels = league(**EIGHT_TEAMS)

    assert pick_worths([12, 3], levels) == {
        12: pick_worth(12, levels),
        3: pick_worth(3, levels),
    }


def test_each_fitted_pick_is_worth_less_than_the_one_before() -> None:
    worths = list(pick_worths(range(1, 33), league(**EIGHT_TEAMS)).values())

    added = [worth.added for worth in worths]
    assert added == sorted(added, reverse=True)
    assert len(set(added)) == len(added)
    later = [worth.later for worth in worths]
    assert later == sorted(later, reverse=True)
    # Four rounds of eight: the first is worth one of the best players, and the last less than
    # what tells two players apart.
    assert later[0] > 200
    assert 0 < later[-1] < STASH_MARGIN


def test_a_league_that_starts_more_players_values_the_same_pick_more() -> None:
    one_quarterback = league(**(EIGHT_TEAMS | {"QB": 8}))

    for pick in (1, 4, 12, 24):
        two = pick_worth(pick, league(**EIGHT_TEAMS))
        assert two.added > pick_worth(pick, one_quarterback).added


def test_a_pick_reads_the_league_s_own_replacement_levels() -> None:
    points = {
        "QB": [20.0 - number for number in range(12)],
        "RB": [16.0 - number / 2 for number in range(24)],
        "WR": [15.0 - number / 2 for number in range(24)],
        "TE": [10.0 - number for number in range(8)],
    }
    levels = replacement_levels(["QB", "QB", "RB", "WR", "TE", "FLEX", "K"], 4, points)

    starters = {position: level.starters for position, level in levels.items()}
    assert starters["QB"] == 8
    assert pick_worth(3, levels) == pick_worth(3, league(**starters))


def test_the_fitted_rows_can_be_read() -> None:
    fit = fitted_rookies()

    assert tuple(fit.positions) == PROSPECTS
    rows = [(position, starters) for position, starters, *_ in FITTED_WORTH]
    assert rows == sorted(rows, key=lambda row: (PROSPECTS.index(row[0]), row[1]))
    assert all(scale > 0 and fall > 0 for _, _, scale, fall in FITTED_WORTH)
    for drafted in FITTED_DRAFTED.values():
        assert len(drafted) == len(NFL_PICKS)
        assert list(drafted) == sorted(drafted)
    # One pick takes one player.
    for nfl_pick in range(1, NFL_PICKS[-1] + 1):
        assert sum(found.chance(nfl_pick) for found in fit.positions.values()) <= 1
    for scale in FITTED_SCALES.values():
        values, added = zip(*scale, strict=True)
        assert values[0] > 0
        assert added[0] > 0
        assert list(values) == sorted(set(values))
        assert list(added) == sorted(set(added))


def test_the_first_pick_is_worth_the_best_players_and_no_more() -> None:
    twelve_teams = {"QB": 12, "RB": 30, "WR": 42, "TE": 12}
    for starters in (EIGHT_TEAMS, twelve_teams, twelve_teams | {"QB": 24}):
        best, reached = FITTED_SCALES[sum(starters.values())][-1]
        first, second = (pick_worth(pick, league(**starters)) for pick in (1, 2))
        assert first.added > reached
        assert first.later == best
        assert second.later < best
