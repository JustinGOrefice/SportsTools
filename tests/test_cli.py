from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from sportstools import __version__, cli
from sportstools.cli import main
from sportstools.config import Settings
from sportstools.projections.models import Dataset, Schedule
from sportstools.projections.nflverse import NflverseError
from sportstools.projections.sources import BASELINE
from sportstools.sleeper.cache import FileCache
from sportstools.sleeper.lineup import LineupPlayer
from sportstools.sleeper.models import TWO_WEEK_FINAL
from sportstools.waivers import report as waiver_report
from tests.fakes import (
    LEAGUE_ID,
    USER_ID,
    FakeSleeper,
    clock_at,
    league_json,
    roster_json,
    set_week,
    standard_dataset,
    unscored,
)
from tests.waivers.builders import waiver_dataset, waiver_sleeper


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    # The figures these tests check were worked out with the baseline's projections.
    return Settings(
        sleeper_username="test_manager", cache_dir=tmp_path / "cache", projection_source=BASELINE
    )


def test_version(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc:
        main(["--version"])
    assert exc.value.code == 0
    assert capsys.readouterr().out.strip() == f"sportstools {__version__}"


def test_a_command_is_required(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc:
        main([])
    assert exc.value.code == 2
    assert "command" in capsys.readouterr().err


def test_the_help_says_that_waivers_may_name_a_move_to_reserve_in_place_of_a_drop(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(SystemExit):
        main(["--help"])
    shown = " ".join(capsys.readouterr().out.split())

    assert (
        "with who to drop where the roster is full, or who to move to an open reserve spot" in shown
    )


def test_leagues(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["leagues"], settings=settings, client=sleeper.client()) == 0

    assert capsys.readouterr().out == (
        "Test Manager's NFL leagues in 2026:\n"
        "\n"
        f"Synthetic League ({LEAGUE_ID}): 2 teams, in_season\n"
        "  Starting slots: QB, RB, WR, FLEX, SUPER_FLEX; bench 3\n"
        "  Points per reception: 1\n"
        "\n"
        "Commissioner Only (800000000000000002): 1 teams, in_season\n"
        "  Starting slots: QB, RB, WR, FLEX, SUPER_FLEX; bench 3\n"
        "  Points per reception: 1\n"
    )


def test_leagues_with_little_known_about_one(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    sleeper.routes[f"/user/{USER_ID}/leagues/nfl/2026"] = [
        league_json(
            total_rosters=None, status=None, roster_positions=None, scoring_settings={"rec": 0.5}
        )
    ]

    assert main(["leagues"], settings=settings, client=sleeper.client()) == 0

    assert capsys.readouterr().out.splitlines()[2:] == [
        f"Synthetic League ({LEAGUE_ID}): teams unknown, status unknown",
        "  Starting slots: none; bench 0",
        "  Points per reception: 0.5",
    ]


def test_lineup_shows_every_league(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["lineup"], settings=settings, client=sleeper.client()) == 0

    assert capsys.readouterr().out == (
        "Week 15 of the 2026 season\n"
        "\n"
        "Synthetic League (2026): Synthetic Squad, 8-5-1\n"
        "  QB          Quinn Backer (QB, KC)\n"
        "  RB          Rush Carrier (RB, DAL)\n"
        "  WR          Wade Receiver (WR, MIA)\n"
        "  FLEX        (empty)\n"
        "  SUPER_FLEX  Sam Signal (QB, BUF)\n"
        "  Bench\n"
        "              Tad Ender (TE, DET)\n"
        "              Flex Option (WR, GB) [Questionable]\n"
        "              Unknown player 999\n"
        "  Reserve\n"
        "              Hurt Runner (RB, SEA) [IR]\n"
        "\n"
        "Commissioner Only (2026)\n"
        "  You have no team in this league.\n"
    )


def test_lineup_for_one_league(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    code = main(["lineup", "--league", "synthetic"], settings=settings, client=sleeper.client())

    out = capsys.readouterr().out
    assert code == 0
    assert "Synthetic League (2026): Synthetic Squad" in out
    assert "Commissioner Only" not in out


def test_lineup_without_ties_or_bench(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    roster = sleeper.routes[f"/league/{LEAGUE_ID}/rosters"][0]
    roster["settings"]["ties"] = 0
    roster["players"] = [player for player in roster["starters"] if player != "0"]
    roster["reserve"] = None

    assert main(["lineup", "--league", LEAGUE_ID], settings=settings, client=sleeper.client()) == 0

    lines = capsys.readouterr().out.splitlines()
    assert lines[2] == "Synthetic League (2026): Synthetic Squad, 8-5"
    assert lines[-1] == "  Bench"


def test_a_league_that_matches_nothing_is_an_error(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    code = main(["lineup", "--league", "keeper"], settings=settings, client=sleeper.client())

    assert code == 1
    assert capsys.readouterr().err == "error: No league matches 'keeper'\n"


def test_the_username_option_overrides_the_setting(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    sleeper.routes["/user/nobody"] = None

    code = main(["leagues", "--username", "nobody"], settings=settings, client=sleeper.client())

    assert code == 1
    assert capsys.readouterr().err == "error: Sleeper has no user named 'nobody'\n"


def test_a_username_is_required(
    sleeper: FakeSleeper, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    settings = Settings(sleeper_username=None, cache_dir=tmp_path)

    assert main(["leagues"], settings=settings, client=sleeper.client()) == 2

    assert "SLEEPER_USERNAME" in capsys.readouterr().err
    assert sleeper.requests == []


def test_a_season_without_leagues(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    sleeper.routes[f"/user/{USER_ID}/leagues/nfl/2019"] = []

    assert main(["lineup", "--season", "2019"], settings=settings, client=sleeper.client()) == 0

    assert capsys.readouterr().out == "Test Manager has no NFL leagues in 2019.\n"


def test_main_builds_and_closes_its_own_client(
    sleeper: FakeSleeper,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    built: list[dict[str, Any]] = []
    client = sleeper.client()

    def build(**kwargs: Any) -> Any:
        built.append(kwargs)
        return client

    monkeypatch.setattr(cli, "SleeperClient", build)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("SLEEPER_USERNAME", "test_manager")
    monkeypatch.setenv("SPORTSTOOLS_CACHE_DIR", str(tmp_path / "cache"))

    assert main(["leagues", "--refresh"]) == 0

    assert "Synthetic League" in capsys.readouterr().out
    assert built[0]["refresh"] is True
    with pytest.raises(RuntimeError, match="closed"):
        client.league(LEAGUE_ID)


@pytest.mark.parametrize(
    ("player", "expected"),
    [
        (None, "(empty)"),
        (LineupPlayer("1", "Quinn Backer", "QB", "KC"), "Quinn Backer (QB, KC)"),
        (LineupPlayer("1", "Free Agent", "WR", None), "Free Agent (WR)"),
        (LineupPlayer("1", "Unknown player 1"), "Unknown player 1"),
        (LineupPlayer("1", "Hurt Runner", "RB", "SEA", "Out"), "Hurt Runner (RB, SEA) [Out]"),
    ],
)
def test_format_player(player: LineupPlayer | None, expected: str) -> None:
    assert cli.format_player(player) == expected


PROJECTION_FOOTER = (
    "\n"
    "Points are the expected score under each league's own rules, if the player plays.\n"
    "+/- is how far projections of that size have typically missed (one standard deviation).\n"
    "Both are estimates. `sportstools backtest` checks them against past seasons, counting "
    "only players who went on to play, with each game's betting line as it stood near kickoff.\n"
    "A player listed questionable for the next game has his projection cut by 11%, which is "
    "how far below their projections such players have scored when they played.\n"
    "Player and team statistics, schedules, rosters and injury reports: nflverse (CC BY 4.0). "
    "Player ids: DynastyProcess.\n"
)


def projection_lines(out: str) -> list[str]:
    """The player rows of the first league: everything between the header and the blank line."""
    lines = out.splitlines()
    return lines[2 : lines.index("")]


def test_projections_show_every_player_under_the_league_s_scoring(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    code = main(
        ["projections"], settings=settings, client=sleeper.client(), dataset=standard_dataset()
    )

    assert code == 0
    assert capsys.readouterr().out == (
        "Synthetic League (2026), week 15: Synthetic Squad\n"
        "  Now         Player                                      Opp   Points   +/-  Games\n"
        "  QB          Quinn Backer (QB, KC)                       DAL     18.2   0.7     14\n"
        "  WR          Wade Receiver (WR, MIA)                     BUF     17.4   0.7     14\n"
        "  SUPER_FLEX  Sam Signal (QB, BUF)                        @MIA    15.0   0.7     14\n"
        "  BN          Tad Ender (TE, DET)                         GB      10.0   0.7     14\n"
        "  BN          Flex Option (WR, GB) [Questionable]         @DET     9.7   0.7     14\n"
        "  RB          Rush Carrier (RB, DAL)                      @KC      4.7   0.7     14\n"
        "  BN          Unknown player 999                          no projection\n"
        "  IR          Hurt Runner (RB, SEA) [IR]                  bye\n"
        "\n"
        "Commissioner Only (2026)\n"
        "  You have no team in this league.\n"
        f"{PROJECTION_FOOTER}"
    )


@pytest.mark.parametrize(("week", "points"), [(15, "9.8"), (17, "11.0")])
def test_an_earlier_game_with_no_score_changes_no_projection(
    week: int,
    points: str,
    sleeper: FakeSleeper,
    settings: Settings,
    capsys: pytest.CaptureFixture[str],
) -> None:
    def shown(dataset: Dataset) -> str:
        argv = ["projections", "--week", str(week)]
        assert main(argv, settings=settings, client=sleeper.client(), dataset=dataset) == 0
        return capsys.readouterr().out

    complete = shown(waiver_dataset())

    assert shown(unscored(waiver_dataset(), 14)) == complete
    # Flex Option is listed questionable, which cuts his points in week 15 alone.
    (flex,) = [row.split() for row in projection_lines(complete) if "Flex Option" in row]
    assert flex[-3] == points


def test_projections_for_another_week_and_one_league(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    # Sleeper says it is week 13, so week 14 is a later week.
    set_week(sleeper, 13)

    code = main(
        ["projections", "--week", "14", "--league", "synthetic"],
        settings=settings,
        client=sleeper.client(),
        dataset=standard_dataset(),
    )

    out = capsys.readouterr().out
    assert code == 0
    assert out.startswith("Synthetic League (2026), week 14: Synthetic Squad\n")
    assert "Commissioner Only" not in out
    # Week 14 is projected from the thirteen weeks before it, and SEA plays that week.
    rows = projection_lines(out)
    assert rows[0].split()[-1] == "13"
    assert not any(row.endswith("bye") for row in rows)


def test_projections_list_players_who_score_nothing_before_those_without_a_projection(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    sleeper.routes[f"/user/{USER_ID}/leagues/nfl/2026"] = [
        league_json(scoring_settings={"pass_yd": 0.04})
    ]
    roster = sleeper.routes[f"/league/{LEAGUE_ID}/rosters"][0]
    roster["starters"] = ["999", "102", "103", "0", "105"]
    roster["taxi"] = ["106"]

    code = main(
        ["projections"], settings=settings, client=sleeper.client(), dataset=standard_dataset()
    )

    assert code == 0
    rows = projection_lines(capsys.readouterr().out)
    names = [row[2 + cli.SLOT_WIDTH :][: cli.NAME_WIDTH].split(" (")[0].strip() for row in rows]
    assert list(zip((row.split()[0] for row in rows), names, strict=True)) == [
        ("BN", "Quinn Backer"),
        ("SUPER_FLEX", "Sam Signal"),
        ("RB", "Rush Carrier"),
        ("WR", "Wade Receiver"),
        ("BN", "Flex Option"),
        ("TAXI", "Tad Ender"),
        ("QB", "Unknown player 999"),
        ("IR", "Hurt Runner"),
    ]
    assert rows[2].split()[-3] == "0.0"


def test_projections_for_a_team_without_players(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    roster = sleeper.routes[f"/league/{LEAGUE_ID}/rosters"][0]
    roster.update(starters=None, players=None, reserve=None)

    code = main(
        ["projections", "--league", LEAGUE_ID],
        settings=settings,
        client=sleeper.client(),
        dataset=standard_dataset(),
    )

    assert code == 0
    assert capsys.readouterr().out == (
        "Synthetic League (2026), week 15: Synthetic Squad\n"
        "  This team has no players.\n"
        f"{PROJECTION_FOOTER}"
    )


def test_projections_need_a_week_with_games(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    code = main(
        ["projections", "--week", "16"],
        settings=settings,
        client=sleeper.client(),
        dataset=standard_dataset(),
    )

    captured = capsys.readouterr()
    assert code == 1
    assert captured.out == ""
    assert captured.err == (
        "error: the schedule has no regular-season games in week 16 of 2026. "
        "Pass --week to choose another.\n"
    )


def test_projections_load_this_season_and_the_last_from_nflverse(
    sleeper: FakeSleeper,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    loaded: list[tuple[list[int], Path, object]] = []

    def load(seasons: list[int], cache_dir: Path, cache: object) -> Dataset:
        loaded.append((seasons, cache_dir, cache))
        return standard_dataset()

    monkeypatch.setattr(cli, "load_dataset", load)

    assert main(["projections"], settings=settings, client=sleeper.client()) == 0

    assert "Quinn Backer (QB, KC)" in capsys.readouterr().out
    ((seasons, cache_dir, cache),) = loaded
    assert seasons == [2025, 2026]
    # The downloads go to the user's cache directory, never into the repository.
    assert cache_dir == settings.cache_dir / "nflverse"
    assert isinstance(cache, FileCache)


def test_projections_for_an_earlier_season_load_nothing(
    sleeper: FakeSleeper,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    sleeper.routes[f"/user/{USER_ID}/leagues/nfl/2025"] = [league_json(season="2025")]
    loaded: list[list[int]] = []

    def load(seasons: list[int], cache_dir: Path, cache: object) -> Dataset:
        loaded.append(seasons)
        return standard_dataset()

    monkeypatch.setattr(cli, "load_dataset", load)

    code = main(["projections", "--season", "2025"], settings=settings, client=sleeper.client())

    # The 2025 season is over, so there is nothing to project and nothing to load for it.
    assert code == 1
    assert loaded == []
    assert capsys.readouterr().err.startswith("error: the 2025 season is over. ")


def test_projections_report_a_failed_download(
    sleeper: FakeSleeper,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    def load(seasons: list[int], cache_dir: Path, cache: object) -> Dataset:
        raise NflverseError("Could not load the nflverse data: offline")

    monkeypatch.setattr(cli, "load_dataset", load)

    assert main(["projections"], settings=settings, client=sleeper.client()) == 1

    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == "error: Could not load the nflverse data: offline\n"


START_SIT_FOOTER = (
    "\n"
    "Confidence is the probability that the starter outscores the best alternative: the "
    "player who would come into the lineup in his place.\n"
    "A call within 5 percentage points of 50% is a coin flip.\n"
    "These figures are estimates. `sportstools backtest` checks them against past seasons, "
    "on made-up leagues and not your own rosters, counting only players who went on to play, "
    "with each game's betting line as it stood near kickoff.\n"
    "A player listed questionable for the next game has his projection cut by 11%, which is "
    "how far below their projections such players have scored when they played.\n"
    "Projections assume the player plays, and do not know about snap counts or the "
    "opposing defence.\n"
    "Player and team statistics, schedules, rosters and injury reports: nflverse (CC BY 4.0). "
    "Player ids: DynastyProcess.\n"
)

# Every synthetic game in week 15 kicks off at 18:00 UTC on 20 December 2026.
FRIDAY = datetime(2026, 12, 18, 12, tzinfo=UTC)
SUNDAY_NIGHT = datetime(2026, 12, 20, 23, tzinfo=UTC)
# The player list in these tests was fetched two hours before Friday noon.
FETCHED = FRIDAY - timedelta(hours=2)
CURRENT_STATUSES = (
    "Injury statuses are current: Sleeper's player list was fetched Fri Dec 18, 5:00 AM "
    "EST, 2 h 0 min ago. Sleeper asks for it at most once a day.\n"
    "\n"
)


@pytest.fixture
def friday(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cli, "current_time", lambda: FRIDAY)


@pytest.mark.usefixtures("friday")
def test_start_sit_recommends_a_lineup_for_every_league(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    client = sleeper.client(clock=clock_at(FETCHED))
    code = main(["start-sit"], settings=settings, client=client, dataset=standard_dataset())

    assert code == 0
    assert capsys.readouterr().out == (
        f"{CURRENT_STATUSES}"
        "Synthetic League (2026), week 15: Synthetic Squad\n"
        "  Projected points: 55.3 now, 65.3 with these changes (+10.0).\n"
        "  Changes from your current lineup\n"
        "    Start Tad Ender (TE, DET) at FLEX, which is empty now (+10.0)\n"
        "  Recommended lineup\n"
        "    Slot        Start                                       Opp   Points   +/-"
        "  Confidence\n"
        "    QB          Quinn Backer (QB, KC)                       DAL     18.2   0.7  >99%\n"
        "                  - Projected for 18.2 points, 8.5 more than Flex Option, who would "
        "come into the lineup in his place.\n"
        "    RB          Rush Carrier (RB, DAL)                      @KC      4.7   0.7\n"
        "                  - Nobody available on the bench can take his place.\n"
        "    WR          Wade Receiver (WR, MIA)                     BUF     17.4   0.7  >99%\n"
        "                  - Projected for 17.4 points, 7.7 more than Flex Option, who would "
        "come into the lineup in his place.\n"
        "    FLEX        Tad Ender (TE, DET)                         GB      10.0   0.7"
        "  63%  NEW\n"
        "                  - Fills a slot that is empty now.\n"
        "                  - Projected for 10.0 points, 0.3 more than Flex Option, who would "
        "come into the lineup in his place.\n"
        "    SUPER_FLEX  Sam Signal (QB, BUF)                        @MIA    15.0   0.7  >99%\n"
        "                  - Projected for 15.0 points, 5.3 more than Flex Option, who would "
        "come into the lineup in his place.\n"
        "  Bench\n"
        "    BN          Flex Option (WR, GB) [Questionable]         @DET     9.7   0.7"
        "  37% to outscore Tad Ender\n"
        "                  - Projected for 9.7 points, 0.3 fewer than Tad Ender at FLEX.\n"
        "                  - About 1 in 3 players listed questionable sit, and those who play "
        "score about 11% below their projection, so Flex Option's is cut by 1.2 points.\n"
        "    BN          Unknown player 999\n"
        "                  - He has no projection.\n"
        "\n"
        "Commissioner Only (2026), week 15\n"
        "  You have no team in this league.\n"
        f"{START_SIT_FOOTER}"
    )


MODEL_NOTE = (
    "Projections are from the usage model. They assume the player plays, and hand part of "
    "the chances of a teammate his injury status rules out to the players left.\n"
)


@pytest.mark.usefixtures("friday")
def test_the_weekly_commands_use_the_source_asked_for(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    def run(*argv: str, using: Settings = settings) -> str:
        client = sleeper.client(clock=clock_at(FETCHED))
        code = main(list(argv), settings=using, client=client, dataset=standard_dataset())
        assert code == 0
        return capsys.readouterr().out

    baseline = run("start-sit")
    model = run("start-sit", "--source", "model")

    # The usage model projects other points, and the notes say whose projections they are.
    # The first two lines say how old the data is.
    assert model.splitlines()[3] != baseline.splitlines()[3]
    assert MODEL_NOTE in model
    assert "do not know about snap counts" not in model
    assert MODEL_NOTE not in baseline
    # The setting chooses the source, and the option outranks it.
    chosen = replace(settings, projection_source="model")
    assert run("start-sit", using=chosen) == model
    assert run("start-sit", "--source", "baseline", using=chosen) == baseline
    assert run("projections", using=chosen) != run("projections")
    # With no setting at all, the usage model is used.
    unset = Settings(sleeper_username="test_manager", cache_dir=settings.cache_dir)
    assert run("start-sit", using=unset) == model


@pytest.mark.usefixtures("friday")
def test_the_weekly_page_carries_the_note_for_the_source(
    sleeper: FakeSleeper, settings: Settings, tmp_path: Path
) -> None:
    target = tmp_path / "week15.html"
    argv = ["waivers", "--source", "model", "--html", str(target)]

    assert main(argv, settings=settings, client=sleeper.client(), dataset=standard_dataset()) == 0

    page = target.read_text(encoding="utf-8")
    assert "<p>Projections are from the usage model." in page
    assert "do not know about snap counts" not in page
    # The waiver notes under the calls follow the source too.
    assert "that opens in full" in page
    assert "slow to notice a change in a player" not in page


@pytest.mark.usefixtures("friday")
def test_the_waiver_notes_follow_the_source(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    def run(*argv: str) -> str:
        client = sleeper.client(clock=clock_at(FETCHED))
        assert main(list(argv), settings=settings, client=client, dataset=standard_dataset()) == 0
        return capsys.readouterr().out

    baseline = run("waivers", "--source", "baseline")
    model = run("waivers", "--source", "model")

    assert waiver_report.ROLE_NOTE in baseline
    assert waiver_report.MODEL_ROLE_NOTE not in baseline
    assert waiver_report.MODEL_ROLE_NOTE in model
    assert waiver_report.ROLE_NOTE not in model


@pytest.mark.parametrize("command", ["leagues", "start-sit", "backtest", "serve"])
def test_a_projection_source_that_does_not_exist_is_an_error(
    command: str, sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    settings = replace(settings, projection_source="magic")

    code = main([command], settings=settings, client=sleeper.client(), dataset=standard_dataset())

    assert code == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == (
        "error: 'magic' is not a projection source. "
        "Set SPORTSTOOLS_PROJECTIONS to baseline or model.\n"
    )
    assert sleeper.requests == []


def test_a_source_that_is_not_one_of_the_choices_is_refused(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(SystemExit) as raised:
        main(["start-sit", "--source", "magic"])

    assert raised.value.code == 2
    assert "invalid choice: 'magic'" in capsys.readouterr().err


@pytest.mark.usefixtures("friday")
@pytest.mark.parametrize("scored", [True, False])
@pytest.mark.parametrize(("week", "out"), [(15, True), (16, False)])
def test_start_sit_counts_a_player_listed_out_again_in_a_later_week(  # noqa: PLR0913, PLR0917 - the fixtures and the cases' parts
    week: int,
    out: bool,
    scored: bool,
    sleeper: FakeSleeper,
    settings: Settings,
    capsys: pytest.CaptureFixture[str],
) -> None:
    sleeper.routes["/players/nfl"]["101"]["injury_status"] = "Out"
    matchups = f"/league/{LEAGUE_ID}/matchups"
    sleeper.routes[f"{matchups}/16"] = sleeper.routes[f"{matchups}/15"]
    # It is week 15 whether or not every game of week 14 has its score.
    dataset = waiver_dataset() if scored else unscored(waiver_dataset(), 14)

    for command in ("start-sit", "alerts"):
        argv = [command, "--league", LEAGUE_ID, "--week", str(week)]
        assert main(argv, settings=settings, client=sleeper.client(), dataset=dataset) == 0

    found = capsys.readouterr().out
    check = ": check that he is active before kickoff."
    assert ("in place of Quinn Backer (QB, KC) [Out]" in found) is out
    assert (f"- Listed Out{check}" in found) is not out
    assert ("Quinn Backer is listed Out. His game" in found) is out
    assert (f"Quinn Backer is listed Out{check}" in found) is not out


@pytest.mark.usefixtures("friday")
def test_start_sit_leaves_reserve_and_taxi_players_out(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    roster = sleeper.routes[f"/league/{LEAGUE_ID}/rosters"][0]
    roster["taxi"] = ["106"]

    code = main(
        ["start-sit", "--league", "synthetic"],
        settings=settings,
        client=sleeper.client(),
        dataset=standard_dataset(),
    )

    out = capsys.readouterr().out
    assert code == 0
    # Starting a player from the reserve or taxi list takes a roster move first.
    assert "Hurt Runner" not in out
    assert "Tad Ender" not in out
    assert "Commissioner Only" not in out


def test_start_sit_changes_nothing_once_the_games_have_started(
    sleeper: FakeSleeper,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(cli, "current_time", lambda: SUNDAY_NIGHT)

    code = main(
        ["start-sit", "--league", LEAGUE_ID],
        settings=settings,
        client=sleeper.client(clock=clock_at(SUNDAY_NIGHT)),
        dataset=standard_dataset(),
    )

    # The first two lines say how old the data is.
    lines = capsys.readouterr().out.splitlines()[2:]
    assert code == 0
    assert lines[1] == "  Projected points: 55.3. No changes to make."
    assert lines[4].endswith("  locked")
    assert lines[10:12] == [
        "    FLEX        (nobody available)",
        "                  - Nobody available can fill this slot.",
    ]
    assert "                  - He is locked, because his game has started." in lines


@pytest.mark.usefixtures("friday")
def test_start_sit_once_every_game_of_the_week_has_kicked_off(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    # Sleeper still says week 14 after its games, until it moves on to the next.
    set_week(sleeper, 14)

    code = main(
        ["start-sit", "--league", "synthetic"],
        settings=settings,
        client=sleeper.client(clock=clock_at(FETCHED)),
        dataset=standard_dataset(),
    )

    out = capsys.readouterr().out
    assert code == 0
    assert out.startswith(f"{CURRENT_STATUSES}Synthetic League (2026), week 14: Synthetic Squad\n")
    # Week 14 was played the Sunday before, so every slot is locked.
    assert "No changes to make." in out


@pytest.mark.parametrize(
    "command", ["projections", "start-sit", "waivers", "alerts", "matchups", "exposure"]
)
def test_a_week_that_is_over_is_refused(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str], command: str
) -> None:
    """Each lineup is read as it is set now, so a week before this one is not looked at."""
    code = main(
        [command, "--week", "14"],
        settings=settings,
        client=sleeper.client(),
        dataset=standard_dataset(),
    )

    captured = capsys.readouterr()
    assert code == 1
    assert captured.out == ""
    assert captured.err == (
        "error: week 14 of 2026 is over. Each lineup is read as it is set now, so only week "
        "15 and later can be looked at. `sportstools review --week 14` grades the lineup you "
        "set in week 14.\n"
    )


@pytest.mark.usefixtures("friday")
def test_start_sit_for_a_team_without_players(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    roster = sleeper.routes[f"/league/{LEAGUE_ID}/rosters"][0]
    roster.update(starters=None, players=None, reserve=None)

    code = main(
        ["start-sit", "--league", LEAGUE_ID],
        settings=settings,
        client=sleeper.client(clock=clock_at(FETCHED)),
        dataset=standard_dataset(),
    )

    assert code == 0
    assert capsys.readouterr().out == (
        f"{CURRENT_STATUSES}"
        "Synthetic League (2026), week 15: Synthetic Squad\n"
        "  This team has no players.\n"
        f"{START_SIT_FOOTER}"
    )


@pytest.mark.usefixtures("friday")
def test_start_sit_for_a_team_with_no_game_in_the_playoffs(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    # Week 15 is the league's first playoff week. Sleeper pairs the rival and not you.
    sleeper.routes[f"/league/{LEAGUE_ID}/matchups/15"][0]["matchup_id"] = None

    code = main(
        ["start-sit", "--league", LEAGUE_ID],
        settings=settings,
        client=sleeper.client(clock=clock_at(FETCHED)),
        dataset=standard_dataset(),
    )

    assert code == 0
    # The alerts' words, with no calls under them.
    assert capsys.readouterr().out == (
        f"{CURRENT_STATUSES}"
        "Synthetic League (2026), week 15: Synthetic Squad\n"
        "  Sleeper lists no game for this team this week, which is in the league's playoffs, "
        "so its lineup decides nothing.\n"
        f"{START_SIT_FOOTER}"
    )


@pytest.mark.usefixtures("friday")
def test_start_sit_for_a_team_of_only_reserve_players_without_a_playoff_game(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    # Nobody to start, as the alerts count players, so start/sit says that before the game.
    roster = sleeper.routes[f"/league/{LEAGUE_ID}/rosters"][0]
    roster.update(starters=None, players=["107"], reserve=["107"])
    sleeper.routes[f"/league/{LEAGUE_ID}/matchups/15"][0]["matchup_id"] = None

    code = main(
        ["start-sit", "--league", LEAGUE_ID],
        settings=settings,
        client=sleeper.client(clock=clock_at(FETCHED)),
        dataset=standard_dataset(),
    )

    assert code == 0
    assert capsys.readouterr().out == (
        f"{CURRENT_STATUSES}"
        "Synthetic League (2026), week 15: Synthetic Squad\n"
        "  This team has no players.\n"
        f"{START_SIT_FOOTER}"
    )
    assert not any("/matchups/" in request for request in sleeper.requests)


@pytest.mark.usefixtures("friday")
def test_start_sit_once_the_league_s_season_is_over(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    # Four teams play two playoff rounds from week 13, so the final was in week 14.
    over = league_json(settings={"playoff_week_start": 13, "playoff_teams": 4})
    sleeper.routes[f"/user/{USER_ID}/leagues/nfl/2026"][0] = over

    code = main(
        ["start-sit", "--league", LEAGUE_ID],
        settings=settings,
        client=sleeper.client(clock=clock_at(FETCHED)),
        dataset=standard_dataset(),
    )

    assert code == 0
    assert capsys.readouterr().out == (
        f"{CURRENT_STATUSES}"
        "Synthetic League (2026), week 15: Synthetic Squad\n"
        "  This league's season is over: its playoffs ended in week 14.\n"
        f"{START_SIT_FOOTER}"
    )


@pytest.mark.usefixtures("friday")
def test_start_sit_reads_no_games_before_the_playoffs(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    later = league_json(settings={"playoff_week_start": 16})
    sleeper.routes[f"/user/{USER_ID}/leagues/nfl/2026"][0] = later

    code = main(
        ["start-sit", "--league", LEAGUE_ID],
        settings=settings,
        client=sleeper.client(clock=clock_at(FETCHED)),
        dataset=standard_dataset(),
    )

    assert code == 0
    assert "Recommended lineup" in capsys.readouterr().out
    assert not any("/matchups/" in request for request in sleeper.requests)


def test_start_sit_needs_a_week_with_games(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    code = main(
        ["start-sit", "--week", "16"],
        settings=settings,
        client=sleeper.client(),
        dataset=standard_dataset(),
    )

    captured = capsys.readouterr()
    assert code == 1
    assert captured.out == ""
    assert "no regular-season games in week 16 of 2026" in captured.err


@pytest.mark.usefixtures("friday")
def test_start_sit_writes_the_html_report(
    sleeper: FakeSleeper, settings: Settings, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    target = tmp_path / "reports" / "week15.html"

    code = main(
        ["start-sit", "--html", str(target)],
        settings=settings,
        client=sleeper.client(),
        dataset=standard_dataset(),
    )

    assert code == 0
    assert capsys.readouterr().out.endswith(f"{START_SIT_FOOTER}\nWrote the report to {target}\n")
    page = target.read_text(encoding="utf-8")
    assert "<title>Start/sit and waiver report: week 15 of 2026</title>" in page
    assert "Generated 2026-12-18 07:00 EST." in page
    assert "<h2>Synthetic League</h2>" in page
    assert "<h2>Commissioner Only</h2>" in page
    assert "Start Tad Ender (TE, DET) at FLEX, which is empty now (+10.0)" in page
    # The waiver targets go under the team's lineup. Nobody in this league is free.
    assert "<h3>Waiver targets for week 15</h3>" in page
    assert "<p>No move this week: nobody available clearly beats your bench.</p>" in page
    assert page.count("<h3>Waiver targets") == 1
    assert "<p>Trending adds: Sleeper.</p>" in page
    # The page says what the backtest checks for both halves: the calls and the targets.
    assert "on made-up leagues and not your own rosters" in page
    assert "but not the waiver percentages or the bids.</p>" in page
    # It names the backtest as code, in its header and in both notes, without backticks.
    assert page.count("<code>sportstools backtest</code>") == 3
    assert "`" not in page


def test_start_sit_does_not_write_a_report_unless_asked(
    sleeper: FakeSleeper,
    settings: Settings,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.chdir(tmp_path)

    code = main(
        ["start-sit"], settings=settings, client=sleeper.client(), dataset=standard_dataset()
    )

    assert code == 0
    assert "Wrote the report" not in capsys.readouterr().out
    assert list(tmp_path.iterdir()) == []


WAIVER_FOOTER = (
    "\n"
    "A target's points are the expected points the move adds to your best lineup over the "
    "weeks shown, counting what your bench saves when a starter misses a game. The moves "
    "fit on your roster together: each is counted with the moves above it made first, so no "
    "two drop the same player or fill the same open roster spot, and a move that no longer "
    "adds points once they are made is left out.\n"
    "The percentage is the probability that the move adds points. A move within 5 percentage "
    "points of 50% is left out, except a stash in a dynasty league, so no move is a normal "
    "result.\n"
    "These figures are estimates. `sportstools backtest` checks the projections behind them "
    "against past seasons, but not the waiver percentages or the bids.\n"
    "In each week after this one, a quarterback, running back, receiver, tight end or "
    "individual defender in your lineup misses his game about 1 time in 18 a week ahead and "
    "about 1 in 4 three months ahead, and a kicker about 1 in 70 and 1 in 8, whatever the "
    "reason, as measured on past seasons. A move's points count what your bench saves when "
    "that happens, so a drop who would fill in costs points and a pickup who would sit can add "
    "them. Players missing the same week are counted together, however many there are, or two "
    "at a time in a league whose flex slots overlap. A team defense always plays, so it never "
    "counts as cover.\n"
    "A bid is a rule of thumb from the size of the gain this season: at most half of the "
    "budget you have left, or all of it in the league's last week, since the budget is taken "
    "to start again each season, which Sleeper leaves to the commissioner. Each move's bid is "
    "from your whole budget, so together they can come to more than you have, since not "
    "every claim wins. Sleeper's help pages say it settles the claimed players from the "
    "highest bid down, and that a claim is invalid when you do not have enough budget for "
    "it. So a move lower in this list that bids more than one above it is settled first. A "
    "bid is at most a dollar over the most any other team with players and a manager has "
    "left, from Sleeper's own figure for what each team has used. It knows nothing about the "
    "seasons after this one. Each bid's line says how it compares with this season's claims "
    "in your league that another team also bid on, at the player's position once it has 5 "
    "of them, or else at any position, but the bid does not change with them. A bid equal to "
    "a winning bid does not count as beating it, since Sleeper's transactions do not say how "
    "a tie was settled.\n"
    "In a league without a waiver budget, each move says where you stand in Sleeper's "
    "waiver order and how many of this season's claims at the player's position, or at any "
    "position, had another team claiming the same player. Sleeper's help pages say that "
    "with rolling waivers a claim can lower your rank for later claims. Its API does not "
    "say which kind of order a league uses.\n"
    "The projections are slow to notice a change in a player's role, which is often why a "
    "player is being added. Check the news on the most-added players.\n"
    "Trending adds: Sleeper.\n"
    "Player and team statistics, schedules, rosters and injury reports: nflverse (CC BY 4.0). "
    "Player ids: DynastyProcess.\n"
)

MOST_ADDED = (
    "  Most added on Sleeper and free in this league\n"
    "    Sore Catcher (WR, BUF) [Out]: 900 adds in the last 24 hours. He is listed Out.\n"
    "    New Signing (RB, KC): 700 adds in the last 24 hours. He has no projection.\n"
)


@pytest.mark.usefixtures("friday")
def test_waivers_rank_moves_that_can_all_be_made_together(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = waiver_sleeper()

    code = main(["waivers"], settings=settings, client=fake.client(), dataset=waiver_dataset())

    assert code == 0
    # Each move is counted with the ones above it made: the second drops Flex Option, whom
    # Wire Wonder took out of the lineup, not Tad Ender, whom the first drops. Each bid is
    # from the whole budget left, as if no bid above it were placed.
    assert capsys.readouterr().out == (
        "Synthetic League (2026), week 15: Synthetic Squad\n"
        "  Waiver targets for weeks 15 to 17\n"
        "    1. Add Wire Wonder (WR, DET), drop Tad Ender (TE, DET): +16.0 points, >99% to "
        "add points\n"
        "         - Suggested bid: $26 of the $63 you have left.\n"
        "         - Week 15: starts at FLEX for a projected 18.5 points, and Flex Option "
        "leaves your lineup (+8.7).\n"
        "         - Week 17: starts at FLEX for a projected 18.5 points, and Flex Option "
        "leaves your lineup (+7.5).\n"
        "         - Dropping Tad Ender costs your lineup nothing in these weeks.\n"
        "         - Cover for injuries (-0.3): with this move your bench saves 0.3 points "
        "less over these weeks when a starter misses a game after this week, at the chance "
        "that one does: 6% in week 16, rising to 9% by week 17. The total counts it.\n"
        "    2. Add Spare Back (RB, GB), drop Flex Option (WR, GB) [Questionable]: +5.4 "
        "points, 87% to add points\n"
        "         - Suggested bid: $8 of the $63 you have left.\n"
        "         - Counted with move 1 made first.\n"
        "         - Week 15: starts at RB for a projected 8.5 points, and Rush Carrier leaves "
        "your lineup (+3.5).\n"
        "         - Week 17: starts at RB for a projected 8.5 points, and Rush Carrier leaves "
        "your lineup (+3.5).\n"
        "         - Dropping Flex Option costs your lineup nothing in these weeks.\n"
        "         - Cover for injuries (-1.6): with this move your bench saves 1.6 points "
        "less over these weeks when a starter misses a game after this week, at the chance "
        "that one does: 6% in week 16, rising to 9% by week 17. The total counts it.\n"
        "         - Trending on Sleeper: added 2,600 times in the last 24 hours.\n"
        "    3. Add Deep Reserve (TE, MIA), drop Last Man (WR, DAL): +0.4 points, 58% to add "
        "points\n"
        "         - Suggested bid: $1 of the $63 you have left.\n"
        "         - Counted with moves 1 and 2 made first.\n"
        "         - Week 16: starts at FLEX for a projected 3.9 points, in place of Last Man "
        "(+0.4).\n"
        "         - Dropping Last Man costs your lineup nothing in these weeks.\n"
        "         - Trending on Sleeper: added 300 times in the last 24 hours.\n"
        f"{MOST_ADDED}"
        "\n"
        "Commissioner Only (2026), week 15\n"
        "  You have no team in this league.\n"
        f"{WAIVER_FOOTER}"
    )
    # The trending adds are asked for once, over the last day.
    trending = [request for request in fake.requests if "trending" in request]
    assert trending == ["/players/nfl/trending/add?lookback_hours=24&limit=50"]


@pytest.mark.usefixtures("friday")
def test_waivers_say_when_there_is_no_move(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    # Nobody the league can start is free in the standard league.
    code = main(
        ["waivers", "--league", "synthetic"],
        settings=settings,
        client=sleeper.client(),
        dataset=standard_dataset(),
    )

    assert code == 0
    assert capsys.readouterr().out == (
        "Synthetic League (2026), week 15: Synthetic Squad\n"
        "  No move this week: nobody available clearly beats your bench.\n"
        f"{WAIVER_FOOTER}"
    )


@pytest.mark.usefixtures("friday")
def test_waivers_need_no_drop_when_the_roster_has_room(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = waiver_sleeper()
    roster = fake.routes[f"/league/{LEAGUE_ID}/rosters"][0]
    roster["players"].remove("109")

    code = main(
        ["waivers", "--league", LEAGUE_ID],
        settings=settings,
        client=fake.client(),
        dataset=waiver_dataset(),
    )

    lines = capsys.readouterr().out.splitlines()
    assert code == 0
    assert lines[2] == "    1. Add Wire Wonder (WR, DET): +16.5 points, >99% to add points"
    open_spot = "         - You have an open roster spot, so nobody has to be dropped."
    # The first move takes the one open spot, so the moves after it need a drop.
    assert lines.count(open_spot) == 1
    assert (
        "    2. Add Spare Back (RB, GB), drop Tad Ender (TE, DET): +6.9 points, 98% to add points"
    ) in lines
    # Without Last Man, nobody on the team can fill the flex slot in week 16, so Deep Reserve
    # adds more there than he does with Last Man on the team, less Flex Option's worth as
    # cover for the receivers.
    assert (
        "    3. Add Deep Reserve (TE, MIA), drop Flex Option (WR, GB) [Questionable]: +1.9 "
        "points, 67% to add points"
    ) in lines
    assert (
        "         - Week 16: starts at FLEX for a projected 3.9 points, in a slot that would be "
        "empty (+3.9)."
    ) in lines


@pytest.mark.usefixtures("friday")
def test_waivers_use_an_open_reserve_spot_before_a_drop(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = waiver_sleeper()
    # Hurt Runner, on injured reserve, sits on the bench in place of Last Man.
    roster = fake.routes[f"/league/{LEAGUE_ID}/rosters"][0]
    roster["players"].remove("109")
    roster["reserve"] = []
    league = fake.routes[f"/user/{USER_ID}/leagues/nfl/2026"][0]

    def shown(reserve_slots: int) -> list[str]:
        league["settings"] = {**league["settings"], "reserve_slots": reserve_slots}
        argv = ["waivers", "--league", LEAGUE_ID]
        code = main(argv, settings=settings, client=fake.client(), dataset=waiver_dataset())
        assert code == 0
        return capsys.readouterr().out.splitlines()

    without, lines = shown(0), shown(1)

    assert "    1. Add Wire Wonder (WR, DET), drop Tad Ender (TE, DET): " in without[2]
    assert lines[2] == (
        "    1. Add Wire Wonder (WR, DET), move Hurt Runner (RB, SEA) [IR] to reserve first: "
        "+16.5 points, >99% to add points"
    )
    listed = lines.index(
        "         - Hurt Runner is listed IR, so he can go to an open reserve spot, and nobody "
        "has to be dropped."
    )
    assert lines[listed + 1] == (
        "         - Once he is fit he has to come off reserve, and somebody else has to go then, "
        "which is not counted."
    )
    # The one reserve spot is used, so the moves after it need a drop.
    borrowing = [line for line in lines if "to reserve first" in line]
    assert borrowing == [lines[2]]
    assert (
        "    2. Add Spare Back (RB, GB), drop Tad Ender (TE, DET): +6.9 points, 98% to add points"
    ) in lines


def test_waivers_move_no_starter_whose_game_has_kicked_off(
    settings: Settings, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """He is locked in his slot, and Sleeper does not say whether he can go to reserve then."""
    fake = waiver_sleeper()
    fake.routes["/players/nfl"]["102"]["injury_status"] = "IR"
    league = fake.routes[f"/user/{USER_ID}/leagues/nfl/2026"][0]
    # Hurt Runner has one of the two reserve spots.
    league["settings"] = {**league["settings"], "reserve_slots": 2}

    def shown(now: datetime) -> str:
        monkeypatch.setattr(cli, "current_time", lambda: now)
        argv = ["waivers", "--league", LEAGUE_ID]
        client = fake.client(clock=clock_at(now))
        code = main(argv, settings=settings, client=client, dataset=waiver_dataset())
        assert code == 0
        return capsys.readouterr().out

    friday, sunday = shown(FRIDAY), shown(SUNDAY_NIGHT)

    assert (
        "    1. Add Wire Wonder (WR, DET), move Rush Carrier (RB, DAL) [IR] to reserve first: "
    ) in friday
    # Everyone on the bench has played too, and so has Wire Wonder, so his claim waits for the
    # league's clear day, with a drop made then.
    assert "    1. Add Wire Wonder (WR, DET), drop Tad Ender (TE, DET): " in sunday
    assert "to reserve first" not in sunday


ShowWaivers = Callable[..., str]


@pytest.fixture
def show_waivers(
    settings: Settings, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> ShowWaivers:
    """What `waivers` prints at a time, with the player list fetched then unless told otherwise,
    in a league with one open reserve spot and the other settings given."""

    def show(  # noqa: PLR0913 - what differs from the usual team is named
        now: datetime,
        statuses: dict[str, str],
        *,
        week: int = 15,
        fetched: datetime | None = None,
        on_reserve: str = "107",
        on_bench: str = "999",
        dataset: Dataset | None = None,
        **league_settings: int,
    ) -> str:
        fake = waiver_sleeper()
        set_week(fake, week)
        for player_id, status in statuses.items():
            fake.routes["/players/nfl"][player_id]["injury_status"] = status
        roster = fake.routes[f"/league/{LEAGUE_ID}/rosters"][0]
        roster["reserve"] = [on_reserve]
        roster["players"].remove("999")
        roster["players"].append(on_bench)
        league = fake.routes[f"/user/{USER_ID}/leagues/nfl/2026"][0]
        # Hurt Runner has one of the two reserve spots, unless told otherwise.
        league["settings"] = {**league["settings"], "reserve_slots": 2, **league_settings}
        monkeypatch.setattr(cli, "current_time", lambda: now)
        client = fake.client(clock=clock_at(fetched or now))
        argv = ["waivers", "--league", LEAGUE_ID]
        code = main(argv, settings=settings, client=client, dataset=dataset or waiver_dataset())
        assert code == 0
        return capsys.readouterr().out

    return show


@pytest.mark.parametrize(
    ("status", "often"),
    [
        ("Out", ", often early on the Wednesday after this week's games,"),
        ("Doubtful", ", often within a week or two,"),
        ("Sus", ""),
        ("DNR", ""),
        ("NA", ""),
    ],
)
def test_waivers_move_a_player_to_reserve_where_the_league_s_setting_lets_him(
    show_waivers: ShowWaivers, status: str, often: str
) -> None:
    setting, listed = f"reserve_allow_{status.lower()}", {"109": status}

    missing = show_waivers(FRIDAY, listed)
    off, on = (show_waivers(FRIDAY, listed, **{setting: value}) for value in (0, 1))

    assert missing == off
    assert "to reserve first" not in off
    assert "    1. Add Wire Wonder (WR, DET), drop " in off
    assert (
        f"    1. Add Wire Wonder (WR, DET), move Last Man (WR, DAL) [{status}] to reserve first: "
    ) in on
    # An Out or Doubtful tag covers one week, so the spot he takes once off reserve is counted
    # from the next week (#427). How long the others last is not known, so theirs is not.
    after = (
        "he has to come off it and takes a roster spot again, or Sleeper locks your roster to adds "
        "and claims. The player worth least goes then, which the total counts from the next week."
        if status in {"Out", "Doubtful"}
        else "he has to come off it and somebody else has to go, or Sleeper locks your roster to "
        "adds and claims. That is not counted."
    )
    assert (
        f"         - Last Man is listed {status}, so he can go to an open reserve spot, and nobody "
        "has to be dropped.\n"
        f"         - Once he no longer qualifies for reserve{often} {after}\n"
    ) in on


# The Tuesday and the Wednesday after week 15's games, at the time the player list is fetched.
TUESDAY = datetime(2026, 12, 22, 16, 40, tzinfo=UTC)
WEDNESDAY = TUESDAY + timedelta(days=1)


@pytest.mark.parametrize("player_id", ["109", "102"], ids=["on the bench", "a starter"])
@pytest.mark.parametrize(
    ("now", "fetched", "moves"),
    [
        (TUESDAY, TUESDAY, False),
        # Wednesday in UTC, and still Tuesday evening in Eastern.
        (datetime(2026, 12, 23, 1, tzinfo=UTC), TUESDAY, False),
        (WEDNESDAY, TUESDAY, False),
        (WEDNESDAY, WEDNESDAY, True),
    ],
    ids=["Tuesday", "Tuesday evening", "Wednesday, an old list", "Wednesday"],
)
def test_waivers_do_not_move_a_player_by_last_week_s_tag(
    show_waivers: ShowWaivers, now: datetime, fetched: datetime, moves: bool, player_id: str
) -> None:
    """His team, DAL, plays in week 16, which is Sleeper's week by then."""
    shown = show_waivers(now, {player_id: "Out"}, week=16, fetched=fetched, reserve_allow_out=1)

    assert (", DAL) [Out] to reserve first: " in shown) is moves


def week_15_with_a_monday(*teams: str) -> Dataset:
    """The dataset with week 15's game of each of the home `teams` a day later."""
    data = waiver_dataset()
    games = [
        replace(each, kickoff=each.kickoff + timedelta(days=1))
        if each.week == 15 and each.home in teams and each.kickoff is not None
        else each
        for each in data.schedule.games
    ]
    return replace(data, schedule=Schedule(games))


def test_waivers_move_a_player_by_his_out_tag_only_for_a_pickup_yet_to_play(
    show_waivers: ShowWaivers,
) -> None:
    """On Sunday night, when one who has played can be claimed on Wednesday at the soonest, and
    the tag is gone. Wire Wonder plays for DET."""

    def shown(status: str, *monday: str) -> str:
        return show_waivers(
            SUNDAY_NIGHT,
            {"109": status},
            on_bench="203",
            dataset=week_15_with_a_monday(*monday),
            reserve_allow_out=1,
        )

    to_play, played = shown("Out", "DET"), shown("Out", "KC", "MIA")
    lasting = shown("IR", "KC", "MIA")
    # Rush Carrier, a starter, plays on Monday, so his spot could be had but for the tag.
    starter = show_waivers(
        SUNDAY_NIGHT,
        {"102": "Out"},
        on_bench="203",
        dataset=week_15_with_a_monday("KC", "MIA"),
        reserve_allow_out=1,
    )

    assert "    1. Add Wire Wonder (WR, DET), move Last Man (WR, DAL) [Out] to reserve" in to_play
    # His claim waits for the clear day, so Tad Ender, who has played, can be the drop.
    assert "    1. Add Wire Wonder (WR, DET), drop Tad Ender (TE, DET): " in played
    assert "to reserve first" not in played
    assert "    1. Add Wire Wonder (WR, DET), move Last Man (WR, DAL) [IR] to reserve" in lasting
    assert "    1. Add Wire Wonder (WR, DET), drop Tad Ender (TE, DET): " in starter
    assert "to reserve first" not in starter


def test_waivers_say_that_sleeper_locks_a_roster_with_nobody_moved_to_reserve(
    show_waivers: ShowWaivers,
) -> None:
    """Hurt Runner is on reserve, and no longer listed with an injury."""
    fit, hurt = (
        show_waivers(FRIDAY, {"107": status, "109": "IR"}).split("\n") for status in ("", "IR")
    )

    assert fit[1] == (
        "  Hurt Runner is on reserve and no longer qualifies for it, so Sleeper locks your roster: "
        "nobody can be added or claimed until he comes off it. These moves count the roster spot "
        "that coming off reserve takes, from the next week on."
    )
    assert fit[3].startswith("    1. Add Wire Wonder (WR, DET), drop ")
    assert not any("to reserve first" in line for line in fit)
    assert hurt[1] == "  Waiver targets for weeks 15 to 17"
    assert "move Last Man (WR, DAL) [IR] to reserve first: " in hurt[2]


def test_waivers_say_that_the_roster_is_locked_on_sunday_night(
    show_waivers: ShowWaivers,
) -> None:
    """On Sunday night a locked roster leaves the open reserve spot unused. Everyone on the bench
    has played, so only a claim for the league's clear day can drop one of them, as for Wire
    Wonder, who has played too. The web app's test has the line with no move."""
    fit, hurt = (
        show_waivers(SUNDAY_NIGHT, {"107": status, "109": "IR"}, on_bench="203").split("\n")
        for status in ("", "IR")
    )

    assert fit[1] == (
        "  Hurt Runner is on reserve and no longer qualifies for it, so Sleeper locks your roster: "
        "nobody can be added or claimed until he comes off it. These moves count the roster spot "
        "that coming off reserve takes, from the next week on."
    )
    assert fit[3].startswith("    1. Add Wire Wonder (WR, DET), drop Tad Ender (TE, DET): ")
    assert not any("to reserve first" in line for line in fit)
    assert "move Last Man (WR, DAL) [IR] to reserve first: " in hurt[2]


TAG_GOES = (
    " by an injury tag for one week, which should go early on the Wednesday after it, about when a "
    "claim for a pickup who has already played can first run. Unless a new tag lets him stay "
    "there, Sleeper then locks your roster: "
)


def test_waivers_say_that_the_tag_of_a_player_on_reserve_goes_before_a_late_claim(
    show_waivers: ShowWaivers,
) -> None:
    """On Sunday night, where the pickup listed has played: Wire Wonder, for DET."""
    played, to_play = (
        show_waivers(
            SUNDAY_NIGHT,
            {"109": "Out"},
            on_reserve="109",
            on_bench="203",
            dataset=week_15_with_a_monday(*monday),
            reserve_allow_out=1,
        )
        for monday in (("KC", "MIA"), ("DET",))
    )

    assert f"  Last Man is on reserve{TAG_GOES}" in played
    assert "Add Wire Wonder (WR, DET), move Hurt Runner (RB, SEA) [IR] to reserve first" in played
    assert "Add Wire Wonder (WR, DET), move Hurt Runner (RB, SEA) [IR] to reserve first" in to_play
    assert "locks your roster: " not in to_play


def test_waivers_say_that_a_move_s_one_week_tag_goes_before_the_claim_of_another_move(
    show_waivers: ShowWaivers,
) -> None:
    """Sore Catcher, who plays for BUF on Monday, borrows the spot, and the claim for Wire Wonder,
    who has played, comes once it is gone. Alone he brings no such line."""

    def shown(catcher: str) -> str:
        return show_waivers(
            SUNDAY_NIGHT,
            {"109": "Out", "204": catcher},
            on_bench="203",
            dataset=week_15_with_a_monday("KC", "MIA"),
            reserve_allow_out=1,
        )

    both, alone = shown(""), shown("Out")

    assert f"  Last Man goes to reserve in the moves below{TAG_GOES}" in both
    assert "    1. Add Sore Catcher (WR, BUF), move Last Man (WR, DAL) [Out] to reserve" in both
    # With Last Man back on the roster from next week (#427), another drop costs least.
    assert "    2. Add Wire Wonder (WR, DET), drop Flex Option (WR, GB) [Questionable]: " in both
    assert "    1. Add Wire Wonder (WR, DET), drop Tad Ender (TE, DET): " in alone
    assert "locks your roster: " not in alone


@pytest.mark.parametrize(
    ("now", "week", "warned"),
    [(FRIDAY, 15, False), (TUESDAY, 16, True), (WEDNESDAY, 16, False)],
    ids=["Friday", "Tuesday", "Wednesday, listed Out again"],
)
def test_waivers_say_that_a_player_on_reserve_loses_last_week_s_tag_on_wednesday(
    show_waivers: ShowWaivers, now: datetime, week: int, warned: bool
) -> None:
    """As one does whom an earlier list said to move there. Until then he may stay, so a player on
    injured reserve still goes to the other spot."""
    shown = show_waivers(now, {"109": "Out"}, week=week, on_reserve="109", reserve_allow_out=1)

    line = (
        "  Last Man is on reserve by an injury tag for one week, which should go early on the "
        "Wednesday after it. Unless a new tag lets him stay there, Sleeper then locks your roster: "
    )
    assert (line in shown) is warned
    assert "Sleeper locks your roster: " not in shown
    assert "move Hurt Runner (RB, SEA) [IR] to reserve first: " in shown


def test_waivers_do_not_move_him_before_sleeper_s_week_moves_on_either(
    show_waivers: ShowWaivers,
) -> None:
    """On Tuesday every game of week 15 is over, whatever week Sleeper says it is. A player on
    injured reserve is moved all the same."""
    out, reserve = (
        show_waivers(TUESDAY, {"109": status}, reserve_allow_out=1) for status in ("Out", "IR")
    )

    assert "to reserve first" not in out
    assert "move Last Man (WR, DAL) [IR] to reserve first: " in reserve


def test_waivers_move_a_player_on_tuesday_when_his_team_has_a_bye_next(
    show_waivers: ShowWaivers,
) -> None:
    """Sleeper keeps his tag through it. DET has no game in week 16."""
    shown = show_waivers(TUESDAY, {"106": "Out"}, week=16, reserve_allow_out=1)

    assert "move Tad Ender (TE, DET) [Out] to reserve first: " in shown
    # He stays on the team, so no move below drops him.
    assert "drop Tad Ender" not in shown


def test_waivers_move_first_the_one_whose_tag_lasts_through_a_bye(
    show_waivers: ShowWaivers,
) -> None:
    """DET has it in week 16, and DAL plays. With one spot, Out goes before Doubtful otherwise."""
    listed = {"106": "Doubtful", "109": "Out"}

    shown = show_waivers(FRIDAY, listed, reserve_allow_out=1, reserve_allow_doubtful=1)

    assert "move Tad Ender (TE, DET) [Doubtful] to reserve first: " in shown
    assert "move Last Man" not in shown


def test_waivers_move_no_bench_player_who_has_played_where_the_bench_locks(
    show_waivers: ShowWaivers,
) -> None:
    move, listed = "move Last Man (WR, DAL) [IR] to reserve first: ", {"109": "IR"}

    before = show_waivers(FRIDAY, listed, bench_lock=1)
    locked = show_waivers(SUNDAY_NIGHT, listed, bench_lock=1)
    unlocked = [show_waivers(SUNDAY_NIGHT, listed, **each) for each in ({"bench_lock": 0}, {})]

    assert move in before
    assert "to reserve first" not in locked
    assert [move in text for text in unlocked] == [True, True]


@pytest.mark.usefixtures("friday")
def test_waivers_leave_out_players_on_another_team(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = waiver_sleeper()
    rival = fake.routes[f"/league/{LEAGUE_ID}/rosters"][1]
    rival["players"] = [*(rival["players"] or []), "201", "204"]

    code = main(
        ["waivers", "--league", LEAGUE_ID],
        settings=settings,
        client=fake.client(),
        dataset=waiver_dataset(),
    )

    out = capsys.readouterr().out
    assert code == 0
    assert "Wire Wonder" not in out
    assert "Sore Catcher" not in out
    assert "    1. Add Spare Back (RB, GB), drop Tad Ender (TE, DET)" in out


@pytest.mark.usefixtures("friday")
def test_waivers_suggest_no_bid_in_a_league_without_a_budget(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = waiver_sleeper()
    leagues = fake.routes[f"/user/{USER_ID}/leagues/nfl/2026"]
    leagues[0]["settings"] = {**leagues[0]["settings"], "waiver_type": 0}

    code = main(
        ["waivers", "--league", LEAGUE_ID],
        settings=settings,
        client=fake.client(),
        dataset=waiver_dataset(),
    )

    out = capsys.readouterr().out
    assert code == 0
    assert "Add Wire Wonder" in out
    assert "Suggested bid" not in out


def _claims_json(week: int, player_id: str, bids: list[tuple[int, int]]) -> list[dict[str, Any]]:
    """Claims for one player in each run of a week, one a day: each went through for the
    first roster and bid, and failed for the second."""
    found = []
    for run, (winning, losing) in enumerate(bids):
        when = int(datetime(2026, 12, 9 + run, 12, tzinfo=UTC).timestamp() * 1000)
        for roster, bid, status in ((2, winning, "complete"), (1, losing, "failed")):
            found.append(
                {
                    "transaction_id": f"{run}-{roster}",
                    "type": "waiver",
                    "status": status,
                    "leg": week,
                    "status_updated": when,
                    "roster_ids": [roster],
                    "settings": {"waiver_bid": bid},
                    "adds": {player_id: roster},
                    "drops": None,
                    "creator": None,
                    "created": when,
                }
            )
    return found


@pytest.mark.usefixtures("friday")
def test_waivers_compare_each_bid_with_the_league_s_claims_this_season(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = waiver_sleeper()
    # Five runs in which the other team took Sore Catcher, a receiver, over a bid of ours.
    fake.routes[f"/league/{LEAGUE_ID}/transactions/14"] = _claims_json(
        14, "204", [(4, 2), (9, 6), (15, 10), (27, 20), (40, 30)]
    )

    code = main(
        ["waivers", "--league", LEAGUE_ID],
        settings=settings,
        client=fake.client(),
        dataset=waiver_dataset(),
    )

    lines = capsys.readouterr().out.splitlines()
    assert code == 0
    assert (
        "         - Suggested bid: $26 of the $63 you have left. Of the 5 WR claims this season "
        "that another team also bid on, $26 would have beaten the winning bid in 3. The "
        "dearest went for $40."
    ) in lines
    # Spare Back is a running back, and the league's claims at any position are the same
    # five, so his bid is set against those.
    assert any(
        line.startswith(
            "         - Suggested bid: $8 of the $63 you have left. Of the 5 claims at any position"
        )
        for line in lines
    )


@pytest.mark.usefixtures("friday")
def test_waivers_without_a_budget_say_where_you_stand_in_the_waiver_order(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = waiver_sleeper()
    leagues = fake.routes[f"/user/{USER_ID}/leagues/nfl/2026"]
    leagues[0]["settings"] = {**leagues[0]["settings"], "waiver_type": 0}
    fake.routes[f"/league/{LEAGUE_ID}/rosters"][0]["settings"]["waiver_position"] = 2

    code = main(
        ["waivers", "--league", LEAGUE_ID],
        settings=settings,
        client=fake.client(),
        dataset=waiver_dataset(),
    )

    lines = capsys.readouterr().out.splitlines()
    assert code == 0
    assert "         - Your waiver priority is 2nd of 2." in lines


@pytest.mark.usefixtures("friday")
def test_waivers_bid_a_dollar_over_the_most_any_other_team_has_left(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = waiver_sleeper()
    rosters = fake.routes[f"/league/{LEAGUE_ID}/rosters"]
    # The other team has players, and $5 of its budget of $100 left. Ours has $63.
    rosters[1].update(players=["301"], settings={"waiver_budget_used": 95})
    # A team nobody manages has players and all $100 left, but cannot bid.
    orphan = {"owner_id": None, "settings": {"waiver_budget_used": 0}}
    rosters.append(roster_json(roster_id=3, starters=["302"], players=["302"], **orphan))

    code = main(
        ["waivers", "--league", LEAGUE_ID],
        settings=settings,
        client=fake.client(),
        dataset=waiver_dataset(),
    )

    lines = capsys.readouterr().out.splitlines()
    assert code == 0
    bids = [line.strip() for line in lines if "Suggested bid" in line]
    capped = "No other team with players and a manager has more than $5 left."
    assert bids == [
        f"- Suggested bid: $6 of the $63 you have left. {capped}",
        # Each bid is held to the rival's $5 on its own, from the whole budget left.
        f"- Suggested bid: $6 of the $63 you have left. {capped}",
        # Less than the other team has left, so it can be outbid and says nothing of it.
        "- Suggested bid: $1 of the $63 you have left.",
    ]


@pytest.mark.usefixtures("friday")
def test_waivers_bid_more_than_half_the_budget_in_the_league_s_last_week(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    code = main(
        ["waivers", "--week", "17", "--league", LEAGUE_ID],
        settings=settings,
        client=waiver_sleeper().client(),
        dataset=waiver_dataset(),
    )

    lines = capsys.readouterr().out.splitlines()
    assert code == 0
    # The league's settings do not say when its playoffs end, so week 17 is its last.
    assert lines[1] == "  Waiver targets for week 17"
    bids = [line.strip() for line in lines if "Suggested bid" in line]
    assert bids == [
        # Over the $32 that half of the budget left allows before the league's last week.
        f"- Suggested bid: $36 of the $63 you have left. {waiver_report.LAST_WEEK_BID}",
        # From the whole $63, as if the bid above were not placed, and within half of it,
        # so the last week goes unsaid.
        "- Suggested bid: $15 of the $63 you have left.",
    ]


@pytest.mark.usefixtures("friday")
@pytest.mark.parametrize(
    ("playoffs", "week", "bids"),
    [
        # Four teams from week 14 play two rounds, so week 15 is the league's last: the bid
        # can be over half of the budget left, and says why.
        (
            {"playoff_week_start": 14},
            15,
            [
                f"- Suggested bid: $42 of the $63 you have left. {waiver_report.LAST_WEEK_BID}",
                "- Suggested bid: $15 of the $63 you have left.",
            ],
        ),
        # A final over two weeks from week 17 ends in week 18. With no games in week 18 yet,
        # week 17 is the only week counted, but it is not the league's last, so the bid that
        # is $36 in a league ending in week 17 stays at half of the $63 left.
        (
            {"playoff_week_start": 16, "playoff_round_type": TWO_WEEK_FINAL},
            17,
            [
                "- Suggested bid: $32 of the $63 you have left.",
                "- Suggested bid: $15 of the $63 you have left.",
            ],
        ),
    ],
)
def test_waivers_bid_over_half_only_in_the_league_s_own_last_week(
    playoffs: dict[str, int],
    week: int,
    bids: list[str],
    settings: Settings,
    capsys: pytest.CaptureFixture[str],
) -> None:
    fake = waiver_sleeper()
    leagues = fake.routes[f"/user/{USER_ID}/leagues/nfl/2026"]
    leagues[0]["settings"] = {**leagues[0]["settings"], "playoff_teams": 4, **playoffs}

    code = main(
        ["waivers", "--week", str(week), "--league", LEAGUE_ID],
        settings=settings,
        client=fake.client(),
        dataset=waiver_dataset(),
    )

    lines = capsys.readouterr().out.splitlines()
    assert code == 0
    assert lines[1] == f"  Waiver targets for week {week}"
    assert [line.strip() for line in lines if "Suggested bid" in line] == bids


@pytest.mark.usefixtures("friday")
def test_waivers_for_another_week(settings: Settings, capsys: pytest.CaptureFixture[str]) -> None:
    code = main(
        ["waivers", "--week", "16", "--league", "synthetic"],
        settings=settings,
        client=waiver_sleeper().client(),
        dataset=waiver_dataset(),
    )

    lines = capsys.readouterr().out.splitlines()
    assert code == 0
    # Wire Wonder's team has a bye in week 16, so he only adds points in week 17.
    first_target = (
        "    1. Add Wire Wonder (WR, DET), drop Tad Ender (TE, DET): +7.4 points, 99% to add points"
    )
    assert lines[:3] == [
        "Synthetic League (2026), week 16: Synthetic Squad",
        "  Waiver targets for weeks 16 to 17",
        first_target,
    ]
    assert not any("past game" in line for line in lines)


@pytest.mark.usefixtures("friday")
def test_waivers_count_the_weeks_to_the_league_s_last_playoff_week(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = waiver_sleeper()
    leagues = fake.routes[f"/user/{USER_ID}/leagues/nfl/2026"]
    # Four teams from week 15 play two rounds, so the season ends in week 16.
    leagues[0]["settings"] = {**leagues[0]["settings"], "playoff_teams": 4}

    code = main(
        ["waivers", "--league", LEAGUE_ID],
        settings=settings,
        client=fake.client(),
        dataset=waiver_dataset(),
    )

    lines = capsys.readouterr().out.splitlines()
    assert code == 0
    # Wire Wonder's team has a bye in week 16, so only week 15 counts for him.
    first_target = (
        "    1. Add Wire Wonder (WR, DET), drop Tad Ender (TE, DET): +8.7 points, >99% to "
        "add points"
    )
    assert lines[:3] == [
        "Synthetic League (2026), week 15: Synthetic Squad",
        "  Waiver targets for weeks 15 to 16",
        first_target,
    ]
    assert not any("Week 17" in line for line in lines)


def test_waivers_need_a_week_with_games(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = waiver_sleeper()

    code = main(
        ["waivers", "--week", "18"],
        settings=settings,
        client=fake.client(),
        dataset=waiver_dataset(),
    )

    captured = capsys.readouterr()
    assert code == 1
    assert captured.out == ""
    assert "no regular-season games in week 18 of 2026" in captured.err
    assert not any("trending" in request for request in fake.requests)


@pytest.mark.usefixtures("friday")
def test_waivers_write_the_page_with_the_start_sit_calls(
    settings: Settings, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    target = tmp_path / "reports" / "week15.html"

    code = main(
        ["waivers", "--html", str(target)],
        settings=settings,
        client=waiver_sleeper().client(),
        dataset=waiver_dataset(),
    )

    assert code == 0
    out = capsys.readouterr().out
    assert out.endswith(f"{WAIVER_FOOTER}\nWrote the report to {target}\n")
    assert "Recommended lineup" not in out
    page = target.read_text(encoding="utf-8")
    assert "<title>Start/sit and waiver report: week 15 of 2026</title>" in page
    # Each team's lineup comes first, then its waiver targets.
    assert page.index("<h3>Recommended lineup</h3>") < page.index(
        "<h3>Waiver targets for weeks 15 to 17</h3>"
    )
    assert '<span class="slot">Add 1</span><span class="name">Wire Wonder ' in page
    assert "<li>Drop Tad Ender (TE, DET).</li>" in page
    assert "<li>Suggested bid: $26 of the $63 you have left.</li>" in page
    assert '<span class="slot">Add 2</span><span class="name">Spare Back ' in page
    assert "<li>Suggested bid: $8 of the $63 you have left.</li>" in page
    assert "<li>Counted with move 1 made first.</li>" in page
    assert "<h3>Most added on Sleeper and free in this league</h3>" in page
    # The league without a team has no waiver section.
    assert page.count("<h3>Waiver targets") == 1
    assert "<p>Trending adds: Sleeper.</p>" in page


@pytest.mark.usefixtures("friday")
def test_a_team_without_players_gets_no_waiver_targets(
    settings: Settings, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # Sleeper empties the roster of a team that is out of a league that drops one a week.
    fake = waiver_sleeper()
    roster = fake.routes[f"/league/{LEAGUE_ID}/rosters"][0]
    roster.update(starters=None, players=None, reserve=None)
    target = tmp_path / "week15.html"

    code = main(
        ["waivers", "--league", LEAGUE_ID, "--html", str(target)],
        settings=settings,
        client=fake.client(),
        dataset=waiver_dataset(),
    )

    lines = capsys.readouterr().out.splitlines()
    assert code == 0
    assert lines[:3] == [
        "Synthetic League (2026), week 15: Synthetic Squad",
        (
            "  This team has no players, so no pickup is suggested. In a league that drops a "
            "team each week, a team without players is out of it."
        ),
        "",
    ]
    assert not any(line.lstrip().startswith(("1. Add", "Most added")) for line in lines)
    page = target.read_text(encoding="utf-8")
    assert page.index("<p>This team has no players.</p>") < page.index("<h3>Waiver targets")
    assert "so no pickup is suggested" in page
    assert "Add 1" not in page


@pytest.mark.usefixtures("friday")
def test_start_sit_only_asks_for_trending_players_when_it_writes_the_page(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    code = main(
        ["start-sit"], settings=settings, client=sleeper.client(), dataset=standard_dataset()
    )

    assert code == 0
    assert "Waiver targets" not in capsys.readouterr().out
    assert not any("trending" in request for request in sleeper.requests)
