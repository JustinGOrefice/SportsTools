"""A check of the fair chance estimated for a line a book shows with one side (#83).

`one_sided_chance` takes a book's margin out of a price it shows with one side, such as an
alternate player prop, by borrowing it from the book's nearest line in full. Its typical
miss, `TYPICAL_ESTIMATE_MISS`, was measured on one game. This reads more games and other
markets and measures it again: wherever one book shows a line with one side and another
book prices the same line in full, the estimate is set against the other books' fair
chance for it.

Reading props costs credits: one for each market in each game. So the reads stop before
the credits they could cost pass a cap the owner sets, and the command says what it used.
"""

import argparse
import math
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime
from itertools import pairwise

from sportstools.odds.consensus import (
    ALTERNATE,
    CONSENSUS_BOOKS,
    MAX_ESTIMATE_GAP,
    TYPICAL_ESTIMATE_MISS,
    family,
    line,
    one_sided_estimate,
)
from sportstools.odds.maths import MarginMethod, fair_probabilities
from sportstools.odds.models import Event, OddsNotFoundError, OddsSource, Usage
from sportstools.odds.names import one_spelling
from sportstools.odds.the_odds_api import NFL, credit_cost

# Two NFL prop markets with alternate lines at The Odds API, and many players in each game.
DEFAULT_MARKETS = ("player_reception_yds", "player_receptions")
# About 20 games, each read for one of the two markets and its alternate lines: two
# credits a game when the ten books fit in one region.
DEFAULT_MAX_CREDITS = 40
DEFAULT_MAX_GAMES = 20

# The bands of distance from the line in full, in points of chance, that the miss is
# shown for: under 5, 5 to 10, 10 to 20, and 20 or more.
GAP_EDGES = (5.0, 10.0, 20.0)

# A band with fewer lines than this says little, and the report says so.
FEW_LINES = 20

PROP_PREFIX = "player_"


@dataclass(frozen=True)
class Comparison:
    """One line a book shows with one side, against books that price it in full."""

    market: str
    book: str
    # How far the price is from the book's line in full that its margin came from.
    gap: float
    estimate: float
    # The price's implied chance, with nothing taken out.
    untouched: float
    # The fair chance of the other books that price the line in full, averaged.
    answer: float
    books: int


@dataclass(frozen=True)
class Miss:
    """How far a set of chances missed their answers, in percentage points."""

    lines: int
    average: float
    # Above zero when they ran high.
    bias: float


def miss(pairs: Iterable[tuple[float, float]]) -> Miss | None:
    """The average miss of each (chance, answer) pair, and its average sign."""
    differences = [(chance - answer) * 100.0 for chance, answer in pairs]
    if not differences:
        return None
    return Miss(
        len(differences),
        sum(abs(each) for each in differences) / len(differences),
        sum(differences) / len(differences),
    )


# An outcome on one game: its event, its side, its line and its player.
_Key = tuple[str, str, float, str | None]


def _full_lines(
    event: Event, market_family: str, method: MarginMethod
) -> dict[_Key, dict[str, float]]:
    """Each book's fair chance for every outcome it prices in full, in one market family."""
    found: dict[_Key, dict[str, float]] = {}
    for book in event.books:
        for market in book.markets:
            if family(market.key) != market_family:
                continue
            for outcome in market.outcomes:
                sides = line(market, outcome)
                if sides is None or outcome.point is None:
                    continue
                fair = fair_probabilities([side.price for side in sides], method)
                key = (event.event_id, outcome.name, outcome.point, outcome.description)
                found.setdefault(key, {}).setdefault(book.book, fair[sides.index(outcome)])
    return found


def compare(
    events: Iterable[tuple[Event, str]], method: MarginMethod = "power"
) -> list[Comparison]:
    """Every line a book shows with one side that another book prices in full.

    Each event comes with the market family it was read for. A book's estimate is made
    whatever the distance, so that the miss can be seen at every distance. A line is taken once
    from a book, from the first of its markets that gives an estimate.

    A player two books spell differently is one player, as in the reports, so that no line is
    left out for its spelling. No name is shown, so it does not matter which book's is kept.
    """
    comparisons: list[Comparison] = []
    for listed, market_family in events:
        event = one_spelling(listed)
        full = _full_lines(event, market_family, method)
        for book in event.books:
            seen: set[tuple[str, float, str | None]] = set()
            for market in book.markets:
                if family(market.key) != market_family:
                    continue
                for outcome in market.outcomes:
                    if outcome.point is None or line(market, outcome) is not None:
                        continue
                    key = (event.event_id, outcome.name, outcome.point, outcome.description)
                    priced = full.get(key, {})
                    # A book that prices the line in full somewhere counts by that.
                    if book.book in priced or key[1:] in seen:
                        continue
                    others = list(priced.values())
                    estimate = one_sided_estimate(book, market, outcome, method)
                    if estimate is None or not others:
                        continue
                    seen.add(key[1:])
                    comparisons.append(
                        Comparison(
                            market_family,
                            book.book,
                            estimate.gap,
                            estimate.probability,
                            1.0 / outcome.price,
                            sum(others) / len(others),
                            len(others),
                        )
                    )
    return comparisons


