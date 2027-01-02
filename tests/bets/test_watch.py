"""The closing-price watch against made-up games: when it reads a game again because the
book showed no price that could be kept, and what each read asks for."""

from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from sportstools.bets.log import read_log, write_log
from sportstools.bets.models import Bet
from sportstools.bets.watch import Watch
from sportstools.odds.models import (
    BookOdds,
    Event,
    Market,
    OddsError,
    OddsQuotaError,
    OddsSource,
    Usage,
)
from tests.bets.builders import KICKOFF, bet, parlay
from tests.odds.fakes import EVENT_ID, OTHER_EVENT_ID
from tests.promos.builders import alternate_totals, book, event, moneyline, points, spread, total

TEN = timedelta(minutes=10)
# How long before kickoff each game is read when its price can never be kept, in minutes.
ALL_READS = [10.0, 5.0, 2.5]


class Prices(OddsSource):
    """Two games, each with the same books. It answers each read with the markets asked for
    alone, as The Odds API does, and keeps when each was asked for."""

    def __init__(self, *books: BookOdds, now: datetime = KICKOFF - TEN) -> None:
        self.now = now
        self.books = books
        # The books from a moment on, once the book's prices change.
        self.change: tuple[datetime, tuple[BookOdds, ...]] | None = None
        self.kickoffs = dict.fromkeys((EVENT_ID, OTHER_EVENT_ID), KICKOFF)
        # Which reads of prices fail, counted from 0, and how.
        self.failing: dict[int, OddsError] = {}
        # Each read of prices: how many minutes before the first game's kickoff, and its markets.
        self.reads: list[tuple[float, tuple[str, ...]]] = []

    @property
    def minutes(self) -> list[float]:
        return [minutes for minutes, _ in self.reads]

    @property
    def asked(self) -> list[tuple[str, ...]]:
        return [markets for _, markets in self.reads]

    def events(self, sport: str) -> list[Event]:
        assert sport == "americanfootball_nfl"
        return [self._game(each, ()) for each in self.kickoffs]

    def odds(self, sport: str, markets: Sequence[str], books: Sequence[str]) -> list[Event]:
        assert "fanduel" in books
        self._read(markets)
        return [replace(each, books=self._books(markets)) for each in self.events(sport)]

    def event_odds(
        self, sport: str, event_id: str, markets: Sequence[str], books: Sequence[str]
    ) -> Event:
        assert sport == "americanfootball_nfl"
        assert "fanduel" in books
        self._read(markets)
        return self._game(event_id, self._books(markets))

    def usage(self) -> Usage | None:
        return None

    def _read(self, markets: Sequence[str]) -> None:
        number = len(self.reads)
        left = self.kickoffs[EVENT_ID] - self.now
        self.reads.append((left / timedelta(minutes=1), tuple(markets)))
        if (error := self.failing.get(number)) is not None:
            raise error

    def _books(self, markets: Sequence[str]) -> tuple[BookOdds, ...]:
        shown = self.books
        if self.change is not None and self.now >= self.change[0]:
            shown = self.change[1]
        return tuple(
            replace(each, markets=tuple(one for one in each.markets if one.key in markets))
            for each in shown
        )

    def _game(self, event_id: str, books: tuple[BookOdds, ...]) -> Event:
        kickoff = self.kickoffs[event_id]
        return event(*books, event_id=event_id, kickoff=kickoff, fetched_at=self.now)


class Watched:
    """A watch over a log of its own, whose clock is the prices'."""

    def __init__(self, path: Path, prices: Prices, *bets: Bet, lead: timedelta = TEN) -> None:
        self.path = path
        self.prices = prices
        self.lead = lead
        self.said: list[str] = []
        self.keep(*bets)
        self.start()

    def start(self) -> None:
        """Start the watch, or start it again."""

        @contextmanager
        def odds() -> Iterator[OddsSource]:
            yield self.prices

        self.watch = Watch(
            self.path,
            odds,
            lead=self.lead,
            props=True,
            clock=lambda: self.prices.now,
            sleep=lambda _: None,
            say=self.said.append,
        )

    def keep(self, *bets: Bet) -> None:
        write_log(self.path, list(bets))

    def until(self, moment: datetime) -> None:
        """Let the watch run until `moment`, waiting as long as it says between its looks."""
        while self.prices.now < moment:
            self.prices.now = min(self.prices.now + self.watch.step(), moment)

    @property
    def bets(self) -> list[Bet]:
        return read_log(self.path)

    @property
    def captures(self) -> list[str]:
        return [line for line in self.said if line.startswith("Closing prices at")]


