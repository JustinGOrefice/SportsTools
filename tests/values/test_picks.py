"""The rookie picks each team of a made-up dynasty league has. Nothing here is real league
data."""

from collections.abc import Mapping
from typing import Any

import pytest

from sportstools.sleeper import SleeperClient, SleeperError
from sportstools.sleeper.models import Draft, League, TradedPick
from sportstools.values.picks import (
    NO_ROUNDS,
    DraftStandings,
    LeaguePicks,
    NextDraft,
    RookiePick,
    capped,
    league_picks,
    next_draft,
    ordinal,
    picks_to_come,
    rookie_rounds,
    value_picks,
)
from sportstools.values.rookies import pick_worths
from sportstools.values.worth import Replacement
from tests.fakes import LEAGUE_ID, FakeSleeper

NAMES = {1: "Synthetic Squad", 2: "Rival Manager", 3: "Third Team", 4: "Fourth Team"}
# The rosters by the column each drafts from.
COLUMNS = {"1": 3, "2": 1, "3": 4, "4": 2}
ORDER = {"some user": 1}

ORDINALS = [(1, "1st"), (2, "2nd"), (3, "3rd"), (4, "4th"), (11, "11th"), (12, "12th")]
ORDINALS += [(13, "13th"), (21, "21st"), (22, "22nd"), (23, "23rd"), (101, "101st")]


@pytest.mark.parametrize(("number", "text"), [*ORDINALS, (111, "111th")])
def test_ordinals(number: int, text: str) -> None:
    assert ordinal(number) == text


def dynasty(season: str = "2026", renewed: bool = True, **settings: Any) -> League:
    return League.model_validate(
        {
            "league_id": LEAGUE_ID,
            "name": "Everlasting League",
            "season": season,
            "previous_league_id": "1" if renewed else None,
            "settings": {"type": 2} | settings,
        }
    )


def draft(**fields: Any) -> Draft:
    """The league's draft for 2027, whose order is set unless told otherwise."""
    rounds = fields.pop("rounds", 3)
    return Draft.model_validate(
        {
            "draft_id": "9",
            "season": "2027",
            "type": "linear",
            "status": "pre_draft",
            "settings": {"rounds": rounds, "teams": 4},
            "draft_order": ORDER,
            "slot_to_roster_id": COLUMNS,
        }
        | fields
    )


def traded(season: int, number: int, first: int, owner: int | None, before: int = 1) -> TradedPick:
    return TradedPick(
        season=str(season), round=number, roster_id=first, owner_id=owner, previous_owner_id=before
    )


def to_come(
    *moves: TradedPick, upcoming: NextDraft | None = None, rounds: int = 2, **fields: Any
) -> LeaguePicks:
    found = picks_to_come(upcoming or NextDraft(2027), rounds, NAMES, moves, **fields)
    return LeaguePicks(NAMES, found)


def names(picks: LeaguePicks, roster_id: int) -> list[str]:
    return [pick.name for pick in picks.held_by(roster_id)]


def test_every_team_begins_with_a_pick_a_round_in_each_of_three_drafts() -> None:
    found = to_come()

    assert found.teams == 4
    assert len(found.picks) == 3 * 2 * 4
    for roster_id in NAMES:
        assert names(found, roster_id) == [
            "2027 1st",
            "2027 2nd",
            "2028 1st",
            "2028 2nd",
            "2029 1st",
            "2029 2nd",
        ]
    assert {pick.place for pick in found.picks} == {None}
    assert found.held_by(None) == ()


def test_a_traded_pick_is_with_the_team_that_has_it_now() -> None:
    found = to_come(traded(2027, 1, 2, 1, before=2))

    # A team's own pick comes before the one it traded for.
    assert names(found, 1)[:3] == ["2027 1st", "2027 1st from Rival Manager", "2027 2nd"]
    assert names(found, 2)[:2] == ["2027 2nd", "2028 1st"]


def test_a_pick_traded_twice_is_only_with_the_last_team_to_get_it() -> None:
    """Sleeper lists it once, with the team that began with it and the one that has it."""
    found = to_come(traded(2027, 1, 2, 3, before=1))

    assert "2027 1st from Rival Manager" in names(found, 3)
    assert "2027 1st from Rival Manager" not in names(found, 1)
    assert "2027 1st" not in names(found, 2)
    assert len(found.picks) == 24


