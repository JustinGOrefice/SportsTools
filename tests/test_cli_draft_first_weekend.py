"""`sportstools draft` between a season's first kickoff and each NFL team's first game (#612). The
league's values rest on games, so until then a rookie, or a player who missed the season before,
is ranked among the others by the forecast. Nothing here is real league data."""

import re
from collections.abc import Callable, Mapping
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from sportstools import cli
from sportstools.cli import main
from sportstools.config import Settings
from sportstools.draft.report import (
    FORECAST_LINE,
    NO_GAME_NOTE,
    UNKNOWN_PICKS_NOTE,
    UNPLAYED_NOTE,
)
from sportstools.projections.history import PastSeasons
from sportstools.projections.models import Dataset, GameLog, Placement, Schedule
from sportstools.projections.sources import BASELINE
from tests.draft.builders import (
    DRAFT_ID,
    THURSDAY,
    a_rookie,
    first_weekend,
    past_first_weekend,
    pick_json,
)
from tests.fakes import FakeSleeper, log
from tests.offseason import FIRST_GAME_2027, LEAGUES_2027, PAIRS, WEEK_1_2027, says

HOUR, DAY = timedelta(hours=1), timedelta(days=1)
FRIDAY = THURSDAY + 20 * HOUR
# After the last game of week 1, and the Wednesday after it, when Sleeper has moved on.
MONDAY = FIRST_GAME_2027 + DAY
WEDNESDAY = FIRST_GAME_2027 + 3 * DAY

ANN = "Ann Sample (RB, SEA) [rookie, NFL pick 1]"
BEN = "Ben Example (WR, DET) [rookie, NFL pick 12]"
CAL = "Cal Sample (WR, GB) [forecast]"
# One of whom nothing says when he came into the NFL, with no game either.
NEW = "New Signing (RB, KC) [forecast]"
UNPLAYED = (ANN, BEN, CAL, NEW)
# Two rookies whose NFL teams play on the Thursday.
DEE, EVE = "Dee Played (WR, MIA)", "Eve Waiting (WR, BUF)"

type Run = Callable[..., str]


@pytest.fixture
def loaded() -> list[int]:
    """The seasons the earlier ones were read for."""
    return []


@pytest.fixture
def run(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    loaded: list[int],
) -> Run:
    settings = Settings(
        sleeper_username="test_manager", cache_dir=tmp_path / "cache", projection_source=BASELINE
    )

    def load(season: int, *_: object) -> PastSeasons:
        loaded.append(season)
        return past_first_weekend(season)

    monkeypatch.setattr(cli, "load_past_seasons", load)

    def _run(fake: FakeSleeper, data: Dataset, now: datetime, command: str = "draft") -> str:
        monkeypatch.setattr(cli, "current_time", lambda: now)
        argv = [command, "--top", "50"]
        assert main(argv, settings=settings, client=fake.client(), dataset=data) == 0
        return capsys.readouterr().out

    return _run


def best(out: str) -> dict[str, list[str]]:
    """Each player listed, the best first, with his figures."""
    rows = re.findall(r"^ +\d+\. (.+?) {2,}(\S.*)$", out, re.MULTILINE)
    return {name: re.sub(r"(\d) wk", r"\1wk", figures).split() for name, figures in rows}


def played(data: Dataset, *teams: str, of: Mapping[str, str] | None = None) -> Dataset:
    """The dataset once the statistics of `teams`' games of 2027's week 1 are out: each player
    who has games behind him played in his, and so did the players `of` names, by id, with their
    teams."""
    games = [
        replace(game, played=True)
        if (game.season, game.week) == (2027, 1) and game.home in teams
        else game
        for game in data.schedule.games
    ]
    logs: dict[str, tuple[GameLog, ...]] = {
        player_id: (*found, log(1, found[-1].team, "NYJ", season=2027, rec=5.0, rec_yd=60.0))
        if found[-1].team in teams
        else tuple(found)
        for player_id, found in data.logs.items()
    }
    first = {
        player_id: (log(1, team, "NYJ", season=2027, rec=5.0, rec_yd=60.0),)
        for player_id, team in (of or {}).items()
    }
    return replace(
        data,
        logs=logs | first,
        positions={**data.positions, **dict.fromkeys(first, "WR")},
        schedule=Schedule(games),
    )


