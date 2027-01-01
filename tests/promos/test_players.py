"""Placing a prop's player in his game. Every player here is made up."""

import pytest

from sportstools.promos.players import Placed, Players, from_sleeper, name_key, one_spelling
from sportstools.sleeper.models import Player
from tests.promos.builders import book, event, moneyline, points


@pytest.mark.parametrize(
    ("first", "second"),
    [
        ("D.J. Sample", "DJ Sample"),
        ("Sam Sample Jr.", "Sam Sample"),
        ("Sam Sample III", "sam sample"),
        ("Sam Sample-Smith", "Sam Sample Smith"),
        ("Sám O'Sample", "Sam OSample"),
    ],
)
def test_names_written_two_ways_are_the_same_key(first: str, second: str) -> None:
    assert name_key(first) == name_key(second)


def test_a_name_that_is_only_a_suffix_is_kept() -> None:
    assert name_key("V") == "v"


def test_a_player_is_found_on_one_of_his_games_teams() -> None:
    players = Players(
        [
            ("Pat Passer", "Home Team", "QB"),
            ("Pat Passer", "Elsewhere", "WR"),
            ("Rex Runner", "Away Team", "RB"),
        ]
    )

    assert players.find("Pat Passer", event()) == Placed("Home Team", "QB")
    assert players.find("Rex Runner", event()) == Placed("Away Team", "RB")
    assert players.find("Nobody", event()) is None


def test_two_players_of_one_name_in_one_game_are_not_told_apart() -> None:
    players = Players([("Pat Passer", "Home Team", "QB"), ("Pat Passer", "Away Team", "QB")])

    assert players.find("Pat Passer", event()) is None


def test_sleepers_list_gives_each_player_with_a_team_and_a_position() -> None:
    found = from_sleeper(
        {
            "1": Player(player_id="1", full_name="Pat Passer", position="QB", team="KC"),
            "2": Player(player_id="2", full_name="Free Agent", position="QB", team=None),
            "3": Player(player_id="3", full_name="Old Team", position="QB", team="OAK"),
            "4": Player(player_id="4", full_name="No Spot", position=None, team="KC"),
        }
    )
    game = event(home_team="Kansas City Chiefs", away_team="Dallas Cowboys")

    assert found.find("Pat Passer", game) == Placed("Kansas City Chiefs", "QB")
    assert found.find("No Spot", game) is None


def test_a_player_is_written_one_way_as_the_first_book_named_has_it() -> None:
    game = event(
        book("fanduel", moneyline(-110, -110), points("Sam Sample", 24.5, -110, -110)),
        book("betmgm", points("Sam Sample Jr.", 24.5, -110, -110)),
        book("draftkings", points("SAM SAMPLE", 24.5, -110, -110)),
    )

    spelled = one_spelling(game, "betmgm")

    names = [
        outcome.description
        for each in spelled.books
        for market in each.markets
        for outcome in market.outcomes
    ]
    assert names == [None, None, *["Sam Sample Jr."] * 6]


def test_two_spellings_at_one_book_are_two_players() -> None:
    game = event(
        book(
            "fanduel",
            points("Sam Sample", 24.5, -110),
            points("Sam Sample Jr", 9.5, -110, key="player_points_alternate"),
        ),
        book("betmgm", points("SAM SAMPLE", 24.5, -110)),
    )

    assert one_spelling(game, "betmgm") == game
