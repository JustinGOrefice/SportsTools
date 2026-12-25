"""`start-sit`, `alerts`, `matchups`, the digest and the alerts watch for a league Sleeper lists
as complete before its last week, as one without playoffs that cuts a team each week is once it
is down to its winner, against the fake Sleeper and synthetic data. Nothing here is real league
data.

The made-up league has no playoffs, so its last week by its settings is week 17, and Sleeper
lists it as complete in week 15.
"""

from datetime import datetime, timedelta
from html import escape
from pathlib import Path

import pytest

from sportstools import cli
from sportstools.cli import main
from sportstools.config import Settings
from sportstools.lineup.alerts import LISTED_COMPLETE
from sportstools.lineup.matchup_report import LOCKED
from sportstools.push import notify
from sportstools.push.digest import NOTHING
from sportstools.push.webpush import PushKey
from sportstools.store import FILE_NAME, Store
from tests.fakes import LEAGUE_ID, USER_ID, FakeSleeper, standard_dataset, standard_sleeper
from tests.test_cli_alerts_watch import KICKOFF, PHONE, PushService
from tests.test_cli_alerts_watch import watch as watch_alerts
from tests.test_cli_matchups import (
    FRIDAY,
    RIVAL_STARTERS,
    SUNDAY_NIGHT,
    rival_dataset,
    skipped,
    with_rival,
)

COMPLETE = "This league's season is over: Sleeper lists it as complete."
LEAGUES = f"/user/{USER_ID}/leagues/nfl/2026"


def complete_early(fake: FakeSleeper, *, complete: bool = True) -> None:
    """Take the playoffs out of the made-up league's settings, and have Sleeper list it as
    complete unless `complete` is False, in the list of the user's leagues and on its own."""
    for found in (fake.routes[LEAGUES][0], fake.routes[f"/league/{LEAGUE_ID}"]):
        found["settings"] = found["settings"] | {"playoff_week_start": 0}
        if complete:
            found["status"] = "complete"


def with_rival_team(fake: FakeSleeper) -> FakeSleeper:
    """The made-up league with a rival who has a lineup and a roster, as the digest reads it."""
    with_rival(fake)
    fake.routes[f"/league/{LEAGUE_ID}/rosters"][1] |= {
        "starters": RIVAL_STARTERS,
        "players": RIVAL_STARTERS,
    }
    return fake


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(
        sleeper_username="test_manager",
        cache_dir=tmp_path / "cache",
        data_dir=tmp_path / "data",
        push_key=PushKey.generate().setting(),
    )


@pytest.fixture(autouse=True)
def friday(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cli, "current_time", lambda: FRIDAY)


@pytest.fixture
def push_service(monkeypatch: pytest.MonkeyPatch) -> PushService:
    service = PushService()
    monkeypatch.setattr(notify, "open_http", service.client)
    return service


def store(settings: Settings) -> Store:
    assert settings.data_dir is not None
    return Store(settings.data_dir / FILE_NAME)


