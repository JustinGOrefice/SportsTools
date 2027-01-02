"""`sportstools digest`, with `--send` and `--watch`, against the fake Sleeper, the synthetic
data and a stand-in push service. Nothing here is real league data."""

import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest

from sportstools import cli
from sportstools.cli import main
from sportstools.config import Settings
from sportstools.lineup.alerts import LISTED_COMPLETE, NO_PLAYERS
from sportstools.projections.models import Dataset
from sportstools.projections.sources import BASELINE
from sportstools.promos.models import PENNSYLVANIA
from sportstools.push import command, notify
from sportstools.push.command import AS_SENT, Leagues
from sportstools.push.digest import NOTHING
from sportstools.push.watch import WAITS, WeekGames, wait_tag
from sportstools.push.webpush import PushKey, device_name
from sportstools.services import ALERTS, DIGEST, FOLDER, Recorder
from sportstools.store import FILE_NAME, Store
from tests.fakes import (
    LEAGUE_ID,
    USER_ID,
    FakeSleeper,
    cut_roster_json,
    guillotine_json,
    kicking_off,
    league_json,
    set_week,
    standard_sleeper,
    unscored,
)
from tests.push.test_webpush import decrypt
from tests.test_cli_alerts_watch import KICKOFF, PHONE, TABLET, Clock, PushService
from tests.test_cli_matchups import ATTRIBUTION, FRIDAY, RIVAL_STARTERS, with_rival
from tests.test_cli_playoffs import BRACKET, FINAL, later_weeks

# The made-up league in its final: start the tight end at the empty flex, and the chance to
# win goes from 7% to over 99%, as `matchups` and `playoffs` say.
TITLE = "Week 15: 1 change to make, 1 lineup alert"
LINE = (
    "Synthetic League: 1 change to make (+9.9 points). Chance to win: 7% with your lineup as "
    "set, >99% with the start/sit changes. Chance to win the title: 7%. You are in the final. "
    "1 lineup alert."
)
# The same as a phone is sent it.
SHORT = "Synthetic League: 1 change (+9.9), win 7% → >99%, title 7%, 1 alert"
# What `--send` prints of it under the whole digest, before what came of sending it.
NOTIFICATION = f"{ATTRIBUTION}\n\n{AS_SENT}\n{TITLE}\n{SHORT}\n\n"
# Three hours before week 15's kickoffs, all at 1:00 PM in Pennsylvania on Sunday.
DUE = KICKOFF - timedelta(hours=3)
WATCHING = (
    "Watching for the weekly digest. Each week's is sent 3 hours before its first kickoff to "
    "each device with notifications turned on. Stop with Ctrl+C."
)
HEADING = (
    "The week 15 digest at Sun Dec 20, 10:00 AM EST, before the first kickoff at Sun Dec 20, "
    "1:00 PM EST"
)


@pytest.fixture
def sleeper() -> FakeSleeper:
    """The made-up league in its playoffs: a rival with a lineup and a roster, and a final."""
    fake = standard_sleeper()
    with_rival(fake)
    fake.routes["/league/800000000000000001/rosters"][1] |= {
        "starters": RIVAL_STARTERS,
        "players": RIVAL_STARTERS,
    }
    fake.routes[BRACKET] = FINAL
    return fake


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    # The figures these tests check were worked out with the baseline's projections.
    return Settings(
        sleeper_username="test_manager",
        cache_dir=tmp_path / "cache",
        data_dir=tmp_path / "data",
        push_key=PushKey.generate().setting(),
        projection_source=BASELINE,
    )


@pytest.fixture
def push_service(monkeypatch: pytest.MonkeyPatch) -> PushService:
    service = PushService()
    monkeypatch.setattr(notify, "open_http", service.client)
    return service


@pytest.fixture(autouse=True)
def friday(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cli, "current_time", lambda: FRIDAY)


def store(settings: Settings) -> Store:
    assert settings.data_dir is not None
    return Store(settings.data_dir / FILE_NAME)


def run(sleeper: FakeSleeper, settings: Settings, *argv: str) -> int:
    return main(
        ["digest", *argv], settings=settings, client=sleeper.client(), dataset=later_weeks()
    )


