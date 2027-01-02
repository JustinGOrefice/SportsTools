"""Synthetic games and prices for the promotion tests. Every price here is made up."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import Any

from sportstools.odds.maths import decimal_from_american
from sportstools.odds.models import BookOdds, Event, Market, Outcome
from sportstools.odds.the_odds_api import NFL
from sportstools.promos.models import AnyPromotion, parse_promotions
from sportstools.smart_bets.pushes import PushChance

NOW = datetime(2026, 12, 10, 21, 0, tzinfo=UTC)
KICKOFF = datetime(2026, 12, 13, 18, 0, tzinfo=UTC)
UPDATED = NOW - timedelta(minutes=12)


def price(american: float) -> float:
    return decimal_from_american(american)


def moneyline(home: float, away: float, updated: datetime = UPDATED) -> Market:
    """A moneyline in American odds, for the home team and then the away team."""
    return Market(
        "h2h", updated, (Outcome("Home Team", price(home)), Outcome("Away Team", price(away)))
    )


def with_draw(home: float, away: float, draw: float) -> Market:
    """A moneyline that prices the draw too, so a draw loses a bet on either team."""
    teams = moneyline(home, away)
    return replace(teams, outcomes=(*teams.outcomes, Outcome("Draw", price(draw))))


def spread(home: float, away: float, point: float = -3.5) -> Market:
    return Market(
        "spreads",
        UPDATED,
        (Outcome("Home Team", price(home), point), Outcome("Away Team", price(away), -point)),
    )


def total(over: float, under: float, point: float = 44.5) -> Market:
    return Market(
        "totals",
        UPDATED,
        (Outcome("Over", price(over), point), Outcome("Under", price(under), point)),
    )


def book(key: str, *markets: Market) -> BookOdds:
    return BookOdds(key, key.title(), markets)


def event(*books: BookOdds, event_id: str = "game-1", **overrides: Any) -> Event:
    values: dict[str, Any] = {
        "event_id": event_id,
        "sport": NFL,
        "kickoff": KICKOFF,
        "home_team": "Home Team",
        "away_team": "Away Team",
        "fetched_at": NOW,
        "books": books,
    }
    return Event(**(values | overrides))


class KnownPushes:
    """A made-up chance of a push for the lines named, by market and the size of the number,
    and none for any other. It keeps what it was asked for: the sport, the market, the line
    and the bet's own team's points in the game's own spread."""

    def __init__(self, chances: dict[tuple[str, float], float]) -> None:
        self.chances = chances
        self.asked: list[tuple[str, str, float | None, float | None]] = []

    def chance(
        self, sport: str, market: str, point: float | None, own: float | None = None
    ) -> PushChance | None:
        self.asked.append((sport, market, point, own))
        found = None if point is None else self.chances.get((market, abs(point)))
        return None if found is None else PushChance(found, 430, 0.0, 2015, 2026)


def promotion(kind: str, **settings: Any) -> AnyPromotion:
    """One promotion, read the way the promotions file is."""
    values = {"name": "Test promotion", "book": "fanduel", "kind": kind} | settings
    lines = ["[[promotion]]"] + [f"{key} = {_toml(value)}" for key, value in values.items()]
    (parsed,) = parse_promotions("\n".join(lines))
    return parsed


def _toml(value: Any) -> str:
    if isinstance(value, bool):
        return str(value).lower()
    if isinstance(value, str):
        return f'"{value}"'
    if isinstance(value, dict):
        return "{ " + ", ".join(f"{key} = {_toml(item)}" for key, item in value.items()) + " }"
    if isinstance(value, list | tuple):
        return "[" + ", ".join(_toml(item) for item in value) + "]"
    if isinstance(value, datetime):
        return value.isoformat()
    return str(value)


def points(
    player: str, line: float, over: float, under: float | None = None, key: str = "player_points"
) -> Market:
    """A player's points at one line, in American odds. Without `under` it has one side."""
    sides = [Outcome("Over", price(over), line, player)]
    if under is not None:
        sides.append(Outcome("Under", price(under), line, player))
    return Market(key, UPDATED, tuple(sides))


def at_two(market: Market, name: str, american: float) -> Market:
    """The market with the side of this name at a second price, before the one it has."""
    (side,) = (each for each in market.outcomes if each.name == name)
    return replace(market, outcomes=(replace(side, price=price(american)), *market.outcomes))


# One line of a game's alternate spreads or totals: its number, then the two sides' prices
# in American odds. A second price of None leaves the line with one side.
AlternateLine = tuple[float, float, float | None]


def alternate_totals(*lines: AlternateLine) -> Market:
    """A game's alternate totals: for each line, its number and its over and under."""
    sides = []
    for point, over, under in lines:
        sides.append(Outcome("Over", price(over), point))
        if under is not None:
            sides.append(Outcome("Under", price(under), point))
    return Market("alternate_totals", UPDATED, tuple(sides))


def alternate_spreads(*lines: AlternateLine) -> Market:
    """A game's alternate spreads: for each line, the home team's handicap, its price, and
    the away team's price at the opposite handicap."""
    sides = []
    for point, home, away in lines:
        sides.append(Outcome("Home Team", price(home), point))
        if away is not None:
            sides.append(Outcome("Away Team", price(away), -point))
    return Market("alternate_spreads", UPDATED, tuple(sides))


SUPER_BOWL = "americanfootball_nfl_super_bowl_winner"
# When the made-up competition's deciding game is played, which is what The Odds API gives
# as a futures event's start.
FINAL = datetime(2027, 2, 7, 23, 30, tzinfo=UTC)


def outrights(*prices: tuple[str, float]) -> Market:
    """A futures market: each outcome with its American price."""
    return Market("outrights", UPDATED, tuple(Outcome(name, price(odds)) for name, odds in prices))


def competition(*books: BookOdds, **overrides: Any) -> Event:
    """A made-up competition's futures, as The Odds API lists them: one event, no teams."""
    values: dict[str, Any] = {
        "event_id": "futures-1",
        "sport": SUPER_BOWL,
        "kickoff": FINAL,
        "home_team": None,
        "away_team": None,
        "title": "Made-up Bowl Winner",
    }
    return event(*books, **(values | overrides))
