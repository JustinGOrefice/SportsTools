"""Which weeks count for a team in a league with playoffs, by the owner's rule: those in which
it may play on the way to the title or for third place, and none once it can play for neither,
or can no longer make the playoffs. Against the fake Sleeper and synthetic data: nothing here
is real league data.
"""

from collections.abc import Iterable, Mapping
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from sportstools import cli
from sportstools.cli import main
from sportstools.config import Settings
from sportstools.lineup import playoffs_report
from sportstools.lineup.playoffs import EVERY_WEEK, Out, TeamWeeks
from sportstools.lineup.report import html_prose
from sportstools.projections.models import Dataset, Schedule
from sportstools.projections.sources import BASELINE
from sportstools.sleeper.models import RESEEDED, TWO_WEEK_ROUNDS
from sportstools.waivers.report import (
    INTRO,
    NO_DROP,
    NO_STASH,
    OUT_NO_BID,
    OUT_STASHES_NOTE,
    STASHES_INTRO,
    idle_line,
    later_only,
    no_move,
    no_moves,
    roster_locked,
    roster_will_lock,
)
from sportstools.waivers.targets import WaiverAdvice
from sportstools.weekly import (
    ONLY_DYNASTY,
    _ahead,
    _team_weeks,
    team_playoffs,
    team_values,
    team_waivers,
)
from tests.api.builders import ReviewRecorder, make_client, make_engine, make_settings
from tests.fakes import LEAGUE_ID, FakeSleeper, guillotine_json
from tests.playoff_league import (
    BRACKET,
    FOUR,
    LEAGUE,
    ROSTERS,
    SIX,
    Bracket,
    Pairs,
    in_order,
    playoff_dataset,
    playoff_league,
    record,
    swapped,
    unsourced,
    week_of,
    without,
)
from tests.test_cli_matchups import FRIDAY
from tests.test_cli_weights import counting, section

# The day after week 15's last game, before Sleeper moves on to week 16.
MONDAY = datetime.fromisoformat("2026-12-21T12:00:00+00:00")
WEEK = timedelta(weeks=1)

NO_PLACE = TeamWeeks(out=Out.PLACES)
NO_PLAYOFFS = TeamWeeks(out=Out.PLAYOFFS)
# Every week but week 15.
BYE = TeamWeeks(idle=(15,))

# Week 15 with six teams in the playoffs: the first round, byes for teams 1 and 2, and a game
# in the bracket of the teams that missed them.
FIRST_ROUND: Pairs = [(3, 6), (4, 5), (7, 8)]
# Week 15 with four, and two games in that bracket.
SEMIFINALS: Pairs = [(1, 4), (2, 3), (5, 6), (7, 8)]
FOUR_TEAMS: dict[str, Any] = {"playoff_teams": 4}


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    # The figures these tests check were worked out with the baseline's projections.
    return Settings(
        sleeper_username="test_manager", cache_dir=tmp_path / "cache", projection_source=BASELINE
    )


@pytest.fixture(autouse=True)
def friday(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cli, "current_time", lambda: FRIDAY)


def counted(
    fake: FakeSleeper,
    team: int = 1,
    *,
    week: int = 15,
    now: datetime = FRIDAY,
    current: int | None = None,
) -> TeamWeeks:
    """Which of the weeks from `week` on count for a team of the made-up league."""
    context, entry = week_of(fake, week=week, now=now, current=current)
    rosters = context.client.rosters(LEAGUE_ID)
    mine = next(roster for roster in rosters if roster.roster_id == team)
    return _team_weeks(context, entry.league, rosters, mine, _ahead(context, entry.league))


def each(fake: FakeSleeper, teams: Iterable[int], **when: Any) -> dict[int, TeamWeeks]:
    """`counted` for each of some teams."""
    return {team: counted(fake, team, **when) for team in teams}


def by_team(groups: Mapping[TeamWeeks, Iterable[int]]) -> dict[int, TeamWeeks]:
    """What `each` gives when the teams of each group get what it is under."""
    return {team: found for found, teams in groups.items() for team in teams}


def advice_for(fake: FakeSleeper, *, week: int = 15, now: datetime = FRIDAY) -> WaiverAdvice:
    context, entry = week_of(fake, week=week, now=now)
    advice = team_waivers(context, entry, {})
    assert advice is not None
    return advice


def pairs_of(advice: WaiverAdvice) -> list[tuple[str, str | None]]:
    return [
        (target.player.name, target.drop.name if target.drop else None) for target in advice.targets
    ]


def waivers(fake: FakeSleeper, settings: Settings, *argv: str) -> None:
    """Run the command, which has to end well."""
    code = main(
        ["waivers", "--league", LEAGUE_ID, *argv],
        settings=settings,
        client=fake.client(),
        dataset=playoff_dataset(),
    )
    assert code == 0


def six(bracket: Bracket | None = SIX, **options: Any) -> FakeSleeper:
    """The made-up league of eight with six in the playoffs, seeded by their ids."""
    chosen: dict[str, Any] = {"pairs": {15: FIRST_ROUND}, "records": in_order(8)} | options
    return playoff_league(bracket, **chosen)


def four(bracket: Bracket = FOUR, **options: Any) -> FakeSleeper:
    """The same with four in the playoffs, so that week 15 has the semifinals."""
    chosen: dict[str, Any] = {"pairs": {15: SEMIFINALS}, "records": in_order(8)} | options
    return playoff_league(bracket, **FOUR_TEAMS, **chosen)


def scores(*won: int, teams: int = 8) -> dict[int, float]:
    """A week's points: 120 for each team in `won`, and 100 for every other one."""
    return {team: 120.0 if team in won else 100.0 for team in range(1, teams + 1)}


# The weeks that count, from the bracket.


def test_a_bye_week_counts_nothing_and_the_weeks_after_it_count() -> None:
    fake = six()

    found = each(fake, range(1, 9))

    # Teams 1 and 2 have byes, 3 to 6 play in week 15, and 7 and 8 missed the playoffs.
    expected = by_team({BYE: (1, 2), EVERY_WEEK: (3, 4, 5, 6), NO_PLACE: (7, 8)})
    assert found == expected


# A league that re-seeds and has divisions, so that its seeds cannot be read.
UNREAD_SEEDS = {"playoff_seed_type": RESEEDED, "divisions": 2}


def two_weeks_a_round(bracket: Bracket = SIX, **options: Any) -> FakeSleeper:
    """Rounds in weeks 12 and 13, 14 and 15, and 16 and 17, after 11 weeks of games."""
    return six(
        bracket,
        pairs={12: FIRST_ROUND, 13: FIRST_ROUND},
        records={team: record(11 - team, team) for team in range(1, 9)},
        playoff_week_start=12,
        playoff_round_type=TWO_WEEK_ROUNDS,
        **options,
    )


