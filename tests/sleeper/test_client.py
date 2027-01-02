import json
import logging
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Literal

import httpx
import pytest

from sportstools.sleeper.cache import FileCache, MemoryCache
from sportstools.sleeper.client import (
    HOUR,
    LIVE_DRAFT_MAX_AGE,
    MAX_RETRY_AFTER,
    NOTE_WAIT,
    PLAYERS_PLAN_KEY,
    Refreshed,
    SleeperClient,
    SleeperError,
    SleeperNotFoundError,
)
from sportstools.sleeper.models import RESEEDED
from tests.fakes import LEAGUE_ID, SEASON, USER_ID, FakeSleeper, players_json


def test_user(sleeper: FakeSleeper) -> None:
    user = sleeper.client().user("test_manager")

    assert user.user_id == USER_ID
    assert user.name == "Test Manager"


def test_an_unknown_user_is_not_found(sleeper: FakeSleeper) -> None:
    # Sleeper answers 200 with a null body for a username it does not know.
    sleeper.routes["/user/nobody"] = None

    with pytest.raises(SleeperNotFoundError, match="nobody"):
        sleeper.client().user("nobody")


def test_a_username_is_escaped_in_the_path(sleeper: FakeSleeper) -> None:
    with pytest.raises(SleeperNotFoundError):
        sleeper.client().user("odd/name?x")

    assert sleeper.requests == ["/user/odd%2Fname%3Fx"]


def test_leagues(sleeper: FakeSleeper) -> None:
    leagues = sleeper.client().leagues(USER_ID, SEASON)

    assert [league.name for league in leagues] == ["Synthetic League", "Commissioner Only"]
    assert leagues[0].roster_slots.starting == ("QB", "RB", "WR", "FLEX", "SUPER_FLEX")
    assert leagues[0].scoring.points_per_reception == 1


def test_a_user_with_no_leagues(sleeper: FakeSleeper) -> None:
    sleeper.routes[f"/user/{USER_ID}/leagues/nfl/2019"] = None

    assert sleeper.client().leagues(USER_ID, "2019") == []


def test_league(sleeper: FakeSleeper) -> None:
    assert sleeper.client().league(LEAGUE_ID).name == "Synthetic League"


def test_an_unknown_league_is_not_found(sleeper: FakeSleeper) -> None:
    sleeper.routes["/league/1"] = None

    with pytest.raises(SleeperNotFoundError, match="league"):
        sleeper.client().league("1")


def test_rosters(sleeper: FakeSleeper) -> None:
    mine, rival = sleeper.client().rosters(LEAGUE_ID)

    assert mine.is_managed_by(USER_ID)
    assert mine.bench == ["106", "108", "999"]
    assert mine.settings.waiver_budget_used == 37
    assert rival.players == []


def test_league_users(sleeper: FakeSleeper) -> None:
    mine, rival = sleeper.client().league_users(LEAGUE_ID)

    assert mine.team_name == "Synthetic Squad"
    assert rival.team_name is None


def test_matchups(sleeper: FakeSleeper) -> None:
    sleeper.routes[f"/league/{LEAGUE_ID}/matchups/15"][0] |= {
        "points": 101.5,
        "players_points": {"101": 65.5, "105": 36.0},
    }

    mine, rival = sleeper.client().matchups(LEAGUE_ID, 15)

    assert mine.points == 101.5
    assert mine.players_points["105"] == 36
    assert rival.points is None
    assert mine.matchup_id == rival.matchup_id


def test_winners_bracket(sleeper: FakeSleeper) -> None:
    # The shape of Sleeper's documented example: a bye for the top two seeds, and the games
    # for fifth and third place, whose teams come from losers.
    sleeper.routes[f"/league/{LEAGUE_ID}/winners_bracket"] = [
        {"r": 1, "m": 1, "t1": 3, "t2": 6, "w": None, "l": None, "t1_from": None},
        {"r": 2, "m": 3, "t1": 1, "t2": None, "t2_from": {"w": 1}},
        {"r": 2, "m": 5, "t1": None, "t2": None, "t1_from": {"l": 1}, "t2_from": {"l": 2}, "p": 5},
        {"r": 3, "m": 6, "t1": 1, "t2": 4, "w": 4, "l": 1, "p": 1},
    ]

    first, bye, fifth, final = sleeper.client().winners_bracket(LEAGUE_ID)

    assert (first.round_number, first.number, first.teams) == (1, 1, (3, 6))
    assert first.team1_from is None
    assert bye.team2_from is not None
    assert (bye.team2_from.winner, bye.team2_from.loser) == (1, None)
    assert fifth.team1_from is not None
    assert fifth.team1_from.loser == 1
    assert fifth.teams == ()
    assert (final.winner, final.loser) == (4, 1)


def test_a_league_without_playoffs_has_no_bracket(sleeper: FakeSleeper) -> None:
    # Sleeper answers null for a league without playoffs.
    sleeper.routes[f"/league/{LEAGUE_ID}/winners_bracket"] = None

    assert sleeper.client().winners_bracket(LEAGUE_ID) == []


def test_how_long_a_playoff_round_lasts_is_read(sleeper: FakeSleeper) -> None:
    sleeper.routes[f"/league/{LEAGUE_ID}"]["settings"]["playoff_round_type"] = 2

    assert sleeper.client().league(LEAGUE_ID).settings.playoff_round_type == 2


def test_whether_the_bracket_is_re_seeded_is_read(sleeper: FakeSleeper) -> None:
    sleeper.routes[f"/league/{LEAGUE_ID}"]["settings"]["playoff_seed_type"] = 1

    assert sleeper.client().league(LEAGUE_ID).settings.playoff_seed_type == RESEEDED


