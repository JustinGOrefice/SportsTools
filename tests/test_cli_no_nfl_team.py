"""A starter with no NFL team, through the reports that read the same lineup (#470).

He cannot score, so each report treats him as it does a starter listed Out. One let go after his
game this week has scored, and is locked in his slot, whether or not another team has signed him
since (#541, #558, #561).
"""

import itertools
from collections.abc import Sequence
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Protocol

import pytest

from sportstools import cli
from sportstools.cli import main
from sportstools.config import Settings
from sportstools.lineup.alerts import NOTHING_TO_FIX
from sportstools.lineup.matchup import Side
from sportstools.projections.models import Dataset, Schedule
from sportstools.projections.outlook import Projector
from sportstools.projections.sources import BASELINE
from sportstools.sleeper.lineup import fetch_leagues, fetch_lineups
from sportstools.sleeper.models import TWO_WEEK_FINAL
from sportstools.weekly import Week, team_matchup
from tests.fakes import LEAGUE_ID, FakeSleeper, log, standard_sleeper
from tests.offseason import let_go
from tests.test_cli_matchups import (
    FRIDAY,
    RIVAL_STARTERS,
    THURSDAY_NIGHT,
    rival_dataset,
    thursday_game,
    with_rival,
)
from tests.test_cli_playoffs import BRACKET, FINAL, later_weeks, league_settings

MATCHUPS = f"/league/{LEAGUE_ID}/matchups"
STARTERS = ["101", "102", "103", "106", "105"]
# The starting receiver, the one on the bench, and a back whose injury keeps him out.
WADE, BACKUP, HURT = "103", "301", "107"
CHANGE = "Start Backup Wideout (WR, KC) at WR in place of Wade Receiver (WR) (+9.4)"


class Run(Protocol):
    """Runs a command and gives what it printed."""

    def __call__(self, fake: FakeSleeper, *argv: str, data: Dataset | None = None) -> str:
        """What the command printed for the made-up league."""


@pytest.fixture
def run(tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch) -> Run:
    monkeypatch.setattr(cli, "current_time", lambda: FRIDAY)
    settings = Settings(
        sleeper_username="test_manager", cache_dir=tmp_path / "cache", projection_source=BASELINE
    )

    def _run(fake: FakeSleeper, *argv: str, data: Dataset | None = None) -> str:
        command = [*argv, "--league", LEAGUE_ID]
        dataset = data or with_backup(rival_dataset())
        code = main(command, settings=settings, client=fake.client(), dataset=dataset)
        assert code == 0
        return capsys.readouterr().out

    return _run


def with_backup(data: Dataset) -> Dataset:
    """The made-up past with a receiver projected for about 9 points a game."""
    logs = [log(week, "KC", "DAL", rec=3.0, rec_yd=60.0) for week in range(1, 15)]
    return replace(
        data, logs={**data.logs, BACKUP: logs}, positions={**data.positions, BACKUP: "WR"}
    )


def team(*bench: str) -> FakeSleeper:
    """The made-up league with a full lineup, a rival, and these players on the bench."""
    fake = standard_sleeper()
    with_rival(fake)
    players = fake.routes["/players/nfl"]
    players[BACKUP] = players[WADE] | {
        "player_id": BACKUP,
        "first_name": "Backup",
        "last_name": "Wideout",
        "full_name": "Backup Wideout",
        "team": "KC",
    }
    mine = {"starters": STARTERS, "players": [*STARTERS, *bench]}
    rosters = fake.routes[f"/league/{LEAGUE_ID}/rosters"]
    rosters[0] |= mine | {"reserve": None}
    rosters[1] |= {"starters": RIVAL_STARTERS, "players": RIVAL_STARTERS}
    fake.routes[f"{MATCHUPS}/15"][0] |= mine | {"points": 0.0, "players_points": {}}
    return fake


def chances(out: str) -> str:
    return next(line for line in out.splitlines() if line.startswith("  Chance to win: "))