def test_the_best_player_stays_on_the_board_past_the_first_kickoff(run: Run) -> None:
    fake, data = first_weekend()

    before = best(run(fake, data, THURSDAY - HOUR))
    out = run(fake, data, FRIDAY)

    assert next(iter(before)) == ANN
    after = best(out)
    assert set(UNPLAYED) < set(after)
    # His forecast is 14.4 points a game his team plays. Of those, running backs of his age
    # play 83.7%, so it is 17.2 in a game he plays.
    assert after[ANN] == ["275.1", "+275.1", "16wk", "+275.1"]
    assert list(after).index(ANN) == 1
    assert "Not ranked" not in out


def test_nobody_else_s_figures_change(run: Run) -> None:
    """They are those `values` shows, and it has none of the players who have yet to play."""
    fake, data = first_weekend()

    board = best(run(fake, data, FRIDAY))
    values = {
        name: figures[:3] for name, figures in best(run(fake, data, FRIDAY, "values")).items()
    }

    others = {name: figures[:3] for name, figures in board.items() if name not in UNPLAYED}
    assert others == values
    assert len(values) == 12


def cut_each_week(fake: FakeSleeper, teams: Mapping[int, list[str]]) -> None:
    """Make the league one that cuts a team each week, with the starters of `teams`, by roster
    id. The first is yours."""
    (league,) = fake.routes[LEAGUES_2027]
    league |= {"total_rosters": len(teams), "settings": {"type": 3, "playoff_week_start": 0}}
    path = f"/league/{league['league_id']}"
    mine, _ = fake.routes[f"{path}/rosters"]
    fake.routes[f"{path}/rosters"] = [
        mine
        | {"roster_id": number, "owner_id": mine["owner_id"] if number == 1 else str(number)}
        | {"players": players, "starters": players}
        for number, players in teams.items()
    ]
    fake.routes[f"{path}/matchups/1"] = [
        {"roster_id": number, "matchup_id": number, "starters": players, "players": players}
        for number, players in teams.items()
    ]


def test_nobody_else_s_figures_change_where_a_team_is_cut_each_week(run: Run) -> None:
    """Each week after the first counts at the chance your team is still in then, which goes by
    the projections of its starters. Ann Sample starts for you, and has none."""
    fake, data = first_weekend()
    cut_each_week(
        fake, {1: ["901", "103"], 2: ["105", "102"], 3: ["205", "201"], 4: ["204", "108"]}
    )

    out, values = (run(fake, data, FRIDAY, command) for command in ("draft", "values"))

    (weighted,) = re.findall(r"^  This league cuts the lowest score .*$", out, re.MULTILINE)
    assert weighted in values
    assert ": 4% in week 2 and 2% in week 3. " in weighted
    found, usual = best(out), best(values)
    others = {name: figures[:3] for name, figures in found.items() if name not in UNPLAYED}
    assert others == {name: usual[name][:3] for name in others}
    # Ben Example's weeks count at the same chances, and he is expected to score 11.6 in each.
    assert float(found[BEN][0]) == pytest.approx(11.6 * 1.06, abs=0.2)


def test_the_board_says_whose_figures_are_the_forecast_s(run: Run) -> None:
    fake, data = first_weekend()
    a_rookie(fake, "904", full_name="Un Listed")

    out = run(fake, data, FRIDAY)
    assert f"\n  {FORECAST_LINE}\n" in out
    assert " Un Listed (WR, KC) [rookie, NFL pick not known] " in out
    # The names with a mark are longer, and the figures stand under one another all the same.
    assert len({len(row) for row in re.findall(r"^ +\d+\. .*$", out, re.MULTILINE)}) == 1
    for note in (UNPLAYED_NOTE, UNKNOWN_PICKS_NOTE):
        assert note in out
    assert NO_GAME_NOTE not in out

    for other in (run(fake, data, THURSDAY - HOUR), run(fake, data, FRIDAY, "values")):
        for said in (FORECAST_LINE, UNPLAYED_NOTE):
            assert said not in other


