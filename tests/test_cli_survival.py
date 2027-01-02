"""`matchups`, `exposure` and the digest in a league that cuts the lowest score each week,
where the chance to survive the week's cut takes the place of the chance to win. Against the
fake Sleeper and synthetic data: nothing here is real league data.

The made-up league is Sleeper's type 3, with sixteen teams from week 3. One team was cut in
each of weeks 3 to 14, so four teams are left for week 15, the week Sleeper says it is: your
team, the rival of `test_cli_matchups` and two teams of made-up players.
"""

from collections.abc import Callable
from dataclasses import replace
from datetime import timedelta
from pathlib import Path

import pytest

from sportstools import cli
from sportstools.cli import main
from sportstools.config import Settings
from sportstools.exposure.report import COMMAND_LINE, survival_note
from sportstools.lineup.matchup_report import (
    BEST_BALL_HOW,
    BEST_BALL_MINE_TITLE,
    BEST_BALL_SET,
    BEST_BALL_SURVIVAL_HOW,
    BEST_BALL_SURVIVAL_LEAD,
    LOCKED,
    SURVIVAL_HOW,
    SURVIVE_BEST_ALREADY,
    cut_done,
    cut_to_come,
    later_cut,
    not_started,
)
from sportstools.projections.models import Dataset, Schedule
from sportstools.projections.sources import BASELINE
from tests.api.builders import ReviewRecorder, make_client, make_engine, make_settings
from tests.fakes import (
    LEAGUE_ID,
    SEASON,
    USER_ID,
    FakeSleeper,
    cut_roster_json,
    guillotine_json,
    log,
    roster_json,
    standard_sleeper,
)
from tests.offseason import let_go
from tests.test_cli_matchups import (
    FRIDAY,
    RIVAL_STARTERS,
    SUNDAY_NIGHT,
    THURSDAY_NIGHT,
    rival_dataset,
    thursday_game,
    with_rival,
)

LEAGUES = f"/user/{USER_ID}/leagues/nfl/{SEASON}"
ROSTERS = f"/league/{LEAGUE_ID}/rosters"
WEEK_15 = f"/league/{LEAGUE_ID}/matchups/15"
HEADER = "    Slot        Player                                      Opp   Points   +/-"

# The two teams of made-up players, by roster id: the manager's name, and each starter by id
# with his name, position, NFL team, opponent and the stat line of each of his past games.
OTHER_TEAMS: dict[int, tuple[str, dict[str, tuple[str, str, str, str, dict[str, float]]]]] = {
    3: (
        "Third Manager",
        {
            "531": ("Third Passer", "QB", "DAL", "KC", {"pass_yd": 240.0, "pass_td": 1.7}),
            "532": ("Third Back", "RB", "KC", "DAL", {"rec": 3.0, "rec_yd": 25.0}),
            "533": (
                "Third Wideout",
                "WR",
                "MIA",
                "BUF",
                {"rec": 5.0, "rec_yd": 60.0, "rec_td": 0.4},
            ),
            "534": ("Third Tight", "TE", "DET", "GB", {"rec": 3.0, "rec_yd": 30.0, "rec_td": 0.2}),
            "535": ("Third Signal", "QB", "BUF", "MIA", {"pass_yd": 210.0, "pass_td": 1.5}),
        },
    ),
    4: (
        "Fourth Manager",
        {
            "541": ("Fourth Passer", "QB", "KC", "DAL", {"pass_yd": 300.0, "pass_td": 2.2}),
            "542": ("Fourth Back", "RB", "DAL", "KC", {"rec": 4.0, "rec_yd": 35.0}),
            "543": (
                "Fourth Wideout",
                "WR",
                "BUF",
                "MIA",
                {"rec": 7.0, "rec_yd": 90.0, "rec_td": 0.6},
            ),
            "544": ("Fourth Tight", "TE", "GB", "DET", {"rec": 5.0, "rec_yd": 50.0, "rec_td": 0.4}),
            "545": ("Fourth Signal", "QB", "MIA", "BUF", {"pass_yd": 250.0, "pass_td": 1.8}),
        },
    ),
}


def owner(team: int) -> str:
    return f"90000000000000000{team}"


