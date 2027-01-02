import math
from dataclasses import replace
from datetime import datetime, timedelta

import pytest

from sportstools.lineup.confidence import chance_to_outscore
from sportstools.projections.models import Schedule
from sportstools.projections.outlook import PlayerOutlook
from sportstools.sleeper.lineup import LineupPlayer, TeamLineup
from sportstools.waivers import targets as targets_module
from sportstools.waivers.returns import Return
from sportstools.waivers.targets import (
    MAX_TARGETS,
    MAX_WATCHED,
    NO_PLAYERS,
    SHOWN_COVER,
    STASH_MARGIN,
    Bid,
    PastClaims,
    Priority,
    Target,
    WaiverAdvice,
    WeekGain,
    WeekOutlooks,
    expected_loss,
    find_targets,
    has_players,
    horizon,
    lineups_without,
    past_for,
    still_in,
    suggested_bid,
    week_cover,
)
from tests.fakes import game
from tests.lineup.builders import AFTER, BEFORE, KICKOFF, player, team_lineup

WEEK = 15


def bye(outlook: PlayerOutlook) -> PlayerOutlook:
    """The player in a week his team does not play, as the projector describes him."""
    return replace(outlook, points=None, spread=None, kickoff=None, games=0, bye=True)


def next_week(outlook: PlayerOutlook, points: float | None = None) -> PlayerOutlook:
    """The same player a week later, projected for the same points unless told otherwise."""
    assert outlook.kickoff is not None
    return replace(
        outlook,
        kickoff=outlook.kickoff + timedelta(weeks=1),
        points=outlook.points if points is None else points,
    )


def weeks(*each: list[PlayerOutlook]) -> list[WeekOutlooks]:
    return [
        WeekOutlooks(WEEK + index, {item.player_id: item for item in outlooks})
        for index, outlooks in enumerate(each)
    ]


def one_receiver_team(
    starter: PlayerOutlook, bench: list[PlayerOutlook] | None = None
) -> TeamLineup:
    return team_lineup([("WR", starter)], bench or [])


def targets(advice: WaiverAdvice) -> list[tuple[str, str | None]]:
    return [
        (target.player.name, target.drop.name if target.drop else None) for target in advice.targets
    ]


def test_the_horizon_runs_to_the_last_week_of_the_fantasy_season() -> None:
    schedule = Schedule([game(week, "KC", "DAL") for week in (15, 16, 17, 18)])

    assert horizon(schedule, 2026, 15) == (15, 16, 17)


def test_the_horizon_runs_to_the_league_s_last_playoff_week() -> None:
    schedule = Schedule([game(week, "KC", "DAL") for week in (14, 15, 16, 17, 18)])

    assert horizon(schedule, 2026, 14, last_week=16) == (14, 15, 16)
    assert horizon(schedule, 2026, 15, last_week=18) == (15, 16, 17, 18)
    assert horizon(schedule, 2026, 17, last_week=16) == (17,)


def test_the_horizon_leaves_out_weeks_without_games() -> None:
    schedule = Schedule([game(week, "KC", "DAL") for week in (15, 17)])

    assert horizon(schedule, 2026, 15) == (15, 17)
    assert horizon(schedule, 2026, 16) == (16, 17)
    assert horizon(schedule, 2025, 15) == (15,)


def test_the_horizon_after_the_fantasy_season_is_the_week_itself() -> None:
    schedule = Schedule([game(18, "KC", "DAL")])

    assert horizon(schedule, 2026, 18) == (18,)


@pytest.mark.parametrize(
    ("gain", "lineup_points", "budget_left", "bid"),
    [
        (4.0, 100.0, 100, 20),  # 4% of the lineup is worth 20% of the budget
        (4.0, 100.0, 63, 13),
        (50.0, 100.0, 100, 50),  # never more than half of what is left
        (0.01, 100.0, 100, 1),  # a target is worth at least a dollar
        (4.0, 0.0, 100, 50),
        (4.0, 100.0, 0, 0),
        # A stash can add nothing this season, and then the bid is the least there is,
        (0.0, 100.0, 100, 1),
        (0.0, 0.0, 100, 1),  # also for a lineup that scores nothing
        (-2.0, 0.0, 100, 1),
        (0.0, 0.0, 0, 0),
    ],
)
def test_a_bid_follows_the_size_of_the_gain(
    gain: float, lineup_points: float, budget_left: int, bid: int
) -> None:
    assert suggested_bid(gain, lineup_points, budget_left) == Bid(bid)


@pytest.mark.parametrize(
    ("gain", "rival", "last_run", "bid"),
    [
        (4.0, 30, False, Bid(20)),  # no other team can bid that much, so the bid stands
        (4.0, 19, False, Bid(20, 19)),  # already a dollar over the most another team has
        (4.0, 6, False, Bid(7, 6)),  # held to a dollar over it
        (4.0, 0, False, Bid(1, 0)),
        (50.0, 40, False, Bid(41, 40)),
        (14.0, None, True, Bid(70, over_half=True)),  # the league's last week lifts the cap
        (50.0, None, True, Bid(100, over_half=True)),
        (4.0, None, True, Bid(20)),  # and a small gain is still a small bid in it
        (50.0, 60, True, Bid(61, 60, over_half=True)),
        (50.0, 40, True, Bid(41, 40)),
        (0.0, None, True, Bid(1)),  # nothing is still worth a dollar alone in it
    ],
)
def test_a_bid_counts_the_richest_rival_and_the_league_s_last_week(
    gain: float, rival: int | None, last_run: bool, bid: Bid
) -> None:
    assert suggested_bid(gain, 100.0, 100, rival=rival, last_run=last_run) == bid


def test_a_spent_budget_bids_nothing_even_in_the_last_week() -> None:
    assert suggested_bid(50.0, 100.0, 0, rival=0, last_run=True) == Bid(0)
    # A budget of a dollar has nothing over half of it to give.
    assert suggested_bid(50.0, 100.0, 1, last_run=True) == Bid(1)


def test_targets_need_at_least_one_week() -> None:
    with pytest.raises(ValueError, match="at least one week"):
        find_targets(team_lineup([]), [], [], BEFORE)
    with pytest.raises(ValueError, match="at least one week that counts"):
        find_targets(team_lineup([]), [], weeks([], []), BEFORE, idle=(15, 16))


def test_a_free_agent_who_beats_a_starter_is_a_target() -> None:
    starter, scrub = player("Starter", "WR", 8.0), player("Scrub", "WR", 1.0)
    wire = player("Wire", "WR", 15.0)

    advice = find_targets(
        one_receiver_team(starter, [scrub]), ["Wire"], weeks([starter, scrub, wire]), BEFORE
    )

    assert targets(advice) == [("Wire", "Scrub")]
    target = advice.targets[0]
    assert target.gain == pytest.approx(7.0)
    # Wire comes in and Starter goes out, each with a spread of 5.
    assert target.chance == pytest.approx(0.839, abs=1e-3)
    assert target.adds is None
    assert target.bid is None
    assert target.reasons == (
        "Week 15: starts at WR for a projected 15.0 points, and Starter leaves your lineup (+7.0).",
        "Dropping Scrub costs your lineup nothing in these weeks.",
    )
    assert (advice.weeks, advice.open_spots, advice.budget_left, advice.pool) == ((15,), 0, None, 1)
    assert advice.watched == ()


def test_the_week_s_gain_records_who_comes_in_and_who_goes_out() -> None:
    starter, scrub = player("Starter", "WR", 8.0), player("Scrub", "WR", 1.0)
    wire = player("Wire", "WR", 15.0)

    advice = find_targets(
        one_receiver_team(starter, [scrub]), ["Wire"], weeks([starter, scrub, wire]), BEFORE
    )

    (week,) = advice.targets[0].weeks
    assert (week.week, week.slot, week.points) == (15, "WR", 15.0)
    assert week.gain == pytest.approx(7.0)
    assert week.leaver == starter
    assert week.variance == pytest.approx(50.0)


def test_an_open_roster_spot_needs_no_drop() -> None:
    starter, wire = player("Starter", "WR", 8.0), player("Wire", "WR", 15.0)

    advice = find_targets(
        one_receiver_team(starter), ["Wire"], weeks([starter, wire]), BEFORE, open_spots=1
    )

    assert targets(advice) == [("Wire", None)]
    assert advice.targets[0].reasons[-1] == (
        "You have an open roster spot, so nobody has to be dropped."
    )
    assert advice.open_spots == 1


def test_a_free_agent_can_fill_an_empty_slot() -> None:
    starter, wire = player("Starter", "WR", 8.0), player("Wire", "WR", 15.0)
    lineup = team_lineup([("WR", starter), ("WR", None)])

    advice = find_targets(lineup, ["Wire"], weeks([starter, wire]), BEFORE, open_spots=1)

    assert advice.targets[0].gain == pytest.approx(15.0)
    assert advice.targets[0].reasons[0] == (
        "Week 15: starts at WR for a projected 15.0 points, in a slot that would be empty (+15.0)."
    )


def test_a_team_with_no_players_gets_no_targets_and_is_told_why() -> None:
    wire = player("Wire", "WR", 15.0)
    nobody = team_lineup([("QB", None), ("WR", None)])

    advice = find_targets(
        nobody,
        ["Wire"],
        weeks([wire], [next_week(wire)]),
        BEFORE,
        open_spots=2,
        trending={"Wire": 9},
    )

    assert advice.targets == ()
    assert advice.watched == ()
    assert advice.weeks == (15, 16)
    assert advice.note == NO_PLAYERS


def test_a_player_on_any_list_makes_a_team_one_with_players() -> None:
    nobody = team_lineup([("WR", None)])
    stash = (LineupPlayer("Stash", "Stash", "WR", "KC"),)

    assert not has_players(nobody)
    assert has_players(team_lineup([("WR", player("Starter", "WR", 8.0))]))
    assert has_players(team_lineup([("WR", None)], [player("Spare", "WR", 5.0)]))
    assert has_players(replace(nobody, reserve=stash))
    assert has_players(replace(nobody, taxi=stash))


def test_a_free_agent_who_would_only_sit_is_not_a_target() -> None:
    starter, scrub = player("Starter", "WR", 8.0), player("Scrub", "WR", 1.0)
    depth = player("Depth", "WR", 6.0)

    advice = find_targets(
        one_receiver_team(starter, [scrub]), ["Depth"], weeks([starter, scrub, depth]), BEFORE
    )

    assert advice.targets == ()
    assert advice.pool == 1


def test_a_free_agent_who_barely_beats_a_starter_is_not_a_target() -> None:
    starter, scrub = player("Starter", "WR", 8.0), player("Scrub", "WR", 1.0)
    # Half a point better: about 53% to add points, which is a coin flip.
    close = player("Close", "WR", 8.5)

    advice = find_targets(
        one_receiver_team(starter, [scrub]), ["Close"], weeks([starter, scrub, close]), BEFORE
    )

    assert advice.targets == ()


def test_the_drop_is_the_player_projected_for_the_fewest_points() -> None:
    starter = player("Starter", "WR", 8.0)
    bench = [player("Depth", "WR", 3.0), player("Able", "WR", 1.0), player("Scrub", "WR", 1.0)]
    wire = player("Wire", "WR", 15.0)

    advice = find_targets(
        one_receiver_team(starter, bench), ["Wire"], weeks([starter, *bench, wire]), BEFORE
    )

    # Able and Scrub are level, so the first by name is dropped.
    assert targets(advice) == [("Wire", "Able")]


def test_the_drop_is_the_player_whose_loss_costs_the_lineup_least() -> None:
    # The starter is on a bye next week, when the backup has to play. The free agent is
    # on a bye that week too, so the backup is worth more to the team than the starter.
    starter, backup = player("Starter", "WR", 12.0), player("Backup", "WR", 5.0)
    wire = player("Wire", "WR", 20.0)

    advice = find_targets(
        one_receiver_team(starter, [backup]),
        ["Wire"],
        weeks([starter, backup, wire], [bye(starter), next_week(backup), bye(wire)]),
        BEFORE,
    )

    assert targets(advice) == [("Wire", "Starter")]
    target = advice.targets[0]
    assert target.gain == pytest.approx(8.0)
    assert [week.gain for week in target.weeks] == [pytest.approx(8.0), 0.0]
    assert target.reasons == (
        "Week 15: starts at WR for a projected 20.0 points, in place of Starter (+8.0).",
        "Dropping Starter costs your lineup nothing in these weeks.",
    )
    assert advice.weeks == (15, 16)


def test_a_drop_that_costs_points_is_counted_in_the_gain() -> None:
    # Two receiver slots. Able is on a bye next week and Wire is too, so whoever is
    # dropped for Wire leaves a hole in one of the weeks.
    able, baker = player("Able", "WR", 12.0), player("Baker", "WR", 10.0)
    cover = player("Cover", "WR", 2.0)
    wire = player("Wire", "WR", 20.0)
    lineup = team_lineup([("WR", able), ("WR", baker)], [cover])

    advice = find_targets(
        lineup,
        ["Wire"],
        weeks(
            [able, baker, cover, wire],
            [bye(able), next_week(baker), next_week(cover, 8.0), bye(wire)],
        ),
        BEFORE,
    )

    # Dropping Cover adds 10 now and loses 8 next week, dropping Baker adds 10 and loses
    # 10, and dropping Able adds 8 and loses nothing.
    assert targets(advice) == [("Wire", "Able")]
    assert advice.targets[0].gain == pytest.approx(8.0)
    assert advice.targets[0].reasons == (
        "Week 15: starts at WR for a projected 20.0 points, in place of Able (+8.0).",
        "Dropping Able costs your lineup 2.0 points over these weeks, which the total "
        "already counts. Nobody costs less.",
    )


def test_a_week_the_lineup_is_worse_off_is_given_as_a_reason() -> None:
    # The only player who can be dropped starts next week, when Wire is on a bye.
    starter, wire = player("Starter", "WR", 12.0), player("Wire", "WR", 30.0)

    advice = find_targets(
        one_receiver_team(starter),
        ["Wire"],
        weeks([starter, wire], [next_week(starter), bye(wire)]),
        BEFORE,
    )

    assert targets(advice) == [("Wire", "Starter")]
    target = advice.targets[0]
    # 30 over 12 this week, then 12 lost in week 16, less the 5.5% chance that Starter
    # would have missed that game anyway.
    assert target.gain == pytest.approx(6.0 + 0.055 * 12.0)
    assert target.cover == pytest.approx(0.055 * 12.0)
    assert [week.slot for week in target.weeks] == ["WR", None]
    assert target.weeks[1].points is None
    assert target.weeks[1].leaver is None
    assert target.reasons[:2] == (
        "Week 15: starts at WR for a projected 30.0 points, in place of Starter (+18.0).",
        "Week 16: your lineup loses 12.0 points without Starter.",
    )


