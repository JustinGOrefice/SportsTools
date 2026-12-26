"""The weekly commands, `lineup` and the server's watches once the regular season is over, and
before the next one begins, against the fake Sleeper and synthetic schedules. Nothing here is
real league data.

No statistics are given: reading them fails, as nflverse's do for a season not yet played, so
an answer that got as far as them would be that error.
"""

import argparse
from collections.abc import Callable
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from sportstools import cli
from sportstools.cli import main
from sportstools.config import Settings
from sportstools.projections.models import Dataset, Schedule
from sportstools.projections.nflverse import NflverseError
from sportstools.promos.models import PENNSYLVANIA
from sportstools.push import command
from sportstools.push.webpush import PushKey
from sportstools.sleeper.cache import MemoryCache
from sportstools.sleeper.ratelimit import RateLimiter
from tests.fakes import (
    LEAGUE_ID,
    USER_ID,
    FakeSleeper,
    game,
    league_json,
    set_week,
    standard_dataset,
    standard_sleeper,
)
from tests.test_cli_alerts_watch import WATCHING as WATCHING_ALERTS
from tests.test_cli_alerts_watch import Clock
from tests.test_cli_digest import WATCHING as WATCHING_DIGEST

LEAGUES_2027 = f"/user/{USER_ID}/leagues/nfl/2027"
WEEKLY = [
    ["projections"],
    ["start-sit"],
    ["waivers"],
    ["values"],
    ["trade", "--give", "Carrier", "--get", "Backer"],
    ["alerts"],
    ["matchups"],
    ["playoffs"],
    ["exposure"],
    ["digest"],
    ["draft"],
]
NAMES = [argv[0] for argv in WEEKLY]
# The commands that take --week.
WITH_WEEK = [argv for argv in WEEKLY if argv[0] not in {"playoffs", "digest", "draft"}]

REVIEW = "`sportstools review --season 2026` grades the lineups you set in it.\n"
OVER = f"error: the 2026 regular season is over, so there is no week left to look at. {REVIEW}"
UNTIL_2027 = (
    "error: the 2026 regular season is over, and there is no week to look at until the 2027 "
    f"schedule is out. {REVIEW}"
)

# What Sleeper may say after week 18. Which week it gives then is not documented.
AFTER = {
    "postseason, week 1 again": {"season_type": "post", "week": 1},
    "postseason, week 19": {"season_type": "post", "week": 19},
    "postseason, week 0": {"season_type": "post", "week": 0},
    "offseason, week 0": {"season_type": "off", "week": 0},
    "offseason, week 1": {"season_type": "off", "week": 1},
    "week 19 of the season": {"season_type": "regular", "week": 19},
}


@pytest.fixture
def sleeper() -> FakeSleeper:
    """The standard fake Sleeper, where no league has been renewed for 2027 yet."""
    fake = standard_sleeper()
    fake.routes[LEAGUES_2027] = []
    return fake


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(
        sleeper_username="test_manager",
        cache_dir=tmp_path / "cache",
        data_dir=tmp_path / "data",
        push_key=PushKey.generate().setting(),
    )


@pytest.fixture
def games(monkeypatch: pytest.MonkeyPatch) -> dict[int, Schedule]:
    """The schedules that are out, by season: 2026's 18 weeks, played. The rest are empty."""
    out = {
        2026: Schedule([game(week, "KC", "DAL", season=2026, played=True) for week in range(1, 19)])
    }

    def schedule(season: int, _cache_dir: Path, _cache: object) -> Schedule:
        return out.get(season, Schedule([]))

    def statistics(seasons: list[int], _cache_dir: Path, _cache: object) -> Dataset:
        raise NflverseError(f"Could not load the nflverse data: 404 for {seasons[-1]}")

    monkeypatch.setattr(cli, "load_schedule", schedule)
    monkeypatch.setattr(cli, "load_dataset", statistics)
    monkeypatch.setattr(command, "load_schedule", schedule)
    monkeypatch.setattr(command, "load_dataset", statistics)
    return out


def schedule_2027() -> Schedule:
    """2027's games, none played, the first on Thursday 9 September at 8:20 PM."""
    first = datetime(2027, 9, 9, 20, 20, tzinfo=PENNSYLVANIA)
    return Schedule(
        [
            game(week, "KC", "DAL", season=2027, kickoff=first + timedelta(weeks=week - 1))
            for week in range(1, 19)
        ]
    )


