"""What the reports say of a starter with no game once every game of the week has kicked off
(#542).

Nobody can come in for him any more, so no report lists a change that takes him out. While a
game is still to come one does, since a free agent from it could still be picked up.
"""

from collections.abc import Callable
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from sportstools import cli
from sportstools.cli import main
from sportstools.config import Settings
from sportstools.lineup.matchup_report import WEEK_LOCKED
from sportstools.projections.models import Dataset, Schedule
from sportstools.projections.outlook import Projector
from sportstools.projections.sources import BASELINE
from sportstools.sleeper.lineup import fetch_leagues, fetch_lineups
from sportstools.sleeper.models import TWO_WEEK_FINAL
from sportstools.weekly import Week, team_matchup
from tests.fakes import LEAGUE_ID, FakeSleeper, game, set_week, standard_sleeper
from tests.offseason import let_go
from tests.test_cli_matchups import FRIDAY, SUNDAY_NIGHT, rival_dataset
from tests.test_cli_no_nfl_team import BACKUP, MATCHUPS, WADE, Run, team, with_backup
from tests.test_cli_playoffs import BRACKET, FINAL, later_weeks, league_settings
from tests.test_cli_survival import cutting_league, survival_dataset

NOBODY_COMES_IN = "- Every game this week has kicked off, so nobody can come in for him.\n"
# The night after week 15's other games.
MONDAY_NIGHT = SUNDAY_NIGHT + timedelta(days=1)


def on_a_bye(fake: FakeSleeper, player_id: str) -> None:
    """A player's NFL team has no game in week 15."""
    fake.routes["/players/nfl"][player_id]["team"] = "SEA"


IDLE = pytest.mark.parametrize(
    ("idle", "named", "why"),
    [
        (on_a_bye, "Wade Receiver (WR, SEA)", "- He is on a bye.\n"),
        (let_go, "Wade Receiver (WR)", "- He has no NFL team.\n"),
    ],
)


def one_more_game(kickoff: datetime | None) -> Dataset:
    """The made-up past, with one more game in week 15, at this time or with none given. No
    player in these tests is on either team."""
    data = with_backup(rival_dataset())
    more = game(15, "NE", "NYJ", kickoff=kickoff)
    return replace(data, schedule=Schedule([*data.schedule.games, more]))


@pytest.fixture
def run(tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch) -> Run:
    """Runs a command on Sunday night of week 15, once its every game has kicked off."""
    monkeypatch.setattr(cli, "current_time", lambda: SUNDAY_NIGHT)
    settings = Settings(
        sleeper_username="test_manager", cache_dir=tmp_path / "cache", projection_source=BASELINE
    )

    def _run(fake: FakeSleeper, *argv: str, data: Dataset | None = None) -> str:
        command = [*argv, "--league", LEAGUE_ID]
        dataset = data or with_backup(rival_dataset())
        code = main(command, settings=settings, client=fake.client(), dataset=dataset)
        assert code == 0
        return capsys.readouterr().out

    return _run


@IDLE
def test_start_sit_leaves_a_starter_with_no_game_where_he_is(
    run: Run, idle: Callable[[FakeSleeper, str], None], named: str, why: str
) -> None:
    fake = team(BACKUP)
    idle(fake, WADE)

    out = run(fake, "start-sit")

    assert "No changes to make.\n" in out
    assert "Take " not in out
    assert "(nobody available)" not in out
    # He is shown in his slot, with why he stays there.
    slot = out[out.index(f"    WR          {named}") :]
    assert slot.splitlines(keepends=True)[1:3] == [
        f"                  {why}",
        f"                  {NOBODY_COMES_IN}",
    ]


@IDLE
@pytest.mark.parametrize("kickoff", [MONDAY_NIGHT, None])
def test_start_sit_takes_him_out_while_a_game_is_still_to_come(
    run: Run,
    idle: Callable[[FakeSleeper, str], None],
    named: str,
    why: str,
    kickoff: datetime | None,
) -> None:
    """The game is none of the league's players', and one without a time may be to come."""
    fake = team(BACKUP)
    idle(fake, WADE)

    out = run(fake, "start-sit", data=one_more_game(kickoff))

    assert f"Take {named} out of WR: nobody available can replace him\n" in out
    assert why in out
    assert NOBODY_COMES_IN not in out