@pytest.fixture
def path(tmp_path: Path) -> Path:
    return tmp_path / "bets.csv"


def before(minutes: float) -> datetime:
    return KICKOFF - timedelta(minutes=minutes)


def on_home(**overrides: Any) -> Bet:
    return bet(**{"market": "h2h", "selection": "Home Team", "point": None} | overrides)


def twice(market: Market, *odds: float) -> Market:
    """The market with its first side at other decimal prices too."""
    first, *_ = market.outcomes
    return replace(
        market, outcomes=(*market.outcomes, *(replace(first, price=each) for each in odds))
    )


def one_side(market: Market) -> Market:
    """The market without its first side."""
    return replace(market, outcomes=market.outcomes[1:])


MONEYLINE = moneyline(-150, 130)
OVER_52 = bet(market="alternate_totals", selection="Over", point=52.5)
PROP: dict[str, Any] = {"market": "player_points", "selection": "Over", "point": 25.5}
SHOOTER = bet(**PROP, player="Pat Shooter")


@pytest.mark.parametrize(
    ("placed", "first", "then", "reason", "asked"),
    [
        (
            on_home(),
            [twice(MONEYLINE, 5.0)],
            [MONEYLINE],
            "your book shows this side at two prices now, and nothing says which is right",
            ("h2h",),
        ),
        (
            on_home(),
            [one_side(MONEYLINE)],
            [MONEYLINE],
            "your book's market has no side called Home Team",
            ("h2h",),
        ),
        (
            on_home(),
            [],
            [MONEYLINE],
            "your book shows no price for this market now",
            ("h2h",),
        ),
        (
            OVER_52,
            [total(-110, -110), alternate_totals((40.5, -400, 300))],
            [total(-110, -110), alternate_totals((52.5, 230, -300))],
            "your book shows no Over 52.5 now",
            ("alternate_totals", "totals"),
        ),
        (
            SHOOTER,
            [points("Ann Sample", 25.5, -110, -110)],
            [points("Pat Shooter", 25.5, -110, -110)],
            "your book's market has no Over for Pat Shooter",
            ("player_points",),
        ),
    ],
    ids=["two prices", "no side", "no market", "no such line", "no such player"],
)
def test_a_game_whose_price_could_not_be_kept_is_read_again_before_kickoff(  # noqa: PLR0913, PLR0917 - each is a part of the case
    path: Path,
    placed: Bet,
    first: list[Market],
    then: list[Market],
    reason: str,
    asked: tuple[str, ...],
) -> None:
    prices = Prices(book("fanduel", *first))
    prices.change = (before(6), (book("fanduel", *then),))
    watched = Watched(path, prices, placed)

    watched.until(KICKOFF)

    # The second read has the price, so there is no third.
    assert prices.reads == [(10.0, asked), (5.0, asked)]
    (kept,) = watched.bets
    assert kept.closing_odds is not None
    assert kept.closing_seen == before(5)
    missed = f"    No closing price yet: {reason}. It is read again at Sun Dec 13, 12:55 PM EST."
    assert watched.captures[0].splitlines()[-1] == missed
    assert watched.said[1].startswith("Next read at Sun Dec 13, 12:55 PM EST, for bet #1")
    assert watched.said[-1].startswith("No open bet is waiting for a closing price.")


def test_a_price_that_never_comes_back_is_read_three_times_in_all(path: Path) -> None:
    prices = Prices(book("fanduel"))
    watched = Watched(path, prices, on_home())

    watched.until(KICKOFF + timedelta(hours=1))

    assert prices.minutes == ALL_READS
    none = "your book shows no price for this market now."
    assert [text.splitlines()[-1] for text in watched.captures] == [
        f"    No closing price yet: {none} It is read again at Sun Dec 13, 12:55 PM EST.",
        f"    No closing price yet: {none} It is read again at Sun Dec 13, 12:57 PM EST.",
        f"    No closing price: {none}",
    ]
    assert watched.said[-1].startswith("No open bet is waiting for a closing price.")
    # The prices were read, so nothing is wrong with the watch.
    assert watched.watch.well


@pytest.mark.parametrize(
    ("lead", "start", "reads"),
    [
        (60, 60, [60.0, 30.0, 15.0]),
        (4, 4, [4.0, 2.0, 1.0]),
        # Started late.
        (10, 6, [6.0, 3.0, 1.5]),
        # Halfway is less than a minute on, which is no time for a price to come back.
        (10, 3, [3.0, 1.5]),
        (1, 1, [1.0]),
    ],
)
def test_each_read_is_halfway_to_kickoff_from_the_last(
    path: Path, lead: int, start: int, reads: list[float]
) -> None:
    prices = Prices(book("fanduel"), now=before(start))
    watched = Watched(path, prices, on_home(), lead=timedelta(minutes=lead))

    watched.until(KICKOFF)

    assert prices.minutes == reads
    assert "No closing price: " in watched.captures[-1]


