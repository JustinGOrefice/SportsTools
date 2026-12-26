"""A league's waiver moves, read from a stand-in for Sleeper and graded on made-up results."""

from collections.abc import Iterable
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from sportstools.backtest.replay import finished_weeks
from sportstools.projections.models import Dataset, Schedule
from sportstools.review.claims import Bid
from sportstools.review.draft import Outcome
from sportstools.review.draft_review import Results, season_outcomes
from sportstools.review.season import NO_TEAM
from sportstools.review.trade_review import LeagueWeeks
from sportstools.review.transactions import league_transactions
from sportstools.review.waiver_report import heading
from sportstools.review.waiver_review import (
    NO_MOVES,
    LeagueContext,
    TeamWaivers,
    WaiversReview,
    compare_to_free_agents,
    free_agents_when,
    review_waivers,
    rostered_in,
    seen_after,
)
from sportstools.review.waivers import Pickup
from sportstools.sleeper.lineup import fetch_leagues, fetch_lineups
from sportstools.sleeper.models import League, Matchup, Transaction
from tests.fakes import LEAGUE_ID, USER_ID, FakeSleeper, league_json, log
from tests.review.builders import CUT_END, cut_each_week
from tests.review.trade_builders import kickoff, millis, transaction_json, transactions_path
from tests.review.waiver_builders import (
    CLAIM_ID,
    CLAIM_MADE,
    FAILED_ID,
    FAILED_MADE,
    MOVE_ID,
    MOVE_MADE,
    claim_json,
    failed_json,
    move_json,
    rival_claim_json,
    side_json,
    waiver_moves_dataset,
    waiver_moves_sleeper,
)


@pytest.fixture
def sleeper() -> FakeSleeper:
    return waiver_moves_sleeper()


def review(sleeper: FakeSleeper, dataset: Dataset | None = None) -> WaiversReview:
    client = sleeper.client()
    user, _, leagues = fetch_leagues(client, "test_manager")
    lineups = fetch_lineups(client, user, leagues)
    dataset = dataset or waiver_moves_dataset()
    weeks = finished_weeks(dataset.schedule, 2026)
    return review_waivers(client, user, lineups, Results(dataset, 2026, weeks))


def my_team(sleeper: FakeSleeper, dataset: Dataset | None = None) -> TeamWaivers:
    report = review(sleeper, dataset)
    assert list(report.weeks) == list(range(1, 15))
    return report.teams[0]


def test_only_the_owners_claims_and_moves_are_reviewed(sleeper: FakeSleeper) -> None:
    team = my_team(sleeper)

    assert team.skipped is None
    assert team.roster == 1
    assert [move.transaction_id for move in team.moves] == [CLAIM_ID, MOVE_ID, FAILED_ID]
    assert team.names == {1: "your team", 2: "Rival Manager"}


def test_a_claim_is_graded_on_the_weeks_after_it_went_through(sleeper: FakeSleeper) -> None:
    claim, move, failed = my_team(sleeper).moves

    assert (claim.kind, claim.week, claim.made, claim.bid) == ("waiver", 3, CLAIM_MADE, 15)
    assert claim.weeks == tuple(range(3, 15))
    assert not claim.failed
    assert (move.kind, move.week, move.made, move.bid) == ("free_agent", 6, MOVE_MADE, None)
    assert move.weeks == tuple(range(6, 15))
    assert failed.weeks == tuple(range(9, 15))


def test_a_pickup_is_credited_with_his_points_in_the_lineup(sleeper: FakeSleeper) -> None:
    claim, move, _ = my_team(sleeper).moves

    (reserve,) = claim.adds
    assert (reserve.name, reserve.position) == ("Deep Reserve", "TE")
    # Started in weeks 3 to 6, on the bench from week 7 to week 14.
    assert (reserve.started, reserve.rostered) == (14.0, 42.0)
    assert (reserve.weeks_started, reserve.weeks_rostered) == (4, 12)
    assert reserve.since is not None
    # 2 receptions and 15 yards a week, over twelve weeks.
    assert (reserve.since.points, reserve.since.games) == (42.0, 12)
    (back,) = move.adds
    assert (back.name, back.started, back.rostered) == ("Spare Back", 72.0, 81.0)
    assert (back.weeks_started, back.weeks_rostered) == (8, 9)
    assert back.since is not None
    assert back.since.points == 81.0


def test_a_pickup_is_set_against_the_free_agents_of_his_position(sleeper: FakeSleeper) -> None:
    claim, move, _ = my_team(sleeper).moves

    (reserve,) = claim.adds
    # No other tight end was free that week.
    assert (reserve.outscored_by, reserve.best_available) == (0, None)
    assert reserve.unbeaten
    (back,) = move.adds
    # Hot Hand, a running back nobody had, scored more. Sore Catcher, a free receiver who
    # scored more still, is not of his position.
    assert back.outscored_by == 1
    assert back.best_available is not None
    assert (back.best_available.name, back.best_available.points) == ("Hot Hand", 126.0)
    assert not back.unbeaten


def test_credit_stops_where_the_team_let_the_player_go(sleeper: FakeSleeper) -> None:
    """Deep Reserve is dropped in week 7 and claimed again in week 10. The week 3 claim is
    credited with weeks 3 to 6, and the week 10 claim with weeks 10 to 14, not both with
    the later weeks."""
    sleeper.routes[transactions_path(7)] = [
        move_json(
            transaction_id="610000000000000007",
            leg=7,
            status_updated=millis(datetime(2026, 10, 21, 12, tzinfo=UTC)),
            adds=None,
            drops={"203": 1},
        )
    ]
    sleeper.routes[transactions_path(10)] = [
        claim_json(
            transaction_id="610000000000000010",
            leg=10,
            status_updated=millis(datetime(2026, 11, 11, 12, tzinfo=UTC)),
            adds={"203": 1},
            drops=None,
        )
    ]
    for week in (7, 8, 9):
        side = sleeper.routes[f"/league/{LEAGUE_ID}/matchups/{week}"][0]
        side["players"].remove("203")
        del side["players_points"]["203"]

    first, _, _, _, again = my_team(sleeper).moves

    (reserve,) = first.adds
    assert (reserve.started, reserve.rostered) == (14.0, 14.0)
    assert (reserve.weeks_started, reserve.weeks_rostered) == (4, 4)
    assert reserve.since is not None
    assert reserve.since.games == 12
    (back,) = again.adds
    assert (back.started, back.rostered) == (0.0, 17.5)
    assert (back.weeks_started, back.weeks_rostered) == (0, 5)


def drop_deep_reserve(sleeper: FakeSleeper, week: int, moment: datetime | None) -> None:
    """A free-agent move of the owner's dropping Deep Reserve, listed under `week`, with no time
    when `moment` is None."""
    sleeper.routes[transactions_path(week)].append(
        move_json(
            transaction_id="610000000000000040",
            leg=week,
            status_updated=millis(moment) if moment else None,
            adds=None,
            drops={"203": 1},
        )
    )


# The Tuesday after week 6's games.
AFTER_WEEK_6 = kickoff(6) + timedelta(days=2)


@pytest.mark.parametrize("moment", [AFTER_WEEK_6, None], ids=["on the Tuesday", "without a time"])
def test_a_pickup_dropped_after_a_week_s_games_keeps_that_week(
    sleeper: FakeSleeper, moment: datetime | None
) -> None:
    """Deep Reserve, claimed in week 3, is dropped on the Tuesday after week 6's games, or with
    no time, and Sleeper lists the drop under week 6, whose matchups still show him in the
    lineup."""
    drop_deep_reserve(sleeper, 6, moment)
    for week in range(7, 15):
        side = sleeper.routes[f"/league/{LEAGUE_ID}/matchups/{week}"][0]
        side["players"].remove("203")
        del side["players_points"]["203"]

    moves = {move.transaction_id: move for move in my_team(sleeper).moves}

    (reserve,) = moves[CLAIM_ID].adds
    assert (reserve.started, reserve.rostered) == (14.0, 14.0)
    assert (reserve.weeks_started, reserve.weeks_rostered) == (4, 4)


def test_a_pickup_dropped_without_a_time_before_the_week_s_games_does_not_keep_it(
    sleeper: FakeSleeper,
) -> None:
    """Deep Reserve's drop, listed under week 6, has no time, and week 6's matchups no longer
    show him: the drop came before the week's games."""
    drop_deep_reserve(sleeper, 6, None)
    for week in range(6, 15):
        side = sleeper.routes[f"/league/{LEAGUE_ID}/matchups/{week}"][0]
        if "203" in side["starters"]:
            side["starters"].remove("203")
        side["players"].remove("203")
        del side["players_points"]["203"]

    moves = {move.transaction_id: move for move in my_team(sleeper).moves}

    (reserve,) = moves[CLAIM_ID].adds
    assert (reserve.started, reserve.rostered) == (10.5, 10.5)
    assert (reserve.weeks_started, reserve.weeks_rostered) == (3, 3)


@pytest.mark.parametrize("listed_under", [6, 7])
def test_a_pickup_dropped_and_claimed_again_between_two_weeks_games_counts_once(
    sleeper: FakeSleeper, listed_under: int
) -> None:
    """Deep Reserve is dropped on the Tuesday after week 6's games, listed under week 6, and
    claimed again the next day, listed under week 6 or week 7. Every week's matchups show him.
    Week 6 goes to the first claim, and weeks 7 to 14 to the second."""
    drop_deep_reserve(sleeper, 6, AFTER_WEEK_6)
    sleeper.routes[transactions_path(listed_under)].append(
        claim_json(
            transaction_id="610000000000000041",
            leg=listed_under,
            status_updated=millis(AFTER_WEEK_6 + timedelta(days=1)),
            adds={"203": 1},
            drops=None,
        )
    )

    moves = {move.transaction_id: move for move in my_team(sleeper).moves}

    (first,) = moves[CLAIM_ID].adds
    assert (first.started, first.rostered) == (14.0, 14.0)
    assert (first.weeks_started, first.weeks_rostered) == (4, 4)
    (again,) = moves["610000000000000041"].adds
    assert (again.started, again.rostered) == (0.0, 28.0)
    assert (again.weeks_started, again.weeks_rostered) == (0, 8)


