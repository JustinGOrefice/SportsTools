"""A made-up Pennsylvania markets list, so no test rests on the one in the repository.

It has every sport and market the tests read, at each of the owner's books. A test of the
list itself writes its own.
"""

from pathlib import Path

from sportstools.odds.models import OWNER_BOOKS
from sportstools.odds.pa_markets import PaMarkets

SPORTS = (
    "americanfootball_nfl",
    "basketball_nba",
    "icehockey_nhl",
    "mma_mixed_martial_arts",
    "boxing_boxing",
)
MARKETS = (
    "h2h",
    "spreads",
    "totals",
    "alternate_spreads",
    "alternate_totals",
    "player_pass_yds",
    "player_pass_yds_alternate",
    "player_rush_yds",
    "player_points",
)
BOOKS = OWNER_BOOKS

EVERYTHING = PaMarkets(
    frozenset((book, sport, market) for book in BOOKS for sport in SPORTS for market in MARKETS)
)


def entry(books: tuple[str, ...], sport: str, markets: tuple[str, ...]) -> str:
    """One [[market]] entry, as the file has it."""
    names = ", ".join(f'"{name}"' for name in books)
    keys = ", ".join(f'"{name}"' for name in markets)
    return f'[[market]]\nbooks = [{names}]\nsport = "{sport}"\nmarkets = [{keys}]\n'


def write_markets(path: Path, text: str | None = None) -> Path:
    """Write a list to `path`: the given text, or every sport and market the tests read."""
    if text is None:
        text = "\n".join(entry(BOOKS, sport, MARKETS) for sport in SPORTS)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path
