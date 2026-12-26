"""A league's trades, read from a stand-in for Sleeper and graded on made-up results."""

from collections.abc import Callable, Iterable
from dataclasses import replace
from datetime import datetime, timedelta
from typing import Any

import pytest

from sportstools.backtest.replay import finished_weeks
from sportstools.projections.models import Dataset, Schedule
from sportstools.review.draft_review import Results
from sportstools.review.season import NO_TEAM
from sportstools.review.trade_review import (
    NO_TRADES,
    LeagueWeeks,
    TeamTrades,
    TradesReview,
    owner_trades,
    review_trades,
    team_names,
)
from sportstools.review.transactions import league_transactions
from sportstools.sleeper.lineup import fetch_leagues, fetch_lineups
from sportstools.sleeper.models import League, Matchup, Roster
from tests.fakes import LEAGUE_ID, RIVAL_ID, USER_ID, FakeSleeper, league_json
from tests.review.builders import CUT_END, DRAFT_ID, cut_each_week, set_draft
from tests.review.trade_builders import (
    DRAFT_ENDED,
    SWAP_ID,
    TRADE_ID,
    TRADE_MADE,
    kickoff,
    millis,
    owner_move,
    swap_json,
    trade_json,
    trade_sleeper,
    transaction_json,
    transactions_path,
)
from tests.waivers.builders import waiver_dataset


@pytest.fixture
def sleeper() -> FakeSleeper:
    return trade_sleeper()


def review(sleeper: FakeSleeper, dataset: Dataset | None = None) -> TradesReview:
    client = sleeper.client()
    user, _, leagues = fetch_leagues(client, "test_manager")
    lineups = fetch_lineups(client, user, leagues)
    dataset = dataset or waiver_dataset()
    weeks = finished_weeks(dataset.schedule, 2026)
    return review_trades(client, user, lineups, Results(dataset, 2026, weeks))


def my_team(sleeper: FakeSleeper, dataset: Dataset | None = None) -> TeamTrades:
    report = review(sleeper, dataset)
    assert list(report.weeks) == list(range(1, 15))
    return report.teams[0]


def test_only_the_owners_completed_trades_are_reviewed_once_each(sleeper: FakeSleeper) -> None:
    team = my_team(sleeper)

    assert team.skipped is None
    assert team.roster == 1
    assert [trade.transaction_id for trade in team.trades] == [SWAP_ID, TRADE_ID]
    assert team.names == {1: "your team", 2: "Rival Manager"}


def test_a_trade_is_graded_on_the_weeks_after_it_went_through(sleeper: FakeSleeper) -> None:
    swap, trade = my_team(sleeper).trades

    assert swap.weeks == tuple(range(1, 15))
    assert (trade.week, trade.made) == (10, TRADE_MADE)
    assert trade.weeks == (11, 12, 13, 14)


def test_players_are_credited_with_their_points_in_the_new_lineup(sleeper: FakeSleeper) -> None:
    _, trade = my_team(sleeper).trades

    (got,) = trade.got(1)
    assert (got.name, got.position, got.sender, got.receiver) == ("Flex Option", "WR", 2, 1)
    # Started in weeks 11 to 13, on the bench in week 14.
    assert (got.started, got.rostered) == (30.0, 40.0)
    assert (got.weeks_started, got.weeks_rostered) == (3, 4)
    assert got.since is not None
    # 5 receptions and 55 yards under the league's rules, over four weeks.
    assert (got.since.points, got.since.games) == (42.0, 4)
    (gave,) = trade.gave(1)
    assert (gave.name, gave.sender, gave.receiver) == ("Tad Ender", 1, 2)
    assert (gave.started, gave.weeks_started, gave.weeks_rostered) == (16.0, 2, 4)
    assert gave.since is not None
    assert gave.since.points == 40.0


def test_a_player_released_to_make_room_is_listed_with_what_he_scored(
    sleeper: FakeSleeper,
) -> None:
    _, trade = my_team(sleeper).trades

    (released,) = trade.released
    assert (released.name, released.position, released.roster) == ("Hurt Runner", "RB", 1)
    assert released.since is not None
    # Hurt Runner's statistics stop in week 14 of the dataset, which has no rushing scoring.
    assert (released.since.points, released.since.games) == (0.0, 4)
    assert trade.let_go(1) == (released,)
    assert trade.let_go(2) == ()


