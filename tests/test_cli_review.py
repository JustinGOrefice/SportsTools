"""The review command, run on made-up weeks and a stand-in for Sleeper."""

from collections.abc import Callable
from dataclasses import replace
from datetime import timedelta
from pathlib import Path

import pytest

from sportstools import cli
from sportstools.cli import main
from sportstools.config import Settings
from sportstools.projections.models import Dataset, Schedule
from sportstools.projections.nflverse import NflverseError
from sportstools.projections.sources import BASELINE
from sportstools.review import draft_report, trade_report, waiver_report
from sportstools.review.report import NOTES
from sportstools.weekly import NO_CALENDAR, not_under_way
from tests.fakes import LEAGUE_ID, USER_ID, FakeSleeper, league_json, standard_dataset
from tests.review.builders import (
    DRAFT_ID,
    cut_each_week,
    draft_json,
    draft_sleeper,
    review_dataset,
    review_sleeper,
    traded_picks_json,
    without_game,
)
from tests.review.trade_builders import trade_sleeper, transactions_path
from tests.review.waiver_builders import waiver_moves_dataset, waiver_moves_sleeper
from tests.test_cli_matchups import FRIDAY
from tests.waivers.builders import waiver_dataset

FOOTER = "\n".join(
    (
        *NOTES,
        (
            "Player and team statistics, schedules, rosters and injury reports: "
            "nflverse (CC BY 4.0). "
            "Player ids: DynastyProcess."
        ),
    )
)


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    # The figures these tests check were worked out with the baseline's projections.
    return Settings(
        sleeper_username="test_manager", cache_dir=tmp_path / "cache", projection_source=BASELINE
    )


@pytest.fixture(autouse=True)
def friday(monkeypatch: pytest.MonkeyPatch) -> None:
    """Before week 15's games, which what a player is worth today counts until they kick off."""
    monkeypatch.setattr(cli, "current_time", lambda: FRIDAY)


@pytest.fixture
def sleeper() -> FakeSleeper:
    return review_sleeper()


@pytest.fixture
def review(sleeper: FakeSleeper, settings: Settings) -> Callable[..., int]:
    def run(*options: str, dataset: Dataset | None = None) -> int:
        return main(
            ["review", *options],
            settings=settings,
            client=sleeper.client(),
            dataset=dataset or review_dataset(),
        )

    return run


def test_review_grades_every_finished_week_of_every_league(
    review: Callable[..., int], capsys: pytest.CaptureFixture[str]
) -> None:
    assert review() == 0

    captured = capsys.readouterr()
    assert captured.err == ""
    assert captured.out == (
        "Review of the lineups you set in weeks 1 to 14 of 2026\n"
        "Projections: the baseline, an average of each player's recent games.\n"
        "\n"
        "Synthetic League (2026): Synthetic Squad\n"
        "  3 weeks reviewed, from week 5 to week 14.\n"
        "  Your lineups scored 193.58 points. The best lineup there was each week comes to "
        "212.18, so 18.60 points stayed on your bench, 6.20 a week: you got 91% of what was "
        "there.\n"
        "  The tool's lineups would have scored 196.08, which is 2.50 more than yours, 0.83 a "
        "week, and 92% of what was there. That difference is made of:\n"
        "    -3.50 from 2 calls between two players who both played. The tool's pick "
        "outscored yours 1 time, and yours outscored its pick 1 time. It stated 69% on "
        "average for its picks.\n"
        "    +6.00 from replacing 1 starter of yours who did not play. The replay only knows "
        "that afterwards, where the tool sits a player once Sleeper lists him as out.\n"
        "  Record: 1-1 as played. With the tool's lineups against the same opponents' "
        "scores: 2-0. With the best lineups: 2-0.\n"
        "\n"
        "  Week     Yours      Best  On bench      Tool  Tool - yours  Result\n"
        "     5     59.00     71.60     12.60     67.50         +8.50  Lost 59.00 to 60.00\n"
        "    13     67.42     67.42      0.00     67.42         +0.00  Won 67.42 to 50.00\n"
        "    14     67.16     73.16      6.00     61.16         -6.00\n"
        "\n"
        "  Week 5\n"
        "    The tool would have started\n"
        "      Flex Option (WR, 12.50) at FLEX in place of Tad Ender (TE, 4.00): +8.50. It "
        "stated 55%.\n"
        "    The best lineup started\n"
        "      Hurt Runner (RB, 9.10) at RB in place of Rush Carrier (RB, 5.00): +4.10\n"
        "      Flex Option (WR, 12.50) at FLEX in place of Tad Ender (TE, 4.00): +8.50\n"
        "  Week 13: you set the best lineup there was, and the tool would have set the same "
        "one.\n"
        "  Week 14\n"
        "    The tool would have started\n"
        "      Hurt Runner (RB, 6.00) at RB in place of Rush Carrier (RB), who did not play: "
        "+6.00\n"
        "      Flex Option (WR, 3.00) at FLEX in place of Tad Ender (TE, 15.00): -12.00. It "
        "stated 84%.\n"
        "    The best lineup started\n"
        "      Hurt Runner (RB, 6.00) at RB in place of Rush Carrier (RB), who did not play: "
        "+6.00\n"
        "\n"
        "Commissioner Only (2026)\n"
        "  You have no team in this league.\n"
        "\n"
        f"{FOOTER}\n"
    )


