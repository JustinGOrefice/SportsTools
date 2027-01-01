from collections.abc import Callable
from dataclasses import replace
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest

from sportstools import cli
from sportstools.cli import main
from sportstools.config import Settings
from sportstools.lineup import playoffs_report
from sportstools.lineup.alerts import LISTED_COMPLETE
from sportstools.lineup.playoffs_report import (
    BRACKET_LEAD,
    NOTES,
    RACE_LEAD,
    TABLE_LEAD,
    TWO_WEEKS,
)
from sportstools.projections.models import Dataset, Schedule
from sportstools.projections.outlook import Projector
from sportstools.projections.sources import BASELINE
from sportstools.sleeper.lineup import fetch_leagues, fetch_lineups
from sportstools.sleeper.models import RESEEDED, TWO_WEEK_FINAL
from sportstools.values.picks import DraftStandings
from sportstools.weekly import Week, _draft_standings, team_matchup, team_names, team_playoffs
from tests.fakes import (
    LEAGUE_ID,
    SEASON,
    USER_ID,
    FakeSleeper,
    roster_json,
    standard_sleeper,
)
from tests.test_cli_matchups import (
    ATTRIBUTION,
    FRIDAY,
    RIVAL_STARTERS,
    SOURCE_NOTE,
    rival_dataset,
    with_rival,
)

FOOT = "\n".join([*NOTES, SOURCE_NOTE, ATTRIBUTION]) + "\n"
BRACKET = f"/league/{LEAGUE_ID}/winners_bracket"
# The final between the two made-up teams, as Sleeper lists a bracket of two.
FINAL = [{"r": 1, "m": 1, "t1": 1, "t2": 2, "w": None, "l": None, "p": 1}]
# A bracket of six with byes for the first two seeds, which re-seeding would pair otherwise.
SIX_TEAMS = [
    {"r": 1, "m": 1, "t1": 3, "t2": 6},
    {"r": 1, "m": 2, "t1": 4, "t2": 5},
    {"r": 2, "m": 3, "t1": 1, "t2": None, "t2_from": {"w": 2}},
    {"r": 2, "m": 4, "t1": 2, "t2": None, "t2_from": {"w": 1}},
    {"r": 3, "m": 5, "t1_from": {"w": 3}, "t2_from": {"w": 4}, "p": 1},
]
# Two rounds: the user against team 3, and the winner against the rival on a bye.
TWO_ROUNDS = [
    {"r": 1, "m": 1, "t1": 1, "t2": 3},
    {"r": 2, "m": 2, "t1": 2, "t2": None, "t2_from": {"w": 1}, "p": 1},
]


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
    """The made-up league in its playoffs: a rival with a lineup and a roster, and a final."""
    fake = standard_sleeper()
    with_rival(fake)
    fake.routes[f"/league/{LEAGUE_ID}/rosters"][1] |= {
        "starters": RIVAL_STARTERS,
        "players": RIVAL_STARTERS,
    }
    fake.routes[BRACKET] = FINAL
    return fake


def league_settings(sleeper: FakeSleeper, **settings: Any) -> None:
    """Change the made-up league's settings wherever Sleeper sends the league."""
    leagues = [
        sleeper.routes[f"/league/{LEAGUE_ID}"],
        *sleeper.routes[f"/user/{USER_ID}/leagues/nfl/{SEASON}"],
    ]
    for league in leagues:
        if league["league_id"] == LEAGUE_ID:
            league["settings"] = league["settings"] | settings


def later_weeks() -> Dataset:
    """The rival's made-up past, with week 15's games played again in weeks 16 and 17."""
    base = rival_dataset()
    week_15 = [game for game in base.schedule.games if game.week == 15]
    later = [
        replace(game, week=week, kickoff=game.kickoff + timedelta(weeks=week - 15))
        for week in (16, 17)
        for game in week_15
        if game.kickoff is not None
    ]
    return replace(base, schedule=Schedule([*base.schedule.games, *later]))


def run(sleeper: FakeSleeper, settings: Settings, *argv: str) -> int:
    return main(
        ["playoffs", *argv], settings=settings, client=sleeper.client(), dataset=later_weeks()
    )