def test_the_words_are_those_waivers_uses(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    """`waivers` says them of the same league, before saying that no move is suggested."""
    complete_early(sleeper)

    code = main(
        ["waivers", "--league", LEAGUE_ID],
        settings=settings,
        client=sleeper.client(),
        dataset=standard_dataset(),
    )

    assert code == 0
    assert LISTED_COMPLETE == COMPLETE
    assert capsys.readouterr().out.startswith(
        f"Synthetic League (2026), week 15: Synthetic Squad\n  {COMPLETE} No move is suggested: "
    )


@pytest.mark.parametrize("complete", [True, False], ids=["complete", "in season"])
def test_start_sit_and_its_page_skip_the_league_with_the_reason(
    sleeper: FakeSleeper,
    settings: Settings,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    complete: bool,
) -> None:
    """While Sleeper lists the league in season, it goes on as before."""
    complete_early(sleeper, complete=complete)
    target = tmp_path / "week15.html"

    code = main(
        ["start-sit", "--league", LEAGUE_ID, "--html", str(target)],
        settings=settings,
        client=sleeper.client(),
        dataset=standard_dataset(),
    )

    assert code == 0
    out = capsys.readouterr().out
    page = target.read_text(encoding="utf-8")
    shown = f"Synthetic League (2026), week 15: Synthetic Squad\n  {COMPLETE}\n" in out
    assert shown is complete
    assert ("Recommended lineup" in out) is not complete
    # The HTML page says it under the league, in the engine's words.
    assert (f"<p>{escape(COMPLETE)}</p>" in page) is complete
    assert ("Start Tad Ender (TE, DET) at FLEX" in page) is not complete


@pytest.mark.parametrize("complete", [True, False], ids=["complete", "in season"])
def test_alerts_skip_the_league_with_the_reason(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str], complete: bool
) -> None:
    complete_early(sleeper, complete=complete)

    code = main(
        ["alerts", "--league", LEAGUE_ID],
        settings=settings,
        client=sleeper.client(),
        dataset=standard_dataset(),
    )

    assert code == 0
    out = capsys.readouterr().out
    heading = (
        "Lineup alerts for week 15 of 2026: none\n\nSynthetic League (2026): Synthetic Squad\n"
    )
    assert out.startswith(f"{heading}  {COMPLETE}\n\n") is complete
    assert ("FLEX        Nobody starts here." in out) is not complete


# Before the week's games, and once every one of them has kicked off.
@pytest.mark.parametrize("now", [FRIDAY, SUNDAY_NIGHT])
def test_matchups_skip_the_league_with_the_reason(
    sleeper: FakeSleeper,
    settings: Settings,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    now: datetime,
) -> None:
    monkeypatch.setattr(cli, "current_time", lambda: now)
    complete_early(sleeper)
    with_rival(sleeper)

    code = main(
        ["matchups", "--league", LEAGUE_ID],
        settings=settings,
        client=sleeper.client(),
        dataset=rival_dataset(),
    )

    assert code == 0
    out = capsys.readouterr().out
    assert skipped(out, COMPLETE)
    assert LOCKED not in out
    assert "Chance to win: " not in out


def test_matchups_go_on_while_sleeper_lists_the_league_in_season(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    complete_early(sleeper, complete=False)
    with_rival(sleeper)

    code = main(
        ["matchups", "--league", LEAGUE_ID],
        settings=settings,
        client=sleeper.client(),
        dataset=rival_dataset(),
    )

    assert code == 0
    out = capsys.readouterr().out
    assert "Chance to win: " in out
    assert COMPLETE not in out


@pytest.mark.parametrize("complete", [True, False], ids=["complete", "in season"])
def test_the_digest_is_not_sent_for_the_league(
    settings: Settings,
    push_service: PushService,
    capsys: pytest.CaptureFixture[str],
    complete: bool,
) -> None:
    """No other league of the user's has a team of his, so no digest is left to send."""
    fake = with_rival_team(standard_sleeper())
    complete_early(fake, complete=complete)
    store(settings).save_device(PHONE, FRIDAY)

    code = main(
        ["digest", "--send"], settings=settings, client=fake.client(), dataset=rival_dataset()
    )

    assert code == 0
    out = capsys.readouterr().out
    assert (out == f"{NOTHING}\n") is complete
    assert ("Synthetic League: 1 change to make" in out) is not complete
    assert len(push_service.requests) == (0 if complete else 1)


@pytest.mark.parametrize("complete", [True, False], ids=["complete", "in season"])
def test_the_alerts_watch_sends_nothing_for_the_league(  # noqa: PLR0913, PLR0917 - its fixtures
    sleeper: FakeSleeper,
    settings: Settings,
    push_service: PushService,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    complete: bool,
) -> None:
    complete_early(sleeper, complete=complete)
    store(settings).save_device(PHONE, KICKOFF - timedelta(days=1))

    assert watch_alerts(sleeper, settings, monkeypatch) == 0

    assert len(push_service.requests) == (0 if complete else 1)
    assert ("Synthetic League, FLEX: Nobody starts here." in capsys.readouterr().out) is not (
        complete
    )
