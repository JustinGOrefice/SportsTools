"""Checking the price the app offers for a same-game parlay. Every game and price is made up."""

import shlex
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from sportstools import cli
from sportstools.bets.log import read_log
from sportstools.cli import main
from sportstools.config import Settings
from sportstools.sleeper.cache import MemoryCache
from tests.markets import BOOKS, entry, write_markets
from tests.odds.fakes import (
    API_KEY,
    EVENTS_PATH,
    ODDS_PATH,
    FakeOddsApi,
    book_json,
    event_json,
    market_json,
)

EASTERN = ZoneInfo("America/New_York")
NOW = datetime(2026, 12, 10, 21, 0, tzinfo=UTC).astimezone(EASTERN)

BOOST = """
[[promotion]]
name = "Two-leg boost"
book = "fanduel"
kind = "parlay_boost"
boost = 50
legs = 2
max_stake = 25
max_extra = 10
expires = 2026-12-20
"""

# A boost for a single or a parlay, whose whole price must be +200 or longer.
EITHER = """
[[promotion]]
name = "Single or parlay"
book = "fanduel"
kind = "profit_boost"
boost = 50
max_stake = 10
min_odds = 200
parlays = true
expires = 2026-12-20
"""

BONUS_BET = """
[[promotion]]
name = "Sunday bonus bet"
book = "fanduel"
kind = "bonus_bet"
amount = 25
expires = 2026-12-20
"""


def spreads(home: float, away: float) -> dict[str, Any]:
    return market_json(
        "spreads",
        [
            {"name": "Kansas City Chiefs", "price": home, "point": -6.5},
            {"name": "Dallas Cowboys", "price": away, "point": 6.5},
        ],
    )


def totals(over: float, under: float) -> dict[str, Any]:
    return market_json(
        "totals",
        [
            {"name": "Over", "price": over, "point": 47.5},
            {"name": "Under", "price": under, "point": 47.5},
        ],
    )


@pytest.fixture(autouse=True)
def thursday(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cli, "current_time", lambda: NOW)


@pytest.fixture
def odds_api() -> FakeOddsApi:
    fake = FakeOddsApi()
    fake.now = NOW.timestamp()
    game = event_json(
        bookmakers=[
            book_json("fanduel", "FanDuel", [spreads(1.95, 1.87), totals(1.91, 2.0)]),
            book_json("draftkings", "DraftKings", [spreads(1.91, 1.91), totals(1.91, 1.91)]),
        ]
    )
    fake.routes = {EVENTS_PATH: [event_json()], ODDS_PATH: [game]}
    return fake


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    promos = tmp_path / "promos.toml"
    promos.write_text(BOOST + BONUS_BET, encoding="utf-8")
    return Settings(
        sleeper_username=None,
        cache_dir=tmp_path / "cache",
        odds_api_key=API_KEY,
        promos_file=promos,
        bets_file=tmp_path / "bets.csv",
        bankroll_file=tmp_path / "bankroll.toml",
        markets_file=write_markets(tmp_path / "pa-markets.toml"),
    )


def run(settings: Settings, odds_api: FakeOddsApi, *args: str) -> int:
    return main(["promos", *args], settings=settings, odds=odds_api.client())


