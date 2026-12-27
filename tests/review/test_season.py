"""A season of lineups, read from a stand-in for Sleeper and replayed on made-up results."""

from datetime import timedelta
from typing import Any

import pytest

from sportstools.backtest.replay import Gaps
from sportstools.projections.models import Dataset, Schedule
from sportstools.review.lineups import Idle
from sportstools.review.season import (
    BEST_BALL,
    NO_TEAM,
    NO_WEEKS,
    Past,
    SeasonReview,
    after_last,
    counted_weeks,
    counts,
    ended_before,
    ended_in,
    idle_players,
    last_of,
    past_weeks,
    review_last,
    review_season,
    team_that_week,
)
from sportstools.sleeper.lineup import fetch_leagues, fetch_lineups
from sportstools.sleeper.models import League, Matchup, Player
from tests.fakes import USER_ID, FakeSleeper, game, league_json, log, standard_dataset
from tests.review.builders import (
    CUT_END,
    CUT_TEAMS,
    cut_each_week,
    cut_side,
    league,
    matchups_path,
    people,
    review_dataset,
    review_sleeper,
    rival_json,
    side,
    week_json,
    without_game,
)


@pytest.fixture
def sleeper() -> FakeSleeper:
    return review_sleeper()


def review(
    sleeper: FakeSleeper,
    dataset: Dataset | None = None,
    source: str = "baseline",
    week: int | None = None,
) -> SeasonReview:
    client = sleeper.client()
    user, _, leagues = fetch_leagues(client, "test_manager")
    lineups = fetch_lineups(client, user, leagues)
    past = past_weeks(dataset or review_dataset(), 2026, source, week)
    return review_season(client, user, lineups, past)


def set_league(sleeper: FakeSleeper, **settings: Any) -> None:
    """Change the settings of the league the test manager has a team in."""
    leagues = sleeper.routes[f"/user/{USER_ID}/leagues/nfl/2026"]
    leagues[0] = league_json(settings=league_json()["settings"] | settings)


def test_every_week_with_a_lineup_is_reviewed(sleeper: FakeSleeper) -> None:
    report = review(sleeper)

    assert report.season == 2026
    assert report.source == "baseline"
    assert list(report.weeks) == list(range(1, 15))
    team, other = report.teams
    assert team.skipped is None
    assert [week.week for week in team.weeks] == [5, 13, 14]
    assert other.weeks == ()
    assert other.skipped == NO_TEAM


def test_a_week_carries_the_opponent_s_score_when_there_is_one(sleeper: FakeSleeper) -> None:
    lost, won, alone = review(sleeper).teams[0].weeks

    assert (lost.score, lost.opponent_score) == (59.0, 60.0)
    assert (won.score, won.opponent_score) == (67.42, 50.0)
    # The other roster has another matchup id in week 14, so nobody is the opponent.
    assert (alone.score, alone.opponent_score) == (None, None)


def test_the_tool_s_lineup_comes_from_what_was_known_before_the_week(
    sleeper: FakeSleeper,
) -> None:
    lost, won, _ = review(sleeper).teams[0].weeks

    # The projections rate Flex Option above Tad Ender every week.
    (swap,) = lost.tool_swaps
    assert (swap.slot, swap.gain) == ("FLEX", 8.5)
    assert swap.start is not None
    assert swap.start.name == "Flex Option"
    assert swap.confidence is not None
    assert 0.5 < swap.confidence < 0.6
    assert won.tool_swaps == ()
    assert won.best_swaps == ()


def test_a_starter_with_no_statistics_that_week_is_absent(sleeper: FakeSleeper) -> None:
    week = review(sleeper).teams[0].weeks[-1]

    absent, call = week.tool_swaps
    assert absent.absent
    assert absent.sit is not None
    assert absent.sit.name == "Rush Carrier"
    assert absent.gain == 6.0
    assert not call.absent
    assert call.gain == -12.0


def test_a_starter_who_scored_nothing_but_played_is_not_absent(sleeper: FakeSleeper) -> None:
    week = review(sleeper, standard_dataset()).teams[0].weeks[-1]

    # With statistics for him, he is a starter like any other, and nobody is rated higher.
    assert [swap.absent for swap in week.tool_swaps] == [False]


