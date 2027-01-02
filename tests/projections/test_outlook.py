import math
from collections.abc import Collection, Mapping
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from sportstools.projections.base import PointsProjection, SpreadShape, StatProjection
from sportstools.projections.baseline import BaselineConfig
from sportstools.projections.models import Dataset, Schedule
from sportstools.projections.outlook import (
    QUESTIONABLE_SCORE,
    PlayerOutlook,
    Projector,
    no_statistics_note,
    with_played,
)
from sportstools.projections.spread import (
    BASELINE_SPREAD_SCALE,
    DEFAULT_SPREAD,
    MIN_SAMPLES,
    Sample,
)
from sportstools.sleeper.models import League, Player, ScoringSettings
from tests.fakes import game, league_json, log, players_json, standard_dataset, unscored

# Plain averages, so the expected points can be worked out by hand.
PLAIN = BaselineConfig(decay=1.0, last_season=1.0, prior_games=0.0)
WEEK = 15


def outlooks(
    player_ids: list[str], teams: Mapping[str, str | None] | None = None
) -> list[PlayerOutlook]:
    """Outlooks for the synthetic players, after moving any in `teams` to a new team."""
    rows = players_json()
    for player_id, team in (teams or {}).items():
        rows[player_id]["team"] = team
    players = {key: Player.model_validate(row) for key, row in rows.items()}
    league = League.model_validate(league_json())
    projector = Projector(standard_dataset(), PLAIN)
    return projector.outlooks(league, player_ids, players, 2026, WEEK)


def test_points_are_scored_under_the_league_s_rules() -> None:
    quarterback, runner, receiver = outlooks(["101", "102", "103"])

    # 257.5 passing yards at 0.04 and 2 touchdowns at 4. Interceptions score nothing here.
    assert quarterback.points == pytest.approx(18.3)
    # The league does not score rushing, so only 3 catches for 20 yards count.
    assert runner.points == pytest.approx(5.0)
    assert receiver.points == pytest.approx(6.0 + 8.5 + 3.0)
    assert [item.games for item in (quarterback, runner, receiver)] == [14, 14, 14]


def test_an_outlook_describes_the_player_and_the_game() -> None:
    home, away = outlooks(["101", "108"])

    assert (home.name, home.position, home.team) == ("Quinn Backer", "QB", "KC")
    assert (home.opponent, home.home, home.bye) == ("DAL", True, False)
    assert (away.opponent, away.home) == ("DET", False)
    assert away.injury_status == "Questionable"
    assert home.kickoff == datetime(2026, 12, 20, 18, tzinfo=UTC)


def test_the_spread_is_the_typical_miss_of_past_projections() -> None:
    quarterback, tight_end = outlooks(["101", "106"])

    # In each of weeks 4 to 14 the quarterback's projection missed by 0.02 points times the
    # week, the receiver's by 0.1 times the week, and the other five players' by nothing.
    # The squares of those weeks add up to 1,001, over 77 projections. Every spread is
    # that typical miss, widened by the baseline's setting.
    expected = BASELINE_SPREAD_SCALE * math.sqrt((0.02**2 + 0.1**2) * 1001 / 77)
    assert quarterback.spread == pytest.approx(expected)
    assert tight_end.spread == pytest.approx(expected)


def test_a_player_on_a_bye_has_no_projection() -> None:
    (resting,) = outlooks(["107"])

    assert (resting.points, resting.spread, resting.opponent, resting.home) == (
        None,
        None,
        None,
        None,
    )
    assert resting.bye
    assert resting.name == "Hurt Runner"


def test_players_without_past_games_or_a_team_have_no_projection() -> None:
    free_agent, defence, unknown = outlooks(["110", "DET", "999"])

    assert (free_agent.name, free_agent.points, free_agent.bye) == ("Free Agent", None, False)
    assert (defence.name, defence.position, defence.points) == ("Detroit Lions", "DEF", None)
    assert unknown == PlayerOutlook("999", "Unknown player 999")