@pytest.mark.parametrize(
    ("bracket", "seeding"),
    [(SIX, {}), (SIX, UNREAD_SEEDS), (unsourced(SIX), {}), (unsourced(SIX), UNREAD_SEEDS)],
    ids=["drawn", "seeds not read", "drawn, no bye named", "seeds not read, no bye named"],
)
def test_both_weeks_of_a_bye_in_a_round_over_two_count_nothing(
    bracket: Bracket, seeding: dict[str, int]
) -> None:
    fake = two_weeks_a_round(bracket, **seeding)

    first = counted(fake, week=12, now=FRIDAY - 3 * WEEK)
    second = counted(fake, week=13, now=FRIDAY - 2 * WEEK)

    assert (first.idle, second.idle) == ((12, 13), (13,))
    assert (first.out, second.out) == (None, None)


def test_a_first_round_with_a_side_still_open_says_nothing_of_a_team_in_no_match() -> None:
    # Team 6 is not in its match yet, though Sleeper gives it the game, so any team in none may
    # be the one that is missing.
    bracket = [match | {"t2": None} if match["m"] == 1 else match for match in unsourced(SIX)]

    fake, now = two_weeks_a_round(bracket), FRIDAY - 3 * WEEK

    first = each(fake, (1, 3, 6, 7), week=12, now=now)
    later = each(fake, (1, 3, 6, 7), week=14, now=now, current=12)

    # Sleeper lists no game for team 1 in week 12.
    assert first == {1: TeamWeeks(idle=(12,)), 3: EVERY_WEEK, 6: EVERY_WEEK, 7: EVERY_WEEK}
    assert later == dict.fromkeys((1, 3, 6, 7), EVERY_WEEK)


def test_a_team_that_lost_a_semifinal_plays_for_third_place() -> None:
    # Teams 1 and 2 won in week 15 and Sleeper has set the next round's games.
    bracket = [
        FOUR[0] | {"w": 1, "l": 4},
        FOUR[1] | {"w": 2, "l": 3},
        FOUR[2] | {"t1": 1, "t2": 2},
        FOUR[3] | {"t1": 4, "t2": 3},
    ]
    pairs = {15: SEMIFINALS, 16: [(1, 2), (3, 4), (5, 6), (7, 8)]}
    points = {15: scores(1, 2)}
    fake = four(bracket, week=16, pairs=pairs, points=points)
    no_third = four(without(bracket, 4), week=16, pairs=pairs, points=points)
    now = FRIDAY + WEEK

    found = each(fake, range(1, 9), week=16, now=now)
    without_it = each(no_third, range(1, 9), week=16, now=now)

    expected = by_team({EVERY_WEEK: (1, 2, 3, 4), NO_PLACE: (5, 6, 7, 8)})
    # Where the bracket has no such game, a loss before the final is the end.
    ended = by_team({EVERY_WEEK: (1, 2), NO_PLACE: range(3, 9)})
    assert found == expected
    assert without_it == ended


def after_round_one(*, filled: bool) -> tuple[Bracket, dict[str, Any]]:
    """The six-team league in week 16, after teams 3 and 4 won in week 15: the semifinals, the
    fifth-place game between teams 5 and 6, and the other bracket's. Sleeper has set the
    round's games in the bracket where `filled`, and not yet otherwise."""
    pairs = {15: FIRST_ROUND, 16: [(1, 4), (2, 3), (5, 6), (7, 8)]}
    bracket = SIX
    if filled:
        bracket = [
            SIX[0] | {"w": 3, "l": 6},
            SIX[1] | {"w": 4, "l": 5},
            SIX[2] | {"t2": 4},
            SIX[3] | {"t2": 3},
            SIX[4] | {"t1": 6, "t2": 5},
            *SIX[5:],
        ]
    return bracket, {"pairs": pairs, "points": {15: scores(3, 4)}}


@pytest.mark.parametrize("filled", [True, False])
def test_a_game_for_fifth_place_or_among_the_teams_that_missed_counts_nothing(filled: bool) -> None:
    bracket, options = after_round_one(filled=filled)
    fake = six(bracket, week=16, **options)

    found = each(fake, range(1, 9), week=16, now=FRIDAY + WEEK)

    # Every one of teams 5 to 8 has a game in week 16.
    expected = by_team({EVERY_WEEK: (1, 2, 3, 4), NO_PLACE: (5, 6, 7, 8)})
    assert found == expected


@pytest.mark.parametrize("won", [(1, 2), (4, 3), (1, 4, 2)], ids=["seeds", "upsets", "tie"])
def test_a_semifinal_that_is_over_before_sleeper_moves_on_leaves_all_four_a_game(
    won: tuple[int, ...],
) -> None:
    fake = four(points={15: scores(*won)})

    found = each(fake, range(1, 9), now=MONDAY)

    # A winner has the final to come, and a loser the game for third place.
    expected = by_team({EVERY_WEEK: (1, 2, 3, 4), NO_PLACE: (5, 6, 7, 8)})
    assert found == expected


def test_without_a_game_for_third_place_the_points_put_a_semifinal_s_loser_out() -> None:
    fake = four(without(FOUR, 4), points={15: scores(1, 2)})
    tied = four(without(FOUR, 4), points={15: scores(1, 4, 2)})
    unknown = four(without(FOUR, 4))
    for side in unknown.routes[f"{LEAGUE}/matchups/15"]:
        side["points"] = None

    during = each(fake, range(1, 5))
    after = each(fake, range(1, 5), now=MONDAY)
    level = each(tied, range(1, 5), now=MONDAY)
    unread = each(unknown, range(1, 5), now=MONDAY)

    everyone = by_team({EVERY_WEEK: range(1, 5)})
    # Until the games are over the points so far settle nothing, nor do level ones, nor none.
    assert (during, after) == (everyone, everyone | {3: NO_PLACE, 4: NO_PLACE})
    assert (level, unread) == (everyone | {3: NO_PLACE}, everyone)


def test_the_commissioner_s_correction_decides_a_round_that_is_over() -> None:
    fake = four(without(FOUR, 4), points={15: scores(4, 2)})
    for side in fake.routes[f"{LEAGUE}/matchups/15"]:
        if side["roster_id"] == 1:
            # Team 1 lost to team 4 by 100 to 120, and was given 30 points more.
            side["custom_points"] = 130.0

    found = each(fake, (1, 4), now=MONDAY)

    assert found == {1: EVERY_WEEK, 4: NO_PLACE}