def test_one_week_can_be_asked_for(sleeper: FakeSleeper) -> None:
    report = review(sleeper, week=13)

    assert list(report.weeks) == [13]
    assert [week.week for week in report.teams[0].weeks] == [13]
    # The weeks before it are read too, to know the team was still in the league.
    requested = [path for path in sleeper.requests if "/matchups/" in path]
    assert requested == [matchups_path(week) for week in range(1, 14)]


def test_a_week_that_is_not_finished_reviews_nothing(sleeper: FakeSleeper) -> None:
    report = review(sleeper, week=15)

    assert list(report.weeks) == []
    assert list(report.teams) == []
    assert not [path for path in sleeper.requests if "/matchups/" in path]


def test_the_source_named_makes_the_projections(sleeper: FakeSleeper) -> None:
    baseline = review(sleeper).teams[0].weeks[0]
    model = review(sleeper, source="model")

    assert model.source == "model"
    (swap,) = model.teams[0].weeks[0].tool_swaps
    assert swap.confidence != baseline.tool_swaps[0].confidence


def test_a_best_ball_league_has_no_lineup_to_review(sleeper: FakeSleeper) -> None:
    set_league(sleeper, best_ball=1)

    team = review(sleeper).teams[0]

    assert team.weeks == ()
    assert team.skipped == BEST_BALL
    assert not [path for path in sleeper.requests if "/matchups/" in path]


def test_a_league_without_a_lineup_in_any_finished_week(sleeper: FakeSleeper) -> None:
    for week in (5, 13, 14):
        sleeper.routes[matchups_path(week)] = [rival_json(60.0)]

    team = review(sleeper).teams[0]

    assert team.weeks == ()
    assert team.skipped == NO_WEEKS


def test_a_team_without_players_is_not_reviewed(sleeper: FakeSleeper) -> None:
    # Sleeper empties the roster of a team that has been eliminated.
    sleeper.routes[matchups_path(14)] = [week_json(["0", "0", "0", "0", "0"], {})]

    team = review(sleeper).teams[0]

    assert [week.week for week in team.weeks] == [5, 13]


def test_the_weeks_after_a_team_is_eliminated_are_not_reviewed(sleeper: FakeSleeper) -> None:
    # In a league that drops a team each week, Sleeper empties the roster of a team that
    # is out, and shows players for it again once the league is over.
    sleeper.routes[matchups_path(13)] = [week_json(["0", "0", "0", "0", "0"], {})]

    team = review(sleeper).teams[0]

    assert [week.week for week in team.weeks] == [5]
    assert matchups_path(14) not in sleeper.requests


def test_one_week_after_a_team_is_eliminated_is_not_reviewed(sleeper: FakeSleeper) -> None:
    sleeper.routes[matchups_path(13)] = [week_json(["0", "0", "0", "0", "0"], {})]

    team = review(sleeper, week=14).teams[0]

    assert team.weeks == ()
    assert team.skipped == NO_WEEKS


def test_the_weeks_before_a_team_has_players_do_not_end_the_review(
    sleeper: FakeSleeper,
) -> None:
    sleeper.routes[matchups_path(2)] = [week_json(["0", "0", "0", "0", "0"], {})]

    team = review(sleeper).teams[0]

    assert [week.week for week in team.weeks] == [5, 13, 14]


def test_a_playoff_week_without_a_game_is_not_reviewed(sleeper: FakeSleeper) -> None:
    set_league(sleeper, playoff_week_start=14)
    for week in (13, 14):
        sleeper.routes[matchups_path(week)][0]["matchup_id"] = None

    team = review(sleeper).teams[0]

    # Week 13 is in the regular season, where a week without an opponent still counts.
    assert [week.week for week in team.weeks] == [5, 13]
    assert team.weeks[-1].opponent_score is None


@pytest.mark.parametrize(
    ("playoff_week_start", "matchup_id", "expected"),
    [
        (15, 1, True),
        (15, None, True),
        (14, 1, True),
        (14, None, False),
        (10, None, False),
        # Sleeper gives 0, or nothing, to a league without playoffs.
        (0, None, True),
        (None, None, True),
    ],
)
def test_which_weeks_count(
    playoff_week_start: int | None, matchup_id: int | None, expected: bool
) -> None:
    settings = {} if playoff_week_start is None else {"playoff_week_start": playoff_week_start}
    matchup = side(["101"], {"101": 10.0}, matchup_id=matchup_id)

    assert counts(league("QB", **settings), matchup, 14) is expected


def test_a_week_without_players_never_counts() -> None:
    assert not counts(league("QB"), side(["0"], {}), 5)


