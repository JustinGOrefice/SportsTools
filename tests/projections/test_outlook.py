import math
from collections.abc import Collection, Mapping
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

import pytest

from sportstools.projections.base import PointsProjection, StatProjection
from sportstools.projections.baseline import Baseline, BaselineConfig
from sportstools.projections.line_record import Game
from sportstools.projections.line_source import LineFilled
from sportstools.projections.lines import RECEIVING_YARDS
from sportstools.projections.models import Dataset, Schedule
from sportstools.projections.outlook import (
    QUESTIONABLE_SCORE,
    PlayerOutlook,
    Projector,
    no_statistics_note,
    read_times,
)
from sportstools.projections.spread import BASELINE_SPREAD_SCALE, DEFAULT_SPREAD
from sportstools.sleeper.models import League, Player, ScoringSettings
from tests.fakes import game, league_json, players_json, standard_dataset
from tests.projections.line_records import LATER, over_under, read
from tests.projections.line_records import SEASON as LINED_SEASON
from tests.projections.test_line_source import (
    RETURNING,
    ROOKIE,
    ROOKIE_BACK,
    ROOKIE_KICKER,
    VETERAN,
    filled,
    home_game,
    home_read,
    two_books,
)
from tests.projections.test_line_source import dataset as line_dataset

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

    # Its own spread setting, which the projector widens its spreads by.
    spread_scale = 1.5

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
    assert projector.season_notes(2026, 1) == ()
    assert projector.season_notes(2027, 1) == (no_statistics_note(2027),)
    assert no_statistics_note(2027) == (
        "nflverse has no statistics of the 2027 season yet, so the projections rest on last "
        "season's games, and a player without any, such as a rookie, has no projection."
    )


# Week 1 of a season whose betting lines are kept, in `test_line_source`'s made-up record.
LINED_NAMES = {
    VETERAN: ("Veteran", "Wideout", "WR", "KC"),
    ROOKIE: ("Rookie", "Wideout", "WR", "KC"),
    ROOKIE_BACK: ("Rookie", "Back", "RB", "DAL"),
    ROOKIE_KICKER: ("Rookie", "Kicker", "K", "DAL"),
    RETURNING: ("Returning", "Wideout", "WR", "MIA"),
}
LINED_SCORING = {"rec": 0.5, "rec_yd": 0.1, "rush_yd": 0.1, "rec_td": 6, "rush_td": 6, "fgm": 3}


def lined_players(statuses: Mapping[str, str] | None = None) -> dict[str, Player]:
    """The made-up record's players, as Sleeper lists them, with the statuses given."""
    found = {}
    for player_id, (first, last, position, team) in LINED_NAMES.items():
        found[player_id] = Player.model_validate(
            {
                "player_id": player_id,
                "first_name": first,
                "last_name": last,
                "full_name": f"{first} {last}",
                "position": position,
                "team": team,
                "injury_status": (statuses or {}).get(player_id),
            }
        )
    return found


def lined_outlooks(
    tmp_path: Path, *games: Game, week: int = 1, lines: bool = True, **statuses: str
) -> tuple[dict[str, PlayerOutlook], Projector, League]:
    source, data = filled(tmp_path, *games)
    projector = Projector(data, source=source)
    league = League.model_validate(league_json(scoring_settings=LINED_SCORING))
    players = lined_players({LINED_IDS[name]: status for name, status in statuses.items()})
    found = projector.outlooks(league, list(LINED_NAMES), players, LINED_SEASON, week, lines=lines)
    return {outlook.player_id: outlook for outlook in found}, projector, league


LINED_IDS = {"rookie": ROOKIE, "back": ROOKIE_BACK, "veteran": VETERAN}


def test_week_one_projects_a_player_the_projections_have_no_game_of_from_his_lines(
    tmp_path: Path,
) -> None:
    found, projector, league = lined_outlooks(tmp_path)
    rookie, veteran = found[ROOKIE], found[VETERAN]

    assert rookie.lines is not None
    assert rookie.games == 0
    assert rookie.points is not None
    assert rookie.opponent == "DAL"
    # The usual spread for his position and projection size.
    spreads = projector.spread_model(league.scoring, LINED_SEASON, 1)
    assert rookie.spread == pytest.approx(spreads.spread("WR", rookie.points))
    assert rookie.basis_label() == "From betting lines, not checked on past seasons"
    # A player the projections have keeps their projection, with nothing from the lines.
    assert veteran.lines is None
    assert veteran.games > 0
    assert veteran.basis_label() is None
    assert veteran.lines_reason() is None


def test_without_the_lines_he_has_no_projection_and_the_rest_are_the_same(
    tmp_path: Path,
) -> None:
    lined, _, _ = lined_outlooks(tmp_path)
    plain, _, _ = lined_outlooks(tmp_path, lines=False)

    assert plain[ROOKIE].points is None
    assert plain[ROOKIE].lines is None
    assert plain[VETERAN] == lined[VETERAN]