@pytest.mark.parametrize("seeding", [0, RESEEDED], ids=["drawn", "re-seeding"])
def test_a_final_that_does_not_say_who_plays_in_it_puts_no_team_still_in_out(seeding: int) -> None:
    options: dict[str, Any] = {"playoff_seed_type": seeding, "points": {15: scores(1, 2)}}
    with_third = four(unsourced(FOUR), **options)
    final_alone = four(without(unsourced(FOUR), 4), **options)

    during = each(final_alone, range(1, 9))
    over = each(final_alone, range(1, 9), now=MONDAY)
    third = each(with_third, range(1, 9), now=MONDAY)

    expected = by_team({EVERY_WEEK: (1, 2, 3, 4), NO_PLACE: (5, 6, 7, 8)})
    assert during == expected
    assert over == expected | {3: NO_PLACE, 4: NO_PLACE}
    assert third == expected


def test_a_final_or_a_game_for_third_place_that_is_over_puts_nobody_out() -> None:
    bracket = [
        FOUR[0] | {"w": 1, "l": 4},
        FOUR[1] | {"w": 2, "l": 3},
        FOUR[2] | {"t1": 1, "t2": 2, "w": 2, "l": 1},
        FOUR[3] | {"t1": 4, "t2": 3, "w": 3, "l": 4},
    ]
    pairs = {15: SEMIFINALS, 16: [(1, 2), (3, 4), (5, 6), (7, 8)]}
    points = {15: scores(1, 2), 16: scores(2, 3)}
    fake = four(bracket, week=16, pairs=pairs, points=points)

    found = each(fake, range(1, 5), week=16, now=MONDAY + WEEK)

    expected = by_team({EVERY_WEEK: range(1, 5)})
    assert found == expected


def reseeding(bracket: Bracket = SIX, **options: Any) -> FakeSleeper:
    return six(bracket, playoff_seed_type=RESEEDED, **options)


def unnamed_byes() -> Bracket:
    """The six-team bracket of a league that re-seeds, before its first round is over, with
    neither the teams of the later rounds nor where they come from."""
    return unsourced(SIX)


def test_a_league_that_re_seeds_is_followed_by_its_seeds() -> None:
    fake, unnamed = reseeding(), reseeding(unnamed_byes())
    over = reseeding(points={15: scores(3, 4)})

    found = each(fake, range(1, 9))
    by_seed = each(unnamed, range(1, 9))
    after = each(over, range(1, 9), now=MONDAY)

    expected = by_team({BYE: (1, 2), EVERY_WEEK: (3, 4, 5, 6), NO_PLACE: (7, 8)})
    assert found == expected
    assert by_seed == expected
    assert after == expected | {5: NO_PLACE, 6: NO_PLACE}


def test_where_the_re_seeding_cannot_be_followed_only_a_loss_puts_a_team_out() -> None:
    # Two divisions, so the seeds cannot be read.
    unread = reseeding(points={15: scores(3, 4)}, divisions=2)
    unnamed = reseeding(unnamed_byes(), divisions=2)

    during = each(unread, range(1, 9))
    after = each(unread, range(1, 9), now=MONDAY)
    byes_unnamed = each(unnamed, range(1, 9))

    # Sleeper pairs teams 1 and 2 with nobody in week 15, which counts nothing even so.
    expected = by_team({BYE: (1, 2), EVERY_WEEK: (3, 4, 5, 6), NO_PLACE: (7, 8)})
    assert during == expected
    assert after == expected | {5: NO_PLACE, 6: NO_PLACE}
    # Teams 7 and 8 have a game in the first round's week, so neither can be on a bye.
    assert byes_unnamed == expected


def test_a_team_that_may_have_a_bye_nobody_has_named_is_not_out() -> None:
    # Sleeper pairs none of teams 1, 2, 7 and 8, and the bracket names neither bye.
    fake = six(unnamed_byes(), pairs={15: FIRST_ROUND[:2]})

    found = each(fake, (1, 2, 7, 8))

    expected = by_team({BYE: (1, 2, 7, 8)})
    assert found == expected


@pytest.mark.parametrize("current", [15, 16], ids=["round on", "round over"])
def test_a_team_that_missed_the_playoffs_is_out_whichever_later_week_is_asked_for(
    current: int,
) -> None:
    # Teams 7 and 8 play each other in the first round's week, so neither has a bye.
    fake = reseeding(unnamed_byes(), divisions=2)
    now = FRIDAY + (current - 15) * WEEK

    found = [each(fake, (1, 3, 7, 8), week=week, now=now, current=current) for week in (16, 17)]

    expected = by_team({EVERY_WEEK: (1, 3), NO_PLACE: (7, 8)})
    assert found == [expected, expected]


def unfilled() -> Bracket:
    """The bracket as Sleeper lays it out before it names anybody."""
    return [{"r": match["r"], "m": match["m"], "p": match.get("p")} for match in SIX]


@pytest.mark.parametrize("bracket", [None, [], unfilled()])
def test_without_a_bracket_to_read_only_a_week_with_no_game_counts_nothing(
    bracket: Bracket | None,
) -> None:
    fake = six(bracket)

    found = each(fake, (1, 3, 7))

    assert found == {1: BYE, 3: EVERY_WEEK, 7: EVERY_WEEK}


def test_without_the_week_s_games_to_read_every_week_the_bracket_leaves_open_counts() -> None:
    fake = six()
    del fake.routes[f"{LEAGUE}/matchups/15"]

    during = each(fake, (1, 3, 7))
    after = each(fake, (1, 3, 7), now=MONDAY)

    # The bracket names the bye and leaves out team 7. Once the round is over its points decide
    # who is left, and they cannot be read.
    assert during == {1: BYE, 3: EVERY_WEEK, 7: NO_PLACE}
    assert after == {1: EVERY_WEEK, 3: EVERY_WEEK, 7: EVERY_WEEK}


def test_a_bracket_that_re_seeding_cannot_pair_still_says_who_is_not_in_it() -> None:
    # A third match in the second round, which four teams cannot fill.
    fake = reseeding([*SIX, {"r": 2, "m": 8}])

    found = each(fake, (1, 3, 7))

    assert found == {1: BYE, 3: EVERY_WEEK, 7: NO_PLACE}


def test_with_results_still_to_come_in_only_a_week_with_no_game_counts_nothing() -> None:
    # One team's results do not add up to the whole regular season.
    fake = six(records=in_order(8) | {8: record(5, 8)})

    found = each(fake, (1, 3, 7))

    assert found == {1: BYE, 3: EVERY_WEEK, 7: EVERY_WEEK}


def test_the_last_week_with_no_game_leaves_a_team_nothing_to_play_for() -> None:
    # Week 17 is the final's, and Sleeper has no bracket to read.
    fake = six(None, week=17, pairs={17: [(1, 2), (3, 4)]})

    found = each(fake, (1, 5), week=17, now=FRIDAY + 2 * WEEK)

    assert found == {1: EVERY_WEEK, 5: NO_PLACE}