def test_transactions(sleeper: FakeSleeper) -> None:
    # The two examples of Sleeper's documentation, with made-up ids.
    sleeper.routes[f"/league/{LEAGUE_ID}/transactions/1"] = [
        {
            "type": "trade",
            "transaction_id": "600000000000000001",
            "status_updated": 1789000000000,
            "status": "complete",
            "settings": None,
            "roster_ids": [2, 1],
            "metadata": None,
            "leg": 1,
            "drops": None,
            "draft_picks": [
                {
                    "season": "2027",
                    "round": 5,
                    "roster_id": 1,
                    "previous_owner_id": 1,
                    "owner_id": 2,
                }
            ],
            "creator": USER_ID,
            "created": 1788999990000,
            "consenter_ids": [2, 1],
            "adds": None,
            "waiver_budget": [{"sender": 2, "receiver": 1, "amount": 55}],
        },
        {
            "type": "free_agent",
            "transaction_id": "600000000000000002",
            "status": "complete",
            "settings": {"waiver_bid": 44},
            "roster_ids": [1],
            "leg": 1,
            "drops": {"102": 1},
            "adds": {"110": 1},
            "draft_picks": [],
            "waiver_budget": [],
        },
    ]

    trade, move = sleeper.client().transactions(LEAGUE_ID, 1)

    assert trade.is_completed_trade
    assert (trade.adds, trade.drops, trade.roster_ids) == ({}, {}, [2, 1])
    (pick,) = trade.draft_picks
    assert (pick.season, pick.round, pick.roster_id, pick.previous_owner_id, pick.owner_id) == (
        "2027",
        5,
        1,
        1,
        2,
    )
    (budget,) = trade.waiver_budget
    assert (budget.sender, budget.receiver, budget.amount) == (2, 1, 55)
    assert trade.made is not None
    assert trade.made.timestamp() == 1789000000
    assert not move.is_completed_trade
    assert move.is_completed_move
    assert not move.is_failed_claim
    assert not move.is_completed_claim
    assert (move.adds, move.drops) == ({"110": 1}, {"102": 1})
    assert move.bid == 44
    assert move.notes is None
    assert move.made is None
    assert not trade.is_completed_move
    assert trade.bid is None


def test_a_failed_waiver_claim(sleeper: FakeSleeper) -> None:
    sleeper.routes[f"/league/{LEAGUE_ID}/transactions/4"] = [
        {
            "type": "waiver",
            "transaction_id": "1",
            "status": "failed",
            "settings": {"waiver_bid": True, "seq": 2},
            "metadata": {"notes": "Another team bid more."},
            "adds": {"110": 1},
        },
        {"type": "waiver", "transaction_id": "2", "status": "failed", "metadata": {"notes": ""}},
    ]

    claim, bare = sleeper.client().transactions(LEAGUE_ID, 4)

    assert claim.is_failed_claim
    assert not claim.is_completed_claim
    assert not claim.is_completed_move
    # A bid is a number, so a flag in its place is no bid.
    assert claim.bid is None
    assert claim.notes == "Another team bid more."
    assert bare.notes is None


def test_a_trade_is_dated_by_its_proposal_without_a_status_change(sleeper: FakeSleeper) -> None:
    sleeper.routes[f"/league/{LEAGUE_ID}/transactions/2"] = [
        {"type": "trade", "transaction_id": "1", "status": "failed", "created": 1789000000000}
    ]

    (trade,) = sleeper.client().transactions(LEAGUE_ID, 2)

    assert not trade.is_completed_trade
    assert trade.made is not None
    assert trade.made.timestamp() == 1789000000


def test_a_week_without_transactions(sleeper: FakeSleeper) -> None:
    sleeper.routes[f"/league/{LEAGUE_ID}/transactions/3"] = None

    assert sleeper.client().transactions(LEAGUE_ID, 3) == []


def test_drafts(sleeper: FakeSleeper) -> None:
    sleeper.routes[f"/league/{LEAGUE_ID}/drafts"] = [
        {
            "draft_id": "700000000000000002",
            "league_id": LEAGUE_ID,
            "season": SEASON,
            "type": "linear",
            "status": "pre_draft",
            "settings": {"rounds": 4, "teams": 2},
            "draft_order": None,
        },
        {"draft_id": "700000000000000001", "type": "snake", "status": "complete"},
    ]

    latest, first = sleeper.client().drafts(LEAGUE_ID)

    assert (latest.draft_id, latest.type, latest.season) == ("700000000000000002", "linear", SEASON)
    assert (latest.settings.rounds, latest.settings.teams) == (4, 2)
    assert not latest.is_complete
    assert first.is_complete
    assert not first.is_auction
    assert first.settings.rounds is None


def test_one_draft_says_which_roster_each_column_began_with(sleeper: FakeSleeper) -> None:
    sleeper.routes["/draft/700000000000000001"] = {
        "draft_id": "700000000000000001",
        "type": "snake",
        "status": "complete",
        "draft_order": {USER_ID: 1},
        "slot_to_roster_id": {"1": 1, "2": 2, "3": None},
    }

    draft = sleeper.client().draft("700000000000000001")

    assert draft.is_complete
    assert (draft.first_owner(1), draft.first_owner(2)) == (1, 2)
    # A column without a roster, one the board does not have, and a pick without a column.
    assert (draft.first_owner(3), draft.first_owner(9), draft.first_owner(None)) == (
        None,
        None,
        None,
    )


def test_an_unknown_draft_is_not_found(sleeper: FakeSleeper) -> None:
    sleeper.routes["/draft/1"] = None

    with pytest.raises(SleeperNotFoundError, match="draft"):
        sleeper.client().draft("1")


def test_a_league_without_drafts(sleeper: FakeSleeper) -> None:
    sleeper.routes[f"/league/{LEAGUE_ID}/drafts"] = None

    assert sleeper.client().drafts(LEAGUE_ID) == []


def test_the_picks_that_changed_hands(sleeper: FakeSleeper) -> None:
    sleeper.routes[f"/league/{LEAGUE_ID}/traded_picks"] = [
        # Traded twice: listed once, with the roster it began with and the one that has it.
        {"season": "2027", "round": 1, "roster_id": 2, "previous_owner_id": 3, "owner_id": 1},
        {"season": 2028, "round": 2, "roster_id": 1, "previous_owner_id": 1, "owner_id": None},
    ]

    first, second = sleeper.client().traded_picks(LEAGUE_ID)

    assert (first.season, first.round, first.roster_id) == ("2027", 1, 2)
    assert (first.previous_owner_id, first.owner_id) == (3, 1)
    assert (second.season, second.owner_id) == ("2028", None)
    assert sleeper.requests == [f"/league/{LEAGUE_ID}/traded_picks"]