def test_a_pick_traded_away_and_back_is_the_team_s_own_again() -> None:
    assert to_come(traded(2027, 1, 2, 2, before=1)) == to_come()


def test_the_picks_of_a_draft_already_held_are_left_out() -> None:
    found = to_come(traded(2026, 1, 2, 1), traded(2025, 2, 1, 3))

    assert found == to_come()


def test_a_later_season_a_traded_pick_names_has_every_team_s_picks() -> None:
    found = to_come(traded(2030, 1, 2, 1))

    assert names(found, 1)[-3:] == ["2030 1st", "2030 1st from Rival Manager", "2030 2nd"]
    assert len(found.picks) == 4 * 2 * 4


def test_the_drafts_between_the_next_three_and_a_later_traded_pick_are_left_out() -> None:
    found = to_come(traded(2032, 2, 3, 2), traded(2034, 1, 2, 1))

    assert sorted({pick.season for pick in found.picks}) == [2027, 2028, 2029, 2032, 2034]
    assert len(found.picks) == 5 * 2 * 4
    assert names(found, 1)[-6:] == [
        "2029 2nd",
        "2032 1st",
        "2032 2nd",
        "2034 1st",
        "2034 1st from Rival Manager",
        "2034 2nd",
    ]
    assert names(found, 2)[-4:] == ["2032 1st", "2032 2nd", "2032 2nd from Third Team", "2034 2nd"]


@pytest.mark.parametrize(
    "move",
    [traded(2031, 5, 2, 1), traded(2031, 1, 2, None), traded(2031, 1, 2, 9), traded(2031, 1, 9, 1)],
    ids=[
        "a round the draft does not have",
        "with no team",
        "with a roster not of the league",
        "from a roster not of the league",
    ],
)
def test_a_later_pick_that_is_not_listed_adds_no_draft(move: TradedPick) -> None:
    assert to_come(move) == to_come()


@pytest.mark.parametrize("owner", [None, 9])
def test_a_pick_with_no_team_of_the_league_is_nobody_s(owner: int | None) -> None:
    found = to_come(traded(2027, 1, 2, owner))

    assert len(found.picks) == 23
    assert "2027 1st" not in names(found, 2)


def test_a_pick_of_a_round_the_draft_does_not_have_is_left_out() -> None:
    assert to_come(traded(2027, 5, 2, 1)) == to_come()


def test_in_a_linear_draft_a_team_has_the_same_place_in_every_round() -> None:
    found = to_come(traded(2027, 2, 3, 1), upcoming=NextDraft(2027, draft()))

    # Column 2 is the owner's, and column 1 the third team's.
    assert names(found, 1)[:4] == [
        "2027 1.02",
        "2027 2.02",
        "2027 2.01 from Third Team",
        "2028 1st",
    ]
    assert names(found, 2)[:2] == ["2027 1.04", "2027 2.04"]


def test_in_a_snake_draft_the_even_rounds_turn_round() -> None:
    found = to_come(traded(2027, 2, 3, 1), upcoming=NextDraft(2027, draft(type="snake")), rounds=3)

    assert names(found, 1)[:4] == [
        "2027 1.02",
        "2027 2.03",
        "2027 2.04 from Third Team",
        "2027 3.02",
    ]
    assert names(found, 2)[:3] == ["2027 1.04", "2027 2.01", "2027 3.04"]


@pytest.mark.parametrize(
    "fields",
    [
        # Sleeper fills in the columns before the order is set, one to one.
        {"draft_order": None},
        {"slot_to_roster_id": None},
        # A column with no roster, and one past the league's teams.
        {"slot_to_roster_id": {"1": None, "9": 1}},
        {"type": "auction"},
        {"type": None},
    ],
)
def test_a_place_is_not_known_without_the_order(fields: Mapping[str, Any]) -> None:
    found = to_come(upcoming=NextDraft(2027, draft(**fields)))

    assert {pick.place for pick in found.picks} == {None}


def test_the_picks_a_draft_under_way_has_used_are_left_out() -> None:
    found = to_come(traded(2027, 1, 2, 1), upcoming=NextDraft(2027, draft()), made={(1, 3), (1, 2)})

    assert names(found, 1)[:2] == ["2027 1.02", "2027 2.02"]
    assert names(found, 3)[0] == "2027 2.01"
    # A pick of the same round and team in a later draft is still to be made.
    assert "2028 1st" in names(found, 3)


