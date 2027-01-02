"""Trades between two made-up teams. Nothing here is real league data."""

import math
from collections.abc import Mapping, Sequence
from dataclasses import replace
from datetime import timedelta
from typing import Any

import pytest

from sportstools.lineup.confidence import chance_to_outscore
from sportstools.lineup.playoffs import Out
from sportstools.projections.outlook import PlayerOutlook
from sportstools.sleeper.lineup import LineupPlayer, TeamLineup
from sportstools.sleeper.models import League, Player
from sportstools.trades.analysis import (
    LATER_MARGIN,
    Limits,
    Trade,
    TradeAnalysis,
    TradeError,
    Verdict,
    analyze_trade,
    find_player,
    held,
    members,
    traded,
    verdict,
)
from sportstools.values.picks import PickValue, RookiePick
from sportstools.values.worth import Ended, LeagueValues, PlayerValue, later_alone
from sportstools.waivers.cover import miss_chance
from sportstools.waivers.targets import WeekOutlooks, lineups_without, week_cover
from tests.lineup.builders import AFTER, BEFORE, player, team_lineup

WEEK = 15

# Roomy enough that no trade below needs a drop or frees a spot, unless a test says so.
ROOMY = Limits(roster=10)


def later_week(outlook: PlayerOutlook, weeks: int = 1) -> PlayerOutlook:
    """The same player some weeks later, projected for the same points."""
    assert outlook.kickoff is not None
    return replace(outlook, kickoff=outlook.kickoff + timedelta(weeks=weeks))


def weeks(*each: Sequence[PlayerOutlook]) -> list[WeekOutlooks]:
    return [
        WeekOutlooks(WEEK + index, {item.player_id: item for item in outlooks})
        for index, outlooks in enumerate(each)
    ]


def valued(*outlooks: PlayerOutlook, later: Mapping[str, float] | None = None) -> LeagueValues:
    """Each player worth his projection over a replacement worth nothing, and his later
    value where `later` gives one."""
    values = tuple(
        PlayerValue(
            item,
            item.points or 0.0,
            1,
            0.0,
            later=None if later is None else later.get(item.player_id),
        )
        for item in outlooks
    )
    return LeagueValues((WEEK,), 2, values, {}, counts_later=later is not None)


def listed(item: PlayerOutlook) -> LineupPlayer:
    return LineupPlayer(item.player_id, item.name, item.position, item.team, item.injury_status)


WEAK_RB = player("Weak Back", "RB", 5.0)
STAR_WR = player("Star Wide", "WR", 15.0)
SPARE_WR = player("Spare Wide", "WR", 12.0)
GOOD_RB = player("Good Back", "RB", 14.0)
THEIR_WR = player("Their Wide", "WR", 6.0)
BACKUP_RB = player("Backup Back", "RB", 10.0)
EVERYONE = (WEAK_RB, STAR_WR, SPARE_WR, GOOD_RB, THEIR_WR, BACKUP_RB)

# A first-round pick and a third-round one, worth a lot and next to nothing.
FIRST = PickValue(RookiePick(2027, 1, 2, "Rival Squad", 2), 156.0, 10.0, 223.0)
THIRD = PickValue(RookiePick(2028, 3, 1, "Synthetic Squad", 1), 2.0, 1.0, 3.0)


def ours(bench: Sequence[PlayerOutlook] = (SPARE_WR,)) -> TeamLineup:
    return team_lineup([("RB", WEAK_RB), ("WR", STAR_WR)], bench)


def theirs(bench: Sequence[PlayerOutlook] = (BACKUP_RB,)) -> TeamLineup:
    return team_lineup([("RB", GOOD_RB), ("WR", THEIR_WR)], bench, team_name="Rival Squad")


def test_a_player_at_your_weakest_position_adds_the_most() -> None:
    analysis = analyze_trade(
        ours(),
        theirs(),
        Trade(("Spare Wide",), ("Good Back",)),
        weeks(EVERYONE),
        BEFORE,
        values=valued(*EVERYONE),
        limits=ROOMY,
    )

    yours = analysis.yours
    assert analysis.weeks == (WEEK,)
    assert analysis.played is None
    # Good Back takes the RB slot from Weak Back. Spare Wide only sat on the bench.
    assert yours.gain == pytest.approx(9.0)
    (week,) = yours.weeks
    assert (week.joins, week.leaves) == ((GOOD_RB,), (WEAK_RB,))
    assert week.variance == pytest.approx(50.0)
    assert yours.chance == pytest.approx(0.898, abs=1e-3)
    assert yours.verdict is Verdict.MAKE
    assert yours.clear
    assert [item.outlook for item in yours.gives] == [SPARE_WR]
    assert [item.outlook for item in yours.gets] == [GOOD_RB]
    assert [item.value.value for item in yours.gets if item.value] == [14.0]
    assert (yours.drops, yours.adds, yours.undropped, yours.freed) == ((), (), 0, 0)
    assert (yours.later, yours.total) == (0.0, yours.gain)


def test_a_trade_is_counted_against_the_bench_player_who_starts_for_one_with_no_team() -> None:
    cut = player("Cut", "WR", None, team=None, kickoff=None)
    mine = team_lineup([("RB", WEAK_RB), ("WR", cut)], (SPARE_WR,))
    other = team_lineup([("RB", GOOD_RB), ("WR", STAR_WR)], (BACKUP_RB,), team_name="Rival Squad")

    analysis = analyze_trade(
        mine,
        other,
        Trade(("Cut",), ("Star Wide",)),
        weeks([*EVERYONE, cut]),
        BEFORE,
        values=valued(*EVERYONE, cut),
        limits=ROOMY,
    )

    # Cut cannot score, so Spare Wide starts now and Star Wide adds 3 points to his 12.
    assert analysis.yours.gain == pytest.approx(3.0)


def test_the_other_team_is_valued_against_its_own_roster() -> None:
    analysis = analyze_trade(
        ours(),
        theirs(),
        Trade(("Spare Wide",), ("Good Back",)),
        weeks(EVERYONE),
        BEFORE,
        values=valued(*EVERYONE),
        limits=ROOMY,
    )

    other = analysis.theirs
    assert other.team_name == "Rival Squad"
    # Backup Back takes the RB slot and Spare Wide the WR slot: 10 + 12 against 14 + 6.
    assert other.gain == pytest.approx(2.0)
    (week,) = other.weeks
    assert (week.joins, week.leaves) == ((BACKUP_RB, SPARE_WR), (GOOD_RB, THEIR_WR))
    assert other.chance == pytest.approx(0.579, abs=1e-3)
    assert other.verdict is Verdict.MAKE
    assert [item.outlook for item in other.gives] == [GOOD_RB]


def test_a_player_who_would_only_sit_changes_no_lineup() -> None:
    scrub = player("Scrub Wide", "WR", 2.0)

    analysis = analyze_trade(
        ours(),
        theirs([BACKUP_RB, scrub]),
        Trade(("Spare Wide",), ("Scrub Wide",)),
        weeks([*EVERYONE, scrub]),
        BEFORE,
        values=valued(*EVERYONE, scrub),
        limits=ROOMY,
    )

    yours = analysis.yours
    assert yours.gain == 0
    assert yours.chance == pytest.approx(0.5)
    assert not yours.clear
    assert yours.verdict is Verdict.CLOSE
    assert (yours.weeks[0].joins, yours.weeks[0].leaves) == ((), ())


def test_a_trade_that_costs_points_is_not_worth_making() -> None:
    analysis = analyze_trade(
        ours(),
        theirs(),
        Trade(("Star Wide",), ("Their Wide",)),
        weeks(EVERYONE),
        BEFORE,
        values=valued(*EVERYONE),
        limits=ROOMY,
    )

    # Spare Wide takes the WR slot, 3 points short of Star Wide.
    assert analysis.yours.gain == pytest.approx(-3.0)
    assert analysis.yours.verdict is Verdict.DECLINE