@pytest.mark.parametrize(
    ("settings", "week", "expected"),
    [
        # Four teams play two rounds, so the playoffs of weeks 12 and 13 end in week 13.
        ({"playoff_week_start": 12, "playoff_teams": 4}, 13, True),
        ({"playoff_week_start": 12, "playoff_teams": 4}, 14, False),
        # A league without playoffs, or whose settings do not say when they end, counts to
        # week 17, and never week 18.
        ({"playoff_week_start": 0}, 17, True),
        ({"playoff_week_start": 0}, 18, False),
        ({}, 18, False),
        ({"playoff_week_start": 15}, 18, False),
    ],
)
def test_no_week_after_the_league_s_last_counts(
    settings: dict[str, int], week: int, expected: bool
) -> None:
    # Sleeper may still list the team in a game.
    matchup = side(["101"], {"101": 10.0}, matchup_id=1)

    assert counts(league("QB", **settings), matchup, week) is expected


def cutting_league(teams: int, **settings: int) -> League:
    """A made-up league of `teams` that cuts a team each week, as its type 3 says."""
    return league("QB", type=3, **settings).model_copy(update={"total_rosters": teams})


@pytest.mark.parametrize(
    ("settings", "week", "expected"),
    [
        # Fourteen teams from week 1 have their last two play in week 13.
        ({}, 13, True),
        ({}, 14, False),
        # A last cut in week 15 makes week 15 the last.
        ({"last_chopped_leg": 15}, 15, True),
        ({"last_chopped_leg": 15}, 16, False),
    ],
)
def test_no_week_after_the_last_two_teams_play_counts_in_a_league_of_type_3(
    settings: dict[str, int], week: int, expected: bool
) -> None:
    matchup = side(["101"], {"101": 10.0}, matchup_id=1)

    assert counts(cutting_league(14, **settings), matchup, week) is expected


def test_a_league_of_type_3_ends_in_the_week_its_settings_give_its_last_two_teams(
    sleeper: FakeSleeper,
) -> None:
    """Sleeper lists it in season, so no matchup is read for when it ended."""
    found = cutting_league(14)

    assert review_last(sleeper.client(), found, range(1, 18)) == 13
    assert last_of({}, found) == 13
    assert not [path for path in sleeper.requests if "/matchups/" in path]


def test_no_week_after_the_league_s_last_is_reviewed(sleeper: FakeSleeper) -> None:
    # The playoffs of weeks 12 and 13 end in week 13, though Sleeper lists a game in week 14.
    set_league(sleeper, playoff_week_start=12, playoff_teams=4)

    report = review(sleeper)

    assert [week.week for week in report.teams[0].weeks] == [5, 13]
    # The other league counts every finished week, so the review is headed with them all.
    assert list(report.weeks) == list(range(1, 15))
    requested = [path for path in sleeper.requests if "/matchups/" in path]
    assert requested == [matchups_path(week) for week in range(1, 14)]


def test_a_week_asked_for_after_the_league_s_last_is_not_reviewed(sleeper: FakeSleeper) -> None:
    set_league(sleeper, playoff_week_start=12, playoff_teams=4)

    report = review(sleeper, week=14)

    team = report.teams[0]
    assert team.weeks == ()
    assert team.skipped == after_last(14, 13)
    assert team.skipped == (
        "Week 14 comes after this league's last week, week 13, so it is not reviewed."
    )
    assert not [path for path in sleeper.requests if "/matchups/" in path]


def test_week_18_is_never_reviewed_in_a_league_without_playoffs(sleeper: FakeSleeper) -> None:
    """Sleeper gives such a league no week its playoffs start, and week 17 is taken as its
    last."""
    set_league(sleeper, playoff_week_start=0)
    for week in (15, 16, 17):
        sleeper.routes[matchups_path(week)] = []
    # Sleeper lists the same lineup again in week 18.
    sleeper.routes[matchups_path(18)] = sleeper.routes[matchups_path(13)]
    client = sleeper.client()
    user, _, leagues = fetch_leagues(client, "test_manager")
    lineups = fetch_lineups(client, user, leagues)
    weeks = list(range(1, 19))
    past = Past(review_dataset(), 2026, weeks, weeks, "baseline")

    report = review_season(client, user, lineups, past)

    # No league counts week 18, so the review is not headed with it either.
    assert list(report.weeks) == list(range(1, 18))
    assert [week.week for week in report.teams[0].weeks] == [5, 13, 14]
    assert matchups_path(18) not in sleeper.requests


