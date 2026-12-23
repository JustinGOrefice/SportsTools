"""Every weekly command, and the server's two watches, in week 1 of a season nflverse has no
statistics of yet: what each one answers.

Each command loads its data as it does for the owner, through the real `nflreadpy`, with only
Sleeper and nflverse's download server stood in for. Nothing here is real league data.
"""

import json
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path

import pytest
import requests

from sportstools import cli
from sportstools.cli import main
from sportstools.config import Settings
from sportstools.projections.sources import BASELINE, MODEL
from sportstools.push import notify
from sportstools.push.webpush import PushKey
from sportstools.store import FILE_NAME, Store
from tests.fakes import LEAGUE_ID, USER_ID, FakeSleeper, clock_at
from tests.new_season import (
    FRIDAY,
    KICKOFF,
    LAST,
    SCHEDULE,
    SEASON,
    STATS,
    NflverseServer,
    frame,
    new_season_files,
    new_season_sleeper,
    schedule_rows,
)
from tests.push.test_webpush import decrypt
from tests.test_cli_alerts_watch import PHONE, Clock, PushService

TRADE = ["trade", "--give", "Rush Carrier", "--get", "Wire Wonder"]
# Each weekly command, with the lines that hold its answer. The figures are the baseline's.
ANSWERS = [
    (
        ["lineup"],
        [
            "Week 1 of the 2027 season",
            "Synthetic League (2027): Synthetic Squad, 0-0",
        ],
    ),
    (
        ["projections"],
        [
            # Last season's 14 games are what each projection rests on.
            "  WR          Wade Receiver (WR, MIA)                     BUF     17.2   1.5     14",
            # A rookie has no games, so he has no projection.
            "  BN          Rookie Runner (RB, DET)                     no projection",
        ],
    ),
    (
        ["start-sit"],
        [
            "Synthetic League (2027), week 1: Synthetic Squad",
            "    Start Flex Option (WR, GB) [Questionable] at FLEX, which is empty now (+10.1)",
            "    BN          Rookie Runner (RB, DET)                     GB",
            "                  - He has no projection.",
        ],
    ),
    (
        ["waivers"],
        [
            "Synthetic League (2027), week 1: Synthetic Squad",
            "  No move this week: nobody available clearly beats your bench.",
            "    New Signing (RB, KC): 700 adds in the last 24 hours. He has no projection.",
        ],
    ),
    (
        ["values"],
        [
            "Synthetic League (2027): Synthetic Squad",
            "  Values for weeks 1 to 15, with 2 teams.",
            "      Wade Receiver (WR, MIA)                   257.5  +257.5  15 wk",
            "      Not valued: 2 with no projection or no slot to start in.",
        ],
    ),
    (
        TRADE,
        [
            "Synthetic League (2027), week 1: Synthetic Squad",
            "  A trade with Rival Manager, counted over weeks 1 to 15.",
            "  Worth making: it clearly adds points to your lineups.",
        ],
    ),
    (
        ["alerts"],
        [
            "Lineup alerts for week 1 of 2027: 1 to look at",
            "  FLEX        Nobody starts here.",
        ],
    ),
    (
        ["matchups"],
        [
            "Chance to win in week 1 of 2027",
            "Synthetic League (2027), week 1: Synthetic Squad against Rival Manager",
            "  Chance to win: >99% with your lineup as set, >99% with the start/sit changes.",
        ],
    ),
    (
        ["playoffs"],
        [
            "Chances in the playoffs, from week 1 of 2027",
            "  Chance to make the playoffs: 100%.",
            "  Chance to win the title: >99%. Chance to reach the final: >99%.",
        ],
    ),
    (
        ["exposure"],
        [
            (
                "Exposure in week 1 of 2027: what rides on each game, as the lineups are set and "
                "the bets stand"
            ),
            "  BUF at MIA, Sun Sep 12, 1:00 PM EDT",
        ],
    ),
    (
        ["digest"],
        [
            "Week 1: 1 change to make, 1 lineup alert",
            (
                "Synthetic League: 1 change to make (+10.1 points). Chance to win: >99% with your "
                "lineup as set, >99% with the start/sit changes. Chance to win the title: >99%. "
                "Chance to reach the final: >99%. 1 lineup alert."
            ),
        ],
    ),
]


@pytest.fixture
def nflverse(monkeypatch: pytest.MonkeyPatch) -> NflverseServer:
    server = NflverseServer(new_season_files())
    server.install(monkeypatch)
    return server


