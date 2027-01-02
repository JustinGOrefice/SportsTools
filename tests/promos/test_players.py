"""Placing a prop's player in his game. Every player here is made up."""

from sportstools.promos.players import Placed, Players, from_sleeper
from sportstools.sleeper.models import Player
from tests.promos.builders import event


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