def says(sleeper: FakeSleeper, **fields: object) -> None:
    """What Sleeper says of the calendar from now on, its display week with its week."""
    if "week" in fields:
        fields = {"leg": fields["week"], "display_week": fields["week"]} | fields
    sleeper.routes["/state/nfl"] |= fields


def run(
    argv: list[str],
    sleeper: FakeSleeper,
    settings: Settings,
    capsys: pytest.CaptureFixture[str],
) -> tuple[int, str, str]:
    """A command's exit status, and what it printed and said was wrong."""
    code = main(argv, settings=settings, client=sleeper.client())
    captured = capsys.readouterr()
    return code, captured.out, captured.err


@pytest.mark.usefixtures("games")
@pytest.mark.parametrize("argv", WEEKLY, ids=NAMES)
@pytest.mark.parametrize("state", AFTER.values(), ids=AFTER.keys())
def test_every_weekly_command_says_the_season_is_over(
    sleeper: FakeSleeper,
    settings: Settings,
    capsys: pytest.CaptureFixture[str],
    state: dict[str, object],
    argv: list[str],
) -> None:
    says(sleeper, **state)

    assert run(argv, sleeper, settings, capsys) == (1, "", OVER)


@pytest.mark.usefixtures("games")
@pytest.mark.parametrize("argv", WEEKLY, ids=NAMES)
@pytest.mark.parametrize("season_type", ["post", "off"])
def test_every_weekly_command_names_the_last_season_once_the_leagues_are_2027_s(
    sleeper: FakeSleeper,
    settings: Settings,
    capsys: pytest.CaptureFixture[str],
    season_type: str,
    argv: list[str],
) -> None:
    """With no league of 2027 yet. Only the commands that go on for a dynasty league look for
    one, because it would be read in place of its 2026 league."""
    says(sleeper, season_type=season_type, week=0, league_season="2027")

    assert run(argv, sleeper, settings, capsys) == (1, "", UNTIL_2027)
    assert (LEAGUES_2027 in sleeper.requests) is (argv[0] in cli.COUNT_LATER)


@pytest.mark.usefixtures("games")
@pytest.mark.parametrize("argv", WITH_WEEK, ids=[argv[0] for argv in WITH_WEEK])
@pytest.mark.parametrize("more", [["--week", "1"], ["--week", "17"], ["--season", "2026"]])
def test_no_week_of_the_season_over_is_shown_as_ahead(
    sleeper: FakeSleeper,
    settings: Settings,
    capsys: pytest.CaptureFixture[str],
    argv: list[str],
    more: list[str],
) -> None:
    says(sleeper, season_type="post", week=1)

    # Everything but the league of the trade is settled before the calendar is looked at.
    league = ["--league", LEAGUE_ID] if argv[0] == "trade" else []
    assert run([*argv, *league, *more], sleeper, settings, capsys) == (1, "", OVER)


