"""The chance to win a playoff round played over two weeks, as `matchups` gives it."""

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from sportstools import cli
from sportstools.cli import main
from sportstools.config import Settings
from sportstools.lineup.alerts import NO_GAME
from sportstools.lineup.matchup import Counted
from sportstools.lineup.matchup_report import BEST_ALREADY, LOCKED, ROUND, WEEK_LOCKED
from sportstools.projections.outlook import Projector
from sportstools.projections.sources import BASELINE
from sportstools.sleeper.lineup import LeagueLineup, fetch_leagues, fetch_lineups
from sportstools.sleeper.models import TWO_WEEK_FINAL, TWO_WEEK_ROUNDS
from sportstools.weekly import Week, exposure, team_matchup, team_playoffs
from tests.fakes import LEAGUE_ID, FakeSleeper, set_week, standard_sleeper
from tests.test_cli_matchups import FRIDAY, RIVAL_STARTERS, with_rival
from tests.test_cli_playoffs import BRACKET, FINAL, TWO_ROUNDS, later_weeks, league_settings

MATCHUPS = f"/league/{LEAGUE_ID}/matchups"
# The Friday of week 16, once week 15's games are over.
NEXT_FRIDAY = datetime(2026, 12, 25, 12, tzinfo=UTC)
# Sunday night of week 15, five hours after its every game kicked off, so they are over.
SUNDAY_NIGHT = datetime(2026, 12, 20, 23, tzinfo=UTC)
# Sunday evening of week 16, two hours after its every game kicked off, so they are on.
NEXT_SUNDAY = datetime(2026, 12, 27, 20, tzinfo=UTC)
# What each team's starters scored in week 15: 101.5 and 110.0 in all.
RIVAL_POINTS = {"201": 30.0, "202": 20.0, "203": 25.0, "206": 15.0, "205": 20.0}
MY_POINTS = {"101": 20.5, "102": 15.0, "103": 30.0, "105": 36.0}
# What the made-up teams count for in week 15 as set, as `matchups` has it for that week
# alone: 55.3 as set and 66.2 with the empty flex filled, against 57.6.
AS_SET = "55.3 ± 1.0 as set and 65.1 ± 1.2 with the changes, against 57.6 ± 1.2"
# A later week, where the questionable receiver's status no longer cuts his projection.
LATER_AS_SET = "55.3 ± 1.0 as set and 66.2 ± 1.4 with the changes, against 57.6 ± 1.2"
ADVISED = (
    "Nobody has set a lineup for week 16 yet, so each team counts as the start/sit engine "
    "would set it, with the injury statuses of today, of which Out and Doubtful cover only the "
    "next week to be played. The lineups and the statuses may change."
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


@pytest.fixture
def sleeper() -> FakeSleeper:
    """The made-up league in a final over weeks 15 and 16, with the same game in each."""
    fake = standard_sleeper()
    with_rival(fake)
    fake.routes[f"/league/{LEAGUE_ID}/rosters"][1] |= {
        "starters": RIVAL_STARTERS,
        "players": RIVAL_STARTERS,
    }
    fake.routes[BRACKET] = FINAL
    league_settings(fake, playoff_round_type=TWO_WEEK_FINAL)
    fake.routes[f"{MATCHUPS}/16"] = [
        side | {"points": 0.0, "players_points": {}} for side in fake.routes[f"{MATCHUPS}/15"]
    ]
    return fake


def run(sleeper: FakeSleeper, settings: Settings, *argv: str) -> None:
    code = main(
        ["matchups", "--league", LEAGUE_ID, *argv],
        settings=settings,
        client=sleeper.client(),
        dataset=later_weeks(),
    )
    assert code == 0


def headline(out: str) -> list[str]:
    """The lines under the matchup's title, up to the start/sit changes."""
    lines = out.splitlines()
    start = next(index for index, line in enumerate(lines) if " against " in line) + 1
    end = lines.index("  The start/sit changes")
    return lines[start:end]


def cautions(out: str) -> list[str]:
    return [line.removeprefix("  - ") for line in out.splitlines() if line.startswith("  - ")]


def both(sleeper: FakeSleeper, week: int, now: datetime) -> tuple[float, float]:
    """The chance to win the round, by `matchups` and by `playoffs`, which follows it too."""
    with sleeper.client() as client:
        user, _, leagues = fetch_leagues(client, "test_manager")
        entry = fetch_lineups(client, user, leagues[:1])[0]
        projector = Projector(later_weeks())
        context = Week(client, user, projector, client.players(), 2026, week, now)
        matchup = team_matchup(context, entry).outlook
        playoffs = team_playoffs(context, entry).outlook
    assert matchup is not None
    assert playoffs is not None
    return matchup.chance, playoffs.odds.title(1)


def test_the_first_week_of_a_round_counts_next_week_as_each_team_would_set_it(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    run(sleeper, settings)

    out = capsys.readouterr().out
    # 2.3 behind as week 15 is set, and 8.6 ahead in week 16 with the empty flex filled: 6.3
    # ahead over both weeks, with a spread of about 2.4.
    assert headline(out) == [
        (
            "  Chance to win the round of weeks 15 and 16: >99% with your lineup as set, >99% with "
            "the start/sit changes."
        ),
        f"  Projected score in week 15: {AS_SET}.",
        (
            "  Projected score in week 16, with the lineup the start/sit engine would set for each "
            "team: 66.2 ± 1.4 against 57.6 ± 1.2."
        ),
        # Nothing has kicked off in either week, so the round has no points so far.
        (
            "  Projected round total: 121.4 ± 1.7 as set and 131.3 ± 1.8 with the changes, "
            "against 115.2 ± 1.6."
        ),
    ]
    assert cautions(out) == [ROUND, ADVISED]
    chance, title = both(sleeper, 15, FRIDAY)
    assert chance == title


@pytest.mark.parametrize(
    ("status", "later"),
    [("Out", "66.2 ± 1.4"), ("Doubtful", "66.2 ± 1.4"), ("IR", "57.9 ± 1.4")],
)
def test_out_and_doubtful_cover_the_first_week_of_a_round_only(
    status: str,
    later: str,
    sleeper: FakeSleeper,
    settings: Settings,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Your first quarterback, projected for 18.1, is ruled out this week. He plays next week
    as if he had no status, unless he is on injured reserve."""
    sleeper.routes["/players/nfl"]["101"]["injury_status"] = status

    run(sleeper, settings)

    _, this_week, next_week, _ = headline(capsys.readouterr().out)
    assert this_week == (
        "  Projected score in week 15: 37.1 ± 1.0 as set and 56.7 ± 1.4 with the changes, "
        "against 57.6 ± 1.2."
    )
    assert next_week == (
        "  Projected score in week 16, with the lineup the start/sit engine would set for each "
        f"team: {later} against 57.6 ± 1.2."
    )
    chance, title = both(sleeper, 15, FRIDAY)
    assert title == pytest.approx(chance, abs=1e-9)


@pytest.mark.parametrize(
    ("status", "best_ball", "score"),
    [
        ("Out", 0, "55.3 ± 1.0 as set and 66.2 ± 1.4 with the changes"),
        ("IR", 0, "37.1 ± 1.0 as set and 57.9 ± 1.4 with the changes"),
        ("Out", 1, "66."),
        ("IR", 1, "57."),
    ],
)
def test_a_later_week_asked_for_counts_a_player_listed_out(  # noqa: PLR0913, PLR0917 - the fixtures and the cases' parts
    status: str,
    best_ball: int,
    score: str,
    sleeper: FakeSleeper,
    settings: Settings,
    capsys: pytest.CaptureFixture[str],
) -> None:
    league_settings(sleeper, playoff_round_type=0, best_ball=best_ball)
    sleeper.routes["/players/nfl"]["101"]["injury_status"] = status

    run(sleeper, settings, "--week", "16")

    out = capsys.readouterr().out
    assert "\nSynthetic League (2026), week 16: Synthetic Squad against Rival Manager\n" in out
    assert f"\n  Projected score: {score}" in out


def test_the_second_week_of_a_round_starts_from_the_first_week_s_final_score(
    sleeper: FakeSleeper,
    settings: Settings,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    set_week(sleeper, 16)
    monkeypatch.setattr(cli, "current_time", lambda: NEXT_FRIDAY)
    week_15 = sleeper.routes[f"{MATCHUPS}/15"]
    week_15[0]["points"], week_15[1]["points"] = 100.0, 98.0

    run(sleeper, settings)

    out = capsys.readouterr().out
    # 2.0 ahead after week 15 and 2.35 behind as week 16 is set: 0.35 behind, with a spread
    # of about 1.55, is 41%. With the flex filled, 9.5 ahead. Tad Ender
    # fills it, as Flex Option, listed questionable, is cut for week 16 although the schedule
    # still has no scores for week 15.
    assert headline(out) == [
        (
            "  Chance to win the round of weeks 15 and 16: 41% with your lineup as set, >99% with "
            "the start/sit changes."
        ),
        "  Final score in week 15: 100.00 against 98.00, so you start week 16 2.00 points ahead.",
        f"  Projected score in week 16: {AS_SET}.",
        "  Round score so far, from week 15: 100.00 against 98.00. Week 16 is still to play.",
        (
            "  Projected round total: 155.3 ± 1.0 as set and 165.1 ± 1.2 with the changes, "
            "against 155.6 ± 1.2."
        ),
    ]
    assert cautions(out) == [ROUND]
    chance, title = both(sleeper, 16, NEXT_FRIDAY)
    assert chance == pytest.approx(title)


@pytest.mark.parametrize(
    ("points", "where"),
    [
        ((95.0, 120.0), "25.00 points behind"),
        ((100.0, 100.04), "0.04 points behind"),
        ((100.5, 100.5), "level"),
    ],
)
def test_the_first_week_s_score_says_where_the_second_week_starts(  # noqa: PLR0913, PLR0917 - the fixtures and the cases' parts
    sleeper: FakeSleeper,
    settings: Settings,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    points: tuple[float, float],
    where: str,
) -> None:
    set_week(sleeper, 16)
    monkeypatch.setattr(cli, "current_time", lambda: NEXT_FRIDAY)
    week_15 = sleeper.routes[f"{MATCHUPS}/15"]
    week_15[0]["points"], week_15[1]["points"] = points

    run(sleeper, settings)

    mine, theirs = points
    assert headline(capsys.readouterr().out)[1] == (
        f"  Final score in week 15: {mine:.2f} against {theirs:.2f}, so you start week 16 {where}."
    )


def test_a_later_week_of_the_round_counts_this_week_as_set_with_the_points_so_far(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    run(sleeper, settings, "--week", "16")

    out = capsys.readouterr().out
    # Week 15 has not kicked off, so it counts as set, as week 16 does: 2.3 behind in each.
    assert headline(out) == [
        (
            "  Chance to win the round of weeks 15 and 16: 2% with your lineup as set, >99% with "
            "the start/sit changes."
        ),
        (
            "  Projected score in week 15, as set, with the points so far: 55.3 ± 1.0 against "
            "57.6 ± 1.2."
        ),
        f"  Projected score in week 16: {LATER_AS_SET}.",
        (
            "  Projected round total: 110.5 ± 1.5 as set and 121.4 ± 1.7 with the changes, "
            "against 115.2 ± 1.6."
        ),
    ]
    assert cautions(out) == [ROUND]


def lineup(sleeper: FakeSleeper, week: int, now: datetime) -> tuple[Week, LeagueLineup]:
    client = sleeper.client()
    user, _, leagues = fetch_leagues(client, "test_manager")
    entry = fetch_lineups(client, user, leagues[:1])[0]
    projector = Projector(later_weeks())
    return Week(client, user, projector, client.players(), 2026, week, now), entry


def test_a_week_of_the_round_whose_games_are_on_counts_as_set(sleeper: FakeSleeper) -> None:
    # Sunday evening of week 15, with its games still on, looking ahead to week 16.
    context, entry = lineup(sleeper, 16, datetime(2026, 12, 20, 20, tzinfo=UTC))
    sleeper.routes[f"{MATCHUPS}/15"][0]["players_points"] = {"101": 9.0}

    outlook = team_matchup(context, entry).outlook

    assert outlook is not None
    assert outlook.other is not None
    assert outlook.other.counted is Counted.SET
    passer = outlook.other.mine.entries[0]
    assert (passer.so_far, passer.spread > 0) == (9.0, True)


def test_a_round_sleeper_does_not_pair_the_same_teams_in_is_for_this_week_alone(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    sleeper.routes[f"{MATCHUPS}/16"] = []

    run(sleeper, settings)

    out = capsys.readouterr().out
    assert headline(out) == [
        "  Chance to win: 7% with your lineup as set, >99% with the start/sit changes.",
        f"  Projected score: {AS_SET}.",
    ]
    assert cautions(out) == [
        (
            "This playoff round lasts two weeks, but Sleeper does not pair the same two teams in "
            "week 16, so the chance is for this week alone."
        )
    ]


def test_a_round_against_another_team_in_its_other_week_is_for_this_week_alone(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    sleeper.routes[f"{MATCHUPS}/16"][1]["roster_id"] = 3

    run(sleeper, settings)

    assert headline(capsys.readouterr().out)[0].startswith("  Chance to win: 7%")


def locked_view(out: str) -> list[str]:
    """The lines under the matchup's title, up to the starters, when nothing is left to set."""
    lines = out.splitlines()
    start = next(index for index, line in enumerate(lines) if " against " in line) + 1
    return lines[start : lines.index("  Your starters as set")]


def test_a_round_s_first_week_stays_in_view_once_its_every_game_has_kicked_off(
    sleeper: FakeSleeper,
    settings: Settings,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(cli, "current_time", lambda: SUNDAY_NIGHT)
    mine, theirs = sleeper.routes[f"{MATCHUPS}/15"]
    mine["players_points"], theirs["players_points"] = MY_POINTS, RIVAL_POINTS

    run(sleeper, settings)

    out = capsys.readouterr().out
    # 8.5 behind after week 15, at Sleeper's points, and about 8.6 ahead in week 16 as each
    # team would be set: about level over both weeks, with a spread of about 1.8.
    assert locked_view(out) == [
        "  Chance to win the round of weeks 15 and 16: 51% with your lineup as set.",
        "  Projected score in week 15: 101.5 ± 0.0 against 110.0 ± 0.0.",
        (
            "  Projected score in week 16, with the lineup the start/sit engine would set for each "
            "team: 66.2 ± 1.4 against 57.6 ± 1.2."
        ),
        "  Round score so far, from week 15: 101.50 against 110.00. Week 16 is still to play.",
        "  Projected round total: 167.7 ± 1.4 against 167.6 ± 1.2.",
        "  A riskier or steadier choice",
        f"    {WEEK_LOCKED} Week 16's lineup is still to set.",
    ]
    assert BEST_ALREADY not in out
    assert cautions(out) == [ROUND, ADVISED]
    chance, title = both(sleeper, 15, SUNDAY_NIGHT)
    assert chance == pytest.approx(title)


def test_a_round_s_last_week_stays_in_view_while_its_games_decide_it(
    sleeper: FakeSleeper,
    settings: Settings,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    set_week(sleeper, 16)
    monkeypatch.setattr(cli, "current_time", lambda: NEXT_SUNDAY)
    week_15, week_16 = sleeper.routes[f"{MATCHUPS}/15"], sleeper.routes[f"{MATCHUPS}/16"]
    week_15[0]["points"], week_15[1]["points"] = 100.0, 98.0
    week_16[0]["players_points"] = {"101": 12.0, "102": 6.0, "103": 9.0, "105": 11.0}
    week_16[1]["players_points"] = {"201": 10.0, "202": 8.0, "203": 7.0, "206": 3.0, "205": 9.0}

    run(sleeper, settings)

    out = capsys.readouterr().out
    lines = locked_view(out)
    assert lines[0].startswith("  Chance to win the round of weeks 15 and 16: ")
    assert lines[0].endswith(" with your lineup as set.")
    assert lines[1:3] == [
        "  Final score in week 15: 100.00 against 98.00, so you start week 16 2.00 points ahead.",
        lines[2],
    ]
    assert lines[2].startswith("  Projected score in week 16: ")
    # Sleeper's points for both weeks so far: 100 and 38 against 98 and 37.
    assert lines[3:] == [
        "  Round score so far, from weeks 15 and 16: 138.00 against 135.00.",
        lines[4],
        "  A riskier or steadier choice",
        f"    {WEEK_LOCKED}",
    ]
    assert lines[4].startswith("  Projected round total: ")
    assert " with the changes" not in "\n".join(lines)
    assert cautions(out)[0].startswith("Games on now, counted at the points so far")
    assert cautions(out)[1:] == [ROUND]
    chance, title = both(sleeper, 16, NEXT_SUNDAY)
    assert chance == pytest.approx(title)


@pytest.mark.parametrize(
    ("kind", "bracket"),
    [
        # Each round lasts one week.
        (None, FINAL),
        # Only the final lasts two weeks, and week 15 is the round before it.
        (TWO_WEEK_FINAL, TWO_ROUNDS),
    ],
)
def test_a_round_of_one_week_is_left_to_sleeper_once_its_every_game_has_kicked_off(  # noqa: PLR0913, PLR0917 - the fixtures and the cases' parts
    sleeper: FakeSleeper,
    settings: Settings,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    kind: int | None,
    bracket: list[dict[str, Any]],
) -> None:
    monkeypatch.setattr(cli, "current_time", lambda: SUNDAY_NIGHT)
    league_settings(sleeper, playoff_round_type=kind)
    sleeper.routes[BRACKET] = bracket

    run(sleeper, settings)

    assert f"Synthetic Squad\n  {LOCKED}\n" in capsys.readouterr().out
    # This week's matchups are read, for whether the team has a game in the playoffs, and
    # nothing is read of another week.
    assert f"{MATCHUPS}/16" not in sleeper.requests


def test_a_team_without_a_game_in_a_round_s_week_is_told_so_before_the_round_is_read(
    sleeper: FakeSleeper,
    settings: Settings,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Once every game of week 15 has kicked off, with the rival paired with another team.
    monkeypatch.setattr(cli, "current_time", lambda: SUNDAY_NIGHT)
    week_15 = sleeper.routes[f"{MATCHUPS}/15"]
    week_15[0]["matchup_id"] = None
    week_15.append({"roster_id": 3, "matchup_id": 1})

    run(sleeper, settings)

    assert f"Synthetic Squad\n  {NO_GAME}\n" in capsys.readouterr().out
    assert BRACKET not in sleeper.requests
    assert f"{MATCHUPS}/16" not in sleeper.requests


# Sleeper lists no matchups for the other week, or pairs you with another team in it.
@pytest.mark.parametrize("listed", [False, True])
def test_a_locked_week_of_a_round_sleeper_does_not_pair_is_left_to_sleeper(
    sleeper: FakeSleeper,
    settings: Settings,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    listed: bool,
) -> None:
    monkeypatch.setattr(cli, "current_time", lambda: SUNDAY_NIGHT)
    if listed:
        sleeper.routes[f"{MATCHUPS}/16"][1]["roster_id"] = 3
    else:
        sleeper.routes[f"{MATCHUPS}/16"] = []

    run(sleeper, settings)

    assert f"Synthetic Squad\n  {LOCKED}\n" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("start", "kind", "bracket", "whole"),
    [
        # Every round lasts two weeks: the second round is weeks 15 and 16.
        (13, TWO_WEEK_ROUNDS, TWO_ROUNDS, True),
        # Only the final lasts two weeks, and week 15 is the round before it.
        (15, TWO_WEEK_FINAL, TWO_ROUNDS, False),
        # Each round lasts one week.
        (15, None, FINAL, False),
        # Sleeper has no bracket to count the rounds by.
        (15, TWO_WEEK_FINAL, [], False),
    ],
)
def test_the_round_s_weeks_come_from_the_league_s_settings(  # noqa: PLR0913, PLR0917 - the fixtures and the cases' parts
    sleeper: FakeSleeper,
    settings: Settings,
    capsys: pytest.CaptureFixture[str],
    start: int,
    kind: int | None,
    bracket: list[dict[str, Any]],
    whole: bool,
) -> None:
    league_settings(sleeper, playoff_week_start=start, playoff_round_type=kind)
    sleeper.routes[BRACKET] = bracket

    run(sleeper, settings)

    lead = headline(capsys.readouterr().out)[0]
    assert lead.startswith("  Chance to win the round of weeks 15 and 16: ") is whole


def test_before_the_playoffs_no_bracket_is_read(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    league_settings(sleeper, playoff_week_start=16)

    run(sleeper, settings)

    assert headline(capsys.readouterr().out)[0].startswith("  Chance to win: 7%")
    assert BRACKET not in sleeper.requests


def test_exposure_reads_this_week_alone(sleeper: FakeSleeper) -> None:
    context, entry = lineup(sleeper, 15, FRIDAY)

    found = exposure(context, [entry], None)

    assert found.games
    assert BRACKET not in sleeper.requests
    assert f"{MATCHUPS}/16" not in sleeper.requests