def test_review_of_one_week_and_one_league(
    review: Callable[..., int], capsys: pytest.CaptureFixture[str]
) -> None:
    assert review("--week", "13", "--league", "synthetic") == 0

    out = capsys.readouterr().out
    assert out.startswith(
        "Review of the lineups you set in week 13 of 2026\n"
        "Projections: the baseline, an average of each player's recent games.\n"
        "\n"
        "Synthetic League (2026): Synthetic Squad\n"
        "  1 week reviewed: week 13.\n"
        "  Your lineups scored 67.42 points, and no lineup you could have set would have "
        "scored more.\n"
        "  The tool's lineups would have scored 67.42, the same as yours: it would have "
        "started the same players.\n"
        "  Record: 1-0 as played. With the tool's lineups against the same opponents' "
        "scores: 1-0. With the best lineups: 1-0.\n"
    )
    assert "Commissioner Only" not in out


def test_review_uses_the_source_asked_for(
    review: Callable[..., int], capsys: pytest.CaptureFixture[str]
) -> None:
    assert review("--source", "model") == 0

    out = capsys.readouterr().out
    assert (
        "\nProjections: the usage model, built from snaps, targets, carries, the matchup and "
        "team totals.\n"
    ) in out


def test_review_uses_the_source_the_setting_names(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    code = main(
        ["review"],
        settings=replace(settings, projection_source="model"),
        client=sleeper.client(),
        dataset=review_dataset(),
    )

    assert code == 0
    assert "\nProjections: the usage model, " in capsys.readouterr().out


def test_review_needs_a_finished_week(
    review: Callable[..., int], sleeper: FakeSleeper, capsys: pytest.CaptureFixture[str]
) -> None:
    standard = standard_dataset()
    unplayed = Schedule(game for game in standard.schedule.games if not game.played)

    code = review(dataset=Dataset(standard.logs, standard.positions, unplayed))

    assert code == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == (
        "error: no week of 2026 is finished yet, so there is nothing to review.\n"
    )
    assert not [path for path in sleeper.requests if "/matchups/" in path]


def test_review_of_a_week_that_is_not_finished(
    review: Callable[..., int], capsys: pytest.CaptureFixture[str]
) -> None:
    assert review("--week", "15") == 1

    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == (
        "error: week 15 of 2026 is not finished, or nflverse has not published its results "
        "yet. Pass --week to choose another.\n"
    )


def test_review_of_a_week_after_a_league_s_last(
    review: Callable[..., int], sleeper: FakeSleeper, capsys: pytest.CaptureFixture[str]
) -> None:
    # Four teams play two rounds, so the playoffs of weeks 12 and 13 end in week 13.
    ends = {"playoff_week_start": 12, "playoff_teams": 4}
    leagues = sleeper.routes[f"/user/{USER_ID}/leagues/nfl/2026"]
    leagues[0] = league_json(settings=league_json()["settings"] | ends)

    assert review("--week", "14", "--league", "synthetic") == 1
    captured = capsys.readouterr()
    assert review("--week", "14") == 0
    both = capsys.readouterr().out

    assert captured.out == ""
    assert captured.err == (
        "error: week 14 of 2026 comes after the last week of every league reviewed, so there "
        "is nothing to review. Pass --week to choose another.\n"
    )
    # The other league counts week 14, so it is reviewed, and the first says why it is not.
    assert both.startswith("Review of the lineups you set in week 14 of 2026\n")
    assert (
        "Synthetic League (2026): Synthetic Squad\n"
        "  Week 14 comes after this league's last week, week 13, so it is not reviewed.\n"
    ) in both


ENDED = "  This league's last week was week 13, so nothing after it is graded here."


# Each review's fake Sleeper and statistics, and the teams whose own weeks it keeps.
CUT_REVIEWS: dict[str, tuple[Callable[[], FakeSleeper], Callable[[], Dataset], tuple[int, ...]]] = {
    "draft": (draft_sleeper, waiver_dataset, (1,)),
    "trades": (trade_sleeper, waiver_dataset, (1, 2)),
    "waivers": (waiver_moves_sleeper, waiver_moves_dataset, (1, 2)),
}


@pytest.mark.parametrize("kind", list(CUT_REVIEWS))
def test_reviews_of_a_league_that_cut_a_team_each_week_say_from_when_nothing_is_graded(
    settings: Settings, capsys: pytest.CaptureFixture[str], kind: str
) -> None:
    """Sleeper lists it as complete, and shows the teams it cut with players again after
    week 13, once it was down to its winner. The other league counts week 14."""
    fake, dataset, keep = CUT_REVIEWS[kind]
    sleeper = fake()
    cut_each_week(sleeper, range(1, 15), keep=keep, back=True)

    code = main(
        ["review", kind, "--league", "synthetic"],
        settings=settings,
        client=sleeper.client(),
        dataset=dataset(),
    )
    alone = capsys.readouterr()
    code_both = main(
        ["review", kind], settings=settings, client=sleeper.client(), dataset=dataset()
    )
    both = capsys.readouterr().out

    assert (code, code_both, alone.err) == (0, 0, "")
    # Reviewed alone, the league heads the review with its own weeks.
    assert alone.out.splitlines()[1] == "Graded on weeks 1 to 13."
    assert ENDED not in alone.out
    assert both.splitlines()[1] == "Graded on weeks 1 to 14."
    assert ENDED in both.split("\n\nCommissioner Only")[0]


def test_review_of_a_week_after_a_league_that_cut_a_team_each_week_ended(
    review: Callable[..., int], sleeper: FakeSleeper, capsys: pytest.CaptureFixture[str]
) -> None:
    cut_each_week(sleeper, range(1, 15))

    assert review("--week", "14", "--league", "synthetic") == 1
    alone = capsys.readouterr()
    assert review() == 0
    season = capsys.readouterr().out

    assert alone.err == (
        "error: week 14 of 2026 comes after the last week of every league reviewed, so there "
        "is nothing to review. Pass --week to choose another.\n"
    )
    assert "  2 weeks reviewed, from week 5 to week 13.\n" in season


def test_review_is_listed_with_the_other_commands(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit):
        main(["--help"])

    assert "review" in capsys.readouterr().out


def test_review_names_each_kind_in_its_help(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit):
        main(["review", "--help"])

    out = capsys.readouterr().out
    for kind in ("LINEUPS", "DRAFT", "TRADES", "WAIVERS"):
        assert f"{{{kind}}}" not in out
        assert f"{kind.lower()}," in out


DRAFT_FOOTER = "\n".join(
    (
        *draft_report.NOTES,
        (
            "Player and team statistics, schedules, rosters and injury reports: "
            "nflverse (CC BY 4.0). "
            "Player ids: DynastyProcess."
        ),
    )
)


@pytest.fixture
def draft(settings: Settings) -> Callable[..., int]:
    def run(*options: str, dataset: Dataset | None = None) -> int:
        return main(
            ["review", "draft", *options],
            settings=settings,
            client=draft_sleeper().client(),
            dataset=dataset or waiver_dataset(),
        )

    return run


def test_review_draft_grades_the_picks_made_in_every_league(
    draft: Callable[..., int], capsys: pytest.CaptureFixture[str]
) -> None:
    assert draft() == 0

    captured = capsys.readouterr()
    assert captured.err == ""
    assert captured.out == (
        "Review of your teams' picks in the 2026 drafts\n"
        "Graded on weeks 1 to 14.\n"
        "\n"
        "Synthetic League (2026): Synthetic Squad\n"
        "  A snake draft of 5 rounds and 2 teams.\n"
        "  Your team made 5 picks. The 3 with a going rate have scored 420.00 points where the "
        "going rate comes to 718.09, so they are 298.09 behind it. That is 2nd of the 2 "
        "teams.\n"
        "  0 beat the going rate and 3 fell short of it. The best against it was Wade "
        "Receiver in round 1 (-4.67), and the worst Last Man in round 5 (-221.67).\n"
        "  With the results in hand, 2 of your 5 graded picks were the best left at their "
        "position, and a player of the same position still on the board outscored the other "
        "3.\n"
        "  On draft day your picks' places were worth 130.70, and the players are worth 112.33 "
        "today: -18.37. The one that fell most was Flex Option (-16.25).\n"
        "\n"
        "  Pick   Player                               Points  Games  Going rate  Against it"
        "  Best still on the board at his position\n"
        "  1.01   Wade Receiver (WR)                   245.00     14      249.67       -4.67"
        "  Sore Catcher 336.00, picked 1.02, and 1 other scored more too\n"
        "  2.02   Flex Option (WR)                     147.00     14      218.75      -71.75"
        "  Wire Wonder 266.00, picked 3.02\n"
        "  3.01   Rush Carrier (RB)                     70.00     14                        "
        "  Spare Back 126.00, picked 4.01\n"
        "  4.02   Sam Signal (QB)                      207.20     14                        "
        "  nobody scored more\n"
        "  5.01   Last Man (WR)                         28.00     14      249.67     -221.67"
        "  nobody scored more\n"
        "\n"
        "  Draft day against today\n"
        "  Today is what the player is worth over a replacement player for the rest of this "
        "season, by the tool's values. Draft day is what the pick's place at the position is "
        "worth today: the third running back taken is set against today's third most valuable "
        "running back.\n"
        "  Pick   Player                               Draft day           Today    Change\n"
        "  1.01   Wade Receiver (WR)                       42.04           42.04     +0.00\n"
        "  2.02   Flex Option (WR)                         26.65           10.40    -16.25\n"
        "  3.01   Rush Carrier (RB)                        17.01           14.89     -2.12\n"
        "  4.02   Sam Signal (QB)                          45.00           45.00     +0.00\n"
        "  5.01   Last Man (WR)                             0.00            0.00     +0.00\n"
        "\n"
        "Commissioner Only (2026)\n"
        "  You have no team in this league.\n"
        "\n"
        f"{DRAFT_FOOTER}\n"
    )


def test_review_draft_says_when_a_league_keeps_its_players(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    sleeper = draft_sleeper()
    dynasty = league_json(settings={"type": 2}, previous_league_id="800000000000000009")
    sleeper.routes[f"/user/{USER_ID}/leagues/nfl/2026"] = [dynasty]

    code = main(
        ["review", "draft"], settings=settings, client=sleeper.client(), dataset=waiver_dataset()
    )

    assert code == 0
    out = capsys.readouterr().out
    assert f"\n  {draft_report.CARRIED_OVER_NOTE}\n" in out
    # A dynasty league's draft day against today counts the seasons after this one, and its
    # rookie draft's picks go by what rookies taken there went on to add.
    assert f"\n\n  {draft_report.LATER_KEEPER_NOTE}\n\n" in out
    assert "the seasons after it, by the tool's values. Draft day is what the rookies" in out


def test_review_draft_shows_each_draft_of_a_league(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    sleeper = draft_sleeper()
    sleeper.routes[f"/league/{LEAGUE_ID}/drafts"] = [
        draft_json(draft_id="700000000000000002", type="auction"),
        draft_json(),
    ]
    sleeper.routes["/draft/700000000000000002/picks"] = []

    code = main(
        ["review", "draft", "--league", "synthetic"],
        settings=settings,
        client=sleeper.client(),
        dataset=waiver_dataset(),
    )

    assert code == 0
    out = capsys.readouterr().out
    assert out.startswith(
        "Review of your teams' picks in the 2026 drafts\n"
        "Graded on weeks 1 to 14.\n"
        "\n"
        "Synthetic League (2026): Synthetic Squad\n"
        "  An auction draft of 5 rounds and 2 teams.\n"
        "  This was an auction draft. Prices are not reviewed yet.\n"
        "\n"
        "  A snake draft of 5 rounds and 2 teams.\n"
        "  Your team made 5 picks. "
    )
    assert "Commissioner Only" not in out


def test_review_draft_shows_the_picks_traded_for_and_traded_away(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    sleeper = draft_sleeper()
    sleeper.routes[f"/draft/{DRAFT_ID}/picks"] = traded_picks_json()

    code = main(
        ["review", "draft", "--league", "synthetic"],
        settings=settings,
        client=sleeper.client(),
        dataset=waiver_dataset(),
    )

    assert code == 0
    header = (
        "  Pick   Player                               Points  Games  Going rate  Against it"
        "  Best still on the board at his position\n"
    )
    assert capsys.readouterr().out == (
        "Review of your teams' picks in the 2026 drafts\n"
        "Graded on weeks 1 to 14.\n"
        "\n"
        "Synthetic League (2026): Synthetic Squad\n"
        "  A snake draft of 5 rounds and 2 teams.\n"
        "  Your team made 5 picks. The 3 with a going rate have scored 658.00 points where "
        "the going rate comes to 657.42, so they are 0.58 ahead of it. That is 1st of the 2 "
        "teams.\n"
        "  Your team made 1 of those picks with a pick it traded for, and traded 1 pick of its "
        "own away.\n"
        "  1 beat the going rate and 2 fell short of it. The best against it was Wire Wonder "
        "in round 3 (+77.00), and the worst Flex Option in round 2 (-71.75).\n"
        "  With the results in hand, 2 of your 5 graded picks were the best left at their "
        "position, and a player of the same position still on the board outscored the other "
        "3.\n"
        "  On draft day your picks' places were worth 141.10, and the players are worth 138.98 "
        "today: -2.12. The one that rose most was Wire Wonder (+16.25), and the one that fell "
        "most was Flex Option (-16.25).\n"
        "\n"
        f"{header}"
        "  1.01   Wade Receiver (WR)                   245.00     14      249.67       -4.67"
        "  Sore Catcher 336.00, picked 1.02, and 1 other scored more too\n"
        "  2.02   Flex Option (WR)                     147.00     14      218.75      -71.75"
        "  Wire Wonder 266.00, picked 3.02\n"
        "  3.01   Rush Carrier (RB)                     70.00     14                        "
        "  Spare Back 126.00, picked 4.01\n"
        "  3.02*  Wire Wonder (WR)                     266.00     14      189.00      +77.00"
        "  nobody scored more\n"
        "  4.02   Sam Signal (QB)                      207.20     14                        "
        "  nobody scored more\n"
        "  * made with a pick your team traded for.\n"
        "\n"
        "  Picks your team traded away, and what was taken with them\n"
        f"{header}"
        "  5.01   Last Man (WR)                         28.00     14      249.67     -221.67"
        "  nobody scored more\n"
        "\n"
        "  Draft day against today\n"
        "  Today is what the player is worth over a replacement player for the rest of this "
        "season, by the tool's values. Draft day is what the pick's place at the position is "
        "worth today: the third running back taken is set against today's third most valuable "
        "running back.\n"
        f"{draft_report.TODAY_HEADER}\n"
        "  1.01   Wade Receiver (WR)                       42.04           42.04     +0.00\n"
        "  2.02   Flex Option (WR)                         26.65           10.40    -16.25\n"
        "  3.01   Rush Carrier (RB)                        17.01           14.89     -2.12\n"
        "  3.02*  Wire Wonder (WR)                         10.40           26.65    +16.25\n"
        "  4.02   Sam Signal (QB)                          45.00           45.00     +0.00\n"
        "\n"
        f"{DRAFT_FOOTER}\n"
    )


def test_review_draft_takes_neither_a_week_nor_a_source(
    draft: Callable[..., int], capsys: pytest.CaptureFixture[str]
) -> None:
    message = (
        "error: --week and --source belong to `review lineups`. A draft is graded on every "
        "finished week up to its league's last, and the tool made no pick of its own.\n"
    )

    assert draft("--week", "5") == 2
    assert capsys.readouterr().err == message
    assert draft("--source", "model") == 2
    assert capsys.readouterr().err == message


def test_review_draft_needs_a_finished_week(
    draft: Callable[..., int], capsys: pytest.CaptureFixture[str]
) -> None:
    standard = standard_dataset()
    unplayed = Schedule(game for game in standard.schedule.games if not game.played)

    code = draft(dataset=Dataset(standard.logs, standard.positions, unplayed))

    assert code == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == (
        "error: no week of 2026 is finished yet, so there is nothing to review.\n"
    )


def test_review_lineups_is_what_review_alone_does(
    review: Callable[..., int], capsys: pytest.CaptureFixture[str]
) -> None:
    assert review() == 0
    alone = capsys.readouterr().out

    assert review("lineups") == 0

    assert capsys.readouterr().out == alone


def test_review_takes_no_other_kind(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc:
        main(["review", "keepers"])

    assert exc.value.code == 2
    assert "invalid choice: 'keepers'" in capsys.readouterr().err


TRADE_FOOTER = "\n".join(
    (
        *trade_report.NOTES,
        (
            "Player and team statistics, schedules, rosters and injury reports: "
            "nflverse (CC BY 4.0). "
            "Player ids: DynastyProcess."
        ),
    )
)


@pytest.fixture
def trades(settings: Settings) -> Callable[..., int]:
    def run(*options: str, dataset: Dataset | None = None) -> int:
        return main(
            ["review", "trades", *options],
            settings=settings,
            client=trade_sleeper().client(),
            dataset=dataset or waiver_dataset(),
        )

    return run


def test_review_trades_grades_each_trade_on_what_followed(
    trades: Callable[..., int], capsys: pytest.CaptureFixture[str]
) -> None:
    assert trades("--league", "synthetic") == 0

    captured = capsys.readouterr()
    assert captured.err == ""
    assert captured.out == (
        "Review of your teams' trades in 2026\n"
        "Graded on weeks 1 to 14.\n"
        "\n"
        "Synthetic League (2026): Synthetic Squad\n"
        "  Your team made 2 trades. The players you got scored 54.00 points in your lineup, "
        "and the players you gave up 44.00 in the lineups of the teams that got them: +10.00 "
        "to you. By that measure you came out ahead in 1 and behind in 1.\n"
        "  Worth today, what your trades got you comes to 37.05 and what they gave up comes to "
        "19.25: +17.80 to you. By that measure you came out ahead in 1 and behind in 1.\n"
        "  Worth today is a player's value over a replacement player for the rest of this "
        "season, by the tool's values.\n"
        "\n"
        "  Week 1 trade with Rival Manager, graded on weeks 1 to 14.\n"
        "    You got 24.00 points in your lineup from it, and Rival Manager got 28.00 in "
        "theirs from the players you gave up: -4.00 against you.\n"
        "    Since the trade, wherever they played, the players you got scored 266.00 and the "
        "ones you gave up 28.00.\n"
        "    Worth today, what you got comes to 26.65 and what you gave up comes to 0.00: +26.65 "
        "to you.\n"
        f"{trade_report.TODAY_HEADER}\n"
        "    You got\n"
        "      Wire Wonder (WR)                            24.00        2 of 14           266.00"
        "           26.65\n"
        "    You gave up\n"
        "      Last Man (WR)                               28.00       14 of 14            28.00"
        "            0.00\n"
        "    Wire Wonder was taken with Rival Manager's 2026 round 3 pick, and Last Man with "
        "your 2026 round 5 pick.\n"
        "\n"
        "  Week 10 trade with Rival Manager, graded on weeks 11 to 14.\n"
        "    You got 30.00 points in your lineup from it, and Rival Manager got 16.00 in "
        "theirs from the players you gave up: +14.00 to you.\n"
        "    Since the trade, wherever they played, the players you got scored 42.00 and the "
        "ones you gave up or released 40.00.\n"
        "    Worth today, what you got comes to 10.40 and what you gave up or released comes to "
        "19.25: -8.85 against you. 2 players or picks in it have no value today.\n"
        f"{trade_report.TODAY_HEADER}\n"
        "    You got\n"
        "      Flex Option (WR)                            30.00         3 of 4            42.00"
        "           10.40\n"
        "    You gave up\n"
        "      Tad Ender (TE)                              16.00         2 of 4            40.00"
        "           19.25\n"
        "    To make room you released Hurt Runner (RB), who scored 0.00 since.\n"
        "    You also got Rival Manager's 2027 round 2 pick (no value today).\n"
        "    You sent $10 of waiver budget to Rival Manager.\n"
        "\n"
        f"{TRADE_FOOTER}\n"
    )


def test_review_trades_says_when_a_team_made_none(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    sleeper = trade_sleeper()
    for week in range(1, 15):
        sleeper.routes[transactions_path(week)] = []

    code = main(
        ["review", "trades"], settings=settings, client=sleeper.client(), dataset=waiver_dataset()
    )

    assert code == 0
    assert capsys.readouterr().out == (
        "Review of your teams' trades in 2026\n"
        "Graded on weeks 1 to 14.\n"
        "\n"
        "Synthetic League (2026): Synthetic Squad\n"
        "  Sleeper lists no trade of your team's in the weeks read.\n"
        "\n"
        "Commissioner Only (2026)\n"
        "  You have no team in this league.\n"
        "\n"
        f"{TRADE_FOOTER}\n"
    )


def test_review_trades_takes_neither_a_week_nor_a_source(
    trades: Callable[..., int], capsys: pytest.CaptureFixture[str]
) -> None:
    message = (
        "error: --week and --source belong to `review lineups`. A trade is graded on every "
        "finished week after it up to its league's last, and the tool made no trade.\n"
    )

    assert trades("--week", "5") == 2
    assert capsys.readouterr().err == message
    assert trades("--source", "model") == 2
    assert capsys.readouterr().err == message


def test_review_trades_needs_a_finished_week(
    trades: Callable[..., int], capsys: pytest.CaptureFixture[str]
) -> None:
    standard = standard_dataset()
    unplayed = Schedule(game for game in standard.schedule.games if not game.played)

    code = trades(dataset=Dataset(standard.logs, standard.positions, unplayed))

    assert code == 1
    assert capsys.readouterr().err == (
        "error: no week of 2026 is finished yet, so there is nothing to review.\n"
    )


WAIVER_FOOTER = "\n".join(
    (
        *waiver_report.NOTES,
        (
            "Player and team statistics, schedules, rosters and injury reports: "
            "nflverse (CC BY 4.0). "
            "Player ids: DynastyProcess."
        ),
    )
)


@pytest.fixture
def waivers(settings: Settings) -> Callable[..., int]:
    def run(*options: str, dataset: Dataset | None = None) -> int:
        return main(
            ["review", "waivers", *options],
            settings=settings,
            client=waiver_moves_sleeper().client(),
            dataset=dataset or waiver_moves_dataset(),
        )

    return run


def test_review_waivers_grades_each_move_on_what_followed(
    waivers: Callable[..., int], capsys: pytest.CaptureFixture[str]
) -> None:
    assert waivers("--league", "synthetic") == 0

    captured = capsys.readouterr()
    assert captured.err == ""
    assert captured.out == (
        "Review of your teams' waiver claims and free-agent moves in 2026\n"
        "Graded on weeks 1 to 14.\n"
        "\n"
        "Synthetic League (2026): Synthetic Squad\n"
        "  Your team made 2 moves that went through, picking up 2 players and dropping 1, for "
        "$15 of waiver budget. 1 claim failed.\n"
        "  The players you picked up scored 86.00 points in your lineup. Since the moves, "
        "wherever they played, the players you picked up scored 123.00 and the players you "
        "dropped 0.00: +123.00 to you.\n"
        "  With the results in hand, 1 of your 2 graded pickups was the best free agent at his "
        "position, and a free agent of the same position outscored the other 1.\n"
        "\n"
        "  What the waiver claims in the league went for\n"
        "    2 waiver claims went through in the league, 1 of them yours. The median winning bid "
        "was $25, and the highest $35.\n"
        "    Sleeper lists another team's bid for the same player on 1 of them, and the gap "
        "between the winning bid and the next was $5.\n"
        "      Player             Week  Winning bid  Who won him, and the next bid\n"
        "      Sore Catcher (WR)     9          $35  Rival Manager, over $30 by you\n"
        "      Deep Reserve (TE)     3          $15  you, with no other bid listed\n"
        "\n"
        "  Week 3 waiver claim for $15, graded on weeks 3 to 14.\n"
        "    Sleeper lists no other bid for him.\n"
        f"{waiver_report.HEADER}\n"
        "      Deep Reserve (TE)                           14.00        4 of 12           42.00"
        "  nobody scored more\n"
        "    You dropped Hurt Runner (RB), who scored 0.00 since.\n"
        "\n"
        "  Week 6 free-agent move, graded on weeks 6 to 14.\n"
        f"{waiver_report.HEADER}\n"
        "      Spare Back (RB)                             72.00         8 of 9           81.00"
        "  Hot Hand 126.00\n"
        "\n"
        "  Week 9 waiver claim for $30 that failed. Rival Manager's claim for $35 took him. "
        "Sleeper says: Another team bid more.\n"
        "    Sore Catcher (WR) scored 144.00 since.\n"
        "    You would have dropped Flex Option (WR), who scored 63.00 since.\n"
        "\n"
        f"{WAIVER_FOOTER}\n"
    )


def test_review_waivers_says_when_a_team_made_none(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    sleeper = waiver_moves_sleeper()
    for week in range(1, 15):
        sleeper.routes[transactions_path(week)] = []

    code = main(
        ["review", "waivers"],
        settings=settings,
        client=sleeper.client(),
        dataset=waiver_moves_dataset(),
    )

    assert code == 0
    assert capsys.readouterr().out == (
        "Review of your teams' waiver claims and free-agent moves in 2026\n"
        "Graded on weeks 1 to 14.\n"
        "\n"
        "Synthetic League (2026): Synthetic Squad\n"
        "  Sleeper lists no waiver claim or free-agent move of your team's in the weeks read.\n"
        "\n"
        "Commissioner Only (2026)\n"
        "  You have no team in this league.\n"
        "\n"
        f"{WAIVER_FOOTER}\n"
    )


def test_review_waivers_takes_neither_a_week_nor_a_source(
    waivers: Callable[..., int], capsys: pytest.CaptureFixture[str]
) -> None:
    message = (
        "error: --week and --source belong to `review lineups`. A move is graded on every "
        "finished week after it up to its league's last.\n"
    )

    assert waivers("--week", "5") == 2
    assert capsys.readouterr().err == message
    assert waivers("--source", "model") == 2
    assert capsys.readouterr().err == message


def test_review_waivers_needs_a_finished_week(
    waivers: Callable[..., int], capsys: pytest.CaptureFixture[str]
) -> None:
    standard = standard_dataset()
    unplayed = Schedule(game for game in standard.schedule.games if not game.played)

    code = waivers(dataset=Dataset(standard.logs, standard.positions, unplayed))

    assert code == 1
    assert capsys.readouterr().err == (
        "error: no week of 2026 is finished yet, so there is nothing to review.\n"
    )


def test_a_review_of_another_season_shows_no_worth_today(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    sleeper = draft_sleeper()
    sleeper.routes["/state/nfl"] |= {"season": "2027", "league_season": "2027", "week": 3}

    code = main(
        ["review", "draft", "--season", "2026"],
        settings=settings,
        client=sleeper.client(),
        dataset=waiver_dataset(),
    )

    assert code == 0
    out = capsys.readouterr().out
    assert draft_report.TODAY_TITLE not in out
    assert f"\n\n  {not_under_way(2026)}\n" in out


def test_a_review_says_when_the_calendar_cannot_be_read_for_the_worth_today(
    settings: Settings, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    def unread(*_: object) -> None:
        raise NflverseError("The schedule could not be read.")

    monkeypatch.setattr("sportstools.cli.week_now", unread)

    code = main(
        ["review", "trades"],
        settings=settings,
        client=trade_sleeper().client(),
        dataset=waiver_dataset(),
    )

    assert code == 0
    out = capsys.readouterr().out
    assert trade_report.TODAY_COLUMN not in out
    assert f"\n\n  {NO_CALENDAR}\n" in out


WAITS = "Week 14 is over and not graded yet: it waits for nflverse's statistics of DAL at KC."


def test_a_review_waits_for_the_last_game_s_statistics_and_says_so(
    review: Callable[..., int], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    waiting = without_game(review_dataset(), 14, "KC", after=timedelta(hours=8))
    page = tmp_path / "review.html"

    assert review("--html", str(page), dataset=waiting) == 0

    title, source, *_ = capsys.readouterr().out.splitlines()
    assert title == "Review of the lineups you set in weeks 1 to 13 of 2026"
    assert source == f"Projections: the baseline, an average of each player's recent games. {WAITS}"
    assert "it waits for nflverse&#x27;s statistics of DAL at KC." in page.read_text("utf-8")


def test_a_week_asked_for_alone_says_which_game_it_waits_for(
    review: Callable[..., int], capsys: pytest.CaptureFixture[str]
) -> None:
    waiting = without_game(review_dataset(), 14, "KC", after=timedelta(hours=8))

    assert review("--week", "14", dataset=waiting) == 1

    assert capsys.readouterr().err == (
        "error: week 14 of 2026 waits for nflverse's statistics of DAL at KC. Pass --week to "
        "choose another.\n"
    )


def test_the_first_week_waits_for_its_last_game_too(
    review: Callable[..., int], capsys: pytest.CaptureFixture[str]
) -> None:
    standard = review_dataset()
    first = Schedule(
        game if game.week == 1 else replace(game, played=False) for game in standard.schedule.games
    )
    waiting = without_game(replace(standard, schedule=first), 1, "KC", after=timedelta(hours=8))

    assert review(dataset=waiting) == 1

    assert capsys.readouterr().err == (
        "error: week 1 of 2026 waits for nflverse's statistics of DAL at KC, so there is nothing "
        "to review yet.\n"
    )


def test_the_draft_trades_and_waiver_moves_wait_for_the_last_game_too(
    draft: Callable[..., int],
    trades: Callable[..., int],
    waivers: Callable[..., int],
    capsys: pytest.CaptureFixture[str],
) -> None:
    runs = (
        (draft, waiver_dataset()),
        (trades, waiver_dataset()),
        (waivers, waiver_moves_dataset()),
    )
    for run, dataset in runs:
        assert run(dataset=without_game(dataset, 14, "KC", after=timedelta(hours=8))) == 0
        graded = capsys.readouterr().out.splitlines()[1]
        assert graded == f"Graded on weeks 1 to 13. {WAITS}"

        assert run(dataset=without_game(dataset, 14, "KC", after=timedelta(days=3))) == 0
        graded = capsys.readouterr().out.splitlines()[1]
        assert graded == (
            "Graded on weeks 1 to 14. Week 14 is graded without DAL at KC: nflverse has no "
            "statistics of that game, so points worked out from its statistics leave it out."
        )