@pytest.mark.usefixtures("games")
def test_a_season_and_a_week_asked_for_together_are_over_too(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    says(sleeper, season_type="off", week=0, league_season="2027")
    sleeper.routes[f"/user/{USER_ID}/leagues/nfl/2025"] = [league_json(season="2025")]

    asked = ["values", "--season", "2026", "--week", "3"]
    assert run(asked, sleeper, settings, capsys) == (1, "", UNTIL_2027)

    code, _, err = run(["values", "--season", "2025"], sleeper, settings, capsys)
    assert code == 1
    assert err == (
        "error: the 2025 season is over. Each lineup is read as it is set now, so a season "
        "that is over cannot be looked at. `sportstools review --season 2025` grades the "
        "lineups you set in it.\n"
    )


@pytest.mark.usefixtures("games")
@pytest.mark.parametrize("state", [{"season_type": "post"}, {"league_season": "2027"}])
def test_the_next_season_asked_for_before_its_schedule_is_out_has_no_week_yet(
    sleeper: FakeSleeper,
    settings: Settings,
    capsys: pytest.CaptureFixture[str],
    state: dict[str, object],
) -> None:
    """With a league renewed for 2027 already. No other week is offered, as none has games."""
    sleeper.routes[LEAGUES_2027] = [league_json(season="2027")]
    says(sleeper, **({"season_type": "off", "week": 0} | state))

    for argv in (["values", "--season", "2027"], ["values", "--season", "2027", "--week", "3"]):
        week = argv[-1] if "--week" in argv else "1"
        assert run(argv, sleeper, settings, capsys) == (
            1,
            "",
            f"error: the schedule has no regular-season games in week {week} of 2027.\n",
        )


def test_a_failed_download_of_the_next_schedule_does_not_hide_that_the_season_is_over(
    sleeper: FakeSleeper,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    def fail(season: int, _cache_dir: Path, _cache: object) -> Schedule:
        raise NflverseError(f"Could not load nflverse's schedule: {season}")

    monkeypatch.setattr(cli, "load_schedule", fail)
    says(sleeper, season_type="off", week=0, league_season="2027")

    assert run(["start-sit"], sleeper, settings, capsys) == (
        1,
        "",
        "error: the 2026 regular season is over, and the 2027 schedule cannot be read now, so "
        f"there is no week to look at. {REVIEW}",
    )


@pytest.mark.parametrize("argv", WEEKLY, ids=NAMES)
@pytest.mark.parametrize(
    "state",
    [
        {"season_type": "off", "week": 0, "league_season": "2027"},
        {"season_type": "pre", "week": 2, "season": "2027", "league_season": "2027"},
    ],
    ids=["offseason", "preseason"],
)
def test_before_a_season_with_no_league_of_yours_the_last_one_is_named(  # noqa: PLR0913, PLR0917 - its fixtures
    sleeper: FakeSleeper,
    settings: Settings,
    games: dict[int, Schedule],
    capsys: pytest.CaptureFixture[str],
    state: dict[str, object],
    argv: list[str],
) -> None:
    games[2027] = schedule_2027()
    sleeper.routes[LEAGUES_2027] = []
    says(sleeper, **state)

    assert run(argv, sleeper, settings, capsys) == (
        1,
        "",
        "error: the 2026 season is over, and Test Manager has no NFL leagues in 2027 yet. "
        f"{REVIEW}",
    )


def test_a_season_past_the_next_with_no_league_of_yours_is_not_called_over(
    sleeper: FakeSleeper,
    settings: Settings,
    games: dict[int, Schedule],
    capsys: pytest.CaptureFixture[str],
) -> None:
    games[2027] = schedule_2027()
    sleeper.routes[f"/user/{USER_ID}/leagues/nfl/2028"] = []
    says(sleeper, season_type="pre", week=2, season="2027", league_season="2027")

    assert run(["values", "--season", "2028"], sleeper, settings, capsys) == (
        0,
        "Test Manager has no NFL leagues in 2028.\n",
        "",
    )


def new_season(sleeper: FakeSleeper, games: dict[int, Schedule]) -> Dataset:
    """The same league in 2027, whose schedule is out, with 2026's results behind it."""
    games[2027] = schedule_2027()
    sleeper.routes[LEAGUES_2027] = [league_json(season="2027")]
    played = standard_dataset()
    return replace(played, schedule=Schedule([*played.schedule.games, *games[2027].games]))


@pytest.mark.parametrize(
    "state",
    [
        {"season_type": "off", "week": 0, "league_season": "2027"},
        {"season_type": "off", "week": 19, "season": "2027", "league_season": "2027"},
        {"season_type": "pre", "week": 2, "season": "2027", "league_season": "2027"},
    ],
    ids=["leagues moved on", "offseason of its own", "preseason"],
)
def test_before_a_season_begins_its_week_1_is_looked_at(  # noqa: PLR0913, PLR0917 - its fixtures
    sleeper: FakeSleeper,
    settings: Settings,
    games: dict[int, Schedule],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    state: dict[str, object],
) -> None:
    dataset = new_season(sleeper, games)
    loaded: list[list[int]] = []

    def statistics(seasons: list[int], _cache_dir: Path, _cache: object) -> Dataset:
        loaded.append(seasons)
        return dataset

    monkeypatch.setattr(cli, "load_dataset", statistics)
    says(sleeper, **state)

    code, out, err = run(["projections"], sleeper, settings, capsys)
    assert (code, err) == (0, "")
    assert out.startswith("Synthetic League (2027), week 1: Synthetic Squad\n")
    assert loaded == [[2026, 2027]]
    # A later week can be asked for, and nothing says week 1 is over in the preseason's week 2.
    code, out, _ = run(["projections", "--week", "3"], sleeper, settings, capsys)
    assert code == 0
    assert out.startswith("Synthetic League (2027), week 3: Synthetic Squad\n")

    # The season before is over, though Sleeper may still give it as its own.
    code, _, err = run(["projections", "--season", "2026"], sleeper, settings, capsys)
    assert code == 1
    assert err == (
        "error: the 2026 season is over. Each lineup is read as it is set now, so only the "
        f"2027 season can be looked at. {REVIEW}"
    )


def test_a_week_of_the_season_is_2026_s_even_once_the_leagues_are_2027_s(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    """When Sleeper's leagues move on is not documented: it could be before week 18 is over."""
    says(sleeper, league_season="2027")

    code = main(
        ["projections"], settings=settings, client=sleeper.client(), dataset=standard_dataset()
    )

    assert code == 0
    assert capsys.readouterr().out.startswith("Synthetic League (2026), week 15: Synthetic Squad\n")


def test_another_week_is_offered_only_where_one_would_work(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    """The synthetic schedule ends with week 15."""

    def said(*argv: str) -> str:
        code = main(
            list(argv), settings=settings, client=sleeper.client(), dataset=standard_dataset()
        )
        assert code == 1
        return capsys.readouterr().err

    for name in ("projections", "alerts"):
        assert said(name, "--week", "16") == (
            "error: the schedule has no regular-season games in week 16 of 2026. Pass --week "
            "to choose another.\n"
        )
        # No week of 2027 has games, so there is none to choose.
        sleeper.routes[LEAGUES_2027] = [league_json(season="2027")]
        assert said(name, "--season", "2027") == (
            "error: the schedule has no regular-season games in week 1 of 2027.\n"
        )


def test_a_week_without_games_offers_another_only_while_one_is_left(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    """Weeks 1 to 15 have games, and it is week 16: the weeks that are over are no choice."""
    set_week(sleeper, 16)
    played = standard_dataset()
    with_18 = Schedule([*played.schedule.games, game(18, "KC", "DAL")])
    none_there = "error: the schedule has no regular-season games in week 16 of 2026."

    def said(name: str, dataset: Dataset) -> str:
        assert main([name], settings=settings, client=sleeper.client(), dataset=dataset) == 1
        return capsys.readouterr().err

    for name in ("projections", "alerts", "playoffs", "digest"):
        assert said(name, played) == f"{none_there}\n"
        # The last two take no --week.
        hint = "" if name in {"playoffs", "digest"} else " Pass --week to choose another."
        assert said(name, replace(played, schedule=with_18)) == f"{none_there}{hint}\n"


def test_in_the_regular_season_no_schedule_is_read_apart(
    sleeper: FakeSleeper,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    def fail(season: int, _cache_dir: Path, _cache: object) -> Schedule:
        raise NflverseError(f"Could not load nflverse's schedule: {season}")

    monkeypatch.setattr(cli, "load_schedule", fail)
    monkeypatch.setattr(cli, "load_dataset", lambda *_: standard_dataset())

    code, out, err = run(["alerts"], sleeper, settings, capsys)
    assert (code, err) == (0, "")
    assert out.startswith("Lineup alerts for week 15 of 2026")

    # `lineup` gives the week Sleeper shows, which can be ahead of the week it is.
    sleeper.routes["/state/nfl"] |= {"display_week": 16}
    _, out, _ = run(["lineup"], sleeper, settings, capsys)
    assert out.startswith("Week 16 of the 2026 season\n")


@pytest.mark.usefixtures("games")
@pytest.mark.parametrize("state", AFTER.values(), ids=AFTER.keys())
def test_lineup_says_the_season_is_over_and_shows_each_team(
    sleeper: FakeSleeper,
    settings: Settings,
    capsys: pytest.CaptureFixture[str],
    state: dict[str, object],
) -> None:
    says(sleeper, **state)

    code, out, _ = run(["lineup"], sleeper, settings, capsys)

    assert code == 0
    assert out.startswith(
        "The 2026 regular season is over\n\nSynthetic League (2026): Synthetic Squad, 8-5-1\n"
    )


def test_lineup_before_a_season_begins_names_its_week_1(
    sleeper: FakeSleeper,
    settings: Settings,
    games: dict[int, Schedule],
    capsys: pytest.CaptureFixture[str],
) -> None:
    new_season(sleeper, games)
    says(sleeper, season_type="pre", week=2, season="2027", league_season="2027")

    _, out, _ = run(["lineup"], sleeper, settings, capsys)

    assert out.startswith("Week 1 of the 2027 season\n")


def test_lineup_needs_no_schedule(
    sleeper: FakeSleeper,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    def fail(season: int, _cache_dir: Path, _cache: object) -> Schedule:
        raise NflverseError(f"Could not load nflverse's schedule: {season}")

    monkeypatch.setattr(cli, "load_schedule", fail)
    says(sleeper, season_type="off", week=0)

    code, out, _ = run(["lineup"], sleeper, settings, capsys)

    assert code == 0
    assert out.startswith("The NFL is between seasons\n\nSynthetic League (2026)")


@pytest.mark.parametrize("name", ["alerts", "digest"])
def test_a_watch_says_one_line_through_the_offseason_and_then_waits_for_week_1(  # noqa: PLR0913, PLR0917 - its fixtures
    sleeper: FakeSleeper,
    settings: Settings,
    games: dict[int, Schedule],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    name: str,
) -> None:
    """Three days of each part of the year: the week is read every 30 minutes, each line is
    said once, and nothing of a league is read or sent."""
    parts: list[Callable[[], None]] = [
        lambda: says(sleeper, season_type="post", week=1),
        lambda: says(sleeper, season_type="off", week=0),
        lambda: says(sleeper, league_season="2027"),
        lambda: games.update({2027: schedule_2027()}),
        lambda: says(sleeper, season_type="pre", week=2, season="2027"),
    ]
    start = datetime(2027, 1, 12, 12, tzinfo=PENNSYLVANIA)
    part = timedelta(days=3)
    clock = Clock(start, start + part * len(parts) - timedelta(minutes=1))
    waits: list[float] = []
    parts.pop(0)()

    def sleep(seconds: float) -> None:
        nonlocal start
        waits.append(seconds)
        clock.sleep(seconds)
        if clock.now >= start + part:
            start += part
            parts.pop(0)()

    monkeypatch.setattr(cli, "current_time", clock)
    monkeypatch.setattr(cli, "pause", sleep)
    # Sleeper's answers are kept by the test's clock, so each is asked for again when it is
    # due, and the days pass too fast for the real limit on calls a minute.
    client = sleeper.client(
        cache=MemoryCache(clock=lambda: clock().timestamp()), limiter=RateLimiter(1000, 1.0)
    )

    assert main([name, "--watch"], settings=settings, client=client) == 0

    again = "The week is read again every 30 minutes."
    watching = WATCHING_ALERTS if name == "alerts" else WATCHING_DIGEST
    kickoff = "Thu Sep 9, 8:20 PM EDT"
    next_up = (
        f"Next check at Thu Sep 9, 7:20 PM EDT, before the kickoff at {kickoff}."
        if name == "alerts"
        else f"Next digest at Thu Sep 9, 5:20 PM EDT, before the week's first kickoff at {kickoff}."
    )
    assert capsys.readouterr().out.splitlines() == [
        watching,
        f"The 2026 regular season is over, so there is no week left to look at. {again}",
        "The 2026 regular season is over, and there is no week to look at until the 2027 "
        f"schedule is out. {again}",
        next_up,
        "Stopped watching.",
    ]
    assert set(waits) == {30 * 60}
    # Sleeper is asked what week it is once an hour, and nothing else.
    assert set(sleeper.requests) == {"/state/nfl"}
    assert len(sleeper.requests) == 15 * 24


def test_the_commands_that_look_at_a_week_are_all_checked_here() -> None:
    """A new command that reads Sleeper has to say what it does once the season is over."""
    parser = cli.build_parser()
    (actions,) = [
        action for action in parser._actions if isinstance(action, argparse._SubParsersAction)
    ]
    reads_sleeper = {
        name
        for name, found in actions.choices.items()
        if any(option.dest == "season" for option in found._actions)
    }
    assert reads_sleeper == {*NAMES, *cli.NO_WEEK}
