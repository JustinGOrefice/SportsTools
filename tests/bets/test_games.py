"""Which game and which side a typed team is, among the games listed. Every team is made up."""

import pytest

from sportstools.bets.games import side_of, team_games
from sportstools.bets.log import BetLogError
from sportstools.odds.models import Event
from tests.promos.builders import event

SAO = event(home_team="São Example", away_team="Other Example FC")
SOR = event(home_team="1. FC Sør-Town", away_team="Sao Sample", event_id="game-2")
GAMES = [SAO, SOR]


@pytest.mark.parametrize(
    ("typed", "game"),
    [
        ("Sao Example", SAO),
        ("são example", SAO),
        ("SOR-TOWN", SOR),
        ("1. FC Sor", SOR),
        ("other", SAO),
    ],
)
def test_a_team_is_found_without_its_accents(typed: str, game: Event) -> None:
    assert team_games(GAMES, typed, "") == [game]


@pytest.mark.parametrize(("typed", "game"), [("SÃO", SAO), ("Sao", SOR)])
def test_a_team_written_as_it_is_typed_goes_before_one_that_differs_by_an_accent(
    typed: str, game: Event
) -> None:
    assert team_games(GAMES, typed, "") == [game]


def test_a_name_without_its_accent_that_fits_two_teams_names_both() -> None:
    games = [SAO, event(home_team="São Sample", away_team=None, event_id="game-2")]

    with pytest.raises(BetLogError) as refused:
        team_games(games, "Sao", "")

    assert str(refused.value) == (
        "Sao fits more than one team: São Example, São Sample. Say which."
    )


@pytest.mark.parametrize("typed", ["", "  "])
def test_a_blank_is_no_team_s_name(typed: str) -> None:
    with pytest.raises(BetLogError, match=r"^name the game by one of its teams$"):
        team_games(GAMES, typed, "Check the name.")


@pytest.mark.parametrize("market", ["h2h", "alternate_spreads"])
def test_a_side_is_found_without_its_accents(market: str) -> None:
    teams = ["Other Example FC", "São Example"]

    assert side_of(market, "Sao Example", teams) == "São Example"


def test_a_side_written_as_it_is_typed_goes_before_one_that_differs_by_an_accent() -> None:
    assert side_of("h2h", "Sao", ["Sao Sample", "São Example"]) == "Sao Sample"


WHOLE = event(home_team="Example", away_team="West Sample")
PART = event(home_team="Example Town", away_team="St. Sample", event_id="game-2")


@pytest.mark.parametrize(
    ("typed", "game"),
    [
        ("Example", WHOLE),
        ("Example T", PART),
        ("St Sample", PART),
        ("St. Sample", PART),
        ("West S", WHOLE),
    ],
)
def test_a_whole_name_goes_before_a_part_and_a_word_s_start_before_its_middle(
    typed: str, game: Event
) -> None:
    assert team_games([WHOLE, PART], typed, "") == [game]


def test_a_name_in_two_words_is_not_found_from_the_middle_of_one() -> None:
    with pytest.raises(BetLogError, match="no listed game has a team called St Sample"):
        team_games([WHOLE], "St Sample", "")


@pytest.mark.parametrize(
    ("typed", "teams", "side"),
    [
        ("Example", ["Example Town", "Example"], "Example"),
        ("St Sample", ["West Sample", "St. Sample"], "St. Sample"),
        ("Birds", ["Seabirds", "Example"], "Seabirds"),
    ],
)
def test_a_side_is_found_as_its_game_is(typed: str, teams: list[str], side: str) -> None:
    assert side_of("h2h", typed, teams) == side