# Deep Reserve's claim again, listed under week 6 or 7.
AGAIN_ID = "610000000000000041"


def without_kickoffs(dataset: Dataset, week: int) -> Dataset:
    """The dataset with no kickoff time for a week's games."""
    games = [
        replace(game, kickoff=None) if game.week == week else game
        for game in dataset.schedule.games
    ]
    return replace(dataset, schedule=Schedule(games))


@pytest.mark.parametrize(
    ("dropped", "claimed", "no_time_for"),
    [
        pytest.param((6, AFTER_WEEK_6), (7, AFTER_WEEK_6 + timedelta(days=1)), None, id="timed"),
        pytest.param((6, None), (7, AFTER_WEEK_6 + timedelta(days=1)), None, id="drop untimed"),
        pytest.param((6, AFTER_WEEK_6), (7, None), None, id="claim untimed"),
        pytest.param((6, None), (7, None), None, id="both untimed"),
        pytest.param((6, AFTER_WEEK_6), (7, AFTER_WEEK_6 + timedelta(days=1)), 5, id="week 5"),
        # Listed under the same week, one of them without a time.
        pytest.param((6, AFTER_WEEK_6), (6, None), None, id="one week, claim untimed"),
        pytest.param((6, None), (6, AFTER_WEEK_6 + timedelta(days=1)), None, id="one week, drop"),
    ],
)
def test_a_pickup_got_back_counts_each_week_once_where_a_move_or_a_week_has_no_time(
    sleeper: FakeSleeper,
    dropped: tuple[int, datetime | None],
    claimed: tuple[int, datetime | None],
    no_time_for: int | None,
) -> None:
    """Deep Reserve, claimed in week 3, is dropped after week 6's games and claimed again the
    next day, and every week's matchups show him. A move, or the schedule for week 5's games,
    has no time. Weeks 3 to 6 go to the first claim, and weeks 7 to 14 to the second."""
    drop_deep_reserve(sleeper, *dropped)
    week, moment = claimed
    sleeper.routes[transactions_path(week)].append(
        claim_json(
            transaction_id=AGAIN_ID,
            leg=week,
            status_updated=millis(moment) if moment else None,
            adds={"203": 1},
            drops=None,
        )
    )
    dataset = waiver_moves_dataset()
    if no_time_for is not None:
        dataset = without_kickoffs(dataset, no_time_for)

    moves = {move.transaction_id: move for move in my_team(sleeper, dataset).moves}

    (first,) = moves[CLAIM_ID].adds
    assert (first.started, first.rostered) == (14.0, 14.0)
    assert (first.weeks_started, first.weeks_rostered) == (4, 4)
    # The second claim is graded from week 7, or, without a time, from the week it is listed
    # under.
    assert moves[AGAIN_ID].weeks == tuple(range(7 if moment else week, 15))
    (again,) = moves[AGAIN_ID].adds
    assert (again.started, again.rostered) == (0.0, 28.0)
    assert (again.weeks_started, again.weeks_rostered) == (0, 8)


def test_a_drop_and_a_claim_again_listed_under_one_week_without_a_time_count_each_week_once(
    sleeper: FakeSleeper,
) -> None:
    """Neither Deep Reserve's drop nor his claim again, both listed under week 6, has a time,
    and every week's matchups show him. Which went first, and whether before week 6's games,
    cannot be told: week 6 goes to the second claim, and no week counts twice."""
    drop_deep_reserve(sleeper, 6, None)
    sleeper.routes[transactions_path(6)].append(
        claim_json(transaction_id=AGAIN_ID, leg=6, status_updated=None, adds={"203": 1}, drops=None)
    )

    moves = {move.transaction_id: move for move in my_team(sleeper).moves}

    (first,) = moves[CLAIM_ID].adds
    assert (first.rostered, first.weeks_rostered) == (10.5, 3)
    (again,) = moves[AGAIN_ID].adds
    assert (again.rostered, again.weeks_rostered) == (31.5, 9)


@pytest.mark.parametrize("on_before", [True, False], ids=["on the roster", "not on it"])
def test_a_drop_without_a_time_and_a_pickup_the_same_week_go_by_the_matchups(
    sleeper: FakeSleeper, on_before: bool
) -> None:
    """The owner drops Flex Option in a move listed under week 6 with no time, and picks him up
    on the Thursday before week 6's games, listed under week 6. Which came first cannot be told
    from the times. Every week's matchups show him, so he was dropped first and picked up
    again; or only week 6's do, so he was picked up first and dropped after the week's games."""
    owners = sleeper.routes[transactions_path(6)]
    owners.append(
        move_json(
            transaction_id="610000000000000042",
            status_updated=None,
            adds=None,
            drops={"108": 1},
        )
    )
    owners.append(
        move_json(
            transaction_id="610000000000000043",
            status_updated=millis(kickoff(6) - timedelta(days=3)),
            adds={"108": 1},
        )
    )
    if not on_before:
        for week in (*range(1, 6), *range(7, 15)):
            side = sleeper.routes[f"/league/{LEAGUE_ID}/matchups/{week}"][0]
            side["starters"] = [player for player in side["starters"] if player != "108"]
            side["players"].remove("108")
            del side["players_points"]["108"]

    moves = {move.transaction_id: move for move in my_team(sleeper).moves}

    (flex,) = moves["610000000000000043"].adds
    weeks = 9 if on_before else 1
    assert (flex.rostered, flex.weeks_rostered) == (10.0 * weeks, weeks)


def test_a_drop_without_a_time_after_a_pickup_the_same_week_ends_that_pickup(
    sleeper: FakeSleeper,
) -> None:
    """The owner picks up Hot Hand on the Monday after week 4's games and drops him in a move
    with no time, both listed under week 4, and claims him again on the Wednesday, listed
    under week 5. The drop is placed just before week 4's games, ahead of the pickup, but the
    matchups list Hot Hand on the owner's roster from week 5 only, so the drop ended the
    pickup. Weeks 5 to 14 count for the claim again."""
    owners = sleeper.routes[transactions_path(4)]
    owners.append(
        move_json(
            transaction_id="610000000000000044",
            leg=4,
            status_updated=millis(kickoff(4) + timedelta(days=1)),
            adds={"207": 1},
        )
    )
    owners.append(
        move_json(
            transaction_id="610000000000000045",
            leg=4,
            status_updated=None,
            adds=None,
            drops={"207": 1},
        )
    )
    sleeper.routes[transactions_path(5)].append(
        claim_json(
            transaction_id=AGAIN_ID,
            leg=5,
            status_updated=millis(kickoff(4) + timedelta(days=3)),
            adds={"207": 1},
            drops=None,
        )
    )
    for week in range(5, 15):
        side = sleeper.routes[f"/league/{LEAGUE_ID}/matchups/{week}"][0]
        side["players"].append("207")
        side["players_points"]["207"] = 14.0

    moves = {move.transaction_id: move for move in my_team(sleeper).moves}

    (first,) = moves["610000000000000044"].adds
    assert (first.rostered, first.weeks_rostered) == (0.0, 0)
    (again,) = moves[AGAIN_ID].adds
    assert (again.rostered, again.weeks_rostered) == (140.0, 10)


def test_a_player_a_rival_dropped_later_in_the_week_was_not_free(sleeper: FakeSleeper) -> None:
    """Hot Hand is on the rival's roster until the rival drops him the day after the week 6
    pickup. Week 6's list leaves him out, but he was not free when the pickup was made."""
    for week in range(1, 6):
        side = sleeper.routes[f"/league/{LEAGUE_ID}/matchups/{week}"][1]
        side["players"].append("207")
        side["players_points"]["207"] = 14.0
    sleeper.routes[transactions_path(6)].append(
        move_json(
            transaction_id="610000000000000008",
            status_updated=millis(MOVE_MADE + timedelta(days=1)),
            roster_ids=[2],
            adds=None,
            drops={"207": 2},
        )
    )

    _, move, _ = my_team(sleeper).moves

    (back,) = move.adds
    assert (back.outscored_by, back.best_available) == (0, None)


def test_a_player_a_rival_added_later_in_the_week_was_free(sleeper: FakeSleeper) -> None:
    """The rival signs Hot Hand the day after the week 6 pickup, so week 6's list has him on
    a roster, but he was free when the pickup was made."""
    for week in range(6, 15):
        side = sleeper.routes[f"/league/{LEAGUE_ID}/matchups/{week}"][1]
        side["players"].append("207")
        side["players_points"]["207"] = 14.0
    sleeper.routes[transactions_path(6)].append(
        move_json(
            transaction_id="610000000000000008",
            status_updated=millis(MOVE_MADE + timedelta(days=1)),
            roster_ids=[2],
            adds={"207": 2},
        )
    )

    _, move, _ = my_team(sleeper).moves

    (back,) = move.adds
    assert back.outscored_by == 1
    assert back.best_available is not None
    assert back.best_available.name == "Hot Hand"


def list_hot_hand(sleeper: FakeSleeper, weeks: Iterable[int], roster: int = 2) -> None:
    """Sleeper's matchups list Hot Hand on a roster in `weeks`, the rival's unless another is
    given."""
    for week in weeks:
        side = sleeper.routes[f"/league/{LEAGUE_ID}/matchups/{week}"][roster - 1]
        side["players"].append("207")
        side["players_points"]["207"] = 14.0


def rival_move(
    sleeper: FakeSleeper, transaction_id: str, week: int, moment: datetime | None, **fields: Any
) -> None:
    """A free-agent move of the rival's, listed under `week` and made at `moment`, with no time
    when `moment` is None."""
    move = move_json(
        transaction_id=transaction_id,
        leg=week,
        status_updated=millis(moment) if moment else None,
        roster_ids=[2],
        adds=None,
    )
    sleeper.routes[transactions_path(week)].append(move | fields)