def test_week_18_asked_for_is_not_reviewed_in_any_league(sleeper: FakeSleeper) -> None:
    for week in (15, 16, 17):
        sleeper.routes[matchups_path(week)] = []
    sleeper.routes[matchups_path(18)] = sleeper.routes[matchups_path(13)]
    client = sleeper.client()
    user, _, leagues = fetch_leagues(client, "test_manager")
    lineups = fetch_lineups(client, user, leagues)
    past = Past(review_dataset(), 2026, list(range(1, 19)), [18], "baseline")

    report = review_season(client, user, lineups, past)

    assert (list(report.weeks), list(report.teams)) == ([], [])


def test_the_weeks_counted_in_a_league_end_with_its_last() -> None:
    weeks = list(range(1, 19))
    past = Past(review_dataset(), 2026, weeks, [14, 18], "baseline")
    ended = league("QB", playoff_week_start=12, playoff_teams=4)

    assert list(past.of(ended).finished) == list(range(1, 14))
    assert list(past.of(ended).weeks) == []
    assert list(past.of(league("QB")).weeks) == [14]
    assert (past.last(ended), past.last(league("QB"))) == (13, 17)
    # The weeks of a review count in at least one league.
    assert counted_weeks([13], weeks) == list(range(1, 14))
    assert counted_weeks([13, 17], weeks) == list(range(1, 18))
    assert counted_weeks([], weeks) == []
    # A league ended before the review's last week only when the review grades later weeks.
    assert ended_before(13, range(1, 15)) == 13
    assert ended_before(13, range(1, 14)) is None
    assert ended_before(17, range(1, 18)) is None
    assert ended_before(13, []) is None


def cut_weeks(last: int = 17, *, back: bool = False) -> dict[int, list[Matchup]]:
    """Every team's side of each week to `last`, the winner's too, in the made-up league of 14
    that cuts a team each week and is down to its winner after week 13."""
    return {
        week: [
            Matchup.model_validate(cut_side(roster_id, week, back=back))
            for roster_id in range(1, CUT_TEAMS + 1)
        ]
        for week in range(1, last + 1)
    }


def with_players(roster_id: int, *, players: bool = True) -> Matchup:
    return side(["101"] if players else [], {"101": 10.0} if players else {}, roster_id=roster_id)


# Sleeper shows a team that was cut without players after the league ends too, or shows every
# team with players again then, as it can once the league is over.
@pytest.mark.parametrize("back", [False, True], ids=["still out", "back"])
def test_a_league_that_cuts_a_team_each_week_ended_in_the_week_its_last_was_cut_after(
    back: bool,
) -> None:
    assert CUT_END == 13
    assert ended_in(cut_weeks(back=back)) == CUT_END
    # Only once a week after it is read: until then the final's week may still be played.
    assert ended_in(cut_weeks(CUT_END, back=back)) is None
    # A week with no side, as Sleeper answers for a week it has nothing on, says nothing.
    gap = cut_weeks(back=back) | {14: []}
    assert ended_in(gap) == CUT_END


def test_teams_without_players_before_their_first_week_with_them_are_not_out() -> None:
    """Only a team shown without players after a week with them is out. Here Sleeper shows
    every team without players in weeks 1 and 2, as before a league's first week, and the
    league then cuts a team each week from week 3, so it is down to its winner after week 15."""
    later = {week + 2: sides for week, sides in cut_weeks().items()}
    empty = [with_players(roster, players=False) for roster in range(1, CUT_TEAMS + 1)]

    assert ended_in({1: empty, 2: empty} | later) == CUT_END + 2


def test_a_league_whose_teams_all_have_players_shows_no_end() -> None:
    weeks = {week: [with_players(roster) for roster in range(1, 13)] for week in range(1, 18)}

    assert ended_in(weeks) is None
    assert ended_in({}) is None


@pytest.mark.parametrize("filled", [False, True], ids=["emptied", "emptied and filled again"])
def test_one_team_shown_without_players_does_not_end_a_league(filled: bool) -> None:
    """Most of its teams are still in it, as when a team's roster is emptied in a league that
    cuts nobody."""

    def week_of(number: int) -> list[Matchup]:
        empty = number >= 10 and not (filled and number >= 12)
        return [with_players(1, players=not empty), *(with_players(r) for r in range(2, 13))]

    assert ended_in({week: week_of(week) for week in range(1, 18)}) is None


