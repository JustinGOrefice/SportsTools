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
    FORECAST_NOTE,
    INJURIES_NOTE,
    LIMITED,
    NO_FORECAST_NOTE,
    NO_GAME_NOTE,
    NO_GUESS_NOTE,
    RANK_NOTE,
    SURE_NOTE,
    UNKNOWN_PICKS_NOTE,
    UNORDERED_NOTE,
    UNSIGNED_NOTE,
    forecast_later_note,
    forecast_rank_note,
)
from sportstools.places import COMMANDS
from sportstools.projections.history import PastSeasons
from sportstools.projections.models import Dataset
from sportstools.projections.nflverse import NflverseError
from sportstools.projections.sources import BASELINE
from tests.draft.builders import (
    DRAFT_ID,
    RENEWED_DRAFT_ID,
    a_rookie,
    draft_json,
    past_seasons,
    pick_json,
    with_draft,
    with_rookie_draft,
)
from tests.fakes import LEAGUE_ID, FakeSleeper
from tests.offseason import (
    DYNASTY,
    LEAGUES_2027,
    OFFSEASON,
    PRESEASON,
    dynasty_sleeper,
    let_go,
    season_dataset,
    with_2027,
)
from tests.waivers.builders import waiver_dataset, waiver_sleeper


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(
        sleeper_username="test_manager", cache_dir=tmp_path / "cache", projection_source=BASELINE
    )


@pytest.fixture(autouse=True)
def friday(monkeypatch: pytest.MonkeyPatch) -> None:
    # Before week 15's games, which kick off on Sunday 20 December.
    monkeypatch.setattr(cli, "current_time", lambda: datetime(2026, 12, 18, 12, tzinfo=UTC))


@pytest.fixture(autouse=True)
def past(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cli, "load_past_seasons", lambda season, *_: past_seasons(season))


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
        "      Not ranked: 1 rookie who has yet to play, with no value.",
    ]
    assert "Commissioner Only (2026)\n  You have no team in this league." in out
    for note in (RANK_NOTE, ADDS_NOTE, NO_GUESS_NOTE, NO_GAME_NOTE):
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


def between_seasons(
    monkeypatch: pytest.MonkeyPatch, calendar: dict[str, Any] = OFFSEASON
) -> FakeSleeper:
    """The dynasty league renewed for 2027 with its draft to come, and a rookie, in May."""
    monkeypatch.setattr(cli, "current_time", lambda: datetime(2027, 5, 14, 12, tzinfo=UTC))
    fake = dynasty_sleeper(calendar)
    with_rookie_draft(fake)
    a_rookie(fake)
    return fake


