"""The promos command, run against a stand-in for The Odds API with made-up prices."""

from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import httpx
import pytest

from sportstools import cli
from sportstools.cli import main
from sportstools.config import Settings
from sportstools.odds.consensus import CONSENSUS_BOOKS
from sportstools.odds.maths import fair_probabilities
from sportstools.projections.nflverse import NflverseError
from sportstools.promos import optimizer
from sportstools.sleeper.cache import MemoryCache
from sportstools.smart_bets.pushes import PastGame, PushChances
from tests.fakes import standard_sleeper
from tests.markets import entry, write_markets
from tests.odds.fakes import (
    API_KEY,
    EVENT_ID,
    EVENT_ODDS_PATH,
    EVENTS_PATH,
    FUTURES,
    FUTURES_PATH,
    ODDS_PATH,
    FakeOddsApi,
    book_json,
    error_json,
    event_json,
    futures_json,
    market_json,
    moneyline_json,
    spreads_json,
    standard_odds_api,
    whole_spread_json,
)

EASTERN = ZoneInfo("America/New_York")
# Three days before the fake games kick off, and six hours after their prices were seen.
NOW = datetime(2026, 12, 10, 21, 0, tzinfo=UTC).astimezone(EASTERN)

BONUS_BET = """
[[promotion]]
name = "Sunday bonus bet"
book = "fanduel"
kind = "bonus_bet"
amount = 25
expires = 2026-12-20
terms = "One bet."
"""

EXPIRED = """
[[promotion]]
name = "Last week's boost"
book = "draftkings"
kind = "profit_boost"
boost = 30
max_stake = 50
expires = 2026-12-06
"""


@pytest.fixture(autouse=True)
def thursday(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cli, "current_time", lambda: NOW)


@pytest.fixture
def odds_api() -> FakeOddsApi:
    fake = standard_odds_api()
    fake.now = NOW.timestamp()
    return fake


@pytest.fixture
def promos(tmp_path: Path) -> Path:
    path = tmp_path / "promos.toml"
    path.write_text(BONUS_BET + EXPIRED, encoding="utf-8")
    return path


@pytest.fixture
def settings(tmp_path: Path, promos: Path) -> Settings:
    # The bet log and the bankroll rules are looked for in the test's own folder, never in
    # the working directory, where a clone of the repository has the owner's real ones.
    return Settings(
        sleeper_username=None,
        cache_dir=tmp_path / "cache",
        odds_api_key=API_KEY,
        promos_file=promos,
        bets_file=tmp_path / "bets.csv",
        bankroll_file=tmp_path / "bankroll.toml",
        markets_file=write_markets(tmp_path / "pa-markets.toml"),
    )


def query(request: str) -> dict[str, str]:
    _, _, text = request.partition("?")
    return dict(part.split("=", 1) for part in text.split("&"))


def test_promos_recommends_a_play_for_each_active_promotion(
    odds_api: FakeOddsApi, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["promos"], settings=settings, odds=odds_api.client()) == 0

    out = capsys.readouterr().out
    assert out.splitlines()[:16] == [
        "Promotions at Thu Dec 10, 4:00 PM EST",
        "",
        "Sunday bonus bet: FanDuel bonus bet of $25.00",
        "  Expires Sun Dec 20, 11:59 PM EST",
        "  Terms: One bet.",
        "  Best play:",
        "    Dallas Cowboys moneyline +180 at FanDuel",
        "      Dallas Cowboys at Kansas City Chiefs, Sun Dec 13, 1:00 PM EST",
        "      Fair chance 34.4% from 2 books. Price seen 6 h 0 min ago.",
        (
            "      Only 2 books price this line, so its fair chance is a rough "
            "estimate, and so is the value worked out from it."
        ),
        "    Stake: the whole $25.00 bonus bet",
        "    Expected value: $15.47, which is 62% of its face value",
        "  With a hedge, on the same bet:",
        (
            "    Hedge: $30.00 on Kansas City Chiefs moneyline -200 at DraftKings. "
            "Price seen 6 h 0 min ago."
        ),
        "    Locks in $15.00: $15.00 if the first bet wins, $15.00 if the hedge wins.",
        "",
    ]
    assert "Expired and removed from the promotions file: Last week's boost" in out
    assert settings.promos_file.read_text(encoding="utf-8") == BONUS_BET
    assert out.splitlines()[-1] == (
        "Prices come from The Odds API, which reported 497 credits left this month at "
        "Thu Dec 10, 4:00 PM EST."
    )