def test_a_final_this_week_has_the_chance_to_win_the_matchup(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(sleeper, settings) == 0

    # The same lineups as `matchups` counts as set, so the same 7%.
    assert capsys.readouterr().out == (
        "Chances in the playoffs, from week 15 of 2026\n"
        "\n"
        "Synthetic League (2026): Synthetic Squad\n"
        "  Chance to win the title: 7%. You are in the final.\n"
        "  Next: the final, in week 15, against Rival Manager. Chance to win it: 7%.\n"
        f"  {TABLE_LEAD}\n"
        "    Team                                      Final  Title\n"
        "    Rival Manager                              100%    93%\n"
        "    Synthetic Squad (you)                      100%     7%\n"
        f"  {BRACKET_LEAD}\n"
        "    The final, in week 15: Synthetic Squad (you) against Rival Manager. Chance to win "
        "it: Rival Manager 93%, Synthetic Squad (you) 7%.\n"
        "\n"
        "Commissioner Only (2026)\n"
        "  You have no team in this league.\n"
        "\n"
        f"{FOOT}"
    )


def test_one_week_of_a_round_gives_exactly_the_chance_to_win_the_matchup(
    sleeper: FakeSleeper,
) -> None:
    with sleeper.client() as client:
        user, _, leagues = fetch_leagues(client, "test_manager")
        entry = fetch_lineups(client, user, leagues[:1])[0]
        dataset = later_weeks()
        context = Week(client, user, Projector(dataset), client.players(), 2026, 15, FRIDAY)

        playoffs = team_playoffs(context, entry).outlook
        matchup = team_matchup(context, entry).outlook

    assert playoffs is not None
    assert matchup is not None
    assert playoffs.odds.title(1) == matchup.chance


def test_a_final_over_two_weeks_counts_the_lineups_each_team_would_set_next_week(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    league_settings(sleeper, playoff_round_type=TWO_WEEK_FINAL)

    assert run(sleeper, settings, "--league", LEAGUE_ID) == 0

    out = capsys.readouterr().out
    # 2.3 behind as week 15 is set, and 8.6 ahead in week 16 with the empty flex filled: 6.3
    # ahead over both weeks, with a spread of about 2.4.
    assert "  Chance to win the title: >99%. You are in the final.\n" in out
    assert "  Next: the final, in weeks 15 and 16, against Rival Manager." in out
    assert f"  {TWO_WEEKS}\n" in out


def test_a_week_of_the_round_already_played_counts_at_sleeper_s_points(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    league_settings(sleeper, playoff_week_start=14, playoff_round_type=TWO_WEEK_FINAL)
    sleeper.routes[f"/league/{LEAGUE_ID}/matchups/14"] = [
        {"roster_id": 1, "matchup_id": 1, "points": 95.0},
        {"roster_id": 2, "matchup_id": 1, "points": 120.0},
    ]

    assert run(sleeper, settings, "--league", LEAGUE_ID) == 0

    out = capsys.readouterr().out
    # 25 behind after week 14, and 2.3 more behind as week 15 is set: no chance to speak of.
    assert "  Chance to win the title: <1%. You are in the final.\n" in out
    # The round's points so far are Sleeper's for week 14, as week 15 has not kicked off.
    assert (
        "  Next: the final, in weeks 14 and 15, against Rival Manager, 95.00 to 120.00 so far, "
        "from week 14. Chance to win it: <1%.\n"
    ) in out
    assert (
        "    The final, in weeks 14 and 15: Synthetic Squad (you) against Rival Manager, 95.00 to "
        "120.00 so far, from week 14. Chance to win it: Rival Manager >99%, Synthetic Squad "
        "(you) <1%.\n"
    ) in out


def test_a_team_outside_the_bracket_still_sees_the_other_teams_play_it(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    # Two made-up teams with nobody on them play the final without the user.
    sleeper.routes[BRACKET] = [{"r": 1, "m": 1, "t1": 3, "t2": 4, "p": 1}]

    assert run(sleeper, settings, "--league", LEAGUE_ID) == 0

    lines = capsys.readouterr().out.splitlines()
    assert lines[3:7] == [
        f"  {playoffs_report.NOT_IN}",
        f"  {TABLE_LEAD}",
        "    Team                                      Final  Title",
        "    Team 3                                     100%    50%",
    ]
    assert lines[8:10] == [
        f"  {BRACKET_LEAD}",
        (
            "    The final, in week 15: Team 3 against Team 4. Chance to win it: Team 3 50%, "
            "Team 4 50%."
        ),
    ]


def test_a_decided_final_shows_its_result_over_the_round(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    league_settings(sleeper, playoff_week_start=13, playoff_round_type=TWO_WEEK_FINAL)
    sleeper.routes[BRACKET] = [FINAL[0] | {"w": 2, "l": 1}]
    for week, points in ((13, (95.0, 120.0)), (14, (110.5, 101.25))):
        sleeper.routes[f"/league/{LEAGUE_ID}/matchups/{week}"] = [
            {"roster_id": 1, "matchup_id": 1, "points": points[0]},
            {"roster_id": 2, "matchup_id": 1, "points": points[1]},
        ]

    assert run(sleeper, settings, "--league", LEAGUE_ID) == 0

    out = capsys.readouterr().out
    assert "  Rival Manager won the title.\n" in out
    assert (
        "    The final, in weeks 13 and 14: Rival Manager beat Synthetic Squad (you), 221.25 to "
        "205.50.\n"
    ) in out


def test_a_team_sleeper_lists_no_lineup_for_counts_for_nothing(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    # A team with no roster and no side of this week's matchups, as a made-up third team.
    sleeper.routes[BRACKET] = [{"r": 1, "m": 1, "t1": 1, "t2": 3, "p": 1}]

    assert run(sleeper, settings, "--league", LEAGUE_ID) == 0

    out = capsys.readouterr().out
    assert "  Next: the final, in week 15, against Team 3. Chance to win it: >99%.\n" in out


def test_before_the_playoffs_the_bracket_may_still_change(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    league_settings(sleeper, playoff_week_start=16)
    sleeper.routes[BRACKET] = TWO_ROUNDS

    assert run(sleeper, settings, "--league", LEAGUE_ID) == 0

    out = capsys.readouterr().out
    assert "  Next: round 1, in week 16, against Team 3. Chance to win it: " in out
    assert (
        "  The playoffs start in week 16. The bracket is Sleeper's from the standings as they "
        "are, so the games before then can still change it.\n"
    ) in out


@pytest.mark.parametrize(
    ("settings_changed", "bracket", "expected"),
    [
        ({"playoff_week_start": 0}, FINAL, playoffs_report.NO_PLAYOFFS),
        ({"best_ball": 1}, FINAL, playoffs_report.BEST_BALL),
        ({}, None, playoffs_report.NO_BRACKET),
        ({}, [{"r": 1, "m": 1, "t1": 3, "t2": 4}], playoffs_report.NOT_IN),
        # The made-up league does not say how many teams make the playoffs.
        ({"playoff_seed_type": RESEEDED}, SIX_TEAMS, playoffs_report.RESEEDS_NO_SPOTS),
    ],
)
def test_a_league_without_a_chance_to_give_says_why(  # noqa: PLR0913, PLR0917 - the fixtures and the cases' parts
    sleeper: FakeSleeper,
    settings: Settings,
    capsys: pytest.CaptureFixture[str],
    settings_changed: dict[str, Any],
    bracket: list[dict[str, Any]] | None,
    expected: str,
) -> None:
    league_settings(sleeper, **settings_changed)
    sleeper.routes[BRACKET] = bracket

    assert run(sleeper, settings, "--league", LEAGUE_ID) == 0

    assert capsys.readouterr().out.splitlines()[2:4] == [
        "Synthetic League (2026): Synthetic Squad",
        f"  {expected}",
    ]


def test_re_seeding_two_rounds_changes_no_game(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    """Semifinals and a final are played alike re-seeded or not, so the chance is given."""
    league_settings(sleeper, playoff_week_start=16)
    sleeper.routes[BRACKET] = TWO_ROUNDS
    assert run(sleeper, settings, "--league", LEAGUE_ID) == 0
    as_drawn = capsys.readouterr().out

    league_settings(sleeper, playoff_seed_type=RESEEDED)
    assert run(sleeper, settings, "--league", LEAGUE_ID) == 0

    assert capsys.readouterr().out == as_drawn
    assert "  Chance to win the title: " in as_drawn


@pytest.mark.parametrize(
    ("bracket", "expected"),
    [
        # The user lost in round 1, which re-seeding does not change.
        (
            [
                {"r": 1, "m": 1, "t1": 1, "t2": 6, "w": 6, "l": 1},
                {"r": 1, "m": 2, "t1": 4, "t2": 5},
                {"r": 2, "m": 3, "t1": 3, "t2": None, "t2_from": {"w": 2}},
                {"r": 2, "m": 4, "t1": 2, "t2": None, "t2_from": {"w": 1}},
                {"r": 3, "m": 5, "t1_from": {"w": 3}, "t2_from": {"w": 4}, "p": 1},
            ],
            playoffs_report.OUT,
        ),
        # The final has been played, and the user won it.
        (
            [
                {"r": 1, "m": 1, "t1": 3, "t2": 6, "w": 3, "l": 6},
                {"r": 1, "m": 2, "t1": 4, "t2": 5, "w": 4, "l": 5},
                {"r": 2, "m": 3, "t1": 1, "t2": 4, "w": 1, "l": 4},
                {"r": 2, "m": 4, "t1": 2, "t2": 3, "w": 2, "l": 3},
                {"r": 3, "m": 5, "t1": 1, "t2": 2, "w": 1, "l": 2, "p": 1},
            ],
            playoffs_report.YOU_WON,
        ),
    ],
)
def test_a_re_seeding_bracket_still_says_who_is_out_and_who_won(
    sleeper: FakeSleeper,
    settings: Settings,
    capsys: pytest.CaptureFixture[str],
    bracket: list[dict[str, Any]],
    expected: str,
) -> None:
    league_settings(sleeper, playoff_seed_type=RESEEDED)
    sleeper.routes[BRACKET] = bracket

    assert run(sleeper, settings, "--league", LEAGUE_ID) == 0

    assert capsys.readouterr().out.splitlines()[2:4] == [
        "Synthetic League (2026): Synthetic Squad",
        f"  {expected}",
    ]


def six_reseeding(sleeper: FakeSleeper) -> None:
    """Six made-up teams in the first round of a bracket that re-seeds.

    Teams 3 and 4 lead the standings with nobody on them, then the rival on points, then the
    user, then teams 5 and 6, so Sleeper's first round is the rival against team 6 and the
    user against team 5, with byes for teams 3 and 4.
    """
    league_settings(sleeper, playoff_teams=6, playoff_seed_type=RESEEDED)
    rosters = sleeper.routes[f"/league/{LEAGUE_ID}/rosters"]
    rosters[1]["settings"] = rosters[1]["settings"] | {"fpts": 1460, "fpts_decimal": 0}
    for roster_id, wins, points in ((3, 12, 1600), (4, 11, 1550), (5, 6, 1300), (6, 5, 1250)):
        rosters.append(
            roster_json(
                roster_id=roster_id,
                owner_id=None,
                starters=[],
                players=[],
                reserve=[],
                settings={"wins": wins, "losses": 14 - wins, "ties": 0, "fpts": points},
            )
        )
    sleeper.routes[BRACKET] = [
        {"r": 1, "m": 1, "t1": 2, "t2": 6},
        {"r": 1, "m": 2, "t1": 1, "t2": 5},
        {"r": 2, "m": 3, "t1": 3, "t2": None, "t2_from": {"w": 2}},
        {"r": 2, "m": 4, "t1": 4, "t2": None, "t2_from": {"w": 1}},
        {"r": 2, "m": 5, "t1_from": {"l": 1}, "t2_from": {"l": 2}, "p": 5},
        {"r": 3, "m": 6, "t1_from": {"w": 3}, "t2_from": {"w": 4}, "p": 1},
        {"r": 3, "m": 7, "t1_from": {"l": 3}, "t2_from": {"l": 4}, "p": 3},
    ]


def test_a_re_seeding_bracket_gives_the_title_chance_through_the_re_seeding(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    six_reseeding(sleeper)

    assert run(sleeper, settings, "--league", LEAGUE_ID) == 0

    out = capsys.readouterr().out
    # Teams 3 to 6 have nobody to score. The next match is the user's in round 1; the
    # semifinal is not named, since the re-seeding sets its teams once round 1 is over.
    assert "  Chance to win the title: >99%. Chance to reach the final: >99%.\n" in out
    assert "  Next: round 1, in week 15, against Team 5. Chance to win it: >99%.\n" in out
    assert f"  {TABLE_LEAD}\n" in out
    assert f"  {playoffs_report.RESEEDED_BRACKET}\n" in out
    assert "Round 2" not in out


def test_a_re_seeding_bracket_names_the_teams_on_a_bye_before_their_round_is_set(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    six_reseeding(sleeper)
    # Sleeper may lay out round 2 with no team set until round 1 is over.
    bracket = sleeper.routes[BRACKET]
    bracket[2] = {"r": 2, "m": 3, "t1_from": {"w": 2}}
    bracket[3] = {"r": 2, "m": 4, "t1_from": {"w": 1}}

    assert run(sleeper, settings, "--league", LEAGUE_ID) == 0

    out = capsys.readouterr().out
    assert "  Chance to win the title: >99%. Chance to reach the final: >99%.\n" in out
    assert "    Team 3                                      <1%    <1%\n" in out
    assert "    Team 4                                      <1%    <1%\n" in out


@pytest.mark.parametrize(
    ("settings_changed", "bracket", "expected"),
    [
        ({"divisions": 2}, None, playoffs_report.RESEEDS_DIVISIONS),
        # A ladder: the fourth seed's winner meets the second, and that winner the first.
        (
            {"playoff_teams": 4},
            [
                {"r": 1, "m": 1, "t1": 2, "t2": 1},
                {"r": 2, "m": 2, "t1": 4, "t2": None, "t2_from": {"w": 1}},
                {"r": 3, "m": 3, "t1": 3, "t2": None, "t2_from": {"w": 2}, "p": 1},
            ],
            playoffs_report.RESEEDS_ROUNDS,
        ),
    ],
)
def test_a_re_seeding_bracket_it_cannot_follow_says_why(  # noqa: PLR0913, PLR0917 - the fixtures and the cases' parts
    sleeper: FakeSleeper,
    settings: Settings,
    capsys: pytest.CaptureFixture[str],
    settings_changed: dict[str, Any],
    bracket: list[dict[str, Any]] | None,
    expected: str,
) -> None:
    six_reseeding(sleeper)
    league_settings(sleeper, **settings_changed)
    if bracket is not None:
        sleeper.routes[BRACKET] = bracket

    assert run(sleeper, settings, "--league", LEAGUE_ID) == 0

    assert capsys.readouterr().out.splitlines()[2:4] == [
        "Synthetic League (2026): Synthetic Squad",
        f"  {expected}",
    ]


@pytest.mark.parametrize(
    "standings",
    [
        # The user falls below teams 5 and 6, so the standings would pair the rival with
        # the user and team 5 with team 6.
        {0: {"wins": 4, "losses": 9}},
        # Team 3 falls to the bottom, so its bye belongs to the rival.
        {2: {"wins": 1, "losses": 13}},
    ],
)
def test_a_re_seeding_bracket_the_standings_do_not_seed_gives_no_title_chance(
    sleeper: FakeSleeper,
    settings: Settings,
    capsys: pytest.CaptureFixture[str],
    standings: dict[int, dict[str, int]],
) -> None:
    six_reseeding(sleeper)
    rosters = sleeper.routes[f"/league/{LEAGUE_ID}/rosters"]
    for index, record in standings.items():
        rosters[index]["settings"] = rosters[index]["settings"] | record

    assert run(sleeper, settings, "--league", LEAGUE_ID) == 0

    assert f"  {playoffs_report.RESEEDS}\n" in capsys.readouterr().out


def unsourced(**decided: dict[str, Any]) -> list[dict[str, Any]]:
    """`six_reseeding`'s bracket with its later rounds naming neither where their teams come
    from nor, but for the teams on a bye, the teams. `decided` adds fields to a match by its
    number, such as `m2={"w": 1, "l": 5}`."""
    matches: list[dict[str, Any]] = [
        {"r": 1, "m": 1, "t1": 2, "t2": 6},
        {"r": 1, "m": 2, "t1": 1, "t2": 5},
        {"r": 2, "m": 3, "t1": 3},
        {"r": 2, "m": 4, "t1": 4},
        {"r": 2, "m": 5, "p": 5},
        {"r": 3, "m": 6, "p": 1},
        {"r": 3, "m": 7, "p": 3},
    ]
    return [found | decided.get(f"m{found['m']}", {}) for found in matches]


# Where the user stands in the bracket, with where a team still in is told it is out (#390).
STILL_IN = {
    "a game to play": {},
    "a bye": {"m2": {"t1": 4}, "m4": {"t1": 1}},
    "won": {"m2": {"w": 1, "l": 5}},
}
# Where the user's place is known whatever the later rounds name.
KNOWN = {
    "lost": ({"m2": {"w": 5, "l": 1}}, playoffs_report.OUT),
    "won the title": (
        {
            "m1": {"w": 2, "l": 6},
            "m2": {"w": 1, "l": 5},
            "m3": {"t2": 2, "w": 3, "l": 2},
            "m4": {"t2": 1, "w": 1, "l": 4},
            "m6": {"t1": 3, "t2": 1, "w": 1, "l": 3},
        },
        playoffs_report.YOU_WON,
    ),
}
# A bracket followed as Sleeper draws it, and one that re-seeds in a league with divisions,
# whose seeds cannot be read, with what a team still in is told of each.
SEEDING = {
    "as drawn": ({"playoff_seed_type": 0}, playoffs_report.UNSOURCED),
    "re-seeded": ({"divisions": 2}, playoffs_report.RESEEDS_DIVISIONS),
}


@pytest.mark.parametrize("seeding", SEEDING)
@pytest.mark.parametrize("where", STILL_IN)
def test_a_team_still_in_is_not_told_it_is_out_where_later_rounds_name_nobody(
    sleeper: FakeSleeper,
    settings: Settings,
    capsys: pytest.CaptureFixture[str],
    seeding: str,
    where: str,
) -> None:
    changed, expected = SEEDING[seeding]
    six_reseeding(sleeper)
    league_settings(sleeper, **changed)
    sleeper.routes[BRACKET] = unsourced(**STILL_IN[where])

    assert run(sleeper, settings, "--league", LEAGUE_ID) == 0

    out = capsys.readouterr().out
    assert out.splitlines()[2:4] == ["Synthetic League (2026): Synthetic Squad", f"  {expected}"]
    assert playoffs_report.OUT not in out


@pytest.mark.parametrize("seeding", SEEDING)
@pytest.mark.parametrize("where", KNOWN)
def test_a_team_out_or_the_winner_is_still_told_so_where_later_rounds_name_nobody(
    sleeper: FakeSleeper,
    settings: Settings,
    capsys: pytest.CaptureFixture[str],
    seeding: str,
    where: str,
) -> None:
    decided, expected = KNOWN[where]
    six_reseeding(sleeper)
    league_settings(sleeper, **SEEDING[seeding][0])
    sleeper.routes[BRACKET] = unsourced(**decided)

    assert run(sleeper, settings, "--league", LEAGUE_ID) == 0

    assert capsys.readouterr().out.splitlines()[2:4] == [
        "Synthetic League (2026): Synthetic Squad",
        f"  {expected}",
    ]


# Two semifinals, the user's against team 3 and the rival's against team 4, and a final and a
# game for third place that name neither their teams nor where they come from.
UNSOURCED_FOUR = [
    {"r": 1, "m": 1, "t1": 1, "t2": 3},
    {"r": 1, "m": 2, "t1": 2, "t2": 4},
    {"r": 2, "m": 3, "p": 1},
    {"r": 2, "m": 4, "p": 3},
]


@pytest.mark.parametrize("seed_type", [0, RESEEDED], ids=["as drawn", "re-seeded"])
@pytest.mark.parametrize(
    ("decided", "expected"),
    [
        ({}, playoffs_report.UNSOURCED),
        ({0: {"w": 1, "l": 3}}, playoffs_report.UNSOURCED),
        ({0: {"w": 3, "l": 1}}, playoffs_report.OUT),
        (
            {0: {"w": 1, "l": 3}, 1: {"w": 2, "l": 4}, 2: {"t1": 1, "t2": 2, "w": 1, "l": 2}},
            playoffs_report.YOU_WON,
        ),
    ],
    ids=["a game to play", "won", "lost", "won the title"],
)
def test_two_rounds_whose_final_names_nobody_tell_only_who_is_known_to_be_out(  # noqa: PLR0913, PLR0917 - the fixtures and the cases' parts
    sleeper: FakeSleeper,
    settings: Settings,
    capsys: pytest.CaptureFixture[str],
    seed_type: int,
    decided: dict[int, dict[str, int]],
    expected: str,
) -> None:
    """Re-seeding two rounds changes no game, so a league that re-seeds them is told the same."""
    league_settings(sleeper, playoff_teams=4, playoff_seed_type=seed_type)
    sleeper.routes[BRACKET] = [
        found | decided.get(index, {}) for index, found in enumerate(UNSOURCED_FOUR)
    ]

    assert run(sleeper, settings, "--league", LEAGUE_ID) == 0

    assert capsys.readouterr().out.splitlines()[2:4] == [
        "Synthetic League (2026): Synthetic Squad",
        f"  {expected}",
    ]


@pytest.mark.parametrize(
    ("teams", "matches"),
    [
        (4, [UNSOURCED_FOUR[0] | {"w": 3, "l": 1}, *UNSOURCED_FOUR[1:]]),
        (6, unsourced(m2={"w": 5, "l": 1})),
    ],
    ids=["a final that names nobody", "round 2 names only the teams on a bye"],
)
def test_a_team_that_is_out_sees_no_bye_sleeper_s_bracket_does_not_give(
    sleeper: FakeSleeper,
    settings: Settings,
    capsys: pytest.CaptureFixture[str],
    teams: int,
    matches: list[dict[str, Any]],
) -> None:
    """The bracket stops at the last round whose teams are known (#423)."""
    six_reseeding(sleeper)
    league_settings(sleeper, playoff_teams=teams, playoff_seed_type=0)
    sleeper.routes[BRACKET] = matches

    assert run(sleeper, settings, "--league", LEAGUE_ID) == 0

    out = capsys.readouterr().out
    assert f"  {playoffs_report.OUT}\n" in out
    lines = out.split(f"  {BRACKET_LEAD}\n")[1].split("\n\n")[0].splitlines()
    assert [line.split(":")[0] for line in lines] == ["    Round 1, in week 15"] * 2
    assert "without a game" not in "".join(lines)


def first_seed(sleeper: FakeSleeper, **settings: Any) -> None:
    """The made-up teams of `six_reseeding` with the user as the first seed, on a bye beside team
    3, and round 2 laid out with no team set, as Sleeper may until round 1 is over."""
    six_reseeding(sleeper)
    league_settings(sleeper, **settings)
    roster = sleeper.routes[f"/league/{LEAGUE_ID}/rosters"][0]
    roster["settings"] = roster["settings"] | {"wins": 13, "losses": 1}
    sleeper.routes[f"/league/{LEAGUE_ID}/matchups/15"][0]["matchup_id"] = None
    sleeper.routes[BRACKET] = [
        {"r": 1, "m": 1, "t1": 4, "t2": 6},
        {"r": 1, "m": 2, "t1": 2, "t2": 5},
        {"r": 2, "m": 3, "t1": None, "t2": None},
        {"r": 2, "m": 4, "t1": None, "t2": None},
        {"r": 3, "m": 6, "t1": None, "t2": None, "p": 1},
    ]


# What keeps the re-seeding from being followed, so that the byes are not read from the seeds.
UNFOLLOWED = [{"divisions": 2}, {"playoff_teams": None}]


@pytest.mark.parametrize("settings_changed", UNFOLLOWED)
@pytest.mark.parametrize("first_week", [15, 16])
def test_a_team_that_may_have_a_bye_is_not_said_to_be_out_of_the_bracket(
    sleeper: FakeSleeper,
    settings: Settings,
    capsys: pytest.CaptureFixture[str],
    settings_changed: dict[str, Any],
    first_week: int,
) -> None:
    first_seed(sleeper, playoff_week_start=first_week, **settings_changed)
    if first_week > 15:
        # The regular season's last week, when every team has a game.
        sleeper.routes[f"/league/{LEAGUE_ID}/matchups/15"][0]["matchup_id"] = 1

    assert run(sleeper, settings, "--league", LEAGUE_ID) == 0

    out = capsys.readouterr().out
    assert f"  {playoffs_report.BYES_UNNAMED}\n" in out
    assert "not in the playoff bracket" not in out
    # The bracket is still shown.
    assert f"  Round 1, in week {first_week}: " in out


@pytest.mark.parametrize("settings_changed", UNFOLLOWED)
@pytest.mark.parametrize("known_by", ["a game this week", "the byes named"])
def test_a_team_that_cannot_have_a_bye_is_said_to_be_out_of_the_bracket(
    sleeper: FakeSleeper,
    settings: Settings,
    capsys: pytest.CaptureFixture[str],
    settings_changed: dict[str, Any],
    known_by: str,
) -> None:
    first_seed(sleeper, **settings_changed)
    if known_by == "a game this week":
        # A game among the teams that missed the playoffs. A team on a bye has none.
        sleeper.routes[f"/league/{LEAGUE_ID}/matchups/15"][0]["matchup_id"] = 3
    else:
        sleeper.routes[BRACKET][2] |= {"t1": 3}
        sleeper.routes[BRACKET][3] |= {"t1": 7}

    assert run(sleeper, settings, "--league", LEAGUE_ID) == 0

    out = capsys.readouterr().out
    assert f"  {playoffs_report.NOT_IN}\n" in out


def test_a_team_without_players_has_no_chance_to_give(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    sleeper.routes[f"/league/{LEAGUE_ID}/rosters"][0] |= {
        "starters": [],
        "players": [],
        "reserve": [],
    }

    assert run(sleeper, settings, "--league", LEAGUE_ID) == 0

    assert f"  {playoffs_report.NO_PLAYERS}\n" in capsys.readouterr().out


def test_once_the_final_is_decided_its_winner_is_named(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    sleeper.routes[BRACKET] = [FINAL[0] | {"w": 2, "l": 1}]

    assert run(sleeper, settings, "--league", LEAGUE_ID) == 0

    out = capsys.readouterr().out
    assert "  Rival Manager won the title.\n" in out
    assert TABLE_LEAD not in out


@pytest.mark.parametrize("players", [True, False], ids=["with players", "without"])
def test_a_finished_league_s_winner_is_named_whether_or_not_your_team_has_players(
    sleeper: FakeSleeper,
    settings: Settings,
    capsys: pytest.CaptureFixture[str],
    players: bool,
) -> None:
    """Sleeper can show a team without players once its league is over (#396)."""
    for found in (
        sleeper.routes[f"/user/{USER_ID}/leagues/nfl/2026"][0],
        sleeper.routes[f"/league/{LEAGUE_ID}"],
    ):
        found["status"] = "complete"
    sleeper.routes[BRACKET] = [FINAL[0] | {"w": 2, "l": 1}]
    if not players:
        lists = {"starters": [], "players": [], "reserve": []}
        sleeper.routes[f"/league/{LEAGUE_ID}/rosters"][0] |= lists

    assert run(sleeper, settings, "--league", LEAGUE_ID) == 0

    out = capsys.readouterr().out
    assert "  Rival Manager won the title.\n" in out
    assert playoffs_report.NO_PLAYERS not in out


@pytest.mark.parametrize(
    ("first_week", "bracket"),
    [(15, FINAL), (16, FINAL), (15, [])],
    ids=["an undecided final", "before its playoffs", "no bracket"],
)
def test_a_team_without_players_gets_no_chance_from_a_finished_league_without_a_winner(
    sleeper: FakeSleeper,
    settings: Settings,
    capsys: pytest.CaptureFixture[str],
    first_week: int,
    bracket: list[dict[str, Any]],
) -> None:
    """A chance would be worked out from a lineup of nobody."""
    league_settings(sleeper, playoff_week_start=first_week)
    for found in (
        sleeper.routes[f"/user/{USER_ID}/leagues/nfl/2026"][0],
        sleeper.routes[f"/league/{LEAGUE_ID}"],
    ):
        found["status"] = "complete"
    sleeper.routes[BRACKET] = bracket
    lists = {"starters": [], "players": [], "reserve": []}
    sleeper.routes[f"/league/{LEAGUE_ID}/rosters"][0] |= lists

    assert run(sleeper, settings, "--league", LEAGUE_ID) == 0

    out = capsys.readouterr().out
    assert f"  {LISTED_COMPLETE}\n" in out
    assert "Chance to" not in out.split("The chance to make the playoffs plays out")[0]


def test_a_week_without_games_is_refused_without_offering_another(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    sleeper.routes["/state/nfl"] |= {"week": 18}

    assert run(sleeper, settings) == 1

    assert capsys.readouterr().err == (
        "error: the schedule has no regular-season games in week 18 of 2026.\n"
    )


def before_the_playoffs(sleeper: FakeSleeper, **settings: Any) -> None:
    """The made-up league's last week of the regular season is this one: one place to win."""
    league_settings(sleeper, **({"playoff_week_start": 16, "playoff_teams": 1} | settings))
    sleeper.routes[BRACKET] = None


def test_before_the_playoffs_the_game_this_week_decides_who_makes_them(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    # Both made-up teams are 8-5-1 with the same points, so this week's game decides it.
    before_the_playoffs(sleeper)

    assert run(sleeper, settings, "--league", LEAGUE_ID) == 0

    # The exact chance to win the game is 6.6%, which `matchups` shows as 7%; the simulation
    # comes to 6.5%, within its reach of that, and shows 6%.
    assert capsys.readouterr().out.splitlines()[2:10] == [
        "Synthetic League (2026): Synthetic Squad",
        "  Chance to make the playoffs: 6%.",
        "  1 of 2 teams make it, after the games of week 15.",
        f"  {RACE_LEAD}",
        "    Team                                      Record    Points  Playoffs",
        "    Rival Manager                              8-5-1   1450.62       94%",
        "    Synthetic Squad (you)                      8-5-1   1450.62        6%",
        f"  {playoffs_report.NO_BRACKET}",
    ]


def test_a_place_decided_by_one_game_is_the_chance_to_win_it(sleeper: FakeSleeper) -> None:
    before_the_playoffs(sleeper)
    with sleeper.client() as client:
        user, _, leagues = fetch_leagues(client, "test_manager")
        entry = fetch_lineups(client, user, leagues[:1])[0]
        context = Week(client, user, Projector(later_weeks()), client.players(), 2026, 15, FRIDAY)

        race = team_playoffs(context, entry).race
        matchup = team_matchup(context, entry).outlook

    assert race is not None
    assert matchup is not None
    # Within the simulation's reach of the exact chance to win the game.
    assert race.odds.made[1] == pytest.approx(matchup.chance, abs=0.01)


def test_a_place_no_other_team_can_reach_is_certain(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    before_the_playoffs(sleeper, playoff_teams=2)
    sleeper.routes[BRACKET] = [FINAL[0] | {"t1": 2, "t2": 1}]

    assert run(sleeper, settings, "--league", LEAGUE_ID) == 0

    out = capsys.readouterr().out
    assert "  Chance to make the playoffs: 100%.\n" in out
    assert "  Chance to win the title: " in out


def test_a_bracket_sleeper_has_not_filled_yet_gives_no_title_chance(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    before_the_playoffs(sleeper, playoff_teams=2)
    sleeper.routes[BRACKET] = [{"r": 1, "m": 1, "t1": None, "t2": None, "p": 1}]

    assert run(sleeper, settings, "--league", LEAGUE_ID) == 0

    out = capsys.readouterr().out
    assert "  Chance to make the playoffs: 100%.\n" in out
    assert f"  {playoffs_report.NO_BRACKET}\n" in out
    assert "Chance to win the title" not in out


def test_once_this_week_is_counted_the_regular_season_is_over(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    before_the_playoffs(sleeper)
    for roster in sleeper.routes[f"/league/{LEAGUE_ID}/rosters"]:
        roster["settings"] = roster["settings"] | {"wins": 9}

    assert run(sleeper, settings, "--league", LEAGUE_ID) == 0

    out = capsys.readouterr().out
    assert "Chance to make the playoffs" not in out
    assert f"  {playoffs_report.NO_BRACKET}\n" in out


def unpaired(sleeper: FakeSleeper) -> None:
    sleeper.routes[f"/league/{LEAGUE_ID}/matchups/15"][1]["matchup_id"] = None


def alone(sleeper: FakeSleeper) -> None:
    """Each team in a game of its own, as in a league without head-to-head games."""
    sleeper.routes[f"/league/{LEAGUE_ID}/matchups/15"][1]["matchup_id"] = 2


def uneven(sleeper: FakeSleeper) -> None:
    sleeper.routes[f"/league/{LEAGUE_ID}/rosters"][1]["settings"]["wins"] = 9


def unseeded(sleeper: FakeSleeper) -> None:
    sleeper.routes[BRACKET] = [{"r": 1, "m": 1, "t1": 2, "t2": 3}]


def nothing(_: FakeSleeper) -> None:
    pass


@pytest.mark.parametrize(
    ("settings_changed", "change", "expected"),
    [
        ({"divisions": 2}, nothing, playoffs_report.RACE_DIVISIONS),
        ({"playoff_teams": None}, nothing, playoffs_report.RACE_NO_SPOTS),
        ({}, uneven, playoffs_report.RACE_UNEVEN),
        ({}, unpaired, playoffs_report.race_no_games(15)),
        ({}, alone, playoffs_report.race_no_games(15)),
        ({}, unseeded, playoffs_report.RACE_SEEDS),
    ],
)
def test_a_race_without_a_chance_to_give_says_why(  # noqa: PLR0913, PLR0917 - the fixtures and the cases' parts
    sleeper: FakeSleeper,
    settings: Settings,
    capsys: pytest.CaptureFixture[str],
    settings_changed: dict[str, Any],
    change: Callable[[FakeSleeper], None],
    expected: str,
) -> None:
    before_the_playoffs(sleeper, **settings_changed)
    change(sleeper)

    assert run(sleeper, settings, "--league", LEAGUE_ID) == 0

    assert capsys.readouterr().out.splitlines()[2:4] == [
        "Synthetic League (2026): Synthetic Squad",
        f"  {expected}",
    ]


def test_a_team_whose_roster_has_gone_is_not_in_the_bracket(sleeper: FakeSleeper) -> None:
    with sleeper.client() as client:
        user, _, leagues = fetch_leagues(client, "test_manager")
        entry = fetch_lineups(client, user, leagues[:1])[0]
    # The roster changes hands after the lineup was read.
    sleeper.routes[f"/league/{LEAGUE_ID}/rosters"][0]["owner_id"] = "someone-else"
    with sleeper.client() as client:
        context = Week(client, user, Projector(later_weeks()), client.players(), 2026, 15, FRIDAY)

        found = team_playoffs(context, entry)

    assert (found.outlook, found.skipped) == (None, playoffs_report.NOT_IN)


def four_teams(sleeper: FakeSleeper) -> None:
    """Two more made-up teams with nobody on them, and the rival ahead on points.

    Team 3 leads at 9-5 and the rival is second on points at 8-5-1, so Sleeper's final is
    theirs, but this week's games still to play can change it.
    """
    before_the_playoffs(sleeper, playoff_teams=2)
    rosters = sleeper.routes[f"/league/{LEAGUE_ID}/rosters"]
    rosters[1]["settings"] = rosters[1]["settings"] | {"fpts": 1460, "fpts_decimal": 0}
    for roster_id, wins, points in ((3, 9, 1300), (4, 2, 1100)):
        rosters.append(
            roster_json(
                roster_id=roster_id,
                owner_id=None,
                starters=[],
                players=[],
                reserve=[],
                settings={"wins": wins, "losses": 14 - wins, "ties": 0, "fpts": points},
            )
        )
        sleeper.routes[f"/league/{LEAGUE_ID}/matchups/15"].append(
            {"roster_id": roster_id, "matchup_id": 2, "points": 0.0, "starters": [], "players": []}
        )
    sleeper.routes[BRACKET] = [{"r": 1, "m": 1, "t1": 3, "t2": 2, "p": 1}]


def test_before_the_playoffs_a_re_seeding_bracket_gives_no_title_chance(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    """The user is fifth, outside the bracket now, and may still make it this week."""
    before_the_playoffs(sleeper, playoff_teams=4, playoff_seed_type=RESEEDED)
    rosters = sleeper.routes[f"/league/{LEAGUE_ID}/rosters"]
    rosters[1]["settings"] = rosters[1]["settings"] | {"fpts": 1460, "fpts_decimal": 0}
    for roster_id, wins, points, matchup in (
        (3, 10, 1500, 2),
        (4, 10, 1400, 2),
        (5, 9, 1300, 3),
        (6, 2, 1100, 3),
    ):
        rosters.append(
            roster_json(
                roster_id=roster_id,
                owner_id=None,
                starters=[],
                players=[],
                reserve=[],
                settings={"wins": wins, "losses": 14 - wins, "ties": 0, "fpts": points},
            )
        )
        sleeper.routes[f"/league/{LEAGUE_ID}/matchups/15"].append(
            {"roster_id": roster_id, "matchup_id": matchup, "points": 0.0, "starters": []}
            | {"players": []}
        )
    # Sleeper's bracket from the standings now: the third and fourth seeds meet, the second
    # seed meets the winner, and the first seed meets the winner of that in the final.
    sleeper.routes[BRACKET] = [
        {"r": 1, "m": 1, "t1": 5, "t2": 2},
        {"r": 2, "m": 2, "t1": 4, "t2": None, "t2_from": {"w": 1}},
        {"r": 3, "m": 3, "t1": 3, "t2": None, "t2_from": {"w": 2}, "p": 1},
    ]

    assert run(sleeper, settings, "--league", LEAGUE_ID) == 0

    out = capsys.readouterr().out
    assert "  Chance to make the playoffs: " in out
    assert f"  {playoffs_report.RESEEDS_ROUNDS}\n" in out
    assert "Chance to win the title" not in out


def test_a_team_outside_the_bracket_now_has_a_chance_at_the_title(
    sleeper: FakeSleeper, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    four_teams(sleeper)

    assert run(sleeper, settings, "--league", LEAGUE_ID) == 0

    # The user makes the final only by beating the rival this week, and then meets team 3,
    # which has nobody to score: the chance at the title is the chance to make it.
    lines = capsys.readouterr().out.splitlines()
    assert lines[4:15] == [
        "  2 of 4 teams make it, after the games of week 15.",
        f"  {RACE_LEAD}",
        "    Team                                      Record    Points  Playoffs",
        "    Team 3                                       9-5   1300.00      >99%",
        "    Rival Manager                              8-5-1   1460.00       93%",
        "    Synthetic Squad (you)                      8-5-1   1450.62        7%",
        "    Team 4                                      2-12   1100.00        0%",
        "  Chance to win the title: 7%. Chance to reach the final: 7%.",
        f"  {TABLE_LEAD}",
        "    Team                                      Final  Title",
        "    Rival Manager                               93%    93%",
    ]
    assert lines[16] == "    Team 3                                     >99%    <1%"
    assert lines[17].startswith("  The playoffs start in week 16. The chance to win the title")


def draft_places(
    sleeper: FakeSleeper, season: int = 2027, *, begun: bool = True
) -> DraftStandings | None:
    """Where each team's picks in the next rookie draft are likely to fall, in week 15."""
    with sleeper.client() as client:
        user, _, leagues = fetch_leagues(client, "test_manager")
        league = leagues[0]
        context = Week(client, user, Projector(later_weeks()), client.players(), 2026, 15, FRIDAY)
        rosters = client.rosters(league.league_id)
        names = team_names(client, league, rosters)
        return _draft_standings(context, league, rosters, names, season, begun=begun)


def test_the_next_draft_s_places_play_out_the_regular_season_s_weeks_left(
    sleeper: FakeSleeper,
) -> None:
    """The game this week decides who finishes first, and so who picks last."""
    before_the_playoffs(sleeper)

    found = draft_places(sleeper)

    assert found is not None
    assert found.season == 2027
    # As the race gives it: the owner finishes first about 6.5% of the time.
    assert found.finishes[1][1] == pytest.approx(0.065, abs=0.01)
    assert found.finishes[1][1] + found.finishes[2][1] == pytest.approx(1.0)
    assert found.chances(1, 2) == ((1, found.finishes[1][2]), (2, found.finishes[1][1]))


@pytest.mark.parametrize("change", [uneven, unpaired], ids=["uneven", "unpaired"])
def test_standings_that_cannot_be_played_out_place_no_pick(
    sleeper: FakeSleeper, change: Callable[[FakeSleeper], None]
) -> None:
    before_the_playoffs(sleeper)
    change(sleeper)

    assert draft_places(sleeper) is None


def test_this_season_s_standings_place_only_the_next_season_s_draft(sleeper: FakeSleeper) -> None:
    before_the_playoffs(sleeper)

    assert draft_places(sleeper, 2028) is None
    assert draft_places(sleeper, 2026) is None


@pytest.mark.parametrize("previous", [None, "123"], ids=["not renewed", "previous gone"])
def test_before_a_season_only_a_renewed_league_has_last_season_s_standings(
    sleeper: FakeSleeper, previous: str | None
) -> None:
    for league in [
        sleeper.routes[f"/league/{LEAGUE_ID}"],
        *sleeper.routes[f"/user/{USER_ID}/leagues/nfl/{SEASON}"],
    ]:
        league["previous_league_id"] = previous

    assert draft_places(sleeper, 2026, begun=False) is None