def pick_up_after_week_6(sleeper: FakeSleeper) -> None:
    """The owner picks up Spare Back on the Tuesday after week 6's games, in the move Sleeper
    lists under week 6."""
    sleeper.routes[transactions_path(6)][0] = move_json(status_updated=millis(AFTER_WEEK_6))


def against(
    sleeper: FakeSleeper, dataset: Dataset | None = None
) -> tuple[int | None, str | None, float | None]:
    """How many free agents of his position outscored the owner's pickup of Spare Back, and
    the best of them, with what he scored since the move."""
    moves = {move.transaction_id: move for move in my_team(sleeper, dataset).moves}
    (back,) = moves[MOVE_ID].adds
    found = back.best_available
    return back.outscored_by, found.name if found else None, found.points if found else None


MONDAY_AFTER_WEEK_6 = kickoff(6) + timedelta(days=1)


def test_a_pickup_after_a_week_s_games_is_set_against_the_free_agents_then(
    sleeper: FakeSleeper,
) -> None:
    """Nobody has Hot Hand, who scores 14.0 a week in weeks 7 to 14."""
    pick_up_after_week_6(sleeper)

    found = against(sleeper)

    assert found == (1, "Hot Hand", 112.0)


def test_a_player_a_rival_dropped_after_the_week_s_games_was_free_for_a_later_pickup(
    sleeper: FakeSleeper,
) -> None:
    """The rival has Hot Hand through week 6 and drops him on the Monday after week 6's games,
    in a move listed under week 6. Week 6's matchups still list him on the rival's roster, and
    week 7's do not. He was free when the owner picked up Spare Back the next day."""
    pick_up_after_week_6(sleeper)
    list_hot_hand(sleeper, range(1, 7))
    rival_move(sleeper, "610000000000000008", 6, MONDAY_AFTER_WEEK_6, drops={"207": 2})

    found = against(sleeper)

    assert found == (1, "Hot Hand", 112.0)


def test_a_player_a_rival_signed_after_the_week_s_games_was_not_free_for_a_later_pickup(
    sleeper: FakeSleeper,
) -> None:
    """The rival signs Hot Hand on the Monday after week 6's games, listed under week 6, and
    drops him on the Thursday before week 7's games, listed under week 7, so no week's
    matchups list him. He was on the rival's roster when the owner picked up Spare Back on the
    Tuesday."""
    pick_up_after_week_6(sleeper)
    rival_move(sleeper, "610000000000000008", 6, MONDAY_AFTER_WEEK_6, adds={"207": 2})
    rival_move(sleeper, "610000000000000009", 7, kickoff(7) - timedelta(days=3), drops={"207": 2})

    found = against(sleeper)

    assert found == (0, None, None)


def test_a_player_a_rival_signed_after_the_week_s_games_and_kept_was_not_free(
    sleeper: FakeSleeper,
) -> None:
    """The rival signs Hot Hand on the Monday after week 6's games, listed under week 6, and
    keeps him: the matchups list him on its roster from week 7."""
    pick_up_after_week_6(sleeper)
    rival_move(sleeper, "610000000000000008", 6, MONDAY_AFTER_WEEK_6, adds={"207": 2})
    list_hot_hand(sleeper, range(7, 15))

    found = against(sleeper)

    assert found == (0, None, None)


def test_a_player_dropped_before_a_week_s_games_and_still_listed_was_free_after_them(
    sleeper: FakeSleeper,
) -> None:
    """The rival drops Hot Hand on the Thursday before week 6's games, in a move listed under
    week 6, and week 6's matchups still list him on its roster, as they do for a few players
    dropped before a week's games. Week 7's do not. He was free when the owner picked up
    Spare Back on the Tuesday after week 6's games."""
    pick_up_after_week_6(sleeper)
    list_hot_hand(sleeper, range(1, 7))
    rival_move(sleeper, "610000000000000008", 6, kickoff(6) - timedelta(days=3), drops={"207": 2})

    found = against(sleeper)

    assert found == (1, "Hot Hand", 112.0)


def test_a_rival_s_signing_with_no_time_comes_just_before_its_week_s_games(
    sleeper: FakeSleeper,
) -> None:
    """The rival signs Hot Hand in a move with no time listed under week 6, and the matchups
    list him on its roster from week 6. The move is placed just before week 6's games, after
    the owner picked up Spare Back on the Wednesday, so Hot Hand was free then."""
    rival_move(sleeper, "610000000000000008", 6, None, adds={"207": 2})
    list_hot_hand(sleeper, range(6, 15))

    found = against(sleeper)

    assert found == (1, "Hot Hand", 126.0)


# Week 7's last game is on Monday night in `with_monday_game`, so the Sunday evening is during
# its games.
SUNDAY_EVENING_OF_WEEK_7 = kickoff(7) + timedelta(hours=4)


def moved_game(dataset: Dataset, week: int, moment: datetime) -> Dataset:
    """The dataset with SEA and NYJ's game of `week` kicking off at `moment`."""
    games = [
        replace(game, kickoff=moment) if (game.week, game.home) == (week, "SEA") else game
        for game in dataset.schedule.games
    ]
    return replace(dataset, schedule=Schedule(games))


def with_monday_game(dataset: Dataset, week: int) -> Dataset:
    """The dataset with SEA and NYJ's game of `week` moved to the Monday night after the
    week's other games."""
    return moved_game(dataset, week, kickoff(week) + timedelta(days=1, hours=7, minutes=15))


def with_thursday_game(dataset: Dataset, week: int) -> Dataset:
    """The dataset with SEA and NYJ's game of `week` moved to the Thursday night before the
    week's other games."""
    return moved_game(dataset, week, kickoff(week) - timedelta(days=2, hours=17, minutes=45))


def test_a_player_a_rival_signed_during_the_next_week_s_games_was_free_before_them(
    sleeper: FakeSleeper,
) -> None:
    """The rival signs Hot Hand on the Sunday evening of week 7, once the day's games have
    kicked off and before Monday night's, in a move listed under week 7. Week 7's matchups
    list him on the rival's roster, as they list most players signed during a week's games.
    He was free when the owner picked up Spare Back on the Tuesday before."""
    pick_up_after_week_6(sleeper)
    rival_move(sleeper, "610000000000000008", 7, SUNDAY_EVENING_OF_WEEK_7, adds={"207": 2})
    list_hot_hand(sleeper, range(7, 15))

    found = against(sleeper, with_monday_game(waiver_moves_dataset(), 7))

    assert found == (1, "Hot Hand", 112.0)


def test_a_player_a_rival_dropped_during_the_next_week_s_games_was_not_free_before_them(
    sleeper: FakeSleeper,
) -> None:
    """The rival has Hot Hand through week 6 and drops him on the Sunday evening of week 7,
    during its games, and week 7's matchups no longer list him. He was on the rival's roster
    when the owner picked up Spare Back on the Tuesday before."""
    pick_up_after_week_6(sleeper)
    list_hot_hand(sleeper, range(1, 7))
    rival_move(sleeper, "610000000000000008", 7, SUNDAY_EVENING_OF_WEEK_7, drops={"207": 2})

    found = against(sleeper, with_monday_game(waiver_moves_dataset(), 7))

    assert found == (0, None, None)


def test_a_player_a_rival_signed_after_the_week_s_games_was_free_before_them(
    sleeper: FakeSleeper,
) -> None:
    """The rival signs Hot Hand on the Tuesday after week 6's games, in a free-agent move
    Sleeper lists under week 6, and the matchups list him on its roster from week 7. He was
    free when the owner picked up Spare Back on the Wednesday before the games, not on a
    reserve list."""
    rival_move(sleeper, "610000000000000008", 6, AFTER_WEEK_6, adds={"207": 2})
    list_hot_hand(sleeper, range(7, 15))

    found = against(sleeper)

    assert found == (1, "Hot Hand", 126.0)


def test_a_player_a_rival_signed_before_a_pickup_and_put_on_ir_was_not_free(
    sleeper: FakeSleeper,
) -> None:
    """On the Wednesday after week 6's games the rival signs Hot Hand and puts him straight on
    IR, and the matchups list him on its roster again from week 10. Sleeper lists the move
    under week 7, and the owner's pickup of Spare Back an hour later under week 6. Hot Hand
    was on the rival's roster when the pickup was made."""
    wednesday = kickoff(6) + timedelta(days=3)
    sleeper.routes[transactions_path(6)][0] = move_json(status_updated=millis(wednesday))
    rival_move(sleeper, "610000000000000008", 7, wednesday - timedelta(hours=1), adds={"207": 2})
    list_hot_hand(sleeper, range(10, 15))

    found = against(sleeper)

    assert found == (0, None, None)


@pytest.mark.parametrize(
    ("week", "signed", "listed", "picked_up"),
    [
        pytest.param(6, MONDAY_AFTER_WEEK_6, (), AFTER_WEEK_6, id="the day before"),
        pytest.param(2, kickoff(2) - timedelta(days=3), range(2, 5), MOVE_MADE, id="weeks before"),
    ],
)
def test_a_player_a_rival_signed_and_kept_off_the_matchups_was_not_free(
    sleeper: FakeSleeper, week: int, signed: datetime, listed: Iterable[int], picked_up: datetime
) -> None:
    """The rival signs Hot Hand before the owner picks up Spare Back, on the Monday before the
    Tuesday pickup after week 6's games, or before week 2's games. It keeps him on IR or its
    taxi squad, so no week's matchups list him after the pickup, and no move lets him go. He
    was on the rival's roster when the pickup was made."""
    sleeper.routes[transactions_path(6)][0] = move_json(status_updated=millis(picked_up))
    rival_move(sleeper, "610000000000000008", week, signed, adds={"207": 2})
    list_hot_hand(sleeper, listed)

    found = against(sleeper)

    assert found == (0, None, None)


