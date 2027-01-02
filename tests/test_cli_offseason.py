"""`values`, `trade` and `waivers` for a dynasty league between seasons, and `waivers` for a
keeper league renewed for the next season, against the fake Sleeper and synthetic statistics.
Nothing here is real league data."""

import re
from collections.abc import Callable, Mapping
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from sportstools import cli
from sportstools.cli import main
from sportstools.config import Settings
from sportstools.lineup.report import html_prose
from sportstools.places import COMMANDS
from sportstools.projections.models import Dataset
from sportstools.projections.nflverse import ATTRIBUTION
from sportstools.projections.outlook import no_statistics_note
from sportstools.projections.sources import BASELINE, MODEL
from sportstools.trades import report as trade_report
from sportstools.values.pick_report import PICKS_NOTE
from sportstools.values.picks import NO_ROUNDS
from sportstools.values.report import (
    ENDED_HOW,
    THIS_SEASON_NOTE,
    UNSIGNED_NOTE,
    ended_note,
    estimates_note,
    later_note,
)
from sportstools.values.worth import Ended
from sportstools.waivers.report import (
    FOOTNOTES,
    NO_BID,
    after_draft,
    may_wait,
    no_date,
    no_draft,
)
from sportstools.waivers.targets import NO_PLAYERS
from tests.fakes import LEAGUE_ID, OTHER_LEAGUE_ID, FakeSleeper
from tests.offseason import (
    DYNASTY,
    FIRST_GAME,
    KEEPER,
    LEAGUES_2026,
    LEAGUES_2027,
    OFFSEASON,
    POSTSEASON,
    PRESEASON,
    REDRAFT,
    RENEWED_ID,
    WEEK_1_2027,
    WEEK_16,
    WEEK_17,
    WEEK_18,
    complete_early,
    dynasty_sleeper,
    hold_draft,
    keeper_sleeper,
    let_go,
    renew,
    says,
    season_dataset,
    with_2027,
)

SEASON_OVER = "error: the 2026 regular season is over, "
REDRAFT_OVER = (
    f"{REDRAFT} (2026): Synthetic Squad\n"
    "  This league's season is over: its playoffs ended in week 16. Only a dynasty league "
    "counts the seasons after it.\n"
)
TRADE = ("trade", "--give", "Carrier", "--get", "Wire")
CLOSED = (
    "No move is suggested: Sleeper does not carry a move made between the championship and the "
    "league's renewal into its 2027 season. Moves open again in the 2027 league."
)
DYNASTY_CLOSED = f"  This league's season is over: its playoffs ended in week 17. {CLOSED}\n"
REDRAFT_CLOSED = f"  This league's season is over: its playoffs ended in week 16. {CLOSED}\n"
# Three days before week 17's games.
BEFORE_WEEK_17 = FIRST_GAME + timedelta(weeks=16, days=-3)


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    # The figures these tests check were worked out with the baseline's projections.
    return Settings(
        sleeper_username="test_manager", cache_dir=tmp_path / "cache", projection_source=BASELINE
    )


@pytest.fixture(autouse=True)
def january(monkeypatch: pytest.MonkeyPatch) -> None:
    """After every game of 2026, so a week that were still counted would have been played."""
    monkeypatch.setattr(cli, "current_time", lambda: datetime(2027, 1, 14, 12, tzinfo=UTC))


class Shown:
    """What a command said, by how it ended."""

    def __init__(self, code: int, out: str, err: str) -> None:
        self.code, self.out, self.err = code, out, err

    def league(self, name: str) -> str:
        """A league's part of what was printed, without its heading."""
        (part,) = [each for each in self.out.split("\n\n") if each.startswith(f"{name} (")]
        first = self.out.index(part)
        rest = self.out[first:].split("\n", 1)[1]
        others = re.search(r"^\S.*", rest, re.MULTILINE)
        return rest[: others.start()] if others is not None else rest


@pytest.fixture
def run(settings: Settings, capsys: pytest.CaptureFixture[str]) -> Run:
    return Run(settings, capsys)


class Run:
    """Runs a command as it is typed, over the season as it was played unless told otherwise."""

    def __init__(self, settings: Settings, capsys: pytest.CaptureFixture[str]) -> None:
        self.settings, self.capsys = settings, capsys

    def __call__(self, fake: FakeSleeper, *argv: str, data: Dataset | None = None) -> Shown:
        code = main(
            argv, settings=self.settings, client=fake.client(), dataset=data or season_dataset()
        )
        found = self.capsys.readouterr()
        return Shown(code, found.out, found.err)


def test_after_the_season_a_dynasty_league_s_values_count_the_seasons_to_come(run: Run) -> None:
    shown = run(dynasty_sleeper(), "values", "--top", "4")

    assert (shown.code, shown.err) == (0, "")
    assert shown.out.splitlines()[:27] == [
        f"{DYNASTY} (2026): Synthetic Squad",
        (
            "  Values for the seasons from 2027 on, with 2 teams. This league's 2026 season is "
            "over, so nothing of it counts."
        ),
        (
            "  Replacement level, in points a game: QB 0.0 (the 3rd best); RB 0.5 (the 3rd "
            "best); TE 0.0 (the 3rd best); WR 3.4 (the 5th best)."
        ),
        "",
        "      Your players                              Per game  Seasons    Later",
        "      Quinn Backer (QB, KC)                         18.2      9.1  +1171.3",
        "      Sam Signal (QB, BUF)                          15.0      9.1   +963.2",
        "      Wade Receiver (WR, MIA)                       17.8      8.3   +642.4",
        "      Tad Ender (TE, DET)                            9.6      7.7   +535.6",
        "      Flex Option (WR, GB) [Questionable]           11.0      8.3   +292.3",
        "      Rush Carrier (RB, DAL)                         5.0      6.1   +160.8",
        "      Last Man (WR, DAL)                             3.4      8.3    +20.5",
        "      Hurt Runner (RB, SEA) [IR]                     0.5      6.1     +2.8",
        (
            "      Not valued: 1 with no games to go by, no slot to start in, or no NFL team and "
            "no game in 2026."
        ),
        "",
        "      Your rookie picks",
        f"      {NO_ROUNDS}",
        "",
        "      The 4 most valuable in the league         Per game  Seasons    Later",
        "   1. Quinn Backer (QB, KC)                         18.2      9.1  +1171.3  yours",
        "   2. Sam Signal (QB, BUF)                          15.0      9.1   +963.2  yours",
        # Listed out for a week that is over: it says nothing of the seasons to come.
        "   3. Sore Catcher (WR, BUF) [Out]                  23.0      8.3   +921.5  free agent",
        (
            "   4. Wire Wonder (WR, DET)                         18.5      8.3   +680.8  on "
            "another team"
        ),
        "",
        f"{REDRAFT} (2026): Synthetic Squad",
        (
            "  This league's season is over: its playoffs ended in week 16. Only a dynasty "
            "league counts the seasons after it."
        ),
        "",
    ]
    for note in (ENDED_HOW, ended_note(Ended(2026, 18), None), PICKS_NOTE):
        assert note in shown.out
    for note in (UNSIGNED_NOTE, THIS_SEASON_NOTE, later_note(None)):
        assert note not in shown.out


@pytest.mark.parametrize("source", [BASELINE, MODEL])
def test_nothing_moves_from_the_last_week_to_the_day_after_it(
    run: Run, settings: Settings, source: str
) -> None:
    """Week 18's games, the calendar and a renewed league change none of the figures."""
    run.settings = replace(settings, projection_source=source)

    week_18 = run(dynasty_sleeper(WEEK_18), "values", data=season_dataset(17))
    after = [run(dynasty_sleeper(found), "values") for found in (POSTSEASON, OFFSEASON)]
    renewed = dynasty_sleeper(OFFSEASON)
    renew(renewed)
    after.append(run(renewed, "values"))

    before = week_18.league(DYNASTY)
    assert "Quinn Backer (QB, KC)" in before
    assert [each.league(DYNASTY) for each in after] == [before] * 3


def test_a_dynasty_league_s_last_week_still_counts_and_the_next_one_does_not(
    run: Run, monkeypatch: pytest.MonkeyPatch
) -> None:
    with monkeypatch.context() as before_its_games:
        before_its_games.setattr(cli, "current_time", lambda: BEFORE_WEEK_17)
        last = run(dynasty_sleeper(WEEK_17), "values", data=season_dataset(16))
    after = run(dynasty_sleeper(WEEK_18), "values", data=season_dataset(17))

    assert "Values for week 17 and the seasons after this one, with 2 teams." in last.out
    assert "Values for the seasons from 2027 on, with 2 teams." in after.out
    # The other league's playoffs ended in week 16.
    assert REDRAFT_OVER in last.out
    assert REDRAFT_OVER in after.out