def test_a_move_that_loses_points_over_the_weeks_is_not_a_target() -> None:
    starter, wire = player("Starter", "WR", 12.0), player("Wire", "WR", 20.0)

    advice = find_targets(
        one_receiver_team(starter),
        ["Wire"],
        weeks([starter, wire], [next_week(starter), bye(wire)]),
        BEFORE,
    )

    assert advice.targets == ()


def test_a_free_agent_covers_a_starter_s_bye() -> None:
    starter, scrub = player("Starter", "WR", 12.0), player("Scrub", "WR", 1.0)
    cover = player("Cover", "WR", 10.0)

    advice = find_targets(
        one_receiver_team(starter, [scrub]),
        ["Cover"],
        weeks([starter, scrub, cover], [bye(starter), next_week(scrub), next_week(cover)]),
        BEFORE,
    )

    assert targets(advice) == [("Cover", "Scrub")]
    target = advice.targets[0]
    assert [week.gain for week in target.weeks] == [0.0, pytest.approx(9.0)]
    assert target.reasons[0] == (
        "Week 16: starts at WR for a projected 10.0 points, in place of Scrub (+9.0)."
    )


def test_a_target_on_a_bye_this_week_is_described_by_his_next_projection() -> None:
    starter, scrub = player("Starter", "WR", 8.0), player("Scrub", "WR", 1.0)
    wire = player("Wire", "WR", 15.0)

    advice = find_targets(
        one_receiver_team(starter, [scrub]),
        ["Wire"],
        weeks([starter, scrub, bye(wire)], [next_week(starter), next_week(scrub), wire]),
        BEFORE,
    )

    assert targets(advice) == [("Wire", "Scrub")]
    # The bye week's outlook has no games behind it, which says nothing about his projection.
    assert advice.targets[0].reasons == (
        "Week 16: starts at WR for a projected 15.0 points, and Starter leaves your lineup (+7.0).",
        "Dropping Scrub costs your lineup nothing in these weeks.",
    )
    assert advice.targets[0].player.bye


def test_a_starter_out_this_week_counts_in_the_weeks_after() -> None:
    hurt = player("Hurt", "WR", 12.0, injury_status="Doubtful")
    scrub, cover = player("Scrub", "WR", 1.0), player("Cover", "WR", 10.0)

    advice = find_targets(
        one_receiver_team(hurt, [scrub]),
        ["Cover"],
        weeks([hurt, scrub, cover], [next_week(hurt), next_week(scrub), next_week(cover)]),
        BEFORE,
    )

    # Cover starts this week and sits behind Hurt next week.
    assert targets(advice) == [("Cover", "Scrub")]
    assert [week.gain for week in advice.targets[0].weeks] == [pytest.approx(9.0), 0.0]


def test_a_starter_out_for_longer_does_not_count_in_the_weeks_after() -> None:
    hurt = player("Hurt", "WR", 12.0, injury_status="IR")
    scrub, cover = player("Scrub", "WR", 1.0), player("Cover", "WR", 10.0)

    advice = find_targets(
        one_receiver_team(hurt, [scrub]),
        ["Cover"],
        weeks([hurt, scrub, cover], [next_week(hurt), next_week(scrub), next_week(cover)]),
        BEFORE,
    )

    assert [week.gain for week in advice.targets[0].weeks] == [
        pytest.approx(9.0),
        pytest.approx(9.0),
    ]


def test_a_pickup_is_counted_against_the_bench_player_who_starts_for_one_with_no_team() -> None:
    cut = player("Cut", "WR", None, team=None, kickoff=None)
    backup, wire = player("Backup", "WR", 9.0), player("Wire", "WR", 15.0)
    scrub = player("Scrub", "RB", 1.0)

    advice = find_targets(
        one_receiver_team(cut, [backup, scrub]),
        ["Wire"],
        weeks([cut, backup, scrub, wire]),
        BEFORE,
    )

    # Cut cannot score, so Backup starts now and Wire adds 6 points to what he would.
    assert targets(advice) == [("Wire", "Scrub")]
    (week,) = advice.targets[0].weeks
    assert (week.slot, week.leaver, week.gain) == ("WR", backup, pytest.approx(6.0))


def test_players_the_tool_cannot_judge_are_never_dropped() -> None:
    starter = player("Starter", "WR", 8.0)
    bench = [
        player("Hurt", "WR", 1.0, injury_status="IR"),
        player("Unknown", "WR", None),
        player("Locked", "WR", 2.0, kickoff=BEFORE - timedelta(hours=1)),
    ]
    wire = player("Wire", "WR", 20.0)

    advice = find_targets(
        one_receiver_team(starter, bench), ["Wire"], weeks([starter, *bench, wire]), BEFORE
    )

    assert targets(advice) == [("Wire", "Starter")]


def test_a_player_without_an_outlook_is_never_dropped() -> None:
    starter, wire = player("Starter", "WR", 8.0), player("Wire", "WR", 20.0)
    lineup = one_receiver_team(starter, [player("Missing", "WR", 1.0)])

    advice = find_targets(lineup, ["Wire"], weeks([starter, wire]), BEFORE)

    assert targets(advice) == [("Wire", "Starter")]


def test_there_is_no_target_when_nobody_can_be_dropped() -> None:
    unknown, wire = player("Unknown", "WR", None), player("Wire", "WR", 20.0)
    lineup = team_lineup([("WR", None)], [unknown])

    advice = find_targets(lineup, ["Wire"], weeks([unknown, wire]), BEFORE)

    assert advice.targets == ()


def test_a_free_agent_whose_game_has_started_adds_nothing_this_week() -> None:
    late = KICKOFF + timedelta(days=1)
    starter = player("Starter", "WR", 8.0, kickoff=late)
    scrub = player("Scrub", "WR", 1.0, kickoff=late)
    wire = player("Wire", "WR", 15.0)

    advice = find_targets(
        one_receiver_team(starter, [scrub]),
        ["Wire"],
        weeks([starter, scrub, wire], [next_week(starter), next_week(scrub), next_week(wire)]),
        AFTER,
    )

    assert targets(advice) == [("Wire", "Scrub")]
    target = advice.targets[0]
    assert [week.gain for week in target.weeks] == [0.0, pytest.approx(7.0)]
    assert target.reasons[-1] == (
        "His game this week has started, so he is on waivers until your league's clear day, "
        "often early on the Wednesday after this week's games. This is a claim for then, and "
        "Scrub is dropped then too, so both count from next week on."
    )


TONIGHT = AFTER + timedelta(hours=6)


def played_team(
    free: list[PlayerOutlook], bench: list[PlayerOutlook] | None = None
) -> tuple[TeamLineup, list[WeekOutlooks]]:
    """A full team of one receiver and a bench whose games have all kicked off, with the `free`
    agents, over this week and the next."""
    starter = player("Starter", "WR", 8.0)
    bench = bench if bench is not None else [player("Scrub", "WR", 1.0)]
    everyone = [starter, *bench, *free]
    return one_receiver_team(starter, bench), weeks(everyone, [next_week(p) for p in everyone])


def test_a_pickup_who_has_played_can_drop_a_player_who_has_played_too() -> None:
    """The case of #392: nobody is left to play, and his claim waits for the league's clear
    day, when nobody is locked, so the drop is made then and counts from next week on."""
    lineup, every = played_team([player("Wire", "WR", 15.0)])

    friday = find_targets(lineup, ["Wire"], every, BEFORE)
    sunday = find_targets(lineup, ["Wire"], every, AFTER)

    assert targets(friday) == targets(sunday) == [("Wire", "Scrub")]
    target = sunday.targets[0]
    assert [week.gain for week in target.weeks] == [0.0, pytest.approx(7.0)]
    assert "Dropping Scrub costs your lineup nothing in these weeks." in target.reasons
    assert target.reasons[-1] == (
        "His game this week has started, so he is on waivers until your league's clear day, "
        "often early on the Wednesday after this week's games. This is a claim for then, and "
        "Scrub is dropped then too, so both count from next week on."
    )


def test_a_pickup_yet_to_play_still_drops_nobody_who_has_played() -> None:
    """He can be added now, when those who have played are locked."""
    lineup, every = played_team([player("Wire", "WR", 15.0, kickoff=TONIGHT)])

    assert find_targets(lineup, ["Wire"], every, AFTER).targets == ()


def test_a_pickup_with_an_open_spot_who_has_played_only_adds_nothing_this_week() -> None:
    lineup, every = played_team([player("Wire", "WR", 15.0)])

    target = find_targets(lineup, ["Wire"], every, AFTER, open_spots=1).targets[0]

    assert target.drop is None
    assert target.reasons[-1] == (
        "His game this week has started, so he adds nothing until next week."
    )


def test_the_drop_for_a_claim_on_the_clear_day_plays_for_the_team_this_week() -> None:
    """Dropping Starter, yet to play, would cost his 8 points this week if he went now."""
    starter = player("Starter", "WR", 8.0, kickoff=TONIGHT)
    wire = player("Wire", "WR", 15.0)
    every = weeks([starter, wire], [next_week(starter), next_week(wire)])

    target = find_targets(one_receiver_team(starter), ["Wire"], every, AFTER).targets[0]

    assert (target.player.name, target.drop and target.drop.name) == ("Wire", "Starter")
    assert [week.gain for week in target.weeks] == [0.0, pytest.approx(7.0)]


def test_a_move_below_a_claim_on_the_clear_day_is_counted_with_its_drop_still_there() -> None:
    """Move 1 drops Starter once the week is over. This week he is still locked in the receiver's
    slot, so Able, yet to play, cannot start in it, and next week Wire does: Able is only cover."""
    starter = player("Starter", "WR", 8.0)
    spare = player("Spare", "WR", 1.0, kickoff=TONIGHT)
    wire = player("Wire", "WR", 30.0)
    able = player("Able", "WR", 20.0, kickoff=TONIGHT)
    this_week = [starter, spare, wire, able]
    every = weeks(this_week, [*map(next_week, (starter, wire, able)), next_week(spare, 9.0)])

    found = find_targets(one_receiver_team(starter, [spare]), ["Wire", "Able"], every, AFTER)

    assert targets(found) == [("Wire", "Starter"), ("Able", "Spare")]
    wire_move, able_move = found.targets
    assert [week.gain for week in wire_move.weeks] == [0.0, pytest.approx(21.0)]
    assert [week.gain for week in able_move.weeks] == [0.0, 0.0]


def test_two_claims_on_the_clear_day_never_drop_the_same_player() -> None:
    """Each bid is still worked out from the whole budget, at most half of it."""
    bench = [player("Scrub", "WR", 1.0), player("Spare", "WR", 2.0)]
    lineup, every = played_team([player("Wire", "WR", 15.0), player("Next", "WR", 12.0)], bench)

    found = find_targets(lineup, ["Wire", "Next"], every, AFTER, budget_left=100)

    assert targets(found) == [("Wire", "Scrub"), ("Next", "Spare")]
    bids = [target.bid for target in found.targets]
    assert all(bid is not None and 0 < bid.amount <= 50 for bid in bids)


def test_a_player_ruled_out_whose_game_has_started_is_never_the_drop() -> None:
    """Not even for a claim on the clear day."""
    lineup, every = played_team(
        [player("Wire", "WR", 15.0)], [player("Sore", "WR", 1.0, injury_status="Out")]
    )

    # Sore is projected for the fewest points, so he would go first.
    assert targets(find_targets(lineup, ["Wire"], every, AFTER)) == [("Wire", "Starter")]


def test_free_agents_yet_to_play_do_not_hide_one_who_has_played() -> None:
    """Five receivers yet to play would each add more with nobody dropped, but they can drop only
    Passer, who costs more than they add. Done, who has played, can drop Scrub once the week is
    over."""
    passer = player("Passer", "QB", 18.0, kickoff=TONIGHT)
    starter, scrub = player("Starter", "WR", 8.0), player("Scrub", "WR", 1.0)
    later = [player(f"Later {rank}", "WR", 15.5, kickoff=TONIGHT) for rank in range(MAX_TARGETS)]
    done = player("Done", "WR", 15.0)
    this_week = [passer, starter, scrub, *later, done]
    lineup = team_lineup([("QB", passer), ("WR", starter)], [scrub])

    found = find_targets(
        lineup,
        [*(item.player_id for item in later), "Done"],
        weeks(this_week, [next_week(item) for item in this_week]),
        AFTER,
    )

    assert targets(found) == [("Done", "Scrub")]


def test_a_free_agent_ruled_out_by_injury_is_not_a_target() -> None:
    starter, scrub = player("Starter", "WR", 8.0), player("Scrub", "WR", 1.0)
    sore = player("Sore", "WR", 30.0, injury_status="Out")

    advice = find_targets(
        one_receiver_team(starter, [scrub]),
        ["Sore"],
        weeks([starter, scrub, sore], [next_week(starter), next_week(scrub), next_week(sore)]),
        BEFORE,
    )

    assert advice.targets == ()


def test_free_agents_without_a_projection_or_an_outlook_are_not_targets() -> None:
    starter, scrub = player("Starter", "WR", 8.0), player("Scrub", "WR", 1.0)
    unknown = player("Unknown", "WR", None)

    advice = find_targets(
        one_receiver_team(starter, [scrub]),
        ["Unknown", "Ghost"],
        weeks([starter, scrub, unknown]),
        BEFORE,
    )

    assert advice.targets == ()
    assert advice.pool == 2


def test_a_target_covering_for_an_absent_teammate_says_so() -> None:
    starter, scrub = player("Starter", "WR", 8.0), player("Scrub", "WR", 1.0)
    wire = player("Wire", "WR", 15.0, covering=("Absent",), covering_points=4.0)

    advice = find_targets(
        one_receiver_team(starter, [scrub]), ["Wire"], weeks([starter, scrub, wire]), BEFORE
    )

    assert advice.targets[0].reasons[-1] == (
        "Week 15: 4.0 of Wire's projected points come from chances left by Absent, "
        "not expected to play."
    )