def test_a_team_whose_roster_is_filled_again_is_back_in_the_league() -> None:
    """Of three teams, the first is shown without players in weeks 10 and 11 and with them
    again from week 12, and the second without them from week 14: two teams are left."""

    def week_of(number: int) -> list[Matchup]:
        return [
            with_players(1, players=not 10 <= number <= 11),
            with_players(2, players=number < 14),
            with_players(3),
        ]

    assert ended_in({week: week_of(week) for week in range(1, 18)}) is None


def test_a_team_filled_again_while_as_many_teams_are_left_as_are_out_is_back_in() -> None:
    """Of four teams, the last two are shown without players from week 10, and the third has
    them again from week 12, while two teams are left and two are out."""

    def week_of(number: int) -> list[Matchup]:
        return [
            with_players(1),
            with_players(2),
            with_players(3, players=not 10 <= number <= 11),
            with_players(4, players=number < 10),
        ]

    assert ended_in({week: week_of(week) for week in range(1, 18)}) is None


def test_two_teams_left_with_players_in_every_week_show_no_end() -> None:
    """As when Sleeper shows the runner-up with players after the league ends and shows the
    other teams that were cut without them still. The settings give the league's last week."""
    weeks = cut_weeks()
    for sides in weeks.values():
        sides[1] = with_players(2)

    assert ended_in(weeks) is None


def complete_league(**fields: Any) -> League:
    return league("QB", playoff_week_start=0).model_copy(update={"status": "complete"} | fields)


def test_a_league_listed_as_complete_ends_in_the_week_its_matchups_show() -> None:
    """Up to the last week its settings give: Sleeper's later weeks are not read."""
    fake = FakeSleeper()
    for week in range(1, 19):
        fake.routes[matchups_path(week)] = [
            cut_side(roster_id, week, back=True) for roster_id in range(1, CUT_TEAMS + 1)
        ]
    client = fake.client()

    assert review_last(client, complete_league(), range(1, 19)) == CUT_END
    assert fake.requests == [matchups_path(week) for week in range(1, 18)]
    # In week 13 the league may still be playing its last week.
    assert review_last(client, complete_league(), range(1, 14)) == 17


def test_a_league_not_listed_as_complete_ends_as_its_settings_say() -> None:
    fake = FakeSleeper()

    assert review_last(fake.client(), league("QB", playoff_week_start=0), range(1, 18)) == 17
    assert review_last(fake.client(), complete_league(status="in_season"), range(1, 18)) == 17
    # Its matchups are not read for it.
    assert fake.requests == []


@pytest.mark.parametrize("back", [False, True], ids=["still out", "back"])
def test_a_league_that_cut_a_team_each_week_is_reviewed_to_the_week_it_ended(
    sleeper: FakeSleeper, back: bool
) -> None:
    """The test manager's team won it, so Sleeper lists his lineup in week 14 too."""
    cut_each_week(sleeper, range(1, 15), back=back)

    report = review(sleeper)

    assert [week.week for week in report.teams[0].weeks] == [5, 13]
    # The other league counts every finished week, so the review is headed with them all.
    assert list(report.weeks) == list(range(1, 15))


def test_a_week_asked_for_after_a_league_that_cut_a_team_each_week_ended_is_not_reviewed(
    sleeper: FakeSleeper,
) -> None:
    cut_each_week(sleeper, range(1, 15))

    team = review(sleeper, week=14).teams[0]

    assert team.weeks == ()
    assert team.skipped == after_last(14, CUT_END)


def test_while_sleeper_lists_it_in_season_such_a_league_is_reviewed_as_before(
    sleeper: FakeSleeper,
) -> None:
    cut_each_week(sleeper, range(1, 15))
    sleeper.routes[f"/user/{USER_ID}/leagues/nfl/2026"][0]["status"] = "in_season"

    report = review(sleeper)

    assert [week.week for week in report.teams[0].weeks] == [5, 13, 14]


def test_a_league_of_type_3_is_reviewed_to_the_week_its_settings_give_its_last_two_teams(
    sleeper: FakeSleeper,
) -> None:
    """Sleeper lists it in season, so its matchups are not read for when it ended, and its
    type says it cuts a team each week: fourteen teams from week 1 have their last two play in
    week 13."""
    cut_each_week(sleeper, range(1, 15))
    found = sleeper.routes[f"/user/{USER_ID}/leagues/nfl/2026"][0]
    found["status"] = "in_season"
    found["settings"] = found["settings"] | {"type": 3}

    report = review(sleeper)

    assert [week.week for week in report.teams[0].weeks] == [5, 13]


