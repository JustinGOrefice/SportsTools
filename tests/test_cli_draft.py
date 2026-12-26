"""`sportstools draft` against the fake Sleeper and synthetic statistics. Nothing here is real
league data."""

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import pytest

from sportstools import cli
from sportstools.cli import main
from sportstools.config import Settings
from sportstools.draft.follow import ALL_OVER, NO_DRAFT, NOTHING_TO_FOLLOW
from sportstools.draft.report import (
    ADDS_NOTE,
    NO_GUESS_NOTE,
    RANK_NOTE,
    ROOKIES_NOTE,
    UNORDERED_NOTE,
)
from sportstools.projections.models import Dataset
from sportstools.projections.sources import BASELINE
from sportstools.values.report import ENDED_HOW
from tests.fakes import LEAGUE_ID, OTHER_LEAGUE_ID, FakeSleeper
from tests.offseason import (
    DYNASTY,
    OFFSEASON,
    RENEWED_ID,
    dynasty_sleeper,
    hold_draft,
    renew,
    season_dataset,
)
from tests.waivers.builders import waiver_dataset, waiver_sleeper

DRAFT_ID = "900000000000000009"
RENEWED_DRAFT_ID = "700000000000000003"


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(
        sleeper_username="test_manager", cache_dir=tmp_path / "cache", projection_source=BASELINE
    )


@pytest.fixture(autouse=True)
def friday(monkeypatch: pytest.MonkeyPatch) -> None:
    # Before week 15's games, which kick off on Sunday 20 December.
    monkeypatch.setattr(cli, "current_time", lambda: datetime(2026, 12, 18, 12, tzinfo=UTC))


def draft_json(**overrides: Any) -> dict[str, Any]:
    return {
        "draft_id": DRAFT_ID,
        "league_id": LEAGUE_ID,
        "season": "2026",
        "type": "snake",
        "status": "drafting",
        "settings": {"teams": 2, "rounds": 3},
    } | overrides


def pick_json(number: int, player_id: str, roster_id: int, round_: int = 1) -> dict[str, Any]:
    return {"player_id": player_id, "pick_no": number, "round": round_, "roster_id": roster_id}


def with_draft(fake: FakeSleeper, *picks: dict[str, Any], **overrides: Any) -> None:
    """Give the first league a draft under way, the owner's roster in its second column."""
    listed = draft_json(**overrides)
    fake.routes[f"/league/{LEAGUE_ID}/drafts"] = [listed]
    fake.routes[f"/draft/{DRAFT_ID}"] = listed | {"slot_to_roster_id": {"1": 2, "2": 1}}
    fake.routes[f"/draft/{DRAFT_ID}/picks"] = list(picks)
    fake.routes[f"/draft/{DRAFT_ID}/traded_picks"] = []


def a_rookie(fake: FakeSleeper, player_id: str = "301") -> None:
    fake.routes["/players/nfl"][player_id] = {
        "player_id": player_id,
        "full_name": "New Face",
        "position": "WR",
        "team": "KC",
        "years_exp": 0,
    }


def run(fake: FakeSleeper, settings: Settings, *argv: str, data: Dataset | None = None) -> int:
    return main(
        ["draft", *argv],
        settings=settings,
        client=fake.client(),
        dataset=data or waiver_dataset(),
    )


