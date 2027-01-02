from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

import pytest

from sportstools import cli
from sportstools.cli import main
from sportstools.config import Settings
from sportstools.projections.models import Placement
from sportstools.projections.sources import BASELINE
from sportstools.values.picks import NO_ROUNDS
from sportstools.values.report import BACK_NOTE, NOTES, THIS_SEASON_NOTE, later_note
from sportstools.waivers.report import dynasty_note
from tests.fakes import LEAGUE_ID, USER_ID, FakeSleeper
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
        "      Flex Option (WR, GB) [Questionable]        20.7   +10.4   2 wk",
        "      Last Man (WR, DAL)                         10.3    +0.0   3 wk",
        "      Not valued: 2 with no projection or no slot to start in.",
        "",
        "      The 4 most valuable in the league        Points   Value  Plays",
        "   1. Quinn Backer (QB, KC)                      54.5   +54.5   3 wk  yours",
        "   2. Sam Signal (QB, BUF)                       45.0   +45.0   3 wk  yours",
        "   3. Wade Receiver (WR, MIA)                    52.4   +42.0   3 wk  yours",
        # Over the two weeks he may play the fifth best receiver scores 6.9, not 10.3.
        "   4. Sore Catcher (WR, BUF) [Out]               45.8   +38.9   2 wk  free agent",
    ]
    assert (
        "One who is ruled out is set against the replacement player only from the first week he "
        "may play, or on injured reserve at the chance that he is back by each week, so his value "
        "is not his points less the level shown."
    ) in out
    assert "Commissioner Only (2026)\n  You have no team in this league." in out
    for note in NOTES:
        assert note in out
    assert THIS_SEASON_NOTE in out
    assert "In a dynasty league" not in out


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


