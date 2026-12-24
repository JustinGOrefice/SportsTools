"""Every weekly command, and the server's two watches, in week 1 of a season nflverse has no
statistics of yet: what each one answers, before the first game and the morning after it.

Each command loads its data as it does for the owner, through the real `nflreadpy`, with only
Sleeper and nflverse's download server stood in for. Nothing here is real league data.
"""

import json
from dataclasses import replace
from datetime import datetime, timedelta
from html import escape
from pathlib import Path

import pytest
import requests

from sportstools import cli
from sportstools.cli import main
from sportstools.config import Settings
from sportstools.odds import TheOddsApiClient
from sportstools.projections.sources import BASELINE, MODEL
from sportstools.push import notify
from sportstools.push.webpush import PushKey
from sportstools.store import FILE_NAME, Store
from tests.fakes import LEAGUE_ID, USER_ID, FakeSleeper, clock_at
from tests.new_season import (
    FRIDAY,
    KICKOFF,
    LAST,
    LINES_NOTE,
    NOTE,
    ROOKIE_LINES,
    SCHEDULE,
    SEASON,
    STATS,
    NflverseServer,
    frame,
    keep_rookie_lines,
    new_season_files,
    new_season_sleeper,
    opener_stats,
    opening_night_rows,
    opening_night_sleeper,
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
COMMANDS = [argv for argv, _ in ANSWERS]
# The commands whose answers rest on no projection, so say nothing of what those rest on.
NO_PROJECTIONS = {"lineup", "alerts"}
# What changes in an answer once the season's first game is over. Every other line stands.
AFTER_THE_OPENER = {
    "start-sit": [
        "    QB          Quinn Backer (QB, KC)                       DAL     18.0   1.1  locked",
        "                  - His game has started, so this slot is locked.",
    ],
    "trade": [
        "Synthetic League (2027), week 1: Synthetic Squad",
        (
            "  A trade with Rival Manager, counted over weeks 2 to 15, because a player in it has "
            "played in week 1."
        ),
        "  Worth making: it clearly adds points to your lineups.",
    ],
    "matchups": [
        # Sleeper's points for the two who have played, and nothing more to come from them.
        "  Projected score: 70.2 ± 1.8 as set and 80.3 ± 2.3 with the changes, against 30.4 ± 1.9.",
        "    QB          Quinn Backer (QB, KC)                       DAL     31.5        scored",
        "    RB          Rush Carrier (RB, DAL)                      @KC      6.4        scored",
        "    WR          Wade Receiver (WR, MIA)                     BUF     17.2   1.5",
    ],
}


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
    assert lines.count(NOTE) == (0 if argv[0] in NO_PROJECTIONS else 1)
    assert printed.err == ""


@pytest.mark.parametrize(("argv", "expected"), ANSWERS, ids=[argv[0] for argv in COMMANDS])
def test_each_weekly_command_still_answers_after_the_first_game(
    argv: list[str],
    expected: list[str],
    nflverse: NflverseServer,
    settings: Settings,
    capsys: pytest.CaptureFixture[str],
) -> None:
    nflverse.files[SCHEDULE] = frame(opening_night_rows())

    code = run(opening_night_sleeper(), settings, *argv)
    assert code == 0

    printed = capsys.readouterr()
    lines = printed.out.splitlines()
    now = AFTER_THE_OPENER.get(argv[0], expected)
    assert [line for line in now if line not in lines] == []
    assert lines.count(NOTE) == (0 if argv[0] in NO_PROJECTIONS else 1)
    # Nothing rides on a game that is over.
    assert "DAL at KC" not in printed.out
    assert printed.err == ""


@pytest.mark.parametrize("argv", COMMANDS, ids=lambda argv: argv[0])
def test_the_note_goes_once_the_season_has_statistics(
    argv: list[str],
    nflverse: NflverseServer,
    settings: Settings,
    capsys: pytest.CaptureFixture[str],
) -> None:
    nflverse.files[SCHEDULE] = frame(opening_night_rows())
    nflverse.files[STATS.format(SEASON)] = frame(opener_stats())

    code = run(opening_night_sleeper(), settings, *argv)
    assert code == 0

    out = capsys.readouterr().out
    assert out
    assert "no statistics" not in out


def test_the_page_with_the_calls_and_the_waivers_says_the_note_once(
    nflverse: NflverseServer, sleeper: FakeSleeper, settings: Settings, tmp_path: Path
) -> None:
    page = tmp_path / "week.html"

    code = run(sleeper, settings, "start-sit", "--html", str(page))
    assert code == 0

    written = page.read_text(encoding="utf-8")
    assert "Waiver targets" in written
    assert written.count(escape(NOTE)) == 1


@pytest.mark.parametrize("argv", COMMANDS, ids=lambda argv: argv[0])
@pytest.mark.parametrize("played", [0, 1], ids=["before the first game", "after it"])
def test_each_weekly_command_answers_with_the_usage_model_too(  # noqa: PLR0913, PLR0917 - the fixtures and the case's parts
    argv: list[str],
    played: int,
    nflverse: NflverseServer,
    sleeper: FakeSleeper,
    settings: Settings,
    capsys: pytest.CaptureFixture[str],
) -> None:
    nflverse.files[SCHEDULE] = frame(opening_night_rows(played))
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


@pytest.mark.parametrize("kind", [[], ["draft"], ["trades"], ["waivers"]])
def test_a_review_waits_for_the_statistics_of_a_finished_week(
    kind: list[str],
    nflverse: NflverseServer,
    settings: Settings,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # Every game of week 1 is over. With no statistics each player would count as absent.
    nflverse.files[SCHEDULE] = frame(opening_night_rows(played=4))

    code = run(opening_night_sleeper(), settings, "review", *kind)
    assert code == 1

    assert capsys.readouterr() == (
        "",
        "error: no statistics of 2027 are out yet, so there is nothing to review.\n",
    )


@pytest.mark.parametrize("played", [0, 4], ids=["no game played", "week 1 played"])
def test_the_backtest_replays_the_season_before(
    played: int,
    nflverse: NflverseServer,
    sleeper: FakeSleeper,
    settings: Settings,
    capsys: pytest.CaptureFixture[str],
) -> None:
    nflverse.files[SCHEDULE] = frame(opening_night_rows(played))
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
    said = capsys.readouterr().err
    assert said.startswith("error: the schedule has no regular-season games in week 1 of 2027.")
    code = run(sleeper, settings, "review")
    assert code == 1
    assert "no week of 2027 is finished yet" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("failure", "played", "said"),
    [
        (requests.exceptions.ConnectionError("no network"), 0, "no network"),
        (500, 0, "500 Server Error"),
        # The same once the first game is over: only a missing file is one still to come.
        (500, 1, "500 Server Error"),
        # A game of week 2 has been played, so the statistics are not still to come.
        (404, 5, "404 Client Error"),
    ],
    ids=["no network", "a failing server", "a failing server after a game", "week 2 played"],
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


CHECKED = "Neither this way of projecting nor its ± range has been checked on past seasons."
# Each weekly command with a record of week 1's betting lines in the data directory that
# projects the rookie on the bench, and the lines that show it. The figures are the
# baseline's, and his are from the made-up lines.
WITH_LINES = [
    (
        ["projections"],
        ["  BN          Rookie Runner (RB, DET)                     GB      12.0   0.7  lines"],
    ),
    (
        ["start-sit"],
        [
            (
                "    Start Rookie Runner (RB, DET) at RB in place of Rush Carrier (RB, DAL) (+7.1, "
                "with Rookie Runner from betting lines)"
            ),
            f"                  - {ROOKIE_LINES} {CHECKED}",
            (
                "                  - This chance uses the usual ± range for Rookie Runner's "
                "position and projection size, measured on other projections, not on ones from "
                "betting lines."
            ),
        ],
    ),
    (
        ["matchups"],
        [
            (
                "  - Projected from betting lines, not checked on past seasons, nor are their ± "
                "ranges, which the win chance counts: Rookie Runner (RB, DET)."
            ),
        ],
    ),
    # He is on the bench, and never the drop.
    (["waivers"], ["  No move this week: nobody available clearly beats your bench."]),
    # Values leave him out, as they do with no lines.
    (
        ["values"],
        [
            "  Values for weeks 1 to 15, with 2 teams.",
            "      Not valued: 2 with no projection or no slot to start in.",
        ],
    ),
    # Trades leave him out too: handing him over costs nothing in week 1, where his lines
    # would start him in place of Rush Carrier.
    (
        ["trade", "--give", "Rookie Runner", "--get", "Wire Wonder"],
        [
            "  A trade with Rival Manager, counted over weeks 1 to 15.",
            "    - Week 1: +8.0. In: Wire Wonder (WR, DET). Out: Flex Option (WR, GB) "
            "[Questionable].",
        ],
    ),
    # The race answers. He sits on the bench in week 1 as set, which is how this week counts,
    # so nothing in it moves with his lines.
    (["playoffs"], ["  Chance to make the playoffs: 100%."]),
    (
        ["digest"],
        [
            "Week 1: 2 changes to make, 1 lineup alert",
            (
                "Synthetic League: 2 changes to make (+17.2 points). Chance to win: >99% with "
                "your lineup as set, >99% with the start/sit changes. Chance to win the title: "
                ">99%. Chance to reach the final: >99%. 1 lineup alert."
            ),
        ],
    ),
]


def lines_note(out: str) -> list[str]:
    """The note that says how week 1's betting lines project the players."""
    return [line for line in out.splitlines() if line.startswith("In week 1, a player the")]


@pytest.mark.parametrize(("argv", "expected"), WITH_LINES, ids=[argv[0] for argv, _ in WITH_LINES])
def test_a_record_of_week_one_s_lines_projects_the_rookie_and_says_so(  # noqa: PLR0913, PLR0917 - the fixtures and the cases' parts
    argv: list[str],
    expected: list[str],
    nflverse: NflverseServer,
    sleeper: FakeSleeper,
    settings: Settings,
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert settings.data_dir is not None
    keep_rookie_lines(settings.data_dir)

    code = run(sleeper, settings, *argv)
    assert code == 0

    printed = capsys.readouterr()
    lines = printed.out.splitlines()
    assert [line for line in expected if line not in lines] == []
    assert lines.count(LINES_NOTE) == 1
    assert NOTE not in lines
    [note] = lines_note(printed.out)
    assert "read Wed Sep 8, 10:00 AM EDT for 1 of week 1's 4 games." in note
    assert printed.err == ""


def test_the_digest_s_notes_on_week_one_s_lines_come_after_its_league(
    nflverse: NflverseServer,
    sleeper: FakeSleeper,
    settings: Settings,
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert settings.data_dir is not None
    keep_rookie_lines(settings.data_dir)

    code = run(sleeper, settings, "digest")
    assert code == 0

    title, league, statistics, lines, *_ = capsys.readouterr().out.splitlines()
    assert title == "Week 1: 2 changes to make, 1 lineup alert"
    assert league.startswith("Synthetic League: 2 changes to make")
    assert statistics == LINES_NOTE
    assert lines.startswith("In week 1, a player the projections have no game of")


@pytest.mark.parametrize("dynasty", [False, True], ids=["redraft", "dynasty"])
def test_a_rookie_projected_from_week_one_s_lines_is_never_the_drop(
    dynasty: bool,
    nflverse: NflverseServer,
    sleeper: FakeSleeper,
    settings: Settings,
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert settings.data_dir is not None
    # His lines give him a few points in week 1 and nothing after it, so he would cost the
    # lineup least of anyone over the season.
    keep_rookie_lines(settings.data_dir, rushing=8.5, catches=0.5, receiving=4.5)
    # A free agent who clearly beats the bench, so a pickup needs a drop.
    sleeper.routes["/players/nfl"]["204"]["injury_status"] = None
    if dynasty:
        [league] = sleeper.routes[f"/user/{USER_ID}/leagues/nfl/{SEASON}"]
        league["settings"]["type"] = 2

    code = run(sleeper, settings, "waivers")
    assert code == 0

    lines = capsys.readouterr().out.splitlines()
    [target] = [line for line in lines if line.startswith("    1. Add Sore Catcher")]
    assert target.startswith("    1. Add Sore Catcher (WR, BUF), drop Last Man (WR, DAL): ")
    assert not any("drop Rookie Runner" in line for line in lines)


def test_week_two_has_no_projection_from_week_one_s_lines(
    nflverse: NflverseServer,
    sleeper: FakeSleeper,
    settings: Settings,
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert settings.data_dir is not None
    keep_rookie_lines(settings.data_dir)

    code = run(sleeper, settings, "projections", "--week", "2")
    assert code == 0

    out = capsys.readouterr().out
    assert "  BN          Rookie Runner (RB, DET)                     no projection" in out
    assert out.splitlines().count(NOTE) == 1
    assert lines_note(out) == []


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
    sent = json.loads(decrypt(request.content))
    assert sent["tag"] == "digest-2027-1"
    # The leagues come before the note, so a phone that shows only the start shows them.
    first, second = sent["body"].split("\n")
    assert first.startswith("Synthetic League: 1 change to make")
    assert second == NOTE


def test_the_digest_watch_sends_week_1_s_digest_with_its_lines_and_no_odds_call(  # noqa: PLR0913, PLR0917 - the fixtures
    nflverse: NflverseServer,
    sleeper: FakeSleeper,
    settings: Settings,
    push_service: PushService,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert settings.data_dir is not None
    keep_rookie_lines(settings.data_dir)

    def no_odds(*_: object, **__: object) -> None:
        raise AssertionError("The digest watch asked the odds provider.")

    # The lines are read from the record alone: no odds client is ever built.
    monkeypatch.setattr(TheOddsApiClient, "__init__", no_odds)
    start = KICKOFF - timedelta(hours=4)

    code = watch("digest", sleeper, settings, monkeypatch, start)
    assert code == 0

    out = capsys.readouterr().out
    # The rookie on his lines is one more change than without them.
    assert "Week 1: 2 changes to make, 1 lineup alert\n" in out
    [request] = push_service.requests
    first, second, third = json.loads(decrypt(request.content))["body"].split("\n")
    assert first.startswith("Synthetic League: 2 changes to make (+17.2 points)")
    assert second == LINES_NOTE
    assert third.startswith("In week 1, a player the projections have no game of")
    assert "read Wed Sep 8, 10:00 AM EDT for 1 of week 1's 4 games." in third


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