def test_a_pick_s_id_is_no_player_s_and_its_numbers_are_its_round_s() -> None:
    pick = RookiePick(2027, 2, first_owner=5, team="Rival Manager", holder=1)

    assert pick.pick_id == "pick-2027-2-5"
    assert pick.numbers(12) == [(number, 1 / 12) for number in range(13, 25)]
    assert RookiePick(2027, 2, 5, "Rival Manager", 1, place=3).numbers(12) == [(15, 1.0)]
    likely = RookiePick(2027, 2, 5, "Rival Manager", 1, chances=((2, 0.25), (3, 0.75), (4, 0.0)))
    assert likely.from_standings
    assert likely.numbers(12) == [(14, 0.25), (15, 0.75)]


def test_a_pick_as_it_is_shown() -> None:
    own = RookiePick(2027, 1, 2, "Rival Manager", 2)
    got = RookiePick(2027, 1, 2, "Rival Manager", 1)
    placed = RookiePick(2027, 1, 2, "Rival Manager", 1, place=3)
    expected = RookiePick(2027, 1, 2, "Rival Manager", 1, place=3, expected=True)

    assert (own.name, own.full_name) == ("2027 1st", "2027 1st from Rival Manager")
    assert got.name == got.described == "2027 1st from Rival Manager"
    assert placed.name == placed.described == "2027 1.03 from Rival Manager"
    # The place he expects is not the pick's own name: the draft's order is not set.
    assert expected.name == "2027 1st from Rival Manager"
    assert expected.described == "2027 1st from Rival Manager (as 1.03)"


# Eight teams that start two quarterbacks and three backs and receivers between them.
STARTERS = {"QB": 16, "RB": 24, "WR": 24, "TE": 8}
LEVELS = {
    position: Replacement(position, count, points=9.0) for position, count in STARTERS.items()
}


def test_a_pick_counts_the_plain_average_over_its_round() -> None:
    pick = RookiePick(2027, 1, 2, "Rival Manager", 1)

    values = value_picks([pick], 8, LEVELS)

    assert len(values) == 1
    value = values[0]
    each = [worth.later for worth in pick_worths(range(1, 9), LEVELS).values()]
    assert value.pick is pick
    assert value.later == pytest.approx(sum(each) / 8)
    assert (value.lowest, value.highest) == (each[-1], each[0])
    assert value.lowest < value.later < value.highest


def test_a_pick_whose_place_is_known_counts_that_place() -> None:
    picks = [RookiePick(2027, 2, 2, "Rival Manager", 1, place=place) for place in (1, 8)]

    values = value_picks(picks, 8, LEVELS)

    assert len(values) == 2
    first, last = values[0], values[1]
    worths = pick_worths([9, 16], LEVELS)
    assert first.later == first.lowest == first.highest == worths[9].later
    assert last.later == worths[16].later
    assert first.later > last.later


def test_a_pick_from_the_standings_counts_each_place_by_its_chance() -> None:
    pick = RookiePick(2027, 1, 2, "Rival Manager", 1, chances=((1, 0.75), (2, 0.25), (3, 0.0)))

    values = value_picks([pick], 8, LEVELS)

    assert len(values) == 1
    value = values[0]
    worths = pick_worths([1, 2], LEVELS)
    assert value.later == pytest.approx(0.75 * worths[1].later + 0.25 * worths[2].later)
    # A place it has no chance of sets no bound.
    assert (value.lowest, value.highest) == (worths[2].later, worths[1].later)


def test_the_standings_turn_round_into_the_draft_s_order() -> None:
    """The team that finishes last picks first."""
    standings = DraftStandings(2027, {1: {1: 1.0}, 2: {2: 0.25, 3: 0.75}, 3: {9: 1.0}})

    assert standings.chances(1, 3) == ((3, 1.0),)
    assert standings.chances(2, 3) == ((1, 0.75), (2, 0.25))
    # A place outside the round, or a team the standings do not hold, gives nothing.
    assert standings.chances(3, 3) == ()
    assert standings.chances(4, 3) == ()


