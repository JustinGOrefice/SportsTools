from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

import pytest

from sportstools import cli
from sportstools.cli import main
from sportstools.config import Settings
from sportstools.projections.models import Placement
from sportstools.projections.sources import BASELINE
from sportstools.trades.report import BACK_LINEUPS_NOTE, KEEPER_NOTE, NOTES, dynasty_note
from sportstools.values.report import BACK_NOTE
from tests.fakes import LEAGUE_ID, USER_ID, FakeSleeper, roster_json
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


def trading_sleeper() -> FakeSleeper:
    """The waiver league, with a rival who has three of its free agents and empty slots."""
    sleeper = waiver_sleeper()
    rival = sleeper.routes[f"/league/{LEAGUE_ID}/rosters"][1]
    rival |= {"players": ["201", "202", "203"], "starters": ["0", "202", "201", "203", "0"]}
    return sleeper


def run(sleeper: FakeSleeper, settings: Settings, *argv: str) -> int:
    return main(
        ["trade", *argv], settings=settings, client=sleeper.client(), dataset=waiver_dataset()
    )


def test_a_trade_shows_what_it_does_for_both_teams(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    code = run(
        trading_sleeper(), settings, "--league", "Synthetic", "--give", "Rush", "--get", "wire"
    )

    assert code == 0
    out = capsys.readouterr().out
    assert out.splitlines()[:22] == [
        "Synthetic League (2026), week 15: Synthetic Squad",
        "  A trade with Rival Manager, counted over weeks 15 to 17.",
        "  You give Rush Carrier (RB, DAL).",
        "  You get Wire Wonder (WR, DET).",
        "  Worth making: it clearly adds points to your lineups.",
        "",
        "  For you: +2.1 points, 67% to add points.",
        (
            "    - Week 15: +3.8. In: Wire Wonder (WR, DET). Out: Rush Carrier (RB, DAL), "
            "Flex Option (WR, GB) [Questionable]."
        ),
        "    - Week 16: -5.0. Out: Rush Carrier (RB, DAL).",
        (
            "    - Week 17: +2.6. In: Wire Wonder (WR, DET). Out: Rush Carrier (RB, DAL), "
            "Flex Option (WR, GB) [Questionable]."
        ),
        # Wire Wonder sits on the bench in week 16, where he fills in for a receiver who
        # misses.
        (
            "    - Cover for injuries (+0.8): after the trade your lineups are expected to lose "
            "0.8 points less over these weeks to starters who miss a game after this week, at "
            "the chance that one does: 6% in week 16, rising to 9% by week 17. The figures "
            "count it."
        ),
        (
            "  For Rival Manager: -21.2 points, <1% to add points. By these projections it "
            "costs them."
        ),
        "    - Week 15: -13.5. In: Rush Carrier (RB, DAL). Out: Wire Wonder (WR, DET).",
        "    - Week 16: +5.0. In: Rush Carrier (RB, DAL).",
        "    - Week 17: -13.5. In: Rush Carrier (RB, DAL). Out: Wire Wonder (WR, DET).",
        (
            "    - Cover for injuries (+0.9): after the trade their lineups are expected to lose "
            "0.9 points less over these weeks to starters who miss a game after this week, at "
            "the chance that one does: 6% in week 16, rising to 9% by week 17. The figures "
            "count it."
        ),
        "",
        "  Value above a replacement player                    Value",
        "    Give   Rush Carrier (RB, DAL)                     +14.9",
        "    Get    Wire Wonder (WR, DET)                      +26.7",
        "    In all you give +14.9 and get +26.7, a difference of +11.8.",
        "",
    ]
    for note in NOTES:
        assert note in out
    assert KEEPER_NOTE not in out
    assert "This is a dynasty league" not in out


def test_a_team_that_gets_more_players_than_it_can_hold_drops_one(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    code = run(
        trading_sleeper(),
        settings,
        "--league",
        "Synthetic",
        "--give",
        "Rush Carrier",
        "--get",
        "Wire Wonder",
        "--get",
        "Spare Back",
    )

    assert code == 0
    out = capsys.readouterr().out
    # Tad Ender has no slot of his own, and Last Man would start in week 16. Tad Ender
    # costs a little only as the one who would fill in when two players miss.
    assert (
        "    - Drop Tad Ender (TE, DET) to make room. Losing him costs your lineups 0.4 points "
        "over these weeks, which the figures count; nobody costs less."
    ) in out
    assert "  For you: +18.1 points, >99% to add points." in out
    # The rival had open spots already, so the spot it frees counts no pickup.
    assert "    - The trade frees a roster spot. They have 5 open already" in out


def test_a_later_week_counts_from_that_week(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    code = run(
        trading_sleeper(),
        settings,
        "--league",
        "Synthetic",
        "--week",
        "16",
        "--give",
        "Rush",
        "--get",
        "Wire",
    )

    assert code == 0
    out = capsys.readouterr().out
    assert "Synthetic League (2026), week 16: Synthetic Squad" in out
    assert "  A trade with Rival Manager, counted over weeks 16 to 17." in out


def test_a_dynasty_trade_counts_the_next_seasons(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    sleeper = trading_sleeper()
    sleeper.routes[f"/user/{USER_ID}/leagues/nfl/2026"][0]["settings"] |= {"type": 2}
    sleeper.routes["/players/nfl"]["201"]["age"] = 23

    code = run(
        sleeper,
        settings,
        "--league",
        "Synthetic",
        "--seasons",
        "2",
        "--give",
        "Rush",
        "--get",
        "Wire",
    )

    assert code == 0
    out = capsys.readouterr().out
    assert "  For you: +2.1 points, 67% to add points; +" in out
    assert "  Value above a replacement player                    Value    Later    Total" in out
    assert dynasty_note(2) in out


def test_a_keeper_league_says_its_values_cover_this_season(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    sleeper = trading_sleeper()
    sleeper.routes[f"/user/{USER_ID}/leagues/nfl/2026"][0]["settings"] |= {"type": 1}

    assert run(sleeper, settings, "--league", "Synthetic", "--give", "Rush", "--get", "Wire") == 0

    assert KEEPER_NOTE in capsys.readouterr().out


def test_a_player_on_reserve_who_changes_hands_counts_in_no_lineup(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    code = run(
        trading_sleeper(),
        settings,
        "--league",
        "Synthetic",
        "--give",
        "Hurt Runner",
        "--get",
        "Deep Reserve",
    )

    assert code == 0
    lines = capsys.readouterr().out.splitlines()
    assert "  You give Hurt Runner (RB, SEA) [IR]." in lines
    weeks = [line for line in lines if line.startswith("    - Week")]
    assert len(weeks) == 6
    assert not [line for line in weeks if "Hurt Runner" in line]
    # Giving a player on reserve frees no roster spot, so taking one on needs a drop.
    assert "    - Drop Last Man (WR, DAL) to make room." in "\n".join(lines)
    assert (
        "    Not valued: Hurt Runner (RB, SEA) [IR], with no projection or no slot to start in."
    ) in lines


def test_the_trade_needs_one_league(settings: Settings, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(trading_sleeper(), settings, "--give", "Rush", "--get", "Wire") == 2

    assert capsys.readouterr().err == (
        "error: a trade is in one league. Pass --league with its id, or a part of its name "
        "that no other league has, among: Synthetic League, Commissioner Only.\n"
    )


@pytest.mark.parametrize(
    ("argv", "error"),
    [
        (
            ["--league", "Commissioner", "--give", "Rush", "--get", "Wire"],
            "You have no team in Commissioner Only.",
        ),
        (
            ["--league", "Synthetic", "--give", "Wire", "--get", "Spare"],
            "No player on your team matches 'Wire'.",
        ),
        (
            ["--league", "Synthetic", "--give", "Rush", "--get", "Quinn"],
            "No player on another team in Synthetic League matches 'Quinn'.",
        ),
        # A part of a name that begins inside a word of it is another name.
        (
            ["--league", "Synthetic", "--give", "Carrier", "--get", "Onder"],
            "No player on another team in Synthetic League matches 'Onder'.",
        ),
        (
            ["--league", "Synthetic", "--give", "Arrier", "--get", "Wonder"],
            "No player on your team matches 'Arrier'.",
        ),
        (
            ["--league", "Synthetic", "--give", "ru", "--get", "Wire"],
            "'ru' matches more than one player on your team: Rush Carrier (RB, DAL); Hurt "
            "Runner (RB, SEA). Give more of the name, or the player's Sleeper id.",
        ),
        (
            ["--league", "Synthetic", "--give", "Rush", "--give", "102", "--get", "Wire"],
            "Rush Carrier is named more than once.",
        ),
    ],
)
def test_a_trade_that_cannot_be_looked_at_says_why(
    settings: Settings, capsys: pytest.CaptureFixture[str], argv: list[str], error: str
) -> None:
    assert run(trading_sleeper(), settings, *argv) == 1

    captured = capsys.readouterr()
    assert captured.err == f"error: {error}\n"
    assert captured.out == ""


def test_the_players_to_get_must_be_on_one_team(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    sleeper = trading_sleeper()
    sleeper.routes[f"/league/{LEAGUE_ID}/rosters"].append(
        roster_json(roster_id=3, owner_id=None, starters=["204"], players=["204"], reserve=None)
    )

    trade = ["--give", "Rush", "--get", "Wire", "--get", "Sore"]
    code = run(sleeper, settings, "--league", "Synthetic", *trade)

    assert code == 1
    assert capsys.readouterr().err == (
        "error: A trade here is between two teams, and the players to get are on 2: Rival "
        "Manager, Team 3.\n"
    )


def test_each_side_of_the_trade_is_required(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit) as exc:
        run(trading_sleeper(), settings, "--league", "Synthetic", "--give", "Rush")

    assert exc.value.code == 2
    assert "the following arguments are required: --get" in capsys.readouterr().err


def test_a_player_on_injured_reserve_who_may_return_says_how_the_verdict_counts_him(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    sleeper = trading_sleeper()
    sleeper.routes["/players/nfl"]["204"]["injury_status"] = "IR"
    rival = sleeper.routes[f"/league/{LEAGUE_ID}/rosters"][1]
    rival["players"] = [*rival["players"], "204"]
    dataset = replace(waiver_dataset(), reserve={"204": Placement(2026, 11)})

    code = main(
        ["trade", "--league", "Synthetic", "--give", "Rush", "--get", "Sore Catcher"],
        settings=settings,
        client=sleeper.client(),
        dataset=dataset,
    )

    assert code == 0
    out = capsys.readouterr().out
    assert "    Get    Sore Catcher (WR, BUF) [IR, week 15: 38%]   +17.3" in out.splitlines()
    assert BACK_NOTE in out
    assert BACK_LINEUPS_NOTE in out
