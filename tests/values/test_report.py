import pytest

from sportstools.values.report import _ordinal

ORDINALS = [(1, "1st"), (2, "2nd"), (3, "3rd"), (4, "4th"), (11, "11th"), (12, "12th")]
ORDINALS += [(13, "13th"), (21, "21st"), (22, "22nd"), (23, "23rd"), (101, "101st")]


@pytest.mark.parametrize(("number", "text"), [*ORDINALS, (111, "111th")])
def test_ordinals(number: int, text: str) -> None:
    assert _ordinal(number) == text
