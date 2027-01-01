"""The owner's books and the bet log's, which every list of them in the engine has to agree on."""

from typing import get_args

from sportstools.odds.models import (
    BOOK_NAMES,
    LOG_BOOKS,
    OWNER_BOOKS,
    LogBook,
    OwnerBook,
    log_books,
    owner_books,
)
from sportstools.promos import sgp_plus
from sportstools.promos.models import HEDGE_BOOKS


def test_every_list_of_the_owners_books_has_the_same_ones() -> None:
    assert get_args(OwnerBook) == OWNER_BOOKS
    assert tuple(sgp_plus.NAMES) == OWNER_BOOKS
    assert tuple(HEDGE_BOOKS) == OWNER_BOOKS


def test_the_bet_log_takes_every_book_of_the_owners_and_each_has_a_name() -> None:
    assert get_args(LogBook) == LOG_BOOKS
    assert LOG_BOOKS[: len(OWNER_BOOKS)] == OWNER_BOOKS
    assert tuple(BOOK_NAMES) == LOG_BOOKS


def test_the_books_are_named_in_a_sentence() -> None:
    assert owner_books("and") == "FanDuel, DraftKings and BetMGM"
    assert owner_books("or") == "FanDuel, DraftKings or BetMGM"
    assert log_books("or") == "FanDuel, DraftKings, BetMGM or Fanatics"
