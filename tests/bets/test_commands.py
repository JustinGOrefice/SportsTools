"""Adding a bet to the log once, and what is said of its closing price, over made-up bets. The
commands themselves are tested through the command line, in `test_cli_bets.py`."""

from dataclasses import replace
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest

from sportstools.bets.closing import targets
from sportstools.bets.commands import (
    OPTIONS,
    LoggedBets,
    Namesakes,
    add_bet,
    correct_bet,
    featured_markets,
    history_missed,
    logged_already,
    logged_bets,
    on_same_side,
    smart_bet_in,
    with_blank_notes,
)
from sportstools.bets.history import correction, history_path, removal
from sportstools.bets.log import BetLogError, read_log, write_log
from sportstools.bets.models import Bet
from sportstools.config import Settings
from sportstools.odds.consensus import FairChance
from sportstools.promos.legs import Leg as PricedLeg
from sportstools.smart_bets.finder import SmartBet
from tests.bets.builders import KICKOFF, NOW, bet, parlay, settled
from tests.odds.fakes import EVENT_ID, OTHER_EVENT_ID
from tests.promos.builders import book, event, points
from tests.smart_bets.builders import bet as smart_bet

ONCE = "bet #{id} is that bet already: {bet}"
READ_LEGS = (
    "Run `sportstools bets close` within an hour of each leg's kickoff to read its closing price."
)


def fields(logged: Bet, **changes: Any) -> dict[str, Any]:
    """A bet's fields as they are given to log it: everything but its number."""
    return logged.model_dump(exclude={"id"}) | changes


def add(
    path: Path,
    values: dict[str, Any],
    once: str | None = None,
    namesakes: Namesakes | None = None,
) -> str:
    folder = path.parent
    settings = Settings(
        sleeper_username=None,
        cache_dir=folder / "cache",
        bets_file=path,
        bankroll_file=folder / "bankroll.toml",
    )
    return add_bet(path, values, settings, NOW, fields=OPTIONS, once=once, namesakes=namesakes).text


def change_note(path: Path, note: str) -> None:
    """Correct the note of the one bet in the log."""
    folder = path.parent
    settings = Settings(
        sleeper_username=None,
        cache_dir=folder / "cache",
        bets_file=path,
        bankroll_file=folder / "bankroll.toml",
    )
    correct_bet(path, 1, {"notes": note}, settings, NOW, fields=OPTIONS)


@pytest.fixture
def path(tmp_path: Path) -> Path:
    return tmp_path / "bets.csv"


def test_a_bet_in_the_log_is_found_at_other_odds_stakes_and_times() -> None:
    logged = bet(id=4, notes="Sunday boost")
    again = fields(
        logged, odds=-120, stake=5, placed=NOW, kickoff=KICKOFF + timedelta(hours=1), boost=30
    )

    assert logged_already([bet(id=3), logged], again) == logged


def test_a_settled_bet_is_in_the_log_too() -> None:
    won = settled("won", notes="Sunday boost")

    assert logged_already([won], fields(bet(notes="Sunday boost"))) == won


@pytest.mark.parametrize(
    "change",
    [
        {"book": "draftkings"},
        {"event_id": OTHER_EVENT_ID},
        {"market": "h2h", "point": None},
        {"selection": "Dallas Cowboys"},
        {"point": -7.5},
        {"notes": "Another promotion"},
        {"notes": None},
    ],
)
def test_a_bet_on_another_side_or_for_another_promotion_is_not_that_bet(
    change: dict[str, Any],
) -> None:
    logged = bet(notes="Sunday boost")

    assert logged_already([logged], fields(logged, **change)) is None


def test_a_bet_logged_without_a_note_is_still_found_once_it_has_one() -> None:
    logged, other = bet(id=4), bet(id=3, point=-7.5)
    renamed = bet(id=4, notes="price moved late")
    gone = bet(id=2)
    changes = [correction(logged, "", NOW), removal(gone, "a mistake", NOW)]

    log = with_blank_notes([other, renamed], changes)

    # The bets come first as they are, and one removed is not among them.
    assert log == [other, renamed, logged]
    found = logged_already(log, fields(logged))
    assert found == logged
    under_its_note = logged_already(log, fields(renamed))
    assert under_its_note == renamed