def book_spread(events: Iterable[tuple[Event, str]], method: MarginMethod = "power") -> Miss | None:
    """How far books that price a line in full differ from the other books' fair chance.

    It is the yardstick for the estimate: the miss of a full line, on the same lines.
    """
    pairs: list[tuple[float, float]] = []
    for event, market_family in events:
        for priced in _full_lines(one_spelling(event), market_family, method).values():
            if len(priced) < 2:  # noqa: PLR2004 - a book and at least one other
                continue
            for book, chance in priced.items():
                others = [value for other, value in priced.items() if other != book]
                pairs.append((chance, sum(others) / len(others)))
    return miss(pairs)


@dataclass(frozen=True)
class Band:
    """The miss of the estimates whose lines are in one band of distance."""

    label: str
    estimate: Miss | None


def bands(comparisons: Sequence[Comparison]) -> list[Band]:
    """The estimate's miss in each band of distance from the line in full."""
    edges = (0.0, *GAP_EDGES, math.inf)
    found = []
    for low, high in pairwise(edges):
        if low == 0.0:
            label = f"Under {high:g} points"
        elif math.isinf(high):
            label = f"{low:g} points or more"
        else:
            label = f"{low:g} to {high:g} points"
        inside = [each for each in comparisons if low <= each.gap < high]
        found.append(Band(label, miss((each.estimate, each.answer) for each in inside)))
    return found


@dataclass(frozen=True)
class Plan:
    """What to read: a sport's games, each for one market family in turn, within a cap."""

    sport: str = NFL
    markets: tuple[str, ...] = DEFAULT_MARKETS
    max_credits: int = DEFAULT_MAX_CREDITS
    max_games: int = DEFAULT_MAX_GAMES
    books: tuple[str, ...] = CONSENSUS_BOOKS


@dataclass(frozen=True)
class Reading:
    """The games read, each with its market family, and the credits the reads used."""

    events: tuple[tuple[Event, str], ...]
    credits: int
    # True when every read's cost was reported by the provider; else a cost is counted at
    # the most it could have been.
    exact: bool
    # Games that were listed but could not be read, such as one taken off the board.
    missing: int
    # Why the reads stopped before `max_games`, if they did.
    stopped: str | None
    usage: Usage | None


def read(source: OddsSource, plan: Plan, now: datetime) -> Reading:
    """Read games that have not kicked off, in kickoff order, for one market family each.

    The families are taken in turn, so two families share the games between them. Before
    each read, the most it could cost is added to what has been used, and the reads stop
    when that would pass `plan.max_credits`.
    """
    games = sorted(
        (event for event in source.events(plan.sport) if not event.started(now)),
        key=lambda event: event.kickoff,
    )
    events: list[tuple[Event, str]] = []
    spent = 0
    exact = True
    missing = 0
    stopped = None
    for index, game in enumerate(games[: plan.max_games]):
        market_family = plan.markets[index % len(plan.markets)]
        markets = (market_family, market_family + ALTERNATE)
        most = credit_cost(markets, plan.books)
        if spent + most > plan.max_credits:
            stopped = (
                f"The next read could cost up to {most} credits, which would pass the "
                f"{plan.max_credits} allowed."
            )
            break
        before = source.usage()
        try:
            event = source.event_odds(plan.sport, game.event_id, markets, plan.books)
        except OddsNotFoundError:
            missing += 1
            event = None
        after = source.usage()
        if after is None or (after is not before and after.last_cost is None):
            # Nothing says what the read cost, or whether it was kept from before.
            spent += most
            exact = False
        elif after is not before and after.last_cost is not None:  # read just now
            spent += after.last_cost
        if event is not None:
            events.append((event, market_family))
    if stopped is None and len(games) < plan.max_games:
        listed = "1 game" if len(games) == 1 else f"{len(games)} games"
        stopped = f"Only {listed} still to kick off {'was' if len(games) == 1 else 'were'} listed."
    return Reading(tuple(events), spent, exact, missing, stopped, source.usage())


def _miss_text(found: Miss | None) -> str:
    if found is None:
        return "no lines"
    lines = "1 line" if found.lines == 1 else f"{found.lines} lines"
    side = "high" if found.bias >= 0.0 else "low"
    return f"{lines}, missed by {found.average:.1f} on average and ran {abs(found.bias):.1f} {side}"


