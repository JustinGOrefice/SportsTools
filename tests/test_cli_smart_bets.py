"""The smart-bets command, run against a stand-in for The Odds API with made-up prices."""

from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import httpx
import pytest

from sportstools import cli
from sportstools.bets.history import history_path, render_history
from sportstools.bets.log import render_csv, write_log
from sportstools.betting import stake_plan
from sportstools.cli import main
from sportstools.config import Settings
from sportstools.odds.consensus import CONSENSUS_BOOKS
from sportstools.sleeper.cache import MemoryCache
from sportstools.smart_bets.pushes import PastGame, PushChances
from sportstools.smart_bets.rules import StakePlan
from tests.bets.builders import KICKOFF, bet, parlay, settled
from tests.markets import entry, write_markets
from tests.odds.fakes import (
    API_KEY,
    EVENT_ID,
    EVENT_ODDS_PATH,
    EVENTS_PATH,
    ODDS_PATH,
    OTHER_EVENT_ID,
    FakeOddsApi,
    book_json,
    error_json,
    event_json,
    market_json,
    moneyline_json,
    spreads_json,
    standard_odds_api,
)

EASTERN = ZoneInfo("America/New_York")
# Three days before the fake games kick off, and six hours after their prices were seen.
NOW = datetime(2026, 12, 10, 21, 0, tzinfo=UTC).astimezone(EASTERN)

OTHER_BOOKS = ("betonlineag", "betrivers", "pinnacle", "lowvig")

# Made-up bankroll rules, and the Sunday before, when a made-up bet was settled.
RULES = "budget = 2000\nmax_stake = 40\nloss_limit = 500\n"
LAST_SUNDAY = datetime(2026, 12, 6, 16, 0, tzinfo=EASTERN)


def game_json(*owner_books: dict[str, Any], **overrides: Any) -> dict[str, Any]:
    """A game four books price at 1.5 and 2.7, with the owner's books as given."""
    others = [
        book_json(key, key.title(), [moneyline_json(), spreads_json()]) for key in OTHER_BOOKS
    ]
    return event_json(bookmakers=[*others, *owner_books], **overrides)


@pytest.fixture(autouse=True)
def thursday(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cli, "current_time", lambda: NOW)


@pytest.fixture
def odds_api() -> FakeOddsApi:
    """One game where FanDuel pays more than the market on the underdog, and one without prices."""
    fake = standard_odds_api()
    fake.now = NOW.timestamp()
    fake.routes[ODDS_PATH] = [
        game_json(
            book_json("fanduel", "FanDuel", [moneyline_json(1.45, 2.95), spreads_json()]),
            book_json("draftkings", "DraftKings", [moneyline_json(1.48, 2.8)]),
        ),
        event_json(
            OTHER_EVENT_ID,
            home_team="Detroit Lions",
            away_team="Green Bay Packers",
            bookmakers=[],
        ),
    ]
    return fake


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    # The bet log and the bankroll rules are looked for in the test's own folder, never
    # in the repository, where the owner's real ones are.
    return Settings(
        sleeper_username=None,
        cache_dir=tmp_path / "cache",
        odds_api_key=API_KEY,
        bets_file=tmp_path / "bets.csv",
        bankroll_file=tmp_path / "bankroll.toml",
        markets_file=write_markets(tmp_path / "pa-markets.toml"),
    )


def lost(stake: float) -> Any:
    """A made-up bet that lost last Sunday."""
    return settled(
        "lost", stake=stake, placed=LAST_SUNDAY, kickoff=LAST_SUNDAY, settled=LAST_SUNDAY
    )


def query(request: str) -> dict[str, str]:
    _, _, text = request.partition("?")
    return dict(part.split("=", 1) for part in text.split("&"))


def test_smart_bets_lists_the_price_that_beats_the_fair_price(
    odds_api: FakeOddsApi, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["smart-bets"], settings=settings, odds=odds_api.client()) == 0

    lines = capsys.readouterr().out.splitlines()
    assert lines[:9] == [
        "Smart bets for the NFL at Thu Dec 10, 4:00 PM EST",
        (
            "1 price at FanDuel, DraftKings and BetMGM beats the fair price by 1% or more, in 1 "
            "upcoming game."
        ),
        "",
        "1. Dallas Cowboys moneyline +195 at FanDuel",
        "     Dallas Cowboys at Kansas City Chiefs, Sun Dec 13, 1:00 PM EST",
        (
            "     Fair chance 34.3% from 6 books, which is a fair price of +192. "
            "Price seen 6 h 0 min ago."
        ),
        "     Estimated edge: 1.1%, or $1.14 for each $100 staked.",
        "     Stake: 0.15% of your bankroll, which is 25% of the Kelly share of 0.59%.",
        "     DraftKings has the same bet at +180.",
    ]
    assert "No bankroll was given, so each stake is a share of one." in lines[-2]
    assert lines[-1] == (
        "Prices come from The Odds API, which reported 497 credits left this month at "
        "Thu Dec 10, 4:00 PM EST."
    )


def test_smart_bets_asks_for_the_featured_markets_at_the_consensus_books(
    odds_api: FakeOddsApi, settings: Settings
) -> None:
    assert main(["smart-bets"], settings=settings, odds=odds_api.client()) == 0

    (request,) = odds_api.requests
    assert request.startswith(f"{ODDS_PATH}?")
    assert query(request)["markets"] == "h2h%2Cspreads%2Ctotals"
    assert query(request)["bookmakers"] == "%2C".join(sorted(CONSENSUS_BOOKS))
    # Ten books cost the same as one, so this was one credit for each market.
    assert odds_api.used == 3


def test_smart_bets_reads_only_the_markets_named(odds_api: FakeOddsApi, settings: Settings) -> None:
    arguments = ["smart-bets", "--markets", "spreads", "h2h", "spreads"]

    assert main(arguments, settings=settings, odds=odds_api.client()) == 0

    (request,) = odds_api.requests
    assert query(request)["markets"] == "h2h%2Cspreads"
    assert odds_api.used == 2