def test_a_promotion_s_bet_is_known_only_by_the_note_it_has_now() -> None:
    first, second = bet(notes="Sunday bonus bet"), bet(notes="Another bonus bet")

    log = with_blank_notes([second], [correction(first, "", NOW)])

    assert log == [second]
    assert logged_already(log, fields(first)) is None


@pytest.mark.parametrize("placed", [{"bonus_bet": True}, {"boost": 50.0}])
def test_a_bet_placed_with_a_promotion_is_not_one_for_none(placed: dict[str, Any]) -> None:
    typed = bet(id=4, **placed)

    assert logged_already([typed], fields(bet())) is None
    assert on_same_side([typed], fields(bet())) == typed
    # A promotion's bet is known by its note, so one typed in with that note and no mark is it.
    noted = bet(id=4, notes="Sunday boost")
    assert logged_already([noted], fields(bet(notes="Sunday boost", **placed))) == noted


def test_a_smart_bet_is_found_in_the_log_read_to_look_for_it(path: Path) -> None:
    listed = smart_bet(+105, 0.52, EVENT_ID, name="Kansas City Chiefs")
    add(path, fields(bet(market="h2h", point=None, stake=12.5)))
    change_note(path, "price moved late")

    found = smart_bet_in(logged_bets(path), listed, NOW)
    other = smart_bet_in(logged_bets(path), smart_bet(+105, 0.52, EVENT_ID), NOW)
    add(path, fields(bet(market="h2h", point=None, stake=8)))
    placed_twice = smart_bet_in(logged_bets(path), listed, NOW)

    assert [(known.id, known.stake) for known in found] == [(1, 12.5)]
    assert other == []
    assert sorted((known.id, known.stake) for known in placed_twice) == [(1, 12.5), (2, 8)]


def test_each_bet_is_in_the_log_once_however_many_notes_it_is_looked_for_by(path: Path) -> None:
    missing = logged_bets(path)
    add(path, fields(bet()))
    change_note(path, "price moved late")

    log = logged_bets(path)

    # No log yet is an empty one, and nothing is wrong with it.
    assert (missing.bets, missing.known, missing.error) == ([], [], None)
    assert log.error is None
    assert [found.notes for found in log.bets] == ["price moved late"]
    assert [found.notes for found in log.known] == ["price moved late", ""]


def test_a_history_that_cannot_be_read_loses_only_the_notes_the_bets_had(path: Path) -> None:
    add(path, fields(bet()))
    change_note(path, "price moved late")
    history_path(path).write_text("not a history", encoding="utf-8")

    log = logged_bets(path)

    assert log.error is None
    assert log.history_error == (
        f"the bet log's history at {history_path(path)} has problems: it has no changed column, "
        "and 11 more problems"
    )
    assert [found.notes for found in log.bets] == ["price moved late"]
    assert log.known == log.bets


@pytest.mark.parametrize(
    ("placed", "matters"),
    [
        ({"notes": "price moved late"}, True),
        # It is known as it is, so the history has nothing to add.
        ({}, False),
        # Neither is the bet listed, whatever its note was.
        ({"notes": "price moved late", "selection": "Dallas Cowboys"}, False),
        ({"notes": "Sunday bonus bet", "bonus_bet": True}, False),
    ],
    ids=["a note", "no note", "another side", "a bonus bet"],
)
def test_a_history_not_read_matters_only_to_a_listed_bet_that_is_in_the_log_but_for_its_note(
    path: Path, placed: dict[str, Any], matters: bool
) -> None:
    add(path, fields(bet(**{"market": "h2h", "point": None} | placed)))
    read = logged_bets(path)
    history_path(path).write_text("not a history", encoding="utf-8")
    not_read = logged_bets(path)
    listed = smart_bet(+105, 0.52, EVENT_ID, name="Kansas City Chiefs")
    found = [replace(listed, logged=known.id) for known in smart_bet_in(not_read, listed, NOW)]

    missed = history_missed(not_read, found or [listed], NOW)
    nothing_listed = history_missed(not_read, [], NOW)
    history_read = history_missed(read, [listed], NOW)

    assert not_read.history_error is not None
    assert missed == (not_read.history_error if matters else None)
    assert (nothing_listed, history_read) == (None, None)


NEEDED = "id,placed,book,event,market,selection,odds,stake"
BAD_ROW = "2026-12-10,fanduel,Cowboys at Chiefs,h2h,Chiefs,-110,0"


