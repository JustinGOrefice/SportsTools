import pytest

from sportstools.waivers.cover import (
    KICKER_MISS_CHANCES,
    MISS_CHANCES,
    chances_label,
    miss_chance,
)


@pytest.mark.parametrize(
    ("ahead", "chance"),
    [(0, 0.0), (-1, 0.0), (1, 0.055), (2, 0.087), (5, 0.128), (14, 0.265), (20, MISS_CHANCES[-1])],
)
def test_the_chance_to_miss_a_game_rises_with_the_weeks_ahead(ahead: int, chance: float) -> None:
    assert miss_chance(ahead) == chance


def test_the_chances_never_fall_further_ahead() -> None:
    for chances in (MISS_CHANCES, KICKER_MISS_CHANCES):
        assert list(chances) == sorted(chances)
        assert all(0.0 < chance < 1.0 for chance in chances)
    assert len(KICKER_MISS_CHANCES) == len(MISS_CHANCES)


@pytest.mark.parametrize(
    ("position", "ahead", "chance"),
    [
        ("K", 1, 0.014),
        ("K", 4, 0.045),
        ("K", 14, 0.123),
        ("K", 20, KICKER_MISS_CHANCES[-1]),
        ("K", 0, 0.0),
        ("QB", 1, 0.055),
        ("DEF", 3, 0.0),
        # A defender has the others' chance.
        ("LB", 3, 0.107),
        ("DB", 1, 0.055),
    ],
)
def test_the_chance_is_a_kicker_s_for_a_kicker_and_none_for_a_defense(
    position: str, ahead: int, chance: float
) -> None:
    assert miss_chance(ahead, position) == chance


@pytest.mark.parametrize(
    ("weeks", "label"),
    [
        ([15], ""),
        ([15, 16], "6% a game"),
        ([15, 16, 17], "6% in week 16, rising to 9% by week 17"),
        ([15, 17], "9% a game"),
        # A trade's weeks can start after this one.
        ([16, 17], "6% in week 16, rising to 9% by week 17"),
    ],
)
def test_the_chances_are_named_for_the_weeks_shown(weeks: list[int], label: str) -> None:
    assert chances_label(15, weeks) == label


def test_a_kicker_s_chances_are_named_for_a_kicker() -> None:
    assert chances_label(15, [15, 16, 17], "K") == "1% in week 16, rising to 3% by week 17"
