"""Adding a promotion to a made-up promotions file, and taking one out of it."""

import os
import tomllib
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import pytest

from sportstools.promos import entry as entry_module
from sportstools.promos import prune
from sportstools.promos.entry import (
    PromoEntryError,
    add_promotion,
    entry,
    remove_promotion,
    toml_table,
)
from sportstools.promos.models import PENNSYLVANIA, PromoFileError, parse_promotions

# The time the engine gives: Eastern, as the books show it.
NOW = datetime(2026, 12, 10, 16, 0, tzinfo=PENNSYLVANIA)
EXAMPLE = Path(__file__).parents[2] / "promos.example.toml"

BONUS = {"name": "Sunday bonus", "book": "fanduel", "kind": "bonus_bet", "amount": 25}
BONUS_TABLE = (
    '[[promotion]]\nname = "Sunday bonus"\nbook = "fanduel"\nkind = "bonus_bet"\namount = 25\n'
)

TYPED = (
    "# My promotions, typed by hand.\n"
    "\n"
    "# The boost at DraftKings.\n"
    "[[promotion]]\n"
    'name = "Boost"   # its own name\n'
    'book = "draftkings"\n'
    'kind = "profit_boost"\n'
    "boost = 30\n"
    "max_stake = 50\n"
    "\n"
    "\n"
)


@pytest.fixture
def path(tmp_path: Path) -> Path:
    return tmp_path / "promos.toml"


def names(path: Path) -> list[str]:
    return [promotion.name for promotion in parse_promotions(path.read_text(encoding="utf-8"))]


def test_a_promotion_added_without_a_file_makes_it(path: Path) -> None:
    said = add_promotion(path, BONUS, NOW)

    assert path.read_text(encoding="utf-8") == BONUS_TABLE
    assert said.splitlines() == [
        "Added to the promotions file:",
        "Sunday bonus: FanDuel bonus bet of $25.00",
        "  No expiry",
    ]
    # The file written beside it took its place, and nothing else is left there.
    assert [file.name for file in path.parent.iterdir()] == ["promos.toml"]


def test_a_promotion_is_added_at_the_end_and_every_line_typed_stays(path: Path) -> None:
    path.write_text(TYPED, encoding="utf-8")

    add_promotion(path, BONUS, NOW)

    assert path.read_text(encoding="utf-8") == TYPED.rstrip() + "\n\n" + BONUS_TABLE
    assert names(path) == ["Boost", "Sunday bonus"]


def test_the_settings_are_written_in_the_example_file_s_order() -> None:
    settings = {
        "terms": "One bet.",
        "expires": "2026-12-20",
        "games": ["Chiefs", "Bills"],
        "min_odds": -200,
        "max_stake": 50,
        "kind": "profit_boost",
        "parlays": True,
        "boost": 30.0,
        "book": "draftkings",
        "name": "Boost",
        "max_extra": None,
    }

    assert toml_table(settings) == (
        "[[promotion]]\n"
        'name = "Boost"\n'
        'book = "draftkings"\n'
        'kind = "profit_boost"\n'
        "boost = 30\n"
        "max_stake = 50\n"
        "parlays = true\n"
        "min_odds = -200\n"
        'games = ["Chiefs", "Bills"]\n'
        "expires = 2026-12-20\n"
        'terms = "One bet."\n'
    )


def test_a_boost_for_each_number_of_legs_is_an_inline_table() -> None:
    settings = {
        "name": "Growing",
        "book": "fanduel",
        "kind": "parlay_boost",
        "boost_by_legs": {"2": 5, "3": 10.5},
        "max_stake": 10,
    }

    _, promotion = entry(settings)

    assert "boost_by_legs = { 2 = 5, 3 = 10.5 }\n" in toml_table(settings)
    assert promotion.model_dump()["boost_by_legs"] == {2: 5.0, 3: 10.5}


@pytest.mark.parametrize(
    ("typed", "written"),
    [
        ("2026-12-20", "2026-12-20"),
        ("2026-12-20T19:00", "2026-12-20T19:00:00"),
        (" 2026-12-20T19:00:30.5 ", "2026-12-20T19:00:30"),
        ("2026-12-20T19:00-05:00", "2026-12-20T19:00:00-05:00"),
        (date(2026, 12, 20), "2026-12-20"),
        (datetime(2026, 12, 20, 19, tzinfo=UTC), "2026-12-20T19:00:00+00:00"),
        ("soon", '"soon"'),
        ("T19:00", '"T19:00"'),
    ],
)
def test_a_moment_is_written_as_toml_s_own_date_or_time(typed: object, written: str) -> None:
    assert f"expires = {written}\n" in toml_table(BONUS | {"expires": typed})