def test_a_league_whose_picks_all_stayed_where_they_were(sleeper: FakeSleeper) -> None:
    sleeper.routes[f"/league/{LEAGUE_ID}/traded_picks"] = None

    assert sleeper.client().traded_picks(LEAGUE_ID) == []


def test_draft_picks(sleeper: FakeSleeper) -> None:
    sleeper.routes["/draft/700000000000000001/picks"] = [
        {
            "player_id": "103",
            "picked_by": USER_ID,
            # Sleeper's documentation shows the roster as text, and its answers as a number.
            "roster_id": "1",
            "round": 1,
            "draft_slot": 1,
            "pick_no": 1,
            "is_keeper": None,
            "draft_id": "700000000000000001",
            "metadata": {
                "first_name": "Wade",
                "last_name": "Receiver",
                "position": "WR",
                "team": "MIA",
                "years_exp": "4",
            },
        },
        {"player_id": "DET", "picked_by": "", "roster_id": 2, "round": 1, "pick_no": 2},
    ]

    first, second = sleeper.client().draft_picks("700000000000000001")

    assert (first.player_id, first.pick_no, first.round, first.roster_id) == ("103", 1, 1, 1)
    assert (first.picked_by, first.is_keeper) == (USER_ID, None)
    assert (first.metadata.name, first.metadata.position) == ("Wade Receiver", "WR")
    assert (second.roster_id, second.picked_by, second.draft_slot) == (2, "", None)
    assert (second.metadata.name, second.metadata.position) == (None, None)


def test_a_draft_without_picks_and_an_escaped_id(sleeper: FakeSleeper) -> None:
    sleeper.routes["/draft/odd/id/picks"] = None

    assert sleeper.client().draft_picks("odd/id") == []
    assert sleeper.requests == ["/draft/odd%2Fid/picks"]


def test_draft_picks_read_again_when_asked_for_fresh_ones(sleeper: FakeSleeper) -> None:
    sleeper.routes["/draft/7/picks"] = []
    sleeper.routes["/draft/7"] = {"draft_id": "7", "status": "drafting"}
    client = sleeper.client()

    client.draft_picks("7")
    client.draft_picks("7")
    client.draft_picks("7", max_age=LIVE_DRAFT_MAX_AGE)
    client.draft("7")
    client.draft("7", max_age=LIVE_DRAFT_MAX_AGE)

    assert sleeper.requests == ["/draft/7/picks", "/draft/7/picks", "/draft/7", "/draft/7"]


def test_draft_traded_picks(sleeper: FakeSleeper) -> None:
    sleeper.routes["/draft/7/traded_picks"] = [
        {"season": "2027", "round": 2, "roster_id": 1, "previous_owner_id": 1, "owner_id": 2}
    ]

    (traded,) = sleeper.client().draft_traded_picks("7")

    assert (traded.season, traded.round, traded.roster_id, traded.owner_id) == ("2027", 2, 1, 2)


def test_a_draft_with_no_traded_picks(sleeper: FakeSleeper) -> None:
    sleeper.routes["/draft/7/traded_picks"] = None

    assert sleeper.client().draft_traded_picks("7") == []


def test_state(sleeper: FakeSleeper) -> None:
    state = sleeper.client().state()

    assert (state.season, state.week, state.season_type) == (SEASON, 15, "regular")


def test_players(sleeper: FakeSleeper) -> None:
    players = sleeper.client().players()

    assert players["101"].name == "Quinn Backer"
    assert players["DET"].name == "Detroit Lions"
    assert players["110"].team is None


def test_players_skips_a_row_it_cannot_read(
    sleeper: FakeSleeper, caplog: pytest.LogCaptureFixture
) -> None:
    sleeper.routes["/players/nfl"]["bad"] = {"first_name": "No", "last_name": "Id"}

    with caplog.at_level(logging.WARNING):
        players = sleeper.client().players()

    assert "bad" not in players
    assert "101" in players
    assert "Skipped 1 players" in caplog.text


def test_players_must_be_an_object(sleeper: FakeSleeper) -> None:
    sleeper.routes["/players/nfl"] = ["not", "an", "object"]

    with pytest.raises(SleeperError, match="player list"):
        sleeper.client().players()


def kept_list(directory: Path) -> Path:
    """The cache's file with the player list."""
    (found,) = (
        path
        for path in directory.glob("*.json")
        if path.read_text(encoding="utf-8").startswith('{"key": "/players/nfl", ')
    )
    return found


# Answers with status 200 that are not a player list, and what the error for each says.
UNUSABLE_PLAYER_LISTS = [
    pytest.param("[]", "player list was not in the expected format", id="list"),
    pytest.param("null", "player list was not in the expected format", id="null"),
    pytest.param("{}", "player list had no players in it", id="empty"),
    pytest.param('{"error": "maintenance"}', "player list had no players in it", id="error"),
    pytest.param(
        '{"error": {"code": 1, "ok": true}}', "player list had no players in it", id="object"
    ),
    # A player where the list should be is not a list of players.
    pytest.param('{"player_id": "101"}', "player list had no players in it", id="player"),
]


@pytest.mark.parametrize(("body", "message"), UNUSABLE_PLAYER_LISTS)
def test_an_answer_that_is_not_a_player_list_leaves_the_last_one_in_use(
    sleeper: FakeSleeper, tmp_path: Path, caplog: pytest.LogCaptureFixture, body: str, message: str
) -> None:
    now = [86_400.0]
    cache = FileCache(tmp_path, clock=lambda: now[0])
    sleeper.client(cache=cache, clock=lambda: now[0]).players()
    stored = kept_list(tmp_path)
    kept = stored.read_text(encoding="utf-8")

    now[0] += 86_400.0
    sleeper.failures = [httpx.Response(200, text=body)]
    client = sleeper.client(cache=cache, clock=lambda: now[0])
    with caplog.at_level(logging.WARNING):
        players = client.players()

    assert players["101"].name == "Quinn Backer"
    assert client.players_refresh_failed
    assert client.players_as_of == SECOND_DAY
    assert message in caplog.text
    assert stored.read_text(encoding="utf-8") == kept

    # The next command asks again, and has the new list once Sleeper gives one.
    now[0] += 3_600.0
    later = sleeper.client(cache=cache, clock=lambda: now[0])
    later.players()
    assert not later.players_refresh_failed
    assert later.players_as_of == datetime(1970, 1, 3, 1, tzinfo=UTC)
    assert sleeper.requests == ["/players/nfl"] * 3


