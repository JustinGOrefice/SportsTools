import os
import socket
from collections.abc import Collection, Mapping
from dataclasses import replace
from pathlib import Path
from typing import Any

import httpx
import pytest

from sportstools.backtest.replay import replay_season
from sportstools.projections.base import LineBasis, StatProjection
from sportstools.projections.baseline import Baseline, position_averages
from sportstools.projections.line_record import Game, Match, Read
from sportstools.projections.line_source import (
    NOTHING,
    LineFilled,
    LineSummary,
    conversions,
    line_summary,
    lines_factory,
    underlying,
    with_week_one_lines,
)
from sportstools.projections.lines import (
    ANYTIME_TD,
    KICKING_POINTS,
    RECEIVING_YARDS,
    RECEPTIONS,
    RUSHING_YARDS,
)
from sportstools.projections.models import Dataset, GameLog, Schedule
from sportstools.projections.outlook import Projector
from sportstools.projections.spread import FIRST_TEST_WEEK, backtest, backtest_weeks
from sportstools.sleeper.models import ScoringSettings
from tests.fakes import game, log
from tests.projections.line_records import (
    LATER,
    READ,
    SEASON,
    match,
    over_under,
    priced,
    read,
    record,
    write,
    yes,
)
from tests.projections.line_records import game as lined_game

LAST = SEASON - 1
SCORING = ScoringSettings({"rec": 0.5, "rec_yd": 0.1, "rush_yd": 0.1, "fgm": 3.0, "xpm": 1.0})

# Players with games last season, who the baseline projects, and those it does not: rookies,
# and one whose last games were two seasons back.
VETERAN, BACK, KICKER, OTHER = "11", "12", "14", "15"
ROOKIE, ROOKIE_BACK, RETURNING, ROOKIE_KICKER, SCORER = "301", "302", "303", "304", "306"

TEAMS: dict[str, str | None] = {
    VETERAN: "KC",
    BACK: "DAL",
    KICKER: "DAL",
    OTHER: "MIA",
    ROOKIE: "KC",
    ROOKIE_BACK: "DAL",
    RETURNING: "MIA",
    ROOKIE_KICKER: "DAL",
    SCORER: "KC",
}


def logs(team: str, opponent: str, season: int = LAST, **stats: float) -> list[GameLog]:
    return [
        log(
            week,
            team,
            opponent,
            season=season,
            **{name: base + week for name, base in stats.items()},
        )
        for week in range(1, 7)
    ]


def dataset() -> Dataset:
    """Six played weeks last season and an unplayed first two this season, KC at home to DAL
    and MIA to BUF each week."""
    played = [
        game(week, home, away, season=LAST, played=True)
        for week in range(1, 7)
        for home, away in (("KC", "DAL"), ("MIA", "BUF"))
    ]
    coming = [
        game(week, home, away, season=SEASON)
        for week in (1, 2)
        for home, away in (("KC", "DAL"), ("MIA", "BUF"))
    ]
    found = {
        VETERAN: logs("KC", "DAL", rec_tgt=7.0, rec=5.0, rec_yd=60.0, rec_td=0.0),
        BACK: logs("DAL", "KC", rush_att=15.0, rush_yd=70.0, rec=2.0, rec_yd=15.0),
        KICKER: logs("DAL", "KC", fgm=2.0, fga=2.0, xpm=2.0, xpa=2.0, fgm_40_49=1.0),
        OTHER: logs("MIA", "BUF", rec_tgt=5.0, rec=3.0, rec_yd=40.0),
        RETURNING: logs("MIA", "BUF", season=LAST - 1, rec=4.0, rec_yd=50.0),
    }
    positions = {VETERAN: "WR", BACK: "RB", KICKER: "K", OTHER: "WR", RETURNING: "WR"}
    return Dataset(found, positions, Schedule([*played, *coming]))


def two_books(market: str, *outcomes: Any) -> tuple[Any, ...]:
    return tuple(priced(book, market, *outcomes) for book in ("fanduel", "draftkings"))


def home_read(at: Any = READ, point: float = 54.5, **fields: Any) -> Read:
    """A read of KC and DAL's lines."""
    return read(
        *two_books(RECEIVING_YARDS, over_under("Rookie Wideout", point)),
        *two_books(RECEPTIONS, over_under("Rookie Wideout", 4.5, 1.8, 2.0)),
        *two_books(ANYTIME_TD, yes("Rookie Wideout", 3.0, 1.4), yes("Scoring Wideout", 4.0, 1.25)),
        *two_books(RECEIVING_YARDS, over_under("Veteran Wideout", 70.5)),
        *two_books(RUSHING_YARDS, over_under("Rookie Back", 45.5)),
        *two_books(KICKING_POINTS, over_under("Rookie Kicker", 7.5)),
        at=at,
        **fields,
    )


