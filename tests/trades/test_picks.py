"""Rookie picks as a trade names them, in a made-up league. Nothing here is real league data."""

import pytest

from sportstools.trades.analysis import TradeError
from sportstools.trades.picks import Giver, find_pick, names_pick
from sportstools.values.picks import NO_ROUNDS, LeaguePicks, RookiePick

NAMES = {1: "Synthetic Squad", 2: "Rival Manager", 3: "Third Team", 4: "Rival"}


def pick(season: int, number: int, first: int, holder: int, place: int | None = None) -> RookiePick:
    return RookiePick(season, number, first, NAMES[first], holder, place)


OWN_FIRST = pick(2027, 1, 1, 1)
RIVAL_FIRST = pick(2027, 1, 2, 1)
OWN_SECOND = pick(2027, 2, 1, 1)
OWN_NEXT = pick(2028, 1, 1, 1)
THIRD_FIRST = pick(2027, 1, 3, 3)
LEAGUE = LeaguePicks(NAMES, (OWN_FIRST, RIVAL_FIRST, OWN_SECOND, OWN_NEXT, THIRD_FIRST))
YOURS = Giver(LEAGUE.held_by(1), "of yours", "Your picks")
OTHERS = Giver((THIRD_FIRST,), "on another team in Everlasting League", None)
HELD = "Your picks: 2027 1st; 2027 1st from Rival Manager; 2027 2nd; 2028 1st."


@pytest.mark.parametrize(
    "wanted",
    [
        "2027 1st",
        "2027 round 1",
        " 2027  1ST round pick ",
        "2027 1.03",
        "2027 1st from Rival Manager",
        "pick-2027-1-2",
        # What only looks like one is refused as one, not looked for among the players.
        "2027 first",
        "2027 Rush Carrier",
    ],
)
def test_whatever_begins_with_a_season_is_a_pick(wanted: str) -> None:
    assert names_pick(wanted)


@pytest.mark.parametrize(
    "wanted",
    ["Rush Carrier", "102", "4046", "2027", "1st", "Nick Pick-Six", "pick-six", "DET", " ", ""],
)
def test_a_player_s_name_or_id_is_no_pick(wanted: str) -> None:
    assert not names_pick(wanted)


@pytest.mark.parametrize(
    ("wanted", "found"),
    [
        ("2027 2nd", OWN_SECOND),
        ("2027 2ND ROUND", OWN_SECOND),
        ("2027 2nd round pick", OWN_SECOND),
        ("2027 round 2", OWN_SECOND),
        ("2027 Round 2 pick", OWN_SECOND),
        ("  2028   1st  ", OWN_NEXT),
        ("2027 1st from Rival Manager", RIVAL_FIRST),
        ("2027 round 1 from rival", RIVAL_FIRST),
        ("2027 1st pick from  synthetic", OWN_FIRST),
        ("pick-2027-1-2", RIVAL_FIRST),
        ("pick-2027-1-1", OWN_FIRST),
    ],
)
def test_a_pick_is_found_by_its_draft_its_round_and_its_team(
    wanted: str, found: RookiePick
) -> None:
    assert find_pick(wanted, YOURS, LEAGUE) == found


def test_a_name_typed_for_every_team_finds_the_one_that_has_the_pick() -> None:
    assert find_pick("2027 1st", OTHERS, LEAGUE) == THIRD_FIRST


def test_a_team_s_whole_name_goes_before_a_part_of_one() -> None:
    short, long = pick(2027, 1, 4, 1), RIVAL_FIRST

    found = find_pick("2027 1st from Rival", Giver((long, short), "of yours", None), LEAGUE)

    assert found is short


@pytest.mark.parametrize(
    ("typed", "team"),
    [
        ("Sao Squad", "São Squad"),
        ("sao", "São Squad"),
        ("SÃO SQUAD", "São Squad"),
        # A whole name goes before a part of one without its accents too.
        ("Sor Example", "Sør Example"),
        # A name written just so goes before one that only differs by an accent.
        ("Sor", "Sor Town"),
        ("Sør", "Sør"),
    ],
)
def test_a_team_is_found_without_its_accents(typed: str, team: str) -> None:
    teams = ("São Squad", "Sør Example City", "Sør Example", "Sør", "Sor Town")
    held = [RookiePick(2027, 1, first, name, 1) for first, name in enumerate(teams)]

    found = find_pick(f"2027 1st from {typed}", Giver(held, "of yours", "Your picks"), LEAGUE)

    assert found.team == team


def test_a_pick_named_without_an_accent_is_said_to_be_with_the_team_that_has_it() -> None:
    league = LeaguePicks(NAMES, (OWN_FIRST, RookiePick(2027, 1, 3, "São Squad", 2)))

    with pytest.raises(TradeError) as error:
        find_pick("2027 1st from Sao Squad", Giver((OWN_FIRST,), "of yours", "Your picks"), league)

    assert "Rival Manager has the 2027 1st from São Squad." in str(error.value)