def test_a_player_dropped_before_a_pickup_and_still_listed_was_free(sleeper: FakeSleeper) -> None:
    """The rival drops Hot Hand on the Tuesday before week 6's games, the day before the owner
    picks up Spare Back, and week 6's matchups still list him on its roster, as they do for a
    few players dropped before a week's games. He was free when the pickup was made."""
    list_hot_hand(sleeper, range(1, 7))
    rival_move(sleeper, "610000000000000008", 6, MOVE_MADE - timedelta(days=1), drops={"207": 2})

    found = against(sleeper)

    assert found == (1, "Hot Hand", 126.0)


def test_the_moves_are_read_in_the_order_they_went_through(sleeper: FakeSleeper) -> None:
    """The rival signs Hot Hand on the Wednesday before week 6's games and drops him on the
    Monday after them, and Sleeper lists the drop first, newest first, under week 6. He was
    free when the owner picked up Spare Back on the Tuesday."""
    pick_up_after_week_6(sleeper)
    list_hot_hand(sleeper, [6])
    rival_move(sleeper, "610000000000000008", 6, MONDAY_AFTER_WEEK_6, drops={"207": 2})
    rival_move(sleeper, "610000000000000009", 6, MOVE_MADE, adds={"207": 2})

    found = against(sleeper)

    assert found == (1, "Hot Hand", 112.0)


@pytest.mark.parametrize("rival", ["drops", "signs"])
def test_who_was_free_is_read_from_the_week_listed_where_the_next_week_s_matchups_are_missing(
    sleeper: FakeSleeper, rival: str
) -> None:
    """The owner picks up Spare Back on the Tuesday after week 6's games, and Sleeper's answer
    for week 7's matchups is empty. Who was free is read from week 6's, with the moves made
    since its games: the rival drops Hot Hand, whom it had through week 6, or signs him, on
    the Monday."""
    pick_up_after_week_6(sleeper)
    sleeper.routes[f"/league/{LEAGUE_ID}/matchups/7"] = []
    if rival == "drops":
        list_hot_hand(sleeper, range(1, 7))
        rival_move(sleeper, "610000000000000008", 6, MONDAY_AFTER_WEEK_6, drops={"207": 2})
    else:
        rival_move(sleeper, "610000000000000008", 6, MONDAY_AFTER_WEEK_6, adds={"207": 2})
        list_hot_hand(sleeper, range(8, 15))

    found = against(sleeper)

    assert found == ((1, "Hot Hand", 112.0) if rival == "drops" else (0, None, None))


@pytest.mark.parametrize(
    ("week", "moment", "monday_game"),
    [
        pytest.param(7, MONDAY_AFTER_WEEK_6, False, id="listed under week 7"),
        # Week 6's last game is on Monday night.
        pytest.param(6, kickoff(6) + timedelta(hours=4), True, id="during the games"),
    ],
)
def test_a_player_dropped_before_a_pickup_was_free_where_the_next_week_s_matchups_are_missing(
    sleeper: FakeSleeper, week: int, moment: datetime, monday_game: bool
) -> None:
    """Sleeper's answer for week 7's matchups is empty, so who was free for the owner's pickup
    on the Tuesday after week 6's games is read from week 6's, which list Hot Hand on the
    rival's roster. The rival dropped him before the pickup: on the Monday, in a move Sleeper
    lists under week 7, or on the Sunday evening, during week 6's games, which end on Monday
    night. He was free."""
    pick_up_after_week_6(sleeper)
    list_hot_hand(sleeper, range(1, 7))
    rival_move(sleeper, "610000000000000008", week, moment, drops={"207": 2})
    sleeper.routes[f"/league/{LEAGUE_ID}/matchups/7"] = []
    dataset = waiver_moves_dataset()

    found = against(sleeper, with_monday_game(dataset, 6) if monday_game else dataset)

    assert found == (1, "Hot Hand", 112.0)


# Four hours after week 6's last game kicked off, when the league cuts the rival.
CUT_AFTER_WEEK_6 = kickoff(6) + timedelta(hours=4)


def cut_rival(sleeper: FakeSleeper) -> None:
    """The league cuts a team each week, and cuts the rival, which had Hot Hand through week 6,
    four hours after week 6's last game kicked off. Sleeper drops the rival's whole roster in a
    transaction of type "chopped" listed under week 6, and lists no players on its side from
    week 7."""
    list_hot_hand(sleeper, range(1, 7))
    sleeper.routes[transactions_path(6)].append(
        transaction_json(
            "610000000000000060",
            6,
            type="chopped",
            status_updated=millis(CUT_AFTER_WEEK_6),
            roster_ids=[2],
            consenter_ids=[2],
            drops={"109": 2, "201": 2, "207": 2},
        )
    )
    for week in range(7, 15):
        sleeper.routes[f"/league/{LEAGUE_ID}/matchups/{week}"][1] = side_json(2, [], [])


def third_team_claims_hot_hand(sleeper: FakeSleeper, week: int, moment: datetime) -> None:
    """A third team's claim for Hot Hand, with no bid, made at `moment` and listed under
    `week`. Sleeper's matchups list no side of the third team's."""
    sleeper.routes[transactions_path(week)].append(
        claim_json(
            transaction_id="610000000000000061",
            leg=week,
            status_updated=millis(moment),
            roster_ids=[3],
            consenter_ids=[3],
            settings=None,
            adds={"207": 3},
            drops=None,
        )
    )


@pytest.mark.parametrize("claimed", [False, True], ids=["unclaimed", "claimed later"])
@pytest.mark.parametrize(
    ("picked_up", "free"),
    [
        # Week 6's games begin with Thursday night's.
        pytest.param(kickoff(6) - timedelta(days=1), False, id="on the Saturday of the games"),
        pytest.param(kickoff(6) + timedelta(hours=2), False, id="before the cut"),
        pytest.param(AFTER_WEEK_6, True, id="after the cut"),
    ],
)
def test_a_team_s_players_were_on_its_roster_until_the_league_cut_it(
    sleeper: FakeSleeper, picked_up: datetime, free: bool, claimed: bool
) -> None:
    """The owner picks up Spare Back on the Saturday of week 6's games, which began on the
    Thursday night, or between the last kickoff and the cut of the rival, or on the Tuesday
    after the cut. Hot Hand was on the rival's roster until the cut, whether or not a third
    team claims him on the Wednesday after it, in a claim listed under week 7."""
    sleeper.routes[transactions_path(6)][0] = move_json(status_updated=millis(picked_up))
    cut_rival(sleeper)
    if claimed:
        third_team_claims_hot_hand(sleeper, 7, kickoff(6) + timedelta(days=3))

    found = against(sleeper, with_thursday_game(waiver_moves_dataset(), 6))

    assert found == ((1, "Hot Hand", 112.0) if free else (0, None, None))


def test_a_team_s_players_were_free_once_it_was_cut_where_the_next_week_s_matchups_are_missing(
    sleeper: FakeSleeper,
) -> None:
    """Sleeper's answer for week 7's matchups is empty, so who was free for the owner's pickup
    on the Tuesday after the cut is read from week 6's, which list Hot Hand on the rival's
    roster, with the cut made before the pickup."""
    pick_up_after_week_6(sleeper)
    cut_rival(sleeper)
    sleeper.routes[f"/league/{LEAGUE_ID}/matchups/7"] = []

    found = against(sleeper)

    assert found == (1, "Hot Hand", 112.0)


def trade_with_a_third_team(
    sleeper: FakeSleeper, week: int, moment: datetime, **fields: Any
) -> None:
    """A trade between the rival and a third team, made at `moment` and listed under `week`.
    Sleeper's matchups list no side of the third team's."""
    trade = transaction_json(
        "610000000000000070",
        week,
        status_updated=millis(moment),
        roster_ids=[2, 3],
        consenter_ids=[2, 3],
    )
    sleeper.routes[transactions_path(week)].append(trade | fields)


@pytest.mark.parametrize("week", [6, 7])
@pytest.mark.parametrize(
    ("adds", "drops"),
    [
        # The rival gets player 301 and releases Hot Hand to make room.
        pytest.param({"301": 2}, {"301": 3, "207": 2}, id="released"),
        pytest.param({"207": 3}, {"207": 2}, id="traded away"),
        pytest.param({"207": 3}, None, id="listed only among the adds"),
    ],
)
def test_a_player_a_rival_let_go_in_a_trade_after_a_pickup_was_not_free(
    sleeper: FakeSleeper, adds: dict[str, int], drops: dict[str, int] | None, week: int
) -> None:
    """The owner picks up Spare Back on the Tuesday after week 6's games. On the Thursday
    before week 7's games the rival, which had Hot Hand through week 6, trades with a third
    team, in a trade Sleeper lists under week 6 or week 7. It releases Hot Hand to make room,
    or trades him away, so no week's matchups list him after week 6. He was on a roster when
    the pickup was made."""
    pick_up_after_week_6(sleeper)
    list_hot_hand(sleeper, range(1, 7))
    thursday = kickoff(7) - timedelta(days=3)
    trade_with_a_third_team(sleeper, week, thursday, adds=adds, drops=drops)

    found = against(sleeper)

    assert found == (0, None, None)


def test_a_player_released_in_a_trade_before_a_pickup_was_free(sleeper: FakeSleeper) -> None:
    """On the Monday after week 6's games the rival releases Hot Hand in a trade with a third
    team, and Sleeper's answer for week 7's matchups is empty. Who was free for the owner's
    pickup on the Tuesday is read from week 6's, which list Hot Hand on the rival's roster,
    with the trade made before the pickup."""
    pick_up_after_week_6(sleeper)
    list_hot_hand(sleeper, range(1, 7))
    trade_with_a_third_team(
        sleeper, 6, MONDAY_AFTER_WEEK_6, adds={"301": 2}, drops={"301": 3, "207": 2}
    )
    sleeper.routes[f"/league/{LEAGUE_ID}/matchups/7"] = []

    found = against(sleeper)

    assert found == (1, "Hot Hand", 112.0)


