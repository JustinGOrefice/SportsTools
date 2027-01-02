from datetime import UTC, datetime
from pathlib import Path

import pytest

from sportstools import cli
from sportstools.bets.log import write_log
from sportstools.cli import main
from sportstools.config import Settings
from sportstools.exposure.report import NO_BETS
from sportstools.lineup import matchup_report
from sportstools.lineup.alerts import NO_GAME
from sportstools.projections.sources import BASELINE
from tests.bets.builders import bet
from tests.fakes import LEAGUE_ID, FakeSleeper
from tests.test_cli_matchups import FRIDAY, best_ball_league, rival_dataset, with_rival

# Week 15's synthetic games kick off at 18:00 UTC on Sunday 20 December 2026.
SUNDAY = "2026-12-20T18:00:00+00:00"


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    # The figures these tests check were worked out with the baseline's projections.
    return Settings(
        sleeper_username="test_manager",
        cache_dir=tmp_path / "cache",
        bets_file=tmp_path / "bets.csv",
        projection_source=BASELINE,
    )


@pytest.fixture(autouse=True)
def friday(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cli, "current_time", lambda: FRIDAY)


def run(sleeper: FakeSleeper, settings: Settings, *argv: str) -> int:
    return main(
        ["exposure", *argv], settings=settings, client=sleeper.client(), dataset=rival_dataset()
    )


def test_exposure_lists_each_game_with_the_starters_and_the_bets_on_it(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    with_rival(sleeper)
    write_log(
        settings.bets_file,
        [
            bet(id=1, kickoff=SUNDAY, point=-3.5),
            bet(
                id=2,
                event="Parlay: Chiefs and Bills",
                kickoff=None,
                market="parlay",
                selection="Chiefs ML + Bills ML",
                point=None,
                odds=250,
                stake=10,
                book="draftkings",
            ),
            bet(id=3, result="lost", settled="2026-12-13T16:00:00-05:00"),
        ],
    )

    assert run(sleeper, settings) == 0

    out = capsys.readouterr().out
    assert out.startswith(
        "Exposure in week 15 of 2026: what rides on each game, as the lineups are set and the "
        "bets stand\n\nOpen bets: 2, with $30.00 of your own money on them.\n\n"
    )
    # The rival in the made-up league starts players of his own in both of its games.
    assert (
        "\n".join(
            [
                "Games still to finish",
                "  DAL at KC, Sun Dec 20, 1:00 PM EST",
                "    For you: 22.9 points to come",
                # Weighed by how far each one's score moves the chance to win.
                "      Rush Carrier (RB, DAL): 4.8 in Synthetic League (chance to win 4% to 10%)",
                "      Quinn Backer (QB, KC): 18.1 in Synthetic League (chance to win 4% to 9%)",
                "    Against you: 20.2 points to come",
                "      Rival Back (RB, KC): 3.4 in Synthetic League (chance to win 10% to 4%)",
                "      Rival Passer (QB, DAL): 16.8 in Synthetic League (chance to win 9% to 4%)",
                "    Open bets: $20.00 of your own money, to win $18.18",
                "      #1 Kansas City Chiefs -3.5 -110 at FanDuel, $20.00",
                "  BUF at MIA, Sun Dec 20, 1:00 PM EST",
            ]
        )
        in out
    )
    assert (
        "Open bets on no game above\n"
        "  #2 open: Chiefs ML + Bills ML (parlay) +250 at DraftKings, $10.00\n"
    ) in out
    assert "#3" not in out
    assert "Leagues left out\n  Commissioner Only: You have no team in this league.\n" in out
    assert "call 1-800-GAMBLER" in out


def test_exposure_lists_a_bet_on_a_starter_s_son_as_his_own(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    with_rival(sleeper)
    players = sleeper.routes["/players/nfl"]
    players["301"] = players["101"] | {"player_id": "301", "full_name": "Quinn Backer Jr."}
    on_father = bet(
        id=1,
        kickoff=SUNDAY,
        market="player_pass_yds",
        selection="Over",
        point=250.5,
        player="Quinn Backer",
    )
    on_son = on_father.model_copy(update={"id": 2, "player": "Quinn Backer Jr."})
    write_log(settings.bets_file, [on_father, on_son])

    assert run(sleeper, settings) == 0

    out = capsys.readouterr().out
    assert "; 1 open bet on him (#1): $20.00 of your own money, to win $18.18\n" in out
    assert (
        "  Quinn Backer Jr., in no lineup, in DAL at KC: 1 open bet on him (#2): $20.00 of your "
        "own money, to win $18.18\n"
    ) in out


def test_exposure_without_a_bet_log_counts_the_lineups_alone(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    with_rival(sleeper)

    assert run(sleeper, settings, "--league", "Synthetic") == 0

    out = capsys.readouterr().out
    assert f"\n\n{NO_BETS}\n\nGames still to finish\n" in out
    assert "Commissioner Only" not in out
    assert "1-800-GAMBLER" not in out


def test_exposure_counts_the_games_on_after_every_kickoff(
    sleeper: FakeSleeper,
    settings: Settings,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # An hour after every game of the made-up week kicked off at once, as on a Monday
    # night: `matchups` has nothing left to choose, and the games still ride on.
    monkeypatch.setattr(cli, "current_time", lambda: datetime(2026, 12, 20, 19, tzinfo=UTC))
    with_rival(sleeper)

    assert run(sleeper, settings) == 0

    out = capsys.readouterr().out
    assert "  DAL at KC, on now\n" in out
    assert " scored and " in out
    assert matchup_report.LOCKED not in out


def test_exposure_leaves_out_a_team_without_a_playoff_game_with_start_sit_s_reason(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    # Week 15 is the league's first playoff week. Sleeper pairs the rival and not you.
    with_rival(sleeper)
    sleeper.routes[f"/league/{LEAGUE_ID}/matchups/15"][0]["matchup_id"] = None

    assert run(sleeper, settings, "--league", "Synthetic") == 0

    assert f"Leagues left out\n  Synthetic League: {NO_GAME}\n" in capsys.readouterr().out


def test_exposure_stops_at_a_bet_log_it_cannot_read(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    settings.bets_file.write_text("not,a,bet,log\n1,2,3,4\n")

    assert run(sleeper, settings) == 1

    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err.startswith("error: ")


def test_exposure_leaves_out_a_best_ball_league_and_the_median_game(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    # A best-ball league has no starters set, so nothing rides on them yet.
    best_ball_league(sleeper)
    leagues = sleeper.routes["/user/900000000000000001/leagues/nfl/2026"]
    leagues[0]["settings"]["league_average_match"] = 1

    assert run(sleeper, settings, "--league", "Synthetic") == 0

    out = capsys.readouterr().out
    assert f"Leagues left out\n  Synthetic League: {matchup_report.BEST_BALL}\n" in out
    assert "top half" not in out