def test_a_league_that_does_not_say_when_its_playoffs_end_is_over_after_week_17(
    run: Run, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Week 17 is taken as its last, so its week 18 never counts."""
    last, during, after = dynasty_sleeper(WEEK_17), dynasty_sleeper(WEEK_18), dynasty_sleeper()
    for fake in (last, during, after):
        for league in fake.routes[LEAGUES_2026]:
            del league["settings"]["playoff_teams"]

    with monkeypatch.context() as before_its_games:
        before_its_games.setattr(cli, "current_time", lambda: BEFORE_WEEK_17)
        week_17 = run(last, "values", data=season_dataset(16))
    week_18 = run(during, "values", data=season_dataset(17))
    over = run(after, "values")

    assert "Values for week 17 and the seasons after this one" in week_17.league(DYNASTY)
    assert "Values for week 17, with 2 teams." in week_17.league(REDRAFT)
    unknown = (
        "  This league's season is over: its settings don't say when its playoffs end, so its "
        "last week is taken to be week 17. Only a dynasty league counts the seasons after it.\n"
    )
    for shown in (week_18, over):
        assert "Values for the seasons from 2027 on" in shown.league(DYNASTY)
        assert unknown in shown.league(REDRAFT)
    # Between the last week and the day after it, nothing moves.
    assert week_18.league(DYNASTY) == over.league(DYNASTY)


def test_a_league_whose_playoffs_end_in_week_16_goes_on_from_the_games_before_week_17(
    run: Run,
) -> None:
    fake = dynasty_sleeper(WEEK_17)
    fake.routes[LEAGUES_2026][0]["settings"]["playoff_teams"] = 4
    # Some of week 17's games are played by then, and count no more than the others.
    before, during = (run(fake, "values", data=season_dataset(played)) for played in (16, 17))

    assert "Values for the seasons from 2027 on" in before.league(DYNASTY)
    assert during.league(DYNASTY) == before.league(DYNASTY)
    assert ended_note(Ended(2026, 17), None) in during.out


def later_column(shown: Shown) -> dict[str, float]:
    """The later value of each of the owner's players, as the table lists it."""
    header, *rows = shown.league(DYNASTY).split("\n\n")[1].splitlines()
    end = header.index("Later") + len("Later")
    found = {row[:40].strip(): row[end - 8 : end].strip() for row in rows}
    return {name: float(figure) for name, figure in found.items() if figure.startswith("+")}


def test_the_later_values_go_on_from_the_last_week_with_no_jump(run: Run) -> None:
    """Each made-up player does the same every week, so the last one's games barely move
    what the seasons to come are worth: only what counted of this season is gone."""
    last = later_column(run(dynasty_sleeper(WEEK_17), "values", data=season_dataset(16)))
    after = later_column(run(dynasty_sleeper(WEEK_18), "values", data=season_dataset(17)))

    assert len(last) == 8
    assert after == pytest.approx(last, rel=0.02)


def test_a_player_with_no_nfl_team_keeps_his_value_and_is_marked(run: Run) -> None:
    signed, released = dynasty_sleeper(OFFSEASON), dynasty_sleeper(OFFSEASON)
    for player_id in ("103", "204"):
        let_go(released, player_id)

    before, after = run(signed, "values"), run(released, "values")

    assert UNSIGNED_NOTE not in before.out
    assert UNSIGNED_NOTE in after.out
    assert "Wade Receiver (WR) [Unsigned]                 17.8      8.3   +642.4" in after.out
    # Nobody's value moves, and neither does the replacement level, when free agents of the
    # league are let go as well.
    assert "Sore Catcher (WR) [Out] [Unsigned]            23.0      8.3   +921.5" in after.out
    unmarked = after.league(DYNASTY).replace(" [Unsigned]", "")
    figures = re.findall(r"\s\s\S*\d\.\d\S*", unmarked)
    assert figures == re.findall(r"\s\s\S*\d\.\d\S*", before.league(DYNASTY))


def test_during_the_season_a_player_with_no_nfl_team_counts_nothing(run: Run) -> None:
    """In the league's last week he can still help no lineup. A week later only the seasons
    to come count, and he may be signed for them."""
    last, after = dynasty_sleeper(WEEK_17), dynasty_sleeper(WEEK_18)
    for fake in (last, after):
        let_go(fake, "103")

    counted = run(last, "values", data=season_dataset(16)).league(DYNASTY)
    kept = run(after, "values", data=season_dataset(17)).league(DYNASTY)

    assert "Wade Receiver" not in counted
    # The other one is not on Sleeper's list, so nothing is known of his team.
    assert "Not valued: 2 with no NFL team, no projection or no slot to start in." in counted
    assert "Wade Receiver (WR) [Unsigned]" in kept


def test_a_renewed_league_is_read_as_the_new_one(run: Run) -> None:
    fake = dynasty_sleeper(OFFSEASON)
    renew(fake, redraft=True)
    # A trade agreed after the renewal is on the new league's rosters alone.
    fake.routes["/league/800000000000000003/rosters"] = [
        {**fake.routes[f"/league/{LEAGUE_ID}/rosters"][0], "players": ["101", "103", "201"]},
        fake.routes[f"/league/{LEAGUE_ID}/rosters"][1] | {"players": ["202", "203"]},
    ]

    shown = run(fake, "values")

    assert f"{DYNASTY} (2027): Synthetic Squad\n  Values for the seasons from 2027 on" in shown.out
    assert f"{DYNASTY} (2026)" not in shown.out
    assert "Wire Wonder (WR, DET)" in shown.league(DYNASTY).split("The 25 most")[0]
    # The other league's new season has no week to count from yet, and its old one is over.
    assert REDRAFT_OVER in shown.out
    assert f"{REDRAFT} (2027)" not in shown.out


def test_seasons_caps_the_seasons_to_come(run: Run) -> None:
    shown = run(dynasty_sleeper(), "values", "--seasons", "2")

    assert "  Values for the 2027 to 2028 seasons, with 2 teams." in shown.out
    assert ended_note(Ended(2026, 18), 2) in shown.out


def test_with_no_dynasty_league_the_season_is_over(run: Run) -> None:
    fake = dynasty_sleeper()
    fake.routes[LEAGUES_2026][0]["settings"]["type"] = 1

    for argv in (("values",), TRADE, ("waivers",)):
        shown = run(fake, *argv)

        assert (shown.code, shown.out) == (1, "")
        assert shown.err.startswith(SEASON_OVER)


@pytest.mark.parametrize(
    "argv", [("values",), TRADE, ("waivers",)], ids=["values", "trade", "waivers"]
)
def test_a_league_of_one_season_asked_for_by_name_says_the_season_is_over(
    run: Run, argv: tuple[str, ...]
) -> None:
    shown = run(dynasty_sleeper(), *argv, "--league", "One Year")

    assert (shown.code, shown.out) == (1, "")
    assert shown.err.startswith(SEASON_OVER)


@pytest.mark.parametrize(
    "asked", [("--week", "18"), ("--season", "2026"), ("--season", "2027")], ids=" ".join
)
@pytest.mark.parametrize(
    "argv", [("values",), TRADE, ("waivers",)], ids=["values", "trade", "waivers"]
)
def test_a_week_or_a_season_asked_for_is_looked_at_as_any_other_command_does(
    run: Run, argv: tuple[str, ...], asked: tuple[str, ...]
) -> None:
    fake = dynasty_sleeper()
    asked = (*asked, "--league", "Everlasting")

    other = run(fake, "start-sit", *asked)
    shown = run(fake, *argv, *asked)

    assert (shown.code, shown.out, shown.err) == (other.code, other.out, other.err)
    assert "Values" not in shown.out


def test_after_the_season_a_trade_counts_the_seasons_to_come(run: Run) -> None:
    """The league is not named: it is the only one with something left to count."""
    shown = run(dynasty_sleeper(), *TRADE)

    assert (shown.code, shown.err) == (0, "")
    assert shown.out.splitlines()[:12] == [
        f"{DYNASTY} (2026): Synthetic Squad",
        "  A trade with Rival Manager, counted over the seasons from 2027 on.",
        "  You give Rush Carrier (RB, DAL).",
        "  You get Wire Wonder (WR, DET).",
        "  Worth making: it adds at least 60 points over the seasons from 2027 on.",
        "",
        "  For you: +520.0 points.",
        "  For Rival Manager: -520.0 points. By these projections it costs them.",
        "",
        "  Value above a replacement player                    Later",
        "    Give   Rush Carrier (RB, DAL)                    +160.8",
        "    Get    Wire Wonder (WR, DET)                     +680.8",
    ]
    assert trade_report.ended_note(Ended(2026, 18), None) in shown.out
    # No pick is in it, so nothing is said of what one is worth.
    assert "A rookie pick" not in shown.out


def test_after_the_season_a_full_team_drops_a_player_for_one_more(run: Run) -> None:
    """The league has eight spots, and the owner's team eight players and one on reserve."""
    shown = run(dynasty_sleeper(), "trade", "--give", "Receiver", "--get", "Wire", "--get", "Spare")

    assert shown.out.split("\n\n")[1].splitlines() == [
        "  For you: +322.6 points.",
        (
            "    - Drop Last Man (WR, DAL) to make room. Losing him costs 20.5 points, which "
            "the figures count; nobody costs less."
        ),
        "  For Rival Manager: -343.1 points. By these projections it costs them.",
        (
            "    - The trade frees a roster spot, which the figures count as nothing: room for a "
            "rookie or a free agent."
        ),
    ]


def test_in_week_18_a_trade_in_a_league_whose_playoffs_are_over_says_so(run: Run) -> None:
    fake = dynasty_sleeper(WEEK_18)

    dynasty = run(fake, *TRADE, "--league", "Everlasting", data=season_dataset(17))
    redraft = run(fake, *TRADE, "--league", "One Year", data=season_dataset(17))

    assert dynasty.code == 0
    # Week 18 is there to look at, but not in this league.
    assert dynasty.out.startswith(f"{DYNASTY} (2026), week 18: Synthetic Squad\n")
    assert "For you: +520.0 points." in dynasty.out
    assert (redraft.code, redraft.out) == (1, "")
    assert redraft.err == (
        "error: This league's season is over: its playoffs ended in week 16. Only a dynasty "
        "league counts the seasons after it.\n"
    )


COMPLETE = "This league's season is over: Sleeper lists it as complete."


def test_a_league_sleeper_lists_as_complete_early_counts_only_the_seasons_to_come(
    run: Run, monkeypatch: pytest.MonkeyPatch
) -> None:
    """In a dynasty league, from the NFL's games before this week, as after its last week, and
    in no other league."""
    monkeypatch.setattr(cli, "current_time", lambda: FIRST_GAME + timedelta(weeks=15, days=-3))
    fake = dynasty_sleeper(WEEK_16)
    complete_early(fake)
    # The rival in the league of one season starts only his own player, as Sleeper lists
    # them, so that a trade there could be counted if the league were not over.
    fake.routes[f"/league/{OTHER_LEAGUE_ID}/rosters"][1] |= {"starters": ["201"]}

    values = run(fake, "values", data=season_dataset(15))
    dynasty = run(fake, *TRADE, "--league", "Everlasting", data=season_dataset(15))
    redraft = run(fake, *TRADE, "--league", "One Year", data=season_dataset(15))

    assert (values.code, values.err) == (0, "")
    assert values.league(DYNASTY).startswith(
        "  Values for the seasons from 2027 on, with 2 teams. This league's 2026 season is over, "
        "so nothing of it counts.\n"
    )
    assert ended_note(Ended(2026, 16), None) in values.out
    nothing = f"{COMPLETE} Only a dynasty league counts the seasons after it."
    assert values.league(REDRAFT) == f"  {nothing}\n\n"
    assert dynasty.code == 0
    assert dynasty.out.startswith(
        f"{DYNASTY} (2026), week 16: Synthetic Squad\n"
        "  A trade with Rival Manager, counted over the seasons from 2027 on"
    )
    assert (redraft.code, redraft.out, redraft.err) == (1, "", f"error: {nothing}\n")


def test_while_sleeper_lists_them_in_season_the_leagues_count_their_weeks_to_17(
    run: Run, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cli, "current_time", lambda: FIRST_GAME + timedelta(weeks=15, days=-3))
    fake = dynasty_sleeper(WEEK_16)
    complete_early(fake, complete=False)

    values = run(fake, "values", data=season_dataset(15))

    assert "Values for weeks 16 to 17 and the seasons after this one" in values.league(DYNASTY)
    assert "Values for weeks 16 to 17, with 2 teams." in values.league(REDRAFT)
    assert COMPLETE not in values.out


@pytest.mark.parametrize("renewed", [False, True], ids=["not renewed", "renewed"])
def test_in_a_league_s_last_week_waivers_are_as_before(
    run: Run, monkeypatch: pytest.MonkeyPatch, renewed: bool
) -> None:
    """The dynasty league plays in week 17, and the other's playoffs ended the week before.
    The next season's leagues are not read while a dynasty league's championship is on."""
    monkeypatch.setattr(cli, "current_time", lambda: FIRST_GAME + timedelta(weeks=16, days=-3))
    fake = dynasty_sleeper(WEEK_17)
    if renewed:
        renew(fake)
    shown = run(fake, "waivers", data=season_dataset(16))

    assert "  Waiver targets for week 17\n" in shown.league(DYNASTY)
    assert "Suggested bid" in shown.league(DYNASTY)
    assert f"{DYNASTY} (2027)" not in shown.out
    assert LEAGUES_2027 not in fake.requests
    assert REDRAFT_CLOSED in shown.league(REDRAFT)
    # One league still plays, so every note is there.
    assert FOOTNOTES[0] in shown.out


def test_once_its_playoffs_are_over_a_league_suggests_no_move(run: Run) -> None:
    """In week 18, a dynasty league too: Sleeper does not keep a move made then."""
    shown = run(dynasty_sleeper(WEEK_18), "waivers", data=season_dataset(17))

    assert (shown.code, shown.err) == (0, "")
    assert f"{DYNASTY} (2026), week 18: Synthetic Squad\n{DYNASTY_CLOSED}" in shown.out
    assert f"{REDRAFT} (2026), week 18: Synthetic Squad\n{REDRAFT_CLOSED}" in shown.out
    assert "Stashes" not in shown.out
    # No note is left with nothing to explain.
    assert shown.out.endswith(f"\n\n{ATTRIBUTION}\n")


@pytest.mark.parametrize("playoffs", [True, False], ids=["its playoffs", "no playoffs"])
def test_a_league_sleeper_lists_as_complete_suggests_no_move(
    run: Run, monkeypatch: pytest.MonkeyPatch, playoffs: bool
) -> None:
    """In week 17, once the dynasty league's final is over, or in a league whose settings give
    no playoffs, as in one that drops a team each week."""
    monkeypatch.setattr(cli, "current_time", lambda: FIRST_GAME + timedelta(weeks=16, days=2))
    fake = dynasty_sleeper(WEEK_17)
    dynasty = fake.routes[LEAGUES_2026][0]
    dynasty["status"] = "complete"
    if not playoffs:
        dynasty["settings"] = {**dynasty["settings"], "playoff_week_start": 0}

    shown = run(fake, "waivers", data=season_dataset(17))

    # A league without playoffs has no championship, so the end of its season is named.
    closes = CLOSED if playoffs else CLOSED.replace("the championship", "the end of its season")
    assert shown.league(DYNASTY) == (
        f"  This league's season is over: Sleeper lists it as complete. {closes}\n\n"
    )
    assert REDRAFT_CLOSED in shown.league(REDRAFT)


def test_a_league_renewed_in_week_18_lists_the_stashes_it_lists_between_seasons(
    run: Run,
) -> None:
    """Sleeper lets a league be renewed as soon as its championship is over, before the NFL's
    regular season is."""
    fake = dynasty_sleeper(WEEK_18)
    renew(fake)
    hold_draft(fake, "complete", offseason_adds=0)

    shown = run(fake, "waivers", data=season_dataset(17))
    says(fake, OFFSEASON)
    later = run(fake, "waivers")

    assert (shown.code, shown.err) == (0, "")
    assert f"{DYNASTY} (2027): Synthetic Squad\n" in shown.out
    assert f"{DYNASTY} (2026)" not in shown.out
    assert shown.league(DYNASTY).split("\n")[:2] == [
        "  The 2026 season is over, so a move counts only the seasons from 2027 on.",
        "  Stashes for later seasons",
    ]
    assert shown.league(DYNASTY) == later.league(DYNASTY)
    assert "Suggested bid" not in shown.out
    assert f"{REDRAFT} (2026), week 18: Synthetic Squad\n{REDRAFT_CLOSED}" in shown.out


def test_a_league_renewed_in_week_18_that_takes_no_add_waits_for_its_draft(run: Run) -> None:
    fake = dynasty_sleeper(WEEK_18)
    renew(fake)
    hold_draft(fake, "pre_draft", offseason_adds=0)

    shown = run(fake, "waivers", data=season_dataset(17))

    assert (shown.code, shown.err) == (0, "")
    assert f"{DYNASTY} (2027): Synthetic Squad\n  {after_draft('2027')}\n" in shown.out
    assert "Stashes" not in shown.out


def test_a_league_sleeper_lists_as_complete_and_renewed_lists_its_stashes(
    run: Run, monkeypatch: pytest.MonkeyPatch
) -> None:
    """In week 17, with no 2027 draft listed yet, so nothing shows whether it takes adds."""
    monkeypatch.setattr(cli, "current_time", lambda: FIRST_GAME + timedelta(weeks=16, days=2))
    fake = dynasty_sleeper(WEEK_17)
    fake.routes[LEAGUES_2026][0]["status"] = "complete"
    renew(fake)

    shown = run(fake, "waivers", data=season_dataset(17))

    assert (shown.code, shown.err) == (0, "")
    assert shown.league(DYNASTY).split("\n")[:3] == [
        "  The 2026 season is over, so a move counts only the seasons from 2027 on.",
        f"  {no_draft('2027')}",
        "  Stashes for later seasons",
    ]
    assert f"{DYNASTY} (2027): Synthetic Squad\n" in shown.out
    assert f"{REDRAFT} (2026), week 17: Synthetic Squad\n{REDRAFT_CLOSED}" in shown.out


@pytest.mark.parametrize("calendar", [POSTSEASON, OFFSEASON], ids=["postseason", "offseason"])
def test_between_seasons_a_league_not_renewed_suggests_no_move(
    run: Run, calendar: dict[str, Any]
) -> None:
    shown = run(dynasty_sleeper(calendar), "waivers")

    assert (shown.code, shown.err) == (0, "")
    assert f"{DYNASTY} (2026): Synthetic Squad\n{DYNASTY_CLOSED}" in shown.out
    assert f"{REDRAFT} (2026): Synthetic Squad\n{REDRAFT_CLOSED}" in shown.out
    assert shown.out.endswith(f"\n\n{ATTRIBUTION}\n")


def test_until_week_1_a_renewed_league_of_one_season_is_shown_as_the_last_one(run: Run) -> None:
    """Only a dynasty league is shown as the renewed one, which has the seasons to come to
    count."""
    fake = dynasty_sleeper(OFFSEASON)
    renew(fake, redraft=True)

    shown = run(fake, "waivers")

    assert (shown.code, shown.err) == (0, "")
    assert f"{REDRAFT} (2026): Synthetic Squad\n{REDRAFT_CLOSED}" in shown.out
    assert f"{REDRAFT} (2027)" not in shown.out
    assert f"{DYNASTY} (2027): Synthetic Squad\n" in shown.out


@pytest.mark.parametrize("status", ["pre_draft", "drafting"])
def test_before_its_draft_a_renewed_league_that_takes_no_add_suggests_no_move(
    run: Run, status: str
) -> None:
    """Once the draft has a date."""
    fake = dynasty_sleeper(OFFSEASON)
    renew(fake)
    hold_draft(fake, status, offseason_adds=0)

    shown = run(fake, "waivers")

    assert (shown.code, shown.err) == (0, "")
    assert f"{DYNASTY} (2027): Synthetic Squad\n  {after_draft('2027')}\n" in shown.out
    assert REDRAFT_CLOSED in shown.league(REDRAFT)


def test_a_renewed_league_lists_stashes_for_the_seasons_to_come(run: Run) -> None:
    """Once its draft is over."""
    fake = dynasty_sleeper(OFFSEASON)
    renew(fake)
    hold_draft(fake, "complete", offseason_adds=0)

    shown = run(fake, "waivers")

    assert (shown.code, shown.err) == (0, "")
    assert shown.league(DYNASTY).split("\n")[:3] == [
        "  The 2026 season is over, so a move counts only the seasons from 2027 on.",
        "  Stashes for later seasons",
        (
            "    1. Add Sore Catcher (WR, BUF) [Out], drop Last Man (WR, DAL): stash for later "
            "seasons, +901.0"
        ),
    ]
    assert f"{DYNASTY} (2027): Synthetic Squad\n" in shown.out
    assert "Suggested bid" not in shown.out
    assert shown.out.count(NO_BID) == 1
    assert REDRAFT_CLOSED in shown.league(REDRAFT)
    # The notes on what a pickup adds this season have nothing to explain.
    assert FOOTNOTES[0] not in shown.out
    assert f"\n\n{estimates_note(COMMANDS)}\n{ATTRIBUTION}\n" in shown.out


def test_a_renewed_league_s_stash_uses_an_open_reserve_spot_before_a_drop(run: Run) -> None:
    fake = dynasty_sleeper(OFFSEASON)
    renew(fake)
    hold_draft(fake, "complete", offseason_adds=0)
    # Hurt Runner is on the bench, where he fills a roster spot, and the league has one reserve
    # spot.
    fake.routes[LEAGUES_2027][0]["settings"]["reserve_slots"] = 1
    fake.routes[f"/league/{RENEWED_ID}/rosters"][0]["reserve"] = []
    fake.routes[f"/league/{RENEWED_ID}/rosters"][0]["players"].remove("109")

    shown = run(fake, "waivers")

    assert (shown.code, shown.err) == (0, "")
    listed = shown.league(DYNASTY)
    assert (
        "    1. Add Sore Catcher (WR, BUF) [Out], move Hurt Runner (RB, SEA) [IR] to reserve "
        "first: stash for later seasons, +921.5\n"
    ) in listed
    assert (
        "         - Hurt Runner is listed IR, so he can go to an open reserve spot, and nobody has "
        "to be dropped.\n"
    ) in listed
    assert ", drop " not in listed


@pytest.mark.parametrize("calendar", [WEEK_18, OFFSEASON], ids=["week 18", "between seasons"])
@pytest.mark.parametrize(
    ("status", "on", "moves"),
    [
        ("Sus", True, True),
        ("Sus", False, False),
        ("DNR", True, True),
        ("NA", True, True),
        # These cover one week, and the stashes count only the seasons to come.
        ("Out", True, False),
        ("Doubtful", True, False),
    ],
)
def test_a_renewed_league_s_stash_uses_the_spot_of_a_status_that_can_last_past_a_week(  # noqa: PLR0913, PLR0917 - the cases, and fixtures
    run: Run,
    monkeypatch: pytest.MonkeyPatch,
    calendar: Mapping[str, Any],
    status: str,
    on: bool,
    moves: bool,
) -> None:
    """In the renewed league, whether week 18 is still to be played or the season is over."""
    if calendar is WEEK_18:
        before = datetime(2027, 1, 7, 12, tzinfo=UTC)
        monkeypatch.setattr(cli, "current_time", lambda: before)
    fake = dynasty_sleeper(calendar)
    renew(fake)
    hold_draft(fake, "complete", offseason_adds=0)
    fake.routes["/players/nfl"]["109"]["injury_status"] = status
    settings = fake.routes[LEAGUES_2027][0]["settings"]
    settings |= {"reserve_slots": 2, f"reserve_allow_{status.lower()}": int(on)}

    shown = run(fake, "waivers")

    assert (shown.code, shown.err) == (0, "")
    listed = shown.league(DYNASTY)
    assert "    1. Add Sore Catcher (WR, BUF) [Out], " in listed
    assert (f"move Last Man (WR, DAL) [{status}] to reserve first: stash" in listed) is moves
    assert ("Once he no longer qualifies for reserve he has to come off it" in listed) is moves


def test_a_renewed_league_s_stashes_say_that_a_player_on_reserve_locks_the_roster(
    run: Run,
) -> None:
    """Sleeper's help page says that some lose their injury tags once the season ends. The line on
    the draft still comes first."""
    fake = dynasty_sleeper(OFFSEASON)
    renew(fake)
    fake.routes["/players/nfl"]["107"]["injury_status"] = None
    fake.routes["/players/nfl"]["109"]["injury_status"] = "IR"
    fake.routes[LEAGUES_2027][0]["settings"]["reserve_slots"] = 2

    shown = run(fake, "waivers")

    assert (shown.code, shown.err) == (0, "")
    listed = shown.league(DYNASTY)
    wait = no_draft("2027")
    assert f"  {wait}\n  Hurt Runner is on reserve and no longer qualifies for it, " in listed
    assert "    1. Add Sore Catcher (WR, BUF) [Out], drop " in listed
    assert "to reserve first" not in listed


@pytest.mark.parametrize("over", [False, True], ids=["week 16", "between seasons"])
def test_with_one_reserve_spot_the_player_worth_more_later_moves_there(
    run: Run, monkeypatch: pytest.MonkeyPatch, over: bool
) -> None:
    """Of two in a dynasty league: Hurt Runner is first by name, and scores nothing under its
    rules."""
    fake = dynasty_sleeper(OFFSEASON if over else WEEK_16)
    fake.routes["/players/nfl"]["106"]["injury_status"] = "PUP"
    league, league_id = fake.routes[LEAGUES_2026][0], LEAGUE_ID
    if over:
        renew(fake)
        hold_draft(fake, "complete", offseason_adds=0)
        league, league_id = fake.routes[LEAGUES_2027][0], RENEWED_ID
    else:
        before = datetime(2026, 12, 24, 12, tzinfo=UTC)
        monkeypatch.setattr(cli, "current_time", lambda: before)
    league["settings"]["reserve_slots"] = 1
    roster = fake.routes[f"/league/{league_id}/rosters"][0]
    roster["reserve"] = []
    roster["players"].remove("109")

    shown = run(fake, "waivers", data=season_dataset() if over else season_dataset(15))

    assert (shown.code, shown.err) == (0, "")
    borrowing = [line for line in shown.out.split("\n") if "to reserve first" in line]
    assert len(borrowing) == 1
    assert "move Tad Ender (TE, DET) [PUP] to reserve first: " in borrowing[0]


def test_a_renewed_league_with_another_setting_says_its_moves_may_wait(run: Run) -> None:
    """What any value but the one seen in leagues that take no add before their draft does is
    not known."""
    fake = dynasty_sleeper(OFFSEASON)
    renew(fake)
    hold_draft(fake, "pre_draft", offseason_adds=1)

    shown = run(fake, "waivers")

    assert shown.league(DYNASTY).split("\n")[:3] == [
        "  The 2026 season is over, so a move counts only the seasons from 2027 on.",
        f"  {may_wait('2027')}",
        "  Stashes for later seasons",
    ]


@pytest.mark.parametrize("offseason_adds", [0, 1])
@pytest.mark.parametrize("sent", ["missing", "null"])
def test_before_a_draft_with_no_date_a_renewed_league_lists_its_stashes_with_a_caution(
    run: Run, offseason_adds: int, sent: str
) -> None:
    """Sleeper's help pages say that moves before a draft need a setting of the league's only
    once the draft is scheduled, so the setting is not read before then, whatever it is."""
    fake = dynasty_sleeper(OFFSEASON)
    renew(fake)
    hold_draft(fake, "pre_draft", offseason_adds=offseason_adds, start_time=None)
    if sent == "null":
        fake.routes[f"/league/{RENEWED_ID}/drafts"][0]["start_time"] = None

    shown = run(fake, "waivers")

    assert (shown.code, shown.err) == (0, "")
    assert shown.league(DYNASTY).split("\n")[:4] == [
        "  The 2026 season is over, so a move counts only the seasons from 2027 on.",
        f"  {no_date('2027')}",
        "  Stashes for later seasons",
        (
            "    1. Add Sore Catcher (WR, BUF) [Out], drop Last Man (WR, DAL): stash for later "
            "seasons, +901.0"
        ),
    ]


def test_a_finished_draft_s_start_time_does_not_date_the_draft_still_to_come(run: Run) -> None:
    """A dynasty league can hold more than one draft in a season, one at a time."""
    fake = dynasty_sleeper(OFFSEASON)
    renew(fake)
    hold_draft(fake, "pre_draft", offseason_adds=0, start_time=None)
    drafts = fake.routes[f"/league/{RENEWED_ID}/drafts"]
    began = int(datetime(2027, 5, 1, 23, tzinfo=UTC).timestamp() * 1000)
    drafts.append(
        drafts[0] | {"draft_id": "700000000000000004", "status": "complete", "start_time": began}
    )

    shown = run(fake, "waivers")

    assert shown.league(DYNASTY).split("\n")[1] == f"  {no_date('2027')}"


@pytest.mark.parametrize(
    ("status", "offseason_adds"), [("pre_draft", 0), ("drafting", 1)], ids=["dated", "under way"]
)
def test_one_draft_still_to_come_with_a_date_or_under_way_is_enough_to_close_adds(
    run: Run, status: str, offseason_adds: int
) -> None:
    """Beside another draft of the season, not over and with no date set yet."""
    fake = dynasty_sleeper(OFFSEASON)
    renew(fake)
    hold_draft(fake, "pre_draft", offseason_adds=offseason_adds, start_time=None)
    drafts = fake.routes[f"/league/{RENEWED_ID}/drafts"]
    day = int(datetime(2027, 5, 1, 23, tzinfo=UTC).timestamp() * 1000)
    drafts.append(
        drafts[0] | {"draft_id": "700000000000000004", "status": status, "start_time": day}
    )

    shown = run(fake, "waivers")

    assert (shown.code, shown.err) == (0, "")
    assert f"{DYNASTY} (2027): Synthetic Squad\n  {after_draft('2027')}\n" in shown.out
    assert "Stashes" not in shown.out


@pytest.mark.parametrize("offseason_adds", [0, 1, None])
def test_while_its_draft_is_under_way_a_renewed_league_suggests_no_move_whatever_its_setting(
    run: Run, offseason_adds: int | None
) -> None:
    """Sleeper's help pages say that rosters are locked once any draft begins. A draft under
    way closes adds with no start time listed too."""
    fake = dynasty_sleeper(OFFSEASON)
    renew(fake)
    hold_draft(fake, "drafting", offseason_adds=offseason_adds, start_time=None)

    shown = run(fake, "waivers")

    assert (shown.code, shown.err) == (0, "")
    assert f"{DYNASTY} (2027): Synthetic Squad\n  {after_draft('2027')}\n" in shown.out
    assert "Stashes" not in shown.out


@pytest.mark.parametrize("offseason_adds", [None, 0])
def test_a_renewed_league_with_no_draft_listed_says_its_moves_may_not_be_open(
    run: Run, offseason_adds: int | None
) -> None:
    """Nothing shows whether it takes adds, whatever its settings."""
    fake = dynasty_sleeper(OFFSEASON)
    renew(fake)
    league = fake.routes[LEAGUES_2027][0]
    league["settings"] = league["settings"] | {"offseason_adds": offseason_adds}

    shown = run(fake, "waivers")

    assert (shown.code, shown.err) == (0, "")
    assert shown.league(DYNASTY).split("\n")[:4] == [
        "  The 2026 season is over, so a move counts only the seasons from 2027 on.",
        f"  {no_draft('2027')}",
        "  Stashes for later seasons",
        (
            "    1. Add Sore Catcher (WR, BUF) [Out], drop Last Man (WR, DAL): stash for later "
            "seasons, +901.0"
        ),
    ]


def test_the_stashes_are_the_later_values_the_values_command_gives(run: Run) -> None:
    fake = dynasty_sleeper(OFFSEASON)
    renew(fake)

    stashes = run(fake, "waivers", "--league", "Everlasting")
    values = run(fake, "values", "--league", "Everlasting")

    (row,) = [line for line in values.out.split("\n") if "Sore Catcher" in line]
    assert row.endswith("+921.5  free agent")
    assert "Sore Catcher is worth 921.5 points" in stashes.out


def test_the_stashes_count_the_seasons_asked_for(run: Run) -> None:
    fake = dynasty_sleeper(OFFSEASON)
    renew(fake)

    shown = run(fake, "waivers", "--seasons", "2")

    assert "  The 2026 season is over, so a move counts only the 2027 to 2028 seasons.\n" in (
        shown.league(DYNASTY)
    )
    assert "Over the 2027 to 2028 seasons: " in shown.league(DYNASTY)


def test_once_the_schedule_is_out_a_renewed_league_waits_for_its_draft(run: Run) -> None:
    """Its pickups count week 1 on once the draft is over."""
    fake = dynasty_sleeper(PRESEASON)
    renew(fake)
    data = with_2027(season_dataset())
    hold_draft(fake, "pre_draft", offseason_adds=0)

    before = run(fake, "waivers", data=data)
    hold_draft(fake, "complete")
    after = run(fake, "waivers", data=data)

    assert f"{DYNASTY} (2027), week 1: Synthetic Squad\n  {after_draft('2027')}\n" in before.out
    assert "  Waiver targets for weeks 1 to 17\n" in after.league(DYNASTY)
    assert "Suggested bid" in after.league(DYNASTY)
    # The league not renewed yet has nothing to count, and is left out.
    assert REDRAFT not in after.out


def test_with_no_draft_to_come_a_league_s_pickups_count_week_1_on(run: Run) -> None:
    """A draft of an earlier season is over, whatever Sleeper lists, and with none of the new
    season's listed nothing shows whether the league takes adds."""
    fake = dynasty_sleeper(PRESEASON)
    renew(fake)
    hold_draft(fake, "pre_draft", offseason_adds=0)
    fake.routes[f"/league/{RENEWED_ID}/drafts"][0]["season"] = "2026"

    shown = run(fake, "waivers", data=with_2027(season_dataset()))

    assert shown.league(DYNASTY).startswith(
        f"  {no_draft('2027')}\n  Waiver targets for weeks 1 to 17\n"
    )
    assert "Suggested bid" in shown.league(DYNASTY)


# The keeper league's best pickup once the schedule is out, with its bid.
KEEPER_PICKUP = [
    "  Waiver targets for weeks 1 to 17",
    (
        "    1. Add Sore Catcher (WR, BUF), drop Last Man (WR, DAL): +159.3 points, >99% to add "
        "points"
    ),
    "         - Suggested bid: $32 of the $63 you have left.",
]


def empty(fake: FakeSleeper) -> None:
    """Take every player off the owner's team in the first league."""
    fake.routes[f"/league/{LEAGUE_ID}/rosters"][0] |= {
        "players": [],
        "starters": [],
        "reserve": [],
        "taxi": [],
    }


@pytest.mark.parametrize("status", ["pre_draft", "drafting"])
def test_before_its_draft_a_renewed_keeper_league_that_takes_no_add_suggests_no_move(
    run: Run, status: str
) -> None:
    """As a dynasty league does, once the schedule is out: its team has last season's players."""
    fake = keeper_sleeper(PRESEASON)
    renew(fake)
    hold_draft(fake, status, offseason_adds=0)

    shown = run(fake, "waivers", data=with_2027(season_dataset()))

    assert (shown.code, shown.err) == (0, "")
    assert f"{KEEPER} (2027), week 1: Synthetic Squad\n  {after_draft('2027')}\n" in shown.out
    assert "Waiver targets" not in shown.out
    assert "Sore Catcher" not in shown.out


def test_a_renewed_keeper_league_with_another_setting_says_its_pickups_may_wait(
    run: Run,
) -> None:
    fake = keeper_sleeper(PRESEASON)
    renew(fake)
    hold_draft(fake, "pre_draft", offseason_adds=1)

    shown = run(fake, "waivers", data=with_2027(season_dataset()))

    assert (shown.code, shown.err) == (0, "")
    assert shown.league(KEEPER).split("\n")[:4] == [f"  {may_wait('2027')}", *KEEPER_PICKUP]


def test_before_a_draft_with_no_date_a_renewed_keeper_league_lists_its_pickups_with_a_caution(
    run: Run,
) -> None:
    fake = keeper_sleeper(PRESEASON)
    renew(fake)
    hold_draft(fake, "pre_draft", offseason_adds=0, start_time=None)

    shown = run(fake, "waivers", data=with_2027(season_dataset()))

    assert (shown.code, shown.err) == (0, "")
    assert shown.league(KEEPER).split("\n")[:4] == [f"  {no_date('2027')}", *KEEPER_PICKUP]


def test_a_renewed_league_s_pickups_say_both_that_they_may_wait_and_that_its_roster_is_locked(
    run: Run,
) -> None:
    fake = keeper_sleeper(PRESEASON)
    renew(fake)
    hold_draft(fake, "pre_draft", offseason_adds=0, start_time=None)
    fake.routes["/players/nfl"]["107"]["injury_status"] = None

    shown = run(fake, "waivers", data=with_2027(season_dataset()))

    assert (shown.code, shown.err) == (0, "")
    draft, lock, *rest = shown.league(KEEPER).split("\n")
    wait = no_date("2027")
    assert draft == f"  {wait}"
    assert "  Hurt Runner is on reserve and no longer qualifies for it, so Sleeper locks" in lock
    assert rest[:3] == KEEPER_PICKUP


def test_while_its_draft_is_under_way_a_renewed_keeper_league_suggests_no_move(run: Run) -> None:
    """With a setting other than the one seen in leagues that take no add before their draft."""
    fake = keeper_sleeper(PRESEASON)
    renew(fake)
    hold_draft(fake, "drafting", offseason_adds=1)

    shown = run(fake, "waivers", data=with_2027(season_dataset()))

    assert (shown.code, shown.err) == (0, "")
    assert f"{KEEPER} (2027), week 1: Synthetic Squad\n  {after_draft('2027')}\n" in shown.out
    assert "Sore Catcher" not in shown.out


@pytest.mark.parametrize("offseason_adds", [None, 0])
def test_a_renewed_keeper_league_with_no_draft_listed_says_its_pickups_may_not_be_open(
    run: Run, offseason_adds: int | None
) -> None:
    fake = keeper_sleeper(PRESEASON)
    renew(fake)
    league = fake.routes[LEAGUES_2027][0]
    league["settings"] = league["settings"] | {"offseason_adds": offseason_adds}

    shown = run(fake, "waivers", data=with_2027(season_dataset()))

    assert (shown.code, shown.err) == (0, "")
    assert shown.league(KEEPER).split("\n")[:4] == [f"  {no_draft('2027')}", *KEEPER_PICKUP]


def test_once_its_draft_is_over_a_renewed_keeper_league_lists_week_1_pickups(run: Run) -> None:
    """Not stashes: only a dynasty league counts the seasons after this one."""
    fake = keeper_sleeper(PRESEASON)
    renew(fake)
    hold_draft(fake, "complete", offseason_adds=0)

    shown = run(fake, "waivers", data=with_2027(season_dataset()))

    assert (shown.code, shown.err) == (0, "")
    assert f"{KEEPER} (2027), week 1: Synthetic Squad\n{KEEPER_PICKUP[0]}\n" in shown.out
    assert shown.league(KEEPER).split("\n")[:3] == KEEPER_PICKUP
    for line in (after_draft("2027"), may_wait("2027"), no_date("2027"), no_draft("2027")):
        assert line not in shown.out
    assert "Stashes" not in shown.out


def test_the_html_page_of_a_renewed_keeper_league_says_when_adds_open(
    run: Run, tmp_path: Path
) -> None:
    """Under the team's lineup, as `waivers` says it, before a draft of a league that takes no
    add before it."""
    page = tmp_path / "week1.html"
    fake = keeper_sleeper(PRESEASON)
    renew(fake)
    hold_draft(fake, "pre_draft", offseason_adds=0)

    shown = run(fake, "waivers", "--html", str(page), data=with_2027(season_dataset()))

    assert (shown.code, shown.err) == (0, "")
    written = page.read_text(encoding="utf-8")
    assert f"<h3>Waiver targets</h3>\n<p>{html_prose(after_draft('2027'))}</p>" in written
    assert "Sore Catcher" not in written


@pytest.mark.parametrize("draft", [0, 1, None], ids=["no-add", "another-setting", "no-draft"])
@pytest.mark.parametrize(
    ("sleeper", "name", "scheduled"),
    [
        (keeper_sleeper, KEEPER, True),
        (dynasty_sleeper, DYNASTY, True),
        (dynasty_sleeper, DYNASTY, False),
    ],
    ids=["keeper", "dynasty", "dynasty-between-seasons"],
)
def test_a_renewed_team_with_no_players_says_so_whatever_its_draft(
    run: Run,
    sleeper: Callable[[Mapping[str, Any]], FakeSleeper],
    name: str,
    scheduled: bool,
    draft: int | None,
) -> None:
    """It gets no pickup either way, so the draft is not looked at, in any kind of league: once
    the schedule is out, and in a dynasty league before it too, where its stashes are listed.
    `draft` is the league's `offseason_adds` with a draft of the new season listed, or None
    with none listed."""
    fake = sleeper(PRESEASON if scheduled else OFFSEASON)
    empty(fake)
    renew(fake)
    if draft is not None:
        hold_draft(fake, "pre_draft", offseason_adds=draft)

    data = with_2027(season_dataset()) if scheduled else season_dataset()
    shown = run(fake, "waivers", data=data)

    assert (shown.code, shown.err) == (0, "")
    assert shown.league(name).startswith(f"  {NO_PLAYERS}")
    for line in (after_draft("2027"), may_wait("2027"), no_date("2027"), no_draft("2027")):
        assert line not in shown.out


def test_a_team_out_of_its_league_brings_no_notes_on_this_season(run: Run) -> None:
    """One without players, in a league without playoffs, whose week 17 is still to play."""
    fake = dynasty_sleeper(WEEK_17)
    # The dynasty league's playoffs end in week 16 with four teams.
    fake.routes[LEAGUES_2026][0]["settings"]["playoff_teams"] = 4
    del fake.routes[LEAGUES_2026][1]["settings"]["playoff_week_start"]
    fake.routes[f"/league/{OTHER_LEAGUE_ID}/rosters"][0] |= {
        "players": [],
        "starters": [],
        "reserve": [],
        "taxi": [],
    }

    shown = run(fake, "waivers", data=season_dataset(16))

    assert NO_PLAYERS in shown.league(REDRAFT)
    assert REDRAFT_CLOSED in shown.league(DYNASTY)
    assert FOOTNOTES[0] not in shown.out


def test_a_league_without_playoffs_counts_week_17_and_never_week_18(
    run: Run, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Sleeper gives such a league no week its playoffs start, and week 17 is taken as its last."""
    fakes = dynasty_sleeper(WEEK_17), dynasty_sleeper(WEEK_18)
    for fake in fakes:
        for league in fake.routes[LEAGUES_2026]:
            del league["settings"]["playoff_week_start"]

    monkeypatch.setattr(cli, "current_time", lambda: FIRST_GAME + timedelta(weeks=16, days=-3))
    last = run(fakes[0], "waivers", data=season_dataset(16))
    monkeypatch.setattr(cli, "current_time", lambda: FIRST_GAME + timedelta(weeks=17, days=-3))
    after = run(fakes[1], "waivers", data=season_dataset(17))

    assert "season is over" not in last.out
    assert "  Waiver targets for week 17\n" in last.league(DYNASTY)
    closed = (
        "  This league's season is over: it has no playoffs, so its last week is taken to be "
        "week 17. No move is suggested: Sleeper does not carry a move made between the end of "
        "its season and the league's renewal into its 2027 season. Moves open again in the 2027 "
        "league.\n"
    )
    assert closed in after.league(DYNASTY)
    assert closed in after.league(REDRAFT)
    assert "Waiver targets" not in after.out


def test_the_html_page_says_under_the_lineup_that_no_move_is_suggested(
    run: Run, tmp_path: Path
) -> None:
    page = tmp_path / "week18.html"
    fake = dynasty_sleeper(WEEK_18)
    for league_id in (LEAGUE_ID, OTHER_LEAGUE_ID):
        fake.routes[f"/league/{league_id}/matchups/18"] = []

    shown = run(fake, "waivers", "--html", str(page), data=season_dataset(17))

    assert (shown.code, shown.err) == (0, "")
    written = page.read_text(encoding="utf-8")
    assert written.count("<h3>Waiver targets</h3>") == 2
    assert "No move is suggested: Sleeper does not carry a move" in written
    assert "Stashes" not in written


def test_the_html_page_names_the_renewed_league_above_its_stashes(run: Run, tmp_path: Path) -> None:
    """Under the lineup of the league it was renewed from."""
    page = tmp_path / "week18.html"
    fake = dynasty_sleeper(WEEK_18)
    for league_id in (LEAGUE_ID, OTHER_LEAGUE_ID):
        fake.routes[f"/league/{league_id}/matchups/18"] = []
    renew(fake)
    hold_draft(fake, "complete", offseason_adds=0)

    shown = run(fake, "waivers", "--html", str(page), data=season_dataset(17))

    assert (shown.code, shown.err) == (0, "")
    written = page.read_text(encoding="utf-8")
    assert (
        f"<p>In the renewed league, {DYNASTY} (2027):</p>\n<h3>Stashes for later seasons</h3>"
    ) in written
    assert written.count("In the renewed league") == 1
    assert "No move is suggested: Sleeper does not carry a move" in written


def test_between_seasons_the_html_page_has_no_week_to_look_at(run: Run, tmp_path: Path) -> None:
    """It has the start/sit calls, so it gets the answer `start-sit --html` gets."""
    fake = dynasty_sleeper(OFFSEASON)
    renew(fake)
    argv = ("--html", str(tmp_path / "page.html"))

    shown = run(fake, "waivers", *argv)
    other = run(fake, "start-sit", *argv)

    assert (shown.code, shown.out, shown.err) == (other.code, other.out, other.err)
    assert shown.err.startswith(SEASON_OVER)


def test_a_trade_between_two_dynasty_leagues_asks_which(run: Run) -> None:
    fake = dynasty_sleeper()
    fake.routes[LEAGUES_2026][1]["settings"]["type"] = 2

    shown = run(fake, *TRADE)

    assert shown.code == 2
    assert "a trade is in one league" in shown.err


def test_once_the_schedule_is_out_a_renewed_league_counts_from_week_1(run: Run) -> None:
    fake = dynasty_sleeper(PRESEASON)
    renew(fake, redraft=True)
    let_go(fake, "201")

    shown = run(fake, "values", data=with_2027(season_dataset()))
    trade = run(fake, *TRADE, "--league", "Everlasting", data=with_2027(season_dataset()))

    assert f"{DYNASTY} (2027): Synthetic Squad\n  Values for weeks 1 to 17 and the" in shown.out
    assert f"{REDRAFT} (2027): Synthetic Squad\n  Values for weeks 1 to 16, with" in shown.out
    # He counts at his rate in every week until the season begins, in the dynasty league only.
    assert "Wire Wonder (WR) [Unsigned]" in shown.league(DYNASTY)
    assert "Wire Wonder" not in shown.league(REDRAFT)
    assert UNSIGNED_NOTE in shown.out
    assert "You get Wire Wonder (WR) [Unsigned]." in trade.out
    assert UNSIGNED_NOTE in trade.out


def test_once_week_1_begins_a_player_left_out_for_having_no_nfl_team_is_said_to_have_none(
    run: Run,
) -> None:
    """The day before he counts at his rate and is marked. His drop needs its reason."""
    before, after = dynasty_sleeper(PRESEASON), dynasty_sleeper(WEEK_1_2027)
    for fake in (before, after):
        renew(fake)
        for player_id in ("103", "106", "201"):
            let_go(fake, player_id)
        rosters = fake.routes[f"/league/{RENEWED_ID}/rosters"]
        rosters[0] = {**rosters[0], "players": ["101", "102", "103", "106"], "reserve": []}
        rosters[0]["starters"] = ["101", "102", "103", "0", "0"]
    data = with_2027(season_dataset())
    trade = ("trade", "--give", "Receiver", "--get", "Wire")

    counted = run(before, "values", data=data).out
    left_out = run(after, "values", data=data).out
    traded = run(after, *trade, data=data).out
    lineup = run(after, "start-sit", data=data).out
    projected = run(after, "projections", data=data).out

    assert "Wade Receiver (WR) [Unsigned]" in counted
    assert "Not valued" not in counted
    assert "[Unsigned]" not in left_out
    assert "      Not valued: 2 with no NFL team.\n" in left_out
    assert "Not valued: Wade Receiver (WR) and Wire Wonder (WR), with no NFL team.\n" in traded
    assert "Take Wade Receiver (WR) out of WR: nobody available can replace him\n" in lineup
    assert "- Wade Receiver has no NFL team, by a player list that is out of date.\n" in lineup
    assert "Tad Ender (TE)" in lineup
    assert "- He has no NFL team, by a player list that is out of date.\n" in lineup
    assert "There is no projection for him" not in lineup
    assert "Wade Receiver (WR)                          no NFL team\n" in projected


def test_before_the_season_a_player_left_out_with_no_nfl_team_is_said_to_have_missed_the_last(
    run: Run,
) -> None:
    """Having no team is not why alone: one who played in the season before still counts."""
    fake = dynasty_sleeper(PRESEASON)
    renew(fake)
    let_go(fake, "103")
    rosters = fake.routes[f"/league/{RENEWED_ID}/rosters"]
    rosters[0] = {**rosters[0], "players": ["101", "102", "103", "110"], "reserve": []}
    rosters[0]["starters"] = ["101", "102", "103", "0", "0"]
    data = with_2027(season_dataset())

    values = run(fake, "values", data=data).out
    trade = run(fake, "trade", "--give", "Agent", "--get", "Wire", data=data).out

    assert "Wade Receiver (WR) [Unsigned]" in values
    assert "      Not valued: 1 with no NFL team and no game in 2026.\n" in values
    assert "    Not valued: Free Agent (WR), with no NFL team and no game in 2026.\n" in trade


@pytest.mark.parametrize("statistics", [False, True])
def test_the_day_after_the_first_game_a_later_week_counts_the_unsigned_too(
    run: Run, statistics: bool
) -> None:
    """Its score is in, its statistics may be, and Sleeper still says it is the preseason."""
    fake = dynasty_sleeper(PRESEASON)
    renew(fake)
    let_go(fake, "103")
    data = with_2027(season_dataset(), opened=True)
    if statistics:
        opener = replace(data.logs["101"][0], season=2027, week=1)
        data = replace(data, logs={**data.logs, "101": [*data.logs["101"], opener]})

    for week in ((), ("--week", "2")):
        shown = run(fake, "values", *week, data=data)

        assert "Wade Receiver (WR) [Unsigned]" in shown.league(DYNASTY)
        assert UNSIGNED_NOTE in shown.out


def test_before_the_season_a_trade_s_values_are_the_ones_values_lists(run: Run) -> None:
    """A free agent of the league with no NFL team is among the players a replacement is found
    from in both."""
    fake = dynasty_sleeper(PRESEASON)
    renew(fake)
    let_go(fake, "204")
    data = with_2027(season_dataset())

    values = run(fake, "values", data=data).league(DYNASTY)
    trade = run(fake, "trade", "--give", "Ender", "--get", "Wire", data=data).out

    assert "Sore Catcher (WR) [Out] [Unsigned]" in values
    for name in ("Tad Ender (TE, DET)", "Wire Wonder (WR, DET)"):
        listed, traded = (
            next(line for line in text.splitlines() if name in line and "+" in line)
            for text in (values.split("most valuable")[1], trade.split("Value above")[1])
        )
        assert re.findall(r"[+-]\d+\.\d", listed) == re.findall(r"[+-]\d+\.\d", traded)


def test_the_unsigned_count_in_a_renewed_league_beside_one_not_renewed(run: Run) -> None:
    fake = dynasty_sleeper(PRESEASON)
    fake.routes[LEAGUES_2026][1]["settings"]["type"] = 2
    fake.routes |= {f"/league/{OTHER_LEAGUE_ID}/{part}": [] for part in ("traded_picks", "drafts")}
    renew(fake)
    let_go(fake, "103")

    shown = run(fake, "values", data=with_2027(season_dataset()))

    assert "Values for weeks 1 to 17 and the seasons" in shown.league(DYNASTY)
    assert "Wade Receiver (WR) [Unsigned]" in shown.league(DYNASTY)
    assert "Values for the seasons from 2027 on" in shown.league(REDRAFT)
    assert "Wade Receiver (WR) [Unsigned]" in shown.league(REDRAFT)


def test_a_dynasty_league_not_renewed_yet_goes_on_beside_the_next_season_s(run: Run) -> None:
    fake = dynasty_sleeper(PRESEASON)
    renew(fake, redraft=True)
    fake.routes[LEAGUES_2027].pop(0)

    shown = run(fake, "values", data=with_2027(season_dataset()))
    alone = run(fake, *TRADE, "--league", "Everlasting", data=with_2027(season_dataset()))

    assert shown.code == 0
    headings = [line for line in shown.out.splitlines() if re.match(r"\S.* \(20\d\d\)", line)]
    assert headings == [
        f"{REDRAFT} (2027): Synthetic Squad",
        f"{DYNASTY} (2026): Synthetic Squad",
    ]
    assert "Values for weeks 1 to 16, with 2 teams." in shown.league(REDRAFT)
    assert "Values for the seasons from 2027 on, with 2 teams." in shown.league(DYNASTY)
    assert "+1171.3" in shown.league(DYNASTY)
    assert alone.code == 0
    assert "For you: +520.0 points." in alone.out
    # Only the next season's leagues rest on last season's games alone.
    assert shown.out.count(no_statistics_note(2027)) == 1
    assert f"For the 2027 leagues: {no_statistics_note(2027)}" in shown.out
    assert no_statistics_note(2027) not in alone.out


def test_leagues_of_one_season_need_no_word_on_which_the_note_is_for(run: Run) -> None:
    fake = dynasty_sleeper(PRESEASON)
    renew(fake, redraft=True)

    shown = run(fake, "values", data=with_2027(season_dataset()))

    assert shown.out.count(no_statistics_note(2027)) == 1
    assert "For the 2027 leagues" not in shown.out


def test_with_no_league_renewed_the_dynasty_league_goes_on_until_the_next_season(run: Run) -> None:
    """The league of one season has nothing left to say then, and is left out."""
    shown = run(dynasty_sleeper(PRESEASON), "values", data=with_2027(season_dataset()))

    assert shown.code == 0
    assert "Values for the seasons from 2027 on, with 2 teams." in shown.out
    assert REDRAFT not in shown.out


@pytest.mark.parametrize("dynasty_renewed", [True, False])
def test_a_week_the_schedule_does_not_have_is_said(run: Run, dynasty_renewed: bool) -> None:
    """Sleeper's season has moved on to 2027, whose games nflverse does not have yet."""
    fake = dynasty_sleeper(PRESEASON)
    renew(fake, redraft=True)
    if not dynasty_renewed:
        fake.routes[LEAGUES_2027].pop(0)

    shown = run(fake, "values")

    assert (shown.code, shown.out) == (1, "")
    assert "no regular-season games" in shown.err


def test_a_league_of_another_name_is_an_error(run: Run) -> None:
    shown = run(dynasty_sleeper(), "values", "--league", "Nowhere")

    assert shown.code != 0
    assert "Nowhere" in shown.err


def test_a_league_you_have_no_team_in_says_so(run: Run) -> None:
    fake = dynasty_sleeper()
    fake.routes[LEAGUES_2026][1]["settings"]["type"] = 2
    for roster in fake.routes[f"/league/{OTHER_LEAGUE_ID}/rosters"]:
        roster["owner_id"] = "1"

    shown = run(fake, "values")

    assert "You have no team in this league." in shown.league(REDRAFT)


def test_waivers_show_a_dynasty_league_not_renewed_yet_beside_the_next_season_s(
    run: Run,
) -> None:
    """Before week 1, the next season's leagues from week 1, then the dynasty league of the
    season just played, whose moves are closed till it is renewed."""
    fake = dynasty_sleeper(PRESEASON)
    renew(fake, redraft=True)
    fake.routes[LEAGUES_2027].pop(0)

    shown = run(fake, "waivers", data=with_2027(season_dataset()))

    assert shown.code == 0
    headings = [line for line in shown.out.splitlines() if re.match(r"\S.* \(20\d\d\)", line)]
    assert headings == [
        f"{REDRAFT} (2027), week 1: Synthetic Squad",
        f"{DYNASTY} (2026): Synthetic Squad",
    ]
    assert "  Waiver targets for weeks 1 to 16\n" in shown.league(REDRAFT)
    assert shown.league(DYNASTY) == f"{DYNASTY_CLOSED}\n"
    assert FOOTNOTES[0] in shown.out
    # Only the next season's leagues rest on last season's games alone.
    assert shown.out.count(no_statistics_note(2027)) == 1
    assert f"For the 2027 leagues: {no_statistics_note(2027)}" in shown.out