# What `playoffs` says of a team, and what counts for it.


@pytest.mark.parametrize("team", range(1, 9))
@pytest.mark.parametrize("over", [False, True])
def test_a_team_is_out_exactly_when_the_playoffs_page_says_so(team: int, over: bool) -> None:
    # The league with your team in each place of the bracket in turn, and the first round
    # either to come or over.
    bracket, options = after_round_one(filled=True) if over else (SIX, {})
    seeds = in_order(8)
    records = seeds | {1: seeds[team], team: seeds[1]}
    options["pairs"] = {
        week: [tuple({1: team, team: 1}.get(side, side) for side in pair) for pair in found]
        for week, found in options.get("pairs", {15: FIRST_ROUND}).items()
    }
    fake = six(
        swapped(bracket, 1, team),
        week=16 if over else 15,
        records=records,
        **options | {"points": {15: scores(*(1 if side == team else side for side in (3, 4)))}},
    )
    week, now = (16, FRIDAY + WEEK) if over else (15, FRIDAY)
    context, entry = week_of(fake, week=week, now=now)

    outlook = team_playoffs(context, entry).outlook
    found = counted(fake, week=week, now=now)

    assert outlook is not None
    where = playoffs_report.standing(outlook)
    assert (found.out is Out.PLACES) == (where in {playoffs_report.OUT, playoffs_report.NOT_IN})


def test_a_semifinal_s_loser_is_out_of_the_title_and_still_plays_for_third_place() -> None:
    pairs = {15: SEMIFINALS, 16: [(4, 2), (1, 3), (5, 6), (7, 8)]}
    fake = four(week=16, pairs=pairs, points={15: scores(4, 2)})
    now = FRIDAY + WEEK
    context, entry = week_of(fake, week=16, now=now)

    outlook = team_playoffs(context, entry).outlook
    found = counted(fake, week=16, now=now)

    assert outlook is not None
    where = playoffs_report.standing(outlook)
    assert where == playoffs_report.OUT
    assert found == EVERY_WEEK


# Before the playoffs.


def race(week: int, records: dict[int, dict[str, int]], **options: Any) -> FakeSleeper:
    """The made-up league with four playoff places, before its playoffs."""
    order = sorted(records, key=lambda team: -records[team]["wins"])
    first, second, third, fourth = order[:4]
    bracket = [
        {"r": 1, "m": 1, "t1": first, "t2": fourth},
        {"r": 1, "m": 2, "t1": second, "t2": third},
        *FOUR[2:],
    ]
    return playoff_league(bracket, week=week, records=records, **FOUR_TEAMS | options)


def won(*wins: int, played: int) -> dict[int, dict[str, int]]:
    """Each team's record after `played` results, by its wins, with points that order it."""
    return {
        team: record(count, played - count, points=2000 - team)
        for team, count in enumerate(wins, start=1)
    }


def test_a_team_that_can_no_longer_make_the_playoffs_on_wins_is_out() -> None:
    # Before week 13, with two games left: four teams have more than 5 wins, and team 5 can
    # reach 7, level with team 4.
    fake = race(13, won(3, 10, 9, 8, 5, 7, 4, 2, played=12))
    now = FRIDAY - 2 * WEEK

    found = each(fake, range(1, 9), week=13, now=now)

    # Teams 1, 7 and 8 can reach 5, 6 and 4 wins, and four teams have 7 or more.
    expected = by_team({EVERY_WEEK: (2, 3, 4, 5, 6), NO_PLAYOFFS: (1, 7, 8)})
    assert found == expected


def test_a_tie_counts_as_half_a_win_in_what_a_team_can_reach() -> None:
    wins = won(3, 10, 9, 8, 7, 7, 4, 2, played=12)
    # Your team can reach 5.5 wins with two games left, and then the fourth best has 5 or 6.
    level = wins | {1: record(3, 8, 1), 5: record(5, 7), 6: record(5, 7)}
    behind = wins | {1: record(3, 8, 1), 5: record(6, 6), 6: record(5, 7)}
    now = FRIDAY - 2 * WEEK

    kept = counted(race(13, level), week=13, now=now)
    out = counted(race(13, behind), week=13, now=now)

    assert (kept, out) == (EVERY_WEEK, NO_PLAYOFFS)


def test_a_game_against_the_median_counts_as_a_result_left() -> None:
    # Two results a week: 24 so far and four left, so your team can still reach 10 wins.
    wins = won(6, 20, 19, 18, 11, 10, 8, 4, played=24)
    median = {"league_average_match": 1}
    now = FRIDAY - 2 * WEEK
    fake = race(13, wins | {5: record(10, 14, points=1995)}, **median)
    behind = race(13, wins, **median)

    kept = counted(fake, week=13, now=now)
    out = counted(behind, week=13, now=now)

    assert (kept, out) == (EVERY_WEEK, NO_PLAYOFFS)


@pytest.mark.parametrize("change", ["divisions", "bracket", "unfilled", "seeds", "results"])
def test_a_team_is_not_out_on_wins_where_that_is_not_certain(change: str) -> None:
    records = won(3, 10, 9, 8, 5, 7, 4, 2, played=12)
    if change == "results":
        records[8] = record(2, 9)
    fake = race(13, records, **({"divisions": 2} if change == "divisions" else {}))
    if change == "bracket":
        del fake.routes[BRACKET]
    elif change == "unfilled":
        fake.routes[BRACKET] = unfilled()
    elif change == "seeds":
        fake.routes[BRACKET] = swapped(fake.routes[BRACKET], 2, 8)

    found = counted(fake, week=13, now=FRIDAY - 2 * WEEK)

    assert found == EVERY_WEEK


@pytest.mark.parametrize("picked", [13, 14, 15, 16])
def test_a_team_out_on_wins_is_out_whichever_later_week_is_asked_for(picked: int) -> None:
    fake = race(13, won(3, 10, 9, 8, 5, 7, 4, 2, played=12))

    found = each(fake, (1, 2), week=picked, now=FRIDAY - 2 * WEEK, current=13)

    assert found == {1: NO_PLAYOFFS, 2: EVERY_WEEK}


def six_places(bracket: Bracket, records: dict[int, dict[str, int]]) -> FakeSleeper:
    """A league that re-seeds, with six playoff places, before week 12."""
    return playoff_league(bracket, week=12, records=records, playoff_seed_type=RESEEDED)


