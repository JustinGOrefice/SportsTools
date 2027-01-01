import itertools
import math
from collections.abc import Sequence
from typing import Any

import pytest
from pydantic import ValidationError

from sportstools.lineup.confidence import chance_to_outscore
from sportstools.lineup.matchup import Basis, Entry, Side
from sportstools.lineup.playoffs import (
    Duel,
    TitleOdds,
    best_against_worst,
    has_lost,
    last_playoff_week,
    last_week,
    league_weeks,
    place_weeks,
    playoff_rounds,
    reseeded_odds,
    round_chance,
    round_weeks,
    scored,
    settled,
    third_place,
    title_odds,
    title_path,
)
from sportstools.sleeper.models import (
    TWO_WEEK_FINAL,
    TWO_WEEK_ROUNDS,
    BracketMatch,
    League,
    LeagueSettings,
)

WEEKS = {1: (15,), 2: (16,), 3: (17,)}


def match(round_number: int, number: int, **sides: Any) -> BracketMatch:
    """A match as Sleeper sends it: `t1=3`, `t1_from={"w": 1}`, `w=3` and so on."""
    return BracketMatch.model_validate({"r": round_number, "m": number} | sides)


def six_teams(**decided: dict[str, Any]) -> list[BracketMatch]:
    """The six-team bracket of Sleeper's documentation, with made-up teams 1 to 6.

    Teams 1 and 2 have a bye in round 1. The games for fifth and third place come from losers.
    `decided` adds fields to a match by its number, such as `m1={"w": 3, "l": 6}`.
    """
    matches = [
        {"r": 1, "m": 1, "t1": 3, "t2": 6},
        {"r": 1, "m": 2, "t1": 4, "t2": 5},
        {"r": 2, "m": 3, "t1": 1, "t2": None, "t2_from": {"w": 1}},
        {"r": 2, "m": 4, "t1": 2, "t2": None, "t2_from": {"w": 2}},
        {"r": 2, "m": 5, "t1_from": {"l": 1}, "t2_from": {"l": 2}, "p": 5},
        {"r": 3, "m": 6, "t1_from": {"w": 3}, "t2_from": {"w": 4}, "p": 1},
        {"r": 3, "m": 7, "t1_from": {"l": 3}, "t2_from": {"l": 4}, "p": 3},
    ]
    return [
        BracketMatch.model_validate(found | decided.get(f"m{found['m']}", {})) for found in matches
    ]


def lower_wins(weeks: tuple[int, ...], first: int, second: int) -> float:
    """The team with the lower roster id wins three times in four."""
    return 0.75 if first < second else 0.25


@pytest.mark.parametrize(
    ("round_type", "expected"),
    [
        (None, {1: (15,), 2: (16,), 3: (17,)}),
        (0, {1: (15,), 2: (16,), 3: (17,)}),
        (TWO_WEEK_FINAL, {1: (15,), 2: (16,), 3: (17, 18)}),
        (TWO_WEEK_ROUNDS, {1: (15, 16), 2: (17, 18), 3: (19, 20)}),
    ],
)
def test_a_round_lasts_one_week_or_two(
    round_type: int | None, expected: dict[int, tuple[int, ...]]
) -> None:
    assert round_weeks(15, round_type, 3) == expected


@pytest.mark.parametrize(
    ("teams", "rounds"),
    [(0, 0), (1, 0), (2, 1), (3, 2), (4, 2), (5, 3), (6, 3), (8, 3), (10, 4), (12, 4), (16, 4)],
)
def test_a_bracket_takes_enough_rounds_for_its_teams(teams: int, rounds: int) -> None:
    assert playoff_rounds(teams) == rounds


@pytest.mark.parametrize(
    ("settings", "last"),
    [
        ({"playoff_week_start": 15, "playoff_teams": 6}, 17),
        ({"playoff_week_start": 15, "playoff_teams": 4}, 16),
        ({"playoff_week_start": 14, "playoff_teams": 12}, 17),
        ({"playoff_week_start": 15, "playoff_teams": 6, "playoff_round_type": 0}, 17),
        ({"playoff_week_start": 15, "playoff_teams": 6, "playoff_round_type": TWO_WEEK_FINAL}, 18),
        ({"playoff_week_start": 13, "playoff_teams": 6, "playoff_round_type": TWO_WEEK_ROUNDS}, 18),
    ],
)
def test_the_last_playoff_week_comes_from_the_league_s_settings(
    settings: dict[str, int], last: int
) -> None:
    assert last_playoff_week(LeagueSettings.model_validate(settings)) == last