def test_a_future_pick_and_waiver_budget_are_passed_on_unvalued(sleeper: FakeSleeper) -> None:
    _, trade = my_team(sleeper).trades

    (pick,) = trade.picks
    assert (pick.season, pick.round, pick.roster_id, pick.owner_id) == ("2027", 2, 2, 1)
    (budget,) = trade.budget
    assert (budget.sender, budget.receiver, budget.amount) == (1, 2, 10)


def test_a_pick_of_this_seasons_draft_is_followed_to_its_player(sleeper: FakeSleeper) -> None:
    swap, _ = my_team(sleeper).trades

    assert swap.picks == ()
    (got,) = swap.got(1)
    assert (got.name, got.sender, got.receiver) == ("Wire Wonder", 2, 1)
    assert got.pick is not None
    assert (got.pick.season, got.pick.round, got.pick.roster_id) == ("2026", 3, 2)
    # Started in weeks 1 and 2, on the bench since.
    assert (got.started, got.rostered, got.weeks_started) == (24.0, 168.0, 2)
    assert got.since is not None
    assert got.since.points == 266.0
    (gave,) = swap.gave(1)
    assert (gave.name, gave.started, gave.weeks_started) == ("Last Man", 28.0, 14)


def test_a_player_taken_with_a_pick_counts_from_the_draft_when_it_came_later(
    sleeper: FakeSleeper,
) -> None:
    # The draft ends after week 2's games have kicked off.
    set_draft(sleeper, last_picked=millis(DRAFT_ENDED + timedelta(days=20)))

    swap, _ = my_team(sleeper).trades

    (got,) = swap.got(1)
    # Weeks 3 to 14 only: Wire Wonder was started in weeks 1 and 2.
    assert (got.started, got.weeks_rostered) == (0.0, 12)
    assert got.since is not None
    assert got.since.games == 12
    # The swap itself is graded on every week, since it went through before the season.
    assert swap.weeks == tuple(range(1, 15))


def test_a_pick_of_this_season_is_not_followed_when_the_draft_was_not_held(
    sleeper: FakeSleeper,
) -> None:
    set_draft(sleeper, status="drafting", last_picked=None)

    swap, _ = my_team(sleeper).trades

    assert swap.moved == ()
    assert len(swap.picks) == 2


def test_a_pick_of_this_season_is_not_followed_after_an_auction(sleeper: FakeSleeper) -> None:
    set_draft(sleeper, type="auction")

    swap, _ = my_team(sleeper).trades

    assert swap.moved == ()
    assert len(swap.picks) == 2


def test_a_pick_of_this_season_is_not_followed_without_a_draft_id(sleeper: FakeSleeper) -> None:
    sleeper.routes[f"/user/{USER_ID}/leagues/nfl/2026"][0]["draft_id"] = None

    swap, _ = my_team(sleeper).trades

    assert swap.moved == ()
    assert len(swap.picks) == 2
    assert not any(request.startswith("/draft/") for request in sleeper.requests)


def test_a_pick_without_a_column_on_the_board_is_not_followed(sleeper: FakeSleeper) -> None:
    picks = sleeper.routes[f"/draft/{DRAFT_ID}/picks"]
    picks[5] = picks[5] | {"draft_slot": None}

    swap, _ = my_team(sleeper).trades

    # Last Man is still followed through the test manager's own round 5 pick.
    assert [player.name for player in swap.moved] == ["Last Man"]
    (pick,) = swap.picks
    assert (pick.round, pick.roster_id) == (3, 2)


def test_the_draft_is_not_read_when_no_trade_names_a_pick_of_this_season(
    sleeper: FakeSleeper,
) -> None:
    sleeper.routes[transactions_path(1)] = []

    (trade,) = my_team(sleeper).trades

    assert trade.transaction_id == TRADE_ID
    assert not any(request.startswith("/draft/") for request in sleeper.requests)


def test_a_player_added_from_the_other_team_without_a_drop(sleeper: FakeSleeper) -> None:
    # Sleeper lists a drop for every player a trade moves. Should it not, the player came
    # from the one other team.
    sleeper.routes[transactions_path(10)] = [trade_json(drops={"106": 1, "107": 1})]
    sleeper.routes[transactions_path(11)] = []

    _, trade = my_team(sleeper).trades

    (got,) = trade.got(1)
    assert (got.name, got.sender, got.receiver) == ("Flex Option", 2, 1)


def test_a_player_added_without_a_known_sender_in_a_three_team_trade_is_left_out(
    sleeper: FakeSleeper,
) -> None:
    sleeper.routes[transactions_path(10)] = [
        trade_json(roster_ids=[1, 2, 3], drops={"106": 1, "107": 1})
    ]
    sleeper.routes[transactions_path(11)] = []

    _, trade = my_team(sleeper).trades

    assert trade.got(1) == ()
    assert [player.name for player in trade.gave(1)] == ["Tad Ender"]


