import itertools
import random
from dataclasses import replace
from datetime import timedelta
from typing import Any

import pytest

from sportstools.lineup import advice as advice_module
from sportstools.lineup.advice import (
    Advice,
    Status,
    advise,
    best_starters,
    best_starters_absent,
    best_starters_without,
    classify,
)
from sportstools.lineup.confidence import chance_to_outscore
from sportstools.projections.outlook import PlayerOutlook
from sportstools.sleeper.lineup import LineupPlayer, LineupSlot, TeamLineup
from sportstools.sleeper.models import RosterSlots
from tests.lineup.builders import (
    AFTER,
    BEFORE,
    KICKOFF,
    Starters,
    player,
    recommend,
    team_lineup,
)

SHAPE = ("QB", "RB", "RB", "WR", "WR", "TE", "FLEX", "SUPER_FLEX")
POSITIONS = ("QB", "RB", "WR", "TE")


def started(advice: Advice) -> list[tuple[str, str | None]]:
    return [(call.slot, call.player.name if call.player else None) for call in advice.calls]


def test_the_best_lineup_is_left_alone() -> None:
    advice = recommend(
        [("QB", player("Passer", "QB", 20.0)), ("RB", player("Runner", "RB", 12.0))],
        [player("Backup", "RB", 8.0)],
    )

    assert started(advice) == [("QB", "Passer"), ("RB", "Runner")]
    assert advice.changes == ()
    assert advice.moves == ()
    assert not any(call.changed for call in advice.calls)
    assert advice.current_points == advice.recommended_points == pytest.approx(32.0)
    assert advice.gain == 0.0


def test_a_better_bench_player_is_started() -> None:
    runner, backup = player("Runner", "RB", 8.0), player("Backup", "RB", 12.5)

    advice = recommend([("RB", runner)], [backup])

    (call,) = advice.calls
    assert (call.player, call.was, call.changed) == (backup, runner, True)
    assert call.reasons[0] == "Replaces Runner, who is projected for 8.0 points."
    (change,) = advice.changes
    assert (change.slot, change.start, change.sit) == ("RB", backup, runner)
    assert change.gain == pytest.approx(4.5)
    assert (advice.current_points, advice.recommended_points) == (8.0, 12.5)
    assert advice.gain == pytest.approx(4.5)


def test_flex_and_superflex_take_the_best_players_left() -> None:
    advice = recommend(
        [
            ("QB", player("Passer", "QB", 20.0)),
            ("RB", player("Runner", "RB", 14.0)),
            ("WR", player("Catcher", "WR", 13.0)),
            ("FLEX", None),
            ("SUPER_FLEX", None),
        ],
        [
            player("Second Passer", "QB", 16.0),
            player("Tight End", "TE", 9.0),
            player("Second Runner", "RB", 11.0),
            player("Kicker", "K", 12.0),
        ],
    )

    # A quarterback fits the superflex slot but not the flex, and a kicker fits neither.
    assert started(advice)[3:] == [("FLEX", "Second Runner"), ("SUPER_FLEX", "Second Passer")]
    assert [call.player.name for call in advice.bench] == ["Tight End", "Kicker"]
    assert [change.gain for change in advice.changes] == [11.0, 16.0]


def test_a_starter_moves_slot_to_make_room() -> None:
    first, second = player("First", "WR", 10.0), player("Second", "WR", 12.0)
    tight_end = player("Tight End", "TE", 15.0)

    advice = recommend([("WR", first), ("FLEX", second)], [tight_end])

    # The tight end only fits the flex, so the receiver there takes the other's slot.
    assert started(advice) == [("WR", "Second"), ("FLEX", "Tight End")]
    (change,) = advice.changes
    assert (change.slot, change.start, change.sit) == ("FLEX", tight_end, first)
    assert change.gain == pytest.approx(5.0)
    (move,) = change.moves
    assert (move.player, move.from_slot, move.to_slot) == (second, "FLEX", "WR")
    assert advice.moves == (move,)
    assert advice.calls[1].reasons[0] == "Replaces First, who is projected for 10.0 points."


def test_a_starter_who_only_changes_slot_is_not_a_change() -> None:
    first, second = player("First", "WR", 10.0), player("Second", "WR", 12.0)
    tight_end = player("Tight End", "TE", 15.0)

    advice = recommend([("WR", first), ("FLEX", second)], [tight_end])

    stays, comes_in = advice.calls
    # The receiver starts either way, so his call is not a change, whoever had his slot.
    assert (stays.player, stays.was, stays.changed) == (second, first, False)
    assert stays.moved_from == "FLEX"
    assert stays.reasons[0] == (
        "Already in your lineup at FLEX. He moves here to make room for Tight End."
    )
    assert (comes_in.player, comes_in.changed, comes_in.moved_from) == (tight_end, True, None)
    # One player comes in and one goes out: that is the only change.
    assert [(change.start, change.sit) for change in advice.changes] == [(tight_end, first)]


def test_the_moves_that_make_room_are_in_the_order_to_make_them() -> None:
    receiver, back = player("Receiver", "WR", 11.0), player("Back", "RB", 9.0)
    low_back, tight_end = player("Low Back", "RB", 4.0), player("Tight End", "TE", 12.0)

    advice = recommend([("REC_FLEX", receiver), ("WRRB_FLEX", back), ("RB", low_back)], [tight_end])

    # The tight end only fits the first slot. The receiver there only fits the second,
    # and the back there takes the slot the low back gives up.
    assert started(advice) == [
        ("REC_FLEX", "Tight End"),
        ("WRRB_FLEX", "Receiver"),
        ("RB", "Back"),
    ]
    (change,) = advice.changes
    assert (change.slot, change.start, change.sit) == ("REC_FLEX", tight_end, low_back)
    assert [(move.player, move.from_slot, move.to_slot) for move in change.moves] == [
        (back, "WRRB_FLEX", "RB"),
        (receiver, "REC_FLEX", "WRRB_FLEX"),
    ]
    assert [call.changed for call in advice.calls] == [True, False, False]
    assert [call.moved_from for call in advice.calls] == [None, "REC_FLEX", "WRRB_FLEX"]


def test_a_newcomer_may_reach_an_empty_slot_through_a_move() -> None:
    passer, tight_end = player("Passer", "QB", 14.0), player("Tight End", "TE", 9.0)

    advice = recommend([("QB", None), ("SUPER_FLEX", passer)], [tight_end])

    # The tight end does not fit the empty slot, so the passer moves into it.
    assert started(advice) == [("QB", "Passer"), ("SUPER_FLEX", "Tight End")]
    (change,) = advice.changes
    assert (change.slot, change.start, change.sit) == ("SUPER_FLEX", tight_end, None)
    assert [(move.from_slot, move.to_slot) for move in change.moves] == [("SUPER_FLEX", "QB")]
    assert advice.calls[1].reasons[0] == (
        "Comes in with nobody going out, because a slot is empty now."
    )
    assert not advice.calls[0].changed