def test_a_player_let_go_after_his_game_keeps_its_kickoff_for_the_week() -> None:
    """His statistics say that he has played, so his slot is locked all the same."""
    found = standard_dataset()
    played = replace(found, logs={**found.logs, "103": [log(WEEK, "MIA", "BUF", rec=4.0)]})
    league = League.model_validate(league_json())
    players = {"103": Player.model_validate(players_json()["103"] | {"team": None})}

    def let_go(dataset: Dataset, week: int) -> PlayerOutlook:
        (outlook,) = Projector(dataset).outlooks(league, ["103"], players, 2026, week)
        return outlook

    locked = let_go(played, WEEK)
    unplayed, later = let_go(found, WEEK), let_go(played, WEEK + 1)
    year_ago = [replace(log(WEEK, "MIA", "BUF", rec=4.0), season=2025)]
    last_year = let_go(replace(found, logs={**found.logs, "103": year_ago}), WEEK)

    assert locked.teamless
    assert locked.kickoff == datetime(2026, 12, 20, 18, tzinfo=UTC)
    # Without them nothing says that he has played, and they say nothing of a later week, nor of
    # the same one in another season.
    assert (unplayed.kickoff, later.kickoff, last_year.kickoff) == (None, None, None)


def test_a_player_signed_after_his_game_keeps_that_game_for_the_week() -> None:
    """Statistics for the week with another team than his say that he played before that team let
    him go, and his new team's game adds nothing (#561)."""
    found = standard_dataset()
    thursday = datetime(2026, 12, 18, 1, 15, tzinfo=UTC)
    games = [
        replace(game, kickoff=thursday) if (game.week, game.home) == (WEEK, "KC") else game
        for game in found.schedule.games
    ]
    moved = replace(found, schedule=Schedule(games))
    logs = [*found.logs["103"], log(WEEK, "KC", "DAL", rec=4.0)]
    played = replace(moved, logs={**found.logs, "103": logs})
    league = League.model_validate(league_json())

    def signed_by(team: str, dataset: Dataset, week: int = WEEK) -> PlayerOutlook:
        players = {"103": Player.model_validate(players_json()["103"] | {"team": team})}
        (outlook,) = Projector(dataset).outlooks(league, ["103"], players, 2026, week)
        return outlook

    for team in ("DET", "SEA"):  # Seattle has no game this week.
        signed = signed_by(team, played)
        assert (signed.team, signed.opponent, signed.home) == (team, "DAL", True)
        assert (signed.kickoff, signed.bye) == (thursday, False)
        # He is still projected, as anybody who has played is, for the values.
        assert signed.projection == signed_by(team, moved).projection
    # Without them his new team's game is his.
    assert signed_by("DET", moved).kickoff == datetime(2026, 12, 20, 18, tzinfo=UTC)
    assert signed_by("DET", moved).projection is not None
    # He was with Miami the week before, whichever team he has now.
    assert signed_by("DET", played, WEEK - 1).opponent == "BUF"
    # Nor do they change anything for one still on the team he played for.
    assert signed_by("KC", played).projection is not None


def test_the_team_sleeper_gives_decides_the_game() -> None:
    traded, released = outlooks(["102", "103"], {"102": "MIA", "103": None})

    # He last played for DAL, but his new team is at home to BUF.
    assert (traded.team, traded.opponent, traded.home) == ("MIA", "BUF", True)
    # MIA is expected to score 24 points where DAL was expected to score 21, which lifts
    # his 5 points by the most the adjustment allows: 10%.
    assert traded.points == pytest.approx(5.5)
    assert (released.points, released.opponent, released.bye) == (None, None, False)


def test_outlooks_come_back_in_the_order_asked_for() -> None:
    assert [item.player_id for item in outlooks(["108", "999", "101"])] == ["108", "999", "101"]


def test_the_spread_is_measured_once_for_each_scoring() -> None:
    projector = Projector(standard_dataset(), PLAIN)
    yards = ScoringSettings({"rec_yd": 0.1})
    same_yards = ScoringSettings({"rec_yd": 0.1})
    catches = ScoringSettings({"rec": 1.0})

    model = projector.spread_model(yards, 2026, WEEK)

    assert projector.spread_model(same_yards, 2026, WEEK) is model
    assert projector.spread_model(yards, 2026, 10) is not model
    assert model.samples == 77
    # Catches never vary in the synthetic data, so those projections never miss.
    assert projector.spread_model(catches, 2026, WEEK).spread("WR", 6.0) == pytest.approx(0.0)
    assert model.typical_miss("WR", 6.0) == pytest.approx(math.sqrt(0.1**2 * 1001 / 77))
    assert model.spread("WR", 6.0) == pytest.approx(
        BASELINE_SPREAD_SCALE * model.typical_miss("WR", 6.0)
    )


