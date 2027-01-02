"""`sportstools digest`, with `--send` and `--watch`, against the fake Sleeper, the synthetic
data and a stand-in push service. Nothing here is real league data."""

import json
from collections.abc import Callable
from copy import deepcopy
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from functools import partial
from pathlib import Path

import httpx
import pytest

from sportstools import cli
from sportstools.cli import main
from sportstools.config import Settings
from sportstools.lineup.alerts import CUT, LISTED_COMPLETE, NO_GAME, NO_PLAYERS
from sportstools.projections.models import Dataset
from sportstools.projections.sources import BASELINE
from sportstools.promos.models import PENNSYLVANIA
from sportstools.push import command, notify
from sportstools.push.command import AS_SENT, Leagues
from sportstools.push.digest import NOTHING
from sportstools.push.watch import WAITS, WeekGames, wait_tag
from sportstools.push.webpush import PushKey, device_name
from sportstools.services import ALERTS, DIGEST, FOLDER, Recorder
from sportstools.sleeper.cache import MemoryCache
from sportstools.store import FILE_NAME, Store
from tests.fakes import (
    LEAGUE_ID,
    USER_ID,
    FakeSleeper,
    cut_roster_json,
    kicking_off,
    league_json,
    set_week,
    standard_sleeper,
    unscored,
)
from tests.push.test_webpush import decrypt
from tests.test_cli_alerts_watch import KICKOFF, PHONE, TABLET, Clock, PushService
from tests.test_cli_last_team import last_team_dataset
from tests.test_cli_matchups import ATTRIBUTION, FRIDAY, RIVAL_STARTERS, with_rival
from tests.test_cli_playoffs import BRACKET, FINAL, before_the_playoffs, later_weeks
from tests.test_cli_survival import WEEK_15, cutting_league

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