def bye_dataset(week: int) -> Dataset:
    """The review's dataset, with DET and GB on a bye in one week.

    Tad Ender (106) plays for DET and Flex Option (108) for GB, and the two teams meet
    every other week.
    """
    standard = review_dataset()
    games = [
        played
        for played in standard.schedule.games
        if not (played.week == week and played.home == "DET")
    ]
    logs = {
        player_id: [
            entry for entry in entries if entry.week != week or entry.team not in ("DET", "GB")
        ]
        for player_id, entries in standard.logs.items()
    }
    return Dataset(logs, standard.positions, Schedule(games))


def test_a_starter_on_a_bye_is_not_one_who_did_not_play(sleeper: FakeSleeper) -> None:
    sleeper.routes[matchups_path(5)] = [
        week_json(
            ["101", "102", "103", "106", "105"],
            {
                "101": 18.2,
                "102": 5.0,
                "103": 17.0,
                "105": 14.8,
                "106": 0.0,
                "107": 9.1,
                "108": 0.0,
            },
        )
    ]

    week = review(sleeper, bye_dataset(5)).teams[0].weeks[0]

    # Flex Option is on the same bye, so the only player to bring in is Hurt Runner.
    (swap,) = week.tool_swaps
    assert swap.bye
    assert not swap.absent
    assert not swap.is_call
    assert (swap.slot, swap.gain) == ("FLEX", 9.1)
    assert swap.sit is not None
    assert swap.sit.name == "Tad Ender"
    assert swap.start is not None
    assert swap.start.name == "Hurt Runner"
    assert week.tool_points == 64.1


def test_the_players_without_statistics_are_told_apart_by_whether_their_team_played() -> None:
    matchup = side(
        ["101", "102", "106", "DET"], dict.fromkeys(["101", "102", "106", "108", "DET"], 0.0)
    )
    players = people(**{"101": "QB", "102": "RB", "106": "TE", "108": "WR", "DET": "DEF"})

    # Rush Carrier (102) has no statistics in week 14, when his team played.
    assert idle_players(matchup, players, review_dataset(), 2026, 14) == Idle(
        byes=set(), absent={"102"}
    )
    # Tad Ender (106) and Flex Option (108) are on a bye in week 5 here. The defence has
    # no team listed in this test, so it cannot be placed and is in neither group.
    assert idle_players(matchup, players, bye_dataset(5), 2026, 5) == Idle(
        byes={"106", "108"}, absent=set()
    )
    # Everyone the statistics follow played in week 13.
    assert idle_players(matchup, players, review_dataset(), 2026, 13) == Idle(
        byes=set(), absent=set()
    )


def defence(team: str | None, name: str = "DEF") -> Player:
    """A made-up team defence. Sleeper gives one the team as its id."""
    return Player(player_id=name, position="DEF", team=team)


def test_a_player_the_statistics_do_not_follow_is_on_a_bye_with_his_listed_team() -> None:
    # DET is on a bye in week 5 and KC plays. The third defence has no team listed.
    players = {"DET": defence("DET", "DET"), "KC": defence("KC", "KC"), "XX": defence(None, "XX")}
    matchup = side(["DET"], {"DET": 0.0, "KC": 9.0, "XX": 0.0})

    idle = idle_players(matchup, players, bye_dataset(5), 2026, 5)

    # A defence whose team played is never counted as not having played: without
    # statistics for it there is no telling.
    assert idle == Idle(byes={"DET"}, absent=set())
    # A player Sleeper no longer lists cannot be placed either.
    assert idle_players(matchup, {}, bye_dataset(5), 2026, 5) == Idle(byes=set(), absent=set())