def test_his_lines_are_not_cut_for_a_status_they_already_knew(tmp_path: Path) -> None:
    listed = home_game(home_read(statuses={ROOKIE: "Questionable"}))
    knew, _, _ = lined_outlooks(tmp_path / "knew", listed, rookie="Questionable")
    after, _, _ = lined_outlooks(tmp_path / "after", home_game(), rookie="Questionable")
    plain, _, _ = lined_outlooks(tmp_path / "plain", home_game())

    # Listed questionable at the read his prices come from: they knew it.
    assert knew[ROOKIE].questionable_cut == 0.0
    assert knew[ROOKIE].points == pytest.approx(plain[ROOKIE].points)
    reason = knew[ROOKIE].lines_reason()
    assert reason is not None
    assert "He was listed questionable when they were read" in reason
    # Listed only since, or matched after a read, so his status then is not known: cut.
    assert after[ROOKIE].questionable_cut > 0
    assert after[ROOKIE].points == pytest.approx(plain[ROOKIE].points * QUESTIONABLE_SCORE)


def test_a_later_read_listing_him_questionable_is_not_enough_if_another_did_not(
    tmp_path: Path,
) -> None:
    later = read(
        *two_books(RECEIVING_YARDS, over_under("Rookie Wideout", 60.5)),
        at=LATER,
        statuses={ROOKIE: "Questionable"},
    )

    found, _, _ = lined_outlooks(tmp_path, home_game(home_read(), later), rookie="Questionable")

    # His catches and touchdowns are from the first read, which did not list him.
    assert found[ROOKIE].questionable_cut > 0


def test_the_lines_reason_says_where_his_projection_comes_from(tmp_path: Path) -> None:
    found, _, _ = lined_outlooks(tmp_path)

    assert found[ROOKIE].lines_reason() == (
        "Projected from betting lines read Wed Sep 8, 10:00 AM EDT, because the projections "
        "have no game of his from this season or last: his catches, receiving yards and "
        "touchdowns from 2 books. Neither this way of projecting nor its ± range has been "
        "checked on past seasons."
    )
    # Two seasons back is not last season: the same is said of him.
    returning = found[RETURNING].lines_reason()
    assert returning is not None
    assert "no game of his from this season or last: his receiving yards from 2 books." in (
        returning
    )
    assert found[ROOKIE_KICKER].lines_reason() == (
        "Projected from betting lines read Wed Sep 8, 10:00 AM EDT, because the projections "
        "have no game of his from this season or last: his kicking points from 2 books. "
        "Neither this way of projecting nor its ± range has been checked on past seasons."
    )


def test_the_lines_reason_says_what_his_position_s_averages_filled(tmp_path: Path) -> None:
    found, _, _ = lined_outlooks(tmp_path)

    # The books priced only his rushing yards: no catches, and no touchdown either.
    assert found[ROOKIE_BACK].lines_reason() == (
        "Projected from betting lines read Wed Sep 8, 10:00 AM EDT, because the projections "
        "have no game of his from this season or last: his rushing yards from 2 books. Books "
        "priced no receiving for him, so his receiving is his position's usual share of his "
        "rushing. No touchdown price could be used, so his touchdowns are his position's usual "
        "rate for his yards. Neither this way of projecting nor its ± range has been checked "
        "on past seasons."
    )


def test_lines_read_at_two_times_are_read_between_them(tmp_path: Path) -> None:
    later = read(*two_books(RECEIVING_YARDS, over_under("Rookie Wideout", 60.5)), at=LATER)

    found, _, _ = lined_outlooks(tmp_path, home_game(home_read(), later))

    reason = found[ROOKIE].lines_reason()
    assert reason is not None
    assert reason.startswith(
        "Projected from betting lines read between Wed Sep 8, 10:00 AM EDT and Fri Sep 10, "
        "10:00 AM EDT, because"
    )
    assert read_times(()) == "at a time not kept"


def test_week_one_s_notes_say_how_its_lines_project_players(tmp_path: Path) -> None:
    _, projector, _ = lined_outlooks(tmp_path)

    first, lines = projector.season_notes(LINED_SEASON, 1)

    assert first == no_statistics_note(LINED_SEASON, lines=True)
    assert first.endswith(
        "a player without any, such as a rookie, has none unless the betting lines on his "
        "week-1 game give him one."
    )
    assert lines.startswith(
        "In week 1, a player the projections have no game of from this season or last, such "
        "as a rookie, is projected from the betting lines on his game where books price him, "
        "read Wed Sep 8, 10:00 AM EDT for 2 of week 1's 2 games. A yards or kicking line is "
        "read as his middle outcome, moved by its price, but a receiver's or tight end's "
        "rushing line as his middle whatever its price, since how such games spread was not "
        "measured. A catches or passing-touchdowns line is read as a count from the chance of "
        "going over. His touchdowns come from the anytime-touchdown price"
    )
    for where in (
        "start/sit calls",
        "matchups",
        "the chances to make the playoffs and to win the title",
        "exposure",
        "waiver pickups",
    ):
        assert where in lines
    assert "Values and trades leave them out, and none is ever the drop for a waiver" in lines
    assert "have been checked on past seasons" in lines
    # Week 2 has no lines, and the note on the statistics is the usual one.
    assert projector.season_notes(LINED_SEASON, 2) == (no_statistics_note(LINED_SEASON),)


def test_without_a_record_week_one_s_notes_are_the_usual_ones(tmp_path: Path) -> None:
    data = line_dataset()
    projector = Projector(data, source=LineFilled(Baseline(data), data, tmp_path))

    assert projector.season_notes(LINED_SEASON, 1) == (no_statistics_note(LINED_SEASON),)