@pytest.fixture
def sleeper() -> FakeSleeper:
    return new_season_sleeper()


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    # The figures these tests check were worked out with the baseline's projections.
    return Settings(
        sleeper_username="test_manager",
        cache_dir=tmp_path / "cache",
        data_dir=tmp_path / "data",
        bets_file=tmp_path / "bets.csv",
        push_key=PushKey.generate().setting(),
        projection_source=BASELINE,
    )


@pytest.fixture(autouse=True)
def friday(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cli, "current_time", lambda: FRIDAY)


def run(sleeper: FakeSleeper, settings: Settings, *argv: str) -> int:
    client = sleeper.client(clock=clock_at(FRIDAY))
    return main(list(argv), settings=settings, client=client)


@pytest.mark.parametrize(("argv", "expected"), ANSWERS, ids=[argv[0] for argv, _ in ANSWERS])
def test_each_weekly_command_answers_from_last_season_s_games(  # noqa: PLR0913, PLR0917 - the fixtures and the cases' parts
    argv: list[str],
    expected: list[str],
    nflverse: NflverseServer,
    sleeper: FakeSleeper,
    settings: Settings,
    capsys: pytest.CaptureFixture[str],
) -> None:
    code = run(sleeper, settings, *argv)
    assert code == 0

    printed = capsys.readouterr()
    lines = printed.out.splitlines()
    assert [line for line in expected if line not in lines] == []
    assert printed.err == ""


