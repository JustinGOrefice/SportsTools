"""A made-up league that cuts the lowest score each week. Nothing here is real league data."""

from dataclasses import replace
from typing import Any

import pytest

from sportstools.lineup.alerts import guillotine_over, why_over
from sportstools.lineup.guillotine import (
    Cuts,
    cuts,
    earliest_cut,
    in_league,
    in_play,
    is_cut,
    lineup_in_league,
    open_week,
)
from sportstools.lineup.playoffs import last_week
from sportstools.sleeper.lineup import LineupSlot
from sportstools.sleeper.models import League, Roster
from tests.fakes import cut_roster_json, guillotine_json, league_json, roster_json
from tests.lineup.builders import player, team_lineup


def league(
    teams: int = 16,
    start_week: int = 1,
    last_chopped_leg: int | None = None,
    status: str = "in_season",
    **overrides: Any,
) -> League:
    return League.model_validate(
        guillotine_json(teams, start_week, last_chopped_leg, status, **overrides)
    )


def rosters(left: int, teams: int = 16) -> list[Roster]:
    """`teams` teams, of which the first `left` have players and the rest have been cut."""
    found = [roster_json(roster_id=team, players=[f"{team}01"]) for team in range(1, left + 1)]
    found += [cut_roster_json(team) for team in range(left + 1, teams + 1)]
    return [Roster.model_validate(roster) for roster in found]


@pytest.mark.parametrize(
    ("teams", "start_week", "end"),
    [
        # Sixteen teams from week 1 are down to two in week 15, and to the winner after it.
        (16, 1, 15),
        (16, 3, 17),
        (18, 1, 17),
        # Eighteen teams from week 2 would play past week 17.
        (18, 2, 18),
        (4, 1, 3),
    ],
)
def test_before_any_cut_the_last_two_teams_play_in_the_first_week_plus_the_teams_less_two(
    teams: int, start_week: int, end: int
) -> None:
    found = league(teams, start_week)

    assert cuts(found) == Cuts(teams, teams, None, start_week, end)
    assert last_week(found) == min(end, 17)


def test_a_league_that_would_play_past_week_17_ends_in_week_17() -> None:
    """Week 18 counts in no league without playoffs."""
    found = league(18, 2)

    assert cuts(found, rosters(18, 18)) == Cuts(18, 18, frozenset(range(1, 19)), 2, 18)
    assert last_week(found, rosters(18, 18)) == 17


def test_the_teams_left_and_the_week_of_the_last_cut_give_the_next_cut_and_the_last_week() -> None:
    """Three teams are left after week 13's cut: weeks 14 and 15 are played."""
    found = cuts(league(last_chopped_leg=13), rosters(3))

    assert found == Cuts(16, 3, frozenset({1, 2, 3}), 14, 15)


def test_a_league_list_read_before_the_latest_cut_is_read_from_the_rosters() -> None:
    """Sleeper's list of leagues is kept for an hour and its rosters for five minutes, so
    the rosters can show week 13's cut while the league still says week 12's."""
    found = cuts(league(last_chopped_leg=12), rosters(3))

    assert found is not None
    assert (found.next_week, found.end) == (14, 15)


def test_after_a_cut_before_sleeper_s_week_moves_on_the_next_week_is_the_one_counted() -> None:
    """Week 14's cut is made, and two teams are left for week 15."""
    found = league(last_chopped_leg=14)

    assert cuts(found, rosters(2)) == Cuts(16, 2, frozenset({1, 2}), 15, 15)
    assert open_week(found, 14, rosters(2)) == 15
    assert last_week(found, rosters(2)) == 15


def test_a_first_cut_after_the_league_s_first_week_moves_the_last_week_on() -> None:
    """One team cut in week 4 leaves fifteen for week 5, who would play to week 18."""
    found = league(last_chopped_leg=4)

    assert cuts(found, rosters(15)) == Cuts(16, 15, frozenset(range(1, 16)), 5, 18)
    assert last_week(found, rosters(15)) == 17


