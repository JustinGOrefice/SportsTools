"""The weekly commands, the digest and the alerts in a league that cuts the lowest score each
week, against the fake Sleeper and synthetic data. Nothing here is real league data.

The made-up league is Sleeper's type 3, with no playoffs. It has sixteen teams from week 1
unless a test says otherwise, so that one team a week leaves two in week 15. Week 15 is the
week Sleeper says it is.
"""

from datetime import timedelta
from html import escape
from pathlib import Path

import pytest

from sportstools import cli
from sportstools.cli import main
from sportstools.config import Settings
from sportstools.lineup import matchup_report, playoffs_report
from sportstools.lineup.alerts import GUILLOTINE_CAPPED, LISTED_COMPLETE, guillotine_over
from sportstools.lineup.guillotine import CUT
from sportstools.lineup.report import html_prose
from sportstools.projections.models import Dataset, Schedule
from sportstools.projections.sources import BASELINE
from sportstools.push import notify
from sportstools.push.digest import NOTHING
from sportstools.push.webpush import PushKey
from sportstools.store import FILE_NAME, Store
from sportstools.waivers import report as waiver_report
from sportstools.waivers.report import guillotine_last_bid
from sportstools.waivers.targets import CUT_WAIVERS
from tests.fakes import (
    LEAGUE_ID,
    SEASON,
    USER_ID,
    FakeSleeper,
    cut_roster_json,
    game,
    guillotine_json,
    log,
    roster_json,
    set_week,
    standard_dataset,
    standard_sleeper,
)
from tests.test_cli_alerts_watch import PHONE, PushService
from tests.test_cli_matchups import FRIDAY
from tests.waivers.builders import waiver_dataset, waiver_sleeper

LEAGUES = f"/user/{USER_ID}/leagues/nfl/{SEASON}"
ROSTERS = f"/league/{LEAGUE_ID}/rosters"
HEADING = "Synthetic League (2026), week 15: Synthetic Squad"


def cutting(  # noqa: PLR0913 - the league's shape, each part named
    fake: FakeSleeper,
    left: int,
    *,
    teams: int = 16,
    start_week: int = 1,
    last_chopped_leg: int | None = None,
    status: str = "in_season",
    mine_cut: bool = False,
) -> FakeSleeper:
    """Make the made-up league one that cuts the lowest score each week, with `teams` teams
    from `start_week`, of which `left` still have players: yours, unless `mine_cut`, the rival
    and teams of made-up players. Every other team has been cut."""
    league = guillotine_json(teams, start_week, last_chopped_leg, status)
    fake.routes[LEAGUES][0] = league
    fake.routes[f"/league/{LEAGUE_ID}"] = league
    mine, rival = fake.routes[ROSTERS][:2]
    if mine_cut:
        mine = cut_roster_json(1, USER_ID)
    if not rival.get("players"):
        rival = rival | {"starters": ["302"], "players": ["302"]}
    others = [
        roster_json(roster_id=team, owner_id=f"9000000000000{team:05}", starters=[f"3{team:02}"])
        | {"players": [f"3{team:02}"], "reserve": None}
        for team in range(3, teams + 1)
    ]
    kept = [rival, *others][: left if mine_cut else left - 1]
    cut = [cut_roster_json(team) for team in range(len(kept) + 2, teams + 1)]
    fake.routes[ROSTERS] = [mine, *kept, *cut]
    return fake


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    # The figures these tests check were worked out with the baseline's projections.
    return Settings(
        sleeper_username="test_manager",
        cache_dir=tmp_path / "cache",
        data_dir=tmp_path / "data",
        projection_source=BASELINE,
        push_key=PushKey.generate().setting(),
    )


@pytest.fixture(autouse=True)
def friday(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cli, "current_time", lambda: FRIDAY)


def run(fake: FakeSleeper, settings: Settings, *argv: str, dataset: Dataset | None = None) -> int:
    return main(
        [*argv, "--league", LEAGUE_ID],
        settings=settings,
        client=fake.client(),
        dataset=dataset or waiver_dataset(),
    )


def with_week_18() -> Dataset:
    """The waiver dataset, with week 18's games to come."""
    found = waiver_dataset()
    first = found.schedule.games[0].kickoff
    assert first is not None
    later = [
        game(18, home, away, kickoff=first + timedelta(weeks=17))
        for home, away in [("KC", "DAL"), ("MIA", "BUF"), ("DET", "GB")]
    ]
    return Dataset(found.logs, found.positions, Schedule([*found.schedule.games, *later]))