@pytest.mark.parametrize(
    "drops", [{"207": 2}, None], ids=["traded away", "listed only among the adds"]
)
def test_a_player_traded_before_a_pickup_was_on_a_roster(
    sleeper: FakeSleeper, drops: dict[str, int] | None
) -> None:
    """On the Monday after week 6's games the rival trades Hot Hand, whom it had through week
    6, to a third team, whose side Sleeper's matchups do not list. He was on the third team's
    roster when the owner picked up Spare Back on the Tuesday."""
    pick_up_after_week_6(sleeper)
    list_hot_hand(sleeper, range(1, 7))
    trade_with_a_third_team(sleeper, 6, MONDAY_AFTER_WEEK_6, adds={"207": 3}, drops=drops)

    found = against(sleeper)

    assert found == (0, None, None)


# The Wednesday after week 6's games, when a run of claims is settled.
RUN_AFTER_WEEK_6 = kickoff(6) + timedelta(days=3)


def claim_in_the_run(sleeper: FakeSleeper) -> None:
    """The owner's claim for Spare Back is settled in the run on the Wednesday after week 6's
    games, and Sleeper lists it under week 6."""
    sleeper.routes[transactions_path(6)][0] = move_json(
        type="waiver", status_updated=millis(RUN_AFTER_WEEK_6)
    )


@pytest.mark.parametrize("week", [6, 7])
@pytest.mark.parametrize(
    "apart",
    [timedelta(seconds=-1), timedelta(0), timedelta(seconds=1)],
    ids=["a second before", "at the same time", "a second after"],
)
@pytest.mark.parametrize("rival", ["drops", "wins"])
def test_a_claim_is_set_against_the_players_free_going_into_its_run(
    sleeper: FakeSleeper, rival: str, apart: timedelta, week: int
) -> None:
    """In the run that settles the owner's claim, the rival's claim drops Hot Hand, whom it had
    through week 6, or wins him. Sleeper lists it under week 6 or week 7, with the same time
    as the owner's or a second either side. A player dropped in the run went on waivers only
    once it was over, so Hot Hand was not free for the owner's claim. One another team won in
    it was on waivers going into it, and the owner could have bid for him."""
    claim_in_the_run(sleeper)
    if rival == "drops":
        list_hot_hand(sleeper, range(1, 7))
        players: dict[str, Any] = {"adds": {"206": 2}, "drops": {"207": 2}}
    else:
        list_hot_hand(sleeper, range(7, 15))
        players = {"adds": {"207": 2}}
    claim = rival_claim_json(
        transaction_id="610000000000000080",
        leg=week,
        status_updated=millis(RUN_AFTER_WEEK_6 + apart),
    )
    sleeper.routes[transactions_path(week)].append(claim | players)

    found = against(sleeper)

    assert found == ((0, None, None) if rival == "drops" else (1, "Hot Hand", 112.0))


@pytest.mark.parametrize("week", [6, 7])
@pytest.mark.parametrize("hot_hand", ["added", "dropped"])
def test_the_owner_s_other_claims_in_the_run_are_not_set_against_his_claim(
    sleeper: FakeSleeper, hot_hand: str, week: int
) -> None:
    """In the run that settles the owner's claim for Spare Back, another claim of his, listed
    under week 6 or week 7, adds Hot Hand, or drops him after the owner had him through week
    6. Hot Hand is not set against Spare Back: a player the owner claimed in the run is not a
    free agent he passed over, and one he dropped in it was on his roster going into it."""
    claim_in_the_run(sleeper)
    if hot_hand == "added":
        list_hot_hand(sleeper, range(7, 15), roster=1)
        players: dict[str, Any] = {"adds": {"207": 1}, "drops": None}
    else:
        list_hot_hand(sleeper, range(1, 7), roster=1)
        players = {"adds": {"206": 1}, "drops": {"207": 1}}
    claim = claim_json(
        transaction_id="610000000000000081",
        leg=week,
        status_updated=millis(RUN_AFTER_WEEK_6),
        settings=None,
    )
    sleeper.routes[transactions_path(week)].append(claim | players)

    found = against(sleeper)

    assert found == (0, None, None)


@pytest.mark.parametrize("untimed", ["the rival's", "the owner's"])
def test_a_claim_with_no_time_is_not_read_with_a_run(sleeper: FakeSleeper, untimed: str) -> None:
    """Sleeper lists the owner's claim for Spare Back and the rival's for Hot Hand under week 6.
    The rival's has no time, so it is placed just before week 6's games, before the run after
    them that settles the owner's. Or the owner's has none, and the rival's was settled in the
    run on the Wednesday before the games. Either way the rival had Hot Hand by the time of the
    owner's claim."""
    if untimed == "the rival's":
        claim_in_the_run(sleeper)
        list_hot_hand(sleeper, range(7, 15))
        rival_made = None
    else:
        sleeper.routes[transactions_path(6)][0] = move_json(type="waiver", status_updated=None)
        list_hot_hand(sleeper, range(6, 15))
        rival_made = millis(MOVE_MADE)
    claim = rival_claim_json(transaction_id="610000000000000082", leg=6, status_updated=rival_made)
    sleeper.routes[transactions_path(6)].append(claim | {"adds": {"207": 2}})

    found = against(sleeper)

    assert found == (0, None, None)


@pytest.mark.parametrize(
    ("owner_made", "rival", "free"),
    [
        # The rival signs Hot Hand a minute before the run that settles the owner's claim.
        pytest.param(None, "signs", False, id="a signing before the run"),
        # The owner's pickup comes a minute after the run in which the rival drops Hot Hand.
        pytest.param(RUN_AFTER_WEEK_6 + timedelta(minutes=1), "drops", True, id="after the run"),
    ],
)
def test_a_free_agent_move_is_not_read_with_a_run(
    sleeper: FakeSleeper, owner_made: datetime | None, rival: str, free: bool
) -> None:
    """A free-agent move made a minute from a run of claims went through before it or after it,
    not with it."""
    if owner_made is None:
        claim_in_the_run(sleeper)
        list_hot_hand(sleeper, range(7, 15))
        rival_move(
            sleeper,
            "610000000000000083",
            6,
            RUN_AFTER_WEEK_6 - timedelta(minutes=1),
            adds={"207": 2},
        )
    else:
        sleeper.routes[transactions_path(6)][0] = move_json(status_updated=millis(owner_made))
        list_hot_hand(sleeper, range(1, 7))
        claim = rival_claim_json(
            transaction_id="610000000000000083", leg=6, status_updated=millis(RUN_AFTER_WEEK_6)
        )
        sleeper.routes[transactions_path(6)].append(
            claim | {"adds": {"206": 2}, "drops": {"207": 2}}
        )

    found = against(sleeper)

    assert found == ((1, "Hot Hand", 112.0) if free else (0, None, None))


def test_a_claim_that_failed_says_nothing_of_who_was_free(sleeper: FakeSleeper) -> None:
    """The rival's claim for Hot Hand, whom nobody has, fails on the Monday after week 6's
    games. He was still free for the owner's pickup of Spare Back on the Tuesday."""
    pick_up_after_week_6(sleeper)
    claim = rival_claim_json(
        transaction_id="610000000000000084",
        leg=6,
        status="failed",
        status_updated=millis(MONDAY_AFTER_WEEK_6),
    )
    sleeper.routes[transactions_path(6)].append(claim | {"adds": {"207": 2}})

    found = against(sleeper)

    assert found == (1, "Hot Hand", 112.0)


def league_context(sleeper: FakeSleeper) -> LeagueContext:
    """What the review grades the test manager's moves with, read as `review_team` reads it."""
    client = sleeper.client()
    league = League.model_validate(sleeper.routes[f"/league/{LEAGUE_ID}"])
    dataset = waiver_moves_dataset()
    results = Results(dataset, 2026, finished_weeks(dataset.schedule, 2026))
    shown = league_transactions(client, league, results.weeks)
    lineups = LeagueWeeks(
        league, {week: client.matchups(LEAGUE_ID, week) for week in results.weeks}
    )
    return LeagueContext(league, 1, client.players(), results, lineups, shown, {}, shown)


def test_who_was_free_after_the_last_week_read_is_read_with_the_moves_since_its_games(
    sleeper: FakeSleeper,
) -> None:
    """The owner signs a free agent for Flex Option on the Tuesday after week 14's games, the
    last week read, in a move listed under week 14. On the Monday the rival signed Hot Hand and
    dropped Wire Wonder, whom week 14's matchups list on its roster. No week's matchups were
    read after the move, so who was free is read from week 14's, with the moves made since its
    games."""
    move = move_json(
        transaction_id="610000000000000050",
        leg=14,
        status_updated=millis(kickoff(14) + timedelta(days=2)),
        adds={"110": 1},
        drops={"108": 1},
    )
    sleeper.routes[transactions_path(14)].append(move)
    rival_move(
        sleeper,
        "610000000000000051",
        14,
        kickoff(14) + timedelta(days=1),
        adds={"207": 2},
        drops={"201": 2},
    )
    context = league_context(sleeper)
    outcomes = season_outcomes(context.results, context.league.scoring, context.players)
    # Nothing else names the player signed, whom no week lists.
    outcomes["110"] = Outcome("110", "Free Agent", "WR", 0.0, 0)

    free = free_agents_when(Transaction.model_validate(move), outcomes, context)

    assert free is not None
    assert "201" in free
    assert "207" not in free
    # The move's own drop is free, and its own pickup is not.
    assert "108" in free
    assert "110" not in free
    assert not free & {"101", "202", "109"}


def test_a_dropped_player_is_listed_with_what_he_scored(sleeper: FakeSleeper) -> None:
    claim, move, _ = my_team(sleeper).moves

    (runner,) = claim.drops
    assert (runner.name, runner.position) == ("Hurt Runner", "RB")
    assert runner.since is not None
    # Rushing is not scored in the synthetic league.
    assert (runner.since.points, runner.since.games) == (0.0, 12)
    assert move.drops == ()