@pytest.mark.parametrize("argv", [argv for argv, _ in ANSWERS], ids=lambda argv: argv[0])
def test_each_weekly_command_answers_with_the_usage_model_too(
    argv: list[str],
    nflverse: NflverseServer,
    sleeper: FakeSleeper,
    settings: Settings,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # The model is the default, and reads last season's snap counts and injury reports too.
    code = run(sleeper, replace(settings, projection_source=MODEL), *argv)
    assert code == 0

    printed = capsys.readouterr()
    assert printed.out
    assert printed.err == ""


def test_a_dynasty_league_s_values_count_its_later_seasons(
    nflverse: NflverseServer,
    sleeper: FakeSleeper,
    settings: Settings,
    capsys: pytest.CaptureFixture[str],
) -> None:
    [league] = sleeper.routes[f"/user/{USER_ID}/leagues/nfl/{SEASON}"]
    league["settings"]["type"] = 2

    code = run(sleeper, settings, "values")
    assert code == 0

    lines = capsys.readouterr().out.splitlines()
    assert "  Values for weeks 1 to 15 and the seasons after this one, with 2 teams." in lines
    # This season's value as in any league, and one for the seasons after it as well.
    [receiver] = [line for line in lines if line.startswith("      Wade Receiver (WR, MIA)")]
    *_, value, _weeks, _wk, _seasons, later, _total = receiver.split()
    assert value == "+257.5"
    assert float(later) > 0


@pytest.mark.parametrize("kind", [[], ["draft"], ["trades"], ["waivers"]])
def test_a_review_of_the_new_season_says_no_week_is_finished(
    kind: list[str],
    nflverse: NflverseServer,
    sleeper: FakeSleeper,
    settings: Settings,
    capsys: pytest.CaptureFixture[str],
) -> None:
    code = run(sleeper, settings, "review", *kind)
    assert code == 1

    assert capsys.readouterr() == (
        "",
        "error: no week of 2027 is finished yet, so there is nothing to review.\n",
    )


def test_the_backtest_replays_the_season_before(
    nflverse: NflverseServer,
    sleeper: FakeSleeper,
    settings: Settings,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # From September its default seasons take in the new one.
    options = ["--league", LEAGUE_ID, "--leagues", "5"]

    code = run(sleeper, settings, "backtest", *options)
    assert code == 0
    assert "17 finished weeks replayed, 168 projections graded." in capsys.readouterr().out

    code = run(sleeper, settings, "backtest", *options, "--seasons", str(SEASON))
    assert code == 1
    assert capsys.readouterr().err == (
        "error: nflverse has no finished week to replay in 2027. Pass --seasons to choose others.\n"
    )


def test_before_the_nfl_sets_its_schedule_the_week_has_no_games(
    nflverse: NflverseServer,
    sleeper: FakeSleeper,
    settings: Settings,
    capsys: pytest.CaptureFixture[str],
) -> None:
    rows = [row for row in schedule_rows() if row["season"] != SEASON]
    nflverse.files[SCHEDULE] = frame(rows)

    code = run(sleeper, settings, "start-sit")
    assert code == 1
    assert capsys.readouterr().err == (
        "error: the schedule has no regular-season games in week 1 of 2027. Pass --week to "
        "choose another.\n"
    )
    code = run(sleeper, settings, "review")
    assert code == 1
    assert "no week of 2027 is finished yet" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("failure", "played", "said"),
    [
        (requests.exceptions.ConnectionError("no network"), 0, "no network"),
        (500, 0, "500 Server Error"),
        # The first game has been played, so its statistics are not still to come.
        (404, 1, "404 Client Error"),
    ],
    ids=["no network", "a failing server", "a game played"],
)
def test_any_other_failure_stops_a_command_and_says_why(  # noqa: PLR0913, PLR0917 - the fixtures and the cases' parts
    failure: int | Exception,
    played: int,
    said: str,
    nflverse: NflverseServer,
    sleeper: FakeSleeper,
    settings: Settings,
    capsys: pytest.CaptureFixture[str],
) -> None:
    nflverse.failures[STATS.format(SEASON)] = failure
    nflverse.files[SCHEDULE] = frame(schedule_rows(played))

    code = run(sleeper, settings, "start-sit")
    assert code == 1

    printed = capsys.readouterr()
    assert printed.out == ""
    assert printed.err.startswith("error: Could not load the nflverse data: Failed to download ")
    assert said in printed.err


@pytest.fixture
def push_service(monkeypatch: pytest.MonkeyPatch) -> PushService:
    service = PushService()
    monkeypatch.setattr(notify, "open_http", service.client)
    return service


def watch(
    command: str,
    sleeper: FakeSleeper,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    start: datetime,
) -> int:
    """Run a watch from `start` until the first kickoff, with a phone to send to."""
    assert settings.data_dir is not None
    Store(settings.data_dir / FILE_NAME).save_device(PHONE, FRIDAY)
    clock = Clock(start, KICKOFF)
    monkeypatch.setattr(cli, "current_time", clock)
    monkeypatch.setattr(cli, "pause", clock.sleep)
    client = sleeper.client(clock=clock_at(start))
    return main([command, "--watch"], settings=settings, client=client)


def test_the_digest_watch_sends_week_1_s_digest(  # noqa: PLR0913, PLR0917 - the fixtures
    nflverse: NflverseServer,
    sleeper: FakeSleeper,
    settings: Settings,
    push_service: PushService,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    start = KICKOFF - timedelta(hours=4)

    code = watch("digest", sleeper, settings, monkeypatch, start)
    assert code == 0

    out = capsys.readouterr().out
    assert (
        "The week 1 digest at Sun Sep 12, 10:00 AM EDT, before the first kickoff at Sun Sep 12, "
        "1:00 PM EDT:\n"
        "Week 1: 1 change to make, 1 lineup alert\n"
    ) in out
    assert "The week 1 digest was sent at Sun Sep 12, 10:00 AM EDT." in out
    assert "cannot be read" not in out
    [request] = push_service.requests
    assert json.loads(decrypt(request.content))["tag"] == "digest-2027-1"


def test_the_digest_watch_tries_again_while_nflverse_cannot_be_reached(  # noqa: PLR0913, PLR0917 - the fixtures
    nflverse: NflverseServer,
    sleeper: FakeSleeper,
    settings: Settings,
    push_service: PushService,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # The statistics are out of reach, which is not the same as not out yet.
    nflverse.failures[STATS.format(LAST)] = requests.exceptions.ConnectionError("no network")
    start = KICKOFF - timedelta(minutes=8)

    code = watch("digest", sleeper, settings, monkeypatch, start)
    assert code == 0

    out = capsys.readouterr().out
    assert out.count("the leagues cannot be read now (Could not load the nflverse data") == 2
    assert "Not tried again this week" in out
    assert push_service.requests == []


def test_the_alerts_watch_needs_the_schedule_and_no_statistics(  # noqa: PLR0913, PLR0917 - the fixtures
    nflverse: NflverseServer,
    sleeper: FakeSleeper,
    settings: Settings,
    push_service: PushService,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    start = KICKOFF - timedelta(hours=2)

    code = watch("alerts", sleeper, settings, monkeypatch, start)
    assert code == 0

    out = capsys.readouterr().out
    assert (
        "Checked at Sun Sep 12, 12:00 PM EDT, before the kickoff at Sun Sep 12, 1:00 PM EDT: "
    ) in out
    assert "Synthetic League, FLEX: Nobody starts here.\n" in out
    assert len(push_service.requests) == 1
    assert nflverse.asked == [SCHEDULE]