def cutting_league(  # noqa: PLR0913 - the league's shape, each part named
    fake: FakeSleeper,
    *,
    teams: int = 16,
    start_week: int = 3,
    last_chopped_leg: int | None = 14,
    left: int = 4,
    paired: bool = True,
) -> FakeSleeper:
    """Make the made-up league one that cuts the lowest score each week, with `teams` teams
    from `start_week`, of which `left` are left: yours, the rival's and, from four, the two
    teams of `OTHER_TEAMS`. Every other team has been cut. Each team left has its lineup set
    for week 15, and Sleeper pairs yours with the rival's in it unless `paired` is False."""
    with_rival(fake)
    league = guillotine_json(teams, start_week, last_chopped_leg)
    fake.routes[LEAGUES][0] = league
    fake.routes[f"/league/{LEAGUE_ID}"] = league
    mine, rival = fake.routes[ROSTERS][:2]
    rival |= {"starters": RIVAL_STARTERS, "players": RIVAL_STARTERS}
    rosters, sides = [mine, rival], fake.routes[WEEK_15][:2]
    users = fake.routes[f"/league/{LEAGUE_ID}/users"]
    for team, (manager, starters) in list(OTHER_TEAMS.items())[: left - 2]:
        ids = list(starters)
        rosters.append(roster_json(roster_id=team, owner_id=owner(team), starters=ids, players=ids))
        rosters[-1]["reserve"] = None
        sides.append(
            {
                "roster_id": team,
                "matchup_id": 2,
                "points": 0.0,
                "starters": ids,
                "players": ids,
                "players_points": {},
            }
        )
        users.append({"user_id": owner(team), "display_name": manager, "metadata": None})
        for player_id, (name, position, nfl_team, _, _) in starters.items():
            first, last = name.split()
            fake.routes["/players/nfl"][player_id] = {
                "player_id": player_id,
                "first_name": first,
                "last_name": last,
                "full_name": name,
                "position": position,
                "fantasy_positions": [position],
                "team": nfl_team,
                "injury_status": None,
            }
    rosters += [cut_roster_json(team) for team in range(len(rosters) + 1, teams + 1)]
    fake.routes[ROSTERS] = rosters
    for found in sides:
        if not paired:
            found["matchup_id"] = None
    fake.routes[WEEK_15] = sides
    return fake


def survival_dataset(base: Dataset | None = None) -> Dataset:
    """The rival's made-up past, or `base`, with the past of every made-up player of
    `OTHER_TEAMS`, and week 15's games played again in week 16."""
    found = base or rival_dataset()
    logs = dict(found.logs)
    positions = dict(found.positions)
    for _, starters in OTHER_TEAMS.values():
        for player_id, (_, position, team, opponent, stats) in starters.items():
            logs[player_id] = [log(week, team, opponent, **stats) for week in range(1, 15)]
            positions[player_id] = position
    later = [
        replace(game, week=16, kickoff=game.kickoff + timedelta(weeks=1), played=False)
        for game in found.schedule.games
        if game.week == 15 and game.kickoff is not None
    ]
    return Dataset(logs, positions, Schedule([*found.schedule.games, *later]))


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    # The figures these tests check were worked out with the baseline's projections.
    return Settings(
        sleeper_username="test_manager", cache_dir=tmp_path / "cache", projection_source=BASELINE
    )


@pytest.fixture(autouse=True)
def friday(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cli, "current_time", lambda: FRIDAY)


def run(fake: FakeSleeper, settings: Settings, *argv: str) -> int:
    return main(
        [*argv, "--league", LEAGUE_ID],
        settings=settings,
        client=fake.client(),
        dataset=survival_dataset(),
    )


def section(out: str) -> list[str]:
    """The league's part of the report, from its title to the blank line after it."""
    lines = out.splitlines()
    start = lines.index("Synthetic League (2026), week 15: Synthetic Squad")
    return lines[start : lines.index("", start)]