def test_a_failed_claim_names_the_bid_that_won_and_what_was_missed(sleeper: FakeSleeper) -> None:
    _, _, failed = my_team(sleeper).moves

    assert failed.failed
    assert (failed.bid, failed.winning_bid, failed.winner) == (30, 35, 2)
    assert failed.notes == "Another team bid more."
    (catcher,) = failed.adds
    assert catcher.since is not None
    assert (catcher.name, catcher.since.points, catcher.since.games) == ("Sore Catcher", 144.0, 6)
    # He never joined the team, and is not set against the free agents.
    assert (catcher.started, catcher.weeks_rostered, catcher.outscored_by) == (0.0, 0, None)
    (flex,) = failed.drops
    assert flex.since is not None
    assert (flex.name, flex.since.points) == ("Flex Option", 63.0)


def test_a_claim_that_went_through_comes_with_the_next_bid(sleeper: FakeSleeper) -> None:
    sleeper.routes[transactions_path(3)].append(
        claim_json(
            transaction_id="610000000000000011",
            status="failed",
            roster_ids=[2],
            settings={"waiver_bid": 11},
            adds={"203": 2},
            drops=None,
        )
    )

    team = my_team(sleeper)

    claim, move, failed = team.moves
    assert claim.claim is not None
    assert claim.claim.next_bid == Bid(11, 2)
    # A free-agent move has no bid, and a claim that failed did not win at one.
    assert (move.claim, failed.claim) == (None, None)
    # The league's claims hold the rival's too, the dearest first.
    assert [(won.name, won.winner, won.bid) for won in team.claims] == [
        ("Sore Catcher", 2, 35),
        ("Deep Reserve", 1, 15),
    ]


def test_a_claim_failed_against_the_run_it_was_in(sleeper: FakeSleeper) -> None:
    """The rival takes Sore Catcher and drops him the same day. He is claimed again the day
    after, by a third team, over the owner's bid: that claim took him, not the first."""
    next_day = millis(FAILED_MADE + timedelta(days=1))
    third = rival_claim_json(
        transaction_id="610000000000000012",
        status_updated=next_day,
        roster_ids=[3],
        settings={"waiver_bid": 31},
        adds={"204": 3},
    )
    sleeper.routes[transactions_path(9)] = [
        rival_claim_json(),
        third,
        failed_json(status_updated=next_day + 2000),
    ]

    team = my_team(sleeper)

    failed = team.moves[-1]
    assert (failed.winning_bid, failed.winner) == (31, 3)
    assert [(won.bid, won.next_bid) for won in team.claims] == [
        (35, None),
        (31, Bid(30, 1, "Another team bid more.")),
        (15, None),
    ]


def test_a_failed_claim_nobody_else_won(sleeper: FakeSleeper) -> None:
    sleeper.routes[transactions_path(9)] = [failed_json()]

    _, _, failed = my_team(sleeper).moves

    assert (failed.winning_bid, failed.winner) == (None, None)


def test_a_failed_claim_listed_under_the_week_after_the_one_it_lost_to(
    sleeper: FakeSleeper,
) -> None:
    sleeper.routes[transactions_path(9)] = [rival_claim_json()]
    sleeper.routes[transactions_path(10)] = [failed_json(leg=10)]

    team = my_team(sleeper)

    failed = team.moves[-1]
    assert (failed.week, failed.winning_bid, failed.winner) == (10, 35, 2)
    assert team.claims[0].next_bid == Bid(30, 1, "Another team bid more.")


def test_a_failed_claim_goes_by_its_time_without_a_week(sleeper: FakeSleeper) -> None:
    sleeper.routes[transactions_path(9)] = [rival_claim_json(), failed_json(leg=None)]

    _, _, failed = my_team(sleeper).moves

    assert failed.week is None
    assert (failed.winning_bid, failed.winner) == (35, 2)


def test_the_free_agents_are_not_known_without_the_weeks_matchups(sleeper: FakeSleeper) -> None:
    sleeper.routes[f"/league/{LEAGUE_ID}/matchups/6"] = []

    _, move, _ = my_team(sleeper).moves

    (back,) = move.adds
    assert (back.outscored_by, back.best_available) == (None, None)
    # Week 6 no longer counts in the lineup either.
    assert (back.started, back.weeks_rostered) == (72.0, 8)


def test_a_pickup_the_statistics_do_not_follow(sleeper: FakeSleeper) -> None:
    sleeper.routes[transactions_path(6)] = [move_json(adds={"DET": 1})]

    # The dataset has no team defences, as when nflverse's team statistics could not be read,
    # so a defence is not taken to have scored nothing.
    _, move, _ = my_team(sleeper).moves

    (defence,) = move.adds
    assert (defence.name, defence.position, defence.since) == ("Detroit Lions", "DEF", None)
    assert (defence.outscored_by, defence.started) == (None, 0.0)


def test_a_team_defence_picked_up_is_graded_on_its_team_s_games(sleeper: FakeSleeper) -> None:
    sleeper.routes[transactions_path(6)] = [move_json(adds={"DET": 1})]
    base = waiver_moves_dataset()
    games = [log(week, "DET", "GB", rec=1.0) for week in range(1, 15)]
    dataset = Dataset({**base.logs, "DET": games}, {**base.positions, "DET": "DEF"}, base.schedule)

    _, move, _ = my_team(sleeper, dataset).moves

    (defence,) = move.adds
    assert defence.since == Outcome(
        "DET", "Detroit Lions", "DEF", float(len(move.weeks)), len(move.weeks)
    )


def test_a_player_not_in_the_player_list(sleeper: FakeSleeper) -> None:
    sleeper.routes[transactions_path(6)] = [move_json(adds={"777": 1}, drops={"888": 1})]

    _, move, _ = my_team(sleeper).moves

    (unknown,) = move.adds
    assert (unknown.name, unknown.position, unknown.since) == ("Unknown player 777", None, None)
    (gone,) = move.drops
    assert (gone.name, gone.since) == ("Unknown player 888", None)


def test_a_move_without_a_time_is_placed_just_before_its_week_s_games(
    sleeper: FakeSleeper,
) -> None:
    sleeper.routes[transactions_path(6)] = [move_json(status_updated=None, created=None)]

    claim, move, failed = my_team(sleeper).moves

    assert (claim.transaction_id, move.transaction_id, failed.transaction_id) == (
        CLAIM_ID,
        MOVE_ID,
        FAILED_ID,
    )
    assert move.made is None
    assert move.weeks == tuple(range(6, 15))
    (back,) = move.adds
    assert (back.started, back.rostered, back.weeks_rostered) == (72.0, 81.0, 9)


def rival_drops_hot_hand(sleeper: FakeSleeper, moment: datetime | None) -> None:
    """Hot Hand is on the rival's roster until the rival drops him in a move listed under week
    6. The matchups list him through week 5, or through week 6 where the drop came after its
    games, since they show the rosters a week was played with."""
    list_hot_hand(sleeper, range(1, 7 if moment is not None and moment > kickoff(6) else 6))
    sleeper.routes[transactions_path(6)].append(
        move_json(
            transaction_id="610000000000000008",
            status_updated=millis(moment) if moment else None,
            roster_ids=[2],
            adds=None,
            drops={"207": 2},
        )
    )


@pytest.mark.parametrize(
    ("picked_up", "dropped", "free"),
    [
        # The drop without a time sits just before week 6's games, after the Wednesday pickup.
        pytest.param(MOVE_MADE, None, False, id="the drop without a time"),
        # The pickup without a time sits after the drop on the Thursday before the games, and
        # before one on the Tuesday after them.
        pytest.param(None, MOVE_MADE + timedelta(days=1), True, id="the pickup without a time"),
        pytest.param(None, AFTER_WEEK_6, False, id="the pickup before a later drop"),
        pytest.param(None, None, True, id="neither with a time"),
    ],
)
def test_who_was_free_places_a_move_without_a_time_just_before_its_week_s_games(
    sleeper: FakeSleeper, picked_up: datetime | None, dropped: datetime | None, free: bool
) -> None:
    sleeper.routes[transactions_path(6)][0] = move_json(
        status_updated=millis(picked_up) if picked_up else None
    )
    rival_drops_hot_hand(sleeper, dropped)

    found = against(sleeper)

    assert found == ((1, "Hot Hand", 126.0) if free else (0, None, None))


def test_a_move_with_no_week_since_is_listed_ungraded(sleeper: FakeSleeper) -> None:
    late = move_json(transaction_id="610000000000000009", leg=14, status_updated=None)
    # Fifty days after the failed claim: past the last finished week's games.
    late["created"] = failed_json()["status_updated"] + 50 * 24 * 3600 * 1000
    sleeper.routes[transactions_path(14)] = [late]

    team = my_team(sleeper)

    assert team.summary is not None
    assert (team.summary.moves, team.summary.graded) == (3, 2)
    last = team.moves[-1]
    assert last.weeks == ()
    (back,) = last.adds
    assert back.since is not None
    assert (back.since.points, back.outscored_by) == (0.0, 0)
    # The league's last week, week 17, is still to come.
    assert (team.season_over, last.season_over) == (False, False)
    assert heading(last, 1, team.names) == (
        "Week 14 free-agent move. No week has finished since, so there is nothing to grade."
    )


# Week 13's games kick off on Sunday 2026-12-06 at 18:00 UTC in the standard dataset. The run
# of claims after them is settled on the Wednesday.
SUNDAY_EVENING = datetime(2026, 12, 6, 22, tzinfo=UTC)
MONDAY_NIGHT = datetime(2026, 12, 8, 1, 15, tzinfo=UTC)
AFTER_THE_FINAL = datetime(2026, 12, 9, 12, tzinfo=UTC)


def end_in_week_13(sleeper: FakeSleeper) -> None:
    """Four teams play the test manager's league's playoffs, of weeks 12 and 13, so its last
    week is week 13. The other league counts every finished week."""
    ends = {"playoff_week_start": 12, "playoff_teams": 4}
    league = league_json(settings=league_json()["settings"] | ends)
    sleeper.routes[f"/user/{USER_ID}/leagues/nfl/2026"][0] = league
    sleeper.routes[f"/league/{LEAGUE_ID}"] = league