def test_a_player_not_in_the_player_list(sleeper: FakeSleeper) -> None:
    sleeper.routes[transactions_path(10)] = [
        trade_json(adds={"777": 1, "106": 2}, drops={"777": 2, "106": 1})
    ]
    sleeper.routes[transactions_path(11)] = []

    _, trade = my_team(sleeper).trades

    (got,) = trade.got(1)
    assert (got.name, got.position, got.since) == ("Unknown player 777", None, None)
    assert (got.started, got.weeks_rostered) == (0.0, 0)


def test_the_weeks_after_a_team_is_eliminated_count_for_nobody(sleeper: FakeSleeper) -> None:
    # The rival's roster is empty in week 13, and shows players again in week 14.
    sleeper.routes[f"/league/{LEAGUE_ID}/matchups/13"][1] |= {"players": None, "starters": None}

    _, trade = my_team(sleeper).trades

    (gave,) = trade.gave(1)
    # Tad Ender started for the rival in weeks 11 and 12 only, and week 14 no longer counts.
    assert (gave.started, gave.weeks_rostered) == (16.0, 2)


def test_nothing_after_the_owners_own_elimination_counts(sleeper: FakeSleeper) -> None:
    # The owner's roster is empty from week 12, and shows players again in week 14.
    for week in (12, 13):
        sleeper.routes[f"/league/{LEAGUE_ID}/matchups/{week}"][0] |= {
            "players": None,
            "starters": None,
        }

    team = my_team(sleeper)

    assert team.out_after == 11
    swap, trade = team.trades
    assert trade.weeks == (11,)
    assert trade.out_after == 11
    (got,) = trade.got(1)
    assert (got.started, got.weeks_rostered) == (10.0, 1)
    assert got.since is not None
    # Wherever he played, only week 11 counts too.
    assert got.since.games == 1
    (gave,) = trade.gave(1)
    assert (gave.started, gave.weeks_rostered) == (8.0, 1)
    assert swap.weeks == tuple(range(1, 12))


def test_a_trade_after_the_owner_was_out_has_no_week_to_grade(sleeper: FakeSleeper) -> None:
    for week in (11, 12, 13):
        sleeper.routes[f"/league/{LEAGUE_ID}/matchups/{week}"][0] |= {
            "players": None,
            "starters": None,
        }

    team = my_team(sleeper)

    assert team.out_after == 10
    _, trade = team.trades
    assert (trade.weeks, trade.out_after) == ((), 10)
    assert team.summary is not None
    assert team.summary.graded == 1


def test_a_week_of_the_playoffs_without_a_game_counts_for_nobody(sleeper: FakeSleeper) -> None:
    league = league_json(settings={"playoff_week_start": 14})
    sleeper.routes[f"/user/{USER_ID}/leagues/nfl/2026"][0] = league
    sleeper.routes[f"/league/{LEAGUE_ID}"] = league
    sleeper.routes[f"/league/{LEAGUE_ID}/matchups/14"][0]["matchup_id"] = None

    _, trade = my_team(sleeper).trades

    (got,) = trade.got(1)
    # Flex Option was on the bench in week 14, which now counts for nobody anyway.
    assert (got.rostered, got.weeks_rostered) == (30.0, 3)


def test_no_week_after_the_league_s_last_is_graded(sleeper: FakeSleeper) -> None:
    # Four teams play two rounds, so the playoffs of weeks 12 and 13 end in week 13.
    ends = {"playoff_week_start": 12, "playoff_teams": 4}
    league = league_json(settings=league_json()["settings"] | ends)
    sleeper.routes[f"/user/{USER_ID}/leagues/nfl/2026"][0] = league
    sleeper.routes[f"/league/{LEAGUE_ID}"] = league
    # A trade Sleeper lists under week 14, after the league's last week.
    sleeper.routes[transactions_path(14)] = [
        trade_json(
            transaction_id="600000000000000009",
            leg=14,
            status_updated=millis(TRADE_MADE + timedelta(days=28)),
        )
    ]

    report = review(sleeper)

    # The other league counts every finished week, so the review is headed with them all.
    assert list(report.weeks) == list(range(1, 15))
    team = report.teams[0]
    assert team.last_week == 13
    swap, trade = team.trades
    assert swap.weeks == tuple(range(1, 14))
    assert trade.weeks == (11, 12, 13)
    (got,) = trade.got(1)
    # Started in weeks 11 to 13; week 14, on the bench, no longer counts.
    assert (got.started, got.rostered) == (30.0, 30.0)
    assert (got.weeks_started, got.weeks_rostered) == (3, 3)
    assert got.since is not None
    assert got.since.games == 3
    read = [path for path in sleeper.requests if path.startswith(f"/league/{LEAGUE_ID}/")]
    assert transactions_path(14) not in read
    assert f"/league/{LEAGUE_ID}/matchups/14" not in read