@pytest.mark.parametrize(
    "settings",
    [
        {},
        {"playoff_week_start": 0, "playoff_teams": 6},
        {"playoff_week_start": 15},
        {"playoff_week_start": 15, "playoff_teams": 1},
    ],
)
def test_the_last_playoff_week_is_unknown_when_the_settings_do_not_say(
    settings: dict[str, int],
) -> None:
    assert last_playoff_week(LeagueSettings.model_validate(settings)) is None


@pytest.mark.parametrize(
    ("settings", "last"),
    [
        ({"playoff_week_start": 15, "playoff_teams": 6}, 17),
        ({"playoff_week_start": 15, "playoff_teams": 4}, 16),
        ({"playoff_week_start": 13, "playoff_teams": 4}, 14),
        # Where the settings do not say when the playoffs end, as in a league without
        # playoffs, week 17 is taken as the last, so week 18 never counts.
        ({}, 17),
        ({"playoff_week_start": 0, "playoff_teams": 6}, 17),
        ({"playoff_week_start": 15}, 17),
    ],
)
def test_a_league_s_last_week_is_its_final_s_or_week_17(
    settings: dict[str, int], last: int
) -> None:
    found = League.model_validate(
        {"league_id": "1", "name": "Synthetic", "season": "2026", "settings": settings}
    )

    assert last_week(found) == last
    assert league_weeks(last_week(found), range(1, 19)) == list(range(1, last + 1))


def test_a_league_s_weeks_keep_the_order_and_gaps_they_are_given_in() -> None:
    assert league_weeks(14, [3, 9, 14, 15, 18]) == [3, 9, 14]
    assert league_weeks(14, []) == []


def test_the_title_path_leaves_out_the_games_teams_reach_by_losing() -> None:
    # Sleeper lists the matches in order, but nothing here should rest on that.
    bracket = list(reversed(six_teams()))

    assert [found.number for found in title_path(bracket)] == [1, 2, 3, 4, 6]


def test_a_source_written_where_the_team_would_be_is_read_as_a_source() -> None:
    # Sleeper's documentation also shows a side's source in place of its team.
    found = match(2, 3, t1=1, t2={"w": 1})

    assert found.team2 is None
    assert found.team2_from is not None
    assert found.team2_from.winner == 1
    assert found.teams == (1,)


def test_a_side_with_its_source_given_twice_keeps_the_source() -> None:
    found = match(2, 3, t1=1, t2={"w": 1}, t2_from={"w": 2})

    assert found.team2_from is not None
    assert found.team2_from.winner == 2


def test_a_match_that_is_not_an_object_is_refused() -> None:
    with pytest.raises(ValidationError):
        BracketMatch.model_validate([1, 2])


def test_each_team_s_chance_follows_it_through_the_bracket() -> None:
    odds = title_odds(title_path(six_teams()), WEEKS, lower_wins)

    # Team 1 has a bye, then is the lower id in every match it can play.
    assert odds.title(1) == pytest.approx(0.75 * 0.75)
    # Team 2 too, but it meets team 1 in the final three times in four.
    assert odds.title(2) == pytest.approx(0.75 * (0.75 * 0.25 + 0.25 * 0.75))
    assert odds.title(3) == pytest.approx(0.75 * 0.25 * 0.375)
    assert odds.title(6) == pytest.approx(0.25 * 0.25 * 0.25)
    assert sum(odds.title(team) for team in range(1, 7)) == pytest.approx(1.0)
    assert odds.reach_final(1) == pytest.approx(0.75)
    assert odds.contenders() == [1, 2, 3, 4, 5, 6]


