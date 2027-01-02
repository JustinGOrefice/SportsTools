"""`playoffs` and the digest in a league that cuts the lowest score each week, where the chance
to be the last team left takes the place of the chance at the title. Against the fake Sleeper
and synthetic data: nothing here is real league data.

The made-up league is `test_cli_survival`'s: sixteen teams from week 3, with one cut in each of
weeks 3 to 14, so four teams are left for week 15, the week Sleeper says it is. At one cut a
week the last two play in week 17, and week 15's games are played again in weeks 16 and 17.
"""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from sportstools import cli, weekly
from sportstools.cli import main
from sportstools.config import Settings
from sportstools.lineup import matchup_report
from sportstools.lineup.guillotine import BEST_BALL_LATER
from sportstools.lineup.playoffs_report import (
    BEST_BALL,
    LAST_TEAM_HOW,
    best_ball_first,
    cut_to_make,
    guillotine_no_playoffs,
)
from sportstools.lineup.race import RaceWeek
from sportstools.lineup.survival import Survival, survival_odds
from sportstools.projections.models import Dataset, Schedule
from sportstools.projections.sources import BASELINE
from tests.api.builders import ReviewRecorder, make_engine, make_settings
from tests.fakes import (
    LEAGUE_ID,
    SEASON,
    USER_ID,
    FakeSleeper,
    game,
    guillotine_json,
    log,
    roster_json,
    set_week,
    standard_sleeper,
)
from tests.test_cli_matchups import FRIDAY, SUNDAY_NIGHT
from tests.test_cli_survival import cutting_league, survival_dataset

LEAGUES = f"/user/{USER_ID}/leagues/nfl/{SEASON}"


def last_team_dataset(found: Dataset | None = None) -> Dataset:
    """`test_cli_survival`'s dataset, or the one given, with week 15's games played again in week
    17 too."""
    found = found or survival_dataset()
    later = [
        replace(item, week=17, kickoff=item.kickoff + timedelta(weeks=2), played=False)
        for item in found.schedule.games
        if item.week == 15 and item.kickoff is not None
    ]
    return Dataset(found.logs, found.positions, Schedule([*found.schedule.games, *later]))


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    # The figures these tests check were worked out with the baseline's projections.
    return Settings(
        sleeper_username="test_manager", cache_dir=tmp_path / "cache", projection_source=BASELINE
    )


@pytest.fixture(autouse=True)
def friday(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cli, "current_time", lambda: FRIDAY)


def run(fake: FakeSleeper, settings: Settings, *argv: str, dataset: Dataset | None = None) -> int:
    return main(
        [*argv, "--league", LEAGUE_ID],
        settings=settings,
        client=fake.client(),
        dataset=dataset or last_team_dataset(),
    )


def section(out: str) -> list[str]:
    """The league's part of the report, from its title to the blank line after it."""
    lines = out.splitlines()
    start = lines.index("Synthetic League (2026): Synthetic Squad")
    return lines[start : lines.index("", start)]