def test_a_bracket_that_names_no_bye_yet_still_says_who_is_out_on_wins() -> None:
    # Team 2 leads and team 1 is last. Three games are left, and team 7 is sixth with 6 wins.
    records = won(1, 10, 9, 8, 7, 7, 6, 2, played=11)
    first_round = [
        {"r": 1, "m": 1, "t1": 4, "t2": 7},
        {"r": 1, "m": 2, "t1": 5, "t2": 6},
    ]
    later = unsourced(SIX)[2:]
    other = [first_round[0] | {"t2": 8}, first_round[1]]
    when: dict[str, Any] = {"week": 12, "now": FRIDAY - 3 * WEEK}

    found = each(six_places([*first_round, *later], records), (1, 2, 7, 8), **when)
    # Team 8 stands in the place the standings give team 7, so they do not say who gets in.
    unsure = each(six_places([*other, *later], records), (1, 2, 7, 8), **when)

    expected = by_team({NO_PLAYOFFS: (1, 8), EVERY_WEEK: (2, 7)})
    told = set(unsure.values())
    assert found == expected
    assert told == {EVERY_WEEK}


def test_before_the_playoffs_the_bracket_is_read_only_once_the_wins_say_a_team_is_out() -> None:
    fake = race(13, won(3, 10, 9, 8, 5, 7, 4, 2, played=12))
    context, entry = week_of(fake, week=13, now=FRIDAY - 2 * WEEK)
    rosters = context.client.rosters(LEAGUE_ID)
    ahead = _ahead(context, entry.league)
    fake.requests.clear()

    kept = _team_weeks(context, entry.league, rosters, rosters[1], ahead)
    asked = list(fake.requests)
    out = _team_weeks(context, entry.league, rosters, rosters[0], ahead)

    assert (kept, asked) == (EVERY_WEEK, [])
    assert (out, fake.requests) == (NO_PLAYOFFS, [BRACKET])


def test_once_the_last_results_are_in_the_bracket_says_who_is_out() -> None:
    # Week 14's games are over and in the standings, and Sleeper has not moved on to week 15.
    fake = six(week=14)
    behind = six(swapped(SIX, 1, 8), week=14)
    now = MONDAY - WEEK

    found = each(fake, (1, 3, 7), week=14, now=now)
    unread = each(behind, (1, 3, 7), week=14, now=now)

    assert found == {1: BYE, 3: EVERY_WEEK, 7: NO_PLACE}
    # A bracket read before Sleeper filled it from the last results says nothing yet.
    assert unread == {1: EVERY_WEEK, 3: EVERY_WEEK, 7: EVERY_WEEK}


def test_a_bracket_from_before_the_last_results_says_nothing_of_a_later_week_either() -> None:
    # The same Monday, with week 15 asked for. Sleeper pairs nobody in it yet.
    behind = six(swapped(SIX, 1, 8), week=14, pairs={15: []})
    now = MONDAY - WEEK

    found = each(behind, (1, 3, 7), now=now, current=14)

    assert found == {1: EVERY_WEEK, 3: EVERY_WEEK, 7: EVERY_WEEK}


def test_the_last_results_say_who_is_out_where_the_bracket_names_no_bye() -> None:
    fake = reseeding(unnamed_byes(), week=14)

    found = each(fake, range(1, 9), week=14, now=MONDAY - WEEK)

    expected = by_team({BYE: (1, 2), EVERY_WEEK: (3, 4, 5, 6), NO_PLACE: (7, 8)})
    assert found == expected


# Leagues the rule leaves alone.


def test_every_week_counts_in_a_league_without_playoffs_and_nothing_is_read_for_it() -> None:
    plain = six(playoff_week_start=0)
    cutting = six()
    settings = guillotine_json()["settings"] | {"playoff_week_start": 15}
    cutting.routes[LEAGUE]["settings"] = settings

    for fake in (plain, cutting):
        context, entry = week_of(fake)
        rosters = context.client.rosters(LEAGUE_ID)
        fake.requests.clear()

        found = [
            _team_weeks(context, entry.league, rosters, team, (15, 16, 17))
            for team in (*rosters, None)
        ]

        assert found == [EVERY_WEEK] * 9
        assert fake.requests == []


def test_a_team_nobody_knows_counts_every_week() -> None:
    context, entry = week_of(six())
    rosters = context.client.rosters(LEAGUE_ID)

    found = _team_weeks(context, entry.league, rosters, None, (15, 16, 17))

    assert found == EVERY_WEEK


# `waivers`.


def bye_line() -> str:
    line = idle_line((15,))
    assert line is not None
    return line


def listed_with(fake: FakeSleeper, player_id: str, status: str) -> FakeSleeper:
    """The league with a player of yours listed with an injury status."""
    fake.routes["/players/nfl"][player_id]["injury_status"] = status
    return fake


def borrowed(advice: WaiverAdvice) -> list[str]:
    """Who the moves listed send to reserve."""
    return [player.name for target in advice.targets for player in target.to_reserve]


# One open reserve spot beside Hurt Runner's, and who may take it.
RESERVE = {"reserve_slots": 2, "reserve_allow_out": 1, "reserve_allow_doubtful": 1}


@pytest.mark.parametrize("status", ["Out", "Doubtful"])
def test_on_a_bye_a_tag_for_this_week_makes_no_room_for_a_pickup(status: str) -> None:
    """The pickup counts from week 16, when the tag is gone (#410). Seed 3 plays this week."""
    playing = {"bracket": swapped(SIX, 1, 3), "pairs": {15: [(1, 6), (4, 5), (7, 8)]}}
    full = RESERVE | {"reserve_slots": 1}

    bye, without, plays = (
        advice_for(listed_with(six(**options), "109", status))
        for options in (RESERVE, full, RESERVE | playing)
    )

    assert (bye.idle, plays.idle) == ((15,), ())
    # The list is the one for a team with no reserve spot open, and names a drop.
    assert (borrowed(bye), borrowed(plays)) == ([], ["Last Man"])
    assert bye.targets == without.targets
    assert all(target.drop is not None for target in bye.targets)
    assert bye.targets


def test_on_a_bye_a_status_that_lasts_still_makes_room_for_a_pickup() -> None:
    advice = advice_for(listed_with(six(**RESERVE), "109", "IR"))

    assert advice.idle == (15,)
    assert borrowed(advice) == ["Last Man"]


def test_on_a_bye_a_tag_kept_through_his_own_team_s_bye_still_makes_room() -> None:
    """His team has no game in week 16, so the tag covers the first week that counts."""
    fake = listed_with(six(**RESERVE), "109", "Out")
    dataset = playoff_dataset()
    resting = [
        found
        for found in dataset.schedule.games
        if not (found.week == 16 and "DAL" in {found.home, found.away})
    ]

    found = []
    for games in (dataset.schedule.games, resting):
        context, entry = week_of(fake, dataset=replace(dataset, schedule=Schedule(games)))
        advice = team_waivers(context, entry, {})
        assert advice is not None
        found.append(borrowed(advice))

    assert found == [[], ["Last Man"]]


