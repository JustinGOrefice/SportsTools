"""What this week counts for in a player's value while its games are played (#576): all of it
until his own game kicks off, and nothing after.

The made-up league has two teams and no playoffs, so it plays on to week 17, and the week's game
between KC and DAL is on the Thursday. Nothing here is real league data.
"""

from collections.abc import Callable
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from sportstools import cli
from sportstools.cli import main
from sportstools.config import Settings
from sportstools.lineup.playoffs import Out
from sportstools.projections.models import Dataset, Schedule
from sportstools.projections.sources import BASELINE
from sportstools.values.report import (
    begun_line,
    covers_line,
    idle_line,
    lead_lines,
    nothing_left,
    replacement_line,
)
from sportstools.values.worth import Ended, LeagueValues
from sportstools.weekly import ONLY_DYNASTY, player_values, review_worth, team_trade, team_values
from tests.draft.builders import with_draft
from tests.fakes import LEAGUE_ID, FakeSleeper
from tests.playoff_league import playoff_dataset, playoff_league, week_of
from tests.test_cli_matchups import FRIDAY, SUNDAY_NIGHT, THURSDAY_NIGHT
from tests.test_cli_playoff_weeks import six

WEEK = timedelta(weeks=1)
# The day before the Thursday game.
WEDNESDAY = THURSDAY_NIGHT - timedelta(days=1)
LAST_WEEK = 2 * WEEK
THURSDAY_TEAMS = {"KC", "DAL"}
# The NFL team of your quarterback plays on Thursday, and your receiver's on Sunday.
QUINN, WADE, RUSH = "101", "103", "102"
# A free agent ruled out of the week.
OUT = "204"


def thursday_games() -> Dataset:
    """The playoff tests' made-up past, with the KC and DAL game of weeks 15 to 17 on Thursday."""
    data = playoff_dataset()
    games = [
        replace(game, kickoff=THURSDAY_NIGHT + (game.week - 15) * WEEK)
        if game.season == 2026 and game.week >= 15 and game.home == "KC"
        else game
        for game in data.schedule.games
    ]
    return replace(data, schedule=Schedule(games))


def league(week: int = 15, **settings: Any) -> FakeSleeper:
    return playoff_league(None, teams=2, week=week, playoff_week_start=0, **settings)


def values_of(fake: FakeSleeper, now: datetime, **when: Any) -> LeagueValues | str | None:
    """The values `values` shows for your team, or why it shows none."""
    context, entry = week_of(fake, now=now, dataset=thursday_games(), **when)
    (team,) = player_values(context, [entry], 20).teams
    return team.values or team.over


def counted(fake: FakeSleeper, now: datetime, **when: Any) -> LeagueValues:
    found = values_of(fake, now, **when)
    assert isinstance(found, LeagueValues)
    return found