def test_a_draft_under_way_shows_the_clock_and_who_is_left(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = waiver_sleeper()
    with_draft(fake, pick_json(1, "204", 2))
    a_rookie(fake)

    assert run(fake, settings, "--top", "4") == 0

    out = capsys.readouterr().out
    assert out.splitlines()[:14] == [
        "Synthetic League (2026): Synthetic Squad",
        "  Values for weeks 15 to 17, with 2 teams.",
        (
            "  Replacement level: QB 0.0 (the 3rd best); RB 0.0 (the 3rd best); "
            "TE 0.0 (the 3rd best); WR 10.3 (the 5th best)."
        ),
        "",
        "  The 2026 draft (snake, 2 teams, 3 rounds): under way, 1 of 6 picks made.",
        "  On the clock: pick 1.02 (2 overall), Synthetic Squad.",
        "  Your pick: 1.02 (2 overall). You are on the clock.",
        "  Latest picks: 1.01 Sore Catcher (WR, BUF) [Out], Rival Manager.",
        "",
        "      Best still there                         Points   Value  Plays    Adds",
        "   1. Wire Wonder (WR, DET)                      37.0   +26.7   2 wk    +7.4",
        "   2. Spare Back (RB, GB)                        17.0   +17.0   2 wk    +2.1",
        "   3. Deep Reserve (TE, MIA)                     11.6   +11.6   3 wk    +0.0",
        "      Not ranked: 1 rookie who has yet to play, with no value until #331.",
    ]
    assert "Commissioner Only (2026)\n  You have no team in this league." in out
    for note in (RANK_NOTE, ADDS_NOTE, NO_GUESS_NOTE, ROOKIES_NOTE):
        assert note in out
    assert UNORDERED_NOTE not in out


def test_your_picks_and_your_next_one_when_another_team_is_on_the_clock(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = waiver_sleeper()
    with_draft(fake, pick_json(1, "204", 2), pick_json(2, "201", 1))

    assert run(fake, settings) == 0

    out = capsys.readouterr().out
    assert "  On the clock: pick 2.01 (3 overall), Synthetic Squad.\n" in out
    assert "  Your pick: 2.01 (3 overall). You are on the clock.\n" in out
    assert "  Your picks: 1.02 Wire Wonder (WR, DET).\n" in out
    assert "Wire Wonder (WR, DET)    " not in out.split("Best still there")[1]


def test_a_traded_pick_moves_the_owner_s_next_pick(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = waiver_sleeper()
    with_draft(fake, pick_json(1, "204", 2), pick_json(2, "201", 1))
    fake.routes[f"/draft/{DRAFT_ID}/traded_picks"] = [
        {"season": "2026", "round": 2, "roster_id": 1, "owner_id": 2, "previous_owner_id": 1}
    ]

    assert run(fake, settings) == 0

    out = capsys.readouterr().out
    assert "  On the clock: pick 2.01 (3 overall), Rival Manager.\n" in out
    assert "  Your next pick: 3.02 (6 overall), 3 picks away.\n" in out


def test_a_draft_with_no_order_and_a_roster_sleeper_does_not_name(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = waiver_sleeper()
    with_draft(fake, settings={"rounds": 3})

    assert run(fake, settings) == 0

    assert "  The order of picks is not known: Sleeper gives no number of teams or rounds.\n" in (
        capsys.readouterr().out
    )


def test_a_league_with_only_an_auction_and_one_with_no_draft(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = waiver_sleeper()
    fake.routes[f"/league/{LEAGUE_ID}/drafts"] = [draft_json(type="auction", status="pre_draft")]

    assert run(fake, settings) == 0
    out = capsys.readouterr().out
    assert "  Not followed: the 2026 auction draft, whose picks go in no set order.\n" in out
    assert UNORDERED_NOTE in out
    assert RANK_NOTE not in out

    fake.routes[f"/league/{LEAGUE_ID}/drafts"] = [draft_json(status="complete")]
    assert run(fake, settings) == 0
    assert f"Synthetic League (2026): Synthetic Squad\n  {NO_DRAFT}" in capsys.readouterr().out


def test_watch_reads_the_draft_again_until_it_is_over(
    settings: Settings, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = waiver_sleeper()
    with_draft(fake)
    waits: list[float] = []

    def wait(seconds: float) -> None:
        waits.append(seconds)
        picks = fake.routes[f"/draft/{DRAFT_ID}/picks"]
        if len(waits) == 1:
            # Nothing has changed by the first look.
            return
        if len(waits) == 2:
            picks.append(pick_json(1, "204", 2))
            return
        if len(waits) == 3:
            fake.failures.append(httpx.ConnectError("no network"))
            fake.failures.extend([httpx.ConnectError("no network")] * 3)
            return
        fake.routes[f"/draft/{DRAFT_ID}"]["status"] = "complete"

    monkeypatch.setattr(cli, "pause", wait)

    assert run(fake, settings, "--watch") == 0

    out = capsys.readouterr().out
    assert waits == [30.0, 30.0, 30.0, 30.0]
    assert "Reading each draft again every 30 seconds. Press Ctrl+C to stop.\n" in out
    assert out.count("Synthetic League (2026): Synthetic Squad") == 3
    assert "Latest picks: 1.01 Sore Catcher (WR, BUF) [Out], Rival Manager." in out
    assert "Sleeper could not be read just now" in out
    assert "  The 2026 draft (snake, 2 teams, 3 rounds): over, 1 of 6 picks made.\n" in out
    assert out.rstrip().endswith(ALL_OVER)


def test_watch_with_nothing_to_follow_and_stopped_with_ctrl_c(
    settings: Settings, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = waiver_sleeper()
    fake.routes[f"/league/{LEAGUE_ID}/drafts"] = []

    assert run(fake, settings, "--watch") == 0
    assert capsys.readouterr().out.rstrip().endswith(NOTHING_TO_FOLLOW)

    with_draft(fake)

    def stop(seconds: float) -> None:
        raise KeyboardInterrupt

    monkeypatch.setattr(cli, "pause", stop)
    assert run(fake, settings, "--watch") == 0
    assert capsys.readouterr().out.rstrip().endswith("Stopped following the drafts.")


def test_a_dynasty_rookie_draft_between_seasons(
    settings: Settings, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cli, "current_time", lambda: datetime(2027, 5, 14, 12, tzinfo=UTC))
    fake = dynasty_sleeper(OFFSEASON)
    renew(fake)
    hold_draft(fake, "pre_draft")
    listed = fake.routes[f"/league/{RENEWED_ID}/drafts"][0]
    fake.routes[f"/draft/{RENEWED_DRAFT_ID}"] = listed | {"slot_to_roster_id": {"1": 1, "2": 2}}
    fake.routes[f"/draft/{RENEWED_DRAFT_ID}/picks"] = []
    fake.routes[f"/draft/{RENEWED_DRAFT_ID}/traded_picks"] = []
    fake.routes[f"/league/{OTHER_LEAGUE_ID}/drafts"] = [draft_json(status="complete")]
    a_rookie(fake)

    assert run(fake, settings, "--top", "2", data=season_dataset()) == 0

    out = capsys.readouterr().out
    part = out.split(f"{DYNASTY} (2027): Synthetic Squad\n", 1)[1]
    assert part.splitlines()[3:10] == [
        "  The 2027 rookie draft (linear, 2 teams, 2 rounds): not begun yet, 0 of 4 picks made.",
        "  On the clock: pick 1.01 (1 overall), Synthetic Squad.",
        "  Your pick: 1.01 (1 overall). You are on the clock.",
        "",
        "      Best still there                          Per game  Seasons    Later",
        "   1. Sore Catcher (WR, BUF) [Out]                  23.0      8.3   +911.8",
        "      Not ranked: 1 rookie who has yet to play, with no value until #331.",
    ]
    assert ENDED_HOW in out
    assert ADDS_NOTE not in out


def test_picks_of_players_with_no_value_and_no_pick_left(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = waiver_sleeper()
    a_rookie(fake)
    with_draft(
        fake,
        pick_json(1, "301", 2),
        pick_json(2, "201", 1),
        # A player Sleeper's list no longer has, named as the pick recorded him.
        pick_json(3, "999999", 1, round_=2) | {"metadata": {"first_name": "Gone", "position": "K"}},
        pick_json(4, "202", 2, round_=2),
        pick_json(5, "203", 2, round_=3),
        settings={"teams": 2, "rounds": 3},
    )

    assert run(fake, settings) == 0

    out = capsys.readouterr().out
    assert "  On the clock: pick 3.02 (6 overall), Synthetic Squad.\n" in out
    assert "2.01 Gone (K), Synthetic Squad" in out
    assert "1.01 New Face (WR, KC), Rival Manager" in out
    assert "Not ranked" not in out

    fake.routes[f"/draft/{DRAFT_ID}/picks"].append(pick_json(6, "205", 1, round_=3))
    fake.routes[f"/draft/{DRAFT_ID}"]["status"] = "drafting"
    assert run(fake, settings, "--refresh") == 0
    out = capsys.readouterr().out
    assert "  The 2026 draft (snake, 2 teams, 3 rounds): over, 6 of 6 picks made.\n" in out
    assert "Best still there" not in out


def test_the_owner_with_no_pick_left_and_nobody_valued_left(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = waiver_sleeper()
    traded = [
        {"season": "2026", "round": number, "roster_id": 1, "owner_id": 2, "previous_owner_id": 1}
        for number in (1, 2, 3, 4)
    ]
    # The rival takes every free agent with a value.
    made = [
        pick_json(number, player_id, 2, round_=(number + 1) // 2)
        for number, player_id in enumerate(("201", "202", "203", "204", "205"), start=1)
    ]
    with_draft(fake, *made, settings={"teams": 2, "rounds": 4})
    fake.routes[f"/draft/{DRAFT_ID}/traded_picks"] = traded

    assert run(fake, settings) == 0

    out = capsys.readouterr().out
    assert "  You have no pick left in this draft.\n" in out
    assert "      No valued player is left.\n" in out


def test_a_paused_draft_and_one_with_a_keeper_listed_before_it_begins(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = waiver_sleeper()
    with_draft(fake, pick_json(1, "204", 2), status="paused")

    assert run(fake, settings) == 0
    assert "  The 2026 draft (snake, 2 teams, 3 rounds): paused, 1 of 6 picks made.\n" in (
        capsys.readouterr().out
    )

    with_draft(fake, pick_json(3, "204", 2, round_=2) | {"is_keeper": True}, status="pre_draft")
    assert run(fake, settings) == 0
    assert "  The 2026 draft (snake, 2 teams, 3 rounds): under way, 1 of 6 picks made.\n" in (
        capsys.readouterr().out
    )


def test_each_run_reads_the_picks_afresh(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = waiver_sleeper()
    with_draft(fake)
    client = fake.client()

    assert main(["draft"], settings=settings, client=client, dataset=waiver_dataset()) == 0
    assert "  On the clock: pick 1.01 (1 overall), Rival Manager.\n" in capsys.readouterr().out

    fake.routes[f"/draft/{DRAFT_ID}/picks"].append(pick_json(1, "204", 2))
    assert main(["draft"], settings=settings, client=client, dataset=waiver_dataset()) == 0
    assert "  On the clock: pick 1.02 (2 overall), Synthetic Squad.\n" in capsys.readouterr().out


def test_watch_shows_a_draft_again_when_a_pick_is_traded_during_it(
    settings: Settings, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = waiver_sleeper()
    with_draft(fake)
    waits: list[float] = []

    def wait(seconds: float) -> None:
        waits.append(seconds)
        if len(waits) == 1:
            # The owner trades away his first pick, and nobody picks.
            fake.routes[f"/draft/{DRAFT_ID}/traded_picks"] = [
                {"season": "2026", "round": 1, "roster_id": 1, "owner_id": 2}
            ]
            return
        fake.routes[f"/draft/{DRAFT_ID}"]["status"] = "complete"

    monkeypatch.setattr(cli, "pause", wait)

    assert run(fake, settings, "--watch") == 0

    out = capsys.readouterr().out
    assert waits == [30.0, 30.0]
    assert "  Your next pick: 1.02 (2 overall), 1 pick away.\n" in out
    assert "  Your next pick: 2.01 (3 overall), 2 picks away.\n" in out
