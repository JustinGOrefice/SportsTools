import math
import random

import pytest

from sportstools.backtest.leagues import (
    DEFAULT_SLOTS,
    call_groups,
    deal,
    game_pairs,
    grade,
    grade_all,
    graded_positions,
    playable_slots,
    roster_counts,
    rostered,
    same_game_pairs,
    team_calls,
)
from sportstools.backtest.models import GradedPair, WeekReplay
from sportstools.lineup.confidence import chance_to_outscore, combined_spread
from sportstools.projections.models import PLAYER_POSITIONS
from sportstools.sleeper.models import RosterSlots
from tests.backtest.builders import graded


def shuffler(seed: int) -> random.Random:
    return random.Random(seed)  # noqa: S311 - a repeatable shuffle, not a secret


def test_defences_and_defenders_are_graded_only_for_a_lineup_that_starts_them() -> None:
    players = frozenset(PLAYER_POSITIONS)

    assert graded_positions(RosterSlots(("QB", "DEF"), bench=2)) == players | {"DEF"}
    assert graded_positions(RosterSlots(("QB", "IDP_FLEX"), bench=2)) == players | {
        "DL",
        "LB",
        "DB",
    }
    assert graded_positions(RosterSlots(("QB", "LB"), bench=2)) == players | {"LB"}
    assert graded_positions(RosterSlots(("QB",), bench=2)) == players


def test_playable_slots_leave_out_what_the_projections_do_not_cover() -> None:
    slots = RosterSlots(("QB", "RB", "FLEX", "K", "DEF", "IDP_FLEX", "DL", "BN2"), bench=5)

    assert playable_slots(slots) == ("QB", "RB", "FLEX", "K", "DEF", "IDP_FLEX", "DL")


@pytest.mark.parametrize(
    ("starting", "bench", "expected"),
    [
        # A slot each, a running back for the flex, and the bench in turn.
        (DEFAULT_SLOTS.starting, 6, {"QB": 2, "RB": 5, "WR": 4, "TE": 2, "K": 1}),
        # A superflex adds a quarterback, and two flexes add a back and a receiver.
        (
            ("QB", "RB", "WR", "TE", "FLEX", "FLEX", "SUPER_FLEX"),
            2,
            {"QB": 2, "RB": 3, "WR": 3, "TE": 1},
        ),
        # A flex for receivers and tight ends adds a receiver.
        (("WR", "REC_FLEX"), 0, {"WR": 2}),
        # A league without backs or receivers puts its flex and its bench elsewhere.
        (("QB", "TE", "SUPER_FLEX"), 3, {"QB": 4, "TE": 2}),
        # A bench with nobody to put on it stays empty.
        (("K",), 4, {"K": 1}),
        (("DEF",), 4, {"DEF": 1}),
        (("DL",), 4, {"DL": 1}),
        # A defenders' flex adds the defender the team has fewest of, a linebacker of those tied.
        (("DL", "LB", "DB", "IDP_FLEX"), 0, {"DL": 1, "LB": 2, "DB": 1}),
        (("DL", "LB", "IDP_FLEX", "IDP_FLEX"), 0, {"DL": 1, "LB": 2, "DB": 1}),
    ],
)
def test_roster_counts(starting: tuple[str, ...], bench: int, expected: dict[str, int]) -> None:
    assert roster_counts(RosterSlots(starting, bench)) == expected


def test_a_flex_for_tight_ends_alone_adds_one() -> None:
    # No league slot takes only these, so the eligibility is given directly.
    from sportstools.backtest.leagues import _flex_position

    assert _flex_position(frozenset({"TE", "K"}), {"TE": 0, "K": 0}) == "TE"


def test_deal_shares_the_best_projected_players_at_each_position() -> None:
    slots = RosterSlots(("QB", "RB"), bench=1)
    quarterbacks = [graded(f"qb{n}", "QB", projected=20.0 - n) for n in range(5)]
    backs = [graded(f"rb{n}", "RB", projected=15.0 - n) for n in range(5)]
    receivers = [graded("wr0", "WR", projected=30.0)]

    rosters = deal([*quarterbacks, *backs, *receivers], slots, 2, shuffler(3))

    # Each team holds one quarterback and two backs, and no position the league has no use for.
    assert [sorted(player.position for player in roster) for roster in rosters] == [
        ["QB", "RB", "RB"],
        ["QB", "RB", "RB"],
    ]
    dealt = {player.player_id for roster in rosters for player in roster}
    assert dealt == {"qb0", "qb1", "rb0", "rb1", "rb2", "rb3"}