def test_the_same_starters_in_other_slots_are_left_as_they_are() -> None:
    # Both backs fit both slots, and the lineup is already the best one.
    back, flex = player("Back", "RB", 9.0), player("Flex Back", "RB", 14.0)

    advice = recommend([("RB", back), ("FLEX", flex)], [player("Spare", "RB", 5.0)])

    assert started(advice) == [("RB", "Back"), ("FLEX", "Flex Back")]
    assert (advice.changes, advice.moves) == ((), ())
    assert not any(call.changed or call.moved_from for call in advice.calls)


@pytest.mark.usefixtures("moves_capped")
def test_a_starter_also_listed_on_the_bench_is_left_in_his_slot() -> None:
    runner = player("Runner", "RB", 12.0)

    # A lineup put together by hand may list a player twice. One from Sleeper never does.
    advice = recommend([("RB", runner)], [runner])

    (call,) = advice.calls
    assert (call.player, call.was, call.changed, call.moved_from) == (runner, runner, False, None)
    assert call.reasons == ("Nobody available on the bench can take his place.",)
    assert (advice.changes, advice.moves, advice.bench) == ((), (), ())
    assert advice.current_points == advice.recommended_points == pytest.approx(12.0)


@pytest.mark.usefixtures("moves_capped")
def test_a_player_listed_in_two_slots_starts_in_the_first_and_the_other_is_empty() -> None:
    runner, backup = player("Runner", "RB", 12.0), player("Backup", "RB", 8.0)

    advice = recommend([("RB", runner), ("FLEX", runner)], [backup])

    assert started(advice) == [("RB", "Runner"), ("FLEX", "Backup")]
    assert [(call.was, call.changed) for call in advice.calls] == [(runner, False), (None, True)]
    (change,) = advice.changes
    assert (change.slot, change.start, change.sit, change.moves) == ("FLEX", backup, None, ())
    assert advice.calls[1].reasons[0] == "Fills a slot that is empty now."
    assert (advice.current_points, advice.recommended_points) == (12.0, 20.0)


def _as_listed(lineup: TeamLineup) -> tuple[dict[int, LineupPlayer], list[LineupPlayer]]:
    """A lineup's starters by slot index and its bench as it lists them, twice where it lists a
    player twice: as the lineup plan read them before it read each player once (#309)."""
    starting = {
        index: item.player for index, item in enumerate(lineup.starters) if item.player is not None
    }
    return starting, list(lineup.bench)


@pytest.mark.usefixtures("moves_capped")
@pytest.mark.parametrize(
    ("starters", "bench"),
    [
        ([("RB", player("Runner", "RB", 12.0))], [player("Runner", "RB", 12.0)]),
        (
            [("RB", player("Runner", "RB", 12.0)), ("FLEX", player("Runner", "RB", 12.0))],
            [player("Backup", "RB", 8.0)],
        ),
    ],
    ids=["also-on-the-bench", "in-two-slots"],
)
def test_the_moves_to_fit_a_newcomer_end_even_with_a_player_read_twice(
    monkeypatch: pytest.MonkeyPatch, starters: Starters, bench: list[PlayerOutlook]
) -> None:
    # Read as listed, the path of moves to fit a newcomer meets the player listed twice again
    # and again: before the plan capped it, it never ended.
    monkeypatch.setattr(advice_module, "_listed_once", _as_listed)

    advice = recommend(starters, bench)

    assert len(advice.moves) <= len(starters)


def made_up_team(seed: int) -> tuple[Starters, list[PlayerOutlook]]:
    """A lineup and a bench that follow from the seed, so the test is the same on every run.

    Points are whole numbers, so players worth the same are common, and now and then a
    slot is empty.
    """
    pool = [
        player(f"{position}{index}", position, float((seed * 7 + index * 11 + offset * 5) % 13))
        for offset, position in enumerate(POSITIONS)
        for index in range(4)
    ]
    starters: list[tuple[str, PlayerOutlook | None]] = []
    used: set[str] = set()
    for number, slot in enumerate(SHAPE):
        fits = [
            item
            for item in pool
            if item.player_id not in used and item.position in RosterSlots.eligible_positions(slot)
        ]
        pick = fits[(seed + number * 3) % len(fits)] if (seed + number) % 11 else None
        if pick is not None:
            used.add(pick.player_id)
        starters.append((slot, pick))
    return starters, [item for item in pool if item.player_id not in used]


@pytest.mark.parametrize("seed", range(150))
def test_only_who_starts_and_who_sits_is_ever_a_change(seed: int) -> None:
    starters, bench = made_up_team(seed)
    advice = recommend(starters, bench)

    now = {item.player_id: index for index, (_, item) in enumerate(starters) if item}
    chosen = {
        call.player.player_id: index for index, call in enumerate(advice.calls) if call.player
    }
    # A call is a change exactly when its player comes off the bench.
    for index, call in enumerate(advice.calls):
        assert call.player is not None
        assert call.changed == (call.player.player_id not in now)
        home = now.get(call.player.player_id, index)
        assert call.moved_from == (None if home == index else SHAPE[home])
        # The alternative is always a player who sits, never another starter.
        assert call.alternative is None or call.alternative.player_id not in chosen
    # Each change brings in a player who sat, and takes out a starter who now sits.
    coming_in = [change.start.player_id for change in advice.changes if change.start]
    going_out = [change.sit.player_id for change in advice.changes if change.sit]
    assert sorted(coming_in) == sorted(set(chosen) - set(now))
    assert sorted(going_out) == sorted(set(now) - set(chosen))
    # Every starter who changes slot does it to make room for one of those changes.
    moved = sorted(
        player_id for player_id, index in chosen.items() if now.get(player_id, index) != index
    )
    assert sorted(move.player.player_id for move in advice.moves) == moved
    if set(now) == set(chosen):
        assert (advice.changes, advice.moves) == ((), ())


@pytest.mark.parametrize("bench_first", [True, False])
def test_a_starter_is_not_swapped_for_a_bench_player_worth_the_same(bench_first: bool) -> None:
    low, flex = player("Low Back", "RB", 10.0), player("Flex Back", "RB", 12.0)
    equal, wideout = player("Equal Back", "RB", 12.0), player("Wideout", "WR", 15.0)
    bench = [equal, wideout] if bench_first else [wideout, equal]

    advice = recommend([("RB", low), ("FLEX", flex)], bench)

    # The wideout needs the flex, so the back there moves. He is worth the same as the
    # bench back who could take the other slot instead, and he already starts.
    assert started(advice) == [("RB", "Flex Back"), ("FLEX", "Wideout")]
    assert [(change.start, change.sit) for change in advice.changes] == [(wideout, low)]


