from dataclasses import replace

from sportstools.draft.board import (
    Turn,
    available,
    clock,
    column_of,
    latest,
    lineup_points,
    picked_by,
    players_by_id,
    taken,
    turns,
    unvalued_rookies,
    valued_left,
)
from sportstools.projections.outlook import PlayerOutlook
from sportstools.sleeper.models import Draft, DraftPick, TradedPick
from sportstools.values.worth import LeagueValues, PlayerValue, Replacement


def draft(**overrides: object) -> Draft:
    fields: dict[str, object] = {
        "draft_id": "9",
        "season": "2027",
        "type": "snake",
        "status": "drafting",
        "settings": {"teams": 3, "rounds": 3},
        "slot_to_roster_id": {"1": 11, "2": 12, "3": 13},
    }
    return Draft.model_validate(fields | overrides)


def pick(number: int, player_id: str, roster_id: int | None, round_: int = 1) -> DraftPick:
    return DraftPick(player_id=player_id, pick_no=number, round=round_, roster_id=roster_id)


def outlook(player_id: str, position: str) -> PlayerOutlook:
    return PlayerOutlook(
        player_id=player_id,
        name=f"Player {player_id}",
        position=position,
        team="KC",
        opponent=None,
        home=None,
        bye=False,
        injury_status=None,
        points=10.0,
    )


def value(player_id: str, position: str, points: float, replacement: float = 0.0) -> PlayerValue:
    return PlayerValue(outlook(player_id, position), points, 3, replacement)


def league(*found: PlayerValue) -> LeagueValues:
    ranked = tuple(sorted(found, key=lambda one: -one.total))
    levels = {"QB": Replacement("QB", 3, 0.0), "WR": Replacement("WR", 3, 0.0)}
    return LeagueValues((15, 16, 17), 3, ranked, levels)


def test_a_snake_draft_turns_back_in_its_even_rounds() -> None:
    order = turns(draft())

    assert order is not None
    assert [turn.roster_id for turn in order] == [11, 12, 13, 13, 12, 11, 11, 12, 13]
    assert [turn.label for turn in order[:4]] == ["1.01", "1.02", "1.03", "2.01"]
    assert order[4] == Turn(5, 2, 2, 12)


def test_a_linear_draft_goes_the_same_way_every_round() -> None:
    order = turns(draft(type="linear"))

    assert order is not None
    assert [turn.roster_id for turn in order] == [11, 12, 13] * 3
    assert column_of("linear", 3, 2, 1) == 1


def test_a_traded_pick_goes_to_the_roster_that_has_it() -> None:
    traded = [
        TradedPick(season="2027", round=2, roster_id=11, owner_id=12),
        # A pick of another season's draft, which this one leaves alone.
        TradedPick(season="2028", round=1, roster_id=11, owner_id=13),
    ]

    order = turns(draft(), traded)

    assert order is not None
    assert [turn.roster_id for turn in order[:6]] == [11, 12, 13, 13, 12, 12]


def test_a_draft_without_teams_or_rounds_or_in_no_set_order_has_no_order() -> None:
    assert turns(draft(settings={"rounds": 3})) is None
    assert turns(draft(settings={"teams": 3})) is None
    assert turns(draft(type="auction")) is None


def test_a_column_sleeper_does_not_name_has_no_roster() -> None:
    order = turns(draft(slot_to_roster_id={}))

    assert order is not None
    assert {turn.roster_id for turn in order} == {None}


def test_the_clock_is_the_first_pick_not_made_and_yours_the_next_of_yours() -> None:
    order = turns(draft())
    assert order is not None
    made = [pick(1, "a", 11), pick(2, "b", 12)]

    found = clock(order, made, 11)

    assert found.now is not None
    assert found.now.number == 3
    assert found.yours is not None
    assert found.yours.number == 6
    assert found.away == 3


def test_a_keeper_already_listed_counts_as_made() -> None:
    order = turns(draft())
    assert order is not None

    found = clock(order, [pick(4, "k", 13, round_=2)], 13)

    assert found.now is not None
    assert found.now.number == 1
    assert found.yours is not None
    assert found.yours.number == 3


def test_on_the_clock_and_with_no_pick_left() -> None:
    order = turns(draft())
    assert order is not None

    assert clock(order, [], 11).away == 0
    every = [pick(turn.number, str(turn.number), turn.roster_id) for turn in order]
    over = clock(order, every, 11)
    assert (over.now, over.yours, over.away) == (None, None, None)
    unknown = clock(order, [], None)
    assert unknown.now is not None
    assert unknown.yours is None


def test_taken_holds_the_picks_and_the_rostered() -> None:
    assert taken([pick(1, "a", 11)], {"r"}) == {"a", "r"}


def test_what_a_player_adds_to_your_lineup() -> None:
    slots = ["QB", "WR", "FLEX"]
    yours = value("q1", "QB", 30.0)
    best = value("w1", "WR", 20.0, replacement=5.0)
    backup = value("q2", "QB", 25.0)
    values = league(yours, best, backup)

    found = {one.value.player_id: one.gain for one in available(values, slots, {"q1"}, {"q1"}, 10)}

    # A receiver fills an empty WR slot with all of his value; a second quarterback has no
    # slot left to start in, since FLEX does not take one.
    assert found == {"w1": 15.0, "q2": 0.0}


def test_a_player_worth_less_than_a_replacement_adds_nothing() -> None:
    assert lineup_points(["WR"], [value("w", "WR", 3.0, replacement=5.0)]) == 0.0
    assert lineup_points(["WR", "WR"], [value("a", "WR", 9.0), value("b", "WR", 4.0)]) == 13.0


def test_only_the_top_players_left_are_listed() -> None:
    values = league(value("a", "WR", 9.0), value("b", "WR", 4.0))

    found = available(values, ["WR"], set(), set(), 1)

    assert [(one.value.player_id, one.gain) for one in found] == [("a", 9.0)]


def test_one_who_cannot_play_again_goes_last() -> None:
    gone_for_good = replace(value("out", "WR", 0.0), weeks=0)
    hurt_now = replace(value("later", "WR", 0.0), weeks=0, later=7.0)
    backup = value("backup", "WR", 3.0, replacement=9.0)
    values = league(value("best", "WR", 9.0), hurt_now, gone_for_good, backup)
    assert [found.player_id for found in values.values] == ["best", "later", "out", "backup"]

    def board(top: int) -> list[str]:
        return [one.value.player_id for one in available(values, ["WR"], set(), set(), top)]

    # His +0.0 is more than a fit backup's value, and he will not play. A later season counts.
    assert board(10) == ["best", "later", "backup", "out"]
    assert board(3) == ["best", "later", "backup"]


def test_rookies_with_no_value_still_there() -> None:
    values = league(value("a", "WR", 9.0))

    assert unvalued_rookies({"a", "r1", "r2", "r3"}, values, {"r3"}) == 2


def test_how_many_valued_players_are_still_there() -> None:
    values = league(value("a", "WR", 9.0), value("b", "RB", 4.0), value("c", "TE", 1.0))

    assert valued_left(values, set()) == 3
    assert valued_left(values, {"b", "r1"}) == 2


def test_picks_made_by_a_roster_and_the_latest() -> None:
    made = [pick(3, "c", 11), pick(1, "a", 11), pick(2, "b", 12)]

    assert [one.pick_no for one in picked_by(made, 11)] == [1, 3]
    assert picked_by(made, None) == []
    assert [one.pick_no for one in latest(made, 2)] == [3, 2]
    assert set(players_by_id(league(value("a", "WR", 9.0)))) == {"a"}