def test_in_a_snake_draft_the_standings_turn_round_in_the_even_rounds() -> None:
    standings = DraftStandings(2027, {1: {4: 1.0}, 2: {1: 0.25, 2: 0.75}}, snake=True)

    assert standings.chances(1, 4, 1) == ((1, 1.0),)
    assert standings.chances(1, 4, 2) == ((4, 1.0),)
    assert standings.chances(2, 4, 2) == ((1, 0.25), (2, 0.75))
    assert standings.chances(2, 4, 3) == ((3, 0.75), (4, 0.25))


def test_the_standings_place_only_the_next_draft_s_picks_whose_order_is_not_set() -> None:
    standings = DraftStandings(2027, {1: {4: 1.0}, 2: {1: 1.0}, 3: {2: 1.0}, 4: {3: 1.0}})

    found = picks_to_come(NextDraft(2027), 2, NAMES, (), standings=standings)
    ordered = picks_to_come(NextDraft(2027, draft()), 2, NAMES, (), standings=standings)
    elsewhere = picks_to_come(NextDraft(2028), 2, NAMES, (), standings=standings)

    by_team = {(pick.season, pick.round, pick.first_owner): pick for pick in found}
    assert by_team[2027, 1, 1].chances == ((1, 1.0),)
    assert by_team[2027, 2, 2].chances == ((4, 1.0),)
    assert by_team[2027, 1, 1].from_standings
    # A later draft's picks could fall anywhere in their round.
    assert not by_team[2028, 1, 1].chances
    # Once the order is set it wins.
    assert {pick.chances for pick in ordered if pick.season == 2027} == {()}
    assert {pick.chances for pick in elsewhere} == {()}


def test_a_later_draft_s_pick_is_worth_as_much_as_the_next_one_s() -> None:
    values = value_picks([RookiePick(year, 1, 2, "X", 1) for year in (2027, 2029)], 8, LEVELS)

    assert len(values) == 2
    near, far = values[0], values[1]
    assert (near.later, near.lowest, near.highest) == (far.later, far.lowest, far.highest)


def test_no_pick_is_worth_nothing_to_work_out() -> None:
    assert value_picks([], 0, {}) == ()


@pytest.mark.parametrize(
    ("drafts", "begun", "season", "has_draft"),
    [
        # The season's draft is held, or it is still to come, or it is not listed yet.
        ([draft(season="2026", status="complete")], False, 2027, False),
        ([draft(season="2026")], False, 2026, True),
        ([], False, 2026, False),
        ([draft(season="2025", status="complete")], False, 2026, False),
        # Held once a game of the season has kicked off, whatever is listed.
        ([draft(season="2026")], True, 2027, False),
        ([], True, 2027, False),
        # One of two is still to be held.
        ([draft(season="2026"), draft(season="2026", status="complete")], False, 2026, True),
    ],
)
def test_which_draft_comes_next(
    drafts: list[Draft], begun: bool, season: int, has_draft: bool
) -> None:
    found = next_draft(dynasty(), drafts, begun=begun)

    assert (found.season, found.draft is not None) == (season, has_draft)
    assert found.first_draft is None


def test_the_draft_that_begins_a_league_is_no_rookie_draft() -> None:
    first = draft(season="2026", rounds=25)

    begins = next_draft(dynasty(renewed=False), [first], begun=False)
    # A renewed league's is one, whatever rounds it is set up with so far.
    renewed = next_draft(dynasty(), [first], begun=False)

    assert begins == NextDraft(2027, first_draft=2026)
    assert renewed == NextDraft(2026, first)


def test_a_new_league_s_rookie_draft_beside_its_first_one_is_next() -> None:
    first, rookies = draft(season="2026", rounds=20), draft(season="2026", rounds=4)

    assert next_draft(dynasty(renewed=False), [first, rookies], begun=False).draft is rookies


@pytest.mark.parametrize(
    ("setting", "listed", "rounds"),
    [
        (4, [], 4),
        # The setting goes before what a draft had.
        (4, [3], 4),
        (None, [3], 3),
        # The latest short enough to be a rookie draft: a league's first fills whole rosters.
        (None, [5, 3], 5),
        (None, [25, 3], 3),
        (None, [None, 3], 3),
        (0, [3], 3),
        (30, [3], 3),
        (None, [25], None),
        (None, [], None),
    ],
)
def test_how_many_rounds_a_rookie_draft_has(
    setting: int | None, listed: list[int | None], rounds: int | None
) -> None:
    drafts = [draft(rounds=each) for each in listed]

    assert rookie_rounds(dynasty(draft_rounds=setting), drafts) == rounds


