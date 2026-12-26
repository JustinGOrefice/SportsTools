import pytest

from sportstools.projections.baseline import Baseline
from sportstools.projections.defenders import (
    DEFENDER_CONFIGS,
    DEFENDER_WEIGHTS,
    DefenderConfig,
    DefenderModel,
)
from sportstools.projections.model import UsageModel
from sportstools.projections.models import DEFENDER_POSITIONS, Dataset, Game, GameLog, Schedule
from tests.fakes import game, log

PAST = [game(1, "KC", "DAL"), game(2, "DAL", "KC"), game(1, "MIA", "BUF"), game(2, "BUF", "MIA")]
# Every game counts the same, last season's as much as this one's, and one game of the
# position's average pulls a defender towards it.
EVEN = DefenderConfig(decay=1.0, last_season=1.0, prior_games=1.0)
CONFIGS = dict.fromkeys(DEFENDER_POSITIONS, EVEN)


def defender_logs() -> dict[str, list[GameLog]]:
    """Two linebackers on KC, one who makes 10 tackles a game and one who makes 4 in one game
    and none in the next, and a defensive back on MIA."""
    return {
        "201": [log(1, "KC", "DAL", idp_tkl=10.0), log(2, "KC", "DAL", idp_tkl=10.0)],
        "202": [log(1, "KC", "DAL", idp_tkl=4.0, idp_sack=1.0), log(2, "KC", "DAL")],
        "301": [log(1, "MIA", "BUF", idp_int=1.0), log(2, "MIA", "BUF", idp_int=1.0)],
    }


def dataset(*games: Game) -> Dataset:
    logs = {**defender_logs(), "101": [log(1, "KC", "DAL", pass_yd=250.0)]}
    positions = {"201": "LB", "202": "LB", "301": "DB", "101": "QB"}
    return Dataset(logs, positions, Schedule([*PAST, *games]))


def test_a_defender_s_projection_is_his_average_pulled_towards_his_position_s() -> None:
    model = DefenderModel(dataset(game(3, "KC", "MIA")), CONFIGS)

    found = model.project_week(2026, 3)

    # The linebackers make 6 tackles a game between them: (20 + 6) / 3 and (4 + 6) / 3.
    assert found["201"].stats["idp_tkl"] == pytest.approx(26 / 3)
    assert found["202"].stats["idp_tkl"] == pytest.approx(10 / 3)
    # The position's quarter of a sack a game pulls both, the one without a sack as well.
    assert found["201"].stats["idp_sack"] == pytest.approx(0.25 / 3)
    assert found["202"].stats["idp_sack"] == pytest.approx(1.25 / 3)
    # A defensive back is pulled towards the defensive backs' average, not the linebackers'.
    assert found["301"].stats == {"idp_int": pytest.approx(1.0)}
    assert (found["201"].position, found["201"].games, found["201"].opponent) == ("LB", 2, "MIA")
    assert (found["301"].position, found["301"].opponent) == ("DB", "KC")
    # The quarterback is left to the players' projections.
    assert "101" not in found


def test_the_latest_games_count_most() -> None:
    config = DefenderConfig(decay=0.5, last_season=1.0, prior_games=0.0)
    model = DefenderModel(dataset(game(3, "KC", "MIA")), dict.fromkeys(DEFENDER_POSITIONS, config))

    found = model.project_week(2026, 3)

    # His games, latest first, weigh 1 and a half: 4 tackles in the earlier one.
    assert found["202"].stats["idp_tkl"] == pytest.approx(4 * 0.5 / 1.5)


def test_last_season_s_games_count_less() -> None:
    logs = {
        "201": [
            log(16, "KC", "DAL", season=2025, idp_tkl=4.0),
            log(1, "KC", "DAL", idp_tkl=10.0),
        ],
        # An older season counts not at all.
        "202": [log(16, "KC", "DAL", season=2024, idp_tkl=50.0), log(1, "KC", "DAL")],
    }
    config = DefenderConfig(decay=1.0, last_season=0.5, prior_games=0.0)
    found = DefenderModel(
        Dataset(logs, {"201": "LB", "202": "LB"}, Schedule([game(2, "KC", "MIA")])),
        dict.fromkeys(DEFENDER_POSITIONS, config),
    ).project_week(2026, 2)

    assert found["201"].stats["idp_tkl"] == pytest.approx((10.0 + 0.5 * 4.0) / 1.5)
    assert found["202"].stats == {}


def test_a_defender_is_projected_for_his_current_team_s_game() -> None:
    model = DefenderModel(dataset(game(3, "KC", "BUF"), game(3, "MIA", "DAL")), CONFIGS)

    found = model.project_week(2026, 3, {"201": "MIA", "202": None})

    assert found["201"].opponent == "DAL"
    # A free agent has no game.
    assert "202" not in found
    # One left out is on the team he last played for.
    assert found["301"].opponent == "DAL"


def test_a_defender_on_a_bye_or_without_past_games_is_not_projected() -> None:
    model = DefenderModel(dataset(game(3, "KC", "DAL")), CONFIGS)

    assert set(model.project_week(2026, 3)) == {"201", "202"}
    # Before any game there is nothing to go on.
    assert model.project_week(2026, 1) == {}


def test_an_average_game_has_no_opponent_and_needs_no_schedule() -> None:
    model = DefenderModel(dataset(), CONFIGS)

    found = model.project_average(2026, 3)

    # Nobody has a game in week 3, and each is projected all the same.
    assert set(found) == {"201", "202", "301"}
    assert found["201"].opponent is None
    assert found["201"].stats["idp_tkl"] == pytest.approx(26 / 3)
    assert model.project_average(2026, 1) == {}


def test_both_sources_hand_defenders_to_their_model() -> None:
    data = dataset(game(3, "KC", "MIA"))
    expected = DefenderModel(data).project_week(2026, 3)

    for source in (Baseline(data), UsageModel(data)):
        found = source.project_week(2026, 3)
        assert {player: found[player] for player in expected} == expected
        averages = source.project_average(2026, 3)
        assert averages["301"] == DefenderModel(data).project_average(2026, 3)["301"]


def test_the_sources_keep_the_players_projections_but_not_the_defenders() -> None:
    data = dataset(game(3, "KC", "MIA"))
    baseline = Baseline(data)

    players = baseline.project_players(2026, 3)

    assert set(players) == {"101"}
    # A week already projected is the same week, and still has its defenders.
    assert baseline.project_players(2026, 3) is players
    for source in (baseline, UsageModel(data)):
        first = source.project_week(2026, 3)
        again = source.project_week(2026, 3)
        assert again == first
        assert set(again) == {"101", "201", "202", "301"}


def test_each_position_has_its_fitted_settings() -> None:
    assert set(DEFENDER_CONFIGS) == set(DEFENDER_POSITIONS)
    assert DEFENDER_CONFIGS["DL"] == DefenderConfig(decay=0.95, last_season=0.5, prior_games=2.0)
    assert DEFENDER_CONFIGS["LB"] == DefenderConfig(decay=0.9, last_season=0.5, prior_games=1.0)
    # The common scoring holds only a defender's statistics.
    assert all(name.startswith("idp_") for name in DEFENDER_WEIGHTS)
