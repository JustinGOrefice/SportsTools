"""What the board's lead and notes say for the leagues the command's own tests do not have. Every
player and league here is made up."""

from collections.abc import Mapping, Sequence
from dataclasses import replace

import pytest

from sportstools.draft.board import Available
from sportstools.draft.follow import Board, DraftReport, LeagueDrafts
from sportstools.draft.preseason import Preseason, Unplayed
from sportstools.draft.report import (
    FORECAST_LINE,
    INJURIES_NOTE,
    NO_FORECAST_NOTE,
    NO_GAME_NOTE,
    OTHERS_LATER_NOTE,
    UNKNOWN_PICKS_NOTE,
    UNPLAYED_NOTE,
    UNSIGNED_NOTE,
    best_table,
    forecast_later_note,
    lead,
    left_out_lines,
    notes,
)
from sportstools.projections.outlook import PlayerOutlook
from sportstools.sleeper.lineup import LeagueLineup
from sportstools.sleeper.models import Draft, League
from sportstools.values.worth import LeagueValues, PlayerValue, Replacement
from tests.fakes import league_json

SEASON = 2027
NO_STATISTICS = "2027 has no statistics yet."
BEFORE = Preseason(SEASON)


def valued(position: str, *, later: float | None = None) -> PlayerValue:
    outlook = PlayerOutlook("1", "Wire Wonder", position=position, team="GB")
    return PlayerValue(outlook, 100.0, 17, 90.0, 6.0, later=later)


def drafts(
    *shown: PlayerValue,
    starters: Mapping[str, int] | None = None,
    later_cap: int | None = None,
    weights: Mapping[int, float] | None = None,
    preseason: Preseason | None = BEFORE,
) -> LeagueDrafts:
    levels = {
        position: Replacement(position, count, 90.0)
        for position, count in (starters or {"RB": 24}).items()
    }
    values = LeagueValues(
        (1, 2, 3),
        12,
        shown,
        levels,
        counts_later=later_cap is not None,
        later_cap=later_cap,
        weights=weights,
    )
    board = Board(
        Draft.model_validate({"draft_id": "9"}),
        rookie=False,
        order=None,
        clock=None,
        picks=(),
        yours=(),
        available=[Available(value, 0.0) for value in shown],
        valued=len(shown),
        unvalued=0,
    )
    entry = LeagueLineup(League.model_validate(league_json()), None)
    return LeagueDrafts(entry, boards=(board,), values=values, preseason=preseason)


def notes_of(*leagues: LeagueDrafts) -> Sequence[str]:
    return notes(DraftReport(SEASON, leagues, season_notes=(NO_STATISTICS,)))


@pytest.mark.parametrize("position", ["K", "DEF", "LB"])
def test_a_board_with_players_the_projections_rate_says_what_they_rest_on(position: str) -> None:
    redraft = notes_of(drafts(valued(position)))
    dynasty = notes_of(drafts(valued(position), later_cap=5))

    assert redraft[-1] == dynasty[-1] == NO_STATISTICS
    assert OTHERS_LATER_NOTE not in redraft
    assert OTHERS_LATER_NOTE in dynasty


def test_a_board_with_the_forecast_s_players_alone_does_not() -> None:
    found = notes_of(drafts(valued("RB", later=5.0), later_cap=5))

    for note in (NO_STATISTICS, OTHERS_LATER_NOTE, UNSIGNED_NOTE, NO_FORECAST_NOTE):
        assert note not in found


def test_the_statistics_are_spoken_of_once_for_leagues_of_both_kinds() -> None:
    found = notes_of(drafts(valued("K")), drafts(valued("RB"), preseason=None))

    assert found.count(NO_STATISTICS) == 1


def test_a_dynasty_league_past_the_sizes_the_later_seasons_were_fitted_on_is_told_so() -> None:
    starters = {"QB": 45, "RB": 48, "WR": 117, "LB": 200}

    (said,) = (line for line in lead(drafts(starters=starters, later_cap=5)) if "rely" in line)

    assert said == (
        "This league starts 45 at QB and 117 at WR, more than the forecast of later seasons was "
        "made for, so do not rely on Later there."
    )
    # A redraft league counts no later season, and one of a usual size is within the fit.
    for usual in (drafts(starters=starters), drafts(starters={"QB": 32, "RB": 48}, later_cap=5)):
        assert not [line for line in lead(usual) if "rely" in line]


def test_the_notes_say_what_a_hurt_player_loses() -> None:
    assert (
        "In the last 21 days before the season a quarterback, running back, receiver or tight end "
        "who is out, doubtful or suspended keeps 54% of his forecast as if he were fit, and one on "
        "a reserve list 29%"
    ) in INJURIES_NOTE
    assert (
        "in the last 21 days before the season a quarterback, running back, receiver or tight end "
        "on a reserve list who would be forecast under 10 points a game if he were fit, at half a "
        "point a catch, counts for less, and under 6 for nothing."
    ) in forecast_later_note(5)


@pytest.mark.parametrize(
    ("unplayed", "mark"),
    [
        (Unplayed(), ""),
        (Unplayed({"1": 9.0}), " [forecast]"),
        (Unplayed({"1": 9.0}, {"1": 7}), " [rookie, NFL pick 7]"),
        (Unplayed({"1": 9.0}, {"1": None}), " [rookie, undrafted]"),
        (Unplayed({"1": 9.0}, {"1": None}, frozenset("1")), " [rookie, NFL pick not known]"),
    ],
)
def test_once_the_season_has_begun_a_player_with_no_game_is_marked(
    unplayed: Unplayed, mark: str
) -> None:
    league = replace(drafts(valued("RB"), preseason=None), unplayed=unplayed)
    (board,) = league.boards

    _, ((_, name, *_),) = best_table(board, league)
    assert name == f"Wire Wonder (RB, GB){mark}"
    said = notes_of(league)
    assert (UNPLAYED_NOTE in said, UNKNOWN_PICKS_NOTE in said) == (bool(mark), "known" in mark)
    assert (FORECAST_LINE in lead(league)) is bool(mark)

    # A draft that is over lists nobody.
    over = replace(board, draft=Draft.model_validate({"draft_id": "9", "status": "complete"}))
    assert FORECAST_LINE not in lead(replace(league, boards=(over,)))


@pytest.mark.parametrize(
    ("veterans", "said"),
    [
        (1, ["Not ranked: 1 veteran with no game in this season's statistics or last season's, "]),
        (2, ["Not ranked: 2 veterans with no game in this season's statistics or last season's, "]),
        (0, []),
    ],
)
def test_veterans_with_no_value_are_counted(veterans: int, said: list[str]) -> None:
    league = drafts(valued("RB"), preseason=None)
    board = replace(league.boards[0], unvalued_veterans=veterans)

    assert left_out_lines(board) == [f"{line}so with no value." for line in said]
    assert (NO_GAME_NOTE in notes_of(replace(league, boards=(board,)))) is bool(veterans)


def test_a_league_that_cuts_a_team_each_week_says_how_its_weeks_count() -> None:
    weighted = lead(drafts(weights={1: 1.0, 2: 0.9, 3: 0.8}))

    assert len(weighted) == len(lead(drafts())) + 1
    assert "so a value is what he is worth to you." in weighted[-1]