@pytest.mark.parametrize(("cap", "seasons"), [(1, "1 season."), (3, "3 seasons.")])
def test_why_a_pick_has_no_value_when_the_seasons_are_capped(cap: int, seasons: str) -> None:
    assert capped(cap).endswith(f"not over {seasons}")


class Everlasting:
    """A made-up dynasty league's picks, as Sleeper sends them."""

    def __init__(self) -> None:
        self.fake = FakeSleeper()
        self.fake.routes |= {
            f"/league/{LEAGUE_ID}/drafts": [],
            f"/league/{LEAGUE_ID}/traded_picks": [],
        }
        self.client: SleeperClient = self.fake.client()
        # The draft seasons the standings were asked about.
        self.asked: list[int] = []

    def drafts(self, *drafts: dict[str, Any]) -> None:
        """The league's drafts: only the call for one says who has each column."""
        path = f"/league/{LEAGUE_ID}/drafts"
        self.fake.routes[path] = [
            {key: value for key, value in each.items() if key != "slot_to_roster_id"}
            for each in drafts
        ]
        for each in drafts:
            self.fake.routes[f"/draft/{each['draft_id']}"] = each

    def read(
        self,
        league: League,
        *,
        begun: bool = True,
        standings: DraftStandings | None = None,
    ) -> LeaguePicks:
        def asked(season: int) -> DraftStandings | None:
            self.asked.append(season)
            return standings

        return league_picks(self.client, league, NAMES, begun=begun, standings=asked)


@pytest.fixture
def everlasting() -> Everlasting:
    return Everlasting()


def draft_json(**fields: Any) -> dict[str, Any]:
    return {
        "draft_id": "9",
        "season": "2026",
        "type": "linear",
        "status": "pre_draft",
        "settings": {"rounds": 2, "teams": 4},
        "draft_order": ORDER,
        "slot_to_roster_id": COLUMNS,
    } | fields


def test_in_season_the_picks_are_those_of_the_next_season_s_draft_on(
    everlasting: Everlasting,
) -> None:
    everlasting.drafts(draft_json(status="complete"))
    everlasting.fake.routes[f"/league/{LEAGUE_ID}/traded_picks"] = [
        {"season": "2026", "round": 1, "roster_id": 1, "previous_owner_id": 1, "owner_id": 2},
        {"season": "2027", "round": 1, "roster_id": 2, "previous_owner_id": 2, "owner_id": 1},
    ]

    found = everlasting.read(dynasty())

    assert names(found, 1)[:3] == ["2027 1st", "2027 1st from Rival Manager", "2027 2nd"]
    assert {pick.season for pick in found.picks} == {2027, 2028, 2029}
    assert found.missing == ()
    # A draft that is over is not read again.
    assert "/draft/9" not in everlasting.fake.requests


def test_a_renewed_league_s_own_draft_counts_until_it_is_held(everlasting: Everlasting) -> None:
    held = draft_json(draft_id="8", season="2025", status="complete")
    everlasting.drafts(draft_json(), held)

    before = everlasting.read(dynasty(), begun=False)
    after = Everlasting()
    after.drafts(draft_json(status="complete"), held)
    later = after.read(dynasty(), begun=False)

    assert names(before, 1)[:3] == ["2026 1.02", "2026 2.02", "2027 1st"]
    assert names(later, 1)[:2] == ["2027 1st", "2027 2nd"]


def test_the_standings_are_asked_about_the_next_draft_until_its_order_is_set(
    everlasting: Everlasting,
) -> None:
    everlasting.drafts(draft_json(draft_order=None))
    standings = DraftStandings(2026, {1: {4: 1.0}, 2: {3: 1.0}, 3: {2: 1.0}, 4: {1: 1.0}})

    found = everlasting.read(dynasty(), begun=False, standings=standings)

    assert everlasting.asked == [2026]
    assert names(found, 1)[:2] == ["2026 1st", "2026 2nd"]
    first = next(pick for pick in found.picks if (pick.season, pick.round) == (2026, 1))
    assert first.chances == ((1, 1.0),)

    ordered = Everlasting()
    ordered.drafts(draft_json())
    ordered.read(dynasty(), begun=False, standings=standings)
    assert ordered.asked == []