@pytest.mark.parametrize(
    ("fields", "status", "why"),
    [
        ({"points": None, "bye": True, "kickoff": None}, Status.BYE, "is on a bye"),
        ({"points": 18.0, "injury_status": "Out"}, Status.OUT, "is listed Out"),
        ({"points": 18.0, "injury_status": "Doubtful"}, Status.OUT, "is listed Doubtful"),
        ({"points": 18.0, "injury_status": "IR"}, Status.OUT, "is listed IR"),
    ],
)
def test_a_starter_who_will_not_play_is_replaced(
    fields: dict[str, Any], status: Status, why: str
) -> None:
    absent = player("Absent", "RB", **fields)
    backup = player("Backup", "RB", 6.0)

    advice = recommend([("RB", absent)], [backup])

    assert started(advice) == [("RB", "Backup")]
    assert advice.calls[0].reasons[0] == f"Replaces Absent, who {why}."
    # He scores nothing if he does not play, so the whole of the backup's projection is gained.
    assert advice.current_points == 0.0
    assert advice.changes[0].gain == pytest.approx(6.0)
    (sitting,) = advice.bench
    assert (sitting.player, sitting.status, sitting.chance) == (absent, status, None)
    assert sitting.reasons == (f"He {why}.",)


def test_a_slot_nobody_can_fill_is_left_empty() -> None:
    resting = player("Resting", "QB", None, bye=True)
    runner = player("Runner", "RB", 9.0)

    advice = recommend([("QB", resting), ("RB", runner)], [player("Backup", "RB", 4.0)])

    call = advice.calls[0]
    assert (call.player, call.status, call.was, call.confidence) == (None, None, resting, None)
    assert call.changed
    assert call.reasons == ("Nobody available can fill this slot.", "Resting is on a bye.")
    (change,) = advice.changes
    assert (change.slot, change.start, change.sit, change.gain) == ("QB", None, resting, 0.0)


def test_a_slot_that_is_empty_and_stays_empty() -> None:
    advice = recommend([("QB", None), ("RB", player("Runner", "RB", 9.0))])

    call = advice.calls[0]
    assert (call.player, call.was, call.changed) == (None, None, False)
    assert call.reasons == ("Nobody available can fill this slot.",)
    assert advice.changes == ()


def test_a_questionable_starter_stays_with_a_warning() -> None:
    doubt = player("Doubt", "WR", 14.0, injury_status="Questionable")
    backup = player("Backup", "WR", 9.0)

    advice = recommend([("WR", doubt)], [backup])

    call = advice.calls[0]
    assert (call.player, call.status, call.alternative) == (doubt, Status.AVAILABLE, backup)
    assert call.reasons[-1] == (
        "Listed Questionable: check that he is active before kickoff. If he is not, start Backup."
    )


def test_a_starter_listed_out_for_an_earlier_week_stays_with_a_warning() -> None:
    hurt = player("Hurt", "WR", 14.0, injury_status="Out", status_over=True)
    backup = player("Backup", "WR", 9.0)

    advice = recommend([("WR", hurt)], [backup])

    call = advice.calls[0]
    assert (call.player, call.status, call.alternative) == (hurt, Status.AVAILABLE, backup)
    assert advice.recommended_points == 14.0
    assert call.reasons[-1] == (
        "Listed Out: check that he is active before kickoff. If he is not, start Backup."
    )


def test_a_questionable_starter_without_a_replacement() -> None:
    advice = recommend([("WR", player("Doubt", "WR", 14.0, injury_status="Questionable"))])

    assert advice.calls[0].reasons == (
        "Nobody available on the bench can take his place.",
        "Listed Questionable: check that he is active before kickoff.",
    )


def test_an_out_of_date_status_still_rules_a_starter_out_but_says_it_is_out_of_date() -> None:
    absent = player("Absent", "RB", 18.0, injury_status="Out")
    backup = player("Backup", "RB", 6.0)

    advice = recommend([("RB", absent)], [backup], stale_statuses=True)

    # The old status is the best guess there is, so he is still not started...
    assert started(advice) == [("RB", "Backup")]
    assert advice.stale_statuses
    # ...but no reason presents it as a current fact.
    assert advice.calls[0].reasons[0] == (
        "Replaces Absent, who is listed Out, by a status that is out of date."
    )
    (sitting,) = advice.bench
    assert sitting.reasons == (
        "He is listed Out, by a status that is out of date.",
        "Check his status before kickoff: he may be able to play.",
    )


def test_an_out_of_date_status_on_a_starter_who_stays() -> None:
    doubt = player("Doubt", "WR", 14.0, injury_status="Questionable")
    backup = player("Backup", "WR", 9.0)

    advice = recommend([("WR", doubt)], [backup], stale_statuses=True)

    assert advice.calls[0].reasons[-1] == (
        "Listed Questionable by a status that is out of date: check that he is active before "
        "kickoff. If he is not, start Backup."
    )


def test_a_slot_left_empty_by_an_out_of_date_status_says_so() -> None:
    advice = recommend(
        [("QB", player("Gone", "QB", 20.0, injury_status="IR"))], stale_statuses=True
    )

    assert advice.calls[0].reasons == (
        "Nobody available can fill this slot.",
        "Gone is listed IR, by a status that is out of date.",
    )


def test_a_game_that_has_started_outranks_an_out_of_date_status() -> None:
    # He played, so his old status does not take him out of a lineup that is locked.
    early = player("Early", "RB", 5.0, injury_status="Out", kickoff=KICKOFF - timedelta(days=3))

    advice = recommend([("RB", early)], [player("Backup", "RB", 9.0)], stale_statuses=True)

    call = advice.calls[0]
    assert (call.player, call.status) == (early, Status.STARTED)
    assert call.reasons == ("His game has started, so this slot is locked.",)


def test_current_statuses_are_not_called_out_of_date() -> None:
    advice = recommend([("RB", player("Absent", "RB", 18.0, injury_status="Out"))])

    assert not advice.stale_statuses
    assert "out of date" not in " ".join(advice.calls[0].reasons)


def test_a_starter_whose_game_has_started_is_locked() -> None:
    early = player("Early", "RB", 5.0, kickoff=KICKOFF - timedelta(days=3))
    better = player("Better", "RB", 15.0)

    advice = recommend([("RB", early), ("FLEX", None)], [better])

    locked = advice.calls[0]
    assert (locked.player, locked.status, locked.confidence) == (early, Status.STARTED, None)
    assert locked.reasons == ("His game has started, so this slot is locked.",)
    # The better back cannot take the locked slot, but he fits the open flex.
    assert started(advice) == [("RB", "Early"), ("FLEX", "Better")]
    assert advice.recommended_points == pytest.approx(20.0)