PLAIN_ID = "800000000000000077"
# The league above beside one that cuts a team each week, as `beside_a_cutting_league` has them,
# while Sleeper does not give the matchups of the other: whole, and as a phone is sent it. The
# past games of the other's two more teams move the projections, so the chance to win is 2% here.
PLAIN = LINE.replace("Synthetic", "Plain").replace("7%", "2%")
PLAIN_SHORT = SHORT.replace("Synthetic", "Plain").replace("7%", "2%")
UNREAD = (
    "Week 15: 2 changes to make, 2 lineup alerts\n"
    "Synthetic League: 1 change to make (+9.9 points). Your chances could not be read from "
    "Sleeper. 1 lineup alert.\n"
    f"{PLAIN}\n"
)
UNREAD_SHORT = (
    "Week 15: 2 changes to make, 2 lineup alerts\n"
    "Synthetic League: 1 change (+9.9), chances not read, 1 alert\n"
    f"{PLAIN_SHORT}\n"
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


def run(
    sleeper: FakeSleeper, settings: Settings, *argv: str, dataset: Dataset | None = None
) -> int:
    return main(
        ["digest", *argv],
        settings=settings,
        client=sleeper.client(),
        dataset=dataset or later_weeks(),
    )


def beside_a_cutting_league(sleeper: FakeSleeper) -> FakeSleeper:
    """Give the user the made-up league twice: as it is, by another name, and as one that cuts
    a team each week. That one began with twelve teams, and some weeks had no cut, so only its
    rosters say that its season is not over."""
    plain = league_json(league_id=PLAIN_ID, name="Plain League")
    for part in ("rosters", "users", "matchups/15", "winners_bracket"):
        found = deepcopy(sleeper.routes[f"/league/{LEAGUE_ID}/{part}"])
        sleeper.routes[f"/league/{PLAIN_ID}/{part}"] = found
    sleeper.routes[f"/user/{USER_ID}/leagues/nfl/2026"].append(plain)
    return cutting_league(sleeper, teams=12)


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


def test_a_league_whose_matchups_sleeper_does_not_give_stops_no_other(
    sleeper: FakeSleeper,
    settings: Settings,
    push_service: PushService,
    capsys: pytest.CaptureFixture[str],
    caplog: pytest.LogCaptureFixture,
) -> None:
    beside_a_cutting_league(sleeper)
    del sleeper.routes[WEEK_15]
    store(settings).save_device(PHONE, FRIDAY)

    code = run(sleeper, settings, "--send", dataset=last_team_dataset())

    assert code == 0
    assert capsys.readouterr().out == (
        f"{UNREAD}\n{ATTRIBUTION}\n\n{AS_SENT}\n{UNREAD_SHORT}\nSent to 1 device.\n"
    )
    assert "Could not read a league's chances from Sleeper: Sleeper has nothing at" in caplog.text
    # Sleeper is asked for them once, though three reports rest on them.
    assert sleeper.requests.count(WEEK_15) == 1


def test_a_league_that_is_over_needs_no_matchups(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    beside_a_cutting_league(sleeper)
    sleeper.routes[f"/user/{USER_ID}/leagues/nfl/2026"][0]["status"] = "complete"
    del sleeper.routes[WEEK_15]

    code = run(sleeper, settings, dataset=last_team_dataset())

    assert code == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[1].startswith("Synthetic League: This league's season is over: ")
    assert "could not be read" not in lines[1]
    assert WEEK_15 not in sleeper.requests


def plain(sleeper: FakeSleeper, status: str) -> None:
    """Make the league one of the ordinary kind, whose bracket Sleeper does not give."""
    league = league_json(status=status)
    sleeper.routes[f"/user/{USER_ID}/leagues/nfl/2026"][0] = league
    sleeper.routes[f"/league/{LEAGUE_ID}"] = league
    del sleeper.routes[BRACKET]


def cut(sleeper: FakeSleeper) -> str:
    sleeper.routes[f"/league/{LEAGUE_ID}/rosters"][0].update(starters=[], players=[], reserve=[])
    del sleeper.routes[WEEK_15]
    return CUT


def complete(sleeper: FakeSleeper) -> str:
    plain(sleeper, "complete")
    return LISTED_COMPLETE


def undrafted(sleeper: FakeSleeper) -> str:
    plain(sleeper, "pre_draft")
    cut(sleeper)
    return NO_PLAYERS


# Your team has no chance left to win anything, or none yet, and Sleeper does not give what one
# would rest on. Each gives the league's line, which says nothing of a chance.
NO_CHANCE = pytest.mark.parametrize("state", [cut, complete, undrafted])


@NO_CHANCE
def test_a_team_without_a_chance_is_not_told_that_one_is_missing(
    sleeper: FakeSleeper,
    settings: Settings,
    capsys: pytest.CaptureFixture[str],
    state: Callable[[FakeSleeper], str],
) -> None:
    beside_a_cutting_league(sleeper)
    why = state(sleeper)

    code = run(sleeper, settings, dataset=last_team_dataset())

    assert code == 0
    assert capsys.readouterr().out.splitlines()[1] == f"Synthetic League: {why}"


@NO_CHANCE
def test_the_watch_waits_for_no_chance_of_a_team_without_one(
    sleeper: FakeSleeper,
    settings: Settings,
    push_service: PushService,
    monkeypatch: pytest.MonkeyPatch,
    state: Callable[[FakeSleeper], str],
) -> None:
    beside_a_cutting_league(sleeper)
    state(sleeper)

    code = watch_while(sleeper, settings, monkeypatch, lambda: None, DUE)

    assert code == 0
    (request,) = push_service.requests
    body = json.loads(decrypt(request.content))["body"]
    assert PLAIN_SHORT in body
    assert "not read" not in body
    assert store(settings).sent_at("digest-2026-15") == DUE


def test_before_its_playoffs_any_league_goes_on_without_its_matchups(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    before_the_playoffs(sleeper)
    del sleeper.routes[WEEK_15]

    code = run(sleeper, settings)

    assert code == 0
    assert capsys.readouterr().out.splitlines()[1] == UNREAD.splitlines()[1]


def test_a_league_whose_bracket_sleeper_does_not_give_keeps_its_chance_to_win(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    del sleeper.routes[BRACKET]

    code = run(sleeper, settings)

    assert code == 0
    assert capsys.readouterr().out.splitlines()[1] == (
        "Synthetic League: 1 change to make (+9.9 points). Chance to win: 7% with your lineup as "
        "set, >99% with the start/sit changes. Your chance at the title could not be read from "
        "Sleeper. 1 lineup alert."
    )


def test_without_the_bracket_the_alerts_still_go_by_who_has_played(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    del sleeper.routes[BRACKET]
    # His NFL team let him go after his game, and his points say that he played in it.
    sleeper.routes["/players/nfl"]["103"]["team"] = None
    sleeper.routes[WEEK_15][0]["players_points"]["103"] = 12.4

    code = run(sleeper, settings)

    assert code == 0
    # The empty flex alone.
    assert capsys.readouterr().out.startswith("Week 15: 1 change to make, 1 lineup alert\n")


def test_without_a_round_s_second_week_the_alerts_still_go_by_who_has_played(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    # Two teams play one final over weeks 15 and 16, and Sleeper does not give week 16.
    league = league_json()
    league["settings"] |= {"playoff_round_type": 2, "playoff_teams": 2}
    sleeper.routes[f"/user/{USER_ID}/leagues/nfl/2026"] = [league]
    sleeper.routes["/players/nfl"]["103"]["team"] = None
    sleeper.routes[WEEK_15][0]["players_points"]["103"] = 12.4

    code = run(sleeper, settings)

    assert code == 0
    # The empty flex alone.
    out = capsys.readouterr().out
    assert out.startswith("Week 15: 1 change to make, 1 lineup alert\n")
    assert "chances could not be read from Sleeper" in out


def test_a_team_with_no_game_this_week_may_have_a_bye_in_a_bracket_sleeper_does_not_give(
    sleeper: FakeSleeper,
    settings: Settings,
    push_service: PushService,
    capsys: pytest.CaptureFixture[str],
) -> None:
    beside_a_cutting_league(sleeper)
    sleeper.routes[f"/league/{PLAIN_ID}/matchups/15"][0]["matchup_id"] = None
    del sleeper.routes[f"/league/{PLAIN_ID}/winners_bracket"]
    store(settings).save_device(PHONE, FRIDAY)

    code = run(sleeper, settings, "--send", dataset=last_team_dataset())

    assert code == 0
    whole, short = capsys.readouterr().out.split(AS_SENT)
    assert whole.splitlines()[2] == (
        f"Plain League: {NO_GAME} Your chance at the title could not be read from Sleeper."
    )
    assert short.splitlines()[3] == "Plain League: no game this week, title not read"


def test_in_its_playoffs_a_league_goes_on_without_its_matchups_as_if_your_team_has_a_game(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    del sleeper.routes[WEEK_15]

    code = run(sleeper, settings)

    assert code == 0
    assert capsys.readouterr().out.splitlines()[:2] == [TITLE, UNREAD.splitlines()[1]]


class FullDisk(MemoryCache):
    """A cache that cannot keep the week's matchups, while Sleeper gives them only once."""

    def __init__(self, sleeper: FakeSleeper) -> None:
        super().__init__()
        self._sleeper = sleeper

    def set(self, key: str, value: object) -> None:
        if key == WEEK_15:
            del self._sleeper.routes[WEEK_15]
        else:
            super().set(key, value)


def test_matchups_start_sit_had_alone_are_not_read_as_a_week_without_a_game(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    client = sleeper.client(cache=FullDisk(sleeper))

    code = main(["digest"], settings=settings, client=client, dataset=later_weeks())

    assert code == 0
    assert capsys.readouterr().out.splitlines()[1] == UNREAD.splitlines()[1]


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


def watch_while(
    sleeper: FakeSleeper,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    happens: Callable[[], object],
    at: datetime,
) -> int:
    """Watch until the kickoff as the service does, reading Sleeper afresh for each try, while
    something happens to Sleeper at a time."""
    store(settings).save_device(PHONE, FRIDAY)
    clock = Clock(DUE - timedelta(hours=1), KICKOFF)

    def pause(seconds: float) -> None:
        before = clock.now
        clock.sleep(seconds)
        if before < at <= clock.now:
            happens()

    monkeypatch.setattr(cli, "current_time", clock)
    monkeypatch.setattr(cli, "pause", pause)
    monkeypatch.setattr(command, "SleeperClient", sleeper.client)
    return main(["digest", "--watch"], settings=settings, dataset=last_team_dataset())


def test_in_a_league_s_playoffs_the_watch_waits_for_its_matchups_as_long(
    sleeper: FakeSleeper,
    settings: Settings,
    push_service: PushService,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    gone = partial(sleeper.routes.pop, WEEK_15)

    code = watch_while(sleeper, settings, monkeypatch, gone, DUE)

    assert code == 0
    (request,) = push_service.requests
    assert json.loads(decrypt(request.content))["body"] == UNREAD_SHORT.splitlines()[1]
    assert store(settings).sent_at("digest-2026-15") == DUE + timedelta(minutes=30)


def test_the_watch_waits_for_a_league_s_matchups_before_it_sends_the_digest(
    sleeper: FakeSleeper,
    settings: Settings,
    push_service: PushService,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    beside_a_cutting_league(sleeper)
    sides = sleeper.routes.pop(WEEK_15)
    # Sleeper gives them from 10:12, between two tries.
    back = partial(sleeper.routes.__setitem__, WEEK_15, sides)

    code = watch_while(sleeper, settings, monkeypatch, back, DUE + timedelta(minutes=12))

    assert code == 0
    out = capsys.readouterr().out
    assert (
        f"{HEADING}: the leagues cannot be read now (Sleeper has nothing at {WEEK_15}). Tried "
        "again in 5 minutes.\n"
    ) in out
    (request,) = push_service.requests
    assert json.loads(decrypt(request.content))["body"] == (
        "Synthetic League: 1 change (+9.9), survive 7% → >99%, last left <1%, 1 alert\n"
        f"{PLAIN_SHORT}"
    )
    assert store(settings).sent_at("digest-2026-15") == DUE + timedelta(minutes=15)


def test_the_watch_sends_the_digest_without_matchups_sleeper_does_not_give(
    sleeper: FakeSleeper,
    settings: Settings,
    push_service: PushService,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    beside_a_cutting_league(sleeper)
    gone = partial(sleeper.routes.pop, WEEK_15)

    code = watch_while(sleeper, settings, monkeypatch, gone, DUE)

    assert code == 0
    (request,) = push_service.requests
    sent = json.loads(decrypt(request.content))
    assert f"{sent['title']}\n{sent['body']}\n" == UNREAD_SHORT
    # Half an hour after it was due, two and a half hours before the first kickoff.
    assert store(settings).sent_at("digest-2026-15") == DUE + timedelta(minutes=30)


def test_the_watch_sends_nothing_while_sleeper_cannot_be_reached_at_all(
    sleeper: FakeSleeper,
    settings: Settings,
    push_service: PushService,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    beside_a_cutting_league(sleeper)

    code = watch_while(sleeper, settings, monkeypatch, sleeper.routes.clear, DUE)

    assert code == 0
    out = capsys.readouterr().out
    assert out.count("the leagues cannot be read now (Sleeper has nothing at /user/") == 36
    assert "Not tried again this week.\n" in out
    assert push_service.requests == []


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

    found = leagues.digest(games, datetime(2026, 12, 18, 12, tzinfo=UTC), every_chance=True)

    assert found is not None
    assert (found.title, found.body) == (TITLE, SHORT)
    assert asked == [([2025, 2026], settings.cache_dir / "nflverse")]


def test_an_earlier_game_with_no_score_changes_no_digest_the_watch_sends(
    sleeper: FakeSleeper, settings: Settings
) -> None:
    def sent(dataset: Dataset) -> notify.Notification | None:
        leagues = Leagues(settings, "test_manager", None, sleeper.client(), dataset=dataset)
        games = WeekGames(2026, 15, dataset.schedule)
        return leagues.digest(games, datetime(2026, 12, 18, 12, tzinfo=UTC), every_chance=True)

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