def test_a_defence_started_on_its_bye_is_replaced_in_the_tool_s_lineup(
    sleeper: FakeSleeper,
) -> None:
    slots = ["QB", "RB", "WR", "FLEX", "SUPER_FLEX", "DEF", "BN", "BN", "BN"]
    sleeper.routes[f"/user/{USER_ID}/leagues/nfl/2026"][0] = league_json(roster_positions=slots)
    sleeper.routes["/players/nfl"] |= {
        "DET": {"player_id": "DET", "position": "DEF", "team": "DET"},
        "KC": {"player_id": "KC", "position": "DEF", "team": "KC"},
    }
    sleeper.routes[matchups_path(5)] = [
        week_json(
            ["101", "102", "103", "107", "105", "DET"],
            {
                "101": 18.2,
                "102": 5.0,
                "103": 17.0,
                "105": 14.8,
                "107": 9.1,
                "DET": 0.0,
                "KC": 9.0,
            },
        )
    ]

    week = review(sleeper, bye_dataset(5)).teams[0].weeks[0]

    (swap,) = week.tool_swaps
    assert swap.bye
    assert (swap.slot, swap.gain) == ("DEF", 9.0)
    assert swap.sit is not None
    assert swap.sit.player_id == "DET"
    assert swap.start is not None
    assert swap.start.player_id == "KC"


def test_the_tool_s_lineup_starts_the_defence_it_projects_higher(sleeper: FakeSleeper) -> None:
    """The review projects team defences as the weekly start/sit calls do."""
    slots = ["QB", "RB", "WR", "FLEX", "SUPER_FLEX", "DEF", "BN", "BN", "BN"]
    scoring = league_json()["scoring_settings"] | {"sack": 1.0}
    league = league_json(roster_positions=slots, scoring_settings=scoring)
    sleeper.routes[f"/user/{USER_ID}/leagues/nfl/2026"][0] = league
    sleeper.routes["/players/nfl"] |= {
        "DET": {"player_id": "DET", "position": "DEF", "team": "DET"},
        "KC": {"player_id": "KC", "position": "DEF", "team": "KC"},
    }
    sleeper.routes[matchups_path(10)] = [
        week_json(
            ["101", "102", "103", "107", "105", "DET"],
            {"101": 18.2, "102": 5.0, "103": 17.0, "105": 14.8, "107": 9.1, "DET": 1.0, "KC": 3.0},
        )
    ]
    standard = review_dataset()
    weeks = range(1, 15)
    # KC's defence makes three sacks a game and DET's one in every other game.
    defences = {
        "KC": [log(w, "KC", "DAL", sack=3.0) for w in weeks],
        "DET": [log(w, "DET", "GB", sack=float(w % 2)) for w in weeks],
    }
    dataset = Dataset(
        {**standard.logs, **defences},
        {**standard.positions, "KC": "DEF", "DET": "DEF"},
        standard.schedule,
    )

    week = review(sleeper, dataset, week=10).teams[0].weeks[0]

    (swap,) = week.tool_swaps
    assert swap.is_call
    assert not swap.bye
    assert swap.slot == "DEF"
    assert swap.sit is not None
    assert swap.sit.player_id == "DET"
    assert swap.start is not None
    assert swap.start.player_id == "KC"
    assert swap.confidence is not None
    assert swap.confidence > 0.5


def test_a_bye_in_a_player_s_first_week_is_read_from_his_next_game() -> None:
    matchup = side(["106"], {"106": 0.0})

    idle = idle_players(matchup, people(**{"106": "TE"}), bye_dataset(1), 2026, 1)

    assert idle == Idle(byes={"106"}, absent=set())


def test_in_week_1_only_a_player_with_earlier_statistics_is_absent() -> None:
    """Week 1's statistics may cover only some of its games. A player with last season's
    statistics whose game is not in them yet is absent; a rookie, with none at all, is not."""
    # Both games have been played, and only KC and DAL's is in the statistics.
    dataset = Dataset(
        {
            "veteran": [log(17, "MIA", "BUF", season=2025)],
            "starter": [log(17, "KC", "DAL", season=2025), log(1, "KC", "DAL")],
        },
        {"veteran": "RB", "starter": "RB"},
        Schedule([game(1, "KC", "DAL", played=True), game(1, "MIA", "BUF", played=True)]),
    )
    players = people(veteran="RB", starter="RB", rookie="WR")
    for player_id, team in {"veteran": "MIA", "starter": "KC", "rookie": "MIA"}.items():
        players[player_id] = players[player_id].model_copy(update={"team": team})
    matchup = side(["veteran", "starter", "rookie"], dict.fromkeys(players, 0.0))

    idle = idle_players(matchup, players, dataset, 2026, 1)

    assert idle == Idle(byes=set(), absent={"veteran"})