def test_the_reports_agree_that_a_starter_with_no_nfl_team_gives_way(run: Run) -> None:
    fake, hurt = team(BACKUP), team(BACKUP)
    let_go(fake, WADE)
    hurt.routes["/players/nfl"][WADE]["injury_status"] = "Out"

    lineup, matchup, alerts = (run(fake, name) for name in ("start-sit", "matchups", "alerts"))
    as_out = run(hurt, "matchups")

    assert f"    {CHANGE}\n" in lineup
    assert "- Replaces Wade Receiver, who has no NFL team.\n" in lineup
    assert "- He has no NFL team.\n" in lineup
    assert f"    {CHANGE}\n" in matchup
    assert "no NFL team" in next(line for line in matchup.splitlines() if "WR  " in line)
    # The chance to win is the one with the same starter listed Out, as set and with the change.
    assert chances(matchup) == chances(as_out)
    assert "with the start/sit changes" in chances(matchup)
    assert "Wade Receiver has no NFL team, so he will not score.\n" in alerts
    assert "You could start: Backup Wideout (WR, KC).\n" in alerts


@pytest.mark.parametrize("status", ["Out", "IR"])
def test_the_reports_say_a_hurt_starter_with_no_nfl_team_has_none(run: Run, status: str) -> None:
    """Having no team keeps him from playing, whatever becomes of his injury (#575)."""
    fake, no_team = team(BACKUP), team(BACKUP)
    for each in (fake, no_team):
        let_go(each, WADE)
    fake.routes["/players/nfl"][WADE]["injury_status"] = status

    lineup, matchup, alerts = (run(fake, name) for name in ("start-sit", "matchups", "alerts"))

    assert "- Replaces Wade Receiver, who has no NFL team.\n" in lineup
    assert "- He has no NFL team.\n" in lineup
    assert row_of(matchup, "Wade Receiver") == [f"[{status}]", "0.0", "no", "NFL", "team"]
    assert "Wade Receiver has no NFL team, so he will not score.\n" in alerts
    assert chances(matchup) == chances(run(no_team, "matchups"))


def test_a_slot_nobody_on_the_bench_fits_is_left_empty(run: Run) -> None:
    fake = team()
    let_go(fake, WADE)

    lineup, matchup, alerts = (run(fake, name) for name in ("start-sit", "matchups", "alerts"))

    taken_out = "Take Wade Receiver (WR) out of WR: nobody available can replace him\n"
    assert taken_out in lineup
    assert "- Nobody available can fill this slot.\n" in lineup
    assert "- Wade Receiver has no NFL team.\n" in lineup
    assert taken_out in matchup
    assert "Nobody on your bench fits this slot." in alerts


def test_a_player_let_go_after_his_game_this_week_stays_in_his_slot(run: Run) -> None:
    """He played on Thursday night, so his slot is locked though he has no team by Friday."""
    fake = team(BACKUP)
    let_go(fake, WADE)
    # The receiver on the bench has yet to play, so only the lock keeps him out.
    fake.routes["/players/nfl"][BACKUP]["team"] = "GB"
    fake.routes[f"{MATCHUPS}/15"][0]["players_points"] = {WADE: 12.5}
    data = with_backup(rival_dataset(thursday_game()))
    # Thursday's game is DAL at KC, and he was with DAL by then.
    thursday = log(15, "DAL", "KC", rec=4.0, rec_yd=85.0)
    data = replace(data, logs={**data.logs, WADE: [*data.logs[WADE], thursday]})

    lineup, matchup = run(fake, "start-sit", data=data), run(fake, "matchups", data=data)

    assert "No changes to make." in lineup
    assert "- His game has started, so this slot is locked.\n" in lineup
    assert "no NFL team" not in lineup
    row = next(line for line in matchup.splitlines() if "Wade Receiver" in line)
    assert row.split()[-2:] == ["12.5", "scored"]


def let_go_after_thursday(points: float) -> tuple[FakeSleeper, Dataset]:
    """The receiver has no team by Friday, and Sleeper has these points for him. nflverse has no
    statistics of Thursday's game yet. The receiver on the bench has yet to play."""
    fake = team(BACKUP)
    let_go(fake, WADE)
    fake.routes["/players/nfl"][BACKUP]["team"] = "GB"
    fake.routes[f"{MATCHUPS}/15"][0]["players_points"] = {WADE: points, BACKUP: 0.0}
    return fake, with_backup(rival_dataset(thursday_game()))