def test_rostered_keeps_the_best_projected_at_each_position_the_league_holds() -> None:
    slots = RosterSlots(("QB", "RB"), bench=1)
    quarterbacks = [graded(f"qb{n}", "QB", projected=20.0 - n) for n in range(5)]
    backs = [graded(f"rb{n}", "RB", projected=15.0) for n in (3, 1, 2, 0, 4)]

    pools = rostered([*backs, *quarterbacks, graded("wr0", "WR")], slots, 2)

    # Two teams hold a quarterback and two backs each. Backs projected alike go by id.
    assert {
        position: [player.player_id for player in pool] for position, pool in pools.items()
    } == {
        "QB": ["qb0", "qb1"],
        "RB": ["rb0", "rb1", "rb2", "rb3"],
    }


def test_deal_is_settled_by_the_random_numbers() -> None:
    slots = RosterSlots(("RB",), bench=0)
    backs = [graded(f"rb{n}", projected=15.0) for n in range(8)]

    first = deal(backs, slots, 8, shuffler(1))
    again = deal(backs, slots, 8, shuffler(1))
    other = deal(backs, slots, 8, shuffler(2))

    assert first == again
    assert first != other
    # Players projected alike are ranked by id before they are shuffled.
    assert deal(backs[::-1], slots, 8, shuffler(1)) == first


def test_deal_with_too_few_players_leaves_teams_short() -> None:
    slots = RosterSlots(("RB", "RB"), bench=0)

    rosters = deal([graded("rb0"), graded("rb1"), graded("rb2")], slots, 2, shuffler(1))

    assert sorted(len(roster) for roster in rosters) == [1, 2]


def test_a_call_is_graded_against_what_the_two_players_scored() -> None:
    slots = RosterSlots(("QB", "RB", "FLEX"), bench=2)
    roster = [
        graded("qb", "QB", projected=18.0, actual=25.0),
        graded("rb1", projected=14.0, spread=6.0, actual=3.0, team="KC", opponent="DAL"),
        graded("rb2", projected=12.0, spread=5.0, actual=9.0, team="MIA", opponent="BUF"),
        graded("wr", "WR", projected=9.0, spread=4.0, actual=11.0, team="DAL", opponent="KC"),
    ]

    calls = team_calls(roster, slots)

    # The quarterback has nobody to come in for him, so that call has no confidence.
    assert [(call.slot, call.position) for call in calls] == [("RB", "RB"), ("FLEX", "RB")]
    back, flex = calls
    assert (back.season, back.week) == (2026, 5)
    # Without the first back, the second moves up and the receiver comes in at the flex.
    assert back.gap == pytest.approx(5.0)
    assert back.spread == pytest.approx(math.hypot(6.0, 4.0))
    assert back.confidence == pytest.approx(chance_to_outscore(14.0, 6.0, 9.0, 4.0))
    assert back.outcome == 0.0  # 3 points against 11
    assert back.same_game is True
    # The back scored 11 below his projection and the receiver 2 above his.
    assert (back.starter_miss, back.other_miss) == (-11.0, 2.0)
    assert flex.gap == pytest.approx(3.0)
    assert flex.confidence == pytest.approx(chance_to_outscore(12.0, 5.0, 9.0, 4.0))
    assert flex.outcome == 0.0  # 9 points against 11
    assert flex.same_game is False
    assert flex.when == (2026, 5)