def test_a_bench_player_whose_game_has_started_cannot_come_in() -> None:
    runner = player("Runner", "RB", 5.0)
    early = player("Early", "RB", 15.0, kickoff=KICKOFF - timedelta(days=3))

    advice = recommend([("RB", runner)], [early])

    assert started(advice) == [("RB", "Runner")]
    assert advice.changes == ()
    (sitting,) = advice.bench
    assert sitting.status is Status.STARTED
    assert sitting.reasons == ("He is locked, because his game has started.",)
    # A locked player is not an alternative either.
    assert advice.calls[0].alternative is None


def test_once_every_game_has_started_nothing_changes() -> None:
    advice = recommend(
        [("RB", player("Runner", "RB", 5.0)), ("FLEX", None)],
        [player("Better", "RB", 15.0)],
        now=AFTER,
    )

    assert started(advice) == [("RB", "Runner"), ("FLEX", None)]
    assert advice.changes == ()
    assert advice.gain == 0.0


RESTING = {"bye": True, "kickoff": None}
NO_TEAM = {"team": None, "kickoff": None}
NOBODY_COMES_IN = "Every game this week has kicked off, so nobody can come in for him."


@pytest.mark.parametrize(
    ("idle", "status", "why"),
    [
        (RESTING, Status.BYE, "He is on a bye."),
        (RESTING | {"injury_status": "Out"}, Status.OUT, "He is on a bye."),
        (NO_TEAM, Status.NO_TEAM, "He has no NFL team."),
    ],
)
def test_a_starter_with_no_game_is_taken_out_only_while_a_game_is_to_come(
    idle: dict[str, Any], status: Status, why: str
) -> None:
    """His slot is never locked by a game of his own, and everyone on the bench has played."""
    rest = player("Rest", "WR", None, **idle)
    starters: Starters = [("QB", player("Passer", "QB", 20.0)), ("WR", rest)]
    bench = [player("Backup", "WR", 9.0)]

    to_come = recommend(starters, bench, now=AFTER)
    locked = recommend(starters, bench, now=AFTER, locked=True)

    # A free agent whose game is to come may still be picked up for the slot.
    assert started(to_come) == [("QB", "Passer"), ("WR", None)]
    (change,) = to_come.changes
    assert (change.slot, change.start, change.sit) == ("WR", None, rest)
    # Once none is, he is left where he is, and the lineup recommended is the one set.
    assert started(locked) == [("QB", "Passer"), ("WR", "Rest")]
    assert locked.changes == ()
    call = locked.calls[1]
    assert (call.player, call.was, call.status) == (rest, rest, status)
    assert (call.changed, call.alternative, call.confidence) == (False, None, None)
    assert call.reasons == (why, NOBODY_COMES_IN)
    assert locked.current_points == locked.recommended_points == 20.0
    assert [(each.player.name, each.reasons) for each in locked.bench] == [
        ("Backup", ("He is locked, because his game has started.",))
    ]


def test_an_old_player_list_is_still_called_out_of_date_once_the_week_is_locked() -> None:
    rest = player("Rest", "WR", None, **NO_TEAM)

    advice = recommend([("WR", rest)], now=AFTER, stale_statuses=True, locked=True)

    assert advice.calls[0].reasons == (
        "He has no NFL team, by a player list that is out of date.",
        NOBODY_COMES_IN,
    )


def test_nobody_comes_in_from_the_bench_once_the_week_is_locked() -> None:
    """Not even one no game of his own locks, as none is known for him."""
    mystery = player("Mystery", "WR", None, kickoff=None)
    unsigned = player("Unsigned", "WR", 9.0, unsigned=True, **NO_TEAM)
    unknown = player("Unknown", "WR", None, kickoff=None)
    starters: Starters = [("WR", unknown), ("FLEX", None)]

    advice = recommend(starters, [mystery, unsigned], now=AFTER, locked=True)

    assert started(advice) == [("WR", "Unknown"), ("FLEX", None)]
    assert advice.changes == ()
    assert advice.recommended_points == 0.0
    assert [call.reasons for call in advice.calls] == [
        ("There is no projection for him, so he is left where you have him.",),
        ("Nobody available can fill this slot.",),
    ]
    assert all(call.instead_of is None for call in advice.bench)


def test_a_game_without_a_kickoff_time_has_not_started() -> None:
    assert classify(player("Unscheduled", "RB", 5.0, kickoff=None), AFTER) is Status.AVAILABLE
    assert classify(player("Scheduled", "RB", 5.0), KICKOFF) is Status.STARTED


def test_a_starter_without_a_projection_is_left_where_he_is() -> None:
    defence = player("Defence", "DEF", None)
    unknown = player("Unknown", "WR", None)
    proven = player("Proven", "WR", 9.0)

    advice = recommend([("DEF", defence), ("WR", unknown)], [proven])

    assert started(advice) == [("DEF", "Defence"), ("WR", "Unknown")]
    call = advice.calls[1]
    assert (call.status, call.alternative, call.confidence) == (Status.UNPROJECTED, None, None)
    assert call.reasons == ("There is no projection for him, so he is left where you have him.",)
    assert advice.changes == ()
    (sitting,) = advice.bench
    assert sitting.reasons == ("Every slot he could fill is locked or better left as it is.",)
    assert (sitting.instead_of, sitting.chance) == (None, None)


def test_a_bench_player_without_a_projection_only_fills_an_empty_slot() -> None:
    mystery = player("Mystery", "RB", None)
    spare = player("Spare", "RB", None)

    advice = recommend([("RB", player("Runner", "RB", 3.0)), ("FLEX", None)], [mystery, spare])

    assert started(advice) == [("RB", "Runner"), ("FLEX", "Mystery")]
    call = advice.calls[1]
    assert (call.status, call.confidence) == (Status.UNPROJECTED, None)
    assert call.reasons == (
        "There is no projection for him, but the slot would otherwise be empty.",
    )
    # He is not counted as an alternative to the projected starter.
    assert advice.calls[0].alternative is None
    (change,) = advice.changes
    assert (change.start, change.sit, change.gain) == (mystery, None, 0.0)
    (sitting,) = advice.bench
    assert (sitting.player, sitting.reasons) == (spare, ("He has no projection.",))