def test_weeks_add_up_with_byes() -> None:
    bye = replace(later_week(GOOD_RB), points=None, spread=None, kickoff=None, games=0, bye=True)
    second = [*(later_week(item) for item in EVERYONE if item is not GOOD_RB), bye]

    analysis = analyze_trade(
        ours(),
        theirs(),
        Trade(("Spare Wide",), ("Good Back",)),
        weeks(EVERYONE, second),
        BEFORE,
        values=valued(*EVERYONE),
        limits=ROOMY,
    )

    first, off = analysis.yours.weeks
    assert (first.week, first.gain, first.cover) == (WEEK, pytest.approx(9.0), 0.0)
    # Good Back is on a bye, and Weak Back starts as he would have.
    assert (off.week, off.gain, off.joins, off.leaves) == (WEEK + 1, 0.0, (), ())
    # A week ahead each starter misses his game 5.5% of the time. Before the trade Spare Wide
    # fills in for Star Wide (losing 3) and nobody for Weak Back (5). After it nobody fills
    # in for either, since Good Back is on a bye: 15 and 5.
    # Star Wide and Spare Wide missing together cost 12 more than each alone before it, and
    # Spare Wide is gone after it.
    cover = -0.055 * ((15 + 5) - (3 + 5)) + 0.055**2 * 12
    assert off.cover == pytest.approx(cover)
    assert analysis.yours.cover == pytest.approx(cover)
    assert analysis.yours.gain == pytest.approx(9.0 + cover)
    assert analysis.this_week == WEEK
    assert analysis.weeks == (WEEK, WEEK + 1)


def test_giving_away_the_only_backup_costs_his_worth_as_cover() -> None:
    scrub = player("Scrub Wide", "WR", 2.0)
    first = [*EVERYONE, scrub]

    analysis = analyze_trade(
        ours(),
        theirs([BACKUP_RB, scrub]),
        Trade(("Spare Wide",), ("Scrub Wide",)),
        weeks(first, [later_week(item) for item in first]),
        BEFORE,
        values=valued(*first),
        limits=ROOMY,
    )

    yours = analysis.yours
    this, ahead = yours.weeks
    # Neither would start, so no lineup changes in a week everyone plays.
    assert [(week.gain, week.joins, week.leaves) for week in yours.weeks] == [
        (0.0, (), ()),
        (0.0, (), ()),
    ]
    # This week's injury report says who is out, so cover counts from next week. Then Scrub
    # Wide fills in for Star Wide with 2 points where Spare Wide had 12. When both miss, the
    # one who fills in is lost too: 12 before the trade, 2 after it.
    cover = -0.055 * 10.0 + 0.055**2 * (12.0 - 2.0)
    assert this.cover == 0.0
    assert ahead.cover == pytest.approx(cover)
    assert yours.gain == pytest.approx(cover)
    # Whether Star Wide misses is a coin weighted by the chance, and the two who would fill in
    # are as uncertain as their projections. What the trade saves beyond that comes only when
    # Star Wide misses with the one who would fill in, and it is at most the 14 points of the
    # two who change hands: at most its mean times 14, less its mean squared.
    both = 0.055**2 * 10.0
    assert ahead.variance == pytest.approx(
        0.055 * 0.945 * 100.0 + 0.055 * 50.0 + both * 14.0 - both**2
    )
    assert yours.chance < 0.5


def test_a_third_string_back_who_comes_in_a_trade_is_not_a_sure_gain() -> None:
    # Spare fills in for Runner before the trade and after it, so the lineups without each
    # starter are the same. Deep plays only when both miss.
    runner, spare = player("Runner", "RB", 10.0), player("Spare", "RB", 8.0)
    deep = player("Deep", "RB", 6.0)
    outlooks = {item.player_id: item for item in (runner, spare, deep)}
    before = lineups_without(team_lineup([("RB", runner)], [spare]), outlooks, BEFORE, 2)
    after = lineups_without(team_lineup([("RB", runner)], [spare, deep]), outlooks, BEFORE, 2)

    cover, variance = week_cover(2, before, after)

    both = 0.087**2 * (1 - 0.087) * 6.0
    assert cover == pytest.approx(both)
    # A saving that comes only now and then, at most Deep's 6 points.
    assert variance == pytest.approx(both * 6.0 - both**2)


def test_a_team_over_its_roster_limit_keeps_the_player_who_would_fill_in() -> None:
    cover_wr = player("Cover Wide", "WR", 4.0)
    tight = player("Spare End", "TE", 8.0)
    their_end = player("Their End", "TE", 3.0)
    lineup = team_lineup([("RB", WEAK_RB), ("WR", STAR_WR)], [cover_wr, tight])
    first = [*EVERYONE, cover_wr, tight, their_end]

    analysis = analyze_trade(
        lineup,
        theirs([BACKUP_RB, their_end]),
        Trade(("Weak Back",), ("Backup Back", "Their End")),
        weeks(first, [later_week(item) for item in first]),
        BEFORE,
        values=valued(*first),
        limits=Limits(roster=held(lineup)),
    )

    (drop,) = analysis.yours.drops
    # Neither would start, and Cover Wide is projected for fewer points, but he fills in for
    # Star Wide when Star Wide misses next week. No slot takes a tight end.
    assert drop.outlook == tight
    assert drop.cost == 0.0


def test_a_team_over_its_roster_limit_drops_the_player_who_costs_least() -> None:
    lineup = ours()
    # Getting two players for one leaves the team one over the three it can hold.
    analysis = analyze_trade(
        lineup,
        theirs(),
        Trade(("Spare Wide",), ("Good Back", "Backup Back")),
        weeks(EVERYONE),
        BEFORE,
        values=valued(*EVERYONE),
        limits=Limits(roster=held(lineup)),
    )

    yours = analysis.yours
    (drop,) = yours.drops
    # Weak Back sits behind Good Back, so losing him costs nothing; Star Wide would cost 15.
    assert drop.outlook == WEAK_RB
    assert (drop.cost, drop.later) == (0.0, 0.0)
    assert yours.undropped == 0
    assert yours.gain == pytest.approx(9.0)


def test_a_player_the_team_gets_is_never_the_drop() -> None:
    scrub = player("Scrub Back", "RB", 1.0)
    lineup = ours()

    analysis = analyze_trade(
        lineup,
        theirs([BACKUP_RB, scrub]),
        Trade(("Spare Wide",), ("Good Back", "Scrub Back")),
        weeks([*EVERYONE, scrub]),
        BEFORE,
        values=valued(*EVERYONE, scrub),
        limits=Limits(roster=held(lineup)),
    )

    # Scrub Back costs least of all, but he is one of the players got.
    assert [drop.outlook for drop in analysis.yours.drops] == [WEAK_RB]


def test_players_the_tool_cannot_judge_are_never_dropped() -> None:
    hurt = player("Hurt Back", "RB", 8.0, injury_status="Out")
    mystery = player("Mystery Wide", "WR", None)
    lineup = team_lineup([("RB", hurt), ("WR", STAR_WR)], [mystery])
    everyone = [*EVERYONE, hurt, mystery]

    analysis = analyze_trade(
        lineup,
        theirs(),
        Trade(("Star Wide",), ("Good Back", "Backup Back")),
        weeks(everyone),
        BEFORE,
        values=valued(*everyone),
        limits=Limits(roster=held(lineup)),
    )

    # Hurt Back is ruled out, Mystery Wide has no projection, and the rest were got.
    assert analysis.yours.drops == ()
    assert analysis.yours.undropped == 1