@pytest.mark.parametrize(
    ("text", "why"),
    [
        (b"\xff\xfe", "could not be read (UnicodeDecodeError)"),
        (NEEDED.replace("id,", "").encode(), "has problems: it has no id column"),
        (
            f"{NEEDED}\n1,{BAD_ROW}\n2,{BAD_ROW}".encode(),
            "has problems: line 2: stake: Input should be greater than 0, and 1 more problem",
        ),
        (
            f"{NEEDED}\n1,{BAD_ROW}\n2,{BAD_ROW}\n3,{BAD_ROW}".encode(),
            "has problems: line 2: stake: Input should be greater than 0, and 2 more problems",
        ),
    ],
    ids=["not text", "one problem", "two problems", "three problems"],
)
def test_a_log_that_cannot_be_read_says_why_in_one_line(path: Path, text: bytes, why: str) -> None:
    path.write_bytes(text)

    log = logged_bets(path)

    assert log == LoggedBets(error=f"the bet log at {path} {why}")


@pytest.mark.parametrize("note", ["hedge for Sunday bonus", "Bet and get"])
def test_an_open_bet_on_the_same_side_is_found_whatever_its_note(note: str) -> None:
    promoted = bet(id=4, notes=note)
    line, over = bet(id=3, point=-7.5), settled("won", id=2)

    same = on_same_side([line, over, promoted], fields(bet()))

    assert same == promoted
    # It is for a promotion, so it is not the bet for none.
    alike = logged_already([promoted], fields(bet()))
    assert alike is None


def test_a_note_too_long_for_the_log_logs_no_bet_and_leaves_it_readable(path: Path) -> None:
    add(path, fields(bet()))
    before = path.read_bytes()

    with pytest.raises(BetLogError, match="bet #2: its notes cannot have 131,073 characters"):
        add(path, fields(bet(), notes="x" * 131_073))

    assert path.read_bytes() == before
    assert add(path, fields(bet(), notes="as short as ever")).startswith("Logged bet #2")


def test_a_note_corrected_to_one_too_long_leaves_the_bet_as_it_was(path: Path) -> None:
    add(path, fields(bet(notes="as it was")))
    before = path.read_bytes()

    with pytest.raises(BetLogError, match="bet #1: its notes cannot have 131,073 characters"):
        change_note(path, "x" * 131_073)

    assert path.read_bytes() == before
    assert not history_path(path).exists()


def test_a_bet_is_added_once_though_its_note_was_changed_since(path: Path) -> None:
    add(path, fields(bet()), once=ONCE)
    change_note(path, "price moved late")

    with pytest.raises(BetLogError, match="bet #1 is that bet already"):
        add(path, fields(bet()), once=ONCE)


def test_a_parlay_is_found_by_its_legs() -> None:
    logged = parlay(EVENT_ID, OTHER_EVENT_ID, notes="Parlay boost")

    assert logged_already([logged], fields(logged, odds=300, selection="Other words")) == logged
    other = parlay(EVENT_ID, "a-third-game", notes="Parlay boost")
    assert logged_already([logged], fields(other)) is None


def test_a_parlay_is_found_when_a_moved_game_changes_the_order_of_its_legs() -> None:
    logged = parlay(EVENT_ID, OTHER_EVENT_ID, notes="Parlay boost")
    first, second = fields(logged)["legs"]

    assert logged_already([logged], fields(logged, legs=[second, first])) == logged


@pytest.mark.parametrize(
    ("market", "alternate", "side"),
    [
        ("spreads", "alternate_spreads", {"selection": "Kansas City Chiefs", "point": -6.5}),
        ("totals", "alternate_totals", {"selection": "Over", "point": 47.5}),
        (
            "player_pass_yds",
            "player_pass_yds_alternate",
            {"selection": "Over", "player": "Quinn Backer", "point": 251.5},
        ),
    ],
)
def test_a_line_the_book_now_shows_in_the_other_market_is_the_same_bet(
    market: str, alternate: str, side: dict[str, Any]
) -> None:
    logged = bet(market=market, notes="Sunday boost", **side)

    assert logged_already([logged], fields(logged, market=alternate)) == logged


PROP = {
    "market": "player_pass_yds",
    "selection": "Over",
    "player": "Quinn Backer",
    "point": 251.5,
}