@pytest.fixture
def run(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> Callable[..., str]:
    settings = Settings(
        sleeper_username="test_manager", cache_dir=tmp_path / "cache", projection_source=BASELINE
    )

    def _run(fake: FakeSleeper, now: datetime, *argv: str) -> str:
        monkeypatch.setattr(cli, "current_time", lambda: now)
        command = [*argv, "--league", LEAGUE_ID]
        code = main(command, settings=settings, client=fake.client(), dataset=thursday_games())
        assert code == 0
        return capsys.readouterr().out

    return _run


def test_this_week_counts_until_a_player_s_own_game_kicks_off() -> None:
    before, after = (counted(league(), now) for now in (WEDNESDAY, THURSDAY_NIGHT))

    assert before.weeks == after.weeks == (15, 16, 17)
    assert (before.begun, after.begun) == (None, 15)
    teams = set()
    for value in after.values:
        was = before.get(value.player_id)
        assert was is not None
        assert value.rate == was.rate
        if value.outlook.team in THURSDAY_TEAMS:
            teams.add(value.outlook.team)
            assert (value.weeks, was.weeks) == (2, 3)
            assert value.points == pytest.approx(was.points * 2 / 3)
        else:
            assert value == was
    assert teams == THURSDAY_TEAMS


def test_a_player_ruled_out_is_worth_the_same_all_week() -> None:
    """The week counts nothing for him, before his NFL team's kickoff or after it, and he is set
    against the replacement player over the weeks he may play in."""
    fake = league()
    fake.routes["/players/nfl"][OUT]["team"] = "KC"

    wednesday, thursday, sunday = (
        counted(fake, now).get(OUT) for now in (WEDNESDAY, THURSDAY_NIGHT, SUNDAY_NIGHT)
    )

    assert wednesday is not None
    assert wednesday.outlook.ruled_out
    assert wednesday == thursday == sunday
    level = counted(fake, SUNDAY_NIGHT).replacements["WR"]
    assert (wednesday.weeks, wednesday.replacement) == (2, level.points)
    assert level.points > 0


def test_the_report_says_once_that_this_week_counts_for_some_players_alone(
    run: Callable[..., str],
) -> None:
    line = (
        "  Week 15 counts only for players whose game has not kicked off. One who has played is "
        "set against the replacement player over the weeks after it.\n"
    )
    begins = "  Values for weeks 15 to 17, with 2 teams.\n"

    before, after = (run(league(), now, "values") for now in (WEDNESDAY, FRIDAY))

    assert f"{begins}  Replacement level: " in before
    levels = before.split("  Replacement level: ")[1].split("\n")[0]
    assert "kicked off." not in before.split("\n\n")[0]
    # The same as before the week, and said to be for those yet to play.
    assert f"{begins}{line}  Replacement level for players yet to play: {levels}\n" in after
    assert after.count(line) == 1


def test_once_every_game_has_kicked_off_the_week_counts_for_nobody() -> None:
    fake = league()
    found = counted(fake, SUNDAY_NIGHT)
    next_week = counted(fake, SUNDAY_NIGHT, week=16, current=15)

    assert (found.weeks, found.idle, found.begun) == ((16, 17), (), 15)
    assert lead_lines(found) == [
        "Values for weeks 16 to 17, with 2 teams.",
        "Every game of week 15 has kicked off, so it is not counted.",
        replacement_line(found),
    ]
    # The one over the weeks after it, for everybody.
    assert replacement_line(found).startswith("Replacement level: ")
    points, asked_early = (
        # But for the one ruled out of whichever week comes first.
        {value.player_id: value.points for value in values.values if value.player_id != OUT}
        for values in (found, next_week)
    )
    assert points == asked_early


def test_a_later_week_asked_for_counts_in_full_whatever_has_kicked_off_in_this_one() -> None:
    before, after = (
        counted(league(), now, week=16, current=15) for now in (WEDNESDAY, SUNDAY_NIGHT)
    )

    assert after.begun is None
    assert after == before


def test_a_player_who_has_played_in_the_last_week_has_a_value_of_nothing() -> None:
    found = counted(league(17), FRIDAY + LAST_WEEK, week=17)

    assert found.weeks == (17,)
    line = begun_line(found)
    assert line == (
        "Week 17 counts only for players whose game has not kicked off. One who has played is "
        "worth nothing more this season."
    )
    for player_id in (QUINN, RUSH):
        value = found.get(player_id)
        assert value is not None
        assert (value.points, value.weeks, value.value) == (0, 0, 0)
    wade = found.get(WADE)
    assert wade is not None
    assert wade.value > 0


@pytest.mark.parametrize(
    ("kind", "after"), [(0, ""), (1, f" {ONLY_DYNASTY}")], ids=["redraft", "keeper"]
)
def test_with_the_last_week_s_games_all_kicked_off_nothing_is_left_to_be_worth(
    kind: int, after: str
) -> None:
    fake = league(17, type=kind)

    found = values_of(fake, SUNDAY_NIGHT + LAST_WEEK, week=17)
    worth = review_worth(*week_of(fake, now=SUNDAY_NIGHT + LAST_WEEK, week=17))

    line = nothing_left(Out.KICKED_OFF)
    assert line == (
        "Your team has no game left to kick off, so nothing is left this season for a player to "
        "be worth."
    )
    assert found == worth == f"{line}{after}"


def test_a_team_that_was_out_before_the_last_kickoff_is_still_told_so() -> None:
    # Your team, number 1, has no game in the week of the final.
    fake = six(None, week=17, pairs={17: [(2, 3), (4, 5)]})

    found = values_of(fake, SUNDAY_NIGHT + LAST_WEEK, week=17)

    assert found == nothing_left(Out.PLACES)


@pytest.mark.parametrize("week", [15, 17])
def test_what_a_player_is_worth_after_the_season_is_the_same_all_week(week: int) -> None:
    fake, off = league(week, type=2), (week - 15) * WEEK

    wednesday, friday, sunday = (
        counted(fake, now + off, week=week) for now in (WEDNESDAY, FRIDAY, SUNDAY_NIGHT)
    )

    later = wednesday.later()
    assert later
    for values in (friday, sunday):
        now = values.later()
        assert now == later
        assert values.rates == wednesday.rates
    # Once the last week has kicked off, those are all that is left.
    over = Ended(2026, 17, Out.KICKED_OFF) if week == 17 else None
    assert (sunday.ended, friday.ended) == (over, None)
    if over is not None:
        assert covers_line(sunday) == (
            "Values for the seasons from 2027 on, with 2 teams. Your team has no game left to "
            "kick off, so nothing of 2026 counts."
        )
        assert {value.weeks for value in sunday.values} == {0}
        assert lead_lines(sunday) == [covers_line(sunday), replacement_line(sunday)]


def test_a_week_that_does_not_count_for_your_team_is_not_said_to_count_for_some() -> None:
    found = counted(six(), FRIDAY)

    assert (found.weeks, found.idle, found.begun) == ((16, 17), (15,), None)
    assert lead_lines(found) == [covers_line(found), idle_line(found), replacement_line(found)]


def test_the_draft_board_and_the_reviews_count_the_weeks_to_come_too(
    run: Callable[..., str],
) -> None:
    fake = league()
    with_draft(fake)

    board = run(fake, FRIDAY, "draft", "--top", "1")
    context, entry = week_of(fake, now=FRIDAY, dataset=thursday_games())
    values, worth = team_values(context, entry).values, review_worth(context, entry)

    assert "  Week 15 counts only for players whose game has not kicked off. " in board
    assert values is not None
    assert not isinstance(worth, str)
    quinn = values.get(QUINN)
    assert quinn is not None
    assert quinn.weeks == 2
    assert worth.worths[QUINN].season == pytest.approx(quinn.value, abs=0.005)


@pytest.mark.parametrize("now", [WEDNESDAY, FRIDAY, SUNDAY_NIGHT])
def test_a_trade_shows_the_values_values_does(now: datetime) -> None:
    fake = league()
    values = counted(fake, now)
    context, entry = week_of(fake, now=now, dataset=thursday_games())

    trade = team_trade(context, entry, ["Quinn Backer"], ["Fourth Wideout"]).analysis

    shown = [*trade.yours.gives, *trade.yours.gets]
    assert len(shown) == 2
    for traded in shown:
        assert traded.value is not None
        assert traded.value == values.get(traded.outlook.player_id)