def test_no_week_after_a_league_that_cut_a_team_each_week_ended_is_graded(
    sleeper: FakeSleeper,
) -> None:
    """Sleeper lists the league as complete, and its matchups show that it was over after week
    13: the teams it cut have players again in week 14, as Sleeper can show them once a league
    is over. The rival is the runner-up, with players in every week."""
    cut_each_week(sleeper, range(1, 15), keep=(1, 2), back=True)
    sleeper.routes[transactions_path(14)] = [
        trade_json(
            transaction_id="600000000000000009",
            leg=14,
            status_updated=millis(TRADE_MADE + timedelta(days=28)),
        )
    ]

    report = review(sleeper)

    # The other league counts every finished week, so the review is headed with them all.
    assert list(report.weeks) == list(range(1, 15))
    team = report.teams[0]
    assert team.last_week == CUT_END
    swap, trade = team.trades
    assert swap.weeks == tuple(range(1, 14))
    assert trade.weeks == (11, 12, 13)
    (got,) = trade.got(1)
    assert (got.started, got.rostered) == (30.0, 30.0)
    assert transactions_path(14) not in sleeper.requests


def test_a_review_of_leagues_that_all_ended_is_headed_with_their_weeks(
    sleeper: FakeSleeper,
) -> None:
    """Both leagues' playoffs of weeks 12 and 13 end in week 13, before the last finished
    week, so no league's last week comes before the review's."""
    for league in sleeper.routes[f"/user/{USER_ID}/leagues/nfl/2026"]:
        league["settings"] = league["settings"] | {"playoff_week_start": 12, "playoff_teams": 4}

    report = review(sleeper)

    assert list(report.weeks) == list(range(1, 14))
    team = report.teams[0]
    assert team.last_week is None
    swap, trade = team.trades
    assert swap.weeks == tuple(range(1, 14))
    assert trade.weeks == (11, 12, 13)


def test_a_trade_with_no_week_since_is_listed_ungraded(sleeper: FakeSleeper) -> None:
    sleeper.routes[transactions_path(14)] = [
        trade_json(
            transaction_id="600000000000000009",
            leg=14,
            status_updated=millis(TRADE_MADE + timedelta(days=30)),
        )
    ]

    team = my_team(sleeper)

    assert team.summary is not None
    assert (team.summary.trades, team.summary.graded) == (3, 2)
    last = team.trades[-1]
    assert last.weeks == ()
    (got,) = last.got(1)
    assert (got.started, got.weeks_rostered) == (0.0, 0)
    assert got.since is not None
    assert (got.since.points, got.since.games) == (0.0, 0)


def test_trades_are_ordered_by_when_they_went_through(sleeper: FakeSleeper) -> None:
    sleeper.routes[transactions_path(1)] = [
        swap_json() | {"status_updated": millis(TRADE_MADE + timedelta(days=1))}
    ]

    first, second = my_team(sleeper).trades

    assert (first.transaction_id, second.transaction_id) == (TRADE_ID, SWAP_ID)


def test_a_trade_without_a_time_is_placed_just_before_its_week_s_games(
    sleeper: FakeSleeper,
) -> None:
    sleeper.routes[transactions_path(10)] = [trade_json(status_updated=None, created=None)]
    sleeper.routes[transactions_path(11)] = []

    swap, trade = my_team(sleeper).trades

    assert (swap.transaction_id, trade.transaction_id) == (SWAP_ID, TRADE_ID)
    assert trade.made is None
    assert trade.weeks == tuple(range(10, 15))
    # Week 10's matchups show Flex Option on the rival's roster, so it counts for nothing.
    (got,) = trade.got(1)
    assert (got.started, got.rostered, got.weeks_rostered) == (30.0, 40.0, 4)


def test_the_summary_adds_the_leagues_trades_up(sleeper: FakeSleeper) -> None:
    team = my_team(sleeper)

    assert team.summary is not None
    assert (team.summary.trades, team.summary.graded) == (2, 2)
    assert (team.summary.got_started, team.summary.gave_started) == (54.0, 44.0)
    assert (team.summary.ahead, team.summary.behind, team.summary.level) == (1, 1, 0)