@pytest.mark.parametrize("playoffs", [15, 16])
def test_the_reports_keep_a_starter_let_go_after_his_game_by_sleeper_s_points(
    run: Run, playoffs: int
) -> None:
    """Before nflverse has his statistics, only his points say that he has played (#541), in
    the playoffs and before them."""
    fake, data = let_go_after_thursday(12.5)
    fake.routes[BRACKET] = FINAL
    league_settings(fake, playoff_week_start=playoffs)

    lineup, matchup, alerts, digest = (
        run(fake, name, data=data) for name in ("start-sit", "matchups", "alerts", "digest")
    )

    assert "No changes to make." in lineup
    assert "- He has already played this week, so this slot is locked.\n" in lineup
    assert "no NFL team" not in lineup
    row = next(line for line in matchup.splitlines() if "Wade Receiver" in line)
    assert row.split()[-2:] == ["12.5", "scored"]
    assert "with the start/sit changes" not in chances(matchup)
    assert "and so does one his NFL team let go after his game." in " ".join(matchup.split())
    assert "Wade Receiver" not in alerts
    assert NOTHING_TO_FIX in alerts
    assert "no changes to make" in digest
    assert "alert" not in digest


def sign(fake: FakeSleeper, player_id: str, *, status: str | None = None) -> None:
    """Detroit, whose game is on Sunday, signs a player, and lists him with this injury."""
    fake.routes["/players/nfl"][player_id] |= {"team": "DET", "injury_status": status}


def row_of(out: str, name: str) -> list[str]:
    """The words after a player's name and team in his own row, which one word starts, such as
    his slot."""
    rows = (line.split(f" {name} (") for line in out.splitlines())
    rest = next(row[1] for row in rows if len(row) == 2 and len(row[0].split()) == 1)
    return rest.split(")", 1)[1].split()


@pytest.mark.parametrize("playoffs", [15, 16])
def test_the_reports_keep_a_starter_another_team_signed_after_his_game(
    run: Run, playoffs: int
) -> None:
    """He counts for the points he has, and his new team's game adds nothing (#561)."""
    fake, data = let_go_after_thursday(12.5)
    sign(fake, WADE, status="Questionable")
    fake.routes[BRACKET] = FINAL
    league_settings(fake, playoff_week_start=playoffs)

    lineup, matchup, alerts, digest, exposure = (
        run(fake, name, data=data)
        for name in ("start-sit", "matchups", "alerts", "digest", "exposure")
    )

    assert "No changes to make." in lineup
    assert "- He has already played this week, so this slot is locked.\n" in lineup
    # Neither his new team's game nor a projection for it is shown or counted.
    assert "Projected points: 47.7." in lineup
    assert row_of(lineup, "Wade Receiver") == ["[Questionable]", "locked"]
    assert row_of(matchup, "Wade Receiver") == ["[Questionable]", "12.5", "scored"]
    assert "Wade Receiver" not in alerts
    assert NOTHING_TO_FIX in alerts
    assert "no changes to make" in digest
    assert "alert" not in digest
    # The other starter in Detroit's game rides on it still.
    assert "Tad Ender (TE, DET)" in exposure
    assert "Wade Receiver" not in exposure


def test_a_best_ball_team_shows_no_second_game_for_a_player_signed_after_his_game(
    run: Run,
) -> None:
    fake, data = let_go_after_thursday(12.5)
    sign(fake, WADE)
    league_settings(fake, best_ball=1)

    matchup = run(fake, "matchups", data=data)

    assert row_of(matchup, "Wade Receiver") == ["12.5", "scored"]


def test_a_starter_another_team_signed_with_no_points_counts_for_the_game_to_come(
    run: Run,
) -> None:
    """Points of 0 do not say that he has played, so he is any starter of his new team."""
    fake, data = let_go_after_thursday(0.0)
    sign(fake, WADE, status="Out")

    lineup, matchup, alerts = (
        run(fake, name, data=data) for name in ("start-sit", "matchups", "alerts")
    )

    assert "- Replaces Wade Receiver, who is listed Out.\n" in lineup
    assert row_of(matchup, "Wade Receiver")[-2:] == ["ruled", "out"]
    assert "Wade Receiver is listed Out." in alerts