def test_the_digest_gives_each_league_s_week_in_a_line(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    code = run(sleeper, settings)
    assert code == 0

    # The league without a team of yours is left out.
    assert capsys.readouterr() == (f"{TITLE}\n{LINE}\n\n{ATTRIBUTION}\n", "")


def test_send_sends_it_once_now_to_each_device(
    sleeper: FakeSleeper,
    settings: Settings,
    push_service: PushService,
    capsys: pytest.CaptureFixture[str],
) -> None:
    store(settings).save_device(PHONE, FRIDAY)

    code = run(sleeper, settings, "--send")

    assert code == 0

    # The whole digest as ever, then the notification as it went.
    assert capsys.readouterr().out == f"{TITLE}\n{LINE}\n\n{NOTIFICATION}Sent to 1 device.\n"
    assert AS_SENT == "The notification, as a phone is sent it:"
    (request,) = push_service.requests
    assert request.headers["Urgency"] == "normal"
    # It lasts until the week's last kickoff, on Sunday at 18:00 UTC, two days and six hours on.
    assert request.headers["TTL"] == str(54 * 60 * 60)
    assert json.loads(decrypt(request.content)) == {
        "title": TITLE,
        "body": SHORT,
        "url": "/#/digest?week=15",
        "tag": "digest-2026-15",
    }
    # Sent by hand, it is not kept as sent, so the watch still sends its own.
    assert store(settings).sent_at("digest-2026-15") is None


def test_send_holds_it_the_true_time_to_a_kickoff_after_the_clocks_go_back(
    sleeper: FakeSleeper,
    settings: Settings,
    push_service: PushService,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Noon on Saturday 31 October 2026 in Pennsylvania, on a clock in UTC as on a server, and
    # Monday night's kickoff in Eastern time, as a schedule just downloaded gives it.
    saturday = datetime(2026, 10, 31, 16, tzinfo=UTC)
    monday = datetime(2026, 11, 2, 20, 15, tzinfo=PENNSYLVANIA)
    monkeypatch.setattr(cli, "current_time", lambda: saturday)
    store(settings).save_device(PHONE, saturday)

    code = main(
        ["digest", "--send"],
        settings=settings,
        client=sleeper.client(),
        dataset=kicking_off(later_weeks(), 15, monday),
    )

    assert code == 0
    (request,) = push_service.requests
    # 57 hours and 15 minutes, with the hour that comes twice on Sunday.
    assert request.headers["TTL"] == "206100"


def test_send_says_when_nothing_was_sent(
    sleeper: FakeSleeper,
    settings: Settings,
    push_service: PushService,
    capsys: pytest.CaptureFixture[str],
) -> None:
    code = run(sleeper, settings, "--send")
    assert code == 1
    assert capsys.readouterr().out.endswith(
        "\n\nNot sent: no device has notifications turned on. Turn them on under Settings in "
        "the web app, on each device.\n"
    )

    keyless = replace(settings, push_key=None)
    code = run(sleeper, keyless, "--send")
    assert code == 1
    assert capsys.readouterr().out.endswith("\n\nNot sent: no key for notifications is set.\n")

    broken = replace(settings, push_key="not a key")
    code = run(sleeper, broken, "--send")
    assert code == 2
    assert capsys.readouterr().err == (
        "error: SPORTSTOOLS_PUSH_KEY is not a key that `sportstools push-key` makes. Make a new "
        "one with it.\n"
    )
    assert push_service.requests == []


def test_send_says_when_the_devices_cannot_be_read(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    path = store(settings).path
    path.parent.mkdir(parents=True)
    path.write_bytes(b"not a database")

    code = run(sleeper, settings, "--send")

    assert code == 1

    assert capsys.readouterr().err.startswith("error: the store at ")


def test_send_sends_nothing_to_a_device_whose_push_service_asked_to_wait(
    sleeper: FakeSleeper,
    settings: Settings,
    push_service: PushService,
    capsys: pytest.CaptureFixture[str],
) -> None:
    store(settings).save_device(PHONE, FRIDAY)
    store(settings).save_device(TABLET, FRIDAY + timedelta(minutes=1))
    # The tablet's push service asked a watch to wait an hour, from 7:00 AM.
    tablet = device_name(TABLET.endpoint)
    store(settings).save_sent(wait_tag(tablet, FRIDAY + timedelta(hours=1)), FRIDAY)

    code = run(sleeper, settings, "--send")

    assert code == 0
    assert capsys.readouterr().out.endswith(
        f"{NOTIFICATION}Sent to 1 of 2 devices. Not sent to 1: its push service asked to wait, "
        "and the wait ends at Fri Dec 18, 8:00 AM EST.\n"
    )
    assert [str(request.url) for request in push_service.requests] == [PHONE.endpoint]


def test_a_wait_send_is_given_is_kept_so_the_watch_keeps_to_it(
    sleeper: FakeSleeper,
    settings: Settings,
    push_service: PushService,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    store(settings).save_device(PHONE, FRIDAY)
    # On Friday at 7:00 AM, the phone's push service asks to wait three days.
    push_service.answers = {
        PHONE.endpoint: [httpx.Response(429, headers={"Retry-After": "259200"})]
    }

    code = run(sleeper, settings, "--send")

    assert code == 1
    assert capsys.readouterr().out.endswith(
        f"{NOTIFICATION}Not sent: its push service answered HTTP 429, which is taking no more "
        "notifications for now. Nothing more is sent to 1 device until Mon Dec 21, 7:00 AM EST, "
        "as its push service asked.\n"
    )
    phone = device_name(PHONE.endpoint)
    assert store(settings).sent_tags(WAITS) == [wait_tag(phone, FRIDAY + timedelta(days=3))]

    # So the watch sends the phone nothing on Sunday, the digest included.
    code = watch(sleeper, settings, monkeypatch)

    assert code == 0
    assert (
        f"{HEADING}:\n{TITLE}\n{SHORT}\n"
        "Not sent to 1 device, since its push service asked to wait past the first kickoff.\n"
    ) in capsys.readouterr().out
    assert len(push_service.requests) == 1


def test_send_s_help_says_a_device_that_waits_is_left_out(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(SystemExit):
        main(["digest", "--help"])

    out = " ".join(capsys.readouterr().out.split())
    assert (
        "also send it now, as a short notification, to each device with notifications turned on "
        "in the web app, but not to one whose push service asked to wait"
    ) in out


def test_with_no_team_in_any_league_there_is_no_digest(
    sleeper: FakeSleeper,
    settings: Settings,
    push_service: PushService,
    capsys: pytest.CaptureFixture[str],
) -> None:
    code = run(sleeper, settings, "--league", "Commissioner", "--send")
    assert code == 0

    assert capsys.readouterr().out == f"{NOTHING}\n"
    assert push_service.requests == []


def test_with_no_game_for_your_team_in_the_playoffs_there_is_no_digest(
    sleeper: FakeSleeper,
    settings: Settings,
    push_service: PushService,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # Sleeper pairs the rival and not you, as for a team that is out or on a bye.
    sleeper.routes[f"/league/{LEAGUE_ID}/matchups/15"][0]["matchup_id"] = None
    store(settings).save_device(PHONE, FRIDAY)

    code = run(sleeper, settings, "--send")

    # Start/sit gives no calls, only the reason, so the lineup decides nothing.
    assert code == 0
    assert capsys.readouterr().out == f"{NOTHING}\n"
    assert push_service.requests == []


def test_once_the_league_s_season_is_over_there_is_no_digest(
    sleeper: FakeSleeper,
    settings: Settings,
    push_service: PushService,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # Four teams play two playoff rounds from week 13, so the final was in week 14.
    over = league_json(settings={"playoff_week_start": 13, "playoff_teams": 4})
    sleeper.routes[f"/user/{USER_ID}/leagues/nfl/2026"][0] = over
    # The title chances read the rounds already played, which pair nobody here.
    for week in (13, 14):
        sleeper.routes[f"/league/{LEAGUE_ID}/matchups/{week}"] = []
    store(settings).save_device(PHONE, FRIDAY)

    code = run(sleeper, settings, "--send")

    assert code == 0
    assert capsys.readouterr().out == f"{NOTHING}\n"
    assert push_service.requests == []


def add_league(sleeper: FakeSleeper, status: str) -> None:
    """Give the user a second league, Sleeper listing it with `status`, where no team has a
    player."""
    other = "800000000000000077"
    found = league_json(league_id=other, name="Empty League", status=status)
    sleeper.routes[f"/user/{USER_ID}/leagues/nfl/2026"].append(found)
    sleeper.routes[f"/league/{other}"] = found
    sleeper.routes[f"/league/{other}/users"] = sleeper.routes[f"/league/{LEAGUE_ID}/users"]
    sleeper.routes[f"/league/{other}/rosters"] = [
        cut_roster_json(1, USER_ID) | {"league_id": other},
        cut_roster_json(2) | {"league_id": other},
    ]
    sleeper.routes[f"/league/{other}/matchups/15"] = []
    sleeper.routes[f"/league/{other}/winners_bracket"] = []


def test_a_finished_league_with_an_empty_team_is_left_out_of_the_notification(
    sleeper: FakeSleeper,
    settings: Settings,
    push_service: PushService,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Sleeper can show a team without players once its league is over (#396)."""
    add_league(sleeper, "complete")
    store(settings).save_device(PHONE, FRIDAY)

    assert run(sleeper, settings, "--send") == 0

    whole, short = capsys.readouterr().out.split(AS_SENT)
    assert f"Empty League: {LISTED_COMPLETE}\n" in whole
    assert short.startswith(f"\n{TITLE}\n{SHORT}\n")
    assert "Empty League" not in short
    assert len(push_service.requests) == 1


def test_an_empty_team_in_a_league_still_to_be_played_keeps_its_line(
    sleeper: FakeSleeper,
    settings: Settings,
    push_service: PushService,
    capsys: pytest.CaptureFixture[str],
) -> None:
    add_league(sleeper, "pre_draft")
    store(settings).save_device(PHONE, FRIDAY)

    assert run(sleeper, settings, "--send") == 0

    whole, short = capsys.readouterr().out.split(AS_SENT)
    assert f"Empty League: {NO_PLAYERS}\n" in whole
    assert "Empty League: no players\n" in short
    assert len(push_service.requests) == 1


def test_with_an_empty_team_in_a_finished_league_alone_there_is_no_digest(
    sleeper: FakeSleeper,
    settings: Settings,
    push_service: PushService,
    capsys: pytest.CaptureFixture[str],
) -> None:
    add_league(sleeper, "complete")
    store(settings).save_device(PHONE, FRIDAY)

    code = run(sleeper, settings, "--league", "Empty League", "--send")

    assert code == 0
    assert capsys.readouterr().out == f"{NOTHING}\n"
    assert push_service.requests == []


def test_the_digest_looks_at_the_week_it_is(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    set_week(sleeper, 18)

    code = run(sleeper, settings)

    assert code == 1

    # It has no --week to pass.
    assert capsys.readouterr().err == (
        "error: the schedule has no regular-season games in week 18 of 2026.\n"
    )
    with pytest.raises(SystemExit):
        cli.build_parser().parse_args(["digest", "--week", "16"])
    with pytest.raises(SystemExit):
        cli.build_parser().parse_args(["digest", "--send", "--watch"])


def watch(
    sleeper: FakeSleeper,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    start: datetime = KICKOFF - timedelta(hours=4),
    until: datetime = KICKOFF,
) -> int:
    clock = Clock(start, until)
    monkeypatch.setattr(cli, "current_time", clock)
    monkeypatch.setattr(cli, "pause", clock.sleep)
    return main(
        ["digest", "--watch"], settings=settings, client=sleeper.client(), dataset=later_weeks()
    )


def test_the_watch_sends_it_before_the_first_kickoff_and_never_twice(
    sleeper: FakeSleeper,
    settings: Settings,
    push_service: PushService,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    store(settings).save_device(PHONE, FRIDAY)

    code = watch(sleeper, settings, monkeypatch)

    assert code == 0

    assert capsys.readouterr().out == (
        f"{WATCHING}\n"
        "Next digest at Sun Dec 20, 10:00 AM EST, before the week's first kickoff at Sun Dec 20, "
        "1:00 PM EST.\n"
        # What went to the phone, not the whole digest.
        f"{HEADING}:\n{TITLE}\n{SHORT}\nSent to 1 device.\n"
        "The week 15 digest was sent at Sun Dec 20, 10:00 AM EST. The week is read again every "
        "30 minutes.\n"
        "Stopped watching.\n"
    )
    (request,) = push_service.requests
    assert request.headers["Urgency"] == "normal"
    # Every game of the week kicks off at 1:00 PM, so it lasts the three hours till then.
    assert request.headers["TTL"] == str(3 * 60 * 60)
    assert json.loads(decrypt(request.content))["tag"] == "digest-2026-15"
    assert store(settings).sent_at("digest-2026-15") == DUE

    # Started again, as a deploy does, it sends nothing more.
    code = watch(sleeper, settings, monkeypatch)
    assert code == 0

    assert f"{HEADING}:" not in capsys.readouterr().out
    assert len(push_service.requests) == 1


def test_the_watch_sends_a_device_whose_push_service_failed_it_again_alone(
    sleeper: FakeSleeper,
    settings: Settings,
    push_service: PushService,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    store(settings).save_device(PHONE, FRIDAY)
    store(settings).save_device(TABLET, FRIDAY + timedelta(minutes=1))
    # The tablet's push service cannot take it at 10:00.
    push_service.failures = {TABLET.endpoint: 1}

    code = watch(sleeper, settings, monkeypatch)

    assert code == 0
    out = capsys.readouterr().out
    assert (
        f"{HEADING}:\n{TITLE}\n{SHORT}\n"
        "Sent to 1 of 2 devices. Not sent to 1: its push service answered HTTP 500. Tried again "
        "for 1 device in 5 minutes.\n"
        "Next copy of the digest, for 1 device whose push service could not take it, at Sun Dec "
        "20, 10:05 AM EST, before the week's first kickoff at Sun Dec 20, 1:00 PM EST.\n"
        "The week 15 digest at Sun Dec 20, 10:05 AM EST, before the first kickoff at Sun Dec 20, "
        "1:00 PM EST, again, for 1 device whose push service could not take it:\n"
        f"{TITLE}\n{SHORT}\nSent to 1 device.\n"
    ) in out
    phone = [request for request in push_service.requests if str(request.url) == PHONE.endpoint]
    tablet = [request for request in push_service.requests if str(request.url) == TABLET.endpoint]
    assert len(phone) == 1
    # The same digest, held until the kickoff, 5 minutes less long.
    assert [request.headers["TTL"] for request in tablet] == ["10800", "10500"]
    assert [json.loads(decrypt(request.content))["tag"] for request in tablet] == [
        "digest-2026-15",
        "digest-2026-15",
    ]
    assert store(settings).sent_at("digest-2026-15") == DUE
    assert store(settings).sent_tags("digest-2026-15-owed-") == []
    assert "made-up" not in out


def test_the_other_devices_get_theirs_beside_one_that_cannot_be_sent_to(
    sleeper: FakeSleeper,
    settings: Settings,
    push_service: PushService,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # One of the three has an address that cannot be used, as in a damaged store.
    laptop = replace(PHONE, endpoint="https://fcm.googleapis.com/fcm/send/made\tup")
    for minute, device in enumerate([PHONE, laptop, TABLET]):
        store(settings).save_device(device, FRIDAY + timedelta(minutes=minute))

    codes = [watch(sleeper, settings, monkeypatch) for _ in range(2)]

    assert codes == [0, 0]
    out = capsys.readouterr().out
    assert (
        f"{HEADING}:\n{TITLE}\n{SHORT}\n"
        "Sent to 2 devices. 1 device had an address or a key that could not be used, so it is "
        "no longer sent to.\n"
    ) in out
    # One each, over the two runs together.
    assert [str(request.url) for request in push_service.requests] == [
        PHONE.endpoint,
        TABLET.endpoint,
    ]
    assert store(settings).sent_at("digest-2026-15") == DUE
    assert store(settings).devices() == [PHONE, TABLET]


def test_without_a_key_the_watch_prints_the_digest(
    sleeper: FakeSleeper,
    settings: Settings,
    push_service: PushService,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    keyless = replace(settings, push_key=None)

    code = watch(sleeper, keyless, monkeypatch)

    assert code == 0

    out = capsys.readouterr().out
    assert out.startswith(
        "No key for notifications is set, so nothing is sent: each week's digest is only "
        "printed here, as it would be sent. `sportstools push-key` makes one.\n"
        f"{WATCHING}\n"
    )
    assert f"{SHORT}\nNot sent: no key for notifications is set.\n" in out
    assert push_service.requests == []
    assert store(settings).sent_at("digest-2026-15") is None


def test_without_a_key_the_watch_leaves_what_a_device_is_owed_for_the_watch_with_one(
    sleeper: FakeSleeper,
    settings: Settings,
    push_service: PushService,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    store(settings).save_device(PHONE, FRIDAY)
    store(settings).save_device(TABLET, FRIDAY + timedelta(minutes=1))
    # The tablet's push service cannot take it at 10:00, and the watch is stopped at 10:02.
    push_service.failures = {TABLET.endpoint: 1}
    assert watch(sleeper, settings, monkeypatch, until=DUE + timedelta(minutes=2)) == 0
    owed = store(settings).sent_tags("digest-2026-15-owed-")
    assert len(owed) == 1

    # Started again with no key, it prints the digest and sends nothing, as ever, and leaves
    # the store as it is.
    keyless = replace(settings, push_key=None)
    later = DUE + timedelta(minutes=3)
    assert watch(sleeper, keyless, monkeypatch, later, later + timedelta(minutes=10)) == 0
    assert f"{SHORT}\nNot sent: no key for notifications is set.\n" in capsys.readouterr().out
    assert store(settings).sent_tags("digest-2026-15-owed-") == owed

    # So with the key again, before the kickoff, the tablet gets it, alone.
    assert watch(sleeper, settings, monkeypatch, later + timedelta(minutes=20)) == 0
    tablet = [request for request in push_service.requests if str(request.url) == TABLET.endpoint]
    assert len(tablet) == 2
    assert len(push_service.requests) == 3
    assert store(settings).sent_tags("digest-2026-15-owed-") == []


def test_the_watch_follows_the_week_it_is(
    sleeper: FakeSleeper,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    clock = Clock(DUE, KICKOFF)
    monkeypatch.setattr(cli, "current_time", clock)

    code = main(
        ["digest", "--watch", "--season", "2025"], settings=settings, client=sleeper.client()
    )

    assert code == 2
    assert capsys.readouterr().err == (
        "error: --watch follows the week it is, as Sleeper says it, so it takes no --week or "
        "--season.\n"
    )
    assert sleeper.requests == []


def test_without_a_dataset_the_watch_reads_nflverse_s_last_two_seasons(
    sleeper: FakeSleeper, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked: list[tuple[list[int], Path]] = []

    def dataset(seasons: list[int], cache_dir: Path, _cache: object) -> Dataset:
        asked.append((seasons, cache_dir))
        return later_weeks()

    monkeypatch.setattr(command, "load_dataset", dataset)
    leagues = Leagues(settings, "test_manager", None, sleeper.client())
    games = WeekGames(2026, 15, later_weeks().schedule)

    found = leagues.digest(games, datetime(2026, 12, 18, 12, tzinfo=UTC))

    assert found is not None
    assert (found.title, found.body) == (TITLE, SHORT)
    assert asked == [([2025, 2026], settings.cache_dir / "nflverse")]


def test_an_earlier_game_with_no_score_changes_no_digest_the_watch_sends(
    sleeper: FakeSleeper, settings: Settings
) -> None:
    def sent(dataset: Dataset) -> notify.Notification | None:
        leagues = Leagues(settings, "test_manager", None, sleeper.client(), dataset=dataset)
        games = WeekGames(2026, 15, dataset.schedule)
        return leagues.digest(games, datetime(2026, 12, 18, 12, tzinfo=UTC))

    found = sent(unscored(later_weeks(), 14))

    assert found is not None
    assert (found.title, found.body) == (TITLE, SHORT)


def test_the_watch_notifies_each_device_when_the_alerts_watch_has_stopped(
    sleeper: FakeSleeper,
    settings: Settings,
    push_service: PushService,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store(settings).save_device(PHONE, FRIDAY)
    assert settings.data_dir is not None
    stopped = KICKOFF - timedelta(hours=12)
    Recorder(settings.data_dir, ALERTS, lambda: stopped).looked(timedelta(minutes=30), well=True)

    code = watch(sleeper, settings, monkeypatch, until=DUE - timedelta(minutes=1))

    messages = [json.loads(decrypt(request.content)) for request in push_service.requests]
    record = settings.data_dir / FOLDER / f"{DIGEST}.json"
    left = record.exists()
    assert code == 0
    assert [message["title"] for message in messages] == ["A service needs a look"]
    assert messages[0]["body"].startswith("The lineup alerts' watch seems to have stopped: ")
    # Its own record went with Ctrl+C.
    assert left is False


def test_digest_keeps_changes_when_matchups_are_missing(
    sleeper: FakeSleeper,
    settings: Settings,
    push_service: PushService,
    capsys: pytest.CaptureFixture[str],
) -> None:
    store(settings).save_device(PHONE, FRIDAY)
    other = "800000000000000077"
    league = guillotine_json(league_id=other, name="Cut League")
    sleeper.routes[f"/user/{USER_ID}/leagues/nfl/2026"].append(league)
    sleeper.routes[f"/league/{other}"] = league
    for resource in ("users", "rosters"):
        sleeper.routes[f"/league/{other}/{resource}"] = [
            item | {"league_id": other}
            for item in sleeper.routes[f"/league/{LEAGUE_ID}/{resource}"]
        ]
    assert run(sleeper, settings, "--send") == 0
    output = capsys.readouterr().out
    assert LINE in output
    assert SHORT in output
    assert "Cut League: 1 change to make (+9.9 points)" in output
    assert "1 lineup alert" in output
    assert "Chances unavailable" in output
    assert "1 change (+9.9), 1 alert, chances unavailable" in output