def test_a_questionable_target_says_how_his_projection_was_cut() -> None:
    starter, scrub = player("Starter", "WR", 8.0), player("Scrub", "WR", 1.0)
    wire = player("Wire", "WR", 15.0, injury_status="Questionable", questionable_cut=1.9)

    advice = find_targets(
        one_receiver_team(starter, [scrub]), ["Wire"], weeks([starter, scrub, wire]), BEFORE
    )

    assert advice.targets[0].reasons[-2:] == (
        "About 1 in 3 players listed questionable sit, and those who play score about 11% "
        "below their projection, so Wire's is cut by 1.9 points.",
        "Listed Questionable: check that he is expected to play before you pick him up.",
    )


def test_a_questionable_target_carries_a_warning() -> None:
    starter, scrub = player("Starter", "WR", 8.0), player("Scrub", "WR", 1.0)
    wire = player("Wire", "WR", 15.0, injury_status="Questionable")

    advice = find_targets(
        one_receiver_team(starter, [scrub]), ["Wire"], weeks([starter, scrub, wire]), BEFORE
    )

    assert advice.targets[0].reasons[-1] == (
        "Listed Questionable: check that he is expected to play before you pick him up."
    )


@pytest.mark.parametrize(
    ("games", "reason"),
    [
        (1, "His projection rests on only 1 past game."),
        (3, "His projection rests on only 3 past games."),
    ],
)
def test_a_target_projected_from_few_games_is_called_out(games: int, reason: str) -> None:
    starter, scrub = player("Starter", "WR", 8.0), player("Scrub", "WR", 1.0)
    wire = player("Wire", "WR", 15.0, games=games)

    advice = find_targets(
        one_receiver_team(starter, [scrub]), ["Wire"], weeks([starter, scrub, wire]), BEFORE
    )

    assert advice.targets[0].reasons[-1] == reason


def test_targets_are_moves_that_can_all_be_made_together() -> None:
    passer, starter = player("Passer", "QB", 18.0), player("Starter", "WR", 8.0)
    scrub = player("Scrub", "WR", 1.0)
    free = [player("Good", "WR", 12.0), player("Best", "QB", 30.0), player("Better", "WR", 15.0)]
    lineup = team_lineup([("QB", passer), ("WR", starter)], [scrub])

    advice = find_targets(
        lineup,
        [item.player_id for item in free],
        weeks([passer, starter, scrub, *free]),
        BEFORE,
    )

    # Alone, each would drop Scrub. With Best on the team and Scrub gone, Better drops
    # Starter, and Good would only sit behind Better, so he is left out.
    assert targets(advice) == [("Best", "Scrub"), ("Better", "Starter")]
    first, second = advice.targets
    assert (first.gain, second.gain) == (pytest.approx(12.0), pytest.approx(7.0))
    assert (first.made, second.made) == (0, 1)
    assert second.reasons == (
        "Counted with move 1 made first.",
        "Week 15: starts at WR for a projected 15.0 points, in place of Starter (+7.0).",
        "Dropping Starter costs your lineup nothing in these weeks.",
    )
    assert not any(reason.startswith("Counted with") for reason in first.reasons)


def test_the_first_target_is_the_best_move_for_the_roster_as_it_is() -> None:
    passer, starter = player("Passer", "QB", 18.0), player("Starter", "WR", 8.0)
    scrub = player("Scrub", "WR", 1.0)
    free = [player("Good", "WR", 12.0), player("Best", "QB", 30.0), player("Better", "WR", 15.0)]
    lineup = team_lineup([("QB", passer), ("WR", starter)], [scrub])
    outlooks = weeks([passer, starter, scrub, *free])

    each = [find_targets(lineup, [item.player_id], outlooks, BEFORE) for item in free]
    together = find_targets(lineup, [item.player_id for item in free], outlooks, BEFORE)

    # The first move is the one that adds most when each is judged alone.
    best = max((advice.targets[0] for advice in each), key=lambda target: target.gain)
    assert together.targets[0] == best


def test_a_player_picked_up_by_a_move_above_is_never_its_drop() -> None:
    able = player("Able", "WR", 2.0)
    spare, cover = player("Spare", "WR", 11.0), player("Cover", "WR", 2.0)
    wire = player("Wire", "WR", 12.5)

    advice = find_targets(
        one_receiver_team(able),
        ["Spare", "Cover", "Wire"],
        weeks(
            [able, spare, cover, wire],
            [next_week(able), next_week(spare, 10.0), next_week(cover, 17.0), next_week(wire, 3.0)],
        ),
        BEFORE,
        open_spots=1,
    )

    # Spare takes the open spot and Cover drops Able. Wire would then add 1.5 points this
    # week in place of Spare, but Spare is picked up above, so Wire has nobody to drop.
    # Wire first and then Cover would add about 1.5 points more than Spare and Cover,
    # which is too close to call, so the moves stay as found one at a time.
    assert targets(advice) == [("Spare", None), ("Cover", "Able")]


def test_two_moves_that_add_clearly_more_together_are_listed_first() -> None:
    able = player("Able", "WR", 2.0)
    spare, cover = player("Spare", "WR", 11.0), player("Cover", "WR", 2.0)
    wire = player("Wire", "WR", 17.5)

    every = weeks(
        [able, spare, cover, wire],
        [next_week(able), next_week(spare, 10.0), next_week(cover, 17.0), next_week(wire, 3.0)],
    )

    advice = find_targets(
        one_receiver_team(able), ["Spare", "Cover", "Wire"], every, BEFORE, open_spots=1
    )
    one_at_a_time = find_targets(
        one_receiver_team(able), ["Spare", "Cover"], every, BEFORE, open_spots=1
    )

    # Spare adds most alone, 17 points over the two weeks, and Cover then adds 7 in place of
    # him next week: 24. Wire adds less alone, 16.5, but Cover then adds 14 in his place:
    # 30.5. Each loses a little to the chance its starter misses next week.
    assert targets(one_at_a_time) == [("Spare", None), ("Cover", "Able")]
    assert targets(advice) == [("Wire", None), ("Cover", "Able")]
    first, second = advice.targets
    more = first.total + second.total - sum(target.total for target in one_at_a_time.targets)
    assert more == pytest.approx(6.5, abs=1.0)
    assert first.reasons[0] == (
        f"Listed first with move 2: together they add {more:.1f} points more than adding "
        "Spare and the best move after it."
    )
    assert second.reasons[0] == "Counted with move 1 made first."


