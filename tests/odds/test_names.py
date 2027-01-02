"""Matching two ways of writing a player's name. Every player here is made up."""

from dataclasses import replace

import pytest

from sportstools.odds.consensus import fair_chances
from sportstools.odds.models import Event, Market
from sportstools.odds.names import (
    closest,
    fitting,
    name_holds,
    name_key,
    one_spelling,
    same_player,
)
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
        # The Catalan l with its dot, which is one letter.
        ("Sam Gaŀla", "Sam Galla"),
        ("SAM GAĿLA", "Sam Gal·la"),
        ("Sam Gaŀla", "Sam Gal.la"),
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
    assert name_key(f"Sam S{letter}mple") == f"sam s{usual}mple"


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


@pytest.mark.parametrize(
    ("name", "typed"),
    [
        ("São Example", "sao ex"),
        ("Sao Example", "SÃO"),
        ("Example SØR", "example sor"),
        ("St. Example", "st. ex"),
        ("A&B Example-Town", "a&b example-t"),
    ],
)
def test_a_team_s_name_holds_a_part_of_it_whatever_the_case_and_accents(
    name: str, typed: str
) -> None:
    assert name_holds(name, typed)


@pytest.mark.parametrize(
    ("name", "typed"),
    [
        ("St. Sample", "St Sample"),
        ("St Sample", "St. Sam"),
        ("St. Sample", "St.Sample"),
        ("D.C. Example", "DC Example"),
        ("D.C. Example", "D C Ex"),
        ("DC Example", "D.C."),
        ("DC Example", "D.C. Ex"),
        ("1. FC Example", "1 FC Example"),
        ("1. FC Example", "1.FC"),
        ("1. FC Example", "FC Example"),
        ("A&B Example", "AB Example"),
        ("A&B Example", "A & B"),
        ("AB Example", "A&B"),
        ("Example-Town", "Example Town"),
        ("Example Town", "Example-Town"),
        ("Example-Town FC", "Town FC"),
        ("Example/Sample", "Example Sample"),
        ("Example Sample", "Example/Sample"),
        ("Example (SA) Seabirds", "Example SA"),
        ("Example (SA) Seabirds", "(SA"),
        ("Sam O'Example", "OExample"),
        ("Sam O'Example", "O Example"),
        ("Sam O'Example", "O\u2019Ex"),
        ("Sam OExample", "O'Example"),
        ("O'Example Town", "Example Town"),
        ("Sample 49ers", "49"),
        # A mark with no letter beside it is looked for as it is.
        ("A&B Example", "&"),
    ],
)
def test_stops_dashes_and_such_do_not_hide_a_team(name: str, typed: str) -> None:
    assert name_holds(name, typed)


@pytest.mark.parametrize(
    ("name", "typed"),
    [
        ("Example Seabirds", "Birds"),
        ("Exampletown-Sample", "town"),
        ("Sample 49ers", "9ers"),
    ],
)
def test_one_word_is_found_at_the_end_of_a_longer_one(name: str, typed: str) -> None:
    assert name_holds(name, typed)


@pytest.mark.parametrize(
    ("name", "typed"),
    [
        # A name typed in more than one word does not begin inside one.
        ("West Example", "St Example"),
        ("West Example", "St. Example"),
        ("Example Seabirds", "ampl"),
        ("Example Town", "ExampleTown"),
        # One with a stop is no end of a longer word.
        ("West Example", "St."),
        # Letters with a mark between them are a whole word, and begin no longer one.
        ("American Example", "A&M"),
        ("A Michigan Sample", "A&M"),
        ("D Cooper Example", "D.C."),
        ("1 FCX Example", "1.FC"),
        ("Example Academy", "Example A.C."),
        # A mark typed alone is in no name without it, nor is one that stands for letters.
        ("Sam Example", "."),
        ("Sam Example", "\u2122"),
        # An accent typed alone, of which a space or nothing is left.
        ("Sam Example", "\u00b4"),
        ("Sam Example", "\u0303"),
    ],
)
def test_a_team_s_name_does_not_hold_what_is_no_part_of_it(name: str, typed: str) -> None:
    assert not name_holds(name, typed)


@pytest.mark.parametrize("mark", ["'", "\u2018", "\u2019", "\u00b4", "`"])
def test_an_apostrophe_does_not_make_two_words_of_one(mark: str) -> None:
    assert name_holds("Sample's Example", f"Sample{mark}s")
    assert not name_holds("Sample State", f"Sample{mark}s")


TEAMS = [
    "Example",
    "Example Town",
    "West Sample",
    "St. Sample",
    "St Sample City",
    "São",
    "São City",
    "Sao Rovers",
    "Sør Town",
    "Sor Rovers",
    "Seabirds",
    "Red Birds",
]


@pytest.mark.parametrize(
    ("typed", "found"),
    [
        # A whole name goes before a part of another, with its stops and accents or without.
        ("example", ["Example"]),
        ("Example T", ["Example Town"]),
        ("St Sample", ["St. Sample"]),
        ("Exam", ["Example", "Example Town"]),
        # That holds where a part of another is written just so, and the whole name is not.
        ("St. Sample C", ["St Sample City"]),
        ("São", ["São"]),
        ("Sao", ["São"]),
        ("Sao C", ["São City"]),
        # Of two parts, one written just so goes before one that is so but for an accent.
        ("Sor", ["Sor Rovers"]),
        ("Sør", ["Sør Town"]),
        # A word that begins with what was typed goes before one that ends with it.
        ("Birds", ["Red Birds"]),
        ("St", ["St Sample City", "St. Sample"]),
        ("Nobody", []),
    ],
)
def test_the_closest_teams_are_the_ones_meant(typed: str, found: list[str]) -> None:
    assert sorted(closest(typed, TEAMS)) == found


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