def test_the_team_a_player_was_on_in_a_week_without_statistics() -> None:
    logs = [
        log(3, "KC", "DAL", season=2025),
        log(2, "DAL", "KC"),
        log(4, "MIA", "BUF"),
        log(9, "BUF", "MIA"),
    ]

    # His last game before the week that season, or else his first game after it.
    assert team_that_week(logs, 2026, 6, "SEA") == "MIA"
    assert team_that_week(logs, 2026, 3, "SEA") == "DAL"
    assert team_that_week(logs, 2026, 1, "SEA") == "DAL"
    assert team_that_week(logs, 2026, 12, "SEA") == "BUF"
    # With no game that season, the team Sleeper lists him on, if any.
    assert team_that_week(logs[:1], 2026, 6, "SEA") == "SEA"
    assert team_that_week(logs[:1], 2026, 6, None) is None


def test_a_player_out_all_season_is_placed_by_the_team_sleeper_lists() -> None:
    everyone = ["out", "gone", "unlisted"]
    dataset = Dataset(
        {player_id: [log(3, "KC", "DAL", season=2025)] for player_id in everyone},
        dict.fromkeys(everyone, "RB"),
        Schedule([game(6, "KC", "DAL", played=True)]),
    )
    players = people(out="RB", gone="RB")
    players["out"] = players["out"].model_copy(update={"team": "SEA"})
    matchup = side(everyone, dict.fromkeys(everyone, 0.0))

    idle = idle_players(matchup, players, dataset, 2026, 6)

    # SEA has no game in week 6, so he is on a bye. A player without a team now, and one
    # Sleeper no longer lists, cannot be placed, so they count as not having played.
    assert idle == Idle(byes={"out"}, absent={"gone", "unlisted"})


def test_a_player_sleeper_gave_points_is_never_said_not_to_have_played() -> None:
    players = people(**{"102": "RB"})

    # nflverse has no statistics of him in week 14, though it has his team's game.
    for points, absent in ((0.0, {"102"}), (5.0, set()), (-1.0, set())):
        idle = idle_players(side(["102"], {"102": points}), players, review_dataset(), 2026, 14)
        assert idle == Idle(byes=set(), absent=absent)


def test_a_player_is_not_absent_from_a_game_nflverse_has_no_statistics_of() -> None:
    dataset = without_game(standard_dataset(), 14, "KC", after=timedelta(days=3))
    matchup = side(["101", "102", "106"], {"101": 18.0, "102": 0.0, "106": 0.0})

    idle = idle_players(
        matchup, people(**{"101": "QB", "102": "RB", "106": "TE"}), dataset, 2026, 14
    )

    assert idle == Idle(byes=set(), absent=set())


def test_a_week_that_waits_for_a_game_s_statistics_is_not_reviewed(sleeper: FakeSleeper) -> None:
    waiting = without_game(review_dataset(), 14, "KC", after=timedelta(hours=8))

    report = review(sleeper, waiting)

    assert list(report.weeks) == list(range(1, 14))
    assert [week.week for week in report.teams[0].weeks] == [5, 13]
    assert [(game.week, game.home) for game in report.gaps.waiting] == [(14, "KC")]
    # Another week asked for alone says nothing of it.
    assert review(sleeper, waiting, week=13).gaps == Gaps()


def test_a_week_is_reviewed_without_a_game_nflverse_never_published(sleeper: FakeSleeper) -> None:
    dataset = without_game(review_dataset(), 14, "KC", after=timedelta(days=3))

    report = review(sleeper, dataset)

    assert [week.week for week in report.teams[0].weeks] == [5, 13, 14]
    assert [(game.week, game.home) for game in report.gaps.left_out] == [(14, "KC")]
    # Rush Carrier scored nothing in that game, and nothing says that he did not play it.
    assert not any(swap.absent for swap in report.teams[0].weeks[-1].tool_swaps)


def test_a_week_after_every_league_s_last_is_not_waited_for(sleeper: FakeSleeper) -> None:
    # Four teams play two rounds, so the playoffs of weeks 12 and 13 end in week 13.
    set_league(sleeper, playoff_week_start=12, playoff_teams=4)
    other = sleeper.routes[f"/user/{USER_ID}/leagues/nfl/2026"]
    del other[1:]

    report = review(sleeper, without_game(review_dataset(), 14, "KC", after=timedelta(hours=8)))

    assert list(report.weeks) == list(range(1, 14))
    assert report.gaps == Gaps()