def test_three_moves_that_add_clearly_more_together_are_listed_first(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # The owner chose a set of two; a set of three is the same search, one place further.
    monkeypatch.setattr(targets_module, "LEADING_SET", 3)
    # Passer fills the empty quarterback slot, so he is the first move whichever set it is.
    # After him, the receivers are the pair of the test above, which only a set of three finds.
    passer = player("Passer", "QB", 30.0)
    able = player("Able", "WR", 2.0)
    spare, cover = player("Spare", "WR", 11.0), player("Cover", "WR", 2.0)
    wire = player("Wire", "WR", 17.5)
    lineup = team_lineup([("QB", None), ("WR", able)])

    every = weeks(
        [passer, able, spare, cover, wire],
        [
            next_week(passer),
            next_week(able),
            next_week(spare, 10.0),
            next_week(cover, 17.0),
            next_week(wire, 3.0),
        ],
    )

    advice = find_targets(lineup, ["Passer", "Spare", "Cover", "Wire"], every, BEFORE, open_spots=2)
    one_at_a_time = find_targets(lineup, ["Passer", "Spare", "Cover"], every, BEFORE, open_spots=2)

    assert targets(one_at_a_time) == [("Passer", None), ("Spare", None), ("Cover", "Able")]
    assert targets(advice)[:3] == [("Passer", None), ("Wire", None), ("Cover", "Able")]
    first, second, third = advice.targets[:3]
    more = sum(target.total for target in advice.targets[:3]) - sum(
        target.total for target in one_at_a_time.targets
    )
    assert more == pytest.approx(6.5, abs=1.0)
    assert not any(reason.startswith("Listed") for reason in first.reasons)
    assert second.reasons[:2] == (
        f"Listed as move 2 with move 3: together they add {more:.1f} points more than adding "
        "Spare and the best move after it.",
        "Counted with move 1 made first.",
    )
    assert third.reasons[0] == "Counted with moves 1 and 2 made first."


def test_a_move_that_adds_nothing_once_the_ones_above_are_made_is_left_out() -> None:
    starter, scrub = player("Starter", "WR", 8.0), player("Scrub", "WR", 1.0)
    able, baker = player("Able", "WR", 15.0), player("Baker", "WR", 14.0)

    advice = find_targets(
        one_receiver_team(starter, [scrub]),
        ["Able", "Baker"],
        weeks([starter, scrub, able, baker]),
        BEFORE,
    )

    # Alone, Baker would add 6 points, but with Able on the team he would only sit.
    assert targets(advice) == [("Able", "Scrub")]


def test_the_open_roster_spots_go_to_the_first_moves() -> None:
    starters = [("WR", player(f"Starter {rank}", "WR", 5.0 + rank)) for rank in range(3)]
    bench = [player("Scrub", "WR", 1.0)]
    free = [player(f"Wire {rank}", "WR", 20.0 - rank) for rank in range(3)]

    advice = find_targets(
        team_lineup(starters, bench),
        [item.player_id for item in free],
        weeks([*(item for _, item in starters), *bench, *free]),
        BEFORE,
        open_spots=2,
    )

    # Two moves fill the open spots, and the third needs a drop, the one who costs least.
    assert targets(advice) == [("Wire 0", None), ("Wire 1", None), ("Wire 2", "Scrub")]
    assert advice.targets[2].reasons[0] == "Counted with moves 1 and 2 made first."


# What a move says of the spot it borrows from the reserve list.
BACK = (
    "Once he is fit he has to come off reserve, and somebody else has to go then, which is not "
    "counted."
)


def test_an_open_reserve_spot_for_an_injured_player_needs_no_drop() -> None:
    starter, scrub = player("Starter", "WR", 8.0), player("Scrub", "WR", 5.0)
    hurt = player("Hurt", "WR", 9.0, injury_status="IR")
    wire = player("Wire", "WR", 15.0)
    lineup = one_receiver_team(starter, [scrub, hurt])
    every = weeks([starter, scrub, hurt, wire], [next_week(starter), next_week(scrub), bye(wire)])

    dropping = find_targets(lineup, ["Wire"], every, BEFORE, budget_left=63)
    moving = find_targets(
        lineup, ["Wire"], every, BEFORE, reserve_spots=[(lineup.bench[1],)], budget_left=63
    )
    found = [targets(dropping), targets(moving)]

    assert found == [[("Wire", "Scrub")], [("Wire", None)]]
    assert dropping.targets[0].to_reserve == ()
    target = moving.targets[0]
    assert target.to_reserve == (lineup.bench[1],)
    assert target.reasons[1:] == (
        "Hurt is listed IR, so he can go to an open reserve spot, and nobody has to be dropped.",
        BACK,
    )
    assert moving.open_spots == 0
    # Scrub is still there to fill in next week, so the move adds what it adds with a spot open.
    open_already = find_targets(lineup, ["Wire"], every, BEFORE, open_spots=1, budget_left=63)
    assert (target.gain, target.weeks) == (
        open_already.targets[0].gain,
        open_already.targets[0].weeks,
    )
    assert target.gain > dropping.targets[0].gain


def test_moving_an_injured_starter_costs_the_lineup_nothing() -> None:
    """The move adds what it adds to the team with him on reserve and his slot empty."""
    other = player("Other", "RB", 6.0)
    hurt = player("Hurt", "WR", 9.0, injury_status="IR")
    wire = player("Wire", "WR", 15.0)
    every = weeks([other, hurt, wire], [next_week(other), next_week(hurt), next_week(wire)])
    before = team_lineup([("WR", hurt), ("FLEX", other)])
    moved = replace(
        team_lineup([("WR", None), ("FLEX", other)]), reserve=(before.starters[0].player,)
    )
    listed = team_lineup([], [hurt]).bench

    moving = find_targets(before, ["Wire"], every, BEFORE, reserve_spots=[listed]).targets[0]
    on_reserve = find_targets(moved, ["Wire"], every, BEFORE, open_spots=1).targets[0]

    assert moving.to_reserve == listed
    assert (moving.gain, moving.chance, moving.weeks) == (
        on_reserve.gain,
        on_reserve.chance,
        on_reserve.weeks,
    )


def test_open_spots_go_first_then_reserve_spots_and_then_the_drops() -> None:
    starters = [("WR", player(f"Starter {rank}", "WR", 5.0 + rank)) for rank in range(4)]
    hurt = player("Hurt", "WR", 0.5, injury_status="IR")
    bench = [hurt, player("Scrub", "WR", 1.0), player("Spare", "WR", 2.0)]
    free = [player(f"Wire {rank}", "WR", 20.0 - rank) for rank in range(4)]
    lineup = team_lineup(starters, bench)

    advice = find_targets(
        lineup,
        [item.player_id for item in free],
        weeks([*(item for _, item in starters), *bench, *free]),
        BEFORE,
        open_spots=1,
        reserve_spots=[(lineup.bench[0],)],
    )
    found = targets(advice)

    # Hurt stays on the team, so the moves after his drop somebody else.
    assert found == [
        ("Wire 0", None),
        ("Wire 1", None),
        ("Wire 2", "Scrub"),
        ("Wire 3", "Spare"),
    ]
    assert [[item.name for item in target.to_reserve] for target in advice.targets] == [
        [],
        ["Hurt"],
        [],
        [],
    ]
    assert advice.targets[1].reasons[0] == "Counted with move 1 made first."


def test_a_player_who_moves_to_reserve_keeps_his_later_value() -> None:
    """In a dynasty league, where what the drop is worth later comes off the move."""
    starter, scrub = player("Starter", "WR", 8.0), player("Scrub", "WR", 1.0)
    hurt = player("Hurt", "WR", 9.0, injury_status="IR")
    wire = player("Wire", "WR", 15.0)
    lineup = one_receiver_team(starter, [scrub, hurt])

    target = find_targets(
        lineup,
        ["Wire"],
        weeks([starter, scrub, hurt, wire]),
        BEFORE,
        reserve_spots=[(lineup.bench[1],)],
        later={"Hurt": 400.0, "Scrub": 5.0, "Wire": 12.0},
    ).targets[0]

    assert target.drop is None
    assert target.later == 12.0
    assert "After this season: Wire is worth 12.0 points over a replacement player (+12.0)." in (
        target.reasons
    )


def test_a_team_over_its_limit_is_told_everyone_who_has_to_move() -> None:
    starter = player("Starter", "WR", 8.0)
    hurt = [player(name, "WR", 9.0, injury_status="IR") for name in ("Ann", "Bob", "Cal")]
    wire = player("Wire", "WR", 15.0)
    lineup = one_receiver_team(starter, hurt)

    two, three = (
        find_targets(
            lineup,
            ["Wire"],
            weeks([starter, *hurt, wire]),
            BEFORE,
            reserve_spots=[lineup.bench[:count]],
        ).targets[0]
        for count in (2, 3)
    )

    back = BACK.replace("Once he", "Once one of them")
    assert two.to_reserve == lineup.bench[:2]
    assert two.reasons[1:] == (
        (
            "Your team is 1 over its roster limit, so there is room only once Ann and Bob have "
            "gone to open reserve spots. Nobody has to be dropped."
        ),
        back,
    )
    assert three.reasons[1] == (
        "Your team is 2 over its roster limit, so there is room only once Ann, Bob and Cal have "
        "gone to open reserve spots. Nobody has to be dropped."
    )


def soon(who: str = "he", when: str = "") -> str:
    """What a move says of a spot borrowed for a player only some leagues let on reserve."""
    return (
        f"Once {who} no longer qualifies for reserve{when} he has to come off it and somebody "
        "else has to go, or Sleeper locks your roster to adds and claims. That is not counted."
    )


OFTEN = ", often within a week or two,"
WEDNESDAY = ", often early on the Wednesday after this week's games,"


@pytest.mark.parametrize(
    ("status", "after"),
    [
        ("IR", BACK),
        ("PUP", BACK),
        # Not hurt, so nothing is said of when he is fit, and how long it lasts is not known.
        ("Sus", soon()),
        ("DNR", soon()),
        ("NA", soon()),
        ("Out", soon(when=OFTEN)),
        ("Doubtful", soon(when=OFTEN)),
    ],
)
def test_a_move_says_what_comes_after_for_each_status(status: str, after: str) -> None:
    starter, wire = player("Starter", "WR", 8.0), player("Wire", "WR", 15.0)
    listed = player("Listed", "WR", 9.0, injury_status=status)
    lineup = one_receiver_team(starter, [listed])

    target = find_targets(
        lineup, ["Wire"], weeks([starter, listed, wire]), BEFORE, reserve_spots=[lineup.bench]
    ).targets[0]

    assert target.reasons[1:] == (
        (
            f"Listed is listed {status}, so he can go to an open reserve spot, and nobody has to "
            "be dropped."
        ),
        after,
    )


@pytest.mark.parametrize(
    ("statuses", "brief", "when"),
    [
        (("Out",), ("Out",), WEDNESDAY),
        (("Out", "IR"), ("Out",), WEDNESDAY),
        # He keeps the tag through a bye.
        (("Out",), (), OFTEN),
        # Sleeper does not say when this one goes.
        (("Doubtful",), ("Doubtful",), OFTEN),
        (("Out", "Doubtful"), ("Doubtful",), OFTEN),
    ],
)
def test_a_move_by_an_out_tag_that_goes_on_wednesday_says_so(
    statuses: tuple[str, ...], brief: tuple[str, ...], when: str
) -> None:
    starter, wire = player("Starter", "WR", 8.0), player("Wire", "WR", 15.0)
    listed = [player(each, "WR", 9.0, injury_status=each) for each in statuses]
    lineup = one_receiver_team(starter, listed)

    target = find_targets(
        lineup,
        ["Wire"],
        weeks([starter, *listed, wire]),
        BEFORE,
        reserve_spots=[lineup.bench],
        brief=brief,
    ).targets[0]

    who = "he" if len(statuses) == 1 else "one of them"
    assert target.reasons[-1] == soon(who, when)


@pytest.mark.parametrize(
    ("statuses", "after"),
    [
        (("IR", "PUP"), BACK.replace("Once he", "Once one of them")),
        (("IR", "Sus"), soon("one of them")),
        (("IR", "Sus", "Out"), soon("one of them", OFTEN)),
    ],
)
def test_a_team_over_its_limit_is_told_what_comes_after_for_all_who_move(
    statuses: tuple[str, ...], after: str
) -> None:
    starter, wire = player("Starter", "WR", 8.0), player("Wire", "WR", 15.0)
    listed = [player(f"Listed {each}", "WR", 9.0, injury_status=each) for each in statuses]
    lineup = one_receiver_team(starter, listed)

    target = find_targets(
        lineup, ["Wire"], weeks([starter, *listed, wire]), BEFORE, reserve_spots=[lineup.bench]
    ).targets[0]

    assert target.reasons[-1] == after


def test_a_player_listed_out_who_moves_to_reserve_plays_again_next_week_and_is_no_drop() -> None:
    """He stays on the team, so from next week on the pickup adds only what he does with him
    there, as when a roster spot is open. He is ruled out this week, so he is not the drop for
    the move below."""
    starter, scrub = player("Starter", "WR", 8.0), player("Scrub", "WR", 5.0)
    out = player("Hurt", "WR", 14.0, injury_status="Out")
    wire, spare = player("Wire", "WR", 15.0), player("Spare", "WR", 19.0)
    every = weeks(
        [starter, scrub, out, wire, spare],
        [next_week(starter), next_week(scrub), next_week(out), next_week(wire), next_week(spare)],
    )
    lineup = one_receiver_team(starter, [scrub, out])

    moving = find_targets(
        lineup, ["Wire", "Spare"], every, BEFORE, reserve_spots=[(lineup.bench[1],)]
    )
    already = find_targets(lineup, ["Wire", "Spare"], every, BEFORE, open_spots=1)

    first, second = moving.targets[0], already.targets[0]
    this_week, following = first.weeks
    assert (first.player.name, first.drop, first.to_reserve) == ("Spare", None, (lineup.bench[1],))
    assert (this_week.gain, following.gain) == (pytest.approx(11.0), pytest.approx(5.0))
    assert (first.gain, first.weeks) == (second.gain, second.weeks)
    dropped = [target.drop.name for target in moving.targets if target.drop is not None]
    assert "Hurt" not in dropped


MONDAY = AFTER + timedelta(days=1)


def monday_search(
    reserve: list[PlayerOutlook],
    brief: tuple[str, ...],
    played: dict[str, float],
    *,
    together: bool = False,
    **to_play: float,
) -> list[tuple[str, str | None, list[str]]]:
    """The moves on Monday evening for a team of three receivers with two scrubs and `reserve` on
    the bench, each with his drop and who moves to reserve for him. The free agents, with the
    points each is projected for, are those who have `played` and those yet `to_play`. The players
    of `reserve` open a spot each, or one `together`, as on a team over its limit."""
    tonight = MONDAY + timedelta(hours=2)
    starters = [("WR", player(f"Starter {rank}", "WR", 6.0 + rank)) for rank in range(3)]
    bench = [
        player("Scrub", "WR", 1.0, kickoff=tonight),
        player("Spare", "WR", 2.0, kickoff=tonight),
        *reserve,
    ]
    free = [
        *(player(name, "WR", points) for name, points in played.items()),
        *(player(name, "WR", points, kickoff=tonight) for name, points in to_play.items()),
    ]
    this_week = [*(replace(item, kickoff=tonight) for _, item in starters), *bench, *free]
    later = [next_week(item) for item in this_week if item.injury_status is None]
    lineup = team_lineup(starters, bench)
    hurt = lineup.bench[2:]
    found = find_targets(
        lineup,
        [item.player_id for item in free],
        weeks(this_week, later),
        MONDAY,
        reserve_spots=[hurt] if together else [(item,) for item in hurt],
        brief=brief,
    )
    return [
        (
            target.player.name,
            target.drop.name if target.drop else None,
            [item.name for item in target.to_reserve],
        )
        for target in found.targets
    ]


def test_a_spot_that_lasts_this_week_alone_goes_to_a_pickup_yet_to_play() -> None:
    """One who has played can be claimed only once it is gone, so he needs a drop, and the spot
    is left for a move below."""
    out = player("Hurt", "TE", 9.0, injury_status="Out")

    played = {"First": 70.0, "Second": 60.0}

    all_played = monday_search([out], ("Hurt",), played)
    second_to_play = monday_search([out], ("Hurt",), {"First": 70.0}, Later=20.0)
    third_to_play = monday_search([out], ("Hurt",), played, Later=20.0)
    lasting = monday_search([out], (), played)

    assert all_played == [("First", "Scrub", []), ("Second", "Spare", [])]
    assert second_to_play == [("First", "Scrub", []), ("Later", None, ["Hurt"])]
    assert third_to_play == [*all_played, ("Later", None, ["Hurt"])]
    # Kept through a bye, his tag is there when the claim runs.
    assert lasting == [("First", None, ["Hurt"]), ("Second", "Scrub", [])]


def test_a_pickup_who_has_played_takes_a_spot_that_lasts_before_one_that_does_not() -> None:
    """The spot of a player on injured reserve is there after the week too."""
    kept = player("Kept", "TE", None, injury_status="IR")
    out = player("Hurt", "TE", 9.0, injury_status="Out")

    found = monday_search([kept, out], ("Hurt",), {"First": 70.0, "Second": 60.0})

    assert found == [("First", None, ["Kept"]), ("Second", "Scrub", [])]


def test_a_spot_that_takes_several_is_gone_with_the_first_of_their_tags() -> None:
    """On a team over its limit, both have to move to make one spot, and Hurt's tag is for this
    week alone."""
    kept = player("Kept", "TE", None, injury_status="IR")
    out = player("Hurt", "TE", 9.0, injury_status="Out")

    found = monday_search([kept, out], ("Hurt",), {"First": 70.0}, together=True, Later=20.0)

    assert found == [("First", "Scrub", []), ("Later", None, ["Kept", "Hurt"])]


def test_better_free_agents_who_have_played_do_not_hide_one_who_needs_no_drop() -> None:
    """Five receivers who have played would each add as much with nobody dropped. Idle, who has a
    bye, can be added now, so he alone can use the spot, and the drop costs more than he is
    behind: each player on the roster is worth a lot after this season, in a dynasty league."""
    tonight = MONDAY + timedelta(hours=2)
    starter = player("Starter", "WR", 8.0, kickoff=tonight)
    spare = player("Spare", "QB", 18.0, kickoff=tonight)
    out = player("Hurt", "TE", 9.0, injury_status="Out")
    played = [player(f"Played {rank}", "WR", 15.5) for rank in range(MAX_TARGETS)]
    idle = player("Idle", "WR", 15.0)
    lineup = team_lineup([("WR", starter), ("QB", spare)], [out])
    every = weeks(
        [starter, spare, out, *played, bye(idle)],
        [next_week(item) for item in (starter, spare, *played, idle)],
    )

    found = find_targets(
        lineup,
        [*(item.player_id for item in played), "Idle"],
        every,
        MONDAY,
        reserve_spots=[lineup.bench],
        brief=("Hurt",),
        later={"Starter": 100.0, "Spare": 100.0},
    ).targets[0]

    assert (found.player.name, found.drop) == ("Idle", None)
    assert found.to_reserve == lineup.bench


def test_two_moves_listed_together_take_the_reserve_spot_first() -> None:
    """The pair of `test_two_moves_that_add_clearly_more_together_are_listed_first`, with a
    reserve spot in place of the open one."""
    able = player("Able", "WR", 2.0)
    spare, cover = player("Spare", "WR", 11.0), player("Cover", "WR", 2.0)
    wire, hurt = player("Wire", "WR", 17.5), player("Hurt", "WR", 9.0, injury_status="PUP")
    every = weeks(
        [able, spare, cover, wire, hurt],
        [next_week(able), next_week(spare, 10.0), next_week(cover, 17.0), next_week(wire, 3.0)],
    )
    lineup = one_receiver_team(able, [hurt])

    advice = find_targets(
        lineup, ["Spare", "Cover", "Wire"], every, BEFORE, reserve_spots=[lineup.bench]
    )
    found = targets(advice)

    assert found == [("Wire", None), ("Cover", "Able")]
    first, second = advice.targets
    assert first.to_reserve == lineup.bench
    assert "Listed first with move 2:" in first.reasons[0]
    listed = "Hurt is listed PUP, so he can go to an open reserve spot"
    assert f"{listed}, and nobody has to be dropped." in first.reasons
    assert second.to_reserve == ()


def test_a_move_fills_the_room_a_drop_above_leaves() -> None:
    # Two receiver slots. Spare covers Able's bye next week, and is still the cheapest drop
    # for Wire, who has a bye then too. With Spare gone, Cover fills that slot.
    able, baker = player("Able", "WR", 12.0), player("Baker", "WR", 9.0)
    spare = player("Spare", "WR", 2.0)
    wire, cover = player("Wire", "WR", 25.0), player("Cover", "WR", 13.0)

    advice = find_targets(
        team_lineup([("WR", able), ("WR", baker)], [spare]),
        ["Wire", "Cover"],
        weeks(
            [able, baker, spare, wire, cover],
            [bye(able), next_week(baker), next_week(spare), bye(wire), next_week(cover, 6.0)],
        ),
        BEFORE,
    )

    assert targets(advice) == [("Wire", "Spare"), ("Cover", "Able")]
    assert advice.targets[1].reasons[1:3] == (
        "Week 15: starts at WR for a projected 13.0 points, in place of Able (+1.0).",
        "Week 16: starts at WR for a projected 6.0 points, in a slot that would be empty (+6.0).",
    )


def test_trending_adds_settle_a_tie_and_are_given_as_a_reason() -> None:
    starters = [("WR", player("Starter", "WR", 8.0)), ("WR", player("Other", "WR", 8.0))]
    bench = [player("Scrub", "WR", 1.0), player("Spare", "WR", 1.5)]
    able, baker = player("Able", "WR", 15.0), player("Baker", "WR", 15.0)
    lineup = team_lineup(starters, bench)
    outlooks = weeks([*(item for _, item in starters), *bench, able, baker])

    plain = find_targets(lineup, ["Baker", "Able"], outlooks, BEFORE)
    trending = find_targets(lineup, ["Baker", "Able"], outlooks, BEFORE, trending={"Baker": 2600})

    assert targets(plain) == [("Able", "Scrub"), ("Baker", "Spare")]
    assert targets(trending) == [("Baker", "Scrub"), ("Able", "Spare")]
    assert [target.adds for target in trending.targets] == [2600, None]
    assert trending.targets[0].reasons[-1] == (
        "Trending on Sleeper: added 2,600 times in the last 24 hours."
    )
    # Trending adds never move a player past one who adds more points.
    assert trending.targets[0].gain == trending.targets[1].gain


def test_only_the_best_few_targets_are_listed() -> None:
    starters = [("WR", player(f"Starter {rank}", "WR", 1.0 + rank / 10)) for rank in range(7)]
    receivers = [player(f"Receiver {rank}", "WR", 20.0 - rank) for rank in range(7)]

    advice = find_targets(
        team_lineup(starters),
        [item.player_id for item in receivers],
        weeks([*(item for _, item in starters), *receivers]),
        BEFORE,
    )

    # Each replaces the weakest starter left, so each drops a different one.
    assert len(advice.targets) == MAX_TARGETS
    assert targets(advice) == [(f"Receiver {rank}", f"Starter {rank}") for rank in range(5)]
    assert advice.pool == 7
    # From three moves above on, they are named as a range.
    assert [target.reasons[0] for target in advice.targets[1:]] == [
        "Counted with move 1 made first.",
        "Counted with moves 1 and 2 made first.",
        "Counted with moves 1 to 3 made first.",
        "Counted with moves 1 to 4 made first.",
    ]


def test_a_caller_can_ask_for_fewer_targets() -> None:
    starters = [("WR", player(f"Starter {rank}", "WR", 1.0 + rank / 10)) for rank in range(3)]
    receivers = [player(f"Receiver {rank}", "WR", 20.0 - rank) for rank in range(3)]
    lineup = team_lineup(starters)
    outlooks = weeks([*(item for _, item in starters), *receivers])
    pool = [item.player_id for item in receivers]

    one = find_targets(lineup, pool, outlooks, BEFORE, most=1)
    many = find_targets(lineup, pool, outlooks, BEFORE, most=MAX_TARGETS + 3)

    assert one.targets == find_targets(lineup, pool, outlooks, BEFORE).targets[:1]
    assert len(many.targets) == 3


def test_a_bid_is_suggested_where_the_league_has_a_budget() -> None:
    passer, starter = player("Passer", "QB", 27.0), player("Starter", "WR", 8.0)
    scrub, wire = player("Scrub", "WR", 1.0), player("Wire", "WR", 15.0)
    lineup = team_lineup([("QB", passer), ("WR", starter)], [scrub])
    outlooks = weeks([passer, starter, scrub, wire])

    advice = find_targets(lineup, ["Wire"], outlooks, BEFORE, budget_left=63)
    spent = find_targets(lineup, ["Wire"], outlooks, BEFORE, budget_left=0)

    # Seven points on a lineup worth 35 is a fifth of it, which the cap holds to half of
    # the budget left.
    assert advice.targets[0].bid == suggested_bid(7.0, 35.0, 63) == Bid(32)
    assert advice.budget_left == 63
    assert spent.targets[0].bid == Bid(0)


def test_a_bid_counts_the_rival_budget_and_the_league_s_last_week() -> None:
    passer, starter = player("Passer", "QB", 27.0), player("Starter", "WR", 8.0)
    scrub, wire = player("Scrub", "WR", 1.0), player("Wire", "WR", 15.0)
    lineup = team_lineup([("QB", passer), ("WR", starter)], [scrub])
    outlooks = weeks([passer, starter, scrub, wire])

    def bid(rival: int | None = None, *, last_run: bool = False) -> Bid | None:
        advice = find_targets(
            lineup,
            ["Wire"],
            outlooks,
            BEFORE,
            budget_left=63,
            rival_budget=rival,
            last_run=last_run,
        )
        return advice.targets[0].bid

    assert bid(6) == Bid(7, 6)
    assert bid(40) == Bid(32)
    # In the league's last week a fifth of the lineup is worth the whole budget left.
    assert bid(last_run=True) == Bid(63, over_half=True)
    assert bid(40, last_run=True) == Bid(41, 40, over_half=True)


def test_each_bid_comes_from_the_whole_budget_left() -> None:
    passer = player("Passer", "QB", 27.0)
    starters = [("QB", passer), ("WR", player("Starter", "WR", 8.0))]
    starters.append(("WR", player("Other", "WR", 8.0)))
    bench = [player("Scrub", "WR", 1.0), player("Spare", "WR", 1.5)]
    lineup = team_lineup(starters, bench)

    def bids(
        cover: float,
        budget_left: int = 63,
        rival: int | None = None,
        *,
        last_run: bool = False,
    ) -> list[Bid | None]:
        free = [player("Wire", "WR", 15.0), player("Cover", "WR", cover)]
        advice = find_targets(
            lineup,
            ["Wire", "Cover"],
            weeks([*(item for _, item in starters), *bench, *free]),
            BEFORE,
            budget_left=budget_left,
            rival_budget=rival,
            last_run=last_run,
        )
        assert targets(advice) == [("Wire", "Scrub"), ("Cover", "Spare")]
        assert advice.targets[1].made == 1
        return [target.bid for target in advice.targets]

    # The second move's points are counted with the first made, on a lineup worth 50, but
    # its bid is from the whole $63, as if the first bid were not placed: a gain of 2 is a
    # fifth of $63, not of the $31 the first bid leaves.
    assert bids(10.0) == [Bid(32), Bid(13)]
    assert suggested_bid(7.0, 43.0, 63) == Bid(32)
    assert suggested_bid(2.0, 50.0, 63) == Bid(13)
    # Not every claim wins, so the bids together can come to more than the budget: each is
    # held to half of the whole $63, not of what the bid above leaves.
    assert bids(14.0) == [Bid(32), Bid(32)]
    # In the league's last week neither is held to half, and together they pass it further.
    assert bids(14.0, last_run=True) == [Bid(51, over_half=True), Bid(38, over_half=True)]
    # Each is held to a dollar over the richest rival, who could bid on either.
    assert bids(14.0, rival=10) == [Bid(11, 10), Bid(11, 10)]
    # A spent budget bids nothing on every move, even in the last week.
    assert bids(14.0, 0) == [Bid(0), Bid(0)]
    assert bids(14.0, 0, last_run=True) == [Bid(0), Bid(0)]


def test_trending_free_agents_who_are_not_targets_are_listed_with_the_reason() -> None:
    starter, scrub = player("Starter", "WR", 8.0), player("Scrub", "WR", 1.0)
    wire = player("Wire", "WR", 15.0)
    sore = player("Sore", "WR", 30.0, injury_status="Out")
    unknown, depth = player("Unknown", "RB", None), player("Depth", "WR", 6.0)
    trending = {
        "Wire": 5000,  # a target
        "Scrub": 4000,  # on the team
        "Ghost": 3000,  # no outlook
        "Elsewhere": 2500,  # on another team in the league
        "Sore": 900,
        "Depth": 2000,
        "Unknown": 700,
    }

    advice = find_targets(
        one_receiver_team(starter, [scrub]),
        ["Wire", "Sore", "Unknown", "Depth", "Ghost"],
        weeks([starter, scrub, wire, sore, unknown, depth, player("Elsewhere", "WR", 9.0)]),
        BEFORE,
        trending=trending,
    )

    assert targets(advice) == [("Wire", "Scrub")]
    assert [(item.player.name, item.adds, item.why) for item in advice.watched] == [
        ("Depth", 2000, "The projections do not rate him among the best pickups for your team."),
        ("Sore", 900, "He is listed Out."),
        ("Unknown", 700, "He has no projection."),
    ]


def test_only_the_most_added_free_agents_are_listed() -> None:
    starter = player("Starter", "WR", 8.0)
    free = [player(f"Depth {rank}", "WR", 1.0) for rank in range(7)]
    trending = {item.player_id: 100 * (rank + 1) for rank, item in enumerate(free)}

    advice = find_targets(
        one_receiver_team(starter),
        [item.player_id for item in free],
        weeks([starter, *free]),
        BEFORE,
        trending=trending,
    )

    assert len(advice.watched) == MAX_WATCHED
    assert [item.player.name for item in advice.watched] == [
        f"Depth {rank}" for rank in (6, 5, 4, 3, 2)
    ]


def test_a_time_without_a_zone_is_refused() -> None:
    starter, wire = player("Starter", "WR", 8.0), player("Wire", "WR", 15.0)

    with pytest.raises(TypeError):
        find_targets(
            one_receiver_team(starter),
            ["Wire"],
            weeks([starter, wire]),
            datetime(2026, 12, 18),  # noqa: DTZ001 - the naive time is the point
        )


def test_in_a_dynasty_league_the_drop_keeps_the_players_worth_more_later() -> None:
    starter = player("Starter", "WR", 8.0)
    bench = [player("Prospect", "WR", 1.0), player("Veteran", "WR", 2.0)]
    wire = player("Wire", "WR", 15.0)
    later = {"Prospect": 40.0, "Veteran": 0.0, "Wire": 5.0}

    advice = find_targets(
        one_receiver_team(starter, bench),
        ["Wire"],
        weeks([starter, *bench, wire]),
        BEFORE,
        later=later,
    )

    # Prospect is projected for fewer points, but is worth more after this season.
    assert targets(advice) == [("Wire", "Veteran")]
    target = advice.targets[0]
    assert (target.gain, target.later) == (pytest.approx(7.0), pytest.approx(5.0))
    assert target.total == pytest.approx(12.0)
    assert target.reasons[-1] == (
        "After this season: Wire is worth 5.0 points over a replacement player, and "
        "Veteran 0.0 (+5.0)."
    )
    assert advice.counts_later


def test_in_a_dynasty_league_a_move_that_costs_more_later_is_not_a_target() -> None:
    starter, prospect = player("Starter", "WR", 8.0), player("Prospect", "WR", 1.0)
    wire = player("Wire", "WR", 15.0)

    advice = find_targets(
        one_receiver_team(starter, [prospect]),
        ["Wire"],
        weeks([starter, prospect, wire]),
        BEFORE,
        later={"Prospect": 30.0, "Starter": 30.0},
    )

    # Seven points this season are not worth thirty after it, whoever is dropped.
    assert advice.targets == ()


def test_in_a_dynasty_league_targets_are_ranked_by_both_seasons() -> None:
    starter = player("Starter", "WR", 8.0)
    free = [player("Now", "WR", 15.0), player("Young", "WR", 12.0)]

    advice = find_targets(
        one_receiver_team(starter),
        [item.player_id for item in free],
        weeks([starter, *free]),
        BEFORE,
        open_spots=1,
        later={"Young": 50.0},
    )

    # Young takes the open spot, so Now needs a drop, and with Young on the team he adds 3.
    assert targets(advice) == [("Young", None), ("Now", "Starter")]
    assert advice.targets[1].gain == pytest.approx(3.0)
    assert advice.targets[0].reasons[-1] == (
        "After this season: Young is worth 50.0 points over a replacement player (+50.0)."
    )


def test_outside_a_dynasty_league_no_later_seasons_are_counted() -> None:
    starter, scrub = player("Starter", "WR", 8.0), player("Scrub", "WR", 1.0)
    wire = player("Wire", "WR", 15.0)

    advice = find_targets(
        one_receiver_team(starter, [scrub]), ["Wire"], weeks([starter, scrub, wire]), BEFORE
    )

    assert advice.targets[0].later == 0
    assert not advice.counts_later
    assert not any(reason.startswith("After this season") for reason in advice.targets[0].reasons)


def test_in_a_dynasty_league_a_stash_that_clearly_helps_later_is_a_target() -> None:
    starter, scrub = player("Starter", "WR", 8.0), player("Scrub", "WR", 1.0)
    young = player("Young", "WR", 3.0)

    advice = find_targets(
        one_receiver_team(starter, [scrub]),
        ["Young"],
        weeks([starter, scrub, young]),
        BEFORE,
        later={"Young": 80.0, "Scrub": 2.0},
    )

    # He would only sit this season, and is worth 78 more than the drop after it.
    assert targets(advice) == [("Young", "Scrub")]
    target = advice.targets[0]
    assert target.stash
    assert (target.gain, target.later) == (0, pytest.approx(78.0))
    assert target.reasons[-1] == (
        "A stash for later seasons: he does not clearly add points this season, but the move "
        f"adds +78.0 this season and after it together, at least the {STASH_MARGIN:.0f} a "
        "stash needs."
    )


@pytest.mark.parametrize(
    "later",
    [
        # Worth too little after this season to be worth a roster spot now.
        {"Young": STASH_MARGIN - 1},
        # Worth more than the margin, but not that much more than whoever is dropped.
        {"Young": STASH_MARGIN + 10, "Scrub": 11.0, "Starter": 30.0},
    ],
)
def test_in_a_dynasty_league_a_stash_short_of_the_margin_is_not_a_target(
    later: dict[str, float],
) -> None:
    starter, scrub = player("Starter", "WR", 8.0), player("Scrub", "WR", 1.0)
    young = player("Young", "WR", 3.0)

    advice = find_targets(
        one_receiver_team(starter, [scrub]),
        ["Young"],
        weeks([starter, scrub, young]),
        BEFORE,
        later=later,
    )

    assert advice.targets == ()


def test_a_free_agent_ruled_out_by_injury_can_be_a_stash() -> None:
    starter, scrub = player("Starter", "WR", 8.0), player("Scrub", "WR", 1.0)
    young = replace(player("Young", "WR", 3.0), injury_status="IR")

    advice = find_targets(
        one_receiver_team(starter, [scrub]),
        ["Young"],
        weeks([starter, scrub, young]),
        BEFORE,
        later={"Young": 100.0},
    )

    assert targets(advice) == [("Young", "Scrub")]
    target = advice.targets[0]
    assert target.stash
    assert target.gain == 0.0
    assert target.player.injury_status == "IR"
    assert (
        "Listed IR, so he adds nothing this season until he is back, and when that will be "
        "is not known."
    ) in target.reasons


def test_a_free_agent_out_this_week_can_be_a_stash() -> None:
    starter, scrub = player("Starter", "WR", 8.0), player("Scrub", "WR", 1.0)
    young = replace(player("Young", "WR", 3.0), injury_status="Out")

    advice = find_targets(
        one_receiver_team(starter, [scrub]),
        ["Young"],
        weeks([starter, scrub, young]),
        BEFORE,
        later={"Young": 100.0},
    )

    assert targets(advice) == [("Young", "Scrub")]
    assert "Listed Out, so he adds nothing this week." in advice.targets[0].reasons


def test_a_free_agent_ruled_out_by_injury_is_not_a_target_this_season() -> None:
    starter, scrub = player("Starter", "WR", 8.0), player("Scrub", "WR", 1.0)
    hurt = replace(player("Hurt", "WR", 40.0), injury_status="IR")
    each = [starter, scrub, hurt]

    advice = find_targets(
        one_receiver_team(starter, [scrub]), ["Hurt"], weeks(each, each, each), BEFORE
    )

    assert advice.targets == ()


def test_a_free_agent_on_injured_reserve_counts_the_chance_that_he_is_back() -> None:
    starter, scrub = player("Starter", "WR", 8.0), player("Scrub", "WR", 1.0)
    hurt = replace(player("Hurt", "WR", 40.0), injury_status="IR")
    each = [starter, scrub, hurt]
    # Back by week 16 one time in four, and by week 17 one time in two.
    back = Return(placed=11, earliest=16, chances={16: 0.25, 17: 0.5})

    advice = find_targets(
        one_receiver_team(starter, [scrub]),
        ["Hurt"],
        weeks(each, each, each),
        BEFORE,
        returns={"Hurt": back, "Nobody": back},
    )

    assert targets(advice) == [("Hurt", "Scrub")]
    target = advice.targets[0]
    # Nothing in week 15; then 10 and 20 points, each over the starter's 8.
    assert [week.gain for week in target.weeks] == pytest.approx([0.0, 2.0, 12.0])
    # When the one who starts misses a game, the other fills in: Scrub for Starter before
    # the move, losing 7, and Starter for Hurt after it, losing 2 in week 16 and 12 in 17.
    # When both miss, the lineup loses what the one who fills in would have scored too:
    # Scrub's 1 before the move, and Starter's 8 after it.
    week_16 = 0.055 * 5.0 + 0.055**2 * (1.0 - 8.0)
    week_17 = 0.087 * -5.0 + 0.087**2 * (1.0 - 8.0)
    assert [week.cover for week in target.weeks] == pytest.approx([0.0, week_16, week_17])
    assert target.gain == pytest.approx(14.0 + week_16 + week_17)
    # He is shown as he is listed now.
    assert target.player.injury_status == "IR"
    assert target.player.points == 40.0
    assert (
        "On injured reserve since week 11, so week 16 is the earliest he can play. Each week "
        "counts his projection times the chance that he is back by then, from how often "
        "players on injured reserve have come back: 50% by week 17."
    ) in target.reasons


def test_the_chance_by_the_last_week_shown_skips_a_bye_in_that_week() -> None:
    starter, scrub = player("Starter", "WR", 8.0), player("Scrub", "WR", 1.0)
    hurt = replace(player("Hurt", "WR", 40.0), injury_status="IR")
    each = [starter, scrub, hurt]
    # His team has a bye in week 17, so it has no chance of its own, and the season goes
    # on after it.
    back = Return(placed=11, earliest=16, chances={16: 0.25, 18: 0.5})

    advice = find_targets(
        one_receiver_team(starter, [scrub]),
        ["Hurt"],
        weeks(each, each, each),
        BEFORE,
        returns={"Hurt": back},
    )

    target = advice.targets[0]
    assert "players on injured reserve have come back: 25% by week 17." in target.reasons[-1]


def test_a_free_agent_on_injured_reserve_with_no_chance_left_is_left_out() -> None:
    starter, scrub = player("Starter", "WR", 8.0), player("Scrub", "WR", 1.0)
    hurt = replace(player("Hurt", "WR", 40.0), injury_status="IR")
    each = [starter, scrub, hurt]

    advice = find_targets(
        one_receiver_team(starter, [scrub]),
        ["Hurt"],
        weeks(each, each),
        BEFORE,
        returns={"Hurt": Return(placed=11, earliest=17, chances={17: 0.5})},
    )

    assert advice.targets == ()


def test_in_a_dynasty_league_a_drop_that_leaves_no_clear_gain_is_passed_over() -> None:
    starters = [("WR", player("Ace", "WR", 14.5)), ("WR", player("Second", "WR", 10.0))]
    bench = player("Bench", "WR", 1.0)
    wire = player("Wire", "WR", 15.0)
    later = {"Ace": 0.0, "Second": 20.0, "Bench": 10.0, "Wire": 12.0}

    advice = find_targets(
        team_lineup(starters, [bench]),
        ["Wire"],
        weeks([*(item for _, item in starters), bench, wire]),
        BEFORE,
        later=later,
    )

    # Dropping Ace costs least, but leaves half a point this season: too close to call,
    # and short of a stash. Dropping Second costs more later than the move adds.
    assert targets(advice) == [("Wire", "Bench")]
    target = advice.targets[0]
    assert (target.gain, target.later) == (pytest.approx(5.0), pytest.approx(2.0))
    assert not target.stash
    assert (
        "Dropping a player who costs less after this season would leave the move without a "
        "clear gain in it."
    ) in target.reasons


def test_in_a_dynasty_league_a_free_agent_worth_more_later_is_not_crowded_out() -> None:
    starter = player("Starter", "WR", 8.0)
    now = [player(f"Now {rank}", "WR", 15.0) for rank in range(MAX_TARGETS)]
    young = player("Young", "WR", 14.0)
    later = {item.player_id: 0.0 for item in now} | {"Young": 10.0}

    advice = find_targets(
        one_receiver_team(starter),
        [*(item.player_id for item in now), "Young"],
        weeks([starter, *now, young]),
        BEFORE,
        open_spots=1,
        later=later,
    )

    # Five free agents are projected for more each week, but none is worth as much later.
    assert advice.targets[0].player.name == "Young"
    assert advice.targets[0].total == pytest.approx(16.0)


def test_in_a_dynasty_league_a_player_with_no_later_value_is_said_to_count_as_none() -> None:
    starter, scrub = player("Starter", "WR", 8.0), player("Scrub", "WR", 1.0)
    wire = player("Wire", "WR", 15.0)

    advice = find_targets(
        one_receiver_team(starter, [scrub]),
        ["Wire"],
        weeks([starter, scrub, wire]),
        BEFORE,
        later={"Starter": 0.0},
    )

    assert advice.targets[0].reasons[-1] == (
        "After this season: Wire has no value counted (Sleeper gives no birth date or age for "
        "him, or no age curve covers his position), so he counts as 0, and Scrub has no value "
        "counted (Sleeper gives no birth date or age for him, or no age curve covers his "
        "position), so he counts as 0 (+0.0)."
    )


def one_back_team(starter: PlayerOutlook, bench: list[PlayerOutlook] | None = None) -> TeamLineup:
    return team_lineup([("RB", starter)], bench or [])


def test_a_pickup_who_would_only_sit_is_worth_his_cover_for_a_starter_who_misses() -> None:
    starter, spare = player("Starter", "RB", 10.0), player("Spare", "RB", 6.0)
    each = [starter, spare]

    advice = find_targets(
        one_back_team(starter), ["Spare"], weeks(each, each, each), BEFORE, open_spots=1
    )

    assert targets(advice) == [("Spare", None)]
    target = advice.targets[0]
    # He never starts, but in a week Starter misses he scores 6 in place of nothing: a
    # 5.5% chance a week ahead and 8.7% two weeks ahead, unless he misses the game too.
    # This week has no chance, since its injury report says who is ruled out.
    assert [week.gain for week in target.weeks] == [0.0, 0.0, 0.0]
    covers = [0.0, 0.055 * 0.945 * 6.0, 0.087 * 0.913 * 6.0]
    assert [week.cover for week in target.weeks] == pytest.approx(covers)
    assert target.gain == pytest.approx(sum(covers))
    assert target.cover == pytest.approx(target.gain)
    # He adds points only if Starter misses a game and he then scores more than nobody,
    # which his spread of 5 around 6 points gives as the chance he outscores zero.
    beats = chance_to_outscore(6.0, 5.0, 0.0, 0.0)
    assert target.chance == pytest.approx(1 - (1 - 0.055 * beats) * (1 - 0.087 * beats))
    assert (
        "He would only sit, so the move adds points only in a week a starter misses and he "
        "fills in: 12% over these weeks."
    ) in target.reasons
    assert (
        "Cover for injuries (+0.8): with this move your bench saves 0.8 points more over "
        "these weeks when a starter misses a game after this week, at the chance that one "
        "does: 6% in week 16, rising to 9% by week 17. The total counts it."
    ) in target.reasons


def test_cover_counts_only_the_weeks_after_this_one() -> None:
    starter, spare = player("Starter", "RB", 10.0), player("Spare", "RB", 6.0)

    advice = find_targets(
        one_back_team(starter), ["Spare"], weeks([starter, spare]), BEFORE, open_spots=1
    )

    assert advice.targets == ()


def test_a_backup_kicker_is_worth_his_cover_at_a_kicker_s_chance() -> None:
    starter, spare = player("Starter", "K", 10.0), player("Spare", "K", 6.0)
    each = [starter, spare]

    advice = find_targets(
        team_lineup([("K", starter)]), ["Spare"], weeks(each, each, each), BEFORE, open_spots=1
    )

    assert targets(advice) == [("Spare", None)]
    target = advice.targets[0]
    # Spare scores 6 in a week Starter misses, unless he misses too: kickers miss 1.4% of
    # their games a week ahead and 2.7% two weeks ahead.
    assert target.cover == pytest.approx(6.0 * (0.014 * 0.986 + 0.027 * 0.973))
    assert any(
        "at the chance that one does: 1% in week 16, rising to 3% by week 17" in reason
        for reason in target.reasons
    )


def test_a_team_s_defense_is_worth_nothing_as_cover() -> None:
    starter, spare = player("Starter", "DEF", 10.0), player("Spare", "DEF", 6.0)
    each = [starter, spare]

    advice = find_targets(
        team_lineup([("DEF", starter)]), ["Spare"], weeks(each, each, each), BEFORE, open_spots=1
    )

    assert advice.targets == ()


def test_the_drop_is_not_the_only_cover_at_his_position() -> None:
    # Receiver Backup is projected for the fewest points, so without cover he would be the
    # drop. But he is the only cover for Receiver, and either back covers Runner.
    runner, receiver = player("Runner", "RB", 10.0), player("Receiver", "WR", 10.0)
    backs = [player("Back One", "RB", 5.0), player("Back Two", "RB", 5.0)]
    backup = player("Receiver Backup", "WR", 4.0)
    passer = player("Passer", "QB", 15.0)
    each = [runner, receiver, *backs, backup, passer]
    lineup = team_lineup([("QB", None), ("RB", runner), ("WR", receiver)], [*backs, backup])

    advice = find_targets(lineup, ["Passer"], weeks(each, each, each), BEFORE)

    assert targets(advice) == [("Passer", "Back One")]
    target = advice.targets[0]
    # Back Two covers Runner as well as Back One did, so Passer's own absences count, and
    # the 5 points Back Two would score when Runner and Back One both miss are gone.
    lost = sum(chance**2 * (1 - chance) * 5.0 for chance in (0.055, 0.087))
    assert target.cover == pytest.approx(-0.142 * 15.0 - lost)
    assert "Dropping Back One costs your lineup nothing in these weeks." in target.reasons


def test_a_drop_who_would_fill_in_costs_his_worth_as_cover() -> None:
    runner, back = player("Runner", "RB", 10.0), player("Back", "RB", 5.0)
    passer = player("Passer", "QB", 15.0)
    each = [runner, back, passer]
    lineup = team_lineup([("QB", None), ("RB", runner)], [back])

    advice = find_targets(lineup, ["Passer"], weeks(each, each, each), BEFORE)

    assert targets(advice) == [("Passer", "Back")]
    target = advice.targets[0]
    # Back would score 5 in a week Runner misses and he plays, and Passer's own absences
    # cost 15.
    lost = 0.055 * 0.945 * 5.0 + 0.087 * 0.913 * 5.0
    passer_misses = 0.055 * 15.0 + 0.087 * 15.0
    assert target.cover == pytest.approx(-lost - passer_misses)
    assert target.gain == pytest.approx(45.0 - lost - passer_misses)
    # The drop's line is about weeks everyone plays, and the cover line carries the rest.
    assert "Dropping Back costs your lineup nothing in these weeks." in target.reasons
    assert any(
        reason.startswith(f"Cover for injuries ({-lost - passer_misses:+.1f})")
        for reason in target.reasons
    )


def test_two_starters_who_miss_the_same_week_cost_more_than_each_alone() -> None:
    # Back covers either back alone; when both miss, only one of them is covered.
    runner, rusher = player("Runner", "RB", 10.0), player("Rusher", "RB", 10.0)
    back, deep = player("Back", "RB", 5.0), player("Deep", "RB", 4.0)
    passer = player("Passer", "QB", 15.0)
    each = [runner, rusher, back, deep, passer]
    lineup = team_lineup([("QB", None), ("RB", runner), ("RB", rusher)], [back, deep])

    advice = find_targets(lineup, ["Passer"], weeks(each, each, each), BEFORE)

    assert targets(advice) == [("Passer", "Deep")]
    # Alone, each back costs 5 with Deep or without him, and Passer's absences cost 15.
    # Before the move, Deep's 4 points start when Runner and Rusher both miss and he plays,
    # or when two of Runner, Rusher and Back miss and the third and he play: those are lost.
    deep = sum(
        (1 - chance) * 4.0 * (chance**2 * (1 - chance) * 3 + chance**3) for chance in (0.055, 0.087)
    )
    assert advice.targets[0].cover == pytest.approx(-0.142 * 15.0 - deep)


def test_three_starters_missing_the_same_week_are_counted() -> None:
    # Third Spare plays only when three of the three receivers and two backups ahead of him
    # miss the same week.
    starters = [("WR", player(f"Catcher {index}", "WR", 10.0)) for index in range(3)]
    bench = [player("Spare One", "WR", 6.0), player("Spare Two", "WR", 6.0)]
    third = player("Third Spare", "WR", 5.0)
    everyone = [*(item for _, item in starters), *bench, third]
    outlooks = {item.player_id: item for item in everyone}
    chance = 0.087  # two weeks ahead

    def loss(lineup: TeamLineup) -> float:
        return expected_loss(2, lineups_without(lineup, outlooks, BEFORE, 2))

    saved = loss(team_lineup(starters, bench)) - loss(team_lineup(starters, [*bench, third]))

    three = sum(
        math.comb(5, missing) * chance**missing * (1 - chance) ** (5 - missing)
        for missing in range(3, 6)
    )
    assert saved == pytest.approx((1 - chance) * 5.0 * three)
    assert saved > 0


def test_a_pickup_who_adds_points_only_when_three_starters_miss_is_not_a_sure_gain() -> None:
    starters = [("WR", player(f"Catcher {index}", "WR", 10.0)) for index in range(3)]
    bench = [player("Spare One", "WR", 6.0), player("Spare Two", "WR", 6.0)]
    third = player("Third Spare", "WR", 5.0)
    everyone = [*(item for _, item in starters), *bench, third]

    advice = find_targets(
        team_lineup(starters, bench),
        ["Third Spare"],
        weeks(everyone, everyone, everyone),
        BEFORE,
        open_spots=1,
    )

    # He adds a little, but only in the rare week three of those ahead of him miss, so the
    # chance that the move adds points is within the coin-flip range.
    assert targets(advice) == []


def test_where_the_flex_slots_overlap_two_starters_missing_are_counted_at_a_time() -> None:
    # Wide can fill in at either flex, but neither flex takes every position the other does.
    runner, end = player("Runner", "RB", 10.0), player("End", "TE", 10.0)
    wide = player("Wide", "WR", 5.0)
    outlooks = {item.player_id: item for item in (runner, end, wide)}
    lineup = team_lineup([("WRRB_FLEX", runner), ("REC_FLEX", end)], [wide])

    found = lineups_without(lineup, outlooks, BEFORE, 1)

    # Each starter costs 5 with Wide in his place. Both, or either with Wide, cost 5 more.
    assert found.shortfall is None
    assert expected_loss(1, found) == pytest.approx(0.055 * 10.0 + 0.055**2 * 15.0)


def test_where_the_flex_slots_overlap_a_pickup_s_cover_counts_two_at_a_time() -> None:
    runner, end = player("Runner", "RB", 10.0), player("End", "TE", 10.0)
    wide, spare = player("Wide", "WR", 5.0), player("Spare", "WR", 4.0)
    outlooks = {item.player_id: item for item in (runner, end, wide, spare)}
    starters = [("WRRB_FLEX", runner), ("REC_FLEX", end)]

    before = lineups_without(team_lineup(starters, [wide]), outlooks, BEFORE, 1)
    after = lineups_without(team_lineup(starters, [wide, spare]), outlooks, BEFORE, 1)
    saved, _ = week_cover(1, before, after)

    # Wide fills in for either starter alone, with Spare or without him. When two of
    # Runner, End and Wide miss, Spare's 4 points fill a slot: two at a time, each pair's
    # extra 5 points fall to 1.
    assert saved == pytest.approx(0.055**2 * 3 * (5.0 - 1.0))


def test_a_free_agent_who_cannot_fill_in_for_a_starter_adds_nothing_as_cover() -> None:
    # Extra Back could fill in only at running back or the flex, where two backups already
    # would, even when one of them misses too. The tight end has no backup, but a running
    # back cannot play there.
    starters = [
        ("RB", player("Runner", "RB", 10.0)),
        ("WR", player("Catcher", "WR", 10.0)),
        ("TE", player("Tight", "TE", 10.0)),
        ("FLEX", player("Slot", "WR", 10.0)),
        ("K", player("Kicker", "K", 10.0)),
    ]
    bench = [
        player("Spare Runner", "RB", 9.0),
        player("Second Runner", "RB", 9.0),
        player("Spare Catcher", "WR", 9.0),
    ]
    leg, extra = player("Leg", "K", 10.8), player("Extra Back", "RB", 8.5)
    each = [*(item for _, item in starters), *bench, leg, extra]

    advice = find_targets(
        team_lineup(starters, bench),
        ["Leg", "Extra Back"],
        weeks(*([each] * 6)),
        BEFORE,
        open_spots=2,
    )

    # Leg adds 0.8 points a week, and Kicker becomes his cover: in a later week Leg misses,
    # Kicker's 10 points fill in, unless he misses too. Extra Back adds nothing.
    kicker = (0.014, 0.027, 0.036, 0.045, 0.047)
    cover = sum(chance * (10.0 - 0.8) - chance**2 * 10.0 for chance in kicker)
    assert targets(advice) == [("Leg", None)]
    assert advice.targets[0].cover == pytest.approx(cover)
    assert advice.targets[0].gain == pytest.approx(0.8 * 6 + cover)


def test_a_kicker_s_own_absence_counts_at_a_kicker_s_chance() -> None:
    # Kickers miss fewer games than quarterbacks, so Leg's 30 points, less what Kick saves
    # when Leg misses, beat Passer's, which lose more to the chance that Passer misses one.
    runner, spare = player("Runner", "RB", 10.0), player("Spare", "RB", 9.0)
    kick, leg = player("Kick", "K", 5.0), player("Leg", "K", 15.0)
    passer = player("Passer", "QB", 10.25)
    each = [runner, spare, kick, leg, passer]
    lineup = team_lineup([("QB", None), ("RB", runner), ("K", kick)], [spare])

    first = find_targets(
        lineup, ["Leg", "Passer"], weeks(each, each, each), BEFORE, open_spots=1, most=1
    )
    both = find_targets(lineup, ["Leg", "Passer"], weeks(each, each, each), BEFORE, open_spots=2)

    assert targets(first) == [("Leg", None)]
    # A week Leg misses costs 10, Kick's 5 filling in, where a week Kick misses cost 5
    # before; when both miss, Kick's 5 are lost too.
    kicker = (0.014, 0.027)
    assert first.targets[0].gain == pytest.approx(
        30.0 - sum(chance * (10.0 - 5.0) + chance**2 * 5.0 for chance in kicker)
    )
    assert [name for name, _ in targets(both)] == ["Leg", "Passer"]


def test_each_target_carries_the_claims_it_is_compared_with() -> None:
    starter, wire = player("Starter", "WR", 8.0), player("Wire", "WR", 20.0)
    each = [starter, wire]
    receivers = PastClaims("WR", claims=12, contested=6, bids=(1, 2, 3, 4, 5, 6))
    few = PastClaims("RB", claims=12, contested=2, bids=(1, 2))
    every = PastClaims(None, claims=30, contested=9, bids=tuple(range(9)))
    past = {"WR": receivers, "RB": few, None: every}

    def first(
        budget_left: int | None = None,
        past: dict[str | None, PastClaims] | None = None,
        priority: Priority | None = None,
    ) -> Target:
        advice = find_targets(
            one_receiver_team(starter),
            ["Wire"],
            weeks(each),
            BEFORE,
            open_spots=1,
            budget_left=budget_left,
            past=past,
            priority=priority,
        )
        return advice.targets[0]

    budget = first(budget_left=50, past=past, priority=Priority(2, 12))
    assert (budget.past, budget.priority) == (receivers, None)
    free = first(past=past, priority=Priority(2, 12))
    assert (free.past, free.priority) == (receivers, Priority(2, 12))
    assert first().past is None


def test_a_position_with_too_few_claims_is_compared_with_every_position() -> None:
    few = PastClaims("RB", claims=12, contested=2, bids=(1, 2))
    every = PastClaims(None, claims=30, contested=9, bids=tuple(range(9)))

    # In a league with a budget only the contested claims count; without one, every claim.
    assert past_for("RB", {"RB": few, None: every}, budget=True) == every
    assert past_for("RB", {"RB": few, None: every}, budget=False) == few
    assert past_for(None, {"RB": few, None: every}, budget=True) == every
    assert past_for("RB", {"RB": few}, budget=True) is None
    assert past_for("TE", {None: replace(every, contested=4)}, budget=True) is None
    assert few.beaten(2) == 1


# In a league that cuts a team each week, each week after the next cut's counts at the chance
# that the team is still in then, which `find_targets` takes by week as `weights`.


def three_weeks_of_wire() -> tuple[TeamLineup, list[WeekOutlooks]]:
    """A team whose receiver a free agent beats by 3 points in each of three weeks, with room
    for him, so that the receiver he sends to the bench fills in for him in a later week he
    misses."""
    passer, starter = player("Passer", "QB", 27.0), player("Starter", "WR", 12.0)
    wire = player("Wire", "WR", 15.0)
    each = [passer, starter, wire]
    return team_lineup([("QB", passer), ("WR", starter)]), weeks(each, each, each)


def test_a_weight_every_week_shares_scales_gain_and_cover_and_keeps_chance_and_bid() -> None:
    lineup, outlooks = three_weeks_of_wire()

    def advice(weights: dict[int, float] | None = None) -> WaiverAdvice:
        return find_targets(
            lineup, ["Wire"], outlooks, BEFORE, open_spots=1, budget_left=63, weights=weights
        )

    whole, half = advice(), advice({15: 0.5, 16: 0.5, 17: 0.5})

    assert targets(half) == targets(whole) == [("Wire", None)]
    full, target = whole.targets[0], half.targets[0]
    # Starter on the bench fills in when Wire misses week 16 or 17, which saves more than
    # Starter's own absences cost now: worth something as cover.
    assert full.cover > 2 * SHOWN_COVER
    assert target.gain == pytest.approx(full.gain / 2)
    assert target.cover == pytest.approx(full.cover / 2)
    # The gain and its spread shrink alike, and so do the gain and the lineup's points the bid
    # sets it against.
    assert target.chance == pytest.approx(full.chance)
    assert target.bid == full.bid
    assert full.bid is not None
    assert full.bid.amount > 1
    assert [week.gain for week in target.weeks] == [week.gain for week in full.weeks]
    assert [week.counted_gain for week in target.weeks] == pytest.approx([1.5, 1.5, 1.5])
    assert [week.counted_variance for week in target.weeks] == pytest.approx(
        [week.variance / 4 for week in full.weeks]
    )
    assert (half.weights, whole.weights) == ({15: 0.5, 16: 0.5, 17: 0.5}, None)


def test_a_week_that_counts_for_nothing_adds_nothing() -> None:
    lineup, outlooks = three_weeks_of_wire()

    two = find_targets(lineup, ["Wire"], outlooks[:2], BEFORE, open_spots=1)
    three = find_targets(lineup, ["Wire"], outlooks, BEFORE, open_spots=1, weights={17: 0.0})

    target = three.targets[0]
    # Week 17's gain and cover count for nothing, and nor does its variance.
    assert target.gain == pytest.approx(two.targets[0].gain)
    assert target.chance == pytest.approx(two.targets[0].chance)
    assert [week.counted_gain for week in target.weeks] == pytest.approx([3.0, 3.0, 0.0])
    assert target.weeks[2].cover > 0
    assert target.reasons[2] == (
        "Week 17: starts at WR for a projected 15.0 points, and Starter leaves your lineup "
        "(+3.0). At the 0% chance your team is still in then, it counts +0.0."
    )


def test_a_pickup_who_would_only_sit_adds_nothing_through_a_week_that_counts_nothing() -> None:
    """`test_a_pickup_who_would_only_sit_is_worth_his_cover_for_a_starter_who_misses`'s team,
    with week 17 counting nothing, as a week no team left plays: Starter missing it adds
    nothing, so the chance that the move adds points is week 16's alone."""
    starter, spare = player("Starter", "RB", 10.0), player("Spare", "RB", 6.0)
    each = [starter, spare]

    def chance(weights: dict[int, float]) -> float:
        advice = find_targets(
            one_back_team(starter),
            ["Spare"],
            weeks(each, each, each),
            BEFORE,
            open_spots=1,
            weights=weights,
        )
        assert targets(advice) == [("Spare", None)]
        return advice.targets[0].chance

    beats = chance_to_outscore(6.0, 5.0, 0.0, 0.0)
    assert chance({17: 0.0}) == pytest.approx(0.055 * beats)
    # A week that counts for something still counts its chance in full.
    assert chance({16: 0.5, 17: 0.2}) == pytest.approx(
        1 - (1 - 0.055 * beats) * (1 - 0.087 * beats)
    )


def test_a_free_agent_who_adds_only_in_a_week_that_counts_nothing_is_not_a_target() -> None:
    starter, scrub = player("Starter", "WR", 12.0), player("Scrub", "WR", 1.0)
    cover = player("Cover", "WR", 10.0)
    outlooks = weeks([starter, scrub, cover], [bye(starter), next_week(scrub), next_week(cover)])
    lineup = one_receiver_team(starter, [scrub])

    found = find_targets(lineup, ["Cover"], outlooks, BEFORE, weights={16: 0.0})

    # He fills in for Starter's bye in week 16, as `test_a_free_agent_covers_a_starter_s_bye`
    # has it, but the team is taken to be out by then.
    assert found.targets == ()


def test_each_week_s_reason_gives_what_it_counts_for_and_they_add_up_to_the_total() -> None:
    lineup, outlooks = three_weeks_of_wire()

    advice = find_targets(
        lineup, ["Wire"], outlooks, BEFORE, open_spots=1, weights={15: 1.0, 16: 0.8, 17: 0.5}
    )

    target = advice.targets[0]
    covers = [week.cover for week in target.weeks]
    assert target.cover == pytest.approx(0.8 * covers[1] + 0.5 * covers[2])
    assert target.gain == pytest.approx(3.0 + 2.4 + 1.5 + target.cover)
    starts = "starts at WR for a projected 15.0 points, and Starter leaves your lineup (+3.0)."
    assert target.reasons[:4] == (
        f"Week 15: {starts}",
        f"Week 16: {starts} At the 80% chance your team is still in then, it counts +2.4.",
        f"Week 17: {starts} At the 50% chance your team is still in then, it counts +1.5.",
        "You have an open roster spot, so nobody has to be dropped.",
    )
    assert target.reasons[4].startswith(f"Cover for injuries ({target.cover:+.1f}): ")


def test_a_week_s_reason_leaves_out_a_weight_that_changes_nothing_to_a_tenth() -> None:
    assert still_in(0.999, 3.0, 2.997) == ""
    # A settled chance reads as the playoffs page gives it, and a near one as it hedges it.
    assert still_in(0.0, 3.0, 0.0) == (
        " At the 0% chance your team is still in then, it counts +0.0."
    )
    assert still_in(0.001, 3.0, 0.003) == (
        " At the <1% chance your team is still in then, it counts +0.0."
    )


def test_a_loss_that_counts_for_less_than_a_twentieth_of_a_point_reads_as_nothing() -> None:
    # A week that loses 0.4 points counts 0.03 of them at a 7% chance: +0.0, never -0.0.
    assert still_in(0.07, -0.4, -0.4 * 0.07, "their team is") == (
        " At the 7% chance their team is still in then, it counts +0.0."
    )
    # A loss that reads as nothing either way says nothing more.
    assert still_in(0.5, -0.04, -0.02) == ""
    assert still_in(0.4, -5.0, -2.0, "their team is") == (
        " At the 40% chance their team is still in then, it counts -2.0."
    )


def test_the_bounds_on_a_move_s_cover_shrink_with_the_weights_and_still_hold() -> None:
    """The search passes over a free agent whose most possible worth as cover cannot reach
    the moves found. That most counts each week at its weight, as his cover does."""
    runner, receiver = player("Runner", "RB", 10.0), player("Receiver", "WR", 10.0)
    backs = [player("Back One", "RB", 5.0), player("Back Two", "RB", 6.0)]
    free = [player("Spare Back", "RB", 7.0), player("Spare Wide", "WR", 9.0)]
    each = [runner, receiver, *backs, *free]
    lineup = team_lineup([("RB", runner), ("WR", receiver), ("FLEX", backs[0])], backs[1:])
    outlooks = weeks(each, each, each)
    uniform = {15: 0.3, 16: 0.3, 17: 0.3}

    def roster(weights: dict[int, float] | None) -> targets_module._Roster:
        return targets_module._Roster(lineup, outlooks, BEFORE, None, weights=weights)

    plain, weighted = roster(None), roster({16: 0.6, 17: 0.2})
    shared = roster(uniform)
    for found in free:
        player_id = found.player_id
        alone = weighted.swap(player_id, None, cover=False)
        one_at_a_time = weighted.swap(player_id, None, pairs=False)
        full = targets_module._gain(weighted.swap(player_id, None))
        bound = targets_module._gain(alone) + weighted._most_cover(player_id, alone)
        reach = targets_module._gain(one_at_a_time) + weighted._most_together(
            player_id, one_at_a_time
        )
        assert full <= bound + 1e-9
        assert full <= reach + 1e-9
        # With one weight for every week, the bounds are the unweighted ones times it.
        unweighted = plain.swap(player_id, None, cover=False)
        scaled = shared.swap(player_id, None, cover=False)
        most = plain._most_cover(player_id, unweighted)
        assert most > 0
        assert shared._most_cover(player_id, scaled) == pytest.approx(0.3 * most)
        each_alone = plain.swap(player_id, None, pairs=False)
        together = plain._most_together(player_id, each_alone)
        scaled_alone = shared.swap(player_id, None, pairs=False)
        assert shared._most_together(player_id, scaled_alone) == pytest.approx(0.3 * together)


def test_the_bound_on_what_a_pickup_saves_on_two_absences_shrinks_with_the_weights() -> None:
    """`test_where_the_flex_slots_overlap_a_pickup_s_cover_counts_two_at_a_time`'s team, where
    Spare saves something when two players miss the same week."""
    runner, end = player("Runner", "RB", 10.0), player("End", "TE", 10.0)
    wide, spare = player("Wide", "WR", 5.0), player("Spare", "WR", 4.0)
    each = [runner, end, wide, spare]
    lineup = team_lineup([("WRRB_FLEX", runner), ("REC_FLEX", end)], [wide])
    outlooks = weeks(each, each, each)

    def bound(weights: dict[int, float] | None) -> float:
        roster = targets_module._Roster(lineup, outlooks, BEFORE, None, weights=weights)
        return roster._most_together("Spare", roster.swap("Spare", None, pairs=False))

    plain = bound(None)
    assert plain > 0
    assert bound({15: 0.3, 16: 0.3, 17: 0.3}) == pytest.approx(0.3 * plain)


def test_moves_clearly_add_more_by_the_spread_of_what_they_count() -> None:
    """A move that adds 10 points in a week, with a spread of 10, counted at a tenth: it adds
    1.0 with a spread of 1.0, which is as clear as 10 with 10."""

    def move(weight: float) -> Target:
        week = WeekGain(16, 10.0, "WR", 10.0, None, 100.0, weight=weight)
        found = player("Wire", "WR", 10.0)
        return Target(found, None, week.counted_gain, 0.84, (week,), None, None, ())

    assert targets_module._clearly_more([move(1.0)], [None])
    assert targets_module._clearly_more([move(0.1)], [None])
    # Ten points with a spread of 100 are a coin flip.
    many = WeekGain(16, 10.0, "WR", 10.0, None, 10_000.0)
    assert not targets_module._clearly_more([replace(move(1.0), weeks=(many,))], [None])


def test_a_drop_s_cost_counts_at_the_weights_as_the_total_does() -> None:
    """`test_a_drop_that_costs_points_is_counted_in_the_gain`'s team, with this week counting
    half: dropping Cover adds 5 now and loses 8 next week, dropping Baker adds 5 and loses 10,
    and dropping Able adds 4, where he would have added 5 left on the bench."""
    able, baker = player("Able", "WR", 12.0), player("Baker", "WR", 10.0)
    cover = player("Cover", "WR", 2.0)
    wire = player("Wire", "WR", 20.0)
    lineup = team_lineup([("WR", able), ("WR", baker)], [cover])
    outlooks = weeks(
        [able, baker, cover, wire], [bye(able), next_week(baker), next_week(cover, 8.0), bye(wire)]
    )

    advice = find_targets(lineup, ["Wire"], outlooks, BEFORE, weights={15: 0.5, 16: 1.0})

    assert targets(advice) == [("Wire", "Able")]
    assert advice.targets[0].gain == pytest.approx(4.0)
    assert advice.targets[0].reasons == (
        (
            "Week 15: starts at WR for a projected 20.0 points, in place of Able (+8.0). At the "
            "50% chance your team is still in then, it counts +4.0."
        ),
        (
            "Dropping Able costs your lineup 1.0 points over these weeks, which the total already "
            "counts. Nobody costs less."
        ),
    )


def test_the_moves_found_do_not_change_when_the_bounds_are_not_used(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    runner, receiver = player("Runner", "RB", 10.0), player("Receiver", "WR", 10.0)
    backs = [player("Back One", "RB", 5.0), player("Back Two", "RB", 6.0)]
    free = [
        player("Spare Back", "RB", 7.0),
        player("Spare Wide", "WR", 9.0),
        player("Big Wide", "WR", 13.0),
    ]
    each = [runner, receiver, *backs, *free]
    lineup = team_lineup([("RB", runner), ("WR", receiver), ("FLEX", backs[0])], backs[1:])
    pool = [found.player_id for found in free]

    def found() -> list[tuple[str, str | None, float]]:
        advice = find_targets(
            lineup, pool, weeks(each, each, each), BEFORE, weights={16: 0.6, 17: 0.2}
        )
        moves = targets(advice)
        return [(*move, target.gain) for move, target in zip(moves, advice.targets, strict=True)]

    bounded = found()
    monkeypatch.setattr(targets_module._Roster, "_most_cover", lambda *_: math.inf)
    monkeypatch.setattr(targets_module._Roster, "_most_together", lambda *_: math.inf)

    assert bounded
    assert found() == bounded


def test_the_drop_among_players_who_cost_nothing_goes_by_their_points_at_the_weights() -> None:
    # A defense always plays, so neither bench defense covers for the starter: dropping
    # either costs nothing. Able is projected for 7 over the two weeks and Depth for 6, but
    # at a fifth of week 16 Able counts 2.2 and Depth 3.6.
    starter, wire = player("Starter", "DEF", 8.0), player("Wire", "DEF", 15.0)
    able, depth = player("Able", "DEF", 1.0), player("Depth", "DEF", 3.0)
    lineup = team_lineup([("DEF", starter)], [able, depth])
    outlooks = weeks(
        [starter, able, depth, wire],
        [next_week(starter), next_week(able, 6.0), next_week(depth), next_week(wire)],
    )

    plain = find_targets(lineup, ["Wire"], outlooks, BEFORE)
    weighted = find_targets(lineup, ["Wire"], outlooks, BEFORE, weights={16: 0.2})

    assert targets(plain) == [("Wire", "Depth")]
    assert targets(weighted) == [("Wire", "Able")]


# A week that counts nothing for the team.


def test_a_week_that_counts_nothing_is_left_out_of_a_move() -> None:
    starter, scrub = player("Starter", "WR", 8.0), player("Scrub", "WR", 1.0)
    wire = player("Wire", "WR", 15.0, covering=("Absent",), covering_points=4.0)
    later = [next_week(found) for found in (starter, scrub, wire)]
    outlooks = weeks([starter, scrub, wire], later, later)

    every = find_targets(one_receiver_team(starter, [scrub]), ["Wire"], outlooks, BEFORE)
    advice = find_targets(
        one_receiver_team(starter, [scrub]), ["Wire"], outlooks, BEFORE, idle=(15,)
    )

    assert (every.weeks, every.idle) == ((15, 16, 17), ())
    assert [week.gain for week in every.targets[0].weeks] == pytest.approx([7.0, 7.0, 7.0])
    assert (advice.weeks, advice.idle) == ((16, 17), (15,))
    target = advice.targets[0]
    gains = [week.gain for week in target.weeks]
    covers = [week.cover for week in target.weeks]
    # Week 15 has a gain and an absent teammate's chances, and neither is a reason here.
    named = [reason for reason in target.reasons if "Week 15" in reason]
    assert [week.week for week in target.weeks] == [16, 17]
    assert gains == pytest.approx([7.0, 7.0])
    assert target.gain == pytest.approx(gains[0] + gains[1] + covers[0] + covers[1])
    assert named == []


def test_a_pickup_who_adds_points_only_in_a_week_that_counts_nothing_is_no_target() -> None:
    # Wire would start in week 15, which Starter's team does not play, and in no other.
    starter, scrub = player("Starter", "WR", 12.0), player("Scrub", "WR", 1.0)
    wire = player("Wire", "WR", 9.0)
    outlooks = weeks([bye(starter), scrub, wire], [next_week(starter), next_week(scrub), bye(wire)])
    team = one_receiver_team(starter, [scrub])

    every = targets(find_targets(team, ["Wire"], outlooks, BEFORE))
    advice = targets(find_targets(team, ["Wire"], outlooks, BEFORE, idle=(15,)))

    assert every == [("Wire", "Scrub")]
    assert advice == []


def test_the_week_s_injury_report_is_read_though_the_week_counts_nothing() -> None:
    # Doubtful covers this week alone, so Hurt plays in week 16 and Cover would sit then. IR
    # does not, so he is out in week 16 as well.
    scrub, cover = player("Scrub", "WR", 1.0), player("Cover", "WR", 10.0)

    def gain(status: str) -> float:
        hurt = player("Hurt", "WR", 12.0, injury_status=status)
        each = [hurt, scrub, cover]
        advice = find_targets(
            one_receiver_team(hurt, [scrub]),
            ["Cover"],
            weeks(each, [next_week(found) for found in each]),
            BEFORE,
            idle=(15,),
        )
        return sum(week.gain for target in advice.targets for week in target.weeks)

    found = [gain("Doubtful"), gain("IR")]

    assert found == pytest.approx([0.0, 9.0])


@pytest.mark.parametrize("idle", [(), (15,)])
def test_a_drop_goes_by_this_week_s_games_though_the_week_counts_nothing(
    idle: tuple[int, ...],
) -> None:
    starter, spare = player("Starter", "WR", 8.0), player("Spare", "WR", 2.0)
    wire = player("Wire", "WR", 15.0)
    # He is worth least, and his game kicked off an hour ago.
    locked = player("Locked", "WR", 1.0, kickoff=BEFORE - timedelta(hours=1))
    each = [starter, locked, spare, wire]
    later = [next_week(found) for found in each]

    advice = find_targets(
        one_receiver_team(starter, [locked, spare]),
        ["Wire"],
        weeks(each, later, later),
        BEFORE,
        idle=idle,
    )

    found = targets(advice)
    assert found == [("Wire", "Spare")]


def test_a_pickup_who_would_start_only_in_a_week_that_counts_nothing_is_cover_alone() -> None:
    starter, spare = player("Starter", "RB", 10.0), player("Spare", "RB", 6.0)
    each = [starter, spare]
    outlooks = weeks([bye(starter), spare], each, each)

    advice = find_targets(
        one_back_team(starter), ["Spare"], outlooks, BEFORE, open_spots=1, idle=(15,)
    )

    # He starts in week 15 in place of nobody. In weeks 16 and 17 he only sits, so he adds
    # points if Starter misses a game and he scores more than nobody.
    target = advice.targets[0]
    beats = chance_to_outscore(6.0, 5.0, 0.0, 0.0)
    assert target.chance == pytest.approx(1 - (1 - 0.055 * beats) * (1 - 0.087 * beats))
    assert target.gain == pytest.approx(target.cover)
    assert (
        "He would only sit, so the move adds points only in a week a starter misses and he "
        "fills in: 12% over these weeks."
    ) in target.reasons


@pytest.mark.parametrize("idle", [(15,), (16,), (15, 16)])
def test_the_moves_found_with_an_idle_week_do_not_change_without_the_bounds(
    idle: tuple[int, ...], monkeypatch: pytest.MonkeyPatch
) -> None:
    runner, receiver = player("Runner", "RB", 10.0), player("Receiver", "WR", 10.0)
    backs = [player("Back One", "RB", 5.0), player("Back Two", "RB", 6.0)]
    free = [
        player("Spare Back", "RB", 7.0),
        player("Spare Wide", "WR", 9.0),
        player("Big Wide", "WR", 13.0),
    ]
    each = [runner, receiver, *backs, *free]
    # Runner is on a bye in week 15 and Receiver in week 16.
    first = [bye(runner), receiver, *backs, *free]
    second = [runner, bye(receiver), *backs, *free]
    lineup = team_lineup([("RB", runner), ("WR", receiver), ("FLEX", backs[0])], backs[1:])
    pool = [found.player_id for found in free]

    def found() -> list[tuple[str, str | None, float]]:
        advice = find_targets(lineup, pool, weeks(first, second, each), BEFORE, idle=idle)
        moves = targets(advice)
        return [(*move, target.gain) for move, target in zip(moves, advice.targets, strict=True)]

    bounded = found()
    monkeypatch.setattr(targets_module._Roster, "_most_cover", lambda *_: math.inf)
    monkeypatch.setattr(targets_module._Roster, "_most_together", lambda *_: math.inf)
    unbounded = found()

    assert bounded
    assert unbounded == bounded