@pytest.mark.parametrize(
    ("week", "over", "expected"),
    [
        # Weeks 13 and 14 are over with nobody cut, so the first cut is no earlier than 15.
        (15, {13, 14}, 15),
        # Week 14 is still on, so its cut may still come.
        (15, {13}, 14),
        (15, set(), 13),
        # A later week looked at, with the weeks before it still to play, moves nothing.
        (17, {13, 14}, 15),
        (13, {12}, 13),
        # Before the league's first week, the first cut is in it.
        (11, {10}, 13),
    ],
)
def test_the_first_cut_is_no_earlier_than_the_latest_week_whose_week_before_is_over(
    week: int, over: set[int], expected: int
) -> None:
    found = earliest_cut(league(4, 13), week, over.__contains__)

    assert found == expected


def test_a_league_that_cuts_nobody_has_no_earliest_cut() -> None:
    found = earliest_cut(League.model_validate(league_json(status="in_season")), 15, bool)

    assert found is None


def test_with_every_team_in_after_the_league_s_first_week_the_next_cut_is_no_earlier() -> None:
    """Four teams from week 13, none cut by week 15, as in a league whose first cut comes
    after its first week: the four play week 15, so the last two play in week 17, and in week
    16 the season is not over. Without the earliest cut, as the reviews count, the count is
    as it was."""
    found, four = league(4, 13), rosters(4, 4)

    counted = cuts(found, four, earliest=15)
    last, opened = last_week(found, four, earliest=15), open_week(found, 15, four, earliest=15)
    before, over, still = (
        cuts(found, four),
        why_over(found, 16, four),
        why_over(found, 16, four, earliest=16),
    )
    # The earliest week never moves the next cut back.
    back = cuts(found, four, earliest=11)
    ended = guillotine_over(15)

    assert counted == Cuts(4, 4, frozenset(range(1, 5)), 15, 17)
    assert (last, opened) == (17, 15)
    assert before == Cuts(4, 4, frozenset(range(1, 5)), 13, 15)
    assert (over, still) == (ended, None)
    assert back == before


def test_the_earliest_cut_counts_only_while_every_team_is_in_and_no_cut_is_named() -> None:
    """A roster emptied while the league list, read up to an hour before, names no cut yet is
    a cut made, and so is a cut the league list names: the count stands as before. After a
    week with two cuts the count is as it was too."""
    found, named, two = (
        league(4, 13),
        league(4, 13, last_chopped_leg=14),
        league(last_chopped_leg=1),
    )

    stale = (cuts(found, rosters(3, 4), earliest=15), cuts(found, rosters(3, 4)))
    cut = (cuts(named, rosters(4, 4), earliest=16), cuts(named, rosters(4, 4)))
    doubled = cuts(two, rosters(14), earliest=2)

    assert stale[0] == stale[1]
    assert cut[0] == cut[1]
    assert doubled == Cuts(16, 14, frozenset(range(1, 15)), 3, 15)


@pytest.mark.parametrize("missing", [0, None])
def test_no_cut_yet_reads_the_same_as_a_cut_in_week_0(missing: int | None) -> None:
    assert cuts(league(last_chopped_leg=missing)) == cuts(league())
    assert cuts(league(last_chopped_leg=missing), rosters(16)) == cuts(league(), rosters(16))


def test_from_the_settings_alone_each_week_to_the_last_cut_is_taken_to_have_cut_one() -> None:
    assert cuts(league(last_chopped_leg=13)) == Cuts(16, 3, None, 14, 15)
    # A last cut later than one a week allows leaves one team, the winner.
    assert cuts(league(last_chopped_leg=16)) == Cuts(16, 1, None, 17, 16)
    # A last cut before the league's first week cuts nobody.
    assert cuts(league(start_week=3, last_chopped_leg=1)) == Cuts(16, 16, None, 3, 17)