def week_13_claim(transaction_id: str, bid: int, **fields: Any) -> dict[str, Any]:
    """A claim of the owner's for Hot Hand (207), listed under week 13, dropping nobody."""
    values: dict[str, Any] = {
        "transaction_id": transaction_id,
        "leg": 13,
        "settings": {"waiver_bid": bid},
        "adds": {"207": 1},
        "drops": None,
    }
    return claim_json(**(values | fields))


def with_monday_final(dataset: Dataset) -> Dataset:
    """The dataset with SEA and NYJ's game of week 13 moved to the Monday night after the
    week's other games."""
    return with_monday_game(dataset, 13)


def test_no_week_after_the_league_s_last_is_graded(sleeper: FakeSleeper) -> None:
    end_in_week_13(sleeper)
    # A move of the owner's and a rival's claim, listed under week 14, after the last week.
    late = move_json(transaction_id="610000000000000009", leg=14)
    rival = rival_claim_json(transaction_id="610000000000000019", leg=14, adds={"201": 2})
    sleeper.routes[transactions_path(14)] = [late, rival]

    report = review(sleeper)

    # The other league counts every finished week, so the review is headed with them all.
    assert list(report.weeks) == list(range(1, 15))
    team = report.teams[0]
    assert team.last_week == 13
    claim, move, failed = team.moves
    assert claim.weeks == tuple(range(3, 14))
    assert move.weeks == tuple(range(6, 14))
    assert failed.weeks == tuple(range(9, 14))
    (reserve,) = claim.adds
    assert reserve.since is not None
    assert reserve.since.games == 11
    # The claims listed after the last week are not among the league's.
    assert [(won.name, won.bid) for won in team.claims] == [
        ("Sore Catcher", 35),
        ("Deep Reserve", 15),
    ]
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
    late = move_json(transaction_id="610000000000000009", leg=14)
    sleeper.routes[transactions_path(14)] = [late]

    report = review(sleeper)

    assert list(report.weeks) == list(range(1, 15))
    team = report.teams[0]
    assert team.last_week == CUT_END
    claim, move, failed = team.moves
    assert claim.weeks == tuple(range(3, 14))
    assert move.weeks == tuple(range(6, 14))
    assert failed.weeks == tuple(range(9, 14))
    assert transactions_path(14) not in sleeper.requests


def test_a_run_settled_after_the_last_game_of_a_league_that_ended_early_is_left_out(
    sleeper: FakeSleeper,
) -> None:
    """The league that cut a team each week was over after week 13, though its settings give
    week 17 as its last, so the claims settled after week 13's games are cut there."""
    cut_each_week(sleeper, range(1, 15), keep=(1, 2), back=True)
    settled = millis(AFTER_THE_FINAL)
    sleeper.routes[transactions_path(13)] = [
        week_13_claim("610000000000000031", 60, status_updated=settled)
    ]

    team = review(sleeper).teams[0]

    assert (team.last_week, team.season_over) == (CUT_END, True)
    assert [move.transaction_id for move in team.moves] == [CLAIM_ID, MOVE_ID, FAILED_ID]
    assert [won.name for won in team.claims] == ["Sore Catcher", "Deep Reserve"]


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
    claim, move, failed = team.moves
    assert (claim.weeks, move.weeks, failed.weeks) == (
        tuple(range(3, 14)),
        tuple(range(6, 14)),
        tuple(range(9, 14)),
    )


def test_a_run_settled_after_the_league_s_last_game_is_not_among_the_claims_or_the_moves(
    sleeper: FakeSleeper,
) -> None:
    """On the Wednesday after week 13's games one run settles, and Sleeper lists it under week
    13: the owner's $60 claim beats the rival's $55 bid, the rival spends $65 on a kicker, and
    the owner's $20 claim for another player fails. The same day the owner drops Deep Reserve,
    claimed in week 3, in a free-agent move."""
    end_in_week_13(sleeper)
    settled = millis(AFTER_THE_FINAL)
    sleeper.routes[transactions_path(13)] = [
        week_13_claim("610000000000000021", 60, status_updated=settled),
        week_13_claim(
            "610000000000000022",
            55,
            status="failed",
            status_updated=settled,
            roster_ids=[2],
            adds={"207": 2},
        ),
        rival_claim_json(
            transaction_id="610000000000000023",
            leg=13,
            status_updated=settled,
            settings={"waiver_bid": 65},
            adds={"206": 2},
        ),
        failed_json(
            transaction_id="610000000000000024",
            leg=13,
            status_updated=settled,
            settings={"waiver_bid": 20},
            adds={"205": 1},
        ),
        move_json(
            transaction_id="610000000000000025",
            leg=13,
            status_updated=settled + 60_000,
            adds=None,
            drops={"203": 1},
        ),
    ]

    report = review(sleeper)

    team = report.teams[0]
    assert team.last_week == 13
    assert [(won.name, won.bid) for won in team.claims] == [
        ("Sore Catcher", 35),
        ("Deep Reserve", 15),
    ]
    assert [move.transaction_id for move in team.moves] == [CLAIM_ID, MOVE_ID, FAILED_ID]
    assert team.summary is not None
    assert (team.summary.moves, team.summary.failed, team.summary.spent) == (2, 1, 15)
    # Deep Reserve was on the roster through week 13: the drop after it ends nothing.
    (reserve,) = team.moves[0].adds
    assert (reserve.weeks_started, reserve.weeks_rostered) == (4, 11)
    # No week after the league's last is read.
    assert transactions_path(14) not in sleeper.requests


def test_a_drop_settled_after_the_final_still_says_a_player_was_on_a_roster(
    sleeper: FakeSleeper,
) -> None:
    """Hot Hand is on the rival's taxi squad all season, which Sleeper's matchups leave out,
    and the rival drops him on the Wednesday after week 13's games, the league's last, in a
    move listed under week 13. The review counts no move settled then, but the drop still says
    Hot Hand was on a roster when the owner picked up Spare Back in week 6."""
    end_in_week_13(sleeper)
    rival_move(sleeper, "610000000000000032", 13, AFTER_THE_FINAL, drops={"207": 2})

    team = review(sleeper).teams[0]

    _, move, _ = team.moves
    (back,) = move.adds
    assert (back.outscored_by, back.best_available) == (0, None)


def test_a_claim_settled_after_the_final_leaves_a_player_free_before_it(
    sleeper: FakeSleeper,
) -> None:
    """On the Wednesday before week 13's games the owner picks up Slow Back, a running back
    nobody had. A week later, after the league's last game, the rival claims Hot Hand, and
    Sleeper lists the claim under week 13. Week 13's matchups do not list Hot Hand, since they
    leave out the moves made after the week's games. He was free when Slow Back was picked
    up."""
    end_in_week_13(sleeper)
    sleeper.routes["/players/nfl"]["208"] = {
        "player_id": "208",
        "first_name": "Slow",
        "last_name": "Back",
        "full_name": "Slow Back",
        "position": "RB",
        "team": "KC",
    }
    sleeper.routes[transactions_path(13)] = [
        move_json(
            transaction_id="610000000000000033",
            leg=13,
            status_updated=millis(AFTER_THE_FINAL - timedelta(weeks=1)),
            adds={"208": 1},
        ),
        rival_claim_json(
            transaction_id="610000000000000034",
            leg=13,
            status_updated=millis(AFTER_THE_FINAL),
            settings={"waiver_bid": 65},
            adds={"207": 2},
        ),
    ]
    mine = sleeper.routes[f"/league/{LEAGUE_ID}/matchups/13"][0]
    mine["players"].append("208")
    mine["players_points"]["208"] = 1.0
    dataset = waiver_moves_dataset()
    logs = {**dataset.logs, "208": [log(13, "KC", "DAL", rush_yd=10.0)]}
    dataset = replace(dataset, logs=logs, positions={**dataset.positions, "208": "RB"})

    team = review(sleeper, dataset).teams[0]

    assert [won.name for won in team.claims] == ["Sore Catcher", "Deep Reserve"]
    *_, slow = team.moves
    assert (slow.transaction_id, slow.weeks) == ("610000000000000033", (13,))
    (pickup,) = slow.adds
    assert pickup.best_available is not None
    assert (pickup.outscored_by, pickup.best_available.name) == (1, "Hot Hand")


def test_a_pickup_before_the_last_game_of_the_league_s_last_week_still_counts(
    sleeper: FakeSleeper,
) -> None:
    """Week 13's last game is on Monday night. A free-agent pickup on the Sunday evening, once
    the day's games have kicked off, is one of the owner's moves, with no week left in the
    league to grade it on. A rival's claim settled once Monday's game had kicked off is not
    among the league's claims."""
    end_in_week_13(sleeper)
    sunday = move_json(
        transaction_id="610000000000000026",
        leg=13,
        status_updated=millis(SUNDAY_EVENING),
        adds={"207": 1},
    )
    late = rival_claim_json(
        transaction_id="610000000000000027",
        leg=13,
        status_updated=millis(MONDAY_NIGHT),
        settings={"waiver_bid": 65},
        adds={"206": 2},
    )
    sleeper.routes[transactions_path(13)] = [sunday, late]
    team = review(sleeper, with_monday_final(waiver_moves_dataset())).teams[0]

    assert team.season_over
    *_, pickup = team.moves
    assert pickup.transaction_id == "610000000000000026"
    assert (pickup.weeks, pickup.season_over) == ((), True)
    assert team.summary is not None
    assert (team.summary.moves, team.summary.graded) == (3, 2)
    assert [(won.name, won.bid) for won in team.claims] == [
        ("Sore Catcher", 35),
        ("Deep Reserve", 15),
    ]
    said = heading(pickup, 1, team.names)
    assert said == (
        "Week 13 free-agent move. This league had no week left after it, so there is nothing "
        "to grade."
    )


