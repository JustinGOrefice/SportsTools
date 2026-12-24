"""The worth today the draft and trade reviews show, on made-up values."""

from sportstools.projections.outlook import PlayerOutlook
from sportstools.review.draft import Outcome, Pick
from sportstools.review.today import PickWorth, Today, Worth, draft_worths, league_today
from sportstools.sleeper.models import TradedPick
from sportstools.values.picks import PickValue, RookiePick
from sportstools.values.rookies import pick_worths
from sportstools.values.worth import Ended, LeagueValues, PlayerValue, Replacement

# A league that starts one quarterback, two running backs, three receivers and a tight end in
# each of 12 teams, by points a game.
RATES = {
    "QB": Replacement("QB", 12, 18.0),
    "RB": Replacement("RB", 24, 9.0),
    "WR": Replacement("WR", 36, 8.0),
    "TE": Replacement("TE", 12, 7.0),
}


def pick(
    pick_no: int,
    player_id: str | None,
    position: str = "RB",
    *,
    keeper: bool = False,
) -> Pick:
    outcome = None if player_id is None else Outcome(player_id, player_id, position, 0.0, 0)
    return Pick(
        pick_no=pick_no,
        round=1 + (pick_no - 1) // 2,
        slot=1 + (pick_no - 1) % 2,
        drafter="roster 1",
        name=player_id or "Team Defence",
        position=position,
        outcome=outcome,
        keeper=keeper,
    )


def today(**totals: tuple[str, float]) -> Today:
    """A league whose players are worth `totals`: a position and a worth this season each."""
    return Today(
        worths={player_id: Worth(worth) for player_id, (_, worth) in totals.items()},
        positions={player_id: position for player_id, (position, _) in totals.items()},
    )


def rookie_pick(season: int = 2027, round_number: int = 1, first_owner: int = 3) -> RookiePick:
    return RookiePick(season, round_number, first_owner, "Rival Manager", first_owner)


def test_a_worth_today_adds_the_seasons_after_this_one() -> None:
    assert Worth(12.345).total == 12.35
    assert Worth(10.0, 40.25).total == 50.25
    assert Worth(-3.0, None).total == -3.0


def test_the_players_at_a_position_are_ranked_by_worth() -> None:
    found = today(a=("RB", 10.0), b=("RB", 30.0), c=("WR", 50.0))

    assert found.ranked("RB") == [30.0, 10.0]
    assert found.ranked("TE") == []
    assert found.worth("c") == Worth(50.0)
    assert found.worth("nobody") is None


def test_a_traded_pick_is_valued_when_it_is_still_to_come() -> None:
    value = PickValue(rookie_pick(), 49.0, 8.0, 217.0)
    found = Today({}, {}, picks={(2027, 1, 3): value})

    assert found.pick(TradedPick(season="2027", round=1, roster_id=3)) == value
    assert found.pick(TradedPick(season="2027", round=2, roster_id=3)) is None
    assert found.pick(TradedPick(season="next", round=1, roster_id=3)) is None


def outlook(player_id: str, position: str | None) -> PlayerOutlook:
    return PlayerOutlook(player_id, player_id, position)


def test_a_league_s_worth_today_comes_from_its_values() -> None:
    values = LeagueValues(
        weeks=(16, 17),
        teams=12,
        values=(
            PlayerValue(outlook("a", "RB"), 40.0, 2, 25.5, later=60.0),
            PlayerValue(outlook("b", None), 10.0, 2, 4.0),
        ),
        replacements={},
        counts_later=True,
        rates=RATES,
    )
    value = PickValue(rookie_pick(), 49.0, 8.0, 217.0)

    found = league_today(values, [value], ["One reason."])

    assert found.worths == {"a": Worth(14.5, 60.0), "b": Worth(6.0, None)}
    assert found.positions == {"a": "RB"}
    assert found.counts_later
    assert not found.ended
    assert found.rates == RATES
    assert found.picks == {(2027, 1, 3): value}
    assert found.missing == ("One reason.",)


