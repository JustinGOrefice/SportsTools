"""`waivers`, `values` and `trade` in a league that cuts the lowest score each week, where each
week after the next cut's counts at the chance your team, or in a trade each team, is still in
then. Against the fake Sleeper and synthetic data: nothing here is real league data.

The made-up league is `test_cli_last_team`'s: four teams left for week 15, the week Sleeper says
it is, with the last two playing in week 17. Your lineup as set has the lowest projection of
the four, so your team's chance to still be in is 7% in weeks 16 and 17.
"""

from collections.abc import Callable, Iterable, Mapping
from datetime import timedelta
from pathlib import Path

import pytest

from sportstools import cli, weekly
from sportstools.cli import main
from sportstools.config import Settings
from sportstools.lineup.guillotine import BEST_BALL_LATER
from sportstools.lineup.report import html_prose
from sportstools.lineup.survival import Survival
from sportstools.projections.models import Dataset
from sportstools.projections.outlook import PlayerOutlook, Projector
from sportstools.projections.sources import BASELINE
from sportstools.sleeper.models import League, Player, Roster
from sportstools.waivers.report import NO_MOVE, league_note
from tests.api.builders import (
    ReviewRecorder,
    leagues_path,
    make_client,
    make_engine,
    make_settings,
)
from tests.draft.builders import with_draft
from tests.fakes import (
    LEAGUE_ID,
    USER_ID,
    FakeSleeper,
    log,
    roster_json,
    set_week,
    standard_sleeper,
)
from tests.offseason import let_go
from tests.review.trade_builders import trade_json, trade_weeks, transactions_path
from tests.test_cli_last_team import last_team_dataset
from tests.test_cli_matchups import (
    FRIDAY,
    RIVAL_STARTERS,
    SUNDAY_NIGHT,
    rival_dataset,
    thursday_game,
    with_rival,
)
from tests.test_cli_survival import ROSTERS, WEEK_15, cutting_league, survival_dataset

WEIGHTS_LINE = (
    "This league cuts the lowest score each week, so each week after week 15 counts at the "
    "chance your team is still in then: 7% in weeks 16 and 17."
)
SPARE = "Spare Runner (RB, KC)"
# In place of it where Sleeper does not give the week's matchups.
UNREAD_LINE = (
    "This league cuts the lowest score each week, but Sleeper did not give week 15's lineups and "
    "points, so the chance that a team is still in after it is not known, and each week after it "
    "counts in full."
)


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    # The figures these tests check were worked out with the baseline's projections.
    return Settings(
        sleeper_username="test_manager", cache_dir=tmp_path / "cache", projection_source=BASELINE
    )


@pytest.fixture(autouse=True)
def friday(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cli, "current_time", lambda: FRIDAY)


def made_up(player_id: str, name: str, team: str | None) -> dict[str, object]:
    first, last = name.split()
    return {
        "player_id": player_id,
        "first_name": first,
        "last_name": last,
        "full_name": name,
        "position": "RB",
        "fantasy_positions": ["RB"],
        "team": team,
        "injury_status": None,
    }


def with_spare_runner(fake: FakeSleeper) -> FakeSleeper:
    """A made-up running back nobody in the league has, who would start for you."""
    fake.routes["/players/nfl"]["601"] = made_up("601", "Spare Runner", "KC")
    return fake


def spare_dataset() -> Dataset:
    """`last_team_dataset`, with the spare running back's made-up past."""
    found = last_team_dataset()
    logs = dict(found.logs)
    logs["601"] = [
        log(week, "KC", "DAL", rush_yd=80.0, rush_td=0.6, rec=3.0, rec_yd=25.0)
        for week in range(1, 15)
    ]
    return Dataset(logs, {**found.positions, "601": "RB"}, found.schedule)


