from dataclasses import replace

import pytest

from sportstools.projections.defence import (
    POINTS_ALLOWED_RANGES,
    YARDS_ALLOWED_RANGES,
    DefenceConfig,
    DefenceModel,
    StatGroup,
    allowed,
    range_of,
)
from sportstools.projections.models import Dataset, Game, GameLog, Schedule
from tests.fakes import game, log

# The betting line of every past game: each offence expected to score 20.
LINE = {"home_implied": 20.0, "away_implied": 20.0}
PAST = [
    game(1, "KC", "DAL", **LINE),
    game(1, "MIA", "BUF", **LINE),
    game(2, "KC", "MIA", **LINE),
    game(2, "DAL", "BUF", **LINE),
]
# Each defence's games: the offence it faced, the points and yards it allowed, and its sacks.
# The league allows 20 points and 300 yards a game, and makes 2 sacks.
PLAYED = {
    "KC": [("DAL", 10.0, 200.0, 4.0), ("MIA", 10.0, 200.0, 4.0)],
    "DAL": [("KC", 30.0, 300.0, 2.0), ("BUF", 20.0, 300.0, 2.0)],
    "MIA": [("BUF", 20.0, 300.0, 2.0), ("KC", 30.0, 300.0, 2.0)],
    "BUF": [("MIA", 20.0, 400.0, 0.0), ("DAL", 20.0, 400.0, 0.0)],
}
# Every game counts the same, sacks are pulled towards the league's average by 2 games, and
# the yards a defence and its opponent are above the league's by 2.
CONFIG = DefenceConfig(decay=1.0, groups=(StatGroup(("sack",), 2.0, 2.0, -0.5),), yards_prior=2.0)


def defence_logs() -> dict[str, list[GameLog]]:
    return {
        team: [
            log(week, team, opponent, **allowed(points, yards), sack=sacks)
            for week, (opponent, points, yards, sacks) in enumerate(games, start=1)
        ]
        for team, games in PLAYED.items()
    }


def dataset(*games: Game, past: list[Game] | None = None) -> Dataset:
    """The four defences' first two weeks, and `games` after them. MIA and DAL have a bye in
    week 3 unless `games` say otherwise. A quarterback has games as well."""
    logs: dict[str, list[GameLog]] = {
        **defence_logs(),
        "101": [log(week, "KC", "DAL", pass_yd=250.0) for week in (1, 2)],
    }
    positions = {team: "DEF" for team in PLAYED} | {"101": "QB"}
    schedule = [*(PAST if past is None else past), *games]
    return Dataset(logs, positions, Schedule(schedule))


def week_three(**line: float) -> Dataset:
    return dataset(game(3, "KC", "BUF", **(LINE | line)))


@pytest.mark.parametrize(
    ("amount", "expected"),
    [
        (0.0, "pts_allow_0"),
        (1.0, "pts_allow_1_6"),
        (6.0, "pts_allow_1_6"),
        (7.0, "pts_allow_7_13"),
        (34.0, "pts_allow_28_34"),
        (35.0, "pts_allow_35p"),
        (62.0, "pts_allow_35p"),
    ],
)
def test_the_range_points_allowed_fall_in(amount: float, expected: str) -> None:
    assert POINTS_ALLOWED_RANGES[range_of(POINTS_ALLOWED_RANGES, amount)][0] == expected


@pytest.mark.parametrize(
    ("amount", "expected"),
    [
        (-12.0, "yds_allow_0_100"),
        (99.0, "yds_allow_0_100"),
        (100.0, "yds_allow_100_199"),
        (349.0, "yds_allow_300_349"),
        (350.0, "yds_allow_350_399"),
        (612.0, "yds_allow_550p"),
    ],
)
def test_the_range_yards_allowed_fall_in(amount: float, expected: str) -> None:
    assert YARDS_ALLOWED_RANGES[range_of(YARDS_ALLOWED_RANGES, amount)][0] == expected