def render_text(
    plan: Plan, reading: Reading, comparisons: Sequence[Comparison], spread: Miss | None
) -> str:
    """The check, in words, with the credits it used."""
    read_for = ", ".join(
        f"{sum(1 for _, each in reading.events if each == market)} for {market}"
        for market in plan.markets
    )
    games = "1 game" if len(reading.events) == 1 else f"{len(reading.events)} games"
    used = f"{reading.credits}" if reading.exact else f"at most {reading.credits}"
    lines = [
        "Check of the fair chance estimated for a line with one side",
        "",
        f"Read {games} of {plan.sport}: {read_for}.",
        f"Credits used: {used}, of the {plan.max_credits} allowed.",
    ]
    if reading.missing:
        lines.append(f"{reading.missing} listed games could not be read and were skipped.")
    if reading.stopped:
        lines.append(f"Stopped early: {reading.stopped}")
    lines.append("")
    if not comparisons:
        lines.append(
            "No line was estimated at one book and priced in full by another, so there was "
            "nothing to check."
        )
    else:
        count = "1 line was" if len(comparisons) == 1 else f"{len(comparisons)} lines were"
        lines += [
            f"{count} estimated at one book and priced in full by another.",
            "The estimate against the other books' fair chance, in points of chance, by how "
            "far the line's price is from the book's line in full that its margin came from:",
        ]
        lines += [f"  {band.label}: {_miss_text(band.estimate)}" for band in bands(comparisons)]
        everything = miss((each.estimate, each.answer) for each in comparisons)
        lines.append(f"  All: {_miss_text(everything)}")
        inside = miss(
            (each.estimate, each.answer) for each in comparisons if each.gap <= MAX_ESTIMATE_GAP
        )
        lines.append(
            f"  Within the limit in use, {MAX_ESTIMATE_GAP:g} points: {_miss_text(inside)}"
        )
        untouched = miss((each.untouched, each.answer) for each in comparisons)
        lines.append(f"Taking nothing out of the price: {_miss_text(untouched)}.")
        lines.append("By market:")
        for market in plan.markets:
            mine = [each for each in comparisons if each.market == market]
            lines.append(f"  {market}: {_miss_text(miss((e.estimate, e.answer) for e in mine))}")
    lines.append(
        "Books that price a line in full, against the other books' fair chance: "
        f"{_miss_text(spread)}."
    )
    lines += [
        "",
        f"The miss in use is {TYPICAL_ESTIMATE_MISS:g} points, from one game on 2026-12-11. "
        f"A band of fewer than {FEW_LINES} lines says little.",
    ]
    if reading.usage is not None and reading.usage.remaining is not None:
        lines.append(f"The Odds API reported {reading.usage.remaining} credits left this month.")
    return "\n".join(lines)


def run(source: OddsSource, plan: Plan, now: datetime, method: MarginMethod = "power") -> str:
    """Read the games, measure the estimate on them and say what was found."""
    reading = read(source, plan, now)
    return render_text(
        plan, reading, compare(reading.events, method), book_spread(reading.events, method)
    )


def prop_market(text: str) -> str:
    """A player prop market's key, with any `_alternate` taken off: both are read."""
    key = family(text.strip())
    if not key.startswith(PROP_PREFIX):
        raise argparse.ArgumentTypeError(
            f"{text!r} is not a player prop market, such as player_points"
        )
    return key


def at_least_one(text: str) -> int:
    """A whole number of 1 or more, read from the command line."""
    try:
        value = int(text)
    except ValueError:
        value = 0
    if value < 1:
        raise argparse.ArgumentTypeError(f"{text!r} is not a whole number of 1 or more")
    return value


def add_check_command(commands: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    check = commands.add_parser(
        "check-estimate",
        help="measure the fair chance estimated for a line with one side on more games, "
        "within a cap on credits",
    )
    check.add_argument(
        "--sport",
        default=NFL,
        help="the sport to read, by its key at The Odds API (default: %(default)s)",
    )
    check.add_argument(
        "--markets",
        nargs="+",
        type=prop_market,
        default=list(DEFAULT_MARKETS),
        metavar="MARKET",
        help="player prop markets that have alternate lines at The Odds API, such as "
        "player_points for basketball. Each game is read for one of them in turn, with its "
        "alternate lines (default: %(default)s)",
    )
    check.add_argument(
        "--max-credits",
        type=at_least_one,
        default=DEFAULT_MAX_CREDITS,
        metavar="CREDITS",
        help="the most credits the reads may use. They stop before the next one could pass "
        "it (default: %(default)s)",
    )
    check.add_argument(
        "--max-games",
        type=at_least_one,
        default=DEFAULT_MAX_GAMES,
        metavar="GAMES",
        help="the most games to read (default: %(default)s)",
    )


def plan_from(args: argparse.Namespace) -> Plan:
    return Plan(args.sport, tuple(dict.fromkeys(args.markets)), args.max_credits, args.max_games)