@pytest.mark.parametrize(
    "typed",
    [
        {"selection": "over"},
        {"player": "quinn backer"},
        {"selection": "OVER"},
        {"player": "Quinn Backer Jr."},
        {"player": "Quinn Bäcker"},
    ],
)
def test_a_prop_typed_in_another_case_or_spelling_is_the_same_bet(typed: dict[str, Any]) -> None:
    logged = bet(notes="Sunday boost", **(PROP | typed))

    assert logged_already([logged], fields(logged, **PROP)) == logged


def test_two_names_with_no_letter_the_key_keeps_are_two_players() -> None:
    logged = bet(**(PROP | {"player": "山田"}))

    assert logged_already([logged], fields(logged, player="田中")) is None
    assert logged_already([logged], fields(logged)) == logged


FATHER, SON = "Pat Shooter", "Pat Shooter Jr."
YARDS, POINTS = "player_pass_yds", "player_points"


@pytest.mark.parametrize(
    ("typed", "wanted", "listed"),
    [
        (FATHER, SON, (FATHER, SON)),
        (SON, FATHER, (FATHER, SON)),
        ("pat-shooter", SON, (FATHER, SON)),
        ("PAT SHOOTER JR", FATHER, (FATHER, SON)),
        ("Pat Shooter Sr.", SON, ("Pat Shooter Sr.", SON)),
    ],
)
def test_two_players_a_book_lists_are_two_bets_though_only_a_suffix_tells_them_apart(
    typed: str, wanted: str, listed: tuple[str, ...]
) -> None:
    logged = bet(**(PROP | {"player": typed}))

    found = logged_already([logged], fields(logged, player=wanted), {(EVENT_ID, YARDS): listed})

    assert found is None


@pytest.mark.parametrize(
    ("typed", "wanted", "namesakes"),
    [
        # A suffix left out, and no book that lists two players of the name.
        (FATHER, SON, {(EVENT_ID, YARDS): (SON,)}),
        (SON, FATHER, {(EVENT_ID, YARDS): (FATHER,)}),
        # Nothing is known of this game's prices.
        (FATHER, SON, {}),
        (FATHER, SON, {(OTHER_EVENT_ID, YARDS): (FATHER, SON)}),
        # An accent, a stop or a dash never makes two players.
        ("Pat Shooter Jr", SON, {(EVENT_ID, YARDS): (FATHER, SON)}),
        ("PÁT SHOOTER JR.", SON, {(EVENT_ID, YARDS): (FATHER, SON)}),
        ("Pat-Shooter", FATHER, {(EVENT_ID, YARDS): (FATHER, SON)}),
        # Nor do two books that each write the son's name, or both names, their own way.
        ("Pat Shooter Jr", SON, {(EVENT_ID, YARDS): (FATHER, SON, "Pat Shooter Jr")}),
        (
            "Jose Shooter",
            "José Shooter",
            {
                (EVENT_ID, YARDS): (
                    "José Shooter",
                    "José Shooter Jr.",
                    "Jose Shooter",
                    "Jose Shooter Jr",
                )
            },
        ),
        # It can be either of them, so it is not known to be the other.
        (FATHER, SON, {(EVENT_ID, YARDS): (SON, "Pat Shooter Sr.")}),
    ],
    ids=[
        "typed without it",
        "typed with it",
        "no prices",
        "another game",
        "a stop",
        "an accent",
        "a dash",
        "two spellings of the son",
        "two spellings of both",
        "a Jr. and a Sr.",
    ],
)
def test_one_bet_is_found_where_two_names_are_not_known_to_be_two_players(
    typed: str, wanted: str, namesakes: dict[tuple[str, str], tuple[str, ...]]
) -> None:
    logged = bet(**(PROP | {"player": typed}))

    assert logged_already([logged], fields(logged, player=wanted), namesakes) == logged


@pytest.mark.parametrize("open_only", [False, True])
def test_with_a_bet_on_each_in_the_log_the_one_by_his_own_name_is_found(open_only: bool) -> None:
    """Once no book lists both, either name could be either's."""
    father, son = (bet(**(PROP | {"id": n, "player": name})) for n, name in ((1, FATHER), (2, SON)))
    find = on_same_side if open_only else logged_already

    for log in ([father, son], [son, father]):
        assert find(log, fields(father)) == father
        assert find(log, fields(son)) == son
        assert find(log, fields(son, player="PAT SHOOTER JR")) == son
    # A third name fits neither better, so the first in the log is given.
    assert find([father, son], fields(son, player="Pat Shooter Sr.")) == father