def test_the_next_match_names_who_may_be_met_there() -> None:
    odds = title_odds(title_path(six_teams()), WEEKS, lower_wins)

    semifinal = odds.next_match(1)
    assert semifinal is not None
    assert semifinal.match.number == 3
    assert semifinal.weeks == (16,)
    assert semifinal.opponents(1) == pytest.approx({3: 0.75, 6: 0.25})
    assert semifinal.chance(1) == pytest.approx(0.75)
    # Team 3 must win round 1 to be there, and then wins it a time in four.
    assert semifinal.chance(3) == pytest.approx(0.25)
    assert semifinal.opponents(3) == {1: 1.0}
    assert semifinal.chance(4) is None
    assert semifinal.opponents(4) == {}
    first_round = odds.next_match(3)
    assert first_round is not None
    assert first_round.match.number == 1


def test_each_round_is_judged_over_its_own_weeks() -> None:
    asked: list[tuple[tuple[int, ...], int, int]] = []

    def record(weeks: tuple[int, ...], first: int, second: int) -> float:
        asked.append((weeks, first, second))
        return 0.5

    title_odds(title_path(six_teams()), {1: (14, 15), 2: (16,), 3: (17,)}, record)

    assert asked[0] == ((14, 15), 3, 6)
    assert ((16,), 1, 3) in asked
    assert ((17,), 1, 2) in asked


def test_a_decided_match_sends_its_winner_on() -> None:
    bracket = six_teams(m1={"w": 3, "l": 6}, m3={"t2": 3})

    odds = title_odds(title_path(bracket), WEEKS, lower_wins)

    assert odds.title(6) == 0.0
    assert not odds.alive(6)
    assert odds.next_match(6) is None
    assert odds.matches[0].decided
    assert odds.next_match(3) is odds.matches[2]
    assert odds.title(3) == pytest.approx(0.25 * 0.375)


def test_once_the_final_is_decided_its_winner_has_the_title() -> None:
    bracket = six_teams(
        m1={"w": 3, "l": 6},
        m2={"w": 4, "l": 5},
        m3={"t2": 3, "w": 1, "l": 3},
        m4={"t2": 4, "w": 4, "l": 2},
        m6={"t1": 1, "t2": 4, "w": 4, "l": 1},
    )

    odds = title_odds(title_path(bracket), WEEKS, lower_wins)

    assert odds.title(4) == 1.0
    assert odds.title(1) == 0.0
    assert odds.final.decided
    assert not odds.alive(4)
    assert odds.contenders() == []


def test_a_side_nobody_fills_is_a_bye() -> None:
    bracket = [match(1, 1, t1=1), match(2, 2, t1_from={"w": 1}, t2=2)]

    odds = title_odds(title_path(bracket), {1: (15,), 2: (16,)}, lower_wins)

    assert odds.matches[0].winning == {1: 1.0}
    assert odds.title(1) == pytest.approx(0.75)


def projected(points: float, spread: float) -> Side:
    return Side("Made-up", (Entry("QB", None, Basis.PROJECTED, points, spread),))


def test_a_round_over_two_weeks_adds_them() -> None:
    weeks = [
        (projected(20.0, 5.0), projected(10.0, 5.0)),
        (projected(10.0, 5.0), projected(14.0, 5.0)),
    ]

    # The gap over both weeks is 10 - 4 = 6, with a variance of 50 + 50.
    assert round_chance(weeks) == pytest.approx(chance_to_outscore(6.0, 10.0, 0.0, 0.0))


def test_a_round_with_points_to_come_is_never_certain() -> None:
    far_behind = [(projected(10.0, 1.0), projected(200.0, 1.0))]

    assert 0.0 < round_chance(far_behind) < 1e-9
    assert 1.0 - 1e-9 < round_chance([(second, first) for first, second in far_behind]) < 1.0


def test_a_week_already_played_counts_at_its_points() -> None:
    week = scored("Made-up", 101.5)

    assert week.points == 101.5
    assert week.spread == 0.0
    assert round_chance([(week, scored("Rival", 90.0)), (scored("Made-up", 70.0), week)]) == 0.0


# Re-seeding: after the first round, the best seed left plays the worst.

# Made-up strengths, out of seed order, so that who meets whom changes the chances.
STRENGTH = {1: 6.0, 2: 3.0, 3: 5.0, 4: 2.0, 5: 4.0, 6: 7.0, 7: 1.0, 8: 2.5}


def stronger(weeks: tuple[int, ...], first: int, second: int) -> float:
    """Each team wins in proportion to its made-up strength."""
    del weeks
    return STRENGTH[first] / (STRENGTH[first] + STRENGTH[second])