def test_text_that_only_looks_like_a_day_is_kept_as_text() -> None:
    assert 'terms = "2026-12-20"\n' in toml_table(BONUS | {"terms": "2026-12-20"})


def test_text_is_written_on_one_line_and_reads_back_as_typed() -> None:
    terms = 'Say "boost" \\ twice.\nThen\ttab, \x01 and \x7f, and é and 🏈.'

    table = toml_table(BONUS | {"terms": terms, "name": "Odd = name ]]"})

    assert len(table.splitlines()) == len(BONUS) + 2
    (read,) = tomllib.loads(table)["promotion"]
    assert (read["terms"], read["name"]) == (terms, "Odd = name ]]")


@pytest.mark.parametrize(
    ("value", "written"),
    [
        (25.0, "25"),
        (29.5, "29.5"),
        (1e20, "1e+20"),
        (float("inf"), "inf"),
        (float("-inf"), "-inf"),
        (float("nan"), "nan"),
        (-3, "-3"),
    ],
)
def test_a_number_is_written_as_it_reads(value: float, written: str) -> None:
    assert f"point = {written}\n" in toml_table(BONUS | {"point": value})


def test_a_setting_whose_name_toml_would_not_take_bare_is_quoted() -> None:
    table = toml_table(BONUS | {"odd name": 1, "a]\n[[promotion]]": 2})

    (read,) = tomllib.loads(table)["promotion"]
    assert read["odd name"] == 1
    assert read["a]\n[[promotion]]"] == 2


@pytest.mark.parametrize(
    ("settings", "why"),
    [
        (BONUS | {"games": ["Chiefs", None]}, "games: a list cannot hold an empty value"),
        (BONUS | {"terms": "\ud800"}, "a character that cannot be written"),
        (BONUS | {"amount": object()}, "amount: object is not a value the file can hold"),
    ],
)
def test_a_value_toml_cannot_hold_is_refused(
    path: Path, settings: dict[str, Any], why: str
) -> None:
    with pytest.raises(PromoFileError, match=why):
        add_promotion(path, settings, NOW)

    assert not path.exists()