HOME_MATCHES: dict[str, Match] = {
    "Rookie Wideout": match(ROOKIE, "WR", "KC"),
    "Veteran Wideout": match(VETERAN, "WR", "KC"),
    "Scoring Wideout": match(SCORER, "WR", "KC"),
    "Rookie Back": match(ROOKIE_BACK, "RB", "DAL"),
    "Rookie Kicker": match(ROOKIE_KICKER, "K", "DAL"),
}


def home_game(*reads: Read, matches: Mapping[str, Match] = HOME_MATCHES) -> Game:
    return lined_game("KC", "DAL", *(reads or (home_read(),)), matches=matches)


def away_game() -> Game:
    returning = read(*two_books(RECEIVING_YARDS, over_under("Returning Wideout", 40.5)))
    matches = {"Returning Wideout": match(RETURNING, "WR", "MIA")}
    return lined_game("MIA", "BUF", returning, matches=matches, event_id="e2")


def filled(tmp_path: Path, *games: Game) -> tuple[LineFilled, Dataset]:
    """The baseline, filled from a record of the games' lines in `tmp_path`."""
    data = dataset()
    write(tmp_path, record(*(games or (home_game(), away_game()))))
    return LineFilled(Baseline(data), data, tmp_path), data


def basis(projection: StatProjection) -> LineBasis:
    """What a projection from lines rests on."""
    assert projection.lines is not None
    return projection.lines


class Fixed:
    """A source that projects the same players every week, and keeps what it was asked."""

    spread_scale = 1.7

    def __init__(self, projections: Mapping[str, StatProjection]) -> None:
        self.projections = projections
        self.asked: list[tuple[int, int, object, object]] = []

    def project_week(
        self,
        season: int,
        week: int,
        teams: Mapping[str, str | None] | None = None,
        absent: Collection[str] | None = None,
    ) -> Mapping[str, StatProjection]:
        self.asked.append((season, week, teams, absent))
        return self.projections

    def project_average(self, season: int, week: int) -> Mapping[str, StatProjection]:
        return self.projections


def test_week_one_adds_the_players_the_projections_leave_out(tmp_path: Path) -> None:
    source, data = filled(tmp_path)
    plain = Baseline(data).project_week(SEASON, 1, TEAMS)

    projections = source.project_week(SEASON, 1, TEAMS)

    assert set(plain) == {VETERAN, BACK, KICKER, OTHER}
    assert set(projections) == {*plain, ROOKIE, ROOKIE_BACK, RETURNING, ROOKIE_KICKER}
    # The players the projections have are theirs, unchanged, though the books priced one.
    for player_id, projection in plain.items():
        assert projections[player_id] == projection
        assert projection.lines is None


def test_a_projection_from_lines_says_what_it_rests_on(tmp_path: Path) -> None:
    source, _ = filled(tmp_path)

    rookie = source.project_week(SEASON, 1, TEAMS)[ROOKIE]

    assert rookie.position == "WR"
    assert rookie.opponent == "DAL"
    assert rookie.games == 0
    assert rookie.lines is not None
    assert rookie.lines.read_at == (READ,)
    assert rookie.lines.books_for(RECEIVING_YARDS) == ("fanduel", "draftkings")
    assert rookie.lines.touchdowns == "price"
    assert not rookie.lines.questionable
    assert rookie.stats["rec_yd"] == pytest.approx(54.5 + 4.3)
    assert rookie.stats["rec"] > 4.0


def test_each_player_plays_the_team_his_game_is_against(tmp_path: Path) -> None:
    source, _ = filled(tmp_path)

    projections = source.project_week(SEASON, 1, TEAMS)

    assert projections[ROOKIE_BACK].opponent == "KC"
    assert projections[ROOKIE_KICKER].opponent == "KC"
    assert basis(projections[ROOKIE_KICKER]).touchdowns is None
    assert projections[RETURNING].opponent == "BUF"


def test_a_player_listed_questionable_when_his_lines_were_read_is_marked(tmp_path: Path) -> None:
    statuses = {ROOKIE: "Questionable", ROOKIE_BACK: "Out"}
    source, _ = filled(tmp_path, home_game(home_read(statuses=statuses)))

    projections = source.project_week(SEASON, 1, TEAMS)

    assert basis(projections[ROOKIE]).questionable
    assert not basis(projections[ROOKIE_BACK]).questionable