def test_the_forecast_holds_until_his_team_s_first_game_is_in_the_statistics(run: Run) -> None:
    fake, data = first_weekend()
    a_rookie(fake, "905", full_name="Dee Played", team="MIA")
    a_rookie(fake, "906", full_name="Eve Waiting", team="BUF")

    night = best(run(fake, data, FRIDAY))
    # Week 1 no longer counts for them, and does for those who play on the Sunday.
    weeks = [night[f"{name} [rookie, NFL pick not known]"][2] for name in (DEE, EVE)]
    assert (*weeks, night[ANN][2]) == ("15wk", "15wk", "16wk")

    out = run(fake, played(data, "MIA", "BUF", of={"905": "MIA"}), FRIDAY)
    friday = best(out)
    assert friday[DEE][2] == "15wk"
    assert EVE not in out
    assert friday[ANN] == night[ANN]
    assert "      Not ranked: 1 rookie who has yet to play, with no value.\n" in out
    assert NO_GAME_NOTE in out


def test_on_monday_only_those_whose_teams_play_that_night_go_by_it(run: Run) -> None:
    fake, data = first_weekend()
    data = played(data, *(team for pair in PAIRS[1:] for team in pair))
    monday_night = MONDAY + 7 * HOUR
    games = [
        replace(game, kickoff=monday_night)
        if (game.season, game.week, game.home) == (2027, 1, "KC")
        else game
        for game in data.schedule.games
    ]

    out = run(fake, replace(data, schedule=Schedule(games)), MONDAY)

    assert [name for name in best(out) if name in UNPLAYED] == [NEW]
    assert "      Not ranked: 2 rookies who have yet to play, with no value.\n" in out
    assert (
        "      Not ranked: 1 veteran with no game in this season's statistics or last season's, "
        "so with no value.\n"
    ) in out


def test_a_veteran_the_forecast_leaves_out_too_is_counted(run: Run) -> None:
    """He came into the NFL years ago, has played in none of the last three seasons and is on no
    depth chart. So is a lineman, whom no lineup starts."""
    fake, data = first_weekend()
    a_rookie(fake, "907", full_name="Long Gone", years_exp=9)
    a_rookie(fake, "908", full_name="Block Ahead", position="OT", years_exp=9)

    before, friday = (run(fake, data, now) for now in (THURSDAY - HOUR, FRIDAY))

    assert "Not ranked" not in before
    assert (
        "      Not ranked: 1 veteran with no game in this season's statistics or last season's, "
        "so with no value.\n"
    ) in friday
    assert "Long Gone" not in before + friday


def test_a_veteran_with_no_week_to_play_is_not_said_to_have_no_game(run: Run) -> None:
    """Two teams are left, so week 1 alone counts, and Hurt Runner's has no game in it. He has
    no value there, and played last season."""
    fake, data = first_weekend()
    cut_each_week(fake, {1: ["101", "103"], 2: ["105", "102"]})
    games = [
        game
        for game in data.schedule.games
        if (game.season, game.week, game.home) != (2027, 1, "SEA")
    ]

    out = run(fake, replace(data, schedule=Schedule(games)), FRIDAY)

    assert "  Values for week 1, with the 2 teams left.\n" in out
    assert "Hurt Runner" not in out
    assert re.findall("Not ranked: .*", out) == [
        "Not ranked: 1 rookie who has yet to play, with no value."
    ]


def test_after_week_1_nobody_goes_by_it_and_nothing_is_read_for_it(
    run: Run, loaded: list[int]
) -> None:
    fake, data = first_weekend()
    says(fake, WEEK_1_2027 | {"week": 2})
    week_1_over = played(data, *(team for pair in PAIRS for team in pair))

    out = run(fake, week_1_over, WEDNESDAY)

    assert not set(UNPLAYED) & set(best(out))
    assert FORECAST_LINE not in out
    assert loaded == []


