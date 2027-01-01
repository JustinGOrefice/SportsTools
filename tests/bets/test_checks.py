from typing import Any

import pytest
from pydantic import BaseModel, ValidationError
from pydantic_core import ErrorDetails

from sportstools.api.reports import BetIn, SettleIn
from sportstools.bets.checks import VALUES, cannot_save, problem
from sportstools.bets.models import Bet
from tests.bets.builders import bet

# A bet as the log holds it, to change one value of until it is refused.
BET = bet().model_dump()


def refusal(model: type[BaseModel], values: dict[str, Any]) -> str:
    with pytest.raises(ValidationError) as error:
        model.model_validate(values)
    return cannot_save(error.value.errors())


@pytest.mark.parametrize(
    ("values", "problems"),
    [
        ({"stake": None}, ["The bet needs its stake."]),
        ({"selection": ""}, ["The bet needs its pick."]),
        ({"book": "betrivers"}, ["The book is FanDuel, DraftKings, BetMGM or Fanatics."]),
        ({"stake": 0, "boost": 0}, [
            "A profit boost is a percentage, more than 0 and at most 1000.",
            "The stake is a number of dollars, more than 0.",
        ]),
        ({"odds": 50}, ["American odds are at least +100 or at most -100, not 50.0."]),
        ({"boost_cap": 25}, ["A boost cap needs a profit boost."]),
        ({"result": "lost", "payout": 5}, ["A lost bet pays nothing."]),
        ({"market": "parlay", "leg_count": 1}, ["A parlay has a whole number of legs, 2 or more."]),
    ],
)  # fmt: skip
def test_a_bet_s_problems_are_said_in_plain_words_one_to_a_line(
    values: dict[str, Any], problems: list[str]
) -> None:
    assert refusal(Bet, BET | values) == "\n  ".join(["the bet cannot be saved:", *problems])


def test_a_value_without_words_of_its_own_is_named_as_it_was_given() -> None:
    legs = [{"event": "A game"}]

    assert refusal(Bet, BET | {"market": "parlay", "leg_count": 2, "legs": legs}).startswith(
        "the bet cannot be saved:\n  legs.0.event_id: Field required\n"
    )


def test_a_value_the_request_does_not_take_is_named_as_it_was_given() -> None:
    # A stake has words of its own, but a settlement takes none.
    assert refusal(SettleIn, {"version": "0", "result": "won", "stake": 5}) == (
        "the bet cannot be saved:\n  stake: Extra inputs are not permitted"
    )


def test_a_place_s_first_parts_can_be_skipped() -> None:
    issue: ErrorDetails = {"type": "missing", "loc": ("body", "pick"), "msg": "", "input": {}}

    assert cannot_save([issue], skip=1) == "the bet cannot be saved:\n  The bet needs its pick."


def test_words_that_are_a_sentence_already_are_kept_as_they_are() -> None:
    issue: ErrorDetails = {
        "type": "value_error",
        "loc": (),
        "msg": "Value error, Done.",
        "input": {},
    }

    assert problem("", issue) == "Done."


# The request's values that are not said in plain words: the times have the words of the
# caller's fields (`bets/commands.py`, `Fields`), a checkbox, a note or a reason cannot be
# wrong, and the version and the form's id are the page's own: one is sent with each bet as the
# page showed it, and the other with each form as it was filled in.
UNSAID = {"kickoff", "placed", "on", "bonus_bet", "note", "reason", "version", "form_id"}


@pytest.mark.parametrize("request_model", [BetIn, SettleIn])
def test_every_value_the_page_sends_has_words_of_its_own(request_model: type[BaseModel]) -> None:
    assert set(request_model.model_fields) - UNSAID <= VALUES.keys()