def test_a_starter_with_no_nfl_team_gives_way_as_one_listed_out_does() -> None:
    cut = player("Cut", "WR", None, team=None, kickoff=None)
    hurt = player("Cut", "WR", 12.0, injury_status="Out")
    backup = player("Backup", "WR", 9.0)

    advice, as_out = (recommend([("WR", starter)], [backup]) for starter in (cut, hurt))

    (change,) = advice.changes
    assert (change.start, change.sit, change.gain, change.chance) == (backup, cut, 9.0, None)
    assert advice.calls[0].reasons == (
        "Replaces Cut, who has no NFL team.",
        *as_out.calls[0].reasons[1:],
    )
    (sitting,) = advice.bench
    assert (sitting.status, sitting.reasons) == (Status.NO_TEAM, ("He has no NFL team.",))
    assert (advice.current_points, advice.recommended_points) == (0.0, 9.0)
    assert (as_out.current_points, as_out.recommended_points) == (0.0, 9.0)


def test_a_slot_left_by_a_starter_with_no_nfl_team_is_empty_when_nobody_fits() -> None:
    cut = player("Cut", "WR", None, team=None, kickoff=None)

    advice = recommend([("WR", cut)], [player("Runner", "RB", 9.0)])

    (call,) = advice.calls
    assert (call.player, call.was, call.changed) == (None, cut, True)
    assert call.reasons == ("Nobody available can fill this slot.", "Cut has no NFL team.")
    (change,) = advice.changes
    assert (change.slot, change.start, change.sit, change.gain) == ("WR", None, cut, 0.0)


def test_a_bench_player_with_no_nfl_team_never_fills_an_empty_slot() -> None:
    gone = player("Gone", "RB", None, team=None, kickoff=None)
    # Sleeper's list does not have him, so nothing is known of his team.
    ghost = player("Ghost", None, None, team=None, kickoff=None)

    advice = recommend([("FLEX", None)], [gone, ghost])

    assert started(advice) == [("FLEX", None)]
    assert advice.changes == ()
    assert advice.calls[0].reasons == ("Nobody available can fill this slot.",)
    assert {call.player.name: call.reasons for call in advice.bench} == {
        "Gone": ("He has no NFL team.",),
        "Ghost": ("He has no projection.",),
    }


def test_a_player_without_a_projection_comes_in_for_one_with_no_nfl_team() -> None:
    """He may score, and a player with no team cannot."""
    cut = player("Cut", "WR", None, team=None, kickoff=None)
    rookie = player("Rookie", "WR", None)

    advice = recommend([("WR", cut)], [rookie])

    assert started(advice) == [("WR", "Rookie")]
    assert advice.calls[0].status is Status.UNPROJECTED


def test_who_is_taken_to_have_no_nfl_team() -> None:
    cut = player("Cut", "WR", None, team=None, kickoff=None)

    assert classify(cut, BEFORE) is Status.NO_TEAM
    # A rate he keeps with no team, as in a dynasty league between seasons.
    unsigned = player("Unsigned", "WR", 9.0, team=None, kickoff=None, unsigned=True)
    assert classify(unsigned, BEFORE) is Status.AVAILABLE
    # A team defence has its own team, whether or not it is projected.
    assert classify(player("Defence", "DEF", None), BEFORE) is Status.UNPROJECTED
    # Nobody knows the team he had in a past week, or that he had none.
    past = player("Past", "WR", None, team=None, kickoff=None, team_unknown=True)
    assert classify(past, BEFORE) is Status.UNPROJECTED
    # He was let go after his game this week, so he is locked where he is.
    assert classify(replace(cut, kickoff=KICKOFF), AFTER) is Status.STARTED
    # So he is when only Sleeper's points say that he has played.
    assert classify(replace(cut, played=True), AFTER) is Status.STARTED


def test_a_player_let_go_after_his_game_is_locked_for_having_played() -> None:
    """A team that signed him since may be on a bye, so his game is not said to have started."""
    fields = {"kickoff": None, "bye": True, "played": True}
    starting, benched = (player(name, "WR", None, **fields) for name in ("Starting", "Benched"))

    advice = recommend([("WR", starting)], [benched, player("Backup", "WR", 9.0)])

    assert advice.calls[0].reasons == ("He has already played this week, so this slot is locked.",)
    reasons = {call.player.name: " ".join(call.reasons) for call in advice.bench}
    assert "locked, because he has already played this week" in reasons["Benched"]


@pytest.mark.parametrize(
    ("stale", "why"),
    [
        (False, "has no NFL team"),
        # He may have signed with one since the list was read.
        (True, "has no NFL team, by a player list that is out of date"),
    ],
)
def test_a_player_both_hurt_and_with_no_nfl_team_is_said_to_have_none(
    stale: bool, why: str
) -> None:
    """Whatever becomes of his injury he will not play, so his status is not worth a check."""
    cut = player("Cut", "WR", None, team=None, kickoff=None, injury_status="Out")
    gone = player("Gone", "TE", None, team=None, kickoff=None, injury_status="IR")
    backup = player("Backup", "WR", 9.0)

    replaced = recommend([("WR", cut)], [backup, gone], stale_statuses=stale)
    alone = recommend([("WR", cut)], stale_statuses=stale)

    # He is taken out as any player ruled out is.
    assert started(replaced) == [("WR", "Backup")]
    assert replaced.calls[0].reasons[0] == f"Replaces Cut, who {why}."
    assert [call.reasons for call in replaced.bench] == [(f"He {why}.",)] * 2
    assert alone.calls[0].reasons == ("Nobody available can fill this slot.", f"Cut {why}.")


@pytest.mark.parametrize("stale", [False, True])
def test_a_player_both_hurt_and_on_a_bye_is_said_to_be_on_a_bye(stale: bool) -> None:
    """Whatever becomes of his injury he has no game, so his status is not worth a check."""
    hurt = player("Hurt", "WR", None, bye=True, kickoff=None, injury_status="Out")
    gone = player("Gone", "TE", None, bye=True, kickoff=None, injury_status="IR")
    backup = player("Backup", "WR", 9.0)

    replaced = recommend([("WR", hurt)], [backup, gone], stale_statuses=stale)
    alone = recommend([("WR", hurt)], stale_statuses=stale)

    assert replaced.calls[0].reasons[0] == "Replaces Hurt, who is on a bye."
    # He is ruled out all the same. Waivers and trades may drop a player for his bye, never him.
    assert [(call.status, call.reasons) for call in replaced.bench] == [
        (Status.OUT, ("He is on a bye.",))
    ] * 2
    assert alone.calls[0].reasons == ("Nobody available can fill this slot.", "Hurt is on a bye.")


def test_a_player_without_an_outlook_has_no_projection() -> None:
    known = LineupPlayer("1", "Known", "RB", "KC")
    stranger = LineupPlayer("2", "Stranger", "RB", "DAL", "Questionable")
    lineup = TeamLineup("Synthetic Squad", 0, 0, 0, (LineupSlot("RB", known),), (stranger,), (), ())

    advice = advise(lineup, {}, BEFORE)

    assert advice.calls[0].status is Status.UNPROJECTED
    assert advice.bench[0].player == PlayerOutlook("2", "Stranger", "RB", "DAL", "Questionable")