def test_more_than_the_league_values_lists_them_all_and_says_how_many(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(waiver_sleeper(), settings, "--league", "Synthetic", "--top", "500") == 0

    lines = capsys.readouterr().out.splitlines()
    ranked = [line for line in lines if line[:5].strip().removesuffix(".").isdigit()]
    title = f"      The {len(ranked)} most valuable in the league "
    assert any(line.startswith(title) for line in lines)
    assert len(ranked) < 500


@pytest.mark.parametrize("top", ["0", "-2", "many"])
def test_top_must_be_a_whole_number_of_one_or_more(
    settings: Settings, capsys: pytest.CaptureFixture[str], top: str
) -> None:
    with pytest.raises(SystemExit) as exc:
        run(waiver_sleeper(), settings, "--top", top)

    assert exc.value.code == 2
    assert "is not a whole number of 1 or more" in capsys.readouterr().err


def test_a_dynasty_league_adds_the_next_seasons(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    sleeper = waiver_sleeper()
    sleeper.routes[f"/user/{USER_ID}/leagues/nfl/2026"][0]["settings"] |= {"type": 2}
    players = sleeper.routes["/players/nfl"]
    players["201"]["age"] = 22
    players["204"]["age"] = 31

    assert run(sleeper, settings, "--league", "Synthetic", "--top", "5") == 0

    out = capsys.readouterr().out
    assert out.splitlines()[:24] == [
        "Synthetic League (2026): Synthetic Squad",
        "  Values for weeks 15 to 17 and the seasons after this one, with 2 teams.",
        (
            "  Replacement level: QB 0.0 (the 3rd best); RB 0.0 (the 3rd best); TE 0.0 (the"
            " 3rd best); WR 10.3 (the 5th best)."
        ),
        "",
        (
            "      Your players                             Points   Value  Plays Seasons   "
            " Later    Total"
        ),
        (
            "      Quinn Backer (QB, KC)                      54.5   +54.5   3 wk     8.9 "
            " +1124.3  +1178.8"
        ),
        (
            "      Sam Signal (QB, BUF)                       45.0   +45.0   3 wk     8.9  "
            " +928.8   +973.8"
        ),
        (
            "      Wade Receiver (WR, MIA)                    52.4   +42.0   3 wk     7.7  "
            " +562.8   +604.9"
        ),
        (
            "      Tad Ender (TE, DET)                        19.3   +19.3   2 wk     6.8  "
            " +481.7   +500.9"
        ),
        (
            "      Flex Option (WR, GB) [Questionable]        20.7   +10.4   2 wk     7.7  "
            " +260.7   +271.1"
        ),
        (
            "      Rush Carrier (RB, DAL)                     14.9   +14.9   3 wk     5.5  "
            " +181.0   +195.9"
        ),
        # Sleeper gives him no age.
        (
            "      Last Man (WR, DAL)                         10.3    +0.0   3 wk       -     "
            "   -     +0.0"
        ),
        "      Not valued: 2 with no projection or no slot to start in.",
        "",
        "      Your rookie picks",
        f"      {NO_ROUNDS}",
        "",
        (
            "      The 5 most valuable in the league        Points   Value  Plays Seasons   "
            " Later    Total"
        ),
        (
            "   1. Quinn Backer (QB, KC)                      54.5   +54.5   3 wk     8.9 "
            " +1124.3  +1178.8  yours"
        ),
        # The young receiver passes players worth more this season, one of them 31.
        (
            "   2. Wire Wonder (WR, DET)                      37.0   +26.7   2 wk    10.2  "
            " +993.8  +1020.4  free agent"
        ),
        (
            "   3. Sam Signal (QB, BUF)                       45.0   +45.0   3 wk     8.9  "
            " +928.8   +973.8  yours"
        ),
        (
            "   4. Wade Receiver (WR, MIA)                    52.4   +42.0   3 wk     7.7  "
            " +562.8   +604.9  yours"
        ),
        (
            "   5. Sore Catcher (WR, BUF) [Out]               45.8   +38.9   2 wk     4.5  "
            " +545.9   +584.9  free agent"
        ),
        "",
    ]
    assert later_note(None) in out
    assert THIS_SEASON_NOTE not in out


def test_seasons_caps_the_later_seasons_counted(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    sleeper = waiver_sleeper()
    sleeper.routes[f"/user/{USER_ID}/leagues/nfl/2026"][0]["settings"] |= {"type": 2}
    sleeper.routes["/players/nfl"]["201"]["age"] = 22

    assert run(sleeper, settings, "--league", "Synthetic", "--seasons", "1") == 0

    out = capsys.readouterr().out
    assert "Values for weeks 15 to 17 and up to 1 season after this one" in out
    # One season counts, and the seasons he may play are still projected in full.
    assert "Quinn Backer (QB, KC)                      54.5   +54.5   3 wk     8.9" in out
    assert later_note(1) in out


def test_waivers_in_a_dynasty_league_say_the_cap_on_the_seasons_counted(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    sleeper = waiver_sleeper()
    sleeper.routes[f"/user/{USER_ID}/leagues/nfl/2026"][0]["settings"] |= {"type": 2}

    code = main(
        ["waivers", "--league", "Synthetic", "--seasons", "2"],
        settings=settings,
        client=sleeper.client(),
        dataset=waiver_dataset(),
    )

    assert code == 0
    out = capsys.readouterr().out
    assert dynasty_note(2) in out


def test_a_player_on_injured_reserve_counts_from_the_week_he_may_return(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    """Sore Catcher went on injured reserve in week 11. BUF's games in weeks 11 to 14 are the
    four he misses, so he may play from week 15, at 19% then, 32% in week 16 and 38% by week 17."""
    sleeper = waiver_sleeper()
    sleeper.routes["/players/nfl"]["204"]["injury_status"] = "IR"
    dataset = replace(waiver_dataset(), reserve={"204": Placement(2026, 11)})

    code = main(
        ["values", "--league", "Synthetic", "--top", "12"],
        settings=settings,
        client=sleeper.client(),
        dataset=dataset,
    )

    assert code == 0
    out = capsys.readouterr().out
    # The fifth best receiver scores 10.3 over the three weeks, and 3.1 of it at those chances.
    assert "WR 10.3 (the 5th best)" in out
    assert (
        "   6. Sore Catcher (WR, BUF) [IR, week 15: 38%]   20.4   +17.3   3 wk  free agent"
    ) in out.splitlines()
    assert BACK_NOTE in out
    assert (
        "The replacement player's points in each week count at the same chance, since a team "
        "starts somebody else until he is back."
    ) in BACK_NOTE


def test_injured_reserve_without_the_week_he_went_on_it_counts_nothing(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    sleeper = waiver_sleeper()
    sleeper.routes["/players/nfl"]["204"]["injury_status"] = "IR"

    assert run(sleeper, settings, "--league", "Synthetic", "--top", "30") == 0

    out = capsys.readouterr().out
    assert (
        "  11. Sore Catcher (WR, BUF) [IR]                 0.0    +0.0   0 wk  free agent"
    ) in out.splitlines()
    assert BACK_NOTE not in out