def test_smart_bets_reads_another_sport(
    odds_api: FakeOddsApi, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    odds_api.routes["/sports/icehockey_nhl/odds"] = []
    arguments = ["smart-bets", "--sport", "icehockey_nhl"]

    assert main(arguments, settings=settings, odds=odds_api.client()) == 0

    assert [request.partition("?")[0] for request in odds_api.requests] == [
        "/sports/icehockey_nhl/odds"
    ]
    out = capsys.readouterr().out
    assert out.startswith("Smart bets for the NHL at ")
    assert "The odds provider shows no upcoming games with prices for the NHL." in out


def test_smart_bets_stakes_in_dollars_with_a_bankroll(
    odds_api: FakeOddsApi, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    arguments = ["smart-bets", "--bankroll", "2000"]

    assert main(arguments, settings=settings, odds=odds_api.client()) == 0

    out = capsys.readouterr().out
    assert (
        "Stakes are 25% of the Kelly amount on a budget of $2,000.00, with at most $40.00 on "
        "one game. Together they come to $2.93."
    ) in out
    assert "     Stake: $2.93, which is 25% of the Kelly amount." in out
    assert "No bankroll was given" not in out


def test_smart_bets_holds_a_stake_to_the_maximum_and_the_fraction_given(
    odds_api: FakeOddsApi, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    arguments = ["smart-bets", "--bankroll", "2000", "--max-stake", "4", "--kelly", "0.5"]

    assert main(arguments, settings=settings, odds=odds_api.client()) == 0

    out = capsys.readouterr().out
    assert "50% of the Kelly amount on a budget of $2,000.00, with at most $4.00" in out
    assert (
        "     Stake: $4.00, held to your maximum stake. 50% of the Kelly amount would be $5.86."
    ) in out


def test_smart_bets_lists_nothing_below_the_smallest_edge(
    odds_api: FakeOddsApi, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    arguments = ["smart-bets", "--min-edge", "1.2", "--bankroll", "500"]

    assert main(arguments, settings=settings, odds=odds_api.client()) == 0

    lines = capsys.readouterr().out.splitlines()
    assert lines[1].startswith(
        "No price at FanDuel, DraftKings or BetMGM beats the fair price by 1.2% or more, in 1 "
        "upcoming "
    )
    assert not any(line.startswith("1. ") for line in lines)


def test_smart_bets_leaves_out_a_game_that_has_kicked_off(
    odds_api: FakeOddsApi, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    odds_api.routes[ODDS_PATH] = [
        game_json(
            book_json("fanduel", "FanDuel", [moneyline_json(1.45, 2.95)]),
            commence_time="2026-12-10T18:00:00Z",
        )
    ]

    assert main(["smart-bets"], settings=settings, odds=odds_api.client()) == 0

    out = capsys.readouterr().out
    assert "Every game in the prices last read for the NFL has started." in out


def test_smart_bets_needs_a_bankroll_for_a_maximum_stake(
    odds_api: FakeOddsApi, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["smart-bets", "--max-stake", "10"], settings=settings, odds=odds_api.client()) == 2

    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == (
        "error: --max-stake needs --bankroll, which a stake is a share of, or your bankroll "
        "rules in bankroll.toml.\n"
    )
    assert odds_api.requests == []


def test_smart_bets_takes_its_stakes_from_the_bankroll_rules(
    odds_api: FakeOddsApi, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    settings.bankroll_file.write_text(RULES, encoding="utf-8")

    assert main(["smart-bets"], settings=settings, odds=odds_api.client()) == 0

    out = capsys.readouterr().out
    assert (
        "Stakes are 25% of the Kelly amount on a bankroll of $2,000.00, with at most $40.00 "
        "on one game and $500.00 in all, which is what is left before your loss limit. "
        "Together they come to $2.93."
    ) in out
    assert "     Stake: $2.93, which is 25% of the Kelly amount." in out
    assert "The stakes are held to your bankroll rules as they stand now" in out
    assert "No bankroll was given" not in out


def test_smart_bets_counts_the_bet_log_into_the_rules(
    odds_api: FakeOddsApi, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    settings.bankroll_file.write_text(RULES, encoding="utf-8")
    # $480 lost this month and $18 on an open bet leave $2 before the loss limit.
    write_log(settings.bets_file, [lost(480), bet(id=2, stake=18)])

    assert main(["smart-bets"], settings=settings, odds=odds_api.client()) == 0

    out = capsys.readouterr().out
    assert (
        "on a bankroll of $1,502.00, with at most $40.00 on one game and $2.00 in all, "
        "which is what is left before your loss limit. Together they come to $2.00."
    ) in out
    assert (
        "     Stake: $2.00, which is what is left before your loss limit. "
        "25% of the Kelly amount would be $2.20."
    ) in out


def test_smart_bets_counts_an_open_bet_toward_its_games_maximum_stake(
    odds_api: FakeOddsApi, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    settings.bankroll_file.write_text(RULES, encoding="utf-8")
    words = {"event": "Cowboys at Chiefs", "event_id": None}
    write_log(
        settings.bets_file,
        [
            # $39 of the $40 maximum is already on the game the list finds a price in.
            bet(id=1, stake=39),
            # A bonus bet on it puts none of the owner's money there.
            bet(id=2, stake=40, bonus_bet=True),
            # Logged in the owner's words, so it could be on any game still to come.
            bet(id=3, stake=5, **words),
            # Another sport's, and one whose game has started: neither can be on the list.
            bet(id=4, stake=5, sport="basketball_nba", **words),
            bet(id=5, stake=5, **words, kickoff=NOW.replace(hour=13)),
        ],
    )

    assert main(["smart-bets"], settings=settings, odds=odds_api.client()) == 0

    out = capsys.readouterr().out
    assert (
        "     Stake: $1.00, because bets on one game share one maximum stake, and you have "
        "$39.00 on this game in open bets. 25% of the Kelly amount would be $2.85."
    ) in out
    assert (
        "1 open bet (number 3) was logged in your own words, with no game at the odds "
        "provider, so it is not counted toward any game's maximum stake. If it is on a game "
        "listed here, the stakes shown for that game do not allow for it. A bet is matched "
        "to its game with --game or `sportstools bets link`."
    ) in out


def test_smart_bets_counts_an_open_bet_at_a_book_whose_prices_are_not_read(
    odds_api: FakeOddsApi, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    settings.bankroll_file.write_text(RULES, encoding="utf-8")
    write_log(settings.bets_file, [bet(id=1, stake=39, book="fanatics")])

    assert main(["smart-bets"], settings=settings, odds=odds_api.client()) == 0

    assert (
        "because bets on one game share one maximum stake, and you have $39.00 on this game in "
        "open bets."
    ) in capsys.readouterr().out


def test_smart_bets_takes_an_open_bet_off_its_games_maximum_once_when_little_bankroll_is_left(
    odds_api: FakeOddsApi, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    # $600 is left in the bankroll, and $100 of the maximum on the game the list finds a price in.
    settings.bankroll_file.write_text(
        "budget = 2000\nmax_stake = 1500\nloss_limit = 2000\n", encoding="utf-8"
    )
    write_log(settings.bets_file, [bet(id=1, stake=1400)])

    code = main(["smart-bets"], settings=settings, odds=odds_api.client())

    assert code == 0
    out = capsys.readouterr().out
    assert (
        "on a bankroll of $600.00, with at most $1,500.00 on one game. Together they come to $0.87."
    ) in out
    assert "     Stake: $0.87, which is 25% of the Kelly amount." in out


def test_smart_bets_counts_an_open_parlay_toward_each_of_its_games_maximum_stake(
    odds_api: FakeOddsApi, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    settings.bankroll_file.write_text(RULES, encoding="utf-8")
    started = NOW.replace(hour=13)
    write_log(
        settings.bets_file,
        [
            # $39 of the $40 maximum is on the game the list finds a price in: $20 on it alone,
            # $12 on a same-game parlay and $7 on a parlay with a leg in another game.
            bet(id=1, stake=20),
            parlay(EVENT_ID, EVENT_ID, id=2, stake=12),
            parlay(EVENT_ID, OTHER_EVENT_ID, id=3, stake=7),
            # Its other leg could be on a game still to come, though its first has started.
            parlay(OTHER_EVENT_ID, id=4, stake=5, leg_count=2, kickoff=started),
            # Another sport's cannot be on the list, and a bonus bet is none of the owner's money.
            parlay(OTHER_EVENT_ID, id=5, stake=5, leg_count=2, sport="basketball_nba"),
            parlay(OTHER_EVENT_ID, id=6, stake=5, leg_count=2, bonus_bet=True),
        ],
    )

    code = main(["smart-bets"], settings=settings, odds=odds_api.client())

    assert code == 0
    out = capsys.readouterr().out
    assert (
        "     Stake: $1.00, because bets on one game share one maximum stake, and you have "
        "$39.00 on this game in open bets."
    ) in out
    assert (
        "1 open parlay (number 4) has one or more legs not matched to a game, so it counts "
        "only toward the maximum stake of the games it is matched to."
    ) in out
    assert "own words" not in out


def test_smart_bets_names_a_parlay_with_no_leg_matched_whatever_kickoff_it_was_logged_with(
    odds_api: FakeOddsApi, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    settings.bankroll_file.write_text(RULES, encoding="utf-8")
    words = {"event": "Cowboys at Chiefs", "event_id": None, "kickoff": NOW.replace(hour=13)}
    write_log(
        settings.bets_file,
        [
            # The kickoff it was logged with has passed, but a leg could be on a game to come.
            parlay(id=1, stake=5, leg_count=2, **words),
            # A bet on one game that has started cannot be on the list.
            bet(id=2, stake=5, **words),
        ],
    )

    code = main(["smart-bets"], settings=settings, odds=odds_api.client())

    assert code == 0
    out = capsys.readouterr().out
    assert (
        "1 open bet (number 1) was logged in your own words, with no game at the odds "
        "provider, so it is not counted toward any game's maximum stake. If it is on a game "
        "listed here, the stakes shown for that game do not allow for it. "
        "`sportstools bets leg` matches a parlay's leg to its game."
    ) in out
    assert "open parlay" not in out


def test_smart_bets_names_a_parlay_logged_with_its_game_and_no_leg_matched_as_counted_in_part(
    odds_api: FakeOddsApi, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    settings.bankroll_file.write_text(RULES, encoding="utf-8")
    # Logged with --game, so it names the game, though none of its legs is matched yet.
    game = {"event": "Packers at Lions", "event_id": OTHER_EVENT_ID, "kickoff": KICKOFF}
    write_log(settings.bets_file, [parlay(id=1, stake=5, leg_count=2, **game)])

    code = main(["smart-bets"], settings=settings, odds=odds_api.client())

    assert code == 0
    out = capsys.readouterr().out
    assert (
        "1 open parlay (number 1) has one or more legs not matched to a game, so it counts "
        "only toward the maximum stake of the games it is matched to."
    ) in out
    assert "own words" not in out


def test_smart_bets_figures_for_one_run_can_only_lower_the_rules(
    odds_api: FakeOddsApi, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    settings.bankroll_file.write_text(RULES, encoding="utf-8")
    lower = ["smart-bets", "--bankroll", "1000", "--max-stake", "1"]
    higher = ["smart-bets", "--bankroll", "9000", "--max-stake", "900"]

    assert main(lower, settings=settings, odds=odds_api.client()) == 0
    assert "on a bankroll of $1,000.00, with at most $1.00 on one game" in capsys.readouterr().out

    assert main(higher, settings=settings, odds=odds_api.client()) == 0
    assert "on a bankroll of $2,000.00, with at most $40.00 on one game" in capsys.readouterr().out


def test_smart_bets_with_rules_takes_a_maximum_stake_without_a_bankroll(
    odds_api: FakeOddsApi, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    settings.bankroll_file.write_text(RULES, encoding="utf-8")

    assert main(["smart-bets", "--max-stake", "2"], settings=settings, odds=odds_api.client()) == 0

    out = capsys.readouterr().out
    assert "     Stake: $2.00, held to your maximum stake." in out


def test_smart_bets_sets_no_stake_once_the_loss_limit_is_reached(
    odds_api: FakeOddsApi, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    settings.bankroll_file.write_text(RULES, encoding="utf-8")
    write_log(settings.bets_file, [lost(500)])

    assert main(["smart-bets", "--bankroll", "900"], settings=settings, odds=odds_api.client()) == 0

    out = capsys.readouterr().out
    assert (
        "Your bankroll rules allow no new stake now, because your loss limit is reached. "
        "The prices are listed without stakes."
    ) in out
    assert "     Stake: nothing, under your bankroll rules." in out
    assert "$" not in "".join(line for line in out.splitlines() if "Stake" in line)


@pytest.mark.parametrize(("rules", "log"), [("budget = 2000\n", None), (RULES, "not,a,bet,log\n")])
def test_smart_bets_stops_at_rules_or_a_log_it_cannot_read(
    odds_api: FakeOddsApi, settings: Settings, rules: str, log: str | None
) -> None:
    settings.bankroll_file.write_text(rules, encoding="utf-8")
    if log is not None:
        settings.bets_file.write_text(log, encoding="utf-8")

    assert main(["smart-bets"], settings=settings, odds=odds_api.client()) == 1
    assert odds_api.requests == []


# A row with a quote mark left open, which takes the rest of a long file into one cell.
LEFT_OPEN = '1,"' + "x" * 140_000
UNREADABLE = pytest.mark.parametrize(
    "log", ["not,a,bet,log\n", render_csv([]) + LEFT_OPEN], ids=["not a log", "left open"]
)


@UNREADABLE
def test_smart_bets_says_that_the_log_the_rules_count_cannot_be_read(
    odds_api: FakeOddsApi, settings: Settings, capsys: pytest.CaptureFixture[str], log: str
) -> None:
    settings.bankroll_file.write_text(RULES, encoding="utf-8")
    settings.bets_file.write_text(log, encoding="utf-8")

    code = main(["smart-bets"], settings=settings, odds=odds_api.client())
    assert code == 1

    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err.startswith(f"error: the bet log at {settings.bets_file} ")


@UNREADABLE
@pytest.mark.parametrize("budget", [[], ["--bankroll", "2000"]])
def test_smart_bets_without_rules_go_on_when_the_log_cannot_be_read_and_say_so(
    odds_api: FakeOddsApi,
    settings: Settings,
    capsys: pytest.CaptureFixture[str],
    log: str,
    budget: list[str],
) -> None:
    settings.bets_file.write_text(log, encoding="utf-8")

    code = main(["smart-bets", *budget], settings=settings, odds=odds_api.client())
    assert code == 0

    captured = capsys.readouterr()
    assert "1. Dallas Cowboys moneyline +195 at FanDuel" in captured.out
    assert captured.err == ""
    (said,) = [line for line in captured.out.splitlines() if "could not be read" in line]
    assert said.startswith(
        "Your bet log could not be read, so no bet listed here is looked for in it, and one you "
        "have logged already can be listed with a new stake. "
    )
    # A share of a bankroll never counts the open bets.
    assert ("Nor does any open bet count toward its game's maximum stake. " in said) == bool(budget)
    assert f"The reason: the bet log at {settings.bets_file} has problems: " in said


@pytest.mark.parametrize("budget", [[], ["--bankroll", "2000"]])
def test_smart_bets_say_nothing_of_a_log_that_is_not_there_yet(
    odds_api: FakeOddsApi,
    settings: Settings,
    capsys: pytest.CaptureFixture[str],
    budget: list[str],
) -> None:
    code = main(["smart-bets", *budget], settings=settings, odds=odds_api.client())
    assert code == 0

    assert "could not be read" not in capsys.readouterr().out


# A bet that is in the log already

# Made-up rules whose maximum stake does not cover both of the bets listed on one game.
TIGHT = "budget = 2000\nmax_stake = 20\nloss_limit = 500\n"
IN_LOG = "nothing more, because this bet is in your log already."


@pytest.fixture
def two_bets(odds_api: FakeOddsApi) -> FakeOddsApi:
    """One game where FanDuel pays more than the market on the Chiefs and on the over."""

    def markets(home: float, over: float, other: float) -> list[dict[str, Any]]:
        total = [
            {"name": "Over", "price": over, "point": 44.5},
            {"name": "Under", "price": other, "point": 44.5},
        ]
        return [moneyline_json(home, other), market_json("totals", total)]

    others = [
        book_json(key, key.title(), markets(1.91, 1.91, 1.91))
        for key in (*OTHER_BOOKS, "draftkings")
    ]
    fanduel = book_json("fanduel", "FanDuel", markets(2.1, 2.09, 1.85))
    odds_api.routes[ODDS_PATH] = [event_json(bookmakers=[*others, fanduel])]
    return odds_api


def first_bet(**overrides: Any) -> Any:
    """The first of those two bets, as it is logged once it is placed at the stake listed."""
    return bet(**{"market": "h2h", "point": None, "odds": 110, "stake": 17.56} | overrides)


def stakes(out: str) -> list[str]:
    """What each bet listed says of its stake, in the order of the list."""
    return [line.split("Stake: ")[1] for line in out.splitlines() if "     Stake: " in line]


def test_smart_bets_leave_what_a_logged_bet_did_not_use_to_the_other_bet_on_its_game(
    two_bets: FakeOddsApi, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    settings.bankroll_file.write_text(TIGHT, encoding="utf-8")
    code = main(["smart-bets"], settings=settings, odds=two_bets.client())
    assert code == 0
    before = capsys.readouterr().out

    write_log(settings.bets_file, [first_bet()])
    code = main(["smart-bets"], settings=settings, odds=two_bets.client())
    assert code == 0
    after = capsys.readouterr().out

    assert "1. Kansas City Chiefs moneyline +110 at FanDuel" in before
    assert "2. Over 44.5 +109 at FanDuel" in before
    first, second = stakes(before)
    assert first == "$17.56, which is 25% of the Kelly amount."
    assert second.startswith("$2.44, because bets on one game share one maximum stake.")
    assert "Together they come to $20.00." in before
    logged, left = stakes(after)
    assert logged == IN_LOG
    assert left.startswith(
        "$2.44, because bets on one game share one maximum stake, and you have $17.56 on this "
        "game in open bets."
    )
    assert "Together they come to $2.44." in after


def test_smart_bets_never_call_a_bet_logged_that_the_limits_did_not_count(
    two_bets: FakeOddsApi,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    settings.bankroll_file.write_text(TIGHT, encoding="utf-8")

    def logged_right_after(*args: Any) -> StakePlan:
        """The plan, with the first bet logged in the web app just after the rules are read."""
        plan = stake_plan(*args)
        write_log(settings.bets_file, [first_bet()])
        return plan

    monkeypatch.setattr(cli, "stake_plan", logged_right_after)

    code = main(["smart-bets"], settings=settings, odds=two_bets.client())
    assert code == 0

    first, second = stakes(capsys.readouterr().out)
    assert first == "$17.56, which is 25% of the Kelly amount."
    assert second.startswith("$2.44, because ")


def test_smart_bets_with_a_bankroll_and_no_rules_count_a_logged_bet_on_its_game(
    two_bets: FakeOddsApi, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    write_log(settings.bets_file, [first_bet()])
    arguments = ["smart-bets", "--bankroll", "2000", "--max-stake", "20"]

    code = main(arguments, settings=settings, odds=two_bets.client())
    assert code == 0

    out = capsys.readouterr().out
    logged, left = stakes(out)
    assert logged == IN_LOG
    assert left.startswith(
        "$2.44, because bets on one game share one maximum stake, and you have $17.56 on this "
        "game in open bets."
    )
    assert (
        "on a budget of $2,000.00, with at most $20.00 on one game. Together they come to $2.44."
    ) in out


def test_smart_bets_with_a_bankroll_and_no_rules_count_a_bet_placed_twice_in_full(
    two_bets: FakeOddsApi, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    write_log(settings.bets_file, [first_bet(stake=10), first_bet(id=2, stake=8)])
    arguments = ["smart-bets", "--bankroll", "2000", "--max-stake", "20"]

    code = main(arguments, settings=settings, odds=two_bets.client())
    assert code == 0

    logged, left = stakes(capsys.readouterr().out)
    assert logged == IN_LOG
    assert left.startswith("$2.00, because ")
    assert "you have $18.00 on this game in open bets" in left


def test_smart_bets_with_a_bankroll_and_no_rules_count_every_open_bet_on_its_game(
    two_bets: FakeOddsApi, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    words = {"event": "Cowboys at Chiefs", "event_id": None}
    write_log(
        settings.bets_file,
        [
            # Neither is on the list: a spread, and a parlay with a leg in another game.
            bet(id=1, stake=3),
            parlay(EVENT_ID, OTHER_EVENT_ID, id=2, stake=5),
            # None of the owner's money is on a bonus bet, nor still on a bet that has ended.
            bet(id=3, stake=40, bonus_bet=True),
            lost(40).model_copy(update={"id": 4}),
            # Which game these are on is not known, or not for each leg.
            bet(id=5, stake=6, **words),
            parlay(OTHER_EVENT_ID, id=6, stake=7, leg_count=2),
        ],
    )
    arguments = ["smart-bets", "--bankroll", "2000", "--max-stake", "20"]

    code = main(arguments, settings=settings, odds=two_bets.client())
    assert code == 0

    out = capsys.readouterr().out
    first, second = stakes(out)
    on_game = "because bets on one game share one maximum stake, and you have $8.00 on this game in"
    assert first.startswith(f"$12.00, {on_game} open bets.")
    assert second.startswith(f"nothing, {on_game} open bets.")
    # The money on open bets is not taken off the budget given for the run.
    assert (
        "on a budget of $2,000.00, with at most $20.00 on one game. Together they come to $12.00."
    ) in out
    assert "1 open bet (number 5) was logged in your own words, with no game at the odds" in out
    assert "1 open parlay (number 6) has one or more legs not matched to a game, so it" in out


def test_smart_bets_with_a_bankroll_and_no_rules_count_a_bet_with_a_later_note_once(
    two_bets: FakeOddsApi, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    write_log(settings.bets_file, [first_bet(stake=12)])
    code = main(["bets", "edit", "1", "--note", "price moved late"], settings=settings)
    assert code == 0
    capsys.readouterr()
    arguments = ["smart-bets", "--bankroll", "2000", "--max-stake", "20"]

    code = main(arguments, settings=settings, odds=two_bets.client())
    assert code == 0

    logged, left = stakes(capsys.readouterr().out)
    assert logged == IN_LOG
    assert left.startswith("$8.00, because ")
    assert "you have $12.00 on this game in open bets" in left


def test_smart_bets_with_rules_and_a_bankroll_count_a_logged_bet_once(
    two_bets: FakeOddsApi, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    settings.bankroll_file.write_text(TIGHT, encoding="utf-8")
    write_log(settings.bets_file, [first_bet(stake=12)])
    arguments = ["smart-bets", "--bankroll", "1500", "--max-stake", "15"]

    code = main(arguments, settings=settings, odds=two_bets.client())
    assert code == 0

    logged, left = stakes(capsys.readouterr().out)
    assert logged == IN_LOG
    assert left.startswith("$3.00, because bets on one game share one maximum stake, and you have ")
    assert "$12.00 on this game in open bets." in left


def test_smart_bets_with_no_bankroll_give_a_logged_bet_no_share_of_one(
    two_bets: FakeOddsApi, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    write_log(settings.bets_file, [first_bet()])

    code = main(["smart-bets"], settings=settings, odds=two_bets.client())
    assert code == 0

    logged, left = stakes(capsys.readouterr().out)
    assert logged == IN_LOG
    assert "of your bankroll, which is 25% of the Kelly share of" in left


@pytest.mark.parametrize(
    "broken",
    [None, "not a history", render_history([]) + LEFT_OPEN],
    ids=["kept", "not a history", "left open"],
)
def test_smart_bets_know_a_bet_by_the_note_it_was_logged_with(
    two_bets: FakeOddsApi,
    settings: Settings,
    capsys: pytest.CaptureFixture[str],
    broken: str | None,
) -> None:
    settings.bankroll_file.write_text(TIGHT, encoding="utf-8")
    promoted = first_bet(
        id=2, selection="Over", market="totals", point=44.5, stake=1, notes="Boost"
    )
    write_log(settings.bets_file, [first_bet(), promoted])
    if broken is None:
        edited = ["bets", "edit", "1", "--note", "price moved late"]
        code = main(edited, settings=settings)
        assert code == 0
    else:
        history_path(settings.bets_file).write_text(broken, encoding="utf-8")
    capsys.readouterr()

    code = main(["smart-bets"], settings=settings, odds=two_bets.client())
    assert code == 0

    # The other was logged with a note, so it is another bet, whose money counts on the game.
    logged, left = stakes(capsys.readouterr().out)
    assert logged == IN_LOG
    assert left.startswith("$1.44, because ")
    assert "you have $18.56 on this game in open bets" in left


@pytest.mark.parametrize("rules", [None, TIGHT], ids=["no rules", "rules"])
@pytest.mark.parametrize("budget", [[], ["--bankroll", "2000"]], ids=["no budget", "a budget"])
def test_smart_bets_say_when_a_bet_with_a_later_note_can_be_listed_as_new(
    two_bets: FakeOddsApi,
    settings: Settings,
    capsys: pytest.CaptureFixture[str],
    rules: str | None,
    budget: list[str],
) -> None:
    if rules is not None:
        settings.bankroll_file.write_text(rules, encoding="utf-8")
    write_log(settings.bets_file, [first_bet(stake=12)])
    code = main(["bets", "edit", "1", "--note", "price moved late"], settings=settings)
    assert code == 0
    capsys.readouterr()

    code = main(["smart-bets", *budget], settings=settings, odds=two_bets.client())
    assert code == 0
    read = capsys.readouterr().out
    history = history_path(settings.bets_file)
    history.write_text("not a history", encoding="utf-8")
    code = main(["smart-bets", *budget], settings=settings, odds=two_bets.client())
    assert code == 0
    not_read = capsys.readouterr()

    assert stakes(read)[0] == IN_LOG
    assert "could not be read" not in read
    assert stakes(not_read.out)[0] != IN_LOG
    assert not_read.err == ""
    said = [line for line in not_read.out.splitlines() if "could not be read" in line]
    assert said == [
        "Your bet log's history could not be read, so a bet you have logged already, and added a "
        f"note to later, can be listed here as new. The reason: the bet log's history at {history} "
        "has problems: it has no changed column, and 11 more problems."
    ]


def test_smart_bets_says_what_is_wrong_with_the_rules(
    odds_api: FakeOddsApi, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    settings.bankroll_file.write_text("budget = 2000\n", encoding="utf-8")

    assert main(["smart-bets"], settings=settings, odds=odds_api.client()) == 1

    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err.startswith("error: the bankroll file has problems:\n  max_stake: ")


@pytest.mark.parametrize(
    ("arguments", "message"),
    [
        (["--bankroll", "0"], "argument --bankroll: '0' is not an amount above zero"),
        (["--bankroll", "lots"], "argument --bankroll: 'lots' is not an amount above zero"),
        (["--bankroll", "inf"], "argument --bankroll: 'inf' is not an amount above zero"),
        (["--max-stake", "-5"], "argument --max-stake: '-5' is not an amount above zero"),
        (["--kelly", "0"], "argument --kelly: '0' is not a fraction above 0 and at most 1"),
        (["--kelly", "1.5"], "argument --kelly: '1.5' is not a fraction above 0 and at most 1"),
        (["--min-edge", "-1"], "argument --min-edge: '-1' is not a percentage of zero or more"),
        (["--min-edge", "nan"], "argument --min-edge: 'nan' is not a percentage of zero or more"),
        (["--markets", "player_pass_yds"], "argument --markets: invalid choice"),
    ],
)
def test_smart_bets_rejects_a_figure_that_makes_no_sense(
    arguments: list[str], message: str, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit) as stopped:
        main(["smart-bets", *arguments], settings=settings)

    assert stopped.value.code == 2
    assert message in capsys.readouterr().err


def test_smart_bets_without_a_key_says_how_to_set_one(
    settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    keyless = replace(settings, odds_api_key=None)

    assert main(["smart-bets"], settings=keyless) == 1

    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == "error: no API key for The Odds API. Set ODDS_API_KEY in .env.\n"


def test_smart_bets_reports_a_used_up_quota(
    odds_api: FakeOddsApi, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    odds_api.failures.append(httpx.Response(401, json=error_json("OUT_OF_USAGE_CREDITS")))

    assert main(["smart-bets"], settings=settings, odds=odds_api.client()) == 1

    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == "error: The Odds API quota for this month is used up\n"


def test_smart_bets_builds_its_own_client_with_the_key_and_the_cache(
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

    assert main(["smart-bets", "--refresh"], settings=settings) == 0

    ((api_key, kwargs),) = built
    assert api_key == API_KEY
    assert kwargs["refresh"] is True
    assert kwargs["cache"]._directory == settings.cache_dir
    assert "Dallas Cowboys moneyline +195 at FanDuel" in capsys.readouterr().out


def test_smart_bets_shows_eastern_time_whatever_zone_the_computer_is_in(
    odds_api: FakeOddsApi,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(cli, "current_time", lambda: NOW.astimezone(UTC))

    assert main(["smart-bets"], settings=settings, odds=odds_api.client()) == 0

    heading = capsys.readouterr().out.splitlines()[0]
    assert heading == "Smart bets for the NFL at Thu Dec 10, 4:00 PM EST"


def test_smart_bets_reads_only_the_markets_on_the_pennsylvania_list(
    odds_api: FakeOddsApi, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    write_markets(
        settings.markets_file,
        entry(("fanduel",), "americanfootball_nfl", ("h2h", "spreads"))
        + entry(("draftkings",), "americanfootball_nfl", ("h2h",)),
    )

    assert main(["smart-bets"], settings=settings, odds=odds_api.client()) == 0

    (request,) = odds_api.requests
    assert query(request)["markets"] == "h2h%2Cspreads"
    lines = capsys.readouterr().out.splitlines()
    assert lines[2] == (
        "Left out, because your Pennsylvania markets list (pa-markets.toml) does not have "
        "them for the NFL: totals at FanDuel; spreads and totals at DraftKings; h2h, spreads and "
        "totals at BetMGM."
    )


def test_smart_bets_reads_nothing_when_no_market_asked_for_is_on_the_list(
    odds_api: FakeOddsApi, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    write_markets(settings.markets_file, entry(("fanduel",), "americanfootball_nfl", ("h2h",)))
    arguments = ["smart-bets", "--markets", "totals"]

    assert main(arguments, settings=settings, odds=odds_api.client()) == 0

    assert odds_api.requests == []
    assert capsys.readouterr().out.splitlines()[1] == (
        "None of the markets asked for is on your Pennsylvania markets list for "
        "the NFL at FanDuel, DraftKings or BetMGM, so no prices were read. Add a market "
        "to pa-markets.toml once you have seen it offered there in Pennsylvania."
    )


def test_smart_bets_stops_without_the_pennsylvania_list(
    odds_api: FakeOddsApi, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    settings.markets_file.unlink()

    assert main(["smart-bets"], settings=settings, odds=odds_api.client()) == 1

    assert odds_api.requests == []
    assert capsys.readouterr().err.startswith(
        f"error: there is no Pennsylvania markets list at {settings.markets_file}."
    )


def pass_yards_json(over: float, under: float, point: float = 250.5) -> dict[str, Any]:
    return market_json(
        "player_pass_yds",
        [
            {"name": "Over", "description": "Quinn Backer", "price": over, "point": point},
            {"name": "Under", "description": "Quinn Backer", "price": under, "point": point},
        ],
    )


def props_json(event_id: str = EVENT_ID) -> dict[str, Any]:
    """Quinn Backer's passing yards, where FanDuel pays more on the over than four books."""
    others = [book_json(key, key.title(), [pass_yards_json(1.91, 1.91)]) for key in OTHER_BOOKS]
    fanduel = book_json("fanduel", "FanDuel", [pass_yards_json(2.15, 1.71)])
    return event_json(event_id, bookmakers=[*others, fanduel])


@pytest.fixture
def props_api(odds_api: FakeOddsApi) -> FakeOddsApi:
    odds_api.routes[EVENT_ODDS_PATH] = props_json()
    odds_api.routes[EVENT_ODDS_PATH.replace(EVENT_ID, OTHER_EVENT_ID)] = props_json(OTHER_EVENT_ID)
    return odds_api


def test_smart_bets_read_player_props_one_game_at_a_time(
    props_api: FakeOddsApi, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    arguments = ["smart-bets", "--markets", "--props", "player_pass_yds", "--games", "chiefs"]

    assert main(arguments, settings=settings, odds=props_api.client()) == 0

    # The free list of games, then the one game the Chiefs play, and nothing sport-wide.
    assert [request.partition("?")[0] for request in props_api.requests] == [
        EVENTS_PATH,
        EVENT_ODDS_PATH,
    ]
    out = capsys.readouterr().out
    assert "Player props (player_pass_yds) were read in 1 game, one game at a time." in out
    assert "1. Quinn Backer: Over 250.5 +115 at FanDuel (player_pass_yds)" in out
    assert "This read used 1 credit of The Odds API." in out


def test_smart_bets_name_a_game_the_provider_no_longer_has_and_list_the_rest(
    props_api: FakeOddsApi, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    del props_api.routes[EVENT_ODDS_PATH.replace(EVENT_ID, OTHER_EVENT_ID)]
    arguments = ["smart-bets", "--markets", "--props", "player_pass_yds"]

    assert main(arguments, settings=settings, odds=props_api.client()) == 0

    out = capsys.readouterr().out
    assert (
        "Player props (player_pass_yds) were read in 1 game, one game at a time. The odds provider "
        "no longer has Green Bay Packers at Detroit Lions, which may have been postponed or moved, "
        "so its player props are not counted." in out
    )
    assert "1. Quinn Backer: Over 250.5 +115 at FanDuel (player_pass_yds)" in out


@pytest.mark.parametrize(
    ("typed", "known"),
    [
        ({}, True),
        ({"market": "player_pass_yds_alternate", "player": "quinn backer"}, True),
        ({"player": "Another Backer"}, False),
        ({"player": None}, False),
        ({"point": 260.5}, False),
        ({"selection": "Under"}, False),
        ({"market": "player_rush_yds"}, False),
    ],
)
def test_smart_bets_know_a_logged_prop_by_its_player_his_side_and_his_line(
    props_api: FakeOddsApi,
    settings: Settings,
    capsys: pytest.CaptureFixture[str],
    typed: dict[str, Any],
    known: bool,
) -> None:
    settings.bankroll_file.write_text(RULES, encoding="utf-8")
    prop = {
        "market": "player_pass_yds",
        "selection": "Over",
        "player": "Quinn Backer",
        "point": 250.5,
        "stake": 39,
    }
    write_log(settings.bets_file, [bet(**prop | typed)])
    arguments = ["smart-bets", "--markets", "--props", "player_pass_yds", "--games", "chiefs"]

    code = main(arguments, settings=settings, odds=props_api.client())
    assert code == 0

    out = capsys.readouterr().out
    assert "1. Quinn Backer: Over 250.5 +115 at FanDuel (player_pass_yds)" in out
    (stake,) = stakes(out)
    if known:
        assert stake == IN_LOG
        assert "Together they come to $0.00." in out
    else:
        # It is another bet on the game, which leaves this one a dollar.
        assert stake.startswith("$1.00, because bets on one game share one maximum stake, and ")


@pytest.mark.parametrize(
    ("typed", "staked"),
    [
        ("Quinn Backer", "Quinn Backer Jr."),
        ("quinn-backer", "Quinn Backer Jr."),
        ("QUINN BACKER JR", "Quinn Backer"),
    ],
)
def test_smart_bets_do_not_take_a_son_for_his_father_in_the_log(
    props_api: FakeOddsApi,
    settings: Settings,
    capsys: pytest.CaptureFixture[str],
    typed: str,
    staked: str,
) -> None:
    books = props_api.routes[EVENT_ODDS_PATH]["bookmakers"]
    for outcomes in (book["markets"][0]["outcomes"] for book in books):
        outcomes.extend([each | {"description": "Quinn Backer Jr."} for each in outcomes])
    prop = {"market": "player_pass_yds", "selection": "Over", "point": 250.5, "stake": 1}
    write_log(settings.bets_file, [bet(player=typed, **prop)])
    arguments = ["smart-bets", "--markets", "--props", "player_pass_yds", "--games", "chiefs"]

    code = main([*arguments, "--bankroll", "1000"], settings=settings, odds=props_api.client())

    assert code == 0
    out = capsys.readouterr().out
    listed = [line.split(": ")[0][3:] for line in out.splitlines() if "Over 250.5 +115" in line]
    assert sorted(listed) == ["Quinn Backer", "Quinn Backer Jr."]
    given = zip(listed, stakes(out), strict=True)
    assert [name for name, stake in given if stake != IN_LOG] == [staked]


def test_smart_bets_name_a_team_that_is_in_no_listed_game(
    props_api: FakeOddsApi, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    arguments = ["smart-bets", "--markets", "--props", "player_pass_yds", "--games", "Nobody"]

    assert main(arguments, settings=settings, odds=props_api.client()) == 0

    assert [request.partition("?")[0] for request in props_api.requests] == [EVENTS_PATH]
    out = capsys.readouterr().out.splitlines()
    assert out[1:3] == [
        "No prices were read for the NFL.",
        (
            "No game that has not kicked off was read for player props (player_pass_yds). No "
            "listed game has a team called Nobody. Check the name and --sport."
        ),
    ]
    assert "This read used no credits of The Odds API." in out


def test_smart_bets_say_what_reading_props_would_cost_and_read_no_prices(
    props_api: FakeOddsApi, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    arguments = ["smart-bets", "--props", "player_pass_yds", "--cost"]

    assert main(arguments, settings=settings, odds=props_api.client()) == 0

    assert [request.partition("?")[0] for request in props_api.requests] == [EVENTS_PATH]
    assert capsys.readouterr().out.splitlines() == [
        "Reading the prices for the smart bets costs at most 5 credits of The Odds API:",
        "  3 credits for the main markets of every game at once",
        "  2 credits for player props in 2 games, read one at a time",
        (
            "Prices read in the last ten minutes are reused at no cost and are not counted "
            "here, unless --refresh is given."
        ),
    ]


def test_smart_bets_read_nothing_when_props_would_cost_more_than_allowed(
    props_api: FakeOddsApi, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    arguments = ["smart-bets", "--props", "player_pass_yds", "--max-credits", "1"]

    assert main(arguments, settings=settings, odds=props_api.client()) == 1

    assert [request.partition("?")[0] for request in props_api.requests] == [EVENTS_PATH]
    assert capsys.readouterr().out.splitlines()[-1] == (
        "Nothing was read: the player props could cost 2 credits, more than the 1 credit "
        "allowed. Name fewer games with --games or fewer markets with --props, or allow it "
        "with --max-credits 2."
    )

    assert main([*arguments[:-1], "2"], settings=settings, odds=props_api.client()) == 0


def test_smart_bets_reuse_kept_props_at_no_cost(
    props_api: FakeOddsApi, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    cache = MemoryCache(clock=props_api.clock)
    arguments = ["smart-bets", "--markets", "--props", "player_pass_yds"]
    assert main(arguments, settings=settings, odds=props_api.client(cache=cache)) == 0
    capsys.readouterr()

    rerun = [*arguments, "--max-credits", "0"]
    assert main(rerun, settings=settings, odds=props_api.client(cache=cache)) == 0

    out = capsys.readouterr().out
    assert "This read used no credits: every price was reused from the last ten minutes." in out


@pytest.mark.parametrize("blank", ["", " "])
def test_smart_bets_refuse_a_blank_team(
    props_api: FakeOddsApi, settings: Settings, capsys: pytest.CaptureFixture[str], blank: str
) -> None:
    arguments = ["smart-bets", "--props", "player_pass_yds", "--games", "chiefs", blank]

    with pytest.raises(SystemExit) as stopped:
        main(arguments, settings=settings, odds=props_api.client())

    # A blank is in every team's name, so it would have read every game's props.
    assert stopped.value.code == 2
    assert props_api.requests == []
    error = "error: argument --games: name a team, or a part of its name"
    assert capsys.readouterr().err.splitlines()[-1].endswith(error)


def test_smart_bets_need_a_market_or_a_prop(
    odds_api: FakeOddsApi, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["smart-bets", "--markets"], settings=settings, odds=odds_api.client()) == 2

    assert odds_api.requests == []
    assert capsys.readouterr().err == (
        "error: --markets with none named needs --props, or there is nothing to read.\n"
    )


@pytest.mark.parametrize("market", ["h2h", "player pass yds", " "])
def test_smart_bets_reject_a_prop_market_that_is_not_one(
    odds_api: FakeOddsApi, settings: Settings, capsys: pytest.CaptureFixture[str], market: str
) -> None:
    with pytest.raises(SystemExit):
        main(["smart-bets", "--props", market], settings=settings, odds=odds_api.client())

    assert odds_api.requests == []
    assert "--props" in capsys.readouterr().err


def test_smart_bets_count_the_chance_of_a_push_on_a_whole_number_spread(
    odds_api: FakeOddsApi, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    spread = [
        {"name": "Kansas City Chiefs", "price": 1.91, "point": -3.0},
        {"name": "Dallas Cowboys", "price": 1.91, "point": 3.0},
    ]
    others = [book_json(key, key.title(), [market_json("spreads", spread)]) for key in OTHER_BOOKS]
    better = [{**spread[0], "price": 2.15}, {**spread[1], "price": 1.71}]
    fanduel = book_json("fanduel", "FanDuel", [market_json("spreads", better)])
    odds_api.routes[ODDS_PATH] = [event_json(bookmakers=[*others, fanduel])]
    pushes = PushChances(
        [PastGame(2020 + n % 5, 3.0, 3 if n < 10 else 7, None, 44) for n in range(100)],
        min_games=100,
    )

    arguments = ["smart-bets", "--markets", "spreads"]
    assert main(arguments, settings=settings, odds=odds_api.client(), pushes=pushes) == 0

    out = capsys.readouterr().out
    assert "1. Kansas City Chiefs -3 +115 at FanDuel" in out
    assert "The Kansas City Chiefs can win by exactly 3, which is a push" in out
    assert "10.0% of the 100 NFL games from 2020 to 2024 that closed at this spread" in out
    assert "nflverse (CC BY 4.0)" in out