def test_a_dynasty_rookie_draft_between_seasons_ranks_rookies_and_veterans_together(
    settings: Settings, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = between_seasons(monkeypatch)

    assert run(fake, settings, "--top", "2", data=season_dataset()) == 0

    out = capsys.readouterr().out
    part = out.split(f"{DYNASTY} (2027): Synthetic Squad\n", 1)[1]
    assert part.splitlines()[:12] == [
        "  Forecast for 2027, weeks 1 to 17, and the 5 seasons after it, with 2 teams.",
        (
            "  Replacement level: QB 0.0 (the 3rd best); RB 7.0 (the 4th best); "
            "TE 0.0 (the 2nd best); WR 5.9 (the 5th best)."
        ),
        (
            "  The byes of 2027 are not known here, so one of the weeks is taken off every player "
            "for his team's."
        ),
        "",
        "  The 2027 rookie draft (linear, 2 teams, 2 rounds): not begun yet, 0 of 4 picks made.",
        "  On the clock: pick 1.01 (1 overall), Synthetic Squad.",
        "  Your pick: 1.01 (1 overall). You are on the clock.",
        "",
        (
            "      Best still there                                   Points   Value    Later"
            "    Total    Adds"
        ),
        (
            "   1. Sore Catcher (WR, BUF) [Out]                        217.7  +211.8     +4.3"
            "   +216.1  +160.5"
        ),
        (
            "   2. New Face (WR, KC) [rookie, NFL pick 5]              184.9  +179.0     +7.5"
            "   +186.5  +127.7"
        ),
        "",
    ]
    for note in (
        forecast_rank_note(2027, COMMANDS),
        FORECAST_NOTE,
        SURE_NOTE,
        INJURIES_NOTE,
        forecast_later_note(5),
        ADDS_NOTE,
        NO_GUESS_NOTE,
    ):
        assert note in out
    # Notes for what the board does not show, and for boards ranked by the league's values.
    for note in (UNKNOWN_PICKS_NOTE, UNSIGNED_NOTE, NO_FORECAST_NOTE, NO_GAME_NOTE, RANK_NOTE):
        assert note not in out


def test_a_rookie_of_unknown_pick_and_a_player_with_no_team_are_marked(
    settings: Settings, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = between_seasons(monkeypatch, PRESEASON)
    let_go(fake, "204")
    a_rookie(fake, "302", full_name="Un Listed")
    a_rookie(fake, "303", full_name="Un Drafted")

    assert run(fake, settings, "--top", "9", data=with_2027(season_dataset())) == 0

    out = capsys.readouterr().out
    assert "are not known here" not in out
    assert " Un Listed (WR, KC) [rookie, NFL pick not known] " in out
    assert " Un Drafted (WR, KC) [rookie, undrafted] " in out
    # Nothing says when he came into the NFL.
    assert " New Signing (RB, KC)  " in out
    assert " Sore Catcher (WR) [Out] [Unsigned] " in out
    assert UNKNOWN_PICKS_NOTE in out
    assert UNSIGNED_NOTE in out


@pytest.mark.parametrize(
    ("asked", "counted", "lead"),
    [
        ("1", 1, "and the season after it"),
        ("2", 2, "and the 2 seasons after it"),
        ("8", 5, "and the 5 seasons after it"),
    ],
)
def test_a_board_counts_as_many_later_seasons_as_asked_up_to_the_forecast_s_five(  # noqa: PLR0913, PLR0917 - the fixtures and the case
    settings: Settings,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    asked: str,
    counted: int,
    lead: str,
) -> None:
    fake = between_seasons(monkeypatch)

    assert run(fake, settings, "--seasons", asked, data=season_dataset()) == 0

    out = capsys.readouterr().out
    assert f"  Forecast for 2027, weeks 1 to 17, {lead}, with 2 teams.\n" in out
    assert forecast_later_note(counted) in out
    for other in {1, 2, 5} - {counted}:
        assert forecast_later_note(other) not in out


def test_a_yearly_draft_says_who_can_be_drafted_in_it(
    settings: Settings, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = between_seasons(monkeypatch)
    draft = fake.routes[f"/draft/{RENEWED_DRAFT_ID}"]
    draft["settings"] = draft["settings"] | {"player_type": 0}

    assert run(fake, settings, data=season_dataset()) == 0
    out = capsys.readouterr().out
    assert (
        "  The 2027 draft (linear, 2 teams, 2 rounds, every player not on a roster): not begun"
    ) in out
    assert LIMITED not in out

    draft["settings"] = draft["settings"] | {"player_type": 1}
    assert run(fake, settings, data=season_dataset()) == 0
    out = capsys.readouterr().out
    assert "  The 2027 rookie draft (linear, 2 teams, 2 rounds): not begun yet" in out
    assert f"      {LIMITED}\n" in out


def test_a_rookie_kicker_has_no_forecast_and_a_redraft_league_no_later_seasons(
    settings: Settings, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = between_seasons(monkeypatch, PRESEASON)
    a_rookie(fake, "302")
    fake.routes["/players/nfl"]["302"]["position"] = "K"
    league = fake.routes[LEAGUES_2027][0]
    league |= {
        "settings": league["settings"] | {"type": 0},
        "roster_positions": [*league["roster_positions"], "K"],
    }

    assert run(fake, settings, "--top", "1", data=with_2027(season_dataset())) == 0

    out = capsys.readouterr().out
    assert "  Forecast for 2027, weeks 1 to 17, with 2 teams.\n" in out
    assert "      Not ranked: 1 rookie who has yet to play, with no value.\n" in out
    assert NO_FORECAST_NOTE in out
    (heading,) = (line for line in out.splitlines() if "Best still there" in line)
    assert heading.split() == ["Best", "still", "there", "Points", "Value", "Adds"]
    (first,) = (line for line in out.splitlines() if line.startswith("   1. "))
    assert first.startswith("   1. Sore Catcher (WR, BUF) [Out]  ")
    # A figure under each of the three.
    assert len(first.split("[Out]")[1].split()) == 3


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


def test_the_seasons_before_a_draft_are_read_once_for_every_league(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    loaded: list[tuple[int, Path]] = []

    def load(season: int, cache_dir: Path, cache: object) -> PastSeasons:
        loaded.append((season, cache_dir))
        return PastSeasons(season)

    monkeypatch.setattr(cli, "load_past_seasons", load)
    read = cli.past_reader(settings)

    found = [read(season) for season in (2027, 2027, 2028)]

    assert [past.season for past in found] == [2027, 2027, 2028]
    folder = settings.cache_dir / "nflverse"
    assert loaded == [(2027, folder), (2028, folder)]


def test_a_failed_read_of_the_earlier_seasons_is_said(
    settings: Settings, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = between_seasons(monkeypatch)

    def fail(*_: object) -> PastSeasons:
        raise NflverseError("Could not load nflverse's past seasons: no network")

    monkeypatch.setattr(cli, "load_past_seasons", fail)

    assert run(fake, settings, data=season_dataset()) == 1
    assert "Could not load nflverse's past seasons: no network" in capsys.readouterr().err