def listed_both(over: float = +105) -> SmartBet:
    """A smart bet on a son, in a game where a book lists his father too."""
    game = event(
        book("fanduel", points(SON, 24.5, over, -130)),
        book("pinnacle", points(SON, 24.5, -110, -110), points(FATHER, 24.5, -110, -110)),
        event_id=EVENT_ID,
    )
    priced = game.books[0].markets[0]
    leg = PricedLeg(
        game, "fanduel", priced.key, priced.outcomes[0], priced.updated, FairChance(0.52, 6)
    )
    return SmartBet(leg)


ON_FATHER = {"market": "player_points", "selection": "Over", "player": FATHER, "point": 24.5}


def test_a_smart_bet_on_a_son_is_not_his_father_s_in_the_log(path: Path) -> None:
    add(path, fields(bet(**ON_FATHER)))
    add(path, fields(bet(**ON_FATHER | {"player": "Pat Shooter Jr"})))

    found = smart_bet_in(logged_bets(path), listed_both(), NOW)

    assert [known.id for known in found] == [2]


def test_a_father_s_bonus_bet_is_not_on_the_same_side_as_his_son_s_bet() -> None:
    bonus = bet(**ON_FATHER, bonus_bet=True)
    wanted = fields(bet(**ON_FATHER), player=SON)

    assert on_same_side([bonus], wanted) == bonus
    assert on_same_side([bonus], wanted, {(EVENT_ID, POINTS): (FATHER, SON)}) is None


def test_a_history_not_read_does_not_matter_to_a_son_whose_father_s_bet_has_a_note(
    path: Path,
) -> None:
    add(path, fields(bet(**ON_FATHER, notes="price moved late")))
    history_path(path).write_text("not a history", encoding="utf-8")
    log = logged_bets(path)

    assert log.history_error is not None
    assert history_missed(log, [listed_both()], NOW) is None


def test_a_son_s_bet_is_added_once_beside_his_father_s(path: Path) -> None:
    add(path, fields(bet(**ON_FATHER)))
    son = fields(bet(**ON_FATHER), player=SON)

    with pytest.raises(BetLogError, match="bet #1 is that bet already"):
        add(path, son, ONCE)
    add(path, son, ONCE, {(EVENT_ID, POINTS): (FATHER, SON)})
    with pytest.raises(BetLogError, match="bet #2 is that bet already"):
        add(path, son | {"player": "Pat Shooter Jr"}, ONCE, {(EVENT_ID, POINTS): (FATHER, SON)})

    assert [each.player for each in read_log(path)] == [FATHER, SON]


def same_game(**prop: Any) -> Bet:
    """A parlay of a team and a player's prop in one game, every leg matched."""
    whole = parlay(EVENT_ID, EVENT_ID, kickoff=KICKOFF, notes="same-game parlay for Boost")
    team, other = whole.legs
    return whole.model_copy(update={"legs": (team, other.model_copy(update=PROP | prop))})


@pytest.mark.parametrize("typed", [{"selection": "over"}, {"player": "quinn backer"}])
def test_a_parlay_is_found_once_its_last_leg_is_matched_in_another_case(
    typed: dict[str, Any],
) -> None:
    offered = fields(same_game())
    matched = same_game(**typed)
    half = matched.model_copy(update={"legs": matched.legs[:1]})

    assert logged_already([half], offered) == half
    assert logged_already([matched], offered) == matched


def test_a_parlay_on_a_son_is_not_the_one_on_his_father() -> None:
    both_listed = {(EVENT_ID, YARDS): (FATHER, SON)}
    father, son = same_game(player=FATHER), same_game(player=SON)
    typed = same_game(player="pat shooter jr")

    assert logged_already([father], fields(son), both_listed) is None
    assert logged_already([father, typed], fields(son), both_listed) == typed
    assert logged_already([father], fields(son), {(EVENT_ID, YARDS): (SON,)}) == father


