"""The owner's books, which every list of them in the engine has to agree on."""

from typing import get_args

from sportstools.odds.models import BOOK_NAMES, OWNER_BOOKS, OwnerBook, owner_books
from sportstools.promos import sgp_plus
from sportstools.promos.models import HEDGE_BOOKS


def test_every_list_of_the_owners_books_has_the_same_ones() -> None:
    assert get_args(OwnerBook) == OWNER_BOOKS
    assert tuple(BOOK_NAMES) == OWNER_BOOKS
    assert tuple(sgp_plus.NAMES) == OWNER_BOOKS
    assert tuple(HEDGE_BOOKS) == OWNER_BOOKS


def test_the_owners_books_are_named_in_a_sentence() -> None:
    assert owner_books("and") == "FanDuel, DraftKings and BetMGM"
    assert owner_books("or") == "FanDuel, DraftKings or BetMGM"
