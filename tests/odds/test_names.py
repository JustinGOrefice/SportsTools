"""Matching two ways of writing a player's name. Every player here is made up."""

import pytest

from sportstools.odds.models import Event
from sportstools.odds.names import fitting, name_key, one_spelling, plain_name, same_player
from tests.promos.builders import book, event, moneyline, points


@pytest.mark.parametrize(
    ("first", "second"),
    [
        ("D.J. Sample", "DJ Sample"),
        ("Sam Sample Jr.", "Sam Sample"),
        ("Sam Sample III", "sam sample"),
        ("Sam Sample-Smith", "Sam Sample Smith"),
        ("Sám O'Sample", "Sam OSample"),
        ("Sam O\u00b4Sample", "Sam O\u2019Sample"),
        ("Sam Sample, Jr.", "Sam Sample"),
        ('Sam "Ace" Sample', "Sam Ace Sample"),
        ("Sam Großsample", "Sam Grosssample"),
        ("\U0001d412am Sample", "Sam Sample"),
        ("Sam Ka\u02bbsample", "Sam Ka'sample"),
        ("Sam Łample", "SAM LAMPLE"),
    ],
)
def test_names_written_two_ways_are_the_same_key(first: str, second: str) -> None:
    assert name_key(first) == name_key(second)


@pytest.mark.parametrize(
    ("letter", "usual"),
    [
        ("ø", "o"),
        ("Ø", "o"),
        # An o with a stroke and an accent, and an ae with an accent.
        ("ǿ", "o"),
        ("ǽ", "ae"),
        ("æ", "ae"),
        ("Œ", "oe"),
        ("Ł", "l"),
        ("đ", "d"),
        ("Ð", "d"),
        ("ħ", "h"),
        ("Ŧ", "t"),
        ("\u0131", "i"),
        ("Þ", "th"),
    ],
)
def test_a_letter_with_no_accent_to_take_off_counts_as_it_is_usually_written(
    letter: str, usual: str
) -> None:
    assert plain_name(f"Sam S{letter}mple Jr.") == f"sam s{usual}mple jr"


def test_a_name_that_is_only_a_suffix_is_kept() -> None:
    assert name_key("V") == "v"


@pytest.mark.parametrize(
    ("first", "second"),
    [
        ("李明", "王芳"),
        ("李明 Sample", "王芳 Sample"),
        ("李明 Jr.", "王芳 Jr."),
        ("Sam Łample", "Sam Ample"),
    ],
)
def test_names_that_a_letter_of_another_alphabet_tells_apart_are_two(
    first: str, second: str
) -> None:
    assert name_key(first) != name_key(second)


def test_a_letter_that_is_no_suffix_where_it_stands_is_kept() -> None:
    assert name_key("Sam V. Sample") == "sam v sample"


def names_in(game: Event) -> list[str | None]:
    """The player of every price on a game, book by book."""
    return [
        outcome.description
        for each in game.books
        for market in each.markets
        for outcome in market.outcomes
    ]


def test_a_player_is_written_one_way_as_the_first_book_named_has_it() -> None:
    game = event(
        book("fanduel", moneyline(-110, -110), points("Sam Sample", 24.5, -110, -110)),
        book("betmgm", points("Sam Sample Jr.", 24.5, -110, -110)),
        book("draftkings", points("SAM SAMPLE", 24.5, -110, -110)),
    )

    assert names_in(one_spelling(game, "betmgm")) == [None, None, *["Sam Sample Jr."] * 6]


def test_the_next_book_named_spells_a_player_the_first_does_not_price() -> None:
    game = event(
        book("pinnacle", points("SAM SAMPLE", 24.5, -110, -110)),
        book("betmgm", points("Sam Sample Jr.", 24.5, -110, -110)),
        book("draftkings", points("Sam Sample Jr", 24.5, -110, -110)),
        book("fanduel", points("Somebody Else", 24.5, -110, -110)),
    )

    spelled = one_spelling(game, "fanduel", "draftkings", "betmgm")

    assert names_in(spelled) == [*["Sam Sample Jr"] * 6, *["Somebody Else"] * 2]


def test_names_with_no_plain_letter_are_not_taken_for_one() -> None:
    game = event(
        book("fanduel", points("李明", 24.5, -110, -110)),
        book("betmgm", points("王芳", 24.5, -110, -110)),
    )

    assert one_spelling(game, "fanduel") == game


def test_two_names_at_one_book_that_a_suffix_tells_apart_are_two_players() -> None:
    game = event(
        book(
            "fanduel",
            points("Sam Sample", 24.5, -110),
            points("Sam Sample Jr", 9.5, -110, key="player_points_alternate"),
        ),
        book("betmgm", points("SAM SAMPLE", 24.5, -110)),
        book("draftkings", points("Sam Sample Jr.", 9.5, -110)),
    )

    # Each is still written one way, as the first book to price him has it.
    assert names_in(one_spelling(game, "fanduel")) == [
        "Sam Sample",
        "Sam Sample Jr",
        "Sam Sample",
        "Sam Sample Jr",
    ]


@pytest.mark.parametrize("first", ["fanduel", "betmgm"])
def test_a_book_that_writes_one_player_two_ways_has_one_player(first: str) -> None:
    game = event(
        book(
            "fanduel",
            points("Sam Sample Jr", 24.5, -110),
            points("Sam Sample Jr.", 9.5, -110, key="player_points_alternate"),
        ),
        book("betmgm", points("Sam Sample", 24.5, -110)),
    )

    one = "Sam Sample" if first == "betmgm" else "Sam Sample Jr"
    assert names_in(one_spelling(game, first)) == [one] * 3


FAMILY = ("Sam Sample", "Sam Sample Jr.", "Tim Sample")


@pytest.mark.parametrize(
    ("given", "means"),
    [
        ("sam sample", ["Sam Sample"]),
        ("SAM SAMPLE JR.", ["Sam Sample Jr."]),
        ("Sam Sample Jr", ["Sam Sample Jr."]),
        ("Tim Sample III", ["Tim Sample"]),
        # Either of the two, as neither is written with that suffix.
        ("Sam Sample II", ["Sam Sample", "Sam Sample Jr."]),
        ("Sample", []),
        ("李明", []),
    ],
)
def test_a_whole_name_is_matched_by_its_suffix_only_as_long_as_that_helps(
    given: str, means: list[str]
) -> None:
    assert same_player(given, FAMILY) == means
    assert not means or fitting(given, FAMILY) == means


@pytest.mark.parametrize(
    ("given", "means"),
    [
        ("sample", list(FAMILY)),
        ("Tim", ["Tim Sample"]),
        ("Sample Jr", ["Sam Sample Jr."]),
        # Nobody has the suffix, so the rest of what was typed counts alone.
        ("Sample III", list(FAMILY)),
        ("Somebody", []),
        ("李明", []),
    ],
)
def test_a_part_of_a_name_fits_each_player_whose_name_holds_it(
    given: str, means: list[str]
) -> None:
    assert fitting(given, FAMILY) == means
    assert same_player(given, FAMILY) == []


def test_a_name_with_no_plain_letter_is_found_as_it_is_written() -> None:
    names = ("李明", "王芳")

    assert same_player("李明", names) == fitting("李", names) == ["李明"]