@pytest.mark.parametrize("listed", [True, False], ids=["its own draft", "the latest draft"])
def test_a_snake_draft_s_even_rounds_turn_round_before_its_order_is_set(
    everlasting: Everlasting, listed: bool
) -> None:
    """A draft Sleeper does not list yet goes as the league's latest rookie draft went."""
    held = draft_json(draft_id="8", season="2025", status="complete", type="snake")
    snake = draft_json(type="snake", draft_order=None)
    everlasting.drafts(*([snake] if listed else []), held)
    standings = DraftStandings(2026, {1: {4: 1.0}, 2: {3: 1.0}, 3: {2: 1.0}, 4: {1: 1.0}})

    found = everlasting.read(dynasty(), begun=False, standings=standings)

    owner = {pick.round: pick.chances for pick in found.held_by(1) if pick.season == 2026}
    assert owner == {1: ((1, 1.0),), 2: ((4, 1.0),)}


def test_a_draft_under_way_is_read_for_the_picks_it_has_used(everlasting: Everlasting) -> None:
    everlasting.drafts(draft_json(type="snake", status="drafting", last_picked=1789000000000))
    everlasting.fake.routes["/draft/9/picks"] = [
        {"player_id": str(number), "pick_no": number, "round": 1 + (number > 4), "draft_slot": slot}
        for number, slot in enumerate((1, 2, 3, 4, 4), start=1)
    ]

    found = everlasting.read(dynasty(), begun=False)

    # The second round turns round, and column 4 has just had the first pick of it.
    this_year = [(pick.team, pick.name) for pick in found.picks if pick.season == 2026]
    assert this_year == [
        ("Synthetic Squad", "2026 2.03"),
        ("Third Team", "2026 2.04"),
        ("Fourth Team", "2026 2.02"),
    ]


def test_a_league_whose_rounds_are_not_known_has_no_pick_valued(everlasting: Everlasting) -> None:
    everlasting.drafts(draft_json(status="complete", settings={"rounds": 25, "teams": 4}))

    found = everlasting.read(dynasty())

    assert (found.picks, found.missing) == ((), (NO_ROUNDS,))
    assert f"/league/{LEAGUE_ID}/traded_picks" not in everlasting.fake.requests


def test_a_new_league_s_first_draft_has_no_pick_and_the_later_ones_do(
    everlasting: Everlasting,
) -> None:
    everlasting.drafts(draft_json(settings={"rounds": 25, "teams": 4}))

    found = everlasting.read(dynasty(renewed=False, draft_rounds=2), begun=False)

    assert {pick.season for pick in found.picks} == {2027, 2028, 2029}
    assert found.missing == (
        "No pick of the 2026 draft has a value here: it is the league's first and fills whole "
        "rosters, so its picks are not rookie picks.",
    )


def test_an_auction_has_no_picks_and_says_so(everlasting: Everlasting) -> None:
    everlasting.drafts(draft_json(type="auction", status="complete"))

    found = everlasting.read(dynasty())

    assert found.picks == ()
    assert found.missing == (
        "No rookie pick is listed for 2027, 2028 and 2029: the rookie draft is an auction, "
        "without picks.",
    )


def test_only_the_draft_that_is_an_auction_is_left_out(everlasting: Everlasting) -> None:
    """A draft not listed yet is taken to go as the league's latest rookie draft did, and an
    auction Sleeper gives no rounds for says nothing of one."""
    everlasting.drafts(
        draft_json(type="auction", settings={"rounds": None, "teams": 4}),
        draft_json(draft_id="8", season="2025", status="complete"),
    )

    found = everlasting.read(dynasty(), begun=False)

    assert {pick.season for pick in found.picks} == {2027, 2028}
    assert found.missing == (
        "No rookie pick is listed for 2026: the rookie draft is an auction, without picks.",
    )


@pytest.mark.parametrize(
    "path", [f"/league/{LEAGUE_ID}/drafts", f"/league/{LEAGUE_ID}/traded_picks"]
)
def test_an_answer_that_cannot_be_read_is_not_passed_over(
    everlasting: Everlasting, path: str
) -> None:
    everlasting.fake.routes[path] = [{"round": "one"}]

    with pytest.raises(SleeperError):
        everlasting.read(dynasty(draft_rounds=2))