def test_promos_mark_a_hedge_over_the_bankroll_rules(
    odds_api: FakeOddsApi, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    settings.bankroll_file.write_text(
        "budget = 500\nmax_stake = 10\nloss_limit = 100\n", encoding="utf-8"
    )

    assert main(["promos"], settings=settings, odds=odds_api.client()) == 0

    lines = capsys.readouterr().out.splitlines()
    hedge = next(index for index, line in enumerate(lines) if line.startswith("    Hedge: $30.00"))
    assert lines[hedge + 1] == (
        "    This hedge is over your bankroll rules: the maximum stake allows $10.00."
    )
    # The bonus bet is not the owner's money, so its stake is held against no rule.
    assert "This stake is over" not in "\n".join(lines)


def test_promos_stop_at_bankroll_rules_that_cannot_be_read(
    odds_api: FakeOddsApi, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    settings.bankroll_file.write_text("budget = -1\n", encoding="utf-8")

    assert main(["promos"], settings=settings, odds=odds_api.client()) == 1

    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err.startswith("error: the bankroll file has problems:")
    assert odds_api.requests == []


BOOSTED = """
[[promotion]]
name = "Passing boost"
book = "draftkings"
kind = "boosted_price"
odds = 120
max_stake = 20
games = ["Chiefs"]
market = "player_pass_yds"
player = "backer"
pick = "over"
point = 251.5
kickoff_to = 2026-12-27
"""


def test_promos_value_a_boosted_price_from_its_one_game(
    odds_api: FakeOddsApi, settings: Settings, promos: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    promos.write_text(BOOSTED, encoding="utf-8")

    assert main(["promos"], settings=settings, odds=odds_api.client()) == 0

    # The games are listed, which is free, and the one game is read for its one market.
    assert [request.partition("?")[0] for request in odds_api.requests] == [
        EVENTS_PATH,
        EVENT_ODDS_PATH,
    ]
    assert query(odds_api.requests[1])["markets"] == "player_pass_yds"
    over, _ = fair_probabilities([1.87, 1.95], "power")
    out = capsys.readouterr().out.splitlines()
    assert out[2:13] == [
        (
            "Passing boost: DraftKings boosted price: backer: over 251.5 (player_pass_yds) at "
            "+120, stake up to $20.00"
        ),
        "  No expiry",
        "  Limits: games with: Chiefs; games that kick off by Sun Dec 27",
        "  The bet, at its boosted price:",
        "    Quinn Backer: Over 251.5 +120 at DraftKings",
        "      Dallas Cowboys at Kansas City Chiefs, Sun Dec 13, 1:00 PM EST",
        f"      Fair chance {over:.1%} from 1 book. Price seen 6 h 0 min ago.",
        (
            "      Only 1 book prices this line, so its fair chance is a rough estimate, and so "
            "is the value worked out from it."
        ),
        "    Stake: $20.00",
        f"    Expected value: ${20 * (over * 1.2 - (1 - over)):.2f}",
        "    Without the boost, the books read pay: FanDuel -115.",
    ]
    # $20 at +120 wins $24 or loses $20, and FanDuel prices the under at -105.
    assert out[13:16] == [
        "  With a hedge, on the same bet:",
        (
            "    Hedge: $22.56 on Quinn Backer: Under 251.5 -105 at FanDuel. "
            "Price seen 6 h 0 min ago."
        ),
        "    Locks in $1.43: $1.44 if the first bet wins, $1.43 if the hedge wins.",
    ]
    assert out[-1].startswith("Prices come from The Odds API, which reported 499 credits left")


def test_promos_name_a_game_the_provider_no_longer_has_and_report_the_rest(
    odds_api: FakeOddsApi, settings: Settings, promos: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    promos.write_text(BOOSTED + BONUS_BET, encoding="utf-8")
    cache = MemoryCache(clock=odds_api.clock)
    # The game is still on the list, and has no answer of its own.
    answer = odds_api.routes.pop(EVENT_ODDS_PATH)

    assert main(["promos"], settings=settings, odds=odds_api.client(cache=cache)) == 0

    out = capsys.readouterr().out.splitlines()
    assert out[2:6] == [
        (
            "Passing boost: DraftKings boosted price: backer: over 251.5 (player_pass_yds) at "
            "+120, stake up to $20.00"
        ),
        "  No expiry",
        "  Limits: games with: Chiefs; games that kick off by Sun Dec 27",
        (
            "  The odds provider no longer has Dallas Cowboys at Kansas City Chiefs, which may "
            "have been postponed or moved, so there is nothing to set the boosted price against. "
            "The list of games is kept for an hour: to look again, read the prices after that, "
            "or with --refresh on the command line."
        ),
    ]
    assert "    Dallas Cowboys moneyline +180 at FanDuel" in out
    assert "This read used 3 credits of The Odds API." in out

    # Within ten minutes nothing is asked again. Once the list of games is an hour old it is read
    # anew, here with the game under another id.
    asked = len(odds_api.requests)
    assert main(["promos"], settings=settings, odds=odds_api.client(cache=cache)) == 0
    assert len(odds_api.requests) == asked
    assert "The odds provider no longer has" in capsys.readouterr().out
    moved = "0000000000000000000000000000000d"
    odds_api.now += 60 * 60
    odds_api.routes[EVENTS_PATH] = odds_api.routes[ODDS_PATH] = [event_json(moved)]
    odds_api.routes[EVENT_ODDS_PATH.replace(EVENT_ID, moved)] = answer | {"id": moved}
    assert main(["promos"], settings=settings, odds=odds_api.client(cache=cache)) == 0
    assert "  The bet, at its boosted price:" in capsys.readouterr().out.splitlines()


def test_promos_stop_at_any_other_error_from_one_game(
    odds_api: FakeOddsApi, settings: Settings, promos: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    promos.write_text(BOOSTED + BONUS_BET, encoding="utf-8")
    odds_api.failing[EVENT_ODDS_PATH] = [httpx.Response(422, json=error_json("INVALID_MARKET"))]

    assert main(["promos"], settings=settings, odds=odds_api.client()) == 1

    captured = capsys.readouterr()
    assert captured.out == ""
    assert "INVALID_MARKET" in captured.err


BOOSTED_MONEYLINE = """
[[promotion]]
name = "Underdog boost"
book = "fanduel"
kind = "boosted_price"
odds = 220
max_stake = 20
games = ["Chiefs"]
market = "h2h"
pick = "Cowboys"
kickoff_to = 2026-12-13
"""


def test_a_boosted_price_on_a_market_already_read_makes_no_read_of_its_own(
    odds_api: FakeOddsApi, settings: Settings, promos: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # The bonus bet has the whole sport read, moneylines among its markets.
    promos.write_text(BONUS_BET + BOOSTED_MONEYLINE, encoding="utf-8")

    assert main(["promos"], settings=settings, odds=odds_api.client()) == 0

    assert [request.partition("?")[0] for request in odds_api.requests] == [ODDS_PATH]
    out = capsys.readouterr().out
    boost = out[out.index("Underdog boost:") :].splitlines()
    assert boost[1:6] == [
        "  No expiry",
        "  Limits: games with: Chiefs; games that kick off by Sun Dec 13",
        "  The bet, at its boosted price:",
        "    Dallas Cowboys moneyline +220 at FanDuel",
        "      Dallas Cowboys at Kansas City Chiefs, Sun Dec 13, 1:00 PM EST",
    ]
    # Two books price the game, and each is counted once: for the boosted price and for
    # the bonus bet alike. A second copy of the game would have made it four.
    assert out.count("Fair chance 34.4% from 2 books.") == 2
    assert "from 4 books" not in out
    assert out.count("Only 2 books price this line") == 2
    assert "credits left this month" in out
    assert "497 credits" in out


def test_a_boosted_price_reads_only_the_markets_the_sport_wide_read_lacks(
    odds_api: FakeOddsApi, settings: Settings, promos: Path
) -> None:
    both = BOOSTED.replace('market = "player_pass_yds"', 'market = ["h2h", "player_pass_yds"]')
    promos.write_text(BONUS_BET + both, encoding="utf-8")

    assert main(["promos"], settings=settings, odds=odds_api.client()) == 0

    # The free list of games comes first, so the cost is known before a credit is spent.
    assert [request.partition("?")[0] for request in odds_api.requests] == [
        EVENTS_PATH,
        ODDS_PATH,
        EVENT_ODDS_PATH,
    ]
    assert query(odds_api.requests[2])["markets"] == "player_pass_yds"


def test_a_boosted_price_reads_one_game_however_many_its_team_has_to_come(
    odds_api: FakeOddsApi, settings: Settings, promos: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # The same team is listed again a week on. Reading that game would cost a credit more,
    # and the stand-in has no prices for it, so a read of it would fail.
    again = event_json(
        "0000000000000000000000000000000c",
        commence_time="2026-12-20T18:00:00Z",
        away_team="Green Bay Packers",
    )
    odds_api.routes[EVENTS_PATH] = [again, *odds_api.routes[EVENTS_PATH]]
    promos.write_text(BOOSTED, encoding="utf-8")

    assert main(["promos"], settings=settings, odds=odds_api.client()) == 0

    assert [request.partition("?")[0] for request in odds_api.requests] == [
        EVENTS_PATH,
        EVENT_ODDS_PATH,
    ]
    out = capsys.readouterr().out
    assert "      Dallas Cowboys at Kansas City Chiefs, Sun Dec 13, 1:00 PM EST" in out
    assert out.splitlines()[-1].startswith(
        "Prices come from The Odds API, which reported 499 credits left"
    )


def test_a_boosted_price_stays_with_its_game_once_it_has_kicked_off(
    odds_api: FakeOddsApi,
    settings: Settings,
    promos: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # The team plays again a week on, and the token has not expired. The game in play is
    # still listed. Reading next week's game would cost a credit and price the wrong game.
    again = event_json(
        "0000000000000000000000000000000c",
        commence_time="2026-12-20T18:00:00Z",
        away_team="Green Bay Packers",
    )
    odds_api.routes[EVENTS_PATH] = [again, *odds_api.routes[EVENTS_PATH]]
    promos.write_text(BOOSTED, encoding="utf-8")
    monkeypatch.setattr(cli, "current_time", lambda: NOW + timedelta(days=3))

    assert main(["promos"], settings=settings, odds=odds_api.client()) == 0

    assert [request.partition("?")[0] for request in odds_api.requests] == [EVENTS_PATH]
    out = capsys.readouterr().out
    assert "  The bet, at its boosted price:" not in out
    assert f"  {optimizer.KICKED_OFF}\n" in out


def test_a_boosted_price_without_the_day_of_its_game_reads_nothing_and_asks_for_it(
    odds_api: FakeOddsApi,
    settings: Settings,
    promos: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # The boost has an expiry alone. Its game was at 1 PM on Sunday, and at 5:30 PM it is over
    # and off the list, which holds the team's game a week later, before the boost expires.
    next_week = event_json("0000000000000000000000000000000c", commence_time="2026-12-20T18:00:00Z")
    odds_api.routes[EVENTS_PATH] = [next_week]
    odds_api.routes[ODDS_PATH] = [
        next_week
        | {
            "bookmakers": [
                book_json("fanduel", "FanDuel", [moneyline_json()]),
                book_json("draftkings", "DraftKings", [moneyline_json()]),
            ]
        }
    ]
    undated = BOOSTED_MONEYLINE.replace("kickoff_to = 2026-12-13", "expires = 2026-12-20")
    monkeypatch.setattr(cli, "current_time", lambda: datetime(2026, 12, 13, 17, 30, tzinfo=EASTERN))

    promos.write_text(undated, encoding="utf-8")
    assert main(["promos"], settings=settings, odds=odds_api.client()) == 0

    alone = capsys.readouterr().out
    assert odds_api.requests == []
    assert f"  {optimizer.NO_DAY}\n" in alone
    assert "  The bet, at its boosted price:" not in alone

    # Beside a bonus bet the sport is read, and next week's game is among its prices. The
    # bonus bet is valued on it, and the boost still is not.
    promos.write_text(BONUS_BET + undated, encoding="utf-8")
    assert main(["promos"], settings=settings, odds=odds_api.client()) == 0

    beside = capsys.readouterr().out
    assert [request.partition("?")[0] for request in odds_api.requests] == [ODDS_PATH]
    bonus, _, boost = beside.partition("Underdog boost:")
    assert "Dallas Cowboys at Kansas City Chiefs, Sun Dec 20, 1:00 PM EST" in bonus
    assert f"  {optimizer.NO_DAY}\n" in boost
    assert "  The bet, at its boosted price:" not in boost


def test_a_boosted_price_whose_game_is_in_play_says_so(
    odds_api: FakeOddsApi,
    settings: Settings,
    promos: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # The bonus bet has the sport read, and the game in play is in that read.
    promos.write_text(BONUS_BET + BOOSTED_MONEYLINE, encoding="utf-8")
    monkeypatch.setattr(cli, "current_time", lambda: NOW + timedelta(days=3))

    assert main(["promos"], settings=settings, odds=odds_api.client()) == 0

    assert [request.partition("?")[0] for request in odds_api.requests] == [ODDS_PATH]
    out = capsys.readouterr().out
    boost = out[out.index("Underdog boost:") :].splitlines()
    assert boost[3] == "  Its game has kicked off, so the boosted price can no longer be taken."


def test_two_boosted_prices_on_one_game_read_it_once(
    odds_api: FakeOddsApi, settings: Settings, promos: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    other = BOOSTED.replace("Passing boost", "Rushing boost").replace(
        'market = "player_pass_yds"', 'market = ["player_rush_yds", "player_pass_yds"]'
    )
    promos.write_text(BOOSTED + other, encoding="utf-8")

    assert main(["promos"], settings=settings, odds=odds_api.client()) == 0

    reads = [request for request in odds_api.requests if request.startswith(EVENT_ODDS_PATH)]
    assert len(reads) == 1
    assert query(reads[0])["markets"] == "player_pass_yds%2Cplayer_rush_yds"
    out = capsys.readouterr().out
    assert out.count("  The bet, at its boosted price:") == 2


def test_a_boosted_price_whose_game_has_kicked_off_reads_nothing(
    odds_api: FakeOddsApi,
    settings: Settings,
    promos: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    promos.write_text(BOOSTED, encoding="utf-8")
    monkeypatch.setattr(cli, "current_time", lambda: NOW + timedelta(days=3))

    assert main(["promos"], settings=settings, odds=odds_api.client()) == 0

    # The games are listed, which is free, and no game is read.
    assert [request.partition("?")[0] for request in odds_api.requests] == [EVENTS_PATH]
    assert f"  {optimizer.KICKED_OFF}\n" in capsys.readouterr().out


def test_promos_shows_times_across_a_clock_change_in_eastern_time(
    odds_api: FakeOddsApi,
    settings: Settings,
    promos: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # The local time carries a fixed offset, as the real clock's does. The clocks go back
    # on Sunday 1 November 2026, between this Saturday and the game.
    saturday = datetime(2026, 10, 31, 16, 0, tzinfo=timezone(timedelta(hours=-4), "EDT"))
    monkeypatch.setattr(cli, "current_time", lambda: saturday)
    odds_api.now = saturday.timestamp()
    prices = [
        {"name": "Kansas City Chiefs", "price": 1.5},
        {"name": "Dallas Cowboys", "price": 2.7},
    ]
    seen = "2026-10-31T19:00:00Z"
    odds_api.routes[ODDS_PATH] = [
        event_json(
            commence_time="2026-11-01T18:00:00Z",
            bookmakers=[
                book_json("fanduel", "FanDuel", [market_json("h2h", prices, last_update=seen)]),
                book_json(
                    "draftkings", "DraftKings", [market_json("h2h", prices, last_update=seen)]
                ),
            ],
        )
    ]
    promos.write_text(BONUS_BET.replace("2026-12-20", "2026-11-08"), encoding="utf-8")

    assert main(["promos"], settings=settings, odds=odds_api.client()) == 0

    lines = capsys.readouterr().out.splitlines()
    assert lines[0] == "Promotions at Sat Oct 31, 4:00 PM EDT"
    assert lines[3] == "  Expires Sun Nov 8, 11:59 PM EST"
    assert lines[7] == "      Dallas Cowboys at Kansas City Chiefs, Sun Nov 1, 1:00 PM EST"

    assert main(["promos", "--list"], settings=settings) == 0

    assert capsys.readouterr().out.splitlines()[1] == "  Expires Sun Nov 8, 11:59 PM EST"


def test_promos_shows_eastern_time_whatever_zone_the_computer_is_in(
    settings: Settings, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(cli, "current_time", lambda: NOW.astimezone(UTC))

    assert main(["promos", "--list"], settings=settings) == 0

    assert capsys.readouterr().out.splitlines()[1] == "  Expires Sun Dec 20, 11:59 PM EST"


def test_promos_asks_only_for_the_markets_and_books_it_needs(
    odds_api: FakeOddsApi, settings: Settings, promos: Path
) -> None:
    promos.write_text(
        BONUS_BET + 'markets = ["h2h"]\n' + BONUS_BET + 'markets = ["spreads", "h2h"]\n',
        encoding="utf-8",
    )

    assert main(["promos"], settings=settings, odds=odds_api.client()) == 0

    (request,) = odds_api.requests
    assert request.startswith(f"{ODDS_PATH}?")
    assert query(request)["markets"] == "h2h%2Cspreads"
    assert query(request)["bookmakers"] == "%2C".join(sorted(CONSENSUS_BOOKS))
    # Ten books cost the same as one, so this was one credit for each market.
    assert odds_api.used == 2


def test_promos_reads_each_sport_once(
    odds_api: FakeOddsApi, settings: Settings, promos: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    hockey = BONUS_BET.replace("Sunday bonus bet", "Hockey bet") + 'sport = "icehockey_nhl"\n'
    promos.write_text(BONUS_BET + hockey + BONUS_BET, encoding="utf-8")
    odds_api.routes["/sports/icehockey_nhl/odds"] = []

    assert main(["promos"], settings=settings, odds=odds_api.client()) == 0

    assert [request.partition("?")[0] for request in odds_api.requests] == [
        ODDS_PATH,
        "/sports/icehockey_nhl/odds",
    ]
    out = capsys.readouterr().out
    assert "Hockey bet: FanDuel bonus bet of $25.00" in out
    assert "  No current market fits this promotion's limits." in out


def test_promos_read_every_sport_a_promotion_covers(
    odds_api: FakeOddsApi, settings: Settings, promos: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    combat = BONUS_BET.replace("Sunday bonus bet", "Fight night") + (
        'sport = ["mma_mixed_martial_arts", "boxing_boxing"]\nmarkets = ["h2h"]\n'
    )
    promos.write_text(combat, encoding="utf-8")
    odds_api.routes["/sports/mma_mixed_martial_arts/odds"] = []
    odds_api.routes["/sports/boxing_boxing/odds"] = []

    assert main(["promos"], settings=settings, odds=odds_api.client()) == 0

    # Each sport is read once, for the one market the promotion can use.
    assert [request.partition("?")[0] for request in odds_api.requests] == [
        "/sports/boxing_boxing/odds",
        "/sports/mma_mixed_martial_arts/odds",
    ]
    assert all(query(request)["markets"] == "h2h" for request in odds_api.requests)
    out = capsys.readouterr().out
    assert "  Limits: markets: h2h; sports: mma_mixed_martial_arts, boxing_boxing" in out


EARLY_WINS = """
[[promotion]]
name = "Ten up"
book = "fanduel"
kind = "early_win"
margin = 10
max_stake = 25

[[promotion]]
name = "Football ten up"
book = "draftkings"
kind = "early_win"
margin = 10
max_stake = 25
sport = "americanfootball_nfl"
"""


def test_promos_value_an_early_win_on_the_nba_s_moneylines_alone(
    odds_api: FakeOddsApi, settings: Settings, promos: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    promos.write_text(EARLY_WINS, encoding="utf-8")
    nba = "/sports/basketball_nba/odds"
    odds_api.routes[nba] = [
        event_json(
            sport_key="basketball_nba",
            home_team="Boston Celtics",
            away_team="Utah Jazz",
            bookmakers=[
                book_json("fanduel", "FanDuel", [moneyline_json(1.3, 3.9)]),
                book_json("draftkings", "DraftKings", [moneyline_json(1.32, 3.7)]),
            ],
        )
    ]

    assert main(["promos"], settings=settings, odds=odds_api.client()) == 0

    # The NBA's moneylines are read, and the NFL's are not: none would be valued.
    assert [request.partition("?")[0] for request in odds_api.requests] == [nba]
    assert query(odds_api.requests[0])["markets"] == "h2h"
    out = capsys.readouterr().out.splitlines()
    assert "      Up by 10 and still lost: " in "\n".join(out)
    assert (
        "  The tool values no Early Win for the NFL: how often a team that goes up by a margin "
        "still loses was measured only for the NBA."
    ) in out


def test_promos_file_can_be_named(
    odds_api: FakeOddsApi, settings: Settings, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    other = tmp_path / "other.toml"
    other.write_text(BONUS_BET.replace("Sunday bonus bet", "Another bet"), encoding="utf-8")

    assert main(["promos", "--file", str(other)], settings=settings, odds=odds_api.client()) == 0

    assert "Another bet: FanDuel bonus bet of $25.00" in capsys.readouterr().out


def test_promos_list_reads_no_prices_and_needs_no_key(
    odds_api: FakeOddsApi, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    keyless = Settings(None, settings.cache_dir, promos_file=settings.promos_file)

    assert main(["promos", "--list"], settings=keyless) == 0

    assert capsys.readouterr().out.splitlines() == [
        "Sunday bonus bet: FanDuel bonus bet of $25.00",
        "  Expires Sun Dec 20, 11:59 PM EST",
        "  Terms: One bet.",
        "",
        "Expired and removed from the promotions file: Last week's boost",
    ]
    assert odds_api.requests == []


def test_promos_take_out_a_promotion_whose_last_game_has_kicked_off(
    settings: Settings, promos: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # No expiry, but its one game was on Tuesday. The comment above it goes with it, and
    # the comments and promotions around it stay as they were typed.
    tuesday = (
        "# A boost for Tuesday's game.\n"
        "[[promotion]]\n"
        'name = "Tuesday boost"\n'
        'book = "draftkings"\n'
        'kind = "boosted_price"\n'
        "odds = 130\n"
        "max_stake = 10\n"
        'games = ["Celtics"]\n'
        'market = "h2h"\n'
        'pick = "Celtics"\n'
        "kickoff_to = 2026-12-08\n"
        "\n"
    )
    promos.write_text(f"# My promotions.\n\n{tuesday}# The bonus bet.{BONUS_BET}", "utf-8")
    keyless = Settings(None, settings.cache_dir, promos_file=promos)

    assert main(["promos", "--list"], settings=keyless) == 0

    assert capsys.readouterr().out.splitlines()[-1] == (
        "Expired and removed from the promotions file: Tuesday boost"
    )
    assert promos.read_text(encoding="utf-8") == f"# My promotions.\n\n# The bonus bet.{BONUS_BET}"


def test_promos_leave_a_file_they_cannot_cut_up_as_it_is(
    odds_api: FakeOddsApi, settings: Settings, promos: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # The same two promotions, written as one array of inline tables: the old one is left
    # out of the report as before, and the file is not touched.
    inline = (
        "promotion = [\n"
        '  { name = "Sunday bonus bet", book = "fanduel", kind = "bonus_bet", amount = 25, '
        "expires = 2026-12-20 },\n"
        '  { name = "Last week\'s boost", book = "draftkings", kind = "profit_boost", '
        "boost = 30, max_stake = 50, expires = 2026-12-06 },\n"
        "]\n"
    )
    promos.write_text(inline, encoding="utf-8")

    assert main(["promos"], settings=settings, odds=odds_api.client()) == 0
    assert "Expired and left out: Last week's boost" in capsys.readouterr().out
    assert main(["promos", "--list"], settings=settings) == 0
    assert capsys.readouterr().out.splitlines()[-1] == (
        "  Expired: it is left out of the recommendations."
    )
    assert promos.read_text(encoding="utf-8") == inline


def test_promos_with_nothing_active_reads_no_prices_and_needs_no_key(
    settings: Settings, promos: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    promos.write_text(EXPIRED, encoding="utf-8")
    keyless = Settings(None, settings.cache_dir, promos_file=promos)

    assert main(["promos"], settings=keyless) == 0

    assert capsys.readouterr().out.splitlines() == [
        "Promotions at Thu Dec 10, 4:00 PM EST",
        "",
        "No promotion in the file is active.",
        "",
        "Expired and removed from the promotions file: Last week's boost",
    ]
    assert promos.read_text(encoding="utf-8") == ""


def test_promos_without_a_key_says_how_to_set_one(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    keyless = Settings(None, settings.cache_dir, promos_file=settings.promos_file)

    assert main(["promos"], settings=keyless) == 1

    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == "error: no API key for The Odds API. Set ODDS_API_KEY in .env.\n"


def test_promos_without_a_file_says_how_to_make_one(
    settings: Settings, promos: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    promos.unlink()

    assert main(["promos"], settings=settings) == 1

    err = capsys.readouterr().err
    assert err.startswith(f"error: there is no promotions file at {promos}. Copy promos.example")


def test_promos_reports_a_problem_in_the_file(
    settings: Settings, promos: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    promos.write_text(BONUS_BET + "stake = 5\n", encoding="utf-8")

    assert main(["promos", "--list"], settings=settings) == 1

    assert capsys.readouterr().err == (
        "error: the promotions file has problems:\n"
        "  promotion 1 (Sunday bonus bet): stake: Extra inputs are not permitted\n"
    )


def test_promos_refuse_a_blank_team_before_anything_is_read(
    odds_api: FakeOddsApi, settings: Settings, promos: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    text = PROP_BOOST.replace('games = ["Chiefs"]', 'games = ["Chiefs", " "]')
    promos.write_text(text, encoding="utf-8")

    assert main(["promos"], settings=settings, odds=odds_api.client()) == 1

    assert odds_api.requests == []
    assert capsys.readouterr().err == (
        "error: the promotions file has problems:\n"
        "  promotion 1 (Prop boost): games: a team needs a name, or a part of one: take out "
        "any blank\n"
    )


def test_promos_reports_a_used_up_quota(
    odds_api: FakeOddsApi, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    import httpx

    from tests.odds.fakes import error_json

    odds_api.failures.append(httpx.Response(401, json=error_json("OUT_OF_USAGE_CREDITS")))

    assert main(["promos"], settings=settings, odds=odds_api.client()) == 1

    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == "error: The Odds API quota for this month is used up\n"


def test_promos_builds_its_own_client_with_the_key_and_the_cache(
    odds_api: FakeOddsApi,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    built: list[tuple[Any, dict[str, Any]]] = []

    def build(api_key: str | None, **kwargs: Any) -> Any:
        built.append((api_key, kwargs))
        return odds_api.client()

    monkeypatch.setattr(cli, "TheOddsApiClient", build)

    assert main(["promos", "--refresh"], settings=settings) == 0

    ((api_key, kwargs),) = built
    assert api_key == API_KEY
    assert kwargs["refresh"] is True
    assert kwargs["cache"]._directory == settings.cache_dir
    assert "Sunday bonus bet" in capsys.readouterr().out


def test_promos_leaves_out_a_game_that_has_kicked_off(
    odds_api: FakeOddsApi, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    started = event_json(
        commence_time="2026-12-10T18:00:00Z",
        bookmakers=[
            book_json("fanduel", "FanDuel", [moneyline_json(1.2, 9.0), spreads_json()]),
            book_json("draftkings", "DraftKings", [moneyline_json(1.2, 9.0)]),
        ],
    )
    odds_api.routes[ODDS_PATH] = [started]

    assert main(["promos"], settings=settings, odds=odds_api.client()) == 0

    assert "  No current market fits this promotion's limits." in capsys.readouterr().out


def test_promos_read_only_the_markets_on_the_pennsylvania_list(
    odds_api: FakeOddsApi, settings: Settings, promos: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    promos.write_text(BONUS_BET + 'markets = ["spreads", "h2h"]\n', encoding="utf-8")
    write_markets(settings.markets_file, entry(("fanduel",), "americanfootball_nfl", ("h2h",)))

    assert main(["promos"], settings=settings, odds=odds_api.client()) == 0

    (request,) = odds_api.requests
    assert query(request)["markets"] == "h2h"
    assert (
        "Left out, because your Pennsylvania markets list does not have them at FanDuel: spreads."
    ) in capsys.readouterr().out


def test_promos_with_no_listed_market_read_no_prices(
    odds_api: FakeOddsApi, settings: Settings, promos: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    promos.write_text(BONUS_BET + 'markets = ["totals"]\n', encoding="utf-8")
    write_markets(settings.markets_file, entry(("fanduel",), "americanfootball_nfl", ("h2h",)))

    assert main(["promos"], settings=settings, odds=odds_api.client()) == 0

    assert odds_api.requests == []
    assert (
        "None of its markets is on your Pennsylvania markets list at FanDuel for "
        "americanfootball_nfl: totals."
    ) in capsys.readouterr().out


def test_promos_stop_at_a_pennsylvania_list_with_a_problem(
    odds_api: FakeOddsApi, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    write_markets(settings.markets_file, entry(("fanduel",), "", ("h2h",)))

    assert main(["promos"], settings=settings, odds=odds_api.client()) == 1

    assert odds_api.requests == []
    assert capsys.readouterr().err.startswith("error: the Pennsylvania markets list has problems:")


def test_promos_list_needs_no_pennsylvania_list(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    settings.markets_file.unlink()

    assert main(["promos", "--list"], settings=settings) == 0


PROP_BOOST = """
[[promotion]]
name = "Prop boost"
book = "fanduel"
kind = "profit_boost"
boost = 50
max_stake = 25
markets = ["player_pass_yds"]
games = ["Chiefs"]
expires = 2026-12-27
"""


def test_a_profit_boost_on_props_reads_its_game_and_says_what_the_read_used(
    odds_api: FakeOddsApi, settings: Settings, promos: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    promos.write_text(PROP_BOOST, encoding="utf-8")

    assert main(["promos"], settings=settings, odds=odds_api.client()) == 0

    # The games are listed, which is free, and only the game it names is read for its prop.
    assert [request.partition("?")[0] for request in odds_api.requests] == [
        EVENTS_PATH,
        EVENT_ODDS_PATH,
    ]
    assert query(odds_api.requests[1])["markets"] == "player_pass_yds"
    out = capsys.readouterr().out.splitlines()
    assert "    Quinn Backer: Under 251.5 -105 at FanDuel" in out
    assert "    Its player props (player_pass_yds) were priced in 1 of 1 game it covers." in out
    assert "This read used 1 credit of The Odds API." in out


def test_promos_name_a_team_that_is_in_no_listed_game(
    odds_api: FakeOddsApi, settings: Settings, promos: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    promos.write_text(PROP_BOOST.replace("Chiefs", "Nobody"), encoding="utf-8")

    assert main(["promos"], settings=settings, odds=odds_api.client()) == 0

    # The games are listed, which is free, and no price is read.
    assert [request.partition("?")[0] for request in odds_api.requests] == [EVENTS_PATH]
    out = capsys.readouterr().out.splitlines()
    assert "  No listed game has a team called Nobody. Check the name and the sport." in out
    assert "No current market fits" not in "\n".join(out)
    assert "in the games it covers" not in "\n".join(out)
    # It does not say that every price was reused, as none was read.
    assert "This read used no credits of The Odds API." in out


def test_promos_cost_says_what_a_read_would_cost_and_reads_no_prices(
    odds_api: FakeOddsApi, settings: Settings, promos: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    promos.write_text(BONUS_BET + PROP_BOOST.replace('games = ["Chiefs"]\n', ""), encoding="utf-8")

    assert main(["promos", "--cost"], settings=settings, odds=odds_api.client()) == 0

    assert [request.partition("?")[0] for request in odds_api.requests] == [EVENTS_PATH]
    # The bonus bet reads the three main markets for every game, and the prop boost reads
    # its one market in each of the two games.
    assert capsys.readouterr().out.splitlines() == [
        "Reading the prices these promotions need costs at most 5 credits of The Odds API:",
        "  3 credits for the main markets of every game at once",
        (
            "  2 credits for 2 games read one at a time, for player props, alternate lines "
            "or a boosted price"
        ),
        (
            "Prices read in the last ten minutes are reused at no cost and are not counted "
            "here, unless --refresh is given."
        ),
    ]


def test_promos_read_nothing_when_the_games_would_cost_more_than_allowed(
    odds_api: FakeOddsApi, settings: Settings, promos: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    promos.write_text(PROP_BOOST.replace('games = ["Chiefs"]\n', ""), encoding="utf-8")

    assert main(["promos", "--max-credits", "1"], settings=settings, odds=odds_api.client()) == 1

    assert [request.partition("?")[0] for request in odds_api.requests] == [EVENTS_PATH]
    assert capsys.readouterr().out.splitlines()[-1] == (
        "Nothing was read: the games read one at a time could cost 2 credits, more than the "
        "1 credit allowed. Name fewer games or markets in the promotion, or allow it with "
        "--max-credits 2."
    )


def test_promos_leave_out_of_the_cap_the_games_read_in_the_last_ten_minutes(
    odds_api: FakeOddsApi, settings: Settings, promos: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    promos.write_text(PROP_BOOST, encoding="utf-8")
    cache = MemoryCache(clock=odds_api.clock)
    assert main(["promos"], settings=settings, odds=odds_api.client(cache=cache)) == 0
    read = len(odds_api.requests)
    capsys.readouterr()

    # The game's prop is kept, so a rerun costs nothing and gets past a cap of 0.
    assert main(["promos", "--cost"], settings=settings, odds=odds_api.client(cache=cache)) == 0
    assert capsys.readouterr().out.splitlines() == [
        "Reading the prices these promotions need costs no credits of The Odds API now."
    ]
    odds_api.now += 60
    args = ["promos", "--max-credits", "0"]
    assert main(args, settings=settings, odds=odds_api.client(cache=cache)) == 0

    assert len(odds_api.requests) == read
    assert "This read used no credits" in capsys.readouterr().out


def test_promos_count_kept_games_against_the_cap_when_reading_them_again(
    odds_api: FakeOddsApi, settings: Settings, promos: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    promos.write_text(PROP_BOOST, encoding="utf-8")
    cache = MemoryCache(clock=odds_api.clock)
    assert main(["promos"], settings=settings, odds=odds_api.client(cache=cache)) == 0
    read = len(odds_api.requests)

    args = ["promos", "--max-credits", "0", "--refresh"]
    refreshed = odds_api.client(cache=cache, refresh=True)
    assert main(args, settings=settings, odds=refreshed) == 1

    # Only the free list of games is read again.
    assert [request.partition("?")[0] for request in odds_api.requests[read:]] == [EVENTS_PATH]
    assert "could cost 1 credit," in capsys.readouterr().out.splitlines()[-1]


@pytest.mark.parametrize("value", ["-1", "two"])
def test_promos_max_credits_is_a_whole_number(
    value: str, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit) as raised:
        main(["promos", "--max-credits", value], settings=settings)

    assert raised.value.code == 2
    assert f"{value!r} is not a whole number of 0 or more" in capsys.readouterr().err


FUTURES_BOOST = """
[[promotion]]
name = "Title boost"
book = "fanduel"
kind = "profit_boost"
boost = 50
max_stake = 10
sport = "americanfootball_nfl_super_bowl_winner"
markets = ["outrights"]
expires = 2027-02-07
"""


def test_promos_value_a_profit_boost_on_futures(
    settings: Settings, promos: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = FakeOddsApi()
    fake.now = NOW.timestamp()
    fake.routes = {FUTURES_PATH: futures_json()}
    promos.write_text(FUTURES_BOOST, encoding="utf-8")
    write_markets(settings.markets_file, entry(("fanduel",), FUTURES, ("outrights",)))

    assert main(["promos"], settings=settings, odds=fake.client()) == 0

    (request,) = fake.requests
    assert request.startswith(FUTURES_PATH)
    assert query(request)["markets"] == "outrights"
    out = capsys.readouterr().out
    # Fair chances are worked out from FanDuel and BetMGM, the books that price the whole
    # field; the 50% boost does most for the longest price.
    assert "    Charlie Team to win +600 at FanDuel" in out
    assert "      NFL Super Bowl Winner, played from Sun Feb 7 2027, 6:30 PM EST" in out
    assert "Settles once the competition is decided, no sooner than Sun Feb 7 2027" in out
    assert "No hedge is worked out for a futures bet" in out


def test_promos_read_no_futures_the_pennsylvania_list_lacks(
    settings: Settings, promos: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = FakeOddsApi()
    promos.write_text(FUTURES_BOOST, encoding="utf-8")

    assert main(["promos"], settings=settings, odds=fake.client()) == 0

    assert fake.requests == []
    assert (
        f"None of its markets is on your Pennsylvania markets list at FanDuel for {FUTURES}: "
        "outrights."
    ) in capsys.readouterr().out


def test_promo_players_reads_sleeper_s_player_list(
    monkeypatch: pytest.MonkeyPatch, settings: Settings
) -> None:
    sleeper = standard_sleeper()
    monkeypatch.setattr(cli, "SleeperClient", sleeper.client)

    players = cli.promo_players(settings, refresh=False)

    assert players is not None
    assert sleeper.requests == ["/players/nfl"]


def test_promo_players_is_none_when_sleeper_cannot_give_the_list(
    monkeypatch: pytest.MonkeyPatch, settings: Settings
) -> None:
    sleeper = standard_sleeper()
    del sleeper.routes["/players/nfl"]
    monkeypatch.setattr(cli, "SleeperClient", sleeper.client)

    assert cli.promo_players(settings, refresh=True) is None


PUSH_BOOST = """
[[promotion]]
name = "Any boost"
book = "fanduel"
kind = "profit_boost"
boost = 30
max_stake = 50
expires = 2026-12-20
"""
SPREAD_BOOST = PUSH_BOOST.replace("Any boost", "Spread boost") + 'markets = ["spreads"]\n'


def test_promos_count_the_chance_of_a_push_before_picking_a_bet(
    odds_api: FakeOddsApi, settings: Settings, promos: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    promos.write_text(PUSH_BOOST + SPREAD_BOOST, encoding="utf-8")
    odds_api.routes[ODDS_PATH] = [whole_spread_json()]
    # A tenth of the made-up games closed at 3 landed on it.
    pushes = PushChances(
        [PastGame(2020 + n % 5, 3.0, 3 if n < 10 else 7, None, 44) for n in range(100)],
        min_games=100,
    )

    status = main(["promos"], settings=settings, odds=odds_api.client(), pushes=pushes)

    assert status == 0
    any_market, spread = capsys.readouterr().out.split("Spread boost: ")
    # Worth more without the push, the spread is worth less with it.
    assert "    Over 44.5 -105 at FanDuel" in any_market
    assert "    Expected value: $4.58" in any_market
    assert "    Kansas City Chiefs -3 -105 at FanDuel" in spread
    assert (
        "10.0% of the 100 NFL games from 2020 to 2024 that closed at this spread landed on it."
    ) in spread
    assert "    Expected value: $4.19" in spread
    assert "Past results for the chance of a push: nflverse (CC BY 4.0)." in spread


def test_promos_say_once_that_the_past_results_could_not_be_read(
    odds_api: FakeOddsApi,
    settings: Settings,
    promos: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    promos.write_text(PUSH_BOOST + SPREAD_BOOST, encoding="utf-8")
    odds_api.routes[ODDS_PATH] = [whole_spread_json()]
    reads: list[object] = []

    def offline(*args: object) -> PushChances:
        reads.append(args)
        raise NflverseError("Could not load nflverse's results: offline")

    monkeypatch.setattr(cli, "load_push_chances", offline)

    status = main(["promos"], settings=settings, odds=odds_api.client())

    out = capsys.readouterr().out
    assert status == 0
    # The bet, its value and the sentence beside it are what they were before pushes counted.
    beside = ["    Kansas City Chiefs -3 -105 at FanDuel", "    Expected value: $4.65"]
    counts = [out.count(line) for line in (*beside, optimizer.PUSH)]
    named = out.count("The chance of a push could not be worked out (Could not load ")
    assert counts == [2, 2, 2]
    assert (named, len(reads)) == (1, 1)


def test_promos_read_no_past_results_when_no_line_can_push(
    odds_api: FakeOddsApi, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    reads: list[object] = []

    def load(*args: object) -> PushChances:
        reads.append(args)
        return PushChances([])

    monkeypatch.setattr(cli, "load_push_chances", load)

    status = main(["promos"], settings=settings, odds=odds_api.client())

    assert (status, reads) == (0, [])