def test_the_made_up_league_has_the_teams_it_is_given() -> None:
    fake = cutting(standard_sleeper(), 3)
    rosters = fake.routes[ROSTERS]

    assert len(rosters) == 16
    assert [bool(roster.get("players")) for roster in rosters] == [True] * 3 + [False] * 13
    assert [roster["roster_id"] for roster in rosters] == list(range(1, 17))
    mine_cut = cutting(standard_sleeper(), 3, mine_cut=True).routes[ROSTERS]
    assert [bool(roster.get("players")) for roster in mine_cut] == [False, *[True] * 3] + [
        False
    ] * 12


def test_start_sit_and_its_page_tell_a_cut_team_so(
    settings: Settings, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = cutting(standard_sleeper(), 3, last_chopped_leg=14, start_week=2, mine_cut=True)
    target = tmp_path / "week15.html"

    assert run(fake, settings, "start-sit", "--html", str(target)) == 0

    out = capsys.readouterr().out
    assert f"{HEADING}\n  {CUT}\n" in out
    assert "This team has no players." not in out
    assert f"<p>{escape(CUT)}</p>" in target.read_text(encoding="utf-8")


# What each command says in week 16 of a league whose first cut came in week 4, as the
# teams left count its weeks.
LATE_CUT_WEEK_16 = {
    "start-sit": "Recommended lineup",
    "alerts": "Lineup alerts for week 16 of 2026",
    # The one cut, in week 4, leaves the next for week 5, whose games are over, so at one
    # cut a week the teams left in week 16 are not known until Sleeper makes it.
    "matchups": matchup_report.cut_to_come(16, 5),
    "waivers": "Waiver targets for weeks 16 to 17",
    "values": "Values for weeks 16 to 17, with the 15 teams left.",
    "playoffs": playoffs_report.cut_to_make(16, 5),
    "trade": "A trade with Rival Manager, counted over weeks 16 to 17.",
}


@pytest.mark.parametrize("command", list(LATE_CUT_WEEK_16))
def test_the_teams_left_count_a_league_s_weeks_after_a_late_first_cut(
    settings: Settings, capsys: pytest.CaptureFixture[str], command: str
) -> None:
    """One team cut in week 4 leaves fifteen for week 5, who play to week 17: by the settings
    alone, which take a team to be cut each week from week 1, the league would be over after
    week 15. The rival has the free agents a trade gets."""
    league = trading(waiver_sleeper()) if command == "trade" else waiver_sleeper()
    fake = cutting(league, 15, last_chopped_leg=4)
    set_week(fake, 16)
    fake.routes[f"/league/{LEAGUE_ID}/matchups/16"] = []
    trade = ["--give", "Rush", "--get", "wire"] if command == "trade" else []

    assert run(fake, settings, command, *trade) == 0

    out = capsys.readouterr().out
    assert LATE_CUT_WEEK_16[command] in out
    assert "This league's season is over" not in out


@pytest.mark.parametrize(
    ("command", "expected"),
    [
        ("waivers", "  Waiver targets for weeks 15 to 17"),
        ("values", "  Values for weeks 15 to 17, with the 15 teams left."),
        ("trade", "  A trade with Rival Manager, counted over weeks 15 to 17."),
    ],
)
def test_after_a_late_first_cut_the_moves_count_the_weeks_the_teams_left_play(
    settings: Settings, capsys: pytest.CaptureFixture[str], command: str, expected: str
) -> None:
    """By the settings alone, week 15 would be the last. The rival has the free agents a
    trade gets."""
    league = trading(waiver_sleeper()) if command == "trade" else waiver_sleeper()
    fake = cutting(league, 15, last_chopped_leg=4)
    trade = ["--give", "Rush", "--get", "wire"] if command == "trade" else []

    assert run(fake, settings, command, *trade) == 0

    assert capsys.readouterr().out.splitlines()[1] == expected


def test_matchups_are_left_to_sleeper_once_a_week_still_counted_has_kicked_off(
    settings: Settings, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Week 16 of a league whose first cut came in week 15, the night after its games, is
    still one of its weeks, so the matchup is locked and not over. By the settings alone the
    league would be over after week 15."""
    dataset = waiver_dataset()
    kicked_off = max(
        found.kickoff
        for found in dataset.schedule.games
        if found.week == 16 and found.kickoff is not None
    )
    monkeypatch.setattr(cli, "current_time", lambda: kicked_off + timedelta(hours=5))
    fake = cutting(waiver_sleeper(), 15, last_chopped_leg=15)
    set_week(fake, 16)

    assert run(fake, settings, "matchups", dataset=dataset) == 0

    assert f"week 16: Synthetic Squad\n  {matchup_report.LOCKED}\n" in capsys.readouterr().out


def test_alerts_tell_a_cut_team_so(settings: Settings, capsys: pytest.CaptureFixture[str]) -> None:
    fake = cutting(standard_sleeper(), 3, last_chopped_leg=14, start_week=2, mine_cut=True)

    assert run(fake, settings, "alerts") == 0

    assert f"Synthetic League (2026): Synthetic Squad\n  {CUT}\n" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("shape", "week", "expected"),
    [
        # Sixteen teams from week 1: the last two played in week 15.
        ({"teams": 16}, 16, guillotine_over(15)),
        # Eighteen from week 2 would play past week 17.
        ({"teams": 18, "start_week": 2}, 18, GUILLOTINE_CAPPED),
    ],
    ids=["after the last two", "after week 17"],
)
def test_after_its_last_week_the_league_s_season_is_over(
    settings: Settings,
    capsys: pytest.CaptureFixture[str],
    shape: dict[str, int],
    week: int,
    expected: str,
) -> None:
    fake = cutting(standard_sleeper(), 2, **shape)
    set_week(fake, week)
    fake.routes[f"/league/{LEAGUE_ID}/matchups/{week}"] = []

    for command in ("alerts", "start-sit", "matchups", "waivers"):
        assert run(fake, settings, command, dataset=with_week_18()) == 0
        assert expected in capsys.readouterr().out, command


def test_matchups_tell_a_cut_team_so(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = cutting(standard_sleeper(), 3, last_chopped_leg=13, mine_cut=True)

    assert run(fake, settings, "matchups") == 0

    assert f"{HEADING}\n  {CUT}\n" in capsys.readouterr().out


def test_playoffs_give_the_chance_to_be_the_last_team_left(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    """Thirteen teams cut in weeks 2 to 14 leave three for week 15. The rival and the third
    team have made-up players with no games behind them, so each scores 0 in each week, level
    with the other."""
    fake = cutting(standard_sleeper(), 3, start_week=2, last_chopped_leg=14)

    assert run(fake, settings, "playoffs") == 0

    out = capsys.readouterr().out
    assert (
        "Synthetic League (2026): Synthetic Squad\n"
        "  Chance to be the last team left: >99%.\n"
        "  Chance to survive week 15's cut: >99%. 3 teams are left and one is cut each week, "
        "so the last two play in week 16.\n"
    ) in out
    assert "    Rival Manager                              1450.62      50%        <1%\n" in out
    assert f"  {playoffs_report.NO_PLAYOFFS}\n" not in out


def test_once_one_team_is_left_playoffs_say_it_has_won_the_league(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    """Week 15's cut is made, and Sleeper's week has not moved on: your team is the one left."""
    fake = cutting(standard_sleeper(), 1, last_chopped_leg=15)

    assert run(fake, settings, "playoffs") == 0

    out = capsys.readouterr().out
    assert f"Synthetic League (2026): Synthetic Squad\n  {playoffs_report.YOU_LAST}\n\n" in out


def test_once_one_team_is_left_a_cut_team_is_told_who_has_won(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = cutting(standard_sleeper(), 1, last_chopped_leg=15, mine_cut=True)

    assert run(fake, settings, "playoffs") == 0

    assert (
        f"  {CUT}\n  Rival Manager is the last team left: it has won the league.\n\n"
        in capsys.readouterr().out
    )


def test_past_week_17_playoffs_leave_the_chance_to_be_the_last_team_left_out(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    """One team cut in week 14, the league's first, leaves fifteen for week 15, who would play
    past week 17."""
    fake = cutting(standard_sleeper(), 15, start_week=14, last_chopped_leg=14)

    assert run(fake, settings, "playoffs") == 0

    out = capsys.readouterr().out
    assert (
        "  Chance to survive week 15's cut: >99%. 15 teams are left and one is cut each week.\n"
        "  Each team left, with its points so far and its chance to survive week 15's cut:\n"
        "    Team                                        Points  Week 15\n"
    ) in out
    assert (
        "  At one cut a week the 15 teams left would play after week 17, and no week after week "
        "17 counts in a league without playoffs, so the chance to be the last team left is left "
        "out.\n"
    ) in out
    assert "Chance to be the last team left" not in out


def test_in_week_18_playoffs_say_when_the_last_two_teams_played(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    """Week 18 counts in no league, so the three teams left have no week to play."""
    fake = cutting(standard_sleeper(), 3, last_chopped_leg=13)
    set_week(fake, 18)

    assert run(fake, settings, "playoffs", dataset=with_week_18()) == 0

    lead = "This league cuts the lowest score each week, so it has no playoffs."
    assert f"  {lead} Its last two teams played in week 15.\n" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("teams", "expected"),
    [
        (16, "Its last two teams play in week 15."),
        (
            19,
            (
                "At one cut a week its last two teams would play after week 17, and no week after "
                "week 17 counts in a league without playoffs."
            ),
        ),
    ],
)
def test_during_the_draft_playoffs_say_when_the_last_two_teams_play(
    settings: Settings, capsys: pytest.CaptureFixture[str], teams: int, expected: str
) -> None:
    """The teams with players are not counted until the draft is over."""
    fake = cutting(standard_sleeper(), 3, teams=teams, status="drafting")

    assert run(fake, settings, "playoffs") == 0

    lead = "This league cuts the lowest score each week, so it has no playoffs."
    assert f"  {lead} {expected}\n" in capsys.readouterr().out


def test_before_the_draft_playoffs_say_your_team_has_no_players(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    """No pre-draft team has players or is called cut.

    This behavior is described in the Fantasy Football guide.
    """
    fake = cutting(standard_sleeper(), 3, status="pre_draft")
    fake.routes[ROSTERS] = [cut_roster_json(1, USER_ID)] + [
        cut_roster_json(team) for team in range(2, 17)
    ]

    assert run(fake, settings, "playoffs") == 0

    out = capsys.readouterr().out
    assert f"Synthetic Squad\n  {playoffs_report.NO_PLAYERS}\n\n" in out
    assert CUT not in out


def test_playoffs_say_the_last_two_teams_played_once_sleeper_lists_the_league_as_complete(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    """Week 15's cut is made, Sleeper lists the league as complete, and its week has not moved
    on: the other commands say the season is over."""
    fake = cutting(standard_sleeper(), 1, last_chopped_leg=15, status="complete")

    assert run(fake, settings, "playoffs") == 0
    lead = "This league cuts the lowest score each week, so it has no playoffs."
    assert f"  {lead} Its last two teams played in week 15.\n" in capsys.readouterr().out
    assert run(fake, settings, "start-sit") == 0
    assert "  This league's season is over: Sleeper lists it as complete.\n" in (
        capsys.readouterr().out
    )


@pytest.mark.parametrize(
    "command", ["start-sit", "alerts", "matchups", "playoffs", "waivers", "values", "exposure"]
)
def test_an_empty_team_is_told_its_finished_league_is_over(
    settings: Settings, capsys: pytest.CaptureFixture[str], command: str
) -> None:
    """Sleeper lists the league as complete and shows every team without players (#396)."""
    fake = cutting(standard_sleeper(), 1, last_chopped_leg=15, status="complete")
    fake.routes[ROSTERS] = [cut_roster_json(1, USER_ID)] + [
        cut_roster_json(team) for team in range(2, 17)
    ]

    assert run(fake, settings, command) == 0

    out = capsys.readouterr().out
    assert playoffs_report.NO_PLAYERS not in out
    expected = (
        playoffs_report.guillotine_no_playoffs(15, over=True)
        if command == "playoffs"
        else LISTED_COMPLETE
    )
    assert expected in out


def last_left_with_only_a_reserve_player() -> FakeSleeper:
    """Your team is the last one left, with one player on its reserve list, and Sleeper's league
    settings do not show the last cut yet."""
    fake = cutting(standard_sleeper(), 1)
    fake.routes[ROSTERS][0] |= {"starters": [], "players": ["101"], "reserve": ["101"]}
    return fake


@pytest.mark.parametrize("command", ["start-sit", "alerts", "matchups"])
def test_a_team_with_nobody_to_start_is_told_the_season_is_over_from_the_rosters(
    settings: Settings, capsys: pytest.CaptureFixture[str], command: str
) -> None:
    """Only the rosters say that the last two teams' cut is made (#396)."""
    assert run(last_left_with_only_a_reserve_player(), settings, command) == 0

    out = capsys.readouterr().out
    assert guillotine_over(15) in out
    assert playoffs_report.NO_PLAYERS not in out


def test_with_nobody_to_start_in_a_season_the_rosters_say_is_over_there_is_no_digest(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(last_left_with_only_a_reserve_player(), settings, "digest") == 0

    assert capsys.readouterr().out == f"{NOTHING}\n"


def test_playoffs_tell_a_cut_team_so_after_the_last_week_that_counts(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    """Twenty teams at one cut a week would play to week 19, so the season is over in week 18
    with three left."""
    fake = cutting(standard_sleeper(), 3, teams=20, last_chopped_leg=17, mine_cut=True)
    set_week(fake, 18)

    assert run(fake, settings, "playoffs", dataset=with_week_18()) == 0

    out = capsys.readouterr().out
    assert f"  {CUT}\n" in out
    assert playoffs_report.NO_PLAYERS not in out


def test_playoffs_tell_a_cut_team_so_and_show_it_the_teams_left(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = cutting(standard_sleeper(), 3, start_week=2, last_chopped_leg=14, mine_cut=True)

    assert run(fake, settings, "playoffs") == 0

    out = capsys.readouterr().out
    assert (
        f"  {CUT}\n"
        "  3 teams are left and one is cut each week, so the last two play in week 16.\n"
        "  Each team left, with its points so far and its chance to survive week 15's cut and to "
        "be the last team left:\n"
        "    Team                                        Points  Week 15  Last left\n"
    ) in out
    assert "(you)" not in out


def test_playoffs_tell_a_cut_team_so_while_the_teams_left_are_not_known(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    """One team cut in week 4 leaves the next cut for week 5, whose games are over, and
    Sleeper's week is 16, so at one cut a week the teams left in week 16 are not known."""
    fake = cutting(standard_sleeper(), 15, last_chopped_leg=4, mine_cut=True)
    set_week(fake, 16)

    assert run(fake, settings, "playoffs") == 0

    out = capsys.readouterr().out
    assert f"Synthetic Squad\n  {CUT} {playoffs_report.cut_to_make(16, 5)}\n\n" in out


def budgets(fake: FakeSleeper, mine: int, rival: int) -> FakeSleeper:
    """Give the league a budget of $1,000, with `mine` left to you and `rival` to the rival."""
    for found in (fake.routes[LEAGUES][0], fake.routes[f"/league/{LEAGUE_ID}"]):
        found["settings"] |= {"waiver_budget": 1000}
    rosters = fake.routes[ROSTERS]
    rosters[0]["settings"] = rosters[0]["settings"] | {"waiver_budget_used": 1000 - mine}
    rosters[1]["settings"] = rosters[1]["settings"] | {"waiver_budget_used": 1000 - rival}
    for roster in rosters[2:]:
        roster["settings"] = roster["settings"] | {"waiver_budget_used": 1000}
    return fake


def bids(out: str) -> list[str]:
    return [line.strip() for line in out.splitlines() if "Suggested bid" in line]


def test_waivers_bid_past_half_the_budget_in_the_week_the_last_two_teams_play(
    settings: Settings, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """#290's probe: in week 15 two teams are left, with $600 of your budget left and $300 of
    the rival's. Held to half, the bid would be $300, which the rival could match."""
    fake = budgets(cutting(waiver_sleeper(), 2, last_chopped_leg=14), 600, 300)
    target = tmp_path / "week15.html"

    assert run(fake, settings, "waivers", "--html", str(target)) == 0

    out = capsys.readouterr().out
    assert html_prose(guillotine_last_bid(15)) in target.read_text(encoding="utf-8")
    assert out.splitlines()[1] == "  Waiver targets for week 15"
    rival = "No other team with players and a manager has more than $300 left."
    assert bids(out)[0] == (
        f"- Suggested bid: $301 of the $600 you have left. {guillotine_last_bid(15)} {rival}"
    )
    assert guillotine_last_bid(15) == (
        "This league cuts a team each week, and its last two teams play in week 15. No week "
        "of its season is left after that one, and the waiver budget is taken to start again "
        "each season, so the bid is not held to half of what you have left."
    )


@pytest.mark.parametrize(
    ("left", "last_chopped_leg", "first"),
    [
        # Week 15's cut is made, and Sleeper's week has not moved on: the last two teams
        # play in week 16, and the bid is not held to half.
        (
            2,
            15,
            f"- Suggested bid: $301 of the $600 you have left. {guillotine_last_bid(16)} No "
            "other team with players and a manager has more than $300 left.",
        ),
        # The rosters show week 15's cut, and the league list, read before it, does not.
        (
            2,
            14,
            f"- Suggested bid: $301 of the $600 you have left. {guillotine_last_bid(16)} No "
            "other team with players and a manager has more than $300 left.",
        ),
        # Before week 15's cut three teams are left, and the bid is held to half.
        (3, 14, "- Suggested bid: $300 of the $600 you have left."),
    ],
    ids=["after the cut", "a league list read before it", "before it"],
)
def test_waivers_lift_the_cap_from_the_week_of_the_next_cut(
    settings: Settings,
    capsys: pytest.CaptureFixture[str],
    left: int,
    last_chopped_leg: int,
    first: str,
) -> None:
    """Sixteen teams from week 2: the last two play in week 16. Your team has let its two
    receivers go, so the one it starts adds enough for the bid to pass half."""
    fake = cutting(waiver_sleeper(), left, start_week=2, last_chopped_leg=last_chopped_leg)
    budgets(fake, 600, 300)
    fake.routes[ROSTERS][0] |= {
        "starters": ["101", "102", "0", "0", "105"],
        "players": ["101", "102", "105", "106", "107"],
    }

    assert run(fake, settings, "waivers") == 0

    out = capsys.readouterr().out
    assert out.splitlines()[1:3] == [
        "  Waiver targets for weeks 15 to 16",
        "    1. Add Wade Receiver (WR, MIA): +34.0 points, >99% to add points",
    ]
    assert bids(out)[0] == first


def test_after_week_17_would_be_the_last_two_teams_week_the_bid_says_week_17_is_the_last(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    """Eighteen teams from week 2 have three left in week 17, who would play to week 18."""
    fake = cutting(waiver_sleeper(), 3, teams=18, start_week=2, last_chopped_leg=16)
    set_week(fake, 17)
    budgets(fake, 600, 300)
    fake.routes[ROSTERS][0] |= {
        "starters": ["101", "102", "0", "0", "105"],
        "players": ["101", "102", "105", "106", "107"],
    }

    assert run(fake, settings, "waivers") == 0

    out = capsys.readouterr().out
    assert out.splitlines()[1] == "  Waiver targets for week 17"
    assert bids(out)[0] == (
        f"- Suggested bid: $301 of the $600 you have left. {waiver_report.LAST_WEEK_BID} No "
        "other team with players and a manager has more than $300 left."
    )


def test_waivers_tell_a_cut_team_so(settings: Settings, capsys: pytest.CaptureFixture[str]) -> None:
    fake = cutting(waiver_sleeper(), 3, last_chopped_leg=13, mine_cut=True)

    assert run(fake, settings, "waivers") == 0

    assert capsys.readouterr().out.splitlines()[:2] == [HEADING, f"  {CUT_WAIVERS}"]
    assert f"{CUT} No pickup is suggested." == CUT_WAIVERS


# Made-up quarterbacks nobody in the league has, by id: their team, its opponent and the
# yards each passes for a game.
PASSERS = {"401": ("KC", "DAL", 200.0), "402": ("MIA", "BUF", 180.0), "403": ("DET", "GB", 160.0)}


def one_passer_a_team(fake: FakeSleeper) -> Dataset:
    """Give the league a single starting slot, a quarterback's, and three more quarterbacks
    as free agents, five in all. The dataset returned has their games."""
    for player_id, (team, _, _) in PASSERS.items():
        fake.routes["/players/nfl"][player_id] = {
            "player_id": player_id,
            "first_name": "Spare",
            "last_name": f"Passer {player_id}",
            "full_name": f"Spare Passer {player_id}",
            "position": "QB",
            "team": team,
        }
    for found in (fake.routes[LEAGUES][0], fake.routes[f"/league/{LEAGUE_ID}"]):
        found["roster_positions"] = ["QB", *["BN"] * 8]
    base = waiver_dataset()
    logs = {
        player_id: [log(week, team, opponent, pass_yd=yards, pass_td=1.0) for week in range(1, 15)]
        for player_id, (team, opponent, yards) in PASSERS.items()
    }
    positions = dict.fromkeys(PASSERS, "QB")
    return Dataset(base.logs | logs, {**base.positions, **positions}, base.schedule)


def test_values_count_the_weeks_and_the_teams_left(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    """Sixteen teams from week 2, with three left in week 15. The three teams left start
    three quarterbacks, so the replacement is the fourth best of the five: sixteen teams
    would start all five."""
    fake = cutting(waiver_sleeper(), 3, start_week=2, last_chopped_leg=14)
    dataset = one_passer_a_team(fake)

    assert run(fake, settings, "values", dataset=dataset) == 0

    assert capsys.readouterr().out.splitlines()[1:3] == [
        "  Values for weeks 15 to 16, with the 3 teams left.",
        "  Replacement level: QB 22.9 (the 4th best).",
    ]


def test_during_the_draft_values_count_every_team(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    """Three teams have drafted players so far, and no team has been cut."""
    fake = cutting(waiver_sleeper(), 3, status="drafting")

    assert run(fake, settings, "values") == 0

    assert capsys.readouterr().out.splitlines()[1] == "  Values for week 15, with 16 teams."


def test_values_tell_a_cut_team_so(settings: Settings, capsys: pytest.CaptureFixture[str]) -> None:
    fake = cutting(waiver_sleeper(), 3, last_chopped_leg=13, mine_cut=True)

    assert run(fake, settings, "values") == 0

    assert f"Synthetic League (2026): Synthetic Squad\n  {CUT}\n" in capsys.readouterr().out


def trading(fake: FakeSleeper) -> FakeSleeper:
    """The rival has three of the free agents, as `test_cli_trade` gives it."""
    fake.routes[ROSTERS][1] |= {
        "players": ["201", "202", "203"],
        "starters": ["0", "202", "201", "203", "0"],
    }
    return fake


def test_a_trade_counts_only_the_weeks_to_the_last_two_teams(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = cutting(trading(waiver_sleeper()), 3, start_week=2, last_chopped_leg=14)

    assert run(fake, settings, "trade", "--give", "Rush", "--get", "wire") == 0

    lines = capsys.readouterr().out.splitlines()
    assert lines[1] == "  A trade with Rival Manager, counted over weeks 15 to 16."
    assert not any("Week 17" in line for line in lines)


def test_a_trade_reads_the_rosters_as_often_as_in_a_league_that_cuts_nobody(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    """With the cache skipped each read of the rosters is a call to Sleeper, and the rosters
    read to count the teams left are the ones the trade goes on to use."""
    argv = ["trade", "--give", "Rush", "--get", "wire", "--league", LEAGUE_ID]
    reads = []
    for fake in (
        trading(waiver_sleeper()),
        cutting(trading(waiver_sleeper()), 3, start_week=2, last_chopped_leg=14),
    ):
        client = fake.client(refresh=True)
        assert main(argv, settings=settings, client=client, dataset=waiver_dataset()) == 0
        reads.append(fake.requests.count(ROSTERS))

    assert "counted over weeks 15 to 16" in capsys.readouterr().out
    assert reads[0] == reads[1]


def test_lineup_shows_no_record_for_a_league_that_cuts_a_team_each_week(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    """As the web app shows none: the made-up team is 8-5-1 in any other league."""
    fake = cutting(standard_sleeper(), 3, last_chopped_leg=13)

    assert run(fake, settings, "lineup", dataset=standard_dataset()) == 0

    assert "\nSynthetic League (2026): Synthetic Squad\n" in capsys.readouterr().out


def test_a_cut_team_cannot_trade(settings: Settings, capsys: pytest.CaptureFixture[str]) -> None:
    fake = cutting(trading(waiver_sleeper()), 3, last_chopped_leg=13, mine_cut=True)

    assert run(fake, settings, "trade", "--give", "Rush", "--get", "wire") != 0

    assert CUT in capsys.readouterr().err


def test_the_digest_is_not_sent_for_a_cut_team(
    settings: Settings, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """No other league of the user's has a team of his, so no digest is left to send."""
    service = PushService()
    monkeypatch.setattr(notify, "open_http", service.client)
    fake = cutting(standard_sleeper(), 3, last_chopped_leg=13, mine_cut=True)
    assert settings.data_dir is not None
    Store(settings.data_dir / FILE_NAME).save_device(PHONE, FRIDAY)

    code = main(
        ["digest", "--send"], settings=settings, client=fake.client(), dataset=standard_dataset()
    )

    assert code == 0
    assert capsys.readouterr().out == f"{NOTHING}\n"
    assert service.requests == []