def test_a_team_with_no_trades(sleeper: FakeSleeper) -> None:
    for week in range(1, 15):
        sleeper.routes[transactions_path(week)] = []

    team = my_team(sleeper)

    assert (team.skipped, team.trades, team.summary) == (NO_TRADES, (), None)
    assert team.roster == 1
    assert not any("/matchups/" in request for request in sleeper.requests)


def test_a_league_without_a_team(sleeper: FakeSleeper) -> None:
    report = review(sleeper)

    other = report.teams[1]
    assert other.skipped == NO_TEAM
    assert other.roster is None


def test_nothing_is_read_without_a_finished_week(sleeper: FakeSleeper) -> None:
    client = sleeper.client()
    user, _, leagues = fetch_leagues(client, "test_manager")
    lineups = fetch_lineups(client, user, leagues)
    before = len(sleeper.requests)

    report = review_trades(client, user, lineups, Results(waiver_dataset(), 2026, []))

    assert report.teams == []
    assert len(sleeper.requests) == before


def test_owner_trades_keeps_the_completed_trades_of_the_roster(sleeper: FakeSleeper) -> None:
    client = sleeper.client()
    league = League.model_validate(league_json())

    starts: dict[int, datetime | None] = {week: kickoff(week) for week in range(1, 6)}
    found = owner_trades(league_transactions(client, league, [3, 5]), 1, starts)

    assert [trade.transaction_id for trade in found] == [SWAP_ID]
    assert [request for request in sleeper.requests if "/transactions/" in request] == [
        transactions_path(week) for week in (1, 2, 3, 4, 5)
    ]


def off_the_roster(sleeper: FakeSleeper, player_id: str, weeks: Iterable[int]) -> None:
    """Take a player off the test manager's side of each of `weeks`."""
    for week in weeks:
        side = sleeper.routes[f"/league/{LEAGUE_ID}/matchups/{week}"][0]
        if player_id in side["starters"]:
            side["starters"].remove(player_id)
        side["players"].remove(player_id)
        del side["players_points"][player_id]


# The Thursday before a week's games, and the Tuesday after them.
BEFORE = timedelta(days=-3)
AFTER = timedelta(days=2)


def test_credit_stops_where_the_team_let_the_player_go(sleeper: FakeSleeper) -> None:
    """The test manager drops Flex Option on the Thursday before week 13's games and picks him
    up again on the Thursday before week 14's, so the trade is credited with weeks 11 and 12
    only, although week 14 lists him again."""
    sleeper.routes[transactions_path(13)] = [
        owner_move("13", 13, kickoff(13) + BEFORE, drops={"108": 1})
    ]
    sleeper.routes[transactions_path(14)] = [
        owner_move("14", 14, kickoff(14) + BEFORE, adds={"108": 1})
    ]
    off_the_roster(sleeper, "108", [13])

    _, trade = my_team(sleeper).trades

    (got,) = trade.got(1)
    assert (got.started, got.rostered) == (20.0, 20.0)
    assert (got.weeks_started, got.weeks_rostered) == (2, 2)
    # Wherever he played, he still scored every week.
    assert got.since is not None
    assert got.since.points == 42.0


def test_a_player_dropped_after_a_week_s_games_keeps_that_week(sleeper: FakeSleeper) -> None:
    """The test manager drops Flex Option the day after week 12's games, and Sleeper lists the
    drop under week 12, whose matchups still show him in the lineup."""
    sleeper.routes[transactions_path(12)] = [
        owner_move("12", 12, kickoff(12) + timedelta(days=1), drops={"108": 1})
    ]
    off_the_roster(sleeper, "108", [13, 14])

    _, trade = my_team(sleeper).trades

    (got,) = trade.got(1)
    assert (got.started, got.rostered) == (20.0, 20.0)
    assert (got.weeks_started, got.weeks_rostered) == (2, 2)


def end_in_week_13(sleeper: FakeSleeper) -> None:
    """Four teams play the test manager's league's playoffs, of weeks 12 and 13, so its last
    week is week 13. The other league counts every finished week."""
    ends = {"playoff_week_start": 12, "playoff_teams": 4}
    league = league_json(settings=league_json()["settings"] | ends)
    sleeper.routes[f"/user/{USER_ID}/leagues/nfl/2026"][0] = league
    sleeper.routes[f"/league/{LEAGUE_ID}"] = league


def cut_down_by_week_13(sleeper: FakeSleeper) -> None:
    """The test manager's league cuts a team each week, and its matchups show that it was over
    after week 13."""
    cut_each_week(sleeper, range(1, 15), keep=(1, 2), back=True)