@pytest.mark.parametrize(("body", "message"), UNUSABLE_PLAYER_LISTS)
def test_an_answer_that_is_not_a_player_list_is_an_error_without_an_older_one(
    sleeper: FakeSleeper, body: str, message: str
) -> None:
    sleeper.failures = [httpx.Response(200, text=body)]
    client = sleeper.client(cache=MemoryCache())

    with pytest.raises(SleeperError, match=message):
        client.players()

    fetched_at = client.players_fetched_at()
    assert fetched_at is None


def test_a_kept_answer_that_is_not_a_player_list_is_an_error(sleeper: FakeSleeper) -> None:
    """As a version before the check could keep one."""
    cache = MemoryCache()
    cache.set("/players/nfl", ["not", "an", "object"])

    with pytest.raises(SleeperError, match="player list was not in the expected format"):
        sleeper.client(cache=cache).players()


def test_trending_sends_its_window_and_limit(sleeper: FakeSleeper) -> None:
    trending = sleeper.client().trending("add", lookback_hours=48, limit=10)

    assert [(player.player_id, player.count) for player in trending] == [
        ("110", 4200),
        ("106", 1300),
    ]
    assert sleeper.requests == ["/players/nfl/trending/add?lookback_hours=48&limit=10"]


def test_a_response_is_reused_until_it_is_too_old(sleeper: FakeSleeper) -> None:
    now = [0.0]
    client = sleeper.client(cache=MemoryCache(clock=lambda: now[0]))

    client.rosters(LEAGUE_ID)
    client.rosters(LEAGUE_ID)
    assert len(sleeper.requests) == 1

    now[0] = 6 * 60
    client.rosters(LEAGUE_ID)
    assert len(sleeper.requests) == 2


def test_refresh_fetches_again_but_keeps_the_player_list(sleeper: FakeSleeper) -> None:
    cache = MemoryCache()
    first = sleeper.client(cache=cache)
    first.state()
    first.players()

    refreshing = sleeper.client(cache=cache, refresh=True)
    refreshing.state()
    refreshing.players()

    assert sleeper.requests == ["/state/nfl", "/players/nfl", "/state/nfl"]


def test_a_refresh_fetches_each_thing_once(sleeper: FakeSleeper) -> None:
    """The reports of one digest are built over one client and share the rosters. An older copy
    that another run kept is still skipped."""
    now = [0.0]
    cache = MemoryCache(clock=lambda: now[0])
    sleeper.client(cache=cache).rosters(LEAGUE_ID)
    refreshing = sleeper.client(cache=cache, refresh=True, clock=lambda: now[0])

    first = refreshing.rosters(LEAGUE_ID)
    second = refreshing.rosters(LEAGUE_ID)

    path = f"/league/{LEAGUE_ID}/rosters"
    assert first == second
    assert sleeper.requests == [path, path]

    # Its own copy goes out of date as any other does.
    now[0] = 6 * 60
    refreshing.rosters(LEAGUE_ID)
    assert sleeper.requests == [path, path, path]


