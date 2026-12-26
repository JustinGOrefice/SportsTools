from sportstools.projections.models import PLAYER_POSITIONS, POSITIONS, Dataset, Schedule
from tests.fakes import game, log


def test_a_game_knows_each_team_s_opponent_and_expected_points() -> None:
    match = game(3, "KC", "DAL", home_implied=24.0, away_implied=21.0)

    assert match.opponent_of("KC") == "DAL"
    assert match.opponent_of("DAL") == "KC"
    assert match.implied_for("KC") == 24.0
    assert match.implied_for("DAL") == 21.0


def test_a_game_log_is_ordered_by_season_then_week() -> None:
    assert log(17, "KC", "DAL", season=2025).when < log(1, "KC", "DAL").when


def test_the_schedule_finds_a_team_s_game_home_or_away() -> None:
    first, second = game(1, "KC", "DAL"), game(2, "DAL", "KC")
    schedule = Schedule(iter([first, second, game(1, "KC", "DAL", season=2025)]))

    assert schedule.game_for(2026, 1, "KC") is first
    assert schedule.game_for(2026, 1, "DAL") is first
    assert schedule.game_for(2026, 2, "KC") is second
    assert len(schedule.games) == 3


def test_no_game_on_a_bye_or_without_a_team() -> None:
    schedule = Schedule([game(1, "KC", "DAL")])

    assert schedule.game_for(2026, 1, "SEA") is None
    assert schedule.game_for(2026, 2, "KC") is None
    assert schedule.game_for(2026, 1, None) is None


def test_the_schedule_knows_which_weeks_have_games() -> None:
    schedule = Schedule([game(1, "KC", "DAL")])

    assert schedule.has_games(2026, 1)
    assert not schedule.has_games(2026, 2)
    assert not schedule.has_games(2025, 1)


def test_a_season_s_statistics_are_due_once_a_game_of_it_has_been_played() -> None:
    last_season = {"1": [log(17, "KC", "DAL", season=2025)]}
    with_first = {"1": [*last_season["1"], log(1, "KC", "DAL")]}
    to_come = Schedule([game(17, "KC", "DAL", season=2025, played=True), game(1, "KC", "DAL")])
    played = Schedule([game(1, "KC", "DAL", played=True), game(1, "DET", "GB")])

    before = Dataset(last_season, {"1": "WR"}, to_come)
    waiting = Dataset(last_season, {"1": "WR"}, played)
    out = Dataset(with_first, {"1": "WR"}, played)

    found = [(one.has_statistics(2026), one.statistics_due(2026)) for one in (before, waiting, out)]
    assert found == [(False, False), (False, True), (True, False)]
    assert before.has_statistics(2025)


def test_team_defences_are_followed_in_a_season_their_games_are_here_for() -> None:
    logs = {
        "KC": [log(1, "KC", "DAL", season=2025, sack=2.0)],
        "101": [log(1, "KC", "DAL", pass_yd=250.0)],
    }
    found = Dataset(logs, {"KC": "DEF", "101": "QB"}, Schedule([]))

    assert found.followed(2025) == frozenset((*PLAYER_POSITIONS, "DEF"))
    # nflverse's team statistics for 2026 are not here, so nothing says how a defence did.
    assert found.followed(2026) == frozenset(PLAYER_POSITIONS)


def test_a_defender_s_position_is_followed_in_a_season_a_game_of_one_is_here_for() -> None:
    logs = {
        "KC": [log(1, "KC", "DAL", season=2025, sack=2.0)],
        "201": [log(1, "KC", "DAL", season=2025, idp_tkl=6.0)],
        "202": [log(1, "KC", "DAL", season=2024, idp_sack=1.0)],
    }
    found = Dataset(logs, {"KC": "DEF", "201": "LB", "202": "DL"}, Schedule([]))

    assert found.followed(2025) == frozenset((*PLAYER_POSITIONS, "DEF", "LB"))
    assert found.followed(2024) == frozenset((*PLAYER_POSITIONS, "DL"))
    assert frozenset(POSITIONS) == frozenset((*PLAYER_POSITIONS, "DEF", "DL", "LB", "DB"))
