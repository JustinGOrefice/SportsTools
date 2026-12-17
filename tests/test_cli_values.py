from datetime import UTC, datetime
from pathlib import Path

import pytest

from sportstools import cli
from sportstools.cli import main
from sportstools.config import Settings
from sportstools.projections.sources import BASELINE
from sportstools.values.report import NOTES
from tests.fakes import LEAGUE_ID, FakeSleeper
from tests.waivers.builders import waiver_dataset, waiver_sleeper


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    # The figures these tests check were worked out with the baseline's projections.
    return Settings(
        sleeper_username="test_manager", cache_dir=tmp_path / "cache", projection_source=BASELINE
    )


@pytest.fixture(autouse=True)
def friday(monkeypatch: pytest.MonkeyPatch) -> None:
    # Before week 15's games, which kick off on Sunday 20 December.
    monkeypatch.setattr(cli, "current_time", lambda: datetime(2026, 12, 18, 12, tzinfo=UTC))


def run(sleeper: FakeSleeper, settings: Settings, *argv: str) -> int:
    return main(
        ["values", *argv], settings=settings, client=sleeper.client(), dataset=waiver_dataset()
    )


def test_values_lists_your_players_and_the_leagues_best(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(waiver_sleeper(), settings, "--top", "4") == 0

    out = capsys.readouterr().out
    assert out.splitlines()[:19] == [
        "Synthetic League (2026): Synthetic Squad",
        "  Values for weeks 15 to 17, with 2 teams.",
        (
            "  Replacement level: QB 0.0 (the 3rd best); RB 0.0 (the 3rd best); "
            "TE 0.0 (the 3rd best); WR 10.3 (the 5th best)."
        ),
        "",
        "      Your players                             Points   Value  Plays",
        "      Quinn Backer (QB, KC)                      54.5   +54.5   3 wk",
        "      Sam Signal (QB, BUF)                       45.0   +45.0   3 wk",
        "      Wade Receiver (WR, MIA)                    52.4   +42.0   3 wk",
        "      Tad Ender (TE, DET)                        19.3   +19.3   2 wk",
        "      Rush Carrier (RB, DAL)                     14.9   +14.9   3 wk",
        "      Flex Option (WR, GB) [Questionable]        21.9   +11.6   2 wk",
        "      Last Man (WR, DAL)                         10.3    +0.0   3 wk",
        "      Not valued: 2 with no projection or no slot to start in.",
        "",
        "      The 4 most valuable in the league        Points   Value  Plays",
        "   1. Quinn Backer (QB, KC)                      54.5   +54.5   3 wk  yours",
        "   2. Sam Signal (QB, BUF)                       45.0   +45.0   3 wk  yours",
        "   3. Wade Receiver (WR, MIA)                    52.4   +42.0   3 wk  yours",
        "   4. Sore Catcher (WR, BUF) [Out]               45.8   +35.5   2 wk  free agent",
    ]
    assert "Commissioner Only (2026)\n  You have no team in this league." in out
    for note in NOTES:
        assert note in out


def test_a_player_on_another_team_is_marked_as_taken(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    sleeper = waiver_sleeper()
    sleeper.routes[f"/league/{LEAGUE_ID}/rosters"][1] |= {"players": ["201"], "starters": []}

    assert run(sleeper, settings, "--league", "Synthetic", "--top", "5") == 0

    out = capsys.readouterr().out
    fifth = next(line for line in out.splitlines() if line.startswith("   5. "))
    assert fifth.startswith("   5. Wire Wonder (WR, DET)")
    assert fifth.endswith("  on another team")
    assert "Commissioner Only" not in out


@pytest.mark.parametrize("top", ["0", "-2", "many"])
def test_top_must_be_a_whole_number_of_one_or_more(
    settings: Settings, capsys: pytest.CaptureFixture[str], top: str
) -> None:
    with pytest.raises(SystemExit) as exc:
        run(waiver_sleeper(), settings, "--top", top)

    assert exc.value.code == 2
    assert "is not a whole number of 1 or more" in capsys.readouterr().err