FATHER_AND_SON = replace(
    points("Pat Shooter Sr.", 25.5, -110, -110),
    outcomes=(
        *points("Pat Shooter Sr.", 25.5, -110, -110).outcomes,
        *points("Pat Shooter Jr.", 11.5, -110, -110).outcomes,
    ),
)


@pytest.mark.parametrize(
    ("placed", "market"),
    [
        (on_home(selection="Nobody"), MONEYLINE),
        (bet(market="totals", selection="Home Team", point=44.5), total(-110, -110)),
        (bet(market="alternate_totals", selection="Home Team", point=52.5), total(-110, -110)),
        (bet(**PROP | {"selection": "To score"}, player="Ann Sample"), FATHER_AND_SON),
        # Two players have the name, and nothing says which of them he is.
        (SHOOTER, FATHER_AND_SON),
    ],
    ids=["no team", "a team's total", "an alternate line", "a prop", "two players"],
)
def test_a_pick_no_read_can_find_is_read_once(path: Path, placed: Bet, market: Market) -> None:
    prices = Prices(book("fanduel", market))
    watched = Watched(path, prices, placed)

    watched.until(KICKOFF)

    assert prices.minutes == [10.0]
    assert "    No closing price: your book" in watched.captures[0]


@pytest.mark.parametrize("side", ["Draw", "HOME TEAM"])
def test_a_draw_and_a_team_however_typed_are_sides(path: Path, side: str) -> None:
    prices = Prices(book("fanduel"))
    watched = Watched(path, prices, on_home(selection=side))

    watched.until(KICKOFF)

    assert prices.minutes == ALL_READS


@pytest.mark.parametrize("side", ["Yes", "No", "under"])
def test_a_prop_with_two_sides_is_read_again_for_either(path: Path, side: str) -> None:
    prices = Prices(book("fanduel"))
    watched = Watched(path, prices, bet(**PROP | {"selection": side}, player="Pat Shooter"))

    watched.until(KICKOFF)

    assert prices.minutes == ALL_READS


def test_a_game_no_longer_listed_or_under_way_is_read_once(path: Path) -> None:
    # The list of games cannot be read, so the log's kickoffs stand.
    class Unlisted(Prices):
        def events(self, sport: str) -> list[Event]:
            raise OddsError(f"no list of {sport}")

        def odds(self, sport: str, markets: Sequence[str], books: Sequence[str]) -> list[Event]:
            assert sport
            assert books
            self._read(markets)
            return [replace(self._game(OTHER_EVENT_ID, ()), kickoff=before(11))]

    prices = Unlisted()
    gone, started = on_home(), on_home(id=2, event_id=OTHER_EVENT_ID)
    watched = Watched(path, prices, gone, started)

    watched.until(KICKOFF)

    assert prices.minutes == [10.0]
    assert watched.captures[0].splitlines()[2::2] == [
        "    No closing price: the odds provider no longer lists this game.",
        "    No closing price: the game has kicked off.",
    ]


def test_only_what_has_no_price_is_read_again(path: Path) -> None:
    prices = Prices(book("fanduel", MONEYLINE))
    prices.change = (before(6), (book("fanduel", moneyline(-400, 300), spread(-110, -110)),))
    on_spread = bet(id=2, selection="Home Team", point=-3.5)
    watched = Watched(path, prices, on_home(), on_spread)

    watched.until(KICKOFF)

    assert prices.reads == [(10.0, ("h2h", "spreads")), (5.0, ("spreads",))]
    first, second = watched.bets
    assert (first.closing_odds, first.closing_seen) == (-150, before(10))
    assert (second.closing_odds, second.closing_seen) == (-110, before(5))


def two_legs(**second: Any) -> Bet:
    """A parlay on the home team in one game and, unless told otherwise, over in the other."""
    both = parlay(EVENT_ID, OTHER_EVENT_ID)
    sides: list[dict[str, Any]] = [
        {"market": "h2h", "selection": "Home Team"},
        {"market": "totals", "selection": "Over", "point": 44.5} | second,
    ]
    legs = [leg.model_dump() | side for leg, side in zip(both.legs, sides, strict=True)]
    return Bet.model_validate(both.model_dump() | {"legs": legs})