def test_the_latest_read_of_each_market_is_used(tmp_path: Path) -> None:
    later = read(*two_books(RECEIVING_YARDS, over_under("Rookie Wideout", 70.5)), at=LATER)
    source, _ = filled(tmp_path, home_game(home_read(), later))

    rookie = source.project_week(SEASON, 1, TEAMS)[ROOKIE]

    assert rookie.stats["rec_yd"] == pytest.approx(70.5 + 4.3)
    assert rookie.lines is not None
    assert rookie.lines.read_at == (READ, LATER)


def test_only_week_one_of_the_records_season_is_filled(tmp_path: Path) -> None:
    source, data = filled(tmp_path)
    plain = Baseline(data)

    assert set(source.project_week(SEASON, 2, TEAMS)) == set(plain.project_week(SEASON, 2, TEAMS))
    assert source.project_week(LAST, 1, TEAMS).keys() == plain.project_week(LAST, 1, TEAMS).keys()
    assert source.project_average(SEASON, 1) == plain.project_average(SEASON, 1)


def test_a_record_of_another_season_in_the_seasons_file_fills_nothing(tmp_path: Path) -> None:
    data = dataset()
    write(tmp_path, record(home_game(), season=LAST), season=SEASON)
    source = LineFilled(Baseline(data), data, tmp_path)

    assert ROOKIE not in source.project_week(SEASON, 1, TEAMS)
    assert source.conversions(SEASON) is NOTHING


def test_without_teams_the_projections_pass_through_as_they_are(tmp_path: Path) -> None:
    data = dataset()
    write(tmp_path, record(home_game()))
    inner = Fixed({})
    source = LineFilled(inner, data, tmp_path)

    assert source.project_week(SEASON, 1) is inner.projections
    assert source.spread_scale == pytest.approx(1.7)
    assert inner.asked == [(SEASON, 1, None, None)]


def test_the_inner_sources_answer_is_never_changed(tmp_path: Path) -> None:
    data = dataset()
    write(tmp_path, record(home_game()))
    held = StatProjection(VETERAN, "WR", {"rec_yd": 1.0}, games=3)
    found = {VETERAN: held}
    inner = Fixed(found)
    absent = frozenset({BACK})

    projections = LineFilled(inner, data, tmp_path).project_week(SEASON, 1, TEAMS, absent)

    assert found == {VETERAN: held}
    assert projections[VETERAN] is held
    assert ROOKIE in projections
    assert inner.asked == [(SEASON, 1, TEAMS, absent)]


def test_with_nothing_to_add_the_inner_answer_is_passed_on(tmp_path: Path) -> None:
    data = dataset()
    inner = Fixed({})

    assert LineFilled(inner, data, tmp_path).project_week(SEASON, 1, TEAMS) is inner.projections


@pytest.mark.parametrize(
    ("team", "kept"),
    [
        ("KC", True),
        # He has moved since his lines were read, so they priced another role.
        ("MIA", False),
        # A free agent has no game.
        (None, False),
    ],
)
def test_a_player_is_filled_only_on_the_team_he_was_read_on(
    tmp_path: Path, team: str | None, kept: bool
) -> None:
    source, _ = filled(tmp_path)

    projections = source.project_week(SEASON, 1, TEAMS | {ROOKIE: team})

    assert (ROOKIE in projections) is kept


def test_a_player_left_out_of_the_teams_keeps_the_team_he_was_read_on(tmp_path: Path) -> None:
    source, _ = filled(tmp_path)
    teams = {player_id: team for player_id, team in TEAMS.items() if player_id != ROOKIE}

    assert source.project_week(SEASON, 1, teams)[ROOKIE].opponent == "DAL"


def test_lines_of_a_game_the_schedule_does_not_have_fill_nothing(tmp_path: Path) -> None:
    # The record's game is KC against BUF, but week 1 has KC against DAL.
    wrong = lined_game("KC", "BUF", home_read(), matches=HOME_MATCHES)
    source, _ = filled(tmp_path, wrong)

    assert ROOKIE not in source.project_week(SEASON, 1, TEAMS)


def test_a_player_priced_only_to_score_gets_nothing_and_the_reason_is_kept(
    tmp_path: Path,
) -> None:
    source, _ = filled(tmp_path)

    found = source.conversions(SEASON)

    assert SCORER not in source.project_week(SEASON, 1, TEAMS)
    assert found.refused[SCORER] == "no yards or catches line with both sides priced"


