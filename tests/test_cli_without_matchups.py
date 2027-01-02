"""What each command does when Sleeper does not give one league's matchups of the week, beside
another league of the same user whose matchups it gives (#599). Every league, team and player here
is made up."""

from collections.abc import Callable
from copy import deepcopy
from pathlib import Path

import pytest

from sportstools import cli
from sportstools.bets.log import write_log
from sportstools.cli import main
from sportstools.config import Settings
from sportstools.exposure.report import NO_GAMES
from sportstools.lineup.alerts import GAME_UNREAD, NO_TEAM, NOTHING_TO_FIX, season_over
from sportstools.lineup.matchup_report import UNREAD
from sportstools.projections.models import Dataset
from sportstools.projections.sources import BASELINE
from tests.bets.builders import bet
from tests.fakes import LEAGUE_ID, USER_ID, FakeSleeper, league_json
from tests.offseason import let_go
from tests.test_cli_exposure import SUNDAY
from tests.test_cli_matchups import FRIDAY, rival_dataset, thursday_game, with_rival

LEAGUES = f"/user/{USER_ID}/leagues/nfl/2026"
MISSING = f"/league/{LEAGUE_ID}/matchups/15"
ROSTERS = f"/league/{LEAGUE_ID}/rosters"
PLAIN_ID = "800000000000000077"
PLAIN = f"/league/{PLAIN_ID}/matchups/15"

# What `alerts` and `start-sit` say of the lineup both teams have, with nobody in its FLEX slot.
EMPTY = (
    "  FLEX        Nobody starts here.\n"
    "              You could start: Tad Ender (TE, DET), Flex Option (WR, GB) [Questionable].\n"
)
QUARTERBACK = "Quinn Backer"
POINTS = "  Projected points: 55.3 now, 65.1 with these changes (+9.9)."


@pytest.fixture
def sleeper(sleeper: FakeSleeper) -> FakeSleeper:
    """Two leagues alike but for their names, each in the first week of its playoffs and with a
    game for your team. Sleeper does not give the matchups of the first."""
    with_rival(sleeper)
    sleeper.routes[LEAGUES] = [league_json(), league_json(league_id=PLAIN_ID, name="Plain League")]
    for part in ("rosters", "users", "matchups/15"):
        found = sleeper.routes[f"/league/{LEAGUE_ID}/{part}"]
        sleeper.routes[f"/league/{PLAIN_ID}/{part}"] = deepcopy(found)
    del sleeper.routes[MISSING]
    return sleeper


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    # The figures these tests check were worked out with the baseline's projections.
    return Settings(
        sleeper_username="test_manager",
        cache_dir=tmp_path / "cache",
        bets_file=tmp_path / "bets.csv",
        projection_source=BASELINE,
    )


@pytest.fixture(autouse=True)
def friday(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cli, "current_time", lambda: FRIDAY)


Run = Callable[..., str]


@pytest.fixture
def run(sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]) -> Run:
    """Runs a command that goes well, and gives what it prints."""

    def ran(*argv: str, dataset: Dataset | None = None) -> str:
        code = main(
            [*argv],
            settings=settings,
            client=sleeper.client(),
            dataset=dataset or rival_dataset(),
        )
        out, err = capsys.readouterr()
        assert (code, err) == (0, "")
        return out

    return ran


def with_settings(sleeper: FakeSleeper, **settings: int) -> None:
    """Settings of the league whose matchups are missing."""
    sleeper.routes[LEAGUES][0]["settings"] |= settings


def test_alerts_show_every_league_s_and_say_that_a_game_is_not_known(run: Run) -> None:
    out = run("alerts")

    assert out.startswith(
        "Lineup alerts for week 15 of 2026: 2 to look at\n"
        "\n"
        "Synthetic League (2026): Synthetic Squad\n"
        f"  {GAME_UNREAD}\n"
        f"{EMPTY}"
        "\n"
        "Plain League (2026): Synthetic Squad\n"
        f"{EMPTY}"
        "\n"
    )


def test_alerts_with_nothing_to_fix_say_so_and_that_a_game_is_not_known(
    sleeper: FakeSleeper, run: Run
) -> None:
    sleeper.routes[ROSTERS][0]["starters"] = ["101", "102", "103", "106", "105"]

    out = run("alerts")

    assert f"Synthetic Squad\n  {NOTHING_TO_FIX} {GAME_UNREAD}\n\nPlain League" in out


def test_start_sit_makes_every_league_s_calls_and_says_the_same(run: Run) -> None:
    out = run("start-sit")

    first, second = out.split("Plain League (2026), week 15: Synthetic Squad\n")
    title, calls = first.split("Synthetic League (2026), week 15: Synthetic Squad\n")
    assert title.startswith("Injury statuses")
    assert calls.startswith(f"{POINTS} {GAME_UNREAD}\n")
    # The calls are those of the league whose matchups Sleeper gives.
    assert second.startswith(calls.replace(f" {GAME_UNREAD}", "").rstrip())


@pytest.mark.parametrize("command", ["alerts", "start-sit"])
def test_before_its_playoffs_a_league_s_report_is_whole_without_its_matchups(
    sleeper: FakeSleeper, run: Run, command: str
) -> None:
    with_settings(sleeper, playoff_week_start=16)
    without = run(command)
    sleeper.routes[MISSING] = sleeper.routes[PLAIN]

    whole = run(command)

    assert without == whole