def test_two_players_in_one_leg_s_market_are_not_two_in_another_leg_s() -> None:
    """A book lists the father's points and not his yards, so a name typed without its "Jr." is
    the son's in the leg on yards."""
    yards = same_game(player=SON)
    on_points = yards.legs[1].model_copy(update={"market": POINTS})
    whole = yards.model_copy(update={"legs": (on_points, yards.legs[1])})
    typed = whole.model_copy(
        update={"legs": (on_points, yards.legs[1].model_copy(update={"player": FATHER}))}
    )

    both = (FATHER, SON)
    assert logged_already([typed], fields(whole), {(EVENT_ID, POINTS): both}) == typed
    assert logged_already([typed], fields(whole), {(EVENT_ID, YARDS): both}) is None


def test_a_parlay_on_a_father_and_his_son_is_found_whichever_leg_is_first() -> None:
    whole = same_game(player=FATHER)
    on_son = whole.legs[1].model_copy(update={"player": SON})
    logged = whole.model_copy(update={"legs": (on_son, whole.legs[1]), "leg_count": 2})
    wanted = fields(logged, legs=list(reversed(fields(logged)["legs"])))

    assert logged_already([logged], wanted, {(EVENT_ID, YARDS): (FATHER, SON)}) == logged


def one_line(*players: str) -> Bet:
    """A parlay with a leg on each player, all on one side of one line in one game."""
    whole = same_game()
    legs = tuple(whole.legs[1].model_copy(update={"player": each}) for each in players)
    return whole.model_copy(update={"legs": legs, "leg_count": len(legs)})


SENIOR, THIRD, FOURTH = "Pat Shooter Sr.", "Pat Shooter III", "Pat Shooter IV"


@pytest.mark.parametrize(
    ("first", "second"),
    [
        ((FATHER, SON), (SON, SENIOR)),
        ((FATHER, SENIOR), (SON, SENIOR)),
        ((FATHER, SON, THIRD), (SON, SENIOR, THIRD)),
    ],
)
def test_a_parlay_on_two_of_one_name_is_found_with_a_suffix_left_out(
    first: tuple[str, ...], second: tuple[str, ...]
) -> None:
    listed = {(EVENT_ID, YARDS): (SON, SENIOR, THIRD)}

    for one, other in ((first, second), (second, first)):
        logged, wanted = one_line(*one), one_line(*other)
        turned = one_line(*other[::-1])
        assert logged_already([logged], fields(wanted), listed) == logged
        assert logged_already([logged], fields(turned), listed) == logged


@pytest.mark.parametrize(
    ("first", "second"),
    [
        ((FATHER, THIRD), (SON, SENIOR)),
        # Both on the father is not one on him and one on his son.
        ((SENIOR, "PAT SHOOTER SR"), (SON, SENIOR)),
        # Each leg could be one of the other parlay's, but not each a different one.
        ((FATHER, SON, SENIOR), (FATHER, THIRD, FOURTH)),
    ],
)
def test_a_parlay_on_others_of_one_name_is_another_parlay(
    first: tuple[str, ...], second: tuple[str, ...]
) -> None:
    listed = {(EVENT_ID, YARDS): (SON, SENIOR, THIRD, FOURTH)}

    for one, other in ((first, second), (second, first)):
        assert logged_already([one_line(*one)], fields(one_line(*other)), listed) is None


def test_a_parlay_with_its_two_numbers_the_other_way_round_is_another_parlay() -> None:
    """A father's leg at one number is never set beside his son's at another."""

    def parlay(lower: str, higher: str) -> Bet:
        both = one_line(lower, higher)
        second = both.legs[1].model_copy(update={"point": 274.5})
        return both.model_copy(update={"legs": (both.legs[0], second)})

    logged, wanted = parlay(FATHER, SON), fields(parlay(SON, FATHER))

    assert logged_already([logged], wanted, {(EVENT_ID, YARDS): (FATHER, SON)}) is None
    assert logged_already([logged], fields(logged), {(EVENT_ID, YARDS): (FATHER, SON)}) == logged


def test_of_two_parlays_on_one_name_the_one_with_the_same_suffixes_is_found() -> None:
    """Once no book lists both, the legs of either could be the other's."""
    bare, whole = one_line(FATHER, SON), one_line(SENIOR, SON)

    for log in ([bare, whole], [whole, bare]):
        assert logged_already(log, fields(one_line(SON, SENIOR))) == whole


@pytest.mark.parametrize(
    "other",
    [
        {"selection": "under"},
        {"player": "another backer"},
        {"point": 260.5},
        {"market": "player_rush_yds"},
    ],
)
def test_a_parlay_with_another_prop_is_another_parlay(other: dict[str, Any]) -> None:
    assert logged_already([same_game(**other)], fields(same_game())) is None