def test_two_names_for_one_player_are_read_as_one(tmp_path: Path) -> None:
    # One book names him one way and the other another.
    both = read(
        *two_books(RECEIVING_YARDS, over_under("Rookie Wideout", 54.5)),
        priced("fanduel", RECEPTIONS, over_under("Rookie Wideout", 4.5)),
        priced("draftkings", RECEPTIONS, over_under("R. Wideout", 4.5)),
    )
    matches = {"Rookie Wideout": match(ROOKIE, "WR", "KC"), "R. Wideout": match(ROOKIE, "WR", "KC")}
    game = lined_game("KC", "DAL", both, matches=matches)
    data = dataset()

    found = conversions(record(game), position_averages(data, SEASON, 1))

    basis = found.players[ROOKIE].projection.lines
    assert basis is not None
    assert basis.books_for(RECEPTIONS) == ("fanduel", "draftkings")
    assert basis.books_for(RECEIVING_YARDS) == ("fanduel", "draftkings")


def test_a_name_that_matched_no_player_is_not_projected(tmp_path: Path) -> None:
    source, _ = filled(tmp_path, home_game(matches={}))

    assert source.project_week(SEASON, 1, TEAMS).keys() == {VETERAN, BACK, KICKER, OTHER}


def test_the_spreads_are_the_same_with_and_without_the_lines(tmp_path: Path) -> None:
    source, data = filled(tmp_path)
    write(tmp_path, record(home_game(), season=LAST), season=LAST)
    plain = Projector(data)
    lined = Projector(data, source=source)

    for season, week in ((SEASON, 1), (SEASON, 2), (LAST, 6)):
        weeks = backtest_weeks(data.schedule, season, week)
        assert backtest(source, data, SCORING, weeks) == backtest(
            plain.source, data, SCORING, weeks
        )
        first = plain.spread_model(SCORING, season, week)
        second = lined.spread_model(SCORING, season, week)
        assert first.samples == second.samples
        assert first.scale == second.scale
        for position in ("WR", "RB", "K"):
            for projected in (2.0, 8.0, 15.0):
                assert first.spread(position, projected) == second.spread(position, projected)
    assert plain.spread_model(SCORING, SEASON, 1).samples > 0


def test_a_record_written_after_the_source_was_built_is_read(tmp_path: Path) -> None:
    data = dataset()
    source = LineFilled(Baseline(data), data, tmp_path)
    assert ROOKIE not in source.project_week(SEASON, 1, TEAMS)

    path = write(tmp_path, record(home_game()))
    assert ROOKIE in source.project_week(SEASON, 1, TEAMS)

    before = path.stat()
    write(tmp_path, record(home_game(home_read(point=64.5))))
    os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns + 1_000_000_000))
    assert source.project_week(SEASON, 1, TEAMS)[ROOKIE].stats["rec_yd"] == pytest.approx(
        64.5 + 4.3
    )

    path.unlink()
    assert ROOKIE not in source.project_week(SEASON, 1, TEAMS)


def test_the_record_is_worked_out_once_while_its_file_is_unchanged(tmp_path: Path) -> None:
    source, _ = filled(tmp_path)

    assert source.conversions(SEASON) is source.conversions(SEASON)


def test_a_record_that_cannot_be_used_fills_nothing(tmp_path: Path) -> None:
    data = dataset()
    path = write(tmp_path, record(home_game()))
    path.write_text("{not json", encoding="utf-8")

    source = LineFilled(Baseline(data), data, tmp_path)

    assert source.project_week(SEASON, 1, TEAMS).keys() == {VETERAN, BACK, KICKER, OTHER}


