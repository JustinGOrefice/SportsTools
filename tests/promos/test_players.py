"""Placing a prop's player in his game. Every player here is made up."""

import pytest

from sportstools.odds.models import Event
from sportstools.odds.names import one_spelling
from sportstools.promos.players import Placed, Players, from_sleeper, told_apart
from sportstools.sleeper.models import Player
from tests.promos.builders import book, event, moneyline, points

FATHER = ("Pat Shooter", "Home Team", "WR")
SON = ("Pat Shooter Jr.", "Away Team", "RB")


def found(players: Players, name: str, game: Event | None = None) -> Placed | None:
    game = one_spelling(game or event())
    return players.find(name, game, told_apart(game))


def priced(*books: tuple[str, ...]) -> Event:
    """A game with a book for each group of names, which prices the points of each of them."""
    return event(
        *(
            book(
                f"book {index}",
                moneyline(-110, -110),
                *(points(name, 24.5, -110) for name in names),
            )
            for index, names in enumerate(books)
        )
    )


def test_a_player_is_found_on_one_of_his_games_teams() -> None:
    players = Players(
        [
            ("Pat Passer", "Home Team", "QB"),
            ("Pat Passer", "Elsewhere", "WR"),
            ("Rex Runner", "Away Team", "RB"),
        ]
    )

    assert found(players, "Pat Passer") == Placed("Home Team", "QB")
    assert found(players, "Rex Runner") == Placed("Away Team", "RB")
    assert found(players, "Nobody") is None


@pytest.mark.parametrize("other", ["T.J. Sample", "TJ Sample", "T.J. Sámple"])
def test_two_players_of_one_name_in_one_game_are_not_told_apart(other: str) -> None:
    players = Players([("T.J. Sample", "Home Team", "QB"), (other, "Away Team", "QB")])

    assert found(players, "T.J. Sample") is None
    assert found(players, other) is None


@pytest.mark.parametrize("team", ["Away Team", "Home Team"])
@pytest.mark.parametrize("game", [event(), priced(("Pat Shooter", "Pat Shooter Jr"))])
def test_a_father_and_a_son_in_one_game_are_each_found(team: str, game: Event) -> None:
    players = Players([FATHER, ("Pat Shooter Jr.", team, "RB")])

    assert found(players, "Pat Shooter", game) == Placed("Home Team", "WR")
    assert found(players, "Pat Shooter Jr", game) == Placed(team, "RB")
    # The suffix is neither's.
    assert found(players, "Pat Shooter III", game) is None


@pytest.mark.parametrize(("listed", "other"), [(FATHER, SON), (SON, FATHER)])
def test_a_suffix_only_one_source_writes_does_not_matter(
    listed: tuple[str, str, str], other: tuple[str, str, str]
) -> None:
    players, (_, *placed) = Players([listed]), listed

    # Two books that write him in two ways price one player, and so does one that writes him both
    # with a stop and without.
    for game in (
        event(),
        priced((other[0],)),
        priced((listed[0],), (other[0],)),
        priced((other[0], other[0].replace(".", ""))),
    ):
        assert found(players, other[0], game) == Placed(*placed)


@pytest.mark.parametrize(("listed", "other"), [(FATHER, SON), (SON, FATHER)])
def test_of_two_players_a_game_prices_the_one_sleeper_does_not_list_is_not_found(
    listed: tuple[str, str, str], other: tuple[str, str, str]
) -> None:
    players, (_, *placed) = Players([listed]), listed
    # Any one book that prices them both tells them apart.
    game = priced((other[0],), ("Pat Shooter Jr", "Pat Shooter"))

    assert found(players, other[0], game) is None
    assert found(players, listed[0], game) == Placed(*placed)


def test_sleepers_list_gives_each_player_with_a_team_and_a_position() -> None:
    players = from_sleeper(
        {
            "1": Player(player_id="1", full_name="Pat Passer", position="QB", team="KC"),
            "2": Player(player_id="2", full_name="Free Agent", position="QB", team=None),
            "3": Player(player_id="3", full_name="Old Team", position="QB", team="OAK"),
            "4": Player(player_id="4", full_name="No Spot", position=None, team="KC"),
        }
    )
    game = event(home_team="Kansas City Chiefs", away_team="Dallas Cowboys")

    assert found(players, "Pat Passer", game) == Placed("Kansas City Chiefs", "QB")
    assert found(players, "No Spot", game) is None