@pytest.mark.parametrize(
    "end", [end_in_week_13, cut_down_by_week_13], ids=["playoffs", "cut each week"]
)
def test_a_player_dropped_after_the_league_s_last_game_keeps_its_last_week(
    sleeper: FakeSleeper, end: Callable[[FakeSleeper], None]
) -> None:
    """The test manager drops Flex Option two days after week 13's games, the league's last,
    and Sleeper lists the drop under week 13."""
    end(sleeper)
    sleeper.routes[transactions_path(13)] = [
        owner_move("13", 13, kickoff(13) + AFTER, drops={"108": 1})
    ]

    team = review(sleeper).teams[0]

    assert team.last_week == 13
    _, trade = team.trades
    (got,) = trade.got(1)
    assert (got.started, got.rostered) == (30.0, 30.0)
    assert (got.weeks_started, got.weeks_rostered) == (3, 3)


def test_a_player_traded_away_after_a_week_s_games_keeps_that_week(sleeper: FakeSleeper) -> None:
    """The test manager trades Flex Option on to the rival on the Tuesday after week 12's
    games, and Sleeper lists the trade under week 12."""
    sleeper.routes[transactions_path(12)] = [
        transaction_json(
            "600000000000000012",
            12,
            status_updated=millis(kickoff(12) + AFTER),
            adds={"108": 2},
            drops={"108": 1},
        )
    ]
    off_the_roster(sleeper, "108", [13, 14])

    _, trade, away = my_team(sleeper).trades

    assert away.transaction_id == "600000000000000012"
    (got,) = trade.got(1)
    assert (got.started, got.rostered) == (20.0, 20.0)
    assert (got.weeks_started, got.weeks_rostered) == (2, 2)


def test_a_player_taken_with_a_pick_and_dropped_after_a_week_s_games_keeps_that_week(
    sleeper: FakeSleeper,
) -> None:
    """The test manager drops Wire Wonder, taken with the pick the swap got him, on the Tuesday
    after week 2's games, and Sleeper lists the drop under week 2. He picks him up again the
    next day, listed under week 3, so every week's matchups show him, but the pick is credited
    with weeks 1 and 2 only."""
    sleeper.routes[transactions_path(2)] = [
        owner_move("2", 2, kickoff(2) + AFTER, drops={"201": 1})
    ]
    sleeper.routes[transactions_path(3)] = [
        owner_move("3", 3, kickoff(2) + AFTER + timedelta(days=1), adds={"201": 1})
    ]

    swap, _ = my_team(sleeper).trades

    (got,) = swap.got(1)
    assert got.name == "Wire Wonder"
    assert (got.started, got.rostered) == (24.0, 24.0)
    assert (got.weeks_started, got.weeks_rostered) == (2, 2)


@pytest.mark.parametrize(
    ("off_from", "started", "weeks"),
    [pytest.param(13, 20.0, 2, id="after the games"), pytest.param(12, 10.0, 1, id="before")],
)
def test_a_drop_without_a_time_keeps_its_week_where_its_matchups_show_the_player(
    sleeper: FakeSleeper, off_from: int, started: float, weeks: int
) -> None:
    """Neither the week 10 trade nor the test manager's drop of Flex Option listed under week
    12 has a time. Week 12's matchups still show him, so the drop came after the week's games,
    or no longer do, so it came before them."""
    sleeper.routes[transactions_path(10)] = [trade_json(status_updated=None, created=None)]
    sleeper.routes[transactions_path(11)] = []
    sleeper.routes[transactions_path(12)] = [owner_move("12", 12, None, drops={"108": 1})]
    off_the_roster(sleeper, "108", range(off_from, 15))

    _, trade = my_team(sleeper).trades

    assert trade.transaction_id == TRADE_ID
    (got,) = trade.got(1)
    assert (got.started, got.weeks_started, got.weeks_rostered) == (started, weeks, weeks)


def test_a_player_dropped_and_got_back_between_two_weeks_games_counts_once(
    sleeper: FakeSleeper,
) -> None:
    """The test manager drops Flex Option on the Tuesday after week 12's games, listed under
    week 12, and picks him up again the next day, listed under week 13. Every week's matchups
    show him, but the trade is credited with weeks 11 and 12 only."""
    sleeper.routes[transactions_path(12)] = [
        owner_move("12", 12, kickoff(12) + AFTER, drops={"108": 1})
    ]
    sleeper.routes[transactions_path(13)] = [
        owner_move("13", 13, kickoff(12) + AFTER + timedelta(days=1), adds={"108": 1})
    ]

    _, trade = my_team(sleeper).trades

    (got,) = trade.got(1)
    assert (got.started, got.rostered) == (20.0, 20.0)
    assert (got.weeks_started, got.weeks_rostered) == (2, 2)