def dallas_off_in_15(*, thursday: str = "") -> Dataset:
    """The playoffs' data without Dallas's game in week 15, and with the game at `thursday` in
    week 14 played on the Thursday night."""
    dataset = playoff_dataset()
    games = [
        replace(found, kickoff=found.kickoff - timedelta(days=2, hours=17))
        if found.week == 14 and found.home == thursday and found.kickoff is not None
        else found
        for found in dataset.schedule.games
        if not (found.week == 15 and "DAL" in {found.home, found.away})
    ]
    return replace(dataset, schedule=Schedule(games))


@pytest.mark.parametrize(
    ("now", "thursday", "given"),
    [
        # Wire Wonder's points in week 14 are still to come.
        (FRIDAY - WEEK, "", ["Wire Wonder"]),
        # He has played, so he counts from week 16, and Deep Reserve has not.
        (FRIDAY - WEEK, "DET", ["Deep Reserve"]),
        # Week 14's games are over, and Sleeper has not moved on.
        (MONDAY - WEEK + timedelta(days=1), "", []),
    ],
    ids=["nobody has played", "one pickup has played", "the week's games are over"],
)
def test_a_tag_that_lasts_through_the_bye_alone_makes_no_room_for_a_pickup_after_it(
    now: datetime, thursday: str, given: list[str]
) -> None:
    """Last Man's team has its bye in week 15, as yours does, so he keeps his tag through it, and
    it is gone by week 16."""
    fake = listed_with(six(week=14, **RESERVE), "109", "Out")
    context, entry = week_of(fake, week=14, now=now, dataset=dallas_off_in_15(thursday=thursday))

    advice = team_waivers(context, entry, {})

    assert advice is not None
    moved = [target for target in advice.targets if target.to_reserve]
    assert advice.idle == (15,)
    assert [target.player.name for target in moved] == given
    assert set(borrowed(advice)) <= {"Last Man"}
    # He keeps the tag past the Wednesday after week 14, so that day is not named.
    assert not [line for target in moved for line in target.reasons if "Wednesday" in line]


def test_before_the_bye_the_tag_that_lasts_through_it_uses_the_spot_first() -> None:
    """Aaron Able comes first by name, and his tag goes on the Wednesday after week 14."""
    fake = listed_with(listed_with(six(week=14, **RESERVE), "109", "Out"), "106", "Out")
    fake.routes["/players/nfl"]["106"] |= {"full_name": "Aaron Able", "team": "MIA"}
    context, entry = week_of(fake, week=14, now=FRIDAY - WEEK, dataset=dallas_off_in_15())

    advice = team_waivers(context, entry, {})

    assert advice is not None
    assert advice.idle == (15,)
    assert borrowed(advice) == ["Last Man"]


@pytest.mark.parametrize("played", [False, True], ids=["nobody has played", "a pickup has"])
def test_on_a_bye_the_line_on_a_roster_that_locks_goes_by_this_week(played: bool) -> None:
    """A claim this week runs while Hurt Runner may still be on reserve, unless the pickup has
    played, as in any other week."""
    fake = listed_with(six(**RESERVE), "107", "Out")
    fake.routes["/players/nfl"]["107"]["team"] = "MIA"
    dataset = on_thursday("DET") if played else playoff_dataset()
    context, entry = week_of(fake, dataset=dataset)
    assert entry.lineup is not None

    advice = team_waivers(context, entry, {})

    locks = roster_will_lock(entry.lineup.reserve, played=True)
    assert advice is not None
    assert "Wire Wonder" in {target.player.name for target in advice.targets}
    assert (advice.idle, advice.lock) == ((15,), locks if played else None)


def missed(**options: Any) -> FakeSleeper:
    """The league of six playoff teams, with yours in its bracket's last place but two, so that
    it missed them, and team 8 its first seed."""
    return six(
        swapped(SIX, 1, 8),
        pairs={15: [(3, 6), (4, 5), (1, 7)]},
        records=in_order(8) | {1: record(6, 8), 8: record(13, 1)},
        **options,
    )