def test_a_player_whose_game_has_started_is_never_dropped() -> None:
    early = player("Early Wide", "WR", 3.0, kickoff=BEFORE - timedelta(hours=1))
    lineup = team_lineup([("RB", WEAK_RB), ("WR", STAR_WR)], [early, SPARE_WR])
    everyone = [*EVERYONE, early]

    analysis = analyze_trade(
        lineup,
        theirs(),
        Trade(("Star Wide",), ("Good Back", "Backup Back")),
        weeks(everyone),
        BEFORE,
        values=valued(*everyone),
        limits=Limits(roster=held(lineup)),
    )

    # Early Wide costs nothing on the bench, but his game has kicked off. Weak Back, behind
    # Good Back, costs nothing either.
    assert [drop.outlook for drop in analysis.yours.drops] == [WEAK_RB]


def test_a_full_roster_fills_a_spot_the_trade_frees_with_the_best_free_agent() -> None:
    lineup = team_lineup([("RB", WEAK_RB), ("WR", STAR_WR), ("FLEX", SPARE_WR)])
    wire = player("Wire Wide", "WR", 8.0)
    everyone = [*EVERYONE, wire]

    analysis = analyze_trade(
        lineup,
        theirs(),
        Trade(("Weak Back", "Spare Wide"), ("Good Back",)),
        weeks(everyone),
        BEFORE,
        values=valued(*everyone),
        limits=Limits(roster=held(lineup)),
        free_agents=["Wire Wide"],
    )

    yours = analysis.yours
    assert (yours.freed, yours.open_before) == (1, 0)
    (pickup,) = yours.adds
    assert pickup.player == wire
    assert pickup.drop is None
    # Good Back, Star Wide and Wire Wide, against Weak Back, Star Wide and Spare Wide.
    assert yours.gain == pytest.approx(5.0)


def test_a_freed_spot_with_no_free_agent_worth_adding_stays_open() -> None:
    lineup = team_lineup([("RB", WEAK_RB), ("WR", STAR_WR), ("FLEX", SPARE_WR)])
    scrub = player("Scrub Wide", "WR", None)

    analysis = analyze_trade(
        lineup,
        theirs(),
        Trade(("Weak Back", "Spare Wide"), ("Good Back",)),
        weeks([*EVERYONE, scrub]),
        BEFORE,
        values=valued(*EVERYONE),
        limits=Limits(roster=held(lineup)),
        free_agents=["Scrub Wide"],
    )

    assert (analysis.yours.freed, analysis.yours.adds) == (1, ())
    assert analysis.yours.gain == pytest.approx(-3.0)


def test_a_team_with_an_open_spot_already_gets_no_pickup_counted() -> None:
    lineup = team_lineup([("RB", WEAK_RB), ("WR", STAR_WR), ("FLEX", SPARE_WR)])
    wire = player("Wire Wide", "WR", 8.0)
    everyone = [*EVERYONE, wire]

    analysis = analyze_trade(
        lineup,
        theirs(),
        Trade(("Weak Back", "Spare Wide"), ("Good Back",)),
        weeks(everyone),
        BEFORE,
        values=valued(*everyone),
        limits=Limits(roster=held(lineup) + 1),
        free_agents=["Wire Wide"],
    )

    yours = analysis.yours
    assert (yours.freed, yours.open_before, yours.adds) == (1, 1, ())
    assert yours.gain == pytest.approx(-3.0)


def test_the_trade_counts_from_next_week_once_a_player_in_it_has_played() -> None:
    # Good Back is out this week only, which next week's outlook still lists.
    out = replace(GOOD_RB, injury_status="Out")
    first = [*(item for item in EVERYONE if item is not GOOD_RB), out]
    second = [later_week(item) for item in first]

    analysis = analyze_trade(
        ours(),
        theirs(),
        Trade(("Spare Wide",), ("Good Back",)),
        weeks(first, second),
        AFTER,
        values=valued(*EVERYONE),
        limits=ROOMY,
    )

    assert (analysis.played, analysis.weeks, analysis.this_week) == (WEEK, (WEEK + 1,), WEEK)
    (week,) = analysis.yours.weeks
    # His short absence covers this week, so he counts next week.
    assert (week.week, week.gain) == (WEEK + 1, pytest.approx(9.0))
    # Next week is a week ahead of this week's injury report, so its starters may miss it.
    # Before, Spare Wide fills in for Star Wide (losing 3) and nobody for Weak Back (5). After
    # it, Weak Back fills in for Good Back (losing 9) and nobody for Star Wide (15).
    # Missing with the one who fills in for him costs Star Wide 12 more before it, and Good
    # Back 5 more after it.
    cover = -0.055 * ((9 + 15) - (3 + 5)) + 0.055**2 * (12 - 5)
    assert week.cover == pytest.approx(cover)
    assert analysis.yours.gain == pytest.approx(9.0 + cover)


def test_with_no_week_left_to_count_the_trade_adds_nothing_this_season() -> None:
    lineup = ours()

    analysis = analyze_trade(
        lineup,
        theirs(),
        Trade(("Spare Wide",), ("Good Back", "Backup Back")),
        weeks(EVERYONE),
        AFTER,
        values=valued(*EVERYONE, later={"Weak Back": 40.0, "Star Wide": 30.0}),
        limits=Limits(roster=held(lineup)),
    )

    yours = analysis.yours
    assert (analysis.played, analysis.weeks, yours.weeks) == (WEEK, (), ())
    assert (yours.gain, yours.chance) == (0.0, pytest.approx(0.5))
    assert not yours.clear
    # Only what each is worth after this season is at stake: Star Wide is worth least then.
    assert [(drop.outlook, drop.later) for drop in yours.drops] == [(STAR_WR, 30.0)]
    assert yours.later == pytest.approx(-30.0)


def test_with_no_week_left_no_pickup_is_counted() -> None:
    lineup = team_lineup([("RB", WEAK_RB), ("WR", STAR_WR), ("FLEX", SPARE_WR)])
    wire = player("Wire Wide", "WR", 8.0)

    analysis = analyze_trade(
        lineup,
        theirs(),
        Trade(("Weak Back", "Spare Wide"), ("Good Back",)),
        weeks([*EVERYONE, wire]),
        AFTER,
        values=valued(*EVERYONE, wire),
        limits=Limits(roster=held(lineup)),
        free_agents=["Wire Wide"],
    )

    assert (analysis.yours.freed, analysis.yours.adds) == (1, ())


def test_a_dynasty_league_counts_what_the_players_are_worth_after_this_season() -> None:
    scrub = player("Young Wide", "WR", 2.0)
    later = {"Spare Wide": 15.0, "Young Wide": 90.0}

    analysis = analyze_trade(
        ours(),
        theirs([BACKUP_RB, scrub]),
        Trade(("Spare Wide",), ("Young Wide",)),
        weeks([*EVERYONE, scrub]),
        BEFORE,
        values=replace(valued(*EVERYONE, scrub, later=later), later_cap=4),
        limits=ROOMY,
    )

    assert (analysis.counts_later, analysis.later_cap) == (True, 4)
    yours, other = analysis.yours, analysis.theirs
    # Neither sits in a lineup, but Young Wide is worth 75 more after this season.
    assert (yours.gain, yours.later, yours.total) == (0.0, 75.0, 75.0)
    assert yours.verdict is Verdict.MAKE
    assert (other.later, other.verdict) == (-75.0, Verdict.DECLINE)


def test_the_later_cap_is_left_out_outside_a_dynasty_league() -> None:
    analysis = analyze_trade(
        ours(),
        theirs(),
        Trade(("Spare Wide",), ("Good Back",)),
        weeks(EVERYONE),
        BEFORE,
        values=replace(valued(*EVERYONE), later_cap=4),
        limits=ROOMY,
    )

    assert (analysis.counts_later, analysis.later_cap) == (False, None)