def test_a_bench_player_another_team_signed_after_his_game_does_not_come_in(run: Run) -> None:
    fake, data = let_go_after_thursday(0.0)
    sign(fake, WADE, status="Out")
    fake.routes["/players/nfl"][BACKUP]["team"] = "DET"
    fake.routes[f"{MATCHUPS}/15"][0]["players_points"] = {BACKUP: 7.5}
    league_settings(fake, playoff_week_start=16)
    fake.routes[BRACKET] = FINAL

    lineup, matchup, alerts = (
        run(fake, name, data=data) for name in ("start-sit", "matchups", "alerts")
    )

    for out in (lineup, matchup):
        taken_out = "Take Wade Receiver (WR, DET) [Out] out of WR: nobody available can replace"
        assert taken_out in out
    assert "He is locked, because he has already played this week.\n" in lineup
    assert "Nobody on your bench who fits this slot can play" in alerts


def test_his_statistics_say_that_he_had_played_once_his_new_team_s_game_is_on(
    run: Run, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Sleeper's points may then be from either game, so until nflverse has Thursday's he counts
    as any starter in the second."""
    fake, data = let_go_after_thursday(12.5)
    sign(fake, WADE)
    # An hour into Detroit's game, with one still to come on Monday night.
    monkeypatch.setattr(cli, "current_time", lambda: datetime(2026, 12, 20, 19, tzinfo=UTC))
    monday = datetime(2026, 12, 22, 1, 15, tzinfo=UTC)
    games = [
        replace(game, kickoff=monday) if (game.week, game.home) == (15, "MIA") else game
        for game in data.schedule.games
    ]
    before = replace(data, schedule=Schedule(games))
    thursday = log(15, "DAL", "KC", rec=4.0, rec_yd=85.0)
    after = replace(before, logs={**data.logs, WADE: [*data.logs[WADE], thursday]})

    early, late = (run(fake, "matchups", data=data) for data in (before, after))
    lineup = run(fake, "start-sit", data=after)

    assert row_of(early, "Wade Receiver")[-5:] == ["12.5", "so", "far,", "game", "on"]
    # His game was Dallas's, at Kansas City.
    assert row_of(late, "Wade Receiver") == ["@KC", "12.5", "scored"]
    assert row_of(lineup, "Wade Receiver") == ["@KC", "17.2", "0.9", "locked"]


def test_a_starter_with_no_nfl_team_and_no_points_is_flagged_after_the_first_game(
    run: Run,
) -> None:
    """He may have played and scored nothing, so the alert does not say that he will not score."""
    fake, data = let_go_after_thursday(0.0)

    lineup, matchup, alerts = (
        run(fake, name, data=data) for name in ("start-sit", "matchups", "alerts")
    )

    assert "- Replaces Wade Receiver, who has no NFL team.\n" in lineup
    row = next(line for line in matchup.splitlines() if "WR  " in line)
    assert "Wade Receiver (WR)" in row
    assert row.split()[-4:] == ["0.0", "no", "NFL", "team"]
    assert (
        "Wade Receiver has no NFL team, so he will not score unless he has already played "
        "this week.\n"
    ) in alerts
    assert "You could start: Backup Wideout (WR, GB).\n" in alerts


def test_the_points_of_an_opponent_s_starter_let_go_after_his_game_count(run: Run) -> None:
    fake, data = team(), with_backup(rival_dataset(thursday_game()))
    let_go(fake, "203")
    fake.routes[f"{MATCHUPS}/15"][1]["players_points"] = {"203": 21.3}

    matchup = run(fake, "matchups", data=data)

    row = next(line for line in matchup.splitlines() if "Rival Wideout" in line)
    assert row.split()[-2:] == ["21.3", "scored"]


def reads(run: Run, fake: FakeSleeper, data: Dataset, *argv: str) -> int:
    """How often a command reads the week's points, one request to Sleeper each time."""
    fake.requests.clear()
    run(fake, *argv, data=data)
    return fake.requests.count(f"{MATCHUPS}/15")


@pytest.mark.parametrize(
    ("moves", "logged", "thursday", "count"),
    [
        # Everybody plays for the team of his last game.
        ({}, True, True, 0),
        # A starter with no team may have played for the one that let him go, and one with a new
        # team for the last one, as may a player on the bench who could come in.
        ({WADE: None}, True, True, 1),
        ({WADE: "DET"}, True, True, 1),
        ({BACKUP: "DET"}, True, True, 1),
        # One on the bench with no team cannot come in, whether or not he has played.
        ({BACKUP: None}, True, True, 0),
        # Dallas played on Thursday, so his points may be from its game.
        ({WADE: "DAL"}, True, True, 0),
        # With every game on Sunday nobody has played.
        ({WADE: None}, True, False, 0),
        ({WADE: "DET"}, True, False, 0),
        # nflverse may know of no game of his: only one with no team is looked up then.
        ({WADE: None}, False, True, 1),
        ({WADE: "DET"}, False, True, 0),
    ],
)
def test_start_sit_reads_the_week_s_points_only_for_a_player_who_may_have_played(
    run: Run, moves: dict[str, str | None], logged: bool, thursday: bool, count: int
) -> None:
    """They are one more request to Sleeper, so a lineup that does not need them makes none."""
    fake = team(BACKUP)
    # In the playoffs they are read for every team, to see whether it has a game.
    league_settings(fake, playoff_week_start=16)
    for player_id, signed in moves.items():
        fake.routes["/players/nfl"][player_id]["team"] = signed
    data = with_backup(rival_dataset(thursday_game() if thursday else None))
    if not logged:
        data = replace(data, logs={key: logs for key, logs in data.logs.items() if key != WADE})

    found = reads(run, fake, data, "start-sit")

    assert found == count


def test_start_sit_goes_on_without_the_week_s_points_when_sleeper_does_not_give_them(
    run: Run, caplog: pytest.LogCaptureFixture
) -> None:
    fake, data = let_go_after_thursday(12.5)
    league_settings(fake, playoff_week_start=16)
    del fake.routes[f"{MATCHUPS}/15"]

    lineup = run(fake, "start-sit", data=data)

    # As before they are known, and as for one who has not played.
    assert "- Replaces Wade Receiver, who has no NFL team.\n" in lineup
    assert "Could not read the week's matchups from Sleeper" in caplog.text


def regular_season(
    gone: str, points: float, mine: Sequence[str] = (), theirs: Sequence[str] = ()
) -> tuple[FakeSleeper, Dataset]:
    """As `let_go_after_thursday`, for the player `gone`, in a league that plays on to week 17
    and has yet to reach its playoffs, with these players on your bench and the rival's."""
    fake = team(*mine)
    # Each plays on Sunday, for the team of his last game, so neither may have played already.
    for player_id in (BACKUP, HURT):
        fake.routes["/players/nfl"][player_id]["team"] = "GB"
    let_go(fake, gone)
    for side, bench in zip(fake.routes[f"{MATCHUPS}/15"], (mine, theirs), strict=True):
        held = (*side["starters"], *bench)
        side["players_points"] = {gone: points} if gone in held else {}
    fake.routes[f"/league/{LEAGUE_ID}/rosters"][1]["players"] = [*RIVAL_STARTERS, *theirs]
    fake.routes[BRACKET] = FINAL
    league_settings(fake, playoff_week_start=16)
    data = with_backup(rival_dataset(thursday_game()))
    later = [
        replace(game, week=week, kickoff=game.kickoff + timedelta(weeks=week - 15))
        for week in (16, 17)
        for game in data.schedule.games
        if game.week == 15 and game.kickoff is not None
    ]
    at_home = {
        player_id: [*data.logs[player_id][:-1], replace(data.logs[player_id][-1], team="GB")]
        for player_id in (BACKUP, HURT)
    }
    schedule = Schedule([*data.schedule.games, *later])
    return fake, replace(data, logs={**data.logs, **at_home}, schedule=schedule)


def test_a_pickup_does_not_fill_the_slot_of_a_starter_let_go_after_his_game(run: Run) -> None:
    """His slot is used this week (#558), and open from the next one on."""
    (played, data), (idle, _) = regular_season(WADE, 12.5), regular_season(WADE, 0.0)

    locked, left_open = (run(fake, "waivers", data=data) for fake in (played, idle))

    assert "- Week 15: starts at WR for a projected" in left_open
    assert "- Week 15: " not in locked
    for out in (locked, left_open):
        assert "- Week 16: starts at WR for a projected" in out


def test_moves_leave_the_slot_of_a_starter_another_team_signed_after_his_game(run: Run) -> None:
    """His new team lists him as Out, so only the lock keeps somebody else out of his slot this
    week (#561). He plays again from the next one."""
    (played, data), (idle, _) = (regular_season(WADE, p, [HURT], [BACKUP]) for p in (12.5, 0.0))
    for fake in (played, idle):
        sign(fake, WADE, status="Out")
    offer = ("trade", "--give", HURT, "--get", BACKUP)

    locked, left_open = (run(fake, "waivers", data=data) for fake in (played, idle))
    kept, filled = (side_of(run(fake, *offer, data=data), "you") for fake in (played, idle))

    assert "- Week 15: starts at WR for a projected" in left_open
    assert "- Week 15: " not in locked
    assert "- Week 15: +8.5. In: Backup Wideout (WR, GB).\n" in filled
    assert "- Week 15: no change to your lineup.\n" in kept


def test_a_trade_gives_a_player_another_team_signed_after_his_game_the_value_values_does(
    run: Run,
) -> None:
    """This week counts nothing in either, since he has played in it."""
    fake, data = regular_season(WADE, 12.5, theirs=[BACKUP])
    sign(fake, WADE)

    values = run(fake, "values", data=data)
    trade = run(fake, "trade", "--give", WADE, "--get", BACKUP, data=data)

    assert "counted over weeks 16 to 17, because a player in it has played in week 15" in trade
    value = row_of(values, "Wade Receiver")[1]
    assert float(value) > 0
    assert row_of(trade, "Wade Receiver") == [value]


@pytest.mark.parametrize(("points", "plays"), [(12.5, "2"), (0.0, "3")])
def test_the_values_leave_out_this_week_for_one_on_another_team_too(
    run: Run, points: float, plays: str
) -> None:
    fake, data = regular_season(BACKUP, points, theirs=[BACKUP])
    sign(fake, BACKUP)

    values = run(fake, "values", data=data)

    assert row_of(values, "Backup Wideout")[-5:] == [plays, "wk", "on", "another", "team"]


def test_the_values_leave_out_this_week_for_a_player_signed_after_his_game(run: Run) -> None:
    """As they do for everybody else who has played in it, also once nflverse has his statistics."""
    fake, data = regular_season(WADE, 12.5)
    sign(fake, WADE)
    thursday = log(15, "DAL", "KC", rec=4.0, rec_yd=85.0)
    after = replace(data, logs={**data.logs, WADE: [*data.logs[WADE], thursday]})

    early, late = (run(fake, "values", data=found) for found in (data, after))

    for values in (early, late):
        assert row_of(values, "Wade Receiver")[-3:] == ["2", "wk", "yours"]
        assert row_of(values, "Rush Carrier")[-3:] == ["2", "wk", "yours"]
        assert row_of(values, "Tad Ender")[-3:] == ["3", "wk", "yours"]


def test_the_values_read_the_week_s_points_only_for_a_player_signed_since_his_last_game(
    run: Run,
) -> None:
    """Nobody else can have played for another team. One with no team has no value, so his are
    not worth asking for."""
    signed, data = regular_season(WADE, 0.0)
    sign(signed, WADE)
    with_no_team, _ = regular_season(WADE, 0.0)
    games = [game for game in data.schedule.games if game.kickoff != THURSDAY_NIGHT]
    before_the_games = replace(data, schedule=Schedule(games))

    asked = ((signed, data), (with_no_team, data), (signed, before_the_games))
    counts = [reads(run, fake, dataset, "values") for fake, dataset in asked]

    assert counts == [1, 0, 0]


def side_of(out: str, name: str) -> str:
    """The weeks a trade counts for one of its teams, as the report lists them."""
    lines = out.split(f"  For {name}: ")[1].splitlines()[1:]
    return "\n".join(itertools.takewhile(lambda line: line.startswith("    - "), lines))


@pytest.mark.parametrize(
    ("gone", "mine", "theirs", "give", "get", "name", "locked_out"),
    [
        (WADE, [HURT], [BACKUP], HURT, BACKUP, "you", "no change to your lineup."),
        # He starts at FLEX, for a tight end projected for less.
        (
            "203",
            [BACKUP],
            [HURT],
            BACKUP,
            HURT,
            "Rival Manager",
            "+0.7. In: Backup Wideout (WR, GB). Out: Rival Tight (TE, GB).",
        ),
    ],
    ids=["yours", "theirs"],
)
def test_a_player_in_a_trade_does_not_fill_the_slot_of_a_starter_let_go_after_his_game(  # noqa: PLR0913, PLR0917 - the two teams' parts
    run: Run,
    gone: str,
    mine: list[str],
    theirs: list[str],
    give: str,
    get: str,
    name: str,
    locked_out: str,
) -> None:
    (played, data), (idle, _) = (
        regular_season(gone, points, mine, theirs) for points in (12.5, 0.0)
    )
    offer = ("trade", "--give", give, "--get", get)

    locked, left_open = (side_of(run(fake, *offer, data=data), name) for fake in (played, idle))

    starts = "+8.5. In: Backup Wideout (WR, GB).\n"
    assert f"- Week 15: {starts}" in left_open
    assert f"- Week 15: {locked_out}\n" in locked
    for out in (locked, left_open):
        assert f"- Week 16: {starts}" in out


@pytest.mark.parametrize(("give", "get"), [(BACKUP, HURT), (HURT, BACKUP)])
def test_a_trade_of_a_bench_player_let_go_after_his_game_counts_from_the_next_week(
    run: Run, give: str, get: str
) -> None:
    """As a trade with any other player in it who has played this week."""
    fake, data = regular_season(BACKUP, 12.5, [give], [get])

    out = run(fake, "trade", "--give", give, "--get", get, data=data)

    assert "counted over weeks 16 to 17, because a player in it has played in week 15" in out


# Tad Ender, a starter, and the receiver both have a game to come.
OFFER = ("trade", "--give", "Tad Ender", "--get", BACKUP)


@pytest.mark.parametrize("argv", [("waivers",), OFFER], ids=["waivers", "trade"])
def test_moves_read_the_week_s_points_only_for_a_starter_who_may_have_played(
    run: Run, argv: tuple[str, ...]
) -> None:
    (needed, data), (everyone_plays, _) = (
        regular_season(gone, 0.0, [HURT], [BACKUP]) for gone in (WADE, "110")
    )
    before_the_games = replace(
        data,
        schedule=Schedule([game for game in data.schedule.games if game.kickoff != THURSDAY_NIGHT]),
    )
    fakes = [(needed, data), (everyone_plays, data), (needed, before_the_games)]

    counts = [reads(run, fake, dataset, *argv) for fake, dataset in fakes]

    assert counts == [1, 0, 0]


@pytest.mark.parametrize("argv", [("waivers",), OFFER], ids=["waivers", "trade"])
def test_moves_go_on_without_the_week_s_points_when_sleeper_does_not_give_them(
    run: Run, caplog: pytest.LogCaptureFixture, argv: tuple[str, ...]
) -> None:
    fake, data = regular_season(WADE, 12.5, theirs=[BACKUP])
    del fake.routes[f"{MATCHUPS}/15"]

    out = run(fake, *argv, data=data)

    # As before they are known, and as for one who has not played.
    assert "- Week 15: " in out
    assert "Could not read the week's matchups from Sleeper" in caplog.text


def test_a_later_playoff_week_s_lineups_leave_out_a_starter_with_no_nfl_team() -> None:
    """In a final over two weeks, the second week counts the lineups each team would set."""
    fake = team(BACKUP)
    league_settings(fake, playoff_round_type=TWO_WEEK_FINAL)
    fake.routes[f"/league/{LEAGUE_ID}/winners_bracket"] = [{"r": 1, "m": 1, "t1": 1, "t2": 2}]
    fake.routes[f"{MATCHUPS}/16"] = fake.routes[f"{MATCHUPS}/15"]
    # The rival's receiver goes too, and nobody on its bench can take his place.
    for player_id in (WADE, "203"):
        let_go(fake, player_id)
    with fake.client() as client:
        user, _, leagues = fetch_leagues(client, "test_manager")
        entry = fetch_lineups(client, user, leagues[:1])[0]
        projector = Projector(with_backup(later_weeks()))
        context = Week(client, user, projector, client.players(), 2026, 15, FRIDAY)
        outlook = team_matchup(context, entry).outlook

    assert outlook is not None
    assert outlook.other is not None

    def receiver(side: Side) -> str | None:
        found = next(each.player for each in side.entries if each.slot == "WR")
        return found.name if found else None

    assert receiver(outlook.mine) == "Wade Receiver"
    assert receiver(outlook.other.mine) == "Backup Wideout"
    assert receiver(outlook.opponent) == "Rival Wideout"
    assert receiver(outlook.other.opponent) is None