def test_a_pickup_dropped_during_the_league_s_last_week_keeps_it(sleeper: FakeSleeper) -> None:
    """Week 13's last game is on Monday night. Deep Reserve is dropped on the Sunday evening,
    once the day's games have kicked off, and week 13's matchups still show him."""
    end_in_week_13(sleeper)
    drop_deep_reserve(sleeper, 13, SUNDAY_EVENING)

    team = review(sleeper, with_monday_final(waiver_moves_dataset())).teams[0]

    claim, *_, dropped = team.moves
    # The drop came before the last game, so it is one of the owner's moves.
    assert dropped.transaction_id == "610000000000000040"
    (reserve,) = claim.adds
    assert (reserve.weeks_started, reserve.weeks_rostered) == (4, 11)


def test_a_claim_without_a_time_in_the_league_s_last_week_still_counts(
    sleeper: FakeSleeper,
) -> None:
    end_in_week_13(sleeper)
    sleeper.routes[transactions_path(13)] = [
        week_13_claim("610000000000000028", 60, status_updated=None),
        rival_claim_json(
            transaction_id="610000000000000029",
            leg=13,
            status_updated=None,
            settings={"waiver_bid": 65},
            adds={"206": 2},
        ),
    ]

    team = review(sleeper).teams[0]

    assert [(won.name, won.bid) for won in team.claims] == [
        ("Kick Booter", 65),
        ("Hot Hand", 60),
        ("Sore Catcher", 35),
        ("Deep Reserve", 15),
    ]
    # A move without a time is placed just before its week's games, and counts from that week.
    *_, last = team.moves
    assert (last.transaction_id, last.weeks) == ("610000000000000028", (13,))


def test_every_move_counts_where_the_schedule_gives_the_last_week_no_time(
    sleeper: FakeSleeper,
) -> None:
    end_in_week_13(sleeper)
    sleeper.routes[transactions_path(13)] = [
        week_13_claim("610000000000000030", 60, status_updated=millis(AFTER_THE_FINAL))
    ]
    dataset = waiver_moves_dataset()
    games = [
        replace(game, kickoff=None) if game.week == 13 else game for game in dataset.schedule.games
    ]

    team = review(sleeper, replace(dataset, schedule=Schedule(games))).teams[0]

    assert [(won.name, won.bid) for won in team.claims] == [
        ("Hot Hand", 60),
        ("Sore Catcher", 35),
        ("Deep Reserve", 15),
    ]
    *_, claim = team.moves
    # A week whose games the schedule gives no time counts.
    assert (claim.transaction_id, claim.weeks) == ("610000000000000030", (13,))


def test_the_summary_adds_the_leagues_moves_up(sleeper: FakeSleeper) -> None:
    team = my_team(sleeper)

    assert team.summary is not None
    assert (team.summary.moves, team.summary.adds, team.summary.drops) == (2, 2, 1)
    assert (team.summary.graded, team.summary.failed, team.summary.spent) == (2, 1, 15)
    assert team.summary.started == 86.0
    assert (team.summary.adds_since, team.summary.drops_since) == (123.0, 0.0)
    assert (team.summary.compared, team.summary.unbeaten) == (2, 1)


def test_nothing_after_the_owners_elimination_counts(sleeper: FakeSleeper) -> None:
    # The owner's roster is empty from week 8 on.
    for week in range(8, 15):
        sleeper.routes[f"/league/{LEAGUE_ID}/matchups/{week}"][0] |= {
            "players": None,
            "starters": None,
        }

    team = my_team(sleeper)

    assert team.out_after == 7
    claim, move, failed = team.moves
    assert claim.weeks == (3, 4, 5, 6, 7)
    (reserve,) = claim.adds
    assert (reserve.started, reserve.weeks_rostered) == (14.0, 5)
    assert reserve.since is not None
    assert reserve.since.games == 5
    (back,) = move.adds
    assert (back.started, back.weeks_started, back.weeks_rostered) == (9.0, 1, 2)
    # Hot Hand's two weeks, 28 points, still beat Spare Back's 18.
    assert back.best_available is not None
    assert back.best_available.points == 28.0
    # The failed week 9 claim came after the team was out.
    assert (failed.weeks, failed.out_after) == ((), 7)
    (catcher,) = failed.adds
    assert catcher.since is not None
    assert catcher.since.points == 0.0


def test_a_team_with_no_moves(sleeper: FakeSleeper) -> None:
    for week in range(1, 15):
        sleeper.routes[transactions_path(week)] = []
    sleeper.routes[transactions_path(3)] = [
        transaction_json("5", 3, adds={"109": 1, "106": 2}, drops={"109": 2, "106": 1})
    ]

    team = my_team(sleeper)

    assert (team.skipped, team.moves, team.summary) == (NO_MOVES, (), None)
    assert team.roster == 1
    assert not any("/matchups/" in request for request in sleeper.requests)


def test_a_league_whose_claims_are_all_other_teams(sleeper: FakeSleeper) -> None:
    for week in range(1, 15):
        sleeper.routes[transactions_path(week)] = []
    sleeper.routes[transactions_path(9)] = [rival_claim_json()]

    team = my_team(sleeper)

    assert (team.skipped, team.moves) == (None, ())
    assert team.summary is not None
    assert (team.summary.moves, team.summary.failed) == (0, 0)
    assert [won.name for won in team.claims] == ["Sore Catcher"]
    assert team.names == {1: "your team", 2: "Rival Manager"}
    # There is nothing to grade, so the matchups are not read.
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

    report = review_waivers(client, user, lineups, Results(waiver_moves_dataset(), 2026, []))

    assert report.teams == []
    assert len(sleeper.requests) == before


def test_rostered_in_reads_every_roster_of_the_week() -> None:
    league = League.model_validate(league_json())
    sides = [
        Matchup(roster_id=1, players=["101", "102"]),
        Matchup(roster_id=2, players=["103"]),
    ]
    lineups = LeagueWeeks(league, {5: sides, 6: [], 7: [Matchup(roster_id=1)]})

    assert rostered_in(lineups, 5) == frozenset({"101", "102", "103"})
    assert rostered_in(lineups, 6) is None
    assert rostered_in(lineups, 7) is None
    assert rostered_in(lineups, 8) is None


def test_seen_after_goes_by_the_first_thing_seen_of_each_player() -> None:
    league = League.model_validate(league_json())
    week = lambda *players: [Matchup(roster_id=2, players=list(players))]  # noqa: E731
    lineups = LeagueWeeks(
        league,
        {4: week("209"), 5: week("201", "202"), 6: [], 7: week("203", "204", "205")},
    )
    starts = {number: kickoff(number) for number in (4, 5, 6, 7)}
    # Week 5's last game is on Monday night, and the schedule gives week 7's games no time.
    ends = {4: kickoff(4), 5: kickoff(5) + timedelta(days=1, hours=7), 6: kickoff(6)}

    def move(transaction_id: str, moment: datetime, **fields: Any) -> Transaction:
        return Transaction.model_validate(
            transaction_json(
                transaction_id,
                5,
                type="free_agent",
                roster_ids=[2],
                status_updated=millis(moment),
                **fields,
            )
        )

    after = [
        # On the Sunday evening of week 5, before Monday night's game.
        move("1", kickoff(5) + timedelta(hours=4), adds={"202": 2}),
        # On the Tuesday after week 5's games.
        move("2", kickoff(5) + timedelta(days=2), adds={"201": 3}),
        move("3", kickoff(6) + timedelta(days=2), drops={"206": 2}),
        # On the Tuesday after week 7's games.
        move("4", kickoff(7) + timedelta(days=2), adds={"203": 2, "207": 2}),
    ]

    # 202 was signed before week 5's last game, so its list came after the move. 201 is on
    # week 5's list before the move after its games. 206 was dropped, so he was on a roster.
    # Week 7's games have no time, so every move comes before its list. 209 is listed only in
    # a week before the one read from, and 208 nowhere.
    seen = seen_after(lineups, after, 5, starts, ends)

    assert seen == {
        "202": True,
        "201": False,
        "206": False,
        "203": True,
        "207": True,
        "204": False,
        "205": False,
    }
    # With a time for week 7's games, its list comes before the move after them.
    timed = seen_after(lineups, after, 5, starts, {**ends, 7: kickoff(7)})
    assert (timed["203"], timed["207"]) == (False, True)
    listed = seen_after(lineups, [], 6, starts, ends)
    assert listed == {"203": False, "204": False, "205": False}


def test_a_rivals_player_on_ir_is_not_a_free_agent(sleeper: FakeSleeper) -> None:
    """Hot Hand is on the rival's roster in week 5, then on its IR until he is listed again
    in week 10. Sleeper's lists of weeks 6 to 9 leave him out, so the week 6 pickup would be
    set against him, but no move put him on the roster: he was never free."""
    for week in (5, *range(10, 15)):
        side = sleeper.routes[f"/league/{LEAGUE_ID}/matchups/{week}"][1]
        side["players"].append("207")
        side["players_points"]["207"] = 14.0

    _, move, _ = my_team(sleeper).moves

    (back,) = move.adds
    assert (back.outscored_by, back.best_available) == (0, None)
    assert back.unbeaten


def test_compare_to_free_agents_counts_the_same_position_only() -> None:
    mine = Outcome("1", "Mine", "RB", 10.0, 2)
    outcomes = {
        "1": mine,
        "2": Outcome("2", "Better Back", "RB", 12.0, 2),
        "3": Outcome("3", "Best Back", "RB", 15.0, 2),
        "4": Outcome("4", "Taken Back", "RB", 20.0, 2),
        "5": Outcome("5", "Star Receiver", "WR", 30.0, 2),
        "6": Outcome("6", "Worse Back", "RB", 9.0, 2),
    }
    pickup = Pickup("1", "Mine", "RB", mine)

    compared = compare_to_free_agents(pickup, frozenset({"1", "2", "3", "5", "6"}), outcomes)

    assert compared.outscored_by == 2
    assert compared.best_available == outcomes["3"]
    assert compare_to_free_agents(pickup, None, outcomes) == pickup
    unknown = Pickup("1", "Mine", "DEF", None)
    assert compare_to_free_agents(unknown, frozenset(), outcomes) == unknown