def test_an_outlook_gives_its_points_projection() -> None:
    quarterback, resting = outlooks(["101", "107"])

    assert quarterback.projection == PointsProjection("101", quarterback.points, quarterback.spread)
    assert resting.projection is None


def test_teammates_and_opponents_play_in_the_same_game() -> None:
    back = PlayerOutlook("1", "Runner", "RB", "KC", opponent="DAL")
    teammate = PlayerOutlook("2", "Catcher", "WR", "KC", opponent="DAL")
    opponent = PlayerOutlook("3", "Rival", "RB", "DAL", opponent="KC")
    elsewhere = PlayerOutlook("4", "Stranger", "RB", "MIA", opponent="BUF")

    assert back.same_game(teammate)
    assert back.same_game(opponent)
    assert opponent.same_game(back)
    assert not back.same_game(elsewhere)
    assert not elsewhere.same_game(back)


def test_a_player_without_a_team_or_a_game_is_in_nobody_s_game() -> None:
    back = PlayerOutlook("1", "Runner", "RB", "KC", opponent="DAL")
    resting = PlayerOutlook("2", "Rester", "RB", "KC", bye=True)
    unsigned = PlayerOutlook("3", "Free Agent", "RB")

    assert not resting.same_game(back)
    assert not resting.same_game(resting)
    assert not unsigned.same_game(back)
    assert not unsigned.same_game(unsigned)


class FixedSource:
    """A projection source that gives one receiver 4 catches every week."""

    # Its own spread settings, which the projector widens its spreads by: the same for any
    # points a catch scores.
    spread_scale = 1.5
    full_point_spread_scale = 1.5
    spread_shape = SpreadShape.STEPS

    def __init__(self) -> None:
        self.teams: list[Mapping[str, str | None] | None] = []
        self.absent: list[Collection[str] | None] = []

    def project_week(
        self,
        season: int,
        week: int,
        teams: Mapping[str, str | None] | None = None,
        absent: Collection[str] | None = None,
    ) -> Mapping[str, StatProjection]:
        self.teams.append(teams)
        self.absent.append(absent)
        return {"103": StatProjection("103", "WR", {"rec": 4.0}, games=3, opponent="KC")}


def test_any_projection_source_can_stand_in_for_the_baseline() -> None:
    source = FixedSource()
    players = {key: Player.model_validate(row) for key, row in players_json().items()}
    league = League.model_validate(league_json())
    projector = Projector(standard_dataset(), source=source)

    receiver, quarterback = projector.outlooks(league, ["103", "101"], players, 2026, WEEK)

    # 4 catches at a point each. The spread is measured on the same source's past weeks,
    # 4 to 14, which are too few projections to measure, so the default is used, widened
    # by the source's own setting.
    assert (receiver.points, receiver.games) == (4.0, 3)
    assert receiver.spread == pytest.approx(1.5 * DEFAULT_SPREAD)
    assert projector.spread_model(league.scoring, 2026, WEEK).samples == 11
    assert quarterback.projection is None
    # The week asked for gets every player's current team; the past weeks do not.
    assert source.teams[0] == {key: player.team for key, player in players.items()}
    assert source.teams[1:] == [None] * 11
    # The runner on injured reserve is not expected to play.
    assert source.absent[0] == frozenset({"107"})


class LineSource(FixedSource):
    """A source whose spreads are read off a straight line."""

    spread_shape = SpreadShape.LINE


def test_the_projector_gives_a_source_s_spreads_its_shape(monkeypatch: pytest.MonkeyPatch) -> None:
    past = [
        Sample("WR", size, size + way * miss)
        for size, miss in ((6.0, 2.0), (9.0, 4.0))
        for way in (1, -1)
        for _ in range(MIN_SAMPLES)
    ]
    monkeypatch.setattr("sportstools.projections.outlook.backtest", lambda *_: past)

    def spread(source: FixedSource) -> float:
        projector = Projector(standard_dataset(), source=source)
        return projector.spread_model(ScoringSettings({}), 2026, WEEK).spread("WR", 9.0)

    # Both sizes are in one step, and the line goes through each.
    assert spread(FixedSource()) == pytest.approx(1.5 * math.sqrt(10.0))
    assert spread(LineSource()) == pytest.approx(1.5 * 4.0)