def one_market(*entries: Market) -> Market:
    """One market with each entry in turn, as of a book that has a player in it more than once."""
    return replace(entries[0], outcomes=tuple(each for entry in entries for each in entry.outcomes))


JR = points("Pat Shooter Jr", 24.5, -105, -115)
JR_STOP = points("Pat Shooter Jr.", 24.5, -105, -115)


def among_three(*markets: Market) -> Event:
    """A game with a book that has these markets, and two others that price the same line."""
    line = points("Pat Shooter Jr", 24.5, -110, -110)
    return event(book("fanduel", *markets), book("betmgm", line), book("pinnacle", line))


@pytest.mark.parametrize(
    "entries",
    [
        (JR, JR_STOP),
        (JR_STOP, JR, points("PAT SHOOTER JR", 24.5, -105, -115)),
        (JR, points("Pat Shooter Jr.", 24.5, -105)),
        (points("Pat Shooter Jr.", 24.5, -105), JR),
        # Each over before each under.
        (replace(JR, outcomes=JR.outcomes[:1]), JR_STOP, replace(JR, outcomes=JR.outcomes[1:])),
    ],
)
def test_a_book_with_a_player_twice_at_the_same_prices_counts_once(
    entries: tuple[Market, ...],
) -> None:
    game = among_three(one_market(*entries))

    chances = fair_chances([one_spelling(game, "betmgm")])

    assert [each.books for each in chances.values()] == [3, 3]
    assert chances == fair_chances([among_three(JR)])


@pytest.mark.parametrize(
    "entries",
    [
        (JR, points("Pat Shooter Jr.", 24.5, -110, -110)),
        # The overs agree, and nothing says which of the unders is right.
        (JR, points("Pat Shooter Jr.", 24.5, -105, -120)),
        (JR, JR_STOP, points("PAT SHOOTER JR", 24.5, 100)),
        # Twice under one spelling, which is how the book has it.
        (JR, JR_STOP, JR_STOP),
    ],
)
def test_a_line_with_two_prices_or_twice_under_one_spelling_is_left_as_it_is(
    entries: tuple[Market, ...],
) -> None:
    both = one_market(*entries)

    spelled = one_spelling(among_three(both))

    assert [each.price for each in spelled.books[0].markets[0].outcomes] == [
        each.price for each in both.outcomes
    ]
    assert [each.books for each in fair_chances([spelled]).values()] == [2, 2]


def test_only_a_player_under_two_spellings_in_one_market_is_put_together() -> None:
    twice = one_market(*[points("Sam Sample", 24.5, -110, -110)] * 2, JR, JR_STOP)
    # The same line in another market, and another line there at the same prices.
    other = points("Pat Shooter Jr", 29.5, -105, -115)
    alternate = replace(one_market(JR_STOP, other), key="player_points_alternate")

    spelled = one_spelling(event(book("fanduel", twice, alternate)))

    assert names_in(spelled) == [*["Sam Sample"] * 4, *["Pat Shooter Jr"] * 6]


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


@pytest.mark.parametrize(
    ("given", "name"),
    [
        ("Sample", "Ann Sample"),
        ("Ann", "Ann Sample"),
        # The first letters of a word, or of the last of several.
        ("Sam", "Ann Sample"),
        ("Ann Sam", "Ann Sample"),
        ("Town Sample", "Ann Example Town Sample"),
        # A dash parts two words, as a space does.
        ("Example", "Ann Sample-Example"),
        ("Sample Ex", "Ann Sample-Example"),
        ("Sample-Ex", "Ann Sample-Example"),
        ("Soren", "Sam Søren"),
        ("DK", "D.K. Madeup"),
        ("D.K. M", "DK Madeup"),
        ("OBr", "Pat O'Brien"),
        ("O'Brien", "Pat OBrien"),
        ("St Sample", "Ann St. Sample"),
        ("Madeup Jr", "D.K. Madeup Jr."),
        ("Madeup III", "D.K. Madeup Jr."),
    ],
)
def test_a_part_of_a_player_s_name_begins_where_a_word_of_it_does(given: str, name: str) -> None:
    assert fitting(given, [name]) == [name]


@pytest.mark.parametrize(
    ("given", "name"),
    [
        ("Ann Sample", "Joann Sample"),
        ("Hall", "Marshall Sample"),
        ("Hall III", "Marshall Sample"),
        # Unlike a team, which is found by the last part of a joined-up name.
        ("Birds", "Ann Seabirds"),
        # A mark inside a word begins no other, or these would be taken for another man.
        ("J. Sample", "A.J. Sample"),
        ("Andre Sample", "De'Andre Sample"),
        ("Brien", "Pat O'Brien"),
    ],
)
def test_a_player_is_not_found_by_what_begins_inside_a_word_of_his_name(
    given: str, name: str
) -> None:
    assert fitting(given, [name]) == []


@pytest.mark.parametrize("given", ["Hall", "Hall III"])
def test_a_surname_inside_another_players_name_does_not_fit_them_both(given: str) -> None:
    assert fitting(given, ["Kim Hall", "Marshall Sample"]) == ["Kim Hall"]


def test_a_name_with_no_plain_letter_is_found_as_it_is_written() -> None:
    names = ("李明", "王芳")

    assert same_player("李明", names) == fitting("李", names) == ["李明"]