def test_a_league_with_a_cap_or_no_later_seasons_values_no_rookie_pick() -> None:
    capped = LeagueValues((16,), 12, (), {}, counts_later=True, later_cap=2, rates=RATES)
    redraft = LeagueValues((16,), 12, (), {}, rates=RATES)
    over = LeagueValues((), 12, (), {}, counts_later=True, ended=Ended(2026, 18), rates=RATES)

    assert not league_today(capped).counts_later
    assert league_today(capped).rates == {}
    assert league_today(redraft).rates == {}
    assert league_today(over).ended
    assert league_today(over).rates == RATES


def test_a_pick_s_place_at_its_position_is_worth_today_s_player_at_that_place() -> None:
    worth = today(best=("RB", 90.0), second=("RB", 60.0), third=("RB", 20.0), receiver=("WR", 40.0))
    picks = [
        pick(1, "third"),
        pick(2, "receiver", "WR"),
        pick(3, "best"),
        pick(4, "kept", keeper=True),
        pick(5, None, "DEF"),
        pick(6, "second"),
        pick(7, "unvalued"),
    ]

    found = draft_worths(picks, worth, rookie=False)

    assert not found.rookie
    assert found.picks == {
        # The first running back taken against the best one today: he fell.
        1: PickWorth(90.0, 20.0),
        2: PickWorth(40.0, 40.0),
        3: PickWorth(60.0, 90.0),
        # A keeper was not picked from the board, and takes no place.
        4: PickWorth(None, None),
        5: PickWorth(None, None),
        6: PickWorth(20.0, 60.0),
        # More running backs were taken than are valued today.
        7: PickWorth(None, None),
    }
    assert found.picks[1].change == -70.0
    assert found.picks[3].change == 30.0
    assert found.picks[4].change is None


def test_a_rookie_draft_s_picks_are_worth_what_rookies_taken_there_go_on_to_add() -> None:
    worth = Today(
        worths={"rookie": Worth(5.0, 100.0)},
        positions={"rookie": "WR"},
        counts_later=True,
        rates=RATES,
    )
    picks = [pick(1, "rookie", "WR"), pick(2, None, "WR"), pick(3, "kept", keeper=True)]

    found = draft_worths(picks, worth, rookie=True)

    expected = pick_worths([1, 2], RATES)
    assert found.rookie
    assert found.counts_later
    assert found.picks[1] == PickWorth(round(expected[1].later, 2), 105.0)
    assert found.picks[2] == PickWorth(round(expected[2].later, 2), None)
    assert found.picks[3] == PickWorth(None, None)
    assert found.picks[1].then is not None
    assert found.picks[2].then is not None
    assert found.picks[1].then > found.picks[2].then


def test_a_rookie_draft_without_the_seasons_after_this_one_goes_by_the_place() -> None:
    worth = today(rookie=("WR", 5.0))

    found = draft_worths([pick(1, "rookie", "WR")], worth, rookie=True)

    assert not found.rookie
    assert found.picks[1] == PickWorth(5.0, 5.0)


def test_a_kept_player_is_left_out_of_the_places_the_picks_are_set_against() -> None:
    worth = today(star=("RB", 120.0), first=("RB", 50.0), second=("RB", 30.0))
    picks = [pick(1, "star", keeper=True), pick(2, "first"), pick(3, "second")]

    found = draft_worths(picks, worth, rookie=False)

    # The kept star was never on the board, so the first back taken is set against the
    # best one left, not against him.
    assert found.picks == {
        1: PickWorth(None, 120.0),
        2: PickWorth(50.0, 50.0),
        3: PickWorth(30.0, 30.0),
    }
    assert worth.ranked("RB", {"star"}) == [50.0, 30.0]


def test_players_already_rostered_are_left_out_unless_the_draft_took_them() -> None:
    worth = today(vet=("RB", 200.0), back=("RB", 80.0), first=("RB", 50.0))
    picks = [pick(1, "first"), pick(2, "back")]

    # The veteran was on a roster as the draft began; the back was too, but was dropped and
    # taken in it, so he was on the board after all.
    found = draft_worths(picks, worth, rookie=False, rostered={"vet", "back"})

    assert found.picks == {1: PickWorth(80.0, 50.0), 2: PickWorth(50.0, 80.0)}