def test_a_table_that_does_not_read_back_is_a_fault_and_adds_nothing(
    path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(entry_module, "toml_table", lambda _: "[[promotion]\n")

    with pytest.raises(PromoFileError, match="could not be written as TOML"):
        add_promotion(path, BONUS, NOW)

    assert not path.exists()


def test_every_example_promotion_reads_back_as_the_example_file_has_it() -> None:
    text = EXAMPLE.read_text(encoding="utf-8")
    tables = tomllib.loads(text)["promotion"]

    promotions = [entry(table)[1] for table in tables]

    assert promotions == parse_promotions(text)


def test_a_promotion_that_cannot_be_used_is_refused_with_what_its_checks_found(
    path: Path,
) -> None:
    path.write_text(TYPED, encoding="utf-8")

    with pytest.raises(PromoEntryError) as refused:
        add_promotion(path, BONUS | {"amount": -5, "min_odds": 300, "max_odds": -200}, NOW)

    assert [(issue["type"], issue["loc"]) for issue in refused.value.issues] == [
        ("greater_than", ("bonus_bet", "amount"))
    ]
    assert str(refused.value) == (
        "the promotion cannot be added:\n  amount: Input should be greater than 0"
    )
    assert path.read_text(encoding="utf-8") == TYPED


def test_a_refusal_of_the_whole_promotion_names_no_setting(path: Path) -> None:
    with pytest.raises(PromoEntryError) as refused:
        add_promotion(path, BONUS | {"min_odds": 300, "max_odds": -200}, NOW)

    assert str(refused.value) == (
        "the promotion cannot be added:\n  min_odds is longer than max_odds"
    )
    assert not path.exists()


@pytest.mark.parametrize(
    ("settings", "why"),
    [
        (BONUS | {"expires": "2026-12-09"}, "Sunday bonus expired Wed Dec 9, 11:59 PM"),
        (
            BONUS | {"kickoff_to": "2026-12-10T13:00"},
            "Sunday bonus is for games that kicked off by Thu Dec 10, 1:00 PM",
        ),
    ],
)
def test_a_promotion_that_is_over_already_is_not_added(
    path: Path, settings: dict[str, Any], why: str
) -> None:
    with pytest.raises(PromoFileError, match=f"^{why} EST, so it was not added$"):
        add_promotion(path, settings, NOW)

    assert not path.exists()


def test_a_name_another_promotion_has_is_not_added(path: Path) -> None:
    path.write_text(TYPED, encoding="utf-8")

    with pytest.raises(PromoFileError, match="has a promotion named ' boost ' already"):
        add_promotion(path, BONUS | {"name": " boost "}, NOW)

    assert path.read_text(encoding="utf-8") == TYPED


OVER = BONUS_TABLE + "expires = 2026-12-06\n"


def test_adding_a_promotion_takes_out_those_that_are_over_and_names_them(path: Path) -> None:
    old = OVER.replace("Sunday bonus", "Old bonus")
    path.write_text(f"{TYPED}# Last week's.\n{old}", encoding="utf-8")

    said = add_promotion(path, BONUS, NOW)

    assert path.read_text(encoding="utf-8") == TYPED.rstrip() + "\n\n" + BONUS_TABLE
    assert said.splitlines() == [
        "Added to the promotions file:",
        "Sunday bonus: FanDuel bonus bet of $25.00",
        "  No expiry",
        "Expired and removed from the promotions file: Old bonus",
    ]


def test_a_promotion_offered_again_is_added_under_the_name_of_one_that_is_over(
    path: Path,
) -> None:
    path.write_text(OVER, encoding="utf-8")

    add_promotion(path, BONUS, NOW)

    assert path.read_text(encoding="utf-8") == BONUS_TABLE


def test_a_promotion_refused_leaves_those_that_are_over_in_the_file(path: Path) -> None:
    typed = TYPED + OVER
    path.write_text(typed, encoding="utf-8")

    with pytest.raises(PromoFileError, match="has a promotion named 'Boost' already"):
        add_promotion(path, BONUS | {"name": "Boost"}, NOW)

    assert path.read_text(encoding="utf-8") == typed


def test_a_file_that_cannot_take_a_table_at_its_end_is_left_alone(path: Path) -> None:
    typed = 'promotion = [{ name = "Inline", book = "fanduel", kind = "bonus_bet", amount = 5 }]\n'
    path.write_text(typed, encoding="utf-8")

    with pytest.raises(PromoFileError, match="could not be added at the end"):
        add_promotion(path, BONUS, NOW)

    assert path.read_text(encoding="utf-8") == typed


def test_a_file_with_problems_is_an_error_and_left_alone(path: Path) -> None:
    path.write_text(TYPED + "stake = 5\n", encoding="utf-8")

    with pytest.raises(PromoFileError, match="the promotions file has problems"):
        add_promotion(path, BONUS, NOW)

    assert path.read_text(encoding="utf-8") == TYPED + "stake = 5\n"


def test_a_file_that_cannot_be_written_is_an_error_and_left_alone(
    path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path.write_text(TYPED, encoding="utf-8")

    def refuse(*_: object, **__: object) -> None:
        raise PermissionError

    monkeypatch.setattr(prune.tempfile, "NamedTemporaryFile", refuse)
    with pytest.raises(PromoFileError, match=r"promos\.toml could not be written$"):
        add_promotion(path, BONUS, NOW)

    assert path.read_text(encoding="utf-8") == TYPED


def test_a_new_file_is_made_where_the_link_to_it_points(tmp_path: Path) -> None:
    real = tmp_path / "real.toml"
    real.write_text(TYPED, encoding="utf-8")
    link = tmp_path / "promos.toml"
    try:
        link.symlink_to(real)
    except OSError as error:
        # Windows lets an account make a link only in Developer Mode or as an administrator
        # (WinError 1314). Anywhere else a link that cannot be made is a fault.
        if os.name != "nt":
            raise
        pytest.skip(f"this account cannot make a link on Windows: {error}")

    add_promotion(link, BONUS, NOW)

    assert link.is_symlink()
    assert names(real) == ["Boost", "Sunday bonus"]


TWO = (
    TYPED
    + "# The bonus bet.\n# Two lines on it.\n"
    + BONUS_TABLE
    + "\n# The last one.\n"
    + BONUS_TABLE.replace("Sunday bonus", "Last bonus")
)


def test_a_promotion_taken_out_goes_with_its_comments_and_the_rest_stays(path: Path) -> None:
    path.write_text(TWO, encoding="utf-8")

    said = remove_promotion(path, "SUNDAY BONUS", NOW)

    assert path.read_text(encoding="utf-8") == (
        TYPED + "# The last one.\n" + BONUS_TABLE.replace("Sunday bonus", "Last bonus")
    )
    assert said.splitlines() == [
        "Removed from the promotions file:",
        "Sunday bonus: FanDuel bonus bet of $25.00",
        "  No expiry",
    ]


def test_taking_a_promotion_out_takes_out_those_that_are_over_too(path: Path) -> None:
    old = OVER.replace("Sunday bonus", "Old bonus")
    path.write_text(f"{TYPED}# Last week's.\n{old}\n{BONUS_TABLE}", encoding="utf-8")

    said = remove_promotion(path, "Sunday bonus", NOW)

    assert path.read_text(encoding="utf-8") == TYPED.rstrip() + "\n"
    assert said.splitlines() == [
        "Removed from the promotions file:",
        "Sunday bonus: FanDuel bonus bet of $25.00",
        "  No expiry",
        "Expired and removed from the promotions file: Old bonus",
    ]


def test_of_two_with_a_name_the_one_that_is_not_over_is_meant(path: Path) -> None:
    path.write_text(f"{TYPED}{OVER}\n{BONUS_TABLE}", encoding="utf-8")

    said = remove_promotion(path, "Sunday bonus", NOW)

    assert path.read_text(encoding="utf-8") == TYPED.rstrip() + "\n"
    assert said.splitlines() == [
        "Removed from the promotions file:",
        "Sunday bonus: FanDuel bonus bet of $25.00",
        "  No expiry",
        "Expired and removed from the promotions file: Sunday bonus",
    ]


def test_a_promotion_that_ended_while_the_page_was_open_is_taken_out_by_its_name(
    path: Path,
) -> None:
    path.write_text(TYPED + OVER, encoding="utf-8")

    said = remove_promotion(path, "Sunday bonus", NOW)

    assert path.read_text(encoding="utf-8") == TYPED.rstrip() + "\n"
    assert said.splitlines() == [
        "Removed from the promotions file:",
        "Sunday bonus: FanDuel bonus bet of $25.00",
        "  Expires Sun Dec 6, 11:59 PM EST",
        "  Expired: it is left out of the recommendations.",
    ]


def test_the_last_promotion_taken_out_leaves_an_empty_file(path: Path) -> None:
    path.write_text(BONUS_TABLE, encoding="utf-8")

    remove_promotion(path, "Sunday bonus", NOW)

    assert path.read_text(encoding="utf-8") == ""


def test_a_name_no_promotion_has_takes_nothing_out(path: Path) -> None:
    path.write_text(TWO, encoding="utf-8")

    with pytest.raises(PromoFileError, match="no promotion in the promotions file is named 'Gone'"):
        remove_promotion(path, "Gone", NOW)

    assert path.read_text(encoding="utf-8") == TWO


def test_a_name_two_promotions_have_takes_neither_out(path: Path) -> None:
    typed = BONUS_TABLE + BONUS_TABLE.replace('"fanduel"', '"draftkings"')
    path.write_text(typed, encoding="utf-8")

    with pytest.raises(PromoFileError, match="2 promotions in the promotions file are named"):
        remove_promotion(path, "Sunday bonus", NOW)

    assert path.read_text(encoding="utf-8") == typed


def test_a_promotion_that_cannot_be_told_apart_is_left_in_the_file(path: Path) -> None:
    typed = 'promotion = [{ name = "Inline", book = "fanduel", kind = "bonus_bet", amount = 5 }]\n'
    path.write_text(typed, encoding="utf-8")

    with pytest.raises(PromoFileError, match="Inline could not be told apart"):
        remove_promotion(path, "Inline", NOW)

    assert path.read_text(encoding="utf-8") == typed


def test_without_a_file_there_is_nothing_to_take_out(path: Path) -> None:
    with pytest.raises(PromoFileError, match="there is no promotions file"):
        remove_promotion(path, "Sunday bonus", NOW)

    assert not path.exists()