AWAY_ID = "600000000000000012"
BACK_ID = "600000000000000013"


def without_kickoffs(dataset: Dataset, week: int) -> Dataset:
    """The dataset with no kickoff time for a week's games."""
    games = [
        replace(game, kickoff=None) if game.week == week else game
        for game in dataset.schedule.games
    ]
    return replace(dataset, schedule=Schedule(games))


@pytest.mark.parametrize(
    ("away", "back", "no_time_for"),
    [
        pytest.param(
            kickoff(12) + AFTER, kickoff(12) + AFTER + timedelta(days=1), None, id="timed"
        ),
        pytest.param(None, kickoff(12) + AFTER + timedelta(days=1), None, id="away untimed"),
        pytest.param(kickoff(12) + AFTER, None, None, id="back untimed"),
        pytest.param(
            kickoff(12) + AFTER, kickoff(12) + AFTER + timedelta(days=1), 11, id="week 11"
        ),
    ],
)
def test_a_player_traded_away_and_got_back_counts_each_week_once(
    sleeper: FakeSleeper, away: datetime | None, back: datetime | None, no_time_for: int | None
) -> None:
    """The test manager trades Flex Option to the rival on the Tuesday after week 12's games,
    listed under week 12, and gets him back in another trade the next day, listed under week
    13. Every week's matchups show him. A trade, or the schedule for week 11's games, has no
    time. Weeks 11 and 12 go to the week 10 trade, and weeks 13 and 14 to the one back."""
    sleeper.routes[transactions_path(12)] = [
        transaction_json(
            AWAY_ID,
            12,
            status_updated=millis(away) if away else None,
            adds={"108": 2},
            drops={"108": 1},
        )
    ]
    sleeper.routes[transactions_path(13)] = [
        transaction_json(
            BACK_ID,
            13,
            status_updated=millis(back) if back else None,
            adds={"108": 1},
            drops={"108": 2},
        )
    ]
    dataset = waiver_dataset()
    if no_time_for is not None:
        dataset = without_kickoffs(dataset, no_time_for)

    trades = {trade.transaction_id: trade for trade in my_team(sleeper, dataset).trades}

    (got,) = trades[TRADE_ID].got(1)
    assert (got.started, got.rostered, got.weeks_rostered) == (20.0, 20.0, 2)
    assert trades[BACK_ID].weeks == (13, 14)
    (again,) = trades[BACK_ID].got(1)
    assert (again.started, again.rostered, again.weeks_rostered) == (10.0, 20.0, 2)


def test_a_player_taken_with_a_pick_and_dropped_without_a_time_keeps_his_weeks(
    sleeper: FakeSleeper,
) -> None:
    """The test manager drops Wire Wonder, taken with the pick the swap got him, in a move
    listed under week 2 with no time, and picks him up again on the Wednesday after week 2's
    games. Every week's matchups show him, so the drop came after week 2's games: the pick is
    credited with weeks 1 and 2."""
    sleeper.routes[transactions_path(2)] = [owner_move("2", 2, None, drops={"201": 1})]
    sleeper.routes[transactions_path(3)] = [
        owner_move("3", 3, kickoff(2) + AFTER + timedelta(days=1), adds={"201": 1})
    ]

    swap, _ = my_team(sleeper).trades

    (got,) = swap.got(1)
    assert (got.started, got.rostered) == (24.0, 24.0)
    assert (got.weeks_started, got.weeks_rostered) == (2, 2)


def test_a_player_dropped_without_a_time_and_traded_back_the_same_week_counts_once(
    sleeper: FakeSleeper,
) -> None:
    """The test manager drops Wire Wonder, taken with the pick the swap got him, in a move listed
    under week 12 with no time. The rival claims him, and trades him back on the Thursday
    before week 12's games, listed under week 12. Every week's matchups show him on the test
    manager's roster, so he was dropped first: the swap is credited with weeks 1 to 11, and the
    trade back with weeks 12 to 14."""
    sleeper.routes[transactions_path(12)] = [
        owner_move("12", 12, None, drops={"201": 1}),
        transaction_json(
            "600000000000000014",
            12,
            type="waiver",
            status_updated=millis(kickoff(12) - timedelta(days=4)),
            roster_ids=[2],
            adds={"201": 2},
        ),
        transaction_json(
            BACK_ID,
            12,
            status_updated=millis(kickoff(12) + BEFORE),
            adds={"201": 1},
            drops={"201": 2},
        ),
    ]

    trades = {trade.transaction_id: trade for trade in my_team(sleeper).trades}

    (drafted,) = trades[SWAP_ID].got(1)
    assert (drafted.started, drafted.rostered, drafted.weeks_rostered) == (24.0, 132.0, 11)
    (back,) = trades[BACK_ID].got(1)
    assert (back.started, back.rostered, back.weeks_rostered) == (0.0, 36.0, 3)


