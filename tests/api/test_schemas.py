"""How the service sends a waiver target: the figures and the command line's verdict."""

from sportstools.api.schemas import target_out
from sportstools.waivers.report import verdict
from tests.waivers.test_report import advise, borrowing


def test_a_stash_is_sent_with_its_later_value_and_the_stash_verdict() -> None:
    target = advise(("Young", 3.0), later={"Young": 90.0}).targets[0]

    sent = target_out(target, None)

    assert (sent.later, sent.stash) == (90.0, True)
    assert sent.verdict == verdict(target)
    assert sent.verdict.startswith("stash for later seasons, +90.0 after this season")


def test_a_move_for_this_season_is_sent_with_its_points_and_chance() -> None:
    target = advise(("Wire", 15.0), later={"Wire": 5.0}).targets[0]

    sent = target_out(target, None)

    assert not sent.stash
    assert sent.later == 5.0
    assert sent.verdict == (
        f"{target.gain:+.1f} points, {sent.chance_text} to add points; +5.0 after this season"
    )


def test_a_move_that_borrows_a_reserve_spot_says_so_before_its_other_reasons() -> None:
    advice = borrowing()
    target = advice.targets[0]

    sent = target_out(target, advice.budget_left)

    assert sent.drop is None
    assert sent.reasons[0] == "Move Hurt (RB, KC) [IR] to reserve first."
    assert sent.reasons[1].startswith("Suggested bid: $")
    assert tuple(sent.reasons[2:]) == target.reasons