def test_a_player_without_an_outlook_is_shown_as_he_is_listed() -> None:
    analysis = analyze_trade(
        ours(),
        theirs(),
        Trade(("Spare Wide",), ("Good Back",)),
        weeks([item for item in EVERYONE if item is not SPARE_WR]),
        BEFORE,
        values=valued(*EVERYONE),
        limits=ROOMY,
    )

    (given,) = analysis.yours.gives
    assert given.outlook == PlayerOutlook("Spare Wide", "Spare Wide", "WR", "KC")


@pytest.mark.parametrize(
    ("gain", "chance", "later", "counts_later", "expected"),
    [
        (5.0, 0.8, 0.0, False, Verdict.MAKE),
        (5.0, 0.52, 0.0, False, Verdict.CLOSE),
        (-5.0, 0.2, 0.0, False, Verdict.DECLINE),
        (0.0, 0.5, LATER_MARGIN, True, Verdict.MAKE),
        (0.0, 0.5, LATER_MARGIN - 1, True, Verdict.CLOSE),
        (0.0, 0.5, -LATER_MARGIN, True, Verdict.DECLINE),
        # The points this season are clear, and outweigh what it costs after.
        (5.0, 0.8, -3.0, True, Verdict.MAKE),
        # Clear this season, but it costs more after it.
        (5.0, 0.8, -10.0, True, Verdict.CLOSE),
        (-5.0, 0.2, LATER_MARGIN + 5, True, Verdict.MAKE),
        (-5.0, 0.2, LATER_MARGIN + 4, True, Verdict.CLOSE),
        # Outside a dynasty league what it adds after this season is not counted.
        (0.0, 0.5, LATER_MARGIN, False, Verdict.CLOSE),
    ],
)
def test_the_verdict(
    gain: float, chance: float, later: float, counts_later: bool, expected: Verdict
) -> None:
    assert verdict(gain, chance, later, counts_later=counts_later) is expected


def test_a_player_got_goes_on_the_list_he_is_on_when_there_is_room() -> None:
    hurt, rookie = player("Hurt Back", "RB", None), player("New Wide", "WR", 4.0)
    other = replace(theirs(), reserve=(listed(hurt),), taxi=(listed(rookie),))

    after = traded(ours(), other, ["Spare Wide"], ["Hurt Back", "New Wide"], Limits(10, 1, 1))

    assert after.reserve == (listed(hurt),)
    assert after.taxi == (listed(rookie),)
    assert after.bench == ()


def test_a_player_got_goes_on_the_bench_when_his_list_is_full() -> None:
    hurt, rookie = player("Hurt Back", "RB", None), player("New Wide", "WR", 4.0)
    other = replace(theirs(), reserve=(listed(hurt),), taxi=(listed(rookie),))
    lineup = replace(ours(), reserve=(listed(WEAK_RB),))

    after = traded(lineup, other, ["Spare Wide"], ["Hurt Back", "New Wide"], Limits(10, 1, 0))

    assert after.bench == (listed(hurt), listed(rookie))
    assert after.reserve == (listed(WEAK_RB),)


def test_a_player_got_whom_the_team_already_starts_is_listed_once() -> None:
    # A team put together by hand may start a player the other team has. One from Sleeper
    # never does.
    listing = team_lineup([("RB", WEAK_RB), ("WR", STAR_WR), ("FLEX", GOOD_RB)], [SPARE_WR])
    clean = team_lineup([("RB", WEAK_RB), ("WR", STAR_WR), ("FLEX", None)], [SPARE_WR])

    after = traded(listing, theirs(), ["Spare Wide"], ["Good Back"], ROOMY)
    expected = traded(clean, theirs(), ["Spare Wide"], ["Good Back"], ROOMY)

    listed_ids = [item.player_id for item in members(after)]
    assert listed_ids == ["Weak Back", "Star Wide", "Good Back"]
    assert after.bench == (listed(GOOD_RB),)
    assert after == expected


@pytest.mark.usefixtures("moves_capped")
@pytest.mark.parametrize(
    ("roster", "open_before"),
    [
        # Every spot held by the clean team: a player counted twice after the trade would
        # need a drop.
        (3, 0),
        # One spot open before the trade: a player counted twice before it would leave none
        # open, and the trade would read as freeing one.
        (4, 1),
    ],
    ids=["full", "one-open"],
)
def test_a_trade_for_a_player_the_team_already_starts_is_judged_as_if_it_did_not(
    roster: int, open_before: int
) -> None:
    listing = team_lineup([("RB", WEAK_RB), ("WR", STAR_WR), ("FLEX", GOOD_RB)], [SPARE_WR])
    clean = team_lineup([("RB", WEAK_RB), ("WR", STAR_WR), ("FLEX", None)], [SPARE_WR])
    trade = Trade(("Spare Wide",), ("Good Back",))
    limits = Limits(roster=roster)

    found = analyze_trade(
        listing, theirs(), trade, weeks(EVERYONE), BEFORE, values=valued(*EVERYONE), limits=limits
    )
    expected = analyze_trade(
        clean, theirs(), trade, weeks(EVERYONE), BEFORE, values=valued(*EVERYONE), limits=limits
    )

    assert found == expected
    # Good Back starts in place of Spare Wide: 14 points against 12.
    yours = found.yours
    assert yours.gain == pytest.approx(2.0)
    assert (yours.drops, yours.undropped, yours.freed, yours.open_before) == ((), 0, 0, open_before)


def test_a_player_given_away_leaves_whatever_list_he_is_on() -> None:
    lineup = replace(ours(), reserve=(listed(BACKUP_RB),), taxi=(listed(THEIR_WR),))

    after = traded(lineup, theirs(), ["Weak Back", "Backup Back", "Their Wide"], [], ROOMY)

    assert after.starters[0].player is None
    assert (after.reserve, after.taxi) == ((), ())
    assert held(after) == 2


def test_members_are_every_player_on_every_list() -> None:
    lineup = replace(
        team_lineup([("RB", WEAK_RB), ("WR", None)], [SPARE_WR]),
        reserve=(listed(BACKUP_RB),),
        taxi=(listed(THEIR_WR),),
    )

    assert [item.player_id for item in members(lineup)] == [
        "Weak Back",
        "Spare Wide",
        "Backup Back",
        "Their Wide",
    ]
    assert held(lineup) == 2


@pytest.mark.parametrize(
    ("settings", "limits"),
    [({"reserve_slots": 2, "taxi_slots": 3}, Limits(4, 2, 3)), ({}, Limits(4, 0, 0))],
)
def test_the_limits_come_from_the_league(settings: dict[str, int], limits: Limits) -> None:
    league = League.model_validate(
        {
            "league_id": "1",
            "name": "Synthetic",
            "season": "2026",
            "roster_positions": ["QB", "RB", "BN", "BN"],
            "settings": settings,
        }
    )

    assert Limits.of(league) == limits