def test_a_same_game_call_is_graded_with_the_link_between_its_players(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    slots = RosterSlots(("RB", "RB"), bench=2)
    roster = [
        graded("rb1", projected=14.0, spread=6.0, team="KC", opponent="DAL"),
        graded("rb2", projected=12.0, spread=5.0, team="MIA", opponent="BUF"),
        graded("rb3", projected=9.0, spread=4.0, team="DAL", opponent="KC"),
    ]
    monkeypatch.setattr("sportstools.backtest.leagues.SAME_GAME_LINK", 0.4)
    monkeypatch.setattr("sportstools.lineup.advice.SAME_GAME_LINK", 0.4)

    same, other = team_calls(roster, slots)

    # The spread around the gap is the one the confidence was stated with.
    assert same.same_game is True
    assert same.spread == pytest.approx(combined_spread(6.0, 4.0, 0.4))
    assert same.confidence == pytest.approx(chance_to_outscore(14.0, same.spread, 9.0, 0.0))
    assert other.same_game is False
    assert other.spread == pytest.approx(math.hypot(5.0, 4.0))
    assert other.confidence == pytest.approx(chance_to_outscore(12.0, 5.0, 9.0, 4.0))


@pytest.mark.parametrize(("scored", "outcome"), [(12.0, 1.0), (8.0, 0.5), (2.0, 0.0)])
def test_a_tie_counts_as_half_right(scored: float, outcome: float) -> None:
    roster = [graded("rb1", projected=14.0, actual=scored), graded("rb2", actual=8.0)]

    (call,) = team_calls(roster, RosterSlots(("RB",), bench=1))

    assert call.outcome == outcome


def test_teammates_are_in_the_same_game() -> None:
    one, other = graded("rb1"), graded("rb2", opponent="DAL")
    elsewhere = graded("rb3", team="MIA", opponent="BUF")

    assert one.same_game(other)
    assert not one.same_game(elsewhere)


def week_of_backs(week: int = 5) -> WeekReplay:
    players = tuple(
        graded(f"rb{n}", projected=20.0 - n, actual=float((n * 7) % 11), week=week)
        for n in range(8)
    )
    return WeekReplay(2026, week, players)


def test_grade_deals_every_week_into_leagues_and_grades_each_team() -> None:
    slots = RosterSlots(("RB",), bench=1)

    calls = grade([week_of_backs(5), week_of_backs(6)], slots, teams=4, leagues=3)

    # One call for each of 4 teams, in each of 3 leagues, in each of 2 weeks.
    assert len(calls) == 24
    assert {call.when for call in calls} == {(2026, 5), (2026, 6)}
    assert all(call.confidence > 0.5 for call in calls)


def test_the_seed_settles_the_leagues_whatever_else_is_replayed() -> None:
    slots = RosterSlots(("RB",), bench=1)
    alone = grade([week_of_backs(6)], slots, teams=4, leagues=2, seed=9)
    together = grade([week_of_backs(5), week_of_backs(6)], slots, teams=4, leagues=2, seed=9)

    assert together[-len(alone) :] == alone
    assert grade([week_of_backs(6)], slots, teams=4, leagues=2, seed=9) == alone
    assert grade([week_of_backs(6)], slots, teams=4, leagues=2, seed=10) != alone


def test_a_week_with_nobody_to_grade_gives_no_calls() -> None:
    assert grade([WeekReplay(2026, 1, ())]) == []


def test_grade_all_gives_the_same_calls_as_grade() -> None:
    weeks = [week_of_backs(5), week_of_backs(6)]
    slots = RosterSlots(("RB",), bench=1)

    graded_leagues = grade_all(weeks, slots, teams=4, leagues=3, seed=4)

    assert graded_leagues.calls == grade(weeks, slots, teams=4, leagues=3, seed=4)


def test_each_league_pairs_its_teams_into_matchups() -> None:
    weeks = [week_of_backs(5), week_of_backs(6)]

    matchups = grade_all(weeks, RosterSlots(("RB",), bench=1), teams=4, leagues=3).matchups

    # Two games among 4 teams, in each of 3 leagues, in each of 2 weeks.
    assert len(matchups) == 12
    assert {matchup.when for matchup in matchups} == {(2026, 5), (2026, 6)}
    assert all(matchup.confidence >= 0.5 for matchup in matchups)


def test_with_an_odd_number_of_teams_the_last_has_no_game() -> None:
    matchups = grade_all(
        [week_of_backs()], RosterSlots(("RB",), bench=0), teams=3, leagues=1
    ).matchups

    assert len(matchups) == 1


def test_a_matchup_is_graded_from_the_favourite_with_the_chance_matchups_gives() -> None:
    # Each team rosters one back: rb0 is projected for 20 and scores 0, rb1 for 19 and 4.
    week = WeekReplay(
        2026,
        5,
        (
            graded("rb0", projected=20.0, spread=6.0, actual=0.0),
            graded("rb1", projected=17.0, spread=8.0, actual=4.0, team="MIA", opponent="BUF"),
        ),
    )

    (matchup,) = grade_all([week], RosterSlots(("RB",), bench=0), teams=2, leagues=1).matchups

    assert matchup.gap == pytest.approx(3.0)
    assert matchup.spread == pytest.approx(10.0)
    assert matchup.confidence == pytest.approx(chance_to_outscore(20.0, 6.0, 17.0, 8.0))
    # The favourite, rb0's team, scored less.
    assert matchup.outcome == 0.0


def test_a_tied_matchup_counts_as_half() -> None:
    week = WeekReplay(
        2026,
        5,
        (
            graded("rb0", projected=12.0, actual=9.0),
            graded("rb1", projected=10.0, actual=9.0, team="MIA", opponent="BUF"),
        ),
    )

    (matchup,) = grade_all([week], RosterSlots(("RB",), bench=0), teams=2, leagues=1).matchups

    assert matchup.outcome == 0.5


def test_a_team_sums_its_starters_and_leaves_its_bench_out() -> None:
    # Each team holds two backs and starts the one projected higher. However the four are
    # dealt, the favourite's starter scores 10 and the other starter 0, while rb3 scores 30
    # from a bench, which would change the result in some deals if the bench counted.
    week = WeekReplay(
        2026,
        5,
        (
            graded("rb0", projected=20.0, actual=10.0),
            graded("rb1", projected=19.0, actual=0.0, team="MIA", opponent="BUF"),
            graded("rb2", projected=5.0, actual=0.0),
            graded("rb3", projected=4.0, actual=30.0, team="MIA", opponent="BUF"),
        ),
    )

    for seed in range(8):
        (matchup,) = grade_all(
            [week], RosterSlots(("RB",), bench=1), teams=2, leagues=1, seed=seed
        ).matchups
        assert matchup.outcome == 1.0


def test_an_empty_slot_counts_for_nothing() -> None:
    # Two teams start a back and a receiver, but only the backs are there to start.
    week = WeekReplay(
        2026,
        5,
        (
            graded("rb0", projected=10.0, actual=8.0),
            graded("rb1", projected=9.0, actual=12.0, team="MIA", opponent="BUF"),
        ),
    )

    (matchup,) = grade_all([week], RosterSlots(("RB", "WR"), bench=0), teams=2, leagues=1).matchups

    assert matchup.gap == pytest.approx(1.0)
    assert matchup.outcome == 0.0


@pytest.mark.parametrize(
    ("starting", "together", "apart"),
    [
        # A flex joins backs, receivers and tight ends. Nothing joins a quarterback or a kicker.
        (
            DEFAULT_SLOTS.starting,
            [("RB", "WR"), ("RB", "TE"), ("WR", "TE")],
            [("QB", "RB"), ("K", "TE")],
        ),
        # A superflex joins the quarterbacks to them.
        (("QB", "RB", "SUPER_FLEX"), [("QB", "RB"), ("QB", "TE")], [("QB", "K")]),
        # Two flexes join three positions through the receivers they both take.
        (("WRRB_FLEX", "REC_FLEX"), [("RB", "TE"), ("RB", "WR")], [("QB", "RB")]),
        # Without a flex every position stands alone.
        (("QB", "RB", "WR", "TE"), [], [("RB", "WR"), ("WR", "TE")]),
    ],
)
def test_call_groups_join_the_positions_a_call_can_set_against_each_other(
    starting: tuple[str, ...], together: list[tuple[str, str]], apart: list[tuple[str, str]]
) -> None:
    groups = call_groups(RosterSlots(starting, bench=0))

    assert all(groups[first] == groups[second] for first, second in together)
    assert all(groups[first] != groups[second] for first, second in apart)


def week_of_two_games() -> WeekReplay:
    kc, dal, mia = (
        {"team": "KC", "opponent": "DAL"},
        {"team": "DAL", "opponent": "KC"},
        {"team": "MIA", "opponent": "BUF"},
    )
    players = (
        graded("qb1", "QB", projected=20.0, **kc),
        graded("qb2", "QB", projected=19.0, **dal),
        graded("rb1", projected=15.0, spread=5.0, actual=20.0, **kc),
        graded("rb2", projected=14.0, spread=4.0, actual=10.0, **kc),
        graded("wr1", "WR", projected=13.0, spread=6.0, actual=16.0, **dal),
        graded("rb3", projected=12.0, spread=5.0, actual=2.0, **mia),
        graded("k1", "K", projected=8.0, **kc),
        graded("k2", "K", projected=8.0, **dal),
    )
    return WeekReplay(2026, 5, players)


def test_same_game_pairs_are_the_rostered_players_who_could_meet_in_a_call() -> None:
    slots = RosterSlots(("QB", "RB", "FLEX", "K"), bench=1)

    pairs = same_game_pairs([week_of_two_games()], slots, teams=2)

    # The two backs are teammates and the receiver is their opponent. The back in the
    # other game pairs with nobody, a quarterback meets no back, and a league that holds
    # one quarterback and one kicker a team never chooses between two of either.
    assert pairs == [
        GradedPair(2026, 5, first=1.0, second=-1.0, teammates=True, positions=("RB", "RB")),
        GradedPair(2026, 5, first=1.0, second=0.5, teammates=False, positions=("RB", "WR")),
        GradedPair(2026, 5, first=-1.0, second=0.5, teammates=False, positions=("RB", "WR")),
    ]
    assert pairs[0].when == (2026, 5)


def test_same_game_pairs_leave_out_what_the_league_does_not_roster_or_cannot_measure() -> None:
    slots = RosterSlots(("RB",), bench=1)
    backs = (
        graded("rb1", projected=15.0, actual=20.0),
        graded("rb2", projected=14.0, spread=0.0),
        graded("rb3", projected=13.0, actual=8.0),
        graded("rb4", projected=12.0, actual=2.0),
        graded("rb5", projected=1.0, actual=30.0),
    )

    pairs = same_game_pairs([WeekReplay(2026, 5, backs)], slots, teams=2)

    # Two teams hold four backs, so the fifth is nobody's. The second has no spread to
    # measure a miss against.
    assert [(pair.first, pair.second) for pair in pairs] == [(1.0, -1.0), (1.0, -2.0), (-1.0, -2.0)]
    assert same_game_pairs([WeekReplay(2026, 1, ())]) == []


def test_game_pairs_are_every_two_rostered_players_in_one_game_whatever_their_positions() -> None:
    slots = RosterSlots(("QB", "RB", "FLEX", "K"), bench=1)

    pairs = game_pairs([week_of_two_games()], slots, teams=2)

    # The two quarterbacks, the backs, the receiver and the two kickers of KC and DAL all
    # pair with each other, which no start/sit call does. The back in the other game pairs
    # with nobody.
    found = {(pair.positions, pair.teammates) for pair in pairs}
    assert len(pairs) == 21
    assert (("QB", "QB"), False) in found
    assert (("QB", "RB"), True) in found
    assert (("QB", "WR"), False) in found
    assert (("K", "K"), False) in found
    quarterback_and_back = next(
        pair for pair in pairs if pair.positions == ("QB", "RB") and pair.teammates
    )
    # The quarterback scored 10 points under his projection, two spreads, and the first
    # back 5 points over, one spread.
    assert (quarterback_and_back.first, quarterback_and_back.second) == (-2.0, 1.0)


def test_game_pairs_hold_every_pair_that_same_game_pairs_does() -> None:
    week = [week_of_two_games()]

    assert set(same_game_pairs(week)) <= set(game_pairs(week))
    assert game_pairs([WeekReplay(2026, 1, ())]) == []