def test_a_part_of_a_team_s_name_that_fits_its_own_and_another_needs_more() -> None:
    """Only a name with no team typed is the team's own pick."""
    held = Giver((OWN_FIRST, RookiePick(2027, 1, 5, "Rival Squad", 1)), "of yours", "Your picks")

    with pytest.raises(TradeError) as error:
        find_pick("2027 1st from Squad", held, LEAGUE)

    assert str(error.value) == (
        "'2027 1st from Squad' matches more than one pick of yours: 2027 1st from Synthetic "
        "Squad; 2027 1st from Rival Squad. Give the team it began with too."
    )


@pytest.mark.parametrize("wanted", ["2027 1st", "2027 round 1", "2027 1ST ROUND PICK"])
def test_a_name_without_a_team_is_the_team_s_own_pick_of_the_round(wanted: str) -> None:
    """The team also has the rival's 2027 first, which is named with the rival."""
    assert find_pick(wanted, YOURS, LEAGUE) is OWN_FIRST


def side(league: LeaguePicks, team: int) -> Giver:
    """A team's picks as one side of a trade: yours, or those of the team a player to get is
    on, as `sportstools trade` looks for them."""
    if team == 1:
        return Giver(league.held_by(1), "of yours", "Your picks")
    whose = f"{NAMES[team]}'s"
    return Giver(league.held_by(team), f"of {whose}", f"{whose} picks")


def test_every_pick_a_team_has_is_found_by_the_name_it_is_listed_by() -> None:
    """On either side of a trade, as a refusal lists a side's picks."""
    placed = (pick(2027, 1, 1, 1, place=4), pick(2027, 1, 2, 1, place=3))
    # The rival has its own 2027 first and yours, and you the third team's.
    swapped = (pick(2027, 1, 1, 2), pick(2027, 1, 2, 2), pick(2027, 1, 3, 1))
    leagues = (
        LEAGUE,
        LeaguePicks(NAMES, (*placed, pick(2027, 1, 3, 3, place=1))),
        LeaguePicks(NAMES, swapped),
    )

    for league in leagues:
        for team in NAMES:
            giver = side(league, team)
            for each in giver.picks:
                assert find_pick(each.name, giver, league) is each


def test_two_picks_of_a_round_from_other_teams_need_their_team() -> None:
    held = Giver((RIVAL_FIRST, pick(2027, 1, 3, 1)), "of yours", "Your picks")

    with pytest.raises(TradeError) as error:
        find_pick("2027 1st", held, LEAGUE)

    assert str(error.value) == (
        "'2027 1st' matches more than one pick of yours: 2027 1st from Rival Manager; 2027 1st "
        "from Third Team. Give the team it began with too."
    )


@pytest.mark.parametrize(
    "second",
    [pick(2027, 1, 4, 4), pick(2027, 1, 2, 4)],
    ids=["its own", "one it got from another team"],
)
def test_a_name_for_every_team_needs_the_team_where_two_have_a_pick_of_the_round(
    second: RookiePick,
) -> None:
    """Every other team's picks are not one team's, so that none is the side's own."""
    others = Giver((THIRD_FIRST, second), "on another team in Everlasting", None)

    with pytest.raises(TradeError) as error:
        find_pick("2027 1st", others, LEAGUE)

    assert str(error.value) == (
        "'2027 1st' matches more than one pick on another team in Everlasting: 2027 1st from "
        f"Third Team; {second.full_name}. Give the team it began with too."
    )


def test_picks_of_two_teams_with_one_name_are_told_apart_by_id() -> None:
    twins = [RookiePick(2027, 1, first, "Twin Team", 1) for first in (5, 6)]

    with pytest.raises(TradeError) as error:
        find_pick("2027 1st from Twin", Giver(twins, "of yours", "Your picks"), LEAGUE)

    assert str(error.value) == (
        "'2027 1st from Twin' matches more than one pick of yours: 2027 1st from Twin Team "
        "(pick-2027-1-5); 2027 1st from Twin Team (pick-2027-1-6). Give the pick's id, in "
        "brackets here."
    )
    assert find_pick("pick-2027-1-6", Giver(twins, "of yours", "Your picks"), LEAGUE) is twins[1]


@pytest.mark.parametrize(
    ("wanted", "message"),
    [
        ("2027 3rd", f"No pick of yours matches '2027 3rd'. {HELD}"),
        ("2030 1st", f"No pick of yours matches '2030 1st'. {HELD}"),
        (
            "2027 1st from Third",
            f"No pick of yours matches '2027 1st from Third'. Third Team has the 2027 1st. {HELD}",
        ),
        (
            "pick-2027-1-3",
            f"No pick of yours matches 'pick-2027-1-3'. Third Team has the 2027 1st. {HELD}",
        ),
    ],
)
def test_a_pick_the_team_does_not_have_lists_those_it_has(wanted: str, message: str) -> None:
    with pytest.raises(TradeError) as error:
        find_pick(wanted, YOURS, LEAGUE)

    assert str(error.value) == message