class CatchSource(FixedSource):
    """A source with one spread setting for half a point a catch and another for a full one."""

    spread_scale = 1.0
    full_point_spread_scale = 2.0


@pytest.mark.parametrize(
    ("scoring", "scale"),
    [
        ({"rec": 0.5}, 1.0),
        ({}, 1.0),
        ({"rec": 1}, 2.0),
        ({"rec": 0.75}, 1.5),
        # A bonus for a receiver's catches counts for him, and one for a tight end's does not.
        ({"rec": 0.5, "bonus_rec_wr": 0.5}, 2.0),
        ({"rec": 0.5, "bonus_rec_te": 0.5}, 1.0),
    ],
)
def test_a_spread_has_the_setting_for_what_a_catch_scores_the_player(
    scoring: dict[str, float], scale: float
) -> None:
    players = {key: Player.model_validate(row) for key, row in players_json().items()}
    league = League.model_validate(league_json(scoring_settings=scoring))

    (receiver,) = Projector(standard_dataset(), source=CatchSource()).outlooks(
        league, ["103"], players, 2026, WEEK
    )

    # Too few past projections to measure, so the default spread, widened by the setting.
    assert receiver.spread == pytest.approx(scale * DEFAULT_SPREAD)


class CoveringSource(FixedSource):
    """A source whose receiver is handed 2 catches by a running back and a stranger."""

    def project_week(
        self,
        season: int,
        week: int,
        teams: Mapping[str, str | None] | None = None,
        absent: Collection[str] | None = None,
    ) -> Mapping[str, StatProjection]:
        self.absent.append(absent)
        return {
            "103": StatProjection(
                "103",
                "WR",
                {"rec": 6.0},
                games=3,
                covering=("102", "555"),
                covering_stats={"rec": 2.0, "rec_yd": 15.0},
            )
        }


def test_an_outlook_names_the_absent_teammates_whose_chances_it_counts() -> None:
    players = {key: Player.model_validate(row) for key, row in players_json().items()}
    league = League.model_validate(league_json())

    (receiver,) = Projector(standard_dataset(), source=CoveringSource()).outlooks(
        league, ["103"], players, 2026, WEEK
    )

    # A point a catch and a tenth of a point a yard.
    assert receiver.covering == ("Rush Carrier", "555")
    assert receiver.covering_points == pytest.approx(3.5)


@pytest.mark.parametrize(("week", "absent"), [(WEEK, {"107", "108"}), (WEEK + 1, {"107"})])
def test_out_and_doubtful_rule_a_player_out_of_the_next_week_only(
    week: int, absent: set[str]
) -> None:
    players = {key: Player.model_validate(row) for key, row in players_json().items()}
    players["108"] = players["108"].model_copy(update={"injury_status": "Out"})
    players["106"] = players["106"].model_copy(update={"injury_status": "Questionable"})
    projector = Projector(standard_dataset())

    # Week 15 is the next to be played, and injured reserve lasts beyond it.
    assert projector.absent(players, 2026, week) == absent


@pytest.mark.parametrize(
    ("status", "week", "ruled_out"),
    [
        (None, WEEK, False),
        ("Out", WEEK, True),
        ("Doubtful", WEEK, True),
        ("IR", WEEK, True),
        ("Out", WEEK + 1, False),
        ("Doubtful", WEEK + 1, False),
        ("Out", WEEK + 2, False),
        # Injured reserve and the like last beyond the next week.
        ("IR", WEEK + 1, True),
        ("Sus", WEEK + 1, True),
    ],
)
def test_a_lineup_for_a_later_week_counts_a_player_listed_out_or_doubtful(
    status: str | None, week: int, ruled_out: bool
) -> None:
    # A game of week 13 with no score in the schedule changes nothing: it is week 15.
    projector = Projector(unscored(standard_dataset(), WEEK - 2)).in_week(2026, WEEK)
    receiver = PlayerOutlook("103", "Wade Receiver", injury_status=status, points=9.0)

    found = projector.for_lineups([receiver], 2026, week)["103"]

    assert found.ruled_out is ruled_out
    # The status itself is kept, for the reports to show.
    assert (found.injury_status, found.points) == (status, 9.0)


SUNDAY = datetime(2026, 12, 20, 18, tzinfo=UTC)