def by_hand(
    first: Sequence[tuple[int, int | None]], order: Sequence[int], duel: Duel
) -> dict[int, float]:
    """The chance each team wins the title, played out round by round with every outcome.

    The first round's pairs are given, a team alone on a bye; each round after it pairs the
    best seed left with the worst. Written apart from `reseeded_odds`, to check it.
    """
    seed = {team: index for index, team in enumerate(order)}

    def play(pairs: Sequence[tuple[int, int | None]], chance: float) -> dict[int, float]:
        options = []
        for one, other in pairs:
            if other is None:
                options.append([(one, 1.0)])
            else:
                won = duel((), one, other)
                options.append([(one, won), (other, 1.0 - won)])
        title: dict[int, float] = {}
        for result in itertools.product(*options):
            share = chance * math.prod(part for _, part in result)
            left = sorted((team for team, _ in result), key=seed.__getitem__)
            if len(left) == 1:
                title[left[0]] = title.get(left[0], 0.0) + share
                continue
            following = [(left[index], left[-1 - index]) for index in range(len(left) // 2)]
            for team, found in play(following, share).items():
                title[team] = title.get(team, 0.0) + found
        return title

    return play(first, 1.0)


def eight_teams(**decided: dict[str, Any]) -> list[BracketMatch]:
    """An eight-team bracket as Sleeper draws it, with no byes and a game for third place."""
    matches = [
        {"r": 1, "m": 1, "t1": 1, "t2": 8},
        {"r": 1, "m": 2, "t1": 4, "t2": 5},
        {"r": 1, "m": 3, "t1": 3, "t2": 6},
        {"r": 1, "m": 4, "t1": 2, "t2": 7},
        {"r": 2, "m": 5, "t1_from": {"w": 1}, "t2_from": {"w": 2}},
        {"r": 2, "m": 6, "t1_from": {"w": 3}, "t2_from": {"w": 4}},
        {"r": 3, "m": 7, "t1_from": {"w": 5}, "t2_from": {"w": 6}, "p": 1},
        {"r": 3, "m": 8, "t1_from": {"l": 5}, "t2_from": {"l": 6}, "p": 3},
    ]
    return [
        BracketMatch.model_validate(found | decided.get(f"m{found['m']}", {})) for found in matches
    ]


def titles(odds: TitleOdds, teams: int) -> dict[int, float]:
    return {team: odds.title(team) for team in range(1, teams + 1)}


def test_a_re_seeded_round_pairs_the_best_seed_left_with_the_worst() -> None:
    assert best_against_worst([6, 2, 1, 4], {1: 0, 2: 1, 3: 2, 4: 3, 5: 4, 6: 5}) == [
        (1, 6),
        (2, 4),
    ]


@pytest.mark.parametrize(
    ("bracket", "first", "teams"),
    [
        (six_teams(), [(1, None), (2, None), (3, 6), (4, 5)], 6),
        (eight_teams(), [(1, 8), (4, 5), (3, 6), (2, 7)], 8),
    ],
)
def test_re_seeded_title_odds_follow_every_way_each_round_may_end(
    bracket: list[BracketMatch], first: list[tuple[int, int | None]], teams: int
) -> None:
    order = list(range(1, teams + 1))

    odds = reseeded_odds(title_path(bracket), order, WEEKS, stronger)

    assert titles(odds, teams) == pytest.approx(by_hand(first, order, stronger))
    assert sum(titles(odds, teams).values()) == pytest.approx(1.0)
    assert sum(odds.reach_final(team) for team in order) == pytest.approx(2.0)
    # Played as drawn, the same teams have other chances: re-seeding changes the answer.
    as_drawn = title_odds(title_path(bracket), WEEKS, stronger)
    assert titles(as_drawn, teams) != pytest.approx(titles(odds, teams))


def test_after_the_first_round_the_top_seed_may_meet_any_team_left() -> None:
    odds = reseeded_odds(title_path(six_teams()), [1, 2, 3, 4, 5, 6], WEEKS, lower_wins)

    semifinals = odds.next_match(1)
    assert semifinals is not None
    assert semifinals.whole_round
    assert semifinals.weeks == (16,)
    # Team 1 meets the worst seed left: 4 if 3 and 4 win, 5 if 3 and 5 do, else 6. As
    # drawn it would meet 3 or 6.
    assert semifinals.opponents(1) == pytest.approx({4: 0.5625, 5: 0.1875, 6: 0.25})
    assert semifinals.chance(1) == pytest.approx(0.75)
    assert semifinals.playing[3] == pytest.approx(0.75)
    assert odds.title(1) == pytest.approx(0.75 * 0.75)
    # The first round is Sleeper's, match by match.
    first_round = odds.next_match(3)
    assert first_round is not None
    assert not first_round.whole_round
    assert first_round.opponents(3) == {6: 1.0}


def test_a_decided_round_sends_its_winners_on_to_be_re_seeded() -> None:
    bracket = six_teams(m1={"w": 6, "l": 3}, m2={"w": 4, "l": 5})

    odds = reseeded_odds(title_path(bracket), [1, 2, 3, 4, 5, 6], WEEKS, lower_wins)

    assert not odds.alive(3)
    semifinals = odds.next_match(1)
    assert semifinals is not None
    assert semifinals.opponents(1) == {6: 1.0}
    assert semifinals.opponents(2) == {4: 1.0}
    assert semifinals.opponents(3) == {}


def test_a_round_sleeper_has_filled_is_played_as_it_stands() -> None:
    # Once round 1 is over, Sleeper sets round 2's teams and drops its sources.
    bracket = six_teams(
        m1={"w": 6, "l": 3},
        m2={"w": 4, "l": 5},
        m3={"t2": 6, "t2_from": None},
        m4={"t2": 4, "t2_from": None},
    )
    path = title_path(bracket)

    odds = reseeded_odds(path, [1, 2, 3, 4, 5, 6], WEEKS, stronger)

    as_drawn = title_odds(path, WEEKS, stronger)
    assert not any(found.whole_round for found in odds.matches[:4])
    assert titles(odds, 6) == pytest.approx(titles(as_drawn, 6))
    assert odds.next_match(1) is odds.matches[2]
    assert odds.matches[2].opponents(1) == {6: 1.0}


def test_two_rounds_come_out_the_same_re_seeded_or_not() -> None:
    bracket = [
        match(1, 1, t1=1, t2=4),
        match(1, 2, t1=2, t2=3),
        match(2, 3, t1_from={"w": 1}, t2_from={"w": 2}, p=1),
    ]
    path = title_path(bracket)

    odds = reseeded_odds(path, [1, 2, 3, 4], WEEKS, stronger)

    assert titles(odds, 4) == pytest.approx(titles(title_odds(path, WEEKS, stronger), 4))
    assert odds.final.whole_round
    assert odds.reach_final(1) == pytest.approx(stronger((), 1, 4))


@pytest.mark.parametrize(
    "bracket",
    [
        # A bye written as a match of its own in round 1.
        [
            match(1, 1, t1=1),
            match(1, 2, t1=2, t2=3),
            match(2, 3, t1_from={"w": 1}, t2_from={"w": 2}, p=1),
        ],
        # A final alone.
        [match(1, 1, t1=1, t2=2, p=1)],
    ],
)
def test_a_short_bracket_comes_out_as_drawn(bracket: list[BracketMatch]) -> None:
    path = title_path(bracket)

    odds = reseeded_odds(path, [1, 2, 3], WEEKS, stronger)

    assert titles(odds, 3) == pytest.approx(titles(title_odds(path, WEEKS, stronger), 3))


def test_each_re_seeded_round_is_judged_over_its_own_weeks() -> None:
    asked: set[tuple[int, ...]] = set()

    def record(weeks: tuple[int, ...], first: int, second: int) -> float:
        del first, second
        asked.add(weeks)
        return 0.5

    reseeded_odds(title_path(six_teams()), [1, 2, 3, 4, 5, 6], {1: (14, 15), 2: (16,)}, record)

    assert asked == {(14, 15), (16,), ()}


def test_the_title_path_leaves_out_a_game_for_a_lower_place_without_sources() -> None:
    # A re-seeding bracket fills its later rounds without sources, games for places too.
    bracket = six_teams(
        m1={"w": 6, "l": 3},
        m2={"w": 4, "l": 5},
        m3={"t2": 6, "t2_from": None},
        m4={"t2": 4, "t2_from": None},
        # The game for fifth place between round 1's losers, set with no place given.
        m5={"t1": 3, "t2": 5, "t1_from": None, "t2_from": None, "p": None},
        # The game for third place, laid out with its place and nothing else.
        m7={"t1_from": None, "t2_from": None},
    )

    assert [found.number for found in title_path(bracket)] == [1, 2, 3, 4, 6]


@pytest.mark.parametrize(
    ("bracket", "order"),
    [
        # A team in the bracket that the order leaves out.
        (six_teams(), [1, 2, 3, 4, 5]),
        # A ladder whose third round has one team left to play the top seed.
        (
            [
                match(1, 1, t1=3, t2=4),
                match(2, 2, t1=2, t2_from={"w": 1}),
                match(3, 3, t1=1, t2_from={"w": 2}, p=1),
            ],
            [1, 2, 3, 4],
        ),
        # More matches after the first round than its winners and the teams left can fill.
        (
            [
                match(1, 1, t1=1, t2=2),
                match(2, 2, t1_from={"w": 1}),
                match(2, 3),
                match(3, 4, t1_from={"w": 2}, t2_from={"w": 3}, p=1),
            ],
            [1, 2],
        ),
    ],
)
def test_a_bracket_that_does_not_fit_re_seeding_is_refused(
    bracket: list[BracketMatch], order: list[int]
) -> None:
    with pytest.raises(ValueError, match=r"bracket|seed|round"):
        reseeded_odds(title_path(bracket), order, WEEKS, lower_wins)


# The weeks of every round, those after a bye in the first, and none.
EVERY_WEEK, AFTER_A_BYE = frozenset({15, 16, 17}), frozenset({16, 17})
NO_WEEK: frozenset[int] = frozenset()


def places(bracket: list[BracketMatch], teams: int = 7) -> dict[int, frozenset[int]]:
    """The weeks each team may play for first, second or third place in, where every match not
    yet decided may go either way."""
    odds = title_odds(title_path(bracket), WEEKS, lower_wins)
    third = third_place(bracket)
    return {team: place_weeks(odds, third, WEEKS, team) for team in range(1, teams + 1)}


def test_a_team_may_play_for_a_place_that_counts_in_every_round_it_may_reach() -> None:
    found = places(six_teams())

    # Teams 1 and 2 have a bye in week 15, and team 7 is not in the bracket.
    expected = {
        **dict.fromkeys((1, 2), AFTER_A_BYE),
        **dict.fromkeys((3, 4, 5, 6), EVERY_WEEK),
        7: NO_WEEK,
    }
    assert found == expected


def test_a_loss_before_the_round_that_leads_to_the_final_leaves_no_week() -> None:
    found = places(six_teams(m1={"w": 3, "l": 6}, m2={"w": 4, "l": 5}))

    # Teams 5 and 6 still have the game for fifth place in week 16.
    expected = {
        **dict.fromkeys((1, 2), AFTER_A_BYE),
        **dict.fromkeys((3, 4), EVERY_WEEK),
        **dict.fromkeys((5, 6, 7), NO_WEEK),
    }
    assert found == expected


def test_a_loss_in_the_round_before_the_final_leaves_the_game_for_third_place() -> None:
    won: dict[str, Any] = {"m1": {"w": 3, "l": 6}, "m2": {"w": 4, "l": 5}}
    decided = six_teams(**won, m3={"t2": 3, "w": 1, "l": 3}, m4={"t2": 4, "w": 4, "l": 2})
    set_since = six_teams(
        **won,
        m3={"t2": 3, "w": 1, "l": 3},
        m4={"t2": 4, "w": 4, "l": 2},
        m6={"t1": 1, "t2": 4},
        m7={"t1": 3, "t2": 2},
    )
    without_it = [found for found in decided if found.number != 7]

    unset, named, none = places(decided), places(set_since), places(without_it)

    expected = {
        **dict.fromkeys((1, 2), AFTER_A_BYE),
        **dict.fromkeys((3, 4), EVERY_WEEK),
        **dict.fromkeys((5, 6, 7), NO_WEEK),
    }
    # Whether or not Sleeper has put its two teams in it.
    assert unset == expected
    assert named == expected
    # In a bracket without one, the two that lost are out.
    assert none == expected | {2: NO_WEEK, 3: NO_WEEK}


def test_a_game_for_third_place_that_names_its_teams_is_for_them_alone() -> None:
    # Sleeper has put two other teams in it, so team 3, which lost before the final, is out.
    bracket = six_teams(
        m1={"w": 3, "l": 6},
        m2={"w": 4, "l": 5},
        m3={"t2": 3, "w": 1, "l": 3},
        m4={"t2": 4, "w": 4, "l": 2},
        m7={"t1": 2, "t2": 6},
    )

    found = places(bracket)

    assert (found[2], found[3], found[6]) == ({16, 17}, NO_WEEK, {15, 17})


def test_a_final_that_is_over_leaves_its_weeks_to_the_teams_that_played_it() -> None:
    bracket = [
        match(1, 1, t1=1, t2=2, w=2, l=1),
        match(2, 2, t1=2, t2=3, w=3, l=2, p=1),
    ]
    odds = title_odds(title_path(bracket), {1: (15,), 2: (16, 17)}, lower_wins)

    found = [place_weeks(odds, None, {1: (15,), 2: (16, 17)}, team) for team in (1, 2, 3)]

    assert found == [NO_WEEK, {15, 16, 17}, {16, 17}]


def test_only_a_match_whose_teams_are_set_can_be_lost() -> None:
    def home_loses(weeks: tuple[int, ...], first: int, second: int) -> float:
        return 0.0

    path = title_path(six_teams())
    odds = title_odds(path, WEEKS, home_loses)
    even = title_odds(path, WEEKS, lower_wins)

    lost = [team for team in range(1, 8) if has_lost(odds, team)]
    open_still = [team for team in range(1, 8) if has_lost(even, team)]

    # Teams 1 and 2 lose too, but to a team the bracket does not name yet.
    assert lost == [3, 4]
    assert open_still == []


def unsourced_six(**decided: dict[str, Any]) -> list[BracketMatch]:
    """`six_teams` with its later rounds naming neither their teams' sources nor, but for the
    teams on a bye, their teams, as `decided` does not set them."""
    matches = [
        {"r": 1, "m": 1, "t1": 3, "t2": 6},
        {"r": 1, "m": 2, "t1": 4, "t2": 5},
        {"r": 2, "m": 3, "t1": 1},
        {"r": 2, "m": 4, "t1": 2},
        {"r": 2, "m": 5, "p": 5},
        {"r": 3, "m": 6, "p": 1},
        {"r": 3, "m": 7, "p": 3},
    ]
    return [
        BracketMatch.model_validate(found | decided.get(f"m{found['m']}", {})) for found in matches
    ]


@pytest.mark.parametrize(
    ("decided", "team", "expected"),
    [
        # Team 3 has a game to play, and team 1 a bye.
        ({}, 3, False),
        ({}, 1, False),
        # Team 3 won its game, and team 6 lost it.
        ({"m1": {"w": 3, "l": 6}}, 3, False),
        ({"m1": {"w": 3, "l": 6}}, 6, True),
        # Team 7 is in none of the matches.
        ({}, 7, True),
        # Once the final is decided, every team's place in it is known.
        ({"m6": {"t1": 1, "t2": 4, "w": 1, "l": 4}}, 1, True),
        ({"m6": {"t1": 1, "t2": 4, "w": 1, "l": 4}}, 2, True),
    ],
)
def test_a_team_is_settled_only_once_it_has_lost_is_not_in_or_the_final_is_decided(
    decided: dict[str, dict[str, Any]], team: int, expected: bool
) -> None:
    odds = title_odds(title_path(unsourced_six(**decided)), WEEKS, lower_wins)

    # With the later rounds naming nobody, no team can reach the final.
    assert not odds.alive(team)
    assert settled(odds, team) is expected


def test_a_team_that_can_still_win_the_title_is_not_settled() -> None:
    odds = title_odds(title_path(six_teams()), WEEKS, lower_wins)

    assert [team for team in range(1, 7) if settled(odds, team)] == []


def test_the_game_for_third_place_is_found_by_its_place() -> None:
    bracket = six_teams()

    found = third_place(bracket)
    none = third_place(bracket[:-1])

    assert found is bracket[-1]
    assert none is None
