from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from sportstools import cli
from sportstools.cli import main
from sportstools.config import Settings
from sportstools.lineup.alerts import NO_GAME, NO_PLAYOFFS_OVER
from sportstools.lineup.matchup_report import (
    BEST_ALREADY,
    BEST_BALL_HOW,
    BEST_BALL_MEDIAN_HOW,
    BEST_BALL_SET,
    LOCKED,
    MEDIAN,
    MEDIAN_HOW,
    NO_OPPONENT,
    NO_RIVAL_PLAYERS,
    NOTES,
)
from sportstools.projections.models import Dataset, Schedule
from sportstools.projections.sources import BASELINE
from tests.fakes import (
    LEAGUE_ID,
    SEASON,
    USER_ID,
    FakeSleeper,
    log,
    set_week,
    standard_dataset,
)
from tests.offseason import let_go

# Every synthetic game in week 15 kicks off at 18:00 UTC on 20 December 2026, unless a test
# moves one.
FRIDAY = datetime(2026, 12, 18, 12, tzinfo=UTC)
THURSDAY_NIGHT = datetime(2026, 12, 18, 1, 15, tzinfo=UTC)
# Sunday night of week 15, five hours after its every game kicked off.
SUNDAY_NIGHT = datetime(2026, 12, 20, 23, tzinfo=UTC)

SOURCE_NOTE = (
    "Projections assume the player plays, and do not know about snap counts or the opposing "
    "defence."
)
ATTRIBUTION = (
    "Player and team statistics, schedules, rosters and injury reports: nflverse (CC BY 4.0). "
    "Player ids: DynastyProcess."
)
FOOT = "\n".join([*NOTES, SOURCE_NOTE, ATTRIBUTION]) + "\n"
HEADER = "    Slot        Player                                      Opp   Points   +/-"

# A made-up rival team, with a past for each player so that each is projected.
RIVALS = {
    "201": ("Rival", "Passer", "QB", "DAL"),
    "202": ("Rival", "Back", "RB", "KC"),
    "203": ("Rival", "Wideout", "WR", "BUF"),
    "205": ("Second", "Passer", "QB", "MIA"),
    "206": ("Rival", "Tight", "TE", "GB"),
}
RIVAL_STARTERS = ["201", "202", "203", "206", "205"]


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    # The figures these tests check were worked out with the baseline's projections.
    return Settings(
        sleeper_username="test_manager", cache_dir=tmp_path / "cache", projection_source=BASELINE
    )


@pytest.fixture(autouse=True)
def friday(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cli, "current_time", lambda: FRIDAY)


def with_rival(sleeper: FakeSleeper, **side: Any) -> None:
    """Give the rival in the synthetic league a team, and a lineup set for week 15."""
    players = sleeper.routes["/players/nfl"]
    for player_id, (first, last, position, team) in RIVALS.items():
        players[player_id] = {
            "player_id": player_id,
            "first_name": first,
            "last_name": last,
            "full_name": f"{first} {last}",
            "position": position,
            "fantasy_positions": [position],
            "team": team,
            "injury_status": None,
        }
    sleeper.routes[f"/league/{LEAGUE_ID}/matchups/15"][1] = {
        "roster_id": 2,
        "matchup_id": 1,
        "points": 0.0,
        "starters": RIVAL_STARTERS,
        "players": RIVAL_STARTERS,
        "players_points": {},
    } | side


def rival_dataset(schedule: Schedule | None = None) -> Dataset:
    base = standard_dataset()
    weeks = range(1, 15)
    logs = dict(base.logs) | {
        "201": [log(w, "DAL", "KC", pass_yd=240.0, pass_td=1.8) for w in weeks],
        "202": [
            log(w, "KC", "DAL", rush_yd=70.0, rush_td=0.4, rec=2.0, rec_yd=15.0) for w in weeks
        ],
        "203": [log(w, "BUF", "MIA", rec=5.0, rec_yd=65.0, rec_td=0.4) for w in weeks],
        "205": [log(w, "MIA", "BUF", pass_yd=230.0, pass_td=1.6) for w in weeks],
        "206": [log(w, "GB", "DET", rec=3.0, rec_yd=35.0, rec_td=0.2) for w in weeks],
    }
    positions = dict(base.positions) | {
        player_id: position for player_id, (_, _, position, _) in RIVALS.items()
    }
    return Dataset(logs, positions, schedule or base.schedule)