def test_the_report_numbers_the_pairs_and_says_how_to_check_one(
    odds_api: FakeOddsApi, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(settings, odds_api) == 0

    out = capsys.readouterr().out
    assert "    1. Kansas City Chiefs -6.5 + Under 47.5" in out
    assert (
        "      uv run sportstools promos --promotion 'Two-leg boost' --same-game N --price ODDS"
    ) in out


def test_a_price_worth_taking_comes_with_the_command_that_logs_it(
    odds_api: FakeOddsApi, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    args = ["--promotion", "two-leg BOOST", "--same-game", "1", "--price", "+300"]

    assert run(settings, odds_api, *args) == 0

    lines = capsys.readouterr().out.splitlines()
    assert lines[0].startswith("Two-leg boost: FanDuel 50% boost on a parlay of 2 legs")
    assert lines[1] == "  Kansas City Chiefs -6.5 + Under 47.5, offered at +300"
    assert lines[-4] == "  Worth taking at this price."
    assert lines[-2:] == [
        "If you place it, log it with:",
        (
            "  uv run sportstools bets add --book fanduel --event 'Dallas Cowboys at Kansas "
            "City Chiefs' --kickoff 2026-12-13T13:00 --market parlay --legs 2 --pick 'Kansas "
            "City Chiefs -6.5 + Under 47.5' --odds +300 --boost 50 --boost-cap 10 --stake 6.67 "
            "--note 'same-game parlay for Two-leg boost'"
        ),
    ]
    # Only the promotion asked for is in it.
    assert "Sunday bonus bet" not in "\n".join(lines)


def test_a_stake_over_the_bankroll_rules_is_marked_when_a_price_is_checked(
    odds_api: FakeOddsApi, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    settings.bankroll_file.write_text(
        "budget = 500\nmax_stake = 5\nloss_limit = 100\n", encoding="utf-8"
    )
    args = ["--promotion", "Two-leg boost", "--same-game", "1", "--price", "+300"]

    status = run(settings, odds_api, *args)

    lines = capsys.readouterr().out.splitlines()
    assert status == 0
    stake = lines.index("  Stake: $6.67, with the 50% boost")
    assert lines[stake + 1] == (
        "    This stake is over your bankroll rules: the maximum stake allows $5.00."
    )
    # It is marked, not hidden or cut down: the command still logs the whole stake.
    assert "--stake 6.67" in lines[-1]


def test_the_command_logs_the_parlay(
    odds_api: FakeOddsApi, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    run(settings, odds_api, "--promotion", "Two-leg boost", "--same-game", "1", "--price", "+300")
    # The command as the terminal shows it, after `uv run sportstools`.
    words = shlex.split(capsys.readouterr().out.splitlines()[-1])[3:]
    assert main(words, settings=settings, odds=odds_api.client()) == 0

    (bet,) = read_log(settings.bets_file)
    assert bet.selection == "Kansas City Chiefs -6.5 + Under 47.5"
    assert bet.notes == "same-game parlay for Two-leg boost"
    # The two legs are known, so `bets leg` can match each one without being told.
    assert bet.leg_count == 2


def test_a_price_too_short_gets_no_command(
    odds_api: FakeOddsApi, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    args = ["--promotion", "Two-leg boost", "--same-game", "1", "--price", "-110"]

    assert run(settings, odds_api, *args) == 0

    out = capsys.readouterr().out
    assert "Not worth taking" in out
    assert "bets add" not in out


@pytest.mark.parametrize(
    ("args", "problem"),
    [
        (["--same-game", "1", "--price", "+300"], "--same-game needs --promotion and --price"),
        (["--promotion", "Two-leg boost", "--same-game", "1"], "--same-game needs --promotion"),
        (["--promotion", "Two-leg boost", "--price", "+300"], "--price goes with --same-game"),
        (
            ["--list", "--promotion", "Two-leg boost", "--same-game", "1", "--price", "+300"],
            "--list reads no prices, so it cannot check one",
        ),
        (
            ["--cost", "--promotion", "Two-leg boost", "--same-game", "1", "--price", "+300"],
            "--cost reads no prices, so it cannot check one",
        ),
        (
            ["--list", "--promotion", "Two-leg boost"],
            "--list shows every promotion in the file, so it takes no --promotion",
        ),
    ],
)
def test_choices_that_do_not_go_together_are_refused(
    odds_api: FakeOddsApi,
    settings: Settings,
    capsys: pytest.CaptureFixture[str],
    args: list[str],
    problem: str,
) -> None:
    assert run(settings, odds_api, *args) == 2

    assert capsys.readouterr().err.startswith(f"error: {problem}")
    assert odds_api.requests == []


def test_a_price_that_is_not_american_odds_is_refused(
    odds_api: FakeOddsApi, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit):
        run(
            settings, odds_api, "--promotion", "Two-leg boost", "--same-game", "1", "--price", "+50"
        )

    assert "is not American odds, such as +250 or -120" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("asked", "problem"),
    [
        (("No such boost", "1"), "no active promotion is named 'No such boost'"),
        (("Sunday bonus bet", "1"), "Sunday bonus bet takes no parlays"),
        (
            ("Two-leg boost", "2"),
            "Two-leg boost has only 1 same-game parlay to check at these prices",
        ),
    ],
)
def test_a_parlay_that_cannot_be_checked_says_why(
    odds_api: FakeOddsApi,
    settings: Settings,
    capsys: pytest.CaptureFixture[str],
    asked: tuple[str, str],
    problem: str,
) -> None:
    name, number = asked
    args = ["--promotion", name, "--same-game", number, "--price", "+300"]

    assert run(settings, odds_api, *args) == 1

    assert capsys.readouterr().err == f"error: {problem}\n"


def test_a_promotion_can_be_reported_alone(
    odds_api: FakeOddsApi, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(settings, odds_api, "--promotion", "Sunday bonus bet") == 0

    out = capsys.readouterr().out
    assert "Sunday bonus bet" in out
    assert "Two-leg boost" not in out


def test_two_promotions_with_one_name_are_refused(
    odds_api: FakeOddsApi, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    settings.promos_file.write_text(BOOST + BOOST, encoding="utf-8")

    assert run(settings, odds_api, "--promotion", "Two-leg boost") == 1

    assert capsys.readouterr().err == "error: 2 active promotions are named 'Two-leg boost'\n"


THREE_LEG_BOOST = """
[[promotion]]
name = "Three-leg boost"
book = "fanduel"
kind = "parlay_boost"
boost = 50
legs = 3
max_stake = 25
expires = 2026-12-20
"""


def moneylines(home: float, away: float) -> dict[str, Any]:
    return market_json(
        "h2h",
        [{"name": "Kansas City Chiefs", "price": home}, {"name": "Dallas Cowboys", "price": away}],
    )


def test_a_three_leg_parlay_is_checked_and_logged_with_its_three_legs(
    odds_api: FakeOddsApi, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    settings.promos_file.write_text(THREE_LEG_BOOST, encoding="utf-8")
    fanduel = [moneylines(1.4, 3.1), spreads(1.95, 1.87), totals(1.91, 2.0)]
    draftkings = [moneylines(1.38, 3.2), spreads(1.91, 1.91), totals(1.91, 1.91)]
    game = event_json(
        bookmakers=[
            book_json("fanduel", "FanDuel", fanduel),
            book_json("draftkings", "DraftKings", draftkings),
        ]
    )
    odds_api.routes = {EVENTS_PATH: [event_json()], ODDS_PATH: [game]}

    assert run(settings, odds_api) == 0
    out = capsys.readouterr().out
    assert "    1. Kansas City Chiefs moneyline + Dallas Cowboys +6.5 + Under 47.5" in out
    assert "A moneyline and a spread from one game are both settled by the final" in out

    args = ["--promotion", "Three-leg boost", "--same-game", "1", "--price", "+2000"]
    assert run(settings, odds_api, *args) == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[1] == (
        "  Kansas City Chiefs moneyline + Dallas Cowboys +6.5 + Under 47.5, offered at +2000"
    )
    assert "  Stake: $25.00, with the 50% boost" in lines
    words = shlex.split(lines[-1])[3:]
    assert words[words.index("--legs") + 1] == "3"
    assert main(words, settings=settings, odds=odds_api.client()) == 0

    (bet,) = read_log(settings.bets_file)
    assert bet.selection == "Kansas City Chiefs moneyline + Dallas Cowboys +6.5 + Under 47.5"
    assert bet.leg_count == 3


@pytest.mark.parametrize(("offered", "worth"), [("+300", True), ("+150", False)])
def test_a_profit_boost_that_takes_parlays_checks_a_same_game_price_against_its_whole_odds(
    odds_api: FakeOddsApi,
    settings: Settings,
    capsys: pytest.CaptureFixture[str],
    offered: str,
    worth: bool,
) -> None:
    assert settings.promos_file is not None
    settings.promos_file.write_text(EITHER, encoding="utf-8")
    args = ["--promotion", "Single or parlay", "--same-game", "1", "--price", offered]

    assert run(settings, odds_api, *args) == 0

    out = capsys.readouterr().out
    assert out.startswith("Single or parlay: FanDuel 50% boost on a parlay of 2 legs or more")
    assert ("bets add" in out) is worth
    if not worth:
        assert "+150 is outside this promotion's odds limits, so the boost would not apply." in out


# FanDuel's kind of college basketball boost: 30% on a same-game parlay of three legs or more.
COLLEGE = "basketball_ncaab"
COLLEGE_BOOST = f"""
[[promotion]]
name = "College boost"
book = "fanduel"
kind = "parlay_boost"
boost = 30
min_legs = 3
max_stake = 25
parlay_type = "same_game"
sport = "{COLLEGE}"
expires = 2026-12-20
"""


def test_a_college_basketball_parlay_is_listed_checked_and_logged_under_its_sport(
    odds_api: FakeOddsApi, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    settings.promos_file.write_text(COLLEGE_BOOST, encoding="utf-8")
    write_markets(settings.markets_file, entry(BOOKS, COLLEGE, ("h2h", "spreads", "totals")))
    fanduel = [moneylines(1.4, 3.1), spreads(1.95, 1.87), totals(1.91, 2.0)]
    draftkings = [moneylines(1.38, 3.2), spreads(1.91, 1.91), totals(1.91, 1.91)]
    teams = {"sport_key": COLLEGE, "sport_title": "NCAAB"}
    game = event_json(
        bookmakers=[
            book_json("fanduel", "FanDuel", fanduel),
            book_json("draftkings", "DraftKings", draftkings),
        ],
        **teams,
    )
    odds_api.routes = {
        f"/sports/{COLLEGE}/events": [event_json(**teams)],
        f"/sports/{COLLEGE}/odds": [game],
    }

    assert run(settings, odds_api) == 0
    out = capsys.readouterr().out
    # The favourite gives 6.5 points, where its side leans to the under, so the best three
    # legs listed are its moneyline and spread with the under. Which legs each band lists,
    # the favourite winning by less than the points among them, is tested with the bands.
    assert "    1. Kansas City Chiefs moneyline + Kansas City Chiefs -6.5 + Under 47.5" in out
    assert (
        "    College basketball was measured on CollegeBasketballData's betting lines, which "
        "are of unknown timing: they may not be the closing lines. Data provided by "
        "CollegeBasketballData.com."
    ) in out

    args = ["--promotion", "College boost", "--same-game", "1", "--price", "+2000"]
    assert run(settings, odds_api, *args) == 0
    lines = capsys.readouterr().out.splitlines()
    assert "  Stake: $25.00, with the 30% boost" in lines
    # The check says where the chance was measured, as the list does.
    assert (
        "    College basketball was measured on CollegeBasketballData's betting lines, which "
        "are of unknown timing: they may not be the closing lines. Data provided by "
        "CollegeBasketballData.com."
    ) in lines
    words = shlex.split(lines[-1])[3:]
    assert words[words.index("--sport") + 1] == COLLEGE
    assert main(words, settings=settings, odds=odds_api.client()) == 0

    (bet,) = read_log(settings.bets_file)
    assert bet.sport == COLLEGE
    assert bet.leg_count == 3


# A boost on a college moneyline with the total, which names no spread.
MONEYLINE_TOTAL_BOOST = f"""
[[promotion]]
name = "Moneyline and total"
book = "fanduel"
kind = "parlay_boost"
boost = 50
legs = 2
max_stake = 25
parlay_type = "same_game"
sport = "{COLLEGE}"
markets = ["h2h", "totals"]
expires = 2026-12-20
"""


def test_a_college_moneyline_with_the_total_reads_the_spread_that_gives_its_band(
    odds_api: FakeOddsApi, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    # A college game's side goes with its total by band of the spread, so a boost that names
    # no spread still reads them, or it would list a moneyline with the total only when
    # another promotion read the spreads, and its own price check would find none.
    settings.promos_file.write_text(MONEYLINE_TOTAL_BOOST, encoding="utf-8")
    write_markets(settings.markets_file, entry(BOOKS, COLLEGE, ("h2h", "spreads", "totals")))
    fanduel = [moneylines(1.4, 3.1), spreads(1.95, 1.87), totals(1.91, 2.0)]
    draftkings = [moneylines(1.38, 3.2), spreads(1.91, 1.91), totals(1.91, 1.91)]
    teams = {"sport_key": COLLEGE, "sport_title": "NCAAB"}
    game = event_json(
        bookmakers=[
            book_json("fanduel", "FanDuel", fanduel),
            book_json("draftkings", "DraftKings", draftkings),
        ],
        **teams,
    )
    odds_api.routes = {
        f"/sports/{COLLEGE}/events": [event_json(**teams)],
        f"/sports/{COLLEGE}/odds": [game],
    }
    # As The Odds API does, an answer has only the markets asked for.
    odds_api.only_asked = True

    assert run(settings, odds_api) == 0
    out = capsys.readouterr().out
    (read,) = [asked for asked in odds_api.requests if "/odds?" in asked]
    assert "markets=h2h%2Cspreads%2Ctotals" in read
    assert "    1. Kansas City Chiefs moneyline + Under 47.5" in out

    args = ["--promotion", "Moneyline and total", "--same-game", "1", "--price", "+200"]
    assert run(settings, odds_api, *args) == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[1] == "  Kansas City Chiefs moneyline + Under 47.5, offered at +200"


# A boost on a college game's same-game parlays of two legs, naming every main market.
TWO_LEG_COLLEGE = f"""
[[promotion]]
name = "Two-leg college"
book = "fanduel"
kind = "parlay_boost"
boost = 50
legs = 2
max_stake = 25
parlay_type = "same_game"
sport = "{COLLEGE}"
expires = 2026-12-20
"""


def college_game(odds_api: FakeOddsApi) -> None:
    """One college basketball game, the favourite giving 6.5 points, priced at both books.
    As The Odds API does, an answer has only the markets asked for."""
    fanduel = [moneylines(1.4, 3.1), spreads(1.95, 1.87), totals(1.91, 2.0)]
    draftkings = [moneylines(1.38, 3.2), spreads(1.91, 1.91), totals(1.91, 1.91)]
    teams = {"sport_key": COLLEGE, "sport_title": "NCAAB"}
    game = event_json(
        bookmakers=[
            book_json("fanduel", "FanDuel", fanduel),
            book_json("draftkings", "DraftKings", draftkings),
        ],
        **teams,
    )
    odds_api.routes = {
        f"/sports/{COLLEGE}/events": [event_json(**teams)],
        f"/sports/{COLLEGE}/odds": [game],
    }
    odds_api.only_asked = True


def test_college_spreads_the_list_leaves_out_are_read_for_the_band_and_the_report_says_so(
    odds_api: FakeOddsApi, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    # The list has no college spreads at FanDuel. A moneyline goes with the total only in a
    # game whose spread is known, so they are read all the same, for a credit, and the
    # report says why, beside the line that says they are left out.
    settings.promos_file.write_text(TWO_LEG_COLLEGE, encoding="utf-8")
    write_markets(settings.markets_file, entry(BOOKS, COLLEGE, ("h2h", "totals")))
    college_game(odds_api)

    assert run(settings, odds_api) == 0
    out = capsys.readouterr().out

    (read,) = [asked for asked in odds_api.requests if "/odds?" in asked]
    assert "markets=h2h%2Cspreads%2Ctotals" in read
    assert "    1. Kansas City Chiefs moneyline + Under 47.5" in out
    assert "6.5 +" not in out
    left_out = (
        "Left out, because your Pennsylvania markets list does not have them at FanDuel: spreads."
    )
    still_read = (
        "Its college basketball spreads were read all the same, for a credit, though none is "
        "recommended: a moneyline goes with the total in a same-game parlay only where the "
        "game's spread is known, which tells its band."
    )
    assert out.index(left_out) < out.index(still_read)


# A two-leg boost on the spread and the total alone: the report reads the moneylines too,
# for the boost beside it.
SIDES_AND_TOTALS = """
[[promotion]]
name = "Sides and totals"
book = "fanduel"
kind = "parlay_boost"
boost = 50
legs = 2
max_stake = 25
markets = ["spreads", "totals"]
expires = 2026-12-20
"""


def first_parlay(out: str, name: str) -> str:
    """The first same-game parlay the report lists for the promotion `name`."""
    lines = out.splitlines()
    start = next(index for index, line in enumerate(lines) if line.startswith(f"{name}:"))
    return next(line for line in lines[start:] if line.startswith("    1. "))[7:]


def test_a_check_reuses_the_prices_its_report_read_for_every_promotion(
    odds_api: FakeOddsApi, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    settings.promos_file.write_text(BOOST + SIDES_AND_TOTALS, encoding="utf-8")
    cache = MemoryCache(clock=odds_api.clock)
    assert main(["promos"], settings=settings, odds=odds_api.client(cache=cache)) == 0
    shown = first_parlay(capsys.readouterr().out, "Sides and totals")
    (read,) = [request for request in odds_api.requests if "/odds?" in request]
    assert "markets=h2h%2Cspreads%2Ctotals" in read
    asked = len(odds_api.requests)
    check = ["promos", "--promotion", "Sides and totals", "--same-game", "1", "--price", "+300"]

    # Within ten minutes the check reuses that read, at no cost, so it checks the parlay
    # the report numbered, at the prices it showed.
    odds_api.now += 60
    assert main(check, settings=settings, odds=odds_api.client(cache=cache)) == 0

    assert len(odds_api.requests) == asked
    assert capsys.readouterr().out.splitlines()[1] == f"  {shown}, offered at +300"

    # Past them, it reads only the markets its promotion names.
    odds_api.now += 600
    assert main(check, settings=settings, odds=odds_api.client(cache=cache)) == 0

    (again,) = [request for request in odds_api.requests[asked:] if "/odds?" in request]
    assert "markets=spreads%2Ctotals" in again