def test_a_parlay_gets_its_price_once_the_leg_without_one_is_read_again(path: Path) -> None:
    prices = Prices(book("fanduel", total(-110, -110)))
    prices.change = (before(6), (book("fanduel", MONEYLINE, total(-120, 100)),))
    watched = Watched(path, prices, two_legs())

    watched.until(KICKOFF)

    assert prices.asked == [("h2h", "totals"), ("h2h",)]
    (kept,) = watched.bets
    assert [leg.closing_odds for leg in kept.legs] == [-150, -110]
    assert [leg.closing_seen for leg in kept.legs] == [before(5), before(10)]


def test_a_leg_is_read_again_while_the_parlay_waits_for_a_later_game(path: Path) -> None:
    later = KICKOFF + timedelta(hours=3)
    prices = Prices(book("fanduel", total(-110, -110)))
    prices.kickoffs[OTHER_EVENT_ID] = later
    prices.change = (before(4), (book("fanduel", MONEYLINE, total(-110, -110)),))
    watched = Watched(path, prices, two_legs(kickoff=later))

    watched.until(later)

    assert prices.reads == [*((each, ("h2h",)) for each in ALL_READS), (-170.0, ("totals",))]
    (kept,) = watched.bets
    assert [leg.closing_odds for leg in kept.legs] == [-150, -110]


@pytest.mark.parametrize(
    "second", [{"point": 41.5}, {"selection": "Nobody"}], ids=["its line moved", "no such side"]
)
def test_a_leg_is_not_read_again_for_a_parlay_that_another_leg_leaves_without_a_price(
    path: Path, second: dict[str, Any]
) -> None:
    prices = Prices(book("fanduel", total(-110, -110)))
    watched = Watched(path, prices, two_legs(**second))

    watched.until(KICKOFF)

    assert prices.minutes == [10.0]
    assert "No closing price: your book shows no price for this market now." in watched.captures[0]


def test_a_second_read_that_fails_is_tried_once_more_a_minute_later(path: Path) -> None:
    # So is the first, and each has a second try of its own.
    prices = Prices(book("fanduel"))
    prices.failing = {0: OddsError("no answer"), 2: OddsError("no answer")}
    prices.change = (before(4), (book("fanduel", MONEYLINE),))
    watched = Watched(path, prices, on_home())

    watched.until(KICKOFF)

    assert prices.minutes == [10.0, 9.0, 4.5, 3.5]
    (kept,) = watched.bets
    assert kept.closing_odds == -150


def test_a_second_read_refused_for_credits_is_the_last(path: Path) -> None:
    prices = Prices(book("fanduel"))
    prices.failing = {1: OddsQuotaError("the month's credits are used up")}
    watched = Watched(path, prices, on_home())

    watched.until(KICKOFF)

    assert prices.minutes == [10.0, 5.0]
    assert watched.captures[-1].endswith("Not tried again: bet #1.")
    assert not watched.watch.well


def test_a_game_moved_later_is_read_again_before_its_new_kickoff(path: Path) -> None:
    prices = Prices(book("fanduel"))
    watched = Watched(path, prices, on_home())
    watched.until(before(8))
    later = timedelta(minutes=30)
    prices.kickoffs[EVENT_ID] = KICKOFF + later

    watched.until(KICKOFF + later)

    assert prices.minutes == [10.0, *ALL_READS]
    assert prices.now == KICKOFF + later


def test_a_watch_started_again_reads_no_more_than_three_times(path: Path) -> None:
    prices = Prices(book("fanduel"))
    watched = Watched(path, prices, on_home())
    watched.until(before(8))

    watched.start()
    watched.until(KICKOFF)

    assert prices.minutes == [10.0, 8.0, 4.0, 2.0]


def test_a_bet_settled_or_priced_by_hand_meanwhile_is_not_read_again(path: Path) -> None:
    prices = Prices(book("fanduel"))
    watched = Watched(path, prices, on_home(), on_home(id=2))
    watched.until(before(8))
    by_hand = {"closing_odds": -140, "closing_seen": before(8)}
    over = {"result": "void", "settled": before(8)}
    watched.keep(on_home(**by_hand), on_home(id=2, **over))

    watched.until(KICKOFF)

    assert prices.minutes == [10.0]


def test_a_bet_corrected_to_another_side_and_back_gets_all_its_reads_again(path: Path) -> None:
    prices = Prices(book("fanduel"))
    watched = Watched(path, prices, on_home())
    watched.until(before(8))
    watched.keep(on_home(selection="Away Team"))
    watched.until(before(7))
    watched.keep(on_home())

    watched.until(KICKOFF)

    # Once as it was, once on the other side, and then as a bet of its own.
    assert prices.minutes == [10.0, 8.0, 7.0, 3.5, 1.75]