@pytest.mark.parametrize(
    ("fields", "points", "played"),
    [
        ({}, 18.4, True),
        ({}, -0.6, True),
        # A player let go before the week has 0 too, so it does not say that he played.
        ({}, 0.0, False),
        ({"team": "SEA", "bye": True}, 18.4, True),
        # Before his team's game they are from a game for another team.
        ({"team": "MIA", "kickoff": SUNDAY + timedelta(minutes=1)}, 18.4, True),
        ({"team": "MIA", "kickoff": SUNDAY + timedelta(minutes=1)}, 0.0, False),
        # Once it has kicked off they may be from it, and it says itself that he is locked. He
        # may have a kickoff without a team, from his statistics for the week.
        ({"team": "MIA", "kickoff": SUNDAY}, 18.4, False),
        ({"kickoff": SUNDAY}, 18.4, False),
        # A game without a time may have begun.
        ({"team": "MIA"}, 18.4, False),
        # A team defence does not change teams.
        ({"position": "DEF", "team": "MIA", "kickoff": SUNDAY + timedelta(days=1)}, 10.0, False),
        ({"position": "DEF", "team": "SEA", "bye": True}, 10.0, False),
    ],
)
def test_sleeper_s_points_say_that_a_player_has_played_for_a_team_that_let_him_go(
    fields: dict[str, Any], points: float, played: bool
) -> None:
    receiver = PlayerOutlook("103", "Wade Receiver", **{"position": "WR", **fields})

    found = with_played({"103": receiver}, {"103": points, "999": 5.0}, SUNDAY)

    assert found == {"103": replace(receiver, played=played)}
    assert with_played({"103": receiver}, {}, SUNDAY) == {"103": receiver}


def test_a_player_who_has_played_keeps_nothing_of_his_new_team_s_game() -> None:
    signed = PlayerOutlook(
        "103",
        "Wade Receiver",
        position="WR",
        team="MIA",
        points=9.0,
        spread=5.0,
        opponent="BUF",
        home=True,
        kickoff=SUNDAY + timedelta(hours=3),
    )

    found = with_played({"103": signed}, {"103": 18.4}, SUNDAY)["103"]

    assert found.played
    assert (found.points, found.spread, found.opponent, found.home) == (None, None, None, None)
    assert found.team == "MIA"


def test_today_s_statuses_are_not_applied_to_a_week_already_played() -> None:
    source = FixedSource()
    players = {key: Player.model_validate(row) for key, row in players_json().items()}
    league = League.model_validate(league_json())
    projector = Projector(standard_dataset(), source=source)

    projector.outlooks(league, ["103"], players, 2026, WEEK - 1)

    assert source.absent[0] is None


@pytest.mark.parametrize(
    ("status", "week", "points"),
    [
        (None, WEEK, 6.0),
        ("Questionable", WEEK, 6.0 * QUESTIONABLE_SCORE),
        ("questionable", WEEK, 6.0 * QUESTIONABLE_SCORE),
        # The status covers the next game only, and says nothing about a week already played.
        ("Questionable", WEEK + 1, 6.0),
        ("Questionable", WEEK - 1, 6.0),
    ],
)
def test_a_questionable_player_is_cut_for_the_next_week_only(
    status: str | None, week: int, points: float
) -> None:
    players = {key: Player.model_validate(row) for key, row in players_json().items()}
    players["103"] = players["103"].model_copy(update={"injury_status": status})
    league = League.model_validate(league_json())

    (receiver,) = Projector(standard_dataset(), source=CoveringSource()).outlooks(
        league, ["103"], players, 2026, week
    )

    assert receiver.points == pytest.approx(points)
    assert receiver.questionable_cut == pytest.approx(6.0 - points)
    # The points from absent teammates are cut by the same share.
    assert receiver.covering_points == pytest.approx(3.5 * points / 6.0)


@pytest.mark.parametrize(
    ("week", "absent", "share"),
    [
        (WEEK - 1, None, 1.0),
        (WEEK, {"107", "108"}, QUESTIONABLE_SCORE),
        # Out and questionable still cover the next game only.
        (WEEK + 1, {"107"}, 1.0),
    ],
)
def test_an_earlier_game_with_no_score_is_not_taken_for_the_next_one(
    week: int, absent: set[str] | None, share: float
) -> None:
    players = {key: Player.model_validate(row) for key, row in players_json().items()}
    players["103"] = players["103"].model_copy(update={"injury_status": "Questionable"})
    players["108"] = players["108"].model_copy(update={"injury_status": "Out"})
    league = League.model_validate(league_json())
    source = CoveringSource()
    projector = Projector(unscored(standard_dataset(), WEEK - 2), source=source)

    (receiver,) = projector.in_week(2026, WEEK).outlooks(league, ["103"], players, 2026, week)

    assert source.absent[0] == absent
    assert receiver.points == pytest.approx(6.0 * share)