def thursday_game() -> Schedule:
    """The synthetic schedule, with week 15's KC and DAL game moved to Thursday night."""
    games = [
        replace(game, kickoff=THURSDAY_NIGHT)
        if (game.season, game.week, game.home) == (2026, 15, "KC")
        else game
        for game in standard_dataset().schedule.games
    ]
    return Schedule(games)


def run(
    sleeper: FakeSleeper, settings: Settings, *argv: str, dataset: Dataset | None = None
) -> int:
    return main(
        ["matchups", *argv],
        settings=settings,
        client=sleeper.client(),
        dataset=dataset or rival_dataset(),
    )


def test_matchups_give_the_chance_to_win_as_set_and_with_the_changes(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    with_rival(sleeper)

    assert run(sleeper, settings) == 0

    # 18.1 + 4.8 + 17.4 + 15.0 = 55.3 as set, and 10.9 more with the empty flex filled. The
    # rival's starters add up to 57.6. Behind by 2.3 with the spread of the gap at about
    # 1.6 is 7%; ahead by 8.6 with it at about 1.8 is over 99%.
    assert capsys.readouterr().out == (
        "Chance to win in week 15 of 2026\n"
        "\n"
        "Synthetic League (2026), week 15: Synthetic Squad against Rival Manager\n"
        "  Chance to win: 7% with your lineup as set, >99% with the start/sit changes.\n"
        "  Projected score: 55.3 ± 1.0 as set and 65.1 ± 1.2 with the changes, against "
        "57.6 ± 1.2.\n"
        "  The start/sit changes\n"
        "    Start Tad Ender (TE, DET) at FLEX, which is empty now (+9.9)\n"
        "  A riskier or steadier choice\n"
        f"    {BEST_ALREADY}\n"
        "  Your starters as set\n"
        f"{HEADER}\n"
        "    QB          Quinn Backer (QB, KC)                       DAL     18.1   0.3\n"
        "    RB          Rush Carrier (RB, DAL)                      @KC      4.8   0.4\n"
        "    WR          Wade Receiver (WR, MIA)                     BUF     17.4   0.9\n"
        "    FLEX        (nobody)                                             0.0\n"
        "    SUPER_FLEX  Sam Signal (QB, BUF)                        @MIA    15.0   0.3\n"
        "  Starters for Rival Manager\n"
        f"{HEADER}\n"
        "    QB          Rival Passer (QB, DAL)                      @KC     16.8   0.3\n"
        "    RB          Rival Back (RB, KC)                         DAL      3.4   0.4\n"
        "    WR          Rival Wideout (WR, BUF)                     @MIA    13.9   0.9\n"
        "    FLEX        Rival Tight (TE, GB)                        @DET     7.8   0.5\n"
        "    SUPER_FLEX  Second Passer (QB, MIA)                     BUF     15.7   0.3\n"
        "\n"
        "Commissioner Only (2026), week 15\n"
        "  You have no team in this league.\n"
        "\n"
        f"{FOOT}"
    )


def test_a_game_already_played_counts_at_the_points_scored(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    with_rival(sleeper, players_points={"201": 25.5, "202": 0.0})
    mine = sleeper.routes[f"/league/{LEAGUE_ID}/matchups/15"][0]
    mine["players_points"] = {"101": 11.0, "102": 30.25}

    assert (
        run(sleeper, settings, "--league", LEAGUE_ID, dataset=rival_dataset(thursday_game())) == 0
    )

    out = capsys.readouterr().out
    rows = [
        "    QB          Quinn Backer (QB, KC)                       DAL     11.0        scored",
        "    RB          Rush Carrier (RB, DAL)                      @KC     30.2        scored",
        "    QB          Rival Passer (QB, DAL)                      @KC     25.5        scored",
        "    RB          Rival Back (RB, KC)                         DAL      0.0        scored",
    ]
    for row in rows:
        assert f"{row}\n" in out
    # 11.0 + 30.25 + 17.4 + 15.0 = 73.65 as set, and 9.9 more with the changes, against
    # 25.5 + 0.0 + 13.9 + 7.8 + 15.7 = 62.9. Only the starters still to play have a spread.
    assert (
        "  Projected score: 73.6 ± 0.9 as set and 83.5 ± 1.1 with the changes, against "
        "62.9 ± 1.1.\n"
    ) in out
    assert "Games on now" not in out


def test_a_game_on_now_counts_the_points_so_far_and_the_share_still_to_come(
    sleeper: FakeSleeper,
    settings: Settings,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # An hour into a game taken to last three and a half: 5/7 of each projection is to come.
    monkeypatch.setattr(cli, "current_time", lambda: THURSDAY_NIGHT.replace(hour=2))
    with_rival(sleeper, players_points={"201": 7.0, "202": 3.0})
    mine = sleeper.routes[f"/league/{LEAGUE_ID}/matchups/15"][0]
    mine["players_points"] = {"101": 11.0, "102": 6.5}

    assert (
        run(sleeper, settings, "--league", LEAGUE_ID, dataset=rival_dataset(thursday_game())) == 0
    )

    out = capsys.readouterr().out
    # 11.0 and 5/7 of a projection of about 18.1 is about 24.0; 6.5 and 5/7 of 4.8 is 9.9.
    rows = [
        (
            "    QB          Quinn Backer (QB, KC)                       DAL     24.0   0.3  "
            "11.0 so far, game on"
        ),
        (
            "    RB          Rush Carrier (RB, DAL)                      @KC      9.9   0.3  "
            "6.5 so far, game on"
        ),
    ]
    for row in rows:
        assert f"{row}\n" in out
    assert (
        "  - Games on now, counted at the points so far and the share of each projection for "
        "the time left, which is rough: Quinn Backer (QB, KC), Rush Carrier (RB, DAL), Rival "
        "Passer (QB, DAL), Rival Back (RB, KC). Run this again once they end.\n"
    ) in out


def test_an_opponent_who_will_not_score_in_a_slot_may_still_change_his_lineup(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    # The rival starts nobody at FLEX, the hurt runner, whose team has a bye, and a receiver who
    # is out of his game.
    with_rival(sleeper, starters=["201", "107", "203", "0", "205"])
    sleeper.routes["/players/nfl"]["203"]["injury_status"] = "Out"
    roster = sleeper.routes[f"/league/{LEAGUE_ID}/rosters"][0]
    roster["players"].remove("107")
    roster["reserve"] = []

    assert run(sleeper, settings, "--league", LEAGUE_ID) == 0

    out = capsys.readouterr().out
    assert (
        "    RB          Hurt Runner (RB, SEA) [IR]                  bye      0.0        bye\n"
    ) in out
    assert "    FLEX        (nobody)                                             0.0\n" in out
    assert (
        "    WR          Rival Wideout (WR, BUF) [Out]               @MIA     0.0        "
        "ruled out\n"
    ) in out
    assert (
        "  - Rival Manager starts 3 slots that will not score as it stands, so they may still "
        "change their lineup.\n"
    ) in out


def test_a_league_that_also_plays_the_median_gives_the_chance_to_win_that_game(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    with_rival(sleeper)
    leagues = sleeper.routes["/user/900000000000000001/leagues/nfl/2026"]
    leagues[0]["settings"]["league_average_match"] = 1
    leagues[0]["settings"]["playoff_week_start"] = 16

    assert run(sleeper, settings, "--league", LEAGUE_ID) == 0

    out = capsys.readouterr().out
    # With two teams the top half is the higher score, so the median game goes as the week's
    # game does, within the roughness of the runs: 6% as set against the week's 7%, and
    # over 99% with the changes.
    assert (
        "  Chance to finish in the top half of the week's scores, for the game against the "
        "median: 6% with your lineup as set, >99% with the start/sit changes.\n"
    ) in out
    assert f"  - {MEDIAN_HOW}\n" in out
    assert MEDIAN not in out


def test_the_median_game_is_left_out_in_the_playoffs(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    with_rival(sleeper)
    leagues = sleeper.routes["/user/900000000000000001/leagues/nfl/2026"]
    leagues[0]["settings"]["league_average_match"] = 1

    assert run(sleeper, settings, "--league", LEAGUE_ID) == 0

    out = capsys.readouterr().out
    assert f"  - {MEDIAN}\n" in out
    assert "top half" not in out


def test_an_opponent_without_an_owner_is_named_by_his_roster(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    with_rival(sleeper)
    sleeper.routes[f"/league/{LEAGUE_ID}/rosters"][1]["owner_id"] = None

    assert run(sleeper, settings, "--league", LEAGUE_ID) == 0

    assert "Synthetic Squad against Team 2\n" in capsys.readouterr().out


def test_an_opponent_whose_owner_has_left_the_league_is_named_by_his_roster(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    with_rival(sleeper)
    sleeper.routes[f"/league/{LEAGUE_ID}/rosters"][1]["owner_id"] = "900000000000000099"

    assert run(sleeper, settings, "--league", LEAGUE_ID) == 0

    assert "Synthetic Squad against Team 2\n" in capsys.readouterr().out


def test_matchups_skip_a_team_with_no_players(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    roster = sleeper.routes[f"/league/{LEAGUE_ID}/rosters"][0]
    roster.update(starters=[], players=[], reserve=[])

    assert run(sleeper, settings, "--league", LEAGUE_ID) == 0

    assert skipped(capsys.readouterr().out, "This team has no players.")


# With a game, and with none in week 15, the league's first playoff week.
@pytest.mark.parametrize("game", [1, None])
def test_matchups_skip_a_team_of_only_reserve_and_taxi_players_as_start_sit_does(
    sleeper: FakeSleeper,
    settings: Settings,
    capsys: pytest.CaptureFixture[str],
    game: int | None,
) -> None:
    # Nobody to start, as start/sit and the alerts count players, so that is said first.
    with_rival(sleeper)
    roster = sleeper.routes[f"/league/{LEAGUE_ID}/rosters"][0]
    roster.update(starters=None, players=["107", "108"], reserve=["107"], taxi=["108"])
    sleeper.routes[f"/league/{LEAGUE_ID}/matchups/15"][0]["matchup_id"] = game

    assert run(sleeper, settings, "--league", LEAGUE_ID) == 0

    out = capsys.readouterr().out
    assert skipped(out, "This team has no players.")
    assert NO_GAME not in out
    assert not any("/matchups/" in request for request in sleeper.requests)


def skipped(out: str, reason: str) -> bool:
    return f"Synthetic League (2026), week 15: Synthetic Squad\n  {reason}\n" in out


def test_matchups_skip_an_opponent_with_no_starters(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    # The standard rival has no players at all.
    assert run(sleeper, settings, "--league", LEAGUE_ID) == 0

    assert skipped(
        capsys.readouterr().out, "Sleeper lists no starters for your opponent this week."
    )


def set_league(sleeper: FakeSleeper, **settings: Any) -> None:
    """Change the made-up league's settings in the user's list of leagues, which `matchups`
    reads."""
    league = sleeper.routes[f"/user/{USER_ID}/leagues/nfl/{SEASON}"][0]
    league["settings"] = league["settings"] | settings


# Before the week's games, and once every one of them has kicked off.
WHEN = pytest.mark.parametrize("now", [FRIDAY, SUNDAY_NIGHT])


@WHEN
def test_matchups_give_a_team_without_a_playoff_game_start_sit_s_reason(
    sleeper: FakeSleeper,
    settings: Settings,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    now: datetime,
) -> None:
    monkeypatch.setattr(cli, "current_time", lambda: now)
    # Week 15 is the league's first playoff week. Sleeper pairs the rival and not you: you
    # are out, or have a bye.
    sleeper.routes[f"/league/{LEAGUE_ID}/matchups/15"][0]["matchup_id"] = None

    assert run(sleeper, settings, "--league", LEAGUE_ID) == 0

    out = capsys.readouterr().out
    assert skipped(out, NO_GAME)
    assert NO_OPPONENT not in out
    assert LOCKED not in out


def week_18_dataset() -> Dataset:
    """The rival's made-up past, with week 15's games played again in week 18."""
    base = rival_dataset()
    later = [
        replace(game, week=18, kickoff=game.kickoff + timedelta(weeks=3))
        for game in base.schedule.games
        if game.week == 15 and game.kickoff is not None
    ]
    return replace(base, schedule=Schedule([*base.schedule.games, *later]))


# Before week 18's games, and once every one of them has kicked off.
@pytest.mark.parametrize("now", [FRIDAY + timedelta(weeks=3), SUNDAY_NIGHT + timedelta(weeks=3)])
def test_matchups_in_week_18_of_a_league_without_playoffs_say_its_season_is_over(
    sleeper: FakeSleeper,
    settings: Settings,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    now: datetime,
) -> None:
    monkeypatch.setattr(cli, "current_time", lambda: now)
    # Sleeper gives 0 to a league without playoffs.
    set_league(sleeper, playoff_week_start=0)
    with_rival(sleeper)
    sleeper.routes[f"/league/{LEAGUE_ID}/matchups/18"] = sleeper.routes[
        f"/league/{LEAGUE_ID}/matchups/15"
    ]
    set_week(sleeper, 18)

    assert run(sleeper, settings, "--league", LEAGUE_ID, dataset=week_18_dataset()) == 0

    out = capsys.readouterr().out
    assert f"Synthetic League (2026), week 18: Synthetic Squad\n  {NO_PLAYOFFS_OVER}\n" in out
    assert LOCKED not in out


@WHEN
def test_matchups_once_the_league_s_season_is_over(
    sleeper: FakeSleeper,
    settings: Settings,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    now: datetime,
) -> None:
    monkeypatch.setattr(cli, "current_time", lambda: now)
    # Four teams play two playoff rounds from week 13, so the final was in week 14.
    set_league(sleeper, playoff_week_start=13, playoff_teams=4)
    with_rival(sleeper)

    assert run(sleeper, settings, "--league", LEAGUE_ID) == 0

    assert skipped(
        capsys.readouterr().out, "This league's season is over: its playoffs ended in week 14."
    )


# Before the playoffs, and in a league without them.
@pytest.mark.parametrize("start", [16, 0])
def test_matchups_say_sleeper_lists_no_opponent_outside_the_playoffs(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str], start: int
) -> None:
    set_league(sleeper, playoff_week_start=start)
    sleeper.routes[f"/league/{LEAGUE_ID}/matchups/15"][0]["matchup_id"] = None

    assert run(sleeper, settings, "--league", LEAGUE_ID) == 0

    assert skipped(capsys.readouterr().out, NO_OPPONENT)


def test_matchups_say_sleeper_lists_no_opponent_in_a_playoff_round_it_has_not_paired(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    # A round that waits on the one before pairs nobody yet, so it is not a week without a
    # game, as start/sit reads it too.
    for side in sleeper.routes[f"/league/{LEAGUE_ID}/matchups/15"]:
        side["matchup_id"] = None

    assert run(sleeper, settings, "--league", LEAGUE_ID) == 0

    assert skipped(capsys.readouterr().out, NO_OPPONENT)


def best_ball_league(sleeper: FakeSleeper) -> None:
    """Make the synthetic league best ball, with the rival's roster as his week-15 players."""
    with_rival(sleeper)
    leagues = sleeper.routes["/user/900000000000000001/leagues/nfl/2026"]
    leagues[0]["settings"]["best_ball"] = 1
    rosters = sleeper.routes[f"/league/{LEAGUE_ID}/rosters"]
    rosters[1] |= {"starters": RIVAL_STARTERS, "players": RIVAL_STARTERS}


def test_matchups_give_a_best_ball_league_the_chance_for_each_team_s_best_lineup(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    best_ball_league(sleeper)

    assert run(sleeper, settings, "--league", LEAGUE_ID) == 0

    out = capsys.readouterr().out
    head = "Synthetic League (2026), week 15: Synthetic Squad against Rival Manager\n"
    assert head in out
    lines = out[out.index(head) :].splitlines()
    # Your best lineup fills the flex the lineup as set leaves empty, with Tad Ender's 9.9,
    # so it is expected to outscore the rival's 57.6 by far. The rival's five players all
    # start, so his best lineup is the lineup he set, and its spread is the runs'.
    assert lines[1] == (
        "  Chance to win: >99%, with each team scoring its best lineup of the week."
    )
    assert lines[2].startswith("  Projected score: 65.")
    assert lines[2].endswith(" against 57.6 ± 1.1.")
    assert lines[3:5] == ["  A riskier or steadier choice", f"    {BEST_BALL_SET}"]
    assert "  Your players who can score\n" in out
    assert "  Players who can score for Rival Manager\n" in out
    assert f"  - {BEST_BALL_HOW}\n" in out
    assert "The start/sit changes" not in out


def test_a_best_ball_player_let_go_after_his_game_counts_at_the_points_he_scored(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    best_ball_league(sleeper)
    for player_id in ("103", "203"):
        let_go(sleeper, player_id)
    mine, theirs = sleeper.routes[f"/league/{LEAGUE_ID}/matchups/15"]
    mine["players_points"], theirs["players_points"] = {"103": 30.5}, {"203": 21.25}

    code = run(sleeper, settings, "--league", LEAGUE_ID, dataset=rival_dataset(thursday_game()))

    assert code == 0
    lines = capsys.readouterr().out.splitlines()
    rows = [next(line for line in lines if name in line) for name in ("Wade Rec", "Rival Wide")]
    assert [row.split()[-2:] for row in rows] == [["30.5", "scored"], ["21.2", "scored"]]


def best_ball_median_league(sleeper: FakeSleeper, *, playoffs: bool = False) -> None:
    """Make the synthetic league best ball with a median game, and a third team in it.

    The third team holds your players, so its best lineup is worth what yours is. It plays
    nobody this week, which the game against the median does not need.
    """
    best_ball_league(sleeper)
    leagues = sleeper.routes["/user/900000000000000001/leagues/nfl/2026"]
    leagues[0]["settings"]["league_average_match"] = 1
    if not playoffs:
        leagues[0]["settings"]["playoff_week_start"] = 16
    rosters = sleeper.routes[f"/league/{LEAGUE_ID}/rosters"]
    rosters.append(rosters[0] | {"roster_id": 3, "owner_id": None})


def test_a_best_ball_league_that_also_plays_the_median_gives_the_chance_to_win_that_game(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    best_ball_median_league(sleeper)

    assert run(sleeper, settings, "--league", LEAGUE_ID) == 0

    out = capsys.readouterr().out
    head = "Synthetic League (2026), week 15: Synthetic Squad against Rival Manager\n"
    lines = out[out.index(head) :].splitlines()
    # You are sure to beat the rival, so the top half of three is yours when you outscore
    # the third team, which holds the same players: about half the time, 51% in these runs.
    # The week's game is worked out from the same draws as without the median game.
    assert lines[1] == (
        "  Chance to win: >99%, with each team scoring its best lineup of the week."
    )
    assert lines[3] == (
        "  Chance to finish in the top half of the week's scores, for the game against the "
        "median: 51%, with each team scoring its best lineup."
    )
    assert f"  - {BEST_BALL_MEDIAN_HOW}\n" in out
    assert MEDIAN not in out


def test_a_best_ball_league_s_median_game_is_left_out_in_the_playoffs(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    best_ball_median_league(sleeper, playoffs=True)

    assert run(sleeper, settings, "--league", LEAGUE_ID) == 0

    out = capsys.readouterr().out
    assert f"  - {MEDIAN}\n" in out
    assert "top half" not in out


def test_matchups_skip_a_best_ball_rival_with_nobody_who_can_score(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    best_ball_league(sleeper)
    sleeper.routes[f"/league/{LEAGUE_ID}/rosters"][1] |= {"starters": [], "players": []}

    assert run(sleeper, settings, "--league", LEAGUE_ID) == 0

    assert skipped(capsys.readouterr().out, NO_RIVAL_PLAYERS)


def test_matchups_leave_a_best_ball_week_to_sleeper_once_every_game_has_kicked_off(
    sleeper: FakeSleeper,
    settings: Settings,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    best_ball_league(sleeper)
    leagues = sleeper.routes["/user/900000000000000001/leagues/nfl/2026"]
    leagues[0]["settings"]["playoff_week_start"] = 16
    monkeypatch.setattr(cli, "current_time", lambda: SUNDAY_NIGHT)

    assert run(sleeper, settings, "--league", LEAGUE_ID) == 0

    assert skipped(capsys.readouterr().out, LOCKED)


def test_matchups_once_every_game_of_the_week_has_kicked_off_read_nothing_more(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    # Sleeper still says week 14 after its games, until it moves on to the next.
    set_week(sleeper, 14)

    assert run(sleeper, settings, "--league", LEAGUE_ID) == 0

    out = capsys.readouterr().out
    assert (
        "Synthetic League (2026), week 14: Synthetic Squad\n  Every game this week has kicked "
        "off, so nothing is left to choose. Sleeper has the score.\n"
    ) in out
    assert f"/league/{LEAGUE_ID}/matchups/14" not in sleeper.requests


def test_matchups_need_a_week_with_games(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(sleeper, settings, "--week", "16") == 1

    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == (
        "error: the schedule has no regular-season games in week 16 of 2026. "
        "Pass --week to choose another.\n"
    )
