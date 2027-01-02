"""`sportstools alerts --watch` and `sportstools push-key`, against the fake Sleeper, the
synthetic schedule and a stand-in push service. Nothing here is real league data."""

import json
from collections.abc import Callable, Mapping
from dataclasses import replace
from datetime import datetime, timedelta
from functools import partial
from pathlib import Path

import httpx
import pytest

from sportstools import cli, services
from sportstools.cli import main
from sportstools.config import Settings, load_settings
from sportstools.lineup.alerts import GAME_UNREAD_BRIEF
from sportstools.projections.models import Dataset, Schedule
from sportstools.promos.models import PENNSYLVANIA
from sportstools.push import command, notify
from sportstools.push.command import Leagues
from sportstools.push.watch import WeekGames
from sportstools.push.webpush import PUSH_KEY, PushKey, Subscription, decode, device_name
from sportstools.services import ALERTS, BACKUP, CLOSES, FOLDER, Recorder
from sportstools.store import FILE_NAME, Store, StoreError
from sportstools.weekly import PastWeek
from tests.fakes import LEAGUE_ID, FakeSleeper, game, set_week, standard_dataset
from tests.push.test_webpush import RFC_RECEIVER, RFC_SECRET, decrypt

# Every synthetic game in week 15 kicks off at 1:00 PM in Pennsylvania on 20 December 2026.
KICKOFF = datetime(2026, 12, 20, 13, tzinfo=PENNSYLVANIA)
PHONE = Subscription("https://fcm.googleapis.com/fcm/send/made-up-phone", RFC_RECEIVER, RFC_SECRET)
TABLET = Subscription(
    "https://updates.push.services.mozilla.com/wpush/v2/made-up", RFC_RECEIVER, RFC_SECRET
)
# What a store that cannot be used says.
UNUSABLE = "the store at /data could not be used (OperationalError)."

WATCHING = (
    "Watching the lineups. Each round of kickoffs is checked 60 minutes before it, and what "
    "needs fixing is sent to each device with notifications turned on. Stop with Ctrl+C."
)
CHECKED = (
    "Checked at Sun Dec 20, 12:00 PM EST, before the kickoff at Sun Dec 20, 1:00 PM EST: "
    "1 lineup alert before Sun 1:00 PM EST\n"
    "Synthetic League, FLEX: Nobody starts here.\n"
)


class Clock:
    """The time now, which sleeping moves on. Sleeping past `until` stops the watch, as
    Ctrl+C would."""

    def __init__(self, now: datetime, until: datetime) -> None:
        self.now = now
        self.until = until

    def __call__(self) -> datetime:
        return self.now

    def sleep(self, seconds: float) -> None:
        moment = self.now + timedelta(seconds=seconds)
        if moment > self.until:
            raise KeyboardInterrupt
        self.now = moment


class PushService:
    """Stands in for the push service: answers 201, or 500 to the endpoints in `failing`,
    and to those in `failures` as many times as it says first, or to those in `answers`
    each of its answers in turn first, and keeps each request."""

    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []
        self.failing: set[str] = set()
        self.failures: dict[str, int] = {}
        self.answers: dict[str, list[httpx.Response]] = {}

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        endpoint = str(request.url)
        answers = self.answers.get(endpoint)
        if answers:
            return answers.pop(0)
        left = self.failures.get(endpoint, 0)
        if left:
            self.failures[endpoint] = left - 1
            return httpx.Response(500)
        return httpx.Response(500 if endpoint in self.failing else 201)

    def client(self) -> httpx.Client:
        return httpx.Client(transport=httpx.MockTransport(self.handler))


@pytest.fixture
def push_service(monkeypatch: pytest.MonkeyPatch) -> PushService:
    service = PushService()
    monkeypatch.setattr(notify, "open_http", service.client)
    return service


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(
        sleeper_username="test_manager",
        cache_dir=tmp_path / "cache",
        data_dir=tmp_path / "data",
        push_key=PushKey.generate().setting(),
    )


def watch(  # noqa: PLR0913 - the keywords say when the watch runs and on which games
    sleeper: FakeSleeper,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    *argv: str,
    start: datetime = KICKOFF - timedelta(hours=3),
    until: datetime = KICKOFF,
    dataset: Dataset | None = None,
) -> int:
    clock = Clock(start, until)
    monkeypatch.setattr(cli, "current_time", clock)
    monkeypatch.setattr(cli, "pause", clock.sleep)
    client = sleeper.client()
    return main(
        ["alerts", "--watch", *argv],
        settings=settings,
        client=client,
        dataset=dataset or standard_dataset(),
    )