@pytest.mark.parametrize(
    ("trade", "message"),
    [
        (Trade((), ("Good Back",)), "a trade needs a player or a pick on each side"),
        (Trade(("Good Back",), ("Good Back",)), "a player named is not on yours"),
        (Trade(("Spare Wide",), ("Spare Wide",)), "a player named is not on theirs"),
        (Trade(("Spare Wide", "Spare Wide"), ("Good Back",)), "named more than once"),
        (Trade(("Spare Wide",), (), get_picks=(FIRST,)), "worth something only after this season"),
        (Trade((), (), give_picks=(FIRST,)), "a trade needs a player or a pick on each side"),
    ],
)
def test_a_trade_must_name_what_each_team_has(trade: Trade, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        analyze_trade(
            ours(), theirs(), trade, weeks(EVERYONE), BEFORE, values=valued(), limits=ROOMY
        )


def test_a_trade_needs_at_least_one_week() -> None:
    with pytest.raises(ValueError, match="at least one week"):
        analyze_trade(
            ours(),
            theirs(),
            Trade(("Spare Wide",), ("Good Back",)),
            [],
            BEFORE,
            values=valued(),
            limits=ROOMY,
        )


def players() -> dict[str, Player]:
    def made(player_id: str, name: str, position: str, team: str) -> Player:
        return Player(player_id=player_id, full_name=name, position=position, team=team)

    return {
        "1": made("1", "Rush Carrier", "RB", "DAL"),
        "2": made("2", "Rush Runner", "RB", "SEA"),
        "3": made("3", "Sam Signal", "QB", "BUF"),
        "4": made("4", "Sam Signalman", "QB", "NYJ"),
    }


@pytest.mark.parametrize(
    ("wanted", "found"),
    [
        ("1", "1"),
        ("rush carrier", "1"),
        ("  Rush Carrier ", "1"),
        ("carr", "1"),
        # A full name is taken over a longer one it is part of.
        ("Sam Signal", "3"),
        ("signalman", "4"),
        # An id Sleeper has no player for is named by its id.
        ("9", "9"),
    ],
)
def test_a_player_is_found_by_id_or_name(wanted: str, found: str) -> None:
    assert find_player(wanted, ["1", "2", "3", "4", "9"], players(), "on your team") == found


def named(*names: str) -> dict[str, Player]:
    """A player of each name, by an id counted from 1."""
    return {
        str(number): Player(player_id=str(number), full_name=name)
        for number, name in enumerate(names, 1)
    }


@pytest.mark.parametrize(
    ("wanted", "found"),
    [
        ("Jose Sample", "1"),
        ("JOSE", "1"),
        ("DK Madeup", "2"),
        ("D.K Madeup Jr.", "2"),
        ("Soren", "3"),
        ("Oexample Smith", "4"),
    ],
)
def test_a_player_is_found_without_his_accents_stops_or_dashes(wanted: str, found: str) -> None:
    roster = named("José Sample", "D.K. Madeup", "Sam Søren", "Pat O'Example-Smith")

    assert find_player(wanted, roster, roster, "on your team") == found


def test_a_name_written_as_it_is_typed_goes_before_one_that_differs_by_an_accent() -> None:
    roster = named("Sam Osman", "Sam O'Sample", "José Other", "Jose Sample")

    assert find_player("o's", roster, roster, "on your team") == "2"
    assert find_player("Jose", roster, roster, "on your team") == "4"


@pytest.mark.parametrize("wanted", ["Jose", "Jose Shooter III"])
def test_a_name_without_its_accent_that_fits_a_father_and_his_son_lists_both(wanted: str) -> None:
    roster = named("José Shooter", "José Shooter II", "Sam Sample")

    with pytest.raises(TradeError) as error:
        find_player(wanted, roster, roster, "on your team")

    assert str(error.value) == (
        f"'{wanted}' matches more than one player on your team: José Shooter; José Shooter II. "
        "Give more of the name, or the player's Sleeper id."
    )


@pytest.mark.parametrize(
    ("wanted", "found"),
    [
        ("Hall", "1"),
        ("Example", "3"),
        # Written just so after a dash, it goes before one that differs by an accent.
        ("Other", "4"),
    ],
)
def test_a_part_of_a_name_begins_where_a_word_of_it_does(wanted: str, found: str) -> None:
    roster = named(
        "Kim Hall", "Marshall Counterexample", "Ann Sample-Example", "Pat Sample-Other", "Sam Óther"
    )

    assert find_player(wanted, roster, roster, "on your team") == found


@pytest.mark.parametrize("nicknamed", ['Sam "Ace" Sample', "Sam (Ace) Sample"])
def test_a_nickname_in_quotes_or_brackets_begins_a_word(nicknamed: str) -> None:
    roster = named(nicknamed, "Ace Other")

    with pytest.raises(TradeError, match=r"^'Ace' matches more than one player here: "):
        find_player("Ace", roster, roster, "here")


@pytest.mark.parametrize("wanted", ["Ann Sample", "Ample", "J. Sample", "Brien"])
def test_what_begins_inside_a_word_of_a_name_matches_nobody(wanted: str) -> None:
    roster = named("Joann Sample", "A.J. Sample", "Pat O'Brien")

    with pytest.raises(TradeError, match=f"^No player on your team matches '{wanted}'\\.$"):
        find_player(wanted, roster, roster, "on your team")


def test_a_name_that_matches_nobody_is_an_error() -> None:
    with pytest.raises(TradeError, match=r"^No player on your team matches 'Nobody'\.$"):
        find_player("Nobody", ["1", "2"], players(), "on your team")


def test_an_empty_name_matches_nobody() -> None:
    with pytest.raises(TradeError, match="No player"):
        find_player(" ", ["1", "2"], players(), "on your team")


def test_a_name_that_matches_several_players_lists_them() -> None:
    with pytest.raises(TradeError) as error:
        find_player("rush", ["1", "2", "3"], players(), "here")

    assert str(error.value) == (
        "'rush' matches more than one player here: Rush Carrier (RB, DAL); Rush Runner (RB, "
        "SEA). Give more of the name, or the player's Sleeper id."
    )


def test_players_without_details_are_listed_by_name_or_id() -> None:
    found = {"5": Player(player_id="5", full_name="Same Name"), "6": Player(player_id="6")}

    with pytest.raises(TradeError) as error:
        find_player("same", ["5", "6", "same7"], found, "here")

    assert "Same Name; same7." in str(error.value)


def after(
    *outlooks: PlayerOutlook, later: Mapping[str, float], cap: int | None = None
) -> LeagueValues:
    """Values with no week of the season left: only what `later` gives each player counts."""
    values = tuple(
        PlayerValue(item, 0.0, 0, 0.0, item.points or 0.0, later=later.get(item.player_id))
        for item in outlooks
    )
    return LeagueValues((), 2, values, {}, True, cap, Ended(2026, 18))


# What everyone in the two teams is worth in the seasons to come.
LATER = {
    "Weak Back": 40.0,
    "Star Wide": 90.0,
    "Spare Wide": 60.0,
    "Good Back": 130.0,
    "Their Wide": 10.0,
    "Backup Back": 5.0,
}


def test_after_the_season_a_trade_is_what_the_players_are_worth_in_the_ones_to_come() -> None:
    analysis = analyze_trade(
        ours(),
        theirs(),
        Trade(("Spare Wide",), ("Good Back",)),
        (),
        AFTER,
        values=after(*EVERYONE, later=LATER, cap=3),
        limits=ROOMY,
        free_agents=["Their Wide"],
    )

    assert (analysis.weeks, analysis.played, analysis.ended) == ((), None, Ended(2026, 18))
    assert (analysis.counts_later, analysis.later_cap) == (True, 3)
    yours, other = analysis.yours, analysis.theirs
    # Good Back would win the running back slot from Weak Back, but no lineup is looked at.
    assert (yours.gain, yours.later, yours.verdict) == (0.0, 70.0, Verdict.MAKE)
    assert (other.gain, other.later, other.verdict) == (0.0, -70.0, Verdict.DECLINE)
    assert yours.weeks == ()
    assert [item.outlook for item in yours.gets] == [GOOD_RB]


@pytest.mark.parametrize(
    ("worth", "verdict"),
    [
        (60.0 + LATER_MARGIN, Verdict.MAKE),
        (60.0 + LATER_MARGIN - 0.1, Verdict.CLOSE),
        (60.0 - LATER_MARGIN + 0.1, Verdict.CLOSE),
        (60.0 - LATER_MARGIN, Verdict.DECLINE),
    ],
)
def test_after_the_season_the_margin_decides(worth: float, verdict: Verdict) -> None:
    analysis = analyze_trade(
        ours(),
        theirs(),
        Trade(("Spare Wide",), ("Good Back",)),
        (),
        AFTER,
        values=after(*EVERYONE, later=LATER | {"Good Back": worth}),
        limits=ROOMY,
    )

    assert analysis.yours.verdict is verdict


def test_after_the_season_a_full_team_drops_the_player_worth_least() -> None:
    lineup = ours()

    analysis = analyze_trade(
        lineup,
        theirs(),
        Trade(("Spare Wide",), ("Good Back", "Backup Back")),
        (),
        AFTER,
        values=after(*EVERYONE, later=LATER),
        limits=Limits(roster=held(lineup)),
    )

    yours, other = analysis.yours, analysis.theirs
    assert [(drop.outlook, drop.cost, drop.later) for drop in yours.drops] == [(WEAK_RB, 0.0, 40.0)]
    # Good Back's 130 and Backup Back's 5 for Spare Wide's 60, less the 40 dropped.
    assert yours.later == pytest.approx(35.0)
    # The other team has a spot open, which nobody is picked up for.
    assert (other.freed, other.adds) == (1, ())


def test_after_the_season_a_player_with_no_value_is_never_the_drop() -> None:
    """A rookie who has yet to play is worth something nobody here can tell."""
    rookie = player("Rookie Wide", "WR", None)
    lineup = ours([SPARE_WR, rookie])

    analysis = analyze_trade(
        lineup,
        theirs(),
        Trade(("Spare Wide",), ("Good Back", "Backup Back")),
        (),
        AFTER,
        values=after(*EVERYONE, later=LATER),
        limits=Limits(roster=held(lineup)),
    )

    assert [drop.outlook for drop in analysis.yours.drops] == [WEAK_RB]


def test_after_the_season_a_player_whose_age_is_not_known_is_never_the_drop() -> None:
    """He scores, but with no age he has no value in the seasons to come."""
    lineup = ours()
    known = {name: worth for name, worth in LATER.items() if name != "Weak Back"}

    analysis = analyze_trade(
        lineup,
        theirs(),
        Trade(("Spare Wide",), ("Good Back", "Backup Back")),
        (),
        AFTER,
        values=after(*EVERYONE, later=known),
        limits=Limits(roster=held(lineup)),
    )

    # Star Wide is worth 90, and is the only other player on the team who is valued.
    assert [drop.outlook.name for drop in analysis.yours.drops] == ["Star Wide"]


def test_after_the_season_a_player_with_no_value_can_be_traded() -> None:
    rookie = player("Rookie Wide", "WR", None)

    analysis = analyze_trade(
        ours([SPARE_WR, rookie]),
        theirs(),
        Trade(("Rookie Wide",), ("Good Back",)),
        (),
        AFTER,
        values=after(*EVERYONE, later=LATER),
        limits=ROOMY,
    )

    (given,) = analysis.yours.gives
    assert (given.outlook.name, given.value) == ("Rookie Wide", None)
    assert analysis.yours.later == pytest.approx(130.0)


def test_players_worth_the_same_are_dropped_by_their_points_a_game() -> None:
    lineup = ours()
    worthless = LATER | {"Weak Back": 0.0, "Star Wide": 0.0}

    analysis = analyze_trade(
        lineup,
        theirs(),
        Trade(("Spare Wide",), ("Good Back", "Backup Back")),
        (),
        AFTER,
        values=after(*EVERYONE, later=worthless),
        limits=Limits(roster=held(lineup)),
    )

    # Star Wide scores 15 a game and Weak Back 5.
    assert [drop.outlook for drop in analysis.yours.drops] == [WEAK_RB]


def test_a_player_for_a_pick_leaves_a_spot_that_goes_to_a_free_agent() -> None:
    """The pick takes no spot and joins no lineup, and counts only after this season."""
    wire = player("Wire Wide", "WR", 13.0)
    lineup = ours([])

    analysis = analyze_trade(
        lineup,
        theirs([]),
        Trade(("Star Wide",), (), get_picks=(FIRST,)),
        weeks([*EVERYONE, wire]),
        BEFORE,
        values=valued(*EVERYONE, wire, later={"Star Wide": 20.0, "Wire Wide": 4.0}),
        limits=Limits(roster=held(lineup)),
        free_agents=["Wire Wide"],
    )

    yours, other = analysis.yours, analysis.theirs
    assert (yours.freed, yours.open_before) == (1, 0)
    assert [target.player for target in yours.adds] == [wire]
    # Wire Wide's 13 points for Star Wide's 15, and his 4 and the pick's 156 for the 20.
    assert yours.gain == pytest.approx(-2.0)
    assert yours.later == pytest.approx(140.0)
    assert yours.verdict is Verdict.MAKE
    assert (yours.gives_picks, yours.gets_picks, yours.picks) == ((), (FIRST,), (FIRST,))
    # The other team gives no player for the one it gets, and has to make room for him.
    assert (other.gives_picks, other.gets_picks) == ((FIRST,), ())
    assert [drop.outlook for drop in other.drops] == [THEIR_WR]
    assert other.later == pytest.approx(20.0 - 156.0)


def test_a_pick_for_a_player_changes_no_lineup_of_the_team_that_gives_it() -> None:
    without, beside = (
        analyze_trade(
            ours(),
            theirs(),
            Trade(("Spare Wide",), ("Good Back",), give_picks=picks),
            weeks(EVERYONE),
            BEFORE,
            values=valued(*EVERYONE, later={}),
            limits=ROOMY,
        )
        for picks in ((), (FIRST, THIRD))
    )

    for one, other in ((without.yours, beside.yours), (without.theirs, beside.theirs)):
        assert (one.gain, one.chance, one.weeks) == (other.gain, other.chance, other.weeks)
        assert (one.drops, one.adds, one.freed) == (other.drops, other.adds, other.freed)
    assert (without.yours.later, without.theirs.later) == (0.0, 0.0)
    assert (beside.yours.later, beside.theirs.later) == (-158.0, 158.0)


@pytest.mark.parametrize("over", [False, True])
def test_a_trade_of_picks_alone_is_what_they_differ_by(over: bool) -> None:
    """In season and after it. A full roster has nobody to drop for a pick."""
    lineup = ours()

    analysis = analyze_trade(
        lineup,
        theirs(),
        Trade((), (), give_picks=(THIRD,), get_picks=(FIRST,)),
        () if over else weeks(EVERYONE),
        AFTER if over else BEFORE,
        values=after(*EVERYONE, later=LATER) if over else valued(*EVERYONE, later=LATER),
        limits=Limits(roster=held(lineup)),
        free_agents=["Nobody"],
    )

    yours, other = analysis.yours, analysis.theirs
    assert (yours.gain, yours.later, yours.verdict) == (0.0, 154.0, Verdict.MAKE)
    assert (other.gain, other.later, other.verdict) == (0.0, -154.0, Verdict.DECLINE)
    assert (yours.drops, yours.adds, yours.freed, yours.gives, yours.gets) == ((), (), 0, (), ())


def test_after_the_season_a_pick_makes_up_what_a_player_is_worth_less() -> None:
    analysis = analyze_trade(
        ours(),
        theirs(),
        Trade(("Spare Wide",), ("Their Wide",), get_picks=(FIRST,)),
        (),
        AFTER,
        values=after(*EVERYONE, later=LATER | {"Spare Wide": 160.0}),
        limits=ROOMY,
    )

    # Their Wide's 10 and the pick's 156 for Spare Wide's 160: not the 60 a trade needs.
    assert analysis.yours.later == pytest.approx(6.0)
    assert analysis.yours.verdict is Verdict.CLOSE


def test_a_freed_spot_s_pickup_counts_cover_from_this_week_s_injury_report() -> None:
    lineup = team_lineup([("RB", WEAK_RB), ("WR", STAR_WR), ("FLEX", SPARE_WR)])
    wire = player("Wire Wide", "WR", 8.0)
    first = [*EVERYONE, wire]
    second = [later_week(item) for item in first]

    analysis = analyze_trade(
        lineup,
        theirs(),
        Trade(("Weak Back", "Spare Wide"), ("Good Back",)),
        weeks(first, second),
        AFTER,
        values=valued(*first),
        limits=Limits(roster=held(lineup)),
        free_agents=["Wire Wide"],
    )

    assert analysis.weeks == (WEEK + 1,)
    (pickup,) = analysis.yours.adds
    (week,) = pickup.weeks
    # Next week is a week ahead of the injury report, so Wire Wide's own chance of missing
    # it counts: he starts at the flex, and nobody would fill in for him.
    assert week.week == WEEK + 1
    assert week.cover == pytest.approx(-0.055 * 8.0)


# In a league that cuts a team each week, each team's weeks after the next cut's count at its
# own chance to still be in then, which `analyze_trade` takes by week as `weights`.

Weights = tuple[Mapping[int, float], Mapping[int, float]]


def on_a_bye(outlook: PlayerOutlook) -> PlayerOutlook:
    """The player in a week his team does not play, as the projector describes him."""
    return replace(outlook, points=None, spread=None, kickoff=None, games=0, bye=True)


def test_each_team_s_weeks_count_at_its_own_weights() -> None:
    outlooks = weeks(EVERYONE, [later_week(item) for item in EVERYONE])

    def analysis(weights: Weights | None = None) -> TradeAnalysis:
        return analyze_trade(
            ours(),
            theirs(),
            Trade(("Spare Wide",), ("Good Back",)),
            outlooks,
            BEFORE,
            values=valued(*EVERYONE),
            limits=ROOMY,
            weights=weights,
        )

    plain, weighted = analysis(), analysis(({16: 0.5}, {16: 0.25}))

    assert weighted.weights == ({16: 0.5}, {16: 0.25})
    for side, whole, weight in (
        (weighted.yours, plain.yours, 0.5),
        (weighted.theirs, plain.theirs, 0.25),
    ):
        first, later = whole.weeks
        assert later.gain != 0
        assert [week.weight for week in side.weeks] == [1.0, weight]
        assert side.gain == pytest.approx(
            first.gain + first.cover + weight * (later.gain + later.cover)
        )
        assert side.cover == pytest.approx(weight * later.cover)
        spread = math.sqrt(first.variance + weight**2 * later.variance)
        assert side.chance == pytest.approx(chance_to_outscore(side.gain, spread, 0.0, 0.0))


def test_a_team_over_its_roster_limit_drops_the_player_who_costs_least_at_its_weights() -> None:
    """Week 15 the starting defense is on a bye and the backup defense starts, and week 16 the
    starting kicker is and the backup kicker does. Dropping the backup defense costs 5 in week
    15, and the backup kicker about 6 in week 16, less his own chance of missing it."""
    defense, spare_defense = player("Top Defense", "DEF", 12.0), player("Spare Defense", "DEF", 5.0)
    kicker, spare_kicker = player("Top Kicker", "K", 12.0), player("Spare Kicker", "K", 6.0)
    end = player("Spare End", "TE", 4.0)
    ends = [player("Their End", "TE", 3.0), player("Other End", "TE", 2.0)]
    lineup = team_lineup([("DEF", defense), ("K", kicker)], [spare_defense, spare_kicker, end])
    first = [on_a_bye(defense), kicker, spare_defense, spare_kicker, end, *ends]
    second = [later_week(item) for item in (defense, spare_defense, spare_kicker, end, *ends)]
    outlooks = weeks(first, [*second, on_a_bye(later_week(kicker))])

    def drops(weights: Weights | None = None) -> list[PlayerOutlook]:
        analysis = analyze_trade(
            lineup,
            theirs([BACKUP_RB, *ends]),
            Trade(("Spare End",), ("Their End", "Other End")),
            outlooks,
            BEFORE,
            values=valued(defense, kicker, spare_defense, spare_kicker, end, *ends),
            limits=Limits(roster=held(lineup)),
            weights=weights,
        )
        found = analysis.yours.drops
        assert len(found) == 1
        if weights is not None:
            assert found[0].cost == pytest.approx(0.5 * 6.0 * (1 - miss_chance(1, "K")))
        return [drop.outlook for drop in found]

    assert drops() == [spare_defense]
    assert drops(({16: 0.5}, {})) == [spare_kicker]


def test_among_drops_who_cost_nothing_the_one_with_the_fewest_points_at_its_weights_goes() -> None:
    # A defense always plays, so neither bench defense covers for the starter. Able is
    # projected for 7 over the two weeks and Depth for 6, but at a fifth of week 16 Able
    # counts 2.2 and Depth 3.6.
    defense = player("Top Defense", "DEF", 8.0)
    able, depth = player("Able", "DEF", 1.0), player("Depth", "DEF", 3.0)
    end = player("Spare End", "TE", 4.0)
    ends = [player("Their End", "TE", 3.0), player("Other End", "TE", 2.0)]
    lineup = team_lineup([("DEF", defense)], [able, depth, end])
    first = [defense, able, depth, end, *ends]
    second = [later_week(item) for item in first]
    second[1] = replace(second[1], points=6.0)

    def drops(weights: Weights | None = None) -> list[PlayerOutlook]:
        analysis = analyze_trade(
            lineup,
            theirs([BACKUP_RB, *ends]),
            Trade(("Spare End",), ("Their End", "Other End")),
            weeks(first, second),
            BEFORE,
            values=valued(*first),
            limits=Limits(roster=held(lineup)),
            weights=weights,
        )
        return [drop.outlook for drop in analysis.yours.drops]

    assert drops() == [depth]
    assert drops(({16: 0.2}, {})) == [able]


def test_a_spot_the_trade_frees_goes_to_a_pickup_counted_at_the_team_s_weights() -> None:
    lineup = team_lineup([("RB", WEAK_RB), ("WR", STAR_WR), ("FLEX", SPARE_WR)])
    wire = player("Wire Wide", "WR", 8.0)
    first = [*EVERYONE, wire]

    analysis = analyze_trade(
        lineup,
        theirs(),
        Trade(("Weak Back", "Spare Wide"), ("Good Back",)),
        weeks(first, [later_week(item) for item in first]),
        BEFORE,
        values=valued(*first),
        limits=Limits(roster=held(lineup)),
        free_agents=["Wire Wide"],
        weights=({16: 0.5}, {}),
    )

    (pickup,) = analysis.yours.adds
    assert [week.weight for week in pickup.weeks] == [1.0, 0.5]
    this, later = pickup.weeks
    assert pickup.gain == pytest.approx(this.gain + this.cover + 0.5 * (later.gain + later.cover))


# While a league's season goes on, a week that cannot bring a team first, second or third place
# counts nothing for it (`idle`), and nothing but the seasons to come does once none is left.

OUT = Ended(2026, WEEK, Out.PLACES)


def two_weeks() -> list[WeekOutlooks]:
    return weeks(EVERYONE, [later_week(item) for item in EVERYONE])


def for_good_back(lineup: TeamLineup | None = None, **options: Any) -> TradeAnalysis:
    """Spare Wide for Good Back, over two weeks unless `options` says so."""
    chosen: dict[str, Any] = {
        "weeks": two_weeks(),
        "now": BEFORE,
        "values": valued(*EVERYONE),
        "limits": ROOMY,
    } | options
    trade = Trade(("Spare Wide",), ("Good Back",))
    return analyze_trade(lineup or ours(), theirs(), trade, **chosen)


def test_a_week_counts_only_for_the_team_it_can_still_bring_a_place() -> None:
    plain, found = for_good_back(), for_good_back(idle=((WEEK,), ()))

    assert found.weeks == plain.weeks == (WEEK, WEEK + 1)
    assert (found.yours.idle, found.theirs.idle) == ((WEEK,), ())
    _, later = plain.yours.weeks
    # The week left is as far from this week's injury report as it was.
    assert found.yours.weeks == (later,)
    assert found.yours.gain == pytest.approx(later.gain + later.cover)
    assert found.theirs == plain.theirs


def test_a_week_that_counts_for_neither_team_is_not_among_the_trade_s_weeks() -> None:
    found = for_good_back(idle=((WEEK,), (WEEK,)))

    assert (found.weeks, found.played, found.this_week) == ((WEEK + 1,), None, WEEK)
    assert found.ended is None


@pytest.mark.parametrize(
    ("idle", "played", "said"),
    [
        # It would have counted for one of them, so the player who has played is why it does not.
        (((WEEK,), ()), WEEK, ((), ())),
        (((WEEK,), (WEEK,)), None, ((WEEK,), (WEEK,))),
    ],
)
def test_a_week_left_out_for_a_player_who_has_played_is_not_put_down_to_a_bye(
    idle: tuple[tuple[int, ...], tuple[int, ...]],
    played: int | None,
    said: tuple[tuple[int, ...], tuple[int, ...]],
) -> None:
    found = for_good_back(now=AFTER, idle=idle)

    assert (found.weeks, found.played) == ((WEEK + 1,), played)
    assert (found.yours.idle, found.theirs.idle) == said


def test_a_drop_in_an_idle_week_goes_by_this_week_s_injuries_and_games() -> None:
    # Before week 16, which counts, two of the bench can be nobody's drop: one has played this
    # week and the other is out.
    early = player("Early Wide", "WR", 1.0, kickoff=BEFORE - timedelta(hours=1))
    hurt = player("Hurt Wide", "WR", 2.0, injury_status="Out")
    lineup = ours([SPARE_WR, early, hurt])
    first = [*EVERYONE, early, hurt]
    outlooks = weeks(first, [later_week(item) for item in first])

    found = analyze_trade(
        lineup,
        theirs(),
        Trade(("Spare Wide",), ("Good Back", "Backup Back")),
        outlooks,
        BEFORE,
        values=valued(*first),
        limits=Limits(roster=held(lineup)),
        idle=((WEEK,), ()),
    )

    assert [drop.outlook for drop in found.yours.drops] == [WEAK_RB]


def test_a_freed_spot_s_pickup_counts_the_weeks_that_count_for_the_team() -> None:
    lineup = team_lineup([("RB", WEAK_RB), ("WR", STAR_WR), ("FLEX", SPARE_WR)])
    # He has no projection after this week.
    brief, wire = player("Brief Wide", "WR", 11.0), player("Wire Wide", "WR", 8.0)
    first = [*EVERYONE, brief, wire]
    second = [later_week(item) for item in first if item is not brief]

    def pickup(idle: tuple[int, ...]) -> list[str]:
        found = analyze_trade(
            lineup,
            theirs(),
            Trade(("Weak Back", "Spare Wide"), ("Good Back",)),
            weeks(first, second),
            BEFORE,
            values=valued(*first),
            limits=Limits(roster=held(lineup)),
            free_agents=["Brief Wide", "Wire Wide"],
            idle=(idle, ()),
        )
        return [target.player.name for target in found.yours.adds]

    both, later = pickup(()), pickup((WEEK,))

    assert (both, later) == (["Wire Wide"], ["Wire Wide"])
    this = pickup((WEEK + 1,))
    assert this == ["Brief Wide"]


def out_of_it(**later: float) -> LeagueValues:
    """The values of a dynasty team with no week left that counts."""
    worth = LATER | {name.replace("_", " "): value for name, value in later.items()}
    return later_alone(valued(*EVERYONE, later=worth), OUT)


def test_a_dynasty_team_that_is_out_counts_the_seasons_to_come_alone() -> None:
    plain = for_good_back(values=valued(*EVERYONE, later=LATER))

    yours_out = for_good_back(values=out_of_it())
    theirs_out = for_good_back(values=valued(*EVERYONE, later=LATER), their_end=OUT)
    both = for_good_back(values=out_of_it(), their_end=OUT)

    out = yours_out.yours
    assert (out.weeks, out.gain, out.later, out.verdict) == ((), 0.0, 70.0, Verdict.MAKE)
    assert (out.ended, out.idle) == (OUT, ())
    # The other team's side is the same as with both teams in it, but for the values shown, which
    # are yours.
    before, after = plain.theirs, yours_out.theirs
    same = replace(after, gives=before.gives, gets=before.gets)
    assert same == before
    assert yours_out.weeks == plain.weeks
    assert theirs_out.yours == plain.yours
    other = theirs_out.theirs
    assert (other.weeks, other.later, other.verdict) == ((), -70.0, Verdict.DECLINE)
    assert (yours_out.ended, theirs_out.ended, both.ended) == (None, None, OUT)
    assert (both.weeks, both.yours) == ((), out)
    assert (both.theirs.later, both.theirs.verdict) == (other.later, other.verdict)


def test_a_team_that_is_out_never_drops_a_player_who_has_played_this_week() -> None:
    early = player("Early Wide", "WR", 1.0, kickoff=BEFORE - timedelta(hours=1))
    lineup = ours([SPARE_WR, early])
    everyone = [*EVERYONE, early]

    def drops(ended: Ended) -> list[PlayerOutlook]:
        values = valued(*everyone, later=LATER | {"Early Wide": 1.0})
        found = analyze_trade(
            lineup,
            theirs(),
            Trade(("Spare Wide",), ("Good Back", "Backup Back")),
            [] if ended.out is None else weeks(everyone),
            BEFORE,
            values=later_alone(values, ended),
            limits=Limits(roster=held(lineup)),
        )
        return [drop.outlook for drop in found.yours.drops]

    going_on, over = drops(OUT), drops(Ended(2026, 18))

    assert going_on == [WEAK_RB]
    # Once the season is over nobody is playing.
    assert over == [early]


def test_a_spot_that_a_trade_frees_counts_for_nothing_for_a_team_that_is_out() -> None:
    lineup = team_lineup([("RB", WEAK_RB), ("WR", STAR_WR), ("FLEX", SPARE_WR)])
    wire = player("Wire Wide", "WR", 20.0)
    everyone = [*EVERYONE, wire]
    values = valued(*everyone, later=LATER | {"Wire Wide": 500.0})

    found = analyze_trade(
        lineup,
        theirs(),
        Trade(("Weak Back", "Spare Wide"), ("Good Back",)),
        weeks(everyone),
        BEFORE,
        values=later_alone(values, OUT),
        limits=Limits(roster=held(lineup)),
        free_agents=["Wire Wide"],
    )

    yours = found.yours
    assert (yours.freed, yours.adds, yours.later) == (1, (), 30.0)


def test_nothing_counts_for_a_team_that_is_out_outside_a_dynasty_league() -> None:
    plain = for_good_back()
    lineup = ours()

    found = for_good_back(their_end=OUT, limits=Limits(roster=held(lineup) - 1))

    other = found.theirs
    assert (found.yours.gives, found.counts_later) == (plain.yours.gives, False)
    assert (other.gives, other.gets) == (plain.theirs.gives, plain.theirs.gets)
    assert (other.weeks, other.gain, other.later) == ((), 0.0, 0.0)
    assert (other.drops, other.undropped, other.verdict) == ((), 0, Verdict.CLOSE)
    assert other.ended == OUT


def test_a_trade_for_your_team_needs_something_that_counts() -> None:
    values = later_alone(valued(*EVERYONE), OUT)

    with pytest.raises(ValueError, match="something to count for your team"):
        for_good_back(values=values)