def test_confidence_is_the_chance_of_outscoring_the_best_alternative() -> None:
    starter = player("Starter", "RB", 14.0, spread=6.0)
    backup = player("Backup", "RB", 9.0, spread=4.0)
    third = player("Third", "RB", 5.0)

    advice = recommend([("RB", starter)], [third, backup])

    call = advice.calls[0]
    assert call.alternative == backup
    assert call.confidence == pytest.approx(chance_to_outscore(14.0, 6.0, 9.0, 4.0))
    assert not call.coin_flip
    assert call.reasons == (
        "Projected for 14.0 points, 5.0 more than Backup, who would come into the lineup "
        "in his place.",
    )
    # The bench is listed from the closest call to the least close.
    assert [item.player.name for item in advice.bench] == ["Backup", "Third"]
    closest = advice.bench[0]
    assert (closest.instead_of, closest.slot) == (starter, "RB")
    assert closest.chance == pytest.approx(1 - call.confidence)
    assert closest.reasons == ("Projected for 9.0 points, 5.0 fewer than Starter at RB.",)


@pytest.mark.parametrize(
    ("team", "opponent"),
    [
        # A teammate, then a player on the other side of the same game.
        ("KC", "DAL"),
        ("DAL", "KC"),
    ],
)
def test_two_players_in_the_same_game_are_linked_by_the_setting(
    monkeypatch: pytest.MonkeyPatch, team: str, opponent: str
) -> None:
    starter = player("Starter", "RB", 14.0, spread=6.0, opponent="DAL")
    backup = player("Backup", "RB", 9.0, spread=4.0, team=team, opponent=opponent)
    independent = chance_to_outscore(14.0, 6.0, 9.0, 4.0)

    # The setting is zero, so a call inside one game is what it would be across two.
    assert recommend([("RB", starter)], [backup]).calls[0].confidence == independent

    monkeypatch.setattr("sportstools.lineup.advice.SAME_GAME_LINK", 0.4)
    advice = recommend([("RB", starter)], [backup])

    linked = chance_to_outscore(14.0, 6.0, 9.0, 4.0, 0.4)
    assert linked > independent
    assert advice.calls[0].confidence == pytest.approx(linked)
    assert advice.bench[0].chance == pytest.approx(1 - linked)