def test_a_refresh_that_cannot_write_the_cache_takes_no_older_copy(
    sleeper: FakeSleeper, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A full disk leaves the copy another run kept, from before the lineup was changed."""
    now = [0.0]
    cache = MemoryCache(clock=lambda: now[0])
    sleeper.client(cache=cache).rosters(LEAGUE_ID)
    path = f"/league/{LEAGUE_ID}/rosters"
    sleeper.routes[path] = [sleeper.routes[path][0] | {"starters": ["0"]}]
    monkeypatch.setattr(cache, "set", lambda key, value: None)
    now[0] = 60.0
    refreshing = sleeper.client(cache=cache, refresh=True, clock=lambda: now[0])

    read = [refreshing.rosters(LEAGUE_ID)[0].starters for _ in range(2)]

    assert read == [["0"], ["0"]]


def test_the_player_list_is_fetched_again_after_a_day(sleeper: FakeSleeper) -> None:
    now = [0.0]
    cache = MemoryCache(clock=lambda: now[0])
    sleeper.client(cache=cache).players()

    now[0] = 23 * 60 * 60
    sleeper.client(cache=cache).players()
    assert sleeper.requests == ["/players/nfl"]

    now[0] = 24 * 60 * 60
    sleeper.client(cache=cache).players()
    assert sleeper.requests == ["/players/nfl", "/players/nfl"]


def test_the_player_list_is_parsed_once_for_each_client(sleeper: FakeSleeper) -> None:
    client = sleeper.client()

    assert client.players() is client.players()


def test_a_client_used_for_days_reads_the_player_list_again_once_it_is_a_day_old(
    sleeper: FakeSleeper,
) -> None:
    """Whether Sleeper can give it that day or not."""
    now = [0.0]
    cache = MemoryCache(clock=lambda: now[0])
    client = sleeper.client(cache=cache, clock=lambda: now[0])
    client.drop_old_players()
    first = client.players()

    now[0] = 23.9 * HOUR
    client.drop_old_players()
    assert client.players() is first

    now[0] = 24 * HOUR
    sleeper.failures = [httpx.Response(500)] * 4
    client.drop_old_players()
    client.players()
    assert client.players_refresh_failed

    now[0] = 25 * HOUR
    sleeper.routes["/players/nfl"]["101"]["injury_status"] = "IR"
    client.drop_old_players()
    assert client.players()["101"].injury_status == "IR"
    assert not client.players_refresh_failed
    assert client.players_as_of == datetime.fromtimestamp(now[0], UTC)


def test_retries_a_server_error_with_a_growing_wait(sleeper: FakeSleeper) -> None:
    sleeper.failures = [httpx.Response(503), httpx.Response(500)]

    assert sleeper.client().state().week == 15
    assert sleeper.requests == ["/state/nfl"] * 3
    assert sleeper.sleeps == [0.5, 1.0]


def test_retries_a_connection_failure(sleeper: FakeSleeper) -> None:
    sleeper.failures = [httpx.ConnectError("no route")]

    assert sleeper.client().state().week == 15
    assert sleeper.sleeps == [0.5]


def test_waits_as_long_as_retry_after_asks(sleeper: FakeSleeper) -> None:
    sleeper.failures = [
        httpx.Response(429, headers={"Retry-After": "7"}),
        httpx.Response(429, headers={"Retry-After": "9999"}),
        httpx.Response(429, headers={"Retry-After": "Wed, 21 Oct 2026 07:28:00 GMT"}),
    ]

    assert sleeper.client().state().week == 15
    assert sleeper.sleeps == [7, MAX_RETRY_AFTER, 2.0]


def test_gives_up_after_the_last_retry(sleeper: FakeSleeper) -> None:
    sleeper.failures = [httpx.Response(503)] * 3

    with pytest.raises(SleeperError, match=r"after 3 attempts \(HTTP 503\)"):
        sleeper.client(max_retries=2).state()

    assert sleeper.sleeps == [0.5, 1.0]


def test_does_not_retry_a_request_sleeper_rejects(sleeper: FakeSleeper) -> None:
    sleeper.failures = [httpx.Response(400)]

    with pytest.raises(SleeperError, match="HTTP 400"):
        sleeper.client().state()

    assert sleeper.requests == ["/state/nfl"]


def test_a_missing_path_is_not_found(sleeper: FakeSleeper) -> None:
    with pytest.raises(SleeperNotFoundError):
        sleeper.client().rosters("no-such-league")


def test_an_answer_that_is_not_json(sleeper: FakeSleeper) -> None:
    sleeper.failures = [httpx.Response(200, text="<html>maintenance</html>")]

    with pytest.raises(SleeperError, match="not JSON"):
        sleeper.client().state()


def test_an_unexpected_format_names_the_fields_and_not_the_values(sleeper: FakeSleeper) -> None:
    sleeper.routes[f"/league/{LEAGUE_ID}/rosters"] = [{"owner_id": "private-owner-id"}]

    with pytest.raises(SleeperError) as caught:
        sleeper.client().rosters(LEAGUE_ID)

    assert "0.roster_id" in str(caught.value)
    assert "private-owner-id" not in str(caught.value)
    assert caught.value.__cause__ is None


def test_a_failed_response_is_not_cached(sleeper: FakeSleeper) -> None:
    client = sleeper.client(max_retries=0)
    sleeper.failures = [httpx.Response(503)]

    with pytest.raises(SleeperError):
        client.state()

    assert client.state().week == 15


def test_a_cache_that_cannot_be_written_does_not_fail_the_call(
    sleeper: FakeSleeper, tmp_path: Path
) -> None:
    blocked = tmp_path / "cache"
    blocked.write_text("not a directory", encoding="utf-8")
    client = sleeper.client(cache=FileCache(blocked))

    assert client.state().week == 15
    assert client.state().week == 15
    assert sleeper.requests == ["/state/nfl", "/state/nfl"]


def test_every_attempt_goes_through_the_rate_limiter(sleeper: FakeSleeper) -> None:
    class CountingLimiter:
        calls = 0

        def acquire(self) -> None:
            self.calls += 1

    limiter = CountingLimiter()
    sleeper.failures = [httpx.Response(503)]
    client = sleeper.client(limiter=limiter)

    client.state()
    client.state()

    assert limiter.calls == 2


def test_rejects_a_negative_retry_count() -> None:
    with pytest.raises(ValueError, match="max_retries"):
        SleeperClient(max_retries=-1)


def test_closes_its_connection_when_the_block_ends(sleeper: FakeSleeper) -> None:
    with sleeper.client() as client:
        client.state()

    with pytest.raises(RuntimeError, match="closed"):
        client.league(LEAGUE_ID)


def test_the_default_client_points_at_sleeper_and_names_itself() -> None:
    with SleeperClient() as client:
        http = client._http

    assert str(http.base_url) == "https://api.sleeper.app/v1/"
    assert http.headers["User-Agent"].startswith("sportstools/")


def test_the_player_list_says_when_it_was_fetched(sleeper: FakeSleeper) -> None:
    now = [86_400.0]
    cache = MemoryCache(clock=lambda: now[0])
    first = sleeper.client(cache=cache, clock=lambda: now[0])
    assert first.players_as_of is None

    first.players()
    assert first.players_as_of == datetime(1970, 1, 2, tzinfo=UTC)

    # A later client that finds the list in the cache gives the time it was fetched.
    now[0] += 3_600.0
    later = sleeper.client(cache=cache, clock=lambda: now[0])
    later.players()
    assert later.players_as_of == datetime(1970, 1, 2, tzinfo=UTC)
    assert sleeper.requests == ["/players/nfl"]


def test_an_older_player_list_is_used_when_sleeper_cannot_give_a_new_one(
    sleeper: FakeSleeper, caplog: pytest.LogCaptureFixture
) -> None:
    now = [86_400.0]
    cache = MemoryCache(clock=lambda: now[0])
    sleeper.client(cache=cache, clock=lambda: now[0]).players()

    # Two days on, the list is due again, and Sleeper does not answer.
    now[0] += 2 * 86_400.0
    sleeper.failures = [httpx.Response(503)]
    client = sleeper.client(cache=cache, clock=lambda: now[0], max_retries=0)

    with caplog.at_level(logging.WARNING):
        players = client.players()

    assert players["101"].name == "Quinn Backer"
    assert client.players_refresh_failed
    # The statuses are as old as the copy, not as new as the failed fetch.
    assert client.players_as_of == datetime(1970, 1, 2, tzinfo=UTC)
    assert "Could not fetch Sleeper's player list again" in caplog.text
    # In Eastern time, as every report gives a time: midnight in UTC is the evening before.
    assert "; using the copy from 1970-01-01 19:00 EST" in caplog.text
    assert sleeper.requests == ["/players/nfl", "/players/nfl"]


def test_a_player_list_older_than_a_week_is_not_used_in_place_of_a_new_one(
    sleeper: FakeSleeper,
) -> None:
    now = [86_400.0]
    cache = MemoryCache(clock=lambda: now[0])
    sleeper.client(cache=cache, clock=lambda: now[0]).players()

    now[0] += 7 * 86_400.0
    sleeper.failures = [httpx.Response(503)]
    client = sleeper.client(cache=cache, clock=lambda: now[0], max_retries=0)

    with pytest.raises(SleeperError, match="did not answer /players/nfl"):
        client.players()


def test_without_an_older_copy_a_failed_player_list_is_an_error(sleeper: FakeSleeper) -> None:
    sleeper.failures = [httpx.Response(503)]
    client = sleeper.client(max_retries=0)

    with pytest.raises(SleeperError, match="did not answer /players/nfl"):
        client.players()
    assert not client.players_refresh_failed


def test_a_fresh_player_list_is_not_marked_as_a_failed_refresh(sleeper: FakeSleeper) -> None:
    client = sleeper.client()
    client.players()

    assert not client.players_refresh_failed


# 2 January 1970, a day after the clock's start, when the tests below first fetch the list.
SECOND_DAY = datetime(1970, 1, 2, tzinfo=UTC)


def test_refresh_players_keeps_the_list_as_sleeper_sent_it(
    sleeper: FakeSleeper, tmp_path: Path
) -> None:
    now = [86_400.0]
    cache = FileCache(tmp_path, clock=lambda: now[0])
    client = sleeper.client(cache=cache, clock=lambda: now[0])
    before = client.players_fetched_at()

    refreshed = client.refresh_players()

    assert before is None
    assert refreshed == Refreshed(SECOND_DAY, fetched=True)
    fetched_at = client.players_fetched_at()
    assert fetched_at == SECOND_DAY
    stored = kept_list(tmp_path)
    # The fake sends the list as json.dumps writes it, and the cache keeps those words.
    written = stored.read_text(encoding="utf-8")
    assert written.endswith(f'"value": {json.dumps(players_json())}}}')
    # A command after it reads the list from the cache, with its statuses as of the fetch.
    now[0] += 3_600.0
    later = sleeper.client(cache=cache, clock=lambda: now[0])
    players = later.players()
    assert players["101"].name == "Quinn Backer"
    assert later.players_as_of == SECOND_DAY
    assert sleeper.requests == ["/players/nfl"]


def test_refresh_players_fetches_nothing_within_a_day_of_the_last_fetch(
    sleeper: FakeSleeper,
) -> None:
    now = [86_400.0]
    cache = MemoryCache(clock=lambda: now[0])
    # Another command fetched the list.
    sleeper.client(cache=cache, clock=lambda: now[0]).players()

    now[0] += 86_399.0
    client = sleeper.client(cache=cache, clock=lambda: now[0])
    early = client.refresh_players()
    assert early == Refreshed(SECOND_DAY, fetched=False)
    assert sleeper.requests == ["/players/nfl"]

    now[0] += 1.0
    due = client.refresh_players()
    assert due == Refreshed(datetime(1970, 1, 3, tzinfo=UTC), fetched=True)
    assert sleeper.requests == ["/players/nfl", "/players/nfl"]


@pytest.mark.parametrize(
    ("body", "message"),
    [
        ('{"101": {"player_id": "101"', "answer for /players/nfl was not JSON"),
        ('["not", "an", "object"]', "player list was not in the expected format"),
        ('[{"101": {"player_id": "101"}}]', "player list was not in the expected format"),
        *UNUSABLE_PLAYER_LISTS,
    ],
)
def test_refresh_players_keeps_nothing_that_is_not_a_player_list(
    sleeper: FakeSleeper, body: str, message: str
) -> None:
    sleeper.failures = [httpx.Response(200, text=body)]
    client = sleeper.client(cache=MemoryCache())

    with pytest.raises(SleeperError, match=message):
        client.refresh_players()

    fetched_at = client.players_fetched_at()
    assert fetched_at is None


def test_refresh_players_takes_a_list_after_white_space(sleeper: FakeSleeper) -> None:
    sleeper.failures = [httpx.Response(200, text='\n  {"101": {"player_id": "101"}}')]
    client = sleeper.client(cache=MemoryCache())

    refreshed = client.refresh_players()
    players = client.players()

    assert refreshed.fetched
    assert set(players) == {"101"}


@pytest.mark.parametrize(("body", "message"), UNUSABLE_PLAYER_LISTS)
def test_refresh_players_leaves_the_last_list_when_the_answer_is_not_one(
    sleeper: FakeSleeper, body: str, message: str
) -> None:
    now = [86_400.0]
    cache = MemoryCache(clock=lambda: now[0])
    sleeper.client(cache=cache, clock=lambda: now[0]).refresh_players()

    now[0] += 86_400.0
    sleeper.failures = [httpx.Response(200, text=body)]
    client = sleeper.client(cache=cache, clock=lambda: now[0])

    with pytest.raises(SleeperError, match=message):
        client.refresh_players()

    assert client.players_fetched_at() == SECOND_DAY
    # It can be fetched again at once, as the list was not had.
    assert client.refresh_players() == Refreshed(THIRD_DAY, fetched=True)


def test_refresh_players_keeps_a_list_with_a_row_it_cannot_read(sleeper: FakeSleeper) -> None:
    sleeper.failures = [
        httpx.Response(200, text='{"101": {"player_id": "101", "metadata": {}}, "bad": {"a": 1}}')
    ]
    client = sleeper.client(cache=MemoryCache())

    assert client.refresh_players().fetched
    assert set(client.players()) == {"101"}


def test_refresh_players_leaves_the_last_list_when_sleeper_cannot_give_one(
    sleeper: FakeSleeper,
) -> None:
    now = [86_400.0]
    cache = MemoryCache(clock=lambda: now[0])
    sleeper.client(cache=cache, clock=lambda: now[0]).refresh_players()

    now[0] += 2 * 86_400.0
    sleeper.failures = [httpx.Response(503), httpx.Response(503)]
    client = sleeper.client(cache=cache, clock=lambda: now[0], max_retries=1)

    with pytest.raises(SleeperError, match=r"did not answer /players/nfl after 2 attempts"):
        client.refresh_players()

    fetched_at = client.players_fetched_at()
    assert fetched_at == SECOND_DAY
    assert sleeper.sleeps == [0.5]


# When the list fetched on the second day is due to be fetched again, and 40 hours after it,
# when the refresh watch plans to, to move its time of day back.
THIRD_DAY = datetime(1970, 1, 3, tzinfo=UTC)
PLANNED = datetime(1970, 1, 3, 16, tzinfo=UTC)


def test_players_waits_for_the_refresh_watch_s_planned_fetch(sleeper: FakeSleeper) -> None:
    now = [SECOND_DAY.timestamp()]
    cache = MemoryCache(clock=lambda: now[0])
    watch = sleeper.client(cache=cache, clock=lambda: now[0])
    watch.refresh_players()
    watch.plan_players_fetch(PLANNED)

    # 30 hours on, the list over a day old, the web app reads the copy the watch keeps.
    now[0] = (SECOND_DAY + timedelta(hours=30)).timestamp()
    reader = sleeper.client(cache=cache, clock=lambda: now[0])
    players = reader.players()

    assert players["101"].name == "Quinn Backer"
    assert reader.players_as_of == SECOND_DAY
    assert not reader.players_refresh_failed
    assert sleeper.requests == ["/players/nfl"]

    # A few minutes after the planned time, while the watch fetches it, it is still read.
    now[0] = (PLANNED + timedelta(minutes=4, seconds=59)).timestamp()
    sleeper.client(cache=cache, clock=lambda: now[0]).players()
    assert sleeper.requests == ["/players/nfl"]

    # Five minutes after it, the watch is taken to be stopped, and it is fetched as before.
    now[0] = (PLANNED + timedelta(minutes=5)).timestamp()
    late = sleeper.client(cache=cache, clock=lambda: now[0])
    late.players()
    assert late.players_as_of == PLANNED + timedelta(minutes=5)
    assert sleeper.requests == ["/players/nfl", "/players/nfl"]


@pytest.mark.parametrize(
    "plan",
    [
        # No watch.
        None,
        # Not a time.
        "soon",
        # Two days after the list's fetch, further on than the watch plans one.
        (SECOND_DAY + timedelta(days=2)).timestamp(),
    ],
)
def test_players_fetches_a_list_a_day_old_without_a_plan_to_wait_for(
    sleeper: FakeSleeper, plan: object
) -> None:
    now = [SECOND_DAY.timestamp()]
    cache = MemoryCache(clock=lambda: now[0])
    sleeper.client(cache=cache, clock=lambda: now[0]).refresh_players()
    if plan is not None:
        cache.set(PLAYERS_PLAN_KEY, plan)

    now[0] = THIRD_DAY.timestamp()
    reader = sleeper.client(cache=cache, clock=lambda: now[0])
    reader.players()

    assert reader.players_as_of == THIRD_DAY
    assert sleeper.requests == ["/players/nfl", "/players/nfl"]


def test_players_fetches_the_list_when_the_cache_has_none_to_wait_with(
    sleeper: FakeSleeper,
) -> None:
    clock = SECOND_DAY.timestamp
    client = sleeper.client(cache=MemoryCache(clock=clock), clock=clock)
    client.plan_players_fetch(PLANNED)

    client.players()

    assert client.players_as_of == SECOND_DAY
    assert sleeper.requests == ["/players/nfl"]


def test_players_reads_a_list_under_a_day_old_as_always_with_a_plan(sleeper: FakeSleeper) -> None:
    now = [SECOND_DAY.timestamp()]
    cache = MemoryCache(clock=lambda: now[0])
    watch = sleeper.client(cache=cache, clock=lambda: now[0])
    watch.refresh_players()
    watch.plan_players_fetch(THIRD_DAY)

    now[0] = (SECOND_DAY + timedelta(hours=1)).timestamp()
    reader = sleeper.client(cache=cache, clock=lambda: now[0])
    reader.players()

    assert reader.players_as_of == SECOND_DAY
    assert sleeper.requests == ["/players/nfl"]


class FillingCache(MemoryCache):
    """A cache on a disk that fills: with no room for the player list, or for anything."""

    def __init__(self, clock: Callable[[], float]) -> None:
        super().__init__(clock=clock)
        self.room: Literal["all", "notes", "none"] = "all"

    def _fits(self, key: str) -> bool:
        return self.room == "all" or (self.room == "notes" and key != "/players/nfl")

    def set(self, key: str, value: object) -> None:
        if self._fits(key):
            super().set(key, value)

    def set_json(self, key: str, text: str, stored_at: float) -> None:
        if self._fits(key):
            super().set_json(key, text, stored_at)


def _players(client: SleeperClient) -> object:
    return client.players()


def _refresh_players(client: SleeperClient) -> object:
    return client.refresh_players()


# The two ways the player list is fetched.
either_way = pytest.mark.parametrize("fetch", [_players, _refresh_players])


@either_way
def test_the_player_list_is_not_fetched_while_the_cache_cannot_be_written(
    sleeper: FakeSleeper,
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
    fetch: Callable[[SleeperClient], object],
) -> None:
    now = [86_400.0]
    blocked = tmp_path / "cache"
    blocked.write_text("not a directory", encoding="utf-8")

    # Five commands, a minute apart.
    for _ in range(5):
        cache = FileCache(blocked, clock=lambda: now[0])
        client = sleeper.client(cache=cache, clock=lambda: now[0])
        with pytest.raises(SleeperError, match="was not fetched, because the cache could not be"):
            fetch(client)
        now[0] += 60.0

    assert sleeper.requests == []
    assert "Could not write to the cache" in caplog.text


@either_way
def test_a_player_list_the_cache_could_not_keep_is_not_fetched_again_for_a_day(
    sleeper: FakeSleeper, fetch: Callable[[SleeperClient], object]
) -> None:
    now = [86_400.0]
    cache = FillingCache(lambda: now[0])
    cache.room = "notes"

    def client() -> SleeperClient:
        return sleeper.client(cache=cache, clock=lambda: now[0])

    # The command that fetched it has it.
    fetch(client())
    assert sleeper.requests == ["/players/nfl"]

    # Those after it, by either way, do not fetch it again, even once there is room.
    for later, room in ((60.0, "notes"), (86_399.0, "all")):
        now[0] = 86_400.0 + later
        cache.room = room
        for way in (_players, _refresh_players):
            with pytest.raises(SleeperError, match="fetched under a day ago but could not be kept"):
                way(client())
    assert sleeper.requests == ["/players/nfl"]

    # A day after it, the list is fetched and kept.
    now[0] = 2 * 86_400.0
    fetch(client())
    client().players()
    assert sleeper.requests == ["/players/nfl", "/players/nfl"]


@either_way
def test_a_refresh_that_loses_the_list_holds_back_the_next_with_an_older_copy_there(
    sleeper: FakeSleeper, fetch: Callable[[SleeperClient], object]
) -> None:
    now = [86_400.0]
    cache = FillingCache(lambda: now[0])
    sleeper.client(cache=cache, clock=lambda: now[0]).players()
    cache.room = "notes"

    now[0] += 86_400.0
    fetch(sleeper.client(cache=cache, clock=lambda: now[0]))
    now[0] += 60.0
    with pytest.raises(SleeperError, match="fetched under a day ago but could not be kept"):
        sleeper.client(cache=cache, clock=lambda: now[0]).refresh_players()

    assert sleeper.requests == ["/players/nfl"] * 2


@either_way
def test_a_list_lost_while_the_clock_was_days_ahead_holds_nothing_back(
    sleeper: FakeSleeper, fetch: Callable[[SleeperClient], object]
) -> None:
    now = [5 * 86_400.0]
    cache = FillingCache(lambda: now[0])
    cache.room = "notes"
    fetch(sleeper.client(cache=cache, clock=lambda: now[0]))

    # The clock is set right, and there is room again.
    now[0] = 2 * 86_400.0
    cache.room = "all"
    fetch(sleeper.client(cache=cache, clock=lambda: now[0]))
    client = sleeper.client(cache=cache, clock=lambda: now[0])
    client.players()

    assert client.players_as_of == THIRD_DAY
    assert sleeper.requests == ["/players/nfl"] * 2


@either_way
def test_the_last_note_is_not_taken_for_one_the_cache_just_kept(
    sleeper: FakeSleeper, fetch: Callable[[SleeperClient], object]
) -> None:
    now = [86_400.0]
    cache = FillingCache(lambda: now[0])
    sleeper.failures = [httpx.Response(503)]
    with pytest.raises(SleeperError, match="did not answer"):
        fetch(sleeper.client(cache=cache, clock=lambda: now[0], max_retries=0))

    # The disk fills up, and the note of the fetch that failed is still there.
    cache.room = "none"
    now[0] += 60.0
    with pytest.raises(SleeperError, match="was not fetched, because the cache could not be"):
        fetch(sleeper.client(cache=cache, clock=lambda: now[0]))

    assert sleeper.requests == ["/players/nfl"]


class SharedCache(MemoryCache):
    """A cache that another command writes to just after this one's first note."""

    def __init__(self, clock: Callable[[], float]) -> None:
        super().__init__(clock=clock)
        self.other: Callable[[], object] | None = None

    def set(self, key: str, value: object) -> None:
        super().set(key, value)
        if self.other is not None and key != "/players/nfl":
            other, self.other = self.other, None
            other()


@either_way
def test_two_commands_that_ask_at_the_same_moment_both_get_the_player_list(
    sleeper: FakeSleeper, fetch: Callable[[SleeperClient], object]
) -> None:
    now = [86_400.0]
    cache = SharedCache(lambda: now[0])
    first = sleeper.client(cache=cache, clock=lambda: now[0])

    def second() -> None:
        now[0] += 0.002
        fetch(sleeper.client(cache=cache, clock=lambda: now[0]))

    cache.other = second
    fetch(first)

    assert len(first.players()) == len(players_json())
    assert not first.players_refresh_failed
    assert sleeper.requests == ["/players/nfl"] * 2


class BusyCache(MemoryCache):
    """A cache whose note cannot be read at first, as on Windows while another command writes it."""

    def __init__(self, clock: Callable[[], float]) -> None:
        super().__init__(clock=clock)
        self.refusals = 0

    def set(self, key: str, value: object) -> None:
        super().set(key, value)
        self.refusals = 2

    def get(self, key: str, max_age: float) -> object | None:
        if self.refusals:
            self.refusals -= 1
            return None
        return super().get(key, max_age)


@either_way
def test_a_note_that_cannot_be_read_at_once_is_read_again(
    sleeper: FakeSleeper, fetch: Callable[[SleeperClient], object]
) -> None:
    client = sleeper.client(cache=BusyCache(lambda: 86_400.0), clock=lambda: 86_400.0)

    fetch(client)

    assert sleeper.requests == ["/players/nfl"]
    assert sleeper.sleeps == [NOTE_WAIT] * 2


@pytest.mark.parametrize("room", ["notes", "none"])
def test_an_older_player_list_is_used_while_the_cache_has_no_room_for_a_new_one(
    sleeper: FakeSleeper, caplog: pytest.LogCaptureFixture, room: Literal["notes", "none"]
) -> None:
    now = [86_400.0]
    cache = FillingCache(lambda: now[0])
    sleeper.client(cache=cache, clock=lambda: now[0]).players()
    cache.room = room

    now[0] += 86_400.0
    first = sleeper.client(cache=cache, clock=lambda: now[0])
    first.players()
    now[0] += 60.0
    second = sleeper.client(cache=cache, clock=lambda: now[0])
    players = second.players()

    # With room for a note, the list is fetched once more, and the note holds back the next.
    fetched = room == "notes"
    assert first.players_as_of == (THIRD_DAY if fetched else SECOND_DAY)
    assert first.players_refresh_failed is not fetched
    assert players["101"].name == "Quinn Backer"
    assert second.players_as_of == SECOND_DAY
    assert second.players_refresh_failed
    assert "Could not fetch Sleeper's player list again" in caplog.text
    assert sleeper.requests == ["/players/nfl"] * (2 if fetched else 1)


@either_way
def test_a_player_list_sleeper_did_not_give_can_be_asked_for_again(
    sleeper: FakeSleeper, fetch: Callable[[SleeperClient], object]
) -> None:
    now = [86_400.0]
    cache = FillingCache(lambda: now[0])
    cache.room = "notes"
    sleeper.failures = [httpx.Response(503), httpx.Response(200, text="{}")]

    for message in ("did not answer", "had no players in it"):
        client = sleeper.client(cache=cache, clock=lambda: now[0], max_retries=0)
        with pytest.raises(SleeperError, match=message):
            fetch(client)
        now[0] += 60.0
    fetch(sleeper.client(cache=cache, clock=lambda: now[0]))

    assert sleeper.requests == ["/players/nfl"] * 3
