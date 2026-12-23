from sportstools.sleeper.models import League, Player, Roster
from sportstools.waivers.pool import (
    budget_left,
    free_agents,
    open_spots,
    rival_budget,
    rostered,
    startable_positions,
)
from tests.fakes import league_json, players_json, roster_json
from tests.lineup.builders import player, team_lineup
from tests.waivers.builders import free_agents_json

LEAGUE = League.model_validate(league_json())
PLAYERS = {
    player_id: Player.model_validate(row)
    for player_id, row in (players_json() | free_agents_json()).items()
}


def roster(**overrides: object) -> Roster:
    return Roster.model_validate(roster_json(**overrides))


def test_startable_positions_cover_every_starting_slot() -> None:
    assert startable_positions(LEAGUE) == {"QB", "RB", "WR", "TE"}


def test_startable_positions_of_a_league_with_a_kicker_and_no_flex() -> None:
    league = League.model_validate(league_json(roster_positions=["QB", "K", "BN"]))

    assert startable_positions(league) == {"QB", "K"}


def test_rostered_players_include_the_reserve_and_taxi_lists() -> None:
    rosters = [
        roster(),
        roster(roster_id=2, starters=["301", "0"], players=["301"], reserve=None, taxi=["302"]),
    ]

    taken = rostered(rosters)

    assert {"101", "107", "999", "301", "302"} <= taken
    # Sleeper's marker for an empty starting slot is not a player.
    assert "0" not in taken


def test_free_agents_are_every_player_nobody_has() -> None:
    # 110 has no team, the DET defence and the kicker 206 play positions the league cannot
    # start, and everyone below 200 is on the manager's roster.
    assert free_agents(LEAGUE, [roster()], PLAYERS) == ["201", "202", "203", "204", "205"]


def test_between_seasons_players_with_no_nfl_team_are_free_agents_too() -> None:
    found = free_agents(LEAGUE, [roster()], PLAYERS, unsigned=True)

    assert found == ["110", "201", "202", "203", "204", "205"]


def test_a_player_on_another_team_s_roster_is_not_a_free_agent() -> None:
    rosters = [roster(), roster(roster_id=2, starters=None, players=["201"], reserve=["204"])]

    assert free_agents(LEAGUE, rosters, PLAYERS) == ["202", "203", "205"]


def test_a_league_with_a_kicker_slot_has_kickers_in_its_pool() -> None:
    league = League.model_validate(league_json(roster_positions=["QB", "K", "BN"]))

    assert free_agents(league, [roster()], PLAYERS) == ["206"]


def test_open_spots_count_empty_starting_slots_and_bench_places() -> None:
    passer = player("Passer", "QB", 20.0)
    runner = player("Runner", "RB", 10.0)
    slots = ("QB", "RB", "WR", "FLEX", "SUPER_FLEX")

    # The league has five starting slots and a bench of three.
    full = team_lineup([(slot, passer) for slot in slots], [runner] * 3)
    one_short = team_lineup([(slot, passer) for slot in slots], [runner] * 2)
    empty_slot = team_lineup([*((slot, passer) for slot in slots[:4]), (slots[4], None)], [runner])

    assert open_spots(LEAGUE, full) == 0
    assert open_spots(LEAGUE, one_short) == 1
    assert open_spots(LEAGUE, empty_slot) == 3


def test_open_spots_are_never_negative() -> None:
    crowded = team_lineup([("QB", player("Passer", "QB", 20.0))] * 6, [])
    league = League.model_validate(league_json(roster_positions=["QB"]))

    assert open_spots(league, crowded) == 0


def test_the_budget_left_is_the_budget_less_what_was_spent() -> None:
    assert budget_left(LEAGUE, roster()) == 63


def test_the_budget_left_is_never_negative() -> None:
    overspent = roster(settings={"waiver_budget_used": 140})

    assert budget_left(LEAGUE, overspent) == 0


def test_there_is_no_budget_in_a_league_that_does_not_bid() -> None:
    priority = League.model_validate(league_json(settings={"waiver_type": 0, "waiver_budget": 100}))
    unset = League.model_validate(league_json(settings={"waiver_type": 2}))

    assert budget_left(priority, roster()) is None
    assert budget_left(unset, roster()) is None
    assert budget_left(LEAGUE, None) is None


def test_the_rival_budget_is_the_most_another_team_with_players_and_a_manager_has_left() -> None:
    mine = roster(settings={"waiver_budget_used": 99})
    rosters = [
        mine,
        roster(roster_id=2, settings={"waiver_budget_used": 90}),
        roster(roster_id=3, settings={"waiver_budget_used": 70}),
        # Out of a league that drops a team each week: it can claim nobody.
        roster(
            roster_id=4,
            starters=None,
            players=None,
            reserve=None,
            settings={"waiver_budget_used": 0},
        ),
        # Players on the taxi list alone still make a team that can claim.
        roster(
            roster_id=5,
            starters=None,
            players=None,
            reserve=None,
            taxi=["301"],
            settings={"waiver_budget_used": 60},
        ),
        # Nobody manages it, so it cannot bid, though it has players and the most left.
        roster(roster_id=6, owner_id=None, settings={"waiver_budget_used": 0}),
        # Run by its co-owners alone, it is managed.
        roster(
            roster_id=7, owner_id=None, co_owners=["co-owner"], settings={"waiver_budget_used": 65}
        ),
    ]

    # The team's own budget is not a rival's, however little it has left.
    assert rival_budget(LEAGUE, rosters, mine) == 40
    assert rival_budget(LEAGUE, rosters[:3], mine) == 30
    assert rival_budget(LEAGUE, rosters[:3], rosters[2]) == 10
    assert rival_budget(LEAGUE, [mine, rosters[5]], mine) is None
    assert rival_budget(LEAGUE, [mine, *rosters[5:]], mine) == 35


def test_there_is_no_rival_budget_without_a_budget_a_team_or_a_rival_who_can_bid() -> None:
    priority = League.model_validate(league_json(settings={"waiver_type": 0, "waiver_budget": 100}))
    mine, rival = roster(), roster(roster_id=2)
    empty = roster(roster_id=2, starters=None, players=None, reserve=None)
    orphans = [
        roster(roster_id=roster_id, owner_id=None, settings={"waiver_budget_used": 0})
        for roster_id in (3, 4, 5)
    ]

    assert rival_budget(priority, [mine, rival], mine) is None
    assert rival_budget(LEAGUE, [mine, rival], None) is None
    assert rival_budget(LEAGUE, [mine, empty], mine) is None
    assert rival_budget(LEAGUE, [mine], mine) is None
    # Every other team is one nobody manages: none of them can bid.
    assert rival_budget(LEAGUE, [mine, *orphans], mine) is None
    # One team someone manages among them is the only rival, with less left than any orphan.
    assert rival_budget(LEAGUE, [mine, *orphans, rival], mine) == 63