def test_playoffs_give_the_chance_to_be_the_last_team_left(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = cutting_league(standard_sleeper())

    assert run(fake, settings, "playoffs") == 0

    out = capsys.readouterr().out
    # Week 15 as set, your 55.6 is the lowest, and this week's chance is the one `matchups`
    # gives. In weeks 16 and 17 the start/sit engine fills your empty flex, which puts you at
    # 66.7, above the rival and the third team, and below the fourth team's 75.7, so the
    # fourth team is all but sure to be the last.
    assert section(out) == [
        "Synthetic League (2026): Synthetic Squad",
        "  Chance to be the last team left: <1%.",
        (
            "  Chance to survive week 15's cut: 7%. 4 teams are left and one is cut each week, so "
            "the last two play in week 17."
        ),
        (
            "  Each team left, with its points so far and its chance to survive week 15's cut and "
            "to be the last team left:"
        ),
        "    Team                                        Points  Week 15  Last left",
        "    Fourth Manager                             1450.62     >99%       >99%",
        "    Rival Manager                              1450.62      98%        <1%",
        "    Third Manager                              1450.62      95%        <1%",
        "    Synthetic Squad (you)                      1450.62       7%        <1%",
    ]
    assert f"\n{LAST_TEAM_HOW}\n" in out
    # The notes on the chance at the title are left out, since no league here gives one.
    assert "The chance to win the title follows each team" not in out


@pytest.mark.parametrize(
    ("status", "survives", "last"), [("Out", "43%", "43%"), ("IR", "43%", "<1%")]
)
def test_a_player_listed_out_plays_again_after_the_next_cut(
    status: str,
    survives: str,
    last: str,
    settings: Settings,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The fourth team without its first quarterback may be cut this week. With him back it is
    all but sure to be the last, as it is with nobody hurt, and without him it has no chance."""
    fake = cutting_league(standard_sleeper())
    fake.routes["/players/nfl"]["541"]["injury_status"] = status

    assert run(fake, settings, "playoffs") == 0

    (row,) = [line for line in section(capsys.readouterr().out) if "Fourth Manager" in line]
    assert row.split() == ["Fourth", "Manager", "1450.62", survives, last]


def test_the_next_cut_s_chance_is_the_matchups_chance_with_the_lineup_as_set(
    tmp_path: Path,
) -> None:
    sleeper = cutting_league(standard_sleeper())
    engine = make_engine(ReviewRecorder(sleeper, last_team_dataset()), make_settings(tmp_path))

    matchup = engine.matchup(LEAGUE_ID).report.teams[0].survival
    last = engine.playoffs(LEAGUE_ID).teams[0].last_team

    assert matchup is not None
    assert last is not None
    assert last.survival is not None
    assert last.survival.first[last.mine] == matchup.chance
    assert last.survival.weeks == (15, 16, 17)


def test_once_sleeper_has_made_the_week_s_cut_the_chances_are_from_the_next_week(
    settings: Settings, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Week 15's cut has left three teams, and Sleeper's week has not moved on. The rival's
    58.0 against the third team's 57.5, each with a spread of 0.9, leaves the third team cut
    two times in three."""
    monkeypatch.setattr(cli, "current_time", lambda: SUNDAY_NIGHT + timedelta(days=2))
    fake = cutting_league(standard_sleeper(), last_chopped_leg=15, left=3)

    assert run(fake, settings, "playoffs") == 0

    assert section(capsys.readouterr().out) == [
        "Synthetic League (2026): Synthetic Squad",
        "  Chance to be the last team left: >99%.",
        (
            "  Chance to survive week 16's cut: >99%. 3 teams are left and one is cut each week, "
            "so the last two play in week 17."
        ),
        (
            "  Each team left, with its points so far and its chance to survive week 16's cut and "
            "to be the last team left:"
        ),
        "    Team                                        Points  Week 16  Last left",
        "    Synthetic Squad (you)                      1450.62     >99%       >99%",
        "    Rival Manager                              1450.62      67%        <1%",
        "    Third Manager                              1450.62      33%        <1%",
        (
            "  Sleeper has made week 15's cut, so the chances are from week 16. Until Sleeper's "
            "week moves on to it, each team counts in it with the lineup the start/sit engine "
            "would set, as in the weeks after it."
        ),
    ]


@pytest.mark.parametrize(
    ("now", "matchups"),
    [
        (SUNDAY_NIGHT + timedelta(days=2), matchup_report.cut_to_come(16, 15)),
        # Week 15's games are still to play.
        (FRIDAY, matchup_report.later_cut(16, 15)),
    ],
    ids=["week 15 over", "week 15 on"],
)
def test_once_sleeper_s_week_moves_on_before_its_cut_the_teams_left_are_not_known(
    settings: Settings,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    now: datetime,
    matchups: str,
) -> None:
    """Sleeper's week is 16, but Sleeper has yet to make week 15's cut, so one of the four
    teams with players will not play week 16, and the last two play in week 17, not after it.
    `matchups` gives no chance either."""
    monkeypatch.setattr(cli, "current_time", lambda: now)
    fake = cutting_league(standard_sleeper())
    set_week(fake, 16)
    fake.routes[f"/league/{LEAGUE_ID}/matchups/16"] = []

    assert run(fake, settings, "playoffs") == 0

    assert section(capsys.readouterr().out)[1:] == [f"  {cut_to_make(16, 15)}"]
    assert run(fake, settings, "matchups") == 0
    assert matchups in capsys.readouterr().out


def test_a_week_still_to_play_before_the_count_s_next_cut_is_where_the_chances_start(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    """Twelve teams cut in weeks 5 to 14 means two weeks with two cuts, so the count puts the
    next cut in week 17. Week 15 is still to play, and the four teams left play it, so the
    chances are from week 15, as `matchups` gives its chance, and the last two play in week
    17."""
    fake = cutting_league(standard_sleeper(), start_week=5)

    assert run(fake, settings, "playoffs") == 0

    lines = section(capsys.readouterr().out)
    assert lines[2] == (
        "  Chance to survive week 15's cut: 7%. 4 teams are left and one is cut each week, so "
        "the last two play in week 17."
    )
    assert not any("Sleeper has made" in line for line in lines)


def test_with_no_team_cut_yet_after_the_league_s_first_week_the_weeks_run_from_now(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    """Four teams from week 13, none cut yet, as in a league whose first cut comes after its
    first week. Weeks 13 and 14 are over, so the four teams left play week 15, the last two
    play in week 17, and `values` counts the same weeks."""
    fake = cutting_league(standard_sleeper(), teams=4, start_week=13, last_chopped_leg=None)

    assert run(fake, settings, "playoffs") == 0

    lines = section(capsys.readouterr().out)
    assert lines[1].startswith("  Chance to be the last team left: ")
    assert lines[2] == (
        "  Chance to survive week 15's cut: 7%. 4 teams are left and one is cut each week, so "
        "the last two play in week 17."
    )
    assert run(fake, settings, "values") == 0
    assert section(capsys.readouterr().out)[1] == (
        "  Values for weeks 15 to 17, with the 4 teams left."
    )


def test_with_no_team_cut_yet_the_season_goes_on_past_the_count_s_first_cut(
    settings: Settings, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The same league in week 16, with week 15 over and still nobody cut: the four teams
    play on, past week 17 at one cut a week, so the season ends with week 17, not after week
    15."""
    monkeypatch.setattr(cli, "current_time", lambda: SUNDAY_NIGHT + timedelta(days=2))
    fake = cutting_league(standard_sleeper(), teams=4, start_week=13, last_chopped_leg=None)
    set_week(fake, 16)
    fake.routes[f"/league/{LEAGUE_ID}/matchups/16"] = []

    for command in ("start-sit", "alerts", "matchups"):
        assert run(fake, settings, command) == 0
        assert "This league's season is over" not in capsys.readouterr().out, command
    assert run(fake, settings, "values") == 0
    assert section(capsys.readouterr().out)[1] == (
        "  Values for weeks 16 to 17, with the 4 teams left."
    )
    assert run(fake, settings, "playoffs") == 0
    assert section(capsys.readouterr().out)[1] == (
        "  Chance to survive week 16's cut: >99%. 4 teams are left and one is cut each week."
    )


def test_a_later_week_looked_at_before_the_league_s_first_cut_keeps_the_count_s_weeks(
    settings: Settings, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """In week 13, the league's first, before its games, `values --week 15` looks ahead: the
    first cut is still to come in week 13, so the last two play in week 15."""
    monkeypatch.setattr(cli, "current_time", lambda: datetime(2026, 12, 4, 12, tzinfo=UTC))
    fake = cutting_league(standard_sleeper(), teams=4, start_week=13, last_chopped_leg=None)
    set_week(fake, 13)

    assert run(fake, settings, "values", "--week", "15") == 0

    assert section(capsys.readouterr().out)[1] == "  Values for week 15, with the 4 teams left."


def test_before_the_league_s_first_week_the_chances_are_from_it(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = cutting_league(standard_sleeper(), teams=3, start_week=16, last_chopped_leg=None, left=3)

    assert run(fake, settings, "playoffs") == 0

    lines = section(capsys.readouterr().out)
    assert lines[2] == (
        "  Chance to survive week 16's cut: >99%. 3 teams are left and one is cut each week, so "
        "the last two play in week 17."
    )
    assert lines[-1] == (
        "  This league's first week is week 16, and no team is cut before it, so the chances are "
        "from that week. Until Sleeper's week moves on to it, each team counts in it with the "
        "lineup the start/sit engine would set, as in the weeks after it."
    )


def best_ball(fake: FakeSleeper) -> FakeSleeper:
    """Make the made-up league best ball."""
    fake.routes[LEAGUES][0]["settings"]["best_ball"] = 1
    return fake


def test_a_best_ball_league_s_next_cut_counts_each_team_s_best_lineup(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = best_ball(cutting_league(standard_sleeper()))

    assert run(fake, settings, "playoffs") == 0

    out = capsys.readouterr().out
    # Your best lineup of week 15 fills the flex the lineup as set leaves empty, so the third
    # team's and the rival's are the likeliest to be cut, as `matchups` has it. In weeks 16
    # and 17 the start/sit engine fills it too, and the fourth team's 75.7 stays above yours.
    assert section(out) == [
        "Synthetic League (2026): Synthetic Squad",
        "  Chance to be the last team left: <1%.",
        (
            "  Chance to survive week 15's cut: >99%. 4 teams are left and one is cut each week, "
            "so the last two play in week 17."
        ),
        (
            "  Each team left, with its points so far and its chance to survive week 15's cut and "
            "to be the last team left:"
        ),
        "    Team                                        Points  Week 15  Last left",
        "    Fourth Manager                             1450.62     >99%       >99%",
        "    Synthetic Squad (you)                      1450.62     >99%        <1%",
        "    Rival Manager                              1450.62      67%        <1%",
        "    Third Manager                              1450.62      33%        <1%",
        f"  {best_ball_first(15)}",
        f"  {BEST_BALL_LATER}",
    ]
    assert best_ball_first(15) == (
        "Sleeper starts each team's highest-scoring lineup in a best-ball league, so the chance "
        "to survive week 15's cut is not worked out exactly: each team's players are drawn 5,000 "
        "times from a fixed seed, as for the matchup, and each team scores its best lineup of "
        "the draws."
    )
    assert BEST_BALL_LATER == (
        "Later weeks count each team with the lineup the start/sit engine would set, not its "
        "best lineup of the week, which undercounts every team, and most of all a team with a "
        "deep bench."
    )
    assert BEST_BALL not in out


def test_a_best_ball_league_s_next_cut_chances_are_the_matchups_chances(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sleeper = best_ball(cutting_league(standard_sleeper()))
    engine = make_engine(ReviewRecorder(sleeper, last_team_dataset()), make_settings(tmp_path))
    played: list[Sequence[RaceWeek]] = []

    def odds(weeks: Sequence[RaceWeek], first: Mapping[int, float]) -> Survival:
        played.append(weeks)
        return survival_odds(weeks, first)

    monkeypatch.setattr(weekly, "survival_odds", odds)

    matchup = engine.matchup(LEAGUE_ID).report.teams[0].survival
    last = engine.playoffs(LEAGUE_ID).teams[0].last_team

    assert matchup is not None
    assert matchup.best_ball is not None
    assert last is not None
    assert last.survival is not None
    drawn = matchup.best_ball
    assert last.survival.first == {team: drawn.survival(team) for team in drawn.lowest}
    assert last.survival.first[last.mine] == matchup.chance
    assert last.survival.weeks == (15, 16, 17)
    # The week after the next cut is played by the teams that survive it, at those chances.
    assert {team: alive[16] for team, alive in last.survival.alive.items()} == (last.survival.first)
    # The runs draw each team's score that week around its best lineup's, with its spread.
    assert [weeks[0].scores for weeks in played] == [drawn.scores]


def after_a_cut() -> FakeSleeper:
    """Week 15's cut has left three teams, and Sleeper's week has not moved on."""
    return cutting_league(standard_sleeper(), last_chopped_leg=15, left=3)


def before_the_first_week() -> FakeSleeper:
    """Three teams from week 16, none cut yet."""
    return cutting_league(standard_sleeper(), teams=3, start_week=16, last_chopped_leg=None, left=3)


@pytest.mark.parametrize(
    ("league", "first"),
    [
        (after_a_cut, "  Sleeper has made week 15's cut, so the chances are from week 16."),
        (
            before_the_first_week,
            (
                "  This league's first week is week 16, and no team is cut before it, so the "
                "chances are from that week."
            ),
        ),
    ],
)
def test_a_best_ball_league_counts_the_next_cut_s_week_by_each_team_s_best_lineup(
    settings: Settings,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    league: Callable[[], FakeSleeper],
    first: str,
) -> None:
    """Week 16 comes after Sleeper's week, and still counts each team's best lineup of it."""
    monkeypatch.setattr(cli, "current_time", lambda: SUNDAY_NIGHT + timedelta(days=2))
    fake = best_ball(league())

    assert run(fake, settings, "playoffs") == 0

    lines = section(capsys.readouterr().out)
    assert lines[2].startswith("  Chance to survive week 16's cut: >99%.")
    assert lines[-3:] == [first, f"  {best_ball_first(16)}", f"  {BEST_BALL_LATER}"]


def test_with_two_best_ball_teams_left_no_later_week_is_counted(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = best_ball(cutting_league(standard_sleeper(), teams=14, left=2))

    assert run(fake, settings, "playoffs") == 0

    lines = section(capsys.readouterr().out)
    assert lines[1] == "  Chance to be the last team left: >99%."
    assert lines[-1] == f"  {best_ball_first(15)}"
    assert f"  {BEST_BALL_LATER}" not in lines


@pytest.mark.parametrize("best", [False, True], ids=["as set", "best ball"])
def test_once_the_next_cut_s_games_are_over_the_scores_settle_who_is_cut(
    settings: Settings,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    best: bool,
) -> None:
    """Week 15's games are over and Sleeper has yet to make its cut, so the chances are from
    week 15, at Sleeper's points. Your players scored the least, so your team is sure to be
    cut, best ball or not, and the page says 0% and 100%, not <1% and >99%."""
    monkeypatch.setattr(cli, "current_time", lambda: SUNDAY_NIGHT + timedelta(days=2))
    fake = cutting_league(standard_sleeper())
    if best:
        best_ball(fake)
    for side in fake.routes[f"/league/{LEAGUE_ID}/matchups/15"]:
        players = side["players"]
        side["players_points"] = {
            player_id: 3.0 * side["roster_id"] + index for index, player_id in enumerate(players)
        }

    assert run(fake, settings, "playoffs") == 0

    lines = section(capsys.readouterr().out)
    assert lines[1] == "  Chance to be the last team left: 0%."
    assert lines[2].startswith("  Chance to survive week 15's cut: 0%.")
    # Each row ends with its chances to survive week 15's cut and to be the last team left.
    assert [line.split()[-2] for line in lines[5:9]] == ["100%", "100%", "100%", "0%"]
    assert lines[8].startswith("    Synthetic Squad (you)")


def test_a_best_ball_league_over_says_when_its_last_two_teams_played(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    """Sleeper lists the league as complete once week 17's cut is made, so it has no chances to
    give, as any such league."""
    fake = best_ball(cutting_league(standard_sleeper(), last_chopped_leg=17, left=1))
    fake.routes[LEAGUES][0]["status"] = "complete"

    assert run(fake, settings, "playoffs") == 0

    assert section(capsys.readouterr().out)[1:] == [f"  {guillotine_no_playoffs(17, over=True)}"]


def test_the_digest_gives_the_chance_to_be_the_last_team_left(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = cutting_league(standard_sleeper())

    assert run(fake, settings, "digest") == 0

    assert capsys.readouterr().out.splitlines()[1] == (
        "Synthetic League: 1 change to make (+9.9 points). Chance to survive this week's cut: "
        "7% with your lineup as set, >99% with the start/sit changes. Chance to be the last team "
        "left: <1%. 1 lineup alert."
    )


# Made-up starters for the league of eighteen teams: each position with a stat line, played
# by every team at its own scale.
SHAPES = [
    ("QB", {"pass_yd": 250.0, "pass_td": 1.8}),
    ("RB", {"rec": 3.0, "rec_yd": 20.0}),
    ("WR", {"rec": 5.0, "rec_yd": 65.0, "rec_td": 0.4}),
    ("WR", {"rec": 4.0, "rec_yd": 50.0, "rec_td": 0.3}),
    ("QB", {"pass_yd": 220.0, "pass_td": 1.4}),
    ("TE", {"rec": 3.0, "rec_yd": 30.0, "rec_td": 0.2}),
]
PAIRS = [("KC", "DAL"), ("MIA", "BUF"), ("DET", "GB")]


def eighteen_teams() -> tuple[FakeSleeper, Dataset]:
    """A made-up league of eighteen teams that cuts the lowest score each week from week 1, in
    week 1, with last season's games behind every player and every lineup set."""
    fake = standard_sleeper()
    set_week(fake, 1)
    league = guillotine_json(18, 1)
    fake.routes[LEAGUES][0] = league
    fake.routes[f"/league/{LEAGUE_ID}"] = league
    teams = [team for pair in PAIRS for team in pair]
    against = {home: away for home, away in PAIRS} | {away: home for home, away in PAIRS}
    players, rosters, sides, logs, positions = {}, [], [], {}, {}
    users = fake.routes[f"/league/{LEAGUE_ID}/users"][:1]
    for roster_id in range(1, 19):
        owner = USER_ID if roster_id == 1 else f"9{roster_id:017}"
        ids = []
        for index, (position, stats) in enumerate(SHAPES):
            player_id = f"7{roster_id:02}{index}"
            team = teams[(roster_id + index) % len(teams)]
            scale = 0.8 + 0.04 * ((roster_id * 7 + index * 3) % 10)
            players[player_id] = {
                "player_id": player_id,
                "first_name": "Made",
                "last_name": player_id,
                "full_name": f"Made {player_id}",
                "position": position,
                "fantasy_positions": [position],
                "team": team,
                "injury_status": None,
            }
            line = {stat: value * scale for stat, value in stats.items()}
            logs[player_id] = [
                log(week, team, against[team], season=2025, **line) for week in range(1, 18)
            ]
            positions[player_id] = position
            ids.append(player_id)
        # The league's five starting slots: QB, RB, WR, FLEX and SUPER_FLEX.
        starters = ids[:5]
        rosters.append(
            roster_json(roster_id=roster_id, owner_id=owner, starters=starters, players=ids)
            | {"reserve": None}
        )
        if roster_id > 1:
            users.append({"user_id": owner, "display_name": f"Team {roster_id}", "metadata": None})
        sides.append(
            {
                "roster_id": roster_id,
                "matchup_id": None,
                "points": 0.0,
                "starters": starters,
                "players": ids,
                "players_points": {},
            }
        )
    fake.routes["/players/nfl"] = players
    fake.routes[f"/league/{LEAGUE_ID}/rosters"] = rosters
    fake.routes[f"/league/{LEAGUE_ID}/users"] = users
    fake.routes[f"/league/{LEAGUE_ID}/matchups/1"] = sides

    def kickoff(season: int, week: int) -> datetime:
        return datetime(season, 9, 13, 18, tzinfo=UTC) + timedelta(weeks=week - 1)

    games = [
        game(week, home, away, season=season, kickoff=kickoff(season, week), played=season < 2026)
        for season in (2025, 2026)
        for week in range(1, 18)
        for home, away in PAIRS
    ]
    return fake, Dataset(logs, positions, Schedule(games))


def test_a_league_of_eighteen_teams_in_week_1_is_played_out_to_week_17(
    settings: Settings, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The most weeks and teams a league that ends by week 17 can have."""
    monkeypatch.setattr(cli, "current_time", lambda: datetime(2026, 9, 11, 16, tzinfo=UTC))
    fake, dataset = eighteen_teams()

    assert run(fake, settings, "playoffs", dataset=dataset) == 0

    lines = section(capsys.readouterr().out)
    assert lines[1].startswith("  Chance to be the last team left: ")
    assert lines[2].endswith(
        "18 teams are left and one is cut each week, so the last two play in week 17."
    )
    assert len(lines) == 4 + 1 + 18