@pytest.mark.parametrize("idle", [on_a_bye, let_go])
def test_the_digest_counts_no_change(run: Run, idle: Callable[[FakeSleeper, str], None]) -> None:
    fake = team(BACKUP)
    fake.routes[BRACKET] = FINAL
    idle(fake, WADE)

    assert run(fake, "digest").startswith(
        "Week 15: no changes to make\nSynthetic League: No changes to make. "
    )
    to_come = run(fake, "digest", data=one_more_game(MONDAY_NIGHT))
    assert to_come.startswith("Week 15: 1 change to make, 1 lineup alert\n")


def test_a_round_over_two_weeks_gives_one_chance_once_the_week_is_locked(run: Run) -> None:
    """Its first week stays in view, with nothing in it left to change."""
    fake = team(BACKUP)
    league_settings(fake, playoff_round_type=TWO_WEEK_FINAL)
    fake.routes[BRACKET] = FINAL
    fake.routes[f"{MATCHUPS}/16"] = fake.routes[f"{MATCHUPS}/15"]
    let_go(fake, WADE)

    out = run(fake, "matchups", data=with_backup(later_weeks()))

    assert "  Chance to win the round of weeks 15 and 16: " in out
    assert f"    {WEEK_LOCKED} Week 16's lineup is still to set.\n" in out
    assert "The start/sit changes" not in out
    assert "with the start/sit changes" not in out
    assert "Take " not in out
    row = next(line for line in out.splitlines() if line.startswith("    WR          Wade"))
    assert row.split()[-4:] == ["0.0", "no", "NFL", "team"]


@pytest.mark.parametrize(
    ("week", "now", "changeable"),
    [
        (15, FRIDAY, True),
        (15, SUNDAY_NIGHT, False),
        # The round's last week, whose lineups are its own.
        (16, FRIDAY + timedelta(weeks=1), True),
        (16, SUNDAY_NIGHT + timedelta(weeks=1), False),
    ],
)
def test_the_opponent_may_change_a_lineup_of_the_round_until_its_week_is_locked(
    run: Run, monkeypatch: pytest.MonkeyPatch, week: int, now: datetime, changeable: bool
) -> None:
    """His starter with no game is still listed, with why he will not score (#556)."""
    monkeypatch.setattr(cli, "current_time", lambda: now)
    fake = team(BACKUP)
    league_settings(fake, playoff_round_type=TWO_WEEK_FINAL)
    fake.routes[BRACKET] = FINAL
    fake.routes[f"{MATCHUPS}/16"] = fake.routes[f"{MATCHUPS}/15"]
    set_week(fake, week)
    on_a_bye(fake, "203")

    out = run(fake, "matchups", data=with_backup(later_weeks()))

    assert "  Chance to win the round of weeks 15 and 16: " in out
    line = (
        "  - Rival Manager starts 1 slot that will not score as it stands, so they may still "
        "change their lineup.\n"
    )
    assert (line in out) is changeable
    assert ("still change" in out) is changeable
    row = next(line for line in out.splitlines() if line.startswith("    WR          Rival"))
    assert row.split()[-2:] == ["0.0", "bye"]


def test_a_league_that_cuts_a_team_each_week_lists_no_change_once_the_week_is_locked() -> None:
    """Exposure asks for the chance to survive after every kickoff."""
    fake = cutting_league(standard_sleeper())
    let_go(fake, WADE)
    with fake.client() as client:
        user, _, leagues = fetch_leagues(client, "test_manager")
        entry = fetch_lineups(client, user, leagues[:1])[0]
        projector = Projector(survival_dataset())
        context = Week(client, user, projector, client.players(), 2026, 15, SUNDAY_NIGHT)
        outlook = team_matchup(context, entry, locked=True).survival

    assert outlook is not None
    assert outlook.locked
    assert outlook.changes == ()
    assert outlook.recommended is None
    assert outlook.recommended_chance is None