def test_a_team_with_no_game_in_week_1_keeps_its_rookie_on_the_board(
    run: Run, loaded: list[int]
) -> None:
    """As in 2017, when a hurricane put a game of week 1 off to November."""
    fake, data = first_weekend()
    says(fake, WEEK_1_2027 | {"week": 2})
    games = [
        game
        for game in data.schedule.games
        if (game.season, game.week, game.home) != (2027, 1, "SEA")
    ]
    data = played(replace(data, schedule=Schedule(games)), *(t for pair in PAIRS[:3] for t in pair))

    found = best(run(fake, data, WEDNESDAY))

    assert [name for name in found if name in UNPLAYED] == [ANN]
    assert found[ANN][2] == "15wk"
    assert loaded == [2027]


@pytest.mark.parametrize(
    ("status", "weeks"), [("Out", "15wk"), ("Doubtful", "15wk"), ("IR", "0wk"), ("PUP", "0wk")]
)
def test_a_player_ruled_out_loses_the_weeks_he_misses(run: Run, status: str, weeks: str) -> None:
    """And none of his points a game, as anybody else."""
    fake, data = first_weekend()
    fake.routes["/players/nfl"]["901"]["injury_status"] = status

    found = best(run(fake, data, FRIDAY))

    hurt = f"Ann Sample (RB, SEA) [{status}] [rookie, NFL pick 1]"
    points = {"15wk": 275.1 * 15 / 16, "0wk": 0.0}[weeks]
    assert found[hurt][2] == weeks
    assert float(found[hurt][0]) == pytest.approx(points, abs=0.1)


def test_a_player_on_injured_reserve_counts_from_the_week_he_may_return(run: Run) -> None:
    fake, data = first_weekend()
    fake.routes["/players/nfl"]["901"]["injury_status"] = "IR"
    data = replace(data, reserve={"901": Placement(2027, 1)})

    found = best(run(fake, data, FRIDAY))

    (name,) = (name for name in found if name.startswith("Ann Sample"))
    assert re.fullmatch(
        r"Ann Sample \(RB, SEA\) \[IR, week 5: \d\d%\] \[rookie, NFL pick 1\]", name
    )
    assert found[name][2] == "12wk"


def test_a_dynasty_league_carries_him_forward_as_it_does_the_others(run: Run) -> None:
    fake, data = first_weekend(dynasty=True)

    out = run(fake, data, FRIDAY)

    points, value, plays, seasons, later, total, _ = best(out)[ANN]
    assert (points, value, plays) == ("292.3", "+292.3", "17wk")
    # As long as any running back of his age is expected to play.
    assert seasons == best(out)["Rush Carrier (RB, DAL)"][3]
    assert float(later) > float(value)
    assert float(total) == pytest.approx(float(value) + float(later), abs=0.11)


def test_a_rookie_on_your_team_counts_in_what_others_add(run: Run) -> None:
    """Two running backs start, and nobody's place is filled: the owner takes Ann Sample."""
    fake, data = first_weekend()
    alone = best(run(fake, data, FRIDAY))["Spare Back (RB, GB)"]
    backs = ("901", "102", "205", "204", "201")
    fake.routes[f"/draft/{DRAFT_ID}/picks"] = [
        pick_json(number, player_id, 1) for number, player_id in enumerate(backs, start=1)
    ]

    after = best(run(fake, data, FRIDAY))["Spare Back (RB, GB)"]

    assert after[:3] == alone[:3]
    assert float(after[3]) < float(alone[3])


def test_sleeper_is_asked_for_nothing_more(run: Run) -> None:
    fake, data = first_weekend()
    run(fake, data, FRIDAY)
    asked = fake.requests.copy()
    fake.requests.clear()
    for player_id in ("901", "902", "903", "205"):
        del fake.routes["/players/nfl"][player_id]

    run(fake, data, FRIDAY)

    assert fake.requests == asked