def test_a_team_on_a_bye_is_told_so_and_its_pickups_count_the_weeks_after_it(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = six()
    fake.routes["/players/nfl/trending/add"] = []

    waivers(fake, settings)

    found, line = section(capsys.readouterr().out), bye_line()
    # In week 15 Wire Wonder would add 8.7 points and in each week after it 7.5, and Spare Back
    # 3.5 in each. Only weeks 16 and 17 are in the totals.
    assert found[1:] == [
        f"  {line}",
        "  Waiver targets for weeks 16 to 17",
        (
            "    1. Add Wire Wonder (WR, DET), drop Last Man (WR, DAL): +15.0 points, >99% to add "
            "points"
        ),
        "         - Suggested bid: $32 of the $63 you have left.",
        (
            "         - Week 16: starts at FLEX for a projected 18.6 points, and Flex Option "
            "leaves your lineup (+7.5)."
        ),
        (
            "         - Week 17: starts at FLEX for a projected 18.6 points, and Flex Option "
            "leaves your lineup (+7.5)."
        ),
        "         - Dropping Last Man costs your lineup nothing in these weeks.",
        (
            "    2. Add Spare Back (RB, GB), drop Tad Ender (TE, DET): +6.9 points, 97% to add "
            "points"
        ),
        "         - Suggested bid: $15 of the $63 you have left.",
        "         - Counted with move 1 made first.",
        (
            "         - Week 16: starts at RB for a projected 8.6 points, and Rush Carrier leaves "
            "your lineup (+3.5)."
        ),
        (
            "         - Week 17: starts at RB for a projected 8.6 points, and Rush Carrier leaves "
            "your lineup (+3.5)."
        ),
        "         - Dropping Tad Ender costs your lineup nothing in these weeks.",
        (
            "         - Cover for injuries (-0.2): with this move your bench saves 0.2 points less "
            "over these weeks when a starter misses a game after this week, at the chance that "
            "one does: 6% in week 16, rising to 9% by week 17. The total counts it."
        ),
    ]


def test_a_team_with_a_game_on_the_way_to_the_title_gets_the_moves_it_got_before(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    unread = four()
    del unread.routes[BRACKET]

    waivers(four(), settings)
    found = section(capsys.readouterr().out)
    # With no bracket to read, every week counts, as before the rule.
    waivers(unread, settings)
    plain = section(capsys.readouterr().out)

    assert found == plain
    assert found[1] == "  Waiver targets for weeks 15 to 16"


@pytest.mark.parametrize(
    ("kind", "after"), [({}, ""), ({"type": 1}, f" {ONLY_DYNASTY}"), ({"best_ball": 1}, "")]
)
def test_a_team_with_nothing_left_to_play_for_gets_no_move_outside_a_dynasty_league(
    settings: Settings,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    kind: dict[str, int],
    after: str,
) -> None:
    runs = counting(monkeypatch)

    # Sleeper pairs the team in week 15, in the bracket of those that missed the playoffs.
    waivers(missed(**kind), settings)

    found = section(capsys.readouterr().out)
    line = no_moves(Out.PLACES)
    assert found[1:] == [f"  {line}{after}"]
    # There is nothing to project for it.
    assert runs == []


def test_a_team_out_on_wins_gets_no_move_while_the_regular_season_goes_on() -> None:
    fake = race(13, won(3, 10, 9, 8, 5, 7, 4, 2, played=12))

    advice = advice_for(fake, week=13, now=FRIDAY - 2 * WEEK)

    line = no_moves(Out.PLAYOFFS)
    assert (advice.note, advice.targets) == (line, ())


def test_picking_a_later_week_gives_a_team_out_on_wins_no_move(
    settings: Settings, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cli, "current_time", lambda: FRIDAY - 2 * WEEK)
    records = won(3, 10, 9, 8, 5, 7, 4, 2, played=12)

    found = []
    for picked in ("13", "15", "16"):
        waivers(race(13, records), settings, "--week", picked)
        found.append(section(capsys.readouterr().out)[1:])

    line = no_moves(Out.PLAYOFFS)
    assert found == [[f"  {line}"]] * 3


def test_a_dynasty_team_out_on_wins_gets_stashes_before_the_playoffs_begin() -> None:
    fake = race(13, won(3, 10, 9, 8, 5, 7, 4, 2, played=12), type=2)
    fake.routes["/players/nfl"]["201"]["age"] = 22

    advice = advice_for(fake, week=13, now=FRIDAY - 2 * WEEK)

    line = later_only(Out.PLAYOFFS, "the seasons from 2027 on")
    found = [(target.player.name, target.stash, target.gain) for target in advice.targets]
    assert (advice.over, found) == (line, [("Wire Wonder", True, 0.0)])


def dynasty(**options: Any) -> FakeSleeper:
    """`missed` as a dynasty league, with free agents young enough to be worth a stash."""
    fake = missed(type=2, **options)
    for player_id in ("201", "202"):
        fake.routes["/players/nfl"][player_id]["age"] = 22
    return fake


def test_a_dynasty_team_with_nothing_left_to_play_for_gets_stashes_alone(
    settings: Settings, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    runs = counting(monkeypatch)
    fake = dynasty()

    waivers(fake, settings)

    out = section(capsys.readouterr().out)
    line = later_only(Out.PLACES, "the seasons from 2027 on")
    assert out[1:4] == [
        f"  {line}",
        "  Stashes for later seasons",
        (
            "    1. Add Wire Wonder (WR, DET), drop Rush Carrier (RB, DAL): stash for later "
            "seasons, +1273.2"
        ),
    ]
    assert out[-1] == f"  {OUT_STASHES_NOTE} {OUT_NO_BID}"
    this_season = [found for found in out if "bid:" in found or "Week 1" in found]
    assert this_season == []
    # The projections run once a week, as before, for the values of the seasons to come.
    assert [week for week, _ in runs] == [15, 16, 17]


def test_a_stash_counts_the_later_values_the_values_report_shows() -> None:
    fake = dynasty()
    context, entry = week_of(fake)

    advice = team_waivers(context, entry, {})
    values = team_values(context, entry).values

    assert advice is not None
    assert values is not None
    later, target = values.later(), advice.targets[0]
    assert target.drop is not None
    gain = later[target.player.player_id] - later[target.drop.player_id]
    assert target.later == pytest.approx(gain)
    assert (target.gain, target.bid, target.stash) == (0.0, None, True)


def test_a_dynasty_team_with_nobody_worth_a_stash_is_told_why_only_later_seasons_count() -> None:
    fake = missed(type=2)

    advice = advice_for(fake)

    line = later_only(Out.PLACES, "the seasons from 2027 on")
    assert (advice.over, advice.targets) == (line, ())


def test_a_player_whose_game_has_started_is_not_the_drop_for_a_stash() -> None:
    fake = dynasty()
    dataset = playoff_dataset()
    # The game between Kansas City and Dallas is Thursday night's.
    games = [
        replace(found, kickoff=FRIDAY - timedelta(hours=11))
        if found.week == 15 and found.home == "KC"
        else found
        for found in dataset.schedule.games
    ]
    context, entry = week_of(fake, dataset=replace(dataset, schedule=Schedule(games)))

    advice = team_waivers(context, entry, {})

    assert advice is not None
    before = pairs_of(advice_for(dynasty()))
    after = pairs_of(advice)
    assert before[0] == ("Wire Wonder", "Rush Carrier")
    assert after[0][0] == "Wire Wonder"
    assert "Rush Carrier" not in {drop for _, drop in after}


def test_a_starter_let_go_after_his_game_is_not_the_drop_for_a_stash() -> None:
    """Rush Carrier played for Miami on Thursday night, and his new team, Dallas, is off this
    week."""
    fake = dynasty()
    thursday = on_thursday("MIA")
    games = [
        found
        for found in thursday.schedule.games
        if not (found.week == 15 and "DAL" in {found.home, found.away})
    ]
    logs = [replace(found, team="MIA") for found in thursday.logs["102"]]
    dataset = replace(thursday, logs={**thursday.logs, "102": logs}, schedule=Schedule(games))

    def drops(points: float) -> set[str | None]:
        mine = fake.routes[f"/league/{LEAGUE_ID}/matchups/15"][0]
        mine["players_points"] = {"102": points}
        context, entry = week_of(fake, dataset=dataset)
        advice = team_waivers(context, entry, {})
        assert advice is not None
        return {drop for _, drop in pairs_of(advice)}

    before, after = drops(0.0), drops(11.0)

    assert "Rush Carrier" in before
    assert after
    assert "Rush Carrier" not in after


def test_a_stash_uses_an_open_reserve_spot_before_a_drop() -> None:
    fake = dynasty(reserve_slots=1)
    # Hurt Runner is on the bench, on injured reserve with his NFL team.
    fake.routes[ROSTERS][0]["reserve"] = []
    fake.routes[ROSTERS][0]["players"].remove("109")

    advice = advice_for(fake)

    target = advice.targets[0]
    moved = [player.name for player in target.to_reserve]
    assert (target.player.name, target.drop, moved) == ("Wire Wonder", None, ["Hurt Runner"])


def test_once_every_player_has_played_a_stash_is_said_to_wait_for_a_drop() -> None:
    worth, nobody = advice_for(dynasty(), now=MONDAY), advice_for(missed(type=2), now=MONDAY)

    said, plain = no_move(worth), no_move(nobody)

    line = later_only(Out.PLACES, "the seasons from 2027 on")
    assert (worth.targets, nobody.targets) == ((), ())
    # On Friday the first league has a stash worth more than 1,200 points.
    assert said == f"{line} {NO_DROP}"
    assert plain == f"{line} {NO_STASH}"


def test_an_open_roster_spot_goes_to_a_stash_before_a_drop() -> None:
    fake = dynasty()
    # Without Last Man the bench has an open spot.
    fake.routes[ROSTERS][0]["players"].remove("109")

    advice = advice_for(fake)

    first = pairs_of(advice)[0]
    assert (advice.open_spots, first) == (1, ("Wire Wonder", None))


def test_a_team_that_is_out_is_told_who_locks_its_roster() -> None:
    fake = dynasty(reserve_slots=1)
    # Hurt Runner is fit again and still on the reserve list.
    hurt = fake.routes[ROSTERS][0]["reserve"][0]
    fake.routes["/players/nfl"][hurt]["injury_status"] = None
    context, entry = week_of(fake)
    assert entry.lineup is not None

    advice = team_waivers(context, entry, {})

    locked = roster_locked(entry.lineup.reserve)
    assert advice is not None
    assert (advice.caution, advice.lock) == (None, locked)


def on_thursday(home: str) -> Dataset:
    """The playoffs' data, with the game at `home` in week 15 played on Thursday night."""
    dataset = playoff_dataset()
    games = [
        replace(found, kickoff=FRIDAY - timedelta(hours=11))
        if found.week == 15 and found.home == home
        else found
        for found in dataset.schedule.games
    ]
    return replace(dataset, schedule=Schedule(games))


def test_a_stash_who_has_played_waits_past_a_tag_that_covers_this_week() -> None:
    """Hurt Runner is on reserve as Out, which lets him stay there this week. A claim for
    somebody who has played runs after that tag is gone."""
    fake = dynasty(reserve_slots=1, reserve_allow_out=1)
    hurt = fake.routes[ROSTERS][0]["reserve"][0]
    # Miami plays in weeks 15 and 16. A player whose team has no game keeps his tag.
    fake.routes["/players/nfl"][hurt] |= {"injury_status": "Out", "team": "MIA"}

    def lock(dataset: Dataset) -> tuple[bool, str | None]:
        context, entry = week_of(fake, dataset=dataset)
        advice = team_waivers(context, entry, {})
        assert advice is not None
        listed = "Wire Wonder" in {target.player.name for target in advice.targets}
        return listed, advice.lock

    _, entry = week_of(fake)
    assert entry.lineup is not None
    locks = roster_will_lock(entry.lineup.reserve, played=True)
    before, after = lock(playoff_dataset()), lock(on_thursday("DET"))
    assert before == (True, None)
    assert after == (True, locks)


def test_a_player_locked_in_his_slot_is_not_moved_to_reserve_for_a_stash() -> None:
    fake = dynasty(reserve_slots=2)
    # Rush Carrier starts, and the game of his team, Dallas, is Thursday night's.
    fake.routes["/players/nfl"]["102"]["injury_status"] = "IR"
    dataset, thursday = playoff_dataset(), on_thursday("KC")

    def moved(chosen: Dataset) -> list[str]:
        context, entry = week_of(fake, dataset=chosen)
        advice = team_waivers(context, entry, {})
        assert advice is not None
        return [player.name for target in advice.targets for player in target.to_reserve]

    before, after = moved(dataset), moved(thursday)

    assert before == ["Rush Carrier"]
    assert after == []


@pytest.mark.parametrize("status", ["Out", "Doubtful"])
def test_a_status_that_covers_one_week_makes_no_room_for_a_stash(status: str) -> None:
    fake = dynasty(reserve_slots=2, reserve_allow_out=1, reserve_allow_doubtful=1)
    fake.routes["/players/nfl"]["109"]["injury_status"] = status

    advice = advice_for(fake)

    moved = [player.name for target in advice.targets for player in target.to_reserve]
    assert "Last Man" not in moved


def asked(fake: FakeSleeper, **options: Any) -> set[str]:
    """What waivers asks Sleeper for beyond the lineups, but for each week's moves."""
    context, entry = week_of(fake, **options)
    fake.requests.clear()
    team_waivers(context, entry, {})
    return {found for found in fake.requests if "/transactions/" not in found}


def test_waivers_ask_sleeper_for_this_week_s_games_and_the_bracket_alone() -> None:
    playoffs = asked(six())
    out = asked(missed())
    without_any = asked(six(playoff_week_start=0))

    assert playoffs == out == {f"{LEAGUE}/matchups/15", BRACKET}
    assert not without_any


def test_a_round_still_to_come_is_not_asked_for_where_the_schedule_ends_before_it() -> None:
    fake = six()
    dataset = playoff_dataset()
    games = [found for found in dataset.schedule.games if found.week <= 15]

    requests = asked(fake, dataset=replace(dataset, schedule=Schedule(games)))

    assert requests == {f"{LEAGUE}/matchups/15", BRACKET}


def test_the_app_and_the_page_say_what_the_command_says(
    settings: Settings, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    def shown(fake: FakeSleeper) -> dict[str, Any]:
        engine = make_engine(ReviewRecorder(fake, playoff_dataset()), make_settings(tmp_path))
        answer = make_client(engine).get(f"/api/leagues/{LEAGUE_ID}/waivers").json()
        found: dict[str, Any] = answer["waivers"]
        return found

    def page(fake: FakeSleeper) -> str:
        target = tmp_path / "week15.html"
        waivers(fake, settings, "--html", str(target))
        return target.read_text(encoding="utf-8")

    on_bye, out, stashing = shown(six()), shown(missed()), shown(dynasty())
    pages = [page(six()), page(missed()), page(dynasty())]
    capsys.readouterr()

    bye, none = bye_line(), no_moves(Out.PLACES)
    later = later_only(Out.PLACES, "the seasons from 2027 on")
    assert on_bye["heading"] == "Waiver targets for weeks 16 to 17"
    assert on_bye["intro"] == f"{bye} {INTRO}"
    assert (out["targets"], out["no_move"]) == ([], none)
    assert stashing["heading"] == "Stashes for later seasons"
    assert stashing["intro"] == f"{later} {STASHES_INTRO}"
    assert stashing["keeper_note"] == f"{OUT_STASHES_NOTE} {OUT_NO_BID}"
    assert [target["stash"] for target in stashing["targets"]] == [True]
    said = [html_prose(line) in text for line, text in zip((bye, none, later), pages, strict=True)]
    assert said == [True, True, True]