def test_the_setting_leaves_players_in_different_games_alone(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    starter = player("Starter", "RB", 14.0, spread=6.0, opponent="DAL")
    backup = player("Backup", "RB", 9.0, spread=4.0, team="MIA", opponent="BUF")
    monkeypatch.setattr("sportstools.lineup.advice.SAME_GAME_LINK", 0.4)

    advice = recommend([("RB", starter)], [backup])

    assert advice.calls[0].confidence == chance_to_outscore(14.0, 6.0, 9.0, 4.0)
    assert advice.bench[0].chance == chance_to_outscore(9.0, 4.0, 14.0, 6.0)


def test_the_alternative_may_reach_the_lineup_through_another_slot() -> None:
    passer = player("Passer", "QB", 20.0)
    second = player("Second Passer", "QB", 15.0)
    tight_end = player("Tight End", "TE", 7.0)

    advice = recommend([("QB", passer), ("SUPER_FLEX", second)], [tight_end])

    # Without the first quarterback the second takes his slot and the tight end comes in.
    call = advice.calls[0]
    assert call.alternative == tight_end
    assert call.confidence == pytest.approx(chance_to_outscore(20.0, 5.0, 7.0, 5.0))
    sitting = advice.bench[0]
    assert (sitting.instead_of, sitting.slot) == (second, "SUPER_FLEX")


def test_a_close_call_is_a_coin_flip() -> None:
    starter = player("Starter", "WR", 10.4, spread=6.0)
    backup = player("Backup", "WR", 10.0, spread=5.5)

    advice = recommend([("WR", starter)], [backup])

    call = advice.calls[0]
    assert call.confidence == pytest.approx(0.52, abs=0.005)
    assert call.coin_flip
    close = (
        "That gap is small next to how far these projections usually miss "
        "(about {} and {} points), so this is close to a coin flip."
    )
    assert call.reasons[1] == close.format("6.0", "5.5")
    sitting = advice.bench[0]
    assert sitting.coin_flip
    assert sitting.reasons[1] == close.format("5.5", "6.0")


def test_calls_without_a_comparison_are_not_coin_flips() -> None:
    advice = recommend([("WR", player("Starter", "WR", 10.0))], [player("Out", "WR", None)])

    assert not advice.calls[0].coin_flip
    assert not advice.bench[0].coin_flip


@pytest.mark.parametrize(
    ("games", "reason"),
    [
        (1, "His projection rests on only 1 past game."),
        (3, "His projection rests on only 3 past games."),
    ],
)
def test_a_projection_from_few_games_is_called_out(games: int, reason: str) -> None:
    advice = recommend([("RB", player("Newcomer", "RB", 8.0, games=games))])

    assert advice.calls[0].reasons[-1] == reason


def test_a_starter_stays_eligible_for_the_slot_sleeper_put_him_in() -> None:
    # Sleeper can list a player at more positions than the one the outlook carries, and
    # lists starters beyond the league's slots under "?".
    convert = player("Convert", "QB", 9.0)
    extra = player("Extra", None, 4.0)

    advice = recommend([("TE", convert), ("?", extra)], [player("Tight End", "TE", 6.0)])

    assert started(advice) == [("TE", "Convert"), ("?", "Extra")]
    assert advice.changes == ()
    assert advice.calls[0].alternative == advice.bench[0].player


def test_a_player_expected_to_lose_points_sits_behind_one_without_a_projection() -> None:
    liability = player("Liability", "RB", -1.0)
    mystery = player("Mystery", "RB", None)

    advice = recommend([("RB", None)], [liability, mystery])

    assert started(advice) == [("RB", "Mystery")]
    sitting = advice.bench[0]
    assert (sitting.player, sitting.instead_of, sitting.chance) == (liability, None, None)
    assert sitting.reasons == ("Every slot he could fill is locked or better left as it is.",)


def test_the_best_starters_are_the_recommended_lineup_without_the_reasons() -> None:
    passer, runner = player("Passer", "QB", 20.0), player("Runner", "RB", 6.0)
    backup = player("Backup", "RB", 8.0)
    starters = [("QB", passer), ("RB", runner), ("K", None)]
    outlooks = {item.player_id: item for item in (passer, runner, backup)}

    best = best_starters(team_lineup(starters, [backup]), outlooks, BEFORE)

    assert [candidate.name if candidate else None for candidate in best] == [
        "Passer",
        "Backup",
        None,
    ]
    assert started(recommend(starters, [backup])) == [
        ("QB", "Passer"),
        ("RB", "Backup"),
        ("K", None),
    ]


def test_the_best_starters_without_each_starter_are_those_of_the_team_without_him() -> None:
    passer, runner = player("Passer", "QB", 20.0), player("Runner", "RB", 10.0)
    catcher, backup = player("Catcher", "WR", 9.0), player("Backup", "RB", 8.0)
    # Unknown has no projection, so he stays in the slot he is in and is never picked.
    unknown = player("Unknown", "TE", None)
    starters = [("QB", passer), ("RB", runner), ("WR", catcher), ("FLEX", None), ("TE", unknown)]
    outlooks = {item.player_id: item for item in (passer, runner, catcher, backup, unknown)}
    lineup = team_lineup(starters, [backup])

    full, without = best_starters_without(lineup, outlooks, BEFORE, lambda _: True)

    def names(found: tuple[object, ...]) -> list[str | None]:
        return [getattr(candidate, "name", None) for candidate in found]

    assert full == best_starters(lineup, outlooks, BEFORE)
    assert names(full) == ["Passer", "Runner", "Catcher", "Backup", "Unknown"]
    assert set(without) == {"Passer", "Runner", "Catcher", "Backup"}
    # Without Runner, Backup moves to running back and the flex is left empty.
    assert names(without["Runner"]) == ["Passer", "Backup", "Catcher", None, "Unknown"]
    for player_id, found in without.items():
        rest = [
            (slot, item if item and item.player_id != player_id else None)
            for slot, item in starters
        ]
        bench = [item for item in [backup] if item.player_id != player_id]
        assert found == best_starters(team_lineup(rest, bench), outlooks, BEFORE)


def test_the_best_starters_without_only_the_starters_asked_for() -> None:
    passer, runner = player("Passer", "QB", 20.0), player("Runner", "RB", 10.0)
    outlooks = {item.player_id: item for item in (passer, runner)}
    lineup = team_lineup([("QB", passer), ("RB", runner)])

    _, without = best_starters_without(
        lineup, outlooks, BEFORE, lambda candidate: candidate.outlook.position == "RB"
    )

    assert set(without) == {"Runner"}


def test_the_best_starters_without_two_at_once_where_their_absences_meet() -> None:
    passer, runner = player("Passer", "QB", 20.0), player("Runner", "RB", 10.0)
    rusher, back = player("Rusher", "RB", 9.0), player("Back", "RB", 6.0)
    catcher, spare = player("Catcher", "WR", 9.0), player("Spare", "WR", 5.0)
    starters = [("QB", passer), ("RB", runner), ("RB", rusher), ("WR", catcher)]
    bench = [back, spare]
    everyone = [passer, runner, rusher, back, catcher, spare]
    outlooks = {item.player_id: item for item in everyone}
    lineup = team_lineup(starters, bench)

    found = best_starters_absent(lineup, outlooks, BEFORE, lambda _: True)

    assert found.full == best_starters(lineup, outlooks, BEFORE)
    assert dict(found.alone) == best_starters_without(lineup, outlooks, BEFORE, lambda _: True)[1]
    # Back comes in for either back, and Spare for Catcher, each with the one he covers.
    # Passer has nobody behind him, and the backs' absences never touch the receiver's.
    assert set(found.pairs) == {
        ("Back", "Runner"),
        ("Back", "Rusher"),
        ("Catcher", "Spare"),
        ("Runner", "Rusher"),
    }
    for (first, second), without in found.pairs.items():
        rest = [
            (slot, item if item.player_id not in (first, second) else None)
            for slot, item in starters
        ]
        left = [item for item in bench if item.player_id not in (first, second)]
        assert without == best_starters(team_lineup(rest, left), outlooks, BEFORE)


def test_the_best_starters_without_two_at_once_only_when_asked() -> None:
    runner, back = player("Runner", "RB", 10.0), player("Back", "RB", 6.0)
    outlooks = {item.player_id: item for item in (runner, back)}

    found = best_starters_absent(
        team_lineup([("RB", runner)], [back]), outlooks, BEFORE, lambda _: True, pairs=False
    )

    assert set(found.alone) == {"Runner"}
    assert found.pairs == {}


def _every_absence(
    lineup: TeamLineup, outlooks: dict[str, PlayerOutlook], chance: dict[str, float]
) -> float:
    """What the best lineup is expected to lose, from the best lineup without each set of
    players who could miss, as `best_starters` gives it, at the chance of that set."""
    full = sum(item.expected for item in best_starters(lineup, outlooks, BEFORE) if item)
    could = [player_id for player_id, each in chance.items() if each > 0]
    expected = 0.0
    for count in range(len(could) + 1):
        for gone in itertools.combinations(could, count):
            happens = 1.0
            for player_id in could:
                happens *= chance[player_id] if player_id in gone else 1.0 - chance[player_id]
            out = {
                player_id: replace(item, injury_status="Out") if player_id in gone else item
                for player_id, item in outlooks.items()
            }
            left = sum(item.expected for item in best_starters(lineup, out, BEFORE) if item)
            expected += happens * (full - left)
    return expected


@pytest.mark.parametrize(
    "slots",
    [
        ("QB", "RB", "RB", "WR", "WR", "TE", "FLEX", "K"),
        ("QB", "RB", "WR", "TE", "FLEX", "SUPER_FLEX"),
        ("RB", "WR", "WR", "FLEX", "FLEX", "DEF"),
    ],
)
def test_the_expected_loss_counts_every_number_of_absences_where_the_slots_are_nested(
    slots: tuple[str, ...],
) -> None:
    rng = random.Random(len(slots))  # noqa: S311 - made-up players, not security
    positions = ["QB", "QB", "RB", "RB", "RB", "WR", "WR", "WR", "TE", "TE", "K", "DEF"]
    players = [
        player(f"Made Up {index}", position, round(rng.uniform(0.0, 20.0), 1))
        for index, position in enumerate(positions)
    ]
    outlooks = {item.player_id: item for item in players}
    # Kickers miss less often than the rest, and a defense always plays.
    chance = {
        item.player_id: {"K": 0.05, "DEF": 0.0}.get(item.position or "", 0.2) for item in players
    }
    lineup = team_lineup([(slot, None) for slot in slots], players)

    found = best_starters_absent(
        lineup, outlooks, BEFORE, lambda _: True, chance=lambda item: chance[item.player_id]
    )

    assert found.shortfall == pytest.approx(_every_absence(lineup, outlooks, chance))
    # The expected loss counts every pair already, so none is worked out.
    assert found.pairs == {}
    assert found.alone


def test_without_a_chance_the_expected_loss_is_not_worked_out() -> None:
    runner, back = player("Runner", "RB", 10.0), player("Back", "RB", 6.0)
    outlooks = {item.player_id: item for item in (runner, back)}

    found = best_starters_absent(
        team_lineup([("RB", runner)], [back]), outlooks, BEFORE, lambda _: True
    )

    assert found.shortfall is None
    assert set(found.pairs) == {("Back", "Runner")}


def test_two_flex_slots_that_overlap_leave_two_at_a_time() -> None:
    # A receiver can play either flex, a back only one and a tight end only the other, so
    # neither flex takes every position the other does.
    catcher, runner = player("Catcher", "WR", 10.0), player("Runner", "RB", 9.0)
    spare, end = player("Spare", "WR", 6.0), player("End", "TE", 5.0)
    everyone = [catcher, runner, spare, end]
    outlooks = {item.player_id: item for item in everyone}
    lineup = team_lineup([("WRRB_FLEX", catcher), ("REC_FLEX", end)], [runner, spare])

    found = best_starters_absent(lineup, outlooks, BEFORE, lambda _: True, chance=lambda _: 0.1)

    assert found.shortfall is None
    assert found.pairs


def test_a_starter_in_a_slot_his_position_does_not_take_leaves_two_at_a_time() -> None:
    # Moved is listed at tight end but starts at receiver, where only he may stay.
    moved, spare = player("Moved", "TE", 10.0), player("Spare", "WR", 6.0)
    outlooks = {item.player_id: item for item in (moved, spare)}
    lineup = team_lineup([("WR", moved)], [spare])

    found = best_starters_absent(lineup, outlooks, BEFORE, lambda _: True, chance=lambda _: 0.1)

    assert found.shortfall is None


def test_a_change_carries_the_chance_that_the_newcomer_outscores_the_player_he_replaces() -> None:
    advice = recommend(
        [("QB", player("Passer", "QB", 18.0)), ("RB", player("Starter", "RB", 9.0))],
        [player("Close", "QB", 18.2), player("Clear", "RB", 16.0)],
    )

    close, clear = advice.changes
    assert (close.start.name, close.sit.name) == ("Close", "Passer")
    assert close.chance == pytest.approx(0.511, abs=0.001)
    assert close.coin_flip
    assert (clear.start.name, clear.sit.name) == ("Clear", "Starter")
    assert clear.chance == pytest.approx(0.839, abs=0.001)
    assert not clear.coin_flip


def test_a_change_with_nobody_to_compare_has_no_chance_and_is_no_coin_flip() -> None:
    hurt = player("Hurt", "RB", 9.0, injury_status="Out")
    advice = recommend(
        [("RB", hurt), ("WR", None), ("TE", player("Gone", "TE", 5.0, injury_status="Out"))],
        [player("Backup", "RB", 9.1), player("Wide", "WR", 7.0)],
    )

    forced, filled, emptied = advice.changes
    # He replaces a player who is ruled out, so there is no call between the two.
    assert (forced.start.name, forced.sit.name, forced.chance) == ("Backup", "Hurt", None)
    assert (filled.start.name, filled.sit, filled.chance) == ("Wide", None, None)
    assert (emptied.start, emptied.sit.name, emptied.chance) == (None, "Gone", None)
    assert not any(change.coin_flip for change in advice.changes)


def test_a_starter_covering_for_an_absent_teammate_says_so() -> None:
    covering = player("Covering", "WR", 14.0, covering=("Absent Receiver",), covering_points=3.2)
    backup = player("Backup", "WR", 12.0)

    advice = recommend([("WR", covering)], [backup])

    (call,) = advice.calls
    assert call.player == covering
    assert call.reasons[1:] == (
        "3.2 of Covering's projected points come from chances left by Absent Receiver, "
        "not expected to play.",
        "This call rests on those absences: without them Backup would be projected "
        "ahead of Covering.",
    )
    # Backup's own card names whose points they are.
    (bench,) = advice.bench
    assert bench.reasons[-2:] == call.reasons[1:]


def test_an_absence_that_does_not_decide_the_call_is_only_mentioned() -> None:
    covering = player(
        "Covering", "WR", 14.0, covering=("First", "Second", "Third"), covering_points=1.5
    )

    advice = recommend([("WR", covering)], [player("Backup", "WR", 9.0)])

    assert advice.calls[0].reasons[-1] == (
        "1.5 of Covering's projected points come from chances left by First, Second and "
        "Third, not expected to play."
    )


def test_a_small_lift_from_an_absent_teammate_is_left_out() -> None:
    covering = player("Covering", "WR", 14.0, covering=("Absent",), covering_points=0.9)

    advice = recommend([("WR", covering)], [player("Backup", "WR", 9.0)])

    assert not any("absent" in reason.casefold() for reason in advice.calls[0].reasons)
    assert not any("chances left" in reason for reason in advice.calls[0].reasons)


def test_a_bench_player_covering_for_an_absent_teammate_says_so() -> None:
    starter = player("Starter", "WR", 12.0)
    covering = player("Covering", "WR", 10.0, covering=("Absent",), covering_points=2.0)

    advice = recommend([("WR", starter)], [covering])

    (bench,) = advice.bench
    assert bench.reasons[-1] == (
        "2.0 of Covering's projected points come from chances left by Absent, not expected to play."
    )


def test_a_questionable_starter_says_how_his_projection_was_cut() -> None:
    hurt = player("Hurt", "WR", 14.0, injury_status="Questionable", questionable_cut=1.7)
    backup = player("Backup", "WR", 12.0)

    advice = recommend([("WR", hurt)], [backup])

    (call,) = advice.calls
    assert call.player == hurt
    assert call.reasons[1:] == (
        "About 1 in 3 players listed questionable sit, and those who play score about 11% "
        "below their projection, so Hurt's is cut by 1.7 points.",
        "Listed Questionable: check that he is active before kickoff. If he is not, start Backup.",
    )
    # Backup's card leaves the cut to Hurt's own card.
    (bench,) = advice.bench
    assert not any("questionable" in reason for reason in bench.reasons)


def test_a_questionable_bench_player_says_how_his_projection_was_cut() -> None:
    starter = player("Starter", "WR", 14.0)
    hurt = player("Hurt", "WR", 12.0, injury_status="Questionable", questionable_cut=1.5)

    advice = recommend([("WR", starter)], [hurt])

    assert not any("questionable" in reason for reason in advice.calls[0].reasons)
    (bench,) = advice.bench
    assert bench.reasons[-1] == (
        "About 1 in 3 players listed questionable sit, and those who play score about 11% "
        "below their projection, so Hurt's is cut by 1.5 points."
    )