@pytest.mark.parametrize("command", ["alerts", "start-sit"])
def test_a_season_that_is_over_is_told_without_its_matchups(
    sleeper: FakeSleeper, run: Run, command: str
) -> None:
    # Two teams, and so one round, in week 14.
    with_settings(sleeper, playoff_week_start=14, playoff_teams=2)

    out = run(command)

    assert f": Synthetic Squad\n  {season_over(14)}\n" in out
    assert GAME_UNREAD not in out


@pytest.mark.parametrize("command", ["alerts", "start-sit"])
def test_an_answer_that_cannot_be_read_is_a_missing_one(
    sleeper: FakeSleeper, run: Run, caplog: pytest.LogCaptureFixture, command: str
) -> None:
    sleeper.routes[MISSING] = {"error": "made up"}

    out = run(command)

    assert out.count(GAME_UNREAD) == 1
    assert "Could not read the week's matchups from Sleeper: Sleeper's matchups resp" in caplog.text


@pytest.mark.parametrize("command", ["alerts", "start-sit", "exposure"])
def test_sleeper_is_asked_for_them_once(sleeper: FakeSleeper, run: Run, command: str) -> None:
    # A starter's NFL team let him go after the game on Thursday, which the matchups would say.
    let_go(sleeper, "103")
    data = rival_dataset(thursday_game())

    run(command, dataset=data)

    assert sleeper.requests.count(MISSING) == 1
    assert sleeper.requests.count(PLAIN) == 1


def test_alerts_ask_for_no_matchups_of_a_league_without_a_team(
    sleeper: FakeSleeper, run: Run
) -> None:
    sleeper.routes[ROSTERS] = sleeper.routes[ROSTERS][1:]

    out = run("alerts")

    assert f"Synthetic League (2026)\n  {NO_TEAM}\n" in out
    assert MISSING not in sleeper.requests


@pytest.mark.parametrize("command", ["alerts", "start-sit", "exposure"])
@pytest.mark.parametrize("gone", [LEAGUES, ROSTERS, "/players/nfl"])
def test_anything_else_sleeper_does_not_give_still_ends_the_command(
    sleeper: FakeSleeper,
    settings: Settings,
    capsys: pytest.CaptureFixture[str],
    command: str,
    gone: str,
) -> None:
    del sleeper.routes[gone]

    code = main([command], settings=settings, client=sleeper.client(), dataset=rival_dataset())

    assert code == 1
    assert capsys.readouterr() == ("", f"error: Sleeper has nothing at {gone}\n")


@pytest.mark.parametrize("command", ["matchups", "playoffs"])
def test_the_chances_alone_still_end_with_the_error(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str], command: str
) -> None:
    final = [{"r": 1, "m": 1, "t1": 1, "t2": 2, "w": None, "l": None, "p": 1}]
    for league_id in (LEAGUE_ID, PLAIN_ID):
        sleeper.routes[f"/league/{league_id}/winners_bracket"] = final

    code = main([command], settings=settings, client=sleeper.client(), dataset=rival_dataset())

    assert code == 1
    assert capsys.readouterr() == ("", f"error: Sleeper has nothing at {MISSING}\n")


def test_exposure_leaves_the_league_out_and_has_the_rest_in_full(
    sleeper: FakeSleeper, settings: Settings, run: Run
) -> None:
    write_log(settings.bets_file, [bet(id=1, kickoff=SUNDAY, point=-3.5)])
    both = run("exposure")
    alone = run("exposure", "--league", "Plain")

    assert both == alone.replace(
        "\n\nYour lineups and your opponents'",
        f"\n\nLeagues left out\n  Synthetic League: {UNREAD}\n\nYour lineups and your opponents'",
    )
    assert "Quinn Backer (QB, KC): 18.1 in Plain League (chance to win 4% to 9%)" in both
    assert "#1 Kansas City Chiefs -3.5 -110 at FanDuel, $20.00" in both


def test_exposure_does_not_say_that_nothing_rides_on_a_game_it_cannot_tell(run: Run) -> None:
    out = run("exposure", "--league", LEAGUE_ID)

    assert NO_GAMES not in out
    assert f"Leagues left out\n  Synthetic League: {UNREAD}\n" in out


def test_exposure_does_not_say_that_a_player_is_in_no_lineup_when_it_cannot_tell(
    sleeper: FakeSleeper, run: Run, settings: Settings
) -> None:
    # He starts for you in both leagues. Plain League starts him no longer.
    for part in ("rosters", "matchups/15"):
        team = sleeper.routes[f"/league/{PLAIN_ID}/{part}"][0]
        team["starters"] = ["0" if player == "101" else player for player in team["starters"]]
    prop = bet(
        kickoff=SUNDAY, market="player_pass_yds", selection="Over", point=250.5, player=QUARTERBACK
    )
    write_log(settings.bets_file, [prop])

    both, alone = run("exposure"), run("exposure", "--league", "Plain")

    assert f"{QUARTERBACK}, in no lineup" not in both
    assert f"{QUARTERBACK}, in no lineup" in alone


def test_exposure_gives_a_season_that_is_over_as_the_reason(sleeper: FakeSleeper, run: Run) -> None:
    with_settings(sleeper, playoff_week_start=14, playoff_teams=2)

    out = run("exposure")

    assert f"Leagues left out\n  Synthetic League: {season_over(14)}\n" in out