def test_a_parlay_typed_in_is_found_by_its_words_until_its_legs_are_matched() -> None:
    whole = parlay(EVENT_ID, OTHER_EVENT_ID, kickoff=KICKOFF, notes="same-game parlay for Boost")
    typed = whole.model_copy(update={"legs": ()})
    half = whole.model_copy(update={"legs": whole.legs[:1]})

    assert logged_already([typed], fields(whole)) == typed
    assert logged_already([half], fields(whole, odds=300, stake=5)) == half
    # The game moved to later that day after the parlay was typed in.
    later = fields(whole, kickoff=KICKOFF + timedelta(hours=3))
    assert logged_already([typed], later) == typed
    assert logged_already([half], later) == half


@pytest.mark.parametrize(
    "change",
    [
        {"book": "draftkings"},
        {"notes": "same-game parlay for Another boost"},
        {"selection": "Other words"},
        {"event": "Other teams"},
        {"kickoff": KICKOFF + timedelta(days=1)},
        {"kickoff": None},
    ],
)
def test_a_parlay_typed_in_with_other_words_is_not_that_parlay(change: dict[str, Any]) -> None:
    whole = parlay(EVENT_ID, OTHER_EVENT_ID, kickoff=KICKOFF, notes="same-game parlay for Boost")
    typed = whole.model_copy(update={"legs": (), **change})

    assert logged_already([typed], fields(whole)) is None


def test_a_parlay_with_all_its_legs_goes_by_them_and_not_by_its_words() -> None:
    whole = parlay(EVENT_ID, OTHER_EVENT_ID, notes="Parlay boost")
    other = parlay(EVENT_ID, "a-third-game", notes="Parlay boost")
    assert (whole.event, whole.selection) == (other.event, other.selection)

    assert logged_already([whole], fields(other)) is None


def test_values_that_make_no_bet_are_in_no_log() -> None:
    assert logged_already([bet()], fields(bet(), odds=50)) is None


def test_a_bet_added_once_is_refused_the_second_time(path: Path) -> None:
    values = fields(bet(notes="Sunday boost"))
    first = add(path, values, ONCE)

    with pytest.raises(BetLogError) as refused:
        add(path, values | {"odds": -120}, ONCE)

    assert first.startswith("Logged bet #1")
    assert str(refused.value) == (
        "bet #1 is that bet already: Kansas City Chiefs -6.5 -110 at FanDuel, $20.00"
    )
    assert len(read_log(path)) == 1


def test_without_that_the_same_bet_is_added_again(path: Path) -> None:
    values = fields(bet())
    add(path, values)
    add(path, values)

    assert [each.id for each in read_log(path)] == [1, 2]


def test_a_parlay_logged_with_every_leg_on_its_game_says_when_to_read_its_legs(
    path: Path,
) -> None:
    text = add(path, fields(parlay(EVENT_ID, OTHER_EVENT_ID)))

    assert text.splitlines()[-1] == READ_LEGS


def test_a_parlay_with_a_leg_left_to_match_still_says_to_match_it(path: Path) -> None:
    text = add(path, fields(parlay(EVENT_ID, leg_count=2)))

    assert "sportstools bets leg 1" in text


def test_a_parlay_with_a_leg_no_close_is_read_for_says_so_and_not_to_match_it(
    path: Path,
) -> None:
    values = fields(parlay(EVENT_ID, OTHER_EVENT_ID))
    values["legs"][1]["market"] = "h2h_h1"

    text = add(path, values)

    assert text.splitlines()[-1] == (
        "It will not get a closing price. No closing price is read for one of its legs: that "
        "needs a moneyline, a spread, a total, an alternate line or a player prop, with its line."
    )


def test_a_sport_s_markets_are_those_of_its_own_legs(path: Path) -> None:
    both = parlay(EVENT_ID, OTHER_EVENT_ID)
    first, second = both.legs
    update = {"sport": "basketball_nba", "market": "totals", "selection": "Over", "point": 220.5}
    mixed = both.model_copy(update={"legs": (first, second.model_copy(update=update))})
    write_log(path, [mixed])
    (logged,) = read_log(path)

    assert featured_markets(targets(logged)) == {
        "americanfootball_nfl": ["h2h"],
        "basketball_nba": ["totals"],
    }