def test_a_game_s_points_and_yards_allowed_are_paid_by_amount_and_by_range() -> None:
    assert allowed(20.0, 350.0) == {
        "pts_allow": 20.0,
        "pts_allow_14_20": 1.0,
        "yds_allow": 350.0,
        "yds_allow_350_399": 1.0,
    }


def test_each_defence_with_a_game_is_projected() -> None:
    projections = DefenceModel(week_three(), CONFIG).project_week(2026, 3)

    # MIA and DAL have a bye, and the quarterback is not a defence.
    assert set(projections) == {"KC", "BUF"}
    kc = projections["KC"]
    assert (kc.position, kc.games, kc.opponent) == ("DEF", 2, "BUF")


def test_the_points_allowed_are_the_shares_of_past_games_like_this_one() -> None:
    # Every past game had the same line, so each counts the same.
    stats = DefenceModel(week_three(), CONFIG).project_week(2026, 3)["KC"].stats

    assert stats["pts_allow_7_13"] == pytest.approx(2 / 8)
    assert stats["pts_allow_14_20"] == pytest.approx(4 / 8)
    assert stats["pts_allow_28_34"] == pytest.approx(2 / 8)
    assert stats["pts_allow"] == pytest.approx(20.0)
    # A range no game ended in is left out, as nothing.
    assert "pts_allow_0" not in stats


def test_the_points_allowed_follow_the_line() -> None:
    # The offence the line expected to score 14 scored 10 each time, and the one expected to
    # score 28 scored 30.
    lines = {"home_implied": 14.0, "away_implied": 28.0}
    past = [game(1, "KC", "DAL", **lines), game(2, "KC", "DAL", **lines)]
    played = {
        "KC": [log(week, "KC", "DAL", **allowed(30.0, 300.0)) for week in (1, 2)],
        "DAL": [log(week, "DAL", "KC", **allowed(10.0, 300.0)) for week in (1, 2)],
    }
    found = Dataset(
        played, dict.fromkeys(played, "DEF"), Schedule([*past, game(3, "KC", "DAL", **lines)])
    )

    # The same line again: DAL's defence faces the offence expected to score 14.
    projections = DefenceModel(found).project_week(2026, 3)

    assert projections["DAL"].stats["pts_allow"] == pytest.approx(10.0)
    assert projections["DAL"].stats["pts_allow_7_13"] == pytest.approx(1.0)
    assert projections["KC"].stats["pts_allow"] == pytest.approx(30.0)


def test_a_line_far_from_any_past_game_s_counts_every_past_game_alike() -> None:
    stats = DefenceModel(week_three(away_implied=1000.0), CONFIG).project_week(2026, 3)["KC"]

    assert stats.stats["pts_allow_28_34"] == pytest.approx(2 / 8)


def test_the_yards_allowed_move_by_what_the_defence_and_its_opponent_have_allowed() -> None:
    # KC allowed 100 yards fewer than the league's 300 in both games, which 2 games of the
    # league's average pull to 50 fewer. BUF's opponents gained 300 each time.
    stats = DefenceModel(week_three(), CONFIG).project_week(2026, 3)["KC"].stats

    assert stats["yds_allow"] == pytest.approx(250.0)
    # Every past game, moved 50 yards down: 200 to 150, 300 to 250 and 400 to 350.
    assert stats["yds_allow_100_199"] == pytest.approx(2 / 8)
    assert stats["yds_allow_200_299"] == pytest.approx(4 / 8)
    assert stats["yds_allow_350_399"] == pytest.approx(2 / 8)


def test_a_counted_statistic_is_the_league_s_times_the_defence_s_and_the_opponent_s_rate() -> None:
    # The league makes 2 sacks a game. KC made 4 in both games, which 2 games of the league's
    # average pull to 3, a rate of 1.5. BUF's opponents made 2 each time, a rate of 1.
    projections = DefenceModel(week_three(), CONFIG).project_week(2026, 3)

    assert projections["KC"].stats["sack"] == pytest.approx(3.0)
    # BUF made none, which pulls to 1, and KC's opponents made 2 each time.
    assert projections["BUF"].stats["sack"] == pytest.approx(1.0)