def test_matchups_give_the_chance_to_survive_the_week_s_cut(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = cutting_league(standard_sleeper())

    assert run(fake, settings, "matchups") == 0

    # As set, 55.6 ± 0.8 is below the three other teams', the nearest of them 57.5 ± 0.9,
    # so your team is likeliest to be cut: it survives only when another team scores less.
    # With the empty flex filled it is 65.6 ± 0.9, far above every team but the fourth's.
    assert section(capsys.readouterr().out) == [
        "Synthetic League (2026), week 15: Synthetic Squad",
        (
            "  Chance to survive this week's cut: 7% with your lineup as set, >99% with the "
            "start/sit changes."
        ),
        "  Projected score: 55.6 ± 0.8 as set and 65.6 ± 0.9 with the changes.",
        "  4 teams are left, and the lowest score this week is cut.",
        "  The start/sit changes",
        "    Start Tad Ender (TE, DET) at FLEX, which is empty now (+9.9)",
        "  A riskier or steadier choice",
        f"    {SURVIVE_BEST_ALREADY}",
        (
            "  Each team left, with its projected score as set and its chance to have the lowest "
            "score this week:"
        ),
        "    Team                                          Points   +/-  Lowest",
        "    Synthetic Squad (you)                           55.6   0.8     93%",
        "    Third Manager                                   57.5   0.9      5%",
        "    Rival Manager                                   58.0   0.9      2%",
        "    Fourth Manager                                  75.7   0.9     <1%",
        "  Your starters as set",
        HEADER,
        "    QB          Quinn Backer (QB, KC)                       DAL     18.2   0.3",
        "    RB          Rush Carrier (RB, DAL)                      @KC      4.9   0.5",
        "    WR          Wade Receiver (WR, MIA)                     BUF     17.5   0.5",
        "    FLEX        (nobody)                                             0.0",
        "    SUPER_FLEX  Sam Signal (QB, BUF)                        @MIA    15.0   0.3",
        (
            "  - Sleeper lists Rival Manager as your opponent this week. This league cuts the "
            "lowest score of all the teams left, so that game is left out."
        ),
        f"  - {SURVIVAL_HOW}",
    ]
    assert SURVIVE_BEST_ALREADY == (
        "No bench player raises the chance to survive the cut by 0.5 percentage points or "
        "more, so the lineup with the most expected points also gives the best chance."
    )


def test_a_player_of_yours_on_no_list_sleeper_counts_in_players_is_projected_too(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    """Sleeper's documentation does not say that a roster's `players` holds its reserve list,
    so a player on the reserve list alone is projected with the rest of your team."""
    fake = cutting_league(standard_sleeper())
    fake.routes["/players/nfl"]["551"] = {
        "player_id": "551",
        "first_name": "Resting",
        "last_name": "Runner",
        "full_name": "Resting Runner",
        "position": "RB",
        "fantasy_positions": ["RB"],
        "team": "KC",
        "injury_status": "IR",
    }
    fake.routes[ROSTERS][0]["reserve"] = ["551"]

    assert run(fake, settings, "matchups") == 0

    lines = section(capsys.readouterr().out)
    assert lines[1].startswith("  Chance to survive this week's cut: 7% with your lineup as set")


def test_without_a_game_against_one_team_no_opponent_is_named(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = cutting_league(standard_sleeper(), paired=False)

    assert run(fake, settings, "matchups") == 0

    lines = section(capsys.readouterr().out)
    assert lines[1].startswith("  Chance to survive this week's cut: 7% with your lineup as set")
    assert lines[-1] == f"  - {SURVIVAL_HOW}"
    assert not any("as your opponent" in line for line in lines)


def test_another_team_s_slot_that_will_not_score_is_pointed_out(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    """The third team starts nobody in one slot, and the fourth a made-up kicker with no games
    behind him, so no projection."""
    fake = cutting_league(standard_sleeper(), paired=False)
    fake.routes["/players/nfl"]["546"] = {
        "player_id": "546",
        "first_name": "Fourth",
        "last_name": "Kicker",
        "full_name": "Fourth Kicker",
        "position": "K",
        "team": "GB",
    }
    third, fourth = fake.routes[WEEK_15][2:4]
    third["starters"] = ["531", "532", "533", "0", "535"]
    fourth["starters"] = ["541", "542", "543", "546", "545"]

    assert run(fake, settings, "matchups") == 0

    assert section(capsys.readouterr().out)[-3:] == [
        (
            "  - 1 other team starts a slot that will not score as it stands, so they may still "
            "change their lineup."
        ),
        "  - No projection, so each counts as 0: starters of 1 other team.",
        f"  - {SURVIVAL_HOW}",
    ]


def test_a_game_on_now_counts_the_points_so_far_for_your_team_and_the_others(
    settings: Settings, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """An hour into Thursday night's game, KC at DAL, in which every team left starts two
    players: 5/7 of each projection is still to come."""
    monkeypatch.setattr(cli, "current_time", lambda: THURSDAY_NIGHT.replace(hour=2))
    fake = cutting_league(standard_sleeper())
    sides = fake.routes[WEEK_15]
    sides[0]["players_points"] = {"101": 11.0, "102": 6.5}
    sides[2]["players_points"] = {"531": 7.0, "532": 3.0}

    code = main(
        ["matchups", "--league", LEAGUE_ID],
        settings=settings,
        client=fake.client(),
        dataset=survival_dataset(rival_dataset(thursday_game())),
    )

    assert code == 0
    lines = section(capsys.readouterr().out)
    # 11.0 and 5/7 of a projection of about 18.1 is about 24.0; 6.5 and 5/7 of 4.8 is 10.0.
    # The rival has no points so far, so his two players count for their share to come alone.
    assert lines[2] == "  Projected score: 66.5 ± 0.7 as set and 76.5 ± 0.8 with the changes."
    assert lines[10:14] == [
        "    Rival Manager                                   52.2   0.8    >99%",
        "    Third Manager                                   61.3   0.8     <1%",
        "    Synthetic Squad (you)                           66.5   0.7     <1%",
        "    Fourth Manager                                  67.9   0.8     <1%",
    ]
    assert lines[16:18] == [
        (
            "    QB          Quinn Backer (QB, KC)                       DAL     24.0   0.3  11.0 "
            "so far, game on"
        ),
        (
            "    RB          Rush Carrier (RB, DAL)                      @KC     10.0   0.4  6.5 "
            "so far, game on"
        ),
    ]
    assert lines[-2] == (
        "  - Games on now, counted at the points so far and the share of each projection for "
        "the time left, which is rough: Quinn Backer (QB, KC), Rush Carrier (RB, DAL) and "
        "starters of 3 other teams. Run this again once they end."
    )


@pytest.mark.parametrize("best", [False, True])
def test_a_player_let_go_after_his_game_counts_at_his_points_for_every_team(
    settings: Settings, capsys: pytest.CaptureFixture[str], *, best: bool
) -> None:
    """Thursday's game is over by Friday, and two players in it have no NFL team since."""
    fake = cutting_league(standard_sleeper())
    if best:
        best_ball(fake)
    sides = fake.routes[WEEK_15]
    for side, player_id, points in ((sides[0], "102", 21.0), (sides[2], "532", 33.0)):
        let_go(fake, player_id)
        side["players_points"] = {player_id: points}

    code = main(
        ["matchups", "--league", LEAGUE_ID],
        settings=settings,
        client=fake.client(),
        dataset=survival_dataset(rival_dataset(thursday_game())),
    )

    assert code == 0
    lines = section(capsys.readouterr().out)
    row = next(line for line in lines if line.startswith("    RB  ") and "Rush Carrier" in line)
    assert row.split()[-2:] == ["21.0", "scored"]
    # His slot is locked, so he is not taken out of it.
    assert not any("Take Rush Carrier" in line for line in lines)
    # Of these 33.0 are the back's. His quarterback, in the same game, has none.
    third = next(line for line in lines if line.startswith("    Third Manager "))
    assert third.split()[2] == "68.7"


def test_matchups_leave_a_week_to_sleeper_once_every_game_of_it_has_kicked_off(
    settings: Settings, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cli, "current_time", lambda: SUNDAY_NIGHT)
    fake = cutting_league(standard_sleeper())

    assert run(fake, settings, "matchups") == 0

    assert section(capsys.readouterr().out)[1:] == [f"  {LOCKED}"]


def test_the_teams_left_after_the_next_cut_are_not_known_yet(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    """Week 15's games are still to play, so which teams are left for week 16 is not known."""
    fake = cutting_league(standard_sleeper())
    fake.routes[f"/league/{LEAGUE_ID}/matchups/16"] = []

    assert run(fake, settings, "matchups", "--week", "16") == 0

    out = capsys.readouterr().out
    assert f"Synthetic League (2026), week 16: Synthetic Squad\n  {later_cut(16, 15)}\n" in out
    assert later_cut(16, 15) == (
        "This league cuts a team each week, so the teams left in week 16 are not known yet. "
        "The chance to survive is given for week 15."
    )


def test_matchups_after_sleeper_has_made_the_week_s_cut_say_so(
    settings: Settings, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Week 15's cut has left three teams, and Sleeper's week has not moved on. Every game of
    the week has kicked off, but the reason comes first."""
    monkeypatch.setattr(cli, "current_time", lambda: SUNDAY_NIGHT + timedelta(days=2))
    fake = cutting_league(standard_sleeper(), last_chopped_leg=15, left=3)

    assert run(fake, settings, "matchups") == 0

    assert section(capsys.readouterr().out)[1:] == [f"  {cut_done(15, 16)}"]


def test_the_teams_left_after_a_cut_sleeper_has_yet_to_make_are_not_known_yet(
    settings: Settings, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Week 15's games are over and Sleeper has yet to cut its lowest score, so one of the four
    teams with players now will not play week 16."""
    monkeypatch.setattr(cli, "current_time", lambda: SUNDAY_NIGHT + timedelta(days=2))
    fake = cutting_league(standard_sleeper())
    fake.routes[f"/league/{LEAGUE_ID}/matchups/16"] = fake.routes[WEEK_15]

    assert run(fake, settings, "matchups", "--week", "16") == 0

    out = capsys.readouterr().out
    assert f"Synthetic League (2026), week 16: Synthetic Squad\n  {cut_to_come(16, 15)}\n" in out
    assert cut_to_come(16, 15) == (
        "Week 15's games are over, and Sleeper has yet to make its cut, so the teams left in "
        "week 16 are not known yet."
    )


def test_a_week_after_the_next_cut_with_the_week_before_over_counts_the_teams_left(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    """Four teams from week 13, none cut yet, as in a league whose first cut comes after its
    first week: week 14 is over, so the four teams left play week 15."""
    fake = cutting_league(standard_sleeper(), teams=4, start_week=13, last_chopped_leg=None)

    assert run(fake, settings, "matchups") == 0

    lines = section(capsys.readouterr().out)
    assert lines[1].startswith("  Chance to survive this week's cut: 7% with your lineup as set")
    assert lines[3] == "  4 teams are left, and the lowest score this week is cut."


def test_a_week_still_to_play_before_the_count_s_next_cut_counts_the_teams_left(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    """Twelve teams cut in weeks 5 to 14 means two weeks with two cuts, so the count puts the
    next cut in week 17, the league's first week plus the teams cut. Week 15 is still to play,
    and the four teams left play it, so its cut has not been made."""
    fake = cutting_league(standard_sleeper(), start_week=5)

    assert run(fake, settings, "matchups") == 0

    lines = section(capsys.readouterr().out)
    assert lines[1].startswith("  Chance to survive this week's cut: 7% with your lineup as set")
    assert lines[3] == "  4 teams are left, and the lowest score this week is cut."


def test_a_week_before_the_league_s_first_has_no_cut(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = cutting_league(standard_sleeper(), teams=4, start_week=16, last_chopped_leg=None)

    assert run(fake, settings, "matchups") == 0

    assert section(capsys.readouterr().out)[1:] == [f"  {not_started(16)}"]
    assert not_started(16) == "This league's first week is week 16, and no team is cut before it."


def best_ball(fake: FakeSleeper) -> FakeSleeper:
    """Make the made-up league best ball."""
    fake.routes[LEAGUES][0]["settings"]["best_ball"] = 1
    return fake


def test_a_best_ball_league_gives_the_chance_to_survive_with_each_team_s_best_lineup(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = best_ball(cutting_league(standard_sleeper()))

    assert run(fake, settings, "matchups") == 0

    # Your best lineup fills the flex the lineup as set leaves empty, with Tad Ender's 9.9, so
    # it scores far more than the rival's and the third team's, whose players all start: the
    # third team's 57.5 is below the rival's 58.0 two times in three.
    assert section(capsys.readouterr().out) == [
        "Synthetic League (2026), week 15: Synthetic Squad",
        (
            "  Chance to survive this week's cut: >99%, with each team scoring its best lineup of "
            "the week."
        ),
        "  Projected score: 65.7 ± 0.9.",
        "  4 teams are left, and the lowest score this week is cut.",
        "  A riskier or steadier choice",
        f"    {BEST_BALL_SET}",
        (
            "  Each team left, with the projected score of its best lineup and its chance to have "
            "the lowest score this week:"
        ),
        "    Team                                          Points   +/-  Lowest",
        "    Third Manager                                   57.5   0.9     67%",
        "    Rival Manager                                   58.0   0.8     33%",
        "    Synthetic Squad (you)                           65.7   0.9     <1%",
        "    Fourth Manager                                  75.7   0.9     <1%",
        "  Your players who can score",
        HEADER,
        "    QB          Quinn Backer (QB, KC)                       DAL     18.2   0.3",
        "    RB          Rush Carrier (RB, DAL)                      @KC      4.9   0.5",
        "    WR          Wade Receiver (WR, MIA)                     BUF     17.5   0.5",
        "    QB          Sam Signal (QB, BUF)                        @MIA    15.0   0.3",
        "    TE          Tad Ender (TE, DET)                         GB       9.9   0.3",
        "    WR          Flex Option (WR, GB) [Questionable]         @DET     9.8   0.5",
        (
            "    -           Unknown player 999                                   0.0        no "
            "projection"
        ),
        (
            "  - Sleeper lists Rival Manager as your opponent this week. This league cuts the "
            "lowest score of all the teams left, so that game is left out."
        ),
        "  - No projection, so each counts as 0: Unknown player 999.",
        f"  - {BEST_BALL_HOW}",
        f"  - {BEST_BALL_SURVIVAL_HOW}",
    ]
    assert BEST_BALL_SURVIVAL_HOW == (
        "In a league that cuts the lowest score each week, the chance to survive is the share of "
        "those runs in which your best lineup does not score the least of the teams left, every "
        "team left scoring its best lineup of the draws. A tie for the lowest score is split "
        "evenly, since Sleeper does not document how it breaks one."
    )


def test_the_matchup_page_gives_a_best_ball_league_s_chance_to_survive(tmp_path: Path) -> None:
    sleeper = best_ball(cutting_league(standard_sleeper()))
    engine = make_engine(ReviewRecorder(sleeper, survival_dataset()), make_settings(tmp_path))

    page = make_client(engine).get(f"/api/leagues/{LEAGUE_ID}/matchup").json()

    survival = page["survival"]
    assert page["matchup"] is None
    assert page["skipped"] is None
    assert survival["headline"][0] == (
        "Chance to survive this week's cut: >99%, with each team scoring its best lineup of the "
        "week."
    )
    assert survival["changes"] == []
    assert survival["recommended_chance"] is None
    assert survival["risk"] == [BEST_BALL_SET]
    assert survival["table_lead"] == BEST_BALL_SURVIVAL_LEAD
    assert survival["table"]["rows"][0] == ["Third Manager", "57.5", "0.9", "67%"]
    assert survival["mine"]["title"] == BEST_BALL_MINE_TITLE
    assert len(survival["mine"]["starters"]) == 7
    assert survival["cautions"][-2:] == [BEST_BALL_HOW, BEST_BALL_SURVIVAL_HOW]


@pytest.mark.parametrize(
    "league",
    [cutting_league, lambda fake: best_ball(cutting_league(fake))],
    ids=["set", "best ball"],
)
def test_your_team_keeps_your_name_where_sleeper_lists_you_among_no_members(
    settings: Settings,
    capsys: pytest.CaptureFixture[str],
    league: Callable[[FakeSleeper], FakeSleeper],
) -> None:
    """Your lineup is named from your own name then, as without best ball, not the roster's
    number."""
    fake = league(standard_sleeper())
    users = fake.routes[f"/league/{LEAGUE_ID}/users"]
    fake.routes[f"/league/{LEAGUE_ID}/users"] = [
        user for user in users if user["user_id"] != USER_ID
    ]

    assert run(fake, settings, "matchups") == 0

    rows = [line for line in capsys.readouterr().out.splitlines() if "(you)" in line]
    assert [row.strip().split("  ")[0] for row in rows] == ["Test Manager (you)"]


def test_a_best_ball_league_counts_every_player_of_the_other_teams(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    """The fourth team has a made-up kicker with no games behind him, so no projection, and a
    back without an NFL team. Nobody sets a lineup, so no slot of theirs is left to change."""
    fake = best_ball(cutting_league(standard_sleeper(), paired=False))
    players = fake.routes["/players/nfl"]
    players["546"] = {
        "player_id": "546",
        "first_name": "Fourth",
        "last_name": "Kicker",
        "full_name": "Fourth Kicker",
        "position": "K",
        "team": "GB",
    }
    players["547"] = players["542"] | {"player_id": "547", "full_name": "Fourth Free", "team": None}
    fourth = fake.routes[ROSTERS][3]
    fourth["players"] = [*fourth["players"], "546", "547"]

    assert run(fake, settings, "matchups") == 0

    assert section(capsys.readouterr().out)[-3:] == [
        "  - No projection, so each counts as 0: Unknown player 999 and players of 1 other team.",
        f"  - {BEST_BALL_HOW}",
        f"  - {BEST_BALL_SURVIVAL_HOW}",
    ]


def test_a_best_ball_league_counts_the_points_so_far_of_a_game_on_now(
    settings: Settings, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """An hour into Thursday night's game, KC at DAL, in which every team left has players."""
    monkeypatch.setattr(cli, "current_time", lambda: THURSDAY_NIGHT.replace(hour=2))
    fake = best_ball(cutting_league(standard_sleeper(), paired=False))
    sides = fake.routes[WEEK_15]
    sides[0]["players_points"] = {"101": 11.0, "102": 6.5}

    code = main(
        ["matchups", "--league", LEAGUE_ID],
        settings=settings,
        client=fake.client(),
        dataset=survival_dataset(rival_dataset(thursday_game())),
    )

    assert code == 0
    lines = section(capsys.readouterr().out)
    # 11.0 and 5/7 of a projection of about 18.1 is about 24.0, as with the lineup as set.
    assert lines[14] == (
        "    QB          Quinn Backer (QB, KC)                       DAL     24.0   0.3  11.0 so "
        "far, game on"
    )
    assert lines[-3] == (
        "  - Games on now, counted at the points so far and the share of each projection for "
        "the time left, which is rough: Quinn Backer (QB, KC), Rush Carrier (RB, DAL) and "
        "players of 3 other teams. Run this again once they end."
    )


def test_the_help_of_matchups_and_the_digest_names_the_chance_to_survive(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(SystemExit):
        main(["--help"])

    out = " ".join(capsys.readouterr().out.split())
    assert (
        "as set and with the start/sit changes, or in a league that cuts the lowest score each "
        "week, the chance to survive the week's cut"
    ) in out
    assert (
        "the chance to win the matchup, or to survive the week's cut in a league that cuts the "
        "lowest score each week, the chance to win the title"
    ) in out


def exposure(out: str) -> list[str]:
    """The games still to finish, in the exposure report."""
    lines = out.splitlines()
    start = lines.index("Games still to finish")
    return lines[start : lines.index("", start)]


def test_exposure_weighs_your_starters_by_the_chance_to_survive_the_cut(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    """No team is your opponent, so nobody's starters are counted against you."""
    fake = cutting_league(standard_sleeper())

    assert run(fake, settings, "exposure") == 0

    out = capsys.readouterr().out
    games = exposure(out)
    assert "Against you" not in out
    # Your team as set is close to having the lowest score, so each starter's score one spread
    # low or high moves the chance to survive by several points, the runner's most.
    assert games[2:5] == [
        "    For you: 23.1 points to come",
        (
            "      Rush Carrier (RB, DAL): 4.9 in Synthetic League (chance to survive the cut 2% "
            "to 12%)"
        ),
        (
            "      Quinn Backer (QB, KC): 18.2 in Synthetic League (chance to survive the cut 3% "
            "to 11%)"
        ),
    ]
    assert f"{survival_note(COMMAND_LINE)}\n" in out
    assert survival_note(COMMAND_LINE) == (
        "In a league that cuts the lowest score each week, the two chances are your chance to "
        "survive the week's cut, as `matchups` counts it, and only your own starters are "
        "listed, since no one team is your opponent there."
    )


def test_exposure_after_sleeper_has_made_the_week_s_cut_says_so(
    settings: Settings, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Week 15's cut has left three teams, and Sleeper's week has not moved on."""
    monkeypatch.setattr(cli, "current_time", lambda: SUNDAY_NIGHT + timedelta(days=2))
    fake = cutting_league(standard_sleeper(), last_chopped_leg=15, left=3)

    assert run(fake, settings, "exposure") == 0

    out = capsys.readouterr().out
    assert f"Leagues left out\n  Synthetic League: {cut_done(15, 16)}\n" in out
    assert cut_done(15, 16) == (
        "Sleeper has made week 15's cut, and your team is still in. Week 16's cut is next."
    )


def test_the_digest_gives_the_chance_to_survive_the_week_s_cut(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = cutting_league(standard_sleeper())

    assert run(fake, settings, "digest") == 0

    lines = capsys.readouterr().out.splitlines()
    # The chance to be the last team left follows, as `test_cli_last_team` checks.
    assert lines[1].startswith(
        "Synthetic League: 1 change to make (+9.9 points). Chance to survive this week's cut: "
        "7% with your lineup as set, >99% with the start/sit changes. "
    )