@pytest.mark.parametrize(
    "made", [kickoff(4) + AFTER, None], ids=["after week 4's games", "without a time"]
)
def test_a_player_taken_with_a_pick_counts_from_the_trade_when_it_came_later(
    sleeper: FakeSleeper, made: datetime | None
) -> None:
    """The swap goes through after the draft: on the Tuesday after week 4's games, or with no
    time, and Sleeper lists it under week 5. Wire Wonder counts from week 5."""
    swap = swap_json(leg=5, status_updated=millis(made) if made else None)
    sleeper.routes[transactions_path(1)] = sleeper.routes[transactions_path(1)][1:]
    sleeper.routes[transactions_path(5)] = [swap]

    swap, _ = my_team(sleeper).trades

    assert swap.weeks == tuple(range(5, 15))
    (got,) = swap.got(1)
    assert (got.started, got.weeks_rostered) == (0.0, 10)
    assert got.since is not None
    assert got.since.games == 10


def test_team_names_fall_back_to_the_roster_number() -> None:
    rosters = [
        Roster(roster_id=1, owner_id=USER_ID),
        Roster(roster_id=2, owner_id=RIVAL_ID),
        Roster(roster_id=3, owner_id=None),
    ]

    names = team_names(rosters, {RIVAL_ID: "Rival Manager"}, 1)

    assert names == {1: "your team", 2: "Rival Manager", 3: "team 3"}


def side_json(roster_id: int, players: list[str] | None, **fields: Any) -> dict[str, Any]:
    return {
        "roster_id": roster_id,
        "matchup_id": 1,
        "players": players,
        "starters": players,
    } | fields


def test_league_weeks_gives_a_side_only_while_the_team_is_in() -> None:
    league = League.model_validate(league_json(settings={"playoff_week_start": 4}))
    weeks = {
        1: [Matchup.model_validate(side_json(1, None))],
        2: [Matchup.model_validate(side_json(1, ["101"]))],
        3: [Matchup.model_validate(side_json(1, ["101"]))],
        4: [Matchup.model_validate(side_json(1, ["101"], matchup_id=None))],
        5: [Matchup.model_validate(side_json(1, None))],
        6: [Matchup.model_validate(side_json(1, ["101"]))],
    }
    lineups = LeagueWeeks(league, weeks)

    assert lineups.side(1, 1) is None
    assert lineups.side(1, 2) is not None
    assert lineups.side(1, 3) is not None
    # The playoffs without a game.
    assert lineups.side(1, 4) is None
    # Out, and whatever Sleeper shows afterwards.
    assert lineups.side(1, 5) is None
    assert lineups.side(1, 6) is None
    assert lineups.side(2, 2) is None
    assert lineups.side(1, 7) is None
    # A week the matchups were not read for, in a league where nobody is out.
    assert LeagueWeeks(league, {2: weeks[2]}).side(1, 3) is None
    # A week Sleeper has no side for does not put the team out.
    gap = LeagueWeeks(league, {2: weeks[2], 3: [], 4: weeks[6]})
    assert gap.side(1, 3) is None
    assert gap.side(1, 4) is not None


def test_league_weeks_knows_the_last_week_a_team_was_in() -> None:
    league = League.model_validate(league_json())
    out = {
        1: [Matchup.model_validate(side_json(1, None))],
        2: [Matchup.model_validate(side_json(1, ["101"]))],
        3: [Matchup.model_validate(side_json(1, ["101"]))],
        4: [],
        5: [Matchup.model_validate(side_json(1, None))],
        6: [Matchup.model_validate(side_json(1, ["101"]))],
    }

    assert LeagueWeeks(league, out).last_week(1) == 3
    assert LeagueWeeks(league, out).last_week(2) is None
    assert LeagueWeeks(league, {2: out[2], 3: out[3]}).last_week(1) is None
    assert LeagueWeeks(league, {1: out[1]}).last_week(1) is None