def test_the_rarer_statistics_lean_towards_a_defence_facing_a_weak_offence() -> None:
    # BUF is expected to score 10, half the league's 20: with the line's setting of -0.5, the
    # sacks go up by the square root of 2.
    projections = DefenceModel(week_three(away_implied=10.0), CONFIG).project_week(2026, 3)

    assert projections["KC"].stats["sack"] == pytest.approx(3.0 * 2**0.5)


def test_tackles_are_the_solo_and_the_assisted_ones() -> None:
    logs = defence_logs()
    logs["KC"] = [
        replace(found, stats={**found.stats, "tkl_solo": 40.0, "tkl_ast": 20.0})
        for found in logs["KC"]
    ]
    found = Dataset(logs, dict.fromkeys(logs, "DEF"), week_three().schedule)

    stats = DefenceModel(found).project_week(2026, 3)["KC"].stats

    assert stats["tkl"] == pytest.approx(stats["tkl_solo"] + stats["tkl_ast"])
    assert stats["tkl_solo"] > stats["tkl_ast"] > 0


def test_without_a_line_the_points_expected_go_by_the_records() -> None:
    # KC allowed 10 fewer points than the league's 20 in both games, which 8 games of the
    # league's average pull to 2 fewer, so the offence is expected to score 18 against the
    # line's 20. BUF scored as many as the league's average allows.
    projections = DefenceModel(dataset(game(3, "KC", "BUF")), CONFIG).project_week(2026, 3)

    assert projections["KC"].stats["sack"] == pytest.approx(3.0 * (18 / 20) ** -0.5)


def test_an_average_game_has_no_opponent_and_no_line() -> None:
    averages = DefenceModel(week_three(away_implied=10.0), CONFIG).project_average(2026, 3)

    # Every defence with past games, a bye or not.
    assert set(averages) == {"KC", "DAL", "MIA", "BUF"}
    kc = averages["KC"]
    assert kc.opponent is None
    # No opponent's rate: only KC's own, and the points expected from its record.
    assert kc.stats["sack"] == pytest.approx(3.0 * (18 / 20) ** -0.5)


def test_past_games_without_lines_count_alike() -> None:
    past = [Game(found.season, found.week, found.home, found.away) for found in PAST]
    found = dataset(game(3, "KC", "BUF", **LINE), past=past)

    stats = DefenceModel(found, CONFIG).project_week(2026, 3)["KC"].stats

    assert stats["pts_allow_28_34"] == pytest.approx(2 / 8)
    # With no past line the points expected are taken as the league's average allowed.
    assert stats["sack"] == pytest.approx(3.0)


def test_a_defence_without_a_team_or_past_games_is_not_projected() -> None:
    found = week_three()
    logs = {**found.logs, "NYJ": [log(1, "NYJ", "SEA", season=2024, **allowed(17.0, 280.0))]}
    schedule = Schedule([*found.schedule.games, game(3, "NYJ", "SEA", **LINE)])
    found = Dataset(logs, {**found.positions, "NYJ": "DEF"}, schedule)
    model = DefenceModel(found, CONFIG)

    # NYJ's only game is from two seasons ago.
    assert set(model.project_week(2026, 3)) == {"KC", "BUF"}
    # Sleeper lists KC with no team.
    assert set(model.project_week(2026, 3, {"KC": None})) == {"BUF"}


def test_no_defence_is_projected_before_any_has_played() -> None:
    model = DefenceModel(dataset(game(1, "KC", "BUF", **LINE), past=[]))

    assert model.project_week(2026, 1) == {}
    assert model.project_average(2026, 1) == {}