def test_once_this_week_is_over_the_statuses_cover_the_week_after_it() -> None:
    """Sleeper's week moves on some time after the last game of the one before it."""
    players = {key: Player.model_validate(row) for key, row in players_json().items()}
    players["108"] = players["108"].model_copy(update={"injury_status": "Out"})

    projector = Projector(standard_dataset()).in_week(2026, WEEK - 1)

    assert projector.absent(players, 2026, WEEK) == {"107", "108"}


@pytest.mark.parametrize(("week", "share"), [(WEEK, QUESTIONABLE_SCORE), (WEEK + 1, 1.0)])
def test_a_rate_given_for_a_player_stands_for_his_projection(week: int, share: float) -> None:
    """Cut for the next week only while he is questionable, as a projection is."""
    players = {key: Player.model_validate(row) for key, row in players_json().items()}
    players["301"] = Player.model_validate(
        {"player_id": "301", "position": "WR", "team": "KC", "injury_status": "Questionable"}
    )
    data = standard_dataset()
    games = [*data.schedule.games, game(WEEK + 1, "KC", "GB")]
    projector = Projector(replace(data, schedule=Schedule(games)))
    found = {
        one.player_id: one
        for one in projector.outlooks(
            League.model_validate(league_json()), ["103", "107", "301"], players, 2026, week
        )
    }
    assert found["301"].points is None

    rated = projector.at_rates(found, {"301": 8.0}, 2026, week)

    points, cut = pytest.approx(8.0 * share), pytest.approx(8.0 * (1 - share))
    assert rated == found | {"301": replace(found["301"], points=points, questionable_cut=cut)}


def test_a_rate_given_for_a_player_counts_nothing_on_his_bye() -> None:
    (resting,) = outlooks(["107"])
    assert resting.bye

    rated = Projector(standard_dataset()).at_rates({"107": resting}, {"107": 8.0}, 2026, WEEK)

    assert rated == {"107": resting}


def test_the_questionable_reason_says_how_much_was_cut() -> None:
    receiver = PlayerOutlook("103", "Wade Receiver", points=8.9, questionable_cut=1.1)

    assert receiver.questionable_reason() == (
        "About 1 in 3 players listed questionable sit, and those who play score about 11% "
        "below their projection, so Wade Receiver's is cut by 1.1 points."
    )
    assert replace(receiver, questionable_cut=0.04).questionable_reason() is None
    assert replace(receiver, questionable_cut=0.0).questionable_reason() is None


def averages(
    player_ids: list[str],
    dataset: Dataset | None = None,
    changes: Mapping[str, Mapping[str, object]] | None = None,
    week: int = WEEK,
) -> dict[str, PlayerOutlook]:
    """The synthetic players at their rates, after any `changes` to Sleeper's rows."""
    rows = players_json()
    for player_id, change in (changes or {}).items():
        rows[player_id] |= change
    players = {key: Player.model_validate(row) for key, row in rows.items()}
    league = League.model_validate(league_json())
    projector = Projector(dataset or standard_dataset(), PLAIN)
    return projector.averages(league, player_ids, players, 2026, week)


def test_a_rate_is_a_player_s_points_in_an_average_game() -> None:
    found = averages(["101", "107", "108"])

    # His 257.5 passing yards at 0.04 and 2 touchdowns at 4, against nobody in particular.
    assert found["101"].points == pytest.approx(18.3)
    assert (found["101"].opponent, found["101"].kickoff, found["101"].games) == (None, None, 14)
    assert found["101"].spread is not None
    # A bye, injured reserve and a questionable status say nothing of the seasons to come.
    assert found["107"].points == pytest.approx(0.0)
    assert (found["107"].bye, found["107"].injury_status) == (False, "IR")
    assert found["108"].points == pytest.approx(5.0 + 5.5)
    assert not any(outlook.unsigned for outlook in found.values())


