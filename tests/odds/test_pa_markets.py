"""The hand-kept list of markets offered in Pennsylvania."""

from pathlib import Path

import pytest

from sportstools.odds.pa_markets import (
    MarketsListError,
    PaMarkets,
    load_pa_markets,
    parse_pa_markets,
)
from tests.markets import entry, write_markets

NFL = "americanfootball_nfl"


def test_each_book_sport_and_market_in_an_entry_is_on_the_list() -> None:
    found = parse_pa_markets(
        entry(("fanduel", "draftkings"), NFL, ("h2h", "spreads"))
        + entry(("draftkings",), "basketball_nba", ("player_points",))
    )

    assert found.entries == {
        ("fanduel", NFL, "h2h"),
        ("fanduel", NFL, "spreads"),
        ("draftkings", NFL, "h2h"),
        ("draftkings", NFL, "spreads"),
        ("draftkings", "basketball_nba", "player_points"),
    }
    assert found.offers("draftkings", "basketball_nba", "player_points")
    # A market is on the list at a book and for a sport, not at every one.
    assert not found.offers("fanduel", "basketball_nba", "player_points")
    assert not found.offers("fanduel", NFL, "totals")


def test_unlisted_names_each_sport_and_market_the_list_lacks_at_a_book() -> None:
    found = parse_pa_markets(entry(("fanduel",), NFL, ("h2h",)))

    assert found.unlisted("fanduel", (NFL,), ("h2h", "totals")) == [(NFL, "totals")]
    assert found.unlisted("fanduel", (NFL, "icehockey_nhl"), ("h2h",)) == [("icehockey_nhl", "h2h")]
    assert found.unlisted("draftkings", (NFL,), ("h2h",)) == [(NFL, "h2h")]


def test_a_note_is_kept_out_of_the_list_and_an_empty_file_lists_nothing() -> None:
    text = entry(("fanduel",), NFL, ("h2h",)) + 'note = "Seen in the app on 2026-12-17."\n'

    assert parse_pa_markets(text).entries == {("fanduel", NFL, "h2h")}
    assert parse_pa_markets("") == PaMarkets(frozenset())


@pytest.mark.parametrize(
    ("text", "problem"),
    [
        (entry(("betrivers",), NFL, ("h2h",)), "entry 1: books.0: Input should be"),
        (entry((), NFL, ("h2h",)), "entry 1: books: name at least one"),
        (entry(("fanduel",), NFL, ()), "entry 1: markets: name at least one"),
        (entry(("fanduel",), NFL, ("h2h", "h2h")), "entry 1: markets: a name is given twice"),
        (entry(("fanduel",), NFL, (" ",)), "entry 1: markets: a name is empty"),
        (entry(("fanduel",), " ", ("h2h",)), "entry 1: sport: a sport needs a name"),
        (entry(("fanduel",), NFL, ("h2h",)) + "state = 'PA'\n", "entry 1: state: Extra"),
        ("[[market]]\nbooks = ['fanduel']\n", "entry 1: sport: Field required"),
        ("markets = 1\n", "the Pennsylvania markets list: markets: Extra"),
    ],
)
def test_a_list_with_a_problem_names_the_entry_and_the_setting(text: str, problem: str) -> None:
    with pytest.raises(MarketsListError, match="has problems") as raised:
        parse_pa_markets(text)

    assert problem in str(raised.value)


def test_a_list_that_is_not_toml_is_an_error() -> None:
    with pytest.raises(MarketsListError, match="is not valid TOML"):
        parse_pa_markets("[[market]\n")


def test_a_list_is_read_from_its_file(tmp_path: Path) -> None:
    path = write_markets(tmp_path / "pa-markets.toml", entry(("fanduel",), NFL, ("h2h",)))

    assert load_pa_markets(path).entries == {("fanduel", NFL, "h2h")}


def test_a_missing_list_is_an_error_that_says_where_it_comes_from(tmp_path: Path) -> None:
    with pytest.raises(MarketsListError, match="no Pennsylvania markets list at") as raised:
        load_pa_markets(tmp_path / "pa-markets.toml")

    assert "SPORTSTOOLS_MARKETS_FILE" in str(raised.value)


def test_a_list_that_cannot_be_read_is_an_error(tmp_path: Path) -> None:
    path = tmp_path / "pa-markets.toml"
    path.write_bytes(b"\xff\xfe not text")

    with pytest.raises(MarketsListError, match=r"could not be read \(UnicodeDecodeError\)"):
        load_pa_markets(path)


def test_the_list_in_the_repository_can_be_read() -> None:
    # It is the owner's to edit, so only its form is checked here, not what it holds.
    path = Path(__file__).parents[2] / "pa-markets.toml"

    assert load_pa_markets(path).entries
