"""Grading a trade on made-up players."""

from dataclasses import replace
from datetime import UTC, datetime

from sportstools.review.draft import Outcome
from sportstools.review.today import Today, Worth
from sportstools.review.trades import (
    Ledger,
    Moved,
    Released,
    Trade,
    WorthSummary,
    ledger,
    side_worth,
    summarize,
    summarize_worth,
)
from sportstools.sleeper.models import TradedPick
from sportstools.values.picks import PickValue, RookiePick

MADE = datetime(2026, 10, 1, tzinfo=UTC)


def outcome(player_id: str, points: float, position: str = "WR") -> Outcome:
    return Outcome(player_id, player_id.title(), position, points, games=4)


def got(player_id: str, *, started: float = 0.0, since: float | None = None) -> Moved:
    """A player roster 1 got from roster 2."""
    return moved(player_id, 2, 1, started=started, since=since)


def gave(player_id: str, *, started: float = 0.0, since: float | None = None) -> Moved:
    """A player roster 1 gave roster 2."""
    return moved(player_id, 1, 2, started=started, since=since)


def moved(
    player_id: str, sender: int, receiver: int, *, started: float = 0.0, since: float | None = None
) -> Moved:
    return Moved(
        player_id,
        player_id.title(),
        "WR",
        sender,
        receiver,
        None if since is None else outcome(player_id, since),
        started=started,
        rostered=started,
        weeks_started=1 if started else 0,
        weeks_rostered=1 if started else 0,
    )


def trade(
    *players: Moved, released: tuple[Released, ...] = (), weeks: tuple[int, ...] = (5, 6)
) -> Trade:
    return Trade("1", 4, MADE, (1, 2), weeks, players, released)


def test_a_trade_sorts_its_players_by_side() -> None:
    got = moved("ace", 2, 1)
    gave = moved("bob", 1, 2)
    let_go = Released("cal", "Cal", "RB", 1, None)
    deal = trade(got, gave, released=(let_go,))

    assert deal.got(1) == (got,)
    assert deal.gave(1) == (gave,)
    assert deal.got(2) == (gave,)
    assert deal.let_go(1) == (let_go,)
    assert deal.let_go(2) == ()
    assert deal.partners(1) == (2,)


def test_a_three_team_trade_names_both_partners() -> None:
    deal = Trade("1", 4, MADE, (3, 1, 2), (5,))

    assert deal.partners(1) == (3, 2)


def test_the_ledger_counts_lineup_points_each_way_and_what_everyone_scored() -> None:
    deal = trade(
        moved("ace", 2, 1, started=30.0, since=45.5),
        moved("bob", 1, 2, started=12.0, since=20.0),
        moved("dan", 1, 2, started=0.0, since=None),
        released=(Released("cal", "Cal", "RB", 1, outcome("cal", 9.5, "RB")),),
    )

    mine = ledger(deal, 1)

    assert mine == Ledger(got_started=30.0, gave_started=12.0, got_since=45.5, gave_since=29.5)
    assert mine.margin == 18.0
    assert mine.since_margin == 16.0
    theirs = ledger(deal, 2)
    assert (theirs.got_started, theirs.gave_started) == (12.0, 30.0)
    assert (theirs.got_since, theirs.gave_since) == (20.0, 45.5)
    assert theirs.margin == -18.0


def test_a_player_the_statistics_do_not_follow_counts_only_in_the_lineup() -> None:
    defence = Moved("DET", "Detroit Lions", "DEF", 2, 1, None, started=14.0)

    side = ledger(trade(defence), 1)

    assert (side.got_started, side.got_since) == (14.0, 0.0)


def test_a_pick_can_be_followed_to_its_player() -> None:
    pick = TradedPick(season="2026", round=3, roster_id=2, previous_owner_id=2, owner_id=1)

    player = Moved("ace", "Ace", "WR", 2, 1, None, pick=pick)

    assert player.pick == pick


def test_the_summary_adds_the_graded_trades_up_and_counts_each_outcome() -> None:
    ahead = trade(
        moved("ace", 2, 1, started=30.0, since=40.0), moved("bob", 1, 2, started=12.0, since=15.0)
    )
    behind = trade(moved("cal", 2, 1, started=5.0), moved("dan", 1, 2, started=9.0))
    level = trade(moved("eve", 2, 1, started=7.0), moved("fay", 1, 2, started=7.0))
    ungraded = trade(moved("gil", 2, 1), weeks=())

    summary = summarize([ahead, behind, level, ungraded], 1)

    assert (summary.trades, summary.graded) == (4, 3)
    assert (summary.got_started, summary.gave_started) == (42.0, 28.0)
    assert (summary.got_since, summary.gave_since) == (40.0, 15.0)
    assert (summary.ahead, summary.behind, summary.level) == (1, 1, 1)
    assert summary.margin == 14.0


def test_the_summary_of_no_trades() -> None:
    summary = summarize([], 1)

    assert (summary.trades, summary.graded, summary.margin) == (0, 0, 0.0)


def test_sums_are_rounded_to_the_two_places_a_score_has() -> None:
    deal = trade(
        moved("ace", 2, 1, started=0.1, since=0.1),
        moved("bob", 2, 1, started=0.2, since=0.2),
        moved("cal", 1, 2, started=0.3, since=0.3),
    )

    side = ledger(deal, 1)

    assert side.got_started == 0.3
    assert side.margin == 0.0
    assert side.since_margin == 0.0


def test_each_side_of_a_trade_by_its_worth_today() -> None:
    first = TradedPick(season="2027", round=1, roster_id=2, previous_owner_id=2, owner_id=1)
    second = TradedPick(season="2027", round=2, roster_id=1, previous_owner_id=1, owner_id=2)
    later = TradedPick(season="2029", round=1, roster_id=1, previous_owner_id=1, owner_id=2)
    value = PickValue(RookiePick(2027, 1, 2, "Rival Manager", 1), 49.0, 8.0, 217.0)
    second_value = PickValue(RookiePick(2027, 2, 1, "your team", 2), 4.5, 3.0, 6.0)
    today = Today(
        worths={"ace": Worth(10.0, 30.0), "bob": Worth(5.0), "cal": Worth(-2.0)},
        positions={},
        picks={(2027, 1, 2): value, (2027, 2, 1): second_value},
    )
    let_go = Released("cal", "Cal", "RB", 1, None)
    deal = replace(
        trade(moved("ace", 2, 1), moved("bob", 1, 2), moved("dan", 1, 2), released=(let_go,)),
        picks=(first, second, later),
    )

    side = side_worth(deal, 1, today)

    assert side.got_total == 89.0
    # Dan has no value today, and neither does the pick three drafts away.
    assert side.gave_total == 7.5
    assert side.margin == 81.5
    assert side.unvalued == 2
    assert [pick for pick, _ in side.got_picks] == [first]
    assert [pick for pick, _ in side.gave_picks] == [second, later]


def test_a_roster_s_trades_added_up_by_their_worth_today() -> None:
    today = Today(worths={"ace": Worth(10.0), "bob": Worth(5.0)}, positions={})
    trades = [trade(moved("ace", 2, 1)), trade(moved("bob", 1, 2)), trade()]

    found = summarize_worth(trades, 1, today)

    assert found == WorthSummary(got=10.0, gave=5.0, ahead=1, behind=1, level=1)
    assert found.margin == 5.0
    assert summarize_worth([], 1, today) is None