def run(fake: FakeSleeper, settings: Settings, *argv: str, dataset: Dataset | None = None) -> int:
    """A command, with the spare running back's past unless another `dataset` is given."""
    return main(
        [*argv, "--league", LEAGUE_ID],
        settings=settings,
        client=fake.client(),
        dataset=dataset or spare_dataset(),
    )


def section(out: str) -> list[str]:
    """The league's part of the report, from its title to the blank line after it."""
    lines = out.splitlines()
    start = next(index for index, line in enumerate(lines) if line.startswith("Synthetic League"))
    return lines[start : lines.index("", start)]


def test_waiver_targets_count_each_week_after_the_next_cut_at_your_team_s_chance(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = with_spare_runner(cutting_league(standard_sleeper()))

    assert run(fake, settings, "waivers") == 0

    starts = "starts at RB for a projected 5.4 points, and Rush Carrier leaves your lineup (+0.4)."
    counted = " At the 7% chance your team is still in then, it counts +0.0."
    # Week 15 counts in full, as every team left plays it, and each week after it at 7%: the
    # +0.4 of each later week counts +0.03, and the total is 0.4 + 0.03 + 0.03, with the 0.1
    # of cover.
    assert section(capsys.readouterr().out)[1:] == [
        "  Waiver targets for weeks 15 to 17",
        f"    1. Add {SPARE}: +0.6 points, 82% to add points",
        "         - Suggested bid: $2 of the $63 you have left.",
        f"         - Week 15: {starts}",
        f"         - Week 16: {starts}{counted}",
        f"         - Week 17: {starts}{counted}",
        "         - You have an open roster spot, so nobody has to be dropped.",
        (
            "         - Cover for injuries (+0.1): with this move your bench saves 0.1 points more "
            "over these weeks when a starter misses a game after this week, at the chance that "
            "one does: 6% in week 16, rising to 9% by week 17. Each week counts at the chance "
            "your team is still in then. The total counts it."
        ),
        f"  {WEIGHTS_LINE}",
    ]


def test_the_waivers_page_says_how_the_weeks_after_the_next_cut_count(
    settings: Settings, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = with_spare_runner(cutting_league(standard_sleeper()))
    target = tmp_path / "week15.html"

    assert run(fake, settings, "waivers", "--html", str(target)) == 0

    capsys.readouterr()
    page = target.read_text(encoding="utf-8")
    assert f'<p class="soft">{html_prose(WEIGHTS_LINE)}</p>' in page
    assert html_prose("At the 7% chance your team is still in then, it counts +0.0.") in page


def test_values_count_each_week_after_the_next_cut_at_your_team_s_chance(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = cutting_league(standard_sleeper())

    assert run(fake, settings, "values", "--top", "4") == 0

    out = capsys.readouterr().out
    lines = section(out)
    assert lines[1] == "  Values for weeks 15 to 17, with the 4 teams left."
    assert lines[3] == (
        f"  {WEIGHTS_LINE} Every player counts at your team's chance, so a value is what he is "
        "worth to you."
    )
    # Rush Carrier's 4.9 points a week count in full in week 15 and at 7% in weeks 16 and 17,
    # so 4.9 times 1.14.
    assert (
        "      Rush Carrier (RB, DAL)                      5.6    +5.6   3 wk" in out.splitlines()
    )


def test_a_starter_let_go_after_his_game_counts_toward_the_chance_to_still_be_in(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    """Thursday's game is over, and Sleeper alone has the points of a back in it who has no NFL
    team since. They decide whether the team is still in, and so what a later week counts."""
    fake = cutting_league(standard_sleeper())
    let_go(fake, "102")
    thursday = last_team_dataset(survival_dataset(rival_dataset(thursday_game())))

    def chance(points: float) -> str:
        fake.routes[WEEK_15][0]["players_points"] = {"102": points}
        assert run(fake, settings, "values", dataset=thursday) == 0
        (line,) = (each for each in section(capsys.readouterr().out) if "still in then: " in each)
        return line.split("still in then: ")[1].split(" in week")[0]

    assert chance(0.0) == "<1%"
    assert chance(41.0) == ">99%"


def test_a_trade_counts_each_team_s_weeks_at_its_own_chance(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = cutting_league(standard_sleeper())

    argv = ("trade", "--give", "Rush", "--get", "Rival Back")
    assert run(fake, settings, *argv, dataset=last_team_dataset()) == 0

    out = capsys.readouterr().out
    lines = section(out)
    swap = "In: Rival Back (RB, KC). Out: Rush Carrier (RB, DAL)."
    back = "In: Rush Carrier (RB, DAL). Out: Rival Back (RB, KC)."
    assert lines[4] == (
        "  Each week after week 15 counts at each team's chance to still be in then: yours 7% in "
        "weeks 16 and 17, Rival Manager's from 98% to 62%. A trade's own effect on either team's "
        "chance to survive is not counted."
    )
    # Your -1.3 a week counts -0.1 at 7% after week 15. The rival's +1.3 counts +1.3 to the
    # tenth at 98% in week 16, which says nothing more, and +0.8 at 62% in week 17.
    sides = out.splitlines()
    start = sides.index("  For you: -1.5 points, 1% to add points.")
    assert sides[start : start + 9] == [
        "  For you: -1.5 points, 1% to add points.",
        f"    - Week 15: -1.3. {swap}",
        f"    - Week 16: -1.3. {swap} At the 7% chance your team is still in then, it counts -0.1.",
        f"    - Week 17: -1.3. {swap} At the 7% chance your team is still in then, it counts -0.1.",
        "  For Rival Manager: +3.3 points, 95% to add points. By these projections it helps them.",
        f"    - Week 15: +1.3. {back}",
        f"    - Week 16: +1.3. {back}",
        (
            f"    - Week 17: +1.3. {back} At the 62% chance their team is still in then, it counts "
            "+0.8."
        ),
        (
            "    - Cover for injuries (-0.1): after the trade their lineups are expected to lose "
            "0.1 points more over these weeks to starters who miss a game after this week, at "
            "the chance that one does: 6% in week 16, rising to 9% by week 17. Each week counts "
            "at the chance their team is still in then. The figures count it."
        ),
    ]
    # The values count your chances: Rush Carrier's 4.9 a week at 7% after week 15, not at
    # the rival's 98% and 62%. So a value is what a player is worth to you, as the notes say.
    assert "as `sportstools values` gives it: what he is worth to your team, whatever" in out
    assert "what he is worth to any team in the league" not in out
    table = sides.index("  Value above a replacement player                    Value")
    assert sides[table + 1 : table + 4] == [
        "    Give   Rush Carrier (RB, DAL)                      +5.6",
        "    Get    Rival Back (RB, KC)                         +4.1",
        "    In all you give +5.6 and get +4.1, a difference of -1.5.",
    ]


def test_the_weights_are_the_playoffs_page_s_chances_to_still_be_in(tmp_path: Path) -> None:
    sleeper = with_spare_runner(cutting_league(standard_sleeper()))
    engine = make_engine(ReviewRecorder(sleeper, spare_dataset()), make_settings(tmp_path))

    last = engine.playoffs(LEAGUE_ID).teams[0].last_team
    advice = engine.waivers(LEAGUE_ID).report.teams[0].advice
    values = engine.values(LEAGUE_ID).report.teams[0].values
    trade = engine.trade(LEAGUE_ID, give=["102"], get=["202"]).report

    assert last is not None
    assert last.survival is not None
    alive = last.survival.alive
    yours = {15: 1.0, 16: alive[last.mine][16], 17: alive[last.mine][17]}
    assert advice is not None
    assert advice.weights == yours
    assert values is not None
    assert values.weights == yours
    assert trade is not None
    assert trade.analysis.weights == (yours, {15: 1.0, 16: alive[2][16], 17: alive[2][17]})


def test_a_week_the_count_runs_past_the_league_s_end_counts_nothing(tmp_path: Path) -> None:
    """Thirteen teams cut in weeks 3 to 14 means a week with two cuts, so the count has the
    last two play in week 17. Three teams play week 15, though, so the last two play in week
    16, as the playoffs page plays the weeks out, and no team plays week 17."""
    sleeper = with_spare_runner(cutting_league(standard_sleeper(), left=3))
    engine = make_engine(ReviewRecorder(sleeper, spare_dataset()), make_settings(tmp_path))

    last = engine.playoffs(LEAGUE_ID).teams[0].last_team
    team = engine.waivers(LEAGUE_ID).report.teams[0]
    advice = team.advice

    assert last is not None
    assert last.survival is not None
    assert last.survival.weeks == (15, 16)
    assert advice is not None
    assert advice.weeks == (15, 16, 17)
    assert advice.weights == {15: 1.0, 16: last.survival.alive[last.mine][16], 17: 0.0}
    # No team is in in week 17, which reads as settled, as the playoffs page gives it.
    assert league_note(team.entry.league, advice) == (
        "This league cuts the lowest score each week, so each week after week 15 counts at the "
        "chance your team is still in then: 7% in week 16 and 0% in week 17."
    )


def test_while_sleeper_has_yet_to_make_a_cut_every_week_counts_in_full(tmp_path: Path) -> None:
    """Sleeper's week is 16, but Sleeper has yet to make week 15's cut, so the teams left in
    week 16 are not known, and the playoffs page gives no chances."""
    sleeper = with_spare_runner(cutting_league(standard_sleeper()))
    set_week(sleeper, 16)
    sleeper.routes[f"/league/{LEAGUE_ID}/matchups/16"] = []
    recorder = ReviewRecorder(sleeper, spare_dataset())
    recorder.now = SUNDAY_NIGHT + timedelta(days=2)
    engine = make_engine(recorder, make_settings(tmp_path))

    playoffs = engine.playoffs(LEAGUE_ID).teams[0]
    advice = engine.waivers(LEAGUE_ID).report.teams[0].advice
    values = engine.values(LEAGUE_ID).report.teams[0].values

    assert playoffs.last_team is None
    assert playoffs.skipped is not None
    assert advice is not None
    assert advice.weights is None
    assert values is not None
    assert values.weights is None


def test_with_no_team_cut_yet_the_weeks_count_from_the_earliest_cut(tmp_path: Path) -> None:
    """`test_cli_last_team`'s four teams from week 13, none cut yet, in week 16 with week 15
    over: the count would have the first cut in week 13, but the four teams play week 16, as
    the playoffs page has it, so the weeks count from that week's cut."""
    sleeper = with_spare_runner(
        cutting_league(standard_sleeper(), teams=4, start_week=13, last_chopped_leg=None)
    )
    set_week(sleeper, 16)
    sleeper.routes[f"/league/{LEAGUE_ID}/matchups/16"] = []
    recorder = ReviewRecorder(sleeper, spare_dataset())
    recorder.now = SUNDAY_NIGHT + timedelta(days=2)
    engine = make_engine(recorder, make_settings(tmp_path))

    last = engine.playoffs(LEAGUE_ID).teams[0].last_team
    values = engine.values(LEAGUE_ID).report.teams[0].values

    assert last is not None
    assert last.survival is not None
    assert last.survival.weeks == (16, 17)
    assert values is not None
    assert values.weights == {16: 1.0, 17: last.survival.alive[last.mine][17]}


def test_a_team_not_among_the_teams_left_has_no_weights() -> None:
    survival = Survival((15, 16), {1: 0.5}, {1: {15: 1.0, 16: 0.5}}, None)
    left, other = (Roster.model_validate(roster_json(roster_id=team)) for team in (1, 3))

    assert weekly._weights(survival, left, (15, 16)) == {15: 1.0, 16: 0.5}
    assert weekly._weights(survival, other, (15, 16)) is None
    assert weekly._weights(survival, None, (15, 16)) is None
    assert weekly._weights(None, left, (15, 16)) is None


def counting(monkeypatch: pytest.MonkeyPatch) -> list[tuple[int, list[str]]]:
    """The week and the players of each run of the projections, as they are made."""
    runs: list[tuple[int, list[str]]] = []
    projected = Projector.outlooks

    def outlooks(  # noqa: PLR0913, PLR0917 - the projector's own arguments
        self: Projector,
        league: League,
        player_ids: Iterable[str],
        players: Mapping[str, Player],
        season: int,
        week: int,
    ) -> list[PlayerOutlook]:
        ids = list(player_ids)
        runs.append((week, ids))
        return projected(self, league, ids, players, season, week)

    monkeypatch.setattr(Projector, "outlooks", outlooks)
    return runs


def test_waivers_run_the_projections_once_for_each_week(
    settings: Settings, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The chance to still be in each week comes from the waiver targets' own runs, which
    take in every team's players."""
    runs = counting(monkeypatch)
    fake = with_spare_runner(cutting_league(standard_sleeper()))

    assert run(fake, settings, "waivers") == 0

    capsys.readouterr()
    assert [week for week, _ in runs] == [15, 16, 17]
    assert {"201", "202", "601"} <= set(runs[0][1])


@pytest.mark.parametrize(
    "argv",
    [("values",), ("trade", "--give", "Rush", "--get", "Rival Back")],
    ids=["values", "trade"],
)
def test_values_and_trades_run_the_projections_once_for_each_week(
    settings: Settings,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    argv: tuple[str, ...],
) -> None:
    """The chance to still be in each week comes from the values' own runs of every player
    the league could start, every team's players among them."""
    runs = counting(monkeypatch)
    fake = cutting_league(standard_sleeper())

    code = run(fake, settings, *argv, dataset=last_team_dataset())

    capsys.readouterr()
    assert code == 0
    assert [week for week, _ in runs] == [15, 16, 17]
    assert {"102", "201", "202"} <= set(runs[0][1])


def test_a_starter_sleeper_lists_off_every_roster_is_projected_on_his_own(
    settings: Settings, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The rival started a running back it has since dropped, who has no NFL team now, so the
    waiver targets do not project him."""
    runs = counting(monkeypatch)
    fake = with_spare_runner(cutting_league(standard_sleeper()))
    fake.routes["/players/nfl"]["552"] = made_up("552", "Former Back", None)
    rival = fake.routes[WEEK_15][1]
    rival["starters"] = [*rival["starters"][:-1], "552"]

    assert run(fake, settings, "waivers") == 0

    capsys.readouterr()
    assert [week for week, _ in runs] == [15, 16, 17, 15]
    assert runs[-1] == (15, ["552"])


def best_ball() -> FakeSleeper:
    fake = cutting_league(standard_sleeper())
    fake.routes[f"/league/{LEAGUE_ID}"]["settings"]["best_ball"] = 1
    return fake


def test_a_best_ball_league_s_weights_are_the_playoffs_page_s_chances(tmp_path: Path) -> None:
    """The week of the next cut counts each team's best lineup, as the playoffs page does, and
    each line on the weights says the weeks after it count the start/sit engine's lineups."""
    sleeper = with_spare_runner(best_ball())
    engine = make_engine(ReviewRecorder(sleeper, spare_dataset()), make_settings(tmp_path))
    client = make_client(engine)

    last = engine.playoffs(LEAGUE_ID).teams[0].last_team
    advice = engine.waivers(LEAGUE_ID).report.teams[0].advice
    waivers = client.get(f"/api/leagues/{LEAGUE_ID}/waivers").json()["waivers"]
    values = client.get(f"/api/leagues/{LEAGUE_ID}/values").json()["values"]
    asked = {"give": "102", "get": "202"}
    trade = client.get(f"/api/leagues/{LEAGUE_ID}/trade", params=asked).json()["trade"]

    assert last is not None
    assert last.survival is not None
    alive = last.survival.alive
    assert alive[last.mine][16] == last.survival.first[last.mine]
    # Your best lineup is far above the rival's and the third team's, so you are all but sure
    # to be in for week 16, where the plain league has you at 7%.
    assert alive[last.mine][16] > 0.99
    assert advice is not None
    assert advice.weights == {15: 1.0, 16: alive[last.mine][16], 17: alive[last.mine][17]}
    assert waivers["keeper_note"] == (
        "This league cuts the lowest score each week, so each week after week 15 counts at the "
        f"chance your team is still in then: >99% in weeks 16 and 17. {BEST_BALL_LATER}"
    )
    assert values["lead"][2].endswith(f"so a value is what he is worth to you. {BEST_BALL_LATER}")
    assert trade["lead"][3].endswith(f"chance to survive is not counted. {BEST_BALL_LATER}")


def test_with_three_best_ball_teams_left_the_weights_rest_on_best_lineups_alone(
    tmp_path: Path,
) -> None:
    """Three teams are left for week 15, so the last two play in week 16, which counts at the
    chance to survive week 15's cut, from each team's best lineup. No week turns on a later
    cut, so the line on how later weeks count is left out, where the playoffs page, whose
    chance to be the last team left turns on week 16's cut, keeps it."""
    sleeper = with_spare_runner(cutting_league(standard_sleeper(), teams=15, left=3))
    sleeper.routes[f"/league/{LEAGUE_ID}"]["settings"]["best_ball"] = 1
    engine = make_engine(ReviewRecorder(sleeper, spare_dataset()), make_settings(tmp_path))
    client = make_client(engine)

    last = engine.playoffs(LEAGUE_ID).teams[0].last_team
    advice = engine.waivers(LEAGUE_ID).report.teams[0].advice
    waivers = client.get(f"/api/leagues/{LEAGUE_ID}/waivers").json()["waivers"]
    values = client.get(f"/api/leagues/{LEAGUE_ID}/values").json()["values"]
    asked = {"give": "102", "get": "202"}
    trade = client.get(f"/api/leagues/{LEAGUE_ID}/trade", params=asked).json()["trade"]
    playoffs = client.get(f"/api/leagues/{LEAGUE_ID}/playoffs").json()

    assert last is not None
    assert last.survival is not None
    assert last.survival.weeks == (15, 16)
    assert advice is not None
    assert advice.weights == {15: 1.0, 16: last.survival.first[last.mine]}
    assert waivers["keeper_note"].startswith(
        "This league cuts the lowest score each week, so each week after week 15 counts at the "
        "chance your team is still in then:"
    )
    assert BEST_BALL_LATER not in waivers["keeper_note"]
    assert values["lead"][2].endswith("so a value is what he is worth to you.")
    assert trade["lead"][3].endswith("chance to survive is not counted.")
    assert BEST_BALL_LATER in playoffs["race"]["headline"]


def test_a_best_ball_league_s_values_say_how_the_weeks_after_the_next_cut_count(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = with_spare_runner(best_ball())

    assert run(fake, settings, "values") == 0

    assert section(capsys.readouterr().out)[3] == (
        "  This league cuts the lowest score each week, so each week after week 15 counts at the "
        "chance your team is still in then: >99% in weeks 16 and 17. Every player counts at your "
        f"team's chance, so a value is what he is worth to you. {BEST_BALL_LATER}"
    )


def test_a_plain_league_s_weights_lines_leave_the_best_ball_line_out(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = with_spare_runner(cutting_league(standard_sleeper()))

    for command in ("waivers", "values"):
        assert run(fake, settings, command) == 0
        assert BEST_BALL_LATER not in capsys.readouterr().out, command
    assert run(fake, settings, "trade", "--give", "Rush", "--get", "Rival Back") == 0
    assert BEST_BALL_LATER not in capsys.readouterr().out


def unread(*, spare: bool = True) -> FakeSleeper:
    """The made-up league while Sleeper does not give week 15's matchups, with the spare running
    back unless `spare` is False."""
    fake = cutting_league(standard_sleeper())
    del fake.routes[WEEK_15]
    return with_spare_runner(fake) if spare else fake


def test_waiver_targets_count_every_week_in_full_without_the_week_s_matchups(
    settings: Settings, capsys: pytest.CaptureFixture[str], caplog: pytest.LogCaptureFixture
) -> None:
    assert run(unread(), settings, "waivers") == 0

    starts = "starts at RB for a projected 5.4 points, and Rush Carrier leaves your lineup (+0.4)."
    lines = section(capsys.readouterr().out)
    # The +0.4 of each week, with 0.9 of cover.
    assert lines[2] == f"    1. Add {SPARE}: +2.2 points, 83% to add points"
    assert lines[4:7] == [f"         - Week {week}: {starts}" for week in (15, 16, 17)]
    assert lines[-1] == f"  {UNREAD_LINE}"
    assert "your team is still in" not in " ".join(lines)
    assert "Could not read the week's lineups from Sleeper" in caplog.text


def test_waivers_with_no_move_say_why_every_week_counts_in_full(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = unread(spare=False)

    assert run(fake, settings, "waivers", dataset=last_team_dataset()) == 0

    assert section(capsys.readouterr().out)[1:] == [f"  {UNREAD_LINE} {NO_MOVE}"]


def test_the_waivers_page_says_why_every_week_counts_in_full(
    settings: Settings, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    target = tmp_path / "week15.html"

    assert run(unread(), settings, "waivers", "--html", str(target)) == 0

    capsys.readouterr()
    page = target.read_text(encoding="utf-8")
    assert f'<p class="soft">{html_prose(UNREAD_LINE)}</p>' in page


def test_values_count_every_week_in_full_without_the_week_s_matchups(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = unread(spare=False)

    assert run(fake, settings, "values", "--top", "4", dataset=last_team_dataset()) == 0

    out = capsys.readouterr().out
    assert section(out)[3] == f"  {UNREAD_LINE}"
    assert "worth to you" not in out
    # Rush Carrier's 4.9 points a week, three times.
    assert (
        "      Rush Carrier (RB, DAL)                     14.8   +14.8   3 wk" in out.splitlines()
    )


def test_a_trade_counts_every_week_in_full_without_the_week_s_matchups(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    argv = ("trade", "--give", "Rush", "--get", "Rival Back")
    assert run(unread(spare=False), settings, *argv, dataset=last_team_dataset()) == 0

    out = capsys.readouterr().out
    assert section(out)[4] == f"  {UNREAD_LINE}"
    assert "still in then" not in out
    # The same weeks count for both, so what one team loses the other gains.
    assert "  For you: -3.8 points, 6% to add points." in out
    assert "  For Rival Manager: +3.8 points, 94% to add points." in out
    assert "    Give   Rush Carrier (RB, DAL)                     +14.8" in out
    assert "what he is worth to any team in the league" in out


def test_the_app_says_why_every_week_counts_in_full(tmp_path: Path) -> None:
    client = make_client(
        make_engine(ReviewRecorder(unread(), spare_dataset()), make_settings(tmp_path))
    )
    league = f"/api/leagues/{LEAGUE_ID}"
    asked = {"give": "102", "get": "202"}

    assert client.get(f"{league}/waivers").json()["waivers"]["keeper_note"] == UNREAD_LINE
    assert client.get(f"{league}/values").json()["values"]["lead"][-1] == UNREAD_LINE
    assert client.get(f"{league}/trade", params=asked).json()["trade"]["lead"][-1] == UNREAD_LINE


def test_the_reviews_say_why_today_s_worth_counts_every_week_in_full(
    settings: Settings, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """They go by the same values, whose figures differ from one opening to the next with it."""
    fake = unread()
    pick = {"player_id": "102", "pick_no": 1, "round": 1, "roster_id": 1, "picked_by": USER_ID}
    with_draft(fake, pick, status="complete")
    for week in range(1, 15):
        fake.routes[transactions_path(week)] = [trade_json()] if week == 10 else []
        fake.routes[f"/league/{LEAGUE_ID}/matchups/{week}"] = trade_weeks(week)
    fake.routes |= {leagues_path(season): [] for season in range(2017, 2026)}

    assert run(fake, settings, "review", "draft") == 0
    assert f"most valuable running back. {UNREAD_LINE}\n" in capsys.readouterr().out
    assert run(fake, settings, "review", "trades") == 0
    assert f"by the tool's values. {UNREAD_LINE}\n" in capsys.readouterr().out

    client = make_client(
        make_engine(ReviewRecorder(fake, spare_dataset()), make_settings(tmp_path))
    )
    for name in ("draft", "trades"):
        assert UNREAD_LINE in client.get(f"/api/review/{name}").text


def test_the_chances_come_back_with_the_week_s_matchups(tmp_path: Path) -> None:
    """A report made without them is not kept: the next one asks Sleeper again."""
    sleeper = unread()
    client = make_client(
        make_engine(ReviewRecorder(sleeper, spare_dataset()), make_settings(tmp_path))
    )
    page = f"/api/leagues/{LEAGUE_ID}/waivers"
    assert client.get(page).json()["waivers"]["keeper_note"] == UNREAD_LINE

    sleeper.routes[WEEK_15] = cutting_league(standard_sleeper()).routes[WEEK_15]

    assert client.get(page).json()["waivers"]["keeper_note"] == WEIGHTS_LINE


def test_a_failed_read_of_the_rosters_still_ends_the_command(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = unread()
    del fake.routes[ROSTERS]

    assert run(fake, settings, "values") == 1

    assert f"Sleeper has nothing at {ROSTERS}" in capsys.readouterr().err


def test_the_chance_to_be_the_last_team_left_needs_the_week_s_matchups(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    """The page is nothing but those chances, so it ends with the error."""
    assert run(unread(), settings, "playoffs") == 1

    assert f"Sleeper has nothing at {WEEK_15}" in capsys.readouterr().err


def last_two() -> FakeSleeper:
    """Twelve teams cut from fourteen, so the last two play this week."""
    return cutting_league(standard_sleeper(), teams=14, left=2)


def no_cuts() -> FakeSleeper:
    """The rival's team, in a league that cuts no team."""
    fake = standard_sleeper()
    with_rival(fake)
    fake.routes[ROSTERS][1] |= {"starters": RIVAL_STARTERS, "players": RIVAL_STARTERS}
    return fake


@pytest.mark.parametrize("league", [last_two, no_cuts])
def test_every_week_counts_in_full_where_no_later_week_turns_on_a_cut(
    tmp_path: Path, league: Callable[[], FakeSleeper]
) -> None:
    """In the week the last two play no week comes after the next cut's, and a league that cuts
    no team has none."""
    sleeper = with_spare_runner(league())
    engine = make_engine(ReviewRecorder(sleeper, spare_dataset()), make_settings(tmp_path))

    advice = engine.waivers(LEAGUE_ID).report.teams[0].advice
    values = engine.values(LEAGUE_ID).report.teams[0].values
    trade = engine.trade(LEAGUE_ID, give=["102"], get=["202"]).report

    assert advice is not None
    assert advice.weights is None
    assert values is not None
    assert values.weights is None
    assert trade is not None
    assert trade.analysis.weights is None