def test_reading_the_lines_makes_no_request(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(*args: object, **kwargs: object) -> None:
        raise AssertionError("a request was made")

    monkeypatch.setattr(httpx.Client, "send", refuse)
    monkeypatch.setattr(httpx.AsyncClient, "send", refuse)
    monkeypatch.setattr(socket.socket, "connect", refuse)
    source, _ = filled(tmp_path)

    assert ROOKIE in source.project_week(SEASON, 1, TEAMS)


def test_without_a_data_directory_the_source_is_as_it_was(tmp_path: Path) -> None:
    data = dataset()
    plain = Baseline(data)

    def build(found: Dataset) -> Baseline:
        return Baseline(found)

    assert with_week_one_lines(plain, data, None) is plain
    assert lines_factory(build, None) is build
    wrapped = with_week_one_lines(plain, data, tmp_path)
    assert isinstance(wrapped, LineFilled)
    assert underlying(wrapped) is plain
    assert underlying(plain) is plain
    made = lines_factory(build, tmp_path)(data)
    assert isinstance(made, LineFilled)
    assert isinstance(made.inner, Baseline)
    assert made.dataset is data


def test_the_summary_says_when_the_lines_were_read_and_of_how_many_games(
    tmp_path: Path,
) -> None:
    later = read(*two_books(RECEIVING_YARDS, over_under("Rookie Wideout", 70.5)), at=LATER)
    source, data = filled(tmp_path, home_game(home_read(), later))

    assert line_summary(source, SEASON) == LineSummary((READ, LATER), 1, 2)
    assert line_summary(source, LAST) is None
    assert line_summary(Baseline(data), SEASON) is None


def test_a_game_read_before_its_books_posted_anything_counts_for_nothing(tmp_path: Path) -> None:
    empty = lined_game("MIA", "BUF", read(credits=0), event_id="e2")
    source, _ = filled(tmp_path, home_game(), empty)

    assert line_summary(source, SEASON) == LineSummary((READ,), 1, 2)


def test_a_rookie_back_is_projected_from_his_rushing_line(tmp_path: Path) -> None:
    source, _ = filled(tmp_path)

    back = source.project_week(SEASON, 1, TEAMS)[ROOKIE_BACK]

    assert back.position == "RB"
    assert back.stats["rush_yd"] == pytest.approx(45.5 + 3.4)
    assert back.lines is not None
    assert back.lines.filled == ("passing", "receiving")
    assert back.lines.touchdowns == "yards"


def test_a_rookie_kicker_is_scaled_to_last_seasons_kickers(tmp_path: Path) -> None:
    source, _ = filled(tmp_path)

    kicker = source.project_week(SEASON, 1, TEAMS)[ROOKIE_KICKER]

    # An even line of 7.5 is 7.5 plus the offset there, 0.11, in plain kicking points.
    assert 3.0 * kicker.stats["fgm"] + kicker.stats["xpm"] == pytest.approx(7.61)
    assert kicker.position == "K"


def test_a_projection_from_lines_is_the_records_with_his_opponent_set(tmp_path: Path) -> None:
    source, _ = filled(tmp_path)
    first = source.project_week(SEASON, 1, TEAMS)
    second = source.project_week(SEASON, 1, TEAMS)

    assert first[ROOKIE] == second[ROOKIE]
    kept = source.conversions(SEASON).players[ROOKIE].projection
    assert replace(first[ROOKIE], opponent=None) == kept


def played_week_one() -> Dataset:
    """The dataset, with week 1 played and the rookie wideout's game in it."""
    data = dataset()
    games = [
        replace(found, played=True) if (found.season, found.week) == (SEASON, 1) else found
        for found in data.schedule.games
    ]
    logs = dict(data.logs) | {ROOKIE: [log(1, "KC", "DAL", season=SEASON, rec=3.0, rec_yd=41.0)]}
    return Dataset(logs, {**data.positions, ROOKIE: "WR"}, Schedule(games))


def test_no_projection_from_lines_is_a_sample_even_of_a_played_week_one(tmp_path: Path) -> None:
    write(tmp_path, record(home_game()))
    data = played_week_one()
    source = LineFilled(Baseline(data), data, tmp_path)

    # The rookie played in week 1, so his projection from the lines would be a sample of its
    # own if a past week were ever projected with it.
    assert ROOKIE in source.project_week(SEASON, 1, TEAMS)
    assert backtest(source, data, SCORING, [(SEASON, 1)]) == backtest(
        Baseline(data), data, SCORING, [(SEASON, 1)]
    )
    # The spreads never measure a week as early as week 1 in any case, played or not.
    assert FIRST_TEST_WEEK > 1
    assert (SEASON, 1) not in backtest_weeks(data.schedule, SEASON, 2)


def test_the_review_grades_a_player_projected_from_his_lines(tmp_path: Path) -> None:
    write(tmp_path, record(home_game()))
    data = played_week_one()

    lined = replay_season(data, SEASON, SCORING, source=lines_factory(Baseline, tmp_path))
    plain = replay_season(data, SEASON, SCORING)

    (week,) = lined
    (rookie,) = [player for player in week.players if player.player_id == ROOKIE]
    assert (rookie.week, rookie.games, rookie.opponent) == (1, 0, "DAL")
    assert rookie.actual == pytest.approx(0.5 * 3.0 + 0.1 * 41.0)
    assert rookie.projected > 0
    # The review labels the calls on him from what his projection rested on.
    assert rookie.lines is not None
    assert rookie.lines.read_at == (READ,)
    # Without the lines he has nothing to go on, and everyone else is graded the same.
    assert [player for player in week.players if player.player_id != ROOKIE] == list(
        plain[0].players
    )
    # The backtest has no past lines, so none of its players rests on any.
    assert all(player.lines is None for player in plain[0].players)