def test_without_its_number_of_teams_the_rosters_count_them() -> None:
    found = league(total_rosters=None)

    assert cuts(found, rosters(3)) == Cuts(16, 3, frozenset({1, 2, 3}), 14, 15)
    assert cuts(found) is None
    # The last week is then the one a league without playoffs takes.
    assert last_week(found) == 17


@pytest.mark.parametrize("status", ["pre_draft", "drafting"])
def test_before_and_during_the_draft_no_team_is_cut(status: str) -> None:
    found = league(status=status)

    assert cuts(found, rosters(0)) == Cuts(16, 16, None, 1, 15)
    assert not in_play(found)


def test_while_no_team_has_players_the_count_comes_from_the_settings() -> None:
    assert cuts(league(last_chopped_leg=13), rosters(0)) == Cuts(16, 3, None, 14, 15)


def test_once_sleeper_lists_the_league_as_complete_its_rosters_are_not_read() -> None:
    """Sleeper was seen to show the cut teams' players again once such a league was over."""
    found = league(last_chopped_leg=15, status="complete")

    assert cuts(found, rosters(16)) == Cuts(16, 1, None, 16, 15)
    assert open_week(found, 15, rosters(16)) == 15


def test_with_one_team_left_its_last_two_played_the_week_before_the_next() -> None:
    found = league(last_chopped_leg=15)

    assert cuts(found, rosters(1)) == Cuts(16, 1, frozenset({1}), 16, 15)
    assert open_week(found, 15, rosters(1)) == 16


def test_a_team_of_only_reserve_or_taxi_players_is_still_in() -> None:
    hurt = Roster.model_validate(cut_roster_json(4) | {"reserve": ["401"]})
    rookie = Roster.model_validate(cut_roster_json(5) | {"taxi": ["501"]})
    # A starting list of empty slots alone is no player.
    empty = Roster.model_validate(cut_roster_json(6) | {"starters": ["0", "0"]})

    assert in_league(hurt)
    assert in_league(rookie)
    assert not in_league(empty)
    found = cuts(league(last_chopped_leg=12), [*rosters(3, 3), hurt, rookie, empty])
    assert found is not None
    assert found.members == frozenset({1, 2, 3, 4, 5})


def test_a_league_that_cuts_nobody_has_no_cuts() -> None:
    found = League.model_validate(league_json(status="in_season"))

    assert cuts(found, rosters(1, 2)) is None
    assert open_week(found, 15, rosters(1, 2)) == 15
    assert not in_play(found)


@pytest.mark.parametrize(
    ("week", "expected"),
    [
        # A week before the league's first counts nothing, and neither does a week cut.
        (1, 3),
        (3, 3),
        (16, 16),
    ],
)
def test_the_week_the_next_lineups_count_in_is_never_before_the_league_s_first(
    week: int, expected: int
) -> None:
    assert open_week(league(start_week=3), week, rosters(16)) == expected


def test_a_team_without_players_is_cut_only_while_the_league_is_in_play() -> None:
    nobody = team_lineup([("QB", None), ("RB", None)])
    listed = team_lineup([("RB", player("Hurt", "RB", 9.0))])
    hurt = listed.starters[0].player
    assert hurt is not None
    injured = replace(listed, starters=(LineupSlot("RB", None),), reserve=(hurt,))

    assert is_cut(league(), nobody)
    assert not lineup_in_league(nobody)
    # A team of only players on its reserve list is still in.
    assert lineup_in_league(injured)
    assert not is_cut(league(), injured)
    # Before the draft every team is without players, and none is cut. Once the league is
    # over Sleeper can show the cut teams' players again.
    for status in ("pre_draft", "drafting", "complete"):
        assert not is_cut(league(status=status), nobody)
    # A team without players in any other league is not cut.
    assert not is_cut(League.model_validate(league_json()), nobody)