def test_a_pick_the_owner_has_already_is_said_to_be_his() -> None:
    with pytest.raises(TradeError) as error:
        find_pick("2027 1st from Rival Manager", OTHERS, LEAGUE)

    # Every other team's picks are too many to list.
    assert str(error.value) == (
        "No pick on another team in Everlasting League matches '2027 1st from Rival Manager'. "
        "Synthetic Squad has the 2027 1st from Rival Manager."
    )


@pytest.mark.parametrize(
    ("holders", "giver", "message"),
    [
        # Yours is with the rival manager, and only the third team still has its own.
        ((2, 4, 3, 2), (1, "of yours", "Your picks"), "Your picks: 2027 2nd."),
        # The rival has none, and only you still have your own.
        ((1, 3, 2, 3), (4, "of Rival's", "Rival's picks"), "Rival's picks: none."),
    ],
    ids=["yours", "the partner's"],
)
def test_a_pick_no_one_team_has_is_not_said_to_be_with_one(
    holders: tuple[int, ...], giver: tuple[int, str, str], message: str
) -> None:
    """Every team's 2027 first fits "2027 1st", so that no team is said to have it."""
    firsts = [pick(2027, 1, first, holder) for first, holder in zip(NAMES, holders, strict=True)]
    league = LeaguePicks(NAMES, (*firsts, pick(2027, 2, 1, 1)))
    team, where, whose = giver

    with pytest.raises(TradeError) as error:
        find_pick("2027 1st", Giver(league.held_by(team), where, whose), league)

    assert str(error.value) == f"No pick {where} matches '2027 1st'. {message}"


def test_a_team_with_no_pick_says_so_with_why_any_are_missing() -> None:
    league = LeaguePicks(NAMES, missing=(NO_ROUNDS,))

    with pytest.raises(TradeError) as error:
        find_pick("2027 1st", Giver((), "of yours", "Your picks"), league)

    assert str(error.value) == (
        f"No pick of yours matches '2027 1st'. Your picks: none. {NO_ROUNDS}"
    )


@pytest.mark.parametrize(
    "wanted", ["2027 first", "2027 1", "2027 1.3.2", "2027 Rush Carrier", "2027 1st to Rival"]
)
def test_what_only_begins_like_a_pick_is_refused_with_how_to_type_one(wanted: str) -> None:
    with pytest.raises(TradeError) as error:
        find_pick(wanted, YOURS, LEAGUE)

    assert str(error.value) == (
        f'\'{wanted}\' is not a pick as a trade names one: "2027 1st", "2027 round 1" or '
        '"2027 1.03", with "from" and a team\'s name after it.'
    )


def test_the_place_the_owner_expects_stands_in_for_an_order_not_set() -> None:
    found = find_pick("2027 1.03 from Rival Manager", YOURS, LEAGUE)

    assert (found.pick_id, found.place, found.expected) == (RIVAL_FIRST.pick_id, 3, True)
    assert found.described == "2027 1st from Rival Manager (as 1.03)"
    assert found.numbers(4) == [(3, 1.0)]
    # Without a team it is the team's own pick, though the team has the rival's too.
    own = find_pick("2027 1.03", YOURS, LEAGUE)
    assert (own.pick_id, own.described) == (OWN_FIRST.pick_id, "2027 1st (as 1.03)")


@pytest.mark.parametrize("wanted", ["2027 2.05", "2027 2.00", "2027 2.0"])
def test_a_place_past_the_teams_of_the_league_is_no_pick(wanted: str) -> None:
    with pytest.raises(TradeError, match="is not a pick here: a round has 4 picks, one for each"):
        find_pick(wanted, YOURS, LEAGUE)


def test_once_the_order_is_set_a_place_names_the_pick_that_has_it() -> None:
    placed = (pick(2027, 1, 1, 1, place=4), pick(2027, 1, 2, 1, place=3))
    giver = Giver(placed, "of yours", "Your picks")
    league = LeaguePicks(NAMES, (*placed, pick(2027, 1, 3, 3, place=1)))

    assert find_pick("2027 1.3", giver, league) is placed[1]
    assert find_pick("2027 1st from Synthetic", giver, league) is placed[0]
    with pytest.raises(TradeError) as error:
        find_pick("2027 1.01", giver, league)

    assert str(error.value) == (
        "No pick of yours matches '2027 1.01'. Third Team has the 2027 1.01. "
        "Your picks: 2027 1.04; 2027 1.03 from Rival Manager."
    )


def test_where_only_some_places_are_known_a_place_names_the_pick_known_to_have_it() -> None:
    """The draft board has no column for the team's own pick, and the rival's is the 3rd."""
    held = (pick(2027, 1, 1, 1), pick(2027, 1, 2, 1, place=3))
    giver = Giver(held, "of yours", "Your picks")
    league = LeaguePicks(NAMES, (*held, pick(2027, 1, 3, 3, place=1), pick(2027, 1, 4, 4, place=2)))

    assert find_pick("2027 1.03", giver, league) is held[1]
    assert find_pick("2027 1st", giver, league) is held[0]
    # A place no pick is known to have stands in for the own pick's, which is not known.
    found = find_pick("2027 1.04", giver, league)
    assert (found.pick_id, found.place, found.expected) == (held[0].pick_id, 4, True)