def test_a_player_with_no_nfl_team_keeps_the_rate_he_last_played_at() -> None:
    signed = averages(["103"])["103"]
    released = averages(["103"], changes={"103": {"team": None}})["103"]

    assert released.points == pytest.approx(signed.points)
    assert released == replace(signed, team=None, unsigned=True)


def test_a_player_with_no_nfl_team_who_missed_the_whole_season_has_no_rate() -> None:
    """Sleeper does not say who has retired. One who sat out the season most likely has."""
    standard = standard_dataset()
    logs = {
        **standard.logs,
        "103": [replace(played, season=2025) for played in standard.logs["103"]],
    }
    dataset = replace(standard, logs=logs)

    gone = averages(["103"], dataset, {"103": {"team": None}})["103"]
    hurt = averages(["103"], dataset)["103"]

    assert (gone.points, gone.games, gone.unsigned, gone.missed) == (None, 0, False, 2026)
    # With a team he is coming back, so he keeps his rate from the season before.
    assert hurt.points is not None
    assert hurt.missed is None


@pytest.mark.parametrize("opened", [False, True])
@pytest.mark.parametrize("week", [1, 5])
def test_a_season_with_no_statistics_yet_is_not_one_a_player_has_missed(
    week: int, opened: bool
) -> None:
    """Whichever week of it is looked at, and in the hours after its first game too, when the
    score is in and the statistics are not."""
    standard = standard_dataset()
    opener = game(1, "KC", "DAL", season=2027, played=opened)
    dataset = replace(standard, schedule=Schedule([*standard.schedule.games, opener]))
    rows = players_json()
    rows["103"] |= {"team": None}
    players = {key: Player.model_validate(row) for key, row in rows.items()}
    league = League.model_validate(league_json())

    found = Projector(dataset, PLAIN).averages(league, ["103"], players, 2027, week)["103"]

    assert (found.unsigned, found.missed) == (True, None)
    assert found.points == pytest.approx(17.5)


def test_a_season_is_not_missed_by_the_games_of_the_week_looked_at() -> None:
    """Only the games before a week count in it, another player's among them."""
    standard = standard_dataset()
    opener = replace(standard.logs["101"][0], season=2027, week=1)
    dataset = replace(standard, logs={**standard.logs, "101": [*standard.logs["101"], opener]})
    rows = players_json()
    rows["103"] |= {"team": None}
    players = {key: Player.model_validate(row) for key, row in rows.items()}
    league = League.model_validate(league_json())
    projector = Projector(dataset, PLAIN)

    before, after = (
        projector.averages(league, ["103"], players, 2027, week)["103"] for week in (1, 2)
    )

    assert (before.unsigned, before.missed) == (True, None)
    assert (after.unsigned, after.missed) == (False, 2027)


def test_players_without_past_games_have_no_rate() -> None:
    found = averages(["110", "DET", "999"])

    assert [found[player_id].points for player_id in ("110", "DET", "999")] == [None] * 3
    assert found["999"] == PlayerOutlook("999", "Unknown player 999")
    assert not found["110"].unsigned


def test_the_rates_are_worked_out_once_for_each_week() -> None:
    class Counting(FixedSource):
        def __init__(self) -> None:
            super().__init__()
            self.asked: list[tuple[int, int]] = []

        def project_average(self, season: int, week: int) -> Mapping[str, StatProjection]:
            self.asked.append((season, week))
            return {"103": StatProjection("103", "WR", {"rec": 4.0}, games=3)}

    source = Counting()
    players = {key: Player.model_validate(row) for key, row in players_json().items()}
    league = League.model_validate(league_json())
    projector = Projector(standard_dataset(), source=source)

    found = [projector.averages(league, ["103"], players, 2026, 15) for _ in range(2)]
    projector.averages(league, ["103"], players, 2026, 14)

    assert [each["103"].points for each in found] == [4.0, 4.0]
    assert source.asked == [(2026, 15), (2026, 14)]


def test_a_season_has_a_note_until_nflverse_has_statistics_of_it() -> None:
    projector = Projector(standard_dataset())

    # The made-up results are all of 2026.
    assert projector.season_notes(2026) == ()
    assert projector.season_notes(2027) == (no_statistics_note(2027),)
    assert no_statistics_note(2027) == (
        "nflverse has no statistics of the 2027 season yet, so the projections rest on last "
        "season's games, and a player without any, such as a rookie, has no projection."
    )