def test_the_watch_sends_the_alerts_to_each_device_before_kickoff(
    sleeper: FakeSleeper,
    settings: Settings,
    push_service: PushService,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert settings.data_dir is not None
    Store(settings.data_dir / FILE_NAME).save_device(PHONE, KICKOFF - timedelta(days=1))

    assert watch(sleeper, settings, monkeypatch) == 0

    assert capsys.readouterr().out == (
        f"{WATCHING}\n"
        "Next check at Sun Dec 20, 12:00 PM EST, before the kickoff at Sun Dec 20, 1:00 PM EST.\n"
        f"{CHECKED}"
        "Sent to 1 device.\n"
        "No round of week 15 is left to check. The week is read again every 30 minutes.\n"
        "Every game of week 15 has kicked off. The week is read again every 30 minutes.\n"
        "Stopped watching.\n"
    )
    (request,) = push_service.requests
    assert str(request.url) == PHONE.endpoint
    # An alert with no game lasts until the week's last kickoff, which is its only one here,
    # an hour after it was sent.
    assert request.headers["TTL"] == "3600"
    # At normal urgency, as every notification goes: a phone saving its battery may show it
    # late, and the push service drops it if the phone has not woken for it by then.
    assert request.headers["Urgency"] == "normal"
    assert json.loads(decrypt(request.content)) == {
        "title": "1 lineup alert before Sun 1:00 PM EST",
        "body": "Synthetic League, FLEX: Nobody starts here.",
        "url": "/#/alerts",
        "tag": f"lineup-2026-15-{int(KICKOFF.timestamp())}",
    }
    # Sleeper was read afresh for the check.
    assert f"/league/{LEAGUE_ID}/rosters" in sleeper.requests


def with_monday_night() -> Dataset:
    """The synthetic games, with a made-up Monday night game as the week's last kickoff."""
    monday = datetime(2026, 12, 21, 20, 15, tzinfo=PENNSYLVANIA)
    standard = standard_dataset()
    games = Schedule([*standard.schedule.games, game(15, "ARI", "SF", kickoff=monday)])
    return replace(standard, schedule=games)


def test_an_alert_with_no_game_is_held_until_the_weeks_last_kickoff(
    sleeper: FakeSleeper,
    settings: Settings,
    push_service: PushService,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert settings.data_dir is not None
    Store(settings.data_dir / FILE_NAME).save_device(PHONE, KICKOFF - timedelta(days=1))
    sleeper.routes["/players/nfl"]["101"]["injury_status"] = "Out"

    code = watch(sleeper, settings, monkeypatch, dataset=with_monday_night())

    assert code == 0
    out = capsys.readouterr().out
    assert (
        "Checked at Sun Dec 20, 12:00 PM EST, before the kickoff at Sun Dec 20, 1:00 PM EST: the "
        "alerts with no game make a notification of their own, of use until the week's last "
        "kickoff at Mon Dec 21, 8:15 PM EST.\n"
        "1 lineup alert for week 15\n"
        "Synthetic League, FLEX: Nobody starts here.\n"
        "Sent to 1 device.\n"
        "1 lineup alert before Sun 1:00 PM EST\n"
        "Synthetic League, QB: Quinn Backer is listed Out.\n"
        "Sent to 1 device.\n"
    ) in out
    no_game, ruled_out = push_service.requests
    # The empty slot is held until Monday night's kickoff, 32 hours and 15 minutes after the
    # check, and the starter ruled out only until Sunday's, an hour after it.
    assert no_game.headers["TTL"] == str(32 * 3600 + 15 * 60)
    assert ruled_out.headers["TTL"] == "3600"
    tags = [json.loads(decrypt(request.content))["tag"] for request in push_service.requests]
    # The first names the time of the check too, an hour before the kickoff.
    sunday = int(KICKOFF.timestamp())
    assert tags == [f"lineup-2026-15-{sunday}-week-{sunday - 3600}", f"lineup-2026-15-{sunday}"]


# After the made-up Monday night game, the week's last kickoff, and that kickoff as a line
# names it.
MONDAY_NIGHT = datetime(2026, 12, 21, 21, tzinfo=PENNSYLVANIA)
MONDAY_8_15 = "Mon Dec 21, 8:15 PM EST"


def test_a_device_turned_on_since_gets_the_alerts_with_no_game_sent_before_alone(
    sleeper: FakeSleeper,
    settings: Settings,
    push_service: PushService,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert settings.data_dir is not None
    store = Store(settings.data_dir / FILE_NAME)
    store.save_device(PHONE, KICKOFF - timedelta(days=1))
    dataset = with_monday_night()
    # Stopped after Sunday's check, which sends the phone the empty slot, as a deploy stops
    # it. The tablet turns notifications on that afternoon.
    first = watch(
        sleeper, settings, monkeypatch, until=KICKOFF - timedelta(minutes=30), dataset=dataset
    )
    store.save_device(TABLET, KICKOFF + timedelta(hours=1))
    capsys.readouterr()

    again = watch(
        sleeper,
        settings,
        monkeypatch,
        start=KICKOFF + timedelta(hours=2),
        until=MONDAY_NIGHT,
        dataset=dataset,
    )

    assert (first, again) == (0, 0)
    assert capsys.readouterr().out == (
        f"{WATCHING}\n"
        "Next check at Mon Dec 21, 7:15 PM EST, before the kickoff at Mon Dec 21, 8:15 PM EST.\n"
        "Checked at Mon Dec 21, 7:15 PM EST, before the kickoff at Mon Dec 21, 8:15 PM EST: the "
        "alerts with no game found earlier this week, for 1 device not known to have had them, "
        "such as one that turned notifications on since:\n"
        "1 lineup alert for week 15\n"
        "Synthetic League, FLEX: Nobody starts here.\n"
        "Sent to 1 device.\n"
        "No round of week 15 is left to check. The week is read again every 30 minutes.\n"
        "Every game of week 15 has kicked off. The week is read again every 30 minutes.\n"
        "Stopped watching.\n"
    )
    # The phone, kept as having had it, gets it once; the tablet, alone, on Monday.
    phone, tablet = push_service.requests
    assert str(phone.url) == PHONE.endpoint
    assert str(tablet.url) == TABLET.endpoint
    # Held until the week's last kickoff, an hour after the check, with a tag for the week.
    assert tablet.headers["TTL"] == "3600"
    assert json.loads(decrypt(tablet.content)) == {
        "title": "1 lineup alert for week 15",
        "body": "Synthetic League, FLEX: Nobody starts here.",
        "url": "/#/alerts",
        "tag": "lineup-2026-15-missed",
    }


def test_a_device_whose_push_service_fails_is_sent_it_alone_at_the_next_try(
    sleeper: FakeSleeper,
    settings: Settings,
    push_service: PushService,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert settings.data_dir is not None
    store = Store(settings.data_dir / FILE_NAME)
    store.save_device(PHONE, KICKOFF - timedelta(days=1))
    store.save_device(TABLET, KICKOFF - timedelta(days=1, minutes=-1))
    # The tablet's push service cannot take the first notification sent to it.
    push_service.failures = {TABLET.endpoint: 1}

    code = watch(sleeper, settings, monkeypatch)

    assert code == 0
    out = capsys.readouterr().out
    assert (
        f"{CHECKED}"
        "Sent to 1 of 2 devices. Not sent to 1: its push service answered HTTP 500. Tried again "
        "for 1 device in 5 minutes.\n"
        "Next check at Sun Dec 20, 12:05 PM EST, before the kickoff at Sun Dec 20, 1:00 PM EST.\n"
        "Checked at Sun Dec 20, 12:05 PM EST, before the kickoff at Sun Dec 20, 1:00 PM EST: "
        "again, for 1 device whose push service could not take it:\n"
        "1 lineup alert before Sun 1:00 PM EST\n"
        "Synthetic League, FLEX: Nobody starts here.\n"
        "Sent to 1 device.\n"
    ) in out
    # No line names a device by its endpoint.
    assert "made-up" not in out
    phone, tablet, again = push_service.requests
    assert [str(request.url) for request in (phone, tablet, again)] == [
        PHONE.endpoint,
        TABLET.endpoint,
        TABLET.endpoint,
    ]
    # The same notification, under the same tag, held until the same kickoff: 55 minutes
    # from 12:05.
    first = json.loads(decrypt(tablet.content))
    assert json.loads(decrypt(again.content)) == first
    assert first["tag"] == f"lineup-2026-15-{int(KICKOFF.timestamp())}"
    assert tablet.headers["TTL"] == "3600"
    assert again.headers["TTL"] == "3300"
    assert store.sent_tags("lineup-2026-15-owed-") == []


def test_a_device_whose_push_service_fails_all_week_is_tried_until_the_weeks_last_kickoff(
    sleeper: FakeSleeper,
    settings: Settings,
    push_service: PushService,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert settings.data_dir is not None
    store = Store(settings.data_dir / FILE_NAME)
    store.save_device(PHONE, KICKOFF - timedelta(days=1))
    store.save_device(TABLET, KICKOFF - timedelta(days=1))
    # The tablet's push service cannot take a notification all week.
    push_service.failing = {TABLET.endpoint}

    code = watch(sleeper, settings, monkeypatch, until=MONDAY_NIGHT, dataset=with_monday_night())

    assert code == 0
    out = capsys.readouterr().out
    slot = "1 lineup alert for week 15\nSynthetic League, FLEX: Nobody starts here.\n"
    again = "again, for 1 device whose push service could not take it:\n"
    busy = "Not sent: its push service answered HTTP 500."
    # Sunday's empty slot reaches the phone alone, and the tablet is sent it every 5 minutes.
    assert (
        f"{slot}Sent to 1 of 2 devices. Not sent to 1: its push service answered HTTP 500. "
        "Tried again for 1 device in 5 minutes.\n"
    ) in out
    # The last try before Sunday's kickoff leaves it for the next try, 5 minutes on, and so
    # does each try after the kickoff, between rounds, before Monday's.
    tries = [
        ("Sun Dec 20, 12:55 PM EST", "Sun Dec 20, 1:00 PM EST"),
        ("Sun Dec 20, 1:00 PM EST", MONDAY_8_15),
        ("Mon Dec 21, 9:00 AM EST", MONDAY_8_15),
    ]
    for moment, kickoff in tries:
        assert (
            f"Checked at {moment}, before the kickoff at {kickoff}: "
            f"{again}{slot}{busy} Tried again for 1 device in 5 minutes.\n"
        ) in out
    # And the last before Monday's, the week's last, says it did not go.
    assert (
        f"Checked at Mon Dec 21, 8:10 PM EST, before the kickoff at {MONDAY_8_15}: "
        f"{again}{slot}{busy} Not sent to 1 device before this kickoff.\n"
    ) in out
    tablet = [request for request in push_service.requests if str(request.url) == TABLET.endpoint]
    # At noon on Sunday, and every 5 minutes after until 8:10 on Monday, 32 hours and 10
    # minutes later.
    assert len(tablet) == 1 + (32 * 60 + 10) // 5
    # Both devices are kept as sent the week's alerts with no game, so neither is caught up,
    # and the tablet is owed nothing once no try is left.
    assert store.sent_tags("lineup-2026-15-device-") == sorted(
        f"lineup-2026-15-device-{device_name(device.endpoint)}" for device in (PHONE, TABLET)
    )
    assert store.sent_tags("lineup-2026-15-owed-") == []


def test_a_device_whose_push_service_refuses_it_for_good_is_not_sent_it_again(
    sleeper: FakeSleeper,
    settings: Settings,
    push_service: PushService,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert settings.data_dir is not None
    store = Store(settings.data_dir / FILE_NAME)
    store.save_device(PHONE, KICKOFF - timedelta(days=1))
    store.save_device(TABLET, KICKOFF - timedelta(days=1, minutes=-1))
    # The tablet's push service refuses every notification, as it would one signed with a
    # key other than the one it subscribed for.
    push_service.answers = {TABLET.endpoint: [httpx.Response(403)] * 20}

    code = watch(sleeper, settings, monkeypatch)

    assert code == 0
    out = capsys.readouterr().out
    assert (
        f"{CHECKED}"
        "Sent to 1 of 2 devices. Not sent to 1: its push service answered HTTP 403, which "
        "refused the service's key: if the key was replaced, turn notifications off and on "
        "again on that device. Not tried again for 1 device, since its push service refused "
        "it.\n"
        "No round of week 15 is left to check. The week is read again every 30 minutes.\n"
    ) in out
    tablet = [request for request in push_service.requests if str(request.url) == TABLET.endpoint]
    assert len(tablet) == 1
    assert store.sent_tags("lineup-2026-15-owed-") == []


def test_a_device_whose_push_service_asks_to_wait_is_sent_it_no_sooner(
    sleeper: FakeSleeper,
    settings: Settings,
    push_service: PushService,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert settings.data_dir is not None
    store = Store(settings.data_dir / FILE_NAME)
    store.save_device(PHONE, KICKOFF - timedelta(days=1))
    store.save_device(TABLET, KICKOFF - timedelta(days=1, minutes=-1))
    # The tablet's push service takes no more for 15 minutes.
    push_service.answers = {TABLET.endpoint: [httpx.Response(429, headers={"Retry-After": "900"})]}

    code = watch(sleeper, settings, monkeypatch)

    assert code == 0
    out = capsys.readouterr().out
    assert (
        f"{CHECKED}"
        "Sent to 1 of 2 devices. Not sent to 1: its push service answered HTTP 429, which is "
        "taking no more notifications for now. Tried again for 1 device at Sun Dec 20, 12:15 PM "
        "EST, as its push service asked.\n"
        "Next check at Sun Dec 20, 12:15 PM EST, before the kickoff at Sun Dec 20, 1:00 PM EST.\n"
        "Checked at Sun Dec 20, 12:15 PM EST, before the kickoff at Sun Dec 20, 1:00 PM EST: "
        "again, for 1 device whose push service could not take it:\n"
        "1 lineup alert before Sun 1:00 PM EST\n"
        "Synthetic League, FLEX: Nobody starts here.\n"
        "Sent to 1 device.\n"
    ) in out
    tablet = [request for request in push_service.requests if str(request.url) == TABLET.endpoint]
    # Held until the kickoff, 45 minutes from 12:15.
    assert [request.headers["TTL"] for request in tablet] == ["3600", "2700"]
    tablet_name = device_name(TABLET.endpoint)
    # For every week, so the digest watch keeps to it too.
    waits = store.sent_tags("push-wait-")
    assert waits == [f"push-wait-{tablet_name}-{int(KICKOFF.timestamp()) - 45 * 60}"]


MATCHUPS = f"/league/{LEAGUE_ID}/matchups/15"
CHECK = KICKOFF - timedelta(hours=1)
# What the check says, and sends, without the week's matchups in the league's playoffs.
UNREAD = f"{CHECKED}Synthetic League: {GAME_UNREAD_BRIEF}\n"
MONDAY_CHECK = f"Mon Dec 21, 7:15 PM EST, before the kickoff at {MONDAY_8_15}"

WatchGiven = Callable[..., str]


@pytest.fixture
def watch_given(
    sleeper: FakeSleeper,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> WatchGiven:
    """Watches from Sunday's check until the week's last kickoff as the service does, reading
    Sleeper afresh for each try, for the phone and the tablet, and gives what it prints. From
    each time in `given` Sleeper gives the week's matchups as they are there, and none where
    that is None."""
    assert settings.data_dir is not None
    store = Store(settings.data_dir / FILE_NAME)
    for device in (PHONE, TABLET):
        store.save_device(device, KICKOFF - timedelta(days=1))

    def watched(given: Mapping[datetime, object], dataset: Dataset | None = None) -> str:
        clock = Clock(CHECK - timedelta(minutes=5), MONDAY_NIGHT)

        def pause(seconds: float) -> None:
            clock.sleep(seconds)
            sides = [sides for at, sides in given.items() if at <= clock.now][-1]
            if sides is None:
                sleeper.routes.pop(MATCHUPS, None)
            else:
                sleeper.routes[MATCHUPS] = sides

        monkeypatch.setattr(cli, "current_time", clock)
        monkeypatch.setattr(cli, "pause", pause)
        monkeypatch.setattr(command, "SleeperClient", sleeper.client)
        code = main(["alerts", "--watch"], settings=settings, dataset=dataset or standard_dataset())
        assert code == 0
        assert store.sent_tags("lineup-2026-15-owed-") == []
        return capsys.readouterr().out

    return watched


def test_a_round_goes_out_at_the_same_try_without_a_league_s_matchups_and_once(
    sleeper: FakeSleeper, push_service: PushService, watch_given: WatchGiven
) -> None:
    sides = sleeper.routes[MATCHUPS]

    out = watch_given({CHECK: None, CHECK + timedelta(minutes=2): sides})

    assert (
        f"{UNREAD}"
        "Sent to 2 devices.\n"
        "No round of week 15 is left to check. The week is read again every 30 minutes.\n"
    ) in out
    bodies = [json.loads(decrypt(request.content))["body"] for request in push_service.requests]
    assert bodies == ["\n".join(UNREAD.splitlines()[1:])] * 2


@pytest.mark.parametrize("missing", [CHECK, KICKOFF], ids=["Sunday", "Monday"])
def test_an_alert_of_a_round_without_the_matchups_is_no_new_one_to_a_round_with_them(
    sleeper: FakeSleeper, push_service: PushService, watch_given: WatchGiven, missing: datetime
) -> None:
    sides = sleeper.routes[MATCHUPS]

    out = watch_given({CHECK: sides, KICKOFF: sides} | {missing: None}, with_monday_night())

    assert (
        f"Sent to 2 devices.\nNext check at {MONDAY_CHECK}.\nChecked at {MONDAY_CHECK}: nothing to "
        "send.\n"
    ) in out
    assert len(push_service.requests) == 2


@pytest.mark.parametrize(
    ("playing", "then"),
    [
        (
            True,
            ": again, for 1 device whose push service could not take it:\n"
            "1 lineup alert before Sun 1:00 PM EST\n"
            "Synthetic League, FLEX: Nobody starts here.\n"
            "Sent to 1 device.\n",
        ),
        (False, ": nothing to send.\n"),
    ],
    ids=["a game", "no game"],
)
def test_a_copy_owed_goes_by_the_matchups_once_sleeper_gives_them(
    sleeper: FakeSleeper,
    push_service: PushService,
    watch_given: WatchGiven,
    playing: bool,
    then: str,
) -> None:
    push_service.failures = {TABLET.endpoint: 1}
    sides = sleeper.routes[MATCHUPS]
    if not playing:
        sides[0]["matchup_id"] = None
        # Another game of the league's, so that its round is paired.
        sides.append({"roster_id": 3, "matchup_id": 1})

    out = watch_given({CHECK: None, CHECK + timedelta(minutes=2): sides})

    assert (
        f"{UNREAD}"
        "Sent to 1 of 2 devices. Not sent to 1: its push service answered HTTP 500. Tried again "
        "for 1 device in 5 minutes.\n"
    ) in out
    kickoff = "before the kickoff at Sun Dec 20, 1:00 PM EST"
    assert f"Checked at Sun Dec 20, 12:05 PM EST, {kickoff}{then}No round of" in out


def test_without_a_key_no_device_is_sent_the_alerts_with_no_game_alone(
    sleeper: FakeSleeper,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert settings.data_dir is not None
    store = Store(settings.data_dir / FILE_NAME)
    store.save_device(PHONE, KICKOFF - timedelta(days=1))
    store.save_device(TABLET, KICKOFF + timedelta(hours=1))
    keyless = replace(settings, push_key=None)

    code = watch(sleeper, keyless, monkeypatch, until=MONDAY_NIGHT, dataset=with_monday_night())

    # Monday's check finds the empty slot Sunday's printed, and, with nothing sent or kept,
    # leaves it there.
    assert code == 0
    out = capsys.readouterr().out
    assert (
        "Checked at Mon Dec 21, 7:15 PM EST, before the kickoff at Mon Dec 21, 8:15 PM EST: "
        "nothing to send.\n"
    ) in out
    assert "to have had them" not in out


def test_a_device_gone_while_the_store_cannot_be_written_gets_each_alert_sent_once(
    sleeper: FakeSleeper,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert settings.data_dir is not None
    store = Store(settings.data_dir / FILE_NAME)
    store.save_device(PHONE, KICKOFF - timedelta(days=1))
    store.save_device(TABLET, KICKOFF - timedelta(days=1, minutes=-1))
    # The tablet's subscription has ended, and the store cannot be written, as on a full
    # disk, so the tablet cannot be taken out of it.
    requests: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(410 if str(request.url) == TABLET.endpoint else 201)

    def client() -> httpx.Client:
        return httpx.Client(transport=httpx.MockTransport(answer))

    def unwritable(*_: object, **__: object) -> None:
        raise StoreError(UNUSABLE)

    monkeypatch.setattr(notify, "open_http", client)
    monkeypatch.setattr(Store, "drop_device", unwritable)
    monkeypatch.setattr(Store, "save_sent", unwritable)
    sleeper.routes["/players/nfl"]["101"]["injury_status"] = "Out"

    assert watch(sleeper, settings, monkeypatch, dataset=with_monday_night()) == 0

    out = capsys.readouterr().out
    gone = (
        "1 device had turned notifications off, but it cannot be taken out now (the store at "
        "/data could not be used (OperationalError)), so the next notification tries to take "
        "it out again."
    )
    # The phone got both, so neither is tried again: each try's alerts with no game would
    # have a tag of their own, and stay on the phone beside the last. The tablet, found gone
    # by the first, is sent nothing more at that check.
    assert (
        "1 lineup alert for week 15\n"
        "Synthetic League, FLEX: Nobody starts here.\n"
        f"Sent to 1 device. {gone}\n"
        "1 lineup alert before Sun 1:00 PM EST\n"
        "Synthetic League, QB: Quinn Backer is listed Out.\n"
        "Sent to 1 device.\n"
        "What was sent cannot be kept (the store at /data could not be used "
        "(OperationalError)), so the watch started again may send it again.\n"
    ) in out
    assert "Tried again" not in out
    assert [str(request.url) for request in requests] == [
        PHONE.endpoint,
        TABLET.endpoint,
        PHONE.endpoint,
    ]


def test_the_other_devices_get_theirs_beside_one_that_cannot_be_sent_to(
    sleeper: FakeSleeper,
    settings: Settings,
    push_service: PushService,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert settings.data_dir is not None
    store = Store(settings.data_dir / FILE_NAME)
    # One of the three has an address that cannot be used, as in a damaged store.
    laptop = replace(PHONE, endpoint="https://fcm.googleapis.com/fcm/send/made\tup")
    for minute, device in enumerate([PHONE, laptop, TABLET]):
        store.save_device(device, KICKOFF - timedelta(days=1) + timedelta(minutes=minute))

    first = watch(sleeper, settings, monkeypatch, until=KICKOFF - timedelta(minutes=50))
    out = capsys.readouterr().out
    again = watch(sleeper, settings, monkeypatch, start=KICKOFF - timedelta(minutes=30))

    assert (first, again) == (0, 0)
    assert (
        f"{CHECKED}Sent to 2 devices. 1 device had an address or a key that could not be used, "
        "so it is no longer sent to.\n"
    ) in out
    # One each, over the two runs together.
    assert [str(request.url) for request in push_service.requests] == [
        PHONE.endpoint,
        TABLET.endpoint,
    ]
    assert store.devices() == [PHONE, TABLET]


def test_a_watch_started_again_before_the_kickoff_does_not_send_the_round_again(
    sleeper: FakeSleeper,
    settings: Settings,
    push_service: PushService,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert settings.data_dir is not None
    Store(settings.data_dir / FILE_NAME).save_device(PHONE, KICKOFF - timedelta(days=1))
    # Stopped after the check, as a deploy stops it, and started again 20 minutes later.
    first = watch(sleeper, settings, monkeypatch, until=KICKOFF - timedelta(minutes=50))
    capsys.readouterr()

    again = watch(sleeper, settings, monkeypatch, start=KICKOFF - timedelta(minutes=30))

    assert (first, again) == (0, 0)
    assert capsys.readouterr().out == (
        f"{WATCHING}\n"
        "No round of week 15 is left to check. The week is read again every 30 minutes.\n"
        "Every game of week 15 has kicked off. The week is read again every 30 minutes.\n"
        "Stopped watching.\n"
    )
    assert len(push_service.requests) == 1


def test_the_watch_takes_a_lead_and_one_league(
    sleeper: FakeSleeper,
    settings: Settings,
    push_service: PushService,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert watch(sleeper, settings, monkeypatch, "--lead", "15", "--league", "Commissioner") == 0

    lines = capsys.readouterr().out.splitlines()
    assert lines[1] == (
        "Next check at Sun Dec 20, 12:45 PM EST, before the kickoff at Sun Dec 20, 1:00 PM EST."
    )
    # The owner has no team in that league, so there is nothing to send.
    assert lines[2] == (
        "Checked at Sun Dec 20, 12:45 PM EST, before the kickoff at Sun Dec 20, 1:00 PM EST: "
        "nothing to send."
    )
    assert "15 minutes before it" in lines[0]
    assert push_service.requests == []


def test_without_a_key_the_watch_prints_what_it_would_send(
    sleeper: FakeSleeper,
    settings: Settings,
    push_service: PushService,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    keyless = Settings(sleeper_username="test_manager", cache_dir=settings.cache_dir)

    assert watch(sleeper, keyless, monkeypatch) == 0

    out = capsys.readouterr().out
    assert out.startswith(
        "No key for notifications is set, so nothing is sent: each check's alerts are only "
        f"printed here. `sportstools push-key` makes one.\n{WATCHING}\n"
    )
    assert f"{CHECKED}Not sent: no key for notifications is set.\n" in out
    assert push_service.requests == []


def test_without_a_key_a_store_that_cannot_be_read_holds_nothing_back(
    sleeper: FakeSleeper,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert settings.data_dir is not None
    settings.data_dir.mkdir(parents=True)
    (settings.data_dir / FILE_NAME).write_text("not a database", encoding="utf-8")
    keyless = replace(settings, push_key=None)

    assert watch(sleeper, keyless, monkeypatch) == 0

    # Nothing could be sent anyway, so the round is checked once, and says why not.
    out = capsys.readouterr().out
    assert f"{CHECKED}Not sent: no key for notifications is set.\n" in out
    assert "cannot be read" not in out
    assert out.count("Checked at") == 1


def test_with_no_device_the_watch_says_where_to_turn_them_on(
    sleeper: FakeSleeper,
    settings: Settings,
    push_service: PushService,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert watch(sleeper, settings, monkeypatch) == 0

    assert (
        f"{CHECKED}Not sent: no device has notifications turned on. Turn them on under "
        "Settings in the web app, on each device.\n"
    ) in capsys.readouterr().out
    # With no store file, as on a computer that never had one, it reads that nothing was
    # sent, and makes none, since nothing reached a device.
    assert settings.data_dir is not None
    assert not (settings.data_dir / FILE_NAME).exists()


@pytest.mark.parametrize(
    ("argv", "overrides", "error"),
    [
        (
            [],
            {"sleeper_username": None},
            "error: no Sleeper username. Pass --username or set SLEEPER_USERNAME in .env.\n",
        ),
        (
            ["--week", "16"],
            {},
            "error: --watch follows the week it is, as Sleeper says it, so it takes no --week "
            "or --season.\n",
        ),
        (
            ["--season", "2025"],
            {},
            "error: --watch follows the week it is, as Sleeper says it, so it takes no --week "
            "or --season.\n",
        ),
        (
            [],
            {"push_key": "not a key"},
            "error: SPORTSTOOLS_PUSH_KEY is not a key that `sportstools push-key` makes. Make a "
            "new one with it.\n",
        ),
    ],
)
def test_the_watch_refuses_what_it_cannot_follow(  # noqa: PLR0913, PLR0917 - the fixtures and the cases' parts
    argv: list[str],
    overrides: dict[str, str | None],
    error: str,
    sleeper: FakeSleeper,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    changed = replace(settings, **overrides)

    assert watch(sleeper, changed, monkeypatch, *argv) == 2

    assert capsys.readouterr() == ("", error)
    assert sleeper.requests == []


def test_the_lead_is_a_whole_number_of_minutes(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit):
        cli.build_parser().parse_args(["alerts", "--watch", "--lead", "0"])

    assert "'0' is not a whole number of 1 or more" in capsys.readouterr().err


def test_push_key_writes_a_key_to_the_env_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv(PUSH_KEY, raising=False)
    (tmp_path / ".env").write_bytes(b"SLEEPER_USERNAME=test_manager\n")

    assert main(["push-key"], settings=Settings(None, tmp_path)) == 0

    lines = (tmp_path / ".env").read_bytes().decode().splitlines()
    assert lines[0] == "SLEEPER_USERNAME=test_manager"
    name, _, value = lines[1].partition("=")
    assert name == PUSH_KEY
    assert len(decode(value)) == 32
    assert load_settings({}, tmp_path / ".env").push_key == value
    out = capsys.readouterr()
    assert out.out.startswith("Saved a new key for notifications in .env.")
    assert value not in out.out + out.err


def test_push_key_keeps_a_key_that_is_set_unless_told_to_replace_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv(PUSH_KEY, raising=False)
    (tmp_path / ".env").write_bytes(b"SPORTSTOOLS_PUSH_KEY=old\n")
    settings = Settings(None, tmp_path, push_key="old")

    assert main(["push-key"], settings=settings) == 2
    assert (tmp_path / ".env").read_bytes() == b"SPORTSTOOLS_PUSH_KEY=old\n"
    assert "Pass --replace to make one anyway" in capsys.readouterr().err

    assert main(["push-key", "--replace"], settings=settings) == 0
    assert load_settings({}, tmp_path / ".env").push_key not in {None, "old"}


def test_push_key_can_print_a_key_for_another_env_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)

    assert main(["push-key", "--print"], settings=Settings(None, tmp_path, push_key="old")) == 0

    name, _, value = capsys.readouterr().out.strip().partition("=")
    assert name == PUSH_KEY
    PushKey.from_setting(value)
    assert not (tmp_path / ".env").exists()


def test_push_key_warns_when_the_environment_hides_the_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(PUSH_KEY, "from-the-environment")

    assert main(["push-key", "--replace"], settings=Settings(None, tmp_path)) == 0

    assert capsys.readouterr().err == (
        "warning: SPORTSTOOLS_PUSH_KEY is also set in the environment, which comes before "
        ".env, so the service will keep using that one. Remove it from the environment.\n"
    )


def test_the_lead_must_be_a_number(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit):
        cli.build_parser().parse_args(["alerts", "--watch", "--lead", "soon"])

    assert "'soon' is not a whole number of 1 or more" in capsys.readouterr().err


def test_without_a_dataset_the_week_reads_nflverses_schedule(
    sleeper: FakeSleeper, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked: list[tuple[int, Path]] = []

    def schedule(season: int, cache_dir: Path, _cache: object) -> Schedule:
        asked.append((season, cache_dir))
        return standard_dataset().schedule

    monkeypatch.setattr(command, "load_schedule", schedule)
    leagues = Leagues(settings, "test_manager", None, sleeper.client())

    found = leagues.week()

    assert isinstance(found, WeekGames)
    assert (found.season, found.week) == (2026, 15)
    assert asked == [(2026, settings.cache_dir / "nflverse")]
    # A week the schedule has no games in is none to watch.
    set_week(sleeper, 16)
    assert Leagues(settings, "test_manager", None, sleeper.client()).week() is None
    # Past the last week of a season there is none either, and the season is named.
    set_week(sleeper, 22)
    over = Leagues(settings, "test_manager", None, sleeper.client()).week()
    assert isinstance(over, PastWeek)
    assert over.season == 2026


def test_the_watch_notifies_each_device_when_the_backup_has_stopped(
    sleeper: FakeSleeper,
    settings: Settings,
    push_service: PushService,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert settings.data_dir is not None
    store = Store(settings.data_dir / FILE_NAME)
    store.save_device(PHONE, KICKOFF - timedelta(days=1))
    # The nightly backup last looked at 1 AM, twelve hours before the kickoff.
    stopped = KICKOFF - timedelta(hours=12)
    Recorder(settings.data_dir, BACKUP, lambda: stopped).looked(timedelta(minutes=10), well=True)

    code = watch(sleeper, settings, monkeypatch)

    down, alerts = [json.loads(decrypt(request.content)) for request in push_service.requests]
    body = (
        "The nightly backup seems to have stopped: it last looked at Sun Dec 20, 1:00 AM EST, "
        "and should have looked again by Sun Dec 20, 1:10 AM EST. No backup had been made yet. "
        "On the server, docker compose logs backup shows why."
    )
    assert code == 0
    assert down == {
        "title": "A service needs a look",
        "body": body,
        "url": "/#/settings",
        "tag": "services-backup",
    }
    # Found at the watch's first look, at 10 AM, and said at its second.
    out = capsys.readouterr().out
    assert f"A service needs a look, at Sun Dec 20, 10:30 AM EST:\n{body}\nSent to 1 device" in out
    # The lineups are checked as ever.
    assert alerts["title"] == "1 lineup alert before Sun 1:00 PM EST"


def test_a_watch_that_can_keep_no_record_says_all_that_looks_stopped_at_once(
    sleeper: FakeSleeper,
    settings: Settings,
    push_service: PushService,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert settings.data_dir is not None
    Store(settings.data_dir / FILE_NAME).save_device(PHONE, KICKOFF - timedelta(days=1))
    # The watch starts at 10 AM on a full disk. The backup is late by then, and the closing
    # prices' watch from 10:20 on.
    start = KICKOFF - timedelta(hours=3)
    for service, late in ((BACKUP, start), (CLOSES, start + timedelta(minutes=20))):
        looked = late - timedelta(hours=1)
        clock = partial(datetime.fromtimestamp, looked.timestamp(), PENNSYLVANIA)
        Recorder(settings.data_dir, service, clock).looked(timedelta(minutes=30), well=True)

    def full(_path: Path, _text: str) -> None:
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(services, "_write", full)
    code = watch(sleeper, settings, monkeypatch, until=KICKOFF - timedelta(hours=1, minutes=1))

    messages = [json.loads(decrypt(request.content)) for request in push_service.requests]
    assert code == 0
    assert [message["tag"] for message in messages] == ["services-backup-close-watch"]


def test_the_watch_keeps_a_record_until_it_is_stopped_and_a_crash_leaves_it(
    sleeper: FakeSleeper, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert settings.data_dir is not None
    record = settings.data_dir / FOLDER / f"{ALERTS}.json"
    stopped = watch(sleeper, settings, monkeypatch, until=KICKOFF - timedelta(hours=2))
    after_ctrl_c = record.exists()

    def crash(_seconds: float) -> None:
        raise MemoryError

    monkeypatch.setattr(cli, "pause", crash)
    argv = ["alerts", "--watch"]
    client = sleeper.client()
    with pytest.raises(MemoryError):
        main(argv, settings=settings, client=client, dataset=standard_dataset())
    kept = json.loads(record.read_text(encoding="utf-8"))

    assert stopped == 0
    assert after_ctrl_c is False
    # The clock stands where the first run left it, at 11 AM, an hour before the round's check.
    assert kept == {
        "looked": "2026-12-20T16:00:00+00:00",
        "due": "2026-12-20T16:30:00+00:00",
        "well": "2026-12-20T16:00:00+00:00",
    }


def test_a_watch_killed_in_a_check_is_known_by_the_one_started_again(
    sleeper: FakeSleeper, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert settings.data_dir is not None
    record = settings.data_dir / FOLDER / f"{ALERTS}.json"

    def killed(*_: object) -> None:
        raise MemoryError

    monkeypatch.setattr(Leagues, "check", killed)
    with pytest.raises(MemoryError):
        watch(sleeper, settings, monkeypatch)
    in_the_check = json.loads(record.read_text(encoding="utf-8"))
    again = Recorder(settings.data_dir, ALERTS, lambda: KICKOFF)

    assert in_the_check["trying"] is True
    assert again.died
